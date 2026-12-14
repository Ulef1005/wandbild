"""People in the admin app (#8 slice 3, AD15 to AD17): the list, the Admin's form, the family's read-only view, the
token shown once and removal. Structure checks run everywhere; the browser checks run web/people.js in Chromium against
stubbed routes and are skipped where no browser runs (CI)."""
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/people.js").read_text()


def person(id, name, kind="adult", role="none", colour=None, birthday=None):
    return {"id": id, "name": name, "kind": kind, "colour": colour, "birthday": birthday, "created_at": "2026-12-03T09:00:00+01:00", "role": role}


def test_the_page_keeps_no_token_and_calls_only_the_people_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE, "a new token is shown once, never kept"
    assert set(re.findall(r"api\(token, [`']([^`'$]*)", PAGE)) == {"/people", "/people/"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './people.js'" in app and "page.id === 'people'" in app and "canEdit=${role === 'admin'}" in app
    assert "'/people.js'" in (ROOT / "web/sw.js").read_text()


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
    """Stubbed /api/v1/people."""
    def __init__(self, rows):
        self.rows, self.seen, self.refuse = rows, [], None

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        self.seen.append((request.method, tail, json.loads(request.post_data) if request.post_data else None))
        if request.method == "GET":
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"people": self.rows}))
        if self.refuse:
            return route.fulfill(status=self.refuse, content_type="application/json", body=json.dumps({"detail": "At least one Admin stays."}))
        if request.method == "POST":
            body = json.loads(request.post_data)
            made = {**person(len(self.rows) + 1, body["name"], body["kind"], body["role"], body["colour"], body["birthday"])}
            self.rows.append(made)
            return route.fulfill(status=201, content_type="application/json", body=json.dumps({**made, "token": "wb_TEST-NOT-A-TOKEN"} if made["role"] != "none" else made))
        found = next(row for row in self.rows if tail.endswith(f"/people/{row['id']}"))
        if request.method == "DELETE":
            self.rows.remove(found)
            return route.fulfill(status=200, content_type="application/json", body=json.dumps(found))
        before = found["role"]
        found.update(json.loads(request.post_data))
        minted = {"token": "wb_TEST-NOT-A-TOKEN"} if found["role"] not in (before, "none") else {}
        return route.fulfill(status=200, content_type="application/json", body=json.dumps({**found, **minted}))


@pytest.fixture
def show(browser, server):
    pages = []

    def make(rows, can_edit=True, self_id=None):
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        pages.append(page)
        api = Api(rows)
        page.route(re.compile(r".*/api/v1/people.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async ([canEdit, selfId]) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {People} = await import('/people.js');
            render(html`<${People} token="tok" canEdit=${canEdit} selfId=${selfId} />`, document.getElementById('root'));
        }""", [can_edit, self_id])
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


ROWS = lambda: [person(1, "Alex", role="admin"), person(2, "Sam", role="family", colour="#1F5C70", birthday="1985-05-03"),
                person(3, "Mia", "child", birthday="2016-03-14"), person(4, "Oma Lisi", "guest")]


def test_the_list_names_kind_and_sign_in(show):
    page, _ = show(ROWS())
    texts = page.locator(".dl").all_inner_texts()
    assert [t.replace("\n", "") for t in texts] == ["AlexAdult · Admin", "SamAdult · FamilyTeal", "MiaKid · no sign-in", "Oma LisiGuest · birthday only", "Add a person"]
    assert page.locator(".dl[aria-current=true]").count() == 1 and page.inner_text("h2.first") == "Alex"


def test_an_admin_saves_changes_and_a_new_role_shows_the_token_once(show):
    page, api = show(ROWS())
    page.click("text=Mia")
    page.fill("#pn", "Mia K")
    page.click("[aria-labelledby=lColour] >> text=Plum")
    page.click("button:text-is('Family')")  # the Sign-in range, not the roles table
    page.click("button[type=submit]")
    page.wait_for_function("document.querySelector('h2.first').innerText === 'Mia K'")
    page.wait_for_selector(".note.once")  # Mia now signs in: her token is shown once
    assert api.seen[-2][0] == "PUT" and api.seen[-2][2]["colour"] == "#7A3B57" and api.seen[-2][2]["role"] == "family"


def test_a_new_person_with_a_sign_in_shows_the_token_and_keeps_it_nowhere(show):
    page, api = show(ROWS())
    page.click("text=Add a person")
    assert page.inner_text("h2.first") == "New person"
    page.fill("#pn", "Jonas")
    page.click("[aria-labelledby=lSign-in] >> text=Admin")
    page.click("button[type=submit]")
    page.wait_for_selector(".note.once")
    assert "wb_TEST-NOT-A-TOKEN" in page.inner_text(".note.once") and "Jonas's token" in page.inner_text(".note.once")
    assert [m for m, _, _ in api.seen if m != "GET"] == ["POST"]
    assert page.inner_text("h2.first") == "Jonas"
    assert "wb_TEST" not in page.evaluate("JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])")
    page.click("text=Mia")
    assert page.locator(".note.once").count() == 0


def test_a_refusal_shows_the_servers_sentence(show):
    page, api = show(ROWS())
    api.refuse = 409
    page.click("text=Sam")
    page.click("[aria-labelledby=lSign-in] >> text=No sign-in")
    page.click("button[type=submit]")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == "At least one Admin stays."


def test_remove_asks_first_then_deletes(show):
    page, api = show(ROWS())
    page.click("text=Oma Lisi")
    page.click("text=Remove Oma Lisi")
    assert not [m for m, _, _ in api.seen if m == "DELETE"]
    page.click("text=Yes, remove")
    page.wait_for_function("!document.body.innerText.includes('Oma Lisi')")
    assert [m for m, _, _ in api.seen if m == "DELETE"] == ["DELETE"]


def test_family_reads_and_cannot_change(show):
    page, _ = show(ROWS(), can_edit=False)
    page.click("text=Sam")
    assert page.locator("input, select, button[type=submit]").count() == 0
    assert page.locator("text=Add a person").count() == 0 and page.locator("text=Remove Sam").count() == 0
    text = page.inner_text("dl.meta")
    assert "Teal" in text and "3 May" in text and "Family" in text
    assert "An Admin changes it" in page.inner_text(".ad-main")


def test_no_people_shows_the_empty_panel(show):
    page, _ = show([])
    assert "No people yet" in page.inner_text(".panel.empty")
    page.click(".panel.empty >> text=Add a person")
    assert page.inner_text("h2.first") == "New person"
    page.click("text=Cancel")
    assert "No people yet" in page.inner_text(".panel.empty")


def test_a_later_save_keeps_the_token_note(show):
    page, _ = show(ROWS())
    page.click("text=Mia")
    page.click("[aria-labelledby=lSign-in] >> text=Family")
    page.click("button[type=submit]")
    page.wait_for_selector(".note.once")
    page.fill("#pn", "Mia K")
    page.click("button[type=submit]")  # no new token comes back: the note stays
    page.wait_for_function("document.querySelector('h2.first').innerText === 'Mia K'")
    assert "wb_TEST-NOT-A-TOKEN" in page.inner_text(".note.once")


def test_you_cannot_remove_or_demote_yourself(show):
    page, _ = show(ROWS(), self_id=1)
    assert page.locator("text=Remove Alex").count() == 0
    assert page.locator("[aria-labelledby=lSign-in] button:disabled").count() == 3
    assert "This is you" in page.inner_text(".ad-main")
    page.click("text=Sam")
    assert page.locator("text=Remove Sam").count() == 1


def test_cancel_closes_the_removal_question(show):
    page, _ = show(ROWS())
    page.click("text=Remove Alex")
    assert page.locator("text=Yes, remove").count() == 1
    page.click("text=Cancel")
    assert page.locator("text=Yes, remove").count() == 0


def test_the_word_is_kid_and_the_roles_are_explained_not_compared(show):
    page, _ = show(ROWS())
    page.click("text=Mia")
    assert "Child" not in page.inner_text(".ad-main") and page.locator("[aria-labelledby=lKind] >> text=Kid").count() == 1
    text = page.inner_text(".ad-main")
    assert "This only explains the roles. Nothing here changes a person." in text
    assert "Usually no sign-in. The timetable, birthday and drawings show on the TV." in text
    assert "Sees every screen except API access. Can use Try now on a display." in text
    assert "Sees every screen. Can add, change or remove anything." in text and "At least one Admin always stays." in text


def test_add_a_person_ends_the_list_for_an_admin_only(show):
    page, _ = show(ROWS())
    assert page.locator("aside .dl").last.inner_text() == "Add a person"
    page.click("aside .dl.addp")
    assert page.inner_text("h2.first") == "New person" and page.locator("aside .dl.addp[aria-current=true]").count() == 1
    family, _ = show(ROWS(), can_edit=False)
    assert family.locator("aside .dl.addp").count() == 0


def test_a_save_without_a_token_says_who_is_saved_and_returns_to_the_top(show):
    page, _ = show(ROWS())
    page.click("text=Mia")
    page.evaluate("document.body.style.minHeight = '4000px'; window.scrollTo(0, 800)")
    page.fill("#pn", "Mia K")
    page.click("button[type=submit]")
    page.wait_for_selector("p.done")
    assert page.inner_text("p.done") == "Mia K is saved." and page.evaluate("window.scrollY") == 0
    assert page.locator(".note.once").count() == 0
    page.click("text=Sam")
    assert page.locator("p.done").count() == 0


def test_a_token_note_takes_the_place_of_the_saved_note_and_stands_above_the_list(show):
    page, _ = show(ROWS())
    page.click("text=Mia")
    page.click("[aria-labelledby=lSign-in] >> text=Family")
    page.click("button[type=submit]")
    page.wait_for_selector(".note.once")
    assert page.locator("p.done").count() == 0
    note, listing = page.locator(".note.once").bounding_box(), page.locator("aside").bounding_box()
    assert note["y"] + note["height"] <= listing["y"] + 1


def test_the_admin_that_is_not_a_person_is_named_when_no_adult_is_in_the_list(show):
    page, _ = show([person(3, "Mia", "child")])
    assert "That is not a person: add yourself too if your birthday should be on the TV." in page.inner_text("aside")
    adults, _ = show(ROWS())
    assert adults.locator("aside >> text=That is not a person").count() == 0
    mine, _ = show([person(3, "Mia", "child")], self_id=3)
    assert mine.locator("aside >> text=That is not a person").count() == 0
    reader, _ = show([person(3, "Mia", "child")], can_edit=False)
    assert reader.locator("aside >> text=That is not a person").count() == 0


def test_the_empty_page_says_the_admin_is_not_a_person(show):
    page, _ = show([])
    assert "You are signed in as the first Admin. That is not a person: add yourself too if your birthday should be on the TV." in page.inner_text(".panel.empty")


def test_the_picker_offers_none_and_eleven_filled_colours_and_stores_the_hex(show):
    page, api = show(ROWS())
    page.click("text=Mia")
    names = page.locator("[aria-labelledby=lColour] button").all_inner_texts()
    assert [n.strip() for n in names] == ["None", "Plum", "Raspberry", "Magenta", "Violet", "Blue", "Turquoise", "Teal", "Leaf", "Mustard", "Brown", "Stone"]
    assert page.locator("[aria-labelledby=lColour] button.c").count() == 11 and page.locator("[aria-labelledby=lColour] [aria-pressed=true]").count() == 1
    page.click("[aria-labelledby=lColour] >> text=Raspberry")
    assert page.locator("[aria-labelledby=lColour] [aria-pressed=true]").inner_text().strip() == "Raspberry"
    page.click("button[type=submit]")
    page.wait_for_selector("p.done")
    assert api.seen[-2][2]["colour"] == "#B52B78"


def test_a_colour_the_picker_does_not_know_stays_listed_and_is_kept(show):
    page, api = show([person(1, "Alex", role="admin"), person(2, "Mia", "child", colour="#112233")])
    page.click("text=Mia")
    assert page.locator("[aria-labelledby=lColour] [aria-pressed=true]").inner_text().strip() == "#112233"
    page.fill("#pn", "Mia K")
    page.click("button[type=submit]")
    page.wait_for_selector("p.done")
    assert api.seen[-2][2]["colour"] == "#112233"


def test_a_person_with_a_colour_has_the_half_filled_box_and_one_without_keeps_the_plain_box(show):
    page, _ = show(ROWS())
    assert page.locator(".dl.pc").count() == 1 and page.locator(".dl.pc .col").inner_text() == "Teal"
    assert page.locator(".dl.pc .col").evaluate("el => el.style.getPropertyValue('--c')") == "#1F5C70"
    assert page.locator("aside .dl:not(.pc):not(.addp)").count() == 3
