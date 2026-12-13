"""Pairing a display from the app (#9 slice 4): only for a display module with a module-level `pair`.

`POST /api/v1/displays/{id}/pair` starts `pair(tv, on_step=...)` in a thread, under the display's lock (`tv.lock_for`),
so an engine pass waits for it. The steps are kept in memory only: after a restart there is nothing to show, and the
token files themselves are the record of a pairing (ADR 0013). The error text is the module's TvError, which never
holds a token."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from . import tv as tvmod

log = logging.getLogger(__name__)

STEPS = 3  # 1: the first Allow prompt on the display, 2: the second, 3: done


class PairError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


@dataclass
class Run:
    state: str = "running"  # running | done | failed
    step: int = 0  # 0 while it waits for the display's lock
    error: str | None = None
    thread: threading.Thread | None = field(default=None, repr=False)


_runs: dict[int, Run] = {}
_guard = threading.Lock()


def can_pair(module) -> bool:
    return callable(getattr(module, "pair", None))


def _lock_address(tv: dict, module) -> str:
    """The address the display's adapter locks on: its own `address`, which is not always the row's (the web display
    locks on `web:<id>`), so the pairing and an engine pass meet at one lock."""
    try:
        return module.Adapter(tv).address
    except Exception:  # noqa: BLE001 - a module without an adapter object, or one that cannot be built here
        return tv["address"]


def progress(tv_id: int) -> dict:
    with _guard:
        run = _runs.get(tv_id)
        if run is None:
            return {"state": "idle", "step": 0, "steps": STEPS, "error": None}
        return {"state": run.state, "step": run.step, "steps": STEPS, "error": run.error}


def start(tv: dict, module, *, run_in: Callable[[Callable[[], None]], threading.Thread] | None = None) -> dict:
    """Begins pairing in a thread and returns at once. A second start while one runs is a PairError (409)."""
    if not can_pair(module):
        raise PairError("this kind of display has no pairing", 422)
    with _guard:
        current = _runs.get(tv["id"])
        if current is not None and current.state == "running":
            raise PairError("this display is already being paired")
        run = _runs[tv["id"]] = Run()

    address = _lock_address(tv, module)

    def on_step(number: int) -> None:
        with _guard:
            run.step = min(max(int(number), run.step), STEPS)

    def work() -> None:
        try:
            with tvmod.lock_for(address):
                module.pair(tv, on_step=on_step)
            with _guard:
                run.step, run.state = STEPS, "done"
        except tvmod.TvError as error:
            with _guard:
                run.state, run.error = "failed", str(error)
        except Exception as error:  # noqa: BLE001 - the thread ends in a state the client can read
            log.exception("pairing display %s failed", tv["id"])
            with _guard:
                run.state, run.error = "failed", f"unexpected error: {type(error).__name__}"

    run.thread = threading.Thread(target=work, name=f"wandbild-pair-{tv['id']}", daemon=True)
    run.thread.start()
    return progress(tv["id"])


def reset() -> None:
    """The tests: forget every run."""
    with _guard:
        _runs.clear()
