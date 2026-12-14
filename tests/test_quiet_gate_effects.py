"""A slot held back by the quiet hours is a plain quiet skip (#265): no "fixed" notice, the screen the display showed
before, and no mark in the measure."""
from datetime import date, timedelta

from test_engine import EARLY, rows, tick, world  # noqa: F401 - world is a fixture
from wandbild import config_store, notice, store

DAY = date(2026, 12, 9)


def tv_id():
    return store.tvs()[0]["id"]


def quiet(window="06:00-07:00"):
    config_store.put_setting("APP_QUIET_HOURS", window)


def test_a_quiet_skip_is_no_proof_that_a_problem_is_fixed(world):
    tick(world, EARLY)  # a pass outside the window: ok
    quiet()
    tick(world, EARLY + timedelta(minutes=1))
    newest = rows("check")[-1]
    assert (newest["result"], newest["reason"]) == ("skipped", "quiet hours until 07:00")
    now = EARLY + timedelta(minutes=2)
    assert notice.fixed(f"tv:{tv_id()}", now, started=EARLY - timedelta(hours=1)) is False
    # the control: a normal-TV skip is a reading, and it still counts
    store.log(at=(now + timedelta(minutes=1)).isoformat(), tv_id=tv_id(), slot="Early", slot_start=EARLY.isoformat(),
              day_type="School day", action="check", tv_state="tv", tv_screen="tv", result="skipped", reason=store.NORMAL_TV)
    assert notice.fixed(f"tv:{tv_id()}", now + timedelta(minutes=2), started=EARLY - timedelta(hours=1)) is True


def test_a_quiet_skip_keeps_the_last_known_screen(world):
    tick(world, EARLY)
    before = rows("check")[-1]["tv_screen"]
    assert before not in (None, "unknown")
    quiet()
    tick(world, EARLY + timedelta(minutes=1))
    tick(world, EARLY + timedelta(minutes=2))
    checks = rows("check")
    assert [c["tv_screen"] for c in checks[-2:]] == [before, before]
    status = store.tv_status(tv_id(), EARLY + timedelta(minutes=3), 3600)
    assert status["shown"] == before and status["result"] == "skipped"
    assert store.last_screen(tv_id()) == before


def test_a_quiet_skip_with_nothing_known_says_unknown(world):
    quiet()
    tick(world, EARLY)
    assert rows("check")[-1]["tv_screen"] == "unknown"


def test_the_measure_leaves_a_gated_early_slot_out(world):
    quiet()
    tick(world, EARLY.replace(minute=1))
    tick(world, EARLY.replace(hour=7, minute=1))  # the window is over: the screen is shown, but late
    assert store.measure(DAY, tv_id()) is None  # neither shown nor missed


def test_the_measure_still_counts_a_slot_that_was_on_time(world):
    tick(world, EARLY.replace(minute=1))
    quiet("06:20-07:00")
    tick(world, EARLY + timedelta(minutes=15))
    assert store.measure(DAY, tv_id()) == {"result": "on_time", "help": False}


def test_a_window_late_in_the_slot_hides_no_real_miss(world):
    tick(world, EARLY.replace(minute=1))
    world["tv"].state = None  # nothing the TV shows matches: a later pass is a mismatch
    quiet("07:30-08:00")
    tick(world, EARLY.replace(hour=7, minute=31))
    assert any(store.is_quiet(r["reason"]) for r in rows("check"))
    assert store.measure(DAY, tv_id())["result"] in ("on_time", "late", "missed")  # counted, not left out


def test_a_carried_over_screen_is_not_shown_on_time(world):
    tick(world, EARLY.replace(hour=5, minute=0))  # outside the slot: whatever is shown stays
    quiet("06:00-07:00")
    tick(world, EARLY.replace(minute=2))
    assert store.measure(DAY, tv_id()) is None
