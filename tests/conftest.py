import ipaddress
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


def _only_here(connect):
    """No test reaches the network: not a museum, not a weather service, not a TV at home."""
    def guarded(sock, address):
        if sock.family != socket.AF_UNIX and address[0] != "localhost" and not ipaddress.ip_address(address[0]).is_loopback:
            raise OSError(f"tests may not connect to {address[0]}")
        return connect(sock, address)
    return guarded


socket.socket.connect = _only_here(socket.socket.connect)
socket.socket.connect_ex = _only_here(socket.socket.connect_ex)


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
