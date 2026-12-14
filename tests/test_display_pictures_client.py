"""The Pictures part of a display's page (#294, frames 73 and 74): Change the picture. The art half (rules, kinds) waits for
design. Browser checks run web/displays.js in Chromium against stubbed routes and are skipped where no browser runs (CI)."""
from test_displays_client import browser, rows, server, show  # noqa: F401 - fixtures

FRAME_HINT = "A Frame TV gets a new upload with each change."
WEB_HINT = "A web screen just shows the new picture."


def hint(page):
    return page.inner_text("[aria-label=Refresh] + p")


def choice(page):
    return page.locator("[aria-label=Refresh] button[aria-pressed=true]").inner_text()


def test_the_five_choices_are_those_of_the_frame_and_a_display_follows_the_house_until_it_has_its_own(show):
    page, api = show()
    page.wait_for_selector("[aria-label=Refresh]")
    assert page.locator("h2:text-is('Pictures')").count() == 1 and page.locator("label:text-is('Change the picture')").count() == 1
    assert page.locator("[aria-label=Refresh] button").all_inner_texts() == ["House default", "Every hour", "Every 3 hours", "Every 6 hours", "Once a day"]
    assert choice(page) == "House default"
    assert hint(page) == f"This display follows the house default, set in Settings. {FRAME_HINT}"


def test_an_own_rate_is_sent_alone_with_a_rename_free_save_and_read_back(show):
    page, api = show()
    page.wait_for_selector("[aria-label=Refresh]")
    page.click("[aria-label=Refresh] >> text=Every hour")
    page.wait_for_selector("text=The house default is once a day")  # the house's rate is read after the form shows
    assert hint(page) == f"Hallway changes the picture every hour, inside a slot. The house default is once a day. {FRAME_HINT}"
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hallway", "resolution": "3840x2160", "refresh": 1}]
    assert api.data["detail"][1]["refresh"] == 1 and choice(page) == "Every hour"


def test_going_back_to_the_house_default_sends_null_and_cancel_puts_the_saved_rate_back(show):
    data = rows()
    data["detail"][1]["refresh"] = 3
    page, api = show(data)
    page.wait_for_selector("[aria-label=Refresh]")
    assert choice(page) == "Every 3 hours"
    page.click("[aria-label=Refresh] >> text=Once a day")
    page.click("button:text-is('Cancel')")
    assert choice(page) == "Every 3 hours"
    page.click("[aria-label=Refresh] >> text=House default")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hallway", "resolution": "3840x2160", "refresh": None}]


def test_an_unchanged_rate_is_not_sent_with_a_rename(show):
    data = rows()
    data["detail"][1]["refresh"] = 6
    page, api = show(data)
    page.fill("#dn", "Hall")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hall", "resolution": "3840x2160"}]


def test_a_web_screen_says_it_just_shows_the_new_picture_and_names_the_house_default(show):
    page, api = show()
    page.click(".dl:has-text('Kitchen tablet')")
    page.wait_for_selector("[aria-label=Refresh]")
    assert hint(page) == f"This display follows the house default, set in Settings. {WEB_HINT}"
    page.click("[aria-label=Refresh] >> text=Every 6 hours")
    page.wait_for_selector("text=The house default is once a day")
    assert hint(page) == f"Kitchen tablet changes the picture every 6 hours, inside a slot. The house default is once a day. {WEB_HINT}"


def test_a_stored_value_that_is_no_rate_shows_the_house_default_and_no_undefined(show):
    data = rows()
    data["detail"][1]["refresh"] = 5
    page, api = show(data)
    page.wait_for_selector("[aria-label=Refresh]")
    assert choice(page) == "House default" and "undefined" not in page.inner_text(".disp section")
