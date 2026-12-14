"""GET /api/v1/preview?date=: the slots of one day, with why and gate (#15 slice 2)."""
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from wandbild import calendars, config_store, daytype, playlist, store
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}
TODAY = datetime.now(playlist.TZ).date()


@pytest.fixture(autouse=True)
def household(monkeypatch):
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)


@pytest.fixture
def client():
    store.migrate()
    other = json.loads(json.dumps(playlist.load_sample()))
    other["playlist"]["School day"]["Early"] = "tomorrow"
    store.seed({"playlists": {"main": playlist.load_sample(), "other": other}})
    with TestClient(app) as test:
        yield test


def make(client, name, plan="main", **extra):
    return client.post("/api/v1/displays", json={"name": name, "adapter": "web", "resolution": "1920x1080",
                                                 "plan": plan, **extra}, headers=ADMIN).json()


def get(client, **query):
    return client.get("/api/v1/preview", params=query, headers=ADMIN)


def a_school_day(client, display):
    for offset in range(1, 40):
        on = TODAY + timedelta(days=offset)
        entries = get(client, date=on.isoformat(), display=display).json()["timeline"]
        if entries[0]["screen"] != "art-mode":
            return on
    pytest.fail("no school day in the next 40 days")


def test_a_date_lists_the_slots_that_start_on_it(client):
    make(client, "Flur")
    on = TODAY + timedelta(days=3)
    answer = get(client, date=on.isoformat())
    assert answer.status_code == 200
    body = answer.json()
    assert body["date"] == on.isoformat() and body["hours"] is None
    slots = body["timeline"]
    assert [s["slot"] for s in slots] == ["Early", "Day", "Afternoon", "Evening", "Night"]
    assert {s["date"] for s in slots} == {on.isoformat()}
    assert slots[-1]["kind"] == "off" and slots[-1]["screen"] == "off" and slots[-1]["picture"] is None
    assert all("why" in s and "gate" in s for s in slots)
    assert all(not {"html", "template", "blocks", "word"} & set(s) for s in slots)


def test_without_a_date_the_timeline_carries_why_and_gate(client):
    make(client, "Flur")
    body = get(client, hours=12, at="2026-12-09T06:10:00").json()
    assert body["timeline"][0]["now"] is True and "date" not in body
    assert all("why" in s and s["gate"] is None for s in body["timeline"])


def test_date_with_at_is_422(client):
    assert get(client, date=TODAY.isoformat(), at="2026-12-09T06:10:00").status_code == 422


@pytest.mark.parametrize("offset, status", [(-2, 422), (-1, 200), (0, 200), (62, 200), (63, 422), (4000, 422)])
def test_the_date_runs_from_yesterday_to_62_days_ahead(client, offset, status):
    assert get(client, date=(TODAY + timedelta(days=offset)).isoformat()).status_code == status


@pytest.mark.parametrize("text", ["tomorrow", "2026-13-01", "2026-12-9x", ""])
def test_a_bad_date_is_422(client, text):
    assert get(client, date=text).status_code == 422


def test_two_displays_give_two_timelines_for_one_date(client):
    first, second = make(client, "Flur"), make(client, "Kueche", plan="other")
    on = a_school_day(client, first["id"])
    one = get(client, date=on.isoformat(), display=first["id"]).json()["timeline"]
    two = get(client, date=on.isoformat(), display=second["id"]).json()["timeline"]
    assert one[0]["screen"] == "school-morning" and two[0]["screen"] == "tomorrow"


def test_the_evening_says_why(client):
    first = make(client, "Flur")
    friday = next(TODAY + timedelta(days=n) for n in range(1, 8) if (TODAY + timedelta(days=n)).weekday() == 4)
    evening = next(s for s in get(client, date=friday.isoformat(), display=first["id"]).json()["timeline"]
                   if s["slot"] == "Evening")
    assert "Free day" in evening["why"]


def test_a_display_gates_its_own_quiet_hours(client):
    first = make(client, "Flur")
    second = make(client, "Kueche")
    client.put(f"/api/v1/displays/{first['id']}", json={"quiet_hours": "17:00-19:00"}, headers=ADMIN)
    on = TODAY + timedelta(days=2)
    gated = {s["slot"]: s["gate"] for s in get(client, date=on.isoformat(), display=first["id"]).json()["timeline"]}
    assert gated["Evening"]["reason"] == "quiet hours until 19:00" and gated["Early"] is None
    assert gated["Night"] is None  # off is never gated
    free = {s["slot"]: s["gate"] for s in get(client, date=on.isoformat(), display=second["id"]).json()["timeline"]}
    assert set(free.values()) == {None}


def test_the_house_window_gates_a_display_without_its_own(client):
    first = make(client, "Flur")
    config_store.put_setting("APP_QUIET_HOURS", "17:00-19:00")
    on = TODAY + timedelta(days=2)
    gated = {s["slot"]: s["gate"] for s in get(client, date=on.isoformat(), display=first["id"]).json()["timeline"]}
    assert gated["Evening"]["until"].endswith("19:00:00+01:00") or gated["Evening"]["until"].endswith("19:00:00+02:00")


def test_a_bad_stored_window_shows_no_gate_and_no_error(client):
    first = make(client, "Flur")
    from contextlib import closing
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE tvs SET quiet_hours='soon' WHERE id=?", (first["id"],))
    body = get(client, date=(TODAY + timedelta(days=2)).isoformat(), display=first["id"])
    assert body.status_code == 200 and all(s["gate"] is None for s in body.json()["timeline"])


def test_an_unknown_display_is_404_also_with_a_date(client):
    assert get(client, date=TODAY.isoformat(), display=999).status_code == 404


def test_the_sample_answers_for_a_display_without_a_plan(client):
    bare = client.post("/api/v1/displays", json={"name": "Leer", "adapter": "web", "resolution": "1920x1080"},
                       headers=ADMIN).json()
    body = get(client, date=(TODAY + timedelta(days=1)).isoformat(), display=bare["id"]).json()
    assert body["sample"] is True and len(body["timeline"]) == 5


def test_today_marks_the_slot_that_is_on(client):
    make(client, "Flur")
    slots = get(client, date=TODAY.isoformat()).json()["timeline"]
    marked = [s for s in slots if s["now"]]
    assert len(marked) <= 1  # the Night that started yesterday is yesterday's, so before 06:00 none is marked


def test_the_default_preview_gates_with_the_display_whose_plan_it_shows(client):
    bare = client.post("/api/v1/displays", json={"name": "Leer", "adapter": "web", "resolution": "1920x1080"},
                       headers=ADMIN).json()
    make(client, "Flur")
    client.put(f"/api/v1/displays/{bare['id']}", json={"quiet_hours": "17:00-19:00"}, headers=ADMIN)
    slots = get(client, date=(TODAY + timedelta(days=2)).isoformat()).json()["timeline"]
    assert all(s["gate"] is None for s in slots)  # Leer shows nothing; its window is not Flur's


def test_a_damaged_plan_does_not_hide_the_house_window(client):
    first = make(client, "Flur")
    config_store.put_setting("APP_QUIET_HOURS", "17:00-19:00")
    from contextlib import closing
    with closing(store.connect()) as connection, connection:
        connection.execute("UPDATE playlists SET body='{' WHERE name='other'")
        connection.execute("UPDATE tvs SET name=name WHERE id=?", (first["id"],))
    windows, held = store.display_gate_inputs(first["id"])
    assert windows == ["17:00-19:00"] and held is None


def test_a_hold_counts_only_while_it_lasts(client):
    first = make(client, "Flur")
    store.set_hold(first["id"], {"screen": "tomorrow"}, datetime.now(playlist.TZ) + timedelta(hours=1))
    assert store.display_gate_inputs(first["id"])[1] == {"screen": "tomorrow"}
    store.set_hold(first["id"], {"screen": "tomorrow"}, datetime.now(playlist.TZ) - timedelta(hours=1))
    assert store.display_gate_inputs(first["id"])[1] is None
