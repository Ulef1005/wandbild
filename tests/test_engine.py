"""The whole way from the plan to a display, with a fake display and a fake drawing."""
import sqlite3
import time
from datetime import datetime

import pytest

from fake_tv import FakeTv
from pictures import jpeg, no_nights
from wandbild import cards, engine, kit, library, plan, render, walls
from wandbild.tv import TvState

NOON, NIGHT, NEXT = datetime(2026, 7, 15, 12), datetime(2026, 7, 15, 23), datetime(2026, 7, 16, 9)


@pytest.fixture
def tv(home, monkeypatch):
    fake = FakeTv()
    number = walls.put({"kind": "samsung-frame", "name": "Living room", "settings": {"address": "192.0.2.10"}})
    monkeypatch.setattr(walls, "adapter", lambda display: fake)

    def drawn(page):
        path = render.folder() / f"{page.id}.jpg"
        path.write_bytes(b"jpeg")
        return path
    monkeypatch.setattr(render, "jpeg", drawn)
    for colour in ("red", "green", "blue"):
        library.add(jpeg(colour), tags=[colour], private=0)
    plan.reset_moments()
    fake.check = lambda when: engine.check(number, lambda: when)
    fake.number = number
    return fake


def test_a_picture_hangs_for_its_moment_and_is_counted_once(tv):
    first = tv.check(NOON)
    assert first["state"] == "showing" and first["name"] == "Daytime" and tv.shown.startswith("MY_F")
    assert tv.check(NOON.replace(hour=13))["picture"] == first["picture"]
    assert tv.names().count("upload") == 1
    assert [p["shown"] for p in library.find() if p["id"] == first["picture"]] == [1]


def test_the_night_and_the_morning_after(tv):
    tv.check(NOON)
    assert tv.check(NIGHT)["state"] == "resting" and tv.state is TvState.OFF
    assert tv.check(NEXT)["state"] == "showing" and tv.state is TvState.ART


def test_turned_off_by_hand_stays_off_the_next_day_until_show_now(tv):
    tv.check(NOON)
    tv.state = TvState.OFF
    assert tv.check(NIGHT)["state"] == tv.check(NEXT)["state"] == "off_by_hand"
    picture = library.find()[0]["id"]
    walls.hold(tv.number, {"show": "art", "picture": picture})
    assert tv.check(NEXT)["state"] == "showing" and tv.state is TvState.ART
    tv.state = TvState.OFF
    assert tv.check(NEXT)["state"] == "off_by_hand"


def test_show_now_does_not_wake_a_tv_long_after_it_was_asked(tv):
    tv.state = TvState.TV
    walls.hold(tv.number, {"show": "art", "picture": library.find()[0]["id"]}, clock=lambda: time.time() - 600)
    assert tv.check(NOON)["state"] == "in_use"
    tv.state = TvState.OFF
    assert tv.check(NOON)["state"] == "off_by_hand"


def test_a_hold_ends_at_its_time(tv):
    picture = library.find()[0]["id"]
    walls.hold(tv.number, {"show": "art", "picture": picture, "until": "2026-07-15T17:00:00"})
    now = tv.check(NOON)
    assert (now["picture"], now["why"]["kind"]) == (picture, "by_hand")
    assert tv.check(NOON.replace(hour=18))["name"] == "Evening" and walls.get(tv.number)["hold"] is None


def test_a_picture_taken_out_is_replaced_at_once(tv):
    first = tv.check(NOON)["picture"]
    library.change([first], {"never": True})
    assert tv.check(NOON)["picture"] != first


def test_a_private_picture_stays_off_a_display_for_guests(tv):
    for picture in library.find():
        library.change([picture["id"]], {"private": True})
    walls.put({"shows_private": False}, tv.number)
    now = tv.check(NOON)
    assert now["picture"] is None and now["state"] == "left_alone" and "upload" not in tv.names()


def test_a_change_to_the_plan_chooses_again(tv):
    tv.check(NOON)
    moment = next(m for m in plan.moments() if m["name"] == "Daytime" and m["day"] == "weekday")
    colour = next(p["tags"][0] for p in library.find() if p["id"] != tv.check(NOON)["picture"])
    plan.put_moment({"tags": [colour]}, moment["id"])
    engine.Engine().nudge(again=True)
    now = tv.check(NOON)
    assert library.get(now["picture"])["tags"] == [colour, "wide"] and now["why"]["kind"] == "moment"


@pytest.fixture
def half_hourly(tv):
    moment = next(m for m in plan.moments() if m["name"] == "Daytime" and m["day"] == "weekday")
    plan.put_moment({"every": 30}, moment["id"])
    return tv


def test_a_moment_can_change_its_picture_every_so_often(half_hourly):
    first = half_hourly.check(NOON)
    assert half_hourly.check(NOON.replace(minute=29))["picture"] == first["picture"] and first["until"].endswith("12:30:00")
    others = [half_hourly.check(NOON.replace(hour=12 + n // 2, minute=n % 2 * 30))["picture"] for n in (1, 2)]
    assert len({first["picture"], *others}) == 3 and half_hourly.names().count("upload") == 3
    assert [picture["shown"] for picture in library.find()] == [1, 1, 1]
    assert half_hourly.check(NIGHT)["state"] == "resting"


def test_the_next_picture_never_switches_on_what_a_person_switched_off(half_hourly):
    half_hourly.check(NOON)
    half_hourly.state = TvState.OFF
    assert half_hourly.check(NOON.replace(minute=30))["state"] == half_hourly.check(NOON.replace(hour=15))["state"] == "off_by_hand"
    assert half_hourly.state is TvState.OFF and plan.at(NOON.replace(minute=30), 1).key != plan.at(NOON, 1).key


def test_the_only_picture_stays_and_is_counted_once(half_hourly):
    for picture in library.find()[1:]:
        library.remove([picture["id"]])
    for minute in (0, 30):
        assert half_hourly.check(NOON.replace(minute=minute))["state"] == "showing"
    assert [picture["shown"] for picture in library.find()] == [1] and half_hourly.names().count("upload") == 1


def test_a_picture_chosen_with_the_remote_stays_until_the_next_moment(half_hourly):
    half_hourly.check(NOON)
    half_hourly.shown = "SAM-1"
    assert half_hourly.check(NOON.replace(minute=30))["state"] == half_hourly.check(NOON.replace(hour=15))["state"] == "chosen_by_hand"
    assert half_hourly.shown == "SAM-1"
    assert half_hourly.check(NOON.replace(hour=17, minute=1))["state"] == "showing"


def test_a_web_screen_is_ready_without_any_command(tv):
    number = walls.put({"kind": "web-screen", "name": "Tablet"})
    now = engine.check(number, lambda: NOON)
    assert now["state"] == "showing" and render.file_of(now["drawn"])
    assert engine.check(number, lambda: NIGHT)["state"] == "resting"


def test_the_weather_changes_the_picture_and_the_card(tv, monkeypatch):
    snow = library.add(jpeg("white"), tags=["snow"], private=0)["id"]
    card = cards.put({"plugin": "weather", "settings": {"place": "Vienna"}})
    monkeypatch.setattr(cards, "run", lambda add_on, values, home=None: kit.Card("Vienna", "−2", "°", facts={"weather": "snow"}))
    cards.update(card)
    now = tv.check(NOON)
    assert (now["picture"], now["why"]) == (snow, {"kind": "rule", "rule": "snow"})


def test_the_engine_runs_and_keeps_going_after_a_failure(tv):
    tv.fail = {"upload"}
    runs = engine.Engine(every=0.05)
    runs.start()
    try:
        _until(lambda: walls.get(tv.number)["now"] and walls.get(tv.number)["now"].get("state"))
        plan.put_moment({"day": "weekday", "start": "00:00", "name": "All"}), plan.put_moment({"day": "free", "start": "00:00", "name": "All"})
        for moment in plan.moments():
            if moment["name"] != "All":
                plan.remove_moment(moment["id"])
        _until(lambda: walls.get(tv.number)["now"].get("state") == "failed")
        tv.fail = set()
        _until(lambda: walls.get(tv.number)["now"].get("state") == "showing")
    finally:
        runs.stop()


def _until(ready, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if ready():
            return
        time.sleep(0.02)
    raise AssertionError("not in time")


def test_a_change_during_a_check_is_looked_at_right_after_it(monkeypatch):
    runs, seen = engine.Engine(), []

    def slow(number):
        seen.append(number)
        if len(seen) == 1:
            runs._check(number, asked=True)  # someone adds a picture while the first drawing is under way
            runs._check(number)  # the clock alone asks for nothing more
    monkeypatch.setattr(engine, "check", slow)
    runs._check(1)
    assert seen == [1, 1] and not runs._busy and not runs._missed
    runs._check(2)
    assert seen == [1, 1, 2]


def test_what_a_person_asks_for_during_a_check_is_not_lost(tv, monkeypatch):
    first = tv.check(NOON)
    quick = render.jpeg

    def asked_meanwhile(page):
        now = walls.get(tv.number)["now"]
        walls.save(tv.number, hold=None, now=now | {"again": 7.0, "seen": 99.0})  # "Another", and "Back to the plan"
        return quick(page)
    monkeypatch.setattr(render, "jpeg", asked_meanwhile)
    held = next(p["id"] for p in library.find() if p["id"] != first["picture"])
    walls.hold(tv.number, {"show": "art", "picture": held})
    tv.check(NOON)
    display = walls.get(tv.number)
    assert display["hold"] is None and display["now"]["again"] == 7.0
    monkeypatch.setattr(render, "jpeg", quick)
    assert "again" not in tv.check(NOON)


def test_a_display_that_cannot_be_switched_is_never_called_dark(tv, monkeypatch):
    class Paper(kit.Display):
        def status(self):
            return kit.On()

        def show(self, jpeg):
            pass
    monkeypatch.setattr(walls, "adapter", lambda display: Paper({}, 1, render.folder()))
    now = tv.check(NIGHT)
    assert (now["state"], now["show"]) == ("left_alone", "leave")


def test_the_engine_can_be_stopped_and_started_again(tv):
    running = engine.Engine(every=.05)
    for _ in range(2):
        walls.save(tv.number, checked_at=None)
        running.start()
        until = time.monotonic() + 10
        while walls.get(tv.number)["checked_at"] is None:
            assert time.monotonic() < until, "nothing was checked"
            time.sleep(.02)
        running.stop()


def test_the_engine_looks_just_before_and_just_after_the_time_a_frame_goes_dark():
    assert engine._look_at((1000,), (50, 120), 1001) == 1048
    assert engine._look_at((1000,), (50, 120), 1049) == 1065
    assert engine._look_at((1000,), (50, 120), 1066) is None
    assert engine._look_at((1000, 1012), (50, 120), 1049) == 1060
    assert engine._look_at((1000, 1012), (50, 120), 1061) == 1065


def test_a_frame_that_dropped_out_shows_the_same_picture_again(tv):
    tv.drops = (0, 120)
    first = tv.check(NOON)
    tv.check(NOON)
    tv.state = TvState.OFF
    after = tv.check(NOON)
    assert after["state"] == "showing" and tv.state is TvState.ART and after["picture"] == first["picture"]
    assert tv.names().count("upload") == 1


def test_the_extra_look_leaves_a_display_that_is_no_longer_used(tv, monkeypatch):
    looked, running = [], engine.Engine()
    monkeypatch.setattr(running, "_check", looked.append)
    running._look_again(tv.number)
    walls.save(tv.number, enabled=0)
    running._look_again(tv.number)
    assert looked == [tv.number]


def test_a_check_plans_one_extra_look_and_a_stop_cancels_it(tv):
    no_nights()
    tv.drops = (50, 120)
    running = engine.Engine()
    running._check_once(tv.number)
    first = running._looks[tv.number]
    running._check_once(tv.number)
    second = running._looks[tv.number]
    assert first.finished.is_set() and not second.finished.is_set() and 1 < second.interval < 49
    running.stop()
    assert second.finished.is_set()


@pytest.mark.parametrize("colour", ["red", "green", "blue"])
def test_a_custom_rule_changes_what_hangs(tv, colour):
    tv.check(NOON)
    plan.put_custom_rule({"rule": "custom", "settings": {"show": "art", "use": "only", "tags": [colour]}})
    engine.Engine().nudge(again=True)
    assert colour in library.get(tv.check(NOON.replace(minute=5))["picture"])["tags"]


def test_the_cards_go_on_after_a_failed_look_and_no_change_is_lost(tv, monkeypatch):
    running, updates = engine.Engine(), []
    answers = iter([sqlite3.OperationalError("database is locked"), {}, sqlite3.OperationalError("database is locked"), {"rain": True}])

    def facts():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def wait(seconds):
        if running._wake.is_set() or len(updates) > 5:
            running._stop.set()
    monkeypatch.setattr(engine.cards, "facts", facts)
    monkeypatch.setattr(engine.cards, "update_due", lambda: updates.append(1))
    monkeypatch.setattr(running._stop, "wait", wait)
    running._cards()
    assert running._wake.is_set() and len(updates) == 2


def test_a_display_removed_before_upload_gets_nothing(tv, monkeypatch):
    drawn = render.jpeg

    def remove_while_drawing(page):
        walls.remove(tv.number)
        return drawn(page)
    monkeypatch.setattr(render, "jpeg", remove_while_drawing)
    assert tv.check(NOON)["state"] == "removed"
    assert "upload" not in tv.names() and "select" not in tv.names()
    assert not any(d["id"] == tv.number for d in walls.every())


def test_a_display_removed_before_select_is_not_selected(tv):
    upload = tv._upload

    def remove_during_upload(data):
        content_id = upload(data)
        walls.remove(tv.number)
        return content_id
    tv._upload = remove_during_upload
    assert tv.check(NOON)["state"] == "removed"
    assert "upload" in tv.names() and "select" not in tv.names() and "delete" in tv.names()
    assert not any(d["id"] == tv.number for d in walls.every())


def test_holidays_keeps_old_calendar_days_when_an_insert_fails(home, monkeypatch):
    import sys
    from datetime import date
    from types import SimpleNamespace
    from wandbild import db
    today = datetime.now().date()
    old_day = date.fromordinal(today.toordinal() + 5)
    hand_day = date.fromordinal(today.toordinal() + 6)
    plan.set_day(old_day, "free", "Old holiday", "calendar")
    plan.set_day(hand_day, "weekday", "Work", "hand")
    db.put_setting("holidays", "https://example.org/holidays.ics")
    monkeypatch.setattr(kit.Home, "get", lambda self, url: b"ical")
    new_one = date.fromordinal(today.toordinal() + 10)
    new_two = date.fromordinal(today.toordinal() + 11)
    fake_calendar = SimpleNamespace(day_of=lambda start: start,
                                    entries=lambda data, now, days: [(new_one, "First"), (new_two, "Second")])
    monkeypatch.setitem(sys.modules, "wandbild.plugins.calendar", fake_calendar)
    put_day = plan._put_day
    calls = []

    def fail_second(c, day, kind, name="", source="hand"):
        calls.append(day)
        if len(calls) == 2:
            raise sqlite3.OperationalError("boom")
        put_day(c, day, kind, name, source)
    monkeypatch.setattr(plan, "_put_day", fail_second)
    with pytest.raises(sqlite3.OperationalError, match="boom"):
        engine.holidays()
    days = plan.special_days()
    assert old_day.isoformat() in days and days[old_day.isoformat()]["name"] == "Old holiday"
    assert hand_day.isoformat() in days and days[hand_day.isoformat()]["source"] == "hand"
    assert new_one.isoformat() not in days and new_two.isoformat() not in days
