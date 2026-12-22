"""API access in the admin app (#6 slice 2, AD22): the list, a token shown once, revoke, the last Admin. Structure
checks run everywhere; the browser checks run web/api-access.js in Chromium against stubbed routes and are skipped where
no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/api-access.js").read_text()
NOW = "2026-12-13T11:14:00+01:00"


def caller(id, name, role="family", person_id=None, revoked_at=None, last_used_at=None):
    return {"id": id, "name": name, "role": role, "person_id": person_id, "created_at": "2026-12-03T09:00:00+01:00",
            "last_used_at": last_used_at, "revoked_at": revoked_at}


def test_the_page_keeps_no_token_and_calls_only_the_callers_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE, "the new token is shown once, never kept"
    assert set(re.findall(r"api\(token, [`']([^`'$]*)", PAGE)) == {"/callers", "/callers/"}
    assert "'/callers'" in PAGE and "method: 'POST'" in PAGE and "method: 'DELETE'" in PAGE


def test_the_menu_opens_it_and_the_shell_caches_it():
    assert "from './api-access.js'" in (ROOT / "web/app.js").read_text()
    assert "group.id === 'setup' && page.id === 'api-access'" in (ROOT / "web/app.js").read_text()
    worker = (ROOT / "web/sw.js").read_text()
    assert "'/api-access.js'" in worker and "'/api.js'" in worker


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
    """Stubbed /api/v1/callers: a list, a create that returns a token once, a delete."""
    def __init__(self, rows):
        self.rows, self.seen, self.create_status, self.delete_status = rows, [], 201, 200

    def handle(self, route):
        request = route.request
        self.seen.append((request.method, request.url.split("/api/v1")[1], request.headers.get("authorization")))
        if request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"callers": self.rows}))
        if request.method == "POST":
            if self.create_status != 201:
                return route.fulfill(status=self.create_status, content_type="application/json", body=json.dumps({"detail": "x"}))
            body = json.loads(request.post_data)
            made = caller(len(self.rows) + 1, body["name"], body["role"])
            self.rows.append(made)
            return route.fulfill(status=201, content_type="application/json", body=json.dumps({**made, "token": "wb_TEST-NOT-A-TOKEN"}))
        if self.delete_status != 200:
            return route.fulfill(status=self.delete_status, content_type="application/json", body=json.dumps({"detail": "x"}))
        found = next(row for row in self.rows if f"/callers/{row['id']}" in request.url)
        found["revoked_at"] = NOW
        return route.fulfill(status=200, content_type="application/json", body=json.dumps(found))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(rows):
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        pages.append(page)
        api = Api(rows)
        page.route(re.compile(r".*/api/v1/callers.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async () => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {ApiAccess} = await import('/api-access.js');
            render(html`<${ApiAccess} token="tok" />`, document.getElementById('root'));
        }""")
        page.wait_for_selector("table.t")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_list_shows_callers_and_keeps_the_last_admin(show):
    page, api = show([caller(1, "Alex", "admin"), caller(2, "Sam"), caller(3, "Old script", "admin", revoked_at=NOW)])
    assert page.locator("table.t tbody tr").count() == 3
    assert page.locator("tr.gone").inner_text().startswith("Old script")
    assert page.locator("tbody tr").nth(0).locator("button").is_disabled()  # the only live Admin
    assert "The last Admin stays" in page.inner_text("table.t")
    assert page.locator("tbody tr").nth(1).locator("button").is_enabled()
    assert api.seen[0] == ("GET", "/callers", "Bearer tok")


def test_a_second_admin_frees_the_first_revoke(show):
    page, _ = show([caller(1, "Alex", "admin"), caller(2, "Sam", "admin")])
    assert page.locator("tbody tr button:disabled").count() == 0


def test_create_shows_the_token_once_and_keeps_it_nowhere(show):
    page, api = show([caller(1, "Alex", "admin")])
    page.fill("#cn", "Shortcuts")
    page.click("button.pri")
    page.wait_for_selector(".note.once")
    assert "wb_TEST-NOT-A-TOKEN" in page.inner_text(".note.once")
    page.wait_for_function("document.querySelectorAll('table.t tbody tr').length === 2")
    assert [method for method, _, _ in api.seen] == ["GET", "POST", "GET"]
    assert page.input_value("#cn") == ""
    page.wait_for_function("document.querySelectorAll('table.t tbody tr').length === 2")
    assert "wb_TEST" not in page.evaluate("JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])")
    page.click("tbody tr:nth-child(2) button")  # revoking another caller: the list reloads
    page.wait_for_selector("tr.gone")


def test_create_sends_the_chosen_role(show):
    page, api = show([caller(1, "Alex", "admin")])
    page.fill("#cn", "Backup")
    page.click("button[aria-pressed=false]")
    page.click("button.pri")
    page.wait_for_selector(".note.once")
    assert api.rows[-1]["role"] == "admin"


def test_a_taken_name_and_a_last_admin_say_so(show):
    page, api = show([caller(1, "Alex", "admin"), caller(2, "Sam")])
    api.create_status = 409
    page.fill("#cn", "Sam")
    page.click("button.pri")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == "x"  # the server's own sentence
    assert page.locator(".note.once").count() == 0
    api.delete_status = 409
    page.click("tbody tr:nth-child(2) button")
    page.wait_for_function("document.querySelector('.error').innerText === 'x'")


def test_the_signed_in_caller_cannot_revoke_itself_and_each_revoke_names_its_caller(browser, server):
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    api = Api([caller(1, "Alex", "admin"), caller(2, "Sam", "admin")])
    page.route(re.compile(r".*/api/v1/callers.*"), api.handle)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {ApiAccess} = await import('/api-access.js');
        render(html`<${ApiAccess} token="tok" me="alex" />`, document.getElementById('root'));
    }""")
    page.wait_for_selector("table.t")
    assert page.get_by_role("button", name="Revoke Alex").is_disabled()
    assert page.get_by_role("button", name="Revoke Sam").is_enabled()
    assert "signed in as this caller" in page.inner_text("table.t")
    page.close()


def test_a_failed_first_load_offers_try_again(browser, server):
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    calls = []

    def answer(route):
        calls.append(1)
        if len(calls) == 1:
            return route.abort()
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"callers": [caller(1, "Alex", "admin")]}))
    page.route(re.compile(r".*/api/v1/callers.*"), answer)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {ApiAccess} = await import('/api-access.js');
        render(html`<${ApiAccess} token="tok" />`, document.getElementById('root'));
    }""")
    page.wait_for_selector(".error")
    assert "Cannot reach the server" in page.inner_text(".error")
    page.click("text=Try again")
    page.wait_for_selector("table.t")
    page.close()
