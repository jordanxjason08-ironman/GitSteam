import tempfile
import unittest
from pathlib import Path

from backend.content import project_id
from backend.scoring import build_project
from backend.store import Store


class RepositoryIdentityTests(unittest.TestCase):
    def test_last_finished_job_is_available_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.sqlite3"
            store = Store(path)
            self.assertIsNone(store.last_job())
            for job_id in ["first", "second"]:
                store.create_or_reuse_job({"id": job_id, "state": "completed", "createdAt": "2026-12-11T00:00:00Z"},
                                          None, job_id)
            store.close()
            store = Store(path)
            try:
                self.assertIsNone(store.active_job())
                self.assertEqual(store.last_job()["id"], "second")
            finally:
                store.close()

    def make_result(self, full_name, numeric_id):
        evaluation = {"score": 80, "decision": "published", "category": "creation",
                      "reasons": ["有演示"], "weaknesses": [], "mode": "rules"}
        collected = {
            "metadata": {"id": numeric_id, "full_name": full_name, "name": full_name.split("/")[-1],
                         "description": "Creative coding tool", "topics": ["creative-coding"]},
            "media": [], "liveDemos": [], "sources": [],
            "readmeUrl": "https://github.com/" + full_name + "/blob/main/README.md",
        }
        project = build_project(collected, evaluation)
        repository = {"fullName": full_name, "url": "https://github.com/" + full_name,
                      "checkedAt": "2026-12-11T00:00:00Z"}
        return project, repository, evaluation

    def test_github_identity_survives_rename_and_distinguishes_reused_name(self):
        self.assertEqual(project_id("studio/original", 101), project_id("studio/renamed", 101))
        self.assertNotEqual(project_id("studio/original", 101), project_id("studio/original", 202))
        self.assertEqual(project_id("studio/original"), project_id("STUDIO/ORIGINAL"))

    def test_reused_repository_name_cannot_inherit_manual_approval(self):
        from backend.errors import DiscoveryError
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "catalog.sqlite3")
            try:
                original = store.upsert_result(*self.make_result("studio/old", 101), github_id=101)
                store.publish(original["project"]["id"])
                with self.assertRaises(DiscoveryError) as error:
                    store.upsert_result(*self.make_result("studio/old", 202), github_id=202)
                self.assertEqual(error.exception.code, "repository_replaced")
                self.assertIn("原仓库的新地址", error.exception.action)
                self.assertEqual([p["id"] for p in store.catalog()["projects"]], [original["project"]["id"]])
            finally:
                store.close()

    def test_legacy_link_survives_rename_then_original_name_can_be_reused(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "catalog.sqlite3")
            try:
                original, repository, evaluation = self.make_result("studio/original", 101)
                original["id"] = "gh-0fd936e1c2d8"  # Existing URL from the earlier name-based format.
                first = store.upsert_result(original, repository, evaluation, github_id=101)
                renamed, repository, evaluation = self.make_result("studio/renamed", 101)
                second = store.upsert_result(renamed, repository, evaluation, github_id=101)
                self.assertEqual(second["project"]["id"], first["project"]["id"])
                replacement, repository, evaluation = self.make_result("studio/original", 202)
                third = store.upsert_result(replacement, repository, evaluation, github_id=202)
                self.assertNotEqual(third["project"]["id"], second["project"]["id"])
                self.assertEqual(store.catalog()["projects"], [])
                store.publish(second["project"]["id"])
                store.publish(third["project"]["id"])
                projects = store.catalog()["projects"]
                self.assertEqual(len(projects), 2)
                self.assertEqual({project["repo"] for project in projects},
                                 {"https://github.com/studio/renamed", "https://github.com/studio/original"})
            finally:
                store.close()
