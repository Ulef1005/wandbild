"""Plug-ins in the admin app (#25 slice 4, screens 18 and 118): the list with kind, cadence and last fetch, the form of a config
plug-in with the PLUGIN_ secret picker, test, save, add and remove, and the Family view. Structure checks run everywhere; the
browser checks run web/plugins.js in Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from datetime import datetime
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/plugins.js").read_text()
GOOD = datetime.now().astimezone().replace(hour=5, minute=10, second=0, microsecond=0).isoformat()
LAST = datetime.now().astimezone().replace(hour=6, minute=40, second=0, microsecond=0).isoformat()


def test_the_page_keeps_nothing_and_calls_only_the_plugin_and_secret_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, [`']/([a-z]+)", PAGE)) == {"plugins", "secrets"}
    assert "type=\"password\"" not in PAGE, "a secret is chosen by its name; no value is typed here"


def test_the_menu_opens_it_and_the_shell_caches_it():
    assert "from './plugins.js'" in (ROOT / "web/app.js").read_text() and "page.id === 'plug-ins'" in (ROOT / "web/app.js").read_text()
    assert "'/plugins.js'" in (ROOT / "web/sw.js").read_text()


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


def entry(id, name, kind, interval=3600, **more):
    return {"id": id, "name": name, "kind": kind, "interval": interval, "old_after": 43200, "on_demand": interval is None, "idle": False,
            "configured": True, "fetched_at": LAST, "old": False, "busy_since": None, "last_error": None, "failing": False, **more}


class Api:
    def __init__(self):
        self.seen = []
        self.plugins = [entry("calendar", "Calendar", "standard"), entry("weather", "Weather", "code"),
                        entry("pollen", "Pollen", "config", None, fetched_at=GOOD, old=True, last_error="timeout", failing=True),
                        entry("bin-days", "Bin days", "config", 86400)]
        self.detail = {"pollen": {"url": "https://api.example.org/pollen", "secret": "PLUGIN_POLLEN_KEY", "header": "Authorization",
                                  "fields": [{"path": "data.birch", "key": "pollen_birch"}, {"path": "data.grass", "key": "pollen_grass"}]},
                       "bin-days": {"url": "https://api.example.org/bins", "secret": None, "header": None, "fields": [{"path": "next", "key": "next_bin"}]}}
        self.secrets = [{"name": "HA_LONG_LIVED_TOKEN", "state": "set", "used_by": []}, {"name": "PLUGIN_POLLEN_KEY", "state": "set", "used_by": []}]
        self.fail = {}
        self.test = {"ok": True, "error": None, "values": {"pollen_birch": 2, "pollen_grass": 0}, "fetched_at": None}

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        if (request.method, tail) in self.fail:
            status, detail = self.fail[(request.method, tail)]
            return route.fulfill(status=status, content_type="application/json", body=json.dumps({"detail": detail}))
        answer, status = None, 200
        if tail == "/plugins" and request.method == "GET":
            answer = {"plugins": self.plugins}
        elif tail == "/secrets":
            answer = {"secrets": self.secrets}
        elif tail == "/plugins" and request.method == "POST":
            new = entry(re.sub(r"[^a-z0-9]+", "-", body["name"].lower()).strip("-"), body["name"], "config", body.get("interval"))
            self.plugins.append(new)
            self.detail[new["id"]] = {"url": body["url"], "secret": body.get("secret"), "header": body.get("header"), "fields": body["fields"]}
            answer, status = {**new, **self.detail[new["id"]]}, 201
        elif tail.endswith("/test"):
            answer = self.test
        elif tail.startswith("/plugins/"):
            id = tail.split("/")[2]
            if request.method == "GET":
                answer = {**next(p for p in self.plugins if p["id"] == id), **self.detail.get(id, {})}
            elif request.method == "PUT":
                self.detail[id] = {"url": body["url"], "secret": body.get("secret"), "header": body.get("header"), "fields": body["fields"]}
                answer = {**next(p for p in self.plugins if p["id"] == id), **self.detail[id]}
            elif request.method == "DELETE":
                self.plugins = [p for p in self.plugins if p["id"] != id]
                answer, status = {}, 200
        route.fulfill(status=status, content_type="application/json", body=json.dumps(answer))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, setup=None):
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        pages.append(page)
        api = Api()
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/(plugins|secrets).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Plugins} = await import('/plugins.js');
            render(html`<${Plugins} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        page.wait_for_selector(".dl.pl, .error")
        return page, api
    yield make
    for page in pages:
        page.close()


def rows(page):
    return [r.replace("\n", " ") for r in page.locator(".dl.pl").all_inner_texts()]


def test_the_list_gives_kind_cadence_and_the_last_fetch_and_the_failed_one_says_so(show):
    page, _ = show()
    found = rows(page)
    assert any(r.startswith("Calendar") and "Standard · every 1 h" in r and "Last fetch 06:40" in r for r in found)
    assert any(r.startswith("Weather") and "Code · every 1 h" in r for r in found)
    assert any(r.startswith("Pollen") and "Config · only when a screen needs it" in r and "Old: the last fetch failed (timeout) · last good 05:10" in r for r in found)
    assert any(r.startswith("Bin days") and "Config · every 24 h" in r for r in found)
    assert "Standard plug-ins come with Wandbild and need only their settings" in page.inner_text("body")
    assert page.locator("button:text-is('Add a plug-in')").count() == 1 and page.locator("[aria-label='Edit a plug-in']").count() == 0


def test_a_config_plug_in_opens_its_form_with_the_failure_note_and_the_secret_picker(show):
    page, _ = show()
    page.click(".dl.pl:has-text('Pollen')")
    page.wait_for_selector("#pn")
    assert page.input_value("#pn") == "Pollen" and page.input_value("#pu") == "https://api.example.org/pollen"
    assert page.input_value("#ps") == "PLUGIN_POLLEN_KEY" and page.locator("#ps option").all_inner_texts() == ["PLUGIN_POLLEN_KEY", "None"]
    assert "Only secrets whose name starts with PLUGIN_ are offered. Add one in Settings › Secrets, for example PLUGIN_POLLEN_KEY." in page.inner_text("#psh")
    assert page.locator("#pe").evaluate("el => el.selectedOptions[0].textContent") == "Only when a screen needs it" and page.locator("#po").evaluate("el => el.selectedOptions[0].textContent") == "12 h"
    assert page.locator(".panel.ed table input").evaluate_all("els => els.map(e => e.value)") == ["data.birch", "pollen_birch", "data.grass", "pollen_grass"]
    note = page.inner_text(".chk-note")
    assert "The last fetch failed (timeout)." in note and "values from 05:10, the last good fetch, until they are 12 h old" in note
    assert page.locator("button:text-is('Remove this plug-in')").count() == 1


def test_without_a_plugin_secret_the_picker_says_so_in_frame_118s_words(show):
    page, _ = show(setup=lambda api: api.secrets.pop(1))
    page.click(".dl.pl:has-text('Bin days')")
    page.wait_for_selector("#pn")
    assert page.locator("#ps option").all_inner_texts() == ["None"]
    assert "No plug-in secret yet. In Settings › Secrets, add one whose name starts with PLUGIN_." in page.inner_text("#psh")
    assert "HA_LONG_LIVED_TOKEN" not in page.inner_text("#ps")


def test_save_sends_the_whole_definition_and_the_secret_is_only_a_name(show):
    page, api = show()
    page.click(".dl.pl:has-text('Pollen')")
    page.wait_for_selector("#pn")
    page.fill("#pn", "Pollen count")
    page.select_option("#pe", "21600")
    page.click("button:text-is('Add a field')")
    page.locator(".panel.ed table input").nth(4).fill("data.alder")
    page.locator(".panel.ed table input").nth(5).fill("pollen_alder")
    page.click("button:text-is('Save')")
    for _ in range(100):  # the request is on its way; wait until the stub has seen it
        if any(seen[0] == "PUT" for seen in api.seen):
            break
        page.wait_for_timeout(50)
    sent = [s for s in api.seen if s[0] == "PUT"][-1]
    assert sent[1] == "/plugins/pollen" and sent[2]["name"] == "Pollen count" and sent[2]["interval"] == 21600 and sent[2]["secret"] == "PLUGIN_POLLEN_KEY"
    assert sent[2]["fields"][-1] == {"path": "data.alder", "key": "pollen_alder"} and sent[2]["header"] == "Authorization"
    assert "tok" not in json.dumps(sent[2]) and "value" not in sent[2]


def test_a_new_plug_in_is_added_and_a_refusal_shows_the_servers_sentence(show):
    page, api = show()
    page.click("button:text-is('Add a plug-in')")
    page.wait_for_selector("#pn")
    assert page.inner_text(".panel.ed h2") == "Add a plug-in" and page.locator("button:text-is('Remove this plug-in')").count() == 0
    page.fill("#pn", "Air quality")
    page.fill("#pu", "https://api.example.org/air")
    page.locator(".panel.ed table input").nth(0).fill("data.pm10")
    page.locator(".panel.ed table input").nth(1).fill("pm10")
    api.fail[("POST", "/plugins")] = (422, "url: the address must be https")
    page.click("button:text-is('Save')")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == "url: the address must be https" and page.input_value("#pn") == "Air quality"
    del api.fail[("POST", "/plugins")]
    page.click("button:text-is('Save')")
    page.wait_for_selector(".dl.pl:has-text('Air quality')")
    posted = [s for s in api.seen if s[0] == "POST"][-1]
    assert posted[2] == {"name": "Air quality", "url": "https://api.example.org/air", "interval": None, "old_after": 43200, "fields": [{"path": "data.pm10", "key": "pm10"}]}


def test_test_fetch_shows_the_values_or_the_failure(show):
    page, api = show()
    page.click(".dl.pl:has-text('Pollen')")
    page.wait_for_selector("#pn")
    page.click("button:text-is('Test fetch')")
    page.wait_for_selector("text=Last test:")
    assert "Last test: pollen_birch = 2, pollen_grass = 0." in page.inner_text(".panel.ed")
    assert [s for s in api.seen if s[1].endswith("/test")][-1][1] == "/plugins/pollen/test"
    api.test = {"ok": False, "error": "Timeout: no answer", "values": None, "fetched_at": None}
    page.click("button:text-is('Test fetch')")
    page.wait_for_selector("text=The test failed: Timeout: no answer")


def test_remove_deletes_and_a_plug_in_a_screen_uses_stays_with_the_servers_reason(show):
    page, api = show()
    page.click(".dl.pl:has-text('Bin days')")
    page.wait_for_selector("#pn")
    api.fail[("DELETE", "/plugins/bin-days")] = (409, "Used in plan Weekdays, screen Morning")
    page.click("button:text-is('Remove this plug-in')")
    page.wait_for_selector(".error")
    assert "Used in plan Weekdays, screen Morning" in page.inner_text(".error") and page.locator(".dl.pl:has-text('Bin days')").count() == 1
    del api.fail[("DELETE", "/plugins/bin-days")]
    page.click("button:text-is('Remove this plug-in')")
    page.wait_for_function("document.querySelectorAll('.dl.pl').length === 3")
    assert not any("Bin days" in r for r in rows(page))


def test_standard_and_code_plug_ins_open_no_form_and_family_has_no_buttons(show):
    page, _ = show()
    page.click(".dl.pl:has-text('Calendar')")
    assert page.locator("#pn").count() == 0 and page.inner_text(".panel.ed h2") == "Calendar"
    family, _ = show(can_edit=False)
    assert family.locator("button:text-is('Add a plug-in')").count() == 0
    family.click(".dl.pl:has-text('Pollen')")
    family.wait_for_selector(".panel.ed")
    assert family.locator("button:text-is('Save')").count() == 0 and family.locator("button:text-is('Test fetch')").count() == 0
    assert family.locator("#pn").is_disabled()


def test_the_page_says_so_when_the_server_cannot_be_reached(browser, server):
    page = browser.new_page()
    page.route(re.compile(r".*/api/v1/.*"), lambda route: route.abort())
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {Plugins} = await import('/plugins.js');
        render(html`<${Plugins} token="tok" canEdit=${true} />`, document.getElementById('root'));
    }""")
    page.wait_for_selector(".error")
    assert "Cannot reach the server" in page.inner_text(".error") and page.locator("button:text-is('Try again')").count() == 1
    page.close()
