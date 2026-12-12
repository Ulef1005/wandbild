"""The plug-in runner: discovery, intervals, old data, and one broken plug-in never stopping the others."""
import json
import logging
import os
import sqlite3
import sys
import textwrap
import threading
import uuid
from datetime import datetime, timedelta

import pytest

from wandbild import manifest, playlist, plugins, store

T0 = datetime(2026, 12, 14, 6, 0, tzinfo=playlist.TZ)
GATES: dict[str, threading.Event] = {}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A package of fake plug-ins under a fresh name, so each test imports its own."""
    name = f"fakeplugins_{uuid.uuid4().hex[:8]}"
    root = tmp_path / name
    root.mkdir()
    (root / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(sys.modules[__name__], "GATES", {})
    store.migrate()
    yield root, name
    for gate in GATES.values():
        gate.set()  # no fetch thread outlives its test


def add(root, name, body, interval=600, sample=None, extra="", timeout=60, settings=(), sample_file=None,
        args="settings, now", **manifest):
    """A fake plug-in folder: plugin.json, __init__.py with `fetch` running `body`, and sample.json."""
    folder = root / name
    folder.mkdir()
    (folder / "plugin.json").write_text(json.dumps({
        "id": name, "name": name, "version": "0.1.0", "wandbild": ">=0.1", "description": "A fake plug-in.",
        "sizes": ["cell"], "interval": interval, "timeout": timeout, "settings": list(settings),
        **({"sample": sample_file} if sample_file else {}), **manifest}))
    (folder / "__init__.py").write_text(textwrap.dedent(f"""
        {extra}
        def fetch({args}):
        """) + textwrap.indent(textwrap.dedent(body), "    "))
    if sample is not False:
        (folder / "sample.json").write_text(json.dumps(sample or {"invented": True}))


def runner(folder):
    root, package = folder
    return plugins.Runner(plugins.discover(root, package), clock=lambda: T0)


def run(r, now=T0):
    for thread in r.tick(now):
        thread.join(5)


def test_a_folder_is_found_and_a_broken_one_left_out(folder):
    root, _ = folder
    add(root, "good", "return {'n': 1}")
    add(root, "no_sample", "return {}", sample=False)
    add(root, "bad_interval", "return {}", interval=0)
    (root / "broken").mkdir()
    (root / "broken" / "__init__.py").write_text("raise RuntimeError('boom')")
    assert list(runner(folder).plugins) == ["good"]


def test_a_fetch_saves_and_is_due_again_after_its_interval(folder):
    add(folder[0], "counter", "return {'at': now.isoformat()}", interval=600)
    r = runner(folder)
    run(r)
    assert store.plugin("counter") == ({"at": T0.isoformat()}, T0)
    assert r.tick(T0 + timedelta(minutes=9)) == []
    run(r, T0 + timedelta(minutes=10))
    assert store.plugin("counter")[1] == T0 + timedelta(minutes=10)


def test_data_with_its_own_time_keeps_that_time(folder):
    add(folder[0], "dated", "return {'x': 1}, now - timedelta(minutes=50)",
        extra="from datetime import timedelta")
    r = runner(folder)
    run(r)
    assert store.plugin("dated")[1] == T0 - timedelta(minutes=50)


def test_old_past_twice_the_interval(folder):
    add(folder[0], "slow", "return {'x': 1}", interval=600)
    r = runner(folder)
    assert r.status(T0)[0]["old"] is True  # never fetched
    run(r)
    assert r.status(T0 + timedelta(minutes=20))[0]["old"] is False
    assert r.status(T0 + timedelta(minutes=20, seconds=1))[0]["old"] is True


def test_one_raising_and_one_hanging_never_stop_a_third(folder):
    root, _ = folder
    GATES["hang"] = threading.Event()
    add(root, "raising", "raise RuntimeError('service down')")
    add(root, "hanging", f"import {__name__} as t\nt.GATES['hang'].wait(10)\nreturn {{'late': True}}",
        timeout=30)
    add(root, "fine", "return {'ok': True}")
    r = runner(folder)
    started = r.tick(T0)
    for thread in started:
        if thread.name != "wandbild-plugin-hanging":
            thread.join(5)
    assert store.plugin("fine") == ({"ok": True}, T0)
    status = {entry["name"]: entry for entry in r.status(T0)}
    assert status["raising"]["last_error"] == "RuntimeError: service down" and status["raising"]["old"]
    assert status["hanging"]["busy_since"] == T0.isoformat()
    # still busy after its interval: not started again, and past its timeout it counts as hanging
    later = T0 + timedelta(minutes=11)
    again = r.tick(later)
    assert sorted(t.name for t in again) == ["wandbild-plugin-fine", "wandbild-plugin-raising"]
    for thread in again:
        thread.join(5)
    assert {e["name"]: e for e in r.status(later)}["hanging"]["last_error"] == "no answer within 30 s"
    GATES["hang"].set()
    for thread in started:
        thread.join(5)
    assert store.plugin("hanging") == ({"late": True}, T0)


def test_a_failure_keeps_the_last_good_data(folder):
    root, _ = folder
    add(root, "flaky", "import os\nif os.environ.get('FLAKY_FAIL'):\n    raise OSError('gone')\nreturn {'v': 1}",
        interval=60)
    r = runner(folder)
    run(r)
    import os
    os.environ["FLAKY_FAIL"] = "1"
    try:
        run(r, T0 + timedelta(minutes=1))
    finally:
        del os.environ["FLAKY_FAIL"]
    assert store.plugin("flaky") == ({"v": 1}, T0)
    assert r.status(T0 + timedelta(minutes=1))[0]["last_error"] == "OSError: gone"


def test_an_unset_secret_means_no_fetch(folder, monkeypatch):
    monkeypatch.delenv("APP_SECRET_TOKEN", raising=False)
    add(folder[0], "secret", "return {'token': settings['token']}",
        settings=[{"key": "token", "label": "Token", "secret": True, "required": True}])
    r = runner(folder)
    assert r.tick(T0) == [] and r.status(T0)[0]["configured"] is False
    monkeypatch.setenv("APP_SECRET_TOKEN", "abc")
    run(r)
    assert store.plugin("secret")[0] == {"token": "abc"}


def test_settings_have_defaults(folder, monkeypatch):
    monkeypatch.delenv("APP_SETTING_FILE", raising=False)
    add(folder[0], "setting", "return {'file': settings['file']}",
        settings=[{"key": "file", "label": "File", "default": "/default"}])
    r = runner(folder)
    run(r)
    assert store.plugin("setting")[0] == {"file": "/default"}


def test_the_last_good_data_survives_a_restart(folder):
    add(folder[0], "kept", "return {'v': 2}")
    run(runner(folder))
    fresh = runner(folder)
    assert fresh.data("kept") == {"name": "kept", "source": "live", "data": {"v": 2},
                                  "fetched_at": T0.isoformat(), "old": False}


def test_sample_and_unknown(folder):
    add(folder[0], "sampled", "return {}", sample={"invented": "yes"})
    r = runner(folder)
    assert r.data("sampled", "sample")["data"] == {"invented": "yes"}
    assert r.data("nope") is None


def test_a_non_dict_is_a_failure(folder):
    add(folder[0], "listy", "return [1, 2]")
    r = runner(folder)
    run(r)
    assert store.plugin("listy") is None
    assert r.status(T0)[0]["last_error"] == "TypeError: fetch returned list, not a dict"


def test_the_loop_starts_and_stops(folder):
    add(folder[0], "looped", "return {'v': 3}")
    r = runner(folder)
    r.start(every=0.05)
    for _ in range(100):
        if store.plugin("looped"):
            break
        threading.Event().wait(0.02)
    r.stop()
    assert store.plugin("looped")[0] == {"v": 3}
    assert not r._thread.is_alive()


# --- slice 2: the app ---------------------------------------------------------------------------------------------

from fastapi.testclient import TestClient  # noqa: E402

from wandbild.app import app  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}


_real_discover = plugins.discover


@pytest.fixture
def served(folder, monkeypatch):
    root, package = folder
    add(root, "shown", "return {'live': True}", sample={"invented": "sample"})
    monkeypatch.setattr(plugins, "discover", lambda *args: _real_discover(root, package))
    return root


def test_the_preview_route_gives_sample_and_live_data(served):
    store.save_plugin("shown", {"live": True}, T0)
    with TestClient(app) as client:
        sample = client.get("/api/v1/preview/plugins/shown", params={"source": "sample"}, headers=AUTH)
        live = client.get("/api/v1/preview/plugins/shown", headers=AUTH)
        assert client.get("/api/v1/preview/plugins/nope", headers=AUTH).status_code == 404
        assert client.get("/api/v1/preview/plugins/shown").status_code == 401
        assert client.get("/api/v1/preview/plugins/shown", params={"source": "x"}, headers=AUTH).status_code == 422
    assert sample.json()["data"] == {"invented": "sample"}
    assert live.json()["data"] == {"live": True} and live.json()["fetched_at"] == T0.isoformat()


def test_no_runner_thread_without_app_plugins(served):
    with TestClient(app):
        assert app.state.plugins._thread is None
        assert not any(t.name == "wandbild-plugins" for t in threading.enumerate())


def test_the_runner_starts_and_stops_with_app_plugins(served, monkeypatch):
    monkeypatch.setenv("APP_PLUGINS", "1")
    with TestClient(app):
        runner = app.state.plugins
        assert runner._thread.is_alive()
    assert not runner._thread.is_alive()


# --- slice 3: the hallway plug-in ---------------------------------------------------------------------------------


def hallway():
    return {p.name: p for p in _real_discover()}["hallway"]


def test_the_hallway_plugin_is_found_and_has_an_invented_sample():
    plugin = hallway()
    assert plugin.interval == timedelta(minutes=30)
    assert plugin.sample()["mode"] and "weather" in plugin.sample()


def test_the_hallway_plugin_needs_its_file_setting(monkeypatch):
    assert not hallway().configured()
    monkeypatch.setenv("APP_HALLWAY_FILE", "/nowhere")
    assert hallway().configured()


def test_the_hallway_data_has_the_file_time(tmp_path, monkeypatch):
    path = tmp_path / "last-payload.json"
    path.write_text(json.dumps({"mode": "evening"}))
    stamp = T0.timestamp() - 600
    os.utime(path, (stamp, stamp))
    monkeypatch.setenv("APP_HALLWAY_FILE", str(path))
    plugin = hallway()
    data, as_of = plugin.module.fetch(plugin.values(), T0)
    assert data == {"mode": "evening"} and as_of == T0 - timedelta(minutes=10)


def test_a_bad_hallway_file_fails_and_keeps_the_last_data(tmp_path, monkeypatch):
    path = tmp_path / "last-payload.json"
    path.write_text("[1, 2]")
    monkeypatch.setenv("APP_HALLWAY_FILE", str(path))
    store.migrate()
    store.save_plugin("hallway", {"mode": "morning"}, T0)
    run = plugins.Runner([hallway()], clock=lambda: T0)
    for thread in run.tick(T0 + timedelta(hours=1)):
        thread.join(5)
    assert store.plugin("hallway")[0] == {"mode": "morning"}
    assert "no JSON object" in run.status(T0 + timedelta(hours=1))[0]["last_error"]


# --- slice 5: calendars as a plug-in ------------------------------------------------------------------------------


def test_calendars_is_a_plugin_under_both_names(monkeypatch):
    import wandbild.calendars
    from wandbild.plugins import calendars
    assert wandbild.calendars is calendars
    plugin = {p.name: p for p in _real_discover()}["calendars"]
    assert plugin.interval == calendars.FRESH == timedelta(hours=6) and plugin.timeout == calendars.READ_ALL
    assert plugin.timeout > 2 * calendars.READ_TIMEOUT
    assert calendars.usable(plugin.sample())
    assert not plugin.configured()
    monkeypatch.setenv("HA_URL", "http://127.0.0.1:9")
    assert not plugin.configured()
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    assert plugin.configured()


def test_the_runner_stores_the_calendars_row(monkeypatch):
    from wandbild.plugins import calendars
    monkeypatch.setattr(calendars, "read_calendar", lambda entity, start, end: [
        {"start": {"date": "2026-12-24"}, "end": {"date": "2027-01-07"}, "summary": "Weihnachtsferien"}])
    monkeypatch.setenv("HA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    store.migrate()
    plugin = {p.name: p for p in _real_discover()}["calendars"]
    for thread in plugins.Runner([plugin], clock=lambda: T0).tick(T0):
        thread.join(5)
    data, fetched_at = store.plugin(calendars.PLUGIN)
    assert calendars.usable(data) and data["familie"][0]["summary"] == "Weihnachtsferien" and fetched_at == T0


# --- review round 1 -----------------------------------------------------------------------------------------------


def test_a_manifest_that_does_not_match_is_left_out(folder):
    root, package = folder
    add(root, "bad", "return {}", settings=[{"key": "token", "label": "Token", "secret": "yes please"}])
    add(root, "good", "return {}")
    assert [p.name for p in _real_discover(root, package)] == ["good"]


def test_a_required_setting_with_a_default_counts(folder):
    root, package = folder
    add(root, "dflt", "return {}", settings=[{"key": "where", "label": "Where", "default": "/x", "required": True}])
    assert _real_discover(root, package)[0].configured()


def test_a_thread_that_cannot_start_leaves_the_plugin_free(folder, monkeypatch):
    root, package = folder
    add(root, "one", "return {'n': 1}")
    add(root, "two", "return {'n': 2}")
    run = plugins.Runner(_real_discover(root, package), clock=lambda: T0)
    real = threading.Thread.start
    monkeypatch.setattr(threading.Thread, "start",
                        lambda self: (_ for _ in ()).throw(RuntimeError("can't start new thread"))
                        if self.name.endswith("-one") else real(self))
    for thread in run.tick(T0):
        thread.join(5)
    one, two = run.status(T0)
    assert one["busy_since"] is None and "not started" in one["last_error"] and two["fetched_at"]


def test_a_store_error_on_the_route_is_503(served, monkeypatch):
    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    with TestClient(app) as client:
        monkeypatch.setattr(store, "plugin", locked)
        assert client.get("/api/v1/preview/plugins/shown", headers=AUTH).status_code == 503


def test_the_hallway_plugin_refuses_what_is_not_a_file(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_HALLWAY_FILE", str(tmp_path))
    plugin = hallway()
    with pytest.raises(FileNotFoundError):
        plugin.module.fetch(plugin.values(), T0)


# --- review round 2 -----------------------------------------------------------------------------------------------


def test_a_sample_that_is_not_an_object_leaves_the_plugin_out(folder):
    add(folder[0], "listy", "return {}", sample=[1, 2])
    assert runner(folder).plugins == {}


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")  # the exit ends its thread
def test_a_fetch_ended_by_sys_exit_leaves_the_plugin_free(folder):
    add(folder[0], "exits", "import sys\nsys.exit(3)")
    r = runner(folder)
    run(r)
    entry = r.status(T0)[0]
    assert entry["busy_since"] is None and entry["last_error"] == "fetch ended without an answer"


def test_a_stop_during_a_fetch_saves_nothing_and_frees_the_plugin(folder):
    GATES["slow"] = threading.Event()
    add(folder[0], "slow", f"import {__name__} as t\nt.GATES['slow'].wait(10)\nreturn {{'late': True}}")
    r = runner(folder)
    started = r.tick(T0)
    r.stop()
    GATES["slow"].set()
    for thread in started:
        thread.join(5)
    entry = r.status(T0)[0]
    assert store.plugin("slow") is None
    assert entry["busy_since"] is None and entry["last_error"] == "stopped before saving"


def test_a_runner_can_start_again_after_a_stop(folder):
    add(folder[0], "one", "return {'n': 1}")
    r = runner(folder)
    r.start(every=0.01)
    r.stop()
    r.start(every=0.01)
    assert r._thread.is_alive()
    r.stop()
    assert not r._thread.is_alive()


def test_the_runner_stops_when_the_engine_cannot_start(served, monkeypatch):
    import wandbild.app as module
    monkeypatch.setenv("APP_PLUGINS", "1")
    monkeypatch.setattr(module, "start_engine", lambda app: (_ for _ in ()).throw(RuntimeError("no engine")))
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass
    assert not app.state.plugins._thread.is_alive()


def test_the_route_without_the_lifespan_is_503(served, monkeypatch):
    monkeypatch.delattr(app.state, "plugins", raising=False)
    assert TestClient(app).get("/api/v1/preview/plugins/shown", headers=AUTH).status_code == 503


def test_data_reads_the_store_once(folder, monkeypatch):
    add(folder[0], "once", "return {}")
    store.save_plugin("once", {"n": 1}, T0)
    calls = []
    real = store.plugin
    monkeypatch.setattr(store, "plugin", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert runner(folder).data("once")["data"] == {"n": 1} and len(calls) == 1


def test_the_calendars_fetch_keeps_a_read_on_use_that_saved_while_it_waited(monkeypatch):
    from wandbild.plugins import calendars
    store.migrate()
    store.save_plugin(calendars.PLUGIN, {"from": "old"}, T0 - timedelta(hours=7))
    monkeypatch.setattr(calendars, "collect", lambda now, previous=None, plan=None: pytest.fail("read twice"))
    earlier = T0 - timedelta(seconds=1)  # the read on use started before the tick and saves after it
    calendars._reading.acquire()
    result = []
    thread = threading.Thread(target=lambda: result.append(calendars.fetch({}, T0)))
    thread.start()
    thread.join(0.2)
    store.save_plugin(calendars.PLUGIN, {"from": "on use"}, earlier)
    calendars._reading.release()
    thread.join(5)
    assert result == [({"from": "on use"}, earlier)]


def test_a_failed_calendars_fetch_holds_back_a_read_on_use(monkeypatch):
    from wandbild.plugins import calendars
    store.migrate()
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "collect", lambda now, previous=None, plan=None: (_ for _ in ()).throw(OSError("HA down")))
    with pytest.raises(OSError):
        calendars.fetch({}, T0)
    assert calendars._last_failure == T0


def test_a_fetch_of_an_earlier_run_saves_nothing_after_a_restart(folder):
    GATES["slow"] = threading.Event()
    add(folder[0], "slow", f"import {__name__} as t\nt.GATES['slow'].wait(10)\nreturn {{'late': True}}")
    r = runner(folder)
    started = r.tick(T0)
    r.stop()
    r.start(every=60)
    GATES["slow"].set()
    for thread in started:
        thread.join(5)
    r.stop()
    assert store.plugin("slow") is None


def test_the_app_starts_when_the_runner_cannot(served, monkeypatch):
    monkeypatch.setenv("APP_PLUGINS", "1")
    monkeypatch.setattr(plugins.Runner, "start", lambda self, every=60: (_ for _ in ()).throw(RuntimeError("no thread")))
    with TestClient(app) as client:
        assert client.get("/api/v1/preview/plugins/shown", params={"source": "sample"}, headers=AUTH).status_code == 200


def test_the_calendars_fetch_waits_for_a_read_on_use(monkeypatch):
    from wandbild.plugins import calendars
    store.migrate()
    monkeypatch.setattr(calendars, "collect", lambda now, previous=None, plan=None: {"read": True})
    calendars._reading.acquire()
    result = []
    thread = threading.Thread(target=lambda: result.append(calendars.fetch({}, T0)))
    thread.start()
    thread.join(0.2)
    assert thread.is_alive() and not result
    calendars._reading.release()
    thread.join(5)
    assert result == [{"read": True}]


def test_the_hallway_file_may_start_with_a_tilde(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "hall.json").write_text(json.dumps({"x": 1}))
    monkeypatch.setenv("APP_HALLWAY_FILE", "~/hall.json")
    plugin = hallway()
    data, _ = plugin.module.fetch(plugin.values(), T0)
    assert data == {"x": 1}


# --- review round 4 -----------------------------------------------------------------------------------------------


def test_bad_settings_or_an_exit_at_import_leave_only_that_plugin_out(folder):
    root, package = folder
    add(root, "a_bad_settings", "return {}", settings=[{"key": 1, "label": "x"}])
    (root / "b_exits").mkdir()
    (root / "b_exits" / "__init__.py").write_text("import sys\nsys.exit(1)")
    add(root, "good", "return {'n': 1}")
    assert [p.name for p in _real_discover(root, package)] == ["good"]


def test_the_calendars_fetch_keeps_a_row_a_read_on_use_saved_just_before(monkeypatch):
    from wandbild.plugins import calendars
    store.migrate()
    just = T0 - timedelta(minutes=1)
    store.save_plugin(calendars.PLUGIN, {"from": "on use"}, just)
    monkeypatch.setattr(calendars, "collect", lambda now, previous=None, plan=None: pytest.fail("read twice"))
    assert calendars.fetch({}, T0) == ({"from": "on use"}, just)


def test_the_calendars_fetch_reads_when_the_row_is_old(monkeypatch):
    from wandbild.plugins import calendars
    store.migrate()
    store.save_plugin(calendars.PLUGIN, {"from": "old"}, T0 - timedelta(hours=6))
    monkeypatch.setattr(calendars, "collect", lambda now, previous=None, plan=None: {"read": True})
    assert calendars.fetch({}, T0) == {"read": True}


# --- #79: every real plug-in folder loads strictly ----------------------------------------------------------------


def test_a_hidden_required_setting_does_not_block(folder):
    root, package = folder
    add(root, "cond", "return {}", settings=[
        {"key": "mode", "label": "Mode", "default": "ha"},
        {"key": "url", "label": "URL", "required": True, "show_if": {"key": "mode", "equals": "ical"}}])
    plugin = _real_discover(root, package)[0]
    assert plugin.configured()


def test_the_manifest_names_the_sample_file(folder):
    root, package = folder
    add(root, "named", "return {}", sample=False, sample_file="demo.json")
    (root / "named" / "demo.json").write_text('{"invented": 1}')
    assert _real_discover(root, package)[0].sample() == {"invented": 1}


def test_a_secret_is_cut_from_the_logged_error(folder, monkeypatch, caplog):
    monkeypatch.setenv("APP_LEAKY_KEY", "s3cr3t-value")
    add(folder[0], "leaky", "raise OSError('GET https://api.example.org/?key=' + settings['key'] + ' failed')",
        settings=[{"key": "key", "label": "Key", "secret": True, "required": True}])
    r = runner(folder)
    run(r)
    error = r.status(T0)[0]["last_error"]
    assert "s3cr3t-value" not in error and "***" in error and "s3cr3t-value" not in caplog.text


def test_every_real_plugin_folder_loads_strictly():
    """A folder whose manifest, sample or fetch is wrong fails here, naming the file and the field, not only in a log."""
    from pathlib import Path
    root = Path(plugins.__file__).parent
    folders = sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith(("_", ".")))
    assert {folder.name for folder in folders} >= {"calendars", "hallway", "vault"}
    for folder in folders:
        loaded = plugins.load(folder)
        assert loaded.name == folder.name and loaded.manifest.id == folder.name


# --- reads (#96) --------------------------------------------------------------------------------------------------

def test_a_plugin_reads_another_ones_last_good_data(folder):
    root, _ = folder
    add(root, "source", "return {'n': 2}")
    add(root, "reader", "return {'twice': inputs['source']['data']['n'] * 2, 'old': inputs['source']['old']}",
        args="settings, now, inputs", reads=["source"])
    r = runner(folder)
    run(r)
    run(r, T0 + timedelta(minutes=11))  # the reader's second fetch sees the source's first
    assert r.data("reader")["data"] == {"twice": 4, "old": False}


def test_an_input_is_a_fresh_copy(folder):
    root, _ = folder
    add(root, "source", "return {'n': 2}")
    add(root, "reader", "inputs['source']['data']['n'] = 99\nreturn {}", args="settings, now, inputs",
        reads=["source"])
    r = runner(folder)
    run(r)
    run(r, T0 + timedelta(minutes=11))
    assert r.data("source")["data"] == {"n": 2}


def test_a_reader_of_a_folder_that_did_not_load_gets_none(folder):
    root, _ = folder
    add(root, "broken", "return {}", sample=False)
    add(root, "reader", "return {'got': inputs['broken']}", args="settings, now, inputs", reads=["broken"])
    r = runner(folder)
    assert set(r.plugins) == {"reader"}
    run(r)
    assert r.data("reader")["data"] == {"got": None}


def test_a_reader_of_an_unknown_plugin_is_left_out(folder, caplog):
    root, _ = folder
    add(root, "reader", "return {}", args="settings, now, inputs", reads=["nowhere"])
    add(root, "other", "return {}")
    with caplog.at_level(logging.WARNING):
        found = plugins.discover(*folder)
    assert [plugin.name for plugin in found] == ["other"] and "nowhere" in caplog.text


def test_a_plugin_cannot_read_itself_or_one_name_twice(folder):
    root, _ = folder
    add(root, "selfish", "return {}", args="settings, now, inputs", reads=["selfish"])
    add(root, "twice", "return {}", args="settings, now, inputs", reads=["a", "a"])
    for name, text in (("selfish", "cannot read itself"), ("twice", "listed twice")):
        with pytest.raises(manifest.ManifestError, match=text):
            plugins.load(root / name, folder[1])


def test_a_plugin_without_reads_keeps_the_two_argument_fetch(folder):
    root, _ = folder
    add(root, "plain", "return {'ok': True}")
    r = runner(folder)
    run(r)
    assert r.status(T0)[0]["last_error"] is None


def test_every_real_reads_names_a_real_plugin_folder():
    """A typo in `reads` fails here, not only as a warning at start."""
    from pathlib import Path
    root = Path(plugins.__file__).parent
    names = {path.name for path in root.iterdir() if path.is_dir() and not path.name.startswith(("_", "."))}
    for name in sorted(names):
        for read in plugins.load(root / name).manifest.reads:
            assert read in names, f"{name}/plugin.json: reads {read!r}, which is no plug-in folder"
