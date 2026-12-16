import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from wandbild import __version__, playlist, store
from wandbild.app import app



from wandbild import calendars as _calendars  # noqa: E402

REAL_CHILDREN = _calendars.children


@pytest.fixture(autouse=True)
def household(monkeypatch):
    """The sample household: two children in People."""
    from wandbild import calendars, daytype
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)

def test_health_requires_token():
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 401
        assert client.get("/api/v1/health", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_health_with_token():
    with TestClient(app) as client:
        response = client.get("/api/v1/health", headers={"Authorization": "Bearer test-token"})
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": __version__, "store": len(store.MIGRATIONS)}


def test_static_shell():
    with TestClient(app) as client:
        for path in ("/", "/design/tokens/tokens.css", "/design/tokens/wandbild-tokens.css", "/vendor/htm-preact-3.1.1.module.js",
                     "/tv-status.js", "/preview-pane.js"):
            assert client.get(path).status_code == 200


AUTH = {"Authorization": "Bearer test-token"}


def test_preview_requires_token():
    with TestClient(app) as client:
        assert client.get("/api/v1/preview").status_code == 401


@pytest.mark.parametrize("hours", [3, 12, 24])
def test_preview_shape(hours):
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": hours, "at": "2026-12-09T06:30"}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"at", "hours", "sample", "timeline"}
    assert body["hours"] == hours and body["sample"] is True
    assert set(body["timeline"][0]) == {"slot", "date", "start", "end", "screen", "kind", "title", "sources", "picture",
                                     "day_type", "children", "now", "why", "gate", "empty"}
    assert body["timeline"][0]["children"] == {"Mia": "school", "Jonas": "school"}  # no calendars: the rules alone


def test_preview_defaults_to_now():
    with TestClient(app) as client:
        body = client.get("/api/v1/preview", headers=AUTH).json()
    assert body["hours"] == 12 and body["timeline"][0]["now"] is True


@pytest.mark.parametrize("params", [{"hours": 6}, {"hours": "x"}, {"at": "yesterday"},
                                    {"at": "9999-12-31T23:30", "hours": 24}, {"at": "0001-01-01T00:00", "hours": 3},
                                    {"at": "9999-12-31T23:30:00+00:00"}, {"at": "0001-01-01T00:30:00+05:00"}])
def test_preview_refuses_bad_input(params):
    with TestClient(app) as client:
        assert client.get("/api/v1/preview", params=params, headers=AUTH).status_code == 422


def test_preview_mark_moves_with_at():
    with TestClient(app) as client:
        early = client.get("/api/v1/preview", params={"at": "2026-12-09T06:30"}, headers=AUTH).json()
        evening = client.get("/api/v1/preview", params={"at": "2026-12-09T19:00"}, headers=AUTH).json()
    assert early["timeline"][0]["slot"] == "Early" and evening["timeline"][0]["slot"] == "Evening"


def test_api_is_read_only():
    """Done 4: no endpoint writes, except the admin's display writes (#9), which tests/test_display_setup.py covers."""
    from fastapi.routing import APIRoute

    generated = {app.openapi_url, app.docs_url, app.redoc_url, "/docs/oauth2-redirect"}
    writes = {"/api/v1/art-settings": {"PUT"}, "/api/v1/displays/{display}/art-settings": {"PUT"},
              "/api/v1/quiet-hours": {"PUT"}, "/api/v1/refresh": {"PUT"}, "/api/v1/displays": {"POST"}, "/api/v1/displays/{tv_id}": {"PUT", "DELETE"},
              "/api/v1/displays/{tv_id}/token": {"POST"}, "/api/v1/displays/{tv_id}/restore": {"POST"},
              "/api/v1/displays/{tv_id}/check": {"POST"},
              "/api/v1/displays/{tv_id}/show": {"POST", "DELETE"},
        "/api/v1/displays/{tv_id}/show/picture": {"POST"},
              "/api/v1/displays/{tv_id}/render": {"POST"},
              "/api/v1/displays/{tv_id}/pair": {"POST"},
              "/api/v1/pictures": {"PATCH"}, "/api/v1/review/decisions": {"POST"}, "/api/v1/pictures/{card_id}": {"PUT", "DELETE"}, "/api/v1/pictures/{card_id}/pin": {"POST"}, "/api/v1/topics": {"POST"}, "/api/v1/topics/{topic_id}": {"PUT", "DELETE"},
              "/api/v1/tags": {"POST"}, "/api/v1/tags/{tag_id}": {"PUT", "DELETE"}, "/api/v1/tags/{tag_id}/merge": {"POST"},
              "/api/v1/setup-link": {"POST"}, "/api/v1/calendars/test": {"POST"},
              "/api/v1/callers": {"POST"}, "/api/v1/callers/{caller_id}": {"DELETE"},
              "/api/v1/people": {"POST"}, "/api/v1/people/{person_id}": {"PUT", "DELETE"},
              "/api/v1/secrets/{name}": {"PUT", "DELETE"}, "/api/v1/selection/rules": {"PUT"}, "/api/v1/pins": {"POST"}, "/api/v1/pins/{pin_id}": {"DELETE"}, "/api/v1/daytypes/rules": {"PUT"},
              "/api/v1/plans/{name}": {"PUT"}, "/api/v1/displays/{tv_id}/plan/own": {"POST"},
              "/api/v1/connections/ha": {"PUT"}, "/api/v1/connections/ha/test": {"POST"},
              "/api/v1/connections/ai": {"PUT"}, "/api/v1/connections/ai/test": {"POST"},
              "/api/v1/templates": {"POST"}, "/api/v1/templates/{template_id}": {"PUT", "DELETE"},
              "/api/v1/plugins": {"POST"}, "/api/v1/plugins/{plugin_id}": {"PUT", "DELETE"}, "/api/v1/plugins/{plugin_id}/test": {"POST"}, "/api/v1/plugins/{plugin_id}/settings": {"PUT"}, "/api/v1/plugins/{plugin_id}/designs/{design_id}/approve": {"POST"},
              "/api/v1/imports": {"POST"}, "/api/v1/art-search/import": {"POST"}, "/api/v1/immich/import": {"POST"}, "/api/v1/imports/{import_id}/resume": {"POST"}, "/api/v1/imports/{import_id}/stop": {"POST"}, "/api/v1/retag": {"POST"},
              "/api/v1/connections/ai/limits": {"PUT"}}
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path not in generated:
            assert route.methods <= {"GET", "HEAD"} | writes.get(route.path, set()), route.path
    with TestClient(app) as client:
        for method in ("post", "put", "delete"):
            assert getattr(client, method)("/api/v1/preview", headers=AUTH).status_code == 405


def test_preview_pane_is_served_and_read_only():
    """The pane is its own module, imported by the shell, and only reads."""
    with TestClient(app) as client:
        for path in ("/preview-pane.js", "/design/components/components.css"):
            assert client.get(path).status_code == 200
    root = Path(__file__).resolve().parent.parent / "web"
    pane = (root / "preview-pane.js").read_text()
    assert "export function PreviewPane" in pane
    assert "from './preview-pane.js'" in (root / "app.js").read_text()
    assert not re.search(r"method\s*:", pane), "the pane may only GET"
    assert "trmnl" not in pane.lower()
    assert "day_type" in pane and "entry.kind === 'off'" in pane, "day type and kind come from each entry"


def test_s4_picture_is_served():
    """The tomorrow screen's picture (S4) comes through the /design mount unchanged."""
    path = "/design/screens/09-evening/light-1920-evening.png"
    with TestClient(app) as client:
        response = client.get(path)
    assert response.status_code == 200
    assert response.content == (Path(__file__).resolve().parent.parent / path.lstrip("/")).read_bytes()


def test_preview_takes_the_day_types_from_stored_calendars():
    from wandbild import calendars, store
    store.migrate()
    data = {"from": "2026-12-08", "until": "2027-02-07", "feiertage": [],
            "familie": [{"summary": "Schulfrei (Jonas, Mia)", "start": {"date": "2026-12-09"}, "end": {"date": "2026-12-10"}}]}
    store.save_plugin(calendars.PLUGIN, data, datetime.now(timezone.utc))
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH)
    entry = response.json()["timeline"][0]
    assert (entry["screen"], entry["day_type"]) == ("art-mode", "Day off")  # no Day off column: the Free day's cell
    assert entry["children"] == {"Mia": "day-off", "Jonas": "day-off"}


def test_preview_shows_the_stored_playlist_of_the_first_tv():
    import json
    from wandbild import playlist as playlist_module, store
    body = json.loads(json.dumps(playlist_module.load_sample()))
    body["screens"]["school-morning"]["title"] = "Our morning"  # copied from the sample, "sample": true kept
    other = json.loads(json.dumps(body))
    other["screens"]["school-morning"]["title"] = "Not this one"
    store.migrate()
    store.seed({"playlists": {"a-other": other, "main": body},
                "tvs": [{"name": "living room", "address": "192.0.2.10", "model": "QE55LS03B",
                         "adapter": "frame-2022", "resolution": "3840x2160", "playlist": "main"}]})
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH).json()
    assert response["sample"] is False and response["timeline"][0]["title"] == "Our morning"


def test_preview_falls_back_to_the_sample_without_a_stored_playlist():
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH).json()
    assert response["sample"] is True and response["timeline"][0]["title"] == "School morning"


def test_preview_answers_from_the_sample_when_the_store_fails(monkeypatch):
    import sqlite3
    from wandbild import store

    def broken():
        raise sqlite3.OperationalError("database is locked")
    with TestClient(app) as client:
        monkeypatch.setattr(store, "preview_playlist", broken)
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH)
    assert response.status_code == 200 and response.json()["sample"] is True


def test_preview_answers_from_the_sample_when_the_stored_body_is_broken():
    from contextlib import closing
    from wandbild import store
    store.migrate()
    with closing(store.connect()) as connection, connection:
        connection.execute("INSERT INTO playlists(name, body) VALUES ('main', '{\"weekdays\": []')")
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH)
    assert response.status_code == 200 and response.json()["sample"] is True
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body='{\"weekdays\": [], \"slots\": []}'")
    with TestClient(app) as client:
        response = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T06:30"}, headers=AUTH)
    assert response.status_code == 200 and response.json()["sample"] is True


# --- #11: GET /daytypes ------------------------------------------------------------------------------------------


def test_daytypes_gives_each_child_and_the_house_with_the_calendars_state(monkeypatch):
    from wandbild import calendars
    store.migrate()
    monkeypatch.setattr(calendars, "read_calendar", lambda *args: pytest.fail("the request asked a calendar"))
    fetched = datetime.now(timezone.utc)
    data = {"from": "2026-12-08", "until": "2027-02-07", "feiertage": [
                {"summary": "Mariä Empfängnis", "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}}],
            "familie": [{"summary": "Schulfrei (Jonas)", "start": {"date": "2026-12-09"}, "end": {"date": "2026-12-10"}}],
            "sources": {"feiertage": {"fetched_at": fetched.isoformat(), "error": None},
                        "familie": {"fetched_at": "2026-12-07T05:00:00+01:00", "error": "OSError"}},
            "failing": ["familie"]}
    store.save_plugin(calendars.PLUGIN, data, fetched)
    with TestClient(app) as client:
        response = client.get("/api/v1/daytypes", params={"at": "2026-12-08T07:00"}, headers=AUTH)
    assert response.status_code == 200
    body = response.json()
    assert len(body["days"]) == 14
    assert body["days"][0] == {"date": "2026-12-08", "children": {"Mia": "public-holiday", "Jonas": "public-holiday"},
                               "house": "Public holiday", "source": "calendar"}
    assert body["days"][1]["children"] == {"Mia": "school", "Jonas": "day-off"} and body["days"][1]["house"] == "School day"
    assert body["days"][4]["house"] == "Free day"  # Saturday 12.12.
    assert body["calendars"] == [
        {"name": "feiertage", "kind": "ha", "ready": False, "fetched_at": fetched.isoformat(), "error": None,
         "failing": False},
        {"name": "familie", "kind": "ha", "ready": False, "fetched_at": "2026-12-07T05:00:00+01:00", "error": "OSError",
         "failing": True}]


def test_daytypes_never_waits_for_a_calendar(monkeypatch):
    import threading
    from wandbild import calendars
    store.migrate()
    monkeypatch.setenv("HA_URL", "http://ha.invalid")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    monkeypatch.setattr(calendars, "_last_failure", None)
    release, started, calls = threading.Event(), threading.Event(), []

    def slow(*args):
        calls.append(args)
        started.set()
        release.wait(5)
        return []
    monkeypatch.setattr(calendars, "read_calendar", slow)
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/daytypes", params={"days": 3, "at": "2026-12-12T07:00"}, headers=AUTH)
        assert response.status_code == 200 and not release.is_set()  # answered while the read still waits
        assert started.wait(2) and len(calls) == 1  # the read was started, beside the request
        assert [day["source"] for day in response.json()["days"]] == ["rules"] * 3
        assert response.json()["days"][0]["house"] == "Free day"
    finally:
        release.set()


@pytest.mark.parametrize("params", [{"days": 0}, {"days": 63}, {"days": "x"}])
def test_daytypes_refuses_bad_input(params):
    with TestClient(app) as client:
        assert client.get("/api/v1/daytypes", params=params, headers=AUTH).status_code == 422
        assert client.get("/api/v1/daytypes").status_code in (401, 403)


def test_daytypes_at_never_decides_a_read(monkeypatch):
    from wandbild import calendars, daytype
    store.migrate()
    monkeypatch.setenv("HA_URL", "http://ha.invalid")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)
    calls = []
    monkeypatch.setattr(calendars, "read_calendar", lambda *args: calls.append(args) or [])
    now = datetime.now(timezone.utc)
    data = {"from": "2026-01-01", "until": "2099-01-01", "feiertage": [], "familie": [], "sources": {}, "failing": [],
            "plan": calendars.fingerprint(calendars.DEFAULT_SOURCES, daytype.DEFAULT_RULES)}
    store.save_plugin(calendars.PLUGIN, data, now)
    with TestClient(app) as client:
        response = client.get("/api/v1/daytypes", params={"days": 2, "at": "2098-06-01T07:00"}, headers=AUTH)
    assert response.status_code == 200 and calls == []  # the row is fresh by the real clock
    assert response.json()["days"][0]["source"] == "calendar"


def test_daytypes_with_bad_house_rules_answers_from_the_rules_alone(monkeypatch):
    from wandbild import calendars
    store.migrate()
    store.save_plugin(calendars.PLUGIN, {"from": "2026-01-01", "until": "2099-01-01", "feiertage": [], "familie": []},
                      datetime.now(timezone.utc))  # a row that covers the days: only the bad rules make them rules-only
    monkeypatch.setattr(store, "house_rules", lambda path=None: {"rules": True})
    monkeypatch.setattr(calendars, "read_calendar", lambda *args: pytest.fail("bad rules read a calendar"))
    with TestClient(app) as client:
        response = client.get("/api/v1/daytypes", params={"days": 2, "at": "2026-12-12T07:00"}, headers=AUTH)
    assert response.status_code == 200 and response.json()["calendars"] == []
    assert [day["source"] for day in response.json()["days"]] == ["rules"] * 2


def test_daytypes_dates_a_row_from_before_109_by_its_own_time(monkeypatch):
    from wandbild import calendars
    store.migrate()
    fetched = datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc)
    store.save_plugin(calendars.PLUGIN, {"from": "2026-12-08", "until": "2027-02-07", "feiertage": [], "familie": []},
                      fetched)
    with TestClient(app) as client:
        body = client.get("/api/v1/daytypes", params={"days": 1, "at": "2026-12-10T07:00"}, headers=AUTH).json()
    assert [c["fetched_at"] for c in body["calendars"]] == [fetched.isoformat()] * 2


def test_daytypes_gives_no_time_for_a_calendar_missing_from_the_row(monkeypatch):
    from wandbild import calendars
    store.migrate()
    fetched = datetime(2026, 12, 9, 5, 0, tzinfo=timezone.utc)
    store.save_plugin(calendars.PLUGIN, {"from": "2026-12-08", "until": "2027-02-07", "feiertage": [],
                                         "sources": {"feiertage": {"fetched_at": fetched.isoformat(), "error": None}},
                                         "failing": []}, fetched)
    with TestClient(app) as client:
        body = client.get("/api/v1/daytypes", params={"days": 1, "at": "2026-12-10T07:00"}, headers=AUTH).json()
    assert [(c["name"], c["fetched_at"]) for c in body["calendars"]] == [("feiertage", fetched.isoformat()),
                                                                         ("familie", None)]


def test_daytypes_refuses_a_time_out_of_range():
    with TestClient(app) as client:
        assert client.get("/api/v1/daytypes", params={"days": 62, "at": "9999-12-30T07:00"}, headers=AUTH).status_code == 422


def test_daytypes_children_come_from_people(monkeypatch):
    from wandbild import calendars, people
    monkeypatch.setattr(calendars, "children", REAL_CHILDREN)
    store.migrate()
    with TestClient(app) as client:
        first = client.get("/api/v1/daytypes", params={"days": 1, "at": "2026-12-12T07:00"}, headers=AUTH).json()
        people.create({"name": "Clara", "kind": "child"})
        second = client.get("/api/v1/daytypes", params={"days": 1, "at": "2026-12-12T07:00"}, headers=AUTH).json()
    assert first["days"][0]["children"] == {} and first["days"][0]["house"] == "Free day"
    assert list(second["days"][0]["children"]) == ["Clara"]


def test_preview_hides_the_template_blocks_and_word_of_a_screen():
    plan = json.loads(json.dumps(playlist.load_sample()))
    plan["screens"]["tomorrow"] = {"kind": "screen", "title": "T", "sources": [], "picture": None,
                                   "template": "art-2-3-left", "blocks": [[{"block": "tomorrow"}]], "word": "sun"}
    store.migrate()
    store.seed({"playlists": {"main": plan}})
    with TestClient(app) as client:
        body = client.get("/api/v1/preview", params={"hours": 3, "at": "2026-12-09T19:00"}, headers=AUTH).json()
    entry = body["timeline"][0]
    assert entry["screen"] == "tomorrow"
    assert not {"template", "blocks", "word", "html", "layout"} & set(entry)
