"""Displays in the admin app (#9 slice 5, AD04 and AD11 to AD14): the list with each state and reason, now and the log,
Try now, adding and pairing, the web screen's address shown once, the family's read-only view. Structure checks run
everywhere; the browser checks run web/displays.js in Chromium against stubbed routes and are skipped where no browser
runs (CI)."""
import functools
import http.server
import json
import re
import threading
from datetime import date
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
TODAY = date.today().isoformat()
PAGE = (ROOT / "web/displays.js").read_text()
TYPES = [
    {"id": "frame-2022", "name": "Samsung The Frame (2022)", "capabilities": {"sizes": ["3840x2160"], "delivery": "push"}, "pairing": True},
    {"id": "web", "name": "Web screen", "capabilities": {"sizes": ["800x480", "1920x1080"], "delivery": "pull"}, "pairing": False},
]


def status(id, name, **extra):
    base = {"id": id, "name": name, "shown": "art", "since": "2026-12-01T06:00:00+01:00", "checked_at": "2026-12-01T07:42:00+01:00",
            "last_answer": "2026-12-01T07:42:00+01:00", "stale": False, "mismatch": False, "screen_expected": "art", "picture": None, "reason": None}
    return {**base, **extra}


def detail(id, name, adapter="frame-2022", address="192.0.2.60", resolution="3840x2160"):
    return {"id": id, "name": name, "adapter": adapter, "model": adapter, "address": address, "resolution": resolution, "retired_at": None, "plan": None, "quiet_hours": None, "kinds": ["artwork", "drawing", "photo", "poster"]}


def rows(plan=None):
    return {
        "status": [status(1, "Hallway"), status(2, "Kitchen", shown="no-answer", since="2026-12-01T07:15:00+01:00", last_answer=None, screen_expected=None),
                   status(3, "Kitchen tablet", shown="never", since=None, checked_at=None, last_answer=None)],
        "detail": {1: {**detail(1, "Hallway"), "plan": plan}, 2: detail(2, "Kitchen", address="192.0.2.61"), 3: detail(3, "Kitchen tablet", "web", None, "1920x1080")},
    }


def test_the_page_keeps_no_token_and_calls_only_the_display_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE, "a screen address is shown once, never kept"
    assert set(re.findall(r"api\(token, [`']([^`'$?]*)", PAGE)) == {"/displays", "/display-types", "/displays/", "/quiet-hours", "/refresh", "/selection/rules", "/selection/check"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './displays.js'" in app and "page.id === 'displays'" in app
    assert "'/displays.js'" in (ROOT / "web/sw.js").read_text()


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
    """Stubbed /api/v1/displays."""
    def __init__(self, data):
        self.data, self.seen, self.refuse, self.pair = data, [], None, ["idle"]
        self.refuse_delete = self.fail = self.fail_put = False
        self.held, self.picture = None, None

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    house = "22:00-06:00"
    house_rate = 24
    own_rules = {2: True}  # display ids with rules of their own
    none_left = 0  # days of the next 7 the check says no picture fits
    check_fails = False

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        method = request.method
        sent = json.loads(request.post_data) if request.headers.get("content-type") == "application/json" and request.post_data else None
        self.seen.append((method, tail, sent))
        if tail == "/plans/main":
            return self.reply(route, {"screens": {"art": {"kind": "art-mode", "title": "Art Mode"}, "school-morning": {"kind": "screen", "title": "School morning"},
                                                  "evening": {"kind": "screen", "title": "Evening"}}})
        if tail.startswith("/displays/1/show/picture"):
            self.picture = (request.headers.get("content-type"), request.post_data_buffer, tail)
            self.held = {"until": f"{TODAY}T17:30:00", "kind": "picture"}
            return self.reply(route, {"queued": True, "hold_until": f"{TODAY}T17:30:00"}, 202)
        if tail == "/quiet-hours":
            return self.reply(route, {"quiet_hours": self.house})
        if tail == "/refresh":
            return self.reply(route, {"refresh": self.house_rate})
        if tail.startswith("/selection/rules?display="):
            return self.reply(route, {"rules": [], "never": [], "own": int(tail.rsplit("=", 1)[1]) in self.own_rules})
        if tail.startswith("/selection/check?"):
            if self.check_fails:
                return self.reply(route, {"detail": "The art selection could not be read"}, 503)
            return self.reply(route, {"days": [{"date": f"2026-12-{15 + n}", "slot": "Evening", "pictures": 0 if n < self.none_left else 5,
                                                "none_left": {"reason": "kind_limit", "words": ["snow"]} if n < self.none_left else None} for n in range(7)], "sample": False})
        if tail == "/display-types":
            return self.reply(route, {"display_types": TYPES})
        if tail == "/displays" and method == "GET":
            return self.reply(route, {"displays": self.data["status"]})
        if tail == "/displays" and method == "POST":
            if self.refuse:
                return self.reply(route, {"detail": "A retired display has that name."}, self.refuse)
            id = len(self.data["status"]) + 1
            made = detail(id, sent["name"], sent["adapter"], sent.get("address"), sent["resolution"])
            self.data["status"].append(status(id, sent["name"], shown="never", since=None, checked_at=None, last_answer=None))
            self.data["detail"][id] = made
            return self.reply(route, {**made, **({"token": "wb_TEST-NOT-A-TOKEN"} if sent["adapter"] == "web" else {})}, 201)
        match = re.match(r"/displays/(\d+)(/\w+)?", tail)
        id, part = int(match.group(1)), match.group(2)
        if part is None and method == "GET":
            return self.reply(route, self.data["detail"][id])
        if part is None and method == "PUT" and self.fail_put:
            return self.reply(route, {"detail": "A display has that name."}, 409)
        if part is None and method == "PUT":
            self.data["detail"][id].update(sent)
            self.data["status"][id - 1]["name"] = sent["name"]
            return self.reply(route, self.data["detail"][id])
        if part is None and method == "DELETE" and self.refuse_delete:
            return self.reply(route, {"detail": "That display cannot be removed now."}, 409)
        if part is None and method == "DELETE":
            self.data["status"] = [row for row in self.data["status"] if row["id"] != id]
            return self.reply(route, self.data["detail"][id])
        if part == "/show":
            self.held = None if method == "DELETE" else {"until": f"{TODAY}T17:30:00", "kind": "screen"}
            return self.reply(route, {"queued": True, "hold_until": f"{TODAY}T17:30:00"}, 202)
        if part == "/now":
            return self.reply(route, {**self.data["status"][id - 1], "slot": "Early", "day_type": "School day", "slot_start": "2026-12-01T06:00:00+01:00", "reason": None,
                                      "hold": self.held, "hold_options": {"slot_end": f"{TODAY}T17:30:00", "tonight": f"{TODAY}T22:00:00"}})
        if part == "/log":
            count = 5 if "limit=5" in tail else 7
            return self.reply(route, {"rows": [{"id": 100 - i, "at": f"2026-12-01T07:{40 - i:02d}:00+01:00", "action": "check", "reason": f"Event {i}", "help": None} for i in range(count)], "next": None})
        if part == "/check":
            return self.reply(route, {"queued": True}, 202)
        if part == "/token":
            return self.reply(route, {"token": "wb_NEW-NOT-A-TOKEN"})
        if part == "/pair" and method == "POST" and self.fail:
            return self.reply(route, {"state": "running", "step": 0, "steps": 3, "error": None}, 202)
        if part == "/pair" and self.fail:
            return self.reply(route, {"state": "failed", "step": 1, "steps": 3, "error": "The TV said no."})
        if part == "/pair" and method == "POST":
            self.pair = ["running", "running", "done"]
            return self.reply(route, {"state": "running", "step": 0, "steps": 3, "error": None}, 202)
        if part == "/pair":
            state = self.pair.pop(0) if len(self.pair) > 1 else self.pair[0]
            return self.reply(route, {"state": state, "step": 3 if state == "done" else 1, "steps": 3, "error": None})
        route.fulfill(status=404, body="{}")


@pytest.fixture
def show(browser, server):
    pages = []

    def make(data=None, can_edit=True, width=1280, setup=None):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = Api(data if data is not None else rows())
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Displays} = await import('/displays.js');
            render(html`<${Displays} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_list_gives_each_state_and_the_reason(show):
    page, _ = show()
    page.wait_for_selector(".dl")
    text = page.inner_text("aside")
    assert "The Frame · Art Mode · answered" in text
    assert "Not reachable since" in text and "Is the TV on and on the network?" in text
    assert "Web screen · not checked in yet" in text
    assert page.locator(".dl[aria-current=true] b").inner_text() == "Hallway"
    assert "answered" in page.inner_text(".tvstate")


def test_a_display_never_checked_says_so_instead_of_an_empty_bar(show):
    page, _ = show()
    page.click(".dl:has-text('Kitchen tablet')")
    page.wait_for_selector("text=Not checked yet")


def test_a_display_shows_now_and_its_log_and_the_whole_log_on_request(show):
    page, api = show()
    page.wait_for_selector("table.t")
    assert "Slot Early, School day" in page.inner_text(".tvstate")
    assert page.locator("table.t tr").count() == 5 and page.locator("h2", has_text="Connection").count() == 1
    page.click("text=Show the whole log")
    page.wait_for_function("document.querySelectorAll('table.t tr').length === 7")
    assert any("limit=100" in seen[1] for seen in api.seen)


def test_an_unreachable_display_says_since_when_and_try_now_asks_the_engine(show):
    page, api = show()
    page.click(".dl:has-text('Kitchen')")
    page.wait_for_selector(".note.err")
    assert "Not reachable since" in page.inner_text(".note.err") and "tries again every minute" in page.inner_text(".note.err")
    page.click(".note.err >> text=Try now")
    page.wait_for_selector("text=Asked.")
    assert ("POST", "/displays/2/check", None) in api.seen


def test_the_family_sees_the_displays_and_may_only_try_now(show):
    page, api = show(can_edit=False)
    page.click(".dl:has-text('Kitchen')")
    page.wait_for_selector(".note.err")
    assert page.locator("text=Add a display").count() == 0 and page.locator("text=Connection").count() == 0
    assert "An Admin changes them" in page.inner_text(".disp section")
    assert not [seen for seen in api.seen if re.match(r"/displays/\d+$", seen[1])], "the family does not read the admin's view"
    page.click(".note.err >> text=Try now")
    page.wait_for_selector("text=Asked.")


def test_no_display_yet_is_a_panel_with_the_one_next_step(show):
    page, _ = show({"status": [], "detail": {}})
    page.wait_for_selector(".panel.empty")
    assert "No display yet" in page.inner_text(".panel") and page.locator(".panel .btn.pri", has_text="Add a display").count() == 1
    page2, _ = show({"status": [], "detail": {}}, can_edit=False)
    page2.wait_for_selector(".panel.empty")
    assert page2.locator("text=Add a display").count() == 0


def test_adding_a_tv_needs_an_address_and_then_offers_pairing(show):
    page, api = show()
    page.click("text=Add a display")
    page.fill("#dn", "Bedroom")
    page.select_option("#dk", "frame-2022")
    assert page.locator("button[type=submit]").is_disabled(), "a TV needs its address"
    page.fill("#di", "192.0.2.62")
    page.click("button[type=submit]")
    page.wait_for_selector(".steps")
    assert ("POST", "/displays", {"name": "Bedroom", "adapter": "frame-2022", "resolution": "3840x2160", "address": "192.0.2.62"}) in api.seen
    assert page.locator(".dl[aria-current=true] b").inner_text() == "Bedroom"


def test_pairing_moves_through_the_steps_and_ends_done(show):
    page, api = show()
    page.wait_for_selector(".steps")
    page.click(".steps button")
    page.wait_for_selector("text=Waiting")
    assert ("POST", "/displays/1/pair", None) in api.seen
    page.wait_for_selector("text=Its token is kept on the host", timeout=15000)
    assert page.locator(".steps .done").count() == 3


def test_a_web_screen_shows_its_address_once_with_its_own_token(show):
    page, api = show()
    page.click("text=Add a display")
    page.fill("#dn", "Tablet two")
    page.select_option("#dk", "web")
    assert page.locator("#di").count() == 0, "a web screen has no network address"
    page.click("button[type=submit]")
    page.wait_for_selector(".note.once")
    assert "/api/v1/displays/4/screen?token=wb_TEST-NOT-A-TOKEN" in page.inner_text(".tok code")
    sent = next(seen for seen in api.seen if seen[0] == "POST" and seen[1] == "/displays")[2]
    assert "address" not in sent
    page.click(".dl:has-text('Kitchen tablet')")
    page.click("text=Make a new address")
    page.wait_for_selector("text=wb_NEW-NOT-A-TOKEN")


def test_removing_is_two_steps_and_a_refusal_is_shown(show):
    page, api = show()
    page.wait_for_selector("text=Remove this display")
    page.click("text=Remove this display")
    assert not [seen for seen in api.seen if seen[0] == "DELETE"]
    page.click("text=Yes, remove")
    page.wait_for_function("document.querySelectorAll('.dl').length === 2")
    assert ("DELETE", "/displays/1", None) in api.seen


def test_a_refused_remove_shows_the_servers_sentence_and_keeps_the_display(show):
    page, api = show()
    page.wait_for_selector("text=Remove this display")
    api.refuse_delete = True
    page.click("text=Remove this display")
    page.click("text=Yes, remove")
    page.wait_for_selector(".error")
    assert "cannot be removed" in page.inner_text(".error") and page.locator(".dl").count() == 3


def test_a_failed_pairing_says_why_and_offers_pairing_again(show):
    page, api = show()
    page.wait_for_selector(".steps")
    api.pair = ["failed"]
    api.fail = True
    page.click(".steps button")
    page.wait_for_selector("text=TV said no", timeout=10000)
    assert page.locator(".steps button, .row >> text=Pair again").count() >= 1


def test_a_refused_add_shows_the_servers_sentence(show):
    page, api = show()
    api.refuse = 409
    page.click("text=Add a display")
    page.fill("#dn", "Hallway old")
    page.select_option("#dk", "web")
    page.click("button[type=submit]")
    page.wait_for_selector(".error")
    assert "retired display has that name" in page.inner_text(".error")


def test_saving_a_display_says_saved_until_the_next_edit_and_the_new_name_keeps_it(show):
    page, api = show()
    page.click(".dl:has-text('Kitchen tablet')")
    page.wait_for_selector("#dn")
    assert page.locator("text=Saved").count() == 0
    page.fill("#dn", "Kitchen tablet 2")
    page.click("button[type=submit]")
    page.wait_for_selector("[role=status]:has-text('Saved')")
    assert ("PUT", "/displays/3", {"name": "Kitchen tablet 2", "resolution": "1920x1080"}) in api.seen
    page.fill("#dn", "Kitchen tablet 3")
    assert page.locator("text=Saved").count() == 0
    page.fill("#dn", "Kitchen tablet 2")
    page.click("button[type=submit]")
    page.wait_for_selector("[role=status]:has-text('Saved')")  # the same name again: nothing changed, it still says so


def test_a_refused_save_shows_the_servers_sentence_and_no_saved(show):
    page, api = show()
    api.fail_put = True
    page.click(".dl:has-text('Kitchen tablet')")
    page.fill("#dn", "Hallway")
    page.click("button[type=submit]")
    page.wait_for_selector("[role=alert]:has-text('A display has that name.')")
    assert page.locator("text=Saved").count() == 0


def test_a_display_follows_the_house_window_until_it_gets_its_own(show):
    page, api = show()
    page.wait_for_selector("text=The house window is 22:00 to 06:00")
    assert page.get_attribute("[aria-label='Quiet hours'] >> text=House window", "aria-pressed") == "true"
    assert page.locator("#dqs").count() == 0
    assert "The house window is 22:00 to 06:00 (Settings). An own window replaces it for Hallway." in page.inner_text(".disp section")
    page.click("text=Own window")
    page.fill("#dqs", "21:30")
    page.fill("#dqe", "07:00")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hallway", "resolution": "3840x2160", "quiet_hours": "21:30-07:00"}]
    assert api.data["detail"][1]["quiet_hours"] == "21:30-07:00"


def test_going_back_to_the_house_window_clears_the_own_one(show):
    def own(data):
        data["detail"][1]["quiet_hours"] = "21:30-07:00"
    data = rows()
    own(data)
    page, api = show(data)
    page.wait_for_selector("#dqs")
    assert page.input_value("#dqs") == "21:30"
    page.click("text=House window")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hallway", "resolution": "3840x2160", "quiet_hours": None}]


def test_an_own_window_needs_two_different_times(show):
    page, api = show()
    page.click("text=Own window")
    assert page.locator("button.btn.pri").is_disabled()
    page.fill("#dqs", "22:00")
    page.fill("#dqe", "22:00")
    assert page.inner_text("#dqerr") == "From and To must differ." and page.locator("button.btn.pri").is_disabled()
    assert not [s for s in api.seen if s[0] == "PUT"]


def test_unchanged_quiet_hours_are_not_sent_with_a_rename(show):
    page, api = show()
    page.fill("#dn", "Hall")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hall", "resolution": "3840x2160"}]


def test_family_sees_no_quiet_hours_form(show):
    page, api = show(can_edit=False)
    assert page.locator("#dqs").count() == 0 and "Quiet hours" not in page.inner_text(".ad-main")


def test_show_now_sends_a_screen_of_the_plan_and_the_hold_can_be_ended(show):
    page, api = show(rows("main"))
    page.wait_for_selector("#ps option >> nth=1", state="attached")
    page.wait_for_selector("#pl option >> nth=4", state="attached")
    options = page.locator("#ps option").all_inner_texts()
    assert options == ["School morning", "Evening"]  # screens only, no Art Mode
    assert page.locator("#pl option").all_inner_texts() == ["Until this slot ends (17:30)", "30 minutes", "1 hour", "2 hours", "Until tonight (22:00)"]
    page.select_option("#ps", "evening")
    page.select_option("#pl", "60")
    page.click("button.btn:text-is('Show now')")
    page.wait_for_selector("text=Held until 17:30")
    assert ("POST", "/displays/1/show", {"screen": "evening", "hold": 60}) in api.seen
    assert "Quiet hours do not end a hold." in page.inner_text(".note")
    page.click("text=End hold")
    page.wait_for_selector("#ps")
    assert ("DELETE", "/displays/1/show", None) in api.seen


def test_show_now_until_the_slot_ends_sends_no_hold_and_tonight_sends_the_word(show):
    page, api = show(rows("main"))
    page.wait_for_selector("#ps option >> nth=1", state="attached")
    page.click("button.btn:text-is('Show now')")
    page.wait_for_selector("text=Held until")
    assert ("POST", "/displays/1/show", {"screen": "school-morning"}) in api.seen
    page.click("text=Show something else")
    page.select_option("#pl", "tonight")
    page.click("button.btn:text-is('Show now')")
    page.wait_for_function("document.querySelector('.note')")
    assert ("POST", "/displays/1/show", {"screen": "school-morning", "hold": "tonight"}) in api.seen


@pytest.mark.parametrize("card, sentence", [
    ({"title": "Evening Snow at Kambara"}, "The display shows the picture Evening Snow at Kambara. The plan follows after it."),
    ({"title": None}, "The display shows a picture from the vault. The plan follows after it.")])
def test_a_held_vault_picture_is_named_not_called_the_picture_you_sent(show, card, sentence):
    """#361, frame 83."""
    page, api = show(rows("main"))
    api.held = {"until": f"{TODAY}T17:30:00", "kind": "picture", "card": card}
    page.reload()
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {Displays} = await import('/displays.js');
        render(html`<${Displays} token="tok" canEdit=${true} />`, document.getElementById('root'));
    }""")
    page.wait_for_selector("text=Held until 17:30")
    text = page.inner_text(".note")
    assert sentence in text and "you sent" not in text and "Quiet hours do not end a hold." in text


def test_show_now_sends_a_chosen_picture_whole_and_refuses_other_kinds_before_sending(show, tmp_path):
    page, api = show(rows("main"))
    page.wait_for_selector("#ps")
    page.click("button:text-is('Your picture')")
    heic = tmp_path / "garden-party.heic"
    heic.write_bytes(b"x")
    page.set_input_files("#pf-file", str(heic))
    page.wait_for_selector("#perr")
    assert "Only JPEG and PNG. Convert it first, then choose it again." in page.inner_text("#perr")
    assert page.locator("button.btn:text-is('Show now')").is_disabled() and api.picture is None
    jpg = tmp_path / "garden-party.jpg"
    jpg.write_bytes(b"\xff\xd8jpeg")
    page.set_input_files("#pf-file", str(jpg))
    page.wait_for_selector("text=garden-party.jpg")
    page.select_option("#pl", "30")
    page.click("button.btn:text-is('Show now')")
    page.wait_for_selector("text=Held until 17:30")
    assert api.picture[0] == "image/jpeg" and api.picture[1] == b"\xff\xd8jpeg" and api.picture[2].endswith("?hold=30")
    assert "The display shows the picture you sent." in page.inner_text(".note")


def test_the_family_has_no_show_now(show):
    page, _ = show(rows("main"), can_edit=False)
    page.wait_for_selector("text=Try now")
    assert page.locator("text=Show now").count() == 0


def test_a_refused_picture_shows_the_servers_sentence_and_the_form_stays(show, tmp_path):
    page, api = show(rows("main"))
    page.wait_for_selector("#ps option >> nth=1", state="attached")
    page.click("button:text-is('Your picture')")
    jpg = tmp_path / "a.jpg"
    jpg.write_bytes(b"\xff\xd8jpeg")
    page.route(re.compile(r".*/show/picture.*"), lambda route: route.fulfill(
        status=409, content_type="application/json", body=json.dumps({"detail": {"message": "This display has no plan."}})))
    page.set_input_files("#pf-file", str(jpg))
    page.click("button.btn:text-is('Show now')")
    page.wait_for_selector("text=This display has no plan.")
    assert page.locator("button.btn:text-is('Show now')").is_enabled()


def test_a_display_that_does_not_answer_still_offers_show_now_and_end_hold(show):
    data = rows("main")
    data["status"][0] = status(1, "Hallway", shown="no-answer", last_answer=None, screen_expected=None)
    page, api = show(data)
    page.wait_for_selector("#ps option >> nth=1", state="attached")
    page.click("button.btn:text-is('Show now')")
    page.wait_for_selector("text=End hold")
