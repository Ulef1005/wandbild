"""The reconcile loop: every check interval, bring each TV to the screen its playlist names for now.

One pass over one TV, inside its session (tv.py), in this order:

1. Read the TV. UNKNOWN: change nothing, log a failed check. Normal TV: never send, log a skip (a read
   before each step), also in an off slot. ART with a picture that is not ours: remember it as the way back (`art_before`).
2. The slot's kind decides:
   - off: switch the screen off when it shows art.
   - art-mode: select `art_before`; when there is none, keep what is shown and log a skip.
   - screen: an OFF TV is switched on and read again; when it wakes into normal TV the slot is not tried again.
     Then render the screen; a picture we already sent with the same bytes is selected, else the new one is
     uploaded, recorded (before anything else), selected, and our older pictures are deleted.
3. Read again and log one check row, also when nothing changed: the measure (#42) reads only these rows.

Only pictures in the `pictures` table are ever deleted, and never the one just selected (ADR 0001). An upload
that returns no id is a failed upload: the engine never claims an id by comparing the TV's list.
"""
import hashlib
import logging
import os
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from . import calendars, config_store, playlist, refresh, store
from .render import RenderError
from .tv import BLACK_ID, BLACK_SCREEN, Factory, Reading, TvError, TvState, implements, is_local

log = logging.getLogger(__name__)

CHECK_INTERVAL = 60  # seconds; APP_CHECK_INTERVAL
STOP_WAIT = 60  # seconds stop() waits for the step in progress
STATE_UNKNOWN = "state unknown"
NO_ART_BEFORE = "no art before"
WOKE_INTO_TV = "woke into normal TV"
NO_POWER = "not supported by this display: no power"
NOT_SUPPORTED = "not supported by this display"
BLACK = Path(__file__).with_name("black.jpg")  # a 1x1 black JPEG; a screen page stretches it over the display
BLOCKED = object()  # a TV call the guard did not start


class GuardReadFailed(TvError):
    """The read before a command failed: the command was never sent."""

Render = Callable[[dict, dict], Path]  # (the slot as playlist.showing gives it, the TV row) -> a JPEG file


MIN_INTERVAL, MAX_INTERVAL = 5, 86_400
RETRY_LIMIT = 3  # tries after a failed or wrong pass, APP_RETRY_LIMIT
RETRY_DELAY = 10  # seconds before the first try, doubled for each next one, APP_RETRY_DELAY
GIVE_UP_AFTER = 900  # seconds from the first failed try in a slot to its give-up row, APP_GIVE_UP_AFTER


def setting(name: str, default: float, low: float, high: float) -> float:
    """A number from the environment within [low, high]; anything else falls back to the default, logged."""
    raw = os.environ.get(name) or ""
    try:
        value = float(raw) if raw else default
    except ValueError:
        value = low - 1
    if not low <= value <= high:
        log.warning("%s=%r is not a number from %s to %s; using %s", name, raw, low, high, default)
        return default
    return value


def interval() -> float:
    """APP_CHECK_INTERVAL in seconds; a value that is not a number from 5 s to a day falls back to 60, logged."""
    raw = os.environ.get("APP_CHECK_INTERVAL") or ""
    try:
        value = float(raw) if raw else CHECK_INTERVAL
    except ValueError:
        value = 0
    if not MIN_INTERVAL <= value <= MAX_INTERVAL:
        log.warning("APP_CHECK_INTERVAL=%r is not a number from %s to %s s; using %s", raw, MIN_INTERVAL,
                    MAX_INTERVAL, CHECK_INTERVAL)
        return CHECK_INTERVAL
    return value


def expected(slot: dict) -> str:
    """What the check row expects on the TV: our screen's id, or art or off."""
    return {"art-mode": "art", "off": "off"}.get(slot["kind"], slot["screen"])


def sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


class Engine:
    def __init__(self, factory: Factory, render: Render, *, path: Path | None = None,
                 clock: Callable[[], datetime] | None = None, lookup=calendars.load):
        self.factory, self.render, self.path = factory, render, path
        self.clock = clock or (lambda: datetime.now(playlist.TZ))
        self.lookup = lookup
        self._stopping = threading.Event()
        self._wakeup = threading.Event()  # set by stop() and by wake(): the loop's wait ends
        self._asked: set[int] = set()  # TV ids that asked for a pass now ("Try now"), under _ask_lock
        self._ask_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._no_retry: dict[int, str] = {}  # tv id -> start of the slot that woke into normal TV
        self._pending: dict[int, dict[str, str]] = {}  # tv id -> {sha256: id}: uploads whose row is not written yet
        self.interval = interval()
        self._checked = False  # this pass's check row is written
        self._guarded = False  # this pass's skip "normal TV" is written
        self._unsupported: str | None = None  # this pass's slot asks for what the display cannot do: why
        self._gated: str | None = None  # this pass's slot is held back by the quiet hours: the sentence (#265)
        self._quiet: dict | None = None  # this pass's quiet-hours gate (#83): {reason, until} or None
        self._result: str | None = None  # this pass's check result
        limit = setting("APP_RETRY_LIMIT", RETRY_LIMIT, 0, 10)
        if not limit.is_integer():
            log.warning("APP_RETRY_LIMIT=%s is not a whole number; using %s", limit, RETRY_LIMIT)
            limit = RETRY_LIMIT
        self.retry_limit = int(limit)
        self.retry_delay = setting("APP_RETRY_DELAY", RETRY_DELAY, 1, 600)
        self.give_up_after = setting("APP_GIVE_UP_AFTER", GIVE_UP_AFTER, 60, 86_400)
        self._failing: dict[int, dict] = {}  # tv id -> {start, first, tries, next_at}: the failing run of a slot
        self._gave_up: dict[int, str] = {}  # tv id -> the slot its give-up row was written for, until it recovers
        self._seen: set[int] = set()  # TVs with a pass in this process: only their first failure reads the log

    # --- the loop -----------------------------------------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="wandbild-engine", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Ends the loop after the step in progress: an upload is finished and recorded, and no change to a TV
        (select, delete, power) is started once stop() has set its flag. Waits for that step: a TV call (bounded
        by the adapter's timeout), a render or a calendar read."""
        self._stopping.set()
        self._wakeup.set()
        if self._thread:
            self._thread.join(STOP_WAIT)
            if self._thread.is_alive():
                log.warning("engine still busy after %s s at stop; the app stops without it", STOP_WAIT)

    def wake(self, tv_id: int) -> None:
        """"Try now": the loop makes one pass for this display at once, with its failing run forgotten, so a give-up
        no longer holds it back. It never blocks and never talks to the display itself."""
        with self._ask_lock:
            self._asked.add(tv_id)
        self._wakeup.set()

    def _run(self) -> None:
        only: set[int] | None = None
        while not self._stopping.is_set():
            try:
                self.tick(self.clock()) if only is None else self.tick(self.clock(), only=only)
            except Exception:  # noqa: BLE001 - the loop outlives a failed pass (a database error, a bad row)
                log.exception("engine pass failed")
            if self._stopping.is_set():
                return
            self._wakeup.wait(self.next_wait(self.clock()))
            with self._ask_lock:  # clear and read together: a wake after this starts the next wait over
                self._wakeup.clear()
                only = set(self._asked) or None
                self._asked.clear()
            if self._stopping.is_set():
                return

    def next_wait(self, now: datetime) -> float:
        """Seconds to the next pass: the check interval, or sooner when a quick try is due. Waiting is never
        done inside a pass, so one TV's tries never hold up the others."""
        due = [state["next_at"] for state in self._failing.values() if state.get("next_at") is not None]
        if not due:
            return self.interval
        return max(1.0, min(self.interval, (min(due) - now).total_seconds()))

    def tick(self, now: datetime, only: set[int] | None = None) -> None:
        """One pass over the TVs, or over those in `only` (Try now), whose failing run is forgotten first."""
        tvs = store.tvs(self.path)
        for gone in set(self._failing) - {tv["id"] for tv in tvs}:  # a TV no longer stored plans no try
            self._failing.pop(gone)
        if only is not None:
            tvs = [tv for tv in tvs if tv["id"] in only]
            for tv in tvs:
                self._failing.pop(tv["id"], None)
                self._gave_up[tv["id"]] = ""  # not read back from the log: the old give-up no longer holds it
        for tv in tvs:
            if self._stopping.is_set():
                return
            try:  # a TV after a slow one gets the time now, so it is never sent an ended slot
                self._tick_tv(tv, max(now, self.clock()), manual=only is not None)
            except Exception:  # noqa: BLE001 - one TV's failure never stops the loop or the other TVs
                log.exception("engine pass failed for TV %s", tv["name"])

    # --- one TV -----------------------------------------------------------------------------------------

    def _tick_tv(self, tv: dict, now: datetime, manual: bool = False) -> None:
        """One pass, then recovery. A pass whose check failed or showed a wrong screen schedules a quick try
        after a back-off (APP_RETRY_DELAY, doubled each time, up to APP_RETRY_LIMIT tries), logged as a retry row;
        the loop wakes for it, so nothing waits inside a pass. When the TV has not shown the right screen
        APP_GIVE_UP_AFTER after the first failed check of the slot (read back from the log after a restart), one
        give-up row is written and the quick tries stop; the normal checks go on, so a TV that comes back is put
        right without help. A check that is ok or skipped ends the run. Normal TV is never tried again."""
        planned = self._failing.get(tv["id"])
        if planned and planned["next_at"] is not None and now >= planned["next_at"]:
            planned["next_at"] = None  # this pass is the planned try: if it raises, no due try is left behind
        result, row = self._attempt(tv, now, manual)
        fresh = tv["id"] not in self._seen  # the first pass since the engine started
        if result not in ("failed", "mismatch"):
            self._seen.add(tv["id"])
            if result in ("ok", "skipped", None):
                self._failing.pop(tv["id"], None)
                self._gave_up.pop(tv["id"], None)
            return
        unknown = row["slot"] == "unknown"  # no slot worked out: the pass's time is its start, so count one run
        start = "unknown" if unknown else store.aware(row["slot_start"]).isoformat()
        if tv["id"] not in self._gave_up:  # after a restart: a give-up row of a run that has not recovered
            self._gave_up[tv["id"]] = store.gave_up_slot(tv["id"], self.path) or ""
        if self._gave_up[tv["id"]] == start:
            return
        run = self._failing.get(tv["id"])
        if run is None or run["start"] != start:
            # After a restart the run may have begun before it: read its first failure back from the log. Within
            # one process a new run begins now (also after a pass without a playlist, which checked nothing).
            first = store.first_failure(tv["id"], row["slot"], start, self.path) if fresh else None
            run = self._failing[tv["id"]] = {"start": start, "first": first or now, "tries": 0, "next_at": None}
        self._seen.add(tv["id"])  # only once the log was read: a store error leaves the next pass reading it again
        elapsed = (now - run["first"]).total_seconds()
        if elapsed >= self.give_up_after:
            run["next_at"] = None  # first: a failed write is tried again on the next normal pass, never in a spin
            self._log(row, "give-up", "failed", reason=f"no right screen since {run['first'].isoformat()}")
            self._gave_up[tv["id"]] = start  # only once the row is written
            return
        if run["next_at"] is not None and now < run["next_at"]:
            return  # a normal pass (or another TV's quick try) before this one's: no try counted, none moved
        if run["tries"] >= self.retry_limit:
            run["next_at"] = None
            return
        run["tries"] += 1
        delay = max(1.0, min(self.retry_delay * 2 ** (run["tries"] - 1), self.give_up_after - elapsed))
        run["next_at"] = max(now, self.clock()) + timedelta(seconds=delay)  # from the pass's end: a slow TV call counts
        self._log(row, "retry", result, reason=f"try {run['tries']} of {self.retry_limit} planned in {delay:g} s")

    def _quiet_windows(self, tv: dict) -> list[str]:
        """The quiet-hours window in force for a TV: its own when it has one, else the house's (APP_QUIET_HOURS). A
        value that is not a window is ignored and logged: a bad setting never stops a TV."""
        for text in (tv.get("quiet_hours"), config_store.get("APP_QUIET_HOURS", self.path)):
            if text:
                try:
                    playlist.parse_window(text)
                except ValueError:
                    log.warning("quiet hours for %s is not a window HH:MM-HH:MM: ignored", tv.get("name", "a TV"))
                    continue
                return [text]
        return []

    def _attempt(self, tv: dict, now: datetime, manual: bool = False) -> tuple[str | None, dict]:
        """One pass; returns its check result (None when no check row was written) and its row. A `manual` pass
        (Try now) is never held back by quiet hours."""
        self._result = None
        self._quiet = None
        body = tv["playlist"]
        row = {"tv_id": tv["id"], "slot": "unknown", "slot_start": now, "day_type": "unknown"}
        if not body:
            if tv.get("hold") or tv.get("hold_until"):  # no plan to hold a screen in: nothing is left to show later
                store.clear_hold(tv["id"], self.path, tv.get("hold"), tv.get("hold_until"))
            return None, row
        held = False
        self._checked = False
        self._unsupported = None
        self._gated = None
        self._guarded = False  # this pass's skip "normal TV" is written
        try:  # every pass ends in a check row, also when the playlist, the TV, the renderer or the store fails
            slot = playlist.showing(body, now, self.lookup(now))
            slot, ended = playlist.effective(slot, tv, now, body)  # a hold puts its screen in the plan's place
            held = bool(tv.get("hold")) and not ended
            if not held:  # a hold shows its screen as it is; otherwise the refresh rate names the period (#293)
                hours = refresh.effective(tv.get("refresh"), config_store.get(refresh.SETTING, self.path))
                if (period := refresh.period(now, hours)):
                    slot = {**slot, "period": period}
            if ended:
                store.clear_hold(tv["id"], self.path, tv.get("hold"), tv.get("hold_until"))
                tv["hold"] = tv["hold_until"] = None
            self._quiet = playlist.gate(slot["kind"], now, self._quiet_windows(tv), None, manual)
            row.update(slot=slot["slot"], slot_start=slot["start"], day_type=slot["day_type"],
                       screen_expected=expected(slot))
            adapter = self.factory(tv)
            with adapter.session():
                if implements(adapter, "push"):
                    self._pass(adapter, tv, slot, row, adapter.read())
                else:  # a pull display: no adapter command is ever sent; the screen fetches what is prepared
                    self._prepare(tv, slot, row)
                if not self._stopping.is_set():
                    self._check(adapter, tv, row)
        except Exception as error:  # noqa: BLE001 - logged as a failed check; the next pass tries again
            if self._checked:  # the check row is written; only closing the connection failed
                log.warning("TV %s: closing the session failed: %s", tv["name"], error)
                return self._result, row
            if not isinstance(error, TvError):
                log.exception("engine pass failed for TV %s", tv["name"])
            if held and isinstance(error, RenderError):  # a hold that cannot be drawn is dropped: the plan shows next
                store.clear_hold(tv["id"], self.path, tv.get("hold"), tv.get("hold_until"))
            self._log(row, "check", "failed", reason=f"{type(error).__name__}: {error}"[:200])
        return self._result, row

    def _send(self, adapter, row: dict, method, *args):
        """A TV call that changes something: not started once stop() was called, and only after a fresh read
        shows the TV is not running normal TV (logged once a pass as a skip "normal TV") and not unknown. The
        stop flag is tested before and after that read; a stop in the instant between the last test and the call
        still lets that one call go out, and stop() waits for it.
        Returns the call's result, or BLOCKED. Raises GuardReadFailed when the read fails (the command was not
        sent), or the command's own TvError."""
        if self._stopping.is_set():
            return BLOCKED
        try:
            reading = adapter.read()
        except TvError as error:  # the guard's read, not the command, failed
            raise GuardReadFailed(f"read before {getattr(method, '__name__', 'a command')}: {error}") from error
        if reading.state is TvState.TV:
            if not self._guarded:
                self._guarded = True
                self._log(row, "skip", "skipped", tv_state=reading.state.value, reason=store.NORMAL_TV)
            return BLOCKED
        if reading.state is TvState.UNKNOWN or self._stopping.is_set():  # stop() may have come during the read
            return BLOCKED
        return method(*args)

    def _is_ours(self, tv_id: int, content_id: str | None) -> bool:
        return bool(content_id) and (content_id in self._pending.get(tv_id, {}).values()
                                     or store.screen_of(tv_id, content_id, self.path) is not None)

    def _learn_art(self, tv: dict, reading: Reading) -> None:
        """ART with a picture that is not ours: the family's art, the way back for an Art Mode slot."""
        if reading.state is TvState.ART and reading.content_id and reading.content_id != tv["art_before"] \
                and not self._is_ours(tv["id"], reading.content_id):
            store.set_art_before(tv["id"], reading.content_id, self.path)
            tv["art_before"] = reading.content_id

    def _pass(self, adapter, tv: dict, slot: dict, row: dict, reading: Reading) -> None:
        if reading.state is TvState.UNKNOWN:
            return
        self._learn_art(tv, reading)
        if reading.state is TvState.TV:  # also in an off slot: someone is watching, the screen stays on
            self._guarded = True
            self._log(row, "skip", "skipped", tv_state=reading.state.value, reason=store.NORMAL_TV)
            return
        kind = slot["kind"]
        if kind == "off":
            if not implements(adapter, "power"):  # nothing to switch: the check is skipped, never a failure
                self._unsupported = NO_POWER
                return
            if reading.state is TvState.ART and self._send(adapter, row, adapter.screen_off) is not BLOCKED:
                self._log(row, "power", "ok", reason="screen off")
            return
        if self._quiet:  # quiet hours: nothing is sent, the check is skipped (no retry, no give-up)
            self._gated = self._quiet["reason"]
            return
        if self._no_retry.get(tv["id"]) == slot["start"]:
            return
        if reading.state is TvState.OFF:
            if not implements(adapter, "power"):
                self._unsupported = NO_POWER
                return
            if self._send(adapter, row, adapter.screen_on) is BLOCKED:
                return
            self._log(row, "power", "ok", reason="screen on")
            reading = adapter.read()
            if reading.state is TvState.TV:
                self._no_retry[tv["id"]] = slot["start"]  # one entry per TV: a later slot replaces it
                self._guarded = True  # this skip names normal TV already
                self._log(row, "skip", "skipped", tv_state=reading.state.value, reason=WOKE_INTO_TV)
                return
            if reading.state is not TvState.ART:
                return
            self._learn_art(tv, reading)  # the art it woke into is the family's
        if kind == "art-mode":
            self._art(adapter, tv, row, reading)
        else:
            self._screen(adapter, tv, slot, row, reading)

    def _prepare(self, tv: dict, slot: dict, row: dict) -> None:
        """A pull display (#52): the picture its screen fetches is the newest successful select row. Off slot: one
        black picture. Art Mode slot: the last picture stays and the check is skipped. A screen slot: render and
        record the picture, and write a select row only when it changes; the current and the previous picture are
        kept, older rows are marked deleted."""
        if slot["kind"] == "art-mode":
            self._unsupported = NOT_SUPPORTED
            return
        if self._stopping.is_set():
            return
        if slot["kind"] == "off":
            content_id = self._black(tv, slot)
        else:
            if self._quiet:  # quiet hours: no render, no new picture, the check is skipped
                self._gated = self._quiet["reason"]
                return
            file = self.render(slot, tv)
            if self._stopping.is_set():  # the render can take long: no write after stop()
                return
            digest = sha256(file)
            content_id = store.picture_by_hash(tv["id"], digest, self.path)
            if content_id is None:
                content_id = f"web-{digest[:16]}"
                store.record_picture(tv["id"], content_id, slot["screen"], slot["slot"], slot["start"], digest,
                                     str(file), self.clock().isoformat(), self.path)
        if store.selected(tv["id"], 1, self.path) != [content_id]:
            self._log(row, "select", "ok", tv_content_id=content_id)
        keep = store.selected(tv["id"], 2, self.path)
        old = [other for other in store.own_ids(tv["id"], self.path) if other not in keep]
        if old:
            store.mark_deleted(tv["id"], old, self.clock().isoformat(), self.path)

    def _black(self, tv: dict, slot: dict) -> str:
        folder = store.state_dir() / "pictures"
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / "black.jpg"
        if not file.is_file():
            part = file.with_suffix(".part")
            shutil.copyfile(BLACK, part)
            part.replace(file)  # whole or not there at all
        if store.screen_of(tv["id"], BLACK_ID, self.path) is None or BLACK_ID not in store.own_ids(tv["id"], self.path):
            store.record_picture(tv["id"], BLACK_ID, BLACK_SCREEN, slot["slot"], slot["start"], sha256(file), str(file),
                                 self.clock().isoformat(), self.path)
        return BLACK_ID

    def _art(self, adapter, tv: dict, row: dict, reading: Reading) -> None:
        back = tv["art_before"]
        if not back:
            self._log(row, "skip", "skipped", reason=NO_ART_BEFORE)
        elif reading.content_id != back and self._send(adapter, row, adapter.select, back) is not BLOCKED:
            self._log(row, "select", "ok", tv_content_id=back)

    def _screen(self, adapter, tv: dict, slot: dict, row: dict, reading: Reading) -> None:
        if self._stopping.is_set():
            return
        file = self.render(slot, tv)
        digest = sha256(file)
        content_id = store.picture_by_hash(tv["id"], digest, self.path)
        pending = self._pending.setdefault(tv["id"], {})
        if content_id is None and digest in pending:  # uploaded, but its row could not be written: write it now
            store.record_picture(tv["id"], pending[digest], slot["screen"], slot["slot"], slot["start"], digest,
                                 str(file), self.clock().isoformat(), self.path)
            content_id = pending.pop(digest)
        if content_id is None:
            content_id = self._send(adapter, row, adapter.upload, file.read_bytes())
            if content_id is BLOCKED:
                return
            if not content_id:
                self._log(row, "upload", "failed", reason="the TV gave no content id")
                return
            pending[digest] = content_id  # until its row is written: never taken for art, never uploaded twice
            while len(pending) > 20:  # an old screen's bytes that will not come again
                pending.pop(next(iter(pending)))
            store.record_picture(tv["id"], content_id, slot["screen"], slot["slot"], slot["start"], digest,
                                 str(file), self.clock().isoformat(), self.path)  # the proof the id is ours
            del pending[digest]
            self._log(row, "upload", "ok", tv_content_id=content_id)
            if self._stopping.is_set():
                return
        if reading.content_id != content_id:
            if self._send(adapter, row, adapter.select, content_id) is BLOCKED:
                return
            self._log(row, "select", "ok", tv_content_id=content_id)
        older = [old for old in store.own_ids(tv["id"], self.path) if old != content_id and not is_local(old)]  # local ids never existed on a TV
        for old in older:
            try:
                if self._send(adapter, row, adapter.delete, old) is BLOCKED:
                    return
            except GuardReadFailed:
                raise
            except TvError as error:  # e.g. the TV no longer has it: logged; the check still runs (recovery follows)
                self._log(row, "delete", "failed", tv_content_id=old, reason=f"{type(error).__name__}: {error}"[:200])
                continue
            store.mark_deleted(tv["id"], [old], self.clock().isoformat(), self.path)
            self._log(row, "delete", "ok", tv_content_id=old)

    def _check(self, adapter, tv: dict, row: dict) -> None:
        if self._gated:  # quiet hours: nothing was sent and nothing is read; the screen is the last one known (#265)
            self._log(row, "check", "skipped", tv_screen=store.last_screen(row["tv_id"], self.path) or "unknown",
                      reason=self._gated)
            self._checked = True
            return
        if self._unsupported:  # the slot asks for what this display cannot do: skipped, no retry, no give-up
            self._log(row, "check", "skipped", tv_screen="unknown", reason=self._unsupported)
            self._checked = True
            return
        try:
            reading = adapter.read()
        except TvError as error:
            self._log(row, "check", "failed", reason=f"{type(error).__name__}: {error}"[:200])
            self._checked = True
            return
        if reading.state is TvState.UNKNOWN:
            self._log(row, "check", "failed", tv_state=reading.state.value, tv_screen="unknown",
                      reason=STATE_UNKNOWN)
            self._checked = True
            return
        screen = {TvState.OFF: "off", TvState.TV: "tv"}.get(reading.state) \
            or store.screen_of(tv["id"], reading.content_id, self.path) \
            or ("unknown" if self._is_ours(tv["id"], reading.content_id) else "art")  # ours without a row
        if reading.state is TvState.TV:  # the family's choice, never a wrong screen: recovery leaves it
            result, reason = "skipped", store.NORMAL_TV
            if not self._guarded:  # normal TV came on during the pass: the measure counts the skip row
                self._guarded = True
                self._log(row, "skip", "skipped", tv_state=reading.state.value, reason=store.NORMAL_TV)
        else:
            result, reason = ("ok" if screen == row["screen_expected"] else "mismatch"), None
        self._log(row, "check", result, tv_state=reading.state.value, tv_content_id=reading.content_id,
                  tv_screen=screen, reason=reason)
        self._checked = True

    def _log(self, row: dict, action: str, result: str, **fields) -> None:
        if action == "check":
            self._result = result
        store.log(self.path, **row, at=self.clock(), action=action, result=result, **fields)
