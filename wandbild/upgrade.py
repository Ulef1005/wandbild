"""Take the household's things over from the version before the rebuild (0.1): pictures, people, displays, keys.

The old database is opened read-only and never changed, so the old version still runs with it. Plans are not taken over:
the old programme and the new day have nothing in common. A second run adds only what is missing.
"""
from __future__ import annotations

import io
import json
import shutil
import sqlite3
from pathlib import Path

from PIL import Image, ImageOps

from . import cards, db, intake, kit, library, walls

TAGS = {"nikolaus": "christmas", "advent": "christmas", "new_year": "new-year"}
PERMISSIONS = ("tv-{}.token", "tv-{}.ip.token")  # given on the TV itself, so nobody has to allow Wandbild again


def _cut(data: bytes, trim) -> bytes:
    """The old version kept the paper's edge in the file and cut it when drawing (top, right, bottom, left)."""
    if not trim or not any(trim):
        return data
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    top, right, bottom, left = trim
    box = (round(image.width * left), round(image.height * top),
           round(image.width * (1 - right)), round(image.height * (1 - bottom)))
    out = io.BytesIO()
    image.crop(box).save(out, "JPEG", quality=95, subsampling=0)
    return out.getvalue()


def _tags(card: dict, people: set[str]) -> list[str]:
    words = [*(card.get("words") or []), *(card.get("also") or []), *(card.get("season") or []), *(card.get("festivity") or [])]
    return [f"people:{word}" if library.tag_name(word) in people else TAGS.get(word, word) for word in words]


def _picture(card: dict, folder: Path, people: set[str]) -> bool:
    data = _cut((folder / card["file"]).read_bytes(), card.get("trim"))
    record = card.get("record") or {}
    added = library.add(data, card.get("title") or "", tags=_tags(card, people), origin="upgrade", origin_id=card["id"],
                        title=str(card.get("title") or "")[:200], artist=str(card.get("artist") or "")[:200],
                        date=str(card.get("year") or "")[:60], note=str(card.get("note") or "")[:1000],
                        private=int(card.get("private") is not False), credit=str(record.get("museum") or "")[:200],
                        url=str(record.get("source") or "")[:500], licence=str(record.get("licence") or "")[:100])
    if added["new"]:
        values = {"reviewed": True, "never": card.get("family") in ("no", "template")}
        if isinstance(card.get("focus"), list):
            values |= {"focus_x": card["focus"][0], "focus_y": card["focus"][1]}
        library.change([added["id"]], values)
    return added["new"]


def upgrade(path: Path, say=print) -> None:
    source = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    tables = {row[0] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "vault_cards" not in tables:
        raise SystemExit(f"{path} is not a database of Wandbild 0.1.")
    people = list(source.execute("SELECT name, birthday FROM people")) if "people" in tables else []
    names = {library.tag_name(person["name"]) for person in people}

    folder, new, missing = path.parent / "pictures", 0, []
    known = {picture["origin_id"] for picture in library.find() if picture["origin"] == "upgrade"}
    rows = source.execute("SELECT card FROM vault_cards WHERE retired_at IS NULL").fetchall()
    for number, row in enumerate(rows, 1):
        card = json.loads(row["card"])
        if card["id"] in known or card.get("family") == "retired":
            continue
        try:
            new += _picture(card, folder, names)
        except (OSError, library.Wrong, intake.Refused) as error:
            missing.append(f"{card['id']}: {error}")
        if number % 100 == 0:
            say(f"  {number} of {len(rows)} pictures")
    say(f"{new} pictures taken over" + (f", {len(missing)} not: {'; '.join(missing[:5])}" if missing else ""))

    here, taken = {display["name"] for display in walls.every()}, {display["id"] for display in walls.every()}
    for tv in source.execute("SELECT * FROM tvs"):
        retired = "retired_at" in tv.keys() and tv["retired_at"]
        if retired or tv["name"] in here or "frame" not in tv["adapter"].lower():
            continue
        number = walls.put({"kind": "samsung-frame", "name": tv["name"], "settings": {"address": tv["address"]}})
        if tv["id"] in taken:  # its files would land on another TV's
            say(f"Display taken over: {tv['name']}. Connect it once more in Setup.")
            continue
        with db.connect() as c:  # the same number, so the same file names: both versions may share one folder
            c.execute("UPDATE displays SET id=? WHERE id=?", (tv["id"], number))
        taken.add(tv["id"])
        for name in PERMISSIONS:
            old, own = path.parent / name.format(tv["id"]), db.data_dir() / name.format(tv["id"])
            if old.exists() and not own.exists():
                shutil.copy2(old, own)
        say(f"Display taken over: {tv['name']}")

    dates = ", ".join(f"{person['name']} {person['birthday']}" for person in people if person["birthday"])
    if dates and not any(card["plugin"] == "birthdays" for card in cards.every()):
        try:
            cards.put({"plugin": "birthdays", "name": "Birthdays", "settings": {"people": dates}})
            say("Birthdays taken over")
        except (kit.NeedsSetup, ValueError) as error:
            say(f"Birthdays not taken over: {error}")
    source.close()
