import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta

import pytest

from wandbild import engine, playlist, store
from wandbild.tv import TvState
from fake_tv import FakeTv

TZ = playlist.TZ
EARLY = datetime(2026, 12, 9, 6, 10, tzinfo=TZ)       # Wednesday, school morning
DAY = datetime(2026, 12, 9, 9, 0, tzinfo=TZ)          # Art Mode
NIGHT = datetime(2026, 12, 9, 23, 0, tzinfo=TZ)       # TV off


def no_calendar(now=None):
    return None  # the rules alone


@pytest.fixture
def world(tmp_path):
    store.migrate()
    sample = playlist.load_sample()
    store.seed({"playlists": {"main": sample},
                "tvs": [{"name": "Wohnzimmer", "address": "192.0.2.10", "model": "QE55LS03B",
                         "adapter": "frame-2022", "resolution": "3840x2160", "playlist": "main"}]})
    tvs = {"192.0.2.10": FakeTv("192.0.2.10")}
    pictures = {"count": 0}

    def render(slot, tv):
        file = tmp_path / f"{slot['screen']}.jpg"
        file.write_bytes(f"{slot['screen']}-{pictures.get(slot['screen'], 1)}".encode())
        pictures["count"] += 1
        return file

    clock = {"now": EARLY}
    machine = engine.Engine(lambda row: tvs[row["address"]], render, clock=lambda: clock["now"],
                            lookup=no_calendar)
    machine.retry_limit = 0  # no quick tries here; tests/test_recovery.py tests them and the give-up row

    return {"engine": machine, "tvs": tvs, "tv": tvs["192.0.2.10"], "clock": clock, "pictures": pictures}


def rows(action=None):
    with closing(store.connect()) as connection:
        connection.row_factory = sqlite3.Row
        found = [dict(row) for row in connection.execute("SELECT * FROM log ORDER BY id")]
    return [row for row in found if action in (None, row["action"])]


def tick(world, at):
    world["clock"]["now"] = at
    world["engine"].tick(at)


def test_a_send_uploads_records_selects_deletes_our_older_and_checks(world):
    tv = world["tv"]
    store.record_picture(1, "MY_OLD", "school-morning", "Early", EARLY.isoformat(), "x" * 64, "old.jpg",
                         EARLY.isoformat())
    tv.items.add("MY_OLD")
    tick(world, EARLY)
    assert tv.names() == ["read", "read", "upload", "read", "select", "read", "delete", "read"]  # a read before each
    assert tv.calls[4] == ("select", "MY_F0001") and tv.calls[6] == ("delete", "MY_OLD")
    assert store.own_ids(1) == ["MY_F0001"]
    check = rows("check")[-1]
    assert (check["result"], check["tv_screen"], check["screen_expected"], check["day_type"]) == \
        ("ok", "school-morning", "school-morning", "School day")
    assert [row["action"] for row in rows()] == ["upload", "select", "delete", "check"]


def test_unchanged_bytes_select_only(world):
    tv = world["tv"]
    tick(world, EARLY)
    tv.shown = "SAM-2"  # someone chose other art in the app
    tv.calls.clear()
    tick(world, EARLY + timedelta(minutes=1))
    assert tv.names() == ["read", "read", "select", "read"]
    assert tv.calls[2] == ("select", "MY_F0001")


def test_nothing_to_do_is_still_a_logged_check(world):
    tick(world, EARLY)
    world["tv"].calls.clear()
    tick(world, EARLY + timedelta(minutes=1))
    assert world["tv"].names() == ["read", "read"]
    assert len(rows("check")) == 2


def test_a_foreign_picture_is_never_deleted(world):
    tv = world["tv"]
    tick(world, EARLY)
    assert {"SAM-1", "SAM-2"} <= tv.items
    assert all(call[1].startswith("MY_") for call in tv.calls if call[0] == "delete")


def test_the_art_before_our_picture_is_remembered(world):
    tick(world, EARLY)
    assert store.tvs()[0]["art_before"] == "SAM-1"


def test_unknown_changes_nothing_and_logs(world):
    tv = world["tv"]
    tv.state = TvState.UNKNOWN
    tick(world, EARLY)
    assert tv.names() == ["read", "read"]
    assert rows("check")[-1]["result"] == "failed" and rows("check")[-1]["reason"] == engine.STATE_UNKNOWN


def test_a_failed_call_is_logged_and_the_loop_goes_on(world):
    tv = world["tv"]
    tv.fail = {"upload"}
    tick(world, EARLY)
    assert rows("check")[-1]["result"] == "failed" and "upload failed" in rows("check")[-1]["reason"]
    tv.fail = set()
    tick(world, EARLY + timedelta(minutes=1))
    assert rows("check")[-1]["result"] == "ok"


def test_an_upload_without_an_id_is_failed_and_claims_nothing(world):
    tv = world["tv"]
    tv.no_id = True
    tick(world, EARLY)
    assert rows("upload")[-1]["result"] == "failed"
    assert store.own_ids(1) == [] and "select" not in tv.names()


def test_normal_tv_is_never_sent_to(world):
    tv = world["tv"]
    tv.state = TvState.TV
    tick(world, EARLY)
    assert tv.names() == ["read", "read"]
    skip = rows("skip")[-1]
    assert (skip["reason"], skip["result"]) == (store.NORMAL_TV, "skipped")
    assert rows("check")[-1]["tv_screen"] == "tv"


def test_an_art_mode_slot_selects_the_art_before(world):
    tv = world["tv"]
    tick(world, EARLY)
    tv.calls.clear()
    tick(world, DAY)
    assert tv.calls[2] == ("select", "SAM-1")
    assert rows("check")[-1]["tv_screen"] == "art" and rows("check")[-1]["result"] == "ok"


def test_an_art_mode_slot_without_art_before_keeps_the_picture(world):
    store.migrate()
    tv = world["tv"]
    tv.shown = None
    tick(world, DAY)
    assert "select" not in tv.names()
    assert rows("skip")[-1]["reason"] == engine.NO_ART_BEFORE


def test_an_off_slot_switches_the_screen_off(world):
    tv = world["tv"]
    tick(world, NIGHT)
    assert tv.names() == ["read", "read", "screen_off", "read"]
    assert rows("check")[-1]["tv_screen"] == "off" and rows("check")[-1]["result"] == "ok"


def test_an_off_slot_leaves_normal_tv_on(world):
    tv = world["tv"]
    tv.state = TvState.TV
    tick(world, NIGHT)
    assert "screen_off" not in tv.names()


def test_an_off_tv_is_switched_on_for_a_screen(world):
    tv = world["tv"]
    tv.state = TvState.OFF
    tick(world, EARLY)
    assert tv.names()[:4] == ["read", "read", "screen_on", "read"] and "upload" in tv.names()
    assert rows("check")[-1]["result"] == "ok"


def test_a_tv_that_wakes_into_normal_tv_is_not_tried_again_in_that_slot(world):
    tv = world["tv"]
    tv.state, tv.wake_into = TvState.OFF, TvState.TV
    tick(world, EARLY)
    assert rows("skip")[-1]["reason"] == engine.WOKE_INTO_TV
    tv.state = TvState.OFF
    tv.calls.clear()
    tick(world, EARLY + timedelta(minutes=1))
    assert "screen_on" not in tv.names()


def test_two_tvs_each_get_their_screen(world):
    store.seed({"tvs": [{"name": "Kinderzimmer", "address": "192.0.2.11", "model": "QE43LS03B",
                         "adapter": "frame-2022", "resolution": "3840x2160", "playlist": "main"}]})
    world["tvs"]["192.0.2.11"] = FakeTv("192.0.2.11")
    tick(world, EARLY)
    assert [check["tv_id"] for check in rows("check")] == [1, 2]
    assert store.own_ids(1) and store.own_ids(2)


def test_stop_during_an_upload_records_it_and_selects_nothing(world):
    tv = world["tv"]
    tv.upload_gate = threading.Event()
    machine = world["engine"]
    machine.start()
    assert tv.upload_started.wait(5)
    stopper = threading.Thread(target=machine.stop)
    stopper.start()
    stopper.join(0.2)
    assert stopper.is_alive()  # stop() waits for the upload
    tv.upload_gate.set()
    stopper.join(5)
    assert not stopper.is_alive()
    assert store.own_ids(1) == ["MY_F0001"]
    assert "select" not in tv.names()


def test_a_tv_without_a_playlist_is_left_alone(world):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET playlist_id=NULL")
    tick(world, EARLY)
    assert world["tv"].calls == []


def test_the_app_starts_no_engine_without_app_engine(monkeypatch):
    from fastapi.testclient import TestClient
    from wandbild import app as app_module
    started = []
    monkeypatch.setattr(engine.Engine, "start", lambda self: started.append(self))
    monkeypatch.delenv("APP_ENGINE", raising=False)
    app_module.app.state.tv_factory, app_module.app.state.render = (lambda row: FakeTv()), (lambda slot, tv: None)
    try:
        with TestClient(app_module.app):
            pass
        assert started == []
        monkeypatch.setenv("APP_ENGINE", "1")
        monkeypatch.setattr(engine.Engine, "stop", lambda self: started.append("stopped"))
        with TestClient(app_module.app):
            assert len(started) == 1
        assert started[-1] == "stopped"
    finally:
        del app_module.app.state.tv_factory, app_module.app.state.render


def test_app_engine_uses_the_frame_adapters_and_the_renderer(monkeypatch):
    from fastapi.testclient import TestClient
    from wandbild import app as app_module, displays, render
    started = []
    monkeypatch.setattr(engine.Engine, "start", lambda self: started.append(self))
    monkeypatch.setattr(engine.Engine, "stop", lambda self: None)
    monkeypatch.setenv("APP_ENGINE", "1")
    with TestClient(app_module.app):
        pass
    assert started[0].factory is displays.factory and isinstance(started[0].render, render.Renderer)


def test_a_failed_pass_does_not_end_the_loop(world, monkeypatch):
    machine, calls = world["engine"], []

    def broken(now):
        calls.append(now)
        if len(calls) == 2:
            machine._stopping.set()
        raise OSError("database is locked")
    monkeypatch.setattr(machine, "tick", broken)
    machine.interval = 0.01
    machine._run()
    assert len(calls) == 2


def test_a_connection_failure_is_a_logged_check(world, monkeypatch):
    from wandbild.tv import TvError
    tv = world["tv"]
    monkeypatch.setattr(tv, "_open", lambda: (_ for _ in ()).throw(TvError("connection refused")))
    tick(world, EARLY)
    assert rows("check")[-1]["result"] == "failed" and "connection refused" in rows("check")[-1]["reason"]


def test_a_render_failure_is_a_logged_check(world):
    def broken(slot, tv):
        raise FileNotFoundError("no html")
    world["engine"].render = broken
    tick(world, EARLY)
    assert rows("check")[-1]["result"] == "failed" and "FileNotFoundError" in rows("check")[-1]["reason"]


@pytest.mark.parametrize("raw", ["60s", "0", "-5", "nan", "inf", "1e10", "86401"])
def test_a_bad_check_interval_falls_back_to_60(monkeypatch, raw):
    monkeypatch.setenv("APP_CHECK_INTERVAL", raw)
    assert engine.interval() == 60


def test_our_upload_without_its_row_is_never_taken_for_art(world, monkeypatch):
    tv = world["tv"]

    real = store.record_picture
    disk = {"full": True}

    def full_disk(*args, **kwargs):
        if disk["full"]:
            raise OSError("disk full")
        return real(*args, **kwargs)
    monkeypatch.setattr(store, "record_picture", full_disk)
    tick(world, EARLY)
    assert rows("check")[-1]["result"] == "failed"
    disk["full"] = False
    tv.shown = "MY_F0001"  # the TV shows the upload whose row is missing
    tick(world, EARLY + timedelta(minutes=1))
    assert store.tvs()[0]["art_before"] == "SAM-1"


def test_no_tv_call_starts_after_stop(world):
    tv = world["tv"]
    tick(world, EARLY)
    tv.shown = "SAM-2"
    tv.calls.clear()
    world["engine"]._stopping.set()
    world["engine"]._tick_tv(store.tvs()[0], EARLY + timedelta(minutes=1))
    assert "select" not in tv.names() and "delete" not in tv.names()


def test_the_no_retry_memory_keeps_one_slot_per_tv(world):
    tv = world["tv"]
    tv.state, tv.wake_into = TvState.OFF, TvState.TV
    tick(world, EARLY)
    tv.state = TvState.OFF
    tick(world, DAY)
    assert world["engine"]._no_retry == {1: DAY.replace(hour=8, minute=0).isoformat()}


def test_a_playlist_that_does_not_resolve_is_a_logged_check(world):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body=json_remove(body, '$.screens.\"school-morning\"')")
    tick(world, EARLY)
    check = rows("check")[-1]
    assert check["result"] == "failed" and "KeyError" in check["reason"] and check["slot"] == "unknown"


def test_a_close_failure_after_the_check_logs_no_second_row(world, monkeypatch):
    from wandbild.tv import TvError
    monkeypatch.setattr(world["tv"], "_close", lambda: (_ for _ in ()).throw(TvError("socket closed")))
    tick(world, EARLY)
    assert [row["result"] for row in rows("check")] == ["ok"]


def test_a_close_failure_keeps_the_first_error(world, monkeypatch):
    from wandbild.tv import TvError
    tv = world["tv"]
    tv.fail = {"upload"}
    monkeypatch.setattr(tv, "_close", lambda: (_ for _ in ()).throw(TvError("socket closed")))
    tick(world, EARLY)
    assert "upload failed" in rows("check")[-1]["reason"]


def test_an_upload_without_its_row_is_not_uploaded_again(world, monkeypatch):
    real = store.record_picture
    disk = {"full": True}

    def full_disk(*args, **kwargs):
        if disk["full"]:
            raise OSError("disk full")
        return real(*args, **kwargs)
    monkeypatch.setattr(store, "record_picture", full_disk)
    tick(world, EARLY)
    tick(world, EARLY + timedelta(minutes=1))
    assert world["tv"].names().count("upload") == 1
    disk["full"] = False
    tick(world, EARLY + timedelta(minutes=2))
    assert world["tv"].names().count("upload") == 1 and store.own_ids(1) == ["MY_F0001"]


def test_a_deleted_picture_is_never_brought_back(world):
    tv = world["tv"]
    tick(world, EARLY)                                   # school-morning uploaded as MY_F0001
    tick(world, datetime(2026, 12, 9, 18, 30, tzinfo=TZ))  # tomorrow uploaded, MY_F0001 deleted
    assert "MY_F0001" not in tv.items
    tick(world, datetime(2026, 12, 10, 6, 10, tzinfo=TZ))
    assert tv.names().count("upload") == 3 and tv.shown == "MY_F0003"
    assert "MY_F0001" not in store.own_ids(1)


def test_the_art_a_tv_wakes_into_is_remembered(world):
    tv = world["tv"]
    tv.state, tv.shown = TvState.OFF, "SAM-2"
    tick(world, EARLY)
    assert store.tvs()[0]["art_before"] == "SAM-2"


def test_a_failed_delete_still_ends_in_a_check(world):
    from wandbild.tv import TvError
    tv = world["tv"]
    store.record_picture(1, "MY_GONE", "school-morning", "Early", EARLY.isoformat(), "y" * 64, "old.jpg",
                         EARLY.isoformat())
    tv.fail = {"delete"}
    tick(world, EARLY)
    assert rows("delete")[-1]["result"] == "failed"
    assert rows("check")[-1]["result"] == "ok"


def test_the_engine_passes_its_own_time_to_the_calendars(world):
    seen = []
    world["engine"].lookup = lambda now=None: seen.append(now)
    tick(world, EARLY)
    assert seen == [EARLY]


# --- never send while normal TV runs -------------------------------------------------------------------

def test_normal_tv_after_the_upload_gets_no_select_and_one_skip(world):
    tv = world["tv"]
    store.record_picture(1, "MY_OLD", "school-morning", "Early", EARLY.isoformat(), "x" * 64, "old.jpg",
                         EARLY.isoformat())
    tv.flip = {"upload": TvState.TV}
    tick(world, EARLY)
    assert "select" not in tv.names() and "delete" not in tv.names()
    skips = [row for row in rows() if row["action"] == "skip"]
    assert len(skips) == 1 and skips[0]["reason"] == store.NORMAL_TV
    check = rows("check")[-1]
    assert (check["result"], check["tv_screen"], check["reason"]) == ("skipped", "tv", store.NORMAL_TV)


def test_when_normal_tv_ends_the_next_check_sends(world):
    tv = world["tv"]
    tv.flip = {"upload": TvState.TV}
    tick(world, EARLY)
    tv.state = TvState.ART
    tv.calls.clear()
    tick(world, EARLY + timedelta(minutes=1))
    assert ("select", "MY_F0001") in tv.calls and "upload" not in tv.names()
    assert rows("check")[-1]["result"] == "ok"


@pytest.mark.parametrize("at, step", [(EARLY, "upload"), (DAY, "select"), (NIGHT, "screen_off")])
def test_each_command_reads_first_and_stops_on_normal_tv(world, at, step):
    tv = world["tv"]
    if step == "select":
        tick(world, EARLY)
        tv.calls.clear()
    tv.flip = {"read": TvState.TV}  # the first read sees art, the read before the command sees normal TV
    tick(world, at)
    assert step not in tv.names()
    assert [row["reason"] for row in rows() if row["action"] == "skip"][-1] == store.NORMAL_TV


def test_normal_tv_is_never_a_mismatch(world):
    tv = world["tv"]
    tv.state = TvState.TV
    for minute in range(3):
        tick(world, EARLY + timedelta(minutes=minute))
    assert {row["result"] for row in rows("check")} == {"skipped"}
    assert [name for name in tv.names() if name != "read"] == []


def test_a_stop_during_the_guard_read_starts_no_command(world, monkeypatch):
    tv, machine = world["tv"], world["engine"]
    real = tv._read
    reads = []

    def read_then_stop():
        reads.append(1)
        if len(reads) == 2:  # the read before the upload
            machine._stopping.set()
        return real()
    monkeypatch.setattr(tv, "_read", read_then_stop)
    tick(world, EARLY)
    assert "upload" not in tv.names() and len(reads) == 2  # stopped at the guard read, no check read after it


def test_a_failed_guard_read_is_not_a_failed_delete(world, monkeypatch):
    from wandbild.tv import TvError
    tv = world["tv"]
    tick(world, EARLY)
    store.record_picture(1, "MY_OLD", "school-morning", "Early", EARLY.isoformat(), "x" * 64, "old.jpg",
                         EARLY.isoformat())
    tv.shown = "SAM-2"
    real, reads = tv._read, []

    def read():
        reads.append(1)
        if len(reads) == 3:  # the read before the delete
            raise TvError("socket closed")
        return real()
    monkeypatch.setattr(tv, "_read", read)
    tick(world, EARLY + timedelta(minutes=1))
    assert not [row for row in rows("delete")]
    assert "read before" in rows("check")[-1]["reason"]


def test_normal_tv_seen_only_at_the_check_is_a_skip_row(world):
    tv = world["tv"]
    tick(world, EARLY)
    tv.calls.clear()
    tv.flip = {"read": TvState.TV}  # on right after the first read; nothing is sent this pass
    tv.shown = "MY_F0001"
    tick(world, EARLY + timedelta(minutes=1))
    assert [row["reason"] for row in rows("skip")] == [store.NORMAL_TV]


def test_a_template_screen_is_expected_by_its_own_id():
    assert engine.expected({"kind": "screen", "screen": "tomorrow-cell", "template": "art-2-3-left"}) == "tomorrow-cell"
    assert engine.expected({"kind": "art-mode", "screen": "art-mode"}) == "art"


# --- quiet hours (#83 slice 1) -----------------------------------------------------------------------------------

def test_a_gated_pass_sends_nothing_and_writes_one_skipped_check_and_no_retry(world, monkeypatch):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "06:00-07:00")
    world["engine"].retry_limit = 3
    tick(world, EARLY)
    assert world["tv"].names() == ["read"]  # no upload, no select
    checks = rows("check")
    assert [(r["result"], r["reason"]) for r in checks] == [("skipped", "quiet hours until 07:00")]
    assert [r["action"] for r in rows()] == ["check"]  # no retry row, no give-up
    tick(world, EARLY + timedelta(minutes=1))
    assert "upload" not in world["tv"].names()
    tick(world, EARLY.replace(hour=7, minute=0))  # the window has ended
    assert "upload" in world["tv"].names()


def test_a_displays_own_window_replaces_the_house_window(world, monkeypatch):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "06:00-07:00")
    machine = world["engine"]
    assert machine._quiet_windows({"quiet_hours": "20:00-21:00"}) == ["20:00-21:00"]
    assert machine._quiet_windows({}) == ["06:00-07:00"]
    config_store.delete_setting("APP_QUIET_HOURS")
    monkeypatch.setenv("APP_QUIET_HOURS", "bad")  # only the environment can still hold a bad value
    assert machine._quiet_windows({}) == []  # a setting that is no window never stops a TV


def test_an_off_slot_still_switches_the_screen_off_inside_the_window(world):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "22:00-06:00")
    tick(world, NIGHT)
    assert "screen_off" in world["tv"].names()
    assert rows("check")[-1]["result"] == "ok"


def test_try_now_is_never_held_back(world):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "06:00-07:00")
    world["clock"]["now"] = EARLY
    world["engine"].tick(EARLY, only={1})
    assert "upload" in world["tv"].names()
    assert rows("check")[-1]["result"] == "ok"


# --- the hold (#84 slice 1) --------------------------------------------------------------------------------------

def hold(screen="tomorrow", until=None):
    store.set_hold(1, {"screen": screen}, until or EARLY + timedelta(minutes=30))


def test_a_held_screen_is_sent_while_the_hold_lasts_and_the_plans_after_it(world):
    hold()
    tick(world, EARLY)
    assert [(r["screen_expected"], r["result"]) for r in rows("check")] == [("tomorrow", "ok")]
    assert rows("upload") and store.own_ids(1) == ["MY_F0001"]
    assert store.tvs()[0]["hold"] is not None
    tick(world, EARLY + timedelta(minutes=31))  # the hold has ended: the plan's screen, the hold is gone
    assert rows("check")[-1]["screen_expected"] == "school-morning" and rows("check")[-1]["result"] == "ok"
    assert store.tvs()[0]["hold"] is None and store.tvs()[0]["hold_until"] is None


def test_an_off_slot_switches_off_and_ends_the_hold(world):
    hold(until=NIGHT + timedelta(hours=3))
    tick(world, NIGHT)
    assert "screen_off" in world["tv"].names()
    assert rows("check")[-1]["screen_expected"] == "off"
    assert store.tvs()[0]["hold"] is None


def test_try_now_during_a_hold_sends_the_held_screen_again_and_keeps_the_hold(world):
    hold()
    tick(world, EARLY)
    world["tv"].shown = "SAM-2"  # someone chose other art
    world["engine"].tick(EARLY + timedelta(minutes=5), only={1})
    assert rows("check")[-1]["screen_expected"] == "tomorrow" and rows("check")[-1]["result"] == "ok"
    assert world["tv"].shown == "MY_F0001" and store.tvs()[0]["hold"] is not None


def test_a_hold_that_ends_inside_quiet_hours_leaves_the_picture_as_it_is(world):
    from wandbild import config_store
    config_store.put_setting("APP_QUIET_HOURS", "06:00-07:00")
    hold(until=EARLY + timedelta(minutes=10))
    world["engine"].tick(EARLY, only={1})  # Show now is a manual pass: sent inside the window
    shown = world["tv"].shown
    calls = len(world["tv"].calls)
    tick(world, EARLY + timedelta(minutes=11))  # ended, the window goes on: nothing is sent
    assert store.tvs()[0]["hold"] is None
    assert world["tv"].shown == shown and [c[0] for c in world["tv"].calls[calls:]] == ["read"]
    assert rows("check")[-1]["result"] == "skipped"


@pytest.mark.parametrize("held, until", [
    ("{not json", "2026-12-09T07:00:00+01:00"), ('{"screen": "nope"}', "2026-12-09T07:00:00+01:00"),
    ('{"screen": "art-mode"}', "2026-12-09T07:00:00+01:00"), ('{"screen": "tomorrow"}', "2026-12-09T07:00:00"),
    ('{"screen": "tomorrow"}', "garbage"), ('["tomorrow"]', "2026-12-09T07:00:00+01:00"),
])
def test_a_hold_that_cannot_be_read_is_dropped_and_the_plan_shows(world, held, until):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET hold=?, hold_until=? WHERE id=1", (held, until))
    tick(world, EARLY)
    assert rows("check")[-1]["screen_expected"] == "school-morning" and store.tvs()[0]["hold"] is None


def test_an_inline_hold_and_an_upload_hold_name_their_screen():
    slot = {"slot": "Early", "start": "x", "kind": "screen", "screen": "school-morning"}
    tv = {"hold": '{"inline": {"template": "art", "word": "sea"}}', "hold_until": "2026-12-09T07:00:00+01:00"}
    shown, clear = playlist.effective(slot, tv, EARLY, {"screens": {}})
    assert (shown["screen"], shown["template"], shown["word"], shown["slot"], clear) == ("hold", "art", "sea", "Early", False)
    tv["hold"] = '{"upload": "' + "ab" * 32 + '"}'
    shown, clear = playlist.effective(slot, tv, EARLY, {"screens": {}})
    assert shown["screen"] == "upload-" + "ab" * 8 and shown["upload"] == "ab" * 32 and not clear
    assert playlist.effective(slot, {"hold": None}, EARLY) == (slot, False)


def test_a_clear_never_removes_a_newer_hold():
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()},
                "tvs": [{"name": "W", "address": "192.0.2.10", "model": "m", "adapter": "frame-2022",
                         "resolution": "3840x2160", "playlist": "main"}]})
    store.set_hold(1, {"screen": "tomorrow"}, EARLY + timedelta(minutes=5))
    old = store.tvs()[0]
    store.set_hold(1, {"screen": "school-morning"}, EARLY + timedelta(hours=1))  # Show now, after the engine's read
    assert store.clear_hold(1, None, old["hold"], old["hold_until"]) is False
    assert store.tvs()[0]["hold"] is not None
    assert store.clear_hold(1) is True and store.tvs()[0]["hold"] is None


def test_a_hold_that_cannot_be_drawn_is_dropped_so_the_plan_returns(world):
    store.set_hold(1, {"inline": {"template": "my-99", "word": "sea"}}, EARLY + timedelta(hours=1))
    from wandbild.render import RenderError
    drawn = world["engine"].render

    def render(slot, tv):
        if slot["screen"] == "hold":
            raise RenderError("template my-99 is gone")
        return drawn(slot, tv)

    world["engine"].render = render
    tick(world, EARLY)
    assert rows("check")[-1]["result"] == "failed" and store.tvs()[0]["hold"] is None
    tick(world, EARLY + timedelta(minutes=1))
    assert rows("check")[-1]["screen_expected"] == "school-morning" and rows("check")[-1]["result"] == "ok"


def test_a_hold_on_a_display_without_a_plan_is_dropped_and_so_is_a_time_without_a_hold(world):
    hold(until=EARLY + timedelta(hours=3))
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET playlist_id=NULL WHERE id=1")
    tick(world, EARLY)
    assert store.tvs()[0]["hold"] is None and store.tvs()[0]["hold_until"] is None
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET hold_until=? WHERE id=1", ("2026-12-09T07:00:00+01:00",))
    tv = store.tvs()[0]
    assert playlist.effective({"kind": "screen"}, tv, EARLY) == ({"kind": "screen"}, True)


def test_an_upload_hold_needs_a_real_sha256():
    slot = {"slot": "Early", "start": "x", "kind": "screen", "screen": "school-morning"}
    tv = {"hold": '{"upload": "' + "../" * 21 + 'x"}', "hold_until": "2026-12-09T07:00:00+01:00"}
    assert playlist.effective(slot, tv, EARLY) == (slot, True)
