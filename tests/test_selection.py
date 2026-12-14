"""The art-rule resolver and the card filter it feeds (#22 slice 1). Every card and rule here is invented."""
from datetime import date

from wandbild import selection, vault


def rule(rule_id, words=("rain",), on=True, never=(), **when):
    return {"id": rule_id, "name": rule_id, "on": on, "order": 0, "when": when, "words": list(words), "never": list(never)}


def row(card_id, words, places="w", family="ok", retired=None):
    return {"retired_at": retired, "card": {"id": card_id, "words": list(words), "also": [], "family": family, "places": places,
            "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False, "w": 8, "h": 6}}


DAY = date(2026, 12, 14)


def test_the_first_matching_rule_wins_and_no_match_is_none():
    rules = [rule("a", ["rain"], day_type="weekend"), rule("b", ["snow"], season="winter"), rule("c", ["sun"])]
    assert selection.resolve(rules, DAY, "morning", "school")["words"] == ["snow"]
    assert selection.resolve(rules[:1], DAY, "morning", "school") is None
    assert selection.resolve([], DAY, "morning", "school") is None


def test_an_off_rule_is_skipped():
    rules = [rule("a", ["rain"], on=False), rule("b", ["sun"])]
    assert selection.resolve(rules, DAY, "morning", "school")["rule"]["id"] == "b"


def test_slot_and_day_type_conditions():
    rules = [rule("a", ["rain"], day_type="school", slot="evening"), rule("b", ["sun"])]
    assert selection.resolve(rules, DAY, "evening", "school")["rule"]["id"] == "a"
    assert selection.resolve(rules, DAY, "morning", "school")["rule"]["id"] == "b"
    assert selection.resolve(rules, DAY, "evening", "weekend")["rule"]["id"] == "b"


def test_seasons_are_the_meteorological_ones():
    assert [selection.season_of(date(2026, m, 1)) for m in (2, 3, 5, 6, 8, 9, 11, 12)] == \
        ["winter", "spring", "spring", "summer", "summer", "autumn", "autumn", "winter"]
    summer = [rule("s", ["sun"], season="summer")]
    assert selection.resolve(summer, date(2026, 7, 1), "m", "school") and not selection.resolve(summer, DAY, "m", "school")


def test_date_ranges_with_a_year_and_without_one_that_wrap():
    one = [rule("r")]  # a bad bound never matches
    one[0]["when"] = {"from": "nonsense"}
    assert selection.resolve(one, DAY, "m", "school") is None
    full = [rule("y")]
    full[0]["when"] = {"from": "2026-12-14", "to": "2026-12-14"}
    assert selection.resolve(full, DAY, "m", "school") and not selection.resolve(full, date(2026, 12, 15), "m", "school")
    wrap = [rule("w")]
    wrap[0]["when"] = {"from": "11-01", "to": "09-30"}
    assert selection.resolve(wrap, date(2026, 11, 1), "m", "school") and not selection.resolve(wrap, date(2026, 10, 31), "m", "school")


def test_halloween_outside_october_drops_the_card_on_1_november():
    rows = {"h": row("h", ["Halloween", "Family"]), "k": row("k", ["Family"])}
    outside = rule("o", ["Family"], never=["Halloween"])
    outside["when"] = {"from": "11-01", "to": "09-30"}
    for day, expect in ((date(2026, 11, 1), {"k"}), (date(2026, 10, 20), {"h", "k"})):
        found = selection.resolve([outside], day, "m", "school")
        never = found["never"] if found else []
        assert set(vault.fitting_cards(found["words"] if found else ["Family"], "w", rows, never, day)) == expect


def test_fitting_drops_a_card_by_id_and_keeps_the_old_filters():
    rows = {"a": row("a", ["rain"]), "b": row("b", ["rain"], family="no"), "c": row("c", ["rain"], places="s"),
            "d": row("d", ["rain"], retired="x"), "e": row("e", ["rain"])}
    assert set(vault.fitting_cards(["rain"], "w", rows)) == {"a", "e"}
    assert set(vault.fitting_cards(["rain"], "w", rows, ["e"], DAY)) == {"a"}
