"""The birthdays plug-in (#29): whose birthday is today and tomorrow, read from the People list, so no source is asked.

`fetch` returns `birthday` and `birthday_tomorrow`, the keys of the hallway data's birthday block: the names of the people
born on that month and day, in the order of the People list, joined with ", " (an empty text for none). A 29 February
birthday counts on 28 February in a year without one (the same match as the selection rules' birthday condition).
It has no settings and calls no host. The day is the one of `now`, in its own time zone.
"""
from datetime import timedelta

from ... import artselect, people


def _names(day) -> str:
    return ", ".join(person["name"] for person in people.listing() if artselect.born_on(person.get("birthday"), day))


def fetch(settings, now):
    today = now.date()
    return {"birthday": _names(today), "birthday_tomorrow": _names(today + timedelta(days=1))}
