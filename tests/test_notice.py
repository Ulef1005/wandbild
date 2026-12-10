"""The something-wrong notice (wandbild-private#37): one message per problem, one when it is fixed, nothing twice."""
import json
import logging
import re
import time
import urllib.error
from datetime import datetime, timedelta

import pytest

from wandbild import notice, playlist, store

T0 = datetime(2026, 12, 14, 6, 0, tzinfo=playlist.TZ)
SLOT_START = "2026-12-14T06:00:00+01:00"
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def seeded():
    store.migrate()
    store.seed({"playlists": {"home": playlist.load_sample()},
                "tvs": [{"name": "living room", "address": "192.0.2.10", "model": "QE55LS03B",
                         "adapter": "frame-2022", "resolution": "3840x2160", "playlist": "home"}]})
    return store.tvs()[0]["id"]


def check(tv, at, result="ok", state="art", screen="school-morning", expected="school-morning", slot="Early"):
    store.log(at=at, tv_id=tv, slot=slot, slot_start=SLOT_START, day_type="School day", action="check",
              screen_expected=expected, tv_state=state, tv_screen=screen, result=result)


class Sender:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def __call__(self, text):
        if self.fail:
            raise OSError("network down")
        self.sent.append(text)


class FakeRunner:
    def __init__(self, entries):
        self.entries = entries

    def status(self, now):
        return self.entries


START = T0 - timedelta(days=1)  # the process started long before: past its restart grace


def notifier(tmp_path, sender, now, runner=None):
    return notice.Notifier(sender, tmp_path / "notices.json", runner=runner, clock=lambda: now, started=START)


def minutes(n):
    return T0 + timedelta(minutes=n)


def test_a_healthy_tv_sends_nothing(tmp_path):
    tv = seeded()
    for n in range(0, 20, 5):
        check(tv, minutes(n))
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    assert sender.sent == []


def test_no_answer_for_15_minutes_sends_once_and_fixed_once(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 17):
        check(tv, minutes(n), result="failed", state=None, screen=None)
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    assert sender.sent == ["Wandbild: living room: the TV does not answer, since 06:00."]
    notifier(tmp_path, sender, minutes(17)).tick()  # a new Notifier on the same file: nothing again
    assert len(sender.sent) == 1
    check(tv, minutes(18))
    notifier(tmp_path, sender, minutes(18)).tick()
    assert sender.sent[-1] == "Wandbild, fixed: living room: the TV does not answer."
    notifier(tmp_path, sender, minutes(19)).tick()
    assert len(sender.sent) == 2


def test_no_answer_under_15_minutes_sends_nothing(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 10):
        check(tv, minutes(n), result="failed", state=None, screen=None)
    sender = Sender()
    notifier(tmp_path, sender, minutes(9)).tick()
    assert sender.sent == []


def test_a_tv_that_never_answered_counts_from_its_first_check(tmp_path):
    tv = seeded()
    for n in range(0, 16):
        check(tv, minutes(n), result="failed", state=None, screen=None)
    sender = Sender()
    notifier(tmp_path, sender, minutes(15)).tick()
    assert sender.sent == ["Wandbild: living room: the TV does not answer, since 06:00."]


def test_a_give_up_sends_at_once(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    check(tv, minutes(1), result="failed", state=None, screen=None)
    check(tv, minutes(2), result="mismatch", screen="tv")
    store.log(at=minutes(3), tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
              action="give-up", result="failed", reason="gave up")
    sender = Sender()
    notifier(tmp_path, sender, minutes(3)).tick()
    assert sender.sent == ["Wandbild: living room: Wandbild gave up bringing the TV to the screen planned from 06:00, since 06:01."]


def test_no_checks_for_15_minutes_sends_once(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    assert sender.sent == ["Wandbild: living room: Wandbild has not checked the TV, since 06:00."]


def test_a_mismatch_for_10_minutes_sends_once(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 12):
        check(tv, minutes(n), result="mismatch", screen="art")
    sender = Sender()
    notifier(tmp_path, sender, minutes(11)).tick()
    assert sender.sent == ["Wandbild: living room: the TV does not show school-morning, since 06:01."]


def test_normal_tv_sends_nothing(tmp_path):
    tv = seeded()
    for n in range(0, 20):
        check(tv, minutes(n), result="skipped", state="tv", screen="tv")
    sender = Sender()
    notifier(tmp_path, sender, minutes(19)).tick()
    assert sender.sent == []


def test_an_old_plugin_sends_once_and_an_unconfigured_one_never(tmp_path):
    store.migrate()  # no TV: only the plug-in speaks
    runner = FakeRunner([
        {"name": "hallway", "configured": True, "old": True, "fetched_at": minutes(-90).isoformat(),
         "last_error": "FileNotFoundError: no file", "busy_since": None},
        {"name": "calendars", "configured": False, "old": True, "fetched_at": None, "last_error": None,
         "busy_since": None},
    ])
    sender = Sender()
    notifier(tmp_path, sender, minutes(0), runner).tick()
    assert sender.sent == ["Wandbild: plug-in hallway: its data is old (FileNotFoundError), since 04:30."]


def test_a_failing_sender_is_logged_and_tried_again(tmp_path, caplog):
    tv = seeded()
    check(tv, minutes(0))
    failing = Sender(fail=True)
    with caplog.at_level(logging.WARNING):
        notifier(tmp_path, failing, minutes(16)).tick()
    assert "notice not sent" in caplog.text and not (tmp_path / "notices.json").exists()
    sender = Sender()
    notifier(tmp_path, sender, minutes(17)).tick()
    assert len(sender.sent) == 1


def test_no_message_holds_an_emoji(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    check(tv, minutes(17))
    notifier(tmp_path, sender, minutes(17)).tick()
    assert len(sender.sent) == 2 and not any(EMOJI.search(text) for text in sender.sent)


def test_the_state_file_is_private_and_a_damaged_one_starts_afresh(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    assert (tmp_path / "notices.json").stat().st_mode & 0o777 == 0o600
    (tmp_path / "notices.json").write_text("{broken")
    notifier(tmp_path, sender, minutes(17)).tick()
    assert len(sender.sent) == 2


# --- slice 2: Telegram and the app ------------------------------------------------------------------------------


class Response:
    def __init__(self, body):
        self.body = body

    def read(self, size=-1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_the_bot_api_request_has_the_right_shape():
    seen = []

    def opener(request, timeout):
        seen.append((request, timeout))
        return Response(b'{"ok": true}')

    notice.telegram_sender("123:secret", "42", opener)("Wandbild: test.")
    request, timeout = seen[0]
    assert request.full_url == "https://api.telegram.org/bot123:secret/sendMessage"
    assert request.get_method() == "POST" and timeout == notice.SEND_TIMEOUT
    assert request.data == b"chat_id=42&text=Wandbild%3A+test."


def test_a_failed_send_never_names_the_token(tmp_path, caplog):
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    send = notice.telegram_sender("123:secret", "42", opener)
    with pytest.raises(RuntimeError) as raised:
        send("x")
    assert "secret" not in str(raised.value) and "401" in str(raised.value)
    tv = seeded()
    check(tv, minutes(0))
    with caplog.at_level(logging.DEBUG):
        notice.Notifier(send, tmp_path / "n.json", started=START, clock=lambda: minutes(16)).tick()
    assert "secret" not in caplog.text and "notice not sent" in caplog.text


def test_a_not_ok_answer_is_a_failure():
    send = notice.telegram_sender("t", "42", lambda request, timeout: Response(b'{"ok": false}'))
    with pytest.raises(RuntimeError):
        send("x")


def test_nothing_starts_without_the_telegram_settings(monkeypatch):
    from fastapi.testclient import TestClient
    from wandbild.app import app
    assert notice.from_env() is None
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    assert notice.from_env() is None
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    assert notice.from_env() is not None
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    with TestClient(app):
        assert not any(t.name == "wandbild-notice" for t in __import__("threading").enumerate())


def test_the_app_starts_and_stops_the_notice(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from wandbild.app import app
    seeded()
    sender = Sender(fail=True)
    made = notice.Notifier(sender, tmp_path / "n.json")
    monkeypatch.setattr(app.state, "notifier", made, raising=False)
    with TestClient(app):
        assert made._thread.is_alive()
    assert not made._thread.is_alive()


def test_the_engine_rows_are_written_while_the_sender_raises(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    notice.Notifier(Sender(fail=True), tmp_path / "n.json", started=START, clock=lambda: minutes(16)).tick()
    check(tv, minutes(17))
    with store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM log WHERE action='check'").fetchone()[0] == 2


# --- review round 1 -----------------------------------------------------------------------------------------------


def test_a_problem_getting_worse_is_never_called_fixed(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 16):
        check(tv, minutes(n), result="failed", state=None, screen=None)
    sender = Sender()
    notifier(tmp_path, sender, minutes(15)).tick()
    store.log(at=minutes(16), tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
              action="give-up", result="failed", reason="gave up")
    check(tv, minutes(16), result="failed", state=None, screen=None)
    notifier(tmp_path, sender, minutes(16)).tick()
    assert len(sender.sent) == 2 and not any("fixed" in text for text in sender.sent)
    assert "gave up" in sender.sent[1]


def test_a_slow_check_interval_is_no_problem(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notice.Notifier(sender, tmp_path / "n.json", started=START, clock=lambda: minutes(29), check_every=lambda: 1800).tick()
    assert sender.sent == []


def test_a_state_file_that_cannot_be_written_still_sends_nothing_twice(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    (tmp_path / "ro").mkdir()
    (tmp_path / "ro").chmod(0o500)
    sender = Sender()
    made = notice.Notifier(sender, tmp_path / "ro" / "n.json", started=START, clock=lambda: minutes(16))
    try:
        made.tick()
        made.tick()
    finally:
        (tmp_path / "ro").chmod(0o700)
    assert len(sender.sent) == 1


def test_a_tv_never_checked_is_said_after_15_minutes(tmp_path):
    seeded()
    clock = [T0]
    sender = Sender()
    made = notice.Notifier(sender, tmp_path / "n.json", clock=lambda: clock[0])
    made.tick()
    clock[0] = minutes(15)
    made.tick()
    assert sender.sent == ["Wandbild: living room: Wandbild has never checked the TV, since 06:00."]


def test_a_failing_sender_warns_once_per_kind(tmp_path, caplog):
    tv = seeded()
    check(tv, minutes(0))
    made = notice.Notifier(Sender(fail=True), tmp_path / "n.json", started=START, clock=lambda: minutes(16))
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            made.tick()
    assert caplog.text.count("notice not sent") == 1


@pytest.mark.parametrize("body", [b"null", b"[]", b'"x"', b'{"ok": "yes"}'])
def test_an_answer_that_is_not_ok_is_a_runtime_error(body):
    send = notice.telegram_sender("t", "42", lambda request, timeout: Response(body))
    with pytest.raises(RuntimeError):
        send("x")


def test_the_first_pass_waits_and_start_is_not_doubled(tmp_path):
    made = notice.Notifier(Sender(), tmp_path / "n.json")
    calls = []
    made.tick = lambda: calls.append(1)
    made.start(every=0.5)
    first = made._thread
    made.start(every=0.5)
    time.sleep(0.2)
    assert made._thread is first and calls == []  # the first pass waits one interval
    time.sleep(0.5)
    made.stop()
    assert calls


# --- review round 2 -----------------------------------------------------------------------------------------------


def test_a_tv_going_silent_after_a_mismatch_is_not_fixed(tmp_path):
    tv = seeded()
    for n in range(0, 12):
        check(tv, minutes(n), result="mismatch", screen="art")
    sender = Sender()
    notifier(tmp_path, sender, minutes(11)).tick()
    check(tv, minutes(12), result="failed", state=None, screen=None)
    notifier(tmp_path, sender, minutes(12)).tick()
    assert len(sender.sent) == 1 and "does not show" in sender.sent[0]
    check(tv, minutes(13))
    notifier(tmp_path, sender, minutes(13)).tick()
    assert sender.sent[1].startswith("Wandbild, fixed:")


def test_a_failure_inside_wandbild_is_not_the_tv(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 17):
        store.log(at=minutes(n), tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
                  action="check", screen_expected="school-morning", result="failed",
                  reason="RuntimeError: chromium failed")
    sender = Sender()
    notifier(tmp_path, sender, minutes(17)).tick()
    assert sender.sent == ["Wandbild: living room: Wandbild cannot check the TV (RuntimeError), since 06:01."]


def test_an_unpaired_tv_is_named_so(tmp_path):
    tv = seeded()
    for n in range(0, 16):
        check(tv, minutes(n), result="failed", state="unknown", screen="unknown")
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()
    assert sender.sent == ["Wandbild: living room: Wandbild cannot read the TV (it does not answer, or is not paired), since 06:00."]


def test_a_restart_sends_nothing_during_its_grace(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    check(tv, minutes(40), result="failed", state=None, screen=None)  # the app was down 06:01 to 06:40
    sender = Sender()
    notice.Notifier(sender, tmp_path / "n.json", clock=lambda: minutes(41), started=minutes(39)).tick()
    assert sender.sent == []


def test_no_answer_needs_a_failed_newest_check(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notice.Notifier(sender, tmp_path / "n.json", started=START, clock=lambda: minutes(20),
                    check_every=lambda: 600).tick()
    assert sender.sent == []


def test_from_env_follows_what_the_process_runs(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.delenv("APP_ENGINE", raising=False)
    monkeypatch.delenv("APP_PLUGINS", raising=False)
    made = notice.from_env(runner=object())
    assert made.tvs is False and made.runner is None
    monkeypatch.setenv("APP_ENGINE", "1")
    monkeypatch.setenv("APP_PLUGINS", "1")
    monkeypatch.setenv("APP_CHECK_INTERVAL", "600")
    runner = object()
    made = notice.from_env(runner=runner)
    assert made.tvs is True and made.runner is runner and made.check_every() == 600


def test_a_stopped_notifier_sends_no_more(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    for n in range(1, 17):
        check(tv, minutes(n), result="failed", state=None, screen=None)
    sender = Sender()
    made = notifier(tmp_path, sender, minutes(17))
    made._stopping.set()
    made.tick()
    assert sender.sent == []


def test_a_give_up_in_the_next_slot_is_not_sent_again(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    check(tv, minutes(1), result="failed", state=None, screen=None)
    store.log(at=minutes(3), tv_id=tv, slot="Early", slot_start=SLOT_START, day_type="School day",
              action="give-up", result="failed", reason="gave up")
    sender = Sender()
    notifier(tmp_path, sender, minutes(3)).tick()
    check(tv, minutes(121), result="failed", state=None, screen=None, slot="Day")
    store.log(at=minutes(135), tv_id=tv, slot="Day", slot_start="2026-12-14T08:00:00+01:00", day_type="School day",
              action="give-up", result="failed", reason="gave up")
    notifier(tmp_path, sender, minutes(135)).tick()
    assert len(sender.sent) == 1


def test_after_a_restart_an_old_ok_check_is_not_fixed(tmp_path):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    notifier(tmp_path, sender, minutes(16)).tick()  # "has not checked", saved
    restarted = notice.Notifier(sender, tmp_path / "notices.json", clock=lambda: minutes(21), started=minutes(20))
    restarted.tick()
    assert len(sender.sent) == 1  # the newest check is the old ok from before the restart: not proof
    check(tv, minutes(22))
    notice.Notifier(sender, tmp_path / "notices.json", clock=lambda: minutes(22), started=minutes(20)).tick()
    assert sender.sent[-1] == "Wandbild, fixed: living room: Wandbild has not checked the TV."


def test_a_mismatch_counts_only_from_the_restart(tmp_path):
    tv = seeded()
    check(tv, minutes(0), result="mismatch", screen="tv")
    check(tv, minutes(31), result="mismatch", screen="tv")
    sender = Sender()
    notice.Notifier(sender, tmp_path / "notices.json", clock=lambda: minutes(35), started=minutes(30)).tick()
    assert sender.sent == []  # 5 minutes seen since the restart, not 35


def test_one_broken_tv_does_not_silence_another(tmp_path, monkeypatch):
    tv = seeded()
    check(tv, minutes(0))
    real = store.tv_status
    calls = []

    def flaky(tv_id, *a, **k):
        calls.append(tv_id)
        if len(calls) == 1:
            raise RuntimeError("one bad read")
        return real(tv_id, *a, **k)
    monkeypatch.setattr(store, "tv_status", flaky)
    runner = FakeRunner([{"name": "weather", "configured": True, "old": True, "fetched_at": None,
                          "last_error": "could not reach /home/user/secret path"}, {"name": "broken"}])
    sender = Sender()
    notifier(tmp_path, sender, minutes(16), runner=runner).tick()
    assert sender.sent == ["Wandbild: plug-in weather: its data is old, since an unknown time."]


def test_unreadable_counts_only_from_the_restart(tmp_path):
    tv = seeded()
    check(tv, minutes(0), result="failed", state="unknown", screen="unknown")
    check(tv, minutes(41), result="failed", state="unknown", screen="unknown")
    sender = Sender()
    notice.Notifier(sender, tmp_path / "notices.json", clock=lambda: minutes(41), started=minutes(40)).tick()
    assert sender.sent == []


def test_an_unread_problem_is_not_called_fixed(tmp_path, monkeypatch):
    tv = seeded()
    check(tv, minutes(0))
    sender = Sender()
    runner = FakeRunner([{"name": "weather", "configured": True, "old": True, "fetched_at": None}])
    notifier(tmp_path, sender, minutes(16), runner=runner).tick()
    assert len(sender.sent) == 2  # not checking, and the old plug-in

    def broken(*a, **k):
        raise RuntimeError("database locked")
    monkeypatch.setattr(store, "tv_status", broken)
    notifier(tmp_path, sender, minutes(17), runner=FakeRunner([{"name": "weather"}, None])).tick()
    assert len(sender.sent) == 2  # neither the TV nor the plug-in was read: no "fixed"


def test_one_failing_calendar_sends_once_and_fixed_once(tmp_path):
    store.migrate()

    def entry(failing):
        return {"name": "calendars", "configured": True, "old": False, "fetched_at": minutes(0).isoformat(),
                "last_error": None, "busy_since": None, "failing": failing}
    late = {"name": "familie", "fetched_at": minutes(-13 * 60).isoformat(), "error": "OSError", "old": True}
    fresh = dict(late, old=False)
    sender = Sender()
    notifier(tmp_path, sender, minutes(0), FakeRunner([entry([fresh])])).tick()
    assert sender.sent == []  # failing, but not yet twice the interval
    notifier(tmp_path, sender, minutes(1), FakeRunner([entry([late])])).tick()
    notifier(tmp_path, sender, minutes(2), FakeRunner([entry([late])])).tick()
    assert sender.sent == ["Wandbild: plug-in calendars: familie does not answer (OSError), since 13.12. 17:00."]
    notifier(tmp_path, sender, minutes(3), FakeRunner([entry([])])).tick()
    assert sender.sent[-1] == "Wandbild, fixed: plug-in calendars: familie does not answer (OSError)."


def test_a_failing_calendar_of_an_old_plugin_stays_listed_and_its_text_is_the_kind_only(tmp_path):
    store.migrate()
    part = {"name": "familie", "fetched_at": None, "error": "free text: http://secret", "old": True}
    runner = FakeRunner([{"name": "calendars", "configured": True, "old": True, "fetched_at": None,
                          "last_error": "OSError: x", "busy_since": None, "failing": [part]}])
    sender = Sender()
    notifier(tmp_path, sender, minutes(0), runner).tick()
    assert sender.sent == ["Wandbild: plug-in calendars: its data is old (OSError), since an unknown time.",
                           "Wandbild: plug-in calendars: familie does not answer, since an unknown time."]
