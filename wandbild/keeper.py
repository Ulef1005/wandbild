"""When Wandbild may touch a display, and when it leaves it alone.

The display belongs to the people in the room. `decide` is the whole rule, without any input or output, so it can be read
and tested as one piece; `Keeper` carries it out on a display inside one session.

- In use (normal TV): never touched, not even by "Show now".
- No answer: nothing is done.
- Off: it stays off, unless Wandbild itself put it to sleep. That claim is kept in `Memory`, survives a restart and
  ends as soon as the display is seen in any other state. "Show now" may wake it: a person asked for it.
- Some displays go dark by themselves a little after a new picture (`Tv.drops`). Dark in that short time, and seen on
  just before it, it counts as asleep and not as switched off: it is woken, once for each picture. When pictures follow
  each other quickly the display may count from any of them, so each one keeps its own time. Anything else was a person.
- Asleep once per moment: someone who turns the display back on during a rest keeps it on. Only a command that failed is
  sent again, a few times, and only while the display was not seen dark or in use since.
- Another picture chosen by hand stays until the next moment begins.
- Brightness and colour tone are touched only while our picture hangs; `light.py` says when.
"""
from __future__ import annotations

import logging
import time
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from typing import Callable

from . import light
from .tv import Reading, Tv, TvError, TvState, implements

log = logging.getLogger(__name__)

SLEEP_GRACE = 90  # seconds a display may take to go dark before "still on" means that someone wants it on
WAKE_TRIES = 3  # per moment
SLEEP_TRIES = 3  # per moment, when the command failed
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
    light: dict = field(default_factory=dict)  # the brightness and tone asked for; empty: as it is
    lit_for: str = ""  # the moment of the plan that asks for them, also while a picture chosen by hand hangs


@dataclass(frozen=True)
class Memory:
    """What Wandbild remembers about one display between two checks; stored in the database."""
    asleep: bool = False  # we put it to sleep and nobody has touched it since
    asleep_at: float = 0.0
    rested: str | None = None  # the moment for which the sleep command was sent
    unslept: int = 0  # how often that command failed, while the display stayed on
    content: str | None = None  # the display's id of our last confirmed picture
    picture: str | None = None  # the rendered file behind it
    moment: str | None = None  # the moment it was shown in
    yielded: str | None = None  # the moment in which someone chose another picture
    pending: str | None = None  # our previous picture while a new one is being selected, in case of a stop
    named: bool = False  # the display has reported a content id before
    hung: tuple[float, ...] = ()  # our latest pictures, while the display may still go dark by itself because of them
    seen_on: float = 0.0  # when it was last seen on, kept only while `hung` holds something
    woken: str | None = None
    wakes: int = 0
    light: dict = field(default_factory=dict)  # what we set, what was there before, and for which moment

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict | None) -> "Memory":
        known = cls.__dataclass_fields__
        found = {key: item for key, item in (value or {}).items() if key in known}
        return cls(**found | {"hung": tuple(found.get("hung") or ())})  # JSON has no tuples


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
    if state is not TvState.UNKNOWN and memory.hung:
        begin, end = drops or (0, 0)
        recent = tuple(at for at in memory.hung if 0 <= now - at <= end)
        due = [at for at in recent if now - at >= begin]
        itself = state is TvState.OFF and any(memory.seen_on >= at + begin - SEEN_BEFORE for at in due)
        if state is TvState.ART:
            memory = replace(memory, hung=recent, seen_on=now if recent else 0.0)
        else:  # decided here, one way or the other; only a picture whose time is still to come keeps it
            later = tuple(at for at in recent if at not in due) if itself else ()
            memory = replace(memory, hung=later, seen_on=0.0)
        if itself:  # nobody did it, so it is ours like a rest: woken now, or by the next moment
            memory = replace(memory, asleep=True, asleep_at=now, woken=None, wakes=0)  # the tries count anew
            if want.kind is Kind.REST:
                return Decision(Do.NOTHING, replace(memory, rested=want.moment), "resting")
            if want.kind is Kind.LEAVE:
                return Decision(Do.WAKE, memory, "waking")
    if state is TvState.UNKNOWN:
        return Decision(Do.NOTHING, memory, "no_answer")
    if state is not TvState.ART:  # it worked late, or someone was there: a person who turns it on now is left alone
        memory = replace(memory, unslept=0)
    if state is TvState.TV:  # our picture is forgotten too: afterwards the display starts fresh, not "chosen by hand"
        return Decision(Do.NOTHING, replace(memory, asleep=False, content=None, picture=None, pending=None), "in_use")
    if state is TvState.OFF:
        return _off(want, memory)

    going_dark = memory.asleep and now - memory.asleep_at < SLEEP_GRACE and want.kind is Kind.REST
    if going_dark:
        return Decision(Do.NOTHING, memory, "going_to_sleep")
    memory = replace(memory, asleep=False)
    if want.kind is Kind.REST:
        if memory.rested == want.moment and not 0 < memory.unslept < SLEEP_TRIES:
            return Decision(Do.NOTHING, memory, "sleep_failed" if memory.unslept else "turned_on_by_hand")
        return Decision(Do.SLEEP, memory, "rest")
    if reading.content_id is not None and not memory.named:
        # after REST so a sleep decision does not save before _sleep records rested and asleep
        memory = replace(memory, named=True)
    if want.kind is Kind.LEAVE:
        return Decision(Do.NOTHING, memory, "left_alone")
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
    # a display that cannot say which picture it shows is trusted to still show ours when nothing new is due
    ours = memory.content is not None and reading.content_id in (None, memory.content)
    if ours and memory.picture == want.picture:
        return Decision(Do.NOTHING, replace(memory, moment=want.moment, pending=None), "showing")
    if memory.pending is not None and memory.content is not None and reading.content_id == memory.content:
        return Decision(Do.NOTHING, replace(memory, picture=want.picture, moment=want.moment, yielded=None, pending=None), "showing")
    if memory.yielded == want.moment:
        return Decision(Do.NOTHING, memory, "chosen_by_hand")
    was_ours = memory.pending is not None and reading.content_id == memory.pending
    replaced = memory.content is not None and not (ours or was_ours)
    unknown_change = (reading.content_id is None and memory.named and memory.content is not None
                      and memory.picture != want.picture)
    if (replaced or unknown_change) and memory.moment == want.moment and not want.by_hand:
        return Decision(Do.NOTHING, replace(memory, yielded=want.moment), "chosen_by_hand")
    return Decision(Do.SHOW, memory, "showing")


class Keeper:
    """Carries out `decide` on one display. `save` is called after every change, before the next command is sent."""

    def __init__(self, display: Tv, save: Callable[[Memory], None], *, clock: Callable[[], float] = time.time,
                 still_there: Callable[[], bool] = lambda: True):
        self.display, self.save, self.clock, self.still_there = display, save, clock, still_there

    def check(self, want: Want, memory: Memory, picture: Callable[[], bytes]) -> tuple[str, Memory]:
        """One check: at most a wake and then a picture. Returns why it ended there, and the new memory."""
        with self.display.session():
            why, memory = self._check(want, memory, picture)
            return why, self._dim(want, memory) if why == "showing" else memory

    def _check(self, want: Want, memory: Memory, picture: Callable[[], bytes]) -> tuple[str, Memory]:
        for _ in range(2):
            reading = self.display.read()
            decision = decide(reading, want, memory, self.clock(), self.display.drops)
            old_pending = memory.pending
            memory = self._keep(memory, decision.memory)
            if decision.do is Do.NOTHING:
                if decision.why == "showing" and old_pending and old_pending != memory.content:
                    self._drop(old_pending)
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
        old_pending = memory.pending
        memory = self._keep(memory, decision.memory if decision.do is Do.NOTHING else memory)
        if decision.do is Do.NOTHING and decision.why == "showing" and old_pending and old_pending != memory.content:
            self._drop(old_pending)
        return decision.why, memory

    def _keep(self, old: Memory, new: Memory) -> Memory:
        if new != old:
            self.save(new)
        return new

    def _sleep(self, want: Want, memory: Memory) -> tuple[str, Memory]:
        # all of it is saved before the command: a crash in between must neither lead to a second one nor make a display
        # that did go dark look as if a person had turned it off
        failed = memory.unslept if memory.rested == want.moment else 0
        memory = self._keep(memory, replace(memory, rested=want.moment, unslept=0, hung=(), seen_on=0.0,
                                            asleep=True, asleep_at=self.clock()))
        try:
            self.display.screen_off()
        except TvError as error:
            log.warning("sleep failed: %s", error)
            if self.display.read().state is not TvState.OFF:
                # no claim: whoever turns it off later is a person
                return "sleep_failed", self._keep(memory, replace(memory, unslept=failed + 1, asleep=False))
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
        if not self.still_there():
            return "removed", memory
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
        if not self.still_there():
            self._drop(content)
            return "removed", memory
        old = memory.pending if memory.pending is not None else memory.content
        stale = memory.content if memory.pending is not None else None
        now = self.clock()
        drops = self.display.drops
        hung = (*(at for at in memory.hung if now - at <= drops[1]), now) if drops else ()
        named = memory.named or any(r.content_id is not None for r in (seen, before, after))
        # saved before select: a stop right after select recognises our new picture as ours,
        # and a stop right before it still recognises the old one while we retry
        memory = self._keep(memory, replace(memory, content=content, pending=old))
        self.display.select(content)
        memory = self._keep(memory, replace(memory, picture=want.picture, moment=want.moment,
                                            yielded=None, hung=hung, pending=None, named=named))
        if old and old != content:
            self._drop(old)
        if stale and stale != content and stale != old:
            self._drop(stale)
        return "showing", memory

    def _dim(self, want: Want, memory: Memory) -> Memory:
        """Give the picture its brightness and tone. A display that refuses still shows the picture."""
        if not implements(self.display, "light") or not light.due(want.light, want.lit_for, memory.light):
            return memory
        wish = [want.lit_for, want.light]
        tries = memory.light.get("tries", 0) + 1 if memory.light.get("tried") == wish else 1
        again = {"tried": wish, "tries": tries}
        try:
            reading = light.sane(self.display.read_light())
            if not self._ours(memory):
                return memory
            if (memory.light.get("sending") or {}).keys() - reading.keys():  # without them nobody knows which commands arrived
                return self._keep(memory, replace(memory, light=memory.light | again))
            send, after = light.step(want.light, want.lit_for, reading, memory.light)
            if send:
                memory = self._keep(memory, replace(memory, light=light.sending(memory.light, send, after)))
            for key, value in send.items():
                if not self._ours(memory):  # asked again before each command
                    return memory
                self.display.send_light(key, value)
        except TvError as error:
            log.warning("brightness or tone not set: %s", error)
            return self._keep(memory, replace(memory, light=memory.light | again))
        if (want.light.keys() | after["set"].keys()) - reading.keys():  # it left a value out, perhaps only this time
            after = {key: item for key, item in after.items() if key != "done"} | again
        return self._keep(memory, replace(memory, light=after))

    def _ours(self, memory: Memory) -> bool:
        """Whether our picture still hangs there and nobody took the remote."""
        reading = self.display.read()
        return reading.state is TvState.ART and reading.content_id in (None, memory.content)

    def _drop(self, content: str) -> None:
        try:
            self.display.delete(content)
        except TvError as error:
            log.warning("an old picture stays on the display: %s", error)
