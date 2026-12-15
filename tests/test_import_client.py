"""Art import in the admin app (#283, AD52 to AD54, frames 65 to 67, 72, 88 to 92): add pictures, see the steps, resume a
paused import. Structure checks run everywhere; the browser checks run web/import.js in Chromium against stubbed routes
and are skipped where no browser runs (CI)."""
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
PAGE = (ROOT / "web/import.js").read_text()
NOW = datetime.now().astimezone().replace(hour=6, minute=40, second=0, microsecond=0).isoformat()
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64


def test_the_page_keeps_no_token_and_calls_only_its_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    assert set(re.findall(r"api\(token, [`']/([a-z-]+)", PAGE)) == {"imports", "connections", "art-search"}
    assert "/api/v1/imports?name=" in PAGE and 'capture="environment"' in PAGE


def test_the_shell_routes_and_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './import.js'" in app and "import: Import" in app and "'/import.js'" in (ROOT / "web/sw.js").read_text()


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


def job(number, state="running", reason=None, items=(("a.jpg", "done"), ("b.jpg", "waiting")), at=NOW):
    rows = [{"id": i, "name": n, "state": s, "error": "The picture cannot be read" if s == "failed" else None, "card_id": None} for i, (n, s) in enumerate(items, 1)]
    counts = {k: sum(r["state"] == k for r in rows) for k in ("waiting", "working", "done", "skipped", "failed")}
    return {"id": number, "source": "upload", "state": state, "with_mat": sum(s == "done" for _, s in items), "to_review": 2, "pause_reason": reason, "created_at": at, "updated_at": at, "counts": counts, "items": rows}


class Api:
    def __init__(self):
        self.seen, self.jobs, self.next = [], {}, 10
        self.ai = {"provider": "anthropic", "model": "claude-sonnet-5-5", "base_url": None, "key": "set", "last_test": None,
                   "limits": {"cap_eur": 5.0, "price_in_eur": 2.0, "price_out_eur": 10.0}, "estimate_per_picture_eur": 0.007,
                   "spent": {"month": "2026-12", "eur": 1.84, "pictures": 263}}
        self.ai_fails = 0
        self.refuse = {}                  # file name -> detail
        self.after_resume = None          # the job as the server shows it once resumed and rechecked

    def recent(self):
        return [{**{k: v for k, v in j.items() if k != "items"}, "total": len(j["items"])} for j in sorted(self.jobs.values(), key=lambda j: -j["id"])]

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        self.seen.append((request.method, tail))
        reply = lambda status, data: route.fulfill(status=status, content_type="application/json", body=json.dumps(data))
        if tail == "/connections/ai":
            if self.ai_fails:
                self.ai_fails -= 1
                return reply(503, {"detail": "The store could not be read"})
            return reply(200, self.ai)
        if tail == "/imports" and request.method == "GET":
            return reply(200, {"imports": self.recent()})
        if tail.startswith("/imports?name="):
            name = tail.split("name=")[1]
            from urllib.parse import unquote
            name = unquote(name)
            if name in self.refuse:
                return reply(422, {"detail": self.refuse[name]})
            self.next += 1
            self.jobs[self.next] = job(self.next, "queued", items=((name, "waiting"),))
            return reply(202, self.jobs[self.next])
        match = re.fullmatch(r"/imports/(\d+)(/resume)?", tail)
        if match:
            found = self.jobs.get(int(match[1]))
            if match[2]:
                self.jobs[found["id"]] = self.after_resume(found) if self.after_resume else {**found, "state": "queued", "pause_reason": None, "updated_at": "2099-01-01T00:00:00+01:00"}
                return reply(202, self.jobs[found["id"]])
            return reply(200, found)
        return reply(404, {"detail": "No such route"})


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, setup=None):
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        pages.append(page)
        api = Api()
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/(imports|connections).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Import} = await import('/import.js');
            render(html`<${Import} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        page.wait_for_selector("text=Add pictures")
        return page, api
    yield make
    for page in pages:
        page.close()


def pick(page, *names):
    page.set_input_files("input[aria-label='Choose files']", [{"name": n, "mimeType": "application/zip" if n.endswith(".zip") else "image/jpeg", "buffer": JPEG} for n in names])


def text(page):
    return page.inner_text("body")


def test_the_ai_model_line_never_ends_in_an_empty_name(show):
    page, _ = show(setup=lambda api: api.ai.update(provider=None, model=None))  # the estimate stays set: no price may follow
    body = text(page)
    assert "AI for tagging is not set up." in body and "in Settings: ." not in body and "in Settings:  " not in body and "a picture." not in body.split("AI model")[-1].split("Monthly")[0]


def test_the_page_names_the_model_the_cost_and_the_cap_and_lists_nothing_when_there_is_no_import(show):
    page, _ = show()
    assert "Anthropic, Claude Sonnet 5.5. About 0.007 EUR a picture." in text(page) and "Monthly cap: 5 EUR." in text(page)
    assert "Last imports" not in text(page) and "Running now" not in text(page)


def test_chosen_pictures_show_the_expected_cost_and_cancel_forgets_them(show):
    page, api = show()
    pick(page, "a.jpg", "b.jpg", "c.jpg")
    page.wait_for_selector("text=3 pictures chosen.")
    body = text(page)
    assert "Expected cost: about 0.021 EUR." in body and "goes to Anthropic, private cards included. 1.84 of 5 EUR are used this month." in body
    page.click("text=Cancel")
    assert "pictures chosen" not in text(page) and not [c for c in api.seen if c[0] == "POST"]


def test_a_zip_has_no_count_and_no_cost(show):
    page, _ = show()
    pick(page, "posters.zip")
    page.wait_for_selector("text=1 file chosen.")
    assert "Expected cost" not in text(page)


def test_start_sends_each_file_and_shows_the_steps(show):
    page, api = show()
    pick(page, "a.jpg", "b.jpg")
    page.click("text=Start the import")
    page.wait_for_selector("text=Running now")
    assert [c for c in api.seen if c[0] == "POST"] == [("POST", "/imports?name=a.jpg"), ("POST", "/imports?name=b.jpg")]
    assert "Uploaded" in text(page) and "You can close the app. The import goes on and Art review shows what needs you." in text(page)
    assert "pictures chosen" not in text(page)


def test_a_file_the_server_refuses_is_named_and_the_rest_goes_on(show):
    page, api = show(setup=lambda a: a.refuse.update({"bad.heic": "The picture cannot be read"}))
    pick(page, "ok.jpg", "bad.heic")
    page.click("text=Start the import")
    page.wait_for_selector("text=1 picture could not be read")
    assert "bad.heic. The rest went on." in text(page)
    page.click("text=Show the files")
    assert "The picture cannot be read" in page.inner_text("ul")


@pytest.mark.parametrize("reason,title,body,buttons", [
    ("key", "Not allowed: AI_API_KEY was refused at 06:40", "Tagging is paused and 1 picture waits. Replace the value in Settings, then resume here.", ["Replace the value", "Resume"]),
    ("cap", "The monthly cap of 5 EUR is reached", "Tagging is paused and 1 picture waits. It goes on on 1 ", ["Raise the cap", "Resume"]),
    ("no_price", "The prices of the AI model are missing", "Set the prices in Settings, under AI for tagging, then resume here.", ["Set the prices", "Resume"]),
    ("provider", "Anthropic did not answer at 06:40", "Tagging is paused and 1 picture waits. Resume in a few minutes.", ["Resume"]),
    ("not_set", "AI for tagging is not set up", "Choose a provider in Settings, under AI for tagging, then resume here.", ["Set it up", "Resume"]),
])
def test_every_pause_has_its_note_and_a_resume_button_and_hides_the_close_line(show, reason, title, body, buttons):
    page, _ = show(setup=lambda a: a.jobs.update({12: job(12, "paused", reason, items=(("a.jpg", "done"), ("b.jpg", "waiting")))}))
    page.wait_for_selector(".note.err")
    note = page.inner_text(".note.err")
    assert title in note and body in note
    assert [b.inner_text() for b in page.locator(".note.err .btn").all()] == buttons
    assert "You can close the app" not in text(page)


def test_resume_goes_on_and_a_cause_that_still_holds_says_still_paused(show):
    page, api = show(setup=lambda a: a.jobs.update({12: job(12, "paused", "key", items=(("a.jpg", "done"), ("b.jpg", "waiting"), ("c.jpg", "waiting")))}))
    page.wait_for_selector("text=Not allowed: AI_API_KEY was refused at 06:40")
    page.click("button:has-text('Resume')")
    page.wait_for_selector("text=Resumed · 2 pictures to go")
    assert ("POST", "/imports/12/resume") in api.seen and ".note.err" and page.locator(".note.err").count() == 0
    api.jobs[12] = job(12, "paused", "key", items=(("a.jpg", "done"), ("b.jpg", "waiting"), ("c.jpg", "waiting")), at="2099-01-01T07:42:00+01:00")
    page.wait_for_selector("text=Still paused: AI_API_KEY was refused at")
    assert "Resumed ·" not in text(page) and "Tagging is paused and 2 pictures wait." in text(page)


def test_a_resumed_import_is_not_still_paused_for_its_own_resume(show):
    page, api = show(setup=lambda a: a.jobs.update({12: job(12, "paused", "cap")}))
    page.wait_for_selector("text=The monthly cap of 5 EUR is reached")
    page.click("button:has-text('Resume')")
    page.wait_for_selector("text=Resumed ·")
    assert "Still paused" not in text(page)


def test_last_imports_lists_each_with_what_it_made_and_open_shows_one(show):
    page, api = show(setup=lambda a: a.jobs.update({
        3: job(3, "done", items=(("x.jpg", "done"), ("y.jpg", "done"), ("z.jpg", "skipped")), at="2026-12-08T10:00:00+01:00"),
        2: job(2, "done", items=(("w.jpg", "failed"),), at="2026-12-02T10:00:00+01:00")}))
    page.wait_for_selector("text=Last imports")
    body = text(page)
    assert "8 Dec · 3 pictures" in body and "2 ready · 1 skipped" in body and "2 Dec · 1 picture" in body and "1 could not be read" in body
    page.click("text=Open >> nth=1")
    page.wait_for_selector("text=1 picture could not be read")


def test_an_import_still_running_when_the_page_opens_is_picked_up(show):
    page, _ = show(setup=lambda a: a.jobs.update({12: job(12, "running")}))
    page.wait_for_selector("text=Running now")
    assert "1 of 2" in text(page)


def test_on_the_device_there_is_no_cost_and_no_provider_sentence(show):
    page, _ = show(setup=lambda a: a.ai.update(provider="on-device", estimate_per_picture_eur=None))
    pick(page, "a.jpg")
    page.wait_for_selector("text=1 picture chosen.")
    assert "Expected cost" not in text(page) and "goes to" not in text(page)


def test_a_failed_first_load_stays_visible_and_try_again_reloads(browser, server):
    page = browser.new_page()
    api = Api()
    api.ai_fails = 1
    api.jobs[12] = job(12, "running")  # an active import: its polling must not hide the failed load
    page.route(re.compile(r".*/api/v1/(imports|connections).*"), api.handle)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => { document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js'); const {Import} = await import('/import.js');
        render(html`<${Import} token="tok" canEdit=${true} />`, document.getElementById('root')); }""")
    page.wait_for_selector("text=The store could not be read")
    page.wait_for_timeout(300)
    assert "Loading" not in text(page) and "The store could not be read" in text(page)
    page.click("text=Try again")
    page.wait_for_selector("text=Add pictures")
    page.close()


def test_a_finished_import_opened_from_the_list_does_not_say_it_goes_on(show):
    page, _ = show(setup=lambda a: a.jobs.update({3: job(3, "done", items=(("x.jpg", "done"),), at="2026-12-08T10:00:00+01:00")}))
    page.wait_for_selector("text=Last imports")
    page.click("text=Open")
    page.wait_for_selector("text=Running now")
    assert "You can close the app" not in text(page)


def test_the_kind_is_chosen_sent_with_each_file_and_the_result_rows_read_the_counts(show):
    page, api = show()
    assert page.locator("[aria-labelledby=lKind] [aria-pressed=true]").inner_text() == "The AI decides per picture"
    page.click("[aria-labelledby=lKind] >> text=All posters")
    pick(page, "a.jpg", "b.jpg")
    page.click("text=Start the import")
    page.wait_for_selector("text=Running now")
    assert [c for c in api.seen if c[0] == "POST"] == [("POST", "/imports?name=a.jpg&kind=poster"), ("POST", "/imports?name=b.jpg&kind=poster")]
    page.wait_for_selector("text=Mat colour (on the server)")
    row = page.locator("tr:has-text('Need you in Art review')").inner_text()
    assert "4" in row  # two imports, 2 each
