import copy
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from backend.config import Config
from backend.localization import ChineseLocalizer, DAILY_LIMIT, segments
from backend.net import Response


class TranslatorHTTP:
    def __init__(self):
        self.calls = []
        self.payload = {"responseStatus": 200, "responseData": {"translatedText": "可交互的创作演示"}}
        self.status = 200
        self.failure = None

    def request(self, url):
        self.calls.append(url)
        if self.failure:
            raise self.failure
        return Response(self.status, {}, json.dumps(self.payload).encode(), url)


class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.curated = self.root / "edited.json"
        self.curated.write_text(json.dumps({"entries": {"A dancing cat": "会跳舞的小猫"}}))
        self.http = TranslatorHTTP()
        self.now = [1796995834.0]
        self.changes = []
        self.localizer = self.open()
        self.changes.clear()

    def open(self):
        return ChineseLocalizer(self.root / "cache.sqlite3", self.curated,
                                lambda: self.changes.append(True), self.http, lambda: self.now[0])

    def tearDown(self):
        self.localizer.close()
        self.folder.cleanup()

    def project(self, subtitle="A dancing cat", title="A holographic card"):
        return {"id": "gh-repo-123", "origin": "github-discovery", "subtitle": subtitle,
                "media": [{"id": "gif-1", "kind": "gif", "url": "https://official.example/demo.gif",
                           "title": title, "sourceUrl": "https://github.com/maker/cat"}]}

    def test_curated_chinese_is_immediate_without_network_and_keeps_sources(self):
        project = self.project(title="官方动图")
        original = copy.deepcopy(project)
        shown = self.localizer.project(project)
        self.assertEqual(shown["subtitle"], "会跳舞的小猫")
        self.assertEqual(shown["subtitleOriginal"], "A dancing cat")
        self.assertEqual(shown["localization"]["pending"], 0)
        self.assertEqual(shown["media"], project["media"])
        self.assertEqual(project, original)
        self.assertEqual(self.http.calls, [])

    def test_mixed_copy_and_ordered_steps_keep_originals(self):
        self.localizer.close()
        self.curated.write_text(json.dumps({"entries": {"工具 · An app": "小工具",
                                                       "2. Open a session.": "2. 打开会话。"}}))
        self.localizer = self.open()
        project = self.project("工具 · An app", "演示")
        project.update(steps=["2. Open a session.", "3.14 版本可用。"], guide={"mode": "readme"})
        shown = self.localizer.project(project)
        self.assertEqual(shown["subtitle"], "小工具")
        self.assertEqual(shown["subtitleOriginal"], project["subtitle"])
        self.assertEqual(shown["steps"], ["打开会话。", "3.14 版本可用。"])
        self.assertEqual(shown["guide"]["originals"]["steps"], project["steps"])
        self.assertEqual(self.localizer.status()["pending"], 0)

    def test_seed_data_is_untouched_even_if_it_contains_english(self):
        project = self.project()
        project.pop("origin")
        self.assertIs(self.localizer.project(project), project)
        self.assertEqual(self.localizer.status()["pending"], 0)

    def test_get_queues_once_without_fetching_and_translation_updates_only_display(self):
        project = self.project()
        self.localizer.project(project)
        self.localizer.project(project)
        self.assertEqual(self.localizer.status()["pending"], 1)
        self.assertEqual(self.http.calls, [])
        self.assertTrue(self.localizer.process_one())
        shown = self.localizer.project(project)
        self.assertEqual(shown["media"][0]["title"], "可交互的创作演示")
        self.assertEqual(shown["media"][0]["titleOriginal"], "A holographic card")
        self.assertEqual(shown["media"][0]["id"], project["media"][0]["id"])
        self.assertEqual(shown["media"][0]["url"], project["media"][0]["url"])
        self.assertEqual(shown["media"][0]["sourceUrl"], project["media"][0]["sourceUrl"])
        self.assertEqual(len(self.changes), 1)
        self.assertFalse(self.localizer.process_one())

    def test_cache_persists_across_restart_and_does_not_call_provider_again(self):
        self.localizer.project(self.project())
        self.localizer.process_one()
        self.localizer.close()
        self.localizer = self.open()
        self.assertEqual(self.localizer.project(self.project())["media"][0]["title"], "可交互的创作演示")
        self.assertFalse(self.localizer.process_one())
        self.assertEqual(len(self.http.calls), 1)

    def test_source_changes_queue_new_translation_without_reusing_stale_text(self):
        old = self.project()
        self.localizer.project(old)
        self.localizer.process_one()
        changed = self.project(title="An entirely different scene")
        shown = self.localizer.project(changed)
        self.assertEqual(shown["media"][0]["title"], "An entirely different scene")
        self.assertNotIn("titleOriginal", shown["media"][0])
        self.assertEqual(shown["localization"]["pending"], 1)

    def test_timeout_retains_original_and_backoff_survives_restart(self):
        self.localizer.project(self.project())
        self.http.failure = TimeoutError()
        self.assertFalse(self.localizer.process_one())
        shown = self.localizer.project(self.project())
        self.assertEqual(shown["media"][0]["title"], "A holographic card")
        self.localizer.close()
        self.localizer = self.open()
        self.assertFalse(self.localizer.process_one())
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(self.changes, [])

    def test_daily_budget_prevents_outbound_request_and_resumes_next_day(self):
        self.localizer.project(self.project())
        day, _ = self.localizer._day()
        with self.localizer.connection:
            self.localizer.connection.execute("INSERT INTO usage VALUES (?,?)", (day, DAILY_LIMIT))
        self.assertFalse(self.localizer.process_one())
        self.assertEqual(self.http.calls, [])
        self.now[0] += 86400
        self.assertTrue(self.localizer.process_one())

    def test_quota_response_is_not_mistaken_for_translated_content(self):
        self.localizer.project(self.project())
        self.http.payload = {"responseStatus": 403, "quotaFinished": True,
                             "responseData": {"translatedText": "今日额度已用完"}}
        self.assertFalse(self.localizer.process_one())
        self.assertFalse(self.localizer.process_one())
        self.assertEqual(len(self.http.calls), 1)
        self.assertEqual(self.localizer.project(self.project())["media"][0]["title"], "A holographic card")

    def test_malformed_or_english_only_responses_never_enter_chinese_cache(self):
        self.localizer.project(self.project())
        self.http.payload = {"responseStatus": 200, "responseData": {"translatedText": "SERVICE UNAVAILABLE"}}
        self.assertFalse(self.localizer.process_one())
        self.assertEqual(self.localizer.status()["pending"], 1)

    def test_new_subtitles_take_priority_over_media_and_request_is_encoded(self):
        title = "A demo & q=other? #fragment"
        self.localizer.project(self.project(subtitle="A new creative tool", title=title))
        self.assertTrue(self.localizer.process_one())
        query = parse_qs(urlsplit(self.http.calls[0]).query)
        self.assertEqual(query["q"], ["A new creative tool"])
        self.assertEqual(query["langpair"], ["en|zh-CN"])
        self.localizer.process_one()
        self.assertEqual(parse_qs(urlsplit(self.http.calls[1]).query)["q"], [title])

    def test_long_inputs_keep_each_provider_segment_within_byte_limit(self):
        text = "école " * 180
        parts = segments(text)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(part.encode("utf-8")) <= 450 for part in parts))
        self.assertEqual(" ".join(parts), text.strip())

    def test_environment_enables_translation_without_enabling_a_paid_model(self):
        config = Config.load(self.root, environ={})
        self.assertTrue(config.translation_enabled)
        self.assertFalse(config.model_configured)
        self.assertFalse(Config.load(self.root, environ={"TRANSLATION_ENABLED": "0"}).translation_enabled)


if __name__ == "__main__":
    unittest.main()
