"""One place that answers "what is the value of this setting or secret" (#7, ADR 0011, decision D2).

`get(name)` reads the `settings` table, then the `secrets` table (encrypted), then the environment, so a value the admin
app saved wins over the env and a host that only has an env keeps working. Secrets are encrypted with a key file in the
state folder (`secrets.key`, mode 0600, made on the first write). That protects a copy of the database that left the
machine; it does not protect a backup that holds the key file too. A value is never returned by any API route: only
`state(name)` is, which says Set, Missing, or Set by pairing.
"""
from __future__ import annotations

import logging
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import store

log = logging.getLogger(__name__)

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
MAX_VALUE = 4096
KEY_FILE = "secrets.key"


class ConfigError(ValueError):
    """A name or value that cannot be kept."""


def check_name(name: object) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ConfigError("name: letters, digits and _, starting with a letter, up to 64 characters")
    return name


def check_value(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_VALUE \
            or any(ord(char) < 32 for char in value):
        raise ConfigError(f"value: 1 to {MAX_VALUE} characters, no control characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ConfigError("value is not valid text") from None
    return value.strip()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def key_path() -> Path:
    return store.state_dir() / KEY_FILE


def _fernet(create: bool) -> Fernet | None:
    """The cipher for the key file; with `create`, the file is made (0600, never overwritten) when it is missing."""
    path = key_path()
    if create and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass  # another process made it first: read theirs
        else:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(Fernet.generate_key())
    try:
        return Fernet(path.read_bytes().strip())
    except (OSError, ValueError):
        return None


def _rows(sql: str, args: tuple, path: Path | None) -> list[tuple]:
    """Rows from the store, or none when it is not there yet (a host that has only its environment)."""
    database = path or store.database_path()
    if not database.exists():
        return []
    try:
        with closing(store.connect(database)) as connection:
            return connection.execute(sql, args).fetchall()
    except sqlite3.Error as error:
        log.warning("config read failed: %s", type(error).__name__)
        return []


def _secret(name: str, path: Path | None) -> str | None:
    rows = _rows("SELECT value FROM secrets WHERE name=?", (name,), path)
    if not rows:
        return None
    cipher = _fernet(create=False)
    try:
        return cipher.decrypt(rows[0][0]).decode("utf-8") if cipher else None
    except (InvalidToken, UnicodeDecodeError):
        log.warning("a stored secret could not be decrypted (key file changed?)")
        return None


def get(name: str, path: Path | None = None) -> str | None:
    """The value of `name`: settings, then secrets, then the environment; None (never "") when none has one."""
    rows = _rows("SELECT value FROM settings WHERE key=?", (name,), path)
    if rows and rows[0][0]:
        return rows[0][0]
    return _secret(name, path) or os.environ.get(name) or None


def state(name: str, path: Path | None = None) -> str:
    """`set` (a value from anywhere), `pairing` (a secret a pairing made) or `missing`. Never the value."""
    rows = _rows("SELECT source FROM secrets WHERE name=?", (name,), path)
    if rows and _secret(name, path):
        return "pairing" if rows[0][0] == "pairing" else "set"
    return "set" if get(name, path) else "missing"


def put_secret(name: str, value: str, source: str = "set", path: Path | None = None) -> None:
    name, value = check_name(name), check_value(value)
    if source not in ("set", "pairing"):
        raise ConfigError("source is set or pairing")
    cipher = _fernet(create=True)
    if cipher is None:
        raise ConfigError("the key file cannot be read")
    with closing(store.connect(path)) as connection, connection:
        connection.execute("INSERT INTO secrets(name, value, source, updated_at) VALUES (?,?,?,?) "
                           "ON CONFLICT(name) DO UPDATE SET value=excluded.value, source=excluded.source, "
                           "updated_at=excluded.updated_at",
                           (name, cipher.encrypt(value.encode("utf-8")), source, _now()))


def delete_secret(name: str, path: Path | None = None) -> bool:
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("DELETE FROM secrets WHERE name=?", (check_name(name),)).rowcount > 0


def put_setting(key: str, value: str, path: Path | None = None) -> None:
    key, value = check_name(key), check_value(value)
    with closing(store.connect(path)) as connection, connection:
        connection.execute("INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                           (key, value, _now()))


def delete_setting(key: str, path: Path | None = None) -> bool:
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("DELETE FROM settings WHERE key=?", (check_name(key),)).rowcount > 0
