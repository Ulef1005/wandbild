"""NASA's pictures, from its Image and Video Library: only the ones NASA owns."""
import re
import urllib.parse

from wandbild.kit import Work, art_source

SEARCH_URL = "https://images-api.nasa.gov/search?"
DETAILS_URL = "https://images.nasa.gov/details/"
BAD_RIGHTS = re.compile(r"\b(?:copyright|courtesy)\b", re.IGNORECASE)
PROTECTED_MARKS = ("logo", "insignia", "emblem")


@art_source("nasa", "NASA pictures", about="Space, Earth and the planets, NASA's own pictures", country="United States")
def nasa(words, home):
    answer = home.json(SEARCH_URL + urllib.parse.urlencode(
        {"q": words, "media_type": "image", "page": home.page + 1, "page_size": 24}))
    collection = answer["collection"]
    home.more = collection["metadata"]["total_hits"] > 24 * (home.page + 1)
    return [work for item in collection["items"][:24] if (work := _work(item)) is not None]


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _owned_by_nasa(title: str, description: str, photographer: str, keywords: list[str]) -> bool:
    lower_description = description.lower()
    if "credit:" in lower_description:
        if not lower_description.rsplit("credit:", 1)[1].strip().startswith("nasa"):
            return False
    elif "nasa" not in photographer.lower():
        return False
    if BAD_RIGHTS.search(description) or any(BAD_RIGHTS.search(keyword) for keyword in keywords):
        return False
    checked = [title.lower(), *(keyword.lower() for keyword in keywords)]
    if any(mark in text for text in checked for mark in PROTECTED_MARKS):
        return False
    return True


def _work(item: dict) -> Work | None:
    data = item.get("data") or []
    if not data:
        return None
    record = data[0]
    links = item.get("links") or []
    canonical = next((link for link in links if link.get("rel") == "canonical"), None)
    if not canonical or not canonical.get("href"):
        return None
    width, height = canonical.get("width"), canonical.get("height")
    if not (_positive_int(width) and _positive_int(height)):
        return None
    nasa_id = str(record.get("nasa_id") or "")
    title = " ".join((record.get("title") or "").split())
    description = record.get("description") or ""
    photographer = record.get("photographer") or ""
    keywords = [str(keyword) for keyword in (record.get("keywords") or [])]
    if not nasa_id or not title or not _owned_by_nasa(title, description, photographer, keywords):
        return None
    preview = next((link for link in links if link.get("rel") == "preview"), None)
    thumb = (preview or {}).get("href") or ""
    date = (record.get("date_created") or "")[:10]
    return Work(nasa_id, title, photographer, date, thumb, canonical["href"], DETAILS_URL + nasa_id,
                "NASA media usage guidelines", "NASA", pixels=max(width, height))
