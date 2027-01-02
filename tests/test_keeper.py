"""The promise to the people in the room: a display in use or turned off by hand is left at that."""
import json
from dataclasses import replace

import pytest

from fake_tv import FakeTv
from wandbild.keeper import SLEEP_GRACE, SLEEP_TRIES, WAKE_TRIES, Do, Keeper, Kind, Memory, Want, decide
from wandbild.tv import Reading, TvError, TvState

TOUCHING = {"upload", "select", "delete", "screen_on", "screen_off"}


class Room:
    """A display, its stored memory and a clock."""

    def __init__(self, **tv):
        self.tv, self.memory, self.now, self.saves = FakeTv(**tv), Memory(), 1000.0, []

    def check(self, want):
        keeper = Keeper(self.tv, self._save, clock=lambda: self.now)  # a new one each time, as after a restart
        self.memory = Memory.from_dict(self.memory.as_dict())
        before = len(self.tv.calls)
        why, self.memory = keeper.check(want, self.memory, lambda: b"jpeg")
        self.now += 60
        return why, [name for name in self.tv.names()[before:] if name in TOUCHING]

    def _save(self, memory):
        self.saves.append(memory)


def show(moment="d1 07:00", picture="a.jpg", **more):
    return Want(Kind.SHOW, moment, picture, **more)


REST, LEAVE = Want(Kind.REST, "d1 22:00"), Want(Kind.LEAVE, "d1 20:00")


@pytest.mark.parametrize("want", [show(), show(by_hand=True), REST, LEAVE])
def test_a_tv_in_use_is_never_touched(want):
    assert Room(state=TvState.TV).check(want) == ("in_use", [])


@pytest.mark.parametrize("want", [show(), show(by_hand=True), REST, LEAVE])
def test_a_display_without_an_answer_is_not_touched(want):
    assert Room(state=TvState.UNKNOWN).check(want) == ("no_answer", [])


def test_a_display_turned_off_by_hand_stays_off_through_every_moment():
    room = Room()
    room.check(show())
    room.tv.state = TvState.OFF
    for want in (show(), show("d1 12:00", "b.jpg"), REST, show("d2 07:00", "c.jpg")):
        assert room.check(want) == ("off_by_hand", [])


def test_a_display_we_put_to_sleep_wakes_for_the_next_moment():
    room = Room()
    room.check(show())
    assert room.check(REST) == ("resting", ["screen_off"])
    assert room.check(REST) == ("resting", [])
    why, calls = room.check(show("d2 07:00", "b.jpg"))
    assert why == "showing" and calls[0] == "screen_on"
    assert room.memory.asleep is False


def test_turned_on_and_off_again_during_a_rest_is_off_by_hand():
    room = Room()
    room.check(REST)
    room.now += SLEEP_GRACE
    room.tv.state = TvState.ART
    assert room.check(REST) == ("turned_on_by_hand", [])
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00")) == ("off_by_hand", [])


def test_a_tv_watched_during_a_rest_and_then_turned_off_stays_off():
    room = Room()
    room.check(REST)
    room.tv.state = TvState.TV
    room.check(REST)
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00")) == ("off_by_hand", [])


def test_a_display_that_goes_dark_slowly_keeps_our_claim():
    room = Room()
    room.check(REST)
    room.tv.state = TvState.ART
    assert room.check(REST) == ("going_to_sleep", [])
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00"))[1][0] == "screen_on"


def test_a_failed_sleep_command_is_sent_again():
    room = Room()
    room.tv.fail = {"screen_off"}
    assert room.check(REST) == ("sleep_failed", ["screen_off"])
    room.tv.fail = set()
    assert room.check(REST) == ("resting", ["screen_off"])
    assert room.check(show("d2 07:00"))[1][0] == "screen_on"


def test_a_stop_right_after_the_sleep_command_leaves_a_display_that_wakes_again():
    room = Room()
    room.check(show())
    before = len(room.saves)
    room.check(REST)
    room.memory = room.saves[before]  # what was saved before the command: the app was killed just after it
    assert room.check(REST) == ("resting", [])
    assert room.check(show("d2 07:00"))[1][0] == "screen_on"


def test_a_stop_right_before_the_sleep_command_leaves_later_steps_to_the_person():
    room = Room()
    before = len(room.saves)
    room.check(REST)
    room.memory, room.tv.state = room.saves[before], TvState.ART
    room.now += 600
    assert room.check(REST) == ("turned_on_by_hand", [])
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00")) == ("off_by_hand", [])


def test_a_sleep_command_that_always_fails_ends_after_a_few_tries():
    room = Room()
    room.tv.fail = {"screen_off"}
    assert [room.check(REST) for _ in range(5)] == [("sleep_failed", ["screen_off"])] * SLEEP_TRIES + [("sleep_failed", [])] * 2
    assert room.check(Want(Kind.REST, "d2 22:00")) == ("sleep_failed", ["screen_off"]), "the next rest begins anew"


@pytest.mark.parametrize("state", [TvState.OFF, TvState.TV])
def test_after_a_failed_sleep_command_a_person_still_comes_first(state):
    room = Room()
    room.tv.fail = {"screen_off"}
    room.check(REST)
    room.tv.fail = set()
    room.tv.state = state  # it went dark late, or someone watches
    assert room.check(REST)[1] == []
    room.tv.state = TvState.ART
    assert room.check(REST) == ("turned_on_by_hand", [])
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00")) == ("off_by_hand", [])


def test_show_now_wakes_a_display_that_was_turned_off_by_hand():
    why, calls = Room(state=TvState.OFF).check(show(by_hand=True))
    assert why == "showing" and calls[0] == "screen_on"


def test_waking_into_normal_tv_sends_nothing_more():
    room = Room()
    room.check(REST)
    room.tv.wake_into = TvState.TV
    assert room.check(show("d2 07:00")) == ("in_use", ["screen_on"])
    room.tv.state = TvState.OFF
    assert room.check(show("d2 07:00")) == ("off_by_hand", [])


def test_a_display_that_does_not_wake_is_asked_a_few_times_only():
    room = Room()
    room.check(REST)
    room.tv.wake_into = TvState.OFF
    calls = [call for _ in range(6) for call in room.check(show("d2 07:00"))[1]]
    assert calls == ["screen_on"] * WAKE_TRIES


def test_the_same_picture_is_sent_once_and_the_old_one_is_removed():
    room = Room()
    assert room.check(show()) == ("showing", ["upload", "select"])
    assert room.check(show()) == ("showing", [])
    assert room.check(show(picture="b.jpg")) == ("showing", ["upload", "select", "delete"])
    assert room.tv.items == {"SAM-1", "SAM-2", "MY_F0002"}


def test_a_picture_chosen_by_hand_stays_until_the_next_moment():
    room = Room()
    room.check(show())
    room.tv.shown = "SAM-2"
    assert room.check(show()) == ("chosen_by_hand", [])
    assert room.check(show(picture="b.jpg")) == ("chosen_by_hand", [])
    assert room.check(show("d1 12:00", "b.jpg"))[0] == "showing"


def test_after_normal_tv_our_picture_comes_back():
    room = Room()
    room.check(show())
    room.tv.state = TvState.TV
    room.check(show())
    room.tv.state, room.tv.shown = TvState.ART, "SAM-2"
    assert room.check(show())[0] == "showing"


@pytest.mark.parametrize("call", ["read", "upload"])
def test_the_remote_picked_up_while_sending_stops_the_picture(call):
    room = Room()
    room.tv.flip = {call: TvState.TV}
    why, calls = room.check(show())
    assert why == "in_use" and "select" not in calls


def test_leave_alone_changes_nothing_on_a_display_that_is_on():
    assert Room().check(LEAVE) == ("left_alone", [])


@pytest.mark.parametrize("step", ["drawing", "upload"])
def test_a_picture_chosen_on_the_tv_while_ours_is_on_its_way_stays(step):
    room = Room()
    room.check(show())

    def by_hand(*_):
        room.tv.shown = "SAM-S1234567"
        return b"jpeg"
    if step == "upload":
        upload = room.tv.upload
        room.tv.upload = lambda data: (upload(data), by_hand())[0]
    keeper = Keeper(room.tv, room._save, clock=lambda: room.now)
    why, room.memory = keeper.check(show("d1 12:00", "b.jpg"), room.memory, by_hand if step == "drawing" else lambda: b"jpeg")
    assert why == "chosen_by_hand" and room.tv.shown == "SAM-S1234567"
    assert room.check(show("d1 12:00", "b.jpg")) == ("chosen_by_hand", [])


def test_a_display_that_shows_an_upload_by_itself_is_not_taken_for_a_person():
    room = Room()
    room.check(show())
    upload = room.tv._upload

    def shows_it(data):
        room.tv.shown = upload(data)
        return room.tv.shown
    room.tv._upload = shows_it
    assert room.check(show("d1 12:00", "b.jpg"))[0] == "showing"
    assert room.tv.shown == room.memory.content in room.tv.items


def frame(seconds, seen=48):
    """A display that goes dark by itself after a new picture, that many seconds after one; it was seen on at `seen`."""
    room = Room()
    room.tv.drops = (50, 120)
    room.check(show())
    if seen:
        at(room, seen)
        room.check(show())
    at(room, seconds)
    return room


def at(room, seconds):
    room.now = room.memory.hung[-1] + seconds


@pytest.mark.parametrize("want", [show(), LEAVE])
def test_a_display_that_drops_out_after_a_picture_is_switched_back_on_once(want):
    room = frame(66)
    hung = room.memory.hung[-1]
    room.tv.state = TvState.OFF
    why, calls = room.check(want)
    assert why in ("showing", "left_alone") and calls == ["screen_on"] and room.tv.state is TvState.ART
    room.tv.state = TvState.OFF
    room.now = hung + 80  # still within the time, but it had its one switch-on
    assert room.check(want) == ("off_by_hand", [])


def test_a_switch_on_that_failed_is_tried_again():
    room = frame(66)
    room.tv.state, room.tv.wake_into = TvState.OFF, TvState.OFF
    assert room.check(show())[1] == ["screen_on", "screen_on"]
    room.tv.wake_into = TvState.ART
    assert room.check(show()) == ("showing", ["screen_on"])


@pytest.mark.parametrize("seconds", [20, 49, 130, 4000])
def test_dark_before_or_after_that_time_is_by_hand(seconds):
    room = frame(seconds, seen=0 if seconds < 48 else 48)
    room.tv.state = TvState.OFF
    assert room.check(show()) == ("off_by_hand", [])
    assert room.check(show("d1 12:00", "b.jpg")) == ("off_by_hand", [])


@pytest.mark.parametrize("seen", [0, 20])
def test_dark_in_that_time_without_a_look_just_before_is_left_alone(seen):
    room = frame(66, seen)
    room.tv.state = TvState.OFF
    assert room.check(show()) == ("off_by_hand", [])


def test_switched_off_early_and_seen_early_stays_off_when_the_time_comes():
    room = frame(49)
    hung = room.memory.hung[-1]
    room.tv.state = TvState.OFF
    room.check(show())
    room.now = hung + 66
    assert room.check(show()) == ("off_by_hand", [])


def test_a_drop_out_as_a_rest_begins_is_ours_so_the_morning_wakes_it():
    room = frame(66)
    room.tv.state = TvState.OFF
    assert room.check(REST) == ("resting", []) and room.memory.rested == REST.moment
    assert room.check(show("d2 07:00", "b.jpg"))[1][0] == "screen_on"


def test_a_film_that_starts_after_a_picture_and_is_turned_off_is_by_hand():
    room = frame(55)
    hung = room.memory.hung[-1]
    room.tv.state = TvState.TV
    room.check(show())
    room.now = hung + 66
    room.tv.state = TvState.OFF
    assert room.check(show()) == ("off_by_hand", [])


def test_a_display_without_that_habit_is_never_switched_back_on():
    room = Room()
    room.check(show())
    room.tv.state = TvState.OFF
    assert room.check(show()) == ("off_by_hand", [])


def test_every_new_picture_of_a_moment_gets_its_switch_on():
    room = Room()
    room.tv.drops = (50, 120)
    for picture in ("a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg"):
        room.check(show(picture=picture))
        for seconds, state in ((48, TvState.ART), (66, TvState.OFF)):
            room.now, room.tv.state = room.memory.hung[-1] + seconds, state
            assert room.check(show(picture=picture))[0] == "showing"
        assert room.tv.state is TvState.ART


def series(*gaps):
    """Pictures that follow each other: the first at 0, then one after each gap. Returns the room and the first time."""
    room = Room()
    room.tv.drops = (50, 120)
    room.check(show())
    first = after = room.memory.hung[-1]
    for number, gap in enumerate(gaps):
        room.now = after = after + gap
        room.check(show(picture=f"{number}.jpg"))
    return room, first, show(picture=f"{len(gaps) - 1}.jpg")


@pytest.mark.parametrize("gaps", [(12,), (5, 7), (12, 30)])
def test_a_display_that_counts_from_the_first_of_two_pictures_is_switched_back_on(gaps):
    room, first, want = series(*gaps)
    room.now = first + 48
    room.check(want)
    room.now, room.tv.state = first + 61, TvState.OFF  # not yet the time that belongs to the latest picture
    assert room.check(want) == ("showing", ["screen_on"])


def test_each_picture_of_a_series_has_its_own_switch_on_and_no_more():
    room, first, want = series(12)
    calls = []
    for since, state in ((48, TvState.ART), (61, TvState.OFF), (64, TvState.ART), (73, TvState.OFF), (90, TvState.OFF)):
        room.now, room.tv.state = first + since, state
        calls.append(room.check(want)[1])
    assert calls == [[], ["screen_on"], [], ["screen_on"], []]
    assert room.tv.state is TvState.OFF


def test_a_series_switched_off_early_by_hand_stays_off():
    room, first, want = series(12)
    room.now, room.tv.state = first + 40, TvState.OFF
    assert room.check(want) == ("off_by_hand", [])
    room.now = first + 66
    assert room.check(want) == ("off_by_hand", [])


def test_the_memory_of_a_series_is_the_same_after_json():
    room, _, _ = series(12)
    assert Memory.from_dict(json.loads(json.dumps(room.memory.as_dict()))) == room.memory and len(room.memory.hung) == 2
    assert Memory.from_dict({"hung_at": 5.0, "hung_seen": True}) == Memory()


def test_a_stop_right_after_select_recognises_our_picture():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    before = len(room.saves)

    def crash_after_select(memory):
        if room.tv.shown == "MY_F0002":
            raise RuntimeError("stopped after select")
        room.saves.append(memory)

    keeper = Keeper(room.tv, crash_after_select, clock=lambda: room.now)
    with pytest.raises(RuntimeError, match="stopped after select"):
        keeper.check(show("d1 07:00", "b.jpg"), room.memory, lambda: b"jpeg")
    assert room.tv.shown == "MY_F0002" and len(room.saves) > before
    room.memory = room.saves[-1]
    assert room.check(show("d1 07:00", "b.jpg")) == ("showing", ["delete"])
    assert room.memory.pending is None


def test_a_stop_right_before_select_still_recognises_our_old_picture():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    before = len(room.saves)
    orig_select = room.tv._select

    def crash_before_select(content_id):
        raise RuntimeError("stopped before select")

    room.tv._select = crash_before_select
    with pytest.raises(RuntimeError, match="stopped before select"):
        room.check(show("d1 07:00", "b.jpg"))
    assert room.tv.shown == "MY_F0001" and len(room.saves) > before
    room.memory = room.saves[-1]
    room.tv._select = orig_select
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and "upload" in calls and "select" in calls
    assert room.memory.pending is None


def test_a_display_without_content_id_leaves_a_hand_choice_alone_in_the_same_moment():
    memory = Memory(content="MY_F0001", picture="a.jpg", moment="d1 07:00", named=True)
    reading = Reading(TvState.ART, content_id=None)
    same = decide(reading, show("d1 07:00", "b.jpg"), memory, 1000.0)
    assert (same.do, same.why, same.memory.yielded) == (Do.NOTHING, "chosen_by_hand", "d1 07:00")
    kept = decide(reading, show("d1 07:00", "a.jpg"), memory, 1000.0)
    assert (kept.do, kept.why) == (Do.NOTHING, "showing")
    forced = decide(reading, show("d1 07:00", "b.jpg", by_hand=True), memory, 1000.0)
    assert (forced.do, forced.why) == (Do.SHOW, "showing")
    next_moment = decide(reading, show("d1 12:00", "b.jpg"), memory, 1000.0)
    assert (next_moment.do, next_moment.why) == (Do.SHOW, "showing")


def test_a_named_display_without_content_id_leaves_a_hand_choice_alone():
    memory = Memory(content="x", picture="a.jpg", moment="d1 07:00")
    first = decide(Reading(TvState.ART, content_id="x"), show("d1 07:00", "a.jpg"), memory, 1000.0)
    assert first.memory.named is True
    same = decide(Reading(TvState.ART, content_id=None), show("d1 07:00", "b.jpg"), first.memory, 1060.0)
    assert (same.do, same.why, same.memory.yielded) == (Do.NOTHING, "chosen_by_hand", "d1 07:00")


def test_a_named_display_without_content_id_shows_by_hand_or_in_a_new_moment():
    memory = Memory(content="x", picture="a.jpg", moment="d1 07:00")
    first = decide(Reading(TvState.ART, content_id="x"), show("d1 07:00", "a.jpg"), memory, 1000.0)
    reading = Reading(TvState.ART, content_id=None)
    forced = decide(reading, show("d1 07:00", "b.jpg", by_hand=True), first.memory, 1060.0)
    assert (forced.do, forced.why) == (Do.SHOW, "showing")
    next_moment = decide(reading, show("d1 12:00", "b.jpg"), first.memory, 1060.0)
    assert (next_moment.do, next_moment.why) == (Do.SHOW, "showing")


def test_a_display_that_never_names_its_picture_shows_new_picture_in_same_moment():
    memory = Memory(content="MY_F0001", picture="a.jpg", moment="d1 07:00")
    assert memory.named is False
    reading = Reading(TvState.ART, content_id=None)
    kept = decide(reading, show("d1 07:00", "a.jpg"), memory, 1000.0)
    assert (kept.do, kept.why) == (Do.NOTHING, "showing")
    changed = decide(reading, show("d1 07:00", "b.jpg"), kept.memory, 1060.0)
    assert (changed.do, changed.why) == (Do.SHOW, "showing")
    assert changed.memory.named is False


def test_failed_select_without_content_id_retries_on_next_check():
    room = Room()
    room.tv._read = lambda: Reading(room.tv.state, content_id=None)
    room.check(show("d1 07:00", "a.jpg"))
    orig_select = room.tv._select
    selects = []

    def fail_once(content_id):
        selects.append(content_id)
        if len(selects) == 1:
            raise TvError("select failed")
        return orig_select(content_id)

    room.tv._select = fail_once
    with pytest.raises(TvError, match="select failed"):
        room.check(show("d1 07:00", "b.jpg"))
    room.memory = room.saves[-1]
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and "select" in calls and len(selects) == 2


def test_repeated_select_failures_keep_confirmed_old_picture():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    original = room.memory.content
    orig_select = room.tv._select
    orig_delete = room.tv._delete
    deleted = []
    room.tv._delete = lambda cid: (deleted.append(cid), orig_delete(cid))
    attempts = []

    def fail_twice(content_id):
        attempts.append(content_id)
        if len(attempts) <= 2:
            raise TvError("select failed")
        return orig_select(content_id)

    room.tv._select = fail_twice
    for _ in range(2):
        with pytest.raises(TvError, match="select failed"):
            room.check(show("d1 07:00", "b.jpg"))
        room.memory = room.saves[-1]
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and "select" in calls
    assert original in deleted
    assert room.memory.pending is None
    assert room.memory.content == attempts[-1]


def test_select_failure_without_content_id_deletes_old_picture_on_retry():
    room = Room()
    room.tv._read = lambda: Reading(room.tv.state, content_id=None)
    room.check(show("d1 07:00", "a.jpg"))
    original = room.memory.content
    orig_select = room.tv._select
    orig_delete = room.tv._delete
    deleted = []
    room.tv._delete = lambda cid: (deleted.append(cid), orig_delete(cid))
    failed = False

    def fail_once(content_id):
        nonlocal failed
        if not failed:
            failed = True
            raise TvError("select failed")
        return orig_select(content_id)

    room.tv._select = fail_once
    with pytest.raises(TvError, match="select failed"):
        room.check(show("d1 07:00", "b.jpg"))
    room.memory = room.saves[-1]
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and why != "chosen_by_hand" and "select" in calls
    assert original in deleted
    assert room.memory.pending is None


def test_crash_recovery_deletes_confirmed_old_not_unconfirmed_upload():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    old_id = room.memory.content
    unconfirmed = "MY_F0099"
    room.memory = replace(room.memory, content=unconfirmed, pending=old_id)
    orig_delete = room.tv._delete
    deleted = []
    room.tv._delete = lambda cid: (deleted.append(cid), orig_delete(cid))
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and "select" in calls
    assert old_id in deleted and unconfirmed in deleted
    assert room.memory.pending is None


def test_two_select_failures_then_success_deletes_old_and_stale_uploads():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    original = room.memory.content
    base_items = room.tv.items - {original}
    orig_select = room.tv._select
    orig_delete = room.tv._delete
    deleted = []
    room.tv._delete = lambda cid: (deleted.append(cid), orig_delete(cid))
    attempts = []

    def fail_twice(content_id):
        attempts.append(content_id)
        if len(attempts) <= 2:
            raise TvError("select failed")
        return orig_select(content_id)

    room.tv._select = fail_twice
    for _ in range(2):
        with pytest.raises(TvError, match="select failed"):
            room.check(show("d1 07:00", "b.jpg"))
        room.memory = room.saves[-1]
    assert deleted == []
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing" and "select" in calls
    new_id = attempts[-1]
    assert room.tv.items - base_items == {attempts[0], new_id}
    assert original in deleted and attempts[1] in deleted and attempts[0] not in deleted
    assert room.memory.content == new_id and room.memory.pending is None


def test_check_deletes_confirmed_old_after_stop_before_final_save():
    room = Room()
    room.check(show("d1 07:00", "a.jpg"))
    old_id = room.memory.content
    with room.tv.session():
        new_id = room.tv.upload(b"jpeg")
    room.tv.shown = new_id
    room.memory = replace(room.memory, content=new_id, pending=old_id, picture="a.jpg")
    orig_delete = room.tv._delete
    deleted = []
    room.tv._delete = lambda cid: (deleted.append(cid), orig_delete(cid))
    why, calls = room.check(show("d1 07:00", "b.jpg"))
    assert why == "showing"
    assert "upload" not in calls and "select" not in calls
    assert deleted == [old_id]
    assert room.memory.content == new_id and room.memory.pending is None
    assert room.memory.picture == "b.jpg"
