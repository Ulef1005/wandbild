"""On this day in history, fetched from Wikipedia's REST feed."""
from wandbild.kit import Card, Item, plugin

CREDIT = "Wikipedia, CC BY-SA 4.0"
LIMIT = 140


def _shorten(value: str, limit: int = LIMIT) -> str:
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    head = value[: limit - 1]
    cut = head.rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or head.rstrip()) + "…"


def _is_valid_event(event) -> bool:
    if not isinstance(event, dict):
        return False
    text = event.get("text")
    year = event.get("year")
    if not isinstance(text, str) or not text.strip():
        return False
    if isinstance(year, bool) or not isinstance(year, (int, str)):
        return False
    if isinstance(year, str) and not year.strip():
        return False
    return True


def _page_title(event: dict) -> str:
    pages = event.get("pages")
    if isinstance(pages, list) and pages and isinstance(pages[0], dict):
        title = pages[0].get("title")
        if isinstance(title, str) and title.strip():
            return title
    return ""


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
    valid = [event for event in events if _is_valid_event(event)]
    if not valid:
        return None
    event = valid[home.today.toordinal() % len(valid)]
    normalized = " ".join(event["text"].split())
    shortened = len(normalized) > LIMIT
    title = _page_title(event)
    credit = f"Wikipedia: {title}, CC BY-SA 4.0" if title else CREDIT
    if shortened:
        credit += ", shortened"
    item = Item(_shorten(normalized), str(event["year"]), credit)
    return Card(home.date_text(home.today), items=[item], icon="calendar")
