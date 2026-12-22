"""How a picture hangs: fit, frame, mat, wall and label. One house look, with exceptions per display and per picture."""
from __future__ import annotations

import re

SHIPPED = {"fit": "whole", "frame": "none", "mat": 0, "mat_colour": "#f2efe8", "wall": "auto", "label": "off", "trim": 0}
CHOICES = {
    "fit": ("whole", "fill"),  # the whole picture, or cropped around its focus to fill the screen
    "frame": ("none", "black", "oak", "gilt"),
    "label": ("off", "on"),
}
COLOUR = re.compile(r"#[0-9a-f]{6}")
MAT_MAX = 15  # percent of the screen's height
TRIM_MAX = 10  # percent cut off each side of the picture, for a scan with a border of paper


class Wrong(ValueError):
    pass


def checked(value) -> dict:
    """The part of a look that was set. Only what differs is stored, so the house look keeps working through it."""
    if not isinstance(value, dict):
        raise Wrong("a look is an object")
    out = {}
    for key, item in value.items():
        if key in CHOICES:
            good = item in CHOICES[key]
        elif key in ("mat", "trim"):
            most = MAT_MAX if key == "mat" else TRIM_MAX
            good = isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= most
        elif key in ("mat_colour", "wall"):
            good = isinstance(item, str) and bool(COLOUR.fullmatch(item) or (key == "wall" and item == "auto"))
        else:
            raise Wrong(f"unknown part of a look: {key}")
        if not good:
            raise Wrong(f"{key} cannot be {item!r}")
        out[key] = item
    return out


def resolve(house: dict, display: dict, picture: dict) -> dict:
    """The look to draw: the picture's own wins over the display's, which wins over the house look."""
    return SHIPPED | house | display | picture
