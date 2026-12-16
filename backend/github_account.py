"""GitHub App user authorization. No installation or collection tokens are accepted."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import urlencode

from .content import parse_repository
from .errors import DiscoveryError
from .net import SafeHttpClient


CALLBACK = "/api/account/github/callback"
SITE = "https://gitsteam.51winwin.com"
API = "https://api.github.com"
FLOW_TTL = 600


def expired():
    return DiscoveryError("github_flow_expired", "这次 GitHub 授权已失效或账号发生了变化。",
                          "请返回 GitSteam，从当前账号重新发起授权。", status=401)


def unavailable():
    return DiscoveryError("github_unavailable", "未能通过 GitHub 核对身份。", "请返回 GitSteam，稍后重新授权。", status=503)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class GitHubAccess:
    """Short-lived proof, PKCE verifier and user grants live only in this process."""

    def __init__(self, client_id="", secret="", *, clock=time.time, http=None):
        self.client_id, self.secret = client_id, secret
        self.enabled = bool(client_id and secret)
        self.http = http or SafeHttpClient(timeout=5, max_bytes=128 * 1024, retries=0)
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(6)
        self.flows, self.grants = {}, {}
        self.clock = clock

    @classmethod
    def configured(cls):
        return cls(os.environ.get("GITANIDEA_GH_CLIENT_ID", "").strip(),
                   os.environ.get("GITANIDEA_GH_CLIENT_SECRET", "").strip())

    def _prune(self):
        now = self.clock()
        for entries in (self.grants, self.flows):
            for key in [k for k, entry in entries.items() if entry[0] <= now]:
                entries.pop(key)

    def begin(self, session, member_id):
        if not self.enabled:
            raise DiscoveryError("github_disabled", "本站尚未启用 GitHub 登录。", "请先使用本站账号登录。", status=503)
        state, proof, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        with self.lock:
            self._prune()
            if len(self.flows) >= 1024:
                raise unavailable()
            self.flows[state] = (self.clock() + FLOW_TTL, digest(proof), digest(session), member_id, verifier)
        return {"url": "https://github.com/login/oauth/authorize?" + urlencode({
            "client_id": self.client_id, "redirect_uri": SITE + CALLBACK, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256"
        })}, proof

    def consume(self, state, proof, session):
        if not isinstance(state, str) or not re.fullmatch(r"[\w-]{43}", state, re.ASCII):
            raise expired()
        with self.lock:
            flow = self.flows.get(state)
            if (not flow or not hmac.compare_digest(flow[1], digest(proof))
                    or not hmac.compare_digest(flow[2], digest(session)) or flow[0] <= self.clock()):
                raise expired()
            del self.flows[state]
        return flow[3], flow[4]

    def grant(self, session, member_id, github_id, token, lifetime):
        with self.lock:
            self._prune()
            if len(self.grants) >= 4096:
                self.grants.pop(next(iter(self.grants)))
            self.grants[digest(session)] = (self.clock() + lifetime, member_id, github_id, token)

    def access(self, session, member_id, github_id):
        with self.lock:
            self._prune()
            grant = self.grants.get(digest(session))
            if grant and grant[1:3] == (member_id, github_id):
                return grant[3]

    def discard(self, session=None, member_id=None):
        with self.lock:
            if session:
                self.grants.pop(digest(session), None)
            if member_id:
                for key in [k for k, v in self.grants.items() if v[1] == member_id]:
                    del self.grants[key]
                for key in [k for k, v in self.flows.items() if v[3] == member_id]:
                    del self.flows[key]

    def _request(self, url, *, method="GET", data=None, token=None):
        headers = {"Accept": "application/json"}
        if token:
            headers.update({"Authorization": "Bearer " + token, "X-GitHub-Api-Version": "2022-11-28"})
        else:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if method == "PUT":
            headers["Content-Length"] = "0"
        if not self.slots.acquire(blocking=False):
            raise unavailable()
        try:
            response = self.http.request(url, method=method, headers=headers, data=data, retries=0,
                                         allow_redirects=False)
            return response
        except DiscoveryError:
            raise unavailable() from None
        finally:
            self.slots.release()

    @staticmethod
    def _json(response):
        try:
            data = json.loads(response.body) if response.status == 200 else None
        except (ValueError, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            raise unavailable()
        return data

    def exchange(self, code, verifier):
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,256}", code):
            raise expired()
        data = urlencode({"client_id": self.client_id, "client_secret": self.secret, "code": code,
                          "redirect_uri": SITE + CALLBACK, "code_verifier": verifier}).encode()
        result = self._json(self._request("https://github.com/login/oauth/access_token", method="POST", data=data))
        token = result.get("access_token")
        if result.get("error"):
            raise expired()
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{16,512}", token):
            raise unavailable()
        profile = self._json(self._request(API + "/user", token=token))
        uid, login = profile.get("id"), profile.get("login")
        if (type(uid) is not int or not 0 < uid < 2**63 or not isinstance(login, str)
                or not re.fullmatch(r"[\w-]{1,100}", login, re.ASCII)):
            raise unavailable()
        ttl = result.get("expires_in", 28800)
        if type(ttl) is not int or ttl <= 60:
            raise unavailable()
        return uid, login, token, min(28800, ttl - 60)

    def star(self, repo, token):
        url = API + "/user/starred/" + parse_repository(repo)
        try:
            response = self._request(url, method="PUT", data=b"", token=token)
            if response.status == 204:
                return "synced"
            if response.status == 401:
                return "expired"
            if response.status in (403, 404, 422, 429):
                return "blocked"
        except DiscoveryError:
            pass
        # A timed-out write may have succeeded. Verify without replaying or un-starring.
        try:
            if self._request(url, token=token).status == 204:
                return "synced"
        except DiscoveryError:
            pass
        return "unknown"
