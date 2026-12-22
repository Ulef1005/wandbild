"""Templates in the admin app (#13 slice 4, AD05 and frame 42): the list of templates, the editor with its preview and the
remove confirm. The page runs in Chromium against stubbed routes and is skipped where no browser runs (CI)."""
import copy
import functools
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
def expect(target):
    from playwright.sync_api import expect as check  # no browser in CI: imported where a browser test runs
    return check(target)


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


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


def use(plan, screen, slots, displays=("Hallway",)):
    return {"plan": plan, "screen": screen, "slots": [{"day_type": d, "slot": s} for d, s in slots], "displays": list(displays)}


def shipped(name, art, side, columns, used=()):
    body = {"art": art} if art == "1" else {"art": art, "side": side, "columns": columns}
    return {"id": name.lower().replace(" ", "-"), "name": name, "shipped": True, "body": body, "used_by": list(used)}


class Api:
    def __init__(self, refuse_put=None):
        self.items = [shipped("Art only", "1", None, 0, [use("Hallway", "a", [("School day", "Early")] * 9)]),
                      shipped("Art and the day", "2/3", "left", 1, [use("Hallway", "b", [("School day", "Early"), ("Free day", "Afternoon"), ("School holidays", "Afternoon")])]),
                      {"id": "my-1", "name": "Weekend", "shipped": False, "body": {"art": "3/4", "side": "left", "columns": 1},
                       "used_by": [use("Hallway", "c", [("Free day", "Day"), ("Public holiday", "Day")])]}]
        self.refuse_put, self.seen = refuse_put, []

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        sent = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, sent))
        if tail == "/templates" and request.method == "GET":
            return self.reply(route, {"templates": [{"id": i["id"], "name": i["name"], "shipped": i["shipped"], **i["body"]} for i in self.items]})
        if tail == "/templates" and request.method == "POST":
            made = {"id": "my-2", "name": sent["name"], "shipped": False, "body": sent["body"], "used_by": []}
            self.items.append(made)
            return self.reply(route, made, 201)
        found = next((i for i in self.items if tail == f"/templates/{i['id']}"), None)
        if found is None:
            return route.fulfill(status=404, body="{}")
        if request.method == "GET":
            return self.reply(route, found)
        if request.method == "PUT":
            if self.refuse_put:
                return self.reply(route, {"detail": {"message": "a plan that uses this template would no longer resolve", "used_by": found["used_by"]}}, 409)
            found.update(name=sent["name"], body=sent["body"])
            return self.reply(route, found)
        if request.method == "DELETE":
            self.items.remove(found)
            return self.reply(route, {"id": found["id"], "used_by": found["used_by"]})


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, **options):
        page = browser.new_page(viewport={"width": 1440, "height": 1400})
        pages.append(page)
        api = Api(**options)
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Templates} = await import('/templates.js');
            render(html`<${Templates} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector(".tpl")
        return page, api
    yield make
    for page in pages:
        page.close()


def sent(api, method):
    return [(tail, body) for m, tail, body in api.seen if m == method]


@needs_node
def test_the_body_of_a_form_keeps_what_the_template_check_reads():
    out = subprocess.run(["node", "--input-type=module", "-e", f"""import * as m from '{(ROOT / 'web/templates.js').as_uri()}';
      console.log(JSON.stringify([m.bodyOf({{art: '1', side: 'left', columns: 1}}), m.bodyOf({{art: '2/3', side: 'right', columns: 2}}),
        m.bodyOf({{art: '1/2', side: 'left', columns: 2}}, {{wall: 'x', art: '1/3', area: 'y'}}), m.canHaveTwo('3/4'), m.canHaveTwo('1/3'),
        m.usedByPlan([{{plan: 'Hallway', slots: [{{day_type: 'Free day', slot: 'Day'}}]}}, {{plan: 'Hallway', slots: [{{day_type: 'Public holiday', slot: 'Day'}}]}}, {{plan: 'Attic', slots: [{{day_type: 'Free day', slot: 'Day'}}]}}], ' plan')]));"""],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [{"art": "1"}, {"art": "2/3", "side": "right", "columns": 1}, {"wall": "x", "art": "1/2", "side": "left", "columns": 2},
                                      False, True, "Hallway plan: Free day › Day, Public holiday › Day; Attic plan: Free day › Day"]


def test_the_list_shows_every_template_with_its_use_and_the_first_is_open(show):
    page, _ = show()
    assert page.locator(".tpl b").all_inner_texts() == ["Art only", "Art and the day", "Weekend"]
    texts = page.locator(".tpl .muted").all_inner_texts()
    assert texts == ["Used by 9 slots · Shipped with Wandbild", "Used by 3 slots · Shipped with Wandbild", "Used by 2 slots"]
    assert page.locator(".tpl.cur b").inner_text() == "Art only"
    assert page.locator("#tn").is_disabled() and page.locator(".foot .pri").is_disabled()
    assert "Shipped with Wandbild, it cannot be removed." in page.inner_text(".panel.ed")
    assert page.locator(".tpl").nth(0).locator("button.sm").nth(1).is_disabled()
    assert not page.locator(".tpl").nth(2).locator("button.sm").nth(1).is_disabled()


def test_a_saved_template_opens_with_its_values_and_its_slots(show):
    page, _ = show()
    page.locator(".tpl").nth(2).get_by_text("Edit").click()
    expect(page.locator("#tn")).to_have_value("Weekend")
    assert page.locator("[aria-label='Art and data'] [aria-pressed=true]").inner_text() == "Art 3/4 · Data 1/4"
    assert page.locator("[aria-label='Art on the'] [aria-pressed=true]").inner_text() == "Left"
    assert page.locator("[aria-label='Data columns'] button").nth(1).is_disabled()
    assert "Used by: Free day › Day, Public holiday › Day." in page.inner_text(".panel.ed")


def test_a_new_template_is_saved_with_two_columns_and_listed(show):
    page, api = show()
    page.get_by_text("New template").first.click()
    expect(page.locator("#tn")).to_have_value("")
    page.fill("#tn", "Half and half")
    expect(page.locator(".foot .pri")).to_be_enabled()
    page.get_by_text("Art 1/2 · Data 1/2").click()
    page.locator("[aria-label='Art on the'] button").nth(1).click()
    page.locator("[aria-label='Data columns'] button").nth(1).click()
    assert page.locator(".panel .tpa.cols2 .d").count() == 2
    page.locator(".foot .pri").click()
    page.wait_for_function("document.querySelectorAll('.tpl').length === 4")
    assert sent(api, "POST") == [("/templates", {"name": "Half and half", "body": {"art": "1/2", "side": "right", "columns": 2}})]
    assert page.locator(".tpl.cur b").inner_text() == "Half and half"


def test_a_change_is_sent_whole_and_a_refusal_names_the_slots(show):
    page, api = show(refuse_put=True)
    page.locator(".tpl").nth(2).get_by_text("Edit").click()
    expect(page.locator("#tn")).to_have_value("Weekend")
    page.get_by_text("Art 1/2 · Data 1/2").click()
    page.locator(".foot .pri").click()
    page.wait_for_selector(".note.err")
    assert sent(api, "PUT") == [("/templates/my-1", {"name": "Weekend", "body": {"art": "1/2", "side": "left", "columns": 1}})]
    text = page.inner_text(".note.err")
    assert "no longer resolve" in text and "Hallway: Free day › Day, Public holiday › Day" in text


def test_cancel_puts_the_values_back(show):
    page, api = show()
    page.locator(".tpl").nth(2).get_by_text("Edit").click()
    expect(page.locator("#tn")).to_have_value("Weekend")
    page.fill("#tn", "Other")
    page.get_by_text("Cancel").click()
    assert page.input_value("#tn") == "Weekend" and sent(api, "PUT") == []


def test_removing_a_used_template_asks_in_the_words_of_the_frame(show):
    page, api = show()
    page.locator(".tpl").nth(2).locator("button.del").click()
    expect(page.locator("#tn")).to_have_value("Weekend")
    note = page.locator("[role=alertdialog]")
    assert note.locator("b").inner_text() == "Remove Weekend?"
    assert ("It is used by 2 slots in Hallway plan: Free day › Day, Public holiday › Day. They change to Art only and lose their information "
            "blocks. You can add the template again, but the slots stay on Art only.") in note.inner_text()
    page.get_by_text("Keep it").click()
    assert sent(api, "DELETE") == [] and page.locator("[role=alertdialog]").count() == 0
    page.locator(".tpl").nth(2).locator("button.del").click()
    page.get_by_text("Remove and change 2 slots").click()
    page.wait_for_function("document.querySelectorAll('.tpl').length === 2")
    assert sent(api, "DELETE") == [("/templates/my-1", None)]


def test_family_reads_and_cannot_change_anything(show):
    page, _ = show(can_edit=False)
    assert page.locator("text=New template").count() == 0 and page.locator(".foot").count() == 0 and page.locator("button.del").count() == 0
    page.locator(".tpl").nth(2).get_by_text("Edit").click()
    expect(page.locator("#tn")).to_have_value("Weekend")
    assert page.locator("#tn").is_disabled()


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './templates.js'" in app
    assert "'/templates.js'" in (ROOT / "web/sw.js").read_text()
