"""Try out a fresh Wandbild from outside, as the image workflows do: python scripts/smoke.py http://127.0.0.1:9100

It sets a password, adds a web screen, and waits until the app has drawn a whole picture for it. `--again` checks
after a restart that the password, the screen and the picture are still there. It changes the Wandbild it is given,
so it refuses one that is already set up.
"""
from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PASSWORD = "only-for-this-test"
WAIT = 120  # seconds for the start, and again for the first picture


class Browser:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())).open

    def raw(self, path: str, body: dict | None = None) -> bytes:
        request = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "X-Wandbild": "1"})
        with self.open(request, timeout=30) as answer:
            return answer.read()

    def json(self, path: str, body: dict | None = None):
        return json.loads(self.raw(path, body))


def until(what: str, ask):
    end = time.monotonic() + WAIT
    while time.monotonic() < end:
        try:
            if found := ask():
                return found
        except (urllib.error.URLError, ConnectionError, TimeoutError):  # not up yet
            pass
        time.sleep(1)
    sys.exit(f"smoke: {what} did not happen within {WAIT} s")


def size(jpeg: bytes) -> tuple[int, int]:
    """Width and height from the frame header of a JPEG."""
    at = 2
    while jpeg[at] == 0xFF:
        mark, length = jpeg[at + 1], int.from_bytes(jpeg[at + 2:at + 4], "big")
        if 0xC0 <= mark <= 0xCF and mark not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(jpeg[at + 7:at + 9], "big"), int.from_bytes(jpeg[at + 5:at + 7], "big")
        at += 2 + length
    sys.exit("smoke: the picture is not a JPEG")


def main(base: str, again: bool) -> None:
    browser = Browser(base)
    state = until("the start", lambda: browser.json("/api/v1/state"))
    if state["set_up"] is not again:
        sys.exit(f"smoke: set up is {state['set_up']}, expected {again}")
    if again:
        browser.json("/api/v1/session", {"password": PASSWORD})
    else:
        browser.json("/api/v1/setup", {"password": PASSWORD, "language": "en"})
        browser.json("/api/v1/displays", {"kind": "web-screen", "name": "Smoke test", "settings": {}})
    shown = browser.json("/api/v1/displays")["displays"]
    if [display["name"] for display in shown] != ["Smoke test"]:
        sys.exit("smoke: the display is not there")
    screen = shown[0]["screen"]
    state_dir = Path.home() / ".cache" / "wandbild-smoke"
    state_file = state_dir / f"{hashlib.sha256(browser.base.encode()).hexdigest()[:12]}.json"
    saved = None
    chosen = None
    if not again:  # a night in the plan would show nothing, so a picture is chosen by hand
        number = shown[0]["id"]
        chosen = browser.json("/api/v1/pictures")["pictures"][0]["id"]
        browser.json(f"/api/v1/displays/{number}/hold", {"picture": chosen})
    else:
        try:
            saved = json.loads(state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            sys.exit(f"smoke: missing state file {state_file}")
        except OSError as error:
            sys.exit(f"smoke: cannot read state file {state_file}: {error}")
        except ValueError as error:
            sys.exit(f"smoke: invalid state file {state_file}: {error}")
        if not isinstance(saved, dict) or not {"picture", "drawn"} <= saved.keys():
            sys.exit(f"smoke: state file {state_file} is missing 'picture' or 'drawn'")
        if saved["picture"] not in {entry["id"] for entry in browser.json("/api/v1/pictures")["pictures"]}:
            sys.exit(f"smoke: the chosen picture {saved['picture']} is gone")
    drawn = until("a drawn picture", lambda: browser.json(f"{screen}/now").get("picture"))
    if again and saved and drawn != saved["drawn"]:
        sys.exit(f"smoke: after a restart the picture changed from {saved['drawn']} to {drawn}")
    picture = browser.raw(f"{screen}/{drawn}.jpg")
    if len(picture) < 200_000:  # one plain colour is far smaller than a painting
        sys.exit(f"smoke: the picture has only {len(picture)} bytes")
    found = size(picture)
    if found != (3840, 2160):
        sys.exit(f"smoke: the picture is {found}, expected 3840 x 2160")
    if not again:
        state_dir.mkdir(parents=True, exist_ok=True)
        state_dir.chmod(0o700)
        fd, tmp_name = tempfile.mkstemp(dir=state_dir, prefix=".state-", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                tmp_path.chmod(0o600)
                handle.write(json.dumps({"picture": chosen, "drawn": drawn}).encode("utf-8"))
            os.replace(tmp_path, state_file)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
    print(f"smoke: {'after a restart ' if again else ''}a picture of {found[0]} x {found[1]} hangs")


if __name__ == "__main__":
    main(sys.argv[1], "--again" in sys.argv[2:])
