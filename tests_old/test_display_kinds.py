"""The kinds a display may show (#415, #60 slice 4). Every card and display here is invented."""
import copy
from contextlib import closing
from datetime import date

import pytest
from fastapi.testclient import TestClient

from wandbild import artselect, callers, displaysetup, playlist, store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WEB = {"name": "Flur", "adapter": "web", "resolution": "1920x1080"}
NOW = "2026-12-14T10:00:00+01:00"


@pytest.fixture(autouse=True)
def migrated():
    store.migrate()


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
    monkeypatch.setattr(store, "display_playlist", lambda tv_id, path=None: body)


@pytest.fixture
def client():
    store.seed({"playlists": {"main": playlist.load_sample()}})
    with TestClient(app) as test:
        yield test


def word():
    return [tag for group in store.tag_groups().values() for tag in group.split()][0]


def add(card_id, kind=None):
    card = {"id": card_id, "file": f"{card_id}.jpg", "title": card_id, "words": [word()], "also": [], "family": "ok",
            "places": "f", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False, "w": 8, "h": 6}
    if kind:
        card["kind"] = kind
    store.add_app_card(card_id, card, card_id * 4, NOW)


def cards():
    for card_id, kind in (("p1", "photo"), ("p2", "photo"), ("a1", "artwork"), ("d1", "drawing"), ("s1", "poster"), ("n1", None)):
        add(card_id, kind)
    return store.vault_cards()


def ids(found):
    return sorted(found)


def test_no_limit_is_the_default_and_a_card_with_no_kind_shows_only_then():
    rows = cards()
    assert ids(vault.fitting_cards([word()], "f", rows)) == ["a1", "d1", "n1", "p1", "p2", "s1"]
    assert ids(vault.fitting_cards([word()], "f", rows, kinds=["photo"])) == ["p1", "p2"]
    assert ids(vault.fitting_cards([word()], "f", rows, kinds=["photo", "poster"])) == ["p1", "p2", "s1"]
    assert "n1" not in vault.fitting_cards([word()], "f", rows, kinds=list(vault.KINDS))  # a list is a limit; all four is stored as none


def test_a_display_is_all_kinds_until_it_is_limited_and_all_four_clears_the_limit(client):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    assert shown["kinds"] == list(vault.KINDS) and store.display_kinds(shown["id"]) is None
    put = client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["photo"]}, headers=ADMIN)
    assert put.status_code == 200 and put.json()["kinds"] == ["photo"] and store.display_kinds(shown["id"]) == ["photo"]
    assert client.get(f"/api/v1/displays/{shown['id']}", headers=ADMIN).json()["kinds"] == ["photo"]
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"name": "Flur 2"}, headers=ADMIN).json()["kinds"] == ["photo"]  # not named: stays
    some = client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["poster", "photo"]}, headers=ADMIN)
    assert some.json()["kinds"] == [kind for kind in vault.KINDS if kind in ("poster", "photo")]  # in the order of the kinds
    every = client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["photo", "drawing", "artwork", "poster"]}, headers=ADMIN)
    assert every.json()["kinds"] == list(vault.KINDS) and store.display_kinds(shown["id"]) is None
    client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["photo"]}, headers=ADMIN)
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": None}, headers=ADMIN).json()["kinds"] == list(vault.KINDS)
    assert store.display_kinds(shown["id"]) is None


@pytest.mark.parametrize("value", [[], ["sticker"], ["photo", "photo"], "photo", [1], {"photo": True}, True])
def test_an_empty_list_or_a_bad_kind_is_422_and_changes_nothing(client, value):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["drawing"]}, headers=ADMIN)
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": value}, headers=ADMIN).status_code == 422
    assert store.display_kinds(shown["id"]) == ["drawing"]


def test_family_reads_the_kinds_and_cannot_write_them(client):
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    assert client.put(f"/api/v1/displays/{shown['id']}", json={"kinds": ["photo"]}, headers=family).status_code == 403
    assert store.display_kinds(shown["id"]) is None


def test_a_stored_value_that_is_no_list_of_kinds_is_no_limit(client):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()
    for stored in ("junk", '["sticker"]', "[]", '"photo"', '{"a": 1}'):
        with closing(store.connect()) as connection, connection:
            connection.execute("UPDATE tvs SET kinds = ? WHERE id = ?", (stored, shown["id"]))
        assert store.display_kinds(shown["id"]) is None
        assert client.get(f"/api/v1/displays/{shown['id']}", headers=ADMIN).json()["kinds"] == list(vault.KINDS)
    assert store.display_kinds(None) is None and store.display_kinds(999) is None


def test_the_check_and_the_matches_count_only_the_allowed_kinds_of_the_display_asked_for(client):
    cards()
    one = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()["id"]
    other = client.post("/api/v1/displays", json={**WEB, "name": "Kueche"}, headers=ADMIN).json()["id"]
    client.put(f"/api/v1/displays/{one}", json={"kinds": ["photo"]}, headers=ADMIN)
    tag = word()
    count = lambda **query: client.get("/api/v1/selection/matches", params={"words": tag, **query}, headers=ADMIN).json()["pictures"]
    assert count() == 6 and count(display=other) == 6 and count(display=one) == 2
    assert client.get("/api/v1/selection/matches", params={"display": 0}, headers=ADMIN).status_code == 422
    client.put("/api/v1/selection/rules", headers=ADMIN, json={"rules": [{"name": "All", "words": [tag]}], "never": []})
    days = lambda display: client.get("/api/v1/selection/check", params={"display": display, "days": 7, "start": "2026-12-14"}, headers=ADMIN).json()["days"]
    seen = [day["pictures"] for day in days(one) if day["slot"]]
    assert seen and set(seen) == {2}
    assert {day["pictures"] for day in days(other) if day["slot"]} == {6}


def test_a_display_left_with_nothing_counts_zero_and_says_why(client):
    cards()
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()["id"]
    tag = word()
    client.put("/api/v1/selection/rules", headers=ADMIN, json={"rules": [{"name": "All", "words": [tag]}], "never": []})
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM vault_cards WHERE card_id != 'p1'")
    client.put(f"/api/v1/displays/{shown}", json={"kinds": ["drawing"]}, headers=ADMIN)
    days = [day for day in client.get("/api/v1/selection/check", params={"display": shown, "days": 7, "start": "2026-12-14"}, headers=ADMIN).json()["days"] if day["slot"]]
    assert days and all(day["pictures"] == 0 and day["none_left"]["reason"] == "kind_limit" for day in days)


def test_the_rules_keep_the_kinds_when_a_display_goes_back_to_the_shared_rules(client):
    shown = client.post("/api/v1/displays", json=WEB, headers=ADMIN).json()["id"]
    client.put(f"/api/v1/displays/{shown}", json={"kinds": ["poster"]}, headers=ADMIN)
    client.put("/api/v1/selection/rules", headers=ADMIN, params={"display": shown}, json={"rules": [{"name": "Own", "words": [word()]}], "never": []})
    assert client.put("/api/v1/selection/rules", headers=ADMIN, params={"display": shown}, json={"shared": True}).status_code == 200
    assert store.display_kinds(shown) == ["poster"]


def test_the_pick_honours_the_kinds(monkeypatch):
    cards()
    monkeypatch.setattr(vault, "_showable", lambda row, folder: {"file": row["card"]["file"]})  # no picture files needed
    pick = lambda **extra: vault.pick(word(), "f", "b", date(2026, 12, 14), remember=False, **extra)
    shown = pick(kinds=["artwork"])
    assert shown and shown["card_id"] == "a1"
    assert pick(kinds=["drawing", "poster"])["card_id"] in {"d1", "s1"}
    assert pick(kinds=None) is not None and pick(kinds=["drawing"])["card_id"] == "d1"
    assert pick(kinds=["photo"], avoid={"p1", "p2"})["card_id"] in {"p1", "p2"}  # avoid only orders; nothing outside the kinds comes in


def test_the_preview_says_why_a_template_has_no_picture_for_the_display_s_kinds(client, monkeypatch):
    cards()
    monkeypatch.setattr(vault, "_showable", lambda row, folder: {"file": row["card"]["file"]})
    assert vault.explain(word(), "f") is None
    assert vault.explain(word(), "f", kinds=["photo"]) is None
    with closing(store.connect()) as connection, connection:
        connection.execute("DELETE FROM vault_cards WHERE card_id NOT IN ('a1')")
    assert vault.explain(word(), "f", kinds=["photo"]) == {"rule": word(), "reason": "of a kind this display shows"}


def test_matches_for_a_display_that_is_not_there_is_404(client):
    cards()
    assert client.get("/api/v1/selection/matches", params={"display": 999}, headers=ADMIN).status_code == 404


def test_deeply_nested_stored_text_is_no_limit():
    assert store.read_kinds("[" * 5000 + "]" * 5000) is None
