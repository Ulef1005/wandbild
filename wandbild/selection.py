"""Which words a day and a slot ask for: one pure resolver over the art rules (#22, slice 1).

A rule is `{id, name, on, order, when: {from, to, day_type, slot, season}, words: [str], never: [str]}`; words and
never are tag names (never may also hold card ids). `when` holds only the conditions the rule cares about; all must
hold. `from` and `to` are dates, `YYYY-MM-DD` (both ends included) or `MM-DD` (every year; `from` after `to` wraps
over New Year, so "11-01" to "09-30" is every day outside October). `day_type` is one of the day types of the display
(`context["day_types"]` is the list for that day), `slot` is one of the slots on that day type (`context["slot"]` is
the slot's name, and `when["day_type"]` goes with it), `season` is a meteorological one. The resolver reads nothing
from the store and writes nothing.
"""
from __future__ import annotations

from datetime import date

SEASONS = ("spring", "summer", "autumn", "winter")
_SEASON_OF_MONTH = {3: "spring", 4: "spring", 5: "spring", 6: "summer", 7: "summer", 8: "summer",
                    9: "autumn", 10: "autumn", 11: "autumn", 12: "winter", 1: "winter", 2: "winter"}


def season_of(day: date) -> str:
    """The meteorological season: spring is March to May, and so on; December belongs to winter."""
    return _SEASON_OF_MONTH[day.month]


def _bound(text: str, day: date) -> tuple[int, int, int] | tuple[int, int]:
    parts = text.split("-")
    return (int(parts[0]), int(parts[1]), int(parts[2])) if len(parts) == 3 else (int(parts[0]), int(parts[1]))


def _in_range(when: dict, day: date) -> bool:
    start, end = when.get("from"), when.get("to")
    try:
        if start is not None and len(start.split("-")) == 3 or end is not None and len(end.split("-")) == 3:
            return (start is None or day >= date.fromisoformat(start)) and (end is None or day <= date.fromisoformat(end))
        here = (day.month, day.day)
        low = _bound(start, day) if start is not None else None
        high = _bound(end, day) if end is not None else None
        if low is not None and high is not None and low > high:  # wraps over New Year
            return here >= low or here <= high
        return (low is None or here >= low) and (high is None or here <= high)
    except (ValueError, AttributeError, TypeError, IndexError):
        return False  # a rule with a bad date never matches; the routes refuse it before it is stored


def matches(rule: dict, day: date, slot: str, day_type: str) -> bool:
    """Whether the rule's conditions all hold for this day, slot and day type."""
    when = rule.get("when") or {}
    if not _in_range(when, day):
        return False
    if when.get("day_type") is not None and when["day_type"] != day_type:
        return False
    if when.get("slot") is not None and when["slot"] != slot:
        return False
    return when.get("season") is None or when["season"] == season_of(day)


def resolve(rules: list[dict], day: date, slot: str, day_type: str, context: dict | None = None) -> dict | None:
    """`{rule, words, never}` for the first rule, in the order of the list, that is on and whose conditions hold;
    None when none does (the screen's own word then holds, as before rules existed). `context` is
    `{today, display_id}`, kept for the slices that need it; it does not change the answer here."""
    for rule in rules or []:
        if not isinstance(rule, dict) or not rule.get("on", True):
            continue
        if matches(rule, day, slot, day_type):
            return {"rule": rule, "words": list(rule.get("words") or []), "never": list(rule.get("never") or [])}
    return None
