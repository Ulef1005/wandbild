"""Birthdays: who is next, and how old. On the day itself it also brings out pictures tagged birthday."""
from datetime import date

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, text, upcoming


@plugin("birthdays", "Birthdays", about="Who has a birthday soon", icon="gift", every="1h",
        settings=[text("people", "People", help="Like: Mia 2017-03-09, Oma 1948-11-02"),
                  number("days", "Days ahead", default=14, low=0, high=365)],
        sample={"card": Card("Birthdays", items=[Item("Mia", "Today", "9 years"), Item("Oma", "Friday", "78 years")],
                             icon="gift")})
def birthdays(settings, home):
    found = []
    for entry in filter(None, (part.strip() for part in settings["people"].replace("\n", ",").split(","))):
        name, _, born = entry.rpartition(" ")
        try:
            first = date.fromisoformat(born)
        except ValueError:
            raise NeedsSetup(f"Write a name and a date, like Mia 2017-03-09. This does not fit: {entry[:40]}") from None
        found.append((upcoming(born, home.today), name.strip(), first))
    soon = [(when, name, when.year - born.year) for when, name, born in sorted(found)
            if (when - home.today).days <= settings["days"]]
    if not soon:
        return None
    return Card(home.say("Birthdays", "Geburtstage"), icon="gift",
                items=[Item(name, home.day_name(when), home.say(f"{age} years", f"{age} Jahre")) for when, name, age in soon[:6]],
                facts={"birthday": [name for when, name, _ in soon if when == home.today]})
