"""The art review routes (#19, slice 1): tabs with counts, Keep, Refuse, Bring back, who drew it."""
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from wandbild import store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


def card(card_id, review=None, family="ask", kind=None, **more):
    body = {"id": card_id, "title": f"Invented {card_id}", "words": ["rain"], "also": [], "family": family, "places": "w", "focus": [0.5, 0.5],
            "trim": [0, 0, 0, 0], "file": f"{card_id}.jpg", "private": False, "w": 8, "h": 6, **more}
    if review:
        body["review"] = review
    if kind:
        body["kind"] = kind
    return body


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    store.migrate()
    store.save_vault_cards([(i, body, "0" * 64, "2026-12-14T00:00:00+01:00", None) for i, body in
                            [("n1", card("n1", "needs")), ("n2", card("n2", "needs", kind="drawing")), ("d1", card("d1", family="ok")),
                             ("r1", card("r1", "refused", "no"))]])
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def review(client, tab=None, headers=ADMIN):
    return client.get("/api/v1/review" + (f"?tab={tab}" if tab else ""), headers=headers)


def decide(client, body, headers=ADMIN):
    return client.post("/api/v1/review/decisions", json=body, headers=headers)


def family_headers(client):
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    return {"Authorization": f"Bearer {made['token']}"}


def test_the_tabs_count_every_card_and_a_card_with_no_review_is_done(client):
    found = review(client).json()
    assert found["tab"] == "needs" and found["tabs"] == {"needs": 2, "done": 1, "refused": 1}
    assert [p["card_id"] for p in found["pictures"]] == ["n1", "n2"] and found["pictures"][0]["review"] == "needs"
    assert [p["card_id"] for p in review(client, "done").json()["pictures"]] == ["d1"]
    assert [p["card_id"] for p in review(client, "refused").json()["pictures"]] == ["r1"]
    assert review(client, "later").status_code == 422 and client.get("/api/v1/review").status_code == 401


def test_keep_gives_family_ok_unless_another_is_chosen(client):
    assert decide(client, {"ids": ["n1"], "decision": "keep"}).json() == {"changed": ["n1"]}
    assert decide(client, {"ids": ["n2"], "decision": "keep", "family": "ask"}).status_code == 200
    kept = {p["card_id"]: p["family"] for p in review(client, "done").json()["pictures"]}
    assert kept == {"d1": "ok", "n1": "ok", "n2": "ask"}
    assert review(client).json()["tabs"] == {"needs": 0, "done": 3, "refused": 1}


def test_refuse_keeps_the_card_with_family_no_and_it_can_be_brought_back(client):
    assert decide(client, {"ids": ["n1", "n2"], "decision": "refuse"}).json()["changed"] == ["n1", "n2"]
    assert [(p["card_id"], p["family"]) for p in review(client, "refused").json()["pictures"]] == [("n1", "no"), ("n2", "no"), ("r1", "no")]
    assert decide(client, {"ids": ["r1"], "decision": "bring_back"}).json() == {"changed": ["r1"]}
    assert [p["card_id"] for p in review(client).json()["pictures"]] == ["r1"]
    assert client.get("/api/v1/pictures/r1", headers=ADMIN).json()["picture"]["review"] == "needs"


def test_who_drew_it_is_a_person_and_an_unknown_person_is_422(client):
    me = client.post("/api/v1/people", json={"name": "Anton", "kind": "child"}, headers=ADMIN).json()
    assert decide(client, {"ids": ["n2"], "decision": "keep", "drawn_by": me["id"]}).status_code == 200
    assert review(client, "done").json()["pictures"][1]["drawn_by"] == me["id"]
    bad = decide(client, {"ids": ["n1"], "decision": "keep", "drawn_by": 9999})
    assert bad.status_code == 422 and review(client).json()["tabs"]["needs"] == 1  # nothing was written
    assert decide(client, {"ids": ["n2"], "decision": "keep", "drawn_by": None}).status_code == 200  # null clears it
    assert review(client, "done").json()["pictures"][1]["drawn_by"] is None


@pytest.mark.parametrize("body", [{"ids": ["n1"], "decision": "later"}, {"ids": ["n1"], "decision": "refuse", "family": "ok"},
                                  {"ids": ["n1"], "decision": "keep", "family": "maybe"}, {"ids": [], "decision": "keep"},
                                  {"ids": ["n1"], "decision": "keep", "extra": 1}, {"decision": "keep"}])
def test_a_bad_decision_is_422_and_writes_nothing(client, body):
    assert decide(client, body).status_code == 422
    assert review(client).json()["tabs"] == {"needs": 2, "done": 1, "refused": 1}


def test_an_unknown_card_is_404_and_the_others_are_left_alone(client):
    assert decide(client, {"ids": ["n1", "nope"], "decision": "keep"}).status_code == 404
    assert review(client).json()["tabs"]["needs"] == 2


def test_a_family_write_is_403_and_a_family_read_is_fine(client):
    headers = family_headers(client)
    assert decide(client, {"ids": ["n1"], "decision": "keep"}, headers).status_code == 403
    assert review(client, headers=headers).status_code == 200
    assert review(client).json()["tabs"]["needs"] == 2


def test_check_card_takes_review_and_drawn_by_and_nothing_else_odd():
    base = card("x")
    vault.check_card({**base, "review": "needs", "drawn_by": 3}, {"rain"})
    for extra in ({"review": "maybe"}, {"drawn_by": 0}, {"drawn_by": "a"}, {"drawn_by": True}):
        with pytest.raises(ValueError):
            vault.check_card({**base, **extra}, {"rain"})


def test_keep_on_a_card_that_already_reads_done_changes_nothing(client):
    assert decide(client, {"ids": ["d1"], "decision": "keep"}).json() == {"changed": []}


def test_a_huge_person_id_is_422_not_500(client):
    assert decide(client, {"ids": ["n1"], "decision": "keep", "drawn_by": 10**20}).status_code == 422
    assert decide(client, {"ids": ["n1"], "decision": "keep", "family": ""}).status_code == 422
