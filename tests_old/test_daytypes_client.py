"""Day types in the admin app (#11 slice 5, AD26 to AD29): the calendars, the ordered rules, today with its reason and
the next 14 days. The page runs in Chromium against stubbed routes and is skipped where no browser runs (CI)."""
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
CALENDARS = [{"name": "feiertage", "kind": "ha", "entity": "calendar.feiertage"},
             {"name": "familie", "kind": "ha", "entity": "calendar.familie"},
             {"name": "school", "kind": "ical", "url_env": "WANDBILD_CAL_SCHOOL"}]
RULES = [{"type": "public-holiday", "calendar": "feiertage"},
         {"type": "school-holidays", "calendar": "familie", "words": ["ferien"], "word_end": True},
         {"type": "day-off", "calendar": "familie", "words": ["Mia schulfrei"], "child": True},
         {"type": "day-off", "calendar": "familie", "words": ["Jonas schulfrei"], "child": True},
         {"type": "weekend", "weekdays": [6, 7]}]


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@needs_node
def test_a_rule_is_described_as_the_frames_say():
    rules = json.dumps(RULES)
    out = subprocess.run(["node", "--input-type=module", "-e", f"""import * as m from '{(ROOT / 'web/daytypes.js').as_uri()}';
      const r = {rules}; const kids = ['Mia', 'Jonas'];
      console.log(JSON.stringify([m.describeRule(r[2], kids), m.titleOf(r[2], kids), m.describeRule(r[4], kids), m.describeRule(r[1], kids), m.reasonFor('Free day', r, kids), m.reasonFor('School day', r, kids)]));"""],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["An all-day Familie entry containing Mia schulfrei", "Day off for Mia", "Saturday and Sunday",
                                      "An all-day Familie entry containing ferien", "Rule 5: Saturday and Sunday.", "Every other day."]


@needs_node
def test_a_rule_for_one_child_must_name_the_child_in_its_words():
    rules = subprocess.run(["node", "--input-type=module", "-e", f"""import * as m from '{(ROOT / 'web/daytypes.js').as_uri()}';
      const base = {{type: 'day-off', who: 'Mia', calendar: 'familie', words: 'schulfrei', allDay: true, weekdays: [], keep: {{}}}};
      console.log(JSON.stringify([m.ruleOf(base, ['Mia']), m.ruleOf({{...base, words: 'Mia schulfrei'}}, ['Mia']), m.ruleOf({{...base, who: 'everyone', allDay: false}}, ['Mia']),
        m.ruleOf({{...base, who: 'everyone', calendar: '', weekdays: [7, 6]}}, ['Mia']), m.ruleOf({{...base, calendar: '', weekdays: []}}, ['Mia'])]));"""],
                           capture_output=True, text=True, timeout=30)
    assert rules.returncode == 0, rules.stderr
    out = json.loads(rules.stdout)
    assert "must contain Mia" in out[0]["problem"]
    assert out[1] == {"rule": {"type": "day-off", "calendar": "familie", "words": ["Mia schulfrei"], "child": True}}
    assert out[2] == {"rule": {"type": "day-off", "calendar": "familie", "words": ["schulfrei"], "all_day": False}}
    assert out[3] == {"rule": {"type": "day-off", "weekdays": [6, 7]}}
    assert "calendar or at least one weekday" in out[4]["problem"]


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


def day(date, house, mia="school", jonas="school"):
    return {"date": date, "house": house, "children": {"Mia": mia, "Jonas": jonas}, "source": "calendar"}


class Api:
    def __init__(self, saved=True, people=("Mia", "Jonas"), failing=False, refuse=None, tests=None):
        self.data = {"calendars": copy.deepcopy(CALENDARS), "rules": copy.deepcopy(RULES), "saved": saved}
        self.people, self.failing, self.refuse, self.seen = people, failing, refuse, []
        self.tests = tests or {}  # calendar name -> the answer of POST /calendars/test, or an int for an error status

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        sent = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, sent))
        if tail == "/calendars/test" and request.method == "POST":
            answer = self.tests.get(sent["name"])
            if isinstance(answer, int):
                return self.reply(route, {"detail": "A test read is already running."}, answer)
            return self.reply(route, answer or {"at": "2026-12-13T08:00:00+01:00", "ok": True, "entries": 0, "from": None,
                                                "to": None, "error": None})
        if tail == "/daytypes/rules" and request.method == "PUT":
            if self.refuse:
                return self.reply(route, {"detail": self.refuse}, 422)
            self.data = {**self.data, **sent, "saved": True}
            return self.reply(route, self.data)
        if tail == "/daytypes/rules":
            return self.reply(route, self.data)
        if tail.startswith("/daytypes"):
            names = [c["name"] for c in self.data["calendars"]]
            return self.reply(route, {"days": [day("2026-12-13", "Free day", "weekend", "weekend"), day("2026-12-14", "School day"),
                                               day("2026-12-16", "School day", "school", "day-off")],
                                      "calendars": [{"name": n, "kind": "ha", "ready": n != "school" or True, "fetched_at": "2026-12-13T05:00:00+01:00",
                                                     "error": "OSError" if self.failing and n != "school" else None, "failing": self.failing and n != "school"} for n in names]})
        if tail == "/people":
            return self.reply(route, {"people": [{"id": i, "name": n, "kind": "child"} for i, n in enumerate(self.people, 1)]})
        if tail == "/secrets":
            return self.reply(route, {"secrets": [{"name": "WANDBILD_CAL_SCHOOL", "state": "set", "used_by": []}]})
        if tail == "/connections/ha/test":
            return self.reply(route, {"ok": True, "version": "2026.12", "error": None, "at": "2026-12-13T08:00:00+01:00"})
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
            const {DayTypes} = await import('/daytypes.js');
            render(html`<${DayTypes} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("h1")
        return page, api
    yield make
    for page in pages:
        page.close()


def puts(api):
    return [sent for method, tail, sent in api.seen if method == "PUT"]


def test_today_calendars_rules_and_the_next_days_are_shown(show):
    page, _ = show()
    page.wait_for_selector(".rule")
    assert "Today, Sun 13 Dec: Free day" in page.inner_text(".note") and "Rule 5: Saturday and Sunday." in page.inner_text(".note")
    assert page.locator("table.cals tbody tr").count() == 3
    assert "WANDBILD_CAL_SCHOOL" in page.inner_text("table.cals") and "http" not in page.inner_text("table.cals")
    titles = page.locator(".rule b").all_inner_texts()
    assert titles == ["Public holiday", "School holidays", "Day off for Mia", "Day off for Jonas", "Free day", "School day"]
    assert page.locator("table.t").last.locator("tbody tr").count() == 3
    assert "Day off" in page.locator("table.t").last.locator("tbody tr").nth(2).inner_text()


def test_family_reads_and_cannot_change_anything(show):
    page, _ = show(can_edit=False)
    page.wait_for_selector(".rule")
    assert page.locator("text=Add a rule").count() == 0 and page.locator("text=Add a calendar").count() == 0 and page.locator(".btn.del").count() == 0


def test_a_rule_edited_is_saved_with_its_calendar_and_words(show):
    page, api = show()
    page.locator(".rule").nth(2).locator("text=Edit").click()
    page.wait_for_selector("section.ed")
    assert page.input_value("#rp") == "Mia" and page.input_value("#rx") == "Mia schulfrei"
    page.fill("#rx", "Mia schulfrei, Mia frei")
    page.click("section.ed >> text=Save")
    page.wait_for_function("document.querySelector('section.ed') === null")
    assert puts(api)[-1]["rules"][2]["words"] == ["Mia schulfrei", "Mia frei"] and puts(api)[-1]["rules"][2]["child"] is True
    assert "calendars" not in puts(api)[-1]


def test_a_rule_for_a_child_without_the_name_cannot_be_saved(show):
    page, _ = show()
    page.locator(".rule").nth(2).locator("text=Edit").click()
    page.fill("#rx", "schulfrei")
    assert "must contain Mia" in page.inner_text("section.ed [role=alert]")
    assert page.locator("section.ed >> text=Save").is_disabled()


def test_the_order_changes_from_the_keyboard_and_is_saved(show):
    page, api = show()
    page.locator(".rule .icbtn").nth(1).focus()
    page.keyboard.press("ArrowUp")
    page.wait_for_function("document.querySelectorAll('.rule b')[0].textContent === 'School holidays'")
    assert [rule["type"] for rule in puts(api)[-1]["rules"]][:2] == ["school-holidays", "public-holiday"]


def test_a_rule_deleted_goes_from_the_stored_rules(show):
    page, api = show()
    page.locator(".rule").nth(3).locator("text=Delete").click()
    page.wait_for_function("document.querySelectorAll('.rule').length === 5")
    assert len(puts(api)[-1]["rules"]) == 4


def test_a_server_refusal_is_shown_and_the_list_stays(show):
    page, api = show()
    api.refuse = "rules: Saturday (6) and Sunday (7) need a rule with weekdays and no calendar (the weekend)"
    page.locator(".rule").nth(4).locator("text=Delete").click()
    page.wait_for_selector("[role=alert]")
    assert "Saturday (6) and Sunday (7)" in page.inner_text("[role=alert]")
    assert page.locator(".rule b").count() == 6


def test_a_calendar_is_added_by_a_secret_name_never_a_link(show):
    page, api = show()
    page.click("text=Add a calendar")
    page.fill("#cn", "work")
    page.fill("#cw", "https://example.invalid/a.ics")
    assert "WANDBILD_CAL_" in page.inner_text("[aria-label='Add a calendar'] [role=alert]")
    assert page.locator("[aria-label='Add a calendar'] >> text=Add").last.is_disabled()
    page.fill("#cw", "WANDBILD_CAL_WORK")
    page.click("[aria-label='Add a calendar'] button.pri")
    page.wait_for_function("document.querySelectorAll('table.cals tbody tr').length === 4")
    assert puts(api)[-1]["calendars"][-1] == {"name": "work", "kind": "ical", "url_env": "WANDBILD_CAL_WORK"}
    assert page.locator("text=Add a calendar").first.is_disabled()  # four is the most


def test_home_assistant_not_answering_says_so_and_the_connection_can_be_tested(show):
    page, api = show(failing=True)
    page.wait_for_selector(".note.err")
    assert "Home Assistant does not answer" in page.inner_text(".note.err") and "follow the Free day rules" in page.inner_text(".note.err")
    assert page.locator(".errt").count() >= 2
    page.click("text=Test the connection")
    page.wait_for_selector("text=It answers (version 2026.12)")
    assert ("POST", "/connections/ha/test", None) in api.seen


def test_no_calendar_and_no_child_shows_the_empty_state(show):
    page, _ = show(saved=False, people=())
    page.wait_for_selector(".panel.empty")
    assert "No calendar and no child yet" in page.inner_text(".panel.empty")
    assert page.locator(".panel.empty a", has_text="Add a child").get_attribute("href") == "#/setup/people"


@needs_node
def test_names_with_accents_match_and_the_reason_follows_the_child_who_is_off():
    rules = json.dumps(RULES)
    out = subprocess.run(["node", "--input-type=module", "-e", f"""import * as m from '{(ROOT / 'web/daytypes.js').as_uri()}';
      const r = {rules}; const kids = ['Mia', 'Jonas'];
      const base = {{type: 'day-off', who: 'Zoë', calendar: 'familie', words: 'Zoë schulfrei', allDay: true, weekdays: [], keep: {{}}}};
      console.log(JSON.stringify([m.ruleOf(base, ['Zoë']).rule.child, m.reasonFor('Day off', r, kids, {{Mia: 'school', Jonas: 'day-off'}}),
        m.ruleOf({{...base, calendar: '', weekdays: [6]}}, ['Zoë']).problem]));"""], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    reason = json.loads(out.stdout)
    assert reason[0] is True and reason[1].startswith("Rule 4:") and "for everyone" in reason[2]


def test_moving_a_rule_closes_the_open_editor_so_a_save_never_lands_on_another_rule(show):
    page, api = show()
    page.locator(".rule").nth(2).locator("text=Edit").click()
    page.wait_for_selector("section.ed")
    page.locator(".rule .icbtn").nth(4).focus()
    page.keyboard.press("ArrowUp")
    page.wait_for_function("document.querySelector('section.ed') === null")


FOUND = {"at": "2026-12-13T08:00:00+01:00", "ok": True, "entries": 38, "from": "2026-12-08", "to": "2027-02-14", "error": None}
BROKEN = {"at": "2026-12-13T08:00:00+01:00", "ok": False, "entries": 0, "from": None, "to": None,
          "error": "Not a secure link. It must start with https."}


def last_read(page, row):
    return page.locator("table.cals tbody tr").nth(row).locator("td").nth(3)


def test_test_fetch_asks_the_server_and_shows_what_it_found_in_the_calendars_row(show):
    page, api = show(tests={"feiertage": FOUND, "familie": {**FOUND, "entries": 0, "from": None, "to": None}, "school": BROKEN})
    page.wait_for_selector(".rule")
    page.locator("table.cals tbody tr").nth(0).locator("text=Test fetch").click()
    page.wait_for_function("document.querySelector('table.cals tbody tr td:nth-child(4)').textContent.includes('38 entries')")
    assert last_read(page, 0).inner_text() == "38 entries, 8 Dec to 14 Feb"
    page.locator("table.cals tbody tr").nth(1).locator("text=Test fetch").click()
    page.wait_for_function("document.querySelectorAll('table.cals tbody tr')[1].children[3].textContent.includes('next 60 days')")
    assert last_read(page, 1).inner_text() == "0 entries in the next 60 days"
    page.locator("table.cals tbody tr").nth(2).locator("text=Test fetch").click()
    page.wait_for_function("document.querySelectorAll('table.cals tbody tr')[2].children[3].textContent.includes('secure link')")
    assert last_read(page, 2).locator(".errt").inner_text() == "Not a secure link. It must start with https."
    assert [sent for method, tail, sent in api.seen if tail == "/calendars/test"] == [
        {"name": "feiertage"}, {"name": "familie"}, {"name": "school"}]


def test_a_test_that_is_refused_says_why_in_the_row(show):
    page, _ = show(tests={"feiertage": 429})
    page.wait_for_selector(".rule")
    page.locator("table.cals tbody tr").nth(0).locator("text=Test fetch").click()
    page.wait_for_function("document.querySelector('table.cals tbody tr td:nth-child(4) .errt') !== null")
    assert "already running" in last_read(page, 0).inner_text()


def test_family_has_no_test_fetch_button(show):
    page, _ = show(can_edit=False)
    page.wait_for_selector(".rule")
    assert page.locator("text=Test fetch").count() == 0
