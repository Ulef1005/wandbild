"""One picture's card over the API (#274, #21 slice 1): read, set fields and framing, retire. Every card is invented."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
FRAMING = {"mode": "fill", "zoom": 1.25, "mat": 0.04, "mat_colour": "#f4efe6"}


def card(card_id, words, file=None):
    return {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": [], "family": "ok", "places": "w",
            "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": file or f"{card_id}.jpg", "private": False, "w": 8, "h": 6}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    (tmp_path / "pictures").mkdir()
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    (tmp_path / "state" / "vault" / "pictures").mkdir(parents=True)  # the app's own root: where an `app` card's file lives (#281)
    for name in ("a.jpg", "b.jpg", "shared.jpg"):
        (tmp_path / "pictures" / name).write_bytes(b"x")
        (tmp_path / "state" / "vault" / "pictures" / name).write_bytes(b"x")
    store.migrate()
    store.save_vault_cards([(card_id, body, "0" * 64, "2026-12-14T00:00:00+01:00", None) for card_id, body in
                            [("a", card("a", ["rain"])), ("b", card("b", ["rain", "snow"])), ("s1", card("s1", ["snow"], "shared.jpg")),
                             ("s2", card("s2", ["snow"], "shared.jpg"))]])
    with closing(store.connect()) as connection:
        connection.execute("UPDATE vault_cards SET origin = 'app' WHERE card_id IN ('b', 's1')")
        connection.commit()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def family_headers(client):
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    return {"Authorization": f"Bearer {made['token']}"}


def put(client, card_id, body):
    return client.put(f"/api/v1/pictures/{card_id}", json=body, headers=ADMIN)


def test_get_answers_the_whole_card_for_any_caller_and_404_for_none(client):
    found = client.get("/api/v1/pictures/a", headers=family_headers(client))
    assert found.status_code == 200
    assert found.json()["picture"] | {"edited_at": None} == card("a", ["rain"]) | {
        "card_id": "a", "origin": "folder", "edited_at": None, "shown": {"count": 0, "last": None}, "file_shared": False}
    assert client.get("/api/v1/pictures/nope", headers=ADMIN).status_code == 404
    assert client.get("/api/v1/pictures/a").status_code == 401


def test_put_sets_the_fields_sent_and_stamps_the_edit(client):
    answer = put(client, "a", {"title": "Rain at Night", "artist": "Invented Artist", "kind": "poster", "utility": True,
                               "source": "a folder", "focus": [0.2, 0.7], "framing": FRAMING, "words": ["snow"], "also": ["rain"]})
    assert answer.status_code == 200
    body = answer.json()["picture"]
    assert (body["title"], body["kind"], body["utility"], body["focus"], body["framing"], body["words"], body["also"]) == \
        ("Rain at Night", "poster", True, [0.2, 0.7], FRAMING, ["snow"], ["rain"])
    assert body["edited_at"] and body["trim"] == [0, 0, 0, 0] and body["file"] == "a.jpg"
    assert client.get("/api/v1/pictures/a", headers=ADMIN).json()["picture"]["framing"] == FRAMING


def test_null_clears_kind_and_framing_and_a_card_without_them_keeps_its_trim(client):
    put(client, "a", {"kind": "poster", "framing": FRAMING})
    cleared = put(client, "a", {"kind": None, "framing": None}).json()["picture"]
    assert "kind" not in cleared and "framing" not in cleared and cleared["trim"] == [0, 0, 0, 0]


@pytest.mark.parametrize("body", [
    {}, {"nope": 1}, {"title": ""[:0] or 5}, {"title": "x" * 201}, {"title": "a\x00b"}, {"kind": "sculpture"}, {"family": "template"},
    {"family": None}, {"utility": None}, {"source": None}, {"source": "a\nb"}, {"source": "x" * 201}, {"words": []}, {"words": ["notaword"]}, {"utility": "yes"}, {"focus": [0.5, 2]}, {"focus": [0.5]},
    {"framing": {**FRAMING, "mode": "stretch"}}, {"framing": {**FRAMING, "zoom": 1.6}}, {"framing": {**FRAMING, "zoom": 0.9}},
    {"framing": {**FRAMING, "mat": 0.11}}, {"framing": {**FRAMING, "mat_colour": "red"}}, {"framing": {**FRAMING, "mat_colour": "#12345"}},
    {"framing": {"mode": "fit"}}, {"framing": {**FRAMING, "extra": 1}}, {"framing": {**FRAMING, "zoom": True}}, {"framing": "fill"}])
def test_a_bad_value_is_422_and_writes_nothing(client, body):
    assert put(client, "a", body).status_code == 422
    assert client.get("/api/v1/pictures/a", headers=ADMIN).json()["picture"]["edited_at"] is None


def test_put_and_delete_are_admin_only_and_404_for_a_card_that_is_not_there(client):
    family = family_headers(client)
    assert client.put("/api/v1/pictures/a", json={"title": "x"}, headers=family).status_code == 403
    assert client.delete("/api/v1/pictures/a", headers=family).status_code == 403
    assert put(client, "nope", {"title": "x"}).status_code == 404
    assert client.delete("/api/v1/pictures/nope", headers=ADMIN).status_code == 404


def test_delete_retires_and_removes_the_file_only_of_an_app_picture(client, tmp_path):
    folder = client.delete("/api/v1/pictures/a", headers=ADMIN)
    assert folder.json() == {"retired": "a", "file_removed": False} and (tmp_path / "pictures" / "a.jpg").exists()
    app_owned = client.delete("/api/v1/pictures/b", headers=ADMIN)
    assert app_owned.json() == {"retired": "b", "file_removed": True} and not (tmp_path / "state" / "vault" / "pictures" / "b.jpg").exists() \
        and (tmp_path / "pictures" / "b.jpg").exists()
    assert client.get("/api/v1/pictures/a", headers=ADMIN).status_code == 404
    assert client.delete("/api/v1/pictures/a", headers=ADMIN).status_code == 404
    assert put(client, "a", {"title": "x"}).status_code == 404
    assert "a" not in [row["card_id"] for row in client.get("/api/v1/pictures", headers=ADMIN).json()["pictures"]]


def test_a_file_another_live_card_names_is_kept(client, tmp_path):
    assert client.delete("/api/v1/pictures/s1", headers=ADMIN).json()["file_removed"] is False
    assert (tmp_path / "pictures" / "shared.jpg").exists()
    assert client.delete("/api/v1/pictures/s2", headers=ADMIN).json()["file_removed"] is False  # s2 is a folder card


def test_get_says_whether_another_live_card_uses_the_file_and_how_often_it_was_shown(client, monkeypatch):
    one = lambda card_id: client.get(f"/api/v1/pictures/{card_id}", headers=ADMIN).json()["picture"]
    assert one("s1")["file_shared"] is True and one("s2")["file_shared"] is True and one("a")["file_shared"] is False
    client.delete("/api/v1/pictures/s2", headers=ADMIN)  # a retired card no longer shares the file
    assert one("s1")["file_shared"] is False
    from wandbild import vault
    monkeypatch.setattr(vault, "shown_counts", lambda: {"a": {"count": 12, "last": "2026-12-07"}})
    assert one("a")["shown"] == {"count": 12, "last": "2026-12-07"} and one("b")["shown"] == {"count": 0, "last": None}


def test_a_card_without_framing_is_still_a_whole_card_for_the_listing(client):
    put(client, "a", {"framing": FRAMING})
    assert "a" in [row["card_id"] for row in client.get("/api/v1/pictures", headers=ADMIN).json()["pictures"]]
    assert client.get("/api/v1/pictures/a", headers=ADMIN).json()["picture"]["framing"] == FRAMING


def test_a_damaged_stored_card_is_422_on_get_and_put(client):
    with closing(store.connect()) as connection:
        connection.execute("UPDATE vault_cards SET card = ? WHERE card_id = 'a'", (json.dumps({"id": "a", "words": "rain"}),))
        connection.commit()
    assert client.get("/api/v1/pictures/a", headers=ADMIN).status_code == 422
    assert put(client, "a", {"title": "x"}).status_code == 422


def test_a_stored_card_with_a_odd_source_is_still_listed(client):
    with closing(store.connect()) as connection:
        connection.execute("UPDATE vault_cards SET card = ? WHERE card_id = 'a'", (json.dumps({**card("a", ["rain"]), "source": "x" * 300, "utility": 1}),))
        connection.commit()
    assert "a" in [row["card_id"] for row in client.get("/api/v1/pictures", headers=ADMIN).json()["pictures"]]


def test_the_source_of_a_picture_from_an_art_source_cannot_be_changed_and_a_text_source_still_can(client):
    origin = {"site": "commons", "id": "File:Wave.jpg", "url": "https://commons.wikimedia.org/wiki/File:Wave.jpg"}
    with closing(store.connect()) as connection:
        connection.execute("UPDATE vault_cards SET card = ? WHERE card_id = 'a'", (json.dumps({**card("a", ["rain"]), "source": origin}),))
        connection.commit()
    refused = put(client, "a", {"source": "my own"})
    assert refused.status_code == 422 and "art source" in refused.json()["detail"]
    assert put(client, "a", {"title": "Renamed"}).status_code == 200
    assert store.vault_cards()["a"]["card"]["source"] == origin
    assert put(client, "b", {"source": "a folder"}).status_code == 200
