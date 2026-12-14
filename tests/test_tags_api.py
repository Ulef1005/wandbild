"""Topics and tags over the API (#17 slice 2): the lists, the writes, and what a rename, merge or remove rewrites."""
import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from test_plans_api import WEB, sample
from wandbild import store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


def card(card_id, words, also=()):
    return {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": list(also), "family": "ok", "places": "w",
            "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False, "w": 8, "h": 6}


@pytest.fixture
def client():
    store.migrate()
    store.seed({"playlists": {"main": sample()}})
    store.save_vault_cards([(cid, body, "0" * 64, "2026-12-14T00:00:00+01:00", retired)
                            for cid, body, retired in [("a", card("a", ["rain", "sun"]), None), ("b", card("b", ["sun"], ["rain"]), None),
                                                       ("c", card("c", ["snow"]), None), ("r", card("r", ["sun"]), "2026-12-01")]])
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def family(client):
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    return {"Authorization": f"Bearer {made['token']}"}


def tag_id(client, name):
    for topic in client.get("/api/v1/topics", headers=ADMIN).json()["topics"]:
        for found in topic["tags"]:
            if found["name"] == name:
                return found["id"]
    raise KeyError(name)


def stored(sql, *args):
    with closing(store.connect()) as db:
        return db.execute(sql, args).fetchall()


def words_of(card_id):
    found = json.loads(stored("SELECT card FROM vault_cards WHERE card_id = ?", card_id)[0][0])
    return found["words"], found["also"]


def test_a_damaged_card_is_left_alone_and_a_rename_keeps_duplicates(client):
    with closing(store.connect()) as db, db:
        db.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at) VALUES ('x', ?, ?, ?)",
                   (json.dumps({"id": "x", "words": "sunshine", "also": []}), "0" * 64, "2026-12-14T00:00:00+01:00"))
        db.execute("INSERT INTO vault_cards(card_id, card, sha256, imported_at) VALUES ('y', ?, ?, ?)",
                   (json.dumps({"id": "y", "words": 5}), "0" * 64, "2026-12-14T00:00:00+01:00"))
    before = stored("SELECT card FROM vault_cards WHERE card_id IN ('x', 'y') ORDER BY card_id")
    assert client.put(f"/api/v1/tags/{tag_id(client, 'sun')}", json={"name": "solar"}, headers=ADMIN).status_code == 200
    assert stored("SELECT card FROM vault_cards WHERE card_id IN ('x', 'y') ORDER BY card_id") == before
    assert client.delete(f"/api/v1/tags/{tag_id(client, 'snow')}?confirm=true", headers=ADMIN).status_code == 409


def test_a_hold_that_ran_out_or_belongs_to_a_retired_display_does_not_block_a_remove(client):
    shown = client.post("/api/v1/displays", json={**WEB, "plan": "main"}, headers=ADMIN).json()["id"]
    sun = tag_id(client, "sun")
    client.post("/api/v1/tags", json={"name": "held", "topic_id": 1}, headers=ADMIN)
    held = tag_id(client, "held")
    hold = json.dumps({"inline": {"template": "art", "blocks": None, "word": "held"}})
    with closing(store.connect()) as db, db:
        db.execute("UPDATE tvs SET hold = ?, hold_until = ? WHERE id = ?", (hold, "2999-01-01T00:00:00+00:00", shown))
    assert client.delete(f"/api/v1/tags/{held}", headers=ADMIN).json() == {"removed": False, "pictures": 0, "plans": 0, "holds": 1}
    assert client.delete(f"/api/v1/tags/{held}?confirm=true", headers=ADMIN).status_code == 409
    with closing(store.connect()) as db, db:
        db.execute("UPDATE tvs SET hold_until = ?", ("2000-01-01T00:00:00+00:00",))
    assert client.delete(f"/api/v1/tags/{held}?confirm=true", headers=ADMIN).json()["removed"] is True
    assert sun  # the plan's tag is untouched


def test_nulls_in_a_put_are_no_change_and_a_topic_name_has_no_control_characters(client):
    sun = tag_id(client, "sun")
    topics = client.get("/api/v1/topics", headers=ADMIN).json()["topics"]
    moved = client.put(f"/api/v1/tags/{sun}", json={"name": None, "topic_id": topics[5]["id"]}, headers=ADMIN)
    assert moved.status_code == 200 and moved.json()["name"] == "sun" and moved.json()["topic_id"] == topics[5]["id"]
    recoloured = client.put(f"/api/v1/topics/{topics[0]['id']}", json={"name": None, "colour": "tag-8"}, headers=ADMIN)
    assert recoloured.json()["name"] == "Seasons" and recoloured.json()["colour"] == "tag-8"
    for name in ("\u0000", "a\nb", "a\tb"):
        assert client.post("/api/v1/topics", json={"name": name}, headers=ADMIN).status_code == 422, repr(name)


def test_a_plan_with_a_number_that_is_not_json_refuses_the_rename_with_409(client):
    with closing(store.connect()) as db, db:
        text = db.execute("SELECT body FROM playlists").fetchone()[0]
        db.execute("UPDATE playlists SET body = ?", (text.replace('"sources": []', '"sources": [], "x": NaN', 1),))
    assert client.put(f"/api/v1/tags/{tag_id(client, 'sun')}", json={"name": "solar"}, headers=ADMIN).status_code == 409
    assert words_of("a") == (["rain", "sun"], [])


def test_the_list_has_the_eight_topics_their_tags_and_counts(client):
    topics = client.get("/api/v1/topics", headers=ADMIN).json()["topics"]
    assert [t["name"] for t in topics][:2] == ["Seasons", "Weather"] and len(topics) == 8 and topics[0]["colour"] == "tag-1"
    rain = next(t for topic in topics for t in topic["tags"] if t["name"] == "rain")
    assert rain["pictures"] == 2 and rain["few"] is True
    assert client.get("/api/v1/topics").status_code == 401
    assert client.get("/api/v1/topics", headers=family(client)).status_code == 200


def test_family_cannot_write_and_a_missing_token_is_401(client):
    mama = family(client)
    for method, url, body in [("post", "/api/v1/topics", {"name": "X"}), ("put", "/api/v1/topics/1", {"name": "X"}), ("delete", "/api/v1/topics/1", None),
                              ("post", "/api/v1/tags", {"name": "x", "topic_id": 1}), ("put", "/api/v1/tags/1", {"name": "xx"}),
                              ("delete", "/api/v1/tags/1", None), ("post", "/api/v1/tags/1/merge", {"into": 2})]:
        send = {"json": body} if body else {}
        assert getattr(client, method)(url, headers=mama, **send).status_code == 403, url
        assert getattr(client, method)(url, **send).status_code == 401, url


def test_topics_are_added_renamed_recoloured_and_removed(client):
    made = client.post("/api/v1/topics", json={"name": "Animals"}, headers=ADMIN)
    assert made.status_code == 201 and made.json()["colour"] == "tag-1" and made.json()["position"] == 9
    assert client.post("/api/v1/topics", json={"name": "animals"}, headers=ADMIN).status_code == 422  # a duplicate, any case
    assert client.post("/api/v1/topics", json={"name": "Odd", "colour": "red"}, headers=ADMIN).status_code == 422
    topic = made.json()["id"]
    changed = client.put(f"/api/v1/topics/{topic}", json={"name": "Pets", "colour": "tag-4"}, headers=ADMIN).json()
    assert (changed["name"], changed["colour"], changed["position"]) == ("Pets", "tag-4", 9)
    assert client.put(f"/api/v1/topics/{topic}", json={"name": "Weather"}, headers=ADMIN).status_code == 422
    assert client.put(f"/api/v1/topics/{topic}", json={}, headers=ADMIN).status_code == 422
    assert client.delete(f"/api/v1/topics/{topic}", headers=ADMIN).json() == {"removed": topic}
    assert client.put("/api/v1/topics/9999", json={"name": "X"}, headers=ADMIN).status_code == 404


def test_a_topic_with_tags_is_not_removed(client):
    weather = next(t for t in client.get("/api/v1/topics", headers=ADMIN).json()["topics"] if t["name"] == "Weather")
    refused = client.delete(f"/api/v1/topics/{weather['id']}", headers=ADMIN)
    assert refused.status_code == 409 and refused.json()["detail"]["tags"] == len(weather["tags"])


def test_a_tag_is_added_with_a_valid_unused_name_in_a_real_topic(client):
    seasons = client.get("/api/v1/topics", headers=ADMIN).json()["topics"][0]["id"]
    made = client.post("/api/v1/tags", json={"name": "winter-sun", "topic_id": seasons}, headers=ADMIN)
    assert made.status_code == 201 and made.json()["pictures"] == 0
    for body, status in [({"name": "winter-sun", "topic_id": seasons}, 422), ({"name": "Bad Name", "topic_id": seasons}, 422),
                         ({"name": "x" * 31, "topic_id": seasons}, 422), ({"name": "okay", "topic_id": 9999}, 404)]:
        assert client.post("/api/v1/tags", json=body, headers=ADMIN).status_code == status, body


def test_a_rename_follows_cards_plans_and_holds_in_one_step(client):
    client.post("/api/v1/displays", json={**WEB, "plan": "main"}, headers=ADMIN)
    with closing(store.connect()) as db, db:
        db.execute("UPDATE tvs SET hold = ?, hold_until = ?", (json.dumps({"inline": {"template": "art", "blocks": None, "word": "sun"}}), "2999-01-01T00:00:00+00:00"))
    before = stored("SELECT edited_at FROM vault_cards WHERE card_id = 'c'")
    done = client.put(f"/api/v1/tags/{tag_id(client, 'sun')}", json={"name": "sunshine"}, headers=ADMIN)
    assert done.status_code == 200 and done.json()["name"] == "sunshine" and done.json()["pictures"] == 2 and done.json()["plans"] == 1
    assert words_of("a") == (["rain", "sunshine"], []) and words_of("b") == (["sunshine"], ["rain"]) and words_of("r") == (["sunshine"], [])
    assert stored("SELECT edited_at FROM vault_cards WHERE card_id = 'c'") == before  # an untouched card stays the folder's
    assert stored("SELECT edited_at IS NOT NULL FROM vault_cards WHERE card_id = 'a'") == [(1,)]
    assert {s["word"] for s in json.loads(stored("SELECT body FROM playlists")[0][0])["screens"].values() if s.get("word")} == {"sunshine"}
    assert json.loads(stored("SELECT hold FROM tvs")[0][0])["inline"]["word"] == "sunshine"
    assert "sun" not in {t["name"] for topic in client.get("/api/v1/topics", headers=ADMIN).json()["topics"] for t in topic["tags"]}


def test_a_rename_to_a_taken_or_bad_name_is_422_and_writes_nothing(client):
    sun = tag_id(client, "sun")
    for name in ("rain", "Bad", "x" * 31, ""):
        assert client.put(f"/api/v1/tags/{sun}", json={"name": name}, headers=ADMIN).status_code == 422, name
    assert words_of("a") == (["rain", "sun"], [])
    assert client.put("/api/v1/tags/9999", json={"name": "zzz"}, headers=ADMIN).status_code == 404
    moved = client.put(f"/api/v1/tags/{sun}", json={"topic_id": client.get("/api/v1/topics", headers=ADMIN).json()["topics"][5]["id"]}, headers=ADMIN)
    assert moved.status_code == 200 and moved.json()["name"] == "sun"


def test_a_merge_dedupes_cards_and_moves_plans(client):
    done = client.post(f"/api/v1/tags/{tag_id(client, 'sun')}/merge", json={"into": tag_id(client, "rain")}, headers=ADMIN)
    assert done.status_code == 200 and done.json()["into"]["name"] == "rain" and done.json()["into"]["plans"] == 1
    assert words_of("a") == (["rain"], []) and words_of("b") == (["rain"], []) and words_of("r") == (["rain"], [])
    assert {s["word"] for s in json.loads(stored("SELECT body FROM playlists")[0][0])["screens"].values() if s.get("word")} == {"rain"}
    assert "sun" not in {t["name"] for topic in client.get("/api/v1/topics", headers=ADMIN).json()["topics"] for t in topic["tags"]}
    rain = tag_id(client, "rain")
    assert client.post(f"/api/v1/tags/{rain}/merge", json={"into": rain}, headers=ADMIN).status_code == 422
    assert client.post(f"/api/v1/tags/{rain}/merge", json={"into": 9999}, headers=ADMIN).status_code == 404


def test_a_remove_asks_first_with_the_counts_then_removes_from_cards(client):
    snow = tag_id(client, "snow")
    asked = client.delete(f"/api/v1/tags/{snow}", headers=ADMIN)
    assert asked.json() == {"removed": False, "pictures": 1, "plans": 0, "holds": 0}
    assert tag_id(client, "snow") == snow
    # card c has only this tag: refused with the counts, nothing written
    refused = client.delete(f"/api/v1/tags/{snow}?confirm=true", headers=ADMIN)
    assert refused.status_code == 409 and "no tag" in refused.json()["detail"]["message"] and words_of("c") == (["snow"], [])
    rain = tag_id(client, "rain")  # a (words) and b (also) carry it; a keeps sun
    assert client.delete(f"/api/v1/tags/{rain}?confirm=true", headers=ADMIN).json() == {"removed": True, "pictures": 2, "plans": 0}
    assert words_of("a") == (["sun"], []) and words_of("b") == (["sun"], [])


def test_a_tag_a_plan_uses_is_not_removed_but_an_unused_one_goes_without_asking(client):
    refused = client.delete(f"/api/v1/tags/{tag_id(client, 'sun')}?confirm=true", headers=ADMIN)
    assert refused.status_code == 409 and refused.json()["detail"]["plans"] == 1 and "merge" in refused.json()["detail"]["message"]
    assert words_of("a") == (["rain", "sun"], [])
    unused = client.post("/api/v1/tags", json={"name": "fresh", "topic_id": 1}, headers=ADMIN).json()["id"]
    assert client.delete(f"/api/v1/tags/{unused}", headers=ADMIN).json()["removed"] is True
