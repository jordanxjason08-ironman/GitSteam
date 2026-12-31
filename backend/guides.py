"""Select small, attributable, plain-text guides from untrusted repository documentation."""
import hashlib
import html
import json
import re
from urllib.parse import urlsplit


SECTIONS = (
    ("skip", r"contribut|sponsor|donat|funding|licen[cs]e|roadmap|changelog|credits?|acknowledg|badge|star history|table of contents|links|support us|thanks|community|feedback|security policy|benchmarks?|references|赞助|贡献|许可|致谢|鸣谢|更新日志|路线图|目录|交流群"),
    ("requirements", r"prerequisit|requirements?|limitations?|before you|compatibility|supported platforms|system needs|运行环境|前置|依赖|系统要求|兼容|注意事项|限制"),
    ("steps", r"start here|get(?:ting)? started|quick\s*start|first steps|how to (?:use|run|start)|usage|try it|tutorial|^start in |try online|快速|上手|入门|开始使用|用法|如何使用|操作步骤|使用方法|使用指南|操作指南"),
    ("features", r"features?|what (?:it|you)|highlights?|capabilities|how it works|功能|亮点|特性|工作原理|如何工作|能做什么"),
    ("intro", r"overview|introduction|^about|what is|^why |简介|概述|介绍|是什么"),
    ("examples", r"use cases?|examples?|what (?:can|to) (?:you )?(?:make|build)|things to try|applications|示例|应用场景|使用场景|可以做什么|适合谁"),
    ("skip", r"install|building|build from|development|implementation|internals|architecture|release|what.s new|screenshots?|faq|^api\b|^docs|^demos?|安装|编译|截图|示例|常见问题|开发环境|版本更新"),
)
ACTION = re.compile(
    r"\b(open|press|pick|select|choose|click|type|start|launch|create|draw|drag|play|load|add|save|upload|drop|connect|adjust|tap|enter|use|try|export|edit|set|run|switch|change)\b"
    r"|打开|新建|点击|选择|按下|导入|上传|拖动|保存|切换|输入|拖入|添加|播放|运行|调整|导出", re.I)
EXPLAINS = re.compile(
    r"^(?:(?:an?|the)\s+.{0,64}\b(?:library|editor|app|project|framework|engine|toolkit|tool|studio|visualizer)\b|.{1,48} means )|"
    r"\b(is|lets?|makes?|enables?|offers?|provides?|can|creates?|helps?|turns?|supports?|renders?|builds?|writes?|compiles?|allows?|converts?|paints?|get planned|analy[sz]es?|detects?|takes?|records?|transforms?)\b"
    r"|是|用来|能|帮助|可以|支持|用于|提供|通过|生成|实现|将|把|基于", re.I)
NOISE = re.compile(
    r"\b(?:state machine|heavily commented|internal implementation|class hierarchy)\b|\w+\.\w+\(\)|状态机|内部实现|源代码注释|"
    r"^(/|▶|see |watch |the documentation|you do not need|the script offers|blocked into|builds before|four highlights|the engine, the kit)|## |\b(?:documentation index|more details|pull request)\b|"
    r"https?://|www\.|\S+@\S+|shields\.io|^\W*(?:npm|pnpm|npx|yarn|pip3?|brew|sudo|git|cargo|docker|curl|wget|bash|cd|make|from|const|let|var|function)\s"
    r"|[{}<>\\|]|[;]\s*$|!\[|\]\(|\b(docs?|readme|install(?:ation)?|sponsor|discord|newsletter|donate|patreon|changelog|contributors?|roadmap|badge|license|copyright|github stars?|api[-_ ]?key)\b"
    r"|see (?:the|our) |click here|learn more|coming soon|work in progress|ignore (?:all|previous)|system prompt|求星|关注我们|安装命令|查看文档|点击这里|请参阅|阅读文档|计划支持|即将推出|忽略.*指令|私钥|密钥|口令", re.I)
HEADING = re.compile(r"^(#{1,6})\s+(.+)")
ITEM = re.compile(r"^(?:[-*+]|\d{1,3}[.)、])\s+")
LINK = re.compile(r"(!?)\[([^\]\n]{0,400})\](?:\([^)\n]{0,1200}\)|\[[^\]\n]{0,200}\])")
SENTENCE = re.compile(r"(?<=[。！？])\s*|(?<=[.!?])\s+(?=[A-Z0-9\u3400-\u9fff])")
CJK = re.compile(r"[\u3400-\u9fff]")


def _plain(value):
    value = LINK.sub(lambda m: " " if m[1] else m[2], value)
    value = html.unescape(re.sub(r"<[^<>\n]{1,600}>", " ", value))
    return " ".join(value.replace("*", "").replace("__", "").replace(chr(96), "").split()).strip(" >#·•-–—")


def _blocks(markdown):
    """Group wrapped lines and list items, ignoring code and hidden content."""
    sections = ["intro"]
    buffer = []
    hidden = ""
    for i, raw in enumerate(markdown.splitlines() + [""]):
        line = raw.strip()
        if hidden:
            if hidden in line.lower():
                hidden = ""
            continue
        start = re.search(r"<!--|<(script|style|svg|pre|iframe)\b", line, re.I)
        if line.startswith(("~~~", chr(96) * 3)) or (i == 0 and line == "---"):
            hidden, line = line[:3], ""
        elif start:
            end = "-->" if not start[1] else "</" + start[1].lower() + ">"
            if end not in line.lower():
                hidden = end
            line = ""
        if len(line) > 3000 or line.startswith(("|", "[!", "![", "[](", "[^", "<img", "<a ")):
            line = ""
        heading = HEADING.match(line)
        item = ITEM.match(line)
        if not line or heading or item:
            if buffer:
                yield sections[-1], _plain(" ".join(buffer))
                buffer.clear()
        if heading:
            depth = len(heading[1])
            sections = sections[:depth]
            title = _plain(heading[2]).casefold()
            kind = next((k for k, pat in SECTIONS if re.search(pat, title)), None)
            inherited = sections[-1] if depth > 2 else ("intro" if depth == 1 else "other")
            if sections[-1] == "skip" and depth > 2:
                kind = "skip"
            sections += [inherited] * (depth - len(sections))
            sections.append(kind or inherited)
        elif line and sections[-1] != "skip" and len(buffer) < 16:
            buffer.append(line[item.end():] if item else line)


def _key(text):
    return re.sub(r"[\W_]", "", text.casefold())


def extract_guide(markdown, subtitle=""):
    """Select complete sentences in source order. Never invent steps to fill gaps."""
    pools = {k: [] for k in ("intro", "other", "features", "steps", "requirements", "examples")}
    markdown = markdown or ""
    for section, paragraph in _blocks(markdown):
        if not paragraph or len(paragraph) > 4000:
            continue
        sentences = SENTENCE.split(paragraph)
        if len(sentences) > 1 and len(sentences[0]) < 28 and len(sentences[0]+sentences[1]) <= 170:
            sentences[:2] = [" ".join(sentences[:2])]
        for s in sentences[:3]:
            s = s.strip()
            if not (7 if CJK.search(s) else 20) <= len(s) <= 275:
                continue
            if NOISE.search(s) or s.endswith((":", "：", "…", "...")) or not (CJK.search(s) or len(s.split()) >= 4):
                continue
            if s.count("·") > 1 or (section == "steps" and not ACTION.search(s[:50])):
                continue
            if section == "examples" and not (EXPLAINS.search(s) or ACTION.search(s)):
                continue
            if section in ("other", "intro") and not EXPLAINS.search(s):
                continue
            if len(pools[section]) < 24:
                pools[section].append(s)
            if section in ("requirements", "steps"):
                break

    seen = {_key(subtitle)}

    def take(groups, count):
        chosen = []
        for group in groups:
            for s in pools[group]:
                key = _key(s)
                if not key or any(k and (key == k or (min(len(k), len(key)) > 18 and (key in k or k in key))) for k in seen):
                    continue
                seen.add(key)
                chosen.append(s)
                if len(chosen) == count:
                    return chosen
        return chosen

    pools["other"] = [s for s in pools["other"] if re.match(r"^.{1,44}\b(is (?:an?|the)|lets you|helps you)\b", s, re.I)]
    overview = take(("intro", "other", "features", "examples"), 1)
    steps = take(("steps",), 4)
    # Prefer a concrete use over renderer internals or a second marketing slogan.
    features = take(("examples",), 1)
    features += take(("features", "examples", "intro"), 3 - len(features))
    limits = take(("requirements",), 2)
    return {"watch": overview[0] if overview else "", "steps": steps, "learn": "",
            "guide": {"mode": "readme", "readmeSha256": hashlib.sha256(markdown.strip().encode()).hexdigest(),
                      "features": features, "requirements": limits}}


def load_guides(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _captioned(items, titles):
    return [
        dict(item, title=titles[item["title"]], titleOriginal=item["title"])
        if item.get("title") in titles else item
        for item in items
    ]


def display_project(project, guides):
    """Only apply reviewed notes to the corresponding repository and README revision."""
    if project.get("origin") != "github-discovery":
        note = guides.get("seedOverviews", {}).get(project["id"])
        if note and note["repo"].casefold() == project.get("repo", "").casefold():
            result = dict(project, overview=note["overview"])
            titles = note.get("mediaTitles")
            if titles and project.get("media"):
                result["media"] = _captioned(project["media"], titles)
            if project.get("liveDemos"):
                result["liveDemos"] = _captioned(project["liveDemos"], guides.get("demoTitles", {}))
            return result
        return project
    p = dict(project)
    record = guides.get("projects", {}).get(p["id"])
    guide = p.get("guide", {})
    if (record and p.get("repo", "").casefold() == ("https://github.com/" + record["repository"]).casefold()
            and (guide.get("readmeSha256") == record["readmeSha256"]
                 or ("readmeSha256" not in guide and not record.get("reviewedAt")))):
        if p["subtitle"] != record["subtitle"]:
            p["subtitleOriginal"] = p.get("subtitleOriginal", p["subtitle"])
        p.update({key: record[key] for key in ("subtitle", "steps", "watch", "learn")})
        p["guide"] = {"mode": "edited", "reviewedAt": record.get("reviewedAt", guides["reviewedAt"])}
        for key in ("features", "requirements"):
            if record.get(key):
                p["guide"][key] = list(record[key])
        if record.get("reviewedAt"):
            # Preserve the upstream revision for the independently reviewed language editions.
            p["guide"]["readmeSha256"] = record["readmeSha256"]
            raw = {"watch": project.get("watch"), "steps": project.get("steps"),
                   "features": guide.get("features"), "requirements": guide.get("requirements")}
            if any(raw.values()):
                p["guide"]["originals"] = {key: value for key, value in raw.items() if value}
        # Old imports may reference the wrong path. Keep original rows, IDs and sources intact.
        fixes = record.get("imageCorrections", {})
        if fixes:
            p["media"] = [
                dict(item, **fixes[item["url"]])
                if item.get("kind") == "image" and item.get("url") in fixes else item
                for item in p.get("media", [])
            ]
        entry = record.get("entry")
        if entry and any(d.get("url") == entry["url"] for d in p.get("liveDemos", [])):
            p["guide"]["entry"] = entry
    elif not guide:
        # Legacy projects had generic instructions in these fields.
        p.update(steps=[], watch="", learn="", guide={"mode": "brief"})
    demos = []
    for demo in p.get("liveDemos", []):
        url = demo.get("url", "")
        try:
            parts = urlsplit(url)
            if parts.scheme != "https" or not parts.hostname or parts.hostname in {
                    "badgen.net", "img.shields.io", "shields.io", "discord.com", "discord.gg",
                    "raw.githubusercontent.com"}:
                continue
        except ValueError:
            continue
        if not any(d["url"] == url for d in demos):
            demos.append(demo)
    p["liveDemos"] = _captioned(demos, guides.get("demoTitles", {}))
    return p
