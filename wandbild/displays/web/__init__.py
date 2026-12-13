"""The web screen (ADR 0013, #52): a display that pulls. Wandbild prepares the current picture (the engine, for a pull
display) and the screen's browser fetches it; this adapter only reads what the screen last said it holds.

A screen checks in each time it fetches the picture (`check_in`, from the picture route): the id it holds, in memory
only. No check-in for two refresh intervals reads as UNKNOWN, as does a screen that holds an id the store does not
know; the black picture reads as OFF, any other picture of ours as ART with its id. It implements `_read` only: no
power, no push (the capability check in tests/test_displays.py requires exactly that).
"""
from __future__ import annotations

import threading
import time

from wandbild import store
from wandbild.tv import BLACK_ID, Reading, Tv, TvState

REFRESH = 30  # seconds between a screen's fetches; per-display settings wait for #60
STALE_AFTER = 2 * REFRESH  # no check-in for this long: the screen is gone, state unknown

clock = time.monotonic  # a test replaces it
_seen: dict[int, tuple[float, str | None]] = {}  # tv id -> (when, the content id the screen holds)
_guard = threading.Lock()


def check_in(tv_id: int, content_id: str | None) -> None:
    """The screen fetched the picture and holds `content_id` (None: it holds nothing yet)."""
    with _guard:
        _seen[int(tv_id)] = (clock(), str(content_id)[:200] if content_id else None)


def forget(tv_id: int | None = None) -> None:
    with _guard:
        _seen.pop(tv_id, None) if tv_id is not None else _seen.clear()


class Adapter(Tv):
    def __init__(self, tv: dict):
        super().__init__(f"web:{tv['id']}")  # its own lock, whatever the row's address says
        self.tv_id = tv["id"]

    def _read(self) -> Reading:
        with _guard:
            seen = _seen.get(self.tv_id)
        if seen is None or clock() - seen[0] > STALE_AFTER or not seen[1]:
            return Reading(TvState.UNKNOWN)
        if seen[1] == BLACK_ID:
            return Reading(TvState.OFF) if store.screen_of(self.tv_id, BLACK_ID) else Reading(TvState.UNKNOWN)
        if store.screen_of(self.tv_id, seen[1]) is None:
            return Reading(TvState.UNKNOWN)
        return Reading(TvState.ART, seen[1])
