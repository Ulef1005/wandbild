"""Any calendar with a private iCal link: Google, iCloud, Outlook, Nextcloud, a school or a club."""
from datetime import datetime, time, timedelta

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, secret, text

MOST = 2000  # entries looked at, so that a broken calendar cannot keep the app busy


@plugin("calendar", "Calendar", about="The next appointments from an iCal link", icon="calendar",
        settings=[secret("link", "iCal link", help="In Google Calendar: Settings, your calendar, Secret address in iCal format"),
                  text("title", "Heading", default="", required=False, help="For example School. Empty: Coming up"),
                  text("only", "Only entries with", required=False, help="Words separated by commas. Empty: everything"),
                  number("days", "Days ahead", default=2, low=1, high=60),
                  number("most", "At most", default=5, low=1, high=8)],
        sample={"card": Card("Coming up", items=[Item("Swimming", "Today 16:00"), Item("Jonas at the dentist",
                             "Tomorrow 08:15"), Item("Concert", "Tomorrow 19:30")], icon="calendar")})
def calendar(settings, home):
    raw = home.get(settings["link"])
    if b"BEGIN:VCALENDAR" not in raw[:4096].upper():
        raise NeedsSetup("The link does not lead to a calendar.")
    words = [word.strip().casefold() for word in settings["only"].split(",") if word.strip()]
    items = [Item(name, label(start, home)) for start, name in entries(raw, home.now, settings["days"])
             if not words or any(word in name.casefold() for word in words)]
    if not items:
        return None
    return Card(settings["title"] or home.say("Coming up", "Demnächst"), items=items[:int(settings["most"])], icon="calendar")


def entries(raw: bytes, now: datetime, days: float) -> list[tuple]:
    """(start, name) of what is still to come; repeats are worked out, whole days come first."""
    import icalendar
    import recurring_ical_events
    end = datetime.combine(now.date() + timedelta(days=int(days)), time.min)
    found = []
    for count, event in enumerate(recurring_ical_events.of(icalendar.Calendar.from_ical(raw)).between(now.date(), end)):
        if count >= MOST:
            break
        start, stop = local(event.start), local(event.end)
        if isinstance(start, datetime) and (stop if isinstance(stop, datetime) else start) < now:
            continue
        found.append((start, " ".join(str(event.get("SUMMARY") or "").split())))
    return sorted(found, key=lambda entry: (day_of(entry[0]), isinstance(entry[0], datetime), str(entry[0])))


def local(value):
    if isinstance(value, datetime) and value.tzinfo:
        return value.astimezone().replace(tzinfo=None)
    return value


def day_of(value):
    return value.date() if isinstance(value, datetime) else value


def label(start, home) -> str:
    name = home.day_name(max(day_of(start), home.today), short=True)
    return f"{name} {start:%H:%M}" if isinstance(start, datetime) else name
