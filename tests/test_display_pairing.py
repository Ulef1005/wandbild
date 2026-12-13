"""Pairing a display from the app (#9 slice 4), with a fake display module."""
import threading
import types

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, displays, pairing, playlist, store, tv
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


class Fake:
    """A module with `pair`: it waits at step 2 until the test lets it go, and can fail."""

    def __init__(self):
        self.at_two, self.go, self.fail, self.calls = threading.Event(), threading.Event(), None, []

    def pair(self, row, on_step=None):
        self.calls.append(row["id"])
        on_step(1)
        on_step(2)
        self.at_two.set()
        assert self.go.wait(5)
        if self.fail:
            raise tv.TvError(self.fail)
        on_step(3)


@pytest.fixture
def world(monkeypatch):
    store.migrate()
    store.seed({"playlists": {"main": playlist.load_sample()}})
    pairing.reset()
    fake = Fake()
    known = dict(displays.known())
    fake.Adapter = known["web"].module.Adapter
    known["web"] = displays.Display(known["web"].manifest, fake)  # the web display, given a pairing
    monkeypatch.setattr(displays, "known", lambda: known)
    with TestClient(app) as client:
        shown = client.post("/api/v1/displays", json={"name": "Flur", "adapter": "web", "resolution": "1920x1080"},
                            headers=ADMIN).json()
        yield client, fake, shown
    fake.go.set()
    pairing.reset()


def test_post_returns_at_once_and_get_moves_through_the_steps(world):
    client, fake, shown = world
    assert client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()["state"] == "idle"
    started = client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
    assert started.status_code == 202 and started.headers["cache-control"] == "no-store"
    assert fake.at_two.wait(5)
    mid = client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()
    assert (mid["state"], mid["step"], mid["steps"]) == ("running", 2, 3)
    fake.go.set()
    run = pairing._runs[shown["id"]]
    run.thread.join(5)
    done = client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()
    assert (done["state"], done["step"], done["error"]) == ("done", 3, None)


def test_a_second_post_while_one_runs_is_409(world):
    client, fake, shown = world
    client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
    assert fake.at_two.wait(5)
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 409
    assert fake.calls == [shown["id"]]


def test_a_failed_pairing_reads_failed_with_the_modules_text_and_can_start_again(world):
    client, fake, shown = world
    fake.fail = "IP control: no Allow within 60 s"
    client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
    fake.go.set()
    pairing._runs[shown["id"]].thread.join(5)
    failed = client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()
    assert failed["state"] == "failed" and failed["error"] == "IP control: no Allow within 60 s"
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 202


def test_the_pairing_runs_under_the_displays_lock(world):
    client, fake, shown = world
    lock = tv.lock_for(f"web:{shown['id']}")  # the web adapter's own lock address
    lock.acquire()
    try:
        client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
        assert not fake.at_two.wait(0.3)  # an engine pass holds the lock: the pairing waits
        assert client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()["step"] == 0
    finally:
        lock.release()
    assert fake.at_two.wait(5)


def test_a_display_without_pair_is_422_unknown_and_retired_are_404(world, monkeypatch):
    client, fake, shown = world
    known = dict(displays.known())
    known["web"] = displays.Display(known["web"].manifest, types.SimpleNamespace())
    monkeypatch.setattr(displays, "known", lambda: known)
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 422
    assert client.post("/api/v1/displays/99/pair", headers=ADMIN).status_code == 404
    client.delete(f"/api/v1/displays/{shown['id']}", headers=ADMIN)
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 404
    assert client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 404


def test_only_an_admin_may_pair_or_read_it(world):
    client, fake, shown = world
    family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
    display = {"Authorization": f"Bearer {shown['token']}"}
    for headers, status in ((family, 403), (display, 403), (None, 401)):
        for call in (client.post, client.get):
            assert call(f"/api/v1/displays/{shown['id']}/pair", headers=headers).status_code == status
    assert fake.calls == []


def test_a_failed_thread_start_is_a_failed_run_not_a_stuck_one(world, monkeypatch):
    client, fake, shown = world

    class Refusing:
        def __init__(self, **_):
            pass

        def start(self):
            raise RuntimeError("can't start new thread")
    with monkeypatch.context() as patch:
        patch.setattr(pairing, "threading", types.SimpleNamespace(Thread=Refusing, Lock=threading.Lock))
        assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()["state"] == "failed"
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 202


def test_retiring_drops_a_finished_run(world):
    client, fake, shown = world
    fake.go.set()
    client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
    pairing._runs[shown["id"]].thread.join(5)
    client.delete(f"/api/v1/displays/{shown['id']}", headers=ADMIN)
    client.post(f"/api/v1/displays/{shown['id']}/restore", headers=ADMIN)
    assert client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()["state"] == "idle"


def test_an_adapter_that_cannot_be_built_refuses_the_pairing(world, monkeypatch):
    client, fake, shown = world
    monkeypatch.setattr(fake, "Adapter", lambda row: 1 / 0)
    assert client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).status_code == 503
    assert client.get(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN).json()["state"] == "idle"


def test_the_frame_module_tells_its_steps(monkeypatch, tmp_path):
    from wandbild.displays import frame_2022
    seen = []
    tvrow = {"id": 1, "name": "TV", "adapter": "frame-2022", "address": "192.168.1.2"}
    for name in ("ip", "token"):
        (tmp_path / f"{name}.token").write_text("x")
    monkeypatch.setattr(frame_2022, "_has_token", lambda path: True)  # both paired before: only the steps are told
    frame_2022.pair(tvrow, tmp_path, on_step=seen.append)
    assert seen == [1, 2, 3]


def test_an_adapter_session_waits_while_the_pairing_holds_the_lock(world):
    from wandbild.displays import web
    client, fake, shown = world
    client.post(f"/api/v1/displays/{shown['id']}/pair", headers=ADMIN)
    assert fake.at_two.wait(5)
    entered = threading.Event()

    def pass_():
        with web.Adapter({"id": shown["id"], "name": "Flur", "address": shown["address"]}).session():
            entered.set()
    thread = threading.Thread(target=pass_, daemon=True)
    thread.start()
    assert not entered.wait(0.3)  # the pairing holds the lock
    fake.go.set()
    assert entered.wait(5)
    thread.join(5)
