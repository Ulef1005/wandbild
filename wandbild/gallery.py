"""The plug-in gallery (#88): one page with a card for every plug-in folder, built from its invented sample.

Each GET reads the folders again, so a changed manifest or sample shows at once. A plug-in that
loaded keeps its imported code until a restart; one whose import failed is imported again on the next GET. It is a token-only developer page. It never goes through `compose`, so no vault picture and no fetched data can reach it. A folder that does not load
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


def _label(prefix: str, raw: bool) -> str:
    """The key as a screen prints it (`raw`): every _ a space, the first letter a capital, all else as it is."""
    text = prefix.replace("_", " ") if raw else prefix
    return text[:1].upper() + text[1:] if raw else text


def _walk(value, prefix: str = "", raw: bool = False):
    """The lines of `_lines`, one at a time, so a caller that needs a few reads no more."""
    if isinstance(value, dict):
        if not value:
            if prefix:
                yield f"{_label(prefix, raw)}: {{}}"
            return
        for key, item in value.items():
            yield from _walk(item, f"{prefix}.{key}" if prefix else str(key), raw)
    elif isinstance(value, list):
        if not value:
            yield f"{_label(prefix, raw)}: []"
        for index, item in enumerate(value):
            yield from _walk(item, f"{prefix}[{index}]", raw)
    elif raw:
        yield f"{_label(prefix, raw)}: {'–' if value is None else value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
    else:
        yield f"{prefix}: {json.dumps(value, ensure_ascii=False)}"


def _lines(value, prefix: str = "", raw: bool = False) -> list[str]:
    """The sample as plain `path: value` lines, nested keys joined with dots and list items by index. `raw` (the plain
    block of a screen) prints a text without quotes, a missing value as a dash and each key as `_label` words it."""
    return list(_walk(value, prefix, raw))


def cards(folder: Path | None = None, package: str | None = None) -> list[Card]:
    """One card per plug-in folder not starting with `_`, by name. Give `folder` and `package` together, or neither.
    A folder the runner would refuse is a red card: one that does not load, has no `__init__.py`, or reads a
    plug-in no folder holds."""
    if (folder is None) != (package is None):
        raise TypeError("give folder and package together, or neither")
    if folder is None:
        folder, package = Path(plugins.__file__).parent, plugins.__name__
    try:
        entries = sorted(path for path in folder.iterdir() if not path.name.startswith(("_", ".")))
    except OSError:  # the plug-ins folder went away or cannot be read: an empty gallery, not a failed page
        return []
    names = {path.name for path in entries if _safe((path / "__init__.py").is_file)}  # what the runner sees
    found = []
    for path in entries:
        try:
            if not path.is_dir():
                continue
            if all(child.name == "__pycache__" or child.name.startswith(".") for child in path.iterdir()):
                continue  # empty, or only a cache and hidden files left of a removed plug-in: not a plug-in
            try:
                (path / "__init__.py").stat()  # a folder that cannot be searched raises here, with its own reason
            except FileNotFoundError:
                raise ValueError("no __init__.py, so the runner never sees this folder") from None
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
            found.append(Card(path.name, error=_reason(error, folder)))
    return found


def _safe(check) -> bool:
    """A path check that is False when the path cannot be read (used for the names a plug-in may read; an
    unreadable folder gets its own red card in the loop)."""
    try:
        return check()
    except OSError:
        return False


def _reason(error: BaseException, folder: Path) -> str:
    """The error's type and text, with the plug-ins folder and the app's own folder cut, so no host path shows."""
    try:
        text = f"{type(error).__name__}: {error}"
    except Exception:  # noqa: BLE001 - an exception whose text cannot be made
        return type(error).__name__
    for root, short in ((folder.resolve(), "plugins"), (folder, "plugins"),
                        (Path(__file__).resolve().parent.parent, "wandbild-app")):
        if root.is_absolute():
            text = text.replace(str(root), short)
    return text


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
