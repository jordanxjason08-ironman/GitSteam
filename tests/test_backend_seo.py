import json
import re
import unittest
from html import escape
from pathlib import Path
from xml.etree import ElementTree

from backend import seo
from backend.store import read_js_json


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = (ROOT / "dist/index.html").read_text(encoding="utf-8")
ORIGIN = "https://catalog.example.org"


def html(path, catalog):
    content_type, document = seo.render(path, TEMPLATE, catalog, origin=ORIGIN)
    assert content_type == "text/html"
    return document


def schema(document):
    return json.loads(document.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0])


def catalog_fixture():
    projects = read_js_json((ROOT / "dist/projects.js").read_text(encoding="utf-8"), "ATLAS_PROJECTS")
    guides = json.loads((ROOT / "src/project-guides.json").read_text(encoding="utf-8"))
    for key, note in guides["projects"].items():
        projects.append(dict(note, id=key, name=note["repository"].split("/")[1],
                             repo="https://github.com/" + note["repository"],
                             guide={"mode": "edited", "reviewedAt": note.get("reviewedAt", guides["reviewedAt"]),
                                    "readmeSha256": note["readmeSha256"] if note.get("reviewedAt") else None}))
    return {"projects": projects, "repositories": {}, "candidates": [{"id": "unpublished"}]}


class PublicDocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = catalog_fixture()

    def test_homepage_lists_published_features_first_in_both_languages(self):
        keys = [project["id"] for project in self.catalog["projects"][-5:]]
        data = dict(self.catalog, featuredIds=["unpublished", *keys, keys[0]])
        for lang in ("zh", "en"):
            page = html("/" + lang + "/", data)
            links = re.findall(r'<li><a href="/' + lang + '/projects/([^"]+)"', page)
            self.assertEqual(links[:5], keys)
            self.assertEqual(len(links), len(self.catalog["projects"]))
            self.assertNotIn("unpublished", links)

    def test_sitemap_round_trip_current_templates_and_public_links(self):
        mime, xml = seo.render("/sitemap.xml", TEMPLATE, self.catalog, origin=ORIGIN)
        self.assertEqual(mime, "application/xml")
        entries = ElementTree.fromstring(xml).findall("{*}url")
        by_url = {entry.findtext("{*}loc"): entry for entry in entries}
        urls = [entry.findtext("{*}loc") for entry in entries]
        self.assertEqual(len(urls), 1 + len(seo.LOCALES) * (4 + 4 + len(self.catalog["projects"])))
        self.assertEqual(len(urls), len(set(urls)))
        self.assertNotIn("unpublished", xml)
        self.assertNotIn("#", xml)
        llms = seo.render("/llms.txt", TEMPLATE, self.catalog, origin=ORIGIN)[1]
        for url in urls:
            with self.subTest(url=url):
                self.assertTrue(url.startswith(ORIGIN + "/"))
                path = url[len(ORIGIN):]
                self.assertIn("(" + url + ")", llms)
                self.assertTrue(seo.is_public_path(path))
                document = html(path, self.catalog)
                language = seo.LOCALES[path.split("/")[1] or "zh"]["tag"]
                self.assertIn(f'<html lang="{language}" data-region="auto"', document)
                self.assertEqual(document.count("<title"), 1)
                self.assertEqual(document.count('<meta name="description"'), 1)
                self.assertEqual(document.count('<link rel="canonical"'), 1)
                self.assertIn(f'<link rel="canonical" href="{url}">', document)
                self.assertIn(f'<meta property="og:url" content="{url}">', document)
                self.assertIn(f'<meta name="twitter:image" content="{ORIGIN}/social.png">', document)
                links = dict(re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', document))
                self.assertEqual(set(links), {"zh-CN", "en", "ja", "ko", "es", "x-default"})
                self.assertTrue(set(links.values()).issubset(urls))
                self.assertIn(url, links.values())
                sitemap_links = by_url[url].findall("{http://www.w3.org/1999/xhtml}link")
                self.assertEqual(len(sitemap_links), len(links))
                self.assertEqual({node.get("hreflang"): node.get("href") for node in sitemap_links}, links)
                self.assertEqual(links["x-default"], ORIGIN + ("/en/" + path.split("/", 2)[-1] if path.count("/") > 1 and not path.endswith("/") else "/"))
                self.assertNotIn("noindex", document)
                self.assertNotIn("unpublished", document)
                self.assertIn('<article class="public-page">', document)
                self.assertEqual(document.count("<h1>"), 1)
                metadata = schema(document)
                self.assertEqual(metadata["url"], url)
                self.assertEqual(metadata["@id"], url + "#page")
                if path.endswith("/"):
                    self.assertNotIn("breadcrumb", metadata)
                    self.assertIn('<details class="reader-guide">', document)
                    self.assertEqual(document.count("<dt "), 3)
                    for phrase in seo._help(path.split("/")[1] or "zh"):
                        self.assertIn(">" + escape(phrase) + "<", document)
                        self.assertIn(phrase, llms)
                else:
                    self.assertNotIn('class="reader-guide"', document)
                    crumbs = metadata["breadcrumb"]["itemListElement"]
                    self.assertEqual([c["position"] for c in crumbs], [1, 2])
                    self.assertEqual(crumbs[0]["item"], ORIGIN + "/" + path.split("/")[1] + "/")
                    self.assertEqual(crumbs[1]["item"], url)
                self.assertEqual(metadata["inLanguage"], language)
                self.assertIn(">" + escape(metadata["name"]) + "</title>", document)
                website = metadata["isPartOf"]
                self.assertEqual(website["@id"], ORIGIN + "/#website")
                self.assertEqual(website["name"], "GitSteam")
                self.assertEqual(website["url"], ORIGIN + "/")
                self.assertEqual(website["sameAs"], seo.SOURCE)
                if "/projects/" in path:
                    project = metadata["mainEntity"]
                    self.assertEqual(project["@type"], "SoftwareSourceCode")
                    self.assertEqual(metadata["citation"], project["codeRepository"])
                    self.assertEqual(project["@id"], metadata["citation"] + "#source")
                    self.assertIn(f'href="{project["codeRepository"]}"', document)
                    self.assertIn(f'href="{seo.SOURCE}"', document)
                    self.assertIn(escape(project["description"]), document)
                    if language in ("ja", "ko", "es"):
                        words = seo.LOCALES[language]["messages"]
                        self.assertIn("<h2>" + words["Overview"] + "</h2>", document)
                        if seo.LOCALES[language]["projects"][path.split("/")[-1]]["steps"]:
                            self.assertIn("<h2>" + words["Getting started"] + "</h2>", document)
                    else:
                        self.assertIn("<h2>Getting started</h2>" if language == "en" else "<h2>怎么上手</h2>", document)

    def test_spanish_guide_and_charts_match_citable_copy(self):
        data = dict(self.catalog, repositories={"kurocat": {"stars": 812}})
        detail = html("/es/projects/kurocat", data)
        summary = seo.LOCALES["es"]["projects"]["kurocat"]["subtitle"]
        self.assertIn(summary, detail)
        self.assertIn("812 estrellas en GitHub", detail)
        self.assertIn("812 estrellas en GitHub", html("/es/charts", data))
        self.assertIn("Compara los proyectos", schema(html("/es/charts", data))["description"])
        self.assertIn("Primeros pasos", detail)
        self.assertIn('property="og:locale" content="es_ES"', detail)
        self.assertIn("(/es/projects/kurocat) · " + summary,
                      seo.render("/llms.txt", TEMPLATE, data, origin="")[1])
        self.assertFalse(seo.is_public_path("/es/manage"))

    def test_home_identity_matches_visible_copy_share_cards_and_machine_index(self):
        source = "https://github.com/jordanxjason08-ironman/GitSteam"
        llms = seo.render("/llms.txt", TEMPLATE, self.catalog, origin=ORIGIN)[1]
        self.assertIn(f"jordanxjason08-ironman/GitSteam]({source})", llms)
        for path in ("/", "/zh/", "/en/"):
            with self.subTest(path=path):
                page = html(path, self.catalog)
                metadata = schema(page)
                title, summary = metadata["name"], metadata["description"]
                self.assertTrue(title.startswith("GitSteam · "))
                self.assertEqual(title.count("GitSteam"), 1)
                self.assertIn(f"<h1>{escape(title)}</h1>", page)
                self.assertIn(f"<p>{escape(summary)}</p>", page)
                self.assertIn(f'<meta property="og:title" content="{escape(title)}">', page)
                self.assertIn(f'<meta name="twitter:description" content="{escape(summary)}">', page)
                self.assertIn(summary, llms)
                purpose = metadata["isPartOf"]["disambiguatingDescription"]
                self.assertTrue(summary.startswith(purpose))
                self.assertIn("creative GitHub projects" if path == "/en/" else "GitHub 创意项目发现网站", purpose)
                self.assertIn("Browse GitHub like you browse Steam" if path == "/en/" else "像逛 Steam 一样逛 GitHub", summary)
                code = metadata["isPartOf"]["isBasedOn"]
                self.assertEqual(code["@type"], "SoftwareSourceCode")
                self.assertEqual(code["codeRepository"], source)
                self.assertEqual(code["name"], "jordanxjason08-ironman/GitSteam")

    def test_same_name_project_keeps_its_own_repository(self):
        project = {"id": "other", "name": "GitSteam", "repo": "https://github.com/other/GitSteam"}
        metadata = schema(html("/en/projects/other", {"projects": [project]}))
        self.assertEqual(metadata["mainEntity"]["codeRepository"], project["repo"])
        self.assertNotIn("isBasedOn", metadata["isPartOf"])
        self.assertEqual(metadata["isPartOf"]["sameAs"], seo.SOURCE)

    def test_language_preferences_on_root_only(self):
        root = html("/", self.catalog)
        english = schema(html("/en/", self.catalog))
        self.assertIn(f'<title data-en="{escape(english["name"])}">', root)
        self.assertIn(f'data-en-content="{escape(english["description"])}"', root)
        self.assertIn('data-en="Sign in">登录</span>', root)
        for lang, title in (("en", "Sign in"), ("zh", "登录")):
            page = html(f"/{lang}/", self.catalog)
            self.assertNotIn('<title data-en=', page)
            self.assertIn(f'data-en="Sign in">{title}</span>', page)
            self.assertEqual(page.count(f'href="{seo.SOURCE}"'), 1)

    def test_published_only_and_explicit_resource_boundaries(self):
        for path in ("/manage", "/api/catalog", "/api/discovery/management", "/index.html", "/zh/projects/",
                     "/en/projects/foo/", "/zh/projects/../config", "/zh/projects/%2E", "/en/charts/new",
                     "/en/projects/a\n", "/en/projects/2?foo=bar", "/preview-options.html", "/local-stars"):
            self.assertFalse(seo.is_public_path(path), path)
            self.assertIsNone(seo.render(path, TEMPLATE, self.catalog))
        self.assertIsNone(seo.render("/en/projects/unpublished", TEMPLATE, self.catalog))
        self.assertIsNone(seo.render("/zh/projects/gone", TEMPLATE, self.catalog))
        mime, robots = seo.render("/robots.txt", "", {}, origin=ORIGIN)
        self.assertEqual(mime, "text/plain")
        self.assertIn("User-agent: *\nAllow: /", robots)
        self.assertIn("Disallow: /api/", robots)
        self.assertIn("Allow: /api/catalog$\n", robots)
        self.assertIn("Disallow: /manage", robots)
        self.assertIn("Sitemap: " + ORIGIN + "/sitemap.xml", robots)
        mime, links = seo.render("/llms.txt", TEMPLATE, self.catalog, origin=ORIGIN)
        self.assertEqual(mime, "text/plain")
        for path in ("/api/", "/manage", "unpublished", "preview-options", "local-stars"):
            self.assertNotIn(path, links)
        for lang in ("zh", "en"):
            index = html("/" + lang + "/", self.catalog)
            self.assertIn(f'href="/{lang}/charts"', index)
            for item in self.catalog["projects"]:
                path = f'/{lang}/projects/{item["id"]}'
                self.assertIn(f'href="{path}"', index)
                self.assertIn(ORIGIN + path + ")", links)

    def test_charts_keep_cumulative_and_creation_sorts_distinct(self):
        catalog = {"projects": self.catalog["projects"][:2], "repositories": {
            "g1-racer": {"stars": 0, "createdAt": "2026-11-30T20:00:00Z"},
            "kurocat": {"stars": 340, "createdAt": "2026-10-11T13:15:00Z"}}}
        document = html("/en/charts", catalog)
        hot, new = schema(document)["mainEntity"]
        self.assertEqual(hot["itemListElement"][0]["name"], "KuroCat")
        self.assertEqual(new["itemListElement"][0]["name"], "G1 Racer")
        self.assertIn("0 GitHub stars", document)
        self.assertIn("2026-12-01", document)
        self.assertIn("cumulative", document)

    def test_daily_gains_are_in_the_public_chart_only_for_published_projects(self):
        sample = {"checkedAt":"2026-12-30T12:00:00Z", "source":"trending", "gain":70}
        catalog = {"projects": self.catalog["projects"][:2], "repositories": {
            "g1-racer":{"stars":100, "rising":sample}, "kurocat":{"stars":120, "rising":dict(sample,gain=50)},
            "pending":{"rising":dict(sample,gain=900)}}}
        for lang, title in [("zh","飙升榜"),("en","Rising"),("ja","急上昇"),("ko","급상승"),("es","En alza")]:
            document = html("/"+lang+"/charts",catalog)
            chart = schema(document)["mainEntity"][0]
            self.assertEqual(chart["name"], title)
            self.assertEqual([item["name"] for item in chart["itemListElement"]], ["G1 Racer","KuroCat"])
            self.assertIn("+70 Star", document)
            self.assertNotIn("+900 Star", document)

    def test_latest_uses_creation_date_then_missing_values(self):
        catalog = {"projects": self.catalog["projects"][:3], "repositories": {
            "g1-racer": {"stars": 1, "createdAt": "2026-11-30T20:00:00Z"},
            "kurocat": {"stars": 340, "createdAt": "2026-10-11T13:15:00Z"}}}
        for lang in ("zh", "en"):
            latest = html(f"/{lang}/latest", catalog)
            order = schema(latest)["mainEntity"][0]["itemListElement"]
            self.assertEqual([item["name"] for item in order], ["G1 Racer", "KuroCat", "Aora Bot"])
            self.assertIn("2026-12-01", latest)
            self.assertIn(f'href="/{lang}/projects/g1-racer"', latest)
            self.assertIn(f'href="/{lang}/latest"', html(f"/{lang}/", catalog))
            self.assertNotEqual(schema(latest)["description"], schema(html(f"/{lang}/charts", catalog))["description"])

    def test_archived_stays_addressable_and_unillustrated_low_star_projects_follow_others(self):
        catalog = {"projects": [
            {"id": "old", "name": "Older", "category": "creation", "archived": True},
            {"id": "low", "name": "Low", "category": "creation"},
            {"id": "high", "name": "High", "category": "creation"}],
            "repositories": {"low": {"stars": 200}, "high": {"stars": 201}}}
        items = schema(html("/zh/topic/creation", catalog))["mainEntity"][0]["itemListElement"]
        self.assertEqual([entry["name"] for entry in items], ["High", "Low"])
        self.assertIn("/zh/projects/old", seo.render("/sitemap.xml", TEMPLATE, catalog)[1])

    def test_topic_links_match_curated_order_and_current_categories(self):
        catalog = {"projects": [
            dict(self.catalog["projects"][0], category="companions"),
            {"id": "first", "name": "First", "category": "companions", "discoveredAt": "2026-08-01T00:00:00Z"},
            {"id": "second", "name": "Second", "category": "companions", "discoveredAt": "2026-08-02T00:00:00Z"},
            {"id": "third", "name": "Third", "category": "other"},
        ]}
        # Keep the two image-less fixtures in the regular tier for this ordering check.
        catalog["repositories"] = {"first": {"stars": 221}, "second": {"stars": 201}}
        for lang, name in (("zh", "AI 陪伴"), ("en", "AI companions")):
            root = "/" + lang + "/"
            index = html(root + "topics", catalog)
            self.assertIn(f'href="{root}topics"', html(root, catalog))
            self.assertIn(f'href="{root}topic/companions">{name}</a>', index)
            topic = html(root + "topic/companions", catalog)
            self.assertIn(name, schema(topic)["name"])
            items = schema(topic)["mainEntity"][0]["itemListElement"]
            self.assertEqual([entry["name"] for entry in items], ["Second", "First", "KuroCat"])
            self.assertIn(f'href="{root}projects/second"', topic)
            self.assertNotIn(f'href="{root}projects/third"', topic)
            self.assertIsNone(seo.render(root + "topic/creation", TEMPLATE, catalog))
            self.assertIsNone(seo.render(root + "topic/missing", TEMPLATE, catalog))
        for path in ("/sitemap.xml", "/llms.txt"):
            content = seo.render(path, TEMPLATE, catalog)[1]
            self.assertIn("/topic/companions", content)
            self.assertNotIn("/topic/creation", content)
            self.assertNotIn("/topic", seo.render(path, TEMPLATE, {"projects": []})[1])

    def test_changed_source_cannot_reuse_old_guide_or_replace_the_original_data(self):
        note = next(p for p in self.catalog["projects"] if p["id"] == "gh-repo-1422602820")
        path = "/en/projects/" + note["id"]
        self.assertIn("Strudel", html(path, self.catalog))
        for guide, repo in (({"mode": "readme"}, note["repo"]), (note["guide"], "https://github.com/other/new")):
            changed = dict(note, subtitleOriginal="A newly published project", repo=repo,
                           guide=dict(guide, originals={"steps": ["Start with a new track"]}))
            doc = html(path, {"projects": [changed]})
            self.assertIn("A newly published project", doc)
            self.assertIn("Start with a new track", doc)
            self.assertNotIn("Strudel", doc)
            self.assertEqual(changed["steps"], note["steps"])
        doc = html("/en/projects/new", {"projects": [{"id": "new", "name": "Tool", "subtitle": "中文说明"}]})
        self.assertIn("No English description", doc)
        self.assertNotIn("<h2>Getting started", doc)

    def test_catalog_text_cannot_add_markup_links_or_script_terminators(self):
        text = 'A "</script><img onerror="bad"> & <b>hello</b>'
        project = {"id": "unsafe", "name": text, "subtitle": text, "steps": [text],
                   "repo": "javascript:alert(1)", "readme": "https://example.org/external"}
        catalog = {"projects": [project, dict(project, id="../not-public")]}
        for path in ("/zh/", "/en/projects/unsafe"):
            document = html(path, catalog)
            self.assertIn(escape(text), document)
            self.assertNotIn("<img onerror=", document)
            self.assertNotIn('href="javascript:', document)
            self.assertNotIn("https://example.org/external", document)
            self.assertNotIn("not-public", document)
        self.assertEqual(schema(document)["mainEntity"]["name"], text)
        self.assertNotIn("codeRepository", schema(document)["mainEntity"])
