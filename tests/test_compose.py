"""The composer's shared parts: plug-in data, the page file and its cleanup, the picture block (the layout model is
retired, #14 slice 6; the template screens are in test_compose_templates.py)."""
import json
import os
from datetime import date, datetime
from pathlib import Path

import pytest

from wandbild import blocks, compose, store

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
CELL = [[{"block": "tomorrow"}], [{"block": "bin"}]]
DAY = date(2026, 12, 9)


@pytest.fixture(autouse=True)
def setup():
    store.migrate()


def composer(tmp_path, data=SAMPLE, **kwargs):
    return compose.Composer(lambda name: blocks.Part(data), state=tmp_path / "state", **kwargs)


def page_of(made, screen="evening"):
    return made.template_page("art-1-3-right-2col", CELL, "sun", screen, DAY)


def test_runner_data_reads_the_runner_and_its_old_flag():
    class Runner:
        def data(self, name, source="live"):
            return {"data": {"a": 1}, "fetched_at": "2026-12-09T06:05:00+01:00", "old": True}
    part = compose.runner_data(Runner())("hallway")
    assert part.data == {"a": 1} and part.old and part.fetched_at == datetime.fromisoformat("2026-12-09T06:05:00+01:00")
    assert compose.runner_data(None)("hallway").data is None


def test_the_page_is_written_to_the_state_never_under_design(tmp_path):
    made = composer(tmp_path, folder=tmp_path / "none")
    page = page_of(made)
    assert page.parent == tmp_path / "state" / "pages" and page.name.startswith("evening-")
    assert page_of(made) == page
    old = page.with_name("evening-" + "0" * 24 + ".html")
    old.write_text("x")
    os.utime(old, (0, 0))
    page_of(made)
    assert not old.exists() and page.exists()
    assert not page.resolve().is_relative_to(ROOT / "design")


def test_tidy_keeps_another_screen_whose_id_starts_alike(tmp_path):
    made = composer(tmp_path, folder=tmp_path / "none")
    page = page_of(made, "school")
    other = page.with_name("school-morning-" + "0" * 24 + ".html")
    other.write_text("x")
    os.utime(other, (0, 0))
    page_of(made, "school")
    assert other.exists()


def test_a_composed_page_is_the_owners_only(tmp_path):
    assert page_of(composer(tmp_path, folder=tmp_path / "none")).stat().st_mode & 0o777 == 0o600


def test_a_reused_page_stays_when_the_pages_folder_is_a_link(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "pages").symlink_to(real)
    made = composer(tmp_path, folder=tmp_path / "none")
    page = page_of(made, "school")
    os.utime(page, (0, 0))  # older than a day, and still the page this text makes
    assert page_of(made, "school") == page
    assert page.is_file()


def test_every_wall_is_a_colour_of_the_design():
    css = (ROOT / "design" / "components" / "components.css").read_text()
    assert all(f".wall-{wall}{{" in css for wall in blocks.WALLS)


def test_a_picture_without_a_card_says_so():
    markup = blocks.render({"block": "picture", "at": 4}, blocks.Part(SAMPLE), DAY, lambda *a: "", "p", lambda *a: None)
    assert '<div class="nopic">Kein Bild</div>' in markup and "museum" not in markup


def test_a_childs_stored_colour_reaches_the_timetable_card_and_an_adult_is_ignored(tmp_path):
    from wandbild import people
    people.create({"name": "Mia", "kind": "child", "colour": "#B52B78"})
    people.create({"name": "Jonas", "kind": "adult", "colour": "#1F5C70"})
    assert compose.child_colours() == {"mia": "#b52b78"}
    cell = [[{"block": "timetable", "child": 0}], [{"block": "timetable", "child": 1}]]
    page = composer(tmp_path, folder=tmp_path / "none").template_page("art-1-3-right-2col", cell, "sun", "evening", DAY)
    html = page.read_text()
    assert 'style="background:var(--wb-person-raspberry)"' in html 
    assert html.count("--wb-person-") == 1 and 'class="block none plan two">' in html  # the second child has none: unchanged


def test_two_children_with_one_name_take_the_first_added_and_an_unmatched_card_keeps_the_alternation():
    from wandbild import people
    people.create({"name": "Mia", "kind": "child", "colour": "#B52B78"})
    people.create({"name": "MIA", "kind": "child", "colour": "#1F5C70"})
    assert compose.child_colours() == {"mia": "#b52b78"}
    out = blocks.render({"block": "timetable", "child": 0, "day": "today"}, blocks.Part(SAMPLE), DAY,
                        lambda word, at, place: "", "s/1", colours={"someone else": "#b52b78"})
    assert "style=" not in out


def test_a_plain_block_reads_the_data_of_its_own_plugin_not_the_hallway(tmp_path):
    asked = []

    def data_for(name):
        asked.append(name)
        return blocks.Part({"today": 4}, title="Pollen") if name == "pollen" else blocks.Part(SAMPLE)
    made = compose.Composer(data_for, state=tmp_path / "state")
    page = made.template_page("art-1-3-right-2col", [[{"block": "plain", "plugin": "pollen"}], [{"block": "bin"}]], "sun", "evening", DAY)
    assert sorted(asked) == ["hallway", "pollen"]
    html = page.read_text()
    assert "<h3>Pollen</h3>" in html and "<li>today: 4</li>" in html and "Papier" in html


def test_runner_data_gives_a_config_plugin_its_name_and_marks_data_older_than_three_old_afters(tmp_path):
    from datetime import timedelta
    from wandbild.plugins import configured
    plugin = configured.ConfiguredPlugin("pollen", configured.check(
        {"name": "Pollen", "url": "https://pollen.example.org/a", "interval": 3600, "fields": [{"path": "a", "key": "a"}]}, resolve=False))
    now = datetime(2026, 12, 15, 12, 0).astimezone()

    class Runner:
        plugins = {"pollen": plugin}
        clock = staticmethod(lambda: now)
        fetched = now - timedelta(hours=5)

        def data(self, name, source="live"):
            return {"data": {"a": 1}, "fetched_at": self.fetched.isoformat(), "old": True}
    runner = Runner()
    part = compose.runner_data(runner)("pollen")
    assert part.title == "Pollen" and part.old and part.too_old is False  # old_after is 2 h: 5 h is old, not yet gone
    runner.fetched = now - timedelta(hours=7)
    assert compose.runner_data(runner)("pollen").too_old is True


def test_a_config_plugin_with_no_data_yet_keeps_its_name_and_data_is_judged_in_real_seconds_across_a_dst_change():
    from datetime import timedelta
    from wandbild import playlist
    from wandbild.plugins import configured
    plugin = configured.ConfiguredPlugin("pollen", configured.check(
        {"name": "Pollen", "url": "https://pollen.example.org/a", "interval": 1800, "old_after": 3600, "fields": [{"path": "a", "key": "a"}]}, resolve=False))

    class Runner:
        plugins = {"pollen": plugin}
        clock = staticmethod(lambda: datetime(2026, 3, 29, 4, 0, tzinfo=playlist.TZ))
        row = None

        def data(self, name, source="live"):
            return self.row
    runner = Runner()
    assert compose.runner_data(runner)("pollen").title == "Pollen" and compose.runner_data(runner)("pollen").data is None
    runner.row = {"data": {"a": 1}, "fetched_at": datetime(2026, 3, 29, 0, 30, tzinfo=playlist.TZ).isoformat(), "old": True}
    assert compose.runner_data(runner)("pollen").too_old is False  # 2.5 h of real time (3.5 h of wall clock) against a 3 h limit
