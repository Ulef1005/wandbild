"""Who may use the app: one password for the household, a cookie for each browser, and one key for programs.

Only hashes are stored. A display has its own token, which opens its picture and nothing else.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import threading
import time

from fastapi import Request

from . import db

COOKIE = "wandbild"
LASTS = 180 * 24 * 3600
SHORTEST = 8
HOME = [ipaddress.ip_network(net) for net in (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "::1/128", "fc00::/7", "fe80::/10",
    "100.64.0.0/10")]  # the last one is where private networks such as Tailscale live
_failed: dict[str, list[float]] = {}
_guard = threading.Lock()
door = threading.Lock()  # held from checking a password to its new session, so a changed password lets nobody slip in


class Refused(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(text)
        self.status = status


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_set() -> bool:
    return bool(db.setting("password"))


def check_new(password) -> None:
    if not isinstance(password, str) or not SHORTEST <= len(password) <= 200:
        raise Refused(422, f"Use at least {SHORTEST} characters.")


def set_password(password) -> None:
    """Every browser is signed out by a new password."""
    check_new(password)
    salt = os.urandom(16)
    saved = f"{base64.b64encode(salt).decode()}${base64.b64encode(_scrypt(password, salt)).decode()}"
    with db.connect() as c:  # both or neither
        c.execute("DELETE FROM sessions")
        c.execute("INSERT OR REPLACE INTO settings VALUES ('password',?)", (json.dumps(saved),))


def is_saved_password(value: str) -> bool:
    """Whether this text from a settings table is a password that somebody can sign in with."""
    try:
        salt, wanted = (base64.b64decode(part, validate=True) for part in json.loads(value).split("$"))
    except (ValueError, AttributeError):
        return False
    return len(salt) == 16 and len(wanted) == 64


def _right(password) -> bool:
    saved = db.setting("password")
    if not saved or not isinstance(password, str) or len(password) > 200:
        return False
    salt, wanted = (base64.b64decode(part) for part in saved.split("$"))
    return hmac.compare_digest(_scrypt(password, salt), wanted)


def address(request: Request) -> str:
    """Where a request comes from; behind a proxy on this machine or network, the last address the proxy added."""
    direct = request.client.host if request.client else ""
    passed = request.headers.get("x-forwarded-for", "").rpartition(",")[2].strip()
    return passed if passed and _near(direct) else direct


def _near(host: str) -> bool:
    try:
        found = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return False
    found = getattr(found, "ipv4_mapped", None) or found
    return any(found.version == home.version and found in home for home in HOME)


def from_home(request: Request) -> bool:
    """Every address on the way must be near: with two proxies in a row, the last one a proxy added is only the other proxy."""
    passed = [host.strip() for line in request.headers.getlist("x-forwarded-for") for host in line.split(",")]
    return all(map(_near, [request.client.host if request.client else "", *passed]))


def check_password(request: Request, password) -> None:
    """Five wrong passwords from one address, or fifty from all, and it waits a minute."""
    who, now = address(request), time.time()
    with _guard:
        for key in list(_failed):
            _failed[key] = [at for at in _failed[key] if now - at < 60]
            if not _failed[key]:
                del _failed[key]
        if len(_failed.get(who, [])) >= 5 or sum(map(len, _failed.values())) >= 50:
            raise Refused(429, "Too many tries. Wait a minute.")
        _failed.setdefault(who, []).append(now)  # counted before the check, so parallel tries do not slip through
    if not _right(password):
        raise Refused(401, "That is not the password.")
    with _guard:
        _failed.pop(who, None)


def new_session() -> str:
    token = secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE seen<?", (time.time() - LASTS,))
        c.execute("INSERT INTO sessions VALUES (?,?)", (_hash(token), time.time()))
    return token


def end_session(token: str) -> None:
    with db.connect() as c:
        c.execute("DELETE FROM sessions WHERE hash=?", (_hash(token),))


def new_key() -> str:
    key = "wb_" + secrets.token_urlsafe(32)
    db.put_setting("api_key", _hash(key))
    return key


def allowed(request: Request) -> bool:
    bearer = request.headers.get("authorization", "")
    if bearer.startswith("Bearer "):
        return hmac.compare_digest(db.setting("api_key", ""), _hash(bearer[7:]))
    token = request.cookies.get(COOKIE)
    if not token:
        return False
    # a page on another site can make a browser send a form, but not this header
    if request.method not in ("GET", "HEAD") and request.headers.get("x-wandbild") != "1":
        return False
    with db.connect() as c:
        row = c.execute("SELECT seen FROM sessions WHERE hash=?", (_hash(token),)).fetchone()
        if not row or time.time() - row["seen"] > LASTS:
            return False
        if time.time() - row["seen"] > 3600:
            c.execute("UPDATE sessions SET seen=? WHERE hash=?", (time.time(), _hash(token)))
    return True
