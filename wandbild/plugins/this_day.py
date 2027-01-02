"""On this day in history, fetched from Wikipedia's REST feed."""
from wandbild.kit import Card, Item, plugin

CREDIT = "Wikipedia, CC BY-SA 4.0"


def _shorten(value: str, limit: int = 140) -> str:
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    head = value[: limit - 1]
    cut = head.rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or head.rstrip()) + "…"


@plugin("this_day", "This day in history", about="What happened on this date", icon="calendar", every="1h",
        sample={"card": Card("2 January",
                             items=[Item("Invented event: the first paper kite flew over the school.", "1954", CREDIT)],
                             icon="calendar")})
def this_day(settings, home):
    lang = "de" if home.language == "de" else "en"
    url = f"https://{lang}.wikipedia.org/api/rest_v1/feed/onthisday/events/{home.today.month:02d}/{home.today.day:02d}"
    events = home.json(url)["events"]
    if not isinstance(events, list):
        raise TypeError("Wikipedia feed 'events' must be a list.")
    if not events:
        return None
    event = events[home.today.toordinal() % len(events)]
    item = Item(_shorten(event["text"]), str(event["year"]), CREDIT)
    return Card(home.date_text(home.today), items=[item], icon="calendar")
