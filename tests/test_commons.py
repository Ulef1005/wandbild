"""Wikimedia Commons whole-archive search, with made-up answers in the shape MediaWiki returns."""
import threading
import time
import urllib.parse
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from wandbild import app as app_module
from wandbild import auth, db, kit, web


def file(
    pageid,
    name,
    *,
    licence="pd",
    licence_name=None,
    artist=None,
    date=None,
    wide=3000,
    high=2000,
    mime="image/jpeg",
    drop=(),
):
    ext = {}
    if licence is not None:
        ext["License"] = {"value": licence}
    if licence_name is not None:
        ext["LicenseShortName"] = {"value": licence_name}
    if artist is not None:
        ext["Artist"] = {"value": artist}
    if date is not None:
        ext["DateTimeOriginal"] = {"value": date}
    info = {
        "width": wide,
        "height": high,
        "mime": mime,
        "url": f"https://up.example/{name}",
        "descriptionurl": f"https://commons.example/File:{name}",
        "thumburl": f"https://up.example/thumb/{name}/500px-{name}?x=1",
        "extmetadata": ext,
    }
    for key in drop:
        info.pop(key, None)
    return {"pageid": pageid, "title": f"File:{name}", "imageinfo": [info]}


class Net(kit.Search):
    def __init__(self, pages, page=0, museums=("commons",), **more):
        super().__init__(page, museums, now=datetime(2026, 12, 23), language="en")
        self.pages, self.extra, self.asked = pages, more, []

    def json(self, url, headers=None):
        words = {key: value[0] for key, value in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        self.asked.append(words)
        payload = {"query": {"pages": {str(i): page for i, page in enumerate(self.pages)}}} if self.pages else {}
        return payload | self.extra.get("answer", {})


def ask(net, words="sea"):
    return kit.add_ons("art")["commons"].make(words, net)


def _find_entry(payload, entry_id):
    if isinstance(payload, dict):
        if payload.get("id") == entry_id:
            return payload
        for value in payload.values():
            found = _find_entry(value, entry_id)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _find_entry(value, entry_id)
            if found is not None:
                return found
    return None


def test_pd_and_cc0_files_return_expected_fields(home):
    pages = [
        file(
            101,
            "Water Lilies.jpg",
            licence="pd",
            artist='<a href="https://commons.example/Monet">Claude Monet</a>',
            date="circa 1899-05-01",
            wide=5000,
            high=3000,
        ),
        file(
            202,
            "Harbour.jpeg",
            licence="cc0",
            licence_name="CC0 1.0",
            artist="Unknown",
            date="1490",
            wide=3000,
            high=2000,
        ),
    ]
    net = Net(pages, page=2, answer={"continue": {"gsroffset": 72}})
    works = ask(net, '-sea "old"')
    assert works == [
        kit.Work(
            "101",
            "Water Lilies",
            "Claude Monet",
            "1899",
            "https://up.example/thumb/Water Lilies.jpg/500px-Water Lilies.jpg?x=1",
            "https://up.example/thumb/Water Lilies.jpg/3840px-Water Lilies.jpg?x=1",
            "https://commons.example/File:Water Lilies.jpg",
            "Public domain",
            "Wikimedia Commons",
            pixels=5000,
        ),
        kit.Work(
            "202",
            "Harbour",
            "Unknown",
            "",
            "https://up.example/thumb/Harbour.jpeg/500px-Harbour.jpeg?x=1",
            "https://up.example/Harbour.jpeg",
            "https://commons.example/File:Harbour.jpeg",
            "CC0 1.0",
            "Wikimedia Commons",
            pixels=3000,
        ),
    ]
    assert net.more is True
    assert len(net.asked) == 1
    query = net.asked[0]
    assert query["action"] == "query"
    assert query["generator"] == "search"
    assert query["gsrsearch"] == "sea old filetype:bitmap"
    assert query["gsrnamespace"] == "6"
    assert query["gsrlimit"] == "24"
    assert query["gsroffset"] == "48"
    assert query["prop"] == "imageinfo"
    assert query["iiprop"] == "url|size|mime|extmetadata"
    assert query["iiurlwidth"] == "500"
    assert query["iiextmetadatafilter"] == "License|LicenseShortName|Artist|DateTimeOriginal"


def test_unfree_wrong_type_small_or_incomplete_files_are_left_out(home):
    pages = [
        file(1, "sa.jpg", licence="cc-by-sa-4.0"),
        file(2, "by.jpg", licence="cc-by-4.0"),
        file(3, "none.jpg", licence=None),
        file(4, "pic.png", mime="image/png"),
        file(5, "small.jpg", wide=1000, high=1500),
        {"pageid": 6, "title": "File:noinfo.jpg"},
        file(7, "nourl.jpg", drop=("url",)),
        file(8, "nopage.jpg", drop=("descriptionurl",)),
        file(9, "nothumb.jpg", drop=("thumburl",)),
        file(10, "ok.jpg", licence="cc0"),
    ]
    net = Net(pages)
    works = ask(net)
    assert [(work.id, work.licence) for work in works] == [("10", "CC0")]
    assert net.more is False


def test_request_sends_wandbild_user_agent(home, monkeypatch):
    seen = {}

    def fake_request(url, **kwargs):
        seen["url"] = url
        seen["headers"] = kwargs.get("headers") or {}
        return b'{"query": {"pages": {}}}'

    monkeypatch.setattr(web, "request", fake_request)
    assert ask(kit.Search(0, ("commons",), now=datetime(2026, 12, 23), language="en"), "sea") == []
    assert seen["headers"]["User-Agent"].startswith("Wandbild/")
    assert "https://github.com/Ulef1005/wandbild" in seen["headers"]["User-Agent"]


def test_switched_off_or_empty_words_make_no_request(home):
    off = Net([file(1, "ok.jpg")], museums=())
    assert ask(off, "sea") == [] and off.asked == []
    blank = Net([file(1, "ok.jpg")])
    assert ask(blank, "") == [] and blank.asked == []
    signs = Net([file(1, "ok.jpg")])
    assert ask(signs, "-:!") == [] and signs.asked == []


def test_rate_limited_raises_needs_setup(home):
    class LimitedNet(kit.Search):
        def __init__(self):
            super().__init__(0, ("commons",), now=datetime(2026, 12, 23), language="en")

        def json(self, url, headers=None):
            raise web.RateLimited("Commons: HTTP 429")

    with pytest.raises(kit.NeedsSetup, match=r"^Commons asks us to wait\. Try again in a few minutes\.$"):
        ask(LimitedNet(), "sea")


def test_searches_run_one_request_at_a_time(home):
    state_lock = threading.Lock()
    active = 0
    max_active = 0
    started = threading.Event()

    class SlowNet(kit.Search):
        def __init__(self):
            super().__init__(0, ("commons",), now=datetime(2026, 12, 23), language="en")

        def json(self, url, headers=None):
            nonlocal active, max_active
            with state_lock:
                active += 1
                max_active = max(max_active, active)
            started.set()
            try:
                time.sleep(0.05)
                return {"query": {"pages": {}}}
            finally:
                with state_lock:
                    active -= 1

    errors = []

    def run(words):
        try:
            ask(SlowNet(), words)
        except Exception as error:  # noqa: BLE001 - asserted below
            errors.append(error)

    first = threading.Thread(target=run, args=("sea",))
    second = threading.Thread(target=run, args=("sky",))
    first.start()
    assert started.wait(timeout=2)
    second.start()
    first.join(timeout=2)
    second.join(timeout=2)
    assert not first.is_alive() and not second.is_alive()
    assert not errors
    assert max_active == 1


def test_api_lists_and_switches_off_commons(home, monkeypatch):
    monkeypatch.setenv("APP_NO_ENGINE", "1")
    auth._failed.clear()
    with TestClient(app_module.app, client=("192.168.1.5", 5000), headers={"X-Wandbild": "1"}) as client:
        assert client.post("/api/v1/setup", json={"password": "a long one", "paintings": False}).status_code == 200
        listed = client.get("/api/v1/museums").json()
        entry = _find_entry(listed, "commons:commons")
        assert entry is not None and entry["name"] == "Wikimedia Commons"
        off = client.put("/api/v1/museums", json={"off": ["commons:commons"]})
        assert off.status_code == 200
    assert db.setting("museums_off") == ["commons:commons"]
