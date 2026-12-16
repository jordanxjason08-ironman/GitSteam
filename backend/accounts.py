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

from .errors import DiscoveryError
from .github_account import GitHubAccess, expired


ROUNDS = 600_000
DAY = 86400
LIFETIME = 7 * DAY
NAME = re.compile(r"[a-zA-Z0-9_\-\u4e00-\u9fff]{3,24}")
RESERVED = {"admin", "administrator", "root", "gitsteam", "gitanidea", "moderator", "管理员", "官方账号", "创意放映室"}
GUEST = {"user": None, "favorites": []}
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


def _invalid_login():
    return DiscoveryError("invalid_credentials", "用户名或密码不正确。", "请核对后重新登录。", status=401)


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
        raise DiscoveryError("password_username", "密码与用户名相同。", "请换一个不同的密码。", field=field)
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
        self.star_locks = [threading.Lock() for _ in range(64)]
        self.path = catalog.config.database_path.with_name("accounts.sqlite3")
        self.clock = clock
        self.slots = threading.BoundedSemaphore(2)
        self.dummy = secrets.token_bytes(16)
        self.path.parent.mkdir(exist_ok=True, parents=True)
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._db() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise ValueError("不支持此账号数据库版本。")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS members(
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    salt BLOB NOT NULL, verifier BLOB NOT NULL, rounds INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(
                    digest TEXT PRIMARY KEY, member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    created INTEGER NOT NULL, used INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS member_sessions ON sessions(member, created);
                CREATE TABLE IF NOT EXISTS favorites(
                    member INTEGER NOT NULL REFERENCES members ON DELETE CASCADE,
                    project TEXT NOT NULL, PRIMARY KEY(member,project));
                CREATE TABLE IF NOT EXISTS attempts(bucket TEXT NOT NULL, expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS bucket_idx ON attempts(bucket);
                CREATE INDEX IF NOT EXISTS expiry_idx ON attempts(expires);
                PRAGMA user_version=1;
            """)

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
                    COMMIT;
                """)

    def require_github(self):
        if not self.github.enabled:
            raise DiscoveryError("github_disabled", "本站暂未启用 GitHub 登录。", "可直接下载，或用本站账号登录。", status=404)

    @contextmanager
    def _db(self, write=False):
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def counts(self):
        with self._db() as db:
            return dict(db.execute("""SELECT (SELECT COUNT(*) FROM members) AS members,
                                     (SELECT COUNT(*) FROM favorites) AS stars""").fetchone())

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
        row = db.execute("""SELECT m.*, s.used FROM sessions s JOIN members m ON m.id=s.member
                            WHERE digest=? AND created>? AND used>?""",
                         (_digest(token), now - LIFETIME, now - DAY)).fetchone()
        if not row:
            raise _expired()
        if row["used"] <= now - 300:
            db.execute("UPDATE sessions SET used=? WHERE digest=?", (now, _digest(token)))
        return row

    def _state(self, db, member, token):
        saved = db.execute("SELECT project FROM favorites WHERE member=? ORDER BY project", (member["id"],))
        state = {"user": member["name"], "favorites": [r[0] for r in saved], "context": _digest("form/" + token)}
        if self.github.enabled:
            state["githubEnabled"] = True
            uid = member["id"]
            link = db.execute("SELECT * FROM github_links WHERE member=?", (uid,)).fetchone()
            if link:
                sent = db.execute("SELECT project FROM github_sent WHERE member=? ORDER BY project", (uid,))
                state["github"] = {"login": link["login"], "only": member["name"].startswith("@"),
                                   "connected": bool(self.github.access(token, uid, link["github_id"])),
                                   "synced": [r[0] for r in sent]}
        return state

    def _guest(self):
        return dict(GUEST, githubEnabled=True) if self.github.enabled else GUEST

    def session(self, token):
        if not token:
            return self._guest()
        with self._db() as db:
            try:
                return self._state(db, self._member(db, token), token)
            except DiscoveryError:
                return self._guest()

    def _issue(self, db, member, previous):
        now, token = int(self.clock()), secrets.token_urlsafe(32)
        uid = member["id"]
        db.execute("DELETE FROM sessions WHERE created<=? OR used<=? OR digest=?",
                   (now - LIFETIME, now - DAY, _digest(previous)))
        db.execute("""DELETE FROM sessions WHERE digest IN
                      (SELECT digest FROM sessions WHERE member=? ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET 4)""",
                   (uid,))
        db.execute("INSERT INTO sessions VALUES (?,?,?,?)", (_digest(token), uid, now, now))
        self.github.discard(session=previous)
        return self._state(db, member, token), token

    def _confirm_password(self, member, data, address):
        password = data.get("password")
        if (not isinstance(password, str) or not 1 <= len(password) <= 128
                or re.search(r"[\ud800-\udfff]", password) or member["name"].startswith("@")):
            raise DiscoveryError("password_required", "请填写当前本站密码。", "核对密码后再继续。", field="password")
        self._throttle("login", address, member["name"])
        if not self.slots.acquire(blocking=False):
            raise DiscoveryError("account_busy", "正在处理其他登录请求。", "请稍后再试。", status=429)
        try:
            if not hmac.compare_digest(_derive(password, member["salt"], member["rounds"]), member["verifier"]):
                raise DiscoveryError("wrong_password", "本站密码不正确。", "请核对后重试。", field="password")
        finally:
            self.slots.release()

    def begin_github(self, data, token, context, address):
        self.require_github()
        if data.keys() - {"password"}:
            raise DiscoveryError("unexpected_fields", "授权请求包含多余字段。", "请刷新页面后重试。")
        self._throttle("github", address, "")
        uid = None
        if context:
            with self._db() as db:
                member = self._member(db, token, context)
                uid = member["id"]
                linked = db.execute("SELECT 1 FROM github_links WHERE member=?", (uid,)).fetchone()
            if not linked:
                self._confirm_password(member, data, address)
        elif self.session(token)["user"] or data:
            raise _expired()
        return self.github.begin(token, uid)

    def finish_github(self, data, token, proof):
        self.require_github()
        if set(data) != {"state", "code"}:
            raise expired()
        expected, verifier = self.github.consume(data["state"], proof, token)
        github_id, login, access, ttl = self.github.exchange(data["code"], verifier)
        with self._db(write=True) as db:
            link = db.execute("SELECT member FROM github_links WHERE github_id=?", (github_id,)).fetchone()
            if expected is not None:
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
                member = db.execute("SELECT * FROM members WHERE id=?", (uid,)).fetchone()
            uid = member["id"]
            if not link:
                db.execute("INSERT INTO github_links VALUES(?,?,?)", (uid, github_id, login))
                db.execute("DELETE FROM sessions WHERE member=?", (uid,))
                self.github.discard(member_id=uid)
            else:
                db.execute("UPDATE github_links SET login=? WHERE member=?", (login, uid))
            _, cookie = self._issue(db, member, token)
        self.github.grant(cookie, uid, github_id, access, ttl)
        return self.session(cookie), cookie

    def _star(self, project, token, context):
        with self._db() as db:
            uid = self._member(db, token, context)["id"]
        repo = self.repository(project) if isinstance(project, str) and re.fullmatch(r"[\w.-]{1,160}", project) else None
        if not repo:
            raise DiscoveryError("unknown_project", "项目不在公开目录中。", "请刷新项目列表后再试。", field="project")
        key = (uid, project)
        # Serialize duplicate clicks without holding a SQLite transaction during GitHub I/O.
        with self.star_locks[hash(key) % len(self.star_locks)]:
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                db.execute("INSERT OR IGNORE INTO favorites VALUES (?,?)", key)
                link = db.execute("SELECT github_id FROM github_links WHERE member=?", (uid,)).fetchone()
                if db.execute("SELECT 1 FROM github_sent WHERE member=? AND project=?", key).fetchone():
                    return dict(self._state(db, member, token), sync="synced"), None
                access = link and self.github.access(token, uid, link[0])
            status = self.github.star(repo, access) if access else "expired"
            if status == "expired":
                self.github.discard(session=token)
            with self._db(write=True) as db:
                member = self._member(db, token, context)
                if status == "synced":
                    db.execute("""INSERT OR IGNORE INTO github_sent
                                  SELECT f.member, f.project FROM favorites f JOIN github_links g ON g.member=f.member
                                  WHERE f.member=? AND f.project=? AND g.github_id=?""", key + (link[0],))
                return dict(self._state(db, member, token), sync=status), None

    def post(self, action, data, token, context, address):
        fields = {"login": {"username", "password"}, "register": {"username", "password"},
                  "password": {"password", "newPassword"}, "logout": set(), "favorite": {"project", "saved"},
                  "github/star": {"project"}, "github/unlink": {"password"}}
        if action not in fields:
            raise DiscoveryError("unknown_account_action", "没有这个账号操作。", "请刷新页面。", status=404)
        if data.keys() - fields[action]:
            raise DiscoveryError("unexpected_fields", "请求中含有不支持的账号字段。", "请刷新页面后重新提交。")
        if action.startswith("github/"):
            self.require_github()
        if action == "github/star":
            return self._star(data.get("project"), token, context)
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

        if action == "password":
            with self._db() as db:
                name = self._member(db, token, context)["name"]
        else:
            name = data.get("username")
            if not isinstance(name, str) or not NAME.fullmatch(name):
                raise DiscoveryError("invalid_name", "用户名格式不正确。", "请用 3 至 24 个汉字、字母、数字、下划线或短横线。", field="username")
        password = data.get("password")
        if not isinstance(password, str) or not password or len(password) > 128 or re.search(r"[\ud800-\udfff]", password):
            raise DiscoveryError("invalid_password", "密码为空或格式不正确。", "请输入不超过 128 个字符的密码。", field="password")
        if action != "login":
            new = password if action == "register" else data.get("newPassword")
            _password(new, name.lower(), "password" if action == "register" else "newPassword")
        self._throttle(action, address, name)
        if not self.slots.acquire(blocking=False):
            raise DiscoveryError("account_busy", "正在处理其他登录请求。", "请稍后再试。", status=429)
        try:
            # Never hold the database write lock during the password derivation.
            with self._db() as db:
                member = db.execute("SELECT * FROM members WHERE name=?", (name,)).fetchone()
            if action != "register":
                check = _derive(password, member["salt"] if member else self.dummy, member["rounds"] if member else ROUNDS)
                if not hmac.compare_digest(check, member["verifier"] if member else bytes(32)) or not member:
                    raise _invalid_login()
            if action != "login":
                salt = secrets.token_bytes(16)
                verifier = _derive(new, salt, ROUNDS)
            with self._db(write=True) as db:
                if action == "register":
                    if name.lower() in RESERVED or not db.execute(
                            "INSERT OR IGNORE INTO members(name,salt,verifier,rounds) VALUES(?,?,?,?)",
                            (name, salt, verifier, ROUNDS)).rowcount:
                        raise DiscoveryError("unavailable_name", "这个用户名无法用于注册。", "请换一个用户名，或使用已有账号登录。", field="username", status=409)
                    member = db.execute("SELECT * FROM members WHERE name=?", (name,)).fetchone()
                else:
                    current = db.execute("SELECT verifier FROM members WHERE id=?", (member["id"],)).fetchone()
                    if not current or current[0] != member["verifier"]:
                        raise _expired()
                    if action == "password":
                        if self._member(db, token, context)["id"] != member["id"]:
                            raise _expired()
                        if password == new:
                            raise DiscoveryError("unchanged_password", "新密码与当前密码相同。", "请设置不同的新密码。", field="newPassword")
                        db.execute("UPDATE members SET salt=?,verifier=?,rounds=? WHERE id=?",
                                   (salt, verifier, ROUNDS, member["id"]))
                        db.execute("DELETE FROM sessions WHERE member=?", (member["id"],))
                        self.github.discard(member_id=member["id"])
                    db.execute("DELETE FROM attempts WHERE bucket=?", (_digest("name/" + name.lower()),))
                return self._issue(db, member, token)
        finally:
            self.slots.release()
