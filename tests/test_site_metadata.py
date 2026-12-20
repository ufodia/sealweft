"""Keep the published single-page guide and its sitemap on one URL."""
import unittest
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree


SITE = Path(__file__).resolve().parents[1] / "site"
HOME = "https://ufodia.github.io/sealweft/"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class CanonicalLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "link" and "canonical" in (values.get("rel") or "").lower().split():
            self.urls.append(values.get("href"))


class SiteMetadataTests(unittest.TestCase):
    def test_sitemap_matches_canonical_home(self):
        links = CanonicalLinks()
        links.feed((SITE / "index.html").read_text(encoding="utf-8"))
        links.close()
        self.assertEqual(links.urls, [HOME])

        sitemap = ElementTree.parse(SITE / "sitemap.xml").getroot()
        self.assertEqual(sitemap.tag, NS + "urlset")
        self.assertEqual([node.tag for node in sitemap], [NS + "url"])
        self.assertEqual([loc.text for loc in sitemap[0].findall(NS + "loc")], links.urls)
        lastmod = sitemap[0].findtext(NS + "lastmod", "")
        self.assertEqual(date.fromisoformat(lastmod).isoformat(), lastmod)

    def test_guide_matches_folder_and_plugin_invocations(self):
        html = (SITE / "index.html").read_text(encoding="utf-8")
        name = HOME.rstrip("/").split("/")[-1]
        for command in (f"${name}", f"/{name}", f"/{name}:{name}"):
            with self.subTest(command=command):
                self.assertIn(f'<option value="{command}"', html)
        self.assertIn(f"/plugin marketplace add ufodia/{name}\n/plugin install {name}@{name}</code>", html)


if __name__ == "__main__":
    unittest.main()
