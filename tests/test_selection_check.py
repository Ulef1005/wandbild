"""The art selection at work: the composer's hook and the 7-day check (#22 slice 3). Every card and rule is invented."""
import copy
import json
from contextlib import closing
from datetime import date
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
