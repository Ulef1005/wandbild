"""Art import, slice 1 (#18, #280): the tables, the monthly spend and the cap, and `imports.add_picture`."""
from datetime import datetime, timedelta, timezone

import pytest
from PIL import Image

from wandbild import ai, config_store, imports, store, vault

CET = timezone(timedelta(hours=1))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    (tmp_path / "state").mkdir()
    store.migrate()
    return tmp_path


def picture(path, colour=(200, 30, 30), size=(60, 40), kind="JPEG", **options):
    image = Image.new("RGB", size, colour)
    image.save(path, kind, **options)
    return path


def test_the_store_has_ten_migrations_and_the_new_tables(home):
    assert store.health() == len(store.MIGRATIONS) == 10
    from contextlib import closing
    with closing(store.connect()) as connection:
        names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"imports", "import_items", "ai_usage"} <= names


def test_the_spend_sums_by_month_and_the_cap_defaults_to_five(home):
    assert ai.cap() == 5.0 and ai.spend("2026-12") == 0
    ai.record(datetime(2026, 12, 1, 0, 5, tzinfo=CET), 1000, 50, 0.01)
    ai.record(datetime(2026, 12, 31, 23, 59, tzinfo=CET), 900, 40, 0.0125)
    ai.record(datetime(2027, 1, 1, 0, 1, tzinfo=CET), 800, 30, 0.5)
    assert ai.spend("2026-12") == 0.0225 and ai.spend("2027-01") == 0.5 and ai.spend("2026-11") == 0
    with pytest.raises(ValueError):
        ai.spend("2026-13")


def test_the_cap_is_a_setting_in_eur_and_a_bad_one_is_refused_or_read_as_the_default(home):
    config_store.put_setting(config_store.AI_CAP, "7.5")
    assert ai.cap() == 7.5
    for bad in ("-1", "abc", "nan", "100000"):
        with pytest.raises(config_store.ConfigError):
            config_store.put_setting(config_store.AI_CAP, bad)
    config_store.put_setting(config_store.AI_CAP, "0")
    assert ai.cap() == 0


def test_a_usage_row_needs_a_time_with_an_offset_and_no_negative_numbers(home):
    with pytest.raises(ValueError):
        ai.record(datetime(2026, 12, 1), 1, 1, 0.1)
    with pytest.raises(Exception):
        ai.record(datetime(2026, 12, 1, tzinfo=CET), 1, 1, -0.1)


def test_add_picture_fills_the_card_and_keeps_the_bytes(home):
    source = picture(home / "Sunset Over Linz.jpg", colour=(10, 120, 200), size=(80, 40))
    answer = imports.add_picture(source, {"words": ["rain"], "artist": "Anna", "private": True, "family": "ok"})
    assert answer["added"] is True
    row = store.vault_cards()[answer["card_id"]]
    card = row["card"]
    assert row["origin"] == "app" and card["w"] == 80 and card["h"] == 40 and card["title"] == "Sunset Over Linz"
    assert card["artist"] == "Anna" and card["private"] is True and card["family"] == "ok" and card["places"] == "wsjf"
    mat = card["framing"]["mat_colour"]
    assert all(abs(int(mat[i:i + 2], 16) - want) <= 3 for i, want in ((1, 10), (3, 120), (5, 200))) and card["focus"] == [0.5, 0.5] and card["trim"] == [0, 0, 0, 0]
    kept = imports.vault_pictures() / card["file"]
    assert kept.read_bytes() == source.read_bytes() and card["file"] == row["sha256"] + ".jpg"
    assert "Sunset" not in card["file"]


def test_the_same_bytes_are_added_once_also_under_another_name(home):
    first = picture(home / "a.jpg")
    second = home / "b.jpg"
    second.write_bytes(first.read_bytes())
    one = imports.add_picture(first, {"words": ["rain"]})
    two = imports.add_picture(second, {"words": ["rain"]})
    assert two == {"card_id": one["card_id"], "added": False, "skipped": "duplicate"}
    assert len(store.vault_cards()) == 1 and len(list(imports.vault_pictures().iterdir())) == 1


def test_a_card_is_family_ask_unless_told_and_the_tagger_is_beneath_the_callers_fields(home):
    source = picture(home / "c.png", kind="PNG")
    seen = []

    def tagger(card):
        seen.append(card)
        return {"words": ["rain"], "family": "ok", "title": "From the model", "secret_key": "dropped"}
    answer = imports.add_picture(source, {"title": "Mine"}, tag=tagger)
    card = store.vault_cards()[answer["card_id"]]["card"]
    assert card["title"] == "Mine" and card["family"] == "ok" and card["words"] == ["rain"] and "secret_key" not in card
    assert seen[0]["family"] == "ask" and card["file"].endswith(".png")


def test_without_tags_a_picture_is_refused_and_nothing_is_written(home):
    source = picture(home / "d.jpg")
    with pytest.raises(imports.Refused, match="words"):
        imports.add_picture(source, {})
    assert store.vault_cards() == {} and list(imports.vault_pictures().iterdir()) == []


def test_a_webp_is_added_and_an_animated_one_a_gif_and_a_text_file_are_not(home):
    imports.add_picture(picture(home / "w.webp", kind="WEBP"), {"words": ["rain"]})
    frames = [Image.new("RGB", (32, 32), c) for c in ((255, 0, 0), (0, 255, 0))]
    moving = home / "m.webp"
    frames[0].save(moving, "WEBP", save_all=True, append_images=frames[1:], duration=100)
    gif = picture(home / "g.gif", kind="GIF")
    text = home / "t.jpg"
    text.write_text("not a picture")
    for bad in (moving, gif, text):
        with pytest.raises(imports.Refused):
            imports.add_picture(bad, {"words": ["rain"]})
    assert len(store.vault_cards()) == 1


def test_an_unknown_field_a_link_a_missing_file_and_a_card_that_does_not_check_are_refused(home):
    source = picture(home / "e.jpg")
    link = home / "link.jpg"
    link.symlink_to(source)
    for call in (lambda: imports.add_picture(source, {"words": ["rain"], "file": "x"}),
                 lambda: imports.add_picture(link, {"words": ["rain"]}),
                 lambda: imports.add_picture(home / "nope.jpg", {"words": ["rain"]}),
                 lambda: imports.add_picture(source, {"words": ["rain"], "family": "yes"}),
                 lambda: imports.add_picture(source, {"words": ["not-a-tag"]})):
        with pytest.raises(imports.Refused):
            call()
    assert store.vault_cards() == {}


def test_the_camera_rotation_counts_for_the_size(home):
    image = Image.new("RGB", (60, 40), (5, 5, 5))
    tags = Image.Exif()
    tags[0x0112] = 6  # rotate 90
    image.save(home / "r.jpg", "JPEG", exif=tags)
    answer = imports.add_picture(home / "r.jpg", {"words": ["rain"]})
    card = store.vault_cards()[answer["card_id"]]["card"]
    assert (card["w"], card["h"]) == (40, 60)
