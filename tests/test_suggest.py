"""Suggested tags, tried against small servers that answer like Ollama and Claude. Nothing here reaches a real service."""
import base64
import io
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

from pictures import jpeg
from wandbild import db, kit, library, secrets, suggest, web

KEY = "an-invented-key"


class Server:
    def __init__(self):
        self.asked, self.status, self.remote, self.stop, self.meanwhile = [], 200, None, "end_turn", lambda: None
        self.says = {"main": ["winter", "Snow", "mia", "winter"], "background": ["mountains", "adult", "snow"]}

    @property
    def looked(self):
        return [body for path, body, _ in self.asked if body]

    def answer(self, path):
        if path == "/api/tags":
            return {"models": [{"name": "eye:8b"} | ({"remote_host": self.remote} if self.remote else {})]}
        if path == "/api/chat":
            return {"message": {"content": json.dumps(self.says)}, "done_reason": "stop"}
        if path == "/v1/messages":
            return {"stop_reason": self.stop, "usage": {"input_tokens": 1000, "output_tokens": 200},
                    "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": json.dumps(self.says)}]}
        return {"id": "model"}


@pytest.fixture
def server(home):
    kit._found.clear()
    service = Server()

    class Handler(BaseHTTPRequestHandler):
        def handle_any(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            service.asked.append((self.path, json.loads(raw) if raw else None, dict(self.headers)))
            wrong = self.path.startswith("/v1") and self.headers.get("x-api-key") != KEY
            if raw:
                offered = {name for names in suggest.OFFERED.values() for name in names}
                form = json.loads(raw).get("format") or json.loads(raw)["output_config"]["format"]["schema"]
                assert set(form["properties"]["main"]["items"]["enum"]) == offered == set(form["properties"]["background"]["items"]["enum"])
                service.meanwhile()
            data = json.dumps(service.answer(self.path)).encode()
            self.send_response(401 if wrong else service.status if raw else 200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = handle_any

        def log_message(self, *_):
            pass
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    service.address = f"http://127.0.0.1:{http.server_port}"
    yield service
    http.shutdown()
    http.server_close()
    kit._found.clear()


@pytest.fixture
def ollama(server):
    suggest.connect("ollama", {"address": server.address, "model": "eye:8b"})
    server.asked.clear()
    return server


@pytest.fixture
def claude(server, monkeypatch):
    """The test's server stands in for one on the internet."""
    monkeypatch.setattr(sys.modules[kit.add_ons("tagger")["claude"].make.__module__], "PLACE", server.address)
    monkeypatch.setattr(suggest, "at_home", lambda address: False)
    suggest.connect("claude", {"key": KEY, "model": "claude-haiku-5-5"})
    server.asked.clear()
    return server


def add(colour="navy", **more) -> int:
    return library.add(jpeg(colour), "Mia at the lake.jpg", **({"private": 0} | more))["id"]


def ask(*pictures) -> int:
    asked = suggest.ask(list(pictures) or None)
    suggest.look_due()
    return asked


def waiting() -> dict:
    return {one["picture"]: [(tag["tag"], tag["side"]) for tag in one["tags"]] for one in suggest.waiting_for_a_person()}


def test_nothing_is_looked_at_before_a_person_asks(home):
    add()
    suggest.look_due()
    assert suggest.overview()["service"] is None and suggest.overview()["older"] == 1
    with pytest.raises(suggest.Wrong, match="Connect"):
        suggest.ask()


def test_connecting_sends_no_picture_and_asks_for_none(ollama):
    add()
    suggest.look_due()
    assert ollama.looked == [] and suggest.overview()["stays"] and not suggest.overview()["new"]


def test_only_offered_tags_arrive_and_the_picture_stays_as_it_is(ollama):
    picture = add(tags=["sea"])
    before = library.get(picture)
    assert ask() == 1
    assert waiting() == {picture: [("winter", False), ("snow", False), ("mountains", True)]}
    assert library.get(picture) == before


@pytest.mark.parametrize("service", ["ollama", "claude"])
def test_what_is_sent_names_nobody(request, service):
    server = request.getfixturevalue(service)
    library.change([add(tags=["oma-rosa"])], {"title": "Rosa", "artist": "Xenia", "topic": "people"})
    ask()
    (body,) = server.looked
    sent = json.dumps(body)
    assert not any(word in sent.casefold() for word in ("rosa", "xenia", "mia at", "lake.jpg", KEY))
    message = body["messages"][0]
    data = message["images"][0] if service == "ollama" else message["content"][0]["source"]["data"]
    with Image.open(io.BytesIO(base64.b64decode(data))) as small:
        assert max(small.size) <= 640 and not small.getexif() and small.format == "JPEG"


def test_a_decision_is_kept_for_good(ollama):
    picture = add(tags=["sea"])
    ask()
    assert suggest.decide([{"picture": picture, "tags": ["winter", "mountains", "night"]}]) == [picture]
    now = library.get(picture)
    assert set(now["tags"]) == {"sea", "wide", "winter", "mountains"} and now["side"] == ["mountains"] and now["reviewed"]
    library.change([picture], {"remove_tags": ["winter"]})
    ask(picture)
    assert len(ollama.looked) == 2 and waiting() == {}
    assert suggest.decide([{"picture": picture, "tags": ["snow"]}]) == []


def test_a_tag_that_a_person_added_meanwhile_is_no_longer_suggested(ollama):
    picture = add()
    ask()
    library.change([picture], {"add_tags": ["winter", "snow", "mountains"]})
    assert waiting() == {}


def test_private_pictures_stay_home_until_a_person_allows_more(claude):
    private, public = add("pink", private=1), add("teal")
    assert ask() == 1 and waiting().keys() == {public}
    assert ask(private) == 0 and len(claude.looked) == 1
    suggest.choose({"private": True})
    assert ask(private) == 1 and private in waiting()


def test_a_picture_that_turns_private_while_it_waits_is_not_sent(claude):
    picture = add()
    suggest.ask()
    library.change([picture], {"private": True})
    suggest.look_due()
    assert claude.looked == [] and suggest.overview()["waiting"] == 0


def test_taking_the_permission_back_counts_at_once(claude):
    add("pink", private=1), add("teal", private=1)
    suggest.choose({"private": True})
    suggest.ask()
    claude.meanwhile = lambda: suggest.choose({"private": False})
    suggest.look_due()
    assert len(claude.looked) == 1


def test_another_service_starts_without_the_permission(claude):
    suggest.choose({"private": True})
    suggest.connect("ollama", {"address": claude.address, "model": "eye:8b"})
    assert suggest.overview()["private"] is False


def test_a_model_at_home_may_see_private_pictures(ollama):
    picture = add(private=1)
    ask()
    assert picture in waiting()


@pytest.mark.parametrize("address, home_", [("http://127.0.0.1:1", True), ("http://192.168.1.5:11434", True), ("http://[::1]:1", True),
                                            ("http://198.18.0.1", False), ("http://100.64.0.1", False), ("http://[fd7a:115c:a1e0::1]", False), ("http://169.254.7.7", True), ("http://[fe80::1]", True), ("http://[fd12::1]", True), ("http://0.0.0.0", False), ("http://[::ffff:8.8.8.8]", False),
                                            ("https://8.8.8.8", False), ("http://nothing.invalid", False), ("", False), ("somewhere", False)])
def test_what_counts_as_at_home(address, home_):
    assert suggest.at_home(address) is home_


def test_a_name_that_leads_outside_later_gets_no_picture(ollama, monkeypatch):
    """The address was at home both times it was checked, and is another one when the picture is sent."""
    add(private=1)
    monkeypatch.setattr(web, "home", lambda address, answers=iter([True, True]): next(answers, False))
    ask()
    assert ollama.asked == [] and waiting() == {} and suggest.overview()["error"]


def test_a_new_key_starts_without_the_permission(claude, monkeypatch):
    suggest.choose({"private": True})
    suggest.connect("claude", {"key": KEY, "model": "claude-haiku-5-5"})
    assert suggest.overview()["private"] is True  # nothing changed
    monkeypatch.setattr(sys.modules[__name__], "KEY", "of-another-account")
    suggest.connect("claude", {"key": "of-another-account"})
    assert suggest.overview()["private"] is False and suggest.overview()["settings"] == {"model": "claude-haiku-5-5"}


@pytest.mark.parametrize("act", [suggest.stop, suggest.disconnect])
def test_an_answer_after_stop_is_dropped(ollama, act):
    picture = add()
    ask()
    suggest.decide([{"picture": picture, "tags": []}])
    ollama.says = {"main": ["night"], "background": []}
    ollama.meanwhile = act
    ask(picture)
    assert len(ollama.looked) == 2 and waiting() == {}


def test_a_decision_is_saved_whole_or_not_at_all(ollama, monkeypatch):
    picture = add()
    ask()
    before = waiting()
    monkeypatch.setattr(suggest, "_decided", lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        suggest.decide([{"picture": picture, "tags": ["winter"]}])
    assert "winter" not in library.get(picture)["tags"] and waiting() == before


def test_the_faster_device_decides(ollama, monkeypatch):
    picture = add()
    ask()
    seen = suggest.waiting_for_a_person()
    suggest.decide([{"picture": picture, "tags": ["winter"]}])
    monkeypatch.setattr(suggest, "waiting_for_a_person", lambda: seen)  # the other one read it before that
    assert suggest.decide([{"picture": picture, "tags": ["snow"]}]) == []
    assert "winter" in library.get(picture)["tags"] and "snow" not in library.get(picture)["tags"]


@pytest.mark.parametrize("status", [200, 401])
def test_a_late_answer_for_the_old_key_changes_nothing(claude, monkeypatch, status):
    picture = add()

    def new_key():
        claude.meanwhile, claude.status = lambda: None, status
        monkeypatch.setattr(sys.modules[__name__], "KEY", "of-another-account")
        suggest.connect("claude", {"key": "of-another-account"})
    claude.meanwhile = new_key
    suggest.ask([picture])
    seen = []
    keep, wait = suggest._keep, suggest._wait
    monkeypatch.setattr(suggest, "_keep", lambda *a: (keep(*a), seen.append(waiting())))
    monkeypatch.setattr(suggest, "_wait", lambda *a, **k: (wait(*a, **k), seen.append(suggest.overview()["error"]))[0])
    suggest._look_at_next()
    assert seen == [{} if status == 200 else None]


@pytest.mark.parametrize("status", [200, 500])
def test_a_late_answer_does_not_count_for_what_was_asked_again(ollama, status):
    picture = add()

    def again():
        ollama.meanwhile, ollama.status = lambda: None, status
        suggest.stop()
        suggest.ask([picture])
    ollama.meanwhile = again
    suggest.ask([picture])
    suggest._look_at_next()
    with db.connect() as c:
        assert tuple(c.execute("SELECT state, tries FROM suggestions").fetchone()) == ("waiting", 0)


@pytest.mark.parametrize("step", ["ask", "look"])
def test_nothing_waits_after_disconnecting_in_the_middle_of_a_step(ollama, monkeypatch, step):
    picture = add()
    if step == "look":
        suggest.choose({"new": True})
    stays = suggest._stays
    monkeypatch.setattr(suggest, "_stays", lambda tagger: (stays(tagger), suggest.disconnect())[0])
    if step == "ask":
        with pytest.raises(suggest.Wrong, match="changed"):
            suggest.ask([picture])
    else:
        suggest.look_due()
    with db.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM suggestions").fetchone()[0] == 0
    assert ollama.looked == []


def test_disconnecting_is_done_whole_or_not_at_all(claude, monkeypatch):
    suggest.ask([add()])
    monkeypatch.setattr(suggest, "_forget_waiting", lambda c: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        suggest.disconnect()
    assert suggest.overview()["service"] == "claude" and secrets.names("suggest.") == {"claude.key"}


def test_a_name_that_is_never_found_ends_after_a_moment(home, monkeypatch):
    monkeypatch.setattr(suggest, "LOOKUP", 0.1)
    asked = threading.Event()
    monkeypatch.setattr(web.socket, "getaddrinfo", lambda *_: asked.wait(5) or [])
    begin = suggest.time.monotonic()
    assert suggest.at_home("http://slow.example") is False and suggest.time.monotonic() - begin < 2
    asked.set()


def test_a_picture_is_named_by_its_number(ollama):
    add()
    ask()
    with pytest.raises(suggest.Wrong):
        suggest.decide([{"picture": True, "tags": []}])


def test_it_tries_again_by_itself_and_forgets_the_error(ollama, monkeypatch):
    ollama.status = 500
    add()
    ask()
    suggest.look_due()
    assert len(ollama.looked) == 1 and suggest.overview()["error"]  # it waits
    ollama.status = 200
    later = suggest.time.time() + suggest.AGAIN + 1
    monkeypatch.setattr(suggest.time, "time", lambda: later)
    suggest.look_due()
    assert len(ollama.looked) == 2 and waiting() and suggest.overview()["error"] is None


def test_a_service_whose_file_is_gone_can_be_disconnected(ollama, monkeypatch):
    monkeypatch.setattr(kit, "add_ons", lambda kind: {})
    found = suggest.overview()
    assert found["service"] == "ollama" and "not installed" in found["error"]
    suggest.disconnect()
    assert suggest.overview()["service"] is None


def test_a_model_that_runs_elsewhere_is_refused(server):
    server.remote = "https://ollama.com:443"
    with pytest.raises(kit.NeedsSetup, match="not on your computer"):
        suggest.connect("ollama", {"address": server.address, "model": "eye:8b"})
    server.remote = None
    suggest.connect("ollama", {"address": server.address, "model": "eye:8b"})
    server.remote = "https://ollama.com:443"
    add(private=1)
    ask()
    assert server.looked == [] and "not on your computer" in suggest.overview()["error"]


def test_the_limit_is_checked_before_each_picture(claude):
    for colour in ("red", "green", "blue"):
        add(colour)
    each = suggest.overview()["each"]
    suggest.choose({"limit": each * 1.2})  # one costs $0.0002; after it, another one still fits, a third no longer
    ask()
    assert len(claude.looked) == 2 and "limit" in suggest.overview()["error"] and suggest.spent() == pytest.approx(.0004)
    suggest.look_due()
    assert len(claude.looked) == 2
    suggest.choose({"limit": 5})
    suggest.look_due()
    assert len(claude.looked) == 3


def test_a_new_month_starts_at_nothing(claude):
    db.put_setting("suggest.spent", {"month": "2020-01", "dollars": 99})
    assert suggest.spent() == 0


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_an_answer_without_a_result_is_paid_and_not_asked_again(claude, stop):
    claude.stop = stop
    add()
    ask()
    suggest.look_due()
    assert len(claude.looked) == 1 and waiting() == {} and suggest.spent() == pytest.approx(.0002)


def test_a_wrong_key_stops_everything_until_a_person_acts(claude, monkeypatch):
    add("red"), add("blue")
    secrets.put("suggest.claude.key", "expired")
    ask()
    monkeypatch.setattr(suggest.time, "time", lambda later=suggest.time.time() + 10 * suggest.AGAIN: later)
    suggest.look_due()
    assert len(claude.looked) == 1 and "refused" in suggest.overview()["error"] and suggest.spent() == 0
    suggest.connect("claude", {"key": KEY, "model": "claude-haiku-5-5"})
    suggest.look_due()
    assert len(waiting()) == 2


def test_a_picture_that_always_fails_is_given_up(claude):
    claude.status = 500
    add()
    ask()
    for _ in range(5):
        db.put_setting("suggest.state", None)
        suggest.look_due()
    assert len(claude.looked) == suggest.TRIES and suggest.overview()["waiting"] == 0
    assert suggest.spent() == pytest.approx(suggest.TRIES * suggest.overview()["each"])  # it may have been billed


def test_the_key_is_encrypted_and_forgotten(claude):
    assert KEY not in json.dumps(suggest.overview()) and KEY.encode() not in (db.data_dir() / db.FILE).read_bytes()
    add()
    suggest.ask()
    suggest.disconnect()
    suggest.look_due()
    assert secrets.names("suggest.") == set() and claude.looked == [] and suggest.overview()["older"] == 1


def test_new_pictures_are_looked_at_only_when_that_is_on(ollama):
    add("red"), add("blue", reviewed=1)
    suggest.look_due()
    assert ollama.looked == []
    suggest.choose({"new": True})
    suggest.look_due()
    assert len(ollama.looked) == 1


@pytest.mark.parametrize("values", [{"limit": True}, {"limit": None}, {"limit": -1}, {"limit": "5"}, {"private": 1}, {"service": "x"}, []])
def test_a_wrong_choice_is_refused(ollama, values):
    with pytest.raises(suggest.Wrong):
        suggest.choose(values)


def test_a_deleted_picture_takes_its_suggestions_along(ollama):
    picture = add()
    ask()
    library.remove([picture])
    assert waiting() == {} and suggest.decide([{"picture": picture, "tags": ["snow"]}]) == []


def test_stop_also_ends_looking_at_new_pictures(claude):
    add("red"), add("blue"), add("teal")
    suggest.choose({"new": True})
    claude.meanwhile = suggest.stop
    suggest.look_due()
    suggest.look_due()
    assert len(claude.looked) == 1 and suggest.overview()["new"] is False and suggest.overview()["older"] == 3
