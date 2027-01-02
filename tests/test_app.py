"""The API: the door, the way of a picture from an upload to a web screen, and what each address refuses."""
import threading
import time
from collections import OrderedDict
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from pictures import jpeg
from wandbild import auth, cards, db, engine, kit, render, walls, web
from wandbild import app as module

ASK = {"X-Wandbild": "1"}


@pytest.fixture
def door(home, monkeypatch):
    monkeypatch.setenv("APP_NO_ENGINE", "1")
    auth._failed.clear()
    monkeypatch.setattr(render, "jpeg", _drawn)
    with TestClient(module.app, client=("192.168.1.5", 5000), headers=ASK) as client:
        yield client


def _drawn(page):
    for name in (f"{page.id}.jpg", f"{page.id}.small.jpg"):
        (render.folder() / name).write_bytes(b"\xff\xd8\xffdrawn")
    return render.folder() / f"{page.id}.jpg"


@pytest.fixture
def app(door):
    assert door.post("/api/v1/setup", json={"password": "a long one", "paintings": False}).status_code == 200
    return door


def test_every_address_but_the_door_needs_a_sign_in(door):
    open_ones = {"/api/v1/state", "/api/v1/setup", "/api/v1/session", "/{path:path}"}
    seen = 0
    for route in _routes(module.app):
        path = route.path
        if path in open_ones or path.startswith("/screen/"):
            continue
        for method in route.methods - {"HEAD"}:
            url = path.replace("{number}", "1").replace("{sha}", "a" * 64).replace("{size}", "small") \
                .replace("{source}", "cleveland").replace("{day}", "2026-01-01")
            assert door.request(method, url, json={} if method != "GET" else None).status_code == 401, (method, path)
            seen += 1
    assert seen > 35
    assert door.delete("/api/v1/session").status_code == 401


def _routes(app):
    from fastapi.routing import APIRoute
    out, waiting = [], list(app.routes)
    while waiting:
        route = waiting.pop()
        if isinstance(route, APIRoute):
            out.append(route)
        else:
            inner = getattr(route, "routes", None) or getattr(getattr(route, "router", None), "routes", None) \
                or getattr(getattr(route, "original_router", None), "routes", None)
            waiting += inner or []
    return out


def test_setup_works_once_and_only_from_home(home, monkeypatch):
    monkeypatch.setenv("APP_NO_ENGINE", "1")
    body = {"password": "a long one", "paintings": False}
    with TestClient(module.app, client=("203.0.113.7", 1), headers=ASK) as far:
        assert far.post("/api/v1/setup", json=body).status_code == 403
    with TestClient(module.app, client=("127.0.0.1", 1), headers=ASK) as near:
        assert near.post("/api/v1/setup", json=body, headers={"X-Forwarded-For": "203.0.113.7"}).status_code == 403
        for way in ("203.0.113.7, 192.168.1.2", "203.0.113.7, 10.0.0.1, 192.168.1.2"):  # two proxies in a row
            assert near.post("/api/v1/setup", json=body, headers={"X-Forwarded-For": way}).status_code == 403
        assert near.post("/api/v1/setup", json={"password": "short"}, headers={"X-Forwarded-For": "192.168.1.9, 192.168.1.2"}).status_code == 422
        assert near.post("/api/v1/setup", json={"password": "short"}).status_code == 422
        assert near.post("/api/v1/setup", json=body).status_code == 200
        assert near.post("/api/v1/setup", json=body).status_code == 409


def test_wrong_passwords_run_into_a_wall(app):
    app.cookies.clear()
    codes = [app.post("/api/v1/session", json={"password": "no"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    auth._failed.clear()
    assert app.post("/api/v1/session", json={"password": "a long one"}).status_code == 200
    assert app.get("/api/v1/today").status_code == 200


def test_another_site_cannot_write_with_the_cookie(app):
    app.headers.pop("X-Wandbild")
    assert app.get("/api/v1/today").status_code == 200
    assert app.post("/api/v1/plan/reset").status_code == 401


def test_a_key_for_programs_and_a_new_password(app):
    key = app.post("/api/v1/key").json()["key"]
    before = dict(app.cookies)
    app.cookies.clear()
    head = {"Authorization": f"Bearer {key}"}
    assert app.get("/api/v1/health", headers=head).json()["ok"] is True
    assert app.get("/api/v1/health", headers={"Authorization": "Bearer "}).status_code == 401
    assert app.post("/api/v1/password", json={"old": "a long one", "new": "another one"}, headers=head).status_code == 200
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    app.cookies.clear()
    assert app.get("/api/v1/today", headers={"Cookie": "; ".join(f"{k}={v}" for k, v in before.items())}).status_code == 401
    assert app.post("/api/v1/session", json={"password": "a long one"}).status_code == 401
    assert app.post("/api/v1/session", json={"password": "another one"}).status_code == 200


def test_no_key_set_means_no_key_works(app):
    app.cookies.clear()
    assert app.get("/api/v1/health", headers={"Authorization": "Bearer x"}).status_code == 401


def _send(app, colour, name, **headers):
    return app.post("/api/v1/pictures", content=jpeg(colour), headers={"X-File-Name": name, **headers})


def test_from_an_upload_to_a_web_screen(app):
    first = _send(app, "red", "Oma%20im%20Garten.jpg", **{"X-Tags": "garden"}).json()
    assert (first["title"], first["private"], first["new"]) == ("Oma im Garten", True, True) and "garden" in first["tags"]
    assert _send(app, "red", "again.jpg").json()["new"] is False
    second = _send(app, "blue", "sea.jpg", **{"X-Private": "0"}).json()
    changed = app.patch("/api/v1/pictures", json={"ids": [first["id"], second["id"]],
                                                  "change": {"add_tags": ["Oma"], "topic": "people", "reviewed": True}}).json()
    assert all("oma" in picture["tags"] for picture in changed["pictures"])
    assert {"name": "oma", "topic": "people", "pictures": 2, "main": 2} in changed["tags"]
    assert len(app.get("/api/v1/pictures?tag=oma&q=garten").json()["pictures"]) == 1
    screen = app.post("/api/v1/displays", json={"kind": "web-screen", "name": "Hall", "shows_private": False}).json()
    engine.check(screen["id"], lambda: datetime(2026, 7, 15, 12))
    display = app.get("/api/v1/today").json()["displays"][0]
    assert display["picture"]["id"] == second["id"] and display["next"]["name"]
    app.cookies.clear()
    now = app.get(screen["screen"] + "/now").json()
    assert now["show"] == "picture" and app.get(f"{screen['screen']}/{now['picture']}.jpg").status_code == 200
    assert app.get(f"{screen['screen']}/{'0' * 32}.jpg").status_code == 404
    assert app.get("/screen/wrong/now").status_code == 404
    other = render.folder() / f"{'a' * 32}.jpg"  # drawn for another display
    other.write_bytes(b"private")
    assert app.get(f"{screen['screen']}/{other.name}").status_code == 404


def test_what_is_not_a_picture_is_refused_with_a_sentence(app):
    answer = app.post("/api/v1/pictures", content=b"<svg/>")
    assert answer.status_code == 422 and answer.json()["error"].endswith(".")
    assert app.post("/api/v1/pictures", content=b"", headers={"Content-Length": str(10**9)}).status_code == 413


def test_show_now_another_and_back_to_the_plan(app):
    pictures = [_send(app, colour, "x.jpg").json()["id"] for colour in ("red", "green", "blue")]
    number = app.post("/api/v1/displays", json={"kind": "web-screen", "name": "Hall"}).json()["id"]
    at = lambda: engine.check(number, lambda: datetime(2026, 7, 15, 12))["picture"]  # noqa: E731
    app.post(f"/api/v1/displays/{number}/hold", json={"picture": pictures[1]})
    assert at() == pictures[1]
    app.delete(f"/api/v1/displays/{number}/hold")
    first = at()
    app.post(f"/api/v1/displays/{number}/another")
    second = at()
    assert second != first and at() == second
    assert app.post(f"/api/v1/displays/{number}/hold", json={"picture": 999}).status_code == 422
    app.post(f"/api/v1/displays/{number}/hold", json={"rest": True, "hours": 2})
    assert engine.check(number)["state"] == "resting"


def test_a_new_card_appears_in_the_moments_with_information(app):
    card = app.post("/api/v1/cards", json={"plugin": "note", "settings": {"words": "Hello"}}).json()
    assert card["result"]["text"] == "Hello"
    moments = app.get("/api/v1/plan").json()["moments"]
    assert all((card["id"] in m["cards"]) == (m["show"] == "art_info") for m in moments)
    app.delete(f"/api/v1/cards/{card['id']}")
    assert not any(m["cards"] for m in app.get("/api/v1/plan").json()["moments"])


def test_a_secret_never_comes_back(app, monkeypatch):
    monkeypatch.setattr(web, "request", lambda *a, **k: b'{"a": 1}')
    body = {"plugin": "web_data", "settings": {"title": "X", "path": "a", "address": "https://example.org/?key=hidden1"}}
    app.post("/api/v1/cards", json=body)
    assert "hidden1" not in app.get("/api/v1/cards").text and cards.every()[0]["secrets"] == ["address"]


def test_a_museum_work_is_added_only_from_a_search(app, monkeypatch):
    work = kit.Work("7", "Waves", "Hokusai", "1831", "https://m/t.jpg", "https://m/i.jpg", "https://m/7", "CC0 1.0", "Museum")
    source = kit.add_ons("art")["cleveland"]
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"cleveland": type("S", (), {"make": staticmethod(lambda q, h: [work]),
                                                                                "museums": source.museums})()})
    monkeypatch.setattr(web, "request", lambda *a, **k: jpeg("teal"))
    module._works.clear()
    assert app.post("/api/v1/museums/cleveland/7").status_code == 404
    assert app.get("/api/v1/museums/cleveland?q=waves").json()["works"][0]["here"] is False
    assert app.get("/api/v1/museums/cleveland/7.jpg").headers["content-type"] == "image/jpeg"
    added = app.post("/api/v1/museums/cleveland/7").json()
    assert (added["title"], added["private"], added["licence"]) == ("Waves", False, "CC0 1.0")
    assert app.get("/api/v1/museums/cleveland?q=waves").json()["works"][0]["here"] is True


def test_a_search_asks_only_the_museums_that_are_on(app, monkeypatch):
    asked = []

    def make(words, home):
        asked.append((words, home.page, home.museums))
        home.more = True
        return []
    source = type("S", (), {"id": "europe", "name": "Europe", "make": staticmethod(make),
                            "museums": (kit.Museum("Q1", "One", "Austria"), kit.Museum("Q2", "Two", "Italy"))})()
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"europe": source})
    assert [museum["on"] for museum in app.get("/api/v1/museums").json()["museums"]] == [True, True]
    assert app.put("/api/v1/museums", json={"off": ["europe:Q1"]}).json()["museums"][0]["on"] is False
    assert app.get("/api/v1/museums/europe?q=sea&page=2").json() == {"more": True, "works": []}
    assert asked == [("sea", 2, ("Q2",))]
    assert app.get("/api/v1/museums/europe?q=sea&page=100").json()["more"] is False, "there is no page after the last one"
    del asked[1:]
    app.put("/api/v1/museums", json={"off": ["europe:Q1", "europe:Q2"]})
    assert app.get("/api/v1/museums/europe?q=sea").json()["more"] is False and len(asked) == 1
    for wrong in ({"off": ["europe:Q9"]}, {"off": "europe:Q1"}, {"off": [["europe:Q1"]]}, {}):
        assert app.put("/api/v1/museums", json=wrong).status_code == 422
    assert app.get("/api/v1/museums/europe?q=sea&page=-1").status_code == 422


def test_concurrent_museum_searches_and_reads(app, monkeypatch):
    def make(words, home):
        start = home.page * 50
        return [kit.Work(str(i), "Title", "Artist", "1900", "https://m/t.jpg", "https://m/i.jpg", "https://m/u", "CC0", "Museum")
                for i in range(start, start + 50)]
    source = type("S", (), {"id": "europe", "name": "Europe", "make": staticmethod(make),
                            "museums": (kit.Museum("Q1", "One", "Austria"),)})()
    monkeypatch.setattr(kit, "add_ons", lambda kind: {"europe": source})
    unlocked, reads, errors = [], [], []

    class Watched(OrderedDict):
        def get(self, key, default=None):
            reads.append(key)
            if not module._found.locked():
                unlocked.append(key)
            return super().get(key, default)
    monkeypatch.setattr(module, "_works", Watched())
    # Alone, no writer can hold the lock: a read in _work() without it is always seen here.
    with pytest.raises(module.HTTPException):
        module._work("europe", "0")
    assert reads and unlocked == []

    def writer(offset):
        try:
            for page in range(50):
                module.search("europe", "sea", page=(offset + page) % 100)
        except Exception as error:  # noqa: BLE001
            errors.append(error)

    def reader():
        try:
            for i in range(500):
                try:
                    module._work("europe", str(i % 2500))
                except module.HTTPException as error:
                    assert error.status_code == 404
        except Exception as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=writer, args=(0,)), threading.Thread(target=writer, args=(50,)),
               threading.Thread(target=reader), threading.Thread(target=reader)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
        assert not thread.is_alive()
    assert errors == [] and unlocked == []


def test_plan_and_settings_are_checked(app):
    assert app.post("/api/v1/plan/moments", json={"start": "25:00", "name": "x"}).status_code == 422
    assert app.patch("/api/v1/settings", json={"language": "fr"}).status_code == 422
    assert app.patch("/api/v1/settings", json={"holidays": "file:///etc/passwd"}).status_code == 422
    assert app.patch("/api/v1/settings", json={"look": {"mat": 0, "frame": "gilt"}}).json()["look"]["frame"] == "gilt"
    assert app.put("/api/v1/plan/days/2026-12-24", json={"day": "free", "name": "Holiday"}).status_code == 200
    assert app.get("/api/v1/plan").json()["days"][0]["name"] == "Holiday"


def test_pairing_tells_what_happens(app, monkeypatch):
    number = app.post("/api/v1/displays", json={"kind": "samsung-frame", "name": "TV", "settings": {"address": "192.0.2.1"}}).json()
    assert number["needs"] == "pairing"
    monkeypatch.setattr(walls, "pair", lambda display, step: (step(2), (_ for _ in ()).throw(kit.DisplayError("Not allowed."))))
    app.post(f"/api/v1/displays/{number['id']}/pair")
    for _ in range(100):
        status = app.get(f"/api/v1/displays/{number['id']}/pair").json()
        if status["state"] != "running":
            break
        time.sleep(0.01)
    assert status == {"state": "failed", "step": 2, "error": "Not allowed."}


def test_two_pairing_requests_at_once_start_one_pairing(app, monkeypatch):
    display = app.post("/api/v1/displays", json={"kind": "samsung-frame", "name": "TV", "settings": {"address": "192.0.2.1"}}).json()
    started, release, count_lock = threading.Event(), threading.Event(), threading.Lock()
    calls, workers = 0, []

    def fake_pair(target, step):
        nonlocal calls
        with count_lock:
            calls += 1
            workers.append(threading.current_thread())
        started.set()
        release.wait(5)
    monkeypatch.setattr(walls, "pair", fake_pair)
    held = []

    class Watched(dict):
        def get(self, key, default=None):
            held.append(module._pairing_lock.locked())
            return super().get(key, default)
    # Two requests may or may not overlap, so the count of pairings alone proves nothing. Without _pairing_lock nobody
    # holds it while the state is read, and `held` records False however the threads happen to run.
    monkeypatch.setattr(module, "_pairing", Watched())
    barrier, results = threading.Barrier(2), []

    def send():
        barrier.wait(5)
        results.append(module.pair(display["id"]))
    threads = [threading.Thread(target=send) for _ in range(2)]
    for thread in threads:
        thread.start()
    try:
        for thread in threads:
            thread.join(5)
            assert not thread.is_alive()
        assert started.wait(5)
    finally:
        release.set()
    with count_lock:
        spawned = list(workers)
    for worker in spawned:
        worker.join(5)
        assert not worker.is_alive()
    assert calls == 1
    assert held == [True, True]
    assert len(results) == 2 and all(result["state"] == "running" for result in results)
    assert app.get(f"/api/v1/displays/{display['id']}/pair").json()["state"] == "done"


@pytest.mark.parametrize("path", ["/../run.py", "/..%2frun.py", "/%2e%2e/wandbild/db.py", "/.env", "/api/v1/nothing"])
def test_nothing_outside_the_web_folder_is_served(door, path):
    assert door.get(path).status_code == 404


def test_the_page_sends_strict_headers(door):
    answer = door.get("/screen.js")
    assert "default-src 'self'" in answer.headers["content-security-policy"] and answer.headers["x-content-type-options"] == "nosniff"


def test_a_body_of_unknown_size_is_refused_before_it_is_read(door):
    answer = door.post("/api/v1/session", content=iter([b"{", b"}"]), headers={"X-Wandbild": "1"})
    assert answer.status_code == 411


def test_today_tells_the_next_picture_of_the_same_moment(app, monkeypatch):
    class Noon(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 7, 15, 12, 10)
    _send(app, "red", "red.jpg", **{"X-Private": "0"})
    screen = app.post("/api/v1/displays", json={"kind": "web-screen", "name": "Hall"}).json()
    daytime = next(m for m in app.get("/api/v1/plan").json()["moments"] if m["name"] == "Daytime" and m["day"] == "weekday")
    assert app.patch(f"/api/v1/plan/moments/{daytime['id']}", json={"every": 45}).status_code == 200
    engine.check(screen["id"], Noon.now)
    monkeypatch.setattr("wandbild.app.datetime", Noon)
    after = app.get("/api/v1/today").json()["displays"][0]["next"]
    assert (after["show"], after["start"], after["name"]) == ("new", "2026-07-15T12:15:00", "Daytime")


def test_the_list_of_pictures_is_packed_and_tags_come_alone(app):
    _send(app, "red", "a.jpg", **{"X-Tags": "sea"})
    packed, plain = (app.get("/api/v1/pictures", headers={"Accept-Encoding": way}) for way in ("gzip", "identity"))
    assert packed.headers["content-encoding"] == "gzip" and "content-encoding" not in plain.headers and packed.json() == plain.json()
    assert app.get("/api/v1/tags").json() == {"tags": plain.json()["tags"]}
    assert app.get("/api/v1/settings").json()["sample"] == plain.json()["pictures"][0]["id"]
