"""What the art selection keeps: rules, exceptions and pins, and what is refused (#22, slice 2).

The house's own are in the `art` row (`rules` column, one JSON object `{"rules": [...], "never": [...], "pins": [...]}`);
a display's own rules and exceptions are in `tvs.art_rules` (`{"rules": [...], "never": [...]}`), null meaning the
house's. Pins are the house's, for every display. A rule is the object `selection.resolve` reads; an exception ("never
show") has the same shape with `never` and no `words`. Everything here is checked before it is stored, because the
resolver treats a bad item as "never matches" and a typo must be told to the admin, not hidden.
"""
from __future__ import annotations

import json
import re
import secrets
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from . import daytype, selection, store

MAX_ITEMS = 200  # rules, exceptions and pins each
ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
ITEM_KEYS = {"id", "name", "on", "order", "when", "words", "never"}
PIN_KEYS = {"card_id", "from", "to", "slot"}


class RulesError(ValueError):
    """Something cannot be kept; the message names the field. `status` is 422, or 404 for a thing that is not there."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _text(value, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or not value.isprintable():
        raise RulesError(f"{name}: a short line of text, 1 to {limit} characters")
    return value.strip()


FULL_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
YEARLY_DAY = re.compile(r"\d{2}-\d{2}")


def _day(value, name: str) -> str:
    try:
        if not isinstance(value, str) or not FULL_DAY.fullmatch(value):
            raise ValueError
        date.fromisoformat(value)
    except ValueError:
        raise RulesError(f"{name}: a date like 2026-12-24") from None
    return value


def check_when(when, name: str = "when") -> dict:
    """The conditions as stored: unknown keys, bad dates, an unknown day type or season and a slot without its day type
    are refused; an empty value is left out (no condition)."""
    if when is None:
        return {}
    if not isinstance(when, dict):
        raise RulesError(f"{name}: an object")
    unknown = sorted(repr(key) for key in when if key not in selection.KEYS)
    if unknown:
        raise RulesError(f"{name}: unknown condition {', '.join(unknown)}")
    kept = {key: value for key, value in when.items() if value not in (None, "")}
    for key in ("from", "to"):
        if key in kept:
            if not isinstance(kept[key], str) or not (FULL_DAY.fullmatch(kept[key]) or YEARLY_DAY.fullmatch(kept[key])):
                raise RulesError(f"{name}.{key}: a date like 2026-12-24 or 12-24")
            try:
                selection._bound(kept[key])
            except ValueError:
                raise RulesError(f"{name}.{key}: a date like 2026-12-24 or 12-24") from None
    if "from" in kept and "to" in kept:
        low, high = selection._bound(kept["from"]), selection._bound(kept["to"])
        if isinstance(low, date) != isinstance(high, date):
            raise RulesError(f"{name}: from and to are both dates or both a month and day")
        if isinstance(low, date) and low > high:
            raise RulesError(f"{name}: from is after to")
    if "day_type" in kept and kept["day_type"] not in daytype.HOUSE_TYPES:
        raise RulesError(f"{name}.day_type is one of {', '.join(daytype.HOUSE_TYPES)}")
    if "season" in kept and kept["season"] not in selection.SEASONS:
        raise RulesError(f"{name}.season is one of {', '.join(selection.SEASONS)}")
    if "weather" in kept and kept["weather"] not in selection.WEATHER:
        raise RulesError(f"{name}.weather is one of {', '.join(selection.WEATHER)}")
    if "birthday" in kept:
        if kept["birthday"] is not True:
            raise RulesError(f"{name}.birthday is true (a person has a birthday that day) or left out")
    if "entry" in kept:
        kept["entry"] = " ".join(_text(kept["entry"], f"{name}.entry", 100).split())
    if "slot" in kept:
        kept["slot"] = _text(kept["slot"], f"{name}.slot", 40)
        if "day_type" not in kept:
            raise RulesError(f"{name}: a slot goes with its day type")
    return kept


def _names(value, name: str, allowed: set, what: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(word, str) for word in value):
        raise RulesError(f"{name}: a list of {what}")
    unknown = [word for word in value if word not in allowed]
    if unknown:
        raise RulesError(f"{name}: not a {what[:-1]} of this house: {', '.join(repr(word) for word in unknown[:5])}")
    return list(dict.fromkeys(value))


def check_item(item, position: int, exception: bool, tags: set, cards: set, seen: set) -> dict:
    where = f"{'never' if exception else 'rules'}[{position}]"
    if not isinstance(item, dict):
        raise RulesError(f"{where}: an object")
    unknown = sorted(repr(key) for key in item if key not in ITEM_KEYS)
    if unknown:
        raise RulesError(f"{where}: unknown field {', '.join(unknown)}")
    given = item.get("id")
    if given is None:
        given = secrets.token_hex(4)
    if not isinstance(given, str) or not ID.fullmatch(given):
        raise RulesError(f"{where}.id: 1 to 40 letters, digits, - or _")
    if given in seen:
        raise RulesError(f"{where}.id: {given!r} is used twice")
    seen.add(given)
    on = item.get("on", True)
    if not isinstance(on, bool):
        raise RulesError(f"{where}.on: true or false")
    if "order" in item and (isinstance(item["order"], bool) or not isinstance(item["order"], int)):
        raise RulesError(f"{where}.order: a whole number (the list's order holds)")
    if exception and "words" in item:
        raise RulesError(f"{where}: an exception names what never shows and has no words")
    words = [] if exception else _names(item.get("words", []), f"{where}.words", tags, "tags")
    never = _names(item.get("never", []), f"{where}.never", tags | cards, "tags or cards")
    if exception and not never:
        raise RulesError(f"{where}: an exception names what never shows")
    if not exception and not (words or never):
        raise RulesError(f"{where}: words to show, or tags that never show")
    kept = {"id": given, "name": _text(item.get("name"), f"{where}.name", 100), "on": on, "order": position,
            "when": check_when(item.get("when"), f"{where}.when"), "never": never}
    if not exception:
        kept["words"] = words
    return kept


def check_lists(rules, never, connection) -> dict:
    """`{rules, never}` checked, with `order` set to the position in the list. Words and tags come from the word list;
    a card id in `never` must be in the vault. Read through the caller's connection, inside its write transaction, so
    a tag renamed or removed meanwhile is seen."""
    for name, items in (("rules", rules), ("never", never)):
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise RulesError(f"{name}: a list of at most {MAX_ITEMS}")
    tags = {row[0] for row in connection.execute("SELECT name FROM tags")}
    cards = {row[0] for row in connection.execute("SELECT card_id FROM vault_cards")}
    seen: set = set()
    return {"rules": [check_item(item, index, False, tags, cards, seen) for index, item in enumerate(rules)],
            "never": [check_item(item, index, True, tags, cards, seen) for index, item in enumerate(never)]}


def _load(text) -> dict:
    try:
        found = json.loads(text)
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise RulesError("the stored rules cannot be read", 503)
    return found


def _house(connection) -> dict:
    row = connection.execute("SELECT rules FROM art WHERE id = 1").fetchone()
    found = _load(row[0]) if row else {}
    return {"rules": found.get("rules", []), "never": found.get("never", []), "pins": found.get("pins", [])}


def _save(connection, body: dict) -> None:
    stamp = datetime.now(timezone.utc).isoformat()
    connection.execute(
        """INSERT INTO art(id, rules, settings, updated_at) VALUES (1, ?, '{}', ?)
           ON CONFLICT(id) DO UPDATE SET rules = excluded.rules, updated_at = excluded.updated_at""",
        (json.dumps(body, sort_keys=True), stamp))


def _display(connection, display: int) -> str | None:
    row = connection.execute("SELECT art_rules FROM tvs WHERE id = ? AND retired_at IS NULL", (display,)).fetchone()
    if row is None:
        raise RulesError("no such display", 404)
    return row[0]


def get(display: int | None = None, path: Path | None = None) -> dict:
    """`{rules, never, own}`: a display's own when it has them, else the house's; `own` says which."""
    with closing(store.connect(path)) as connection:
        own = _display(connection, display) if display is not None else None
        found = _load(own) if own else _house(connection)
    return {"rules": found.get("rules", []), "never": found.get("never", []), "own": bool(own)}


def put(rules, never, display: int | None = None, path: Path | None = None) -> dict:
    """Replace the list (the house's, or one display's own). The order of the lists is the order that holds."""
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            kept = check_lists(rules, never, connection)
            if display is None:
                _save(connection, {**_house(connection), **kept})
            else:
                _display(connection, display)
                connection.execute("UPDATE tvs SET art_rules = ? WHERE id = ?", (json.dumps(kept, sort_keys=True), display))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return get(display, path)


def share(display: int, path: Path | None = None) -> dict:
    """The display uses the house's rules again."""
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            _display(connection, display)
            connection.execute("UPDATE tvs SET art_rules = NULL WHERE id = ?", (display,))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return get(display, path)


# --- Pins -------------------------------------------------------------------------------------------------------

def pins(path: Path | None = None) -> list[dict]:
    with closing(store.connect(path)) as connection:
        found = _house(connection)["pins"]
        live = {row[0] for row in connection.execute("SELECT card_id FROM vault_cards WHERE retired_at IS NULL")}
    # a pin whose picture was retired since is not listed (it never shows); it stays stored in case the picture comes back
    return sorted((pin for pin in found if pin.get("card_id") in live), key=lambda pin: (pin["from"], pin["id"]))


def add_pin(body, path: Path | None = None) -> dict:
    """A card for a day, a range (`from` to `to`, both included) or one slot of it, in front of every rule. The card
    must be in the vault and not retired."""
    return add_pin_once(body, path, reuse=False)[0]


def add_pin_once(body, path: Path | None = None, reuse: bool = True) -> tuple[dict, bool]:
    """`(pin, created)`: like `add_pin`, but with `reuse` a pin for the same card, days and slot that is already stored
    is answered as it is and no second one is made (a retry after a lost answer must not pin twice)."""
    if not isinstance(body, dict):
        raise RulesError("a pin is an object")
    unknown = sorted(repr(key) for key in body if key not in PIN_KEYS)
    if unknown:
        raise RulesError(f"unknown field {', '.join(unknown)}")
    start = _day(body.get("from"), "from")
    end = _day(start if body.get("to") is None else body["to"], "to")
    if end < start:
        raise RulesError("from is after to")
    slot = body.get("slot")
    slot = None if slot in (None, "") else _text(slot, "slot", 40)
    card_id = body.get("card_id")
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT retired_at FROM vault_cards WHERE card_id = ?", (str(card_id),)).fetchone() \
                if isinstance(card_id, str) else None
            if row is None or row[0]:
                raise RulesError(f"card_id: not a picture in the vault ({card_id!r})")
            house = _house(connection)
            if reuse:
                same = next((pin for pin in house["pins"] if isinstance(pin, dict) and pin.get("card_id") == card_id
                             and pin.get("from") == start and pin.get("to") == end and pin.get("slot") == slot), None)
                if same:
                    connection.rollback()
                    return same, False
            if len(house["pins"]) >= MAX_ITEMS:
                raise RulesError(f"at most {MAX_ITEMS} pins")
            used = {pin.get("id") for pin in house["pins"]}
            made = secrets.token_hex(4)
            while made in used:
                made = secrets.token_hex(4)
            pin = {"id": made, "card_id": card_id, "from": start, "to": end, "slot": slot}
            house["pins"].append(pin)
            _save(connection, house)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return pin, True


def remove_pin(pin_id: str, path: Path | None = None) -> None:
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            house = _house(connection)
            left = [pin for pin in house["pins"] if pin["id"] != pin_id]
            if len(left) == len(house["pins"]):
                raise RulesError("no such pin", 404)
            _save(connection, {**house, "pins": left})
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


# --- A tag changes: the rules that name it follow ---------------------------------------------------------------

def _tables(connection):
    """Every stored object that holds rules: the house's row and each display's own, as (kind, key, object)."""
    row = connection.execute("SELECT rules FROM art WHERE id = 1").fetchone()
    if row:
        yield "house", None, _load(row[0])
    for tv_id, text in connection.execute("SELECT id, art_rules FROM tvs WHERE art_rules IS NOT NULL").fetchall():
        yield "tv", tv_id, _load(text)


def _items(body: dict):
    for name in ("rules", "never"):
        for item in body.get(name, []):
            if isinstance(item, dict):
                yield item


def uses(connection, tag: str) -> int:
    """How many rules and exceptions (the house's and the displays') name the tag in `words` or `never`."""
    return sum(1 for _, _, body in _tables(connection) for item in _items(body)
               if tag in (item.get("words") or []) or tag in (item.get("never") or []))


def rename(connection, old: str, new: str) -> int:
    """Every rule and exception that names `old` names `new` instead (a word twice is kept once), in the caller's
    transaction; returns how many were changed."""
    changed = 0
    for kind, key, body in list(_tables(connection)):
        touched = False
        for item in _items(body):
            for field in ("words", "never"):
                if old in (item.get(field) or []):
                    item[field] = list(dict.fromkeys(new if word == old else word for word in item[field]))
                    touched = True
                    changed += 1
        if touched:
            text = json.dumps(body, sort_keys=True)
            if kind == "house":
                connection.execute("UPDATE art SET rules = ? WHERE id = 1", (text,))
            else:
                connection.execute("UPDATE tvs SET art_rules = ? WHERE id = ?", (text, key))
    return changed


def entry_titles(path: Path | None = None) -> tuple[str, ...]:
    """The calendar-entry titles the rules and exceptions (the house's and the displays') name, normalised and sorted:
    the list the calendars plug-in keeps entries for. A title no rule names is not on it, so it is never stored."""
    found = set()
    with closing(store.connect(path)) as connection:
        texts = [row[0] for row in connection.execute("SELECT rules FROM art WHERE id = 1").fetchall()]
        texts += [row[0] for row in connection.execute("SELECT art_rules FROM tvs WHERE art_rules IS NOT NULL AND retired_at IS NULL")]
    for text in texts:  # one unreadable row must not hide the others' titles
        try:
            body = _load(text)
            items = [*(body.get("rules") or []), *(body.get("never") or [])]
        except (RulesError, TypeError):
            continue
        for item in items:
            when = item.get("when") if isinstance(item, dict) else None
            title = when.get("entry") if isinstance(when, dict) else None
            if isinstance(title, str) and selection.norm_title(title):
                found.add(selection.norm_title(title))
    return tuple(sorted(found))
