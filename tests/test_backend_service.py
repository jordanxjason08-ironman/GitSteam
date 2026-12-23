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

    def test_rotation_uses_successful_batch_stars_then_previous_slots_and_preserves_pins(self):
        original = self.github.collect
        values = {"a": 400, "b": 120, "c": 920, "d": 300, "e": 210, "f": 920, "g": 80}

        def collect(full_name, metadata=None):
            snapshot = original(full_name, metadata)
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
        self.assertEqual(status["settings"]["maxRepos"], 8)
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
