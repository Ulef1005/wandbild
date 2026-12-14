"""Art import (#18). Slice 1: `add_picture`, the one way a picture becomes a card the app owns (origin `app`). The job
of slice 2 and the callers of #85 and #127 use it; it knows nothing of zips, providers or the cap.

A picture is read once (20 MB at most), its sha256 decides whether the vault has it, and a child process (the one of
upload.py, 30 s, 40 megapixels, no animation) measures it: size after the camera's rotation and the mat colour. The
file is saved as `APP_STATE/vault/pictures/<sha256>.<ext>`, byte for byte, never under the name it came with. Which
root `vault._picture` reads for an `app` card is slice 2's.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import stat
import subprocess
import uuid
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import store, upload, vault

EXT = {"jpeg": "jpg", "png": "png", "webp": "webp"}
GIVEN = ("title", "artist", "source", "licence", "credit", "private", "family", "year", "technique", "kind", "words",
         "also", "places", "focus", "trim", "framing")  # what a caller may pre-fill; the rest is measured here
DEFAULT_PLACES = vault.PLACES
TIMEOUT = 30.0


class Refused(ValueError):
    """The picture is not added; the message is one line fit for the person."""


def vault_pictures(state: Path | None = None) -> Path:
    place = (state or store.state_dir()) / "vault" / "pictures"
    place.mkdir(parents=True, exist_ok=True)
    return Path(os.path.realpath(place))


def _probe(data: bytes) -> dict:
    command = [sys.executable, "-m", "wandbild.upload", "-", "0", "0", "probe"]
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, cwd=Path(__file__).resolve().parent.parent)
    except OSError:
        raise Refused("the picture cannot be read") from None
    finished = False
    try:
        try:
            out, _ = child.communicate(data, timeout=TIMEOUT)
            finished = True
        except (subprocess.TimeoutExpired, OSError):
            raise Refused("the picture takes too long to read") from None
        finally:
            if not finished:
                upload._kill(child)
        if child.returncode != 0:
            raise Refused("the picture cannot be read")
        try:
            found = json.loads(out.decode("utf-8"))
            return {"w": int(found["w"]), "h": int(found["h"]), "mat_colour": str(found["mat_colour"])}
        except (ValueError, KeyError, TypeError):
            raise Refused("the picture cannot be read") from None
    finally:
        child.stdin and child.stdin.close()


def add_picture(file: Path | str, card_fields: dict | None = None, *, state: Path | None = None, path: Path | None = None,
                tag=None, now: datetime | None = None) -> dict:
    """Adds the picture at `file` as a card. Returns `{"card_id", "added": True}`, or `{"card_id", "added": False,
    "skipped": "duplicate"}` when the vault already has the same bytes (the existing card's id). Refused (`Refused`)
    for a picture that is too big, not JPEG, PNG or WebP, animated, over the pixel budget, unreadable, or a card that
    does not pass `vault.check_card`.

    `card_fields` pre-fills title, artist, source, licence, credit, `private`, `family` and the rest of GIVEN. `tag`,
    when given, is called with the card so far and returns more fields (the tagging of slice 2); what the caller gave
    wins over it. The card is `family: ask` unless the caller or the tagging says more, so nothing reaches a screen
    unreviewed. Nothing is written when anything is refused."""
    fields = dict(card_fields or {})
    unknown = sorted(set(fields) - set(GIVEN))
    if unknown:
        raise Refused(f"not a card field to pre-fill: {', '.join(unknown)}")
    source = Path(file)
    try:
        descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)  # a link is refused, whatever happens after a check
        with os.fdopen(descriptor, "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Refused("the picture is missing or bigger than 20 MB")
            data = handle.read(upload.MAX_BYTES + 1)
    except OSError:
        raise Refused("the picture cannot be read") from None
    if len(data) > upload.MAX_BYTES:
        raise Refused("the picture is missing or bigger than 20 MB")
    kind = upload.sniff_vault(data)
    if kind is None:
        raise Refused("not a JPEG, PNG or WebP picture")
    if upload.webp_animated(data):
        raise Refused("an animated picture cannot be added")
    sha = hashlib.sha256(data).hexdigest()
    for card_id, row in store.vault_cards(path).items():
        if row["sha256"] == sha:
            return {"card_id": card_id, "added": False, "skipped": "duplicate"}
    measured = _probe(data)
    taken = set(store.vault_cards(path))
    card_id = sha[:16] if sha[:16] not in taken else sha  # an id of another picture is never taken over
    card = {"id": card_id, "title": source.stem[:120] or "Untitled", "words": [], "also": [], "family": "ask",
            "places": DEFAULT_PLACES, "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False}
    card.update(fields)
    if tag is not None:  # sees what the caller gave; what the caller gave still wins over what it proposes
        proposal = dict(tag(copy.deepcopy(card)) or {})
        card.update({key: value for key, value in proposal.items() if key in GIVEN and key not in fields})
    card["id"] = card_id
    card.update({"file": f"{sha}.{EXT[kind]}", "w": measured["w"], "h": measured["h"]})
    card.setdefault("framing", {"mode": "fit", "zoom": 1.0, "mat": 0.0, "mat_colour": measured["mat_colour"]})
    known = {name for tags in store.tag_groups(path).values() for name in tags.split()}
    try:
        vault.check_card(card, known)
    except ValueError as error:
        raise Refused(f"the card is not valid: {error}") from None
    place = vault_pictures(state)
    target = place / card["file"]
    part = place / f"{sha}-{uuid.uuid4().hex}.part"
    try:
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # private from its first byte
        with os.fdopen(descriptor, "wb") as out:
            out.write(data)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    if not store.add_app_card(card["id"], card, sha, stamp, path):
        winner = next((other for other, row in store.vault_cards(path).items() if row["sha256"] == sha), None)
        if winner is None:  # the id was taken by another picture between the check and the write: nothing keeps this file
            target.unlink(missing_ok=True)
            raise Refused("the card could not be added, try again")
        return {"card_id": winner, "added": False, "skipped": "duplicate"}  # the same bytes: the file is the winner's, kept
    return {"card_id": card["id"], "added": True}
