"""SQLite schema v1; all mutations use transactions and backups are online snapshots."""
import copy
import json
import re
import sqlite3
import threading
import uuid
from datetime import timedelta
from pathlib import Path

from .config import DEFAULT_SETTINGS
from .content import parse_repository
from .errors import DiscoveryError
from .timeutil import iso, parse_iso, utcnow


SCHEMA_VERSION = 1
FEATURED_SIZE = 5


def publication(project, repository, evaluation):
    return {"id": project["id"], "name": project["name"], "fullName": repository["fullName"],
            "stars": repository.get("stars"), "score": evaluation.get("score")}


def ranked(items):
    return sorted(items, key=lambda item: (-(item["stars"] or 0), item["fullName"].lower()))


def has_cover(project):
    for media in project.get("media", []):
        if media.get("unavailable"):
            continue
        url = media.get("poster") or (media.get("url") if media.get("kind") in ("image", "gif") else "")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            return True
    return False


def lower_priority(project, repository):
    return not has_cover(project) and (repository.get("stars") or 0) <= 200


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

    def record_trending(self, entries):
        """Keep a dated observation for review, including already known repositories."""
        with self.lock, self.connection:
            published = {row[0] for row in self.connection.execute(
                "SELECT github_id FROM projects WHERE status='published' AND github_id IS NOT NULL")}
            for ident, signal in entries.items():
                self.connection.execute("INSERT OR REPLACE INTO meta VALUES (?,?)",
                                        ("trending:" + ident, _json(signal)))
            # Keep historical evidence for the review queue, expire unused feed records.
            self.connection.execute("""DELETE FROM meta WHERE key LIKE 'trending:%'
                AND key NOT IN (SELECT 'trending:' || github_id FROM projects WHERE github_id IS NOT NULL)
                AND json_extract(value,'$.checkedAt') < ?""", (iso(utcnow() - timedelta(days=1)),))
            if published.intersection(entries):
                self._bump_version()

    def _remember_stars(self, key, previous, current):
        # Called only inside the transaction replacing this exact published snapshot.
        old = parse_iso(previous.get("starsCheckedAt") or previous.get("checkedAt"))
        stamp = parse_iso(current.get("starsCheckedAt") or current.get("checkedAt"))
        count = previous.get("stars")
        if not stamp or not old or type(count) is not int or count < 0 or stamp <= old:
            return
        samples = self._get_meta("stars:" + key, {})
        samples[iso(old)] = count
        cutoff = iso(stamp - timedelta(hours=27))
        samples = {t: samples[t] for t in sorted(samples)[-64:] if t >= cutoff}
        self.connection.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", ("stars:" + key, _json(samples)))

    @staticmethod
    def _rising(row, repo, now):
        end = parse_iso(repo.get("starsCheckedAt") or repo.get("checkedAt"))
        if end and timedelta() <= now - end < timedelta(hours=12) and type(repo.get("stars")) is int:
            samples = json.loads(row["samples"] or "{}")
            target = end - timedelta(days=1)
            if samples:
                start = min(samples, key=lambda stamp: abs(target - parse_iso(stamp)))
                if abs(target - parse_iso(start)) <= timedelta(hours=3):
                    gain = repo["stars"] - samples[start]
                    if gain > 0:
                        return {"gain": gain, "since": start, "checkedAt": iso(end), "source": "snapshots"}
                    return None
        if row["trending"]:
            signal = json.loads(row["trending"])
            if timedelta() <= now - parse_iso(signal["checkedAt"]) < timedelta(days=1):
                return signal
        return None

    def star_targets(self):
        with self.lock:
            pins = set(self._get_meta("featuredPins", []))
            rows = self.connection.execute("""SELECT id,repo_key,github_id,repository_json
                FROM projects WHERE status='published' ORDER BY rowid""")
            return [dict(row, pinned=row["id"] in pins) for row in rows]

    def save_star_batch(self, updates, progress):
        """Skip a stale response if a simultaneous full collection replaced the snapshot."""
        with self.lock, self.connection:
            saved = 0
            for target, stars, checked_at in updates:
                if type(stars) is not int or stars < 0:
                    raise ValueError("Invalid Star count")
                previous = json.loads(target["repository_json"])
                repository = dict(previous, stars=stars, starsCheckedAt=checked_at)
                changed = self.connection.execute("""UPDATE projects SET repository_json=?
                    WHERE id=? AND status='published' AND repo_key=? AND github_id IS ?
                      AND repository_json=?""", (_json(repository), target["id"], target["repo_key"],
                                                 target["github_id"], target["repository_json"])).rowcount
                if changed:
                    saved += 1
                    self._remember_stars(target["id"], previous, repository)
            if saved:
                self._bump_version()
            self.connection.execute("INSERT OR REPLACE INTO meta VALUES ('starRefresh',?)", (_json(progress),))
            return saved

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

    def initialize_reviews(self):
        """Do not infer publication dates from creation, discovery or metadata refreshes."""
        with self.lock, self.connection:
            observed = iso()
            self.connection.execute("""INSERT OR IGNORE INTO meta(key,value)
                SELECT 'review:' || id, ? FROM projects WHERE status='published'""",
                (_json({"observedAt": observed, "revision": 0}),))

    def _reviews(self):
        return {key[7:]: json.loads(value) for key, value in self.connection.execute(
            "SELECT key,value FROM meta WHERE key LIKE 'review:%'")}

    def reviews(self, now=None):
        with self.lock:
            now = now or utcnow()
            items = []
            for key, record in self._reviews().items():
                since = record.get("reviewedAt") or record.get("publishedAt") or record["observedAt"]
                due = parse_iso(since) + timedelta(days=30)
                items.append(dict(record, id=key, dueAt=iso(due), due=not record.get("archivedAt") and due <= now))
            return {"items": items}

    def review(self, data, now=None):
        if (not isinstance(data, dict) or set(data) != {"id", "action", "revision"}
                or not isinstance(data["id"], str) or type(data["revision"]) is not int
                or data["action"] not in ("keep", "archive", "restore")):
            raise DiscoveryError("invalid_review", "复查缺少有效的项目、操作或版本。",
                                 "请刷新复查列表，选择继续推荐、归档或恢复。", field="review")
        key, action = data["id"], data["action"]
        with self.lock, self.connection:
            item = self._get_meta("review:" + key)
            if not item or not self.is_published(key):
                raise DiscoveryError("review_missing", "项目尚未收录。", "请刷新已收录项目。", status=404)
            if item["revision"] != data["revision"]:
                if item["revision"] == data["revision"] + 1 and item.get("action") == action:
                    return item
                raise DiscoveryError("review_conflict", "该项目已在其他窗口复查。", "请刷新后再操作。", status=409)
            if action == "archive" and key in self._get_meta("featuredPins", []):
                raise DiscoveryError("review_pinned", "这个项目固定在首页大屏。", "请先取消固定并保存大屏，再归档。", status=409)
            if bool(item.get("archivedAt")) != (action == "restore"):
                raise DiscoveryError("review_conflict", "项目当前状态不支持这个操作。", "请刷新复查列表。", status=409)
            stamp = iso(now or utcnow())
            item.update(action=action, revision=item["revision"]+1, reviewedAt=stamp,
                        archivedAt=stamp if action == "archive" else None)
            self.connection.execute("UPDATE meta SET value=? WHERE key=?", (_json(item), "review:" + key))
            self.connection.execute("INSERT INTO meta VALUES (?,?)",
                                    ("reviewLog:" + key + ":" + str(item["revision"]), _json(item)))
            if action != "keep":
                self._bump_version()
            return item

    def catalog(self):
        with self.lock:
            rows = self.connection.execute("""SELECT p.*, s.value AS samples, t.value AS trending
                FROM projects p LEFT JOIN meta s ON s.key='stars:' || p.id
                LEFT JOIN meta t ON t.key='trending:' || p.github_id
                WHERE p.status='published' ORDER BY p.is_seed DESC,p.rowid""").fetchall()
            reviews = self._reviews()
            projects = [json.loads(row["project_json"]) for row in rows]
            for project in projects:
                if reviews.get(project["id"], {}).get("archivedAt"):
                    project["archived"] = True
            repositories = {}
            now = utcnow()
            for row in rows:
                repo = repositories[row["id"]] = json.loads(row["repository_json"])
                signal = self._rising(row, repo, now)
                if signal:
                    repo["rising"] = signal
            return {"projects": projects,
                    "featuredIds": self.featured()["ids"],
                    "repositories": repositories,
                    "checkedAt": max((repo.get("checkedAt") or "" for repo in repositories.values()), default="") or None,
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
            reviews = self._reviews()
            rows = self.connection.execute("""SELECT id,project_json,repository_json FROM projects
                WHERE status='published' ORDER BY is_seed, rowid DESC""")
            published = {row["id"]: row for row in rows if not reviews.get(row["id"], {}).get("archivedAt")}
            pins = [key if key in published else None for key in self._get_meta("featuredPins", [None] * FEATURED_SIZE)]
            automatic = [key for key in dict.fromkeys(queue + list(published)) if key in published]
            automatic.sort(key=lambda key: lower_priority(json.loads(published[key]["project_json"]),
                                                          json.loads(published[key]["repository_json"])))
            automatic = automatic[:2 * FEATURED_SIZE]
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
                if self._get_meta("review:" + key, {}).get("archivedAt"):
                    raise DiscoveryError("featured_archived", "第 %d 位的项目已归档。" % (i + 1),
                                         "请先恢复推荐，或选择其他项目。", field="pins.%d" % i, status=409)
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
            return dict(self.connection.execute("SELECT repo_key,github_id FROM projects"))

    def candidates(self):
        with self.lock:
            rows = self.connection.execute("""SELECT p.*, t.value AS trending FROM projects p
                LEFT JOIN meta t ON t.key='trending:' || p.github_id WHERE p.status!='published'
                ORDER BY CAST(json_extract(evaluation_json,'$.score') AS REAL) DESC,
                         repo_key COLLATE NOCASE""").fetchall()
            items = [{"id": row["id"], "project": json.loads(row["project_json"]),
                      "repository": json.loads(row["repository_json"]), "evaluation": json.loads(row["evaluation_json"]),
                      "status": row["status"]} for row in rows]
            for row, item in zip(rows, items):
                if row["trending"]:
                    item["trending"] = json.loads(row["trending"])
            # Keep the existing score order within each tier, then prefer more stars on ties.
            items.sort(key=lambda item: (lower_priority(item["project"], item["repository"]),
                                         -(item["evaluation"].get("score") or 0),
                                         -(item["repository"].get("stars") or 0)))
            return {"items": items}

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
                if status == "published":
                    previous = json.loads(row["repository_json"])
                    if row["github_id"] or (previous.get("createdAt") and previous["createdAt"] == repository.get("createdAt")):
                        self._remember_stars(row["id"], previous, repository)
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
                    if github_id and "trending" in progress:
                        signal = self._get_meta("trending:" + github_id)
                        if signal and signal["checkedAt"] == progress["trending"]["checkedAt"]:
                            progress["trending"]["candidates"] += 1
                if status != "published" and len(job.get("repositories") or []) == 1:
                    progress["submission"] = {"id": project["id"], "name": project["name"], "status": status}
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
                stamp = iso()
                self.connection.execute("UPDATE projects SET status='published',project_json=?,evaluation_json=?,updated_at=? WHERE id=?", (_json(project), _json(evaluation), stamp, candidate_id))
                self.connection.execute("INSERT OR IGNORE INTO meta VALUES (?,?)",
                                        ("review:" + candidate_id, _json({"publishedAt": stamp, "revision": 0})))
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

    def create_or_reuse_job(self, job, key, signature, *, next_run=None):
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
            if next_run is not None:
                self.connection.execute("INSERT OR REPLACE INTO meta VALUES ('nextRunAt',?)", (_json(next_run),))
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
