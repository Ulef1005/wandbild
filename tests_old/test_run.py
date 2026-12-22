"""run.py: a SIGTERM after startup ends in exit 0, a failed start stays non-zero (taken from house-api's test_run.py)."""
import os
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(not hasattr(signal, "SIGTERM"), reason="POSIX signals required")


def free_port():
    try:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]
    except OSError:
        pytest.skip("cannot bind a socket here")


def env(tmp_path, port):
    return dict(os.environ, APP_DB=str(tmp_path / "run.db"), APP_HOST="127.0.0.1", APP_PORT=str(port))


def test_sigterm_exits_zero(tmp_path):
    # conftest blocks connect(), so readiness is uvicorn's own "running" line, not a probe.
    proc = subprocess.Popen([sys.executable, str(ROOT / "run.py")], cwd=ROOT, env=env(tmp_path, free_port()),
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    ready = threading.Event()

    def watch():
        for line in proc.stderr:
            if "Uvicorn running on" in line:
                ready.set()

    threading.Thread(target=watch, daemon=True).start()
    if not ready.wait(15):
        proc.kill()
        pytest.fail("server did not start")
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=15) == 0


def test_startup_failure_is_nonzero(tmp_path):
    with socket.socket() as busy:  # the port is taken, so the server never starts
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        result = subprocess.run([sys.executable, str(ROOT / "run.py")], cwd=ROOT,
                                env=env(tmp_path, busy.getsockname()[1]), capture_output=True, timeout=30)
    assert result.returncode != 0


def test_signal_before_uvicorn_takes_over_asks_the_server_to_exit(monkeypatch):
    # The window between run.py's handler and uvicorn's own: the stop must not be lost.
    import importlib.util

    import uvicorn

    spec = importlib.util.spec_from_file_location("run_under_test", ROOT / "run.py")
    run = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run)
    seen = {}

    def fake_run(self, sockets=None):
        signal.raise_signal(signal.SIGTERM)
        seen["should_exit"] = self.should_exit

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT)}
    try:
        assert run.main() == run.STARTUP_FAILURE  # never started
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)
    assert seen["should_exit"] is True
