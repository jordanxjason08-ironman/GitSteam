"""Read public release metadata only. Never fetch a package or proxy a visitor's URL."""
import re
import threading
import time
from collections import deque
from urllib.parse import unquote, urlsplit

from .content import parse_repository
from .errors import DiscoveryError
from .github import GitHubClient
from .net import SafeHttpClient


def unavailable():
    return DiscoveryError("release_unavailable", "暂时无法从 GitHub 核对版本和文件。",
                          "请稍后重试，或打开作者的发布页查看。", status=503)


def package(name, size):
    """Only recommend recognized packages. Other files stay in the full list."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,199}", name):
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


def _official(url, repo, suffix):
    # GitHub encodes slashes in some tags. Compare components after one decode
    # and only pass checked names (never links) to the browser.
    if not isinstance(url, str) or not url.startswith("https://github.com/"):
        return False
    parts = urlsplit(url)
    prefix = "/%s/releases/" % repo
    return (not parts.query and not parts.fragment and
            parts.path[:len(prefix)].lower() == prefix.lower() and
            unquote(parts.path[len(prefix):]) == suffix)


def _safe_name(name):
    return (isinstance(name, str) and 0 < len(name) <= 255 and name not in (".", "..")
            and re.fullmatch(r"[\w. @()+,=~-]+", name) is not None)


def release_info(repo, data, *, history=False):
    result = {"repo": repo, "tag": None, "packages": []}
    if data is None:
        return result
    if not isinstance(data, dict) or data.get("draft") or (data.get("prerelease") and not history):
        raise unavailable()
    tag, assets = data.get("tag_name"), data.get("assets")
    if (not isinstance(tag, str) or len(tag) > 255 or ".." in tag or " " in tag
            or not all(_safe_name(part) for part in tag.split("/"))
            or not isinstance(assets, list) or not _official(data.get("html_url"), repo, "tag/" + tag)):
        raise unavailable()
    published = data.get("published_at")
    result.update(tag=tag, prerelease=bool(data.get("prerelease")), files=[],
                  publishedAt=published if isinstance(published, str) else None)
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("state") != "uploaded":
            continue
        name, size = asset.get("name"), asset.get("size")
        if (not _safe_name(name) or type(size) is not int or size < 1 or
                not _official(asset.get("browser_download_url"), repo, "download/" + tag + "/" + name)):
            result["incomplete"] = True
            continue
        result["files"].append({"name": name, "size": size})
        entry = package(name, size)
        if entry:
            result["packages"].append(entry)
    return result


def release_page(repo, rows, page, more):
    result = {"repo": repo, "releases": [], "nextPage": page + 1 if more else None}
    for row in rows:
        if isinstance(row, dict) and row.get("draft"):
            continue
        try:
            if not row:
                raise unavailable()
            item = release_info(repo, row, history=True)
        except DiscoveryError:
            # One unverifiable tag must not hide the other public versions.
            result["incomplete"] = True
            continue
        del item["repo"]
        result["releases"].append(item)
    return result


class ReleaseLookup:
    """Bound anonymous reads independently of collection. Share concurrent requests and cache misses."""

    def __init__(self):
        self.lock = threading.Lock()
        self.cache, self.pending = {}, {}
        self.reads = deque()
        self.retry_after = 0

    def _read(self, repo, page=None):
        http = SafeHttpClient(timeout=8 if page else 4, max_bytes=8 * 1024 * 1024, retries=0)
        github = GitHubClient(http, max_requests=1)
        try:
            if page is not None:
                rows, more = github.release_page(repo, page)
                return release_page(repo, rows, page, more)
            return release_info(repo, github.latest_release(repo))
        finally:
            limit = github.rate_limits.get("core")
            if limit and limit["remaining"] < 20:
                with self.lock:
                    self.retry_after = max(self.retry_after, limit["reset"])

    def lookup(self, repo, page=None):
        repo = parse_repository(repo).lower()
        key = (repo, page)
        with self.lock:
            now = time.time()
            until, cached = self.cache.get(key, (0, None))
            if until > now:
                if cached is None:
                    raise unavailable()
                return cached
            wait = self.pending.get(key)
            if not wait:
                while self.reads and self.reads[0] <= now - 3600:
                    self.reads.popleft()
                if now < self.retry_after or len(self.reads) >= 36 or len(self.pending) >= 4:
                    raise unavailable()
                self.reads.append(now)
                self.pending[key] = threading.Event()
        if wait:
            if wait.wait(9 if page else 5):
                return self.lookup(repo, page)
            raise unavailable()
        result = None
        try:
            result = self._read(repo) if page is None else self._read(repo, page)
            return result
        except DiscoveryError:
            raise unavailable() from None
        finally:
            with self.lock:
                self.cache[key] = (time.time() + (21600 if result else 60), result)
                if len(self.cache) > 512:
                    del self.cache[next(iter(self.cache))]
                self.pending.pop(key).set()
