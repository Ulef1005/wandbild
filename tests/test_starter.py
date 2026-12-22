"""The rule that keeps protected paintings out of the starter collection."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_starter  # noqa: E402

LONG_AGO, LATELY = str(date.today().year - 71), str(date.today().year - 70)


@pytest.mark.parametrize("makers, free", [([{"death_year": LONG_AGO}], True), ([{"death_year": LATELY}], False), ([], False),
                                          ([{"death_year": None}], False), ([{"death_year": "c. 1850"}], False), ([{}], False),
                                          ([{"death_year": LONG_AGO}, {"death_year": LATELY, "description": "Two"}], False)])
def test_only_artists_known_to_be_dead_for_70_years(makers, free):
    assert (fetch_starter.protected(makers) is None) is free


def test_one_refused_work_leaves_the_collection_as_it_was(tmp_path, monkeypatch):
    (tmp_path / "cma-1.jpg").write_bytes(b"before")
    monkeypatch.setattr(fetch_starter, "OUT", tmp_path)
    monkeypatch.setattr(fetch_starter, "WORKS", {1: "sea", 2: "sea"})
    monkeypatch.setattr(fetch_starter, "fetch", lambda number, tags: "2: refused" if number == 2 else ({"file": "cma-1.jpg"}, b"new"))
    assert fetch_starter.main() == 1
    assert [(path.name, path.read_bytes()) for path in tmp_path.iterdir()] == [("cma-1.jpg", b"before")]


def test_the_collection_and_its_files_belong_together():
    folder = ROOT / "wandbild" / "starter"
    listed = {entry["file"] for entry in json.loads((folder / "collection.json").read_text())}
    assert listed == {path.name for path in folder.glob("*.jpg")} == {f"cma-{number}.jpg" for number in fetch_starter.WORKS}
