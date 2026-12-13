"""The admin menu (#4 slice 1): web/menu.json and the approved design (CO28) cannot drift. No browser or Node runs
here: the design's markup is read with html.parser and its build script with a regular expression."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MENU = json.loads((ROOT / "web/menu.json").read_text())["groups"]
PREVIEW = ROOT / "design/components/CO28-Menu/preview.html"
BUILD = ROOT / "design/sources/admin/build.cjs"


class Navs(HTMLParser):
    """Each <nav>'s aria-label and the text of its buttons."""
    def __init__(self):
        super().__init__()
        self.navs, self._label, self._button, self._text = {}, None, False, ""

    def handle_starttag(self, tag, attrs):
        if tag == "nav":
            self._label = dict(attrs).get("aria-label")
            self.navs[self._label] = []
        elif tag == "button" and self._label:
            self._button, self._text = True, ""

    def handle_data(self, data):
        if self._button:
            self._text += data

    def handle_endtag(self, tag):
        if tag == "button" and self._button:
            self.navs[self._label].append(self._text)
            self._button = False
        elif tag == "nav":
            self._label = None


def design_navs():
    parser = Navs()
    parser.feed(PREVIEW.read_text())
    return parser.navs


def labels(group):
    return [page["label"] for page in group["pages"]]


def test_the_sections_are_the_designs_sections_in_order():
    assert [group["label"] for group in MENU] == design_navs()["Sections"]


def test_the_designs_open_section_lists_the_same_pages():
    navs = design_navs()
    assert set(navs) > {"Sections"}, "the preview shows an open section's pages"
    for label, buttons in navs.items():
        if label != "Sections":
            assert labels(next(group for group in MENU if group["label"] == label)) == buttons


def test_every_section_matches_the_design_build_script():
    source = re.search(r"const GROUPS = (\[\[.*\]\]);", BUILD.read_text())[1]
    designed = [(name, re.findall(r"'([^']+)'", pages))
                for name, pages in re.findall(r"\['([^']+)', \[([^\]]*)\]\]", source)]
    assert designed == [(group["label"], labels(group)) for group in MENU]


def test_ids_are_unique_and_safe_in_an_address():
    ids = [group["id"] for group in MENU]
    assert len(ids) == len(set(ids))
    for group in MENU:
        pages = [page["id"] for page in group["pages"]]
        assert len(pages) == len(set(pages))
        for found in [group["id"], *pages]:
            assert re.fullmatch(r"[a-z][a-z0-9-]*", found), found


def test_only_api_access_is_admin_only():
    hidden = [(group["id"], page["id"]) for group in MENU for page in group["pages"] if page.get("admin")]
    assert hidden == [("setup", "api-access")]


def test_every_route_has_a_screen_or_the_placeholder():
    shell = (ROOT / "web/app.js").read_text()
    assert re.search(r"return html`[^`]*Not built yet\.[^`]*`;\s*}", shell)  # the last return of Page: the fallback
    for named in re.findall(r"group\.id === '([a-z-]+)' && page\.id === '([a-z-]+)'", shell):
        assert any(group["id"] == named[0] and any(p["id"] == named[1] for p in group["pages"]) for group in MENU), named


def test_the_shell_precaches_the_menu_and_its_styles():
    worker = (ROOT / "web/sw.js").read_text()
    for path in ("/menu.js", "/menu.json", "/design/components/admin.css"):
        assert f"'{path}'" in worker


def test_the_menu_falls_back_to_the_preview_and_hides_empty_groups():
    menu = (ROOT / "web/menu.js").read_text()
    assert "'preview'" in menu and ".filter(group => group.pages.length)" in menu
    assert "Array.isArray(groups)" in menu


def test_the_shell_files_the_service_worker_installs_are_served():
    from fastapi.testclient import TestClient

    from wandbild.app import app
    with TestClient(app) as client:
        for path in ("/menu.js", "/menu.json", "/design/components/admin.css", "/design/logo/lockup.svg",
                     "/design/logo/lockup-on-dark.svg"):
            assert client.get(path).status_code == 200, path
