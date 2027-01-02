"""The Metropolitan Museum of Art, Open Access: only works its own record marks as public domain."""
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from wandbild.kit import Work, art_source

API = "https://collectionapi.metmuseum.org/public/collection/"


@art_source("met", "The Met, New York", about="From ancient Egypt to Van Gogh, free to use", country="United States")
def met(words, home):
    answer = home.json(API + "v1.1/search?" + urllib.parse.urlencode(
        {"q": words, "hasImages": "true", "medium": "Paintings", "limit": 24, "offset": 24 * home.page}))
    found, home.more = answer["objectIDs"] or [], answer["total"] > 24 * (home.page + 1)

    def ask(number):
        try:
            return home.json(f"{API}v1/objects/{number}"), None
        except Exception as error:  # noqa: BLE001 - one missing record leaves the others
            return None, error
    with ThreadPoolExecutor(8) as several:  # the search names only numbers; the museum allows 80 questions a second
        answers = list(several.map(ask, found[:24]))
    errors = [error for _, error in answers if error is not None]
    records = [item for item, error in answers if error is None and item]
    if answers and not records:
        raise errors[0] if errors else OSError("no answer from The Met")
    return [Work(str(item["objectID"]), item["title"], item.get("artistDisplayName") or "", item.get("objectDate") or "",
                 item["primaryImageSmall"], item["primaryImage"], item["objectURL"], "CC0 1.0",
                 "The Metropolitan Museum of Art")
            for item in records if item.get("isPublicDomain") and item.get("primaryImage") and item.get("primaryImageSmall")]
