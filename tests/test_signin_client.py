"""Signing in (#150, AD07 to AD09): the setup link, a pasted token, a token that stopped working, and the server out of
reach. Structure checks run everywhere; the browser checks run the real web shell in Chromium against stubbed routes and
are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
SIGNIN = (ROOT / "web/signin.js").read_text()
APP = (ROOT / "web/app.js").read_text()
SECRET = "setup-SECRET-not-real"
TOKEN = "wb_TEST-NOT-A-TOKEN"


def test_the_setup_branch_clears_the_address_first_and_never_redeems_without_storage():
    branch = SIGNIN[SIGNIN.index("export function setupFromLink"):SIGNIN.index("async function redeem")]
    assert branch.index("history.replaceState") < branch.index("storageWorks()") < branch.index("redeem(secret)")
    assert "fetch(" not in branch, "the link is redeemed only after the address is cleared and storage is known to work"
    assert "return Promise.resolve({ error: NO_STORAGE })" in branch


def test_the_secret_is_never_logged_or_kept():
    assert "console." not in SIGNIN and "sessionStorage" not in SIGNIN
    redeem = SIGNIN[SIGNIN.index("async function redeem"):SIGNIN.index("// Any request")]
    assert redeem.count("localStorage.setItem") == 1 and "TOKEN_KEY, token" in redeem


def test_sign_out_removes_the_stored_token_and_the_shell_caches_the_new_files():
    assert "localStorage.removeItem(key)" in APP and "forget(tokenKey)" in APP and "save(tokenKey, '')" not in APP
    assert "'/signin.js'" in (ROOT / "web/sw.js").read_text()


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
    """The routes the shell calls at start. `health` and `me` are the status codes to answer."""
    def __init__(self, page, health=200, me=200, link=200):
        self.page, self.health, self.me, self.link, self.seen = page, health, me, link, []
        page.route(re.compile(r".*/api/v1/.*"), self.handle)

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        self.seen.append((request.method, tail, request.headers.get("authorization"), self.page.url))
        json_body = lambda status, body: route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        if request.headers.get("authorization") == "Bearer wb_OLD":
            return json_body(401, {"detail": "revoked"})
        if tail == "/setup-link":
            return json_body(self.link, {"token": TOKEN, "name": "admin", "role": "admin"} if self.link == 200 else {"detail": "gone"})
        if tail == "/health":
            if self.health == "down":
                return route.abort()
            return json_body(self.health, {"version": "0.1.8"})
        if tail == "/me":
            if self.me == "home":
                return json_body(403, {"detail": "The API answers on the home network only"})
            if self.me == 403:
                return json_body(403, {"detail": "A display token reaches only its own screen"})
            return json_body(self.me, {"name": "admin", "role": "admin", "person_id": None})
        if tail.startswith("/preview"):
            return json_body(401 if self.health == "preview-401" else 200, {"detail": "no"} if self.health == "preview-401" else {"slots": []})
        json_body(200, {})


@pytest.fixture
def open_app(browser, server):
    contexts = []

    def make(path="/", stored=None, no_storage=False, **api_args):
        context = browser.new_context(service_workers="block", viewport={"width": 1280, "height": 900})
        contexts.append(context)
        if stored:
            context.add_init_script(f"if (!sessionStorage.getItem('seeded')) {{ localStorage.setItem('wandbild-token', '{stored}'); sessionStorage.setItem('seeded', '1'); }}")
        if no_storage:
            context.add_init_script("Storage.prototype.setItem = () => { throw new Error('blocked'); };")
        page = context.new_page()
        api = Api(page, **api_args)
        page.goto(server + path)
        return page, api
    yield make
    for context in contexts:
        context.close()


def stored(page):
    return page.evaluate("localStorage.getItem('wandbild-token')")


def test_a_setup_link_signs_in_and_the_secret_is_gone_before_it_is_sent(open_app):
    page, api = open_app("/#setup=" + SECRET)
    page.wait_for_selector(".ad-top")
    assert stored(page) == TOKEN
    assert page.url.endswith("#/setup/start"), "a redeemed link opens Getting started"
    assert page.get_attribute(".ad-sub [aria-current=page]", "aria-current") == "page" and page.inner_text(".ad-sub [aria-current=page]") == "Start"
    assert SECRET not in page.url
    posts = [seen for seen in api.seen if seen[1] == "/setup-link"]
    assert len(posts) == 1 and posts[0][2] is None and SECRET not in posts[0][3], "the address was already clean when the link was redeemed"
    assert SECRET not in page.content()
    assert "setup=" not in page.evaluate("document.referrer + location.href")


def test_a_used_link_says_so_and_names_the_command(open_app):
    page, _ = open_app("/#setup=" + SECRET, link=410)
    page.wait_for_selector(".note.err")
    text = page.inner_text(".ad-solo")
    assert "used or has expired" in text and "python -m wandbild.store caller link" in text
    assert stored(page) is None and page.locator("#tk").count() == 1 and SECRET not in page.url


def test_a_failed_link_says_to_make_a_new_one(open_app):
    page, _ = open_app("/#setup=" + SECRET, link=503)
    page.wait_for_selector(".note.err")
    assert "could not redeem" in page.inner_text(".ad-solo") and stored(page) is None


def test_a_browser_without_storage_does_not_redeem_the_link(open_app):
    page, api = open_app("/#setup=" + SECRET, no_storage=True)
    page.wait_for_selector(".note.err")
    assert "blocks storage" in page.inner_text(".ad-solo")
    assert not [seen for seen in api.seen if seen[1] == "/setup-link"], "the link works once: not redeemed when it cannot be kept"
    assert SECRET not in page.url


def test_pasting_a_token_signs_in_and_it_is_kept(open_app):
    page, api = open_app("/")
    assert page.inner_text("h1") == "Sign in" and page.get_attribute("#tk", "type") == "password"
    page.fill("#tk", TOKEN)
    page.click("button.pri")
    page.wait_for_selector(".sync[data-state=synced]")
    assert stored(page) == TOKEN and any(seen[2] == f"Bearer {TOKEN}" for seen in api.seen)


def test_a_revoked_token_shows_not_signed_in_and_is_removed(open_app):
    page, _ = open_app("/", stored=TOKEN, health=401)
    page.wait_for_selector(".note.err")
    assert page.inner_text("h1") == "Not signed in" and "revoked or is wrong" in page.inner_text(".note.err")
    assert stored(page) is None and page.locator(".ad-top").count() == 0


def test_a_display_token_is_not_signed_in(open_app):
    page, _ = open_app("/", stored=TOKEN, me=403)
    page.wait_for_selector(".note.err")
    assert page.inner_text("h1") == "Not signed in" and stored(page) is None


def test_a_home_network_403_does_not_sign_out(open_app):
    page, _ = open_app("/", stored=TOKEN, me="home")
    page.wait_for_selector(".sync[data-state=synced]")
    assert stored(page) == TOKEN and page.locator(".note.err").count() == 0


def test_a_link_from_outside_the_home_network_says_so_and_keeps_nothing(open_app):
    page, _ = open_app("/#setup=" + SECRET, link=403)
    page.wait_for_selector(".note.err")
    assert "home network only" in page.inner_text(".ad-solo") and stored(page) is None


def test_a_late_401_for_a_replaced_token_keeps_the_new_session(open_app):
    page, _ = open_app("/", stored=TOKEN)
    page.wait_for_selector(".sync[data-state=synced]")
    status = page.evaluate("fetch('/api/v1/preview', {headers: {Authorization: 'Bearer wb_OLD'}}).then(r => r.status)")
    assert status == 401
    page.wait_for_timeout(300)
    assert stored(page) == TOKEN and page.locator(".ad-top").count() == 1


def test_any_screens_401_ends_the_session(open_app):
    page, api = open_app("/", stored=TOKEN)
    page.wait_for_selector(".ad-top")
    api.health = "preview-401"  # the next preview call is refused
    page.evaluate("fetch('/api/v1/preview', {headers: {Authorization: 'Bearer ' + localStorage.getItem('wandbild-token')}})")
    page.wait_for_selector(".note.err")
    assert stored(page) is None


def test_sign_out_removes_the_token(open_app):
    page, _ = open_app("/", stored=TOKEN)
    page.click(".ad-acct")
    page.wait_for_selector("#tk")
    assert stored(page) is None and page.inner_text("h1") == "Sign in" and page.locator(".note.err").count() == 0


def test_out_of_reach_shows_only_the_offline_screen_and_try_again_recovers(open_app):
    page, api = open_app("/", stored=TOKEN, health="down")
    page.wait_for_selector("text=Wandbild can't be reached")
    assert "home network only" in page.inner_text(".ad-solo") and page.locator(".ad-top").count() == 0
    assert stored(page) == TOKEN, "being out of reach never signs out"
    api.health = 200
    page.click("button.pri")
    page.wait_for_selector(".ad-top")


def test_a_used_link_on_a_signed_in_device_keeps_it_signed_in_and_says_why(open_app):
    page, _ = open_app("/#setup=" + SECRET, stored=TOKEN, link=410)
    page.wait_for_selector(".ad-top")
    assert "used or has expired" in page.inner_text(".notice") and stored(page) == TOKEN
    assert not page.url.endswith("#/setup/start"), "only a redeemed link moves the device to Getting started"
    assert page.inner_text(".ad-sub [aria-current=page]") == "Preview" or page.locator(".ad-sub [aria-current=page]").count() == 0


def test_the_redeemed_link_replaces_the_address_so_back_never_returns_to_it(open_app):
    page, _ = open_app("/#setup=" + SECRET)
    page.wait_for_selector(".ad-top")
    before = page.evaluate("history.length")
    page.go_back()
    page.wait_for_timeout(300)
    assert SECRET not in page.url and page.evaluate("history.length") == before, "going back never shows an entry that held the secret"


def test_a_redeemed_link_on_a_signed_in_device_replaces_its_token(open_app):
    page, _ = open_app("/#setup=" + SECRET, stored="wb_OLD-TOKEN-NOT-REAL")
    page.wait_for_selector(".ad-top")
    assert stored(page) == TOKEN and page.url.endswith("#/setup/start")
