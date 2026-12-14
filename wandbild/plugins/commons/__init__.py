"""Wikimedia Commons as a source of pictures (#85 slice 1): `search` and `item` for the art import, an art source
(role "art" in plugin.json), so the runner never fetches it. Own code from the idea only.

What leaves the house: the search text, the category or file title, and the User-Agent; no key, no cookie. One request
runs at a time (Commons asks for that). A picture is downloaded only by `item`, which the import calls, at a bounded
width. The licence is read from Commons' machine-readable value and checked against an allow-list: public domain and
CC0 for now (more licences are slice 5). A missing or unknown licence, or a missing author, is refused, never guessed:
`search` leaves such a picture out, `item` raises `Refused`.
"""
import html
import json
import re
import threading
from urllib.parse import urlencode, urlparse

from wandbild import manifest
from wandbild.plugins import http

API = "https://commons.wikimedia.org/w/api.php"
SITE = "https://commons.wikimedia.org/wiki/"
HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")  # where the picture itself may come from
USER_AGENT = f"Wandbild/{manifest.__version__} (https://github.com/Ulef1005/wandbild; art import)"
LICENCES = ("pd", "cc0", "pdm")  # exact values of Commons' machine-readable licence; "pd-..." (public-domain templates) too
UNKNOWN_AUTHORS = ("unknown", "unknown author", "author unknown")
MIMES = ("image/jpeg", "image/png", "image/webp")
LIST_WIDTH = 400  # the search result's preview
IMPORT_WIDTH = 1920  # the picture an import downloads is at most this wide
MAX_PICTURE = 15_000_000  # bytes
LIMIT = 20  # results per search
FIELDS = "License|LicenseShortName|LicenseUrl|Artist|ObjectName"
_one = threading.Lock()  # one request at a time


class Refused(ValueError):
    """A picture Wandbild may not take: its licence or its author is missing or not allowed."""


def _get(url: str, *, label: str, limit: int = http.MAX_BYTES, keep: bool = True) -> bytes:
    """One request, alone, with our User-Agent. A 429 is named for the person; other failures keep their kind."""
    with _one:
        try:
            return http.request(url, label=label, timeout=10, headers={"User-Agent": USER_AGENT}, limit=limit, keep=keep)
        except http.RateLimited:
            raise http.RateLimited("commons: Commons asks us to wait") from None


def _api(params: dict) -> list[dict]:
    answer = json.loads(_get(f"{API}?{urlencode({**params, 'format': 'json', 'formatversion': 2})}", label="commons"))
    if not isinstance(answer, dict):
        raise ValueError("commons: the answer is not what Commons sends")
    if "error" in answer:
        raise http.HTTPFailed("commons: Commons answered with an error, try again later")
    pages = (answer.get("query") or {}).get("pages") or []
    if not isinstance(pages, list):
        raise ValueError("commons: the answer is not what Commons sends")
    return sorted((page for page in pages if isinstance(page, dict)), key=lambda page: page.get("index", 0))


def _text(value) -> str:
    """Commons sends HTML in the author: the words only."""
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", str(value or ""))).split())[:200]


def _meta(page: dict, field: str) -> str:
    value = (((page.get("imageinfo") or [{}])[0].get("extmetadata") or {}).get(field) or {}).get("value")
    return value if isinstance(value, str) else ""


def _read(page: dict) -> dict:
    """The picture's data, or Refused. The licence and the author are what a card must keep."""
    info = (page.get("imageinfo") or [None])[0]
    title = page.get("title")
    if not isinstance(info, dict) or not isinstance(title, str) or not title.startswith("File:"):
        raise Refused("commons: not a picture file")
    if info.get("mime") not in MIMES:
        raise Refused("commons: not a picture Wandbild can show")
    code = _meta(page, "License").strip().lower()
    if not (code in LICENCES or re.fullmatch(r"pd-[a-z0-9-]+", code)):
        raise Refused(f"commons: the licence {code or 'is missing'} is not one Wandbild imports")
    author = _text(_meta(page, "Artist"))
    if not author or author.lower() in UNKNOWN_AUTHORS:
        raise Refused("commons: the author is missing")
    name = _text(_meta(page, "LicenseShortName")) or code
    return {"id": title, "title": _text(_meta(page, "ObjectName")) or title.removeprefix("File:").rsplit(".", 1)[0],
            "author": author, "credit": f"{author}, {name}, via Wikimedia Commons",
            "licence": {"code": code, "name": name, "url": _meta(page, "LicenseUrl")},
            "source": {"site": "commons", "id": title, "url": info.get("descriptionurl") or SITE + title.replace(" ", "_")},
            "width": info.get("width"), "height": info.get("height"), "thumb": info.get("thumburl") or ""}


def _params(width: int) -> dict:
    return {"action": "query", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": width,
            "iiextmetadatafilter": FIELDS}


def search(settings, query: str) -> list[dict]:
    """Pictures for a search text, a `Category:` or a `File:` title: only those Wandbild may take (at most 20).
    Raises on any failure of the request."""
    query = (query or "").strip()
    if not query:
        raise ValueError("commons: nothing to search for")
    if query.lower().startswith("category:"):
        asked = {"generator": "categorymembers", "gcmtitle": "Category:" + query[9:].strip(), "gcmtype": "file", "gcmlimit": LIMIT}
    elif query.lower().startswith("file:"):
        asked = {"titles": "File:" + query[5:].strip()}
    else:
        asked = {"generator": "search", "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": LIMIT}
    found = []
    for page in _api({**_params(LIST_WIDTH), **asked}):
        try:
            found.append(_read(page))
        except Refused:
            continue
    return found[:LIMIT]


def item(settings, id: str) -> dict:
    """One picture by its file title, with the picture itself in `bytes`, downloaded at most IMPORT_WIDTH wide. Raises
    Refused for a licence or an author Wandbild does not take, and on any failure of a request."""
    if not isinstance(id, str) or not id.startswith("File:"):
        raise ValueError("commons: a file title starts with File:")
    pages = _api({**_params(IMPORT_WIDTH), "titles": id})
    if not pages or pages[0].get("missing"):
        raise ValueError("commons: there is no such file")
    found = _read(pages[0])
    address = urlparse(found["thumb"])
    if address.scheme != "https" or address.hostname not in HOSTS:  # the answer names where; only Commons' own hosts
        raise ValueError("commons: the picture is not on a Commons host")
    found["bytes"] = _get(found["thumb"], label="commons picture", limit=MAX_PICTURE, keep=False)
    return found
