"""When Wandbild may touch a display, and when it leaves it alone.

The display belongs to the people in the room. `decide` is the whole rule, without any input or output, so it can be read
and tested as one piece; `Keeper` carries it out on a display inside one session.

- In use (normal TV): never touched, not even by "Show now".
- No answer: nothing is done.
- Off: it stays off, unless Wandbild itself put it to sleep. That claim is kept in `Memory`, survives a restart and
  ends as soon as the display is seen in any other state. "Show now" may wake it: a person asked for it.
- Some displays go dark by themselves a little after a new picture (`Tv.drops`). Dark in that short time, and seen on
  just before it, it counts as asleep and not as switched off: it is woken, once for each picture. Anything else was a
  person.
- Asleep once per moment: someone who turns the display back on during a rest keeps it on.
- Another picture chosen by hand stays until the next moment begins.
"""
from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, replace
from enum import Enum
from typing import Callable

from .tv import Reading, Tv, TvError, TvState

log = logging.getLogger(__name__)

SLEEP_GRACE = 90  # seconds a display may take to go dark before "still on" means that someone wants it on
WAKE_TRIES = 3  # per moment
SEEN_BEFORE = 20  # seconds before `Tv.drops` begins from which "still on" is evidence that nobody switched it off


class Kind(str, Enum):
    SHOW = "show"
    REST = "rest"
    LEAVE = "leave"


@dataclass(frozen=True)
class Want:
    """What the day plan asks for now. `moment` names this occurrence (date and start), `picture` its rendered file."""
    kind: Kind
    moment: str
    picture: str | None = None
    by_hand: bool = False  # "Show now": a person asked, so an off display may be woken


@dataclass(frozen=True)
class Memory:
    """What Wandbild remembers about one display between two checks; stored in the database."""
    asleep: bool = False  # we put it to sleep and nobody has touched it since
    asleep_at: float = 0.0
    rested: str | None = None  # the moment for which the sleep command was sent
    content: str | None = None  # the display's id of our last confirmed picture
    picture: str | None = None  # the rendered file behind it
    moment: str | None = None  # the moment it was shown in
    yielded: str | None = None  # the moment in which someone chose another picture
    hung_at: float = 0.0  # our last picture, while the display may still go dark by itself because of it; else 0
    hung_seen: bool = False  # it was still on just before that time
    woken: str | None = None
    wakes: int = 0

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict | None) -> "Memory":
        known = cls.__dataclass_fields__
        return cls(**{key: item for key, item in (value or {}).items() if key in known})


class Do(str, Enum):
    NOTHING = "nothing"
    WAKE = "wake"
    SHOW = "show"
    SLEEP = "sleep"


@dataclass(frozen=True)
class Decision:
    do: Do
    memory: Memory
    why: str  # a key the app turns into a sentence: in_use, no_answer, off_by_hand, resting, chosen_by_hand, ...


def decide(reading: Reading, want: Want, memory: Memory, now: float,
           drops: tuple[float, float] | None = None) -> Decision:
    """The next single step for a display in this state. The caller reads the display again before the step after it."""
    state = reading.state
    if state is not TvState.UNKNOWN and memory.hung_at:
        since, (begin, end) = now - memory.hung_at, drops or (0, 0)
        itself = state is TvState.OFF and memory.hung_seen and begin <= since <= end
        if state is not TvState.ART or not 0 <= since <= end:
            memory = replace(memory, hung_at=0.0, hung_seen=False)  # decided here, one way or the other
        elif since >= begin - SEEN_BEFORE:
            memory = replace(memory, hung_seen=True)
        if itself:  # nobody did it, so it is ours like a rest: woken now, or by the next moment
            memory = replace(memory, asleep=True, asleep_at=now, woken=None, wakes=0)  # the tries count anew
            if want.kind is Kind.REST:
                return Decision(Do.NOTHING, replace(memory, rested=want.moment), "resting")
            if want.kind is Kind.LEAVE:
                return Decision(Do.WAKE, memory, "waking")
    if state is TvState.UNKNOWN:
        return Decision(Do.NOTHING, memory, "no_answer")
    if state is TvState.TV:  # our picture is forgotten too: afterwards the display starts fresh, not "chosen by hand"
        return Decision(Do.NOTHING, replace(memory, asleep=False, content=None, picture=None), "in_use")
    if state is TvState.OFF:
        return _off(want, memory)

    going_dark = memory.asleep and now - memory.asleep_at < SLEEP_GRACE and want.kind is Kind.REST
    if going_dark:
        return Decision(Do.NOTHING, memory, "going_to_sleep")
    memory = replace(memory, asleep=False)
    if want.kind is Kind.LEAVE:
        return Decision(Do.NOTHING, memory, "left_alone")
    if want.kind is Kind.REST:
        if memory.rested == want.moment:
            return Decision(Do.NOTHING, memory, "turned_on_by_hand")
        return Decision(Do.SLEEP, memory, "rest")
    return _on(reading, want, memory)


def _off(want: Want, memory: Memory) -> Decision:
    if want.kind is not Kind.SHOW:
        return Decision(Do.NOTHING, memory, "resting" if memory.asleep else "off_by_hand")
    if not (memory.asleep or want.by_hand):
        return Decision(Do.NOTHING, memory, "off_by_hand")
    if memory.woken == want.moment and memory.wakes >= WAKE_TRIES:
        return Decision(Do.NOTHING, memory, "does_not_wake")
    wakes = memory.wakes + 1 if memory.woken == want.moment else 1
    return Decision(Do.WAKE, replace(memory, woken=want.moment, wakes=wakes), "waking")


def _on(reading: Reading, want: Want, memory: Memory) -> Decision:
    if want.by_hand:
        memory = replace(memory, yielded=None)
    # a display that cannot say which picture it shows is trusted to still show ours
    ours = memory.content is not None and reading.content_id in (None, memory.content)
    if ours and memory.picture == want.picture:
        return Decision(Do.NOTHING, replace(memory, moment=want.moment), "showing")
    if memory.yielded == want.moment:
        return Decision(Do.NOTHING, memory, "chosen_by_hand")
    replaced = memory.content is not None and not ours
    if replaced and memory.moment == want.moment and not want.by_hand:
        return Decision(Do.NOTHING, replace(memory, yielded=want.moment), "chosen_by_hand")
    return Decision(Do.SHOW, memory, "showing")


class Keeper:
    """Carries out `decide` on one display. `save` is called after every change, before the next command is sent."""

    def __init__(self, display: Tv, save: Callable[[Memory], None], *, clock: Callable[[], float] = time.time):
        self.display, self.save, self.clock = display, save, clock

    def check(self, want: Want, memory: Memory, picture: Callable[[], bytes]) -> tuple[str, Memory]:
        """One check: at most a wake and then a picture. Returns why it ended there, and the new memory."""
        with self.display.session():
            for _ in range(2):
                reading = self.display.read()
                decision = decide(reading, want, memory, self.clock(), self.display.drops)
                memory = self._keep(memory, decision.memory)
                if decision.do is Do.NOTHING:
                    return decision.why, memory
                if decision.do is Do.SLEEP:
                    return self._sleep(want, memory)
                if decision.do is Do.SHOW:
                    return self._show(want, memory, picture, reading)
                self.display.screen_on()
            reading = self.display.read()
            decision = decide(reading, want, memory, self.clock(), self.display.drops)
            if decision.do is Do.SHOW:
                return self._show(want, self._keep(memory, decision.memory), picture, reading)
            return decision.why, self._keep(memory, decision.memory if decision.do is Do.NOTHING else memory)

    def _keep(self, old: Memory, new: Memory) -> Memory:
        if new != old:
            self.save(new)
        return new

    def _sleep(self, want: Want, memory: Memory) -> tuple[str, Memory]:
        # `rested` is saved before the command: a crash in between must not lead to a second one
        memory = self._keep(memory, replace(memory, rested=want.moment, hung_at=0.0, hung_seen=False))
        try:
            self.display.screen_off()
        except TvError as error:
            log.warning("sleep failed: %s", error)
            if self.display.read().state is not TvState.OFF:
                return "sleep_failed", memory  # no claim: whoever turns it off later is a person
        return "resting", self._keep(memory, replace(memory, asleep=True, asleep_at=self.clock()))

    def _show(self, want: Want, memory: Memory, picture: Callable[[], bytes], seen: Reading) -> tuple[str, Memory]:
        def chosen_meanwhile(reading: Reading) -> bool:
            return not want.by_hand and None not in (seen.content_id, reading.content_id) \
                and reading.content_id != seen.content_id

        data = picture()
        before = self.display.read()  # rendering takes seconds; someone may have picked up the remote
        if before.state is not TvState.ART:
            return "in_use" if before.state is TvState.TV else "no_answer", memory
        if chosen_meanwhile(before):
            return "chosen_by_hand", self._keep(memory, replace(memory, yielded=want.moment))
        content = self.display.upload(data)
        if not content:
            raise TvError("the display took the picture but gave no id for it")
        after = self.display.read()
        if after.state is not TvState.ART:
            self._drop(content)
            return "in_use" if after.state is TvState.TV else "no_answer", memory
        if after.content_id != content and chosen_meanwhile(after):  # some displays switch to an upload by themselves
            self._drop(content)
            return "chosen_by_hand", self._keep(memory, replace(memory, yielded=want.moment))
        self.display.select(content)
        old = memory.content
        memory = self._keep(memory, replace(memory, content=content, picture=want.picture, moment=want.moment,
                                            yielded=None, hung_at=self.clock() if self.display.drops else 0.0,
                                            hung_seen=False))
        if old and old != content:
            self._drop(old)
        return "showing", memory

    def _drop(self, content: str) -> None:
        try:
            self.display.delete(content)
        except TvError as error:
            log.warning("an old picture stays on the display: %s", error)
