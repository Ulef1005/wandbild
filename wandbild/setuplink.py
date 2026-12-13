"""The one-time setup link (#5): how the first person of an install becomes Admin on a device.

`python -m wandbild.store caller link` prints `<APP_URL>/#setup=<secret>`: valid 15 minutes, works once. The server
keeps only `APP_STATE/setup-<sha256 of the secret>.json` (0600), never the secret. `POST /api/v1/setup-link` claims the
file by renaming it (one winner), makes an Admin caller and returns its token once. The service never mints a link, so
no secret reaches its journal."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import callers, store

VALID_FOR = timedelta(minutes=15)
MAX_SECRET = 256
COMMAND = "python -m wandbild.store caller link"
NAMES_TRIED = 50


class SetupLinkError(Exception):
    """The link cannot be redeemed (unknown, used or expired): one answer for all three, so a guess learns nothing."""


def _file(secret: str) -> Path:
    return store.state_dir() / f"setup-{hashlib.sha256(secret.encode()).hexdigest()}.json"


def mint(name: str = "admin", base: str | None = None) -> str:
    """A new link; older links are removed. Raises ValueError without APP_URL."""
    base = (base if base is not None else os.environ.get("APP_URL", "")).strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("APP_URL is not set to the address of this server (for example https://wandbild.example.com)")
    if not name.strip() or len(name) > 100:
        raise ValueError("the name must be 1 to 100 characters")
    folder = store.state_dir()
    folder.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_urlsafe(32)
    final = _file(secret)
    part = final.with_name(f".{final.name}.part")
    expires = (callers.now() + VALID_FOR).isoformat()
    try:  # all or nothing: the old links go only once the new one is whole
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"name": name.strip(), "expires_at": expires}, handle)
        for old in folder.glob("setup-*.json"):  # not a link being redeemed right now (`.claimed-*`)
            old.unlink(missing_ok=True)
        os.replace(part, final)
    finally:
        part.unlink(missing_ok=True)
    return f"{base}/#setup={secret}"


def redeem(secret: object) -> tuple[str, str, str]:
    """(token, name, role) of a new Admin caller. Raises SetupLinkError for an unknown, used or expired link."""
    if not isinstance(secret, str) or not 20 <= len(secret) <= MAX_SECRET:
        raise SetupLinkError
    try:
        path = _file(secret)
    except ValueError:  # a lone surrogate cannot be hashed: an unknown link like any other
        raise SetupLinkError from None
    claimed = path.with_name(f"{path.name}.claimed-{secrets.token_hex(8)}")
    try:
        os.rename(path, claimed)  # atomic: of two requests only one gets the file
    except OSError:
        raise SetupLinkError from None
    try:
        body = json.loads(claimed.read_text(encoding="utf-8"))
        name, expires = str(body["name"]), datetime.fromisoformat(body["expires_at"])
        expired = callers.now() > expires
    except (OSError, ValueError, KeyError, TypeError):  # damaged, or an expiry without its offset
        claimed.unlink(missing_ok=True)
        raise SetupLinkError from None
    if expired:
        claimed.unlink(missing_ok=True)
        raise SetupLinkError
    try:
        for number in range(1, NAMES_TRIED + 1):
            taken = name if number == 1 else f"{name}-{number}"
            try:
                result = callers.add(taken, "admin"), taken, "admin"
            except ValueError as error:
                if "UNIQUE" not in str(error).upper():
                    raise
                continue
            claimed.unlink(missing_ok=True)
            return result
        claimed.unlink(missing_ok=True)
        raise SetupLinkError  # fifty names taken: the link is spent; mint another with a different --name
    except sqlite3.Error:
        try:  # the store failed before the Admin existed: the link stays good, the answer is a retry
            os.rename(claimed, path)
        except OSError:
            pass
        raise
