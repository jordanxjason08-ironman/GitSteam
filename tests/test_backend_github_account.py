import base64
import concurrent.futures
import hashlib
import http.client
import json
import secrets
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from backend.accounts import Accounts
from backend.config import Config
from backend.errors import DiscoveryError
from backend.github_account import API, CALLBACK, FLOW_TTL, SITE, GitHubAccess
from backend.httpd import make_server
from backend.net import Response
from backend.service import DiscoveryService


def response(status=204, **values):
    return Response(status, {}, json.dumps(values).encode(), "")


class GitHubTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "dist").mkdir()
        (root / "dist/projects.js").write_text('window.ATLAS_PROJECTS = [{"id":"cat","repo":"https://github.com/studio/cat"}];')
        self.catalog = DiscoveryService(Config(root))
        self.addCleanup(self.catalog.close)
        self.now = 1700000000
        self.http = Mock()
        self.secret, self.access, self.password = (secrets.token_urlsafe(22) for _ in range(3))
        self.gh = GitHubAccess("example", self.secret, clock=lambda: self.now, http=self.http)
        self.a = Accounts(self.catalog, clock=lambda: self.now, github=self.gh)

    def start(self, session="", context="", data=None):
        url, proof = self.a.begin_github(data or {}, session, context, "local")
        params = parse_qs(urlsplit(url["url"]).query)
        self.assertEqual(params["redirect_uri"], [SITE + CALLBACK])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn(self.secret, url["url"])
        self.assertNotIn("scope", params)
        self.challenge = params["code_challenge"][0]
        return {"state": params["state"][0], "code": secrets.token_urlsafe(12)}, session, proof

    def auth(self, uid=345, login="octocat", **kwargs):
        self.http.request.side_effect = [response(200, access_token=self.access, expires_in=600),
                                         response(200, id=uid, login=login)]
        return self.a.finish_github(*self.start(**kwargs))

    def action(self, who, action="github/star", **body):
        state, cookie = who
        return self.a.post(action, body or {"project": "cat"}, cookie, state["context"], "local")

    def test_pkce_identity_and_credential_lifetime(self):
        state, cookie = self.auth()
        self.assertTrue(state["github"]["connected"])
        self.assertTrue(state["github"]["only"])
        self.assertNotIn(self.access, json.dumps(state))
        self.assertNotIn(self.access.encode(), self.a.path.read_bytes())
        exchange, profile = self.http.request.call_args_list
        params = parse_qs(exchange.kwargs["data"].decode())
        check = base64.urlsafe_b64encode(hashlib.sha256(params["code_verifier"][0].encode()).digest())
        self.assertEqual(check.decode().strip("="), self.challenge)
        self.assertEqual(profile.args, (API + "/user",))
        self.assertFalse(profile.kwargs["allow_redirects"])
        self.assertFalse(exchange.kwargs["allow_redirects"])
        second = self.auth(login="renamed")
        self.assertEqual(second[0]["user"], state["user"])
        self.assertEqual(self.a.session(cookie)["github"]["login"], "renamed")
        different = self.auth(456, "octocat")
        self.assertNotEqual(different[0]["user"], state["user"])
        self.a.post("logout", {}, cookie, state["context"], "local")
        self.assertIsNone(self.a.session(cookie)["user"])
        self.assertTrue(self.a.session(second[1])["github"]["connected"])
        self.now += 601
        self.assertFalse(self.a.session(second[1])["github"]["connected"])
        self.assertEqual(self.action(second)[0]["sync"], "expired")

    def test_state_cookie_session_expiry_and_replay(self):
        data, cookie, proof = self.start()
        for wrong in [(data, cookie, "wrong"), (data, "switched", proof), (dict(data, state="abc"), cookie, proof)]:
            with self.assertRaisesRegex(DiscoveryError, "授权已失效"):
                self.a.finish_github(*wrong)
        self.http.request.assert_not_called()
        self.http.request.return_value = response(200, error="bad_verification_code")
        for _ in range(2):
            with self.assertRaisesRegex(DiscoveryError, "授权已失效"):
                self.a.finish_github(data, cookie, proof)
        self.assertEqual(self.http.request.call_count, 1)
        args = self.start()
        self.now += FLOW_TTL
        with self.assertRaisesRegex(DiscoveryError, "授权已失效"):
            self.a.finish_github(*args)
        self.assertEqual(len(self.gh.grants), 0)

    def test_optional_provider_disabled_preserves_legacy_account_and_stars(self):
        local = Accounts(self.catalog, clock=lambda: self.now)
        self.assertEqual(local.session(""), {"user": None, "favorites": []})
        with self.assertRaisesRegex(DiscoveryError, "暂未启用"):
            local.begin_github({}, "", "", "test")
        state, cookie = local.post("register", {"username":"test_fan","password":self.password}, "", "", "local")
        with self.assertRaisesRegex(DiscoveryError, "暂未启用"):
            local.post("github/star", {"project":"cat"}, cookie, state["context"], "local")
        local.post("favorite", {"project":"cat","saved":True}, cookie, state["context"], "local")
        self.assertEqual(local.session(cookie)["favorites"], ["cat"])
        self.assertEqual(self.a.session(cookie)["favorites"], ["cat"])
        self.http.request.assert_not_called()

    def test_local_link_requires_password_does_not_import_or_merge_and_can_unlink(self):
        local = self.a.post("register", {"username":"octocat", "password":self.password}, "", "", "local")
        self.action(local, "favorite", project="cat", saved=True)
        other = self.auth()
        self.assertEqual(other[0]["favorites"], [])
        opts = {"session":local[1], "context":local[0]["context"]}
        with self.assertRaisesRegex(DiscoveryError, "本站密码不正确"):
            self.start(**opts, data={"password":"wrong"})
        with self.assertRaisesRegex(DiscoveryError, "账号已切换"):
            self.start(local[1])
        opts["data"] = {"password":self.password}
        with self.assertRaisesRegex(DiscoveryError, "关联不匹配"):
            self.auth(**opts)
        linked = self.auth(789, "creator", **opts)
        self.assertEqual(linked[0]["favorites"], ["cat"])
        self.assertEqual(linked[0]["github"]["synced"], [])
        self.assertIsNone(self.a.session(local[1])["user"])
        self.assertEqual(self.auth(789, "creator")[0]["user"], "octocat")
        with self.assertRaisesRegex(DiscoveryError, "关联不匹配"):
            self.auth(session=linked[1], context=linked[0]["context"])
        self.assertTrue(all(c.kwargs["method"] != "PUT" for c in self.http.request.call_args_list))
        detached = self.action(linked, "github/unlink", password=self.password)
        self.assertNotIn("github", detached[0])
        self.assertEqual(detached[0]["favorites"], ["cat"])
        self.assertIsNone(self.a.session(linked[1])["user"])
        self.assertNotEqual(self.auth(789)[0]["user"], "octocat")

    def test_only_published_project_explicit_star_and_no_unstar(self):
        who = self.auth()
        self.http.request.reset_mock()
        self.http.request.side_effect = [response()]
        with self.assertRaisesRegex(DiscoveryError, "不在公开目录"):
            self.action(who, project="elsewhere")
        with self.assertRaisesRegex(DiscoveryError, "不支持"):
            self.action(who, project="cat", repo="anything/else")
        with self.assertRaisesRegex(DiscoveryError, "账号已切换"):
            self.action(({"context":""}, who[1]))
        self.action(who, "favorite", project="cat", saved=True)
        self.http.request.assert_not_called()
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda _: self.action(who)[0], range(3)))
        self.assertTrue(all(x["github"]["synced"] == ["cat"] for x in results))
        self.action(who, "favorite", project="cat", saved=False)
        self.assertEqual(self.a.session(who[1])["github"]["synced"], [])
        self.http.request.assert_called_once()
        call = self.http.request.call_args
        self.assertEqual(call.args, (API + "/user/starred/studio/cat",))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + self.access)
        self.assertEqual(call.kwargs["method"], "PUT")
        self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual(call.kwargs["headers"]["Content-Length"], "0")

    def test_remote_failure_preserves_local_data_and_checks_uncertain_write(self):
        who = self.auth()
        self.http.request.side_effect = [response(403), response(500), response(404), response(401)]
        for status in ("blocked", "unknown", "expired"):
            result = self.action(who)[0]
            self.assertEqual(result["sync"], status)
            self.assertEqual(result["favorites"], ["cat"])
            self.assertEqual(result["github"]["synced"], [])
        self.assertFalse(result["github"]["connected"])
        who = self.auth()
        self.http.request.side_effect = [DiscoveryError("timeout", "timeout", "later"), response()]
        self.assertEqual(self.action(who)[0]["sync"], "synced")
        self.assertEqual([c.kwargs["method"] for c in self.http.request.call_args_list[-2:]], ["PUT", "GET"])

    def test_callback_inert_until_same_origin_cookie_post(self):
        server = make_server(self.catalog, port=0)
        server.accounts = self.a
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def call(path, data=None, cookie="", site="same-origin"):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            headers = {"Content-Type":"application/json","X-Atlas-Client":"web","Sec-Fetch-Site":site,
                       "Cookie":cookie,"X-Real-IP":"192.0.2.14","X-Forwarded-Proto":"https"}
            if data is not None:
                headers["Origin"] = "http://127.0.0.1:%s" % server.server_port
            try:
                conn.request("POST" if data is not None else "GET", "/api/account/github/" + path,
                             body=json.dumps(data) if data is not None else None, headers=headers)
                r = conn.getresponse()
                return r.status, r.read(), r.getheader("Set-Cookie")
            finally:
                conn.close()
        status, body, cookie = call("start", {})
        self.assertEqual(status, 200)
        self.assertIn("__Host-atlas-gh=", cookie)
        self.assertIn("HttpOnly; SameSite=Strict; Secure", cookie)
        data = {"state":parse_qs(urlsplit(json.loads(body)["url"]).query)["state"][0], "code":"testCode"}
        status, html, _ = call("callback?code=testCode", site="cross-site")
        self.assertEqual(status, 200)
        self.assertNotIn(b"testCode", html)
        self.assertIn(b"/account.js", html)
        self.assertEqual(call("finish", data, cookie, "cross-site")[0], 403)
        self.assertEqual(call("finish", data)[0], 401)
        self.http.request.assert_not_called()
        self.http.request.side_effect = [response(200, access_token=self.access), response(200, id=99, login="demo")]
        status, body, auth = call("finish", data, cookie.split(";")[0])
        self.assertEqual(status, 200)
        self.assertIn("__Host-atlas=", auth)
        self.assertTrue(json.loads(body)["github"]["connected"])
        self.assertNotIn(self.access.encode(), body)
