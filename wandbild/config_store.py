"""One place that answers "what is the value of this setting or secret" (#7, ADR 0011, decision D2).

`get(name)` reads the `settings` table, then the `secrets` table (encrypted), then the environment, so a value the admin
app saved wins over the env and a host that only has an env keeps working. Secrets are encrypted with a key file in the
state folder (`secrets.key`, mode 0600, made on the first write). That protects a copy of the database that left the
machine; it does not protect a backup that holds the key file too. A value is never returned by any API route: only
`state(name)` is, which says Set, Missing, or Set by pairing.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import playlist, refresh, store

log = logging.getLogger(__name__)

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
MAX_VALUE = 4096
KEY_FILE = "secrets.key"


class Unreadable(sqlite3.Error):
    """The store exists but cannot be read now (locked, damaged). The resolver then answers nothing, never a stale
    environment value that the saved one was meant to replace."""


class Undecryptable(Unreadable):
    """A saved secret exists but the key file cannot open it (lost or changed)."""


class ConfigError(ValueError):
    """A name or value that cannot be kept."""


class Unavailable(ConfigError):
    """Nothing is wrong with the value: the store or the key file cannot be used now (a 503, not a 422)."""


def check_name(name: object) -> str:
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ConfigError("name: letters, digits and _, starting with a letter, up to 64 characters")
    return name


def check_value(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_VALUE \
            or any(ord(char) < 32 or 0x7F <= ord(char) <= 0x9F for char in value):
        raise ConfigError(f"value: 1 to {MAX_VALUE} characters, no control characters")
    if value != value.strip():
        raise ConfigError("value: no space or line break at the start or the end")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ConfigError("value is not valid text") from None
    return value


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def key_path() -> Path:
    return store.state_dir() / KEY_FILE


def _make_key(path: Path) -> None:
    """Write the key to a private part file, then link it into place: the key file is never seen half written, and a
    process that loses the race keeps the winner's key (os.link fails when the file exists)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        for stale in path.parent.glob(f"{path.name}.*.part"):  # left by a killed run
            if time.time() - stale.stat().st_mtime > 3600:
                stale.unlink()
    except OSError:
        pass
    part = path.with_name(f"{path.name}.{secrets.token_hex(8)}.part")  # this call's own name: never another's
    made = False
    try:
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        made = True
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(Fernet.generate_key())
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(part, path)
        except FileExistsError:
            pass
        try:
            directory = os.open(path.parent, os.O_RDONLY)  # the new name must survive a power cut with the rows
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            pass  # a volume that refuses a directory sync: the key is in place all the same
    except OSError as error:
        raise Unavailable(f"the key file cannot be made: {type(error).__name__}") from None
    finally:
        if made:
            try:
                part.unlink(missing_ok=True)
            except OSError:
                pass


def _fernet(create: bool) -> Fernet | None:
    """The cipher for the key file; with `create`, the file is made (0600, never overwritten) when it is missing."""
    path = key_path()
    if create and not path.exists():
        _make_key(path)
    try:
        return Fernet(path.read_bytes().strip())
    except (OSError, ValueError):
        return None


def _rows(sql: str, args: tuple, path: Path | None) -> list[tuple]:
    """Rows from the store, or none when it is not there yet (a host that has only its environment)."""
    database = path or store.database_path()
    if not database.exists():
        return []
    try:
        with closing(store.connect(database)) as connection:
            return connection.execute(sql, args).fetchall()
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            return []  # not migrated yet: a host that has only its environment
        raise Unreadable from None
    except sqlite3.Error:
        raise Unreadable from None


def _secret(name: str, path: Path | None) -> str | None:
    rows = _rows("SELECT value FROM secrets WHERE name=?", (name,), path)
    if not rows:
        return None
    cipher = _fernet(create=False)
    try:
        if cipher:
            return cipher.decrypt(rows[0][0]).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError):
        pass
    log.warning("a saved secret cannot be decrypted (key file lost or changed): answered as not set")
    raise Undecryptable("undecryptable")


def get(name: str, path: Path | None = None) -> str | None:
    """The value of `name`: settings, then secrets, then the environment; None (never "") when none has one."""
    try:
        rows = _rows("SELECT value FROM settings WHERE key=?", (name,), path)
        if rows and rows[0][0]:
            return rows[0][0]
        return _secret(name, path) or os.environ.get(name) or None
    except Unreadable:
        log.warning("config store not readable: a value is answered as not set")
        return None


def setting(name: str, path: Path | None = None) -> str | None:
    """The plain setting `name` only, never a secret or the environment; None when none is saved. Raises Unreadable."""
    rows = _rows("SELECT value FROM settings WHERE key=?", (name,), path)
    return rows[0][0] or None if rows else None


def state(name: str, path: Path | None = None) -> str:
    """`set` (a value from anywhere), `pairing` (a secret a pairing made) or `missing`. Never the value."""
    """Raises Unreadable (a sqlite3.Error) when the store or a saved secret cannot be read, so a route says 503 and
    never shows a damaged store as nothing set."""
    rows = _rows("SELECT source FROM secrets WHERE name=?", (name,), path)
    if rows:
        _secret(name, path)
        return "pairing" if rows[0][0] == "pairing" else "set"
    return "set" if get(name, path) else "missing"


def put_secret(name: str, value: str, source: str = "set", path: Path | None = None) -> None:
    name, value = check_name(name), check_value(value)
    if source not in ("set", "pairing"):
        raise ConfigError("source is set or pairing")
    _needs_store(path)
    cipher = _fernet(create=True)
    if cipher is None:
        raise Unavailable("the key file cannot be read")
    with closing(store.connect(path)) as connection, connection:
        if connection.execute("SELECT 1 FROM settings WHERE key=?", (name,)).fetchone():
            raise ConfigError("this name is saved as a plain setting: remove that first")
        connection.execute("INSERT INTO secrets(name, value, source, updated_at) VALUES (?,?,?,?) "
                           "ON CONFLICT(name) DO UPDATE SET value=excluded.value, source=excluded.source, "
                           "updated_at=excluded.updated_at",
                           (name, cipher.encrypt(value.encode("utf-8")), source, _now()))


def _needs_store(path: Path | None) -> None:
    if not (path or store.database_path()).exists():
        raise Unavailable("the store is not set up")


def delete_secret(name: str, path: Path | None = None) -> bool:
    _needs_store(path)
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("DELETE FROM secrets WHERE name=?", (check_name(name),)).rowcount > 0


AI_CAP = "AI_CAP_EUR"  # the monthly cap for the outside tagging calls, in EUR (#18)
AI_PRICE_IN, AI_PRICE_OUT = "AI_PRICE_IN_EUR", "AI_PRICE_OUT_EUR"  # EUR per million tokens: what a provider that reports no cost is billed at (#18)
RETAG_MODE = "RETAG_MODE"  # what a re-tag does with the AI's earlier tags: "add" (only add, the default) or "replace" (#472)
RETAG_LAST = "RETAG_LAST"  # {"tag_id": n, "at": time}: the newest tag a finished re-tag covered, so the next run starts after it (#472)
QUIET_HOURS = "APP_QUIET_HOURS"  # the house's quiet-hours window, HH:MM-HH:MM (#83)


def _check_setting(key: str, value: str) -> None:
    """A setting with a shape is refused in that shape, whoever writes it (#83: the quiet-hours window)."""
    if key == AI_CAP:
        try:
            ok = 0 <= float(value) <= 10000
        except ValueError:
            ok = False
        if not ok:
            raise ConfigError("the monthly cap is an amount in EUR from 0 to 10000")
    if key in (AI_PRICE_IN, AI_PRICE_OUT):
        try:
            ok = 0 <= float(value) <= 100000
        except ValueError:
            ok = False
        if not ok:
            raise ConfigError("a price is an amount in EUR per million tokens from 0 to 100000")
    if key == RETAG_MODE and value not in ("add", "replace"):
        raise ConfigError("re-tagging: add or replace")
    if key == refresh.SETTING:
        if value not in [str(hours) for hours in refresh.HOURS]:
            raise ConfigError("refresh: 1, 3, 6 or 24 hours")
    if key == QUIET_HOURS:
        try:
            playlist.parse_window(value)
        except ValueError as error:
            raise ConfigError(str(error)) from None


def put_setting(key: str, value: str, path: Path | None = None) -> None:
    key, value = check_name(key), check_value(value)
    _check_setting(key, value)
    _needs_store(path)
    with closing(store.connect(path)) as connection, connection:
        if connection.execute("SELECT 1 FROM secrets WHERE name=?", (key,)).fetchone():
            raise ConfigError("this name holds a secret: it is never saved as a plain setting")
        connection.execute("INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                           (key, value, _now()))


def apply_settings(values: dict, remove: tuple = (), path: Path | None = None) -> None:
    """Several plain settings in one transaction: all of them change, or none."""
    checked = {check_name(key): check_value(value) for key, value in values.items()}
    for key, value in checked.items():
        _check_setting(key, value)
    names = [check_name(key) for key in remove]
    _needs_store(path)
    with closing(store.connect(path)) as connection, connection:
        for key in checked:
            if connection.execute("SELECT 1 FROM secrets WHERE name=?", (key,)).fetchone():
                raise ConfigError("this name holds a secret: it is never saved as a plain setting")
        for key, value in checked.items():
            connection.execute("INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
                               "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                               (key, value, _now()))
        for key in names:
            connection.execute("DELETE FROM settings WHERE key=?", (key,))


def delete_setting(key: str, path: Path | None = None) -> bool:
    _needs_store(path)
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("DELETE FROM settings WHERE key=?", (check_name(key),)).rowcount > 0


FIXED = {"TELEGRAM_BOT_TOKEN": "notice", "TELEGRAM_CHAT_ID": "notice", "AI_API_KEY": "tagging"}


def known(plugins: dict) -> dict[str, list[str]]:
    """The secret names the app knows and who reads each: the plug-ins' `secret` settings, the calendars of the plan
    (their link, user and password names), and the Telegram notice. `plugins` maps a plug-in name to its Plugin."""
    names: dict[str, list[str]] = {name: [user] for name, user in FIXED.items()}
    for plugin in plugins.values():
        for setting in plugin.manifest.settings:
            if setting.secret:
                names.setdefault(plugin.manifest.env_name(setting), []).append(plugin.name)
    calendars = plugins.get("calendars")
    if calendars is not None:
        try:
            sources = calendars.module.config()[0]
        except Exception as error:  # noqa: BLE001 - a bad plan hides the calendar names, not the others
            log.warning("calendar secret names not read: %s", type(error).__name__)
            sources = ()
        for source in sources:
            for key in ("url_env", "user_env", "password_env"):
                if key in source:
                    names.setdefault(source[key], []).append("calendars")
    return {name: sorted(set(users)) for name, users in names.items()}


def _cannot_run(plugin) -> bool:
    try:
        return plugin is None or not plugin.configured()
    except Exception as error:  # noqa: BLE001 - one broken plug-in does not hide the others
        log.warning("configured() failed: %s", type(error).__name__)
        return True


def entry(name: str, plugins: dict, path: Path | None = None, names: dict | None = None) -> dict:
    """One name for the API: its state and who uses it; `stopped` while it is missing and the user cannot run."""
    current = state(name, path)
    users = []
    for user in (names if names is not None else known(plugins)).get(name, []):
        plugin = plugins.get(user)
        stopped = current == "missing" and _cannot_run(plugin)
        users.append({"plugin": user, "stopped": stopped})
    return {"name": name, "state": current, "used_by": users}


PLUGIN_PREFIX = "PLUGIN_"  # the names a config plug-in may use for its secret (plugins/configured.py SECRET_PREFIX); a person can add one no manifest declares


def is_plugin_name(name: object) -> bool:
    return isinstance(name, str) and name.startswith(PLUGIN_PREFIX) and len(name) > len(PLUGIN_PREFIX) and NAME.fullmatch(name) is not None


def listing(plugins: dict, path: Path | None = None) -> list[dict]:
    names = known(plugins)
    if (path or store.database_path()).exists():  # every stored PLUGIN_ name too, used or not ("Not used yet")
        try:
            with closing(store.connect(path)) as connection:
                for (name,) in connection.execute("SELECT name FROM secrets"):
                    if is_plugin_name(name):
                        names.setdefault(name, [])
        except sqlite3.OperationalError as error:
            if "no such table" not in str(error):  # a store without the secrets table has none
                raise
    return [entry(name, plugins, path, names) for name in sorted(names)]
