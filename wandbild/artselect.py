"""The art selection at work (#22, slice 3): what a day and a slot ask for, and the seven-day check.

`decide` turns the stored rules, exceptions and pins into one answer for a display, a day and a slot: a pinned card, or
the words of the first matching rule, and the tags that never show. The composer asks it before it picks; `check` asks
it for each coming day. The resolver (`selection.py`) is pure; this module reads the store."""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from pathlib import Path

from . import artrules, calendars, people, playlist, selection, store, vault

NONE_LEFT = {
    "no_picture": "no picture has the tag",
    "not_family_friendly": "no picture with the tag is Family friendly: Yes",
    "not_a_poster": "no picture with the tag is a whole poster",
    "never_show": "every picture with the tag is on the never-show list",
    "kind_limit": "no picture with the tag is of a kind this display shows",
}


def born_on(text: object, day: date) -> bool:
    """Whether a birthday (YYYY-MM-DD text) falls on that month and day; a 29 February birthday counts on 28 February in a year without one."""
    try:
        born = date.fromisoformat(text)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return (born.month, born.day) == (day.month, day.day) or (
        (born.month, born.day) == (2, 29) and (day.month, day.day) == (2, 28) and not calendar.isleap(day.year))


def facts(day: date, weather: str | None = None, path: Path | None = None, birthdays: bool = True, entries: bool = False) -> dict:
    """What the weather and birthday conditions read for a day: `weather` is the word the caller passes (today's, from the
    weather data; None for any other day) and `birthday` is whether a person of the People list has their birthday on that
    month and day (a 29 February birthday counts on 28 February in a year without one). `birthdays` False skips reading People."""
    return {"weather": weather, "birthday": birthdays and any(born_on(person.get("birthday"), day) for person in people.listing(path)),
            "entries": calendars.entries(day) if entries else frozenset()}


def decide(display_id: int | None, day: date, slot: str, day_type: str, path: Path | None = None,
           weather: str | None = None) -> dict:
    """`{rule, words, never, pin, later}` for one day and slot. `rule` is the first matching rule (or None: the screen's own
    word holds); `words` are its words; `never` is the tags and cards the rule and the exceptions that match hide;
    `pin` is the card id of a pin for the day (a pin for the slot before one for the whole day), or None; `later` names
    the later rules that also match."""
    found = artrules.get(display_id, path)
    asked = [item.get("when") for item in [*(found["rules"] or []), *(found["never"] or [])] if isinstance(item, dict)]
    known = facts(day, weather, path, birthdays=any(isinstance(when, dict) and "birthday" in when for when in asked),
                  entries=any(isinstance(when, dict) and "entry" in when for when in asked))
    context = {"today": day, "display_id": display_id, "facts": known}
    chosen = selection.resolve(found["rules"], day, slot, day_type, context)
    never = list(chosen["never"]) if chosen else []
    for exception in found["never"]:
        if isinstance(exception, dict) and exception.get("on", True) and selection.matches(exception, day, slot, day_type, known):
            never += [word for word in exception.get("never") or [] if isinstance(word, str)]
    later = []
    if chosen:
        rules = found["rules"]
        after = rules.index(chosen["rule"]) + 1 if chosen["rule"] in rules else len(rules)
        later = [rule["name"] for rule in rules[after:]
                 if isinstance(rule, dict) and rule.get("on", True) and selection.matches(rule, day, slot, day_type, known)]
    return {"rule": chosen["rule"] if chosen else None, "words": chosen["words"] if chosen else [],
            "never": list(dict.fromkeys(never)), "pin": _pin(day, slot, path), "later": later}


def _pin(day: date, slot: str, path: Path | None) -> str | None:
    covering = [pin for pin in artrules.pins(path) if pin["from"] <= day.isoformat() <= pin["to"]
                and pin.get("slot") in (None, slot)]
    covering.sort(key=lambda pin: (pin.get("slot") is None, [-ord(c) for c in pin["from"]], pin["id"]))  # slot first, then the latest start
    return covering[0]["card_id"] if covering else None


def _none_left(words: list[str], rows: dict, never: list[str], day: date, kinds: list[str] | None = None) -> str:
    whole = [row for row in rows.values() if not row["retired_at"] and vault._whole(row["card"])]
    tagged = [row for row in whole if set(words) & set(row["card"]["words"])]
    if not tagged:
        return "no_picture"
    friendly = [row for row in tagged if row["card"]["family"] == "ok"]
    if not friendly:
        return "not_family_friendly"
    whole_screen = [row for row in friendly if "f" in set(row["card"]["places"])]
    if not whole_screen:
        return "not_a_poster"
    if kinds is not None and not [row for row in whole_screen if row["card"].get("kind") in kinds]:
        return "kind_limit"  # the display's allowed kinds (#415) leave nothing; the client has no sentence for it yet
    return "never_show"


def _slots_of(body: dict, on: date, lookup) -> list[dict]:
    """The art slots of a day (a slot whose screen has a template with art, so a word; a plug-in's own area has none), in time order."""
    return [entry for entry in playlist.day(body, on, lookup) if entry.get("template") and entry.get("word") and entry.get("kind") == "screen"]


def _slot_of(body: dict, on: date, lookup) -> dict | None:
    """The art slot that is on longest that day, or None for a day with none."""
    slots = _slots_of(body, on, lookup)
    if not slots:
        return None
    return max(slots, key=lambda e: (datetime.fromisoformat(e["end"]) - datetime.fromisoformat(e["start"]), e["start"]))


def _fit(chosen: dict, entry: dict, rows: dict, on: date, kinds: list[str] | None) -> tuple[dict, list, list, bool]:
    """`(fitting, words, asked, fallback)` of one day: the pictures the rule's words leave, else the screen's own word's."""
    own = [entry["word"]] if entry.get("word") else []
    words = asked = chosen["words"] or own  # `asked`: what the rule wants, named when nothing is left
    fitting = vault.fitting_cards(words, "f", rows, chosen["never"], on, kinds) if words else {}
    fallback = False
    if not fitting and chosen["words"] and own:  # the renderer then tries the screen's own word
        fitting, words, fallback = vault.fitting_cards(own, "f", rows, chosen["never"], on, kinds), own, True
    return fitting, words, asked, fallback


def next_for(card_id: str, body: dict, display_id: int | None, start: date, days: int, lookup, path: Path | None = None) -> dict | None:
    """The first of the coming `days` on which the card is pinned or is among the pictures a slot's rule leaves, as
    `{date, slot, rule, pinned}` (every art slot of the day is asked; `rule` is `{id, name}` when that rule's own words
    hold the card, None for a pin or when the screen's own word holds), else None. Which of several fitting pictures is
    drawn is not decided here: this is the first day the card is a candidate."""
    rows = store.vault_cards(path)
    kinds = store.display_kinds(display_id, path)
    for offset in range(days):
        on = start + timedelta(days=offset)
        for entry in _slots_of(body, on, lookup):
            chosen = decide(display_id, on, entry["slot"], entry["day_type"], path)
            rule = chosen["rule"]
            found = {"date": on.isoformat(), "slot": entry["slot"], "rule": None}
            if chosen["pin"] == card_id:
                return {**found, "pinned": True}
            if chosen["pin"]:
                continue  # another picture is pinned for this slot
            fitting, _, _, fallback = _fit(chosen, entry, rows, on, kinds)
            if card_id in fitting:
                if rule and not fallback:
                    found["rule"] = {"id": rule["id"], "name": rule["name"]}
                return {**found, "pinned": False}
    return None


def check(body: dict, display_id: int | None, start: date, days: int, lookup, path: Path | None = None) -> list[dict]:
    """For each day from `start`: the art slot that is on longest (a slot whose screen has a template), the rule that
    picks for it (None: the screen's own word), the rules that also match but come later, how many pictures fit, and,
    when none is left, why. A day with no art slot says so."""
    rows = store.vault_cards(path)
    kinds = store.display_kinds(display_id, path)  # the display's allowed kinds (#415); None: no limit
    out = []
    for offset in range(days):
        on = start + timedelta(days=offset)
        entry = _slot_of(body, on, lookup)
        if entry is None:
            out.append({"date": on.isoformat(), "slot": None, "rule": None, "word": None, "later": [], "pictures": 0,
                        "pinned": None, "none_left": None})
            continue
        chosen = decide(display_id, on, entry["slot"], entry["day_type"], path)
        fitting, _, asked, fallback = _fit(chosen, entry, rows, on, kinds)
        rule = chosen["rule"]
        out.append({"date": on.isoformat(), "slot": entry["slot"], "day_type": entry["day_type"],
                    "rule": {"id": rule["id"], "name": rule["name"]} if rule else None,
                    "word": entry.get("word") if (not chosen["words"] or fallback) else None, "later": chosen["later"],
                    "pictures": len(fitting),
                    "pinned": chosen["pin"],
                    "none_left": None if fitting or chosen["pin"] else {"reason": _none_left(asked, rows, chosen["never"], on, kinds) if asked else "no_picture",
                                                                       "words": asked}})
    return out
