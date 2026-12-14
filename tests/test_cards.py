"""The vault card listing, tag counts and bulk edit (#20 slice 1). Every card here is invented."""
import json
from contextlib import closing
from datetime import datetime, timezone

import pytest

from wandbild import cards, store, vault


def card(card_id, words=("rain",), also=(), family="ok", kind=None, **extra):
    found = {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": list(also), "family": family,
             "places": "w", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False,
             "w": 800, "h": 600, **extra}
    if kind:
        found["kind"] = kind
    return found


@pytest.fixture(autouse=True)
def vault_rows():
    store.migrate()
    rows = [("a", card("a", ["rain"], kind="poster")), ("b", card("b", ["rain", "snow"], kind="photo")),
            ("c", card("c", ["snow"], ["rain"], family="ask", kind="drawing")), ("d", card("d", ["sun"])),
            ("r", card("r", ["rain"]))]
    store.save_vault_cards([(card_id, body, "0" * 64, "2026-12-14T00:00:00+01:00", "2026-12-14" if card_id == "r" else None)
                            for card_id, body in rows])


def raw(card_id):
    with closing(store.connect()) as connection:
        row = connection.execute("SELECT card, edited_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
    return json.loads(row[0]), row[1]


def edit(ids, changes, now=None):
    with closing(store.connect()) as connection:
        found = cards.edit(ids, changes, connection, now)
        connection.commit()
    return found


def test_kind_is_optional_and_one_of_four():
    vault.check_card(card("x"), {"rain"})
    for kind in vault.KINDS:
        vault.check_card(card("x", kind=kind), {"rain"})
    with pytest.raises(ValueError, match="kind"):
        vault.check_card(card("x", kind="sculpture"), {"rain"})


def test_listing_filters_by_tag_kind_and_check_first_and_skips_retired():
    assert [c["card_id"] for c in cards.listing()] == ["a", "b", "c", "d"]
    assert [c["card_id"] for c in cards.listing("rain")] == ["a", "b", "c"]  # c has rain in `also`
    assert [c["card_id"] for c in cards.listing(kind="photo")] == ["b"]
    assert [c["card_id"] for c in cards.listing("rain", "drawing")] == ["c"]
    assert [c["card_id"] for c in cards.listing(review=True)] == ["c"]
    assert cards.listing("nothing") == []
    assert cards.listing()[0]["kind"] == "poster" and cards.listing()[3]["kind"] is None
    with pytest.raises(cards.CardsError, match="kind is one of"):
        cards.listing(kind="sculpture")


def test_counts_cover_every_tag_and_mark_a_thin_one_few():
    found = {row["tag"]: row for row in cards.counts()}
    assert found["rain"]["count"] == 3 and found["rain"]["few"] is True  # retired r is not counted
    assert found["snow"]["count"] == 2 and found["sun"]["count"] == 1
    assert all(row["few"] == (row["count"] < cards.FEW) for row in found.values()) and len(found) >= 30
    assert "Family friendly" not in {row["topic"] for row in cards.counts()}  # it holds no tags, so it is never marked


NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def test_edit_adds_and_removes_tags_sets_kind_and_family_and_stamps_edited_at():
    assert edit(["a", "d"], {"add_tags": ["snow"], "kind": "artwork", "family": "no"}, NOW) == ["a", "d"]
    body, stamped = raw("a")
    assert body["words"] == ["rain", "snow"] and body["kind"] == "artwork" and body["family"] == "no"
    assert stamped == NOW.isoformat() and raw("b")[1] is None
    edit(["b"], {"remove_tags": ["rain"]})
    assert raw("b")[0]["words"] == ["snow"]
    edit(["c"], {"add_tags": ["rain"]})  # a tag already in `also` moves to `words`
    body = raw("c")[0]
    assert body["words"] == ["snow", "rain"] and body["also"] == []


def test_edit_is_all_or_nothing():
    for ids, changes, why in [(["a", "zzz"], {"kind": "poster"}, "not in the vault"), (["a", "r"], {"kind": "poster"}, "retired"),
                              (["a"], {"add_tags": ["nonsense"]}, "not in the word list"), (["a"], {"kind": "sculpture"}, "kind is one of"),
                              (["a"], {"family": "retired"}, "family is one of"), (["a"], {"remove_tags": ["rain"]}, "no tag"),
                              (["a", "b"], {"add_tags": ["sun"], "remove_tags": ["sun"]}, "added and removed"),
                              (["a"], {"colour": "red"}, "unknown change"), (["a"], {}, "at least one"), ([], {"kind": "poster"}, "list of card ids"),
                              (["a"], {"add_tags": "sun"}, "list of tag names")]:
        with pytest.raises(cards.CardsError, match=why):
            edit(ids, changes)
    assert raw("a")[0]["words"] == ["rain"] and raw("a")[1] is None and raw("b")[1] is None


def test_an_edited_card_is_left_alone_by_the_folder_import_and_a_repeated_id_counts_once():
    assert edit(["a", "a"], {"kind": "photo"}) == ["a"]
    store.save_vault_cards([("a", card("a", ["sun"], kind="poster"), "1" * 64, "2026-12-15T00:00:00+01:00", None)])
    assert raw("a")[0]["kind"] == "photo" and raw("a")[0]["words"] == ["rain"]
