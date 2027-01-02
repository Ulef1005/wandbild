"""The Cleveland Museum of Art, Open Access: only works its own record marks CC0."""
import urllib.parse

from wandbild.kit import Work, art_source


@art_source("cleveland", "Cleveland Museum of Art", about="More than 30,000 works, free to use", country="United States")
def cleveland(words, home):
    data = home.json("https://openaccess-api.clevelandart.org/api/artworks/?" + urllib.parse.urlencode(
        {"q": words, "cc0": 1, "has_image": 1, "limit": 24, "skip": 24 * home.page, "type": "Painting"}))
    home.more = data["info"]["total"] > 24 * (home.page + 1)
    return [Work(str(item["id"]), " ".join(item["title"].split()), artist(item), item.get("creation_date") or "",
                 item["images"]["web"]["url"], item["images"]["print"]["url"], item["url"], "CC0 1.0",
                 "The Cleveland Museum of Art", pixels=pixels(item["images"]["print"]))
            for item in data["data"] if item.get("share_license_status") == "CC0" and complete(item)]


def complete(item) -> bool:
    images = item.get("images") or {}
    return bool(item.get("id") and item.get("title") and item.get("url") and all((images.get(size) or {}).get("url") for size in ("web", "print")))


def pixels(image: dict) -> int:
    try:
        width, height = int(image["width"]), int(image["height"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return 0
    return max(width, height) if width > 0 and height > 0 else 0


def artist(item) -> str:
    makers = item.get("creators") or []
    return (makers[0].get("description") or "").split(" (")[0] if makers else ""
