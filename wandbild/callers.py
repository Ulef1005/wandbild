"""Who calls the API (ADR 0011): one token per caller, kept only as a hash, revocable at any time.

A caller is a row in `callers` (docs/data-model.md). The bearer token is hashed with SHA-256 and looked up; the
token itself is never stored, logged or returned after it was shown once. An `APP_TOKEN_<NAME>` value from the
environment becomes an admin caller the first time it is used, unless a caller of that name already exists, so a
revoked one stays revoked.
"""
import argparse
import logging
import hashlib
import hmac
import os
import secrets
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from . import store

log = logging.getLogger(__name__)
ROLES = ("admin", "family", "display")
ENV_PREFIX = "APP_TOKEN_"
TOUCH_EVERY = timedelta(minutes=1)  # last_used_at is written at most this often


@dataclass(frozen=True)
class Caller:
    id: int
    name: str
    role: str
    person_id: int | None
    tv_id: int | None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def now() -> datetime:
    return datetime.now().astimezone()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _caller(row) -> Caller:
    return Caller(row["id"], row["name"], row["role"], row["person_id"], row["tv_id"])


def _touch(connection: sqlite3.Connection, row, at: datetime) -> None:
    last = row["last_used_at"]
    try:
        recent = last is not None and at - store.aware(last) < TOUCH_EVERY
    except ValueError:
        recent = False
    if not recent:
        connection.execute("UPDATE callers SET last_used_at=? WHERE id=?", (at.isoformat(), row["id"]))


def _env_name(token: str) -> str | None:
    """The name of the APP_TOKEN_<NAME> variable holding this token, lowercased, else None."""
    found = None
    for variable, value in os.environ.items():
        suffix = variable.removeprefix(ENV_PREFIX)
        if variable.startswith(ENV_PREFIX) and suffix and value and hmac.compare_digest(token.encode(), value.encode()):
            found = suffix.lower()
    return found


def authenticate(token: str, path: Path | None = None, display_only: bool = False) -> Caller | None:
    """The live caller this bearer token belongs to, or None. Records the use (at most once a minute).
    `display_only` (a token in an address): only a display caller counts, and nothing is provisioned or recorded for
    any other token."""
    if not token:
        return None
    digest, at = hash_token(token), now()
    with closing(store.connect(path)) as connection, connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM callers WHERE token_sha256=?", (digest,)).fetchone()
        if row is None and display_only:
            return None
        if row is None:
            name = _env_name(token)
            if name is None or connection.execute("SELECT 1 FROM callers WHERE name=?", (name,)).fetchone():
                return None  # not a token we know, or an environment name that already has a caller: stays as it is
            try:
                connection.execute(
                    "INSERT INTO callers(name, role, token_sha256, created_at, last_used_at) VALUES (?, 'admin', ?, ?, ?)",
                    (name, digest, at.isoformat(), at.isoformat()))
            except sqlite3.IntegrityError:  # two first requests at once: the other one won
                pass
            row = connection.execute("SELECT * FROM callers WHERE token_sha256=?", (digest,)).fetchone()
            return _caller(row) if row and row["revoked_at"] is None else None
        if row["revoked_at"] is not None or (display_only and row["role"] != "display"):
            return None
    try:  # best effort, in its own transaction: a store that cannot be written still authenticates
        with closing(store.connect(path)) as connection, connection:
            _touch(connection, row, at)
    except sqlite3.Error as error:
        log.warning("last_used_at not written: %s", type(error).__name__)
    return _caller(row)


def add(name: str, role: str, tv_id: int | None = None, person_id: int | None = None, path: Path | None = None,
        connection: sqlite3.Connection | None = None) -> str:
    """Create a caller and return its token, the only time it exists in clear."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    if (role == "display") != (tv_id is not None):
        raise ValueError("a display caller needs --tv, and no other role takes one")
    if role == "display" and person_id is not None:
        raise ValueError("a display caller belongs to no person")
    token = new_token()
    sql = "INSERT INTO callers(name, role, token_sha256, person_id, tv_id, created_at) VALUES (?, ?, ?, ?, ?, ?)"
    values = (name, role, hash_token(token), person_id, tv_id, now().isoformat())
    try:
        if connection is not None:  # the caller's transaction: it commits or rolls back with the caller's other writes
            connection.execute(sql, values)
        else:
            with closing(store.connect(path)) as own, own:
                own.execute(sql, values)
    except sqlite3.IntegrityError as error:
        raise ValueError(f"cannot add caller {name!r}: {error}") from error
    return token


def revoke(name: str, path: Path | None = None) -> int:
    """Revoke the live caller of this name; returns how many were revoked (0 or 1)."""
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("UPDATE callers SET revoked_at=? WHERE name=? AND revoked_at IS NULL",
                                  (now().isoformat(), name)).rowcount


class LastAdmin(Exception):
    """The change would leave no live Admin."""


def people_callers(path: Path | None = None) -> list[dict]:
    """The admin and family callers, never a display's, oldest first; revoked ones show with `revoked_at`. No token."""
    with closing(store.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        return [{key: row[key] for key in ("id", "name", "role", "person_id", "created_at", "last_used_at", "revoked_at")}
                for row in connection.execute("SELECT * FROM callers WHERE role IN ('admin', 'family') ORDER BY id")]


def create_person_caller(name: str, role: str, person_id: int | None = None, path: Path | None = None) -> dict:
    """An admin or family caller and its token in one transaction; the row read back is the one written."""
    with closing(store.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            token = add(name, role, person_id=person_id, connection=connection)
            row = connection.execute("SELECT * FROM callers WHERE token_sha256=?", (hash_token(token),)).fetchone()
        return {key: row[key] for key in ("id", "name", "role", "person_id", "created_at", "last_used_at",
                                          "revoked_at")} | {"token": token}


def live_admins(connection: sqlite3.Connection) -> int:
    return connection.execute("SELECT COUNT(*) FROM callers WHERE role='admin' AND revoked_at IS NULL").fetchone()[0]


def revoke_person_caller(caller_id: int, path: Path | None = None) -> dict | None:
    """Revoke one live admin or family caller by id. None when there is none (unknown, a display's, or already
    revoked); LastAdmin when it is the last live Admin. The count and the write share one write lock."""
    with closing(store.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM callers WHERE id=? AND role IN ('admin', 'family') "
                                     "AND revoked_at IS NULL", (caller_id,)).fetchone()
            if row is None:
                return None
            if row["role"] == "admin" and live_admins(connection) <= 1:
                raise LastAdmin
            stamp = now().isoformat()
            connection.execute("UPDATE callers SET revoked_at=? WHERE id=?", (stamp, caller_id))
        return {key: row[key] for key in ("id", "name", "role", "person_id", "created_at", "last_used_at")} | {
            "revoked_at": stamp}


def listing(path: Path | None = None) -> list[dict]:
    with closing(store.connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        return [{key: row[key] for key in ("id", "name", "role", "person_id", "tv_id", "created_at", "last_used_at", "revoked_at")}
                for row in connection.execute("SELECT * FROM callers ORDER BY id")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wandbild.store caller", description="Manage API callers.")
    commands = parser.add_subparsers(dest="action", required=True)
    add_command = commands.add_parser("add", help="create a caller and print its token once")
    add_command.add_argument("name")
    add_command.add_argument("--role", choices=ROLES, default="admin")
    add_command.add_argument("--tv", type=int, help="the display's id (display role only)")
    add_command.add_argument("--person", type=int, help="the person's id")
    revoke_command = commands.add_parser("revoke", help="revoke the live caller of this name")
    revoke_command.add_argument("name")
    commands.add_parser("list", help="list every caller, never a token")
    link_command = commands.add_parser("link", help="print a one-time setup link (15 minutes, works once) that makes "
                                                    "an Admin on a device; needs APP_URL")
    link_command.add_argument("--name", default="admin", help="the Admin's caller name (default admin)")
    args = parser.parse_args(argv)
    try:
        if args.action != "link":  # a link writes a file only: it must never create or change a database
            store.migrate()
        if args.action == "add":
            token = add(args.name, args.role, args.tv, args.person)
            try:
                print(token, flush=True)
            except OSError:  # the token was not seen: the caller must not stay behind
                revoke(args.name)
                print(f"the token could not be written; caller {args.name!r} revoked, add it again", file=sys.stderr)
                return 1
        elif args.action == "link":
            from . import setuplink  # imports this module
            print(setuplink.mint(args.name), flush=True)
        elif args.action == "revoke":
            if not revoke(args.name):
                print(f"no live caller named {args.name!r}", file=sys.stderr)
                return 1
            print(f"revoked {args.name}")
        else:
            for row in listing():
                state = "revoked" if row["revoked_at"] else "live"
                print(f"{row['id']}\t{row['name']}\t{row['role']}\t{state}\tlast used {row['last_used_at'] or 'never'}")
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
        print(f"caller {args.action} failed: {error}", file=sys.stderr)
        return 1
    return 0
