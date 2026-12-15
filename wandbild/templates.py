"""Template files (#14): where the art and the data sit on a screen, as data and never code.

A template is one small JSON file in `wandbild/templates/`:

    {"art": "2/3", "side": "left", "columns": 1}

`art` is the share of the screen the picture takes: `1` (all of it, no data), `3/4`, `2/3`, `1/2` or `1/3`. `side`
is the side the art hangs on, `left` or `right`; `columns` is the number of data columns beside it, one or two, and
two only when the art takes `1/2` or less. Instead of art and columns, `{"area": "<plug-in>"}` gives the screen to
a plug-in's own design area. `wall` is an optional wall colour (the ones of blocks.py). A template names no block:
the plan's cell does, one list of blocks per column, and `check_blocks` refuses a list that does not fit.
`check` refuses a wrong file with a message that names the file and the field, so a wrong template never becomes a
broken screen. A plug-in's area is checked for its shape only: that the plug-in exists is the engine's to find out.
Keep this module and the `templates/` folder apart from a package of the same name: the module must keep winning
the import.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from . import blocks as block_files

FOLDER = Path(__file__).resolve().parent / "templates"
FRACTIONS = ("1", "3/4", "2/3", "1/2", "1/3")
SIDES = ("left", "right")
MAX_BLOCKS = 3  # in one column: the blocks keep their size, so more would be drawn too small to read
TWO_COLUMNS_AT = ("1/2", "1/3")  # a second data column needs the art at half the screen or less
DESIGN = re.compile(r"[a-z][a-z0-9]{0,23}")  # a design's id, as in its plugin.json (wandbild/manifest.py)
AREA = re.compile(r"[a-z][a-z0-9_]*")  # a plug-in's id, as in its plugin.json (wandbild/manifest.py)


class TemplateError(ValueError):
    """A template file, or a cell's blocks, that cannot become a screen."""


def check(template, name: str = "template") -> dict:
    """The template when it is valid, else TemplateError naming the file and the field."""
    if not isinstance(template, dict):
        raise TemplateError(f"{name}: not a JSON object")
    extra = sorted(set(template) - {"art", "side", "columns", "area", "wall", "design"})
    if extra:
        raise TemplateError(f"{name}: unknown key {extra[0]!r} (art, side, columns, area, design and wall)")
    if "design" in template and "area" not in template:
        raise TemplateError(f"{name}: design belongs to a plug-in's area")
    if "wall" in template and template["wall"] not in block_files.WALLS:
        raise TemplateError(f"{name}: wall must be one of {', '.join(block_files.WALLS)}")
    if "area" in template:
        if set(template) - {"area", "wall", "design"}:
            raise TemplateError(f"{name}: a plug-in's area has no art, side or columns")
        if "design" in template and not (isinstance(template["design"], str) and DESIGN.fullmatch(template["design"])):
            raise TemplateError(f"{name}: design must be one of the plug-in's design ids (lower-case letters and digits)")
        if not (isinstance(template["area"], str) and AREA.fullmatch(template["area"])):
            raise TemplateError(f"{name}: area must be a plug-in's id (lower-case letters, digits and underscores)")
        return template
    art = template.get("art")
    if art not in FRACTIONS:
        raise TemplateError(f"{name}: art must be one of {', '.join(FRACTIONS)}")
    if art == "1":
        if set(template) - {"art", "wall"}:
            raise TemplateError(f"{name}: art 1 takes the whole screen, with no side or columns")
        return template
    if template.get("side") not in SIDES:
        raise TemplateError(f"{name}: side must be left or right")
    columns = template.get("columns")
    if not (isinstance(columns, int) and not isinstance(columns, bool) and columns in (1, 2)):
        raise TemplateError(f"{name}: columns must be 1 or 2")
    if columns == 2 and art not in TWO_COLUMNS_AT:
        raise TemplateError(f"{name}: two columns need the art at 1/2 or less, not {art}")
    return template


def check_blocks(template: dict, blocks, name: str = "cell") -> list:
    """The blocks of a cell for this template: one list of blocks per data column, each block as in the plan's cell
    but with no cell number (`{"block": "weather"}`, `{"block": "timetable", "child": 0}`). The art is the
    template's, so there is no picture block."""
    check(template, f"{name}: template")
    columns = template.get("columns", 0)
    if "area" in template or not columns:
        if blocks:
            raise TemplateError(f"{name}: this template has no data columns, so no blocks")
        return []
    if not (isinstance(blocks, list) and len(blocks) == columns and all(isinstance(column, list) for column in blocks)):
        raise TemplateError(f"{name}: blocks must be {columns} list(s), one per data column")
    for number, column in enumerate(blocks, 1):
        if not column:
            raise TemplateError(f"{name}: column {number} has no block")
        if len(column) > MAX_BLOCKS:
            raise TemplateError(f"{name}: column {number} has {len(column)} blocks, at most {MAX_BLOCKS}")
        for entry in column:
            if not isinstance(entry, dict):
                raise TemplateError(f"{name}: column {number}: a block is not an object")
            kind = entry.get("block")
            spec = block_files.SPECS.get(kind) if isinstance(kind, str) else None
            if spec is None or kind == "picture":
                raise TemplateError(f"{name}: column {number}: unknown block {kind!r} (one of "
                                    f"{', '.join(sorted(set(block_files.SPECS) - {'picture'}))})")
            label = f"{name}: column {number} ({kind})"
            for key in sorted(set(entry) - {"block"}):
                if key not in spec["params"]:
                    raise TemplateError(f"{label}: unknown field {key!r}")
                problem = block_files.problem(spec["params"][key][0], entry[key])
                if problem:
                    raise TemplateError(f"{label}: {key} {problem}")
            for key, (_, required) in spec["params"].items():
                if required and key not in entry:
                    raise TemplateError(f"{label}: {key} is missing")
    return blocks


def path_of(template_id) -> Path:
    from .store import SCREEN_ID
    if not (isinstance(template_id, str) and SCREEN_ID.fullmatch(template_id)):
        raise TemplateError(f"template {template_id!r}: lower-case letters, digits and hyphens only")
    base = os.path.realpath(FOLDER)
    path = os.path.realpath(os.path.join(base, f"{template_id}.json"))
    if not path.startswith(base + os.sep):  # never outside wandbild/templates, whatever the id held
        raise TemplateError(f"template {template_id!r}: not a file in wandbild/templates")
    return Path(path)


SAVED = re.compile(r"my-[1-9][0-9]{0,17}")  # at most 18 digits: the id must fit an SQLite integer  # the id the server mints for a saved template (#13): never a shipped stem


def load(template_id, connection=None) -> dict:
    """The checked template: the shipped file `wandbild/templates/<template_id>.json` first, then, for an id `my-<n>`,
    the saved row. `connection` is the caller's open store connection; None opens and closes its own."""
    path = path_of(template_id)
    try:
        template = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if SAVED.fullmatch(template_id):
            return _saved(template_id, connection)
        raise TemplateError(f"{path.name}: no such template file in wandbild/templates") from None
    except (OSError, ValueError) as error:
        raise TemplateError(f"{path.name}: cannot be read: {error}") from None
    return check(template, path.name)


def _saved(template_id: str, connection) -> dict:
    from contextlib import closing
    from . import store
    try:
        if connection is None:
            with closing(store.connect()) as own:
                row = own.execute("SELECT body FROM templates WHERE id = ?", (int(template_id[3:]),)).fetchone()
        else:
            row = connection.execute("SELECT body FROM templates WHERE id = ?", (int(template_id[3:]),)).fetchone()
    except store.sqlite3.Error as error:
        raise TemplateError(f"{template_id}: the saved templates cannot be read: {error}") from None
    if row is None:
        raise TemplateError(f"{template_id}: no such saved template")
    try:
        template = json.loads(row[0])
    except (TypeError, ValueError) as error:
        raise TemplateError(f"{template_id}: cannot be read: {error}") from None
    return check(template, template_id)


def listing() -> list[str]:
    """The ids of the shipped templates, sorted."""
    from .store import SCREEN_ID
    if not FOLDER.is_dir():
        raise TemplateError("wandbild/templates is missing from the install")
    return sorted(path.stem for path in FOLDER.glob("*.json") if SCREEN_ID.fullmatch(path.stem))
