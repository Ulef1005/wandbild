"""Config plug-ins (#25): a data source the admin defines in Settings, with no code.

A config plug-in is a stored JSON body (`store.config_plugins`):

    {"name": "Pollen", "url": "https://example.org/api/pollen", "secret": "PLUGIN_POLLEN_KEY", "header": "Authorization",
     "interval": 3600, "old_after": 7200, "fields": [{"path": "daily.0.max", "key": "today"}]}

- `url` is https only and never a private or loopback address; the secret is sent in a header, never in the address.
  `secret` is the name of a secret saved in Settings (optional), always starting with `PLUGIN_`, so a plug-in can never
  send one of Wandbild's own secrets or an environment variable to its address; `header` is the header it travels in (default
  `Authorization`, sent as `Bearer <secret>`; any other header gets the bare secret).
- `interval` is the seconds between fetches, or null: then the plug-in is fetched only while a template or plan uses it,
  every `old_after` / 2. `old_after` defaults to twice the interval (six hours with neither).
- `fields` maps a dotted path of the answer (numbers are array positions: `daily.0.max`) to a key of the plug-in's data. A
  path the answer does not hold gives null, not an error. Only a number, text, true/false or null is kept; an object or a
  list becomes null.

`ConfiguredPlugin` is a `Plugin` with a manifest made from the body, so the runner, the secret list and the notice treat
it like a folder plug-in. Its id is the slug of its name.
"""
from __future__ import annotations

import ipaddress
import json
import math
import logging
import re
import sqlite3
import urllib.parse
from datetime import timedelta
from time import monotonic

from . import Plugin, http
from .. import config_store, manifest, store

log = logging.getLogger(__name__)
SLUG = re.compile(r"[a-z][a-z0-9-]{0,39}")
KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
SECRET_PREFIX = "PLUGIN_"  # a config plug-in names only its own kind of secret: never TELEGRAM_BOT_TOKEN, HA_*, or an environment variable
HEADER = re.compile(r"[A-Za-z0-9-]{1,40}")
MAX_FIELDS = 20
DEFAULT_OLD_AFTER = 6 * 3600  # seconds, when neither an interval nor old_after is given
MIN_SECONDS = 60
MAX_SECONDS = 30 * 86400
TIMEOUT = 60  # seconds a fetch may take before it counts as hanging; one attempt waits 10 s
NAME_LOOKUP = 5  # seconds a name may take to resolve when a body is checked


class ConfigError(ValueError):
    """A body that is not a config plug-in; the text names the field."""


def slug(name: str) -> str:
    """The id of a name: lower-case, anything but a letter or digit becomes one hyphen, at most 40 characters, starting
    with a letter. Empty when the name holds no letter."""
    text = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    text = re.sub(r"^[0-9-]+", "", text)[:40].strip("-")
    return text


def _seconds(body: dict, key: str) -> int | None:
    value = body.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_SECONDS <= value <= MAX_SECONDS:
        raise ConfigError(f"{key}: whole seconds, {MIN_SECONDS} to {MAX_SECONDS}, or null")
    return value


REFUSED = "a private or loopback address"


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text.split("%", 1)[0])
    except ValueError:
        return False
    return True


def address_refused(host: str, resolve: bool = True) -> str | None:
    """Why `host` may not be called: it is, or (with `resolve`) resolves to, an address that is not public. None when it
    is fine, or when the name does not resolve now (the fetch then fails as offline and says so)."""
    literal = host.strip("[]")
    if _is_ip(literal):
        return None if http.public(literal) else REFUSED
    if not resolve:
        return None
    try:
        addresses = {info[4][0] for info in http._resolve(host, 443, monotonic() + NAME_LOOKUP, "address")}
    except (OSError, http.FetchError):
        return None
    return None if all(http.public(address) for address in addresses) else REFUSED


def check(body: object, *, resolve: bool = True) -> dict:
    """The body as it is stored (every key set), or ConfigError naming the field. `resolve` also looks the name up, to
    refuse one that points at a private address."""
    if not isinstance(body, dict):
        raise ConfigError("the body is not a JSON object")
    extra = sorted(set(body) - {"name", "url", "secret", "header", "interval", "old_after", "fields"})
    if extra:
        raise ConfigError(f"unknown key {extra[0]!r}")
    name = body.get("name")
    if not isinstance(name, str) or name != name.strip() or not 1 <= len(name) <= 60 \
            or any(ord(char) < 32 for char in name) or not slug(name):
        raise ConfigError("name: 1 to 60 characters with at least one letter, no control character")
    url = body.get("url")
    if not isinstance(url, str) or not url or len(url) > 500 or any(ord(char) < 33 or ord(char) > 126 for char in url):
        raise ConfigError("url: an https address of up to 500 characters, no space")
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 - raises on a bad port
    except ValueError:
        raise ConfigError("url: not a valid address") from None
    if parts.scheme != "https" or not host:
        raise ConfigError("url: https only")
    if parts.username or parts.password:
        raise ConfigError("url: no user or password in the address; the secret goes in a header")
    secret = body.get("secret")
    if secret is not None:
        try:
            config_store.check_name(secret)
        except config_store.ConfigError as error:
            raise ConfigError(f"secret: {error}") from None
        if not secret.startswith(SECRET_PREFIX) or secret == SECRET_PREFIX:
            raise ConfigError(f"secret: a name that starts with {SECRET_PREFIX}, such as {SECRET_PREFIX}POLLEN_KEY; the other secrets belong to Wandbild itself")
    header = body.get("header")
    if header is not None and (not isinstance(header, str) or not HEADER.fullmatch(header)):
        raise ConfigError("header: letters, digits and hyphens, up to 40 characters")
    if header is not None and secret is None:
        raise ConfigError("header: needs a secret")
    interval, old_after = _seconds(body, "interval"), _seconds(body, "old_after")
    if interval is not None and old_after is not None and old_after < interval:
        raise ConfigError("old_after: not less than the interval")
    fields = body.get("fields")
    if not isinstance(fields, list) or not 1 <= len(fields) <= MAX_FIELDS:
        raise ConfigError(f"fields: 1 to {MAX_FIELDS} entries of path and key")
    seen, kept = set(), []
    for number, field in enumerate(fields, start=1):
        if not isinstance(field, dict) or set(field) != {"path", "key"}:
            raise ConfigError(f"fields {number}: path and key")
        path, key = field["path"], field["key"]
        if not isinstance(path, str) or not 1 <= len(path) <= 200 or any(not part for part in path.split(".")) \
                or any(ord(char) < 32 for char in path):
            raise ConfigError(f"fields {number}: path is dotted names and numbers, such as daily.0.max")
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ConfigError(f"fields {number}: key is lower-case letters, digits and underscores, starting with a letter")
        if key in seen:
            raise ConfigError(f"fields {number}: the key {key!r} is used twice")
        seen.add(key)
        kept.append({"path": path, "key": key})
    if why := address_refused(host, resolve=resolve):
        raise ConfigError(f"url: {why} is refused")
    return {"name": name, "url": url, "secret": secret, "header": header, "interval": interval, "old_after": old_after,
            "fields": kept}


def pick(answer: object, path: str):
    """The value at the dotted `path` of an answer: a name for an object, a number for a list position. None for a path
    the answer does not hold, and for a value that is an object or a list."""
    for part in path.split("."):
        if isinstance(answer, dict):
            answer = answer.get(part)
        elif isinstance(answer, list) and part.isascii() and part.isdigit() and int(part) < len(answer):
            answer = answer[int(part)]
        else:
            return None
    if isinstance(answer, str):
        return answer[:500]
    if isinstance(answer, float) and not math.isfinite(answer):  # 1e999 reads as infinity: not a value the API can send
        return None
    return answer if isinstance(answer, (int, float, bool)) or answer is None else None


def values(body: dict, answer: object) -> dict:
    """The plug-in's data: each field's key and the value at its path."""
    return {field["key"]: pick(answer, field["path"]) for field in body["fields"]}


def _no_constant(text: str):
    raise ValueError(f"{text} is not JSON")  # NaN and Infinity are not JSON: the API could not send them on


class _Module:
    """What `Plugin.module` is for a config plug-in: `fetch` and nothing else."""

    def __init__(self, body: dict, plugin_id: str):
        self.body, self.id = body, plugin_id

    def fetch(self, settings: dict, now) -> dict:
        headers = {"Accept": "application/json"}
        secret = settings.get("secret")
        if self.body["secret"]:
            if not secret:
                raise http.NotAllowed(f"{self.id}: the secret {self.body['secret']} is not set")
            header = self.body["header"] or "Authorization"
            headers[header] = f"Bearer {secret}" if header.lower() == "authorization" else secret
        answer = http.request(self.body["url"], label=self.id, timeout=10, headers=headers, keep=False,
                              public_only=True)
        try:
            return values(self.body, json.loads(answer, parse_constant=_no_constant))
        except (ValueError, RecursionError):
            raise http.HTTPFailed(f"{self.id}: the answer is not JSON") from None


def _manifest(plugin_id: str, body: dict) -> manifest.PluginManifest:
    secret = body["secret"]
    settings = [manifest.Setting.model_construct(
        key="secret", label="Secret", help="", type="text", default="", choices=[], secret=True, required=True,
        env=secret, show_if=None)] if secret else []
    host = urllib.parse.urlsplit(body["url"]).hostname or ""
    return manifest.PluginManifest.model_construct(
        name=body["name"], version="0.0.0", wandbild=">=0.1", description="A config plug-in.", author=None,
        settings=settings, id=plugin_id, role=None, sizes=["cell", "wide", "full"], hosts=[host], sample="sample.json",
        interval=body["interval"], timeout=TIMEOUT, reads=[])


class ConfiguredPlugin(Plugin):
    """A plug-in made from a stored body (see the module text)."""

    def __init__(self, plugin_id: str, body: dict):
        self.body = body
        super().__init__(plugin_id, _Module(body, plugin_id), _manifest(plugin_id, body), None)

    @property
    def interval(self) -> timedelta:
        if self.body["interval"]:
            return timedelta(seconds=self.body["interval"])
        return self.old_after / 2

    @property
    def old_after(self) -> timedelta:
        if self.body["old_after"]:
            return timedelta(seconds=self.body["old_after"])
        return timedelta(seconds=2 * self.body["interval"]) if self.body["interval"] else timedelta(seconds=DEFAULT_OLD_AFTER)

    @property
    def on_demand(self) -> bool:
        return not self.body["interval"]

    @property
    def kind(self) -> str:
        return "config"

    def values(self) -> dict[str, str]:
        secret = self.body["secret"]
        return {"secret": config_store.get(secret) or ""} if secret else {}

    def sample(self) -> dict:
        return {field["key"]: None for field in self.body["fields"]}


def load(rows: list[dict] | None = None, taken=()) -> list[ConfiguredPlugin]:
    """Every stored config plug-in. A body that no longer passes the check (it is checked again here, without a name
    lookup) and an id a folder plug-in holds (`taken`) are logged and left out."""
    found = []
    try:
        listed = store.config_plugins() if rows is None else rows
    except sqlite3.Error as error:  # an unreadable store means no config plug-ins, not an app that cannot start
        log.warning("config plug-ins not read: %s", type(error).__name__)
        return []
    for row in listed:
        try:
            if row["id"] in taken:
                raise ConfigError("a plug-in folder has this id")
            found.append(ConfiguredPlugin(row["id"], check(row["body"], resolve=False)))
        except (ConfigError, KeyError, TypeError) as error:
            log.warning("config plug-in %s not loaded: %s", row.get("id"), error)
    return found
