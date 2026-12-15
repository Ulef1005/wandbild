"""The art settings: how a picture hangs on the TV (#23, slice 1).

One object, `check` makes it whole and refuses what it cannot keep. `check` is pure; the store functions at the end
(#23, slice 2) read and write the house's object (the `settings` column of the `art` row) and a display's own
(`tvs.art_settings`, null meaning the display uses the house's). The defaults draw today's look.

- `wall`: `slot` (the wall of the template's own time of day), `white`, `warm-grey` or a texture: `plaster`, `brick`, `wood-panel` (#24).
- `frame`: `solid` or `wood` (a plain 44 px moulding). Carved frames wait for their pack (#24 slice 4) and are refused until then.
- `frame_colour`: `mat` (the approved coloured mat) or a hex colour `#rrggbb`.
- `shadow_box`: true or false.
- `art_full`: how the Art 100 % screen hangs, `approved` (the coloured mat) or `white-wall` (framed on the white wall; Ulf, 13.12.).
- `label`: one switch per kind of picture, `artworks`, `drawings`, `photos`, `posters`: whether the museum label shows.
"""
from __future__ import annotations

import json
import re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import store

TEXTURE_WALLS = ("plaster", "brick", "wood-panel")  # files in design/textures/walls (#24)
WALLS = ("slot", "white", "warm-grey", *TEXTURE_WALLS)
FRAMES = ("solid", "wood")
PLANNED_FRAMES = ("carved",)  # #24 slice 4: named so the refusal says why
ART_FULL = ("approved", "white-wall")
KINDS = ("artworks", "drawings", "photos", "posters")
HEX = re.compile(r"#[0-9a-fA-F]{6}")

DEFAULTS: dict = {"wall": "slot", "frame": "solid", "frame_colour": "mat", "shadow_box": True, "art_full": "approved",
                  "label": {kind: True for kind in KINDS}}


class SettingsError(ValueError):
    """The settings cannot be kept; the message names the field."""


def _choice(name: str, value, allowed: tuple) -> str:
    if value not in allowed:
        raise SettingsError(f"{name} is one of {', '.join(allowed)}")
    return value


def defaults() -> dict:
    """A fresh copy of the defaults (the label dict is never shared)."""
    return {**DEFAULTS, "label": dict(DEFAULTS["label"])}


def _apply(found: dict, settings) -> dict:
    """`settings` checked field by field and laid over `found` (a whole object, changed in place and returned)."""
    if not isinstance(settings, dict):
        raise SettingsError("settings must be an object")
    unknown = sorted(repr(name) for name in settings if name not in DEFAULTS)
    if unknown:
        raise SettingsError(f"unknown setting: {', '.join(unknown)}")
    for name, value in settings.items():
        if name == "wall":
            found[name] = _choice(name, value, WALLS)
        elif name == "frame":
            if value in PLANNED_FRAMES:
                raise SettingsError(f"frame {value!r} is not available yet (the frame packs come with #24)")
            found[name] = _choice(name, value, FRAMES)
        elif name == "frame_colour":
            if value != "mat" and not (isinstance(value, str) and HEX.fullmatch(value)):
                raise SettingsError("frame_colour is mat or a colour like #7A3B57")
            found[name] = value if value == "mat" else value.lower()
        elif name == "shadow_box":
            if not isinstance(value, bool):
                raise SettingsError("shadow_box is true or false")
            found[name] = value
        elif name == "art_full":
            found[name] = _choice(name, value, ART_FULL)
        elif name == "label":
            if not isinstance(value, dict):
                raise SettingsError("label is an object with one switch per kind")
            wrong = sorted(repr(kind) for kind in value if kind not in KINDS)
            if wrong:
                raise SettingsError(f"label has no kind {', '.join(wrong)}")
            for kind, switch in value.items():
                if not isinstance(switch, bool):
                    raise SettingsError(f"label {kind} is true or false")
                found["label"][kind] = switch
        else:  # a field added to DEFAULTS without a check here must fail loudly, never be read as another field
            raise SettingsError(f"setting {name!r} has no check")
    return found


def check(settings, base: dict | None = None) -> dict:
    """The whole, checked settings: `settings` laid over `base` (the defaults when none), every field validated.
    `base` is checked by the same rules (a stored row that holds carved, an unknown field or a missing one is refused or
    made whole from the defaults, never passed on), and is never changed. Raises SettingsError for an unknown field, a
    value that is not allowed, a frame whose pack does not exist yet (carved) or a label switch for an
    unknown kind."""
    found = defaults()
    if base is not None:
        _apply(found, base)
    return _apply(found, settings)


# --- The store (#23, slice 2) ---------------------------------------------------------------------------------------

class NoDisplay(LookupError):
    """A display id that is not a live display."""


class Damaged(ValueError):
    """The stored settings cannot be read as settings."""


def _stored(text) -> dict | None:
    """The settings held in a column: None when there are none (an empty object counts as none), else the object made
    whole by `check`. Damaged JSON or a value `check` refuses is `Damaged`: it is never passed on."""
    if text in (None, ""):
        return None
    try:
        found = json.loads(text)
        if not isinstance(found, dict):
            raise Damaged("the stored art settings are not an object")
        return check(found) if found else None
    except (ValueError, SettingsError) as error:
        raise Damaged(f"the stored art settings cannot be read: {error}") from None


def _house(connection) -> dict | None:
    row = connection.execute("SELECT settings FROM art WHERE id = 1").fetchone()
    return _stored(row[0]) if row else None


def _live(connection, display: int) -> str | None:
    """The stored column of a live display; NoDisplay for one that is not."""
    row = connection.execute("SELECT art_settings FROM tvs WHERE id = ? AND retired_at IS NULL", (display,)).fetchone()
    if row is None:
        raise NoDisplay(f"no live display {display}")
    return row[0]


def _own(connection, display: int) -> dict | None:
    return _stored(_live(connection, display))


def _read(connection, display: int | None) -> dict:
    own = _own(connection, display) if display is not None else None
    return {"settings": own or _house(connection) or defaults(), "own": own is not None}


def get(display: int | None = None, path: Path | None = None) -> dict:
    """`{settings, own}`: a display's own settings when it has them, else the house's (the defaults while none are
    saved); `own` says which. Both columns are read in one transaction."""
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN")
            return _read(connection, display)
        finally:
            connection.rollback()


def _damaged_is_no_base(call, *args):
    try:
        return call(*args)
    except Damaged:  # a write replaces what cannot be read; the whole object is checked and kept
        return None


def put(settings, display: int | None = None, path: Path | None = None) -> dict:
    """`settings` (any fields; `label` switches one kind at a time) laid over what holds now (the display's own, else
    the house's) and stored whole, as the house's or as the display's own. SettingsError for what `check` refuses
    (before the display is looked at); nothing is stored then. A stored object that cannot be read is no base: the
    write replaces it. The answer is read in the same transaction."""
    check(settings)
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            own = _damaged_is_no_base(_own, connection, display) if display is not None else None
            base = own or _damaged_is_no_base(_house, connection)
            kept = json.dumps(check(settings, base), sort_keys=True)
            if display is None:
                connection.execute(
                    """INSERT INTO art(id, rules, settings, updated_at) VALUES (1, '{}', ?, ?)
                       ON CONFLICT(id) DO UPDATE SET settings = excluded.settings, updated_at = excluded.updated_at""",
                    (kept, datetime.now(timezone.utc).isoformat()))
            else:
                connection.execute("UPDATE tvs SET art_settings = ? WHERE id = ?", (kept, display))
            found = _read(connection, display)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return found


def share(display: int, path: Path | None = None) -> dict:
    """The display uses the house's settings again, whatever its own row held."""
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
            _live(connection, display)
            connection.execute("UPDATE tvs SET art_settings = NULL WHERE id = ?", (display,))
            found = _read(connection, display)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
    return found
