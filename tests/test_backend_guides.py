import copy
import json
import tempfile
import unittest
from pathlib import Path

from backend.guides import display_project, extract_guide, load_guides
from backend.localization import ChineseLocalizer
from backend.scoring import build_project


class ProjectGuides(unittest.TestCase):
    def test_image_correction_only_changes_the_exact_legacy_display_url(self):
        notes = load_guides(Path(__file__).resolve().parents[1] / "src/project-guides.json")
        raw = self.sample("Current", project_id=763195774, repo="litecanvas/game-engine")
        del raw["guide"]
        base = "https://raw.githubusercontent.com/litecanvas/game-engine/main/"
        raw["media"] = [dict(id="old", kind="image", url=base+"The litecanvas color palette"),
                        dict(id="new", kind="image", url=base+"new.png")]
        raw["featuredId"] = "old"
        before = copy.deepcopy(raw)
        result = display_project(raw, notes)
        self.assertEqual(result["media"][0]["url"], base+".github/_assets/palette.png")
        self.assertEqual(result["featuredId"], result["media"][0]["id"])
        self.assertEqual(result["media"][1], raw["media"][1])
        self.assertEqual(raw, before)
        raw["guide"] = {"mode": "readme", "readmeSha256": "updated"}
        self.assertEqual(display_project(raw, notes)["media"], before["media"])

    def sample(self, text, description="Sound sketchbook", project_id=9, repo="studio/sound"):
        return build_project({
            "metadata": {"description": description, "full_name": repo, "id": project_id},
            "readme": text, "readmeUrl": "https://github.com/" + repo + "/blob/main/README.md",
            "media": [], "liveDemos": [], "sources": []
        }, {"category": "creation", "decision": "published"})

    def test_late_usage_and_limits_are_kept_but_code_badges_and_sponsors_are_not(self):
        fence = chr(96) * 3
        doc = """# Sound
Sound is an interactive music notebook
that highlights the current note.

## Features
- **Replay** the selected bars at half speed.
![Not an instruction](https://example.org/large.jpg)

## Contributing
""" + ("Open an issue to help improve the tests.\n" * 550) + """
## Startup requirements
Use a browser that supports Web Audio.

## Getting started
<!-- Open a private page in another tab. -->
1. Open the [online demo](https://example.org/) and select a track.
2. Press the blue button to
   hear the selected track.
""" + fence + """sh
// Open a terminal and run all commands.
""" + fence + """
3. Adjust the tempo to hear each instrument.
## Sponsors
Open our sponsorship page to help support us.
"""
        item = self.sample(doc)
        self.assertEqual(item["watch"], "Sound is an interactive music notebook that highlights the current note.")
        self.assertEqual(item["guide"]["features"], ["Replay the selected bars at half speed."])
        self.assertEqual(item["guide"]["requirements"], ["Use a browser that supports Web Audio."])
        self.assertEqual(item["steps"], ["Open the online demo and select a track.",
                                        "Press the blue button to hear the selected track.",
                                        "Adjust the tempo to hear each instrument."])
        self.assertNotIn("sponsor", json.dumps(item))
        self.assertNotIn("terminal", json.dumps(item))

    def test_guide_prioritizes_uses_and_keeps_code_internals_out_of_features(self):
        doc = """# Canvas
Canvas is an editor for interactive drawings.
## Features
Sketch.draw() calls the Drawer state machine.
The renderer is heavily commented for people extending it.
Record an animation and export the result.
## Use cases
Use drum beats to change the radius of a circle.
## Internals
This engine can reference the shared buffer.
"""
        result = extract_guide(doc)
        self.assertEqual(result["guide"]["features"], [
            "Use drum beats to change the radius of a circle.",
            "Record an animation and export the result."])
        self.assertEqual(result["steps"], [])

    def test_seed_captions_require_both_repo_and_exact_text(self):
        notes = load_guides(Path(__file__).resolve().parents[1] / "src/project-guides.json")
        note = notes["seedOverviews"]["earshot"]
        title = "Interface · a key pressed on a mechanical keyboard"
        raw = {"id": "earshot", "repo": note["repo"],
               "media": [{"id": "one", "title": title}, {"id": "two", "title": title+"!"}]}
        before = copy.deepcopy(raw)
        shown = display_project(raw, notes)
        self.assertEqual(shown["media"][0]["title"], "界面交互 · 机械键盘按键")
        self.assertEqual(shown["media"][0]["titleOriginal"], title)
        self.assertEqual(shown["media"][1], raw["media"][1])
        self.assertEqual(display_project(dict(raw, repo="different"), notes)["media"], raw["media"])
        self.assertEqual(raw, before)

    def test_detail_notes_match_the_seed_and_the_reviewed_upstream_revision(self):
        notes = load_guides(Path(__file__).resolve().parents[1] / "src/project-guides.json")
        seed = {"id": "kurocat", "repo": notes["seedOverviews"]["kurocat"]["repo"]}
        self.assertTrue(display_project(seed, notes)["overview"])
        self.assertNotIn("overview", display_project(dict(seed, repo="https://example.org"), notes))
        raw = self.sample("The tool draws circles.", project_id=1245060445, repo="eaviles/Ollin")
        sha = notes["projects"][raw["id"]]["readmeSha256"]
        raw["guide"]["readmeSha256"] = sha
        shown = display_project(raw, notes)
        self.assertEqual(shown["guide"]["readmeSha256"], sha)
        self.assertEqual(shown["guide"]["originals"]["watch"], raw["watch"])
        self.assertIn("HelloCircle", " ".join(shown["steps"]))
        self.assertTrue(shown["guide"]["requirements"])
        for guide in ({}, {"readmeSha256": "changed", "mode": "readme"}):
            self.assertNotEqual(display_project(dict(raw, guide=guide), notes)["guide"]["mode"], "edited")

    def test_chinese_document_has_no_invented_steps_or_repeated_intro(self):
        intro = "把一段录音转换为可以拖动的波形。"
        doc = "# 录音板\n" + intro + "\n## 使用方法\n1. 上传一段录音。\n2. 拖动标记选择片段。\n## 限制\n只支持单声道文件。"
        project = self.sample(doc, "")
        self.assertEqual(project["subtitle"], intro)
        self.assertEqual(project["watch"], "")
        self.assertEqual(project["steps"], ["上传一段录音。", "拖动标记选择片段。"])
        self.assertEqual(project["guide"]["requirements"], ["只支持单声道文件。"])
        self.assertFalse(extract_guide(doc, intro)["watch"])
        self.assertFalse(self.sample("# Title\n## Screenshots\n![screen](x)")["steps"])
        self.assertFalse(self.sample("")["learn"])

    def test_revised_readme_or_different_repository_cannot_receive_stale_editorial_copy(self):
        doc = "The editor lets you move individual notes on a grid."
        raw = self.sample(doc)
        before = copy.deepcopy(raw)
        note = dict(repository="studio/sound", readmeSha256=raw["guide"]["readmeSha256"],
                    subtitle="音符编辑工具", watch="编辑节奏", learn="能试听", steps=["拖动音符"])
        source = {"projects": {raw["id"]: note}, "reviewedAt": "2026-12-12"}
        self.assertEqual(display_project(raw, source)["guide"]["mode"], "edited")
        self.assertEqual(before, raw)
        for changed in (self.sample("New content"), self.sample(doc, repo="other/item")):
            self.assertEqual(display_project(changed, source)["guide"]["mode"], "readme")
        seed = dict(raw, origin="seed")
        self.assertIs(display_project(seed, source), seed)
        legacy = dict(raw, steps=["旧提示"])
        del legacy["guide"]
        self.assertEqual(display_project(legacy, {})["steps"], [])

    def test_display_layer_has_readable_notes_and_entry_only_if_existing(self):
        notes = load_guides(Path(__file__).resolve().parents[1] / "src/project-guides.json")
        for key, entry in notes["projects"].items():
            self.assertTrue(entry["steps"] and entry["learn"] and entry["watch"])
            self.assertNotIn("待整理", json.dumps(entry, ensure_ascii=False))
            self.assertRegex(entry["readmeSha256"], r"^[0-9a-f]{64}$")
        source = self.sample("old", project_id=1422602820, repo="StopBanning/toaster")
        del source["guide"]
        source["liveDemos"] = [{"url": "https://badgen.net/static/demo"}, {"url": "https://discord.gg/invite"}]
        empty = display_project(source, notes)
        self.assertEqual(empty["liveDemos"], [])
        self.assertNotIn("entry", empty["guide"])
        source["liveDemos"].append({"url": "https://toaster.locust.lol"})
        shown = display_project(source, notes)
        self.assertEqual(shown["guide"]["entry"]["title"], "打开网页版")
        self.assertIn("播放示例曲", shown["steps"][0])
        self.assertEqual(shown["subtitleOriginal"], source["subtitle"])

    def test_translation_queues_document_excerpts_once_and_preserves_raw_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = ChineseLocalizer(Path(folder) / "translations.sqlite3", Path(folder) / "none")
            self.addCleanup(cache.close)
            raw = self.sample("It turns field recordings into notes.\n## Usage\nPress play to hear each note.", "录音速写")
            a = cache.project(raw)
            self.assertEqual(a["localization"]["pending"], 2)
            cache.project(raw)
            self.assertEqual(cache.status()["pending"], 2)
            cache.cache[raw["watch"]] = ("把环境录音听写成音符。", "edited")
            result = cache.project(raw)
            self.assertIn("录音", result["watch"])
            self.assertEqual(result["guide"]["originals"]["watch"], raw["watch"])
            self.assertNotIn("originals", raw["guide"])
            self.assertEqual(result["localization"]["pending"], 1)
