"""Bring your own pictures: what the file knows is filled in, the rest is quick to add, and nothing private leaks."""
import io
import os
import time
from datetime import date

import pytest
from PIL import Image

from pictures import jpeg, png
from wandbild import db, intake, library, look


def test_a_photo_brings_its_date_season_title_and_words(home):
    got = library.add(jpeg(taken="2025:07:14 10:00:00", title="At the lake", windows_words="Strand;Oma Resi"), "IMG_1.jpg")
    assert (got["title"], got["taken"], got["date"]) == ("At the lake", "2025-07-14", "2025")
    assert got["tags"] == ["oma-resi", "sea", "summer", "wide"]
    assert got["private"] and not got["reviewed"] and got["new"]


def test_the_season_follows_the_hemisphere(home):
    db.put_setting("southern", True)
    assert library.add(jpeg(taken="2025:07:14 10:00:00"))["tags"] == ["wide", "winter"]


def test_location_and_other_hidden_data_are_not_kept(home):
    got = library.add(jpeg(gps=True, title="Secret place", taken="2025:07:14 10:00:00"))
    for thumb in (False, True):
        kept = library.file_of(got["sha"], thumb)
        assert not dict(Image.open(kept).getexif()) and b"Exif" not in kept.read_bytes()
        assert kept.stat().st_mode & 0o077 == 0


def test_a_turned_photo_stands_upright(home):
    got = library.add(jpeg(size=(600, 400), rotate=6))
    assert (got["width"], got["height"]) == (400, 600)


def test_a_large_picture_is_kept_at_the_size_of_a_4k_screen(home):
    got = library.add(jpeg(size=(6000, 3000)))
    assert (got["width"], got["height"]) == (3840, 1920)


def test_transparent_parts_become_white(home):
    assert library.add(png())["colour"] == "#ffffff"


@pytest.mark.parametrize("name, title", [
    ("summer_at-the-lake.jpg", "summer at the lake"), ("IMG_2041.jpg", ""), ("DSC00012.JPG", ""),
    ("PXL_20250714_1.jpg", ""), ("WhatsApp Image 2025-07-14.jpeg", ""), ("9f8b7c6d5e4f3a2b1c0d.jpg", ""),
    ("C:\\Fotos\\Hafen.jpg", "Hafen")])
def test_a_file_name_is_a_title_only_when_a_person_wrote_it(name, title):
    assert library.title_from(name) == title


def test_the_same_file_twice_is_one_picture_and_keeps_its_changes(home):
    first = library.add(jpeg())
    library.change([first["id"]], {"title": "Mine"})
    again = library.add(jpeg())
    assert again["id"] == first["id"] and again["title"] == "Mine" and not again["new"]


@pytest.mark.parametrize("data", [b"", b"hello", b"\xff\xd8\xff broken", jpeg(size=(100, 900))])
def test_a_file_that_cannot_be_used_is_refused_with_a_sentence(home, data):
    with pytest.raises(intake.Refused, match=r"\.$"):
        library.add(data)
    assert library.find() == []


def test_many_pictures_are_tagged_together_and_keep_their_own_tags(home):
    a, b = library.add(jpeg("red"), tags=["sea"])["id"], library.add(jpeg("blue"))["id"]
    both = library.change([a, b], {"add_tags": ["Oma Resi", "Birthday"], "topic": "people", "reviewed": True})
    assert [picture["tags"] for picture in both] == [["birthday", "oma-resi", "sea", "wide"], ["birthday", "oma-resi", "wide"]]
    topics = {tag["name"]: tag["topic"] for tag in library.tags()}
    assert (topics["oma-resi"], topics["birthday"]) == ("people", "occasion")


def test_a_mistake_in_a_change_changes_nothing(home):
    a = library.add(jpeg())["id"]
    for wrong in ({"starts": "13-40"}, {"private": "yes"}, {"colour": "x"}, {"focus_x": 2}, {"tags": "sea"}):
        with pytest.raises(ValueError):
            library.change([a], {"title": "New"} | wrong)
    with pytest.raises(library.Wrong):
        library.change([a, 999], {"title": "New"})
    assert library.get(a)["title"] == ""


def test_find_by_words_tags_and_state(home):
    a = library.add(jpeg("red"), tags=["sea"], title="Harbour 100%")["id"]
    b = library.add(jpeg("blue"), title="Forest")["id"]
    ids = lambda **query: {picture["id"] for picture in library.find(**query)}  # noqa: E731
    assert ids(text="harb") == ids(text="sea") == ids(tags=["sea"]) == ids(text="100%") == {a}
    assert ids(only="untagged") == {b} and ids(only="new") == {a, b}


@pytest.mark.parametrize("starts, ends, day, shown", [
    (None, None, (5, 1), True), ("12-20", "01-06", (1, 2), True), ("12-20", "01-06", (2, 2), False),
    ("06-01", "08-31", (7, 1), True), ("06-01", "08-31", (9, 1), False), ("03-09", None, (3, 9), True)])
def test_a_picture_can_have_its_own_dates(starts, ends, day, shown):
    assert library.in_dates({"starts": starts, "ends": ends}, date(2026, *day)) is shown


def test_a_folder_is_added_with_its_subfolders_as_tags(home, tmp_path_factory):
    place = tmp_path_factory.mktemp("photos")
    (place / "Winter" / "Tirol").mkdir(parents=True)
    (place / "Winter" / "Tirol" / "a.jpg").write_bytes(jpeg())
    (place / "broken.jpg").write_bytes(b"no")
    added, known, refused = library.add_folder(place)
    assert (added, known, len(refused)) == (1, 0, 1)
    assert library.find()[0]["tags"] == ["tirol", "wide", "winter"]


def test_removing_a_picture_removes_its_files(home):
    got = library.add(jpeg())
    library.remove([got["id"]])
    assert library.find() == [] and not list(library.folder().iterdir())


def test_clean_orphans_removes_only_unknown_picture_and_part_files(home):
    kept = library.add(jpeg())
    folder = library.folder()
    orphan_sha = "0" * 64
    orphan = folder / f"{orphan_sha}.jpg"
    orphan_thumb = folder / f"{orphan_sha}.thumb.jpg"
    part = folder / f".{kept['sha']}.jpg.123.part"
    other = folder / "notes.txt"
    for path in (orphan, orphan_thumb, part, other):
        path.write_bytes(b"data")
    old = time.time() - 3700
    os.utime(part, (old, old))
    library.clean_orphans()
    assert orphan.exists() and orphan_thumb.exists()
    assert not part.exists()
    assert library.file_of(kept["sha"]).exists() and library.file_of(kept["sha"], thumb=True).exists()
    assert other.exists()


def test_clean_orphans_removes_only_stale_part_files(home):
    folder = library.folder()
    stale = folder / ".stale.jpg.123.part"
    fresh = folder / ".fresh.jpg.456.part"
    stale.write_bytes(b"data")
    fresh.write_bytes(b"data")
    old = time.time() - 3700
    os.utime(stale, (old, old))
    library.clean_orphans()
    assert not stale.exists()
    assert fresh.exists()


def test_removing_a_picture_whose_row_is_gone(home):
    got = library.add(jpeg())
    with db.connect() as c:
        c.execute("DELETE FROM pictures WHERE id=?", (got["id"],))
    library.remove([got["id"]])
    assert library.find() == []
    assert library.file_of(got["sha"]).exists()


def test_a_picture_without_a_database_row_survives_a_start(home):
    folder = library.folder()
    orphan_sha = "0" * 64
    orphan = folder / f"{orphan_sha}.jpg"
    orphan_thumb = folder / f"{orphan_sha}.thumb.jpg"
    for path in (orphan, orphan_thumb):
        path.write_bytes(b"data")
    library.seed_tags()
    assert orphan.exists() and orphan_thumb.exists()


def test_starter_works_are_added_once_and_stay_removed(home, monkeypatch, tmp_path):
    starter = tmp_path / "starter"
    starter.mkdir()
    (starter / "a.jpg").write_bytes(jpeg())
    (starter / "collection.json").write_text('[{"id":"a","file":"a.jpg","title":"T","artist":"A","date":"1900",'
                                             '"museum":"M","url":"https://example.org","licence":"CC0 1.0","tags":["sea"]}]')
    monkeypatch.setattr(library, "STARTER", starter)
    assert library.add_starter() == 1 and not library.find()[0]["private"]
    library.remove([library.find()[0]["id"]])
    assert library.add_starter() == 0 and library.find() == []


def test_mat_zero_wins_over_a_house_mat():
    assert look.resolve({"mat": 6}, {}, look.checked({"mat": 0}))["mat"] == 0


@pytest.mark.parametrize("wrong", [{"mat": 99}, {"trim": 11}, {"mat": True}, {"wall": "red;}"}, {"frame": "neon"}, {"x": 1}, []])
def test_a_look_takes_only_what_can_be_drawn(wrong):
    with pytest.raises(look.Wrong):
        look.checked(wrong)


def test_a_new_tag_may_bring_its_topic(home):
    library.seed_tags()
    library.add(jpeg(), "x.jpg", tags=["people:Mia", "nonsense:thing", "summer"])
    topics = {tag["name"]: tag["topic"] for tag in library.tags()}
    assert (topics["mia"], topics["nonsensething"], topics["summer"]) == ("people", "subject", "season")
    assert [tag["name"] for tag in library.tags()][:4] == ["spring", "summer", "autumn", "winter"]


@pytest.mark.parametrize("size, tag", [((600, 400), "wide"), ((400, 600), "upright"), ((500, 510), "square")])
def test_the_shape_of_a_picture_is_a_tag(home, size, tag):
    assert library.add(jpeg(size=size))["tags"] == [tag]


def test_adult_is_a_tag_from_the_start_and_has_one_name(home):
    assert {"name": "adult", "topic": "subject", "pictures": 0, "main": 0} in library.tags()
    assert {library.tag_name(word) for word in ("Adult", "adults", "NSFW", "nudity")} == {"adult"}


def test_a_tag_can_be_only_in_the_background(home):
    picture = library.add(jpeg(), tags=["swimming", "mountains", "adult"], side=["mountains", "wide", "adult"])
    assert picture["side"] == ["mountains"] and picture["tags"][-1] == "mountains"
    counts = {tag["name"]: (tag["pictures"], tag["main"]) for tag in library.tags()}
    assert counts["mountains"] == (1, 0) and counts["swimming"] == (1, 1) and counts["sea"] == (0, 0)
    assert [found["id"] for found in library.find(tags=["mountains"])] == [picture["id"]]
    assert library.change([picture["id"]], {"add_tags": ["mountains"]})[0]["side"] == ["mountains"]
    assert library.change([picture["id"]], {"main_tags": ["mountains"], "side_tags": ["swimming"]})[0]["side"] == ["swimming"]
    assert library.change([picture["id"]], {"side_tags": ["adult"]})[0]["side"] == ["swimming"]
    with pytest.raises(library.Wrong):
        library.change([picture["id"]], {"side_tags": "swimming"})


def test_the_tags_of_an_earlier_version_are_all_main_tags(home, tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "old"))
    steps = db.STEPS
    monkeypatch.setattr(db, "STEPS", steps[:1])
    (tmp_path / "old").mkdir()
    db.migrate()
    with db.connect() as c:
        c.execute("INSERT INTO tags VALUES ('sea', 'subject')")
        c.execute("INSERT INTO pictures (id, sha, width, height, colour, added_at) VALUES (1, 'a', 1, 1, '#fff', 0)")
        c.execute("INSERT INTO picture_tags VALUES (1, 'sea')")
    monkeypatch.setattr(db, "STEPS", steps)
    db.migrate()
    assert (library.get(1)["tags"], library.get(1)["side"]) == (["sea"], [])
