"""Anonymous traffic counters. Keep daily and hourly aggregates, never the browsing trail."""

import hashlib
import os
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .errors import DiscoveryError


BEIJING = timezone(timedelta(hours=8))
WINDOWS = (1, 7, 30)
VISIT_GAP = 30 * 60
SOURCES = ("direct", "github", "search", "ai", "other")
ENGINES = ("yahoo_jp", "naver", "daum", "google", "bing", "baidu", "yahoo", "duckduckgo", "other")
KINDS = ("view", "project", "download", "repository")
DEVICES = ("desktop", "phone", "tablet", "unknown")
BROWSERS = ("wechat", "edge", "firefox", "chrome", "safari", "samsung", "opera",
            "qq", "uc", "webview", "other", "unknown")
IDENTIFIER = re.compile(r"(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})", re.I)
INCREMENT = """
    views = views + excluded.views,
    projects = projects + excluded.projects,
    downloads = downloads + excluded.downloads,
    repositories = repositories + excluded.repositories
"""
COUNTS = """
    COUNT(DISTINCT visitor) AS visitors,
    COUNT(DISTINCT CASE WHEN projects + downloads + repositories > 0 THEN visitor END) AS engaged,
    COALESCE(SUM(views), 0) AS views,
    COALESCE(SUM(projects), 0) AS projects,
    COALESCE(SUM(downloads), 0) AS downloads,
    COALESCE(SUM(repositories), 0) AS repositories
    FROM traffic WHERE day BETWEEN ? AND ?
"""


def _identifier(payload, field, label):
    value = payload.get(field)
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise DiscoveryError("invalid_traffic_id", label + "格式不正确，本次未计入。",
                             "请使用 32 位十六进制随机值或标准 UUID。", field=field)
    return bytes.fromhex(value.replace("-", ""))


def _prune(db, today):
    # Bound each write even after a long idle period. Queries always filter by day.
    cutoff = (today - timedelta(days=max(WINDOWS) - 1)).isoformat()
    for table in ("receipts", "traffic", "audience", "traffic_engine", "traffic_hourly",
                  "return_last", "return_daily", "return_hourly"):
        db.execute(f"""DELETE FROM {table} WHERE rowid IN
                    (SELECT rowid FROM {table} WHERE day < ? ORDER BY day LIMIT 512)""", (cutoff,))
    return cutoff


def _record_visit(db, day, hour, timestamp, cutoff, digest, hourly_digest):
    # Only the most recent event needs an exact time. Never infer a return
    # from a legacy daily counter, an expired row awaiting pruning or a retry.
    previous = db.execute("SELECT last_seen FROM return_last WHERE visitor=? AND day>=?",
                          (digest, cutoff)).fetchone()
    returned = previous is not None and timestamp - previous[0] >= VISIT_GAP
    db.execute("""INSERT INTO return_last(visitor, day, last_seen) VALUES(?, ?, ?)
                  ON CONFLICT(visitor) DO UPDATE SET day=excluded.day, last_seen=excluded.last_seen
                  WHERE excluded.last_seen > return_last.last_seen""", (digest, day, timestamp))
    # Deduplicate independently at each granularity. A continuing visit
    # crossing an hour or midnight does not carry the return flag forward.
    db.execute("""INSERT INTO return_daily(day, visitor, has_return) VALUES(?, ?, ?)
                  ON CONFLICT(day, visitor) DO UPDATE SET has_return=1
                  WHERE excluded.has_return=1 AND has_return=0""", (day, digest, returned))
    db.execute("""INSERT INTO return_hourly(day, hour, visitor, has_return) VALUES(?, ?, ?, ?)
                  ON CONFLICT(day, hour, visitor) DO UPDATE SET has_return=1
                  WHERE excluded.has_return=1 AND has_return=0""", (day, hour, hourly_digest, returned))


class TrafficStore:
    def __init__(self, db_path, *, clock=time.time):
        self.path = Path(db_path)
        self.clock = clock
        self.path.parent.mkdir(exist_ok=True, parents=True)
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        self.path.chmod(0o600)
        now = datetime.fromtimestamp(self.clock(), BEIJING)
        with self._db() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise ValueError("不支持此流量统计数据库版本。")
            db.executescript("""
                PRAGMA journal_mode=WAL;
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS tracking(
                    id INTEGER PRIMARY KEY CHECK(id=1), started TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS receipts(
                    digest BLOB PRIMARY KEY, day TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS receipt_day ON receipts(day);
                CREATE TABLE IF NOT EXISTS traffic(
                    day TEXT NOT NULL, visitor BLOB NOT NULL, source TEXT NOT NULL,
                    views INTEGER NOT NULL, projects INTEGER NOT NULL,
                    downloads INTEGER NOT NULL, repositories INTEGER NOT NULL,
                    PRIMARY KEY(day, visitor, source));
                CREATE TABLE IF NOT EXISTS audience_tracking(
                    id INTEGER PRIMARY KEY CHECK(id=1), started TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audience(
                    day TEXT NOT NULL, visitor BLOB NOT NULL,
                    dimension TEXT NOT NULL, label TEXT NOT NULL,
                    views INTEGER NOT NULL, engaged INTEGER NOT NULL,
                    PRIMARY KEY(day, visitor, dimension, label));
                CREATE TABLE IF NOT EXISTS traffic_engine(
                    day TEXT NOT NULL, visitor BLOB NOT NULL, label TEXT NOT NULL,
                    views INTEGER NOT NULL, engaged INTEGER NOT NULL,
                    PRIMARY KEY(day, visitor, label));
                CREATE TABLE IF NOT EXISTS hourly_tracking(
                    id INTEGER PRIMARY KEY CHECK(id=1), started TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS traffic_hourly(
                    day TEXT NOT NULL, hour INTEGER NOT NULL CHECK(hour BETWEEN 0 AND 23),
                    visitor BLOB NOT NULL, views INTEGER NOT NULL, projects INTEGER NOT NULL,
                    downloads INTEGER NOT NULL, repositories INTEGER NOT NULL,
                    PRIMARY KEY(day, hour, visitor));
                CREATE TABLE IF NOT EXISTS return_tracking(
                    id INTEGER PRIMARY KEY CHECK(id=1), started TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS return_last(
                    visitor BLOB PRIMARY KEY, day TEXT NOT NULL, last_seen REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS return_last_day ON return_last(day);
                CREATE TABLE IF NOT EXISTS return_daily(
                    day TEXT NOT NULL, visitor BLOB NOT NULL, has_return INTEGER NOT NULL,
                    PRIMARY KEY(day, visitor));
                CREATE TABLE IF NOT EXISTS return_hourly(
                    day TEXT NOT NULL, hour INTEGER NOT NULL CHECK(hour BETWEEN 0 AND 23),
                    visitor BLOB NOT NULL, has_return INTEGER NOT NULL,
                    PRIMARY KEY(day, hour, visitor));
                PRAGMA user_version=1;
            """)
            for table in ("tracking", "audience_tracking", "hourly_tracking", "return_tracking"):
                db.execute(f"INSERT OR IGNORE INTO {table} VALUES (1, ?)", (now.isoformat(timespec="seconds"),))
            _prune(db, now.date())

    @contextmanager
    def _db(self):
        try:
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.row_factory = sqlite3.Row
                yield db
        except sqlite3.Error:
            raise DiscoveryError("traffic_unavailable", "流量统计暂时不可用。",
                                 "浏览和下载不受影响，请稍后刷新看板。", status=503) from None

    def record(self, payload, *, region=""):
        if not isinstance(payload, dict) or set(payload) - {"visitorId", "eventId", "kind", "source", "device", "browser", "engine"}:
            raise DiscoveryError("invalid_traffic_fields", "统计数据包含不支持的字段，本次未计入。",
                                 "请只提交 visitorId、eventId、kind、source 和可选的 device、browser、engine。", field="event")
        visitor = _identifier(payload, "visitorId", "访客标识")
        event = _identifier(payload, "eventId", "事件标识")
        kind, source = payload.get("kind"), payload.get("source")
        if kind not in KINDS:
            raise DiscoveryError("invalid_traffic_kind", "统计事件类型不正确，本次未计入。",
                                 "请使用 view、project、download 或 repository。", field="kind")
        if source not in SOURCES:
            raise DiscoveryError("invalid_traffic_source", "访问来源分类不正确，本次未计入。",
                                 "请使用 direct、github、search、ai 或 other。", field="source")
        # Older pages have no device or browser category. Never attribute their
        # events to a later visit or accept a location from the public payload.
        dimensions = {"region": region[:96]}
        if "engine" in payload:
            if source != "search" or payload["engine"] not in ENGINES:
                raise DiscoveryError("invalid_traffic_engine", "搜索引擎与来源不匹配，本次未计入。",
                                     "只在搜索来源提交已支持的引擎分类，其他来源请移除此字段。", field="engine")
        for field, name, choices in (("device", "设备", DEVICES), ("browser", "浏览器", BROWSERS)):
            if field in payload:
                if payload[field] not in choices:
                    raise DiscoveryError("invalid_traffic_" + field, name + "分类不正确，本次未计入。",
                                         "请提交允许的" + name + "分类，无法识别时使用 unknown。", field=field)
                dimensions[field] = payload[field]
        with self._db() as db:
            # Commit the receipt and increment together. Retries within the
            # retention window are harmless across midnight and restarts.
            db.execute("BEGIN IMMEDIATE")
            timestamp = self.clock()
            now = datetime.fromtimestamp(timestamp, BEIJING)
            day = now.date().isoformat()
            cutoff = _prune(db, now.date())
            inserted = db.execute("INSERT OR IGNORE INTO receipts VALUES(?, ?)",
                                  (hashlib.sha256(visitor + event).digest(), day))
            if inserted.rowcount:
                digest = hashlib.sha256(visitor).digest()
                counts = tuple(kind == k for k in KINDS)
                db.execute("""
                    INSERT INTO traffic (day, visitor, source, views, projects, downloads, repositories)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(day, visitor, source) DO UPDATE SET
                """ + INCREMENT, (day, digest, source, *counts))
                # A separate digest per hour deduplicates across sources without a cross-hour identifier.
                bucket = f"hourly/{day}/{now.hour}/".encode("ascii")
                hourly_digest = hashlib.sha256(bucket + visitor).digest()
                db.execute("""
                    INSERT INTO traffic_hourly (day, hour, visitor, views, projects, downloads, repositories)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(day, hour, visitor) DO UPDATE SET
                """ + INCREMENT, (day, now.hour, hourly_digest, *counts))
                _record_visit(db, day, now.hour, timestamp, cutoff, digest, hourly_digest)
                # Older releases assume a closed set of audience dimensions.
                # Keep the optional engine breakdown isolated, in the same receipt transaction.
                if "engine" in payload:
                    db.execute("""
                        INSERT INTO traffic_engine(day, visitor, label, views, engaged)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(day, visitor, label) DO UPDATE SET
                            views = views + excluded.views,
                            engaged = MAX(engaged, excluded.engaged)
                    """, (day, digest, payload["engine"], kind == "view", kind != "view"))
                # Separate marginal counts, without an IP, raw UA or event trail.
                db.executemany("""
                    INSERT INTO audience (day, visitor, dimension, label, views, engaged)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(day, visitor, dimension, label) DO UPDATE SET
                        views = views + excluded.views,
                        engaged = MAX(engaged, excluded.engaged)
                """, [(day, digest, key, label, kind == "view", kind != "view")
                      for key, label in dimensions.items()])
        return {"ok": True}

    def summary(self, days=7):
        if type(days) is not int or days not in WINDOWS:
            raise DiscoveryError("invalid_traffic_days", "流量统计的日期范围不正确。",
                                 "请选择今天、近 7 天或近 30 天。", field="days")
        now = datetime.fromtimestamp(self.clock(), BEIJING)
        today = now.date()
        first = today - timedelta(days=days - 1)
        bounds = (first.isoformat(), today.isoformat())
        # All breakdowns use one snapshot. Visitor counts cannot be summed across groups.
        with self._db() as db:
            db.execute("BEGIN")
            started = db.execute("SELECT started FROM tracking WHERE id=1").fetchone()[0]
            totals = dict(db.execute("SELECT " + COUNTS, bounds).fetchone())
            empty_source = dict.fromkeys(totals, 0)
            daily = {r["date"]: dict(r) for r in db.execute(
                "SELECT day AS date, " + COUNTS + " GROUP BY day", bounds)}
            sources = {r["source"]: dict(r) for r in db.execute(
                "SELECT source, " + COUNTS + " GROUP BY source", bounds)}
            hourly_start = db.execute("SELECT started FROM hourly_tracking WHERE id=1").fetchone()[0]
            return_start = db.execute("SELECT started FROM return_tracking WHERE id=1").fetchone()[0]
            tracked, returning = db.execute("""
                SELECT COUNT(DISTINCT visitor), COUNT(DISTINCT CASE WHEN has_return THEN visitor END)
                FROM return_daily WHERE day BETWEEN ? AND ?
            """, bounds).fetchone()
            totals.update(trackedVisitors=tracked, returning=returning)
            by_day = {r[0]: (r[1], r[2]) for r in db.execute("""
                SELECT day, COUNT(*), SUM(has_return) FROM return_daily
                WHERE day BETWEEN ? AND ? GROUP BY day
            """, bounds)}
            for date, row in daily.items():
                row["trackedVisitors"], row["returning"] = by_day.get(date, (0, 0))
            # One row per browser per hour. Report observed hours only, never infer them from daily counts.
            hourly = [dict(row) for row in db.execute("""
                SELECT day AS date, hour, COUNT(*) AS visitors,
                       COUNT(has_return) AS trackedVisitors, COALESCE(SUM(has_return), 0) AS "returning",
                       SUM(projects + downloads + repositories > 0) AS engaged,
                       SUM(views) AS views, SUM(projects) AS projects,
                       SUM(downloads) AS downloads, SUM(repositories) AS repositories
                FROM traffic_hourly LEFT JOIN return_hourly USING(day, hour, visitor)
                WHERE day BETWEEN ? AND ? AND (day < ? OR hour <= ?)
                GROUP BY day, hour ORDER BY day, hour
            """, (*bounds, bounds[1], now.hour))]
            audience_start = db.execute("SELECT started FROM audience_tracking WHERE id=1").fetchone()[0]
            audience = {"region": [], "device": [], "browser": []}
            for row in db.execute("""
                SELECT dimension, label, COUNT(DISTINCT visitor) AS visitors,
                       COUNT(DISTINCT CASE WHEN engaged THEN visitor END) AS engaged,
                       SUM(views) AS views
                FROM audience WHERE day BETWEEN ? AND ?
                GROUP BY dimension, label ORDER BY visitors DESC, views DESC, label
            """, bounds):
                item = dict(row)
                audience[item.pop("dimension")].append(item)
            engines = [dict(r) for r in db.execute("""
                SELECT label, COUNT(DISTINCT visitor) AS visitors,
                       COUNT(DISTINCT CASE WHEN engaged THEN visitor END) AS engaged,
                       SUM(views) AS views FROM traffic_engine WHERE day BETWEEN ? AND ?
                GROUP BY label ORDER BY visitors DESC, views DESC, label
            """, bounds)]
            if engines:
                audience["engine"] = engines
        empty = dict.fromkeys(totals, 0)
        dates = [(first + timedelta(days=i)).isoformat() for i in range(days)]
        return {
            "days": days, "startedAt": started, "from": bounds[0], "to": bounds[1], "totals": totals,
            "asOf": now.isoformat(timespec="seconds"), "hourlyStartedAt": hourly_start, "hourly": hourly,
            "returnStartedAt": return_start,
            "daily": [daily.get(d, dict(empty, date=d)) for d in dates],
            "sources": [sources.get(s, dict(empty_source, source=s)) for s in SOURCES],
            "audienceStartedAt": audience_start, "audience": audience,
        }
