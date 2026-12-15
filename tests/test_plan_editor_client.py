"""The slot plan in the admin app (#12 slice 4, AD01 and AD23 to AD25): the model functions run in Node (skipped where
there is none), the page runs in Chromium against stubbed routes (skipped where no browser runs, as in CI)."""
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
SAMPLE = json.loads((ROOT / "wandbild/sample_playlist.json").read_text())
SHAPES = [{"id": "art-1-3-right-2col", "art": "1/3", "side": "right", "columns": 2},
          {"id": "art-2-3-left", "art": "2/3", "side": "left", "columns": 1},
          {"id": "art", "art": "1", "side": None, "columns": 0}]


TOPICS = [{"id": 1, "name": "Seasons", "colour": "tag-1", "tags": [{"id": 1, "name": "spring"}, {"id": 2, "name": "winter"}]},
          {"id": 2, "name": "Weather", "colour": "tag-2", "tags": [{"id": 3, "name": "sun"}, {"id": 4, "name": "snow"}]}]


def plan():
    found = copy.deepcopy(SAMPLE)
    for key in ("sample", "note"):
        found.pop(key, None)
    # the editor's tests need one slot that still shows a page of ours (a plan from before the templates)
    found["screens"]["school-morning"] = {"kind": "screen", "title": "School morning", "sources": [],
                                          "picture": SAMPLE["screens"]["school-morning"]["picture"],
                                          "html": "design/screens/02-school-morning/light-1920.html"}
    return found


def node(script):
    result = subprocess.run(["node", "--input-type=module", "-e",
                             f"import * as m from '{(ROOT / 'web/plan-model.js').as_uri()}'; const plan = {json.dumps(plan())};\n{script}"],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


@needs_node
def test_a_slot_added_copies_the_cell_before_it_and_keeps_the_order():
    out = node("const p = m.addSlot(plan, 'Lunch', '12:00'); console.log(JSON.stringify({slots: m.slotsOf(p, 'School day').map(s => s.slot), cell: p.playlist['School day'].Lunch, same: p.playlist['School day'].Day}));")
    assert out["slots"] == ["Early", "Day", "Lunch", "Afternoon", "Evening", "Night"]
    assert out["cell"] == out["same"]


@needs_node
def test_removing_a_slot_takes_its_cells_in_every_day_type():
    out = node("const p = m.removeSlot(plan, 'Day'); console.log(JSON.stringify({a: p.playlist['School day'], b: p.playlist['Free day'], slots: p.slots}));")
    assert "Day" not in out["a"] and "Day" not in out["b"] and all(s["slot"] != "Day" for s in out["slots"])


@needs_node
def test_own_times_make_a_list_per_day_type_and_none_makes_one_list_again():
    out = node("""const p = m.withStart(plan, 'Free day', 'Early', '07:30');
      const q = m.withStart(p, 'Free day', 'Early', '06:00');
      console.log(JSON.stringify({own: m.ownTimes(p), kind: Array.isArray(p.slots), free: m.slotsOf(p, 'Free day')[0].start, school: m.slotsOf(p, 'School day')[0].start, back: Array.isArray(q.slots)}));""")
    assert out == {"own": {"School day": False, "Free day": True}, "kind": False, "free": "07:30", "school": "06:00", "back": True}


@needs_node
def test_the_first_column_moves_the_day_types_that_follow_it_but_not_those_with_own_times():
    out = node("""let p = m.withStart(plan, 'Free day', 'Early', '07:30');
      p = m.withStart(p, null, 'Early', '05:45', ['Free day']);
      console.log(JSON.stringify({school: m.slotsOf(p, 'School day')[0].start, free: m.slotsOf(p, 'Free day')[0].start}));""")
    assert out == {"school": "05:45", "free": "07:30"}


@needs_node
def test_a_day_type_added_starts_as_a_copy_of_free_day_and_free_day_stays():
    out = node("""const p = m.withType(plan, 'Day off', true); const q = m.withType(p, 'Free day', false);
      console.log(JSON.stringify({types: m.typesOf(p), same: JSON.stringify(p.playlist['Day off']) === JSON.stringify(p.playlist['Free day']), kept: m.typesOf(q)}));""")
    assert out["types"] == ["School day", "Free day", "Day off"] and out["same"] and "Free day" in out["kept"]


@needs_node
def test_a_template_screen_is_built_from_the_items_and_their_columns():
    out = node("""const shape = %s[0];
      const draft = {mode: 'info', template: shape.id, area: {weather: 1, today: 1, bin: 2}, word: 'sun'};
      const p = m.withCell(plan, 'School day', 'Early', null, draft, shape, 2);
      const id = p.playlist['School day'].Early;
      console.log(JSON.stringify({id, screen: p.screens[id], cell: p.playlist['Free day'].Early}));""" % json.dumps(SHAPES))
    screen = out["screen"]
    assert screen["kind"] == "screen" and screen["template"] == "art-1-3-right-2col" and "layout" not in screen
    assert screen["blocks"] == [[{"block": "weather"}, {"block": "today"}], [{"block": "bin"}]]
    assert out["cell"] == "art-mode"  # the other day type's cell is untouched


@needs_node
def test_an_evening_cell_is_changed_for_one_tomorrow_only():
    out = node("""const draft = {mode: 'off', template: '', area: {}};
      const p = m.withCell(plan, 'School day', 'Evening', 'Free day', draft, null, 1);
      console.log(JSON.stringify(p.playlist['School day'].Evening));""")
    assert out == {"School day": "tomorrow", "Free day": "off"}


@needs_node
def test_more_than_three_blocks_in_a_column_or_an_empty_column_is_named_not_built():
    out = node("""const shape = %s[0];
      const full = m.blocksOf({area: {weather: 1, today: 1, bin: 1, birthdays: 1}}, SHAPEJSON[1], 1);
      const empty = m.blocksOf({area: {weather: 1}}, shape, 1);
      const wrong = m.blocksOf({area: {weather: 3}}, shape, 1);
      console.log(JSON.stringify({full, empty, wrong}));""".replace("SHAPEJSON", json.dumps(SHAPES)).replace("%s", json.dumps(SHAPES)))
    assert "more than 3" in out["full"]["problem"] and out["empty"]["problem"] == "Data 2 has no information" and "does not have" in out["wrong"]["problem"]


@needs_node
def test_a_list_of_slots_that_cannot_be_saved_says_why():
    out = node("""const bad = JSON.parse(JSON.stringify(plan)); bad.slots[1].start = '05:00';
      const dup = JSON.parse(JSON.stringify(plan)); dup.slots[1].slot = 'Early';
      console.log(JSON.stringify([m.problemWith(plan), m.problemWith(bad), m.problemWith(dup)]));""")
    assert out[0] == "" and "must start after" in out[1] and "Two slots" in out[2]


# ---- the page ---------------------------------------------------------------------------------------------------

PNG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffd9")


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
    def __init__(self, shared=False, render=200, setup=None, bare=False, every_type=False, fail_at=(), only_free=False, api_form=False):
        self.plans = {"Hallway plan": plan(), "Family plan": plan()}
        self.displays = [{"id": 1, "name": "Hallway", "plan": "Family plan" if shared else "Hallway plan"},
                         {"id": 2, "name": "Living room", "plan": "Family plan"}]
        self.setup, self.fail_assign = setup, False
        if bare:
            self.displays[1]['plan'] = None
        if bare == "all":
            self.displays[0]['plan'] = None
        self.seen, self.render, self.fail_put, self.role, self.family_gets = [], render, None, "admin", 0
        self.every_type, self.fail_at, self.only_free = every_type, list(fail_at), only_free
        if api_form:  # a template screen as the API may hold it: a title, a picture path and a word the editor does not write
            self.plans["Hallway plan"]["screens"]["school-morning"] = {"kind": "screen", "template": "art-1-3-right-2col", "title": "Written by hand",
                "picture": "/api/v1/x", "word": "snow", "blocks": [[{"block": "weather"}], [{"block": "bin"}]]}  # fail_at: a render that asks for one of these `at` values fails once

    def reply(self, route, body, status=200):
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    def handle(self, route):
        request = route.request
        tail = request.url.split("/api/v1")[1]
        sent = json.loads(request.post_data) if request.post_data else None
        self.seen.append((request.method, tail, sent))
        if tail == "/displays":
            return self.reply(route, {"displays": self.displays})
        match = re.fullmatch(r"/displays/(\d+)", tail)
        if match and request.method == "PUT":
            if self.fail_assign:
                return self.reply(route, {"detail": "No plan is called that."}, 422)
            shown = next(item for item in self.displays if item["id"] == int(match.group(1)))
            shown["plan"] = sent["plan"]
            return self.reply(route, shown)
        if tail == "/setup":
            return self.reply(route, self.setup, 200) if self.setup else self.reply(route, {"detail": "down"}, 503)
        if tail == "/templates":
            return self.reply(route, {"templates": SHAPES})
        if tail == "/topics":
            return self.reply(route, {"topics": TOPICS})
        if tail == "/people":
            return self.reply(route, {"people": [{"id": 1, "name": "Mia", "kind": "child"}, {"id": 2, "name": "Jonas", "kind": "child"}]})
        if tail.startswith("/daytypes"):
            more = [{"date": "2026-12-21", "house": "School holidays"}, {"date": "2026-12-22", "house": "Public holiday"}] if self.every_type else []
            if self.only_free:
                return self.reply(route, {"days": [{"date": "2026-12-19", "house": "Free day"}, {"date": "2026-12-20", "house": "Free day"}]})
            return self.reply(route, {"days": more + [{"date": "2026-12-14", "house": "School day"}, {"date": "2026-12-15", "house": "School day"}, {"date": "2026-12-18", "house": "School day"},
                                               {"date": "2026-12-19", "house": "Free day"}, {"date": "2026-12-20", "house": "Free day"}]})
        match = re.match(r"/plans/([^?]+)", tail)
        if match:
            name = match.group(1).replace("%20", " ")
            if request.method == "PUT":
                if self.fail_put:
                    return self.reply(route, {"detail": self.fail_put}, 422)
                self.plans[name] = sent
            return self.reply(route, self.plans[name])
        if tail.endswith("/plan/own"):
            target = self.displays[int(re.match(r"/displays/(\d+)/", tail).group(1)) - 1]
            target["plan"] = (sent or {}).get("from") and f"{target['name']} plan" or "Hallway plan"
            self.plans.setdefault(target["plan"], plan())
            return self.reply(route, {"plan": target["plan"]}, 201)
        if "/render" in tail:
            if request.method == "GET":
                self.family_gets += 1
            if request.method == "POST" and self.role == "family":
                return self.reply(route, {"detail": "This role may not do that"}, 403)
            wanted = re.search(r"at=([^&]+)", tail)
            if wanted and wanted.group(1) in self.fail_at:
                self.fail_at.remove(wanted.group(1))
                return self.reply(route, {"detail": "The screen could not be rendered"}, 503)
            if self.render != 200:
                return self.reply(route, {"detail": "The rule Weihnachten needs Family friendly pictures; 0 are left."}, self.render)
            return route.fulfill(status=200, content_type="image/jpeg", body=PNG)
        route.fulfill(status=404, body="{}")


@pytest.fixture
def show(browser, server):
    pages = []

    def make(can_edit=True, width=1440, height=1000, **options):
        page = browser.new_page(viewport={"width": width, "height": height})
        pages.append(page)
        api = Api(**options)
        page.route(re.compile(r".*/api/v1/.*"), api.handle)
        page.goto(f"{server}/vendor/README.md")
        page.evaluate("""async (canEdit) => {
            document.body.innerHTML = '<div id="root"></div>';
            const {html, render} = await import('/vendor/htm-preact-3.1.1.module.js');
            const {SlotPlan} = await import('/plan-editor.js');
            render(html`<${SlotPlan} token="tok" canEdit=${canEdit} />`, document.getElementById('root'));
        }""", can_edit)
        page.wait_for_selector("#disp" if options.get("bare") == "all" else "table.sp, #dt")
        return page, api
    yield make
    for page in pages:
        page.close()


def test_the_table_has_a_row_per_slot_and_a_column_per_day_type(show):
    page, _ = show()
    assert page.locator("table.sp tbody tr").count() == 5
    assert [t.strip().split("\n")[0] for t in page.locator("table.sp thead th").all_inner_texts()] == ["Slot and start", "School day", "Free day Own times"]
    assert "own plan, Hallway plan" in page.inner_text("section[aria-label='Slot plan']")
    assert page.locator(".week div").count() == 5 and page.locator(".timeline > span").count() == 5


def test_a_shared_plan_says_so_and_an_own_copy_is_one_click(show):
    page, api = show(shared=True)
    assert "Hallway and Living room share the plan Family plan" in page.inner_text(".note")
    page.click("text=Make an own copy for Hallway")
    page.wait_for_selector("text=has its own plan, Hallway plan")
    assert ("POST", "/displays/1/plan/own", None) in api.seen


def test_family_reads_but_cannot_change_or_copy(show):
    page, _ = show(can_edit=False, shared=True)
    assert page.locator("text=Make an own copy").count() == 0 and page.locator("text=Add a slot").count() == 0
    assert page.locator("input[aria-label='Slot name']").first.get_attribute("readonly") is not None


def test_a_changed_start_is_saved_in_the_plan(show):
    page, api = show()
    page.fill("input[aria-label='Start of Early']", "06:30")
    page.keyboard.press("Tab")
    page.click("text=Save plan")
    page.wait_for_selector("text=Saved.")
    saved = [sent for method, tail, sent in api.seen if method == "PUT"][0]
    assert saved["slots"][0] == {"slot": "Early", "start": "06:30"}


def test_a_slot_with_a_wrong_order_cannot_be_saved(show):
    page, _ = show()
    page.fill("input[aria-label='Start of Day']", "05:00")
    page.keyboard.press("Tab")
    assert "must start after" in page.inner_text("[role=alert]")
    assert page.locator("text=Save plan").is_disabled()


def test_editing_a_slot_shows_a_preview_of_the_draft_before_saving(show):
    page, api = show()
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    page.select_option("#template", "art-1-3-right-2col")
    while page.locator(".itemrow input:checked").count():  # the sample's school morning already has blocks
        page.locator(".itemrow input:checked").first.uncheck()
    page.check("label:has-text('Weather') input")
    page.check("label:has-text('Bin') input")
    page.select_option("select[aria-label='Area for Bin']", "2")
    posts = []
    for _ in range(50):  # the preview follows the last change: wait for the render that holds the finished draft
        posts = [sent for method, tail, sent in api.seen if method == "POST" and "/render" in tail and "school-day-early" in json.dumps(sent)]
        if posts and posts[-1]["screens"]["school-day-early"]["blocks"] == [[{"block": "weather"}], [{"block": "bin"}]]:
            break
        page.wait_for_timeout(100)
    assert posts[-1]["screens"]["school-day-early"]["blocks"] == [[{"block": "weather"}], [{"block": "bin"}]]
    assert not any(method == "PUT" for method, _, _ in api.seen)  # nothing is stored by looking
    page.click("text=Apply")
    page.click("text=Save plan")
    page.wait_for_selector("text=Saved.")
    stored = api.plans["Hallway plan"]
    assert stored["playlist"]["School day"]["Early"] == "school-day-early" and "layout" not in json.dumps(stored)


def test_an_empty_data_column_stops_apply_and_says_which(show):
    page, _ = show()
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.select_option("#template", "art-1-3-right-2col")
    page.check("label:has-text('Weather') input")
    assert "Data 2 has no information" in page.inner_text("section.ed")
    assert page.locator("text=Apply").is_disabled()


def test_a_preview_that_finds_no_picture_names_the_rule_and_offers_art_selection(show):
    page, _ = show(render=409)
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector(".note.err")
    assert "Weihnachten" in page.inner_text(".note.err")
    assert page.locator(".note.err a", has_text="Open Art selection").get_attribute("href") == "#/art/selection"


def test_a_server_refusal_on_save_is_shown_and_the_draft_stays(show):
    page, api = show()
    api.fail_put = "Early: the screen is not in the plan"
    page.fill("input[aria-label='Start of Early']", "06:30")
    page.keyboard.press("Tab")
    page.click("text=Save plan")
    page.wait_for_selector("text=the screen is not in the plan")
    assert page.input_value("input[aria-label='Start of Early']") == "06:30"


def test_family_can_look_at_a_slot_through_the_read_route(show):
    page, api = show(can_edit=False)
    api.role = "family"
    page.locator("table.sp tbody tr").first.locator("text=Show").first.click()
    page.wait_for_selector("img[alt*='Early on a School day']")
    assert api.family_gets >= 1 and page.locator("[role=alert]").count() == 0


def test_switching_the_display_never_leaves_the_old_plan_under_the_new_name(show):
    page, api = show()
    page.fill("input[aria-label='Start of Early']", "06:30")
    page.keyboard.press("Tab")
    page.select_option("#disp", "2")
    page.wait_for_function("(document.querySelector('input[aria-label=\"Start of Early\"]') || {}).value === '06:00'")
    assert page.locator("text=Save plan").is_disabled()


def test_a_page_slot_is_left_alone_until_a_template_is_picked(show):
    page, api = show()
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("text=This slot shows a page of ours")
    page.wait_for_timeout(300)
    assert not any("school-day-early" in json.dumps(sent) for _, _, sent in api.seen)
    assert page.locator("section.ed >> text=Apply").is_disabled()


def test_a_whole_screen_template_can_be_picked_after_items_were_chosen(show):
    page, _ = show()
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").first.click()
    page.select_option("#template", "art-1-3-right-2col")
    page.check("label:has-text('Weather') input")
    page.select_option("#template", "art")
    assert page.locator("section.ed [role=alert]").count() == 0
    assert page.locator("section.ed >> text=Apply").is_enabled()


def test_changing_the_template_keeps_an_unchecked_item_unchecked(show):
    page, _ = show()
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").first.click()
    page.select_option("#template", "art-1-3-right-2col")
    page.uncheck("label:has-text('Bin') input")
    page.select_option("#template", "art-2-3-left")
    assert not page.locator("label:has-text('Bin') input").first.is_checked()


def test_an_evening_cell_previews_the_day_that_its_key_names(show):
    page, api = show()
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").nth(1).click()  # Evening before Free day
    posts = []
    for _ in range(50):
        posts = [tail for method, tail, _ in api.seen if method == "POST" and "/render" in tail]
        if any(tail.endswith("at=2026-12-18T18:00:00") for tail in posts):
            break
        page.wait_for_timeout(100)
    assert any(tail.endswith("at=2026-12-18T18:00:00") for tail in posts)  # the Friday before a Saturday


def steps(done):
    names = ["plugins", "home-assistant", "ai", "display", "people", "pictures", "day-types"]
    return {"done": done, "total": 7, "steps": [{"id": name, "title": name, "done": at < done} for at, name in enumerate(names)]}


def test_the_plan_shows_the_set_up_reminder_with_the_next_step_and_a_link_to_start(show):
    page, _ = show(setup=steps(3))
    text = page.inner_text("section[aria-label='Slot plan']")
    assert "Set-up: 3 of 7 steps done" in text and "Next: pair a display." in text
    assert page.get_attribute("a:has-text('Continue set-up')", "href") == "#/setup/start"


def test_the_reminder_is_gone_when_all_seven_steps_are_done_or_the_call_fails(show):
    page, _ = show(setup=steps(7))
    assert "Set-up:" not in page.inner_text("section[aria-label='Slot plan']")
    page, _ = show()
    assert "Set-up:" not in page.inner_text("section[aria-label='Slot plan']") and page.locator("table.sp").count() == 1


def test_family_sees_the_reminder_too(show):
    page, _ = show(can_edit=False, setup=steps(5))
    assert "Set-up: 5 of 7 steps done" in page.inner_text("section[aria-label='Slot plan']")


def test_a_display_without_a_plan_offers_the_plans_of_the_others_and_shares_the_one_picked(show):
    page, api = show(bare=True)
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert "Until it has one, it shows nothing from a plan." in page.inner_text(".note")
    assert page.locator("#usep option").all_inner_texts() == ["Hallway · Hallway plan"]
    assert page.locator("text=Use the plan of").count() == 1 and page.locator("table.sp").count() == 0
    page.click("text=Use this plan")
    page.wait_for_selector("table.sp")
    assert ("PUT", "/displays/2", {"plan": "Hallway plan"}) in api.seen
    assert "share the plan Hallway plan" in page.inner_text("section[aria-label='Slot plan']")


def test_family_sees_only_the_note_for_a_display_without_a_plan(show):
    page, _ = show(can_edit=False, bare=True)
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert page.locator("#usep").count() == 0 and "Until it has one" not in page.inner_text("section[aria-label='Slot plan']")


def test_a_refused_plan_shows_the_servers_sentence_and_the_display_stays_without_one(show):
    page, api = show(bare=True)
    api.fail_assign = True
    page.select_option("#disp", "2")
    page.click("text=Use this plan")
    page.wait_for_selector("[role=alert]:has-text('No plan is called that.')")
    assert page.locator("text=Living room has no plan yet.").count() == 1


def test_no_other_display_has_a_plan_so_there_is_only_the_note(show):
    page, api = show(bare="all")
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert page.locator("#usep").count() == 0


def test_a_template_slot_has_a_picture_tag_list_by_topic_and_an_old_slot_shows_sun(show):
    """#385 (frame 13): the list is the house's tags grouped by topic; a slot that never had a word shows Sun."""
    page, api = show()
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").first.click()
    page.wait_for_selector("#pt")
    assert page.locator("#pt optgroup").evaluate_all("els => els.map(e => e.label)") == ["Seasons", "Weather"]
    assert page.locator("#pt option").all_inner_texts() == ["spring", "winter", "sun", "snow"]
    assert page.locator("#pt").input_value() == "sun"
    assert "unless a rule in Art selection matches" in page.inner_text("section.ed")


def test_choosing_a_picture_tag_is_saved_as_the_screens_word(show):
    page, api = show()
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").first.click()
    page.select_option("#pt", "winter")
    page.click("section.ed >> text=Apply")
    page.click("text=Save plan")
    page.wait_for_timeout(300)
    saved = next(sent for method, tail, sent in api.seen if method == "PUT" and tail.startswith("/plans/"))
    assert "winter" in [screen.get("word") for screen in saved["screens"].values()]


def test_a_page_slot_and_art_only_have_no_picture_tag_list(show):
    page, _ = show()
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("text=This slot shows a page of ours")
    assert page.locator("#pt").count() == 0
    page.click("section.ed >> text=Cancel")
    page.locator("table.sp tbody tr").nth(3).locator("text=Edit").first.click()
    page.click("section.ed button:text-is('Art only')")
    assert page.locator("#pt").count() == 0


def renders(api):
    return [tail for method, tail, _ in api.seen if "/render" in tail]


def test_cells_show_the_preview_of_the_next_day_of_their_type_and_art_only_and_tv_off_ask_for_none(show):
    page, api = show()
    page.wait_for_selector("table.sp td img")
    page.wait_for_function("document.querySelectorAll('table.sp td img').length >= 2")
    body = page.inner_text("table.sp")
    assert "The TV shows its own art" in body and "Off" in body and "Each preview shows the next day of its type." in page.inner_text("section[aria-label='Slot plan']")
    assert page.locator("table.sp td .art-mode").count() == 7 and page.locator("table.sp td .tv-off:text-is('Off')").count() == 2
    asked = sorted(renders(api))
    # School morning on Monday 14., Evening before a School day on Monday 14.; a Free day right before a School day does not come up
    assert asked == ["/displays/1/render?at=2026-12-14T06:00:00", "/displays/1/render?at=2026-12-14T18:00:00"]
    assert "No Free day right before School day in the next 14 days." in body
    assert page.locator("table.sp td:nth-child(2) img").count() == 2


def test_a_day_type_that_does_not_come_up_says_so_in_its_cell_and_asks_for_nothing(show):
    page, api = show(only_free=True)
    page.wait_for_selector("text=No School day in the next 14 days.")
    assert page.locator("table.sp td .tv-off:text-is('No preview')").count() >= 1 and renders(api) == []


def test_a_failed_preview_has_try_again_in_its_cell_and_the_others_are_unaffected(show):
    page, api = show(fail_at=["2026-12-14T18:00:00"])
    page.wait_for_selector("table.sp td button:text-is('Try again')")
    assert page.locator("table.sp td button:text-is('Try again')").count() == 1 and page.locator("table.sp td .tv-off:text-is('No preview')").count() == 2  # the second is the day type that does not come up
    assert page.locator("table.sp td img").count() == 1
    page.click("table.sp td button:text-is('Try again')")
    page.wait_for_function("document.querySelectorAll('table.sp td img').length === 2")
    assert page.locator("text=Try again").count() == 0


def test_a_cell_that_differs_from_the_saved_plan_says_not_saved_until_the_plan_is_saved(show):
    page, api = show()
    page.wait_for_selector("table.sp td img")
    assert page.locator("text=Not saved").count() == 0
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    page.select_option("#template", "art-1-3-right-2col")
    while page.locator(".itemrow input:checked").count():
        page.locator(".itemrow input:checked").first.uncheck()
    page.check("label:has-text('Weather') input")
    page.check("label:has-text('Bin') input")
    page.select_option("select[aria-label='Area for Bin']", "2")
    page.wait_for_selector("table.sp td:has-text('Not saved')")  # the open cell shows the draft before Apply
    page.click("text=Apply")
    assert page.locator("text=Not saved").count() == 1
    page.click("text=Save plan")
    page.wait_for_selector("text=Saved.")
    assert page.locator("text=Not saved").count() == 0


def test_the_open_cell_shows_the_draft_and_is_not_asked_for_twice(show):
    page, api = show()
    page.wait_for_selector("table.sp td img")
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    page.select_option("#template", "art-1-3-right-2col")
    while page.locator(".itemrow input:checked").count():
        page.locator(".itemrow input:checked").first.uncheck()
    page.check("label:has-text('Weather') input")
    page.check("label:has-text('Bin') input")
    page.select_option("select[aria-label='Area for Bin']", "2")
    page.wait_for_function("document.querySelector('.cell.editing').innerText.includes('art 1/3')")
    assert "Weather, Bin" in page.inner_text(".cell.editing") and "School morning" not in page.inner_text(".cell.editing")


def test_family_cells_use_the_read_route_and_never_say_not_saved(show):
    page, api = show(can_edit=False)
    page.wait_for_selector("table.sp td img")
    assert api.family_gets >= 1 and not any(method == "POST" for method, tail, _ in api.seen if "/render" in tail) and page.locator("text=Not saved").count() == 0


def test_only_the_cells_near_the_viewport_ask_for_a_picture(show):
    page, api = show(width=1300, height=420, every_type=True)
    page.check("label:has-text('School holidays') input")
    page.check("label:has-text('Public holiday') input")
    page.wait_for_selector("table.sp td img")
    page.wait_for_timeout(600)
    near = len(renders(api))
    assert page.locator("table.sp tbody td").count() == 20
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.evaluate("document.querySelector('table.sp').scrollIntoView(false)")
    page.wait_for_timeout(800)
    assert 0 < near < len(renders(api)) <= 20, (near, len(renders(api)))


def test_at_phone_width_a_day_type_chooser_and_a_card_per_slot_replace_the_table_and_the_form_opens_under_its_card(show):
    page, api = show(width=390, height=900)
    page.wait_for_selector("#dt")
    assert page.locator("table.sp").count() == 0 and page.locator("section.slotcard").count() == 5
    assert page.locator("#dt option").all_inner_texts() == ["School day", "Free day"]
    page.wait_for_selector("section.slotcard img")
    page.locator("section.slotcard").first.locator("text=Edit").click()
    card = page.locator("section.slotcard").first
    card.locator("section.ed").wait_for()
    assert "Changes show above before you save." in card.inner_text() and page.locator("section.slotcard section.ed").count() == 1
    assert page.locator("[aria-label='Preview']").count() == 0
    page.click("text=Cancel")
    page.select_option("#dt", "Free day")
    assert page.locator("section.slotcard").count() == 5


def test_at_desktop_width_the_table_shows_and_there_is_no_chooser(show):
    page, _ = show()
    assert page.locator("table.sp").count() == 1 and page.locator("#dt").count() == 0 and page.locator("section.slotcard").count() == 0
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    assert "Changes show here and in the plan before you save." in page.inner_text("section[aria-label='Slot plan']")


def test_a_cell_whose_editor_opened_and_closed_while_it_loaded_asks_again(show):
    page, api = show()
    page.wait_for_selector("table.sp td img")
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    page.click("text=Cancel")
    page.wait_for_selector("table.sp td img")
    assert page.locator("table.sp td .tv-off:text-is('Loading')").count() == 0


def test_the_open_slot_names_its_display_day_and_time_and_links_to_preview(show):
    page, _ = show()
    page.wait_for_selector("table.sp td img")
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    line = page.locator("p.muted:has-text('Changes show here and in the plan before you save.')")
    assert line.inner_text().startswith("Hallway, Mon 14. at 06:00. Changes show here") or "at 06:00." in line.inner_text()
    assert line.locator("a.link:text-is('Open in Preview')").get_attribute("href") == "#/plan/preview/1/2026-12-14"


def test_the_open_slot_line_writes_a_far_day_with_its_month_and_today_and_tomorrow_as_words(show):
    page, _ = show()
    page.wait_for_selector("table.sp td img")
    words = page.evaluate("""async () => {
        const {dayWords} = await import('/plan-editor.js');
        const day = n => new Intl.DateTimeFormat('en-CA', {timeZone: 'Europe/Vienna'}).format(new Date(Date.now() + n * 86400000));
        return [dayWords(day(0)), dayWords(day(1)), dayWords('2030-01-18'), dayWords('2030-12-02')];
    }""")
    assert words == ["today", "tomorrow", "Fri 18 Jan", "Mon 2 Dec"]


def test_a_slot_the_editor_reads_differently_says_not_saved_only_after_a_change(show):
    page, _ = show(api_form=True)
    page.wait_for_selector("table.sp td img")
    page.locator("table.sp tbody tr").first.locator("text=Edit").first.click()
    page.wait_for_selector("section.ed")
    page.wait_for_timeout(300)
    assert page.locator("text=Not saved").count() == 0  # opened and left alone: the same slot
    page.check("label:has-text('Today') input")
    page.wait_for_selector("table.sp td:has-text('Not saved')")
    page.click("text=Cancel")
    page.wait_for_function("document.querySelectorAll('table.sp td').length > 0")
    assert page.locator("text=Not saved").count() == 0
