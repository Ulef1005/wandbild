"""The day type of each child: pure rules over Home Assistant calendar events.

One calendar entry can drive several displays: a public holiday from calendar.feiertage; school
holidays and school days off from all-day entries in calendar.familie. End dates of all-day events
are exclusive. The children are the plan's `children`; CHILDREN is the sample household.
This module imports nothing from the app, so playlist.py and the calendars plug-in can both use it.
"""
import re
from collections.abc import Callable
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Vienna")
CHILDREN = ("Ada", "Ben")
SCHOOL, WEEKEND, PUBLIC_HOLIDAY, SCHOOL_HOLIDAYS, DAY_OFF = (
    "school", "weekend", "public-holiday", "school-holidays", "day-off")
HOLIDAYS = re.compile(r"ferien\b", re.I)  # Weihnachtsferien, Ferien; not Ferienwohnung
OFF = re.compile(r"schulautonom|schulfrei", re.I)
NAMES = {child: re.compile(rf"\b{child}\b", re.I) for child in CHILDREN}

Lookup = Callable[[date], dict]


def day_of(event: dict, key: str) -> date:
    value = event[key]
    if "date" in value:
        return date.fromisoformat(value["date"])
    moment = datetime.fromisoformat(value["dateTime"])
    return (moment.replace(tzinfo=TZ) if moment.tzinfo is None else moment.astimezone(TZ)).date()


def all_day(event: dict) -> bool:
    return "date" in event["start"]


def covers(event: dict, day: date) -> bool:
    """All-day events end on an exclusive date; a timed event covers every day it touches (#11:
    a same-day timed event used to cover no day at all), except a day it only reaches at 00:00."""
    start, end = day_of(event, "start"), day_of(event, "end")
    if all_day(event):
        return start <= day < end
    if end > start and _at_midnight(event["end"]["dateTime"]):
        return start <= day < end
    return start <= day <= end


def _at_midnight(value: str) -> bool:
    moment = datetime.fromisoformat(value)
    moment = moment.replace(tzinfo=TZ) if moment.tzinfo is None else moment.astimezone(TZ)
    return moment.time() == datetime.min.time()


def title(event: dict) -> str:
    """The event's title; a missing or null one is empty."""
    return str(event.get("summary") or "")


def holidays(event: dict) -> bool:
    return bool(HOLIDAYS.search(title(event)))


def day_off(event: dict) -> bool:
    return bool(OFF.search(title(event)))


def day_types(day: date, feiertage: list[dict], familie: list[dict]) -> dict:
    """{child: type}. Order: public holiday, school holidays, weekend, a day off of that child, school day."""
    if any(covers(event, day) for event in feiertage):
        return dict.fromkeys(CHILDREN, PUBLIC_HOLIDAY)
    family = [event for event in familie if all_day(event) and covers(event, day)]
    if any(holidays(event) for event in family):
        return dict.fromkeys(CHILDREN, SCHOOL_HOLIDAYS)
    if day.weekday() >= 5:
        return dict.fromkeys(CHILDREN, WEEKEND)
    off = {child for event in family if day_off(event)
           for child, name in NAMES.items() if name.search(title(event))}
    return {child: DAY_OFF if child in off else SCHOOL for child in CHILDREN}


# The house's (the TV's) day type, the words of GET /daytypes (#11). The plan's cells are still keyed School day and
# Free day until the slot plan reads all five (#12). "School day"
# and "Free day" keep their meaning from the D1 playlist, so the #42 measure is unchanged.
SCHOOL_DAY, PUBLIC_HOLIDAY_DAY, SCHOOL_HOLIDAYS_DAY, DAY_OFF_DAY, FREE_DAY = (
    "School day", "Public holiday", "School holidays", "Day off", "Free day")
HOUSE_TYPES = (SCHOOL_DAY, PUBLIC_HOLIDAY_DAY, SCHOOL_HOLIDAYS_DAY, DAY_OFF_DAY, FREE_DAY)
CHILD_TYPES = (SCHOOL, WEEKEND, PUBLIC_HOLIDAY, SCHOOL_HOLIDAYS, DAY_OFF)
RULE_KEYS = {"type", "calendar", "words", "word_end", "weekdays", "child", "all_day"}

# The first version's rule as the first configuration of the rules (#11): the same days as day_types.
DEFAULT_RULES = (
    {"type": PUBLIC_HOLIDAY, "calendar": "feiertage"},  # all-day only, as the first version stored them
    {"type": SCHOOL_HOLIDAYS, "calendar": "familie", "words": ["ferien"], "word_end": True},
    {"type": WEEKEND, "weekdays": [6, 7]},
    {"type": DAY_OFF, "calendar": "familie", "words": ["schulautonom", "schulfrei"], "child": True},
)


def check_rules(rules, calendars=None) -> None:
    """Refuse rules the resolver cannot read, with a message naming the rule (first is 1)."""
    if not isinstance(rules, (list, tuple)):
        raise ValueError("rules: a list is required")
    for number, rule in enumerate(rules, 1):
        where = f"rule {number}"
        if not isinstance(rule, dict):
            raise ValueError(f"{where}: an object is required")
        if unknown := set(rule) - RULE_KEYS:
            raise ValueError(f"{where}: unknown keys {sorted(unknown)}")
        if rule.get("type") not in CHILD_TYPES:
            raise ValueError(f"{where}: type must be one of {list(CHILD_TYPES)}")
        if "calendar" not in rule and "weekdays" not in rule:
            raise ValueError(f"{where}: a calendar or weekdays is required")
        if "calendar" in rule:
            if not isinstance(rule["calendar"], str) or not rule["calendar"]:
                raise ValueError(f"{where}: calendar must be a name")
            if calendars is not None and rule["calendar"] not in calendars:
                raise ValueError(f"{where}: unknown calendar {rule['calendar']!r}")
        elif {"words", "child", "all_day", "word_end"} & set(rule):
            raise ValueError(f"{where}: words, child, all_day and word_end need a calendar")
        if "weekdays" in rule:
            days = rule["weekdays"]
            if (not isinstance(days, list) or not days
                    or not all(isinstance(d, int) and not isinstance(d, bool) and 1 <= d <= 7 for d in days)):
                raise ValueError(f"{where}: weekdays are 1 (Monday) to 7 (Sunday)")
        if "words" in rule:
            words = rule["words"]
            if not isinstance(words, list) or not words or not all(isinstance(w, str) and w.strip() for w in words):
                raise ValueError(f"{where}: words must be a list of words")
        for flag in ("word_end", "child", "all_day"):
            if flag in rule and not isinstance(rule[flag], bool):
                raise ValueError(f"{where}: {flag} must be true or false")
        if rule.get("child") and "words" not in rule:
            raise ValueError(f"{where}: child needs words")
    weekend = {day for rule in rules if "weekdays" in rule and "calendar" not in rule for day in rule["weekdays"]}
    if not {6, 7} <= weekend:  # else a covered Saturday or Sunday is a school day
        raise ValueError("rules: Saturday (6) and Sunday (7) need a rule with weekdays and no calendar (the weekend)")


def _words(rule: dict):
    end = r"\b" if rule.get("word_end") else ""
    return re.compile("|".join(re.escape(word.strip()) + end for word in rule["words"]), re.I)


def _name(child: str):
    return re.compile(rf"\b{re.escape(child)}\b", re.I)


def _matches(rule: dict, day: date, events: dict, child: str) -> bool:
    if "weekdays" in rule and day.isoweekday() not in rule["weekdays"]:
        return False
    if "calendar" not in rule:
        return True
    words = _words(rule) if "words" in rule else None
    name = _name(child) if rule.get("child") else None
    for event in events.get(rule["calendar"]) or ():
        if rule.get("all_day", True) and not all_day(event):
            continue
        if not covers(event, day):
            continue
        text = title(event)
        if words and not words.search(text):
            continue
        if name and not name.search(text):
            continue
        return True
    return False


def resolve(day: date, events: dict, rules=DEFAULT_RULES, children=CHILDREN, default: str = SCHOOL) -> dict:
    """{child: type} by ordered rules over {calendar name: events}; the first match wins (#11)."""
    return {child: next((rule["type"] for rule in rules if _matches(rule, day, events, child)), default)
            for child in children}


def house(types: dict) -> str:
    """The TV's day type: school if one child has school, else the first of public holiday, school holidays,
    day off any child has, else free day."""
    kinds = set(types.values())
    if SCHOOL in kinds:
        return SCHOOL_DAY
    if PUBLIC_HOLIDAY in kinds:
        return PUBLIC_HOLIDAY_DAY
    if SCHOOL_HOLIDAYS in kinds:
        return SCHOOL_HOLIDAYS_DAY
    if DAY_OFF in kinds:
        return DAY_OFF_DAY
    return FREE_DAY


def weekday_lookup(weekdays: list[str], school_day_name: str = "School day", children=CHILDREN) -> Lookup:
    """The fallback with no calendar data: the playlist's weekday rule for every child."""
    def types(day: date) -> dict:
        return dict.fromkeys(children, SCHOOL if weekdays[day.weekday()] == school_day_name else WEEKEND)
    return types


def school_day(types: dict) -> bool:
    """A school day for the playlist when at least one child has school."""
    return SCHOOL in types.values()
