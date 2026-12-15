"""The calendar-entry condition of an art rule (#455): the calendars plug-in keeps, besides what the day-type rules
read, only the entry titles art rules name; the condition reads that stored list. Every title and card is invented."""
from datetime import date, datetime, timezone

import pytest

from wandbild import artrules, artselect, calendars, daytype, selection, store

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 18)


def tag():
    return next(word for group in store.tag_groups().values() for word in group.split())


def item(entry, name="Party"):
    return {"name": name, "words": [tag()], "when": {"entry": entry}}


def event(title, day="2026-12-18", timed=False):
    if timed:
        return {"start": {"dateTime": f"{day}T15:00:00+01:00"}, "end": {"dateTime": f"{day}T16:00:00+01:00"}, "summary": title}
    return {"start": {"date": day}, "end": {"date": "2026-12-19"}, "summary": title}


def test_an_entry_condition_holds_only_when_the_stored_titles_have_it():
    rule = {"id": "r", "name": "r", "on": True, "when": {"entry": "  Schulfest "}, "words": ["x"], "never": []}
    on = {"entries": frozenset({"schulfest"})}
    assert selection.matches(rule, DAY, "Morning", "free", on)
    for facts in (None, {}, {"entries": frozenset()}, {"entries": frozenset({"schulfest 2"})}):
        assert not selection.matches(rule, DAY, "Morning", "free", facts)
    assert not selection.matches({**rule, "when": {"entry": 5}}, DAY, "Morning", "free", on)  # only a title is a condition
    assert selection.norm_title(" Schul   FEST ") == "schul fest"


def test_the_rules_list_names_the_titles_and_a_removed_rule_drops_its_title():
    store.migrate()
    artrules.put([item("Schulfest"), item("  opa   geburtstag ", "B"), item("schulfest", "C")], [])
    assert artrules.entry_titles() == ("opa geburtstag", "schulfest")
    artrules.put([item("Schulfest")], [])
    assert artrules.entry_titles() == ("schulfest",)
    artrules.put([{"name": "Plain", "words": [tag()], "when": {"season": "winter"}}], [])
    assert artrules.entry_titles() == ()


@pytest.mark.parametrize("bad", [5, True, ["a"], "x" * 101])
def test_a_bad_entry_title_is_refused(bad):
    store.migrate()
    with pytest.raises(artrules.RulesError):
        artrules.put([item(bad)], [])


def test_keep_stores_a_named_title_whatever_its_kind_and_nothing_else():
    other = event("Dentist Mia", timed=True)
    named = event("Schulfest", timed=True)
    assert calendars.keep("urlaub", [other, named]) == []  # no rule reads this calendar and no title is named
    kept = calendars.keep("urlaub", [other, named, event("SCHULFEST")], titles=("schulfest",))
    assert [entry["summary"] for entry in kept] == ["Schulfest", "SCHULFEST"]


def test_the_fingerprint_is_unchanged_without_titles_and_differs_with_them():
    sources, rules = calendars.DEFAULT_SOURCES, daytype.DEFAULT_RULES
    assert calendars.fingerprint(sources, rules, ()) == calendars.fingerprint(sources, rules)
    assert calendars.fingerprint(sources, rules, ("schulfest",)) != calendars.fingerprint(sources, rules)


@pytest.fixture
def feeds(monkeypatch):
    monkeypatch.setenv("HA_URL", "http://ha.invalid")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)
    answers = {"feiertage": [event("Weihnachten", "2026-12-25")], "familie": [event("Schulfest"), event("Dentist Mia", timed=True)]}
    monkeypatch.setattr(calendars, "read", lambda source, start, end: list(answers[source["name"]]))
    return answers


def stored_titles():
    row = store.plugin(calendars.PLUGIN)[0]
    return {name: [entry["summary"] for entry in row[name]] for name in ("feiertage", "familie")}


def test_a_named_title_is_stored_and_matches_an_unnamed_one_is_not_and_removing_the_rule_drops_it(feeds):
    store.migrate()
    artrules.put([item("Schulfest")], [])
    assert calendars.refresh(NOW)
    assert stored_titles() == {"feiertage": ["Weihnachten"], "familie": ["Schulfest"]}  # Dentist Mia is on no rule
    assert calendars.entries(DAY) == frozenset({"schulfest"})
    assert calendars.entries(date(2026, 12, 19)) == frozenset()
    artrules.put([item("Dentist Mia", "D")], [])  # the title changed: the next read keeps the new one, drops the old
    assert calendars._incomplete(store.plugin(calendars.PLUGIN)[0])
    assert calendars.refresh(NOW)
    assert stored_titles()["familie"] == ["Dentist Mia"] and calendars.entries(DAY) == frozenset({"dentist mia"})
    artrules.put([], [])
    assert calendars.refresh(NOW)
    assert stored_titles()["familie"] == [] and calendars.entries(DAY) == frozenset()


def test_a_title_no_rule_names_is_never_readable_even_if_an_old_row_holds_it(feeds):
    store.migrate()
    artrules.put([item("Schulfest")], [])
    calendars.refresh(NOW)
    artrules.put([], [])  # rows are not rewritten until the next read, but nothing reads a title no rule names
    assert calendars.entries(DAY) == frozenset()


def test_decide_picks_the_entry_rule_only_on_the_day_of_the_entry(feeds):
    store.migrate()
    artrules.put([item("Schulfest")], [])
    calendars.refresh(NOW)
    on = artselect.decide(None, DAY, "Morning", "free_day")
    off = artselect.decide(None, date(2026, 12, 19), "Morning", "free_day")
    assert on["rule"] and on["rule"]["name"] == "Party" and off["rule"] is None
