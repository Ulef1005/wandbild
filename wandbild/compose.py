"""The composer: a template, a cell's blocks and the plug-ins' data to one page the renderer opens.

The page uses the design's stylesheets by absolute file:// URL, puts the art on its side and each block in its
data column, and takes each block's picture from the vault by word (`vault.pick`, with the place of the block's frame). It is written to
`APP_STATE/pages/`, never under `design/`: a composed page holds family data, and `design/` is served without a
token. A page is named by its content, so the renderer's cache keeps working and an unchanged page is not rewritten.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from datetime import date, datetime
from html import unescape
from pathlib import Path
from typing import Callable

from . import artselect, artsettings, blocks, designcheck, designs, framing, people, playlist, store, templates, vault

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
KEEP_PAGES = 24 * 3600  # seconds a screen's older composed page is kept
_preview_lock = threading.Lock()
RENDER_WAIT = 15  # seconds a render waits for the one before it
STYLES = ("tokens/tokens.css", "tokens/wandbild-tokens.css", "components/components.css", "components/blocks.css")
DataFor = Callable[[str], blocks.Part]
DesignFor = Callable[[str, str], "designcheck.Checked | None"]
ART_SHARE = {"1": "100%", "3/4": "75%", "2/3": "66.667%", "1/2": "50%", "1/3": "33.333%"}  # the template's --art
AREA_STYLE = ("<style>.wall.area{display:block}.wall.area .design{position:relative;overflow:hidden;contain:strict}</style>")  # a plug-in's own area (#27): the design is clipped to it
TEMPLATE_STYLE = (  # where the art and the data sit (#14); the look of the blocks is design's, in blocks.css
    "<style>.tpl{display:flex;gap:36px;box-sizing:border-box}.tpl.side-right{flex-direction:row-reverse}"
    ".tpl .art{flex:0 0 calc(var(--art) - 36px);display:flex;align-items:center;justify-content:center;min-width:0}"
    ".tpl.art-all .art{flex-basis:100%}.tpl .art img{width:100%;height:100%;object-fit:contain}"
    ".tpl .data{flex:1 1 0;display:flex;align-items:center;justify-content:center;min-width:0}"
    ".tpl .cols{display:flex;gap:36px;flex:none}.tpl .col{display:flex;flex-direction:column;gap:36px;flex:none}"
    # the framed art (TV05): a picture beside data hangs in a mat-coloured frame on a white wall, its sign under it
    ".tpl.framed{--w:#fff;background:#fff;color:#000}.tpl.framed .art{flex-direction:column;gap:30px;background:none;"
    "color:inherit;padding:0;width:auto}"
    ".tpl .hang{position:relative;box-sizing:content-box;border:34px solid var(--fc);max-width:calc(100% - 100px);"
    "max-height:calc(100% - 232px);box-shadow:0 22px 36px -8px rgba(20,20,30,.34),0 5px 10px rgba(20,20,30,.18),"
    "inset 0 0 0 2px rgba(0,0,0,.12)}.tpl .hang::before{content:\"\";position:absolute;inset:-5px;border:5px solid;"
    "border-color:var(--dk) var(--lt) var(--lt) var(--dk);pointer-events:none}"
    ".tpl .hang::after{content:\"\";position:absolute;inset:0;box-shadow:inset 8px 12px 22px rgba(0,0,0,.55),"
    "inset -2px -2px 6px rgba(0,0,0,.18);pointer-events:none}.tpl .hang img{display:block;width:auto;height:auto;"
    "max-width:100%;max-height:708px}.tpl .hang.empty{width:calc(100% - 100px);height:calc(100% - 232px);display:grid;"
    "place-items:center;background:#f3f1ec}.tpl .hang.empty::after{display:none}"
    ".tpl .hang .nopic{border:0;color:#555;font-size:40px;font-weight:600}"
    ".tpl .sign{background:#fbfaf6;border:1px solid #d8d4ca;box-shadow:0 2px 3px rgba(0,0,0,.10);font-size:22px;"
    "line-height:28px;padding:10px 16px;color:#222;max-width:calc(100% - 100px);max-height:112px;overflow:hidden}.tpl .sign p{margin:0}"
    ".tpl .sign b{font-weight:800}.tpl .sign .cr{color:#555}.tpl .sign.has-cr{max-height:168px}"
    ".tpl .art.has-cr .hang{max-height:calc(100% - 266px)}</style>")
MAT = ("--fc:oklch(.88 .022 85);--dk:oklch(.78 .022 85);--lt:oklch(.97 .013 85)")
MOULDING = {"solid": 34, "wood": 44, "carved-walnut": 72, "carved-black": 72, "carved-gilt": 72}  # the frame's width on the TV, px (design, #24): the hang's border, the picture's box shrinks by twice the difference to 34
# The frames drawn from a file in design/textures/frames (border-image): the file and its nine-slice insets, top right bottom left in the file's px.
FRAME_FILES = {"wood": ("wood-frame.jpg", "128"), "carved-walnut": ("carved-walnut.png", "118 120 119 120"),
               "carved-black": ("carved-black.png", "113"), "carved-gilt": ("carved-gilt.png", "137 141 137 140")}
WALL_PAINT = {"white": "#FFFFFF", "warm-grey": "#E4E0DA"}  # the art-settings walls of design/components/components.css
LABEL_KIND = {"poster": "posters", "artwork": "artworks", "drawing": "drawings", "photo": "photos"}  # a card's kind -> the label switch
GAP, CONTENT_W, CONTENT_H = 36, 1848, 1008  # the wall's gap and the room inside its padding (design/components/blocks.css)
BLOCK_W, WIDE_W, BLOCK_H = 592, 1220, 486  # a block's own size there: the blocks are drawn at it and never reflow


def fit(share: str, columns: list) -> tuple[list[int], float]:
    """The width of each data column at the blocks' own size, and the zoom that makes the columns fit the room the
    art leaves: a wide block needs its two cells, and the blocks stack at 486 px each."""
    from fractions import Fraction
    if not columns or not all(columns):
        raise templates.TemplateError("template: a data column needs at least one block")
    widths = [WIDE_W if any(blocks.SPECS[entry["block"]]["wide"] for entry in column) else BLOCK_W
              for column in columns]
    natural_w = sum(widths) + GAP * (len(widths) - 1)
    natural_h = max(BLOCK_H * len(column) + GAP * (len(column) - 1) for column in columns)
    room = float(CONTENT_W * (1 - Fraction(share)))  # the art's slot is its share less one gap, and the gap is the rest
    return widths, min(1.0, room / natural_w, CONTENT_H / natural_h)


def runner_data(runner, source: str = "live") -> DataFor:
    """Plug-in data through the runner: its data, the time it was fetched and the twice-its-interval rule;
    source="sample" gives each plug-in's invented sample (the preview)."""
    def data_for(name: str) -> blocks.Part:
        found = getattr(runner, "plugins", {}).get(name) if runner is not None else None
        title = found.manifest.name if found is not None and found.kind == "config" else ""  # kept when there is no data yet
        entry = runner.data(name, source) if runner is not None else None
        if not entry or entry.get("data") is None:
            return blocks.Part(None, title=title)
        fetched = entry.get("fetched_at")
        if isinstance(fetched, str):
            fetched = datetime.fromisoformat(fetched)
        if isinstance(fetched, datetime):
            fetched = playlist.local(fetched)  # the day check compares house days, never UTC ones
        too_old = (found is not None and isinstance(fetched, datetime) and fetched.tzinfo is not None
                   and runner.clock().timestamp() - fetched.timestamp() > blocks.PLAIN_GONE * found.old_after.total_seconds())  # real seconds, not wall clock across a DST change
        return blocks.Part(entry["data"], fetched, bool(entry.get("old")), title, too_old)
    return data_for


def runner_designs(runner) -> DesignFor:
    """The approved, checked design of a plug-in through the runner (#27); None for anything that is not usable."""
    def design_for(name: str, design_id: str):
        found = getattr(runner, "plugins", {}).get(name) if runner is not None else None
        return designs.usable(found, design_id) if found is not None else None
    return design_for


def plain_lines(plugin_name: str, title: str, data) -> list[str]:
    """What the TV shows instead of a design: the lines of the plain block for the data, as text (at most 12)."""
    if data is None:
        return []
    try:
        page = blocks.render({"block": "plain", "plugin": plugin_name}, blocks.Part(data, title=title), date.today(), None, "plain", None, {})
        return [unescape(item) for item in re.findall(r"<li>(.*?)</li>", page, re.S)][:12]
    except Exception as error:  # a sample the plain block cannot show: no lines, the answer still goes out
        log.warning("plain lines of %s not made: %s", plugin_name, type(error).__name__)
        return []


def _plain_of(runner, plugin) -> list[str]:
    try:
        entry = runner.data(plugin.name, "sample") if runner is not None else None
        return plain_lines(plugin.name, "", entry.get("data") if entry else None)
    except Exception:  # a bad sample: no plain lines, the preview answer still goes out
        return []


def render_design_previews(runner, plugin, design_id: str) -> dict:
    """What an Admin looks at before approving a design (#27): `{sha256, refused, previews: [{size, jpeg}]}`. The file is read
    once and checked before every preview; the sha256 is that of those bytes, so an approval can name them. `refused` is the
    reason when the check or the plug-in's sample data refuses it, and then there is no preview. One preview per size the
    design fits (its `needs` and larger), from the plug-in's sample data, nothing stored. KeyError for an unknown design,
    designs.DesignError for a missing or oversized file, render.RenderError."""
    from . import render
    design = next((item for item in getattr(plugin.manifest, "designs", []) if item.id == design_id), None)
    if design is None:
        raise NoSuchDesign(design_id)
    source = designs.read_file(plugin.folder, design)
    try:
        checked = designcheck.check(source)
    except designcheck.DesignRefused as error:
        return {"sha256": hashlib.sha256(source).hexdigest(), "refused": str(error), "reason": "file", "previews": [], "plain": _plain_of(runner, plugin)}
    try:
        entry = runner.data(plugin.name, "sample") if runner is not None else None
        data = entry.get("data") if entry else None
    except Exception as error:  # a bad sample file or a plug-in's own sample(): the reason, never a 500
        log.warning("design preview of %s: the sample could not be read: %s", plugin.name, type(error).__name__)
        return {"sha256": checked.sha256, "refused": "the plug-in's sample data could not be read", "reason": "sample", "previews": [], "plain": []}
    sizes = [size for size in ("cell", "wide", "full") if designs.fits(design, size)]
    if data is None and checked.keys:
        return {"sha256": checked.sha256, "refused": "the plug-in brings no sample data to show the design with", "reason": "sample", "previews": [], "plain": []}
    data = {} if data is None else data
    try:  # a dry run: the sample must hold every key the design names
        designcheck.render(checked, data)
    except (KeyError, ValueError, TypeError, IndexError) as error:
        return {"sha256": checked.sha256, "refused": f"the sample data has no {error}"[:200], "reason": "sample", "previews": [], "plain": plain_lines(plugin.name, "", data)}
    parent = store.state_dir() / "preview"
    parent.mkdir(parents=True, exist_ok=True)
    if not _preview_lock.acquire(timeout=RENDER_WAIT):
        raise render.RenderError("another render is running")
    try:
        _sweep(parent)
        state = Path(tempfile.mkdtemp(dir=parent))
        try:
            composer = Composer(lambda name: blocks.Part(None), remember=False, state=state)
            renderer = render.Renderer(state, composer=composer)
            previews = []
            for size in sizes:
                page = composer.design_preview(checked, data, size)
                file = renderer({"html": str(page), "screen": f"design-{size}"}, {"resolution": "1920x1080"})
                previews.append({"size": size, "jpeg": file.read_bytes()})
            return {"sha256": checked.sha256, "refused": None, "reason": None, "previews": previews, "plain": plain_lines(plugin.name, "", data)}
        finally:
            shutil.rmtree(state, ignore_errors=True)
    finally:
        _preview_lock.release()


def child_colours(path=None) -> dict[str, str]:
    """The stored colour of each person of kind child, by name casefolded (#333); a child with none is left out and
    its card keeps the alternation. Never raises: a store that cannot be read means no colours."""
    try:
        found: dict[str, str] = {}
        for person in people.listing(path):  # in the order added: the first of two with one name wins
            if person.get("kind") == "child":
                found.setdefault(person["name"].casefold(), person.get("colour"))
        return {name: colour for name, colour in found.items() if colour}
    except (sqlite3.Error, OSError, RuntimeError, KeyError, TypeError, AttributeError) as error:
        log.warning("person colours not read, the timetable cards keep their own: %s: %s", type(error).__name__, error)
        return {}


class Composer:
    def __init__(self, data_for: DataFor, *, state: Path | None = None, root: Path = ROOT, remember: bool = True,
                 folder: Path | None = None, path: Path | None = None, design_for: DesignFor | None = None):
        self.design_for = design_for  # (plug-in, design id) -> the checked, approved design, or None (#27)
        self.data_for, self.state, self.root = data_for, state, Path(root).resolve()
        self.remember, self.folder, self.path = remember, folder, path
        self._used: set[str] = set()  # the cards already on the page being composed
        self._kinds: list[str] | None = None  # the kinds the display being composed may show (#415); None: no limit
        self._period: tuple[str | None, int | None] = (None, None)  # (refresh period key, display) of the page being composed (#293)

    def template_html(self, template: dict, columns: list, word: str, day: date, key: str = "template", card: str | None = None,
                      slot: str | None = None, day_type: str | None = None, display_id: int | None = None,
                      period: str | None = None) -> str:
        """One screen from a template (#14): the art on its side at its share, the cell's blocks in the data columns.
        `columns` is one list of blocks per data column (`templates.check_blocks`); `word` is the art's vault word and
        `key` names the screen, so each block keeps its card for the day (the vault's own record is the one file this
        writes, unless `remember` is off). The art is the whole poster (vault place
        `f`, contain), whatever the share. With no picture the art area shows an empty state and the log names the
        template and the word. Raises TemplateError for a template or blocks that do not fit."""
        templates.check(template, "template")
        if "area" in template:
            return self.area_html(template, day, key)
        columns = templates.check_blocks(template, columns, f"screen {key}")
        share = template["art"]
        if share not in ART_SHARE:  # the two lists must agree: a new fraction is added to both
            raise templates.TemplateError(f"template: art {share} has no width in compose.ART_SHARE")
        self._used = set()
        self._period = (period, display_id)
        try:
            self._kinds = store.display_kinds(display_id, self.path)
        except (sqlite3.Error, OSError) as error:  # no picture rather than a kind the display does not show
            log.warning("the display's kinds could not be read, no picture this time: %s", type(error).__name__)
            self._kinds = []
        design = self.root / store.PAGES
        head = "".join(f'<link rel="stylesheet" href="{(design / sheet).as_uri()}">' for sheet in STYLES)
        cache: dict[str, blocks.Part] = {}
        colours = child_colours(self.path) if any(entry['block'] == 'timetable' for column in columns for entry in column) else {}
        look = self._settings(display_id)
        framed = share != "1" or look["art_full"] == "white-wall"  # Art 100 %: the approved look, or framed on the white wall
        art = self._template_art(template, word, day, key, framed, card, (slot, day_type, display_id), look)
        data = ""
        if columns:
            parts = []
            widths, zoom = fit(share, columns)
            for number, column in enumerate(columns, 1):
                sections = []
                for index, entry in enumerate(column, 1):
                    if entry["block"] == "birthday":
                        part = self._birthday_part(day, cache)
                    else:
                        plugin = blocks.plugin_of(entry)
                        if plugin not in cache:
                            cache[plugin] = self.data_for(plugin)
                        part = cache[plugin]
                    sections.append(blocks.render(entry, part, day, self._picture(day),
                                                  f"{key}/{number}.{index}", self._art(day), colours))
                parts.append(f'<div class="col" style="width:{widths[number - 1]}px">{"".join(sections)}</div>')
            data = f'<div class="data"><div class="cols" style="zoom:{zoom:.4f}">{"".join(parts)}</div></div>'
        wall = look["wall"] if look["wall"] in WALL_PAINT else template.get("wall", "day")  # "slot": the template's own wall
        classes = ["wall", f"wall-{wall}", "tpl", f"art-{share.replace('/', '-')}"]
        classes.append("art-all" if share == "1" else f"side-{template['side']}")
        if framed:
            classes.append("framed")
        classes.append(f"cols-{len(columns)}")
        extra = ""  # only a non-default setting adds CSS: the defaults write the page they always did
        if look["wall"] == "warm-grey" and framed:
            extra += f".tpl.framed.wall-warm-grey{{--w:{WALL_PAINT['warm-grey']}}}"
        if framed and look["wall"] in artsettings.TEXTURE_WALLS:  # a texture covers the art area only: the data column stays white
            texture = (design / "textures" / "walls" / f"{look['wall']}.jpg").as_uri()
            extra += f".tpl.framed .art{{background:url({texture}) 0 0/1024px 1024px repeat}}"
        if framed and look["frame"] in FRAME_FILES:
            extra += self._moulding(design, look["frame"])
        if not look["shadow_box"]:
            extra += ".tpl .hang::after{display:none}"  # the picture is not set back
        extra = f"<style>{extra}</style>" if extra else ""
        return ('<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Wandbild</title>'
                f'<meta name="frame-size" content="1920 1080">{head}{TEMPLATE_STYLE}{extra}</head><body class="wb">'
                f'<main class="{" ".join(classes)}" style="--art:{ART_SHARE[share]}">{art}{data}</main></body></html>\n')

    def _birthday_part(self, day: date, cache: dict[str, blocks.Part]) -> blocks.Part:
        """Use the birthdays plug-in when fresh for `day`, falling back to hallway (#29)."""
        if "birthdays" not in cache:
            try:
                cache["birthdays"] = self.data_for("birthdays")
            except (sqlite3.Error, ValueError, TypeError, OSError) as error:  # a damaged row costs this plug-in, not the screen: the hallway data serves
                log.warning("the birthdays data could not be read: %s", type(error).__name__)
                cache["birthdays"] = blocks.Part(None)
        mine = cache["birthdays"]
        if (isinstance(mine.data, dict) and "birthday" in mine.data and "birthday_tomorrow" in mine.data
                and isinstance(mine.fetched_at, datetime) and mine.fetched_at.date() == day and not mine.too_old):
            return mine
        if "hallway" not in cache:
            cache["hallway"] = self.data_for("hallway")
        return cache["hallway"]

    def area_html(self, template: dict, day: date, key: str = "area") -> str:
        """A plug-in's own area (#27): the whole screen holds the plug-in's approved design filled with its data. The design is
        used only when its file is the approved one, it fits and it passes the check (`design_for`) and the data holds every
        key it names; in every other case, and for a template with no design, the plug-in's data shows as the plain block.
        The design sits in a box that clips and contains it: nothing of it reaches outside its area."""
        plugin = template["area"]
        part = self.data_for(plugin)
        inner = None
        if template.get("design") and self.design_for is not None and part.data is not None and not part.old and not part.too_old:
            try:  # the plain block carries the "Stand" line and the "no current data" words for old data: a design shows current data only
                checked = self.design_for(plugin, template["design"])
                if checked is not None:
                    inner = designcheck.render(checked, part.data)
            except (KeyError, ValueError, TypeError, IndexError, AttributeError) as error:
                log.warning("design %s of %s is not shown, the plain block does: %s: %s", template["design"], plugin, type(error).__name__, error)
        if inner is None:
            inner = blocks.render({"block": "plain", "plugin": plugin}, part, day, self._picture(day), f"{key}/area", self._art(day), {})
        return self._design_page(inner, template.get("wall", "day"), CONTENT_W, CONTENT_H)

    def _design_page(self, inner: str, wall: str, width: int, height: int) -> str:
        """The page that holds a design's markup in its clipping box of `width` x `height` (numbers of ours)."""
        head = "".join(f'<link rel="stylesheet" href="{(self.root / store.PAGES / sheet).as_uri()}">' for sheet in STYLES)
        return ('<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Wandbild</title>'
                f'<meta name="frame-size" content="1920 1080">{head}{AREA_STYLE}</head><body class="wb">'
                f'<main class="wall wall-{blocks.e(wall)} area"><div class="design" style="width:{int(width)}px;height:{int(height)}px">'
                f'{inner}</div></main></body></html>\n')

    def design_preview(self, checked, data, size: str) -> Path:
        """The page of one design filled with `data` in the room of `size` (cell, wide or full), for a preview (#27). KeyError
        when the data lacks a key the design names."""
        width, height = {"cell": (BLOCK_W, BLOCK_H), "wide": (WIDE_W, BLOCK_H), "full": (CONTENT_W, CONTENT_H)}[size]
        return self._write(self._design_page(designcheck.render(checked, data), "day", width, height), f"design-{size}")

    @staticmethod
    def _moulding(design: Path, frame: str) -> str:
        """A frame drawn from its file (#24): the wood moulding (44 px) or a carved one (72 px) replaces the mat border, with
        no bevel and no mat inside it. The room the solid frame keeps (100 px beside, 232 px below, the picture 708 px high)
        grows by twice the difference to its 34 px, so the picture's box shrinks and the frame stays clear of the art area's edges."""
        grow = 2 * (MOULDING[frame] - MOULDING["solid"])
        name, slice_ = FRAME_FILES[frame]
        grain = (design / "textures" / "frames" / name).as_uri()
        width = MOULDING[frame]
        return (f".tpl .hang{{border:{width}px solid #6b3a1e;border-image:url({grain}) {slice_} / {width}px stretch;"
                f"max-width:calc(100% - {100 + grow}px);max-height:calc(100% - {232 + grow}px)}}"
                f".tpl .hang::before{{display:none}}.tpl .hang img{{max-height:{708 - grow}px}}"
                f".tpl .hang.empty{{width:calc(100% - {100 + grow}px);height:calc(100% - {232 + grow}px)}}"
                f".tpl .art.has-cr .hang{{max-height:calc(100% - {266 + grow}px)}}")

    def _settings(self, display_id: int | None) -> dict:
        """The art settings that hold for a display (its own, else the house's, else the defaults, #23). Trouble reading
        them leaves the defaults, the look the screens always had."""
        try:
            try:
                return artsettings.get(display_id, self.path)["settings"]
            except artsettings.NoDisplay:  # a display retired since the plan was read: the house's settings hold
                return artsettings.get(None, self.path)["settings"]
        except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError, artsettings.NoDisplay, artsettings.Damaged) as error:
            log.warning("art settings not read, the defaults hold: %s: %s", type(error).__name__, error)
            return artsettings.defaults()

    @staticmethod
    def _frame(look: dict) -> str:
        """The frame's colours: the approved mat, or one colour with its dark and light edge mixed from it."""
        colour = look["frame_colour"]
        if colour == "mat" or not artsettings.HEX.fullmatch(str(colour)):
            return MAT
        return f"--fc:{colour};--dk:color-mix(in oklch,{colour},#000 22%);--lt:color-mix(in oklch,{colour},#fff 55%)"

    def _weather_word(self, day: date) -> str | None:
        """Today's weather as a word (blocks.weather_word) for the weather condition of a rule; None for any other day or
        when the weather data holds none (the condition then does not hold)."""
        try:
            if day != datetime.now(playlist.TZ).date():
                return None
            part = self.data_for("hallway")
            fetched = part.fetched_at
            if part.old or (isinstance(fetched, datetime) and playlist.local(fetched).date() != day):
                return None  # the weather block calls such data not current: a rule does not act on it either
            return blocks.weather_word(str(part.data["weather"]["cond"]))
        except (KeyError, TypeError, AttributeError, ValueError):
            return None

    def _chosen(self, word: str, day: date, key: str, where: tuple) -> dict | None:
        """The art by the art selection (#22): a pin for the day, else the first matching rule's words in turn, else the
        screen's own word; the never-show tags hold for each. Any trouble reading the rules leaves the screen's own word."""
        slot, day_type, display_id = where
        never: list[str] = []
        words: list[str] = []
        if slot and day_type:
            try:
                decided = artselect.decide(display_id, day, slot, day_type, self.path, self._weather_word(day))
            except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                log.warning("art selection not read, the screen's own word holds: %s: %s", type(error).__name__, error)
            else:
                never, words = decided["never"], decided["words"]
                if decided["pin"]:
                    try:
                        pinned = vault.card(decided["pin"], folder=self.folder, path=self.path)
                    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
                        log.warning("pinned card not read, the rules hold: %s: %s", type(error).__name__, error)
                        pinned = None
                    if pinned:
                        self._used.add(pinned["card_id"])
                        return pinned
        for each in [*words, word]:
            found = self._pick(each, f"{key}/art", "f", day, never)
            if found:
                return found
        return None

    def _template_art(self, template: dict, word: str, day: date, key: str, framed: bool = False, card: str | None = None,
                      where: tuple = (None, None, None), look: dict | None = None) -> str:
        look = look or artsettings.defaults()
        mat = self._frame(look)
        if card:  # Show it now: the named card, not the word's pick (a card that cannot be shown fails the page, the hold is dropped)
            found = vault.card(card, folder=self.folder, path=self.path)
            if found is None:
                raise ValueError(f"card {card} cannot be shown")
            self._used.add(found["card_id"])  # a block of the same screen picks another card, as for any art
        else:
            found = self._chosen(word, day, key, where)
        if not found:
            log.warning("screen %s, template %s: no vault picture for %r, the art area stays empty", key,
                        json.dumps(template, sort_keys=True), word)
            if framed:
                return f'<div class="art"><div class="hang empty" style="{mat}"><div class="nopic">Kein Bild</div></div></div>'
            return '<div class="art"><div class="nopic">Kein Bild</div></div>'
        own = found.get("framing")
        if framed and own and framing.mat_px(own) == 0:  # a card whose mat is 0 has no mat at all (#431): no hang, no frame, no sign
            framed = False
        label = framed and look["label"].get(LABEL_KIND.get(found.get("kind"), "artworks"), True)  # one switch per kind of picture
        credit = bool(label and self._credit(found) and self._text(found, "artist"))  # the sign's last line (#301): room for five lines
        room = framing.SIGN_ROOM_CREDIT if credit else framing.SIGN_ROOM
        moulding = MOULDING[look["frame"]] if look["frame"] in FRAME_FILES else None  # a moulding replaces the card's mat (#24)
        framed_look = framing.art_style(found, framed, room, moulding) if found.get("framing") else None  # a card's own framing wins (#346)
        style = f' style="{framed_look["img"]}"' if framed_look else ""
        image = f'<img src="{Path(found["file"]).as_uri()}" alt="" data-sha256="{blocks.e(found["sha256"])}"{style}>'
        wrap = f' style="{framed_look["art"]}"' if framed_look else ""
        if not framed:
            return f'<div class="art"{wrap}>{image}</div>'
        hang = f"{mat};{framed_look['hang']}" if framed_look else mat
        return f'<div class="art{" has-cr" if credit else ""}"{wrap}><div class="hang" style="{hang}">{image}</div>{self._sign(found) if label else ""}</div>'

    @staticmethod
    def _text(found: dict, name: str) -> str:  # a card's free fields are unchecked: a number or a list must not break the page
        value = found.get(name)
        return str(value).strip() if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""

    @classmethod
    def _credit(cls, found: dict) -> str:
        """The stored credit line of a picture from an art source (#301), as it is: the last, grey line of the sign."""
        return cls._text(found, "credit") if isinstance(found.get("credit"), str) else ""

    @classmethod
    def _sign(cls, found: dict) -> str:
        """The paper sign under a framed artwork: the artist in bold, then the title, year and technique, then the
        credit when the card has one. A poster has no artist in its card and so no sign."""
        def text(name: str) -> str:
            return cls._text(found, name)
        artist = text("artist")
        if not artist:
            return ""
        rest = ", ".join(part for part in (text("year"), text("technique"))
                         if part)
        title = text("title")
        second = f"<i>{blocks.e(title)}</i>" if title else ""
        if rest:
            second += (", " if second else "") + blocks.e(rest)
        credit = cls._credit(found)
        return (f'<div class="sign{" has-cr" if credit else ""}"><p><b>{blocks.e(artist)}</b></p>{f"<p>{second}</p>" if second else ""}'
                f'{f"<p class=\"cr\">{blocks.e(credit)}</p>" if credit else ""}</div>')

    def template_page(self, template_id: str, columns: list, word: str, screen: str, day: date, card: str | None = None,
                      slot: str | None = None, day_type: str | None = None, display_id: int | None = None,
                      period: str | None = None) -> Path:
        """The page of a template screen (#14), written to APP_STATE/pages/. The template is the file
        `wandbild/templates/<template_id>.json` or, for `my-<n>`, a saved row of the composer's own database; `columns`
        and `word` are the cell's."""
        if self.path is None:
            template = templates.load(template_id)
        else:
            with closing(store.connect(self.path)) as connection:
                template = templates.load(template_id, connection)
        return self._write(self.template_html(template, columns, word, day, screen, card, slot, day_type, display_id, period), screen)

    def _write(self, html: str, screen: str) -> Path:
        text = html.encode("utf-8")
        folder = (self.state or store.state_dir()) / "pages"
        folder.mkdir(parents=True, exist_ok=True)
        name = "".join(c if c.isalnum() or c == "-" else "_" for c in screen)[:40]
        base = os.path.realpath(folder)
        folder = Path(base)  # resolved, so _tidy compares the same spelling as `out`
        out_path = os.path.realpath(os.path.join(base, f"{name}-{hashlib.sha256(text).hexdigest()[:24]}.html"))
        if not out_path.startswith(base + os.sep):  # the name keeps letters, digits and "-" only; checked again
            raise ValueError(f"page {name!r} would be written outside {folder}")
        out = Path(out_path)
        if not out.is_file():
            part = out.with_suffix(".part")
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # family data: the owner only
            with os.fdopen(fd, "wb") as file:
                file.write(text)
                file.flush()
                os.fsync(file.fileno())  # a power cut never leaves an empty page that is then kept
            part.replace(out)
        self._tidy(folder, name, out)
        return out

    @staticmethod
    def _tidy(folder: Path, name: str, keep: Path) -> None:
        """This screen's older pages go after a day: data changes every few minutes, and each change is a page."""
        limit = time.time() - KEEP_PAGES
        mine = re.compile(re.escape(name) + r"-[0-9a-f]{24}\.(html|part)")  # never another screen whose id starts so
        for old in folder.glob(f"{name}-*"):
            try:
                if old != keep and mine.fullmatch(old.name) and old.stat().st_mtime < limit:
                    old.unlink()
            except OSError as error:
                log.warning("old page %s not removed: %s", old.name, error)

    def _pick(self, word: str, block_id: str, place: str, day: date, never: list[str] | None = None) -> dict | None:
        if not word:
            return None
        try:
            found = vault.pick(word, place, block_id, day, remember=self.remember, folder=self.folder, path=self.path,
                               avoid=self._used, never=never, period=self._period[0], owner=self._period[1],
                               kinds=self._kinds)
        except (OSError, ValueError, sqlite3.Error) as error:
            log.warning("no vault picture for %s (%s): %s", block_id, word, error)
            return None
        if found:
            self._used.add(found["card_id"])
        return found

    def _art(self, day: date) -> blocks.Art:
        def art(word: str, block_id: str, place: str) -> dict | None:
            found = self._pick(word, block_id, place, day)
            return {**found, "uri": Path(found["file"]).as_uri()} if found else None
        return art

    def _picture(self, day: date) -> blocks.Picture:
        def picture(word: str, block_id: str, place: str) -> str:
            found = self._pick(word, block_id, place, day)
            if not found:
                return f'<div class="nopic">{blocks.e(word)}</div>'
            return (f'<img class="pic" src="{Path(found["file"]).as_uri()}" alt="" data-sha256="{blocks.e(found["sha256"])}"'
                    f' style="{framing.pic_style(found)}">')
        return picture


class NoSuchDesign(KeyError):
    """The plug-in brings no design of that id."""


def _sweep(parent: Path) -> None:
    """A preview killed mid-render left its folder: gone after an hour."""
    for stale in parent.iterdir():
        try:
            if stale.is_dir() and time.time() - stale.stat().st_mtime > 3600:
                shutil.rmtree(stale, ignore_errors=True)
        except OSError:
            pass


def render_slot(slot: dict, runner, source: str = "live", resolution: str = "1920x1080") -> bytes:
    """One slot's screen (an html page of design/ or a template) rendered for a person to look at, from
    live or sample data. Nothing is stored: no vault picture is remembered and no file is kept. One at a time in
    this process: one Chromium beside the engine's. Raises render.RenderError."""
    from . import render  # render imports store only; imported here so compose stays importable without it
    parent = store.state_dir() / "preview"
    parent.mkdir(parents=True, exist_ok=True)
    if not _preview_lock.acquire(timeout=RENDER_WAIT):  # a queue of renders never holds every worker thread
        raise render.RenderError("another render is running")
    try:  # one preview at a time in this process: one Chromium beside the engine's
        _sweep(parent)
        state = Path(tempfile.mkdtemp(dir=parent))  # its own folder: another process's preview never touches it
        try:
            composer = Composer(runner_data(runner, source), remember=False, state=state, design_for=runner_designs(runner))
            file = render.Renderer(state, composer=composer)(slot, {"resolution": resolution})
            return file.read_bytes()
        finally:  # a preview keeps nothing: its page holds family data
            shutil.rmtree(state, ignore_errors=True)
    finally:
        _preview_lock.release()
