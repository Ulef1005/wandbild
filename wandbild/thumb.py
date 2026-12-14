"""A small picture of a vault card for the admin app (#343): `thumb.for_card` returns a JPEG file, long edge 400 px.

The picture is read only through `vault._picture` and `vault._usable` (a plain file inside `pictures/`, unchanged since
the import) and decoded by Pillow in a child process with a hard timeout (`python -m wandbild.upload ... thumb`, the
same child as an upload, which also reads a still WebP here: the vault is mostly WebP, #357): a decoder bug or a bomb costs one process, never the app. The result is a new JPEG with no
EXIF, GPS or profile, kept in `APP_STATE/thumbs/<sha256 of the original>.jpg` so each picture is made once. The
original is never served.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import subprocess
import sys
import uuid
from pathlib import Path

from . import store, upload, vault

log = logging.getLogger(__name__)
SIDE = 400
QUALITY = 80
TIMEOUT = 20.0
PARTS = 3600  # seconds a leftover .part file is kept
_slots = threading.BoundedSemaphore(3)  # at most three decode children at once, whatever the callers do


class NoThumb(Exception):
    """The card has no thumbnail: not in the vault, retired, no readable file, or a picture the child refuses."""


def folder(state: Path | None = None) -> Path:
    place = (state or store.state_dir()) / "thumbs"
    place.mkdir(parents=True, exist_ok=True)
    return Path(os.path.realpath(place))


def for_card(card_id: str, *, path: Path | None = None, vault_dir: Path | None = None, state: Path | None = None) -> Path:
    """The thumbnail file of card `card_id`; NoThumb when there is none to make."""
    row = store.vault_cards(path).get(str(card_id))
    if row is None or row["retired_at"] or not vault._whole(row["card"]):
        raise NoThumb("not in the vault")
    original = vault._usable(row, vault_dir or vault.vault_folder())
    if original is None:
        raise NoThumb("no readable file")
    sha = row["sha256"]
    if not isinstance(sha, str) or not upload.SHA.fullmatch(sha):
        raise NoThumb("no checksum")
    place = folder(state)
    made = place / f"{sha}-{SIDE}.jpg"
    if made.is_file() and not made.is_symlink() and Path(os.path.realpath(made)).parent == place:
        return made
    try:
        if original.stat().st_size > upload.MAX_BYTES:
            log.info("thumbnail refused: %s is bigger than 20 MB", card_id)
            raise NoThumb("bigger than 20 MB")
        with original.open("rb") as handle:
            data = handle.read(upload.MAX_BYTES + 1)
    except OSError:
        raise NoThumb("no readable file") from None
    if not data or len(data) > upload.MAX_BYTES or upload.sniff_vault(data) is None:
        log.info("thumbnail refused: %s is not a JPEG, PNG or WebP, or a HEIC without pillow-heif", card_id)
        raise NoThumb("the picture cannot be read" if upload.is_heic(data) else "not a JPEG, PNG or WebP")
    if upload.webp_animated(data):
        raise NoThumb("animated")  # refused before a child decodes frames for up to the timeout, at every visit
    _tidy(place)
    if not _slots.acquire(timeout=TIMEOUT):
        raise NoThumb("busy")
    try:
        return _make(data, sha, place, made)
    finally:
        _slots.release()


def _tidy(place: Path) -> None:
    """Remove .part files an interrupted run left behind."""
    now = time.time()
    for old in place.glob("*.part"):
        try:
            if now - old.stat().st_mtime > PARTS:
                old.unlink()
        except OSError:
            pass


def _make(data: bytes, sha: str, place: Path, made: Path) -> Path:
    part = place / f"{sha}-{uuid.uuid4().hex}.part"
    command = [sys.executable, "-m", "wandbild.upload", str(part), str(SIDE), str(QUALITY), "thumb"]
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, cwd=Path(__file__).resolve().parent.parent)
    except OSError as error:
        log.warning("thumbnail child not started: %s", error)
        raise NoThumb("cannot start") from None
    finished = False
    try:
        try:
            _, stderr = child.communicate(data, timeout=TIMEOUT)
            finished = True
        except (subprocess.TimeoutExpired, OSError):
            raise NoThumb("too slow or closed early") from None
        finally:
            if not finished:
                upload._kill(child)
        if child.returncode != 0 or not part.is_file():
            log.info("thumbnail refused: %s", (stderr.decode("utf-8", "replace").strip().splitlines() or ["no output"])[-1][:200])
            raise NoThumb("the picture cannot be read")
        os.chmod(part, 0o600)
        part.replace(made)
        return made
    finally:
        part.unlink(missing_ok=True)


