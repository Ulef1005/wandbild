"""Wikimedia Commons whole-archive search, with made-up answers in the shape MediaWiki returns."""
import importlib
import threading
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
            "1490",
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


def test_multi_artist_html_keeps_separators(home):
    pages = [
        file(1, "comma.jpg", artist='<a href="https://example/a">Alice</a>, <a href="https://example/b">Bob</a>'),
        file(2, "semi.jpg", artist="<a>Alice</a>; <a>Bob</a>"),
        file(3, "and.jpg", artist="<a>Alice</a> and <a>Bob</a>"),
        file(4, "br.jpg", artist="Alice<br>Bob"),
        file(5, "adjacent.jpg", artist="<a>Alice</a><a>Bob</a>"),
    ]
    works = ask(Net(pages))
    assert [work.artist for work in works] == ["Alice, Bob", "Alice; Bob", "Alice and Bob", "Alice Bob", "Alice Bob"]


def test_years_before_1500_are_kept(home):
    pages = [
        file(1, "baroque.jpg", date="circa 1650"),
        file(2, "medieval.jpg", date="1200"),
    ]
    works = ask(Net(pages))
    assert [work.date for work in works] == ["1650", "1200"]


def test_large_url_scales_by_long_side(home):
    pages = [
        file(1, "portrait.jpg", wide=2000, high=8000),
        file(2, "pano.jpg", wide=20000, high=3000),
        file(3, "normal.jpg", wide=3000, high=2000),
    ]
    works = ask(Net(pages))
    assert [work.image for work in works] == [
        "https://up.example/thumb/portrait.jpg/960px-portrait.jpg?x=1",
        "https://up.example/thumb/pano.jpg/3840px-pano.jpg?x=1",
        "https://up.example/normal.jpg",
    ]


def test_api_error_raises_needs_setup(home):
    with pytest.raises(kit.NeedsSetup, match=r"^Commons sent an error: ratelimited$"):
        ask(Net([], answer={"error": {"code": "ratelimited"}}), "sea")
    with pytest.raises(kit.NeedsSetup, match=r"^Commons sent an error: unknown$"):
        ask(Net([], answer={"error": {}}), "sea")


def test_broken_page_is_skipped_alone(home):
    pages = [
        {"pageid": 1, "title": "File:bad_str.jpg", "imageinfo": "x"},
        file(2, "bad_width.jpg", wide="wide", high=2000),
        file(3, "good.jpg", licence="cc0"),
    ]
    works = ask(Net(pages))
    assert [work.id for work in works] == ["3"]


def _check_one_commons_request_at_a_time(run_first, run_second):
    kit.add_ons("art")
    museums = importlib.import_module("wandbild.art.museums")
    state_lock = threading.Lock()
    active = 0
    max_active = 0
    first_entered = threading.Event()
    second_entered = threading.Event()

    class SlowNet(kit.Search):
        def __init__(self):
            super().__init__(0, ("commons",), now=datetime(2026, 12, 23), language="en")

        def json(self, url, headers=None):
            nonlocal active, max_active
            if not url.startswith(museums.COMMONS):
                return {"query": {"pages": {}}}
            with state_lock:
                active += 1
                max_active = max(max_active, active)
                first = not first_entered.is_set()
                if first:
                    first_entered.set()
                else:
                    second_entered.set()
            try:
                if first:
                    second_entered.wait(timeout=1.0)
                return {"query": {"pages": {}}}
            finally:
                with state_lock:
                    active -= 1

    errors = []

    def invoke(fn):
        try:
            fn(SlowNet(), museums)
        except Exception as error:  # noqa: BLE001 - asserted below
            errors.append(error)

    first = threading.Thread(target=invoke, args=(run_first,))
    second = threading.Thread(target=invoke, args=(run_second,))
    first.start()
    assert first_entered.wait(timeout=2)
    second.start()
    first.join(timeout=3)
    second.join(timeout=3)
    assert not first.is_alive() and not second.is_alive()
    assert not errors
    assert max_active == 1


def test_searches_run_one_request_at_a_time(home):
    _check_one_commons_request_at_a_time(
        lambda net, _museums: ask(net, "sea"),
        lambda net, _museums: ask(net, "sky"),
    )


def test_museums_and_commons_run_one_request_at_a_time(home):
    _check_one_commons_request_at_a_time(
        lambda net, museums: museums.ask(net, museums.COMMONS, action="query"),
        lambda net, _museums: ask(net, "sky"),
    )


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
