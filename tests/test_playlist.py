import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from wandbild import playlist

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = playlist.load_sample()
WED = datetime(2026, 12, 9)
FRI, SAT, SUN, MON = (datetime(2026, 12, d) for d in (11, 12, 13, 14))


def at(hh, mm=0, day=WED):
    return day.replace(hour=hh, minute=mm)


@pytest.mark.parametrize("day, rows", [
    (WED, [("Early", "school-morning", "screen"), ("Day", "art-mode", "art-mode"),
           ("Afternoon", "art-mode", "art-mode"), ("Evening", "tomorrow", "screen"), ("Night", "off", "off")]),
    (SAT, [("Early", "art-mode", "art-mode"), ("Day", "art-mode", "art-mode"),
           ("Afternoon", "art-mode", "art-mode"), ("Evening", "art-mode", "art-mode"), ("Night", "off", "off")]),
], ids=["school day", "free day"])
def test_every_slot_of_both_day_types(day, rows):
    kind_of_day = "School day" if day == WED else "Free day"
    for (slot, screen, kind), hh in zip(rows, (6, 8, 13, 18, 22)):
        got = playlist.showing(SAMPLE, at(hh, 30, day))
        assert (got["slot"], got["screen"], got["kind"], got["day_type"]) == (slot, screen, kind, kind_of_day)


@pytest.mark.parametrize("when, screen", [(at(19, day=SUN), "tomorrow"), (at(19, day=FRI), "art-mode")],
                         ids=["Sunday evening", "Friday evening"])
def test_evening_follows_the_next_day(when, screen):
    assert playlist.showing(SAMPLE, when)["screen"] == screen


def test_night_belongs_to_the_day_it_starts_on():
    got = playlist.showing(SAMPLE, at(2, day=MON))
    assert (got["slot"], got["screen"], got["day_type"]) == ("Night", "off", "Free day")
    assert got["start"].startswith("2026-12-13T22:00")


def test_24h_from_friday_evening_crosses_into_a_free_day():
    entries = playlist.timeline(SAMPLE, at(18, 30, FRI), 24)
    assert entries[0]["day_type"] == "School day" and entries[-1]["day_type"] == "Free day"
    assert [e["slot"] for e in entries] == ["Evening", "Night", "Early", "Day", "Afternoon", "Evening"]


def test_night_spans_midnight():
    got = playlist.showing(SAMPLE, at(2))
    assert got["start"].startswith("2026-12-08T22:00") and got["end"].startswith("2026-12-09T06:00")
    assert (got["screen"], got["kind"], got["title"], got["picture"]) == ("off", "off", "TV off", None)


@pytest.mark.parametrize("hours, slots", [
    (3, ["Early", "Day"]),
    (12, ["Early", "Day", "Afternoon", "Evening"]),
    (24, ["Early", "Day", "Afternoon", "Evening", "Night", "Early"]),
])
def test_timeline_ranges(hours, slots):
    entries = playlist.timeline(SAMPLE, at(6, 30), hours)
    assert [e["slot"] for e in entries] == slots


def test_timeline_24h_ends_with_next_days_early():
    last = playlist.timeline(SAMPLE, at(6, 30), 24)[-1]
    assert last["date"] == "2026-12-10" and last["screen"] == "school-morning"


@pytest.mark.parametrize("hours", playlist.HOURS)
def test_timeline_covers_the_window_with_whole_slots(hours):
    when = playlist.local(at(6, 30))
    entries = playlist.timeline(SAMPLE, when, hours)
    starts = [datetime.fromisoformat(e["start"]) for e in entries]
    ends = [datetime.fromisoformat(e["end"]) for e in entries]
    assert starts[0] <= when < ends[0]
    assert starts[-1] < when + timedelta(hours=hours) <= ends[-1]
    assert starts[1:] == ends[:-1]
    assert [e["now"] for e in entries] == [True] + [False] * (len(entries) - 1)


def test_entries_carry_the_slots_own_times():
    """The tag says until 13:00 for Day, whatever the range (review finding)."""
    first = playlist.timeline(SAMPLE, at(9), 3)[0]
    assert first["start"][11:16] == "08:00" and first["end"][11:16] == "13:00"
    night = playlist.timeline(SAMPLE, at(22), 3)[0]
    assert night["end"].startswith("2026-12-10T06:00")


def test_now_mark_moves_with_the_clock():
    assert playlist.timeline(SAMPLE, at(6, 30), 12)[0]["slot"] == "Early"
    assert playlist.timeline(SAMPLE, at(14), 12)[0]["slot"] == "Afternoon"
    assert playlist.timeline(SAMPLE, at(23), 12)[0]["slot"] == "Night"


def test_aware_time_is_converted_to_local():
    utc = datetime.fromisoformat("2026-12-09T06:30:00+00:00")  # 07:30 in Vienna
    assert playlist.showing(SAMPLE, utc)["slot"] == "Early"


def test_other_hours_are_refused():
    with pytest.raises(ValueError):
        playlist.timeline(SAMPLE, at(6), 6)


def test_sample_holds_both_day_types_with_five_slots():
    slots = [s["slot"] for s in SAMPLE["slots"]]
    assert slots == ["Early", "Day", "Afternoon", "Evening", "Night"]
    day_types = {"School day", "Free day"}
    assert set(SAMPLE["playlist"]) == day_types
    used = set()
    for row in SAMPLE["playlist"].values():
        assert list(row) == slots
        for value in row.values():
            ids = value.values() if isinstance(value, dict) else [value]
            if isinstance(value, dict):
                assert set(value) == day_types
            for screen_id in ids:
                assert screen_id in SAMPLE["screens"]
                used.add(screen_id)
    assert used == set(SAMPLE["screens"])
    assert {s["kind"] for s in SAMPLE["screens"].values()} == {"screen", "art-mode", "off"}


def test_sample_is_marked_and_pictures_are_tv_frames():
    assert SAMPLE["sample"] is True
    manifest = json.loads((ROOT / "design/screens/manifest.json").read_text())
    tv_folders = {e["folder"] for e in manifest["screens"] if e["surface"] == "tv"}
    for screen in SAMPLE["screens"].values():
        if screen["picture"] is None:
            continue
        path = ROOT / screen["picture"].lstrip("/")
        assert path.is_file(), path
        assert path.parent.name in tv_folders, path


def test_pictures_match_the_approved_preview_frame():
    """Only Early still shows PP01's picture (the rearranged S2)."""
    html = (ROOT / "design/screens/03-preview-pane/light.html").read_text()
    frame = dict(re.findall(r'class="(?:open|room) wall-(\w+)".*?<img src="\.\./([^"]+)"', html, re.S))
    assert len(frame) == 4
    early = playlist.showing(SAMPLE, at(6, 30))
    assert early["picture"] == f"/design/screens/{frame['early']}"


S4 = "/design/screens/09-evening/light-1920-evening.png"
S2 = "/design/screens/02-school-morning/light-1920.png"


@pytest.mark.parametrize("when, picture", [(at(19, day=SUN), S4), (at(6, 30), S2)],
                         ids=["Sunday 19:00 shows S4", "Wednesday 06:30 shows S2"])
def test_approved_pictures_of_13(when, picture):
    """The evening before a school day and the school morning show the approved frames."""
    assert playlist.showing(SAMPLE, when)["picture"] == picture
    assert (ROOT / picture.lstrip("/")).is_file()


def test_saturday_has_no_picture_of_ours():
    """Before a free day, Art Mode and TV off draw their room states, not a picture."""
    for hh in (6, 8, 13, 18, 22):
        got = playlist.showing(SAMPLE, at(hh, 30, SAT))
        assert got["kind"] == ("off" if hh == 22 else "art-mode")
        assert got["picture"] is None


def lookup_with(off: dict):
    """Fixed day types: the given dates map to {child: type}, other dates are school days."""
    from wandbild.daytype import SCHOOL
    return lambda day: off.get(day.isoformat(), {"Mia": SCHOOL, "Jonas": SCHOOL})


def test_one_child_at_school_keeps_the_school_morning():
    types = lookup_with({"2026-12-09": {"Mia": "school", "Jonas": "day-off"}})
    got = playlist.showing(SAMPLE, at(6, 30), types)
    assert (got["screen"], got["day_type"]) == ("school-morning", "School day")
    assert got["children"] == {"Mia": "school", "Jonas": "day-off"}


def test_both_children_off_is_a_day_off_and_shows_the_free_day_cell():
    types = lookup_with({"2026-12-09": {"Mia": "day-off", "Jonas": "day-off"}})
    assert "Day off" not in SAMPLE["playlist"]  # the sample has no column for it
    got = playlist.showing(SAMPLE, at(6, 30), types)
    assert (got["screen"], got["kind"], got["day_type"]) == ("art-mode", "art-mode", "Day off")


def test_a_plan_with_its_own_slot_times_per_day_type():
    plan = json.loads(json.dumps(SAMPLE))
    plan["slots"] = {"School day": [dict(s, start="05:30" if s["slot"] == "Early" else s["start"]) for s in SAMPLE["slots"]],
                     "Free day": SAMPLE["slots"]}
    got = playlist.showing(plan, at(23, 0, SUN))  # Sunday is a Free day, Monday a School day
    assert (got["slot"], got["end"]) == ("Night", "2026-12-14T05:30:00+01:00")  # Monday's School day start
    assert playlist.showing(plan, at(5, 45, FRI))["slot"] == "Early"  # a School day starts at 05:30
    assert playlist.showing(plan, at(5, 45, SAT))["slot"] == "Night"  # a Free day still starts at 06:00


def test_the_evening_before_a_day_both_are_off_is_art_mode():
    types = lookup_with({"2026-12-10": {"Mia": "public-holiday", "Jonas": "public-holiday"}})
    assert playlist.showing(SAMPLE, at(19), types)["screen"] == "art-mode"
    assert playlist.showing(SAMPLE, at(19))["screen"] == "tomorrow"  # without calendars: the rules alone


def test_timeline_carries_the_children():
    types = lookup_with({"2026-12-10": {"Mia": "school", "Jonas": "day-off"}})
    entries = playlist.timeline(SAMPLE, at(18, 30), 24, types)
    assert entries[-1]["date"] == "2026-12-10" and entries[-1]["children"]["Jonas"] == "day-off"


def test_a_plan_that_still_has_a_weekday_table_is_not_read():
    old = dict(SAMPLE, weekdays=["Free day"] * 7)  # every day free in a table nothing reads any more
    assert playlist.day_type(old, date(2026, 12, 9)) == "School day"


def test_the_school_day_early_cell_is_the_school_morning_template():
    """#178: the sample's School day 06:30 entry is a template screen, no longer a drawn page."""
    first = playlist.timeline(SAMPLE, at(6, 30), 24)[0]
    assert (first["slot"], first["screen"]) == ("Early", "school-morning")
    screen = SAMPLE["screens"]["school-morning"]
    assert screen["template"] == "school-morning" and "html" not in screen
    assert [entry["block"] for entry in screen["blocks"][0]] == ["today", "timetable", "timetable"]


# --- quiet hours (#83 slice 1) -----------------------------------------------------------------------------------

def _at(hour, minute=0, day=9):
    return datetime(2026, 12, day, hour, minute, tzinfo=playlist.TZ)


@pytest.mark.parametrize("hour, minute, inside", [(23, 0, True), (5, 59, True), (22, 0, True), (6, 0, False), (21, 59, False), (12, 0, False)])
def test_a_window_across_midnight(hour, minute, inside):
    assert playlist.in_window(_at(hour, minute), "22:00-06:00") is inside


def test_a_window_within_one_day_and_the_naive_time_is_local():
    assert playlist.in_window(_at(13, 0), "12:00-14:00") and not playlist.in_window(_at(14, 0), "12:00-14:00")
    assert playlist.in_window(datetime(2026, 12, 9, 12, 30), "12:00-14:00")
    # 23:00 UTC is midnight in Vienna in winter: inside 22:00-06:00
    assert playlist.in_window(datetime(2026, 12, 9, 22, 30, tzinfo=timezone.utc), "22:00-06:00")


@pytest.mark.parametrize("text", ["25:00-06:00", "22:00-24:00", "22:00", "22:00-22:00", "", "22:0-06:00", " 22:00-06:00", None, 2200])
def test_a_text_that_is_no_window_is_refused(text):
    with pytest.raises(ValueError):
        playlist.parse_window(text)


def test_the_gate_names_the_end_and_never_holds_off_slots_or_manual_passes():
    assert playlist.gate("screen", _at(23, 0), ["22:00-06:00"]) == {"reason": "quiet hours until 06:00", "until": _at(6, 0, 10).isoformat()}
    assert playlist.gate("screen", _at(5, 59), ["22:00-06:00"])["until"] == _at(6, 0).isoformat()
    assert playlist.gate("screen", _at(6, 0), ["22:00-06:00"]) is None
    assert playlist.gate("off", _at(22, 30), ["22:00-06:00"]) is None
    assert playlist.gate("art-mode", _at(22, 30), ["22:00-06:00"])
    assert playlist.gate("screen", _at(23, 0), ["22:00-06:00"], manual=True) is None
    assert playlist.gate("screen", _at(23, 0), [None, "22:00-06:00"]) and playlist.gate("screen", _at(23, 0), []) is None
    assert playlist.gate("screen", _at(23, 0), None) is None


# --- the per-date helper (#15 slice 1) -------------------------------------------------------------------------

def test_day_lists_the_slots_that_start_on_it_and_sundays_night_is_sundays():
    entries = playlist.day(SAMPLE, date(2026, 12, 13))
    assert [e["slot"] for e in entries] == ["Early", "Day", "Afternoon", "Evening", "Night"]
    assert {e["date"] for e in entries} == {"2026-12-13"}
    night = entries[-1]
    assert night["start"].startswith("2026-12-13T22:00") and night["end"].startswith("2026-12-14T06:00")
    assert night["kind"] == "off" and night["gate"] is None


def test_day_never_lists_the_slot_that_started_the_day_before():
    assert playlist.day(SAMPLE, date(2026, 12, 14))[0]["start"].startswith("2026-12-14T06:00")


@pytest.mark.parametrize("on, hours", [(date(2026, 10, 25), 25), (date(2026, 3, 29), 23), (date(2026, 12, 9), 24)])
def test_day_is_right_on_a_23_24_and_25_hour_day(on, hours):
    entries = playlist.day(SAMPLE, on)
    assert len(entries) == 5 and entries[-1]["slot"] == "Night"
    first = datetime.fromisoformat(entries[0]["start"])
    midnight = datetime.combine(on, datetime.min.time(), playlist.TZ)
    span = (datetime.combine(on + timedelta(days=1), datetime.min.time(), playlist.TZ).astimezone(timezone.utc)
            - midnight.astimezone(timezone.utc))
    assert span == timedelta(hours=hours)
    assert first == datetime.combine(on, datetime.strptime("06:00", "%H:%M").time(), playlist.TZ)
    ends = [datetime.fromisoformat(e["end"]) for e in entries]
    starts = [datetime.fromisoformat(e["start"]) for e in entries]
    assert starts[1:] == ends[:-1]  # no gap and no overlap, also over the clock change


def test_the_evening_says_tomorrows_day_type():
    friday = {e["slot"]: e for e in playlist.day(SAMPLE, date(2026, 12, 11))}
    sunday = {e["slot"]: e for e in playlist.day(SAMPLE, date(2026, 12, 13))}
    assert "Free day" in friday["Evening"]["why"] and friday["Evening"]["screen"] == "art-mode"
    assert "School day" in sunday["Evening"]["why"] and sunday["Evening"]["screen"] == "tomorrow"
    assert "School day" in friday["Early"]["why"] and "Early" in friday["Early"]["why"]


def test_a_slot_starting_inside_quiet_hours_carries_the_gate():
    entries = {e["slot"]: e for e in playlist.day(SAMPLE, date(2026, 12, 9), windows=["17:00-19:00", None])}
    assert entries["Evening"]["gate"] == {"reason": "quiet hours until 19:00",
                                          "until": "2026-12-09T19:00:00+01:00"}
    assert entries["Early"]["gate"] is None and entries["Night"]["gate"] is None  # off is never gated


def test_a_window_across_midnight_gates_the_early_slot():
    entries = {e["slot"]: e for e in playlist.day(SAMPLE, date(2026, 12, 9), windows=["22:00-07:00"])}
    assert entries["Early"]["gate"]["reason"] == "quiet hours until 07:00" and entries["Day"]["gate"] is None


def test_the_timeline_does_not_carry_why():
    assert all("why" not in entry for entry in playlist.timeline(SAMPLE, at(6), 12))
