"""Albums from elsewhere, tried against a small server that answers like Immich. Names and photos are invented."""
import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from pictures import jpeg
from wandbild import albums, db, kit, library, secrets, web

KEY = "an-invented-key"
LAKE, PARTY = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"


def number(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


class Server:
    """Two albums; `photos` is what each holds. `asked` is every request that came in."""

    def __init__(self):
        self.photos = {LAKE: [self.photo(1), self.photo(2)], PARTY: [self.photo(2), self.photo(3)]}
        self.names = {LAKE: "Summer 2025: Lake", PARTY: "Birthday"}
        self.asked, self.failing, self.ignores_albums, self.colours = [], {}, (), {}

    @staticmethod
    def photo(n, **more):
        return {"id": number(n), "isImage": True, "isTrashed": False, "visibility": "timeline", "localOffsetHours": 2,
                "fileCreatedAt": "2025-07-14T23:20:00.000Z"} | more

    def answer(self, method, path, query, body):
        if path == "/api/albums":
            return [{"id": key, "albumName": name, "assetCount": len(self.photos[key])} for key, name in self.names.items()]
        if path.startswith("/api/timeline/"):
            found = [one for key, some in self.photos.items() if path.rsplit("/", 1)[1] in self.ignores_albums or [key] == query["albumId"] for one in some]
            count = Counter(one["fileCreatedAt"][:7] for one in found)
            if path.endswith("buckets"):
                return [{"timeBucket": f"{month}-01", "count": count[month]} for month in sorted(count, reverse=query["order"] == ["desc"])]
            some = [one for one in found if one["fileCreatedAt"][:7] == query["timeBucket"][0][:7]]
            return {key: [one[key] for one in some] for key in ("id", "isImage", "isTrashed", "visibility", "fileCreatedAt",
                                                                "localOffsetHours")}
        n = int(path.split("/")[3][-12:])
        if path.count("/") == 3:
            return {"id": number(n), "originalMimeType": "image/heic" if self.failing.get(n) == "heic" else "image/jpeg"}
        if self.failing.get(n) in ("heic", "mislabelled") and "original" in path:
            return b"\0\0\0\x18ftypheic"
        if isinstance(self.failing.get(n), int) or (self.failing.get(n) == "heic" and query.get("size") == ["fullsize"]):
            return self.failing[n] if self.failing[n] != "heic" else 302
        return jpeg(self.colours.get(n, (n * 20, 90, 120)), (400, 300))


@pytest.fixture
def immich(home):
    kit._found.clear()
    server = Server()

    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            place = urlsplit(self.path)
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
            server.asked.append((self.command, self.path))
            got = 401 if self.headers.get("x-api-key") != KEY else server.answer(self.command, place.path, parse_qs(place.query), body)
            data = b"" if isinstance(got, int) else got if isinstance(got, bytes) else json.dumps(got).encode()
            self.send_response(got if isinstance(got, int) else 200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

        def log_message(self, *_):
            pass
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    server.address = f"http://127.0.0.1:{http.server_port}"
    yield server
    http.shutdown()
    http.server_close()
    albums._changes.clear()
    albums._failed.clear()


@pytest.fixture
def connected(immich):
    albums.connect("immich", {"address": immich.address + "/", "key": KEY})
    return immich


def state() -> dict:
    return albums.sources()[0]


def here() -> set[str]:
    return {picture["origin_id"][-1] for picture in library.find() if picture["origin"] == "immich"}


def of(n: int) -> dict:
    return next(picture for picture in library.find() if picture["origin_id"] == number(n))


def test_a_wrong_key_or_address_is_not_saved(immich):
    for values, words in (({"address": immich.address, "key": "wrong"}, "refused"), ({"address": immich.address}, "missing"),
                          ({"address": "photos.example", "key": KEY}, "starts with")):
        with pytest.raises(kit.NeedsSetup, match=words):
            albums.connect("immich", values)
    assert not state()["connected"] and state()["secrets"] == []


def test_the_key_is_encrypted_and_never_told(connected):
    assert state()["connected"] and state()["secrets"] == ["key"] and KEY not in json.dumps(albums.sources())
    assert KEY.encode() not in (db.data_dir() / db.FILE).read_bytes()
    albums.connect("immich", {"address": connected.address, "key": ""})
    assert len(albums.offered("immich")) == 2


def test_the_photos_of_the_chosen_albums_arrive_and_nothing_is_changed_there(connected):
    connected.photos[LAKE] += [connected.photo(4, isImage=False), connected.photo(5, isTrashed=True),
                               connected.photo(6, visibility="locked"), connected.photo(7, visibility="archive")]
    albums.update_due()
    assert here() == set()
    albums.choose("immich", [LAKE])
    albums.update_due()
    assert here() == {"1", "2"} and state()["photos"] == 2 and not state()["error"]
    photo = of(1)
    assert photo["private"] and photo["taken"] == "2025-07-15" and photo["title"] == ""
    assert set(photo["tags"]) == {"summer", "summer-2025-lake", "wide"}
    assert {method for method, _ in connected.asked} == {"GET"}
    before = len(connected.asked)
    albums.update_due()
    assert len(connected.asked) == before  # not due yet


def test_it_keeps_up_with_the_albums(connected):
    albums.choose("immich", [LAKE, PARTY])
    albums.update("immich")
    assert here() == {"1", "2", "3"} and {"birthday", "summer-2025-lake"} <= set(of(2)["tags"])
    connected.photos[LAKE] = [connected.photo(8)]
    connected.asked.clear()
    albums.look("immich")
    albums.update_due()
    assert here() == {"2", "3", "8"} and "summer-2025-lake" not in of(2)["tags"]
    assert sum("/original" in path for _, path in connected.asked) == 1  # what is here is not fetched again
    albums.choose("immich", [])
    albums.update_due()
    assert here() == set() and not list(library.folder().glob("*.jpg"))


def test_a_long_album_comes_month_by_month(connected):
    connected.photos[LAKE] = [connected.photo(n, fileCreatedAt=f"2025-0{n}-10T10:00:00.000Z") for n in range(1, 6)]
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == {"1", "2", "3", "4", "5"} and of(5)["taken"] == "2025-05-10"


def test_nothing_is_lost_when_the_server_fails(connected):
    albums.choose("immich", [LAKE])
    albums.update("immich")
    names, connected.names = connected.names, {PARTY: "Birthday"}
    albums.update("immich")
    assert here() == {"1", "2"} and "No longer there: Summer 2025: Lake" in state()["error"]
    connected.names, connected.answer = names, lambda *_: 404
    albums.update("immich")
    assert here() == {"1", "2"} and state()["error"]


@pytest.mark.parametrize("parts", [("buckets", "bucket"), ("bucket",)])
def test_a_server_that_does_not_know_the_filter_never_empties_itself_onto_the_wall(connected, parts):
    connected.ignores_albums = parts
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == set() and "does not list one album" in state()["error"]


def test_what_a_person_decides_here_stays(connected):
    mine = library.add(jpeg((20, 90, 120), (400, 300)), "mine.jpg")  # the same file as photo 1
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert "summer-2025-lake" in library.get(mine["id"])["tags"]
    library.remove([of(2)["id"]])
    library.change([mine["id"]], {"remove_tags": ["summer-2025-lake"], "add_tags": ["sea"]})
    albums.update("immich")
    assert here() == set() and "summer-2025-lake" not in library.get(mine["id"])["tags"]
    albums.disconnect("immich")
    albums.update_due()
    assert library.get(mine["id"])["tags"] and not state()["connected"] and state()["secrets"] == [] and state()["photos"] == 0


def test_the_same_file_twice_stays_until_both_are_gone(connected):
    connected.photos[LAKE] = [connected.photo(1), connected.photo(2)]
    connected.colours = {2: (20, 90, 120)}
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert len(library.find()) == 1
    connected.photos[LAKE].pop(0)
    albums.update("immich")
    assert len(library.find()) == 1 and "summer-2025-lake" in library.find()[0]["tags"]
    connected.photos[LAKE].clear()
    albums.update("immich")
    assert library.find() == []


def test_a_file_in_two_albums_loses_only_the_tag_of_the_one_it_left(connected):
    connected.photos = {LAKE: [connected.photo(1)], PARTY: [connected.photo(2)]}
    connected.colours = {2: (20, 90, 120)}
    albums.choose("immich", [LAKE, PARTY])
    albums.update("immich")
    assert {"summer-2025-lake", "birthday"} <= set(library.find()[0]["tags"])
    albums.choose("immich", [PARTY])
    albums.update("immich")
    assert "summer-2025-lake" not in library.find()[0]["tags"] and "birthday" in library.find()[0]["tags"]


def test_a_tag_the_picture_had_before_is_never_taken_off(connected):
    mine = library.add(jpeg((20, 90, 120), (400, 300)), "mine.jpg", tags=["summer-2025-lake"])
    albums.choose("immich", [LAKE])
    albums.update("immich")
    albums.disconnect("immich")
    albums.update_due()
    assert "summer-2025-lake" in library.get(mine["id"])["tags"] and here() == set()


def test_a_source_whose_file_is_gone_can_still_be_disconnected(connected, monkeypatch):
    albums.choose("immich", [LAKE])
    albums.update("immich")
    monkeypatch.setattr(kit, "add_ons", lambda kind: {})
    assert state()["connected"] and here() == {"1", "2"}
    albums.disconnect("immich")
    albums.update_due()
    assert here() == set() and albums.sources() == []


def test_photos_that_could_not_be_removed_after_a_disconnect_are_tried_again(connected, monkeypatch):
    albums.choose("immich", [LAKE])
    albums.update("immich")
    remove = library.remove
    monkeypatch.setattr(library, "remove", lambda numbers: 1 / 0)
    albums.disconnect("immich")
    albums.update_due()
    assert here() == {"1", "2"} and state()["error"] and not state()["connected"]
    monkeypatch.setattr(library, "remove", remove)
    albums.update("immich")
    assert here() == set() and db.setting("albums.immich.state") is None


def test_a_large_server_that_ignores_the_album_gives_nothing(connected, monkeypatch):
    monkeypatch.setattr(albums, "MOST", 2)
    connected.ignores_albums = ("buckets", "bucket")
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == set() and state()["error"]


def test_a_phones_format_comes_as_jpeg_and_a_damaged_photo_stops_no_other(connected, monkeypatch):
    monkeypatch.setattr(web, "BACKOFF", 0)
    connected.photos[LAKE] = [connected.photo(1), connected.photo(9), connected.photo(3)]
    connected.failing = {1: "heic", 9: 500}
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == {"1", "3"} and "1 photo could not be fetched" in state()["error"]
    connected.failing = {9: "mislabelled"}
    albums.update("immich")
    assert "HEIC" in state()["refused"][0] and not state()["error"]
    connected.failing = {}
    albums.look("immich")
    albums.update_due()
    assert here() == {"1", "3", "9"}


def test_damaged_photos_keep_no_others_away(connected, monkeypatch):
    monkeypatch.setattr(web, "BACKOFF", 0)
    connected.photos[LAKE] = [connected.photo(n) for n in range(1, 8)]
    connected.failing = dict.fromkeys(range(1, 6), 404)
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == set()
    albums.update("immich")
    assert here() == {"6", "7"}


def test_a_mistake_waits_before_the_next_try(connected, monkeypatch):
    def broken(*_):
        raise RuntimeError("no")
    monkeypatch.setattr(albums, "_copy", broken)
    albums.choose("immich", [LAKE])
    albums.update_due()
    before = len(connected.asked)
    albums.update_due()
    assert len(connected.asked) == before and "RuntimeError" in state()["error"]


def test_a_key_that_may_not_fetch_photos_is_named(connected):
    connected.failing = {1: 403}
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert "permissions" in state()["error"]


@pytest.mark.parametrize("album, tag", [("Oma & Opa", "oma-opa"), ("\U0001f3d6", None), ("Square", None), ("Sommer", "summer"),
                                        ("x" * 39 + " and more", "x" * 39)])
def test_an_album_becomes_a_tag(album, tag):
    assert albums.tag_of(album) == tag


def test_a_change_during_an_update_counts(connected, monkeypatch):
    copy, albums_left = albums._copy, [[PARTY]]

    def meanwhile(*given):
        got = copy(*given)
        if albums_left:
            albums.choose("immich", albums_left.pop())
        return got
    monkeypatch.setattr(albums, "_copy", meanwhile)
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == {"2", "3"} and [album["name"] for album in state()["chosen"]] == ["Birthday"]


def test_a_photo_stays_while_it_is_in_a_very_long_album(connected, monkeypatch):
    monkeypatch.setattr(albums, "MOST", 2)
    albums.choose("immich", [LAKE])
    albums.update("immich")
    library.change([of(1)["id"]], {"add_tags": ["sea"]})
    connected.photos[LAKE] = [connected.photo(8), connected.photo(9), *connected.photos[LAKE]]
    albums.look("immich")
    albums.update("immich")
    assert {"1", "2"} <= here() and "sea" in of(1)["tags"] and len(here()) <= 4
    connected.photos[LAKE] = connected.photos[LAKE][:2]
    albums.look("immich")
    albums.update("immich")
    assert here() == {"8", "9"}


def test_an_album_chosen_at_the_last_moment_keeps_its_photos(connected, monkeypatch):
    albums.choose("immich", [LAKE, PARTY])
    albums.update("immich")
    library.change([of(3)["id"]], {"add_tags": ["sea"]})
    albums.choose("immich", [LAKE])
    setting, chosen = db.setting, []

    def read(key, *default):  # the last thing an update reads before it removes photos
        if key.endswith(".state") and not chosen:
            chosen.append(1)
            albums.choose("immich", [LAKE, PARTY])
        return setting(key, *default)
    monkeypatch.setattr(db, "setting", read)
    albums.update("immich")
    assert chosen and here() == {"1", "2", "3"} and "sea" in of(3)["tags"]


def test_an_address_and_its_key_are_saved_together(connected, monkeypatch):
    def fails(*_):
        raise OSError("the disk is full")
    monkeypatch.setattr(db, "put_settings", fails)
    before = secrets.get("albums.immich.key")
    monkeypatch.setattr(albums, "_list", lambda place: [])
    with pytest.raises(OSError):
        albums.connect("immich", {"address": connected.address, "key": "another"})
    assert secrets.get("albums.immich.key") == before


def test_an_album_that_is_too_large_to_look_through_loses_nothing(connected, monkeypatch):
    albums.choose("immich", [LAKE])
    albums.update("immich")
    monkeypatch.setattr(albums, "LISTED", 1)
    albums.look("immich")
    albums.update("immich")
    assert here() == {"1", "2"} and "too large" in state()["error"]
