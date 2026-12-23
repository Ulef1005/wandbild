import ipaddress
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

import pytest

os.environ["APP_STATE"] = tempfile.mkdtemp(prefix="wandbild-tests-")  # before any test imports the app
sys.path.insert(0, str(Path(__file__).parent))


def _only_here(connect):
    """No test reaches the network: not a museum, not a weather service, not a TV at home."""
    def guarded(sock, *given):
        address = given[-1]
        if sock.family != socket.AF_UNIX and address[0] != "localhost" and not ipaddress.ip_address(address[0]).is_loopback:
            raise OSError(f"tests may not connect to {address[0]}")
        return connect(sock, *given)
    return guarded


socket.socket.connect = _only_here(socket.socket.connect)
socket.socket.connect_ex = _only_here(socket.socket.connect_ex)
socket.socket.sendto = _only_here(socket.socket.sendto)


def pytest_configure():
    """Draw with Playwright's own browser, or with the Chrome that is installed, as on GitHub. Without one the tests fail."""
    from playwright.sync_api import sync_playwright
    if not os.environ.get("APP_CHROMIUM"):
        with sync_playwright() as p:
            own = Path(p.chromium.executable_path).exists()
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        if not own and chrome:
            os.environ["APP_CHROMIUM"] = chrome


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    """A test that forgets `home` still never opens the household's data."""
    monkeypatch.setenv("APP_STATE", str(tmp_path))


@pytest.fixture
def home(tmp_path):
    """An empty data folder with a fresh database."""
    from wandbild import db, library
    db.migrate()
    library.seed_tags()
    return tmp_path
