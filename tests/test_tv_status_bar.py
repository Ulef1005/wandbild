"""The TV status bar in the app (CO25): its states and that it only reads. Runs web/tv-status.js in
Chromium against a stand-in /tv; skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
BAR = (ROOT / "web/tv-status.js").read_text()
BASE = {"id": 1, "name": "living room", "since": "2026-12-14T06:01:00+01:00", "checked_at": "2026-12-14T06:03:00+01:00",
        "last_answer": "2026-12-14T06:03:00+01:00", "stale": False, "mismatch": False,
        "screen_expected": "school-morning", "picture": None}
TITLES = {"school-morning": "School morning", "art-wave": "Art only: the wave"}


def test_the_bar_only_reads():
    assert not re.search(r"method\s*:", BAR), "the bar may only GET"
    assert "'/api/v1/displays'" in BAR and "Authorization" in BAR
    assert "trmnl" not in BAR.lower()
    assert "from './tv-status.js'" in (ROOT / "web/preview-pane.js").read_text()
    assert "'/tv-status.js'" in (ROOT / "web/sw.js").read_text()
    css = (ROOT / "design/components/components.css").read_text()
    assert ".status{" in css and ".status.err{" in css and ".tvstate{" in css, "the bar's look is CO25's"


def test_the_sync_line_does_not_take_the_bars_class():
    assert 'class="sync"' in (ROOT / "web/app.js").read_text()
    assert ".status" not in (ROOT / "web/app.css").read_text().replace(".status is CO25", "")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def server():
    handler = functools.partial(Quiet, directory=str(ROOT / "web"))  # the web shell only, nothing else of the repo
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


@pytest.fixture
def page(browser, server):
    """A fresh page per test: no earlier bar's timer, routes or pictures carry over."""
    page = browser.new_page()
    page.goto(f"{server}/vendor/README.md")
    yield page
    page.close()


def describe(page, preview_failed=False, **fields):
    return page.evaluate("async ([tv, titles, failed]) => { const m = await import('/tv-status.js');"
                         " const d = m.describe(tv, titles, failed);"
                         " return {...d, box: d.box || null, picture: d.picture || null}; }",
                         [{**BASE, **fields}, TITLES, preview_failed])


@pytest.mark.parametrize("fields, box, title, line, mismatch", [
    ({"shown": "school-morning", "picture": "/api/v1/displays/1/picture?content_id=X"}, None, "School morning",
     "Since 06:01 · TV answered 06:03", ""),
    ({"shown": "art"}, "art", "Art Mode", "Since 06:01 · TV answered 06:03", ""),
    ({"shown": "off", "screen_expected": "off"}, "off", "TV off", "Since 06:01 · TV answered 06:03", ""),
    ({"shown": "tv", "mismatch": False}, "tv", "Normal TV, Wandbild waits", "Since 06:01 · TV answered 06:03", None),
    ({"shown": "unknown"}, "unknown", "Something else", "Since 06:01 · TV answered 06:03", ""),
    ({"shown": "art", "mismatch": True}, "art", "Art Mode", "Since 06:01 · TV answered 06:03",
     "Not as planned: the playlist says School morning"),
    ({"shown": "art-wave", "mismatch": True, "screen_expected": "art", "picture": "/api/v1/displays/1/picture?content_id=Y"}, None,
     "Art only: the wave", "Since 06:01 · TV answered 06:03", "Not as planned: the playlist says Art Mode"),
])
def test_the_seven_states_of_co25(page, fields, box, title, line, mismatch):
    bar = describe(page, **fields)
    assert (bar["box"], bar["title"], bar["line"]) == (box, title, line)
    assert bar.get("mismatch") == mismatch
    assert not bar.get("error")


@pytest.mark.parametrize("fields", [{"shown": "no-answer"}, {"shown": "school-morning", "stale": True,
                                                              "picture": "/api/v1/displays/1/picture?content_id=X"}])
def test_no_answer_is_red_and_shows_no_picture(page, fields):
    bar = describe(page, **fields)
    assert bar["error"] and bar["box"] == "none" and bar["picture"] is None
    assert bar["title"] == "The TV does not answer"
    assert bar["line"] == "Last answer 06:03. The preview still works."


@pytest.mark.parametrize("stale", [False, True])
def test_a_tv_never_checked(page, stale):
    bar = describe(page, shown="never", since=None, last_answer=None, stale=stale)
    assert bar["loading"] and not bar.get("title") and not bar.get("error")  # the loading box, no lines


def test_no_answer_says_the_preview_works_only_when_it_does(page):
    assert describe(page, preview_failed=True, shown="no-answer")["line"] == "Last answer 06:03."
    assert describe(page, preview_failed=True, shown="no-answer", last_answer=None)["line"] == ""


def render(page, body, picture=b"\xff\xd8jpeg", status=200, picture_status=200):
    seen = []

    def tv(route):
        seen.append((route.request.method, route.request.headers.get("authorization")))
        assert "?" not in route.request.url  # always the TV now: no ?at= is passed on
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def pic(route):
        seen.append((route.request.method, route.request.headers.get("authorization")))
        route.fulfill(status=picture_status, content_type="image/jpeg", body=picture)

    def elsewhere(route):
        seen.append((route.request.method, route.request.headers.get("authorization")))
        route.abort()

    page.route(re.compile(r"^https?://(?!127\.0\.0\.1).*"), elsewhere)  # any other origin
    page.route(re.compile(r".*/api/v1/displays$"), tv)
    page.route(re.compile(r".*/displays/1/picture.*"), pic)
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="bar"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {TvStatus} = await import('/tv-status.js');
        render(html`<${TvStatus} token="t" titles=${{'school-morning': 'School morning'}} />`,
               document.getElementById('bar'));
    }""")
    return seen


def test_our_screen_shows_our_picture_read_with_the_token(page):
    seen = render(page, {"displays": [{**BASE, "shown": "school-morning", "picture": "/api/v1/displays/1/picture?content_id=X"}]})
    page.wait_for_selector(".status .tvstate img")
    assert page.inner_text(".tvstate b") == "School morning"
    assert page.get_attribute(".tvstate img", "src").startswith("blob:")
    assert seen and all(method == "GET" and auth == "Bearer t" for method, auth in seen)


def test_a_failed_status_shows_the_loading_box(page):
    render(page, {"detail": "down"}, status=500)
    page.wait_for_timeout(300)
    assert page.inner_text(".status .tvstate .ph") == "Loading"
    assert page.query_selector(".status small") is None and page.query_selector(".status b") is None


def test_a_tv_without_answer_renders_red(page):
    render(page, {"displays": [{**BASE, "shown": "no-answer"}]})
    page.wait_for_selector(".status.err[role=alert]")
    assert page.inner_text(".tvstate b") == "The TV does not answer"


def test_a_picture_that_cannot_be_read_shows_no_loading(page):
    render(page, {"displays": [{**BASE, "shown": "school-morning", "picture": "/api/v1/displays/1/picture?content_id=X"}]},
           picture_status=404)
    page.wait_for_function("document.querySelector('.tvstate .ph')?.textContent === 'Not known'")
    assert page.query_selector(".tvstate img") is None


def test_a_missing_time_is_left_out(page):
    assert describe(page, shown="unknown", last_answer=None)["line"] == "Since 06:01"
    assert describe(page, shown="unknown", last_answer=None, since=None)["line"] == ""


def test_the_token_never_goes_to_another_origin(page):
    seen = render(page, {"displays": [{**BASE, "shown": "school-morning", "picture": "//elsewhere.invalid/x"}]})
    page.wait_for_function("document.querySelector('.tvstate .ph')?.textContent === 'Not known'")
    page.wait_for_timeout(200)
    assert len(seen) == 1  # /tv only: no request, with or without the token, went to the other origin


def test_two_bars_in_the_same_state_both_render(page):
    render(page, {"displays": [{**BASE, "shown": "art"}, {**BASE, "id": 2, "name": "kitchen", "shown": "art"}]})
    page.wait_for_function("document.querySelectorAll('.tvstate .art-mode').length === 2")
