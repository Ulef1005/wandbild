"""Samsung The Frame, over the home network with samsungframetv. Written and tested for the 2022 model.

One session is one event loop and one art-channel connection, opened when the session starts and closed when it
ends. Every library call has a timeout, and every failure becomes a TvError; a read never fails, it is UNKNOWN.

- The state comes from the library's `get_power_state` with IP control, the only source that tells standby from
  Art Mode on art API 6.0: standby is OFF, `art` is ART with the shown picture's id, `tv` is normal TV. `off`
  (the TV does not answer on the network) and `on` (Art Mode unknown) are UNKNOWN.
- The screen goes on and off over IP control (`power_on`, `power_off`). Art Mode is never switched over IP control.
- Without both pairing tokens (`tv-<number>.token`, `tv-<number>.ip.token` in the data folder) the adapter never
  connects: a connection without a token makes the TV ask for pairing on its screen. Until then every read is UNKNOWN.
- About 61 seconds after `select_image` hangs a picture, the TV goes to standby by itself, once (measured on the 2022
  model, art API 6.0, 22.12.2026; not its motion timer, not the reads). `show=False` avoids it but hangs nothing.
  After two pictures 12 seconds apart it went 61 seconds after the first one.
  Switched on again it stays on, so `drops` tells the keeper when such a standby is not a person's.
- Only our own uploads ("MY_F" ids) are ever deleted; any other id is refused here as well.

`find` asks the network for Samsung TVs and reads each one's public description over plain HTTP. It opens no channel to
the TV, because that would make the TV ask for pairing.

Pairing needs a person at the TV, which shows normal TV: they press Allow twice. The tokens are readable by the app's
user only and never printed.
"""
import asyncio
import fcntl
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from wandbild.kit import Found, display, text
from wandbild.tv import Reading, Tv, TvError, TvState

log = logging.getLogger(__name__)
_unpaired: set[str] = set()  # addresses already warned about, so an unpaired TV is not logged every minute

PORT = 8002
NAME = "Wandbild"
TIMEOUT = 15  # seconds for a read, a select, a delete or a power call
UPLOAD_TIMEOUT = 90  # seconds for an upload of a 4K JPEG
# The TV's own names, and which way its number goes. Its ranges, 0 to 10 and -5 to 5, were read on the 2022 model;
# that a set value has the effect meant here is not yet confirmed on a real TV (issue 538).
LIGHT = {"brightness": ("brightness", 1), "tone": ("color_temperature", 1)}
OWN = "MY_F"  # the art store's prefix of pictures uploaded over the art channel
STATES = {"standby": TvState.OFF, "art": TvState.ART, "tv": TvState.TV}


def pair(settings: dict, number: int, folder: Path, step=None) -> None:
    connect(SamsungFrame(settings, number, folder), on_step=step)


def find(home) -> list[Found]:
    """The Samsung TVs that are on, the Frames first."""
    addresses = home.nearby("urn:samsung.com:device:RemoteControlReceiver:1", "urn:samsung.com:service:MainTVAgent2:1")

    def look(address):
        try:
            device = json.loads(home.get(f"http://{address}:8001/api/v2/", limit=65_536, timeout=3, tries=1))["device"]
            frame = str(device.get("FrameTVSupport")).lower() == "true"
            model = device["modelName"]
            if not isinstance(model, str) or not model.strip():
                raise ValueError("no model")
            return not frame, Found(str(device.get("name") or "Samsung TV"),
                                    f"The Frame, {model}" if frame else f"{model}. It may have no Art Mode", {"address": address})
        except Exception as error:  # noqa: BLE001 - something else that answered, or a TV that just went off
            log.info("a device that answered the search has no description: %s", type(error).__name__)
            return None
    with ThreadPoolExecutor(8) as pool:
        return [tv for _, tv in sorted(filter(None, pool.map(look, addresses)), key=lambda item: item[0])]


@display("samsung-frame", "Samsung The Frame", about="The TV that hangs like a picture. Tested with the 2022 model",
         icon="frame", pair=pair, find=find,
         settings=[text("address", "Address", help="On the TV: Settings, General, Network, Network status, IP settings")])
class SamsungFrame(Tv):
    drops = (50, 120)

    def __init__(self, settings: dict, number: int, folder: Path, *, timeout: float = TIMEOUT,
                 upload_timeout: float = UPLOAD_TIMEOUT):
        super().__init__(settings["address"])
        self.token, self.ip_token = folder / f"tv-{number}.token", folder / f"tv-{number}.ip.token"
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
            raise TvError(f"close: {self._plain(error)}") from None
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
            raise TvError(self._plain(error)) from None

    def _plain(self, error: Exception) -> str:
        """The error for the log and the app. The library's text can hold the address of the connection or the TV's
        answer, and with them a token."""
        said = f"{type(error).__name__}: {error}"
        for path in (self.token, self.ip_token):
            try:
                token = path.read_text(encoding="utf-8").strip()
            except (OSError, ValueError):
                continue
            if token:
                said = said.replace(token, "…")
        return re.sub(r"(token\W{1,40})[\w.~+/=-]+", r"\1…", said, flags=re.IGNORECASE)[:300]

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


    def _light(self) -> dict:
        art, _ = self._connected()
        found = self._run(art.get_artmode_settings(), self.timeout)
        values = {item.get("item"): item.get("value") for item in found if isinstance(item, dict)} if isinstance(found, list) else {}
        out = {}
        for key, (name, sign) in LIGHT.items():
            try:
                out[key] = int(values[name]) * sign
            except (KeyError, TypeError, ValueError):  # a model without this setting
                continue
        return out

    def _set_light(self, key: str, value: int) -> None:
        art, _ = self._connected()
        send = art.set_brightness if key == "brightness" else art.set_color_temperature
        self._run(send(str(value * LIGHT[key][1])), self.timeout)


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


def connect(adapter: SamsungFrame, *, wait: float = PAIR_WAIT, on_step=None) -> None:
    """Pair IP control, then the art channel; each shows an Allow prompt on the TV. Raises TvError on failure; a
    token file exists only once its pairing succeeded, so a failed or interrupted run leaves the TV unpaired, never
    half-written (a killed process may leave a 0600 part file, which the next run removes). A step with a non-empty
    token file is skipped; an empty one is paired again. `on_step(n)` is told 1 when the IP control step begins, 2 for
    the art channel and 3 when both are paired."""
    folder = adapter.token.parent
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = os.open(folder / f".{adapter.token.name}.pairing", os.O_WRONLY | os.O_CREAT, 0o600)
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
