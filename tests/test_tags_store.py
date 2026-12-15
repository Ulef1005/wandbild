"""Topics and tags in the store (#17 slice 1, migration 8): the seed, a database at the previous schema, and the folder
import leaving the app's cards alone."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime

import pytest

from test_vault import NOW, card, make_vault
from wandbild import store, vault


@pytest.fixture(autouse=True)
def migrated():
    store.migrate()


def rows(sql, *args):
    with closing(store.connect()) as connection:
        return connection.execute(sql, args).fetchall()


def test_a_fresh_database_has_the_eight_topics_with_one_colour_each_and_the_old_words(isolated_db):
    store.migrate()
    assert store.health() == len(store.MIGRATIONS)
    topics = rows("SELECT name, colour, position FROM topics ORDER BY position")
    assert [t[0] for t in topics] == ["Seasons", "Weather", "Occasions", "Places", "Subjects", "Moods", "Style", "Family friendly"]
    assert [t[1] for t in topics] == [f"tag-{n}" for n in range(1, 9)] and [t[2] for t in topics] == list(range(1, 9))
    old = json.loads((store.Path(store.__file__).with_name("vault-words.json")).read_text())
    seeded = {name: topic for name, topic in rows("SELECT tags.name, topics.name FROM tags JOIN topics ON topics.id = topic_id")}
    assert set(seeded) == {word for text in old.values() for word in text.split()}
    assert seeded["rain"] == "Weather" and seeded["autumn"] == "Subjects" and seeded["surfing"] == "Subjects"
    assert seeded["christmas"] == "Occasions" and seeded["paris"] == "Places"
    assert not [name for name, topic in seeded.items() if topic == "Family friendly"]


def test_a_database_at_the_previous_schema_migrates_and_keeps_its_cards(isolated_db):
    store.migrate()
    with closing(sqlite3.connect(isolated_db)) as connection, connection:  # rebuild schema 7: no topics, no new columns
        for table in ("ai_usage", "import_items", "imports"):  # migration 10
            connection.execute(f"DROP TABLE {table}")
        connection.execute("DROP TABLE config_plugins")  # migration 12
        connection.execute("DROP TABLE art")
        for column in ("art_rules", "art_settings", "refresh", "kinds"):
            connection.execute(f"ALTER TABLE tvs DROP COLUMN {column}")
        connection.execute("DROP TABLE tags")
        connection.execute("DROP TABLE topics")
        connection.execute("ALTER TABLE vault_cards DROP COLUMN origin")
        connection.execute("ALTER TABLE vault_cards DROP COLUMN edited_at")
        connection.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at) VALUES ('c1', '{}', 'aa', '2026-12-01')")
        connection.execute("PRAGMA user_version=7")
    store.migrate()
    assert store.health() == len(store.MIGRATIONS)
    assert rows("SELECT card_id, origin, edited_at FROM vault_cards") == [("c1", "folder", None)]
    assert rows("SELECT count(*) FROM topics")[0][0] == 8 and rows("SELECT count(*) FROM tags")[0][0] > 30


def test_a_tag_name_is_unique_and_a_topic_name_is_unique_whatever_its_case(isolated_db):
    store.migrate()
    with closing(store.connect()) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO tags(name, topic_id) VALUES ('rain', 1)")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO topics(name, colour, position) VALUES ('weather', 'tag-1', 9)")


def test_a_renamed_tag_changes_the_word_list_the_import_checks_against(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun"])])
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tags SET name='rainfall' WHERE name='rain'")
    result = vault.import_(folder, now=NOW)
    assert [c[0] for c in result["refused"]] == ["1"] and "not in the word list" in result["refused"][0][1]
    assert "only in the vault: rain" in result["list_differences"] and "only in the repo: rainfall" in result["list_differences"]


def test_an_edited_card_survives_a_changed_cards_json_and_so_does_an_app_card(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun"]), card(3, "snow.jpg", words=["snow"])])
    vault.import_(folder, now=NOW)
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE vault_cards SET card=json_set(card, '$.words', json('[\"sun\", \"rain\"]')), edited_at=? WHERE card_id='2'", (NOW.isoformat(),))
        connection.execute("UPDATE vault_cards SET origin='app' WHERE card_id='3'")
    data = json.loads((folder / "cards.json").read_text())
    for entry in data["cards"]:
        entry["words"] = ["clouds"] if entry["id"] in (2, 3, "2", "3") else entry["words"]
    data["cards"][2]["family"] = "retired"  # the file even marks the app's card retired
    del data["cards"][0]
    (folder / "cards.json").write_text(json.dumps(data))
    result = vault.import_(folder, now=NOW, retire_many=True)
    stored = store.vault_cards()
    assert stored["2"]["card"]["words"] == ["sun", "rain"] and stored["3"]["card"]["words"] == ["snow"]
    assert stored["3"]["retired_at"] is None and stored["2"]["retired_at"] is None
    assert result["kept"] == 2 and stored["1"]["retired_at"]  # the folder's own card gone from the file is retired as before


def test_cards_the_app_owns_are_never_gone_from_the_vault(tmp_path):
    folder = make_vault(tmp_path, [card(n, f"{w}.jpg", words=[w]) for n, w in enumerate(["rain", "sun", "snow", "clouds"], 1)])
    vault.import_(folder, now=NOW)
    with closing(store.connect()) as connection, connection:
        for n in range(10, 17):  # seven cards made in the app: not in cards.json
            connection.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at, origin) VALUES (?, '{}', '', ?, 'app')",
                               (str(n), NOW.isoformat()))
    result = vault.import_(folder, now=NOW)  # no cap error: seven app cards are not "gone"
    assert result["retired"] == 0 and result["gone"] == 0
    assert all(store.vault_cards()[str(n)]["retired_at"] is None for n in range(10, 17))


def test_a_tag_name_has_no_space_and_a_bad_word_list_file_does_not_stop_the_start(isolated_db, monkeypatch):
    with closing(store.connect()) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO tags(name, topic_id) VALUES ('night sky', 1)")
    for text in ("[]", "null", '{"Weather": ["rain"]}'):
        monkeypatch.setattr(store.Path, "read_text", lambda self, *a, **k: text)
        db = isolated_db.with_name(f"x{len(text)}.db")
        store.migrate(db)
        assert store.health.__name__ and sqlite3.connect(db).execute("PRAGMA user_version").fetchone()[0] == len(store.MIGRATIONS)
