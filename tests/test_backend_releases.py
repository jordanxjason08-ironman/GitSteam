import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from backend.errors import DiscoveryError
from backend.github import GitHubClient
from backend.releases import ReleaseLookup, release_info, release_page


BASE = "https://github.com/Author/Tool/releases/"


def asset(name, **overrides):
    return dict({"name": name, "size": 65536, "state": "uploaded",
                 "browser_download_url": BASE + "download/v1/" + name}, **overrides)


def release(*files, **overrides):
    return dict({"tag_name": "v1", "html_url": BASE + "tag/v1", "assets": list(files)}, **overrides)


class ReleaseTests(unittest.TestCase):
    def test_history_keeps_other_files_and_prereleases_without_recommending_them_as_installers(self):
        preview = release(asset("Tool-x64-setup.exe"), asset("checksums.txt"),
                          asset("tool.update.zip"), asset("bad.exe", browser_download_url="https://elsewhere.test/"),
                          asset("fake.dmg", state="new"), prerelease=True, published_at="2026-12-15T10:00:00Z")
        rows = [release(draft=True), preview, release(html_url=BASE+"tag/v2"),
                release(tag_name="v0", html_url=BASE+"tag/v0")]
        page = release_page("author/tool", rows, 2, True)
        self.assertEqual(page["nextPage"], 3)
        self.assertTrue(page["incomplete"])
        self.assertEqual([r["tag"] for r in page["releases"]], ["v1", "v0"])
        item, source_only = page["releases"]
        self.assertTrue(item["prerelease"])
        self.assertTrue(item["incomplete"])
        self.assertEqual(item["publishedAt"], preview["published_at"])
        self.assertEqual([f["name"] for f in item["files"]], ["Tool-x64-setup.exe","checksums.txt","tool.update.zip"])
        self.assertEqual([f["name"] for f in item["packages"]], ["Tool-x64-setup.exe"])
        self.assertEqual(source_only["files"], [])
        self.assertNotIn("https://", str(page))

    def test_scoped_tags_are_verified_and_large_file_lists_are_not_truncated(self):
        files = [asset(f"file-{i}.txt", browser_download_url=BASE+f"download/pkg%2Fv1%2B2/file-{i}.txt")
                 for i in range(102)]
        data = release(*files, tag_name="pkg/v1+2", html_url=BASE+"tag/pkg/v1%2B2")
        self.assertEqual(len(release_info("author/tool",data)["files"]), 102)
        for tag in ("pkg/../v1", "pkg//v1", ".", "pkg/%2f", "a?download", "a#b"):
            with self.assertRaises(DiscoveryError):
                release_info("author/tool", release(tag_name=tag, html_url=BASE+"tag/"+tag))

    def test_pagination_rebuilds_the_github_path_and_pages_are_cached_independently(self):
        http = Mock()
        reply = http.request.return_value
        reply.status, reply.body = 200, b"[]"
        reply.headers = {"link":'<https://other.invalid/example>; rel="next"'}
        client = GitHubClient(http)
        self.assertEqual(client.release_page("owner/tool", 2), ([], True))
        self.assertEqual(http.request.call_args[0][0], "https://api.github.com/repos/owner/tool/releases?per_page=25&page=2")
        self.assertNotIn("Authorization", http.request.call_args[1]["headers"])
        reply.body = b"{}"
        with self.assertRaises(DiscoveryError):
            client.release_page("owner/tool", 1)
        lookup = ReleaseLookup()
        with patch.object(GitHubClient, "release_page", side_effect=[([release()],True),([],False)]) as fetch:
            for _ in range(2):
                self.assertEqual(lookup.lookup("author/tool",1)["nextPage"],2)
                self.assertIsNone(lookup.lookup("author/tool",2)["nextPage"])
            self.assertEqual(fetch.call_count,2)
        with patch.object(GitHubClient, "latest_release", return_value=None):
            self.assertIsNone(lookup.lookup("author/tool")["tag"])

    def test_recognizes_platform_and_chip_but_not_ambiguous_archives(self):
        names = ["Cat-universal.dmg", "Cat-x64-setup.exe", "Cat-linux-x86_64.AppImage",
                 "Cat-win-ARM64.zip", "app-release.apk", "Tool-mac-arm64.zip", "site.zip",
                 "cat-dbg.txt", "Tool-mac-source.zip", "Tool-win-debug.zip", "server.msi",
                 "tool-update.exe", "tool.dmg.sha256", "tool.exe", "cat-win-x64.zip.sig"]
        result = release_info("author/tool", release(*map(asset, names)))
        self.assertEqual([(f["system"], f["arch"]) for f in result["packages"]],
                         [("macOS", "通用"), ("Windows", "x64"), ("Linux", "x64"),
                          ("Windows", "ARM64"), ("Android", ""), ("macOS", "ARM64")])
        self.assertNotIn("browser_download_url", result["packages"][0])

    def test_guards_against_wrong_repository_version_and_untrusted_asset_links(self):
        for changed in ({"html_url": BASE.replace("/Tool/", "/Other/") + "tag/v1"},
                        {"prerelease": True}, {"draft": True}, {"tag_name": "../bad"},
                        {"tag_name": "v2"}, {"assets": None}):
            with self.assertRaises(DiscoveryError):
                release_info("author/tool", release(**changed))
        data = release(asset("../other.dmg"), asset("fake.dmg", browser_download_url="https://example.com/"),
                       asset("Tool.dmg", size=0), asset("Tool.dmg", state="new"),
                       asset("Tool.dmg", browser_download_url=BASE + "download/v2/Tool.dmg"))
        self.assertEqual(release_info("author/tool", data)["packages"], [])

    def test_no_formal_release_and_rate_limits_are_distinct(self):
        client = GitHubClient()
        with patch.object(client, "_api", side_effect=DiscoveryError("repository_not_found", "", "")):
            self.assertIsNone(client.latest_release("author/tool"))
        with patch.object(client, "_api", side_effect=DiscoveryError("github_rate_limit", "", "")):
            with self.assertRaises(DiscoveryError):
                client.latest_release("author/tool")
        with patch.object(GitHubClient, "latest_release", return_value=None) as query:
            lookup = ReleaseLookup()
            for _ in range(2):
                self.assertEqual(lookup.lookup("author/tool"), {"repo": "author/tool", "tag": None, "packages": []})
            query.assert_called_once_with("author/tool")

    def test_concurrent_visits_coalesce_and_failed_reads_back_off(self):
        lookup = ReleaseLookup()
        started, finish = threading.Event(), threading.Event()

        def read(repo):
            started.set()
            finish.wait(2)
            return release_info(repo, release(asset("App.dmg")))

        with patch.object(lookup, "_read", side_effect=read) as fetch, ThreadPoolExecutor(2) as pool:
            first = pool.submit(lookup.lookup, "author/tool")
            self.assertTrue(started.wait(2))
            second = pool.submit(lookup.lookup, "author/tool")
            finish.set()
            self.assertEqual(first.result(), second.result())
            self.assertEqual(fetch.call_count, 1)
        with patch.object(lookup, "_read", side_effect=DiscoveryError("network_timeout", "", "")) as fetch:
            for _ in range(2):
                with self.assertRaises(DiscoveryError) as caught:
                    lookup.lookup("author/other")
                self.assertEqual(caught.exception.code, "release_unavailable")
                self.assertIn("发布页", caught.exception.action)
            self.assertEqual(fetch.call_count, 1)
