"""Layout files (wandbild-private#48, wandbild-private ADR 0008): one small JSON file per screen that names its blocks and where they sit.

A layout is data, never code, simple enough for the editor (wandbild-private#21) to write:

    {"wall": "evening",
     "blocks": [{"block": "tomorrow", "at": 1}, {"block": "timetable", "at": 4, "child": 0, "day": "tomorrow"}]}

`wall` is one of the wall colours of design/components/components.css. `at` is a cell of the 3 x 2 wall, 1 to 6,
row by row; a wide block also takes the cell to its right, so it never starts in the third column. Every other key
is one of the block's own parameters. `check` refuses a wrong file with a message that names the file, the block
and the field, so a wrong layout never becomes a broken screen.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path


FOLDER = Path(__file__).resolve().parent / "layouts"
WALLS = ("early", "day", "afternoon", "evening", "night")
COLUMNS, ROWS = 3, 2
DAYS = ("today", "tomorrow")

# The blocks a layout may name: whether it is wide, and its parameters (kind, required). The block markup and the
# plug-in data each one reads are in wandbild/blocks.py; a test keeps both lists the same.
WORD = re.compile(r"[a-z][a-z-]{0,29}")  # a vault word, as in vault-words.json
BLOCKS: dict[str, dict] = {
    "weather": {"wide": True, "params": {}},
    "timetable": {"wide": False, "params": {"child": ("child", True), "day": ("day", False)}},
    "tomorrow": {"wide": True, "params": {}},
    "birthday": {"wide": False, "params": {"day": ("day", False)}},
    "bin": {"wide": False, "params": {"day": ("day", False)}},
    "joke": {"wide": True, "params": {}},
    "today": {"wide": True, "params": {}},
    "picture": {"wide": True, "params": {"word": ("word", False)}},
}


class LayoutError(ValueError):
    """A layout file that cannot become a screen."""


def _value(kind: str, value) -> str | None:
    """Why `value` is not a valid parameter of that kind, or None."""
    if kind == "child":
        return None if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 3 \
            else "must be a child's number, 0 to 3"
    if kind == "day":
        return None if value in DAYS else f"must be one of {', '.join(DAYS)}"
    if kind == "word":
        return None if isinstance(value, str) and WORD.fullmatch(value) else "must be one lower-case word"
    return f"has an unknown kind {kind}"


def check(layout, name: str = "layout") -> dict:
    """The layout when it is valid, else LayoutError naming the file, the block and the field."""
    where = name
    if not isinstance(layout, dict):
        raise LayoutError(f"{where}: not a JSON object")
    extra = sorted(set(layout) - {"wall", "blocks"})
    if extra:
        raise LayoutError(f"{where}: unknown key {extra[0]!r} (only wall and blocks)")
    if layout.get("wall") not in WALLS:
        raise LayoutError(f"{where}: wall must be one of {', '.join(WALLS)}")
    blocks = layout.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise LayoutError(f"{where}: blocks must be a list with at least one block")
    taken: dict[int, int] = {}
    for number, entry in enumerate(blocks, 1):
        if not isinstance(entry, dict):
            raise LayoutError(f"{where}: block {number} is not an object")
        kind = entry.get("block")
        spec = BLOCKS.get(kind) if isinstance(kind, str) else None
        if spec is None:
            raise LayoutError(f"{where}: block {number}: unknown block {kind!r} "
                              f"(one of {', '.join(sorted(BLOCKS))})")
        label = f"{where}: block {number} ({kind})"
        at = entry.get("at")
        if not (isinstance(at, int) and not isinstance(at, bool) and 1 <= at <= COLUMNS * ROWS):
            raise LayoutError(f"{label}: at must be a cell from 1 to {COLUMNS * ROWS}")
        column = (at - 1) % COLUMNS
        cells = [at, at + 1] if spec["wide"] else [at]
        if spec["wide"] and column == COLUMNS - 1:
            raise LayoutError(f"{label}: a wide block cannot start in the third column (at {at})")
        for cell in cells:
            if cell in taken:
                raise LayoutError(f"{label}: cell {cell} is already taken by block {taken[cell]}")
            taken[cell] = number
        for key in sorted(set(entry) - {"block", "at"}):
            if key not in spec["params"]:
                raise LayoutError(f"{label}: unknown field {key!r}")
            problem = _value(spec["params"][key][0], entry[key])
            if problem:
                raise LayoutError(f"{label}: {key} {problem}")
        for key, (_, required) in spec["params"].items():
            if required and key not in entry:
                raise LayoutError(f"{label}: {key} is missing")
    return layout


def path_of(layout_id) -> Path:
    from .store import SCREEN_ID
    if not (isinstance(layout_id, str) and SCREEN_ID.fullmatch(layout_id)):
        raise LayoutError(f"layout {layout_id!r}: lower-case letters, digits and hyphens only")
    base = os.path.realpath(FOLDER)
    path = os.path.realpath(os.path.join(base, f"{layout_id}.json"))
    if not path.startswith(base + os.sep):  # never outside wandbild/layouts, whatever the id held
        raise LayoutError(f"layout {layout_id!r}: not a file in wandbild/layouts")
    return Path(path)


def load(layout_id) -> dict:
    """The checked layout `wandbild/layouts/<layout_id>.json`."""
    path = path_of(layout_id)
    name = path.name
    try:
        layout = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LayoutError(f"{name}: no such layout file in wandbild/layouts") from None
    except (OSError, ValueError) as error:
        raise LayoutError(f"{name}: cannot be read: {error}") from None
    return check(layout, name)
