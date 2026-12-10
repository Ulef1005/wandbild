"""The one careful HTTP path for plug-ins (#96): bounded, no redirects, no proxy, errors sorted into kinds.

`request()` reads a whole answer within a size limit and a deadline, retries with growing waits on a lost
connection and on server errors, honours Retry-After on 429, and for a plain GET sends If-None-Match and returns the
kept body on 304. A failed request raises one of the kinds below; an answer over the size limit raises ValueError.
The text names the `label`, never the URL, which may hold a secret. The deadline is checked while the body arrives;
connecting and the headers are bounded only by `timeout` per socket operation, so a server that trickles its
headers can hold an attempt longer. Not a plug-in: `discover` loads only packages.
"""
import hashlib
import http.client
import ssl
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
KEEP = 32  # answers kept for If-None-Match, the oldest dropped first
KEEP_BYTES = 1_000_000  # a larger answer is never kept
SCHEMES = ("http", "https")
IDEMPOTENT = ("GET", "HEAD", "OPTIONS", "PROPFIND", "REPORT")  # only these are sent again after a failure
_kept: dict[tuple[str, str], tuple[str, bytes]] = {}  # (url, credential hash) -> (etag, body), in memory only
_kept_lock = threading.Lock()


def body(req: urllib.request.Request, *, timeout: float, label: str, limit: int = MAX_BYTES,
         deadline: float | None = None) -> tuple[bytes, object]:
    """One attempt: the whole answer within `limit` bytes, and by `deadline` (monotonic; default now + timeout).
    Returns the body and the response's headers (None from a test fake). The deadline is checked between body
    receives; connecting and the headers are bounded by `timeout` per socket operation only. Raises urllib's own
    errors, ValueError when the answer is too large and Offline when it is not complete in time or shorter than
    its Content-Length."""
    deadline = min(deadline, monotonic() + timeout) if deadline is not None else monotonic() + timeout
    data = b""
    with OPENER.open(req, timeout=timeout) as response:
        while chunk := response.read1(CHUNK):  # one receive at a time, so the deadline is checked between them
            data += chunk
            if len(data) > limit:
                raise ValueError(f"{label}: answer larger than {limit} bytes")
            if monotonic() > deadline:
                raise Offline(f"{label}: no full answer within {timeout} s")
        headers = getattr(response, "headers", None)
        length = headers.get("Content-Length") if headers is not None else None
        length = (length or "").strip()
        if (req.get_method() != "HEAD" and length.isascii() and length.isdigit() and len(length) < 19
                and len(data) < int(length)):
            raise Offline(f"{label}: answer cut short")
        return data, headers


def _retry_after(error: urllib.error.HTTPError) -> float:
    value = (error.headers.get("Retry-After", "") if error.headers is not None else "").strip()
    try:
        if value.isascii() and value.isdigit():
            return float(value)
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return BACKOFF


def _key(req: urllib.request.Request) -> tuple[str, str]:
    # every header a caller set (an API key may travel in any of them), so another credential never gets this answer
    headers = sorted((name.lower(), value) for name, value in req.header_items() if name.lower() != "if-none-match")
    return req.full_url, hashlib.sha256(repr(headers).encode()).hexdigest()


def request(target: str | urllib.request.Request, *, label: str, timeout: float = 10, method: str | None = None,
            data: bytes | None = None, headers: dict | None = None, limit: int = MAX_BYTES,
            deadline: float | None = None, retries: int = 2, keep: bool = True, sleep=time.sleep) -> bytes:
    """The whole answer of one request, or one of the kinds above.

    `target` is an http(s) URL or a prepared Request (then `method`, `data` and `headers` must be left out).
    `deadline` is a monotonic time no body read or wait may pass. By default it is `retries + 1` attempts of
    `timeout` plus the growing waits, so a Retry-After longer than that raises RateLimited instead of holding the
    plug-in's thread. Keep the default under the manifest's `timeout`. Connecting and the headers are bounded only
    per socket operation: a server that trickles its headers can hold an attempt longer than `timeout`. `retries` counts the attempts after the first and applies only to
    idempotent methods. With `keep`, a plain GET keeps its ETag and body in memory (bounded) and asks with
    If-None-Match; pass `keep=False` for an answer that must not stay in memory.
    """
    if deadline is None:
        deadline = monotonic() + (retries + 1) * timeout + BACKOFF * (2 ** retries - 1)
    try:
        if isinstance(target, urllib.request.Request):
            if method or data is not None or headers:
                raise TypeError("a prepared Request carries its own method, data and headers")
            req = target
        else:
            req = urllib.request.Request(target, data=data, headers=dict(headers or {}), method=method)
        scheme = req.type
    except ValueError:  # urllib's message quotes the URL, which may hold a key
        raise HTTPFailed(f"{label}: not a valid URL") from None
    if scheme not in SCHEMES:
        raise HTTPFailed(f"{label}: only http and https are read")
    if req.get_method() not in IDEMPOTENT:
        retries = 0
    plain = keep and req.get_method() == "GET" and req.data is None
    key = _key(req) if plain else None
    with _kept_lock:
        kept = _kept.get(key) if plain else None
    if kept:
        req.add_header("If-None-Match", kept[0])
    else:  # a reused Request may carry one from an answer no longer kept
        req.remove_header("If-none-match")
    wait, failure = BACKOFF, None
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
                if last or monotonic() + pause > deadline:
                    raise RateLimited(f"{label}: HTTP 429") from None
                sleep(pause)
                continue
            if not 500 <= code < 600:
                raise HTTPFailed(f"{label}: HTTP {code}") from None
            failure = ServerError(f"{label}: HTTP {code}")
        except Offline as error:
            failure = error
        except http.client.InvalidURL:  # a malformed link, not the network; its message quotes the URL
            raise HTTPFailed(f"{label}: not a valid URL") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError,
                http.client.HTTPException) as error:
            failure = Offline(f"{label}: {type(error).__name__}")
        else:
            etag = response_headers.get("ETag") if response_headers is not None else None
            if plain and etag and len(answer) <= KEEP_BYTES:
                with _kept_lock:
                    _kept.pop(key, None)
                    _kept[key] = (etag, answer)
                    while len(_kept) > KEEP:
                        del _kept[next(iter(_kept))]
            return answer
        if last or monotonic() + wait > deadline:
            raise failure from None
        sleep(wait)
        wait *= 2
    raise AssertionError("unreachable")  # pragma: no cover
