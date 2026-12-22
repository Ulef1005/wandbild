"""The vault's pictures and tag counts over the API (#20 slice 2). Every card is invented."""
import pytest
from fastapi.testclient import TestClient

from wandbild import store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


def card(card_id, words, also=(), family="ok", kind=None):
    found = {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": list(also), "family": family,
             "places": "w", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False, "w": 8, "h": 6}
    if kind:
        found["kind"] = kind
    return found


@pytest.fixture
def client():
    store.migrate()
    store.save_vault_cards([(card_id, body, "0" * 64, "2026-12-14T00:00:00+01:00", "2026-12-14" if card_id == "r" else None)
                            for card_id, body in [("a", card("a", ["rain"], kind="poster")), ("b", card("b", ["rain", "snow"], kind="photo")),
                                                  ("c", card("c", ["snow"], ["rain"], family="ask")), ("r", card("r", ["rain"]))]])
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def family_headers(client):
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    return {"Authorization": f"Bearer {made['token']}"}


def ids(response):
    return [row["card_id"] for row in response.json()["pictures"]]


def test_the_list_filters_and_a_bad_kind_is_422(client):
    assert ids(client.get("/api/v1/pictures", headers=ADMIN)) == ["a", "b", "c"]
    assert ids(client.get("/api/v1/pictures?tag=rain", headers=ADMIN)) == ["a", "b", "c"]
    assert ids(client.get("/api/v1/pictures?tag=rain&kind=photo", headers=ADMIN)) == ["b"]
    assert ids(client.get("/api/v1/pictures?review=true", headers=ADMIN)) == ["c"]
    assert client.get("/api/v1/pictures?kind=sculpture", headers=ADMIN).status_code == 422
    assert client.get("/api/v1/pictures").status_code == 401


def test_an_empty_filter_is_no_filter(client):
    assert ids(client.get("/api/v1/pictures?tag=&kind=", headers=ADMIN)) == ["a", "b", "c"]


def test_a_null_on_a_list_or_family_changes_nothing_and_many_tags_are_refused(client):
    done = client.patch("/api/v1/pictures", json={"ids": ["a"], "add_tags": None, "remove_tags": None, "family": None, "kind": "drawing"}, headers=ADMIN)
    assert done.status_code == 200 and done.json() == {"changed": ["a"]}
    assert client.patch("/api/v1/pictures", json={"ids": ["a"], "add_tags": ["x"] * 201}, headers=ADMIN).status_code == 422
    assert client.patch("/api/v1/pictures", json={"ids": ["a"], "add_tags": ["x" * 31]}, headers=ADMIN).status_code == 422
    long = client.patch("/api/v1/pictures", json={"ids": ["a"], "add_tags": [f"t{n}" for n in range(30)]}, headers=ADMIN)
    assert long.status_code == 422 and long.json()["detail"].endswith("and more")


def test_the_counts_name_every_tag_with_few(client):
    found = {row["tag"]: row for row in client.get("/api/v1/tags/counts", headers=ADMIN).json()["tags"]}
    assert found["rain"]["count"] == 3 and found["rain"]["few"] is True and found["snow"]["count"] == 2
    assert client.get("/api/v1/tags/counts").status_code == 401


def test_main_counts_only_the_pictures_that_carry_the_tag_as_a_main_tag(client):
    """#365: `count` and `few` keep their meaning; `main` is what a rule can pick by. 10 pictures, 2 of them main."""
    when = "2026-12-14T00:00:00+01:00"
    store.save_vault_cards([(f"m{n}", card(f"m{n}", ["sea"]) if n < 2 else card(f"m{n}", ["rain"], ["sea"]), "0" * 64, when, None)
                            for n in range(10)])
    found = {row["tag"]: row for row in client.get("/api/v1/tags/counts", headers=ADMIN).json()["tags"]}
    assert found["sea"]["count"] == 10 and found["sea"]["main"] == 2 and found["sea"]["few"] is False
    assert found["rain"]["main"] == 2 + 8 and found["rain"]["count"] == 3 + 8  # a and b and eight new; c has it as an other tag
    listed = {tag["name"]: tag for topic in client.get("/api/v1/topics", headers=ADMIN).json()["topics"] for tag in topic["tags"]}
    assert listed["sea"]["pictures"] == 10 and listed["sea"]["main"] == 2


def test_family_reads_but_cannot_change(client):
    family = family_headers(client)
    assert client.get("/api/v1/pictures", headers=family).status_code == 200
    assert client.get("/api/v1/tags/counts", headers=family).status_code == 200
    assert client.patch("/api/v1/pictures", json={"ids": ["a"], "kind": "photo"}, headers=family).status_code == 403
    assert client.patch("/api/v1/pictures", json={"ids": ["a"], "kind": "photo"}).status_code == 401


def test_patch_changes_all_or_nothing_and_says_what_changed(client):
    done = client.patch("/api/v1/pictures", json={"ids": ["a", "b"], "add_tags": ["sun"], "family": "no", "kind": "artwork"}, headers=ADMIN)
    assert done.status_code == 200 and done.json() == {"changed": ["a", "b"]}
    after = {row["card_id"]: row for row in client.get("/api/v1/pictures?tag=sun", headers=ADMIN).json()["pictures"]}
    assert set(after) == {"a", "b"} and after["a"]["kind"] == "artwork" and after["a"]["family"] == "no"
    assert client.patch("/api/v1/pictures", json={"ids": ["a"], "kind": "artwork", "family": "no"}, headers=ADMIN).json() == {"changed": []}
    cleared = client.patch("/api/v1/pictures", json={"ids": ["a"], "kind": None}, headers=ADMIN)
    assert cleared.json() == {"changed": ["a"]} and client.get("/api/v1/pictures?tag=rain&kind=artwork", headers=ADMIN).json()["pictures"][0]["card_id"] == "b"


@pytest.mark.parametrize("body, status", [
    ({"ids": ["a", "zzz"], "kind": "photo"}, 404), ({"ids": ["r"], "kind": "photo"}, 404),
    ({"ids": ["a"], "add_tags": ["nonsense"]}, 422), ({"ids": ["a"], "kind": "sculpture"}, 422), ({"ids": ["a"], "family": "retired"}, 422),
    ({"ids": ["a"], "remove_tags": ["rain"]}, 422), ({"ids": ["a"]}, 422), ({"ids": [], "kind": "photo"}, 422),
    ({"ids": ["a"], "colour": "red"}, 422), ({"kind": "photo"}, 422), ({"ids": ["a"], "add_tags": "sun"}, 422),
])
def test_patch_refuses_what_it_cannot_do_and_writes_nothing(client, body, status):
    assert client.patch("/api/v1/pictures", json=body, headers=ADMIN).status_code == status
    after = client.get("/api/v1/pictures", headers=ADMIN).json()["pictures"]
    assert [row["kind"] for row in after] == ["poster", "photo", None] and after[0]["words"] == ["rain"]
