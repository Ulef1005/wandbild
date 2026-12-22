"""Install isolation before collection imports any application code."""
import ipaddress
import os
import socket
import tempfile
from pathlib import Path

import pytest

REAL_DATA = (Path.home() / ".local/share").resolve()


def assert_safe(path: str) -> None:
    resolved = Path(path).expanduser().resolve()
    if resolved.is_relative_to(REAL_DATA):
        raise RuntimeError(f"Tests refuse APP_DB or APP_STATE under the real home data directory: {resolved}")


for _name in ("APP_DB", "APP_STATE"):
    if os.environ.get(_name):
        assert_safe(os.environ[_name])
_temp = tempfile.TemporaryDirectory(prefix="wandbild-tests-")
_previous = {name: os.environ.get(name) for name in ("APP_DB", "APP_STATE")}
os.environ["APP_DB"] = str(Path(_temp.name) / "app.db")
os.environ["APP_STATE"] = str(Path(_temp.name) / "state")
assert_safe(os.environ["APP_DB"])
assert_safe(os.environ["APP_STATE"])
_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex


def check_address(sock, address):
    if sock.family == socket.AF_UNIX:
        return
    host = address[0]
    if host == "localhost":
        return
    try:
        if ipaddress.ip_address(host).is_loopback:
            return
    except ValueError:
        pass
    raise RuntimeError(f"Network blocked during tests: {host}")


def blocked_connect(sock, address):
    check_address(sock, address)
    return _original_connect(sock, address)


def blocked_connect_ex(sock, address):
    check_address(sock, address)
    return _original_connect_ex(sock, address)


socket.socket.connect = blocked_connect
socket.socket.connect_ex = blocked_connect_ex


def _plugin_env_names() -> list[str]:
    """Every env name a plug-in folder's settings read (the template's too), so a test never sees the host's value."""
    from pathlib import Path

    from wandbild import manifest, plugins
    names = []
    for path in sorted(Path(plugins.__file__).parent.glob("*/plugin.json")):
        try:
            checked = manifest.plugin(path.parent) if not path.parent.name.startswith("_") else \
                manifest.PluginManifest.model_validate_json(path.read_text(encoding="utf-8"))
        except (manifest.ManifestError, ValueError):
            continue  # the strict test names a broken manifest
        names += [checked.env_name(setting) for setting in checked.settings]
    return names


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    path = tmp_path / "app.db"
    assert_safe(str(path))
    monkeypatch.setenv("APP_DB", str(path))
    assert_safe(str(tmp_path / "state"))
    monkeypatch.setenv("APP_STATE", str(tmp_path / "state"))
    for name in list(os.environ):
        if name.startswith("APP_TOKEN_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("APP_TOKEN_TEST", "test-token")
    monkeypatch.setenv("APP_HOME_ONLY", "0")  # the tests come from a client that is no address
    monkeypatch.delenv("APP_TRUSTED_PROXIES", raising=False)
    for name in ("APP_PLUGINS", *_plugin_env_names()):  # no test starts the runner or reads real data
        monkeypatch.delenv(name, raising=False)
    for name in ("HA_URL", "HA_LONG_LIVED_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "APP_QUIET_HOURS"):  # no test reads HA or sends
        monkeypatch.delenv(name, raising=False)
    return path


def pytest_unconfigure(config):
    socket.socket.connect = _original_connect
    socket.socket.connect_ex = _original_connect_ex
    for name, value in _previous.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    _temp.cleanup()
