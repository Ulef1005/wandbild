"""Albums of an Immich server at home. Written from Immich's public API description; it only reads."""
import re

from wandbild.kit import Album, Albums, NeedsSetup, NotThere, Photo, album_source, secret, text

ID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
AS_IT_IS = ("image/jpeg", "image/png", "image/webp")
LARGEST = 60 * 1024 * 1024


@album_source("immich", "Immich", about="Albums of your own photo server", settings=[
    text("address", "Address", help="As in the browser, for example http://192.168.1.20:2283"),
    secret("key", "API key", help="In Immich: your picture, Account Settings, API Keys. It needs the permissions "
                                  "album.read, asset.read, asset.view and asset.download, and no others.")])
class Immich(Albums):
    def __init__(self, settings, home):
        super().__init__(settings, home)
        if not re.match(r"https?://[^/]", settings["address"]):
            raise NeedsSetup("The address starts with http:// or https://.")
        self.api = settings["address"].rstrip("/").removesuffix("/api") + "/api"
        self.key = {"x-api-key": settings["key"], "Accept": "application/json"}

    def albums(self):
        return [Album(album["id"], " ".join(album["albumName"].split()) or "Untitled", album["assetCount"])
                for album in self.home.json(self.api + "/albums", self.key) if ID.fullmatch(album["id"])]

    def photos(self, album):
        page, found = 1, 0
        while page:
            answer = self.home.json(self.api + "/search/metadata", self.key, send={
                "albumIds": [album.id], "type": "IMAGE", "visibility": "timeline", "order": "desc", "size": 250,
                "page": page})["assets"]
            found += len(answer["items"])
            if found > album.count and found > self._count(album):  # a server that doesn't know albumIds sends everything
                raise NeedsSetup("This Immich is too old to list one album. Update it.")
            for item in answer["items"]:
                if (ID.fullmatch(item["id"]) and item["type"] == "IMAGE" and not item.get("isTrashed")
                        and not item.get("isArchived") and item.get("visibility", "timeline") == "timeline"):
                    yield Photo(item["id"], item.get("originalFileName") or "", (item.get("localDateTime") or "")[:10],
                                {"type": item.get("originalMimeType"), "edited": bool(item.get("isEdited"))})
            page = int(answer.get("nextPage") or 0)

    def _count(self, album):
        return next((one.count for one in self.albums() if one.id == album.id), 0)

    def picture(self, photo):
        if photo.more.get("type") in AS_IT_IS:
            return self._file(photo, "original?edited=true" if photo.more["edited"] else "original")
        try:  # a phone's own format: Immich has it as JPEG, in full size when it is set up to keep that
            data = self._file(photo, "thumbnail?size=fullsize")
            if data[4:8] != b"ftyp":
                return data
        except NotThere:
            pass
        return self._file(photo, "thumbnail?size=preview")

    def _file(self, photo, which):
        return self.home.get(f"{self.api}/assets/{photo.id}/{which}", {"x-api-key": self.key["x-api-key"]},
                             limit=LARGEST, timeout=60)
