import threading
import time

import pytest

from wandbild.tv import OutsideSession, TvState
from fake_tv import FakeTv


def test_a_call_outside_a_session_is_refused():
    tv = FakeTv()
    with pytest.raises(OutsideSession):
        tv.read()
    with tv.session():
        assert tv.read().state is TvState.ART
    with pytest.raises(OutsideSession):
        tv.select("SAM-2")


def test_a_session_belongs_to_its_thread():
    tv = FakeTv()
    errors = []
    with tv.session():
        thread = threading.Thread(target=lambda: errors.append(pytest.raises(OutsideSession, tv.read)))
        thread.start()
        thread.join()
    assert errors


def test_two_sessions_on_one_tv_run_one_after_the_other():
    first, second = FakeTv("192.0.2.20"), FakeTv("192.0.2.20")  # two adapter objects, one TV
    order = []

    def hold(tv, name):
        with tv.session():
            order.append(f"{name} in")
            time.sleep(0.05)
            order.append(f"{name} out")

    threads = [threading.Thread(target=hold, args=(first, "a")), threading.Thread(target=hold, args=(second, "b"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert order in (["a in", "a out", "b in", "b out"], ["b in", "b out", "a in", "a out"])


def test_two_tvs_do_not_wait_for_each_other():
    one, other = FakeTv("192.0.2.30"), FakeTv("192.0.2.31")
    with one.session():
        done = threading.Event()

        def use_other():
            with other.session():
                done.set()
        thread = threading.Thread(target=use_other)
        thread.start()
        assert done.wait(1)
        thread.join()
