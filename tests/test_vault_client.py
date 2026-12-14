"""The Vault in the admin app (#271, AD02): filters by kind, tag and family friendly with counts and the Few marker,
bulk edit for an Admin, the empty state. Structure checks run everywhere; the browser checks run web/vault.js in
Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import base64
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/vault.js").read_text()


def test_the_page_keeps_no_token_and_calls_only_the_picture_and_topic_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, [`']([^`'$]*)", PAGE)) == {"/pictures", "/topics"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    assert "from './vault.js'" in (ROOT / "web/app.js").read_text() and "page.id === 'vault'" in (ROOT / "web/app.js").read_text()
    assert "'/vault.js'" in (ROOT / "web/sw.js").read_text()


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


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")


def pic(card_id, title, words, kind=None, family="ok", also=()):
    return {"card_id": card_id, "title": title, "words": list(words), "also": list(also), "kind": kind, "family": family, "places": "w", "private": False, "origin": "folder"}


def cards():
    return [pic("a", "Evening Snow", ["winter", "snow"], "poster"), pic("b", "The Wave", ["sea"], "artwork", "ask"),
            pic("c", "Mountain", ["winter"], "poster"), pic("d", "Stormy", ["storm"], None, "no")] + [pic(f"x{n}", f"Extra {n}", ["sea"], "artwork") for n in range(30)]


def topics():
    return [{"id": 1, "name": "Seasons", "colour": "tag-1", "position": 1, "tags": [{"id": 10, "name": "winter", "pictures": 2, "few": True}]},
            {"id": 2, "name": "Weather", "colour": "tag-2", "position": 2, "tags": [{"id": 20, "name": "snow", "pictures": 1, "few": True}, {"id": 21, "name": "storm", "pictures": 1, "few": True}]},
            {"id": 3, "name": "Nature", "colour": "tag-3", "position": 3, "tags": [{"id": 30, "name": "sea", "pictures": 31, "few": False}]},
            {"id": 8, "name": "Family friendly", "colour": "tag-8", "position": 8, "tags": []}]


class Api:
    def __init__(self, rows):
        self.rows, self.seen, self.refuse, self.no_thumb, self.topics = rows, [], None, set(), topics()

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        self.seen.append((request.method, tail, json.loads(request.post_data) if request.post_data else None))
        if request.method == "GET" and tail.endswith("/thumb"):
            if tail.split("/")[2] in self.no_thumb:
                return route.fulfill(status=404, content_type="application/json", body=json.dumps({"detail": "No picture to show"}))
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if request.method == "GET" and tail == "/topics":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"topics": self.topics}))
        if request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"pictures": self.rows}))
        if self.refuse:
            return route.fulfill(status=422, content_type="application/json", body=json.dumps({"detail": self.refuse}))
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"changed": json.loads(request.post_data)["ids"]}))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(rows=None, can_edit=True, width=1280, no_thumb=()):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = Api(cards() if rows is None else rows)
        api.no_thumb = set(no_thumb)
        page.route(re.compile(r".*/api/v1/(pictures|topics).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Vault} = await import('/vault.js');
            render(html`<${Vault} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_counts_kinds_and_the_few_marker(show):
    page, _ = show()
    assert page.inner_text("small") == "34 pictures"
    assert page.locator(".kindkey .chip").all_inner_texts() == ["Artwork · 31", "Poster · 2", "Photo · 0", "Drawing · 0", "No kind · 1"]
    assert page.locator(".chip.few").all_inner_texts() == ["winter · 2 · Few", "snow · 1 · Few", "storm · 1 · Few"]
    assert page.locator(".chip:has-text('sea · 31')").count() == 1 and page.locator("em").count() == 3
    assert page.locator(".topic:has(h3:text-is('Family friendly')) .chip").all_inner_texts() == ["Yes · 32", "Check first · 1", "No · 1"]


def test_other_tags_are_outlined_and_say_so_and_the_bulk_label_says_main(show):
    """#365 (frame 14): the card shows both kinds; an outlined tag says "other tag" to a screen reader."""
    page, _ = show([pic("a", "Evening Snow", ["winter", "snow"], "poster", also=["sea", "winter"])])
    card = page.locator("article:has-text('Evening Snow')")
    assert card.locator(".tgs .tg:not(.oth)").all_inner_texts() == ["winter", "snow"]
    other = card.locator(".tgs .tg.oth")
    assert other.count() == 1 and other.text_content() == "sea" and other.get_attribute("aria-label") == "sea, other tag"  # winter is main: not shown twice
    assert page.inner_text("p.muted:has-text('Filled tags')") == "Filled tags are main tags: Wandbild picks the picture for them. Outlined tags are other tags: you can see them in the picture."
    assert page.locator("button:text-is('Add a main tag')").count() == 1 and page.locator("button:text-is('Add a tag')").count() == 0


def test_few_is_by_main_tags_when_the_server_says_how_many(show):
    """#365 (frame 14): 10 pictures carry `sea`, 2 as a main tag: Few, with "2 main". Without `main` the picture count is used."""
    page, api = show([pic("a", "Evening Snow", ["sea"])])
    api.topics = [{"id": 3, "name": "Nature", "colour": "tag-3", "position": 3, "tags": [
        {"id": 30, "name": "sea", "pictures": 10, "main": 2, "few": False}, {"id": 31, "name": "lake", "pictures": 2, "few": True},
        {"id": 32, "name": "river", "pictures": 9, "main": 7, "few": True}]}]
    page.reload()
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {Vault} = await import('/vault.js');
        render(html`<${Vault} token="tok" canEdit=${true} />`, document.getElementById('root'));
    }""")
    page.wait_for_selector(".chip.few")
    assert page.locator(".chip.few").all_inner_texts() == ["sea · 10 · Few: 2 main", "lake · 2 · Few"]
    assert page.locator(".chip.few span").count() == 2 and page.locator("em").count() == 2  # one span each, as frame 14
    assert page.get_by_text("is a main tag on fewer than 5 pictures", exact=False).count() == 1


def test_filters_combine_and_clear(show):
    page, _ = show()
    page.click(".chip:has-text('winter ·')")
    assert page.inner_text("section h2.first") == "2 pictures · Seasons › winter"
    page.click(".kindkey .chip:has-text('Artwork')")
    assert page.inner_text("section h2.first").startswith("0 pictures") and page.locator("text=No picture matches").count() == 1
    page.click("button:text-is('Clear filters') >> nth=0")
    assert page.inner_text("section h2.first") == "34 pictures"
    page.click(".topic:has(h3:text-is('Family friendly')) .chip:has-text('No')")
    assert page.locator("article h3").all_inner_texts() == ["Stormy"]


def test_only_few_tags_and_show_more(show):
    page, _ = show()
    page.check("text=Only Few tags")
    assert page.locator("aside .chip.tg:not(.few):not(.tg-8)").count() == 0
    assert page.locator("article").count() == 24
    page.click("button:text-is('Show more')")
    assert page.locator("article").count() == 34 and page.locator("button:text-is('Show more')").count() == 0


def test_bulk_edit_sends_one_patch_for_the_selected_pictures(show):
    page, api = show()
    assert page.locator("button:text-is('Change kind')").is_disabled()
    page.check("article:has-text('Evening Snow') input")
    page.check("article:has-text('Mountain') input")
    assert page.inner_text(".bulk .muted") == "2 selected"
    page.click("button:has-text('Add a main tag')")
    page.select_option("#vl-value", "sea")
    page.click("button:text-is('Apply to 2')")
    page.wait_for_function("() => !document.querySelector('form.bulk button[type=submit]')")
    assert ("PATCH", "/pictures", {"ids": ["a", "c"], "add_tags": ["sea"]}) in api.seen
    page.click("button:text-is('Change kind')")
    page.select_option("#vl-value", "none")
    page.click("button:text-is('Apply to 2')")
    page.wait_for_function("() => !document.querySelector('form.bulk button[type=submit]')")
    assert ("PATCH", "/pictures", {"ids": ["a", "c"], "kind": None}) in api.seen
    page.click("button:text-is('Family friendly')")
    page.select_option("#vl-value", "ask")
    page.click("button:text-is('Apply to 2')")
    page.wait_for_function("() => !document.querySelector('form.bulk button[type=submit]')")
    assert ("PATCH", "/pictures", {"ids": ["a", "c"], "family": "ask"}) in api.seen


def test_remove_a_tag_offers_only_tags_on_the_selected_pictures_and_a_refusal_shows_the_sentence(show):
    page, api = show()
    page.check("article:has-text('Evening Snow') input")
    page.click("button:text-is('Remove a tag')")
    assert page.locator("#vl-value option").all_inner_texts() == ["Choose", "snow", "winter"]
    api.refuse = "card a would have no tag"
    page.select_option("#vl-value", "winter")
    page.click("button:text-is('Apply to 1')")
    page.wait_for_selector("p.error")
    assert "would have no tag" in page.inner_text("p.error")


def test_family_sees_the_vault_without_bulk_controls(show):
    page, _ = show(can_edit=False)
    assert page.locator(".bulk, article input").count() == 0 and page.locator("article").count() == 24


def test_an_empty_vault_says_so_and_offers_the_import(show):
    page, _ = show(rows=[])
    assert page.inner_text("h2.first") == "No pictures yet"
    assert page.get_attribute("a:text-is('Import pictures')", "href") == "#/art/import"


def test_the_page_fits_a_phone(show):
    page, _ = show(width=390)
    for css in ("web/app.css", "design/tokens/tokens.css", "design/tokens/wandbild-tokens.css", "design/components/components.css", "design/components/admin.css"):
        page.add_style_tag(content=(ROOT / css).read_text())
    page.evaluate("document.body.className = 'wb'")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_a_vanished_picture_leaves_the_selection(show):
    page, api = show()
    page.check("article:has-text('Evening Snow') input")
    page.check("article:has-text('Mountain') input")
    api.rows = [row for row in api.rows if row["card_id"] != "c"]
    page.click("button:has-text('Add a main tag')")
    page.select_option("#vl-value", "sea")
    page.click("button:text-is('Apply to 2')")
    page.wait_for_function("() => document.querySelector('.bulk .muted').textContent === '1 selected'")
    assert [call for call in api.seen if call[0] == "PATCH"][0][2]["ids"] == ["a", "c"]
    page.click("button:has-text('Add a main tag')")
    page.select_option("#vl-value", "sea")
    page.click("button:text-is('Apply to 1')")
    page.wait_for_function("() => !document.querySelector('form.bulk button[type=submit]')")
    assert [call for call in api.seen if call[0] == "PATCH"][-1][2]["ids"] == ["a"]


def test_only_few_is_cleared_with_the_filters_and_a_damaged_row_is_skipped(show):
    page, _ = show(rows=cards() + [{"card_id": "bad", "title": 5, "words": "winter", "kind": None}, "junk"])
    page.check("text=Only Few tags")
    page.click(".topic:has(h3:text-is('Family friendly')) .chip:has-text('No')")
    page.click("button:text-is('Clear filters')")
    assert not page.is_checked("text=Only Few tags") and page.locator("button:text-is('Clear filters')").count() == 0
    assert page.inner_text("small") == "35 pictures"


def test_each_card_shows_its_thumbnail_and_one_without_keeps_the_placeholder(show):
    page, api = show(rows=[pic("a", "Evening Snow", ["winter"], "poster", "ask"), pic("b", "The Wave", ["sea"])], no_thumb={"a"})
    page.wait_for_selector("article:has-text('The Wave') img")
    assert page.locator("article:has-text('The Wave') img").get_attribute("src").startswith("blob:")
    assert page.locator("article:has-text('Evening Snow') img").count() == 0
    assert page.locator("article:has-text('Evening Snow') .mount").inner_text() == "Check first"
    assert ("GET", "/pictures/b/thumb", None) in api.seen


def test_at_most_four_thumbnails_are_fetched_at_once(show):
    page, _ = show(rows=[])
    peak = page.evaluate("""async () => {
        const {Thumb} = await import('/thumb.js'); const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        let active = 0, peak = 0;
        window.fetch = async () => { active += 1; peak = Math.max(peak, active); await new Promise(r => setTimeout(r, 30)); active -= 1; return { ok: false }; };
        const root = document.createElement('div'); document.body.append(root);
        render(html`${Array.from({length: 12}, (_, n) => html`<${Thumb} token="t" id=${'c' + n} alt="x" />`)}`, root);
        await new Promise(r => setTimeout(r, 600));
        return peak;
    }""")
    assert peak == 4


def test_a_thumbnail_is_fetched_only_for_cards_near_the_screen(show):
    """#357: 24 cards fill a page, but a phone sees 2 or 3; the rest ask the server only when they come near."""
    page, api = show(rows=[pic(f"c{n:02d}", f"Picture {n:02d}", ["winter"]) for n in range(24)], width=390)
    page.wait_for_selector("article:has-text('Picture 00') img")
    page.wait_for_timeout(400)
    asked = {call[1] for call in api.seen if call[1].endswith("/thumb")}
    assert 0 < len(asked) < 24 and "/pictures/c23/thumb" not in asked
    page.locator("article:has-text('Picture 23')").scroll_into_view_if_needed()
    page.wait_for_selector("article:has-text('Picture 23') img")


def test_a_tag_on_a_card_sets_the_tag_filter_and_a_second_tap_clears_it_and_focus_goes_to_the_count_line(show):
    """#398 (frame 105): the tag on a card is a button like the chip in the side list, main and other tags alike."""
    page, _ = show([pic("a", "Evening Snow", ["winter", "snow"], "poster", also=["sea"]), pic("b", "Mountain", ["winter"], "poster"), pic("c", "The Wave", ["sea"], "artwork")])
    page.wait_for_selector("article .tgs button.chip")
    card = page.locator("article:has-text('Evening Snow')")
    assert card.locator(".tgs button.chip").count() == 3 and card.locator("button.chip.oth").get_attribute("aria-label") == "sea, other tag"
    card.locator("button.chip:text-is('snow')").click()
    assert page.inner_text("section h2.first") == "1 picture · Weather › snow"
    page.wait_for_function("document.activeElement.tagName === 'H2' && document.activeElement.textContent.startsWith('1 picture')")
    assert page.locator("article button.chip[aria-pressed=true]").all_inner_texts() == ["snow"] and page.locator(".topic button.chip[aria-pressed=true]").count() == 1
    card.locator("button.chip:text-is('snow')").click()
    assert page.inner_text("section h2.first") == "3 pictures"
    card.locator("button.chip.oth").click()  # an other tag filters too: has() counts both kinds
    assert page.inner_text("section h2.first") == "2 pictures · Nature › sea"


def test_a_card_tag_adds_to_the_kind_and_family_filters(show):
    page, _ = show([pic("a", "Evening Snow", ["winter", "snow"], "poster"), pic("b", "Mountain", ["winter"], "artwork"), pic("c", "Hill", ["winter"], "poster", "ask")])
    page.click(".kindkey .chip:has-text('Poster')")
    page.locator("article:has-text('Evening Snow') button.chip:text-is('winter')").click()
    assert page.inner_text("section h2.first") == "2 pictures · Poster · Seasons › winter"
    page.click(".topic:has(h3:text-is('Family friendly')) .chip:has-text('Check first')")
    assert page.inner_text("section h2.first") == "1 picture · Poster · Seasons › winter · Family friendly: Check first"


def test_the_picture_and_the_title_both_open_the_picture_page(show):
    page, _ = show([pic("a", "Evening Snow", ["winter"], "poster")])
    links = page.locator("article a[href='#/art/vault/a']")
    assert links.count() == 2 and links.nth(0).locator(".mount, img, span").count() >= 0 and page.locator("article h3 a[href='#/art/vault/a']").count() == 1


def test_art_review_keeps_its_small_tags_as_labels():
    assert "onPick" not in (ROOT / "web/review.js").read_text()
