"""The art selection's routes: rules, exceptions and pins (#22 slice 2). Every card and rule here is invented."""
import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displaysetup, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
RULES = "/api/v1/selection/rules"
PINS = "/api/v1/pins"
NOW = "2026-12-14T10:00:00+01:00"


def family():
    return {"Authorization": f"Bearer {callers.add('mama', 'family')}"}


def words(count=3):
    return [tag for group in store.tag_groups().values() for tag in group.split()][:count]


def card(card_id="c1", retired=False):
    store.add_app_card(card_id, {"id": card_id, "file": f"{card_id}.jpg", "title": card_id, "words": [], "also": [], "family": "ok",
                                 "places": "w", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False, "w": 8, "h": 6},
                       card_id * 4, NOW)
    if retired:
        from contextlib import closing
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE vault_cards SET retired_at = ? WHERE card_id = ?", (NOW, card_id))


def rule(name="Advent", tags=None, **extra):
    return {"name": name, "words": tags or [], **extra}


def test_nothing_saved_is_empty_and_shared():
    with TestClient(app) as client:
        assert client.get(RULES, headers=ADMIN).json() == {"rules": [], "never": [], "own": False}
        assert client.get(PINS, headers=ADMIN).json() == {"pins": []}


def test_a_put_keeps_the_order_makes_ids_and_the_get_and_family_read_it():
    with TestClient(app) as client:
        one, two, three = words()
        body = {"rules": [rule("Advent", [one], when={"from": "12-01", "to": "12-26"}), rule("Winter", [two, three], when={"season": "winter"})],
                "never": [{"name": "Halloween outside October", "never": [three], "when": {"from": "11-01", "to": "09-30"}}]}
        put = client.put(RULES, headers=ADMIN, json=body)
        assert put.status_code == 200
        found = put.json()
        assert [r["name"] for r in found["rules"]] == ["Advent", "Winter"] and [r["order"] for r in found["rules"]] == [0, 1]
        assert all(r["id"] for r in found["rules"] + found["never"]) and found["rules"][0]["on"] is True and found["own"] is False
        reorder = {"rules": list(reversed(found["rules"])), "never": found["never"]}
        again = client.put(RULES, headers=ADMIN, json=reorder).json()
        assert [r["name"] for r in again["rules"]] == ["Winter", "Advent"] and [r["order"] for r in again["rules"]] == [0, 1]
        assert client.get(RULES, headers=family()).json() == again


def test_family_cannot_write_and_a_family_put_is_403():
    with TestClient(app) as client:
        headers = family()
        assert client.put(RULES, headers=headers, json={"rules": [], "never": []}).status_code == 403
        assert client.post(PINS, headers=headers, json={"card_id": "c1", "from": "2026-12-24"}).status_code == 403
        assert client.delete(f"{PINS}/abc", headers=headers).status_code == 403


@pytest.mark.parametrize("make", [
    lambda w: {"rules": [rule("X", ["no-such-tag"])], "never": []},                                   # an unknown word
    lambda w: {"rules": [rule("X", w[:1], never=["no-such-tag"])], "never": []},                      # an unknown never
    lambda w: {"rules": [rule("X", w[:1], when={"from": "13-45"})], "never": []},                    # a bad date
    lambda w: {"rules": [rule("X", w[:1], when={"from": "2026-12-26", "to": "2026-12-01"})], "never": []},
    lambda w: {"rules": [rule("X", w[:1], when={"from": "2026-12-01", "to": "12-26"})], "never": []},  # a date with a month and day
    lambda w: {"rules": [rule("X", w[:1], when={"day_type": "Funday"})], "never": []},
    lambda w: {"rules": [rule("X", w[:1], when={"season": "monsoon"})], "never": []},
    lambda w: {"rules": [rule("X", w[:1], when={"slot": "Evening"})], "never": []},                  # a slot without its day type
    lambda w: {"rules": [rule("X", w[:1], when={"weather": "drizzle"})], "never": []},               # a weather that is no word
    lambda w: {"rules": [rule("X", w[:1], when={"birthday": "yes"})], "never": []},                  # a birthday condition is true or left out
    lambda w: {"rules": [rule("X", w[:1], when={"birthday": False})], "never": []},
    lambda w: {"rules": [rule("X", w[:1], when={"colour": "red"})], "never": []},                    # an unknown condition
    lambda w: {"rules": [rule("X", [])], "never": []},                                                # nothing to show or hide
    lambda w: {"rules": [rule("", w[:1])], "never": []},
    lambda w: {"rules": [rule("X", w[:1], id="a"), rule("Y", w[:1], id="a")], "never": []},          # a twice used id
    lambda w: {"rules": [rule("X", w[:1], on="yes")], "never": []},
    lambda w: {"rules": [rule("X", w[:1], extra=1)], "never": []},                                   # an unknown field
    lambda w: {"rules": [], "never": [{"name": "E", "words": w[:1], "never": w[1:2]}]},               # an exception with words to show
    lambda w: {"rules": [], "never": [{"name": "E"}]},                                                # an exception that hides nothing
    lambda w: {"rules": [rule("X", w[:1])] * 201, "never": []},
    lambda w: {"rules": [rule("X", w[:1])]},                                                          # never missing
    lambda w: {"rules": [rule("X", w[:1])], "never": [], "shared": True},
    lambda w: {"rules": [rule("X", w[:1], when={"from": "2-9"})], "never": []},                       # not MM-DD
    lambda w: {"rules": [rule("X", w[:1], when={"from": "20261201", "to": "20261226"})], "never": []},  # not YYYY-MM-DD
    lambda w: {"rules": [{"name": "X", "words": 0, "never": w[:1]}], "never": []},                   # not a list
    lambda w: {"rules": [{"name": "X", "words": w[:1], "never": False}], "never": []},
    lambda w: {"rules": [], "never": [{"name": "E", "words": [], "never": w[:1]}]},                  # an exception has no words key
])
def test_what_cannot_be_kept_is_422_and_nothing_is_stored(make):
    with TestClient(app) as client:
        before = client.get(RULES, headers=ADMIN).json()
        answer = client.put(RULES, headers=ADMIN, json=make(words(3)))
        assert answer.status_code == 422, answer.text
        assert client.get(RULES, headers=ADMIN).json() == before


def test_a_never_may_name_a_card_and_a_slot_goes_with_its_day_type():
    with TestClient(app) as client:
        card("c1")
        one = words(1)[0]
        ok = client.put(RULES, headers=ADMIN, json={"rules": [rule("Evening", [one], when={"day_type": "Free day", "slot": "Evening"}, never=["c1"])], "never": []})
        assert ok.status_code == 200 and ok.json()["rules"][0]["never"] == ["c1"]


def test_a_display_has_its_own_rules_and_can_go_back_to_the_shared_ones():
    with TestClient(app) as client:
        one, two, _ = words()
        client.put(RULES, headers=ADMIN, json={"rules": [rule("House", [one])], "never": []})
        display, _token = displaysetup.create("Flur", "web", "1920x1080")
        tv = display["id"]
        assert client.get(RULES, headers=ADMIN, params={"display": tv}).json()["own"] is False
        own = client.put(RULES, headers=ADMIN, params={"display": tv}, json={"rules": [rule("Hall", [two])], "never": []}).json()
        assert own["own"] is True and [r["name"] for r in own["rules"]] == ["Hall"]
        assert [r["name"] for r in client.get(RULES, headers=ADMIN).json()["rules"]] == ["House"]  # the house's is untouched
        back = client.put(RULES, headers=ADMIN, params={"display": tv}, json={"shared": True}).json()
        assert back["own"] is False and [r["name"] for r in back["rules"]] == ["House"]
        assert client.put(RULES, headers=ADMIN, json={"shared": True}).status_code == 422  # shared needs a display
        assert client.get(RULES, headers=ADMIN, params={"display": 999}).status_code == 404
        assert client.put(RULES, headers=ADMIN, params={"display": 999}, json={"rules": [], "never": []}).status_code == 404


def test_a_pin_is_added_listed_by_date_and_deleted():
    with TestClient(app) as client:
        card("c1")
        card("c2")
        late = client.post(PINS, headers=ADMIN, json={"card_id": "c2", "from": "2026-12-26", "to": "2026-12-28", "slot": "Evening"})
        day = client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-24"})
        assert late.status_code == 201 and day.status_code == 201
        assert day.json()["to"] == "2026-12-24" and day.json()["slot"] is None and day.json()["id"]
        listed = client.get(PINS, headers=family()).json()["pins"]
        assert [p["card_id"] for p in listed] == ["c1", "c2"]
        assert client.delete(f"{PINS}/{day.json()['id']}", headers=ADMIN).status_code == 200
        assert [p["card_id"] for p in client.get(PINS, headers=ADMIN).json()["pins"]] == ["c2"]
        assert client.delete(f"{PINS}/{day.json()['id']}", headers=ADMIN).status_code == 404


@pytest.mark.parametrize("body", [
    {"card_id": "missing", "from": "2026-12-24"},
    {"card_id": "gone", "from": "2026-12-24"},                                  # retired
    {"card_id": "c1"},                                                            # no date
    {"card_id": "c1", "from": "24.12.2026"},
    {"card_id": "c1", "from": "2026-12-24", "to": "2026-12-01"},
    {"card_id": "c1", "from": "2026-12-24", "slot": " "},
    {"card_id": "c1", "from": "2026-12-24", "mood": "x"},
    {"card_id": 7, "from": "2026-12-24"},
    {"card_id": "c1", "from": "20261224"},
    {"card_id": "c1", "from": "2026-12-24", "to": 0},
    {"card_id": "c1", "from": "2026-12-24", "to": False},
])
def test_a_bad_pin_is_422(body):
    with TestClient(app) as client:
        card("c1")
        card("gone", retired=True)
        assert client.post(PINS, headers=ADMIN, json=body).status_code == 422
        assert client.get(PINS, headers=ADMIN).json() == {"pins": []}


def test_the_rules_and_the_pins_do_not_overwrite_each_other():
    with TestClient(app) as client:
        card("c1")
        client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-24"})
        client.put(RULES, headers=ADMIN, json={"rules": [rule("X", words(1))], "never": []})
        assert len(client.get(PINS, headers=ADMIN).json()["pins"]) == 1
        client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-25"})
        assert len(client.get(RULES, headers=ADMIN).json()["rules"]) == 1


def test_an_exception_has_no_words_key_and_a_huge_display_is_404_or_422():
    with TestClient(app) as client:
        one, two, _ = words()
        found = client.put(RULES, headers=ADMIN, json={"rules": [], "never": [{"name": "E", "never": [one]}]}).json()
        assert "words" not in found["never"][0]
        assert client.get(RULES, headers=ADMIN, params={"display": 10 ** 30}).status_code == 422
        assert client.get(RULES, headers=ADMIN, params={"display": 2 ** 31}).status_code == 404


def test_shared_must_be_true_and_alone():
    with TestClient(app) as client:
        display, _ = displaysetup.create("Flur", "web", "1920x1080")
        params = {"display": display["id"]}
        assert client.put(RULES, headers=ADMIN, params=params, json={"shared": 1}).status_code == 422
        assert client.put(RULES, headers=ADMIN, params=params, json={"shared": "true"}).status_code == 422
        assert client.put(RULES, headers=ADMIN, params=params, json={"shared": True, "rules": []}).status_code == 422


def test_a_pin_whose_picture_was_retired_is_not_listed():
    with TestClient(app) as client:
        card("c1")
        client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-24"})
        from contextlib import closing
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE vault_cards SET retired_at = ? WHERE card_id = 'c1'", (NOW,))
        assert client.get(PINS, headers=ADMIN).json() == {"pins": []}


def test_pin_ids_are_not_reused(monkeypatch):
    from wandbild import artrules
    ids = iter(["aaaa0000", "aaaa0000", "bbbb1111"])
    monkeypatch.setattr(artrules.secrets, "token_hex", lambda n: next(ids))
    with TestClient(app) as client:
        card("c1")
        first = client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-24"}).json()
        second = client.post(PINS, headers=ADMIN, json={"card_id": "c1", "from": "2026-12-25"}).json()
        assert first["id"] == "aaaa0000" and second["id"] == "bbbb1111"


def test_a_tag_renamed_or_merged_is_followed_by_the_rules_and_a_removal_is_refused():
    from wandbild import tags
    with TestClient(app) as client:
        one, two, three = words()
        display, _ = displaysetup.create("Flur", "web", "1920x1080")
        client.put(RULES, headers=ADMIN, json={"rules": [rule("A", [one, two])], "never": [{"name": "E", "never": [one]}]})
        client.put(RULES, headers=ADMIN, params={"display": display["id"]}, json={"rules": [rule("B", [one])], "never": []})
        ids = {name: tag_id for tag_id, name in store_tags()}
        refused = client.delete(f"/api/v1/tags/{ids[one]}", headers=ADMIN, params={"confirm": "true"})
        assert refused.status_code == 409
        tags.change_tag(ids[one], {"name": "renamed-one"})
        house = client.get(RULES, headers=ADMIN).json()
        assert house["rules"][0]["words"] == ["renamed-one", two] and house["never"][0]["never"] == ["renamed-one"]
        assert client.get(RULES, headers=ADMIN, params={"display": display["id"]}).json()["rules"][0]["words"] == ["renamed-one"]
        tags.merge_tag(ids[one], ids[two])  # the first tag is now "renamed-one": merging it into the second
        merged = client.get(RULES, headers=ADMIN).json()
        assert merged["rules"][0]["words"] == [two] and merged["never"][0]["never"] == [two]


def store_tags():
    from contextlib import closing
    with closing(store.connect()) as connection:
        return connection.execute("SELECT id, name FROM tags").fetchall()
