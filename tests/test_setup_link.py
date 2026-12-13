"""The one-time setup link (#5 slice 1)."""
import json
import logging
import os
import re
import stat
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from wandbild import callers, setuplink, store
from wandbild.app import app

APP_URL = "https://wandbild.example.com"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APP_URL", APP_URL)
    store.migrate()
    with TestClient(app) as test:
        yield test


def link(capsys, *args):
    assert callers.main(["link", *args]) == 0
    return capsys.readouterr().out.strip()


def secret_of(line):
    return re.fullmatch(re.escape(APP_URL) + r"/#setup=([\w-]{40,})", line).group(1)


def test_link_prints_one_setup_line_and_keeps_only_a_hash_in_a_0600_file(client, capsys):
    line = link(capsys)
    secret = secret_of(line)
    files = list(store.state_dir().glob("setup-*"))
    assert len(files) == 1 and files[0].name == f"setup-{callers.hash_token(secret)}.json"
    assert stat.S_IMODE(files[0].stat().st_mode) == 0o600
    body = json.loads(files[0].read_text())
    assert body["name"] == "admin" and secret not in files[0].read_text() and set(body) == {"name", "expires_at"}
    assert len(line.splitlines()) == 1


def test_link_without_app_url_exits_nonzero_and_names_the_variable(client, capsys, monkeypatch):
    monkeypatch.delenv("APP_URL")
    assert callers.main(["link"]) == 1
    assert "APP_URL" in capsys.readouterr().err and not list(store.state_dir().glob("setup-*"))


def test_a_second_link_removes_the_first(client, capsys):
    first, second = secret_of(link(capsys)), secret_of(link(capsys))
    names = [path.name for path in store.state_dir().glob("setup-*")]
    assert names == [f"setup-{callers.hash_token(second)}.json"]
    assert client.post("/api/v1/setup-link", json={"secret": first}).status_code == 410


def test_redeeming_makes_an_admin_once_with_no_store_and_me_answers_admin(client, capsys):
    secret = secret_of(link(capsys))
    answer = client.post("/api/v1/setup-link", json={"secret": secret})
    body = answer.json()
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert (body["name"], body["role"]) == ("admin", "admin") and body["token"]
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["role"] == "admin"
    again = client.post("/api/v1/setup-link", json={"secret": secret})
    assert again.status_code == 410 and setuplink.COMMAND in again.json()["detail"]


def test_a_taken_name_gets_a_number(client, capsys):
    callers.add("admin", "admin")
    first = client.post("/api/v1/setup-link", json={"secret": secret_of(link(capsys))}).json()
    second = client.post("/api/v1/setup-link", json={"secret": secret_of(link(capsys))}).json()
    assert (first["name"], second["name"]) == ("admin-2", "admin-3")


def test_an_expired_link_is_410_and_unknown_and_wrong_secrets_leave_the_real_link_usable(client, capsys, monkeypatch):
    secret = secret_of(link(capsys))
    for wrong in ("x" * 43, "short", "../" * 20):
        assert client.post("/api/v1/setup-link", json={"secret": wrong}).status_code == 410
    later = callers.now() + timedelta(minutes=16)
    monkeypatch.setattr(callers, "now", lambda: later)
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 410
    assert not list(store.state_dir().glob("setup-*"))  # the claim removed the file either way


def test_a_wrong_secret_does_not_burn_the_real_link(client, capsys):
    secret = secret_of(link(capsys))
    assert client.post("/api/v1/setup-link", json={"secret": "n" * 43}).status_code == 410
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 200


def test_two_posts_behind_a_barrier_make_one_admin(client, capsys):
    secret = secret_of(link(capsys))
    barrier, answers = threading.Barrier(2), []

    def post():
        barrier.wait()
        answers.append(client.post("/api/v1/setup-link", json={"secret": secret}).status_code)
    threads = [threading.Thread(target=post) for _ in range(2)]
    [thread.start() for thread in threads]
    [thread.join(10) for thread in threads]
    assert sorted(answers) == [200, 410] and [row["name"] for row in callers.listing()] == ["admin"]


def test_get_is_405_and_a_bad_body_is_422_without_echoing_it(client):
    assert client.get("/api/v1/setup-link").status_code == 405
    for body in ({"secret": 5}, {}, [1], "text"):
        answer = client.post("/api/v1/setup-link", json=body)
        assert answer.status_code == 422 and "secret" in answer.json()["detail"]
    raw = client.post("/api/v1/setup-link", content=b"not json{", headers={"Content-Type": "application/json"})
    assert raw.status_code == 422


def test_neither_secret_nor_token_reaches_the_log_or_output(client, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    secret = secret_of(link(capsys))
    capsys.readouterr()
    client.post("/api/v1/setup-link", json={"secret": ["x" + secret]})
    token = client.post("/api/v1/setup-link", json={"secret": secret}).json()["token"]
    client.post("/api/v1/setup-link", json={"secret": secret})
    logged = caplog.text + capsys.readouterr().out + capsys.readouterr().err
    assert secret not in logged and token not in logged
    assert "POST /api/v1/setup-link -> 200 by 'admin'" in caplog.text


def test_a_peer_outside_the_home_network_is_403_and_one_inside_is_not(monkeypatch):
    monkeypatch.setenv("APP_URL", APP_URL)
    monkeypatch.setenv("APP_HOME_ONLY", "1")
    store.migrate()
    for peer, expected in (("8.8.8.8", 403), ("192.168.1.5", 410)):
        with TestClient(app, client=(peer, 50000)) as test:
            assert test.post("/api/v1/setup-link", json={"secret": "a" * 43}).status_code == expected


def test_a_lone_surrogate_a_naive_expiry_and_a_huge_body_never_make_a_500(client, capsys):
    surrogate = b'{"secret": "' + b"\\ud800" * 30 + b'"}'  # valid JSON text, a string Python cannot encode
    assert client.post("/api/v1/setup-link", content=surrogate).status_code == 410
    secret = secret_of(link(capsys))
    path = next(store.state_dir().glob("setup-*.json"))
    path.write_text(json.dumps({"name": "admin", "expires_at": "2026-12-13T08:00:00"}))
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 410
    assert client.post("/api/v1/setup-link", content=b"x" * 5000).status_code == 413
    assert client.post("/api/v1/setup-link", json={"secret": "a" * 43, "extra": 1}).status_code == 422
    assert client.post("/api/v1/setup-link", json={"secret": "a" * 300}).status_code == 422


def test_a_failed_mint_keeps_the_old_link_and_leaves_no_part_file(client, capsys, monkeypatch):
    secret = secret_of(link(capsys))
    def broken(*args, **kwargs):
        raise OSError("disk full")
    with monkeypatch.context() as patch:
        patch.setattr(setuplink.json, "dump", broken)
        assert callers.main(["link"]) == 1  # the write fails: the old link must survive
    assert not list(store.state_dir().glob(".setup-*"))
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 200


def test_a_store_error_keeps_the_link_good_for_a_retry(client, capsys, monkeypatch):
    secret = secret_of(link(capsys))
    real = callers.add
    monkeypatch.setattr(callers, "add", lambda *a, **k: (_ for _ in ()).throw(__import__("sqlite3").OperationalError("locked")))
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 503
    monkeypatch.setattr(callers, "add", real)
    assert client.post("/api/v1/setup-link", json={"secret": secret}).status_code == 200


def test_link_does_not_create_a_database(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("APP_URL", APP_URL)
    monkeypatch.setenv("APP_DB", str(tmp_path / "none.db"))
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state2"))
    assert callers.main(["link"]) == 0
    assert not (tmp_path / "none.db").exists()
