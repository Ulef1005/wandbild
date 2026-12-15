"""Connections the admin app sets up and tests (#7 slice 4): Home Assistant now, an AI provider next.

The address is a plain setting (`HA_URL`), the token a secret (`HA_LONG_LIVED_TOKEN`); both are read through
config_store, so the plug-ins use what is saved here. A test asks Home Assistant for its version and keeps the result
(time, ok, version, or the error kind from plugins.http) for the setup list (#10). The text of an error names a kind,
never the address or the token.
"""
from __future__ import annotations

import json
import math
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

from . import ai, config_store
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
            or parts.query or parts.fragment or "?" in value or "#" in value or any(char.isspace() for char in value.strip()) \
            or _port == 0:
        raise config_store.ConfigError("url: http:// or https:// and a host, with no user, query or fragment")
    return value.strip().rstrip("/")


def save_ha_url(value: object, path: Path | None = None) -> None:
    """Save the address; a test result belongs to the address it asked, so a new address clears it."""
    address = check_url(value)
    if address != config_store.get(HA_URL, path):
        config_store.delete_setting(HA_RESULT, path)
    config_store.put_setting(HA_URL, address, path)


def _kind(failure: Exception) -> str:
    name = type(failure).__name__
    return name if name in http.KINDS else "HTTPFailed"


def last_result(path: Path | None = None) -> dict | None:
    try:
        return json.loads(config_store.get(HA_RESULT, path) or "null")
    except ValueError:
        return None


def status(path: Path | None = None) -> dict:
    return {"url": config_store.get(HA_URL, path), "token": _state(HA_TOKEN, path), "last_test": last_result(path)}


def _state(name: str, path: Path | None) -> str:
    """The secret's state; `unreadable` when a saved value cannot be read, so a save that worked still answers 200."""
    try:
        return config_store.state(name, path)
    except config_store.Undecryptable:
        return "unreadable"


def test_ha(path: Path | None = None, now=None) -> dict:
    """Ask Home Assistant for its configuration; store and return `{at, ok, version, error}`."""
    config_store.state(HA_TOKEN, path)  # raises Unreadable (a 503) when a saved value cannot be read: no result is stored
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
            if not isinstance(version, str) or not 0 < len(version) <= 100 or not version.isprintable():
                error, version = "BadAnswer", None  # the answer is the remote's text: it is shown, so it is bounded
        except http.FetchError as failure:
            error = _kind(failure)
        except config_store.ConfigError:
            raise
        except ValueError:  # not JSON, not text, or larger than the limit
            error = "BadAnswer"
    result = {"at": (now or datetime.now(timezone.utc)).isoformat(), "ok": error is None, "version": version,
              "error": error}
    config_store.put_setting(HA_RESULT, json.dumps(result), path)
    return result


# --- the AI connection for tagging (#7 slice 5) --------------------------------------------------------------

AI_PROVIDER, AI_MODEL, AI_BASE_URL, AI_KEY, AI_RESULT = "AI_PROVIDER", "AI_MODEL", "AI_BASE_URL", "AI_API_KEY", "AI_TEST_RESULT"
PROVIDERS = {"anthropic": "https://api.anthropic.com", "openrouter": "https://openrouter.ai/api", "on-device": None}
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}")


def save_ai(provider: object, model: object, base_url: object, path: Path | None = None) -> None:
    """Provider, model and an optional address (a stub, or the on-device server; required for on-device)."""
    if provider not in PROVIDERS:
        raise config_store.ConfigError(f"provider is one of {', '.join(PROVIDERS)}")
    if not isinstance(model, str) or not MODEL.fullmatch(model):
        raise config_store.ConfigError("model: 1 to 100 letters, digits and . _ : / @ -")
    address = check_url(base_url) if base_url else None
    if provider == "on-device" and not address:
        raise config_store.ConfigError("on-device needs the address of the local server")
    wanted = {AI_PROVIDER: provider, AI_MODEL: model, **({AI_BASE_URL: address} if address else {})}
    changed = any(config_store.get(key, path) != value for key, value in wanted.items()) \
        or (not address and config_store.get(AI_BASE_URL, path) is not None)
    # one transaction: the provider, model and address never mix old and new; a result belongs to what it tested
    config_store.apply_settings(wanted, ((AI_RESULT,) if changed else ()) + (() if address else (AI_BASE_URL,)), path)


LIMITS = {"cap_eur": config_store.AI_CAP, "price_in_eur": config_store.AI_PRICE_IN, "price_out_eur": config_store.AI_PRICE_OUT}
MODE = "retag_mode"  # not a number: `add` or `replace` (#472), saved with the limits


def save_limits(values: dict, path: Path | None = None) -> None:
    """The monthly cap and the two prices (EUR per million tokens), in one transaction. A name in `values` with `None`
    is cleared: the cap goes back to its default, a price to unset. Names not in `values` stay."""
    wanted, clear = {}, []
    for name, value in values.items():
        key = config_store.RETAG_MODE if name == MODE else LIMITS[name]
        if value is None:
            clear.append(key)
        elif name == MODE:
            wanted[key] = value if value in ("add", "replace") else ""  # an unknown mode is refused by the settings check
        else:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise config_store.ConfigError(f"{name} is a number")
            wanted[key] = repr(float(value))
    config_store.apply_settings(wanted, tuple(clear), path)


def _number(text: str | None) -> float | None:
    try:
        found = float(text) if text is not None else None
    except ValueError:
        return None
    return found if found is not None and math.isfinite(found) and 0 <= found <= 100000 else None


def ai_status(path: Path | None = None, pictures: int | None = None) -> dict:
    try:
        last = json.loads(config_store.get(AI_RESULT, path) or "null")
    except ValueError:
        last = None
    provider = config_store.get(AI_PROVIDER, path)
    cost = {"eur": 0.0, "basis": "on-device", "calls": 0} if provider == "on-device" else ai.per_picture(path)
    per = None if provider in (None, "on-device") else cost["eur"]
    return {"provider": provider, "model": config_store.get(AI_MODEL, path),
            "base_url": config_store.get(AI_BASE_URL, path), "key": _state(AI_KEY, path),
            "last_test": last, "cost_per_picture": cost,
            "estimate_per_picture_eur": per,
            "estimate_eur": None if per is None or pictures is None else round(per * pictures, 4),  # count x per-picture, before an import starts
            "spent": ai.spent_this_month(path),
            "retag_mode": "replace" if config_store.get(config_store.RETAG_MODE, path) == "replace" else "add",
            "limits": {"cap_eur": ai.cap(path), **{name: _number(config_store.get(key, path)) for name, key in LIMITS.items()
                                                   if name != "cap_eur"}}}


def test_ai(path: Path | None = None, now=None) -> dict:
    """List the provider's models with the saved key; store and return `{at, ok, model_listed, error}`.
    `model_listed` is whether the chosen model is in the answer (null when the answer has no list)."""
    provider, model = config_store.get(AI_PROVIDER, path), config_store.get(AI_MODEL, path)
    if provider != "on-device":
        config_store.state(AI_KEY, path)  # Unreadable (a 503) before anything is stored; on-device never reads the key
    base = config_store.get(AI_BASE_URL, path) or PROVIDERS.get(provider or "")
    key = config_store.get(AI_KEY, path) if provider != "on-device" else None  # a hosted key never goes to a local address
    listed, error = None, None
    if not provider or not model or not base or (provider != "on-device" and not key):
        error = "NotSet"
    else:
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"} if provider == "anthropic" \
            else {"Authorization": f"Bearer {key}"} if key else {}
        path_ = "/v1/models?limit=1000" if provider == "anthropic" else "/v1/models"
        try:
            found = json.loads(http.request(f"{base.rstrip('/')}{path_}", label="AI provider", timeout=TIMEOUT,
                                            retries=0, headers=headers, keep=False, limit=2_000_000))
            items = found.get("data") if isinstance(found, dict) else None
            if isinstance(items, list):
                listed = any(isinstance(item, dict) and item.get("id") == model for item in items)
        except http.FetchError as failure:
            error = _kind(failure)
        except config_store.ConfigError:
            raise
        except ValueError:
            error = "BadAnswer"
    result = {"at": (now or datetime.now(timezone.utc)).isoformat(), "ok": error is None, "model_listed": listed,
              "error": error}
    config_store.put_setting(AI_RESULT, json.dumps(result), path)
    return result
