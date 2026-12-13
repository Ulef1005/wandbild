"""Pairing a display from the app (#9 slice 4): only for a display module with a module-level `pair`.

`POST /api/v1/displays/{id}/pair` starts `pair(tv, on_step=...)` in a thread, under the display's lock (`tv.lock_for`),
so an engine pass waits for it. The steps are kept in memory only: after a restart there is nothing to show, and the
token files themselves are the record of a pairing (ADR 0013). The error text is the module's TvError, which never
holds a token."""
from __future__ import annotations

import logging
import threading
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
    adapter = getattr(module, "Adapter", None)
    try:
        address = adapter(tv).address if adapter else tv.get("address")
    except Exception as error:  # noqa: BLE001 - never guess a lock: a pairing that does not meet the engine's is unsafe
        raise PairError(f"the display's adapter cannot be built ({type(error).__name__})", 503) from None
    if not isinstance(address, str) or not address:
        raise PairError("the display has no address to lock on", 503)
    return address


def progress(tv_id: int) -> dict:
    with _guard:
        run = _runs.get(tv_id)
        if run is None:
            return {"state": "idle", "step": 0, "steps": STEPS, "error": None}
        return {"state": run.state, "step": run.step, "steps": STEPS, "error": run.error}


def start(tv: dict, module) -> dict:
    """Begins pairing in a thread and returns at once. A second start while one runs is a PairError (409)."""
    if not can_pair(module):
        raise PairError("this kind of display has no pairing", 422)
    address = _lock_address(tv, module)  # before the run exists: a refusal leaves nothing "running"
    with _guard:
        current = _runs.get(tv["id"])
        if current is not None and current.state == "running":
            raise PairError("this display is already being paired")
        run = _runs[tv["id"]] = Run()

    def on_step(number: int) -> None:
        with _guard:
            run.step = min(max(int(number), run.step), STEPS)

    def work() -> None:
        try:
            with tvmod.lock_for(address):
                module.pair(tv, on_step=on_step)
            with _guard:
                run.step, run.state = STEPS, "done"
            log.info("pairing display %s: done", tv["id"])
        except tvmod.TvError as error:
            log.info("pairing display %s: failed: %s", tv["id"], error)
            with _guard:
                run.state, run.error = "failed", str(error)
        except Exception as error:  # noqa: BLE001 - the thread ends in a state the client can read
            log.error("pairing display %s failed: %s", tv["id"], type(error).__name__)  # the text may hold a token
            with _guard:
                run.state, run.error = "failed", f"unexpected error: {type(error).__name__}"

    run.thread = threading.Thread(target=work, name=f"wandbild-pair-{tv['id']}", daemon=True)
    try:
        run.thread.start()
    except RuntimeError as error:  # no thread to be had: never a run stuck at "running"
        with _guard:
            run.state, run.error = "failed", f"could not start: {type(error).__name__}"
    return progress(tv["id"])


def forget(tv_id: int) -> None:
    """A retired or restored display starts clean: a finished run's state is dropped (a running one stays, and its
    thread ends on its own within the module's own time limits)."""
    with _guard:
        run = _runs.get(tv_id)
        if run is not None and run.state != "running":
            del _runs[tv_id]


def reset() -> None:
    """The tests: forget every run."""
    with _guard:
        _runs.clear()
