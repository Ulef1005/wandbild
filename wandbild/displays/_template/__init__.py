"""The display adapter template (ADR 0013): copy this folder to support a new kind of screen.

1. Copy `wandbild/displays/_template/` to `wandbild/displays/<your_id with _ for ->/`.
2. In display.json set `id` (it is what a TV's row names in `adapter`), the name, the description and the
   capabilities: the picture sizes it takes, and whether it can switch the screen (`power`), read what it shows
   (`read`) and be sent pictures (`delivery: push`) or fetches them itself (`pull`). A test checks them against the
   methods you write.
3. Replace the in-memory screen below with calls to your screen; give every call a timeout and turn every failure
   into a TvError. A read never raises: it returns UNKNOWN.
4. Copy tests/test_template_display.py to tests/test_<your_id>.py and change it to your screen.

docs/developer/add-a-display.md walks through each step. This folder is never loaded: its name starts with `_`.
"""
from wandbild.tv import Reading, Tv, TvError, TvState


class Adapter(Tv):
    """A screen that keeps its pictures in memory. `tv` is the TV's row from the store (id, name, address, ...)."""

    def __init__(self, tv: dict):
        super().__init__(tv["address"])
        self.pictures: dict[str, bytes] = {}
        self.shown: str | None = None
        self.on = False

    def _read(self) -> Reading:
        if not self.on:
            return Reading(TvState.OFF)
        return Reading(TvState.ART, self.shown)

    def _upload(self, data: bytes) -> str | None:
        content_id = f"example-{len(self.pictures) + 1}"
        self.pictures[content_id] = data
        return content_id

    def _select(self, content_id: str) -> None:
        if content_id not in self.pictures:
            raise TvError(f"screen {self.address}: no picture {content_id}")
        self.shown = content_id

    def _delete(self, content_id: str) -> None:
        if self.pictures.pop(content_id, None) is None:
            raise TvError(f"screen {self.address}: no picture {content_id}")
        if self.shown == content_id:
            self.shown = None

    def _screen_on(self) -> None:
        self.on = True

    def _screen_off(self) -> None:
        self.on = False
