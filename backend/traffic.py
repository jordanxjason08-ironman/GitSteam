"""Anonymous traffic counters. Keep daily aggregates, never the browsing trail."""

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
SOURCES = ("direct", "github", "search", "ai", "other")
KINDS = ("view", "project", "download", "repository")
IDENTIFIER = re.compile(r"(?:[a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})", re.I)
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
    for table in ("receipts", "traffic"):
        db.execute(f"""DELETE FROM {table} WHERE rowid IN
                    (SELECT rowid FROM {table} WHERE day < ? ORDER BY day LIMIT 512)""", (cutoff,))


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
                PRAGMA user_version=1;
            """)
            db.execute("INSERT OR IGNORE INTO tracking VALUES (1, ?)", (now.isoformat(timespec="seconds"),))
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

    def record(self, payload):
        if not isinstance(payload, dict) or set(payload) - {"visitorId", "eventId", "kind", "source"}:
            raise DiscoveryError("invalid_traffic_fields", "统计数据包含不支持的字段，本次未计入。",
                                 "请只提交 visitorId、eventId、kind 和 source。", field="event")
        visitor = _identifier(payload, "visitorId", "访客标识")
        event = _identifier(payload, "eventId", "事件标识")
        kind, source = payload.get("kind"), payload.get("source")
        if kind not in KINDS:
            raise DiscoveryError("invalid_traffic_kind", "统计事件类型不正确，本次未计入。",
                                 "请使用 view、project、download 或 repository。", field="kind")
        if source not in SOURCES:
            raise DiscoveryError("invalid_traffic_source", "访问来源分类不正确，本次未计入。",
                                 "请使用 direct、github、search、ai 或 other。", field="source")
        today = datetime.fromtimestamp(self.clock(), BEIJING).date()
        day = today.isoformat()
        with self._db() as db:
            # Commit the receipt and increment together. Retries within the
            # retention window are harmless across midnight and restarts.
            db.execute("BEGIN IMMEDIATE")
            _prune(db, today)
            inserted = db.execute("INSERT OR IGNORE INTO receipts VALUES(?, ?)",
                                  (hashlib.sha256(visitor + event).digest(), day))
            if inserted.rowcount:
                db.execute("""
                    INSERT INTO traffic (day, visitor, source, views, projects, downloads, repositories)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(day, visitor, source) DO UPDATE SET
                        views = views + excluded.views,
                        projects = projects + excluded.projects,
                        downloads = downloads + excluded.downloads,
                        repositories = repositories + excluded.repositories
                """, (day, hashlib.sha256(visitor).digest(), source, *(kind == k for k in KINDS)))
        return {"ok": True}

    def summary(self, days=7):
        if type(days) is not int or days not in WINDOWS:
            raise DiscoveryError("invalid_traffic_days", "流量统计的日期范围不正确。",
                                 "请选择今天、近 7 天或近 30 天。", field="days")
        today = datetime.fromtimestamp(self.clock(), BEIJING).date()
        first = today - timedelta(days=days - 1)
        bounds = (first.isoformat(), today.isoformat())
        # Use one snapshot for all three independent distinct counts. Neither
        # daily nor source visitor counts can be summed across groups.
        with self._db() as db:
            db.execute("BEGIN")
            started = db.execute("SELECT started FROM tracking WHERE id=1").fetchone()[0]
            totals = dict(db.execute("SELECT " + COUNTS, bounds).fetchone())
            daily = {r["date"]: dict(r) for r in db.execute(
                "SELECT day AS date, " + COUNTS + " GROUP BY day", bounds)}
            sources = {r["source"]: dict(r) for r in db.execute(
                "SELECT source, " + COUNTS + " GROUP BY source", bounds)}
        empty = dict.fromkeys(totals, 0)
        dates = [(first + timedelta(days=i)).isoformat() for i in range(days)]
        return {
            "days": days, "startedAt": started, "from": bounds[0], "to": bounds[1], "totals": totals,
            "daily": [daily.get(d, dict(empty, date=d)) for d in dates],
            "sources": [sources.get(s, dict(empty, source=s)) for s in SOURCES],
        }
