"""The plug-in gallery (#88): one page with a card for every plug-in folder, built from its invented sample.

Each GET loads the folders again (an author sees a change without a restart); it is a token-only
developer page. It never goes through `compose`, so no vault picture and no fetched data can reach it. A folder that does not load
shows as a red card with the reason, so a broken plug-in is seen instead of hidden; `build` returns those names too,
and the test that runs `build` on the real folders fails on any of them.
"""
from __future__ import annotations

import html
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import plugins

MAX_LINES = 60  # a sample longer than this is cut, with a line saying how many were left out


@dataclass
class Card:
    name: str
    sizes: list[str] = field(default_factory=list)
    hosts: list[str] = field(default_factory=list)
    reads: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    error: str = ""


def _lines(value, prefix: str = "") -> list[str]:
    """The sample as plain `path: value` lines, nested keys joined with dots and list items by index."""
    if isinstance(value, dict):
        if not value:
            return [f"{prefix}: {{}}"] if prefix else []
        return [line for key, item in value.items() for line in _lines(item, f"{prefix}.{key}" if prefix else str(key))]
    if isinstance(value, list):
        if not value:
            return [f"{prefix}: []"]
        return [line for index, item in enumerate(value) for line in _lines(item, f"{prefix}[{index}]")]
    return [f"{prefix}: {json.dumps(value, ensure_ascii=False)}"]


def cards(folder: Path | None = None, package: str | None = None) -> list[Card]:
    """One card per plug-in folder not starting with `_`, by name. Give `folder` and `package` together, or neither.
    A folder the runner would refuse is a red card: one that does not load, has no `__init__.py`, or reads a
    plug-in no folder holds."""
    if (folder is None) != (package is None):
        raise TypeError("give folder and package together, or neither")
    folder, package = folder or Path(plugins.__file__).parent, package or plugins.__name__
    folders = sorted(path for path in folder.iterdir() if path.is_dir() and not path.name.startswith(("_", ".")))
    names = {path.name for path in folders}
    found = []
    for path in folders:
        try:
            if not (path / "__init__.py").is_file():
                raise ValueError("no __init__.py, so the runner never sees this folder")
            plugin = plugins.load(path, package)
            checked = plugin.manifest
            unknown = [name for name in checked.reads if name not in names]
            if unknown:
                raise ValueError(f"reads {', '.join(unknown)}, which no plug-in folder holds; the runner leaves it out")
            lines = _lines(plugin.sample())
            if len(lines) > MAX_LINES:
                lines = [*lines[:MAX_LINES], f"… {len(lines) - MAX_LINES} more lines"]
            found.append(Card(path.name, list(checked.sizes), list(checked.hosts), list(checked.reads), lines))
        except (Exception, SystemExit) as error:  # noqa: BLE001 - as discover: one broken plug-in never ends the page
            reason = f"{type(error).__name__}: {error}".replace(str(folder), "plugins")  # no host path on the page
            found.append(Card(path.name, error=reason))
    return found


def _list(label: str, items: list[str]) -> str:
    shown = ", ".join(html.escape(item) for item in items) if items else "none"
    return f"<p><b>{label}:</b> {shown}</p>"


def page(found: list[Card]) -> str:
    """The gallery as one HTML page; every value is escaped."""
    parts = []
    for card in found:
        if card.error:
            parts.append(f'<section class="card broken"><h2>{html.escape(card.name)}</h2>'
                         f"<p>Does not load: {html.escape(card.error)}</p></section>")
            continue
        sizes = "".join(f'<span class="size">{html.escape(size)}</span>' for size in card.sizes)
        sample = html.escape("\n".join(card.lines))
        parts.append(f'<section class="card"><h2>{html.escape(card.name)}</h2><p>{sizes}</p>'
                     f'{_list("Hosts", card.hosts)}{_list("Reads", card.reads)}<pre>{sample}</pre></section>')
    broken = sum(1 for card in found if card.error)
    summary = f"{len(found)} plug-ins" + (f", {broken} broken" if broken else "")
    return ("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Wandbild plug-in gallery</title>"
            "<style>body{font-family:system-ui,sans-serif;margin:2rem;background:#fafafa;color:#111}"
            ".card{background:#fff;border:1px solid #ccc;border-radius:6px;padding:1rem;margin:0 0 1rem}"
            ".broken{border-color:#b00020;background:#fdecee}.size{border:1px solid #888;border-radius:3px;"
            "padding:0 .4rem;margin-right:.3rem;font-size:.85rem}pre{white-space:pre-wrap;font-size:.85rem}</style>"
            f"</head><body><h1>Plug-in gallery</h1><p>{summary}. Sample data only, invented.</p>"
            + "".join(parts) + "</body></html>").encode("utf-8", "backslashreplace").decode("utf-8")  # a lone
    # surrogate in a sample (valid JSON) would otherwise fail the whole response when it is encoded


def build(folder: Path | None = None, package: str | None = None) -> tuple[str, list[str]]:
    """The page and the names of the plug-ins that did not load."""
    found = cards(folder, package)
    return page(found), [card.name for card in found if card.error]
