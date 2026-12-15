"""Which words a day and a slot ask for: one pure resolver over the art rules (#22, slice 1).

A rule is `{id, name, on, order, when: {from, to, day_type, slot, season, weather, birthday, entry}, words: [str], never: [str]}`; words and
never are tag names (never may also hold card ids). `when` holds only the conditions the rule cares about; all must
hold. `from` and `to` are dates, `YYYY-MM-DD` (both ends included) or `MM-DD` (every year; `from` after `to` wraps
over New Year, so "11-01" to "09-30" is every day outside October). `day_type` is one of the day types of the display
and `slot` is the name of a slot on that day type (`when["day_type"]` goes with it), `season` is a meteorological one. The resolver reads nothing
from the store and writes nothing.
"""
from __future__ import annotations

from datetime import date, datetime

SEASONS = ("spring", "summer", "autumn", "winter")
_SEASON_OF_MONTH = {3: "spring", 4: "spring", 5: "spring", 6: "summer", 7: "summer", 8: "summer",
                    9: "autumn", 10: "autumn", 11: "autumn", 12: "winter", 1: "winter", 2: "winter"}


def season_of(day: date) -> str:
    """The meteorological season: spring is March to May, and so on; December belongs to winter."""
    return _SEASON_OF_MONTH[day.month]


def _bound(text: str):
    """`YYYY-MM-DD` as a date, `MM-DD` as a (month, day) tuple, "" or None as None; ValueError for anything else."""
    if text is None or text == "":
        return None
    parts = text.split("-")
    if len(parts) == 3:
        return date.fromisoformat(text)
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        month, day = int(parts[0]), int(parts[1])
        date(2000, month, day)  # 2000 is a leap year: 02-29 is allowed; a month or day out of range raises
        return (month, day)
    raise ValueError(f"not a date: {text!r}")


def _in_range(when: dict, day: date) -> bool:
    if isinstance(day, datetime):
        day = day.date()
    try:
        low, high = _bound(when.get("from")), _bound(when.get("to"))
        here = (day.month, day.day)
        if len({type(bound) for bound in (low, high) if bound is not None}) > 1:
            raise ValueError("one range cannot mix a date with a month and day")
        if isinstance(low, date) or isinstance(high, date):
            return (low is None or day >= low) and (high is None or day <= high)
        if low is not None and high is not None and low > high:  # wraps over New Year
            return here >= low or here <= high
        return (low is None or here >= low) and (high is None or here <= high)
    except (ValueError, AttributeError, TypeError):
        return False  # a rule with a bad date never matches; the routes refuse it before it is stored


WEATHER = ("snow", "rain", "storm", "hail", "fog", "wind", "sun", "clouds")  # the words of blocks.WEATHER_WORDS
KEYS = ("from", "to", "day_type", "slot", "season", "weather", "birthday", "entry")


def norm_title(text) -> str:
    """A calendar entry's title as the rules compare it: spaces collapsed, case ignored."""
    return " ".join(str(text or "").split()).casefold()


def matches(rule: dict, day: date, slot: str, day_type: str, facts: dict | None = None) -> bool:
    """Whether the rule's conditions all hold for this day, slot and day type. A `when` that is not an object, or
    that has a key this version does not know, never matches (a typo must not turn a rule into "always").
    `facts` is what the caller knows about the day: `{weather: word or None, birthday: bool, entries: titles}`; `entry` (a title) holds
    only when the normalised title is in `entries`, the titles of the calendar entries stored for that day. `weather` (a weather
    word) holds only when the facts name that word (they do for today only), `birthday` (true) only when a person has
    a birthday that day; without facts neither holds."""
    when = rule.get("when") or {}
    if not isinstance(when, dict) or set(when) - set(KEYS):
        return False
    if not _in_range(when, day):
        return False
    if when.get("day_type") is not None and when["day_type"] != day_type:
        return False
    if when.get("slot") is not None and when["slot"] != slot:
        return False
    if when.get("weather") is not None and (facts or {}).get("weather") != when["weather"]:
        return False
    if when.get("birthday") is not None and not (when["birthday"] is True and (facts or {}).get("birthday")):
        return False  # only `true` is a condition; any other stored value never matches
    if when.get("entry") is not None and not (
            isinstance(when["entry"], str) and norm_title(when["entry"]) in ((facts or {}).get("entries") or ())):
        return False  # a title holds only when the stored calendar data has an entry of that title that day
    return when.get("season") is None or when["season"] == season_of(day.date() if isinstance(day, datetime) else day)


def _words(value) -> list[str] | None:
    return [word for word in value if isinstance(word, str)] if isinstance(value, list) else None


def resolve(rules: list[dict], day: date, slot: str, day_type: str, context: dict | None = None) -> dict | None:
    """`{rule, words, never}` for the first rule, in the order of the list (the caller hands it over in the order the
    admin set), that is on and whose conditions hold; None when none does (the screen's own word then holds, as
    before rules existed). A rule whose `words` or `never` is not a list never matches. `context` is
    `{today, display_id, facts}`; `facts` is what `matches` reads for the weather and birthday conditions."""
    for rule in rules or []:
        if not isinstance(rule, dict) or not rule.get("on", True):
            continue
        words, never = _words(rule.get("words") or []), _words(rule.get("never") or [])
        if words is None or never is None:
            continue
        if matches(rule, day, slot, day_type, (context or {}).get("facts")):
            return {"rule": rule, "words": words, "never": never}
    return None
