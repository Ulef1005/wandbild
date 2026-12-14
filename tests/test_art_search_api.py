"""The art-search routes (#300, slice 2 of #85): search an art source, import one picture as a card. The source is a fake one
here (the Commons plug-in has its own tests in test_commons.py); nothing reaches the network."""
import io
import json
import types
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from wandbild import artsearch, config_store, connections, imports, store
from wandbild.app import app
from wandbild.plugins import http

ADMIN = {"Authorization": "Bearer test-token"}


def jpeg(colour=(200, 30, 30)):
    out = io.BytesIO()
    Image.new("RGB", (60, 40), colour).save(out, "JPEG")
    return out.getvalue()


def entry(title="File:Wave.jpg", name="The Wave"):
    return {"id": title, "title": name, "author": "Hokusai", "credit": "Hokusai, Public domain, via Wikimedia Commons",
            "licence": {"code": "pd", "name": "Public domain", "url": ""},
            "source": {"site": "fake", "id": title, "url": "https://example.org/" + title}, "thumb": "https://example.org/t.jpg"}


class Fake:
    """An art source: `search` and `item` as a plug-in module gives them, with the calls it saw."""

    def __init__(self):
        self.calls, self.fail, self.colour = [], None, (200, 30, 30)
        self.module = types.SimpleNamespace(search=self.search, item=self.item)

    def values(self):
        return {}

    def search(self, settings, query):
        self.calls.append(("search", query))
        if self.fail:
            raise self.fail
        if not query.strip():
            raise ValueError("fake: nothing to search for")
        return [entry(), entry("File:Hill.jpg", "The Hill")]

    def item(self, settings, id):
        self.calls.append(("item", id))
        if self.fail:
            raise self.fail
        if id == "File:Bad.jpg":
            raise ValueError("fake: the licence cc-by is not one Wandbild imports")
        return {**entry(id.strip()), "bytes": jpeg(self.colour)}


@pytest.fixture
def source(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(artsearch, "_sources", lambda: {"fake": fake})
    return fake


@pytest.fixture
def client(tmp_path, monkeypatch, source):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(imports, "kick", lambda **_: None)  # the test runs the job itself: no worker thread, no provider call
    store.migrate()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def test_a_search_lists_the_results_and_marks_none_as_in_the_vault_at_first(client, source):
    answer = client.get("/api/v1/art-search?source=fake&q=wave", headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store" and body["source"] == "fake"
    assert [r["id"] for r in body["results"]] == ["File:Wave.jpg", "File:Hill.jpg"] and [r["vault"] for r in body["results"]] == [None, None]
    assert source.calls == [("search", "wave")]


class Provider:
    """The tagging provider: one answer with words, no title (the source's title must win)."""

    def __init__(self):
        self.sent = []

    def __call__(self, url, headers, body):
        self.sent.append(body)
        text = json.dumps({"words": ["sea"], "title": "Provider title", "artist": "Provider artist", "family": "ask", "kind": "artwork"})
        return json.dumps({"choices": [{"message": {"content": text}}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.01}}).encode()


@pytest.fixture
def ai_on():
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")


def send(client, id="File:Wave.jpg"):
    return client.post("/api/v1/art-search/import", json={"source": "fake", "id": id}, headers=ADMIN)


def test_an_import_queues_a_normal_job_and_its_card_keeps_the_credit_and_family_ask(client, source, ai_on):
    answer = send(client)
    body = answer.json()
    assert answer.status_code == 202 and answer.headers["cache-control"] == "no-store"
    assert body["source"] == "fake" and body["state"] == "queued" and body["counts"]["waiting"] == 1
    assert client.get(f"/api/v1/imports/{body['id']}", headers=ADMIN).json()["id"] == body["id"]
    provider = Provider()
    done = imports.run(body["id"], transport=provider)
    assert done["state"] == "done" and done["counts"]["done"] == 1 and len(provider.sent) == 1
    card = store.vault_cards()[done["items"][0]["card_id"]]["card"]
    assert card["title"] == "The Wave" and card["artist"] == "Hokusai" and card["family"] == "ask" and card["private"] is False
    assert card["source"] == {"site": "fake", "id": "File:Wave.jpg", "url": "https://example.org/File:Wave.jpg"}
    assert card["licence"]["code"] == "pd" and card["credit"].endswith("via Wikimedia Commons") and card["words"] == ["sea"]
    found = client.get("/api/v1/art-search?source=fake&q=wave", headers=ADMIN).json()["results"]
    assert [r["vault"] for r in found] == [done["items"][0]["card_id"], None]


def test_the_job_waits_with_the_pictures_card_fields_when_the_ai_is_not_set(client, source):
    body = send(client).json()
    done = imports.run(body["id"], transport=Provider())
    assert done["state"] == "paused" and done["pause_reason"] == "not_set" and not store.vault_cards()


def test_a_picture_the_vault_holds_by_its_source_is_not_downloaded_again(client, source, ai_on):
    imports.run(send(client).json()["id"], transport=Provider())
    card_id = next(iter(store.vault_cards()))
    source.calls.clear()
    again = send(client)
    assert again.status_code == 200 and again.json() == {"card_id": card_id, "added": False, "skipped": "duplicate"}
    assert source.calls == []


def test_the_same_bytes_under_another_id_end_as_a_skipped_item(client, source, ai_on):
    imports.run(send(client).json()["id"], transport=Provider())
    other = send(client, "File:Hill.jpg")
    assert other.status_code == 202
    done = imports.run(other.json()["id"], transport=Provider())
    assert done["counts"]["skipped"] == 1 and len(store.vault_cards()) == 1


def test_a_retired_card_does_not_count_as_in_the_vault(client, source, ai_on):
    imports.run(send(client).json()["id"], transport=Provider())
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE vault_cards SET retired_at = '2026-12-14T10:00:00+00:00'")
    assert client.get("/api/v1/art-search?source=fake&q=wave", headers=ADMIN).json()["results"][0]["vault"] is None


def test_a_refused_licence_is_a_422_with_the_sources_sentence_and_adds_nothing(client, source):
    answer = client.post("/api/v1/art-search/import", json={"source": "fake", "id": "File:Bad.jpg"}, headers=ADMIN)
    assert answer.status_code == 422 and answer.json()["detail"] == "the licence cc-by is not one Wandbild imports" and not client.get("/api/v1/imports", headers=ADMIN).json()["imports"]


def test_an_unknown_source_or_an_empty_search_is_a_422(client):
    assert client.get("/api/v1/art-search?source=nowhere&q=a", headers=ADMIN).status_code == 422
    assert client.post("/api/v1/art-search/import", json={"source": "nowhere", "id": "x"}, headers=ADMIN).status_code == 422
    assert client.get("/api/v1/art-search?source=fake&q=%20", headers=ADMIN).json()["detail"].startswith("Search for")
    assert client.get("/api/v1/art-search?source=fake", headers=ADMIN).status_code == 422
    assert client.post("/api/v1/art-search/import", json={"source": "fake", "id": "x", "more": 1}, headers=ADMIN).status_code == 422


def test_a_429_is_named_and_another_failure_says_the_source_cannot_be_reached(client, source):
    source.fail = http.RateLimited("fake: Commons asks us to wait")
    answer = client.get("/api/v1/art-search?source=fake&q=wave", headers=ADMIN)
    assert answer.status_code == 429 and answer.json()["detail"] == "Commons asks us to wait"
    source.fail = http.Offline("fake: no connection to https://example.org/secret?key=1")
    answer = client.post("/api/v1/art-search/import", json={"source": "fake", "id": "File:Wave.jpg"}, headers=ADMIN)
    assert answer.status_code == 502 and "secret" not in answer.text and "cannot be reached" in answer.json()["detail"]


def test_only_an_admin_may_search_or_import(client, source):
    assert client.get("/api/v1/art-search?source=fake&q=a").status_code in (401, 403)
    assert client.post("/api/v1/art-search/import", json={"source": "fake", "id": "x"}).status_code in (401, 403)
    assert source.calls == []


def test_a_search_goes_out_only_when_asked(client, source):
    client.get("/api/v1/me", headers=ADMIN)
    assert source.calls == []


def test_the_card_stays_family_ask_and_needs_review_even_when_the_tagger_says_ok(client, source):
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")

    class Sure(Provider):
        def __call__(self, url, headers, body):
            return super().__call__(url, headers, body).replace(b'ask', b'ok')

    done = imports.run(send(client).json()["id"], transport=Sure())
    row = store.vault_cards()[done["items"][0]["card_id"]]["card"]
    assert row["family"] == "ask" and row["review"] == "needs"


def test_another_spelling_of_a_held_id_is_not_downloaded_twice_and_a_zip_or_a_broken_item_is_refused(client, source, ai_on):
    first = imports.run(send(client).json()["id"], transport=Provider())
    card_id = first["items"][0]["card_id"]
    same = send(client, "File:Wave.jpg ")  # the source gives the id back as File:Wave.jpg
    assert same.status_code == 200 and same.json()["card_id"] == card_id
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("a.jpg", jpeg())
    original = source.item
    source.item = lambda settings, id: {**entry("File:Zip.jpg"), "bytes": out.getvalue()}
    source.module.item = source.item
    assert send(client, "File:Zip.jpg").status_code == 422
    source.item = lambda settings, id: {"title": "x"}
    source.module.item = source.item
    assert send(client, "File:Broken.jpg").json()["detail"] == "the source gave an incomplete picture"
    source.module.item = original
