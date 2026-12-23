"""Finding displays in the home network, with invented answers. No test asks the real network."""
import json
import socket
from dataclasses import replace
from itertools import count

import pytest
from test_app import app, door  # noqa: F401 - fixtures

from wandbild import kit, nearby, walls, web

TV = "urn:samsung.com:device:RemoteControlReceiver:1"


def answer(kind=TV, first="HTTP/1.1 200 OK", where="http://203.0.113.9/evil.xml"):
    return f"{first}\r\nLOCATION: {where}\r\nST: {kind}\r\n\r\n".encode()


class Network:
    """A socket that hands out prepared packets and then stays silent."""

    def __init__(self, *packets):
        self.packets, self.sent = list(packets), []

    def __call__(self, *_):
        return self

    __enter__ = __call__

    def __exit__(self, *_):
        pass

    setsockopt = settimeout = __exit__

    def sendto(self, data, group):
        self.sent.append((data.decode(), group))

    def recvfrom(self, size):
        if not self.packets:
            raise TimeoutError
        data, sender = self.packets.pop(0)
        return data[:size], (sender, 1900)


def search(monkeypatch, *packets, **more):
    net = Network(*packets)
    monkeypatch.setattr(nearby.socket, "socket", net)
    return nearby.addresses(TV, **more), net


def test_the_search_believes_only_the_sender(monkeypatch):
    found, net = search(monkeypatch, (answer(), "192.168.1.20"), (answer(), "192.168.1.20"), (answer(), "10.0.0.7"))
    assert found == ["192.168.1.20", "10.0.0.7"]  # each once, and never the address in LOCATION
    assert {group for _, group in net.sent} == {("239.255.255.250", 1900)}
    assert all(text.startswith("M-SEARCH * HTTP/1.1\r\n") and f"ST: {TV}\r\n" in text for text, _ in net.sent)


@pytest.mark.parametrize("packet", [
    (answer(), "203.0.113.5"), (answer(), "127.0.0.1"), (answer(), "169.254.1.1"), (answer(), "100.64.0.1"),
    (answer(kind="urn:other:device:Speaker:1"), "192.168.1.30"), (answer(first="NOTIFY * HTTP/1.1"), "192.168.1.30"),
    (b"", "192.168.1.30"), (b"\xff\xfe\x00", "192.168.1.30")])
def test_other_answers_are_left_out(monkeypatch, packet):
    assert search(monkeypatch, packet, (answer(), "192.168.1.20"))[0] == ["192.168.1.20"]


def test_the_search_ends(monkeypatch):
    assert len(search(monkeypatch, *((answer(), f"192.168.1.{n}") for n in range(1, 60)))[0]) == 8
    clock = iter(range(100))
    monkeypatch.setattr(nearby, "monotonic", lambda: next(clock))
    found, net = search(monkeypatch, *((answer(kind="other"), "192.168.1.9") for _ in range(50)), seconds=5)
    assert found == [] and len(net.packets) > 40  # a device that never stops answering does not hold it


def test_without_a_network_nothing_is_found(monkeypatch):
    def none(*_):
        raise OSError("Network is unreachable")
    monkeypatch.setattr(nearby.socket, "socket", none)
    assert nearby.addresses(TV) == []


def tv(name="[TV] Hall", model="QE55LS03B", frame="true"):
    return json.dumps({"device": {"name": name, "modelName": model, "FrameTVSupport": frame}}).encode()


@pytest.fixture
def tvs(monkeypatch):
    """What each address answers. A device that is not in it was not found."""
    known = {}

    def request(url, **more):
        assert url == f"http://{url.split('/')[2]}/api/v2/" and url.split("/")[2].endswith(":8001")
        assert more["home_only"] and more["retries"] == 0 and more["timeout"] == 3 and more["limit"] <= 65_536
        said = known[url.split("/")[2].removesuffix(":8001")]
        if isinstance(said, Exception):
            raise said
        return said
    monkeypatch.setattr(nearby, "addresses", lambda *kinds: list(known))
    monkeypatch.setattr(web, "request", request)
    monkeypatch.setattr(walls, "pair", lambda *_: pytest.fail("finding must not pair"))
    return known


def test_setup_lists_the_tvs_and_adds_nothing(app, tvs):
    tvs |= {"192.168.1.20": tv("Kitchen", "UE43TU7000", "false"), "192.168.1.21": tv(), "192.168.1.22": web.Offline("gone"),
            "192.168.1.23": b"<html>", "192.168.1.24": b"[]", "192.168.1.25": b'{"device": {"name": "A speaker"}}',
            "192.168.1.26": b'{"device": {"name": "No model", "modelName": null, "FrameTVSupport": "true"}}',
            "192.168.1.27": b'{"device": {"name": "Empty model", "modelName": "", "FrameTVSupport": "true"}}'}
    find = lambda: app.post("/api/v1/displays/find", json={"kind": "samsung-frame"}).json()["found"]  # noqa: E731
    assert find() == [
        {"name": "[TV] Hall", "about": "The Frame, QE55LS03B", "settings": {"address": "192.168.1.21"}, "display": None},
        {"name": "Kitchen", "about": "UE43TU7000. It may have no Art Mode", "settings": {"address": "192.168.1.20"}, "display": None}]
    assert walls.every() == []
    walls.put({"kind": "samsung-frame", "name": "Over the sofa", "settings": {"address": "192.168.1.21"}})
    assert [item["display"] for item in find()] == ["Over the sofa", None]


def test_a_search_that_fails_leaves_the_form(app, monkeypatch):
    def broken(self, *kinds):
        raise RuntimeError("no")
    monkeypatch.setattr(kit.Home, "nearby", broken)
    for _ in range(2):  # and the next search can start
        assert app.post("/api/v1/displays/find", json={"kind": "samsung-frame"}).json() == {"found": []}


@pytest.mark.parametrize("kind", ["web-screen", "nothing", None])
def test_only_kinds_that_can_search_are_searched(app, kind):
    assert app.post("/api/v1/displays/find", json={"kind": kind}).status_code == 422


def test_only_someone_signed_in_can_search(door):
    assert door.post("/api/v1/displays/find", json={"kind": "samsung-frame"}, headers={"X-Wandbild": "1"}).status_code == 401


def test_the_guard_of_the_tests_holds():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock, pytest.raises(OSError, match="tests may not connect"):
        sock.sendto(b"", ("239.255.255.250", 1900))
    assert nearby.addresses(TV, seconds=0.1) == []


def test_a_find_that_never_ends_is_cut_off_and_keeps_its_types(app, monkeypatch):
    def find(home):
        yield kit.Found("Broken", "", {"address": ["a", "list"]})
        for number in count(1):
            yield kit.Found(f"Frame {number}", "", {"address": "http://frame.example/" + "x" * 300, "port": number, "on": True, "key": "secret", "other": 1})
    kind = replace(kit.add_ons("display")["samsung-frame"], find=find,
                   settings=[kit.text("address", "Address"), kit.text("port", "Port"), kit.text("on", "On"), kit.secret("key", "Key")])
    monkeypatch.setattr(kit, "add_ons", lambda role: {"samsung-frame": kind})
    found = app.post("/api/v1/displays/find", json={"kind": "samsung-frame"}).json()["found"]
    assert [item["name"] for item in found] == [f"Frame {number}" for number in range(1, 8)]
    assert found[0]["settings"] == {"address": "http://frame.example/" + "x" * 300, "port": 1, "on": True}
