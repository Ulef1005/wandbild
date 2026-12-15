"""Reads the calendars the day-type rules name and keeps the last good data of each (#11).

The calendars and the ordered day-type rules come from the house's `daytypes` row (`calendars`, `rules`); without
one the plug-in uses the default configuration: calendar.feiertage and calendar.familie from Home Assistant and
daytype.DEFAULT_RULES. The children are the people of kind child. A calendar is Home Assistant (`entity`), an iCal link or
CalDAV (`url_env`, an env name starting WANDBILD_CAL_: the link is a secret and never stored in the row).

One plugin_data row, `calendars`, holds per calendar the events the rules read (only those: a title no rule
matches is never stored), from yesterday to 63 days ahead (the Evening rule looks one day past the last day
shown, and a row may be used up to 6 hours after midnight), plus `sources` (each calendar's own fetched_at and
error) and `failing` (the calendars whose last read failed). A failing calendar keeps its last good events; when
every calendar fails nothing is written, so a failed read never replaces good data with nothing. Data older
than 6 hours is read again on use; after a failure the next try waits 10 minutes. When no calendar is set up
nothing is read, and days without data fall back to the rules alone.

It is also a plug-in: with APP_PLUGINS=1 the runner reads it every 6 hours as well, through fetch(), and its
data counts as old after 12. `wandbild.calendars` is this module under its old name.
"""
import base64
import hashlib
import json
import logging
import re
import threading
import urllib.parse
import urllib.request
from datetime import UTC, date, datetime, time, timedelta

from ... import artrules, config_store, daytype, people, selection, store
from .. import http

log = logging.getLogger("wandbild.calendars")

CALENDARS = {"feiertage": "calendar.feiertage", "familie": "calendar.familie"}  # the default plan's
DEFAULT_SOURCES = tuple({"name": name, "kind": "ha", "entity": entity} for name, entity in CALENDARS.items())
KINDS = ("ha", "ical", "caldav")
ENV_NAME = re.compile(r"WANDBILD_CAL_[A-Z0-9_]+")  # a plan may name only these: never HA_LONG_LIVED_TOKEN as a URL
CALENDAR_NAME = re.compile(r"[a-z][a-z0-9-]{0,31}")
RESERVED = {"from", "until", "sources", "failing", "plan", "fetched_at"}  # the row's own keys
ENV_KEYS = ("url_env", "user_env", "password_env")
MAX_EVENTS = 2000  # per calendar, after the title filter
MAX_OCCURRENCES = 20_000  # per calendar, before it: a FREQ=MINUTELY entry fails the calendar, not the app
MAX_CALENDARS = 4  # READ_ALL counts four, one after the other
ICAL_MAX_BYTES = 5_000_000  # an iCal feed holds its whole history
PLUGIN = "calendars"
FRESH = timedelta(hours=6)
RETRY = timedelta(minutes=10)
DAYS = 60
READ_TIMEOUT = 30  # seconds per calendar, the whole answer; the family calendar took 7.5 to 10 s live (2026-12-09)
WAIT = False  # the read runs beside the request; tests set True to read in the call

# The plug-in: the runner's reads, beside the reads on use below. plugin.json holds the interval (FRESH) and the
# timeout, which is READ_ALL (a test keeps them equal).
READ_ALL = MAX_CALENDARS * 2 * READ_TIMEOUT + 15  # one after the other; a body's deadline is checked between
# receives, so one calendar can take up to twice READ_TIMEOUT

_last_failure: datetime | None = None
_reading = threading.Lock()  # one read at a time; others use the data there is
_testing = threading.Lock()  # one test read at a time (POST /calendars/test); it never blocks the plug-in's read


class TestBusy(Exception):
    """A test read is already running."""
    __test__ = False  # pytest: not a test class


def check_sources(sources) -> None:
    """Refuse calendars the plug-in cannot read, with a message naming the calendar."""
    if not isinstance(sources, (list, tuple)) or not sources:
        raise ValueError("calendars: a list of at least one calendar is required")
    if len(sources) > MAX_CALENDARS:
        raise ValueError(f"calendars: at most {MAX_CALENDARS}")
    seen = set()
    for number, source in enumerate(sources, 1):
        if not isinstance(source, dict):
            raise ValueError(f"calendar {number}: an object is required")
        name = source.get("name")
        if not isinstance(name, str) or not CALENDAR_NAME.fullmatch(name) or name in RESERVED:
            raise ValueError(f"calendar {number}: name must be lowercase letters, digits or -, "
                             f"not {sorted(RESERVED)}")
        if name in seen:
            raise ValueError(f"calendar {name}: the name is used twice")
        seen.add(name)
        kind = source.get("kind")
        if kind not in KINDS:
            raise ValueError(f"calendar {name}: kind must be one of {list(KINDS)}")
        allowed = {"name", "kind"} | ({"entity"} if kind == "ha" else set(ENV_KEYS))
        if unknown := set(source) - allowed:
            raise ValueError(f"calendar {name}: unknown keys {sorted(unknown)}")
        if kind == "ha":
            if not isinstance(source.get("entity"), str) or not re.fullmatch(r"calendar\.[a-z0-9_]+", source["entity"]):
                raise ValueError(f"calendar {name}: entity must be a calendar.<id>")
            continue
        if "url_env" not in source:
            raise ValueError(f"calendar {name}: url_env is required")
        for key in ENV_KEYS:
            if key in source and not (isinstance(source[key], str) and ENV_NAME.fullmatch(source[key])):
                raise ValueError(f"calendar {name}: {key} must be an env name starting WANDBILD_CAL_")
        if ("user_env" in source) != ("password_env" in source):
            raise ValueError(f"calendar {name}: user_env and password_env go together")


def children() -> tuple:
    """The children of the household: the people of kind child, in the order they were added (#11). With none, no
    child has a day type and every day is a free day."""
    names = []
    for person in people.listing():
        if person["kind"] == "child" and person["name"] not in names:
            names.append(person["name"])
    return tuple(names)


def check_config(house: object) -> tuple[tuple, tuple]:
    """(calendars, rules) of a house row, each checked; the defaults for a key it does not have. ValueError for one
    the plug-in cannot read."""
    if not isinstance(house, dict):
        raise ValueError("the day-type rules are not an object")
    for key in ("calendars", "rules"):
        if house.get(key) is not None and not isinstance(house[key], list):
            raise ValueError(f"{key}: a list is required")
    sources = tuple(house.get("calendars") or DEFAULT_SOURCES)
    rules = tuple(house.get("rules") or daytype.DEFAULT_RULES)
    check_sources(sources)
    daytype.check_rules(rules, {source["name"] for source in sources})
    return sources, rules


def config(house: dict | None = None) -> tuple[tuple, tuple, tuple]:
    """(calendars, rules, children), each checked. The calendars and rules are the house's, from the store (one row,
    the defaults for a key it does not have); the children come from People."""
    if house is None:
        try:
            house = store.house_rules()
        except Exception as error:  # noqa: BLE001 - no row readable: the default configuration
            log.warning("day-type rules not read, defaults used: %s", type(error).__name__)
            house = {}
    sources, rules = check_config(house)
    try:
        kids = children()
    except Exception as error:  # noqa: BLE001 - People unreadable: no child has a type, the rules still check
        log.warning("people not read, no children: %s", type(error).__name__)
        kids = ()
    return sources, rules, kids


def ready(source: dict) -> bool:
    """Whether the env holds what this calendar needs."""
    if source["kind"] == "ha":
        return bool(config_store.get("HA_URL") and config_store.get("HA_LONG_LIVED_TOKEN"))
    return all(config_store.get(source[key]) for key in ENV_KEYS if key in source)


def secret_values() -> list[str]:
    """The stored values of the secrets the plan's calendars name (link, user, password), to cut them from an error text."""
    try:
        sources = config()[0]
    except Exception:  # noqa: BLE001 - a bad plan names none
        return []
    return [value for source in sources for key in ENV_KEYS if key in source for value in [config_store.get(source[key])] if value]


def configured() -> bool:
    """At least one calendar of the plan can be read (Plugin.configured asks this module, #11)."""
    try:
        sources = config()[0]
    except Exception as error:  # noqa: BLE001 - a bad plan never stops the runner's other plug-ins
        log.warning("calendars not set up: %s: %s", type(error).__name__, error)
        return False
    return any(ready(source) for source in sources)


# The careful HTTP path lives in plugins/http.py (#96); these names stay for the tests and older imports.
_NoRedirect, opener, OPENER, MAX_BYTES = http._NoRedirect, http.opener, http.OPENER, http.MAX_BYTES


def _body(request: urllib.request.Request, label: str, limit: int | None = None) -> bytes:
    """The whole answer, within MAX_BYTES (or `limit`) and READ_TIMEOUT, one attempt (READ_ALL counts no retries);
    `label` names it in errors (never a secret URL)."""
    return http.request(request, label=label, timeout=READ_TIMEOUT, limit=limit or MAX_BYTES, retries=0,
                        keep=False)  # a feed's titles are filtered before anything is kept


def read_calendar(entity: str, start: datetime, end: datetime) -> list[dict]:
    """The events of one calendar from Home Assistant's REST API; raises on any failure."""
    query = urllib.parse.urlencode({"start": start.astimezone(UTC).isoformat(), "end": end.astimezone(UTC).isoformat()})
    request = urllib.request.Request(
        f"{(config_store.get('HA_URL') or '').rstrip('/')}/api/calendars/{entity}?{query}",
        headers={"Authorization": f"Bearer {config_store.get('HA_LONG_LIVED_TOKEN') or ''}"})
    events = json.loads(_body(request, entity))
    if not isinstance(events, list):
        raise ValueError(f"{entity}: expected a list of events")
    return events


def _https(source: dict) -> str:
    url = (config_store.get(source["url_env"]) or "").strip()
    if not url:
        raise ValueError(f"{source['name']}: the calendar link is not set")
    if urllib.parse.urlsplit(url).scheme != "https":  # the link or the password must not cross the network in clear
        raise ValueError(f"{source['name']}: the calendar link must start https://")
    return url


def _when(value) -> dict:
    """A parsed DTSTART/DTEND in Home Assistant's shape; a floating time is local time (Europe/Vienna)."""
    if isinstance(value, datetime):
        moment = value.replace(tzinfo=daytype.TZ) if value.tzinfo is None else value
        return {"dateTime": moment.isoformat()}
    if isinstance(value, date):
        return {"date": value.isoformat()}
    raise ValueError("an event without a start")


def _moment(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=daytype.TZ) if value.tzinfo is None else value
    return datetime.combine(value, time(0), daytype.TZ)


def _basic(source: dict) -> dict:
    if "user_env" not in source:
        return {}
    pair = f"{config_store.get(source['user_env']) or ''}:{config_store.get(source['password_env']) or ''}".encode()
    return {"Authorization": "Basic " + base64.b64encode(pair).decode()}


def parse_ical(texts, start: datetime, end: datetime) -> list[dict]:
    """The events of iCalendar texts from `start` to `end`, recurring ones expanded (RRULE, TZID, line folding),
    in Home Assistant's shape. Imported here, so the app starts without the parser until a calendar needs it."""
    import icalendar
    import recurring_ical_events
    found = []
    count = 0
    for text in texts:  # CalDAV gives one text per entry: the cap counts them all
        calendar = icalendar.Calendar.from_ical(text)
        for event in recurring_ical_events.of(calendar).after(start):  # in start order, lazily
            count += 1
            if count > MAX_OCCURRENCES:
                raise ValueError(f"more than {MAX_OCCURRENCES} entries in the window")
            first = event.start
            if _moment(first) >= end:
                break
            last = event.end if event.get("DTEND") or event.get("DURATION") else None
            if last is None:  # RFC 5545: a date lasts one day, a time is a moment
                last = first + timedelta(days=1) if not isinstance(first, datetime) else first
            found.append({"summary": str(event.get("SUMMARY") or ""), "start": _when(first), "end": _when(last)})
    return found


def read_ical(source: dict, start: datetime, end: datetime) -> list[dict]:
    """An iCal link (#109b): one GET through OPENER, the same bounds as Home Assistant's read."""
    request = urllib.request.Request(_https(source), headers={"Accept": "text/calendar", **_basic(source)})
    body = _body(request, source["name"], ICAL_MAX_BYTES)
    if b"BEGIN:VCALENDAR" not in body[:4096].upper():  # an error page is no calendar: never "no entries"
        raise ValueError(f"{source['name']}: the answer is not an iCal calendar")
    return parse_ical([body], start, end)


CALDAV_QUERY = """<?xml version="1.0" encoding="utf-8"?>
<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">
 <D:prop><C:calendar-data/></D:prop>
 <C:filter><C:comp-filter name="VCALENDAR"><C:comp-filter name="VEVENT">
  <C:time-range start="{start}" end="{end}"/>
 </C:comp-filter></C:comp-filter></C:filter>
</C:calendar-query>"""


def read_caldav(source: dict, start: datetime, end: datetime) -> list[dict]:
    """A CalDAV calendar (#109b): one REPORT calendar-query for the window through OPENER; the server's iCal texts
    are expanded here, so a server that does not expand recurrences still gives every day."""
    import xml.etree.ElementTree as ElementTree
    stamp = "%Y%m%dT%H%M%SZ"
    body = CALDAV_QUERY.format(start=start.astimezone(UTC).strftime(stamp), end=end.astimezone(UTC).strftime(stamp))
    headers = {"Depth": "1", "Content-Type": "application/xml; charset=utf-8", **_basic(source)}
    request = urllib.request.Request(_https(source), data=body.encode(), headers=headers, method="REPORT")
    answer = ElementTree.fromstring(_body(request, source["name"], ICAL_MAX_BYTES))
    if answer.tag != "{DAV:}multistatus":
        raise ValueError(f"{source['name']}: the answer is not a CalDAV multistatus")
    texts = [element.text for element in answer.iter("{urn:ietf:params:xml:ns:caldav}calendar-data") if element.text]
    if any(True for _ in answer.iter("{DAV:}response")) and not texts:  # entries, but none readable: a failure
        raise ValueError(f"{source['name']}: the server named entries but gave no calendar data")
    return parse_ical(texts, start, end)


def watched() -> tuple[str, ...] | None:
    """The entry titles the art rules name (derived, never typed): besides what the day-type rules read, only these
    titles are stored. None when the store cannot be read: nothing is then decided from the list."""
    try:
        return artrules.entry_titles()
    except Exception as error:  # noqa: BLE001
        log.warning("art rules not read for calendar titles: %s", type(error).__name__)
        return None


def keep(name: str, events: list[dict], rules=daytype.DEFAULT_RULES, titles=()) -> list[dict]:
    """Only what a rule on this calendar reads (#11): a rule without words keeps the calendar's events, one with
    words only the events whose title matches; timed events only for a rule with all_day false. Private titles
    no rule matches are never stored. `titles` are the normalised entry titles art rules name: an entry of one of
    them is kept as well, whatever its calendar or kind (the day-type rules still filter what they read)."""
    mine = [rule for rule in rules if rule.get("calendar") == name]
    kept = []
    for event in events:
        if not isinstance(event, dict):
            raise ValueError(f"{name}: an event is not an object")
        if not isinstance(event.get("start"), dict) or not isinstance(event.get("end"), dict) \
                or ("date" in event["start"]) != ("date" in event["end"]):
            log.warning("calendar %s: an entry with a date start and a time end, or the reverse, left out", name)
            continue
        if not any((not rule.get("all_day", True) or daytype.all_day(event))
                   and ("words" not in rule or daytype._words(rule).search(daytype.title(event))) for rule in mine) \
                and selection.norm_title(daytype.title(event)) not in titles:
            continue
        try:
            daytype.day_of(event, "start")  # a date the rules cannot read fails this calendar, not a later preview
            daytype.day_of(event, "end")
        except (ValueError, KeyError, TypeError):
            if any((not rule.get("all_day", True) or daytype.all_day(event))
                   and ("words" not in rule or daytype._words(rule).search(daytype.title(event))) for rule in mine):
                raise
            log.warning("calendar %s: an entry named by an art rule with an unreadable date left out", name)
            continue
        kept.append({"start": event["start"], "end": event["end"], "summary": daytype.title(event)})
    if len(kept) > MAX_EVENTS:
        raise ValueError(f"{name}: more than {MAX_EVENTS} events")
    return kept


def fingerprint(sources, rules, titles=()) -> str:
    """What a row was read for: a plan with other calendars or rules, or other art-rule titles, reads again (env
    names only, no secret). Without titles the value is what it was before they existed."""
    text = json.dumps([list(sources), list(rules)] + ([list(titles)] if titles else []), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def read(source: dict, start: datetime, end: datetime) -> list[dict]:
    """One calendar's events in Home Assistant's shape; raises on any failure."""
    if not ready(source):
        raise LookupError(f"{source['name']}: not set up")
    if source["kind"] == "ha":
        return read_calendar(source["entity"], start, end)
    if source["kind"] == "ical":
        return read_ical(source, start, end)
    return read_caldav(source, start, end)


def _kind(error: Exception) -> str:
    return type(error).__name__  # never the text: it may name a URL


class CalendarsDown(Exception):
    """Every calendar failed. Its text holds the error kinds only (a link may be a secret); `row` is the last good
    data with every calendar marked failing, or a row with no events when there was none."""

    def __init__(self, kinds: list[str], row: dict, old: bool):
        super().__init__("every calendar failed: " + ", ".join(kinds))
        self.row = row
        self.old = old  # the row holds the last good events: store it with their time, not now


def window(now: datetime) -> tuple[datetime, datetime]:
    """What a read asks for: yesterday to today + 63 (a day of margin past the Evening rule)."""
    start = datetime.combine(now.astimezone(daytype.TZ).date() - timedelta(days=1), time(0), daytype.TZ)
    return start, start + timedelta(days=DAYS + 5)


def _test_error(error: Exception) -> str:
    """The kind of a failed test read, never its text (a link may be a secret)."""
    if isinstance(error, LookupError) and not isinstance(error, KeyError):  # a KeyError is a parser's, not "not set up"
        return "NotSet"
    if isinstance(error, http.FetchError):
        return type(error).__name__
    if isinstance(error, OSError):  # a socket or TLS failure that http.request did not wrap: the network, not the answer
        return "Offline"
    if isinstance(error, ValueError) and "link is not set" in str(error):
        return "NotSet"
    if isinstance(error, ValueError) and "must start https" in str(error):
        return "NotHttps"
    return "BadAnswer"


def test(name: str, now: datetime | None = None) -> dict:
    """Reads one calendar of the house now and counts what it holds in the read window, before any rule filter:
    `{at, ok, entries, from, to, error}`, from and to the first and last entry's start date (null at none), never a
    title. Writes nothing: no plug-in row, no retry timer, no setting. KeyError for a name the house has not."""
    now = local(now)
    sources = check_config(store.house_rules())[0]  # not config(): a store that cannot be read must not look like "no such calendar"
    source = next((item for item in sources if item["name"] == name), None)
    if source is None:
        raise KeyError(name)
    answer = {"at": now.isoformat(), "ok": False, "entries": 0, "from": None, "to": None, "error": None}
    if not _testing.acquire(blocking=False):  # one test read at a time: each holds a worker for up to a minute
        raise TestBusy("a test read is already running")
    try:
        events = read(source, *window(now))
        days = sorted(daytype.day_of(event, "start") for event in events)
    except Exception as error:  # noqa: BLE001 - every failure is an answer of its own kind
        log.warning("calendar %s test read failed: %s", name, _test_error(error))
        return {**answer, "error": _test_error(error)}
    finally:
        _testing.release()
    return {**answer, "ok": True, "entries": len(events), "from": days[0].isoformat() if days else None,
            "to": days[-1].isoformat() if days else None}


def collect(now: datetime, previous: dict | None = None, house: dict | None = None) -> dict:
    """Every calendar, in the row's shape. A failing calendar keeps its events from `previous` and is listed in
    `failing`; raises when every calendar fails."""
    sources, rules, _ = config(house)
    titles = watched()
    if titles is None:
        raise ValueError("the art rules could not be read: the calendars are not read now")  # refresh() keeps the last good row
    previous = previous if usable(previous) else {}
    known = previous.get("sources") if isinstance(previous.get("sources"), dict) else {}
    start, end = window(now)
    row = {"from": start.date().isoformat(), "until": end.date().isoformat(), "sources": {}, "failing": [],
           "plan": fingerprint(sources, rules, titles)}
    errors = []
    had = False
    for source in sources:
        name = source["name"]
        try:
            row[name] = keep(name, read(source, start, end), rules, titles)
            row["sources"][name] = {"fetched_at": now.isoformat(), "error": None,
                                    "from": row["from"], "until": row["until"]}
        except Exception as error:  # noqa: BLE001 - one calendar's failure keeps its last good events
            errors.append(error)
            old = previous.get(name)
            had = had or isinstance(old, list)
            if isinstance(old, list):
                try:  # its last good entries, without a title that no rule names any more
                    row[name] = keep(name, old, rules, titles)
                except Exception:  # noqa: BLE001 - a stored entry keep() cannot read: the old list as it was
                    row[name] = old  # a calendar that never answered has no key: lookup() then uses the rules alone
            before = known.get(name) if isinstance(known.get(name), dict) else {}
            fetched = before.get("fetched_at") if before else (previous.get("fetched_at") if old is not None else None)
            row["sources"][name] = {"fetched_at": fetched, "error": _kind(error)}
            if isinstance(old, list):  # its events cover the window they were read for, not the new one
                row["sources"][name]["from"] = before.get("from") or previous["from"]
                row["sources"][name]["until"] = before.get("until") or previous["until"]
            row["failing"].append(name)
            log.warning("calendar %s not read, last good events kept: %s", name, _kind(error))
    if len(errors) == len(sources):  # nothing new: the last good row, every calendar failing, its own window kept
        kept = {**row, "from": previous["from"], "until": previous["until"]} if had else row
        raise CalendarsDown([_kind(error) for error in errors], kept, had)
    return row


def fetch(settings: dict, now: datetime) -> dict:
    """The plug-in's fetch: the runner stores what it returns. It waits for a read on use, never runs beside
    one, so Home Assistant is asked once."""
    global _last_failure
    before = stored()
    if not _reading.acquire(timeout=READ_ALL):
        raise TimeoutError("a read on use is still running")
    try:
        row = stored()
        fresh = row and local(now) - row[1] < FRESH / 2  # a read on use just saved: keep it, never read twice
        if row and (fresh or (before is not None and row[1] > before[1])):
            return row
        try:
            data = collect(local(now), _with_time(row))
        except CalendarsDown as failure:
            _last_failure = local(now)  # a read on use waits its 10 minutes after the runner's failure too
            _record(failure, row, local(now))
            raise  # the runner keeps its error: every calendar failed
        except Exception:
            _last_failure = local(now)
            raise
        _last_failure = local(now) if isinstance(data, dict) and data.get("failing") else None
        return data
    finally:
        _reading.release()


def refresh(now: datetime) -> bool:
    """Read both calendars and store them; on any failure log it, keep the old row and return False."""
    global _last_failure
    try:
        before = stored()
        data = collect(now, _with_time(before))
        store.save_plugin(PLUGIN, data, now)
    except CalendarsDown as failure:
        _last_failure = now
        log.warning("calendar read failed, last good data kept: %s", failure)
        _record(failure, before, now)
        return False
    except Exception as error:  # noqa: BLE001 - any failure, the store's included, keeps the last good data
        _last_failure = now
        log.warning("calendar read failed, last good data kept: %s: %s", type(error).__name__, error)  # not a read: no link
        return False
    _last_failure = now if data["failing"] else None  # a failing calendar is tried again after 10 minutes
    return True


def _record(failure: CalendarsDown, before, now: datetime) -> None:
    """Store the failing calendars: the last good events with their own time, or, with none, a row without events,
    which lookup() reads as the rules alone."""
    try:
        store.save_plugin(PLUGIN, failure.row, before[1] if failure.old and before else now)
    except Exception as error:  # noqa: BLE001
        log.warning("failing calendars not recorded: %s", type(error).__name__)


def _with_time(row) -> dict | None:
    """A stored row with its fetched_at, so an old row (before #11, without `sources`) still dates its events."""
    if not row or not isinstance(row[0], dict):
        return None
    return {**row[0], "fetched_at": row[1].isoformat()}


def usable(data) -> bool:
    """A stored row in the shape refresh() writes; anything else is ignored, not trusted."""
    return isinstance(data, dict) and isinstance(data.get("from"), str) and isinstance(data.get("until"), str)


def events(data: dict, sources) -> dict:
    """{calendar name: events} of a stored row, for the calendars of the plan."""
    return {source["name"]: data[source["name"]] for source in sources if isinstance(data.get(source["name"]), list)}


def complete(data, sources) -> bool:
    """Every calendar of the plan has answered at least once."""
    return usable(data) and all(isinstance(data.get(source["name"]), list) for source in sources)


def present(data, sources, day: date, read: set | None = None) -> tuple[dict, bool]:
    """({calendar name: events} of the calendars whose events cover `day`, whether one is missing). A calendar
    that never answered, or whose last good events were read for a window that ends before `day`, is missing;
    only a calendar in `read` (the calendars the rules name) counts as missing, when it is given."""
    states = data.get("sources") if isinstance(data.get("sources"), dict) else {}
    found, missing = {}, False
    for source in sources:
        name = source["name"]
        state = states.get(name) if isinstance(states.get(name), dict) else {}
        start, until = state.get("from") or data["from"], state.get("until") or data["until"]
        if isinstance(data.get(name), list) and start <= day.isoformat() < until:
            found[name] = data[name]
        elif read is None or name in read:
            missing = True
    return found, missing


def covers(data, day: date, sources) -> bool:
    """Whether lookup() reads this day from the calendars rather than the rules alone (/daytypes' source)."""
    return usable(data) and data["from"] <= day.isoformat() < data["until"] and bool(present(data, sources, day)[0])


def lookup(data: dict | None, house: dict | None = None) -> daytype.Lookup:
    try:
        sources, rules, kids = config(house)
        data = data if usable(data) else None
    except Exception as error:  # noqa: BLE001 - bad rules: the default rules, never a failed preview
        log.warning("calendar rules not usable, the default rules used: %s: %s", type(error).__name__, error)
        data, sources, rules = None, (), daytype.DEFAULT_RULES
        try:
            kids = children()
        except Exception:  # noqa: BLE001 - People unreadable too: no child has a type
            kids = ()
    fallback = daytype.rules_lookup(rules, kids)

    def types(day: date) -> dict:
        if data and data["from"] <= day.isoformat() < data["until"]:
            try:
                found, missing = present(data, sources, day, {rule["calendar"] for rule in rules if "calendar" in rule})
                if not missing:
                    return daytype.resolve(day, found, rules, kids)
                # a calendar without events for this day: what the others say holds, the rest is the rules alone
                table = fallback(day)
                return {child: kind or table[child]
                        for child, kind in daytype.resolve(day, found, rules, kids, default=None).items()}
            except Exception as error:  # noqa: BLE001 - a stored event the rule cannot read
                log.warning("stored calendar data cannot be used: %s: %s", type(error).__name__, error)
        return fallback(day)
    return types


def load(now: datetime | None = None) -> daytype.Lookup:
    """The day types for any date from the stored calendars. When they are older than 6 hours they are read
    again in a thread of their own, so a request never waits for Home Assistant: it gets the data there is,
    and the next request gets the new data."""
    global _last_failure
    now = local(now)
    row = stored()
    stale = row is None or now - row[1] >= FRESH or _incomplete(row[0])
    if stale and configured() and (_last_failure is None or now - _last_failure >= RETRY) \
            and _reading.acquire(blocking=False):
        if WAIT:
            _read_and_release(now)
            row = stored() or row
        else:
            try:
                threading.Thread(target=_read_and_release, name="wandbild-calendars", daemon=True).start()
            except Exception as error:  # noqa: BLE001 - no read now; the request still answers
                _last_failure = now
                _reading.release()
                log.warning("calendar read not started, last good data kept: %s: %s", type(error).__name__, error)
    return lookup(row[0] if row else None)


def _incomplete(data) -> bool:
    """A row with a failing calendar, one read for other calendars or rules (a plan changed since the read), or
    one without a calendar's events: read again, after the 10-minute wait."""
    if not usable(data):
        return True
    if data.get("failing"):
        return True
    try:
        sources, rules, _ = config()
    except Exception:  # noqa: BLE001 - a bad plan is read by nothing
        return False
    titles = watched()
    if titles is None:  # the art rules cannot be read: no reason to read again
        return not complete(data, sources)
    return data.get("plan") != fingerprint(sources, rules, titles) or not complete(data, sources)


def _read_and_release(now: datetime | None = None) -> None:
    """In the thread, `now` is when the read starts, so the 6-hour and 10-minute windows count from it."""
    try:
        refresh(local(now))
    finally:
        _reading.release()


def local(now: datetime | None) -> datetime:
    """Now, or a given time; a naive one is local time (Europe/Vienna), as in playlist.local."""
    if now is None:
        return datetime.now(daytype.TZ)
    return now.replace(tzinfo=daytype.TZ) if now.tzinfo is None else now


def stored() -> tuple[dict, datetime] | None:
    """The stored row; a row that cannot be read counts as none, and says so in the log."""
    try:
        return store.plugin(PLUGIN)
    except Exception as error:  # noqa: BLE001 - the preview still answers, with the rules alone
        log.warning("calendar data cannot be read: %s: %s", type(error).__name__, error)
        return None


def entries(day: date) -> frozenset:
    """The normalised titles of the stored entries that cover `day`, only those an art rule names (a title on no rule
    is never stored and never read here). Reads the stored row only: no calendar is called."""
    titles = set(watched() or ())
    row = stored()
    if not titles or not row or not usable(row[0]):
        return frozenset()
    try:
        found, _ = present(row[0], config()[0], day)
        return frozenset(norm for events in found.values() for event in events
                         if isinstance(event, dict) and daytype.covers(event, day)
                         and (norm := selection.norm_title(daytype.title(event))) in titles)
    except Exception as error:  # noqa: BLE001 - unreadable stored data: no entry holds
        log.warning("stored calendar entries cannot be read: %s", type(error).__name__)
        return frozenset()
