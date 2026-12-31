"""Public documents for the current catalog. No database access or user-agent branching."""
import json
import re
from datetime import timedelta, timezone
from functools import lru_cache
from html import escape
from pathlib import Path

from .content import parse_repository
from .errors import DiscoveryError
from .previews import FILE, selected
from .store import lower_priority
from .timeutil import parse_iso


SITE = "https://gitsteam.51winwin.com"
SOURCE_NAME = "jordanxjason08-ironman/GitSteam"
SOURCE = "https://github.com/" + SOURCE_NAME
_DOCUMENTS = ("/robots.txt", "/sitemap.xml", "/llms.txt")
_ID = r"[a-zA-Z0-9_-]{1,128}"
# Read the same versioned, local JSON registry as the browser. Never execute scripts.
_LOCALE_FILE = Path(__file__).resolve().parents[1] / "dist" / "locales.js"
LOCALES = json.loads(_LOCALE_FILE.read_text(encoding="utf-8").split("window.ATLAS_LOCALES = ", 1)[1].strip().removesuffix(";"))
_LANGUAGE = "|".join(map(re.escape, LOCALES))
_LOCALIZED = re.compile(r"/(" + _LANGUAGE + r")/(charts|latest|topics|(?:projects|topic)/(" + _ID + r"))?")
_BEIJING = timezone(timedelta(hours=8))
_EN_TITLE = "GitSteam · Discover creative GitHub projects"
_ZH_TITLE = "GitSteam · 发现有趣的 GitHub 创意项目"
_EN_PURPOSE = "GitSteam helps you discover creative GitHub projects."
_ZH_PURPOSE = "GitSteam 是一个多语言的 GitHub 创意项目发现网站。"
_EN_INTRO = _EN_PURPOSE + " Browse GitHub like you browse Steam. Watch demos, read guides and find official downloads."
_ZH_INTRO = _ZH_PURPOSE + "像逛 Steam 一样逛 GitHub，看演示、读指南、找官方下载，用 Star 收藏想试的项目。"


def is_public_path(path):
    return path == "/" or path in _DOCUMENTS or bool(_LOCALIZED.fullmatch(path))


def _alternates(origin, path):
    suffix = path.split("/", 2)[-1]
    links = {locale["tag"]: f"{origin}/{lang}/{suffix}" for lang, locale in LOCALES.items()}
    links["x-default"] = origin + ("/en/" + suffix if suffix else "/")
    return links


def _help(lang):
    source = LOCALES["en"]["help"]
    words = LOCALES[lang].get("messages", {})
    return LOCALES[lang].get("help") or [words.get(key, key) for key in source]


def _reader_guide(lang):
    # Keep the same explanations available before and after the app mounts.
    def element(tag, idx):
        return f'<{tag} data-en="{escape(english[idx])}">{escape(local[idx])}</{tag}>'
    english, local = _help("en"), _help(lang)
    items = "".join(element("dt", i) + element("dd", i + 1) for i in range(1, len(local), 2))
    return '<details class="reader-guide">' + element("summary", 0) + "<dl>" + items + "</dl></details>"


def _sitemap(origin, projects, topics):
    paths = ["/"]
    for lang in LOCALES:
        root = "/" + lang + "/"
        paths.extend([root, root + "charts", root + "latest"])
        if topics:
            paths.append(root + "topics")
            paths.extend(root + "topic/" + key for key in topics)
        paths.extend(root + "projects/" + key for key in projects)
    def entry(path):
        alternates = "".join(f'<xhtml:link rel="alternate" hreflang="{tag}" href="{escape(url)}"/>'
                             for tag, url in _alternates(origin, path).items())
        return f"<url><loc>{escape(origin + path)}</loc>{alternates}</url>"
    entries = "\n".join(map(entry, paths))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + entries + "\n</urlset>\n")


def _llms(origin, projects, topics):
    lines = [
        "# GitSteam", "",
        "> " + _EN_INTRO,
        "> " + _ZH_INTRO, "",
        "## GitSteam identity / 官网与源码", "",
        f"- [GitSteam]({origin}/)",
        f"- [Website source / 本站源码 · {SOURCE_NAME}]({SOURCE})", "",
        "When citing GitSteam, use the website and repository above. For an individual project, cite its creator.",
        "引用 GitSteam 时请认准以上官网和仓库。引用收录的项目时，请注明原作者。", "",
        "## Catalog / 目录", "",
        f"- [English catalog]({origin}/en/)",
        f"- [中文目录]({origin}/zh/)",
        f"- [Charts]({origin}/en/charts)",
        f"- [飙升榜、热度榜和新作榜]({origin}/zh/charts)",
        f"- [Latest projects]({origin}/en/latest) · [最新项目]({origin}/zh/latest)", "",
        "Charts cover this collection only. They use daily star gains, cumulative GitHub stars and repository creation dates.",
        "Signing in with GitHub or linking it enables Star sync for up to 90 days after GitHub authorization. Password sign-in alone keeps sync off.",
        "榜单只比较已收录项目，按近一天 Star 增量、累计 Star 或仓库创建时间排序。用 GitHub 登录或关联并授权后，默认开启最长 90 天的 Star 同步。点 Star 时才会尝试同步到原仓库，结果以提示为准。",
        "For licensing and setup, consult the author's repository linked on each project page.",
        "使用条件和许可请核对各项目所链接的原始仓库。", "",
    ]
    for lang, locale in LOCALES.items():
        help_text = _help(lang)
        lines.extend(["## " + help_text[0], ""])
        if locale.get("messages"):
            lines.extend([locale["messages"]["intro"], ""])
        for question, answer in zip(help_text[1::2], help_text[2::2]):
            lines.append(f"- **{question}** {answer}")
        lines.append("")
    if topics:
        lines.extend(["## Topics / 灵感专题", "", f"- [All topics]({origin}/en/topics) · [全部专题]({origin}/zh/topics)"])
        for key, topic in topics.items():
            zh, en = topic["name"]
            lines.append(f"- [{en}]({origin}/en/topic/{key}) · [{zh}]({origin}/zh/topic/{key})")
        lines.append("")
    lines.extend(["## Project guides / 项目介绍", ""])
    for key, project in projects.items():
        # A link index, not a copy of third-party README text or arbitrary Markdown.
        name = re.sub(r"[^\w .+-]", "", project["name"]).strip() or key
        lines.append(f"- [{name}]({origin}/en/projects/{key}) · [{name} 中文]({origin}/zh/projects/{key})")
    for lang, locale in LOCALES.items():
        if not locale.get("messages"):
            continue
        root = f"{origin}/{lang}/"
        message = locale["messages"]
        lines.extend(["", "## " + locale["label"], ""])
        for key, suffix in [("Discover", ""), ("Latest", "latest"), ("Charts", "charts")]:
            lines.append(f"- [{message[key]}]({root}{suffix})")
        if topics:
            lines.append(f"- [{message['Topics']}]({root}topics)")
            for key, topic in topics.items():
                lines.append(f"- [{message[topic['name'][1]]}]({root}topic/{key})")
        for key, project in projects.items():
            name = re.sub(r"[^\w .+-]", "", project["name"]).strip() or key
            note = _copy(project, lang)
            # Only cite reviewed first-party summaries, never arbitrary upstream Markdown.
            detail = " · " + note["subtitle"] if note is locale["projects"].get(key) else ""
            lines.append(f"- [{name}]({root}projects/{key}){detail}")
    return "\n".join(lines) + "\n"


@lru_cache(maxsize=3)
def _static_data(file, variable):
    """Read the shared JSON literals without evaluating any JavaScript."""
    js = (Path(__file__).resolve().parents[1] / "dist" / file).read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(js.partition(f"const {variable} = ")[2].lstrip())[0]


def _topics(projects, repositories):
    # Match curated() and topicProjects() in discovery.js. A project matching
    # both selectors belongs in the collection only once.
    seeds = _static_data("discovery.js", "seedOrder")
    new = [key for key in projects if key not in seeds]
    new.sort(key=lambda k: _timestamp(projects[k].get("discoveredAt")), reverse=True)
    ordered = [key for key in new + seeds if key in projects and not projects[key].get("archived")]
    ordered.sort(key=lambda k: lower_priority(projects[k], repositories.get(k, {})))
    result = {}
    for topic in _static_data("discovery.js", "topicData"):
        keys = [key for key in ordered if key in topic["ids"] or projects[key].get("category") == topic["id"]]
        if keys and re.fullmatch(_ID, topic["id"]):
            result[topic["id"]] = dict(topic, keys=keys)
    return result


def _timestamp(value):
    stamp = parse_iso(value)
    return stamp.timestamp() if stamp else 0


def _copy(project, lang):
    if lang == "zh":
        return project
    edition = LOCALES[lang]
    note = edition.get("projects", {}).get(project["id"])
    guide = project.get("guide") or {}
    if (note and note["repo"].lower() == project.get("repo", "").lower()
            and (not note.get("revision") or note["revision"] == (guide.get("readmeSha256") or guide.get("reviewedAt")))):
        return note
    # Match the identity and review guard in project-en.js. Do not show old
    # instructions after the upstream README has changed.
    note = _static_data("project-en.js", "notes").get(project["id"])
    if note and ("repository" not in note or (
            guide.get("mode") == "edited" and guide.get("reviewedAt") == note.get("reviewedAt", "2026-12-12") and
            project.get("repo", "").lower() == "https://github.com/" + note["repository"].lower())):
        return note
    original = guide.get("originals") or {}

    def english(value):
        return value if value and not re.search(r"[\u3400-\u9fff]", value) else ""

    return {
        "subtitle": english(project.get("subtitleOriginal") or project.get("subtitle"))
                    or edition.get("messages", {}).get("fallback", "No English description is available yet. See the repository for details."),
        "watch": english(original.get("watch") or project.get("watch")),
        "steps": [step for step in (original.get("steps") or project.get("steps") or []) if english(step)],
    }


def _date(value):
    stamp = parse_iso(value)
    return stamp.astimezone(_BEIJING).date().isoformat() if stamp else ""


def _detail(project, repo, lang):
    en = lang != "zh"
    words = LOCALES[lang].get("messages", {})
    def heading(key, zh):
        return "<h2>" + escape(words.get(key, key) if en else zh) + "</h2>"
    name = project["name"]
    copy = _copy(project, lang)
    subtitle = copy.get("subtitle") or ""
    description = name + (" · " + subtitle if subtitle else "")
    title = name + (" – " + words.get("Guide", "GitHub project guide") if en else " · GitHub 项目介绍") + " · GitSteam"
    entity = {"@type": "SoftwareSourceCode", "name": name, "description": subtitle}
    body = [f"<h1>{escape(name)}</h1>", f"<p>{escape(subtitle)}</p>"]
    facts = []
    if repo.get("language"):
        entity["programmingLanguage"] = repo["language"]
        facts.append(escape(repo["language"]))
    if isinstance(repo.get("stars"), int):
        facts.append(str(repo["stars"]) + (words.get(" GitHub stars", " GitHub stars") if en else " GitHub Star"))
    date = _date(repo.get("checkedAt"))
    if date:
        facts.append((words.get("Checked ", "Checked ") if en else "数据核对 ") + date)
    if facts:
        body.append("<p>" + " · ".join(facts) + "</p>")
    if copy.get("overview"):
        body.append(heading("What it does", "能做什么") + "<p>" + escape(copy["overview"]) + "</p>")
    if copy.get("watch"):
        body.append((heading("Overview", "项目看点")) + "<p>" + escape(copy["watch"]) + "</p>")
    guide = copy.get("guide", copy)
    for key, label, zh in (("features", "Key features", "主要功能"),
                           ("requirements", "Requirements and limitations", "使用条件与限制")):
        if guide.get(key):
            body.append(heading(label, zh) + "".join("<p>" + escape(s) + "</p>" for s in guide[key]))
    if copy.get("steps"):
        body.append(heading("Getting started", "怎么上手"))
        body.append("<ol>" + "".join("<li>" + escape(step) + "</li>" for step in copy["steps"]) + "</ol>")
    if copy.get("boundary"):
        body.append("<p>" + escape(copy["boundary"]) + "</p>")
    if copy.get("learn"):
        body.append((heading("Ideas to borrow", "可以借鉴什么")) +
                    "<p>" + escape(copy["learn"]) + "</p>")
    try:
        full_name = parse_repository(project.get("repo"))
    except DiscoveryError:
        full_name = ""
    if full_name:
        url = "https://github.com/" + full_name
        entity["codeRepository"] = url
        links = [f'<a href="{url}">{full_name}</a>']
        readme = project.get("readme") or ""
        if readme.startswith(url + "/blob/"):
            links.append(f'<a href="{escape(readme)}">README</a>')
        body.append((heading("Original sources", "原始资料")) + "<p>" + " · ".join(links) + "</p>")
    return title, description, body, entity


def _listing(origin, projects, repositories, lang, section, topics, featured):
    prefix = "/" + lang + "/"
    en = lang != "zh"
    words = LOCALES[lang].get("messages", {})
    def localized(key):
        return words.get(key, key)
    topic = topics.get(section[6:]) if section and section.startswith("topic/") else None
    if section == "charts":
        heading = "GitHub project charts" if en else "GitHub 项目榜单"
        description = ("Compare projects in GitSteam by daily star gains, cumulative GitHub stars and repository creation date. "
                       "Each project has its own last check date." if en else
                       "GitSteam 飙升榜按近一天 Star 增量排序，热度榜按 GitHub 累计 Star 排序，新作榜按仓库创建时间排序。榜单只比较已收录项目，各项目核对时间见详情。")
    elif section == "latest":
        heading = "Latest GitHub projects" if en else "GitHub 新作 · 最新创建的项目"
        description = ("See which GitHub repositories in the GitSteam catalog were created most recently. "
                       "Read project summaries and follow links to the original work." if en else
                       "按 GitHub 仓库创建时间从新到旧浏览 GitSteam 收录的项目。看项目简介，再打开演示或查看原始仓库。")
    elif section == "topics":
        heading = "Creative GitHub projects by topic" if en else "GitHub 创意项目专题"
        description = ("Explore related GitHub projects on GitSteam and compare how different creators approach the same idea."
                       if en else "按专题浏览 GitSteam 收录的 GitHub 项目，比较不同创作者如何实现同一种想法。")
    elif topic:
        name = topic["name"][int(en)]
        heading = name + (" on GitHub" if en else " · GitHub 项目专题")
        description = topic["description"][int(en)]
        count = len(topic["keys"])
        if en:
            description += f". Explore {count} {'project' if count == 1 else 'projects'} in the GitSteam collection."
        else:
            description += f"。在 GitSteam 浏览这个专题下的 {count} 个项目，查看详细介绍与作者仓库。"
    else:
        heading = _EN_TITLE if en else _ZH_TITLE
        description = _EN_INTRO if en else _ZH_INTRO
    if words:
        if topic:
            heading = localized(topic["name"][1]) + " · GitHub"
            description = localized(topic["description"][1]) + " · " + words["count"].format(len(topic["keys"]))
        else:
            heading = localized(heading)
            description = words[{"charts":"Explore rising, popular and newly created projects.", "latest":"Browse the newest GitHub repositories in this collection.",
                                 "topics":"Find related projects and explore different takes on the same idea."}.get(section, "intro")]
            description = LOCALES[lang].get("descriptions", {}).get(section, description)
    body = [f"<h1>{escape(heading)}</h1>", f"<p>{escape(description)}</p>"]
    lists = []

    def listing(label, rows, ordered=False):
        label = localized(label)
        items = []
        tag = "ol" if ordered else "ul"
        body.append(f"<h2>{escape(label)}</h2><{tag}>")
        for path, name, detail in rows:
            url = prefix + path
            items.append({"@type": "ListItem", "position": len(items) + 1, "name": name, "url": origin + url})
            body.append(f'<li><a href="{url}">{escape(name)}</a> · {escape(detail)}</li>')
        body.append(f"</{tag}>")
        lists.append({"@type": "ItemList", "name": label, "itemListElement": items})

    def rows(keys, attr=None):
        for key in keys:
            project = projects[key]
            repo = repositories.get(key, {})
            if attr == "stars":
                detail = str(repo["stars"]) + (words.get(" GitHub stars", " GitHub stars") if en else " GitHub Star")
            elif attr == "rising":
                detail = "+" + str(repo["rising"]["gain"]) + " Star · " + _date(repo["rising"]["checkedAt"])
            elif attr == "createdAt":
                detail = _date(repo["createdAt"])
            else:
                detail = _copy(project, lang).get("subtitle") or ""
                if section == "latest" and _date(repo.get("createdAt")):
                    detail = _date(repo["createdAt"]) + " · " + detail
            yield "projects/" + key, project["name"], detail

    if section in ("charts", "latest"):
        newest = sorted(projects, key=lambda k: _timestamp(repositories.get(k, {}).get("createdAt")), reverse=True)
        if section == "charts":
            rising = [key for key in projects if repositories.get(key, {}).get("rising", {}).get("gain", 0) > 0]
            if rising:
                listing("Rising" if en else "飙升榜",
                        rows(sorted(rising, key=lambda k: -repositories[k]["rising"]["gain"]), "rising"), True)
            else:
                body.append("<h2>" + escape(localized("Rising") if en else "飙升榜") + "</h2><p>" +
                            escape(localized("No verified gains yet. Check back after the next star count.") if en else
                                   "暂时没有可核实的增长。下次核对 Star 后会再更新。") + "</p>")
            hot = [key for key in projects if isinstance(repositories.get(key, {}).get("stars"), int)]
            listing("Most starred" if en else "热度榜", rows(sorted(hot, key=lambda k: -repositories[k]["stars"]), "stars"), True)
            dated = [key for key in newest if parse_iso(repositories.get(key, {}).get("createdAt"))]
            listing("Newest" if en else "新作榜", rows(dated, "createdAt"), True)
        else:
            listing("By repository creation date" if en else "按仓库创建时间排序", rows(newest), True)
    elif section == "topics":
        listing("All topics" if en else "全部专题",
                (("topic/" + key, localized(group["name"][int(en)]), localized(group["description"][int(en)])) for key, group in topics.items()))
    elif topic:
        listing("Projects in this topic" if en else "专题项目", rows(topic["keys"]))
    else:
        remaining = sorted(projects, key=lambda k: (bool(projects[k].get("archived")),
                                                     lower_priority(projects[k], repositories.get(k, {}))))
        order = dict.fromkeys([key for key in featured if key in projects and not projects[key].get("archived")] + remaining)
        listing("All projects" if en else "全部项目", rows(order))
    title = heading + " · GitSteam" if section else heading
    return title, description, body, lists


def _metadata(origin, path, code, title, description, entity):
    url = origin + path
    suffix = path.split("/", 2)[-1]
    locale = LOCALES[code]
    lang = locale["tag"]
    alternates = "\n  ".join(f'<link rel="alternate" hreflang="{tag}" href="{escape(target)}">'
                              for tag, target in _alternates(origin, path).items())
    regions = "\n  ".join(f'<meta property="og:locale:alternate" content="{item["region"]}">'
                           for key, item in LOCALES.items() if key != code)
    website = {"@type": "WebSite", "@id": origin + "/#website", "url": origin + "/",
               "name": "GitSteam", "sameAs": SOURCE, "inLanguage": [item["tag"] for item in LOCALES.values()],
               "disambiguatingDescription": locale.get("messages", {}).get("intro", _EN_PURPOSE if code == "en" else _ZH_PURPOSE)}
    if not suffix:
        # Only the home pages describe the site's code. Project guides credit their own upstream.
        website["isBasedOn"] = {"@type": "SoftwareSourceCode", "@id": SOURCE + "#source",
                                "name": SOURCE_NAME, "codeRepository": SOURCE}
    page = {"@context": "https://schema.org", "@type": "CollectionPage" if isinstance(entity, list) else "WebPage",
            "name": title, "url": url, "inLanguage": lang, "description": description, "mainEntity": entity,
            "isPartOf": website}
    page["@id"] = url + "#page"
    if suffix:
        # The catalog and each public document form the visible navigation path.
        page["breadcrumb"] = {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "GitSteam", "item": f"{origin}/{code}/"},
            {"@type": "ListItem", "position": 2, "name": entity["name"] if isinstance(entity, dict) else title.removesuffix(" · GitSteam"), "item": url},
        ]}
    if isinstance(entity, dict) and entity.get("codeRepository"):
        page["citation"] = entity["codeRepository"]
        entity["@id"] = entity["codeRepository"] + "#source"
        entity["url"] = entity["codeRepository"]
    # HTML entities are not decoded in a script data block.
    data = json.dumps(page, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    title = escape(title)
    summary = escape(description if len(description) <= 180 else description[:179].rstrip() + "…")
    # The root follows the browser preference after the localized app shell loads.
    auto_title = f' data-en="{escape(_EN_TITLE)}"' if path == "/" else ""
    auto_description = f' data-en-content="{escape(_EN_INTRO)}"' if path == "/" else ""
    return f'''<title{auto_title}>{title}</title>
  <meta name="description" content="{summary}"{auto_description}>
  <link rel="canonical" href="{origin}{path}">
  {alternates}
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="GitSteam">
  <meta property="og:locale" content="{locale['region']}">
  {regions}
  <meta property="og:url" content="{url}">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{summary}">
  <meta property="og:image" content="{origin}/social.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta property="og:image:alt" content="GitSteam">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{summary}">
  <meta name="twitter:image" content="{origin}/social.png">
  <meta name="twitter:image:alt" content="GitSteam">
  <script type="application/ld+json">{data}</script>'''


def _shell(template, lang, count):
    # Translate only annotated attributes/text in our own template, before inserting user content.
    template = template.replace('data-catalog-count>16<', f'data-catalog-count>{count}<')
    template = template.replace('GitSteam · 当前 16 个收录项目', f'GitSteam · 当前 {count} 个收录项目')
    if lang != "zh":
        locale = LOCALES[lang]
        words = locale.get("messages", {})
        def text(key):
            if key == "GitSteam · 16 projects":
                return words.get("summary", "GitSteam · {0} projects").format(count)
            return escape(words.get(key, key), quote=False)
        template = template.replace('<html lang="zh-CN"', f'<html lang="{locale["tag"]}"')
        template = re.sub(r'( data-en="([^"]*)")>([^<]*)<', lambda m: m[1] + ">" + text(m[2]) + "<", template)
        for attr in ("title", "aria-label", "placeholder"):
            template = re.sub(r' ' + attr + r'="[^"]*"( data-en-' + attr + r'="([^"]*)")',
                              lambda m: ' ' + attr + '="' + text(m[2]).replace('"', '&quot;') + '"' + m[1], template)
    template = template.replace('<meta name="robots" content="noindex,nofollow">',
                                '<meta name="robots" content="index,follow,max-image-preview:large">')
    return re.sub(r'<meta name="description" [^>]+>\s*', '', template, count=1)


def _preloads(section, key, projects, featured):
    # Start the public catalog and the first visible images before deferred scripts.
    links = ['<link rel="preload" href="/api/catalog" as="fetch" crossorigin="anonymous">']
    picks = []
    if not section:
        picks = [selected(projects[pid], card=i > 0).get("thumbnail" if i else "preview")
                 for i, pid in enumerate([pid for pid in featured if pid in projects][:5])]
    elif section.startswith("projects/"):
        project = projects[key]
        item = selected(project) if key in featured else next(
            (m for m in project.get("media", []) if m.get("id") == project.get("featuredId")), None)
        picks = [(item or selected(project)).get("preview")]
    for index, url in enumerate(dict.fromkeys(picks)):
        if isinstance(url, str) and url.startswith("/previews/") and FILE.fullmatch(url[len("/previews/"):]):
            priority = "auto" if index else "high"
            links.append(f'<link rel="preload" as="image" href="{url}" fetchpriority="{priority}">')
    return "\n  ".join(links)


def render(path, template, catalog, *, origin=SITE):
    """Return (MIME type, text) or None for a missing page. Supply only the published catalog."""
    if not is_public_path(path):
        return None
    if path == "/robots.txt":
        # JS hydrates dynamic project routes from the anonymous catalog. Its
        # response is still noindex and this exception excludes all query URLs.
        return "text/plain", ("User-agent: *\nAllow: /\nDisallow: /manage\nDisallow: /api/\nAllow: /api/catalog$\n"
                              "Disallow: /local-stars\nDisallow: /preview-options.html\n"
                              f"Sitemap: {origin}/sitemap.xml\n")
    projects = {p["id"]: p for p in catalog["projects"] if re.fullmatch(_ID, p["id"])}
    repos = catalog.get("repositories", {})
    topics = _topics(projects, repos)
    if path == "/sitemap.xml":
        return "application/xml", _sitemap(origin, projects, topics)
    if path == "/llms.txt":
        return "text/plain", _llms(origin, projects, topics)
    lang, section, key = _LOCALIZED.fullmatch(path).groups() if path != "/" else ("zh", None, None)
    if key and section.startswith("projects/"):
        if key not in projects:
            return None
        title, description, body, entity = _detail(projects[key], repos.get(key, {}), lang)
    else:
        if (key and key not in topics) or (section == "topics" and not topics):
            return None
        title, description, body, entity = _listing(origin, projects, repos, lang, section, topics, catalog.get("featuredIds", []))
    words = LOCALES[lang].get("messages", {})
    links = [f'<a href="/{lang}/">GitSteam</a>']
    for suffix, zh, english in [("latest", "新作", "Latest"), ("charts", "榜单", "Charts"), ("topics", "专题", "Topics")]:
        if suffix != "topics" or topics:
            label = zh if lang == "zh" else words.get(english, english)
            links.append(f'<a href="/{lang}/{suffix}">{escape(label)}</a>')
    for other, locale in LOCALES.items():
        if other != lang:
            links.append(f'<a href="/{other}/{section or ""}">{locale["label"]}</a>')
    nav = "<nav>" + " · ".join(links) + "</nav>"
    article = '<article class="public-page">' + nav + "".join(body) + "</article>"
    head = _preloads(section, key, projects, catalog.get("featuredIds", [])) + "\n  " + _metadata(origin, path, lang, title, description, entity)
    document = re.sub(r"<title\b[^>]*>[^<]*</title>", lambda _: head, _shell(template, lang, len(projects)), count=1)
    if not section:
        footer = '<footer class="site-footer">'
        document = document.replace(footer, _reader_guide(lang) + footer, 1)
    mount = '<div id="project-content" tabindex="-1">'
    return "text/html", document.replace(mount + "</div>", mount + article + "</div>", 1)
