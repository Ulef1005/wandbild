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


def test_bad_conditions_never_match_and_are_never_raised():
    def one(**when):
        return selection.resolve([{"id": "x", "on": True, "when": when, "words": ["rain"]}], DAY, "m", "school")
    for bad in ({"from": "13-01"}, {"from": "00-00"}, {"to": "02-31"}, {"from": "2026-12-01", "to": "01-15"}, {"seasons": "winter"},
                {"day_type": "school", "daytype": "x"}, {"from": "nonsense"}):
        assert one(**bad) is None, bad
    assert one(from_="x") is None
    assert selection.resolve([{"id": "x", "when": ["winter"], "words": ["rain"]}], DAY, "m", "school") is None
    assert selection.resolve([{"id": "x", "words": "rain"}], DAY, "m", "school") is None
    assert selection.resolve([{"id": "x", "words": ["rain"], "never": "Halloween"}], DAY, "m", "school") is None


def test_an_empty_bound_is_no_bound_a_datetime_day_works_and_leap_day_is_a_date():
    from datetime import datetime
    assert selection.resolve([rule("a", from_="")], DAY, "m", "school") is None  # from_ is not a condition
    open_end = rule("a")
    open_end["when"] = {"from": "2026-12-01", "to": ""}
    assert selection.resolve([open_end], datetime(2026, 12, 14, 8, 0), "m", "school")
    leap = rule("l")
    leap["when"] = {"from": "02-29", "to": "03-15"}
    assert selection.resolve([leap], date(2028, 2, 29), "m", "school") and not selection.resolve([leap], date(2026, 2, 28), "m", "school")


def test_never_also_hides_a_card_whose_also_tag_is_named():
    card = row("c", ["Family"])
    card["card"]["also"] = ["Halloween"]
    assert vault.fitting_cards(["Family"], "w", {"c": card}, ["Halloween"]) == {}


def test_a_weather_or_birthday_condition_holds_only_when_the_facts_say_so():
    wet, party = rule("w", ["rain"], weather="rain"), rule("b", ["sun"], birthday=True)
    for found in (None, {}, {"weather": None, "birthday": False}):
        assert selection.resolve([wet, party], DAY, "morning", "school", {"facts": found}) is None
    assert selection.resolve([wet, party], DAY, "morning", "school", {"facts": {"weather": "rain"}})["rule"]["id"] == "w"
    assert selection.resolve([wet, party], DAY, "morning", "school", {"facts": {"weather": "snow", "birthday": True}})["rule"]["id"] == "b"
    both = rule("x", ["sun"], weather="sun", birthday=True, season="winter")
    assert selection.matches(both, DAY, "morning", "school", {"weather": "sun", "birthday": True})
    assert not selection.matches(both, DAY, "morning", "school", {"weather": "sun", "birthday": False})


def test_the_weather_words_are_the_ones_the_weather_block_knows():
    from wandbild import blocks
    assert set(selection.WEATHER) == {word for _, word in blocks.WEATHER_WORDS}
