"""Headlines from an RSS feed, such as BBC News."""
import re
import xml.etree.ElementTree as ET

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, text, toggle

DEFAULT_FEED = "https://feeds.bbci.co.uk/news/rss.xml"
DISTRESSING = (
    "war", "attack", "killed", "dead", "death", "murder", "crash", "disaster",
    "shooting", "earthquake", "flood",
    "krieg", "angriff", "tot", "tote", "mord", "absturz", "katastrophe",
    "erdbeben", "überschwemmung",
)
_DISTRESSING_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(word.casefold()) for word in DISTRESSING) + r")\b"
)


@plugin("news_headlines", "News headlines", about="Headlines from an RSS feed", icon="link", every="1h",
        settings=[text("feed", "Feed address", default=DEFAULT_FEED, help="An RSS feed. BBC News by default"),
                  text("title", "Heading", default="BBC News", required=False),
                  toggle("calm", "Leave out distressing news", default=True),
                  number("most", "At most", default=3, low=1, high=6)],
        sample={"card": Card("BBC News", items=[
            Item("City library opens evening reading room"),
            Item("Botanical garden welcomes rare winter orchid"),
            Item("Local choir prepares spring concert"),
        ], icon="link")})
def news_headlines(settings, home):
    raw = home.get(settings["feed"])
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError, ValueError):
        raise NeedsSetup("The address does not lead to a news feed.") from None
    titles = []
    for node in root.findall("channel/item/title"):
        headline = " ".join((node.text or "").split())
        if headline:
            titles.append(headline)
    if not titles:
        raise NeedsSetup("The address does not lead to a news feed.")
    if settings["calm"]:
        titles = [headline for headline in titles if not _DISTRESSING_RE.search(headline.casefold())]
    if not titles:
        return None
    heading = settings["title"] or "BBC News"
    items = [Item(headline[:120]) for headline in titles[:int(settings["most"])]]
    return Card(heading, items=items, icon="link")
