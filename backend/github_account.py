"""Bind each browser flow to its selected GitHub client and requested action."""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from typing import NamedTuple, Optional
from urllib.parse import urlencode

from . import star_grants
from .content import parse_repository
from .errors import DiscoveryError
from .net import SafeHttpClient


CALLBACK = "/api/account/github/callback"
SITE = "https://gitsteam.51winwin.com"
API = "https://api.github.com"
FLOW_TTL = 600
TOKEN_URL = "https://github.com/login/oauth/access_token"
TOKEN = re.compile(r"[A-Za-z0-9_.-]{16,512}")


def expired():
    return DiscoveryError("github_flow_expired", "这次 GitHub 授权已失效或账号发生了变化。",
                          "请返回 GitSteam，从当前账号重新发起授权。", status=401)


def unavailable():
    return DiscoveryError("github_unavailable", "未能通过 GitHub 核对身份。", "请返回 GitSteam，稍后重新授权。", status=503)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class Flow(NamedTuple):
    expires: float
    proof: str
    session: str
    member: Optional[int]
    verifier: str
    purpose: str
    legacy_version: Optional[str] = None

    @property
    def sync(self):
        return self.purpose in ("login_sync", "sync", "legacy_sync")

    @property
    def legacy(self):
        return self.purpose in ("legacy", "legacy_sync")

    def attempt_key(self, state):
        # Guest flows, including legacy upgrades, have no authenticated session yet.
        return state if self.member is None or self.legacy else self.session


class GitHubAccess:
    """Only one-time browser proofs and PKCE flows live in process memory."""

    def __init__(self, client_id="", secret="", *, sync_id="", sync_secret="", clock=time.time, http=None):
        self.client_id, self.secret = client_id, secret
        self.enabled = bool(client_id and secret)
        self.sync_id, self.sync_secret = sync_id, sync_secret
        self.sync_available = bool(star_grants.AESGCM and self.enabled and sync_id and sync_secret and sync_id != client_id)
        self.http = http or SafeHttpClient(timeout=3, max_bytes=128 * 1024, retries=0)
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(6)
        self.flows, self.sync_attempts = {}, {}
        self.clock = clock

    @classmethod
    def configured(cls):
        return cls(os.environ.get("GITANIDEA_GH_CLIENT_ID", "").strip(),
                   os.environ.get("GITANIDEA_GH_CLIENT_SECRET", "").strip(),
                   sync_id=os.environ.get("GITANIDEA_GH_STAR_CLIENT_ID", "").strip(),
                   sync_secret=os.environ.get("GITANIDEA_GH_STAR_CLIENT_SECRET", "").strip())

    def _prune(self):
        now = self.clock()
        for entries in (self.flows, self.sync_attempts):
            for key in [k for k, entry in entries.items() if entry[0] <= now]:
                entries.pop(key)

    def begin(self, session, member_id, *, purpose, legacy_version=None):
        if not self.enabled:
            raise DiscoveryError("github_disabled", "本站尚未启用 GitHub 登录。", "请先使用本站账号登录。", status=503)
        if purpose not in ("login", "legacy") and not self.sync_available:
            raise DiscoveryError("github_sync_unavailable", "本站暂未配置 GitHub Star 同步。",
                                 "Star 可保存在本站，也可打开原仓库点星。", status=503)
        state, proof, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        with self.lock:
            self._prune()
            if len(self.flows) >= 1024:
                raise unavailable()
            expires = self.clock() + FLOW_TTL
            flow = Flow(expires, digest(proof), digest(session), member_id, verifier, purpose, legacy_version)
            self.flows[state] = flow
            if flow.sync:
                # Disconnect and newer requests also invalidate exchanges already in flight.
                self.sync_attempts[flow.attempt_key(state)] = (expires, member_id, state)
            elif member_id is not None and not flow.legacy:
                self.sync_attempts.pop(flow.session, None)
        params = {"client_id": self.sync_id if flow.sync else self.client_id, "redirect_uri": SITE + CALLBACK,
                  "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
        if flow.sync:
            params["scope"] = "public_repo"
        return {"url": "https://github.com/login/oauth/authorize?" + urlencode(params)}, proof

    def consume(self, state, proof, session):
        if not isinstance(state, str) or not re.fullmatch(r"[\w-]{43}", state, re.ASCII):
            raise expired()
        with self.lock:
            flow = self.flows.get(state)
            if (not flow or not hmac.compare_digest(flow.proof, digest(proof))
                    or not hmac.compare_digest(flow.session, digest(session)) or flow.expires <= self.clock()):
                raise expired()
            del self.flows[state]
            if flow.sync and self.sync_attempts.get(flow.attempt_key(state)) != (flow.expires, flow.member, state):
                raise expired()
        return flow

    def confirm_sync(self, flow, state):
        with self.lock:
            self._prune()
            key = flow.attempt_key(state)
            if self.sync_attempts.get(key) != (flow.expires, flow.member, state):
                raise expired()
            del self.sync_attempts[key]

    def discard(self, session=None, member_id=None):
        with self.lock:
            if session:
                self.sync_attempts.pop(digest(session), None)
            if member_id:
                for key in [k for k, v in self.sync_attempts.items() if v[1] == member_id]:
                    del self.sync_attempts[key]
                for key in [k for k, v in self.flows.items() if v.member == member_id]:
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

    def exchange(self, code, verifier, *, sync=False):
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{6,256}", code):
            raise expired()
        data = urlencode({"client_id": self.sync_id if sync else self.client_id,
                          "client_secret": self.sync_secret if sync else self.secret, "code": code,
                          "redirect_uri": SITE + CALLBACK, "code_verifier": verifier}).encode()
        started = int(self.clock())
        result = self._json(self._request(TOKEN_URL, method="POST", data=data))
        if result.get("error"):
            raise expired()
        grant = self._credentials(result, started) if sync else None
        uid, login = self.profile(grant.access if sync else self._access(result))
        return uid, login, grant

    @staticmethod
    def _access(result):
        token = result.get("access_token")
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise unavailable()
        return token

    def _credentials(self, result, started, *, pending=False):
        if result.get("scope") != "public_repo":
            raise DiscoveryError("github_sync_scope", "GitHub 返回的权限与所需的 public_repo 不一致，同步未开启。",
                                 "请返回账号设置，核对 GitHub 授权后重试。", status=403)
        # Non-expiring OAuth tokens still have the same fixed local cutoff.
        ttl = result.get("expires_in", star_grants.WINDOW + 60)
        if type(ttl) is not int or ttl <= 60:
            raise expired()
        renew_at = started + ttl - 60
        refresh = result.get("refresh_token", "")
        deadline = renew_at
        if "refresh_token" in result or "refresh_token_expires_in" in result:
            lifetime = result.get("refresh_token_expires_in")
            if (not isinstance(refresh, str) or not TOKEN.fullmatch(refresh)
                    or type(lifetime) is not int or lifetime <= 60 or "expires_in" not in result):
                raise expired()
            deadline = started + lifetime - 60
        return star_grants.Grant(self._access(result), refresh, renew_at,
                                 min(deadline, started + star_grants.WINDOW), pending)

    def refresh(self, grant):
        if not self.sync_available or not grant.refresh or grant.expires <= self.clock():
            raise expired()
        data = urlencode({"client_id": self.sync_id, "client_secret": self.sync_secret,
                          "grant_type": "refresh_token", "refresh_token": grant.refresh}).encode()
        started = int(self.clock())
        response = self._request(TOKEN_URL, method="POST", data=data)
        if response.status in (400, 401, 422):
            raise expired()
        result = self._json(response)
        if result.get("error") in ("temporarily_unavailable", "server_error"):
            raise unavailable()
        if result.get("error") or not result.get("refresh_token") or not result.get("access_token"):
            raise expired()
        return self._credentials(result, started, pending=True).limit(grant.expires)

    def profile(self, token):
        response = self._request(API + "/user", token=token)
        if response.status == 401:
            raise expired()
        profile = self._json(response)
        uid, login = profile.get("id"), profile.get("login")
        if (type(uid) is not int or not 0 < uid < 2**63 or not isinstance(login, str)
                or not re.fullmatch(r"[\w-]{1,100}", login, re.ASCII)):
            raise unavailable()
        return uid, login

    def repository_stars(self, repo, project, token, still_authorized):
        """Read one complete repository roster. Never infer a negative from a partial list."""
        url = API + "/repos/" + parse_repository(repo)
        deadline = self.clock() + 10

        def read(path):
            if self.clock() >= deadline or not still_authorized():
                raise unavailable()
            response = self._request(path, token=token)
            if response.status == 401:
                raise expired()
            if response.status != 200:
                raise unavailable()
            return response

        metadata = self._json(read(url))
        total = metadata.get("stargazers_count")
        if (metadata.get("id") != int(project.removeprefix("gh-repo-"))
                or metadata.get("private") is not False
                or type(total) is not int or total < 0):
            raise unavailable()
        ids = set()
        pages = (total + 99) // 100
        for page in range(1, pages + 1):
            response = read(url + "/stargazers?per_page=100&page=" + str(page))
            try:
                rows = json.loads(response.body)
            except (ValueError, UnicodeDecodeError):
                raise unavailable() from None
            if (not isinstance(rows, list) or len(rows) != min(100, total - len(ids))
                    or ('rel="next"' in response.headers.get("link", "")) != (page < pages)):
                raise unavailable()
            for row in rows:
                uid = row.get("id") if isinstance(row, dict) else None
                if type(uid) is not int or not 0 < uid < 2**63 or uid in ids:
                    raise unavailable()
                ids.add(uid)
        if len(ids) != total or not still_authorized():
            raise unavailable()
        return frozenset(ids)

    def star(self, repo, token, still_authorized):
        url = API + "/user/starred/" + parse_repository(repo)
        # A single explicit action may reconcile an existing star. A failed check
        # never causes a write and an ambiguous write is never replayed.
        for method in ("GET", "PUT"):
            try:
                response = self._request(url, method=method, data=b"" if method == "PUT" else None, token=token)
            except DiscoveryError:
                break
            if response.status == 204:
                # Only a successful PUT following an observed 404 proves a new Star here.
                return "created" if method == "PUT" else "synced"
            if response.status == 401:
                return "expired"
            if response.status == 404 and method == "GET":
                if not still_authorized():
                    return "expired"
                continue
            logging.getLogger(__name__).info("github_star phase=%s status=%d", method, response.status)
            if response.status in (403, 404, 422, 429):
                return "blocked"
            break
        if method == "PUT":
            try:
                status = self._request(url, token=token).status
                if status == 204:
                    return "synced"
                if status == 401:
                    return "expired"
            except DiscoveryError:
                pass
        return "unknown"
