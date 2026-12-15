"""Plug-in designs and their approval (#27 slice 5).

A plug-in folder may bring designs (`designs` in plugin.json). An Admin approves one once; the approval is one `settings` row,
`DESIGN_OK_<plugin>_<design>`, holding the sha256 of the design file, so a changed file counts as not approved again.
Composing an approved design is slice 6; here only the list and the approval.
"""
from __future__ import annotations

import hashlib
import json
import logging
from contextlib import closing
from pathlib import Path

from . import config_store, designcheck, store, templates

log = logging.getLogger(__name__)

KEY = "DESIGN_OK_{plugin}_{design}"
SIZE_RANK = {"cell": 0, "wide": 1, "full": 2}


class DesignError(ValueError):
    """A design that cannot be read or found."""


AREA_SIZE = "full"  # a plug-in's area template gives it the whole screen


def read_file(folder: Path, design) -> bytes:
    """The design file's bytes, read once, or DesignError when it is missing or lies outside the folder."""
    try:
        root = folder.resolve()
        path = (root / design.file).resolve()
        if root not in path.parents or not path.is_file():
            raise DesignError(f"{design.id}: the design file {design.file} is missing")
        with path.open("rb") as file:
            found = file.read(designcheck.MAX_BYTES + 1)  # never the whole of a file that is far too large
        if len(found) > designcheck.MAX_BYTES:
            raise DesignError(f"{design.id}: the design file {design.file} is larger than {designcheck.MAX_BYTES} bytes")
        return found
    except (OSError, RuntimeError):  # unreadable, or a link that loops
        raise DesignError(f"{design.id}: the design file {design.file} cannot be read") from None


def file_hash(folder: Path, design) -> str:
    """The sha256 of the design file, or DesignError when it is missing or lies outside the folder."""
    return hashlib.sha256(read_file(folder, design)).hexdigest()


def usable(plugin, design_id: str, area_size: str = AREA_SIZE, path: Path | None = None) -> designcheck.Checked | None:
    """The design to compose, or None: the plug-in brings it, its file is the one an Admin approved (the bytes are read once;
    the hash compared and the markup composed are those bytes), it fits the area's size word and it passes the check. Never
    raises: whatever is wrong, the screen shows the plain block."""
    try:
        design = next((item for item in getattr(getattr(plugin, "manifest", None), "designs", []) if item.id == design_id), None)
        if design is None or not fits(design, area_size):
            return None
        source = read_file(plugin.folder, design)
        checked = designcheck.check(source)
        if config_store.get(KEY.format(plugin=plugin.name, design=design.id), path) != checked.sha256:
            return None
        return checked
    except (DesignError, designcheck.DesignRefused, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.warning("design %s of %s is not used: %s", design_id, plugin.name, str(error)[:200])
        return None


def approved(plugin, design, path: Path | None = None) -> bool:
    """Whether the design's file is the one an Admin approved."""
    try:
        now = file_hash(plugin.folder, design)
    except DesignError:
        return False
    return config_store.get(KEY.format(plugin=plugin.name, design=design.id), path) == now


def approval(plugin, design, path: Path | None = None) -> tuple[bool, bool]:
    """`(approved, changed)` from one read of the file: approved when it is the approved one, changed when an earlier version was
    approved and the file, readable, is another now. A missing or unreadable file is neither."""
    try:
        now = file_hash(plugin.folder, design)
    except DesignError:
        return False, False
    stored = config_store.get(KEY.format(plugin=plugin.name, design=design.id), path)
    return stored == now, stored is not None and stored != now


def fits(design, area_size: str) -> bool:
    """A design fits an area whose size word is the same or larger than what it needs."""
    return SIZE_RANK[area_size] >= SIZE_RANK[design.needs]


def used_in(plugin_id: str, design_id: str, path: Path | None = None) -> list[dict]:
    """The templates that place the design: a template whose area is the plug-in and whose `design` is this one, shipped
    ones and saved ones, each `{id, name}`. A template that cannot be read names none and hides no other."""
    found = []
    try:
        shipped = templates.listing()
    except (templates.TemplateError, OSError):
        shipped = []
    for template_id in shipped:
        try:  # the raw file: the template check learns the `design` key in slice 6
            body = json.loads(templates.path_of(template_id).read_text(encoding="utf-8"))
        except (templates.TemplateError, OSError, ValueError):
            continue
        if isinstance(body, dict) and body.get("area") == plugin_id and body.get("design") == design_id:
            found.append({"id": template_id, "name": template_id})
    try:
        with closing(store.connect(path)) as connection:
            saved = store.saved_templates(connection)
    except store.sqlite3.Error:
        saved = []
    for item in saved:
        body = item["body"]
        if isinstance(body, dict) and body.get("area") == plugin_id and body.get("design") == design_id:
            found.append({"id": item["id"], "name": item["name"]})
    return found


def listing(plugin, path: Path | None = None) -> list[dict]:
    """Every design of the plug-in: `{id, name, needs, approved, changed, used_in}` (`changed`: an earlier version was approved
    and the file is another now); a plug-in with none lists none."""
    manifest = getattr(plugin, "manifest", None)
    found = []
    for design in getattr(manifest, "designs", []):
        ok, moved = approval(plugin, design, path)
        found.append({"id": design.id, "name": design.name, "needs": design.needs, "approved": ok, "changed": moved,
                      "used_in": used_in(plugin.name, design.id, path)})
    return found


def approve(plugin, design_id: str, path: Path | None = None, sha256: str | None = None) -> dict:
    """Writes the hash of the design file as its approval; KeyError for an unknown design, DesignError for a missing file or,
    when `sha256` names the bytes that were previewed, a file that is not those bytes any more."""
    design = next((item for item in getattr(plugin.manifest, "designs", []) if item.id == design_id), None)
    if design is None:
        raise KeyError(design_id)
    found = file_hash(plugin.folder, design)
    if sha256 is not None and found != sha256:
        raise DesignError(f"{design.id}: the design file changed since the preview; look at it again")
    config_store.put_setting(KEY.format(plugin=plugin.name, design=design.id), found, path)
    return next(item for item in listing(plugin, path) if item["id"] == design.id)
