"""The picture vault: cards checked against the schema and the word list, imported from the vault
folder, and a picture for a block by a word.

The vault folder (`~/wandbild-vault` by default, APP_VAULT) holds `cards.json` and `pictures/`; the poster-cards
skill writes it, the app only reads it. The import keeps each card and its picture's sha256 in `vault_cards`; the
pictures stay in the folder. A card retired once stays retired. Which card each block showed, and when, is kept in
APP_STATE/vault-shown.json, written only by `pick` with remember=True (the engine). `vault-shown-count.json` beside it
counts the days each card was shown (#276).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import sqlite3
import sys
import tempfile
import threading
from datetime import date, datetime
from pathlib import Path

from . import store

REVIEW = ("needs", "done", "refused")  # the card field `review` (#19): a missing value reads as done
STATUSES = ("ok", "ask", "no", "template", "retired")  # the card field `family`; only ok is shown
KINDS = ("poster", "artwork", "drawing", "photo")  # the card field `kind` (optional on a folder card, #20)
PLACES = "wsjf"
_shown_lock = threading.Lock()
log = logging.getLogger(__name__)


def word_list(path: Path | None = None) -> dict[str, str]:
    """The word list, kept in the store (the tags table; `wandbild/vault-words.json` only seeds it): topic -> its tags,
    separated by spaces (the shape of `list` in cards.json). `path` is the database."""
    return store.tag_groups(path)


def words(groups: dict[str, str]) -> set[str]:
    return {word for group in groups.values() for word in group.split()}


def _number(value, low: float, high: float, name: str, below: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:  # value != value: NaN
        raise ValueError(f"{name} is not a number")
    if value < low or (value >= high if below else value > high):
        raise ValueError(f"{name} {value} is out of range")


FRAMING_KEYS = ("mode", "zoom", "mat", "mat_colour")
FRAMING_MODES = ("fit", "fill")


def _check_framing(framing) -> None:
    """`framing` is optional: {mode: fit|fill, zoom 1.0-1.5, mat 0-0.10 of the screen height, mat_colour #rrggbb}.
    All four keys, no others; a card without it renders by `trim` as before (#21)."""
    if framing is None:
        return
    if not isinstance(framing, dict) or set(framing) != set(FRAMING_KEYS):
        raise ValueError(f"framing is an object with {', '.join(FRAMING_KEYS)}")
    if framing["mode"] not in FRAMING_MODES:
        raise ValueError(f"framing mode is one of {', '.join(FRAMING_MODES)}")
    _number(framing["zoom"], 1.0, 1.5, "framing zoom")
    _number(framing["mat"], 0, 0.10, "framing mat")
    colour = framing["mat_colour"]
    if not isinstance(colour, str) or len(colour) != 7 or colour[0] != "#" or set(colour[1:].lower()) - set("0123456789abcdef"):
        raise ValueError("framing mat_colour is a colour like #f4efe6")


def check_card(card, known: set[str]) -> None:
    """Raises ValueError naming what is wrong. Fields not named here pass unchecked."""
    if not isinstance(card, dict):
        raise ValueError("not an object")
    if isinstance(card.get("id"), bool) or not isinstance(card.get("id"), (int, str)) or card["id"] == "":
        raise ValueError("no id")
    for field in ("words", "also"):
        value = card.get(field)
        if not isinstance(value, list) or not all(isinstance(word, str) for word in value):
            raise ValueError(f"{field} is not a list of words")
        if field == "words" and not value and card.get("kind") != "photo":  # a photo from the family's Immich may come with no tags (#29)
            raise ValueError("words is empty")
        unknown = sorted(set(value) - known)
        if unknown:
            raise ValueError(f"{field}: not in the word list: {', '.join(unknown)}")
    if card.get("family") not in STATUSES:
        raise ValueError(f"family {card.get('family')!r} is not one of {', '.join(STATUSES)}")
    if card.get("kind") not in (None, "") and card["kind"] not in KINDS:  # "" reads as no kind
        raise ValueError(f"kind {card['kind']!r} is not one of {', '.join(KINDS)}")
    places = card.get("places")
    if not isinstance(places, str) or not places or set(places) - set(PLACES):
        raise ValueError(f"places {places!r} is not made of {PLACES}")
    focus, trim = card.get("focus"), card.get("trim")
    if not isinstance(focus, list) or len(focus) != 2:
        raise ValueError("focus is not [x, y]")
    for value in focus:
        _number(value, 0, 1, "focus")
    if not isinstance(trim, list) or len(trim) != 4:
        raise ValueError("trim is not four numbers")
    for value in trim:
        _number(value, 0, 0.4, "trim", below=True)
    _check_framing(card.get("framing"))
    if card.get("review") is not None and card["review"] not in REVIEW:
        raise ValueError(f"review {card['review']!r} is not one of {', '.join(REVIEW)}")
    drawn = card.get("drawn_by")
    if drawn is not None and (isinstance(drawn, bool) or not isinstance(drawn, int) or drawn <= 0):
        raise ValueError("drawn_by is a person's id")
    file = card.get("file")
    if not isinstance(file, str) or not file or "/" in file or "\\" in file or file.startswith("."):
        raise ValueError(f"file {file!r} is not a file name in pictures/")
    if not isinstance(card.get("private"), bool):
        raise ValueError("private is not true or false")
    for field in ("w", "h"):
        if isinstance(card.get(field), bool) or not isinstance(card.get(field), int) or card[field] <= 0:
            raise ValueError(f"{field} is not a size in pixels")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Refused(ValueError):
    """No card was accepted: nothing imported. `refused` holds every card's reason."""

    def __init__(self, message: str, refused: list) -> None:
        super().__init__(message)
        self.refused = refused


def import_(folder: Path, *, now: datetime | None = None, path: Path | None = None, retire_many: bool = False,
            retire_gone: bool = True) -> dict:
    """Reads `cards.json` and the pictures (never writes the folder) and updates `vault_cards`.

    A new card is added; a known one gets its card and hash again; a card marked retired, or gone from the vault, gets
    `retired_at` once and keeps it. With `retire_gone=False` (the plug-in, which runs unattended) a card gone from the
    file is left as it is and only counted in `gone`: a retirement is never undone, so only a person retires by
    absence. Returns {added, updated, retired, kept, gone, refused: [[id, reason]], list_differences}; `kept` counts the app's
    cards (origin `app`, or edited) the folder left alone: they are never retired by absence either."""
    folder = Path(folder)
    now = (now or datetime.now().astimezone()).isoformat()
    vault = json.loads((folder / "cards.json").read_text(encoding="utf-8"))
    if not isinstance(vault, dict) or not isinstance(vault.get("cards"), list) or not vault["cards"]:
        raise ValueError("cards.json has no list of cards; nothing imported")  # never retire a whole vault
    master = word_list(path)
    known = words(master)
    groups = vault.get("list")
    theirs = words(groups) if isinstance(groups, dict) and all(isinstance(v, str) for v in groups.values()) else set()
    differences = ([f"only in the vault: {word}" for word in sorted(theirs - known)]
                   + [f"only in the repo: {word}" for word in sorted(known - theirs)])
    stored = store.vault_cards(path)
    rows, refused, seen, recognised, spared, marked = [], [], set(), set(), set(), set()
    counts = {"added": 0, "updated": 0, "retired": 0, "kept": 0}
    ids = [str(c.get("id")) for c in vault["cards"] if isinstance(c, dict) and isinstance(c.get("id"), (int, str))
           and not isinstance(c.get("id"), bool) and c.get("id") != ""]
    twice = {card_id for card_id in ids if ids.count(card_id) > 1}  # every entry of a repeated id is refused
    for card in vault["cards"]:
        raw_id = card.get("id") if isinstance(card, dict) else None
        known_id = isinstance(raw_id, (int, str)) and not isinstance(raw_id, bool) and raw_id != ""
        card_id = str(raw_id) if known_id else "?"
        old = stored.get(card_id) if known_id else None
        if known_id:
            seen.add(card_id)
        if known_id and card_id in twice:
            refused.append([card_id, "id twice in cards.json"])
            spared.add(card_id)
            continue
        if old and old["retired_at"]:
            continue  # seen, but not counted as recognised: only a live card shows the file is the vault's  # retired stays retired, whatever its card or picture now
        if old and (old["origin"] == "app" or old["edited_at"]):
            recognised.add(card_id)  # the app's card: the folder does not change it, retire it or bring it back
            counts["kept"] += 1
            continue
        if known_id and card.get("family") == "retired":  # leaving the vault: its picture may already be gone
            if old:
                recognised.add(card_id)
                marked.add(card_id)  # a live card the file now marks retired: counts against the cap below
                rows.append((card_id, {**old["card"], "family": "retired"}, old["sha256"], old["imported_at"], now))
            else:  # kept as retired, so it is never imported later as new
                rows.append((card_id, card, "", now, now))
            counts["retired"] += 1
            continue
        try:
            check_card(card, known)
            picture = _picture(folder, card["file"])
            if picture is None:
                raise ValueError(f"no picture {card['file']}")
            info = picture.stat()
            sha = _sha256(picture)
        except (ValueError, OSError) as error:
            refused.append([card_id, str(error)])
            if known_id:
                spared.add(card_id)  # a stored card whose entry is refused is not retired
            continue
        recognised.add(card_id)
        kept = {**card, "_file": {"size": info.st_size, "mtime": info.st_mtime}}
        counts["updated" if old else "added"] += 1
        rows.append((card_id, kept, sha, now, None))
    if not recognised and (refused or (stored and any(not old["retired_at"] for old in stored.values()))):
        raise Refused("no card of cards.json was accepted; nothing imported", refused)  # never retire a whole vault
    live = [card_id for card_id, old in stored.items()
            if not old["retired_at"] and old["origin"] != "app" and not old["edited_at"]]  # the app's cards are not the folder's to retire
    gone = [card_id for card_id in live if card_id not in seen and card_id not in spared]
    retiring = len(marked) + (len(gone) if retire_gone else 0)
    left = (set(live) - set(marked) - (set(gone) if retire_gone else set())) | {row[0] for row in rows if row[4] is None}
    if (retiring > max(5, len(live) // 2) or (live and not left)) and not retire_many:  # never undone
        raise ValueError(f"cards.json would retire {retiring} of {len(live)} cards; nothing imported "
                         "(run again with --retire-many if that is meant)")
    if not retire_gone:
        store.save_vault_cards(rows, path)
        return {**counts, "gone": len(gone), "refused": refused, "list_differences": differences}
    for card_id in gone:
        old = stored[card_id]
        rows.append((card_id, old["card"], old["sha256"], old["imported_at"], now))  # gone from the vault
        counts["retired"] += 1
    store.save_vault_cards(rows, path)
    return {**counts, "gone": 0, "refused": refused, "list_differences": differences}


# --- a picture by a word ------------------------------------------------------------------------------------------


def shown_file() -> Path:
    return store.state_dir() / "vault-shown.json"


def _shown() -> dict:
    try:
        shown = json.loads(shown_file().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"cards": {}, "blocks": {}}
    except ValueError as error:  # a damaged file: start from the oldest card again, never fail the block
        log.warning("vault-shown.json cannot be read, picks start afresh: %s", error)
        return {"cards": {}, "blocks": {}}
    except OSError as error:  # maybe only for a moment: pick without it, and never overwrite it
        log.warning("vault-shown.json cannot be read, not saved this time: %s", type(error).__name__)
        return {"cards": {}, "blocks": {}, "unreadable": True}
    cards = shown.get("cards") if isinstance(shown, dict) else None
    blocks = shown.get("blocks") if isinstance(shown, dict) else None
    cards = {k: v for k, v in cards.items() if isinstance(v, str)} if isinstance(cards, dict) else {}
    blocks = {k: v for k, v in blocks.items() if isinstance(v, dict)} if isinstance(blocks, dict) else {}
    return {"cards": cards, "blocks": blocks}


def count_file() -> Path:
    return store.state_dir() / "vault-shown-count.json"


def shown_counts() -> dict[str, dict]:
    """How often each card was shown: card_id -> {count, last}. `count` is the number of days the card was picked for a
    block (a block keeps its card all day, and two blocks showing it the same day count once); `last` is the latest
    such day. Kept beside vault-shown.json, which holds only the last day; a missing or damaged file is no counts."""
    try:
        found = json.loads(count_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    cards = found.get("cards") if isinstance(found, dict) else None
    return {str(card_id): {"count": row["count"], "last": row["last"]} for card_id, row in cards.items()
            if isinstance(row, dict) and isinstance(row.get("count"), int) and not isinstance(row["count"], bool)
            and row["count"] > 0 and isinstance(row.get("last"), str)} if isinstance(cards, dict) else {}


def _count_shown(card_id: str, today: str) -> None:
    """Counts `card_id` as shown on `today` once, in the caller's lock. Never raises: a count that cannot be kept
    must not stop a block from getting its picture."""
    try:
        counts = shown_counts()
        if counts.get(card_id, {}).get("last") == today:
            return
        counts[card_id] = {"count": counts.get(card_id, {}).get("count", 0) + 1, "last": today}
        _save_shown({"cards": counts}, count_file())
    except (OSError, ValueError) as error:
        log.warning("vault-shown-count.json not saved: %s", type(error).__name__)


def _save_shown(shown: dict, target: Path | None = None) -> None:
    target = target or shown_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=target.parent, prefix=target.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(shown, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, target)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _picture(folder: Path, file: str) -> Path | None:
    """The picture file, only when it is a plain file inside pictures/ (a link out of the vault is refused)."""
    try:
        root = (folder / "pictures").resolve()
        picture = (root / file).resolve()
        return picture if picture.is_relative_to(root) and picture.is_file() else None
    except (OSError, RuntimeError, ValueError, TypeError):  # a link loop, a permission error
        return None


def _usable(row: dict, folder: Path) -> Path | None:
    """The picture, when it is there and unchanged since the import: same size and time count as unchanged, else
    it is hashed again. The sha256 `pick` returns is the one taken at the import."""
    file = row["card"].get("file") if isinstance(row.get("card"), dict) else None
    if row.get("origin") == "app":
        folder = app_folder()  # a picture the app imported lives in its own root, not in the poster-cards folder (#281)
    picture = _picture(folder, file) if isinstance(file, str) and file else None
    if picture is None:
        return None
    try:
        info = picture.stat()
        kept = row["card"].get("_file")
        kept = kept if isinstance(kept, dict) else {}
        if (info.st_size, info.st_mtime) != (kept.get("size"), kept.get("mtime")) and _sha256(picture) != row["sha256"]:
            return None
    except OSError:
        return None
    return picture


def _showable(row: dict, folder: Path) -> Path | None:
    """`_usable`, and a picture a TV page can show: Chromium on rasp reads no HEIC, so a HEIC card (optional import,
    #281) is in the vault and has its thumbnail but is never picked until it is converted."""
    picture = _usable(row, folder)
    return None if picture is None or picture.suffix.lower() in (".heic", ".heif") else picture


def _whole(card) -> bool:
    """A stored card still in the shape check_card wants (an older or hand-edited row is skipped, never raised)."""
    try:
        own = set(card.get("words", [])) | set(card.get("also", []))
        check_card(card, own)
    except (ValueError, TypeError, AttributeError):
        return False
    return True


def app_folder() -> Path:
    """The root of the pictures the app imported (`pictures/` inside it): `APP_STATE/vault`."""
    return store.state_dir() / "vault"


def vault_folder() -> Path:
    return Path(os.environ.get("APP_VAULT") or "~/wandbild-vault").expanduser()


def fitting_cards(words: list[str], place: str, rows: dict, never: list[str] | None = None, day: date | None = None,
                  kinds: list[str] | None = None) -> dict:
    """The stored rows `pick` may choose from: not retired, in the shape check_card wants, `family` ok, one of `words`
    in `words` (not `also`) and the place in `places`. `never` is a list of tag names or card ids that hold for `day`
    (the caller has already applied the rules' own dates): a card with such a tag (in `words` or `also`) or id is dropped. `day` is the
    day those entries were chosen for; it changes nothing here. `kinds` (#415, a display's allowed kinds): only cards of
    those kinds, so a card with no kind shows only when this is None (no limit)."""
    wanted, kept_out = set(words), {str(item) for item in never or ()}
    return {card_id: row for card_id, row in rows.items()
            if not row["retired_at"] and _whole(row["card"]) and row["card"]["family"] == "ok"
            and (kinds is None or row["card"].get("kind") in kinds)
            and wanted & set(row["card"]["words"]) and place in set(row["card"]["places"])
            and str(card_id) not in kept_out and not kept_out & (set(row["card"]["words"]) | set(row["card"].get("also", [])))}


def _when(key: object) -> str:
    """A shown key as one sortable time: a day is its midnight, a refresh period (`<date>T<HH>`) its hour."""
    text = key if isinstance(key, str) else ""
    return text + "T00" if len(text) == 10 else text


def pick(word: str, place: str, block: str, day: date, *, remember: bool = True, folder: Path | None = None,
         path: Path | None = None, avoid: frozenset[str] | set[str] = frozenset(), never: list[str] | None = None,
         period: str | None = None, owner: str | int | None = None, kinds: list[str] | None = None) -> dict | None:
    """The picture for a block: an ok card, not retired, with the word in `words` (not `also`: those words are visible
    but not the subject, as the poster-cards instruction says) and the place in `places`. A block
    keeps its card for that word all day; on a new day it gets the fitting card shown longest ago (never shown first,
    ties by id). A card in `avoid` (already on the same screen) comes last, so two blocks show one card only when
    nothing else fits. None: no picture fits, and the block shows the word. remember=False (the preview) writes
    nothing. `never`: see `fitting_cards`. `period` (#293, the refresh rate) replaces the day as the key a card is kept
    for, so a new period gets a new card; the block id then also names its `owner` (the display), so displays that
    share a screen each keep their own card. Without a period nothing differs from a daily display. `kinds`: see `fitting_cards`."""
    if not (isinstance(place, str) and len(place) == 1 and place in PLACES):
        raise ValueError(f"place {place!r} is not one of {', '.join(PLACES)}")
    folder = Path(folder) if folder else vault_folder()
    with _shown_lock:
        shown = _shown()
        rows = store.vault_cards(path)
        fitting = fitting_cards([word], place, rows, never, day, kinds)
        today = period or day.isoformat()  # the key a card is kept for: the day, or the refresh period
        if period and owner is not None:
            block = f"{block}@{owner}"
        kept = shown["blocks"].get(block)
        order = sorted(fitting, key=lambda card_id: (_when(shown["cards"].get(card_id)), card_id))
        order.sort(key=lambda card_id: card_id in avoid)  # stable: the order above holds within each group
        if kept and kept.get("day") == today and kept.get("word") == word \
                and isinstance(kept.get("card_id"), str) and kept["card_id"] in fitting:
            order.remove(kept["card_id"])
            order.insert(0, kept["card_id"])  # a block keeps its card all day, even one another block took
        for card_id in order:
            picture = _showable(fitting[card_id], folder)
            if picture is None:
                continue
            card = fitting[card_id]["card"]
            keep = {"day": today, "word": word, "card_id": card_id}
            if remember and not shown.get("unreadable") and (shown["cards"].get(card_id) != today
                                                             or shown["blocks"].get(block) != keep):
                counted = today[:10]  # the count is of days, whatever the refresh rate: the day of the period, else the slot's
                if str(shown["cards"].get(card_id))[:10] != counted:
                    _count_shown(card_id, counted)
                shown["cards"][card_id] = today
                shown["blocks"][block] = keep
                try:
                    _save_shown(shown)
                except OSError as error:  # the block still gets its picture; the next pick may differ
                    log.warning("vault-shown.json not saved: %s", error)
            return _found(card_id, card, picture, fitting[card_id]["sha256"])
    return None


def _found(card_id: str, card: dict, picture: Path, sha256: str) -> dict:
    return {"card_id": card_id, "file": str(picture), "sha256": sha256,
            "focus": card["focus"], "trim": card["trim"], "title": card.get("title", ""),
            "w": card["w"], "h": card["h"], "artist": card.get("artist") or "",
            "year": card.get("year") or "", "technique": card.get("technique") or "",
            **({"kind": card["kind"]} if card.get("kind") else {}), **({"credit": card["credit"]} if card.get("credit") else {}),
            **({"framing": card["framing"]} if card.get("framing") else {})}  # only a framed card carries the key (#21)


def exists(card_id: str, path: Path | None = None) -> bool:
    """Whether the vault has this card, not retired and whole (what Show it now may name, whatever its family state)."""
    row = store.vault_cards(path).get(card_id)
    return bool(row) and not row["retired_at"] and _whole(row["card"])


def card(card_id: str, *, folder: Path | None = None, path: Path | None = None) -> dict | None:
    """One named card as `pick` returns a picture (Show it now): not retired and whole, its file there and unchanged;
    its family state, words and places are not asked, a person chose it. Nothing is written: a held picture is not
    counted as shown. None when the card or its file is not usable."""
    row = store.vault_cards(path).get(card_id)
    if not row or row["retired_at"] or not _whole(row["card"]):
        return None
    picture = _showable(row, Path(folder) if folder else vault_folder())
    return None if picture is None else _found(card_id, row["card"], picture, row["sha256"])


# What `explain` says when a stage leaves no card: it finishes "the rule <word> finds none ..." (#201).
_NONE = ("in the vault", "tagged with that word", "marked ok for the family", "that fit that place", "whose picture file can be read")
_NONE_PLACE = {"f": "that is a whole poster"}


def explain(word: str, place: str, *, folder: Path | None = None, path: Path | None = None, kinds: list[str] | None = None) -> dict | None:
    """None when `pick` would find a picture for the word and place, else `{rule, reason}` (#201): the word as the
    rule and the first condition no card meets, in the words of `_NONE` (it finishes "the rule <rule> finds none ...").
    The same conditions as `pick`, one after the other. It writes and remembers nothing (it reads the cards and checks the picture files), takes no `avoid` and no kept card, and which card comes next does
    not matter here, only whether one is left. `kinds` (#415): a display's allowed kinds, one more condition before the file."""
    if not (isinstance(place, str) and len(place) == 1 and place in PLACES):
        raise ValueError(f"place {place!r} is not one of {', '.join(PLACES)}")
    folder = Path(folder) if folder else vault_folder()
    left = [row for row in store.vault_cards(path).values() if not row["retired_at"] and _whole(row["card"])]
    steps = [(lambda row: True, _NONE[0]), (lambda row: word in row["card"]["words"], _NONE[1]),
             (lambda row: row["card"]["family"] == "ok", _NONE[2]),
             (lambda row: place in set(row["card"]["places"]), _NONE_PLACE.get(place, _NONE[3]))]
    if kinds is not None:
        steps.append((lambda row: row["card"].get("kind") in kinds, "of a kind this display shows"))
    steps.append((lambda row: _showable(row, folder) is not None, _NONE[4]))
    for keep, reason in steps:
        left = [row for row in left if keep(row)]
        if not left:
            return {"rule": word, "reason": reason}
    return None


def _line(text: str) -> str:
    """One output line: a newline from cards.json never forges a line of its own."""
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wandbild.vault")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("import", help="import cards.json and the pictures' hashes; never writes the folder")
    command.add_argument("folder", nargs="?", type=Path)
    command.add_argument("--retire-many", action="store_true",
                         help="allow one run to retire more than half of the cards (never undone)")
    args = parser.parse_args(argv)
    try:
        store.migrate()
        result = import_(args.folder or vault_folder(), retire_many=args.retire_many)
    except (OSError, ValueError, AttributeError, TypeError, RuntimeError, sqlite3.Error) as error:
        print(f"import failed, nothing written: {type(error).__name__}: {_line(str(error))}", file=sys.stderr)
        for card_id, reason in getattr(error, "refused", []):
            print(f"refused {card_id!r}: {_line(reason)}", file=sys.stderr)
        return 1
    print(f"added {result['added']}, updated {result['updated']}, retired {result['retired']}, "
          f"refused {len(result['refused'])}")
    for card_id, reason in result["refused"]:
        print(f"refused {card_id!r}: {_line(reason)}")
    for line in result["list_differences"]:
        print(f"word list: {line}")
    return 1 if result["refused"] else 0  # a refused card is a failure to look at, also when others were written


if __name__ == "__main__":
    sys.exit(main())
