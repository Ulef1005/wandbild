"""How often a display's picture changes (#293, #60 slice 2): every 1, 3, 6 or 24 hours (24 is the default, one picture
a day, as before). A display's own value is `tvs.refresh` (null: the house's); the house's is the setting `APP_REFRESH`.
The engine turns the rate into a period key for the pass; the vault picks one card per key, so a new key means a new
card, and the engine uploads only bytes the display does not hold yet (`engine._screen`)."""
from __future__ import annotations

from datetime import datetime

from . import playlist

HOURS = (1, 3, 6, 24)
DEFAULT = 24
SETTING = "APP_REFRESH"


def check(value: object) -> int | None:
    """A rate a route may store: 1, 3, 6 or 24 hours, or None (the house's). Anything else is a ValueError."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value not in HOURS:
        raise ValueError("refresh: 1, 3, 6 or 24 hours")
    return value


def read(value: object) -> int | None:
    """A stored value (a text in the store) as hours, or None when it is empty or no longer a valid rate."""
    try:
        return check(int(value)) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def effective(own: object, house: object) -> int:
    """The rate in force: the display's own, else the house's, else one picture a day."""
    return read(own) or read(house) or DEFAULT


def period(now: datetime, hours: int) -> str | None:
    """The key of the period `now` falls in, `<date>T<HH>` with the hours counted from local midnight, or None for the
    daily rate (the day's own key then holds, as before this setting)."""
    if hours >= 24:
        return None
    moment = playlist.local(now)
    return f"{moment.date().isoformat()}T{moment.hour // hours * hours:02d}"
