import base64
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import test_backend_content as fixtures
from test_backend_content import backend_module


class CollectionTests(unittest.TestCase):
    def test_daily_trending_requires_a_matching_heading_id_and_daily_gain(self):
        from backend.github import GitHubClient, repository_snapshot
        from backend.net import Response, SafeHttpClient
        from backend.errors import DiscoveryError

        def row(key, name, count):
            data = json.dumps({"payload": {"record_id":key, "click_target":"REPOSITORY"}})
            return f"""<article><h2><a href="/{name}" data-hydro-click='{data}'>Repo</a></h2>
                <a>15,000</a><span>{count}</span></article>"""

        html = (row(2, "org/new", "1 star today") + row(1, "org/top", "2,004 stars today")
                + row(1, "org/renamed", "14 stars today") + row(3, "org/week", "5 stars this week")
                + row(4, "invalid", "9 stars today") + row(True, "org/bad", "5 stars today"))
        def transport(url, **kwargs):
            self.assertEqual(url, "https://github.com/trending?since=daily")
            self.assertNotIn("Authorization", kwargs["headers"])
            return Response(200, {}, html.encode(), url)
        client = GitHubClient(SafeHttpClient(transport=transport, resolver=lambda _: ["93.184.216.34"]),
                              token="test", max_requests=2)
        self.assertEqual(client.trending(), [{"id":1, "full_name":"org/top", "gain":2004},
                                             {"id":2, "full_name":"org/new", "gain":1}])
        html = "<article>missing markers</article>"
        for reason in ("trending_unavailable", "request_budget"):
            with self.assertRaises(DiscoveryError) as caught:
                client.trending()
            self.assertEqual(caught.exception.code, reason)
        for bad in [False, None, -1]:
            with self.assertRaises(DiscoveryError):
                repository_snapshot({"full_name":"org/new", "stargazers_count":bad})

    def test_default_queries_include_ai_agents_and_desktop_pets_with_five_query_cap(self):
        config = backend_module(self, "config")
        service = backend_module(self, "service")
        defaults = config.DEFAULT_SETTINGS
        self.assertEqual(len(defaults["queries"]), 5)
        self.assertTrue(any("topic:ai-agent" in query and "created:>{recent}" in query for query in defaults["queries"]))
        self.assertTrue(any("topic:desktop-pet" in query and "stars:>5" in query for query in defaults["queries"]))
        self.assertEqual(len(service.validate_settings({"queries": defaults["queries"]}, defaults)["queries"]), 5)
        with self.assertRaises(Exception) as caught:
            service.validate_settings({"queries": defaults["queries"] + ["topic:extra"]}, defaults)
        self.assertEqual(caught.exception.field, "queries")

    def test_collects_actual_readme_path_and_official_page_without_forwarding_token(self):
        net = backend_module(self, "net")
        github = backend_module(self, "github")
        calls = []
        metadata = fixtures.ScoringTests().rich()
        metadata["homepage"] = "https://studio.example/"
        readme = '# Puppet\n![Animation](./assets/demo.gif)\n## Usage\n' + "creative coding animation editor " * 20
        def transport(url, **kwargs):
            calls.append((url, kwargs["headers"]))
            if url.endswith("/repos/studio/puppet"):
                body = json.dumps(metadata).encode()
            elif url.endswith("/readme"):
                body = json.dumps({"path": "docs/README.md", "html_url": "https://github.com/studio/puppet/blob/main/docs/README.md", "encoding": "base64", "content": base64.b64encode(readme.encode()).decode()}).encode()
            else:
                body = b'<meta property="og:image" content="/cover.webp"><video src="/demo.mp4"></video>'
            return net.Response(200, {"content-type": "text/html" if "studio.example" in url else "application/json", "x-ratelimit-remaining": "50", "x-ratelimit-reset": "1893456000"}, body, url)
        client = github.GitHubClient(net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"]), token="private-token")
        result = client.collect("studio/puppet")
        self.assertEqual(result["readme"], readme)
        self.assertTrue(result["readmeUrl"].endswith("/docs/README.md"))
        self.assertIn("https://raw.githubusercontent.com/studio/puppet/main/docs/assets/demo.gif", [m["url"] for m in result["media"]])
        self.assertIn("https://studio.example/demo.mp4", [m["url"] for m in result["media"]])
        self.assertNotIn("Authorization", calls[-1][1])

    def test_search_is_finite_excludes_known_and_expands_ninety_day_date(self):
        net = backend_module(self, "net")
        github = backend_module(self, "github")
        calls = []
        def transport(url, **kwargs):
            calls.append(url)
            return net.Response(200, {}, json.dumps({"items": [{"full_name": "known/repo"}, {"full_name": "studio/one"}, {"full_name": "studio/one"}, {"full_name": "studio/two"}]}).encode(), url)
        client = github.GitHubClient(net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"]))
        items = client.search(["topic:creative-coding created:>{recent}"] * 4, 2, known=["KNOWN/REPO"], now=datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertEqual([x["full_name"] for x in items], ["studio/one", "studio/two"])
        self.assertEqual(len(calls), 1)
        self.assertIn("2026-09-12", calls[0])

    def test_topics_share_batch_and_skip_known_renamed_or_archived_repositories(self):
        net = backend_module(self, "net")
        github = backend_module(self, "github")
        def transport(url, **kwargs):
            rows = ([{"full_name":"studio/archive","archived":True},{"full_name":"studio/renamed","id":1},
                     {"full_name":"studio/a","id":2},{"full_name":"studio/b","id":3}] if "first" in url else
                    [{"full_name":"studio/moved","id":2},{"full_name":"studio/c","id":4}])
            return net.Response(200, {}, json.dumps({"items":rows}).encode(), url)
        client = github.GitHubClient(net.SafeHttpClient(transport=transport, resolver=lambda host:["93.184.216.34"]))
        found = client.search(["first","second"], 3, known={"old/name":"1"})
        self.assertEqual([item["full_name"] for item in found], ["studio/a","studio/c","studio/b"])

    def test_private_official_homepage_is_skipped_with_warning_and_no_request(self):
        net = backend_module(self, "net")
        github = backend_module(self, "github")
        calls = []
        metadata = fixtures.ScoringTests().rich()
        metadata["homepage"] = "http://169.254.169.254/latest/meta-data/"
        def transport(url, **kwargs):
            calls.append(url)
            body = json.dumps({"path": "README.md", "encoding": "base64", "content": base64.b64encode(b"# Puppet").decode()}).encode()
            return net.Response(200, {}, body, url)
        client = github.GitHubClient(net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"]))
        result = client.collect("studio/puppet", metadata=metadata)
        self.assertEqual(len(calls), 1)
        self.assertTrue(any("首页" in warning for warning in result["warnings"]))

    def test_bad_port_repository_input_is_a_field_error(self):
        content = backend_module(self, "content")
        with self.assertRaises(Exception) as caught:
            content.parse_repository("https://github.com:nope/o/r")
        self.assertEqual(getattr(caught.exception, "field", None), "repositories")

    def test_category_ids_are_frontend_compatible_and_ids_cannot_collide_on_hyphens(self):
        scoring = backend_module(self, "scoring")
        content = backend_module(self, "content")
        evaluation = scoring.evaluate(fixtures.ScoringTests().rich(), "", [], [])
        self.assertEqual(evaluation["category"], "creation")
        self.assertNotEqual(content.project_id("foo/bar-baz"), content.project_id("foo-bar/baz"))

    def test_model_adapter_uses_explicit_model_and_validates_finish_reason(self):
        config = backend_module(self, "config")
        model = backend_module(self, "model")
        net = backend_module(self, "net")
        requests = []
        body = {"summary": "用动画编辑器制作交互三维场景", "score": 80, "reasons": ["有演示"], "weaknesses": []}
        def transport(url, **kwargs):
            requests.append((url, kwargs))
            return net.Response(200, {}, json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(body)}}]}).encode(), url)
        client = net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"])
        settings = config.Config(Path("."), ai_base_url="https://model.example/v1", ai_model="chosen-by-user", ai_api_key="private")
        evaluator = model.ModelEvaluator(settings, http=client)
        self.assertEqual(evaluator({}), body)
        request = json.loads(requests[0][1]["data"])
        self.assertEqual(request["model"], "chosen-by-user")
        self.assertEqual(requests[0][0], "https://model.example/v1/chat/completions")
        self.assertEqual(request["response_format"]["type"], "json_schema")

    def test_schema_migration_backs_up_old_database_before_changing_it(self):
        store = backend_module(self, "store")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "discovery.sqlite3"
            connection = sqlite3.connect(str(path))
            connection.execute("CREATE TABLE old_data(value TEXT)")
            connection.execute("INSERT INTO old_data VALUES ('must survive')")
            connection.commit()
            connection.close()
            instance = store.Store(path)
            backups = list((path.parent / "backups").glob("*.sqlite3"))
            self.assertEqual(len(backups), 1)
            saved = sqlite3.connect(str(backups[0]))
            self.assertEqual(saved.execute("SELECT value FROM old_data").fetchone()[0], "must survive")
            self.assertEqual(saved.execute("PRAGMA user_version").fetchone()[0], 0)
            saved.close()
            self.assertEqual(instance.connection.execute("PRAGMA user_version").fetchone()[0], 1)
            instance.close()


if __name__ == "__main__":
    unittest.main()
