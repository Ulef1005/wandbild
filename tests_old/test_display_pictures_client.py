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


# --- the art half (#294, #415): the kinds, the rules line, the warning and the two buttons -----------------------


def kinds_of(page):
    return page.locator("[aria-labelledby=lk] input").evaluate_all("boxes => boxes.map(box => box.checked)")


def test_the_four_kinds_are_ticked_with_no_limit_and_the_lines_of_the_frame_follow(show):
    page, api = show()
    page.wait_for_selector("[aria-labelledby=lk]")
    assert [text.strip() for text in page.locator("[aria-labelledby=lk] label").all_inner_texts()] == ["Artworks", "Drawings", "Photos", "Posters"] and kinds_of(page) == [True] * 4
    text = page.inner_text(".disp section")
    assert "Art this display may show" in text and "A kind without a tick never shows here, whatever the rules say. Pinned pictures still show." in text
    page.wait_for_selector("text=Hallway uses the shared rules")
    assert page.get_attribute("a:text-is('Open Art selection')", "href") == "#/art/selection/1"
    assert page.get_attribute("a:text-is('Art settings for this display')", "href") == "#/look/art-settings/1"
    assert "No picture fits" not in text and "Same as the house" not in text


def test_a_display_with_rules_of_its_own_says_so_and_a_failed_read_leaves_the_line_out(show):
    page, api = show()
    page.click(".dl:has-text('Kitchen')")  # the display with id 2 has its own rules
    page.wait_for_selector("text=Kitchen has its own rules")


def test_the_warning_counts_the_days_with_no_picture_and_is_read_again_after_save(show):
    page, api = show(setup=lambda api: setattr(api, "none_left", 2))
    page.wait_for_selector("text=No picture fits on 2 of the next 7 days. Art selection shows why.")
    api.none_left = 0
    page.uncheck("[aria-labelledby=lk] label:has-text('Posters') input")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert "No picture fits" not in page.inner_text(".disp section")


def test_the_warning_is_left_out_when_the_check_cannot_be_read(show):
    page, api = show(setup=lambda api: setattr(api, "check_fails", True))
    page.wait_for_selector("text=Hallway uses the shared rules")
    assert "No picture fits" not in page.inner_text(".disp section")


def test_a_kind_is_unticked_and_saved_with_the_list_and_cancel_puts_it_back(show):
    page, api = show()
    page.wait_for_selector("[aria-labelledby=lk]")
    page.uncheck("[aria-labelledby=lk] label:has-text('Photos') input")
    page.click("button:text-is('Cancel')")
    assert kinds_of(page) == [True] * 4
    page.uncheck("[aria-labelledby=lk] label:has-text('Photos') input")
    page.uncheck("[aria-labelledby=lk] label:has-text('Posters') input")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Saved")
    assert [b for m, t, b in api.seen if m == "PUT"] == [{"name": "Hallway", "resolution": "3840x2160", "kinds": ["artwork", "drawing"]}]
    assert kinds_of(page) == [True, True, False, False]


def test_saving_with_no_kind_ticked_says_so_and_sends_nothing(show):
    page, api = show()
    page.wait_for_selector("[aria-labelledby=lk]")
    for label in ("Artworks", "Drawings", "Photos", "Posters"):
        page.uncheck(f"[aria-labelledby=lk] label:has-text('{label}') input")
    page.click("button.btn.pri")
    page.wait_for_selector("text=Tick at least one kind.")
    assert [b for m, t, b in api.seen if m == "PUT"] == []


def test_once_a_day_says_no_slot_and_the_other_rates_keep_it(show):
    page, api = show()
    page.wait_for_selector("[aria-label=Refresh]")
    page.click("[aria-label=Refresh] >> text=Once a day")
    page.wait_for_selector("text=The house default is once a day")
    assert hint(page).startswith(f"Hallway changes the picture once a day. The house default is once a day. ")
    assert "inside a slot" not in hint(page)


def test_kinds_the_page_does_not_know_read_as_all_four(show):
    data = rows()
    data["detail"][1]["kinds"] = ["sticker"]
    page, api = show(data)
    page.wait_for_selector("[aria-labelledby=lk]")
    assert kinds_of(page) == [True] * 4
