"""Config plug-ins (#25): the body check, the mapping, old_after, the runner's put and remove, https and the secret in a
header only, private and loopback refused, and the on-demand rule."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta

import pytest

from wandbild import config_store, notice, playlist, plugins, store
from wandbild.plugins import configured, http

T0 = datetime(2026, 12, 15, 8, 0, tzinfo=playlist.TZ)
BODY = {"name": "Pollen", "url": "https://pollen.example.org/api?city=linz", "secret": "PLUGIN_POLLEN_KEY", "interval": 3600,
        "fields": [{"path": "daily.0.max", "key": "today"}, {"path": "daily.1.max", "key": "tomorrow"}]}


@pytest.fixture(autouse=True)
def migrated():
    store.migrate()


@pytest.fixture
def asked(monkeypatch):
    """Every http.request the plug-in makes, answered with `answer` (a JSON text, or an exception to raise)."""
    seen = {"calls": [], "answer": json.dumps({"daily": [{"max": 4}, {"max": 7.5}]})}

    def fake(url, **kwargs):
        seen["calls"].append((url, kwargs))
        if isinstance(seen["answer"], Exception):
            raise seen["answer"]
        return seen["answer"].encode()
    monkeypatch.setattr(http, "request", fake)
    return seen


def body(**changes):
    return {**BODY, **changes}


def make(**changes):
    return configured.ConfiguredPlugin("pollen", configured.check(body(**changes), resolve=False))


# --- the body ----------------------------------------------------------------------------------------------------

def test_a_valid_body_is_stored_with_every_key_set():
    kept = configured.check(body(secret=None), resolve=False)
    assert kept == {"name": "Pollen", "url": BODY["url"], "secret": None, "header": None, "interval": 3600,
                    "old_after": None, "fields": BODY["fields"]}


@pytest.mark.parametrize("changes, text", [
    ({"url": "http://pollen.example.org/x"}, "https only"),
    ({"url": "https://user:pw@pollen.example.org/x"}, "no user or password"),
    ({"url": "https://pollen.example.org/a b"}, "no space"),
    ({"url": "ftp://pollen.example.org/x"}, "https only"),
    ({"url": "https:///x"}, "https only"),
    ({"name": ""}, "name"),
    ({"name": "123"}, "name"),
    ({"secret": "1bad"}, "secret"),
    ({"header": "X Key"}, "header"),
    ({"secret": None, "header": "X-Key"}, "needs a secret"),
    ({"interval": 5}, "interval"),
    ({"interval": True}, "interval"),
    ({"old_after": "1h"}, "old_after"),
    ({"interval": 3600, "old_after": 600}, "not less than the interval"),
    ({"fields": []}, "fields"),
    ({"fields": [{"path": "a..b", "key": "x"}]}, "path"),
    ({"fields": [{"path": "a", "key": "X"}]}, "key"),
    ({"fields": [{"path": "a", "key": "x"}, {"path": "b", "key": "x"}]}, "used twice"),
    ({"fields": [{"path": "a", "key": "x", "more": 1}]}, "path and key"),
    ({"fields": [{"path": "a", "key": "x"}] * 21}, "fields"),
    ({"colour": "red"}, "unknown key"),
])
def test_a_body_that_is_not_a_plugin_is_refused_naming_the_field(changes, text):
    with pytest.raises(configured.ConfigError, match=text):
        configured.check(body(**changes), resolve=False)


def test_a_body_that_is_no_object_is_refused():
    with pytest.raises(configured.ConfigError, match="not a JSON object"):
        configured.check([], resolve=False)


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "192.168.4.21", "169.254.1.1", "100.64.0.9", "[::1]", "[fd00::1]",
                                  "[fe80::1]", "[::ffff:10.0.0.1]", "0.0.0.0"])
def test_private_and_loopback_addresses_are_refused_for_ipv4_and_ipv6(host):
    with pytest.raises(configured.ConfigError, match="private or loopback"):
        configured.check(body(url=f"https://{host}/x"))


def test_a_public_address_is_fine_and_a_name_is_judged_by_what_it_resolves_to(monkeypatch):
    assert configured.check(body(url="https://93.184.216.34/x"))["url"].startswith("https://93.184")
    monkeypatch.setattr(http, "_resolve", lambda *a: [(2, 1, 6, "", ("10.0.0.7", 443))])
    with pytest.raises(configured.ConfigError, match="private or loopback"):
        configured.check(body())
    monkeypatch.setattr(http, "_resolve", lambda *a: [(2, 1, 6, "", ("93.184.216.34", 443)), (10, 1, 6, "", ("::1", 443, 0, 0))])
    with pytest.raises(configured.ConfigError, match="private or loopback"):  # one private answer is enough
        configured.check(body())
    monkeypatch.setattr(http, "_resolve", lambda *a: (_ for _ in ()).throw(http.Offline("no lookup")))
    assert configured.check(body())["name"] == "Pollen"  # a name that does not resolve now is judged at the fetch


def test_the_connect_itself_refuses_a_private_address_even_when_the_check_was_passed():
    with pytest.raises(http.HTTPFailed, match="not a public one"):
        http.request("https://127.0.0.1:9/x", label="pollen", retries=0, keep=False, public_only=True)
    assert http.public("93.184.216.34") and not http.public("::ffff:192.168.0.1") and not http.public("not an address")


def test_the_id_is_the_slug_of_the_name():
    assert configured.slug("Pollen & Co, Linz!") == "pollen-co-linz"
    assert configured.slug("7 days") == "days" and configured.slug("---") == ""


# --- the mapping and the fetch ------------------------------------------------------------------------------------

def test_dotted_paths_map_objects_and_array_positions_and_a_missing_path_is_null(asked):
    asked["answer"] = json.dumps({"daily": [{"max": 4, "tags": ["a"], "text": "x" * 600}], "ok": True})
    plugin = make(fields=[{"path": "daily.0.max", "key": "a"}, {"path": "daily.1.max", "key": "b"},
                          {"path": "daily.0.tags", "key": "c"}, {"path": "ok", "key": "d"}, {"path": "daily.0.text", "key": "e"},
                          {"path": "daily.x", "key": "f"}])
    got = plugin.module.fetch({"secret": "s3cret"}, T0)
    assert got == {"a": 4, "b": None, "c": None, "d": True, "e": "x" * 500, "f": None}


def test_the_secret_travels_as_a_bearer_header_never_in_the_address(asked):
    plugin = make()
    plugin.module.fetch(plugin.values() | {"secret": "s3cret"}, T0)
    url, kwargs = asked["calls"][0]
    assert url == BODY["url"] and "s3cret" not in url and kwargs["headers"]["Authorization"] == "Bearer s3cret"
    assert kwargs["public_only"] is True and kwargs["keep"] is False


def test_another_header_name_sends_the_bare_secret(asked):
    plugin = make(header="X-Api-Key")
    plugin.module.fetch({"secret": "s3cret"}, T0)
    headers = asked["calls"][0][1]["headers"]
    assert headers["X-Api-Key"] == "s3cret" and "Authorization" not in headers


def test_a_plugin_without_a_secret_sends_none(asked):
    plugin = make(secret=None)
    plugin.module.fetch({}, T0)
    assert list(asked["calls"][0][1]["headers"]) == ["Accept"]


def test_an_answer_that_is_not_json_fails_and_a_missing_secret_is_not_configured(asked):
    asked["answer"] = "<html>"
    with pytest.raises(http.HTTPFailed, match="not JSON"):
        make().module.fetch({"secret": "s"}, T0)
    assert make().configured() is False  # the secret named in the body is not set
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    assert make().configured() is True and make().secrets() == ["s3cret"]
    assert make(secret=None).configured() is True


def test_the_runner_saves_the_mapped_values_and_cuts_the_secret_from_an_error(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    runner = plugins.Runner([make()], clock=lambda: T0, used=lambda: set())
    for thread in runner.tick(T0):
        thread.join(5)
    assert store.plugin("pollen")[0] == {"today": 4, "tomorrow": 7.5}
    asked["answer"] = http.Offline("pollen: boom s3cret boom")
    for thread in runner.tick(T0 + timedelta(hours=2)):
        thread.join(5)
    entry = runner.status_of(runner.plugins["pollen"], T0 + timedelta(hours=2))
    assert entry["last_error"] == "Offline: pollen: boom *** boom" and store.plugin("pollen")[0]["today"] == 4


# --- old_after, the interval and on demand --------------------------------------------------------------------------

def test_old_after_is_the_body_s_or_twice_the_interval_or_six_hours():
    assert make(interval=600).old_after == timedelta(minutes=20) and make(interval=600).interval == timedelta(minutes=10)
    assert make(interval=600, old_after=3600).old_after == timedelta(hours=1)
    assert make(interval=None, old_after=7200).interval == timedelta(hours=1)  # old_after / 2
    assert make(interval=None).old_after == timedelta(hours=6) and make(interval=None).interval == timedelta(hours=3)
    assert make(interval=None).on_demand and not make(interval=600).on_demand
    assert make().kind == "config"


def test_data_is_old_by_old_after_in_the_status_and_the_notice(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    plugin = make(interval=None, old_after=3600)
    runner = plugins.Runner([plugin], clock=lambda: T0, used=lambda: {"pollen"})
    store.save_plugin("pollen", {"today": 1}, T0 - timedelta(minutes=50))
    assert runner.status(T0)[0]["old"] is False
    store.save_plugin("pollen", {"today": 1}, T0 - timedelta(minutes=70))
    entry = runner.status(T0)[0]
    assert entry["old"] is True and entry["kind"] == "config" and entry["idle"] is False
    assert "plug-in pollen: its data is old" in " ".join(text for text, *_ in notice.problems(T0, runner).values())


def test_an_on_demand_plugin_is_fetched_only_while_a_plan_uses_it_and_never_reported_old_while_idle(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    used = set()
    runner = plugins.Runner([make(interval=None, old_after=7200)], clock=lambda: T0, used=lambda: used)
    assert runner.tick(T0) == [] and asked["calls"] == []
    entry = runner.status(T0)[0]
    assert entry["idle"] is True and entry["on_demand"] is True
    assert not any("pollen" in text for text, *_ in notice.problems(T0, runner).values())
    used.add("pollen")
    for thread in runner.tick(T0):
        thread.join(5)
    assert len(asked["calls"]) == 1
    assert runner.tick(T0 + timedelta(minutes=30)) == []  # old_after / 2 = 1 hour
    for thread in runner.tick(T0 + timedelta(minutes=61)):
        thread.join(5)
    assert len(asked["calls"]) == 2


def test_a_plugin_with_an_interval_is_fetched_whether_a_plan_uses_it_or_not(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    runner = plugins.Runner([make()], clock=lambda: T0, used=lambda: set())
    for thread in runner.tick(T0):
        thread.join(5)
    assert len(asked["calls"]) == 1 and runner.status(T0)[0]["idle"] is False


def test_an_unreadable_store_counts_as_none_used(asked, monkeypatch):
    def broken():
        raise sqlite3.OperationalError("locked")
    runner = plugins.Runner([make(interval=None)], clock=lambda: T0, used=broken)
    assert runner.tick(T0) == []


def test_the_default_used_names_are_the_stored_plans(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    runner = plugins.Runner([make(interval=None)], clock=lambda: T0)
    assert runner.tick(T0) == []
    plan = {"screens": {"s1": {"kind": "screen", "template": "art-3-4-left", "blocks": [[{"block": "plain", "plugin": "pollen"}]]}}}
    with store.connect() as connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Main', ?)", (json.dumps(plan),))
    for thread in runner.tick(T0):
        thread.join(5)
    assert len(asked["calls"]) == 1


# --- put and remove -------------------------------------------------------------------------------------------------

def test_put_and_remove_change_the_running_runner_without_a_restart(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    runner = plugins.Runner([], clock=lambda: T0, used=lambda: set())
    runner.put(make())
    assert list(runner.plugins) == ["pollen"]
    for thread in runner.tick(T0):
        thread.join(5)
    assert runner.data("pollen")["data"] == {"today": 4, "tomorrow": 7.5}
    replaced = make(fields=[{"path": "daily.0.max", "key": "only"}])
    runner.put(replaced)
    assert runner.plugins["pollen"] is replaced and runner.tick(T0 + timedelta(seconds=1))  # fresh state: fetched at the next look
    assert runner.remove("pollen") is True and runner.plugins == {} and runner.remove("pollen") is False
    assert runner.data("pollen") is None and runner.tick(T0 + timedelta(hours=9)) == []


def test_a_fetch_that_finishes_after_its_plugin_was_removed_saves_nothing(monkeypatch):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    gate, started = threading.Event(), threading.Event()

    def slow(url, **kwargs):
        started.set()
        gate.wait(5)
        return b'{"daily": [{"max": 1}]}'
    monkeypatch.setattr(http, "request", slow)
    runner = plugins.Runner([make()], clock=lambda: T0, used=lambda: set())
    threads = runner.tick(T0)
    assert started.wait(5)
    runner.remove("pollen")
    gate.set()
    threads[0].join(5)
    assert store.plugin("pollen") is None


def test_an_id_a_folder_plugin_holds_is_refused_by_put_and_remove(folder_plugin):
    runner = plugins.Runner([folder_plugin], clock=lambda: T0)
    clash = configured.ConfiguredPlugin(folder_plugin.name, configured.check(body(), resolve=False))
    with pytest.raises(ValueError, match="plug-in folder"):
        runner.put(clash)
    with pytest.raises(ValueError, match="plug-in folder"):
        runner.remove(folder_plugin.name)
    assert runner.plugins[folder_plugin.name] is folder_plugin


@pytest.fixture
def folder_plugin():
    return next(plugin for plugin in plugins.discover() if plugin.name == "hallway")


def test_load_skips_a_folder_id_and_a_body_that_no_longer_passes():
    rows = [{"id": "pollen", "body": body()}, {"id": "hallway", "body": body()}, {"id": "bad", "body": {"name": "x"}}]
    assert [plugin.name for plugin in configured.load(rows, taken={"hallway"})] == ["pollen"]


def test_the_runner_starts_with_the_stored_config_plugins():
    store.save_config_plugin("pollen", configured.check(body(), resolve=False))
    from fastapi import FastAPI

    from wandbild import app as app_module
    holder = FastAPI()
    runner = app_module.start_plugins(holder)
    assert runner.plugins["pollen"].kind == "config" and runner.plugins["hallway"].kind == "standard"
    assert runner.plugins["calendars"].kind == "standard" and runner.plugins["vault"].kind == "standard"


# --- the store ----------------------------------------------------------------------------------------------------

def test_a_config_plugin_is_saved_replaced_listed_and_deleted_with_its_data():
    saved = store.save_config_plugin("pollen", configured.check(body(), resolve=False))
    assert saved["id"] == "pollen" and saved["body"]["name"] == "Pollen" and saved["created_at"] == saved["updated_at"]
    store.save_plugin("pollen", {"today": 1}, T0)
    again = store.save_config_plugin("pollen", configured.check(body(name="Pollen 2"), resolve=False))
    assert again["created_at"] == saved["created_at"] and again["body"]["name"] == "Pollen 2"
    assert [item["id"] for item in store.config_plugins()] == ["pollen"] and store.config_plugin("none") is None
    assert store.delete_config_plugin("pollen") is True and store.plugin("pollen") is None
    assert store.delete_config_plugin("pollen") is False and store.config_plugins() == []


def test_a_damaged_row_hides_no_other():
    store.save_config_plugin("good", configured.check(body(), resolve=False))
    with store.connect() as connection:
        connection.execute("INSERT INTO config_plugins(id, body, created_at, updated_at) VALUES ('bad', '{nope', 'x', 'x')")
    assert [item["id"] for item in store.config_plugins()] == ["good"]


def test_plugins_used_reads_areas_and_blocks_of_every_plan_and_skips_a_plan_it_cannot_read(monkeypatch):
    from wandbild import templates
    real = templates.load
    monkeypatch.setattr(templates, "load", lambda tid, connection=None: {"area": "hallway"} if tid == "area-one" else real(tid, connection))
    plans = {
        "A": {"screens": {"s1": {"kind": "screen", "template": "area-one", "blocks": []},
                          "s2": {"kind": "screen", "template": "art-3-4-left", "blocks": [[{"block": "plain", "plugin": "pollen"}, {"block": "weather"}]]}}},
        "B": {"screens": {"s3": {"kind": "screen", "template": "my-99", "blocks": "x"}, "s4": "x"}},
    }
    with store.connect() as connection:
        for name, plan in plans.items():
            connection.execute("INSERT INTO playlists(name, body) VALUES (?, ?)", (name, json.dumps(plan)))
        connection.execute("INSERT INTO playlists(name, body) VALUES ('C', '{broken')")
    assert store.plugins_used() == {"hallway", "pollen"}


def test_config_store_knows_the_secret_name_a_config_plugin_names():
    assert "PLUGIN_POLLEN_KEY" not in config_store.known({})
    names = config_store.known({"pollen": make()})
    assert names["PLUGIN_POLLEN_KEY"] == ["pollen"]
    assert config_store.entry("PLUGIN_POLLEN_KEY", {"pollen": make()})["used_by"] == [{"plugin": "pollen", "stopped": True}]


# --- the review's findings ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["TELEGRAM_BOT_TOKEN", "HA_TOKEN", "PATH", "POLLEN_KEY", "PLUGIN_"])
def test_a_config_plugin_can_name_only_its_own_kind_of_secret(name):
    with pytest.raises(configured.ConfigError, match="secret"):
        configured.check(body(secret=name), resolve=False)


def test_a_literal_private_address_is_refused_also_without_a_name_lookup():
    with pytest.raises(configured.ConfigError, match="private or loopback"):
        configured.check(body(url="https://127.0.0.1/x"), resolve=False)
    assert configured.load([{"id": "pollen", "body": body(url="https://10.0.0.5/x")}]) == []


def test_not_a_number_the_api_cannot_send_and_not_a_unicode_digit(asked):
    asked["answer"] = '{"daily": [{"max": NaN}]}'
    with pytest.raises(http.HTTPFailed, match="not JSON"):
        make().module.fetch({"secret": "s"}, T0)
    assert configured.pick({"a": [1, 2]}, "a.²") is None


def test_the_folder_names_include_every_folder_and_taken_ones_are_left_out():
    from wandbild import plugins
    assert {"calendars", "hallway", "vault"} <= set(plugins.folder_names())
    assert configured.load([{"id": "hallway", "body": body()}], taken=set(plugins.folder_names())) == []


def test_an_unreadable_table_means_no_config_plugins_not_an_app_that_cannot_start(monkeypatch):
    import sqlite3

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(store, "config_plugins", broken)
    assert configured.load() == []


def test_deleting_a_name_no_config_plugin_holds_keeps_a_folder_plugins_data():
    store.save_plugin("hallway", {"x": 1}, T0)
    assert store.delete_config_plugin("hallway") is False
    assert store.plugin("hallway") is not None


def test_replacing_a_config_plugin_forgets_what_the_old_definition_fetched():
    from wandbild import plugins
    runner = plugins.Runner([make()])
    store.save_plugin("pollen", {"today": 1}, T0)
    runner.put(make(url="https://other.example.org/x"))
    assert store.plugin("pollen") is None


def test_an_old_plugin_that_goes_idle_is_unread_so_the_notice_never_calls_it_fixed(asked):
    config_store.put_secret("PLUGIN_POLLEN_KEY", "s3cret")
    used = {"pollen"}
    runner = plugins.Runner([make(interval=None, old_after=7200)], clock=lambda: T0, used=lambda: used)
    for thread in runner.tick(T0):
        thread.join(5)
    used.clear()
    later = T0 + timedelta(hours=3)
    unread = set()
    assert notice.problems(later, runner, unread=unread) == {} or not any("pollen" in text for text, *_ in notice.problems(later, runner).values())
    assert "plugin:pollen:old" in unread
