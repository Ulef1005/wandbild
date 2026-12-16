"""Art import (#18). Slice 1: `add_picture`, the one way a picture becomes a card the app owns (origin `app`). The job
of slice 2 and the callers of #85 and #127 use it; it knows nothing of zips, providers or the cap.

A picture is read once (20 MB at most), its sha256 decides whether the vault has it, and a child process (the one of
upload.py, 30 s, 40 megapixels (25 for WebP and HEIC), no animation) measures it: size after the camera's rotation and the mat colour. The
file is saved as `APP_STATE/vault/pictures/<sha256>.<ext>`, byte for byte, never under the name it came with. Which
root `vault._picture` reads for an `app` card is slice 2's.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import lzma
import os
import shutil
import stat
import subprocess
import threading
import time
import uuid
import sys
import zipfile
import zlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import ai, store, tagging, upload, vault

log = logging.getLogger(__name__)

EXT = {"jpeg": "jpg", "png": "png", "webp": "webp", "heic": "heic"}  # "heic" only for a staged file: the card is a JPEG
HEIC_TIMEOUT = 120.0  # a 25 MP decode on the Pi takes longer than the 1024 px copy for a provider
HEIC_SIDE, HEIC_QUALITY = 4096, 92  # the long edge and quality of the JPEG a HEIC becomes
GIVEN = ("title", "artist", "source", "licence", "credit", "private", "family", "year", "technique", "kind", "words",
         "also", "places", "focus", "trim", "framing", "utility", "review")  # what a caller may pre-fill; the rest is measured here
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
    for a picture that is too big, not JPEG, PNG, WebP or (with `pillow-heif`) HEIC, animated, over the pixel budget, unreadable, or a card that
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
        raise Refused("the picture cannot be read" if upload.is_heic(data) else "not a JPEG, PNG or WebP picture")
    if upload.webp_animated(data):
        raise Refused("an animated picture cannot be added")
    if kind == "heic":  # the app keeps a JPEG: no screen, thumbnail or TV needs a HEIC reader. The original is not kept.
        try:
            data = tagging.copy_for_provider(data, HEIC_SIDE, HEIC_QUALITY, HEIC_TIMEOUT)
        except tagging.BadAnswer as error:
            raise Refused(str(error)) from None
        if len(data) > upload.MAX_BYTES:
            raise Refused("the picture is bigger than 20 MB once converted")
        kind = "jpeg"
    sha = hashlib.sha256(data).hexdigest()  # of the file the app keeps: the same photo twice is one card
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
        if "words" not in fields and "also" not in fields:  # the tags the AI set, kept apart so a re-tag can tell them from the owner's (#472)
            card["ai_tags"] = [*(card.get("words") or []), *(card.get("also") or [])]
        if isinstance(proposal.get("framing_proposal"), dict) and "framing" not in fields:  # the colour is measured here
            card["framing"] = {**proposal["framing_proposal"], "mat_colour": measured["mat_colour"]}
    card["id"] = card_id
    card.update({"file": f"{sha}.{EXT[kind]}", "w": measured["w"], "h": measured["h"]})
    card.setdefault("framing", {"mode": "fit", "zoom": 1.0, "mat": 0.0, "mat_colour": measured["mat_colour"]})
    known = {name for tags in store.tag_groups(path).values() for name in tags.split()}
    try:
        if fields.get("words") == []:  # the caller says: no tags (an untagged photo). The card check wants a word, so it
            vault.check_card({**card, "words": ["untagged"]}, known | {"untagged"})  # sees a stand-in; the card keeps none
        else:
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


# --- the job (slice 2) -----------------------------------------------------------------------------------------
#
# An import is rows in the store: `imports` (one job) and `import_items` (one per picture). The files wait in
# `APP_STATE/imports/<id>/` under numbers, never under the names they came with (the name is kept in the row, for
# display only). `run` reads the rows, so a killed process resumes: an item left `working` is taken up again, and the
# pictures already added are never added twice (the sha256 decides). One run at a time per process.

MAX_ENTRIES = 500          # files read from one zip
MAX_TOTAL = 1 << 30        # bytes of one zip, unpacked
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")
_running = threading.Lock()


def _home(import_id: int, state: Path | None = None) -> Path:
    return (state or store.state_dir()) / "imports" / str(int(import_id))


KINDS = ("poster", "artwork", "drawing", "photo")


def set_kind(import_id: int, kind: str, *, state: Path | None = None) -> None:
    """Every card of this import gets `kind`, and it wins over the tagger's proposal (#377). Kept in the import's own
    folder, so it survives a pause and a restart and goes with the import's files."""
    if kind not in KINDS:
        raise Refused("the kind is poster, artwork, drawing or photo")
    place = _home(import_id, state)
    place.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = place / "kind.part"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        handle.write(kind)
        handle.flush()
        os.fsync(handle.fileno())
    part.replace(place / "kind")  # whole or not there: never half written


def _kind(import_id: int, state: Path | None) -> str | None:
    try:
        found = (_home(import_id, state) / "kind").read_text().strip()
    except (OSError, ValueError):  # missing, or not text: the tagger proposes
        return None
    return found if found in KINDS else None


def set_untagged(import_id: int, *, state: Path | None = None) -> None:
    """Marks the job as one whose pictures come with `family` and `review` already given and want no tagging (the family's own
    photos of the Immich plug-in with its AI tagging off): `run` then reads no AI connection and makes no provider call. Kept in
    the import's own folder like the kind, so it survives a pause and a restart. Any other job is tagged as before."""
    place = _home(import_id, state)
    place.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = place / "untagged.part"
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        handle.write("1")
        handle.flush()
        os.fsync(handle.fileno())
    part.replace(place / "untagged")


def _untagged(import_id: int, state: Path | None) -> bool:
    return (_home(import_id, state) / "untagged").is_file()


def begin(source: str, *, path: Path | None = None, now: datetime | None = None, staging: bool = False) -> int:
    """A new import, `queued`. `source` says where it came from (`upload`, `zip`, a plug-in's name); one short line.
    With `staging` it is `paused` for the reason `staging` while its pictures are being put in, so the worker leaves it
    alone; `queue` then hands it over."""
    if not isinstance(source, str) or not source.strip() or len(source) > 100 or not source.isprintable():
        raise Refused("the source is a short line of text")
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("INSERT INTO imports(created_at, source, state, pause_reason, updated_at) VALUES (?, ?, ?, ?, ?)",
                                  (stamp, source.strip(), "paused" if staging else "queued", "staging" if staging else None,
                                   stamp)).lastrowid


def queue(import_id: int, *, path: Path | None = None, now: datetime | None = None) -> None:
    """Hand a staged import to the worker."""
    _set(import_id, "queued", None, path, now)


class NotPaused(Exception):
    """The import is not paused (it is queued, running, finished or still being staged): nothing changes."""


def resume(import_id: int, *, path: Path | None = None, now: datetime | None = None) -> dict | None:
    """Queue a paused import again; `None` for an unknown id. The worker re-checks the cause before it calls the provider,
    so a cause that still holds pauses it again with the same reason."""
    found = status(import_id, path=path)
    if found is None:
        return None
    if not _unpause(import_id, "pause_reason IS NOT 'staging'", path, now):  # one step: two calls cannot both win
        raise NotPaused()
    return status(import_id, path=path)


def _unpause(import_id: int, condition: str, path: Path | None, now: datetime | None) -> bool:
    """`queued` for an import that is still `paused` and meets `condition`, in one statement; whether it changed."""
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        return connection.execute(f"UPDATE imports SET state = 'queued', pause_reason = NULL, updated_at = ? "
                                  f"WHERE id = ? AND state = 'paused' AND {condition}", (stamp, import_id)).rowcount > 0


def resume_capped(*, path: Path | None = None, now: datetime | None = None) -> int:
    """Queue the imports the cap paused in an earlier month (house time): the cap counts a month at a time. Every other
    pause waits for a click, because tagging can cost money. Returns how many were queued."""
    clock = now or datetime.now(timezone.utc)
    this = ai.month_of(clock)
    with closing(store.connect(path)) as connection:
        rows = connection.execute("SELECT id, updated_at FROM imports WHERE state = 'paused' AND pause_reason = 'cap'").fetchall()
    queued = 0
    for import_id, stamp in rows:
        try:
            earlier = ai.month_of(datetime.fromisoformat(stamp)) < this
        except (TypeError, ValueError):
            earlier = False
        if earlier and _unpause(import_id, "pause_reason = 'cap'", path, now):  # not if a click or the worker got there first
            queued += 1
    return queued


def watch(stop: threading.Event, *, every: float = 900.0) -> threading.Thread:  # the caller sets `stop` and joins
    """A thread that, every quarter of an hour, queues the imports the cap paused in an earlier month and wakes the worker."""
    def loop():
        while not stop.is_set():
            try:
                resume_capped()
                kick()  # every round, so an import queued before a failed start is not left waiting
            except Exception:  # noqa: BLE001 - a store hiccup is tried again at the next round
                log.exception("the import watch failed")
            stop.wait(every)
    thread = threading.Thread(target=loop, name="imports-watch", daemon=True)
    thread.start()
    return thread


def sweep_staging(*, state: Path | None = None, path: Path | None = None) -> None:
    """At boot: an upload that was cut off while staging is forgotten, rows and files."""
    with closing(store.connect(path)) as connection:
        ids = [row[0] for row in connection.execute("SELECT id FROM imports WHERE state = 'paused' AND pause_reason = 'staging'")]
    for found in ids:
        discard(found, state=state, path=path)


def discard(import_id: int, *, state: Path | None = None, path: Path | None = None) -> None:
    """Forget an import that never started: its rows and its staged files. Only for one the caller has just made."""
    with closing(store.connect(path)) as connection, connection:
        if connection.execute("SELECT 1 FROM imports WHERE id = ? AND state IN ('queued', 'paused')", (import_id,)).fetchone() is None:
            return  # a worker has it: its rows and files are its own
        connection.execute("DELETE FROM import_items WHERE import_id = ?", (import_id,))
        connection.execute("DELETE FROM imports WHERE id = ?", (import_id,))
    shutil.rmtree(_home(import_id, state), ignore_errors=True)


def _item(import_id: int, name: str, error: str | None, path: Path | None) -> int:
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("INSERT INTO import_items(import_id, name, state, error) VALUES (?, ?, ?, ?)",
                                  (import_id, name[:200], "failed" if error else "waiting", error)).lastrowid


def stage(import_id: int, name: str, data: bytes, *, state: Path | None = None, path: Path | None = None) -> list[int]:
    """Put one uploaded file into the import: a picture becomes one item, a zip one item per picture inside. Returns
    the item ids. A file that is not a picture is an item that failed, with its reason; the zip's own limits (entries,
    total size, 20 MB a picture) are `Refused`. Nothing in a zip names a path: files are written under numbers."""
    found = status(import_id, path=path)
    if found is None:
        raise Refused("there is no such import")
    if found["state"] in ("running", "done"):  # a running job has taken its list; a finished one has removed its files
        raise Refused("this import is not taking pictures any more")
    place = _home(import_id, state)
    place.mkdir(parents=True, exist_ok=True, mode=0o700)
    base = os.path.basename(str(name))[:200] or "picture"
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return _stage_zip(import_id, data, place, path)
    return [_stage_one(import_id, base, data, place, path)]


FIELDS = ".fields"  # beside a staged picture: the card fields its source already knows (#300), read when the item runs


def stage_with_fields(import_id: int, name: str, data: bytes, fields: dict, *, state: Path | None = None, path: Path | None = None) -> list[int]:
    """`stage` for one picture whose source knows card fields (title, artist, source, licence, credit): they are kept beside it
    and pre-fill its card when the import runs, so the tagging, the cap and the progress work as for an upload. A field that is
    not one a caller may pre-fill is `Refused`."""
    unknown = sorted(set(fields) - set(GIVEN))
    if unknown:
        raise Refused(f"not a card field to pre-fill: {', '.join(unknown)}")
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        raise Refused("one picture is expected, not a zip")
    try:
        text = json.dumps(fields)
    except (TypeError, ValueError):
        raise Refused("the card fields cannot be stored") from None
    found = stage(import_id, name, data, state=state, path=path)
    place = _home(import_id, state)
    for item in found:
        if any(file.suffix != FIELDS for file in place.glob(f"{item}.*")):  # an item that failed has no file
            part = place / f"{item}{FIELDS}.part"
            descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as out:
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
            part.replace(place / f"{item}{FIELDS}")  # whole or not there
    return found


def _fields(place: Path, item: int) -> dict:
    """The card fields staged beside an item, or none: only names a caller may pre-fill are taken."""
    try:
        found = json.loads((place / f"{item}{FIELDS}").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in found.items() if key in GIVEN} if isinstance(found, dict) else {}


def _stage_one(import_id: int, name: str, data: bytes, place: Path, path: Path | None) -> int:
    if len(data) > upload.MAX_BYTES:
        return _item(import_id, name, "bigger than 20 MB", path)
    kind = upload.sniff_vault(data)
    if kind is None:  # a HEIC without the optional reader is skipped like any picture that cannot be read
        return _item(import_id, name, "the picture cannot be read" if upload.is_heic(data) else "not a JPEG, PNG or WebP picture", path)
    if upload.webp_animated(data):
        return _item(import_id, name, "an animated picture cannot be added", path)
    item = _item(import_id, name, None, path)
    target = place / f"{item}.{EXT[kind]}"
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as out:
        out.write(data)
    return item


def _stage_zip(import_id: int, data: bytes, place: Path, path: Path | None) -> list[int]:
    import io
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65_557))  # the entry count, read before the directory is parsed
    if end >= 0 and len(data) >= end + 12 and int.from_bytes(data[end + 10:end + 12], "little") > MAX_ENTRIES:
        raise Refused(f"the zip holds more than {MAX_ENTRIES} files")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, UnicodeError, OSError, EOFError, NotImplementedError, RuntimeError):
        raise Refused("the zip cannot be read") from None
    with archive:
        members = [info for info in archive.infolist() if not info.is_dir()]
        if len(members) > MAX_ENTRIES:
            raise Refused(f"the zip holds more than {MAX_ENTRIES} files")
        if sum(info.file_size for info in members) > MAX_TOTAL:
            raise Refused("the zip is bigger than 1 GB unpacked")
        found, taken = [], 0
        for info in members:
            name = os.path.basename(info.filename.replace("\\", "/"))
            if name.startswith(".") or "__MACOSX" in info.filename or not name.lower().endswith(EXTENSIONS):
                continue  # only picture files are read; nothing else in the zip is opened
            if info.flag_bits & 0x1:
                found.append(_item(import_id, name, "the zip is protected by a password", path))
                continue
            if info.file_size > upload.MAX_BYTES:
                found.append(_item(import_id, name, "bigger than 20 MB", path))
                continue
            try:
                with archive.open(info) as handle:
                    body = handle.read(upload.MAX_BYTES + 1)
            except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError, ValueError, UnicodeError, zlib.error,
                    lzma.LZMAError):
                found.append(_item(import_id, name, "the picture cannot be read", path))
                continue
            taken += len(body)
            if taken > MAX_TOTAL:
                raise Refused("the zip is bigger than 1 GB unpacked")
            found.append(_stage_one(import_id, name, body, place, path))
        return found


def status(import_id: int, *, path: Path | None = None) -> dict | None:
    """`{id, source, state, pause_reason, counts: {waiting, working, done, skipped, failed}, items: [...]}` or None."""
    with closing(store.connect(path)) as connection:
        job = connection.execute("SELECT id, source, state, pause_reason, created_at, updated_at FROM imports WHERE id = ?",
                                 (int(import_id),)).fetchone()
        if job is None:
            return None
        items = connection.execute("SELECT id, name, state, error, card_id FROM import_items WHERE import_id = ? ORDER BY id",
                                   (job[0],)).fetchall()
    counts = {name: 0 for name in ("waiting", "working", "done", "skipped", "failed")}
    for item in items:
        counts[item[2]] += 1
    with_mat, to_review = _results([i[4] for i in items if i[2] == "done" and i[4]], path)
    return {"id": job[0], "source": job[1], "state": job[2], "pause_reason": job[3], "created_at": job[4],
            "updated_at": job[5], "counts": counts, "with_mat": with_mat, "to_review": to_review,
            "items": [{"id": i[0], "name": i[1], "state": i[2], "error": i[3], "card_id": i[4]} for i in items]}


def _results(card_ids: list[str], path: Path | None) -> tuple[int, int]:
    """Of the cards this import made: how many have a mat colour, and how many wait in Art review (`review: needs`)."""
    with_mat = to_review = 0
    if not card_ids:
        return 0, 0
    with closing(store.connect(path)) as connection:
        for start in range(0, len(card_ids), 500):
            chunk = card_ids[start:start + 500]
            rows = connection.execute("SELECT card FROM vault_cards WHERE retired_at IS NULL AND card_id IN (%s)" % ",".join("?" * len(chunk)), chunk).fetchall()
            for (text,) in rows:
                card = store._card(text)
                with_mat += bool(isinstance(card.get("framing"), dict) and card["framing"].get("mat_colour"))
                to_review += card.get("review") == "needs"
    return with_mat, to_review


def recent(limit: int = 20, *, path: Path | None = None) -> list[dict]:
    """The last `limit` imports, newest first, as `{id, source, state, pause_reason, created_at, updated_at, counts, total}`
    (#283). An import still being put in (`staging`) is not listed; the items are not, `status` has them."""
    with closing(store.connect(path)) as connection:
        jobs = connection.execute("SELECT id, source, state, pause_reason, created_at, updated_at FROM imports "
                                  "WHERE NOT (state = 'paused' AND pause_reason = 'staging') AND source <> 'retag' ORDER BY id DESC LIMIT ?",
                                  (max(1, min(int(limit), 100)),)).fetchall()
        rows = connection.execute("SELECT import_id, state, COUNT(*) FROM import_items WHERE import_id IN (%s) GROUP BY import_id, state"
                                  % ",".join("?" * len(jobs)), [job[0] for job in jobs]).fetchall() if jobs else []
    found = {job[0]: {name: 0 for name in ("waiting", "working", "done", "skipped", "failed")} for job in jobs}
    for import_id, state, number in rows:
        found[import_id][state] = number
    return [{"id": j[0], "source": j[1], "state": j[2], "pause_reason": j[3], "created_at": j[4], "updated_at": j[5],
             "counts": found[j[0]], "total": sum(found[j[0]].values())} for j in jobs]


def _set(import_id: int, state: str, reason: str | None, path: Path | None, now: datetime | None) -> None:
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        connection.execute("UPDATE imports SET state = ?, pause_reason = ?, updated_at = ? WHERE id = ?",
                           (state, reason, stamp, import_id))


def _mark(item: int, state: str, path: Path | None, *, error: str | None = None, card_id: str | None = None,
          sha: str | None = None) -> None:
    with closing(store.connect(path)) as connection, connection:
        connection.execute("UPDATE import_items SET state = ?, error = ?, card_id = COALESCE(?, card_id), sha256 = COALESCE(?, sha256) "
                           "WHERE id = ?", (state, error, card_id, sha, item))


def run(import_id: int, *, state: Path | None = None, path: Path | None = None, transport=None,
        now: datetime | None = None) -> dict:
    """Work through the import's waiting pictures, one provider call each, and return `status`. The import ends `done`,
    or `paused` with a `pause_reason`: `key` (the provider refused the key, replace it), `cap` (the monthly cap would be
    passed by the next call), `provider` (no answer: try again), `not_set` (no AI connection) or `no_price` (the
    provider reports no cost and no price is set). A paused import is resumed by calling `run` again."""
    if not _running.acquire(blocking=False):
        return status(import_id, path=path)
    try:
        return _run(int(import_id), state, path, transport, now)
    finally:
        _running.release()


def _run(import_id: int, state: Path | None, path: Path | None, transport, now: datetime | None) -> dict:
    found = status(import_id, path=path)
    if found is None:
        raise Refused("there is no such import")
    if found["source"] == "retag":  # a re-tag of the vault, not pictures to add: its own run, the same job rows (#472)
        from . import retag
        return retag._run(import_id, state, path, transport, now)  # `run` holds the one-run lock already
    with closing(store.connect(path)) as connection:
        todo = connection.execute("SELECT id, name, state FROM import_items WHERE import_id = ? AND state IN ('waiting', 'working') "
                                  "ORDER BY id", (import_id,)).fetchall()
        created = connection.execute("SELECT created_at FROM imports WHERE id = ?", (import_id,)).fetchone()[0]
    plain = _untagged(import_id, state)  # the pictures come with their family and review: no AI connection, no call
    if todo and not plain:  # nothing to ask means nothing to configure: an import of failed or duplicate pictures can finish
        try:
            cfg = tagging.config(path)
        except tagging.KeyRefused:
            _set(import_id, "paused", "key", path, now)
            return status(import_id, path=path)
        except tagging.Unpriced:
            _set(import_id, "paused", "not_set", path, now)
            return status(import_id, path=path)
        if not tagging.priced(cfg):
            _set(import_id, "paused", "no_price", path, now)
            return status(import_id, path=path)
        words = tagging.known_words(path)
    _set(import_id, "running", None, path, now)
    place = _home(import_id, state)
    chosen = _kind(import_id, state)
    given = {"kind": chosen} if chosen else {}  # wins over what the tagger proposes
    for item, name, was in todo:
        files = sorted(file for file in place.glob(f"{item}.*") if file.suffix != FIELDS)
        if not files:
            _mark(item, "failed", path, error="the picture file is missing")
            continue
        _mark(item, "working", path)

        def tag(card, file=files[0], shown=name):
            clock = now or datetime.now(timezone.utc)
            if ai.spend(ai.month_of(clock), path) + ai.estimate(path) > ai.cap(path):
                raise tagging.CapReached()
            def record(usage):
                ai.record(clock, usage["tokens_in"], usage["tokens_out"], usage["cost"], import_id, path)
            found = tagging.propose(_read(file), cfg, words, transport=transport, record=record)
            drawing = (chosen or found.get("kind")) == "drawing"  # Art review asks who drew it, so a drawing is never straight "done"
            found["review"] = "done" if found.get("family") == "ok" and not drawing else "needs"
            found.setdefault("title", _title(shown))  # the provider's title when it gave one, else the name it came with
            return found
        try:
            result = add_picture(files[0], {**_fields(place, item), **given}, state=state, path=path,
                                 tag=None if plain else tag, now=now)
        except tagging.CapReached:
            _mark(item, "waiting", path)
            _set(import_id, "paused", "cap", path, now)
            return status(import_id, path=path)
        except tagging.KeyRefused:
            _mark(item, "waiting", path)
            _set(import_id, "paused", "key", path, now)
            return status(import_id, path=path)
        except (tagging.Transient, tagging.Unpriced):
            _mark(item, "waiting", path)
            _set(import_id, "paused", "provider", path, now)
            return status(import_id, path=path)
        except (tagging.BadAnswer, Refused) as error:
            _mark(item, "failed", path, error=str(error)[:200])
            continue
        except Exception:  # one picture must never leave the job `running`, nor be asked about again and again
            log.exception("import %s item %s failed", import_id, item)
            _mark(item, "failed", path, error="the picture could not be added")
            continue
        if result["added"] or (was == "working" and _ours(result["card_id"], created, path)):  # a killed run had added it
            _mark(item, "done", path, card_id=result["card_id"])
        else:
            _mark(item, "skipped", path, card_id=result["card_id"], error=None)
        files[0].unlink(missing_ok=True)
    _set(import_id, "done", None, path, now)
    shutil.rmtree(place, ignore_errors=True)
    return status(import_id, path=path)


def _read(file: Path) -> bytes:
    """The staged file's bytes, as `add_picture` reads them: a link is refused."""
    try:
        descriptor = os.open(file, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as handle:
            return handle.read(upload.MAX_BYTES + 1)
    except OSError:
        raise Refused("the picture cannot be read") from None


def _title(name: str) -> str:
    """A card title from the name a file came with: its stem when that is printable text, else `Untitled`."""
    stem = Path(name).stem[:120].strip()
    return stem if stem and stem.isprintable() else "Untitled"


def _ours(card_id: str, since: str, path: Path | None) -> bool:
    """Whether the card was added by the app since the import began: what a killed run leaves behind."""
    row = store.vault_cards(path).get(card_id)
    try:
        return bool(row) and row["origin"] == "app" and datetime.fromisoformat(row["imported_at"]) >= datetime.fromisoformat(since)
    except (TypeError, ValueError):
        return False


# The worker: one thread works through the queued imports, one at a time. The app starts it at boot and after an upload.
_guard = threading.Lock()
_worker: threading.Thread | None = None


def kick(*, state: Path | None = None, path: Path | None = None, transport=None, now: datetime | None = None) -> None:
    """Make sure a worker is on: it runs every `queued` import, and a `running` one a killed app left, oldest first,
    then ends. A `paused` import waits until `run` is called for it again."""
    global _worker
    with _guard:
        if _worker is not None and _worker.is_alive():
            return
        _worker = threading.Thread(target=_drain, args=(state, path, transport, now), name="imports", daemon=True)
        _worker.start()


def _drain(state: Path | None, path: Path | None, transport, now: datetime | None) -> None:
    global _worker
    last = None
    try:
        while True:
            with _guard:  # the check and the exit are one step, so an upload never finds a worker that is about to end
                with closing(store.connect(path)) as connection:
                    found = connection.execute("SELECT id FROM imports WHERE state IN ('queued', 'running') ORDER BY id LIMIT 1").fetchone()
                if found is None:
                    _worker = None
                    return
            if found[0] == last:
                time.sleep(1)  # `run` did nothing for it (another caller holds the lock): do not spin on the same row
            last = found[0]
            try:
                run(found[0], state=state, path=path, transport=transport, now=now)
            except Exception:  # noqa: BLE001 - one broken import must not stop the others, nor be tried again and again
                log.exception("import %s failed", found[0])
                _fail(found[0], state, path, now)
    except Exception:  # noqa: BLE001 - the store itself failed: end here, the next upload or boot starts a worker again
        log.exception("the import worker stopped")
        with _guard:
            _worker = None


def _fail(import_id: int, state: Path | None, path: Path | None, now: datetime | None) -> None:
    """An import the worker could not finish: unless it is already `done`, its open pictures fail and its files go."""
    try:
        with closing(store.connect(path)) as connection, connection:
            if connection.execute("SELECT state FROM imports WHERE id = ?", (import_id,)).fetchone()[0] == "done":
                return
            connection.execute("UPDATE import_items SET state = 'failed', error = 'the import stopped' "
                               "WHERE import_id = ? AND state IN ('waiting', 'working')", (import_id,))
        _set(import_id, "failed", None, path, now)
        shutil.rmtree(_home(import_id, state), ignore_errors=True)
    except Exception:  # noqa: BLE001
        log.exception("import %s could not be marked failed", import_id)
