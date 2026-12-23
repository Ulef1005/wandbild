"""Suggested tags: a service looks at a picture and names tags, and a person decides about them.

Off until a person connects a service. Everything that must hold for every service is decided here and not in the
add-on: it gets a small copy of the picture and the names of Wandbild's own tags, and nothing else. Private pictures go
only to a service at home, unless a person allowed more; the monthly limit is checked before each picture; and a tag
that was decided once, by accepting or by leaving it out, is never suggested for that picture again.

What is kept, as settings: `suggest` (the service and the choices), `suggest.state` (why it waits) and `suggest.spent`
(dollars in this month). The table `suggestions` has a row for each picture that was asked about.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
import uuid
from datetime import datetime
from urllib.parse import urlsplit

from . import cards, db, kit, library, secrets, web

log = logging.getLogger(__name__)
LOOKUP = 3  # seconds for the name of an address
AGAIN = 600  # seconds until a service that did not answer is asked again
TRIES = 3  # for one picture
CHOICES = {"private": False, "new": False, "limit": 5}  # send private pictures out, look at new ones, dollars a month
START = {"service": None, "settings": {}, "connection": None} | CHOICES  # `connection` is new each time a person connects
OFFERED = {topic: names.split() for topic, names in library.SHIPPED.items() if topic != "shape"}  # never a name of a person
SIDE = {*OFFERED["weather"], *OFFERED["time"], *OFFERED["subject"]} - {"adult"}  # what can be only in the background
_one = threading.Lock()
_guard = threading.Lock()  # around each change of the settings
_connection = threading.Lock()  # one connects or disconnects at a time, with its trial


class Wrong(ValueError):
    pass


class _Decided(Exception):
    """Another device was faster."""


def _saved() -> dict:
    return START | db.setting("suggest", {})


def _add_on(service: str | None) -> kit.AddOn:
    found = kit.add_ons("tagger").get(service)
    if found is None:
        raise Wrong("This service is not installed.")
    return found


def _open(service: str, settings: dict) -> kit.Tagger:
    prefix = f"suggest.{service}."
    values = settings | {key: secrets.get(prefix + key) for key in secrets.names(prefix)}
    add_on = _add_on(service)
    return add_on.make(kit.checked(add_on.settings, values), kit.Home())


def at_home(address: str) -> bool:
    """Whether this address is in the house. One that cannot be looked up counts as outside."""
    try:
        parts = urlsplit(address)
        if not parts.hostname:  # looking up nothing finds this computer
            return False
        found = {item[4][0] for item in web._resolve(parts.hostname, parts.port or 80, time.monotonic() + LOOKUP, "The service")}
        return bool(found) and all(web.home(one) for one in found)
    except (OSError, ValueError, web.Offline):
        return False


def _stays(tagger: kit.Tagger) -> bool:
    """Whether the pictures stay in the house. Then it can connect to nothing else, whatever its name leads to later."""
    address = tagger.address()
    tagger.home.inside = bool(address) and at_home(address)
    return tagger.home.inside


def _month() -> str:
    return datetime.now().strftime("%Y-%m")


def spent() -> float:
    kept = db.setting("suggest.spent", {})
    return kept.get("dollars", 0) if kept.get("month") == _month() else 0


def _spend(dollars: float) -> None:
    db.put_setting("suggest.spent", {"month": _month(), "dollars": max(0, spent() + dollars)})


def _cost(value) -> float:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) and value > 0 else 0


# --- what a person does ------------------------------------------------------------------------------------------

def overview() -> dict:
    saved, state = _saved(), db.setting("suggest.state", {})
    services = [add_on.public() | {"secrets": sorted(secrets.names(f"suggest.{add_on.id}."))} for add_on in kit.add_ons("tagger").values()]
    each, stays, error = 0, False, state.get("error")
    if saved["service"]:
        try:
            tagger = _open(saved["service"], saved["settings"])
            each, stays = _cost(tagger.each()), _stays(tagger)
        except Exception as problem:  # noqa: BLE001 - an add-on's mistake is its own
            error = error or _sentence(problem)
    with db.connect() as c:
        waiting = c.execute("SELECT COUNT(*) AS n FROM suggestions WHERE state='waiting'").fetchone()["n"]
        older = c.execute(f"SELECT COUNT(*) AS n, COALESCE(SUM(private), 0) AS private {_OLDER}").fetchone()
    saved.pop("connection")
    return saved | {"services": services, "each": each, "stays": stays, "error": error, "spent": spent(), "waiting": waiting,
                    "older": older["n"], "older_private": older["private"], "open": waiting_for_a_person()}


_OLDER = """FROM pictures WHERE origin!='starter' AND never=0 AND id NOT IN (SELECT picture FROM suggestions)"""


def waiting_for_a_person() -> list[dict]:
    """Each picture with the tags that wait for a decision, without those that it got in the meantime."""
    with db.connect() as c:
        rows = c.execute("SELECT picture, tags FROM suggestions WHERE state='open' ORDER BY at DESC, picture DESC").fetchall()
        has = {(row["picture"], row["tag"]) for row in c.execute(
            "SELECT picture, tag FROM picture_tags WHERE picture IN (SELECT picture FROM suggestions WHERE state='open')")}
    found = [{"picture": row["picture"], "tags": [one for one in json.loads(row["tags"]) if (row["picture"], one["tag"]) not in has]}
             for row in rows]
    return [one for one in found if one["tags"]]


def connect(service: str, values: dict) -> None:
    """Try the service, which costs nothing, and keep the connection. Nothing is sent before a person asks for it."""
    add_on = _add_on(service)
    types = {item.key: item.type for item in add_on.settings}
    if not isinstance(values, dict) or set(values) - set(types):
        raise Wrong("unknown setting")
    given = {key: value for key, value in values.items() if types[key] != "secret" or value}
    prefix = f"suggest.{service}."
    with _connection:
        before = _saved()
        kept = before["settings"] if before["service"] == service else {}
        old = {key: secrets.get(prefix + key) for key in secrets.names(prefix)}
        try:
            add_on.make(kit.checked(add_on.settings, kept | old | given), kit.Home()).check()
        except Exception as error:  # noqa: BLE001
            raise kit.NeedsSetup(_sentence(error)) from None
        keys = {key: value for key, value in given.items() if types[key] == "secret"}
        plain = kept | {key: value for key, value in given.items() if key not in keys}
        with _guard, db.connect() as c:
            saved = _saved()
            if saved["service"] != service or saved["settings"] != plain or any(old.get(key) != value for key, value in keys.items()):
                saved["private"] = False  # what was allowed was allowed for another place or account
            for key, value in keys.items():
                secrets.put(prefix + key, value, c)
            db.put_settings({"suggest": saved | {"service": service, "settings": plain, "connection": uuid.uuid4().hex},
                             "suggest.state": None}, c)


def choose(values: dict) -> None:
    if not isinstance(values, dict) or set(values) - set(CHOICES):
        raise Wrong("unknown setting")
    limit = values.get("limit", 0)
    if isinstance(limit, bool) or not isinstance(limit, (int, float)) or not 0 <= limit <= 1000:
        raise Wrong("The limit is a number of dollars from 0 to 1000.")
    if any(not isinstance(values[key], bool) for key in ("private", "new") if key in values):
        raise Wrong("This is on or off.")
    with _guard:
        saved = _saved()
        if saved["service"] is None:
            raise Wrong("Connect a service first.")
        db.put_settings({"suggest": saved | values, "suggest.state": None})


def disconnect() -> None:
    """Forget every key and stop. Suggestions that are already here can still be accepted."""
    with _connection, _guard, db.connect() as c:  # all of it or nothing
        db.put_settings({"suggest": None, "suggest.state": None}, c)
        secrets.forget("suggest.", c)
        _forget_waiting(c)


def ask(pictures: list[int] | None = None) -> int:
    """Look at these pictures, or at all that were never looked at. Returns how many; private ones may have to stay out."""
    saved = _saved()
    if saved["service"] is None:
        raise Wrong("Connect a service first.")
    private = saved["private"] or _stays(_open(saved["service"], saved["settings"]))
    with _guard, db.connect() as c:
        if _saved() != saved:
            raise Wrong("The connection or a choice changed just now. Try again.")
        if pictures is None:
            pictures = [row["id"] for row in c.execute(f"SELECT id {_OLDER}")]
        asked = 0
        for picture in pictures:
            asked += c.execute("INSERT INTO suggestions (picture, state, at) SELECT id, 'waiting', ? FROM pictures WHERE id=? AND (? OR private=0) "
                               "ON CONFLICT(picture) DO UPDATE SET state='waiting', tries=0, at=excluded.at WHERE state='done'",
                               (time.time(), picture, private)).rowcount
    db.put_setting("suggest.state", None)
    return asked


def stop() -> None:
    """Forget what is still to be looked at. New pictures are no longer looked at by themselves: the same ones would come
    again at once, and may cost money."""
    with _guard, db.connect() as c:
        saved = _saved()
        if saved["new"]:
            db.put_settings({"suggest": saved | {"new": False}}, c)
        _forget_waiting(c)


def _forget_waiting(c) -> None:
    """Those that were never looked at count as such again."""
    c.execute("DELETE FROM suggestions WHERE state='waiting' AND decided='[]'")
    c.execute("UPDATE suggestions SET state='done' WHERE state='waiting'")


def decide(decisions: list[dict]) -> list[int]:
    """`[{"picture": 7, "tags": ["sea"]}]`: these tags are added, and the others that were suggested are left out for good."""
    if not isinstance(decisions, list) or not decisions or not all(
            isinstance(one, dict) and type(one.get("picture")) is int and isinstance(one.get("tags"), list) for one in decisions):
        raise Wrong("Choose at least one picture.")
    open_ones = {one["picture"]: one["tags"] for one in waiting_for_a_person()}
    done = []
    for one in decisions:
        offered = {tag["tag"]: tag["side"] for tag in open_ones.pop(one["picture"], [])}
        if not offered:  # decided on another device in the meantime, or deleted
            continue
        wanted = [tag for tag in offered if tag in one["tags"]]
        try:
            library.change([one["picture"]], {"add_tags": wanted, "side_tags": [tag for tag in wanted if offered[tag]], "reviewed": True},
                           also=lambda c, picture=one["picture"], decided=list(offered): _decided(c, picture, decided))
        except _Decided:
            continue
        done.append(one["picture"])
    return done


def _decided(c, picture: int, tags: list[str]) -> None:
    row = c.execute("SELECT decided FROM suggestions WHERE picture=? AND state='open'", (picture,)).fetchone()
    if row is None:
        raise _Decided
    c.execute("UPDATE suggestions SET state='done', tags='[]', decided=? WHERE picture=?",
              (json.dumps(sorted({*json.loads(row["decided"]), *tags})), picture))


# --- looking at pictures ------------------------------------------------------------------------------------------

def look_due(stop_now: threading.Event | None = None) -> None:
    """Look at everything that waits, one picture after the other. Every change by a person counts from the next one on."""
    with _one:
        while not (stop_now and stop_now.is_set()):
            state = db.setting("suggest.state", {})
            if state.get("until") is None and state.get("error") or time.time() < (state.get("until") or 0) <= time.time() + AGAIN:
                return
            if state:  # it waited long enough: what was wrong may be over
                with _guard:
                    db.put_setting("suggest.state", None)
            if not _look_at_next():
                return


def _look_at_next() -> bool:
    """False when there is nothing to do or it has to wait."""
    saved = _saved()
    if saved["service"] is None:
        return False
    with db.connect() as c:  # before the address is looked up, which may take a moment
        if not c.execute(f"SELECT 1 {_NEXT} LIMIT 1", (saved["new"], True)).fetchone():
            return False
    try:
        tagger = _open(saved["service"], saved["settings"])
        private = saved["private"] or _stays(tagger)
        each = _cost(tagger.each())
    except Exception as error:  # noqa: BLE001
        return _wait(saved, error, for_good=True)
    if each and spent() + each > saved["limit"]:
        return _wait(saved, kit.NeedsSetup(f"The limit of {saved['limit']:g} dollars for this month is reached. It goes on next month, or when you raise it."),
                     until_month_ends=True)
    with _guard, db.connect() as c:
        if _saved() != saved:  # changed just now: look again
            return True
        row = c.execute(f"SELECT p.id, p.sha {_NEXT} ORDER BY COALESCE(s.tries, 0), COALESCE(s.at, p.added_at), p.id LIMIT 1", (saved["new"], private)).fetchone()
        if row is None:  # only private ones are left, and they stay here
            _forget_waiting(c)
            return False
        c.execute("INSERT INTO suggestions (picture, state, at, tries) VALUES (?, 'waiting', ?, 1) "
                  "ON CONFLICT(picture) DO UPDATE SET tries=tries+1", (row["id"], time.time()))
        this = c.execute("SELECT picture, at, tries FROM suggestions WHERE picture=?", (row["id"],)).fetchone()
    try:
        small = library.file_of(row["sha"], thumb=True).read_bytes()
    except OSError:
        _give_up(this)
        return True
    picture = library.get(row["id"])
    if _saved() != saved or picture is None or (picture["private"] and not private):  # changed just now: look again
        return True
    _spend(each)  # first, so that an end in the middle never makes it look cheaper than it was
    try:
        seen = tagger.look(small, {topic: list(names) for topic, names in OFFERED.items()})
        found, cost = _checked(seen), _cost(seen.cost)
    except Exception as error:  # noqa: BLE001
        if isinstance(error, (web.NotAllowed, web.RateLimited)):
            _spend(-each)  # refused before it did anything; after any other failure it may have been billed
        if isinstance(error, (web.NotAllowed, web.RateLimited)):
            _untried(this)  # not because of this picture
        elif this["tries"] >= TRIES:
            _give_up(this)
        return _wait(saved, error, for_good=isinstance(error, (kit.NeedsSetup, web.NotAllowed)))
    _spend(cost - each)
    _keep(this, found, saved)
    return True


_NEXT = """FROM pictures p LEFT JOIN suggestions s ON s.picture=p.id
WHERE (s.state='waiting' OR (s.picture IS NULL AND ? AND p.reviewed=0 AND p.origin!='starter' AND p.never=0)) AND (? OR p.private=0)"""


def _checked(seen: kit.Seen) -> list[dict]:
    """Only tags that were offered, each once. A service may write them with other capitals."""
    known = {name for names in OFFERED.values() for name in names}
    main = [name for name in dict.fromkeys(str(tag).strip().casefold() for tag in seen.tags) if name in known]
    side = [name for name in dict.fromkeys(str(tag).strip().casefold() for tag in seen.side) if name in SIDE and name not in main]
    return [{"tag": name, "side": False} for name in main] + [{"tag": name, "side": True} for name in side]


# `at` says when a person asked. When it changed while a service looked, its answer belongs to nothing any more.

def _keep(this, found: list[dict], asked: dict) -> None:
    """Unless a person stopped it, asked again or connected again while it looked."""
    picture = this["picture"]
    now = library.get(picture)
    with _guard, db.connect() as c:
        if now is None or _saved()["connection"] != asked["connection"]:
            return
        row = c.execute("SELECT decided FROM suggestions WHERE picture=?", (picture,)).fetchone()
        without = {*now["tags"], *json.loads(row["decided"] if row else "[]")}
        left = [one for one in found if one["tag"] not in without]
        c.execute("UPDATE suggestions SET state=?, tags=?, at=? WHERE picture=? AND at=? AND state='waiting'",
                  ("open" if left else "done", json.dumps(left), time.time(), picture, this["at"]))


def _give_up(this) -> None:
    with db.connect() as c:
        c.execute("UPDATE suggestions SET state='done' WHERE picture=? AND at=? AND state='waiting'", (this["picture"], this["at"]))


def _untried(this) -> None:
    with db.connect() as c:
        c.execute("UPDATE suggestions SET tries=MAX(0, tries-1) WHERE picture=? AND at=? AND state='waiting'", (this["picture"], this["at"]))


def _wait(saved: dict, error: Exception, for_good: bool = False, until_month_ends: bool = False) -> bool:
    """Say why it waits. `for_good`: until a person changes something."""
    now = datetime.now()
    until = None if for_good else time.time() + AGAIN
    if until_month_ends:
        until = min(until, datetime(now.year + now.month // 12, now.month % 12 + 1, 1).timestamp())
    log.info("suggested tags wait: %s", type(error).__name__)
    with _guard:
        if _saved() == saved:  # else a person changed something, and it is tried again at once
            db.put_setting("suggest.state", {"error": _sentence(error), "until": until})
    return False


def _sentence(error: Exception) -> str:
    if isinstance(error, (kit.NeedsSetup, Wrong)):
        return str(error)
    for kind, text in cards.SENTENCES.items():
        if isinstance(error, kind):
            return text
    log.warning("suggested tags: the service failed: %s", type(error).__name__)
    return f"Something went wrong ({type(error).__name__})."
