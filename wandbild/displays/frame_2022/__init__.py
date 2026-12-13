"""The display adapter for the 2022 Samsung Frame, on samsungframetv 4.2.0 (ADR 0007, ADR 0013).

Its manifest is display.json beside this file; `wandbild.tv_frame` is an older name for this module, kept so that
`python -m wandbild.tv_frame pair` still works.

One session is one event loop and one art-channel connection, opened when the session starts and closed when it
ends. Every library call has a timeout, and every failure becomes a TvError; a read never fails, it is UNKNOWN.

- The state comes from the library's `get_power_state` with IP control, the only source that tells standby from
  Art Mode on art API 6.0: standby is OFF, `art` is ART with the shown picture's id, `tv` is normal TV. `off`
  (the TV does not answer on the network) and `on` (Art Mode unknown) are UNKNOWN.
- The screen goes on and off over IP control (`power_on`, `power_off`). Art Mode is never switched over IP control.
- Without both pairing tokens (`tv-<id>.token`, `tv-<id>.ip.token` in APP_STATE) the adapter never connects: a
  connection without a token makes the TV ask for pairing on its screen. Every read is UNKNOWN until it is paired.
- Only our own uploads ("MY_F" ids) are ever deleted (ADR 0001); any other id is refused here as well.

These calls are checked live on a real TV by hand; only pairing is recorded so far (docs/runbook.md). Pairing is `python -m wandbild.tv_frame pair <tv name>`: a
person at the TV, which shows normal TV, presses Allow twice. The tokens are written 0600 and never printed.
"""
import argparse
import asyncio
import fcntl
import logging
import os
import sqlite3
import sys
from pathlib import Path

from wandbild import store
from wandbild.tv import Reading, Tv, TvError, TvState

log = logging.getLogger(__name__)
_unpaired: set[str] = set()  # addresses already warned about, so an unpaired TV is not logged every minute

PORT = 8002
NAME = "Wandbild"
TIMEOUT = 15  # seconds for a read, a select, a delete or a power call
UPLOAD_TIMEOUT = 90  # seconds for an upload of a 4K JPEG
OWN = "MY_F"  # the art store's prefix of pictures uploaded over the art channel
STATES = {"standby": TvState.OFF, "art": TvState.ART, "tv": TvState.TV}


class FrameAdapter2022(Tv):
    def __init__(self, tv: dict, state: Path | None = None, *, timeout: float = TIMEOUT,
                 upload_timeout: float = UPLOAD_TIMEOUT):
        super().__init__(tv["address"])
        folder = state or store.state_dir()
        self.token, self.ip_token = folder / f"tv-{tv['id']}.token", folder / f"tv-{tv['id']}.ip.token"
        self.timeout, self.upload_timeout = timeout, upload_timeout
        self._loop: asyncio.AbstractEventLoop | None = None
        self._art = self._ip = None

    def paired(self) -> bool:
        return _has_token(self.token) and _has_token(self.ip_token)

    def _open(self) -> None:
        if self._loop is not None:  # a nested session on this adapter uses the open one
            return
        self._loop = asyncio.new_event_loop()
        if not self.paired():
            if self.address not in _unpaired:
                _unpaired.add(self.address)
                log.warning("TV %s is not paired (no token files): reads are unknown, nothing is sent", self.address)
            return
        _unpaired.discard(self.address)

        async def connect():
            from samsungframetv.async_art import SamsungTVAsyncArt  # only here: the tests run without it
            from samsungframetv.ipcontrol import SamsungTVAsyncIPControl
            art = SamsungTVAsyncArt(self.address, port=PORT, token_file=str(self.token), name=NAME,
                                    timeout=self.timeout)
            return art, SamsungTVAsyncIPControl(self.address, token_file=str(self.ip_token))
        try:
            self._art, self._ip = self._run(connect(), self.timeout)
        except BaseException:
            self._loop.close()
            self._loop = None
            raise

    def _close(self) -> None:
        loop, art = self._loop, self._art
        self._loop, self._art, self._ip = None, None, None
        if loop is None:
            return
        try:
            if art is not None:
                loop.run_until_complete(asyncio.wait_for(art.close(), self.timeout))
        except Exception as error:  # noqa: BLE001 - a library or socket error on close
            raise TvError(f"close: {type(error).__name__}: {error}") from error
        finally:
            try:  # IP control runs its calls in the loop's thread pool; end it with the session
                loop.run_until_complete(loop.shutdown_default_executor(timeout=self.timeout))
            finally:
                loop.close()

    def _run(self, coro, timeout: float):
        if self._loop is None:
            coro.close()
            raise TvError("no session loop")
        try:
            return self._loop.run_until_complete(asyncio.wait_for(coro, timeout))
        except TvError:
            raise
        except asyncio.TimeoutError:
            raise TvError(f"no answer within {timeout} s") from None
        except Exception as error:  # noqa: BLE001 - any library, socket or protocol error
            raise TvError(f"{type(error).__name__}: {error}") from error

    def _connected(self):
        if self._art is None or self._ip is None:
            raise TvError(f"TV {self.address} is not paired")
        return self._art, self._ip

    def _read(self) -> Reading:
        if self._art is None or self._ip is None:
            return Reading(TvState.UNKNOWN)
        try:
            power = self._run(self._art.get_power_state(self._ip), self.timeout)
            state = STATES.get(power, TvState.UNKNOWN) if isinstance(power, str) else TvState.UNKNOWN
            if state is not TvState.ART:
                return Reading(state)
            current = self._run(self._art.get_current(), self.timeout)
            content_id = current.get("content_id") if isinstance(current, dict) else None
            return Reading(state, str(content_id) if content_id else None)
        except TvError as error:
            log.info("TV %s: read failed, unknown: %s", self.address, error)
            return Reading(TvState.UNKNOWN)

    def _upload(self, data: bytes) -> str | None:
        art, _ = self._connected()
        log.info("TV %s: uploading %s bytes", self.address, len(data))
        content_id = self._run(art.upload(data, matte="none", portrait_matte="none", file_type="jpg",
                                          timeout=self.upload_timeout), self.upload_timeout + self.timeout)
        return content_id or None

    def _select(self, content_id: str) -> None:
        art, _ = self._connected()
        self._run(art.select_image(content_id, show=True), self.timeout)

    def _delete(self, content_id: str) -> None:
        if not str(content_id).startswith(OWN):
            raise TvError(f"refused: {content_id} is not one of our uploads")
        art, _ = self._connected()
        self._run(art.delete(content_id), self.timeout)

    def _screen_on(self) -> None:
        _, ip = self._connected()
        self._run(ip.async_call("power_on"), self.timeout)

    def _screen_off(self) -> None:
        _, ip = self._connected()
        self._run(ip.async_call("power_off"), self.timeout)


Adapter = FrameAdapter2022  # what wandbild.displays builds for a TV whose row names this display (ADR 0013)


PAIR_WAIT = 120  # seconds for a person to press Allow on the art channel's prompt


def _has_token(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:  # removed between the two calls, or unreadable
        return False


class _NoAllow(Exception):
    """Our own wait for the Allow ran out (not a socket timeout of the library)."""


def _step(coro_factory, part: Path, timeout: float, close_timeout: float) -> None:
    """One pairing step on its own loop; the loop's thread pool (IP control's calls) is ended within close_timeout."""
    loop = asyncio.new_event_loop()

    async def bounded():
        task = asyncio.ensure_future(coro_factory(part))
        try:
            done, _ = await asyncio.wait({task}, timeout=timeout)
        except asyncio.CancelledError:  # Ctrl-C: cancel the step itself, so its own cleanup runs
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise
        if not done:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)  # its finally (the art channel's close) runs
            raise _NoAllow
        task.result()

    main = loop.create_task(bounded())
    try:
        loop.run_until_complete(main)
    except BaseException:
        if not main.done():  # Ctrl-C while waiting: cancel the step so its own cleanup runs
            main.cancel()
            loop.run_until_complete(asyncio.gather(main, return_exceptions=True))
        raise
    finally:
        try:
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.run_until_complete(loop.shutdown_default_executor(timeout=close_timeout))
        finally:
            loop.close()


def pair(tv: dict, state: Path | None = None, *, wait: float = PAIR_WAIT, timeout: float = TIMEOUT,
         on_step=None) -> None:
    """Pair IP control, then the art channel; each shows an Allow prompt on the TV. Raises TvError on failure; a
    token file exists only once its pairing succeeded, so a failed or interrupted run leaves the TV unpaired, never
    half-written (a killed process may leave a 0600 part file, which the next run removes). A step with a non-empty token file is skipped; an empty one is paired again. `on_step(n)` is told 1 when the IP control step begins, 2 for the art channel and 3 when both are paired."""
    if tv.get("adapter") != "frame-2022":
        raise TvError(f"TV {tv.get('name')}: pairing knows only frame-2022, not {tv.get('adapter')!r}")
    adapter = FrameAdapter2022(tv, state, timeout=timeout)
    folder = adapter.token.parent
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = os.open(folder / f".tv-{tv['id']}.pairing", os.O_WRONLY | os.O_CREAT, 0o600)
    except OSError as error:
        raise TvError(f"cannot write to {folder}: {type(error).__name__}") from None
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise TvError("another pairing of this TV is running") from None
        except OSError as error:
            raise TvError(f"cannot lock {folder}: {type(error).__name__}") from None

        async def ip_control(part: Path):
            from samsungframetv.ipcontrol import SamsungTVAsyncIPControl
            await SamsungTVAsyncIPControl(adapter.address, token_file=str(part)).async_pair()

        async def art_channel(part: Path):
            from samsungframetv.async_art import SamsungTVAsyncArt
            art = SamsungTVAsyncArt(adapter.address, port=PORT, token_file=str(part), name=NAME,
                                    timeout=adapter.timeout)
            try:
                await art.pair(timeout=wait)
            finally:
                await asyncio.wait_for(art.close(), adapter.timeout)  # a dead socket never hangs the command

        for number, (label, step, path) in enumerate((("IP control", ip_control, adapter.ip_token),
                                                      ("art channel", art_channel, adapter.token)), 1):
            if on_step:
                on_step(number)
            if _has_token(path):
                continue  # paired before: a new prompt only if the token is removed or empty
            part = path.with_name(f".{path.name}.part")
            try:
                part.unlink(missing_ok=True)
                os.close(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
                _step(step, part, wait + adapter.timeout, adapter.timeout)
                if not _has_token(part):
                    raise TvError(f"{label}: the TV gave no token")
                os.chmod(part, 0o600)
                part.replace(path)
            except TvError:
                raise
            except _NoAllow:
                raise TvError(f"{label}: no Allow within {wait + adapter.timeout:.0f} s") from None
            except Exception as error:  # noqa: BLE001 - library, socket or file error; its text may hold a token
                raise TvError(f"{label}: {type(error).__name__}") from None
            finally:
                part.unlink(missing_ok=True)  # also on Ctrl-C: no token left in a hidden file
        if on_step:
            on_step(3)
    finally:
        os.close(lock)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wandbild.tv_frame")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pair", help="pair a TV from the store: press Allow on the TV twice").add_argument("name")
    args = parser.parse_args(argv)
    try:
        store.migrate()
        match = [tv for tv in store.tvs() if tv["name"] == args.name]
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
        print(f"cannot read the store: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    if not match:
        print(f"no TV named {args.name!r} in the store; seed it first", file=sys.stderr)
        return 2
    print(f"TV {args.name}: switch it to normal TV, then press Allow on the TV when asked (twice).")
    try:
        pair(match[0])
    except TvError as error:
        print(f"pairing failed, nothing kept for the failed step: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("pairing stopped; a step that had finished keeps its token, the open one keeps none", file=sys.stderr)
        return 130
    print(f"TV {args.name} is paired (tokens not shown).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
