import unittest

from backend.errors import DiscoveryError
from backend.github import GitHubClient


class PublicScopeTests(unittest.TestCase):
    def test_private_repository_is_rejected_before_readme_or_model_data_is_read(self):
        client = GitHubClient()
        client._api = lambda path: self.fail("private README must never be requested")
        with self.assertRaises(DiscoveryError) as result:
            client.collect("example/private", metadata={"full_name": "example/private", "private": True})
        self.assertEqual(result.exception.code, "repository_private")
        self.assertEqual(result.exception.field, "repositories")
        self.assertIn("公开", result.exception.action)

    def test_authenticated_search_results_only_admit_public_projects(self):
        client = GitHubClient()
        client._api = lambda path: {"items": [
            {"full_name": "example/private", "private": True},
            {"full_name": "example/internal", "visibility": "internal"},
            {"full_name": "example/public", "private": False}
        ]}
        self.assertEqual([item["full_name"] for item in client.search(["creative"], 8)],
                         ["example/public"])

    def test_direct_repository_lookup_keeps_public_only_contract(self):
        client = GitHubClient()
        client._api = lambda path: {"full_name": "example/private", "name": "private", "private": True}
        with self.assertRaises(DiscoveryError) as result:
            client.repository("example/private")
        self.assertEqual(result.exception.code, "repository_private")
