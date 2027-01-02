"""The part that runs all day: every half minute it asks what each display should show and lets the keeper do it.

Each display is checked on its own thread, so one that hangs never holds up another. What a display shows, and why, is
kept in its row and read by the app.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from . import albums, cards, collage, db, kit, library, light, look, plan, render, suggest, walls, web
from .keeper import Keeper, Kind, Want
from .tv import TvError

log = logging.getLogger(__name__)
EVERY = 30
ASKED = 120  # seconds during which "Show now" may wake a display that is off
KINDS = {"art": Kind.SHOW, "art_info": Kind.SHOW, "collage": Kind.SHOW, "info": Kind.SHOW, "rest": Kind.REST, "leave": Kind.LEAVE}


def _hold(display: dict, now: datetime) -> dict | None:
    """The hold that is still in force; one that has ended is cleared."""
    hold = display["hold"]
    if not hold:
        return None
    ended = hold.get("until") and datetime.fromisoformat(hold["until"]) <= now
    if ended or (hold["show"] == "art" and library.get(hold["picture"]) is None):
        walls.save(display["id"], hold=None)
        return None
    return hold


def work_out(display: dict, now: datetime) -> dict:
    """What the display should show now: the moment, the picture and the reason. The picture stays for the moment."""
    hold = _hold(display, now)
    if hold:
        return {"key": f"hold {hold['asked']}", "show": hold["show"], "name": "", "picture": hold.get("picture"),
                "why": {"kind": "by_hand"}, "until": hold.get("until"), "cards": [], "moment": None}
    moment = plan.at(now, display["id"])
    if moment is None:
        return {"key": "none", "show": "leave", "name": "", "picture": None, "why": {"kind": "no_plan"}, "until": None,
                "cards": [], "moment": None}
    out = {"key": moment.key, "show": moment.moment["show"], "name": moment.moment["name"], "picture": None, "why": {},
           "until": moment.end.isoformat(), "cards": moment.moment["cards"], "moment": moment.moment["id"],
           "occurrence": moment.occurrence}
    if out["show"] not in plan.ART:
        return out
    before = display["now"] or {}
    same = before.get("key") == out["key"]
    if same and before.get("picture") and not before.get("again") and _still_hangs(before, display):
        return out | {key: before[key] for key in ("picture", "why", "seen", "layout", "pictures", "tag") if key in before}
    pictures = library.find()
    if same and before.get("picture"):  # chosen again after a change: this moment's own showing does not count
        for picture in pictures:
            if picture["id"] in (before.get("pictures") or [before["picture"]]):
                picture["shown_at"] = before.get("seen")
    choice = plan.choose(moment, display, pictures, facts=cards.facts(), every_rule=plan.rules(),
                         south=db.setting("southern", False), limits=plan.limits())
    if choice.picture is None:
        return out | {"show": "info" if out["cards"] else "leave", "why": choice.why}
    out |= {"picture": choice.picture["id"], "why": choice.why, "seen": choice.picture["shown_at"]}
    return out | {"layout": choice.layout, "tag": choice.tag, "pictures": [p["id"] for p in choice.pictures]} if choice.pictures else out


def _still_hangs(before: dict, display: dict) -> bool:
    members = before.get("pictures") or [before["picture"]]
    return all(_still_fine(number, display) for number in members) and (
        not before.get("pictures") or collage.holding(before["layout"], [library.get(number) for number in members]) is not None)


def _still_fine(number: int, display: dict) -> bool:
    picture = library.get(number)
    return bool(picture and not picture["never"] and (display["shows_private"] or not picture["private"]))


def draw(display: dict, now: dict, home: kit.Home | None = None) -> render.Page:
    """The page for what `work_out` found."""
    picture = library.get(now["picture"]) if now["picture"] else None
    fresh = cards.fresh()
    style = look.resolve(db.setting("look", {}), display["look"], picture["look"] if picture else {})
    show = now["show"] if now["show"] in (*plan.ART, "info") else "info"
    if now.get("pictures"):
        members = [library.get(number) for number in now["pictures"]]
        found = collage.holding(now["layout"], members) if all(members) else None
        if found:
            house = db.setting("look", {})
            looks = [look.resolve(house, display["look"], member["look"]) for member in members]
            return render.collage(found[1], found[0].whole, members, looks, home or kit.Home())
    return render.page(show, picture, style, [fresh[n] for n in now["cards"] if n in fresh], home or kit.Home())


def _exists(number: int) -> bool:
    try:
        walls.get(number)
        return True
    except walls.Wrong:
        return False


def check(number: int, clock=datetime.now) -> dict:
    """One check of one display. Returns and stores what it shows, with `state`: what the keeper did or why it did not."""
    display, when = walls.get(number), clock()
    now = work_out(display, when)
    kind = KINDS[now["show"]]
    page = draw(display, now, kit.Home(when)) if kind is Kind.SHOW else None
    now["drawn"] = page.id if page else None
    asked = (display["now"] or {}).get("again")
    walls.put_now(number, now, asked)
    hold = display["hold"] or {}
    if walls.pulls(display):
        state = "resting" if kind is Kind.REST else "left_alone" if kind is Kind.LEAVE else "showing"
        if page:
            render.jpeg(page)
    else:
        by_hand = now["why"].get("kind") == "by_hand" and not hold.get("done") and time.time() - hold["asked"] < ASKED
        adapter = walls.adapter(display)
        if kind is Kind.REST and not getattr(adapter, "can_sleep", True):
            kind, now["show"] = Kind.LEAVE, "leave"  # it cannot be switched, so nothing is claimed about it
        lit, lit_for = _light(display, when) if kind is Kind.SHOW else ({}, "")
        want = Want(kind, now.get("occurrence", now["key"]), now["drawn"], by_hand, lit, lit_for)
        keeper = Keeper(adapter, lambda memory: walls.save(number, memory=memory.as_dict()),
                        still_there=lambda: _exists(number))
        state, memory = keeper.check(want, walls.memory(display), lambda: render.jpeg(page).read_bytes())
        if memory.hung and adapter.drops:
            now["look_at"] = _look_at(memory.hung, adapter.drops, time.time())
    if state == "showing" and now["picture"]:
        _seen(number, now, when)
        if hold and not hold.get("done") and now["key"] == f"hold {hold['asked']}":
            walls.hold_done(number, hold)
    now["state"] = state
    walls.put_now(number, now, asked, checked_at=time.time())
    return now


def _light(display: dict, when: datetime) -> tuple[dict, str]:
    """The brightness and tone for now, and the moment they belong to: the plan's, also when someone chose a picture."""
    moment = plan.at(when, display["id"])
    result = cards.fresh().get(display["sensor"]["card"]) if display["sensor"] else None
    known = (display["memory"] or {}).get("light") or {}
    return light.wanted(moment.moment if moment else {}, display["sensor"], result, known), moment.occurrence if moment else "none"


def _look_at(hung: tuple[float, ...], drops: tuple[float, float], now: float) -> float | None:
    """When to look again at a display that may go dark by itself: just before that time, so that a person's switch-off
    is seen as one, and then soon after it began, so that the wall is not dark for long."""
    looks = (at for one in hung for at in (one + drops[0] - 2, one + drops[0] + 15))
    return min((at for at in looks if at > now), default=None)


def _seen(number: int, now: dict, when: datetime) -> None:
    """Count a picture once for each time it is hung. One that stays while its moment runs on is not hung again."""
    moment = now.get("occurrence", now["key"])
    with db.connect() as c:
        last = c.execute("SELECT picture, why FROM history WHERE display=? AND at=(SELECT MAX(at) FROM history WHERE display=?)",
                         (number, number)).fetchall()
        hung = {row["picture"] for row in last if row["why"] == moment}
        every = now.get("pictures") or [now["picture"]]
        if hung == set(every):
            return
        c.executemany("INSERT INTO history VALUES (?,?,?,?)", [(when.timestamp(), number, one, moment) for one in every])
        c.execute("DELETE FROM history WHERE at<?", ((when - timedelta(days=90)).timestamp(),))
        c.executemany("UPDATE pictures SET shown_at=?, shown=shown+1 WHERE id=?",
                      [(when.timestamp(), one) for one in every if one not in hung])


class Engine:
    def __init__(self, every: float = EVERY):
        self.every = every
        self._fresh()

    def _fresh(self) -> None:
        self._stop, self._wake = threading.Event(), threading.Event()
        self._busy: set[int] = set()
        self._missed: set[int] = set()  # asked for while their check was running
        self._looks: dict[int, threading.Timer] = {}
        self._guard = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="display")

    def start(self) -> None:
        if self._stop.is_set():  # stopped before
            self._fresh()
        for work, name in ((self._displays, "displays"), (self._cards, "cards"), (self._albums, "albums"), (self._suggestions, "suggestions")):
            thread = threading.Thread(target=work, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        with self._guard:
            for timer in self._looks.values():
                timer.cancel()
        for thread in self._threads:
            thread.join(5)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def nudge(self, again: bool = False) -> None:
        """Check now. With `again` the pictures are chosen again, after a change to the plan or the rules."""
        if again:
            for display in walls.every():
                if display["now"]:
                    walls.save(display["id"], now=display["now"] | {"again": time.time()})
        self._wake.set()

    def _displays(self) -> None:
        while not self._stop.is_set():
            asked = self._wake.is_set()
            self._wake.clear()
            try:
                for display in walls.every():
                    if display["enabled"]:
                        self._pool.submit(self._check, display["id"], asked)
            except Exception:  # noqa: BLE001 - the loop outlives every mistake
                log.exception("the round of displays failed")
            self._wake.wait(self.every)

    def _check(self, number: int, asked: bool = False) -> None:
        """One check at a time for each display. One that is asked for in the meantime follows at once."""
        with self._guard:
            if number in self._busy:
                if asked:
                    self._missed.add(number)
                return
            self._busy.add(number)
        while True:
            self._check_once(number)
            with self._guard:
                if number not in self._missed or self._stop.is_set():
                    self._missed.discard(number)
                    self._busy.discard(number)
                    return
                self._missed.discard(number)

    def _plan_look(self, number: int, at: float | None) -> None:
        """One extra look for each display; a newer one takes the place of the one before."""
        with self._guard:
            before = self._looks.pop(number, None)
            if before:
                before.cancel()
            if at and not self._stop.is_set():
                self._looks[number] = timer = threading.Timer(max(1, at - time.time()), self._look_again, (number,))
                timer.daemon = True
                timer.start()

    def _look_again(self, number: int) -> None:
        if not self._stop.is_set() and any(d["id"] == number and d["enabled"] for d in walls.every()):
            self._check(number)

    def _check_once(self, number: int) -> None:
        try:
            self._plan_look(number, (check(number) or {}).get("look_at"))
        except (TvError, render.Failed, kit.NeedsSetup, walls.Wrong) as error:
            log.warning("display %s: %s", number, error)
            self._note(number, "render_failed" if isinstance(error, render.Failed) else "failed", str(error))
        except Exception:  # noqa: BLE001
            log.exception("display %s failed", number)
            self._note(number, "failed", "")

    @staticmethod
    def _note(number: int, state: str, text: str) -> None:
        try:
            walls.save(number, now=(walls.get(number)["now"] or {}) | {"state": state, "error": text}, checked_at=time.time())
        except walls.Wrong:
            pass  # removed in the meantime

    def _cards(self) -> None:
        day = before = None
        while not self._stop.is_set():
            try:
                before = cards.facts() if before is None else before
                cards.update_due()
                if day != datetime.now().date():
                    holidays()
                    day = datetime.now().date()
                if (now := cards.facts()) != before:
                    before = now  # only now: after a failure the change is still seen in the next round
                    self._wake.set()
            except Exception:  # noqa: BLE001
                log.exception("updating the cards failed")
            self._stop.wait(20)

    def _albums(self) -> None:
        """On its own thread: the first photos of a large album take a while."""
        while not self._stop.is_set():
            try:
                albums.update_due(self._stop)
            except Exception:  # noqa: BLE001
                log.exception("updating the albums failed")
            self._stop.wait(5)

    def _suggestions(self) -> None:
        """On its own thread: a model at home can take minutes for one picture."""
        while not self._stop.is_set():
            try:
                suggest.look_due(self._stop)
            except Exception:  # noqa: BLE001
                log.exception("looking for tags failed")
            self._stop.wait(5)


def holidays() -> None:
    """Free days from a public iCal link, looked at once a day. A mark by hand stays as it is."""
    from .plugins.calendar import day_of, entries
    link = db.setting("holidays")
    if not link:
        return
    now = datetime.now()
    try:
        found = entries(kit.Home(now).get(link), now, 400)
    except (web.FetchError, web.TooLarge, ValueError) as error:
        log.warning("the holiday calendar was not read: %s", type(error).__name__)
        return
    plan.replace_days(now.date(), [(day_of(start), name) for start, name in found])
