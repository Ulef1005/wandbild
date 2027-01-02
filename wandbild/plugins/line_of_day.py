"""A short line that fits the day, chosen by date, weekday, or a fallback."""
import re
from datetime import date

from wandbild.kit import Card, NeedsSetup, plugin, text

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_DATE = re.compile(r"\d{2}-\d{2}")
_SETTINGS = [
    item
    for n in range(1, 6)
    for item in (
        text(f"when{n}", f"When {n}", help="MM-DD, mon to sun, or any", required=False),
        text(f"line{n}", f"Line {n}", help="For example First snow!", required=False),
    )
]


def _parse_when(value: str) -> tuple[str, object]:
    if value == "any":
        return ("any", None)
    if value in WEEKDAYS:
        return ("weekday", WEEKDAYS.index(value))
    if _DATE.fullmatch(value):
        month, day = int(value[:2]), int(value[3:])
        try:
            date(2000, month, day)
        except ValueError:
            raise NeedsSetup("Each When value must be MM-DD, a weekday (mon to sun), or any.") from None
        return ("date", (month, day))
    raise NeedsSetup("Each When value must be MM-DD, a weekday (mon to sun), or any.")


@plugin("line_of_day", "Line of the day", about="A short line that fits the day", icon="note", every="1h",
        settings=_SETTINGS, sample={"card": Card(title="First snow!", icon="note")})
def line_of_day(settings, home):
    today = home.today
    best_rank, best_line = 0, ""
    for n in range(1, 6):
        when = settings[f"when{n}"].casefold()
        line = settings[f"line{n}"]
        if not when and not line:
            continue
        kind, target = _parse_when(when)
        if not line:
            continue
        if kind == "date" and target == (today.month, today.day):
            rank = 3
        elif kind == "weekday" and target == today.weekday():
            rank = 2
        elif kind == "any":
            rank = 1
        else:
            rank = 0
        if rank > best_rank:
            best_rank, best_line = rank, line
    if not best_line:
        return None
    return Card(title=best_line, icon="note")
