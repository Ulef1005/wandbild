"""Your pictures and what Wandbild knows about them.

A picture is used by a plan through its information: tags (sorted by topic), the dates between which it may be shown,
who is in it, and whether it is private. `add` fills in what the file itself knows, so most uploads need a glance and
not a form; `change` edits one picture or many together.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from . import db, intake

TOPICS = ("season", "weather", "time", "occasion", "people", "subject", "shape")  # the order they are shown in
SHIPPED = {
    "season": "spring summer autumn winter",
    "weather": "sun clouds rain storm snow fog",
    "time": "morning evening night",
    "occasion": "birthday christmas easter halloween",
    "subject": "abstract adult animals city flowers forest garden modern mountains people sea still-life sunset water",
    "shape": "wide upright square",  # Wandbild sets it from the size of the picture
}
SAME = {  # what people and programs write, and the tag it means here
    "fall": "autumn", "herbst": "autumn", "winterlich": "winter", "sommer": "summer", "frühling": "spring",
    "schnee": "snow", "regen": "rain", "meer": "sea", "ocean": "sea", "beach": "sea", "strand": "sea",
    "berge": "mountains", "mountain": "mountains", "weihnachten": "christmas", "xmas": "christmas",
    "ostern": "easter", "geburtstag": "birthday", "wald": "forest", "stadt": "city", "blumen": "flowers",
    "flower": "flowers", "animal": "animals", "tiere": "animals", "sonne": "sun", "sunny": "sun", "nebel": "fog",
    "adults": "adult", "nsfw": "adult", "nude": "adult", "nudity": "adult",
}
TEXTS = {"title": 200, "artist": 200, "date": 60, "note": 1000, "credit": 200, "url": 500, "licence": 100}
FLAGS = ("private", "never", "reviewed")
MONTH_DAY = re.compile(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d)|(0[13-9]|1[0-2])-30|(0[13578]|1[02])-31")
CAMERA_NAME = re.compile(r"(img|dsc[fn]?|dcim|pxl|mvimg|image|photo|foto|picture|scan|screenshot|whatsapp.*|signal.*)?"
                         r"[\s_.()\d-]*|[0-9a-f-]{16,}", re.I)
_save_guard = threading.Lock()


class Wrong(ValueError):
    """Something the person entered cannot be saved; the text says what."""


def folder() -> Path:
    place = db.data_dir() / "pictures"
    place.mkdir(exist_ok=True, mode=0o700)
    return place


def file_of(sha: str, thumb: bool = False) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise Wrong("not a picture")
    return folder() / f"{sha}{'.thumb' if thumb else ''}.jpg"


# --- tags --------------------------------------------------------------------------------------------------------

def tag_name(text: str) -> str:
    """'  Oma Resi ' and 'oma-resi' are one tag; a known synonym becomes the shipped tag."""
    name = re.sub(r"[\s_]+", "-", str(text).strip().casefold())
    name = re.sub(r"[^\w-]", "", name).strip("-")[:40]
    return SAME.get(name, name)


def seed_tags() -> None:
    with db.connect() as c:
        c.executemany("INSERT OR IGNORE INTO tags VALUES (?,?)",
                      [(name, topic) for topic, names in SHIPPED.items() for name in names.split()])
    clean_orphans()


def clean_orphans() -> None:
    """Remove picture files and half-written parts left without a database entry after a stop."""
    with db.connect() as c:
        known = {row["sha"] for row in c.execute("SELECT sha FROM pictures")}
    keep = {f"{sha}{suffix}" for sha in known for suffix in (".jpg", ".thumb.jpg")}
    for path in folder().iterdir():
        if path.is_file() and path.name not in keep:
            if re.fullmatch(r"[0-9a-f]{64}(\.thumb)?\.jpg", path.name) or path.name.endswith(".part"):
                path.unlink(missing_ok=True)


def tags() -> list[dict]:
    """Every tag with its topic, how many pictures carry it, and for how many of them it is a main tag."""
    with db.connect() as c:
        rows = c.execute("SELECT name, topic, COUNT(picture) AS pictures, COALESCE(SUM(side=0), 0) AS main FROM tags LEFT JOIN picture_tags ON tag=name "
                         "GROUP BY name ORDER BY name").fetchall()
    order = " ".join(SHIPPED.values()).split()  # spring before summer; a tag of the household comes after, by name
    place = {name: number for number, name in enumerate(order)}
    return sorted(map(dict, rows), key=lambda row: (TOPICS.index(row["topic"]), place.get(row["name"], len(order))))


def _tag(c: sqlite3.Connection, picture: int, names, topic: str = "subject") -> None:
    """`people:mia` says where a tag that does not exist yet belongs; without it, `topic` does."""
    for text in names:
        before, _, after = str(text).partition(":")
        own = after and before in TOPICS
        name = tag_name(after if own else text)
        if not name:
            continue
        c.execute("INSERT OR IGNORE INTO tags VALUES (?,?)", (name, before if own else topic))
        c.execute("INSERT OR IGNORE INTO picture_tags (picture, tag) VALUES (?,?)", (picture, name))


def _side(c: sqlite3.Connection, picture: int, names, side: bool) -> None:
    """Say which tags of a picture are only in the background. The shape and Adult always count."""
    c.executemany("UPDATE picture_tags SET side=? WHERE picture=? AND tag=? "
                  "AND tag!='adult' AND tag NOT IN (SELECT name FROM tags WHERE topic='shape')",
                  [(int(side), picture, tag_name(name)) for name in names])


def main_tags(picture: dict) -> set[str]:
    """What the picture is about. Its other tags are only in the background and never choose it."""
    return set(picture["tags"]) - set(picture.get("side", ()))


def season(day: date, south: bool = False) -> str:
    names = ("winter", "spring", "summer", "autumn")
    return names[(day.month % 12 // 3 + (2 if south else 0)) % 4]


def shape(width: int, height: int) -> str:
    return "wide" if width > height * 1.05 else "upright" if height > width * 1.05 else "square"


# --- pictures ----------------------------------------------------------------------------------------------------

def add(data: bytes, name: str = "", *, origin: str = "upload", origin_id: str | None = None, tags=(), side=(),
        photo: bool = False, **facts) -> dict:
    """Keep a picture. `new` is False when the same file is already here; nothing is changed then.

    `facts` (title, artist, private, ...) come from the caller and win over what the file says about itself.
    A `photo` gets its season from the day it was taken, like an upload.
    """
    got = intake.take(data)
    with _save_guard:
        known = by_sha(got.sha)
        if known:
            return known | {"new": False}
        written = []
        try:
            for path, content in ((file_of(got.sha), got.picture), (file_of(got.sha, thumb=True), got.thumb)):
                part = path.with_name(f".{path.name}.{threading.get_ident()}.part")  # the same file may arrive twice at once
                try:
                    part.write_bytes(content)
                    os.chmod(part, 0o600)
                    part.replace(path)
                except BaseException:
                    part.unlink(missing_ok=True)
                    raise
                written.append(path)
            title = got.title or title_from(name)
            values = {"title": title, "artist": got.artist, "taken": got.taken, "date": (got.taken or "")[:4]} | facts
            found = [*tags, *got.keywords, shape(got.width, got.height)]
            if values["taken"] and (photo or origin == "upload"):
                found.append(season(date.fromisoformat(values["taken"]), db.setting("southern", False)))
            values |= {"sha": got.sha, "origin": origin, "origin_id": origin_id, "width": got.width, "height": got.height,
                       "colour": got.colour, "added_at": time.time()}
            with db.connect() as c:
                try:
                    picture = c.execute(f"INSERT INTO pictures ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                                        tuple(values.values())).lastrowid
                except sqlite3.IntegrityError:  # the same file sent twice at the same time
                    row = c.execute("SELECT id FROM pictures WHERE sha=?", (got.sha,)).fetchone()
                    if row is None:
                        raise
                    return get(row["id"]) | {"new": False}
                _tag(c, picture, found)
                _side(c, picture, side, True)
            return get(picture) | {"new": True}
        except BaseException:
            try:
                exists = by_sha(got.sha) is not None
            except Exception:  # noqa: BLE001 - keep the original error
                exists = True
            if not exists:
                for path in written:
                    path.unlink(missing_ok=True)
            raise


def title_from(name: str) -> str:
    """'summer_at-the-lake.jpg' is a title; 'IMG_2041.jpg' is not."""
    stem = Path(name.replace("\\", "/")).stem
    return "" if CAMERA_NAME.fullmatch(stem) else " ".join(re.sub(r"[_-]+", " ", stem).split())[:200]


def _full(row: sqlite3.Row, found: list[sqlite3.Row]) -> dict:
    picture = dict(row)
    picture["look"] = json.loads(picture["look"])
    for flag in FLAGS:
        picture[flag] = bool(picture[flag])
    return picture | {"tags": [tag["tag"] for tag in found], "side": [tag["tag"] for tag in found if tag["side"]]}


def _with_tags(c: sqlite3.Connection, rows: list[sqlite3.Row]) -> list[dict]:
    found: dict[int, list[sqlite3.Row]] = {}
    for tag in c.execute("SELECT picture, tag, side FROM picture_tags ORDER BY side, tag"):
        found.setdefault(tag["picture"], []).append(tag)
    return [_full(row, found.get(row["id"], [])) for row in rows]


def get(picture: int) -> dict | None:
    with db.connect() as c:
        row = c.execute("SELECT * FROM pictures WHERE id=?", (picture,)).fetchone()
        return _full(row, c.execute("SELECT tag, side FROM picture_tags WHERE picture=? ORDER BY side, tag",
                                   (picture,)).fetchall()) if row else None


def by_sha(sha: str) -> dict | None:
    with db.connect() as c:
        row = c.execute("SELECT id FROM pictures WHERE sha=?", (sha,)).fetchone()
    return get(row["id"]) if row else None


def find(text: str = "", tags=(), only: str | None = None) -> list[dict]:
    """Pictures, newest first. All `tags` must match. `only`: new (not yet looked at), private, never, or untagged."""
    where, values = [], []
    for word in text.split():
        where.append("(title || ' ' || artist || ' ' || note LIKE ? ESCAPE '\\' OR id IN "
                     "(SELECT picture FROM picture_tags WHERE tag LIKE ? ESCAPE '\\'))")
        safe = re.sub(r"([%_\\])", r"\\\1", word)
        values += [f"%{safe}%", f"{safe}%"]
    for tag in tags:
        where.append("id IN (SELECT picture FROM picture_tags WHERE tag=?)")
        values.append(tag_name(tag))
    filters = {"new": "reviewed=0 AND origin!='starter'", "private": "private=1", "never": "never=1",
               "untagged": "id NOT IN (SELECT picture FROM picture_tags JOIN tags ON name=tag WHERE topic!='shape')"}
    if only:
        if only not in filters:
            raise Wrong(f"unknown filter: {only}")
        where.append(filters[only])
    with db.connect() as c:
        rows = c.execute(f"SELECT * FROM pictures WHERE {' AND '.join(where) or '1'} ORDER BY added_at DESC, id DESC",
                         values).fetchall()
        return _with_tags(c, rows)


def sample() -> int | None:
    """A picture to show how pictures hang: a wide painting of the starter collection, else a wide one, else any."""
    with db.connect() as c:
        row = c.execute("SELECT id FROM pictures ORDER BY width>height AND origin='starter' DESC, width>height DESC, id DESC LIMIT 1").fetchone()
        return row["id"] if row else None


def change(pictures: list[int], values: dict, also=None) -> list[dict]:
    """Edit one picture or many. `add_tags` and `remove_tags` keep the other tags; `tags` replaces them all.
    `side_tags` are only in the background and `main_tags` are not; both change tags that the picture has.
    `topic` says where a tag that does not exist yet belongs (people, occasion, ...). `also(connection)` is saved together
    with the change."""
    values = dict(values)
    topic = values.pop("topic", "subject")
    if topic not in TOPICS:
        raise Wrong(f"unknown topic: {topic}")
    lists = {key: values.pop(key) for key in ("tags", "add_tags", "remove_tags", "side_tags", "main_tags") if key in values}
    if any(not isinstance(names, list) for names in lists.values()):
        raise Wrong("tags are a list")
    columns = {key: _checked(key, value) for key, value in values.items()}
    with db.connect() as c:
        for picture in pictures:
            if not c.execute("SELECT 1 FROM pictures WHERE id=?", (picture,)).fetchone():
                raise Wrong("This picture no longer exists.")
            if columns:
                c.execute(f"UPDATE pictures SET {', '.join(f'{key}=?' for key in columns)} WHERE id=?",
                          (*columns.values(), picture))
            if "tags" in lists:
                c.execute("DELETE FROM picture_tags WHERE picture=? AND tag NOT IN (SELECT name FROM tags WHERE topic='shape')",
                          (picture,))
            _tag(c, picture, [*lists.get("tags", []), *lists.get("add_tags", [])], topic)
            c.executemany("DELETE FROM picture_tags WHERE picture=? AND tag=?",
                          [(picture, tag_name(name)) for name in lists.get("remove_tags", [])])
            _side(c, picture, lists.get("side_tags", []), True)
            _side(c, picture, lists.get("main_tags", []), False)
        if also:
            also(c)
    return [get(picture) for picture in pictures]


def _checked(key: str, value):
    if key in TEXTS:
        if not isinstance(value, str) or len(value) > TEXTS[key]:
            raise Wrong(f"{key} is a text of at most {TEXTS[key]} characters")
        return value.strip()
    if key in FLAGS:
        if not isinstance(value, bool):
            raise Wrong(f"{key} is on or off")
        return int(value)
    if key in ("focus_x", "focus_y"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise Wrong(f"{key} is a number from 0 to 1")
        return float(value)
    if key in ("starts", "ends"):
        if value is not None and not (isinstance(value, str) and MONTH_DAY.fullmatch(value)):
            raise Wrong(f"{key} is a month and day, like 12-24")
        return value
    if key == "look":
        from . import look
        return json.dumps(look.checked(value))
    raise Wrong(f"unknown field: {key}")


def in_dates(picture: dict, day: date) -> bool:
    """Whether the picture's own dates allow this day; 12-20 to 01-06 runs across the new year."""
    starts, ends, today = picture["starts"], picture["ends"], day.strftime("%m-%d")
    if not starts and not ends:
        return True
    starts, ends = starts or ends, ends or starts
    return starts <= today <= ends if starts <= ends else today >= starts or today <= ends


def remove(pictures: list[int]) -> None:
    with db.connect() as c:
        shas = [row["sha"] for number in pictures
                for row in c.execute("SELECT sha FROM pictures WHERE id=?", (number,))]
        c.executemany("DELETE FROM pictures WHERE id=?", [(number,) for number in pictures])
    for sha in shas:
        file_of(sha).unlink(missing_ok=True)
        file_of(sha, thumb=True).unlink(missing_ok=True)


def add_folder(place: Path, *, private: bool = True) -> tuple[int, int, list[str]]:
    """Every picture below a folder; the names of its subfolders become tags. Returns (added, known, refused)."""
    added = known = 0
    refused = []
    for path in sorted(place.rglob("*")):
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".heic") or not path.is_file():
            continue
        try:
            new = add(path.read_bytes(), path.name, tags=path.relative_to(place).parts[:-1], private=int(private))["new"]
            added, known = added + new, known + (not new)
        except (intake.Refused, OSError) as error:
            refused.append(f"{path.name}: {error}")
    return added, known, refused


STARTER = Path(__file__).with_name("starter")


def add_starter() -> int:
    """The included open-access paintings; a work that is here already, or was removed by hand, is not added again."""
    done = set(db.setting("starter_added", []))
    works = [work for work in json.loads((STARTER / "collection.json").read_text(encoding="utf-8"))
             if work["id"] not in done]

    def hang(work: dict) -> str:
        add((STARTER / work["file"]).read_bytes(), origin="starter", origin_id=work["id"], tags=work["tags"],
            title=work["title"], artist=work["artist"], date=work["date"], credit=work["museum"], url=work["url"],
            licence=work["licence"], private=0, reviewed=1)
        return work["id"]

    with ThreadPoolExecutor(intake.AT_ONCE) as pool:
        for added in pool.map(hang, works):
            done.add(added)
            db.put_setting("starter_added", sorted(done))
    return len(works)
