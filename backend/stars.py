"""Periodic read-only GitHub statistics for the published catalogue."""
import json
import sys
from datetime import timedelta

from .errors import DiscoveryError
from .github import GitHubClient
from .net import SafeHttpClient
from .timeutil import iso, parse_iso, utcnow


class StarRefresher:
    def __init__(self, store, config, *, github=None, clock=utcnow):
        self.store = store
        self.clock = clock
        # Keep discovery's request accounting independent and leave headroom for downloads.
        self.batch, self.interval = (12, 5) if config.github_token else (6, 15)
        self.github = github or GitHubClient(
            SafeHttpClient(timeout=config.timeout, max_bytes=config.max_bytes, retries=0),
            token=config.github_token, max_requests=self.batch)

    def run(self, stopped):
        while not stopped.is_set():
            try:
                self.refresh(stopped)
            except Exception as exc:
                # Do not log provider responses, credentials or request headers.
                print("star refresh failed", type(exc).__name__, file=sys.stderr)
            stopped.wait(60)

    def refresh(self, stopped=None):
        now = self.clock()
        progress = self.store.get_meta("starRefresh", {})
        if (parse_iso(progress.get("nextAt")) or now) > now or self.store.active_job():
            return 0
        due = []
        retry = {}
        for row in self.store.star_targets():
            key = row["id"]
            until = parse_iso(progress.get("retry", {}).get(key))
            if until and until > now:
                retry[key] = iso(until)
                continue
            repo = json.loads(row["repository_json"])
            last = parse_iso(repo.get("starsCheckedAt")) or parse_iso(repo.get("checkedAt"))
            if not last or last + timedelta(hours=1 if row["pinned"] else 6) <= now:
                due.append((not row["pinned"], last.timestamp() if last else 0, key, row, repo.get("createdAt")))
        if not due:
            return 0

        self.github.begin_batch()
        updates = []
        resume = now + timedelta(minutes=self.interval)
        failure = None
        for _, _, key, row, created_at in sorted(due)[:self.batch]:
            if (stopped and stopped.is_set()) or self.store.active_job():
                break
            try:
                count = self.github.star_count(row["repo_key"], row["github_id"], created_at)
                updates.append((row, count, iso(self.clock())))
            except DiscoveryError as exc:
                failure = exc.code
                if exc.code in ("github_rate_limit", "github_token_invalid", "request_budget"):
                    backoff = parse_iso(exc.retry_at) or (now + timedelta(hours=1))
                    resume = max(resume, backoff + timedelta(seconds=30))
                    break
                retry[key] = iso(now + timedelta(hours=6 if exc.code in (
                    "repository_private", "repository_replaced", "repository_not_found") else 1))
        return self.store.save_star_batch(updates, {"nextAt": iso(resume), "retry": retry,
                                                    "lastRunAt": iso(now), "lastError": failure})
