import concurrent.futures
import http.client
import json
import secrets
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.accounts import Accounts, DAY, LIFETIME, ROUNDS
from backend.config import Config
from backend.errors import DiscoveryError
from backend.httpd import make_server
from backend.service import DiscoveryService


class AccountTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "dist").mkdir()
        (root / "dist/projects.js").write_text('window.ATLAS_PROJECTS = [{"id":"cat","repo":"https://github.com/studio/cat"}];')
        self.catalog = DiscoveryService(Config(root))
        self.addCleanup(self.catalog.close)
        self.now = 1_700_000_000
        self.accounts = Accounts(self.catalog, clock=lambda: self.now)
        self.password = secrets.token_urlsafe(24)

    def credentials(self, name):
        return {"username": name, "password": self.password}

    def register(self, name):
        return self.accounts.post("register", self.credentials(name), "", "", "local")

    def test_password_storage_and_account_isolation(self):
        a, first = self.register("Test_user")
        b, second = self.register("另外一位")
        with sqlite3.connect(self.accounts.path) as db:
            salts = db.execute("SELECT DISTINCT salt FROM members").fetchall()
            self.assertEqual(len(salts), 2)
            self.assertEqual(db.execute("SELECT min(rounds) FROM members").fetchone()[0], ROUNDS)
            self.assertGreaterEqual(ROUNDS, 600000)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertEqual(self.accounts.path.stat().st_mode & 0o077, 0)
        raw = self.accounts.path.read_bytes()
        self.assertFalse(any(value.encode() in raw for value in [first, second, self.password]))
        self.assertFalse(self.password in json.dumps(a))
        favorite = {"project": "cat", "saved": True}
        for _ in range(2):
            result, cookie = self.accounts.post("favorite", favorite, first, a["context"], "local")
            self.assertIsNone(cookie)
            self.assertEqual(result["favorites"], ["cat"])
        self.assertEqual(self.accounts.session(second)["favorites"], [])
        for payload, stamp, reason in [(favorite, b["context"], "session_expired"),
                                        (dict(favorite, user="Test_user"), b["context"], "unexpected_fields"),
                                        (dict(favorite, saved=1), b["context"], "invalid_favorite"),
                                        (dict(favorite, project="private"), b["context"], "unknown_project")]:
            with self.assertRaises(DiscoveryError) as error:
                self.accounts.post("favorite", payload, first if payload is favorite else second, stamp, "local")
            self.assertEqual(error.exception.code, reason)
        fresh = Accounts(self.catalog, clock=lambda: self.now)
        result, other = fresh.post("login", self.credentials("TEST_user"), "", "", "local")
        self.assertEqual(result["favorites"], ["cat"])
        self.assertEqual(result["user"], "Test_user")
        fresh.post("favorite", dict(favorite, saved=False), other, result["context"], "local")
        self.assertEqual(fresh.session(first)["favorites"], [])
        self.assertEqual(fresh.session(second)["user"], "另外一位")

    def test_rotate_revoke_and_idle_timeout(self):
        a, first = self.register("member")
        _, second = self.accounts.post("login", self.credentials("member"), "", "", "local")
        params = {"password": self.password, "newPassword": secrets.token_urlsafe(28)}
        with self.assertRaises(DiscoveryError) as error:
            self.accounts.post("password", dict(params, password="incorrect"), first, a["context"], "local")
        self.assertEqual(error.exception.code, "invalid_credentials")
        changed, third = self.accounts.post("password", params, first, a["context"], "local")
        self.assertTrue(first != third)
        for token in (first, second):
            self.assertIsNone(self.accounts.session(token)["user"])
        self.assertEqual(changed["user"], "member")
        with self.assertRaises(DiscoveryError):
            self.accounts.post("login", self.credentials("member"), "", "", "local")
        self.now += DAY
        self.assertIsNone(self.accounts.session(third)["user"])
        self.password = params["newPassword"]
        _, current = self.accounts.post("login", self.credentials("member"), "", "", "local")
        for _ in range(LIFETIME // (DAY // 2) - 1):
            self.now += DAY // 2
            self.assertEqual(self.accounts.session(current)["user"], "member")
        self.now += DAY // 2
        self.assertIsNone(self.accounts.session(current)["user"])

    def test_brand_is_reserved_for_registration(self):
        for username in ("GitSteam", "gitsteam", "GITSTEAM", "GitanIdea"):
            with self.assertRaises(DiscoveryError) as caught:
                self.register(username)
            self.assertEqual(caught.exception.field, "username")
            self.assertEqual(caught.exception.code, "unavailable_name")
            self.assertIn("换一个用户名", caught.exception.action)

    def test_validation_and_concurrent_duplicates(self):
        for payload, field, reason in [(self.credentials("a!"), "username", "3 至 24"),
                                       (dict(self.credentials("member"), password="short"), "password", "8 至 128"),
                                       (dict(self.credentials("member"), password="a"*8), "password", "同一个字符"),
                                       (self.credentials("admin"), "username", "无法用于注册")]:
            with self.assertRaises(DiscoveryError) as error:
                self.accounts.post("register", payload, "", "", "local")
            self.assertEqual(error.exception.field, field)
            self.assertIn(reason, error.exception.message + error.exception.action)
            self.assertTrue(error.exception.action)

        def attempt(name):
            try:
                self.register(name)
                return 200
            except DiscoveryError as exc:
                return exc.status
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(attempt, ["Example", "example"])), [200, 409])
        with sqlite3.connect(self.accounts.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM members").fetchone()[0], 1)

    def test_shorter_passwords_do_not_rewrite_or_invalidate_existing_accounts(self):
        from backend.accounts import _password
        old = self.password
        who, token = self.register("StudioName")
        self.assertEqual(self.accounts.session(token)["user"], "StudioName")
        for value in ("87625194", "一二三四五六七八", "alpha123", "StudioName.9091", "a1"*64):
            _password(value, "StudioName", "password")
        for invalid, code, reason in [("abc1234","password_length","8 至 128"),
                                      ("a"*129,"password_length","8 至 128"),
                                      ("studioname","password_username","用户名相同"),
                                      ("12345678","weak_password","常见密码"),
                                      ("."*8,"password_repeated","同一个字符")]:
            with self.assertRaises(DiscoveryError) as rejected:
                _password(invalid, "StudioName", "newPassword")
            self.assertEqual(rejected.exception.field, "newPassword")
            self.assertEqual(rejected.exception.code, code)
            self.assertIn(reason, rejected.exception.message)
            self.assertTrue(rejected.exception.action)
        short = secrets.token_hex(4)
        self.accounts.post("password", {"password":old,"newPassword":short}, token, who["context"], "local")
        self.password = short
        self.assertEqual(self.accounts.post("login", self.credentials("StudioName"), "", "", "local")[0]["user"], "StudioName")
        self.assertEqual(self.register("EightChar")[0]["user"], "EightChar")

    def test_login_limits_survive_restart_and_expire(self):
        with patch("backend.accounts._derive", return_value=b"no-match"):
            errors = []
            self.register("AtlasUser")
            for i in range(8):
                with self.assertRaises(DiscoveryError) as error:
                    self.accounts.post("login", self.credentials("someone"), "", "", str(i))
                errors.append(error.exception.code)
            self.assertEqual(set(errors), {"invalid_credentials"})
            fresh = Accounts(self.catalog, clock=lambda: self.now)
            with self.assertRaises(DiscoveryError) as error:
                fresh.post("login", self.credentials("SomeOne"), "", "", "new-address")
            self.assertEqual(error.exception.status, 429)
            self.assertIn("10 分钟", error.exception.action)
            self.now += 601
            with self.assertRaises(DiscoveryError) as error:
                fresh.post("login", self.credentials("someone"), "", "", "other")
            self.assertEqual(error.exception.status, 401)
            for i in range(5):
                fresh.post("register", self.credentials("sample%s" % i), "", "", "single")
            with self.assertRaises(DiscoveryError) as error:
                fresh.post("register", self.credentials("sample6"), "", "", "single")
            self.assertEqual(error.exception.status, 429)
            self.assertIn("一小时", error.exception.action)

    def test_http_origin_cookie_and_logout(self):
        server = make_server(self.catalog, port=0)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        origin = "http://127.0.0.1:%s" % server.server_port
        headers = {"Content-Type":"application/json", "Origin":origin, "X-Atlas-Client":"web",
                   "X-Real-IP":"192.0.2.14", "X-Forwarded-Proto":"https"}

        def call(route, body=None, **override):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=8)
            try:
                request_headers = {k:v for k,v in {**headers, **override}.items() if v is not None}
                conn.request("POST" if body is not None else "GET", "/api/account/" + route,
                             body=json.dumps(body) if body is not None else None, headers=request_headers)
                response = conn.getresponse()
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return response.status, json.loads(response.read()), response.getheader("Set-Cookie")
            finally:
                conn.close()

        body = self.credentials("sample")
        for extra in [{"Origin":None}, {"Origin":"https://example.org"}, {"X-Atlas-Client":None},
                      {"Sec-Fetch-Site":"same-site"}, {"X-Forwarded-Proto":"http"}]:
            self.assertEqual(call("register", body, **extra)[0], 403)
        self.assertEqual(call("register", body, **{"Content-Type":"text/plain"})[0], 415)
        self.assertEqual(call("register", {"username":"x"*4200})[0], 413)
        self.assertEqual(call("session?x=1")[0], 400)
        self.assertEqual(call("login")[0], 405)
        self.assertEqual(call("register", dict(body,role="admin"))[0], 400)
        self.assertEqual(call("favorite", {"project":"cat","saved":True})[0], 401)
        status, result, cookie = call("register", body)
        self.assertEqual(status, 200)
        self.assertEqual(result["user"], "sample")
        self.assertTrue(cookie.startswith("__Host-atlas="))
        self.assertTrue(all(item in cookie for item in ["HttpOnly","Secure","Path=/","SameSite=Strict"]))
        self.assertFalse("Domain=" in cookie or "password" in result or "role" in result)
        headers["Cookie"] = cookie.split(";")[0]
        self.assertEqual(call("logout", {})[0], 401)
        self.assertEqual(call("session")[1]["user"], "sample")
        headers["X-Atlas-Context"] = result["context"]
        status, _, clear = call("logout", {})
        self.assertEqual(status, 200)
        self.assertTrue("Max-Age=0" in clear)
        self.assertIsNone(call("session")[1]["user"])
        errors = []
        for username in ["sample", "nobody"]:
            code, detail, _ = call("login", {"username":username,"password":"wrong"})
            self.assertEqual(code, 401)
            errors.append(detail["error"]["message"])
        self.assertEqual(errors[0], errors[1])
        self.assertEqual(call("login",body)[0], 200)
