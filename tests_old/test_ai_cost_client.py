"""The price of tagging in the admin app (#286, #61 slice 3, AD58 and AD53, frames 71 and 66): the price per picture, this
month's spend and the cap, the estimate before an import, the pause at the cap. The app shows what the server says; these
checks change the server's numbers and read the page. They run in Chromium and are skipped where no browser runs (CI)."""
from test_import_client import Api, browser, job, pick, server, show, text  # noqa: F401  (the fixtures and the stubbed server)


def test_the_price_per_picture_and_the_estimate_follow_the_servers_numbers(show):
    page, _ = show(setup=lambda api: api.ai.update(estimate_per_picture_eur=0.05, spent={"month": "2026-12", "eur": 4.9, "pictures": 98}))
    assert "About 0.05 EUR a picture." in text(page) and "Monthly cap: 5 EUR." in text(page)
    pick(page, "a.jpg", "b.jpg", "c.jpg")
    page.wait_for_selector("text=3 pictures chosen.")
    assert "Expected cost: about 0.15 EUR." in text(page) and "4.9 of 5 EUR are used this month." in text(page)


def test_a_cap_the_server_changed_is_the_cap_the_page_names(show):
    page, _ = show(setup=lambda api: api.ai["limits"].update(cap_eur=2.5))
    assert "Monthly cap: 2.5 EUR." in text(page)
    pick(page, "a.jpg")
    page.wait_for_selector("text=1 picture chosen.")
    assert "of 2.5 EUR are used this month." in text(page)


def test_at_the_cap_the_import_says_why_and_offers_the_cap_and_resume(show):
    def setup(api):
        api.ai["limits"]["cap_eur"] = 3.0
        api.jobs.update({12: job(12, "paused", "cap", items=(("a.jpg", "done"), ("b.jpg", "waiting")))})
    page, _ = show(setup=setup)
    page.wait_for_selector(".note.err")
    note = page.inner_text(".note.err")
    assert "The monthly cap of 3 EUR is reached" in note and "Tagging is paused and 1 picture waits." in note
    assert [b.inner_text() for b in page.locator(".note.err .btn").all()] == ["Raise the cap", "Resume"]


def test_with_no_price_there_is_no_estimate_to_show(show):
    page, _ = show(setup=lambda api: api.ai.update(estimate_per_picture_eur=None))
    pick(page, "a.jpg", "b.jpg")
    page.wait_for_selector("text=2 pictures chosen.")
    assert "Expected cost" not in text(page)
