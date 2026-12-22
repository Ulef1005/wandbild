"""What the engine may ask of a TV, and the per-TV lock around a whole sequence of calls (ADR 0007).

Every call happens inside `with tv.session():`. The session holds the lock of that TV's address, so a send, a
check and a power change on one TV never overlap (the Docent evidence). An adapter opens its connection
when the session starts and closes it when the session ends. An adapter maps whatever the TV reports onto
TvState; a failed or timed-out read is UNKNOWN, and the engine changes nothing on an UNKNOWN TV (ADR 0001).
"""
import logging
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterator


log = logging.getLogger(__name__)


class TvState(str, Enum):
    OFF = "off"          # standby: the screen is dark
    ART = "art"          # Art Mode: a picture of the art store is shown
    TV = "tv"            # normal TV: a channel, an app or an input; never sent to
    UNKNOWN = "unknown"  # no answer, a timeout or a state the adapter cannot map


@dataclass(frozen=True)
class Reading:
    state: TvState
    content_id: str | None = None  # the art store's id of the shown picture, in ART only


class TvError(Exception):
    """A TV call failed; the engine logs it and tries again at the next check."""


class OutsideSession(RuntimeError):
    """A TV call outside `with tv.session():` on the calling thread."""


_locks: dict[str, threading.RLock] = {}
_locks_guard = threading.Lock()


def lock_for(address: str) -> threading.RLock:
    """One lock per TV address in this process, shared by every adapter object for that TV."""
    with _locks_guard:
        return _locks.setdefault(address, threading.RLock())  # re-entrant: a nested session never hangs


class Tv:
    """The base of every adapter: the session and its lock. An adapter implements the `_` methods."""

    # (from, to) seconds after a new picture in which this display goes dark by itself, once; None: it never does
    drops: tuple[float, float] | None = None

    def __init__(self, address: str):
        self.address = address
        self._owner: int | None = None

    @contextmanager
    def session(self) -> Iterator["Tv"]:
        if self._owner == threading.get_ident():  # nested on this thread: the open session serves it
            yield self
            return
        with lock_for(self.address):
            self._open()
            self._owner = threading.get_ident()
            try:
                yield self
            except BaseException:
                self._owner = None
                try:
                    self._close()
                except Exception as error:  # noqa: BLE001 - the first failure is the one that counts
                    log.warning("TV %s: closing after a failure failed too: %s", self.address, error)
                raise
            self._owner = None
            self._close()

    def _check(self) -> None:
        if self._owner != threading.get_ident():
            raise OutsideSession(f"TV {self.address}: call outside a session")

    def read(self) -> Reading:
        self._check()
        if not implements(self, "read"):  # a display that cannot say what it shows: unknown, never guessed
            return Reading(TvState.UNKNOWN)
        return self._read()

    def upload(self, data: bytes) -> str | None:
        """The new picture's content id, or None when the TV gave none back."""
        self._check()
        return self._upload(data)

    def select(self, content_id: str) -> None:
        self._check()
        self._select(content_id)

    def delete(self, content_id: str) -> None:
        self._check()
        self._delete(content_id)

    def screen_on(self) -> None:
        self._check()
        self._screen_on()

    def screen_off(self) -> None:
        self._check()
        self._screen_off()

    def read_light(self) -> dict:
        """Its `brightness` (0 to 10) and `tone` (-5 cool to 5 warm), as far as it has them."""
        self._check()
        return self._light()

    def send_light(self, key: str, value: int) -> None:
        self._check()
        self._set_light(key, value)

    def _open(self) -> None:
        pass

    def _close(self) -> None:
        pass

    def _read(self) -> Reading:
        raise NotImplementedError

    def _upload(self, data: bytes) -> str | None:
        raise NotImplementedError

    def _select(self, content_id: str) -> None:
        raise NotImplementedError

    def _delete(self, content_id: str) -> None:
        raise NotImplementedError

    def _screen_on(self) -> None:
        raise NotImplementedError

    def _screen_off(self) -> None:
        raise NotImplementedError

    def _light(self) -> dict:
        raise NotImplementedError

    def _set_light(self, key: str, value: int) -> None:
        raise NotImplementedError


BLACK_ID = "black"  # the content id of the one black picture a pull display shows in an off slot
BLACK_SCREEN = "off"  # its pictures row's screen id: the check expects "off" in an off slot

def is_local(content_id: str) -> bool:
    """An id only our store knows (the black picture, a pull display's pictures): never sent to a TV to delete."""
    return content_id == BLACK_ID or content_id.startswith("web-")


CAPABILITIES = {"power": ("_screen_on", "_screen_off"), "read": ("_read",), "push": ("_upload", "_select", "_delete"),
                "light": ("_light", "_set_light")}


def implements(adapter, capability: str) -> bool:
    """Whether an adapter (class or object) overrides every method of a capability: power, read, push or light."""
    kind = adapter if isinstance(adapter, type) else type(adapter)
    return all(getattr(kind, name) is not getattr(Tv, name) for name in CAPABILITIES[capability])


Factory = Callable[[dict], Tv]  # a TV row of store.tvs() -> its adapter
