"""Plug-ins for data APIs (wandbild-private#35, wandbild-private ADR 0003): one folder per source under wandbild/plugins/.

A plug-in folder holds `__init__.py` and `sample.json` (invented data, never real family data). `__init__.py` defines:

- `INTERVAL`: seconds between fetches; its data counts as old after twice that.
- `SETTINGS`: env name -> default, handed to `fetch`.
- `SECRETS`: env names only; when one is unset the plug-in is not configured and never fetched.
- `REQUIRED` (optional): setting names that must be set too, or the plug-in is not configured.
- `configured()` (optional): asked after SECRETS and REQUIRED, for a plug-in whose env names come from the plan
  (calendars, wandbild-private#109); it reads them from the environment itself.
- `fetch(settings, now)`: returns the data (a dict), or `(data, as_of)` when the data has its own time.
- `TIMEOUT` (optional): seconds a fetch may take before it counts as hanging (default 60).

The runner fetches each plug-in in a thread of its own, so a failing or hanging plug-in never stops the others. A
failure keeps the last good data (store.plugin_data); a fetch still running is not started again. Error and busy
state live in memory; whether data is old is worked out from the store, so it holds across a restart.
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import pkgutil
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType

from .. import store

log = logging.getLogger(__name__)

TIMEOUT = 60  # seconds, a plug-in's default
CHECK = 60  # seconds between the runner's looks at what is due


@dataclass
class Plugin:
    name: str
    module: ModuleType
    interval: timedelta
    settings: dict[str, str]
    secrets: tuple[str, ...]
    required: tuple[str, ...]
    timeout: float
    folder: Path

    def configured(self) -> bool:
        values = self.values()
        if not all(values.get(name) for name in self.secrets + self.required):
            return False
        own = getattr(self.module, "configured", None)  # a plug-in whose env names come from the plan (wandbild-private#109)
        return bool(own()) if callable(own) else True

    def values(self) -> dict[str, str]:
        values = {name: os.environ.get(name) or default for name, default in self.settings.items()}
        values.update({name: os.environ.get(name, "") for name in self.required if name not in values})
        values.update({name: os.environ.get(name, "") for name in self.secrets})
        return values

    def sample(self) -> dict:
        return json.loads((self.folder / "sample.json").read_text(encoding="utf-8"))


def _names(module: ModuleType, attribute: str) -> tuple[str, ...]:
    names = getattr(module, attribute, ())
    if isinstance(names, str) or not all(isinstance(name, str) for name in names):
        raise ValueError(f"{attribute} must be a list of env names, not one string")
    return tuple(names)


def _load(name: str, module: ModuleType) -> Plugin:
    interval = getattr(module, "INTERVAL", None)
    if not isinstance(interval, (int, float)) or isinstance(interval, bool) or interval <= 0:
        raise ValueError("INTERVAL must be a number of seconds above 0")
    if not callable(getattr(module, "fetch", None)):
        raise ValueError("no fetch(settings, now)")
    folder = Path(module.__file__).parent
    if not (folder / "sample.json").is_file():
        raise ValueError("no sample.json")
    if not isinstance(json.loads((folder / "sample.json").read_text(encoding="utf-8")), dict):
        raise ValueError("sample.json is not an object")
    settings = dict(getattr(module, "SETTINGS", {}))
    if not all(isinstance(key, str) and isinstance(value, str) for key, value in settings.items()):
        raise ValueError("SETTINGS must map env names to default strings")
    secrets, required = _names(module, "SECRETS"), _names(module, "REQUIRED")
    timeout = getattr(module, "TIMEOUT", TIMEOUT)
    return Plugin(name, module, timedelta(seconds=interval), settings, secrets, required, float(timeout), folder)


def discover(folder: Path | None = None, package: str = __name__) -> list[Plugin]:
    """Every plug-in folder, by name. One that does not load is logged and left out; the others load."""
    folder = folder or Path(__file__).parent
    found = []
    for info in sorted(pkgutil.iter_modules([str(folder)]), key=lambda info: info.name):
        if not info.ispkg or info.name.startswith("_"):
            continue
        try:
            found.append(_load(info.name, importlib.import_module(f"{package}.{info.name}")))
        except (Exception, SystemExit) as error:  # noqa: BLE001 - one broken plug-in never stops the others
            log.warning("plug-in %s not loaded: %s: %s", info.name, type(error).__name__, error)
    return found


@dataclass
class _State:
    busy_since: datetime | None = None
    last_try: datetime | None = None
    last_error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class Runner:
    def __init__(self, plugins: list[Plugin], *, path: Path | None = None, clock=None):
        self.plugins = {plugin.name: plugin for plugin in plugins}
        self.path = path
        self.clock = clock or (lambda: datetime.now().astimezone())
        self._state = {name: _State() for name in self.plugins}
        self._stopping = threading.Event()
        self._saving = threading.Lock()
        self._run = 0  # a fetch saves only for the run it was started in
        self._thread: threading.Thread | None = None

    # --- the loop ---------------------------------------------------------------------------------------

    def start(self, every: float = CHECK) -> None:
        def run():
            while not self._stopping.is_set():
                try:
                    self.tick(self.clock())
                except Exception:  # noqa: BLE001 - the loop outlives a failed look
                    log.exception("plug-in runner pass failed")
                self._stopping.wait(every)
        with self._saving:
            self._stopping.clear()
        thread = threading.Thread(target=run, name="wandbild-plugins", daemon=True)
        thread.start()  # raises before self._thread is set, so stop() never joins a thread that never started
        self._thread = thread

    def stop(self, wait: float = 5) -> None:
        """Ends the loop; fetches still running are left to finish in their own threads (they save nothing late
        once stopped)."""
        with self._saving:
            self._stopping.set()
            self._run += 1
        if self._thread:
            self._thread.join(wait)

    def tick(self, now: datetime) -> list[threading.Thread]:
        """Starts a fetch for every configured plug-in that is due and not busy; returns the started threads."""
        started = []
        for name, plugin in self.plugins.items():
            state = self._state[name]
            if not plugin.configured():
                continue
            with state.lock:
                if state.busy_since is not None:  # a thread cannot be ended: a hanging fetch is not started again
                    if (now - state.busy_since).total_seconds() > plugin.timeout:
                        state.last_error = f"no answer within {plugin.timeout:g} s"
                    continue
                if state.last_try is not None and now - state.last_try < plugin.interval:
                    continue
                state.busy_since = state.last_try = now
            thread = threading.Thread(target=self._fetch, args=(plugin, state, now, self._run), name=f"wandbild-plugin-{name}",
                                      daemon=True)
            try:
                thread.start()
            except Exception as failure:  # noqa: BLE001 - no thread now: not busy, tried again next interval
                with state.lock:
                    state.busy_since = None
                    state.last_error = f"not started: {type(failure).__name__}: {failure}"[:200]
                log.warning("plug-in %s: fetch not started: %s", name, failure)
                continue
            started.append(thread)
        return started

    def _fetch(self, plugin: Plugin, state: _State, now: datetime, run: int = 0) -> None:
        error = "fetch ended without an answer"  # kept when a BaseException (sys.exit in a plug-in) ends the thread
        try:
            error = self._fetch_once(plugin, now, run)
        finally:
            with state.lock:
                state.busy_since = None
                state.last_error = error

    def _fetch_once(self, plugin: Plugin, now: datetime, run: int) -> str | None:
        try:
            result = plugin.module.fetch(plugin.values(), now)
            data, as_of = result if isinstance(result, tuple) else (result, now)
            if not isinstance(data, dict):
                raise TypeError(f"fetch returned {type(data).__name__}, not a dict")
            with self._saving:  # stop() takes this lock too: once it returns, nothing of this run is saved
                if self._stopping.is_set() or run != self._run:
                    error = "stopped before saving"
                else:
                    store.save_plugin(plugin.name, data, as_of, self.path)
                    error = None
        except Exception as failure:  # noqa: BLE001 - the last good data stays
            error = f"{type(failure).__name__}: {failure}"[:200]
            log.warning("plug-in %s: fetch failed, last good data kept: %s", plugin.name, error)
        return error

    # --- what is there ----------------------------------------------------------------------------------

    def data(self, name: str, source: str = "live") -> dict | None:
        """A plug-in's sample data, or its last good data with its time; None for an unknown name."""
        plugin = self.plugins.get(name)
        if plugin is None:
            return None
        if source == "sample":
            return {"name": name, "source": "sample", "data": plugin.sample(), "fetched_at": None, "old": False}
        row = store.plugin(name, self.path)
        entry = self.status_of(plugin, self.clock(), row)
        return {"name": name, "source": "live", "data": row[0] if row else None,
                "fetched_at": entry["fetched_at"], "old": entry["old"]}

    def status_of(self, plugin: Plugin, now: datetime, row=False) -> dict:
        row = store.plugin(plugin.name, self.path) if row is False else row  # data() passes the row it read
        fetched_at = row[1] if row else None
        state = self._state[plugin.name]
        with state.lock:
            busy, error = state.busy_since, state.last_error
        return {"name": plugin.name, "configured": plugin.configured(),
                "fetched_at": fetched_at.isoformat() if fetched_at else None,
                "old": fetched_at is None or now - fetched_at > 2 * plugin.interval,
                "busy_since": busy.isoformat() if busy else None, "last_error": error,
                "failing": _failing(row[0] if row else None, now, 2 * plugin.interval)}

    def status(self, now: datetime) -> list[dict]:
        """One entry per plug-in: {name, configured, fetched_at, old, busy_since, last_error, failing} (wandbild-private#37 reads
        it)."""
        return [self.status_of(plugin, now) for plugin in self.plugins.values()]


def _failing(data, now: datetime, old_after: timedelta) -> list[dict]:
    """The parts of a plug-in's data whose last read failed (the row's `failing` names, with `sources` giving each
    one's own fetched_at, wandbild-private#109): [{name, fetched_at, error, old}], old once that part is older than twice the
    interval. A row without them, or in another shape, has none."""
    if not isinstance(data, dict) or not isinstance(data.get("failing"), list):
        return []
    sources = data.get("sources") if isinstance(data.get("sources"), dict) else {}
    found = []
    for name in data["failing"]:
        if not isinstance(name, str):
            continue
        source = sources.get(name) if isinstance(sources.get(name), dict) else {}
        try:
            fetched = store.aware(source["fetched_at"]) if source.get("fetched_at") else None
        except (TypeError, ValueError):
            fetched = None
        error = source.get("error") if isinstance(source.get("error"), str) else None
        found.append({"name": name, "fetched_at": fetched.isoformat() if fetched else None, "error": error,
                      "old": fetched is None or now - fetched > old_after})
    return found
