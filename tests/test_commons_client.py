"""The Wikimedia Commons tab of Art import (#303, #85 slice 4, AD55, frame 68). The page runs in Chromium against stubbed
routes (skipped where no browser runs, as in CI); the routes themselves are tested in test_art_search_api.py."""
import json
import re
from urllib.parse import parse_qs, urlparse

import pytest

from test_import_client import Api, browser, job, server  # noqa: F401 - the fixtures


def hit(name, vault=None, licence="Public domain", author="Camille Pissarro"):
    return {"id": f"File:{name}.jpg", "title": name, "author": author, "credit": f"{author}, {licence}, via Wikimedia Commons",
            "licence": {"code": "pd", "name": licence, "url": ""}, "source": {"site": "commons", "id": f"File:{name}.jpg", "url": "https://x"},
            "width": 100, "height": 80, "thumb": "https://upload.wikimedia.org/x.jpg", "vault": vault}


class CommonsApi(Api):
    def __init__(self):
        super().__init__()
        self.results = [hit("Boulevard Montmartre"), hit("Storm Clouds", vault="abc"), hit("Flowers", licence="CC0", author="Ambrosius Bosschaert")]
        self.fail = None   # (status, detail) for the search
        self.refuse_id = {}  # id -> detail for the import

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        reply = lambda status, data: route.fulfill(status=status, content_type="application/json", body=json.dumps(data))
        if tail.startswith("/art-search?"):
            self.seen.append((request.method, tail))
            if self.fail:
                return reply(self.fail[0], {"detail": self.fail[1]})
            return reply(200, {"source": "commons", "q": parse_qs(urlparse(tail).query)["q"][0], "results": self.results})
        if tail == "/art-search/import":
            body = json.loads(request.post_data)
            self.seen.append((request.method, tail, body))
            if body["id"] in self.refuse_id:
                return reply(422, {"detail": self.refuse_id[body["id"]]})
            self.next += 1
            self.jobs[self.next] = {**job(self.next, "queued", items=((body["id"], "waiting"),)), "source": "commons"}
            return reply(202, self.jobs[self.next])
        return super().handle(route)


@pytest.fixture
def commons(browser, server):  # noqa: F811
    pages = []

    def make(can_edit=True, setup=None, width=1280):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        api = CommonsApi()
        if setup:
            setup(api)
        page.route(re.compile(r".*/api/v1/(imports|connections|art-search).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Import} = await import('/import.js');
            render(html`<${Import} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("text=Add pictures")
        page.click("[role=tab]:text-is('Wikimedia Commons')")
        page.wait_for_selector("text=Find pictures")
        return page, api
    yield make
    for page in pages:
        page.close()


def text(page):
    return page.inner_text("body")


def search(page, query="Category:Paintings of winter"):
    page.fill("#cq", query)
    page.click("button:text-is('Search')")
    page.wait_for_selector("text=pictures found")


def test_the_tabs_switch_and_nothing_is_searched_until_asked(commons):
    page, api = commons()
    assert page.get_attribute("[role=tab]:text-is('Wikimedia Commons')", "aria-selected") == "true"
    assert "Credit" in text(page) and "The picture page shows the credit. A template with room shows it on the screen." in text(page)
    assert page.is_disabled("button:text-is('Search')") and not [c for c in api.seen if c[1].startswith("/art-search")]
    page.click("[role=tab]:text-is('Your files')")
    assert "Drop pictures or a zip here" in text(page)


def test_a_search_lists_licence_author_and_source_and_marks_what_the_vault_holds(commons):
    page, api = commons()
    search(page)
    body = text(page)
    assert "3 pictures found" in body and "Public domain · Camille Pissarro · Wikimedia Commons" in body and "CC0 · Ambrosius Bosschaert · Wikimedia Commons" in body
    assert page.locator("article.card").count() == 3 and page.locator("article.card:has-text('Storm Clouds') >> text=Already in the vault").count() == 1
    assert page.locator("article.card:has-text('Storm Clouds') input[type=checkbox]").count() == 0
    assert "2 selected. Expected cost: about 0.014 EUR." in body and page.is_enabled("button:text-is('Import the 2 pictures')")
    assert api.seen[-1][1].endswith("source=commons&q=Category%3APaintings%20of%20winter")
    assert page.get_attribute("article.card img", "referrerpolicy") == "no-referrer"


def test_unchecking_a_picture_changes_the_count_and_the_import_sends_only_the_checked_ones(commons):
    page, api = commons()
    search(page)
    page.uncheck("article.card:has-text('Flowers') input")
    assert "1 selected." in text(page) and page.is_enabled("button:text-is('Import the picture')")
    page.click("button:text-is('Import the picture')")
    page.wait_for_selector("text=Running now")
    assert [c for c in api.seen if c[0] == "POST"] == [("POST", "/art-search/import", {"source": "commons", "id": "File:Boulevard Montmartre.jpg"})]
    assert "You can close the app." in text(page)


def test_a_refused_picture_is_named_and_the_rest_goes_on(commons):
    page, api = commons(setup=lambda api: api.refuse_id.update({"File:Flowers.jpg": "the licence cc-by is not one Wandbild imports"}))
    search(page)
    page.click("button:text-is('Import the 2 pictures')")
    page.wait_for_selector("text=1 picture could not be imported")
    assert "From Wikimedia Commons" in page.inner_text("table.t") and "Uploaded" not in page.inner_text("table.t")  # frame 113; own files keep "Uploaded"
    page.click("button:text-is('Show the pictures')")
    assert page.locator("li:has-text('Flowers')").count() == 1 and "the licence cc-by is not one Wandbild imports" in page.locator("li").inner_text()


def test_commons_not_answering_and_a_429_are_said_in_the_note(commons):
    page, api = commons(setup=lambda api: setattr(api, "fail", (502, "The source cannot be reached. Try again later.")))
    page.fill("#cq", "Wave")
    page.click("button:text-is('Search')")
    page.wait_for_selector("text=Wikimedia Commons does not answer.")
    assert "Try again later." in text(page) and "pictures found" not in text(page)
    api.fail = (429, "Commons asks us to wait")
    page.click("button:text-is('Search')")
    page.wait_for_selector("text=Commons asks us to wait")


def test_a_search_with_no_result_says_so_and_a_viewer_cannot_search_or_import(commons):
    page, _ = commons(setup=lambda api: setattr(api, "results", []))
    search(page, "nothing")
    assert "No pictures found" in text(page) and "Check the spelling, or search for a category, for example Category:Paintings of winter." in text(page) and "0 pictures" not in text(page) and page.locator("button:text-is('Import the picture')").count() == 0
    page2, _ = commons(can_edit=False)
    page2.fill("#cq", "x")
    assert page2.is_disabled("button:text-is('Search')")


def test_a_picture_the_server_finds_already_held_is_shown_as_held_and_not_a_failure(commons):
    page, api = commons()
    search(page)
    api.dup = {"File:Flowers.jpg"}
    handle = api.handle

    def patched(route):
        request = route.request
        if request.url.endswith("/art-search/import") and "Flowers" in request.post_data:
            return route.fulfill(status=200, content_type="application/json", body=json.dumps({"card_id": "abc", "added": False, "skipped": "duplicate"}))
        return handle(route)
    page.unroute(re.compile(r".*/api/v1/(imports|connections|art-search).*"))
    page.route(re.compile(r".*/api/v1/(imports|connections|art-search).*"), patched)
    page.click("button:text-is('Import the 2 pictures')")
    page.wait_for_selector("text=Running now")
    assert page.locator("article.card:has-text('Flowers') >> text=Already in the vault").count() == 1
    assert "could not be read" not in text(page) and "could not be imported" not in text(page)


def test_unticked_pictures_stay_unticked_after_an_import_and_a_failed_search_clears_the_old_pictures(commons):
    page, api = commons()
    search(page)
    page.uncheck("article.card:has-text('Flowers') input")
    page.click("button:text-is('Import the picture')")
    page.wait_for_selector("text=Running now")
    assert page.locator("article.card:has-text('Flowers') input").is_checked() is False and "selected" not in text(page)
    api.fail = (502, "The source cannot be reached. Try again later.")
    page.click("button:text-is('Search')")
    page.wait_for_selector("text=Wikimedia Commons does not answer.")
    assert page.locator("article.card").count() == 0


def test_a_signed_out_search_says_what_the_server_says_not_that_commons_is_down(commons):
    page, _ = commons(setup=lambda api: setattr(api, "fail", (401, "Sign in again")))
    page.fill("#cq", "x")
    page.click("button:text-is('Search')")
    page.wait_for_selector("text=Sign in again")
    assert "does not answer" not in text(page)
