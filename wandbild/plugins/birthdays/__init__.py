"""The birthdays plug-in (#29): whose birthday is today and tomorrow, read from the People list, so no source is asked.

`fetch` returns `birthday` and `birthday_tomorrow`, the keys of the hallway data's birthday block: the names of the people
born on that month and day, in the order of the People list, joined with ", " (an empty text for none). A 29 February
birthday counts on 28 February in a year without one (the same match as the selection rules' birthday condition).
It has no settings and calls no host. The day is the one of `now`, in its own time zone. The data says "today" and "tomorrow" of the day it
was read, so `blocks.DAY_BOUND_PLUGINS` names this plug-in: a screen of another day shows "Keine aktuellen Daten" instead of it.
"""
from datetime import timedelta

from ... import artselect, people


def fetch(settings, now):
    everyone = people.listing()  # one read: both days come from the same list
    today = now.date()
    tomorrow = today + timedelta(days=1)
    return {"birthday": ", ".join(person["name"] for person in everyone if artselect.born_on(person.get("birthday"), today)),
            "birthday_tomorrow": ", ".join(person["name"] for person in everyone if artselect.born_on(person.get("birthday"), tomorrow))}
