"""The Picture page in the admin app (#278, AD03 and frame 80): the card form, the framing with its live preview, the
delete question by case, Family reading only. The browser checks run web/picture.js in Chromium against stubbed routes
and are skipped where no browser runs (CI)."""
import base64
import functools
import http.server
import json
from datetime import datetime
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/picture.js").read_text()
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")


def test_the_page_keeps_no_token_and_calls_only_the_picture_and_topic_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, [`']([^`'$/]*/?[a-z]*)", PAGE)) <= {"/pictures", "/topics"}


def test_the_vault_links_to_it_and_the_shell_routes_and_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './picture.js'" in app and "<${Picture}" in app and "'/picture.js'" in (ROOT / "web/sw.js").read_text()
    assert "#/art/vault/" in (ROOT / "web/vault.js").read_text()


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


def card(**more):
    return {"card_id": "a", "title": "Evening Snow at Kambara", "artist": "Utagawa Hiroshige", "year": "1833", "technique": "woodblock",
            "source": "Wikimedia Commons", "kind": "poster", "family": "ok", "words": ["winter", "snow"], "also": [], "utility": False,
            "focus": [0.45, 0.6], "trim": [0, 0, 0, 0], "w": 2400, "h": 1546, "origin": "app", "edited_at": "2026-12-14T10:00:00+01:00",
            "shown": {"count": 12, "last": "2026-12-07"}, "file_shared": False, **more}


TOPICS = [{"id": 1, "name": "Seasons", "colour": "tag-1", "position": 1, "tags": [{"id": 10, "name": "winter"}, {"id": 11, "name": "evening"}]},
          {"id": 2, "name": "Weather", "colour": "tag-2", "position": 2, "tags": [{"id": 20, "name": "snow"}]}]


class Api:
    def __init__(self, row):
        self.row, self.seen, self.refuse, self.missing = row, [], None, False
        self.displays = [{"id": 1, "name": "Hallway"}]
        today = datetime.now().astimezone().replace(second=0, microsecond=0)
        self.options = {"slot_end": today.replace(hour=17, minute=30).isoformat(), "tonight": today.replace(hour=22, minute=0).isoformat()}
        self.show = (202, {"queued": True, "hold_until": datetime.now().astimezone().replace(hour=17, minute=30).isoformat()})

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        if request.method == "GET" and tail.endswith("/thumb"):
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if request.method == "GET" and tail == "/topics":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"topics": TOPICS}))
        if tail == "/displays":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"displays": self.displays}))
        if request.method == "GET" and tail.split("?")[0].endswith("/next"):  # #451: the next-up line, no display in this house
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"next": None, "display": None, "sample": True, "pins": []}))
        if tail.endswith("/now"):
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"hold": None, "hold_options": self.options}))
        if tail.endswith("/show"):
            status, answer = self.show
            return route.fulfill(status=status, content_type="application/json", body=json.dumps(answer if status < 300 else {"detail": answer}))
        if self.missing:
            return route.fulfill(status=404, content_type="application/json", body=json.dumps({"detail": "gone"}))
        if request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"picture": self.row}))
        if self.refuse:
            return route.fulfill(status=422, content_type="application/json", body=json.dumps({"detail": self.refuse}))
        if request.method == "DELETE":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"retired": "a", "file_removed": True}))
        self.row = {**self.row, **{k: v for k, v in body.items()}}
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({"picture": self.row}))


def sent(page, api):
    """The first PUT the stub saw, waiting for it."""
    for _ in range(100):
        found = [call for call in api.seen if call[0] == "PUT"]
        if found:
            return found[0]
        page.wait_for_timeout(50)
    raise AssertionError("no PUT was sent")


@pytest.fixture
def show(browser, server):
    pages = []

    def make(row=None, can_edit=True, width=1440, missing=False, displays=None, options=None):
        page = browser.new_page(viewport={"width": width, "height": 1000})
        pages.append(page)
        api = Api(card() if row is None else row)
        api.missing = missing
        if displays is not None:
            api.displays = displays
        if options is not None:
            api.options = options
        page.route(re.compile(r".*/api/v1/(pictures|topics|displays).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Picture} = await import('/picture.js');
            render(html`<${Picture} token="tok" id="a" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        page.wait_for_function("() => !document.body.innerText.includes('Loading')")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_preview_numbers_are_those_of_the_design_frame_and_of_the_server(show):
    page, _ = show()
    found = page.evaluate("""async () => { const {layout} = await import('/picture.js');
        return layout({w: 2400, h: 1546, mode: 'fill', zoom: 1.2, focus: [0.45, 0.6], mat: 0.04}); }""")
    assert found["img"] == {"width": "120.00%", "height": "142.62%", "left": "-4.00%", "top": "-33.57%"}
    assert found["area"] == {"left": "2.24%", "top": "3.98%", "width": "95.52%", "height": "92.04%"}
    from wandbild import framing
    card_ = {"w": 2400, "h": 1546, "focus": [0.45, 0.6], "trim": [0, 0, 0, 0], "framing": {"mode": "fill", "zoom": 1.2, "mat": 0.04, "mat_colour": "#e8e2d4"}}
    cover = framing.cover(card_, 1920 - 86, 1080 - 86)
    assert float(found["img"]["left"][:-1]) == pytest.approx(cover["left"] / (1920 - 86) * 100, abs=0.01)
    assert float(found["img"]["top"][:-1]) == pytest.approx(cover["top"] / (1080 - 86) * 100, abs=0.01)


def test_fit_puts_the_whole_window_in_the_area_centred(show):
    page, _ = show()
    found = page.evaluate("""async () => { const {layout} = await import('/picture.js');
        return layout({w: 1000, h: 2000, mode: 'fit', zoom: 1, focus: [0.5, 0.5], mat: 0}); }""")
    assert found["area"]["height"] == "100.00%" and found["img"] == {"width": "100.00%", "height": "100.00%", "left": "0.00%", "top": "0.00%"}
    assert float(found["area"]["width"][:-1]) == pytest.approx(1080 / 2 / 1920 * 100, abs=0.01)


def test_the_page_shows_the_card_the_wall_line_and_the_file(show):
    page, _ = show()
    assert page.inner_text("h1") == "Evening Snow at Kambara"
    assert page.input_value("#ti") == "Evening Snow at Kambara" and page.input_value("#yr") == "1833" and page.input_value("#te") == "woodblock"
    assert page.input_value("#so") == "Wikimedia Commons"
    assert page.locator("text=Shown on 12 days · last Mon 7.").count() == 1
    assert page.locator("dd:text-is('Landscape, 2400 × 1546')").count() == 1
    assert page.locator(".chips .tg").all_inner_texts()[:2] == ["winter", "snow"]
    assert page.locator("[aria-label=Picture] button[aria-pressed=true]").all_inner_texts() == ["Fit: whole picture"]
    assert page.locator("[aria-label=Kind] button[aria-pressed=true]").all_inner_texts() == ["Poster"]


def test_a_picture_never_shown_says_so(show):
    page, _ = show(card(shown={"count": 0, "last": None}))
    page.wait_for_selector("text=Not shown yet.")


def test_moving_a_slider_moves_the_preview_and_nothing_is_sent_until_save(show):
    page, api = show()
    page.click("button:text-is('Fill: crop to the screen')")
    before = page.get_attribute("[data-testid=preview] img", "style")
    page.fill("#fz", "150")
    page.dispatch_event("#fz", "input")
    assert page.get_attribute("[data-testid=preview] img", "style") != before and page.inner_text("output[for=fz]") == "150 %"
    assert not [call for call in api.seen if call[0] == "PUT"]


def test_save_sends_only_what_changed_and_framing_as_a_whole(show):
    page, api = show()
    page.fill("#ti", "Evening Snow")
    page.click("button:text-is('Fill: crop to the screen')")
    page.click("button:text-is('Stone')")
    page.click("button:text-is('Save')")
    put = sent(page, api)
    assert put[2] == {"title": "Evening Snow", "framing": {"mode": "fill", "zoom": 1.0, "mat": 0.03, "mat_colour": "#cec8bc"}}


def test_save_waits_for_a_change_and_a_card_without_framing_gets_none_unless_touched(show):
    page, api = show()
    assert page.is_disabled("button:text-is('Save')")
    page.click("button:text-is('Artwork')")
    page.click("button:text-is('Save')")
    put = sent(page, api)
    assert put[2] == {"kind": "artwork"}


def test_a_card_without_framing_starts_at_the_house_mat_so_a_mat_of_0_is_a_change_that_is_saved(show):
    """#431: the TV hangs a card without `framing` in the house mat (3 %). The form used to start such a card at 0, so Ulf saw
    'Mat width 0' for a picture that had a mat on the TV, and setting it to 0 changed nothing, so nothing was ever saved."""
    page, api = show()
    assert page.input_value("#fm") == "3" and page.is_disabled("button:text-is('Save')")
    page.fill("#fm", "0")
    page.dispatch_event("#fm", "input")
    assert not page.is_disabled("button:text-is('Save')")
    page.click("button:text-is('Save')")
    put = sent(page, api)
    assert put[2]["framing"]["mat"] == 0.0 and put[2]["framing"]["mode"] == "fit" and put[2]["framing"]["zoom"] == 1.0


def test_a_hex_colour_is_taken_when_valid_and_ignored_while_not(show):
    page, _ = show()
    page.fill("#fc", "#12")
    assert page.get_attribute("[data-testid=preview]", "style") != "--m:#12"
    page.fill("#fc", "#112233")
    assert "#112233" in page.get_attribute("[data-testid=preview]", "style")


def test_tags_show_as_main_and_other_with_a_move_between_them(show):
    """#365 (frames 15, 85, 86): two groups; a pressed tag offers its move; adding goes to the group it was opened in."""
    page, api = show(card(words=["winter", "snow"], also=["village"]))
    assert page.locator("h3.tgh").all_inner_texts() == ["Main tags", "Other tags"]
    assert page.get_by_text("Wandbild picks the picture for these tags. Press a tag to move it.").count() == 1
    assert page.get_by_text("You can see these in the picture, but Wandbild does not pick it for them.").count() == 1
    assert page.locator(".chips").nth(0).locator(".tg").all_inner_texts() == ["winter", "snow"]
    assert page.locator(".chips").nth(1).locator(".tg.oth").all_inner_texts() == ["village"] and "also" not in page.inner_text(".panel")
    page.click("button.tgb:text-is('snow')")
    assert page.locator("button.tgb:text-is('snow')").get_attribute("aria-expanded") == "true"
    page.click("button:text-is('Move to other tags')")
    assert page.locator(".chips").nth(0).locator(".tg").all_inner_texts() == ["winter"]
    assert page.locator(".chips").nth(1).locator(".tg").all_inner_texts() == ["village", "snow"]
    page.click("button.tgb:text-is('village')")
    page.click("button:text-is('Move to main tags')")
    page.click(".chips >> nth=1 >> button:has-text('Add a tag')")
    page.select_option("#pt-add", "evening")
    page.click("button:text-is('Save')")
    assert sent(page, api)[2] == {"words": ["winter", "village"], "also": ["snow", "evening"]}


def test_the_last_main_tag_cannot_be_moved_or_removed(show):
    page, _ = show(card(words=["winter"], also=["village"]))
    page.click("button.tgb:text-is('winter')")
    assert page.is_disabled("button:text-is('Move to other tags')") and page.is_disabled("button[aria-label='Remove winter']")
    assert page.inner_text("[role=status]") == "A picture needs at least one main tag."
    page.click("button.tgb:text-is('village')")
    assert page.locator("[role=status]").count() == 0 and not page.is_disabled("button:text-is('Move to main tags')")


def test_a_tag_in_both_lists_shows_once_as_main_and_moves_without_a_copy(show):
    """Review of #365: `winter` is in `words` and `also`; it is one main tag, and the move leaves no duplicate."""
    page, api = show(card(words=["winter", "snow"], also=["winter", "village"]))
    assert page.locator(".chips").nth(0).locator(".tg").all_inner_texts() == ["winter", "snow"]
    assert page.locator(".chips").nth(1).locator(".tg").all_inner_texts() == ["village"]
    page.click("button.tgb:text-is('winter')")
    assert page.locator("button:text-is('Move to other tags')").count() == 1
    page.click("button:text-is('Move to other tags')")
    assert page.locator(".chips").nth(1).locator(".tg").all_inner_texts() == ["winter", "village"]
    page.click("button:text-is('Save')")
    assert sent(page, api)[2] == {"words": ["snow"]}  # `also` already held winter: no copy is added


def test_tags_can_be_added_and_removed_and_a_server_refusal_is_shown(show):
    page, api = show()
    page.click(".chips >> nth=0 >> button:has-text('Add a tag')")
    page.select_option("#pt-add", "evening")
    page.click("button[aria-label='Remove snow']")
    assert page.locator(".chips .tg").all_inner_texts() == ["winter", "evening"]
    api.refuse = "A picture needs at least one tag"
    page.click("button:text-is('Save')")
    page.wait_for_selector("p.error")
    assert "at least one tag" in page.inner_text("p.error")
    assert [call for call in api.seen if call[0] == "PUT"][0][2] == {"words": ["winter", "evening"]}


@pytest.mark.parametrize("row, sentence", [(card(), "Its picture file is deleted too."),
                                           (card(origin="folder"), "Its picture file stays in the folder."),
                                           (card(file_shared=True), None)])
def test_the_delete_question_names_what_happens_to_the_file(show, row, sentence):
    page, api = show(row)
    page.click("button:text-is('Delete from the vault')")
    dialog = page.locator("[role=alertdialog]")
    assert dialog.locator("b").inner_text() == "Remove Evening Snow at Kambara?"
    text = dialog.inner_text()
    assert "It leaves the vault and is not shown on any display again. This cannot be undone." in text
    assert ("Its picture file" in text) == (sentence is not None) and (sentence is None or sentence in text)
    assert dialog.locator("button").all_inner_texts() == ["Remove", "Keep"]
    assert not [call for call in api.seen if call[0] == "DELETE"]


def test_keep_closes_the_question_and_remove_deletes(show):
    page, api = show()
    page.click("button:text-is('Delete from the vault')")
    page.click("button:text-is('Keep')")
    assert page.locator("[role=alertdialog]").count() == 0 and page.locator("button:text-is('Save')").count() == 1
    page.click("button:text-is('Delete from the vault')")
    page.click("[role=alertdialog] button:text-is('Remove')")
    page.wait_for_function("() => location.hash === '#/art/vault'")
    assert ("DELETE", "/pictures/a", None) in api.seen


def test_family_reads_only(show):
    page, _ = show(can_edit=False)
    assert page.locator("button:text-is('Save')").count() == 0 and page.locator("button:text-is('Delete from the vault')").count() == 0
    assert page.is_disabled("#ti") and page.is_disabled("#fz") and page.locator("button:has-text('Add a tag')").count() == 0 and page.locator(".tgb").count() == 0


def test_a_picture_that_is_gone_says_so(show):
    page, _ = show(missing=True)
    assert page.locator("text=This picture is no longer in the vault.").count() == 1


def test_it_fits_a_phone(show):
    page, _ = show(width=390)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_a_dark_colour_from_the_picture_takes_the_light_label(show):
    page, _ = show()
    page.wait_for_function("() => document.querySelectorAll('.pal .c').length === 5")
    first = page.locator(".pal .c").first
    assert first.inner_text().startswith("From the picture") and "dk" in (first.get_attribute("class") or "")  # the 1 px test picture is black


def test_clearing_the_kind_stays_cleared_after_save(show):
    page, api = show()
    page.click("[aria-label=Kind] button:text-is('Poster')")
    page.click("button:text-is('Save')")
    assert sent(page, api)[2] == {"kind": None}
    api.row = {k: v for k, v in api.row.items() if k != "kind"}
    page.wait_for_function("() => document.querySelectorAll('[aria-label=Kind] [aria-pressed=true]').length === 0")


def test_a_focal_point_alone_adds_no_framing(show):
    page, api = show()
    page.fill("#fx", "20")
    page.dispatch_event("#fx", "input")
    page.click("button:text-is('Save')")
    assert sent(page, api)[2] == {"focus": [0.2, 0.6]}


def test_the_question_takes_focus_and_escape_keeps_the_picture(show):
    page, _ = show()
    page.click("button:text-is('Delete from the vault')")
    page.wait_for_selector("[role=alertdialog]")
    page.wait_for_function("document.activeElement && document.activeElement.getAttribute('role') === 'alertdialog'")  # focus follows the render by a frame
    page.keyboard.press("Escape")
    assert page.locator("[role=alertdialog]").count() == 0
    page.wait_for_function("() => document.activeElement.textContent === 'Delete from the vault'")


def shown(api):
    return [call for call in api.seen if call[0] == "POST" and call[1].endswith("/show")]


def test_show_it_now_with_one_display_has_no_picker_and_says_where_and_until_when(show):
    page, api = show()
    page.wait_for_selector("#pl option:has-text('Until this slot ends')", state="attached")
    assert page.locator("#sd").count() == 0
    assert [o.inner_text() for o in page.locator("#pl option").all()][:2] == ["Until this slot ends (17:30)", "30 minutes"]
    page.click("button:text-is('Show it now')")
    page.wait_for_selector("[role=status]")
    assert page.locator("[role=status]").inner_text() == "Showing on Hallway until 17:30."
    assert shown(api) == [("POST", "/displays/1/show", {"card": "a"})]


def test_two_displays_get_a_picker_and_a_chosen_hold_is_sent(show):
    page, api = show(displays=[{"id": 1, "name": "Hallway"}, {"id": 2, "name": "Kitchen"}])
    page.wait_for_selector("#sd")
    page.select_option("#sd", "2")
    page.wait_for_function("() => document.querySelectorAll('#pl option').length > 0")
    page.select_option("#pl", "30")
    page.click("button:text-is('Show it now')")
    page.wait_for_selector("[role=status]")
    assert shown(api)[0][1:] == ("/displays/2/show", {"card": "a", "hold": 30})
    assert page.locator("[role=status]").inner_text().startswith("Showing on Kitchen until")


def test_in_a_switched_off_slot_only_the_three_lengths_of_time_are_offered(show):
    page, api = show(options={})
    page.wait_for_selector("#pl")
    assert [o.inner_text() for o in page.locator("#pl option").all()] == ["30 minutes", "1 hour", "2 hours"]


@pytest.mark.parametrize("status, detail, sentence", [
    (409, "The display has no plan to show a screen in", "The display has no plan to show a picture in."),
    (409, "The slot now on is an off slot, switched off", "The display is switched off in this slot."),
    (503, "The engine is off", "The engine is off."),
    (404, "This picture is not in the vault", "This picture is no longer in the vault."),
    (404, "No such display", "No such display")])
def test_the_four_refusals_say_their_sentence(show, status, detail, sentence):
    page, api = show()
    api.show = (status, detail)
    page.click("button:text-is('Show it now')")
    page.wait_for_selector("[role=alert]")
    assert page.locator("[role=alert]").inner_text() == sentence and page.locator("[role=status]").count() == 0


def test_show_it_now_waits_for_unsaved_changes(show):
    page, api = show()
    page.wait_for_function("() => { const b = Array.from(document.querySelectorAll('button')).find(b => b.textContent === 'Show it now'); return b && !b.disabled; }")
    page.fill("#ti", "A new title")
    assert page.locator("button:text-is('Show it now')").is_disabled()
    page.click("button:text-is('Save')")
    page.wait_for_function("() => !document.querySelector('button.pri') || document.querySelector('button.pri').disabled")
    page.wait_for_function("() => !Array.from(document.querySelectorAll('button')).find(b => b.textContent === 'Show it now').disabled")


def test_family_has_no_show_it_now(show):
    page, _ = show(can_edit=False)
    assert page.locator("button:text-is('Show it now')").count() == 0 and page.locator("#pl").count() == 0


def test_a_picture_from_an_art_source_shows_no_source_field_and_never_sends_it(show):
    origin = {"site": "commons", "id": "File:Wave.jpg", "url": "https://commons.wikimedia.org/wiki/File:Wave.jpg"}
    page, api = show(card(source=origin))
    assert page.locator("#so").count() == 0 and "[object" not in page.inner_text("body")
    page.click("button:text-is('Artwork')")
    page.click("button:text-is('Save')")
    assert sent(page, api)[2] == {"kind": "artwork"}


def test_the_picture_page_shows_source_licence_and_credit_as_read_only_lines(show):
    origin = {"site": "commons", "id": "File:Wave.jpg", "url": "https://commons.wikimedia.org/wiki/File:Wave.jpg"}
    licence = {"code": "pd", "name": "Public domain", "url": "https://creativecommons.org/publicdomain/mark/1.0/"}
    credit = "Utagawa Hiroshige, Public domain, via Wikimedia Commons"
    page, _ = show(card(source=origin, licence=licence, credit=credit))
    lines = page.locator("dl.meta.credit")
    assert lines.locator("dt").all_inner_texts() == ["Source", "Licence", "Credit"]
    assert lines.locator("dd").all_inner_texts() == ["Wikimedia Commons", "Public domain", credit]
    assert lines.locator("dd a").evaluate_all("els => els.map(e => e.getAttribute('href'))") == [origin["url"], licence["url"]]
    assert lines.locator("input, textarea").count() == 0


def test_a_licence_without_an_address_or_an_unsafe_one_is_plain_text_and_a_text_source_keeps_its_field(show):
    origin = {"site": "commons", "id": "File:Wave.jpg", "url": "javascript:alert(1)"}
    page, _ = show(card(source=origin, licence={"code": "pd", "name": "Public domain", "url": ""}, credit="x, Public domain, via Wikimedia Commons"))
    assert page.locator("dl.meta.credit a").count() == 0 and page.locator("dl.meta.credit dd").nth(1).inner_text() == "Public domain"
    page2, _ = show(card())
    assert page2.locator("#so").count() == 1 and page2.locator("dl.meta.credit").count() == 0


def test_a_blank_credit_or_a_site_named_like_an_object_property_breaks_nothing(show):
    origin = {"site": "constructor", "id": "x", "url": "https://example.org/x"}
    page, _ = show(card(source=origin, licence={"name": " ", "url": ""}, credit="   "))
    lines = page.locator("dl.meta.credit")
    assert lines.locator("dt").all_inner_texts() == ["Source"] and lines.locator("dd").all_inner_texts() == ["constructor"]
