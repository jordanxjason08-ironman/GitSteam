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

    def owner_headers(self):
        # The owner-login integration suite exercises real session and binding checks.
        token = secrets.token_urlsafe(32)
        self.server.accounts.is_owner = lambda candidate: candidate == token
        return {"X-Atlas-Management-Session": self.server.owner_key.decode(),
                "X-Forwarded-Proto": "https", "Cookie": "__Host-atlas=" + token}

    def test_public_previews_only_serve_known_local_webp_pairs(self):
        cache = self.service.previews
        name = "a" * 64
        cache.allowed = frozenset([name])
        cache.folder.mkdir(exist_ok=True)
        (cache.folder / (name + ".webp")).write_bytes(b"RIFF0000WEBPtest")
        cache.client = Mock()
        path = "/previews/" + name + ".webp"
        self.assertEqual(self.request("GET", path), (200, "RIFF0000WEBPtest"))
        self.assertEqual(self.last_response_headers["Content-Type"], "image/webp")
        self.assertIn("immutable", self.last_response_headers["Cache-Control"])
        self.assertEqual(self.request("HEAD", path), (200, ""))
        for suffix in ("index.json", "../index.html", "b"*64 + ".webp", name + "-sm.webp"):
            self.assertEqual(self.request("GET", "/previews/" + suffix)[0], 404)
            self.assertEqual(self.last_response_headers["Cache-Control"], "no-store")
        cache.client.request.assert_not_called()

    def test_download_metadata_only_looks_up_a_published_id(self):
        calls = []
        self.service.releases.lookup = lambda repo: calls.append(repo) or {"repo": repo, "packages": [], "tag": None}
        for status in ("published", "candidate", "dismissed"):
            self.service.store.upsert_result({"id": status, "discoveredAt": "2026-12-15"},
                                             {"fullName": "Owner/" + status}, {"decision": status})
        self.service.publish("published")
        self.service.dismiss("dismissed")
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
        self.service.releases.lookup = Mock(return_value={"releases": [], "nextPage": None})
        for page in ("", "0", "01", "-1", "1&releasePage=2", "100000", "invalid"):
            code, body = self.request("GET", "/api/catalog?downloads=published&releasePage="+page)
            self.assertEqual((code, body["error"]["field"]), (400, "releasePage"))
            self.assertIn("页码", body["error"]["message"])
            self.assertIn("第一页", body["error"]["action"])
        for project in ("candidate", "dismissed", "unknown"):
            code, body = self.request("GET", "/api/catalog?downloads="+project+"&releasePage=1")
            self.assertEqual((code, body["error"]["code"]), (404, "project_not_found"))
        self.service.releases.lookup.assert_not_called()
        self.assertEqual(self.request("GET", "/api/catalog?downloads=published&releasePage=2")[0], 200)
        self.service.releases.lookup.assert_called_once_with("owner/published",2)

    def test_catalog_static_and_status_contracts(self):
        status, data = self.request("GET", "/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(set(data), {"projects", "repositories", "checkedAt", "catalogVersion", "featuredIds"})
        self.assertEqual(data["featuredIds"], [])
        self.assertEqual(self.request("GET", "/")[1], "<h1>Atlas</h1>")
        self.assertEqual(self.last_response_headers.get("Cache-Control"), "no-store")
        status, data = self.request("GET", "/api/discovery/status")
        self.assertEqual(status, 200)
        self.assertEqual(data, {"catalogVersion": self.service.status()["catalogVersion"]})
        status, data = self.request("GET", "/api/discovery/management")
        self.assertEqual(status, 200)
        self.assertEqual(set(data), {"settings", "nextRunAt", "lastRunAt", "activeJob", "lastJob", "catalogVersion", "githubTokenConfigured", "modelConfigured", "scoringMode", "translations", "featured", "recentPublications", "reviewDue"})
        self.assertEqual(data["translations"], {"enabled": False})
        self.assertIsNone(data["lastJob"])
        self.assertGreaterEqual(data["catalogVersion"], 1)

    def test_feedback_write_is_public_but_inbox_needs_management(self):
        write, read = "/api/account/feedback", "/api/discovery/feedback"
        headers = {"X-Atlas-Client": "web", "X-Forwarded-Proto": "https", "X-Real-IP": "192.0.2.8"}
        self.server.owner_key = secrets.token_hex(32).encode()
        admin = self.owner_headers()
        data = {"requestKey": secrets.token_hex(16), "message": "<b>Suggest</b>"}
        self.assertEqual(self.request("POST", write, data, dict(headers, Origin="https://other.invalid"))[0], 403)
        for text, reason, hint in [("   ", "不能为空", "写下建议"), ("a"*501, "超过了", "精简"),
                                   ("a\x00", "无法显示", "删除")]:
            status, body = self.request("POST", write, dict(data, message=text), headers)
            self.assertEqual(status, 400)
            self.assertEqual(body["error"]["field"], "message")
            self.assertIn(reason, body["error"]["message"])
            self.assertIn(hint, body["error"]["action"])
        self.assertEqual(self.request("POST", write, data, headers), (200, {"received": True}))
        cookie = self.last_response_headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        visitor = dict(headers, Cookie=cookie.split(";")[0])
        self.assertEqual(self.request("GET", write, headers=headers)[0], 405)
        self.assertEqual(self.request("GET", read, headers=headers)[0], 403)
        self.assertEqual(self.request("GET", read+"?before=-1", headers=admin)[0], 400)
        code, page = self.request("GET", read, headers=admin)
        self.assertEqual(code, 200)
        self.assertIn("no-store", self.last_response_headers["Cache-Control"])
        self.assertEqual(page["items"][0]["message"], data["message"])
        self.assertEqual(set(page["items"][0]), {"id", "message", "author", "created", "demo", "email", "replies"})
        reply = dict(id=page["items"][0]["id"], message="收到", requestKey=secrets.token_hex(16))
        route = read + "/reply"
        self.assertEqual(self.request("POST", route, reply, visitor)[0], 403)
        self.assertEqual(self.request("POST", route, reply, admin)[0], 403)
        owner = dict(headers, **admin)
        bad = self.request("POST", route, dict(reply, message=" "), owner)[1]["error"]
        self.assertEqual(bad["field"], "message")
        self.assertIn("不能为空", bad["message"])
        self.assertIn("填写", bad["action"])
        self.assertEqual(self.request("POST", route, dict(reply, id=9999), owner)[0], 404)
        self.assertEqual(self.request("POST", route, reply, owner)[0], 200)
        mine = write + "/mine"
        self.assertEqual(self.request("POST", mine, {}, headers)[1]["items"], [])
        self.assertEqual(self.request("POST", mine, {"id": reply["id"]}, visitor)[0], 400)
        item = self.request("POST", mine, {}, visitor)[1]["items"][0]
        self.assertEqual(item["replies"][0]["message"], "收到")
        self.assertNotIn("email", item)
        self.assertNotIn("author", item)

    def test_management_channel_is_required_before_any_production_discovery_action(self):
        with self.assertRaisesRegex(ValueError, "管理通道"):
            self.http.make_server(self.service, port=0, owner_key=b"")
        self.server.owner_key = secrets.token_hex(32).encode()
        owner = self.owner_headers()
        headers = {**owner, "X-Atlas-Client": "web"}
        self.assertEqual(self.request("GET", "/")[0], 404)
        for method, route in [("GET", "management"), ("GET", "jobs/sample"), ("GET", "candidates"),
                              ("POST", "settings"), ("POST", "run"), ("POST", "featured"), ("POST", "candidates/sample/publish")]:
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

    def test_featured_pins_reject_nonpublic_ids_and_stale_edits(self):
        self.server.owner_key = secrets.token_hex(32).encode()
        owner = {**self.owner_headers(), "X-Atlas-Client": "web"}
        path = "/api/discovery/featured"
        self.service.update_settings({"autoPublish": False})
        job, _ = self.service.submit({"repositories": ["studio/puppet"]})
        self.service.execute(job["id"])
        key = self.service.candidates()["items"][0]["id"]
        valid = {"pins": [key, None, None, None, None], "revision": 0}
        for pins, reason, action in [([None], "5 个位置", "重新加载"),
                                     (valid["pins"], "第 1 位", "已收录"),
                                     ([None] * 4 + [{}], "第 5 位", "已收录")]:
            code, error = self.request("POST", path, dict(valid, pins=pins), owner)
            self.assertEqual(code, 400)
            self.assertIn(reason, error["error"]["message"])
            self.assertIn(action, error["error"]["action"])
        self.service.publish(key)
        code, error = self.request("POST", path, dict(valid, pins=[key, key, None, None, None]), owner)
        self.assertEqual(code, 400)
        self.assertEqual(error["error"]["field"], "pins.1")
        self.assertIn("同一项目", error["error"]["message"])
        self.assertEqual(self.request("POST", path, valid, dict(owner, Origin="https://other.invalid"))[0], 403)
        code, saved = self.request("POST", path, valid, owner)
        self.assertEqual(code, 200)
        self.assertEqual(saved["featured"]["revision"], 1)
        self.assertEqual(saved, self.request("POST", path, valid, owner)[1])
        code, error = self.request("POST", path, dict(valid, pins=[None] * 5), owner)
        self.assertEqual(code, 409)
        self.assertEqual(error["error"]["code"], "featured_conflict")
        self.assertIn("重新选择", error["error"]["action"])
        catalog = self.request("GET", "/api/catalog")[1]
        self.assertEqual(catalog["featuredIds"], [key])
        self.assertEqual(catalog["catalogVersion"], saved["catalogVersion"])
        self.assertNotIn("pins", catalog)

    def test_private_traffic_and_anonymous_ingestion_have_separate_access(self):
        from backend.accounts import Accounts
        from backend.github_account import GitHubAccess

        self.server.owner_key = secrets.token_hex(32).encode()
        owner = self.owner_headers()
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
        self.assertEqual(sum(h.get("projects", 0) for h in summary["hourly"]), 1)
        self.assertEqual(sum(h.get("engaged", 0) for h in summary["hourly"]), 1)
        self.assertEqual(summary["totals"]["newStars"], 0)
        self.assertEqual(summary["starReminder"], dict(total=0, pending=0, skipped=0, unconfirmed=0,
                                                       shown=0, clicked=0, starred=0, checkedAt=None, delayed=False))
        self.assertTrue(summary["returnStartedAt"].endswith("+08:00"))
        for row in (summary["totals"], summary["hourly"][-1], summary["daily"][-1]):
            self.assertEqual((row["returning"], row["trackedVisitors"]), (0, 1))
        self.assertIsNone(summary["daily"][0]["newStars"])
        self.assertIsNone(summary["daily"][0]["closing"])
        self.assertTrue(all(summary[k].endswith("+08:00") for k in ("accountStartedAt", "asOf", "hourlyStartedAt")))
        self.assertEqual(summary["accounts"], {"members": 0, "stars": 0, "starredMembers": 0, "githubLinked": 0,
                                               "registrations": 0, "undated": 0})
        self.server.accounts = Accounts(self.service, github=GitHubAccess("example", secrets.token_hex(16), http=Mock()))
        owner = self.owner_headers()
        private = {"username": "private_member", "contact": "private@example.org", "password": secrets.token_urlsafe(20)}
        _, cookie = self.server.accounts.post("register", private, "", "", "local")
        with self.server.accounts._db(write=True) as db:
            db.execute("INSERT INTO github_links SELECT id, 123, 'private_link' FROM members")
            db.execute("INSERT INTO favorites SELECT id, 'cat' FROM members")
        member = {**client, "Cookie": "__Host-atlas=" + cookie}
        code, denied = self.request("GET", path, headers=member)
        self.assertEqual((code, denied["error"]["code"]), (403, "management_required"))
        self.assertNotIn("accounts", denied)
        self.assertNotIn("starReminder", denied)
        self.assertNotIn("starReminder", self.request("GET", "/api/discovery/status", headers=member)[1])
        self.assertNotIn("accounts", self.request("GET", "/api/discovery/status", headers=member)[1])
        for days in (1, 7, 30):
            code, current = self.request("GET", path + "?days=" + str(days), headers=owner)
            self.assertEqual(code, 200)
            self.assertEqual(current["accounts"], {"members": 1, "stars": 1, "starredMembers": 1, "githubLinked": 1,
                                                   "registrations": 1, "undated": 0})
            self.assertEqual([r["registrations"] for r in current["daily"]], [0] * (days - 1) + [1])
            self.assertEqual(current["totals"]["newStars"], 1)
            self.assertEqual(current["daily"][-1]["newStars"], 1)
            closing = {"members": 1, "stars": 1, "starredMembers": 1, "githubLinked": 1}
            self.assertEqual(current["daily"][-1]["closing"], closing)
            for k in ("registrations", "newStars"):
                self.assertEqual(sum(r.get(k, 0) for r in current["hourly"]), 1)
            for k in closing:
                self.assertEqual(current["hourly"][-1][k], closing[k])
            self.assertNotIn("visitor", current["hourly"][-1])
            self.assertTrue(all("registrations" not in row for row in current["sources"]))
            for row in current["daily"] + current["sources"]:
                self.assertTrue({"starredMembers", "githubLinked"}.isdisjoint(row))
            self.assertNotIn("private_link", json.dumps(current))
            self.assertNotIn(private["username"], json.dumps(current))
            self.assertNotIn(private["contact"], json.dumps(current))
        self.assertNotIn(payload["visitorId"], json.dumps(summary))
        self.assertIn("noindex", self.last_response_headers["X-Robots-Tag"])
        self.server.traffic = None
        self.assertEqual(self.request("GET", path, headers=owner)[0], 503)
        self.assertEqual(self.request("POST", "/api/traffic", payload, client)[0], 503)
        self.assertEqual(self.request("GET", "/api/catalog")[0], 200)

    def test_hourly_report_uses_actual_boundaries_not_the_time_of_a_later_login(self):
        traffic, accounts = Mock(), Mock()
        traffic.summary.return_value = dict(
            startedAt="2026-12-14T10:00:00+08:00", hourlyStartedAt="2026-12-16T23:12:00+08:00",
            asOf="2026-12-17T01:12:22+08:00", to="2026-12-17", totals={"engaged": 11},
            daily=[{"date": d} for d in ("2026-12-15", "2026-12-16", "2026-12-17")],
            hourly=[{"date": "2026-12-16", "hour": 23, "visitors": 3, "engaged": 1}],
            **{"from": "2026-12-15"})
        def snapshot(stars, additions):
            return dict(members=10, stars=stars, starredMembers=4, githubLinked=3,
                        newStars=additions, registrations=0)
        accounts.counts.return_value = ({}, {"2026-12-15": 5}, {
            "startedAt": "2026-12-17T00:05:00+08:00",
            "hours": {"2026-12-17T00": snapshot(4, 2), "2026-12-17T01": snapshot(3, 1)}})
        data = self.http._traffic_report(traffic, accounts, 7)
        self.assertEqual([r["hour"] for r in data["hourly"]], [23, 0, 1])
        self.assertNotIn("registrations", data["hourly"][0])
        self.assertEqual([r["engaged"] for r in data["hourly"]], [1, 0, 0])
        self.assertEqual([r["registrations"] for r in data["daily"]], [5, 0, 0])
        self.assertEqual([r["newStars"] for r in data["daily"]], [None, None, 3])
        self.assertEqual(data["daily"][-1]["closing"]["stars"], 3)
        self.assertEqual(data["totals"], {"newStars": 3, "engaged": 11})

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
        owner = self.owner_headers()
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
        self.assertEqual(self.request("GET", "/manage")[0], 403)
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
        self.assertIn("1 至 16", data["error"]["message"])
        self.assertIn("原设置已保留", data["error"]["action"])
        self.assertEqual(self.service.status()["settings"]["maxRepos"], 16)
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
