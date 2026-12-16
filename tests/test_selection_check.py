"""The art selection at work: the composer's hook and the 7-day check (#22 slice 3). Every card and rule is invented."""
import copy
import json
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from wandbild import artrules, blocks, callers, compose, store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
CHECK = "/api/v1/selection/check"
RULES = "/api/v1/selection/rules"
PINS = "/api/v1/pins"
NOW = "2026-12-14T10:00:00+01:00"
WINTER = date(2026, 12, 14)
SUMMER = date(2026, 7, 6)


def tags(count=4):  # not "sun": that is the sample plan's own word
    return [tag for group in store.tag_groups().values() for tag in group.split() if tag != "sun"][:count]


@pytest.fixture(autouse=True)
def a_plan_with_art(monkeypatch):
    """The sample plan with its Art Mode slots turned into the template screen, so every day has art slots."""
    from wandbild.app import SAMPLE
    body = copy.deepcopy(SAMPLE)
    for column in body["playlist"].values():
        for slot, screen in column.items():
            if screen == "art-mode":
                column[slot] = "tomorrow"
    monkeypatch.setattr(store, "preview_playlist", lambda path=None: body)


def card(card_id, words, family="ok", places="f"):
    store.add_app_card(card_id, {"id": card_id, "file": f"{card_id}.jpg", "title": card_id, "words": list(words), "also": [], "family": family,
                                 "places": places, "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False, "w": 8, "h": 6},
                       card_id * 4, NOW)


def put(client, rules=(), never=()):
    answer = client.put(RULES, headers=ADMIN, json={"rules": list(rules), "never": list(never)})
    assert answer.status_code == 200, answer.text


def check(client, start=WINTER, days=7, **params):
    return client.get(CHECK, headers=ADMIN, params={"start": start.isoformat(), "days": days, **params})


def test_each_day_names_its_rule_the_later_ones_and_how_many_pictures_fit():
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [one])
        card("b", [one])
        card("c", [two])
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}},
                     {"name": "December", "words": [two], "when": {"from": "12-01", "to": "12-31"}}])
        found = check(client).json()["days"]
        assert [d["date"] for d in found] == [f"2026-12-{n}" for n in range(14, 21)]
        day = found[0]
        assert day["rule"]["name"] == "Winter" and day["later"] == ["December"] and day["pictures"] == 2 and day["none_left"] is None
        assert day["slot"] and day["word"] is None


def test_outside_every_rule_the_screens_own_word_holds():
    with TestClient(app) as client:
        one = tags(1)[0]
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}])
        day = check(client, SUMMER, 1).json()["days"][0]
        assert day["rule"] is None and day["word"] == "sun" and day["later"] == []


@pytest.mark.parametrize("make,reason", [
    (lambda one: None, "no_picture"),
    (lambda one: card("a", [one], family="ask"), "not_family_friendly"),
    (lambda one: card("a", [one], places="w"), "not_a_poster"),
    (lambda one: (card("a", [one]), "never"), "never_show"),
])
def test_when_none_is_left_the_day_says_why(make, reason):
    with TestClient(app) as client:
        one = tags(1)[0]
        made = make(one)
        never = [{"name": "No", "never": [one]}] if isinstance(made, tuple) else []
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}], never)
        day = check(client, WINTER, 1).json()["days"][0]
        assert day["pictures"] == 0 and day["none_left"] == {"reason": reason, "words": [one]}


def test_an_exception_hides_its_tag_for_the_days_it_covers_only():
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [one, two])
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}],
            [{"name": "Not on the 15th", "never": [two], "when": {"from": "2026-12-15", "to": "2026-12-15"}}])
        counts = {d["date"]: d["pictures"] for d in check(client, WINTER, 3).json()["days"]}
        assert counts == {"2026-12-14": 1, "2026-12-15": 0, "2026-12-16": 1}


def test_a_pin_is_reported_and_means_a_picture_is_left():
    with TestClient(app) as client:
        one = tags(1)[0]
        card("a", [one])
        put(client, [{"name": "Winter", "words": ["no-such"], "when": {"season": "winter"}}][:0])
        client.post(PINS, headers=ADMIN, json={"card_id": "a", "from": "2026-12-14"})
        day = check(client, WINTER, 1).json()["days"][0]
        assert day["pinned"] == "a" and day["none_left"] is None


def test_family_reads_the_check_and_the_days_and_the_display_are_bounded():
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
        assert client.get(CHECK, headers=headers).status_code == 200
        assert client.get(CHECK, headers=ADMIN, params={"days": 0}).status_code == 422
        assert client.get(CHECK, headers=ADMIN, params={"days": 15}).status_code == 422
        assert client.get(CHECK, headers=ADMIN, params={"display": 999}).status_code == 404


# --- the composer's hook ----------------------------------------------------------------------------------------

class Spy:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, word, place, block, day, **kwargs):
        self.calls.append((word, kwargs.get("never")))
        found = self.answers.get(word)
        return None if found is None else {"card_id": found, "file": f"/x/{found}.jpg", "sha256": "0" * 64, "focus": [0.5, 0.5],
                                           "trim": [0, 0, 0, 0], "title": found}


def composer(tmp_path):
    return compose.Composer(lambda name: blocks.Part(None), state=tmp_path / "state", remember=False)


def test_the_art_tries_the_rules_words_in_turn_then_the_screens_own_and_never_hides_tags(tmp_path, monkeypatch):
    with TestClient(app) as client:
        one, two, three, four = tags()
        put(client, [{"name": "Winter", "words": [one, two], "never": [three], "when": {"season": "winter"}}],
            [{"name": "No four", "never": [four]}])
        spy = Spy({two: "second"})
        monkeypatch.setattr(vault, "pick", spy)
        found = composer(tmp_path)._chosen("sun", WINTER, "s", ("Evening", "Free day", None))
        assert found["card_id"] == "second"
        assert [word for word, _ in spy.calls] == [one, two] and spy.calls[0][1] == [three, four]
        spy = Spy({"sun": "own"})  # no rule word has a picture: the screen's own word
        monkeypatch.setattr(vault, "pick", spy)
        assert composer(tmp_path)._chosen("sun", WINTER, "s", ("Evening", "Free day", None))["card_id"] == "own"
        assert [word for word, _ in spy.calls] == [one, two, "sun"]


def test_no_rule_matching_keeps_the_screens_word_and_a_pin_wins(tmp_path, monkeypatch):
    with TestClient(app) as client:
        one = tags(1)[0]
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}])
        spy = Spy({"sun": "own"})
        monkeypatch.setattr(vault, "pick", spy)
        assert composer(tmp_path)._chosen("sun", SUMMER, "s", ("Evening", "Free day", None))["card_id"] == "own"
        assert [word for word, _ in spy.calls] == ["sun"]
        card("p", [one])
        client.post(PINS, headers=ADMIN, json={"card_id": "p", "from": "2026-12-14", "slot": "Evening"})
        monkeypatch.setattr(vault, "card", lambda card_id, **k: {"card_id": card_id, "file": "/x/p.jpg", "sha256": "0" * 64,
                                                                  "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "title": card_id})
        spy = Spy({one: "rule"})
        monkeypatch.setattr(vault, "pick", spy)
        assert composer(tmp_path)._chosen("sun", WINTER, "s", ("Evening", "Free day", None))["card_id"] == "p" and spy.calls == []
        assert composer(tmp_path)._chosen("sun", WINTER, "s", ("Day", "Free day", None))["card_id"] == "rule"  # another slot: no pin


def test_without_a_slot_the_old_behaviour_holds(tmp_path, monkeypatch):
    with TestClient(app) as client:
        one = tags(1)[0]
        put(client, [{"name": "Winter", "words": [one]}])
        spy = Spy({"sun": "own"})
        monkeypatch.setattr(vault, "pick", spy)
        assert composer(tmp_path)._chosen("sun", WINTER, "s", (None, None, None))["card_id"] == "own"
        assert [word for word, _ in spy.calls] == ["sun"]


def test_a_day_with_only_the_tvs_own_art_mode_has_no_art_slot(monkeypatch):
    from wandbild.app import SAMPLE
    monkeypatch.setattr(store, "preview_playlist", lambda path=None: SAMPLE)
    with TestClient(app) as client:
        day = check(client, WINTER, 1).json()["days"][0]
        assert day["slot"] is None and day["rule"] is None and day["pictures"] == 0 and day["none_left"] is None


def test_when_no_rule_word_has_a_picture_the_check_counts_the_screens_own_word_like_the_renderer():
    with TestClient(app) as client:
        one = tags(1)[0]
        card("own", ["sun"])
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}])
        day = check(client, WINTER, 1).json()["days"][0]
        assert day["rule"]["name"] == "Winter" and day["word"] == "sun" and day["pictures"] == 1 and day["none_left"] is None


def test_a_rule_that_only_hides_leaves_the_screens_word_and_still_counts_as_the_rule():
    with TestClient(app) as client:
        one = tags(1)[0]
        card("own", ["sun", one])
        put(client, [{"name": "Hide", "never": [one], "when": {"season": "winter"}}])
        day = check(client, WINTER, 1).json()["days"][0]
        assert day["rule"]["name"] == "Hide" and day["word"] == "sun" and day["pictures"] == 0


def test_without_display_the_first_displays_own_rules_hold(monkeypatch):
    from wandbild import displaysetup
    monkeypatch.setattr(store, "display_playlist", lambda tv_id, path=None: store.preview_playlist())
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [one])
        display, _token = displaysetup.create("Flur", "web", "1920x1080")
        put(client, [{"name": "House", "words": [two]}])
        client.put(RULES, headers=ADMIN, params={"display": display["id"]}, json={"rules": [{"name": "Own", "words": [one]}], "never": []})
        assert check(client, WINTER, 1).json()["days"][0]["rule"]["name"] == "Own"
        asked = check(client, WINTER, 1, display=display["id"]).json()["days"][0]
        assert asked["rule"]["name"] == "Own" and asked["pictures"] == 1


def test_a_leftover_template_on_a_screen_that_is_not_ours_is_no_art_slot(monkeypatch):
    plan = store.preview_playlist()
    for screen in plan["screens"].values():
        screen["kind"] = "art-mode"
    monkeypatch.setattr(store, "preview_playlist", lambda path=None: plan)
    with TestClient(app) as client:
        assert check(client, WINTER, 1).json()["days"][0]["slot"] is None


def test_a_start_far_away_is_422_and_the_answer_says_when_it_is_the_sample(monkeypatch):
    with TestClient(app) as client:
        assert check(client, date(2031, 1, 1), 1).status_code == 422
        monkeypatch.setattr(store, "preview_playlist", lambda path=None: None)
        assert check(client, WINTER, 1).json()["sample"] is True


def test_a_pinned_card_that_cannot_be_read_leaves_the_rules(tmp_path, monkeypatch):
    with TestClient(app) as client:
        one = tags(1)[0]
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}])
        card("p", [one])
        client.post(PINS, headers=ADMIN, json={"card_id": "p", "from": "2026-12-14"})
        import sqlite3

        def broken(*args, **kwargs):
            raise sqlite3.OperationalError("locked")
        monkeypatch.setattr(vault, "card", broken)
        monkeypatch.setattr(vault, "pick", Spy({one: "rule"}))
        assert composer(tmp_path)._chosen("sun", WINTER, "s", ("Evening", "Free day", None))["card_id"] == "rule"


MATCHES = "/api/v1/selection/matches"


def test_matches_counts_the_pictures_a_rule_would_pick_from():
    """#291: the edit panel's "N pictures match"."""
    with TestClient(app) as client:
        one, two, three, _ = tags()
        card("a", [one])
        card("b", [one, two])
        card("c", [two])
        card("d", [three], family="ask")
        card("e", [one], places="w")
        ask = lambda **params: client.get(MATCHES, headers=ADMIN, params=params).json()["pictures"]
        assert ask() == 3  # no tag: every picture that is Family friendly and fits counts
        assert ask(words=[one]) == 2
        assert ask(words=[one, two]) == 3
        assert ask(words=[one], never=[two]) == 1
        assert ask(never=["a"]) == 2  # a card id holds back that card
        assert ask(words=["nosuchtag"]) == 0
        assert client.get(MATCHES).status_code in (401, 403)
        family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
        assert client.get(MATCHES, headers=family).status_code == 200


def picture(card_id):
    return f"/api/v1/pictures/{card_id}"


def test_pin_this_picture_defaults_to_today_takes_a_range_and_404s_a_missing_card():
    with TestClient(app) as client:
        card("a", [tags(1)[0]])
        made = client.post(picture("a") + "/pin", headers=ADMIN)
        assert made.status_code == 201 and made.json()["card_id"] == "a" and made.json()["from"] == made.json()["to"]
        ranged = client.post(picture("a") + "/pin", headers=ADMIN, json={"from": "2026-12-14", "to": "2026-12-16", "slot": None})
        assert ranged.status_code == 201 and ranged.json()["to"] == "2026-12-16"
        assert client.post(picture("a") + "/pin", headers=ADMIN, json={"card_id": "b"}).status_code == 422
        assert client.post(picture("a") + "/pin", headers=ADMIN, json={"from": "x"}).status_code == 422
        assert client.post(picture("zz") + "/pin", headers=ADMIN).status_code == 404
        assert len(client.get(PINS, headers=ADMIN).json()["pins"]) == 2


def test_pinning_the_same_picture_days_and_slot_again_answers_the_existing_pin():
    with TestClient(app) as client:
        card("a", [tags(1)[0]])
        asked = {"from": "2026-12-24", "to": "2026-12-26", "slot": "Evening"}
        first = client.post(picture("a") + "/pin", headers=ADMIN, json=asked)
        again = client.post(picture("a") + "/pin", headers=ADMIN, json=asked)
        assert first.status_code == 201 and again.status_code == 200 and again.json() == first.json()
        assert len(client.get(PINS, headers=ADMIN).json()["pins"]) == 1
        other = client.post(picture("a") + "/pin", headers=ADMIN, json={**asked, "slot": "Morning"})
        assert other.status_code == 201 and other.json()["id"] != first.json()["id"]
        assert client.post(picture("a") + "/pin", headers=ADMIN, json={**asked, "to": "2026-12-27"}).status_code == 201
        assert len(client.get(PINS, headers=ADMIN).json()["pins"]) == 3


def test_family_cannot_pin():
    with TestClient(app) as client:
        card("a", [tags(1)[0]])
        assert client.post(picture("a") + "/pin").status_code in (401, 403)  # no token


def test_next_names_the_first_day_the_card_is_a_candidate_and_the_rule_or_the_pin():
    from datetime import date, timedelta
    day = lambda offset: (date.today() + timedelta(days=30 + offset)).isoformat()  # relative to today: a pin or a range in the past is dropped
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [two])
        put(client, [{"name": "Early", "words": [one], "when": {"from": day(-13), "to": day(2)}},
                     {"name": "Second", "words": [two], "when": {"from": day(3), "to": day(17)}}])
        found = client.get(picture("a") + "/next", headers=ADMIN, params={"start": day(0), "days": 14}).json()
        assert found["next"]["date"] == day(3) and found["next"]["rule"]["name"] == "Second" and found["next"]["pinned"] is False
        assert found["pins"] == [] and found["display"] is None  # no display in the house yet
        client.post(picture("a") + "/pin", headers=ADMIN, json={"from": day(1)})
        found = client.get(picture("a") + "/next", headers=ADMIN, params={"start": day(0)}).json()
        assert found["next"]["date"] == day(1) and found["next"]["pinned"] is True and len(found["pins"]) == 1
        assert client.get(picture("a") + "/next", headers=ADMIN, params={"start": day(0), "days": 1}).json()["next"] is None
        assert client.get(picture("zz") + "/next", headers=ADMIN).status_code == 404
        assert client.get(picture("a") + "/next", headers=ADMIN, params={"display": 999}).status_code == 404


def test_next_asks_every_art_slot_reports_no_rule_for_a_pin_or_the_screens_word_and_bounds_start():
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [two])
        card("b", ["sun"])
        put(client, [{"name": "Winter", "words": [one], "when": {"season": "winter"}}])
        slots = [s for s in check(client, WINTER, 1).json()["days"]]
        assert slots[0]["slot"]
        # a pin on one slot of the day (not necessarily the longest) still counts
        for slot in ("Day", "Afternoon", "Morning", "Evening"):
            client.post(picture("a") + "/pin", headers=ADMIN, json={"from": "2026-12-14", "slot": slot})
        found = client.get(picture("a") + "/next", headers=ADMIN, params={"start": "2026-12-14", "days": 1}).json()["next"]
        assert found and found["pinned"] is True and found["rule"] is None
        # the rule's words leave nothing, so the screen's own word holds and no rule is named
        held = client.get(picture("b") + "/next", headers=ADMIN, params={"start": "2026-12-14", "days": 1}).json()["next"]
        assert held and held["pinned"] is False and held["rule"] is None
        for bad in ("9999-12-31", "0001-01-01"):
            assert client.get(picture("a") + "/next", headers=ADMIN, params={"start": bad}).status_code == 422


def test_next_lists_the_pins_that_have_not_ended_by_today_not_by_start():
    with TestClient(app) as client:
        card("a", [tags(1)[0]])
        gone = date.today() - timedelta(days=30)
        client.post(picture("a") + "/pin", headers=ADMIN, json={"from": gone.isoformat(), "to": gone.isoformat()})
        client.post(picture("a") + "/pin", headers=ADMIN, json={"from": "2099-01-01"})
        answer = client.get(picture("a") + "/next", headers=ADMIN, params={"start": gone.isoformat()}).json()
        assert [p["from"] for p in answer["pins"]] == ["2099-01-01"]


def person(name, birthday):
    from wandbild import people
    people.create({"name": name, "kind": "child", "colour": "#aa5500", "birthday": birthday})


def test_a_birthday_rule_holds_on_a_day_a_person_has_their_birthday_and_the_check_shows_it():
    with TestClient(app) as client:
        one, two, _, _ = tags()
        card("a", [one])
        card("b", [two])
        person("Mia", "2016-12-15")
        put(client, [{"name": "Party", "words": [one], "when": {"birthday": True}}, {"name": "Rest", "words": [two]}])
        days = {d["date"]: d["rule"]["name"] for d in check(client, WINTER, 3).json()["days"]}
        assert days == {"2026-12-14": "Rest", "2026-12-15": "Party", "2026-12-16": "Rest"}


def test_a_leap_day_birthday_counts_on_28_february_in_a_year_without_one():
    from wandbild import artselect
    store.migrate()
    person("Leo", "2020-02-29")
    assert artselect.facts(date(2027, 2, 28))["birthday"] is True and artselect.facts(date(2027, 3, 1))["birthday"] is False
    assert artselect.facts(date(2028, 2, 29))["birthday"] is True and artselect.facts(date(2028, 2, 28))["birthday"] is False


def test_a_weather_rule_follows_the_given_weather_and_never_matches_without_it():
    from wandbild import artselect
    with TestClient(app) as client:
        put(client, [{"name": "Wet", "words": [tags(1)[0]], "when": {"weather": "rain"}}])
        assert artselect.decide(None, WINTER, "Day", "school", None, "rain")["rule"]["name"] == "Wet"
        assert artselect.decide(None, WINTER, "Day", "school", None, "snow")["rule"] is None
        assert artselect.decide(None, WINTER, "Day", "school")["rule"] is None


def test_the_composer_reads_todays_weather_word_only():
    from datetime import datetime
    from wandbild import playlist
    today = datetime.now(playlist.TZ).date()
    made = compose.Composer(lambda name: blocks.Part({"weather": {"cond": "Leichter Regen"}}))
    assert made._weather_word(today) == "rain" and made._weather_word(date(2020, 1, 1)) is None
    assert compose.Composer(lambda name: blocks.Part(None))._weather_word(today) is None
    assert compose.Composer(lambda name: blocks.Part({"weather": {}}))._weather_word(today) is None


def test_a_weather_rule_ignores_data_that_is_old_or_from_another_day_and_a_malformed_birthday_never_matches():
    from datetime import datetime, timedelta
    from wandbild import playlist, selection
    now = datetime.now(playlist.TZ)
    part = lambda **kw: blocks.Part({"weather": {"cond": "Regen"}}, **kw)
    assert compose.Composer(lambda name: part(fetched_at=now))._weather_word(now.date()) == "rain"
    assert compose.Composer(lambda name: part(fetched_at=now - timedelta(days=1)))._weather_word(now.date()) is None
    assert compose.Composer(lambda name: part(fetched_at=now, old=True))._weather_word(now.date()) is None
    for bad in (False, 0, "yes", 1):
        assert not selection.matches({"when": {"birthday": bad}}, WINTER, "Day", "school", {"birthday": True})
        assert not selection.matches({"when": {"birthday": bad}}, WINTER, "Day", "school", {"birthday": False})


def test_next_names_the_display_it_asked_the_first_one_or_the_one_in_the_query():
    with TestClient(app) as client:
        card("a", [tags()[0]])
        with closing(store.connect()) as connection:
            connection.execute("INSERT INTO playlists(name, body) VALUES ('p', '{}')")
            for name in ("Hallway", "Kitchen"):
                connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) VALUES (?, 'a', 'm', 'x', 'r', 1)", (name,))
            connection.commit()
        ids = {tv["name"]: tv["id"] for tv in store.tvs()}
        first = client.get(picture("a") + "/next", headers=ADMIN).json()
        assert first["display"] == {"id": ids["Hallway"], "name": "Hallway"}
        other = client.get(picture("a") + "/next", headers=ADMIN, params={"display": ids["Kitchen"]}).json()
        assert other["display"] == {"id": ids["Kitchen"], "name": "Kitchen"}


def test_next_names_the_display_whose_plan_it_used_when_the_first_has_none():
    with TestClient(app) as client:
        card("a", [tags()[0]])
        body = {"slots": [], "playlist": {}}
        with closing(store.connect()) as connection:
            connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('NoPlan', 'a', 'm', 'x', 'r')")
            connection.execute("INSERT INTO playlists(name, body) VALUES ('p', ?)", (json.dumps(body),))
            connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) VALUES ('Planned', 'a', 'm', 'x', 'r', (SELECT id FROM playlists WHERE name = 'p'))")
            connection.commit()
        found = client.get(picture("a") + "/next", headers=ADMIN).json()
        assert found["display"]["name"] == "Planned"
