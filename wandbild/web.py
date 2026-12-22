"""The one careful HTTP path for plug-ins (#96): bounded, no redirects, no proxy, errors sorted into kinds.

`request()` reads a whole answer within a size limit and a deadline, retries with growing waits on a lost
connection and on server errors, honours Retry-After on 429, and for a plain GET sends If-None-Match and returns the
kept body on 304. A failed request raises one of the kinds below; an answer over the size limit raises TooLarge (a
ValueError). The text names the `label`, never the URL, which may hold a secret. A watchdog shuts the connection
when the deadline passes, so a server that trickles its headers or body cannot hold an attempt longer; the name
lookup and every connect count against the same deadline. Not a plug-in: `discover` loads only packages.
"""
import hashlib
import http.client
import ipaddress
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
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
    """Any other 3xx or 4xx (the text has the status code), or a request that cannot be sent."""

    moved = ""  # where a redirect points; `picture` alone looks at it


class TooLarge(ValueError):
    """The answer is larger than the limit."""


KINDS = tuple(kind.__name__ for kind in (Offline, NotAllowed, RateLimited, ServerError, HTTPFailed))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A key must not follow a redirect to another address."""

    def redirect_request(self, *args, **kwargs):
        return None


_watch = threading.local()  # the running attempt's sockets, per thread: the watchdog shuts them at the deadline


def _cut(sock) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:  # already closed or detached
        pass


def _register(sock) -> None:
    state = getattr(_watch, "state", None)
    if state is None:
        return
    with state["lock"]:
        state["socks"].append(sock)
        if state["expired"]:
            _cut(sock)


LOOKUPS = 8  # name lookups left running at once (see _resolve)
_lookups = threading.BoundedSemaphore(LOOKUPS)


def _resolve(host, port, deadline: float, label: str) -> list:
    """The addresses of `host`, or Offline when the lookup is not done by `deadline`. A lookup cannot be interrupted:
    it runs in a daemon thread that is left to finish alone, so at most LOOKUPS run at once: a resolver that never
    answers makes later attempts end as Offline instead of piling up threads."""
    if deadline - monotonic() <= 0 or not _lookups.acquire(blocking=False):
        raise Offline(f"{label}: the name lookup did not answer in time")
    done = threading.Event()
    result: dict = {}

    def look():
        try:
            result["infos"] = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
        except Exception as error:  # handed to the waiting thread, never lost in this one
            result["error"] = error
        except BaseException:
            result["error"] = OSError("the name lookup was interrupted")
        finally:
            _lookups.release()
            done.set()
    try:
        threading.Thread(target=look, daemon=True).start()
    except RuntimeError:  # no thread to start
        _lookups.release()
        raise Offline(f"{label}: the name lookup could not start") from None
    if not done.wait(max(0.0, deadline - monotonic())):
        raise Offline(f"{label}: the name lookup did not answer in time")
    if "error" in result:
        raise result["error"]
    return result["infos"]


def public(address: str) -> bool:
    """Whether `address` (an IP as text) is a public one: not private, loopback, link-local, shared, multicast, reserved
    or unspecified, for IPv4 and IPv6 (an IPv4 address inside an IPv6 one is judged as the IPv4 address)."""
    try:
        found = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(found, ipaddress.IPv6Address) and found.ipv4_mapped is not None:
        found = found.ipv4_mapped
    return found.is_global and not found.is_multicast


_HOME = [ipaddress.ip_network(net) for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",
                                              "::1/128", "fc00::/7", "fe80::/10")]  # 169.254 and fe80: no router passes them on
_TAILSCALE = ipaddress.ip_network("fd7a:115c:a1e0::/48")  # looks like a home network, and its computers can be anywhere


def home(address: str) -> bool:
    """Whether `address` (an IP as text) is on this computer or in a home network. Every other one is outside, also a
    special one that is not public."""
    try:
        found = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    found = getattr(found, "ipv4_mapped", None) or found
    return any(found in net for net in _HOME) and found not in _TAILSCALE


def _connect(address, timeout, source_address=None) -> socket.socket:
    """socket.create_connection with the lookup and each address's connect held to the running attempt's deadline.
    With no attempt running (`_watch.state` unset) it is the plain call."""
    state = getattr(_watch, "state", None)
    if state is None or state.get("deadline") is None:
        return socket.create_connection(address, timeout, source_address)
    deadline, label = state["deadline"], state["label"]
    host, port = address
    error: OSError | None = None
    for family, kind, proto, _, target in _resolve(host, port, deadline, label):
        if state.get("public_only") and not public(target[0]):  # the address the name resolved to, not the name
            error = HTTPFailed(f"{label}: the address is not a public one")
            continue
        if state.get("home_only") and not home(target[0]):
            error = HTTPFailed(f"{label}: the address is not at home")
            continue
        left = deadline - monotonic()
        if left <= 0:
            raise Offline(f"{label}: no connection within the deadline")
        sock = None
        try:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(left if not isinstance(timeout, (int, float)) else min(timeout, left))
            if source_address:
                sock.bind(source_address)
            sock.connect(target)
            return sock
        except OSError as failed:  # the next address
            error = failed
            if sock is not None:
                sock.close()
        except BaseException:
            if sock is not None:
                sock.close()
            raise
    if isinstance(error, HTTPFailed):
        raise error
    raise error or OSError(f"{label}: the name has no address")


class _Watched:
    """Registers every socket a connection opens with the running attempt's watchdog."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        def watched(address, timeout=None, source_address=None):  # http.client calls it per instance, so set here
            sock = _connect(address, timeout, source_address)
            _register(sock)  # the plain socket; for https the context below registers the TLS one
            return sock
        self._create_connection = watched


class _WatchedHTTP(_Watched, http.client.HTTPConnection):
    pass


class _WatchedHTTPS(_Watched, http.client.HTTPSConnection):
    pass


class _HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_WatchedHTTP, req)


class _WatchedContext(ssl.SSLContext):
    """Registers the TLS socket before its handshake, so a server that drips the handshake is cut too (ssl
    detaches the plain socket it wraps, so cutting that one would do nothing)."""

    def wrap_socket(self, sock, *args, do_handshake_on_connect=True, **kwargs):
        tls = super().wrap_socket(sock, *args, do_handshake_on_connect=False, **kwargs)
        _register(tls)
        if do_handshake_on_connect:
            try:
                tls.do_handshake()
            except BaseException:
                tls.close()  # http.client keeps no reference to a socket whose handshake failed
                raise
        return tls


def _context() -> ssl.SSLContext:
    """The defaults of ssl.create_default_context (certificates and host names checked), watched."""
    context = _WatchedContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    context.set_alpn_protocols(["http/1.1"])
    return context


class _HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__()
        self._context = None  # urllib builds a default one here; ours replaces it on first use

    def https_open(self, req):
        if self._context is None:  # built on first use, so importing the helper never touches the CA store
            self._context = _context()
        return self.do_open(_WatchedHTTPS, req, context=self._context)


def opener() -> urllib.request.OpenerDirector:
    """No redirects, never through a proxy (an empty ProxyHandler replaces the one that reads http_proxy), and
    connections the watchdog in `body` can shut."""
    return urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}), _HTTPHandler, _HTTPSHandler)


OPENER = opener()
KEEP = 32  # answers kept for If-None-Match, the oldest dropped first
KEEP_BYTES = 1_000_000  # a larger answer is never kept
SCHEMES = ("http", "https")
IDEMPOTENT = ("GET", "HEAD", "OPTIONS", "PROPFIND", "REPORT")  # only these are sent again after a failure
_kept: dict[tuple[str, str], tuple[str, bytes]] = {}  # (url, credential hash) -> (etag, body), in memory only
_kept_lock = threading.Lock()


def body(req: urllib.request.Request, *, timeout: float, label: str, limit: int = MAX_BYTES,
         deadline: float | None = None, public_only: bool = False, home_only: bool = False) -> tuple[bytes, object]:
    """One attempt: the whole answer within `limit` bytes, and by `deadline` (monotonic; default now + timeout).
    Returns the body and the response's headers (None from a test fake). A watchdog shuts the attempt's sockets
    when the deadline passes, so the TLS handshake, the headers and the body are held to it, and the name lookup
    and each address's connect count against the same deadline. Raises urllib's own
    errors, TooLarge when the answer is too large and Offline when it is not complete in time or shorter than its
    Content-Length."""
    deadline = min(deadline, monotonic() + timeout) if deadline is not None else monotonic() + timeout
    state = {"socks": [], "expired": False, "done": False, "lock": threading.Lock(), "deadline": deadline,
             "label": label, "public_only": public_only, "home_only": home_only}

    def expire():
        with state["lock"]:
            if state["done"]:  # the attempt ended (and may have closed its sockets): cut nothing
                return
            state["expired"] = True
            for sock in state["socks"]:
                _cut(sock)
    watchdog = threading.Timer(max(0.0, deadline - monotonic()), expire)
    watchdog.daemon = True
    watchdog.start()
    _watch.state = state  # after the start: a watchdog that cannot start leaves no state behind
    data = b""
    try:
        with OPENER.open(req, timeout=timeout) as response:
            try:
                while chunk := response.read1(CHUNK):
                    data += chunk
                    if len(data) > limit:
                        raise TooLarge(f"{label}: answer larger than {limit} bytes")
                    if monotonic() > deadline:
                        raise Offline(f"{label}: no full answer within {timeout} s")
            except TooLarge:
                raise
            except ValueError:  # defensive: http.client turns most parse errors into IncompleteRead (Offline)
                if state["expired"]:  # ssl raises ValueError on a socket the watchdog has just shut
                    raise Offline(f"{label}: no full answer within {timeout} s") from None
                raise HTTPFailed(f"{label}: malformed answer") from None
            finally:
                with state["lock"]:  # before the with closes the socket, so the watchdog cannot cut a reused fd
                    state["done"] = True
            if state["expired"]:  # a cut reads as a clean end when the answer has no length: never a success
                raise Offline(f"{label}: no full answer within {timeout} s")
            headers = getattr(response, "headers", None)
            length = headers.get("Content-Length") if headers is not None else None
            length = (length or "").strip()
            if (req.get_method() != "HEAD" and length.isascii() and length.isdigit() and len(length) < 19
                    and len(data) < int(length)):
                raise Offline(f"{label}: answer cut short")
            return data, headers
    except Exception as error:
        if state["expired"] and not isinstance(error, (urllib.error.HTTPError, FetchError, TooLarge)):
            raise Offline(f"{label}: no full answer within {timeout} s") from None  # the cut broke it
        raise
    finally:
        with state["lock"]:
            state["done"] = True
        watchdog.cancel()
        _watch.state = None


def _retry_after(error: urllib.error.HTTPError) -> float:
    value = (error.headers.get("Retry-After", "") if error.headers is not None else "").strip()
    try:
        if value.isascii() and value.isdigit():
            return float(value)
        return max(0.0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return BACKOFF


def _key(req: urllib.request.Request) -> tuple[str, str]:
    # every header the caller set (an API key may travel in any of them), so another credential never gets this answer
    headers = sorted((name.lower(), value) for name, value in [*req.headers.items(), *req.unredirected_hdrs.items()])
    return req.full_url, hashlib.sha256(repr(headers).encode()).hexdigest()


def _copy(req: urllib.request.Request) -> urllib.request.Request:
    """What is sent: urllib and If-None-Match change this copy, never the caller's Request."""
    send = urllib.request.Request(req.full_url, data=req.data, headers=dict(req.headers), method=req.get_method())
    for name, value in req.unredirected_hdrs.items():  # a key kept off redirects stays off them, and is sent
        send.add_unredirected_header(name, value)
    return send


def request(target: str | urllib.request.Request, *, label: str, timeout: float = 10, method: str | None = None,
            data: bytes | None = None, headers: dict | None = None, limit: int = MAX_BYTES,
            deadline: float | None = None, retries: int = 2, keep: bool = True, public_only: bool = False,
            home_only: bool = False, sleep=time.sleep) -> bytes:
    """The whole answer of one request, or one of the kinds above.

    `target` is an http(s) URL or a prepared Request (then `method`, `data` and `headers` must be left out).
`deadline` is a monotonic
    time no attempt or wait may pass. By default it is `retries + 1` attempts of `timeout` plus the growing waits,
    so a Retry-After longer than that raises RateLimited instead of holding the plug-in's thread; keep the default
    under the manifest's `timeout`. `retries` counts the attempts after the first and applies only to idempotent
    methods. Retry-After is honoured on 429 only. With `keep`, a plain GET keeps its ETag and body in memory (bounded) and asks with
    If-None-Match; pass `keep=False` for an answer that must not stay in memory. With `public_only` a connection is
    made only to a public address (see `public`), checked on the address each name resolves to; any other raises
    HTTPFailed (a redirect is never followed, so none can lead to a private one). `home_only` is the opposite: only to an address
    in the home network (see `home`).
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
    own_tag = req.has_header("If-none-match") or "If-none-match" in req.unredirected_hdrs
    plain = keep and req.get_method() == "GET" and req.data is None and not own_tag  # the caller's tag would win
    key = _key(req) if plain else None
    with _kept_lock:
        kept = _kept.get(key) if plain else None
    send = _copy(req)
    if kept:
        send.add_header("If-None-Match", kept[0])
    wait, failure = BACKOFF, None
    for attempt in range(retries + 1):
        last = attempt == retries
        try:
            answer, response_headers = body(send, timeout=timeout, label=label, limit=limit, deadline=deadline,
                                            public_only=public_only, home_only=home_only)
        except urllib.error.HTTPError as error:
            code = error.code
            error.close()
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
                failed = HTTPFailed(f"{label}: HTTP {code}")
                failed.moved = (error.headers.get("Location") or "") if error.headers is not None and code < 400 else ""
                raise failed from None
            failure = ServerError(f"{label}: HTTP {code}")
        except Offline as error:
            failure = error
        except http.client.InvalidURL:  # a malformed link, not the network; its message quotes the URL
            raise HTTPFailed(f"{label}: not a valid URL") from None
        except TooLarge:
            raise
        except (OSError, http.client.HTTPException) as error:  # URLError, TLS, timeouts and resets are OSErrors
            failure = Offline(f"{label}: {type(error).__name__}")
        except ValueError:  # http.client refused what was to be sent (a control character, a non-ASCII path); its
            raise HTTPFailed(f"{label}: the request cannot be sent") from None  # text may quote a header's key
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


def picture(url: str, *, label: str, limit: int, headers: dict | None = None) -> bytes:
    """A public picture. The one place that follows a redirect: once, by https, to a public address of the same site
    (images.museum.org may point to images2.museum.org). Never use it with a key."""
    try:
        return request(url, label=label, limit=limit, headers=headers, keep=False, public_only=True)
    except HTTPFailed as failed:
        there = urllib.parse.urljoin(url, failed.moved) if failed.moved else ""
        if not there.startswith("https://") or _site(there) != _site(url):
            raise
    return request(there, label=label, limit=limit, headers=headers, keep=False, public_only=True)


def _site(url: str) -> str:
    """museum.org for images.museum.org; a name with two parts or an address stands for itself."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    first, _, rest = host.partition(".")
    return rest if first and "." in rest and not host.replace(".", "").isdigit() else host
