import concurrent.futures
import hashlib
import http.client
import json
import secrets
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backend.accounts import Accounts, DAY, LIFETIME, ROUNDS
from backend.config import Config
from backend.errors import DiscoveryError
from backend.httpd import make_server
from backend.service import DiscoveryService
from backend.traffic import BEIJING


class AccountFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "dist").mkdir()
        (root / "dist/projects.js").write_text('window.ATLAS_PROJECTS = [{"id":"cat","repo":"https://github.com/studio/cat"}];')
        self.catalog = DiscoveryService(Config(root))
        self.addCleanup(self.catalog.close)
        self.now = 1_700_000_000
        self.password = secrets.token_urlsafe(24)

    def open_accounts(self):
        return Accounts(self.catalog, clock=lambda: self.now)

    def credentials(self, name):
        return {"contact": name + "@example.org", "password": self.password}

    def registration(self, name, contact=None):
        return {"username": name, "contact": name + "@example.org" if contact is None else contact,
                "password": self.password}

    def register(self, name, contact=None):
        return self.accounts.post("register", self.registration(name, contact), "", "", "local")


class FeedbackTests(AccountFixture):
    def test_guest_replay_limit_and_stable_pagination(self):
        accounts = self.open_accounts()

        def submit(n):
            return accounts.post("feedback", {"requestKey": "%032x" % n, "message": " idea %d " % n},
                                 "", "", "local")

        with concurrent.futures.ThreadPoolExecutor(6) as workers:
            results = list(workers.map(submit, [1] * 6))
        self.assertEqual(results, [({"received": True}, None)] * 6)
        self.assertEqual(len(accounts.feedback_inbox()["items"]), 1)
        for n in range(2, 6):
            submit(n)
        with self.assertRaises(DiscoveryError) as error:
            submit(6)
        self.assertEqual(error.exception.status, 429)
        self.assertIn("10 分钟", error.exception.action)
        self.assertEqual(submit(1), results[0])
        for n in range(6, 22):
            self.now += 601
            submit(n)
        first = self.open_accounts().feedback_inbox()
        self.assertTrue(first["more"])
        self.assertEqual(len(first["items"]), 20)
        self.assertEqual(first["items"][0]["message"], "idea 21")
        submit(22)
        second = accounts.feedback_inbox(first["items"][-1]["id"])
        self.assertFalse(second["more"])
        self.assertEqual(second["items"], [dict(id=1, created=1700000000, message="idea 1", author=None, email=None, demo=False, replies=[])])

    def test_member_attribution_and_rejected_mutations(self):
        self.accounts = self.open_accounts()
        state, token = self.register("Reader")
        data = {"requestKey": secrets.token_hex(16), "message": "测试建议"}
        def send(payload, context=state["context"]):
            return self.accounts.post("feedback", payload, token, context, "local")

        for payload, context, code in [(data, "bad", "session_expired"),
                                        (dict(data, author="Other"), state["context"], "unexpected_fields")]:
            with self.assertRaises(DiscoveryError) as error:
                send(payload, context)
            self.assertEqual(error.exception.code, code)
        send(data)
        with self.assertRaises(DiscoveryError) as error:
            send(dict(data, message="different"))
        self.assertEqual(error.exception.code, "feedback_conflict")
        self.assertEqual(self.accounts.feedback_inbox()["items"], [
            dict(id=1, created=self.now, message="测试建议", author="Reader", email=None, demo=False, replies=[])])
        self.assertEqual(state, self.accounts.session(token))


    def test_email_verified_encrypted_and_replies_isolated(self):
        from backend import star_grants
        if not star_grants.AESGCM:
            self.skipTest("Optional cryptography dependency")
        self.accounts = self.open_accounts()
        one, token = self.register("Reader")
        two, other = self.register("Other")
        email = "reader@example.org"
        mine = lambda: self.accounts.my_feedback({}, token, one["context"], "")
        self.assertEqual(mine()["email"], email)
        data = dict(message="new idea", requestKey=secrets.token_hex(16))
        with self.assertRaises(DiscoveryError) as error:
            self.accounts.post("feedback", dict(data, email="other@example.org"), token, one["context"], "local")
        self.assertEqual(error.exception.field, "email")
        self.assertIn("登录邮箱", error.exception.action)
        self.accounts.post("feedback", dict(data, email=email), token, one["context"], "local")
        self.assertNotIn(email.encode(), self.accounts.path.read_bytes())
        item = self.accounts.feedback_inbox()["items"][0]
        self.assertEqual(item["email"], email)
        reply = dict(id=item["id"], message="thank you", requestKey=secrets.token_hex(16))
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results = list(pool.map(self.accounts.reply_feedback, [reply] * 4))
        self.assertEqual(mine()["items"][0]["replies"], [results[0]])
        with self.assertRaises(DiscoveryError) as error:
            self.accounts.reply_feedback(dict(reply, message="changed"))
        self.assertEqual(error.exception.code, "reply_conflict")
        self.assertFalse(self.accounts.my_feedback({}, other, two["context"], "")["items"])
        self.assertFalse(self.accounts.my_feedback({}, "", "", "guest")["items"])
        with self.assertRaises(DiscoveryError):
            self.accounts.my_feedback({}, other, one["context"], "")
        self.accounts.post("logout", {}, token, one["context"], "local")
        with self.assertRaises(DiscoveryError):
            mine()
        self.assertEqual(self.open_accounts().feedback_inbox()["items"][0]["email"], email)
        self.assertNotIn(email.encode(), self.accounts.path.read_bytes())


class AccountTimelineTests(AccountFixture):
    def test_beijing_midnight_restar_and_quiet_hours_survive_restart(self):
        self.now = int(datetime(2026, 12, 16, 23, 59, 30, tzinfo=BEIJING).timestamp())
        self.accounts = self.open_accounts()
        state, token = self.register("first")

        def favorite(saved):
            self.accounts.post("favorite", {"project": "cat", "saved": saved}, token, state["context"], "local")

        for saved in (True, True, False):
            favorite(saved)
        self.now += 30
        favorite(True)
        self.now += 7200
        self.accounts = self.open_accounts()
        self.register("second")
        first, last = "2026-12-16", "2026-12-17"
        totals, daily, history = self.accounts.counts(first, last, timeline=True)
        self.assertEqual((totals, daily), self.accounts.counts(first, last))
        self.assertEqual(daily, {first: 1, last: 1})
        self.assertEqual(history["startedAt"], "2026-12-16T23:59:30+08:00")
        hours = history["hours"]
        self.assertEqual(list(hours), [first + "T23", last + "T00", last + "T01", last + "T02"])
        base = dict(members=1, stars=0, starredMembers=1, githubLinked=0, newStars=1, registrations=1)
        self.assertEqual(hours[first + "T23"], base)
        self.assertEqual(hours[last + "T00"], dict(base, stars=1, registrations=0))
        self.assertEqual(hours[last + "T01"], dict(base, stars=1, registrations=0, newStars=0))
        self.assertEqual(hours[last + "T02"], dict(base, stars=1, members=2, newStars=0))
        self.assertEqual(self.accounts.counts(first, first, timeline=True)[2]["hours"], {first + "T23": base})
        self.assertFalse(self.accounts.counts("2026-12-15", "2026-12-15", timeline=True)[2]["hours"])
        self.now += 29 * DAY
        window = self.accounts.counts(last, "2027-01-15", timeline=True)[2]["hours"]
        self.assertEqual(len(window), 29 * 24 + 3)
        self.assertEqual(window["2027-01-15T02"], dict(base, stars=1, members=2, registrations=0, newStars=0))

    def test_native_sql_retries_rollback_and_cascades_do_not_corrupt_hourly_counts(self):
        accounts = Accounts(self.catalog)
        with sqlite3.connect(accounts.path) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("INSERT INTO members VALUES(1, 'Legacy', ?, ?, ?)", (secrets.token_bytes(16),
                       secrets.token_bytes(32), ROUNDS))
            for verb in ("INSERT", "INSERT OR IGNORE", "INSERT OR REPLACE"):
                db.execute(verb + " INTO registrations VALUES(1,date('now','+8 hours'))")
                db.execute(verb + " INTO favorites VALUES(1,'cat')")
            db.commit()
            db.execute("INSERT INTO favorites VALUES(1,'dog')")
            db.rollback()
            self.assertEqual(db.execute("SELECT SUM(newStars), SUM(registrations) FROM account_hours").fetchone(),
                             (1, 1))
            self.assertEqual(db.execute("SELECT stars,starredMembers FROM account_hours ORDER BY hour DESC LIMIT 1")
                             .fetchone(), (1, 1))
            db.execute("DELETE FROM members WHERE id=1")
            self.assertEqual(db.execute("SELECT members,stars,starredMembers FROM account_hours ORDER BY hour DESC LIMIT 1")
                             .fetchone(), (0, 0, 0))
        totals, daily, history = accounts.counts("2000-01-01", "2100-01-01", timeline=True)
        self.assertEqual((totals["members"], daily), (0, {}))
        for key in ("registrations", "newStars"):
            self.assertEqual(sum(row[key] for row in history["hours"].values()), 1)


class StarInviteTests(AccountFixture):
    project = "gh-repo-1498647252"

    def setUp(self):
        super().setUp()
        self.now = int(datetime(2026, 12, 16, 23, 59, tzinfo=BEIJING).timestamp())
        self.accounts = self.open_accounts()
        self.catalog.store.upsert_result(
            {"id": self.project, "discoveredAt": "2026-12-16"},
            {"fullName": "jordanxjason08-ironman/GitSteam"}, {"decision": "published"})
        self.catalog.store.publish("gh-repo-1498647252")

    def check(self, who, **body):
        state, cookie = self.accounts.post("star-invite", body, who[1], who[0]["context"], "local")
        self.assertIsNone(cookie)
        return state["starInvite"], state["starInviteDone"]

    def test_waits_for_gap_then_only_one_device_can_claim(self):
        first = self.register("First")
        self.assertEqual(self.check(first), (False, False))
        self.now += 1799  # Crossing midnight is not a separate visit.
        second = self.accounts.post("login", self.credentials("First"), "", "", "other")
        self.assertEqual(self.check(second, afterSync=True), (False, False))
        self.now += 1799
        self.assertEqual(self.check(first), (False, False))
        self.now += 1800
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.check, [first, second, first, second]))
        self.assertCountEqual(results, [(True, True)] + [(False, True)] * 3)
        self.accounts = self.open_accounts()
        self.now += DAY
        self.assertEqual(self.check(second), (False, True))
        self.assertEqual(self.accounts.session(first[1]), first[0])
        self.assertEqual(self.accounts.counts("2000-01-01", "2100-01-01")[0]["stars"], 0)

    def test_upgrade_distinguishes_old_undated_and_ambiguous_same_day_accounts(self):
        old = self.register("Old")
        self.now += DAY
        same_day = self.register("Today")
        undated = self.register("Undated")
        with self.accounts._db(write=True) as db:
            db.execute("DROP TABLE star_invites")
            db.execute("DELETE FROM registrations WHERE member IN (SELECT member FROM login_ids WHERE nickname='Undated')")
        self.accounts = self.open_accounts()
        self.assertEqual(self.check(old), (True, True))
        self.assertEqual(self.check(undated), (True, True))
        self.assertEqual(self.check(same_day), (False, False))
        self.now += 1800
        self.assertEqual(self.check(same_day), (True, True))
        with self.accounts._db(write=True) as db:
            db.execute("DELETE FROM members")
            self.assertEqual(db.execute("SELECT count(*) FROM star_invites").fetchone()[0], 0)

    def test_upgraded_account_with_earlier_session_today_qualifies_on_return(self):
        self.now -= 3600
        who = self.register("Today")
        with self.accounts._db(write=True) as db:
            db.execute("DELETE FROM star_invites")
        self.now += 1800
        self.assertEqual(self.check(who), (True, True))
        self.assertEqual(self.check(who), (False, True))

    def test_saved_project_blocks_invitation_even_after_later_removal(self):
        who = self.register("Saved")
        args = (who[1], who[0]["context"], "local")
        self.accounts.post("favorite", {"project": self.project, "saved": True}, *args)
        with patch.object(self.accounts, "repository", return_value=None):
            self.assertEqual(self.check(who), (False, True))
        self.accounts.post("favorite", {"project": self.project, "saved": False}, *args)
        self.now += 1800
        self.assertEqual(self.check(who), (False, True))

    def test_invalid_session_body_or_repository_never_consumes_an_invitation(self):
        who = self.register("Member")
        other = self.register("Other")
        self.now += 1800
        for value in (False, None, 1, "true", []):
            with self.assertRaises(DiscoveryError) as rejected:
                self.check(who, afterSync=value)
            self.assertEqual((rejected.exception.code, rejected.exception.field), ("invalid_after_sync", "afterSync"))
            self.assertIn("省略", rejected.exception.action)
        with self.assertRaises(DiscoveryError) as extra:
            self.check(who, project=self.project)
        self.assertEqual(extra.exception.code, "unexpected_fields")
        with self.assertRaises(DiscoveryError) as switched:
            self.check((other[0], who[1]))
        self.assertEqual(switched.exception.status, 401)
        for repo in (None, "other/GitSteam", "jordanxjason08-ironman/GitSteam-fork"):
            with patch.object(self.accounts, "repository", return_value=repo):
                self.assertEqual(self.check(who), (False, False))
        self.assertEqual(self.check(who), (True, True))


class AccountTests(AccountFixture):
    def setUp(self):
        super().setUp()
        self.accounts = self.open_accounts()

    def test_localized_display_names(self):
        for index, name in enumerate(("なつめネコ", "하늘고양이", "Íñigo", "Muñoz_23", "Lucía")):
            state, _ = self.register(name, f"language{index}@example.org")
            self.assertEqual(state["user"], name)
        with self.assertRaises(DiscoveryError) as failure:
            self.register("한글?", "bad-name@example.org")
        self.assertEqual(failure.exception.field, "username")
        self.assertIn("韩文", failure.exception.action)

    def test_password_storage_and_account_isolation(self):
        a, first = self.register("Test_user")
        b, second = self.register("另外一位", "another@example.org")
        with sqlite3.connect(self.accounts.path) as db:
            salts = db.execute("SELECT DISTINCT salt FROM members").fetchall()
            self.assertEqual(len(salts), 2)
            self.assertEqual(db.execute("SELECT min(rounds) FROM members").fetchone()[0], ROUNDS)
            self.assertGreaterEqual(ROUNDS, 600000)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
        self.assertEqual(self.accounts.path.stat().st_mode & 0o077, 0)
        raw = self.accounts.path.read_bytes()
        self.assertFalse(any(value.encode() in raw for value in [first, second, self.password, "@example.org"]))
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

    def test_contact_lookup_key_must_match_database_and_remain_private(self):
        state, token = self.register("member")
        key_path = self.accounts.path.with_name("accounts.key")
        original = key_path.read_bytes()
        self.assertEqual(key_path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(original in self.accounts.path.read_bytes())
        key_path.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "0600"):
            self.open_accounts()
        key_path.chmod(0o600)
        key_path.write_bytes(secrets.token_bytes(len(original)))
        with self.assertRaisesRegex(ValueError, "不匹配"):
            self.open_accounts()
        key_path.unlink()
        with self.assertRaisesRegex(ValueError, "恢复"):
            self.open_accounts()
        self.assertFalse(key_path.exists())
        key_path.write_bytes(original)
        key_path.chmod(0o600)
        fresh = self.open_accounts()
        self.assertEqual(fresh.session(token), state)
        logged_in, _ = fresh.post("login", self.credentials("member"), "", "", "local")
        self.assertEqual(logged_in["accountKey"], state["accountKey"])

    def test_rotate_revoke_and_ninety_day_absolute_expiry(self):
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
        self.assertEqual(LIFETIME, 90 * DAY)
        self.now += LIFETIME - 1
        self.password = params["newPassword"]
        _, current = self.accounts.post("login", self.credentials("member"), "", "", "local")
        # A new sign-in must not discard older sessions before the 90-day limit.
        fresh = self.open_accounts()
        self.assertEqual(fresh.session(third)["user"], "member")
        self.now += 1
        self.assertIsNone(fresh.session(third)["user"])
        self.assertEqual(fresh.session(current)["user"], "member")

    def test_brand_is_reserved_for_registration(self):
        for username in ("GitSteam", "gitsteam", "GITSTEAM", "GitanIdea"):
            with self.assertRaises(DiscoveryError) as caught:
                self.register(username)
            self.assertEqual(caught.exception.field, "username")
            self.assertEqual(caught.exception.code, "unavailable_name")
            self.assertIn("换一个昵称", caught.exception.action)

    def test_validation_and_concurrent_duplicates(self):
        for payload, field, reason in [(self.registration("a!"), "username", "3 至 24"),
                                       (self.registration("138-0000-0000"), "username", "请勿用手机号"),
                                       (self.registration("0014155550100"), "username", "请勿用手机号"),
                                       (dict(self.registration("member"), password="short"), "password", "8 至 128"),
                                       (dict(self.registration("member"), password="a"*8), "password", "同一个字符"),
                                       (self.registration("admin"), "username", "无法用于注册")]:
            with self.assertRaises(DiscoveryError) as error:
                self.accounts.post("register", payload, "", "", "local")
            self.assertEqual(error.exception.field, field)
            self.assertIn(reason, error.exception.message + error.exception.action)
            self.assertTrue(error.exception.action)

        def attempt(contact):
            try:
                self.register("Example", contact)
                return 200
            except DiscoveryError as exc:
                self.assertEqual((exc.code, exc.field), ("unavailable_contact", "contact"))
                self.assertIn("邮箱", exc.message)
                self.assertIn("登录", exc.action)
                return exc.status
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            contacts = [" Example@EXAMPLE.org ", "example@example.org"]
            self.assertEqual(sorted(pool.map(attempt, contacts)), [200, 409])
        with sqlite3.connect(self.accounts.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM members").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM registrations").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM login_ids").fetchone()[0], 1)

    def test_contact_is_required_and_checked_on_all_password_sign_in_paths(self):
        for operation in ("register", "migrate", "login"):
            body = {"password": self.password}
            if operation != "login":
                body["username"] = "member"
            for contact in (None, "", 123, "member", "a..b@example.org", "test@invalid", "a@-bad.org",
                            "12800000000", "+86 128 0000 0000", "4155550100", "+1234567", "+1234567890123456"):
                with self.subTest(operation=operation, contact=contact):
                    payload = body if contact is None else dict(body, contact=contact)
                    with self.assertRaises(DiscoveryError) as caught:
                        self.accounts.post(operation, payload, "", "", "local")
                    self.assertEqual((caught.exception.code, caught.exception.field), ("invalid_contact", "contact"))
                    self.assertRegex(caught.exception.message, "手机|邮箱")
                    self.assertRegex(caught.exception.action, "请填|请用")

    def test_phone_aliases_and_repeated_nicknames_remain_separate(self):
        name = "创作者"
        first, token = self.register(name, "+86 138-0000-0000")
        self.accounts.post("favorite", {"project": "cat", "saved": True}, token, first["context"], "local")
        other, _ = self.register(name, "+1 (415) 555-0100")
        self.assertEqual(first["user"], other["user"])
        self.assertNotEqual(first["accountKey"], other["accountKey"])
        self.assertEqual(other["favorites"], [])
        with self.assertRaises(DiscoveryError) as duplicate:
            self.register("Another", "0086 138 0000 0000")
        self.assertEqual((duplicate.exception.status, duplicate.exception.code, duplicate.exception.field),
                         (409, "unavailable_contact", "contact"))
        self.assertIn("手机", duplicate.exception.message)
        self.assertIn("登录", duplicate.exception.action)
        fresh = self.open_accounts()
        for contact, owner, saved in [("13800000000", first, ["cat"]), ("0014155550100", other, [])]:
            state, _ = fresh.post("login", {"contact": contact, "password": self.password}, "", "", "local")
            self.assertEqual((state["accountKey"], state["favorites"]), (owner["accountKey"], saved))
            self.assertNotIn(contact, json.dumps(state))
            self.assertNotIn(contact.encode(), fresh.path.read_bytes())

    def test_registration_and_password_change_reject_using_contact_as_password(self):
        body = self.registration("User", "Test@Example.org")
        with self.assertRaises(DiscoveryError) as signup:
            self.accounts.post("register", dict(body, password="test@example.org"), "", "", "local")
        self.assertEqual((signup.exception.code, signup.exception.field), ("password_contact", "password"))
        self.assertIn("密码与登录方式相同", signup.exception.message)
        self.assertIn("不同的密码", signup.exception.action)
        state, token = self.register("User", "+86 138 0000 0000")
        with self.assertRaises(DiscoveryError) as change:
            self.accounts.post("password", {"password": self.password, "newPassword": "13800000000"},
                               token, state["context"], "local")
        self.assertEqual((change.exception.code, change.exception.field), ("password_contact", "newPassword"))
        self.assertIn("密码与登录方式相同", change.exception.message)
        self.assertIn("不同的密码", change.exception.action)
        self.assertEqual(self.accounts.session(token)["user"], "User")

    def test_registration_dates_survive_restart_and_ignore_logins_and_legacy_accounts(self):
        self.register("legacy")
        with sqlite3.connect(self.accounts.path) as db:
            db.execute("DROP TABLE registrations")  # pre-upgrade account database
        self.accounts = Accounts(self.catalog, clock=lambda: self.now)
        self.now = int(datetime(2026, 12, 16, 23, 59, 59, tzinfo=BEIJING).timestamp())
        self.register("evening")
        self.now += 1
        self.register("midnight")
        for name in ("legacy", "evening"):
            self.accounts.post("login", self.credentials(name), "", "", "local")
        fresh = Accounts(self.catalog, clock=lambda: self.now)
        today = "2026-12-17"
        self.assertEqual(fresh.counts(today, today), (
            {"members": 3, "stars": 0, "starredMembers": 0, "githubLinked": 0,
             "registrations": 1, "undated": 1}, {today: 1}))
        counts, days = fresh.counts("2026-12-11", today)
        self.assertEqual((counts["registrations"], days), (2, {"2026-12-16": 1, today: 1}))
        self.assertEqual(fresh.counts("2026-12-18", "2026-12-18")[0]["registrations"], 0)

    def test_star_members_survive_removal_and_restart_but_follow_member_deletion(self):
        state, cookie = self.register("first")
        self.register("second")
        for saved in (True, True, False, True, False):
            self.accounts.post("favorite", {"project": "cat", "saved": saved}, cookie, state["context"], "local")
        fresh = self.open_accounts()
        counts, _ = fresh.counts("2000-01-01", "2000-01-01")
        self.assertEqual((counts["stars"], counts["starredMembers"], counts["registrations"]), (0, 1, 0))
        # Simulate a writer using the previous version of the favorites table.
        with fresh._db(write=True) as db:
            db.execute("INSERT INTO favorites SELECT member, 'cat' FROM login_ids WHERE nickname='second'")
        counts, _ = fresh.counts("2000-01-01", "2100-01-01")
        self.assertEqual((counts["stars"], counts["starredMembers"], counts["registrations"]), (1, 2, 2))
        with fresh._db(write=True) as db:
            db.execute("DELETE FROM members WHERE id IN (SELECT member FROM favorites)")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        counts, _ = fresh.counts("2000-01-01", "2100-01-01")
        self.assertEqual((counts["members"], counts["stars"], counts["starredMembers"]), (1, 0, 1))

    def test_one_time_signup_ip_from_next_login_only_for_upgrade_cohort(self):
        _, token = self.register("returning")
        with self.accounts._db(write=True) as db:
            db.execute("DELETE FROM registration_origins")
            db.execute("DROP TABLE registration_backfills")
        self.register("newer")
        a = self.open_accounts()
        self.assertEqual(a.session(token)["user"], "returning")
        credentials = self.credentials("returning")
        with self.assertRaises(DiscoveryError):
            a.post("login", dict(credentials, password="bad"), "", "", "192.0.2.2")
        with patch.object(a, "_issue", side_effect=sqlite3.OperationalError("rollback")):
            with self.assertRaises(sqlite3.OperationalError):
                a.post("login", credentials, "", "", "192.0.2.3")
        self.assertEqual(a.registration_report()["unrecorded"], 1)
        self.now += DAY
        before = a.counts("2000-01-01", "2100-01-01")
        with patch.object(a.regions, "country_city", return_value=("Japan", "Tokyo")) as geo:
            login = lambda ip: a.post("login", credentials, "", "", "2001:db8::/64", registration_ip=ip)
            ips = ["2001:db8::1234", "2001:db8::abcd"]
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results = list(pool.map(login, ips))
            geo.assert_called_once()
        self.assertEqual(a.counts("2000-01-01", "2100-01-01"), before)
        report = a.registration_report(1)
        self.assertEqual(report["unrecorded"], 0)
        self.assertEqual(report["countries"][1], {"country":"Japan", "count":1, "github":0, "backfilled":1, "linked":0, "starred":0})
        row, signup = report["records"]
        self.assertEqual((row["name"], row["source"], row["city"]), ("returning", "login", "Tokyo"))
        self.assertEqual(row["ip"], geo.call_args.args[0])
        self.assertIn(row["ip"], ips)
        self.assertNotIn(row["ip"], json.dumps(results))
        self.assertEqual(signup["source"], "signup")
        self.now += DAY
        a = self.open_accounts()
        login("2001:db8::ffff")
        self.assertEqual(a.registration_report(1), report)
        with a._db(write=True) as db:
            db.execute("DELETE FROM members WHERE id=?", (row["member"],))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM registration_backfills").fetchone()[0], 0)

    def test_registration_origins_upgrade_login_pagination_and_delete(self):
        self.register("legacy")
        with self.accounts._db(write=True) as db:
            db.execute("DROP TABLE registration_origins")
        a = self.open_accounts()
        a.post("login", self.credentials("legacy"), "", "", "192.0.2.4")
        self.assertEqual(a.registration_report(), {"total": 1, "unrecorded": 1, "countries": [],
                                                   "starCheck": {"state":"due", "checkedAt":None}})
        with patch.object(a.regions, "places", return_value=("日本", "東京都", "東京")):
            a.post("register", self.registration("newuser"), "", "", "192.0.2.5")
        a.post("login", self.credentials("newuser"), "", "", "192.0.2.6")
        with self.assertRaises(DiscoveryError):
            a.post("register", self.registration("newuser"), "", "", "192.0.2.7")
        self.assertEqual(self.open_accounts().registration_report(), {
            "total": 2, "unrecorded": 1, "starCheck": {"state":"due", "checkedAt":None},
            "countries": [{"country": "日本", "count": 1, "github": 0, "backfilled": 0, "linked": 0, "starred": 0}]})
        with a._db(write=True) as db:
            for i in range(20):
                uid = db.execute("INSERT INTO members VALUES(NULL,?,X'00',X'00',1)", ("test"+str(i),)).lastrowid
                a._record_registration(db, uid, "local", "192.0.2.9")
        self.assertEqual(len(a.registration_report(1)["records"]), 20)
        report = a.registration_report(2)
        self.assertEqual(report["pages"], 2)
        self.assertEqual(report["countries"][0], {"country": "", "count": 20, "github": 0, "backfilled": 0, "linked": 0, "starred": 0})
        self.assertEqual(len(report["records"]), 1)
        row = report["records"][0]
        self.assertEqual((row["name"], row["ip"], row["city"], row["method"]),
                         ("newuser", "192.0.2.5", "東京", "local"))
        with a._db(write=True) as db:
            db.execute("DELETE FROM members WHERE id=?", (row["member"],))
        self.assertEqual(a.registration_report(2)["pages"], 1)
        self.assertEqual(a.registration_report()["unrecorded"], 1)

    def test_origin_admin_endpoint_requires_management_and_explicit_page(self):
        key = secrets.token_hex(32)
        server = make_server(self.catalog, port=0, owner_key=key.encode())
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.accounts.post("register", self.registration("sample"), "", "", "192.0.2.3")

        token = secrets.token_urlsafe(32)
        server.accounts.is_owner = lambda candidate: candidate == token

        def get(query, auth=True):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                conn.request("GET", "/api/discovery/registrations"+query,
                             headers={"X-Atlas-Management-Session": key, "X-Forwarded-Proto": "https",
                                      "Cookie": "__Host-atlas="+token} if auth else {})
                response = conn.getresponse()
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        for query in ("", "?page=1"):
            code, data = get(query, False)
            self.assertEqual(code, 403)
            self.assertNotIn("192.0.2.3", json.dumps(data))
        self.assertNotIn("records", get("")[1])
        self.assertEqual(get("?page=1")[1]["records"][0]["ip"], "192.0.2.3")
        for query in ("?page=0", "?page=1&page=1", "?page=a", "?page=1&bad=1"):
            code, data = get(query)
            self.assertEqual(code, 400)
            self.assertEqual(data["error"]["code"], "invalid_page")
            self.assertEqual(data["error"]["field"], "page")

    def test_failed_session_creation_rolls_back_registration(self):
        with patch.object(self.accounts, "_issue", side_effect=sqlite3.OperationalError("test")):
            with self.assertRaises(sqlite3.OperationalError):
                self.register("rollback")
        self.assertEqual(self.accounts.registration_report(1)["records"], [])
        self.assertEqual(self.accounts.counts("2000-01-01", "2100-01-01"), (
            {"members": 0, "stars": 0, "starredMembers": 0, "githubLinked": 0,
             "registrations": 0, "undated": 0}, {}))

    def test_shorter_passwords_do_not_rewrite_or_invalidate_existing_accounts(self):
        from backend.accounts import _password
        old = self.password
        who, token = self.register("StudioName")
        self.assertEqual(self.accounts.session(token)["user"], "StudioName")
        for value in ("87625194", "一二三四五六七八", "alpha123", "StudioName.9091", "a1"*64):
            _password(value, "StudioName", "password")
        for invalid, code, reason in [("abc1234","password_length","8 至 128"),
                                      ("a"*129,"password_length","8 至 128"),
                                      ("studioname","password_username","昵称相同"),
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
                fresh.post("register", self.registration("sample%s" % i), "", "", "single")
            with self.assertRaises(DiscoveryError) as error:
                fresh.post("register", self.registration("sample6"), "", "", "single")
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

        body = self.registration("sample")
        status, _, guest_cookie = call("feedback/mine", {})
        self.assertEqual(status, 200)
        self.assertTrue(guest_cookie.startswith("__Host-atlas-feedback="))
        self.assertIn("Max-Age=2592000;", guest_cookie)
        for extra in [{"Origin":None}, {"Origin":"https://example.org"}, {"X-Atlas-Client":None},
                      {"Sec-Fetch-Site":"same-site"}, {"X-Forwarded-Proto":"http"}]:
            self.assertEqual(call("register", body, **extra)[0], 403)
        self.assertEqual(call("register", body, **{"Content-Type":"text/plain"})[0], 415)
        self.assertEqual(call("register", {"username":"x"*4200})[0], 413)
        self.assertEqual(call("session?x=1")[0], 400)
        self.assertEqual(call("login")[0], 405)
        self.assertEqual(call("register", dict(body,role="admin"))[0], 400)
        self.assertEqual(call("favorite", {"project":"cat","saved":True})[0], 401)
        self.assertEqual(call("star-invite", {})[0], 401)
        for ip in ("bad", "192.0.2.1, 192.0.2.2", "fe80::1%lo"):
            self.assertEqual(call("register", body, **{"X-Real-IP": ip})[0], 403)
        self.assertEqual(call("register", dict(body, ip="192.0.2.99"))[0], 400)
        full = "2001:db8::abcd:4567"
        status, result, cookie = call("register", body, **{"X-Real-IP": full, "X-Forwarded-For": "192.0.2.99"})
        self.assertNotIn(full, json.dumps(result))
        self.assertEqual(self.accounts.registration_report(1)["records"][0]["ip"], full)
        self.assertEqual(status, 200)
        self.assertEqual(result["user"], "sample")
        self.assertTrue(cookie.startswith("__Host-atlas="))
        for attribute in ("HttpOnly", "Secure", "Path=/", "SameSite=Strict", "Max-Age=7776000"):
            self.assertIn(attribute, cookie)
        self.assertFalse("Domain=" in cookie or "password" in result or "role" in result)
        self.assertNotIn(body["contact"], json.dumps(result))
        headers["Cookie"] = cookie.split(";")[0]
        self.assertEqual(call("logout", {})[0], 401)
        self.assertEqual(call("star-invite", {})[0], 401)
        self.assertEqual(call("session")[1]["user"], "sample")
        headers["X-Atlas-Context"] = result["context"]
        self.assertEqual(call("star-invite", {}, Origin="https://other.invalid")[0], 403)
        self.assertEqual(call("star-invite", {}), (200, dict(result, starInvite=False, starInviteDone=False), None))
        status, _, clear = call("logout", {})
        self.assertEqual(status, 200)
        self.assertTrue("Max-Age=0" in clear)
        self.assertIsNone(call("session")[1]["user"])
        errors = []
        for name in ["sample", "nobody"]:
            code, detail, _ = call("login", dict(self.credentials(name), password="wrong"))
            self.assertEqual(code, 401)
            error = detail["error"]
            self.assertEqual(error["code"], "invalid_credentials")
            self.assertIn("手机号、邮箱或密码", error["message"])
            self.assertIn("核对", error["action"])
            errors.append((error["message"], error["action"]))
        self.assertEqual(errors[0], errors[1])
        for stale in ({"username": "sample", "password": self.password}, body):
            code, detail, cookie = call("login", stale)
            self.assertEqual((code, detail["error"]["code"], cookie), (400, "unexpected_fields", None))
            self.assertIn("刷新", detail["error"]["action"])
        status, logged_in, cookie = call("login", self.credentials("sample"))
        self.assertEqual(status, 200)
        self.assertEqual(logged_in["accountKey"], result["accountKey"])
        self.assertIn("Max-Age=7776000", cookie)


class AccountUpgradeTests(AccountFixture):
    def setUp(self):
        super().setUp()
        # Construct the last deployed schema directly, without relying on the new registration path.
        path = self.catalog.config.database_path.with_name("accounts.sqlite3")
        self.old_cookie = secrets.token_urlsafe(32)
        self.old_context = hashlib.sha256(("form/" + self.old_cookie).encode()).hexdigest()
        digest = hashlib.sha256(self.old_cookie.encode()).hexdigest()
        salt = secrets.token_bytes(16)
        self.password += "@example.org"
        verifier = hashlib.pbkdf2_hmac("sha256", self.password.encode(), salt, 600_000)
        with sqlite3.connect(path) as db:
            db.executescript("""
                CREATE TABLE members(id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    salt BLOB NOT NULL, verifier BLOB NOT NULL, rounds INTEGER NOT NULL);
                CREATE TABLE registrations(member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    day TEXT NOT NULL);
                CREATE TABLE sessions(digest TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    created INTEGER NOT NULL, used INTEGER NOT NULL);
                CREATE TABLE favorites(member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    project TEXT NOT NULL, PRIMARY KEY(member,project));
                CREATE TABLE attempts(bucket TEXT NOT NULL, expires INTEGER NOT NULL);
                PRAGMA user_version=1;
            """)
            db.execute("INSERT INTO members VALUES(17, 'Legacy', ?, ?, 600000)", (salt, verifier))
            db.execute("INSERT INTO registrations VALUES(17, '2023-10-01')")
            db.execute("INSERT INTO favorites VALUES(17, 'cat')")
            db.execute("INSERT INTO sessions VALUES(?, 17, ?, ?)", (digest, self.now - 100, self.now - 20))
        self.accounts = self.open_accounts()

    def migrate(self, **changes):
        body = dict(self.registration("legacy"), **changes)
        return self.accounts.post("migrate", body, self.old_cookie, "", "local")

    def test_password_migration_signs_in_and_fills_only_missing_location(self):
        self.accounts.post("migrate", self.registration("legacy"), self.old_cookie, "", "192.0.2.1")
        row = self.accounts.registration_report(1)["records"][0]
        self.assertEqual((row["method"], row["source"], row["ip"]), ("local", "login", "192.0.2.1"))

    def test_timeline_starts_with_real_stocks_without_backdating_events(self):
        started = datetime.fromtimestamp(self.now, BEIJING)
        self.now += DAY
        fresh = self.open_accounts()
        _, daily, history = fresh.counts("2023-10-01", "2023-12-01", timeline=True)
        self.assertEqual(daily, {"2023-10-01": 1})
        self.assertEqual(history["startedAt"], started.isoformat(timespec="seconds"))
        self.assertEqual(list(history["hours"])[0], started.strftime("%Y-%m-%dT%H"))
        self.assertEqual(len(history["hours"]), 25)
        for row in history["hours"].values():
            self.assertEqual(row, dict(members=1, stars=1, starredMembers=1, githubLinked=0,
                                       newStars=0, registrations=0))

    def test_old_cookie_only_prompts_and_correct_credentials_keep_member_and_stars(self):
        hint = {"user": None, "favorites": [], "needsContact": True}
        self.assertEqual(self.accounts.session(self.old_cookie), hint)
        with self.assertRaises(DiscoveryError) as expired:
            self.accounts.post("favorite", {"project": "cat", "saved": False},
                               self.old_cookie, self.old_context, "local")
        self.assertEqual(expired.exception.code, "session_expired")
        self.assertEqual(self.accounts.session(""), {"user": None, "favorites": []})
        self.accounts = self.open_accounts()
        self.assertEqual(self.accounts.session(self.old_cookie), hint)
        # A new registration with the same nickname must not claim or shadow the old account.
        new, _ = self.register("Legacy", "other@example.org")
        for data in ({"password": "wrong"}, {"username": "Missing"},
                     {"contact": "other@example.org", "password": "wrong"}):
            with self.assertRaises(DiscoveryError) as failed:
                self.migrate(**data)
            self.assertEqual((failed.exception.status, failed.exception.code), (401, "invalid_credentials"))
            self.assertIn("确认原账号", failed.exception.message)
            self.assertIn("原用户名", failed.exception.action)
        with self.assertRaises(DiscoveryError) as same_password:
            self.migrate(contact=self.password)
        self.assertEqual((same_password.exception.code, same_password.exception.field), ("password_contact", "contact"))
        self.assertIn("另一个手机号或邮箱", same_password.exception.action)
        with self.assertRaises(DiscoveryError) as conflict:
            self.migrate(contact="OTHER@example.org")
        self.assertEqual((conflict.exception.status, conflict.exception.code), (409, "unavailable_contact"))
        self.assertEqual(self.accounts.session(self.old_cookie), hint)
        state, token = self.migrate()
        self.assertEqual((state["user"], state["favorites"]), ("Legacy", ["cat"]))
        self.assertNotEqual(state["accountKey"], new["accountKey"])
        self.assertNotEqual(token, self.old_cookie)
        fresh = self.open_accounts()
        self.assertEqual(fresh.session(self.old_cookie), {"user": None, "favorites": []})
        self.assertEqual(fresh.session(token), state)
        self.assertNotIn("legacy@example.org", json.dumps(state))
        for contact in ("legacy@example.org", "rebind@example.org"):
            with self.assertRaises(DiscoveryError) as replay:
                fresh.post("migrate", self.registration("Legacy", contact), "", "", "other-device")
            self.assertEqual((replay.exception.status, replay.exception.code), (401, "invalid_credentials"))
        logged_in, _ = fresh.post("login", self.credentials("LEGACY"), "", "", "other-device")
        self.assertEqual((logged_in["accountKey"], logged_in["favorites"]), (state["accountKey"], ["cat"]))
        self.assertEqual(fresh.counts("2023-10-01", "2023-10-01"), (
            {"members": 2, "stars": 1, "starredMembers": 1, "githubLinked": 0,
             "registrations": 1, "undated": 0}, {"2023-10-01": 1}))
        with sqlite3.connect(fresh.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("SELECT member FROM favorites").fetchall(), [(17,)])
            self.assertEqual(db.execute("SELECT member FROM star_members").fetchall(), [(17,)])
            self.assertEqual(db.execute("SELECT day FROM registrations WHERE member=17").fetchone(), ("2023-10-01",))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM migration_prompts").fetchone(), (0,))

    def test_migration_rolls_back_on_failure_and_can_finish_without_old_cookie(self):
        with patch.object(self.accounts, "_issue", side_effect=sqlite3.OperationalError("test")):
            with self.assertRaises(sqlite3.OperationalError):
                self.migrate()
        fresh = self.open_accounts()
        self.assertTrue(fresh.session(self.old_cookie)["needsContact"])
        state, _ = fresh.post("migrate", self.registration("Legacy", "new@example.org"), "", "", "other-device")
        self.assertEqual(state["favorites"], ["cat"])
        with self.assertRaises(DiscoveryError) as rejected:
            fresh.post("login", self.credentials("legacy"), "", "", "local")
        self.assertEqual(rejected.exception.code, "invalid_credentials")

    def test_changing_proposed_contact_does_not_reset_legacy_password_limit(self):
        with patch("backend.accounts._derive", return_value=b"no-match"):
            for i in range(8):
                with self.assertRaises(DiscoveryError) as rejected:
                    self.migrate(contact="person%d@example.org" % i, password="wrong")
                self.assertEqual(rejected.exception.code, "invalid_credentials")
        with self.assertRaises(DiscoveryError) as blocked:
            self.open_accounts().post("migrate", self.registration("LEGACY"), "", "", "another-address")
        self.assertEqual((blocked.exception.code, blocked.exception.status), ("rate_limited", 429))
        self.assertIn("10 分钟", blocked.exception.action)

    def test_concurrent_migration_cannot_bind_twice(self):
        def attempt(contact):
            try:
                self.migrate(contact=contact)
                return contact
            except DiscoveryError as exc:
                self.assertEqual(exc.code, "invalid_credentials")
                return None

        contacts = ["first@example.org", "second@example.org"]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(attempt, contacts))
        self.assertEqual(results.count(None), 1)
        for contact in contacts:
            data = {"contact": contact, "password": self.password}
            if contact in results:
                self.assertEqual(self.accounts.post("login", data, "", "", "local")[0]["favorites"], ["cat"])
            else:
                with self.assertRaises(DiscoveryError) as rejected:
                    self.accounts.post("login", data, "", "", "local")
                self.assertEqual(rejected.exception.code, "invalid_credentials")
