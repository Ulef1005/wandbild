"""The database: one SQLite file in the data folder, and the few helpers everything else uses.

Lists and small objects are JSON in a column. A change to the tables adds a step to STEPS; a step is never edited.
"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Iterator

FILE = "wandbild-gallery.db"  # not the name used before the rebuild, so an old file is never opened by mistake

STEPS = ["""
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE secrets (name TEXT PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE sessions (hash TEXT PRIMARY KEY, seen REAL NOT NULL);
CREATE TABLE displays (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, kind TEXT NOT NULL, settings TEXT NOT NULL DEFAULT '{}',
  look TEXT NOT NULL DEFAULT '{}', shows_private INTEGER NOT NULL DEFAULT 1, enabled INTEGER NOT NULL DEFAULT 1,
  token TEXT, memory TEXT NOT NULL DEFAULT '{}', hold TEXT, now TEXT, checked_at REAL);
CREATE TABLE pictures (
  id INTEGER PRIMARY KEY, sha TEXT NOT NULL UNIQUE, title TEXT NOT NULL DEFAULT '', artist TEXT NOT NULL DEFAULT '',
  date TEXT NOT NULL DEFAULT '', taken TEXT, note TEXT NOT NULL DEFAULT '', credit TEXT NOT NULL DEFAULT '',
  url TEXT NOT NULL DEFAULT '', licence TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT 'upload', origin_id TEXT,
  private INTEGER NOT NULL DEFAULT 1, never INTEGER NOT NULL DEFAULT 0, starts TEXT, ends TEXT,
  focus_x REAL NOT NULL DEFAULT 0.5, focus_y REAL NOT NULL DEFAULT 0.5, look TEXT NOT NULL DEFAULT '{}',
  width INTEGER NOT NULL, height INTEGER NOT NULL, colour TEXT NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0,
  added_at REAL NOT NULL, shown_at REAL, shown INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX pictures_origin ON pictures(origin, origin_id) WHERE origin_id IS NOT NULL;
CREATE TABLE tags (name TEXT PRIMARY KEY, topic TEXT NOT NULL);
CREATE TABLE picture_tags (
  picture INTEGER NOT NULL REFERENCES pictures(id) ON DELETE CASCADE,
  tag TEXT NOT NULL REFERENCES tags(name) ON DELETE CASCADE ON UPDATE CASCADE, PRIMARY KEY (picture, tag));
CREATE INDEX picture_tags_tag ON picture_tags(tag);
CREATE TABLE moments (
  id INTEGER PRIMARY KEY, day TEXT NOT NULL, start TEXT NOT NULL, name TEXT NOT NULL, show TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '[]', cards TEXT NOT NULL DEFAULT '[]', displays TEXT,
  before_weekday INTEGER NOT NULL DEFAULT 0);
CREATE TABLE days (date TEXT PRIMARY KEY, day TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT 'hand');
CREATE TABLE rules (id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 1, value TEXT NOT NULL);
CREATE TABLE cards (
  id INTEGER PRIMARY KEY, plugin TEXT NOT NULL, name TEXT NOT NULL, settings TEXT NOT NULL DEFAULT '{}',
  enabled INTEGER NOT NULL DEFAULT 1, result TEXT, result_at REAL, error TEXT);
CREATE TABLE history (
  at REAL NOT NULL, display INTEGER NOT NULL REFERENCES displays(id) ON DELETE CASCADE, picture INTEGER, why TEXT);
CREATE INDEX history_at ON history(at);
""",
         "ALTER TABLE picture_tags ADD COLUMN side INTEGER NOT NULL DEFAULT 0",  # 1: only in the background
         "ALTER TABLE moments ADD COLUMN every INTEGER NOT NULL DEFAULT 0",  # minutes; 0: one picture for the moment
         "ALTER TABLE moments ADD COLUMN layout TEXT NOT NULL DEFAULT ''",  # of a collage; empty: the best one
         # brightness and tone of a moment ({}: as it is), and a display's light sensor
         "ALTER TABLE moments ADD COLUMN light TEXT NOT NULL DEFAULT '{}'; ALTER TABLE displays ADD COLUMN sensor TEXT",
         # tags from a service: waiting (to be looked at), open (a person decides) or done; `decided` are never suggested again
         """CREATE TABLE suggestions (
  picture INTEGER PRIMARY KEY REFERENCES pictures(id) ON DELETE CASCADE, state TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '[]', decided TEXT NOT NULL DEFAULT '[]', tries INTEGER NOT NULL DEFAULT 0, at REAL NOT NULL)""",
         # the source europe became museums: keep turned-off choices and saved pictures linked to it
         """UPDATE settings SET value = replace(value, '"europe:', '"museums:') WHERE key='museums_off'; UPDATE OR IGNORE pictures SET origin='museums' WHERE origin='europe'"""]


def data_dir() -> Path:
    """APP_STATE, else ~/.local/share/wandbild."""
    folder = Path(os.environ.get("APP_STATE") or Path.home() / ".local/share/wandbild").expanduser()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A connection whose changes are saved together at the end, or not at all."""
    connection = sqlite3.connect(data_dir() / FILE, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def within(c: sqlite3.Connection | None):
    """This connection, so that a change is saved together with others, or a new one."""
    return nullcontext(c) if c else connect()


def migrate(path: Path | None = None) -> None:
    path = path or data_dir() / FILE
    connection = sqlite3.connect(path, timeout=15)
    try:
        os.chmod(path, 0o600)
        connection.execute("PRAGMA journal_mode=WAL")
        done = connection.execute("PRAGMA user_version").fetchone()[0]
        if done > len(STEPS):
            raise RuntimeError(f"{path.name} was made by a newer Wandbild; update the app first")
        for number, step in enumerate(STEPS[done:], done + 1):
            connection.executescript(f"BEGIN; {step}; PRAGMA user_version={number}; COMMIT;")
    finally:
        connection.close()


def setting(key: str, default=None):
    with connect() as c:
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def put_setting(key: str, value) -> None:
    put_settings({key: value})


def put_settings(values: dict, c: sqlite3.Connection | None = None) -> None:
    """All of them or none. None removes a setting."""
    with within(c) as c:
        for key, value in values.items():
            if value is None:
                c.execute("DELETE FROM settings WHERE key=?", (key,))
            else:
                c.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (key, json.dumps(value, ensure_ascii=False)))
