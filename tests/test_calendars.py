"""Reading the calendars from Home Assistant and keeping the last good data. HTTP is stubbed."""
import json
import re
import threading
import logging
from datetime import date, datetime, timedelta

import pytest

from wandbild import calendars, daytype, store
from wandbild.plugins import http
from wandbild.daytype import DAY_OFF, SCHOOL, SCHOOL_HOLIDAYS, WEEKEND

NOW = datetime(2026, 12, 9, 5, 0, tzinfo=daytype.TZ)
EVENTS = {
    "calendar.feiertage": [{"summary": "Mariä Empfängnis", "start": {"date": "2026-12-08"}, "end": {"date": "2026-12-09"}}],
    "calendar.familie": [
        {"summary": "Schulfrei (Ben)", "start": {"date": "2026-12-10"}, "end": {"date": "2026-12-11"}},
        {"summary": "Weihnachtsferien", "start": {"date": "2026-12-24"}, "end": {"date": "2027-01-07"}},
        {"summary": "Elternabend", "start": {"date": "2026-12-14"}, "end": {"date": "2026-12-15"}},
        {"summary": "Schulfrei (Ada)", "start": {"dateTime": "2026-12-11T08:00:00+01:00"},
         "end": {"dateTime": "2026-12-11T12:00:00+01:00"}},
    ],
}


REAL_CHILDREN = calendars.children


def use_house(monkeypatch, house):
    """The stored day-type row is `house`; a `children` key in it sets the people of kind child instead."""
    row = {key: value for key, value in house.items() if key != "children"} if isinstance(house, dict) else house
    monkeypatch.setattr(store, "house_rules", lambda path=None: row)
    if isinstance(house, dict) and isinstance(house.get("children"), list):
        monkeypatch.setattr(calendars, "children", lambda: tuple(house["children"]))


@pytest.fixture(autouse=True)
def household(monkeypatch):
    """The sample household: two children in People, unless a test sets its own."""
    monkeypatch.setattr(calendars, "children", lambda: daytype.CHILDREN)


@pytest.fixture
def ha(monkeypatch):
    """Home Assistant configured, the fetch stubbed; `ha.down` makes one calendar fail."""
    store.migrate()
    monkeypatch.setenv("HA_URL", "http://ha.invalid:8123")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "test")
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)

    class Stub:
        down: set = set()
        calls: list = []

        def __call__(self, entity, start, end):
            self.calls.append((entity, start, end))
            if entity in self.down:
                raise OSError("Home Assistant does not answer")
            return EVENTS[entity]

    stub = Stub()
    stub.down, stub.calls = set(), []
    monkeypatch.setattr(calendars, "read_calendar", stub)
    return stub


def test_a_good_read_stores_one_row_with_only_what_the_rule_needs(ha):
    types = calendars.load(NOW)
    data, fetched_at = store.plugin(calendars.PLUGIN)
    assert fetched_at == NOW
    assert (data["from"], data["until"]) == ("2026-12-08", "2027-02-11")  # up to and with today + 63 days
    assert [e["summary"] for e in data["familie"]] == ["Schulfrei (Ben)", "Weihnachtsferien"]
    assert types(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": DAY_OFF}
    assert types(date(2026, 12, 28)) == {"Ada": SCHOOL_HOLIDAYS, "Ben": SCHOOL_HOLIDAYS}
    start = ha.calls[0][1]
    assert start == datetime(2026, 12, 8, tzinfo=daytype.TZ)  # from yesterday, for the night slot


def test_one_calendar_down_keeps_its_last_events_and_is_named_failing(ha, caplog):
    calendars.load(NOW)
    ha.down = {"calendar.familie"}
    later = NOW + timedelta(hours=7)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        types = calendars.load(later)
    assert "calendar familie not read" in caplog.text and "Home Assistant" not in caplog.text  # the kind only
    data, fetched_at = store.plugin(calendars.PLUGIN)
    assert fetched_at == later and data["failing"] == ["familie"]
    assert data["sources"]["familie"] == {"fetched_at": NOW.isoformat(), "error": "OSError", "from": "2026-12-08", "until": "2027-02-11"}
    assert data["sources"]["feiertage"] == {"fetched_at": later.isoformat(), "error": None, "from": data["from"], "until": data["until"]}
    assert [e["summary"] for e in data["familie"]] == ["Schulfrei (Ben)", "Weihnachtsferien"]
    assert types(date(2026, 12, 10))["Ben"] == DAY_OFF


def test_ha_down_keeps_the_last_good_data_and_logs(ha, caplog):
    calendars.load(NOW)
    ha.down = {"calendar.familie", "calendar.feiertage"}
    later = NOW + timedelta(hours=7)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        types = calendars.load(later)
    assert "calendar read failed" in caplog.text
    assert store.plugin(calendars.PLUGIN)[1] == NOW  # the old row stays
    assert types(date(2026, 12, 10))["Ben"] == DAY_OFF


def test_a_row_from_before_109_dates_a_failing_calendar_by_its_own_time(ha):
    old = {"from": "2026-12-08", "until": "2027-02-10", "feiertage": [], "familie": [
        {"summary": "Schulfrei (Ben)", "start": {"date": "2026-12-10"}, "end": {"date": "2026-12-11"}}]}
    store.save_plugin(calendars.PLUGIN, old, NOW - timedelta(hours=7))
    ha.down = {"calendar.familie"}
    types = calendars.load(NOW)
    data = store.plugin(calendars.PLUGIN)[0]
    assert data["sources"]["familie"] == {"fetched_at": (NOW - timedelta(hours=7)).isoformat(), "error": "OSError",
                                         "from": "2026-12-08", "until": "2027-02-10"}
    assert types(date(2026, 12, 10))["Ben"] == DAY_OFF


def test_never_read_and_ha_down_falls_back_to_the_weekday_rule(ha, caplog):
    ha.down = {"calendar.feiertage", "calendar.familie"}
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        types = calendars.load(NOW)
    assert "calendar read failed" in caplog.text
    data = store.plugin(calendars.PLUGIN)[0]  # the failing calendars are named, no events: the weekday rule
    assert data["failing"] == ["feiertage", "familie"] and "familie" not in data
    assert types(date(2026, 12, 8)) == {"Ada": SCHOOL, "Ben": SCHOOL}
    assert types(date(2026, 12, 12)) == {"Ada": WEEKEND, "Ben": WEEKEND}


def test_no_env_means_no_read(ha, monkeypatch):
    monkeypatch.delenv("HA_URL")
    types = calendars.load(NOW)
    assert ha.calls == [] and store.plugin(calendars.PLUGIN) is None
    assert types(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}


def test_fresh_data_is_not_read_again(ha):
    calendars.load(NOW)
    calendars.load(NOW + timedelta(hours=5, minutes=59))
    assert len(ha.calls) == 2  # one read: both calendars once
    calendars.load(NOW + timedelta(hours=6))
    assert len(ha.calls) == 4


def test_a_failed_read_waits_ten_minutes(ha):
    ha.down = {"calendar.feiertage", "calendar.familie"}
    calendars.load(NOW)
    calendars.load(NOW + timedelta(minutes=9))
    assert len(ha.calls) == 2  # each calendar tried once, then 10 minutes wait
    ha.down = set()
    calendars.load(NOW + timedelta(minutes=10))
    assert store.plugin(calendars.PLUGIN)[1] == NOW + timedelta(minutes=10)


def test_a_date_outside_the_window_uses_the_weekday_rule(ha):
    types = calendars.load(NOW)
    assert types(date(2027, 3, 1)) == {"Ada": SCHOOL, "Ben": SCHOOL}


def test_an_unreadable_date_fails_the_read(ha, monkeypatch):
    broken = dict(EVENTS, **{"calendar.feiertage": [{"summary": "x", "start": {"date": "2026-13-01"},
                                                      "end": {"date": "2026-12-02"}}]})
    monkeypatch.setattr(calendars, "read_calendar", lambda entity, start, end: broken[entity])
    calendars.load(NOW)
    data = store.plugin(calendars.PLUGIN)[0]  # only that calendar fails
    assert data["failing"] == ["feiertage"] and "feiertage" not in data and data["sources"]["feiertage"]["fetched_at"] is None


def test_fetch_sends_the_token_and_utc_times(monkeypatch):
    monkeypatch.setenv("HA_URL", "http://ha.invalid:8123/")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "secret")
    seen = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, *args):
            return b"[]" if not getattr(self, "done", False) and not setattr(self, "done", True) else b""

    def urlopen(request, timeout):
        seen.update(url=request.full_url, auth=request.get_header("Authorization"), timeout=timeout)
        return Response()

    monkeypatch.setattr(calendars.OPENER, "open", urlopen)
    assert calendars.read_calendar("calendar.familie", NOW, NOW + timedelta(days=1)) == []
    assert seen["url"].startswith("http://ha.invalid:8123/api/calendars/calendar.familie?start=2026-12-09T04%3A00")
    assert seen["auth"] == "Bearer secret" and seen["timeout"] == calendars.READ_TIMEOUT


def test_fetch_refuses_an_answer_that_is_not_a_list(monkeypatch):
    monkeypatch.setenv("HA_URL", "http://ha.invalid:8123")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "secret")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, *args):
            return b'{"message": "Entity not found."}' if not getattr(self, "done", False) and not setattr(self, "done", True) else b""

    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Response())
    with pytest.raises(ValueError):
        calendars.read_calendar("calendar.nope", NOW, NOW)


def test_a_store_failure_is_logged_and_waits_ten_minutes(ha, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(store, "save_plugin", broken)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        types = calendars.load(NOW)
    assert "disk full" in caplog.text
    assert types(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}
    calendars.load(NOW + timedelta(minutes=5))
    assert len(ha.calls) == 2  # no second read inside 10 minutes


def test_an_unreadable_row_falls_back_and_logs(ha, monkeypatch, caplog):
    monkeypatch.delenv("HA_URL")
    def broken(plugin):
        raise OSError("database is locked")
    monkeypatch.setattr(store, "plugin", broken)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        types = calendars.load(NOW)
    assert "cannot be read" in caplog.text
    assert types(date(2026, 12, 12)) == {"Ada": WEEKEND, "Ben": WEEKEND}


@pytest.mark.parametrize("data", [{"from": "2026-12-08"}, ["not", "a", "row"], {"from": 1, "until": 2, "feiertage": [], "familie": []}])
def test_a_row_of_another_shape_is_ignored(ha, monkeypatch, data):
    monkeypatch.delenv("HA_URL")
    monkeypatch.setattr(store, "plugin", lambda plugin: (data, NOW))
    assert calendars.load(NOW)(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}


def test_a_naive_time_is_local(ha):
    calendars.load(datetime(2026, 12, 9, 5, 0))
    assert store.plugin(calendars.PLUGIN)[1] == NOW


def test_a_read_already_running_is_not_started_twice(ha):
    assert calendars._reading.acquire(blocking=False)
    try:
        calendars.load(NOW)
    finally:
        calendars._reading.release()
    assert ha.calls == []


def test_the_token_does_not_follow_a_redirect():
    import urllib.request
    handler = calendars._NoRedirect()
    request = urllib.request.Request("http://ha.invalid:8123/api", headers={"Authorization": "Bearer secret"})
    assert handler.redirect_request(request, None, 302, "Found", {}, "http://elsewhere.invalid/") is None


def test_a_stored_event_the_rule_cannot_read_falls_back(ha, monkeypatch, caplog):
    monkeypatch.delenv("HA_URL")
    data = {"from": "2026-12-08", "until": "2027-02-09", "feiertage": ["x"], "familie": [{"summary": "Schulfrei (Ben)"}]}
    store.save_plugin(calendars.PLUGIN, data, NOW)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        assert calendars.load(NOW)(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}
    assert "cannot be used" in caplog.text


def test_an_answer_too_large_fails_the_read(monkeypatch):
    monkeypatch.setenv("HA_URL", "http://ha.invalid:8123")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "secret")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, limit):
            return b" " * limit

    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Response())
    with pytest.raises(ValueError, match="larger"):
        calendars.read_calendar("calendar.familie", NOW, NOW)


def test_no_proxy_carries_the_token(monkeypatch):
    import urllib.request
    monkeypatch.setenv("http_proxy", "http://proxy.invalid:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    def proxies(opener):
        return [h.proxies for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler) and h.proxies]
    assert proxies(urllib.request.build_opener())  # sanity: the default opener picks the proxy up
    assert not proxies(calendars.opener()) and not proxies(calendars.OPENER)
    assert any(isinstance(h, calendars._NoRedirect) for h in calendars.OPENER.handlers)


def test_an_event_without_a_title_is_kept_readable(ha, monkeypatch):
    events = dict(EVENTS, **{"calendar.familie": [{"summary": None, "start": {"date": "2026-12-24"}, "end": {"date": "2027-01-07"}},
                                                  *EVENTS["calendar.familie"]]})
    monkeypatch.setattr(calendars, "read_calendar", lambda entity, start, end: events[entity])
    types = calendars.load(NOW)
    assert types(date(2026, 12, 28)) == {"Ada": SCHOOL_HOLIDAYS, "Ben": SCHOOL_HOLIDAYS}  # from Weihnachtsferien


def test_an_extreme_stored_time_falls_back(ha, monkeypatch, caplog):
    monkeypatch.delenv("HA_URL")
    far = {"start": {"dateTime": "9999-12-31T23:30:00+00:00"}, "end": {"dateTime": "9999-12-31T23:45:00+00:00"},
           "summary": "Schulfrei (Ben)"}
    plan = {"rules": [{"type": "day-off", "calendar": "familie", "words": ["schulfrei"], "all_day": False}, {"type": "weekend", "weekdays": [6, 7]}]}
    use_house(monkeypatch, plan)
    store.save_plugin(calendars.PLUGIN, {"from": "2026-12-08", "until": "2027-02-10", "feiertage": [], "familie": [far]}, NOW)
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        assert calendars.load(NOW)(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}
    assert "OverflowError" in caplog.text


def test_a_read_error_after_a_good_refresh_keeps_the_row(ha, monkeypatch):
    calendars.load(NOW)
    real = store.plugin
    calls = []

    def flaky(plugin):
        calls.append(plugin)
        if len(calls) == 3:  # load's look, refresh's look, then the look after the refresh
            raise OSError("database is locked")
        return real(plugin)
    monkeypatch.setattr(store, "plugin", flaky)
    types = calendars.load(NOW + timedelta(hours=7))
    assert len(calls) == 3 and types(date(2026, 12, 10))["Ben"] == DAY_OFF


def test_a_request_never_waits_for_home_assistant(ha, monkeypatch):
    monkeypatch.setattr(calendars, "WAIT", False)
    started, release = threading.Event(), threading.Event()
    slow = calendars.read_calendar

    def fetch(entity, start, end):
        started.set()
        release.wait(5)
        return slow(entity, start, end)
    monkeypatch.setattr(calendars, "read_calendar", fetch)
    try:
        types = calendars.load(NOW)  # returns at once, with the weekday rule
        assert started.wait(5)
        assert types(date(2026, 12, 24)) == {"Ada": SCHOOL, "Ben": SCHOOL}
        calendars.load(NOW)  # a read is running: no second one
    finally:
        release.set()
    for _ in range(100):
        if calendars._reading.acquire(timeout=0.05):
            calendars._reading.release()
            break
    data, fetched_at = store.plugin(calendars.PLUGIN)
    today = datetime.now(daytype.TZ).date()  # the thread reads with the time it starts, not the request's
    assert data["from"] == (today - timedelta(days=1)).isoformat()
    assert abs(fetched_at - datetime.now(daytype.TZ)) < timedelta(minutes=1)


def test_a_thread_that_cannot_start_frees_the_read(ha, monkeypatch):
    monkeypatch.setattr(calendars, "WAIT", False)

    def refuse(self):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(threading.Thread, "start", refuse)
    assert calendars.load(NOW)(date(2026, 12, 10)) == {"Ada": SCHOOL, "Ben": SCHOOL}  # still answers
    assert calendars._reading.acquire(blocking=False)
    calendars._reading.release()
    calendars.load(NOW + timedelta(minutes=5))  # the 10-minute wait applies
    assert ha.calls == []


def test_a_trickling_answer_fails_at_the_deadline(monkeypatch):
    monkeypatch.setenv("HA_URL", "http://ha.invalid:8123")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "secret")
    clock = iter(range(0, 1000, 20))
    monkeypatch.setattr(http, "monotonic", lambda: next(clock))

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, limit):
            return b" "

    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Response())
    with pytest.raises(http.Offline):
        calendars.read_calendar("calendar.familie", NOW, NOW)


# --- #11: calendars and rules from the plan ---------------------------------------------------

ICAL_PLAN = {"calendars": [{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}],
             "rules": [{"type": "school-holidays", "calendar": "schule", "words": ["ferien"], "word_end": True}, {"type": "weekend", "weekdays": [6, 7]}],
             "children": ["Clara"]}


def test_an_ical_only_plan_counts_as_configured(monkeypatch):
    monkeypatch.delenv("HA_URL", raising=False)
    monkeypatch.delenv("HA_LONG_LIVED_TOKEN", raising=False)
    use_house(monkeypatch, ICAL_PLAN)
    assert not calendars.configured()
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://example.invalid/school.ics")
    assert calendars.configured()
    from wandbild import plugins
    plugin = {p.name: p for p in plugins.discover()}["calendars"]
    assert plugin.configured()


@pytest.mark.parametrize("source, message", [
    ({"name": "x", "kind": "ical", "url_env": "HA_LONG_LIVED_TOKEN"}, "env name starting WANDBILD_CAL_"),
    ({"name": "x", "kind": "caldav", "url_env": "WANDBILD_CAL_X", "user_env": "WANDBILD_CAL_U"}, "go together"),
    ({"name": "x", "kind": "ical"}, "url_env is required"),
    ({"name": "x", "kind": "ical", "url": "https://example.invalid"}, "unknown keys"),
    ({"name": "x", "kind": "ha", "entity": "sensor.x"}, "calendar.<id>"),
    ({"name": "x", "kind": "outlook"}, "kind must be"),
    ({"name": "failing", "kind": "ha", "entity": "calendar.x"}, "name must be"),
    ({"name": "Familie", "kind": "ha", "entity": "calendar.x"}, "name must be"),
])
def test_a_calendar_the_plugin_cannot_read_is_refused(source, message):
    with pytest.raises(ValueError, match=re.escape(message)):
        calendars.check_sources([source])
    with pytest.raises(ValueError, match="used twice"):
        calendars.check_sources([calendars.DEFAULT_SOURCES[0]] * 2)


def test_a_plan_with_a_bad_calendar_is_not_configured_and_says_why(monkeypatch, caplog):
    bad = dict(ICAL_PLAN, calendars=[{"name": "schule", "kind": "ical", "url_env": "HA_URL"}])
    use_house(monkeypatch, bad)
    monkeypatch.setenv("HA_URL", "http://ha.invalid")
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        assert not calendars.configured()
    assert "WANDBILD_CAL_" in caplog.text


def test_only_titles_a_rule_reads_are_stored(ha):
    calendars.load(NOW)
    data = store.plugin(calendars.PLUGIN)[0]
    stored = [e["summary"] for e in data["familie"]]
    assert "Elternabend" not in stored and stored == ["Schulfrei (Ben)", "Weihnachtsferien"]
    assert [e["summary"] for e in data["feiertage"]] == ["Mariä Empfängnis"]  # a rule without words keeps all


def test_a_rule_without_all_day_keeps_timed_events_of_its_calendar():
    timed = {"summary": "Feiertag", "start": {"dateTime": "2026-12-14T08:00:00+01:00"},
             "end": {"dateTime": "2026-12-14T12:00:00+01:00"}}
    assert calendars.keep("feiertage", [timed]) == []  # DEFAULT_RULES: all-day only, as the first version stored them
    loose = [{"type": "public-holiday", "calendar": "feiertage", "all_day": False}]
    assert calendars.keep("feiertage", [timed], loose) == [timed]
    assert calendars.keep("familie", [dict(timed, summary="Schulfrei (Ada)")]) == []
    assert calendars.keep("urlaub", [timed]) == []  # no rule reads it: nothing is stored


def test_more_events_than_the_cap_fail_that_calendar(monkeypatch):
    monkeypatch.setattr(calendars, "MAX_EVENTS", 2)
    holiday = {"summary": "Tag", "start": {"date": "2026-12-14"}, "end": {"date": "2026-12-15"}}
    with pytest.raises(ValueError, match="more than 2 events"):
        calendars.keep("feiertage", [holiday] * 3)


def test_the_plan_names_the_calendars_rules_and_children(ha, monkeypatch):
    plan = {"calendars": [{"name": "ferien", "kind": "ha", "entity": "calendar.familie"}],
            "rules": [{"type": "day-off", "calendar": "ferien", "words": ["schulfrei"], "child": True},
                      {"type": "weekend", "weekdays": [6, 7]}],
            "children": ["Ben"]}
    use_house(monkeypatch, plan)
    types = calendars.load(NOW)
    assert types(date(2026, 12, 10)) == {"Ben": DAY_OFF}
    assert types(date(2026, 12, 12)) == {"Ben": WEEKEND}
    assert [call[0] for call in ha.calls] == ["calendar.familie"]


ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\n"
    "BEGIN:VEVENT\r\nUID:1\r\nDTSTART;VALUE=DATE:20261214\r\nSUMMARY:Schulfrei (Cla\r\n ra)\r\n"
    "RRULE:FREQ=WEEKLY;COUNT=3\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:2\r\nDTSTART;TZID=Europe/Vienna:20261215T080000\r\n"
    "DTEND;TZID=Europe/Vienna:20261215T120000\r\nSUMMARY:Elternabend\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:3\r\nDTSTART:20261216T080000\r\nSUMMARY:Ohne Ende\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n")


class Answer:
    def __init__(self, body: bytes):
        self.parts = [body]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read1(self, *args):
        return self.parts.pop(0) if self.parts else b""


def test_ical_text_expands_recurrences_time_zones_and_folded_lines():
    found = calendars.parse_ical([ICS], NOW, NOW + timedelta(days=30))
    assert [(e["summary"], e["start"]) for e in found if e["summary"].startswith("Schulfrei")] == [
        ("Schulfrei (Clara)", {"date": "2026-12-14"}), ("Schulfrei (Clara)", {"date": "2026-12-21"}),
        ("Schulfrei (Clara)", {"date": "2026-12-28"})]
    assert found[0]["summary"] == "Schulfrei (Clara)" and found[0]["end"] == {"date": "2026-12-15"}  # a date without DTEND lasts one day
    timed = {e["summary"]: e for e in found}
    assert timed["Elternabend"]["start"] == {"dateTime": "2026-12-15T08:00:00+01:00"}
    assert timed["Ohne Ende"]["start"] == timed["Ohne Ende"]["end"] == {"dateTime": "2026-12-16T08:00:00+01:00"}


def test_an_ical_plan_reads_the_link_and_resolves_its_children(monkeypatch):
    store.migrate()
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)
    plan = {"calendars": [{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}],
            "rules": [{"type": "day-off", "calendar": "schule", "words": ["schulfrei"], "child": True}, {"type": "weekend", "weekdays": [6, 7]}],
            "children": ["Clara", "Max"]}
    use_house(monkeypatch, plan)
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://calendar.invalid/secret-token/basic.ics")
    seen = []
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: seen.append(request) or Answer(ICS.encode()))
    types = calendars.load(NOW)
    assert seen[0].full_url.endswith("basic.ics") and seen[0].get_method() == "GET"
    assert types(date(2026, 12, 21)) == {"Clara": "day-off", "Max": SCHOOL}
    data = store.plugin(calendars.PLUGIN)[0]
    assert [e["summary"] for e in data["schule"]] == ["Schulfrei (Clara)"] * 3  # Elternabend is never stored
    assert "secret-token" not in json.dumps(data)


def test_an_http_link_is_refused_and_its_url_is_never_logged(monkeypatch, caplog):
    store.migrate()
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)
    plan = {"calendars": [*calendars.DEFAULT_SOURCES, {"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}]}
    use_house(monkeypatch, plan)
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "http://calendar.invalid/secret-token.ics")
    monkeypatch.delenv("HA_URL", raising=False)
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: pytest.fail("no request in clear"))
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        calendars.load(NOW)
    assert "secret-token" not in caplog.text
    data = store.plugin(calendars.PLUGIN)[0]  # the only readable calendar failed: named, no events
    assert "schule" in data["failing"] and "schule" not in data


def test_caldav_sends_one_report_with_basic_auth_and_reads_the_calendar_data(monkeypatch):
    monkeypatch.setenv("WANDBILD_CAL_DAV", "https://dav.invalid/cal/family/")
    monkeypatch.setenv("WANDBILD_CAL_USER", "user")
    monkeypatch.setenv("WANDBILD_CAL_PASS", "pw")
    source = {"name": "dav", "kind": "caldav", "url_env": "WANDBILD_CAL_DAV",
              "user_env": "WANDBILD_CAL_USER", "password_env": "WANDBILD_CAL_PASS"}
    calendars.check_sources([source])
    escaped = ICS.replace("&", "&amp;").replace("<", "&lt;")
    multistatus = ('<?xml version="1.0"?><D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
                   f'<D:response><D:href>/cal/family/1.ics</D:href><D:propstat><D:prop><C:calendar-data>{escaped}'
                   '</C:calendar-data></D:prop></D:propstat></D:response></D:multistatus>')
    seen = []
    monkeypatch.setattr(calendars.OPENER, "open",
                        lambda request, timeout: seen.append(request) or Answer(multistatus.encode()))
    found = calendars.read(source, NOW, NOW + timedelta(days=30))
    request = seen[0]
    assert request.get_method() == "REPORT" and request.get_header("Depth") == "1"
    assert request.get_header("Authorization") == "Basic dXNlcjpwdw=="
    assert b'time-range start="20261209T040000Z"' in request.data
    assert len(found) == 5 and found[0]["summary"] == "Schulfrei (Clara)"


def test_a_too_large_ical_answer_fails(monkeypatch):
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://calendar.invalid/x.ics")
    monkeypatch.setattr(calendars, "ICAL_MAX_BYTES", 10)
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Answer(ICS.encode()))
    with pytest.raises(ValueError, match="schule: answer larger"):
        calendars.read({"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}, NOW, NOW)


def test_the_runner_status_names_a_failing_calendar_once_it_is_old(ha):
    from wandbild import plugins
    calendars.load(NOW)
    ha.down = {"calendar.familie"}
    later = NOW + timedelta(hours=7)
    calendars.load(later)
    plugin = {p.name: p for p in plugins.discover()}["calendars"]
    runner = plugins.Runner([plugin])
    part = runner.status_of(plugin, later)["failing"]
    assert part == [{"name": "familie", "fetched_at": NOW.isoformat(), "error": "OSError", "old": False}]
    assert runner.status_of(plugin, NOW + timedelta(hours=13))["failing"][0]["old"]


# --- #11 review round 1 --------------------------------------------------------------------------------------


def test_a_failing_calendar_is_tried_again_after_ten_minutes(ha):
    calendars.load(NOW)
    ha.down = {"calendar.familie"}
    later = NOW + timedelta(hours=7)
    calendars.load(later)
    calls = len(ha.calls)
    calendars.load(later + timedelta(minutes=9))
    assert len(ha.calls) == calls
    ha.down = set()
    calendars.load(later + timedelta(minutes=10))
    data, fetched_at = store.plugin(calendars.PLUGIN)
    assert data["failing"] == [] and fetched_at == later + timedelta(minutes=10)


def test_every_calendar_failing_is_recorded_with_the_old_time(ha, caplog):
    calendars.load(NOW)
    ha.down = {"calendar.familie", "calendar.feiertage"}
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        calendars.load(NOW + timedelta(hours=7))
    data, fetched_at = store.plugin(calendars.PLUGIN)
    assert fetched_at == NOW and data["failing"] == ["feiertage", "familie"]
    assert data["sources"]["familie"] == {"fetched_at": NOW.isoformat(), "error": "OSError", "from": "2026-12-08", "until": "2027-02-11"}
    assert (data["from"], data["until"]) == ("2026-12-08", "2027-02-11") and data["familie"]
    assert "every calendar failed: OSError, OSError" in caplog.text and "does not answer" not in caplog.text


def test_the_fetch_records_every_calendar_failing_and_keeps_the_runner_error(ha):
    calendars.load(NOW)
    ha.down = {"calendar.familie", "calendar.feiertage"}
    with pytest.raises(calendars.CalendarsDown):  # the runner records its error, never a success
        calendars.fetch({}, NOW + timedelta(hours=7))
    data, as_of = store.plugin(calendars.PLUGIN)
    assert as_of == NOW and data["failing"] == ["feiertage", "familie"] and data["familie"]


def test_a_secret_link_never_reaches_the_log_when_every_calendar_fails(monkeypatch, caplog):
    store.migrate()
    monkeypatch.setattr(calendars, "_last_failure", None)
    monkeypatch.setattr(calendars, "WAIT", True)
    plan = {"calendars": [{"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}],
            "rules": [{"type": "day-off", "calendar": "schule"}, {"type": "weekend", "weekdays": [6, 7]}]}
    use_house(monkeypatch, plan)
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://user:secret-pass@calendar.invalid/x.ics")

    def leaky(request, timeout):
        raise ValueError(f"cannot open {request.full_url}")
    monkeypatch.setattr(calendars.OPENER, "open", leaky)
    with caplog.at_level(logging.WARNING):
        calendars.load(NOW)
        with pytest.raises(calendars.CalendarsDown) as failure:
            calendars.fetch({}, NOW + timedelta(hours=4))
    assert "secret-pass" not in caplog.text and "secret-pass" not in str(failure.value)


def test_custom_children_get_the_weekday_rule_under_their_own_names(ha, monkeypatch):
    use_house(monkeypatch, {"children": ["Clara", "Max"]})
    types = calendars.load(NOW)
    assert set(types(date(2027, 6, 1))) == {"Clara", "Max"}  # outside the window: the weekday rule
    assert set(types(date(2026, 12, 10))) == {"Clara", "Max"}


@pytest.mark.parametrize("plan", [{"rules": True}, {"calendars": {}}, {"calendars": [1]}, [1]])
def test_a_malformed_plan_is_refused_and_never_stops_the_runner(plan, monkeypatch, caplog):
    use_house(monkeypatch, plan)
    monkeypatch.setenv("HA_URL", "http://ha.invalid")
    monkeypatch.setenv("HA_LONG_LIVED_TOKEN", "x")
    with pytest.raises(ValueError):
        calendars.config()
    with caplog.at_level(logging.WARNING, logger="wandbild.calendars"):
        configured = calendars.configured()
        types = calendars.lookup(None, calendars.DEFAULT_WEEKDAYS)(date(2026, 12, 12))
    assert types == {"Ada": WEEKEND, "Ben": WEEKEND}
    assert configured is False


def test_a_minutely_entry_fails_the_calendar_not_the_app(monkeypatch):
    monkeypatch.setattr(calendars, "MAX_OCCURRENCES", 500)
    minutely = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\nBEGIN:VEVENT\r\nUID:m\r\n"
                "DTSTART:20261209T000000Z\r\nDTEND:20261209T000030Z\r\nSUMMARY:x\r\nRRULE:FREQ=MINUTELY\r\n"
                "END:VEVENT\r\nEND:VCALENDAR\r\n")
    with pytest.raises(ValueError, match="more than 500 entries"):
        calendars.parse_ical([minutely], NOW, NOW + timedelta(days=65))


def test_a_plan_calendar_missing_from_the_row_is_read_again(ha, monkeypatch):
    calendars.load(NOW)
    plan = {"calendars": [*calendars.DEFAULT_SOURCES, {"name": "schule", "kind": "ha", "entity": "calendar.schule"}]}
    use_house(monkeypatch, plan)
    EVENTS["calendar.schule"] = []
    try:
        calendars.load(NOW + timedelta(minutes=1))
    finally:
        del EVENTS["calendar.schule"]
    assert "schule" in store.plugin(calendars.PLUGIN)[0]


# --- #11 review round 2 --------------------------------------------------------------------------------------


def test_a_calendar_that_never_answered_gives_the_weekday_rule_not_no_holidays(ha):
    ha.down = {"calendar.familie"}
    weekdays = ["School day"] * 4 + ["Free day"] * 3  # Friday free in the playlist's table
    types = calendars.load(NOW, weekdays=weekdays)
    data = store.plugin(calendars.PLUGIN)[0]
    assert data["failing"] == ["familie"] and "familie" not in data and data["feiertage"]
    assert types(date(2026, 12, 11)) == {"Ada": WEEKEND, "Ben": WEEKEND}  # the table, not "no holidays"
    assert types(date(2026, 12, 8)) == {"Ada": daytype.PUBLIC_HOLIDAY, "Ben": daytype.PUBLIC_HOLIDAY}  # feiertage holds
    assert types(date(2026, 12, 9)) == {"Ada": SCHOOL, "Ben": SCHOOL}  # the table's School day
    assert calendars.covers(data, date(2026, 12, 8), calendars.DEFAULT_SOURCES)


def test_a_failing_calendar_s_old_events_cover_only_their_own_window(ha):
    calendars.load(NOW)
    ha.down = {"calendar.familie"}
    later = NOW + timedelta(days=3)
    types = calendars.load(later, weekdays=["School day"] * 4 + ["Free day"] * 3)
    data = store.plugin(calendars.PLUGIN)[0]
    assert data["sources"]["familie"]["until"] == "2027-02-11" and data["until"] == "2027-02-14"
    assert types(date(2027, 2, 12)) == {"Ada": WEEKEND, "Ben": WEEKEND}  # past familie's window: the table


def test_a_rule_change_reads_a_fresh_row_again(ha, monkeypatch):
    calendars.load(NOW)
    calls = len(ha.calls)
    calendars.load(NOW + timedelta(minutes=1))
    assert len(ha.calls) == calls  # fresh and the same plan: no read
    rules = [dict(rule) for rule in daytype.DEFAULT_RULES]
    rules[1]["words"] = ["ferien", "urlaub"]
    use_house(monkeypatch, {"rules": rules})
    calendars.load(NOW + timedelta(minutes=2))
    assert len(ha.calls) == calls + 2


@pytest.mark.parametrize("rules, message", [
    ([{"type": "day-off", "calendar": "familie"}], "Saturday"),
    ([{"type": "weekend", "weekdays": [6]}], "Saturday"),
    ([{"type": "weekend", "weekdays": [6, 7], "calendar": "familie"}], "Saturday"),
])
def test_rules_without_a_weekend_are_refused(rules, message):
    with pytest.raises(ValueError, match=message):
        daytype.check_rules(rules, {"familie"})


def test_at_most_four_calendars_and_the_row_keys_are_not_calendar_names():
    five = [{"name": f"c{n}", "kind": "ha", "entity": f"calendar.c{n}"} for n in range(5)]
    with pytest.raises(ValueError, match="at most 4"):
        calendars.check_sources(five)
    for name in ("fetched_at", "plan"):
        with pytest.raises(ValueError, match="name must be"):
            calendars.check_sources([{"name": name, "kind": "ha", "entity": "calendar.x"}])


def test_an_entry_with_a_date_start_and_a_time_end_is_left_out():
    mixed = {"summary": "x", "start": {"dateTime": "2026-12-10T08:00:00+01:00"}, "end": {"date": "2026-12-11"}}
    good = {"summary": "y", "start": {"date": "2026-12-12"}, "end": {"date": "2026-12-13"}}
    assert calendars.keep("feiertage", [mixed, good]) == [good]


def test_the_entry_cap_counts_every_caldav_text(monkeypatch):
    monkeypatch.setattr(calendars, "MAX_OCCURRENCES", 3)
    one = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:t\r\nBEGIN:VEVENT\r\nUID:{n}\r\nDTSTART;VALUE=DATE:2026121{n}\r\n"
           "SUMMARY:x\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    with pytest.raises(ValueError, match="more than 3 entries"):
        calendars.parse_ical([one.format(n=n) for n in range(4)], NOW, NOW + timedelta(days=30))


def test_ical_sends_basic_auth_when_the_plan_names_a_user(monkeypatch):
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://calendar.invalid/x.ics")
    monkeypatch.setenv("WANDBILD_CAL_USER", "user")
    monkeypatch.setenv("WANDBILD_CAL_PASS", "pw")
    seen = []
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: seen.append(request) or Answer(ICS.encode()))
    calendars.read({"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE",
                    "user_env": "WANDBILD_CAL_USER", "password_env": "WANDBILD_CAL_PASS"}, NOW, NOW + timedelta(days=30))
    assert seen[0].get_header("Authorization") == "Basic dXNlcjpwdw=="


def test_the_runner_status_reads_a_failing_time_without_a_zone():
    from wandbild import plugins
    data = {"failing": ["familie"], "sources": {"familie": {"fetched_at": "2026-12-07T05:00:00", "error": "OSError"}}}
    [found] = plugins._failing(data, NOW, timedelta(hours=12))
    assert found["old"] and found["fetched_at"] is None  # read as unknown, never a TypeError


# --- #11 review round 4 --------------------------------------------------------------------------------------


def test_an_answer_that_is_no_calendar_fails_instead_of_storing_nothing(monkeypatch):
    monkeypatch.setenv("WANDBILD_CAL_SCHULE", "https://calendar.invalid/x.ics")
    source = {"name": "schule", "kind": "ical", "url_env": "WANDBILD_CAL_SCHULE"}
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Answer(b"<html>Sign in</html>"))
    with pytest.raises(ValueError, match="not an iCal calendar"):
        calendars.read(source, NOW, NOW + timedelta(days=30))
    dav = dict(source, kind="caldav")
    missing = ('<?xml version="1.0"?><D:multistatus xmlns:D="DAV:"><D:response><D:href>/1.ics</D:href>'
               '<D:propstat><D:prop/><D:status>HTTP/1.1 404 Not Found</D:status></D:propstat></D:response>'
               '</D:multistatus>')
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Answer(missing.encode()))
    with pytest.raises(ValueError, match="no calendar data"):
        calendars.read(dav, NOW, NOW + timedelta(days=30))
    empty = '<?xml version="1.0"?><D:multistatus xmlns:D="DAV:"></D:multistatus>'
    monkeypatch.setattr(calendars.OPENER, "open", lambda request, timeout: Answer(empty.encode()))
    assert calendars.read(dav, NOW, NOW + timedelta(days=30)) == []  # no entries in the window: a real answer


def test_a_calendar_no_rule_reads_never_changes_a_day_type(ha, monkeypatch):
    plan = {"calendars": [*calendars.DEFAULT_SOURCES, {"name": "urlaub", "kind": "ha", "entity": "calendar.urlaub"}]}
    use_house(monkeypatch, plan)
    ha.down = {"calendar.urlaub"}
    types = calendars.load(NOW, weekdays=["School day"] * 4 + ["Free day"] * 3)
    assert types(date(2026, 12, 11)) == {"Ada": SCHOOL, "Ben": SCHOOL}  # a covered Friday, no rule matched


def test_an_entry_with_a_time_start_and_a_date_end_is_left_out_too():
    mixed = {"summary": "x", "start": {"date": "2026-12-10"}, "end": {"dateTime": "2026-12-11T08:00:00+01:00"}}
    assert calendars.keep("feiertage", [mixed]) == []


def test_the_children_are_the_people_of_kind_child_and_none_means_free_days(monkeypatch, tmp_path):
    from wandbild import people
    monkeypatch.setattr(calendars, "children", REAL_CHILDREN)  # not the sample household of the other tests
    monkeypatch.setenv("APP_DB", str(tmp_path / "w.db"))
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    store.migrate()
    assert calendars.children() == () and calendars.config()[2] == ()
    for name, kind in (("Clara", "child"), ("Mama", "adult"), ("Max", "child"), ("Clara", "child")):
        people.create({"name": name, "kind": kind})
    assert calendars.children() == ("Clara", "Max")  # adults are not children; a repeated name counts once
    assert calendars.lookup(None, ["School day"] * 7)(date(2026, 12, 9)) == {"Clara": SCHOOL, "Max": SCHOOL}
