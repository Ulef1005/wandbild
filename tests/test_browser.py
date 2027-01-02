"""The essential functions, used by a real browser the way a person would, on a phone-sized page."""
import os
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from pictures import jpeg, no_nights
from wandbild import app, auth, cards, db, kit, library, plan, render, walls, web

expect.set_options(timeout=20_000)  # a drawing takes a few seconds, more on a busy machine
PLACES = ("today", "day/plan", "day/week", "day/rules", "art", "art/new", "setup", "setup/displays", "setup/cards",
          "setup/albums", "setup/tags", "setup/look", "setup/home")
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
    no_nights()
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
    phone.get_by_role("radio", name="Collage").check()
    phone.get_by_role("radio", name="One large").check()
    assert phone.evaluate(UNFIT) == []
    phone.get_by_text("More", exact=True).click()
    phone.get_by_label("Minutes until the next picture").fill("3")
    phone.get_by_role("button", name="Save").click()
    expect(phone.get_by_role("alert")).to_contain_text("at least 5 minutes")
    assert len(phone.wrong) == 1 and "422" in phone.wrong.pop()  # the browser logs the refusal
    phone.get_by_label("Minutes until the next picture").fill("30")
    expect(phone.get_by_text("Colour tone")).to_have_count(0)  # no display here can be dimmed
    assert phone.evaluate(UNFIT) == []
    phone.get_by_role("button", name="Save").click()
    expect(phone.get_by_role("button", name="Lunch")).to_contain_text("new every 30 minutes")
    expect(phone.get_by_role("button", name="Lunch")).to_contain_text("Collage")
    phone.get_by_role("button", name="Lunch").click()
    expect(phone.get_by_role("radio", name="One large")).to_be_checked()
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


SHOEBOX = """
from wandbild.kit import Album, Albums, NeedsSetup, Photo, album_source, secret
from pictures import jpeg

@album_source("shoebox", "Shoebox", about="Old prints", settings=[secret("key", "Key")])
class Shoebox(Albums):
    def albums(self):
        if self.settings["key"] != "open":
            raise NeedsSetup("This key does not fit.")
        return [Album("1", "Lake House", 2), Album("2", "Work", 1)]
    def photos(self, album):
        return [Photo(album.id + "a", "a.jpg", "2025-07-01"), Photo(album.id + "b", "b.jpg")]
    def picture(self, photo):
        return jpeg("navy" if photo.id == "1a" else "teal")
"""


def test_an_album_is_chosen_and_its_photos_arrive(home, server, phone):
    (home / "albums_from").mkdir(exist_ok=True)
    (home / "albums_from" / "shoebox.py").write_text(SHOEBOX)
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Setup", exact=True).click()
    phone.get_by_role("button", name="Photo albums").click()
    phone.get_by_role("button", name="Shoebox").click()
    sheet = phone.get_by_role("dialog")
    sheet.get_by_label("Key").fill("wrong")
    sheet.get_by_role("button", name="Connect").click()
    expect(sheet.get_by_role("alert")).to_have_text("This key does not fit.")
    phone.wrong.clear()  # the browser reports the refusal, too
    sheet.get_by_label("Key").fill("open")
    sheet.get_by_role("button", name="Connect").click()
    sheet.get_by_role("switch", name="Lake House").check()
    assert phone.evaluate(UNFIT) == []
    sheet.get_by_role("button", name="Save").click()
    expect(phone.get_by_text("2 photos from 1 album")).to_be_visible()
    assert [set(picture["tags"]) for picture in library.find()] == [{"lake-house", "wide"}, {"lake-house", "wide", "summer"}] \
        or [set(picture["tags"]) for picture in library.find()] == [{"lake-house", "wide", "summer"}, {"lake-house", "wide"}]
    phone.get_by_role("button", name="Shoebox").click()
    if os.environ.get("APP_SHOT"):
        expect(sheet.get_by_role("switch", name="Work")).to_be_visible()
        phone.screenshot(path=os.environ["APP_SHOT"], full_page=True)
    sheet.get_by_role("button", name="Disconnect Shoebox").click()
    phone.get_by_role("alertdialog").get_by_role("button", name="Disconnect").click()
    expect(phone.get_by_text("Old prints")).to_be_visible()
    until = time.monotonic() + 20
    while library.find():
        assert time.monotonic() < until, "the photos stay"
        time.sleep(.1)
    assert phone.wrong == []


SEER = """
from wandbild.kit import NeedsSetup, Seen, Tagger, secret, tagger


@tagger("seer", "Seer", about="An invented service", settings=[secret("key", "Key")])
class Seer(Tagger):
    def each(self):
        return .001
    def check(self):
        if self.settings["key"] != "open":
            raise NeedsSetup("This key does not fit.")
    def look(self, jpeg, tags):
        return Seen(["winter", "snow"], ["mountains"], .0004)
"""


def test_tags_are_suggested_and_a_person_decides(home, server, phone):
    (home / "taggers").mkdir(exist_ok=True)
    (home / "taggers" / "seer.py").write_text(SEER)
    painting = library.add(jpeg("teal"), title="Cabin", reviewed=1, private=0)["id"]
    secret = library.add(jpeg("pink"), title="Mia", reviewed=1)["id"]
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Setup", exact=True).click()
    phone.get_by_role("button", name="Suggested tags").click()
    phone.get_by_role("button", name="Seer").click()
    sheet = phone.get_by_role("dialog")
    sheet.get_by_label("Key").fill("open")
    sheet.get_by_role("button", name="Connect").click()
    expect(phone.get_by_role("switch", name="Send private pictures, too")).not_to_be_checked()
    assert phone.evaluate(UNFIT) == []
    phone.get_by_role("button", name="Look at 1 older picture").click()
    phone.get_by_role("alertdialog").get_by_role("button", name="Look").click()
    phone.get_by_role("button", name="1 picture with suggestions").click()
    card = phone.get_by_role("listitem", name="Cabin")
    card.get_by_role("button", name="Snow").click()
    expect(card.get_by_role("button", name="Snow")).to_have_attribute("aria-pressed", "false")
    assert phone.evaluate(UNFIT) == []
    if os.environ.get("APP_SHOT"):
        phone.screenshot(path=os.environ["APP_SHOT"], full_page=True)
    assert set(library.get(painting)["tags"]) == {"wide"}
    card.get_by_role("button", name="Add", exact=True).click()
    expect(phone.get_by_text("Nothing to decide")).to_be_visible()
    now = library.get(painting)
    assert set(now["tags"]) == {"wide", "winter", "mountains"} and now["side"] == ["mountains"]
    assert set(library.get(secret)["tags"]) == {"wide"} and phone.wrong == []


def test_this_week_shows_collages_and_follows_a_change_by_itself(server, phone):
    phone.clock.install()
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("button", name="Add a display").wait_for()
    walls.put({"kind": "web-screen", "name": "Kitchen"})
    for n in range(1, 8):
        library.add(jpeg((n * 30, 90, 90), size=(420, 600)), tags=["sea"], private=0)
    for day in plan.DAYS:
        plan.put_moment({"day": day, "start": "12:00", "name": "Gallery"})
    phone.goto(f"{server}/#/day/week")
    tomorrow = phone.locator(".weekday").nth(1).locator("figure", has_text="Gallery")
    expect(tomorrow.locator("img")).to_have_count(1)
    for moment in plan.moments():
        if moment["name"] == "Gallery":
            plan.put_moment({"show": "collage", "layout": "side-by-side"}, moment["id"])
    phone.clock.fast_forward(16000)
    expect(tomorrow).to_contain_text("Collage of 3 pictures: Sea")
    expect(tomorrow.locator("img")).to_have_count(3)
    phone.wait_for_function("[...document.querySelectorAll('.several img')].slice(0, 3).every(image => image.naturalWidth)")
    if os.environ.get("SHOT"):
        phone.screenshot(path=os.environ["SHOT"])
    assert phone.evaluate(UNFIT) == [] and phone.wrong == []


CONTRAST = """() => {
  const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const light = color => {
    pen.fillStyle = color; pen.fillRect(0, 0, 1, 1);
    const [r, g, b] = [...pen.getImageData(0, 0, 1, 1).data].map(part => part / 255).map(part => part <= .04045 ? part / 12.92 : ((part + .055) / 1.055) ** 2.4);
    return .2126 * r + .7152 * g + .0722 * b;
  };
  const ratio = (one, two) => { const [low, high] = [light(one), light(two)].sort((a, b) => a - b); return (high + .05) / (low + .05); };
  const bar = document.querySelector('.segmented'), tab = getComputedStyle(bar.querySelector('input:checked + span'));
  return [ratio(tab.backgroundColor, getComputedStyle(bar).backgroundColor), ratio(tab.color, tab.backgroundColor)];
}"""


def test_the_selected_tab_stands_out_in_light_and_dark(server, phone):
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Day", exact=True).click()
    for scheme, wall in (("light", "rgb(233, 234, 230)"), ("dark", "rgb(16, 28, 24)")):
        phone.emulate_media(color_scheme=scheme)
        expect(phone.locator("body")).to_have_css("background-color", wall)  # the colours follow a moment later
        expect(phone.locator(".segmented").first).to_be_visible()
        against_bar, text = phone.evaluate(CONTRAST)
        assert against_bar >= 3 and text >= 4.5, scheme


def test_thousands_of_pictures_stay_quick_and_can_be_sorted(server, phone):
    with db.connect() as c:
        c.executemany("INSERT INTO pictures (sha, title, artist, private, reviewed, width, height, colour, added_at, shown_at) VALUES (?,?,?,0,1,?,?,?,?,?)",
                      [(f"{n:064x}", f"Work {n}", "" if n % 2 else f"Artist {n}", 300 + n % 7 * 60, 400, f"#{n % 256:02x}4080", n, n if n % 3 else None)
                       for n in range(1, 3001)])
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Art", exact=True).click()
    tiles, first = phone.locator(".tile"), phone.locator(".tile").first
    expect(phone.get_by_text("3,000 pictures")).to_be_visible()
    expect(first).to_have_accessible_name("Work 3000")
    assert 0 < tiles.count() < 80 and phone.evaluate(UNFIT) == []
    for order, name in (("Oldest first", "Work 1"), ("Title", "Work 1"), ("Artist", "Work 2"), ("Shown last", "Work 2999"), ("Not shown for longest", "Work 3000")):
        phone.get_by_label("Sort by").select_option(order)
        expect(first).to_have_accessible_name(name)
    phone.get_by_label("Sort by").select_option("Title")
    phone.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
    expect(phone.get_by_role("button", name="Work 3000", exact=True)).to_be_in_viewport()
    assert tiles.count() < 80
    phone.get_by_role("button", name="Work 3000", exact=True).click()
    asked = []
    phone.on("request", lambda request: asked.append((request.method, request.url.split("/api/v1")[-1])))
    phone.get_by_label("Title", exact=True).fill("The last one")
    phone.get_by_label("Title", exact=True).blur()
    phone.get_by_role("button", name="Close").click()
    phone.get_by_label("Search").fill("last one")
    expect(phone.get_by_text("1 picture", exact=True)).to_be_visible()
    expect(first).to_have_accessible_name("The last one")
    assert ("PATCH", "/pictures") in asked and ("GET", "/pictures") not in asked  # a change does not load everything again
    phone.reload()
    expect(phone.get_by_label("Sort by")).to_have_value("title")


def test_light_and_a_sensor_are_set_on_the_pages(server, phone):
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("link", name="Day", exact=True).wait_for()
    number = walls.put({"kind": "samsung-frame", "name": "Hall", "settings": {"address": "192.0.2.10"}})  # nothing answers there
    phone.goto(f"{server}/#/day/plan")
    phone.get_by_role("button", name="Add a moment").click()
    phone.get_by_label("Name").fill("Dusk")
    phone.get_by_label("Starts at").fill("19:00")
    phone.get_by_text("More", exact=True).click()
    phone.get_by_role("switch", name="Brightness").check()
    phone.get_by_role("slider", name="Brightness, from 0 to 10").fill("2")
    phone.get_by_role("switch", name="Colour tone").check()
    expect(phone.get_by_text("2 of 10")).to_be_visible()
    assert phone.evaluate(UNFIT) == []
    if os.environ.get("SHOTS"):
        phone.get_by_role("slider", name="Colour tone, from Cooler to Warmer").scroll_into_view_if_needed()
        phone.screenshot(path=f"{os.environ['SHOTS']}/light-moment.png")
    phone.get_by_role("button", name="Save").click()
    dusk = phone.get_by_role("button", name="Dusk")
    expect(dusk).to_contain_text("brightness 2 of 10, warmer")
    dusk.click()
    phone.get_by_role("switch", name="Colour tone").uncheck()
    phone.get_by_role("button", name="Save").click()
    expect(dusk).not_to_contain_text("warmer")
    assert [m["light"] for m in plan.moments() if m["name"] == "Dusk"] == [{"brightness": 2}]

    phone.goto(f"{server}/#/setup/displays/{number}")
    phone.get_by_text("Brightness from a light sensor").click()
    expect(phone.get_by_role("button", name="Open Cards")).to_be_visible()
    card = cards.put({"plugin": "home_assistant", "name": "Light in the hall", "settings": {
        "address": "http://192.0.2.11:8123", "token": "x", "entity": "sensor.hall_light"}})
    phone.reload()
    phone.get_by_text("Brightness from a light sensor").click()
    phone.get_by_role("switch", name="Use a sensor").check()
    phone.get_by_label("Bright room, in lux").fill("200")
    assert phone.evaluate(UNFIT) == []
    if os.environ.get("SHOTS"):
        phone.get_by_label("Bright room, in lux").scroll_into_view_if_needed()
        phone.screenshot(path=f"{os.environ['SHOTS']}/light-sensor.png")
    with phone.expect_response(lambda answer: answer.request.method == "PATCH" and answer.ok):
        phone.get_by_role("button", name="Save").click()
    assert walls.get(number)["sensor"] == {"card": card, "dark": 5, "low": 1, "bright": 200, "high": 8}
    assert phone.wrong == []


def test_a_backup_and_back(server, phone, home, tmp_path_factory):
    auth.set_password("a-long-password")
    library.add(jpeg(), "Sea.jpg")
    phone.goto(server)
    phone.get_by_label("Password").fill("a-long-password")
    phone.get_by_role("button", name="Sign in").click()
    expect(phone.get_by_role("heading", name="Today")).to_be_visible()
    phone.goto(f"{server}/#/setup/home")
    phone.get_by_text("Download a backup").click()
    phone.get_by_label("Your password").fill("a-long-password")
    with phone.expect_download() as got:
        phone.get_by_role("button", name="Download", exact=True).click()
    file = tmp_path_factory.mktemp("got") / got.value.suggested_filename
    got.value.save_as(file)
    phone.get_by_text("Restore a backup").click()
    phone.get_by_label("Your password").fill("a-long-password")
    phone.locator("input[type=file]").set_input_files(file)
    expect(phone.get_by_text("has 1 picture.")).to_be_visible()
    assert phone.evaluate(UNFIT) == []
    phone.get_by_role("button", name="Restore", exact=True).click()
    phone.get_by_role("alertdialog").get_by_role("button", name="Restore").click()
    expect(phone.get_by_text("Start Wandbild again on its computer")).to_be_visible()  # this test's server has no run.py
    assert (home / "restore/ready").exists() and phone.wrong == []


def test_works_from_several_museums_are_added_together(server, phone, monkeypatch):
    def source(number, name, *museums):
        def make(words, home):
            if number == "quiet":
                raise web.Offline("x")
            home.more = home.page == 0
            if number == "late" and home.page == 0:
                return []
            return [kit.Work(f"{home.page}{i}", f"{words} {home.page}{i}", "A Painter", "1700", "https://m/t.jpg", f"https://m/{number}{home.page}{i}.jpg",
                             "https://m/1", "Public domain", museums[0].name) for i in range(3 if number == "one" else 1)]
        return type("S", (), {"id": number, "name": name, "make": staticmethod(make), "museums": museums})()
    sources = {"one": source("one", "One", kit.Museum("one", "Museum One", "Austria")),
               "late": source("late", "Late", kit.Museum("late", "Late Museum", "Austria")),
               "quiet": source("quiet", "Quiet", kit.Museum("quiet", "Quiet Museum", "Italy"))}
    every = kit.add_ons
    monkeypatch.setattr(kit, "add_ons", lambda kind: sources if kind == "art" else every(kind))
    colours = iter(("teal", "navy", "olive", "maroon"))
    monkeypatch.setattr(kit.Home, "picture", lambda self, url, limit=0: jpeg("grey") if url.endswith("t.jpg") else jpeg(next(colours)))
    auth.set_password("a-long-password")
    phone.goto(server)
    phone.get_by_label("Password").fill("a-long-password")
    phone.keyboard.press("Enter")
    phone.goto(f"{server}/#/art")
    phone.get_by_role("button", name="Add", exact=True).first.click()
    phone.get_by_role("radio", name="From a museum").check()
    phone.get_by_label("Search the museums").fill("Sea")
    phone.keyboard.press("Enter")
    phone.get_by_text("No answer from Quiet").wait_for()
    phone.get_by_role("button", name="Show more").click()
    expect(phone.locator(".work")).to_have_count(7)
    phone.locator(".work", has_text="Sea 00").click()
    phone.locator(".work", has_text="Late Museum").click()
    phone.get_by_text("2 chosen").wait_for()
    assert phone.evaluate(UNFIT) == []
    if os.environ.get("SHOTS"):
        phone.screenshot(path=os.environ["SHOTS"] + "/found.png")
    phone.locator(".bar").get_by_role("button", name="Add", exact=True).click()
    phone.get_by_text("2 pictures added.").wait_for()
    expect(phone.get_by_text("Already here")).to_have_count(2)
    assert sorted(item["title"] for item in library.find()) == ["Sea 00", "Sea 10"]
    assert sorted(item["credit"] for item in library.find()) == ["Late Museum", "Museum One"]
    phone.get_by_role("button", name="Museums").click()
    phone.get_by_label("Quiet Museum").uncheck()
    assert phone.evaluate(UNFIT) == []
    if os.environ.get("SHOTS"):
        phone.screenshot(path=os.environ["SHOTS"] + "/museums.png")
    phone.get_by_role("dialog", name="Museums").get_by_role("button", name="Close").click()
    phone.get_by_role("button", name="2 of 3").wait_for()
    assert db.setting("museums_off") == ["quiet:quiet"]
    phone.get_by_role("button", name="2 of 3").click()
    phone.get_by_label("Museum One").uncheck()
    phone.get_by_role("dialog", name="Museums").get_by_role("button", name="Close").click()
    phone.get_by_role("button", name="1 of 3").click()
    held = []
    phone.route("**/api/v1/museums", lambda route: held.append(route) if route.request.method == "PUT" and not held else route.continue_())
    phone.get_by_label("Quiet Museum").check()
    phone.get_by_label("Late Museum").uncheck()  # while the first change is still on its way
    phone.get_by_role("dialog", name="Museums").get_by_role("button", name="Close").click()
    phone.get_by_label("Late Museum").check()
    held[0].fulfill(status=500, body="{}")  # a change that fails must not take back the newer ones
    phone.get_by_role("button", name="2 of 3").wait_for()
    assert db.setting("museums_off") == ["one:one"]
    phone.get_by_role("button", name="2 of 3").click()
    phone.get_by_label("Quiet Museum").uncheck()
    phone.get_by_role("dialog", name="Museums").get_by_role("button", name="Close").click()
    expect(phone.get_by_text("No answer from Quiet")).to_have_count(0)  # until then the search before is on the page
    phone.get_by_text("Nothing free to use among the first works.").wait_for()  # the first page is empty, the next one is not
    phone.get_by_role("button", name="Show more").click()
    expect(phone.locator(".work")).to_have_count(1)


def test_museum_hide_under_4k_drops_chosen_works(server, phone, monkeypatch):
    def make(words, home):
        home.more = False
        return [
            kit.Work("small", "Small Study", "A Painter", "1700", "https://m/t.jpg", "https://m/small.jpg",
                     "https://m/1", "Public domain", "Museum One", pixels=2000),
            kit.Work("large", "Large View", "A Painter", "1700", "https://m/t.jpg", "https://m/large.jpg",
                     "https://m/2", "Public domain", "Museum One", pixels=5000),
            kit.Work("already", "Saved Small", "A Painter", "1700", "https://m/t.jpg", "https://m/already.jpg",
                     "https://m/3", "Public domain", "Museum One", pixels=2500),
        ]

    source = type("S", (), {"id": "one", "name": "One", "make": staticmethod(make),
                            "museums": (kit.Museum("one", "Museum One", "Austria"),)})()
    every = kit.add_ons
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"one": source} if kind == "art" else every(kind))
    colours = iter(("teal", "navy", "olive"))
    monkeypatch.setattr(kit.Home, "picture", lambda self, url, limit=0: jpeg("grey") if url.endswith("t.jpg") else jpeg(next(colours)))
    auth.set_password("a-long-password")
    phone.goto(server)
    phone.get_by_label("Password").fill("a-long-password")
    phone.keyboard.press("Enter")
    phone.goto(f"{server}/#/art")
    phone.get_by_role("button", name="Add", exact=True).first.click()
    phone.get_by_role("radio", name="From a museum").check()
    phone.get_by_label("Search the museums").fill("Sea")
    phone.keyboard.press("Enter")
    expect(phone.locator(".work")).to_have_count(3)

    small_work = phone.locator(".work", has_text="Small Study")
    large_work = phone.locator(".work", has_text="Large View")
    saved_work = phone.locator(".work", has_text="Saved Small")
    expect(small_work).to_contain_text("Under 4K")
    expect(large_work).not_to_contain_text("Under 4K")
    expect(saved_work).to_contain_text("Under 4K")

    saved_work.click()
    bar = phone.get_by_role("toolbar", name="Chosen works")
    expect(bar).to_contain_text("1 chosen")
    bar.get_by_role("button", name="Add", exact=True).click()
    phone.get_by_text("1 picture added.").wait_for()
    expect(saved_work).to_contain_text("Already here")
    expect(saved_work).to_contain_text("Under 4K")

    small_work.click()
    large_work.click()
    expect(bar).to_contain_text("2 chosen")

    phone.get_by_role("switch", name="Hide works under 4K").check()
    expect(phone.locator(".work")).to_have_count(1)
    expect(large_work).to_be_visible()
    expect(small_work).to_have_count(0)
    expect(saved_work).to_have_count(0)
    expect(bar).to_contain_text("1 chosen")

    bar.get_by_role("button", name="Add", exact=True).click()
    expect(large_work).to_contain_text("Already here")
    expect(bar).to_have_count(0)
    assert sorted(item["title"] for item in library.find()) == ["Large View", "Saved Small"]


def test_a_tv_in_the_network_is_picked_from_a_list(server, phone, monkeypatch):
    answers = [[], ["192.168.1.21"]]
    monkeypatch.setattr(kit.Home, "nearby", lambda self, *kinds: answers.pop(0))
    monkeypatch.setattr(kit.Home, "get", lambda self, url, **more: b'{"device": {"name": "[TV] Hall", "modelName": "QE55LS03B", "FrameTVSupport": "true"}}')
    phone.goto(server)
    phone.get_by_label("Choose a password").fill("a-long-password")
    phone.get_by_label("Start with 30 paintings").uncheck()
    phone.get_by_role("button", name="Open the gallery").click()
    phone.get_by_role("button", name="Add a display").click()
    phone.get_by_role("button", name="Samsung The Frame").click()
    expect(phone.get_by_text("Nothing answered.")).to_be_visible()
    expect(phone.get_by_label("Address")).to_be_editable()  # the plain way is always there
    phone.get_by_role("button", name="Search again").click()
    phone.get_by_role("button", name="[TV] Hall").click()
    expect(phone.get_by_label("Address")).to_have_value("192.168.1.21")
    expect(phone.get_by_role("button", name="[TV] Hall")).to_contain_text("Selected")
    assert phone.evaluate(UNFIT) == [] and walls.every() == []
    if os.environ.get("SHOTS"):
        phone.screenshot(path=f"{os.environ['SHOTS']}/find.png")
    phone.get_by_label("Where does it hang?").fill("Hall")
    phone.get_by_role("dialog").get_by_role("button", name="Add", exact=True).click()
    expect(phone.get_by_role("heading", name="Connect the TV")).to_be_visible()
    assert [item["settings"]["address"] for item in walls.every()] == ["192.168.1.21"]
