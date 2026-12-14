"""Create and edit a display (#9): the admin app's writes to the `tvs` table, with the checks that keep it sound.

A display's `adapter` must be one the registry knows (wandbild.displays) and its `resolution` one of that display's
manifest sizes. A push display needs the network address of the screen; a pull display (the web screen) gets
`<adapter id>:<name>`, set here, never used for networking and unchanged by a rename (it only has to be unique and
non-empty). Creating a pull display also mints its display caller (ADR 0014) and returns the token once.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import callers, displays, playlist, refresh, store, vault


class DisplayError(Exception):
    """A request that cannot be done; `status` is the HTTP status the route answers with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _quiet_hours(value: object) -> str | None:
    """A display's own quiet-hours window `HH:MM-HH:MM` (#83), or None for the house's."""
    if value is None:
        return None
    try:
        playlist.parse_window(value)
    except ValueError as error:
        raise DisplayError(f"quiet_hours: {error}") from None
    return value


def _refresh(value: object) -> str | None:
    """A display's own refresh rate (#293): 1, 3, 6 or 24 hours, or None for the house's. Kept as text in the column."""
    try:
        hours = refresh.check(value)
    except ValueError as error:
        raise DisplayError(str(error)) from None
    return None if hours is None else str(hours)


def _kinds(value: object) -> str | None:
    """A display's allowed card kinds (#415) as the text the column keeps: a JSON list, or None for no limit (null, or all
    four kinds). An empty list, a repeated or unknown kind, or anything but a list is refused."""
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        raise DisplayError("kinds: tick at least one kind")
    if not all(isinstance(kind, str) and kind in vault.KINDS for kind in value) or len(set(value)) != len(value):
        raise DisplayError(f"kinds: each of {', '.join(vault.KINDS)}, once")
    return None if set(value) == set(vault.KINDS) else json.dumps([kind for kind in vault.KINDS if kind in value])


def _name(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 60 \
            or any(ord(char) < 32 for char in value):
        raise DisplayError("name: 1 to 60 characters, no control characters")
    return value.strip()


def _display(adapter: object) -> displays.Display:
    found = displays.known().get(adapter) if isinstance(adapter, str) else None
    if found is None:
        raise DisplayError(f"adapter {adapter!r} is not a known display type (see /api/v1/display-types)")
    return found


def _resolution(display: displays.Display, value: object) -> str:
    sizes = display.manifest.capabilities.sizes
    if value not in sizes:
        raise DisplayError(f"resolution {value!r} is not one this display takes: {', '.join(sizes)}")
    return value


def _plan(connection: sqlite3.Connection, plan: object) -> int | None:
    if plan is None:
        return None
    row = connection.execute("SELECT id FROM playlists WHERE name=?", (plan,)).fetchone() \
        if isinstance(plan, str) else None
    if row is None:
        raise DisplayError(f"plan {plan!r} is not a playlist")
    return row[0]


def _row(connection: sqlite3.Connection, tv_id: int) -> dict | None:
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        """SELECT tvs.id, tvs.name, tvs.adapter, tvs.model, tvs.address, tvs.resolution, tvs.retired_at,
                  tvs.quiet_hours, tvs.refresh, tvs.kinds, playlists.name AS plan FROM tvs LEFT JOIN playlists ON playlists.id = tvs.playlist_id
           WHERE tvs.id=?""", (tv_id,)).fetchone()
    if row is None:
        return None
    found = dict(row)
    found["refresh"] = refresh.read(found["refresh"])  # hours, or None for the house's
    found["kinds"] = store.read_kinds(found["kinds"]) or list(vault.KINDS)  # all four: no limit
    known = displays.known().get(found["adapter"])
    if known is not None and known.manifest.capabilities.delivery == "pull":
        found["address"] = None  # only a label: never shown as if it were a network address
    return found


def get(tv_id: int, path: Path | None = None) -> dict | None:
    with closing(store.connect(path)) as connection:
        return _row(connection, tv_id)


def create(name: object, adapter: object, resolution: object, address: object = None, plan: object = None,
           path: Path | None = None) -> tuple[dict, str | None]:
    """The new display and, for a pull display, the token of its display caller (shown once). The display and its
    caller are written in one transaction: either both exist or neither."""
    name, display = _name(name), _display(adapter)
    resolution = _resolution(display, resolution)
    pull = display.manifest.capabilities.delivery == "pull"
    if pull:
        if address is not None:
            raise DisplayError("a pull display has no network address")
        address = f"{display.manifest.id}:{name}"
    elif not isinstance(address, str) or not address.strip() or len(address.strip()) > 253 \
            or any(c.isspace() for c in address.strip()):
        raise DisplayError("address: the screen's network address is required")
    else:
        address = address.strip()
    token = None
    with closing(store.connect(path)) as connection:
        plan_id = _plan(connection, plan)
        held = connection.execute("SELECT id, retired_at FROM tvs WHERE name=?", (name,)).fetchone()
        if held and held[1]:
            raise DisplayError(f"a retired display named {name!r} exists (id {held[0]}); restore it with "
                               f"POST /api/v1/displays/{held[0]}/restore", 409)
        if pull and connection.execute("SELECT 1 FROM tvs WHERE address=?", (address,)).fetchone():
            raise DisplayError(f"the label {address!r} is held by another display (renamed earlier); choose another name", 409)
        try:
            with connection:
                tv_id = connection.execute(
                    "INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) VALUES (?, ?, ?, ?, ?, ?)",
                    (name, address, display.manifest.name, display.manifest.id, resolution, plan_id)).lastrowid
                if pull:
                    token = callers.add(f"display-{tv_id}", "display", tv_id=tv_id, connection=connection)
        except sqlite3.IntegrityError:
            if connection.execute("SELECT 1 FROM tvs WHERE name=?", (name,)).fetchone():
                raise DisplayError(f"a display named {name!r} exists", 409) from None
            raise DisplayError("the playlist changed while the display was made; try again", 409) from None
        return _row(connection, tv_id), token


def own_plan(tv_id: int, path: Path | None = None, source: str | None = None) -> tuple[dict, bool]:
    """Give the display its own copy of the plan it shows, named "<display> plan", and show that copy. Returns the
    display and whether a copy was made: a repeat finds the display already on its copy and changes nothing. 409
    for a retired display or another plan that already has the name (nothing is overwritten). A display with no plan
    starts from the plan `source` (422 when it is not one), or, with no `source`, from the starter plan. A display that has a plan copies it and ignores `source`."""
    with closing(store.connect(path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN IMMEDIATE")  # the write lock first: two calls cannot both copy
        current = _row(connection, tv_id)
        if current is None:
            raise DisplayError("no such display", 404)
        if current["retired_at"]:
            raise DisplayError("this display is retired; restore it first", 409)
        own = f"{current['name']} plan"
        try:
            store.check_plan_name(own)
        except ValueError:
            raise DisplayError(f"the display's name does not make a plan name ({own!r}); rename the display", 409) from None
        if current["plan"] == own:
            return current, False
        if connection.execute("SELECT 1 FROM playlists WHERE name=?", (own,)).fetchone():
            raise DisplayError(f"a plan named {own!r} exists already; this display does not use it", 409)
        if current["plan"] is not None:
            body = connection.execute("SELECT body FROM playlists WHERE name=?", (current["plan"],)).fetchone()[0]
        elif source is not None:
            try:
                found = connection.execute("SELECT body FROM playlists WHERE name=?", (source,)).fetchone() if isinstance(source, str) else None
            except (ValueError, UnicodeError):  # a name SQLite cannot store is not a plan
                found = None
            if found is None:
                raise DisplayError(f"plan {source!r} is not a plan to start from")
            body = found[0]
        else:
            try:
                body = json.dumps(playlist.load_sample(), ensure_ascii=False, allow_nan=False)  # the starter plan the seed ships
            except (OSError, ValueError):
                raise DisplayError("the starter plan cannot be read", 503) from None
        copy_id = connection.execute("INSERT INTO playlists(name, body) VALUES (?, ?)", (own, body)).lastrowid
        connection.execute("UPDATE tvs SET playlist_id=? WHERE id=?", (copy_id, tv_id))
        return _row(connection, tv_id), True


def update(tv_id: int, changes: dict, path: Path | None = None) -> dict:
    """name, resolution, plan, quiet_hours, refresh and kinds (None clears each); a key not in `changes` stays as it is, plan None clears the playlist."""
    with closing(store.connect(path)) as connection:
        current = _row(connection, tv_id)
        if current is None:
            raise DisplayError("no such display", 404)
        if current["retired_at"]:
            raise DisplayError("this display is retired; restore it first", 409)
        display = _display(current["adapter"])
        sets: dict[str, object] = {}
        if "name" in changes:
            sets["name"] = _name(changes["name"])
        if "resolution" in changes:
            sets["resolution"] = _resolution(display, changes["resolution"])
        if "plan" in changes:
            sets["playlist_id"] = _plan(connection, changes["plan"])
        if "quiet_hours" in changes:
            sets["quiet_hours"] = _quiet_hours(changes["quiet_hours"])
        if "refresh" in changes:
            sets["refresh"] = _refresh(changes["refresh"])
        if "kinds" in changes:
            sets["kinds"] = _kinds(changes["kinds"])
        if sets:
            try:
                with connection:
                    connection.execute("BEGIN IMMEDIATE")  # the write lock first: a retire cannot slip in after the check
                    if connection.execute("SELECT retired_at FROM tvs WHERE id=?", (tv_id,)).fetchone()[0]:
                        raise DisplayError("this display is retired; restore it first", 409)
                    connection.execute(f"UPDATE tvs SET {', '.join(f'{key}=?' for key in sets)} WHERE id=?",
                                       (*sets.values(), tv_id))
            except sqlite3.IntegrityError:
                if "name" in sets:
                    raise DisplayError(f"a display named {sets['name']!r} exists", 409) from None
                raise DisplayError("the playlist changed; try again", 409) from None
        found = _row(connection, tv_id)
        if found is None:
            raise DisplayError("no such display", 404)
        return found


def mint_token(tv_id: int, path: Path | None = None) -> str:
    """A new token for a pull display; the old one stops working at once."""
    current = get(tv_id, path)
    if current is None:
        raise DisplayError("no such display", 404)
    if current["retired_at"]:
        raise DisplayError("this display is retired; restore it first", 409)
    display = _display(current["adapter"])
    if display.manifest.capabilities.delivery != "pull":
        raise DisplayError("only a pull display has a token")
    with closing(store.connect(path)) as connection, connection:  # one transaction: never a display without a token
        connection.execute("BEGIN IMMEDIATE")  # the write lock first: a retire cannot slip in after the check below
        if connection.execute("SELECT retired_at FROM tvs WHERE id=?", (tv_id,)).fetchone()[0]:
            raise DisplayError("this display is retired; restore it first", 409)
        connection.execute("UPDATE callers SET revoked_at=? WHERE tv_id=? AND revoked_at IS NULL",
                           (callers.now().isoformat(), tv_id))
        try:
            return callers.add(f"display-{tv_id}", "display", tv_id=tv_id, connection=connection)
        except ValueError as error:  # a concurrent mint won the name
            raise DisplayError("another token was made at the same moment; try again", 409) from error


def retire(tv_id: int, path: Path | None = None) -> dict:
    """Take a display out of service: the engine, the lists, the notice and the preview leave it out, its callers
    are revoked, and its pictures and log rows stay. Retiring a retired display changes nothing."""
    with closing(store.connect(path)) as connection:
        with connection:
            found = connection.execute("SELECT retired_at FROM tvs WHERE id=?", (tv_id,)).fetchone()
            if found is None:
                raise DisplayError("no such display", 404)
            stamp = callers.now().isoformat()
            if found[0] is None:
                connection.execute("UPDATE tvs SET retired_at=? WHERE id=?", (stamp, tv_id))
            connection.execute("UPDATE callers SET revoked_at=? WHERE tv_id=? AND revoked_at IS NULL", (stamp, tv_id))
        return _row(connection, tv_id)


def restore(tv_id: int, path: Path | None = None) -> tuple[dict, str | None]:
    """Bring a retired display back, with its pictures and log. Its callers stay revoked: a pull display gets a new
    token, shown once."""
    with closing(store.connect(path)) as connection:
        current = _row(connection, tv_id)
        if current is None:
            raise DisplayError("no such display", 404)
        if not current["retired_at"]:
            raise DisplayError("this display is not retired", 409)
        display = _display(current["adapter"])
        token = None
        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                if not connection.execute("SELECT retired_at FROM tvs WHERE id=?", (tv_id,)).fetchone()[0]:
                    raise DisplayError("this display is not retired", 409)
                connection.execute("UPDATE tvs SET retired_at=NULL WHERE id=?", (tv_id,))
                if display.manifest.capabilities.delivery == "pull":
                    token = callers.add(f"display-{tv_id}", "display", tv_id=tv_id, connection=connection)
        except ValueError as error:  # a caller of this name is live: another restore or a seed got there first
            raise DisplayError("this display was restored at the same moment; try again", 409) from error
        return _row(connection, tv_id), token
