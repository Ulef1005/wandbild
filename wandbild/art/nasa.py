"""NASA's pictures, from its Image and Video Library: only the ones NASA owns."""
import logging
import re
import urllib.parse

from wandbild.kit import Work, art_source

log = logging.getLogger(__name__)

SEARCH_URL = "https://images-api.nasa.gov/search?"
DETAILS_URL = "https://images.nasa.gov/details/"
CENTRES = frozenset({"gsfc", "jsc", "ksc", "msfc", "arc", "larc", "grc", "ssc", "hq", "jpl"})
CREDIT_LINE = re.compile(r"\bcredit:\s*([^\r\n]*?)(?=\.(?:\s|$)|[\r\n]|$)", re.IGNORECASE)
BAD_RIGHTS = re.compile(r"\b(?:copyright|courtesy)\b", re.IGNORECASE)
BAD_PHOTOGRAPHER = re.compile(r"\b(?:not|non[- ]?nasa)\b", re.IGNORECASE)
PROTECTED_MARKS = re.compile(r"\b(?:logo|logotype|insignia|emblem)\b", re.IGNORECASE)


@art_source("nasa", "NASA pictures", about="Space, Earth and the planets, NASA's own pictures", country="United States")
def nasa(words, home):
    answer = home.json(SEARCH_URL + urllib.parse.urlencode(
        {"q": words, "media_type": "image", "page": home.page + 1, "page_size": 24}))
    collection = answer.get("collection") if isinstance(answer, dict) else None
    items = collection.get("items") if isinstance(collection, dict) else None
    if not isinstance(items, list):
        home.more = False
        return []
    metadata = collection.get("metadata")
    total_hits = metadata.get("total_hits") if isinstance(metadata, dict) else 0
    home.more = isinstance(total_hits, int) and not isinstance(total_hits, bool) and total_hits > 24 * (home.page + 1)
    works = []
    for item in items[:24]:
        try:
            work = _work(item)
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            log.warning("nasa: skipped malformed item: %s: %s", type(error).__name__, error)
            continue
        if work is not None:
            works.append(work)
    return works


def _positive_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_nasa_credit(text: str) -> bool:
    norm = re.sub(r"\s*([/,])\s*", r"\1", text.strip()).lower()
    if norm in ("nasa", "nasa/jpl-caltech"):
        return True
    return norm.startswith("nasa/") and norm[5:] in CENTRES


def _is_nasa_photographer(text: str) -> bool:
    cleaned = text.strip()
    if not cleaned or BAD_PHOTOGRAPHER.search(cleaned):
        return False
    if _is_nasa_credit(cleaned):
        return True
    parts = [part.strip() for part in cleaned.split(" - ")]
    return len(parts) == 3 and bool(parts[0]) and parts[1] == "NASA" and parts[2].lower() in CENTRES


def _nasa_credit(title: str, description: str, photographer: str, keywords: list[str]) -> str | None:
    credits = [match.strip() for match in CREDIT_LINE.findall(description)]
    if credits:
        if not all(_is_nasa_credit(credit) for credit in credits):
            return None
        credit = credits[0]
    elif _is_nasa_photographer(photographer):
        credit = photographer.strip()
    else:
        return None
    if BAD_RIGHTS.search(description) or any(BAD_RIGHTS.search(keyword) for keyword in keywords):
        return None
    if (PROTECTED_MARKS.search(title) or PROTECTED_MARKS.search(description)
            or any(PROTECTED_MARKS.search(keyword) for keyword in keywords)):
        return None
    return credit


def _work(item) -> Work | None:
    if not isinstance(item, dict):
        return None
    data = item.get("data")
    if not isinstance(data, list) or not data or not isinstance(data[0], dict):
        return None
    record = data[0]
    links = item.get("links")
    if not isinstance(links, list):
        return None
    canonical = next((link for link in links if isinstance(link, dict) and link.get("rel") == "canonical"), None)
    if not canonical:
        return None
    image = canonical.get("href")
    if not isinstance(image, str) or not image.strip():
        return None
    width, height = canonical.get("width"), canonical.get("height")
    if not (_positive_int(width) and _positive_int(height)):
        return None
    preview = next((link for link in links if isinstance(link, dict) and link.get("rel") == "preview"), None)
    thumb = preview.get("href") if isinstance(preview, dict) else None
    if not isinstance(thumb, str) or not thumb.strip():
        return None
    nasa_id = record.get("nasa_id")
    raw_title = record.get("title")
    if not isinstance(nasa_id, str) or not nasa_id.strip() or not isinstance(raw_title, str):
        return None
    raw_description = record.get("description")
    if raw_description is None:
        description = ""
    elif isinstance(raw_description, str):
        description = raw_description
    else:
        return None
    raw_photographer = record.get("photographer")
    if raw_photographer is None:
        photographer = ""
    elif isinstance(raw_photographer, str):
        photographer = raw_photographer
    else:
        return None
    raw_keywords = record.get("keywords")
    if raw_keywords is None:
        keywords = []
    elif isinstance(raw_keywords, list):
        keywords = [str(keyword) for keyword in raw_keywords]
    else:
        return None
    title = " ".join(raw_title.split())
    if not title:
        return None
    credit = _nasa_credit(title, description, photographer, keywords)
    if credit is None:
        return None
    raw_date = record.get("date_created")
    date = raw_date[:10] if isinstance(raw_date, str) else ""
    nasa_id = nasa_id.strip()
    return Work(nasa_id, title, photographer, date, thumb.strip(), image.strip(), DETAILS_URL + nasa_id,
                "NASA media usage guidelines", credit, pixels=max(width, height))
