"""Which bin goes out: shown the evening before and on the day."""
import re

from wandbild.kit import Card, Item, NeedsSetup, days, plugin, secret
from wandbild.plugins.calendar import day_of, entries


@plugin("bins", "Bins", about="Which bin goes out tomorrow, from your town's iCal link", icon="bin", every="1h",
        settings=[secret("link", "iCal link", help="Most towns and waste companies offer one")],
        sample={"card": Card("Bins", items=[Item("Paper", "Tomorrow")], icon="bin")})
def bins(settings, home):
    raw = home.get(settings["link"])
    if not re.search(rb"BEGIN:VCALENDAR", raw[:4096], re.I):
        raise NeedsSetup("The link does not lead to a calendar.")
    last = home.today + days(1)
    due = [(day_of(start), name) for start, name in entries(raw, home.now, 3) if day_of(start) <= last]
    if not due:
        return None
    return Card(home.say("Bins", "Müll"), items=[Item(name, home.day_name(when)) for when, name in due[:4]], icon="bin",
                facts={"bins": [name for _, name in due]})
