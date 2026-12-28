"""Personal accounts are separate from the discovery / owner database and roles."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from . import star_grants
from .errors import DiscoveryError
from .github_account import GitHubAccess, expired
from .traffic import BEIJING
from .traffic_geo import RegionLookup


ROUNDS = 600_000
DAY = 86400
LIFETIME = 90 * DAY
LEGACY_LIFETIME = 30 * DAY
INVITE_GAP = 30 * 60
INVITE_PROJECT = "gh-repo-1498647252"
INVITE_REPOSITORY = "jordanxjason08-ironman/gitsteam"
STOCKS = {"members": "members", "favorites": "stars", "star_members": "starredMembers",
          "github_links": "githubLinked"}
SQL_HOUR = "strftime('%Y-%m-%dT%H', CURRENT_TIMESTAMP, '+8 hours')"
NAME = re.compile(r"[a-zA-ZáéíóúüñÁÉÍÓÚÜÑ0-9_\-\u4e00-\u9fff\u3041-\u3096\u30a1-\u30fa\u30fc\uac00-\ud7a3]{3,24}")
RESERVED = {"admin", "administrator", "root", "gitsteam", "gitanidea", "moderator", "管理员", "官方账号", "创意放映室"}
GUEST = {"user": None, "favorites": []}
LEGACY_GITHUB = "github:"  # Ordinary login identifiers are always 64 hex digits.
COMMON_PASSWORDS = frozenset({
    "password", "password1", "password!", "password123", "passw0rd", "p@ssw0rd", "letmein!",
    "qwertyui", "qwertyuiop", "qwerty123", "qwerty1234", "qwer1234", "abc12345", "abc123456",
    "abc123456789", "123456abc", "12345678a", "iloveyou", "admin123", "admin1234", "administrator",
    "gitsteam", "gitsteam123", "gitanidea", "gitanidea123", "1q2w3e4r", "1qaz2wsx", "00000000", "11223344", "12341234",
})


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _derive(password, salt, rounds):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)


def _invalid_login(action):
    if action == "migrate":
        return DiscoveryError("invalid_credentials", "未能确认原账号。",
                              "请核对原用户名和密码。已补充过的账号请用手机号、邮箱或 GitHub 登录。", status=401)
    if action == "password":
        return DiscoveryError("invalid_credentials", "当前密码不正确。", "请核对当前密码后再试。", field="password", status=401)
    return DiscoveryError("invalid_credentials", "手机号、邮箱或密码不正确。", "请核对登录信息后再试。", status=401)


def _phone(value):
    number = re.sub(r"[ ()-]", "", value)
    if number.startswith("00"):
        number = "+" + number[2:]
    if re.fullmatch(r"(?:\+86)?1[3-9][0-9]{9}", number):
        return number if number.startswith("+") else "+86" + number
    if not number.startswith("+86") and re.fullmatch(r"\+[1-9][0-9]{7,14}", number):
        return number
    return None


def _contact(value):
    """Return a canonical login identifier, never a display value."""
    if not isinstance(value, str) or not value.strip():
        raise DiscoveryError("invalid_contact", "没有填写手机号或邮箱。", "请填写一项常用的登录方式。", field="contact")
    value = value.strip()
    if "@" in value:
        local, _, domain = value.partition("@")
        labels = domain.split(".")
        if (len(value) <= 254 and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}", local)
                and not local.startswith(".") and not local.endswith(".") and ".." not in local
                and len(labels) >= 2 and not labels[-1].isdigit()
                and all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
                        for part in labels)):
            return value.lower()
        raise DiscoveryError("invalid_contact", "邮箱格式不正确。", "请填写完整邮箱，例如 name@example.com。", field="contact")
    number = _phone(value)
    if number:
        return number
    raise DiscoveryError("invalid_contact", "手机号或邮箱格式不正确。",
                         "请填 11 位大陆手机号、带 + 区号的其他号码或完整邮箱。", field="contact")


def _expired():
    return DiscoveryError("session_expired", "登录已过期或账号已切换。", "请刷新页面，确认当前账号后再试。", status=401)


def _password(value, username, field):
    if not isinstance(value, str) or not 8 <= len(value) <= 128:
        raise DiscoveryError("password_length", "密码需要 8 至 128 个字符。",
                             "请调整长度后再提交。", field=field)
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in value):
        raise DiscoveryError("password_control", "密码中含有控制字符。", "请去掉换行或制表符。", field=field)
    # Compare whole values only. Never strip digits or punctuation from a passphrase.
    normal = value.casefold()
    if normal == username.casefold():
        raise DiscoveryError("password_username", "密码与昵称相同。", "请换一个不同的密码。", field=field)
    if value.isspace() or len(set(value)) == 1:
        raise DiscoveryError("password_repeated", "密码不能全是空格或同一个字符。", "请换用不同的字符。", field=field)
    sequences = ("0123456789" * 14, "abcdefghijklmnopqrstuvwxyz")
    if normal in COMMON_PASSWORDS or any(normal in seq or normal in seq[::-1] for seq in sequences):
        raise DiscoveryError("weak_password", "这是常见密码或连续排列。", "请换一个不常用的密码。", field=field)


class Accounts:
    def __init__(self, catalog, *, clock=time.time, github=None):
        self.published = catalog.store.is_published
        self.repository = catalog.store.published_repository
        self.github = github or GitHubAccess(clock=clock)
        self.owner_github_id = os.environ.get("GITANIDEA_OWNER_GITHUB_ID", "").strip()
        self.star_locks = [threading.Lock() for _ in range(64)]
        # A complete, timestamped snapshot of the fixed repository, never a member’s Star history.
        self._repo_stars = (0, None)
        self._repo_stars_retry = 0
        self.path = catalog.config.database_path.with_name("accounts.sqlite3")
        self.regions = RegionLookup(self.path.parent / "geo")
        self.clock = clock
        self.slots = threading.BoundedSemaphore(2)
        self.dummy = secrets.token_bytes(16)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._db() as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS members(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    salt BLOB NOT NULL, verifier BLOB NOT NULL, rounds INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback(
                    id INTEGER PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
                    member INTEGER REFERENCES members ON DELETE SET NULL,
                    created INTEGER NOT NULL, message TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS registrations(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    day TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS registrations_day ON registrations(day);
                CREATE TABLE IF NOT EXISTS registration_origins(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    created INTEGER NOT NULL, method TEXT NOT NULL CHECK(method IN ('local','github')),
                    ip TEXT NOT NULL, country TEXT NOT NULL, city TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS origin_country ON registration_origins(country, method);
                CREATE TABLE IF NOT EXISTS sessions(
                    digest TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    created INTEGER NOT NULL, used INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS session_deadlines(
                    session TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                    expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS session_expiry ON session_deadlines(expires);
                CREATE TABLE IF NOT EXISTS feedback_prefill(
                    session TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                    sealed BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS feedback_delivery(
                    feedback INTEGER PRIMARY KEY REFERENCES feedback ON DELETE CASCADE,
                    guest TEXT, email BLOB, demo INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS feedback_guest ON feedback_delivery(guest,feedback);
                CREATE INDEX IF NOT EXISTS feedback_member ON feedback(member,id);
                CREATE TABLE IF NOT EXISTS feedback_replies(
                    id INTEGER PRIMARY KEY, feedback INTEGER NOT NULL REFERENCES feedback ON DELETE CASCADE,
                    request_key TEXT NOT NULL UNIQUE, created INTEGER NOT NULL, message TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS feedback_thread ON feedback_replies(feedback,id);
                CREATE INDEX IF NOT EXISTS member_sessions ON sessions(member, created);
                CREATE TABLE IF NOT EXISTS favorites(
                    member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    project TEXT NOT NULL, PRIMARY KEY(member,project));
                -- A timestamp is the latest visit. NULL permanently closes this one invitation.
                CREATE TABLE IF NOT EXISTS star_invites(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    last_seen INTEGER);
                -- Once per member, independent of the manually selected reminder cohort.
                -- A positive choice or a claim closes it. Never store the triggering activity.
                CREATE TABLE IF NOT EXISTS star_usage_closed(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE);
                -- An explicitly selected, one-time follow-up. Never enroll new signups here.
                CREATE TABLE IF NOT EXISTS star_reminders(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    claimed INTEGER);
                -- One row per selected follow-up. A claim alone never proves a display.
                CREATE TABLE IF NOT EXISTS star_reminder_results(
                    member INTEGER PRIMARY KEY REFERENCES star_reminders(member) ON DELETE CASCADE,
                    binding TEXT, skipped INTEGER NOT NULL DEFAULT 0 CHECK(skipped IN (0,1)),
                    shown INTEGER, clicked INTEGER, starred INTEGER,
                    CHECK(clicked IS NULL OR (shown IS NOT NULL AND clicked>=shown)),
                    CHECK(starred IS NULL OR (shown IS NOT NULL AND starred>=shown)));
                INSERT OR IGNORE INTO star_reminder_results(member)
                    SELECT member FROM star_reminders WHERE claimed IS NULL;
                CREATE TABLE IF NOT EXISTS star_reminder_checks(
                    id INTEGER PRIMARY KEY CHECK(id=1), checked INTEGER NOT NULL);
                -- Both local and GitHub-backed Stars insert into favorites. Retain
                -- only membership in this set, even after the last Star is removed.
                CREATE TABLE IF NOT EXISTS star_members(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE);
                CREATE TRIGGER IF NOT EXISTS remember_star_member AFTER INSERT ON favorites
                BEGIN
                    INSERT OR IGNORE INTO star_members(member) VALUES(NEW.member);
                END;
                INSERT OR IGNORE INTO star_members(member) SELECT DISTINCT member FROM favorites;
                CREATE TABLE IF NOT EXISTS attempts(bucket TEXT NOT NULL, expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS bucket_idx ON attempts(bucket);
                CREATE INDEX IF NOT EXISTS expiry_idx ON attempts(expires);
                CREATE TABLE IF NOT EXISTS login_ids(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    contact TEXT NOT NULL UNIQUE, nickname TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS login_key(checksum BLOB PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS migration_prompts(
                    digest TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    expires INTEGER NOT NULL);
            """)
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2):
                raise ValueError("不支持此账号数据库版本。")
            self.key = self._login_key(db, version)
            # Freeze eligibility once under BEGIN IMMEDIATE. Deletion cascades,
            # so a reused numeric member id can never inherit a pending capture.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='registration_backfills'").fetchone():
                db.execute("""CREATE TABLE registration_backfills(
                    member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                    method TEXT NOT NULL CHECK(method IN ('local','github')),
                    created INTEGER, ip TEXT, country TEXT, city TEXT)""")
                db.execute("""INSERT INTO registration_backfills(member,method)
                    SELECT m.id, CASE WHEN substr(m.name,1,1)='@' THEN 'github' ELSE 'local' END
                    FROM members m LEFT JOIN registration_origins o ON o.member=m.id
                    WHERE o.member IS NULL""")
            if version < 2:
                # A v1 cookie can only select the onboarding form, never identify
                # the person to the client, authorize a write or supply credentials.
                now = int(self.clock())
                db.execute("""INSERT INTO migration_prompts
                              SELECT s.digest, s.member, s.created+? FROM sessions s JOIN members m ON m.id=s.member
                              WHERE s.created>? AND s.used>? AND m.name NOT LIKE '@%'""",
                           (7 * DAY, now - 7 * DAY, now - DAY))
                db.execute("DELETE FROM sessions")
                db.execute("PRAGMA user_version=2")
            # Preserve the original cutoff for existing logins, including ones issued during rollback.
            db.execute("""INSERT OR IGNORE INTO session_deadlines(session, expires)
                          SELECT digest, created + ? FROM sessions""", (LEGACY_LIFETIME,))
            db.execute("DELETE FROM migration_prompts WHERE expires<=?", (int(self.clock()),))
            db.commit()

            if self.github.enabled:
                db.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS github_links(
                        member INTEGER PRIMARY KEY REFERENCES members ON DELETE CASCADE,
                        github_id INTEGER NOT NULL UNIQUE, login TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS github_sent(
                        member INTEGER NOT NULL REFERENCES github_links(member) ON DELETE CASCADE,
                        project TEXT NOT NULL, PRIMARY KEY(member,project),
                        FOREIGN KEY(member,project) REFERENCES favorites(member,project) ON DELETE CASCADE);
                    CREATE TABLE IF NOT EXISTS github_grants(
                        session TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                        member INTEGER NOT NULL REFERENCES github_links(member) ON DELETE CASCADE,
                        github_id INTEGER NOT NULL, expires INTEGER NOT NULL, sealed BLOB NOT NULL);
                    CREATE INDEX IF NOT EXISTS grants_expiry ON github_grants(expires);
                    COMMIT;
                """)
                db.execute("DELETE FROM github_grants WHERE expires<=?", (int(self.clock()),))
        with self._db(write=True) as db:
            self._init_hours(db)

    def _login_key(self, db, version):
        # Serialize first use under the schema write lock. A DB-only copy
        # cannot be used to enumerate phone numbers. Never silently rotate.
        path = self.path.with_name("accounts.key")
        if version < 2 and not path.exists():
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                out.write(secrets.token_bytes(32))
                out.flush()
                os.fsync(out.fileno())
        if not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError("请恢复账号库对应的私有登录密钥及 0600 权限。")
        key = path.read_bytes()
        checksum = hashlib.sha256(key).digest()
        if len(key) != 32:
            raise ValueError("登录密钥长度不正确。")
        if version < 2:
            db.execute("INSERT INTO login_key VALUES (?)", (checksum,))
        elif not db.execute("SELECT 1 FROM login_key WHERE checksum=?", (checksum,)).fetchone():
            raise ValueError("登录密钥与账号库不匹配。")
        return key

    def _index(self, value):
        return hmac.new(self.key, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def _legacy_contact(self, uid, github_id):
        # Record the explicit choice without inventing a phone/email or changing the password.
        return LEGACY_GITHUB + self._index(f"legacy-github/{uid}/{github_id}")

    def _check_legacy_contact(self, db, uid, contact):
        if contact is None or (isinstance(contact, str) and re.fullmatch(r"[a-f0-9]{64}", contact)):
            return False
        if not isinstance(contact, str) or not contact.startswith(LEGACY_GITHUB):
            raise _expired()
        link = db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()
        if not link or not hmac.compare_digest(contact.encode(), self._legacy_contact(uid, link[0]).encode()):
            raise _expired()
        return True

    def require_github(self):
        if not self.github.enabled:
            raise DiscoveryError("github_disabled", "本站暂未启用 GitHub 登录。", "可直接下载，或用本站账号登录。", status=404)

    @contextmanager
    def _db(self, write=False):
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        try:
            # Production, old applications and direct SQL all use SQLite's native UTC clock.
            if self.clock is not time.time:
                db.create_function("current_timestamp", 0, lambda: datetime.fromtimestamp(
                    self.clock(), timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _stock_tables(db):
        # The optional links table survives disabling OAuth on an existing installation.
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {table: key for table, key in STOCKS.items() if table in tables}

    def _init_hours(self, db):
        db.execute("""CREATE TABLE IF NOT EXISTS account_hours(
            hour TEXT PRIMARY KEY, startedAt TEXT,
            registrations INTEGER NOT NULL DEFAULT 0, newStars INTEGER NOT NULL DEFAULT 0,
            members INTEGER NOT NULL DEFAULT 0, stars INTEGER NOT NULL DEFAULT 0,
            starredMembers INTEGER NOT NULL DEFAULT 0, githubLinked INTEGER NOT NULL DEFAULT 0)""")
        tables = self._stock_tables(db)
        if not db.execute("SELECT 1 FROM account_hours LIMIT 1").fetchone():
            # Earlier records have no reliable hour. Seed only the four current stocks.
            now = datetime.fromtimestamp(self.clock(), BEIJING)
            columns = ", ".join(tables.values())
            values = ", ".join(f"(SELECT COUNT(*) FROM {table})" for table in tables)
            db.execute(f"INSERT INTO account_hours(hour, startedAt, {columns}) SELECT ?, ?, {values}",
                       (now.strftime("%Y-%m-%dT%H"), now.isoformat(timespec="seconds")))

        # Carry forward stocks on the first change in a new hour. Everything below
        # runs in the source transaction, including cascading deletes and rollbacks.
        def track(table, event, updates, condition=""):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS account_hours_{table}_{event.replace(' ', '_')}
                           {event} ON {table} {condition}
                           BEGIN
                             INSERT INTO account_hours(hour, members, stars, starredMembers, githubLinked)
                             SELECT {SQL_HOUR}, members, stars, starredMembers, githubLinked
                             FROM account_hours ORDER BY hour DESC LIMIT 1 ON CONFLICT(hour) DO NOTHING;
                             UPDATE account_hours SET {updates} WHERE hour={SQL_HOUR};
                           END""")

        # REPLACE may silently remove a conflicting row without firing DELETE.
        # Count transitions before insertion, and read the affected stock afterwards.
        for table, key in tables.items():
            for event in ("AFTER INSERT", "AFTER DELETE"):
                track(table, event, f"{key}=(SELECT count(*) FROM {table})")
        track("favorites", "BEFORE INSERT", "newStars=newStars+1",
              """WHEN NEW.member IS NOT NULL AND NEW.project IS NOT NULL
                 AND NOT EXISTS(SELECT 1 FROM favorites WHERE member=NEW.member AND project=NEW.project)""")
        track("registrations", "BEFORE INSERT", "registrations=registrations+1",
              """WHEN NEW.day=date(CURRENT_TIMESTAMP, '+8 hours')
                 AND NOT EXISTS(SELECT 1 FROM registrations WHERE member=NEW.member)""")

    def _history(self, db, first, last, totals):
        start = db.execute("SELECT startedAt FROM account_hours WHERE startedAt IS NOT NULL LIMIT 1").fetchone()[0]
        current = datetime.fromtimestamp(self.clock(), BEIJING).strftime("%Y-%m-%dT%H")
        begin, end = max(start[:13], first + "T00"), min(current, last + "T23")
        hours = {}
        if begin <= end:
            # One earlier snapshot also covers quiet hours at the beginning of the window.
            previous = db.execute("SELECT * FROM account_hours WHERE hour<=? ORDER BY hour DESC LIMIT 1",
                                  (begin,)).fetchone()
            rows = {r["hour"]: r for r in db.execute("SELECT * FROM account_hours WHERE hour BETWEEN ? AND ?",
                                                      (begin, end))}
            cursor = datetime.fromisoformat(begin)
            while (hour := cursor.strftime("%Y-%m-%dT%H")) <= end:
                row = rows.get(hour)
                if row:
                    previous = row
                stock = totals if hour == current else previous
                hours[hour] = {**{key: stock[key] for key in STOCKS.values()},
                               "registrations": row["registrations"] if row else 0,
                               "newStars": row["newStars"] if row else 0}
                cursor += timedelta(hours=1)
        return {"startedAt": start, "hours": hours}

    def counts(self, first, last, *, timeline=False):
        # Membership and daily registrations must describe the same snapshot.
        with self._db() as db:
            db.execute("BEGIN")
            totals = {"githubLinked": 0}
            for table, key in self._stock_tables(db).items():
                totals[key] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            totals["undated"] = totals["members"] - db.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
            daily = dict(db.execute("""SELECT day, COUNT(*) FROM registrations
                                       WHERE day BETWEEN ? AND ? GROUP BY day""", (first, last)))
            totals["registrations"] = sum(daily.values())
            if timeline:
                return totals, daily, self._history(db, first, last, totals)
            return totals, daily

    def _registration_star_check(self):
        checked, ids = self._repo_stars
        now = self.clock()
        if checked and now - checked >= DAY:
            checked, ids = 0, None
        state = "fresh" if checked and now - checked < 300 else (
            "failed" if now < self._repo_stars_retry else "due")
        stamp = datetime.fromtimestamp(checked, BEIJING).isoformat(timespec="seconds") if checked else None
        return {"state": state, "checkedAt": stamp}, ids

    def check_registration_stars(self, token):
        """Use only the requesting owner's grant. No member authorization or Star writes."""
        if not self.is_owner(token):
            raise _expired()
        with self._db() as db:
            uid = self._member(db, token)["id"]
        github_id = int(self.owner_github_id)
        # Serialize with explicit Star sync, which can rotate the same single-use grant.
        with self.star_locks[uid % len(self.star_locks)]:
            if not self.is_owner(token):
                raise _expired()
            if self._registration_star_check()[0]["state"] != "due":
                return self.registration_report()
            with self._db() as db:
                grant, sealed = self._grant(db, token, uid, github_id)
            state = "authorize"
            if grant:
                try:
                    grant, sealed = self._renew_grant(token, uid, github_id, grant, sealed)
                    grant, sealed = self._confirm_grant(token, uid, github_id, grant, sealed)
                    ids = self.github.repository_stars(
                        INVITE_REPOSITORY, INVITE_PROJECT, grant.access,
                        lambda: self._grant_current(token, sealed))
                    if not self.is_owner(token):
                        raise _expired()
                    self._repo_stars = (int(self.clock()), ids)
                    self._repo_stars_retry = 0
                    state = "fresh"
                except DiscoveryError as error:
                    if error.code != "github_flow_expired":
                        self._repo_stars_retry = self.clock() + 60
                        state = "failed"
            if not self.is_owner(token):
                raise _expired()
            report = self.registration_report()
            report["starCheck"]["state"] = state
            return report

    def registration_report(self, page=None):
        check, stars = self._registration_star_check()

        def status(github_id):
            if github_id is None:
                return "unlinked"
            if stars is None:
                return "unknown"
            return "yes" if github_id in stars else "no"

        # Sign-up method stays historical. Star status uses today's numeric GitHub link,
        # including local members who linked later. The ID never leaves the database query.
        with self._db() as db:
            db.execute("BEGIN")
            db.create_function("repo_star", 1, status)
            links = "github_links" in self._stock_tables(db)
            join = "LEFT JOIN github_links g ON g.member=o.member" if links else ""
            github_id = "g.github_id" if links else "NULL"
            login = "'@'||g.login" if links else "NULL"
            origins = f"""WITH origins AS (
                SELECT member,created,method,ip,country,city,'signup' AS source FROM registration_origins
                UNION ALL
                SELECT member,created,method,ip,country,city,'login' FROM registration_backfills b
                WHERE created IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM registration_origins o WHERE o.member=b.member)
            ), statuses AS (
                SELECT o.*, {login} AS login, repo_star({github_id}) AS star
                FROM origins o {join}
            ) """
            total = db.execute("SELECT COUNT(*) FROM members").fetchone()[0]
            groups = [dict(row) for row in db.execute(origins + """
                SELECT country, COUNT(*) AS count, SUM(method='github') AS github,
                       SUM(source='login') AS backfilled, SUM(star!='unlinked') AS linked,
                       CASE WHEN SUM(star='unknown')=0 THEN SUM(star='yes') END AS starred
                FROM statuses GROUP BY country ORDER BY count DESC, country""")]
            recorded = sum(row["count"] for row in groups)
            result = {"total": total, "unrecorded": total - recorded, "countries": groups,
                      "starCheck": check}
            if page is not None:
                size = 20
                pages = max(1, (recorded + size - 1) // size)
                page = min(page, pages)
                rows = db.execute(origins + """
                    SELECT o.member, COALESCE(l.nickname, o.login, '') AS name,
                           datetime(o.created,'unixepoch','+8 hours') AS created,
                           o.method, o.ip, o.country, o.city, o.source, o.star AS gitsteamStar
                    FROM statuses o LEFT JOIN login_ids l ON l.member=o.member
                    ORDER BY o.created DESC, o.member DESC LIMIT ? OFFSET ?""", (size, (page - 1) * size))
                result.update(page=page, pages=pages, records=[dict(row) for row in rows])
            return result

    def _backfill_on_login(self, db, member, ip):
        # Called only from authenticated login transactions, never session reads,
        # link changes or sync renewals. Competing logins share the write lock.
        if not ip or not db.execute("""SELECT 1 FROM registration_backfills b
                WHERE member=? AND created IS NULL AND NOT EXISTS (
                    SELECT 1 FROM registration_origins o WHERE o.member=b.member)""", (member,)).fetchone():
            return
        country, city = self.regions.country_city(ip)
        db.execute("""UPDATE registration_backfills SET created=?,ip=?,country=?,city=?
                      WHERE member=? AND created IS NULL""", (int(self.clock()), ip, country, city, member))

    def _record_registration(self, db, member, method, ip):
        # Start the first visit in the registration transaction, even across midnight.
        now = int(self.clock())
        db.execute("""INSERT INTO registrations(member,day)
                      VALUES(?,date(?, 'unixepoch', '+8 hours'))""", (member, now))
        country, city = self.regions.country_city(ip)
        db.execute("""INSERT INTO registration_origins(member,created,method,ip,country,city)
                      VALUES(?,?,?,?,?,?)""", (member, now, method, ip, country, city))
        db.execute("INSERT INTO star_invites VALUES(?,?)", (member, now))

    def _email_cipher(self, token=""):
        # Session prefill needs the raw cookie. Only submitted addresses can be opened by the inbox.
        purpose = "prefill/" + token if token else "delivery"
        return star_grants.AESGCM(bytes.fromhex(self._index("feedback-email/v1/" + purpose)))

    def _seal_email(self, email, binding, token=""):
        if not email:
            return None
        if not star_grants.AESGCM:
            raise DiscoveryError("feedback_email_unavailable", "暂时无法加密邮箱。", "请清空邮箱后重试。", field="email", status=503)
        nonce = secrets.token_bytes(12)
        return nonce + self._email_cipher(token).encrypt(nonce, email.encode(), binding.encode())

    def _open_email(self, sealed, binding, token=""):
        if not sealed or not star_grants.AESGCM:
            return None
        try:
            return self._email_cipher(token).decrypt(sealed[:12], sealed[12:], binding.encode()).decode()
        except (star_grants.InvalidTag, ValueError):
            raise DiscoveryError("email_unavailable", "无法读取反馈邮箱。", "请检查账号库与密钥是否匹配。", status=503) from None

    def _feedback(self, data, token, context, address, guest=""):
        key, text = data.get("requestKey"), data.get("message")
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key):
            raise DiscoveryError("feedback_key", "反馈提交标识无效。", "请重新打开反馈窗口再试。", field="requestKey")
        if not isinstance(text, str) or not text.strip():
            raise DiscoveryError("feedback_empty", "反馈内容不能为空。", "请写下建议再提交。", field="message")
        text = text.strip()
        if len(text) > 500:
            raise DiscoveryError("feedback_long", "反馈超过了 500 字。", "请精简后再提交。", field="message")
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", text):
            raise DiscoveryError("feedback_text", "反馈含有无法显示的字符。", "请删除异常字符再提交。", field="message")
        now = int(self.clock())
        with self._db(write=True) as db:
            member = self._member(db, token, context) if context else None
            uid = member["id"] if member else None
            visitor = self._index("guest/" + guest) if not member and guest else None
            email = data.get("email", "")
            if email != "":
                try:
                    email = _contact(email)
                except DiscoveryError:
                    email = ""
                if not member or "@" not in email or self._index("login/" + email) != member["contact"]:
                    raise DiscoveryError("feedback_email", "邮箱与当前账号的登录邮箱不一致。",
                                         "请填写登录邮箱，或清空邮箱后提交。", field="email")
            old = db.execute("""SELECT f.member,f.message,d.guest,d.email FROM feedback f
                                LEFT JOIN feedback_delivery d ON d.feedback=f.id WHERE f.request_key=?""", (key,)).fetchone()
            if old:
                if (tuple(old)[:3] != (uid, text, visitor)
                        or (self._open_email(old["email"], key) or "") != email):
                    raise DiscoveryError("feedback_conflict", "这次提交的标识已使用。",
                                         "请重新打开反馈窗口并核对内容。", status=409)
                return {"received": True}, None
            # Replays do not spend quota. Keep the temporary counter separate from sign-in.
            bucket = self._index("feedback/" + address)
            db.execute("DELETE FROM attempts WHERE expires<=?", (now,))
            if db.execute("SELECT COUNT(*) FROM attempts WHERE bucket=?", (bucket,)).fetchone()[0] >= 5:
                raise DiscoveryError("rate_limited", "反馈提交过于频繁。", "内容已保留，请 10 分钟后再试。", status=429)
            db.execute("INSERT INTO attempts VALUES (?,?)", (bucket, now + 600))
            fid = db.execute("INSERT INTO feedback(request_key,member,created,message) VALUES (?,?,?,?)",
                             (key, uid, now, text)).lastrowid
            db.execute("INSERT INTO feedback_delivery(feedback,guest,email) VALUES (?,?,?)",
                       (fid, visitor, self._seal_email(email, key)))
        return {"received": True}, None

    @staticmethod
    def _threads(db, rows):
        items = [dict(row) for row in rows[:20]]
        for item in items:
            item["replies"] = [dict(reply) for reply in db.execute(
                "SELECT created,message FROM feedback_replies WHERE feedback=? ORDER BY id", (item["id"],))]
        return {"items": items, "more": len(rows) > 20}

    def feedback_inbox(self, before=None):
        with self._db() as db:
            links = "github_links" in self._stock_tables(db)
            join = "LEFT JOIN github_links g ON g.member=f.member" if links else ""
            login = "'@'||g.login" if links else "NULL"
            rows = db.execute(f"""SELECT f.id, f.created, f.message, COALESCE(l.nickname, {login}) AS author,
                                    f.request_key,d.email,d.demo
                                 FROM feedback f LEFT JOIN login_ids l ON l.member=f.member {join}
                                 LEFT JOIN feedback_delivery d ON d.feedback=f.id
                                 WHERE f.id < ? ORDER BY f.id DESC LIMIT 21""",
                              (before if before is not None else 2**63 - 1,)).fetchall()
            page = self._threads(db, rows)
            for item in page["items"]:
                item["email"] = self._open_email(item["email"], item.pop("request_key"))
                item["demo"] = bool(item["demo"])
            return page

    def my_feedback(self, data, token, context, guest):
        before = data.get("before", 2**63 - 1)
        if set(data) - {"before"} or type(before) is not int or not 0 < before < 2**63:
            raise DiscoveryError("invalid_cursor", "反馈分页位置无效。", "请刷新反馈页。", field="before")
        with self._db() as db:
            email = None
            if context:
                member = self._member(db, token, context)
                rows = db.execute("""SELECT id,created,message FROM feedback
                                     WHERE member=? AND id<? ORDER BY id DESC LIMIT 21""",
                                  (member["id"], before)).fetchall()
                sealed = db.execute("SELECT sealed FROM feedback_prefill WHERE session=?", (_digest(token),)).fetchone()
                if sealed:
                    email = self._open_email(sealed[0], str(member["id"]), token)
            elif guest:
                rows = db.execute("""SELECT f.id,f.created,f.message FROM feedback_delivery d
                                     JOIN feedback f ON f.id=d.feedback
                                     WHERE d.guest=? AND f.member IS NULL AND f.id<? ORDER BY f.id DESC LIMIT 21""",
                                  (self._index("guest/" + guest), before)).fetchall()
            else:
                raise _expired()
            return dict(self._threads(db, rows), email=email)

    def reply_feedback(self, data):
        fid, key, message = data.get("id"), data.get("requestKey"), data.get("message")
        if set(data) - {"id", "requestKey", "message"} or type(fid) is not int or not 0 < fid < 2**63:
            raise DiscoveryError("invalid_thread", "反馈编号无效。", "请重新选择反馈。", field="id")
        if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{32}", key):
            raise DiscoveryError("reply_key", "回复标识无效。", "请刷新后重试。", field="requestKey")
        if not isinstance(message, str) or not message.strip():
            raise DiscoveryError("empty_reply", "回复不能为空。", "请填写回复内容。", field="message")
        message = message.strip()
        if len(message) > 1000 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]", message):
            raise DiscoveryError("invalid_reply", "回复超过 1000 字或含无效字符。", "请精简并删除无效字符。", field="message")
        with self._db(write=True) as db:
            thread = db.execute("""SELECT f.member,d.guest,d.demo FROM feedback f
                                   LEFT JOIN feedback_delivery d ON d.feedback=f.id WHERE f.id=?""", (fid,)).fetchone()
            if not thread:
                raise DiscoveryError("missing_feedback", "找不到这条反馈。", "请刷新收件箱。", status=404)
            if not any(thread):
                raise DiscoveryError("no_recipient", "这条旧反馈没有可接收回复的账号或浏览器。",
                                     "请保留原反馈供参考。", status=409)
            row = db.execute("SELECT feedback,created,message FROM feedback_replies WHERE request_key=?", (key,)).fetchone()
            if row:
                if row["feedback"] != fid or row["message"] != message:
                    raise DiscoveryError("reply_conflict", "回复标识已使用。", "请刷新核对回复。", status=409)
                created = row["created"]
            else:
                created = int(self.clock())
                db.execute("INSERT INTO feedback_replies(feedback,request_key,created,message) VALUES (?,?,?,?)",
                           (fid, key, created, message))
            return {"created": created, "message": message}

    def _throttle(self, action, address, name):
        now = int(self.clock())
        if action == "register":
            limits = [("signup/" + address, 5, 3600)]
        elif action == "github":
            limits = [("github/" + address, 30, 600)]
        else:
            limits = [("ip/" + address, 25, 600), ("name/" + name.lower(), 8, 600)]
        with self._db(write=True) as db:
            db.execute("DELETE FROM attempts WHERE expires<=?", (now,))
            for key, limit, window in limits:
                bucket = _digest(key)
                if db.execute("SELECT count(*) FROM attempts WHERE bucket=?", (bucket,)).fetchone()[0] >= limit:
                    raise DiscoveryError("rate_limited", "刚才的操作过于频繁。",
                                         "请在一小时后再注册。" if action == "register" else "请在 10 分钟后再试。", status=429)
                db.execute("INSERT INTO attempts VALUES (?,?)", (bucket, now + window))

    def _member(self, db, token, context=None):
        now = int(self.clock())
        if context is not None and not hmac.compare_digest(_digest("form/" + token), context):
            raise _expired()
        row = db.execute("""SELECT m.*, l.contact, l.nickname FROM sessions s JOIN members m ON m.id=s.member
                            JOIN session_deadlines d ON d.session=s.digest
                            LEFT JOIN login_ids l ON l.member=m.id WHERE s.digest=? AND d.expires>?""",
                         (_digest(token), now)).fetchone()
        if not row or (row["contact"] is None and not row["name"].startswith("@")):
            raise _expired()
        self._check_legacy_contact(db, row["id"], row["contact"])
        return row

    def _owner_link(self, link):
        return bool(link and re.fullmatch(r"[1-9][0-9]*", self.owner_github_id)
                    and self.owner_github_id == str(link["github_id"]))

    def is_owner(self, token):
        """Check the current session and binding at the point of access, never a client hint."""
        if not token or not self.github.enabled or not self.owner_github_id:
            return False
        with self._db() as db:
            try:
                member = self._member(db, token)
            except DiscoveryError:
                return False
            link = db.execute("SELECT github_id FROM github_links WHERE member=?", (member["id"],)).fetchone()
            return self._owner_link(link)

    def _state(self, db, member, token):
        saved = db.execute("SELECT project FROM favorites WHERE member=? ORDER BY project", (member["id"],))
        profile = db.execute("SELECT nickname, contact FROM login_ids WHERE member=?", (member["id"],)).fetchone()
        legacy = bool(profile and self._check_legacy_contact(db, member["id"], profile["contact"]))
        state = {"user": profile["nickname"] if profile else member["name"], "favorites": [r[0] for r in saved],
                 "accountKey": self._index("account/" + member["name"]), "context": _digest("form/" + token)}
        if self.github.enabled:
            state["githubEnabled"] = True
            state["githubSyncAvailable"] = self.github.sync_available
            uid = member["id"]
            link = db.execute("SELECT * FROM github_links WHERE member=?", (uid,)).fetchone()
            if link:
                if self._owner_link(link):
                    state["showManagement"] = True
                sent = db.execute("SELECT project FROM github_sent WHERE member=? ORDER BY project", (uid,))
                grant, _ = self._grant(db, token, uid, link["github_id"])
                state["github"] = {"login": link["login"], "only": legacy or member["name"].startswith("@"),
                                   "syncAvailable": self.github.sync_available,
                                   "connected": bool(grant), "syncUntil": grant.expires if grant else None,
                                   "synced": [r[0] for r in sent]}
                if legacy:
                    state["github"]["legacy"] = True
        return state

    def _guest(self):
        return dict(GUEST, githubEnabled=True, githubSyncAvailable=self.github.sync_available) if self.github.enabled else GUEST

    def session(self, token):
        if not token:
            return self._guest()
        with self._db() as db:
            try:
                return self._state(db, self._member(db, token), token)
            except DiscoveryError:
                if db.execute("SELECT 1 FROM migration_prompts WHERE digest=? AND expires>?",
                              (_digest(token), int(self.clock()))).fetchone():
                    return dict(self._guest(), needsContact=True)
                return self._guest()

    def _issue(self, db, member, previous):
        now, token = int(self.clock()), secrets.token_urlsafe(32)
        uid = member["id"]
        if self.github.enabled:
            db.execute("DELETE FROM github_grants WHERE expires<=?", (now,))
        db.execute("""DELETE FROM sessions WHERE digest=? OR digest IN
                      (SELECT session FROM session_deadlines WHERE expires<=?)""", (_digest(previous), now))
        db.execute("DELETE FROM migration_prompts WHERE expires<=? OR member=? OR digest=?",
                   (now, uid, _digest(previous)))
        db.execute("""DELETE FROM sessions WHERE digest IN
                      (SELECT digest FROM sessions WHERE member=? ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET 4)""",
                   (uid,))
        db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (_digest(token), uid, now, now))
        db.execute("INSERT INTO session_deadlines(session, expires) VALUES (?,?)", (_digest(token), now + LIFETIME))
        self.github.discard(session=previous)
        return self._state(db, member, token), token

    def _confirm_password(self, member, data, address):
        if not member["contact"] or member["contact"].startswith(LEGACY_GITHUB):
            raise DiscoveryError("github_unlink_required_login", "GitHub 是当前账号唯一的登录方式。",
                                 "请保留关联。如只想停止同步，请在账号设置中关闭 Star 同步。", status=403)
        password = data.get("password")
        if (not isinstance(password, str) or not 1 <= len(password) <= 128
                or re.search(r"[\ud800-\udfff]", password) or member["name"].startswith("@")):
            raise DiscoveryError("password_required", "请填写当前本站密码。", "核对密码后再继续。", field="password")
        self._throttle("login", address, member["contact"] or member["name"])
        if not self.slots.acquire(blocking=False):
            raise DiscoveryError("account_busy", "正在处理其他登录请求。", "请稍后再试。", status=429)
        try:
            if not hmac.compare_digest(_derive(password, member["salt"], member["rounds"]), member["verifier"]):
                raise DiscoveryError("wrong_password", "本站密码不正确。", "请核对后重试。", field="password")
        finally:
            self.slots.release()

    def _verify_login(self, member, password, action):
        check = _derive(password, member["salt"] if member else self.dummy, member["rounds"] if member else ROUNDS)
        if not hmac.compare_digest(check, member["verifier"] if member else bytes(32)) or not member:
            raise _invalid_login(action)

    @staticmethod
    def _legacy_candidate(db, *, name=None, uid=None):
        # Both checks exclude prior password migrations and pre-existing GitHub links.
        return db.execute("""SELECT m.* FROM members m LEFT JOIN login_ids l ON l.member=m.id
                             LEFT JOIN github_links g ON g.member=m.id
                             WHERE (m.name=? OR m.id=?) AND l.member IS NULL AND g.member IS NULL""",
                          (name, uid)).fetchone()

    def _legacy_version(self, member):
        # Bind the short-lived proof to the exact password record, without retaining it.
        return self._index("legacy-proof/{}/{}/{}/{}/{}".format(
            member["id"], member["name"], member["rounds"], member["salt"].hex(), member["verifier"].hex()))

    def _begin_legacy_github(self, data, token, context, address):
        sync = data.get("withStarSync") is True
        if (data.keys() - {"legacy", "username", "password", "withStarSync"}
                or ("withStarSync" in data and not sync) or (self.github.sync_available and not sync)):
            raise DiscoveryError("unexpected_fields", "原账号关联请求的授权选项不正确。", "请刷新页面后重新授权。")
        if context or self.session(token)["user"]:
            raise _expired()
        name, password = data.get("username"), data.get("password")
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise DiscoveryError("invalid_name", "原用户名格式不正确。",
                                 "请用 3 至 24 个汉字、日文假名、韩文、英语或西班牙语字母、数字、下划线或短横线。", field="username")
        if not isinstance(password, str) or not 1 <= len(password) <= 128 or re.search(r"[\ud800-\udfff]", password):
            raise DiscoveryError("invalid_password", "原密码为空或格式不正确。", "请填写原账号密码。", field="password")
        self._throttle("migrate", address, name)
        if not self.slots.acquire(blocking=False):
            raise DiscoveryError("account_busy", "正在处理其他登录请求。", "请稍后再试。", status=429)
        try:
            with self._db() as db:
                member = self._legacy_candidate(db, name=name)
            self._verify_login(member, password, "migrate")
        finally:
            self.slots.release()
        return self.github.begin(token, member["id"], purpose="legacy_sync" if sync else "legacy",
                                 legacy_version=self._legacy_version(member))

    def begin_github(self, data, token, context, address):
        self.require_github()
        if data.get("legacy") is True:
            return self._begin_legacy_github(data, token, context, address)
        # Older clients never displayed the sync notice. Keep their requests sign-in only.
        sync_only = data.get("sync") is True
        combined = data.get("withStarSync") is True
        allowed = {"sync"} if sync_only else {"password", "withStarSync"} if combined else {"password"}
        if data.keys() - allowed:
            raise DiscoveryError("unexpected_fields", "授权请求包含多余字段。", "请刷新页面后重试。")
        self._throttle("github", address, "")
        uid = None
        if context:
            with self._db() as db:
                member = self._member(db, token, context)
                uid = member["id"]
                linked = db.execute("SELECT 1 FROM github_links WHERE member=?", (uid,)).fetchone()
            if linked and combined:
                raise DiscoveryError("github_sync_mismatch", "此账号已关联 GitHub。",
                                     "请刷新页面，在当前账号中设置同步。", status=403)
            if not linked:
                if sync_only:
                    raise DiscoveryError("github_sync_mismatch", "当前账号尚未关联 GitHub，同步未开启。",
                                         "请先在账号中关联 GitHub。", status=403)
                self._confirm_password(member, data, address)
        elif self.session(token)["user"] or sync_only or "password" in data:
            raise _expired()
        purpose = "sync" if sync_only else "login_sync" if combined else "login"
        return self.github.begin(token, uid, purpose=purpose)

    def _store_grant(self, db, token, uid, github_id, grant):
        session = db.execute("""SELECT d.expires FROM sessions s JOIN session_deadlines d ON d.session=s.digest
                                WHERE s.digest=? AND s.member=?""",
                             (_digest(token), uid)).fetchone()
        if not session:
            raise expired()
        grant = grant.limit(session["expires"])
        if grant.expires <= self.clock():
            raise expired()
        sealed = star_grants.seal(grant, self.key, token, self.github.sync_id, uid, github_id)
        db.execute("DELETE FROM github_grants WHERE expires<=?", (int(self.clock()),))
        db.execute("INSERT OR REPLACE INTO github_grants VALUES (?,?,?,?,?)",
                   (_digest(token), uid, github_id, grant.expires, sealed))

    def finish_github(self, data, token, proof, *, registration_ip=""):
        self.require_github()
        if set(data) != {"state", "code"}:
            raise expired()
        flow = self.github.consume(data["state"], proof, token)
        expected = flow.member
        github_id, login, grant = self.github.exchange(data["code"], flow.verifier, sync=flow.sync)
        with self._db(write=True) as db:
            if flow.sync:
                self.github.confirm_sync(flow, data["state"])
            if flow.purpose == "sync":
                # Settings can only authorize the existing, already-linked session.
                member = self._member(db, token)
                if member["id"] != expected:
                    raise expired()
                linked = db.execute("SELECT github_id FROM github_links WHERE member=?", (expected,)).fetchone()
                if not linked or linked[0] != github_id:
                    raise DiscoveryError("github_sync_mismatch", "这次授权的 GitHub 账号与已关联的账号不同，同步未开启。",
                                         "请切换到已关联的 GitHub 账号后再试。", status=403)
                self._store_grant(db, token, expected, github_id, grant)
                return self._state(db, member, token), None

            link = db.execute("SELECT member FROM github_links WHERE github_id=?", (github_id,)).fetchone()
            if flow.legacy:
                member = self._legacy_candidate(db, uid=expected)
                if (not member or flow.expires <= self.clock() or not flow.legacy_version
                        or not hmac.compare_digest(flow.legacy_version, self._legacy_version(member))):
                    raise expired()
                if link:
                    raise DiscoveryError("github_conflict", "该 GitHub 账号已关联其他本站账号。",
                                         "未修改原账号。请换用未关联的 GitHub 账号，或补充手机号或邮箱。", status=409)
                db.execute("INSERT INTO login_ids(member,contact,nickname) VALUES(?,?,?)",
                           (expected, self._legacy_contact(expected, github_id), member["name"]))
                db.execute("DELETE FROM attempts WHERE bucket=?", (_digest("name/" + member["name"].lower()),))
            elif expected is not None:
                member = self._member(db, token)
                if member["id"] != expected:
                    raise expired()
                current = db.execute("SELECT github_id FROM github_links WHERE member=?", (expected,)).fetchone()
                if (current and current[0] != github_id) or (link and link[0] != expected):
                    raise DiscoveryError("github_conflict", "GitHub 与本站账号的关联不匹配。",
                                         "未更改关联。请用原账号重新登录，或先解除原有关联。", status=409)
            else:
                if link:
                    uid = link[0]
                else:
                    # The @ namespace cannot be registered or used for password login.
                    uid = db.execute("INSERT INTO members(name,salt,verifier,rounds) VALUES(?,?,?,?)",
                                     ("@" + str(github_id), secrets.token_bytes(16), secrets.token_bytes(32),
                                      ROUNDS)).lastrowid
                    self._record_registration(db, uid, "github", registration_ip)
                member = db.execute("SELECT * FROM members WHERE id=?", (uid,)).fetchone()
                if not member["name"].startswith("@") and not db.execute(
                        "SELECT 1 FROM login_ids WHERE member=?", (uid,)).fetchone():
                    raise DiscoveryError("github_migrate", "请先补充本站登录方式。",
                                         "请返回登录页，点「以前用用户名登录？」后再继续。", status=403)
            uid = member["id"]
            if not link:
                db.execute("INSERT INTO github_links VALUES(?,?,?)", (uid, github_id, login))
                db.execute("DELETE FROM sessions WHERE member=?", (uid,))
                self.github.discard(member_id=uid)
            else:
                db.execute("UPDATE github_links SET login=? WHERE member=?", (login, uid))
            state, cookie = self._issue(db, member, token)
            if flow.sync:
                # Link, rotate the session and bind the grant atomically. No Star is sent here.
                self._store_grant(db, cookie, uid, github_id, grant)
                state = self._state(db, member, cookie)
            if flow.legacy or (expected is None and link):
                self._backfill_on_login(db, uid, registration_ip)
            return state, cookie

    def _grant(self, db, token, uid, github_id):
        if not self.github.sync_available:
            return None, None
        row = db.execute("""SELECT * FROM github_grants
                            WHERE session=? AND member=? AND github_id=? AND expires>?""",
                         (_digest(token), uid, github_id, int(self.clock()))).fetchone()
        if not row:
            return None, None
        return star_grants.unseal(row, self.key, token, self.github.sync_id), row["sealed"]

    def _rotate(self, token, uid, github_id, previous, grant):
        # Never restore a disconnected session or overwrite a newer authorization.
        sealed = star_grants.seal(grant, self.key, token, self.github.sync_id, uid, github_id)
        with self._db(write=True) as db:
            if grant.expires <= self.clock() or not db.execute(
                    """UPDATE github_grants SET expires=?, sealed=?
                       WHERE session=? AND member=? AND github_id=? AND sealed=? AND expires>?""",
                    (grant.expires, sealed, _digest(token), uid, github_id, previous, int(self.clock()))).rowcount:
                raise expired()
        return sealed

    def _grant_current(self, token, sealed):
        with self._db() as db:
            return bool(db.execute("""SELECT 1 FROM github_grants
                                      WHERE session=? AND sealed=? AND expires>?""",
                                   (_digest(token), sealed, int(self.clock()))).fetchone())

    def _renew_grant(self, token, uid, github_id, grant, sealed):
        if grant.renew_at <= self.clock():
            grant = self.github.refresh(grant)
            # Preserve a rotated credential before the identity check so it can be retried.
            sealed = self._rotate(token, uid, github_id, sealed, grant)
        return grant, sealed

    def _confirm_grant(self, token, uid, github_id, grant, sealed):
        if grant.pending:
            if self.github.profile(grant.access)[0] != github_id:
                raise expired()
            grant = replace(grant, pending=False)
            sealed = self._rotate(token, uid, github_id, sealed, grant)
        return grant, sealed

    def _sync_star(self, repo, token, uid, github_id, grant, sealed):
        def current():
            return self._grant_current(token, sealed)

        try:
            grant, sealed = self._renew_grant(token, uid, github_id, grant, sealed)
            grant, sealed = self._confirm_grant(token, uid, github_id, grant, sealed)
            status = self.github.star(repo, grant.access, current) if current() else "expired"
        except DiscoveryError as error:
            if error.status == 503 and current():
                return "retry"
            status = "expired"
        if status == "expired":
            with self._db(write=True) as db:
                db.execute("DELETE FROM github_grants WHERE session=? AND sealed=?", (_digest(token), sealed))
        return status

    def _star(self, project, token, context, *, support_only=False):
        with self._db() as db:
            uid = self._member(db, token, context)["id"]
        repo = self.repository(project) if isinstance(project, str) and re.fullmatch(r"[\w.-]{1,160}", project) else None
        if not repo or (support_only and (project != INVITE_PROJECT or repo.lower() != INVITE_REPOSITORY)):
            raise DiscoveryError("unknown_project", "项目不在公开目录中。", "请刷新项目列表后再试。", field="project")
        key = (uid, project)
        # Different projects share a single-use refresh token. Serialize by
        # member, keeping all GitHub I/O outside SQLite transactions.
        with self.star_locks[uid % len(self.star_locks)]:
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                # The invitation is a GitHub-only action. Never create or remove a saved project here.
                if support_only:
                    # The member chose yes even if their grant expired or GitHub times out.
                    self._close_usage_invite(db, uid)
                else:
                    db.execute("INSERT OR IGNORE INTO favorites VALUES (?,?)", key)
                    if db.execute("SELECT 1 FROM github_sent WHERE member=? AND project=?", key).fetchone():
                        return dict(self._state(db, member, token), sync="synced"), None
                link = db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()
                if not link:
                    return dict(self._state(db, member, token), sync="expired"), None
                grant, sealed = self._grant(db, token, uid, link[0])
                if not grant:
                    db.execute("DELETE FROM github_grants WHERE session=?", (_digest(token),))
                    return dict(self._state(db, member, token), sync="expired"), None
                # Order the exposure before the GitHub read and write, even within one second.
                observed = (project == INVITE_PROJECT and repo.lower() == INVITE_REPOSITORY and db.execute(
                    """SELECT 1 FROM star_reminder_results WHERE member=? AND binding=?
                       AND shown IS NOT NULL AND starred IS NULL""",
                    (uid, self._reminder_binding(uid, link[0]))).fetchone())
            status = self._sync_star(repo, token, uid, link[0], grant, sealed)
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                if status == "created":
                    if observed:
                        db.execute("""UPDATE star_reminder_results SET starred=? WHERE member=? AND starred IS NULL
                                      AND EXISTS (SELECT 1 FROM github_links WHERE member=? AND github_id=?)""",
                                   (int(self.clock()), uid, uid, link[0]))
                    status = "synced"
                if status == "synced":
                    if project == INVITE_PROJECT and not support_only:
                        self._close_usage_invite(db, uid)
                    # Only an existing favorite can receive a sync receipt, including after an invitation.
                    db.execute("""INSERT OR IGNORE INTO github_sent
                                  SELECT f.member, f.project FROM favorites f JOIN github_links g ON g.member=f.member
                                  WHERE f.member=? AND f.project=? AND g.github_id=?""", key + (link[0],))
                return dict(self._state(db, member, token), sync=status), None

    def _reminder_binding(self, uid, github_id):
        return self._index(f"reminder-account/{uid}/{github_id}")

    def _reminder_event(self, data, token, context):
        self.require_github()
        event, receipt = data.get("event"), data.get("receipt")
        if event not in ("shown", "clicked"):
            raise DiscoveryError("invalid_reminder_event", "提醒记录只接受显示或点击。",
                                 "请刷新页面后重试。", field="event")
        with self._db(write=True) as db:
            uid = self._member(db, token, context or "")["id"]
            row = db.execute("""SELECT claimed,binding,github_id FROM star_reminders
                                JOIN star_reminder_results USING(member) JOIN github_links USING(member)
                                WHERE member=? AND skipped=0 AND claimed IS NOT NULL""", (uid,)).fetchone()
            now = int(self.clock())
            if (not row or not isinstance(receipt, str) or not re.fullmatch("[a-f0-9]{64}", receipt)
                    or not 0 <= now - row["claimed"] <= DAY
                    or row["binding"] != self._reminder_binding(uid, row["github_id"])
                    or not hmac.compare_digest(receipt, self._index(
                        f"reminder/{row['binding']}/{context}/{row['claimed']}"))):
                raise DiscoveryError("invalid_reminder_receipt", "提醒凭据无效或已过期。",
                                     "本次未记入统计，无需重复点星。", field="receipt", status=403)
            # A visible primary-button click can arrive before the display request.
            db.execute("""UPDATE star_reminder_results SET shown=coalesce(shown,?), clicked=coalesce(clicked,?)
                          WHERE member=?""", (now, now if event == "clicked" else None, uid))
        return {"recorded": True}, None

    def reminder_report(self):
        with self._db() as db:
            data = dict(db.execute("""SELECT count(*) AS total, count(*) FILTER (WHERE claimed IS NULL) AS pending,
                       count(*) FILTER (WHERE claimed IS NOT NULL AND skipped=0 AND shown IS NULL) AS unconfirmed,
                       count(*) FILTER (WHERE skipped=1) AS skipped, count(shown) AS shown, count(clicked) AS clicked,
                       count(starred) AS starred, min(shown) FILTER (WHERE starred IS NULL) AS waiting,
                       (SELECT checked FROM star_reminder_checks WHERE id=1) AS checked
                       FROM star_reminder_results JOIN star_reminders USING(member)""").fetchone())
        checked = data.pop("checked")
        data["checkedAt"] = datetime.fromtimestamp(checked, BEIJING).isoformat(timespec="seconds") if checked else None
        waiting = data.pop("waiting")
        data["delayed"] = bool(waiting and self.clock() - max(checked or 0, waiting) > 1800)
        return data

    def reminder_since(self):
        with self._db() as db:
            return db.execute("SELECT min(shown) FROM star_reminder_results WHERE starred IS NULL").fetchone()[0]

    def confirm_reminders(self, stars, checked):
        # GitHub activity stays in memory. Keep only matched timestamps, never the event feed.
        with self._db(write=True) as db:
            updates = []
            for uid, github_id, binding, shown in db.execute(
                    """SELECT member,github_id,binding,shown FROM star_reminder_results JOIN github_links USING(member)
                       WHERE shown IS NOT NULL AND starred IS NULL"""):
                instant = stars.get(github_id)
                if (instant and shown < instant <= checked and
                        binding == self._reminder_binding(uid, github_id)):
                    updates.append((instant, uid))
            db.executemany("UPDATE star_reminder_results SET starred=? WHERE member=? AND starred IS NULL", updates)
            db.execute("INSERT OR REPLACE INTO star_reminder_checks VALUES(1,?)", (checked,))
        return len(updates)

    @staticmethod
    def _close_usage_invite(db, uid):
        return db.execute("INSERT OR IGNORE INTO star_usage_closed(member) VALUES(?)", (uid,)).rowcount == 1

    def _usage_eligible(self, db, member, state):
        if (not member["name"].startswith("@") or not state.get("github") or state.get("showManagement")
                or INVITE_PROJECT in state["favorites"] or INVITE_PROJECT in state["github"]["synced"]):
            return False
        # An old NULL only proves the first invitation ended. Exclude all known positive
        # choices, and leave pending manual invitations to their original delivery path.
        row = db.execute("""SELECT g.github_id FROM github_links g
                            JOIN star_invites i USING(member)
                            LEFT JOIN star_usage_closed c USING(member)
                            LEFT JOIN star_reminders r USING(member)
                            LEFT JOIN star_reminder_results s USING(member)
                            WHERE g.member=? AND i.last_seen IS NULL AND c.member IS NULL
                              AND (r.member IS NULL OR r.claimed IS NOT NULL)
                              AND coalesce(s.skipped,0)=0 AND s.clicked IS NULL AND s.starred IS NULL""",
                         (member["id"],)).fetchone()
        if not row:
            return False
        # Only use an already available snapshot. Never request a user's GitHub data here.
        _, stars = self._registration_star_check()
        return stars is None or row[0] not in stars

    def _star_invite(self, data, token, context, *, usage=False):
        if "afterSync" in data and data["afterSync"] is not True:
            raise DiscoveryError("invalid_after_sync", "同步完成标记只能为 true。",
                                 "普通访问请省略 afterSync，刷新页面后再试。", field="afterSync")
        # The catalog exposes only the normalized owner/repository key of a published project.
        target = self.repository(INVITE_PROJECT)
        with self._db(write=True) as db:
            member = self._member(db, token, context or "")
            uid = member["id"]
            state = dict(self._state(db, member, token), starInvite=False, starInviteDone=False)
            if usage:
                state["starInvite"] = bool(target and target.lower() == INVITE_REPOSITORY
                                           and self._usage_eligible(db, member, state)
                                           and self._close_usage_invite(db, uid))
                return state, None
            previous = db.execute("SELECT last_seen FROM star_invites WHERE member=?", (uid,)).fetchone()
            if previous and previous[0] is None:
                # Only current clients can present a GitHub-specific follow-up. An
                # atomic claim under BEGIN IMMEDIATE covers multiple tabs/devices.
                if (data.get("githubReminder") is True and self.github.enabled and not state.get("showManagement")
                        and member["name"].startswith("@") and state.get("github")
                        and target and target.lower() == INVITE_REPOSITORY):
                    now = int(self.clock())
                    claimed = db.execute("UPDATE star_reminders SET claimed=? WHERE member=? AND claimed IS NULL",
                                         (now, uid)).rowcount
                    if claimed:
                        skipped = INVITE_PROJECT in state["github"]["synced"]
                        link = db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()
                        binding = self._reminder_binding(uid, link[0])
                        db.execute("""INSERT INTO star_reminder_results(member,binding,skipped) VALUES(?,?,?)
                                      ON CONFLICT(member) DO UPDATE SET binding=excluded.binding, skipped=excluded.skipped""",
                                   (uid, binding, skipped))
                        if not skipped:
                            state.update(starInvite=True, githubReminder=True,
                                         reminderReceipt=self._index(f"reminder/{binding}/{context}/{now}"))
                    elif self._usage_eligible(db, member, state):
                        state["usageInvite"] = True
                state["starInviteDone"] = True
                return state, None
            saved = INVITE_PROJECT in state["favorites"]
            if not saved and (not target or target.lower() != INVITE_REPOSITORY):
                return state, None
            now = int(self.clock())
            if previous:
                due = now - previous[0] >= INVITE_GAP
            else:
                # A previous sign-in can establish an earlier visit even on the signup day.
                # A date alone cannot distinguish two visits in the same day.
                registered = db.execute("SELECT day FROM registrations WHERE member=?", (uid,)).fetchone()
                prior = db.execute("SELECT 1 FROM sessions WHERE member=? AND created<=? LIMIT 1",
                                   (uid, now - INVITE_GAP)).fetchone()
                due = bool(prior) or not registered or registered[0] < datetime.fromtimestamp(now, BEIJING).date().isoformat()
            if not saved and not due and data.get("afterSync") and state.get("github", {}).get("connected"):
                link = db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()
                grant, _ = self._grant(db, token, uid, link[0])
                due = bool(grant and not grant.pending)
            state["starInvite"] = due and not saved
            state["starInviteDone"] = saved or due
            if saved:
                self._close_usage_invite(db, uid)
            db.execute("""INSERT INTO star_invites(member,last_seen) VALUES(?,?)
                          ON CONFLICT(member) DO UPDATE SET last_seen=excluded.last_seen""",
                       (uid, None if saved or due else now))
            return state, None

    def post(self, action, data, token, context, address, *, registration_ip=None, guest=""):
        fields = {"login": {"contact", "password"}, "register": {"username", "contact", "password"},
                  "migrate": {"username", "contact", "password"},
                  "password": {"password", "newPassword"}, "logout": set(), "favorite": {"project", "saved"},
                  "star-event": {"event", "receipt"}, "star-usage": set(), "star-intent": set(),
                  "star-invite": {"afterSync", "githubReminder"}, "feedback": {"requestKey", "message", "email"},
                  "github/star": {"project"}, "github/support": set(),
                  "github/unlink": {"password"}, "github/disconnect": set()}
        if action not in fields:
            raise DiscoveryError("unknown_account_action", "没有这个账号操作。", "请刷新页面。", status=404)
        if data.keys() - fields[action]:
            raise DiscoveryError("unexpected_fields", "请求中含有不支持的账号字段。", "请刷新页面后重新提交。")
        if action.startswith("github/"):
            self.require_github()
        if action == "feedback":
            return self._feedback(data, token, context, address, guest)
        if action == "star-event":
            return self._reminder_event(data, token, context)
        if action == "star-intent":
            # No sync grant: the primary button opens GitHub directly. Remember the
            # choice, never infer that the member actually starred the repository.
            with self._db(write=True) as db:
                member = self._member(db, token, context or "")
                self._close_usage_invite(db, member["id"])
            return {"recorded": True}, None
        if action == "star-usage":
            return self._star_invite(data, token, context, usage=True)
        if action == "star-invite":
            return self._star_invite(data, token, context)
        if action == "github/star":
            return self._star(data.get("project"), token, context)
        if action == "github/support":
            return self._star(INVITE_PROJECT, token, context, support_only=True)
        if action == "github/disconnect":
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                db.execute("DELETE FROM github_grants WHERE session=?", (_digest(token),))
                self.github.discard(session=token)
                return self._state(db, member, token), None
        if action == "github/unlink":
            with self._db() as db:
                member = self._member(db, token, context)
            self._confirm_password(member, data, address)
            with self._db(write=True) as db:
                uid = self._member(db, token, context)["id"]
                db.execute("DELETE FROM github_links WHERE member=?", (uid,))
                db.execute("DELETE FROM sessions WHERE member=?", (uid,))
                self.github.discard(member_id=uid)
                return self._issue(db, member, token)
        if action in ("logout", "favorite"):
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                if action == "logout":
                    db.execute("DELETE FROM sessions WHERE digest=?", (_digest(token),))
                    self.github.discard(session=token)
                    return self._guest(), ""
                project = data.get("project")
                if not isinstance(project, str) or not re.fullmatch(r"[\w.-]{1,160}", project) or not self.published(project):
                    raise DiscoveryError("unknown_project", "项目不在公开目录中。", "请刷新项目列表后再试。", field="project")
                if type(data.get("saved")) is not bool:
                    raise DiscoveryError("invalid_favorite", "未指定是否保留 Star。", "请重新点击 Star 按钮。", field="saved")
                statement = "INSERT OR IGNORE INTO favorites VALUES (?,?)" if data["saved"] else (
                    "DELETE FROM favorites WHERE member=? AND project=?")
                db.execute(statement, (member["id"], project))
                return self._state(db, member, token), None

        return self._authenticate(action, data, token, context, address, registration_ip or address)

    def _authenticate(self, action, data, token, context, address, registration_ip):
        signup, migrate, change = action == "register", action == "migrate", action == "password"
        name = data.get("username")
        if signup or migrate:
            label = "昵称" if signup else "原用户名"
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise DiscoveryError("invalid_name", label + "格式不正确。",
                                     "请用 3 至 24 个汉字、日文假名、韩文、英语或西班牙语字母、数字、下划线或短横线。", field="username")
            if signup and name.lower() in RESERVED:
                raise DiscoveryError("unavailable_name", "这个昵称无法用于注册。", "请换一个昵称。", field="username", status=409)
            if signup and _phone(name):
                raise DiscoveryError("phone_nickname", "请勿用手机号做昵称。", "请换一个昵称。", field="username")
            if signup and "contact" not in data:
                raise DiscoveryError("invalid_contact", "注册需要手机号或邮箱。",
                                     "请填写一项常用的登录方式。没有输入框时请先刷新页面。", field="contact")
        if change:
            with self._db() as db:
                member = self._member(db, token, context)
                name, contact = member["nickname"], member["contact"]
                if not contact or contact.startswith(LEGACY_GITHUB):
                    raise _expired()
        else:
            contact = self._index("login/" + _contact(data.get("contact")))
        password = data.get("password")
        if not isinstance(password, str) or not password or len(password) > 128 or re.search(r"[\ud800-\udfff]", password):
            raise DiscoveryError("invalid_password", "密码为空或格式不正确。", "请输入不超过 128 个字符的密码。", field="password")
        new = data.get("newPassword") if change else password
        field = "newPassword" if change else "password"
        if signup or change:
            _password(new, name, field)
        if signup or change or migrate:
            try:
                same = self._index("login/" + _contact(new)) == contact
            except DiscoveryError:
                same = False
            if same:
                raise DiscoveryError("password_contact", "密码与登录方式相同。",
                                     "请改用另一个手机号或邮箱。" if migrate else "请换一个不同的密码。",
                                     field="contact" if migrate else field)

        # Throttle each canonical identifier, including guesses for unknown accounts.
        bucket = name if migrate else contact
        self._throttle(action, address, bucket)
        if not self.slots.acquire(blocking=False):
            raise DiscoveryError("account_busy", "正在处理其他登录请求。", "请稍后再试。", status=429)
        try:
            if not signup:
                if not change:
                    with self._db() as db:
                        if migrate:
                            member = db.execute("""SELECT m.* FROM members m LEFT JOIN login_ids l ON m.id=l.member
                                                   WHERE m.name=? AND l.member IS NULL""", (name,)).fetchone()
                        else:
                            member = db.execute("""SELECT m.* FROM login_ids l JOIN members m ON m.id=l.member
                                                   WHERE l.contact=?""", (contact,)).fetchone()
                self._verify_login(member, password, action)
            if signup or change:
                salt = secrets.token_bytes(16)
                verifier = _derive(new, salt, ROUNDS)

            # Commit the identifier, registration, and session together. Never
            # hold a write lock while deriving passwords.
            with self._db(write=True) as db:
                if signup:
                    # Non-registrable namespace, separate from legacy names and GitHub.
                    uid = db.execute("INSERT INTO members(name,salt,verifier,rounds) VALUES(?,?,?,?)",
                                     ("~" + secrets.token_hex(16), salt, verifier, ROUNDS)).lastrowid
                    member = db.execute("SELECT * FROM members WHERE id=?", (uid,)).fetchone()
                    self._record_registration(db, uid, "local", registration_ip)
                else:
                    uid = member["id"]
                    current = db.execute("""SELECT m.verifier, l.contact FROM members m
                                            LEFT JOIN login_ids l ON l.member=m.id WHERE m.id=?""", (uid,)).fetchone()
                    if not current or current["verifier"] != member["verifier"]:
                        raise _expired()
                    if current["contact"] != (None if migrate else contact):
                        raise _invalid_login(action)
                    if change:
                        if self._member(db, token, context)["id"] != uid:
                            raise _expired()
                        if password == new:
                            raise DiscoveryError("unchanged_password", "新密码与当前密码相同。", "请设置不同的新密码。", field="newPassword")
                        db.execute("UPDATE members SET salt=?,verifier=?,rounds=? WHERE id=?", (salt, verifier, ROUNDS, uid))
                    if change or migrate:
                        db.execute("DELETE FROM sessions WHERE member=?", (uid,))
                        self.github.discard(member_id=uid)
                    db.execute("DELETE FROM attempts WHERE bucket=?", (_digest("name/" + bucket.lower()),))
                if signup or migrate:
                    nickname = name if signup else member["name"]
                    if not db.execute("""INSERT INTO login_ids(member,contact,nickname) VALUES(?,?,?)
                                         ON CONFLICT(contact) DO NOTHING""", (uid, contact, nickname)).rowcount:
                        raise DiscoveryError("unavailable_contact", "这个手机号或邮箱暂时无法使用。",
                                             "请换一个，或用已有的登录方式登录。", field="contact", status=409)
                if action in ("login", "migrate"):
                    self._backfill_on_login(db, uid, registration_ip)
                state, issued = self._issue(db, member, token)
                if not change and "@" in data["contact"] and star_grants.AESGCM:
                    sealed = self._seal_email(_contact(data["contact"]), str(uid), issued)
                    db.execute("INSERT INTO feedback_prefill VALUES(?,?)", (_digest(issued), sealed))
                return state, issued
        finally:
            self.slots.release()
