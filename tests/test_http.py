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


def test_a_wait_past_the_deadline_stops_the_retries(server, monkeypatch):
    script, seen = server
    monkeypatch.setattr(http, "monotonic", lambda: 100.0)
    script.append(failure(500))
    with pytest.raises(http.Offline, match="deadline"):
        http.request("https://x.invalid/a", label="a", deadline=100.5, sleep=lambda s: None)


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
    assert seen[0] is req and seen[0].get_method() == "REPORT"
    with pytest.raises(TypeError):
        http.request(req, label="a", method="GET")


def test_the_kinds_are_the_names_telegram_may_send():
    from wandbild import notice
    assert all(notice.ERROR_KIND.fullmatch(kind) for kind in http.KINDS)
    assert all(issubclass(getattr(http, kind), http.FetchError) for kind in http.KINDS)
