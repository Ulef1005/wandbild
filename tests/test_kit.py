"""Add-ons: one file is enough, a broken one harms nothing, and secrets stay secret."""
from datetime import datetime

import pytest

from wandbild import cards, kit, secrets, walls, web
from wandbild.keeper import Keeper, Kind, Memory, Want

HELLO = '''
from wandbild.kit import Card, plugin, secret, text

@plugin("hello", "Hello", about="Says hello", settings=[text("name", "Name"), secret("key", "Key", required=False)], sample={"name": "Mia"})
def hello(settings, home):
    return Card("Hello", text=settings["name"] + (settings["key"] or ""))
'''
LAMP = '''
from wandbild.kit import Display, On, Off, display

SEEN = []

@display("lamp", "Lamp")
class Lamp(Display):
    def status(self):
        return On()
    def show(self, jpeg):
        SEEN.append(jpeg)
'''


@pytest.fixture(autouse=True)
def clean():
    kit._found.clear()
    yield
    kit._found.clear()


def test_a_file_in_the_folder_is_all_it_takes(home):
    kit.scan()
    (home / "plugins" / "hello.py").write_text(HELLO)
    assert kit.add_ons("plugin")["hello"].own and cards.sample("hello")["text"] == "Mia"
    number = cards.put({"plugin": "hello", "settings": {"name": "Jonas"}})
    cards.update(number)
    assert cards.fresh()[number]["text"] == "Jonas"
    (home / "plugins" / "hello.py").unlink()
    assert "hello" not in kit.add_ons("plugin")
    assert cards.get(number)["error"] and cards.fresh() == {}


@pytest.mark.parametrize("text, words", [("def x(:", "line 1"), ("1/0", "ZeroDivisionError"), ("x = 1", "no @plugin")])
def test_a_broken_file_is_named_and_the_others_work(home, text, words):
    kit.scan()
    (home / "plugins" / "broken.py").write_text(text)
    assert words in kit.problems()[0]["error"] and "weather" in kit.add_ons("plugin")


def test_a_display_that_only_shows_works_and_gets_each_picture_once(home):
    kit.scan()
    (home / "displays" / "lamp.py").write_text(LAMP)
    lamp = walls.adapter(walls.get(walls.put({"kind": "lamp"})))
    keeper, memory = Keeper(lamp, lambda memory: None), Memory()
    for picture in ("a", "a", "b"):
        why, memory = keeper.check(Want(Kind.SHOW, "m", picture), memory, picture.encode)
        assert why == "showing"
    assert type(lamp).show.__globals__["SEEN"] == [b"a", b"b"]


@pytest.mark.parametrize("number", ["bins", "birthdays", "calendar", "countdown", "home_assistant", "line_of_day", "moon", "note",
                                    "weather", "weather_warnings", "web_data", "what_to_wear"])
def test_every_shipped_plug_in_shows_a_sample(home, number):
    assert not kit.problems() and cards.sample(number)["title"] is not None


def test_secrets_are_encrypted_and_never_listed(home):
    kit.scan()
    (home / "plugins" / "hello.py").write_text(HELLO)
    number = cards.put({"plugin": "hello", "settings": {"name": "A", "key": "s3cret-value"}})
    card = cards.get(number)
    assert card["secrets"] == ["key"] and "s3cret-value" not in repr(card)
    assert b"s3cret-value" not in b"".join(p.read_bytes() for p in home.glob("wandbild-gallery.db*"))
    assert (home / "secrets.key").stat().st_mode & 0o077 == 0
    cards.put({"settings": {"name": "B"}}, number)
    cards.update(number)
    assert cards.fresh()[number]["text"] == "Bs3cret-value"
    cards.remove(number)
    assert secrets.names("card.") == set()


def test_a_failed_update_keeps_the_last_answer_and_says_why(home, monkeypatch):
    number = cards.put({"plugin": "web_data", "settings": {"title": "Sun", "address": "https://example.org/x", "path": "a.0"}})
    monkeypatch.setattr(web, "request", lambda *a, **k: b'{"a": [5]}')
    cards.update(number)
    monkeypatch.setattr(web, "request", lambda *a, **k: (_ for _ in ()).throw(web.NotAllowed("https://example.org/x")))
    cards.update(number)
    card = cards.get(number)
    assert cards.fresh()[number]["value"] == "5" and card["error"].startswith("Access was refused") and "example" not in card["error"]


def test_wrong_settings_are_explained(home):
    for settings, words in (({}, "Town is missing"), ({"place": "X", "unit": "kelvin"}, "choose one")):
        with pytest.raises(kit.NeedsSetup, match=words):
            cards.try_out("weather", settings)
    with pytest.raises(cards.Wrong):
        cards.put({"plugin": "weather", "settings": {"other": 1}})


ICAL = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1
DTSTART:20260701T160000
DTEND:20260701T170000
RRULE:FREQ=WEEKLY
SUMMARY:Swimming
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:20260715
SUMMARY:School trip
END:VEVENT
BEGIN:VEVENT
UID:3
DTSTART:20260715T080000
DTEND:20260715T090000
SUMMARY:Over already
END:VEVENT
END:VCALENDAR"""


def test_the_calendar_repeats_sorts_and_leaves_out_what_is_over(home, monkeypatch):
    monkeypatch.setattr(web, "request", lambda *a, **k: ICAL)
    add_on = kit.add_ons("plugin")["calendar"]
    ask = lambda **more: cards.run(add_on, {"link": "https://example.org/c"} | more,  # noqa: E731
                                   kit.Home(datetime(2026, 7, 15, 12), "de"))
    assert [(i.when, i.text) for i in ask().items] == [("Heute", "School trip"), ("Heute 16:00", "Swimming")]
    assert [i.text for i in ask(only="swim").items] == ["Swimming"]
    assert ask(only="nothing") is None


def test_birthdays_tell_the_rules_only_on_the_day(home):
    add_on = kit.add_ons("plugin")["birthdays"]
    ask = lambda day: cards.run(add_on, {"people": "Mia 2017-03-09, Oma Resi 1948-02-29"}, kit.Home(datetime(2026, 3, day)))  # noqa: E731
    assert ask(9).facts == {"birthday": ["Mia"]} and ask(9).items[0].note == "9 years"
    assert not ask(8).facts["birthday"] and ask(20) is None
    with pytest.raises(kit.NeedsSetup, match="name and a date"):
        cards.run(add_on, {"people": "Mia"})


def test_the_frame_is_never_contacted_before_it_is_paired(home):
    from wandbild.tv import TvState
    display = walls.get(walls.put({"kind": "samsung-frame", "settings": {"address": "192.0.2.10"}}))
    tv = walls.adapter(display)
    with tv.session():
        assert tv.read().state is TvState.UNKNOWN


def test_a_display_needs_its_address_and_an_own_name(home):
    with pytest.raises(walls.Wrong, match="Address is missing"):
        walls.put({"kind": "samsung-frame"})
    walls.put({"kind": "web-screen", "name": "Hall"})
    with pytest.raises(walls.Wrong, match="already"):
        walls.put({"kind": "web-screen", "name": "hall"})


@pytest.mark.parametrize("there, followed", [
    ("https://images2.museum.org/a.jpg", True), ("/b.jpg", True), ("http://images2.museum.org/a.jpg", False),
    ("https://elsewhere.org/a.jpg", False), ("", False)])
def test_a_museum_picture_moves_only_inside_its_own_site(monkeypatch, there, followed):
    asked = []

    def request(url, **more):
        asked.append(url)
        assert more["public_only"]
        if len(asked) == 1:
            failed = web.HTTPFailed("HTTP 302")
            failed.moved = there
            raise failed
        return b"picture"
    monkeypatch.setattr(web, "request", request)
    if followed:
        assert web.picture("https://images.museum.org/a.jpg", label="x", limit=9) == b"picture"
    else:
        with pytest.raises(web.HTTPFailed):
            web.picture("https://images.museum.org/a.jpg", label="x", limit=9)
    assert len(asked) == 1 + followed


def test_the_met_leaves_out_what_is_not_free(home):
    class Museum(kit.Search):
        def json(self, url, headers=None):
            if "search" in url:
                self.url = url
                return {"objectIDs": [1, 2, 3], "total": 30}
            if url.endswith("/3"):
                raise web.Offline("x")
            return {"objectID": 1, "title": "Waves", "isPublicDomain": url.endswith("/1"), "objectURL": "https://m/1",
                    "primaryImage": "https://m/large.jpg", "primaryImageSmall": "https://m/small.jpg"}
    asked = Museum(page=0)
    assert [work.id for work in kit.add_ons("art")["met"].make("waves", asked)] == ["1"] and asked.more
    last = Museum(page=1)
    kit.add_ons("art")["met"].make("waves", last)
    assert not last.more and "offset=24" in last.url


def test_an_answer_to_old_settings_is_not_kept(home, monkeypatch):
    number = cards.put({"plugin": "birthdays", "name": "Family"})

    def changed_meanwhile(add_on, values, home=None):
        cards.put({"name": "Friends"}, number)
        return kit.Card("Old", "1")
    monkeypatch.setattr(cards, "run", changed_meanwhile)
    cards.update(number)
    assert cards.get(number)["result"] is None


def test_a_plug_in_display_that_loses_its_connection_is_put_to_sleep_again(tmp_path):
    asked = []

    class Lamp(kit.Display):
        def status(self):
            return kit.On()

        def show(self, jpeg):
            pass

        def sleep(self):
            asked.append(1)
            raise ConnectionResetError("gone")
    rest, memory = Want(Kind.REST, "d1 22:00"), Memory()
    for _ in range(2):
        keeper = Keeper(Lamp({}, 1, tmp_path), lambda new: None)
        state, memory = keeper.check(rest, memory, bytes)
        assert state == "sleep_failed"
    assert len(asked) == 2


def test_a_card_and_its_key_are_saved_together(home, monkeypatch):
    kit.scan()
    (home / "plugins" / "hello.py").write_text(HELLO)

    def fails(*_):
        raise OSError("the disk is full")
    monkeypatch.setattr(secrets, "put", fails)
    with pytest.raises(OSError):
        cards.put({"plugin": "hello", "settings": {"name": "A", "key": "s3cret-value"}})
    assert cards.every() == []
