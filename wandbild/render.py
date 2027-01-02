"""From a picture, its look and the cards to the JPEG that hangs on the wall.

`page` writes the HTML, `jpeg` draws it. Chromium runs in a child process with a time limit, one at a time; it is given
only our own page and one local picture, and may not use the network. The same page is drawn once: the file is named by
its content.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from html import escape, unescape
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import collage as composing
from . import db, icons, library
from .kit import Home

log = logging.getLogger(__name__)
HERE = Path(__file__).with_name("wall")
WIDTH, HEIGHT, SCALE = 1920, 1080, 2
TIMEOUT = 60
KEEP = 3 * 24 * 3600
_one = threading.Lock()
DAYS_EN = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday"
DAYS_DE = "Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag"


class Failed(Exception):
    pass


@dataclass(frozen=True)
class Page:
    html: str

    @property
    def id(self) -> str:
        style = hashlib.sha256((HERE / "wall.css").read_bytes()).digest()
        return hashlib.sha256(style + self.html.encode()).hexdigest()[:32]


def _shade(colour: str, light: float) -> str:
    """The colour brought to one lightness, so a wall is calm behind any picture; its hue stays, muted."""
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    grey = (r + g + b) / 3
    parts = [grey + (part - grey) * .55 for part in (r, g, b)]
    move = light - sum(parts) / 3
    return "#%02x%02x%02x" % tuple(round(255 * min(1, max(0, part + move))) for part in parts)


def _colours(wall: str, picture: dict | None) -> str:
    if wall == "auto":
        wall = _shade(picture["colour"], .16) if picture else "#f1efea"
    r, g, b = (int(wall[i:i + 2], 16) for i in (1, 3, 5))
    dark = .299 * r + .587 * g + .114 * b < 128
    ink = ("#f6f3ec", "rgb(246 243 236 / .74)", "rgb(246 243 236 / .28)") if dark else \
          ("#1b1a18", "rgb(27 26 24 / .72)", "rgb(27 26 24 / .24)")
    return f"--wall:{wall};--ink:{ink[0]};--soft:{ink[1]};--line:{ink[2]}"


LABEL = 500  # the room a label needs beside a picture


def _nonempty(path: Path) -> bool:
    try:
        info = path.stat()
        return stat.S_ISREG(info.st_mode) and info.st_size > 0
    except OSError:
        return False


def _source(picture: dict) -> str:
    path = library.file_of(picture["sha"])
    if not _nonempty(path):
        raise Failed(f"Picture file is missing: {picture['title'] or picture['sha'][:12]}.")
    return path.resolve().as_uri()


def _check_images(html: str) -> None:
    for match in re.finditer(r'<img\b[^>]*\bsrc="(file://[^"]*)"', html):
        path = Path(unquote(urlparse(unescape(match.group(1))).path))
        if not _nonempty(path):
            raise Failed(f"Picture file is missing: {path.name}.")


def _piece(picture: dict, look: dict, room: tuple[int, int], alone: bool, label: bool = False) -> str:
    """The picture with its mat and frame, as large as the room allows, moved aside where a label would touch it."""
    frame = look["frame"]
    edge = {"none": 0, "gilt": 46}.get(frame, 34)
    mat = round(HEIGHT * look["mat"] / 100)
    cut = f' style="object-view-box:inset({look["trim"]}%)"' if look["trim"] else ""
    source = f'<img src="{_source(picture)}" alt=""{cut}>'
    focus = f'--focus:{picture["focus_x"]:.0%} {picture["focus_y"]:.0%}'
    hung = frame != "none" or mat or not alone
    space = 64 if hung and frame != "none" or not alone else 0
    width, height = room[0] - 2 * space, room[1] - 2 * space
    inner = width - 2 * (edge + mat), height - 2 * (edge + mat)
    if look["fit"] == "whole":
        factor = min(inner[0] / picture["width"], inner[1] / picture["height"])
        inner = round(picture["width"] * factor), round(picture["height"] * factor)
    if mat and frame == "none" and alone:  # without a frame the mat reaches the edges of the screen
        return (f'<div class="piece mat" style="width:{width}px;height:{height}px;display:grid;place-items:center;{focus}">'
                f'<div style="width:{inner[0]}px;height:{inner[1]}px">{source}</div></div>')
    outer = inner[0] + 2 * (mat + edge)
    gap = (room[0] - outer) // 2
    if label and gap < LABEL <= 2 * gap - 40:
        focus += f";margin-right:{2 * (LABEL - gap)}px"
    size = f"width:{outer}px;height:{inner[1] + 2 * (mat + edge)}px;padding:{mat}px"
    classes = " ".join(filter(None, ("piece", mat and "mat", hung and "hung", frame != "none" and f"frame frame-{frame}")))
    return f'<div class="{classes}" style="{size};{focus}">{source}</div>'


def _label(picture: dict) -> str:
    lines = [picture["artist"], picture["date"]]
    if not picture["title"] and not any(lines):
        return ""
    title = f"<b>{escape(picture['title'])}</b>" if picture["title"] else ""
    return f'<div class="label">{title}{"".join(f"<span>{escape(line)}</span>" for line in lines if line)}</div>'


def _card(card: dict) -> str:
    parts = [f'<h2>{icons.svg(card["icon"])}{escape(card["title"])}</h2>'] if card["title"] else []
    if card["value"]:
        long = " long" if len(card["value"]) > 8 else ""
        unit = card["unit"]
        small = f'<small{" class=degree" if unit.startswith("°") else ""}>{escape(unit)}</small>' if unit else ""
        parts.append(f'<div class="value{long}">{escape(card["value"])}{small}</div>')
    if card["text"]:
        parts.append(f'<p class="text">{escape(card["text"])}</p>')
    if card["items"]:
        rows = "".join(f'<li><span class="when">{escape(item["when"])}</span><span class="what">{escape(item["text"])}</span>'
                       f'<span class="note">{escape(item["note"])}</span></li>' for item in card["items"][:8])
        parts.append(f'<ul class="items">{rows}</ul>')
    return f'<section class="card">{"".join(parts)}</section>'


def _height(card: dict) -> int:
    """About how tall a card is in the side column, in pixels."""
    long = len(card["value"]) > 8
    return (72 + (38 if card["title"] else 0) + (0 if not card["value"] else 140 if long else 106)
            + (56 * min(4, -(-len(card["text"]) // 32)) if card["text"] else 0)
            + (14 + 53 * min(8, len(card["items"])) if card["items"] else 0))


def _side(cards: list[dict], home: Home) -> str:
    """Up to three cards; they get a little smaller before one is left out."""
    space = HEIGHT - 146 - 140
    cards = cards[:3]
    while len(cards) > 1 and space / sum(map(_height, cards)) < .78:
        cards = cards[:-1]
    zoom = min(1.0, max(.6, space / sum(map(_height, cards))))
    return (f'<aside class="side">{_date(home)}<div class="cards" style="zoom:{zoom:.2f}">'
            f'{"".join(map(_card, cards))}</div></aside>')


def _date(home: Home) -> str:
    names = home.say(DAYS_EN, DAYS_DE).split()
    return f'<header class="date"><b>{names[home.today.weekday()]}</b><span>{home.date_text(home.today)}</span></header>'


def collage(fields: list, whole: bool, pictures: list[dict], looks: list[dict], home: Home) -> Page:
    """Several pictures on one wall, in the fields of a layout. Each keeps its own focus and trimmed edges."""
    if whole:
        fields = composing.in_row(pictures)
    left, body = iter(zip(pictures, looks)), []
    for field in fields:
        place = f"left:{field.x:.0f}px;top:{field.y:.0f}px;width:{field.width:.0f}px;height:{field.height:.0f}px"
        if field.name == composing.DATE and not whole:
            names = home.say(DAYS_EN, DAYS_DE).split()
            size = min(field.width / 6.2, field.height / 3)
            body.append(f'<div class="field day" style="{place};font-size:{size:.0f}px"><b>{names[home.today.weekday()]}</b>'
                        f"<span>{home.date_text(home.today)}</span></div>")
            continue
        picture, look = next(left)
        cut = f"object-view-box:inset({look['trim']}%);" if look["trim"] else ""
        source = _source(picture)
        body.append(f'<div class="field" style="{place}"><img src="{source}" alt="" style="{cut}object-position:'
                    f'{picture["focus_x"]:.0%} {picture["focus_y"]:.0%}"></div>')
    return _document(_colours(looks[0]["wall"], pictures[0]), f'<div class="collage">{"".join(body)}</div>', home)


def _document(style: str, body: str, home: Home) -> Page:
    return Page(f'<!doctype html><html lang="{home.language}"><meta charset="utf-8">'
                f'<link rel="stylesheet" href="{(HERE / "wall.css").resolve().as_uri()}"><body style="{style}">{body}</body></html>')


def page(show: str, picture: dict | None, look: dict, cards: list[dict], home: Home) -> Page:
    """`show` is art, art_info or info. Without a picture, or without anything to say, the page falls back."""
    if show == "art_info" and not cards:
        show = "art"
    if show != "info" and picture is None:
        show = "info"
    body, extra = "", ""
    if show == "info":
        extra = f";--columns:{min(3, max(1, len(cards)))}"
        wall = look["wall"] if look["wall"] != "auto" else "#f1efea"
        picture = None
        body = (f'<main class="sheet">{_date(home)}<div class="grid">{"".join(map(_card, cards[:6]))}</div></main>' if cards
                else '<main class="empty"><b>' + home.say("Nothing to show yet", "Noch nichts zu zeigen") + "</b>"
                + home.say("Add a picture in Wandbild.", "Füge in Wandbild ein Bild hinzu.") + "</main>")
    else:
        wall = look["wall"]
        side = 0
        if show == "art_info":  # an upright picture leaves more room for the words
            side = 640 if picture["width"] >= picture["height"] else 860
            extra = f";--side:{side}px"
        label = _label(picture) if look["label"] == "on" and not side else ""
        body = f'<div class="hang">{_piece(picture, look, (WIDTH - side, HEIGHT), alone=not side, label=bool(label))}{label}</div>'
        if side:
            body += _side(cards, home)
    style = f'{_colours(wall, picture)};--mat:{look["mat_colour"]}{extra}'
    return _document(style, body, home)


def folder() -> Path:
    place = db.data_dir() / "drawn"
    place.mkdir(exist_ok=True, mode=0o700)
    return place


def file_of(number: str, small: bool = False) -> Path | None:
    path = folder() / f"{number}{'.small' if small else ''}.jpg"
    return path if re.fullmatch(r"[0-9a-f]{32}", number) and _nonempty(path) else None


def jpeg(page: Page) -> Path:
    """The drawn page. Raises Failed when Chromium cannot draw it."""
    out = folder() / f"{page.id}.jpg"
    small = out.with_suffix(".small.jpg")
    with _one:
        if _nonempty(out) and _nonempty(small):
            try:
                os.utime(out)
                os.utime(small)
                return out
            except OSError:
                pass
        _tidy(out)
        _check_images(page.html)
        source, part = out.with_suffix(".html"), out.with_suffix(".part.jpg")
        child = None
        try:
            source.write_text(page.html, encoding="utf-8")
            os.chmod(source, 0o600)
            child = subprocess.Popen([sys.executable, "-m", "wandbild.render", str(source), str(part)],
                                     cwd=Path(__file__).resolve().parent.parent, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.PIPE, text=True, start_new_session=True)
            _, err = child.communicate(timeout=TIMEOUT)
            if child.returncode or not _nonempty(part) or not _nonempty(part.with_suffix(".small.jpg")):
                if "playwright install" in err:
                    raise Failed("The browser that draws the pictures is missing. Run: python -m playwright install chromium")
                raise Failed((err.strip().splitlines() or ["no output"])[-1][:200])
            part.with_suffix(".small.jpg").replace(small)
            part.replace(out)
        except subprocess.TimeoutExpired:
            raise Failed(f"took more than {TIMEOUT} s") from None
        finally:
            if child is not None and child.poll() is None:  # the whole group goes, Chromium with it
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
            source.unlink(missing_ok=True)
            part.unlink(missing_ok=True)
            part.with_suffix(".small.jpg").unlink(missing_ok=True)
    return out


def _tidy(new: Path) -> None:
    limit = time.time() - KEEP
    keep = {new, new.with_suffix(".small.jpg")}
    for old in folder().iterdir():
        if old in keep:
            continue
        try:
            if old.stat().st_mtime < limit:
                old.unlink(missing_ok=True)
        except OSError:
            continue


def main(source: str, out: str) -> None:
    os.umask(0o077)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)
        try:
            context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=SCALE,
                                          java_script_enabled=False, offline=True)
            tab = context.new_page()
            tab.goto(Path(source).as_uri(), wait_until="load")
            tab.screenshot(path=out, type="jpeg", quality=int(os.environ.get("APP_JPEG_QUALITY") or 90))
        finally:
            browser.close()
    from PIL import Image
    with Image.open(out) as picture:  # what the app shows; the wall gets the large one
        picture.draft("RGB", (1920, 1080))
        picture.resize((1280, 720), Image.Resampling.LANCZOS).save(Path(out).with_suffix(".small.jpg"), quality=84)


if __name__ == "__main__":
    main(*sys.argv[1:3])
