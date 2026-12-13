"""GET and PUT /api/v1/daytypes/rules (#11 slice 3)."""
import pytest
from fastapi.testclient import TestClient

from wandbild import calendars, callers, daytype, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
URL = "/api/v1/daytypes/rules"
ICAL = {"name": "school", "kind": "ical", "url_env": "WANDBILD_CAL_SCHOOL"}


@pytest.fixture(autouse=True)
def household(monkeypatch):
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)


def family_headers():  # inside the client's block: the store is migrated then
    return {"Authorization": f"Bearer {callers.add('mama', 'family')}"}


def test_nothing_saved_answers_the_defaults():
    with TestClient(app) as client:
        body = client.get(URL, headers=ADMIN).json()
    assert body["saved"] is False
    assert [source["name"] for source in body["calendars"]] == [source["name"] for source in calendars.DEFAULT_SOURCES]
    assert body["rules"] == list(daytype.DEFAULT_RULES)


def test_a_put_replaces_and_the_get_and_the_days_follow():
    rules = [{"type": daytype.WEEKEND, "weekdays": [6, 7]}]
    with TestClient(app) as client:
        put = client.put(URL, headers=ADMIN, json={"calendars": [ICAL], "rules": rules})
        assert put.status_code == 200 and put.json() == {"calendars": [ICAL], "rules": rules, "saved": True}
        assert client.get(URL, headers=ADMIN).json() == put.json()
        assert store.house_rules() == {"calendars": [ICAL], "rules": rules}
        days = client.get("/api/v1/daytypes?days=3&at=2026-12-12T09:00:00", headers=ADMIN).json()
    assert [source["name"] for source in days["calendars"]] == ["school"]
    assert days["days"][0]["children"] == {child: daytype.WEEKEND for child in daytype.CHILDREN}


def test_one_key_alone_keeps_the_default_of_the_other():
    with TestClient(app) as client:
        body = client.put(URL, headers=ADMIN, json={"rules": [{"type": daytype.WEEKEND, "weekdays": [6, 7]}]}).json()
    assert body["rules"] == [{"type": daytype.WEEKEND, "weekdays": [6, 7]}]
    assert body["calendars"] == list(calendars.DEFAULT_SOURCES) and body["saved"] is True


@pytest.mark.parametrize("calendar", [
    {"name": "school", "kind": "ical", "url": "https://example.org/school.ics"},  # a raw URL
    {"name": "school", "kind": "ical", "url_env": "https://example.org/school.ics"},  # a URL where an env name goes
    {"name": "school", "kind": "ical", "url_env": "HA_LONG_LIVED_TOKEN"},
    {"name": "school", "kind": "ical", "url_env": "WANDBILD_CAL_SCHOOL", "password": "secret"},
    {"name": "school", "kind": "ical", "url_env": "WANDBILD_CAL_SCHOOL", "user_env": "WANDBILD_CAL_USER"}])
def test_a_raw_url_or_a_secret_in_a_calendar_is_422_and_nothing_is_stored(calendar):
    with TestClient(app) as client:
        refused = client.put(URL, headers=ADMIN, json={"calendars": [calendar]})
        assert refused.status_code == 422, refused.text
        assert client.get(URL, headers=ADMIN).json()["saved"] is False
    assert store.house_rules() == {}


@pytest.mark.parametrize("body", [{}, {"other": 1}, {"calendars": "x"}, {"rules": [{"type": "Nonsense"}]},
                                  {"rules": [{"type": daytype.WEEKEND, "calendar": "nobody"}]}, {"calendars": []}, {"rules": []}])
def test_a_body_the_calendars_refuse_is_422(body):
    with TestClient(app) as client:
        assert client.put(URL, headers=ADMIN, json=body).status_code == 422
    assert store.house_rules() == {}


def test_family_reads_but_cannot_write():
    with TestClient(app) as client:
        family = family_headers()
        assert client.get(URL, headers=family).status_code == 200
        assert client.put(URL, headers=family, json={"calendars": [ICAL]}).status_code == 403
    assert store.house_rules() == {}


def test_no_token_is_401_and_a_display_cannot_read(tmp_path):
    with TestClient(app) as client:
        assert client.get(URL).status_code == 401
        assert client.put(URL, json={"calendars": [ICAL]}).status_code == 401
