"""The web display (#52 slice 1): a pull display. The engine prepares the picture, no adapter command is sent, and the
screen's check-ins decide the state."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from wandbild import displays, engine, manifest, playlist, store, tv
from wandbild.displays import web
from wandbild.tv import Reading, Tv, TvState

TZ = playlist.TZ
EARLY = datetime(2026, 12, 9, 6, 10, tzinfo=TZ)    # screen: school-morning
EVENING = datetime(2026, 12, 9, 18, 0, tzinfo=TZ)  # screen: tomorrow
DAY = datetime(2026, 12, 9, 9, 0, tzinfo=TZ)       # art mode
NIGHT = datetime(2026, 12, 9, 23, 0, tzinfo=TZ)    # off


def no_calendar(now=None):
    return None


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def world(tmp_path, monkeypatch):
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()},
                "tvs": [{"name": "Flur", "address": "web:Flur", "model": "web", "adapter": "web",
                         "resolution": "1920x1080", "playlist": "main"},
                        {"name": "Kueche", "address": "web:Kueche", "model": "web", "adapter": "web",
                         "resolution": "1920x1080", "playlist": "main"}]})
    clock = Clock()
    monkeypatch.setattr(web, "clock", clock)
    web.forget()
    pictures = {}

    def render(slot, row):
        file = tmp_path / f"{slot['screen']}-{pictures.get(slot['screen'], 1)}.jpg"
        file.write_bytes(f"{slot['screen']}-{pictures.get(slot['screen'], 1)}".encode())
        return file

    when = {"now": EARLY}
    machine = engine.Engine(displays.factory, render, clock=lambda: when["now"], lookup=no_calendar)
    machine.retry_limit = 0
    yield {"engine": machine, "when": when, "clock": clock, "pictures": pictures,
           "tvs": {row["name"]: row for row in store.tvs()}}
    web.forget()


def rows(action=None, tv_id=None):
    with closing(store.connect()) as connection:
        connection.row_factory = sqlite3.Row
        found = [dict(row) for row in connection.execute("SELECT * FROM log ORDER BY id")]
    return [row for row in found if action in (None, row["action"]) and tv_id in (None, row["tv_id"])]


def run(world, now, name="Flur"):
    world["when"]["now"] = now
    world["engine"]._tick_tv(world["tvs"][name], now)


def picture_ids(name="Flur", live=True):
    with closing(store.connect()) as connection:
        sql = "SELECT content_id FROM pictures WHERE tv_id=?" + (" AND deleted_at IS NULL" if live else "") + " ORDER BY id"
        return [row[0] for row in connection.execute(sql, (world_id(name),))]


def world_id(name):
    return {row["name"]: row["id"] for row in store.tvs()}[name]


def test_capabilities_match_the_code():
    display = displays.load(displays.Path(displays.__file__).parent / "web")
    assert display.manifest.capabilities.delivery == "pull" and not display.manifest.capabilities.power
    assert tv.implements(web.Adapter, "read") and not tv.implements(web.Adapter, "power")
    assert not tv.implements(web.Adapter, "push")


def test_a_push_manifest_without_read_fails_to_load():
    with pytest.raises(Exception, match="needs read"):
        manifest.Capabilities(sizes=["800x480"], power=False, read=False, delivery="push")


def test_two_web_displays_hold_separate_locks(world):
    one, two = (displays.factory(world["tvs"][name]) for name in ("Flur", "Kueche"))
    assert one.address != two.address and tv.lock_for(one.address) is not tv.lock_for(two.address)


def test_the_first_pass_records_and_selects_a_picture_and_sends_nothing(world, monkeypatch):
    calls = []
    for name in ("_upload", "_select", "_delete", "_screen_on", "_screen_off"):
        monkeypatch.setattr(Tv, name, lambda self, *a, _n=name: calls.append(_n))
    run(world, EARLY)
    flur = world_id("Flur")
    assert calls == []
    assert len(picture_ids()) == 1 and rows("select", flur)[0]["result"] == "ok"
    assert store.selected(flur) == picture_ids()
    assert rows("check", flur)[-1]["result"] == "failed" and rows("check", flur)[-1]["tv_state"] == "unknown"
    assert rows("upload") == []


def test_a_check_in_makes_the_check_ok_and_61_seconds_without_one_makes_it_unknown(world):
    run(world, EARLY)
    flur = world_id("Flur")
    web.check_in(flur, store.selected(flur)[0])
    run(world, EARLY + timedelta(seconds=60))
    assert rows("check", flur)[-1]["result"] == "ok" and rows("check", flur)[-1]["tv_state"] == "art"
    world["clock"].now += 61
    run(world, EARLY + timedelta(seconds=120))
    last = rows("check", flur)[-1]
    assert last["result"] == "failed" and last["tv_state"] == "unknown"
    assert store.tv_status(flur, EARLY, 600)["shown"] == "unknown"


def test_a_screen_holding_an_unknown_id_is_unknown_and_art_before_stays_unset(world):
    run(world, EARLY)
    flur = world_id("Flur")
    web.check_in(flur, "web-nope")
    run(world, EARLY + timedelta(seconds=30))
    assert rows("check", flur)[-1]["tv_state"] == "unknown"
    assert world["tvs"]["Flur"]["art_before"] is None
    assert [row for row in store.tvs() if row["id"] == flur][0]["art_before"] is None


def test_an_off_slot_makes_the_black_picture_current_and_the_next_screen_slot_replaces_it(world):
    flur = world_id("Flur")
    run(world, NIGHT)
    assert store.selected(flur) == [tv.BLACK_ID]
    web.check_in(flur, tv.BLACK_ID)
    run(world, NIGHT + timedelta(seconds=30))
    last = rows("check", flur)[-1]
    assert last["result"] == "ok" and last["tv_state"] == "off" and last["tv_screen"] == "off"
    assert len(rows("select", flur)) == 1
    run(world, EVENING)
    assert store.selected(flur)[0] != tv.BLACK_ID and len(rows("select", flur)) == 2


def test_an_art_mode_slot_keeps_the_last_picture_and_the_check_is_skipped_without_a_retry(world):
    world["engine"].retry_limit = 3
    flur = world_id("Flur")
    run(world, EARLY)
    before = store.selected(flur)
    web.check_in(flur, before[0])
    run(world, EARLY + timedelta(seconds=30))
    tries = len(rows("retry", flur))
    run(world, DAY)
    last = rows("check", flur)[-1]
    assert last["result"] == "skipped" and "not supported" in last["reason"]
    assert store.selected(flur) == before and len(rows("retry", flur)) == tries and rows("give-up", flur) == []


def test_a_b_a_gives_three_select_rows_a_repeat_none_and_two_pictures_are_kept(world):
    flur = world_id("Flur")
    run(world, EARLY)
    first = store.selected(flur)[0]
    run(world, EARLY + timedelta(minutes=1))
    assert len(rows("select", flur)) == 1                      # a repeat of A
    run(world, EVENING)
    second = store.selected(flur)[0]
    assert second != first
    world["pictures"]["school-morning"] = 2                    # A changes its bytes: a new picture, "A2"
    run(world, EARLY + timedelta(days=0, minutes=2))
    third = store.selected(flur)[0]
    assert len(rows("select", flur)) == 3 and len({first, second, third}) == 3
    assert len(picture_ids()) == 2 and set(picture_ids()) == {second, third}


def test_a_web_display_in_a_pass_never_gets_an_adapter_command(world):
    for when in (EARLY, EVENING, DAY, NIGHT):
        run(world, when)
    assert rows("upload") == [] and rows("delete") == [] and rows("power") == []


class NoPower(Tv):
    """A push display that cannot switch its screen: an off slot or an OFF reading must not call power."""

    def __init__(self, state=TvState.ART):
        super().__init__("192.0.2.77")
        self.calls, self.state = [], state

    def _read(self):
        return Reading(self.state, "SAM-1" if self.state is TvState.ART else None)

    def _upload(self, data):
        self.calls.append("upload")
        return "MY_F1"

    def _select(self, content_id):
        self.calls.append("select")

    def _delete(self, content_id):
        self.calls.append("delete")


@pytest.mark.parametrize("state, when", [(TvState.ART, NIGHT), (TvState.OFF, EARLY)])
def test_a_display_without_power_is_never_switched_and_the_check_is_skipped(world, state, when):
    fake = NoPower(state)
    machine = engine.Engine(lambda row: fake, lambda slot, row: None, clock=lambda: when, lookup=no_calendar)
    machine.retry_limit = 0
    machine._tick_tv(world["tvs"]["Flur"], when)
    assert not any(call.startswith("screen") for call in fake.calls)
    last = rows("check", world_id("Flur"))[-1]
    assert last["result"] == "skipped" and "no power" in last["reason"]
    assert rows("power") == []


def test_a_pull_adapter_without_read_reports_unknown_and_still_gets_its_picture(world):
    class Bare(Tv):
        def __init__(self):
            super().__init__("web:bare")

    machine = engine.Engine(lambda row: Bare(), lambda slot, row: world["engine"].render(slot, row),
                            clock=lambda: EARLY, lookup=no_calendar)
    machine.retry_limit = 0
    machine.render = world["engine"].render
    machine._tick_tv(world["tvs"]["Flur"], EARLY)
    with Bare().session() as bare:
        assert bare.read().state is TvState.UNKNOWN
    assert len(rows("select", world_id("Flur"))) == 1


def test_quiet_hours_hold_a_pull_display_back_without_a_render_and_not_an_off_slot(world):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "06:00-07:00")
    run(world, EARLY)
    assert picture_ids() == [] and [r["result"] for r in rows("check")] == ["skipped"]
    assert rows("check")[-1]["reason"] == "quiet hours until 07:00"
    config_store.put_setting("APP_QUIET_HOURS", "22:00-06:00")
    run(world, datetime(2026, 12, 9, 23, 0, tzinfo=playlist.TZ))
    assert len(picture_ids()) == 1  # the off slot's black picture is still prepared
