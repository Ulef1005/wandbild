"""The art settings: how a picture hangs on the TV (#23, slice 1).

One object, `check` makes it whole and refuses what it cannot keep. It is a pure module: the store and the routes
come in later slices (the shared object lives in the `art` row of #292, `tvs.art_settings` null means a display uses
the shared one). The defaults draw today's look.

- `wall`: `slot` (the wall of the template's own time of day), `white` or `warm-grey`.
- `frame`: `solid`. Wood, carved and textures wait for their packs (#24) and are refused until then.
- `frame_colour`: `mat` (the approved coloured mat) or a hex colour `#rrggbb`.
- `shadow_box`: true or false.
- `art_full`: how the Art 100 % screen hangs, `approved` (the coloured mat) or `white-wall` (framed on the white wall; Ulf, 13.12.).
- `label`: one switch per kind of picture, `artworks`, `drawings`, `photos`, `posters`: whether the museum label shows.
"""
from __future__ import annotations

import re

WALLS = ("slot", "white", "warm-grey")
FRAMES = ("solid",)
PLANNED_FRAMES = ("wood", "carved", "texture", "textures")  # #24: named so the refusal says why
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
    `base` is checked by the same rules (a stored row that holds wood, an unknown field or a missing one is refused or
    made whole from the defaults, never passed on), and is never changed. Raises SettingsError for an unknown field, a
    value that is not allowed, a frame whose pack does not exist yet (wood, carved, textures) or a label switch for an
    unknown kind."""
    found = defaults()
    if base is not None:
        _apply(found, base)
    return _apply(found, settings)
