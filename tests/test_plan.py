"""The day plan and the choice of picture, on invented days and pictures."""
from datetime import date, datetime

import pytest

from wandbild import db, plan

WED, SAT = date(2026, 7, 15), date(2026, 7, 18)
WALL = {"id": 1, "shows_private": True}


def art(number, *tags, **more):
    return {"id": number, "tags": list(tags), "side": [], "never": False, "private": False, "starts": None, "ends": None,
            "shown_at": None} | more


def now(day=WED, *tags):
    moment = {"id": 1, "name": "Daytime", "show": "art", "tags": list(tags)}
    start = datetime(day.year, day.month, day.day, 9)
    return plan.Now(moment, day, start, start.replace(hour=17))


def chosen(pictures, day=WED, tags=(), facts=None, display=WALL, rules=None):
    every = [{"id": key, "enabled": True, "shipped": True} | rule for key, rule in plan.SHIPPED_RULES.items()]
    every.sort(key=lambda rule: plan.GROUPS.index(rule["group"]))
    got = plan.choose(now(day, *tags), display, pictures, facts=facts or {}, every_rule=every if rules is None else rules)
    return got.picture and got.picture["id"], got.why.get("rule") or got.why["kind"]


def test_a_day_runs_through_its_moments_and_the_night_into_the_morning(home):
    plan.reset_moments()
    at = lambda *when: plan.at(datetime(*when), 1)  # noqa: E731
    assert at(2026, 7, 15, 7, 0).moment["name"] == "Morning"
    night = at(2026, 7, 16, 3, 0)
    assert (night.moment["show"], night.start, night.end) == ("rest", datetime(2026, 7, 15, 22), datetime(2026, 7, 16, 6, 30))
    assert at(2026, 7, 17, 23, 0).end == datetime(2026, 7, 18, 8, 0)
    assert at(2026, 7, 15, 22, 30).key == night.key


def test_a_holiday_is_a_free_day_and_a_mark_by_hand_wins(home):
    plan.reset_moments()
    plan.set_day(WED, "free", "Holiday", "calendar")
    assert plan.at(datetime(2026, 7, 15, 9, 0), 1).moment["name"] == "Slow morning"
    plan.set_day(WED, "weekday")
    plan.set_day(WED, "free", "Holiday", "calendar")
    assert plan.special_days()["2026-07-15"]["day"] == "weekday"


def test_a_moment_only_before_a_weekday(home):
    for day in plan.DAYS:
        plan.put_moment({"day": day, "start": "08:00", "name": "Day"})
        plan.put_moment({"day": day, "start": "19:00", "name": "Pack your bag", "before_weekday": True})
    evening = lambda day: plan.at(datetime(2026, 7, day, 20), 1).moment["name"]  # noqa: E731
    assert [evening(day) for day in (16, 17, 18, 19)] == ["Pack your bag", "Day", "Day", "Pack your bag"]


def test_a_moment_for_one_display_only(home):
    plan.put_moment({"start": "08:00", "name": "All"})
    plan.put_moment({"start": "12:00", "name": "Kitchen", "displays": [2]})
    assert [plan.at(datetime(2026, 7, 15, 13), display).moment["name"] for display in (1, 2)] == ["All", "Kitchen"]


@pytest.mark.parametrize("wrong", [{"start": "25:00"}, {"name": " "}, {"show": "x"}, {"day": "monday"}, {"x": 1},
                                   {"start": "08:00"}])
def test_a_moment_that_cannot_work_is_refused(home, wrong):
    plan.put_moment({"start": "08:00", "name": "First"})
    with pytest.raises(plan.Wrong):
        plan.put_moment({"start": "09:00", "name": "Second"} | wrong)


def test_no_moments_means_nothing_to_do(home):
    assert plan.at(datetime(2026, 7, 15, 9), 1) is None


def test_the_order_of_importance():
    pictures = [art(1), art(2, "evening"), art(3, "rain"), art(4, "christmas"), art(5, starts="12-20", ends="12-20")]
    day, rain = date(2026, 12, 20), {"weather": "rain"}
    for expected in ((5, "special_day"), (4, "christmas"), (3, "rain"), (2, "moment"), (1, "any")):
        assert chosen(pictures, day, ["evening"], rain) == expected
        pictures = [p for p in pictures if p["id"] != expected[0]]


def test_a_rule_prefers_pictures_that_also_suit_the_moment():
    assert chosen([art(1, "rain"), art(2, "rain", "evening")], tags=["evening"], facts={"weather": "rain"}) == (2, "rain")


def test_christmas_and_winter_pictures_wait_for_their_time():
    pictures = [art(1, "christmas"), art(2, "winter"), art(3)]
    assert chosen(pictures) == (3, "any")
    assert chosen(pictures, tags=["winter"]) == (2, "moment")
    assert chosen([art(1, "spring", "summer")]) == (1, "any")


def test_never_private_and_out_of_date_pictures():
    guest = {"id": 1, "shows_private": False}
    assert chosen([art(1, never=True), art(2, private=True), art(3, starts="01-01", ends="02-01")], display=guest) \
        == (None, "no_pictures")
    assert chosen([art(2, private=True)]) == (2, "any")


def test_a_birthday_comes_from_a_plug_in():
    pictures = [art(1, "birthday"), art(2)]
    assert chosen(pictures, facts={"birthday": ["Mia"]}) == (1, "birthday")
    assert chosen(pictures) == (2, "any")


def test_pictures_take_turns():
    pictures, seen = [art(n) for n in range(1, 7)], []
    for day in range(1, 7):
        number = chosen(pictures, date(2026, 7, day))[0]
        next(p for p in pictures if p["id"] == number)["shown_at"] = 1000 + day
        seen.append(number)
    assert sorted(seen) == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize("year, month, day", [(2024, 3, 31), (2025, 4, 20), (2026, 4, 5), (2027, 3, 28)])
def test_easter(year, month, day):
    assert plan.easter(year) == date(year, month, day)


def test_rules_change_reset_and_come_from_you(home):
    plan.put_rule("snow", {"enabled": False})
    own = plan.put_rule(None, {"from": "06-01", "to": "08-31", "tags": ["Sea"]})
    found = {rule["id"]: rule for rule in plan.rules()}
    assert found["snow"]["changed"] and not found["snow"]["enabled"] and found[own]["tags"] == ["sea"]
    assert plan.applies(found[own], WED, {}) and not plan.applies(found[own], date(2026, 1, 1), {})
    plan.reset_rule("snow"), plan.reset_rule(own)
    assert not any(rule["changed"] for rule in plan.rules()) and len(plan.rules()) == len(plan.SHIPPED_RULES)
    for wrong in ({"tags": ["sea"]}, {"from": "06-01", "to": "08-31", "tags": []}, {"fact": 3, "tags": ["sea"]}):
        with pytest.raises(plan.Wrong):
            plan.put_rule(None, wrong)


def test_the_week_ahead_agrees_with_the_day_and_repeats_little(home, monkeypatch):
    from pictures import jpeg
    from wandbild import library
    for n in range(8):
        library.add(jpeg((n * 30, 9, 9)))
    plan.reset_moments()
    ahead = plan.week(WALL, datetime(2026, 7, 13), facts={})
    assert [day["day"] for day in ahead] == ["weekday"] * 5 + ["free"] * 2
    hung = [m["picture"] for m in ahead[0]["moments"] + ahead[1]["moments"] if m["show"] != "rest"]
    assert len(set(hung)) == len(hung) == 6


def test_two_christmas_pictures_do_not_own_the_wall_all_day():
    eve = date(2026, 12, 24)
    seen = datetime(2026, 12, 24, 7).timestamp()
    tree, crib = art(1, "christmas", shown_at=seen), art(2, "christmas")
    assert chosen([tree, crib, art(3, "winter")], eve) == (2, "christmas")
    assert chosen([tree, crib | {"shown_at": seen}, art(3, "winter")], eve)[1] == "any"
    hanging = datetime(2026, 12, 24, 9, 1).timestamp()  # since this moment began: it stays
    assert chosen([tree | {"shown_at": hanging}, art(3, "winter")], eve) == (1, "christmas")
    party = {"birthday": {"mia"}}
    assert chosen([art(1, "birthday", shown_at=datetime(2026, 7, 15, 7).timestamp())], facts=party)[1] == "birthday"


def test_the_week_begins_with_what_hangs_now(home, monkeypatch):
    plan.reset_moments()
    monkeypatch.setattr(plan.library, "find", lambda: [art(number) for number in range(1, 9)])
    display = WALL | {"now": {"picture": 5, "why": {"kind": "by_hand"}}}
    rows = plan.week(display, datetime(2026, 7, 15, 12), facts={}, days=1)[0]["moments"]
    assert [(row["name"], row["picture"]) for row in rows][0] == ("Daytime", 5)
    assert rows[0]["why"] == {"kind": "by_hand"} and rows[1]["picture"] != 5


@pytest.mark.parametrize("wrong", [{"from": "02-31", "to": "03-01", "tags": ["sea"]}, {"easter": None, "tags": ["sea"]}])
def test_a_rule_with_an_impossible_date_is_refused(home, wrong):
    with pytest.raises(plan.Wrong):
        plan.put_rule(None, wrong)


def custom(**settings):
    return plan.put_custom_rule({"rule": "custom", "settings": settings})


def test_a_rule_keeps_no_secret_and_works_without_its_sentence(home):
    (plan.db.data_dir() / "rules").mkdir(exist_ok=True)
    folder = plan.db.data_dir() / "rules"
    folder.joinpath("a.py").write_text("from wandbild.kit import rule, secret\n"
                                       "@rule('hidden', 'Hidden', settings=[secret('key', 'Key')])\ndef a(s, m, p): return p\n")
    folder.joinpath("b.py").write_text("from wandbild.kit import rule\n"
                                       "@rule('two', 'Two', about='Only two', describe=lambda s: s['x'])\n"
                                       "def b(s, m, p): return [x for x in p if x['id'] == 2]\n")
    assert set(plan.kit.add_ons("rule")) == {"custom", "two"} and "secret" in plan.kit.problems()[0]["error"]
    plan.put_custom_rule({"rule": "two"})
    assert (plan.custom_rules()[0]["sentence"], plan.custom_rules()[0]["error"]) == ("Only two", None)
    assert limited([art(1), art(2, shown_at=5.0)]) == 2


def limited(pictures, show="art", **more):
    moment = now(**more)
    moment.moment["show"] = show
    moment.moment["day"] = "weekday"
    got = plan.choose(moment, WALL, pictures, facts={}, every_rule=[], limits=plan.limits())
    return got.picture and got.picture["id"]


def test_a_custom_rule_only_counts_in_its_moments(home):
    pictures = [art(1, "upright"), art(2, "wide", shown_at=5.0)]
    assert limited(pictures) == 1
    number = custom(show="art", use="only", tags=["wide"])
    assert limited(pictures) == 2 and limited(pictures, show="art_info") == 1
    plan.put_custom_rule({"enabled": False}, number)
    assert limited(pictures) == 1
    plan.put_custom_rule({"enabled": True, "settings": {"use": "never", "tags": ["upright"]}}, number)
    assert limited(pictures) == 2
    plan.put_custom_rule({"settings": {"day": "free"}}, number)
    assert limited(pictures) == 1
    plan.remove_custom_rule(number)
    assert plan.custom_rules() == []


def test_a_custom_rule_holds_on_a_special_day_and_never_brings_a_picture_back(home):
    custom(use="only", tags=["wide"])
    today = [art(1, "upright", starts="07-15", ends="07-15"), art(2, "wide")]
    assert limited(today) == 2
    assert limited([art(1, "wide", never=True), art(2, "upright")]) == 2  # nothing wide is left, so it is passed over


def test_a_custom_rule_that_fails_or_adds_pictures_changes_nothing(home):
    def broken(moment, pictures):
        raise KeyError("x")
    for limit in (broken, lambda moment, pictures: [], lambda moment, pictures: [art(9)]):
        got = plan.choose(now(), WALL, [art(1)], facts={}, every_rule=[], limits=[limit])
        assert got.picture["id"] == 1


def test_custom_rules_count_for_every_day_of_the_week_ahead(home, monkeypatch):
    plan.reset_moments()
    pictures = [art(n, "upright" if n % 2 else "wide") for n in range(1, 60)]
    monkeypatch.setattr(plan.library, "find", lambda: pictures)
    custom(show="art", use="only", tags=["wide"])
    rows = [row for day in plan.week(WALL, datetime(2026, 7, 13), facts={}) for row in day["moments"] if row["picture"]]
    assert len({row["start"][:10] for row in rows if row["show"] == "art"}) == 7
    assert all(row["picture"] % 2 == 0 for row in rows if row["show"] == "art")
    assert any(row["picture"] % 2 for row in rows if row["show"] == "art_info")


@pytest.mark.parametrize("settings", [{}, {"tags": []}, {"tags": "wide"}, {"tags": ["wide"], "show": "rest"}, [], {"tags": ["wide"], "x": 1}])
def test_a_custom_rule_that_cannot_work_is_refused(home, settings):
    with pytest.raises((plan.Wrong, plan.kit.NeedsSetup)):
        plan.put_custom_rule({"rule": "custom", "settings": settings})
    assert plan.custom_rules() == []


def test_a_custom_rule_says_what_it_does_and_when_its_file_is_gone(home, monkeypatch):
    custom(show="art", use="only", tags=["wide", "still-life"])
    assert plan.custom_rules()[0]["sentence"] == "When art hangs alone, only use pictures tagged “Wide” or “Still life”"
    monkeypatch.setattr(plan.kit, "add_ons", lambda kind: {})
    assert plan.custom_rules()[0]["error"] and plan.limits() == []


def test_a_tag_in_the_background_does_not_choose_the_picture():
    pool, peak = art(1, "swimming", "mountains", side=["mountains"]), art(2, "mountains")
    assert chosen([pool, peak], tags=["mountains"]) == (2, "moment")
    assert chosen([pool], tags=["mountains"]) == (1, "any") and chosen([pool, peak], tags=["swimming"]) == (1, "moment")
    street, storm = art(3, "city", "rain", side=["rain"]), art(4, "rain")
    assert chosen([street, storm], facts={"weather": "rain"}) == (4, "rain")


def test_a_season_in_the_background_still_waits_for_its_time():
    ski, people = art(1, "people", "winter", side=["winter"]), art(2, "people", shown_at=1)  # one not shown yet goes first
    assert chosen([ski, people], day=WED, tags=["people"]) == (2, "moment")
    assert chosen([ski, people], day=WED, tags=["winter"]) == (2, "any")
    assert chosen([ski, people], day=date(2026, 1, 14), tags=["people"]) == (1, "moment")


def test_only_looks_at_main_tags_and_never_at_all_of_them(home):
    pool, peak = art(1, "adult", "mountains", side=["adult", "mountains"]), art(2, "mountains", side=[])
    make = plan.kit.add_ons("rule")["custom"].make
    kept = lambda use, tag: [p["id"] for p in make({"show": "any", "day": "any", "use": use, "tags": [tag]},  # noqa: E731
                                                   {"show": "art", "day": "weekday"}, [pool, peak])]
    assert kept("only", "mountains") == [2] and kept("never", "adult") == [2]


def test_the_last_picture_of_a_moment_ends_with_it_and_a_rest_has_no_parts(home):
    number = plan.put_moment({"day": "weekday", "start": "09:00", "name": "Gallery", "every": 120})
    night = plan.put_moment({"day": "weekday", "start": "14:00", "name": "Night", "show": "rest", "every": 30})
    part = plan.at(datetime(2026, 7, 15, 13, 30), 1)
    assert (part.moment["id"], part.start, part.end) == (number, datetime(2026, 7, 15, 13), datetime(2026, 7, 15, 14))
    assert part.occurrence == plan.at(datetime(2026, 7, 15, 9, 5), 1).key != part.key
    assert part.part(datetime(2026, 7, 15, 18)) is part  # over: it does not go on
    assert plan.at(datetime(2026, 7, 15, 20), 1).key == plan.at(datetime(2026, 7, 15, 14), 1).key and night


@pytest.mark.parametrize("every", [1, -5, 2000, True, "30", None])
def test_a_wrong_time_between_pictures_is_refused(home, every):
    with pytest.raises(plan.Wrong):
        plan.put_moment({"start": "09:00", "name": "Gallery", "every": every})


def test_the_moments_of_an_older_version_keep_one_picture(home):
    (db.data_dir() / db.FILE).unlink()
    with db.connect() as c:
        c.executescript(";".join(db.STEPS[:2]) + ";PRAGMA user_version=2;"
                        "INSERT INTO moments (day,start,name,show) VALUES ('weekday','09:00','Old','art')")
    db.migrate()
    assert [(moment["name"], moment["every"]) for moment in plan.moments()] == [("Old", 0)]


def test_replace_days_is_atomic_and_keeps_hand_marks(home):
    hand = date(2026, 7, 20)
    old = date(2026, 7, 21)
    first = date(2026, 7, 22)
    second = date(2026, 7, 23)
    plan.set_day(hand, "weekday", "Office", "hand")
    plan.set_day(old, "free", "Old", "calendar")
    with pytest.raises(AttributeError):
        plan.replace_days(date(2026, 7, 15), [(first, "First"), (None, "Broken")])
    days = plan.special_days()
    assert set(days) == {hand.isoformat(), old.isoformat()}
    assert days[old.isoformat()]["name"] == "Old"
    assert days[hand.isoformat()]["source"] == "hand"
    plan.replace_days(date(2026, 7, 15), [(hand, "Ignored"), (first, "First"), (second, "Second")])
    days = plan.special_days()
    assert set(days) == {hand.isoformat(), first.isoformat(), second.isoformat()}
    assert days[hand.isoformat()]["day"] == "weekday" and days[hand.isoformat()]["source"] == "hand"
    assert days[first.isoformat()]["name"] == "First" and days[second.isoformat()]["name"] == "Second"
