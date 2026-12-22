"""A TV in memory for the engine's tests: an art store, a state, and a list of every call."""
import threading

from wandbild.tv import Reading, Tv, TvError, TvState


class FakeTv(Tv):
    def __init__(self, address: str = "192.0.2.10", state: TvState = TvState.ART, shown: str | None = "SAM-1",
                 items: set[str] | None = None):
        super().__init__(address)
        self.state, self.shown = state, shown
        self.items = set(items if items is not None else {"SAM-1", "SAM-2"})
        self.calls: list[tuple] = []
        self.next_id = 1
        self.lit = {"brightness": 6, "tone": 0}
        self.no_id = False                     # the next upload returns no id
        self.fail: set[str] = set()            # method names that raise TvError
        self.wake_into = TvState.ART           # the state screen_on leads to
        self.upload_started = threading.Event()
        self.upload_gate: threading.Event | None = None  # when set, an upload waits for it
        self.flip: dict[str, TvState] = {}     # call name -> the state the TV is in after that call (once)

    def _call(self, name: str, *args) -> None:
        self.calls.append((name, *args))
        if name in self.fail:
            raise TvError(f"{name} failed")

    def _after(self, name: str) -> None:
        if name in self.flip:  # someone switched to normal TV right after this call
            self.state = self.flip.pop(name)

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]

    def _read(self) -> Reading:
        self._call("read")
        reading = Reading(self.state, self.shown if self.state is TvState.ART else None)
        self._after("read")
        return reading

    def _upload(self, data: bytes) -> str | None:
        self._call("upload", len(data))
        self.upload_started.set()
        if self.upload_gate:
            self.upload_gate.wait(5)
        if self.no_id:
            return None
        content_id = f"MY_F{self.next_id:04d}"
        self.next_id += 1
        self.items.add(content_id)
        self._after("upload")
        return content_id

    def _select(self, content_id: str) -> None:
        self._call("select", content_id)
        self.shown = content_id

    def _light(self) -> dict:
        self._call("light")
        self._after("light")
        return dict(self.lit)

    def _set_light(self, key: str, value: int) -> None:
        self._call("set_light", key, value)
        self.lit[key] = value

    def _delete(self, content_id: str) -> None:
        self._call("delete", content_id)
        self.items.discard(content_id)

    def _screen_on(self) -> None:
        self._call("screen_on")
        self.state = self.wake_into

    def _screen_off(self) -> None:
        self._call("screen_off")
        self.state = TvState.OFF
