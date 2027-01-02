"""Search all of Wikimedia Commons for public-domain and CC0 JPEG pictures.

A file is offered only when its record says public domain or CC0, it is a JPEG, and its long side is at least 1,600
pixels. Commons asks programs for one question at a time, so searches take turns behind a lock. Commons' search has
no reliable filter for explicit content, so none is applied here.
"""
import html
import os.path
import re

from wandbild import web
from wandbild.art.museums import COMMONS, SMALLEST, WIDE, ask
from wandbild.kit import NeedsSetup, Work, art_source

_TAGS = re.compile(r"<[^>]+>")
_YEAR = re.compile(r"(?<!\d)(?:1\d{3}|20\d{2})(?!\d)")


def _meta(info: dict) -> dict[str, str]:
    raw = info.get("extmetadata") or {}
    return {
        key: str(entry["value"])
        for key, entry in raw.items()
        if isinstance(entry, dict) and entry.get("value") is not None
    }


def _artist(raw: str) -> str:
    text = re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", raw))).strip()
    return re.sub(r" ([,;])", r"\1", text)


def _year(raw: str) -> str:
    match = _YEAR.search(raw)
    return match.group(0) if match else ""


@art_source("commons", "Wikimedia Commons", about="Photographs, prints and paintings from Wikimedia Commons, free to use")
def commons(words, home):
    asked = " ".join(re.findall(r"\w[\w'’-]*", words))
    if not asked or not home.museums:
        return []
    try:
        answer = ask(
            home,
            COMMONS,
            action="query",
            generator="search",
            gsrsearch=f"{asked} filetype:bitmap",
            gsrnamespace=6,
            gsrlimit=24,
            gsroffset=24 * home.page,
            prop="imageinfo",
            iiprop="url|size|mime|extmetadata",
            iiurlwidth=500,
            iiextmetadatafilter="License|LicenseShortName|Artist|DateTimeOriginal",
        )
    except web.RateLimited:
        raise NeedsSetup("Commons asks us to wait. Try again in a few minutes.") from None
    if "error" in answer:
        error = answer["error"]
        code = error.get("code") if isinstance(error, dict) else None
        raise NeedsSetup(f"Commons sent an error: {code or 'unknown'}")
    home.more = "continue" in answer
    pages = (answer.get("query") or {}).get("pages") or {}
    out = []
    for page in pages.values():
        try:
            pageid = page.get("pageid")
            imageinfo = page.get("imageinfo")
            if pageid is None or not isinstance(imageinfo, list) or not imageinfo:
                continue
            info = imageinfo[0]
            if not isinstance(info, dict):
                continue
            if not info.get("url") or not info.get("descriptionurl") or not info.get("thumburl"):
                continue
            if info.get("mime") != "image/jpeg":
                continue
            meta = _meta(info)
            licence_code = meta.get("License")
            if licence_code not in ("pd", "cc0"):
                continue
            width = info.get("width") or 0
            height = info.get("height") or 0
            size = max(width, height)
            if size < SMALLEST:
                continue
            small = info["thumburl"]
            if size > WIDE:
                target = WIDE if width >= height else round(WIDE * width / height)
                large = small.replace("/500px-", f"/{target}px-")
            else:
                large = info["url"]
            licence = meta.get("LicenseShortName", "").strip() or ("Public domain" if licence_code == "pd" else "CC0")
            title = os.path.splitext(page.get("title", "").removeprefix("File:"))[0]
            out.append(Work(
                str(pageid),
                title,
                _artist(meta.get("Artist", "")),
                _year(meta.get("DateTimeOriginal", "")),
                small,
                large,
                info["descriptionurl"],
                licence,
                "Wikimedia Commons",
                pixels=size,
            ))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return out
