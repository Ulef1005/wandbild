"""One resolver for settings and secrets (#7 slices 1 and 2): table, then env; encrypted; never in a GET."""
import os
import re
import stat

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from wandbild import config_store, notice, store
from wandbild.app import app
from wandbild.plugins import calendars, discover

SENTINEL = "s3ntinel-VALUE-9f2c"
ADMIN = {"Authorization": "Bearer test-token"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "SOME_NAME"):
        monkeypatch.delenv(name, raising=False)
    store.migrate()


def test_a_value_comes_from_the_table_else_the_environment(monkeypatch):
    assert config_store.get("SOME_NAME") is None and config_store.state("SOME_NAME") == "missing"
    monkeypatch.setenv("SOME_NAME", "from-env")
    assert config_store.get("SOME_NAME") == "from-env" and config_store.state("SOME_NAME") == "set"
    config_store.put_secret("SOME_NAME", "from-secret")
    assert config_store.get("SOME_NAME") == "from-secret"
    config_store.delete_secret("SOME_NAME")
    config_store.put_setting("SOME_NAME", "from-settings")
    assert config_store.get("SOME_NAME") == "from-settings"
    config_store.delete_setting("SOME_NAME")
    assert config_store.get("SOME_NAME") == "from-env"


def test_state_tells_set_missing_and_set_by_pairing():
    config_store.put_secret("SOME_NAME", "x", source="pairing")
    assert config_store.state("SOME_NAME") == "pairing"
    config_store.put_secret("SOME_NAME", "y")
    assert config_store.state("SOME_NAME") == "set"
    config_store.delete_secret("SOME_NAME")
    assert config_store.state("SOME_NAME") == "missing"


def test_no_database_yet_falls_back_to_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DB", str(tmp_path / "none.db"))
    monkeypatch.setenv("SOME_NAME", "env")
    assert config_store.get("SOME_NAME") == "env" and not (tmp_path / "none.db").exists()


def test_the_database_file_holds_no_sentinel_and_the_key_file_is_0600():
    config_store.put_secret("HA_LONG_LIVED_TOKEN", SENTINEL)
    with store.connect() as connection:
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert SENTINEL.encode() not in store.database_path().read_bytes()
    for wal in store.database_path().parent.glob(f"{store.database_path().name}-*"):
        assert SENTINEL.encode() not in wal.read_bytes()
    assert stat.S_IMODE(os.stat(config_store.key_path()).st_mode) == 0o600
    assert config_store.get("HA_LONG_LIVED_TOKEN") == SENTINEL


def test_a_changed_key_file_reads_as_missing_not_as_a_crash():
    config_store.put_secret("SOME_NAME", SENTINEL)
    config_store.key_path().write_bytes(b"A" * 43 + b"=")
    assert config_store.get("SOME_NAME") is None  # not even an environment value stands in for the lost one
    with pytest.raises(config_store.Unreadable):
        config_store.state("SOME_NAME")


@pytest.mark.parametrize("name", ["", "1a", "a b", "a-b", "x" * 65, None, 5])
def test_bad_names_are_refused(name):
    with pytest.raises(config_store.ConfigError):
        config_store.put_secret(name, "v")


@pytest.mark.parametrize("value", ["", "   ", "a\nb", "x" * 5000, None, "\ud800"])
def test_bad_values_are_refused(value):
    with pytest.raises(config_store.ConfigError):
        config_store.put_secret("SOME_NAME", value)


def test_ha_url_set_in_the_table_reaches_the_calendar_check():
    assert not calendars.ready({"kind": "ha", "name": "x", "entity": "calendar.x"})
    config_store.put_setting("HA_URL", "http://127.0.0.1:1")
    config_store.put_secret("HA_LONG_LIVED_TOKEN", SENTINEL)
    assert calendars.ready({"kind": "ha", "name": "x", "entity": "calendar.x"})


def test_a_calendar_link_from_the_table_is_used():
    config_store.put_secret("MY_CAL_URL", "https://example.org/cal.ics")
    assert calendars._https({"name": "x", "url_env": "MY_CAL_URL"}) == "https://example.org/cal.ics"


def test_a_plugin_secret_held_in_the_table_is_cut_from_error_texts():
    plugin = next(item for item in discover() if any(setting.secret for setting in item.manifest.settings))
    setting = next(item for item in plugin.manifest.settings if item.secret)
    config_store.put_secret(plugin.manifest.env_name(setting), SENTINEL)
    assert SENTINEL in plugin.secrets() and plugin.values()[setting.key] == SENTINEL


def test_telegram_settings_from_the_table_make_a_notifier():
    assert notice.from_env() is None
    config_store.put_secret("TELEGRAM_BOT_TOKEN", "123:abc")
    config_store.put_setting("TELEGRAM_CHAT_ID", "42")
    assert notice.from_env() is not None


def test_the_sentinel_is_in_no_get_under_api_v1():
    config_store.put_secret("HA_LONG_LIVED_TOKEN", SENTINEL)
    config_store.put_secret("TELEGRAM_BOT_TOKEN", SENTINEL)
    config_store.put_setting("HA_URL", "http://127.0.0.1:1")
    seen = 0
    with TestClient(app) as client:
        for route in app.routes:
            if isinstance(route, APIRoute) and route.path.startswith("/api/v1") and "GET" in route.methods:
                url = re.sub(r"\{[a-z_]+\}", "1", route.path)
                response = client.get(url, headers=ADMIN)
                seen += response.status_code == 200
                assert SENTINEL not in response.text, route.path
    assert seen > 8


def test_the_key_file_is_never_half_written_and_a_loser_keeps_the_winners_key():
    config_store.put_secret("SOME_NAME", SENTINEL)
    first = config_store.key_path().read_bytes()
    config_store._make_key(config_store.key_path())  # a second maker: the file stays
    assert config_store.key_path().read_bytes() == first
    assert not list(config_store.key_path().parent.glob("*.part"))


def test_a_locked_or_damaged_store_answers_not_set_not_the_old_environment_value(monkeypatch):
    monkeypatch.setenv("SOME_NAME", "old-env-value")
    config_store.put_secret("SOME_NAME", "new")

    def broken(*args, **kwargs):
        raise config_store.sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(config_store.store, "connect", broken)
    assert config_store.get("SOME_NAME") is None
    with pytest.raises(config_store.Unreadable):
        config_store.state("SOME_NAME")


def test_an_undecryptable_secret_hides_the_environment_value(monkeypatch):
    monkeypatch.setenv("SOME_NAME", "old-env-token")
    config_store.put_secret("SOME_NAME", "rotated")
    config_store.key_path().write_bytes(b"A" * 43 + b"=")
    assert config_store.get("SOME_NAME") is None


def test_a_name_that_holds_a_secret_is_never_saved_as_a_plain_setting():
    config_store.put_secret("SOME_NAME", SENTINEL)
    with pytest.raises(config_store.ConfigError):
        config_store.put_setting("SOME_NAME", "plain")


def test_a_setting_blocks_a_secret_of_the_same_name():
    config_store.put_setting("SOME_NAME", "plain")
    with pytest.raises(config_store.ConfigError):
        config_store.put_secret("SOME_NAME", "v")


def test_two_key_makers_in_one_process_both_leave_a_key():
    import threading
    errors = []

    def make():
        try:
            config_store._make_key(config_store.key_path())
        except Exception as error:  # noqa: BLE001
            errors.append(error)
    threads = [threading.Thread(target=make) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors and len(config_store.key_path().read_bytes().strip()) == 44
    assert not list(config_store.key_path().parent.glob("*.part"))


def test_del_and_c1_characters_are_refused():
    for value in ("a\x7fb", "a\x85b"):
        with pytest.raises(config_store.ConfigError):
            config_store.put_secret("SOME_NAME", value)


def test_whitespace_at_the_edges_is_refused_not_trimmed():
    for value in (" a", "a ", "a\n"):
        with pytest.raises(config_store.ConfigError):
            config_store.put_secret("SOME_NAME", value)


def test_writes_without_a_store_raise_config_error_and_make_no_file(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_DB", str(tmp_path / "none.db"))
    for call in (lambda: config_store.put_secret("SOME_NAME", "v"), lambda: config_store.delete_secret("SOME_NAME"),
                 lambda: config_store.put_setting("SOME_NAME", "v")):
        with pytest.raises(config_store.ConfigError):
            call()
    assert not (tmp_path / "none.db").exists()
