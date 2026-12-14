"""The TV status bar in the app (CO25): its states and that it only reads. Runs web/tv-status.js in
Chromium against a stand-in /tv; skipped where no browser runs (CI)."""
import functools
import http.server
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


def test_the_words_only_read():
    assert "fetch" not in BAR and "api(" not in BAR, "the bar's words come from a status row, nothing is asked"
    assert "from './tv-status.js'" in (ROOT / "web/displays.js").read_text()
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


def test_a_missing_time_is_left_out(page):
    assert describe(page, shown="unknown", last_answer=None)["line"] == "Since 06:01"
    assert describe(page, shown="unknown", last_answer=None, since=None)["line"] == ""
