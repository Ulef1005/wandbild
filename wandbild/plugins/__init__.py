"""Plug-ins for data APIs (ADR 0013): one folder per source under wandbild/plugins/.

A plug-in folder holds `plugin.json` (the manifest: settings, sizes, hosts, interval, timeout; checked by
wandbild.manifest), `sample.json` (invented data, never real family data) and `__init__.py`, which defines:

- `fetch(settings, now)`: returns the data (a dict), or `(data, as_of)` when the data has its own time; raises on any
  failure. `settings` maps each setting's key to its value, a string as the environment holds it. A plug-in whose
  manifest lists `reads` gets `fetch(settings, now, inputs)`: `inputs[name]` is that plug-in's `Runner.data()` entry
  (its last good data, its time and `old`; `data` is None before its first good fetch), a fresh copy, or None when
  that plug-in did not load (#96).
- `configured()` (optional): asked after the required settings, for a plug-in whose env names come from
  the plan (calendars, #11); it reads them from the environment itself.

Start from wandbild/plugins/_template/; docs/developer/add-a-plugin.md walks through it.

The runner fetches each plug-in in a thread of its own, so a failing or hanging plug-in never stops the others. A
failure keeps the last good data (store.plugin_data); a fetch still running is not started again. Error and busy
state live in memory; whether data is old is worked out from the store, so it holds across a restart.
"""
from __future__ import annotations

import importlib
import json
import logging
import pkgutil
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType

from .. import config_store, manifest, store

log = logging.getLogger(__name__)

CHECK = 60  # seconds between the runner's looks at what is due
STANDARD = ("birthdays", "calendars", "hallway", "vault", "immich")  # the data plug-ins Wandbild ships in this folder; any other folder is "code"


@dataclass
class Plugin:
    name: str
    module: ModuleType
    manifest: manifest.PluginManifest
    folder: Path

    @property
    def art(self) -> bool:
        """An art source (role "art"): searched and read on demand, never fetched on an interval (#85)."""
        return self.manifest.role == "art"

    @property
    def interval(self) -> timedelta:
        return timedelta(seconds=self.manifest.interval or 0)

    @property
    def timeout(self) -> float:
        return float(self.manifest.timeout)

    @property
    def old_after(self) -> timedelta:
        """How old its data may get before it counts as old: twice its interval."""
        return 2 * self.interval

    @property
    def on_demand(self) -> bool:
        """Fetched only while a template or plan uses it (a config plug-in without an interval, #25)."""
        return False

    @property
    def kind(self) -> str:
        """`standard` for a plug-in Wandbild ships, `code` for any other folder (`config` is a ConfiguredPlugin)."""
        return "standard" if self.name in STANDARD else "code"

    def configured(self) -> bool:
        values = self.values()
        if not all(values[setting.key] for setting in self.manifest.settings
                   if setting.required and self.manifest.shown(setting, values)):
            return False
        own = getattr(self.module, "configured", None)  # a plug-in whose env names come from the plan (#11)
        return bool(own()) if callable(own) else True

    def values(self) -> dict[str, str]:
        """Each setting's value by key: from the settings or secrets saved in the app, else its env name's value, else its default (config_store)."""
        return {setting.key: config_store.get(self.manifest.env_name(setting)) or setting.default
                for setting in self.manifest.settings}

    def secrets(self) -> list[str]:
        """The values of its secret settings that are set, longest first, to cut them from error texts."""
        values = self.values()
        found = [values[setting.key] for setting in self.manifest.settings if setting.secret and values[setting.key]]
        own = getattr(self.module, "secret_values", None)  # secrets a plug-in's own plan names (calendars)
        if callable(own):
            try:
                found += [value for value in own() if isinstance(value, str) and value]
            except Exception:  # noqa: BLE001 - the cut is best effort, never a failure of its own
                log.warning("plug-in %s: secret values not read", self.name)
        return sorted(set(found), key=len, reverse=True)

    def sample(self) -> dict:
        return json.loads((self.folder / self.manifest.sample).read_text(encoding="utf-8"))


def load(folder: Path, package: str = __name__) -> Plugin:
    """One plug-in folder, strictly: a manifest that does not match, a Wandbild version outside its range, or a
    missing fetch or sample raises and names what is wrong."""
    checked = manifest.plugin(folder)
    if not manifest.works_with(checked.wandbild):
        raise manifest.ManifestError(f"{folder / 'plugin.json'}: wandbild: {checked.wandbild!r} does not include "
                                     f"this Wandbild ({manifest.__version__})")
    sample = folder / checked.sample
    if not sample.is_file():
        raise ValueError(f"{folder}: no {checked.sample}")
    if not isinstance(json.loads(sample.read_text(encoding="utf-8")), dict):
        raise ValueError(f"{folder}: {checked.sample} is not an object")
    for design in checked.designs:  # a design file that is not there fails the load, as a missing sample does
        found = (folder / design.file).resolve()
        if folder.resolve() not in found.parents or not found.is_file():
            raise ValueError(f"{folder}: no design file {design.file}")
    module = importlib.import_module(f"{package}.{folder.name}")
    if checked.role == "art":
        if not all(callable(getattr(module, name, None)) for name in ("search", "item")):
            raise ValueError(f"{folder}: an art source needs search(settings, query) and item(settings, id)")
    elif not callable(getattr(module, "fetch", None)):
        raise ValueError(f"{folder}: no fetch(settings, now)")
    return Plugin(folder.name, module, checked, Path(module.__file__).parent)


def discover(folder: Path | None = None, package: str = __name__) -> list[Plugin]:
    """Every plug-in folder, by name. One that does not load is logged and left out; the others load. One whose
    `reads` names a plug-in no folder holds is left out too; one that reads a folder that did not load still loads,
    and its input is None (#96)."""
    folder = folder or Path(__file__).parent
    found, names = [], []
    for info in sorted(pkgutil.iter_modules([str(folder)]), key=lambda info: info.name):
        if not info.ispkg or info.name.startswith("_"):
            continue
        names.append(info.name)
        try:
            found.append(load(folder / info.name, package))
        except (Exception, SystemExit) as error:  # noqa: BLE001 - one broken plug-in never stops the others
            log.warning("plug-in %s not loaded: %s: %s", info.name, type(error).__name__, error)
    kept = []
    for plugin in found:
        unknown = [name for name in plugin.manifest.reads if name not in names]
        if unknown:
            log.warning("plug-in %s not loaded: reads %s, which no plug-in folder holds", plugin.name, ", ".join(unknown))
        else:
            kept.append(plugin)
    return kept


def folder_names(folder: Path | None = None) -> list[str]:
    """The name of every plug-in folder, also one that does not load: a config plug-in may never take such a name."""
    folder = folder or Path(__file__).parent
    return sorted(info.name for info in pkgutil.iter_modules([str(folder)]) if info.ispkg and not info.name.startswith("_"))


@dataclass
class _State:
    busy_since: datetime | None = None
    last_try: datetime | None = None
    last_error: str | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class Runner:
    def __init__(self, plugins: list[Plugin], *, path: Path | None = None, clock=None, used=None):
        self.plugins = {plugin.name: plugin for plugin in plugins if not plugin.art}  # art sources are never fetched
        self.path = path
        self.clock = clock or (lambda: datetime.now().astimezone())
        self._used = used or (lambda: store.plugins_used(self.path))  # the names a plan uses; asked only for on-demand ones
        self._members = threading.Lock()  # put() and remove() change the two dicts below under it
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
        with self._members:
            members = [(name, plugin, self._state[name]) for name, plugin in self.plugins.items()]
        used = self._used_names(plugin for _, plugin, _ in members)
        for name, plugin, state in members:
            if not plugin.configured() or (plugin.on_demand and name not in used):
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

    def _used_names(self, plugins) -> set[str]:
        """The names a stored plan uses, asked of the store only when a plug-in is on demand; an unreadable store counts
        as none used, so nothing is fetched for a plan nobody can read."""
        if not any(plugin.on_demand for plugin in plugins):
            return set()
        try:
            return set(self._used())
        except Exception as failure:  # noqa: BLE001 - the loop outlives a failed look
            log.warning("plug-in runner: the plans' plug-ins not read: %s", type(failure).__name__)
            return set()

    def put(self, plugin: Plugin) -> None:
        """Adds a plug-in, or replaces the config plug-in of the same name, without a restart. A name that a folder
        plug-in holds is refused (ValueError). The replacement starts with fresh state, so it is fetched at the next look."""
        with self._saving, self._members:  # a fetch of the old definition saves nothing after this
            held = self.plugins.get(plugin.name)
            if held is not None and held.kind != "config":
                raise ValueError(f"{plugin.name!r} is a plug-in folder")
            if plugin.art:
                raise ValueError("an art source is not fetched")
            if held is not None:
                store.delete_plugin_data(plugin.name, self.path)  # what the old definition fetched is not this one's
            self.plugins[plugin.name] = plugin
            self._state[plugin.name] = _State()

    def remove(self, name: str) -> bool:
        """Drops a config plug-in; False when there is none by that name. A folder plug-in is refused (ValueError)."""
        with self._saving, self._members:  # a fetch in flight saves nothing once the plug-in is gone
            held = self.plugins.get(name)
            if held is None:
                return False
            if held.kind != "config":
                raise ValueError(f"{name!r} is a plug-in folder")
            del self.plugins[name]
            self._state.pop(name, None)
            return True

    def fetch_now(self, name: str) -> str | None:
        """One fetch of a plug-in, here and now, saved as a normal one is (Fetch now, #25). None when it worked, else the
        error text (the secret cut out of it); KeyError for an unknown name. A fetch already running is not doubled."""
        with self._members:
            plugin, state = self.plugins[name], self._state[name]
        now = self.clock()
        with state.lock:
            if state.busy_since is not None:
                return "a fetch is already running"
            state.busy_since = state.last_try = now
        self._fetch(plugin, state, now, self._run)
        return state.last_error

    def try_fetch(self, plugin: Plugin) -> dict:
        """One fetch of `plugin` with its stored settings, returned and saved nowhere; raises what the fetch raises (a test, #29)."""
        with self._members:
            state = self._state.get(plugin.name)
        state = state or _State()  # an unsaved definition under test has none: nothing to share
        now = self.clock()
        with state.lock:  # one fetch at a time, the runner's too: a test never doubles it
            if state.busy_since is not None:
                raise RuntimeError("a fetch is already running")
            state.busy_since = now
        try:
            if plugin.manifest.reads:
                result = plugin.module.fetch(plugin.values(), now, {name: self.data(name) for name in plugin.manifest.reads})
            else:
                result = plugin.module.fetch(plugin.values(), now)
            data = result[0] if isinstance(result, tuple) else result
            if not isinstance(data, dict):
                raise TypeError(f"fetch returned {type(data).__name__}, not a dict")
            return data
        except SystemExit as stop:  # a plug-in that exits ends its test, not the request
            raise RuntimeError("the plug-in exited") from stop
        finally:
            with state.lock:
                state.busy_since = None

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
            if plugin.manifest.reads:  # each read is the stored row, parsed afresh: changing it changes nothing
                result = plugin.module.fetch(plugin.values(), now, {name: self.data(name) for name in plugin.manifest.reads})
            else:
                result = plugin.module.fetch(plugin.values(), now)
            data, as_of = result if isinstance(result, tuple) else (result, now)
            if not isinstance(data, dict):
                raise TypeError(f"fetch returned {type(data).__name__}, not a dict")
            with self._saving:  # stop() takes this lock too: once it returns, nothing of this run is saved
                if self._stopping.is_set() or run != self._run or self.plugins.get(plugin.name) is not plugin:
                    error = "stopped before saving"
                else:
                    store.save_plugin(plugin.name, data, as_of, self.path)
                    error = None
        except Exception as failure:  # noqa: BLE001 - the last good data stays
            error = f"{type(failure).__name__}: {failure}"
            for secret in plugin.secrets():  # an error text can carry a key, for example in a URL
                error = error.replace(secret, "***")
            error = error[:200]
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
        entry = self.status_of(plugin, self.clock(), row, used=None)
        return {"name": name, "source": "live", "data": row[0] if row else None,
                "fetched_at": entry["fetched_at"], "old": entry["old"]}

    def status_of(self, plugin: Plugin, now: datetime, row=False, used=None) -> dict:
        """`used` is the set of names a plan uses, for an on-demand plug-in's `idle`; None asks the store when needed."""
        row = store.plugin(plugin.name, self.path) if row is False else row  # data() passes the row it read
        fetched_at = row[1] if row else None
        state = self._state.get(plugin.name) or _State()  # removed while this ran: an empty state
        with state.lock:
            busy, error = state.busy_since, state.last_error
        if used is None:
            used = self._used_names([plugin])
        return {"name": plugin.name, "configured": plugin.configured(),
                "kind": plugin.kind, "on_demand": plugin.on_demand, "idle": plugin.on_demand and plugin.name not in used,
                "fetched_at": fetched_at.isoformat() if fetched_at else None,
                "old": fetched_at is None or now - fetched_at > plugin.old_after,
                "busy_since": busy.isoformat() if busy else None, "last_error": error,
                "failing": _failing(row[0] if row else None, now, plugin.old_after)}

    def members(self) -> list[Plugin]:
        with self._members:
            return list(self.plugins.values())

    def status(self, now: datetime) -> list[dict]:
        """One entry per plug-in: {name, configured, kind, on_demand, idle, fetched_at, old, busy_since, last_error,
        failing}. The notice reads it; `idle` is an on-demand plug-in no plan uses, which is never fetched."""
        with self._members:
            members = list(self.plugins.values())
        used = self._used_names(members)
        return [self.status_of(plugin, now, used=used) for plugin in members]


def _failing(data, now: datetime, old_after: timedelta) -> list[dict]:
    """The parts of a plug-in's data whose last read failed (the row's `failing` names, with `sources` giving each
    one's own fetched_at, #11): [{name, fetched_at, error, old}], old once that part is older than twice the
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


def art_sources(found: list[Plugin] | None = None) -> dict[str, Plugin]:
    """The art sources (role "art") by name: what the pictures can be searched and imported from (#85)."""
    return {plugin.name: plugin for plugin in (discover() if found is None else found) if plugin.art}
