"""Start its own plan (#315, frames 49, 50 and 76): a display with no plan chooses between sharing a plan and having its
own. Runs web/plan-editor.js in Chromium against stubbed routes; skipped where no browser runs (CI)."""
from test_plan_editor_client import browser, server, show  # noqa: F401 - fixtures


def start_button(page):
    return page.locator("button:text-is('Start its own plan')")


def test_both_choices_show_together_and_start_its_own_plan_calls_the_route_with_from(show):
    page, api = show(bare=True)
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert page.locator("button.btn.pri:text-is('Use this plan')").count() == 1
    assert start_button(page).count() == 1 and "pri" not in (start_button(page).get_attribute("class") or "").split()
    assert "It begins as a copy of the plan chosen above and changes only for this display." in page.inner_text(".panel")
    start_button(page).click()
    page.wait_for_selector("table.sp")
    assert ("POST", "/displays/2/plan/own", {"from": "Hallway plan"}) in api.seen
    assert "has its own plan" in page.inner_text("section[aria-label='Slot plan']")


def test_with_no_plan_anywhere_only_the_filled_start_button_shows_and_sends_no_from(show):
    page, api = show(bare="all")
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert page.locator("text=Use this plan").count() == 0 and page.locator("#usep").count() == 0
    assert "pri" in start_button(page).get_attribute("class").split()
    assert "It begins as a copy of the starter plan and changes only for this display." in page.inner_text(".panel")
    start_button(page).click()
    page.wait_for_selector("table.sp")
    assert ("POST", "/displays/2/plan/own", None) in api.seen


def test_family_sees_neither_button(show):
    page, _ = show(can_edit=False, bare=True)
    page.select_option("#disp", "2")
    page.wait_for_selector("text=Living room has no plan yet.")
    assert page.locator("text=Use this plan").count() == 0 and start_button(page).count() == 0
