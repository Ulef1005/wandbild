"""What is still to set up (#10): seven steps worked out from what exists, with no table of its own.

Each step is `{id, title, done, detail}`. `detail` says what is open in a few words, never a value. The steps: plug-ins
configured, Home Assistant tested, the AI provider tested, a display ready, a person, a picture card, and day types
with a plan (calendars fresh and a live display whose plan the app accepts).
"""
from __future__ import annotations

import logging
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import connections, displays, store

log = logging.getLogger(__name__)


def _count(sql: str, path: Path | None) -> int:
    with closing(store.connect(path)) as connection:
        return connection.execute(sql).fetchone()[0]


def _tested(result: dict | None) -> tuple[bool, str | None]:
    if not isinstance(result, dict):
        return False, "not tested yet"
    if result.get("ok") is True:
        return True, None
    error = result.get("error")
    kind = error if isinstance(error, str) and error.isalnum() and len(error) <= 30 else "unknown"
    return False, f"the last test failed: {kind}"


def _display_ready(tv: dict, used: set[int]) -> bool:
    """A push display is ready once it is paired; a pull display once its display caller was used."""
    known = displays.known().get(tv.get("adapter") or "")
    if known is not None and known.manifest.capabilities.delivery == "pull":
        return tv["id"] in used
    try:
        paired = getattr(displays.factory(tv), "paired", None)
        return bool(paired()) if callable(paired) else False
    except Exception as error:  # noqa: BLE001 - one display that cannot be read does not break the list
        log.warning("display %s not read: %s", tv.get("id"), type(error).__name__)
        return False


def _plan_ok(tv: dict) -> bool:
    if not tv.get("playlist"):
        return False
    try:
        store.check_playlist(tv["playlist"])
        return True
    except (ValueError, KeyError, TypeError):
        return False


def steps(runner, now: datetime, path: Path | None = None) -> list[dict]:
    plugins = runner.plugins if runner is not None else {}
    stopped = sorted(name for name, plugin in plugins.items() if not _configured(plugin))
    ha_done, ha_detail = _tested(connections.last_result(path))
    ai_done, ai_detail = _tested(connections.ai_status(path)["last_test"])
    tvs = store.tvs(path)
    with closing(store.connect(path)) as connection:
        used = {row[0] for row in connection.execute(
            "SELECT tv_id FROM callers WHERE role='display' AND last_used_at IS NOT NULL")}
    cards = _count("SELECT COUNT(*) FROM vault_cards WHERE retired_at IS NULL", path)
    ready = [tv for tv in tvs if _display_ready(tv, used)]
    planned = [tv for tv in tvs if _plan_ok(tv)]
    calendars = plugins.get("calendars")
    fresh = False
    if calendars is not None and runner is not None:
        try:
            entry = runner.status_of(calendars, now)
            fresh = entry["configured"] and entry["fetched_at"] is not None and not entry["old"] \
                and not any(part.get("old") for part in entry["failing"] if isinstance(part, dict))
        except Exception as error:  # noqa: BLE001
            log.warning("calendars status not read: %s", type(error).__name__)
    day_open = ("no calendar was read lately" if not fresh else
                "no display has a plan the app accepts" if not planned else None)
    return [
        {"id": "plugins", "title": "Data sources are set up", "done": not stopped,
         "detail": f"waiting for settings: {', '.join(stopped)}" if stopped else None},
        {"id": "home-assistant", "title": "Home Assistant answers", "done": ha_done, "detail": ha_detail},
        {"id": "ai", "title": "The AI provider answers", "done": ai_done, "detail": ai_detail},
        {"id": "display", "title": "A display is ready", "done": bool(ready),
         "detail": None if ready else "no display" if not tvs else "no display is paired or in use yet"},
        {"id": "people", "title": "At least one person", "done": _count("SELECT COUNT(*) FROM people", path) > 0,
         "detail": "no person yet" if not _count("SELECT COUNT(*) FROM people", path) else None},
        {"id": "pictures", "title": "At least one picture card",
         "done": cards > 0, "detail": None if cards else "no picture card yet"},
        {"id": "day-types", "title": "Day types and a plan", "done": day_open is None, "detail": day_open},
    ]


def _configured(plugin) -> bool:
    try:
        return plugin.configured()
    except Exception as error:  # noqa: BLE001
        log.warning("configured() failed: %s", type(error).__name__)
        return False


def overview(runner, now: datetime, path: Path | None = None) -> dict:
    found = steps(runner, now, path)
    return {"steps": found, "done": sum(step["done"] for step in found), "total": len(found)}
