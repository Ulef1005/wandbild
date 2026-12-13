"""Saved templates in the store (#13 slice 1, migration 6): the table, `templates.load` reading it after the shipped
files, the plan check accepting a saved id, and `store.template_use`."""
import copy
import json
import sqlite3
from contextlib import closing

import pytest

from wandbild import playlist, store, templates

BODY = {"art": "1/2", "side": "left", "columns": 1}
BLOCKS = [[{"block": "tomorrow"}]]


def insert(name="Mine", body=None, number=None):
    with closing(store.connect()) as connection, connection:
        cursor = connection.execute(
            "INSERT INTO templates(id, name, body, created_at, updated_at) VALUES (?, ?, ?, 'now', 'now')",
            (number, name, json.dumps(body or BODY)))
        return cursor.lastrowid


def plan_with(template_id, screen="mine-screen", slot_in=("School day", "Early")):
    body = copy.deepcopy(playlist.load_sample())
    body["screens"][screen] = {"kind": "screen", "title": "Mine", "sources": [], "picture": None,
                               "template": template_id, "word": "sun", "blocks": BLOCKS}
    return body


def test_a_schema_5_database_migrates_and_health_reports_the_new_number(isolated_db):
    five = store.MIGRATIONS[:5]
    with pytest.MonkeyPatch.context() as old:
        old.setattr(store, "MIGRATIONS", five)
        store.migrate()
    with closing(sqlite3.connect(isolated_db)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='templates'").fetchone() is None
    store.migrate()
    assert store.health() == len(store.MIGRATIONS) >= 6
    with closing(sqlite3.connect(isolated_db)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)
    with closing(sqlite3.connect(isolated_db)) as connection:
        assert connection.execute("SELECT name FROM sqlite_schema WHERE name='templates'").fetchone() is not None


def test_no_shipped_template_starts_with_my():
    assert not [name for name in templates.listing() if name.startswith("my-")]


def test_a_plan_naming_a_saved_template_is_accepted_while_the_row_exists_and_refused_after():
    store.migrate()
    number = insert()
    body = plan_with(f"my-{number}")
    store.check_playlist(body)
    store.put_plan("Hallway", body)
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM templates")
    with pytest.raises(ValueError, match="no such saved template"):
        store.check_playlist(body)
    with pytest.raises(ValueError, match="no such saved template"):
        store.put_plan("Hallway", body)


def test_load_reads_the_shipped_file_first_then_the_row(isolated_db):
    store.migrate()
    number = insert(body={"art": "3/4", "side": "right", "columns": 1})
    assert templates.load(f"my-{number}") == {"art": "3/4", "side": "right", "columns": 1}
    assert templates.load("art-2-3-left")["art"] == "2/3"
    with closing(store.connect()) as connection:
        assert templates.load(f"my-{number}", connection)["side"] == "right"
    with pytest.raises(templates.TemplateError, match="no such template file"):
        templates.load("my")  # not the shape of a saved id
    with pytest.raises(templates.TemplateError, match="no such saved template"):
        templates.load("my-99")


def test_a_saved_row_that_fails_the_template_check_does_not_load():
    store.migrate()
    number = insert(body={"art": "2/3", "side": "left", "columns": 2})
    with pytest.raises(templates.TemplateError, match="two columns"):
        templates.load(f"my-{number}")


def test_a_deleted_id_is_never_given_again():
    store.migrate()
    first = insert("One")
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM templates WHERE id = ?", (first,))
    assert insert("Two") != first


def test_the_name_is_unique_whatever_its_case_and_one_to_sixty_characters():
    store.migrate()
    insert("Mine")
    for name in ("mine", "", "x" * 61):
        with pytest.raises(sqlite3.IntegrityError):
            insert(name)


def test_saved_templates_lists_the_rows_with_their_my_ids():
    store.migrate()
    assert store.saved_templates() == []
    one, two = insert("One"), insert("Two", {"art": "1"})
    listed = store.saved_templates()
    assert [(item["id"], item["name"]) for item in listed] == [(f"my-{one}", "One"), (f"my-{two}", "Two")]
    assert listed[1]["body"] == {"art": "1"}


def test_template_use_finds_a_screen_used_in_two_day_types():
    store.migrate()
    number = insert()
    body = plan_with(f"my-{number}")
    body["playlist"]["School day"]["Day"] = "mine-screen"
    body["playlist"]["Free day"]["Afternoon"] = "mine-screen"
    store.put_plan("Hallway", body)
    store.seed({"tvs": [{"name": "hall", "address": "192.0.2.10", "model": "QE55LS03B", "adapter": "frame-2022",
                         "resolution": "3840x2160", "playlist": "Hallway"}]})
    with closing(store.connect()) as connection:
        uses = store.template_use(f"my-{number}", connection)
        assert store.template_use("my-77", connection) == []
    assert len(uses) == 1 and (uses[0]["plan"], uses[0]["screen"], uses[0]["displays"]) == ("Hallway", "mine-screen", ["hall"])
    kinds = {use["day_type"] for use in uses[0]["slots"]}
    assert kinds == {"School day", "Free day"}
    assert {"day_type": "School day", "slot": "Day"} in uses[0]["slots"]
    assert {"day_type": "Free day", "slot": "Afternoon"} in uses[0]["slots"]


def test_template_use_lists_a_plan_no_display_uses_and_skips_a_plan_it_cannot_read():
    store.migrate()
    number = insert()
    store.put_plan("Spare", plan_with(f"my-{number}"))
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('Torn', '{')")
        uses = store.template_use(f"my-{number}", connection)
    assert [(use["plan"], use["displays"]) for use in uses] == [("Spare", [])]


def test_a_screen_on_the_evening_next_day_map_counts_as_a_slot():
    store.migrate()
    number = insert()
    body = plan_with(f"my-{number}")
    body["playlist"]["School day"]["Evening"] = {"School day": "mine-screen", "Free day": "art-mode"}
    store.put_plan("Hallway", body)
    with closing(store.connect()) as connection:
        slots = store.template_use(f"my-{number}", connection)[0]["slots"]
    assert {"day_type": "School day", "slot": "Evening"} in slots


def test_a_saved_template_screen_renders_through_the_composer(tmp_path):
    from wandbild import blocks, compose
    store.migrate()
    number = insert()
    composer = compose.Composer(lambda name: blocks.Part(None), state=tmp_path / "state", folder=tmp_path / "none")
    page = composer.template_page(f"my-{number}", BLOCKS, "sun", "mine-screen", playlist_day())
    assert page.is_file() and "framed" in page.read_text()


def playlist_day():
    from datetime import date
    return date(2026, 12, 9)


def test_the_seed_accepts_a_plan_naming_a_saved_template_in_the_same_database():
    store.migrate()
    number = insert()
    store.seed({"playlists": {"Hallway": plan_with(f"my-{number}")}})
    with closing(store.connect()) as connection:
        assert store.template_use(f"my-{number}", connection) != []


def test_an_id_too_long_for_sqlite_is_a_template_error_not_a_crash():
    store.migrate()
    for template_id in ("my-" + "9" * 20, "my-" + "1" * 5000):
        with pytest.raises(templates.TemplateError):
            templates.load(template_id)
        with pytest.raises(ValueError):
            store.check_playlist(plan_with(template_id))


def test_a_plan_with_only_a_free_day_column_reports_that_column_once():
    store.migrate()
    number = insert()
    body = plan_with(f"my-{number}")
    body["playlist"] = {"Free day": {**body["playlist"]["Free day"], "Day": "mine-screen"}}
    store.put_plan("Hallway", body)
    with closing(store.connect()) as connection:
        assert store.template_use(f"my-{number}", connection)[0]["slots"] == [{"day_type": "Free day", "slot": "Day"}]


def test_the_displays_of_one_plan_are_not_shared_between_uses():
    store.migrate()
    number = insert()
    body = plan_with(f"my-{number}")
    body["screens"]["second"] = {**body["screens"]["mine-screen"]}
    body["playlist"]["Free day"]["Day"] = "second"
    store.put_plan("Hallway", body)
    with closing(store.connect()) as connection:
        first, second = store.template_use(f"my-{number}", connection)
    assert first["displays"] is not second["displays"]


def test_a_row_with_a_body_that_is_not_text_is_left_out_of_the_list():
    store.migrate()
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO templates(name, body, created_at, updated_at) VALUES ('Blob', x'ff', 'n', 'n')")
    insert("Fine")
    assert [item["name"] for item in store.saved_templates()] == ["Fine"]


def test_the_composer_reads_a_saved_template_from_its_own_database(tmp_path):
    from datetime import date
    from wandbild import blocks, compose
    other = tmp_path / "other.db"
    store.migrate(other)
    with closing(store.connect(other)) as connection, connection:
        connection.execute("INSERT INTO templates(id, name, body, created_at, updated_at) VALUES (7, 'Far', ?, 'n', 'n')",
                           (json.dumps({"art": "1/3", "side": "right", "columns": 1}),))
    composer = compose.Composer(lambda name: blocks.Part(None), state=tmp_path / "state", folder=tmp_path / "none", path=other)
    page = composer.template_page("my-7", BLOCKS, "sun", "far", date(2026, 12, 9))
    assert "art-1-3" in page.read_text()
