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


def test_a_no_op_is_not_written_or_stamped_and_duplicates_collapse():
    assert edit(["a"], {"kind": "poster", "add_tags": ["rain"], "remove_tags": ["snow"]}) == []  # a is already all of that
    assert raw("a")[1] is None
    assert edit(["b"], {"add_tags": ["sun", "sun"]}) == ["b"] and raw("b")[0]["words"] == ["rain", "snow", "sun"]
    store.save_vault_cards([("7", card("7"), "0" * 64, "2026-12-14T00:00:00+01:00", None)])
    assert edit([7, "7"], {"kind": "photo"}) == ["7"]


def test_kind_can_be_cleared_and_a_bad_stored_kind_is_repaired_by_a_kind_change():
    edit(["a"], {"kind": None})
    assert "kind" not in raw("a")[0] and raw("a")[1] is not None
    with closing(store.connect()) as connection:
        connection.execute("UPDATE vault_cards SET card = ? WHERE card_id = 'd'", (json.dumps(card("d", ["sun"], kind="illustration")),))
        connection.commit()
    assert "d" not in [c["card_id"] for c in cards.listing()]
    assert edit(["d"], {"kind": "drawing"}) == ["d"] and raw("d")[0]["kind"] == "drawing"
    vault.check_card(card("x", kind=""), {"rain"})  # an empty kind reads as none


def test_a_naive_time_is_refused_and_a_busy_vault_is_said_so(tmp_path):
    with pytest.raises(cards.CardsError, match="offset"):
        edit(["a"], {"kind": "photo"}, datetime(2026, 12, 14, 12, 0))
    other = store.connect()
    other.execute("BEGIN IMMEDIATE")
    try:
        mine = store.connect()
        mine.execute("PRAGMA busy_timeout = 50")
        with pytest.raises(cards.CardsError, match="busy"):
            cards.edit(["a"], {"kind": "photo"}, mine)
        mine.close()
    finally:
        other.rollback()
        other.close()


def test_the_listing_carries_what_the_vault_needs_to_draw_a_card_on_the_wall():
    """#424: framing, focus and the picture's size come with the list, so the Vault needs no call per card."""
    own = {"mode": "fill", "zoom": 1.2, "mat": 0.05, "mat_colour": "#e8e2d4"}
    store.save_vault_cards([("f", card("f", framing=own, focus=[0.3, 0.6], w=900, h=700), "0" * 64, "2026-12-14T00:00:00+01:00", None)])
    found = {row["card_id"]: row for row in cards.listing()}
    assert found["f"]["framing"] == own and found["f"]["focus"] == [0.3, 0.6] and (found["f"]["w"], found["f"]["h"]) == (900, 700)
    assert found["a"]["framing"] is None and found["a"]["focus"] == [0.5, 0.5]
