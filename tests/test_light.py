"""Brightness and tone: set for a moment, given back after it, and never against someone at the display."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from fake_tv import FakeTv
from test_keeper import LEAVE, REST, Room, show
from wandbild import cards, db, engine, kit, light, plan, walls
from wandbild.displays.samsung_frame import SamsungFrame
from wandbild.tv import Tv, TvError, TvState, implements

DARK = {"brightness": 2, "tone": 3}


def evening(want=DARK, moment="d1 17:00", **more):
    return show(moment, light=want, lit_for=moment, **more)


def day(moment="d2 08:00"):
    return show(moment, light={}, lit_for=moment)


def sent(room):
    return [call[1:] for call in room.tv.calls if call[0] == "set_light"]


def test_a_moment_makes_it_darker_and_warmer_and_the_next_gives_it_back():
    room = Room()
    assert room.check(evening())[0] == "showing" and room.tv.lit == DARK
    calls = len(sent(room))
    room.check(evening())
    assert len(sent(room)) == calls == 2 and room.tv.names().count("light") == 1  # asked once, not every half minute
    room.check(day())
    assert room.tv.lit == {"brightness": 6, "tone": 0} and room.memory.light["set"] == {}
    room.check(day())
    assert len(sent(room)) == 4


def test_without_a_wish_nothing_is_read_or_sent():
    room = Room()
    room.check(day())
    assert "light" not in room.tv.names() and sent(room) == []


@pytest.mark.parametrize("state", [TvState.TV, TvState.OFF, TvState.UNKNOWN])
def test_a_display_in_use_or_off_keeps_its_light(state):
    room = Room(state=state)
    room.check(evening())
    assert "light" not in room.tv.names() and sent(room) == []


@pytest.mark.parametrize("want", [REST, LEAVE])
def test_a_rest_and_leave_alone_touch_no_light(want):
    room = Room()
    room.check(replace(want, light={"brightness": 9}, lit_for=want.moment))
    assert sent(room) == [], "a display that Wandbild never dimmed"
    room = Room()
    room.check(evening())
    calls = len(sent(room))
    room.check(replace(want, light={"brightness": 9}, lit_for=want.moment))
    assert len(sent(room)) == calls and room.memory.light["before"] == {"brightness": 6, "tone": 0}


@pytest.mark.parametrize("someone", ["watches", "chooses a picture"])
@pytest.mark.parametrize("point", ["light", "set_light"])
def test_someone_who_takes_over_between_two_commands_is_left_alone(someone, point):
    room = Room()
    real = getattr(room.tv, f"_{point}")

    def then(*values):
        out = real(*values)
        if someone == "watches":
            room.tv.state = TvState.TV
        else:
            room.tv.shown = "SAM-2"
        return out
    setattr(room.tv, f"_{point}", then)
    room.check(evening())
    assert len(sent(room)) == (0 if point == "light" else 1)


@pytest.mark.parametrize("arrived", [0, 1, 2])
def test_a_crash_between_two_commands_does_not_lose_the_old_values(arrived):
    room = Room()
    real, left = room.tv._set_light, [arrived]

    def crash(key, value):
        if not left[0]:
            raise KeyboardInterrupt
        left[0] -= 1
        real(key, value)
    room.tv._set_light = crash
    if arrived < 2:
        with pytest.raises(KeyboardInterrupt):
            room.check(evening())
    else:
        room.check(evening())
    room.memory = room.saves[-1]  # what a new start finds
    room.tv._set_light = real
    room.check(evening())
    assert room.tv.lit == DARK
    room.check(day())
    assert room.tv.lit == {"brightness": 6, "tone": 0}


@pytest.mark.parametrize("answer", [{}, {"brightness": 2}, {"tone": 0}])
def test_a_crash_and_then_a_poor_answer_do_not_lose_the_old_values(answer):
    room = Room()
    real = room.tv._set_light

    def crash(key, value):
        if key == "tone":
            raise KeyboardInterrupt
        real(key, value)
    room.tv._set_light = crash
    with pytest.raises(KeyboardInterrupt):
        room.check(evening())
    room.memory, room.tv._set_light = room.saves[-1], real
    full, room.tv.lit = room.tv.lit, answer
    room.check(evening())
    room.tv.lit = full
    room.check(evening())
    assert room.tv.lit == DARK
    room.check(day())
    assert room.tv.lit == {"brightness": 6, "tone": 0}


def test_an_empty_answer_is_asked_again_but_not_forever():
    room = Room()
    full, room.tv.lit = room.tv.lit, {}
    room.check(evening())
    room.tv.lit = full
    room.check(evening())
    assert room.tv.lit == DARK
    room = Room()
    room.tv.lit = {"brightness": 999}
    for _ in range(6):
        room.check(evening())
    assert room.tv.names().count("light") == light.TRIES and sent(room) == []


def test_someone_who_takes_the_remote_in_between_is_left_alone():
    room = Room()
    room.tv.flip["light"] = TvState.TV
    room.check(evening())
    assert sent(room) == []


def test_a_picture_chosen_with_the_remote_keeps_its_light():
    room = Room()
    room.check(show("d1 17:00"))
    room.tv.shown = "SAM-2"
    assert room.check(evening())[0] == "chosen_by_hand" and sent(room) == []


def test_a_value_set_by_hand_stays_for_the_moment_and_is_the_one_to_go_back_to():
    room = Room()
    room.check(evening())
    room.tv.lit["brightness"] = 5
    room.check(evening({"brightness": 3, "tone": 3}))  # a sensor asks for another value in the same moment
    room.check(evening({"brightness": 4, "tone": 3}))
    assert room.tv.lit == {"brightness": 5, "tone": 3}
    room.check(evening({"brightness": 1}, "d1 20:00"))
    assert room.tv.lit == {"brightness": 1, "tone": 0}
    room.check(day())
    assert room.tv.lit == {"brightness": 5, "tone": 0}


def test_a_display_that_refuses_still_shows_the_picture_and_is_not_asked_forever():
    room = Room()
    room.tv.fail = {"set_light"}
    assert [room.check(evening())[0] for _ in range(6)] == ["showing"] * 6
    assert len(sent(room)) == light.TRIES
    room.tv.fail = set()
    room.check(evening(moment="d2 17:00"))
    assert room.tv.lit == DARK


def test_a_command_that_fails_halfway_does_not_lose_the_old_values():
    room = Room()
    real = room.tv._set_light

    def second_fails(key, value):
        if key == "tone":
            raise TvError("tone failed")
        real(key, value)
    room.tv._set_light = second_fails
    room.check(evening())
    assert room.tv.lit == {"brightness": 2, "tone": 0}
    del room.tv._set_light
    room.check(evening())
    room.check(day())
    assert room.tv.lit == {"brightness": 6, "tone": 0}


def test_a_display_without_tone_gets_only_its_brightness():
    room = Room()
    del room.tv.lit["tone"]
    room.check(evening())
    assert room.tv.lit == {"brightness": 2}


def test_a_sensor_follows_the_room_and_a_cloud_changes_nothing():
    sensor = {"card": 1, **light.SENSOR}
    values = [light.from_sensor(sensor, lux, None) for lux in (0, 5, 40, 300, 50_000)]
    assert values == sorted(values) and values[:2] == [1, 1] and values[-2:] == [8, 8] and 3 <= values[2] <= 6
    assert light.from_sensor(sensor, 44, values[2]) == light.from_sensor(sensor, 36, values[2]) == values[2]


def test_a_silent_sensor_keeps_the_last_brightness_and_before_that_the_moment_decides():
    sensor, moment = {"card": 1, **light.SENSOR}, {"light": {"brightness": 4, "tone": 1}}
    lux = {"facts": {"sensor.light": "300"}}
    assert light.wanted(moment, sensor, lux, {}) == {"brightness": 8, "tone": 1}
    assert light.wanted(moment, sensor, None, {"set": {"brightness": 7}}) == {"brightness": 7, "tone": 1}
    assert light.wanted(moment, sensor, {"facts": {"sensor.light": "on"}}, {}) == moment["light"]
    assert light.wanted({}, None, None, {}) == {}


def test_sane_rounds_fractional_readings_to_whole_numbers():
    got = light.sane({"brightness": 5.5})
    assert got == {"brightness": 6} and type(got["brightness"]) is int


@pytest.mark.parametrize("value", [{"brightness": 11}, {"brightness": -1}, {"tone": 6}, {"tone": "2"}, {"brightness": True}, {"glow": 1}, [], None])
def test_a_wrong_light_is_refused(home, value):
    with pytest.raises(plan.Wrong):
        plan.put_moment({"start": "09:00", "name": "Gallery", "light": value})


@pytest.mark.parametrize("value", [{}, {"card": "1"}, {"card": 1, "dark": 300, "bright": 5}, {"card": 1, "low": 11},
                                   {"card": 1, "dark": None}, {"card": 1, "bright": float("nan")}, {"card": 1, "bright": 10 ** 400}, {"card": 1, "lux": 3}])
def test_a_wrong_sensor_is_refused(home, value):
    with pytest.raises(walls.Wrong):
        walls.put({"kind": "samsung-frame", "name": "Hall", "settings": {"address": "192.0.2.10"}, "sensor": value})


def test_the_whole_way_from_the_plan_and_the_sensor_to_the_display(home, monkeypatch):
    from datetime import datetime

    from pictures import jpeg
    from wandbild import library, render
    fake = FakeTv()
    number = walls.put({"kind": "samsung-frame", "name": "Hall", "settings": {"address": "192.0.2.10"}})
    monkeypatch.setattr(walls, "adapter", lambda display: fake)

    def drawn(page):
        path = render.folder() / f"{page.id}.jpg"
        path.write_bytes(b"jpeg")
        return path
    monkeypatch.setattr(render, "jpeg", drawn)
    library.add(jpeg("red"), private=0)
    plan.put_moment({"start": "09:00", "name": "Day", "day": "weekday"})
    plan.put_moment({"start": "17:00", "name": "Evening", "day": "weekday", "light": DARK})
    noon, night = datetime(2026, 7, 15, 12), datetime(2026, 7, 15, 18)
    engine.check(number, lambda: noon)
    assert fake.lit == {"brightness": 6, "tone": 0}
    engine.check(number, lambda: night)
    assert fake.lit == DARK
    walls.hold(number, {"show": "art", "picture": library.find()[0]["id"]})  # chosen by hand: the evening stays dark
    engine.check(number, lambda: night)
    assert fake.lit == DARK
    with pytest.raises(walls.Wrong, match="Home Assistant card"):
        walls.put({"sensor": {"card": 7}}, number)
    card = cards.put({"plugin": "home_assistant", "name": "Lux", "settings": {
        "address": "http://192.0.2.11:8123", "token": "x", "entity": "sensor.light"}})
    monkeypatch.setattr(cards, "fresh", lambda: {card: {"facts": {"sensor.light": "900"}}})
    walls.put({"sensor": {"card": card}}, number)
    engine.check(number, lambda: night)
    assert fake.lit == {"brightness": 8, "tone": 3}
    walls.put({"name": "Hallway"}, number)
    assert walls.get(number)["sensor"] == {"card": card, **light.SENSOR}
    walls.put({"sensor": None}, number)
    assert walls.get(number)["sensor"] is None
    walls.put({"sensor": {"card": card}}, number)
    from wandbild import app
    app.remove_card(card + 1)
    assert walls.get(number)["sensor"]
    app.remove_card(card)
    assert walls.get(number)["sensor"] is None


def test_the_moments_and_displays_of_an_older_version_stay_as_they_are(home):
    (db.data_dir() / db.FILE).unlink()
    with db.connect() as c:
        c.executescript(";".join(db.STEPS[:4]) + ";PRAGMA user_version=4;"
                        "INSERT INTO moments (day,start,name,show) VALUES ('weekday','09:00','Old','art');"
                        "INSERT INTO displays (name,kind) VALUES ('Hall','samsung-frame')")
    db.migrate()
    assert plan.moments()[0]["light"] == {} and walls.every()[0]["sensor"] is None


class Art:
    """The part of the TV library that knows the light, with answers read from a 2022 model."""

    def __init__(self, items):
        self.items, self.sent = items, []

    async def get_artmode_settings(self):
        return self.items

    async def set_brightness(self, value):
        self.sent.append(("brightness", value))

    async def set_color_temperature(self, value):
        self.sent.append(("tone", value))

    async def close(self):
        pass


def frame(monkeypatch, items):
    tv, art = SamsungFrame({"address": "192.0.2.10"}, 1, Path("/nowhere")), Art(items)

    def opened():
        import asyncio
        tv._loop, tv._art, tv._ip = asyncio.new_event_loop(), art, object()
    monkeypatch.setattr(tv, "_open", opened)
    return tv, art


def test_a_frame_reads_and_sets_its_light_as_text(monkeypatch):
    tv, art = frame(monkeypatch, [{"item": "brightness", "value": "4", "min": "0", "max": "10"},
                                  {"item": "color_temperature", "value": "-1", "min": "-5", "max": "5"},
                                  {"item": "brightness_sensor_setting", "value": "on"}])
    with tv.session():
        assert tv.read_light() == {"brightness": 4, "tone": -1}
        tv.send_light("brightness", 2)
        tv.send_light("tone", 3)
    assert art.sent == [("brightness", "2"), ("tone", "3")]


@pytest.mark.parametrize("items", [None, [], {"brightness": 4}, [{"item": "brightness", "value": "auto"}, "x"]])
def test_a_frame_that_answers_something_else_has_no_light(monkeypatch, items):
    tv, _ = frame(monkeypatch, items)
    with tv.session():
        assert tv.read_light() == {}


def test_only_a_display_with_both_parts_can_be_dimmed():
    class Half(kit.Display):
        def light(self):
            return {}

    class Whole(Half):
        def set_light(self, key, value):
            self.got = key, value
    assert not implements(kit.Display, "light") and not implements(Half, "light") and implements(Whole, "light")
    assert implements(SamsungFrame, "light") and not implements(Tv, "light")
    lamp = Whole({}, 1, Path("/nowhere"))
    with lamp.session():
        lamp.send_light("tone", 2)
        assert lamp.read_light() == {} and lamp.got == ("tone", 2)
    kinds = {number: add_on.public()["dims"] for number, add_on in kit.add_ons("display").items()}
    assert kinds["samsung-frame"] and not kinds["web-screen"]


def test_the_memory_stays_the_same_after_json():
    room = Room()
    room.check(evening())
    assert type(room.memory).from_dict(json.loads(json.dumps(room.memory.as_dict()))) == room.memory


def test_an_error_of_the_frame_never_tells_a_token(tmp_path):
    (tmp_path / "tv-1.token").write_text("48151623")
    tv = SamsungFrame({"address": "192.0.2.10"}, 1, tmp_path)

    async def fails():
        raise OSError("wss://192.0.2.10:8002/api?name=V2FuZA==&token=48151623 gave {'token': 'fresh-42', 'event': 'x'} \"token\":\n        \"fresh-43\"")
    with tv.session():
        with pytest.raises(TvError) as caught:
            tv._run(fails(), 1)
    assert "48151623" not in str(caught.value) and "fresh-4" not in str(caught.value)
    assert "OSError" in str(caught.value) and "'event': 'x'" in str(caught.value)
    assert caught.value.__suppress_context__, "a logged traceback shows the first error too"
