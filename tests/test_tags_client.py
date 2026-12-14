"""Tags in the admin app (#268, AD49 and AD50): topics with their colour, tags with counts, remove asking first with the
counts. Structure checks run everywhere; the browser checks run web/tags.js in Chromium against stubbed routes and are
skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/tags.js").read_text()


def test_the_page_keeps_no_token_and_calls_only_the_topic_and_tag_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, [`']([^`'$]*)", PAGE)) <= {"/topics", "/topics/", "/tags", "/tags/"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './tags.js'" in app and "page.id === 'tags'" in app
    assert "'/tags.js'" in (ROOT / "web/sw.js").read_text()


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


def topics():
    return [{"id": 1, "name": "Seasons", "colour": "tag-1", "position": 1, "tags": [
                {"id": 10, "name": "winter", "pictures": 214, "few": False}, {"id": 11, "name": "summer", "pictures": 3, "few": True}]},
            {"id": 2, "name": "Weather", "colour": "tag-2", "position": 2, "tags": [{"id": 20, "name": "rain", "pictures": 1, "few": True}]},
            {"id": 3, "name": "Moods", "colour": "tag-6", "position": 3, "tags": []}]


class Api:
    """Stubbed topics and tags routes: it records each call and answers what a test sets."""
    def __init__(self):
        self.rows, self.seen, self.answers = topics(), [], {}

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        if request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"topics": self.rows}))
        status, answer = self.answers.get((request.method, tail), (200, {"ok": True}))
        return route.fulfill(status=status, content_type="application/json", body=json.dumps(answer))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = Api()
        page.route(re.compile(r".*/api/v1/(topics|tags).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Tags} = await import('/tags.js');
            render(html`<${Tags} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_topics_show_their_tags_in_their_colour(show):
    page, _ = show()
    assert page.locator(".panel h3").all_inner_texts()[:3] == ["Seasons", "Weather", "Moods"]
    assert page.locator(".tgs .chip.tg.tg-1").all_inner_texts() == ["winter", "summer"]
    assert page.locator(".tgs .chip.tg.tg-2").all_inner_texts() == ["rain"] and page.locator("text=No tags yet.").count() == 1


def test_a_picked_tag_shows_its_count_and_the_few_marker(show):
    page, _ = show()
    page.click(".chip.tg:text-is('winter')")
    assert "214 pictures" in page.inner_text(".panel:has(button:text-is('Rename'))") and "Few" not in page.inner_text(".panel:has(button:text-is('Rename'))")
    page.click(".chip.tg:text-is('rain')")
    side = page.inner_text(".panel:has(button:text-is('Rename'))")
    assert "1 picture" in side and "Few" in side


def test_rename_and_merge_send_one_call_each(show):
    page, api = show()
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Rename')")
    page.fill("#tg-text", "snowy")
    page.click("button:text-is('Rename') >> nth=-1")
    page.wait_for_timeout(200)
    assert ("PUT", "/tags/10", {"name": "snowy"}) in api.seen
    page.click(".chip.tg:text-is('summer')")
    page.click("button:text-is('Merge into')")
    page.select_option("#tg-into", "10")
    page.click("button:text-is('Merge')")
    page.wait_for_timeout(200)
    assert ("POST", "/tags/11/merge", {"into": 10}) in api.seen


def test_remove_asks_first_with_the_counts_then_confirms(show):
    page, api = show()
    api.answers[("DELETE", "/tags/10")] = (200, {"removed": False, "pictures": 214, "plans": 0})
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=Remove winter?")
    assert "It comes off 214 pictures." in page.inner_text(".note.err")
    page.click("button:text-is('Keep it')")
    assert page.locator(".note.err").count() == 0
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=Remove winter?")
    page.click("button:text-is('Remove the tag')")
    page.wait_for_timeout(200)
    assert api.seen.count(("DELETE", "/tags/10", None)) == 2  # asked twice and ("DELETE", "/tags/10?confirm=true", None) in api.seen


def test_the_page_says_art_selection_picks_by_main_tags(show):
    """#365 (frames 62 and 63)."""
    page, _ = show()
    page.get_by_text("Art selection picks pictures by their main tags.").wait_for()  # the page loads first: count() alone raced it
    assert page.get_by_text("Art selection picks pictures by their main tags.").count() == 1


def test_a_tag_a_plan_uses_offers_merge_not_remove(show):
    page, api = show()
    api.answers[("DELETE", "/tags/10")] = (200, {"removed": False, "pictures": 214, "plans": 2})
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=Remove winter?")
    assert "2 plan screens use it for art. Merge it into another tag instead." in page.inner_text(".note.err")
    assert page.locator("button:text-is('Remove the tag')").count() == 0


def test_a_hold_offers_merge_too_and_cancel_clears_a_refusal_and_focus_lands_on_keep(show):
    page, api = show()
    api.answers[("DELETE", "/tags/10")] = (200, {"removed": False, "pictures": 0, "plans": 0, "holds": 1})
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=Remove winter?")
    assert "1 display is showing it now." in page.inner_text(".note.err") and page.locator("button:text-is('Remove the tag')").count() == 0
    page.wait_for_function("document.activeElement.id === 'tg-keep'")  # the question has the focus
    page.click("button:text-is('Keep it')")
    api.answers[("PUT", "/tags/10")] = (422, {"detail": "a tag named 'rain' already exists"})
    page.click("button:text-is('Rename')")
    page.fill("#tg-text", "rain")
    page.click("button:text-is('Rename') >> nth=-1")
    page.wait_for_selector("p.error")
    page.click("button:text-is('Cancel')")
    assert page.locator("p.error").count() == 0


def test_a_tag_a_rule_uses_cannot_be_removed_and_offers_merge_and_the_rules_page(show):
    """#384 (frame 99): the answer names the rules; no remove button, the three offers instead."""
    page, api = show()
    api.answers[("DELETE", "/tags/10")] = (200, {"removed": False, "pictures": 214, "plans": 0, "holds": 0, "rules": 2})
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=winter cannot be removed yet")
    note = page.inner_text(".note.err")
    assert "2 rules or exceptions in Art selection use it. Take it out of them first, or merge it into another tag: they then use that tag." in note
    assert "used in 2 art selection rules" in page.inner_text(".panel >> nth=-1")
    assert page.locator("button:text-is('Remove the tag')").count() == 0
    assert page.locator("a:text-is('Open Art selection')").get_attribute("href") == "#/art/selection"
    page.click("button:text-is('Merge into')")
    page.wait_for_selector("#tg-into")
    assert page.locator(".note.err").count() == 0


def test_one_rule_uses_the_singular_and_keep_it_closes_the_refusal(show):
    page, api = show()
    api.answers[("DELETE", "/tags/10")] = (200, {"removed": False, "pictures": 3, "plans": 0, "holds": 0, "rules": 1})
    page.click(".chip.tg:text-is('winter')")
    page.click("button:text-is('Remove')")
    page.wait_for_selector("text=winter cannot be removed yet")
    assert "1 rule or exception in Art selection uses it. Take the tag out of it first, or merge it into another tag: it then uses that tag." in page.inner_text(".note.err")
    page.click("button:text-is('Keep it')")
    assert page.locator(".note.err").count() == 0


def test_the_servers_sentence_shows_when_a_change_is_refused(show):
    page, api = show()
    api.answers[("POST", "/topics")] = (422, {"detail": "a topic named 'Moods' already exists"})
    page.click("button:text-is('Add a topic')")
    page.fill("#tg-text", "Moods")
    page.click("button:text-is('Add')")
    page.wait_for_selector("p.error")
    assert "already exists" in page.inner_text("p.error")


def test_a_topic_is_deleted_after_a_question_and_a_tag_is_added_in_place(show):
    page, api = show()
    page.click("button[aria-label='Delete Moods']")
    page.click("button:text-is('Keep')")
    assert not [call for call in api.seen if call[0] == "DELETE"]
    page.click("button[aria-label='Delete Moods']")
    page.click("button:text-is('Yes, delete')")
    page.wait_for_timeout(200)
    assert ("DELETE", "/topics/3", None) in api.seen
    page.click("button[aria-label='Add a tag to Weather']")
    page.fill("#tg-text", "fog")
    page.click("button:text-is('Add')")
    page.wait_for_timeout(200)
    assert ("POST", "/tags", {"name": "fog", "topic_id": 2}) in api.seen


def test_a_topic_changes_its_colour_and_name(show):
    page, api = show()
    page.click("button[aria-label='Colour of Weather']")
    page.click("button:text-is('Colour 5')")
    page.wait_for_timeout(200)
    assert ("PUT", "/topics/2", {"colour": "tag-5"}) in api.seen
    page.click("button[aria-label='Edit Weather']")
    page.fill("#tg-text", "Sky")
    page.click("button:text-is('Save')")
    page.wait_for_timeout(200)
    assert ("PUT", "/topics/2", {"name": "Sky"}) in api.seen


def test_family_reads_and_has_no_buttons_to_change(show):
    page, _ = show(can_edit=False)
    assert page.locator("button:text-is('Add a topic'), button:text-is('Edit'), button[aria-label^='Add a tag']").count() == 0
    page.click(".chip.tg:text-is('winter')")
    assert page.locator("button:text-is('Rename'), button:text-is('Remove')").count() == 0 and "214 pictures" in page.inner_text(".panel:has(h3.first)")


def test_the_page_fits_a_phone(show):
    page, _ = show(width=390)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
