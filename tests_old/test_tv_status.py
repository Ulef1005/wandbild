"""The TV status bar's API: read from the store only, never from a TV."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from wandbild import displays, playlist, store
from wandbild.app import app

AUTH = {"Authorization": "Bearer test-token"}
T0 = datetime(2026, 12, 14, 6, 0, tzinfo=playlist.TZ)


@pytest.fixture
def tv(monkeypatch):
    def never(*_args, **_kwargs):
        raise AssertionError("the status bar asked a TV")
    monkeypatch.setattr(displays, "factory", never)  # any adapter call fails the test
    monkeypatch.delenv("APP_ENGINE", raising=False)
    monkeypatch.delenv("APP_CHECK_INTERVAL", raising=False)  # stale after 3 minutes
    store.migrate()
    store.seed({"playlists": {"home": playlist.load_sample()},
                "tvs": [{"name": "living room", "address": "192.0.2.10", "model": "QE55LS03B",
                         "adapter": "frame-2022", "resolution": "3840x2160", "playlist": "home"}]})
    return store.tvs()[0]["id"]


def check(tv_id, minute, screen, result="ok", content_id=None, expected="school-morning"):
    store.log(tv_id=tv_id, at=T0 + timedelta(minutes=minute), slot="Early", slot_start=T0, day_type="School day",
              action="check", screen_expected=expected, tv_screen=screen, tv_content_id=content_id, result=result,
              tv_state={"off": "off", "tv": "tv", "unknown": "unknown"}.get(screen, "art") if screen else None)


def status(minute=10):
    with TestClient(app) as client:
        response = client.get("/api/v1/displays", params={"at": (T0 + timedelta(minutes=minute)).isoformat()}, headers=AUTH)
    assert response.status_code == 200
    return response.json()["displays"][0]


def picture(tmp_path, tv_id, content_id="MY_F0001", name="s2.jpg"):
    folder = store.state_dir() / "pictures"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"\xff\xd8jpeg")
    store.record_picture(tv_id, content_id, "school-morning", "Early", T0.isoformat(), "a" * 64,
                         str(folder / name), T0.isoformat())


def test_it_needs_the_token(tv):
    with TestClient(app) as client:
        assert client.get("/api/v1/displays").status_code == 401
        assert client.get(f"/api/v1/displays/{tv}/picture", params={"content_id": "MY_F0001"}).status_code == 401


def test_a_tv_never_checked_says_so(tv):
    assert status()["shown"] == "never" and status()["picture"] is None


def test_our_screen_shows_since_when_and_its_picture(tv, tmp_path):
    picture(tmp_path, tv)
    check(tv, 0, "art", content_id="SAM-1")
    for minute in (1, 2, 3):
        check(tv, minute, "school-morning", content_id="MY_F0001")
    bar = status(4)
    assert (bar["shown"], bar["since"], bar["mismatch"], bar["stale"]) == \
        ("school-morning", (T0 + timedelta(minutes=1)).isoformat(), False, False)
    assert bar["last_answer"] == (T0 + timedelta(minutes=3)).isoformat()
    with TestClient(app) as client:
        response = client.get(bar["picture"], headers=AUTH)
    assert response.status_code == 200 and response.content == b"\xff\xd8jpeg"


@pytest.mark.parametrize("screen, result", [("art", "ok"), ("off", "mismatch"), ("tv", "skipped"),
                                            (None, "failed"), ("unknown", "failed")])
def test_other_art_off_normal_tv_and_no_answer_have_no_picture(tv, tmp_path, screen, result):
    picture(tmp_path, tv)
    check(tv, 0, "school-morning", content_id="MY_F0001")
    check(tv, 1, screen, result=result, content_id="SAM-1" if screen == "art" else None)
    bar = status(2)
    assert bar["picture"] is None and bar["shown"] == (screen or "no-answer")
    if screen in (None, "unknown"):  # not answering, or a state not read: the last answer is the check before
        assert bar["last_answer"] == T0.isoformat()


def test_a_mismatch_is_flagged(tv):
    check(tv, 0, "art", result="mismatch", content_id="SAM-1")
    assert status(1)["mismatch"] is True


def test_an_old_check_is_stale_and_shows_no_picture(tv, tmp_path):
    picture(tmp_path, tv)
    check(tv, 0, "school-morning", content_id="MY_F0001")
    bar = status(30)  # no check for 30 minutes: the engine is not checking
    assert bar["stale"] is True and bar["picture"] is None and bar["shown"] == "school-morning"


def test_the_picture_route_serves_only_our_files_under_app_state(tv, tmp_path):
    outside = tmp_path / "elsewhere.jpg"
    outside.write_bytes(b"x")
    store.record_picture(tv, "MY_F0009", "school-morning", "Early", T0.isoformat(), "b" * 64, str(outside),
                         T0.isoformat())
    with TestClient(app) as client:
        for content_id in ("MY_F0009", "SAM-1"):
            assert client.get(f"/api/v1/displays/{tv}/picture", params={"content_id": content_id}, headers=AUTH).status_code == 404


def test_since_reaches_back_past_one_page(tv, monkeypatch):
    monkeypatch.setattr(store, "STATUS_PAGE", 3)
    check(tv, 0, "art", content_id="SAM-1")
    for minute in range(1, 9):
        check(tv, minute, "school-morning", content_id="MY_F0001")
    assert status(9)["since"] == (T0 + timedelta(minutes=1)).isoformat()


def test_an_unreadable_row_is_skipped(tv):
    check(tv, 0, "school-morning", content_id="MY_F0001")
    with closing(sqlite3.connect(store.database_path())) as connection, connection:
        connection.execute("""INSERT INTO log(at, tv_id, slot, slot_start, day_type, action, tv_screen, result)
                              VALUES ('not a time', ?, 'Early', ?, 'School day', 'check', 'art', 'ok')""",
                           (tv, T0.isoformat()))
    assert status(1)["shown"] == "school-morning"


def test_a_broken_playlist_body_does_not_hide_the_bar(tv):
    with closing(sqlite3.connect(store.database_path())) as connection, connection:
        connection.execute("UPDATE playlists SET body='not json'")
    assert status()["name"] == "living room"


def test_an_at_out_of_range_is_422(tv):
    with TestClient(app) as client:
        response = client.get("/api/v1/displays", params={"at": "9999-12-31T23:30:00+00:00"}, headers=AUTH)
    assert response.status_code == 422


def test_a_status_word_is_never_a_screen_id():
    body = playlist.load_sample()
    body["screens"]["tv"] = {**body["screens"]["school-morning"]}
    with pytest.raises(ValueError, match="word of the TV status"):
        store.check_playlist(body)


def test_the_read_back_is_bounded(tv, monkeypatch):
    monkeypatch.setattr(store, "STATUS_PAGE", 2)
    monkeypatch.setattr(store, "STATUS_LIMIT", 4)
    for minute in range(10):
        check(tv, minute, "unknown", result="failed")
    bar = status(10)
    assert bar["shown"] == "unknown" and bar["since"] == (T0 + timedelta(minutes=6)).isoformat()


@pytest.mark.parametrize("at", ["9999-12-31T23:30", "0001-01-01T00:00"])
def test_an_absurd_naive_at_is_422(tv, at):
    with TestClient(app) as client:
        assert client.get("/api/v1/displays", params={"at": at}, headers=AUTH).status_code == 422


def test_an_answer_older_than_the_read_back_is_no_answer(tv, monkeypatch):
    monkeypatch.setattr(store, "STATUS_PAGE", 2)
    monkeypatch.setattr(store, "STATUS_LIMIT", 3)
    check(tv, 0, "art", content_id="SAM-1")
    for minute in range(1, 6):
        check(tv, minute, None, result="failed")
    assert status(6)["last_answer"] is None


@pytest.mark.parametrize("failed, answered", [(2, True), (3, False)])
def test_the_answer_window_boundary(tv, monkeypatch, failed, answered):
    monkeypatch.setattr(store, "STATUS_LIMIT", 3)
    check(tv, 0, "art", content_id="SAM-1")  # the 3rd-newest check is still in the window, the 4th is not
    for minute in range(1, failed + 1):
        check(tv, minute, None, result="failed")
    assert (status(failed + 1)["last_answer"] is not None) is answered
