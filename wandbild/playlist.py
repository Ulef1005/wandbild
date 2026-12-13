"""Which slot and screen are on at a given time: pure functions over a playlist.

The preview pane reads a sample with its draft playlist; the engine will
reuse the same slot resolution over the real playlist. A slot belongs to
the day it starts on, so Monday 02:00 is Sunday's Night.
"""
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import daytype

TZ = daytype.TZ
HOURS = (3, 12, 24)
SAMPLE_PATH = Path(__file__).with_name("sample_playlist.json")


def load_sample() -> dict:
    return json.loads(SAMPLE_PATH.read_text())


def local(at: datetime) -> datetime:
    """A naive time is local (Europe/Vienna); an aware one is converted."""
    return at.replace(tzinfo=TZ) if at.tzinfo is None else at.astimezone(TZ)


def slots_of(sample: dict, kind: str) -> list[dict]:
    """The slots of a day type. `slots` is one list for every type, or an object with a list per type; a type
    without a list uses the Free day's (#12)."""
    slots = sample["slots"]
    return slots if isinstance(slots, list) else (slots[kind] if kind in slots else slots[daytype.FREE_DAY])


def column_of(sample: dict, kind: str) -> dict:
    """The playlist column of a day type; a type without one shows the Free day's."""
    columns = sample["playlist"]
    return columns[kind] if kind in columns else columns[daytype.FREE_DAY]


def _starts(sample: dict, day: date, kind: str) -> list[tuple[str, datetime]]:
    return [
        (s["slot"], datetime.combine(day, time.fromisoformat(s["start"]), TZ))
        for s in slots_of(sample, kind)
    ]


def _slot_spans(sample: dict, at: datetime, lookup: daytype.Lookup | None = None):
    """Yield (slot, start, end) in order, from the slot that holds `at` onwards. Each day's slots are those of its
    day type, so a day's last slot ends at the first start of the next day's type."""
    lookup = _lookup(sample, lookup)
    day = at.date() - timedelta(days=1)
    while True:
        starts = _starts(sample, day, day_type(sample, day, lookup))
        nxt = _starts(sample, day + timedelta(days=1), day_type(sample, day + timedelta(days=1), lookup))[0][1]
        for i, (slot, start) in enumerate(starts):
            end = starts[i + 1][1] if i + 1 < len(starts) else nxt
            if end > at:
                yield slot, start, end
        day += timedelta(days=1)


def _lookup(sample: dict, lookup: daytype.Lookup | None) -> daytype.Lookup:
    """The children's day types: from the calendars when given, else the default rules alone."""
    return lookup or daytype.rules_lookup()


def day_type(sample: dict, day: date, lookup: daytype.Lookup | None = None) -> str:
    """The TV's day type: School day, Public holiday, School holidays, Day off or Free day (`daytype.house`)."""
    return daytype.house(_lookup(sample, lookup)(day))


def _screen(sample: dict, slot: str, day: date, lookup: daytype.Lookup | None = None) -> dict:
    """The screen of `slot` on `day`; a map picks by the next day's day type (the Evening rule). A day type the
    plan has no column or map entry for shows the Free day's."""
    lookup = _lookup(sample, lookup)
    kind_of_day = day_type(sample, day, lookup)
    screen_id = column_of(sample, kind_of_day)[slot]
    if isinstance(screen_id, dict):
        following = day_type(sample, day + timedelta(days=1), lookup)
        screen_id = screen_id[following] if following in screen_id else screen_id[daytype.FREE_DAY]
    screen = sample["screens"][screen_id]
    return {"screen": screen_id, "kind": screen["kind"], "title": screen["title"], "sources": screen["sources"],
            "picture": screen["picture"], "html": screen.get("html"), "layout": screen.get("layout"),
            "template": screen.get("template"), "blocks": screen.get("blocks"), "word": screen.get("word"), "day_type": kind_of_day, "children": lookup(day)}


def showing(sample: dict, at: datetime, lookup: daytype.Lookup | None = None) -> dict:
    """The slot and screen on at `at`."""
    lookup = _lookup(sample, lookup)
    at = local(at)
    slot, start, end = next(_slot_spans(sample, at, lookup))
    return {"slot": slot, "start": start.isoformat(), "end": end.isoformat(),
            **_screen(sample, slot, start.date(), lookup)}


def timeline(sample: dict, at: datetime, hours: int, lookup: daytype.Lookup | None = None) -> list[dict]:
    """The slots that overlap `at` to `at + hours`, with their own start and end; the first one is now."""
    if hours not in HOURS:
        raise ValueError(f"hours must be one of {HOURS}")
    lookup = _lookup(sample, lookup)
    at = local(at)
    until = at + timedelta(hours=hours)
    entries = []
    for slot, start, end in _slot_spans(sample, at, lookup):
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
