import copy
import hashlib
import json
import re
import shutil
import threading
import uuid
from datetime import timedelta

from .config import DEFAULT_SETTINGS
from .content import parse_repository
from .errors import DiscoveryError
from .github import GitHubClient, repository_snapshot
from .guides import display_project, load_guides
from .model import ModelEvaluator
from .localization import ChineseLocalizer
from .net import SafeHttpClient
from .previews import PreviewCache
from .releases import ReleaseLookup
from .scoring import build_project, evaluate
from .store import Store
from .timeutil import iso, parse_iso, utcnow


def validate_settings(changes, current):
    if not isinstance(changes, dict):
        raise DiscoveryError("invalid_settings", "设置必须是 JSON 对象。", "请保留当前输入并重新提交设置。", field="settings")
    unknown = sorted(set(changes) - set(DEFAULT_SETTINGS))
    if unknown:
        raise DiscoveryError("unknown_setting", "不支持设置字段 %s。" % unknown[0], "请只提交页面提供的非秘密设置，密钥应在本机 .env 配置。", field=unknown[0])
    result = copy.deepcopy(current)
    result.update(changes)
    if result["cadence"] not in ("weekly", "monthly", "manual"):
        raise DiscoveryError("invalid_cadence", "更新周期只能选择每周、每30天或仅手动。", "请选择一个页面提供的周期后重试。", field="cadence")
    if type(result["threshold"]) is not int or not 0 <= result["threshold"] <= 100:
        raise DiscoveryError("invalid_threshold", "收录门槛必须是 0 至 100 的整数。", "请填写例如 70 的整数后重试，当前输入尚未保存。", field="threshold")
    if type(result["maxRepos"]) is not int or not 1 <= result["maxRepos"] <= 12:
        raise DiscoveryError("invalid_max_repos", "每批仓库数量必须是 1 至 12 的整数。", "请缩小批量后重试，避免耗尽 GitHub 请求额度。", field="maxRepos")
    if type(result["autoPublish"]) is not bool:
        raise DiscoveryError("invalid_auto_publish", "自动收录设置必须是 true 或 false。", "请使用自动收录开关重新提交。", field="autoPublish")
    queries = result["queries"]
    if (not isinstance(queries, list) or not 1 <= len(queries) <= 5
            or any(not isinstance(query, str) or not 3 <= len(query.strip()) <= 250
                   or any(ord(char) < 32 for char in query) for query in queries)):
        raise DiscoveryError("invalid_queries", "主题查询需要 1 至 5 条，每条 3 至 250 字。", "请保留至少一条 GitHub 主题查询；可使用 {recent} 代表最近90天日期。", field="queries")
    result["queries"] = list(dict.fromkeys(query.strip() for query in queries))
    return result


class DiscoveryService:
    def __init__(self, config, github=None, store=None, model=None, localizer=None):
        self.config = config
        self.store = store or Store(config.database_path)
        self.store.import_seeds(config.root / "dist")
        self.releases = ReleaseLookup()
        self.store.initialize_featured()
        self.store.recover_jobs()
        self.guides = load_guides(config.root / "src/project-guides.json")
        self.github = github or GitHubClient(SafeHttpClient(timeout=config.timeout, max_bytes=config.max_bytes), token=config.github_token)
        self.model = model if model is not None else (ModelEvaluator(config) if config.model_configured else None)
        self.localizer = localizer
        if self.localizer is None and config.translation_enabled:
            self.localizer = ChineseLocalizer(config.database_path.parent / "chinese-cache.sqlite3",
                                              config.root / "src/chinese-translations.json", self.store.touch_catalog)
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stopped = threading.Event()
        self.worker = None
        self.previews = PreviewCache(config.database_path.parent / "previews")
        self.preview_worker = None
        self.closed = False
        if self.store.get_meta("nextRunAt", "missing") == "missing":
            self.store.set_meta({"nextRunAt": self._next_run(utcnow()), "lastRunAt": None})

    def _next_run(self, now, settings=None):
        cadence = (settings or self.store.get_meta("settings"))["cadence"]
        return None if cadence == "manual" else iso(now + timedelta(days=7 if cadence == "weekly" else 30))

    def start(self, *, previews=False):
        if previews and self.preview_worker is None and shutil.which("ffmpeg"):
            self.preview_worker = self.previews.start(self.store, self.stopped, self.catalog)
        if self.worker is None:
            self.worker = threading.Thread(target=self._loop, name="atlas-discovery", daemon=True)
            self.worker.start()

    def close(self):
        if self.closed:
            return
        self.stopped.set()
        self.wake.set()
        if self.preview_worker:
            self.preview_worker.join(timeout=2)
        if self.worker and self.worker is not threading.current_thread():
            self.worker.join(timeout=self.config.timeout + 2)
        # An in-flight daemon must not use a closed connection. The process will
        # close it on exit; restart recovery marks remaining work interrupted.
        if not any(thread and thread.is_alive() for thread in (self.worker, self.preview_worker)):
            if self.localizer:
                self.localizer.close()
            self.store.close()
        self.closed = True

    def status(self):
        with self.store.lock:
            snapshot = {"settings": self.store.get_meta("settings"), "nextRunAt": self.store.get_meta("nextRunAt"),
                        "lastRunAt": self.store.get_meta("lastRunAt"), "activeJob": self.store.active_job(),
                        "lastJob": self.store.last_job(), "catalogVersion": self.store.get_meta("catalogVersion", 1),
                        "featured": self.store.featured(), "recentPublications": self.store.get_meta("recentPublications", [])}
        return {**snapshot,
                "githubTokenConfigured": bool(self.config.github_token), "modelConfigured": self.config.model_configured,
                "scoringMode": "model" if self.config.model_configured else "rules",
                "translations": self.localizer.status() if self.localizer else {"enabled": False}}

    def _display(self, project):
        project = display_project(project, self.guides)
        return self.localizer.project(project) if self.localizer else project

    def catalog(self):
        result = self.store.catalog()
        result["projects"] = [self._display(project) for project in result["projects"]]
        self.previews.decorate(result)
        return result

    def downloads(self, project_id):
        repo = self.store.published_repository(project_id)
        if not repo:
            raise DiscoveryError("project_not_found", "没有找到这个已收录项目。", "请返回项目列表重新选择。", status=404)
        return self.releases.lookup(repo)

    def candidates(self):
        result = self.store.candidates()
        for item in result["items"]:
            item["project"] = self._display(item["project"])
        return result

    def get_job(self, job_id):
        return self.store.get_job(job_id)

    def publish(self, candidate_id):
        return self.store.publish(candidate_id)

    def dismiss(self, candidate_id):
        return self.store.dismiss(candidate_id)

    def update_settings(self, changes, now=None):
        with self.lock:
            old = self.store.get_meta("settings")
            settings = validate_settings(changes, old)
            values = {"settings": settings}
            if settings["cadence"] != old["cadence"]:
                values["nextRunAt"] = self._next_run(now or utcnow(), settings)
            self.store.set_meta(values)
            return self.status()

    def submit(self, payload=None, idempotency_key=None, trigger="manual", now=None):
        payload = {} if payload is None else payload
        if not isinstance(payload, dict) or set(payload) - {"repositories"}:
            raise DiscoveryError("invalid_run_payload", "更新请求只接受 repositories 字段。", "请提交仓库列表，或提交空对象运行主题发现。", field="repositories")
        if idempotency_key is not None and (not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key) <= 128 or not all(32 < ord(c) < 127 for c in idempotency_key)):
            raise DiscoveryError("invalid_idempotency_key", "请求编号需要 1 至 128 个可打印英文字符。", "请重新生成请求编号后提交。", field="Idempotency-Key")
        with self.lock:
            settings = self.store.get_meta("settings")
            repositories = payload.get("repositories")
            skipped = 0
            if repositories is not None:
                if not isinstance(repositories, list) or not 1 <= len(repositories) <= settings["maxRepos"]:
                    raise DiscoveryError("invalid_repositories", "本次需要填写 1 至 %s 个 GitHub 仓库。" % settings["maxRepos"], "请减少仓库数量后重试，或留空使用主题发现。", field="repositories")
                unique = {}
                for value in repositories:
                    full_name = parse_repository(value)
                    unique.setdefault(full_name.lower(), full_name)
                skipped = len(repositories) - len(unique)
                repositories = list(unique.values())
            signature = hashlib.sha256(json.dumps({"repositories": repositories}, sort_keys=True).encode()).hexdigest()
            now = now or utcnow()
            job = {"id": uuid.uuid4().hex, "state": "queued", "phase": "queued", "done": 0,
                   "total": len(repositories) if repositories is not None else 0,
                   "counts": {"discovered": len(repositories) if repositories is not None else 0, "processed": 0,
                              "published": 0, "updated": 0, "candidates": 0, "skipped": skipped, "failed": 0},
                   "publishedProjects": [], "updatedProjects": [],
                   "errors": [], "startedAt": None, "finishedAt": None, "createdAt": iso(now),
                   "trigger": trigger, "repositories": repositories, "settings": settings}
            result = self.store.create_or_reuse_job(job, idempotency_key, signature)
            if result[1]:
                self.wake.set()
            return result

    def check_schedule(self, now=None):
        with self.lock:
            now = now or utcnow()
            next_run = parse_iso(self.store.get_meta("nextRunAt"))
            if not next_run or now < next_run or self.store.active_job():
                return False
            job, created = self.submit({}, "schedule-" + iso(next_run), trigger="schedule", now=now)
            if created:
                self.store.set_meta({"nextRunAt": self._next_run(now)})
            return created

    def _loop(self):
        while not self.stopped.is_set():
            try:
                self.check_schedule()
                job = self.store.active_job()
                if job and job["state"] == "queued":
                    self.execute(job["id"])
                    continue
                if self.localizer:
                    self.localizer.process_one()
            except Exception:
                # Job errors are recorded by execute. Keep scheduler alive after
                # a transient local database error without printing secrets.
                pass
            self.wake.wait(5 if self.localizer else 15)
            self.wake.clear()

    def _error(self, job, exc, repository=None):
        if not isinstance(exc, DiscoveryError):
            exc = DiscoveryError("collection_error", "这个仓库采集未完成，已成功结果已保留。", "请稍后重试该仓库；若持续失败，请查看本地后台版本。", status=500)
        error = exc.as_dict()
        if repository:
            error.update(repo=repository, repository=repository)
        job["errors"].append(error)
        job["counts"]["failed"] += 1

    def execute(self, job_id):
        with self.lock:
            job = self.store.get_job(job_id)
            if job["state"] != "queued":
                return job
            job.update(state="running", phase="searching" if job["repositories"] is None else "collecting", startedAt=iso())
            self.store.save_job(job)
        settings = job["settings"]
        self.github.begin_batch()
        try:
            self.store.backup(label="before-run")
            if job["repositories"] is None:
                items = self.github.search(settings["queries"], settings["maxRepos"], known=self.store.known_repositories())
                targets = [(item["full_name"], item) for item in items]
            else:
                targets = [(name, None) for name in job["repositories"]]
            job["total"] = len(targets)
            job["counts"]["discovered"] = len(targets)
            self.store.save_job(job)
            for full_name, metadata in targets:
                if self.stopped.is_set():
                    job.update(state="interrupted", phase="interrupted")
                    break
                job.update(phase="collecting", currentRepository=full_name)
                self.store.save_job(job)
                try:
                    collected = self.github.collect(full_name, metadata=metadata)
                    job["phase"] = "scoring"
                    self.store.save_job(job)
                    evaluation = evaluate(collected["metadata"], collected["readme"], collected["media"], collected["liveDemos"],
                                          threshold=settings["threshold"], auto_publish=settings["autoPublish"], model=self.model)
                    evaluation["weaknesses"].extend(collected.get("warnings", []))
                    project = build_project(collected, evaluation)
                    repository = repository_snapshot(collected["metadata"])
                    result = self.store.upsert_result(project, repository, evaluation,
                                                      github_id=collected["metadata"].get("id"), job=job)
                except Exception as exc:
                    self._error(job, exc, full_name)
                    # Stop further API requests immediately after a rate limit;
                    # mark every pending target so progress remains truthful.
                    if isinstance(exc, DiscoveryError) and exc.code in ("github_rate_limit", "request_budget", "github_token_invalid"):
                        pending = targets[job["done"] + 1:]
                        for pending_name, _ in pending:
                            self._error(job, DiscoveryError("batch_stopped", "为保留 GitHub 额度，这个仓库尚未请求。", "请在额度恢复后重新运行。", retry_at=exc.retry_at), pending_name)
                        job["done"] += len(pending)
                        job["done"] += 1
                        self.store.save_job(job)
                        break
                    job["done"] += 1
                    self.store.save_job(job)
                    continue
                if self.localizer:
                    try:
                        self._display(result["project"])
                        self.localizer.process_one(preferred=project["subtitle"])
                    except Exception:
                        # Publication is committed. The background translator can retry independently.
                        pass
        except Exception as exc:
            self._error(job, exc)
        if job["state"] != "interrupted":
            job["state"] = ("partial" if job["counts"]["processed"] else "failed") if job["errors"] else "completed"
        job.update(phase=job["state"], finishedAt=iso())
        job.pop("currentRepository", None)
        self.store.save_job(job)
        self.store.set_meta({"lastRunAt": job["finishedAt"], "nextRunAt": self._next_run(utcnow())})
        return job
