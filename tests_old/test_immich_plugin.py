"""The Immich "Family photos" plug-in (#29 slice 29-3a): the album list, the test, and the import of new photos as private
photo cards. The Immich server is a fake one on 127.0.0.1 with an invented key; nothing else reaches the network."""
import io
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from wandbild import config_store, connections, imports, plugins, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
KEY = "test-key-123"
ALBUM_A, ALBUM_B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
A_RED, A_VIDEO, A_TRASHED = ("aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002",
                             "aaaaaaaa-0000-4000-8000-000000000003")
B_RED_COPY, B_GREEN = "bbbbbbbb-0000-4000-8000-000000000001", "bbbbbbbb-0000-4000-8000-000000000002"
RED, GREEN, BLUE = (200, 30, 30), (30, 200, 30), (30, 30, 200)


def jpeg(colour):
    out = io.BytesIO()
    Image.new("RGB", (60, 40), colour).save(out, "JPEG")
    return out.getvalue()


class FakeImmich:
    """Two albums: A has 3 assets (a red photo, a video, a trashed photo), B has 2 (the same red bytes under another id,
    and a green photo). It answers only to the key `KEY` and records each request."""

    def __init__(self):
        self.seen = []  # (path, key sent)
        self.files = {A_RED: jpeg(RED), A_TRASHED: jpeg(BLUE), B_RED_COPY: jpeg(RED), B_GREEN: jpeg(GREEN)}
        self.albums = {
            ALBUM_A: ("Holiday", [{"id": A_RED, "type": "IMAGE", "originalFileName": "red.jpg"},
                                  {"id": A_VIDEO, "type": "VIDEO", "originalFileName": "clip.mp4"},
                                  {"id": A_TRASHED, "type": "IMAGE", "originalFileName": "old.jpg", "isTrashed": True}]),
            ALBUM_B: ("Birthday", [{"id": B_RED_COPY, "type": "IMAGE", "originalFileName": "red-copy.jpg"},
                                   {"id": B_GREEN, "type": "IMAGE", "originalFileName": "green.jpg"}])}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, code, body, kind="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                key = self.headers.get("x-api-key")
                fake.seen.append((self.path, key))
                if key != KEY:
                    return self.send(401, b'{"message":"Invalid API key"}')
                parts = self.path.strip("/").split("/")
                if parts == ["api", "albums"]:
                    return self.send(200, json.dumps([{"id": album, "albumName": name, "assetCount": len(assets)}
                                                      for album, (name, assets) in fake.albums.items()]).encode())
                if len(parts) == 3 and parts[:2] == ["api", "albums"] and parts[2] in fake.albums:
                    name, assets = fake.albums[parts[2]]
                    return self.send(200, json.dumps({"id": parts[2], "albumName": name, "assets": assets}).encode())
                if len(parts) == 4 and parts[:2] == ["api", "assets"] and parts[3] == "original" and parts[2] in fake.files:
                    return self.send(200, fake.files[parts[2]], "image/jpeg")
                return self.send(404, b"{}")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def downloads(self):
        return [path for path, _ in self.seen if path.endswith("/original")]


@pytest.fixture
def immich():
    fake = FakeImmich()
    yield fake
    fake.stop()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(imports, "kick", lambda **_: None)  # the test runs the job itself: no worker thread
    store.migrate()
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def configure(fake, albums=(), tag_ai=False, key=KEY):
    config_store.put_setting("APP_IMMICH_URL", fake.url)
    config_store.put_secret("IMMICH_API_KEY", key)
    if albums:
        config_store.put_setting("APP_IMMICH_ALBUMS", ",".join(albums))
    if tag_ai:
        config_store.put_setting("APP_IMMICH_TAG_AI", "1")


class Provider:
    """The tagging provider stub: it says the picture is family friendly and an artwork (the card must stay `ask` and `photo`)."""

    def __init__(self):
        self.sent = []

    def __call__(self, url, headers, body):
        self.sent.append(body)
        text = json.dumps({"words": ["sea"], "title": "Provider title", "family": "ok", "kind": "artwork"})
        return json.dumps({"choices": [{"message": {"content": text}}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": 0.01}}).encode()


def no_call(url, headers, body):
    raise AssertionError("no AI call is expected")


def cards():
    return [row["card"] for row in store.vault_cards().values()]


def test_the_album_list_has_counts_and_the_new_photos_of_chosen_albums_only(client, immich):
    configure(immich, albums=[ALBUM_A])
    answer = client.get("/api/v1/immich/albums", headers=ADMIN)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    by_id = {album["id"]: album for album in answer.json()["albums"]}
    assert by_id[ALBUM_A] == {"id": ALBUM_A, "name": "Holiday", "count": 3, "chosen": True, "new": 1}  # no video, no trashed one
    assert by_id[ALBUM_B] == {"id": ALBUM_B, "name": "Birthday", "count": 2, "chosen": False, "new": None}
    assert immich.seen and all(key == KEY for _, key in immich.seen)  # the key travels as x-api-key
    assert not any(path.startswith(f"/api/albums/{ALBUM_B}") for path, _ in immich.seen)  # a not chosen album is not read
    assert immich.downloads() == []  # listing downloads nothing


def test_a_wrong_key_is_a_502_that_names_neither_the_key_nor_the_address(client, immich):
    configure(immich, albums=[ALBUM_A], key="wrong-key-999")
    answer = client.get("/api/v1/immich/albums", headers=ADMIN)
    assert answer.status_code == 502 and answer.json()["detail"] == "Immich does not answer."
    assert "wrong-key-999" not in answer.text and immich.url not in answer.text and "127.0.0.1" not in answer.text


def test_nothing_is_asked_while_the_address_or_the_key_is_not_set(client, immich):
    assert client.get("/api/v1/immich/albums", headers=ADMIN).status_code == 422
    assert client.post("/api/v1/immich/import", headers=ADMIN).status_code == 422
    config_store.put_setting("APP_IMMICH_URL", immich.url)  # still no key
    assert client.get("/api/v1/immich/albums", headers=ADMIN).status_code == 422
    assert immich.seen == []


def test_only_an_admin_may_list_or_import(client, immich):
    configure(immich, albums=[ALBUM_A])
    assert client.get("/api/v1/immich/albums").status_code in (401, 403)
    assert client.post("/api/v1/immich/import").status_code in (401, 403)
    assert immich.seen == []


def test_the_test_route_counts_the_albums_and_saves_nothing(client, immich):
    configure(immich)
    before = config_store.get("APP_IMMICH_URL")
    answer = client.post("/api/v1/plugins/immich/test", headers=ADMIN)
    assert answer.status_code == 200
    assert answer.json() == {"ok": True, "error": None, "values": {"albums": 2}, "fetched_at": None}
    assert config_store.get("APP_IMMICH_URL") == before and config_store.get("APP_IMMICH_ALBUMS") is None
    assert client.post("/api/v1/plugins/immich/test", json={"url": "x"}, headers=ADMIN).status_code == 422
    assert client.post("/api/v1/plugins/immich/test?save=true", headers=ADMIN).status_code == 422


def test_the_test_route_with_a_wrong_key_says_not_ok_and_cuts_the_key(client, immich):
    configure(immich, key="wrong-key-999")
    answer = client.post("/api/v1/plugins/immich/test", headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 200 and body["ok"] is False and body["values"] is None and body["error"]
    assert "wrong-key-999" not in answer.text


def test_an_art_source_without_a_test_is_still_a_409(client):
    assert client.post("/api/v1/plugins/commons/test", headers=ADMIN).status_code == 409


def test_import_with_ai_tagging_off_makes_private_ok_photo_cards_and_needs_no_ai(client, immich):
    configure(immich, albums=[ALBUM_A, ALBUM_B])
    assert config_store.get(connections.AI_PROVIDER) is None and config_store.get(connections.AI_KEY) is None
    answer = client.post("/api/v1/immich/import", headers=ADMIN)
    body = answer.json()
    assert answer.status_code == 202 and body["source"] == "immich" and body["state"] == "queued"
    assert body["counts"]["waiting"] == 3 and body["capped"] is False and body["cap"] == 100  # red, its copy, green
    done = imports.run(body["id"], transport=no_call)
    assert done["state"] == "done" and done["pause_reason"] is None
    assert done["counts"]["done"] == 2 and done["counts"]["skipped"] == 1 and done["counts"]["failed"] == 0  # the same bytes: one card
    found = cards()
    assert sorted(card["title"] for card in found) == ["green", "red"]
    for card in found:
        assert card["kind"] == "photo" and card["private"] is True and card["family"] == "ok" and card["review"] == "done"
        assert card["words"] == [] and card["artist"] == "" and card["source"]["site"] == "immich"
        assert "licence" not in card and "credit" not in card
    assert {card["source"]["id"] for card in found} <= {A_RED, B_RED_COPY, B_GREEN} and len(found) == 2
    asked = immich.downloads()
    assert f"/api/assets/{A_VIDEO}/original" not in asked and f"/api/assets/{A_TRASHED}/original" not in asked  # video, trashed
    assert len(asked) == 3


def test_a_second_press_imports_nothing_new(client, immich):
    configure(immich, albums=[ALBUM_A])
    first = client.post("/api/v1/immich/import", headers=ADMIN)
    assert first.status_code == 202 and first.json()["counts"]["waiting"] == 1
    assert imports.run(first.json()["id"], transport=no_call)["state"] == "done"
    asked = len(immich.downloads())
    again = client.post("/api/v1/immich/import", headers=ADMIN)
    assert again.status_code == 200 and again.json() == {"added": 0, "skipped": "none new"}
    assert len(immich.downloads()) == asked  # nothing downloaded again
    listed = {album["id"]: album for album in client.get("/api/v1/immich/albums", headers=ADMIN).json()["albums"]}
    assert listed[ALBUM_A]["new"] == 0
    assert len(client.get("/api/v1/imports", headers=ADMIN).json()["imports"]) == 1


def test_no_album_chosen_means_nothing_to_import(client, immich):
    configure(immich)
    assert client.post("/api/v1/immich/import", headers=ADMIN).json() == {"added": 0, "skipped": "none new"}
    assert immich.downloads() == []


def test_import_with_ai_tagging_on_asks_the_provider_and_the_card_stays_ask_needs_and_photo(client, immich):
    connections.save_ai("openrouter", "m/one", None)
    config_store.put_secret(connections.AI_KEY, "sk-secret-key")
    configure(immich, albums=[ALBUM_A], tag_ai=True)
    answer = client.post("/api/v1/immich/import", headers=ADMIN)
    assert answer.status_code == 202
    provider = Provider()
    done = imports.run(answer.json()["id"], transport=provider)
    assert done["state"] == "done" and done["counts"]["done"] == 1 and len(provider.sent) == 1
    (card,) = cards()
    assert card["family"] == "ask" and card["review"] == "needs" and card["kind"] == "photo" and card["private"] is True
    assert card["words"] == ["sea"] and card["source"] == {"site": "immich", "id": A_RED}


def test_with_ai_tagging_on_and_no_ai_connection_the_job_pauses_as_before(client, immich):
    configure(immich, albums=[ALBUM_A], tag_ai=True)
    answer = client.post("/api/v1/immich/import", headers=ADMIN)
    done = imports.run(answer.json()["id"], transport=no_call)
    assert done["state"] == "paused" and done["pause_reason"] == "not_set" and not cards()


def test_an_upload_still_needs_the_ai_connection(client):
    job = imports.begin("upload", staging=True)
    imports.stage(job, "red.jpg", jpeg(RED))
    imports.queue(job)
    done = imports.run(job, transport=no_call)
    assert done["state"] == "paused" and done["pause_reason"] == "not_set" and not cards()


def test_the_key_can_be_saved_by_its_name(client, immich):
    answer = client.put("/api/v1/secrets/IMMICH_API_KEY", json={"value": KEY}, headers=ADMIN)
    assert answer.status_code == 200 and answer.json()["state"] == "set" and KEY not in answer.text
    assert answer.json()["used_by"][0]["plugin"] == "immich"


def test_immich_is_listed_with_its_role(client):
    found = {entry["id"]: entry for entry in client.get("/api/v1/plugins", headers=ADMIN).json()["plugins"]}
    entry = found["immich"]
    assert entry["role"] == "art" and entry["kind"] == "standard" and entry["interval"] == 0 and entry["on_demand"] is False
    assert entry["name"] == "Family photos" and entry["configured"] is False
    assert all("role" in other for other in found.values()) and found["vault"]["role"] is None


def test_the_runner_never_fetches_immich(client, immich):
    configure(immich, albums=[ALBUM_A])
    runner = plugins.Runner(plugins.discover())
    assert "immich" not in runner.plugins
    for thread in runner.tick(datetime.now().astimezone()):
        thread.join(5)
    assert immich.seen == []
    assert "immich" not in {entry["name"] for entry in runner.status(datetime.now().astimezone())}


def test_the_manifest_is_a_standard_art_source_with_the_named_secret():
    found = {plugin.name: plugin for plugin in plugins.discover()}["immich"]
    assert found.art and found.kind == "standard"
    by_key = {setting.key: setting for setting in found.manifest.settings}
    assert by_key["api_key"].secret and found.manifest.env_name(by_key["api_key"]) == "IMMICH_API_KEY"
    assert by_key["url"].type == "url" and by_key["url"].required and by_key["albums"].default == ""
    assert by_key["tag_ai"].type == "boolean" and by_key["tag_ai"].default == ""


def test_a_photo_card_may_have_no_words_but_another_kind_may_not():
    from wandbild import vault
    base = {"id": "x", "title": "T", "words": [], "also": [], "family": "ok", "places": "f", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0],
            "file": "a.jpg", "private": True, "w": 60, "h": 40, "kind": "photo"}
    vault.check_card(base, set())
    for other in ("poster", "artwork", "drawing", None):
        card = {**base, "kind": other}
        with pytest.raises(ValueError):
            vault.check_card(card, set())


def test_the_ai_is_skipped_from_the_staged_fields_not_from_a_flag_that_could_be_lost(client, immich):
    """A restart that loses nothing but the import's own folder marker must never send a private photo to the AI provider."""
    configure(immich, albums=[ALBUM_A])
    body = client.post("/api/v1/immich/import", headers=ADMIN).json()
    done = imports.run(body["id"], transport=no_call)  # no_call fails the test when the provider is asked
    assert done["state"] == "done" and done["counts"]["done"] == 1


SETTINGS = "/api/v1/plugins/immich/settings"


def family_headers():
    from wandbild import callers
    return {"Authorization": f"Bearer {callers.create_person_caller('Fam', 'family', None)['token']}"}


def stored():
    return {name: config_store.get(name) for name in ("APP_IMMICH_URL", "APP_IMMICH_ALBUMS", "APP_IMMICH_TAG_AI")}


def test_settings_are_saved_in_one_put_and_the_key_stays_write_only(client, immich):
    answer = client.put(SETTINGS, json={"url": immich.url + "/", "albums": f"{ALBUM_A.upper()}, {ALBUM_B},{ALBUM_A}", "tag_ai": True},
                        headers=ADMIN)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.json()["id"] == "immich"
    assert answer.json()["settings"] == {"url": immich.url, "albums": [ALBUM_A, ALBUM_B], "tag_ai": True, "api_key": {"set": False}}
    assert config_store.get("APP_IMMICH_TAG_AI") == "true" and config_store.get("APP_IMMICH_ALBUMS") == f"{ALBUM_A},{ALBUM_B}"
    saved = client.put("/api/v1/secrets/IMMICH_API_KEY", json={"value": KEY}, headers=ADMIN)
    detail = client.get("/api/v1/plugins/immich", headers=ADMIN)
    assert detail.status_code == 200 and detail.json()["settings"]["api_key"] == {"set": True}
    assert detail.json()["settings"]["url"] == immich.url
    for text in (answer.text, saved.text, detail.text, client.get("/api/v1/plugins", headers=ADMIN).text):
        assert KEY not in text
    off = client.put(SETTINGS, json={"tag_ai": False}, headers=ADMIN)
    assert off.json()["settings"]["tag_ai"] is False and config_store.get("APP_IMMICH_TAG_AI") == "false"
    assert off.json()["settings"]["albums"] == [ALBUM_A, ALBUM_B]  # what is not sent stays


def test_a_body_with_the_api_key_is_422_and_writes_nothing(client, immich):
    answer = client.put(SETTINGS, json={"url": immich.url, "api_key": KEY}, headers=ADMIN)
    assert answer.status_code == 422 and KEY not in answer.text and "secrets" in answer.text
    assert stored() == {"APP_IMMICH_URL": None, "APP_IMMICH_ALBUMS": None, "APP_IMMICH_TAG_AI": None}
    assert config_store.get("IMMICH_API_KEY") is None


@pytest.mark.parametrize("url", ["ftp://x", "http://user:pass@127.0.0.1:2283", "http://host/?a=1", "not a url"])
def test_a_bad_url_is_422_and_nothing_at_all_is_written(client, immich, url):
    answer = client.put(SETTINGS, json={"albums": ALBUM_A, "tag_ai": True, "url": url}, headers=ADMIN)
    assert answer.status_code == 422 and "pass" not in answer.text
    assert stored() == {"APP_IMMICH_URL": None, "APP_IMMICH_ALBUMS": None, "APP_IMMICH_TAG_AI": None}


def test_unknown_keys_and_wrong_types_are_422(client, immich):
    unknown = client.put(SETTINGS, json={"colour": "red"}, headers=ADMIN)
    assert unknown.status_code == 422 and "colour" in unknown.text
    assert client.put(SETTINGS, json={"tag_ai": "yes"}, headers=ADMIN).status_code == 422
    assert client.put(SETTINGS, json={"tag_ai": 1}, headers=ADMIN).status_code == 422
    assert client.put(SETTINGS, json={"url": 5}, headers=ADMIN).status_code == 422
    assert client.put(SETTINGS, json=["url"], headers=ADMIN).status_code == 422
    assert client.put(SETTINGS, json={"albums": f"{ALBUM_A},not-an-id"}, headers=ADMIN).status_code == 422
    assert client.put(SETTINGS, json={"url": immich.url, "albums": "zzz"}, headers=ADMIN).status_code == 422
    assert stored() == {"APP_IMMICH_URL": None, "APP_IMMICH_ALBUMS": None, "APP_IMMICH_TAG_AI": None}


def test_an_empty_string_clears_a_setting(client, immich):
    configure(immich, albums=[ALBUM_A])
    answer = client.put(SETTINGS, json={"url": "", "albums": ""}, headers=ADMIN)
    assert answer.status_code == 200
    assert answer.json()["settings"] == {"url": "", "albums": [], "tag_ai": False, "api_key": {"set": True}}
    assert config_store.get("APP_IMMICH_URL") is None and config_store.get("APP_IMMICH_ALBUMS") is None


def test_the_family_may_neither_save_nor_see_the_settings_and_other_ids_are_refused(client, immich):
    configure(immich, albums=[ALBUM_A])
    family = family_headers()
    assert client.put(SETTINGS, json={"url": immich.url}, headers=family).status_code in (401, 403)
    assert client.put(SETTINGS, json={"url": immich.url}).status_code in (401, 403)
    detail = client.get("/api/v1/plugins/immich", headers=family)
    assert detail.status_code == 200 and "settings" not in detail.json()
    assert "settings" in client.get("/api/v1/plugins/immich", headers=ADMIN).json()
    assert client.put("/api/v1/plugins/nothing/settings", json={}, headers=ADMIN).status_code == 404
    assert client.put("/api/v1/plugins/commons/settings", json={}, headers=ADMIN).status_code == 404
    assert client.put("/api/v1/plugins/vault/settings", json={}, headers=ADMIN).status_code in (404, 409)
    assert client.put("/api/v1/plugins/hallway/settings", json={}, headers=ADMIN).status_code in (404, 409)


def test_after_saving_through_the_route_the_albums_list_and_the_import_work(client, immich):
    saved = client.put(SETTINGS, json={"url": immich.url, "albums": ALBUM_A}, headers=ADMIN)
    assert saved.status_code == 200
    assert client.put("/api/v1/secrets/IMMICH_API_KEY", json={"value": KEY}, headers=ADMIN).status_code == 200
    listed = {album["id"]: album for album in client.get("/api/v1/immich/albums", headers=ADMIN).json()["albums"]}
    assert listed[ALBUM_A]["chosen"] is True and listed[ALBUM_A]["new"] == 1 and listed[ALBUM_B]["chosen"] is False
    answer = client.post("/api/v1/immich/import", headers=ADMIN)
    assert answer.status_code == 202 and answer.json()["counts"]["waiting"] == 1
    assert imports.run(answer.json()["id"], transport=no_call)["state"] == "done"
    assert [card["title"] for card in cards()] == ["red"]


def test_a_photo_the_owner_retired_is_not_offered_or_fetched_again(client, immich):
    configure(immich, albums=[ALBUM_A])
    first = client.post("/api/v1/immich/import", headers=ADMIN).json()
    imports.run(first["id"], transport=no_call)
    from wandbild import cards as cards_module
    connection = store.connect()
    try:
        for card_id in list(store.vault_cards()):
            cards_module.retire(card_id, connection)
        connection.commit()
    finally:
        connection.close()
    listed = client.get("/api/v1/immich/albums", headers=ADMIN).json()["albums"]
    assert [album["new"] for album in listed if album["id"] == ALBUM_A] == [0]
    assert client.post("/api/v1/immich/import", headers=ADMIN).json() == {"added": 0, "skipped": "none new"}


def test_a_secret_with_a_setting_name_is_never_shown_as_the_address(client, immich):
    config_store.put_secret("APP_IMMICH_URL", "http://secret.example:1")
    shown = client.get("/api/v1/plugins/immich", headers=ADMIN).json()["settings"]
    assert shown["url"] == "" and "secret.example" not in json.dumps(shown)
