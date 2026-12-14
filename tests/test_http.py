"""The plug-ins' shared HTTP path (#96): kinds, retries, Retry-After, ETag and 304, size and time bounds."""
import email.message
import io
import urllib.error
import urllib.request

import pytest

from wandbild.plugins import http


class Answer:
    def __init__(self, data: bytes, etag: str | None = None):
        self.parts = [data]
        self.headers = email.message.Message()
        if etag:
            self.headers["ETag"] = etag

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read1(self, *args):
        return self.parts.pop(0) if self.parts else b""


def failure(code: int, **headers) -> urllib.error.HTTPError:
    message = email.message.Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value
    return urllib.error.HTTPError("https://x.invalid/secret", code, "reason", message, io.BytesIO(b""))


@pytest.fixture
def server(monkeypatch):
    """Answers in order; each is bytes, (bytes, etag) or an exception to raise. Records each request."""
    script, seen = [], []

    def open_(request, timeout):
        seen.append(request)
        step = script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return Answer(*step) if isinstance(step, tuple) else Answer(step)

    monkeypatch.setattr(http.OPENER, "open", open_)
    monkeypatch.setattr(http, "_kept", {})
    return script, seen


def naps():
    taken = []
    return taken, taken.append


def test_an_answer_is_read_whole(server):
    script, seen = server
    script.append(b"hello")
    assert http.request("https://x.invalid/a", label="a") == b"hello"
    assert seen[0].get_method() == "GET"


@pytest.mark.parametrize(("code", "kind"), [(401, http.NotAllowed), (403, http.NotAllowed), (404, http.HTTPFailed),
                                            (301, http.HTTPFailed)])
def test_a_client_error_raises_its_kind_at_once(server, code, kind):
    script, seen = server
    script.append(failure(code))
    taken, sleep = naps()
    with pytest.raises(kind, match=f"a: HTTP {code}"):
        http.request("https://x.invalid/a", label="a", sleep=sleep)
    assert len(seen) == 1 and taken == []


def test_server_errors_are_retried_with_growing_waits(server):
    script, seen = server
    script.extend([failure(502), failure(503), b"ok"])
    taken, sleep = naps()
    assert http.request("https://x.invalid/a", label="a", sleep=sleep) == b"ok"
    assert taken == [http.BACKOFF, http.BACKOFF * 2]


def test_server_errors_past_the_retries_raise_server_error(server):
    script, seen = server
    script.extend([failure(500)] * 3)
    taken, sleep = naps()
    with pytest.raises(http.ServerError):
        http.request("https://x.invalid/a", label="a", sleep=sleep)
    assert len(seen) == 3


def test_a_lost_connection_is_retried_then_raises_offline(server):
    script, seen = server
    script.extend([urllib.error.URLError("refused"), ConnectionResetError(), TimeoutError()])
    taken, sleep = naps()
    with pytest.raises(http.Offline, match="a: TimeoutError"):
        http.request("https://x.invalid/a", label="a", sleep=sleep)
    assert len(seen) == 3


def test_retry_after_is_honoured(server):
    script, seen = server
    script.extend([failure(429, Retry_After="7"), b"ok"])
    taken, sleep = naps()
    assert http.request("https://x.invalid/a", label="a", sleep=sleep) == b"ok"
    assert taken == [7.0]


def test_retry_after_past_the_deadline_raises_rate_limited_at_once(server, monkeypatch):
    script, seen = server
    monkeypatch.setattr(http, "monotonic", lambda: 100.0)
    script.append(failure(429, Retry_After="120"))
    taken, sleep = naps()
    with pytest.raises(http.RateLimited):
        http.request("https://x.invalid/a", label="a", deadline=160.0, sleep=sleep)
    assert taken == [] and len(seen) == 1


def test_a_wait_past_the_deadline_stops_the_retries_with_the_last_kind(server, monkeypatch):
    script, seen = server
    monkeypatch.setattr(http, "monotonic", lambda: 100.0)
    script.append(failure(500))
    with pytest.raises(http.ServerError):
        http.request("https://x.invalid/a", label="a", deadline=100.5, sleep=lambda s: None)
    assert len(seen) == 1


def test_a_long_retry_after_without_a_deadline_never_holds_the_thread(server, monkeypatch):
    script, seen = server
    monkeypatch.setattr(http, "monotonic", lambda: 100.0)
    for value in ("3600", "999999999", "²", "not a date"):
        script.append(failure(429, Retry_After=value))
        taken, sleep = naps()
        if value in ("²", "not a date"):  # unreadable: the short backoff, then the answer
            script.append(b"ok")
            assert http.request("https://x.invalid/a", label="a", timeout=5, sleep=sleep) == b"ok"
            assert taken == [http.BACKOFF]
        else:
            with pytest.raises(http.RateLimited):
                http.request("https://x.invalid/a", label="a", timeout=5, sleep=sleep)
            assert taken == []


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://x.invalid/a", "api.example.com/x?key=K"])
def test_only_http_urls_are_read_and_the_url_is_never_quoted(server, url):
    script, seen = server
    with pytest.raises(http.HTTPFailed) as raised:
        http.request(url, label="link")
    assert "key=K" not in str(raised.value) and "passwd" not in str(raised.value) and seen == []


def test_an_answer_shorter_than_its_length_fails_and_is_not_kept(server, monkeypatch):
    script, seen = server

    class Short(Answer):
        def __init__(self):
            super().__init__(b"half", etag='"v1"')
            self.headers["Content-Length"] = "10"
    monkeypatch.setattr(http.OPENER, "open", lambda request, timeout: seen.append(request) or Short())
    with pytest.raises(http.Offline, match="cut short"):
        http.request("https://x.invalid/a", label="a", retries=0)
    assert http._kept == {}


def test_the_kept_answers_are_bounded(server, monkeypatch):
    script, seen = server
    monkeypatch.setattr(http, "KEEP", 2)
    for n in range(3):
        script.append((b"x", f'"v{n}"'))
        http.request(f"https://x.invalid/{n}", label="a")
    assert [key[0] for key in http._kept] == ["https://x.invalid/1", "https://x.invalid/2"]
    script.append((b"y" * 20, '"big"'))
    monkeypatch.setattr(http, "KEEP_BYTES", 10)
    http.request("https://x.invalid/big", label="a")
    assert all(key[0] != "https://x.invalid/big" for key in http._kept)


def test_keep_false_keeps_nothing(server):
    script, seen = server
    script.extend([(b"first", '"v1"'), b"second"])
    for _ in range(2):
        http.request("https://x.invalid/a", label="a", keep=False)
    assert http._kept == {} and all(r.get_header("If-none-match") is None for r in seen)


def test_another_credential_never_gets_a_kept_answer(server):
    script, seen = server
    script.extend([(b"alice", '"v1"'), b"bob"])
    http.request("https://x.invalid/a", label="a", headers={"Authorization": "Bearer A"})
    assert http.request("https://x.invalid/a", label="a", headers={"Authorization": "Bearer B"}) == b"bob"
    assert seen[1].get_header("If-none-match") is None


def test_a_post_is_never_sent_twice(server):
    script, seen = server
    script.extend([failure(503), b"ok"])
    with pytest.raises(http.ServerError):
        http.request("https://x.invalid/a", label="a", method="POST", data=b"{}", sleep=lambda s: None)
    assert len(seen) == 1


def test_a_broken_answer_is_offline(server):
    import http.client as client
    script, seen = server
    script.extend([client.IncompleteRead(b"x")] * 3)
    with pytest.raises(http.Offline):
        http.request("https://x.invalid/a", label="a", sleep=lambda s: None)


def test_a_get_sends_if_none_match_and_a_304_returns_the_kept_body(server):
    script, seen = server
    script.extend([(b"first", '"v1"'), failure(304)])
    assert http.request("https://x.invalid/a", label="a") == b"first"
    assert http.request("https://x.invalid/a", label="a") == b"first"
    assert seen[0].get_header("If-none-match") is None
    assert seen[1].get_header("If-none-match") == '"v1"'


def test_a_request_with_a_body_is_never_kept(server):
    script, seen = server
    script.extend([(b"first", '"v1"'), b"second"])
    for _ in range(2):
        http.request("https://x.invalid/a", label="a", method="REPORT", data=b"<q/>")
    assert all(request.get_header("If-none-match") is None for request in seen)
    assert http._kept == {}


def test_a_304_without_a_kept_body_is_a_failure(server):
    script, seen = server
    script.append(failure(304))
    with pytest.raises(http.HTTPFailed):
        http.request("https://x.invalid/a", label="a")


def test_an_answer_too_large_fails(server):
    script, seen = server
    script.append(b" " * 11)
    with pytest.raises(ValueError, match="larger than 10"):
        http.request("https://x.invalid/a", label="a", limit=10)


def test_no_error_names_the_url(server):
    script, seen = server
    script.extend([failure(500)] * 3)
    with pytest.raises(http.ServerError) as raised:
        http.request("https://user:pass@x.invalid/secret", label="feed", sleep=lambda s: None)
    assert "secret" not in str(raised.value) and "pass" not in str(raised.value)
    assert raised.value.__cause__ is None and raised.value.__suppress_context__


def test_a_prepared_request_keeps_its_own_method_and_headers(server):
    script, seen = server
    script.append(b"ok")
    req = urllib.request.Request("https://x.invalid/a", data=b"<q/>", headers={"Depth": "1"}, method="REPORT")
    http.request(req, label="a", retries=0)
    assert seen[0] is not req and seen[0].get_method() == "REPORT" and seen[0].data == b"<q/>"
    assert seen[0].get_header("Depth") == "1"
    with pytest.raises(TypeError):
        http.request(req, label="a", method="GET")


def test_the_kinds_are_the_names_telegram_may_send():
    from wandbild import notice
    assert all(notice.ERROR_KIND.fullmatch(kind) for kind in http.KINDS)
    assert all(issubclass(getattr(http, kind), http.FetchError) for kind in http.KINDS)


def test_a_key_in_any_header_never_gets_another_keys_answer(server):
    script, seen = server
    script.extend([(b"alice", '"v1"'), b"bob"])
    http.request("https://x.invalid/a", label="a", headers={"X-Api-Key": "A"})
    assert http.request("https://x.invalid/a", label="a", headers={"X-Api-Key": "B"}) == b"bob"
    assert seen[1].get_header("If-none-match") is None


def test_a_malformed_link_is_not_offline_and_not_quoted(server):
    import http.client as client
    script, seen = server
    script.append(client.InvalidURL("nonnumeric port: 'pass@host'"))
    with pytest.raises(http.HTTPFailed) as raised:
        http.request("https://x.invalid/a", label="link", sleep=lambda s: None)
    assert "pass" not in str(raised.value) and len(seen) == 1


def test_a_tls_error_is_offline(server):
    import ssl
    script, seen = server
    script.extend([ssl.SSLError("bad record")] * 3)
    with pytest.raises(http.Offline):
        http.request("https://x.invalid/a", label="a", sleep=lambda s: None)


def test_a_head_answer_with_a_length_is_whole(server, monkeypatch):
    script, seen = server

    class Head(Answer):
        def __init__(self):
            super().__init__(b"")
            self.headers["Content-Length"] = "1234"
    monkeypatch.setattr(http.OPENER, "open", lambda request, timeout: seen.append(request) or Head())
    assert http.request("https://x.invalid/a", label="a", method="HEAD") == b""


def test_an_absurd_length_is_ignored_not_a_crash(server, monkeypatch):
    script, seen = server

    class Huge(Answer):
        def __init__(self):
            super().__init__(b"ok")
            self.headers["Content-Length"] = "9" * 5000
    monkeypatch.setattr(http.OPENER, "open", lambda request, timeout: seen.append(request) or Huge())
    assert http.request("https://x.invalid/a", label="a") == b"ok"


def test_the_callers_request_is_never_changed(server):
    import urllib.request
    script, seen = server
    req = urllib.request.Request("https://x.invalid/a", method="PUT", data=b"x", headers={"If-None-Match": "*"})
    script.append(b"made")
    http.request(req, label="a")
    assert seen[0].get_header("If-none-match") == "*" and req.get_header("If-none-match") == "*"
    get = urllib.request.Request("https://x.invalid/b")
    script.extend([(b"v1", '"v1"'), failure(304)])
    http.request(get, label="b")
    assert http.request(get, label="b") == b"v1"  # the second call found the entry: the key did not drift
    assert seen[2].get_header("If-none-match") == '"v1"' and get.get_header("If-none-match") is None


def test_a_request_http_client_refuses_is_failed_without_its_text(server):
    script, seen = server
    script.append(ValueError("Invalid header value b'Bearer abc\\r'"))
    with pytest.raises(http.HTTPFailed) as raised:
        http.request("https://x.invalid/a", label="a", headers={"Authorization": "Bearer abc"})
    assert "abc" not in str(raised.value)


def test_any_os_error_is_offline(server):
    script, seen = server
    script.extend([OSError(101, "Network is unreachable")] * 3)
    with pytest.raises(http.Offline):
        http.request("https://x.invalid/a", label="a", sleep=lambda s: None)


def test_the_watchdog_stops_a_server_that_trickles_its_headers():
    import socket as sockets
    import threading
    import time
    listener = sockets.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    stop = threading.Event()

    def trickle():
        conn, _ = listener.accept()
        conn.recv(4096)
        try:
            for byte in b"HTTP/1.1 200 OK\r\nX-Slow: " + b"a" * 200:
                if stop.is_set():
                    break
                conn.send(bytes([byte]))
                time.sleep(0.1)
        except OSError:
            pass
        finally:
            conn.close()
    threading.Thread(target=trickle, daemon=True).start()
    start = time.monotonic()
    try:
        with pytest.raises(http.Offline, match="no full answer"):
            http.request(f"http://127.0.0.1:{listener.getsockname()[1]}/", label="slow", timeout=1, retries=0)
    finally:
        stop.set()
        listener.close()
    assert time.monotonic() - start < 3  # each byte came within the 1 s socket timeout; only the watchdog ends it



def _serve(script_bytes, *, pause=0.1, tls_record=False):
    """A real local server: after the request, sends `script_bytes` then drips bytes forever, one per `pause`."""
    import socket as sockets
    import threading
    import time
    listener = sockets.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    stop = threading.Event()

    def run():
        try:
            conn, _ = listener.accept()
        except OSError:
            return
        try:
            if not tls_record:
                conn.recv(4096)
            conn.sendall(script_bytes)
            while not stop.is_set():
                conn.send(b"a")
                time.sleep(pause)
        except OSError:
            pass
        finally:
            conn.close()
    threading.Thread(target=run, daemon=True).start()
    return listener, stop


def _timed(url, match="no full answer"):
    import time
    start = time.monotonic()
    with pytest.raises(http.Offline, match=match) as raised:
        http.request(url, label="slow", timeout=1, retries=0)
    return time.monotonic() - start, raised


def test_a_cut_body_without_a_length_is_never_a_success():
    listener, stop = _serve(b"HTTP/1.1 200 OK\r\nETag: \"v1\"\r\nConnection: close\r\n\r\n")
    try:
        took, _ = _timed(f"http://127.0.0.1:{listener.getsockname()[1]}/")
    finally:
        stop.set()
        listener.close()
    assert took < 3 and http._kept == {}


def test_a_dripped_tls_handshake_is_cut():
    listener, stop = _serve(b"\x16\x03\x03\x40\x00", tls_record=True)  # a TLS record header, then a drip
    try:
        took, _ = _timed(f"https://127.0.0.1:{listener.getsockname()[1]}/", match=None)  # ssl's own timeout or the cut
    finally:
        stop.set()
        listener.close()
    assert took < 3


def test_a_key_kept_off_redirects_is_still_sent(server):
    import urllib.request
    script, seen = server
    req = urllib.request.Request("https://x.invalid/a")
    req.add_unredirected_header("Authorization", "Bearer K")
    script.append(b"ok")
    http.request(req, label="a")
    assert seen[0].get_header("Authorization") == "Bearer K" and "Authorization" not in seen[0].headers


def test_a_malformed_answer_is_failed(server, monkeypatch):
    script, seen = server

    class Broken(Answer):
        def read1(self, *args):
            raise ValueError("invalid literal for int() with base 16: 'zz'")
    monkeypatch.setattr(http.OPENER, "open", lambda request, timeout: seen.append(request) or Broken(b""))
    with pytest.raises(http.HTTPFailed, match="malformed"):
        http.request("https://x.invalid/a", label="a")



def test_a_callers_own_if_none_match_bypasses_the_kept_answer(server):
    import urllib.request
    script, seen = server
    req = urllib.request.Request("https://x.invalid/a")
    req.add_unredirected_header("If-None-Match", '"X"')
    script.append((b"y", '"Y"'))
    http.request(req, label="a")
    assert http._kept == {}


def test_importing_builds_no_tls_context():
    handler = next(h for h in http.opener().handlers if isinstance(h, http._HTTPSHandler))
    assert handler._context is None


def test_a_name_lookup_that_never_answers_ends_at_the_deadline(monkeypatch):
    import socket
    import threading
    release = threading.Event()
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: release.wait(30))
    try:
        took, raised = _timed("http://no-answer.test/", match="name lookup")
    finally:
        release.set()
    assert 0.9 < took < 3


def test_a_connect_that_never_answers_ends_at_the_deadline_over_several_addresses(monkeypatch):
    import socket
    import time
    addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (f"192.0.2.{n}", 80)) for n in (1, 2, 3)]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: addresses)
    waits = []

    def connect(self, target):  # a dead address: answers nothing until its own timeout runs out
        waits.append(self.gettimeout())
        time.sleep(self.gettimeout())
        raise TimeoutError("timed out")

    monkeypatch.setattr(socket.socket, "connect", connect)
    took, _ = _timed("http://dead.test/", match="deadline")
    assert 0.9 < took < 3 and len(waits) == 1 and waits[0] <= 1  # the first address used the whole deadline


def test_each_connect_gets_only_the_time_left(monkeypatch):
    import socket
    import time
    addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (f"192.0.2.{n}", 80)) for n in (1, 2, 3)]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: addresses)
    waits = []

    def connect(self, target):
        waits.append(self.gettimeout())
        time.sleep(0.15)
        raise ConnectionRefusedError("refused")

    monkeypatch.setattr(socket.socket, "connect", connect)
    took, _ = _timed("http://refused.test/", match=None)  # the last refusal, as a lost connection
    assert len(waits) == 3 and all(a >= b for a, b in zip(waits, waits[1:])) and waits[2] < waits[0] and took < 3


def test_a_lookup_error_is_a_lost_connection(monkeypatch):
    import socket

    def fail(*args, **kwargs):
        raise socket.gaierror(-2, "unknown")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    _timed("http://nowhere.test/", match=None)


def test_outside_an_attempt_the_connect_is_the_plain_call(monkeypatch):
    import socket
    seen = []
    monkeypatch.setattr(socket, "create_connection", lambda *args: seen.append(args) or "sock")
    assert http._connect(("x.test", 80), 3, None) == "sock" and seen == [(("x.test", 80), 3, None)]


def test_lookups_that_never_answer_are_capped_and_a_spent_deadline_starts_none(monkeypatch):
    import socket
    import threading
    release = threading.Event()
    started = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: started.append(1) or release.wait(30))
    monkeypatch.setattr(http, "_lookups", threading.BoundedSemaphore(2))
    try:
        for _ in range(2):
            _timed("http://hung.test/", match="name lookup")
        took, _ = _timed("http://hung.test/", match="name lookup")  # both slots held: no third thread
        assert len(started) == 2 and took < 0.5
        with pytest.raises(http.Offline):
            http._resolve("hung.test", 80, http.monotonic() - 1, "x")
        assert len(started) == 2
    finally:
        release.set()


def test_a_socket_that_cannot_be_made_for_one_address_tries_the_next(monkeypatch):
    import socket
    addresses = [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", 80, 0, 0)),
                 (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 80))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: addresses)
    real = socket.socket
    made = []

    def maker(family, kind, proto):
        made.append(family)
        if family == socket.AF_INET6:
            raise OSError("no ipv6")
        return real(family, kind, proto)

    monkeypatch.setattr(socket, "socket", maker)
    monkeypatch.setattr(real, "connect", lambda self, target: None)
    http._watch.state = {"deadline": http.monotonic() + 5, "label": "x"}
    try:
        sock = http._connect(("x.test", 80), 3)
    finally:
        http._watch.state = None
    sock.close()
    assert made == [socket.AF_INET6, socket.AF_INET]
