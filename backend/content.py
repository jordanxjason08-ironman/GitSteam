import hashlib
import html
import re
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from .errors import DiscoveryError
from .net import public_hostname


def parse_repository(value):
    if isinstance(value, str):
        value = value.strip()
        if "://" in value:
            try:
                parsed = urlsplit(value)
                if (parsed.scheme == "https" and parsed.hostname == "github.com" and not parsed.username
                        and not parsed.password and parsed.port in (None, 443) and not parsed.query and not parsed.fragment):
                    value = parsed.path.strip("/")
                else:
                    value = ""
            except ValueError:
                value = ""
        else:
            value = value.rstrip("/")
        if value.endswith(".git"):
            value = value[:-4]
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", value or "") and value.split("/")[1] not in (".", ".."):
            return value
    raise DiscoveryError("invalid_repository", "仓库地址格式不正确。", "请填写 owner/repo 或 https://github.com/owner/repo，去掉文件和分支路径。", field="repositories")


def project_id(full_name, github_id=None):
    # GitHub repository ids survive renames; names can later belong to a new repo.
    if (type(github_id) is int and github_id > 0) or (
            isinstance(github_id, str) and github_id.isascii() and github_id.isdigit() and int(github_id) > 0):
        return "gh-repo-" + str(int(github_id))
    return "gh-" + hashlib.sha256(full_name.lower().encode("utf-8")).hexdigest()[:12]


def _safe_syntax(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme in ("http", "https") and public_hostname(parts.hostname)
                and parts.port in (None, 443 if parts.scheme == "https" else 80)
                and not parts.username and not parts.password and not any(ord(c) < 32 for c in url))
    except (ValueError, TypeError):
        return False


def _normal_url(value, source_url, repository, branch):
    value = html.unescape(value.strip().strip("<>"))
    if not value or value.startswith(("data:", "javascript:", "#")):
        return None
    if repository and not urlsplit(value).scheme and not value.startswith("//"):
        # README-root paths refer to the repository, not github.com's website root.
        base = "https://raw.githubusercontent.com/%s/%s/" % (repository, quote(branch, safe=""))
        source_path = urlsplit(source_url).path
        prefix = "/%s/blob/%s/" % (repository, quote(branch, safe=""))
        if not value.startswith("/") and source_path.startswith(prefix):
            readme_path = source_path[len(prefix):]
            if "/" in readme_path:
                base += readme_path.rsplit("/", 1)[0] + "/"
        value = urljoin(base, value.lstrip("/") if value.startswith("/") else value)
    else:
        value = urljoin(source_url, value)
    parts = urlsplit(value)
    if parts.hostname == "github.com":
        bits = parts.path.split("/")
        if len(bits) >= 6 and bits[3] in ("blob", "raw"):
            value = "https://raw.githubusercontent.com/" + "/".join(bits[1:3] + bits[4:])
    parts = urlsplit(value)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


class _MediaHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.entries = []
        self.links = []
        self.originals = {}
        self.video_poster = None
        self.video_depth = False
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        # Match HTML parsing when a README repeats an attribute such as src.
        data = dict(reversed(attrs))
        if tag == "video":
            self.video_depth = True
            self.video_poster = data.get("poster")
            if data.get("src"):
                self.entries.append((data["src"], "video", data.get("title", "官方演示视频"), self.video_poster))
        elif tag == "source" and self.video_depth and data.get("src"):
            self.entries.append((data["src"], "video", "官方演示视频", self.video_poster))
        elif tag == "img" and (data.get("src") or data.get("data-src")):
            src = data.get("src") or data.get("data-src")
            self.entries.append((src, "image", data.get("alt") or "官方展示图片", None))
            if self.anchor and re.search(r"\.(?:png|jpe?g|webp|avif)(?:[?#]|$)", self.anchor[0], re.I):
                self.originals[src] = self.anchor[0]
            if data.get("srcset"):
                sizes = re.findall(r"(?:^|,)\s*([^\s,]+)\s+(\d{1,5})[wx]\s*(?=,|$)", data["srcset"])
                if sizes:
                    self.originals.setdefault(src, max(sizes, key=lambda pair: int(pair[1]))[0])
        elif tag == "meta":
            prop = (data.get("property") or data.get("name") or "").lower()
            if prop in ("og:image", "og:image:url", "twitter:image") and data.get("content"):
                self.entries.append((data["content"], "image", "官方页面封面", None))
            elif prop in ("og:video", "og:video:url", "og:video:secure_url") and data.get("content"):
                self.entries.append((data["content"], "video", "官方页面演示", None))
        elif tag == "a" and data.get("href"):
            self.anchor = [data["href"], ""]

    def handle_data(self, data):
        if self.anchor:
            self.anchor[1] += data

    def handle_endtag(self, tag):
        if tag == "video":
            self.video_depth = False
            self.video_poster = None
        elif tag == "a" and self.anchor:
            self.links.append(tuple(self.anchor))
            self.anchor = None


def extract_media(text, source_url, repository=None, branch="main", is_public=None):
    """Extract links only; never fetch, mirror, execute or claim media playback."""
    checker = is_public or _safe_syntax
    parser = _MediaHTML()
    parser.feed(text[:2 * 1024 * 1024])
    entries = list(parser.entries)
    # A linked preview and its original are one demo. Keep the small URL as the stable identity.
    parser.originals.update(re.findall(r"\[!\[[^\]\n]*\]\(\s*([^\s)]+)\s*\)\]\(\s*([^\s)]+)\s*\)", text))
    # Common Markdown image/link syntax; also support reference-style images.
    definitions = dict(re.findall(r"(?m)^\s*\[([^\]]+)\]:\s*<?([^\s>]+)>?", text))
    for alt, target in re.findall(r"!\[([^\]]*)\]\(\s*(<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)", text):
        entries.append((target, "image", alt or "官方展示图片", None))
    for alt, reference in re.findall(r"!\[([^\]]*)\]\[([^\]]*)\]", text):
        if definitions.get(reference or alt):
            entries.append((definitions[reference or alt], "image", alt or "官方展示图片", None))
    links = list(parser.links)
    links.extend((target, label) for label, target in re.findall(r"(?<!!)\[([^\]]+)\]\(\s*(<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)", text))
    for url in re.findall(r"https?://[^\s<>\"')\]]+", text):
        if re.search(r"\.(mp4|webm|mov|gif|png|jpe?g|webp|avif)(?:[?#]|$)", url, re.I) or "/user-attachments/assets/" in url:
            entries.append((url.rstrip(".,;"), None, "官方演示", None))
    media, seen, demos = [], set(), []
    checked_hosts = {}

    def valid(url):
        if not url or not _safe_syntax(url):
            return False
        host = urlsplit(url).hostname
        if host not in checked_hosts:
            checked_hosts[host] = checker(url)
        return checked_hosts[host]

    for raw, hint, title, poster in entries:
        url = _normal_url(raw, source_url, repository, branch)
        if not valid(url) or url in seen:
            continue
        lowered = url.lower()
        path = urlsplit(url).path.lower()
        label = title.strip()[:160]
        if (any(marker in lowered for marker in ("shields.io/", "badgen.net/", "badge.fury.io/", "/workflows/", "/badge", "github.com/sponsors/"))
                or re.search(r"(?:^|[/_.-])(favicon|icon|logo|badge)(?:[/_.-]|$)", path)
                or re.search(r"\b(build|coverage|license|stars?|sponsors?|ci status)\b", label, re.I)):
            continue
        ext = path.rsplit(".", 1)[-1]
        if ext in ("mp4", "webm", "mov", "m4v"):
            kind, media_type = "video", "video"
        elif "/user-attachments/assets/" in path:
            kind, media_type = "video", "embed"
        elif ext == "gif":
            kind, media_type = "gif", "image"
        elif ext in ("png", "jpg", "jpeg", "webp", "avif", "svg") or hint == "image":
            kind, media_type = "image", "image"
        elif hint == "video":
            kind, media_type = "video", "embed"
        else:
            continue
        item = {"id": hashlib.sha256(url.encode()).hexdigest()[:12], "type": media_type, "kind": kind,
                "url": url, "title": label or "官方展示", "sourceUrl": source_url,
                "displayNote": "官方来源提取，播放由来源站提供", "checked": False}
        if media_type == "embed":
            item["displayNote"] = "官方演示入口，可在来源页观看"
        if kind == "image" and raw in parser.originals:
            try:
                original = _normal_url(parser.originals[raw], source_url, repository, branch)
            except ValueError:
                original = None
            if (original and original != url and urlsplit(original)[:2] == urlsplit(url)[:2] and valid(original)
                    and re.search(r"\.(?:png|jpe?g|webp|avif)$", urlsplit(original).path, re.I)):
                item["fullUrl"] = original
                seen.add(original)
        if poster:
            poster_url = _normal_url(poster, source_url, repository, branch)
            if valid(poster_url):
                item["poster"] = poster_url
        media.append(item)
        seen.add(url)
        if len(media) >= 30:
            break
    demo_seen = set()
    for raw, label in links:
        if not re.search(r"demo|playground|try\b|live\b|体验|试玩|演示", label, re.I):
            continue
        url = _normal_url(raw, source_url, repository, branch)
        if valid(url) and url not in demo_seen and url not in seen:
            demos.append({"url": url, "title": html.unescape(label).strip()[:120] or "官方体验", "embeddable": False})
            demo_seen.add(url)
    return {"media": media, "liveDemos": demos[:8]}
