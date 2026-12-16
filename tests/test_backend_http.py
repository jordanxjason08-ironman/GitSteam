import http.client
import json
import secrets
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from test_backend_content import backend_module
from test_backend_service import FakeGitHub


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.http = backend_module(self, "httpd")
        from backend.config import Config
        from backend.service import DiscoveryService
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        (self.root / "dist").mkdir()
        (self.root / "dist" / "projects.js").write_text("window.ATLAS_PROJECTS = [];", encoding="utf-8")
        (self.root / "dist" / "index.html").write_text("<h1>Atlas</h1>", encoding="utf-8")
        self.service = DiscoveryService(Config(self.root), github=FakeGitHub())
        self.server = self.http.make_server(self.service, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.host = "127.0.0.1:%s" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.service.close()
        self.folder.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        given = {"Content-Type": "application/json", "Origin": "http://" + self.host}
        given.update(headers or {})
        if body is not None and not isinstance(body, str):
            body = json.dumps(body)
        connection.request(method, path, body=body, headers=given)
        response = connection.getresponse()
        self.last_response_headers = dict(response.getheaders())
        raw = response.read()
        connection.close()
        try:
            data = json.loads(raw)
        except ValueError:
            data = raw.decode()
        return response.status, data

    def test_download_metadata_only_looks_up_a_published_id(self):
        calls = []
        self.service.releases.lookup = lambda repo: calls.append(repo) or {"repo": repo, "packages": [], "tag": None}
        for status in ("published", "candidate", "dismissed"):
            self.service.store.upsert_result({"id": status, "discoveredAt": "2026-12-15"},
                                             {"fullName": "Owner/" + status}, {"decision": status})
        for query in ("", "https%3A%2F%2Fother.invalid", "a&downloads=published"):
            code, body = self.request("GET", "/api/catalog?downloads=" + query)
            self.assertEqual(code, 400)
            self.assertEqual(body["error"]["field"], "downloads")
            self.assertIn("项目编号", body["error"]["message"])
            self.assertIn("项目详情", body["error"]["action"])
        for project in ("candidate", "dismissed", "unknown"):
            code, body = self.request("GET", "/api/catalog?downloads=" + project)
            self.assertEqual((code, body["error"]["code"]), (404, "project_not_found"))
        self.assertEqual(calls, [])
        code, body = self.request("GET", "/api/catalog?downloads=published")
        self.assertEqual((code, body["repo"]), (200, "owner/published"))
        self.assertEqual(calls, ["owner/published"])

    def test_catalog_static_and_status_contracts(self):
        status, data = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(set(data), {"projects", "repositories", "checkedAt", "catalogVersion"})
        self.assertEqual(self.request("GET", "/")[1], "<h1>Atlas</h1>")
        self.assertEqual(self.last_response_headers.get("Cache-Control"), "no-store")
        status, data = self.request("GET", "/api/discovery/status")
        self.assertEqual(status, 200)
        self.assertEqual(data, {"catalogVersion": self.service.status()["catalogVersion"]})
        status, data = self.request("GET", "/api/discovery/management")
        self.assertEqual(status, 200)
        self.assertEqual(set(data), {"settings", "nextRunAt", "lastRunAt", "activeJob", "lastJob", "catalogVersion", "githubTokenConfigured", "modelConfigured", "scoringMode", "translations"})
        self.assertEqual(data["translations"], {"enabled": False})
        self.assertIsNone(data["lastJob"])
        self.assertGreaterEqual(data["catalogVersion"], 1)

    def test_management_channel_is_required_before_any_production_discovery_action(self):
        with self.assertRaisesRegex(ValueError, "管理通道"):
            self.http.make_server(self.service, port=0, owner_key=b"")
        self.server.owner_key = secrets.token_hex(32).encode()
        owner = {"X-Atlas-Management": self.server.owner_key.decode()}
        headers = {**owner, "X-Atlas-Client": "web"}
        self.assertEqual(self.request("GET", "/")[0], 404)
        for method, route in [("GET", "management"), ("GET", "jobs/sample"), ("GET", "candidates"),
                              ("POST", "settings"), ("POST", "run"), ("POST", "candidates/sample/publish")]:
            code, body = self.request(method, "/api/discovery/" + route, {} if method == "POST" else None)
            self.assertEqual(code, 403)
            self.assertEqual(body["error"]["code"], "management_required")
            self.assertIn("管理入口", body["error"]["action"])
        for missing in [owner, {**headers, "Sec-Fetch-Site": "same-site"}]:
            code, body = self.request("POST", "/api/discovery/settings", {"threshold": 85}, missing)
            self.assertEqual(code, 403)
            self.assertEqual(body["error"]["code"], "management_origin")
        self.assertEqual(self.service.status()["settings"]["threshold"], 70)
        self.assertIsNone(self.service.status()["activeJob"])
        self.assertEqual(self.request("POST", "/api/discovery/settings", {"threshold": 85}, headers)[0], 200)
        status = self.request("GET", "/api/discovery/management", headers=owner)[1]
        self.assertEqual(status["settings"]["threshold"], 85)
        self.assertEqual(self.request("GET", "/api/discovery/status")[1], {"catalogVersion":status["catalogVersion"]})
        self.assertEqual(self.request("GET", "/api/account/session")[0], 403)

    def test_private_traffic_and_anonymous_ingestion_have_separate_access(self):
        self.server.owner_key = secrets.token_hex(32).encode()
        owner = {"X-Atlas-Management": self.server.owner_key.decode()}
        client = {"X-Atlas-Client": "web"}
        path = "/api/discovery/traffic"
        payload = dict(visitorId=secrets.token_hex(16), eventId=secrets.token_hex(16), kind="project", source="ai")
        for headers in ({}, {**client, "Origin": "https://other.invalid"},
                        {**client, "Sec-Fetch-Site": "same-site"}, {**client, "Origin": ""}):
            self.assertEqual(self.request("POST", "/api/traffic", payload, headers)[0], 403)
        self.assertEqual(self.request("GET", "/api/traffic")[0], 404)
        for method in ("GET", "HEAD"):
            self.assertEqual(self.request(method, path, headers=client)[0], 403)
        self.assertEqual(self.request("POST", "/api/traffic", {**payload, "path": "/secret"}, client)[0], 400)
        self.assertEqual(self.request("POST", "/api/traffic", " " * 514, client)[0], 413)
        self.assertEqual(self.request("GET", path, headers=owner)[1]["totals"]["engaged"], 0)
        for _ in range(2):
            self.assertEqual(self.request("POST", "/api/traffic", payload, client), (200, {"ok": True}))
        for query in ("?days=0", "?days=7&days=1", "?days=", "?other=1"):
            code, error = self.request("GET", path + query, headers=owner)
            self.assertEqual(code, 400)
            self.assertEqual(error["error"]["field"], "days")
            self.assertIn("天数", error["error"]["message"])
            self.assertIn("30 天", error["error"]["action"])
        code, summary = self.request("GET", path + "?days=30", headers=owner)
        self.assertEqual((code, summary["days"], summary["totals"]["projects"]), (200, 30, 1))
        self.assertEqual(summary["accounts"], {"members": 0, "stars": 0})
        self.assertNotIn(payload["visitorId"], json.dumps(summary))
        self.assertIn("noindex", self.last_response_headers["X-Robots-Tag"])
        self.server.traffic = None
        self.assertEqual(self.request("GET", path, headers=owner)[0], 503)
        self.assertEqual(self.request("POST", "/api/traffic", payload, client)[0], 503)
        self.assertEqual(self.request("GET", "/api/catalog")[0], 200)

    def test_traffic_uses_only_production_proxy_for_region_and_keeps_addresses_private(self):
        lookup = self.server.regions.lookup = Mock(return_value="中国 · 浙江省 · 杭州市")
        address = "192.0.2.5"
        headers = {"X-Atlas-Client": "web", "X-Real-IP": address, "X-Forwarded-Proto": "https",
                   "X-Forwarded-For": "192.0.2.6", "User-Agent": "PrivateAgent/1.0"}
        visitor = secrets.token_hex(16)

        def post(client):
            data = dict(visitorId=visitor, eventId=secrets.token_hex(16), kind="view", source="direct",
                        device="phone", browser="wechat")
            self.assertEqual(self.request("POST", "/api/traffic", data, client), (200, {"ok": True}))

        post(headers)  # Untrusted headers on a preview server.
        self.server.owner_key = secrets.token_hex(32).encode()
        post({**headers, "X-Forwarded-Proto": "http"})
        post({k: v for k, v in headers.items() if k != "X-Real-IP"})
        lookup.assert_not_called()
        post(headers)
        lookup.assert_called_once_with(address)
        path = "/api/discovery/traffic"
        self.assertEqual(self.request("GET", path, headers=headers)[0], 403)
        owner = {"X-Atlas-Management": self.server.owner_key.decode()}
        code, summary = self.request("GET", path, headers=owner)
        self.assertEqual(code, 200)
        self.assertEqual(summary["audience"], {
            "region": [dict(label="", visitors=1, engaged=0, views=3),
                       dict(label="中国 · 浙江省 · 杭州市", visitors=1, engaged=0, views=1)],
            "device": [dict(label="phone", visitors=1, engaged=0, views=4)],
            "browser": [dict(label="wechat", visitors=1, engaged=0, views=4)],
        })
        for private in (address, headers["X-Forwarded-For"], headers["User-Agent"], visitor):
            self.assertNotIn(private, json.dumps(summary))
            self.assertNotIn(private.encode(), self.server.traffic.path.read_bytes())

    def test_production_public_documents_work_for_inbound_links_only(self):
        self.server.template = (Path(__file__).resolve().parents[1] / "dist/index.html").read_text()
        self.server.owner_key = secrets.token_hex(32).encode()
        visitor = {"Sec-Fetch-Site": "cross-site", "Origin": "http://" + self.host}
        for path in ("/", "/zh/", "/en/charts", "/sitemap.xml", "/robots.txt", "/llms.txt"):
            self.assertEqual(self.request("GET", path, headers=visitor)[0], 200)
            self.assertNotIn("X-Robots-Tag", self.last_response_headers)
            self.assertEqual(self.request("HEAD", path, headers=visitor), (200, ""))
        self.assertEqual(self.request("GET", "/en/projects/unknown")[0], 404)
        self.assertEqual(self.request("GET", "/manage")[0], 404)
        self.assertEqual(self.request("GET", "/api/discovery/traffic", headers=visitor)[0], 403)
        self.assertEqual(self.request("GET", "/api/account/session", headers=visitor)[0], 403)

    def test_external_origin_and_nonlocal_host_cannot_trigger_job(self):
        for headers in [{"Origin": "https://evil.example"}, {"Origin": "null"}, {"Host": "evil.example", "Origin": "http://evil.example"}, {"Host": "127.0.0.1:9999"}]:
            with self.subTest(headers=headers):
                status, data = self.request("POST", "/api/discovery/run", {}, headers)
                self.assertEqual(status, 403)
                self.assertIn("requestId", data["error"])
        self.assertIsNone(self.service.status()["activeJob"])

    def test_http_errors_identify_field_reason_action_and_preserve_settings(self):
        status, data = self.request("POST", "/api/discovery/settings", {"maxRepos": 0})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["field"], "maxRepos")
        self.assertIn("1 至 12", data["error"]["message"])
        self.assertIn("缩小批量", data["error"]["action"])
        self.assertEqual(self.service.status()["settings"]["maxRepos"], 8)
        status, data = self.request("POST", "/api/discovery/run", {"repositories": ["https://github.com/o/r/tree/main"]})
        self.assertEqual(status, 400)
        self.assertEqual(data["error"]["field"], "repositories")
        self.assertIn("owner/repo", data["error"]["action"])

    def test_post_requires_json_and_rejects_malformed_or_ambiguous_json(self):
        for body, headers in [("{}", {"Content-Type": "text/plain"}), ("{bad", {}), ('{"threshold":10,"threshold":90}', {}), ('{"threshold":NaN}', {})]:
            with self.subTest(body=body):
                status, data = self.request("POST", "/api/discovery/settings", body, headers)
                self.assertIn(status, (400, 415))
                self.assertIn("action", data["error"])

    def test_run_reuses_activity_and_candidate_publish_routes_are_idempotent(self):
        status, data = self.request("POST", "/api/discovery/settings", {"threshold": 100})
        self.assertEqual(status, 200)
        self.assertEqual(data["settings"]["threshold"], 100)
        status, first = self.request("POST", "/api/discovery/run", {"repositories": ["studio/puppet"]}, {"Idempotency-Key": "ui-click"})
        self.assertEqual(status, 202)
        status, again = self.request("POST", "/api/discovery/run", {}, {"Idempotency-Key": "another-click"})
        self.assertEqual(status, 200)
        self.assertEqual(first["job"]["id"], again["job"]["id"])
        self.service.execute(first["job"]["id"])
        self.assertEqual(self.request("GET", "/api/discovery/jobs/" + first["job"]["id"])[1]["job"]["state"], "completed")
        candidate = self.request("GET", "/api/discovery/candidates")[1]["items"][0]
        path = "/api/discovery/candidates/" + candidate["id"]
        self.assertEqual(self.request("POST", path + "/dismiss", {})[1]["status"], "dismissed")
        self.assertEqual(self.request("POST", path + "/publish", {})[1]["project"]["id"], candidate["id"])
        self.assertEqual(self.request("POST", path + "/publish", {})[0], 200)
        self.assertEqual(len(self.request("GET", "/api/catalog")[1]["projects"]), 1)

    def test_service_refuses_non_loopback_bind(self):
        with self.assertRaises(ValueError):
            self.http.make_server(self.service, "0.0.0.0", 0)


if __name__ == "__main__":
    unittest.main()
