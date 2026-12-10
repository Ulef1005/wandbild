"""Which slot and screen are on at a given time: pure functions over a playlist.

The preview pane (wandbild-private#10) reads a sample with wandbild-private#12's draft; the engine (wandbild-private#15) will
reuse the same slot resolution over the real playlist (wandbild-private#52). A slot belongs to
the day it starts on, so Monday 02:00 is Sunday's Night.
"""
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import daytype

TZ = ZoneInfo("Europe/Vienna")
HOURS = (3, 12, 24)
SAMPLE_PATH = Path(__file__).with_name("sample_playlist.json")


def load_sample() -> dict:
    return json.loads(SAMPLE_PATH.read_text())


def local(at: datetime) -> datetime:
    """A naive time is local (Europe/Vienna); an aware one is converted."""
    return at.replace(tzinfo=TZ) if at.tzinfo is None else at.astimezone(TZ)


def _starts(sample: dict, day: date) -> list[tuple[str, datetime]]:
    return [
        (s["slot"], datetime.combine(day, time.fromisoformat(s["start"]), TZ))
        for s in sample["slots"]
    ]


def _slot_spans(sample: dict, at: datetime):
    """Yield (slot, start, end) in order, from the slot that holds `at` onwards."""
    day = at.date() - timedelta(days=1)
    while True:
        starts = _starts(sample, day)
        nxt = _starts(sample, day + timedelta(days=1))[0][1]
        for i, (slot, start) in enumerate(starts):
            end = starts[i + 1][1] if i + 1 < len(starts) else nxt
            if end > at:
                yield slot, start, end
        day += timedelta(days=1)


SCHOOL_DAY, FREE_DAY = "School day", "Free day"


def _lookup(sample: dict, lookup: daytype.Lookup | None) -> daytype.Lookup:
    """The children's day types: from the calendars (wandbild-private#56) when given, else the playlist's weekday rule."""
    return lookup or daytype.weekday_lookup(sample["weekdays"], SCHOOL_DAY)


def day_type(sample: dict, day: date, lookup: daytype.Lookup | None = None) -> str:
    """The playlist's day type: a school day when at least one child has school (wandbild-private#56)."""
    return SCHOOL_DAY if daytype.school_day(_lookup(sample, lookup)(day)) else FREE_DAY


def _screen(sample: dict, slot: str, day: date, lookup: daytype.Lookup | None = None) -> dict:
    """The screen of `slot` on `day`; a map picks by the next day's day type (the Evening rule)."""
    lookup = _lookup(sample, lookup)
    kind_of_day = day_type(sample, day, lookup)
    screen_id = sample["playlist"][kind_of_day][slot]
    if isinstance(screen_id, dict):
        screen_id = screen_id[day_type(sample, day + timedelta(days=1), lookup)]
    screen = sample["screens"][screen_id]
    return {"screen": screen_id, "kind": screen["kind"], "title": screen["title"], "sources": screen["sources"],
            "picture": screen["picture"], "html": screen.get("html"), "layout": screen.get("layout"), "day_type": kind_of_day, "children": lookup(day)}


def showing(sample: dict, at: datetime, lookup: daytype.Lookup | None = None) -> dict:
    """The slot and screen on at `at`."""
    at = local(at)
    slot, start, end = next(_slot_spans(sample, at))
    return {"slot": slot, "start": start.isoformat(), "end": end.isoformat(),
            **_screen(sample, slot, start.date(), lookup)}


def timeline(sample: dict, at: datetime, hours: int, lookup: daytype.Lookup | None = None) -> list[dict]:
    """The slots that overlap `at` to `at + hours`, with their own start and end; the first one is now."""
    if hours not in HOURS:
        raise ValueError(f"hours must be one of {HOURS}")
    at = local(at)
    until = at + timedelta(hours=hours)
    entries = []
    for slot, start, end in _slot_spans(sample, at):
        if start >= until:
            break
        entries.append({
            "slot": slot,
            "date": start.date().isoformat(),
            "start": start.isoformat(),
            "end": end.isoformat(),
            **_screen(sample, slot, start.date(), lookup),
            "now": not entries,
        })
    return entries
