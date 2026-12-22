"""The Art review in the admin app (#273, AD45 and AD46): tabs with counts, Keep, Refuse, Bring back, who drew it, the
empty state. Structure checks run everywhere; the browser checks run web/review.js in Chromium against stubbed routes
and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs
from test_vault_client import PNG, topics

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/review.js").read_text()


def test_the_page_keeps_no_token_and_calls_only_the_review_people_and_topic_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert {re.sub(r"\?.*", "", route) for route in re.findall(r"api\(token, [`']([^`'$]*)", PAGE)} == {"/review", "/review/decisions", "/people", "/topics"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './review.js'" in app and "page.id === 'review'" in app
    assert "'/review.js'" in (ROOT / "web/sw.js").read_text()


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


def row(card_id, title, kind, family="ok", review="needs", drawn_by=None, words=("winter",)):
    return {"card_id": card_id, "title": title, "words": list(words), "also": [], "kind": kind, "family": family, "places": "w",
            "private": False, "origin": "folder", "review": review, "drawn_by": drawn_by}


class Api:
    def __init__(self):
        self.cards = [row("a", "Evening Snow", "poster", "ask"), row("b", "Boulevard", "artwork"), row("c", "Flowers", "drawing"),
                      row("d", "Old Pond", "photo", review="done", family="ok"), row("e", "Sketch", "drawing", "no", "refused", drawn_by=99)]
        self.seen, self.refuse = [], None

    def counts(self):
        return {tab: sum(card["review"] == tab for card in self.cards) for tab in ("needs", "done", "refused")}

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        reply = lambda status, data: route.fulfill(status=status, content_type="application/json", body=json.dumps(data))
        if tail.endswith("/thumb"):
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if tail == "/topics":
            return reply(200, {"topics": topics()})
        if tail == "/people":
            return reply(200, {"people": [{"id": 1, "name": "Mia", "kind": "child"}, {"id": 2, "name": "Jonas", "kind": "child"}]})
        if tail.startswith("/review?"):
            tab = tail.split("tab=")[1]
            return reply(200, {"tab": tab, "tabs": self.counts(), "pictures": [card for card in self.cards if card["review"] == tab]})
        if self.refuse:
            return reply(422, {"detail": self.refuse})
        new = {"keep": "done", "refuse": "refused", "bring_back": "needs"}[body["decision"]]
        for card in self.cards:
            if card["card_id"] in body["ids"]:
                card["review"] = new
                card["family"] = body.get("family") or ("ok" if new == "done" else "no" if new == "refused" else card["family"])
                if "drawn_by" in body:
                    card["drawn_by"] = body["drawn_by"]
        return reply(200, {"changed": body["ids"]})


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, width=1280, api=None):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = api or Api()
        page.route(re.compile(r".*/api/v1/(review|people|topics|pictures).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Review} = await import('/review.js');
            render(html`<${Review} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


def posts(api):
    return [call for call in api.seen if call[0] == "POST"]


def test_tabs_with_counts_and_the_three_questions(show):
    page, _ = show()
    page.wait_for_selector("article")
    assert [t.inner_text() for t in page.locator("[role=tab]").all()] == ["Needs you · 3", "Done · 1", "Refused · 1"]
    assert page.locator("[role=tab][aria-selected=true]").inner_text() == "Needs you · 3"
    assert page.locator("article").count() == 3
    assert page.get_by_text("Family friendly: Check first").count() == 1 and page.get_by_text("Which person drew it?").count() == 1
    assert page.locator("article[aria-label^=Poster] [aria-label='Family friendly'] [aria-pressed=true]").inner_text() == "Check first"
    assert page.locator("img").first.get_attribute("src").startswith("blob:")


def test_other_tags_are_outlined_with_the_words_other_tag(show):
    """#365 (frame 58): the card shows both kinds."""
    api = Api()
    api.cards[0]["also"] = ["sea", "winter"]
    page, _ = show(api=api)
    page.wait_for_selector("article")
    card = page.locator("article[aria-label^=Poster]")
    assert card.locator(".tg:not(.oth)").all_inner_texts() == ["winter"]
    assert card.locator(".tg.oth").text_content() == "sea, other tag"


def test_keep_sends_one_decision_and_the_picture_leaves_the_tab(show):
    page, api = show()
    page.wait_for_selector("article")
    page.locator("article[aria-label^=Artwork] button:text-is('Keep')").click()
    page.wait_for_function("() => document.querySelectorAll('article').length === 2")
    assert posts(api) == [("POST", "/review/decisions", {"ids": ["b"], "decision": "keep"})]
    assert page.locator("[role=tab]").nth(1).inner_text() == "Done · 2"


def test_a_family_choice_and_who_drew_it_go_with_keep(show):
    page, api = show()
    page.wait_for_selector("article")
    page.locator("article[aria-label^=Poster] [aria-label='Family friendly'] button:text-is('No')").click()
    page.locator("article[aria-label^=Poster] button:text-is('Keep')").click()
    page.wait_for_function("() => document.querySelectorAll('article').length === 2")
    page.select_option("article[aria-label^=Drawing] select", "2")
    page.locator("article[aria-label^=Drawing] button:text-is('Keep')").click()
    page.wait_for_function("() => document.querySelectorAll('article').length === 1")
    assert [p[2] for p in posts(api)] == [{"ids": ["a"], "decision": "keep", "family": "no"}, {"ids": ["c"], "decision": "keep", "drawn_by": 2}]


def test_bulk_keep_and_refuse_use_the_selection(show):
    page, api = show()
    page.wait_for_selector("article")
    page.check("text=Select all · 3")
    assert page.get_by_text("3 selected").count() == 1
    page.click("button:text-is('Refuse selected')")
    page.wait_for_selector("text=Nothing needs you")
    assert posts(api)[0][2] == {"ids": ["a", "b", "c"], "decision": "refuse"}
    assert page.locator("[role=tab]").nth(2).inner_text() == "Refused · 4"


def test_bulk_keep_sends_chosen_pictures_with_their_own_choices_one_by_one(show):
    page, api = show()
    page.wait_for_selector("article")
    page.select_option("article[aria-label^=Drawing] select", "1")
    page.check("text=Select all · 3")
    page.click("button:text-is('Keep selected')")
    page.wait_for_selector("text=Nothing needs you")
    assert [p[2] for p in posts(api)] == [{"ids": ["a", "b"], "decision": "keep"}, {"ids": ["c"], "decision": "keep", "drawn_by": 1}]


def test_refused_pictures_can_be_brought_back(show):
    page, api = show()
    page.click("[role=tab]:has-text('Refused')")
    page.wait_for_selector("button:text-is('Bring back')")
    assert page.get_by_text("Drawn by nobody known").count() == 1
    page.click("button:text-is('Bring back')")
    page.wait_for_selector("text=Nothing refused")
    assert posts(api)[0][2] == {"ids": ["e"], "decision": "bring_back"}
    assert page.locator("[role=tab]").first.inner_text() == "Needs you · 4"


def test_the_empty_state_is_frame_59(show):
    api = Api()
    api.cards = [card for card in api.cards if card["review"] != "needs"]
    page, _ = show(api=api)
    page.wait_for_selector("text=Nothing needs you")
    assert page.locator("[role=tab]").first.inner_text() == "Needs you · 0"
    assert page.get_by_text("Open the vault").get_attribute("href") == "#/art/vault"


def test_a_server_refusal_shows_its_sentence_and_keeps_the_picture(show):
    page, api = show()
    page.wait_for_selector("article")
    api.refuse = "card a changed meanwhile, try again"
    page.locator("article[aria-label^=Poster] button:text-is('Keep')").click()
    page.wait_for_selector("[role=alert]")
    assert "changed meanwhile" in page.locator("[role=alert]").inner_text() and page.locator("article").count() == 3


def test_family_reads_only(show):
    page, _ = show(can_edit=False)
    page.wait_for_selector("article")
    for label in ("Keep", "Refuse", "Keep selected"):
        assert page.get_by_role("button", name=label).count() == 0
    assert page.get_by_text("Select all", exact=False).count() == 0
    assert page.locator("article select").first.is_disabled()


def test_a_phone_width_has_no_sideways_scroll(show):
    page, _ = show(width=390)
    page.wait_for_selector("article")
    page.evaluate("""() => { document.body.className = 'wb'; for (const h of ['/design/tokens/tokens.css', '/design/tokens/wandbild-tokens.css',
        '/design/components/components.css', '/design/components/admin.css', '/app.css']) { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = h; document.head.appendChild(l); } }""")
    page.wait_for_timeout(300)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_a_decision_answered_after_a_tab_switch_does_not_wedge_the_page(show):
    page, api = show()
    page.wait_for_selector("article")
    page.locator("article[aria-label^=Artwork] button:text-is('Keep')").click()
    page.click("[role=tab]:has-text('Refused')")
    page.wait_for_selector("button:text-is('Bring back')")
    assert page.locator("[role=tab][aria-selected=true]").inner_text().startswith("Refused")


def test_a_failed_one_of_the_bulk_keeps_the_reason_after_the_reload(show):
    page, api = show()
    page.wait_for_selector("article")
    page.select_option("article[aria-label^=Drawing] select", "1")
    page.check("text=Select all · 3")
    original = api.handle
    pattern = re.compile(r".*/api/v1/(review|people|topics|pictures).*")

    def fail_the_second(route):
        if route.request.method == "POST" and "drawn_by" in (route.request.post_data or ""):
            return route.fulfill(status=409, content_type="application/json", body=json.dumps({"detail": "card c changed meanwhile, try again"}))
        return original(route)
    page.unroute(pattern)
    page.route(pattern, fail_the_second)
    page.click("button:text-is('Keep selected')")
    page.wait_for_selector("[role=alert]")
    assert "changed meanwhile" in page.locator("[role=alert]").inner_text()
    assert page.locator("article").count() == 1
