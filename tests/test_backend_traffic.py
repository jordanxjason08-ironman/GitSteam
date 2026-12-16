import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from backend.errors import DiscoveryError
from backend.traffic import TrafficStore


DAY = 86400
ZERO = dict(visitors=0, engaged=0, views=0, projects=0, downloads=0, repositories=0)


class TrafficTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "traffic.sqlite3"
        self.now = datetime.fromisoformat("2026-12-31T15:59:59+00:00").timestamp()
        self.store = TrafficStore(self.path, clock=lambda: self.now)
        self.visitor = uuid4().hex

    def event(self, kind="view", source="direct", visitor=None):
        return dict(visitorId=visitor or self.visitor, eventId=str(uuid4()), kind=kind, source=source)

    def test_empty_dates_and_restart(self):
        summary = self.store.summary()
        self.assertEqual(summary["startedAt"], "2026-12-31T23:59:59+08:00")
        self.assertEqual((summary["days"], summary["from"], summary["to"]), (7, "2026-12-25", "2026-12-31"))
        self.assertEqual(summary["totals"], ZERO)
        self.assertEqual(summary["daily"], [dict(ZERO, date=f"2026-12-{d}") for d in range(25, 32)])
        self.assertEqual(summary["sources"], [dict(ZERO, source=s) for s in
                                              ("direct", "github", "search", "ai", "other")])
        self.now += 1
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        current = restarted.summary(1)
        self.assertEqual(current["startedAt"], summary["startedAt"])
        self.assertEqual(current["daily"], [dict(ZERO, date="2027-01-01")])

    def test_distinct_visitors_across_days_and_sources(self):
        second, third = str(uuid4()), uuid4().hex
        for event in (self.event(), self.event("project"), self.event("project"),
                      self.event("view", "github", second), self.event("view", "search")):
            self.store.record(event)
        self.assertEqual(self.store.summary(1)["totals"], dict(ZERO, visitors=2, engaged=1, views=3, projects=2))
        self.now += 1
        # An interaction can arrive before (or without) the page-view beacon.
        for event in (self.event("view", "ai"), self.event("download", "ai"),
                      self.event("repository", "github", second), self.event("view", "other", third)):
            self.store.record(event)
        today = dict(ZERO, visitors=3, engaged=2, views=2, downloads=1, repositories=1)
        summary = self.store.summary(7)
        self.assertEqual(summary["totals"], dict(today, views=5, projects=2))
        self.assertEqual(self.store.summary(1)["totals"], today)
        self.assertEqual(summary["daily"][-1], dict(today, date="2027-01-01"))
        self.assertEqual(summary["sources"], [
            dict(ZERO, source="direct", visitors=1, engaged=1, views=1, projects=2),
            dict(ZERO, source="github", visitors=1, engaged=1, views=1, repositories=1),
            dict(ZERO, source="search", visitors=1, views=1),
            dict(ZERO, source="ai", visitors=1, engaged=1, views=1, downloads=1),
            dict(ZERO, source="other", visitors=1, views=1),
        ])
        self.now += 6 * DAY
        self.assertEqual(self.store.summary(7)["totals"], today)
        self.assertEqual(self.store.summary(30)["totals"], summary["totals"])

    def test_audience_deduplicates_per_label_across_sources_days_and_retries(self):
        tablet = {"device": "tablet", "browser": "safari"}
        event = dict(self.event(), **tablet)
        self.store.record(event, region="A")
        self.store.record(dict(self.event("project", "github"), **tablet), region="A")
        self.store.record(dict(self.event("view", "search"), **tablet), region="A")
        self.now += 1  # Beijing midnight
        self.store.record(dict(event, device="desktop", browser="edge"), region="B")
        self.store.record(dict(self.event(), **tablet), region="B")
        self.store.record(dict(self.event("download"), **tablet), region="B")
        self.store.record(dict(self.event(visitor=uuid4().hex), device="phone", browser="safari"), region="A")
        self.assertEqual(self.store.summary(7)["audience"], {
            "region": [dict(label="A", visitors=2, engaged=1, views=3),
                       dict(label="B", visitors=1, engaged=1, views=1)],
            "device": [dict(label="tablet", visitors=1, engaged=1, views=3),
                       dict(label="phone", visitors=1, engaged=0, views=1)],
            "browser": [dict(label="safari", visitors=2, engaged=1, views=4)],
        })
        self.assertEqual(self.store.summary(1)["audience"]["browser"],
                         [dict(label="safari", visitors=2, engaged=1, views=2)])

    def test_upgrade_preserves_old_totals_without_assigning_new_labels_to_old_views(self):
        first = self.event()
        self.store.record(first)
        # Recreate the pre-audience database, including its original receipt.
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("DROP TABLE audience; DROP TABLE audience_tracking;")
        self.now += 1
        upgraded = TrafficStore(self.path, clock=lambda: self.now)
        upgraded.record(dict(first, device="phone", browser="wechat"), region="A")
        self.assertEqual(upgraded.summary()["audience"], {"region": [], "device": [], "browser": []})
        upgraded.record(self.event(), region="A")  # old client with no device or browser fields
        upgraded.record(dict(self.event(), device="phone", browser="wechat"), region="A")
        self.now += DAY
        report = TrafficStore(self.path, clock=lambda: self.now).summary()
        self.assertEqual(report["startedAt"], "2026-12-31T23:59:59+08:00")
        self.assertEqual(report["audienceStartedAt"], "2027-01-01T00:00:00+08:00")
        self.assertEqual(report["totals"], dict(ZERO, visitors=1, views=3))
        self.assertEqual(report["audience"], {
            "region": [dict(label="A", visitors=1, engaged=0, views=2)],
            "device": [dict(label="phone", visitors=1, engaged=0, views=1)],
            "browser": [dict(label="wechat", visitors=1, engaged=0, views=1)],
        })

    def test_private_storage_and_retries_across_midnight(self):
        event = self.event("project", "search")
        self.assertEqual(self.store.record(event), {"ok": True})
        self.now += 1
        self.path.chmod(0o644)
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        retry = dict(event, visitorId=self.visitor.upper(), eventId=event["eventId"].replace("-", ""))
        self.assertEqual(restarted.record(retry), {"ok": True})
        self.assertEqual(restarted.summary(1)["totals"], ZERO)
        self.assertEqual(restarted.summary()["totals"], dict(ZERO, visitors=1, engaged=1, projects=1))
        raw = self.path.read_bytes()
        summary = json.dumps(restarted.summary())
        for token in (self.visitor, event["eventId"]):
            self.assertNotIn(token, summary)
            self.assertNotIn(token.encode(), raw)
            self.assertNotIn(bytes.fromhex(token.replace("-", "")), raw)

    def test_request_validation_rejects_extra_fields_and_bad_types_without_counting(self):
        for change, field, reason, action in [
            ({"url": "private"}, "event", "不支持的字段", "只提交"),
            ({"visitorId": "a" * 31}, "visitorId", "访客标识", "UUID"),
            ({"visitorId": "z" * 32}, "visitorId", "访客标识", "UUID"),
            ({"eventId": None}, "eventId", "事件标识", "UUID"),
            ({"eventId": "-" + "a" * 32}, "eventId", "事件标识", "UUID"),
            ({"kind": ["view"]}, "kind", "事件类型", "view"),
            ({"kind": "login"}, "kind", "事件类型", "view"),
            ({"source": "private"}, "source", "来源分类", "direct"),
            ({"region": "private"}, "event", "不支持的字段", "只提交"),
            ({"device": ["desktop"]}, "device", "设备分类", "unknown"),
            ({"browser": "private"}, "browser", "浏览器分类", "unknown"),
        ]:
            with self.subTest(field=field), self.assertRaises(DiscoveryError) as caught:
                self.store.record(dict(self.event(), **change))
            error = caught.exception
            self.assertEqual((error.status, error.field), (400, field))
            self.assertIn(reason, error.message)
            self.assertIn(action, error.action)
            self.assertNotIn("private", json.dumps(error.as_dict()))
        for days in (True, 0, -1, 8, 31, "7", 7.0, None):
            with self.assertRaises(DiscoveryError) as caught:
                self.store.summary(days)
            self.assertEqual(caught.exception.field, "days")
            self.assertIn("日期范围", caught.exception.message)
            self.assertIn("近 30 天", caught.exception.action)
        self.assertEqual(self.store.summary()["totals"], ZERO)

    def test_concurrent_delivery_counts_each_event_once(self):
        batch = [self.event("download") for _ in range(12)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.store.record, batch * 3))
        self.assertEqual(results, [{"ok": True}] * 36)
        self.assertEqual(self.store.summary()["totals"], dict(ZERO, visitors=1, engaged=1, downloads=12))

    def test_failed_increment_rolls_back_receipt_for_retry(self):
        event = self.event()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_insert BEFORE INSERT ON traffic
                          BEGIN SELECT RAISE(ABORT, 'internal failure'); END""")
            with self.assertRaises(DiscoveryError) as caught:
                self.store.record(event)
            self.assertEqual(caught.exception.status, 503)
            self.assertNotIn("internal failure", str(caught.exception))
            db.execute("DROP TRIGGER stop_insert")
        self.store.record(event)
        self.assertEqual(self.store.summary()["totals"], dict(ZERO, visitors=1, views=1))

    def test_partial_audience_failure_rolls_back_all_counters_and_receipt(self):
        event = dict(self.event(), device="desktop", browser="edge")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_dimension BEFORE INSERT ON audience
                          WHEN NEW.dimension='browser' BEGIN SELECT RAISE(ABORT, 'offline'); END""")
            with self.assertRaises(DiscoveryError) as caught:
                self.store.record(event)
            self.assertEqual(caught.exception.status, 503)
            for table in ("traffic", "receipts", "audience"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            db.execute("DROP TRIGGER stop_dimension")
        self.store.record(event)
        self.assertEqual(self.store.summary()["audience"]["browser"],
                         [dict(label="edge", visitors=1, engaged=0, views=1)])

    def test_thirty_calendar_days_and_prune_on_activity(self):
        self.store.record(self.event())
        self.now += 29 * DAY
        self.assertEqual(self.store.summary(30)["totals"]["views"], 1)
        self.now += 1  # Beijing midnight, day 31
        self.assertEqual(self.store.summary(30)["totals"], ZERO)
        self.store.record(self.event("project"))
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("receipts", "traffic", "audience"):
                self.assertEqual(db.execute(f"SELECT day FROM {table}").fetchall(), [("2027-01-30",)])
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")

    def test_large_expired_backlog_is_pruned_in_batches(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for n in range(513):
                digest = n.to_bytes(32, "big")
                db.execute("INSERT INTO receipts VALUES (?, '2025-01-01')", (digest,))
                db.execute("INSERT INTO traffic VALUES ('2025-01-01', ?, 'direct', 1, 0, 0, 0)", (digest,))
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        self.assertEqual(restarted.summary(30)["totals"], ZERO)
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("receipts", "traffic"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1)
            restarted.record(self.event())
            for table in ("receipts", "traffic"):
                self.assertEqual(db.execute(f"SELECT day FROM {table}").fetchall(), [("2026-12-31",)])
