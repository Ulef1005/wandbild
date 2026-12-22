"""The essential functions, used by a real browser the way a person would, on a phone-sized page."""
import os
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from pictures import jpeg
from wandbild import app, library, render, walls

expect.set_options(timeout=20_000)  # a drawing takes a few seconds, more on a busy machine
PLACES = ("today", "day/plan", "day/week", "day/rules", "art", "art/new", "setup", "setup/displays", "setup/cards",
          "setup/look", "setup/home")
UNFIT = """() => {
  const wide = document.documentElement.scrollWidth > innerWidth + 1 ? ['page scrolls sideways'] : [];
  const small = [...document.querySelectorAll('button, a[href], select, summary, label')].filter(item => {
    const box = item.getBoundingClientRect();
    return box.width && !item.closest('p') && (box.height < 43.5 || box.width < 43.5);
  }).map(item => `${item.tagName} ${item.className} ${item.textContent}`);
  return [...wide, ...small];
}"""


@pytest.fixture
def server(home):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app.app, port=port, log_level="error"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    while not running.started:
        assert thread.is_alive(), "the server did not start"
        time.sleep(.02)
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join(60)  # a drawing under way ends first


@pytest.fixture
def phone():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)
        context = browser.new_context(viewport={"width": 320, "height": 700}, reduced_motion="reduce")
        context.set_default_timeout(12000)
        page = context.new_page()
        page.wrong = []
        page.on("console", lambda message: message.type == "error" and page.wrong.append(message.text))
        page.on("pageerror", lambda error: page.wrong.append(str(error)))
        yield page
        browser.close()


def test_from_the_first_run_to_a_picture_on_the_wall(server, phone):
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()

    phone.get_by_role("button", name="Add a display").click()
    phone.get_by_role("button", name="Web screen").click()
    phone.get_by_label("Where does it hang?").fill("Kitchen")
    phone.get_by_role("dialog").get_by_role("button", name="Add", exact=True).click()
    screen_address = phone.locator(".address code").inner_text()
    phone.keyboard.press("Escape")

    # two photos at once, private, with a name that did not exist before
    phone.goto(f"{server}/#/art/add")
    phone.get_by_label("New in People").fill("Mia")
    phone.keyboard.press("Enter")
    phone.set_input_files("input[type=file]", [
        {"name": "IMG_1.jpg", "mimeType": "image/jpeg", "buffer": jpeg("navy", taken="2026:07:03 10:00:00")},
        {"name": "Boat.jpg", "mimeType": "image/jpeg", "buffer": jpeg("teal")}])
    expect(phone.get_by_role("heading", name="New pictures")).to_be_visible()
    phone.get_by_role("button", name="Describe all 2").click()
    people = phone.get_by_role("group", name="People")
    expect(people.get_by_role("button", name="Mia")).to_have_attribute("aria-pressed", "true")
    expect(phone.get_by_role("button", name="Summer", exact=True)).to_have_attribute("aria-pressed", "mixed")
    sea = phone.get_by_role("group", name="What it shows").get_by_role("button", name="Sea", exact=True)
    sea.click()
    expect(sea).to_have_attribute("aria-pressed", "true")
    phone.keyboard.press("Escape")

    # the screen in the kitchen shows one of them, and then the one that is chosen
    screen = phone.context.new_page()
    screen.goto(screen_address)
    until = time.monotonic() + 60  # the screen asks every ten seconds, and a drawing takes a few more
    while not screen.evaluate("[...document.images].some(image => image.naturalWidth > 1000)"):
        assert time.monotonic() < until, ("the screen stays empty", walls.every()[0]["now"], [path.name for path in render.folder().iterdir()],
                                          screen.evaluate("[...document.images].map(image => [image.src, image.naturalWidth])"))
        time.sleep(.1)
    phone.goto(f"{server}/#/today")
    phone.get_by_role("button", name="Choose").click()
    phone.get_by_role("button", name="Boat").click()
    expect(phone.get_by_role("heading", name="Boat")).to_be_visible()
    expect(phone.get_by_text("You chose it")).to_be_visible()
    phone.get_by_role("button", name="Back to the plan").click()
    expect(phone.get_by_text("You chose it")).to_be_hidden()

    for place in PLACES:
        phone.goto(f"{server}/#/{place}")
        phone.locator("h1").wait_for()
        assert phone.evaluate(UNFIT) == [], place
    assert phone.wrong == []


def test_the_day_can_be_changed_and_taken_back(server, phone):
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Day", exact=True).click()
    phone.get_by_role("button", name="Add a moment").click()
    phone.get_by_label("Name").fill("Lunch")
    phone.get_by_label("Starts at").fill("12:00")
    phone.get_by_role("button", name="Save").click()
    phone.get_by_role("button", name="Lunch").click()
    phone.get_by_role("button", name="Remove this moment").click()
    expect(phone.get_by_role("button", name="Lunch")).to_be_hidden()
    phone.get_by_role("button", name="Undo").click()
    expect(phone.get_by_role("button", name="Lunch")).to_be_visible()

    phone.get_by_role("radio", name="Rules").check()
    halloween = phone.get_by_role("switch", name="Use Halloween")
    with phone.expect_response(lambda answer: "/plan/rules/" in answer.url and answer.ok):
        halloween.uncheck()
    phone.reload()
    expect(halloween).not_to_be_checked()

    phone.get_by_role("button", name="Add a custom rule").click()
    phone.get_by_label("When the display shows").select_option("art")
    phone.get_by_role("button", name="Wide", exact=True).click()
    phone.get_by_role("button", name="Save").click()
    mine = phone.get_by_role("button", name="When art hangs alone, only use pictures tagged “Wide”")
    expect(mine).to_be_visible()
    assert phone.evaluate(UNFIT) == []
    mine.click()
    phone.get_by_role("button", name="Remove this rule").click()
    expect(mine).to_be_hidden()
    assert phone.wrong == []


def test_a_tag_is_put_in_the_background(server, phone):
    picture = library.add(jpeg(), tags=["swimming", "mountains"], title="Pool", reviewed=1)["id"]
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Art", exact=True).click()
    phone.get_by_role("button", name="Pool", exact=True).click()
    phone.get_by_role("group", name="Only in the background").get_by_role("button", name="Mountains").click()
    expect(phone.get_by_role("group", name="Only in the background").get_by_role("button", name="Mountains")).to_have_attribute("aria-pressed", "true")
    expect(phone.locator(".chip.side")).to_have_text("Mountains")
    assert library.get(picture)["side"] == ["mountains"] and phone.evaluate(UNFIT) == [] and phone.wrong == []
