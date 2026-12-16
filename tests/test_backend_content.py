import importlib.util
import json
import socket
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path


def backend_module(test, name):
    try:
        spec = importlib.util.find_spec("backend." + name)
    except ModuleNotFoundError:
        spec = None
    test.assertIsNotNone(spec, "backend.%s must implement the discovery contract" % name)
    return __import__("backend." + name, fromlist=[name])


class ContentTests(unittest.TestCase):
    def test_linked_originals_and_srcset_leave_stable_thumbnails(self):
        content = backend_module(self, "content")
        page = "https://github.com/dev/tool/blob/main/README.md"
        text = ('[![界面](small.png)](big.png)\n'
                '<img src="tiny.jpg" srcset="large.jpg 1400w, medium.jpg 500w">'
                '<a href="drawing.webp"><img src="preview.webp"></a>'
                '<a href="https://outside.test/other.jpg"><img src="bad.jpg"></a>')
        items = content.extract_media(text, page, "dev/tool", is_public=lambda url: True)["media"]
        originals = {m["url"].rsplit("/", 1)[-1]: m.get("fullUrl", "").rsplit("/", 1)[-1] for m in items}
        # The outside link can still be collected as a separate public image, never as a replacement.
        self.assertEqual(originals["bad.jpg"], "")
        self.assertEqual({k: v for k, v in originals.items() if v},
                         {"small.png": "big.png", "tiny.jpg": "large.jpg", "preview.webp": "drawing.webp"})
    def test_duplicate_src_uses_the_first_attribute_and_keeps_url_validation(self):
        content = backend_module(self, "content")
        readme = ('<img src=".github/palette.png" src="Palette description">'
                  '<img src="javascript:bad()" src="must-not-appear.png">')
        result = content.extract_media(readme, "https://github.com/owner/demo/blob/main/README.md",
                                       "owner/demo", is_public=lambda url: True)
        self.assertEqual([item["url"] for item in result["media"]],
                         ["https://raw.githubusercontent.com/owner/demo/main/.github/palette.png"])

    def test_extracts_markdown_html_relative_media_and_filters_badges(self):
        content = backend_module(self, "content")
        readme = """# Puppet
![Build](https://img.shields.io/badge/build-pass-green.svg)
![demo](docs/demo.gif)
![same](./docs/demo.gif)
<video controls poster="images/poster.png"><source src="clips/demo.mp4"></video>
<img src="/assets/screen.webp" alt="Editor screen">
[Demo](https://puppet.example/play)
![bad](http://127.0.0.1:4321/private.png)
![bad](javascript:alert(1))
"""
        result = content.extract_media(readme, "https://github.com/owner/puppet/blob/main/README.md",
                                       "owner/puppet", "main", is_public=lambda u: not ("127.0.0.1" in u))
        urls = [m["url"] for m in result["media"]]
        self.assertEqual(urls.count("https://raw.githubusercontent.com/owner/puppet/main/docs/demo.gif"), 1)
        self.assertIn("https://raw.githubusercontent.com/owner/puppet/main/clips/demo.mp4", urls)
        self.assertIn("https://raw.githubusercontent.com/owner/puppet/main/assets/screen.webp", urls)
        self.assertFalse(any("shields" in url or "127.0.0.1" in url for url in urls))
        self.assertTrue(all(m["sourceUrl"].endswith("README.md") for m in result["media"]))
        video = next(m for m in result["media"] if m["kind"] == "video")
        self.assertTrue(video["poster"].endswith("/images/poster.png"))
        self.assertEqual(result["liveDemos"][0]["url"], "https://puppet.example/play")

    def test_extracts_official_page_metadata_video_and_avoids_site_icons(self):
        content = backend_module(self, "content")
        html = '<meta property="og:image" content="/cover.png"><meta property="og:video" content="/demo.mp4"><img src="/favicon.png"><img src="/cover.png">'
        result = content.extract_media(html, "https://puppet.example/", is_public=lambda u: True)
        self.assertEqual(len(result["media"]), 2)
        self.assertEqual({m["kind"] for m in result["media"]}, {"image", "video"})
        self.assertTrue(all(m["sourceUrl"] == "https://puppet.example/" for m in result["media"]))

    def test_github_blob_and_user_attachment_video_links_are_usable(self):
        content = backend_module(self, "content")
        result = content.extract_media('![screen](https://github.com/o/r/blob/main/screen.png)\nhttps://github.com/user-attachments/assets/abc-def\n',
                                       "https://github.com/o/r/blob/main/README.md", "o/r", "main", is_public=lambda u: True)
        self.assertIn("https://raw.githubusercontent.com/o/r/main/screen.png", [m["url"] for m in result["media"]])
        self.assertEqual(next(m for m in result["media"] if m["type"] == "embed")["kind"], "video")

    def test_repository_input_rejects_extra_paths_and_specific_field(self):
        content = backend_module(self, "content")
        self.assertEqual(content.parse_repository("https://github.com/Owner/repo.git/"), "Owner/repo")
        for value in ["https://evil.example/o/r", "https://github.com/o/r/tree/main", "owner", "o/..", "https://user:pass@github.com/o/r"]:
            with self.subTest(value=value), self.assertRaises(Exception) as caught:
                content.parse_repository(value)
            self.assertEqual(caught.exception.field, "repositories")
            self.assertIn("owner/repo", caught.exception.action)


class NetworkTests(unittest.TestCase):
    def test_blocks_private_dns_and_revalidates_redirect_without_sending_token(self):
        net = backend_module(self, "net")
        calls = []
        def transport(url, **kwargs):
            calls.append((url, kwargs["headers"]))
            return net.Response(302, {"location": "http://127.0.0.1/private"}, b"", url)
        client = net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"], sleeper=lambda _: None)
        with self.assertRaises(Exception) as caught:
            client.request("https://api.github.com/repos/o/r", headers={"Authorization": "Bearer private"})
        self.assertEqual(caught.exception.code, "unsafe_url")
        self.assertEqual(len(calls), 1)
        with self.assertRaises(Exception):
            net.SafeHttpClient(resolver=lambda host: ["10.1.2.3"]).validate_url("https://site.example/x")

    def test_github_token_is_stripped_on_public_cross_host_redirect(self):
        net = backend_module(self, "net")
        seen = []
        def transport(url, **kwargs):
            seen.append(kwargs["headers"])
            if len(seen) == 1:
                return net.Response(302, {"location": "https://raw.githubusercontent.com/o/r/main/a"}, b"", url)
            return net.Response(200, {}, b"okay", url)
        client = net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"])
        client.request("https://api.github.com/repos/o/r", headers={"Authorization": "Bearer private"})
        self.assertIn("Authorization", seen[0])
        self.assertNotIn("Authorization", seen[1])

    def test_timeout_retries_are_finite_and_large_bodies_are_rejected(self):
        net = backend_module(self, "net")
        attempts = []
        def timeout(url, **kwargs):
            attempts.append(url)
            raise socket.timeout("secret must not appear")
        client = net.SafeHttpClient(transport=timeout, resolver=lambda host: ["93.184.216.34"], sleeper=lambda _: None)
        with self.assertRaises(Exception) as caught:
            client.request("https://api.github.com/repos/o/r")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(caught.exception.code, "network_timeout")
        self.assertNotIn("secret", str(caught.exception))
        client = net.SafeHttpClient(transport=lambda url, **kw: net.Response(200, {}, b"x" * 12, url), resolver=lambda host: ["93.184.216.34"], max_bytes=10)
        with self.assertRaises(Exception) as caught:
            client.request("https://site.example/")
        self.assertEqual(caught.exception.code, "response_too_large")

    def test_github_rate_limit_does_not_retry_and_includes_retry_time(self):
        net = backend_module(self, "net")
        github = backend_module(self, "github")
        calls = []
        def transport(url, **kwargs):
            calls.append(url)
            return net.Response(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1893456000"}, b'{"message":"API rate limit exceeded"}', url)
        client = github.GitHubClient(net.SafeHttpClient(transport=transport, resolver=lambda host: ["93.184.216.34"], sleeper=lambda _: None))
        with self.assertRaises(Exception) as caught:
            client.repository("owner/repo")
        self.assertEqual(len(calls), 1)
        self.assertEqual(caught.exception.code, "github_rate_limit")
        self.assertTrue(caught.exception.retry_at.endswith("Z"))


class ScoringTests(unittest.TestCase):
    def rich(self):
        return {"id": 12, "full_name": "studio/puppet", "name": "Puppet", "description": "Interactive 3D animation editor for creative coding", "topics": ["creative-coding", "animation", "3d"], "stargazers_count": 120, "forks_count": 10, "license": {"spdx_id": "MIT"}, "pushed_at": "2026-12-10T10:00:00Z", "created_at": "2026-12-09T10:00:00Z", "archived": False, "default_branch": "main", "html_url": "https://github.com/studio/puppet"}

    def test_high_score_explains_parts_but_missing_license_stays_candidate(self):
        scoring = backend_module(self, "scoring")
        readme = "# Puppet\n## Installation\n## Usage\n## Examples\n" + "Build animated interactive scenes with this editor. " * 20
        media = [{"kind": "video", "type": "video", "url": "https://studio.example/a.mp4"}]
        evaluation = scoring.evaluate(self.rich(), readme, media, [{"url": "https://studio.example"}], now=datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertGreaterEqual(evaluation["score"], 70)
        self.assertEqual(evaluation["decision"], "published")
        self.assertEqual(evaluation["mode"], "rules")
        self.assertGreaterEqual(len(evaluation["reasons"]), 6)
        repo = self.rich()
        repo["license"] = None
        evaluation = scoring.evaluate(repo, readme, media, [], now=datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertEqual(evaluation["decision"], "candidate")
        self.assertTrue(any("许可证" in value for value in evaluation["weaknesses"]))

    def test_unrelated_star_count_and_archived_repo_cannot_auto_publish(self):
        scoring = backend_module(self, "scoring")
        repo = self.rich()
        repo.update(description="A list of finance links", topics=["awesome-list"], name="Links", stargazers_count=999999)
        evaluation = scoring.evaluate(repo, "", [], [])
        self.assertLess(evaluation["score"], 70)
        self.assertEqual(evaluation["decision"], "candidate")
        repo = self.rich()
        repo["archived"] = True
        self.assertEqual(scoring.evaluate(repo, "## Usage\n" * 100, [{"kind": "video"}], ["demo"])["decision"], "candidate")

    def test_invalid_model_output_falls_back_and_unconfigured_mode_never_calls(self):
        scoring = backend_module(self, "scoring")
        evaluation = scoring.evaluate(self.rich(), "## Usage\n" * 100, [], [], model=lambda payload: {"score": "high", "summary": "claim"})
        self.assertEqual(evaluation["mode"], "rules")
        self.assertTrue(any("模型" in item for item in evaluation["weaknesses"]))
        self.assertEqual(scoring.evaluate(self.rich(), "", [], [])["mode"], "rules")


class ConfigTests(unittest.TestCase):
    def test_dotenv_is_data_only_environment_overrides_and_partial_model_is_disabled(self):
        config = backend_module(self, "config")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".env").write_text('GITHUB_TOKEN="$(touch should-not-exist)"\nAI_MODEL=explicit-model\n', encoding="utf-8")
            settings = config.Config.load(root, environ={"GITHUB_TOKEN": "environment-token"})
            self.assertEqual(settings.github_token, "environment-token")
            self.assertFalse(settings.model_configured)
            self.assertFalse((root / "should-not-exist").exists())


if __name__ == "__main__":
    unittest.main()
