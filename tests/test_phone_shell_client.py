"""The admin app at 390 px (#323, frames 13, 78, 79): one header row with the mark, the sections and the account box;
no second title, no "synced" line; the week strip in equal boxes; the Display label away from its select. The browser
checks load the design's own CSS, so they check the real layout; they are skipped where no browser runs (CI)."""
import functools
import http.server
import re
import threading
from pathlib import Path

import pytest

from test_plan_editor_client import browser, server, show  # noqa: F401  (fixtures)
from test_signin_client import TOKEN, Api

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "web/app.js").read_text()


def test_the_shell_has_no_second_title_and_no_synced_line():
    assert "<h1>Wandbild</h1>" not in APP and 'class="sync"' not in APP and "'synced'" not in APP
    assert 'class="ad-top slim"' in APP and 'class="ad-me"' in APP


class WithDesign(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def translate_path(self, path):
        path = path.split("?")[0]
        base = ROOT if path.startswith("/design/") else ROOT / "web"
        found = (base / path.lstrip("/")).resolve()
        return str(found) if found.is_relative_to(ROOT.resolve()) else str(ROOT / "web" / "missing")


@pytest.fixture(scope="module")
def design_server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), WithDesign)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.fixture
def phone(browser, design_server):  # noqa: F811
    contexts = []

    def make(scheme="light", width=390, wait=True, **api_args):
        context = browser.new_context(service_workers="block", viewport={"width": width, "height": 844}, color_scheme=scheme)
        contexts.append(context)
        context.add_init_script(f"localStorage.setItem('wandbild-token', '{TOKEN}')")
        page = context.new_page()
        api = Api(page, **api_args)
        page.goto(design_server + "/")
        if wait:
            page.wait_for_selector(".ad-top")
        return page, api
    yield make
    for context in contexts:
        context.close()


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_phone_header_is_one_row_of_mark_sections_and_account_box(phone, scheme):
    page, _ = phone(scheme)
    import os
    if os.environ.get("APP_SHOTS"):
        page.screenshot(path=f"{os.environ['APP_SHOTS']}/header-{scheme}.png")
    assert page.locator("main > h1").count() == 0 and page.locator(".sync").count() == 0
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    mark, groups, me = (page.locator(f".ad-top {sel}").first.bounding_box() for sel in (".ad-mark img:visible", ".ad-groups", ".ad-me"))
    assert mark and groups and me, "mark, sections and account box are all shown"
    assert abs(mark["y"] + mark["height"] / 2 - (me["y"] + me["height"] / 2)) < 12 and mark["x"] < groups["x"] < me["x"]
    assert not page.locator(".ad-acct").is_visible() and not page.locator(".ad-top .ad-logo").is_visible()
    assert page.locator(".ad-top").bounding_box()["height"] + page.locator(".ad-sub").bounding_box()["height"] <= 100
    assert page.locator(".ad-sub").evaluate("el => el.scrollWidth <= el.clientWidth + 1 || getComputedStyle(el).overflowX === 'auto'")


def test_the_account_box_opens_name_role_and_sign_out(phone):
    page, _ = phone()
    assert page.locator(".ad-mepanel").count() == 0
    assert page.inner_text(".ad-me") == "A" and page.get_attribute(".ad-me", "aria-label") == "Account: admin"
    page.click(".ad-me")
    assert page.get_attribute(".ad-me", "aria-expanded") == "true"
    assert page.inner_text(".ad-mepanel b") == "admin" and "Admin" in page.inner_text(".ad-mepanel")
    page.wait_for_timeout(100)  # the key listener is set after the panel shows
    page.keyboard.press("Escape")
    page.wait_for_selector(".ad-mepanel", state="detached")
    page.click(".ad-me")
    page.click(".ad-mepanel button")
    page.wait_for_selector("#tk")
    assert page.evaluate("localStorage.getItem('wandbild-token')") is None


def test_the_desktop_header_keeps_the_lockup_and_the_account_text(phone):
    page, _ = phone(width=1280)
    assert page.locator(".ad-top .ad-logo").is_visible() and page.locator(".ad-acct").is_visible()
    assert not page.locator(".ad-me").is_visible() and not page.locator(".ad-mark").is_visible()


def test_a_server_error_shows_the_notice_and_try_again_clears_it(phone):
    page, api = phone(health=500)
    page.wait_for_selector(".note.err")
    assert "Wandbild answers with an error." in page.inner_text(".note.err") and "may be old" in page.inner_text(".note.err")
    api.health = 200
    page.click(".note.err button")
    page.wait_for_selector(".note.err", state="detached")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_week_strip_has_equal_boxes_and_the_display_label_has_a_gap(show, design_server, scheme):  # noqa: F811
    page, _ = show()
    page.emulate_media(color_scheme=scheme)
    page.set_viewport_size({"width": 390, "height": 844})
    page.route(re.compile(r".*/design/.*"), lambda route: route.fulfill(path=str(ROOT / "design" / route.request.url.split("/design/")[1])))
    for sheet in ("tokens/tokens.css", "tokens/wandbild-tokens.css", "components/components.css", "components/admin.css"):
        page.add_style_tag(url=f"{design_server}/design/{sheet}")
    page.evaluate("document.body.classList.add('wb')")
    page.wait_for_selector(".week div")
    boxes = page.locator(".week div").evaluate_all("els => els.map(e => e.getBoundingClientRect().height)")
    assert len(boxes) >= 5 and max(boxes) - min(boxes) < 1, boxes
    assert not page.locator(".week span").first.is_visible(), "day names only at 390 px (frame 13)"
    names = page.locator(".week b").evaluate_all("els => els.map(e => e.getBoundingClientRect().height)")
    assert max(names) < 40, f"a day name stays on one line: {names}"
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    import os
    if os.environ.get("APP_SHOTS"):
        page.screenshot(path=f"{os.environ['APP_SHOTS']}/plan-{scheme}.png")
    label, select = page.locator("label[for=disp]").bounding_box(), page.locator("#disp").bounding_box()
    assert select["x"] - (label["x"] + label["width"]) >= 4


def test_a_server_error_after_an_outage_shows_the_notice_not_the_offline_page(phone):
    page, api = phone(health="down", wait=False)
    page.wait_for_selector("text=Wandbild can't be reached")
    api.health = 500
    page.click("button:text-is(\"Try again\")")
    page.wait_for_selector(".note.err")
    assert "Wandbild answers with an error." in page.inner_text(".note.err") and page.locator(".ad-top").count() == 1


def test_the_marks_are_in_the_shell_cache():
    sw = (ROOT / "web/sw.js").read_text()
    assert "'/design/logo/mark.svg'" in sw and "'/design/logo/mark-on-dark.svg'" in sw
