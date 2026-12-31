"""Chinese display overlays; official source records are never rewritten."""
import copy
import html
import json
import re
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

from .net import SafeHttpClient


DAILY_LIMIT = 4500  # Leave headroom below MyMemory's anonymous 5,000-char quota.
MAX_SEGMENT_BYTES = 450


def normalized(text):
    return " ".join(str(text or "").split())


def needs_translation(text):
    return bool(re.search(r"[A-Za-z]", text) and not re.search(r"[\u3400-\u9fff]", text))


def segments(text):
    """Use word boundaries while respecting the provider's 500-byte limit."""
    result, current = [], ""
    for word in text.split():
        if len(word.encode("utf-8")) > MAX_SEGMENT_BYTES:
            raise ValueError("Translation word exceeds provider limit")
        candidate = (current + " " + word).strip()
        if len(candidate.encode("utf-8")) > MAX_SEGMENT_BYTES:
            result.append(current)
            current = word
        else:
            current = candidate
    if current:
        result.append(current)
    return result


class ChineseLocalizer:
    def __init__(self, path, curated_path, on_changed=None, http=None, clock=None):
        self.lock = threading.RLock()
        self.clock = clock or time.time
        self.on_changed = on_changed or (lambda: None)
        self.http = http or SafeHttpClient(timeout=4, max_bytes=65536, retries=0)
        self.connection = sqlite3.connect(str(path), check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript("""
            CREATE TABLE IF NOT EXISTS translations (
                source TEXT PRIMARY KEY, target TEXT, provider TEXT,
                priority INTEGER NOT NULL DEFAULT 10, retry_at REAL NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS usage (day TEXT PRIMARY KEY, characters INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS translation_meta (key TEXT PRIMARY KEY, value REAL NOT NULL);
        """)
        self.cache = {r["source"]: (r["target"], r["provider"]) for r in self.connection.execute(
            "SELECT source,target,provider FROM translations WHERE target IS NOT NULL")}
        curated_path = Path(curated_path)
        entries = json.loads(curated_path.read_text(encoding="utf-8")).get("entries", {}) if curated_path.is_file() else {}
        changed = False
        with self.connection:
            for source, target in entries.items():
                source = normalized(source)
                if not isinstance(target, str) or not re.search(r"[\u3400-\u9fff]", target):
                    raise ValueError("Chinese display translation is incomplete")
                if self.cache.get(source) != (target, "edited"):
                    self.connection.execute("INSERT OR REPLACE INTO translations(source,target,provider) VALUES (?,?,?)",
                                            (source, target, "edited"))
                    self.cache[source] = (target, "edited")
                    changed = True
        if changed:
            self.on_changed()

    def close(self):
        with self.lock:
            self.connection.close()

    def _lookup(self, text, priority=10):
        source = normalized(text)
        with self.lock:
            if source in self.cache:
                return self.cache[source]
            if not source or not needs_translation(source):
                return text, "native"
            if len(source) <= 2000:
                with self.connection:
                    self.connection.execute("INSERT INTO translations(source,priority) VALUES (?,?) "
                                            "ON CONFLICT(source) DO UPDATE SET priority=MIN(priority,excluded.priority)",
                                            (source, priority))
        return text, "pending"

    def project(self, project):
        if project.get("origin") != "github-discovery":
            return project
        result = copy.deepcopy(project)
        guide = result.get("guide", {})
        if guide.get("mode") == "edited":
            provider = "edited"
        else:
            original = result.get("subtitleOriginal", result["subtitle"])
            translated, provider = self._lookup(original, 0)
            result["subtitle"] = translated
            if translated != original:
                result["subtitleOriginal"] = original
        pending = int(provider == "pending")
        if guide.get("mode") == "readme":
            originals = {}
            for obj, key in ((result, "watch"), (result, "steps"), (guide, "features"), (guide, "requirements")):
                raw = obj.get(key)
                if not raw:
                    continue
                values = raw if isinstance(raw, list) else [raw]
                pairs = [self._lookup(value, 1 if key == "watch" else 2) for value in values]
                pending += sum(source == "pending" for _, source in pairs)
                texts = [text for text, _ in pairs]
                if key == "steps":
                    # The ordered list supplies numbering even when only some steps were extracted.
                    texts = [re.sub(r"^\s*\d{1,3}[.)、]\s+(?=\S)", "", text) for text in texts]
                if texts != values:
                    originals[key] = raw
                    obj[key] = texts if isinstance(raw, list) else texts[0]
            if originals:
                guide["originals"] = originals
        for item in result.get("media", []):
            original_title = item.get("titleOriginal", item["title"])
            title, source = self._lookup(original_title)
            item["title"] = title
            if title != original_title:
                item["titleOriginal"] = original_title
            pending += int(source == "pending")
        result["localization"] = {"language": "zh-CN", "subtitle": provider, "pending": pending}
        return result

    def _day(self):
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        # Provider quota is not assumed to reset exactly on our local midnight.
        return now.strftime("%Y-%m-%d"), (now + timedelta(days=1)).replace(hour=1, minute=0, second=0, microsecond=0).timestamp()

    def status(self):
        with self.lock:
            day, _ = self._day()
            row = self.connection.execute("SELECT characters FROM usage WHERE day=?", (day,)).fetchone()
            pending = self.connection.execute("SELECT COUNT(*) FROM translations WHERE target IS NULL").fetchone()[0]
            return {"enabled": True, "translated": len(self.cache), "pending": pending,
                    "dailyCharacters": row[0] if row else 0, "dailyLimit": DAILY_LIMIT}

    def process_one(self, preferred=None):
        """One bounded read-only request group; no network occurs during page GETs."""
        with self.lock:
            now = self.clock()
            blocked = self.connection.execute("SELECT value FROM translation_meta WHERE key='blocked_until'").fetchone()
            if blocked and blocked[0] > now:
                return False
            if preferred is not None:
                row = self.connection.execute("SELECT * FROM translations WHERE source=? AND target IS NULL AND retry_at<=?",
                                              (normalized(preferred), now)).fetchone()
            else:
                row = self.connection.execute("SELECT * FROM translations WHERE target IS NULL AND retry_at<=? ORDER BY priority,rowid LIMIT 1",
                                              (now,)).fetchone()
            if not row:
                return False
            source = row["source"]
            day, tomorrow = self._day()
            used = self.connection.execute("SELECT characters FROM usage WHERE day=?", (day,)).fetchone()
            if (used[0] if used else 0) + len(source) > DAILY_LIMIT:
                return False
            # Claim before I/O. Persist usage even on uncertain network outcomes.
            with self.connection:
                self.connection.execute("INSERT INTO usage VALUES (?,?) ON CONFLICT(day) DO UPDATE SET characters=characters+excluded.characters",
                                        (day, len(source)))
                self.connection.execute("UPDATE translations SET retry_at=? WHERE source=?", (now + 1800, source))
        quota = False
        try:
            translated = []
            for part in segments(source):
                response = self.http.request("https://api.mymemory.translated.net/get?" + urlencode({"q": part, "langpair": "en|zh-CN"}))
                if response.status == 429:
                    quota = True
                    raise ValueError("Translation quota")
                if response.status != 200:
                    raise ValueError("Translation unavailable")
                data = json.loads(response.text())
                if data.get("quotaFinished") or data.get("responseStatus") in (403, 429):
                    quota = True
                    raise ValueError("Translation quota")
                value = html.unescape(data.get("responseData", {}).get("translatedText", "")).strip()
                if data.get("responseStatus") != 200 or not value or len(value) > 4000 or "<html" in value.lower():
                    raise ValueError("Invalid translation")
                translated.append(value)
            target = "".join(translated)
            if not re.search(r"[\u3400-\u9fff]", target):
                raise ValueError("No Chinese translation")
            with self.lock, self.connection:
                self.connection.execute("UPDATE translations SET target=?,provider='mymemory',retry_at=0 WHERE source=?", (target, source))
                self.cache[source] = (target, "mymemory")
            self.on_changed()
            return True
        except Exception:
            # Provider errors never enter user-facing copy or masquerade as Chinese.
            with self.lock, self.connection:
                self.connection.execute("INSERT OR REPLACE INTO translation_meta VALUES ('blocked_until',?)", (tomorrow if quota else now + 60,))
            return False
