"""Which slot and screen are on at a given time: pure functions over a playlist.

The preview pane reads a sample with its draft playlist; the engine will
reuse the same slot resolution over the real playlist. A slot belongs to
the day it starts on, so Monday 02:00 is Sunday's Night.
"""
import json
import re
from datetime import date, datetime, time, timedelta, timezone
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


def _screen(sample: dict, slot: str, day: date, lookup: daytype.Lookup | None = None, why: bool = False) -> dict:
    """The screen of `slot` on `day`; a map picks by the next day's day type (the Evening rule). A day type the
    plan has no column or map entry for shows the Free day's. With `why`, the entry also says in one sentence which
    day type (and, for a map, which next day's type) chose the screen."""
    lookup = _lookup(sample, lookup)
    kind_of_day = day_type(sample, day, lookup)
    screen_id = column_of(sample, kind_of_day)[slot]
    following = None
    if isinstance(screen_id, dict):
        following = day_type(sample, day + timedelta(days=1), lookup)
        screen_id = screen_id[following] if following in screen_id else screen_id[daytype.FREE_DAY]
    screen = sample["screens"][screen_id]
    entry = {"screen": screen_id, "kind": screen["kind"], "title": screen["title"], "sources": screen["sources"],
             "picture": screen["picture"], "html": screen.get("html"),
             "template": screen.get("template"), "blocks": screen.get("blocks"), "word": screen.get("word"), "day_type": kind_of_day, "children": lookup(day)}
    if why:
        entry["why"] = (f"Tomorrow is a {following}, so the {slot} shows {screen['title']}." if following
                        else f"{kind_of_day}: the {slot} shows {screen['title']}.")
    return entry


def showing(sample: dict, at: datetime, lookup: daytype.Lookup | None = None) -> dict:
    """The slot and screen on at `at`."""
    lookup = _lookup(sample, lookup)
    at = local(at)
    slot, start, end = next(_slot_spans(sample, at, lookup))
    return {"slot": slot, "start": start.isoformat(), "end": end.isoformat(),
            **_screen(sample, slot, start.date(), lookup)}


def timeline(sample: dict, at: datetime, hours: int, lookup: daytype.Lookup | None = None, explain: bool = False,
             windows=None, hold=None) -> list[dict]:
    """The slots that overlap `at` to `at + hours`, with their own start and end; the first one is now. With
    `explain` each entry also carries `why` and `gate`, as in `day` (#15)."""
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
            **_screen(sample, slot, start.date(), lookup, why=explain),
            "now": not entries,
        })
        if explain:
            entries[-1]["gate"] = gate(entries[-1]["kind"], start, windows, hold)
    return entries


def day(sample: dict, on: date, lookup: daytype.Lookup | None = None, windows=None, hold=None) -> list[dict]:
    """The slots that start on `on`, in order (#15): a slot belongs to the day it starts on, so Sunday's Night is
    listed under Sunday although it ends on Monday. Each entry is a `timeline` entry (without `now`) plus `why` (the
    sentence that names the day type, and for the Evening tomorrow's) and `gate` (None, or `{reason, until}` when the
    slot's start lies in the quiet hours in `windows`; see `gate`). Built on `_slot_spans`, so a 23- or 25-hour day
    comes out right."""
    lookup = _lookup(sample, lookup)
    entries = []
    for slot, start, end in _slot_spans(sample, datetime.combine(on, time(0), TZ), lookup):
        if start.date() > on:
            break
        if start.date() < on:
            continue
        entry = {"slot": slot, "date": on.isoformat(), "start": start.isoformat(), "end": end.isoformat(),
                 **_screen(sample, slot, on, lookup, why=True)}
        entry["gate"] = gate(entry["kind"], start, windows, hold)
        entries.append(entry)
    return entries


# --- quiet hours (#83): one pure check, shared by the engine and the preview ---------------------------------------

WINDOW = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])-([01][0-9]|2[0-3]):([0-5][0-9])")


def parse_window(text: object) -> tuple[time, time]:
    """`HH:MM-HH:MM` as (start, end), both wall-clock times in Europe/Vienna. A window that ends before it starts
    crosses midnight. ValueError for anything else, and for a window whose start equals its end."""
    found = WINDOW.fullmatch(text) if isinstance(text, str) else None
    if not found:
        raise ValueError("a quiet-hours window is HH:MM-HH:MM, for example 22:00-06:00")
    start, end = time(int(found[1]), int(found[2])), time(int(found[3]), int(found[4]))
    if start == end:
        raise ValueError("a quiet-hours window cannot start and end at the same time")
    return start, end


def in_window(at: datetime, window: str) -> bool:
    """Whether the wall-clock time of `at` lies in the window: `start <= t < end`, and across midnight
    `t >= start or t < end`."""
    start, end = parse_window(window)
    t = local(at).time()
    return start <= t < end if start < end else t >= start or t < end


def gate(kind: str, at: datetime, windows, hold=None, manual: bool = False) -> dict | None:
    """None when a slot of this `kind` may be sent at `at`, else `{reason, until}`: the sentence for the skipped check
    row and the time the window ends. An off slot and a manual pass (Try now) are never gated. `windows` are the
    windows in force (`HH:MM-HH:MM` text; None entries are ignored); `hold` is not read yet (#84)."""
    if manual or kind == "off":
        return None
    moment = local(at)
    for window in windows or ():
        if window is None or not in_window(moment, window):
            continue
        end = parse_window(window)[1]
        until = moment.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
        if until <= moment:
            until += timedelta(days=1)
        return {"reason": f"quiet hours until {end:%H:%M}", "until": until.isoformat()}
    return None


# --- the hold (#84): "show now" puts a screen in place of the plan's until a time ------------------------------------

HELD_KEYS = ("title", "sources", "picture", "html", "template", "blocks", "word")


def effective(slot: dict, tv: dict, at: datetime, body: dict | None = None) -> tuple[dict, bool]:
    """The slot to show: the plan's `slot`, or, while the display's hold lasts, the held screen in its place (the slot's
    own name and start stay, so a picture and a check row are recorded as for any screen). The hold is the JSON in
    `tv["hold"]`, one of `{"screen": <id of the display's plan>}`, `{"inline": {template, blocks, word}}`,
    `{"card": <vault card id>}` (the slot's own template with that card as the art, #353) and
    `{"upload": <sha256 of a stored picture>}`, and `tv["hold_until"]` its end (ISO-8601 with an offset).
    Returns `(slot, clear)`; `clear` is True when a hold is stored that no longer holds (ended, an off slot, a screen
    the plan no longer has, damaged text) and the caller should remove it. An off slot always wins."""
    raw = tv.get("hold")
    if not raw:
        return slot, bool(tv.get("hold_until"))  # a time without a hold is a partial write: drop it
    try:
        until = datetime.fromisoformat(tv["hold_until"])
        held = json.loads(raw)
        if until.tzinfo is None or local(at) >= local(until) or slot["kind"] == "off" or not isinstance(held, dict):
            return slot, True
        if "screen" in held:
            screen = (body or tv.get("playlist") or {})["screens"][held["screen"]]
            if screen["kind"] != "screen":
                return slot, True
            shown = {"screen": held["screen"], **{key: screen.get(key) for key in HELD_KEYS}}
        elif "inline" in held:
            inline = held["inline"]
            shown = {"screen": "hold", "title": "Show now", "sources": [], "picture": None, "html": None,
                     "template": inline["template"], "blocks": inline.get("blocks"), "word": inline.get("word")}
        elif "card" in held:  # Show it now (#353): one vault card in the art area of the slot's own screen
            card = held["card"]
            if not (isinstance(card, str) and card):
                return slot, True
            template = slot.get("template") or "art"  # a slot with no template screen shows the card on the art-only one
            shown = {"screen": f"card-{re.sub('[^0-9A-Za-z-]', '_', card)[:30]}", "title": "Show now", "sources": [], "picture": None, "html": None,
                     "template": template, "blocks": slot.get("blocks") if slot.get("template") else None,
                     "word": slot.get("word") or "", "card": card}
        elif "upload" in held:
            sha = held["upload"]
            if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
                return slot, True
            shown = {"screen": f"upload-{sha[:16]}", "title": "Show now", "sources": [], "picture": None,
                     "html": None, "template": None, "blocks": None, "word": None, "upload": sha}
        else:
            return slot, True
    except (KeyError, TypeError, ValueError, AttributeError):
        return slot, True
    return {**slot, **shown, "kind": "screen"}, False


def hold_end(body: dict, at: datetime, hold: int | str | None, window: str | None = None,
             lookup: daytype.Lookup | None = None) -> datetime:
    """When a hold started at `at` ends (#84). `hold` is a number of minutes, `"tonight"` or None.
    None: when the slot now on ends. `"tonight"`: whichever comes first of the start of the quiet-hours `window` in
    force for the display (its end, when it is running now) and the start of its next off slot, else midnight (Europe/Vienna). ValueError for a hold
    that is none of these, or when the slot now on is an off slot (nothing can be shown in it)."""
    moment = local(at)
    now = showing(body, moment, lookup)
    if now["kind"] == "off":
        raise ValueError("the display is switched off in this slot")
    if hold is None:
        return datetime.fromisoformat(now["end"])
    if isinstance(hold, int) and not isinstance(hold, bool):
        if not 1 <= hold <= 1440:
            raise ValueError("hold is 1 to 1440 minutes or \"tonight\"")
        return (moment.astimezone(timezone.utc) + timedelta(minutes=hold)).astimezone(TZ)  # real minutes, also over a clock change
    if hold != "tonight":
        raise ValueError("hold is 1 to 1440 minutes or \"tonight\"")
    midnight = (moment + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    ends = [midnight]
    if window:
        begins, finishes = parse_window(window)
        if in_window(moment, window):  # already quiet: until it ends
            end = moment.replace(hour=finishes.hour, minute=finishes.minute, second=0, microsecond=0)
            ends.append(end if end > moment else end + timedelta(days=1))
        else:
            start = moment.replace(hour=begins.hour, minute=begins.minute, second=0, microsecond=0)
            ends.append(start if start > moment else start + timedelta(days=1))
    horizon = moment + timedelta(hours=72)
    for slot, start, _ in _slot_spans(body, moment, _lookup(body, lookup)):
        if start >= horizon:
            break
        if start > moment and _screen(body, slot, start.date(), _lookup(body, lookup))["kind"] == "off":
            ends.append(start)
            break
    return min(ends)

