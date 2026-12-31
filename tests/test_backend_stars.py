import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from backend.config import Config
from backend.errors import DiscoveryError
from backend.github import GitHubClient
from backend.net import Response
from backend.stars import StarRefresher
from backend.store import Store
from backend.timeutil import iso


class PublishedStarTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Config(Path(tmp.name))
        self.store = Store(self.config.database_path)
        self.addCleanup(self.store.close)
        self.now = datetime(2026, 12, 27, tzinfo=timezone.utc)
        self.git = Mock()
        self.git.star_count.return_value = 92
        self.refresh = StarRefresher(self.store, self.config, github=self.git, clock=lambda: self.now)

    def add(self, key=1, status="published", count=3):
        pid = "gh-repo-%d" % key
        stamp = iso(self.now-timedelta(days=10))
        self.store.upsert_result({"id":pid, "name":"Demo", "discoveredAt":stamp},
                                 {"fullName":"Studio/test%d" % key, "stars":count,
                                  "checkedAt":stamp, "createdAt":stamp}, {"score":80}, github_id=key)
        if status == "published":
            self.store.publish(pid)
        elif status == "dismissed":
            self.store.dismiss(pid)
        return pid

    def test_rising_uses_nearest_daily_baseline_and_expires_with_no_new_observations(self):
        from unittest.mock import patch
        key = self.add()
        def update(hours, count):
            stamp = iso(self.now + timedelta(hours=hours))
            self.store.save_star_batch([(self.store.star_targets()[0], count, stamp)], {})
        def signal(hours):
            with patch("backend.store.utcnow", return_value=self.now + timedelta(hours=hours)):
                return self.store.catalog()["repositories"][key].get("rising")
        update(0, 0)
        update(6, 70)
        self.assertIsNone(signal(6))
        update(24, 95)
        self.assertEqual(signal(24), {"source":"snapshots", "gain":95, "since":iso(self.now),
                                      "checkedAt":iso(self.now+timedelta(hours=24))})
        self.assertIsNone(signal(37))
        update(30, 75)
        self.assertEqual(signal(30)["gain"], 5)
        self.assertNotIn(iso(self.now), self.store.get_meta("stars:" + key))
        update(48, 94)
        self.assertIsNone(signal(48))
        update(54, 75)
        self.assertIsNone(signal(54))

    def test_trending_requires_identity_and_history_takes_precedence(self):
        from unittest.mock import patch
        self.add(1, "candidate")
        self.add(2, "dismissed")
        signal = {"gain":7, "checkedAt":iso(self.now), "source":"trending"}
        self.store.record_trending({"1":signal, "2":signal})
        self.assertEqual(self.store.catalog()["repositories"], {})
        self.assertTrue(all(item["trending"] == signal for item in self.store.candidates()["items"]))
        key = "gh-repo-1"
        self.store.publish(key)
        with patch("backend.store.utcnow", return_value=self.now):
            self.assertEqual(self.store.catalog()["repositories"][key]["rising"], signal)
            for hours, count in [(-24, 93), (0, 91)]:
                self.store.save_star_batch([(self.store.star_targets()[0], count, iso(
                    self.now+timedelta(hours=hours)))], {})
            self.assertNotIn("rising",self.store.catalog()["repositories"][key])
        with patch("backend.store.utcnow", return_value=self.now+timedelta(days=1)):
            self.assertNotIn("rising",self.store.catalog()["repositories"][key])

    def test_reminders_use_repo_identity_pagination_and_background_backoff(self):
        accounts, web, stop = Mock(), Mock(), threading.Event()
        refresh = StarRefresher(self.store, self.config, clock=lambda:self.now, accounts=accounts)
        refresh.activity.http = web
        accounts.reminder_since.return_value = None
        refresh.check_reminders(stop)
        web.request.assert_not_called()
        accounts.reminder_since.return_value = int(self.now.timestamp())-1800
        star = dict(type="WatchEvent", public=True, repo={"id":1498647252}, actor={"id":7},
                    created_at=iso(self.now-timedelta(minutes=2)), payload={"action":"started"})
        def page(rows, nxt=False):
            return Response(200, {"link":'ignored; rel="next"'} if nxt else {}, json.dumps(rows).encode(), "")
        web.request.side_effect = [page([star, dict(star, type="PushEvent"), dict(star, public=False,
                                     actor={"id":8})], True),
                                   page([dict(star, actor={"id":9}, created_at=iso(self.now-timedelta(minutes=3)))])]
        refresh.check_reminders(stop)
        now = int(self.now.timestamp())
        accounts.confirm_reminders.assert_called_once_with({7:now-120,9:now-180},now)
        self.assertTrue(web.request.call_args.args[0].endswith("/gitsteam/events?per_page=100&page=2"))
        refresh.check_reminders(stop)
        self.assertEqual(web.request.call_count, 2)
        for invalid in [dict(star, repo={"id":7}),dict(star, created_at="not-time"),dict(star, actor={"id":True})]:
            self.now += timedelta(minutes=15)
            web.request.side_effect = [page([star], True), page([invalid])]
            with self.assertRaises(DiscoveryError):
                refresh.check_reminders(stop)
        self.now += timedelta(minutes=15)
        web.request.side_effect = [DiscoveryError("github_rate_limit","limit","wait")]
        with self.assertRaises(DiscoveryError):
            refresh.check_reminders(stop)
        self.now += timedelta(minutes=30)
        refresh.check_reminders(stop)
        accounts.confirm_reminders.assert_called_once()
        self.assertEqual(web.request.call_count,9)

    def test_published_only_one_version_change_preserve_everything_else(self):
        first, second = self.add(), self.add(2)
        self.add(3, "candidate")
        self.add(4, "dismissed")
        before, candidates = self.store.catalog(), self.store.candidates()
        self.git.star_count.side_effect = [92, 0]
        self.assertEqual(self.refresh.refresh(), 2)
        self.assertEqual(self.git.star_count.call_count, 2)
        after = self.store.catalog()
        self.assertEqual(after["catalogVersion"], before["catalogVersion"]+1)
        for name in ("projects", "featuredIds", "checkedAt"):
            self.assertEqual(after[name], before[name])
        self.assertEqual(self.store.candidates(), candidates)
        for pid, count in [(first,92),(second,0)]:
            self.assertEqual(after["repositories"][pid],
                             dict(before["repositories"][pid], stars=count, starsCheckedAt=iso(self.now)))
        self.assertEqual(self.refresh.refresh(), 0)
        self.assertIsNone(self.store.last_job())

    def test_pins_first_cadence_rotation_and_restart(self):
        ids = [self.add(i) for i in range(1,9)]
        self.store.set_meta({"featuredPins":[ids[-1], None, None, None, None]})
        self.assertEqual(self.refresh.refresh(), 6)
        self.assertEqual(self.git.star_count.call_args_list[0].args[1], "8")
        resumed = StarRefresher(self.store, self.config, github=self.git, clock=lambda:self.now)
        self.assertEqual(resumed.refresh(), 0)
        self.now += timedelta(minutes=15)
        self.assertEqual(resumed.refresh(), 2)
        self.now += timedelta(minutes=45)
        self.assertEqual(resumed.refresh(), 1)
        self.assertEqual(self.git.star_count.call_args.args[1], "8")
        self.now += timedelta(minutes=15)
        self.assertEqual(resumed.refresh(), 0)

    def test_rate_limit_pauses_batch_and_survives_restart(self):
        a,b,c = (self.add(i) for i in (1,2,3))
        until = self.now + timedelta(hours=2)
        self.git.star_count.side_effect = [7, DiscoveryError("github_rate_limit","limit","wait",retry_at=iso(until))]
        self.assertEqual(self.refresh.refresh(), 1)
        self.assertEqual(self.git.star_count.call_count, 2)
        repo = self.store.catalog()["repositories"]
        self.assertEqual([repo[k]["stars"] for k in (a,b,c)], [7,3,3])
        self.now = until
        self.assertEqual(self.refresh.refresh(), 0)
        self.now += timedelta(minutes=1)
        self.git.star_count.side_effect = [8,9]
        self.assertEqual(self.refresh.refresh(), 2)

    def test_timeout_does_not_erase_counts_or_starve_other_repositories(self):
        first, second = self.add(), self.add(2)
        self.git.star_count.side_effect = [DiscoveryError("timeout","network","wait"), 23]
        self.assertEqual(self.refresh.refresh(), 1)
        current = self.store.catalog()["repositories"]
        self.assertEqual(current[first]["stars"], 3)
        self.assertNotIn("starsCheckedAt", current[first])
        self.assertEqual(current[second]["stars"], 23)
        self.now += timedelta(minutes=16)
        self.assertEqual(self.refresh.refresh(), 0)

    def test_concurrent_full_collection_wins_over_slow_request(self):
        pid = self.add()
        def update(*_):
            self.store.upsert_result({"id":pid,"name":"New","discoveredAt":iso(self.now)},
                                     {"fullName":"Studio/test1","stars":100,"checkedAt":iso(self.now)},
                                     {"score":90},github_id=1)
            return 19
        self.git.star_count.side_effect = update
        self.assertEqual(self.refresh.refresh(), 0)
        self.assertEqual(self.store.catalog()["repositories"][pid]["stars"],100)

    def test_stopped_worker_and_busy_discovery_do_not_request(self):
        self.add()
        stop = threading.Event()
        stop.set()
        self.assertEqual(self.refresh.refresh(stop), 0)
        self.now += timedelta(hours=1)
        self.store.active_job = Mock(return_value={"state":"running"})
        self.assertEqual(self.refresh.refresh(), 0)
        self.git.star_count.assert_not_called()

    def test_validated_read_only_id_lookup_and_legacy_seed_matching(self):
        client = GitHubClient(http=Mock())
        value = {"id":1498647252,"private":False,"visibility":"public","full_name":"new/project",
                 "stargazers_count":92,"created_at":"2026-12-16T03:04:48Z"}
        def answer(**patch):
            client.http.request.return_value = Response(200, {}, json.dumps(dict(value,**patch)).encode(), "")
        answer()
        self.assertEqual(client.star_count("old/Project","1498647252",None),92)
        self.assertEqual(client.http.request.call_args.args[0],"https://api.github.com/repositories/1498647252")
        self.assertEqual(client.star_count("old/Project",1498647252,None),92)
        for bad_id in (0, False, -1, "0", "3/path", "１２３"):
            with self.subTest(bad_id=bad_id), self.assertRaises(DiscoveryError) as error:
                client.star_count("old/Project",bad_id,None)
            self.assertEqual(error.exception.code,"invalid_repository_id")
        self.assertEqual(client.star_count("NEW/Project",None,value["created_at"]),92)
        with self.assertRaises(DiscoveryError):
            client.star_count("new/project",None,iso(self.now))
        for patch in ({"id":999},{"private":True},{"private":None},{"visibility":"internal"},
                      {"stargazers_count":None},{"stargazers_count":True},{"stargazers_count":-1}):
            answer(**patch)
            with self.subTest(patch=patch), self.assertRaises(DiscoveryError):
                client.star_count("old/project","1498647252",None)

    def test_invalid_result_rolls_back_whole_batch(self):
        self.add()
        self.add(2)
        a,b = self.store.star_targets()
        old = self.store.catalog()
        with self.assertRaises(ValueError):
            self.store.save_star_batch([(a,91,iso(self.now)),(b,-3,iso(self.now))],{})
        self.assertEqual(self.store.catalog(),old)
        self.assertIsNone(self.store.get_meta("starRefresh"))
