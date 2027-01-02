"""Headlines from an RSS feed, such as BBC News."""
import re
import xml.etree.ElementTree as ET

from wandbild.kit import Card, Item, NeedsSetup, number, plugin, secret, text, toggle

DEFAULT_FEED = "https://feeds.bbci.co.uk/news/rss.xml"
DISTRESSING = (
    "kill", "kills", "killed", "killing",
    "dead", "death", "deaths",
    "die", "dies", "died",
    "war", "wars",
    "attack", "attacks", "attacked",
    "murder", "murders", "murdered",
    "crash", "crashes", "crashed",
    "disaster", "disasters",
    "shooting", "shootings",
    "earthquake", "earthquakes",
    "flood", "floods", "flooding", "flooded",
    "krieg", "kriege",
    "angriff", "angriffe",
    "tote", "toten", "tot",
    "mord", "morde",
    "absturz", "abstürze",
    "katastrophe", "katastrophen",
    "erdbeben",
    "überschwemmung", "überschwemmungen",
    "hochwasser",
)
_DISTRESSING_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(word.casefold()) for word in DISTRESSING) + r")\b"
)


@plugin("news_headlines", "News headlines", about="Headlines from an RSS feed", icon="link", every="1h",
        settings=[secret("feed", "Feed address", required=False, help="An RSS feed. Empty: BBC News"),
                  text("title", "Heading", default="", required=False),
                  toggle("calm", "Leave out distressing news", default=True),
                  number("most", "At most", default=3, low=1, high=6)],
        sample={"card": Card("BBC News", items=[
            Item("City library opens evening reading room"),
            Item("Botanical garden welcomes rare winter orchid"),
            Item("Local choir prepares spring concert"),
        ], icon="link")})
def news_headlines(settings, home):
    feed = (settings.get("feed") or "").strip() or DEFAULT_FEED
    raw = home.get(feed)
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
    default_heading = "BBC News" if feed == DEFAULT_FEED else home.say("Headlines", "Schlagzeilen")
    heading = settings["title"] or default_heading
    items = [Item(headline[:120]) for headline in titles[:int(settings["most"])]]
    return Card(heading, items=items, icon="link")
