"""How often a card was shown (#276, #21 slice 3): a count beside vault-shown.json, which keeps only the last day."""
import json
from datetime import date, timedelta

import pytest

from wandbild import store, vault

D1 = date(2026, 12, 14)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    (tmp_path / "pictures").mkdir()
    store.migrate()
    rows = []
    for name in ("a", "b"):
        (tmp_path / "pictures" / f"{name}.jpg").write_bytes(name.encode())
        rows.append((name, {"id": name, "title": name, "words": ["rain"], "also": [], "family": "ok", "places": "wf", "focus": [0.5, 0.5],
                            "trim": [0, 0, 0, 0], "file": f"{name}.jpg", "private": False, "w": 8, "h": 6},
                     vault._sha256(tmp_path / "pictures" / f"{name}.jpg"), "2026-12-14T00:00:00+01:00", None))
    store.save_vault_cards(rows)
    return tmp_path


def pick(block, day, **kw):
    return vault.pick("rain", "w", block, day, **kw)["card_id"]


def test_nothing_is_counted_before_a_card_is_shown_and_a_preview_counts_nothing(folder):
    assert vault.shown_counts() == {}
    pick("s/1", D1, remember=False)
    assert vault.shown_counts() == {}


def test_a_card_counts_once_a_day_however_often_it_is_picked_and_by_how_many_blocks(folder):
    first = pick("s/1", D1)
    assert pick("s/1", D1) == first and pick("s/1", D1) == first  # the block keeps its card all day
    assert vault.shown_counts() == {first: {"count": 1, "last": "2026-12-14"}}


def test_each_day_adds_one_and_last_is_the_latest_day(folder):
    seen = [pick("s/1", D1 + timedelta(days=n)) for n in range(4)]
    counts = vault.shown_counts()
    assert sum(row["count"] for row in counts.values()) == 4 and max(row["last"] for row in counts.values()) == "2026-12-17"
    assert set(seen) == set(counts) == {"a", "b"} and all(row["count"] == 2 for row in counts.values())


def test_the_count_outlives_vault_shown_which_keeps_only_the_last_day(folder):
    pick("s/1", D1)
    vault.shown_file().unlink()
    assert sum(row["count"] for row in vault.shown_counts().values()) == 1


def test_a_missing_or_damaged_count_file_is_no_counts_and_never_stops_a_pick(folder):
    pick("s/1", D1)
    vault.count_file().write_text("{not json")
    assert vault.shown_counts() == {}
    assert pick("s/2", D1 + timedelta(days=1)) in ("a", "b")
    vault.count_file().write_text(json.dumps({"cards": {"a": {"count": True, "last": "x"}, "b": {"count": 2, "last": "2026-12-01"}, "c": "no"}}))
    assert vault.shown_counts() == {"b": {"count": 2, "last": "2026-12-01"}}


def test_a_count_that_cannot_be_written_does_not_stop_the_picture(folder, monkeypatch):
    monkeypatch.setattr(vault, "_save_shown", lambda shown, target=None: (_ for _ in ()).throw(OSError("disk full")))
    assert pick("s/1", D1) in ("a", "b")
