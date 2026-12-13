"""Connections the admin app sets up and tests (#7 slice 4): Home Assistant now, an AI provider next.

The address is a plain setting (`HA_URL`), the token a secret (`HA_LONG_LIVED_TOKEN`); both are read through
config_store, so the plug-ins use what is saved here. A test asks Home Assistant for its version and keeps the result
(time, ok, version, or the error kind from plugins.http) for the setup list (#10). The text of an error names a kind,
never the address or the token.
"""
from __future__ import annotations

import json
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import config_store
from .plugins import http

HA_URL, HA_TOKEN = "HA_URL", "HA_LONG_LIVED_TOKEN"
HA_RESULT = "HA_TEST_RESULT"
TIMEOUT = 8


def check_url(value: object) -> str:
    """An http or https address with a host, and nothing that could carry a secret or redirect the check."""
    if not isinstance(value, str) or not value.strip() or len(value) > 300:
        raise config_store.ConfigError("url: 1 to 300 characters")
    try:
        parts = urllib.parse.urlsplit(value.strip())
        host, _port = parts.hostname, parts.port
    except ValueError:
        raise config_store.ConfigError("url: not a valid address") from None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password \
            or parts.query or parts.fragment:
        raise config_store.ConfigError("url: http:// or https:// and a host, with no user, query or fragment")
    return value.strip().rstrip("/")


def save_ha_url(value: object, path: Path | None = None) -> None:
    config_store.put_setting(HA_URL, check_url(value), path)


def last_result(path: Path | None = None) -> dict | None:
    try:
        return json.loads(config_store.get(HA_RESULT, path) or "null")
    except ValueError:
        return None


def status(path: Path | None = None) -> dict:
    return {"url": config_store.get(HA_URL, path), "token": config_store.state(HA_TOKEN, path),
            "last_test": last_result(path)}


def test_ha(path: Path | None = None, now=None) -> dict:
    """Ask Home Assistant for its configuration; store and return `{at, ok, version, error}`."""
    url, token = config_store.get(HA_URL, path), config_store.get(HA_TOKEN, path)
    version, error = None, None
    if not url or not token:
        error = "NotSet"
    else:
        try:
            body = http.request(f"{url.rstrip('/')}/api/config", label="Home Assistant", timeout=TIMEOUT, retries=0,
                                headers={"Authorization": f"Bearer {token}"}, keep=False, limit=200_000)
            found = json.loads(body)
            version = found.get("version") if isinstance(found, dict) else None
            if not isinstance(version, str) or not version:
                error, version = "BadAnswer", None
        except http.FetchError as failure:
            error = type(failure).__name__
        except (ValueError, UnicodeDecodeError):  # not JSON, or larger than the limit
            error = "BadAnswer"
    result = {"at": (now or datetime.now(timezone.utc)).isoformat(), "ok": error is None, "version": version,
              "error": error}
    config_store.put_setting(HA_RESULT, json.dumps(result), path)
    return result
