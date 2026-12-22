"""The Metropolitan Museum of Art, Open Access: only works its own record marks as public domain."""
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from wandbild.kit import Work, art_source

API = "https://collectionapi.metmuseum.org/public/collection/"


@art_source("met", "The Met, New York", about="From ancient Egypt to Van Gogh, free to use")
def met(words, home):
    found = home.json(API + "v1.1/search?" + urllib.parse.urlencode(
        {"q": words, "hasImages": "true", "medium": "Paintings", "limit": 24}))["objectIDs"] or []

    def ask(number):
        try:
            return home.json(f"{API}v1/objects/{number}")
        except Exception:  # noqa: BLE001 - one missing record leaves the others
            return {}
    with ThreadPoolExecutor(8) as several:  # the search names only numbers; the museum allows 80 questions a second
        records = list(several.map(ask, found[:24]))
    return [Work(str(item["objectID"]), item["title"], item.get("artistDisplayName") or "", item.get("objectDate") or "",
                 item["primaryImageSmall"], item["primaryImage"], item["objectURL"], "CC0 1.0",
                 "The Metropolitan Museum of Art")
            for item in records if item.get("isPublicDomain") and item.get("primaryImage") and item.get("primaryImageSmall")]
