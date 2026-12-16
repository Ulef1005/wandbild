"""The family's photos in Immich (#29 slice 29-3a): an art source (role "art" in plugin.json), so the runner never fetches
it. Own code from Immich's public API description only.

What leaves the house: nothing but requests to the family's own Immich server (its address from the settings, any
private address allowed) with the API key in the `x-api-key` header. Nothing is read by itself: the album list is
read when an Admin opens the page, the photos when an Admin presses the import button. One request runs at a time.
The key and the address are never put in an error text (`http.request` names only the label).

The routes call `albums`, `photos` and `download`; `search` and `item` are the minimal art-source pair the loader needs.
"""
import json
import re
import threading

from wandbild import config_store, connections, upload
from wandbild.plugins import http

SITE = "immich"
LABEL = "Immich"
USER_AGENT = "Wandbild"
LIST_BYTES = 5_000_000  # the list of albums
ALBUM_BYTES = 30_000_000  # one album with all its assets
TIMEOUT = 10  # seconds for a list; a photo gets more
DOWNLOAD_TIMEOUT = 60
HIDDEN = ("archive", "hidden", "locked")  # `visibility` values of an asset that is not in the timeline
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
ON = ("1", "true", "yes", "on")
_one = threading.Lock()  # one request at a time


def _id(value) -> str:
    """A UUID as Immich writes it (lower case), else ValueError."""
    if not isinstance(value, str) or not UUID.fullmatch(value.strip()):
        raise ValueError("immich: not an id")
    return value.strip().lower()


def _get(settings, path: str, *, limit: int, timeout: float) -> bytes:
    """One GET with the key. The address passes the rules of the Settings connections; a missing address or key is a
    ConfigError (the person has not set it up)."""
    key = (settings or {}).get("api_key")
    if not key or not (settings or {}).get("url"):
        raise config_store.ConfigError("immich: the address and the API key are not both set")
    base = connections.check_url(settings["url"])
    with _one:
        return http.request(f"{base}{path}", label=LABEL, timeout=timeout, limit=limit, keep=False, retries=0,
                            headers={"x-api-key": key, "User-Agent": USER_AGENT, "Accept": "application/json"})


def _json(body: bytes):
    try:
        return json.loads(body)
    except ValueError:
        raise ValueError("immich: the answer is not what Immich sends") from None


def chosen(settings) -> list[str]:
    """The album ids of the `albums` setting: comma separated, each one checked, lower case, once."""
    found = []
    for part in str((settings or {}).get("albums") or "").split(","):
        try:
            album = _id(part)
        except ValueError:
            continue
        if album not in found:
            found.append(album)
    return found


def tag_ai(settings) -> bool:
    """Whether the photos go to the AI provider for tagging (off unless the setting says so)."""
    return str((settings or {}).get("tag_ai") or "").strip().lower() in ON


def albums(settings) -> list[dict]:
    """The albums of the server: `[{id, name, count}]`. Raises the `http` error kinds, or ValueError for a bad answer."""
    answer = _json(_get(settings, "/api/albums", limit=LIST_BYTES, timeout=TIMEOUT))
    if not isinstance(answer, list):
        raise ValueError("immich: the answer is not what Immich sends")
    found = []
    for album in answer:
        if not isinstance(album, dict):
            continue
        try:
            album_id = _id(album.get("id"))
        except ValueError:
            continue
        name = album.get("albumName")
        name = " ".join(name.split())[:200] if isinstance(name, str) else ""
        count = album.get("assetCount")
        found.append({"id": album_id, "name": name if name.isprintable() else "", "count":
                      count if isinstance(count, int) and not isinstance(count, bool) and count >= 0 else 0})
    return found


def photos(settings, album_id: str) -> list[dict]:
    """The photos of one album: `[{id, name}]`. Only images: a video, a trashed or an archived asset is left out."""
    album = _id(album_id)
    answer = _json(_get(settings, f"/api/albums/{album}", limit=ALBUM_BYTES, timeout=TIMEOUT))
    assets = answer.get("assets") if isinstance(answer, dict) else None
    if not isinstance(assets, list):
        raise ValueError("immich: the answer is not what Immich sends")
    found = []
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("type") != "IMAGE":
            continue
        if asset.get("isTrashed") or asset.get("isArchived") or asset.get("visibility") in HIDDEN:
            continue
        try:
            asset_id = _id(asset.get("id"))
        except ValueError:
            continue
        name = asset.get("originalFileName")
        name = " ".join(name.split()) if isinstance(name, str) else ""
        found.append({"id": asset_id, "name": name[:200] if name and name.isprintable() else "photo"})
    return found


def download(settings, asset_id: str) -> bytes:
    """The original file of one asset (a JPEG, PNG, WebP or HEIC), at most `upload.MAX_BYTES`; `http.TooLarge` above that."""
    data = _get(settings, f"/api/assets/{_id(asset_id)}/original", limit=upload.MAX_BYTES, timeout=DOWNLOAD_TIMEOUT)
    if not data:
        raise ValueError("immich: the answer is empty")
    return data


def test(settings) -> dict:
    """What the Test button shows: how many albums the server lists. Saves nothing."""
    return {"albums": len(albums(settings))}


def search(settings, query: str) -> list[dict]:
    """The photos of one album (its id is the query), as art-source results."""
    return [{"id": photo["id"], "title": photo["name"], "source": {"site": SITE, "id": photo["id"]}}
            for photo in photos(settings, query)]


def item(settings, id: str) -> dict:
    """One photo with its bytes. It has no licence and no author on purpose: the art-search import refuses it, the
    Immich import (which knows the photo is the family's own) is the way in."""
    asset = _id(id)
    return {"id": asset, "title": "photo", "source": {"site": SITE, "id": asset}, "bytes": download(settings, asset)}
