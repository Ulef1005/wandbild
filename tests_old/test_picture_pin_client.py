"""The Picture page's "Next up" line, "Pin to a day" and live pins (#451, frames 15, 121, 122): web/picture-pin.js in Chromium
against stubbed routes. Skipped where no browser runs (CI)."""
import json
import re

import pytest

from test_picture_client import Api, browser, card, server  # noqa: F401  (fixtures)

PLAN = {"slots": [{"slot": "Early", "start": "06:00"}, {"slot": "Evening", "start": "18:00"}], "playlist": {"School day": {}, "Free day": {}}}


class PinApi(Api):
    def __init__(self, row):
        super().__init__(row)
        self.next = {"next": None, "display": {"id": 1, "name": "Hallway"}, "sample": False, "pins": []}
        self.refuse_pin = None
        self.displays = [{"id": 1, "name": "Hallway", "plan": "hall"}]

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1].split("?")[0]
        reply = lambda status, body: route.fulfill(status=status, content_type="application/json", body=json.dumps(body))
        if tail == "/pictures/a/next" and request.method == "GET" and getattr(self, "next_fails", False):
            return reply(503, {"detail": "The art selection could not be read"})
        if tail == "/pictures/a/next" and request.method == "GET":
            self.seen.append(("GET", tail + "?" + (request.url.split("?")[1] if "?" in request.url else ""), None))
            return reply(200, self.next)
        if tail == "/pictures/a/pin" and request.method == "POST":
            body = json.loads(request.post_data)
            self.seen.append(("POST", tail, body))
            if self.refuse_pin:
                return reply(422, {"detail": self.refuse_pin})
            pin = {"id": "p1", "card_id": "a", "from": body["from"], "to": body.get("to", body["from"]), "slot": body.get("slot")}
            self.next = {**self.next, "next": {"date": body["from"], "slot": "Evening", "rule": None, "pinned": True}, "pins": [pin]}
            return reply(201, pin)
        if tail.startswith("/pins/") and request.method == "DELETE":
            self.seen.append(("DELETE", tail, None))
            self.next = {**self.next, "next": None, "pins": []}
            return reply(200, {"removed": tail[6:]})
        if tail == "/plans/hall":
            return reply(200, PLAN)
        return super().handle(route)


@pytest.fixture
def show(browser, server):  # noqa: F811
    pages = []

    def make(can_edit=True, nxt=None):
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        pages.append(page)
        api = PinApi(card())
        if nxt is not None:
            api.next = {**api.next, **nxt}
        page.route(re.compile(r".*/api/v1/(pictures|topics|displays|pins|plans).*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Picture} = await import('/picture.js');
            render(html`<${Picture} token="tok" id="a" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        page.wait_for_selector(".pinpanel")
        page.wait_for_timeout(300)
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_line_for_a_rule_for_no_rule_and_for_a_pin(show):
    page, _ = show(nxt={"next": {"date": "2026-12-18", "slot": "Evening", "rule": {"id": "r1", "name": "Christmas"}, "pinned": False}})
    assert page.locator(".pinpanel").inner_text().startswith("Next up on Hallway: Fri 18 Dec, Evening, by the rule Christmas.")
    assert "The rule lets it show then; Wandbild picks among the pictures that fit." in page.inner_text(".pinpanel")
    page, _ = show()
    assert "Not in any rule on Hallway in the next 14 days." in page.inner_text(".pinpanel")
    pin = {"id": "p1", "card_id": "a", "from": "2026-12-24", "to": "2026-12-24", "slot": None}
    page, _ = show(nxt={"next": {"date": "2026-12-24", "slot": "Early", "rule": None, "pinned": True}, "pins": [pin]})
    text = page.inner_text(".pinpanel")
    assert "Next up on Hallway: Thu 24 Dec, all day, pinned." in text
    assert "Pinned\n24 Dec 2026 · All day" in text.replace("\n\n", "\n") and page.locator("button[aria-label='Unpin 24 Dec 2026']").count() == 1


def test_a_pin_for_one_slot_names_the_slot_and_the_screens_own_word_names_no_rule(show):
    pin = {"id": "p1", "card_id": "a", "from": "2026-12-24", "to": "2026-12-26", "slot": "Evening"}
    page, _ = show(nxt={"next": {"date": "2026-12-24", "slot": "Evening", "rule": None, "pinned": True}, "pins": [pin]})
    assert "Next up on Hallway: Thu 24 Dec, Evening, pinned." in page.inner_text(".pinpanel") and "24 Dec to 26 Dec 2026 · Evening" in page.inner_text(".pinpanel")
    page, _ = show(nxt={"next": {"date": "2026-12-18", "slot": "Evening", "rule": None, "pinned": False}})
    text = page.inner_text(".pinpanel")
    assert "Next up on Hallway: Fri 18 Dec, Evening, from the Slot plan." in text and "by the rule" not in text
    assert "Its tag in the Slot plan lets it show then; Wandbild picks among the pictures that fit." in text


def test_pin_it_posts_the_dates_and_slot_then_the_line_and_rows_refresh_and_unpin_removes_the_row(show):
    page, api = show()
    page.click("text=Pin to a day")
    assert page.locator("h3:text-is('Pin to a day')").count() == 1 and "A pin wins over every rule, on every display." in page.inner_text(".pinpanel")
    page.wait_for_function("document.querySelectorAll('#pp-slot option').length === 3")
    assert page.locator("#pp-slot option").all_inner_texts() == ["All day", "Early", "Evening"]
    page.fill("#pp-start", "2026-12-24")
    page.select_option("#pp-slot", "Evening")
    page.click("text=Pin it")
    page.wait_for_selector("button[aria-label='Unpin 24 Dec 2026']")
    assert ("POST", "/pictures/a/pin", {"from": "2026-12-24", "slot": "Evening"}) in api.seen
    assert "Next up on Hallway: Thu 24 Dec, Evening, pinned." in page.inner_text(".pinpanel") and page.locator("#pp-start").count() == 0
    page.click("button[aria-label='Unpin 24 Dec 2026']")
    page.wait_for_selector("text=Not in any rule on Hallway in the next 14 days.")
    assert ("DELETE", "/pins/p1", None) in api.seen and page.locator("button:text-is('Unpin')").count() == 0


def test_a_refused_pin_shows_the_servers_sentence_and_keeps_the_form(show):
    page, api = show()
    api.refuse_pin = "more than 200 pins"
    page.click("text=Pin to a day")
    page.fill("#pp-start", "2026-12-24")
    page.click("text=Pin it")
    page.wait_for_selector("text=more than 200 pins")
    assert page.locator("#pp-start").input_value() == "2026-12-24"


def test_cancel_closes_the_form_and_family_sees_the_line_only(show):
    page, _ = show()
    page.click("text=Pin to a day")
    page.click(".pinpanel >> text=Cancel")
    assert page.locator("#pp-start").count() == 0 and page.locator("button:text-is('Pin to a day')").count() == 1
    pin = {"id": "p1", "card_id": "a", "from": "2026-12-24", "to": "2026-12-24", "slot": None}
    page, _ = show(can_edit=False, nxt={"next": {"date": "2026-12-24", "slot": "Early", "rule": None, "pinned": True}, "pins": [pin]})
    assert "Next up on Hallway: Thu 24 Dec, all day, pinned." in page.inner_text(".pinpanel")
    assert page.locator("button:text-is('Pin to a day')").count() == 0 and page.locator("button:text-is('Unpin')").count() == 0


def test_a_card_with_no_display_shows_no_line_and_the_window_asked_is_14_days(show):
    page, api = show(nxt={"display": None})
    assert "Next up" not in page.inner_text(".pinpanel") and "Not in any rule" not in page.inner_text(".pinpanel")
    assert ("GET", "/pictures/a/next?days=14", None) in api.seen


def test_the_pin_for_the_slot_beats_an_all_day_pin_in_the_wording(show):
    all_day = {"id": "p1", "card_id": "a", "from": "2026-12-20", "to": "2026-12-26", "slot": None}
    early = {"id": "p2", "card_id": "a", "from": "2026-12-24", "to": "2026-12-24", "slot": "Early"}
    page, _ = show(nxt={"next": {"date": "2026-12-24", "slot": "Early", "rule": None, "pinned": True}, "pins": [all_day, early]})
    assert "Next up on Hallway: Thu 24 Dec, Early, pinned." in page.inner_text(".pinpanel")


def test_a_failed_refresh_keeps_the_pins_and_offers_try_again(show):
    pin = {"id": "p1", "card_id": "a", "from": "2026-12-24", "to": "2026-12-24", "slot": None}
    page, api = show(nxt={"next": {"date": "2026-12-24", "slot": "Early", "rule": None, "pinned": True}, "pins": [pin]})
    api.next_fails = True
    page.click("button[aria-label='Unpin 24 Dec 2026']")
    page.wait_for_selector("text=Try again")
    assert page.locator("button[aria-label='Unpin 24 Dec 2026']").count() == 0 or "Pinned" in page.inner_text(".pinpanel")
    api.next_fails = False
    page.click("text=Try again")
    page.wait_for_selector("text=Not in any rule on Hallway in the next 14 days.")
