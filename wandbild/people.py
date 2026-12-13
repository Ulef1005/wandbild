"""People (#8): the household's members, with the role they sign in with.

A person has a name, a kind (child, adult, guest), a colour and a birthday. The role lives only on callers (ADR 0014):
`none` (no live caller), `family` or `admin`. Changing a person's role revokes their live caller and, for family or
admin, mints a new one in the same transaction; the token is returned once, by the call that made it. Removing a
person revokes their callers and clears their `person_id`. The last live Admin can be neither removed nor demoted.
"""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from . import callers, playlist, store

KINDS = ("child", "adult", "guest")
ROLES = ("none", "family", "admin")
COLOUR = re.compile(r"#[0-9a-fA-F]{6}")


class PersonError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _name(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 60 \
            or any(ord(char) < 32 for char in value):
        raise PersonError("name: 1 to 60 characters, no control characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise PersonError("name is not valid text") from None
    if value.strip().lower().startswith("display-"):
        raise PersonError("name may not start with display- (kept for display callers)")
    return value.strip()


def _kind(value: object) -> str:
    if value not in KINDS:
        raise PersonError(f"kind is one of {', '.join(KINDS)}")
    return value


def _colour(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not COLOUR.fullmatch(value):
        raise PersonError("colour is #rrggbb or null")
    return value.lower()


def _birthday(value: object) -> str | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        parsed = None
    if parsed is None or not date(1900, 1, 1) <= parsed <= datetime.now(playlist.TZ).date():
        raise PersonError("birthday is a date as YYYY-MM-DD, from 1900 until today, or null")
    return parsed.isoformat()


def _role(value: object) -> str:
    if value not in ROLES:
        raise PersonError(f"role is one of {', '.join(ROLES)}")
    return value


def _row(connection: sqlite3.Connection, person_id: int) -> dict | None:
    connection.row_factory = sqlite3.Row
    row = connection.execute("SELECT * FROM people WHERE id=?", (person_id,)).fetchone()
    if row is None:
        return None
    roles = {item[0] for item in connection.execute("SELECT role FROM callers WHERE person_id=? AND revoked_at IS NULL "
                                                    "AND role IN ('admin', 'family')", (person_id,))}
    return {**dict(row), "role": "admin" if "admin" in roles else "family" if roles else "none"}


def _would_orphan(connection: sqlite3.Connection, person_id: int) -> bool:
    """True when the person holds a live Admin caller and no other live Admin exists (the write lock is held)."""
    other = connection.execute("SELECT COUNT(*) FROM callers WHERE role='admin' AND revoked_at IS NULL "
                               "AND person_id IS NOT ?", (person_id,)).fetchone()[0]
    return other == 0


def listing(path: Path | None = None) -> list[dict]:
    with closing(store.connect(path)) as connection:
        ids = [row[0] for row in connection.execute("SELECT id FROM people ORDER BY id")]
        return [row for row in (_row(connection, person_id) for person_id in ids) if row is not None]


def get(person_id: int, path: Path | None = None) -> dict | None:
    with closing(store.connect(path)) as connection:
        return _row(connection, person_id)


def _set_role(connection: sqlite3.Connection, person: dict, role: str) -> str | None:
    """Make `role` the person's live role; the new token (family or admin), else None. Caller holds the write lock."""
    if person["role"] == role:
        return None
    if person["role"] == "admin" and role != "admin" and _would_orphan(connection, person["id"]):
        raise PersonError("this is the last Admin: make another Admin first", 409)
    connection.execute("UPDATE callers SET revoked_at=? WHERE person_id=? AND revoked_at IS NULL "
                       "AND role IN ('admin', 'family')", (callers.now().isoformat(), person["id"]))
    if role == "none":
        return None
    try:
        return callers.add(person["name"], role, person_id=person["id"], connection=connection)
    except ValueError:
        raise PersonError("a live caller already has this name; rename the person first", 409) from None


def create(body: dict, path: Path | None = None) -> tuple[dict, str | None]:
    name, kind = _name(body.get("name")), _kind(body.get("kind"))
    colour, birthday, role = _colour(body.get("colour")), _birthday(body.get("birthday")), _role(body.get("role", "none"))
    with closing(store.connect(path)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute("INSERT INTO people(name, kind, colour, birthday, created_at) VALUES (?,?,?,?,?)",
                                        (name, kind, colour, birthday, callers.now().isoformat()))
            person = _row(connection, cursor.lastrowid)
            token = _set_role(connection, person, role)
            made = _row(connection, cursor.lastrowid)
        return made, token


def update(person_id: int, changes: dict, path: Path | None = None) -> tuple[dict, str | None]:
    """name, kind, colour, birthday and role; a key not in `changes` stays. Renaming does not rename the caller."""
    sets: dict[str, object] = {}
    if "name" in changes:
        sets["name"] = _name(changes["name"])
    if "kind" in changes:
        sets["kind"] = _kind(changes["kind"])
    if "colour" in changes:
        sets["colour"] = _colour(changes["colour"])
    if "birthday" in changes:
        sets["birthday"] = _birthday(changes["birthday"])
    role = _role(changes["role"]) if "role" in changes else None
    with closing(store.connect(path)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            person = _row(connection, person_id)
            if person is None:
                raise PersonError("no such person", 404)
            if sets:
                connection.execute(f"UPDATE people SET {', '.join(f'{key}=?' for key in sets)} WHERE id=?",
                                   (*sets.values(), person_id))
            token = _set_role(connection, {**person, **sets}, role) if role is not None else None
            changed = _row(connection, person_id)
        return changed, token


def remove(person_id: int, path: Path | None = None) -> None:
    """Revokes the person's callers, clears their `person_id` and deletes the person."""
    with closing(store.connect(path)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            person = _row(connection, person_id)
            if person is None:
                raise PersonError("no such person", 404)
            if person["role"] == "admin" and _would_orphan(connection, person_id):
                raise PersonError("this is the last Admin: make another Admin first", 409)
            connection.execute("UPDATE callers SET revoked_at=COALESCE(revoked_at, ?), person_id=NULL WHERE person_id=?",
                               (callers.now().isoformat(), person_id))
            connection.execute("DELETE FROM people WHERE id=?", (person_id,))
