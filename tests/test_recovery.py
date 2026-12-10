"""Recovery (wandbild-private#54): quick tries with a back-off after a failed or wrong check, one give-up row per failing run, never
for normal TV. The loop wakes for a quick try; nothing waits inside a pass."""
from datetime import timedelta

import pytest

from wandbild import engine, store
from wandbild.tv import TvError, TvState
from test_engine import DAY, EARLY, rows, tick, world  # noqa: F401 - the shared fixture


@pytest.fixture
def rec(world):  # noqa: F811
    machine = world["engine"]
    machine.retry_limit, machine.retry_delay, machine.give_up_after = 3, 10, 60
    return world


def results(action):
    return [row["result"] for row in rows(action)]


def follow(rec, start=EARLY, passes=10):
    """Run passes the way the loop does: each at the time next_wait names."""
    now = start
    tick(rec, now)
    for _ in range(passes - 1):
        now = now + timedelta(seconds=rec["engine"].next_wait(now))
        tick(rec, now)
    return now


def test_two_failures_then_success(rec):
    original, calls = rec["tv"]._read, {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] <= 2:
            raise TvError("timeout")
        return original()

    rec["tv"]._read = flaky
    tick(rec, EARLY)
    assert rec["engine"].next_wait(EARLY) == 10
    tick(rec, EARLY + timedelta(seconds=10))
    assert rec["engine"].next_wait(EARLY + timedelta(seconds=10)) == 20
    tick(rec, EARLY + timedelta(seconds=30))
    assert results("check") == ["failed", "failed", "ok"]
    assert [row["reason"] for row in rows("retry")] == ["try 1 of 3 planned in 10 s", "try 2 of 3 planned in 20 s"]
    assert rows("give-up") == [] and rec["engine"].next_wait(EARLY + timedelta(seconds=30)) == 60


def test_no_answer_until_give_up_one_row_for_the_run(rec):
    rec["tv"].fail.add("read")
    follow(rec, passes=6)  # 06:10:00, +10, +20, +30 (cut to the 60 s give-up), then the normal minute
    assert [row["reason"] for row in rows("retry")] == ["try 1 of 3 planned in 10 s", "try 2 of 3 planned in 20 s",
                                                        "try 3 of 3 planned in 30 s"]
    assert len(rows("give-up")) == 1
    assert rows("give-up")[0]["reason"] == "no right screen since 2026-12-09T06:10:00+01:00"
    assert rec["engine"].next_wait(EARLY + timedelta(minutes=5)) == 60  # no more quick tries


def test_a_wrong_screen_is_sent_again(rec):
    original, calls = rec["tv"]._select, {"n": 0}

    def lazy(content_id):
        calls["n"] += 1
        if calls["n"] > 1:
            original(content_id)

    rec["tv"]._select = lazy
    tick(rec, EARLY)
    tick(rec, EARLY + timedelta(seconds=10))
    assert results("check") == ["mismatch", "ok"]
    assert results("retry") == ["mismatch"]


def test_normal_tv_is_never_retried(rec):
    rec["tv"].state = TvState.TV
    tick(rec, EARLY)
    assert results("check") == ["skipped"] and rows("retry") == []
    assert rec["engine"].next_wait(EARLY) == 60


def test_the_tv_coming_back_ends_the_run(rec):
    rec["tv"].fail.add("read")
    follow(rec, passes=5)
    rec["tv"].fail.clear()
    tick(rec, EARLY + timedelta(minutes=5))
    assert results("check")[-1] == "ok" and rec["engine"]._failing == {} and rec["engine"]._gave_up == {}
    rec["tv"].fail.add("read")  # a new failure later in the slot is a new run with its own give-up
    follow(rec, EARLY + timedelta(minutes=6), passes=5)
    assert len(rows("give-up")) == 2


def test_a_new_slot_starts_its_own_run(rec):
    rec["tv"].fail.add("read")
    follow(rec, passes=5)
    follow(rec, DAY, passes=5)
    assert [row["slot"] for row in rows("give-up")] == ["Early", "Day"]


def test_a_restart_keeps_the_give_up_clock_and_the_row(rec):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    tick(rec, EARLY + timedelta(seconds=10))

    def restart():
        old = rec["engine"]
        fresh = engine.Engine(old.factory, old.render, clock=old.clock, lookup=old.lookup)
        fresh.retry_limit, fresh.retry_delay, fresh.give_up_after = 3, 10, 60
        rec["engine"] = fresh

    restart()  # 06:10:10: the run began at 06:10:00, read back from the log
    tick(rec, EARLY + timedelta(seconds=61))
    assert len(rows("give-up")) == 1
    assert rows("give-up")[0]["reason"] == "no right screen since 2026-12-09T06:10:00+01:00"
    restart()
    tick(rec, EARLY + timedelta(minutes=3))
    assert len(rows("give-up")) == 1  # no second row for the same run


def test_an_unknown_slot_gives_up_and_a_later_one_again(rec):
    def broken(now=None, weekdays=None):
        raise KeyError("no such screen")

    good = rec["engine"].lookup
    rec["engine"].lookup = broken
    follow(rec, passes=5)
    assert [row["slot"] for row in rows("give-up")] == ["unknown"]
    rec["engine"].lookup = good
    tick(rec, EARLY + timedelta(minutes=5))
    rec["engine"].lookup = broken
    follow(rec, EARLY + timedelta(minutes=6), passes=5)
    assert [row["slot"] for row in rows("give-up")] == ["unknown", "unknown"]


def test_a_failed_give_up_write_is_written_on_the_next_pass(rec, monkeypatch):
    rec["tv"].fail.add("read")
    follow(rec, passes=3)
    real = store.log

    def refuse(path=None, **row):
        if row.get("action") == "give-up":
            raise OSError("disk full")
        return real(path, **row)

    monkeypatch.setattr(store, "log", refuse)
    tick(rec, EARLY + timedelta(seconds=60))
    assert rows("give-up") == [] and rec["engine"]._gave_up.get(1) != rec["engine"]._failing[1]["start"]
    assert rec["engine"].next_wait(EARLY + timedelta(seconds=60)) == 60  # the next normal pass, no 1 s spin
    monkeypatch.setattr(store, "log", real)
    tick(rec, EARLY + timedelta(seconds=120))
    assert len(rows("give-up")) == 1


def test_an_empty_playlist_ends_the_run(rec):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    assert 1 in rec["engine"]._failing
    rec["engine"]._tick_tv({**store.tvs()[0], "playlist": None}, EARLY + timedelta(seconds=10))
    assert rec["engine"]._failing == {}


def test_a_restored_playlist_starts_a_new_run(rec):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    rec["engine"]._tick_tv({**store.tvs()[0], "playlist": None}, EARLY + timedelta(seconds=10))
    tick(rec, EARLY + timedelta(seconds=70))  # past APP_GIVE_UP_AFTER from the first failure, but nothing was checked
    assert rows("give-up") == [] and len(rows("retry")) == 2


def test_a_normal_pass_before_the_quick_try_counts_no_try(rec):
    rec["engine"].retry_delay = 25
    rec["engine"].give_up_after = 600
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    tick(rec, EARLY + timedelta(seconds=10))  # a normal pass (or another TV's try) before the planned one
    assert len(rows("retry")) == 1 and rec["engine"].next_wait(EARLY + timedelta(seconds=10)) == 15
    tick(rec, EARLY + timedelta(seconds=25))
    assert [row["reason"] for row in rows("retry")] == ["try 1 of 3 planned in 25 s", "try 2 of 3 planned in 50 s"]


def test_an_unknown_slot_keeps_its_clock_across_a_restart(rec):
    def broken(now=None, weekdays=None):
        raise KeyError("no such screen")

    rec["engine"].lookup = broken
    tick(rec, EARLY)
    tick(rec, EARLY + timedelta(seconds=10))
    old = rec["engine"]
    rec["engine"] = engine.Engine(old.factory, old.render, clock=old.clock, lookup=broken)
    rec["engine"].retry_limit, rec["engine"].retry_delay, rec["engine"].give_up_after = 3, 10, 60
    tick(rec, EARLY + timedelta(seconds=61))
    assert [row["reason"] for row in rows("give-up")] == ["no right screen since 2026-12-09T06:10:00+01:00"]


def test_an_unreadable_log_time_is_skipped(rec):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    tick(rec, EARLY + timedelta(seconds=10))
    with store.connect() as connection:
        connection.execute("UPDATE log SET at='not a time' WHERE id=(SELECT min(id) FROM log WHERE action='check')")
    old = rec["engine"]
    rec["engine"] = engine.Engine(old.factory, old.render, clock=old.clock, lookup=old.lookup)
    rec["engine"].retry_limit, rec["engine"].retry_delay, rec["engine"].give_up_after = 3, 10, 60
    tick(rec, EARLY + timedelta(seconds=71))  # the first readable failure, 06:10:10, is the run's start
    assert [row["reason"] for row in rows("give-up")] == ["no right screen since 2026-12-09T06:10:10+01:00"]


def test_a_limit_of_0_still_gives_up(rec):
    rec["engine"].retry_limit = 0
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    assert rec["engine"].next_wait(EARLY) == 60
    tick(rec, EARLY + timedelta(seconds=60))
    assert rows("retry") == [] and len(rows("give-up")) == 1


def test_a_second_tv_gets_the_time_now():
    seen = []

    class Clock:
        now = EARLY

    machine = engine.Engine(lambda tv: None, lambda slot, tv: None, clock=lambda: Clock.now)
    machine._tick_tv = lambda tv, now: (seen.append(now), setattr(Clock, "now", Clock.now + timedelta(seconds=30)))
    store.migrate()
    from wandbild import playlist
    store.seed({"playlists": {"p": playlist.load_sample()},
                "tvs": [{"name": n, "address": a, "model": "m", "adapter": "frame-2022", "resolution": "3840x2160",
                         "playlist": "p"} for n, a in (("a", "192.0.2.20"), ("b", "192.0.2.21"))]})
    machine.tick(EARLY)
    assert seen == [EARLY, EARLY + timedelta(seconds=30)]


@pytest.mark.parametrize("raw, expected", [("", 3), ("5", 5), ("x", 3), ("99", 3), ("-1", 3), ("0.9", 3), ("2.5", 3)])
def test_the_retry_limit_setting(monkeypatch, raw, expected):
    monkeypatch.setenv("APP_RETRY_LIMIT", raw)
    assert engine.Engine(lambda tv: None, lambda slot, tv: None).retry_limit == expected


def test_a_pass_that_raises_leaves_no_due_try(rec, monkeypatch):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    monkeypatch.setattr(rec["engine"], "_attempt", lambda tv, now: (_ for _ in ()).throw(OSError("database is locked")))
    tick(rec, EARLY + timedelta(seconds=10))  # the planned try raises
    assert rec["engine"].next_wait(EARLY + timedelta(seconds=10)) == 60  # the normal interval, no 1 s loop


def test_the_back_off_counts_from_the_end_of_a_slow_pass(rec):
    def slow():
        rec["clock"]["now"] = EARLY + timedelta(seconds=15)  # the TV call takes 15 s, then times out
        raise TvError("timeout")

    rec["tv"]._read = slow
    tick(rec, EARLY)
    assert rec["engine"]._failing[1]["next_at"] == EARLY + timedelta(seconds=25)


def test_a_tv_no_longer_stored_plans_no_try(rec):
    rec["tv"].fail.add("read")
    tick(rec, EARLY)
    rec["engine"]._failing[99] = {"start": "x", "first": EARLY, "tries": 1, "next_at": EARLY}
    tick(rec, EARLY + timedelta(seconds=10))
    assert 99 not in rec["engine"]._failing


def test_a_give_up_row_with_an_unreadable_slot_start_counts_as_none(rec):
    rec["tv"].fail.add("read")
    follow(rec, passes=6)
    assert len(rows("give-up")) == 1
    with store.connect() as connection:
        connection.execute("UPDATE log SET slot_start='not a time' WHERE action='give-up'")
    assert store.gave_up_slot(1) is None
