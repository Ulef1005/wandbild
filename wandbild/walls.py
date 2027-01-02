"""The displays in the house: what they are, where they hang, and what each shows now."""
from __future__ import annotations

import json
import math
import secrets as tokens
import time

from . import cards, db, kit, light, look, secrets
from .keeper import Memory
from .tv import Tv


class Wrong(ValueError):
    pass


def _kind(number: str) -> kit.AddOn:
    found = kit.add_ons("display").get(number)
    if found is None:
        raise Wrong("This kind of display is not installed.")
    return found


def every() -> list[dict]:
    with db.connect() as c:
        rows = c.execute("SELECT * FROM displays ORDER BY id").fetchall()
    return [dict(row) | {key: json.loads(row[key]) if row[key] else None for key in ("settings", "look", "memory", "hold", "now", "sensor")}
            | {"shows_private": bool(row["shows_private"]), "enabled": bool(row["enabled"]),
               "secrets": sorted(secrets.names(f"display.{row['id']}."))} for row in rows]


def get(number: int) -> dict:
    found = next((item for item in every() if item["id"] == number), None)
    if found is None:
        raise Wrong("This display no longer exists.")
    return found


def by_token(token: str) -> dict | None:
    return next((item for item in every() if item["token"] and tokens.compare_digest(item["token"].encode(), token.encode())), None)


def _right_type(kind: str, item) -> bool:
    if kind == "number":
        try:
            return not isinstance(item, bool) and isinstance(item, (int, float)) and math.isfinite(item)
        except OverflowError:  # an int too large for a float
            return False
    if kind == "toggle":
        return isinstance(item, bool)
    if kind == "tags":
        return isinstance(item, (list, tuple)) and all(isinstance(one, str) and one for one in item)
    return isinstance(item, str)


def put(value: dict, number: int | None = None) -> int:
    old = get(number) if number is not None else {"kind": value.get("kind"), "name": "", "settings": {}, "look": {},
                                                  "shows_private": True, "enabled": True, "token": None, "sensor": None}
    kind = _kind(old["kind"])
    known = {item.key: item for item in kind.settings}
    types = {key: item.type for key, item in known.items()}
    given = value.get("settings")
    if given is None:
        given = {}
    if not isinstance(given, dict):
        raise Wrong("settings must be an object")
    if set(given) - set(types):
        raise Wrong("unknown setting")
    for key, item in given.items():
        if item is None and known[key].required:
            raise Wrong(f"{known[key].label} is required.")
        if item is not None and not _right_type(types[key], item):
            raise Wrong(f"Setting {key!r} has the wrong type.")
    if any(not isinstance(value.get(key, True), bool) for key in ("shows_private", "enabled")):
        raise Wrong("shows_private and enabled are true or false")
    merged = old["settings"] | {key: item for key, item in given.items() if types[key] != "secret"}
    plain = {key: item for key, item in merged.items() if item is not None}
    name = str(value.get("name") or old["name"] or kind.name).strip()[:40]
    if any(item["name"].casefold() == name.casefold() and item["id"] != number for item in every()):
        raise Wrong("Another display already has this name.")
    try:
        kit.checked([item for item in kind.settings if item.type != "secret"], plain)
    except kit.NeedsSetup as error:
        raise Wrong(str(error)) from None
    try:
        sensor = light.checked_sensor(value.get("sensor", old["sensor"]))
    except ValueError as error:
        raise Wrong(str(error)) from None
    if sensor and "sensor" in value and not any(
            card["id"] == sensor["card"] and card["plugin"] == "home_assistant" and card["enabled"] for card in cards.every()):
        raise Wrong("Choose a Home Assistant card that is switched on.")
    row = {"name": name, "sensor": json.dumps(sensor) if sensor else None,
           "settings": json.dumps(plain), "look": json.dumps(look.checked(value.get("look", old["look"]))),
           "shows_private": int(bool(value.get("shows_private", old["shows_private"]))),
           "enabled": int(bool(value.get("enabled", old["enabled"])))}
    with db.connect() as c:
        if number is None:
            row |= {"kind": kind.id, "token": tokens.token_urlsafe(18) if kind.pulls else None}
            number = c.execute(f"INSERT INTO displays ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                               tuple(row.values())).lastrowid
        else:
            c.execute(f"UPDATE displays SET {','.join(f'{key}=?' for key in row)} WHERE id=?", (*row.values(), number))
        for key, item in given.items():
            if types[key] == "secret":
                secrets.put(f"display.{number}.{key}", item, c)
    return number


def remove(number: int) -> None:
    """The display and its pairing go; a new pairing is needed to use it again."""
    get(number)
    with db.connect() as c:
        c.execute("DELETE FROM displays WHERE id=?", (number,))
    forget_if_gone(number)


def forget_if_gone(number: int) -> None:
    """Also asked after a pairing: the display may have been removed while the TV waited for its Allow."""
    if any(item["id"] == number for item in every()):
        return
    secrets.forget(f"display.{number}.")
    for name in (f"tv-{number}.token", f"tv-{number}.ip.token"):
        (db.data_dir() / name).unlink(missing_ok=True)


def forget_card(card: int) -> None:
    """No display listens to this card any more."""
    with db.connect() as c:
        c.execute("UPDATE displays SET sensor=NULL WHERE json_extract(sensor,'$.card')=?", (card,))


def save(number: int, **values) -> None:
    """`memory`, `hold` and `now` are kept as JSON; None clears."""
    with db.connect() as c:
        c.execute(f"UPDATE displays SET {','.join(f'{key}=?' for key in values)} WHERE id=?",
                  (*(json.dumps(item) if isinstance(item, dict) else item for item in values.values()), number))


def put_now(number: int, now: dict, asked, **values) -> None:
    """Save what a check found. A wish for another picture that came during the check (`again` is not `asked`) stays."""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT now FROM displays WHERE id=?", (number,)).fetchone()
        newer = json.loads(row["now"] or "{}") if row else {}
        if newer.get("again") not in (None, asked):
            now = now | {key: newer[key] for key in ("again", "seen") if key in newer}
        columns = {"now": json.dumps(now)} | values
        c.execute(f"UPDATE displays SET {','.join(f'{key}=?' for key in columns)} WHERE id=?", (*columns.values(), number))


def hold_done(number: int, value: dict) -> None:
    """The chosen picture hangs. Nothing happens when the hold was taken back or replaced in the meantime."""
    with db.connect() as c:
        c.execute("UPDATE displays SET hold=? WHERE id=? AND hold=?",
                  (json.dumps(value | {"done": True}), number, json.dumps(value)))


def memory(display: dict) -> Memory:
    return Memory.from_dict(display["memory"])


def settings(display: dict) -> dict:
    hidden = {key: secrets.get(f"display.{display['id']}.{key}") for key in display["secrets"]}
    return kit.checked(_kind(display["kind"]).settings, display["settings"] | hidden)


def adapter(display: dict) -> Tv:
    return _kind(display["kind"]).make(settings(display), display["id"], db.data_dir())


def pulls(display: dict) -> bool:
    return _kind(display["kind"]).pulls


def pair(display: dict, step) -> None:
    kind = _kind(display["kind"])
    if kind.pair is None:
        raise Wrong("This display needs no permission.")
    kind.pair(settings(display), display["id"], db.data_dir(), step)


def hold(number: int, value: dict | None, clock=time.time) -> None:
    """Show one picture now, or go dark, until `until` (a time) or until it is taken back; None returns to the plan."""
    if value is not None:
        value = {"asked": clock(), "done": False} | value
    save(number, hold=value)
