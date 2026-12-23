"""SQLite schema v1; all mutations use transactions and backups are online snapshots."""
import copy
import json
import re
import sqlite3
import threading
import uuid
from pathlib import Path

from .config import DEFAULT_SETTINGS
from .content import parse_repository
from .errors import DiscoveryError
from .timeutil import iso, utcnow


SCHEMA_VERSION = 1
FEATURED_SIZE = 5


def publication(project, repository, evaluation):
    return {"id": project["id"], "name": project["name"], "fullName": repository["fullName"],
            "stars": repository.get("stars"), "score": evaluation.get("score")}


def ranked(items):
    return sorted(items, key=lambda item: (-(item["stars"] or 0), item["fullName"].lower()))


def read_js_json(text, name):
    """Parse the known assignment wrapper as JSON, without evaluating JavaScript."""
    match = re.fullmatch(r"\s*window\." + re.escape(name) + r"\s*=\s*([\s\S]*?)\s*;?\s*", text)
    if not match:
        raise ValueError("Invalid static data assignment")
    result = json.loads(match.group(1))
    return result


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        existed = self.path.is_file()
        self.connection = sqlite3.connect(str(self.path), check_same_thread=False, timeout=5)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA busy_timeout=5000")
        version = self.connection.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            self.connection.close()
            raise ValueError("数据库版本较新，请使用对应版本后台，不能自动降级。")
        if version < SCHEMA_VERSION:
            if existed:
                self.backup(label="before-migration")
            with self.connection:
                self.connection.executescript("""
                    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS projects (
                        id TEXT PRIMARY KEY, repo_key TEXT NOT NULL COLLATE NOCASE UNIQUE,
                        github_id TEXT UNIQUE, project_json TEXT NOT NULL,
                        repository_json TEXT NOT NULL, evaluation_json TEXT NOT NULL,
                        status TEXT NOT NULL CHECK(status IN ('published','candidate','dismissed')),
                        is_seed INTEGER NOT NULL DEFAULT 0, discovered_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS jobs (
                        id TEXT PRIMARY KEY, state TEXT NOT NULL,
                        idempotency_key TEXT UNIQUE, signature TEXT NOT NULL,
                        payload TEXT NOT NULL, created_at TEXT NOT NULL
                    );
                    CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON jobs ((1))
                        WHERE state IN ('queued','running');
                    PRAGMA user_version=1;
                """)
        with self.connection:
            self.connection.execute("INSERT OR IGNORE INTO meta VALUES ('settings',?)", (_json(DEFAULT_SETTINGS),))
            # Disable the old switch on upgrade, preserving the schedule and scoring preferences.
            settings = self._get_meta("settings")
            if settings.get("autoPublish") is not False:
                settings["autoPublish"] = False
                self.connection.execute("UPDATE meta SET value=? WHERE key='settings'", (_json(settings),))
            self.connection.execute("INSERT OR IGNORE INTO meta VALUES ('catalogVersion','1')")

    def close(self):
        with self.lock:
            if self.connection:
                self.connection.close()
                self.connection = None

    def backup(self, label="manual"):
        with self.lock:
            folder = self.path.parent / "backups"
            folder.mkdir(parents=True, exist_ok=True)
            name = "discovery-%s-%s-%s.sqlite3" % (utcnow().strftime("%Y%m%dT%H%M%SZ"), label, uuid.uuid4().hex[:6])
            target = folder / name
            destination = sqlite3.connect(str(target))
            try:
                self.connection.backup(destination)
            finally:
                destination.close()
            return target

    def _get_meta(self, key, default=None):
        row = self.connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def get_meta(self, key, default=None):
        with self.lock:
            return self._get_meta(key, default)

    def set_meta(self, values):
        with self.lock, self.connection:
            for key, value in values.items():
                self.connection.execute("INSERT OR REPLACE INTO meta(key,value) VALUES (?,?)", (key, _json(value)))

    def _bump_version(self):
        self.connection.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='catalogVersion'")

    def touch_catalog(self):
        with self.lock, self.connection:
            self._bump_version()

    def import_seeds(self, dist):
        # Import once. A later rebuild of dist must not erase discovered projects.
        with self.lock:
            if self._get_meta("seedsImported", False):
                return
            projects = read_js_json((Path(dist) / "projects.js").read_text(encoding="utf-8"), "ATLAS_PROJECTS")
            snapshot_file = Path(dist) / "repository-snapshot.js"
            snapshot = read_js_json(snapshot_file.read_text(encoding="utf-8"), "ATLAS_REPOSITORY_SNAPSHOT") if snapshot_file.is_file() else {}
            if not isinstance(projects, list) or not isinstance(snapshot, dict):
                raise ValueError("静态目录 JSON 形状不正确，未导入数据。")
            with self.connection:
                for project in projects:
                    full_name = parse_repository(project["repo"])
                    metadata = copy.deepcopy(snapshot.get("repositories", {}).get(project["id"], {}))
                    metadata.setdefault("fullName", full_name)
                    metadata.setdefault("url", project["repo"])
                    metadata.setdefault("checkedAt", snapshot.get("checkedAt"))
                    checked_at = metadata.get("checkedAt") or iso()
                    self.connection.execute("""INSERT OR IGNORE INTO projects
                        (id,repo_key,project_json,repository_json,evaluation_json,status,is_seed,discovered_at,updated_at)
                        VALUES (?,?,?,?,?,'published',1,?,?)""",
                        (project["id"], full_name.lower(), _json(project), _json(metadata), _json(project.get("evaluation", {})), checked_at, checked_at))
                self.connection.execute("INSERT OR REPLACE INTO meta VALUES ('seedsImported','true')")

    def catalog(self):
        with self.lock:
            rows = self.connection.execute("SELECT * FROM projects WHERE status='published' ORDER BY is_seed DESC,rowid").fetchall()
            return {"projects": [json.loads(row["project_json"]) for row in rows],
                    "featuredIds": self.featured()["ids"],
                    "repositories": {row["id"]: json.loads(row["repository_json"]) for row in rows},
                    "checkedAt": max((json.loads(row["repository_json"]).get("checkedAt") or "" for row in rows), default="") or None,
                    "catalogVersion": self._get_meta("catalogVersion", 1)}

    def _set_featured_queue(self, ids):
        # Keep enough alternatives to replace even five pinned projects without duplicates.
        ids = list(dict.fromkeys(ids + self._get_meta("featuredQueue", [])))[:2 * FEATURED_SIZE]
        self.connection.execute("INSERT OR REPLACE INTO meta VALUES ('featuredQueue',?)", (_json(ids),))

    def _remember_batch(self, job):
        published = job.get("publishedProjects", [])
        items = published + job.get("updatedProjects", [])
        if not items:
            return
        self._set_featured_queue([item["id"] for item in ranked(items)])
        if published:
            recent = self._get_meta("recentPublications", [])
            entry = {key: job[key] for key in ("id", "finishedAt", "publishedProjects")}
            recent = [entry] + [old for old in recent if old["id"] != job["id"]][:4]
            self.connection.execute("INSERT OR REPLACE INTO meta VALUES ('recentPublications',?)", (_json(recent),))
        self._bump_version()

    def initialize_featured(self):
        """Seed the first rotation from the last unambiguous pre-upgrade batch."""
        with self.lock, self.connection:
            if self._get_meta("featuredQueue") is not None:
                return
            rows = self.connection.execute("""SELECT id FROM projects WHERE status='published'
                ORDER BY is_seed, updated_at DESC, rowid DESC LIMIT ?""", (2 * FEATURED_SIZE,))
            self._set_featured_queue([row[0] for row in rows])
            job = self.last_job()
            if not job or job.get("state") not in ("completed", "partial"):
                return
            if "publishedProjects" not in job and job["counts"].get("published"):
                # Old jobs only had counts. Don't attribute previous publications,
                # later approvals or incomplete batches to this run.
                matches = self.connection.execute("""SELECT project_json,repository_json,evaluation_json
                    FROM projects WHERE status='published' AND is_seed=0
                    AND discovered_at BETWEEN ? AND ? AND updated_at BETWEEN ? AND ?""",
                    (job["startedAt"], job["finishedAt"]) * 2)
                items = [publication(*(json.loads(value) for value in row)) for row in matches]
                settings = job["settings"]
                if (settings["autoPublish"] and len(items) == job["counts"]["published"]
                        and all((item["score"] or 0) >= settings["threshold"] for item in items)):
                    job["publishedProjects"] = ranked(items)
            self._remember_batch(job)
            # A candidate may have been approved manually after this legacy batch.
            later = self.connection.execute("""SELECT id FROM projects WHERE status='published' AND is_seed=0
                AND updated_at > ? ORDER BY updated_at DESC, rowid DESC LIMIT ?""",
                (job["finishedAt"], 2 * FEATURED_SIZE))
            self._set_featured_queue([row[0] for row in later])

    def featured(self):
        with self.lock:
            queue = self._get_meta("featuredQueue", [])
            published = {row[0] for row in self.connection.execute("SELECT id FROM projects WHERE status='published'")}
            pins = [key if key in published else None for key in self._get_meta("featuredPins", [None] * FEATURED_SIZE)]
            automatic = [key for key in queue if key in published]
            available = iter(key for key in automatic if key not in pins)
            ids = [key or next(available, None) for key in pins]
            return {"ids": [key for key in ids if key], "pins": pins, "automaticIds": automatic,
                    "revision": self._get_meta("featuredRevision", 0)}

    def update_featured(self, data):
        if (not isinstance(data, dict) or set(data) != {"revision", "pins"} or type(data["revision"]) is not int
                or not isinstance(data["pins"], list) or len(data["pins"]) != FEATURED_SIZE):
            raise DiscoveryError("invalid_featured", "首页大屏需要 5 个位置和当前版本。", "请重新加载大屏设置后再保存。", field="pins")
        pins = data["pins"]
        with self.lock, self.connection:
            current = self.featured()
            for i, key in enumerate(pins):
                if key is None:
                    continue
                if not isinstance(key, str) or not self.is_published(key):
                    raise DiscoveryError("featured_unavailable", "第 %d 位没有可用的已收录项目。" % (i + 1),
                                         "请选择已收录的项目或改为自动。", field="pins.%d" % i)
                if key in pins[:i]:
                    raise DiscoveryError("duplicate_featured", "第 %d 位和第 %d 位选了同一项目。" % (pins.index(key) + 1, i + 1),
                                         "请更换其中一个项目或改为自动。", field="pins.%d" % i)
            if pins != current["pins"]:
                if data["revision"] != current["revision"]:
                    raise DiscoveryError("featured_conflict", "首页大屏设置已在其他窗口修改，本次未保存。",
                                         "请查看最新设置，重新选择后再保存。", field="revision", status=409)
                self.connection.executemany("INSERT OR REPLACE INTO meta VALUES (?,?)",
                                            [("featuredPins", _json(pins)), ("featuredRevision", _json(current["revision"] + 1))])
                self._bump_version()
            return {"featured": self.featured(), "catalogVersion": self._get_meta("catalogVersion")}

    def is_published(self, project_id):
        with self.lock:
            return self.connection.execute("SELECT 1 FROM projects WHERE id=? AND status='published'",
                                           (project_id,)).fetchone() is not None

    def published_repository(self, project_id):
        with self.lock:
            row = self.connection.execute(
                "SELECT repo_key FROM projects WHERE id=? AND status='published'", (project_id,)
            ).fetchone()
        return row["repo_key"] if row else None

    def known_repositories(self):
        with self.lock:
            return [row[0] for row in self.connection.execute("SELECT repo_key FROM projects")]

    def candidates(self):
        with self.lock:
            rows = self.connection.execute("""SELECT * FROM projects WHERE status!='published'
                ORDER BY CAST(json_extract(evaluation_json,'$.score') AS REAL) DESC,
                         repo_key COLLATE NOCASE""").fetchall()
            return {"items": [{"id": row["id"], "project": json.loads(row["project_json"]),
                               "repository": json.loads(row["repository_json"]), "evaluation": json.loads(row["evaluation_json"]),
                               "status": row["status"]} for row in rows]}

    def upsert_result(self, project, repository, evaluation, github_id=None, job=None):
        repo_key = repository["fullName"].lower()
        github_id = str(github_id) if github_id is not None else None
        with self.lock, self.connection:
            row = self.connection.execute("SELECT * FROM projects WHERE repo_key=? OR (? IS NOT NULL AND github_id=?)", (repo_key, github_id, github_id)).fetchone()
            if row and row["github_id"] and github_id and row["github_id"] != github_id:
                raise DiscoveryError("repository_replaced", "同名仓库的 GitHub 编号已变化，保留了原项目。",
                                     "请核对原仓库是否改名，先采集原仓库的新地址，再重试。", status=409)
            # Scoring never grants publication. Only publish() can promote a candidate.
            status = row["status"] if row else "candidate"
            evaluation = dict(evaluation, decision="published" if status == "published" else "candidate")
            if not row or not row["is_seed"]:
                project["evaluation"] = evaluation
            if row:
                project["id"] = row["id"]
                project["discoveredAt"] = row["discovered_at"]
                if row["is_seed"]:
                    project = json.loads(row["project_json"])
                self.connection.execute("""UPDATE projects SET repo_key=?,github_id=COALESCE(?,github_id),
                    project_json=?,repository_json=?,evaluation_json=?,status=?,updated_at=? WHERE id=?""",
                    (repo_key, github_id, _json(project), _json(repository), _json(evaluation), status, iso(), row["id"]))
            else:
                self.connection.execute("""INSERT INTO projects
                    (id,repo_key,github_id,project_json,repository_json,evaluation_json,status,is_seed,discovered_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,0,?,?)""", (project["id"], repo_key, github_id, _json(project), _json(repository), _json(evaluation), status, project["discoveredAt"], iso()))
            if status == "published":
                self._bump_version()
            if job is not None:
                # Persist the result with the project. A restart cannot leave it unaccounted for.
                progress = copy.deepcopy(job)
                if status == "published":
                    entry = publication(project, repository, evaluation)
                    if any(item["id"] == entry["id"] for item in progress["updatedProjects"]):
                        progress["counts"]["skipped"] += 1
                    else:
                        progress["updatedProjects"] = ranked(progress["updatedProjects"] + [entry])
                        progress["counts"]["updated"] += 1
                elif status == "dismissed":
                    progress["counts"]["skipped"] += 1
                else:
                    progress["counts"]["candidates"] += 1
                progress["counts"]["processed"] += 1
                progress["done"] += 1
                self._write_job(progress)
        if job is not None:
            job.update(progress)
        return {"status": status, "created": not bool(row), "project": project}

    def publish(self, candidate_id):
        with self.lock, self.connection:
            row = self.connection.execute("SELECT * FROM projects WHERE id=?", (candidate_id,)).fetchone()
            if not row:
                raise DiscoveryError("candidate_not_found", "没有找到这个候选项目。", "请刷新候选列表后重试。", status=404)
            project = json.loads(row["project_json"])
            if row["status"] != "published":
                evaluation = json.loads(row["evaluation_json"])
                evaluation["decision"] = "published"
                project["evaluation"] = evaluation
                self.connection.execute("UPDATE projects SET status='published',project_json=?,evaluation_json=?,updated_at=? WHERE id=?", (_json(project), _json(evaluation), iso(), candidate_id))
                self._set_featured_queue([candidate_id])
                self._bump_version()
            return project

    def dismiss(self, candidate_id):
        with self.lock, self.connection:
            row = self.connection.execute("SELECT status FROM projects WHERE id=?", (candidate_id,)).fetchone()
            if not row:
                raise DiscoveryError("candidate_not_found", "没有找到这个候选项目。", "请刷新候选列表后重试。", status=404)
            if row["status"] == "published":
                raise DiscoveryError("already_published", "这个项目已经收录，不能作为候选暂不收录。", "请刷新目录查看该项目。", status=409)
            self.connection.execute("UPDATE projects SET status='dismissed',updated_at=? WHERE id=?", (iso(), candidate_id))
            return {"id": candidate_id, "status": "dismissed"}

    def _active_job(self):
        row = self.connection.execute("SELECT payload FROM jobs WHERE state IN ('queued','running') LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None

    def active_job(self):
        with self.lock:
            return self._active_job()

    def last_job(self):
        with self.lock:
            row = self.connection.execute("SELECT payload FROM jobs ORDER BY rowid DESC LIMIT 1").fetchone()
            job = json.loads(row[0]) if row else None
            if job and "publishedProjects" not in job:
                for entry in self._get_meta("recentPublications", []):
                    if entry["id"] == job["id"]:
                        job["publishedProjects"] = entry["publishedProjects"]
            return job

    def create_or_reuse_job(self, job, key, signature):
        with self.lock, self.connection:
            if key:
                row = self.connection.execute("SELECT signature,payload FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
                if row:
                    if row["signature"] != signature:
                        raise DiscoveryError("idempotency_conflict", "这个请求编号已用于另一批仓库。", "请使用新的请求编号重新提交。", field="Idempotency-Key", status=409)
                    return json.loads(row["payload"]), False
            active = self._active_job()
            if active:
                return active, False
            self.connection.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?)", (job["id"], job["state"], key, signature, _json(job), job["createdAt"]))
            return job, True

    def get_job(self, job_id):
        with self.lock:
            row = self.connection.execute("SELECT payload FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not row:
                raise DiscoveryError("job_not_found", "没有找到这次更新任务。", "请刷新内容更新页查看当前任务。", status=404)
            return json.loads(row[0])

    def _write_job(self, job):
        self.connection.execute("UPDATE jobs SET state=?,payload=? WHERE id=?", (job["state"], _json(job), job["id"]))

    def save_job(self, job):
        with self.lock, self.connection:
            self._write_job(job)
            if job["state"] in ("completed", "partial", "interrupted"):
                self._remember_batch(job)

    def recover_jobs(self):
        with self.lock, self.connection:
            rows = self.connection.execute("SELECT payload FROM jobs WHERE state IN ('queued','running')").fetchall()
            for row in rows:
                job = json.loads(row[0])
                job.update(state="interrupted", phase="interrupted", finishedAt=iso())
                job["errors"].append({"code": "service_restarted", "message": "上次服务停止时这批任务尚未完成，已成功内容已保留。", "action": "请重新运行更新，仓库会自动去重。"})
                self._write_job(job)
                self._remember_batch(job)
