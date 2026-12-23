"""Passwords, keys and private links: encrypted in the database with `secrets.key` from the data folder.

This protects a copy of the database that leaves the machine without the key file. No route returns a secret.
"""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import db

log = logging.getLogger(__name__)


def _key(folder: Path) -> bytes:
    path = folder / "secrets.key"
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=folder) as file:  # only its owner can read it
            file.write(Fernet.generate_key())
            file.flush()
            os.fsync(file.fileno())
            try:
                os.link(file.name, path)  # whole or not at all, and never over a key that is there
            except FileExistsError:
                pass
        place = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(place)  # the key is on the disk before anything that only it can open
        finally:
            os.close(place)
    return path.read_bytes().strip()


def put(name: str, value: str | None, c=None) -> None:
    with db.within(c) as c:
        if not value:
            c.execute("DELETE FROM secrets WHERE name=?", (name,))
        else:
            c.execute("INSERT INTO secrets VALUES (?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value",
                      (name, Fernet(_key(db.data_dir())).encrypt(value.encode())))


def get(name: str) -> str | None:
    with db.connect() as c:
        row = c.execute("SELECT value FROM secrets WHERE name=?", (name,)).fetchone()
    if row is None:
        return None
    try:
        return Fernet(_key(db.data_dir())).decrypt(row["value"]).decode()
    except (InvalidToken, ValueError):
        log.warning("a saved secret cannot be read: secrets.key was lost or changed")
        return None


def names(prefix: str, c=None) -> set[str]:
    with db.within(c) as c:
        return {row["name"].removeprefix(prefix) for row in c.execute("SELECT name FROM secrets")
                if row["name"].startswith(prefix)}


def forget(prefix: str, c=None) -> None:
    with db.within(c) as c:
        for name in names(prefix, c):
            put(prefix + name, None, c)
