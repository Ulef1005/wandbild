"""The composer: a layout and plug-in data to the page the renderer opens."""
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path

import pytest

from wandbild import blocks, compose, layouts, store, vault
from wandbild.render import Renderer

ROOT = Path(__file__).resolve().parent.parent
PICS = ROOT / "design" / "sources" / "blocks" / "pics"
EVENING = ROOT / "design" / "screens" / "09-evening" / "light-1920-evening.html"
SAMPLE = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
TWO = {**SAMPLE, "timetable_tomorrow": [
    {"name": "Kind A", "until": "12:15", "lessons": [{"n": "Deutsch", "t": "8:00", "s": ""},
                                                     {"n": "Musik", "t": "8:55", "s": ""}], "gear": [], "changes": 0},
    {"name": "Kind B", "until": "11:45", "lessons": [{"n": "Werken", "t": "8:00", "s": ""}], "gear": [], "changes": 0}]}
LAYOUT = {"wall": "evening", "blocks": [
    {"block": "tomorrow", "at": 1}, {"block": "bin", "at": 3},
    {"block": "timetable", "at": 4, "child": 0, "day": "tomorrow"},
    {"block": "timetable", "at": 5, "child": 1, "day": "tomorrow"}, {"block": "birthday", "at": 6}]}
DAY = date(2026, 12, 9)


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    store.migrate()
    folder = tmp_path / "layouts"
    folder.mkdir()
    (folder / "evening-test.json").write_text(json.dumps(LAYOUT))
    monkeypatch.setattr(layouts, "FOLDER", folder)


def vault_with(tmp_path, words, places="j"):
    folder = tmp_path / "vault"
    (folder / "pictures").mkdir(parents=True)
    shutil.copy(PICS / "sun.jpg", folder / "pictures" / "sun.jpg")
    cards = [{"id": 1, "title": "Invented", "words": list(words), "also": [], "family": "ok", "places": places,
              "focus": [0.5, 0.3], "trim": [0, 0, 0, 0], "file": "sun.jpg", "private": False, "w": 800, "h": 600}]
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": cards}))
    vault.import_(folder)
    return folder


def composer(tmp_path, data=TWO, **kwargs):
    return compose.Composer(lambda name: blocks.Part(data), state=tmp_path / "state", **kwargs)


def structure(html):
    wall = re.search(r'<main class="([^"]*)"', html).group(1)
    return wall, re.findall(r'<section[^>]*class="block ([^"]*)"', html)


def test_the_evening_layout_has_the_structure_of_the_approved_evening(tmp_path):
    html = composer(tmp_path, folder=tmp_path / "none").html("evening-test", DAY)
    want = structure(EVENING.read_text())
    assert structure(html) == (want[0], [c.strip() for c in want[1]])
    assert 'style="grid-row:1;grid-column:1 / span 2"' in html and 'style="grid-row:2;grid-column:3"' in html
    for sheet in compose.STYLES:
        assert (ROOT / "design" / sheet).as_uri() in html


def test_a_picture_comes_from_the_vault_with_its_hash_and_no_fit_shows_the_word(tmp_path):
    folder = vault_with(tmp_path, ["sun"])
    html = composer(tmp_path, folder=folder, remember=False).html("evening-test", DAY)
    sha = store.vault_cards()["1"]["sha256"]
    assert f'data-sha256="{sha}"' in html and (folder / "pictures" / "sun.jpg").resolve().as_uri() in html
    assert "object-position:50% 30%" in html
    assert '<div class="nopic">Geburtstag</div>' in html  # no card has the word: the design's German label
    assert not (store.state_dir() / "vault-shown.json").exists()  # remember=False writes nothing


def test_the_page_is_written_to_the_state_never_under_design(tmp_path):
    made = composer(tmp_path, folder=tmp_path / "none")
    page = made.page("evening-test", "evening", DAY)
    assert page.parent == tmp_path / "state" / "pages" and page.name.startswith("evening-")
    assert made.page("evening-test", "evening", DAY) == page
    old = page.with_name("evening-" + "0" * 24 + ".html")
    old.write_text("x")
    import os
    os.utime(old, (0, 0))
    made.page("evening-test", "evening", DAY)
    assert not old.exists() and page.exists()
    assert not page.resolve().is_relative_to(ROOT / "design")


def test_without_data_every_block_keeps_its_place(tmp_path):
    html = composer(tmp_path, data=None, folder=tmp_path / "none").html("evening-test", DAY)
    assert html.count('class="block none') == 5


def test_runner_data_reads_the_runner_and_its_old_flag():
    class Runner:
        def data(self, name, source="live"):
            return {"data": {"a": 1}, "fetched_at": "2026-12-09T06:05:00+01:00", "old": True}
    part = compose.runner_data(Runner())("hallway")
    assert part.data == {"a": 1} and part.old and part.fetched_at == datetime.fromisoformat("2026-12-09T06:05:00+01:00")
    assert compose.runner_data(None)("hallway").data is None


def test_a_layout_slot_renders_at_3840_from_the_composed_page(tmp_path, monkeypatch):
    runs = []

    class Child:
        def __init__(self, command, **kwargs):
            self.command, self.pid, self.returncode = command, 99999999, 0

        def communicate(self, timeout=None):
            runs.append(self.command)
            Path(self.command[4]).write_bytes(b"\xff\xd8jpeg")
            return "", ""
    from wandbild import render
    monkeypatch.setattr(render.subprocess, "Popen", lambda command, **kwargs: Child(command, **kwargs))
    renderer = Renderer(tmp_path / "state", composer=composer(tmp_path, folder=tmp_path / "none"))
    out = renderer({"screen": "evening", "layout": "evening-test", "start": "2026-12-09T18:00:00+01:00"},
                   {"resolution": "3840x2160"})
    assert out.is_file() and runs[0][-3:] == ["2.0", "90", "1080"]
    assert Path(runs[0][3]).parent == tmp_path / "state" / "pages"
    assert "Donnerstag, 10. Dezember" in Path(runs[0][3]).read_text()


def test_the_tomorrow_layout_is_valid_and_the_sample_playlist_composes_it_as_a_template(monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
    from wandbild import playlist
    assert layouts.load("tomorrow")["wall"] == "evening"
    sample = playlist.load_sample()
    tomorrow = sample["screens"]["tomorrow"]
    assert tomorrow["template"] == "art-1-3-right-2col" and not {"layout", "html"} & set(tomorrow)
    assert [entry["block"] for column in tomorrow["blocks"] for entry in column] == [
        "tomorrow", "timetable", "timetable", "bin", "birthday"]  # the five blocks of the layout, now in two columns
    store.check_playlist(sample)


def test_the_layout_preview_route(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from wandbild import render
    from wandbild.app import app
    pages = []

    class Child:
        def __init__(self, command, **kwargs):
            self.command, self.pid, self.returncode = command, 99999999, 0

        def communicate(self, timeout=None):
            pages.append(Path(self.command[3]).read_text())
            Path(self.command[4]).write_bytes(b"\xff\xd8jpeg")
            return "", ""
    monkeypatch.setattr(render.subprocess, "Popen", lambda command, **kwargs: Child(command, **kwargs))
    auth = {"Authorization": "Bearer test-token"}
    with TestClient(app) as client:
        assert client.get("/api/v1/preview/layouts/evening-test").status_code == 401
        answer = client.get("/api/v1/preview/layouts/evening-test", params={"source": "sample", "day": "2026-12-09"},
                            headers=auth)
        assert answer.status_code == 200 and answer.headers["content-type"] == "image/jpeg"
        assert answer.content == b"\xff\xd8jpeg"
        assert client.get("/api/v1/preview/layouts/nope", headers=auth).status_code == 404
        assert client.get("/api/v1/preview/layouts/Bad_Id", headers=auth).status_code == 422
        assert client.get("/api/v1/preview/sheet").status_code == 401
        monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
        sheet = client.get("/api/v1/preview/sheet", params={"source": "sample"}, headers=auth)
        assert sheet.status_code == 200 and sheet.content == b"\xff\xd8jpeg"
    assert "Donnerstag, 10. Dezember" in pages[0] and "Oma Beispiel" in pages[0]
    assert not list((store.state_dir() / "preview").rglob("*.*"))  # neither the page nor the picture is kept
    assert not (store.state_dir() / "vault-shown.json").exists()


def test_the_preview_sheet_has_every_block_on_three_walls(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
    used = {entry["block"] for name in compose.SHEET for entry in layouts.load(name)["blocks"]}
    assert used == set(blocks.BLOCKS)
    html = composer(tmp_path, folder=tmp_path / "none").html(list(compose.SHEET), DAY)
    assert html.count("<main ") == 3 and 'content="1920 3240"' in html


def test_the_sheet_renders_three_walls_high(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
    runs = []

    class Child:
        def __init__(self, command, **kwargs):
            self.command, self.pid, self.returncode = command, 99999999, 0

        def communicate(self, timeout=None):
            runs.append(self.command)
            Path(self.command[4]).write_bytes(b"\xff\xd8jpeg")
            return "", ""
    from wandbild import render
    monkeypatch.setattr(render.subprocess, "Popen", lambda command, **kwargs: Child(command, **kwargs))
    renderer = Renderer(tmp_path / "state", composer=composer(tmp_path, folder=tmp_path / "none"))
    renderer({"screen": "sheet", "layout": list(compose.SHEET), "start": "2026-12-09"}, {"resolution": "1920x1080"})
    assert runs[0][-1] == "3240"


def test_tidy_keeps_another_screen_whose_id_starts_alike(tmp_path):
    import os
    made = composer(tmp_path, folder=tmp_path / "none")
    page = made.page("evening-test", "school", DAY)
    other = page.with_name("school-morning-" + "0" * 24 + ".html")
    other.write_text("x")
    os.utime(other, (0, 0))
    made.page("evening-test", "school", DAY)
    assert other.exists()


def test_a_composed_page_is_the_owners_only(tmp_path):
    page = composer(tmp_path, folder=tmp_path / "none").page("evening-test", "evening", DAY)
    assert page.stat().st_mode & 0o777 == 0o600


SCHOOL_MORNING = ROOT / "design" / "screens" / "02-school-morning" / "light-1920.html"


def test_the_school_morning_has_the_structure_of_the_approved_s6(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
    folder = vault_with(tmp_path, ["rain"], places="jf")
    data = {**TWO, "timetable_today": TWO["timetable_tomorrow"],
            "weather": {**SAMPLE["weather"], "cond": "leichter Regen"}}
    html = composer(tmp_path, data=data, folder=folder).html("school-morning", DAY)
    wall, sections = structure(html)
    want = structure(SCHOOL_MORNING.read_text())
    assert (wall, sections) == (want[0], [c.strip() for c in want[1]])
    assert '<div class="box" style="width:589px;height:446px">' in html  # 800 x 600 at 430 high, plus the frame
    assert (folder / "pictures" / "sun.jpg").as_uri() in html and "Mittwoch, 9. Dezember" in html


def test_a_picture_without_a_card_says_so(tmp_path):
    markup = blocks.render({"block": "picture", "at": 4}, blocks.Part(SAMPLE), DAY, lambda *a: "", "p", lambda *a: None)
    assert '<div class="nopic">Kein Bild</div>' in markup and "museum" not in markup


def test_two_blocks_of_one_page_get_two_cards_when_two_fit(tmp_path, monkeypatch):
    monkeypatch.setattr(layouts, "FOLDER", ROOT / "wandbild" / "layouts")
    folder = vault_with(tmp_path, ["rain"], places="jf")
    shutil.copy(PICS / "sun.jpg", folder / "pictures" / "other.jpg")
    cards = json.loads((folder / "cards.json").read_text())
    cards["cards"].append({**cards["cards"][0], "id": 2, "file": "other.jpg"})
    (folder / "cards.json").write_text(json.dumps(cards))
    vault.import_(folder)
    data = {**TWO, "weather": {**SAMPLE["weather"], "cond": "Regen"}}
    html = composer(tmp_path, data=data, folder=folder).html("school-morning", DAY)
    assert (folder / "pictures" / "sun.jpg").as_uri() in html and (folder / "pictures" / "other.jpg").as_uri() in html


def test_a_reused_page_stays_when_the_pages_folder_is_a_link(tmp_path):
    import os
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "pages").symlink_to(real)
    made = composer(tmp_path, folder=tmp_path / "none")
    page = made.page("evening-test", "school", DAY)
    os.utime(page, (0, 0))  # older than a day, and still the page this text makes
    assert made.page("evening-test", "school", DAY) == page
    assert page.is_file()
