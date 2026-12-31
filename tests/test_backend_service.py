import copy
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from test_backend_content import backend_module
import test_backend_content as content_fixtures


class FakeGitHub:
    def __init__(self, failures=None):
        self.failures = failures or {}
        self.calls = []

    def begin_batch(self):
        pass

    def trending(self):
        return []

    def search(self, queries, max_repos, known=None, now=None):
        return []

    def collect(self, full_name, metadata=None):
        from backend.errors import DiscoveryError
        self.calls.append(full_name)
        if full_name in self.failures:
            raise DiscoveryError(self.failures[full_name], "这个仓库未能读取。", "请稍后重试这个仓库。")
        metadata = content_fixtures.ScoringTests().rich()
        metadata.update(full_name=full_name, id=sum(ord(x) for x in full_name), name=full_name.split("/")[1])
        return {"metadata": metadata, "readme": "# Animation editor\n## Installation\n## Usage\n## Examples\n" + "Create interactive 3D animation. " * 30,
                "readmeUrl": "https://github.com/%s/blob/main/README.md" % full_name,
                "media": [{"id": "clip", "type": "video", "kind": "video", "url": "https://studio.example/demo.mp4", "title": "Demo", "sourceUrl": "https://github.com/" + full_name}],
                "sources": [{"url": "https://github.com/" + full_name, "title": "README"}],
                "liveDemos": [{"url": "https://studio.example/play", "title": "Play", "embeddable": False}], "warnings": []}


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.module = backend_module(self, "service")
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / "dist").mkdir()
        seed = {"id": "seed", "name": "Manual description", "repo": "https://github.com/manual/seed", "subtitle": "人工保留", "media": [{"id": "original", "url": "https://official.example/a.png"}], "tags": [], "steps": [], "watch": "人工说明", "learn": "人工说明", "sources": [], "liveDemos": []}
        (self.root / "dist" / "projects.js").write_text("window.ATLAS_PROJECTS = " + json.dumps([seed]) + ";\n", encoding="utf-8")
        (self.root / "dist" / "repository-snapshot.js").write_text('window.ATLAS_REPOSITORY_SNAPSHOT = {"checkedAt":"2026-12-10T00:00:00Z","repositories":{"seed":{"fullName":"manual/seed","stars":12}}};', encoding="utf-8")
        from backend.config import Config
        self.github = FakeGitHub()
        self.service = self.module.DiscoveryService(Config(self.root), github=self.github)

    def tearDown(self):
        self.service.close()
        self.folder.cleanup()

    def test_weekly_upgrade_and_manual_submission_do_not_move_thursday(self):
        from backend.config import Config
        from backend.timeutil import parse_iso
        store = self.service.store
        self.service.update_settings({"maxRepos": 8, "threshold": 61})
        store.set_meta({"thursdaySchedule": False})
        self.service.close()
        self.service = service = self.module.DiscoveryService(Config(self.root), github=self.github)
        self.assertEqual(service.status()["settings"]["maxRepos"], 16)
        self.assertEqual(service.status()["settings"]["threshold"], 61)
        due = parse_iso(service.status()["nextRunAt"])
        self.assertEqual((due.weekday(), due.hour, due.minute), (3, 1, 0))
        self.assertFalse(service.check_schedule(due - timedelta(seconds=1)))
        job, _ = service.submit({"repositories": ["https://github.com/owner/demo"]})
        self.assertFalse(service.check_schedule(due))
        manual = service.execute(job["id"])
        self.assertEqual(manual["submission"]["id"], service.candidates()["items"][0]["id"])
        self.assertEqual(manual["submission"]["status"], "candidate")
        self.assertEqual(parse_iso(service.status()["nextRunAt"]), due)
        self.assertTrue(service.check_schedule(due))
        self.assertFalse(service.check_schedule(due))
        self.github.search = lambda queries, limit, known: [{"full_name":"studio/project-"+chr(65+i)} for i in range(limit)]
        result = service.execute(service.status()["activeJob"]["id"])
        self.assertEqual(result["counts"]["candidates"], 16)
        self.assertEqual(len(service.candidates()["items"]), 17)
        self.assertEqual(len(service.catalog()["projects"]), 1)
        self.assertEqual(parse_iso(service.status()["nextRunAt"]), due + timedelta(days=7))
        self.assertTrue(service.check_schedule(due + timedelta(days=17)))
        self.assertEqual(parse_iso(service.status()["nextRunAt"]), due + timedelta(days=21))

    def test_discovery_uses_reserve_for_individual_failures_but_not_rate_limits(self):
        self.github.search = lambda queries, limit, known: [{"full_name":"studio/"+chr(65+i)} for i in range(limit)]
        self.github.failures["studio/A"] = "network_timeout"
        job, _ = self.service.submit()
        result = self.service.execute(job["id"])
        self.assertEqual((result["state"], result["counts"]["candidates"], result["done"]), ("partial", 16, 17))
        self.assertEqual(len(self.github.calls), 17)
        self.assertEqual(len(self.service.candidates()["items"]), 16)
        self.github.calls.clear()
        self.github.failures["studio/A"] = "github_rate_limit"
        job, _ = self.service.submit()
        result = self.service.execute(job["id"])
        self.assertEqual(self.github.calls, ["studio/A"])
        self.assertEqual(result["counts"]["failed"], 16)
        self.assertEqual(len(self.service.candidates()["items"]), 16)

    def test_manual_and_scheduled_trending_reserve_slots_and_require_review(self):
        from backend.timeutil import parse_iso
        def trend(name, gain):
            return {"id":sum(map(ord, name)), "full_name":name, "gain":gain}
        daily = [trend("org/"+letter, 100-i) for i,letter in enumerate("ABCDEFGH")]
        self.github.trending = lambda: daily
        self.github.repository = lambda name: dict(trend(name, 0), private=False)
        def search(queries, limit, known):
            self.assertIn("org/a", known)
            return [{"full_name":"studio/"+chr(65+i)} for i in range(limit)]
        self.github.search = search
        job, _ = self.service.submit()
        result = self.service.execute(job["id"])
        self.assertEqual(result["trending"]["candidates"],4)
        self.assertEqual(result["counts"]["candidates"],16)
        self.assertEqual(len(self.service.catalog()["projects"]),1)
        self.assertEqual(self.github.calls[:4],["org/A","org/B","org/C","org/D"])
        candidates = [i for i in self.service.candidates()["items"] if i.get("trending")]
        self.assertEqual(len(candidates),4)
        promoted = candidates[0]["id"]
        self.service.publish(promoted)
        self.service.dismiss(candidates[1]["id"])
        repo = self.service.catalog()["repositories"][promoted]
        self.assertEqual(repo["rising"], candidates[0]["trending"])
        self.github.search = lambda *args, **kwargs: []
        self.assertTrue(self.service.check_schedule(parse_iso(self.service.status()["nextRunAt"])))
        scheduled = self.service.execute(self.service.status()["activeJob"]["id"])
        self.assertEqual(scheduled["trending"]["candidates"], 4)
        self.assertEqual(self.github.calls[16:],["org/E","org/F","org/G","org/H"])
        self.assertEqual(len(self.service.catalog()["projects"]),2)
        job, _ = self.service.submit({"repositories":["manual/single"]})
        self.assertNotIn("trending", self.service.execute(job["id"]))

    def test_trending_outage_and_replaced_repo_fall_back_to_topics(self):
        from backend.errors import DiscoveryError
        def unavailable():
            raise DiscoveryError("network_timeout","日榜超时","稍后重试")
        self.github.trending = unavailable
        self.github.search = lambda *args, **kwargs: [{"full_name":"topic/a"}]
        self.service.update_settings({"maxRepos":1})
        job,_ = self.service.submit()
        result = self.service.execute(job["id"])
        self.assertEqual(result["state"],"partial")
        self.assertEqual(result["errors"][0]["repo"],"GitHub Trending")
        self.assertEqual(self.github.calls,["topic/a"])
        self.github.trending = lambda: [{"id":123, "full_name":"dev/renamed", "gain":23}]
        self.github.repository = lambda _: {"id":456,"private":False}
        self.github.search = lambda *args, **kwargs: [{"full_name":"topic/b"}]
        job,_ = self.service.submit()
        result = self.service.execute(job["id"])
        self.assertEqual(result["errors"][0]["code"], "trending_changed")
        self.assertEqual(result["trending"]["candidates"], 0)
        self.assertEqual(self.github.calls, ["topic/a","topic/b"])

    def test_review_archive_protect_restore_and_30_day_cycle(self):
        from backend.errors import DiscoveryError
        from backend.timeutil import parse_iso
        store = self.service.store
        old = store.reviews()["items"][0]
        self.assertIn("observedAt", old)
        self.assertNotIn("publishedAt", old)
        job, _ = self.service.submit({"repositories": ["owner/visual"]})
        self.service.execute(job["id"])
        key = self.service.candidates()["items"][0]["id"]
        self.assertEqual(len(store.reviews()["items"]), 1)
        self.service.publish(key)
        def read(now=None):
            return next(r for r in store.reviews(now)["items"] if r["id"] == key)
        due = parse_iso(read()["publishedAt"]) + timedelta(days=30)
        self.assertFalse(read(due - timedelta(seconds=1))["due"])
        self.assertTrue(read(due)["due"])
        keep = dict(id=key, action="keep", revision=0)
        self.assertEqual(store.review(keep, due), store.review(keep, due + timedelta(days=1)))
        self.assertEqual(parse_iso(read()["dueAt"]), due + timedelta(days=30))
        pins = {"pins": [key]+[None]*4, "revision": 0}
        store.update_featured(pins)
        archive = dict(id=key, action="archive", revision=1)
        with self.assertRaises(DiscoveryError) as conflict:
            store.review(archive)
        self.assertEqual(conflict.exception.code, "review_pinned")
        store.update_featured({"pins": [None]*5, "revision": 1})
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda _: store.review(archive, due), range(2)))
        self.assertEqual(replies[0], replies[1])
        self.assertNotIn(key, self.service.catalog()["featuredIds"])
        self.assertTrue(next(p for p in self.service.catalog()["projects"] if p["id"]==key)["archived"])
        self.assertTrue(store.published_repository(key))
        self.assertFalse(read(due + timedelta(days=60))["due"])
        self.assertRaises(DiscoveryError, store.update_featured, dict(pins, revision=2))
        self.assertRaises(DiscoveryError, store.review, keep)
        store.review(dict(id=key, action="restore", revision=2), due)
        self.assertIn(key, self.service.catalog()["featuredIds"])
        self.assertEqual(read()["revision"], 3)

    def test_cover_tier_respects_200_boundary_and_explicit_pins(self):
        original = self.github.collect
        def collect(name, metadata=None):
            result = original(name)
            result["metadata"]["stargazers_count"] = {"studio/a":201,"studio/b":200,"studio/c":8}[name]
            if name != "studio/a":
                result["media"][0].update(poster="https://studio.example/demo.png", unavailable=name=="studio/b")
            return result
        self.github.collect = collect
        job, _ = self.service.submit({"repositories": ["studio/" + n for n in "abc"]})
        self.service.execute(job["id"])
        projects = self.service.candidates()["items"]
        keys = {p["project"]["name"]: p["id"] for p in projects}
        self.assertEqual(projects[-1]["id"], keys["b"])
        for n in "acb":
            self.service.publish(keys[n])
        order = self.service.catalog()["featuredIds"]
        self.assertLess(order.index(keys["a"]), order.index(keys["b"]))
        self.assertLess(order.index(keys["c"]), order.index(keys["b"]))
        pinned = self.service.store.update_featured({"pins":[keys["b"]]+[None]*4, "revision":0})
        self.assertEqual(pinned["featured"]["ids"][0], keys["b"])

    def test_rotation_uses_successful_batch_stars_then_previous_slots_and_preserves_pins(self):
        original = self.github.collect
        values = {"a": 400, "b": 120, "c": 920, "d": 300, "e": 210, "f": 920, "g": 80}

        def collect(full_name, metadata=None):
            snapshot = original(full_name, metadata)
            snapshot["media"][0]["poster"] = "https://studio.example/poster.jpg"
            snapshot["metadata"]["stargazers_count"] = values[full_name.split("/")[1]]
            return snapshot

        def run(names):
            job, _ = self.service.submit({"repositories": ["studio/" + n for n in names]})
            return self.service.execute(job["id"])

        self.github.collect = collect
        self.service.update_settings({"threshold": 0})
        self.github.failures["studio/z"] = "network_timeout"
        batch = run("zfbadec")
        self.assertEqual(batch["state"], "partial")
        self.assertEqual(batch["counts"]["published"], 0)
        self.assertEqual(batch["counts"]["candidates"], 6)
        self.assertEqual(self.service.catalog()["featuredIds"], ["seed"])
        self.assertEqual(self.service.status()["recentPublications"], [])
        keys = {item["project"]["name"]: item["id"] for item in self.service.candidates()["items"]}
        for c in "badfec":
            self.service.publish(keys[c])
        refreshed = run("fbadec")
        self.assertEqual([r["name"] for r in refreshed["updatedProjects"]], list("cfadeb"))
        self.assertEqual(self.service.catalog()["featuredIds"], [keys[c] for c in "cfade"])
        pins = [keys["e"], None, keys["c"], None, None]
        result = self.service.store.update_featured({"pins": pins, "revision": 0})
        self.assertEqual(result["featured"]["ids"], [keys[c] for c in "efcad"])
        second = run("bg")
        self.assertEqual(second["counts"]["updated"], 1)
        self.assertEqual(second["counts"]["published"], 0)
        self.assertEqual(second["counts"]["candidates"], 1)
        self.assertEqual(second["updatedProjects"][0]["id"], keys["b"])
        self.assertEqual(second["publishedProjects"], [])
        self.assertEqual(self.service.catalog()["featuredIds"], [keys[c] for c in "ebcfa"])
        run("z")
        self.assertEqual(self.service.status()["recentPublications"], [])
        self.assertEqual(self.service.catalog()["featuredIds"], [keys[c] for c in "ebcfa"])
        self.service.close()
        from backend.config import Config
        self.service = self.module.DiscoveryService(Config(self.root), github=self.github)
        self.assertEqual(self.service.status()["featured"]["pins"], pins)
        result = self.service.store.update_featured({"pins": [None] * 5, "revision": 1})
        self.assertEqual(result["featured"]["ids"], [keys[c] for c in "bcfad"])

    def test_old_settings_and_scheduled_discovery_never_publish_even_perfect_scores(self):
        from backend.config import Config
        original = self.service.status()
        self.service.store.set_meta({"settings": dict(original["settings"], autoPublish=True, threshold=0)})
        self.service.close()
        self.service = self.module.DiscoveryService(Config(self.root), github=self.github)
        self.assertFalse(self.service.status()["settings"]["autoPublish"])
        self.assertEqual(self.service.status()["nextRunAt"], original["nextRunAt"])
        with self.assertRaises(self.module.DiscoveryError) as error:
            self.service.update_settings({"autoPublish": True})
        self.assertEqual(error.exception.field, "autoPublish")
        self.assertIn("手动收录", str(error.exception))
        self.assertIn("false", error.exception.action)
        self.github.search = lambda *args, **kw: [{"full_name": "studio/b"}, {"full_name": "studio/a"}]
        job, _ = self.service.submit(trigger="scheduled")
        job["settings"]["autoPublish"] = True  # queued before upgrade
        self.service.store.save_job(job)
        result = self.service.execute(job["id"])
        self.assertEqual(result["counts"]["candidates"], 2)
        self.assertEqual(result["publishedProjects"], [])
        for name, score in [("z", 100), ("c", 3), ("a", 100)]:
            self.service.store.upsert_result({"id": name, "discoveredAt": "2026-12-11"},
                {"fullName": "studio/" + name}, {"decision": "published", "score": score})
        items = self.service.candidates()["items"]
        self.assertEqual([i["repository"]["fullName"] for i in items], ["studio/a","studio/z","studio/b","studio/c"])
        self.assertTrue(all(i["project"]["evaluation"]["decision"] == "candidate" for i in items))
        self.assertEqual(self.service.catalog()["featuredIds"], ["seed"])
        self.assertEqual(len(self.service.catalog()["projects"]), 1)
        self.assertEqual(self.service.catalog()["catalogVersion"], original["catalogVersion"])

    def test_manual_publication_is_promoted_only_once_and_concurrent_edits_are_checked(self):
        self.service.update_settings({"autoPublish": False})
        job, _ = self.service.submit({"repositories": ["x/a", "x/b"]})
        result = self.service.execute(job["id"])
        self.assertEqual(result["publishedProjects"], [])
        self.assertEqual(self.service.catalog()["featuredIds"], ["seed"])
        a, b = (c["id"] for c in self.service.candidates()["items"])
        for key in (a, b, a):
            self.service.publish(key)
        self.assertEqual(self.service.catalog()["featuredIds"], [b, a, "seed"])
        self.assertEqual(self.service.status()["recentPublications"], [])

        def save(key):
            from backend.errors import DiscoveryError
            try:
                self.service.store.update_featured({"revision": 0, "pins": [key] + [None] * 4})
                return "saved"
            except DiscoveryError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(save, [a, b])), ["saved", "featured_conflict"])

    def test_legacy_rotation_import_requires_exact_batch_and_preserves_job(self):
        job, _ = self.service.submit({"repositories": ["x/a", "x/b"]})
        done = self.service.execute(job["id"])
        from backend.store import ranked, publication
        done.pop("publishedProjects")
        done["settings"]["autoPublish"] = True
        done["counts"]["candidates"] = 0
        items = self.service.candidates()["items"]
        for item in items:
            self.service.publish(item["id"])
        expected = ranked([publication(i["project"], i["repository"], i["evaluation"]) for i in items])
        done["finishedAt"] = "2099-01-01T00:00:00Z"
        done.pop("updatedProjects")
        store = self.service.store
        for discrepancy in (1, 0):
            done["counts"]["published"] = len(expected) + discrepancy
            with store.connection:
                store.connection.execute("DELETE FROM meta WHERE key IN ('featuredQueue','recentPublications')")
                store.connection.execute("UPDATE jobs SET payload=? WHERE id=?", (json.dumps(done), done["id"]))
            store.initialize_featured()
            self.assertEqual(store.last_job().get("publishedProjects"), None if discrepancy else expected)
            self.assertEqual(store.get_job(done["id"]), done)
        self.assertEqual(store.featured()["ids"][:2], [p["id"] for p in expected])

    def test_initial_catalog_preserves_seed_and_does_not_run_network_on_start(self):
        self.assertEqual(len(self.service.catalog()["projects"]), 1)
        self.assertEqual(self.service.catalog()["projects"][0]["subtitle"], "人工保留")
        status = self.service.status()
        self.assertEqual(status["settings"]["cadence"], "weekly")
        self.assertEqual(status["settings"]["threshold"], 70)
        self.assertEqual(status["settings"]["maxRepos"], 16)
        self.assertEqual(status["scoringMode"], "rules")
        self.assertFalse(status["modelConfigured"])
        self.assertGreater(status["nextRunAt"], status["lastRunAt"] or "")
        self.assertEqual(self.github.calls, [])

    def test_chinese_overlay_preserves_stored_official_records_and_repository_identity(self):
        from backend.config import Config
        self.service.close()
        source = self.github.collect("maker/chinese-test")
        (self.root / "src").mkdir()
        (self.root / "src/chinese-translations.json").write_text(json.dumps({"entries": {
            source["metadata"]["description"]: "用于创意交互的动画工具。", "Demo": "官方演示"
        }}))
        self.service = self.module.DiscoveryService(Config(self.root, translation_enabled=True), github=self.github)
        job, _ = self.service.submit({"repositories": ["maker/chinese-test"]}, "chinese-overlay")
        self.service.execute(job["id"])
        self.service.publish(self.service.candidates()["items"][0]["id"])
        shown = self.service.catalog()["projects"][-1]
        raw = self.service.store.catalog()["projects"][-1]
        self.assertEqual(shown["id"], raw["id"])
        self.assertEqual(shown["subtitle"], "用于创意交互的动画工具。")
        self.assertEqual(raw["subtitle"], source["metadata"]["description"])
        self.assertEqual(shown["subtitleOriginal"], raw["subtitle"])
        self.assertEqual(shown["media"][0]["title"], "官方演示")
        self.assertEqual(shown["media"][0]["titleOriginal"], raw["media"][0]["title"])
        self.assertEqual(shown["media"][0]["url"], raw["media"][0]["url"])
        self.assertEqual(shown["evaluation"], raw["evaluation"])
        self.assertTrue(self.service.status()["translations"]["enabled"])

    def test_idempotency_and_single_active_job_are_atomic_under_concurrency(self):
        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(lambda i: self.service.submit({"repositories": ["studio/puppet", "studio/puppet"]}, "same-key"), range(12)))
        self.assertEqual(len({job["id"] for job, created in results}), 1)
        self.assertEqual(sum(created for job, created in results), 1)
        original = results[0][0]
        active, created = self.service.submit({"repositories": ["another/repo"]})
        self.assertEqual(active["id"], original["id"])
        self.assertFalse(created)
        self.service.execute(original["id"])
        job, created = self.service.submit({"repositories": ["studio/puppet", "studio/puppet"]}, "same-key")
        self.assertEqual(job["id"], original["id"])
        self.assertFalse(created)
        self.assertEqual(self.github.calls, ["studio/puppet"])
        self.assertEqual([i["repository"]["fullName"] for i in self.service.candidates()["items"]], ["studio/puppet"])

    def test_partial_failure_keeps_success_and_repository_recollection_deduplicates(self):
        self.github.failures["broken/repo"] = "network_timeout"
        job, created = self.service.submit({"repositories": ["studio/puppet", "broken/repo"]})
        self.service.execute(job["id"])
        done = self.service.get_job(job["id"])
        self.assertEqual(done["state"], "partial")
        self.assertEqual(done["done"], 2)
        self.assertEqual(done["counts"]["failed"], 1)
        self.assertEqual(done["errors"][0]["repository"], "broken/repo")
        self.assertEqual(done["errors"][0]["code"], "network_timeout")
        self.assertEqual(len(self.service.catalog()["projects"]), 1)
        job2, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(job2["id"])
        items = self.service.candidates()["items"]
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["repository"]["checkedAt"].endswith("Z"))

    def test_batch_creates_restore_point_before_new_catalog_entries(self):
        job, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(job["id"])
        backups = list((self.root / ".work" / "backups").glob("*before-run*.sqlite3"))
        self.assertEqual(len(backups), 1)
        saved = sqlite3.connect(str(backups[0]))
        self.assertEqual(saved.execute("SELECT count(*) FROM projects").fetchone()[0], 1)
        saved.close()

    def test_rate_limit_stops_pending_repositories_without_more_network_requests(self):
        self.github.failures["limited/repo"] = "github_rate_limit"
        job, _ = self.service.submit({"repositories": ["studio/puppet", "limited/repo", "pending/repo"]})
        self.service.execute(job["id"])
        result = self.service.get_job(job["id"])
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["done"], 3)
        self.assertEqual(result["counts"]["failed"], 2)
        self.assertNotIn("pending/repo", self.github.calls)
        self.assertEqual(result["errors"][-1]["code"], "batch_stopped")

    def test_repository_rename_preserves_project_id_and_uniqueness(self):
        from backend.scoring import build_project, evaluate
        from backend.github import repository_snapshot
        old = self.github.collect("studio/old")
        old["metadata"]["id"] = 78123
        evaluation = evaluate(old["metadata"], old["readme"], old["media"], old["liveDemos"])
        project = build_project(old, evaluation)
        old_id = project["id"]
        self.service.store.upsert_result(project, repository_snapshot(old["metadata"]), evaluation, 78123)
        self.service.publish(old_id)
        renamed = self.github.collect("studio/new")
        renamed["metadata"]["id"] = 78123
        result = self.service.store.upsert_result(build_project(renamed, evaluation), repository_snapshot(renamed["metadata"]), evaluation, 78123)
        self.assertEqual(result["project"]["id"], old_id)
        self.assertEqual(len(self.service.catalog()["projects"]), 2)

    def test_candidate_manual_publish_dismiss_and_publish_are_idempotent(self):
        self.service.update_settings({"threshold": 100})
        job, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(job["id"])
        items = self.service.candidates()["items"]
        self.assertEqual(len(items), 1)
        candidate_id = items[0]["id"]
        self.service.dismiss(candidate_id)
        self.assertEqual(self.service.candidates()["items"][0]["status"], "dismissed")
        project = self.service.publish(candidate_id)
        self.assertEqual(project["id"], candidate_id)
        self.assertEqual(self.service.publish(candidate_id)["id"], candidate_id)
        self.assertEqual(len(self.service.catalog()["projects"]), 2)
        self.assertEqual(self.service.candidates()["items"], [])

    def test_restarts_preserve_settings_catalog_and_mark_active_job_interrupted(self):
        self.service.update_settings({"cadence": "monthly", "maxRepos": 3})
        completed, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(completed["id"])
        self.service.publish(self.service.candidates()["items"][0]["id"])
        pending, _ = self.service.submit({"repositories": ["another/repo"]})
        self.service.close()
        from backend.config import Config
        self.service = self.module.DiscoveryService(Config(self.root), github=self.github)
        self.assertEqual(self.service.get_job(pending["id"])["state"], "interrupted")
        self.assertEqual(self.service.status()["settings"]["cadence"], "monthly")
        self.assertEqual(len(self.service.catalog()["projects"]), 2)
        self.assertEqual(self.github.calls, ["studio/puppet"])

    def test_seed_refresh_never_overwrites_manual_project_or_media(self):
        job, _ = self.service.submit({"repositories": ["manual/seed"]})
        self.service.execute(job["id"])
        seed = self.service.catalog()["projects"][0]
        self.assertEqual(seed["id"], "seed")
        self.assertEqual(seed["subtitle"], "人工保留")
        self.assertEqual(seed["media"][0]["id"], "original")

    def test_settings_fields_return_specific_error_without_changing_saved_values(self):
        for values, field in [({"maxRepos": 0}, "maxRepos"), ({"threshold": "70"}, "threshold"), ({"cadence": "daily"}, "cadence"), ({"queries": []}, "queries"), ({"aiApiKey": "private"}, "aiApiKey")]:
            with self.subTest(values=values), self.assertRaises(Exception) as caught:
                self.service.update_settings(values)
            self.assertEqual(caught.exception.field, field)
            self.assertTrue(caught.exception.action)
        self.assertEqual(self.service.status()["settings"]["threshold"], 70)

    def test_schedule_monthly_is_thirty_days_and_due_task_does_not_duplicate(self):
        now = datetime(2026, 12, 11, tzinfo=timezone.utc)
        self.service.update_settings({"cadence": "monthly"}, now=now)
        self.assertEqual(self.service.status()["nextRunAt"], "2027-01-10T00:00:00Z")
        self.assertFalse(self.service.check_schedule(now=now + timedelta(days=29)))
        self.assertTrue(self.service.check_schedule(now=now + timedelta(days=30)))
        self.assertFalse(self.service.check_schedule(now=now + timedelta(days=30)))
        self.service.update_settings({"cadence": "manual"}, now=now)
        self.assertIsNone(self.service.status()["nextRunAt"])

    def test_store_backup_is_complete_and_seed_wrapper_is_strict_json(self):
        backup = self.service.store.backup()
        connection = sqlite3.connect(str(backup))
        self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(connection.execute("SELECT count(*) FROM projects").fetchone()[0], 1)
        connection.close()
        store = backend_module(self, "store")
        with self.assertRaises(Exception):
            store.read_js_json('window.ATLAS_PROJECTS = []; process.exit(1);', "ATLAS_PROJECTS")


if __name__ == "__main__":
    unittest.main()
