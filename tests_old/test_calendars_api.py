"""POST /api/v1/calendars/test (#11 slice 6): one read, a count and a range, nothing kept."""
import logging
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from wandbild import calendars, callers, daytype, store
from wandbild.app import app
from wandbild.plugins import http

ADMIN = {"Authorization": "Bearer test-token"}
URL = "/api/v1/calendars/test"
ICAL = {"name": "school", "kind": "ical", "url_env": "WANDBILD_CAL_SCHOOL"}
FEED = (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:a\r\nDTSTART;VALUE=DATE:20261220\r\nDTEND;VALUE=DATE:20261221\r\n"
        b"SUMMARY:Secret title one\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:b\r\nDTSTART;VALUE=DATE:20270110\r\n"
        b"DTEND;VALUE=DATE:20270111\r\nSUMMARY:Secret title two\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=daytype.TZ)


@pytest.fixture(autouse=True)
def house(monkeypatch):
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars.config_store, "get", lambda key, *rest: "https://example.org/s.ics" if key == "WANDBILD_CAL_SCHOOL" else None)


def put_school(client):
    assert client.put("/api/v1/daytypes/rules", headers=ADMIN, json={"calendars": [ICAL], "rules": [{"type": daytype.WEEKEND, "weekdays": [6, 7]}]}).status_code == 200


def test_a_good_read_gives_the_count_and_the_range_and_no_title(monkeypatch, caplog):
    monkeypatch.setattr(calendars, "_body", lambda request, label, limit=None: FEED)
    with TestClient(app) as client:
        put_school(client)
        with caplog.at_level(logging.DEBUG):
            response = client.post(URL, headers=ADMIN, json={"name": "school"})
    body = response.json()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert set(body) == {"at", "ok", "entries", "from", "to", "error"}
    assert (body["ok"], body["entries"], body["from"], body["to"], body["error"]) == (True, 2, "2026-12-20", "2027-01-10", None)
    assert "Secret title" not in response.text and "Secret title" not in caplog.text


def test_no_entries_gives_nulls(monkeypatch):
    monkeypatch.setattr(calendars, "_body", lambda request, label, limit=None: b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n")
    with TestClient(app) as client:
        put_school(client)
        body = client.post(URL, headers=ADMIN, json={"name": "school"}).json()
    assert (body["ok"], body["entries"], body["from"], body["to"]) == (True, 0, None, None)


def test_a_link_in_the_body_is_refused_and_an_unknown_name_is_404():
    with TestClient(app) as client:
        put_school(client)
        assert client.post(URL, headers=ADMIN, json={"name": "school", "url": "https://example.org/x.ics"}).status_code == 422
        assert client.post(URL, headers=ADMIN, json={"url": "https://example.org/x.ics"}).status_code == 422
        assert client.post(URL, headers=ADMIN, json={"name": "nope"}).status_code == 404


def test_family_and_no_token_are_refused():
    with TestClient(app) as client:
        family = {"Authorization": f"Bearer {callers.add('mama', 'family')}"}
        assert client.post(URL, headers=family, json={"name": "familie"}).status_code == 403
        assert client.post(URL, json={"name": "familie"}).status_code == 401


@pytest.mark.parametrize("failure, kind", [
    (http.Offline("x"), "Offline"), (http.NotAllowed("x"), "NotAllowed"), (http.RateLimited("x"), "RateLimited"),
    (http.ServerError("x"), "ServerError"), (http.HTTPFailed("x"), "HTTPFailed"), (ValueError("not an iCal calendar"), "BadAnswer"),
    (KeyError("DTSTART"), "BadAnswer"), (TimeoutError("x"), "Offline"), (ValueError("school: the calendar link is not set"), "NotSet"),
])
def test_a_failed_read_is_200_with_its_kind(monkeypatch, failure, kind):
    def broken(request, label, limit=None):
        raise failure
    monkeypatch.setattr(calendars, "_body", broken)
    with TestClient(app) as client:
        put_school(client)
        response = client.post(URL, headers=ADMIN, json={"name": "school"})
    assert response.status_code == 200
    assert response.json() == {"at": response.json()["at"], "ok": False, "entries": 0, "from": None, "to": None, "error": kind}


def test_a_link_that_is_not_set_or_not_https_gives_its_kind(monkeypatch):
    with TestClient(app) as client:
        put_school(client)
        monkeypatch.setattr(calendars.config_store, "get", lambda key, *rest: None)
        assert client.post(URL, headers=ADMIN, json={"name": "school"}).json()["error"] == "NotSet"
        monkeypatch.setattr(calendars.config_store, "get", lambda key, *rest: "http://example.org/s.ics")
        assert client.post(URL, headers=ADMIN, json={"name": "school"}).json()["error"] == "NotHttps"


def test_the_test_keeps_nothing_after_a_good_or_a_failed_read(monkeypatch):
    with TestClient(app) as client:
        put_school(client)
        before = (store.plugin(calendars.PLUGIN), calendars._last_failure)
        monkeypatch.setattr(calendars, "_body", lambda request, label, limit=None: FEED)
        assert client.post(URL, headers=ADMIN, json={"name": "school"}).json()["ok"] is True

        def broken(request, label, limit=None):
            raise http.Offline("x")
        monkeypatch.setattr(calendars, "_body", broken)
        assert client.post(URL, headers=ADMIN, json={"name": "school"}).json()["ok"] is False
        assert (store.plugin(calendars.PLUGIN), calendars._last_failure) == before


def test_the_window_is_yesterday_to_sixty_five_days_long():
    start, end = calendars.window(NOW)
    assert (start.date().isoformat(), end.date().isoformat()) == ("2026-12-12", "2027-02-15")


def test_a_second_test_while_one_runs_is_429_and_a_store_that_cannot_be_read_is_503(monkeypatch):
    with TestClient(app) as client:
        put_school(client)
        assert calendars._testing.acquire(blocking=False)
        try:
            assert client.post(URL, headers=ADMIN, json={"name": "school"}).status_code == 429
        finally:
            calendars._testing.release()

        def broken():
            raise store.sqlite3.OperationalError("locked")
        monkeypatch.setattr(store, "house_rules", broken)
        assert client.post(URL, headers=ADMIN, json={"name": "school"}).status_code == 503
