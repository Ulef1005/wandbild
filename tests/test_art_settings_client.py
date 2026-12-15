"""Art settings in the admin app (#298, frame 64): the browser checks run web/art-settings.js in Chromium against stubbed
routes and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/art-settings.js").read_text()


def test_the_page_keeps_no_token_and_calls_only_the_settings_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert "rules" not in PAGE.lower().replace("museum", "")  # option A: a display's rules live on Art selection (#392)
    assert set(re.findall(r"api\(token, ([^,)]*)", PAGE)) <= {"'/displays'", "path(id", "path(item.id", "path(shownFor"}


def test_the_shell_routes_and_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './art-settings.js'" in app and "'art-settings': ArtSettings" in app
    assert "'/art-settings.js'" in (ROOT / "web/sw.js").read_text()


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


def defaults():
    return {"wall": "slot", "frame": "solid", "frame_colour": "mat", "shadow_box": True, "art_full": "approved",
            "label": {"artworks": True, "drawings": True, "photos": True, "posters": True}}


class Api:
    """Stubbed routes: the house's settings and each display's; a write is kept and answered like the server does."""
    def __init__(self):
        self.house, self.own = defaults(), {}
        self.seen, self.refuse = [], None

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        sent = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, sent))
        if tail == "/displays":
            return self.reply(route, {"displays": [{"id": 1, "name": "Hallway", "plan": "Main"}, {"id": 2, "name": "Living room", "plan": "Main"}]})
        match = re.fullmatch(r"/displays/(\d+)/art-settings", tail)
        display = int(match.group(1)) if match else None
        if tail != "/art-settings" and not match:
            return route.fulfill(status=404, body="{}")
        if request.method == "PUT":
            if self.refuse:
                return self.reply(route, {"detail": self.refuse}, 422)
            if display and sent is None:  # PUT null: the display uses the shared settings again
                self.own.pop(display, None)
                return self.reply(route, {"settings": self.house, "own": False})
            base = self.own.get(display, self.house) if display else self.house
            made = {**base, **sent, "label": {**base["label"], **sent.get("label", {})}}
            if display:
                self.own[display] = made
            else:
                self.house = made
        found = self.own.get(display) if display else None
        settings = found or self.house
        return self.reply(route, {"settings": settings, "own": found is not None})


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True):
        page = browser.new_page(viewport={"width": 1440, "height": 1200})
        pages.append(page)
        api = Api()
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {ArtSettings} = await import('/art-settings.js');
            render(html`<${ArtSettings} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("#ad")
        return page, api
    yield make
    for page in pages:
        page.close()


def pressed(page, group):
    return page.locator(f"[role=group][aria-label='{group}'] button[aria-pressed=true]").all_inner_texts()


def puts(api):
    return [sent for method, tail, sent in api.seen if method == "PUT"]


def test_the_screen_reads_as_frame_64(show):
    page, _ = show()
    text = page.inner_text("body")
    for line in ["Each display can have its own wall and frame, or share one.", "Wood is a plain moulding. A picture always hangs in a frame.", "Shadow box (the picture set back)",
                 "The screens that show only a picture.", "The approved look has a coloured mat and a dark Evening. The white wall is the one the school morning uses.",
                 "Show a label under:", "Without a label, the picture hangs alone."]:
        assert line in text, line
    assert page.locator("#ad option").all_inner_texts() == ["All displays (shared)", "Hallway · shared", "Living room · shared"]
    assert pressed(page, "Wall colour") == ["Slot colour"] and pressed(page, "Frame colour") == ["From the picture (mat colour)"]
    assert pressed(page, "Art 100 percent") == ["Keep the approved look"] and pressed(page, "Preview kind") == ["Artwork"]
    assert page.locator("input[type=checkbox]").evaluate_all("els => els.map(e => e.checked)") == [True] * 5


def test_the_frames_can_all_be_chosen(show):
    page, _ = show()
    for text in ["Wall texture", "Wood", "Solid", "Carved"]:
        assert page.locator(f"button:text-is('{text}')").is_enabled()


def test_carved_has_its_choice_and_saves_the_finish(show):
    """Frame 149: Carved shows Walnut, Black lacquer and Gilded under the Frame row, Walnut first; the frame colour is off."""
    page, api = show()
    assert page.locator("[aria-label='Carved frame']").count() == 0
    page.click("button:text-is('Carved')")
    assert pressed(page, "Frame") == ["Carved"] and pressed(page, "Carved frame") == ["Walnut"]
    assert page.locator("[aria-label='Carved frame'] button").all_inner_texts() == ["Walnut", "Black lacquer", "Gilded"]
    assert page.locator("button:text-is('Pick a colour')").is_disabled() and "Wood and carved frames keep their own colour." in page.inner_text("body")
    page.click("button:text-is('Gilded')")
    page.click("button:text-is('Carved')")
    assert pressed(page, "Carved frame") == ["Gilded"]  # a click on the pressed Carved keeps the finish
    page.click("button:text-is('Black lacquer')")
    assert "carved-black.png" in page.get_attribute("#preview-screen span.fr", "style") and "carved" in page.get_attribute("#preview-screen span.fr", "class")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    assert puts(api)[-1]["frame"] == "carved-black"
    page.click("button:text-is('Wood')")
    assert page.locator("[aria-label='Carved frame']").count() == 0 and pressed(page, "Frame") == ["Wood"]


def test_a_wall_texture_is_chosen_after_wall_texture_and_saved(show):
    """Frames 145 to 147: the texture row replaces the colour row; the preview paints the file of the wall."""
    page, api = show()
    page.click("button:text-is('Wall texture')")
    assert pressed(page, "Wall") == ["Wall texture"] and pressed(page, "Wall texture") == ["Plaster"]
    assert page.locator("[aria-label='Wall colour']").count() == 0
    for text, cls in [("Brick", "wt-brick"), ("Wood panel", "wt-panel"), ("Plaster", "wt-plaster")]:
        page.click(f"button:text-is('{text}')")
        assert cls in page.get_attribute("#preview-screen", "class") or page.get_attribute("#preview-screen", "data-wall") == "approved"
    page.click("button:text-is('Hang framed on the white wall')")
    page.click("button:text-is('Brick')")
    assert "wt-brick" in page.get_attribute("#preview-screen", "class") and "textures/walls/brick.jpg" in page.get_attribute("#preview-screen", "style")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    assert puts(api)[-1]["wall"] == "brick"
    page.click("button:text-is('Colour')")
    assert pressed(page, "Wall colour") == ["White"] and page.locator("[aria-label='Wall texture']").count() == 0


def test_the_wood_frame_keeps_its_own_colour_and_says_so(show):
    """Frames 145 to 147: with Wood both Frame colour buttons are off, with the line under them."""
    page, api = show()
    assert "keep their own colour" not in page.inner_text("body")
    page.click("button:text-is('Wood')")
    assert pressed(page, "Frame") == ["Wood"]
    assert page.locator("button:text-is('From the picture (mat colour)')").is_disabled() and page.locator("button:text-is('Pick a colour')").is_disabled()
    assert "Wood and carved frames keep their own colour." in page.inner_text("body")
    assert "wood" in page.get_attribute("#preview-screen span.fr", "class") and "wood-frame.jpg" in page.get_attribute("#preview-screen span.fr", "style")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    assert puts(api)[-1]["frame"] == "wood"
    page.click("button:text-is('Solid')")
    assert page.locator("button:text-is('Pick a colour')").is_enabled() and "keep their own colour" not in page.inner_text("body")


def test_a_choice_is_saved_whole_and_cancel_takes_it_back(show):
    page, api = show()
    page.click("button:text-is('Warm grey')")
    page.click("button:text-is('Hang framed on the white wall')")
    page.uncheck("text=Photos")
    page.click("button:text-is('Cancel')")
    assert pressed(page, "Wall colour") == ["Slot colour"] and pressed(page, "Art 100 percent") == ["Keep the approved look"]
    page.click("button:text-is('Warm grey')")
    page.uncheck("text=Posters")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    sent = puts(api)[-1]
    assert sent["wall"] == "warm-grey" and sent["label"]["posters"] is False and sent["art_full"] == "approved" and sent["shadow_box"] is True
    assert api.house["wall"] == "warm-grey"


def test_a_picked_colour_is_sent_as_a_hex_and_mat_goes_back(show):
    page, api = show()
    page.click("button:text-is('Pick a colour')")
    page.fill("input[type=color]", "#336699")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    assert puts(api)[-1]["frame_colour"] == "#336699"
    assert "--m: #336699" in page.get_attribute(".fr", "style")
    page.click("button:text-is('From the picture (mat colour)')")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.querySelector('input[type=color]') === null")
    assert api.house["frame_colour"] == "mat"


def test_a_display_gets_its_own_settings_when_saved_and_says_so(show):
    page, api = show()
    page.select_option("#ad", "1")
    page.wait_for_function("document.querySelector('#ad').value === '1'")
    page.uncheck("text=Shadow box (the picture set back)")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Saved")
    assert ("PUT", "/displays/1/art-settings") in [(m, t) for m, t, _ in api.seen] and api.own[1]["shadow_box"] is False
    assert api.house["shadow_box"] is True
    assert page.locator("#ad option").all_inner_texts() == ["All displays (shared)", "Hallway · own", "Living room · shared"]


def test_the_preview_follows_the_wall_the_art_100_choice_and_the_label_switch(show):
    page, _ = show()
    assert page.get_attribute("#preview-screen", "data-wall") == "approved" and page.locator("#preview-label").count() == 1
    page.click("button:text-is('Hang framed on the white wall')")
    page.click("button:text-is('White')")
    assert page.get_attribute("#preview-screen", "data-wall") == "white"
    page.uncheck("text=Drawings")
    page.click("button:text-is('Drawing')")
    assert page.locator("#preview-label").count() == 0
    page.click("button:text-is('Poster')")
    assert page.locator("#preview-label").count() == 1


def test_a_refusal_shows_the_servers_sentence_and_keeps_the_choices(show):
    page, api = show()
    api.refuse = "frame is one of solid"
    page.click("button:text-is('Warm grey')")
    page.click("button:text-is('Save')")
    page.wait_for_selector("p.error")
    assert "frame is one of solid" in page.inner_text("p.error") and pressed(page, "Wall colour") == ["Warm grey"]


def test_family_reads_and_has_no_save(show):
    page, _ = show(can_edit=False)
    assert page.locator("button:text-is('Save')").count() == 0 and page.locator("button:text-is('Warm grey')").is_disabled()
    assert page.locator("input[type=checkbox]").first.is_disabled()


def test_the_page_says_so_when_the_server_cannot_be_reached(browser, server):
    page = browser.new_page()
    page.route(re.compile(r".*/api/v1/.*"), lambda route: route.abort())
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {ArtSettings} = await import('/art-settings.js');
        render(html`<${ArtSettings} token="tok" canEdit=${true} />`, document.getElementById('root'));
    }""")
    page.wait_for_selector("p.error")
    assert "Cannot reach the server" in page.inner_text("p.error") and page.locator("button:text-is('Try again')").count() == 1
    page.close()


def test_switching_display_waits_for_its_answer_and_a_failed_load_cannot_be_saved(show):
    page, api = show()
    page.click("button:text-is('Warm grey')")
    held = []
    page.unroute(re.compile(r".*/api/v1/.*"))
    page.route(re.compile(r".*/api/v1/.*"), lambda route: held.append(route) if "displays/2/art-settings" in route.request.url and route.request.method == "GET" and not held else api.handle(route))
    page.select_option("#ad", "2")
    page.wait_for_function("document.querySelector('#ad').value === '2'")
    assert page.locator("button:text-is('Save')").is_disabled() and page.locator("button:text-is('Warm grey')").is_disabled()
    page.wait_for_function("document.querySelector('#ad').value === '2'")
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    held[0].fulfill(status=500, content_type="application/json", body=json.dumps({"detail": "broken"}))
    page.wait_for_selector("p.error")
    assert page.locator("button:text-is('Save')").is_disabled() and page.locator("button:text-is('Try again')").count() == 1
    assert puts(api) == []


def test_cancel_does_not_bring_a_cancelled_colour_back(show):
    page, _ = show()
    page.click("button:text-is('Pick a colour')")
    page.fill("input[type=color]", "#ff0000")
    page.click("button:text-is('Cancel')")
    page.click("button:text-is('Pick a colour')")
    assert page.input_value("input[type=color]") == "#8b5a2b"


def test_the_line_under_the_list_says_whose_settings_these_are(show):
    page, _ = show()
    assert "Every display without its own settings uses these." in page.inner_text("body") and page.locator(".note").count() == 0
    page.select_option("#ad", "2")
    page.wait_for_selector(".note")
    text = page.inner_text(".note")
    assert "Living room uses the shared settings" in text and "Saving here gives it its own." in text
    page.uncheck("text=Posters")
    page.click("button:text-is('Save')")
    page.wait_for_selector("text=Living room has its own settings")
    assert "Changes to the shared settings do not reach it." in page.inner_text(".note")


def test_a_display_goes_back_to_the_shared_settings_after_the_question(show):
    page, api = show()
    api.own[1] = {**defaults(), "wall": "warm-grey"}
    page.select_option("#ad", "1")
    page.wait_for_selector("text=Hallway has its own settings")
    assert pressed(page, "Wall colour") == ["Warm grey"]
    page.click("button:text-is('Use the shared settings')")
    assert "Use the shared settings for Hallway?" in page.inner_text(".note") and "This deletes its own settings." in page.inner_text(".note")
    page.click("button:text-is('Keep its own settings')")
    assert puts(api) == [] and page.locator("text=Hallway has its own settings").count() == 1
    page.click("button:text-is('Use the shared settings')")
    page.click(".note button:text-is('Use the shared settings')")
    page.wait_for_selector("text=Hallway uses the shared settings")
    assert ("PUT", "/displays/1/art-settings", None) in api.seen and 1 not in api.own
    assert pressed(page, "Wall colour") == ["Slot colour"]


def test_family_sees_the_notes_without_the_button_or_the_save_hint(show):
    page, api = show(can_edit=False)
    api.own[1] = defaults()
    page.select_option("#ad", "1")
    page.wait_for_selector("text=Hallway has its own settings")
    assert page.locator("button:text-is('Use the shared settings')").count() == 0
    page.select_option("#ad", "2")
    page.wait_for_selector("text=Living room uses the shared settings")
    assert "Saving here" not in page.inner_text(".note")


def test_saved_has_the_done_icon(show):
    page, _ = show()
    page.click("button:text-is('Warm grey')")
    page.click("button:text-is('Save')")
    page.wait_for_selector(".done svg")
    assert "Saved" in page.inner_text(".done")


def test_the_app_hands_the_display_named_in_the_address_to_both_screens():
    app = (ROOT / "web/app.js").read_text()
    assert "first=${/^\\d{1,10}$/.test(third) ? third : ''}" in app and app.count("first=${") == 2 and app.count("key=${third}") == 2  # the address changes the screen's display
    assert "useState(first)" in (ROOT / "web/art-settings.js").read_text() and "useState(first)" in (ROOT / "web/selection.js").read_text()


def test_a_display_the_address_names_that_cannot_be_read_gives_the_shared_view_and_the_address(browser, server):
    page = browser.new_page(viewport={"width": 1440, "height": 1200})
    api = Api()
    page.route(re.compile(r".*/api/v1/.*"), api.handle)
    page.route(re.compile(r".*/api/v1/displays/7/art-settings"), lambda route: route.fulfill(status=404, content_type="application/json", body='{"detail": "No such display."}'))
    page.goto(f"{server}/vendor/README.md#/look/art-settings/7")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {ArtSettings} = await import('/art-settings.js');
        render(html`<${ArtSettings} token="tok" canEdit=${true} first="7" />`, document.getElementById('root'));
    }""")
    page.wait_for_function("location.hash === '#/look/art-settings'")
    page.wait_for_selector("#ad")
    assert page.eval_on_selector("#ad", "select => select.value") == ""
    page.close()
