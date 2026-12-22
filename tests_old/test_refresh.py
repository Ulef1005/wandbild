"""The refresh rate (#293, #60 slice 2): the period key, one card per period in the vault, and the engine's new upload."""
import json
import tempfile
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_engine import EARLY, tick, world  # noqa: F401 - world is a fixture
from wandbild import config_store, playlist, refresh, store, vault

TZ = playlist.TZ
D1 = date(2026, 12, 14)


@pytest.mark.parametrize("hours, at, key", [
    (24, datetime(2026, 12, 14, 11, 0, tzinfo=TZ), None),
    (1, datetime(2026, 12, 14, 10, 59, tzinfo=TZ), "2026-12-14T10"),
    (1, datetime(2026, 12, 14, 11, 0, tzinfo=TZ), "2026-12-14T11"),
    (3, datetime(2026, 12, 14, 11, 59, tzinfo=TZ), "2026-12-14T09"),
    (3, datetime(2026, 12, 14, 12, 0, tzinfo=TZ), "2026-12-14T12"),
    (6, datetime(2026, 12, 14, 0, 0, tzinfo=TZ), "2026-12-14T00"),
    (6, datetime(2026, 12, 14, 23, 59, tzinfo=TZ), "2026-12-14T18"),
])
def test_the_period_counts_hours_from_local_midnight_and_a_day_has_none(hours, at, key):
    assert refresh.period(at, hours) == key


def test_the_period_is_local_time_whatever_zone_the_clock_has():
    assert refresh.period(datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc), 1) == "2026-12-14T23"  # 23:30 in Vienna


def test_a_display_rate_beats_the_house_rate_and_the_default_is_daily():
    assert refresh.effective("3", "6") == 3 and refresh.effective(None, "6") == 6 and refresh.effective(None, None) == 24
    assert refresh.effective("5", "junk") == 24  # a stored value that is no rate is the default, never a crash


@pytest.mark.parametrize("value", [0, 2, 5, 12, 25, True, "3", 1.5])
def test_only_1_3_6_and_24_are_rates(value):
    with pytest.raises(ValueError):
        refresh.check(value)


@pytest.fixture
def vault_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    (tmp_path / "pictures").mkdir()
    store.migrate()
    rows_ = []
    for name in ("a", "b", "c"):
        (tmp_path / "pictures" / f"{name}.jpg").write_bytes(name.encode())
        rows_.append((name, {"id": name, "title": name, "words": ["rain"], "also": [], "family": "ok", "places": "wf",
                             "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": f"{name}.jpg", "private": False, "w": 8, "h": 6},
                      vault._sha256(tmp_path / "pictures" / f"{name}.jpg"), "2026-12-14T00:00:00+01:00", None))
    store.save_vault_cards(rows_)
    return tmp_path


def pick(period=None, owner=None, block="s/1", day=D1):
    return vault.pick("rain", "w", block, day, period=period, owner=owner)["card_id"]


def test_a_block_keeps_its_card_within_a_period_and_gets_another_in_the_next(vault_folder):
    first = pick("2026-12-14T10", 1)
    assert pick("2026-12-14T10", 1) == first
    second = pick("2026-12-14T11", 1)
    assert second != first
    assert json.loads(vault.shown_file().read_text())["blocks"]["s/1@1"] == {"day": "2026-12-14T11", "word": "rain", "card_id": second}


def test_displays_that_share_a_screen_keep_their_own_card(vault_folder):
    one, two = pick("2026-12-14T10", 1), pick("2026-12-14T10", 2)
    assert pick("2026-12-14T10", 1) == one and pick("2026-12-14T10", 2) == two  # each keeps its own


def test_a_daily_pick_is_as_before_the_old_file_stays_valid_and_the_day_is_counted_once(vault_folder):
    first = pick()
    assert pick() == first
    blocks = json.loads(vault.shown_file().read_text())["blocks"]
    assert blocks == {"s/1": {"day": "2026-12-14", "word": "rain", "card_id": first}}  # no owner suffix, the day as key
    pick("2026-12-14T10", 1), pick("2026-12-14T11", 1)
    assert all(row["last"] == "2026-12-14" for row in vault.shown_counts().values())


def test_a_card_is_counted_once_a_day_even_when_it_returns_in_a_later_period(vault_folder):
    seen = [pick(f"2026-12-14T{hour:02d}", 1) for hour in range(8, 14)]
    counts = vault.shown_counts()
    assert set(seen) <= set(counts) and all(row["count"] == 1 for row in counts.values())  # three cards, one day each


@pytest.fixture
def periods(world):
    """The engine's render records the period it was given and makes bytes of it, so a new period is a new picture."""
    seen = []

    def render(slot, tv):
        seen.append(slot.get("period"))
        file = world["engine"]._tmp / "pic.jpg"
        file.write_bytes(f"{slot['screen']}-{slot.get('period')}".encode())
        return file

    world["engine"]._tmp = Path(tempfile.mkdtemp())
    world["engine"].render = render
    return seen


def uploads(world):
    return world["tv"].names().count("upload")


def test_an_hourly_display_gets_a_new_upload_at_the_hour_and_none_a_minute_before(world, periods):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET refresh = '1'")
    base = datetime(2026, 12, 9, 6, 20, tzinfo=TZ)  # the Early slot runs until 08:00
    tick(world, base)
    assert uploads(world) == 1 and periods[-1] == "2026-12-09T06"
    tick(world, datetime(2026, 12, 9, 6, 59, tzinfo=TZ))
    assert uploads(world) == 1
    tick(world, datetime(2026, 12, 9, 7, 0, tzinfo=TZ))
    assert uploads(world) == 2 and periods[-1] == "2026-12-09T07"


def test_the_daily_default_sends_no_period_and_no_new_upload_within_the_day(world, periods):
    tick(world, EARLY)
    tick(world, EARLY + timedelta(minutes=40))
    assert set(periods) == {None} and uploads(world) == 1


def test_the_house_rate_applies_to_a_display_with_none_of_its_own(world, periods):
    config_store.put_setting("APP_REFRESH", "3")
    tick(world, datetime(2026, 12, 9, 6, 20, tzinfo=TZ))
    assert periods[-1] == "2026-12-09T06"
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET refresh = '24'")  # its own daily rate beats the house's 3 hours
    tick(world, datetime(2026, 12, 9, 6, 30, tzinfo=TZ))
    assert periods[-1] is None


def test_no_upload_in_quiet_hours(world, periods):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET refresh = '1'")
    tick(world, datetime(2026, 12, 9, 6, 20, tzinfo=TZ))
    config_store.put_setting("APP_QUIET_HOURS", "06:50-07:30")
    tick(world, datetime(2026, 12, 9, 7, 0, tzinfo=TZ))
    assert uploads(world) == 1


def test_a_hold_shows_its_screen_with_no_period(world, periods):
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET refresh = '1'")
        connection.execute("UPDATE tvs SET hold = ?, hold_until = ?", (json.dumps({"screen": "school-morning"}), "2026-12-09T08:00:00+01:00"))
    tick(world, datetime(2026, 12, 9, 6, 20, tzinfo=TZ))
    assert periods and periods[-1] is None


def test_a_day_key_and_a_period_key_sort_by_the_time_they_stand_for(vault_folder):
    assert vault._when("2026-12-14") == "2026-12-14T00" and vault._when("2026-12-14T21") == "2026-12-14T21" and vault._when(None) == ""
    pick("2026-12-14T01", 1, block="s/x")  # card shown 01:00 by an hourly display
    shown = json.loads(vault.shown_file().read_text())
    assert list(shown["cards"].values()) == ["2026-12-14T01"]


def test_a_period_after_midnight_counts_its_own_day_not_the_slots_start_day(vault_folder):
    card = vault.pick("rain", "w", "s/1", date(2026, 12, 13), period="2026-12-14T01", owner=1)["card_id"]  # a slot that began yesterday
    assert vault.shown_counts()[card]["last"] == "2026-12-14"
