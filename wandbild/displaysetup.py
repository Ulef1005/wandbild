"""Create and edit a display (#9): the admin app's writes to the `tvs` table, with the checks that keep it sound.

A display's `adapter` must be one the registry knows (wandbild.displays) and its `resolution` one of that display's
manifest sizes. A push display needs the network address of the screen; a pull display (the web screen) gets
`<adapter id>:<name>`, set here, never used for networking and unchanged by a rename (it only has to be unique and
non-empty). Creating a pull display also mints its display caller (ADR 0014) and returns the token once.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from . import callers, displays, store


class DisplayError(Exception):
    """A request that cannot be done; `status` is the HTTP status the route answers with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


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
                  playlists.name AS plan FROM tvs LEFT JOIN playlists ON playlists.id = tvs.playlist_id
           WHERE tvs.id=?""", (tv_id,)).fetchone()
    if row is None:
        return None
    found = dict(row)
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


def update(tv_id: int, changes: dict, path: Path | None = None) -> dict:
    """name, resolution and plan; a key not in `changes` stays as it is, plan None clears the playlist."""
    with closing(store.connect(path)) as connection:
        current = _row(connection, tv_id)
        if current is None:
            raise DisplayError("no such display", 404)
        display = _display(current["adapter"])
        sets: dict[str, object] = {}
        if "name" in changes:
            sets["name"] = _name(changes["name"])
        if "resolution" in changes:
            sets["resolution"] = _resolution(display, changes["resolution"])
        if "plan" in changes:
            sets["playlist_id"] = _plan(connection, changes["plan"])
        if sets:
            try:
                with connection:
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
    display = _display(current["adapter"])
    if display.manifest.capabilities.delivery != "pull":
        raise DisplayError("only a pull display has a token")
    with closing(store.connect(path)) as connection, connection:  # one transaction: never a display without a token
        connection.execute("UPDATE callers SET revoked_at=? WHERE tv_id=? AND revoked_at IS NULL",
                           (callers.now().isoformat(), tv_id))
        try:
            return callers.add(f"display-{tv_id}", "display", tv_id=tv_id, connection=connection)
        except ValueError as error:  # a concurrent mint won the name
            raise DisplayError("another token was made at the same moment; try again", 409) from error
