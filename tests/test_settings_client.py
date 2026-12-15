"""Settings in the admin app (#7 slice 6, AD18, AD20, AD21): secrets written once and never read back, the Home Assistant
and AI connections, and the Family view with names and states only. Structure checks run everywhere; the browser checks
run web/settings.js in Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import functools
from datetime import datetime
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/settings.js").read_text()
SECRET_VALUE = "TEST-VALUE-not-a-secret"


def test_the_page_keeps_no_value_and_calls_only_its_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE, "a typed value is sent, never kept"
    assert set(re.findall(r"api\(token, [`']/([a-z]+)", PAGE)) == {"secrets", "connections", "quiet", "refresh"}
    assert 'type="password"' in PAGE and 'autocomplete="new-password"' in PAGE


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './settings.js'" in app and "<${Settings} token=${token} canEdit=${role === 'admin'}>" in app
    assert "'/settings.js'" in (ROOT / "web/sw.js").read_text()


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


NOW = datetime.now().astimezone().replace(hour=7, minute=40, second=0, microsecond=0).isoformat()  # today 07:40 in the clock the browser uses


class Api:
    def __init__(self):
        self.seen = []
        self.secrets = [
            {"name": "HA_LONG_LIVED_TOKEN", "state": "set", "used_by": [{"plugin": "Home Assistant", "stopped": False}]},
            {"name": "AI_API_KEY", "state": "set", "used_by": [{"plugin": "AI for tagging", "stopped": False}]},
            {"name": "FRAME_HALLWAY_TOKEN", "state": "pairing", "used_by": [{"plugin": "Display Hallway", "stopped": False}]},
            {"name": "TELEGRAM_BOT_TOKEN", "state": "missing", "used_by": [{"plugin": "Notices", "stopped": True}]},
        ]
        self.ha = {"url": "http://192.0.2.10:8123", "token": "set", "last_test": {"at": NOW, "ok": True, "version": "2026.12.1", "error": None}}
        self.ai = {"provider": "anthropic", "model": "claude-sonnet-5-5", "base_url": None, "key": "set",
                   "last_test": {"at": NOW, "ok": True, "model_listed": True, "error": None},
                   "limits": {"cap_eur": 5.0, "price_in_eur": 2.0, "price_out_eur": 10.0}, "estimate_per_picture_eur": 0.007,
                   "spent": {"month": "2026-12", "eur": 1.84, "pictures": 263}}
        self.quiet = {"quiet_hours": "22:00-06:00"}
        self.rate = {"refresh": 24}
        self.fail = {}

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        if tail in self.fail and request.method != "GET":
            return route.fulfill(status=self.fail[tail], content_type="application/json", body=json.dumps({"detail": "The store cannot be written."}))
        if tail in self.fail:
            return route.fulfill(status=self.fail[tail], content_type="application/json", body=json.dumps({"detail": "Admins only."}))
        answer = None
        if tail == "/secrets":
            answer = {"secrets": self.secrets}
        elif tail.startswith("/secrets/") and request.method == "PUT":
            found = next((s for s in self.secrets if tail.endswith("/" + s["name"])), None)
            if found is None:  # a new PLUGIN_ secret (#25): the route makes it
                found = {"name": tail.split("/")[-1], "state": "set", "used_by": []}
                self.secrets.append(found)
            found["state"] = "set"
            answer = found
        elif tail == "/connections/ha":
            if request.method == "PUT":
                self.ha.update(body, last_test=None)
            answer = self.ha
        elif tail == "/connections/ai":
            if request.method == "PUT":
                self.ai.update(body, last_test=None)
            answer = self.ai
        elif tail == "/connections/ai/limits":
            self.ai["limits"].update({k: (5.0 if v is None and k == "cap_eur" else v) for k, v in body.items()})
            answer = self.ai
        elif tail == "/quiet-hours":
            if request.method == "PUT":
                self.quiet = {"quiet_hours": body["quiet_hours"]}
            answer = self.quiet
        elif tail == "/refresh":
            if request.method == "PUT":
                self.rate = {"refresh": body["refresh"]}
            answer = self.rate
        elif tail == "/connections/ha/test":
            answer = {"at": NOW, "ok": False, "version": None, "error": "Offline"}
        elif tail == "/connections/ai/test":
            answer = {"at": NOW, "ok": False, "model_listed": None, "error": "NotAllowed"}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(answer))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, setup=None):
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        pages.append(page)
        api = Api()
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/(secrets|connections|quiet-hours|refresh).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Settings} = await import('/settings.js');
            render(html`<${Settings} token="tok" canEdit=${canEdit}><p id="extra">Appearance</p><//>`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        page.wait_for_selector("table.t, .error")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_secrets_name_their_users_and_states_and_the_theme_stays(show):
    page, _ = show()
    rows = [r.replace("\n", " ") for r in page.locator("table.t tr").all_inner_texts()]
    assert any("AI_API_KEY" in r and "AI for tagging" in r and "Set" in r for r in rows)
    assert any("FRAME_HALLWAY_TOKEN" in r and "Set by pairing" in r and "On Displays" in r for r in rows)
    assert any("TELEGRAM_BOT_TOKEN" in r and "Notices: stopped" in r and "Missing" in r and "Set value" in r for r in rows)
    assert page.locator("#extra").count() == 1


def test_a_value_is_typed_once_sent_and_dropped(show):
    page, api = show()
    page.click("button[aria-label='Set value of TELEGRAM_BOT_TOKEN']")
    page.fill("#sv", SECRET_VALUE)
    assert page.get_attribute("#sv", "type") == "password"
    page.click("text=Save >> nth=0")
    page.wait_for_function("document.querySelector('#sv') === null")
    puts = [seen for seen in api.seen if seen[0] == "PUT"]
    assert puts == [("PUT", "/secrets/TELEGRAM_BOT_TOKEN", {"value": SECRET_VALUE})]
    assert SECRET_VALUE not in page.content() and SECRET_VALUE not in page.evaluate("JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])")
    assert "TELEGRAM_BOT_TOKEN" in page.inner_text("table.t") and page.locator("button[aria-label='Set value of TELEGRAM_BOT_TOKEN']").count() == 0


def test_cancel_drops_the_typed_value(show):
    page, api = show()
    page.click("button[aria-label='Replace AI_API_KEY']")
    page.fill("#sv", SECRET_VALUE)
    page.click("text=Cancel >> nth=0")
    assert page.locator("#sv").count() == 0 and not [s for s in api.seen if s[0] == "PUT"]
    page.click("button[aria-label='Replace AI_API_KEY']")
    assert page.input_value("#sv") == ""


def test_connected_lines_show_the_version_and_time(show):
    page, _ = show()
    text = page.inner_text(".ad-main")
    assert "Connected · Home Assistant 2026.12.1 · tested 07:40" in text and "Connected · tested 07:40" in text
    assert "Calendar" not in text and "Home Assistant" in page.inner_text("h3 + p")  # Uses it: the plug-in names of the token


def test_a_changed_address_is_saved_before_the_test_and_a_failure_is_named(show):
    page, api = show()
    page.fill("#ha", "http://192.0.2.99:8123")
    page.click("text=Test the connection >> nth=0")
    page.wait_for_selector(".note.err:has-text('Offline')")
    writes = [(m, t) for m, t, _ in api.seen if m != "GET"]
    assert writes == [("PUT", "/connections/ha"), ("POST", "/connections/ha/test")]  # saved first, then tested
    assert api.ha["url"] == "http://192.0.2.99:8123"
    assert "Offline: it does not answer" in page.inner_text(".note.err:has-text('Offline')")


def test_save_sends_only_what_changed(show):
    page, api = show()
    assert page.locator("button.btn.pri").is_disabled()
    page.click("[aria-labelledby=lProvider] >> text=OpenRouter")
    page.fill("#m", "anthropic/claude-sonnet-5.5")
    page.click("button.btn.pri")
    page.wait_for_function("!document.querySelector('button.btn.pri') || document.querySelector('button.btn.pri').disabled")
    writes = [(m, t, b) for m, t, b in api.seen if m == "PUT"]
    assert writes == [("PUT", "/connections/ai", {"provider": "openrouter", "model": "anthropic/claude-sonnet-5.5"})]


def test_a_server_address_left_over_from_another_provider_is_not_sent_for_anthropic(show):
    def configured(api):
        api.ai.update(provider="openrouter", model="x/y", base_url="http://proxy.example")
    page, api = show(setup=configured)
    page.click("[aria-labelledby=lProvider] >> text=Anthropic")
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"provider": "anthropic", "model": "claude-sonnet-5-5"}]


def test_a_failed_save_keeps_what_was_typed(show):
    page, api = show()
    api.fail["/secrets/AI_API_KEY"] = 503
    page.click("button[aria-label='Replace AI_API_KEY']")
    page.fill("#sv", SECRET_VALUE)
    page.click("text=Save >> nth=0")
    page.wait_for_selector(".error")
    assert page.input_value("#sv") == SECRET_VALUE


def test_cancel_returns_the_fields(show):
    page, _ = show()
    page.fill("#ha", "http://elsewhere")
    page.click("text=Cancel >> nth=-1")
    assert page.input_value("#ha") == "http://192.0.2.10:8123"


def test_a_refusal_shows_the_servers_sentence(show):
    page, api = show()
    api.fail["/secrets/AI_API_KEY"] = 503
    page.click("button[aria-label='Replace AI_API_KEY']")
    page.fill("#sv", SECRET_VALUE)
    page.click("text=Save >> nth=0")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == "The store cannot be written."


def test_family_sees_names_and_states_only(show):
    page, _ = show(can_edit=False)
    assert page.locator("button, input, select, textarea").count() == 0
    text = page.inner_text(".ad-main")
    assert "TELEGRAM_BOT_TOKEN" in text and "Missing" in text and "An Admin changes it" in text
    assert "Connected · 2026.12.1 · tested 07:40" in text and "Anthropic · Connected · tested 07:40" in text
    assert SECRET_VALUE not in page.content()


def test_a_failed_load_offers_try_again(show):
    def down(api):
        api.fail["/secrets"] = 503
    page, api = show(setup=down)
    assert "Admins only." in page.inner_text(".error")
    del api.fail["/secrets"]
    page.click("text=Try again")
    page.wait_for_selector("table.t")


def test_the_house_window_shows_in_two_time_fields(show):
    page, _ = show()
    assert page.input_value("#qs") == "22:00" and page.input_value("#qe") == "06:00"
    assert "A window can cross midnight" in page.inner_text(".ad-main") and page.locator("button.btn.pri").is_disabled()


def test_saving_a_changed_window_sends_it_once_with_the_other_changes(show):
    page, api = show()
    page.fill("#qs", "21:30")
    page.fill("#qe", "07:00")
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [(t, b) for m, t, b in api.seen if m == "PUT"] == [("/quiet-hours", {"quiet_hours": "21:30-07:00"})]
    assert page.input_value("#qs") == "21:30"


def test_both_fields_empty_remove_the_window(show):
    page, api = show()
    page.fill("#qs", "")
    page.fill("#qe", "")
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"quiet_hours": None}] and api.quiet == {"quiet_hours": None}


def test_equal_times_are_named_and_not_sent_and_one_empty_field_cannot_be_saved(show):
    page, api = show()
    page.fill("#qe", "22:00")
    assert page.inner_text("#qerr") == "From and To must differ." and page.get_attribute("#qs", "aria-invalid") == "true"
    assert page.locator("button.btn.pri").is_disabled()
    page.fill("#qe", "")
    assert page.locator("#qerr").count() == 0 and page.locator("button.btn.pri").is_disabled()
    assert not [s for s in api.seen if s[0] == "PUT"]


def test_cancel_returns_the_window(show):
    page, _ = show()
    page.fill("#qs", "20:00")
    page.click("text=Cancel >> nth=-1")
    assert page.input_value("#qs") == "22:00"


def test_family_sees_no_window_and_asks_for_none(show):
    page, api = show(can_edit=False)
    assert page.locator("#qs").count() == 0 and not [s for s in api.seen if "quiet" in s[1]]


def test_an_admin_page_waits_for_the_window_and_a_window_it_cannot_show_is_not_wiped(show):
    page, api = show(setup=lambda a: setattr(a, "quiet", {"quiet_hours": "9:00-17:00"}))
    assert page.input_value("#qs") == "" and page.locator("button.btn.pri").is_disabled()  # nothing to save: not a change
    assert not [s for s in api.seen if s[0] == "PUT"]


def test_save_works_for_the_house_window_with_no_model_gate_on_other_fields(show):
    page, api = show()
    page.click("[aria-labelledby=lProvider] >> text=On the device")  # the model field is now empty
    page.fill("#qs", "20:00")
    assert page.locator("button.btn.pri").is_disabled()  # the AI change itself still needs a model
    page.click("[aria-labelledby=lProvider] >> text=Anthropic")
    page.click("text=Cancel >> nth=-1")
    page.fill("#qs", "20:00")
    assert not page.locator("button.btn.pri").is_disabled()


def test_anthropic_shows_its_prices_the_cost_and_the_cap_and_save_sends_only_what_changed(show):
    page, api = show()
    assert page.input_value("#pi") == "2" and page.input_value("#po") == "10" and page.input_value("#cap") == "5"
    text = page.inner_text("body")
    assert "About 0.007 EUR a picture" in text and "Spent in December: 1.84 EUR of 5 EUR" in text and "on 263 pictures" in text
    assert "The prices of this model are missing" not in text
    page.fill("#po", "9,5")
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [(m, t, b) for m, t, b in api.seen if m == "PUT"] == [("PUT", "/connections/ai/limits", {"price_out_eur": 9.5})]


def test_missing_prices_are_named_and_a_value_that_is_not_a_number_blocks_save(show):
    page, api = show(setup=lambda a: a.ai["limits"].update(price_in_eur=None, price_out_eur=None))
    assert "The prices of this model are missing" in page.inner_text("body") and "About 0.007 EUR" not in page.inner_text("body")
    page.fill("#pi", "two")
    assert page.locator("button.btn.pri").is_disabled()
    page.fill("#pi", "2")
    page.fill("#po", "10")
    assert not page.locator("button.btn.pri").is_disabled()


def test_openrouter_and_the_device_ask_for_no_prices(show):
    page, api = show()
    page.click("[aria-labelledby=lProvider] >> text=OpenRouter")
    assert page.locator("#pi").count() == 0 and page.locator("#cap").count() == 1
    page.click("[aria-labelledby=lProvider] >> text=On the device")
    assert page.locator("#pi").count() == 0 and page.locator("#cap").count() == 0


def test_a_bad_value_in_a_hidden_field_does_not_block_save_and_is_not_sent(show):
    page, api = show()
    page.fill("#pi", "two")
    page.click("[aria-labelledby=lProvider] >> text=OpenRouter")
    page.fill("#m", "anthropic/claude-sonnet-5.5")
    assert not page.locator("button.btn.pri").is_disabled()
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [t for m, t, b in api.seen if m == "PUT"] == ["/connections/ai"]


def test_an_emptied_cap_goes_back_to_the_default(show):
    page, api = show(setup=lambda a: a.ai["limits"].update(cap_eur=12.0))
    page.fill("#cap", "")
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('#cap').value === '5'")
    assert [(m, t, b) for m, t, b in api.seen if m == "PUT"] == [("PUT", "/connections/ai/limits", {"cap_eur": None})]
    assert page.input_value("#cap") == "5"


# --- #418: the house's rate, frames 51 and 52 ------------------------------------------------------------------


def rate_buttons(page):
    return page.locator("[aria-label='Change the picture'] button")


def test_the_section_sits_under_quiet_hours_with_the_four_choices_and_once_a_day_chosen(show):
    page, _ = show()
    page.wait_for_selector("[aria-label='Change the picture']")
    assert [h.strip() for h in page.locator(".ad-main h2").all_inner_texts()].index("Change the picture") == [h.strip() for h in page.locator(".ad-main h2").all_inner_texts()].index("Quiet hours") + 1
    assert rate_buttons(page).all_inner_texts() == ["Every hour", "Every 3 hours", "Every 6 hours", "Once a day"]
    assert page.locator("[aria-label='Change the picture'] button[aria-pressed=true]").inner_text() == "Once a day"
    text = page.inner_text(".ad-main")
    assert "How often a display gets a new picture." in text and "A display can have its own rate, which replaces this one for that display. A Frame TV gets a new upload with each change." in text
    assert "House default" not in text and page.locator("button.btn.pri").is_disabled()


def test_a_new_rate_is_saved_with_the_page_s_save_button_and_cancel_puts_it_back(show):
    page, api = show()
    page.click("[aria-label='Change the picture'] >> text=Every 6 hours")
    page.click("button:text-is('Cancel')")
    assert page.locator("[aria-label='Change the picture'] button[aria-pressed=true]").inner_text() == "Once a day"
    page.click("[aria-label='Change the picture'] >> text=Every 6 hours")
    assert not page.locator("button.btn.pri").is_disabled()
    page.click("button.btn.pri")
    page.wait_for_function("document.querySelector('button.btn.pri').disabled")
    assert [(t, b) for m, t, b in api.seen if m == "PUT"] == [("/refresh", {"refresh": 6})]
    assert page.locator("[aria-label='Change the picture'] button[aria-pressed=true]").inner_text() == "Every 6 hours"


def test_family_reads_the_rate_and_cannot_change_it(show):
    page, api = show(can_edit=False, setup=lambda a: setattr(a, "rate", {"refresh": 3}))
    page.wait_for_selector("text=Change the picture")
    assert "Every 3 hours" in page.inner_text(".ad-main") and page.locator("[aria-label='Change the picture']").count() == 0 and page.locator("button, input, select, textarea").count() == 0


def test_the_section_is_left_out_when_the_rate_cannot_be_read(show):
    page, _ = show(setup=lambda a: a.fail.update({"/refresh": 500}))
    assert page.locator("[aria-label='Change the picture']").count() == 0 and page.input_value("#qs") == "22:00"


def test_a_window_and_a_rate_changed_together_are_both_saved_and_stay(show):
    page, api = show()
    page.fill("#qs", "21:30")
    page.click("[aria-label='Change the picture'] >> text=Every 6 hours")
    page.click("button.btn.pri")
    for _ in range(100):  # the save runs its calls one after the other: wait for the last one
        if len([1 for m, t, b in api.seen if m == "PUT"]) == 2:
            break
        page.wait_for_timeout(50)
    page.wait_for_timeout(300)
    assert [(t, b) for m, t, b in api.seen if m == "PUT"] == [("/refresh", {"refresh": 6}), ("/quiet-hours", {"quiet_hours": "21:30-06:00"})]
    assert page.locator("[aria-label='Change the picture'] button[aria-pressed=true]").inner_text() == "Every 6 hours"


def test_a_stored_rate_that_is_none_of_the_four_shows_the_section_with_none_chosen(show):
    page, _ = show(setup=lambda a: setattr(a, "rate", {"refresh": 5}))
    page.wait_for_selector("[aria-label='Change the picture']")
    assert page.locator("[aria-label='Change the picture'] button[aria-pressed=true]").count() == 0


def test_a_secret_name_breaks_only_after_an_underscore_and_the_picture_count_stays_together(show):
    page, _ = show()
    name = page.locator("td b", has_text="HA_LONG_LIVED_TOKEN").first
    assert name.inner_text() == "HA_LONG_LIVED_TOKEN"
    assert name.evaluate("el => el.querySelectorAll('wbr').length") == 3
    assert page.evaluate("getComputedStyle(document.querySelector('td b').parentElement).overflowWrap") == "break-word"
    assert page.locator("span[style*=nowrap]", has_text="263 pictures").count() == 1


def test_a_plug_in_secret_is_added_with_its_name_and_a_value_typed_once(show):
    """Frames 30, 119: the button under the table opens the form; Save sends the name and the value, the row appears."""
    page, api = show()
    page.click("button:text-is('Add a secret for a plug-in')")
    assert page.locator("[aria-label='Add a secret for a plug-in']").count() == 1
    assert "Starts with PLUGIN_. Only plug-ins can use it." in page.inner_text("body") and page.get_attribute("#nsv", "type") == "password"
    page.fill("#sn", "PLUGIN_POLLEN_KEY")
    page.fill("#nsv", SECRET_VALUE)
    page.click("[aria-label='Add a secret for a plug-in'] button:text-is('Save')")
    page.wait_for_function("document.querySelector('[aria-label=\"Add a secret for a plug-in\"]') === null")
    assert [s for s in api.seen if s[0] == "PUT"] == [("PUT", "/secrets/PLUGIN_POLLEN_KEY", {"value": SECRET_VALUE})]
    assert "PLUGIN_POLLEN_KEY" in page.inner_text("table.t") and "Not used yet" in page.inner_text("table.t")
    assert SECRET_VALUE not in page.content()


def test_a_name_without_plugin_is_refused_on_the_spot_in_frame_120s_words(show):
    page, api = show()
    page.click("button:text-is('Add a secret for a plug-in')")
    page.fill("#sn", "POLLEN_KEY")
    page.fill("#nsv", SECRET_VALUE)
    page.click("[aria-label='Add a secret for a plug-in'] button:text-is('Save')")
    assert page.inner_text("#snerr") == "The name must start with PLUGIN_." and page.get_attribute("#sn", "aria-invalid") == "true"
    assert not [s for s in api.seen if s[0] == "PUT"] and "Starts with PLUGIN_." not in page.inner_text("body")
    page.fill("#sn", "PLUGIN_POLLEN_KEY")  # typing again takes the line away
    assert page.locator("#snerr").count() == 0 and "Starts with PLUGIN_. Only plug-ins can use it." in page.inner_text("body")


def test_cancel_closes_the_add_form_and_family_has_no_button(show):
    page, api = show()
    page.click("button:text-is('Add a secret for a plug-in')")
    page.fill("#nsv", SECRET_VALUE)
    page.click("[aria-label='Add a secret for a plug-in'] button:text-is('Cancel')")
    assert page.locator("[aria-label='Add a secret for a plug-in']").count() == 0 and not [s for s in api.seen if s[0] == "PUT"]
    assert page.locator("button:text-is('Add a secret for a plug-in')").count() == 1
    family, _ = show(can_edit=False)
    assert family.locator("button:text-is('Add a secret for a plug-in')").count() == 0
