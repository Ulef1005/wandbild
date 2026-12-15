"""The something-wrong notice: one Telegram message when a TV or a plug-in has a problem, one when it is fixed.

`problems(now)` reads the store and the plug-in runner; `Notifier` sends what is new or gone and keeps what it sent in
APP_STATE/notices.json, so a restart sends nothing twice. It runs in its own thread in the app's lifespan, also when
the engine does not run (a stopped engine is itself a problem), and only when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
are set. Messages are plain text without emojis.
"""
from __future__ import annotations

import json
import logging
import re
import os
import tempfile
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from . import config_store, playlist, store

NO_ANSWER = timedelta(minutes=15)
NO_CHECKS = timedelta(minutes=15)
MISMATCH = timedelta(minutes=10)
EVERY = 60  # seconds between passes
SEND_TIMEOUT = 10
ERROR_KIND = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,59}")  # a type name, never free text
log = logging.getLogger(__name__)


def _when(at: datetime | None, now: datetime) -> str:
    if at is None:
        return "an unknown time"
    local = at.astimezone(playlist.TZ)
    if local.date() == now.astimezone(playlist.TZ).date():
        return local.strftime("%H:%M")
    return local.strftime("%d.%m. %H:%M")


def _at(value: str | None) -> datetime | None:
    try:
        return store.aware(value) if value else None
    except (TypeError, ValueError):
        return None


TV_SIDE = ("TvError", "GuardReadFailed")  # reasons of a check the TV did not answer; any other failure is Wandbild's


def _since(value) -> datetime | None:
    return _at(value) if isinstance(value, str) else value


def problems(now: datetime, runner=None, path: Path | None = None, started: datetime | None = None,
             check_every: float = 60, tvs: bool = True,
             unread: set[str] | None = None) -> dict[str, tuple[str, str, str]]:
    """Every current problem: key -> (what is wrong, since when, its kind). One key per TV (`tv:<id>`), whose text
    names its worst problem; a new message goes out only when the kind changes (a give-up in the next slot, a
    mismatch with the next slot's screen or a date at midnight is the same problem, not a new one). `started` is
    when this process began: for 15 minutes or three check intervals after it nothing is said about missing checks,
    and no answer and a mismatch count only from then, so a restart sends no false alarm. `check_every` is the engine's interval: no
    checks for 15 minutes or three intervals, whichever is longer, means the engine is not checking; the other TV
    problems wait at least two intervals. `tvs` is false when this process runs no engine (APP_ENGINE unset).
    A key that could not be read this pass goes into `unread` (`plugin:*` for all plug-ins): it is neither a
    problem nor fixed."""
    unread = set() if unread is None else unread
    found: dict[str, tuple[str, str]] = {}
    no_checks = max(NO_CHECKS.total_seconds(), 3 * check_every)
    no_answer = max(NO_ANSWER, timedelta(seconds=2 * check_every))
    mismatch_for = max(MISMATCH, timedelta(seconds=2 * check_every))
    settled = started is None or (now - started).total_seconds() >= no_checks
    for tv in (store.tv_names(path) if tvs else []):
        try:
            tv_id, name = tv["id"], tv["name"]
            key = f"tv:{tv_id}"
            status = store.tv_status(tv_id, now, no_checks, path)
            if status["checked_at"] is None:
                if started is not None and settled:
                    found[key] = (f"{name}: Wandbild has never checked the TV", _when(started, now), "never")
                continue
            if status["stale"]:
                if settled:
                    found[key] = (f"{name}: Wandbild has not checked the TV", _when(_at(status["checked_at"]), now),
                                  "not-checking")
                continue  # without checks, nothing else about this TV is current
            if status["result"] in ("ok", "skipped"):
                continue
            gave_up = store.gave_up_slot(tv_id, path)
            if gave_up is not None:  # the recovery stopped its quick tries: said at once, since the run's first failure
                slot = _at(gave_up) if gave_up != "unknown" else None
                what = f"the screen planned from {_when(slot, now)}" if slot else "its planned screen"
                found[key] = (f"{name}: Wandbild gave up bringing the TV to {what}",
                              _when(store.give_up_since(tv_id, path), now), "gave-up")
                continue
            if status["result"] == "failed":
                reason = status["reason"] or ""
                if status["shown"] == "unknown":  # a silent TV and an unpaired one read the same (tv_frame)
                    text, since, kind = (f"{name}: Wandbild cannot read the TV (it does not answer, or is not paired)",
                                         _at(status["since"]), "unreadable")
                elif reason and not reason.startswith(TV_SIDE):
                    kind = reason.split(":", 1)[0]
                    kind = kind if ERROR_KIND.fullmatch(kind) else "an error"
                    text, since = f"{name}: Wandbild cannot check the TV ({kind})", _at(status["since"])
                    kind = f"cannot-check:{kind}"
                else:
                    text, kind = f"{name}: the TV does not answer", "no-answer"
                    since = _at(status["last_answer"]) or store.first_check(tv_id, path)
                if since is not None and started is not None:
                    since = max(since, started)  # time the app was down is not counted, for every kind
                if since is not None and now - since >= no_answer:
                    found[key] = (text, _when(since, now), kind)
                continue
            mismatch = store.mismatch_since(tv_id, path)
            if mismatch is not None and started is not None:
                mismatch = max(mismatch, started)  # time the app was down was not seen
            if mismatch is not None and now - mismatch >= mismatch_for:
                expected = status["screen_expected"] or "the planned screen"
                found[key] = (f"{name}: the TV does not show {expected}", _when(mismatch, now), "mismatch")
        except Exception as error:  # one TV's fault never silences the others (as in the engine)
            log.warning("notice: TV %s not checked: %s", tv.get("id"), type(error).__name__)
            unread.add(f"tv:{tv.get('id')}")
    try:
        entries = (runner.status(now) if runner else None) or []
    except Exception as error:
        log.warning("notice: plug-in status not read: %s", type(error).__name__)
        unread.add("plugin:*")
        entries = []
    for entry in entries:
        try:
            if entry["configured"] and entry["old"] and entry.get("idle"):  # on demand and no plan uses it now: not asked, so not fixed either
                unread.add(f"plugin:{entry['name']}:old")
            if entry["configured"] and entry["old"] and not entry.get("idle"):
                # a malformed entry raises: unread, never fixed
                text = f"plug-in {entry['name']}: its data is old"
                error = (entry.get("last_error") or "").split(":", 1)[0]
                if ERROR_KIND.fullmatch(error):  # the error's kind only: its text may name a URL or a path
                    text += f" ({error})"
                fetched = _at(entry.get("fetched_at"))
                found[f"plugin:{entry['name']}:old"] = (text, _when(fetched, now), "old")
            if entry["configured"]:  # also while the whole plug-in is old: its key must not look fixed
                for part in entry.get("failing") or ():  # one calendar of several (#11): the others still answer
                    if not part["old"]:
                        continue
                    text = f"plug-in {entry['name']}: {part['name']} does not answer"
                    if ERROR_KIND.fullmatch(part.get("error") or ""):
                        text += f" ({part['error']})"
                    found[f"plugin:{entry['name']}:{part['name']}:old"] = (
                        text, _when(_at(part.get("fetched_at")), now), "old")
        except Exception as error:
            log.warning("notice: a plug-in entry not read: %s", type(error).__name__)
            unread.add(f"plugin:{entry.get('name') if isinstance(entry, dict) else '*'}:old")
    return found


def fixed(key: str, now: datetime, path: Path | None = None, started: datetime | None = None) -> bool:
    """Whether a problem no longer listed is really over: for a TV only once its newest check is ok or skipped and
    was made since this process started (a TV that went silent after a mismatch is not fixed, and a check from
    before a restart proves nothing), or the TV is gone."""
    if not key.startswith("tv:"):
        return True
    try:
        tv_id = int(key.split(":")[1])
    except (IndexError, ValueError):
        return True
    if tv_id not in {tv["id"] for tv in store.tv_names(path)}:
        return True
    status = store.tv_status(tv_id, now, float("inf"), path)
    checked = _at(status["checked_at"])
    if started is not None and (checked is None or checked < started):
        return False
    if status["result"] == "skipped" and store.is_quiet(status["reason"]):
        return False  # nothing was read while the quiet hours held the slot back: that proves nothing (#265)
    return status["result"] in ("ok", "skipped")


def state_file() -> Path:
    return store.state_dir() / "notices.json"


class Notifier:
    def __init__(self, sender: Callable[[str], None], state: Path | None = None, *, runner=None,
                 clock: Callable[[], datetime] | None = None, path: Path | None = None,
                 check_every: Callable[[], float] | None = None, tvs: bool = True,
                 started: datetime | None = None):
        self.sender = sender
        self.state = state or state_file()
        self.runner = runner
        self.clock = clock or (lambda: datetime.now().astimezone())
        self.path = path
        self.check_every = check_every or (lambda: 60)
        self.tvs = tvs
        self.started = started or self.clock()
        self._memory: dict | None = None  # what was sent, kept also when the file cannot be written
        self._last_failure: str | None = None
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def _sent(self) -> dict:
        if self._memory is not None:
            return self._memory
        try:
            sent = json.loads(self.state.read_text(encoding="utf-8"))
        except FileNotFoundError:
            sent = {}
        except (ValueError, OSError) as error:
            log.warning("notices.json cannot be read, starting afresh: %s", error)
            sent = {}
        self._memory = {k: v for k, v in sent.items() if isinstance(v, dict)} if isinstance(sent, dict) else {}
        return self._memory

    def _save(self, sent: dict) -> None:
        try:
            self.state.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=self.state.parent, prefix=self.state.name + ".", suffix=".tmp")
        except OSError as error:
            log.warning("notices.json not saved, kept in memory: %s", type(error).__name__)
            return
        try:
            file = os.fdopen(fd, "w", encoding="utf-8")
        except OSError as error:
            os.close(fd)
            Path(temp).unlink(missing_ok=True)
            log.warning("notices.json not saved, kept in memory: %s", type(error).__name__)
            return
        try:
            os.fchmod(fd, 0o600)
            with file:
                json.dump(sent, file)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.state)
        except OSError as error:  # kept in memory: this process sends nothing twice
            Path(temp).unlink(missing_ok=True)
            log.warning("notices.json not saved, kept in memory: %s", type(error).__name__)

    def _send(self, text: str) -> bool:
        try:
            self.sender(text)
        except Exception as error:  # noqa: BLE001 - tried again next pass
            kind = type(error).__name__ + (f" {error}" if isinstance(error, RuntimeError) else "")
            if kind != self._last_failure:  # one warning per kind of failure, not one a minute
                log.warning("notice not sent, tried again each pass: %s", kind)
            self._last_failure = kind
            return False
        self._last_failure = None
        return True

    def tick(self) -> None:
        now = self.clock()
        unread: set[str] = set()
        current = problems(now, self.runner, self.path, self.started, self.check_every(), self.tvs, unread)
        sent = self._sent()
        for key, (text, since, kind) in current.items():
            if self._stopping.is_set():
                return
            known = sent.get(key, {})
            if known.get("kind", known.get("text")) in (kind, text):  # the same problem (older files keep text)
                continue
            if self._send(f"Wandbild: {text}, since {since}."):
                sent[key] = {"text": text, "since": since, "kind": kind, "sent_at": now.isoformat()}
                self._save(sent)  # after each send: a stop between two sends repeats neither
        for key in [key for key in sent if key not in current]:
            if self._stopping.is_set():
                return
            if key in unread or (key.startswith("plugin:") and "plugin:*" in unread):
                continue  # not read this pass: not known to be over
            try:
                over = fixed(key, now, self.path, self.started)
            except Exception as error:
                log.warning("notice: %s not checked for fixed: %s", key, type(error).__name__)
                continue
            if not over:
                continue  # gone from the list but not over: kept, so neither "fixed" nor a repeat is sent
            if self._send(f"Wandbild, fixed: {sent[key].get('text', key)}."):
                del sent[key]
                self._save(sent)

    def start(self, every: float = EVERY) -> None:
        """The first pass waits one interval, so the engine checks first after a restart."""
        if self._thread and self._thread.is_alive():
            return

        def run():
            while not self._stopping.wait(every):
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 - the notice outlives a failed pass
                    log.exception("notice pass failed")
        self._stopping.clear()
        thread = threading.Thread(target=run, name="wandbild-notice", daemon=True)
        thread.start()
        self._thread = thread

    def stop(self, wait: float = SEND_TIMEOUT + 2) -> None:
        self._stopping.set()
        if self._thread:
            self._thread.join(wait)


def telegram_sender(token: str, chat_id: str, opener=None) -> Callable[[str], None]:
    """Sends one plain-text message through the Bot API. Errors name no URL and no token."""
    open_url = opener or urllib.request.build_opener().open
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    def send(text: str) -> None:
        try:
            body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
            request = urllib.request.Request(url, data=body, method="POST")
            with open_url(request, timeout=SEND_TIMEOUT) as response:
                answer = json.loads(response.read(65536) or b"{}")
        except Exception as error:  # noqa: BLE001 - re-raised without the URL, which holds the token
            code = getattr(error, "code", None)
            raise RuntimeError(f"Telegram send failed: {type(error).__name__}{f' {code}' if code else ''}") from None
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            raise RuntimeError("Telegram answered not ok")
    return send


def from_env(runner=None) -> Notifier | None:
    """TV problems only with APP_ENGINE=1, plug-in problems only with APP_PLUGINS=1: what this process runs."""
    token, chat = config_store.get("TELEGRAM_BOT_TOKEN"), config_store.get("TELEGRAM_CHAT_ID")
    if not (token and chat):
        return None
    from . import engine
    every = engine.interval()  # read once: a bad value warns once, not every pass
    return Notifier(telegram_sender(token, chat), runner=runner if os.environ.get("APP_PLUGINS") == "1" else None,
                    check_every=lambda: every, tvs=os.environ.get("APP_ENGINE") == "1")
