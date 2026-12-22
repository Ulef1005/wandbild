"""A plug-in's designs in the admin app (#27 slice 7, frame 117): previews per size, the plain text, the four states, "Approve this
version" sending the previewed hash, the Family view. Structure checks run everywhere; browser checks run web/plugin-designs.js in
Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/plugin-designs.js").read_text()
JPEG = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A0s8g/9k="
HASH = "a" * 64


def test_the_page_keeps_nothing_and_never_puts_a_design_into_itself():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE and "innerHTML" not in PAGE and "dangerouslySetInnerHTML" not in PAGE
    assert set(re.findall(r"api\(token, `/plugins/\$\{[^}]+\}/designs(/\$\{[^}]+\}/(?:preview|approve))?", PAGE)) == {"", "/${encodeURIComponent(design.id)}/preview", "/${encodeURIComponent(design.id)}/approve"}


def test_the_plugins_page_shows_them_and_the_shell_caches_the_file():
    assert "from './plugin-designs.js'" in (ROOT / "web/plugins.js").read_text()
    assert "'/plugin-designs.js'" in (ROOT / "web/sw.js").read_text()


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    handler = functools.partial(Quiet, directory=str(ROOT / "web"))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture(scope="module")
def browser():
    if not chromium_runs():
        pytest.skip("needs Playwright and its Chromium (CI has no browser)")
    import os
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)
        yield browser
        browser.close()


class Api:
    def __init__(self):
        self.seen = []
        self.designs = [
            {"id": "card", "name": "Weather card", "needs": "wide", "approved": True, "changed": False, "used_in": [{"id": "my-1", "name": "Art and the day"}]},
            {"id": "strip", "name": "Hourly strip", "needs": "cell", "approved": False, "changed": False, "used_in": []},
            {"id": "week", "name": "Week ahead", "needs": "full", "approved": False, "changed": True, "used_in": [{"id": "my-2", "name": "Weekend"}]},
            {"id": "radar", "name": "Rain radar", "needs": "wide", "approved": False, "changed": False, "used_in": []}]
        self.previews = {
            "card": {"sha256": HASH, "refused": None, "plain": ["Temp: -2", "Snow: 14"], "previews": [{"size": "wide", "image": JPEG}, {"size": "full", "image": JPEG}]},
            "strip": {"sha256": "b" * 64, "refused": None, "plain": ["Temp: -2"], "previews": [{"size": s, "image": JPEG} for s in ("cell", "wide", "full")]},
            "week": {"sha256": "c" * 64, "refused": None, "plain": ["Temp: -2"], "previews": [{"size": "full", "image": JPEG}]},
            "radar": {"sha256": "d" * 64, "refused": "a style attribute is not allowed (line 4)", "plain": ["Temp: -2"], "previews": []}}
        self.fail = {}

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        if (request.method, tail) in self.fail:
            status, detail = self.fail[(request.method, tail)]
            return route.fulfill(status=status, content_type="application/json", body=json.dumps({"detail": detail}))
        parts = tail.split("/")
        if tail.endswith("/designs"):
            answer = {"designs": self.designs}
        elif tail.endswith("/preview"):
            answer = {"design": parts[4], **self.previews[parts[4]]}
        else:
            found = next(item for item in self.designs if item["id"] == parts[4])
            found.update(approved=True, changed=False)
            answer = found
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, setup=None):
        page = browser.new_page(viewport={"width": 1280, "height": 1600})
        pages.append(page)
        api = Api()
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/plugins/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root" class="wb"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Designs} = await import('/plugin-designs.js');
            render(html`<${Designs} token="tok" plugin=${{id: 'weather'}} canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h3")
        return page, api
    yield make
    for page in pages:
        page.close()


def article(page, name):
    return page.locator(f'article[aria-label="Design: {name}"]')


def test_each_design_shows_its_needs_use_previews_per_size_and_the_plain_text(show):
    page, api = show()
    page.wait_for_selector('[aria-label="Preview of Hourly strip, full area, with sample data"]')
    assert "Needs a wide area or the full area. Used in: Art and the day." in article(page, "Weather card").inner_text()
    assert "Fits any area. Not placed in a template yet." in article(page, "Hourly strip").inner_text()
    assert "Needs the full area." in article(page, "Week ahead").inner_text()
    assert [c.strip() for c in article(page, "Hourly strip").locator(".dpv-cap").all_inner_texts()] == ["Cell area", "Wide area", "Full area", "Plain text"]
    assert [c.strip() for c in article(page, "Weather card").locator(".dpv-cap").all_inner_texts()] == ["Wide area", "Full area", "Plain text"]
    assert article(page, "Weather card").locator(".dpv-plain").inner_text().split("\n") == ["Temp: -2", "Snow: 14"]
    assert article(page, "Weather card").locator('[role=img][aria-label="Preview of Weather card, wide area, with sample data"] img').count() == 1
    assert [m for m, t, b in api.seen if t.endswith("/preview")] == ["GET"] * 4


def test_the_four_states_say_what_the_tv_shows(show):
    page, api = show()
    page.wait_for_selector(".dsg.text .err")
    assert "Approved. The TV shows this version." in article(page, "Weather card").inner_text()
    assert article(page, "Weather card").get_by_role("button").count() == 0
    waiting = article(page, "Hourly strip").inner_text()
    assert "Waiting for your approval. Until then the TV shows the plain text." in waiting and "Approve this version" in waiting
    changed = article(page, "Week ahead").inner_text()
    assert ("Changed since approval. The plug-in changed this design. Until you approve the new version, the TV shows the plain text." in changed
            and "Approve this version" in changed)
    refused = article(page, "Rain radar").inner_text()
    assert "Refused: a style attribute is not allowed (line 4)." in refused and "draws no preview of it" in refused
    assert article(page, "Rain radar").get_by_role("button").count() == 0 and article(page, "Rain radar").locator(".dpv-cap").all_inner_texts() == ["Plain text"]


def test_approve_sends_the_hash_of_the_previewed_file_and_the_state_turns_approved(show):
    page, api = show()
    page.wait_for_selector('[aria-label="Preview of Hourly strip, full area, with sample data"]')
    article(page, "Hourly strip").get_by_role("button", name="Approve this version").click()
    page.wait_for_selector('article[aria-label="Design: Hourly strip"] .ok')
    assert ("POST", "/plugins/weather/designs/strip/approve", {"sha256": "b" * 64}) in api.seen
    assert "Approved. The TV shows this version." in article(page, "Hourly strip").inner_text()


def test_a_file_that_changed_since_the_preview_shows_the_servers_words_and_looks_again(show):
    page, api = show(setup=lambda a: a.fail.update({("POST", "/plugins/weather/designs/strip/approve"): (409, "strip: the design file changed since the preview; look at it again")}))
    page.wait_for_selector('[aria-label="Preview of Hourly strip, full area, with sample data"]')
    article(page, "Hourly strip").get_by_role("button", name="Approve this version").click()
    page.wait_for_selector("p.error")
    assert "changed since the preview" in page.locator("p.error").inner_text()
    assert [t for m, t, b in api.seen].count("/plugins/weather/designs/strip/preview") == 2


def test_family_sees_the_states_but_no_previews_and_no_button(show):
    page, api = show(can_edit=False)
    page.wait_for_selector("article")
    assert "Waiting for your approval." in article(page, "Hourly strip").inner_text()
    assert page.get_by_role("button").count() == 0 and page.locator(".dpv").count() == 0
    assert not [t for m, t, b in api.seen if t.endswith("/preview")]


def test_an_approved_design_whose_sample_cannot_fill_it_stays_approved_and_shows_the_servers_words(show):
    def setup(api):
        api.previews["card"] = {"sha256": HASH, "refused": "the sample data has no 'value'", "reason": "sample", "plain": [], "previews": []}
    page, api = show(setup=setup)
    page.wait_for_selector('article[aria-label="Design: Rain radar"] .err')
    text = article(page, "Weather card").inner_text()
    assert "Approved. The TV shows this version." in text and "the sample data has no 'value'." in text and "Refused" not in text
