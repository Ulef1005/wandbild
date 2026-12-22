"""Albums from elsewhere, tried against a small server that answers like Immich. Names and photos are invented."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from pictures import jpeg
from wandbild import albums, db, kit, library, web

KEY = "an-invented-key"
LAKE, PARTY = "00000000-0000-4000-8000-0000000000a1", "00000000-0000-4000-8000-0000000000a2"


def number(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


class Server:
    """Two albums; `photos` is what each holds. `asked` is every request that came in."""

    def __init__(self):
        self.photos = {LAKE: [self.photo(1), self.photo(2)], PARTY: [self.photo(2), self.photo(3)]}
        self.names = {LAKE: "Summer 2025: Lake", PARTY: "Birthday"}
        self.asked, self.failing, self.ignores_albums, self.colours = [], {}, False, {}

    @staticmethod
    def photo(n, **more):
        return {"id": number(n), "type": "IMAGE", "originalFileName": f"IMG_{n}.jpg", "originalMimeType": "image/jpeg",
                "localDateTime": "2025-07-14T18:20:00.000Z", "visibility": "timeline", "isTrashed": False} | more

    def answer(self, method, path, query, body):
        if path == "/api/albums":
            return [{"id": key, "albumName": name, "assetCount": len(self.photos[key])} for key, name in self.names.items()]
        if path == "/api/search/metadata" and method == "POST":
            found = [one for key, some in self.photos.items() if self.ignores_albums or key in body["albumIds"] for one in some]
            start = (body["page"] - 1) * 2
            return {"assets": {"items": found[start:start + 2], "nextPage": str(body["page"] + 1) if found[start + 2:] else None}}
        n = int(path.split("/")[3][-12:])
        if self.failing.get(n) == "heic" and "original" in path:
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
    connected.photos[LAKE] += [connected.photo(4, type="VIDEO"), connected.photo(5, isTrashed=True),
                               connected.photo(6, visibility="locked"), connected.photo(7, isArchived=True)]
    albums.update_due()
    assert here() == set()
    albums.choose("immich", [LAKE])
    albums.update_due()
    assert here() == {"1", "2"} and state()["photos"] == 2 and not state()["error"]
    photo = of(1)
    assert photo["private"] and photo["taken"] == "2025-07-14" and photo["title"] == ""
    assert set(photo["tags"]) == {"summer", "summer-2025-lake", "wide"}
    assert {(method, path.split("?")[0]) for method, path in connected.asked if method != "GET"} == {("POST", "/api/search/metadata")}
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


def test_nothing_is_lost_when_the_server_fails(connected):
    albums.choose("immich", [LAKE])
    albums.update("immich")
    names, connected.names = connected.names, {PARTY: "Birthday"}
    albums.update("immich")
    assert here() == {"1", "2"} and "No longer there: Summer 2025: Lake" in state()["error"]
    connected.names, connected.answer = names, lambda *_: 404
    albums.update("immich")
    assert here() == {"1", "2"} and state()["error"]


def test_a_server_that_does_not_know_the_filter_never_empties_itself_onto_the_wall(connected):
    connected.ignores_albums = True
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == set() and "too old" in state()["error"]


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
    assert len(library.find()) == 1


def test_a_phones_format_comes_as_jpeg_and_a_damaged_photo_stops_no_other(connected, monkeypatch):
    monkeypatch.setattr(web, "BACKOFF", 0)
    connected.photos[LAKE] = [connected.photo(1, originalMimeType="image/heic"), connected.photo(9), connected.photo(3)]
    connected.failing = {1: "heic", 9: 500}
    albums.choose("immich", [LAKE])
    albums.update("immich")
    assert here() == {"1", "3"} and "1 photo could not be fetched" in state()["error"]
    connected.failing = {9: "heic"}
    albums.update("immich")
    assert "HEIC" in state()["refused"][0] and not state()["error"]
    connected.failing = {}
    albums.look("immich")
    albums.update_due()
    assert here() == {"1", "3", "9"}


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
