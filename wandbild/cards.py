"""Cards: a plug-in with its settings filled in. One plug-in can have many, such as a calendar for each person."""
from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import db, kit, secrets, web
from .kit import Card, Home, NeedsSetup

log = logging.getLogger(__name__)
STALE = 4  # a card is shown until it has missed this many updates
SENTENCES = {
    web.Offline: "No answer. Check the address and the network.",
    web.NotAllowed: "Access was refused. Check the key or password.",
    web.RateLimited: "Asked too often. It will be tried again later.",
    web.ServerError: "The service has a problem. It will be tried again.",
    web.HTTPFailed: "The address did not work.",
    web.TooLarge: "The answer was too large.",
}
_busy: set[int] = set()
_edits: dict[int, int] = {}  # how often a card was changed, so an answer to its old settings is not kept
_guard = threading.Lock()


class Wrong(ValueError):
    pass


def _plugin(number: str) -> kit.AddOn:
    found = kit.add_ons("plugin").get(number)
    if found is None:
        raise Wrong("This plug-in is not installed.")
    return found


def every() -> list[dict]:
    known = kit.add_ons("plugin")
    with db.connect() as c:
        rows = c.execute("SELECT * FROM cards ORDER BY id").fetchall()
    out = []
    for row in rows:
        card = dict(row) | {"settings": json.loads(row["settings"]), "enabled": bool(row["enabled"]),
                            "result": json.loads(row["result"]) if row["result"] else None}
        found = known.get(card["plugin"])
        card["secrets"] = sorted(secrets.names(f"card.{card['id']}."))
        if found is None:
            card["error"] = "The plug-in's file is missing."
        out.append(card)
    return out


def get(number: int) -> dict:
    found = next((card for card in every() if card["id"] == number), None)
    if found is None:
        raise Wrong("This card no longer exists.")
    return found


def _split(add_on: kit.AddOn, values: dict) -> tuple[dict, dict]:
    """The plain settings and the secret ones; an unknown key is refused."""
    types = {item.key: item.type for item in add_on.settings}
    unknown = set(values) - set(types)
    if unknown:
        raise Wrong(f"unknown setting: {sorted(unknown)[0]}")
    return ({key: item for key, item in values.items() if types[key] != "secret"},
            {key: item for key, item in values.items() if types[key] == "secret"})


def put(value: dict, number: int | None = None) -> int:
    """Save a new card or change one. A secret that is left out keeps its value; an empty one is removed."""
    with _guard:
        old = get(number) if number is not None else {"plugin": value.get("plugin"), "settings": {}, "enabled": True, "name": ""}
        add_on = _plugin(old["plugin"])
        plain, hidden = _split(add_on, value.get("settings") or {})
        name = str(value.get("name") or old["name"] or add_on.name).strip()[:60]
        row = (name, json.dumps(old["settings"] | plain, ensure_ascii=False), int(bool(value.get("enabled", old["enabled"]))))
        with db.connect() as c:
            if number is None:
                number = c.execute("INSERT INTO cards (name,settings,enabled,plugin) VALUES (?,?,?,?)",
                                   (*row, add_on.id)).lastrowid
            else:
                c.execute("UPDATE cards SET name=?,settings=?,enabled=?,result_at=NULL,error=NULL WHERE id=?", (*row, number))
            for key, item in hidden.items():
                secrets.put(f"card.{number}.{key}", item, c)
        _edits[number] = _edits.get(number, 0) + 1
    return number


def remove(number: int) -> None:
    with db.connect() as c:
        c.execute("DELETE FROM cards WHERE id=?", (number,))
        secrets.forget(f"card.{number}.", c)


def run(add_on: kit.AddOn, values: dict, home: Home | None = None) -> Card | None:
    """Ask a plug-in once. Raises NeedsSetup with a sentence for a person, whatever went wrong inside."""
    try:
        card = add_on.make(kit.checked(add_on.settings, values), home or Home())
    except NeedsSetup:
        raise
    except (web.FetchError, web.TooLarge) as error:
        raise NeedsSetup(next(text for kind, text in SENTENCES.items() if isinstance(error, kind))) from None
    except Exception as error:  # noqa: BLE001 - an add-on's mistake is its own; the text may hold private data
        log.warning("plug-in %s failed: %s", add_on.id, type(error).__name__)
        raise NeedsSetup(f"The plug-in made a mistake ({type(error).__name__}).") from None
    if card is not None and not isinstance(card, Card):
        raise NeedsSetup("The plug-in did not return a Card.")
    return card


def try_out(plugin: str, values: dict, number: int | None = None) -> dict | None:
    """The card these settings would give, without saving anything."""
    add_on = _plugin(plugin)
    _split(add_on, values)
    if number is not None:
        values = _values(get(number)) | {key: item for key, item in values.items() if item not in (None, "")}
    card = run(add_on, values)
    return card.as_dict() if card else None


def sample(plugin: str, language: str | None = None) -> dict | None:
    """The plug-in's picture of itself, for the list in Setup and for its author."""
    add_on = _plugin(plugin)
    if add_on.sample is None:
        return None
    if "card" in add_on.sample:
        return add_on.sample["card"].as_dict()
    card = run(add_on, add_on.sample, Home(language=language))
    return card.as_dict() if card else None


def _values(card: dict) -> dict:
    return card["settings"] | {key: secrets.get(f"card.{card['id']}.{key}") for key in card["secrets"]}


def update(number: int) -> None:
    """Ask the plug-in again and keep the answer. After a failure the last good answer stays."""
    with _guard:
        if number in _busy:
            return
        _busy.add(number)
        before = _edits.get(number, 0)
    try:
        card = get(number)
        try:
            got = run(_plugin(card["plugin"]), _values(card))
            change = ("result=?, result_at=?, error=NULL", (json.dumps(got.as_dict(), ensure_ascii=False) if got else None,))
        except (NeedsSetup, Wrong) as error:
            change = ("error=?, result_at=COALESCE(result_at, 0)", (str(error),))
        with _guard:
            if _edits.get(number, 0) != before:
                return  # changed meanwhile: this answer belongs to the old settings, and the card is due again
            with db.connect() as c:
                values = (*change[1], time.time(), number) if "result=?" in change[0] else (*change[1], number)
                c.execute(f"UPDATE cards SET {change[0]} WHERE id=?", values)
    finally:
        with _guard:
            _busy.discard(number)


_tried: dict[int, float] = {}


def update_due() -> None:
    """Ask every plug-in whose time has come, a few at a time."""
    known, now, due = kit.add_ons("plugin"), time.time(), []
    for card in every():
        found = known.get(card["plugin"])
        if not found or not card["enabled"]:
            continue
        wait = found.every if not card["error"] else min(found.every, 600)
        if card["result_at"] is None or now - max(card["result_at"], _tried.get(card["id"], 0)) >= wait:
            _tried[card["id"]] = now
            due.append(card["id"])
    if due:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(update, due))


def fresh() -> dict[int, dict]:
    """What may be shown now: the last answers that are not too old."""
    known, now = kit.add_ons("plugin"), time.time()
    return {card["id"]: card["result"] for card in every() if card["enabled"] and card["result"]
            and card["plugin"] in known and now - (card["result_at"] or 0) < STALE * max(900, known[card["plugin"]].every)}


def facts() -> dict:
    """What the plug-ins know that a rule can react to."""
    out: dict = {}
    for card in fresh().values():
        for key, value in card["facts"].items():
            if value:
                out[key] = value
    return out
