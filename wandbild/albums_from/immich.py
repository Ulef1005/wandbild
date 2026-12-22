"""Albums of an Immich server at home. Written from Immich's public API description; it only reads."""
import re
from datetime import datetime, timedelta
from urllib.parse import urlencode

from wandbild.kit import Album, Albums, NeedsSetup, NotThere, Photo, album_source, secret, text

ID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
AS_IT_IS = ("image/jpeg", "image/png", "image/webp")
LARGEST = 60 * 1024 * 1024
NOT_ONE_ALBUM = "This version of Immich does not list one album."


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
                for album in self._ask("/albums") if ID.fullmatch(album["id"])]

    def photos(self, album):
        """From the timeline of the album. Immich's search would leave out what other people added to a shared album."""
        which = {"albumId": album.id, "isTrashed": "false", "order": "desc"}
        months = self._ask("/timeline/buckets", which)
        found = sum(month["count"] for month in months)
        if found > album.count and found > self._count(album):  # never every photo of the server
            raise NeedsSetup(NOT_ONE_ALBUM)
        for month in months:
            some = self._ask("/timeline/bucket", which | {"timeBucket": month["timeBucket"]})
            if len(some["id"]) > month["count"]:
                raise NeedsSetup(NOT_ONE_ALBUM)
            for number, image, trashed, seen, taken, hours in zip(
                    some["id"], some["isImage"], some["isTrashed"], some["visibility"], some["fileCreatedAt"],
                    some["localOffsetHours"], strict=True):
                if image and not trashed and seen == "timeline" and ID.fullmatch(number):
                    there = datetime.fromisoformat(taken[:19]) + timedelta(hours=hours)
                    yield Photo(number, taken=there.date().isoformat())

    def picture(self, photo):
        about = self._ask(f"/assets/{photo.id}")
        if about.get("originalMimeType") in AS_IT_IS:
            return self._file(photo, "original?edited=true" if about.get("isEdited") else "original")
        try:  # a phone's own format: Immich has it as JPEG, in full size when it is set up to keep that
            data = self._file(photo, "thumbnail?size=fullsize")
            if data[4:8] != b"ftyp":
                return data
        except NotThere:
            pass
        return self._file(photo, "thumbnail?size=preview")

    def _count(self, album):
        return next((one.count for one in self.albums() if one.id == album.id), 0)

    def _ask(self, path, values=None):
        return self.home.json(self.api + path + ("?" + urlencode(values) if values else ""), self.key)

    def _file(self, photo, which):
        return self.home.get(f"{self.api}/assets/{photo.id}/{which}", {"x-api-key": self.key["x-api-key"]},
                             limit=LARGEST, timeout=60)
