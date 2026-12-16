"""Read public release metadata only. Never fetch a package or proxy a visitor's URL."""
import re
import threading
import time
from collections import deque
from urllib.parse import quote

from .content import parse_repository
from .errors import DiscoveryError
from .github import GitHubClient
from .net import SafeHttpClient


def unavailable():
    return DiscoveryError("release_unavailable", "暂时无法从 GitHub 核对正式版文件。",
                          "请稍后重试，或打开作者的发布页查看。", status=503)


def package(asset, prefix):
    """Be conservative about downloads. Ambiguous files stay on the author's release page."""
    if not isinstance(asset, dict) or asset.get("state") != "uploaded":
        return None
    name, size = asset.get("name"), asset.get("size")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}", name):
        return None
    if type(size) is not int or size < 1:
        return None
    # Return file names, not upstream-provided arbitrary links.
    if asset.get("browser_download_url") != prefix + quote(name, safe=""):
        return None
    parts = set(re.split(r"[._+-]", re.sub(r"x86[_-]64", "x64", name.lower())))
    if parts & {"source", "src", "symbols", "debug", "pdb", "test", "tests", "checksums",
                "checksum", "signature", "sha256", "blockmap", "update", "updater", "delta",
                "uninstall", "uninstaller", "sdk", "cli", "server", "driver", "kylin", "uos20"}:
        return None
    ext = name.lower().rsplit(".", 1)[-1]
    if ext in ("dmg", "pkg"):
        system = "macOS"
    elif ext in ("msi", "msix") or (ext == "exe" and parts & {"setup", "installer", "install", "portable", "win", "windows", "win64"}):
        system = "Windows"
    elif ext in ("appimage", "deb", "rpm"):
        system = "Linux"
    elif ext == "apk":
        system = "Android"
    elif ext == "zip":
        if parts & {"mac", "macos", "darwin", "osx"}:
            system = "macOS"
        elif parts & {"windows", "win", "win32", "win64"}:
            system = "Windows"
        elif "linux" in parts:
            system = "Linux"
        else:
            return None
    else:
        return None
    arch = ""
    if parts & {"universal", "universal2", "all"}:
        arch = "通用"
    elif parts & {"aarch64", "arm64", "arm64v8a"}:
        arch = "ARM64"
    elif parts & {"x64", "amd64", "win64", "intel"}:
        arch = "x64"
    elif parts & {"x86", "i386", "ia32", "i686"}:
        arch = "x86"
    elif parts & {"arm", "armhf", "armv7", "armv7l", "arm32"}:
        arch = "ARM"
    return {"name": name, "size": size, "system": system, "arch": arch, "format": ext.upper()}


def release_info(repo, data):
    result = {"repo": repo, "tag": None, "packages": []}
    if data is None:
        return result
    tag, assets = data.get("tag_name"), data.get("assets")
    if (data.get("draft") or data.get("prerelease") or not isinstance(assets, list)
            or not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._+-]{0,127}", tag)):
        raise unavailable()
    base = "https://github.com/%s/releases/" % repo
    html = data.get("html_url", "")
    if (not isinstance(html, str) or not html.lower().startswith(base.lower())
            or html[len(base):] != "tag/" + quote(tag, safe="")):
        raise unavailable()
    prefix = html.rsplit("/tag/", 1)[0] + "/download/" + quote(tag, safe="") + "/"
    result["tag"] = tag
    result["packages"] = [entry for asset in assets[:100] if (entry := package(asset, prefix))]
    return result


class ReleaseLookup:
    """Bound anonymous reads independently of collection. Share concurrent requests and cache misses."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache, self.pending = {}, {}
        self.reads = deque()
        self.retry_after = 0

    def _read(self, repo):
        github = GitHubClient(SafeHttpClient(timeout=4, max_bytes=1024 * 1024, retries=0), max_requests=1)
        try:
            return release_info(repo, github.latest_release(repo))
        finally:
            limit = github.rate_limits.get("core")
            if limit and limit["remaining"] < 20:
                with self.lock:
                    self.retry_after = max(self.retry_after, limit["reset"])

    def lookup(self, repo):
        repo = parse_repository(repo)
        with self.lock:
            now = time.time()
            until, cached = self.cache.get(repo, (0, None))
            if until > now:
                if cached is None:
                    raise unavailable()
                return cached
            wait = self.pending.get(repo)
            if not wait:
                while self.reads and self.reads[0] <= now - 3600:
                    self.reads.popleft()
                if now < self.retry_after or len(self.reads) >= 36 or len(self.pending) >= 4:
                    raise unavailable()
                self.reads.append(now)
                self.pending[repo] = threading.Event()
        if wait:
            if wait.wait(5):
                return self.lookup(repo)
            raise unavailable()
        result = None
        try:
            result = self._read(repo)
            return result
        except DiscoveryError:
            raise unavailable() from None
        finally:
            with self.lock:
                self.cache[repo] = (time.time() + (21600 if result else 60), result)
                if len(self.cache) > 512:
                    del self.cache[next(iter(self.cache))]
                self.pending.pop(repo).set()
