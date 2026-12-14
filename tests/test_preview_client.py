"""Preview in the admin app (#202, WF09, frames 45 to 48): display and date choice, each slot with its why, the quiet-hours
and hold notes, the loading and error states. Structure checks run everywhere; the browser checks run web/preview-pane.js
in Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/preview-pane.js").read_text()
TODAY = datetime.now(ZoneInfo("Europe/Vienna")).date()
JPEG = b"\xff\xd8\xff fake"


def test_the_pane_only_reads_and_sends_the_token_to_its_own_origin():
    assert not re.search(r"method\s*:", PAGE), "the pane may only GET"
    assert set(re.findall(r"api\(token, [`']([^`'$?]*)", PAGE)) == {"/displays", "/preview", "/displays/"}
    assert "ours(src)" in PAGE and "Authorization" in PAGE
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE


def slot(name, start, end, **extra):
    day = TODAY.isoformat()
    base = {"slot": name, "date": day, "start": f"{day}T{start}:00+01:00", "end": f"{day}T{end}:00+01:00", "screen": "s", "kind": "screen",
            "title": f"{name} screen", "sources": [], "picture": f"/api/v1/preview/picture?display=1&date={day}&slot={name}",
            "day_type": "School day", "why": f"Plan: School day, {name} uses it.", "gate": None, "now": False}
    return {**base, **extra}


def plan():
    return [slot("Early", "06:00", "08:00"), slot("Day", "08:00", "13:00", kind="art-mode", picture=None, title="Art Mode"),
            slot("Night", "22:00", "23:59", kind="off", picture=None, title="TV off")]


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
    def __init__(self, timeline=None, hold=None, fail=False):
        self.timeline = timeline if timeline is not None else plan()
        self.hold, self.fail, self.seen, self.pictures = hold, fail, [], []
        self.displays = [{"id": 1, "name": "Hallway"}, {"id": 2, "name": "Kitchen"}]

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        self.seen.append((request.method, tail, request.headers.get("authorization")))
        reply = lambda body, status=200: route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        if tail == "/displays":
            return reply({"displays": self.displays})
        if tail.startswith("/displays/") and tail.endswith("/now"):
            return reply({"hold": self.hold})
        if tail.startswith("/preview/picture"):
            self.pictures.append(tail)
            return route.fulfill(status=200, content_type="image/jpeg", body=JPEG)
        if tail.startswith("/preview?"):
            if self.fail:
                return reply({"detail": "down"}, 503)
            return reply({"at": f"{TODAY.isoformat()}T07:00:00+01:00", "hours": None, "sample": False, "timeline": self.timeline})
        route.abort()


@pytest.fixture
def show(browser, server):
    pages = []

    def make(api=None, hash=''):
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        pages.append(page)
        api = api or Api()
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (hash) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {PreviewPane} = await import('/preview-pane.js');
            render(html`<${PreviewPane} token="tok" hash=${hash} />`, document.getElementById('root'));
        }""", hash)
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_day_and_each_slot_with_its_why(show):
    page, api = show()
    page.wait_for_selector(".pv img", state="attached")
    assert page.inner_text("h1") == "Preview"
    assert "School day" in page.inner_text(".ad-main > p:nth-of-type(2)")
    titles = page.locator(".pv h3").all_inner_texts()
    assert [t.replace("\n", " ") for t in titles] == ["06:00 Early · Early screen", "08:00 Day · Art Mode", "22:00 Night · TV off"]
    assert "Why: Plan: School day, Early uses it." in page.inner_text(".pv")
    assert page.inner_text(".pv.off .tv-off") == "Off"
    assert page.inner_text(".art-mode") == "The TV shows its own art"
    assert page.get_attribute(".pv img", "src").startswith("blob:")
    assert api.pictures and all(m == "GET" and a == "Bearer tok" for m, _, a in api.seen)
    assert page.input_value("#pd") == "1" and page.get_attribute("#pdate", "min") == (TODAY - timedelta(days=1)).isoformat()
    assert page.get_attribute("#pdate", "max") == (TODAY + timedelta(days=62)).isoformat()


def test_a_date_and_a_display_are_asked_for(show):
    page, api = show()
    page.wait_for_selector(".pv img", state="attached")
    page.click("text=Tomorrow")
    page.wait_for_timeout(300)
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    assert any(t.startswith(f"/preview?date={tomorrow}&display=1") for _, t, _ in api.seen)
    assert page.get_attribute("text=Tomorrow", "aria-pressed") == "true" and page.get_attribute("text=Today", "aria-pressed") == "false"
    page.select_option("#pd", "2")
    page.wait_for_timeout(300)
    assert any(f"display=2" in t and t.startswith("/preview?") for _, t, _ in api.seen)
    page.fill("#pdate", (TODAY + timedelta(days=5)).isoformat())
    page.wait_for_timeout(300)
    assert any(t.startswith(f"/preview?date={(TODAY + timedelta(days=5)).isoformat()}") for _, t, _ in api.seen)


def test_the_pictures_load_one_after_the_other(show):
    two = [slot("Early", "06:00", "08:00"), slot("Day", "08:00", "13:00")]
    page, api = show(Api(two))
    page.wait_for_function("document.querySelectorAll('.pv img').length === 2")
    assert [t.split("slot=")[1] for t in api.pictures] == ["Early", "Day"]


def test_a_quiet_hours_slot_says_so(show):
    gated = [slot("Early", "06:00", "08:00", gate={"reason": "quiet hours until 07:00", "until": f"{TODAY.isoformat()}T07:00:00+01:00"})]
    page, _ = show(Api(gated))
    page.wait_for_selector(".pv .note")
    assert page.inner_text(".pv .note") == "Quiet hours. Hallway stays off until 07:00. This screen shows from then on."


@pytest.mark.parametrize("card, sentence", [
    ({"title": "Evening Snow at Kambara"}, "Hold. The display shows the picture Evening Snow at Kambara until 23:30. This screen follows after it."),
    ({"title": None}, "Hold. The display shows a picture from the vault until 23:30. This screen follows after it.")])
def test_a_held_vault_picture_is_named_in_the_preview(show, card, sentence):
    """#361, frame 84."""
    day = TODAY.isoformat()
    hold = {"until": f"{day}T23:30:00+01:00", "kind": "picture", "card": card}
    page, _ = show(Api([slot("Early", "00:00", "23:59")], hold=hold))
    page.wait_for_selector(".pv .note")
    assert page.locator(".pv").nth(0).locator(".note").inner_text() == sentence


def test_a_hold_replaces_the_quiet_note_on_the_slots_it_covers(show):
    day = TODAY.isoformat()
    gated = {"reason": "quiet hours until 07:00", "until": f"{day}T07:00:00+01:00"}
    slots = [slot("Early", "00:00", "23:59", gate=gated), slot("Late", "23:59", "23:59")]
    slots[1]["start"] = f"{(TODAY + timedelta(days=1)).isoformat()}T00:00:00+01:00"
    slots[1]["end"] = f"{(TODAY + timedelta(days=1)).isoformat()}T06:00:00+01:00"
    hold = {"until": f"{day}T23:30:00+01:00", "kind": "picture"}
    page, _ = show(Api(slots, hold=hold))
    page.wait_for_selector(".pv .note")
    assert page.locator(".pv").nth(0).locator(".note").inner_text() == "Hold. The display shows the picture you sent until 23:30. This screen follows after it."
    assert page.locator(".pv").nth(1).locator(".note").count() == 0


def test_a_held_plan_screen_has_its_own_sentence(show):
    day = TODAY.isoformat()
    page, _ = show(Api([slot("Early", "00:00", "23:59")], hold={"until": f"{day}T23:30:00+01:00", "kind": "screen"}))
    page.wait_for_selector(".pv .note")
    assert page.inner_text(".pv .note") == "Hold. The display shows the screen you chose until 23:30. This screen follows after it."


def test_loading_then_an_error_with_try_again(show):
    page, api = show(Api(fail=True))
    page.wait_for_selector(".note.err[role=alert]")
    assert "The preview cannot be loaded." in page.inner_text(".note.err")
    assert page.query_selector(".pv") is None
    api.fail = False
    page.click("text=Try again")
    page.wait_for_selector(".pv img", state="attached")


def test_a_picture_that_cannot_be_read_says_no_picture(browser, server):
    page = browser.new_page()
    api = Api(plan()[:1])

    def handle(route):
        if "/preview/picture" in route.request.url:
            return route.fulfill(status=503, content_type="application/json", body='{"detail":"x"}')
        api.handle(route)
    page.route(re.compile(r".*/api/v1/.*"), handle)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {PreviewPane} = await import('/preview-pane.js');
        render(html`<${PreviewPane} token="tok" />`, document.getElementById('root'));
    }""")
    page.wait_for_function("document.querySelector('.pv .tv-off')?.textContent === 'No picture'")
    page.close()


def test_the_token_never_goes_to_another_origin_and_a_missing_picture_asks_for_nothing(browser, server):
    page = browser.new_page()
    seen = []
    other = [slot("Early", "06:00", "08:00", picture="//elsewhere.invalid/x"), slot("Day", "08:00", "13:00", picture=None)]
    api = Api(other)
    page.route(re.compile(r".*/api/v1/.*"), api.handle)

    def elsewhere(route):
        seen.append((route.request.url, route.request.headers.get("authorization")))
        route.abort()
    page.route(re.compile(r"^https?://(?!127\.0\.0\.1).*"), elsewhere)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {PreviewPane} = await import('/preview-pane.js');
        render(html`<${PreviewPane} token="tok" />`, document.getElementById('root'));
    }""")
    page.wait_for_function("document.querySelectorAll('.pv .tv-off').length === 2 && [...document.querySelectorAll('.pv .tv-off')].every(e => e.textContent === 'No picture')")
    page.wait_for_timeout(200)
    assert seen == [], "no request, with or without the token, went to another origin"
    assert not any(t.startswith("/null") for _, t, _ in api.seen) and api.pictures == []
    page.close()


def test_a_slot_with_no_picture_names_the_rule_and_asks_for_no_picture(show):
    empty = {"rule": "Winter", "reason": "tagged with that word"}
    page, api = show(Api([slot("Early", "06:00", "08:00", empty=empty)]))
    page.wait_for_selector(".pv .errt")
    assert page.inner_text(".pv .errt") == "No picture: the rule Winter finds none tagged with that word."
    assert page.inner_text(".pv .tv-off") == "No picture" and api.pictures == []


def test_the_slot_plans_link_opens_the_preview_of_that_display_and_day(show):
    page, api = show(hash="#/plan/preview/2/2026-12-18")
    page.wait_for_selector(".pv img", state="attached")
    assert any(t.startswith("/preview?date=2026-12-18&display=2") for _, t, _ in api.seen)
    page2, api2 = show(hash="#/plan/preview/x/not-a-day")  # a damaged address falls back to the first display and today
    page2.wait_for_selector(".pv img", state="attached")
    assert any("display=1" in t for _, t, _ in api2.seen if t.startswith("/preview?"))
