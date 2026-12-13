"""The composer: a layout and the plug-ins' data to one page the renderer opens.

The page uses the design's stylesheets by absolute file:// URL, places each block in its cell of the 3 x 2 wall, and
takes each block's picture from the vault by word (`vault.pick`, with the place of the block's frame). It is written to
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
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from . import blocks, layouts, playlist, store, templates, vault

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent
KEEP_PAGES = 24 * 3600  # seconds a screen's older composed page is kept
_preview_lock = threading.Lock()
RENDER_WAIT = 15  # seconds a render waits for the one before it
SHEET = ("sheet-1", "sheet-2", "school-morning")  # every block once, for the maintainer's one approval
STYLES = ("tokens/tokens.css", "tokens/wandbild-tokens.css", "components/components.css", "components/blocks.css")
DataFor = Callable[[str], blocks.Part]
ART_SHARE = {"1": "100%", "3/4": "75%", "2/3": "66.667%", "1/2": "50%", "1/3": "33.333%"}  # the template's --art
TEMPLATE_STYLE = (  # where the art and the data sit (#14); the look of the blocks is design's, in blocks.css
    "<style>.tpl{display:flex;gap:36px;box-sizing:border-box}.tpl.side-right{flex-direction:row-reverse}"
    ".tpl .art{flex:0 0 calc(var(--art) - 36px);display:flex;align-items:center;justify-content:center;min-width:0}"
    ".tpl.art-all .art{flex-basis:100%}.tpl .art img{width:100%;height:100%;object-fit:contain}"
    ".tpl .data{flex:1 1 0;display:flex;align-items:center;justify-content:center;min-width:0}"
    ".tpl .cols{display:flex;gap:36px;flex:none}.tpl .col{display:flex;flex-direction:column;gap:36px;flex:none}</style>")
GAP, CONTENT_W, CONTENT_H = 36, 1848, 1008  # the wall's gap and the room inside its padding (design/components/blocks.css)
BLOCK_W, WIDE_W, BLOCK_H = 592, 1220, 486  # a block's own size there: the blocks are drawn at it and never reflow


def fit(share: str, columns: list) -> tuple[list[int], float]:
    """The width of each data column at the blocks' own size, and the zoom that makes the columns fit the room the
    art leaves: a wide block needs its two cells, and the blocks stack at 486 px each."""
    from fractions import Fraction
    if not columns or not all(columns):
        raise templates.TemplateError("template: a data column needs at least one block")
    widths = [WIDE_W if any(layouts.BLOCKS[entry["block"]]["wide"] for entry in column) else BLOCK_W
              for column in columns]
    natural_w = sum(widths) + GAP * (len(widths) - 1)
    natural_h = max(BLOCK_H * len(column) + GAP * (len(column) - 1) for column in columns)
    room = float(CONTENT_W * (1 - Fraction(share)))  # the art's slot is its share less one gap, and the gap is the rest
    return widths, min(1.0, room / natural_w, CONTENT_H / natural_h)


def runner_data(runner, source: str = "live") -> DataFor:
    """Plug-in data through the runner: its data, the time it was fetched and the twice-its-interval rule;
    source="sample" gives each plug-in's invented sample (the preview)."""
    def data_for(name: str) -> blocks.Part:
        entry = runner.data(name, source) if runner is not None else None
        if not entry or entry.get("data") is None:
            return blocks.Part(None)
        fetched = entry.get("fetched_at")
        if isinstance(fetched, str):
            fetched = datetime.fromisoformat(fetched)
        if isinstance(fetched, datetime):
            fetched = playlist.local(fetched)  # the day check compares house days, never UTC ones
        return blocks.Part(entry["data"], fetched, bool(entry.get("old")))
    return data_for


class Composer:
    def __init__(self, data_for: DataFor, *, state: Path | None = None, root: Path = ROOT, remember: bool = True,
                 folder: Path | None = None, path: Path | None = None):
        self.data_for, self.state, self.root = data_for, state, Path(root).resolve()
        self.remember, self.folder, self.path = remember, folder, path
        self._used: set[str] = set()  # the cards already on the page being composed

    def html(self, layout_id: str | list[str], day: date) -> str:
        """One wall, or for a list of layouts their walls stacked (the preview sheet, 1080 px each)."""
        self._used = set()
        ids = list(layout_id) if isinstance(layout_id, (list, tuple)) else [layout_id]
        design = self.root / store.PAGES
        head = "".join(f'<link rel="stylesheet" href="{(design / sheet).as_uri()}">' for sheet in STYLES)
        cache: dict[str, blocks.Part] = {}
        walls = "".join(self._wall(one, day, cache) for one in ids)
        return ('<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Wandbild</title>'
                f'<meta name="frame-size" content="1920 {1080 * len(ids)}">{head}</head><body class="wb">'
                f'{walls}</body></html>\n')

    def template_html(self, template: dict, columns: list, word: str, day: date, key: str = "template") -> str:
        """One screen from a template (#14): the art on its side at its share, the cell's blocks in the data columns.
        `columns` is one list of blocks per data column (`templates.check_blocks`); `word` is the art's vault word and
        `key` names the screen, so each block keeps its card for the day (the vault's own record is the one file this
        writes, unless `remember` is off). The art is the whole poster (vault place
        `f`, contain), whatever the share. With no picture the art area shows an empty state and the log names the
        template and the word. Raises TemplateError for a template or blocks that do not fit."""
        templates.check(template, "template")
        if "area" in template:
            raise templates.TemplateError("template: a plug-in's own area is not composed here")
        columns = templates.check_blocks(template, columns, f"screen {key}")
        share = template["art"]
        if share not in ART_SHARE:  # the two lists must agree: a new fraction is added to both
            raise templates.TemplateError(f"template: art {share} has no width in compose.ART_SHARE")
        self._used = set()
        design = self.root / store.PAGES
        head = "".join(f'<link rel="stylesheet" href="{(design / sheet).as_uri()}">' for sheet in STYLES)
        cache: dict[str, blocks.Part] = {}
        art = self._template_art(template, word, day, key)
        data = ""
        if columns:
            parts = []
            widths, zoom = fit(share, columns)
            for number, column in enumerate(columns, 1):
                sections = []
                for index, entry in enumerate(column, 1):
                    plugin = blocks.BLOCKS[entry["block"]][0]
                    if plugin not in cache:
                        cache[plugin] = self.data_for(plugin)
                    sections.append(blocks.render(entry, cache[plugin], day, self._picture(day),
                                                  f"{key}/{number}.{index}", self._art(day)))
                parts.append(f'<div class="col" style="width:{widths[number - 1]}px">{"".join(sections)}</div>')
            data = f'<div class="data"><div class="cols" style="zoom:{zoom:.4f}">{"".join(parts)}</div></div>'
        classes = ["wall", f"wall-{template.get('wall', 'day')}", "tpl", f"art-{share.replace('/', '-')}"]
        classes.append("art-all" if share == "1" else f"side-{template['side']}")
        classes.append(f"cols-{len(columns)}")
        return ('<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Wandbild</title>'
                f'<meta name="frame-size" content="1920 1080">{head}{TEMPLATE_STYLE}</head><body class="wb">'
                f'<main class="{" ".join(classes)}" style="--art:{ART_SHARE[share]}">{art}{data}</main></body></html>\n')

    def _template_art(self, template: dict, word: str, day: date, key: str) -> str:
        found = self._pick(word, f"{key}/art", "f", day)
        if not found:
            log.warning("screen %s, template %s: no vault picture for %r, the art area stays empty", key,
                        json.dumps(template, sort_keys=True), word)
            return '<div class="art"><div class="nopic">Kein Bild</div></div>'
        return (f'<div class="art"><img src="{Path(found["file"]).as_uri()}" alt="" data-sha256="'
                f'{blocks.e(found["sha256"])}"></div>')

    def _wall(self, layout_id: str, day: date, cache: dict) -> str:
        layout = layouts.load(layout_id)
        sections = []
        for entry in sorted(layout["blocks"], key=lambda item: item["at"]):
            plugin = blocks.BLOCKS[entry["block"]][0]
            if plugin not in cache:
                cache[plugin] = self.data_for(plugin)
            block_id = f"{layout_id}/{entry['at']}"
            markup = blocks.render(entry, cache[plugin], day, self._picture(day), block_id, self._art(day))
            row, column = divmod(entry["at"] - 1, layouts.COLUMNS)
            span = " / span 2" if layouts.BLOCKS[entry["block"]]["wide"] else ""
            markup = markup.replace('<section class="block ', f'<section style="grid-row:{row + 1};grid-column:'
                                                             f'{column + 1}{span}" class="block ', 1)
            sections.append(markup)
        return f'<main class="wall wall-{layout["wall"]}">{"".join(sections)}</main>'


    def page(self, layout_id: str | list[str], screen: str, day: date) -> Path:
        """Writes the composed page to APP_STATE/pages/ and returns it."""
        return self._write(self.html(layout_id, day), screen)

    def template_page(self, template_id: str, columns: list, word: str, screen: str, day: date) -> Path:
        """The page of a template screen (#14), written to APP_STATE/pages/ like a layout's. The template is the
        file `wandbild/templates/<template_id>.json`; `columns` and `word` are the cell's."""
        return self._write(self.template_html(templates.load(template_id), columns, word, day, screen), screen)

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

    def _pick(self, word: str, block_id: str, place: str, day: date) -> dict | None:
        if not word:
            return None
        try:
            found = vault.pick(word, place, block_id, day, remember=self.remember, folder=self.folder, path=self.path,
                               avoid=self._used)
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
            x, y = found["focus"]
            return (f'<img class="pic" src="{Path(found["file"]).as_uri()}" alt="" data-sha256="{blocks.e(found["sha256"])}"'
                    f' style="object-position:{x * 100:g}% {y * 100:g}%">')
        return picture


def preview(layout_id: str | list[str], runner, source: str, day: date, resolution: str = "1920x1080") -> bytes:
    """A layout (or the sheet's walls) rendered from live or sample data for a person to look at: it never changes
    which vault picture a block keeps, and its files are not kept. Raises render.RenderError."""
    name = "sheet" if isinstance(layout_id, (list, tuple)) else "preview"  # never from the request: its own folder
    return render_slot({"screen": name, "layout": layout_id, "start": day.isoformat()}, runner, source, resolution)


def render_slot(slot: dict, runner, source: str = "live", resolution: str = "1920x1080") -> bytes:
    """One slot's screen (an html page of design/, a layout or a template) rendered for a person to look at, from
    live or sample data. Nothing is stored: no vault picture is remembered and no file is kept. One at a time in
    this process: one Chromium beside the engine's. Raises render.RenderError."""
    from . import render  # render imports store only; imported here so compose stays importable without it
    parent = store.state_dir() / "preview"
    parent.mkdir(parents=True, exist_ok=True)
    if not _preview_lock.acquire(timeout=RENDER_WAIT):  # a queue of renders never holds every worker thread
        raise render.RenderError("another render is running")
    try:  # one preview at a time in this process: one Chromium beside the engine's
        for stale in parent.iterdir():  # a preview killed mid-render left its folder: gone after an hour
            try:
                if stale.is_dir() and time.time() - stale.stat().st_mtime > 3600:
                    shutil.rmtree(stale, ignore_errors=True)
            except OSError:
                pass
        state = Path(tempfile.mkdtemp(dir=parent))  # its own folder: another process's preview never touches it
        try:
            composer = Composer(runner_data(runner, source), remember=False, state=state)
            file = render.Renderer(state, composer=composer)(slot, {"resolution": resolution})
            return file.read_bytes()
        finally:  # a preview keeps nothing: its page holds family data
            shutil.rmtree(state, ignore_errors=True)
    finally:
        _preview_lock.release()


def main(argv: list[str] | None = None) -> int:
    """`python -m wandbild.compose sheet <out.jpg> [--sample] [--day YYYY-MM-DD]`: the preview sheet with every block,
    from the store's last good plug-in data, at 3840 x 6480, owner-only (for the maintainer's one approval)."""
    import argparse
    from . import plugins
    parser = argparse.ArgumentParser(prog="python -m wandbild.compose")
    parser.add_argument("what", choices=["sheet"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--sample", action="store_true", help="the plug-ins' invented samples instead of live data")
    parser.add_argument("--day", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    store.migrate()
    runner = plugins.Runner(plugins.discover())
    data = preview(list(SHEET), runner, "sample" if args.sample else "live", args.day or datetime.now(playlist.TZ).date(), "3840x2160")
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # family data
    with os.fdopen(fd, "wb") as file:
        file.write(data)
    print(f"{args.out}: {len(data)} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
