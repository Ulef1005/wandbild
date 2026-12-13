"""The day type of each child from fixed calendar data."""
from datetime import date

import pytest

from wandbild import daytype
from wandbild.daytype import DAY_OFF, PUBLIC_HOLIDAY, SCHOOL, SCHOOL_HOLIDAYS, WEEKEND


def all_day(summary, start, end=None):
    end = end or date.fromordinal(date.fromisoformat(start).toordinal() + 1).isoformat()
    return {"summary": summary, "start": {"date": start}, "end": {"date": end}}


def timed(summary, day):
    return {"summary": summary, "start": {"dateTime": f"{day}T08:00:00+01:00"},
            "end": {"dateTime": f"{day}T12:00:00+01:00"}}


FEIERTAGE = [all_day("Mariä Empfängnis", "2026-12-08"), all_day("Heilige Drei Könige", "2027-01-06"),
             all_day("Staatsfeiertag", "2027-05-01")]  # 1 May 2027 is a Saturday
FAMILIE = [
    all_day("Weihnachtsferien 2026", "2026-12-24", "2027-01-07"),
    all_day("Schulautonom frei (Jonas)", "2026-12-10"),
    all_day("Schulfrei (Mia)", "2026-12-11"),
    all_day("Schulfrei (Jonas, Mia)", "2026-12-15", "2026-12-17"),  # two days, end exclusive
    timed("Schulfrei (Mia)", "2026-12-18"),
    all_day("Jonas Geburtstag", "2026-12-21"),
]


@pytest.mark.parametrize("day, types", [
    ("2026-12-09", (SCHOOL, SCHOOL)),
    ("2026-12-12", (WEEKEND, WEEKEND)),
    ("2026-12-08", (PUBLIC_HOLIDAY, PUBLIC_HOLIDAY)),
    ("2026-12-28", (SCHOOL_HOLIDAYS, SCHOOL_HOLIDAYS)),
    ("2026-12-10", (SCHOOL, DAY_OFF)),
    ("2026-12-11", (DAY_OFF, SCHOOL)),
    ("2026-12-15", (DAY_OFF, DAY_OFF)),
    ("2026-12-16", (DAY_OFF, DAY_OFF)),
    ("2026-12-17", (SCHOOL, SCHOOL)),
    ("2026-12-18", (SCHOOL, SCHOOL)),
    ("2026-12-21", (SCHOOL, SCHOOL)),
    ("2027-05-01", (PUBLIC_HOLIDAY, PUBLIC_HOLIDAY)),
    ("2027-01-06", (PUBLIC_HOLIDAY, PUBLIC_HOLIDAY)),
    ("2027-01-07", (SCHOOL, SCHOOL)),
], ids=["school day", "weekend", "public holiday", "school holidays", "Jonas off", "Mia off",
        "both off", "both off, second day", "end date exclusive", "timed event ignored",
        "birthday ignored", "public holiday on a Saturday", "public holiday in school holidays",
        "school after the holidays"])
def test_day_types(day, types):
    got = daytype.day_types(date.fromisoformat(day), FEIERTAGE, FAMILIE)
    assert (got["Mia"], got["Jonas"]) == types


def test_a_lowercase_entry_still_counts_and_a_name_alone_does_not():
    familie = [all_day("schulautonom (Mia)", "2026-12-09"), all_day("Mia Zahnarzt", "2026-12-10")]
    assert daytype.day_types(date(2026, 12, 9), [], familie)["Mia"] == DAY_OFF
    assert daytype.day_types(date(2026, 12, 10), [], familie)["Mia"] == SCHOOL


def test_school_day_needs_one_child_at_school():
    assert daytype.school_day({"Mia": SCHOOL, "Jonas": DAY_OFF})
    assert not daytype.school_day({"Mia": DAY_OFF, "Jonas": DAY_OFF})


def test_the_rules_alone_are_the_fallback():
    types = daytype.rules_lookup()
    assert types(date(2026, 12, 8)) == {"Mia": SCHOOL, "Jonas": SCHOOL}  # no calendar: a holiday is not known
    assert types(date(2026, 12, 9)) == {"Mia": SCHOOL, "Jonas": SCHOOL}  # an uncovered Wednesday is a school day
    assert types(date(2026, 12, 12)) == {"Mia": WEEKEND, "Jonas": WEEKEND}  # an uncovered Saturday is a free day
    assert daytype.rules_lookup(children=())(date(2026, 12, 9)) == {}


def test_names_in_any_case_and_holidays_by_word_ending():
    familie = [all_day("schulfrei (jonas)", "2026-12-09"), all_day("Anzahlung Ferienwohnung", "2026-12-10"),
               all_day("Semesterferien", "2027-02-08", "2027-02-13")]
    assert daytype.day_types(date(2026, 12, 9), [], familie)["Jonas"] == DAY_OFF
    assert daytype.day_types(date(2026, 12, 10), [], familie)["Jonas"] == SCHOOL
    assert daytype.day_types(date(2027, 2, 9), [], familie)["Jonas"] == SCHOOL_HOLIDAYS


def test_a_time_without_offset_is_local():
    event = {"summary": "x", "start": {"dateTime": "2026-12-09T23:30:00"}, "end": {"dateTime": "2026-12-09T23:45:00"}}
    assert daytype.day_of(event, "start") == date(2026, 12, 9)


# --- #11: ordered day-type rules -------------------------------------------------------------

from datetime import timedelta  # noqa: E402

from wandbild.daytype import (DAY_OFF_DAY, FREE_DAY, HOUSE_TYPES, PUBLIC_HOLIDAY_DAY, SCHOOL_DAY,  # noqa: E402
                              SCHOOL_HOLIDAYS_DAY)

PARITY_FAMILIE = FAMILIE + [
    all_day("Semesterferien", "2027-02-08", "2027-02-13"),
    all_day("Anzahlung Ferienwohnung", "2026-12-22"),
    all_day("schulautonomer Tag (Mia)", "2026-12-14"),
    all_day("Schulfrei (Jonas)", "2026-12-19"),  # a Saturday: weekend wins
    timed("Weihnachtsferien beginnen", "2026-12-23"),  # timed: not a holiday
    {"summary": None, "start": {"date": "2026-12-09"}, "end": {"date": "2026-12-10"}},
]
PARITY_FEIERTAGE = FEIERTAGE + [timed("Feiertag mit Uhrzeit", "2026-12-22")]
STORED_FEIERTAGE = [event for event in PARITY_FEIERTAGE if daytype.all_day(event)]  # the first keep() stored no timed one


def test_the_56_rules_give_the_same_days_as_day_types_over_60_days():
    events = {"feiertage": PARITY_FEIERTAGE, "familie": PARITY_FAMILIE}
    start = date(2026, 12, 1)
    for offset in range(60):
        day = start + timedelta(days=offset)
        assert daytype.resolve(day, events) == daytype.day_types(day, STORED_FEIERTAGE, PARITY_FAMILIE), day
    for offset in range(14):  # the February holidays as well
        day = date(2027, 2, 1) + timedelta(days=offset)
        assert daytype.resolve(day, events) == daytype.day_types(day, STORED_FEIERTAGE, PARITY_FAMILIE), day


def test_the_default_rules_pass_their_own_check():
    daytype.check_rules(daytype.DEFAULT_RULES, {"feiertage", "familie"})


@pytest.mark.parametrize("types, expected", [
    ({"Mia": SCHOOL, "Jonas": PUBLIC_HOLIDAY}, SCHOOL_DAY),
    ({"Mia": DAY_OFF, "Jonas": SCHOOL}, SCHOOL_DAY),
    ({"Mia": PUBLIC_HOLIDAY, "Jonas": SCHOOL_HOLIDAYS}, PUBLIC_HOLIDAY_DAY),
    ({"Mia": SCHOOL_HOLIDAYS, "Jonas": DAY_OFF}, SCHOOL_HOLIDAYS_DAY),
    ({"Mia": WEEKEND, "Jonas": DAY_OFF}, DAY_OFF_DAY),
    ({"Mia": WEEKEND, "Jonas": WEEKEND}, FREE_DAY),
    ({}, FREE_DAY),
])
def test_house_type(types, expected):
    assert daytype.house(types) == expected


def test_a_weekday_rule_between_calendar_rules_keeps_the_order():
    events = {"familie": [all_day("Schulfrei (Mia)", "2026-12-12")]}  # a Saturday
    weekend_first = [{"type": WEEKEND, "weekdays": [6, 7]},
                     {"type": DAY_OFF, "calendar": "familie", "words": ["schulfrei"], "child": True}]
    assert daytype.resolve(date(2026, 12, 12), events, weekend_first)["Mia"] == WEEKEND
    assert daytype.resolve(date(2026, 12, 12), events, weekend_first[::-1])["Mia"] == DAY_OFF
    assert daytype.resolve(date(2026, 12, 12), events, weekend_first[::-1])["Jonas"] == WEEKEND


def test_words_at_a_word_end_only_when_asked():
    rule = {"type": SCHOOL_HOLIDAYS, "calendar": "familie", "words": ["ferien"], "word_end": True}
    events = {"familie": [all_day("Ferienwohnung", "2026-12-09"), all_day("Herbstferien", "2026-12-10")]}
    assert daytype.resolve(date(2026, 12, 9), events, [rule])["Mia"] == SCHOOL
    assert daytype.resolve(date(2026, 12, 10), events, [rule])["Mia"] == SCHOOL_HOLIDAYS
    loose = dict(rule, word_end=False)
    assert daytype.resolve(date(2026, 12, 9), events, [loose])["Mia"] == SCHOOL_HOLIDAYS


def test_end_date_is_exclusive_and_timed_events_count_only_with_all_day_false():
    events = {"feiertage": [all_day("Tag", "2026-12-09", "2026-12-11"), timed("Uhrzeit", "2026-12-14")]}
    strict = [{"type": PUBLIC_HOLIDAY, "calendar": "feiertage"}]
    assert daytype.resolve(date(2026, 12, 10), events, strict)["Jonas"] == PUBLIC_HOLIDAY
    assert daytype.resolve(date(2026, 12, 11), events, strict)["Jonas"] == SCHOOL
    assert daytype.resolve(date(2026, 12, 14), events, strict)["Jonas"] == SCHOOL
    loose = [{"type": PUBLIC_HOLIDAY, "calendar": "feiertage", "all_day": False}]
    assert daytype.resolve(date(2026, 12, 14), events, loose)["Jonas"] == PUBLIC_HOLIDAY


def test_children_and_default_come_from_the_plan():
    events = {"familie": [all_day("Schulfrei (Clara)", "2026-12-09")]}
    rules = [{"type": DAY_OFF, "calendar": "familie", "words": ["schulfrei"], "child": True}]
    assert daytype.resolve(date(2026, 12, 9), events, rules, ("Clara", "Max")) == {"Clara": DAY_OFF, "Max": SCHOOL}
    assert daytype.resolve(date(2026, 12, 9), {}, [], ("Max",), WEEKEND) == {"Max": WEEKEND}


def test_a_missing_calendar_matches_nothing():
    assert daytype.resolve(date(2026, 12, 8), {}, daytype.DEFAULT_RULES)["Mia"] == SCHOOL


@pytest.mark.parametrize("rules, message", [
    ("x", "a list is required"),
    ([1], "rule 1: an object is required"),
    ([{"type": "party", "weekdays": [1]}], "rule 1: type must be"),
    ([{"type": WEEKEND}], "a calendar or weekdays is required"),
    ([{"type": WEEKEND, "weekdays": [0]}], "weekdays are 1"),
    ([{"type": WEEKEND, "weekdays": [True]}], "weekdays are 1"),
    ([{"type": WEEKEND, "weekdays": [6], "words": ["x"]}], "need a calendar"),
    ([{"type": DAY_OFF, "calendar": "familie", "words": []}], "words must be a list"),
    ([{"type": DAY_OFF, "calendar": "familie", "child": True}], "child needs words"),
    ([{"type": DAY_OFF, "calendar": "familie", "all_day": "yes"}], "all_day must be true or false"),
    ([{"type": DAY_OFF, "calendar": "urlaub"}], "unknown calendar 'urlaub'"),
    ([{"type": DAY_OFF, "calendar": "familie", "colour": "red"}], "unknown keys ['colour']"),
    ([{"type": WEEKEND, "weekdays": [6]}, {"type": WEEKEND}], "rule 2:"),
])
def test_check_rules_refuses_with_a_message(rules, message):
    with pytest.raises(ValueError, match=message.replace("[", r"\[").replace("]", r"\]").replace("(", r"\(")):
        daytype.check_rules(rules, {"feiertage", "familie"})


def test_a_timed_event_covers_the_days_it_touches():
    same_day = timed("x", "2026-12-14")
    overnight = {"summary": "x", "start": {"dateTime": "2026-12-14T22:00:00+01:00"},
                 "end": {"dateTime": "2026-12-15T02:00:00+01:00"}}
    to_midnight = {"summary": "x", "start": {"dateTime": "2026-12-14T22:00:00+01:00"},
                   "end": {"dateTime": "2026-12-15T00:00:00+01:00"}}
    assert daytype.covers(same_day, date(2026, 12, 14)) and not daytype.covers(same_day, date(2026, 12, 15))
    assert daytype.covers(overnight, date(2026, 12, 15))
    assert daytype.covers(to_midnight, date(2026, 12, 14)) and not daytype.covers(to_midnight, date(2026, 12, 15))


def test_the_house_words_are_the_five_of_the_colour_screens():
    assert HOUSE_TYPES == ("School day", "Public holiday", "School holidays", "Day off", "Free day")
