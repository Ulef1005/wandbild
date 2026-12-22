"""Show it now (#353): `POST /api/v1/displays/{id}/show` with `card` holds one vault card in the art area of the slot's screen."""
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from wandbild import blocks, compose, engine, playlist, store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
WHEN = datetime(2026, 12, 9, 6, 10, tzinfo=playlist.TZ)     # Wednesday, the school-morning screen until 07:30
NIGHT = datetime(2026, 12, 9, 22, 30, tzinfo=playlist.TZ)    # an off slot
PICS = Path(__file__).resolve().parent.parent / "design" / "sources" / "blocks" / "pics"
SAMPLE = json.loads((Path(__file__).resolve().parent.parent / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())


def card(card_id, words, family="ok", **more):
    return {"id": card_id, "title": f"Invented {card_id}", "words": list(words), "also": [], "family": family, "places": "f",
            "focus": [0.5, 0.3], "trim": [0, 0, 0, 0], "file": "sun.jpg", "private": False, "w": 800, "h": 600, **more}


@pytest.fixture
def vault_folder(tmp_path, monkeypatch):
    folder = tmp_path / "vault"
    (folder / "pictures").mkdir(parents=True)
    shutil.copy(PICS / "sun.jpg", folder / "pictures" / "sun.jpg")
    monkeypatch.setenv("APP_VAULT", str(folder))
    return folder


@pytest.fixture
def client(vault_folder):
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    cards = [card(1, ["sun"]), card(2, ["sun"], "no", framing={"mode": "fit", "zoom": 1.2, "mat": 0.03, "mat_colour": "#f4efe6"}),
             card(3, ["sun"], private=True)]
    (vault_folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": cards}))
    vault.import_(vault_folder)
    with TestClient(app) as test:
        app.state.engine = None
        yield test
    app.state.engine = None


def machine(now=WHEN):
    app.state.engine = made = engine.Engine(lambda tv: None, lambda slot, tv: None, clock=lambda: now, lookup=lambda at=None: None)
    return made


def display(client):
    return client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080", "plan": "main"}, headers=ADMIN).json()["id"]


def show(client, tv, body, headers=ADMIN):
    return client.post(f"/api/v1/displays/{tv}/show", json=body, headers=headers)


def stored(tv=1):
    return next(row for row in store.tvs() if row["id"] == tv)


def test_a_card_is_held_until_the_slot_ends_and_the_engine_is_woken(client):
    made = machine()
    tv = display(client)
    response = show(client, tv, {"card": "1"})
    assert response.status_code == 202 and response.json()["queued"] is True
    assert datetime.fromisoformat(response.json()["hold_until"]) == datetime.fromisoformat(playlist.showing(playlist.load_sample(), WHEN)["end"])
    assert json.loads(stored(tv)["hold"]) == {"card": "1"} and made._asked == {tv}


def test_the_hold_behaves_as_for_a_screen(client):
    machine()
    tv = display(client)
    assert datetime.fromisoformat(show(client, tv, {"card": "1", "hold": 90}).json()["hold_until"]) == WHEN + timedelta(minutes=90)
    assert show(client, tv, {"card": "1", "hold": 0}).status_code == 422
    assert show(client, tv, {"card": "1", "hold": "tonight"}).status_code == 202
    store.set_hold(tv, {"card": "1"}, datetime.now(playlist.TZ) + timedelta(hours=1))  # a hold running in real time
    assert client.get(f"/api/v1/displays/{tv}/now", headers=ADMIN).json()["hold"]["kind"] == "picture"


def test_a_private_or_not_ok_card_is_shown_like_any_other(client):
    machine()
    tv = display(client)
    assert show(client, tv, {"card": "3"}).status_code == 202 and show(client, tv, {"card": "2"}).status_code == 202


@pytest.mark.parametrize("body", [{"card": "1", "screen": "tomorrow"}, {"card": "1", "inline": {"template": "art", "word": "sun"}}, {}])
def test_a_card_with_a_screen_or_inline_and_nothing_at_all_is_422(client, body):
    machine()
    tv = display(client)
    assert show(client, tv, body).status_code == 422 and stored(tv)["hold"] is None


def test_an_unknown_or_retired_card_is_404(client):
    machine()
    tv = display(client)
    assert show(client, tv, {"card": "nope"}).status_code == 404
    assert client.delete("/api/v1/pictures/1", headers=ADMIN).status_code == 200
    assert show(client, tv, {"card": "1"}).status_code == 404 and stored(tv)["hold"] is None


def test_an_off_slot_no_plan_and_an_engine_that_is_off(client):
    tv = display(client)
    assert show(client, tv, {"card": "1"}).status_code == 503          # the engine is off
    machine(NIGHT)
    assert show(client, tv, {"card": "1"}).status_code == 409           # an off slot
    machine()
    bare = client.post("/api/v1/displays", json={"name": "Bad", "adapter": "web", "resolution": "1920x1080"}, headers=ADMIN).json()["id"]
    assert show(client, bare, {"card": "1"}).status_code == 409         # no plan


def test_family_is_refused(client):
    machine()
    tv = display(client)
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    assert show(client, tv, {"card": "1"}, {"Authorization": f"Bearer {made['token']}"}).status_code == 403


def test_the_slot_shows_the_card_in_the_template_of_its_own_screen():
    held = json.dumps({"card": "7"})
    tv = {"hold": held, "hold_until": (WHEN + timedelta(hours=1)).isoformat()}
    slot = playlist.showing(playlist.load_sample(), WHEN)
    shown, clear = playlist.effective(slot, tv, WHEN)
    assert clear is False and shown["card"] == "7" and shown["kind"] == "screen"
    assert shown["template"] == (slot.get("template") or "art") and shown["slot"] == slot["slot"]


def test_the_page_shows_that_card_framed_as_the_card_says(tmp_path, vault_folder):
    store.migrate()
    shutil.copy(PICS / "sun.jpg", vault_folder / "pictures" / "moon.jpg")
    (vault_folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [
        card(1, ["sun"]), card(2, ["sun"], file="moon.jpg", framing={"mode": "fit", "zoom": 1.2, "mat": 0.03, "mat_colour": "#f4efe6"})]}))
    vault.import_(vault_folder)
    made = compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", folder=vault_folder)
    day = WHEN.date()
    page = made.template_html({"art": "1"}, [], "sun", day, "hold", card="2")
    assert "Invented" not in page and "object-view-box" in page and "#f4efe6" in page.lower()
    plain = made.template_html({"art": "1"}, [], "sun", day, "hold")
    assert "#f4efe6" not in plain.lower()
    with pytest.raises(ValueError):
        made.template_html({"art": "1"}, [], "sun", day, "hold", card="nope")


def test_a_held_card_is_not_counted_as_shown(tmp_path, vault_folder):
    store.migrate()
    (vault_folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [card(1, ["sun"])]}))
    vault.import_(vault_folder)
    made = compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", folder=vault_folder)
    made.template_html({"art": "1"}, [], "sun", WHEN.date(), "hold", card="1")
    assert vault.shown_counts().get("1") is None


def test_a_slot_whose_screen_has_no_template_shows_the_card_on_the_art_only_template(tmp_path, vault_folder):
    store.migrate()
    (vault_folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [card(1, ["sun"])]}))
    vault.import_(vault_folder)
    slot = {**playlist.showing(playlist.load_sample(), WHEN), "template": None, "blocks": None, "word": None, "html": "x.html"}
    tv = {"hold": json.dumps({"card": "1"}), "hold_until": (WHEN + timedelta(hours=1)).isoformat()}
    shown, clear = playlist.effective(slot, tv, WHEN)
    assert clear is False and shown["template"] == "art" and shown["blocks"] is None and shown["word"] == ""
    made = compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", folder=vault_folder)
    page = made.template_page(shown["template"], shown["blocks"], shown["word"], shown["screen"], WHEN.date(), shown["card"])
    assert "sun.jpg" in page.read_text()
