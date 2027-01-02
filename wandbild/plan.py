"""The day as moments, and which picture hangs when.

A day is a weekday or a free day; each has its moments, and a moment lasts until the next one starts. `at` finds the
moment for a time, `choose` finds the picture for a moment. Both only read, so the week ahead is worked out by the same
code that decides what hangs now.

How a picture is chosen, first match wins:
1. a special day: a picture whose own dates cover today and span two weeks or less
2. the rules for occasions, then those for the weather and other facts, then those for dates
3. the moment's own tags
4. everything that fits the time of year
Before all of this, custom rules leave out the pictures that may not hang in this moment.
Christmas pictures wait for Christmas, and winter pictures for winter, unless a rule or the moment names them.
"""
from __future__ import annotations

import json
import logging
import random
import re
import threading
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta

from . import collage, db, kit, library, light

log = logging.getLogger(__name__)
_custom = threading.Lock()

DAYS = ("weekday", "free")
TRIES = 12  # pictures to build a collage around, before one hangs alone
SHOWS = ("art", "art_info", "collage", "info", "rest", "leave")
ART = ("art", "art_info", "collage")  # those that hang pictures
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
GROUPS = ("occasion", "fact", "dates")  # the fixed order of importance

SHIPPED_MOMENTS = {
    "weekday": [("06:30", "Morning", "art_info", ["morning", "sun"]), ("08:30", "Daytime", "art", []),
                ("17:00", "Evening", "art_info", ["evening", "sunset"]), ("22:00", "Night", "rest", [])],
    "free": [("08:00", "Slow morning", "art_info", ["morning", "sun"]), ("10:30", "Daytime", "art", []),
             ("18:00", "Evening", "art", ["evening", "sunset"]), ("22:30", "Night", "rest", [])],
}
SHIPPED_RULES = {
    "christmas": {"group": "occasion", "from": "12-06", "to": "12-26", "tags": ["christmas"]},
    "halloween": {"group": "occasion", "from": "10-29", "to": "10-31", "tags": ["halloween"]},
    "easter": {"group": "occasion", "easter": [-7, 1], "tags": ["easter"]},
    "birthday": {"group": "occasion", "fact": "birthday", "is": None, "tags": ["birthday"]},
    "snow": {"group": "fact", "fact": "weather", "is": "snow", "tags": ["snow"]},
    "rain": {"group": "fact", "fact": "weather", "is": "rain", "tags": ["rain"]},
    "storm": {"group": "fact", "fact": "weather", "is": "storm", "tags": ["storm"]},
    "fog": {"group": "fact", "fact": "weather", "is": "fog", "tags": ["fog"]},
}


class Wrong(ValueError):
    pass


@dataclass(frozen=True)
class Now:
    """A moment on a certain day, or the part of it that has one picture. `key` names this part, `occurrence` the whole."""
    moment: dict
    day: date
    start: datetime
    end: datetime
    began: datetime | None = None  # of the whole moment, when this is a part

    @property
    def key(self) -> str:
        return f"{self.start:%Y-%m-%d %H:%M} #{self.moment['id']}"

    @property
    def occurrence(self) -> str:
        return replace(self, start=self.began or self.start).key

    def part(self, when: datetime) -> Now:
        """The part running at `when`: a moment can change its picture every so many minutes."""
        if not self.moment["every"] or self.moment["show"] not in ART or when >= self.end:
            return self
        every = timedelta(minutes=self.moment["every"])
        start = self.start + (when - self.start) // every * every
        return replace(self, start=start, end=min(self.end, start + every), began=self.start)


@dataclass(frozen=True)
class Choice:
    picture: dict | None
    why: dict = field(default_factory=dict)  # {"kind": "rule", "rule": "snow"}, {"kind": "moment"}, ...
    layout: str = ""  # of a collage
    pictures: tuple = ()  # all of a collage, in the order of the layout's fields
    tag: str = ""  # that all of a collage share


# --- the days ----------------------------------------------------------------------------------------------------

def day_of(day: date, special: dict[str, dict]) -> str:
    found = special.get(day.isoformat())
    return found["day"] if found else ("free" if day.weekday() >= 5 else "weekday")


def special_days() -> dict[str, dict]:
    with db.connect() as c:
        return {row["date"]: dict(row) for row in c.execute("SELECT * FROM days ORDER BY date")}


def _put_day(c, day: date, kind: str | None, name: str = "", source: str = "hand") -> None:
    if kind is not None and kind not in DAYS:
        raise Wrong("a day is a weekday or a free day")
    if kind is None:
        c.execute("DELETE FROM days WHERE date=?", (day.isoformat(),))
    else:
        c.execute("INSERT INTO days VALUES (?,?,?,?) ON CONFLICT(date) DO UPDATE SET day=excluded.day, "
                  "name=excluded.name, source=excluded.source WHERE days.source!='hand' OR excluded.source='hand'",
                  (day.isoformat(), kind, name[:80], source))


def set_day(day: date, kind: str | None, name: str = "", source: str = "hand") -> None:
    """Mark one date as a weekday or a free day; None removes the mark. A mark by hand wins over a calendar's."""
    if kind is not None and kind not in DAYS:
        raise Wrong("a day is a weekday or a free day")
    with db.connect() as c:
        _put_day(c, day, kind, name, source)


def replace_days(since: date, found: list[tuple[date, str]], kind: str = "free", source: str = "calendar") -> None:
    """Replace one source's days from `since` onward in one transaction. Marks by hand stay as they are."""
    if kind not in DAYS:
        raise Wrong("a day is a weekday or a free day")
    with db.connect() as c:
        c.execute("DELETE FROM days WHERE source=? AND date>=?", (source, since.isoformat()))
        for day, name in found:
            _put_day(c, day, kind, name, source)


# --- the moments -------------------------------------------------------------------------------------------------

def moments() -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT * FROM moments ORDER BY day DESC, start").fetchall()
    return [dict(row) | {"tags": json.loads(row["tags"]), "cards": json.loads(row["cards"]), "light": json.loads(row["light"]),
                         "displays": json.loads(row["displays"]) if row["displays"] else None,
                         "before_weekday": bool(row["before_weekday"])} for row in rows]


def put_moment(value: dict, number: int | None = None) -> int:
    """Save a new moment, or change moment `number`."""
    old = next((moment for moment in moments() if moment["id"] == number), None)
    if number is not None and old is None:
        raise Wrong("This moment no longer exists.")
    new = {"day": "weekday", "start": "", "name": "", "show": "art", "tags": [], "cards": [], "displays": None,
           "before_weekday": False, "every": 0, "layout": "", "light": {}} | (old or {}) | value
    new.pop("id", None)
    unknown = set(new) - {"day", "start", "name", "show", "tags", "cards", "displays", "before_weekday", "every", "layout", "light"}
    if unknown:
        raise Wrong(f"unknown field: {sorted(unknown)[0]}")
    if new["day"] not in DAYS or new["show"] not in SHOWS:
        raise Wrong("choose a day and what to show")
    if not isinstance(new["start"], str) or not TIME.fullmatch(new["start"]):
        raise Wrong("Enter a start time, like 07:30.")
    if not isinstance(new["name"], str) or not new["name"].strip() or len(new["name"]) > 40:
        raise Wrong("Give the moment a name of at most 40 characters.")
    if isinstance(new["every"], bool) or not isinstance(new["every"], int) or not (new["every"] == 0 or 5 <= new["every"] <= 1440):
        raise Wrong("A picture stays for at least 5 minutes and at most a day.")
    if new["layout"] != (old or {}).get("layout", "") and new["layout"] not in ("", *collage.layouts()):
        raise Wrong("This layout cannot be used.")
    try:
        new["light"] = light.checked(new["light"])
    except ValueError as error:
        raise Wrong(str(error)) from None
    if any(not isinstance(new[key], list) for key in ("tags", "cards")) or not isinstance(new["displays"], (list, type(None))):
        raise Wrong("tags, cards and displays are lists")
    if any(isinstance(item, bool) or not isinstance(item, int) for key in ("cards", "displays") for item in new[key] or []):
        raise Wrong("cards and displays are numbers")
    if any(m["id"] != number and (m["day"], m["start"]) == (new["day"], new["start"])
           and (not m["displays"] or not new["displays"] or set(m["displays"]) & set(new["displays"]))
           for m in moments()):
        raise Wrong(f"Another moment already starts at {new['start']}.")
    row = (new["day"], new["start"], new["name"].strip(), new["show"],
           json.dumps([library.tag_name(tag) for tag in new["tags"]]), json.dumps(new["cards"]),
           json.dumps(new["displays"]) if new["displays"] else None, int(bool(new["before_weekday"])), new["every"], new["layout"],
           json.dumps(new["light"]))
    with db.connect() as c:
        if number is None:
            return c.execute("INSERT INTO moments (day,start,name,show,tags,cards,displays,before_weekday,every,layout,light) "
                             "VALUES (?,?,?,?,?,?,?,?,?,?,?)", row).lastrowid
        c.execute("UPDATE moments SET day=?,start=?,name=?,show=?,tags=?,cards=?,displays=?,before_weekday=?,every=?,layout=?,light=? WHERE id=?",
                  (*row, number))
        return number


def remove_moment(number: int) -> None:
    with db.connect() as c:
        c.execute("DELETE FROM moments WHERE id=?", (number,))


def reset_moments(cards: list[int] = ()) -> None:
    """Back to the shipped days; `cards` are shown in the moments that carry information."""
    rows = [(day, start, name, show, json.dumps(tags), json.dumps(list(cards) if show == "art_info" else []))
            for day, moments_of_day in SHIPPED_MOMENTS.items() for start, name, show, tags in moments_of_day]
    with db.connect() as c:  # all or nothing
        c.execute("DELETE FROM moments")
        c.executemany("INSERT INTO moments (day,start,name,show,tags,cards) VALUES (?,?,?,?,?,?)", rows)


def _of_day(day: date, display: int, every: list[dict], special: dict) -> list[dict]:
    kind, tomorrow = day_of(day, special), day_of(day + timedelta(days=1), special)
    return [m for m in every if m["day"] == kind and (not m["displays"] or display in m["displays"])
            and (not m["before_weekday"] or tomorrow == "weekday")]


def day_plan(day: date, display: int, every: list[dict] | None = None, special: dict | None = None) -> list[Now]:
    """The moments that start on `day`, each with its end."""
    every, special = moments() if every is None else every, special_days() if special is None else special
    starts = [(datetime.fromisoformat(f"{day} {m['start']}"), m) for m in _of_day(day, display, every, special)]
    end = None
    for ahead in range(1, 9):  # the last moment runs into the next day that has one
        later = _of_day(day + timedelta(days=ahead), display, every, special)
        if later:
            end = datetime.fromisoformat(f"{day + timedelta(days=ahead)} {later[0]['start']}")
            break
    ends = [start for start, _ in starts[1:]] + [end or datetime.combine(day + timedelta(days=1), datetime.min.time())]
    return [Now(m, day, start, stop) for (start, m), stop in zip(starts, ends)]


def at(when: datetime, display: int) -> Now | None:
    """The moment running at `when` (local time); before the first one of a day it is the last one before it."""
    every, special = moments(), special_days()
    for back in range(9):
        started = [now for now in day_plan(when.date() - timedelta(days=back), display, every, special)
                   if now.start <= when]
        if started:
            return started[-1].part(when)
    return None


# --- the rules ---------------------------------------------------------------------------------------------------

def easter(year: int) -> date:
    """Western Easter Sunday (Gauss, as given by Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    n = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * n) // 451
    month, day = divmod(h + n - 7 * m + 114, 31)
    return date(year, month, day + 1)


def rules() -> list[dict]:
    """Every rule in its order of importance. `changed` marks a shipped rule that differs from its default."""
    with db.connect() as c:
        saved = {row["id"]: (bool(row["enabled"]), json.loads(row["value"])) for row in c.execute("SELECT * FROM rules")}
    out = []
    for number, shipped in SHIPPED_RULES.items():
        enabled, value = saved.pop(number, (True, shipped))
        out.append({"id": number, "shipped": True, "enabled": enabled, "changed": not enabled or value != shipped} | value)
    out += [{"id": number, "shipped": False, "enabled": enabled, "changed": False} | value
            for number, (enabled, value) in saved.items()]
    return sorted(out, key=lambda rule: GROUPS.index(rule["group"]))


def put_rule(number: str | None, value: dict) -> str:
    """Save a rule: either `from` and `to`, or a `fact` and what it `is`; and the `tags` to show."""
    old = next((rule for rule in rules() if rule["id"] == number), None)
    if number and old is None:
        raise Wrong("This rule no longer exists.")
    new = {key: item for key, item in ((old or {}) | value).items() if key not in ("id", "shipped", "changed")}
    enabled = new.pop("enabled", True)
    if new.get("fact"):
        new = {key: new.get(key) for key in ("group", "fact", "is", "tags")}
        new["group"] = new["group"] or "fact"
        if not all(isinstance(new[key], (str, type(None))) for key in ("fact", "is")):
            raise Wrong("a fact is a word")
    elif "easter" in new:
        new = {key: new.get(key) for key in ("group", "easter", "tags")}
        if not (isinstance(new["easter"], list) and len(new["easter"]) == 2 and all(type(day) is int for day in new["easter"])):
            raise Wrong("easter is two numbers of days")
    else:
        new = {key: new.get(key) for key in ("group", "from", "to", "tags")}
        new["group"] = new["group"] or "dates"
        if not all(isinstance(new[key], str) and library.MONTH_DAY.fullmatch(new[key]) for key in ("from", "to")):
            raise Wrong("Choose the first and the last day.")
    if new["group"] not in GROUPS:
        raise Wrong("unknown group")
    if not isinstance(new["tags"], list) or not new["tags"]:
        raise Wrong("Choose at least one tag to show.")
    new["tags"] = [library.tag_name(tag) for tag in new["tags"]]
    with db.connect() as c:
        if number is None:
            taken = {row["id"] for row in c.execute("SELECT id FROM rules")}
            number = next(f"own-{n}" for n in range(1, 10_000) if f"own-{n}" not in taken)
        c.execute("INSERT INTO rules VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled, "
                  "value=excluded.value", (number, int(bool(enabled)), json.dumps(new, ensure_ascii=False)))
    return number


def reset_rule(number: str) -> None:
    """A shipped rule goes back to its default; one of your own is removed."""
    with db.connect() as c:
        c.execute("DELETE FROM rules WHERE id=?", (number,))


def applies(rule: dict, day: date, facts: dict) -> bool:
    if not rule["enabled"]:
        return False
    if rule.get("fact"):
        found = facts.get(rule["fact"])
        return bool(found) if not rule["is"] else rule["is"] in (found if isinstance(found, list) else [found])
    if "easter" in rule:
        first, last = rule["easter"]
        return first <= (day - easter(day.year)).days <= last
    return library.in_dates({"starts": rule["from"], "ends": rule["to"]}, day)


# --- custom rules ------------------------------------------------------------------------------------------------

def custom_rules() -> list[dict]:
    """The rules made with a rule add-on, each with its sentence. `error` says why one is not used."""
    known, out = kit.add_ons("rule"), []
    for saved in db.setting("custom_rules", []):
        found, words, error = known.get(saved["rule"]), "", None
        if found is None:
            error = "The rule's file is missing."
        else:
            try:
                settings = kit.checked(found.settings, saved["settings"])
                words = _sentence(found, settings)
            except kit.NeedsSetup as problem:
                error = str(problem)
        out.append(saved | {"name": found.name if found else saved["rule"], "sentence": words, "error": error})
    return out


def _sentence(found: kit.AddOn, settings: dict) -> str:
    try:
        return str(found.describe(settings)) if found.describe else found.about
    except Exception as error:  # noqa: BLE001 - the rule itself may still work
        log.warning("rule %s has no sentence: %s", found.id, type(error).__name__)
        return found.about


def put_custom_rule(value: dict, number: int | None = None) -> int:
    """Save a new custom rule: {"rule": "custom", "settings": {...}}; or change one."""
    with _custom:
        saved = db.setting("custom_rules", [])
        old = next((one for one in saved if one["id"] == number), None)
        if number is not None and old is None:
            raise Wrong("This rule no longer exists.")
        new = old or {"id": max([one["id"] for one in saved], default=0) + 1, "rule": str(value.get("rule")),
                      "enabled": True, "settings": {}}
        if "enabled" in value:
            if not isinstance(value["enabled"], bool):
                raise Wrong("a rule is on or off")
            new = new | {"enabled": value["enabled"]}
        if old is None or "settings" in value:
            found, settings = kit.add_ons("rule").get(new["rule"]), value.get("settings", {})
            if found is None:
                raise Wrong("This kind of rule is not installed.")
            if not isinstance(settings, dict) or set(settings) - {item.key for item in found.settings}:
                raise Wrong("unknown setting")
            new = new | {"settings": kit.checked(found.settings, new["settings"] | settings)}
        db.put_setting("custom_rules", [new if one["id"] == new["id"] else one for one in saved] + ([] if old else [new]))
        return new["id"]


def remove_custom_rule(number: int) -> None:
    with _custom:
        db.put_setting("custom_rules", [one for one in db.setting("custom_rules", []) if one["id"] != number])


def limits() -> list:
    """The custom rules in use, each as a function of the moment and the pictures."""
    known, out = kit.add_ons("rule"), []
    for saved in db.setting("custom_rules", []):
        found = known.get(saved["rule"])
        if found is None or not saved["enabled"]:
            continue
        try:
            settings = kit.checked(found.settings, saved["settings"])
        except kit.NeedsSetup:
            continue
        out.append(lambda moment, pictures, make=found.make, settings=settings: make(settings, moment, pictures))
    return out


def _limited(moment: dict, pictures: list[dict], rules_in_use) -> list[dict]:
    """What the custom rules leave. One that would leave nothing, or fails, is passed over, so the wall never goes empty."""
    for limit in rules_in_use:
        try:
            kept = {picture["id"] for picture in limit(moment, pictures)}
        except Exception as error:  # noqa: BLE001 - an add-on's mistake never stops the wall
            log.warning("a custom rule failed: %s", type(error).__name__)
            continue
        pictures = [picture for picture in pictures if picture["id"] in kept] or pictures
    return pictures


def _obeyed(moment: dict, pictures: list[dict], limit) -> bool:
    """False for a custom rule that had to be passed over. One picture may hang then, but not a wall full of them."""
    try:
        return {p["id"] for p in limit(moment, pictures)} == {p["id"] for p in pictures}
    except Exception:  # noqa: BLE001 - named in the log by _limited
        return False


# --- the choice --------------------------------------------------------------------------------------------------

def _special(picture: dict, day: date) -> bool:
    starts, ends = picture["starts"] or picture["ends"], picture["ends"] or picture["starts"]
    if not starts or not library.in_dates(picture, day):
        return False
    first, last = (date.fromisoformat(f"2024-{text}") for text in (starts, ends))  # a leap year has every day
    return (last - first).days % 366 < 14


def choose(now: Now, display: dict, pictures: list[dict], *, facts: dict, every_rule: list[dict], south: bool = False,
           shown: dict[int, float] | None = None, limits=()) -> Choice:
    """The picture for this moment on this display. `shown` replaces the pictures' own last-shown times in a preview;
    `limits` are the custom rules in use. Only main tags choose a picture; every tag can keep it for its season.
    A collage has one tag: of the rule, else one of the moment's, else a subject of its first picture. When too few pictures
    share it, one picture hangs alone, and then the custom rules for art alone count as well."""
    wanted = set(now.moment["tags"])
    allowed = [p for p in pictures if not p["never"] and library.in_dates(p, now.day)
               and (display["shows_private"] or not p["private"])]
    allowed = _limited(now.moment, allowed, limits)
    active = [rule for rule in every_rule if applies(rule, now.day, facts)]
    named = wanted.union(*(rule["tags"] for rule in active))
    waits_for = {"season": {*library.SHIPPED["season"].split()} - {library.season(now.day, south)},
                 "occasion": {*library.SHIPPED["occasion"].split()}}
    this_season = library.season(now.day, south)

    def in_time(picture: dict) -> bool:
        own, asked = set(picture["tags"]), named & library.main_tags(picture)  # being asked for ends the wait
        if own & waits_for["occasion"] and not asked & waits_for["occasion"]:
            return False
        return this_season in own or not own & waits_for["season"] or bool(asked & waits_for["season"])

    def again(rule: dict, picture: dict) -> bool:
        """An occasion that lasts for days shows each picture once a day, so two Christmas pictures do not own the wall."""
        last = shown.get(picture["id"], 0) if shown is not None else picture["shown_at"] or 0
        morning = datetime.combine(now.day, datetime.min.time()).timestamp()
        return bool(rule.get("from") or rule.get("easter")) and morning <= last < now.start.timestamp()

    fitting = [p for p in allowed if in_time(p)]
    steps = [({"kind": "special_day"}, [""], [[p for p in allowed if _special(p, now.day)]])]
    for rule in active:
        matching = [p for p in fitting if set(rule["tags"]) & library.main_tags(p) and not again(rule, p)]
        both = [p for p in matching if wanted & library.main_tags(p)]
        steps.append(({"kind": "rule", "rule": rule["id"]}, rule["tags"], [both, matching]))
    if wanted:
        steps.append(({"kind": "moment"}, wanted, [[p for p in fitting if wanted & library.main_tags(p)]]))
    steps += [({"kind": "any"}, [""], [fitting]), ({"kind": "any"}, [""], [allowed])]
    seed = f"{now.key}|{display['id']}"
    many = now.moment["show"] == "collage" and all(_obeyed(now.moment, allowed, limit) for limit in limits)
    alone = {p["id"] for p in _limited(now.moment | {"show": "art"}, allowed, limits)} if now.moment["show"] == "collage" else None
    for why, tags, pools in steps:
        if many and pools[-1] is not allowed:  # the last step hangs a picture out of its season; one is enough
            for tag in random.Random(seed).sample(sorted(tags), len(tags)):  # another one each time
                having = [p for p in pools[-1] if not tag or tag in library.main_tags(p)]
                for first in _firsts(having, seed, shown) if having else []:
                    made = collage.make(first, having, seed, _last(shown), now.moment["layout"], tag)
                    if made:
                        return Choice(first, why, made[0], tuple(made[1]), made[2])
        for found in pools:
            one = found if alone is None else [p for p in found if p["id"] in alone]
            if one:
                return Choice(_fresh(one, seed, shown), why)
    return Choice(None, {"kind": "no_pictures"})


def _last(shown: dict[int, float] | None):
    return (lambda p: shown.get(p["id"], 0)) if shown is not None else (lambda p: p["shown_at"] or 0)


def _fresh(found: list[dict], seed: str, shown: dict[int, float] | None) -> dict:
    """One of those not seen for the longest time; the same answer each time for the same moment and display."""
    last = _last(shown)
    order = sorted(found, key=lambda p: (last(p), p["id"]))
    never = [p for p in order if not last(p)]
    return random.Random(seed).choice(never or order[:max(1, len(order) // 3)])


def _firsts(found: list[dict], seed: str, shown: dict[int, float] | None) -> list[dict]:
    """The pictures to build a collage around, one after the other, until one has company."""
    first = _fresh(found, seed, shown)
    others = sorted((p for p in found if p is not first), key=lambda p: p["id"])
    random.Random(seed).shuffle(others)
    return [first, *sorted(others, key=_last(shown))][:TRIES]


def week(display: dict, first: datetime, *, facts: dict, days: int = 7) -> list[dict]:
    """What hangs now and would hang in the coming days. Today's facts, such as the weather, count for today only."""
    every, special, pictures, every_rule = moments(), special_days(), library.find(), rules()
    south, shown = db.setting("southern", False), {p["id"]: p["shown_at"] or 0 for p in pictures}
    custom = limits()
    out = []
    for ahead in range(days):
        day = first.date() + timedelta(days=ahead)
        rows = []
        for now in day_plan(day, display["id"], every, special):
            if now.end <= first:
                continue
            choice, hangs = Choice(None), display.get("now") or {}
            if now.start <= first and hangs.get("picture") in shown:
                by_id = {p["id"]: p for p in pictures}
                choice = Choice(by_id[hangs["picture"]], hangs.get("why"),
                                pictures=[by_id[n] for n in hangs.get("pictures") or [] if n in by_id], tag=hangs.get("tag", ""))
            elif now.moment["show"] in ART:
                choice = choose(now, display, pictures, facts=facts if not ahead else {}, every_rule=every_rule,
                                south=south, shown=shown, limits=custom)
                for picture in choice.pictures or filter(None, [choice.picture]):
                    shown[picture["id"]] = now.start.timestamp()
            rows.append({"moment": now.moment["id"], "name": now.moment["name"], "show": now.moment["show"], "every": now.moment["every"],
                         "start": now.start.isoformat(), "end": now.end.isoformat(), "why": choice.why,
                         "picture": choice.picture["id"] if choice.picture else None,
                         "pictures": [picture["id"] for picture in choice.pictures or []], "tag": choice.tag})  # of a collage
        out.append({"date": day.isoformat(), "day": day_of(day, special),
                    "name": special.get(day.isoformat(), {}).get("name", ""), "moments": rows})
    return out
