"""Small WebP derivatives for published media. No request ever triggers a fetch."""
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .errors import DiscoveryError
from .net import SafeHttpClient
from .preview_encoder import encode_previews

FILE = re.compile(r"([a-f0-9]{64})(?:-sm)?\.webp")
MAX_SOURCES = 1000
TTL = 7 * 86400
# Match the explicit media picks in discovery.js. Dynamic projects use featuredId.
PICKS = {
    "gh-repo-1491146784": ("7327cb1667a4", "d75618b14593"),
    "gh-repo-1477426819": ("831b029d67c3",),
    "joyai-echo": ("9681613904a2",),
    "gh-repo-1422602820": ("a04ef85a2c6b",),
    "kurocat": ("6ead15308f97",),
    "anatomy": ("b576f05da526",),
    "geo-sleuth": ("222c2ae51425",),
    "gh-repo-451809672": ("5a88d1e58e49",),
    "gh-repo-1325479147": ("254bc614643b",),
    "aora-bot": ("65390dd9972e",),
}


def source(item):
    if item.get("unavailable"):
        return ""
    url = item.get("poster") or (item.get("url") if item.get("kind") in ("image", "gif") else "")
    if not isinstance(url, str) or not url.startswith("https://") or len(url) > 4096:
        return ""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return ""
    if not host or parts.username or parts.password or parts.path.lower().endswith(
            (".svg", ".svgz", ".avif", ".mp4", ".webm", ".mov", ".m3u8", ".mp3", ".wav", ".ogg")):
        return ""
    if any(host == site or host.endswith("." + site) for site in ("x.com", "twitter.com", "twimg.com")):
        return ""
    return url


def selected(project, card=False):
    media = project.get("media", [])
    picks = PICKS.get(project["id"], ())
    ids = ([picks[-1 if card else 0]] if picks else []) + [project.get("featuredId")]
    for key in ids:
        match = next((m for m in media if m.get("id") == key and source(m)), None)
        if match:
            return match
    return next((m for m in media if source(m)), {})


def targets(catalog):
    """First every cover, then the first few detail thumbnails. Never read the candidate list."""
    projects = {p["id"]: p for p in catalog["projects"]}
    order = list(dict.fromkeys(catalog.get("featuredIds", []) + list(reversed(projects))))
    urls = []
    for key in order:
        if key in projects:
            urls.extend(source(selected(projects[key], card)) for card in (False, True))
    for key in order:
        urls.extend(source(m) for m in projects.get(key, {}).get("media", [])[:5])
    return list(dict.fromkeys(url for url in urls if url))[:MAX_SOURCES]


def _digest(url):
    return hashlib.sha256(url.encode()).hexdigest()


def github_contents(url):
    """The same public file, via the official unauthenticated GitHub Contents API."""
    parts = urlsplit(url)
    if parts.netloc != "raw.githubusercontent.com" or parts.query:
        return None
    match = re.fullmatch(r"/([A-Za-z0-9-]+)/([\w.-]+)/([A-Za-z0-9_.-]+)/(.+)", parts.path)
    if not match or any(part in ("", ".", "..") for part in parts.path[1:].split("/")):
        return None
    owner, repo, ref, path = match.groups()
    return f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"


def _write(path, body):
    temp = path.with_suffix(path.suffix + ".part")
    with temp.open("wb") as handle:
        handle.write(body)
    os.replace(temp, path)


class PreviewCache:
    def __init__(self, folder, *, client=None, encoder=encode_previews):
        self.folder = Path(folder)
        self.manifest = self.folder / "index.json"
        self.client = client or SafeHttpClient(timeout=7, max_bytes=16 * 1024 * 1024, retries=0)
        self.encoder = encoder
        self.retry = {}
        self.github_requests = []
        self.records = {}
        try:
            data = json.loads(self.manifest.read_text(encoding="utf-8"))
            for key, entry in data.items():
                name, stamp = entry
                if (re.fullmatch("[a-f0-9]{64}", name) and isinstance(stamp, (int, float))
                        and all((self.folder / (name + suffix)).is_file() for suffix in (".webp", "-sm.webp"))):
                    self.records[key] = (name, stamp)
        except (ValueError, TypeError, AttributeError, OSError):
            pass  # Missing and damaged indexes are rebuilt without touching source records.
        self.allowed = frozenset(entry[0] for entry in self.records.values())

    def decorate(self, catalog):
        records = self.records
        if not records:
            return
        for project in catalog["projects"]:
            for item in project.get("media", []):
                url = source(item)
                entry = records.get(_digest(url)) if url else None
                if entry:
                    path = "/previews/" + entry[0]
                    item.update(preview=path + ".webp", thumbnail=path + "-sm.webp")

    def read(self, name):
        match = FILE.fullmatch(name)
        if not match or match[1] not in self.allowed:
            return None
        path = self.folder / name
        try:
            if not path.is_symlink() and path.is_file() and path.stat().st_size <= 512 * 1024:
                return path.read_bytes()
        except OSError:
            pass
        return None

    def _build(self, url):
        via_api = False
        try:
            response = self.client.request(url, headers={"Accept": "image/webp,image/jpeg,image/png,image/gif"})
        except DiscoveryError as exc:
            alt = github_contents(url)
            now = time.monotonic()
            self.github_requests = [stamp for stamp in self.github_requests if now - stamp < 3600]
            if (not alt or exc.code not in ("network_timeout", "network_unavailable", "network_dns")
                    or len(self.github_requests) >= 20):
                raise
            self.github_requests.append(now)
            via_api = True
            response = self.client.request(alt, headers={"Accept": "application/vnd.github.raw+json"}, allow_redirects=False)
        mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
        formats = ("image/gif", "image/png", "image/webp", "image/jpeg", "application/octet-stream")
        if response.status != 200 or (mime not in formats and not (via_api and mime == "application/vnd.github.raw+json")):
            raise ValueError("unsupported image response")
        large, small = self.encoder(response.body)
        if not all(0 < len(blob) <= 512 * 1024 and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP" for blob in (large, small)):
            raise ValueError("invalid WebP derivative")
        name = hashlib.sha256(large + small).hexdigest()
        _write(self.folder / (name + ".webp"), large)
        _write(self.folder / (name + "-sm.webp"), small)
        return name

    def warm(self, catalog, *, limit=8, stopped=None, clock=time.time):
        """Single writer. Publish only complete pairs and back off failed hosts per source."""
        self.folder.mkdir(exist_ok=True, parents=True)
        queue = {_digest(url): url for url in targets(catalog)}
        now = clock()
        before = self.records
        records = {key: v for key, v in before.items() if key in queue}
        self.retry = {k: when for k, when in self.retry.items() if k in queue and when > now}
        done = failed = 0
        for key, url in queue.items():
            if done + failed >= limit or (stopped and stopped.is_set()):
                break
            if key in self.retry or (key in records and now - records[key][1] < TTL):
                continue
            try:
                records[key] = (self._build(url), now)
                done += 1
            except (DiscoveryError, OSError, ValueError):
                failed += 1
                self.retry[key] = now + 6 * 3600
        if records != before:
            _write(self.manifest, json.dumps(records, separators=(",", ":")).encode())
            self.records = records
            self.allowed = frozenset(entry[0] for entry in records.values())
            for path in self.folder.glob("*.webp"):
                match = FILE.fullmatch(path.name)
                if match and match[1] not in self.allowed and path.stat().st_mtime < now - 86400:
                    path.unlink(missing_ok=True)
        return done, failed, records != before

    def start(self, store, stop, public_catalog):
        def loop():
            previous = None
            due = 0
            while not stop.is_set():
                try:
                    version = store.get_meta("catalogVersion", 1)
                    if version != previous or time.monotonic() >= due:
                        # Curated guides correct some older source URLs. Warm the
                        # exact public revision, never the uncorrected database row.
                        catalog = public_catalog()
                        done, failed, changed = self.warm(catalog, limit=4, stopped=stop)
                        if stop.is_set():
                            return
                        if changed:
                            store.touch_catalog()
                        if failed:
                            print("preview sources deferred:", failed, file=sys.stderr)
                        previous = catalog["catalogVersion"]
                        due = time.monotonic() + (3 if done + failed == 4 else 900)
                except Exception as exc:
                    print("preview worker deferred:", type(exc).__name__, file=sys.stderr)
                    if stop.wait(60):
                        return
                stop.wait(3)

        worker = threading.Thread(target=loop, name="atlas-previews", daemon=True)
        worker.start()
        return worker
