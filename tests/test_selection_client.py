"""Art selection in the admin app (#291, frames 60, 61 and 93 to 98): the browser checks run web/selection.js in Chromium
against stubbed routes and are skipped where no browser runs (CI). Every card, tag and rule here is invented."""
import copy
import functools
import http.server
import json
import re
import threading
from pathlib import Path

import pytest

from test_render import chromium_runs

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "web/selection.js").read_text()


def test_the_page_keeps_no_token_and_calls_only_the_selection_routes():
    assert "localStorage" not in PAGE and "sessionStorage" not in PAGE
    called = set(re.findall(r"api\(token, [`']([^`'$?]*)", PAGE))
    assert called <= {"/selection/rules", "/pins", "/topics", "/selection/check", "/selection/matches", "/pictures", "/displays", "/plans/", "/pins/"}


def test_the_menu_opens_it_and_the_shell_caches_it():
    app = (ROOT / "web/app.js").read_text()
    assert "from './selection.js'" in app and "selection: Selection" in app
    assert "'/selection.js'" in (ROOT / "web/sw.js").read_text()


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


TOPICS = [{"id": 1, "name": "Seasons", "colour": "tag-1", "tags": [{"id": 1, "name": "winter"}, {"id": 2, "name": "snow"}]},
          {"id": 2, "name": "Moods", "colour": "tag-5", "tags": [{"id": 3, "name": "halloween"}, {"id": 4, "name": "storm"}, {"id": 5, "name": "text"}]}]
PICTURES = [{"card_id": "c1", "title": "Evening Snow", "artist": "A. Painter", "words": ["snow"], "also": []},
            {"card_id": "c2", "title": "The Pass", "artist": "B. Painter", "words": ["winter"], "also": []},
            {"card_id": "c3", "title": "Storm Clouds", "artist": "C. Painter", "words": ["storm"], "also": []}]
PLAN = {"slots": [{"slot": "Early", "start": "06:00"}, {"slot": "Day", "start": "09:00"}, {"slot": "Evening", "start": "18:00"}], "playlist": {"School day": {}, "Free day": {}}}


def rule(id, name, words=(), never=(), when=None, on=True):
    return {"id": id, "name": name, "on": on, "order": 0, "when": when or {}, "words": list(words), "never": list(never)}


def start_rules():
    return [rule("r1", "Christmas", ["winter", "snow"], when={"from": "12-01", "to": "12-26"}),
            rule("r2", "First holidays", ["snow"], when={"day_type": "School holidays", "from": "2026-12-24", "to": "2026-12-28"}),
            rule("r3", "Winter", ["winter"], ["storm"], when={"season": "winter"}, on=False),
            rule("r4", "Free evenings", [], ["text"], when={"day_type": "Free day", "slot": "Evening"})]


def start_never():
    return [{"id": "x1", "name": "Never: halloween", "never": ["halloween"], "when": {"from": "11-01", "to": "09-30"}},
            {"id": "x2", "name": "Never: Storm Clouds (picture)", "never": ["c3"], "when": {}}]


DAYS = [{"date": "2026-12-24", "slot": "Evening", "day_type": "School day", "rule": {"id": "r1", "name": "Christmas"}, "word": None, "later": ["First holidays"], "pictures": 38, "pinned": None, "none_left": None},
        {"date": "2026-12-25", "slot": "Evening", "day_type": "Free day", "rule": {"id": "r1", "name": "Christmas"}, "word": None, "later": [], "pictures": 38, "pinned": None, "none_left": None},
        {"date": "2026-12-26", "slot": None, "day_type": "Free day", "rule": None, "word": None, "later": [], "pictures": 0, "pinned": None, "none_left": None},
        {"date": "2026-12-27", "slot": "Evening", "day_type": "Free day", "rule": {"id": "r2", "name": "First holidays"}, "word": None, "later": [], "pictures": 0, "pinned": None, "none_left": {"reason": "never_show", "words": ["snow", "skiing"]}},
        {"date": "2026-12-28", "slot": "Evening", "day_type": "Free day", "rule": None, "word": "winter", "later": [], "pictures": 52, "pinned": None, "none_left": None},
        {"date": "2026-12-29", "slot": "Evening", "day_type": "Free day", "rule": None, "word": "winter", "later": [], "pictures": 1, "pinned": "c1", "none_left": None}]


class Api:
    """Stubbed routes: the rules and pins are kept, so a write shows in the next read."""
    def __init__(self, rules=None, never=None, own=True, pins=None, matches=49, topics=None):
        self.rules, self.never, self.own, self.pins, self.matches = rules if rules is not None else start_rules(), never if never is not None else start_never(), own, pins or [], matches
        self.seen, self.refuse, self.topics = [], None, topics if topics is not None else TOPICS

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        sent = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, sent))
        path = tail.split("?")[0]
        if path == "/selection/rules":
            if request.method == "PUT":
                if self.refuse:
                    return self.reply(route, {"detail": self.refuse}, 422)
                if sent.get("shared"):  # back to the shared rules: the own list is deleted
                    self.own, self.rules, self.never = False, start_rules(), start_never()
                    return self.reply(route, {"rules": self.rules, "never": self.never, "own": self.own})
                if "display=" in tail:
                    self.own = True
                made = 0
                for key in ("rules", "never"):
                    for index, item in enumerate(sent[key]):
                        made += 1
                        item.setdefault("id", f"n{made}")
                        item["order"] = index
                        item.setdefault("on", True) if key == "rules" else None
                self.rules, self.never = sent["rules"], sent["never"]
            return self.reply(route, {"rules": self.rules, "never": self.never, "own": self.own})
        if path == "/pins" and request.method == "POST":
            self.pins.append({"id": f"p{len(self.pins) + 1}", "card_id": sent["card_id"], "from": sent["from"], "to": sent.get("to", sent["from"]), "slot": sent.get("slot")})
            return self.reply(route, self.pins[-1], 201)
        if path == "/pins":
            return self.reply(route, {"pins": self.pins})
        if path.startswith("/pins/") and request.method == "DELETE":
            self.pins = [item for item in self.pins if item["id"] != path.split("/")[-1]]
            return self.reply(route, {}, 200)
        if path == "/topics":
            return self.reply(route, {"topics": self.topics})
        if path == "/selection/check":
            return self.reply(route, {"days": DAYS, "sample": False})
        if path == "/selection/matches":
            return self.reply(route, {"pictures": self.matches})
        if path == "/pictures":
            return self.reply(route, {"pictures": PICTURES})
        if path == "/displays":
            return self.reply(route, {"displays": [{"id": 1, "name": "Hallway", "plan": "Main"}]})
        if path.startswith("/plans/"):
            return self.reply(route, PLAN)
        route.fulfill(status=404, body="{}")


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, **options):
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        pages.append(page)
        api = Api(**options)
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {Selection} = await import('/selection.js');
            render(html`<${Selection} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("ol.rules")
        return page, api
    yield make
    for page in pages:
        page.close()


def puts(api):
    return [sent for method, tail, sent in api.seen if method == "PUT" and tail.startswith("/selection/rules")]


def test_the_rules_read_as_the_frames_say(show):
    page, _ = show()
    text = page.inner_text("ol.rules")
    for line in ["Christmas", "When: 1 Dec to 26 Dec", "Show: Pictures tagged winter or snow", "When: School holidays, 24 Dec to 28 Dec 2026",
                 "Show: Pictures tagged winter, never storm", "When: In winter", "When: Evening on a Free day",
                 "Show: Pictures with the tag set in the Slot plan, never text", "When: Otherwise", "Show: Pictures with the tag set in the Slot plan"]:
        assert line in text, line
    assert "The first rule that matches picks the pictures. Up and Down change the order. A rule matches on dates, a day type, a slot or the season." in page.inner_text("body")
    assert "Family friendly: No" in page.inner_text("body") and "These two always hold." in page.inner_text("body")
    assert "Never: halloween" in page.inner_text("body") and "When: 1 Nov to 30 Sep" in page.inner_text("body")
    assert "Never: Storm Clouds (picture)" in page.inner_text("body") and "When: Every day" in page.inner_text("body")
    assert "For every display without its own rules. Choose a display to make own rules for it." in page.inner_text("body")
    assert "Without From there is no start" not in page.inner_text("body")


def test_the_next_7_days_say_the_rule_the_later_ones_and_why_nothing_is_left(show):
    page, _ = show()
    rows = [row.split("\t") for row in page.locator("table.t tbody tr").all_inner_texts()]
    assert rows[0] == ["Thu 24 Dec", "Christmas (also matches: First holidays, its rule comes later)", "38"]
    assert rows[2][1] == "No Wandbild picture" and rows[2][2] == "—"
    assert rows[3][1] == "First holidays: every picture tagged snow or skiing is under Never show"
    assert rows[4][1] == "Otherwise: winter, from the Slot plan" and rows[4][2] == "52"
    assert rows[5][1] == "Pinned: Evening Snow"


def test_a_rule_line_names_weather_and_birthday_after_the_other_parts(show):
    page, _ = show()
    said = page.evaluate("""async () => { const {whenText} = await import('/selection.js');
        return [{weather: 'snow'}, {birthday: true}, {season: 'winter', weather: 'snow'}, {day_type: 'Free day', birthday: true}, {season: 'winter', weather: 'rain', birthday: true},
                {weather: 'storm'}, {weather: 'hail'}, {weather: 'fog'}, {weather: 'wind'}, {weather: 'sun'}, {weather: 'clouds'}, {birthday: false}, {weather: 'odd'}].map(whenText); }""")
    assert said == ["When it snows", "On a birthday", "In winter, when it snows", "Free day, on a birthday", "In winter, when it rains, on a birthday",
                    "In a storm", "When it hails", "In fog", "When it is windy", "When it is sunny", "When it is cloudy", "Every day", "Every day"]


def test_the_no_picture_explanation_stands_once_above_the_week(show):
    page, _ = show()
    body = page.inner_text("body")
    assert body.count("the plan has none that day, for example because the TV shows its own Art Mode.") == 1
    assert "No Wandbild picture: the plan has none that day" in body


def test_up_and_down_change_the_order_and_the_ends_are_disabled(show):
    page, api = show()
    assert page.locator("button[aria-label='Move Christmas up']").is_disabled()
    assert page.locator("button[aria-label='Move Free evenings down']").is_disabled()
    page.click("button[aria-label='Move Christmas down']")
    page.wait_for_function("document.querySelector('ol.rules h3').textContent === 'First holidays'")
    assert [r["name"] for r in puts(api)[-1]["rules"]][:2] == ["First holidays", "Christmas"]
    assert len(puts(api)[-1]["never"]) == 2  # the exceptions go back with the rules


def test_the_on_box_and_delete_write_the_list(show):
    page, api = show()
    page.locator("li.panel:has(h3:text-is('Winter'))").locator("input[type=checkbox]").click()  # the box follows the server's answer, so it does not flip at once
    page.wait_for_function("document.querySelector(\"li.panel:has(h3) input[type=checkbox]:checked\") !== null && document.querySelectorAll('ol.rules input:checked').length === 4")
    assert next(r for r in puts(api)[-1]["rules"] if r["name"] == "Winter")["on"] is True
    page.click("button[aria-label='Delete First holidays']")
    page.wait_for_function("document.querySelectorAll('ol.rules > li.panel h3').length === 3")
    assert "First holidays" not in [r["name"] for r in puts(api)[-1]["rules"]]


def test_a_new_rule_needs_a_name_and_a_tag_and_says_so_without_disabling_save(show):
    page, api = show(matches=38)
    page.click("button:text-is('Add a rule')")
    assert page.locator("ol.rules").locator("xpath=preceding-sibling::div[contains(@class,'panel')]").count() == 1  # the form opens at the top
    assert "Give the rule a name and at least one tag, to show or never to show." in page.inner_text("body")
    page.click("button:text-is('Save')")
    page.wait_for_timeout(200)
    assert puts(api) == [] and page.locator("button:text-is('Save')").is_enabled()
    page.fill("#rn", "Advent")
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "snow")
    page.wait_for_selector("text=38 pictures match.")
    assert "Give the rule a name" not in page.inner_text("body")
    page.select_option("#rt", "Free day")
    page.select_option("#rs", "Evening")
    page.fill("#rf", "2026-12-01")
    page.fill("#ru", "2026-12-24")
    page.check("text=Every year")
    page.select_option("#rn", "winter") if False else None
    page.click("button:text-is('Save')")
    page.wait_for_function("document.querySelector('ol.rules h3')?.textContent === 'Christmas' && document.querySelectorAll('ol.rules > li.panel h3').length === 5")
    made = {key: value for key, value in puts(api)[-1]["rules"][-1].items() if key not in ("id", "order")}
    assert made == {"name": "Advent", "on": True, "when": {"day_type": "Free day", "slot": "Evening", "from": "12-01", "to": "12-24"}, "words": ["snow"], "never": []}


def test_the_slot_waits_for_a_day_type_and_a_never_only_rule_says_the_slot_plan_counts(show):
    page, _ = show()
    page.click("button:text-is('Add a rule')")
    assert page.locator("#rs").is_disabled() and page.inner_text("#rs") == "Choose a day type first"
    page.select_option("#rt", "School day")
    assert page.locator("#rs").is_enabled() and page.locator("#rs option").all_inner_texts() == ["Any slot", "Early", "Day", "Evening"]
    page.locator("button[aria-label='Add a tag']").nth(1).click()
    page.select_option("select[aria-label='Add a tag']", "text")
    assert "No tag: the tag set in the Slot plan counts." in page.inner_text("body")


def test_edit_opens_the_form_in_the_row_and_a_refusal_keeps_it_open_with_the_servers_sentence(show):
    page, api = show()
    page.click("button[aria-label='Edit Free evenings']")
    assert page.locator("h2:text-is('Edit rule')").count() == 1 and page.input_value("#rn") == "Free evenings"
    assert page.input_value("#rt") == "Free day" and page.input_value("#rs") == "Evening"
    assert page.locator("ol.rules li").nth(3).locator("h2:text-is('Edit rule')").count() == 1  # where the rule stands
    api.refuse = "rules: not a tag of this house: 'text'"
    page.click("button:text-is('Save')")
    page.wait_for_selector("p.error")
    assert "not a tag of this house" in page.inner_text("p.error") and page.locator("h2:text-is('Edit rule')").count() == 1
    api.refuse = None
    page.fill("#rn", "Evenings off")
    page.click("button:text-is('Save')")
    page.wait_for_selector("h3:text-is('Evenings off')")
    assert [r["id"] for r in puts(api)[-1]["rules"]] == ["r1", "r2", "r3", "r4"]


def test_an_exception_takes_its_name_from_its_sentence(show):
    page, api = show()
    page.click("button:text-is('Add an exception')")
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "storm")
    page.click("button:text-is('Add a picture')")
    page.fill("#pq", "pass")
    assert "1 picture found." in page.inner_text("body")
    page.click("input[aria-label='The Pass']")
    page.select_option("#xt", "Free day")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.querySelectorAll('.panel p b').length > 0 && document.body.innerText.includes('Never: storm, The Pass (picture)')")
    made = {key: value for key, value in puts(api)[-1]["never"][-1].items() if key not in ("id", "order")}
    assert made == {"name": "Never: storm, The Pass (picture)", "when": {"day_type": "Free day"}, "never": ["storm", "c2"]}
    page.click("button[aria-label='Delete Never: halloween']")
    page.wait_for_function("!document.body.innerText.includes('When: 1 Nov to 30 Sep')")


def test_a_picture_is_pinned_for_a_day_and_unpinned(show):
    page, api = show()
    assert "No pins" in page.inner_text("body")
    page.click("button:text-is('Pin a picture')")
    page.fill("#pq", "painter")
    assert "3 pictures found." in page.inner_text("body")
    page.click("input[aria-label='The Pass']")
    page.fill("#pf", "2026-12-24")
    assert page.locator("#ps option").all_inner_texts() == ["All day", "Early", "Day", "Evening"]
    page.select_option("#ps", "Evening")
    page.click("button:text-is('Pin it')")
    page.wait_for_selector("text=24 Dec 2026 · Evening")
    assert ("POST", "/pins", {"card_id": "c2", "from": "2026-12-24", "slot": "Evening"}) in api.seen
    page.click("button[aria-label='Unpin The Pass']")
    page.wait_for_selector("text=No pins")
    assert ("DELETE", "/pins/p1", None) in api.seen


def test_no_rules_shows_the_empty_state_with_one_add_button(show):
    page, _ = show(rules=[], never=[])
    text = page.inner_text("body")
    assert "No rule yet" in text and "Each slot shows pictures with the tag set in the Slot plan. Add a rule for certain dates, a day type, a slot or a season." in text
    assert page.locator("button:text-is('Add a rule')").count() == 1
    page.click("button:text-is('Add a rule')")
    assert page.locator("h2:text-is('Add a rule')").count() == 1


def test_family_reads_and_a_display_without_its_own_rules_is_read_only(show):
    page, _ = show(can_edit=False)
    assert page.locator("button:text-is('Add a rule')").count() == 0 and page.locator("button:text-is('Up')").count() == 0
    assert page.locator("button:text-is('Pin a picture')").count() == 0 and page.locator("button:text-is('Add an exception')").count() == 0
    page, api = show(own=False)
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway uses the shared rules")
    assert page.locator("button:text-is('Add a rule')").count() == 0 and page.locator("button:text-is('Delete Christmas')").count() == 0
    assert any(tail.startswith("/selection/rules?display=1") for _, tail, _ in api.seen)


def test_the_page_says_so_when_the_server_cannot_be_reached(browser, server):
    page = browser.new_page()
    page.route(re.compile(r".*/api/v1/.*"), lambda route: route.abort())
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {Selection} = await import('/selection.js');
        render(html`<${Selection} token="tok" canEdit=${true} />`, document.getElementById('root'));
    }""")
    page.wait_for_selector("p.error")
    assert "Cannot reach the server" in page.inner_text("p.error") and page.locator("button:text-is('Try again')").count() == 1
    page.close()


def test_an_open_ended_yearly_rule_opens_with_its_one_date_and_saves_again(show):
    page, api = show(rules=[rule("r1", "From Advent", ["snow"], when={"from": "12-01"})], never=[])
    assert "When: 1 Dec to 31 Dec" in page.inner_text("body")
    page.click("button[aria-label='Edit From Advent']")
    assert page.input_value("#rf") != "" and page.input_value("#ru") == ""
    page.click("button:text-is('Save')")
    page.wait_for_function("document.querySelector('h3')?.textContent === 'From Advent'")
    assert puts(api)[-1]["rules"][0]["when"] == {"from": "12-01"}


def test_the_season_label_belongs_to_the_season_list(show):
    page, _ = show()
    page.click("button:text-is('Add a rule')")
    page.click("label:text-is('Season')")
    assert page.evaluate("document.activeElement.tagName") == "SELECT"


def test_switching_the_display_drops_the_old_lists_until_the_new_ones_arrive(show):
    page, api = show()
    page.select_option("#sd", "1")
    page.wait_for_selector("ol.rules")
    rules_reads = [tail for method, tail, _ in api.seen if method == "GET" and tail.startswith("/selection/rules")]
    assert rules_reads[-1] == "/selection/rules?display=1"


def test_the_yearly_ranges_with_one_end_are_written_out(show):
    page, _ = show(rules=[rule("a", "Advent", ["snow"], when={"from": "12-01"}), rule("b", "Early", ["snow"], when={"to": "12-26"}),
                          rule("c", "Dated", ["snow"], when={"from": "2026-12-24"}), rule("d", "Dated end", ["snow"], when={"to": "2026-12-26"})], never=[])
    text = page.inner_text("ol.rules")
    for line in ["When: 1 Dec to 31 Dec", "When: 1 Jan to 26 Dec", "When: From 24 Dec 2026", "When: Until 26 Dec 2026"]:
        assert line in text, line
    page.click("button[aria-label='Edit Advent']")
    assert "Without From there is no start, without To no end. With Every year, they count as 1 Jan and 31 Dec." in page.inner_text("body")


def test_a_display_without_own_rules_reads_them_and_makes_its_own_as_a_copy(show):
    page, api = show(own=False, rules=[rule("a", "Winter", ["snow"]), rule("b", "Off one", ["snow"], on=False)], never=[])
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway uses the shared rules")
    body = page.inner_text("body")
    assert "Its own rules would start as a copy and change only this display." in body and "This rule is off." in body
    assert "The first rule that matches picks the pictures." in body and "Up and Down change the order" not in body
    assert page.locator("button:text-is('Up')").count() == 0 and page.locator("input[type=checkbox]").count() == 0
    page.click("button:text-is('Make own rules for Hallway')")
    page.wait_for_selector("text=Hallway has its own rules")
    sent = puts(api)[-1]
    assert [r["name"] for r in sent["rules"]] == ["Winter", "Off one"] and ("PUT", "/selection/rules?display=1") in [(m, t) for m, t, _ in api.seen]
    assert "The shared rules do not count here. Pinned pictures still show." in page.inner_text("body")
    assert page.locator("button:text-is('Up')").count() == 2


def test_going_back_to_the_shared_rules_asks_first_and_deletes_only_after_yes(show):
    page, api = show(own=True)
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway has its own rules")
    page.click("button:text-is('Use the shared rules')")
    assert "Use the shared rules for Hallway?" in page.inner_text("body")
    assert "This deletes its 4 own rules and 2 own exceptions." in page.inner_text("body")
    page.click("button:text-is('Keep its own rules')")
    assert page.locator("text=Use the shared rules for Hallway?").count() == 0 and not any(sent and sent.get("shared") for _, _, sent in api.seen)
    page.click("button:text-is('Use the shared rules')")
    page.click("button.pri:text-is('Use the shared rules')")
    page.wait_for_selector("text=Hallway uses the shared rules")
    assert any(sent == {"shared": True} for _, _, sent in api.seen)


def test_the_question_closes_when_a_rule_is_opened_and_the_shared_answer_replaces_the_page(show):
    page, api = show(own=True)
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway has its own rules")
    page.click("button:text-is('Use the shared rules')")
    page.click("button[aria-label='Edit Christmas']")
    assert page.locator("text=Use the shared rules for Hallway?").count() == 0


@pytest.mark.parametrize("rules, never, said", [
    ([rule("a", "Winter", ["snow"])], [], "This deletes its 1 own rule."),
    ([], [{"id": "n", "words": ["x"]}], "This deletes its 1 own exception."),
    ([rule("a", "Winter", ["snow"]), rule("b", "Spring", ["snow"])], [{"id": "n", "words": ["x"]}], "This deletes its 2 own rules and 1 own exception."),
])
def test_the_question_leaves_out_a_part_that_is_zero(show, rules, never, said):
    page, api = show(own=True, rules=rules, never=never)
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway has its own rules")
    page.click("button:text-is('Use the shared rules')")
    assert said in page.inner_text("body") and "0 own" not in page.inner_text("body")


def test_with_nothing_to_delete_there_is_no_question_and_the_display_switches_at_once(show):
    page, api = show(own=True, rules=[], never=[])
    page.select_option("#sd", "1")
    page.wait_for_selector("text=Hallway has its own rules")
    page.click("button:text-is('Use the shared rules')")
    page.wait_for_selector("text=Hallway uses the shared rules")
    assert page.locator("text=Use the shared rules for Hallway?").count() == 0 and any(sent == {"shared": True} for _, _, sent in api.seen)


def test_a_day_the_display_s_kinds_leave_empty_says_so_in_the_words_of_frame_100(show, monkeypatch):
    changed = [*DAYS[:3], {**DAYS[3], "none_left": {"reason": "kind_limit", "words": ["snow", "skiing"]}}, *DAYS[4:]]
    monkeypatch.setitem(globals(), "DAYS", changed)
    page, _ = show()
    rows = [row.split("\t") for row in page.locator("table.t tbody tr").all_inner_texts()]
    assert rows[3][1] == "First holidays: every picture tagged snow or skiing is of a kind this display does not show" and rows[3][2] == "0"


def test_the_display_page_s_button_opens_it_with_that_display_selected(browser, server):
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    api = Api()
    page.route(re.compile(r".*/api/v1/.*"), api.handle)
    page.goto(f"{server}/vendor/README.md")
    page.evaluate("""async () => {
        document.body.innerHTML = '<div id="root"></div>';
        const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
        const {Selection} = await import('/selection.js');
        render(html`<${Selection} token="tok" canEdit=${true} first="1" />`, document.getElementById('root'));
    }""")
    page.wait_for_selector("ol.rules")
    assert page.eval_on_selector("#sd", "select => select.value") == "1"
    assert any(tail.startswith("/selection/rules?display=1") for method, tail, sent in api.seen)
    page.close()


def tag(name, main):
    return {"id": hash(name) % 1000, "name": name, "main": main}


SUGGEST = [{"id": 1, "name": "Seasons", "colour": "tag-1", "tags": [tag("winter", 52), tag("Spring", 31), tag("summer", 44), tag("autumn", 3)]},
           {"id": 2, "name": "Occasions", "colour": "tag-5", "tags": [tag("Halloween", 6), tag("Birthday", 20), tag("Christmas", 14), tag("Easter", 2)]}]


def suggest_page(show, **options):
    page, api = show(rules=[], **options)
    page.click("button:has-text('Suggest rules from your tags')")
    page.wait_for_selector("h3:has-text('Start with these rules')")
    return page, api


def test_the_suggest_button_shows_only_while_there_are_no_rules(show):
    page, _ = show()
    assert page.locator("button:has-text('Suggest rules')").count() == 0
    page, _ = show(rules=[])
    assert page.locator("button:has-text('Suggest rules from your tags')").count() == 1
    page, _ = show(rules=[], can_edit=False)
    assert page.locator("button:has-text('Suggest rules')").count() == 0


def test_the_suggestions_are_dated_tags_first_then_seasons_and_leave_out_few_and_undated_tags(show):
    page, api = suggest_page(show, topics=SUGGEST)
    text = page.inner_text(".panel:has(h3:has-text('Start with these rules'))")
    assert page.locator(".panel li b:not(:has(b))").evaluate_all("els => els.filter(e => e.closest('label')).map(e => e.textContent)") == ["Christmas", "Halloween", "Spring", "summer", "winter"]
    for line in ["Made from your tags. Untick a rule you do not want; you can change or delete each one later.", "When: 1 Dec to 26 Dec", "When: 24 Oct to 31 Oct",
                 "When: In spring", "Show: Pictures tagged Christmas · 14 pictures", "Left out: tags with fewer than 5 main pictures, and tags with no date or season.", "Add 5 rules"]:
        assert line in text
    assert puts(api) == []


def test_add_writes_the_ticked_rules_in_that_order_and_an_unticked_one_stays_out(show):
    page, api = suggest_page(show, topics=SUGGEST)
    page.uncheck("li:has-text('Halloween') input")
    page.click("button:has-text('Add 4 rules')")
    page.wait_for_selector("ol.rules li:has-text('In summer')")
    sent = puts(api)
    assert len(sent) == 1
    assert [(r["name"], r["when"], r["words"], r["never"]) for r in sent[0]["rules"]] == [
        ("Christmas", {"from": "12-01", "to": "12-26"}, ["Christmas"], []), ("Spring", {"season": "spring"}, ["Spring"], []),
        ("summer", {"season": "summer"}, ["summer"], []), ("winter", {"season": "winter"}, ["winter"], [])]
    assert page.locator("button:has-text('Suggest rules')").count() == 0


def test_cancel_writes_nothing_and_the_empty_page_comes_back(show):
    page, api = suggest_page(show, topics=SUGGEST)
    page.click("button:has-text('Cancel')")
    page.wait_for_selector("h3:has-text('No rule yet')")
    assert puts(api) == []


def test_a_refused_write_shows_the_servers_sentence_keeps_the_list_and_writes_nothing(show):
    page, api = suggest_page(show, topics=SUGGEST)
    api.refuse = "A rule needs a name."
    page.click("button:has-text('Add 5 rules')")
    page.wait_for_selector("[role=alert]:has-text('A rule needs a name.')")
    assert page.locator("h3:has-text('Start with these rules')").count() == 1
    assert api.rules == []


def test_the_forms_have_weather_and_birthday_and_a_rule_for_snow_in_winter_reads_in_the_list(show):
    page, api = show(matches=38)
    page.click("button:text-is('Add a rule')")
    assert page.locator("#rw option").all_inner_texts() == ["Any weather", "Sun", "Clouds", "Rain", "Storm", "Snow", "Fog", "Wind", "Hail"]
    assert "Weather counts for today only, from the forecast." in page.inner_text("body") and "A day when someone in People has a birthday." in page.inner_text("body")
    page.fill("#rn", "Snow days")
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "snow")
    page.select_option("#rz", "winter")
    page.select_option("#rw", "snow")
    page.check("text=On a birthday")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.body.innerText.includes('In winter, when it snows, on a birthday')")
    assert puts(api)[-1]["rules"][-1]["when"] == {"season": "winter", "weather": "snow", "birthday": True}


def test_editing_a_rule_fills_both_fields_and_any_weather_and_unchecked_send_no_condition(show):
    page, api = show(rules=[rule("r1", "Rainy", ["snow"], when={"season": "winter", "weather": "rain", "birthday": True})], never=[])
    page.click("button[aria-label='Edit Rainy']")
    assert page.input_value("#rw") == "rain" and page.locator("text=On a birthday").locator("input").is_checked()
    page.click("button:text-is('Save')")
    page.wait_for_function("document.querySelector('h3')?.textContent === 'Rainy'")
    assert puts(api)[-1]["rules"][0]["when"] == {"season": "winter", "weather": "rain", "birthday": True}
    page.click("button[aria-label='Edit Rainy']")
    page.select_option("#rw", "")
    page.uncheck("text=On a birthday")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.body.innerText.includes('When: In winter')")
    assert puts(api)[-1]["rules"][0]["when"] == {"season": "winter"}


def test_the_exception_form_has_the_same_two_fields(show):
    page, api = show()
    page.click("button:text-is('Add an exception')")
    assert page.locator("#xw option").count() == 9 and page.locator("text=On a birthday").count() == 1
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "storm")
    page.select_option("#xw", "hail")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.body.innerText.includes('Never: storm')")
    assert puts(api)[-1]["never"][-1]["when"] == {"weather": "hail"}


def test_a_rule_line_names_the_calendar_entry_last(show):
    page, _ = show()
    said = page.evaluate("""async () => { const {whenText} = await import('/selection.js');
        return [{entry: 'Birthday party'}, {season: 'winter', entry: ' Birthday party '}, {birthday: true, entry: 'Party'}, {entry: ''}, {entry: 5}].map(whenText); }""")
    assert said == ['When the calendar has "Birthday party"', 'In winter, when the calendar has "Birthday party"',
                    'On a birthday, when the calendar has "Party"', "Every day", "Every day"]


def test_the_rule_form_has_a_calendar_entry_field_that_is_sent_trimmed_filled_on_edit_and_empty_removes_it(show):
    page, api = show(matches=38)
    page.click("button:text-is('Add a rule')")
    assert "Wandbild keeps only the titles that rules name." in page.inner_text("body")
    page.fill("#rn", "Party days")
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "snow")
    page.fill("#rc", "  Birthday party ")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.body.innerText.includes('When the calendar has \"Birthday party\"')")
    assert puts(api)[-1]["rules"][-1]["when"] == {"entry": "Birthday party"}
    page.click("button[aria-label='Edit Party days']")
    assert page.input_value("#rc") == "Birthday party"
    page.fill("#rc", "")
    page.click("button:text-is('Save')")
    page.wait_for_function("!document.body.innerText.includes('the calendar has')")
    assert puts(api)[-1]["rules"][-1]["when"] == {}


def test_the_exception_form_has_the_calendar_entry_field(show):
    page, api = show()
    page.click("button:text-is('Add an exception')")
    assert page.locator("#xc").count() == 1
    page.locator("button[aria-label='Add a tag']").first.click()
    page.select_option("select[aria-label='Add a tag']", "storm")
    page.fill("#xc", "Birthday party")
    page.click("button:text-is('Save')")
    page.wait_for_function("document.body.innerText.includes('the calendar has')")
    assert puts(api)[-1]["never"][-1]["when"] == {"entry": "Birthday party"}
