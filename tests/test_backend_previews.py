import copy
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from backend.errors import DiscoveryError
from backend.net import Response
from backend.previews import PreviewCache, TTL, targets
from backend.seo import _preloads

BODY = b"RIFF0000WEBPtest"
URL = "https://raw.githubusercontent.com/Org/Repo/main/docs/hero.png"


def project(key, url):
    return {"id": key, "featuredId": "a", "media": [{"id": "a", "kind": "image", "url": url}]}


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.client = Mock()
        self.client.request.return_value = Response(200, {"content-type": "image/png"}, b"original", URL)
        self.cache = PreviewCache(self.root, client=self.client, encoder=lambda _: (BODY, BODY + b"sm"))
        self.catalog = {"projects": [project("item", URL)], "featuredIds": ["item"]}

    def test_only_eligible_published_sources_prioritize_covers(self):
        p = project("list", "https://example.org/example.jpg")
        p["media"].extend([
            {"kind": "video", "url": "https://example.org/video.mp4", "poster": "https://example.org/poster.jpg"},
            {"kind": "video", "url": "https://example.org/video2.mp4"},
            {"kind": "image", "url": "https://example.org/hidden", "unavailable": True},
            {"kind": "image", "url": "https://example.org/drawing.svg"},
        ])
        self.catalog["projects"] += [p, project("duplicate", URL), project("private", "http://localhost/a.png")]
        self.catalog["candidates"] = [project("candidate", "https://example.org/private.jpg")]
        self.assertEqual(targets(self.catalog), [URL, p["media"][0]["url"], p["media"][1]["poster"]])
        self.assertEqual(self.cache.warm(self.catalog, limit=1), (1, 0, True))
        self.assertEqual(self.client.request.call_args.args[0], URL)
        self.assertFalse(any(b"original" in p.read_bytes() for p in self.root.iterdir()))

    def test_restart_no_network_and_failure_keeps_last_preview_until_removal(self):
        self.cache.warm(self.catalog, clock=lambda: 10)
        cache = PreviewCache(self.root, client=self.client)
        public = copy.deepcopy(self.catalog)
        cache.decorate(public)
        item = public["projects"][0]["media"][0]
        self.assertEqual(item["url"], URL)
        name = item["preview"].split("/")[-1]
        self.assertEqual(cache.read(name), BODY)
        self.assertEqual(cache.read(item["thumbnail"].split("/")[-1]), BODY + b"sm")
        self.assertEqual(cache.warm(self.catalog, clock=lambda: 11), (0, 0, False))
        self.client.request.assert_called_once()
        self.client.request.side_effect = DiscoveryError("unsafe_url", "unreachable", "retry")
        self.assertEqual(cache.warm(self.catalog, clock=lambda: TTL+11), (0, 1, False))
        self.assertEqual(cache.warm(self.catalog, clock=lambda: TTL+12), (0, 0, False))
        self.assertEqual(self.client.request.call_count, 2)
        self.assertEqual(cache.read(name), BODY)
        cache.warm({"projects": []})
        self.assertIsNone(cache.read(name))
        self.assertIsNone(cache.read("index.json"))

    def test_worker_uses_the_public_url_instead_of_obsolete_imported_url(self):
        stop = threading.Event()
        store = Mock()
        store.get_meta.return_value = 3
        store.catalog.return_value = {"projects": [project("item", URL + "-obsolete")], "catalogVersion": 3}
        store.touch_catalog.side_effect = stop.set
        worker = self.cache.start(store, stop, lambda: dict(self.catalog, catalogVersion=3))
        try:
            self.assertTrue(stop.wait(2))
        finally:
            stop.set()
            worker.join(timeout=2)
        self.assertEqual(self.client.request.call_args.args[0], URL)
        self.cache.decorate(self.catalog)
        self.assertIn("thumbnail", self.catalog["projects"][0]["media"][0])

    def test_raw_fallback_exact_official_repo_without_credentials_and_bounded(self):
        error = DiscoveryError("network_timeout", "unreachable", "retry")
        self.client.request.side_effect = [error, Response(200, {"content-type": "application/vnd.github.raw+json; charset=utf-8"}, b"img", URL)]
        self.assertEqual(self.cache.warm(self.catalog), (1, 0, True))
        self.client.request.assert_called_with("https://api.github.com/repos/Org/Repo/contents/docs/hero.png?ref=main",
                                               headers={"Accept": "application/vnd.github.raw+json"}, allow_redirects=False)
        self.client.request.side_effect = error
        for url in (URL + "?token=test", URL.replace(".com/", ".com.example.org/")):
            with self.assertRaises(DiscoveryError):
                self.cache._build(url)
        self.assertEqual(self.client.request.call_count, 4)

    def test_verify_response_and_preload_only_safe_paths(self):
        self.client.request.return_value = Response(200, {"content-type": "text/html"}, b"html", URL)
        self.assertEqual(self.cache.warm(self.catalog), (0, 1, False))
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertIsNone(self.cache.read("../index.json"))
        a, b = project("a", URL), project("b", URL)
        path = "/previews/" + "f"*64 + ".webp"
        small = path.replace(".", "-sm.")
        a["media"][0]["preview"] = path
        b["media"][0]["thumbnail"] = small
        projects = {"a": a, "b": b}
        links = _preloads(None, None, projects, ["a", "b"])
        self.assertIn(path + '" fetchpriority="high"', links)
        self.assertIn(small, links)
        self.assertIn(path, _preloads("projects/a", "a", projects, []))
        a["media"][0]["preview"] = path + '" onload="unsafe'
        self.assertNotIn("unsafe", _preloads("projects/a", "a", projects, []))
