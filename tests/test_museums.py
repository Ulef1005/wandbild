"""Museums around the world, with made-up answers in the shape that Wikidata and Wikimedia Commons use."""
import sqlite3
import threading
import urllib.parse
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from wandbild import app as app_module
from wandbild import auth, db, kit

BELVEDERE, PRADO = "Q303139", "Q160112"


def says(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"snaktype": "value", "datavalue": {"value": value}}}


def time(year, precision=9):
    return says({"time": f"+{year:04}-00-00T00:00:00Z", "precision": precision})


def painting(file, *, made=None, by="Q50", at=BELVEDERE, name="Waves"):
    claims = {"P18": [says(file)], "P195": [says({"id": at})], "P170": [says({"id": by})] if by else
              [{"rank": "normal", "mainsnak": {"snaktype": "somevalue"}}]}
    return {"labels": {"en": {"value": name}}, "claims": claims | ({"P571": [made]} if made else {})}


def file(name, licence="pd", wide=3000, high=2000, mime="image/jpeg"):
    return {"title": f"File:{name}", "imageinfo": [{
        "width": wide, "height": high, "mime": mime, "url": f"https://up.example/{name}", "descriptionurl": f"https://commons.example/{name}",
        "thumburl": f"https://up.example/thumb/{name}/500px-{name}?x=1",
        "extmetadata": {"License": {"value": licence}, "LicenseShortName": {"value": "Public domain"}}}]}


class Net(kit.Search):
    def __init__(self, works, files, page=0, museums=(BELVEDERE, PRADO), **more):
        super().__init__(page, museums, now=datetime(2026, 12, 23), language="en")
        self.works, self.pages, self.extra, self.asked = works, files, more, []

    def json(self, url, headers=None):
        words = {key: value[0] for key, value in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
        self.asked.append(words)
        if words.get("list") == "search":
            return {"query": {"search": [{"title": number} for number in self.works]}} | self.extra.get("search", {})
        if words["action"] == "wbgetentities":
            makers = {"Q50": {"labels": {"en": {"value": "An Old Master"}}, "claims": {"P570": [time(1900)]}},
                      "Q51": {"labels": {"en": {"value": "A Modern One"}}, "claims": {"P570": [time(1960)]}},
                      "Q52": {"labels": {"en": {"value": "Still Alive"}}, "claims": {}}}
            return {"entities": {number: (self.works | makers)[number] for number in words["ids"].split("|")}}
        return {"query": {"pages": {str(i): page for i, page in enumerate(self.pages)}} | self.extra.get("moved", {})}


def ask(net, words="sea"):
    return kit.add_ons("art")["museums"].make(words, net)


def test_a_work_comes_with_its_museum_and_licence(home):
    net = Net({"Q1": painting("a.jpg", made=time(1890), at=PRADO)}, [file("a.jpg", wide=9000)], search={"continue": {}})
    assert ask(net) == [kit.Work("Q1", "Waves", "An Old Master", "1890", "https://up.example/thumb/a.jpg/500px-a.jpg?x=1",
                                 "https://up.example/thumb/a.jpg/3840px-a.jpg?x=1", "https://commons.example/a.jpg", "Public domain",
                                 "Prado, Madrid", pixels=9000)]
    assert net.more and len(net.asked) == 4


@pytest.mark.parametrize("change", [{"licence": "cc-by-sa-4.0"}, {"licence": ""}, {"mime": "image/tiff"}, {"wide": 900, "high": 1500}])
def test_a_file_that_is_not_free_or_too_small_is_left_out(home, change):
    works = {"Q1": painting("a.jpg", made=time(1700)), "Q2": painting("b.jpg", made=time(1700))}
    assert [work.id for work in ask(Net(works, [file("a.jpg", **change), file("b.jpg", licence="cc0")]))] == ["Q2"]


@pytest.mark.parametrize("by, made, free", [
    ("Q50", None, True), ("Q51", time(1930), False), ("Q52", None, False), (None, time(1620), True), (None, time(1900), False),
    (None, time(1801, 7), False)])  # only "19th century" is known: that can be 1899
def test_a_work_that_may_be_protected_in_europe_is_left_out(home, by, made, free):
    assert bool(ask(Net({"Q1": painting("a.jpg", by=by, made=made)}, [file("a.jpg")]))) is free


def test_a_file_without_any_facts_leaves_the_others(home):
    works = {number: painting(f"{number}.jpg", made=time(1700)) for number in ("Q1", "Q2", "Q3")}
    files = [file(f"{number}.jpg") for number in works]
    del files[0]["imageinfo"][0]["extmetadata"]
    files[1]["imageinfo"][0]["extmetadata"] = None
    assert [work.id for work in ask(Net(works, files))] == ["Q3"]


def test_a_renamed_file_is_found(home):
    net = Net({"Q1": painting("a_b.jpg", made=time(1700))}, [file("New.jpg")], moved={
        "normalized": [{"from": "File:a_b.jpg", "to": "File:A b.jpg"}], "redirects": [{"from": "File:A b.jpg", "to": "File:New.jpg"}]})
    assert ask(net)[0].image == "https://up.example/New.jpg"


def test_only_museums_that_are_on_are_asked_and_signs_do_nothing(home):
    net = Net({}, [], page=2, museums=(PRADO,))
    assert ask(net, '-sea haswbstatement:P31="Q5"') == [] and not net.more
    search = net.asked[0]
    assert search["srsearch"] == "sea haswbstatement P31 Q5 haswbstatement:P31=Q3305213 haswbstatement:P18 haswbstatement:P195=Q160112"
    assert search["sroffset"] == "48"
    ask(both := Net({}, []))
    assert both.asked[0]["srsearch"].endswith(" haswbstatement:P195=Q303139|P195=Q160112")  # Wikidata's way to say "or"
    assert ask(Net({}, [], museums=())) == [] and ask(quiet := Net({}, []), "-:!") == [] and quiet.asked == []


def test_every_museum_is_listed_once():
    museums = kit.add_ons("art")["museums"].museums
    assert len({museum.id for museum in museums}) == len({museum.name for museum in museums}) == len(museums) == 54
    assert all(museum.country for source in kit.add_ons("art").values() if source.id != "commons" for museum in source.museums)


def test_api_reports_pixels_and_small_flag(home, monkeypatch):
    net = Net({"Q1": painting("small.jpg", made=time(1700)), "Q2": painting("large.jpg", made=time(1700))},
              [file("small.jpg", wide=2000, high=1500), file("large.jpg", wide=5000, high=3000)])
    works = ask(net)
    assert [(work.id, work.pixels) for work in works] == [("Q1", 2000), ("Q2", 5000)]

    unknown = kit.Work("Q3", "Unknown", "Anon", "1800", "https://u/t.jpg", "https://u/l.jpg", "https://u/3", "CC0 1.0", "Met")
    source = type("S", (), {"id": "museums", "name": "Museums around the world",
                            "make": staticmethod(lambda q, h: [*works, unknown]),
                            "museums": (kit.Museum(BELVEDERE, "Belvedere", "Austria"),)})()
    monkeypatch.setenv("APP_NO_ENGINE", "1")
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"museums": source})
    auth._failed.clear()
    with TestClient(app_module.app, client=("192.168.1.5", 5000), headers={"X-Wandbild": "1"}) as client:
        assert client.post("/api/v1/setup", json={"password": "a long one", "paintings": False}).status_code == 200
        got = client.get("/api/v1/museums/museums?q=sea").json()["works"]
    assert [(item["id"], item["pixels"], item["small"]) for item in got] == [
        ("Q1", 2000, True), ("Q2", 5000, False), ("Q3", 0, None)]


def test_cleveland_gives_pixels_and_met_gives_zero(home):
    class ClevelandNet(kit.Search):
        def json(self, url, headers=None):
            return {"info": {"total": 2}, "data": [
                {"id": 1, "title": "Sun", "share_license_status": "CC0", "url": "https://c.example/1",
                 "images": {"web": {"url": "https://c.example/1w.jpg"},
                            "print": {"url": "https://c.example/1p.jpg", "width": "4200", "height": "2800"}}},
                {"id": 2, "title": "Moon", "share_license_status": "CC0", "url": "https://c.example/2",
                 "images": {"web": {"url": "https://c.example/2w.jpg"},
                            "print": {"url": "https://c.example/2p.jpg"}}},
            ]}

    class MetNet(kit.Search):
        def json(self, url, headers=None):
            if "/v1.1/search?" in url:
                return {"objectIDs": [42], "total": 1}
            return {"objectID": 42, "title": "Star", "isPublicDomain": True,
                    "primaryImageSmall": "https://met.example/s.jpg", "primaryImage": "https://met.example/l.jpg",
                    "objectURL": "https://met.example/42"}

    assert [work.pixels for work in kit.add_ons("art")["cleveland"].make("sea", ClevelandNet())] == [4200, 0]
    assert [work.pixels for work in kit.add_ons("art")["met"].make("sea", MetNet())] == [0]


def test_all_54_museums_use_four_sequential_calls(home):
    all_ids = tuple(museum.id for museum in kit.add_ons("art")["museums"].museums)
    assert len(all_ids) == 54
    threads = []

    class TrackingNet(Net):
        def json(self, url, headers=None):
            threads.append(threading.current_thread())
            return super().json(url, headers)

    net = TrackingNet({"Q1": painting("a.jpg", made=time(1890), at=PRADO)}, [file("a.jpg", wide=4000)], museums=all_ids)
    assert len(ask(net)) == 1
    assert len(net.asked) == 4
    assert all(thread is threading.main_thread() for thread in threads)
    assert net.asked[0]["srsearch"].endswith(" haswbstatement:" + "|".join(f"P195={number}" for number in all_ids))


def test_4k_boundary_for_commons_and_cleveland(home, monkeypatch):
    net = Net({"Q1": painting("edge3839.jpg", made=time(1700)), "Q2": painting("edge3840.jpg", made=time(1700))},
              [file("edge3839.jpg", wide=3839, high=2000), file("edge3840.jpg", wide=2000, high=3840)])
    commons = ask(net)
    assert [(work.id, work.pixels) for work in commons] == [("Q1", 3839), ("Q2", 3840)]

    class ClevelandNet(kit.Search):
        def json(self, url, headers=None):
            return {"info": {"total": 6}, "data": [
                {"id": 1, "title": "Just under", "share_license_status": "CC0", "url": "https://c.example/1",
                 "images": {"web": {"url": "https://c.example/1w.jpg"},
                            "print": {"url": "https://c.example/1p.jpg", "width": "3839", "height": "2000"}}},
                {"id": 2, "title": "Exact", "share_license_status": "CC0", "url": "https://c.example/2",
                 "images": {"web": {"url": "https://c.example/2w.jpg"},
                            "print": {"url": "https://c.example/2p.jpg", "width": "2000", "height": "3840"}}},
                {"id": 3, "title": "No height", "share_license_status": "CC0", "url": "https://c.example/3",
                 "images": {"web": {"url": "https://c.example/3w.jpg"},
                            "print": {"url": "https://c.example/3p.jpg", "width": "5000"}}},
                {"id": 4, "title": "Infinite", "share_license_status": "CC0", "url": "https://c.example/4",
                 "images": {"web": {"url": "https://c.example/4w.jpg"},
                            "print": {"url": "https://c.example/4p.jpg", "width": float("inf"), "height": "2000"}}},
                {"id": 5, "title": "Bad", "share_license_status": "CC0", "url": "https://c.example/5",
                 "images": {"web": {"url": "https://c.example/5w.jpg"},
                            "print": {"url": "https://c.example/5p.jpg", "width": "bad", "height": "2000"}}},
                {"id": 6, "title": "Zero height", "share_license_status": "CC0", "url": "https://c.example/6",
                 "images": {"web": {"url": "https://c.example/6w.jpg"},
                            "print": {"url": "https://c.example/6p.jpg", "width": "5000", "height": "0"}}},
            ]}

    cleveland = kit.add_ons("art")["cleveland"].make("sea", ClevelandNet())
    assert [(work.id, work.pixels) for work in cleveland] == [
        ("1", 3839), ("2", 3840), ("3", 0), ("4", 0), ("5", 0), ("6", 0)]

    def fake(source_id, works):
        return type("S", (), {"id": source_id, "name": source_id,
                              "make": staticmethod(lambda q, h: works),
                              "museums": (kit.Museum(source_id, source_id, "Austria"),)})()

    monkeypatch.setenv("APP_NO_ENGINE", "1")
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"museums": fake("museums", commons),
                                                      "cleveland": fake("cleveland", cleveland)})
    auth._failed.clear()
    with TestClient(app_module.app, client=("192.168.1.5", 5000), headers={"X-Wandbild": "1"}) as client:
        assert client.post("/api/v1/setup", json={"password": "a long one", "paintings": False}).status_code == 200
        got_commons = client.get("/api/v1/museums/museums?q=sea").json()["works"]
        got_cleveland = client.get("/api/v1/museums/cleveland?q=sea").json()["works"]
    assert [(item["id"], item["pixels"], item["small"]) for item in got_commons] == [
        ("Q1", 3839, True), ("Q2", 3840, False)]
    assert [(item["id"], item["pixels"], item["small"]) for item in got_cleveland[:2]] == [
        ("1", 3839, True), ("2", 3840, False)]


def test_migration_renames_europe_to_museums(tmp_path):
    path = tmp_path / "gallery.db"
    connection = sqlite3.connect(path)
    try:
        for number, step in enumerate(db.STEPS[:-1], 1):
            connection.executescript(f"BEGIN; {step}; PRAGMA user_version={number}; COMMIT;")
        connection.execute("INSERT INTO settings VALUES (?, ?)", ("museums_off", '["europe:Q1"]'))
        connection.execute(
            "INSERT INTO pictures (sha, origin, origin_id, width, height, colour, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("sha1", "europe", "Q1", 4000, 3000, "#112233", 1.0),
        )
        connection.execute(
            "INSERT INTO pictures (sha, origin, origin_id, width, height, colour, added_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("sha2", "cleveland", "7", 4000, 3000, "#445566", 1.0),
        )
        connection.commit()
    finally:
        connection.close()

    db.migrate(path)

    connection = sqlite3.connect(path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == len(db.STEPS)
        assert connection.execute("SELECT value FROM settings WHERE key='museums_off'").fetchone()[0] == '["museums:Q1"]'
        origins = dict(connection.execute("SELECT origin_id, origin FROM pictures").fetchall())
        assert origins == {"Q1": "museums", "7": "cleveland"}
    finally:
        connection.close()
