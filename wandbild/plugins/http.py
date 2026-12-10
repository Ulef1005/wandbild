"""The one careful HTTP path for plug-ins (#96): bounded, no redirects, no proxy, errors sorted into kinds.

`request()` reads a whole answer within a size limit and a deadline, retries with growing waits on a lost
connection and on server errors, honours Retry-After on 429, and for a plain GET sends If-None-Match and returns the
kept body on 304. A failure raises one of the kinds below; its text names the `label`, never the URL, which may
hold a secret. Not a plug-in: `discover` loads only packages.
"""
import threading
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from datetime import UTC, datetime
from time import monotonic

MAX_BYTES = 1_000_000
CHUNK = 65_536
BACKOFF = 1.0  # seconds before the first retry; doubled for each next one


class FetchError(Exception):
    """A read failed. The subclass is the kind; the runner stores and Telegram sends only its name."""


class Offline(FetchError):
    """No connection, or no full answer in time."""


class NotAllowed(FetchError):
    """401 or 403: a wrong or missing key."""


class RateLimited(FetchError):
    """429, and waiting as asked would pass the deadline or the retries."""


class ServerError(FetchError):
    """5xx."""


class HTTPFailed(FetchError):
    """Any other 3xx or 4xx; the text has the status code."""


KINDS = tuple(kind.__name__ for kind in (Offline, NotAllowed, RateLimited, ServerError, HTTPFailed))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A key must not follow a redirect to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


def opener() -> urllib.request.OpenerDirector:
    """No redirects, and never through a proxy (an empty ProxyHandler replaces the one that reads http_proxy)."""
    return urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


OPENER = opener()
_kept: dict[str, tuple[str, bytes]] = {}  # url -> (etag, body), plain GETs only, in memory: one full read after a restart
_kept_lock = threading.Lock()


def body(req: urllib.request.Request, *, timeout: float, label: str, limit: int = MAX_BYTES,
         deadline: float | None = None) -> tuple[bytes, object]:
    """One attempt: the whole answer within `limit` bytes, and by `deadline` (monotonic; default now + timeout).
    Returns the body and the response's headers (None from a test fake). Raises urllib's own errors, ValueError when
    the answer is too large and Offline when it is not complete in time."""
    deadline = min(deadline, monotonic() + timeout) if deadline is not None else monotonic() + timeout
    data = b""
    with OPENER.open(req, timeout=timeout) as response:
        while chunk := response.read1(CHUNK):  # one receive at a time, so the deadline is checked between them
            data += chunk
            if len(data) > limit:
                raise ValueError(f"{label}: answer larger than {limit} bytes")
            if monotonic() > deadline:
                raise Offline(f"{label}: no full answer within {timeout} s")
        return data, getattr(response, "headers", None)


def _retry_after(error: urllib.error.HTTPError) -> float:
    value = error.headers.get("Retry-After", "") if error.headers is not None else ""
    if value.strip().isdigit():
        return float(value.strip())
    try:
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError):
        return BACKOFF


def request(target: str | urllib.request.Request, *, label: str, timeout: float = 10, method: str | None = None,
            data: bytes | None = None, headers: dict | None = None, limit: int = MAX_BYTES,
            deadline: float | None = None, retries: int = 2, sleep=time.sleep) -> bytes:
    """The whole answer of one request, or one of the kinds above.

    `target` is a URL or a prepared Request (then `method`, `data` and `headers` must be left out). `deadline` is
    a monotonic time no attempt or wait may pass; by default each attempt has `timeout` and the waits add to it, so
    keep `retries * (timeout + waits)` under the manifest's `timeout`. `retries` counts the attempts after the
    first. A plain GET keeps its ETag and body in memory and asks with If-None-Match.
    """
    if isinstance(target, urllib.request.Request):
        if method or data is not None or headers:
            raise TypeError("a prepared Request carries its own method, data and headers")
        req = target
    else:
        req = urllib.request.Request(target, data=data, headers=dict(headers or {}), method=method)
    url = req.full_url
    plain = req.get_method() == "GET" and req.data is None
    with _kept_lock:
        kept = _kept.get(url) if plain else None
    if kept:
        req.add_header("If-None-Match", kept[0])
    wait = BACKOFF
    for attempt in range(retries + 1):
        last = attempt == retries
        try:
            answer, response_headers = body(req, timeout=timeout, label=label, limit=limit, deadline=deadline)
        except urllib.error.HTTPError as error:
            code = error.code
            if code == 304 and kept:  # under _NoRedirect a 304 arrives as an error
                return kept[1]
            if code in (401, 403):
                raise NotAllowed(f"{label}: HTTP {code}") from None
            if code == 429:
                pause = _retry_after(error)
                if last or (deadline is not None and monotonic() + pause > deadline):
                    raise RateLimited(f"{label}: HTTP 429") from None
                sleep(pause)
                continue
            if 500 <= code < 600:
                if last:
                    raise ServerError(f"{label}: HTTP {code}") from None
            else:
                raise HTTPFailed(f"{label}: HTTP {code}") from None
        except Offline:
            if last:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if last:
                raise Offline(f"{label}: {type(error).__name__}") from None
        else:
            etag = response_headers.get("ETag") if response_headers is not None else None
            if plain and etag:
                with _kept_lock:
                    _kept[url] = (etag, answer)
            return answer
        if deadline is not None and monotonic() + wait > deadline:
            raise Offline(f"{label}: no answer before the deadline")
        sleep(wait)
        wait *= 2
    raise AssertionError("unreachable")  # pragma: no cover
