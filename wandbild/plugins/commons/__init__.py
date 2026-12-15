"""Wikimedia Commons as a source of pictures (#85 slice 1): `search` and `item` for the art import, an art source
(role "art" in plugin.json), so the runner never fetches it. Own code from the idea only.

What leaves the house: the search text, the category or file title, and the User-Agent; no key, no cookie. One request
runs at a time (Commons asks for that). A picture is downloaded only by `item`, which the import calls, at a bounded
width. The licence is read from Commons' machine-readable value and checked against an allow-list: public domain, CC0
and the Creative Commons licences BY, BY-SA and BY-NC (any version; no ND, and not NC-SA, #302). A missing or unknown licence, or a missing author, is refused, never guessed:
`search` leaves such a picture out, `item` raises `Refused`.
"""
import html
import json
import re
import threading
import time
from urllib.parse import urlencode, urlparse

from wandbild import manifest
from wandbild.plugins import http

API = "https://commons.wikimedia.org/w/api.php"
SITE = "https://commons.wikimedia.org/wiki/"
HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")  # where the picture itself may come from
USER_AGENT = f"Wandbild/{manifest.__version__} (https://github.com/Ulef1005/wandbild; art import)"
LICENCES = ("pd", "cc0", "pdm")  # exact values of Commons' machine-readable licence; "pd-..." (public-domain templates) too
CC = re.compile(r"cc-by(-sa|-nc)?-\d\.\d(-[a-z]{2,3})?")  # BY, BY-SA, BY-NC with a version and maybe a country port; ND and NC-SA never match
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


TRIES = 3  # attempts for a lost connection or a server error; the waits between them are outside the lock


def _get(url: str, *, label: str, limit: int = http.MAX_BYTES, keep: bool = True) -> bytes:
    """One request at a time, with our User-Agent: the lock covers a single attempt, never a wait between attempts.
    A 429 is named for the person at once (nobody is held waiting); other failures keep their kind."""
    wait = http.BACKOFF
    for attempt in range(TRIES):
        try:
            with _one:
                return http.request(url, label=label, timeout=10, headers={"User-Agent": USER_AGENT}, limit=limit,
                                    keep=keep, retries=0)
        except http.RateLimited:
            raise http.RateLimited("commons: Commons asks us to wait") from None
        except (http.Offline, http.ServerError):
            if attempt == TRIES - 1:
                raise
        time.sleep(wait)
        wait *= 2
    raise AssertionError("unreachable")


def _api(params: dict) -> list[dict]:
    answer = json.loads(_get(f"{API}?{urlencode({**params, 'format': 'json', 'formatversion': 2})}", label="commons"))
    if not isinstance(answer, dict):
        raise ValueError("commons: the answer is not what Commons sends")
    if "error" in answer:
        raise http.HTTPFailed("commons: Commons answered with an error, try again later")
    query = answer.get("query") or {}
    pages = query.get("pages") if isinstance(query, dict) else None
    if pages is None:
        return []
    if not isinstance(pages, list):
        raise ValueError("commons: the answer is not what Commons sends")
    return sorted((page for page in pages if isinstance(page, dict)),
                  key=lambda page: page["index"] if isinstance(page.get("index"), int) else 0)


def _text(value) -> str:
    """Commons sends HTML in the author: the words only. Tags go before and after the entities are read, so markup
    written as entities does not come back as markup."""
    once = html.unescape(re.sub(r"<[^>]*>", " ", str(value or "")))
    return " ".join(re.sub(r"[<>]", " ", re.sub(r"<[^>]*>", " ", once)).split())[:200]


def _https(url) -> str:
    """The address if it is an https address, else nothing: a link or picture from an answer is never `javascript:`."""
    return url if isinstance(url, str) and urlparse(url).scheme == "https" else ""


def _meta(page: dict, field: str) -> str:
    info = page.get("imageinfo")
    meta = info[0].get("extmetadata") if isinstance(info, list) and info and isinstance(info[0], dict) else None
    entry = meta.get(field) if isinstance(meta, dict) else None
    value = entry.get("value") if isinstance(entry, dict) else None
    return value if isinstance(value, str) else ""


def _read(page: dict) -> dict:
    """The picture's data, or Refused. The licence and the author are what a card must keep."""
    info = page.get("imageinfo")
    info = info[0] if isinstance(info, list) and info else None
    title = page.get("title")
    if not isinstance(info, dict) or not isinstance(title, str) or not title.startswith("File:"):
        raise Refused("commons: not a picture file")
    if info.get("mime") not in MIMES:
        raise Refused("commons: not a picture Wandbild can show")
    code = _meta(page, "License").strip().lower()
    if not (code in LICENCES or re.fullmatch(r"pd-[a-z0-9-]+", code) or CC.fullmatch(code)):
        raise Refused(f"commons: the licence {code or 'is missing'} is not one Wandbild imports")
    author = _text(_meta(page, "Artist"))
    if not author or author.lower() in UNKNOWN_AUTHORS:
        raise Refused("commons: the author is missing")
    name = _text(_meta(page, "LicenseShortName")) or code
    return {"id": title, "title": _text(_meta(page, "ObjectName")) or title.removeprefix("File:").rsplit(".", 1)[0],
            "author": author, "credit": f"{author}, {name}, via Wikimedia Commons",
            "licence": {"code": code, "name": name, "url": _https(_meta(page, "LicenseUrl"))},
            "source": {"site": "commons", "id": title, "url": _https(info.get("descriptionurl")) or SITE + title.replace(" ", "_")},
            "width": info.get("width"), "height": info.get("height"), "thumb": _picture_url(info.get("thumburl"))}


def _picture_url(url) -> str:
    """The picture's address if it is on one of Commons' own hosts, else nothing."""
    address = urlparse(url) if isinstance(url, str) else None
    return url if address and address.scheme == "https" and address.hostname in HOSTS else ""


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
    if not isinstance(id, str) or not id.lower().startswith("file:"):
        raise ValueError("commons: a file title starts with File:")
    id = "File:" + id[5:].strip()
    pages = _api({**_params(IMPORT_WIDTH), "titles": id})
    if not pages or pages[0].get("missing"):
        raise ValueError("commons: there is no such file")
    found = _read(pages[0])
    if not found["thumb"]:  # the answer names where the picture is; only Commons' own hosts count
        raise ValueError("commons: the picture is not on a Commons host")
    found["bytes"] = _get(found["thumb"], label="commons picture", limit=MAX_PICTURE, keep=False)
    return found
