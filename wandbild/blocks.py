"""Blocks: the approved TV blocks of design/components (CO14, CO15, CO18, CO21 to CO24), filled from
plug-in data.

Each block reads one part of one plug-in's data and returns one `<section class="block ...">`, using only the classes
of design/components/components.css and blocks.css. `render` wraps every block the same way (CO21):

- data older than twice its plug-in's interval gets the time it is from, `Stand HH:MM`;
- no data at all, or a key missing from the data, keeps the block's place and shows one calm line; a missing key is
  logged, and the notice reports a plug-in whose data is old or was never fetched;
- a part that is empty on purpose (no birthday, a free day) is a normal calm state, not an error.

Pictures come from the vault by word through the `picture` callable the composer hands in, with the vault
place of the block's picture frame: a card names the cuts it suits (w the weather frame 380 x 286, s the wide strip
552 x 196, j the joke frame 362 x 446, f the full screen; poster-cards). The tomorrow frame (380 x 446) and the side
frame (252 x 446) are upright and take the joke cut, the nearest upright one. A block whose word has no fitting card
shows the word in the empty frame (`.nopic`).
"""
from __future__ import annotations

import html
import itertools
import sqlite3
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Callable

from . import framing

log = logging.getLogger(__name__)
WALLS = ("early", "day", "afternoon", "evening", "night")  # the wall colours of design/components/components.css
DAYS = ("today", "tomorrow")
WORD = re.compile(r"[a-z][a-z-]{0,29}")  # a vault word, as in vault-words.json
# The blocks a template's cell may name: whether each is wide, and its parameters (kind, required).
SPECS: dict[str, dict] = {
    "weather": {"wide": True, "params": {}},
    "timetable": {"wide": False, "params": {"child": ("child", True), "day": ("day", False)}},
    "tomorrow": {"wide": True, "params": {}},
    "birthday": {"wide": False, "params": {"day": ("day", False)}},
    "bin": {"wide": False, "params": {"day": ("day", False)}},
    "joke": {"wide": True, "params": {}},
    "today": {"wide": True, "params": {}},
    "picture": {"wide": True, "params": {"word": ("word", False)}},
    "plain": {"wide": False, "params": {"plugin": ("plugin", True)}},  # a config plug-in's values as lines (#25)
}
WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
SHORT = {name[:2]: name for name in WEEKDAYS}
MONTHS = ("Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
          "Dezember")
WEATHER_WORDS = (("schnee", "snow"), ("regen", "rain"), ("gewitter", "storm"), ("hagel", "hail"), ("nebel", "fog"),
                 ("wind", "wind"), ("sonn", "sun"), ("heiter", "sun"), ("klar", "sun"), ("wolk", "clouds"), ("wölk", "clouds"), ("bedeckt", "clouds"))
TOMORROW_LINES = 5  # more entries end in "und N weitere" (CO22)
TODAY_LINES = 5  # lines under the weather, "und N weitere" included (CO26)
ART_HEIGHT, ART_WIDTH, ART_FRAME = 430, 820, 16  # CO27: the picture is 430 high, or narrower than 820 when very wide
DENSE = 6  # a timetable with more lessons stands closer (CO21)
LONG_JOKE = 90  # characters; a longer joke uses the smaller type (CO14)
TIME = re.compile(r"^(\d{1,2}:\d{2})\s+(.+)$")
Picture = Callable[[str, str, str], str]  # (word, block id, vault place) -> <img class="pic"> or <div class="nopic">
Art = Callable[[str, str, str], "dict | None"]  # (word, block id, vault place) -> the picked card (vault.pick) or None


@dataclass
class Part:
    """One plug-in's data as a block sees it: None when it was never fetched."""
    data: dict | None
    fetched_at: datetime | None = None
    old: bool = False
    title: str = ""  # the plug-in's own name, the heading of a plain block
    too_old: bool = False  # older than PLAIN_GONE x its old_after: a plain block leaves it out


PLAIN_GONE = 3  # a plain block shows data up to this many times its plug-in's old_after (with "Stand"), then "Keine aktuellen Daten"
PLUGIN_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")  # a plug-in id: the slug of its name (configured.slug)
PLAIN_READ = 200  # lines read from the data at most
PLAIN_LINES = 7  # lines in a plain block; more end in "und N weitere" (as the tomorrow block)


def e(value) -> str:
    return "" if value is None else html.escape(str(value), quote=True)


def _cap(text: str) -> str:
    """The first letter upper case, the rest as it is ("Leichter Regen", not "Leichter regen")."""
    return text[:1].upper() + text[1:]


def _section(classes: str, body: str, style: str = "") -> str:
    return f'<section class="{f"block {classes}".strip()}"{f" style={chr(34)}{style}{chr(34)}" if style else ""}>{body}</section>'


# The design's person colours (--wb-person-*, design/tokens): a stored hex that matches one is drawn with its token,
# any other `#rrggbb` as that hex (#333). A name that does not look like a hex is ignored.
PERSON_TOKENS = {"#7a3b57": "plum", "#b52b78": "raspberry", "#a040a8": "magenta", "#5f3da8": "violet",
                 "#1d66b5": "blue", "#00788f": "turquoise", "#1f5c70": "teal", "#4a7a1c": "leaf",
                 "#8a6200": "mustard", "#6b4428": "brown", "#6e6862": "stone"}
HEX = re.compile(r"#[0-9a-fA-F]{6}")


def person_background(colour) -> str:
    """The inline style that colours a child's card with the person's stored colour; "" for none (the card keeps the
    alternation of `plan` and `plan two`)."""
    if not isinstance(colour, str) or not HEX.fullmatch(colour):
        return ""
    token = PERSON_TOKENS.get(colour.lower())
    return f"background:var(--wb-person-{token})" if token else f"background:{colour}"


def _none(classes: str, title: str, line: str, style: str = "") -> str:
    return _section(f"none {classes}".strip(), f"<h3>{e(title)}</h3><b class=\"big\">{e(line)}</b>", style)


def _long_date(day: date) -> str:
    return f"{WEEKDAYS[day.weekday()]}, {day.day}. {MONTHS[day.month - 1]}"


def weather_word(condition: str) -> str | None:
    lower = condition.lower()
    return next((word for key, word in WEATHER_WORDS if key in lower), None)


def _frame(picture, word: str, block_id: str, label: str, empty: bool = True) -> str:
    """The block's picture, or when no card fits: the design's empty frame with the German label (CO21) where the
    design has one (the weather and side frames), else no frame at all (tomorrow, joke)."""
    markup = picture(word, block_id) if word else '<div class="nopic"></div>'
    if not markup.startswith('<div class="nopic"'):
        return markup
    return f'<div class="nopic">{e(label)}</div>' if empty else ""


def _degrees(value) -> str:
    return f"{value:g}°".replace("-", "−")


# --- the blocks: (data, params, day, picture, block id) -> markup; KeyError/TypeError means the data lacks a part ---

def weather(data, params, day, picture, block_id):
    days = data["forecast"][:3]
    if not days:
        return _none("wide three", "Wetter", "Keine Vorhersage")
    figures = []
    for n, entry in enumerate(days):
        name = SHORT.get(str(entry["d"])[:2], "" if entry["d"] is None else str(entry["d"]))
        rain = float(entry.get("p") or 0)
        wet = "trocken" if rain == 0 else f"{rain:g} mm".replace(".", ",")
        word = weather_word(str(entry["c"] or "")) or ""
        label = _cap(str(entry["c"] or ""))
        figures.append(f"<figure>{_frame(picture, word, f'{block_id}/{n}', label)}<figcaption><b style=\"font-weight:800\">{e(name)}"
                       f"</b><p>{e(_degrees(entry['lo']))} bis {e(_degrees(entry['hi']))}</p><p class=\"row\"><span>"
                       f"{e(label)}</span><span>{e(wet)}</span></p></figcaption></figure>")
    return _section("wide three", "".join(figures))


def timetable(data, params, day, picture, block_id):
    when = params.get("day", "today")
    child = params["child"]
    classes = "plan two" if child % 2 else "plan"
    plans = data[f"timetable_{when}"]
    colours = params.get("colours") or {}
    if child >= len(plans):
        names = [entry.get("name") for entry in data.get("school_end", []) if isinstance(entry, dict)]
        name = names[child] if child < len(names) else "Stundenplan"
        return _none(classes, name, "Schulfrei", person_background(colours.get(str(name).casefold())))
    plan = plans[child]
    style = person_background(colours.get(str(plan["name"]).casefold()))
    if not plan["lessons"]:  # the push lists every child, one without school with no lessons
        return _none(classes, plan["name"], "Schulfrei", style)
    lessons, period = [], 1
    for lesson in plan["lessons"]:  # the hallway push: {n: subject, t: "8:00" or "", s: "" | "x" off | "c" changed}
        mark = {"x": ("off", "<em>entfällt</em>"), "c": ("new", "<em>anders</em>")}.get(lesson.get("s"), ("", ""))
        time_ = lesson.get("t") or f"{period}."
        lessons.append(f'<li class="{mark[0]}"><time>{e(time_)}</time><span>{e(lesson["n"])}</span>{mark[1]}</li>')
        period += 1
    if len(lessons) > DENSE:
        classes += " dense"
    until = f"<span>aus um <b>{e(plan['until'])}</b></span>" if plan.get("until") else ""
    gear = [str(g) for g in plan.get("gear") or [] if g]
    bring = f'<p class="bring">{e(", ".join(gear))}</p>' if gear else ""
    return _section(classes, f"<header><h3>{e(plan['name'])}</h3>{until}</header><ul>{''.join(lessons)}</ul>{bring}", style)


def tomorrow(data, params, day, picture, block_id):
    following = day + timedelta(days=1)
    forecast = data.get("forecast") or []
    word = weather_word(str(forecast[1].get("c") or "")) if len(forecast) > 1 and isinstance(forecast[1], dict) else None
    head = (f"{_frame(picture, word or '', block_id, '', empty=False)}<header><b class=\"big\">Morgen</b>"
            f"<span>{e(_long_date(following))}</span></header>")
    entries = [str(entry) for entry in data["family_tomorrow"] if entry]
    if not entries:
        return _section("wide tomorrow none", f"{head}<b class=\"big\">frei</b>")
    return _section("wide tomorrow", f"{head}<ul>{_entries(entries, TOMORROW_LINES, TOMORROW_LINES)}</ul>")


def _entries(entries: list[str], shown: int, keep: int) -> str:
    """The entries as CO22 lists them: "HH:MM text" splits into time and text; past `shown`, `keep` entries and
    "und N weitere"."""
    if len(entries) > shown:
        entries, more = entries[:keep], len(entries) - keep
    else:
        more = 0
    lines = []
    for entry in entries:
        match = TIME.match(entry)
        at, text = (match.group(1), match.group(2)) if match else ("", entry)
        lines.append(f"<li><time>{e(at)}</time><span>{e(text)}</span></li>")
    if more:
        lines.append(f"<li><time></time><span>und {more} weitere</span></li>")
    return "".join(lines)


def today(data, params, day, picture, block_id):
    weather_now = data["weather"]
    condition = str(weather_now.get("cond") or "")
    extra = weather_now.get("rain") or _cap(condition)
    line = f"{_degrees(weather_now['lo'])} bis {_degrees(weather_now['hi'])}" + (f", {extra}" if extra else "")
    head = (f"{_frame(picture, weather_word(condition) or '', block_id, _cap(condition))}<header><b class=\"big\">Heute"
            f"</b><span>{e(_long_date(day))}</span></header><p class=\"wx\">{e(line)}</p>")
    entries = [str(entry) for entry in data["family_today"] if entry]
    if not entries:
        return _section("wide today", f"{head}<p class=\"free\">frei</p>")
    return _section("wide today", f"{head}<ul>{_entries(entries, TODAY_LINES, TODAY_LINES - 1)}</ul>")


def artwork(data, params, day, art, block_id):
    """CO27: one vault poster by word, never cropped, in the shadow box, with its museum label."""
    word = params.get("word") or weather_word(str((data.get("weather") or {}).get("cond") or "")) or ""
    card = art(word, block_id) if word else None
    if not card:
        return _section("wide picture", '<div class="nopic">Kein Bild</div>')
    framed = card.get("framing")
    mat = framing.mat_px(framed, ART_FRAME // 2)  # the frame's border: the design's 8 px, or the card's mat
    border = f";border:{mat}px solid {framing.colour(framed)}" if framed else ""
    room = 2 * max(0, mat - ART_FRAME // 2)  # a wide mat takes its width from the picture, the block keeps its size
    area_w, area_h = max(ART_WIDTH - room, 100), max(ART_HEIGHT - room, 100)
    top, right, bottom, left = framing.trim_for(card)
    if framed and framed["mode"] == "fill":  # the whole area, the picture cropped to it
        width, height = area_w, area_h
        place = framing.cover(card, width, height)
        full_w, full_h, at_left, at_top = place["full_w"], place["full_h"], place["left"], place["top"]
    else:  # the whole picture (or its zoom window), never cropped further
        ratio = card["w"] * (1 - left - right) / (card["h"] * (1 - top - bottom))
        height = round(min(area_h, area_w / ratio))
        width = round(height * ratio)
        full_w, full_h = width / (1 - left - right), height / (1 - top - bottom)
        at_left, at_top = -left * full_w, -top * full_h
    box = (f'<div class="box" style="width:{width + 2 * mat}px;height:{height + 2 * mat}px{border}"><img src="{e(card["uri"])}"'
           f' alt="" data-sha256="{e(card["sha256"])}" style="width:{full_w:.1f}px;height:{full_h:.1f}px;'
           f'left:{at_left + 0:.1f}px;top:{at_top + 0:.1f}px"></div>')  # + 0: never "-0.0"
    what = ", ".join(part for part in (f"<i>{e(card['title'])}</i>" if card.get("title") else "", e(card.get("year")),
                                       e(card.get("technique"))) if part)
    credit = card.get("credit") if isinstance(card.get("credit"), str) and card["credit"].strip() else ""  # #301: the stored line, as it is
    label = ((f"<p><b>{e(card['artist'])}</b></p>" if card.get("artist") else "") + (f"<p>{what}</p>" if what else "")
             + (f'<p class="cr">{e(credit.strip())}</p>' if credit else ""))
    return _section("wide picture", box + (f'<div class="museum">{label}</div>' if label else ""))


def _side(title, big, line, act, word, picture, block_id):
    return _section("side", f"{_frame(picture, word, block_id, title)}<h3>{e(title)}</h3><b class=\"big\">{e(big)}</b>"
                            f"<p>{e(line)}</p><p class=\"act\">{e(act)}</p>")


def birthday(data, params, day, picture, block_id):
    when = params.get("day", "tomorrow")
    who = data["birthday_tomorrow" if when == "tomorrow" else "birthday"]
    if not who:
        return _none("side", "Geburtstag", "keiner")
    return _side("Geburtstag", who, f"hat {'morgen' if when == 'tomorrow' else 'heute'} Geburtstag", "Anrufen",
                 "birthday", picture, block_id)


def bin_(data, params, day, picture, block_id):
    when = params.get("day", "tomorrow")
    what = data["garbage_tomorrow" if when == "tomorrow" else "garbage"]
    if not what:
        return _none("side", "Müll", "nichts")
    return _side("Müll", what, f"wird {'morgen' if when == 'tomorrow' else 'heute'} geholt",
                 "Heute raus" if when == "tomorrow" else "Gleich raus", "", picture, block_id)


def plain(data, params, day, picture, block_id, title=""):
    """A config plug-in's values as `key: value` lines (the gallery's `_lines`, shared), under the plug-in's name."""
    from . import gallery  # the one place that turns plug-in data into lines
    lines = list(itertools.islice(gallery._walk(data, raw=True), PLAIN_READ))  # never the whole tree of a large answer
    if not lines:
        return _none("", title or params["plugin"], "keine Werte")
    shown = lines if len(lines) <= PLAIN_LINES else [*lines[:PLAIN_LINES - 1], f"und {len(lines) - PLAIN_LINES + 1} weitere"]
    return _section("", f"<h3>{e(title or params['plugin'])}</h3><ul>{''.join(f'<li>{e(line)}</li>' for line in shown)}</ul>")


def joke(data, params, day, picture, block_id):
    setup, punch = data["joke"]["setup"], data["joke"]["punch"]
    if not setup:
        return _none("wide joke", "Witz des Tages", "keiner")
    classes = "wide joke long" if len(setup) + len(punch) > LONG_JOKE else "wide joke"
    return _section(classes, f"{_frame(picture, '', block_id, '', empty=False)}<h3>Witz des Tages</h3><p>{e(setup)}</p><p>{e(punch)}</p>")


# their "today", "tomorrow" and first forecast day are the data's own day
DAY_BOUND = {"weather", "timetable", "tomorrow", "birthday", "bin", "today", "joke"}  # the joke is the day's
DAY_BOUND_PLUGINS = {"birthdays"}  # plug-ins whose data says "today" and "tomorrow" too: any block showing them (a plain one) hides it under another day
# block -> (plug-in it reads, title for the calm state, the classes of its calm state, the function, vault place)
BLOCKS = {
    "weather": ("hallway", "Wetter", "wide three", weather, "w"),
    "timetable": ("hallway", "Stundenplan", "plan", timetable, None),
    "tomorrow": ("hallway", "Morgen", "wide tomorrow", tomorrow, "j"),
    "birthday": ("hallway", "Geburtstag", "side", birthday, "j"),
    "bin": ("hallway", "Müll", "side", bin_, "j"),
    "joke": ("hallway", "Witz des Tages", "wide joke", joke, "j"),
    "today": ("hallway", "Heute", "wide today", today, "j"),
    "picture": ("hallway", "Bild", "wide picture", artwork, "f"),  # the full cut: an artwork is never cropped
    "plain": (None, "", "", plain, None),  # the plug-in is the entry's own `plugin`
}
assert set(BLOCKS) == set(SPECS), "BLOCKS and SPECS name different blocks"


def problem(kind: str, value) -> str | None:
    """Why `value` is not a valid parameter of that kind, or None."""
    if kind == "child":
        return None if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 3 \
            else "must be a child's number, 0 to 3"
    if kind == "day":
        return None if value in DAYS else f"must be one of {', '.join(DAYS)}"
    if kind == "word":
        return None if isinstance(value, str) and WORD.fullmatch(value) else "must be one lower-case word"
    if kind == "plugin":
        return None if isinstance(value, str) and PLUGIN_ID.fullmatch(value) else "must be a plug-in's id (lower-case letters, digits and hyphens)"
    return f"has an unknown kind {kind}"


def plugin_of(entry: dict) -> str:
    """The plug-in whose data a block reads: the entry's own `plugin` for a plain block, else the block's fixed one."""
    return entry["plugin"] if entry["block"] == "plain" else BLOCKS[entry["block"]][0]


def render(entry: dict, part: Part, day: date, picture: Picture, block_id: str, art: Art | None = None,
           colours: dict | None = None) -> str:
    """One block of a layout, wrapped for old data and no data (CO21). Never raises for missing data."""
    name = entry["block"]
    _, title, classes, make, place = BLOCKS[name]
    plugin = plugin_of(entry)
    if name == "plain":
        title = part.title or plugin
        if isinstance(part.data, dict) and part.too_old:
            return _none(classes, title, "Keine aktuellen Daten")
    params = {key: value for key, value in entry.items() if key not in ("block", "at")}
    if name == "timetable":
        classes = "plan two" if params.get("child", 0) % 2 else "plan"
        params["colours"] = colours or {}  # child name (casefolded) -> stored colour, from People (#333)
    if not isinstance(part.data, dict):
        return _none(classes, title, "Keine Daten")
    if (name in DAY_BOUND or plugin in DAY_BOUND_PLUGINS) and part.fetched_at is not None and part.fetched_at.date() != day:
        # the data says "today" and "tomorrow" of the day it was written: under another day's date it would lie
        return _none(classes, title, "Keine aktuellen Daten")
    try:
        if name == "picture":
            markup = make(part.data, params, day, lambda word, at: (art(word, at, place) if art else None), block_id)
        elif name == "plain":
            markup = make(part.data, params, day, picture, block_id, part.title)
        else:
            markup = make(part.data, params, day, lambda word, at: picture(word, at, place), block_id)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, RecursionError, sqlite3.Error) as error:
        log.warning("block %s: the %s data lacks a part: %s: %s", name, plugin, type(error).__name__, error)
        return _none(classes, title, "Keine Daten")
    if part.old and part.fetched_at is not None:
        stamp = f"{part.fetched_at.hour}:{part.fetched_at.minute:02d}"
        markup = markup[:-len("</section>")] + f'<p class="asof">Stand {e(stamp)}</p></section>'
    return markup
