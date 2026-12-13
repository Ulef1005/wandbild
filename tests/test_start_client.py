"""Getting started (#10 slice 2, AD10 and AD19): the seven steps from GET /api/v1/setup with Done or Start, "n of 7 done",
the Admin's links and the family's read-only view. Structure checks run everywhere; the browser checks run web/start.js
in Chromium against a stubbed route and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/start.js").read_text()
IDS = ["plugins", "home-assistant", "ai", "display", "people", "pictures", "day-types"]


def overview(done_ids, detail=None):
    steps = [{"id": id, "title": id, "done": id in done_ids, "detail": (detail or {}).get(id)} for id in IDS]
    return {"steps": steps, "done": len(done_ids), "total": 7}


def test_the_page_keeps_no_token_and_reads_only_the_setup_route():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, '([^']*)'", PAGE)) == {"/setup"}


def test_every_step_the_server_names_has_a_title_and_a_link_that_the_menu_knows():
    menu = json.loads((ROOT / "web/menu.json").read_text())
    pages = {f"#/{group['id']}/{page['id']}" for group in menu["groups"] for page in group["pages"]}
    links = re.findall(r"\['[^']+', '[^']+', '(#/[^']+)'\]", PAGE) + ["#/art/import"]
    assert "ART + 'imports'.slice(0, 6)" in PAGE and len(links) == 7 and set(links) <= pages
    assert set(re.findall(r"^\s+'?([a-z-]+)'?: \[", PAGE, re.M)) == set(IDS)


def test_the_menu_opens_it_and_the_shell_caches_it():
    assert "from './start.js'" in (ROOT / "web/app.js").read_text() and "page.id === 'start'" in (ROOT / "web/app.js").read_text()
    assert "'/start.js'" in (ROOT / "web/sw.js").read_text()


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


@pytest.fixture
def show(browser, server):
    pages = []

    def make(body, can_edit=True, status=200):
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        pages.append(page)
        page.route(re.compile(r".*/api/v1/setup$"), lambda route: route.fulfill(status=status, content_type="application/json", body=json.dumps(body)))
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Start} = await import('/start.js');
            render(html`<${Start} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page
    yield make
    for page in pages:
        page.close()


def test_an_admin_sees_the_count_done_steps_with_change_and_the_next_step_first(show):
    page = show(overview(["plugins", "home-assistant", "ai"]))
    page.wait_for_selector(".steps li")
    assert page.inner_text("small") == "3 of 7 done" and page.locator(".steps li").count() == 7
    assert page.locator(".steps .done").count() == 3 and page.locator(".steps a", has_text="Change").count() == 3
    first = page.locator(".steps a.pri")
    assert first.count() == 1 and first.get_attribute("href") == "#/setup/displays"
    assert page.locator(".steps a", has_text="Start").count() == 4
    links = page.eval_on_selector_all(".steps li", "items => items.map(li => [li.querySelector('b').textContent, (li.querySelector('a') || {}).getAttribute && li.querySelector('a').getAttribute('href')])")
    assert dict(links) == {"Secrets": "#/setup/settings", "Home Assistant": "#/setup/settings", "AI for tagging": "#/setup/settings",
                           "A display": "#/setup/displays", "People": "#/setup/people", "Pictures": "#/art/import", "Day types and slot plan": "#/plan/day-types"}


def test_a_step_that_waits_says_why(show):
    page = show(overview([], {"plugins": "waiting for settings: calendar"}))
    page.wait_for_selector(".steps li")
    assert "waiting for settings: calendar" in page.inner_text(".steps li")


def test_the_family_follows_along_with_no_buttons(show):
    page = show(overview(["plugins"]), can_edit=False)
    page.wait_for_selector(".steps li")
    assert page.locator(".steps a").count() == 0 and page.locator(".steps li > span.muted").count() == 6
    assert "An Admin does these steps" in page.inner_text(".two")


def test_an_unreadable_answer_shows_a_sentence_and_try_again(show):
    page = show({"detail": "The store could not be read"}, status=503)
    page.wait_for_selector(".error")
    assert "could not be read" in page.inner_text(".error") and page.locator("text=Try again").count() == 1


def test_a_step_the_page_does_not_know_is_shown_with_the_servers_title(show):
    body = overview(["plugins"])
    body["steps"].append({"id": "extra", "title": "Something new", "done": False, "detail": None})
    body["total"] = 8
    page = show(body)
    page.wait_for_selector(".steps li")
    assert page.locator(".steps li").count() == 8 and "Something new" in page.inner_text(".steps")


def test_an_answer_with_no_steps_is_an_error_not_a_blank_page(show):
    page = show({"steps": None})
    page.wait_for_selector(".error")
    assert "unexpected" in page.inner_text(".error")
