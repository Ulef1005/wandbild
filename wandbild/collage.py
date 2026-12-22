"""Several pictures on one wall: which ones belong together, and which layout suits their shapes.

One tag makes a collage: every picture has it as a main tag. The rule or the moment names it; without one it is a subject
of the first picture. A layout is an add-on that returns a small map of the wall; see docs/developer/layouts.md.
"""
from __future__ import annotations

import logging
import random
from dataclasses import dataclass

from . import kit, library

log = logging.getLogger(__name__)
WIDTH, HEIGHT, MARGIN, GAP = 1920, 1080, 48, 20
DATE = "0"  # the field of a map that holds the date
LEAST = .6  # of a picture must stay visible in its field
MOST = 12  # pictures in a layout
STYLES = {"photo", "painting", "illustration", "typography"}
# Words for a look or a mood. Pictures that share only these, or a tag of these topics, do not belong together.
PLAIN = STYLES | {"adult", "black-and-white", "calm", "cheerful", "colourful", "cosy", "dramatic", "funny", "lively",
                  "minimal", "modern", "pastel", "vintage"}
NO_SUBJECT = ("shape", "season", "weather", "time")


@dataclass(frozen=True)
class Field:
    name: str
    x: float
    y: float
    width: float
    height: float

    @property
    def ratio(self) -> float:
        return self.width / self.height


def fields(text: str) -> list[Field]:
    """The fields of a map: one letter for each picture, 0 for the date. ValueError says what is wrong with it."""
    rows = [line.split() for line in text.strip().splitlines()]
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("every line of a layout needs the same number of fields")
    if len(rows) > 24 or len(rows[0]) > 24:
        raise ValueError("a layout has at most 24 lines and 24 columns")
    wide = (WIDTH - 2 * MARGIN - (len(rows[0]) - 1) * GAP) / len(rows[0])
    high = (HEIGHT - 2 * MARGIN - (len(rows) - 1) * GAP) / len(rows)
    out = []
    for name in dict.fromkeys(cell for row in rows for cell in row):
        cells = [(x, y) for y, row in enumerate(rows) for x, cell in enumerate(row) if cell == name]
        left, top = min(x for x, _ in cells), min(y for _, y in cells)
        across, down = max(x for x, _ in cells) - left + 1, max(y for _, y in cells) - top + 1
        if len(cells) != across * down:
            raise ValueError(f"field {name} is not a rectangle")
        out.append(Field(name, MARGIN + left * (wide + GAP), MARGIN + top * (high + GAP),
                         across * wide + (across - 1) * GAP, down * high + (down - 1) * GAP))
    if not 2 <= sum(field.name != DATE for field in out) <= MOST:
        raise ValueError(f"a layout holds 2 to {MOST} pictures")
    return out


def layouts() -> dict[str, tuple[kit.AddOn, list[Field]]]:
    """Every layout that can be used. A wrong one is left out and named in the log."""
    out = {}
    for number, found in kit.add_ons("layout").items():
        try:
            out[number] = found, fields(found.make())
        except Exception as error:  # noqa: BLE001 - an add-on's mistake never stops the wall
            log.warning("layout %s cannot be used: %s", number, error)
    return out


def _ratio(picture: dict) -> float:
    return picture["width"] / picture["height"]


def _visible(picture: dict, field: Field) -> float:
    """How much of the picture is left when it fills the field."""
    share = _ratio(picture) / field.ratio
    return min(share, 1 / share)


def in_row(pictures: list[dict]) -> list[Field]:
    """Whole pictures of one height, side by side in the middle of the wall."""
    ratios = [_ratio(picture) for picture in pictures]
    room = WIDTH - 2 * MARGIN - (len(pictures) - 1) * 2 * GAP
    height = min(HEIGHT - 2 * MARGIN, room / sum(ratios))
    left = (WIDTH - height * sum(ratios) - (len(pictures) - 1) * 2 * GAP) / 2
    out = []
    for number, ratio in enumerate(ratios):
        out.append(Field(str(number), left, (HEIGHT - height) / 2, height * ratio, height))
        left += height * ratio + 2 * GAP
    return out


def _place(first: dict, others: list[dict], places: list[Field], whole: bool) -> tuple[list[dict], float] | None:
    """The pictures in the order of the layout's fields and how good that looks, from 0 to 1; None when they do not fit."""
    places = [field for field in places if field.name != DATE]
    if whole:
        upright = [picture for picture in others if _ratio(picture) <= 1]
        if _ratio(first) > 1 or len(upright) < len(places) - 1:
            return None
        chosen = [first, *upright[:len(places) - 1]]
        return chosen, sum(field.width * field.height for field in in_row(chosen)) / (WIDTH * HEIGHT)
    order = sorted(places, key=lambda field: -field.width * field.height)
    own = max(order, key=lambda field: _visible(first, field))
    placed, left, seen = {own.name: first}, list(others), [_visible(first, own)]
    for field in order:
        if field is own:
            continue
        best = max(left, key=lambda picture: _visible(picture, field), default=None)
        if best is None:
            return None
        left.remove(best)
        placed[field.name] = best
        seen.append(_visible(best, field))
    if min(seen) < LEAST:
        return None
    return [placed[field.name] for field in places], sum(seen) / len(seen) * .9


def holding(number: str, pictures: list[dict]) -> tuple[kit.AddOn, list[Field]] | None:
    """The layout as it is now, if it still suits these pictures in this order. Its file can change at any time."""
    found, every = layouts().get(number, (None, []))
    places = [field for field in every if field.name != DATE]
    if not found or len(places) != len(pictures):
        return None
    if found.whole:
        fits = all(_ratio(picture) <= 1 for picture in pictures)
    else:
        fits = all(_visible(picture, field) >= LEAST for picture, field in zip(pictures, places))
    return (found, every) if fits else None


def _together(first: dict, pool: list[dict], tag: str) -> list[tuple[str, list[dict]]]:
    """The tags that can bring pictures to the first one, and those pictures. Without a tag, its own subjects count, the
    most particular first: lighthouses before the sea. Pictures in the same style come before a mixture."""
    own, others = library.main_tags(first), [p for p in pool if p["id"] != first["id"]]
    if tag:
        names = [tag] if tag in own else []
    else:
        names = own - PLAIN - {known["name"] for known in library.tags() if known["topic"] in NO_SUBJECT}
    groups = {name: [p for p in others if name in library.main_tags(p)] for name in names}
    order = sorted(groups, key=lambda name: (len(groups[name]), name))
    alike = [(name, [p for p in groups[name] if library.main_tags(p) & STYLES == own & STYLES]) for name in order]
    return [*alike, *((name, groups[name]) for name in order)]


def make(first: dict, pool: list[dict], seed: str, last, only: str = "", tag: str = "") -> tuple[str, list[dict], str] | None:
    """The layout, its pictures with `first` among them, and the tag they share; None when too few share one.
    `last(picture)` says when a picture was last seen, `only` names the one layout to use, `tag` the one tag."""
    known = {number: found for number, found in layouts().items() if not only or number == only}
    dice = random.Random(seed)
    for shared, group in _together(first, pool, tag):
        mixed = sorted(group, key=lambda picture: picture["id"])
        dice.shuffle(mixed)
        others = sorted(mixed, key=last)[:2 * MOST]  # not seen for the longest time first
        good = {}
        for number, (found, places) in known.items():
            placed = _place(first, others, places, found.whole)
            if placed:
                good[number] = placed
        if good:
            best = max(score for _, score in good.values())
            number = dice.choice(sorted(number for number, (_, score) in good.items() if score >= best * .8))
            return number, good[number][0], shared
    return None
