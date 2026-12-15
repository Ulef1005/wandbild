"""Re-tag in the Vault (#472, frames 126 to 143): the panel before it starts, while it runs and after. The browser checks run
web/retag.js in Chromium against stubbed routes and are skipped where no browser runs (CI)."""
import json
import re
from pathlib import Path

import pytest

from test_vault_client import PNG, browser, cards, server, topics  # noqa: F401  (fixtures)

ROOT = Path(__file__).resolve().parent.parent
PREVIEW = {"tags": [], "new": ["snow", "storm"], "since": 5, "since_at": "2026-12-02T10:00:00+01:00", "pictures": 248, "estimate_eur": 1.74,
           "cap_eur": 5.0, "spent_eur": 1.84, "provider": "anthropic", "model": "m", "leaves_house": True, "mode": "add", "running": None}


def job(state="running", reason=None, done=96, total=248, failed=(), added=None, tags=("snow",)):
    items = [{"id": n, "name": f"x{n}", "state": "done", "error": None, "card_id": f"x{n}"} for n in range(done)]
    items += [{"id": 1000 + n, "name": c, "state": "failed", "error": "x", "card_id": c} for n, c in enumerate(failed)]
    items += [{"id": 2000 + n, "name": f"w{n}", "state": "waiting", "error": None, "card_id": f"w{n}"} for n in range(total - done - len(failed))]
    counts = {"waiting": total - done - len(failed), "working": 0, "done": done, "skipped": 0, "failed": len(failed)}
    return {"id": 7, "source": "retag", "state": state, "pause_reason": reason, "updated_at": "2026-12-15T06:40:00+01:00", "counts": counts, "items": items,
            "retag": {"tags": list(tags), "mode": "add", "added": added or {}}}


class Api:
    def __init__(self):
        self.preview, self.job, self.seen, self.imports, self.start_answer = dict(PREVIEW), None, [], [], None

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1].split("?")[0]
        body = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, body))
        send = lambda status, data: route.fulfill(status=status, content_type="application/json", body=json.dumps(data))  # noqa: E731
        if tail.endswith("/thumb"):
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if tail == "/topics":
            return send(200, {"topics": topics()})
        if tail == "/pictures":
            return send(200, {"pictures": self.cards})
        if tail == "/art-settings":
            return send(503, {"detail": "down"})
        if tail == "/retag/preview":
            return send(200, self.preview)
        if tail == "/retag" and request.method == "POST":
            self.job = self.start_answer or job("queued", done=0, total=len(body.get("card_ids") or self.cards), tags=body["tags"])
            return send(202, self.job)
        if tail == "/imports":
            return send(200, {"imports": self.imports})
        match = re.fullmatch(r"/imports/(\d+)(/stop|/resume)?", tail)
        if match and self.job:
            if match.group(2) == "/stop":
                self.job = {**self.job, "state": "paused", "pause_reason": "stopped"}
            if match.group(2) == "/resume":
                self.job = {**self.job, "state": "queued", "pause_reason": None}
            return send(200, self.job)
        return send(404, {"detail": "no"})


@pytest.fixture
def show(browser, server):  # noqa: F811
    pages = []

    def make(api=None, width=1280, chosen=0):
        api = api or Api()
        api.cards = cards()
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async () => {
            document.body.innerHTML = '<div id="root" class="wb"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Vault} = await import('/vault.js');
            render(html`<${Vault} token="tok" canEdit=${true} />`, document.getElementById('root'));
        }""")
        page.wait_for_selector("h1")
        for n in range(chosen):
            page.locator("article input[type=checkbox]").nth(n).check()
        return page, api
    yield make
    for page in pages:
        page.close()


def texts(page):
    return " | ".join(page.locator(".panel, .note, p.done").all_inner_texts()).replace("\n", " ")


def test_the_new_tags_are_ticked_and_the_cost_and_privacy_lines_come_from_the_server(show):
    page, api = show()
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('Re-tag for new tags')")
    panel = page.locator(".panel")
    assert panel.locator("input[type=checkbox]:checked").count() == 2
    text = panel.inner_text()
    assert "Tags added since the last re-tag on 2 Dec:" in text and "Untick a tag to leave it out." in text
    assert "248 pictures. Expected cost: about 1.74 EUR." in text
    assert "One 1024 px copy of each, EXIF removed, goes to Anthropic, private cards included. 1.84 of 5 EUR are used this month." in text
    assert "Tags are only added, never removed. Change this in Settings, under AI for tagging." in text
    panel.locator("label:has-text('storm') input").uncheck()
    page.click("button:text-is('Start re-tagging')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    assert ("POST", "/retag", {"tags": ["snow"]}) in api.seen


def test_the_first_re_tag_asks_about_every_tag(show):
    api = Api()
    api.preview.update(since=None, since_at=None, new=[])
    page, _ = show(api)
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('The first re-tag: the AI checks every picture against the whole tag list.')")
    page.click("button:text-is('Start re-tagging')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    assert ("POST", "/retag", {"tags": ["winter", "snow", "storm", "sea"]}) in api.seen


def test_no_new_tags_says_so_and_offers_the_tags_page(show):
    api = Api()
    api.preview.update(new=[])
    page, _ = show(api)
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('No tags were added since the last re-tag on 2 Dec.')")
    assert "Add tags in Tags, or select pictures to re-tag them with the whole tag list." in page.inner_text(".panel")
    assert page.locator(".panel a:text-is('Open Tags')").get_attribute("href") == "#/art/tags"
    page.click(".panel button:text-is('Close')")
    assert page.locator(".panel").count() == 0


def test_selected_pictures_are_re_tagged_with_the_whole_list(show):
    page, api = show(chosen=2)
    page.click(".bulk button:text-is('Re-tag')")
    page.wait_for_selector(".panel:has-text('Re-tag 2 selected pictures')")
    text = page.inner_text(".panel")
    assert "The AI checks them against the whole tag list." in text and "2 pictures. Expected cost: about 0.01 EUR." in text
    page.click("button:text-is('Start re-tagging')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    method, path, body = [call for call in api.seen if call[1] == "/retag" and call[0] == "POST"][0]
    assert body["tags"] == ["winter", "snow", "storm", "sea"] and len(body["card_ids"]) == 2


def test_the_re_tag_button_waits_for_a_selection(show):
    page, _ = show()
    assert page.locator(".bulk button:text-is('Re-tag')").is_disabled()


def test_on_the_device_nothing_costs_and_nothing_leaves(show):
    api = Api()
    api.preview.update(provider="on-device", estimate_eur=0.0, leaves_house=False)
    page, _ = show(api)
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('Re-tag for new tags')")
    text = page.inner_text(".panel")
    assert "248 pictures. No cost: the AI runs on the device." in text and "No picture leaves the house." in text
    assert "EUR" not in text and "1024" not in text


def test_replace_mode_says_what_it_removes(show):
    api = Api()
    api.preview.update(mode="replace")
    page, _ = show(api)
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('Replace the AI')")
    assert "Replace the AI's tags is on: tags the AI set that no longer fit are taken off. Tags you set yourself always stay, and so do all tags from before the first re-tag. Change this in Settings, under AI for tagging." in page.inner_text(".panel")


def test_more_than_is_left_of_the_cap_warns_with_the_count_that_fits(show):
    api = Api()
    api.preview.update(spent_eur=4.10)
    page, _ = show(api)
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel .note")
    note = page.inner_text(".panel .note")
    assert "More than is left of the monthly cap" in note and "0.90 EUR is left this month. Re-tagging stops at the cap after about 128 pictures and goes on on 1 " in note
    assert page.locator(".panel a:text-is('Raise the cap')").get_attribute("href") == "#/setup/settings"


def test_it_runs_with_progress_and_what_was_added_and_stop_pauses_it(show):
    api = Api()
    api.preview.update(running=7)
    api.job = job(done=96, added={"Hiking": 2, "Fog": 4, "Bridge": 1})
    page, _ = show(api)
    page.wait_for_selector(".panel:has-text('Re-tagging: 96 of 248 pictures')")
    text = page.inner_text(".panel")
    assert "So far: Fog added to 4, Hiking to 2, Bridge to 1." in text and "You can close the app. Re-tagging goes on." in text
    assert page.locator("progress").get_attribute("value") == "96"
    page.click(".panel button:text-is('Stop')")
    page.wait_for_selector(".panel:has-text('Re-tagging stopped after 96 of 248 pictures')")
    assert "You stopped it. The tags added so far stay. Resume to go on with the other 152." in page.inner_text(".panel")
    page.click(".panel button:text-is('Resume')")
    page.wait_for_selector("p.done:has-text('Resumed · 152 pictures to go')")


@pytest.mark.parametrize("reason,title,text,button", [
    ("key", "Not allowed: AI_API_KEY was refused at", "Re-tagging is paused after 180 of 248 pictures, and 68 wait. Replace the value in Settings, then resume here.", "Replace the value"),
    ("provider", "Anthropic did not answer at", "Re-tagging is paused after 180 of 248 pictures, and 68 wait. Resume in a few minutes.", None),
    ("not_set", "AI for tagging is not set up", "Choose a provider in Settings, under AI for tagging, then resume here.", "Set it up"),
    ("no_price", "The prices of the AI model are missing", "Set the prices in Settings, under AI for tagging, then resume here.", "Set the prices"),
    ("cap", "The monthly cap of 5 EUR is reached", "Re-tagging stopped after 180 of 248 pictures. It goes on on 1 ", "Raise the cap"),
])
def test_every_pause_has_its_note_and_a_resume(show, reason, title, text, button):
    api = Api()
    api.preview.update(running=7)
    api.job = job("paused", reason, done=180)
    page, _ = show(api)
    page.wait_for_selector(".note")
    note = page.inner_text(".note")
    assert title in note and text in note
    assert page.locator(".note button:text-is('Resume')").count() == 1
    if button:
        assert page.locator(f".note a:text-is('{button}')").get_attribute("href") == "#/setup/settings"


def test_it_waits_behind_an_art_import(show):
    api = Api()
    api.preview.update(running=7)
    api.job = job("queued", done=0)
    api.imports = [{"id": 3, "source": "upload", "state": "running", "counts": {"waiting": 20, "working": 1, "done": 3, "skipped": 0, "failed": 0}}]
    page, _ = show(api)
    page.wait_for_selector(".panel:has-text('Re-tagging waits for Art import')")
    assert "Art import is tagging 21 new pictures. Re-tagging starts after it, with 248 pictures." in page.inner_text(".panel")


def test_failed_pictures_are_named_and_can_be_tried_again(show):
    api = Api()
    api.preview.update(running=7)
    api.job = job("running", done=246, failed=("a", "d"), tags=("snow",))
    page, _ = show(api)
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    api.job = {**api.job, "state": "done"}
    page.wait_for_selector(".note:has-text('2 pictures could not be re-tagged')", timeout=6000)
    assert "They stay as they were: Evening Snow, Stormy." in page.inner_text(".note")
    page.click(".note button:text-is('Try them again')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    assert ("POST", "/retag", {"tags": ["snow"], "card_ids": ["a", "d"]}) in api.seen


def test_the_end_of_a_run_over_selected_pictures_says_what_was_added(show):
    api = Api()
    page, _ = show(api, chosen=2)
    page.click(".bulk button:text-is('Re-tag')")
    page.click("button:text-is('Start re-tagging')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    api.job = {**job("done", done=2, total=2), "retag": {"tags": ["snow"], "mode": "add", "added": {"Fog": 1, "Bridge": 1}}}
    page.wait_for_selector("p.done:has-text('Re-tagged 2 of 2 selected pictures')", timeout=6000)
    assert page.inner_text("p.done") == "Re-tagged 2 of 2 selected pictures · Fog added to 1, Bridge to 1"


def test_a_finished_run_gives_way_to_the_next_question(show):
    api = Api()
    api.preview.update(running=7)
    api.job = job("done", done=248)
    page, _ = show(api)
    page.wait_for_selector("p.done:has-text('Re-tagged 248 of 248 pictures')")
    page.click("button:text-is('Re-tag for new tags')")
    page.wait_for_selector(".panel:has-text('Tags added since the last re-tag')")
    assert page.locator("p.done").count() == 0


def test_the_picker_chooses_other_tags_and_counts_them(show):
    """Frame 148: "Choose other tags" opens the list by topic; the count follows the ticks and what is posted is the pick."""
    page, api = show()
    page.click("button:text-is('Re-tag for new tags')")
    page.click(".panel button:text-is('Choose other tags')")
    page.wait_for_selector(".panel:has-text('Choose the tags the AI checks every picture for.')")
    panel = page.locator(".panel")
    assert panel.locator("label:has-text('Select all')").count() == 1 and panel.locator("fieldset").count() >= 1
    assert "248 pictures, 2 of 4 tags. Expected cost: about 1.74 EUR." in panel.inner_text()
    assert "The tag count and the cost change as you tick tags." in panel.inner_text()
    panel.locator("label:has-text('Select all') input").check()
    assert "4 of 4 tags" in panel.inner_text()
    panel.locator("label:has-text('Select all') input").uncheck()
    assert "0 of 4 tags" in panel.inner_text() and panel.locator("button:text-is('Start re-tagging')").is_disabled()
    panel.locator("label:has-text('sea') input").check()
    page.click("button:text-is('Start re-tagging')")
    page.wait_for_selector(".panel:has-text('Re-tagging:')")
    assert ("POST", "/retag", {"tags": ["sea"]}) in api.seen


def test_the_first_re_tag_offers_the_picker_too_and_a_selected_run_does_not(show):
    api = Api()
    api.preview.update(since=None, since_at=None, new=[])
    page, _ = show(api, chosen=1)
    page.click("button:text-is('Re-tag for new tags')")
    assert page.locator(".panel button:text-is('Choose other tags')").count() == 1
    page.click(".panel button:text-is('Cancel')")
    page.click(".bulk button:text-is('Re-tag')")
    page.wait_for_selector(".panel:has-text('selected picture')")
    assert page.locator(".panel button:text-is('Choose other tags')").count() == 0
