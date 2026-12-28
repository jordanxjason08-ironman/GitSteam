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
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from backend import star_grants
from backend.accounts import Accounts
from backend.config import Config
from backend.errors import DiscoveryError
from backend.github_account import API, CALLBACK, FLOW_TTL, SITE, GitHubAccess
from backend.httpd import make_server
from backend.net import Response
from backend.service import DiscoveryService


DAY = 86400
TOKEN_URL = "https://github.com/login/oauth/access_token"
requires_crypto = unittest.skipIf(star_grants.AESGCM is None, "Star sync requires cryptography")


def response(status=204, **values):
    return Response(status, {}, json.dumps(values).encode(), "")


class GitHubTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "dist").mkdir()
        projects = [{"id": name, "repo": "https://github.com/studio/" + name} for name in ("cat", "dog")]
        (root / "dist/projects.js").write_text('window.ATLAS_PROJECTS = ' + json.dumps(projects) + ';')
        self.catalog = DiscoveryService(Config(root))
        self.addCleanup(self.catalog.close)
        self.now = 1700000000
        self.http = Mock()
        self.secret, self.access, self.password = (secrets.token_urlsafe(22) for _ in range(3))
        self.sync_secret, self.sync_access = (secrets.token_urlsafe(22) for _ in range(2))
        self.refresh = "ghr_" + secrets.token_hex(38)
        self.restart()

    def restart(self):
        self.gh = GitHubAccess("example", self.secret, sync_id="sync", sync_secret=self.sync_secret,
                               clock=lambda: self.now, http=self.http)
        self.a = Accounts(self.catalog, clock=lambda: self.now, github=self.gh)

    def grants(self):
        with self.a._db() as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='github_grants'").fetchone():
                return []
            return db.execute("SELECT * FROM github_grants").fetchall()

    def assert_private(self, state, *values):
        payload, database = json.dumps(state), self.a.path.read_bytes()
        for value in values:
            self.assertFalse(value in payload or value.encode() in database, "Unexpected plaintext credential")

    def start(self, session="", context="", data=None):
        url, proof = self.a.begin_github(data or {}, session, context, "local")
        params = parse_qs(urlsplit(url["url"]).query)
        self.assertEqual(params["redirect_uri"], [SITE + CALLBACK])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn(self.secret, url["url"])
        self.assertNotIn(self.sync_secret, url["url"])
        self.assertNotIn(self.password, url["url"])
        if data == {"sync": True} or (data and data.get("withStarSync") is True):
            self.assertEqual(params["client_id"], ["sync"])
            self.assertEqual(params["scope"], ["public_repo"])
        else:
            self.assertEqual(params["client_id"], ["example"])
            self.assertNotIn("scope", params)
        self.challenge = params["code_challenge"][0]
        return {"state": params["state"][0], "code": secrets.token_urlsafe(12)}, session, proof

    def auth(self, uid=345, login="octocat", **kwargs):
        self.http.request.side_effect = [response(200, access_token=self.access, expires_in=600),
                                         response(200, id=uid, login=login)]
        return self.a.finish_github(*self.start(**kwargs))

    def sync_start(self, who):
        state, cookie = who
        return self.start(cookie, state["context"], {"sync": True})

    def start_with_sync(self, local=None):
        if local is None:
            return self.start(data={"withStarSync": True})
        return self.start(local[1], local[0]["context"], {"password": self.password, "withStarSync": True})

    def login_with_sync(self, local=None):
        args = self.start_with_sync(local)
        self.http.request.reset_mock()
        self.sync_responses()
        state, cookie = self.a.finish_github(*args)
        self.assertTrue(cookie)
        self.assertNotEqual(cookie, args[1])
        self.assertEqual(self.a.session(cookie), state)
        self.assertTrue(state["github"]["connected"])
        self.assertEqual(state["github"]["syncUntil"], self.now + 90 * DAY)
        self.assert_exchange("sync", self.sync_secret, self.sync_access, state)
        self.assert_private(state, self.refresh, cookie)
        return state, cookie

    def register_local(self):
        credentials = {"username": "local_fan", "contact": "local@example.org", "password": self.password}
        return self.a.post("register", credentials, "", "", "local")

    def assert_no_accounts(self):
        with self.a._db() as db:
            for table in ("members", "registrations", "registration_origins", "sessions", "github_links", "github_grants"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0, table)

    def sync_responses(self, uid=345, scope="public_repo", **overrides):
        grant = dict(access_token=self.sync_access, expires_in=600, scope=scope,
                     refresh_token=self.refresh, refresh_token_expires_in=15897600)
        grant.update(overrides)
        self.http.request.side_effect = [
            response(200, **{k: v for k, v in grant.items() if v is not None}),
            response(200, id=uid, login="octocat")]

    def connect(self, who, uid=345, **overrides):
        args = self.sync_start(who)
        self.http.request.reset_mock()
        self.sync_responses(uid, **overrides)
        state, issued = self.a.finish_github(*args)
        self.assertIsNone(issued)
        self.assertEqual(state["context"], who[0]["context"])
        self.assertTrue(state["github"]["connected"])
        self.assertEqual(self.a.session(who[1]), state)
        self.assert_exchange("sync", self.sync_secret, self.sync_access, state)
        self.assert_private(state, self.refresh, who[1])
        return state, who[1]

    def renewed(self, **overrides):
        grant = dict(access_token=secrets.token_urlsafe(32), expires_in=600, scope="public_repo",
                     refresh_token="ghr_" + secrets.token_hex(38), refresh_token_expires_in=15897600)
        return dict(grant, **overrides)

    def action(self, who, action="github/star", **body):
        state, cookie = who
        if action == "github/star" and not body:
            body = {"project": "cat"}
        return self.a.post(action, body, cookie, state["context"], "local")

    def assert_exchange(self, client_id, secret, token, state):
        self.assert_private(state, token, secret)
        exchange, profile = self.http.request.call_args_list
        self.assertEqual(exchange.args, (TOKEN_URL,))
        self.assertEqual(exchange.kwargs["method"], "POST")
        params = parse_qs(exchange.kwargs["data"].decode())
        self.assertNotIn("password", params)
        self.assertEqual(params["client_id"], [client_id])
        self.assertEqual(params["client_secret"], [secret])
        self.assertEqual(params["redirect_uri"], [SITE + CALLBACK])
        check = base64.urlsafe_b64encode(hashlib.sha256(params["code_verifier"][0].encode()).digest())
        self.assertEqual(check.decode().strip("="), self.challenge)
        self.assertEqual(profile.args, (API + "/user",))
        self.assertEqual(profile.kwargs["headers"]["Authorization"], "Bearer " + token)
        self.assertFalse(profile.kwargs["allow_redirects"])
        self.assertFalse(exchange.kwargs["allow_redirects"])

    def test_manage_page_and_all_admin_routes_require_bound_live_owner_session(self):
        self.a.owner_github_id = "456"
        member, other = self.auth(uid=123, login="owner")
        owner, token = self.auth(uid=456, login="different")
        self.assertNotIn("showManagement", member)
        self.assertTrue(owner["showManagement"])
        key = secrets.token_hex(32)
        server = make_server(self.catalog, port=0, owner_key=key.encode())
        server.accounts = self.a
        server.template = "<html>Owner dashboard</html>"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        host = "127.0.0.1:%s" % server.server_port

        def call(path, cookie="", method="GET", extra=None):
            client = http.client.HTTPConnection(host, timeout=4)
            headers = {"X-Atlas-Management-Session": key, "X-Forwarded-Proto":"https",
                       "X-Atlas-Client":"web", "Origin":"http://" + host, "Content-Type":"application/json"}
            if cookie:
                headers["Cookie"] = "__Host-atlas=" + cookie
            headers.update(extra or {})
            try:
                client.request(method, path, '{"threshold":81}' if method=="POST" else None, headers)
                response = client.getresponse()
                self.assertIsNone(response.getheader("WWW-Authenticate"))
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return response.status, response.read()
            finally:
                client.close()

        self.assertEqual(call("/manage", token), (200, server.template.encode()))
        self.assertEqual(call("/manage", token, "HEAD"), (200, b""))
        self.assertEqual(call("/api/discovery/management", token)[0], 200)
        self.assertEqual(call("/api/discovery/reviews", token)[0], 200)
        self.assertEqual(call("/api/discovery/status")[0], 200)
        check = "/api/discovery/registrations/stars"
        self.assertEqual(call(check, token, "POST")[0], 400)
        self.assertEqual(call(check, token, "POST", {"X-Atlas-Client": ""})[0], 403)
        self.assertEqual(self.a.check_registration_stars(token)["starCheck"]["state"], "authorize")
        for invalid in ("", other, token+"; __Host-atlas="+token, secrets.token_urlsafe(32)):
            for path in ("/manage", "/api/discovery/management", "/api/discovery/candidates", "/api/discovery/reviews",
                         "/api/discovery/feedback", "/api/discovery/traffic", "/api/discovery/registrations"):
                status, body = call(path, invalid)
                self.assertEqual(status, 403)
                self.assertNotIn(b"Owner dashboard", body)
            for route in ("settings", "featured", "reviews", "run", "registrations/stars", "feedback/reply", "candidates/cat/publish"):
                self.assertEqual(call("/api/discovery/"+route, invalid, "POST")[0], 403)
        self.assertEqual(self.catalog.status()["settings"]["threshold"], 70)
        self.assertEqual(call("/api/discovery/settings", token, "POST")[0], 200)
        self.assertEqual(call("/manage", token, extra={"X-Atlas-Management-Session":""})[0], 403)
        # A legacy proxy paired with the new server cannot authorize even the owner.
        self.assertEqual(call("/manage", token, extra={"X-Atlas-Management-Session":"", "X-Atlas-Management":key})[0], 403)
        self.assertEqual(call("/manage", token, extra={"X-Forwarded-Proto":"http"})[0], 403)
        self.a.owner_github_id = ""
        self.assertEqual(call("/manage", token)[0], 403)
        self.a.owner_github_id = "456"
        self.a.post("logout", {}, token, owner["context"], "local")
        self.assertEqual(call("/manage", token)[0], 403)
        self.assertEqual(call("/api/discovery/management", token)[0], 403)
        _, new_token = self.auth(uid=456, login="renamed")
        self.assertEqual(call("/manage", new_token)[0], 200)
        self.now += 400 * DAY
        self.assertEqual(call("/manage", new_token)[0], 403)
        self.assertEqual(call("/api/discovery/settings", new_token, "POST")[0], 403)

    @requires_crypto
    def test_signup_stars_match_current_github_link_not_signup_method_or_favorites(self):
        local = self.register_local()
        _, token = self.auth(uid=456)
        self.a.owner_github_id = "456"
        self.connect((self.a.session(token), token), uid=456)
        _, other = self.auth(uid=789, login="renamed")
        with self.a._db(write=True) as db:
            member = db.execute("SELECT member FROM login_ids").fetchone()[0]
            db.execute("INSERT INTO github_links VALUES(?, 777, 'linked')", (member,))
            db.execute("INSERT INTO favorites VALUES(?, 'cat')", (member,))
            uid = db.execute("INSERT INTO members VALUES(NULL,?,X'00',X'00',1)", ("unlinked",)).lastrowid
            self.a._record_registration(db, uid, "local", "192.0.2.90")
            db.execute("UPDATE registration_origins SET country='Japan' WHERE method='local'")
        self.http.request.reset_mock()
        with self.assertRaises(DiscoveryError):
            self.a.check_registration_stars(other)
        self.http.request.assert_not_called()
        before = self.a.registration_report(1)
        self.assertEqual([r["gitsteamStar"] for r in before["records"]].count("unknown"), 3)
        self.assertIsNone(before["countries"][0]["starred"])
        ids = list(range(1, 100)) + [789, 777]
        self.http.request.side_effect = [
            response(200, id=1498647252, private=False, stargazers_count=101),
            Response(200, {"link": '<https://example.org/>; rel="next"'},
                     json.dumps([{"id": n} for n in ids[:100]]).encode(), ""),
            Response(200, {}, b'[{"id":777}]', "")]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            report, again = pool.map(self.a.check_registration_stars, [token, token])
        self.assertEqual(report, again)
        self.assertEqual(report["starCheck"]["state"], "fresh")
        self.assertNotIn("records", report)
        self.assertNotIn("github_id", json.dumps(report))
        self.assertNotIn("192.0.2.", json.dumps(report))
        self.assertEqual(self.http.request.call_count, 3)
        for call in self.http.request.call_args_list:
            self.assertTrue(call.args[0].startswith(API + "/repos/jordanxjason08-ironman/gitsteam"))
            self.assertEqual(call.kwargs["method"], "GET")
            self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual([(r["country"], r["github"], r["linked"], r["starred"]) for r in report["countries"]],
                         [("", 2, 2, 1), ("Japan", 0, 1, 1)])
        page = self.a.registration_report(1)
        self.assertEqual([r["gitsteamStar"] for r in page["records"]], ["unlinked", "yes", "no", "yes"])
        self.assertNotIn("github_id", json.dumps(page))
        self.assertEqual(self.a.session(local[1])["favorites"], ["cat"])
        self.now += 301
        self.http.request.side_effect = [response(200, id=1498647252, private=False, stargazers_count=2),
                                         Response(200, {}, b'[{"id":456}]', "")]
        failed = self.a.check_registration_stars(token)
        self.assertEqual(failed["starCheck"]["state"], "failed")
        self.assertEqual(failed["countries"], report["countries"])
        self.assertEqual(self.a.check_registration_stars(token), failed)
        self.now += 61
        self.http.request.side_effect = [response(200, id=1498647252, private=False, stargazers_count=0)]
        self.assertEqual(sum(r["starred"] for r in self.a.check_registration_stars(token)["countries"]), 0)
        self.now += DAY
        self.assertIsNone(self.a.registration_report()["countries"][0]["starred"])

    @requires_crypto
    def test_signup_star_lookup_rotates_owner_grant_without_a_star_write(self):
        _, token = self.login_with_sync()
        self.a.owner_github_id = "345"
        self.now += 550
        self.http.request.reset_mock()
        self.sync_responses()
        calls = list(self.http.request.side_effect)
        self.http.request.side_effect = calls + [
            response(200, id=1498647252, private=False, stargazers_count=1),
            Response(200, {}, b'[{"id":345}]', "")]
        self.assertEqual(self.a.check_registration_stars(token)["countries"][0]["starred"], 1)
        self.assertEqual([c.kwargs["method"] for c in self.http.request.call_args_list], ["POST","GET","GET","GET"])
        self.assertEqual(self.a.session(token)["favorites"], [])

    def test_signup_star_lookup_requires_a_complete_roster_from_the_right_repository(self):
        meta = response(200, id=1498647252, private=False, stargazers_count=2)
        for replies in ([response(200, id=42, private=False, stargazers_count=0)],
                        [meta, response(403)], [meta, response(429)],
                        [meta, Response(200, {}, b'[{"id":9},{"id":9}]', "")],
                        [meta, Response(200, {}, b'[{"id":true},{"id":2}]', "")],
                        [meta, Response(200, {"link": 'rel="next"'}, b'[{"id":1},{"id":2}]', "")],
                        [meta, Response(200, {}, b'garbled', "")]):
            self.http.request.side_effect = replies
            with self.assertRaises(DiscoveryError):
                self.gh.repository_stars("jordanxjason08-ironman/gitsteam", "gh-repo-1498647252",
                                          self.access, lambda: True)

    def test_management_hint_only_for_configured_numeric_identity(self):
        import os
        with patch.dict(os.environ, {"GITANIDEA_OWNER_GITHUB_ID": "456"}):
            self.restart()
        self.assertNotIn("showManagement", self.a.session(""))
        namesake, _ = self.auth(uid=123, login="Jason")
        self.assertNotIn("showManagement", namesake)
        owner, cookie = self.auth(uid=456, login="owner")
        self.assertIs(owner["showManagement"], True)
        self.assertIs(self.a.session(cookie)["showManagement"], True)
        self.assertIs(self.auth(uid=456, login="renamed")[0]["showManagement"], True)
        with patch.dict(os.environ, {"GITANIDEA_OWNER_GITHUB_ID": ""}):
            self.restart()
        self.assertNotIn("showManagement", self.a.session(cookie))

    def simulate_pre_tracking_account(self):
        with self.a._db(write=True) as db:
            db.execute("DELETE FROM registration_origins")
            db.execute("DROP TABLE registration_backfills")
        self.restart()

    def test_returning_github_login_records_once_and_preserves_registration_method(self):
        self.auth()
        self.simulate_pre_tracking_account()
        args = self.start()
        self.http.request.side_effect = [response(200,access_token=self.access), response(200,id=345,login="octocat")]
        with patch.object(self.a.regions, "country_city", return_value=("South Korea", "Seoul")):
            state, _ = self.a.finish_github(*args, registration_ip="192.0.2.30")
        self.assertNotIn("192.0.2.30", json.dumps(state))
        report = self.a.registration_report(1)
        self.assertEqual(report["countries"], [{"country":"South Korea", "count":1, "github":1, "backfilled":1, "linked":1, "starred":None}])
        row = report["records"][0]
        self.assertEqual((row["source"], row["ip"], row["city"]), ("login", "192.0.2.30", "Seoul"))
        self.now += 60
        self.http.request.side_effect = [response(200,access_token=self.access), response(200,id=345,login="octocat")]
        self.a.finish_github(*self.start(), registration_ip="192.0.2.31")
        self.assertEqual(self.a.registration_report(1), report)

    @requires_crypto
    def test_link_does_not_fill_origin_but_subsequent_github_login_does(self):
        local = self.register_local()
        self.simulate_pre_tracking_account()
        args = self.start_with_sync(local)
        self.sync_responses()
        self.a.finish_github(*args, registration_ip="192.0.2.10")
        self.assertEqual(self.a.registration_report()["unrecorded"], 1)
        args = self.start_with_sync()
        self.sync_responses()
        self.a.finish_github(*args, registration_ip="192.0.2.11")
        row = self.a.registration_report(1)["records"][0]
        self.assertEqual((row["method"], row["source"], row["ip"]), ("local", "login", "192.0.2.11"))

    def test_pkce_identity_and_login_without_star_access(self):
        state, cookie = self.auth()
        self.assertFalse(state["github"]["connected"])
        self.assertEqual(state["github"]["syncAvailable"], star_grants.AESGCM is not None)
        self.assertTrue(state["github"]["only"])
        self.assertFalse(self.grants())
        self.assert_exchange("example", self.secret, self.access, state)
        self.http.request.reset_mock()
        self.assertEqual(self.action((state, cookie))[0]["sync"], "expired")
        self.http.request.assert_not_called()
        origin = self.a.registration_report(1)["records"][0]
        self.now += 1
        second = self.auth(login="renamed")
        self.assertEqual(self.a.registration_report(1)["records"], [dict(origin, name="@renamed")])
        self.assertEqual(second[0]["user"], state["user"])
        self.assertEqual(self.a.counts("1970-01-01", "2100-01-01")[0]["registrations"], 1)
        self.assertEqual(self.a.session(cookie)["github"]["login"], "renamed")
        different = self.auth(456, "octocat")
        self.assertNotEqual(different[0]["user"], state["user"])

    @patch("backend.star_grants.AESGCM", None)
    def test_missing_crypto_preserves_login_and_local_stars_but_disables_sync(self):
        self.restart()
        self.assertIs(self.a.session("")["githubSyncAvailable"], False)
        local = self.register_local()
        self.assertIs(local[0]["githubSyncAvailable"], False)
        for account in (None, local):
            with self.assertRaises(DiscoveryError) as caught:
                self.start_with_sync(account)
            self.assertEqual(caught.exception.code, "github_sync_unavailable")
        self.http.request.assert_not_called()
        who = self.auth()
        self.assertTrue(who[0]["github"]["only"])
        self.assertFalse(who[0]["github"]["syncAvailable"])
        self.assertFalse(who[0]["github"]["connected"])
        self.http.request.reset_mock()
        with self.assertRaises(DiscoveryError) as caught:
            self.sync_start(who)
        self.assertEqual(caught.exception.code, "github_sync_unavailable")
        self.action(who, "favorite", project="cat", saved=True)
        self.assertEqual(self.a.session(who[1])["favorites"], ["cat"])
        self.http.request.assert_not_called()

    @requires_crypto
    def test_login_with_sync_registers_once_and_refreshes_only_on_explicit_star(self):
        self.assertIs(self.a.session("")["githubSyncAvailable"], True)
        first = self.login_with_sync()
        self.assertTrue(first[0]["github"]["only"])
        self.assertEqual(first[0]["favorites"], [])
        self.action(first, "favorite", project="cat", saved=True)
        self.action(first, "logout")
        self.assertFalse(self.grants())

        # A login-only client still receives no grant, even for a previously authorized identity.
        plain = self.auth()
        self.assertFalse(plain[0]["github"]["connected"])
        self.assertFalse(self.grants())
        again = self.login_with_sync()
        self.assertEqual(first[0]["accountKey"], again[0]["accountKey"])
        self.assertEqual(again[0]["favorites"], ["cat"])
        self.assertEqual(again[0]["github"]["synced"], [])
        self.assertFalse(self.a.session(plain[1])["github"]["connected"])
        self.assertEqual(self.a.counts("1970-01-01", "2100-01-01")[0]["registrations"], 1)
        self.assertEqual(len(self.grants()), 1)

        self.now += 601
        self.http.request.reset_mock()
        self.restart()
        self.assertEqual(self.a.session(again[1]), again[0])
        self.http.request.assert_not_called()
        self.http.request.side_effect = [response(200, **self.renewed()), response(200, id=345, login="octocat"),
                                         response(404), response(204)]
        result = self.action(again, project="dog")[0]
        self.assertEqual(result["sync"], "synced")
        self.assertEqual(result["github"]["synced"], ["dog"])
        self.assertEqual(result["github"]["syncUntil"], again[0]["github"]["syncUntil"])
        target = API + "/user/starred/studio/dog"
        self.assertEqual([c.args[0] for c in self.http.request.call_args_list],
                         [TOKEN_URL, API + "/user", target, target])

    @requires_crypto
    def test_link_with_sync_requires_password_and_current_session_preserves_account(self):
        local = self.register_local()
        self.assertIs(local[0]["githubSyncAvailable"], True)
        self.action(local, "favorite", project="cat", saved=True)
        context, old = local[0]["context"], local[1]
        for fields, code in (({}, "password_required"), ({"password": "wrong"}, "wrong_password")):
            with self.assertRaises(DiscoveryError) as caught:
                self.start(old, context, dict(fields, withStarSync=True))
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(caught.exception.field, "password")
        for stale in ("", "0" * 64):
            with self.assertRaises(DiscoveryError):
                self.start(old, stale, {"withStarSync": True, "password": self.password})
        self.http.request.assert_not_called()
        before = self.a.registration_report(1)
        linked = self.login_with_sync(local)
        self.assertEqual(before["records"][0]["gitsteamStar"], "unlinked")
        before["countries"][0].update(linked=1, starred=None)
        before["records"][0]["gitsteamStar"] = "unknown"
        self.assertEqual(self.a.registration_report(1), before)
        self.assertTrue(linked[0]["github"]["connected"])
        self.assertFalse(linked[0]["github"]["only"])
        self.assertEqual(linked[0]["accountKey"], local[0]["accountKey"])
        self.assertEqual(linked[0]["favorites"], ["cat"])
        self.assertEqual(linked[0]["github"]["synced"], [])
        self.assertIsNone(self.a.session(old)["user"])
        self.assertNotEqual(linked[0]["context"], context)
        self.assertEqual(self.login_with_sync()[0]["accountKey"], local[0]["accountKey"])
        self.assertEqual(self.a.counts("1970-01-01", "2100-01-01")[0]["registrations"], 1)

    @requires_crypto
    def test_login_with_sync_rejects_mixed_modes_extra_fields_and_existing_link(self):
        for value in (False, None, 1, "true", []):
            with self.assertRaises(DiscoveryError):
                self.start(data={"withStarSync": value})
        for extra in ({"sync": True}, {"scope": "repo"}, {"password": self.password}, {"project": "cat"}):
            with self.assertRaises(DiscoveryError):
                self.start(data=dict(extra, withStarSync=True))
        self.http.request.assert_not_called()
        linked = self.auth()
        for extra in ({}, {"password": self.password}):
            with self.assertRaises(DiscoveryError):
                self.start(linked[1], linked[0]["context"], dict(extra, withStarSync=True))
        self.assertEqual(self.a.session(linked[1]), linked[0])
        self.assertFalse(self.grants())
        self.connect(linked)

    @requires_crypto
    def test_login_with_sync_wrong_scope_or_failed_seal_cannot_create_account(self):
        for scope in (None, "", "repo", "public_repo,user"):
            args = self.start_with_sync()
            self.sync_responses(scope=scope)
            with self.assertRaises(DiscoveryError) as caught:
                self.a.finish_github(*args)
            self.assertEqual(caught.exception.code, "github_sync_scope")
            self.assert_no_accounts()
        args = self.start_with_sync()
        self.sync_responses()
        failure = DiscoveryError("github_sync_unavailable", "无法保存同步授权", "请重试")
        with patch("backend.star_grants.seal", side_effect=failure), self.assertRaises(DiscoveryError):
            self.a.finish_github(*args)
        self.assert_no_accounts()

    @requires_crypto
    def test_link_with_sync_rejects_conflicting_identity_or_invalid_scope_atomically(self):
        owner = self.auth()
        local = self.register_local()
        for uid, scope, code in ((345, "public_repo", "github_conflict"), (456, "repo", "github_sync_scope")):
            args = self.start_with_sync(local)
            self.sync_responses(uid, scope)
            with self.assertRaises(DiscoveryError) as caught:
                self.a.finish_github(*args)
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(self.a.session(local[1]), local[0])
            self.assertEqual(self.a.session(owner[1]), owner[0])
            self.assertFalse(self.grants())

    @requires_crypto
    def test_link_with_sync_cannot_finish_after_disconnect_or_logout_during_exchange(self):
        local = self.register_local()
        for action in ("github/disconnect", "logout"):
            with self.subTest(action=action):
                args = self.start_with_sync(local)

                def reply(url, **kwargs):
                    if url == TOKEN_URL:
                        return response(200, access_token=self.sync_access, scope="public_repo")
                    self.assertEqual(url, API + "/user")
                    self.action(local, action)
                    return response(200, id=345, login="octocat")

                self.http.request.side_effect = reply
                with self.assertRaises(DiscoveryError):
                    self.a.finish_github(*args)
                self.assertFalse(self.grants())
                with self.a._db() as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM github_links").fetchone()[0], 0)
                if action == "logout":
                    self.assertIsNone(self.a.session(local[1])["user"])
                else:
                    self.assertEqual(self.a.session(local[1]), local[0])

    @requires_crypto
    def test_two_guest_logins_with_sync_use_independent_states_and_grants(self):
        first, second = self.start_with_sync(), self.start_with_sync()
        self.assertNotEqual(first[0]["state"], second[0]["state"])
        with self.assertRaises(DiscoveryError):
            self.a.finish_github(first[0], "", second[2])
        self.http.request.assert_not_called()
        self.sync_responses(uid=345)
        left, left_cookie = self.a.finish_github(*first)
        self.sync_responses(uid=456)
        right, right_cookie = self.a.finish_github(*second)
        self.assertNotEqual(left["accountKey"], right["accountKey"])
        self.assertTrue(self.a.session(left_cookie)["github"]["connected"])
        self.assertTrue(self.a.session(right_cookie)["github"]["connected"])
        self.assertEqual({r["github_id"] for r in self.grants()}, {345, 456})
        self.assertEqual(self.http.request.call_count, 4)

    @requires_crypto
    def test_login_with_sync_concurrent_callback_exchanges_only_once(self):
        args = self.start_with_sync()
        self.sync_responses()
        barrier = threading.Barrier(2)

        def finish(_):
            barrier.wait(timeout=5)
            try:
                return self.a.finish_github(*args)[0]["github"]["connected"]
            except DiscoveryError as error:
                return error.code

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(finish, range(2)), [True, "github_flow_expired"])
        self.assertEqual(self.http.request.call_count, 2)
        self.assertEqual(len(self.grants()), 1)
        self.assertEqual(self.a.counts("1970-01-01", "2100-01-01")[0]["registrations"], 1)

    def assert_expired_session_rejects_star(self, who, project="cat"):
        self.assertIsNone(self.a.session(who[1])["user"])
        with self.assertRaises(DiscoveryError) as caught:
            self.action(who, project=project)
        self.assertEqual((caught.exception.code, caught.exception.status), ("session_expired", 401))

    @requires_crypto
    def test_upgrade_preserves_old_login_and_grant_deadlines_without_reviving_sessions(self):
        # Recreate the previous v2 layout and its original fixed authorization.
        with patch.object(star_grants, "WINDOW", 15 * DAY):
            old = self.connect(self.auth())
        with self.a._db(write=True) as db:
            db.execute("DROP TABLE session_deadlines")
        self.restart()
        self.assertEqual(self.a.session(old[1])["github"]["syncUntil"], self.now + 15 * DAY)
        self.now += 15 * DAY
        self.assertFalse(self.a.session(old[1])["github"]["connected"])
        self.assertEqual(self.action(old)[0]["sync"], "expired")
        linked = self.connect(old)
        self.assertEqual(linked[0]["github"]["syncUntil"], self.now + 15 * DAY)
        self.now += 15 * DAY
        self.restart()
        self.assert_expired_session_rejects_star(old)
        fresh = self.login_with_sync()
        self.assertEqual(len(self.grants()), 1)
        self.now += 31 * DAY
        self.restart()
        self.assertTrue(self.a.session(fresh[1])["github"]["connected"])
        with self.a._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM session_deadlines").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    @requires_crypto
    def test_sync_lifetime_and_logout_isolated_by_session(self):
        state, cookie = self.auth()
        second = self.auth()
        self.connect((state, cookie))
        self.assertFalse(self.a.session(second[1])["github"]["connected"])
        self.connect(second)
        self.a.post("logout", {}, cookie, state["context"], "local")
        self.assertIsNone(self.a.session(cookie)["user"])
        self.assertEqual(len(self.grants()), 1)
        self.assertTrue(self.a.session(second[1])["github"]["connected"])
        self.http.request.reset_mock()
        self.now += 601
        self.assertTrue(self.a.session(second[1])["github"]["connected"])
        self.now += 90 * DAY - 602
        self.assertTrue(self.a.session(second[1])["github"]["connected"])
        self.now += 1
        self.assert_expired_session_rejects_star(second)
        self.http.request.assert_not_called()

    @requires_crypto
    def test_sync_deadline_bounded_by_remaining_login_and_upstream_lifetimes(self):
        who = self.auth()
        login_end = self.now + 90 * DAY
        self.now += 88 * DAY
        state, cookie = self.connect(who)
        self.assertEqual(state["github"]["syncUntil"], login_end)
        self.assertEqual(self.grants()[0]["expires"], login_end)
        self.now = login_end
        self.assertIsNone(self.a.session(cookie)["user"])
        self.auth()  # Issuing a new session removes expired sessions and their grants.
        self.assertFalse(self.grants())

        short = self.connect(self.auth(), refresh_token_expires_in=3600)
        self.assertGreater(short[0]["github"]["syncUntil"], self.now + 600)
        self.assertLessEqual(short[0]["github"]["syncUntil"], self.now + 3600)
        self.now += 3600
        self.http.request.reset_mock()
        self.assertFalse(self.a.session(short[1])["github"]["connected"])
        self.assertEqual(self.action(short)[0]["sync"], "expired")
        self.http.request.assert_not_called()

    @requires_crypto
    def test_expiring_access_without_refresh_and_nonexpiring_oauth_token(self):
        no_refresh = dict(refresh_token=None, refresh_token_expires_in=None)
        short = self.connect(self.auth(), **no_refresh)
        self.assertGreater(short[0]["github"]["syncUntil"], self.now)
        self.assertLessEqual(short[0]["github"]["syncUntil"], self.now + 600)
        self.now += 600
        self.http.request.reset_mock()
        self.assertFalse(self.a.session(short[1])["github"]["connected"])
        self.assertEqual(self.action(short)[0]["sync"], "expired")
        self.http.request.assert_not_called()

        long = self.connect(self.auth(), expires_in=None, **no_refresh)
        end = self.now + 90 * DAY
        self.assertEqual(long[0]["github"]["syncUntil"], end)
        self.now += 89 * DAY
        self.http.request.reset_mock()
        self.http.request.side_effect = [response(204)]
        self.assertEqual(self.action(long)[0]["sync"], "synced")
        self.assertEqual(self.http.request.call_args.args, (API + "/user/starred/studio/cat",))
        self.now = end
        self.assert_expired_session_rejects_star(long, project="dog")
        self.http.request.assert_called_once()

    @requires_crypto
    def test_sealed_grant_rejects_tampering_and_same_member_session_swap(self):
        first = self.connect(self.auth())
        row = self.grants()[0]
        self.assertIsInstance(row["sealed"], bytes)
        other = self.connect(self.auth())
        # The two sessions share a member and GitHub identity. Only the cookie differs.
        with self.a._db(write=True) as db:
            db.execute("UPDATE github_grants SET sealed=? WHERE session<>?", (row["sealed"], row["session"]))
        self.http.request.reset_mock()
        self.assertTrue(self.a.session(first[1])["github"]["connected"])
        self.assertFalse(self.a.session(other[1])["github"]["connected"])
        self.assertEqual(self.action(other)[0]["sync"], "expired")
        broken = bytearray(row["sealed"])
        broken[-1] ^= 1
        with self.a._db(write=True) as db:
            db.execute("UPDATE github_grants SET sealed=? WHERE session=?", (broken, row["session"]))
        self.assertFalse(self.a.session(first[1])["github"]["connected"])
        self.assertEqual(self.action(first)[0]["sync"], "expired")
        self.http.request.assert_not_called()

    @requires_crypto
    def test_restart_refresh_rotation_only_on_explicit_star_and_no_deadline_extension(self):
        who = self.connect(self.auth(), expires_in=28800)
        end = self.now + 90 * DAY
        self.assertEqual(who[0]["github"]["syncUntil"], end)
        current = self.refresh
        for elapsed, project in ((28801, "cat"), (89 * DAY, "dog")):
            self.now += elapsed
            self.http.request.reset_mock()
            self.restart()
            github = self.a.session(who[1])["github"]
            self.assertTrue(github["connected"])
            self.assertEqual(github["syncUntil"], end)
            self.action(who, "favorite", project=project, saved=True)
            self.http.request.assert_not_called()
            renewed = self.renewed()
            self.http.request.side_effect = [response(200, **renewed), response(200, id=345, login="renamed"),
                                             response(404), response(204)]
            result = self.action(who, project=project)[0]
            self.assertEqual(result["sync"], "synced")
            self.assertEqual(result["github"]["syncUntil"], end)
            self.assertEqual(self.grants()[0]["expires"], end)
            self.assert_private(result, renewed["access_token"], renewed["refresh_token"], current)
            request, profile, check, write = self.http.request.call_args_list
            self.assertEqual(request.args, (TOKEN_URL,))
            self.assertEqual(request.kwargs["method"], "POST")
            self.assertEqual(request.kwargs["retries"], 0)
            self.assertFalse(request.kwargs["allow_redirects"])
            form = parse_qs(request.kwargs["data"].decode())
            self.assertEqual(form["grant_type"], ["refresh_token"])
            self.assertEqual(form["client_id"], ["sync"])
            self.assertEqual(form["client_secret"], [self.sync_secret])
            self.assertEqual(form["refresh_token"], [current])
            self.assertEqual(profile.args, (API + "/user",))
            self.assertEqual(check.args, (API + "/user/starred/studio/" + project,))
            self.assertEqual(write.args, check.args)
            self.assertEqual([call.kwargs["method"] for call in (profile, check, write)], ["GET", "GET", "PUT"])
            for call in (profile, check, write):
                self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + renewed["access_token"])
            current = renewed["refresh_token"]
        self.now = end
        self.http.request.reset_mock()
        self.assert_expired_session_rejects_star(who)
        self.http.request.assert_not_called()

    @requires_crypto
    def test_refresh_rejections_remove_grant_without_trying_to_star(self):
        for reason, replies in (
                ("unauthorized", [response(401)]),
                ("revoked", [response(200, error="bad_refresh_token")]),
                ("partial rotation", [response(200, **self.renewed(refresh_token=None))]),
                ("wrong scope", [response(200, **self.renewed(scope="repo"))]),
                ("different user", [response(200, **self.renewed()), response(200, id=456, login="octocat")]),
                ("profile unauthorized", [response(200, **self.renewed()), response(401)])):
            with self.subTest(reason=reason):
                who = self.connect(self.auth())
                self.now += 601
                self.http.request.reset_mock()
                self.http.request.side_effect = replies
                result = self.action(who)[0]
                self.assertEqual(result["sync"], "expired")
                self.assertEqual(result["favorites"], ["cat"])
                self.assertEqual(result["github"]["synced"], [])
                self.assertFalse(result["github"]["connected"])
                self.assertFalse(self.grants())
                self.assertEqual(self.action(who)[0]["sync"], "expired")
                urls = [c.args[0] for c in self.http.request.call_args_list]
                self.assertEqual(urls, [TOKEN_URL, API + "/user"][:len(replies)])

    @requires_crypto
    def test_transient_refresh_failure_retains_local_star_and_waits_for_user_retry(self):
        who = self.connect(self.auth())
        self.now += 601
        for failure in (DiscoveryError("network_timeout", "timeout", "later"), response(503)):
            self.http.request.reset_mock()
            self.http.request.side_effect = [failure]
            result = self.action(who)[0]
            self.assertEqual(result["sync"], "retry")
            self.assertEqual(result["favorites"], ["cat"])
            self.assertEqual(result["github"]["synced"], [])
            self.assertTrue(self.a.session(who[1])["github"]["connected"])
            self.assertEqual(len(self.grants()), 1)
            self.http.request.assert_called_once()
            self.assertEqual(self.http.request.call_args.args, (TOKEN_URL,))
        self.http.request.side_effect = [response(200, **self.renewed()), response(200, id=345, login="octocat"),
                                         response(204)]
        self.assertEqual(self.action(who)[0]["sync"], "synced")

    @requires_crypto
    def test_profile_failure_after_rotation_rechecks_identity_without_refresh_replay(self):
        who = self.connect(self.auth())
        self.now += 601
        rotated = self.renewed()
        self.http.request.reset_mock()
        self.http.request.side_effect = [response(200, **rotated), response(503)]
        pending = self.action(who)[0]
        self.assertEqual(pending["sync"], "retry")
        self.assertEqual(pending["favorites"], ["cat"])
        self.assertEqual(pending["github"]["synced"], [])
        self.assert_private(pending, rotated["access_token"], rotated["refresh_token"])
        self.restart()
        self.assertTrue(self.a.session(who[1])["github"]["connected"])
        self.http.request.side_effect = [response(200, id=345, login="octocat"), response(404), response(204)]
        result = self.action(who)[0]
        self.assertEqual(result["sync"], "synced")
        self.assertEqual(result["github"]["syncUntil"], who[0]["github"]["syncUntil"])
        star_url = API + "/user/starred/studio/cat"
        calls = self.http.request.call_args_list
        self.assertEqual([(c.kwargs["method"], c.args[0]) for c in calls],
                         [("POST", TOKEN_URL), ("GET", API + "/user"), ("GET", API + "/user"),
                          ("GET", star_url), ("PUT", star_url)])
        for call in calls[1:]:
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + rotated["access_token"])

    @requires_crypto
    def test_concurrent_stars_on_different_projects_share_one_refresh(self):
        who = self.connect(self.auth())
        self.now += 601
        renewal = self.renewed()
        self.http.request.reset_mock()
        ready = threading.Barrier(2)

        def reply(url, **kwargs):
            if url == TOKEN_URL:
                return response(200, **renewal)
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + renewal["access_token"])
            if url == API + "/user":
                return response(200, id=345, login="octocat")
            return response(404 if kwargs["method"] == "GET" else 204)

        def star(project):
            ready.wait(timeout=5)
            return self.action(who, project=project)[0]["sync"]

        self.http.request.side_effect = reply
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(star, ("cat", "dog"))), ["synced", "synced"])
        calls = self.http.request.call_args_list
        self.assertEqual(sum(c.args[0] == TOKEN_URL for c in calls), 1)
        self.assertEqual(sum(c.args[0] == API + "/user" for c in calls), 1)
        self.assertEqual(sum(c.kwargs["method"] == "PUT" for c in calls), 2)
        self.assertEqual(self.a.session(who[1])["github"]["synced"], ["cat", "dog"])
        totals, _ = self.a.counts("2000-01-01", "2000-01-01")
        self.assertEqual((totals["stars"], totals["starredMembers"], totals["githubLinked"]), (2, 1, 1))

    def disconnect_while_waiting(self, who, waiting_url):
        self.http.request.reset_mock()
        started, resume = threading.Event(), threading.Event()

        def reply(url, **kwargs):
            if url == waiting_url:
                started.set()
                self.assertTrue(resume.wait(timeout=5))
                if url != TOKEN_URL:
                    self.assertEqual(kwargs["method"], "GET")
                    return response(404)
                return response(200, **self.renewed())
            self.assertEqual(url, API + "/user")
            return response(200, id=345, login="octocat")

        self.http.request.side_effect = reply
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(self.action, who)
            try:
                self.assertTrue(started.wait(timeout=5))
                self.action(who, "github/disconnect")
                self.assertFalse(self.grants())
            finally:
                resume.set()
            result = request.result(timeout=5)[0]
        self.assertEqual(result["sync"], "expired")
        self.assertEqual(result["favorites"], ["cat"])
        self.assertEqual(result["github"]["synced"], [])
        self.assertFalse(self.a.session(who[1])["github"]["connected"])
        self.assertFalse(self.grants())

    @requires_crypto
    def test_disconnect_during_refresh_never_restores_grant_or_writes_remotely(self):
        who = self.connect(self.auth())
        self.now += 601
        self.disconnect_while_waiting(who, TOKEN_URL)

    @requires_crypto
    def test_disconnect_during_star_lookup_prevents_put_after_404(self):
        self.disconnect_while_waiting(self.connect(self.auth()), API + "/user/starred/studio/cat")
        self.http.request.assert_called_once()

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
        self.assertFalse(self.grants())

    def test_login_works_without_sync_credentials(self):
        for sync_id, secret in (("", ""), ("sync", ""), ("", self.sync_secret)):
            gh = GitHubAccess("example", self.secret, sync_id=sync_id, sync_secret=secret,
                              clock=lambda: self.now, http=self.http)
            self.a = Accounts(self.catalog, clock=lambda: self.now, github=gh)
            self.assertIs(self.a.session("")["githubSyncAvailable"], False)
            with self.assertRaises(DiscoveryError) as disabled:
                self.start_with_sync()
            self.assertEqual(disabled.exception.code, "github_sync_unavailable")
            who = self.auth()
            self.assertFalse(who[0]["github"]["syncAvailable"])
            self.assertFalse(who[0]["github"]["connected"])
            self.http.request.reset_mock()
            with self.assertRaises(DiscoveryError) as caught:
                self.sync_start(who)
            self.assertEqual(caught.exception.code, "github_sync_unavailable")
            self.http.request.assert_not_called()

    def test_sync_requires_explicit_request_and_current_linked_account(self):
        linked = self.auth()
        credentials = {"username": "new_user", "contact": "new@example.org", "password": self.password}
        local = self.a.post("register", credentials, "", "", "local")
        self.http.request.reset_mock()
        for session, context in (("", ""), (linked[1], ""), (linked[1], local[0]["context"]),
                                 (local[1], local[0]["context"])):
            with self.assertRaises(DiscoveryError):
                self.a.begin_github({"sync": True}, session, context, "local")
        for value in ("true", 1):
            with self.assertRaises(DiscoveryError):
                self.a.begin_github({"sync": value}, linked[1], linked[0]["context"], "local")
        self.http.request.assert_not_called()

    @requires_crypto
    def test_sync_flow_bound_to_session_proof_and_one_use(self):
        who = self.auth()
        other = self.auth(456)
        data, cookie, proof = self.sync_start(who)
        self.http.request.reset_mock()
        for session, nonce in (("", proof), (cookie, ""), (other[1], proof)):
            with self.assertRaises(DiscoveryError) as caught:
                self.a.finish_github(data, session, nonce)
            self.assertEqual(caught.exception.code, "github_flow_expired")
        self.http.request.assert_not_called()
        self.sync_responses()
        state, issued = self.a.finish_github(data, cookie, proof)
        self.assertIsNone(issued)
        self.assertTrue(state["github"]["connected"])
        with self.assertRaises(DiscoveryError) as replay:
            self.a.finish_github(data, cookie, proof)
        self.assertEqual(replay.exception.code, "github_flow_expired")
        self.assertEqual(self.http.request.call_count, 2)
        self.assertFalse(self.a.session(other[1])["github"]["connected"])
        args = self.sync_start(other)
        self.now += FLOW_TTL
        with self.assertRaises(DiscoveryError) as expired:
            self.a.finish_github(*args)
        self.assertEqual(expired.exception.code, "github_flow_expired")
        self.assertEqual(self.http.request.call_count, 2)

    @requires_crypto
    def test_sync_refuses_other_accounts_and_unexpected_scopes(self):
        who = self.auth()
        for uid, scope, code in ((456, "public_repo", "github_sync_mismatch"),
                                 (345, None, "github_sync_scope"),
                                 (345, "", "github_sync_scope"), (345, "repo", "github_sync_scope"),
                                 (345, "public_repo,user", "github_sync_scope")):
            with self.subTest(uid=uid, scope=scope):
                args = self.sync_start(who)
                self.sync_responses(uid, scope)
                with self.assertRaises(DiscoveryError) as caught:
                    self.a.finish_github(*args)
                self.assertEqual(caught.exception.code, code)
                self.assertNotIn(self.sync_access, str(caught.exception))
                self.assertEqual(self.a.session(who[1]), who[0])
                self.assertFalse(self.grants())
                with self.assertRaises(DiscoveryError) as replay:
                    self.a.finish_github(*args)
                self.assertEqual(replay.exception.code, "github_flow_expired")

    @requires_crypto
    def test_disconnect_only_clears_current_grant_and_can_reconnect(self):
        who = self.connect(self.auth())
        other = self.connect(self.auth())
        self.action(who, "favorite", project="cat", saved=True)
        self.http.request.reset_mock()
        with self.assertRaises(DiscoveryError):
            self.action((other[0], who[1]), "github/disconnect")
        self.assertTrue(self.a.session(who[1])["github"]["connected"])
        for _ in range(2):
            state, issued = self.action(who, "github/disconnect")
            self.assertIsNone(issued)
            self.assertEqual(state["context"], who[0]["context"])
            self.assertFalse(state["github"]["connected"])
            self.assertEqual(state["favorites"], ["cat"])
        self.assertTrue(self.a.session(other[1])["github"]["connected"])
        self.assertEqual(len(self.grants()), 1)
        self.restart()
        self.assertFalse(self.a.session(who[1])["github"]["connected"])
        self.assertTrue(self.a.session(other[1])["github"]["connected"])
        self.assertEqual(self.action(who)[0]["sync"], "expired")
        self.http.request.assert_not_called()
        reconnected = self.connect(who)
        self.assertEqual(reconnected[0]["github"]["synced"], [])

    @requires_crypto
    def test_disconnect_cancels_pending_and_in_flight_sync_callbacks(self):
        who = self.auth()
        pending = self.sync_start(who)
        self.http.request.reset_mock()
        self.action(who, "github/disconnect")
        with self.assertRaises(DiscoveryError) as caught:
            self.a.finish_github(*pending)
        self.assertEqual(caught.exception.code, "github_flow_expired")
        self.http.request.assert_not_called()

        def reply(url, **kwargs):
            if url == API + "/user":
                self.action(who, "github/disconnect")
                return response(200, id=345, login="octocat")
            return response(200, access_token=self.sync_access, scope="public_repo")

        self.http.request.side_effect = reply
        with self.assertRaises(DiscoveryError) as caught:
            self.a.finish_github(*self.sync_start(who))
        self.assertEqual(caught.exception.code, "github_flow_expired")
        self.assertEqual(self.http.request.call_count, 2)
        self.assertEqual(self.a.session(who[1]), who[0])
        self.assertFalse(self.grants())

    def publish_gitsteam(self):
        project = "gh-repo-1498647252"
        self.catalog.store.upsert_result(
            {"id": project, "discoveredAt": "2026-12-16"},
            {"fullName": "jordanxjason08-ironman/GitSteam"}, {"decision": "published"})
        self.catalog.store.publish(project)
        return project

    def reminder(self, who):
        self.publish_gitsteam()
        with self.a._db(write=True) as db:
            db.execute("UPDATE star_invites SET last_seen=NULL")
            db.execute("INSERT INTO star_reminders(member) SELECT member FROM github_links WHERE github_id=345")
        state, cookie = self.action(who, "star-invite", githubReminder=True)
        self.assertIsNone(cookie)
        self.assertNotIn("reminderReceipt", self.a.session(who[1]))
        return state["reminderReceipt"]

    def test_reminder_receipt_rejects_wrong_session_unknown_events_and_late_reports(self):
        who = self.auth()
        receipt = self.reminder(who)
        other_session = self.auth()
        other = self.auth(uid=346)
        for person, evidence in [(who, "0" * 64), (other, receipt), (other_session, receipt)]:
            with self.assertRaises(DiscoveryError) as error:
                self.action(person, "star-event", receipt=evidence, event="shown")
            self.assertEqual((error.exception.status, error.exception.field), (403, "receipt"))
        with self.assertRaises(DiscoveryError) as error:
            self.action(who, "star-event", receipt=receipt, event="starred")
        self.assertEqual((error.exception.field, error.exception.code), ("event", "invalid_reminder_event"))
        with self.assertRaises(DiscoveryError):
            self.action(who, "star-event", receipt=receipt, event="shown", member=100)
        with self.assertRaises(DiscoveryError):
            self.a.post("star-event", {"receipt":receipt, "event":"shown"}, "", "", "local")
        self.now += DAY + 1
        with self.assertRaises(DiscoveryError) as error:
            self.action(who, "star-event", receipt=receipt, event="clicked")
        self.assertEqual(error.exception.status, 403)
        self.assertEqual(self.a.reminder_report()["unconfirmed"], 1)

    def test_reminder_observations_deduplicate_and_match_only_post_display_github_activity(self):
        who = self.auth()
        receipt = self.reminder(who)
        self.assertIsNone(self.a.reminder_since())
        self.assertEqual(self.a.confirm_reminders({345:self.now+1}, self.now+2), 0)
        self.assertEqual(self.a.reminder_report()["shown"], 0)
        self.now += 10
        def send(event):
            return self.action(who, "star-event", receipt=receipt, event=event)
        self.assertEqual(send("clicked"), ({"recorded": True}, None))
        first = self.now
        self.now += 5
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertTrue(all(list(pool.map(send, ["clicked","shown"]*4))))
        self.action(who, "favorite", project="gh-repo-1498647252", saved=True)
        self.restart()
        self.assertEqual(self.a.reminder_since(), first)
        self.assertEqual(self.a.confirm_reminders({345:first-1, 999:self.now}, self.now), 0)
        self.assertEqual(self.a.confirm_reminders({345:first}, self.now), 0)
        self.assertEqual(self.a.confirm_reminders({345:self.now+2}, self.now), 0)
        with self.a._db(write=True) as db:
            db.execute("UPDATE github_links SET github_id=999 WHERE github_id=345")
        self.assertEqual(self.a.confirm_reminders({999:self.now}, self.now), 0)
        with self.a._db(write=True) as db:
            db.execute("UPDATE github_links SET github_id=345 WHERE github_id=999")
        self.assertEqual(self.a.confirm_reminders({345:first+1}, self.now), 1)
        self.assertEqual(self.a.confirm_reminders({345:first+2}, self.now), 0)
        self.assertIsNone(self.a.reminder_since())
        report = self.a.reminder_report()
        self.assertTrue(report.pop("checkedAt").endswith("+08:00"))
        self.assertEqual(report, dict(total=1, shown=1, clicked=1, starred=1, unconfirmed=0,
                                      skipped=0, pending=0, delayed=False))
        self.assertFalse(self.action(who, "star-invite", githubReminder=True)[0]["starInvite"])

    @requires_crypto
    def test_invitation_only_stars_github_even_with_concurrent_clicks_and_regular_save_still_works(self):
        project = self.publish_gitsteam()
        who = self.login_with_sync()
        self.assertTrue(self.action(who, "star-invite", afterSync=True)[0]["starInvite"])
        self.http.request.reset_mock()
        self.http.request.side_effect = [response(404), response(204), response(204)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.action(who, "github/support")[0], range(2)))
        for result in results:
            self.assertEqual((result["sync"], result["favorites"], result["github"]["synced"]), ("synced", [], []))
        calls = self.http.request.call_args_list
        self.assertEqual([c.kwargs["method"] for c in calls], ["GET", "PUT", "GET"])
        for call in calls:
            self.assertEqual(call.args[0].lower(), API + "/user/starred/jordanxjason08-ironman/gitsteam")
        self.restart()
        self.assertEqual(self.a.session(who[1])["favorites"], [])
        with self.a._db() as db:
            for table in ("favorites", "github_sent", "star_members"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0, table)
        self.assertFalse(self.action(who, "star-invite")[0]["starInvite"])
        # Saving from a card still adds GitSteam locally, even after GitHub already has the Star.
        self.http.request.side_effect = [response(204)]
        saved = self.action(who, project=project)[0]
        self.assertEqual(saved["favorites"], [project])
        self.assertEqual(saved["github"]["synced"], [project])

    @requires_crypto
    def test_support_cannot_target_a_different_repo_or_write_without_authorization(self):
        who = self.connect(self.auth())
        self.http.request.reset_mock()
        with self.assertRaisesRegex(DiscoveryError, "不在公开目录"):
            self.action(who, "github/support")
        self.publish_gitsteam()
        for data in ({"project": "cat"}, {"saved": True}, {"repo": "studio/dog"}):
            with self.assertRaisesRegex(DiscoveryError, "不支持"):
                self.action(who, "github/support", **data)
        with patch.object(self.a, "repository", return_value="studio/dog"):
            with self.assertRaisesRegex(DiscoveryError, "不在公开目录"):
                self.action(who, "github/support")
        for token, context in (("", ""), (who[1], ""), (who[1], "other")):
            with self.assertRaisesRegex(DiscoveryError, "登录已过期"):
                self.a.post("github/support", {}, token, context, "local")
        self.action(who, "github/disconnect")
        result = self.action(who, "github/support")[0]
        self.assertEqual((result["sync"], result["favorites"]), ("expired", []))
        self.http.request.assert_not_called()

    @requires_crypto
    def test_support_failed_or_uncertain_never_falls_back_to_local_favorites(self):
        self.publish_gitsteam()
        who = self.connect(self.auth())
        self.action(who, "favorite", project="dog", saved=True)
        for replies, expected in (([response(403)], "blocked"),
                                  ([response(404), response(502), response(502)], "unknown"),
                                  ([response(401)], "expired")):
            self.http.request.side_effect = replies
            result = self.action(who, "github/support")[0]
            self.assertEqual((result["sync"], result["favorites"]), (expected, ["dog"]))
            self.assertEqual(self.a.session(who[1])["favorites"], ["dog"])

    @requires_crypto
    def test_support_preserves_existing_favorite_and_records_only_new_github_stars(self):
        who = self.connect(self.auth())
        receipt = self.reminder(who)
        self.action(who, "star-event", receipt=receipt, event="shown")
        project = "gh-repo-1498647252"
        self.action(who, "favorite", project=project, saved=True)
        self.http.request.side_effect = [response(204), response(404), response(204)]
        for count in (0, 1):
            result = self.action(who, "github/support")[0]
            self.assertEqual((result["sync"], result["favorites"]), ("synced", [project]))
            self.assertEqual(result["github"]["synced"], [project])
            self.assertEqual(self.a.reminder_report()["starred"], count)

    @requires_crypto
    def test_sync_confirmation_requires_new_gitsteam_star_after_visible_reminder(self):
        who = self.connect(self.auth())
        receipt = self.reminder(who)
        self.action(who, "star-event", receipt=receipt, event="shown")
        project = "gh-repo-1498647252"
        self.http.request.side_effect = [response(404), response(204), response(204)]
        self.assertEqual(self.action(who, project="cat")[0]["sync"], "synced")
        self.assertEqual(self.action(who, project=project)[0]["sync"], "synced")
        self.assertEqual(self.a.reminder_report()["starred"], 0)
        self.action(who, "favorite", project=project, saved=False)
        self.http.request.side_effect = [response(404), response(204)]
        self.assertEqual(self.action(who, project=project)[0]["sync"], "synced")
        self.assertEqual(self.a.reminder_report()["starred"], 1)
        self.action(who, "favorite", project=project, saved=False)
        self.assertEqual(self.a.reminder_report()["starred"], 1)

    def test_usage_claim_requires_previous_invite_and_is_once_per_member_across_sessions(self):
        self.publish_gitsteam()
        first = self.auth()
        second = self.auth()
        self.http.request.reset_mock()
        self.assertFalse(self.action(first, "star-usage")[0]["starInvite"])
        self.now += 3600
        self.assertTrue(self.action(first, "star-invite", githubReminder=True)[0]["starInvite"])
        visit = self.action(second, "star-invite", githubReminder=True)[0]
        self.assertTrue(visit["usageInvite"])
        self.assertFalse(visit["starInvite"])
        for action in ("star-usage", "star-intent"):
            for token, context in (("", ""), (first[1], ""), (first[1], second[0]["context"])):
                with self.assertRaisesRegex(DiscoveryError, "登录已过期"):
                    self.a.post(action, {}, token, context, "local")
            with self.assertRaisesRegex(DiscoveryError, "不支持"):
                self.action(first, action, project="cat")
        with patch.object(self.a, "repository", return_value="studio/dog"):
            self.assertFalse(self.action(first, "star-usage")[0]["starInvite"])

        def claim(who):
            return self.action(who, "star-usage")[0]["starInvite"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(claim, [first, second] * 2)), 1)
        self.restart()
        self.assertFalse(claim(second))
        self.assertNotIn("usageInvite", self.action(first, "star-invite", githubReminder=True)[0])
        self.assertEqual(self.a.session(first[1])["favorites"], [])
        self.assertEqual(self.a.reminder_report()["total"], 0)
        self.http.request.assert_not_called()

    def test_usage_rechecks_old_accounts_known_choices_stars_and_signup_type(self):
        project = self.publish_gitsteam()
        owner, saved, external, opened, clicked, starred, pending, old = [self.auth(i) for i in range(100, 108)]
        local = self.register_local()
        linked = self.auth(108, session=local[1], context=local[0]["context"], data={"password": self.password})
        self.a.owner_github_id = "100"
        self.http.request.reset_mock()
        with self.a._db(write=True) as db:
            db.execute("UPDATE star_invites SET last_seen=NULL")
            db.execute("INSERT INTO star_reminders SELECT member, ? FROM github_links WHERE github_id IN (104,105)",
                       (self.now,))
            db.execute("INSERT INTO star_reminders(member) SELECT member FROM github_links WHERE github_id=106")
            db.execute("""INSERT INTO star_reminder_results(member,shown,clicked,starred)
                          SELECT member, ?, CASE WHEN github_id=104 THEN ? END, CASE WHEN github_id=105 THEN ? END
                          FROM github_links WHERE github_id IN (104,105)""", (self.now,) * 3)
        self.a._repo_stars = (self.now, frozenset([102]))
        self.action(saved, "favorite", project=project, saved=True)
        self.action(opened, "star-intent")
        for who in (owner, saved, external, opened, clicked, starred, pending, linked):
            self.assertFalse(self.action(who, "star-usage")[0]["starInvite"])
        self.assertTrue(self.action(old, "star-usage")[0]["starInvite"])
        self.assertTrue(self.action(pending, "star-invite", githubReminder=True)[0]["githubReminder"])
        self.assertEqual(self.a.session(opened[1])["favorites"], [])
        self.http.request.assert_not_called()

    @requires_crypto
    def test_initial_consent_closes_usage_invite_even_if_github_declines(self):
        self.publish_gitsteam()
        who = self.login_with_sync()
        self.assertTrue(self.action(who, "star-invite", afterSync=True)[0]["starInvite"])
        self.http.request.side_effect = [response(403)]
        self.assertEqual(self.action(who, "github/support")[0]["sync"], "blocked")
        self.restart()
        self.assertFalse(self.action(who, "star-usage")[0]["starInvite"])
        self.assertEqual(self.a.session(who[1])["favorites"], [])

    def test_github_reminder_is_opt_in_once_across_tabs_excludes_owner_and_later_stars(self):
        project = "gh-repo-1498647252"
        self.catalog.store.upsert_result(
            {"id": project, "discoveredAt": "2026-12-16"},
            {"fullName": "jordanxjason08-ironman/GitSteam"}, {"decision": "published"})
        self.catalog.store.publish("gh-repo-1498647252")
        user, owner, starred, other = [self.auth(uid=i) for i in range(100, 104)]
        self.a.owner_github_id = "101"
        self.action(user, "favorite", project=project, saved=True)
        self.action(starred, "favorite", project=project, saved=True)
        with self.a._db(write=True) as db:
            db.execute("UPDATE star_invites SET last_seen=NULL")
            db.execute("INSERT INTO star_reminders(member) SELECT member FROM github_links WHERE github_id<103")
            db.execute("INSERT INTO github_sent SELECT member,? FROM github_links WHERE github_id=102", (project,))
        self.http.request.reset_mock()

        def check(who):
            return self.action(who, "star-invite", githubReminder=True)[0]["starInvite"]

        self.assertFalse(self.action(user, "star-invite")[0]["starInvite"])
        for who in (owner, starred, other):
            self.assertFalse(check(who))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            self.assertEqual(sum(executor.map(check, [user] * 4)), 1)
        self.restart()
        self.assertFalse(check(user))
        report = self.a.reminder_report()
        self.assertEqual([report[k] for k in ("total", "pending", "unconfirmed", "skipped", "shown", "starred")],
                         [3, 1, 1, 1, 0, 0])
        self.http.request.assert_not_called()

    @requires_crypto
    def test_star_invite_only_shortcuts_wait_for_active_sync_in_same_session(self):
        self.publish_gitsteam()
        plain = self.auth()
        linked = self.connect(self.auth())
        disconnected = self.connect(self.auth())
        self.action(disconnected, "github/disconnect")
        self.http.request.reset_mock()
        for who in (plain, disconnected):
            self.assertFalse(self.action(who, "star-invite", afterSync=True)[0]["starInvite"])
        self.assertFalse(self.action(linked, "star-invite")[0]["starInvite"])
        invited, cookie = self.action(linked, "star-invite", afterSync=True)
        self.assertIsNone(cookie)
        self.assertEqual(invited, dict(linked[0], starInvite=True, starInviteDone=True))
        self.assertFalse(self.action(linked, "star-invite", afterSync=True)[0]["starInvite"])
        self.assertTrue(self.action(plain, "star-invite")[0]["starInviteDone"])
        self.http.request.assert_not_called()

    def test_hourly_github_links_and_local_receipts_survive_disconnect_unlink_and_restart(self):
        # A GitHub Star attempt still creates one local Star when no sync grant is available.
        local = self.register_local()
        direct = self.auth()
        self.auth(login="renamed")
        self.now += 3600
        linked = self.auth(789, "creator", session=local[1], context=local[0]["context"],
                           data={"password": self.password})
        for _ in range(2):
            self.assertEqual(self.action(direct)[0]["sync"], "expired")
        self.action(linked, "github/disconnect")
        self.now += 3600
        self.action(linked, "github/unlink", password=self.password)
        self.action(direct, "favorite", project="cat", saved=False)
        self.now += 3600
        disabled = Accounts(self.catalog, clock=lambda: self.now)
        totals, _, history = disabled.counts("2000-01-01", "2100-01-01", timeline=True)
        rows = list(history["hours"].values())
        self.assertEqual([r["githubLinked"] for r in rows], [1, 2, 1, 1])
        self.assertEqual([r["registrations"] for r in rows], [2, 0, 0, 0])
        self.assertEqual([r["newStars"] for r in rows], [0, 1, 0, 0])
        self.assertEqual([r["stars"] for r in rows], [0, 1, 0, 0])
        self.assertEqual([r["starredMembers"] for r in rows], [0, 1, 1, 1])
        for key in ("members", "stars", "starredMembers", "githubLinked"):
            self.assertEqual(rows[-1][key], totals[key])

    def test_optional_provider_disabled_preserves_legacy_account_and_stars(self):
        local = Accounts(self.catalog, clock=lambda: self.now)
        self.assertEqual(local.session(""), {"user": None, "favorites": []})
        with self.assertRaisesRegex(DiscoveryError, "暂未启用"):
            local.begin_github({}, "", "", "test")
        credentials = {"username": "test_fan", "contact": "fan@example.org", "password": self.password}
        state, cookie = local.post("register", credentials, "", "", "local")
        with self.assertRaisesRegex(DiscoveryError, "暂未启用"):
            local.post("github/star", {"project":"cat"}, cookie, state["context"], "local")
        local.post("favorite", {"project":"cat","saved":True}, cookie, state["context"], "local")
        self.assertEqual(local.session(cookie)["favorites"], ["cat"])
        self.assertEqual(self.a.session(cookie)["favorites"], ["cat"])
        self.http.request.assert_not_called()

    def legacy_account(self, name="Legacy"):
        salt, cookie = secrets.token_bytes(16), secrets.token_urlsafe(32)
        verifier = hashlib.pbkdf2_hmac("sha256", self.password.encode(), salt, 600000)
        with self.a._db(write=True) as db:
            uid = db.execute("INSERT INTO members(name,salt,verifier,rounds) VALUES(?,?,?,600000)",
                             (name, salt, verifier)).lastrowid
            db.execute("INSERT INTO registrations VALUES(?, '2023-10-01')", (uid,))
            db.execute("INSERT INTO favorites VALUES(?, 'cat')", (uid,))
            db.execute("INSERT INTO migration_prompts VALUES(?,?,?)",
                       (hashlib.sha256(cookie.encode()).hexdigest(), uid, self.now + DAY))
        data = {"legacy": True, "username": name.lower(), "password": self.password}
        if self.gh.sync_available:
            data["withStarSync"] = True
        return data, cookie, uid, verifier

    def test_legacy_github_only_login_preserves_member_and_protects_last_sign_in_method(self):
        self.gh.sync_available = False
        data, old, uid, verifier = self.legacy_account()
        self.assertEqual(self.a.session(old), dict(self.a.session(""), needsContact=True))
        who = self.auth(session=old, data=data)
        state, cookie = who
        self.assert_exchange("example", self.secret, self.access, state)
        self.assertEqual((state["user"], state["favorites"]), ("Legacy", ["cat"]))
        self.assertTrue(state["github"]["only"] and state["github"]["legacy"])
        self.assertFalse(state["github"]["connected"])
        self.assertEqual(self.a.session(old), self.a.session(""))
        self.assertNotEqual(cookie, old)
        with self.a._db() as db:
            row = db.execute("SELECT * FROM members").fetchall()
            self.assertEqual([(r["id"], r["name"], r["verifier"]) for r in row], [(uid, "Legacy", verifier)])
            self.assertEqual(db.execute("SELECT day FROM registrations").fetchone()[0], "2023-10-01")
            self.assertEqual(db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()[0], 345)
        with self.assertRaises(DiscoveryError) as denied:
            self.action(who, "github/unlink", password=self.password)
        self.assertEqual(denied.exception.code, "github_unlink_required_login")
        with self.assertRaises(DiscoveryError):
            self.action(who, "password", password=self.password, newPassword=secrets.token_urlsafe(20))
        self.action(who, "logout")
        self.restart()
        again = self.auth(login="renamed")
        self.assertEqual(again[0]["accountKey"], state["accountKey"])
        self.assertEqual(again[0]["favorites"], ["cat"])
        self.assertEqual(again[0]["user"], "Legacy")
        with self.assertRaises(DiscoveryError) as reused:
            self.a.post("migrate", dict(username="Legacy", password=self.password, contact="new@example.org"),
                        "", "", "local")
        self.assertEqual(reused.exception.code, "invalid_credentials")

    @requires_crypto
    def test_legacy_guests_have_independent_proofs_and_explicit_sync_without_automatic_star(self):
        first, _, _, _ = self.legacy_account()
        second, _, _, _ = self.legacy_account("Other")
        args = self.start(data=first)
        first_challenge = self.challenge
        other = self.start(data=second)
        self.assertNotIn(self.password, repr(self.gh.flows))
        for bad in ((args[0], "", other[2]), (args[0], "switched", args[2])):
            with self.assertRaises(DiscoveryError):
                self.a.finish_github(*bad)
        self.http.request.assert_not_called()
        for request, uid, name, challenge in ((args, 345, "Legacy", first_challenge),
                                                (other, 678, "Other", self.challenge)):
            self.challenge = challenge
            self.http.request.reset_mock()
            self.sync_responses(uid)
            state, cookie = self.a.finish_github(*request)
            self.assert_exchange("sync", self.sync_secret, self.sync_access, state)
            self.assertEqual(self.a.session(cookie), state)
            self.assertEqual((state["user"], state["favorites"]), (name, ["cat"]))
            self.assertEqual(state["github"]["syncUntil"], self.now + 90 * DAY)
            self.assertEqual(state["github"]["synced"], [])
            with self.assertRaises(DiscoveryError):
                self.a.finish_github(*request)
        self.assertEqual(len(self.grants()), 2)

    def test_legacy_github_rejects_missing_or_ineligible_credentials_and_shares_migration_limit(self):
        data, old, uid, _ = self.legacy_account()
        for bad in (dict(data, sync=True), dict(data, legacy=1), dict(data, contact="new@example.org")):
            with self.assertRaises(DiscoveryError) as invalid:
                self.start(old, data=bad)
            self.assertEqual(invalid.exception.code, "unexpected_fields")
        for field, value, reason in (("username", "@1", "invalid_name"), ("password", "", "invalid_password")):
            with self.assertRaises(DiscoveryError) as invalid:
                self.start(old, data=dict(data, **{field: value}))
            self.assertEqual((invalid.exception.code, invalid.exception.field), (reason, field))
            self.assertIn("原", invalid.exception.message)
        errors = []
        for attempt in (dict(data, username="Missing"), dict(data, password="wrong")):
            with self.assertRaises(DiscoveryError) as caught:
                self.start(old, data=attempt)
            errors.append(caught.exception.as_dict("same-request"))
        with self.a._db(write=True) as db:
            db.execute("INSERT INTO github_links VALUES(?, 123, 'existing')", (uid,))
        with self.assertRaises(DiscoveryError) as linked:
            self.start(old, data=data)
        self.assertEqual(errors[0], errors[1])
        self.assertEqual(errors[0], linked.exception.as_dict("same-request"))
        self.assertEqual(errors[0]["code"], "invalid_credentials")
        with self.a._db(write=True) as db:
            db.execute("DELETE FROM github_links")
        for _ in range(6):
            with self.assertRaises(DiscoveryError):
                self.start(data=dict(data, password="wrong"))
        with self.assertRaises(DiscoveryError) as limited:
            self.a.post("migrate", dict(username="LEGACY", contact="new@example.org", password=self.password),
                        "", "", "different-address")
        self.assertEqual(limited.exception.status, 429)
        self.http.request.assert_not_called()
        self.assertFalse(self.gh.flows)

    def test_legacy_github_callback_rechecks_password_version_and_contact_before_linking(self):
        self.gh.sync_available = False
        data, old, uid, _ = self.legacy_account()
        args = self.start(old, data=data)
        with self.a._db(write=True) as db:
            db.execute("UPDATE members SET rounds=rounds+1 WHERE id=?", (uid,))
        self.sync_responses()
        with self.assertRaises(DiscoveryError) as stale:
            self.a.finish_github(*args)
        self.assertEqual(stale.exception.code, "github_flow_expired")
        with self.a._db(write=True) as db:
            db.execute("UPDATE members SET rounds=rounds-1 WHERE id=?", (uid,))
        args = self.start(old, data=data)
        credentials = dict(username="Legacy", password=self.password, contact="new@example.org")
        local = self.a.post("migrate", credentials, old, "", "local")
        with self.assertRaises(DiscoveryError):
            self.a.finish_github(*args)
        self.assertEqual(self.a.session(local[1]), local[0])
        self.assertNotIn("github", local[0])
        with self.assertRaises(DiscoveryError) as reused:
            self.start(data=data)
        self.assertEqual(reused.exception.code, "invalid_credentials")
        self.assertEqual(self.a.counts("2000-01-01", "2100-01-01")[0]["githubLinked"], 0)

    @requires_crypto
    def test_legacy_github_grant_failure_rolls_back_member_link_session_and_prompt(self):
        data, old, _, _ = self.legacy_account()
        args = self.start(old, data=data)
        self.sync_responses()
        failure = DiscoveryError("github_sync_unavailable", "无法保存同步授权", "请重试")
        with patch("backend.star_grants.seal", side_effect=failure), self.assertRaises(DiscoveryError) as caught:
            self.a.finish_github(*args)
        self.assertEqual(caught.exception.code, "github_sync_unavailable")
        self.assertTrue(self.a.session(old)["needsContact"])
        with self.a._db() as db:
            for table in ("login_ids", "github_links", "sessions", "github_grants"):
                self.assertEqual(db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM favorites").fetchone()[0], 1)

    def test_legacy_github_rejects_link_created_during_authorization(self):
        self.gh.sync_available = False
        data, old, uid, _ = self.legacy_account()
        args = self.start(old, data=data)
        with self.a._db(write=True) as db:
            db.execute("INSERT INTO github_links VALUES(?, 789, 'other')", (uid,))
        self.sync_responses()
        with self.assertRaises(DiscoveryError) as stale:
            self.a.finish_github(*args)
        self.assertEqual(stale.exception.code, "github_flow_expired")
        with self.a._db() as db:
            self.assertEqual(db.execute("SELECT github_id FROM github_links").fetchone()[0], 789)
            self.assertEqual(db.execute("SELECT count(*) FROM login_ids").fetchone()[0], 0)

    def test_legacy_github_conflict_does_not_create_merge_or_overwrite_account(self):
        self.gh.sync_available = False
        data, old, _, _ = self.legacy_account()
        other = self.auth()
        for context in ("", other[0]["context"]):
            with self.assertRaises(DiscoveryError):
                self.start(other[1], context, data)
        with self.assertRaises(DiscoveryError) as conflict:
            self.auth(session=old, data=data)
        self.assertEqual(conflict.exception.code, "github_conflict")
        self.assertEqual(self.a.session(other[1]), other[0])
        self.assertTrue(self.a.session(old)["needsContact"])
        with self.a._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM login_ids").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM members").fetchone()[0], 2)

    def test_legacy_github_marker_mismatch_fails_closed(self):
        self.gh.sync_available = False
        data, _, _, _ = self.legacy_account()
        state, token = self.auth(data=data)
        with self.a._db(write=True) as db:
            db.execute("UPDATE github_links SET github_id=456")
        self.assertIsNone(self.a.session(token)["user"])
        with self.assertRaises(DiscoveryError):
            self.action((state, token), "favorite", project="cat", saved=False)
        with self.assertRaises(DiscoveryError):
            self.auth(uid=456)

    def test_linked_legacy_password_account_must_finish_migration_first(self):
        with self.a._db(write=True) as db:
            uid = db.execute("INSERT INTO members(name,salt,verifier,rounds) VALUES(?,?,?,?)",
                             ("legacy", secrets.token_bytes(16), secrets.token_bytes(32), 600000)).lastrowid
            db.execute("INSERT INTO github_links VALUES(?,?,?)", (uid, 345, "octocat"))
        with self.assertRaises(DiscoveryError) as caught:
            self.auth()
        self.assertEqual(caught.exception.code, "github_migrate")
        self.assertIn("用户名", caught.exception.action)
        with self.a._db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM sessions").fetchone()[0], 0)

    def test_local_link_requires_password_does_not_import_or_merge_and_can_unlink(self):
        credentials = {"username": "octocat", "contact": "octocat@example.org", "password": self.password}
        local = self.a.post("register", credentials, "", "", "local")
        self.action(local, "favorite", project="cat", saved=True)
        other = self.auth()
        self.assertEqual(other[0]["favorites"], [])
        self.assertEqual(self.a.counts("2000-01-01", "2000-01-01")[0]["githubLinked"], 1)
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
        self.assertFalse(linked[0]["github"]["connected"])
        self.assertTrue(all("/starred/" not in c.args[0] for c in self.http.request.call_args_list))
        if star_grants.AESGCM is not None:
            self.connect(linked, uid=789)
            self.action(linked, "github/disconnect")
        self.action(other, "logout")
        # Links outlive both the session and the optional provider configuration.
        disabled = Accounts(self.catalog, clock=lambda: self.now)
        self.assertEqual(disabled.counts("2000-01-01", "2000-01-01")[0]["githubLinked"], 2)
        detached = self.action(linked, "github/unlink", password=self.password)
        self.assertEqual(self.a.counts("1970-01-01", "2100-01-01")[0]["githubLinked"], 1)
        self.assertFalse(self.grants())
        self.assertNotIn("github", detached[0])
        self.assertEqual(detached[0]["favorites"], ["cat"])
        self.assertIsNone(self.a.session(linked[1])["user"])
        self.assertNotEqual(self.auth(789)[0]["user"], "octocat")

    @requires_crypto
    def test_only_published_project_explicit_star_and_no_unstar(self):
        who = self.connect(self.auth())
        self.http.request.reset_mock()
        self.http.request.side_effect = [response(404), response(204)]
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
        self.assertEqual(self.http.request.call_count, 2)
        check, write = self.http.request.call_args_list
        for call, method in ((check, "GET"), (write, "PUT")):
            self.assertEqual(call.args, (API + "/user/starred/studio/cat",))
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + self.sync_access)
            self.assertEqual(call.kwargs["method"], method)
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertEqual(call.kwargs["retries"], 0)
        self.assertEqual(write.kwargs["headers"]["Content-Length"], "0")

    @requires_crypto
    def test_already_starred_only_reads_once(self):
        who = self.connect(self.auth())
        self.http.request.reset_mock()
        self.restart()
        self.http.request.side_effect = [response(204)]
        for _ in range(2):
            result = self.action(who)[0]
            self.assertEqual(result["sync"], "synced")
            self.assertEqual(result["favorites"], ["cat"])
            self.assertEqual(result["github"]["synced"], ["cat"])
        self.http.request.assert_called_once()
        self.assertEqual(self.http.request.call_args.kwargs["method"], "GET")
        self.assertEqual(self.http.request.call_args.kwargs["headers"]["Authorization"], "Bearer " + self.sync_access)

    @requires_crypto
    def test_remote_failure_keeps_local_star_without_replaying(self):
        for step in ("GET", "PUT"):
            who = self.connect(self.auth())
            cases = [(403, "blocked"), (422, "blocked"), (429, "blocked"), (401, "expired")]
            if step == "GET":
                cases[:0] = [(503, "unknown"), (200, "unknown")]
            else:
                cases.insert(0, (404, "blocked"))
            for code, expected in cases:
                with self.subTest(step=step, code=code):
                    self.http.request.reset_mock()
                    replies = [response(404)] if step == "PUT" else []
                    replies.append(response(code, message=self.sync_access))
                    self.http.request.side_effect = replies
                    result = self.action(who)[0]
                    self.assertEqual(result["sync"], expected)
                    self.assertNotIn(self.sync_access, json.dumps(result))
                    self.assertEqual(result["favorites"], ["cat"])
                    self.assertEqual(result["github"]["synced"], [])
                    self.assertEqual(result["github"]["connected"], code != 401)
                    methods = [c.kwargs["method"] for c in self.http.request.call_args_list]
                    self.assertEqual(methods, ["GET", "PUT"] if step == "PUT" else ["GET"])
            self.assertFalse(self.a.session(who[1])["github"]["connected"])

    @requires_crypto
    def test_uncertain_write_checks_once_without_repeating_put(self):
        who = self.connect(self.auth())
        timeout = DiscoveryError("network_timeout", "timeout", "later")
        for failure, confirmation, expected in ((response(502), response(404), "unknown"),
                                                 (timeout, timeout, "unknown"),
                                                 (timeout, response(204), "synced")):
            self.http.request.reset_mock()
            self.http.request.side_effect = [response(404), failure, confirmation]
            result = self.action(who)[0]
            self.assertEqual(result["sync"], expected)
            self.assertEqual(result["favorites"], ["cat"])
            self.assertEqual(result["github"]["synced"], ["cat"] if expected == "synced" else [])
            self.assertEqual([c.kwargs["method"] for c in self.http.request.call_args_list],
                             ["GET", "PUT", "GET"])

    def github_client(self):
        server = make_server(self.catalog, port=0)
        server.accounts = self.a
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        def call(path, data=None, cookie="", site="same-origin", context=""):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            headers = {"Content-Type":"application/json","X-Atlas-Client":"web","Sec-Fetch-Site":site,
                       "Cookie":cookie,"X-Real-IP":"192.0.2.14","X-Forwarded-Proto":"https"}
            if context:
                headers["X-Atlas-Context"] = context
            if data is not None:
                headers["Origin"] = "http://127.0.0.1:%s" % server.server_port
            try:
                conn.request("POST" if data is not None else "GET", "/api/account/github/" + path,
                             body=json.dumps(data) if data is not None else None, headers=headers)
                r = conn.getresponse()
                return r.status, r.read(), r.getheader("Set-Cookie")
            finally:
                conn.close()
        return call

    @requires_crypto
    def test_login_with_sync_http_callback_requires_origin_proof_and_issues_new_session(self):
        call = self.github_client()
        request = {"withStarSync": True}
        self.assertEqual(call("start", request, site="cross-site")[0], 403)
        status, body, proof = call("start", request)
        self.assertEqual(status, 200)
        params = parse_qs(urlsplit(json.loads(body)["url"]).query)
        self.assertEqual(params["client_id"], ["sync"])
        self.assertEqual(params["scope"], ["public_repo"])
        data = {"state": params["state"][0], "code": "testCode"}
        nonce = proof.split(";")[0]
        self.assertEqual(call("finish", data, nonce, site="cross-site")[0], 403)
        self.assertEqual(call("finish", data)[0], 401)
        self.assertEqual(call("finish", dict(data, withStarSync=True), nonce)[0], 401)
        self.http.request.assert_not_called()
        self.assert_no_accounts()
        self.sync_responses()
        status, body, issued = call("finish", data, nonce)
        self.assertEqual(status, 200)
        row = self.a.registration_report(1)["records"][0]
        self.assertEqual((row["ip"], row["method"]), ("192.0.2.14", "github"))
        self.assertTrue(issued.startswith("__Host-atlas="))
        self.assertIn("Max-Age=7776000", issued)
        self.assertIn("Max-Age=600;", proof)
        self.assertIn("HttpOnly; SameSite=Strict; Secure", issued)
        session = issued.split(";")[0].split("=", 1)[1]
        self.assertEqual(self.a.session(session), json.loads(body))
        self.assertTrue(json.loads(body)["github"]["connected"])
        self.assertEqual(call("finish", data, nonce)[0], 401)
        self.assertEqual(self.http.request.call_count, 2)
        self.assertEqual(len(self.grants()), 1)

    def test_callback_inert_until_same_origin_cookie_post(self):
        call = self.github_client()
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
        info = self.a.registration_report(1)
        self.assertEqual(info["countries"], [{"country": "", "github": 1, "count": 1, "backfilled": 0, "linked": 1, "starred": None}])
        self.assertEqual(info["records"][0]["ip"], "192.0.2.14")
        self.assertNotIn(b"192.0.2.14", body)
        self.assertIn("__Host-atlas=", auth)
        self.assertFalse(json.loads(body)["github"]["connected"])
        self.assertNotIn(self.access.encode(), body)

        context, session = json.loads(body)["context"], auth.split(";")[0]
        status, body, proof = call("start", {"sync": True}, session, context=context)
        if star_grants.AESGCM is None:
            self.assertEqual(json.loads(body)["error"]["code"], "github_sync_unavailable")
            return
        self.assertEqual(status, 200)
        params = parse_qs(urlsplit(json.loads(body)["url"]).query)
        self.assertEqual(params["scope"], ["public_repo"])
        data = {"state": params["state"][0], "code": "syncCode"}
        self.http.request.reset_mock()
        self.assertEqual(call("finish", data, session)[0], 401)
        nonce = proof.split(";")[0]
        self.assertEqual(call("finish", data, nonce)[0], 401)
        self.http.request.assert_not_called()
        self.sync_responses(uid=99)
        status, body, issued = call("finish", data, session + "; " + nonce)
        self.assertEqual(status, 200)
        self.assertIsNone(issued)
        self.assertTrue(json.loads(body)["github"]["connected"])
        self.assertEqual(json.loads(body)["context"], context)
        self.assertNotIn(self.sync_access.encode(), body)
        self.assertEqual(self.http.request.call_count, 2)
        status, body, issued = call("disconnect", {}, session, context=context)
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["github"]["connected"])
        self.assertIsNone(issued)
