"""One file with everything that is yours, and the way back.

The file is a plain tar: the pictures, the pairing of the displays, the key to the saved secrets, your own add-ons, the
database, and at the very end `wandbild.json`, which lists it all. A download that broke off has no such end.

A restore never touches what is there until the whole file was checked. It is unpacked into `restore/new`, compared
with its list and with the tables this version knows, and brought up to date there. After a person's yes, `restore/ready`
is written and the app starts anew; the start moves the old things into `before-restore` and the new ones in
(`finish`). Each move is a rename, so a power cut at any point is made good by the next start.

Add-ons are programs, so a restore never puts them to work: they wait in `restored-add-ons` for a person who moves them.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path
from queue import Empty, Full, Queue

from cryptography.fernet import Fernet
from . import __version__, auth, db, intake, kit

log = logging.getLogger(__name__)
LIST, FORMAT = "wandbild.json", 1
KEY = "secrets.key"
PICTURE = re.compile(r"pictures/([0-9a-f]{64})(\.thumb)?\.jpg")
TOKEN = re.compile(r"tv-\d{1,9}(\.ip)?\.token")
ADD_ON = re.compile(rf"({'|'.join(kit.KINDS.values())})/[A-Za-z0-9_][A-Za-z0-9_-]{{0,80}}\.py")
MOST = {"picture": 100 << 20, "database": 4 << 30, "small": 1 << 20}  # bytes for one file
FREE = 1 << 30  # bytes that stay free on the disk
LASTS = 600  # seconds a ticket is good for
BLOCK = 1 << 20
_one = threading.Lock()  # one restore at a time
_tickets: dict[str, float] = {}
_checked = ""  # names the backup that was checked last, so a yes is for that one and no other
restart: Callable[[], None] | None = None  # set by run.py: stop, and start again


class Wrong(Exception):
    """This cannot be done; the text is for a person."""


# --- tickets: the password is asked for again, because the file holds every secret -----------------------------------

def ticket() -> str:
    now = time.time()
    for old in [name for name, until in list(_tickets.items()) if until < now]:
        _tickets.pop(old, None)
    name = secrets.token_urlsafe(32)
    _tickets[name] = now + LASTS
    return name


def valid(name: str) -> bool:
    return _tickets.get(name, 0) > time.time()


def use(name: str) -> bool:
    """Spend a ticket once, for a download."""
    return _tickets.pop(name, 0) > time.time()


# --- the backup ------------------------------------------------------------------------------------------------------

def _own_files(folder: Path) -> list[Path]:
    """The small files beside the database and the pictures."""
    found = [path for path in folder.iterdir() if path.name == KEY or TOKEN.fullmatch(path.name)]
    for kind in kit.KINDS.values():
        found += (folder / kind).glob("*.py")
    return sorted(path for path in found if path.is_file() and not path.is_symlink()
                  and (path.name == KEY or TOKEN.fullmatch(path.name) or ADD_ON.fullmatch(path.relative_to(folder).as_posix())))


def _copy_of_database(to: Path) -> None:
    """Whole and at rest, while the app goes on. Nobody stays signed in through a backup."""
    with closing(sqlite3.connect(db.data_dir() / db.FILE, timeout=15)) as source, closing(sqlite3.connect(to)) as copy:
        source.backup(copy)
        copy.execute("DELETE FROM sessions")
        copy.commit()
        copy.execute("PRAGMA journal_mode=DELETE")
    os.chmod(to, 0o600)


def ready(destination: Path | None = None) -> None:
    """The database copy needs room; a backup written to `destination` also needs room there, with every picture."""
    folder = db.data_dir()
    database = (folder / db.FILE).stat().st_size
    enough = room_for(database)  # the copy is made in the data folder, wherever the backup goes
    if enough and destination is not None:
        need = database
        for path in (folder / "pictures").glob("*"):
            try:
                if path.is_file():
                    need += path.stat().st_size
            except FileNotFoundError:
                pass
        where = destination if destination.is_dir() else destination.parent
        if os.stat(folder).st_dev == os.stat(where).st_dev:
            need += database
        enough = shutil.disk_usage(where).free - need > FREE
    if not enough:
        raise Wrong("There is not enough room on the disk to make a backup.")


def write() -> Iterator[bytes]:
    """The file, piece by piece: nothing but a copy of the database is put on the disk."""
    folder, listed = db.data_dir(), {}

    def head(name: str, size: int) -> bytes:
        info = tarfile.TarInfo(name)
        info.size, info.mode, info.mtime = size, 0o600, int(time.time())
        return info.tobuf(tarfile.PAX_FORMAT)

    def file(path: Path, name: str) -> Iterator[bytes]:
        try:
            source = path.open("rb")
        except FileNotFoundError:  # removed in the app a moment ago
            return
        with source:
            left = os.fstat(source.fileno()).st_size
            yield head(name, left)
            sums = hashlib.sha256()
            yield from _padded(source, left, sums)
            listed[name] = [left, sums.hexdigest()]

    def picture(sha: str) -> Iterator[bytes]:
        for end in ("", ".thumb"):
            yield from file(folder / "pictures" / f"{sha}{end}.jpg", f"pictures/{sha}{end}.jpg")

    def have(sha: str) -> bool:
        return f"pictures/{sha}.jpg" in listed and f"pictures/{sha}.thumb.jpg" in listed

    with db.connect() as c:
        shas = [row["sha"] for row in c.execute("SELECT sha FROM pictures ORDER BY id")]
    for sha in shas:
        yield from picture(sha)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".backup-") as place:
        copy = Path(place) / db.FILE
        _copy_of_database(copy)  # after the pictures: what was added in the meantime follows, what was removed is not in it
        with closing(sqlite3.connect(copy)) as c:
            rows = [sha for sha, in c.execute("SELECT sha FROM pictures")]
            for sha in rows:
                if not have(sha):
                    yield from picture(sha)
            gone = [(sha,) for sha in rows if not have(sha)]
            c.execute("PRAGMA foreign_keys=ON")
            c.executemany("DELETE FROM pictures WHERE sha=?", gone)
            c.commit()
        for path in _own_files(folder):
            yield from file(path, path.relative_to(folder).as_posix())
        yield from file(copy, db.FILE)
    about = json.dumps({"app": "wandbild", "format": FORMAT, "version": __version__, "schema": len(db.STEPS),
                        "made": datetime.now().isoformat(timespec="seconds"), "pictures": len(rows) - len(gone),
                        "files": dict(listed)}, indent=1).encode()
    yield head(LIST, len(about))
    yield from _padded(io.BytesIO(about), len(about))
    yield b"\0" * 1024  # the end of a tar


def _padded(source, size: int, sums=None) -> Iterator[bytes]:
    left = size
    while left:
        data = source.read(min(BLOCK, left))
        if not data:
            raise OSError("a file became shorter while it was read")
        left -= len(data)
        if sums:
            sums.update(data)
        yield data
    if size % 512:
        yield b"\0" * (512 - size % 512)


def name() -> str:
    return f"wandbild-{datetime.now():%Y-%m-%d}.tar"


# --- the check -------------------------------------------------------------------------------------------------------

class Pipe(io.RawIOBase):
    """What arrives in pieces on one side is read as a file on the other. At most a few pieces wait in between."""

    def __init__(self) -> None:
        self._pieces: Queue[bytes | None] = Queue(8)
        self._rest = b""
        self._broken = False

    def give(self, data: bytes | None) -> bool:
        """None ends it. False: nobody reads anymore."""
        while not self._broken:
            try:
                self._pieces.put(data, timeout=0.2)
                return True
            except Full:
                continue
        return False

    def stop(self) -> None:
        self._broken = True

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        while not self._rest:
            if self._broken:
                raise OSError("the upload broke off")
            try:
                piece = self._pieces.get(timeout=0.2)
            except Empty:
                continue
            if piece is None:
                self._pieces.put(None)
                return b""
            self._rest = piece
        out, self._rest = (self._rest, b"") if size < 0 else (self._rest[:size], self._rest[size:])
        return out


def _place() -> Path:
    return db.data_dir() / "restore"


def forget() -> None:
    """Throw away an upload that nobody said yes to."""
    if not (_place() / "ready").exists() and not (_place() / "moving").exists():
        shutil.rmtree(_place(), ignore_errors=True)


def room_for(size: int) -> bool:
    return shutil.disk_usage(db.data_dir()).free - size > FREE


def check(source) -> dict:
    """Unpack a backup beside what is there, and look at all of it. Raises Wrong and leaves nothing when it is not whole."""
    global _checked
    if not _one.acquire(blocking=False):
        raise Wrong("Another backup is being checked. Wait until it is done.")
    try:
        if (_place() / "ready").exists():
            raise Wrong("A backup is waiting for a restart of Wandbild.")
        _checked = ""
        forget()
        new = _place() / "new"
        new.mkdir(parents=True, mode=0o700)
        try:
            about = _unpack(source, new)
            _look_at(new, about)
        except Wrong:
            forget()
            raise
        except (tarfile.TarError, sqlite3.Error, OSError, ValueError, KeyError, TypeError) as error:
            log.warning("a backup was refused: %s: %s", type(error).__name__, error)
            forget()
            raise Wrong("This file is not a whole Wandbild backup. Nothing was changed.") from None
        except BaseException:
            forget()
            raise
        _checked = secrets.token_urlsafe(16)
        return {"id": _checked, "made": about["made"], "version": about["version"], "pictures": about["pictures"],
                "add_ons": sum(1 for name in about["files"] if ADD_ON.fullmatch(name))}
    finally:
        _one.release()


def _limit(name: str) -> int:
    if PICTURE.fullmatch(name):
        return MOST["picture"]
    if name == db.FILE:
        return MOST["database"]
    if name in (KEY, LIST) or TOKEN.fullmatch(name) or ADD_ON.fullmatch(name):
        return MOST["small"] * (64 if name == LIST else 1)
    raise Wrong("This is not a Wandbild backup: it holds files that do not belong in one. Nothing was changed.")


def _unpack(source, new: Path) -> dict:
    found = {}
    with tarfile.open(fileobj=source, mode="r|") as tar:  # one pass, nothing is kept in memory; no compression is accepted
        for item in tar:
            if LIST in found or item.name in found or item.type != tarfile.REGTYPE or item.issparse() or item.size > _limit(item.name):
                raise Wrong("This is not a Wandbild backup. Nothing was changed.")
            if not room_for(item.size):
                raise Wrong("There is not enough room on the disk for this backup. Nothing was changed.")
            path = new / item.name  # the name matched one of the patterns above, so it stays inside
            path.parent.mkdir(exist_ok=True, mode=0o700)
            data = tar.extractfile(item)
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                sums = hashlib.sha256()
                while part := data.read(BLOCK):
                    sums.update(part)
                    out.write(part)
            if path.stat().st_size != item.size:
                raise Wrong("The file breaks off in the middle. Nothing was changed.")
            found[item.name] = [item.size, sums.hexdigest()]
    if LIST not in found:
        raise Wrong("The file breaks off before its end. Download the backup again. Nothing was changed.")
    about = json.loads((new / LIST).read_text(encoding="utf-8"))
    if not isinstance(about, dict) or about.get("app") != "wandbild":
        raise Wrong("This is not a Wandbild backup. Nothing was changed.")
    if about["format"] != FORMAT or about["schema"] > len(db.STEPS):
        raise Wrong(f"This backup was made by a newer Wandbild ({str(about['version'])[:20]}). Update Wandbild first. Nothing was changed.")
    del found[LIST]
    if about["files"] != found or db.FILE not in found:
        raise Wrong("The backup is not complete, or it was damaged. Nothing was changed.")
    for key in ("made", "version"):
        about[key] = str(about[key])[:40]
    return about


def _tables(connection: sqlite3.Connection) -> set:
    return {(kind, name, sql) for kind, name, sql in connection.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def _look_at(new: Path, about: dict) -> None:
    """The tables must be exactly those that its version made, so no foreign trigger or view comes in."""
    path = new / db.FILE
    with closing(sqlite3.connect(path)) as c, closing(sqlite3.connect(":memory:")) as ours:
        c.execute("PRAGMA trusted_schema=OFF")
        schema = c.execute("PRAGMA user_version").fetchone()[0]
        if not 0 < schema <= len(db.STEPS) or schema != about["schema"]:
            raise Wrong("The database in this backup was made by another version. Nothing was changed.")
        for step in db.STEPS[:schema]:
            ours.executescript(step)
        if _tables(c) != _tables(ours):
            raise Wrong("The database in this backup is not one of Wandbild's. Nothing was changed.")
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or c.execute("PRAGMA foreign_key_check").fetchone():
            raise Wrong("The database in this backup is damaged. Nothing was changed.")
        shas = [sha for sha, in c.execute("SELECT sha FROM pictures")]
        password = c.execute("SELECT value FROM settings WHERE key='password'").fetchone()
        if not password or not auth.is_saved_password(password[0]):
            raise Wrong("This backup has no password that works. Nothing was changed.")
        if (new / KEY).exists() or c.execute("SELECT 1 FROM secrets").fetchone():
            Fernet((new / KEY).read_bytes().strip())  # a missing or broken key would make every saved secret useless
    about["pictures"] = len(shas)
    for sha in shas:
        for end in ("", ".thumb"):
            if not PICTURE.fullmatch(f"pictures/{sha}{end}.jpg") or not (new / "pictures" / f"{sha}{end}.jpg").is_file():
                raise Wrong("Pictures are missing in this backup. Nothing was changed.")
    known = set(shas)
    for picture in (new / "pictures").glob("*"):
        if picture.name.split(".")[0] not in known:
            picture.unlink()  # removed in the app while the backup was written, so it does not come back
    try:
        intake.check_folder(new / "pictures")
    except intake.Refused as error:
        if "took too long" in str(error):
            raise Wrong(f"{error} Nothing was changed.") from None
        raise Wrong("A picture in this backup is damaged. Nothing was changed.") from None
    db.migrate(path)  # a step that fails does so here, not after the change
    with closing(sqlite3.connect(path)) as c:
        c.execute("DELETE FROM sessions")  # everyone signs in again, whatever the file says
        c.commit()
        c.execute("PRAGMA journal_mode=DELETE")


# --- the change ------------------------------------------------------------------------------------------------------

def accept(checked: str) -> None:
    """A person said yes to the backup that `check` gave this id. The next start does it."""
    with _one:
        if not checked or checked != _checked or not (_place() / "new" / LIST).is_file():
            raise Wrong("Choose the backup again.")
        os.sync()  # all of it is on the disk before the mark that puts it to work
        (_place() / "ready").touch(mode=0o600)
        os.sync()


def _ours(folder: Path) -> list[Path]:
    """What a restore replaces. Your own add-ons, the log and drawn pictures stay."""
    return [path for path in folder.iterdir()
            if path.name in (db.FILE, f"{db.FILE}-wal", f"{db.FILE}-shm", KEY, "pictures") or TOKEN.fullmatch(path.name)]


def finish() -> bool:
    """At the start, before anything opens the database. True: a backup took the place of what was there."""
    folder, place = db.data_dir(), _place()
    ready, moving, new, before = place / "ready", place / "moving", place / "new", folder / "before-restore"
    if ready.exists():
        if not (place / "started").exists():  # the one before that goes only now, when another takes its place
            shutil.rmtree(before, ignore_errors=True)
            (place / "started").touch(mode=0o600)
            os.sync()  # each mark is on the disk before anything that relies on it
        before.mkdir(exist_ok=True, mode=0o700)
        for path in _ours(folder):
            path.rename(before / path.name)
        os.sync()
        ready.rename(moving)
        os.sync()
    if not moving.exists():
        forget()
        return False
    for path in _ours(new):
        path.rename(folder / path.name)
    waiting = folder / "restored-add-ons"
    for kind in kit.KINDS.values():
        for path in (new / kind).glob("*.py"):
            (waiting / kind).mkdir(parents=True, exist_ok=True, mode=0o700)
            to, number = waiting / kind / path.name, 1
            while to.exists() and to.read_bytes() != path.read_bytes():  # one from an earlier restore stays as it is
                number += 1
                to = waiting / kind / f"{path.stem[:70]}_{number}.py"  # short enough for the next backup
            path.replace(to)
    os.sync()
    moving.unlink()
    shutil.rmtree(place, ignore_errors=True)
    log.info("a backup was restored; what was there before is in %s", before)
    return True
