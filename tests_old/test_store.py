import json
import sqlite3
from datetime import datetime

import pytest

from wandbild import playlist, store


def test_fresh_database(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)


def test_unknown_schema_refuses_start(isolated_db):
    with sqlite3.connect(isolated_db) as connection:
        connection.execute(f"PRAGMA user_version={len(store.MIGRATIONS) + 1}")
    with pytest.raises(RuntimeError, match="Unknown database schema"):
        store.migrate()


def test_rows_survive_repeat_migration(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES (?, ?)", ("Example", "{}"))
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        assert connection.execute("SELECT name, body FROM playlists").fetchall() == [("Example", "{}")]


def test_migrations_cannot_commit_the_runner_transaction(isolated_db, monkeypatch):
    def scripted(connection):
        connection.executescript("CREATE TABLE extra(id INTEGER);")

    monkeypatch.setattr(store, "MIGRATIONS", [store.migration_1, scripted])
    with pytest.raises(AttributeError):
        store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        # Nothing of the failed run is kept: migration 1 rolled back with it.
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='items'").fetchone() is None


# --- the data model --------------------------------------------------------------------------------------

import json  # noqa: E402
import pathlib  # noqa: E402
from datetime import date  # noqa: E402

from wandbild import playlist  # noqa: E402

SLOT_START = "2026-12-14T06:00:00+01:00"


def seeded():
    store.migrate()
    body = playlist.load_sample()
    store.seed({"playlists": {"home": body},
                "tvs": [{"name": "living room", "address": "192.0.2.10", "model": "QE55LS03B", "adapter": "frame-2022",
                         "resolution": "3840x2160", "playlist": "home"}]})
    return store.tvs()[0]["id"]


def connect_raw(path):
    return closing_commit(sqlite3.connect(path))


class closing_commit:
    """A raw connection that commits and closes on leaving the block (sqlite3's own one only commits)."""

    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        return self.connection

    def __exit__(self, *exc):
        with self.connection:
            pass
        self.connection.close()


def test_a_v1_database_reaches_the_newest_version(isolated_db, monkeypatch):
    oldest = store.MIGRATIONS[:1]
    with monkeypatch.context() as v1:
        v1.setattr(store, "MIGRATIONS", oldest)
        store.migrate()
    with connect_raw(isolated_db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(oldest)
    store.migrate()
    assert store.health() == len(store.MIGRATIONS)


def test_the_template_items_table_is_gone(isolated_db):
    store.migrate()
    with connect_raw(isolated_db) as connection:
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='items'").fetchone() is None
    assert store.health() == len(store.MIGRATIONS)


def test_a_v2_database_loses_items_and_keeps_its_rows(isolated_db, monkeypatch):
    with monkeypatch.context() as v2:
        v2.setattr(store, "MIGRATIONS", store.MIGRATIONS[:2])
        store.migrate()
    with connect_raw(isolated_db) as connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('kept', '{}')")
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='items'").fetchone() is not None
    store.migrate()
    with connect_raw(isolated_db) as connection:
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='items'").fetchone() is None
        assert connection.execute("SELECT name FROM playlists").fetchall() == [("kept",)]


def test_migration_3_runs_when_items_was_dropped_by_hand(isolated_db, monkeypatch):
    with monkeypatch.context() as v2:
        v2.setattr(store, "MIGRATIONS", store.MIGRATIONS[:2])
        store.migrate()
    with connect_raw(isolated_db) as connection:
        connection.execute("DROP TABLE items")
    store.migrate()
    assert store.health() == len(store.MIGRATIONS)


def test_health_fails_on_an_unmigrated_database(isolated_db):
    with pytest.raises(RuntimeError, match="schema version 0"):
        store.health()


def test_every_connection_syncs_fully(isolated_db, monkeypatch):
    seen = []
    real = store.connect

    def recording(path=None):
        connection = real(path)
        seen.append(connection.execute("PRAGMA synchronous").fetchone()[0])
        return connection

    monkeypatch.setattr(store, "connect", recording)
    store.migrate()
    store.health()
    assert seen == [2, 2]  # FULL in migrate() and in health()
    with connect_raw(isolated_db) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_conftest_refuses_state_under_the_real_data_dir():
    import conftest

    with pytest.raises(RuntimeError, match="APP_STATE"):
        conftest.assert_safe(str(conftest.REAL_DATA / "wandbild"))


def test_state_dir_is_isolated(isolated_db, tmp_path):
    assert store.state_dir() == tmp_path / "state"


def test_everything_survives_a_restart(isolated_db):
    tv = seeded()
    store.record_picture(tv, "MY_F0001", "school-morning", "Early", SLOT_START, "ab" * 32, "pictures/a.jpg",
                         "2026-12-14T06:00:04+01:00")
    store.log(at="2026-12-14T06:00:05+01:00", tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
              action="check", screen_expected="school-morning", tv_state="ART", tv_content_id="MY_F0001",
              tv_screen="school-morning", result="ok")
    with connect_raw(store.database_path()) as connection:
        connection.execute("UPDATE tvs SET art_before='SAM-S0042' WHERE id=?", (tv,))
        connection.execute("INSERT INTO plugin_data VALUES ('hallway', '{\"t\": 4}', '2026-12-14T05:50:00+01:00')")
        connection.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at, retired_at) VALUES ('c1', '{}', 'aa', '2026-12-01', NULL)")
        connection.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at, retired_at) VALUES ('c2', '{}', 'bb', '2026-12-01', '2026-12-08')")
    store.migrate()  # a restart runs the migrations again
    [row] = store.tvs()
    assert (row["name"], row["address"], row["model"], row["adapter"], row["resolution"], row["art_before"]) == (
        "living room", "192.0.2.10", "QE55LS03B", "frame-2022", "3840x2160", "SAM-S0042")
    assert row["playlist"] == playlist.load_sample()
    assert store.own_ids(tv) == ["MY_F0001"]
    with connect_raw(store.database_path()) as connection:
        assert connection.execute("SELECT screen, slot, slot_start, uploaded_at, deleted_at FROM pictures").fetchall() \
            == [("school-morning", "Early", SLOT_START, "2026-12-14T06:00:04+01:00", None)]
        assert connection.execute("SELECT action, tv_screen, result, reason, help FROM log").fetchall() == [
            ("check", "school-morning", "ok", None, 0)]
        assert connection.execute("SELECT plugin, data, fetched_at FROM plugin_data").fetchall() == [
            ("hallway", '{"t": 4}', "2026-12-14T05:50:00+01:00")]
        assert connection.execute("SELECT card_id, retired_at FROM vault_cards ORDER BY card_id").fetchall() == [
            ("c1", None), ("c2", "2026-12-08")]


class FakeArtStore:
    """The TV's art store: delete() removes what it is given, as the real TV does."""

    def __init__(self, ids):
        self.ids = set(ids)

    def delete(self, ids):
        self.ids -= set(ids)


def test_only_our_own_ids_can_be_deleted(isolated_db):
    tv = seeded()
    store.seed({"tvs": [{"name": "kitchen", "address": "192.0.2.12", "model": "QE32LS03B", "adapter": "frame-2022",
                         "resolution": "1920x1080", "playlist": "home"}]})
    kitchen = store.tvs()[1]["id"]
    store.record_picture(tv, "MY_F0001", "school-morning", "Early", SLOT_START, "ab", "a.jpg", SLOT_START)
    store.record_picture(kitchen, "MY_F0002", "school-morning", "Early", SLOT_START, "ab", "b.jpg", SLOT_START)
    # SAM-S0042: the TV's own art, never uploaded by us; MY_F0002 is ours, but on the other TV.
    living_room = FakeArtStore({"MY_F0001", "SAM-S0042", "MY_F0002"})
    deletable = store.own_ids(tv)
    living_room.delete(deletable)
    store.mark_deleted(tv, deletable, "2026-12-14T08:00:00+01:00")
    assert living_room.ids == {"SAM-S0042", "MY_F0002"}
    assert store.own_ids(tv) == []
    assert store.own_ids(kitchen) == ["MY_F0002"]


def test_seed_updates_by_name_and_refuses_a_broken_file(isolated_db, tmp_path, monkeypatch, capsys):
    tv = seeded()
    data = {"tvs": [{"name": "living room", "address": "192.0.2.11", "model": "QE55LS03B", "adapter": "frame-2022",
                     "resolution": "3840x2160", "playlist": "home"}]}
    file = tmp_path / "seed.json"
    file.write_text(json.dumps(data))
    assert store.main(["seed", str(file)]) == 0
    assert [(row["id"], row["address"]) for row in store.tvs()] == [(tv, "192.0.2.11")]
    with pytest.raises(ValueError, match="no playlist"):
        store.seed({"tvs": [dict(data["tvs"][0], name="kitchen", playlist="none")]})
    with pytest.raises(ValueError, match="slots"):
        store.seed({"playlists": {"bad": dict(playlist.load_sample(), slots=[])}})
    assert len(store.tvs()) == 1


def test_seed_is_all_or_nothing(isolated_db):
    seeded()
    with pytest.raises(ValueError, match="no playlist"):
        store.seed({"playlists": {"second": playlist.load_sample()},
                    "tvs": [{"name": "kitchen", "address": "192.0.2.12", "model": "m", "adapter": "frame-2022",
                             "resolution": "3840x2160", "playlist": "missing"}]})
    with connect_raw(store.database_path()) as connection:
        assert connection.execute("SELECT name FROM playlists").fetchall() == [("home",)]


@pytest.mark.parametrize("change", [
    {"slots": []},
    {"slots": [{"slot": "Early", "start": "08:00"}, {"slot": "Day", "start": "06:00"}]},
    {"screens": {}},
    {"playlist": {"School day": {}}},
])
def test_a_playlist_that_does_not_resolve_is_refused(isolated_db, change):
    store.migrate()
    with pytest.raises(ValueError):
        store.seed({"playlists": {"bad": dict(playlist.load_sample(), **change)}})


def test_seed_command_reports_a_broken_file(isolated_db, tmp_path, capsys):
    file = tmp_path / "seed.json"
    file.write_text("{not json")
    assert store.main(["seed", str(file)]) == 1
    assert store.main(["seed", str(tmp_path / "missing.json")]) == 1
    for shape in ('{"playlists": ["a"]}', '{"tvs": {"a": 1}}', '["a"]'):
        file.write_text(shape)
        assert store.main(["seed", str(file)]) == 1
    assert "no TV or playlist written" in capsys.readouterr().err


def test_recording_a_picture_twice_keeps_one_row(isolated_db):
    tv = seeded()
    for _ in range(2):
        store.record_picture(tv, "MY_F0001", "school-morning", "Early", SLOT_START, "ab", "a.jpg", SLOT_START)
    assert store.own_ids(tv) == ["MY_F0001"]


def test_log_refuses_unknown_fields_and_times_without_offset(isolated_db):
    tv = seeded()
    with pytest.raises(TypeError, match="unknown log fields"):
        store.log(at=SLOT_START, tv_id=tv, colour="red")
    with pytest.raises(ValueError, match="without offset"):
        store.log(at="2026-12-14T06:00:00", tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
                  action="check", result="ok")


def log_day(tv, day, *rows):
    slot_start = f"{day}T06:00:00+01:00"
    for minute, action, tv_screen, extra in rows:
        store.log(at=f"{day}T06:{minute:02d}:00+01:00", tv_id=tv, slot="Early", slot_start=slot_start,
                  day_type="School day", action=action, screen_expected="school-morning", tv_screen=tv_screen,
                  result=extra.pop("result", "ok"), **extra)


def test_measure_reads_the_log_alone(isolated_db):
    tv = seeded()
    log_day(tv, "2026-12-14", (0, "upload", None, {}), (1, "check", "school-morning", {}))
    log_day(tv, "2026-12-15", (1, "check", "art", {"result": "mismatch"}), (9, "check", "school-morning", {}))
    log_day(tv, "2026-12-16", (1, "check", "art", {"result": "mismatch"}), (40, "check", "off", {"result": "mismatch"}))
    log_day(tv, "2026-12-17", (0, "skip", None, {"reason": store.NORMAL_TV, "result": "skipped"}),
            (30, "check", "school-morning", {}))
    log_day(tv, "2026-12-18", (2, "check", "school-morning", {}), (20, "select", None, {"help": True}))
    store.log(at="2026-12-21T05:58:00+01:00", tv_id=tv, slot="Early", slot_start="2026-12-21T06:00:00+01:00",
              day_type="School day", action="check", screen_expected="school-morning", tv_screen="school-morning",
              result="ok")  # before the slot's start: does not count
    assert store.measure(date(2026, 12, 14), tv) == {"result": "on_time", "help": False}
    assert store.measure(date(2026, 12, 15), tv) == {"result": "late", "help": False}
    assert store.measure(date(2026, 12, 16), tv) == {"result": "missed", "help": False}
    assert store.measure(date(2026, 12, 17), tv) == {"result": "skipped_normal_tv", "help": False}
    assert store.measure(date(2026, 12, 18), tv) == {"result": "on_time", "help": True}
    assert store.measure(date(2026, 12, 19), tv) is None  # nothing logged that day
    assert store.measure(date(2026, 12, 21), tv) == {"result": "missed", "help": False}
    with connect_raw(store.database_path()) as connection:  # a row written outside log(), without offset
        connection.execute(
            "INSERT INTO log(at, tv_id, slot, slot_start, day_type, action, result) "
            "VALUES ('2026-12-14T06:30:00', ?, 'Early', '2026-12-14T06:00:00+01:00', 'School day', 'check', 'ok')",
            (tv,))
    assert store.measure(date(2026, 12, 14), tv) == {"result": "on_time", "help": False}


def test_a_screen_of_ours_needs_its_page():
    import json
    from wandbild import playlist as playlist_module
    body = json.loads(json.dumps(playlist_module.load_sample()))
    for key in ("template", "blocks", "word"):
        body["screens"]["tomorrow"].pop(key)
    with pytest.raises(ValueError, match="tomorrow needs exactly one of html and template"):
        store.check_playlist(body)
    body["screens"]["tomorrow"]["html"] = "design/screens/09-evening/light-1920-evening.html"
    store.check_playlist(body)


@pytest.mark.parametrize("page", ["/design/screens/02-school-morning/light-1920.html", "   ",
                                  "design/screens/nothing.html", "../etc/hosts"])
def test_a_page_the_renderer_cannot_open_is_refused(page):
    import json
    from wandbild import playlist as playlist_module
    body = json.loads(json.dumps(playlist_module.load_sample()))
    for key in ("template", "blocks", "word"):  # else "exactly one of html and template" refuses it first
        body["screens"]["tomorrow"].pop(key)
    body["screens"]["tomorrow"]["html"] = page
    with pytest.raises(ValueError, match="tomorrow") as refused:
        store.check_playlist(body)
    assert "exactly one" not in str(refused.value)


def test_a_screen_id_is_a_plain_name():
    import json
    from wandbild import playlist as playlist_module
    body = json.loads(json.dumps(playlist_module.load_sample()))
    body["screens"]["../up"] = body["screens"]["tomorrow"]
    with pytest.raises(ValueError, match="screen id"):
        store.check_playlist(body)


def test_a_relative_state_folder_is_made_absolute(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_STATE", "rel")
    assert store.state_dir() == (tmp_path / "rel").resolve()


@pytest.mark.parametrize("plan", [{"children": "Clara"}, {"rules": [{"type": "day-off", "calendar": "familie"}]},
                                  {"calendars": [{"name": "x", "kind": "ical", "url_env": "HA_LONG_LIVED_TOKEN"}]}])
def test_a_plan_with_day_type_keys_is_tolerated_and_not_read(plan):
    """The calendars, rules and children live house-wide (#11): a stored plan may still carry them."""
    body = dict(json.loads((pathlib.Path(__file__).parent.parent / "wandbild" / "sample_playlist.json").read_text()), **plan)
    store.check_playlist(body)


def test_no_house_row_means_the_defaults(isolated_db):
    store.migrate()
    assert store.house_rules() == {}
    from wandbild import calendars, daytype
    assert calendars.config()[:2] == (calendars.DEFAULT_SOURCES, daytype.DEFAULT_RULES)


def test_the_house_rules_are_saved_in_one_row(isolated_db):
    store.migrate()
    weekend = {"type": "weekend", "weekdays": [6, 7]}
    store.put_house_rules({"rules": [weekend]})
    store.put_house_rules({"rules": [weekend, {"type": "day-off", "calendar": "familie"}]})
    assert store.house_rules() == {"rules": [weekend, {"type": "day-off", "calendar": "familie"}]}
    with sqlite3.connect(isolated_db) as connection:
        assert connection.execute("SELECT count(*) FROM daytypes").fetchone()[0] == 1


def test_migration_5_copies_the_rules_and_calendars_of_the_first_live_plan(isolated_db):
    with sqlite3.connect(isolated_db) as connection:
        for number in range(4):
            store.MIGRATIONS[number](store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=4")
        plan = {"weekdays": ["School day"] * 7, "rules": [{"type": "weekend", "weekdays": [6, 7]}],
                "calendars": [{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}], "children": ["Clara"]}
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Living plan', ?)", (json.dumps(plan),))
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) "
                           "VALUES ('Living', '192.168.1.9', 'M', 'a', '3840x2160', 1)")
    store.migrate()
    assert store.house_rules() == {"rules": plan["rules"], "calendars": plan["calendars"]}  # children are not copied


def test_migration_5_leaves_the_defaults_when_the_plan_keys_disagree(isolated_db):
    """calendars without the rules that name them: the calendars plug-in would refuse the row, so none is written."""
    with sqlite3.connect(isolated_db) as connection:
        for number in range(4):
            store.MIGRATIONS[number](store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=4")
        plan = {"calendars": [{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}]}
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Living plan', ?)", (json.dumps(plan),))
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) "
                           "VALUES ('Living', '192.168.1.9', 'M', 'a', '3840x2160', 1)")
    store.migrate()
    assert store.house_rules() == {}


def test_migration_5_ignores_the_plan_of_a_retired_display_and_bad_json(isolated_db):
    with sqlite3.connect(isolated_db) as connection:
        for number in range(4):
            store.MIGRATIONS[number](store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=4")
        rules = json.dumps({"rules": [{"type": "weekend", "weekdays": [6, 7]}]})
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Old', ?)", (rules,))
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id, retired_at) "
                           "VALUES ('Gone', '192.168.1.8', 'M', 'a', '3840x2160', 1, '2026-12-01T00:00:00+01:00')")
    store.migrate()
    assert store.house_rules() == {}


@pytest.mark.parametrize("body", [[1], {}, {"calendars": {}}, {"rules": [{"type": "nonsense"}]}])
def test_put_house_rules_refuses_what_the_calendars_refuse(isolated_db, body):
    store.migrate()
    with pytest.raises(ValueError):
        store.put_house_rules(body)
    assert store.house_rules() == {}


def test_put_house_rules_keeps_only_calendars_and_rules(isolated_db):
    store.migrate()
    store.put_house_rules({"rules": [{"type": "weekend", "weekdays": [6, 7]}], "children": ["Clara"], "x": 1})
    assert store.house_rules() == {"rules": [{"type": "weekend", "weekdays": [6, 7]}]}


def _v3_database(path):
    """A database as the deployed instance has it: migrations 1 to 3 applied, with a TV in it."""
    with sqlite3.connect(path) as connection:
        for number in range(3):
            store.MIGRATIONS[number](store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=3")
        connection.execute(
            "INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', '192.168.1.9', 'M', 'a', '3840x2160')"
        )


def _caller(connection, name, role="admin", token="t", revoked=None, tv_id=None, person_id=None):
    connection.execute(
        "INSERT INTO callers(name, role, token_sha256, person_id, tv_id, created_at, revoked_at) VALUES (?,?,?,?,?,?,?)",
        (name, role, token, person_id, tv_id, "2026-12-12T10:00:00+01:00", revoked),
    )


def test_v3_database_migrates_to_the_latest(isolated_db):
    _v3_database(isolated_db)
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)
        assert connection.execute("SELECT name, retired_at FROM tvs").fetchall() == [("Living", None)]
        assert connection.execute("SELECT count(*) FROM daytypes").fetchone()[0] == 0
        for table in ("callers", "people", "secrets", "settings"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_a_name_is_unique_among_live_callers_only(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        _caller(connection, "ha", token="a", revoked="2026-12-12T11:00:00+01:00")
        _caller(connection, "ha", token="b")
        with pytest.raises(sqlite3.IntegrityError):
            _caller(connection, "ha", token="c")
        _caller(connection, "ha", token="d", revoked="2026-12-12T12:00:00+01:00")  # two revoked ones may share it


def test_a_token_hash_is_unique(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        _caller(connection, "one", token="same")
        with pytest.raises(sqlite3.IntegrityError):
            _caller(connection, "two", token="same")


def test_a_display_caller_needs_a_tv_and_no_person(isolated_db):
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('Living', 'a', 'm', 'x', 'r')")
        connection.execute("INSERT INTO people(name, kind, created_at) VALUES ('Anna', 'adult', 'now')")
        _caller(connection, "living", role="display", token="d", tv_id=1)
        with pytest.raises(sqlite3.IntegrityError):  # display without a tv
            _caller(connection, "d2", role="display", token="e")
        with pytest.raises(sqlite3.IntegrityError):  # display with a person
            _caller(connection, "d3", role="display", token="f", tv_id=1, person_id=1)
        with pytest.raises(sqlite3.IntegrityError):  # a tv on a non-display role
            _caller(connection, "a1", role="family", token="g", tv_id=1)
        with pytest.raises(sqlite3.IntegrityError):  # an unknown role
            _caller(connection, "a2", role="root", token="h")
        _caller(connection, "anna", role="family", token="i", person_id=1)


def test_slots_per_day_type_need_free_day_and_ascending_starts():
    plan = playlist.load_sample()
    store.check_playlist(dict(plan, slots={"Free day": plan["slots"], "School day": plan["slots"]}))
    with pytest.raises(ValueError, match="Free day"):
        store.check_playlist(dict(plan, slots={"School day": plan["slots"]}))
    backwards = list(reversed(plan["slots"]))
    with pytest.raises(ValueError, match="School day need distinct"):
        store.check_playlist(dict(plan, slots={"Free day": plan["slots"], "School day": backwards}))


def test_a_column_or_map_without_free_day_is_refused():
    plan = json.loads(json.dumps(playlist.load_sample()))
    del plan["playlist"]["Free day"]
    with pytest.raises(ValueError, match="Free day"):
        store.check_playlist(plan)
    plan = json.loads(json.dumps(playlist.load_sample()))
    plan["playlist"]["School day"]["Evening"] = {"School day": "tomorrow"}
    with pytest.raises(ValueError, match="needs Free day"):
        store.check_playlist(plan)


def test_a_screen_without_the_keys_the_plan_reads_is_refused():
    plan = json.loads(json.dumps(playlist.load_sample()))
    del plan["screens"]["tomorrow"]["picture"]
    with pytest.raises(ValueError, match="picture"):
        store.check_playlist(plan)


def _template_plan(**screen):
    plan = json.loads(json.dumps(playlist.load_sample()))
    plan["screens"]["tomorrow"] = {"kind": "screen", "title": "Tomorrow", "sources": [], "picture": None,
                                   "template": "art-2-3-left", "blocks": [[{"block": "tomorrow"}]], "word": "sun", **screen}
    return plan


def test_a_template_screen_is_stored_with_its_blocks_and_word(isolated_db):
    store.check_playlist(_template_plan())
    shown = playlist.showing(_template_plan(), datetime(2026, 12, 9, 19, 0))
    assert (shown["template"], shown["word"], shown["blocks"]) == ("art-2-3-left", "sun", [[{"block": "tomorrow"}]])


@pytest.mark.parametrize("change, message", [
    ({"html": "design/screens/02-school-morning/light-1920.html"}, "exactly one of html and template"),
    ({"template": "nothing"}, "no such template"),
    ({"template": "art-1-2-right-2col"}, "blocks must be 2"),
    ({"blocks": [[{"block": "nope"}]]}, "unknown block"),
    ({"word": "Sun!"}, "one lower-case vault word"),
    ({"word": None}, "one lower-case vault word"),
])
def test_a_template_screen_that_cannot_be_composed_is_refused(isolated_db, change, message):
    with pytest.raises(ValueError, match=message):
        store.check_playlist(_template_plan(**change))


@pytest.mark.parametrize("layout", ["school-morning", None])
def test_a_screen_with_a_layout_is_refused_as_retired(layout):
    body = json.loads(json.dumps(playlist.load_sample()))
    body["screens"]["school-morning"]["layout"] = layout
    with pytest.raises(ValueError, match="layout files are retired"):
        store.check_playlist(body)


def test_schema_6_database_gets_the_quiet_hours_and_hold_columns(isolated_db):
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("BEGIN")
        for number, migration in enumerate(store.MIGRATIONS[:6], start=1):
            migration(store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=6")
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('A', 'a', 'm', 'x', '1x1')")
        connection.commit()
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        row = connection.execute("SELECT name, quiet_hours, hold, hold_until FROM tvs").fetchall()
        assert row == [("A", None, None, None)]
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)
    assert store.health() == len(store.MIGRATIONS)
    assert "quiet_hours" in store.tvs()[0]


def test_schema_8_database_gets_the_art_table_and_the_display_columns(isolated_db):
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("BEGIN")
        for migration in store.MIGRATIONS[:8]:
            migration(store.MigrationConnection(connection))
        connection.execute("PRAGMA user_version=8")
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('A', 'a', 'm', 'x', '1x1')")
        connection.commit()
    store.migrate()
    with sqlite3.connect(isolated_db) as connection:
        assert connection.execute("SELECT name, art_rules, art_settings, refresh FROM tvs").fetchall() == [("A", None, None, None)]
        assert connection.execute("SELECT count(*) FROM art").fetchone()[0] == 0
        connection.execute("INSERT INTO art(id, rules, settings, updated_at) VALUES (1, '{}', '{}', '2026-12-14T10:00:00+01:00')")
        with pytest.raises(sqlite3.IntegrityError):  # one row only
            connection.execute("INSERT INTO art(id, rules, settings, updated_at) VALUES (2, '{}', '{}', 'x')")
        with pytest.raises(sqlite3.IntegrityError):  # no empty rules
            connection.execute("UPDATE art SET rules = NULL")
    assert store.health() == len(store.MIGRATIONS)
    store.migrate()  # a repeat changes nothing
    assert store.health() == len(store.MIGRATIONS)
    assert {"art_rules", "art_settings", "refresh"} <= set(store.tvs()[0])
