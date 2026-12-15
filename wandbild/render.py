"""The renderer: a screen's HTML to the JPEG the engine uploads (ADR 0007).

Playwright's Chromium opens the screen's `html` file by its file:// URL (a screen with a `template` is
first composed into APP_STATE/pages/ by wandbild.compose), so its stylesheets, fonts and pictures
load from the repo. The page is 1920 x 1080; the device scale is the TV's width / 1920, so a 3840 x 2160 TV gets
a 3840 x 2160 picture. JPEG quality is APP_JPEG_QUALITY (90).

Each render runs in a child process with a hard timeout: a wedged Chromium is killed and never holds the engine
(which renders inside the TV's session), and Playwright's own event loop never meets a TV adapter's. Within one
process a render is kept per input (the HTML bytes, the scale and the quality): the engine renders on every pass,
and the same input gives the same file without starting Chromium again.

`python -m wandbild.render <html> <out.jpg> <scale> <quality>` is the child; it is not meant to be run by hand.
"""
import hashlib
import time
import sqlite3
import re
import logging
import os
import signal
import subprocess
import sys
import threading
from datetime import date, datetime
from pathlib import Path

from . import store, upload

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
WIDTH, HEIGHT = 1920, 1080
QUALITY = 90
TIMEOUT = 60  # seconds per render, Chromium's start included
PAGES = store.PAGES  # the renderer opens nothing else


class RenderError(Exception):
    """The screen could not be rendered; the engine logs it and tries again at the next check."""


def quality() -> int:
    raw = os.environ.get("APP_JPEG_QUALITY") or ""
    try:
        value = int(raw) if raw else QUALITY
    except ValueError:
        value = 0
    if not 1 <= value <= 100:
        log.warning("APP_JPEG_QUALITY=%r is not a number from 1 to 100; using %s", raw, QUALITY)
        return QUALITY
    return value


def scale(resolution: str | None) -> float:
    """The device scale for a TV's resolution, '3840x2160' -> 2.0; a missing or odd value renders at 1920."""
    try:
        width = int(str(resolution).lower().split("x")[0])
    except ValueError:
        return 1.0
    return width / WIDTH if width > 0 else 1.0


KEEP = 24 * 3600  # seconds an older picture of a screen is kept


class Renderer:
    """render(slot, tv) -> the JPEG file of the slot's screen, in APP_STATE/pictures/."""

    def __init__(self, state: Path | None = None, *, root: Path = ROOT, timeout: float = TIMEOUT, composer=None):
        self.state, self.root, self.timeout, self.composer = state, Path(root).resolve(), timeout, composer
        self._done: dict[str, Path] = {}
        self._guard = threading.Lock()

    def __call__(self, slot: dict, tv: dict) -> Path:
        upload.tidy(self.state)  # before the file is chosen: what a hold names is never removed
        if slot.get("upload"):  # a picture sent to the display (#84): already a safe JPEG, Chromium never opens it
            try:
                found = upload.file_for(slot["upload"], self.state)
            except (ValueError, OSError) as error:
                raise RenderError(f"screen {slot.get('screen')!r}: {error}") from None
            return found
        html = slot.get("html")
        pages = (self.state or store.state_dir()) / "pages"
        if slot.get("template"):
            if self.composer is None:
                raise RenderError(f"screen {slot.get('screen')!r} has a template and no composer")
            try:
                html = str(self.composer.template_page(slot["template"], slot.get("blocks"), slot.get("word"),
                                                       str(slot.get("screen")), slot_day(slot), slot.get("card"),
                                                       slot.get("slot"), slot.get("day_type"),
                                                       tv.get("id", slot.get("display_id")), slot.get("period")))
            except (OSError, ValueError, TypeError, KeyError, sqlite3.Error) as error:  # a TemplateError is a ValueError
                raise RenderError(f"screen {slot.get('screen')!r}: template not composed: {error}"[:300]) from None
        if not html:
            raise RenderError(f"screen {slot.get('screen')!r} has no html")
        try:
            source_path = os.path.realpath(os.path.join(self.root, html))
            designs, composed = os.path.realpath(self.root / PAGES) + os.sep, os.path.realpath(pages) + os.sep
        except (OSError, RuntimeError, ValueError, TypeError):
            source_path = designs = composed = ""
        if not source_path or not (source_path.startswith(designs) or source_path.startswith(composed)) \
                or not os.path.isfile(source_path):
            raise RenderError(f"screen {slot.get('screen')!r}: {html} is not a page in {PAGES}/ or the composed pages")
        source = Path(source_path)
        name = "".join(c if c.isalnum() or c == "-" else "_" for c in str(slot.get("screen")))[:40]
        factor, jpeg = scale(tv.get("resolution")), quality()
        key = hashlib.sha256(source.read_bytes() + f"|{factor}|{jpeg}|{self._assets(source)}".encode()
                             ).hexdigest()[:32]
        with self._guard:
            known = self._done.get(key)
            if known and known.is_file():
                return known
            folder = (self.state or store.state_dir()) / "pictures"
            folder.mkdir(parents=True, exist_ok=True)
            base = os.path.realpath(folder)
            folder = Path(base)  # resolved, so _tidy compares the same spelling as `out`
            out_path = os.path.realpath(os.path.join(base, f"{name}-{key}.jpg"))
            if not out_path.startswith(base + os.sep):  # the name keeps letters, digits, "-" and "_" only
                raise RenderError(f"screen {slot.get('screen')!r}: picture would be written outside {folder}")
            out = Path(out_path)
            part = out.with_suffix(".part.jpg")
            command = [sys.executable, "-m", "wandbild.render", str(source), str(part), str(factor), str(jpeg),
                       str(HEIGHT)]
            child_process = subprocess.Popen(command, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                             text=True, start_new_session=True)
            finished = False
            try:
                stdout, stderr = child_process.communicate(timeout=self.timeout)
                finished = True
            except subprocess.TimeoutExpired:
                raise RenderError(f"render of {html} took more than {self.timeout} s") from None
            finally:
                if not finished:  # a timeout, an interrupt or a stop: the whole group goes, Chromium with it
                    stop(child_process)
                    part.unlink(missing_ok=True)
            done = subprocess.CompletedProcess(command, child_process.returncode, stdout, stderr)
            if done.returncode != 0 or not part.is_file():
                part.unlink(missing_ok=True)
                last = (done.stderr.strip().splitlines() or ["no output"])[-1]
                raise RenderError(f"render of {html} failed: {last}"[:300])
            os.chmod(part, 0o600)  # a composed screen shows family data
            part.replace(out)
            log.info("rendered %s: %s bytes", out.name, out.stat().st_size)
            self._done[key] = out
            self._tidy(folder, name, out)
            return out

    @staticmethod
    def _tidy(folder: Path, name: str, keep: Path) -> None:
        """This screen's older pictures go after a day (and a .part left by a killed render): each data change of a
        composed screen is a new picture, and an old one is rendered again when it is needed. A file the bar can still
        show stays (`store.picture_files`: a picture still on a TV, a TV's newest one); the file of a deleted row goes."""
        limit = time.time() - KEEP
        mine = re.compile(re.escape(name) + r"-[0-9a-f]{32}(\.part)?\.jpg")
        try:
            named = store.picture_files()
        except sqlite3.Error as error:
            log.warning("old pictures kept: %s", error)
            return
        for old in folder.glob(f"{name}-*.jpg"):
            try:
                if old != keep and mine.fullmatch(old.name) and str(old) not in named \
                        and old.stat().st_mtime < limit:
                    old.unlink()
            except OSError as error:
                log.warning("old picture %s not removed: %s", old.name, error)


    def _assets(self, source: Path) -> str:
        """Every file under design/ by name, size and time: a changed, added or removed stylesheet, font or
        picture renders again without a restart. About 200 files, a few ms a pass."""
        top = self.root / PAGES
        digest = hashlib.sha256()
        for folder, folders, files in os.walk(top):
            folders.sort()
            for file in sorted(files):
                path = os.path.join(folder, file)
                try:
                    info = os.stat(path)
                except OSError:
                    continue
                digest.update(os.fsencode(path) + f"\0{info.st_size}\0{info.st_mtime_ns}\0".encode())
        return digest.hexdigest()


def slot_day(slot: dict) -> date:
    """The day a slot shows: its start's date, else today."""
    try:
        return datetime.fromisoformat(str(slot.get("start"))).date()
    except ValueError:
        return date.today()


def stop(child_process: subprocess.Popen) -> None:
    """Kill the render child's process group (the child, Playwright's driver, Chromium) and wait up to 5 s for
    the child; what cannot be killed or does not end is logged."""
    try:
        os.killpg(child_process.pid, signal.SIGKILL)
    except ProcessLookupError:  # already gone
        pass
    except OSError as error:
        log.warning("render child %s could not be killed: %s", child_process.pid, error)
    try:
        child_process.communicate(timeout=5)
    except (subprocess.TimeoutExpired, OSError, ValueError) as error:
        log.warning("render child %s did not end: %s", child_process.pid, error)


def chromium() -> str | None:
    """APP_CHROMIUM, a Chromium to use in place of Playwright's own download; unset uses Playwright's."""
    return os.environ.get("APP_CHROMIUM") or None


def child(source: str, out: str, factor: str, jpeg: str, height: str = str(HEIGHT)) -> None:
    os.umask(0o077)  # the picture may show family data: owner-only from its first byte
    from playwright.sync_api import sync_playwright  # only here: the app and the tests run without Playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium())
        try:
            page = browser.new_page(viewport={"width": WIDTH, "height": int(height)}, device_scale_factor=float(factor))
            page.goto(Path(source).resolve().as_uri(), wait_until="load")
            page.evaluate("document.fonts.ready.then(() => true)")
            page.screenshot(path=out, type="jpeg", quality=int(jpeg), full_page=False)
        finally:
            browser.close()


if __name__ == "__main__":
    child(*sys.argv[1:6])
