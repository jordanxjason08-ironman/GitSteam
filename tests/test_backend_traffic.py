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
SOURCE_ZERO = dict(visitors=0, engaged=0, views=0, projects=0, downloads=0, repositories=0)
ZERO = dict(SOURCE_ZERO, trackedVisitors=0, returning=0)
RETURN_TABLES = ("return_last", "return_daily", "return_hourly")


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

    def test_search_engine_is_optional_validated_and_deduplicated(self):
        item = dict(self.event("view", "search"), engine="naver")
        self.store.record(item)
        self.store.record(item)
        self.store.record(dict(self.event("project", "search"), engine="naver"))
        self.store.record(self.event("view", "search"))
        summary = TrafficStore(self.path, clock=lambda: self.now).summary()
        self.assertEqual(summary["audience"]["engine"], [dict(label="naver", visitors=1, views=1, engaged=1)])
        self.assertEqual(next(r for r in summary["sources"] if r["source"] == "search")["views"], 2)
        for source, engine in [("github", "naver"), ("search", "untrusted.example")]:
            with self.assertRaises(DiscoveryError) as failure:
                self.store.record(dict(self.event("view", source), engine=engine))
            self.assertEqual(failure.exception.field, "engine")
            self.assertIn("不匹配", failure.exception.message)
            self.assertIn("移除", failure.exception.action)
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE traffic_engine")
        upgraded = TrafficStore(self.path, clock=lambda: self.now)
        self.assertNotIn("engine", upgraded.summary()["audience"])
        self.assertEqual(upgraded.summary()["totals"]["views"], 2)

    def test_empty_dates_and_restart(self):
        summary = self.store.summary()
        self.assertEqual(summary["startedAt"], "2026-12-31T23:59:59+08:00")
        self.assertEqual(summary["hourlyStartedAt"], summary["startedAt"])
        self.assertEqual(summary["returnStartedAt"], summary["startedAt"])
        self.assertEqual(summary["asOf"], summary["startedAt"])
        self.assertEqual(summary["hourly"], [])
        self.assertEqual((summary["days"], summary["from"], summary["to"]), (7, "2026-12-25", "2026-12-31"))
        self.assertEqual(summary["totals"], ZERO)
        self.assertEqual(summary["daily"], [dict(ZERO, date=f"2026-12-{d}") for d in range(25, 32)])
        self.assertEqual(summary["sources"], [dict(SOURCE_ZERO, source=s) for s in
                                              ("direct", "github", "search", "ai", "other")])
        self.now += 1
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        current = restarted.summary(1)
        self.assertEqual(current["startedAt"], summary["startedAt"])
        self.assertEqual(current["hourlyStartedAt"], summary["hourlyStartedAt"])
        self.assertEqual(current["returnStartedAt"], summary["returnStartedAt"])
        self.assertEqual(current["asOf"], "2027-01-01T00:00:00+08:00")
        self.assertEqual(current["daily"], [dict(ZERO, date="2027-01-01")])

    def test_distinct_visitors_across_days_and_sources(self):
        second, third = str(uuid4()), uuid4().hex
        for event in (self.event(), self.event("project"), self.event("project"),
                      self.event("view", "github", second), self.event("view", "search")):
            self.store.record(event)
        self.assertEqual(self.store.summary(1)["totals"],
                         dict(ZERO, visitors=2, trackedVisitors=2, engaged=1, views=3, projects=2))
        self.now += 1
        # An interaction can arrive before (or without) the page-view beacon.
        for event in (self.event("view", "ai"), self.event("download", "ai"),
                      self.event("repository", "github", second), self.event("view", "other", third)):
            self.store.record(event)
        today = dict(ZERO, visitors=3, trackedVisitors=3, engaged=2, views=2, downloads=1, repositories=1)
        summary = self.store.summary(7)
        self.assertEqual(summary["totals"], dict(today, views=5, projects=2))
        self.assertEqual(self.store.summary(1)["totals"], today)
        self.assertEqual(summary["daily"][-1], dict(today, date="2027-01-01"))
        self.assertEqual(summary["sources"], [
            dict(SOURCE_ZERO, source="direct", visitors=1, engaged=1, views=1, projects=2),
            dict(SOURCE_ZERO, source="github", visitors=1, engaged=1, views=1, repositories=1),
            dict(SOURCE_ZERO, source="search", visitors=1, views=1),
            dict(SOURCE_ZERO, source="ai", visitors=1, engaged=1, views=1, downloads=1),
            dict(SOURCE_ZERO, source="other", visitors=1, views=1),
        ])
        self.now += 6 * DAY
        self.assertEqual(self.store.summary(7)["totals"], today)
        self.assertEqual(self.store.summary(30)["totals"], summary["totals"])

    def test_hourly_rollover_and_cross_source_dedup_do_not_change_daily_or_period_reach(self):
        first = self.event()
        self.store.record(first)  # 23:59:59 in Beijing
        self.now += 1
        self.store.record(first)  # late retry must not move to the new day
        second = str(uuid4())
        for event in (self.event(), self.event("view", "github"), self.event("project", "search"),
                      self.event("download", "ai"), self.event("view", "direct", second)):
            self.store.record(event)
        self.now += 3599
        last = self.event("repository", "other")
        self.store.record(last)
        self.now += 1
        self.store.record(last)  # duplicate on the next hour
        self.store.record(self.event("download", "github"))  # engagement without a view
        self.now += 2 * 3600  # unobserved hours are absent
        self.store.record(self.event("view", "search", second))
        report = self.store.summary(7)
        self.assertEqual(report["asOf"], "2027-01-01T03:00:00+08:00")
        self.assertEqual(report["hourly"], [
            dict(ZERO, date="2026-12-31", hour=23, visitors=1, trackedVisitors=1, views=1),
            dict(date="2027-01-01", hour=0, visitors=2, trackedVisitors=2, returning=1,
                 engaged=1, views=3, projects=1, downloads=1, repositories=1),
            dict(ZERO, date="2027-01-01", hour=1, visitors=1, trackedVisitors=1, engaged=1, downloads=1),
            dict(ZERO, date="2027-01-01", hour=3, visitors=1, trackedVisitors=1, returning=1, views=1),
        ])
        self.assertEqual(self.store.summary(1)["hourly"], report["hourly"][1:])
        totals = dict(visitors=2, trackedVisitors=2, returning=2, engaged=1, views=5,
                      projects=1, downloads=2, repositories=1)
        self.assertEqual(report["totals"], totals)
        self.assertEqual(report["daily"][-1], dict(totals, date="2027-01-01", views=4))

    def test_return_gap_measured_from_last_valid_event_across_midnight_and_sources(self):
        self.store.record(self.event())
        self.now += 1799.75
        latest = self.event("project", "search")
        self.store.record(latest)  # new day, same visit
        self.now += 1700
        self.store.record(latest)  # duplicate does not postpone the threshold
        with self.assertRaises(DiscoveryError):
            self.store.record(dict(self.event(), source="private"))
        self.assertEqual(self.store.summary()["totals"]["returning"], 0)
        self.now += 100
        self.store.record(self.event("repository", "github"))  # exactly 30 minutes
        self.now += 2
        self.store.record(self.event("download", "ai"))  # next hour, same visit
        hourly = self.store.summary()["hourly"]
        self.assertEqual([(r["hour"], r["returning"], r["trackedVisitors"]) for r in hourly],
                         [(23, 0, 1), (0, 1, 1), (1, 0, 1)])
        self.assertEqual(self.store.summary(1)["totals"]["returning"], 1)

    def test_returning_visitors_deduplicated_per_window_not_sum_of_hours(self):
        self.store.record(self.event())
        self.now += DAY
        self.store = TrafficStore(self.path, clock=lambda: self.now)
        for offset in (0, 1, 1800, 1800, 1800):
            self.now += offset
            self.store.record(self.event())
        self.store.record(self.event(visitor=uuid4().hex))
        report = self.store.summary(7)
        self.assertEqual([r["returning"] for r in report["hourly"]], [0, 1, 1, 1])
        self.assertEqual([r["returning"] for r in report["daily"][-3:]], [0, 1, 1])
        self.assertEqual([r["trackedVisitors"] for r in report["daily"][-3:]], [1, 1, 2])
        self.assertEqual((report["totals"]["returning"], report["totals"]["trackedVisitors"]), (1, 2))
        self.assertEqual(self.store.summary(1)["totals"]["returning"], 1)

    def test_return_upgrade_mid_hour_does_not_use_legacy_visits_or_receipts(self):
        self.now += 1
        old = self.event()
        self.store.record(old)
        self.store.record(self.event(visitor=uuid4().hex))
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("return_tracking", *RETURN_TABLES):
                db.execute("DROP TABLE " + table)
        self.now += 1800
        upgraded = TrafficStore(self.path, clock=lambda: self.now)
        upgraded.record(old)
        before = upgraded.summary(1)
        self.assertEqual(before["returnStartedAt"], "2027-01-01T00:30:00+08:00")
        for row in (before["totals"], before["daily"][0], before["hourly"][0]):
            self.assertEqual((row["visitors"], row["trackedVisitors"], row["returning"]), (2, 0, 0))
        upgraded.record(self.event())
        current = upgraded.summary(1)
        for row in (current["totals"], current["daily"][0], current["hourly"][0]):
            self.assertEqual((row["visitors"], row["trackedVisitors"], row["returning"]), (2, 1, 0))
        self.now += 1800
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        restarted.record(self.event())
        after = restarted.summary(1)
        self.assertEqual(after["returnStartedAt"], before["returnStartedAt"])
        self.assertEqual((after["totals"]["returning"], after["totals"]["trackedVisitors"]), (1, 1))
        self.assertEqual([r["returning"] for r in after["hourly"]], [0, 1])

    def test_return_concurrency_and_rollback_preserve_single_last_event(self):
        self.store.record(self.event())
        self.now += 1800
        batch = [self.event("download") for _ in range(5)]
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER deny_hour BEFORE INSERT ON return_hourly
                          BEGIN SELECT RAISE(ABORT, 'offline'); END""")
            with self.assertRaises(DiscoveryError) as caught:
                self.store.record(batch[0])
            self.assertEqual(caught.exception.status, 503)
            self.assertEqual(db.execute("SELECT last_seen FROM return_last").fetchone()[0], self.now - 1800)
            db.execute("DROP TRIGGER deny_hour")
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.store.record, batch * 3))
        report = self.store.summary(1)
        self.assertEqual(report["totals"], dict(ZERO, visitors=1, trackedVisitors=1, returning=1,
                                                engaged=1, downloads=5))
        self.assertEqual(report["hourly"][0]["returning"], 1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT last_seen FROM return_last").fetchall(), [(self.now,)])
            self.assertEqual(db.execute("SELECT DISTINCT visitor FROM return_daily").fetchall(),
                             db.execute("SELECT DISTINCT visitor FROM traffic").fetchall())
            self.assertEqual(db.execute("SELECT visitor FROM return_hourly ORDER BY day, hour").fetchall(),
                             db.execute("SELECT visitor FROM traffic_hourly ORDER BY day, hour").fetchall())
        self.assertNotIn("last_seen", json.dumps(report))

    def test_return_lookback_uses_thirty_beijing_dates_including_today(self):
        second = uuid4().hex
        self.store.record(self.event())
        self.store.record(self.event(visitor=second))
        self.now += 29 * DAY
        self.store.record(self.event())
        self.assertEqual(self.store.summary(1)["totals"]["returning"], 1)
        self.now += 1  # second visitor's only previous record is now outside retention
        self.store.record(self.event(visitor=second))
        self.assertEqual(self.store.summary(1)["totals"]["returning"], 0)
        self.assertEqual(self.store.summary(30)["totals"]["returning"], 1)

    def test_unpruned_expired_record_is_not_a_prior_visit(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT INTO return_last VALUES (?, '2026-12-30', ?)",
                           [(n.to_bytes(32, "big"), self.now - DAY) for n in range(513)])
        self.store.record(self.event())  # later than the entire expired batch
        self.now += 30 * DAY
        self.store.record(self.event())
        self.assertEqual(self.store.summary(1)["totals"]["returning"], 0)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM return_last").fetchone()[0], 2)

    def test_hourly_upgrade_starts_mid_hour_without_backfilling_old_records_or_retries(self):
        self.now += 1
        original = self.event()
        self.store.record(original)
        before = self.store.summary(1)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("DROP TABLE traffic_hourly; DROP TABLE hourly_tracking;")
        self.now += 915.5
        upgraded = TrafficStore(self.path, clock=lambda: self.now)
        upgraded.record(original)
        current = upgraded.summary(1)
        for field in ("startedAt", "audienceStartedAt", "daily", "sources", "audience", "totals"):
            self.assertEqual(current[field], before[field])
        self.assertEqual(current["hourlyStartedAt"], "2027-01-01T00:15:15+08:00")
        self.assertEqual(current["hourly"], [])
        event = self.event("project")
        upgraded.record(event)
        self.now += 3600
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        restarted.record(event)
        report = restarted.summary(1)
        self.assertEqual(report["hourlyStartedAt"], current["hourlyStartedAt"])
        self.assertEqual(report["asOf"], "2027-01-01T01:15:15+08:00")
        self.assertEqual(report["hourly"], [dict(ZERO, date="2027-01-01", hour=0, visitors=1,
                                                 trackedVisitors=1, engaged=1, projects=1)])
        self.assertEqual(report["totals"], dict(ZERO, visitors=1, trackedVisitors=1, engaged=1, views=1, projects=1))

    def test_hourly_uses_separate_digests_and_no_identifying_or_channel_fields(self):
        for _ in range(2):
            self.store.record(dict(self.event(), device="phone", browser="safari"), region="A")
            self.store.record(self.event("view", "github"))
            self.now += 3600
        with closing(sqlite3.connect(self.path)) as db:
            columns = [row[1] for row in db.execute("PRAGMA table_info(traffic_hourly)")]
            self.assertEqual(columns, ["day", "hour", "visitor", "views", "projects", "downloads", "repositories"])
            buckets = db.execute("SELECT visitor, views FROM traffic_hourly").fetchall()
            daily = db.execute("SELECT DISTINCT visitor FROM traffic").fetchall()
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual([views for _, views in buckets], [2, 2])
        digests = {digest for digest, _ in buckets}
        self.assertEqual(len(digests), 2)
        self.assertNotIn(bytes.fromhex(self.visitor), digests)
        self.assertTrue(digests.isdisjoint(digest for digest, in daily))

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
        self.assertEqual(report["totals"], dict(ZERO, visitors=1, trackedVisitors=1, views=3))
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
        self.assertEqual(restarted.summary()["totals"],
                         dict(ZERO, visitors=1, trackedVisitors=1, engaged=1, projects=1))
        raw = self.path.read_bytes()
        summary = json.dumps(restarted.summary())
        for token in (self.visitor, event["eventId"]):
            self.assertNotIn(token, summary)
            self.assertNotIn(token.encode(), raw)
            self.assertNotIn(bytes.fromhex(token.replace("-", "")), raw)

    def test_request_validation_rejects_extra_fields_and_bad_types_without_counting(self):
        for change, field, reason, action in [
            ({"url": "private"}, "event", "不支持的字段", "只提交"),
            ({"path": "private"}, "event", "不支持的字段", "只提交"),
            ({"accountKey": "private"}, "event", "不支持的字段", "只提交"),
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
        expected = dict(ZERO, visitors=1, trackedVisitors=1, engaged=1, downloads=12)
        self.assertEqual(self.store.summary()["totals"], expected)
        self.assertEqual(self.store.summary()["hourly"], [dict(expected, date="2026-12-31", hour=23)])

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
        self.assertEqual(self.store.summary()["totals"], dict(ZERO, visitors=1, trackedVisitors=1, views=1))

    def test_failed_hourly_write_rolls_back_daily_and_receipt_for_retry(self):
        event = self.event("download")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_hour BEFORE INSERT ON traffic_hourly
                          BEGIN SELECT RAISE(ABORT, 'offline'); END""")
            with self.assertRaises(DiscoveryError) as caught:
                self.store.record(event)
            self.assertEqual(caught.exception.status, 503)
            for table in ("traffic", "receipts", "traffic_hourly", "audience"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            db.execute("DROP TRIGGER stop_hour")
        self.store.record(event)
        expected = dict(ZERO, visitors=1, trackedVisitors=1, engaged=1, downloads=1)
        report = self.store.summary()
        self.assertEqual(report["totals"], expected)
        self.assertEqual(report["hourly"], [dict(expected, date="2026-12-31", hour=23)])

    def test_partial_audience_failure_rolls_back_all_counters_and_receipt(self):
        event = dict(self.event(), device="desktop", browser="edge")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER stop_dimension BEFORE INSERT ON audience
                          WHEN NEW.dimension='browser' BEGIN SELECT RAISE(ABORT, 'offline'); END""")
            with self.assertRaises(DiscoveryError) as caught:
                self.store.record(event)
            self.assertEqual(caught.exception.status, 503)
            for table in ("traffic", "receipts", "audience", "traffic_hourly", *RETURN_TABLES):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
            db.execute("DROP TRIGGER stop_dimension")
        self.store.record(event)
        self.assertEqual(self.store.summary()["audience"]["browser"],
                         [dict(label="edge", visitors=1, engaged=0, views=1)])

    def test_thirty_calendar_days_and_prune_on_activity(self):
        self.store.record(self.event())
        self.now += 29 * DAY
        self.assertEqual(self.store.summary(30)["totals"]["views"], 1)
        self.assertEqual(len(self.store.summary(30)["hourly"]), 1)
        self.now += 1  # Beijing midnight, day 31
        self.assertEqual(self.store.summary(30)["totals"], ZERO)
        self.assertEqual(self.store.summary(30)["hourly"], [])
        self.store.record(self.event("project"))
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("receipts", "traffic", "audience", "traffic_hourly", *RETURN_TABLES):
                self.assertEqual(db.execute(f"SELECT day FROM {table}").fetchall(), [("2027-01-30",)])
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")

    def test_large_expired_backlog_is_pruned_in_batches(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for n in range(513):
                digest = n.to_bytes(32, "big")
                db.execute("INSERT INTO receipts VALUES (?, '2025-01-01')", (digest,))
                db.execute("INSERT INTO traffic VALUES ('2025-01-01', ?, 'direct', 1, 0, 0, 0)", (digest,))
                db.execute("INSERT INTO traffic_hourly VALUES ('2025-01-01', 0, ?, 1, 0, 0, 0)", (digest,))
                db.execute("INSERT INTO return_last VALUES (?, '2025-01-01', 0)", (digest,))
                db.execute("INSERT INTO return_daily VALUES ('2025-01-01', ?, 1)", (digest,))
                db.execute("INSERT INTO return_hourly VALUES ('2025-01-01', 0, ?, 1)", (digest,))
        restarted = TrafficStore(self.path, clock=lambda: self.now)
        self.assertEqual(restarted.summary(30)["totals"], ZERO)
        with closing(sqlite3.connect(self.path)) as db:
            for table in ("receipts", "traffic", "traffic_hourly", *RETURN_TABLES):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1)
            restarted.record(self.event())
            for table in ("receipts", "traffic", "traffic_hourly", *RETURN_TABLES):
                self.assertEqual(db.execute(f"SELECT day FROM {table}").fetchall(), [("2026-12-31",)])
