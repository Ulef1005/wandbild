"""The picture vault: cards checked against the word list, imported read-only, and a picture by a word.

Every card here is invented; the pictures are the free (CC0) samples in design/sources/blocks/pics/."""
import json
import os
import shutil
from contextlib import closing
import sqlite3
import stat
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from wandbild import playlist, plugins, store, vault

PICS = Path(__file__).resolve().parents[1] / "design" / "sources" / "blocks" / "pics"
NOW = datetime(2026, 12, 14, 6, 0, tzinfo=playlist.TZ)
MONDAY, TUESDAY = date(2026, 12, 14), date(2026, 12, 15)


def card(card_id, file, words=("rain",), family="ok", places="w", **extra):
    return {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": [], "family": family,
            "places": places, "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": file, "private": False,
            "w": 800, "h": 600, **extra}


def make_vault(tmp_path, cards, name="vault"):
    folder = tmp_path / name
    (folder / "pictures").mkdir(parents=True)
    for picture in {c["file"] for c in cards if isinstance(c, dict) and isinstance(c.get("file"), str)}:
        source = PICS / picture
        if source.is_file():
            shutil.copy(source, folder / "pictures" / picture)
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": cards}))
    return folder


def write_cards(folder, cards):
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": cards}))


@pytest.fixture(autouse=True)
def migrated():
    store.migrate()


# --- slice 1: the schema and the word list --------------------------------------------------------------------


def test_the_word_list_is_in_the_store_and_seeded_from_the_repo():
    groups = vault.word_list()
    assert list(groups) == ["Seasons", "Weather", "Occasions", "Places", "Subjects", "Moods", "Style", "Family friendly"]
    assert {"rain", "sun", "snow", "mountains", "flowers", "joke"} <= vault.words(groups)
    assert "rain" in groups["Weather"].split() and "autumn" in groups["Subjects"].split() and groups["Family friendly"] == ""


@pytest.mark.parametrize("change, reason", [
    ({"words": ["rain", "drizzle"]}, "words: not in the word list: drizzle"),
    ({"also": ["umbrellas"]}, "also: not in the word list: umbrellas"),
    ({"family": "maybe"}, "family 'maybe' is not one of"),
    ({"places": "wx"}, "places 'wx' is not made of wsjf"),
    ({"places": ["w"]}, "is not made of wsjf"),
    ({"focus": [0.5]}, "focus is not [x, y]"),
    ({"focus": [0.5, 1.5]}, "focus 1.5 is out of range"),
    ({"trim": [0, 0, 0]}, "trim is not four numbers"),
    ({"trim": [0, 0.4, 0, 0]}, "trim 0.4 is out of range"),
    ({"trim": [0, True, 0, 0]}, "trim is not a number"),
    ({"file": "../secret.jpg"}, "is not a file name in pictures/"),
    ({"file": ""}, "is not a file name in pictures/"),
    ({"private": "no"}, "private is not true or false"),
    ({"w": 0}, "w is not a size in pixels"),
    ({"id": None}, "no id"),
])
def test_a_bad_card_is_refused_with_its_reason(change, reason):
    with pytest.raises(ValueError, match=reason.replace("[", r"\[").replace("]", r"\]")):
        vault.check_card({**card(1, "rain.jpg"), **change}, vault.words(vault.word_list()))


def test_a_good_card_passes_and_other_fields_pass_unchecked():
    vault.check_card(card("p1", "rain.jpg", mood="calm", season="autumn"), vault.words(vault.word_list()))


# --- slice 2: the import --------------------------------------------------------------------------------------


def snapshot(folder):
    return {path.relative_to(folder): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in sorted(folder.rglob("*")) if path.is_file()}


def read_only(folder):
    for path in [folder, *folder.rglob("*")]:
        path.chmod(path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def writable(folder):
    for path in [folder, *folder.rglob("*")]:
        path.chmod(path.stat().st_mode | stat.S_IWUSR)


def test_the_import_names_each_refused_card_and_never_writes_the_vault(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun", "drizzle"]),
                                   card(3, "missing.jpg"), card(1, "snow.jpg", words=["snow"]),
                                   card(4, "snow.jpg", words=["snow"])])
    before = snapshot(folder)
    read_only(folder)
    try:
        result = vault.import_(folder, now=NOW)
    finally:
        writable(folder)
    assert snapshot(folder) == before
    assert result["added"] == 1
    assert result["refused"] == [["1", "id twice in cards.json"], ["2", "words: not in the word list: drizzle"],
                                 ["3", "no picture missing.jpg"], ["1", "id twice in cards.json"]]
    rows = store.vault_cards()
    assert list(rows) == ["4"] and rows["4"]["sha256"] == vault._sha256(PICS / "snow.jpg")


def test_the_import_names_word_list_differences(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    data = json.loads((folder / "cards.json").read_text())
    data["list"]["Weather"] += " drizzle"
    data["list"]["Subjects"] = data["list"]["Subjects"].replace("mountains", "")
    (folder / "cards.json").write_text(json.dumps(data))
    assert vault.import_(folder, now=NOW)["list_differences"] == ["only in the vault: drizzle",
                                                                  "only in the repo: mountains"]


def test_a_re_import_adds_new_cards_retires_and_keeps_retired_and_shown(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun"]),
                                   card(3, "snow.jpg", words=["snow"]), card(4, "clouds.jpg", words=["clouds"])])
    vault.import_(folder, now=NOW)
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"
    shown = vault.shown_file().read_bytes()
    shutil.copy(PICS / "flowers.jpg", folder / "pictures" / "flowers.jpg")
    later = datetime(2026, 12, 14, 7, 0, tzinfo=playlist.TZ)
    write_cards(folder, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun"], family="retired"),
                         card(5, "flowers.jpg", words=["flowers"])])  # 3 and 4 are gone from the vault
    result = vault.import_(folder, now=later)
    rows = store.vault_cards()
    assert (result["added"], result["updated"], result["retired"]) == (1, 1, 3)
    assert {card_id: row["retired_at"] for card_id, row in rows.items()} == {
        "1": None, "2": later.isoformat(), "3": later.isoformat(), "4": later.isoformat(), "5": None}
    assert vault.shown_file().read_bytes() == shown
    # retired stays retired, also when the vault sets the card back to ok
    write_cards(folder, [card(1, "rain.jpg"), card(2, "sun.jpg", words=["sun"]), card(5, "flowers.jpg",
                                                                                      words=["flowers"])])
    vault.import_(folder, now=datetime(2026, 12, 15, 7, 0, tzinfo=playlist.TZ))
    assert store.vault_cards()["2"]["retired_at"] == later.isoformat()


def test_a_card_refused_on_a_re_import_is_not_retired(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(1, "rain.jpg", words=["drizzle"]), card(2, "clouds.jpg")])
    result = vault.import_(folder, now=NOW)
    assert result["refused"] and store.vault_cards()["1"]["retired_at"] is None


def test_the_command_imports_and_prints_the_counts(tmp_path, monkeypatch, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", family="nope")])
    assert vault.main(["import", str(folder)]) == 1  # a refused card is a failure to look at
    out = capsys.readouterr().out
    assert "added 1, updated 0, retired 0, refused 1" in out and "refused '2': family 'nope'" in out


# --- slice 3: a picture by a word -----------------------------------------------------------------------------


def test_only_ok_cards_with_the_word_and_the_place_are_picked(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", family="ask"), card(2, "rain.jpg", family="no"),
                                   card(3, "rain.jpg", family="template"), card(4, "rain.jpg", family="retired"),
                                   card(5, "clouds.jpg", places="s"), card(6, "sun.jpg", words=["sun"])])
    vault.import_(folder, now=NOW)
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder) is None
    picked = vault.pick("rain", "s", "weather", MONDAY, folder=folder)
    assert picked == {"card_id": "5", "file": str(folder / "pictures" / "clouds.jpg"),
                      "sha256": vault._sha256(PICS / "clouds.jpg"), "focus": [0.5, 0.5], "trim": [0, 0, 0, 0],
                      "title": "Invented 5", "w": 800, "h": 600, "artist": "", "year": "", "technique": ""}


def test_a_block_keeps_its_card_all_day_and_gets_the_oldest_shown_next_day(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg"), card(3, "snow.jpg")])
    vault.import_(folder, now=NOW)
    first = vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"]
    assert first == "1"  # never shown first, ties by id
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"
    assert vault.pick("rain", "w", "other-block", MONDAY, folder=folder)["card_id"] == "2"
    assert vault.pick("rain", "w", "weather", TUESDAY, folder=folder)["card_id"] == "3"
    assert vault.pick("rain", "w", "weather", date(2026, 12, 16), folder=folder)["card_id"] == "1"


def test_remember_false_writes_nothing(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder, remember=False)["card_id"] == "1"
    assert not vault.shown_file().exists()
    vault.pick("rain", "w", "weather", MONDAY, folder=folder)
    before = vault.shown_file().read_bytes()
    assert vault.pick("rain", "w", "weather", TUESDAY, folder=folder, remember=False)["card_id"] == "2"
    assert vault.shown_file().read_bytes() == before


def test_a_changed_or_missing_picture_is_skipped(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg"), card(3, "snow.jpg")])
    vault.import_(folder, now=NOW)
    (folder / "pictures" / "rain.jpg").write_bytes(b"changed")
    (folder / "pictures" / "clouds.jpg").unlink()
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "3"


def test_a_touched_but_unchanged_picture_is_still_picked(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    os.utime(folder / "pictures" / "rain.jpg", (1, 1))
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


def test_no_vault_cards_means_the_word(tmp_path):
    assert vault.pick("rain", "w", "weather", MONDAY, folder=tmp_path) is None


def test_a_damaged_shown_file_starts_afresh(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    vault.shown_file().parent.mkdir(parents=True, exist_ok=True)
    vault.shown_file().write_text("{not json")
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


# --- review round 1 -------------------------------------------------------------------------------------------


@pytest.mark.parametrize("body", [{"list": {}}, {"list": {}, "cards": {}}, {"list": {}, "cards": []}, []])
def test_a_misshapen_cards_file_retires_nothing(tmp_path, body):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    (folder / "cards.json").write_text(json.dumps(body))
    with pytest.raises(ValueError, match="nothing imported"):
        vault.import_(folder, now=NOW)
    assert store.vault_cards()["1"]["retired_at"] is None


def test_a_vault_with_no_accepted_card_retires_nothing(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, ["not a card", card(9, "rain.jpg", family="nope")])
    with pytest.raises(ValueError, match="no card of cards.json was accepted"):
        vault.import_(folder, now=NOW)
    assert store.vault_cards()["1"]["retired_at"] is None


def test_the_command_fails_cleanly(tmp_path, capsys):
    assert vault.main(["import", str(tmp_path / "nowhere")]) == 1
    assert "import failed, nothing written" in capsys.readouterr().err
    folder = make_vault(tmp_path, [card(1, "rain.jpg", family="nope")])
    assert vault.main(["import", str(folder)]) == 1


@pytest.mark.parametrize("damaged", [{"cards": None, "blocks": {}}, {"cards": {}, "blocks": []}, [1],
                                     {"cards": {"1": 5}, "blocks": {"weather": {"card_id": ["1"], "day": 1}}}])
def test_a_wrongly_shaped_shown_file_starts_afresh(tmp_path, damaged):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    vault.shown_file().parent.mkdir(parents=True, exist_ok=True)
    vault.shown_file().write_text(json.dumps(damaged))
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


def test_a_place_is_one_letter_and_matched_as_a_letter(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", places="sw")])
    vault.import_(folder, now=NOW)
    for bad in ("", "ws", "x"):
        with pytest.raises(ValueError, match="place"):
            vault.pick("rain", bad, "weather", MONDAY, folder=folder)
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


def test_a_shown_file_that_cannot_be_saved_still_gives_the_picture(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    vault.shown_file().mkdir(parents=True)  # a folder where the file should be
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


@pytest.mark.parametrize("change, reason", [
    ({"words": []}, "words is empty"), ({"places": ""}, "places '' is not made of"),
    ({"focus": [float("nan"), 0.5]}, "focus is not a number")])
def test_cards_that_could_never_be_picked_are_refused(change, reason):
    with pytest.raises(ValueError, match=reason):
        vault.check_card({**card(1, "rain.jpg"), **change}, vault.words(vault.word_list()))


def test_a_picture_linked_out_of_the_vault_is_refused(tmp_path):
    outside = tmp_path / "private.jpg"
    shutil.copy(PICS / "sun.jpg", outside)
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "link.jpg")])
    (folder / "pictures" / "link.jpg").symlink_to(outside)
    result = vault.import_(folder, now=NOW)
    assert result["refused"] == [["2", "no picture link.jpg"]]


def test_the_store_never_clears_a_retirement():
    store.save_vault_cards([("1", {}, "aa", NOW.isoformat(), NOW.isoformat())])
    store.save_vault_cards([("1", {}, "aa", NOW.isoformat(), None)])
    assert store.vault_cards()["1"]["retired_at"] == NOW.isoformat()


def test_a_retired_card_whose_picture_is_gone_is_not_refused(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "sun.jpg", family="retired")])
    vault.import_(folder, now=NOW)
    (folder / "pictures" / "sun.jpg").unlink()
    assert vault.import_(folder, now=NOW)["refused"] == []


# --- review round 2 -------------------------------------------------------------------------------------------


def test_a_vault_of_only_retired_cards_is_refused(tmp_path):  # review round 4: it could not show it is the vault
    folder = make_vault(tmp_path, [card(1, "rain.jpg", family="retired"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    store.save_vault_cards([("1", card(1, "rain.jpg"), "aa", NOW.isoformat(), NOW.isoformat())])
    write_cards(folder, [card(1, "rain.jpg", family="retired")])
    with pytest.raises(ValueError, match="nothing imported"):
        vault.import_(folder, now=NOW)
    assert store.vault_cards()["2"]["retired_at"] is None


def test_a_card_retired_with_its_picture_gone_is_retired(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    (folder / "pictures" / "rain.jpg").unlink()
    write_cards(folder, [card(1, "rain.jpg", family="retired", words=[]), card(2, "clouds.jpg")])
    result = vault.import_(folder, now=NOW)
    assert result["refused"] == [] and result["retired"] == 1
    assert store.vault_cards()["1"]["retired_at"] == NOW.isoformat()


def test_a_picture_link_loop_is_refused_not_raised(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "loop.jpg")])
    (folder / "pictures" / "loop.jpg").symlink_to(folder / "pictures" / "loop.jpg")
    assert vault.import_(folder, now=NOW)["refused"] == [["2", "no picture loop.jpg"]]


def test_the_command_reports_a_database_failure(tmp_path, monkeypatch, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    monkeypatch.setattr(store, "migrate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("unknown schema")))
    assert vault.main(["import", str(folder)]) == 1
    assert "import failed, nothing written: RuntimeError" in capsys.readouterr().err


def test_a_card_without_an_id_never_spares_a_stored_card(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(2, "clouds.jpg"), {"title": "no id"}])
    result = vault.import_(folder, now=NOW)
    assert result["refused"] == [["?", "no id"]] and store.vault_cards()["1"]["retired_at"] == NOW.isoformat()


# --- review round 3 -------------------------------------------------------------------------------------------


def test_one_unknown_retired_card_never_retires_the_vault(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [{"id": "x", "family": "retired"}])
    with pytest.raises(ValueError, match="nothing imported"):
        vault.import_(folder, now=NOW)
    assert store.vault_cards()["1"]["retired_at"] is None


@pytest.mark.parametrize("second", ["ok", "retired"])
def test_an_id_twice_is_refused_whatever_the_order(tmp_path, second):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    first = "retired" if second == "ok" else "ok"
    write_cards(folder, [card(1, "rain.jpg", family=first), card(1, "rain.jpg", family=second), card(2, "clouds.jpg")])
    result = vault.import_(folder, now=NOW)
    assert result["refused"] == [["1", "id twice in cards.json"]] * 2
    assert store.vault_cards()["1"]["retired_at"] is None  # neither entry wins: the stored card stays as it was


def test_a_card_arriving_retired_is_kept_retired(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "gone.jpg", family="retired")])
    assert vault.import_(folder, now=NOW)["retired"] == 1
    write_cards(folder, [card(1, "rain.jpg"), card(2, "rain.jpg")])
    vault.import_(folder, now=NOW)
    assert store.vault_cards()["2"]["retired_at"] == NOW.isoformat()
    assert vault.pick("rain", "w", "b", MONDAY, folder=folder)["card_id"] == "1"
    assert vault.pick("rain", "w", "b", TUESDAY, folder=folder)["card_id"] == "1"


def test_a_retirement_keeps_the_import_time(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(1, "rain.jpg"), card(2, "clouds.jpg", family="retired")])
    vault.import_(folder, now=NOW + timedelta(days=1))
    assert store.vault_cards()["2"]["imported_at"] == NOW.isoformat()


def test_the_command_reports_a_locked_database(tmp_path, monkeypatch, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    monkeypatch.setattr(store, "save_vault_cards",
                        lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    assert vault.main(["import", str(folder)]) == 1
    assert "import failed, nothing written: OperationalError" in capsys.readouterr().err


def test_pick_skips_a_picture_turned_into_a_link_loop(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    (folder / "pictures" / "rain.jpg").unlink()
    (folder / "pictures" / "rain.jpg").symlink_to(folder / "pictures" / "rain.jpg")
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder) is None


def test_a_word_only_in_also_is_not_picked(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", words=["rain"], also=["clouds"])])
    vault.import_(folder, now=NOW)
    assert vault.pick("clouds", "w", "weather", MONDAY, folder=folder) is None


def test_a_card_literally_called_question_mark_is_spared_when_refused(tmp_path):
    folder = make_vault(tmp_path, [card("?", "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card("?", "rain.jpg", words=["drizzle"]), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    assert store.vault_cards()["?"]["retired_at"] is None


def test_a_stored_card_of_the_wrong_shape_is_skipped(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    store.save_vault_cards([("0", {"family": "ok", "words": ["rain"], "places": "w"}, "aa", NOW.isoformat(), None)])
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


# --- review round 4 -------------------------------------------------------------------------------------------


PIC_FILES = ["clouds.jpg", "flowers.jpg", "joke.jpg", "mountain.jpg", "paper.jpg", "rain.jpg", "snow.jpg", "sun.jpg"]


def _pics(n):  # several cards may share one picture
    return [card(i, PIC_FILES[i % len(PIC_FILES)]) for i in range(1, n + 1)]


def test_one_run_never_retires_most_of_the_vault_unless_told(tmp_path):
    folder = make_vault(tmp_path, _pics(12))
    vault.import_(folder, now=NOW)
    write_cards(folder, _pics(1))
    with pytest.raises(ValueError, match="would retire 11 of 12"):
        vault.import_(folder, now=NOW)
    assert all(row["retired_at"] is None for row in store.vault_cards().values())
    assert vault.import_(folder, now=NOW, retire_many=True)["retired"] == 11


def test_a_file_of_only_retired_stored_cards_is_refused(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(1, "rain.jpg"), card(2, "clouds.jpg", family="retired")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(2, "clouds.jpg", family="retired")])
    with pytest.raises(ValueError, match="nothing imported"):
        vault.import_(folder, now=NOW)
    assert store.vault_cards()["1"]["retired_at"] is None


def test_a_clean_run_exits_0_and_prints_its_retirements(tmp_path, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    assert vault.main(["import", str(folder)]) == 0
    write_cards(folder, [card(1, "rain.jpg"), card(2, "clouds.jpg", family="retired")])
    assert vault.main(["import", str(folder)]) == 0
    assert "retired 1" in capsys.readouterr().out


def test_a_refused_id_is_printed_escaped(tmp_path, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card("x\nadded 9", "rain.jpg", family="nope")])
    vault.main(["import", str(folder)])
    assert "\nadded 9" not in capsys.readouterr().out


def test_damaged_stored_rows_never_stop_a_pick(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at) VALUES ('8', 'not json', '', ?)", (NOW.isoformat(),))
        connection.execute("UPDATE vault_cards SET card=json_set(card, '$._file', 'x') WHERE card_id='1'")
    assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"


def test_an_unreadable_shown_file_is_never_overwritten(tmp_path, monkeypatch):
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    shown = vault.shown_file()
    shown.parent.mkdir(parents=True, exist_ok=True)
    shown.write_text('{"cards": {"1": "2026-01-01"}, "blocks": {}}')
    real = Path.read_text
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", lambda self, *a, **k: (_ for _ in ()).throw(PermissionError("x"))
                      if self.name == "vault-shown.json" else real(self, *a, **k))
        assert vault.pick("rain", "w", "weather", MONDAY, folder=folder)["card_id"] == "1"
    assert shown.read_text() == '{"cards": {"1": "2026-01-01"}, "blocks": {}}'


# --- slice 4: the vault plug-in -----------------------------------------------------------------------------------


def test_the_vault_plugin_is_found_and_needs_app_vault(monkeypatch):
    found = {plugin.name: plugin for plugin in plugins.discover()}
    assert "vault" in found
    monkeypatch.delenv("APP_VAULT", raising=False)
    assert not found["vault"].configured()
    monkeypatch.setenv("APP_VAULT", "/nowhere")
    assert found["vault"].configured()


def test_the_vault_plugin_imports_only_when_cards_json_changed(tmp_path, monkeypatch):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    calls = []
    real = vault.import_
    monkeypatch.setattr(vault, "import_", lambda *a, **k: calls.append(1) or real(*a, **k))
    data = plugin.fetch({"folder": str(folder)}, NOW)
    assert data["cards"] == 2 and data["added"] == 2 and data["refused"] == []
    store.save_plugin("vault", data, NOW)
    assert plugin.fetch({"folder": str(folder)}, NOW) == data and len(calls) == 1  # unchanged: one read only
    write_cards(folder, [card(1, "rain.jpg"), card(2, "clouds.jpg", family="retired")])
    data = plugin.fetch({"folder": str(folder)}, NOW)
    assert len(calls) == 2 and data["cards"] == 1 and data["retired"] == 1
    (folder / "pictures" / "rain.jpg").write_bytes(b"changed")  # a picture changed, cards.json did not
    data = plugin.fetch({"folder": str(folder)}, NOW)
    assert len(calls) == 3 and data["refused"] == [] and data["updated"] == 1


def test_the_vault_plugin_never_retires_a_missing_card_and_raises_on_a_refused_file(tmp_path):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, _pics(12))
    plugin.fetch({"folder": str(folder)}, NOW)
    write_cards(folder, _pics(1))
    data = plugin.fetch({"folder": str(folder)}, NOW)
    assert data["gone"] == 11 and data["retired"] == 0 and data["cards"] == 12
    write_cards(folder, [{"id": 99}])
    with pytest.raises(ValueError, match="no card of cards.json was accepted"):
        plugin.fetch({"folder": str(folder)}, NOW)
    with pytest.raises(FileNotFoundError):
        plugin.fetch({"folder": str(tmp_path / "none")}, NOW)
    assert all(row["retired_at"] is None for row in store.vault_cards().values())


def test_the_vault_plugin_sample_has_the_fetch_shape():
    sample = json.loads((Path(vault.__file__).parent / "plugins" / "vault" / "sample.json").read_text())
    assert set(sample) == {"cards", "added", "updated", "retired", "gone", "refused", "vault_key"}


def test_the_vault_plugin_imports_again_for_each_part_of_its_key(tmp_path, monkeypatch):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
    calls = []
    real = vault.import_
    monkeypatch.setattr(vault, "import_", lambda *a, **k: calls.append(1) or real(*a, **k))

    def tick():
        store.save_plugin("vault", plugin.fetch({"folder": str(folder)}, NOW), NOW)
    tick()
    tick()
    assert len(calls) == 1
    (folder / "pictures" / "rain.jpg").write_bytes(b"changed")  # a picture only
    tick()
    assert len(calls) == 2
    (folder / "pictures" / "new.jpg").write_bytes(b"arrived")  # a new picture
    tick()
    assert len(calls) == 3
    with closing(store.connect()) as connection, connection:  # the word list only
        connection.execute("INSERT INTO tags(name, topic_id) VALUES ('drizzle', 2)")
    tick()
    assert len(calls) == 4
    store.save_vault_cards([("2", store.vault_cards()["2"]["card"], "", NOW.isoformat(), NOW.isoformat())])
    tick()  # a retirement made by the import command
    assert len(calls) == 5


def test_the_vault_plugin_caps_retired_marks_and_reads_odd_names(tmp_path):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, _pics(12))
    plugin.fetch({"folder": str(folder)}, NOW)
    write_cards(folder, [{**c, "family": "retired"} for c in _pics(11)] + _pics(12)[11:])
    with pytest.raises(ValueError, match="would retire 11 of 12"):
        plugin.fetch({"folder": str(folder)}, NOW)
    assert all(row["retired_at"] is None for row in store.vault_cards().values())


def test_the_vault_plugin_reads_a_picture_name_that_is_not_utf8(tmp_path):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, _pics(12))
    odd = os.fsdecode(b"bad\xff.jpg")
    try:
        (folder / "pictures" / odd).write_bytes(b"x")
    except (OSError, UnicodeEncodeError):
        pytest.skip("this file system refuses names that are not UTF-8")
    write_cards(folder, _pics(12))
    assert plugin.fetch({"folder": str(folder)}, NOW)["cards"] == 12


def test_a_first_import_with_no_accepted_card_raises(tmp_path):
    folder = make_vault(tmp_path, [card(1, "missing.jpg")])
    with pytest.raises(ValueError, match="no card of cards.json was accepted"):
        vault.import_(folder, now=NOW)


def test_a_card_written_during_the_import_is_imported_next(tmp_path, monkeypatch):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    real = vault.import_

    def import_then_write(*a, **k):
        result = real(*a, **k)
        write_cards(folder, [card(1, "rain.jpg"), card(2, "clouds.jpg")])
        shutil.copy(PICS / "clouds.jpg", folder / "pictures" / "clouds.jpg")
        return result
    monkeypatch.setattr(vault, "import_", import_then_write)
    store.save_plugin("vault", plugin.fetch({"folder": str(folder)}, NOW), NOW)
    monkeypatch.setattr(vault, "import_", real)
    assert plugin.fetch({"folder": str(folder)}, NOW)["cards"] == 2


def test_a_small_vault_is_not_retired_whole_by_marks(tmp_path):
    folder = make_vault(tmp_path, _pics(5))
    vault.import_(folder, now=NOW)
    write_cards(folder, [{**c, "family": "retired"} for c in _pics(5)])
    with pytest.raises(ValueError, match="would retire 5 of 5"):
        vault.import_(folder, now=NOW)


def test_an_all_refused_file_names_its_reasons(tmp_path, capsys):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", family="nope")])
    assert vault.main(["import", str(folder)]) == 1
    assert "'1': family 'nope'" in capsys.readouterr().err


def test_a_small_vault_can_be_replaced_whole(tmp_path):
    folder = make_vault(tmp_path, _pics(3))
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(i, PIC_FILES[(i - 3) % len(PIC_FILES)]) for i in range(4, 7)])  # the same pictures
    result = vault.import_(folder, now=NOW)
    assert result["retired"] == 3 and result["added"] == 3


def test_a_marked_card_and_a_new_one_import_in_the_plugin(tmp_path):
    from wandbild.plugins import vault as plugin
    folder = make_vault(tmp_path, [card(1, "rain.jpg")])
    vault.import_(folder, now=NOW)
    write_cards(folder, [card(1, "rain.jpg", family="retired"), card(2, "rain.jpg")])
    assert plugin.fetch({"folder": str(folder)}, NOW)["cards"] == 1


def test_every_refusal_is_printed_on_its_own_line(tmp_path, capsys):
    cards = [card(i, "rain.jpg", family="nope") for i in range(1, 13)]
    cards[0]["words"] = ["rain\nadded 9"]
    folder = make_vault(tmp_path, cards)
    assert vault.main(["import", str(folder)]) == 1
    err = capsys.readouterr().err
    assert err.count("refused ") == 12
    assert "\nadded 9" not in err


def test_a_card_to_avoid_comes_last(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "rain.jpg")])
    vault.import_(folder, now=NOW)
    first = vault.pick("rain", "w", "a", MONDAY, folder=folder, remember=False)["card_id"]
    other = vault.pick("rain", "w", "b", MONDAY, folder=folder, remember=False, avoid={first})["card_id"]
    assert other != first
    assert vault.pick("rain", "w", "c", MONDAY, folder=folder, remember=False, avoid={"1", "2"}) is not None


def test_a_kept_card_stays_even_when_another_block_took_it(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg"), card(2, "rain.jpg")])
    vault.import_(folder, now=NOW)
    kept = vault.pick("rain", "w", "b", MONDAY, folder=folder)["card_id"]
    assert vault.pick("rain", "w", "b", MONDAY, folder=folder, avoid={kept})["card_id"] == kept


def test_explain_names_the_first_condition_no_card_meets(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", family="ask", places="f"), card(2, "sun.jpg", words=["sun"], places="w"),
                                   card(3, "clouds.jpg", words=["clouds"], places="f")])
    vault.import_(folder, now=NOW)
    assert vault.explain("rain", "f", folder=folder) == {"rule": "rain", "reason": "marked ok for the family"}
    assert vault.explain("sun", "f", folder=folder) == {"rule": "sun", "reason": "that is a whole poster"}
    assert vault.explain("sun", "s", folder=folder) == {"rule": "sun", "reason": "that fit that place"}
    assert vault.explain("sea", "f", folder=folder) == {"rule": "sea", "reason": "tagged with that word"}
    assert vault.explain("clouds", "f", folder=folder) is None
    (folder / "pictures" / "clouds.jpg").unlink()
    assert vault.explain("clouds", "f", folder=folder) == {"rule": "clouds", "reason": "whose picture file can be read"}


def test_explain_of_an_empty_vault_and_a_retired_card(tmp_path):
    cards = [card(1, "rain.jpg", places="f"), card(2, "sun.jpg", words=["sun"], places="f")]
    folder = make_vault(tmp_path, cards)
    assert vault.explain("rain", "f", folder=folder) == {"rule": "rain", "reason": "in the vault"}  # nothing imported yet
    vault.import_(folder, now=NOW)
    assert vault.explain("rain", "f", folder=folder) is None
    write_cards(folder, cards[1:])
    vault.import_(folder, now=NOW)  # card 1 is retired
    assert vault.explain("rain", "f", folder=folder) == {"rule": "rain", "reason": "tagged with that word"}


def test_explain_agrees_with_pick_and_writes_nothing(tmp_path):
    folder = make_vault(tmp_path, [card(1, "rain.jpg", places="f"), card(2, "clouds.jpg", words=["clouds"], family="no", places="f")])
    vault.import_(folder, now=NOW)
    for word in ("rain", "clouds", "sun"):
        picked = vault.pick(word, "f", "b", MONDAY, remember=False, folder=folder)
        assert (vault.explain(word, "f", folder=folder) is None) == (picked is not None)
    assert not (store.state_dir() / "vault-shown.json").exists()


def test_explain_refuses_a_place_that_is_not_one_letter(tmp_path):
    with pytest.raises(ValueError):
        vault.explain("rain", "fw", folder=tmp_path)
