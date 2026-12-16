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
        self.assertEqual(self.service.catalog()["repositories"][self.service.catalog()["projects"][-1]["id"]]["fullName"], "studio/puppet")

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
        self.assertEqual(len(self.service.catalog()["projects"]), 2)
        job2, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(job2["id"])
        self.assertEqual(len(self.service.catalog()["projects"]), 2)
        self.assertTrue(self.service.catalog()["repositories"][self.service.catalog()["projects"][-1]["id"]]["checkedAt"].endswith("Z"))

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
