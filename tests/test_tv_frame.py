"""The 2022 Frame adapter (wandbild-private#15 slice 5) against a stand-in for samsungframetv; the live checks are wandbild-private#53's."""
import asyncio
import errno
import sys
import types

import pytest

from wandbild import tv_frame
from wandbild.tv import OutsideSession, TvError, TvState
from wandbild.tv_frame import FrameAdapter2022

ROW = {"id": 1, "name": "living room", "address": "192.0.2.10", "adapter": "frame-2022"}


class Art:
    made = []

    def __init__(self, host, port, token_file, name, timeout):
        self.host, self.port, self.token_file, self.name = host, port, token_file, name
        self.power, self.current, self.calls, self.slow, self.fail = "art", {"content_id": "SAM-1"}, [], set(), set()
        self.closed = False
        Art.made.append(self)

    async def _step(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        if name in self.slow:
            await asyncio.sleep(5)
        if name in self.fail:
            raise ConnectionError(f"{name} broke")

    async def get_power_state(self, ip):
        await self._step("get_power_state", ip)
        return self.power

    async def get_current(self):
        await self._step("get_current")
        return self.current

    async def upload(self, data, **kwargs):
        await self._step("upload", len(data), **kwargs)
        return "MY_F0042"

    async def select_image(self, content_id, show=True):
        await self._step("select_image", content_id, show=show)

    async def delete(self, content_id):
        await self._step("delete", content_id)

    async def close(self):
        self.closed = True

    give = "art-secret"

    async def pair(self, timeout):
        await self._step("pair", timeout=timeout)
        if Art.give is None:
            raise ConnectionError("no Allow")
        with open(self.token_file, "w") as handle:
            handle.write(Art.give)


class Ip:
    give = "ip-secret"  # the token the stand-in TV hands out; None: the person did not press Allow

    def __init__(self, host, token_file):
        self.host, self.token_file, self.calls = host, token_file, []

    async def async_pair(self):
        if Ip.give is None:
            raise ConnectionError("no Allow")
        with open(self.token_file, "w") as handle:
            handle.write(Ip.give)

    async def async_call(self, name, *args):
        self.calls.append(name)


@pytest.fixture
def library(monkeypatch):
    Art.made = []
    package = types.ModuleType("samsungframetv")
    art = types.ModuleType("samsungframetv.async_art")
    ip = types.ModuleType("samsungframetv.ipcontrol")
    art.SamsungTVAsyncArt, ip.SamsungTVAsyncIPControl = Art, Ip
    for name, module in (("samsungframetv", package), ("samsungframetv.async_art", art),
                         ("samsungframetv.ipcontrol", ip)):
        monkeypatch.setitem(sys.modules, name, module)
    return Art.made


@pytest.fixture
def paired(tmp_path):
    for name in ("tv-1.token", "tv-1.ip.token"):
        (tmp_path / name).write_text("x")
    return FrameAdapter2022(ROW, tmp_path, timeout=0.2, upload_timeout=0.2)


def test_an_unpaired_tv_is_never_connected(tmp_path, library):
    (tmp_path / "tv-1.token").write_text("x")  # the art token alone is not enough
    adapter = FrameAdapter2022(ROW, tmp_path)
    with adapter.session():
        assert adapter.read().state is TvState.UNKNOWN
        with pytest.raises(TvError, match="not paired"):
            adapter.upload(b"jpeg")
    assert library == []


def test_the_session_connects_once_with_the_tokens(paired, library, tmp_path):
    with paired.session():
        paired.read()
        paired.read()
    assert len(library) == 1
    art = library[0]
    assert (art.host, art.port, art.name, art.token_file) == ("192.0.2.10", 8002, "Wandbild", str(tmp_path / "tv-1.token"))
    assert art.closed and paired._loop is None


@pytest.mark.parametrize("power, state", [("standby", TvState.OFF), ("tv", TvState.TV), ("art", TvState.ART),
                                          ("off", TvState.UNKNOWN), ("on", TvState.UNKNOWN), (None, TvState.UNKNOWN)])
def test_the_power_state_maps_to_a_tv_state(paired, library, power, state):
    with paired.session():
        library[0].power = power
        reading = paired.read()
    assert reading.state is state
    assert reading.content_id == ("SAM-1" if state is TvState.ART else None)


@pytest.mark.parametrize("broken", ["fail", "slow"])
def test_a_failed_or_slow_read_is_unknown(paired, library, broken):
    with paired.session():
        getattr(library[0], broken).add("get_power_state")
        assert paired.read().state is TvState.UNKNOWN


def test_upload_select_and_power(paired, library):
    with paired.session():
        assert paired.upload(b"j" * 10) == "MY_F0042"
        paired.select("MY_F0042")
        paired.screen_off()
        paired.screen_on()
    art = library[0]
    assert art.calls[0] == ("upload", (10,), {"matte": "none", "portrait_matte": "none", "file_type": "jpg",
                                              "timeout": 0.2})
    assert art.calls[1] == ("select_image", ("MY_F0042",), {"show": True})
    ip = paired._ip or None
    assert ip is None  # closed with the session
    assert "set_artmode" not in str(art.calls)


def test_the_screen_goes_off_and_on_over_ip_control(paired, library):
    with paired.session():
        ip = paired._ip
        paired.screen_off()
        paired.screen_on()
    assert ip.calls == ["power_off", "power_on"]


def test_only_our_own_pictures_are_deleted(paired, library):
    with paired.session():
        with pytest.raises(TvError, match="not one of our uploads"):
            paired.delete("SAM-S1113101")
        paired.delete("MY_F0042")
    assert [call[0] for call in library[0].calls] == ["delete"]


@pytest.mark.parametrize("broken", ["fail", "slow"])
def test_a_failed_or_slow_call_is_a_tv_error(paired, library, broken):
    with paired.session():
        getattr(library[0], broken).add("select_image")
        with pytest.raises(TvError):
            paired.select("MY_F0042")
    assert library[0].closed


def test_calls_outside_a_session_are_refused(paired, library):
    with pytest.raises(OutsideSession):
        paired.read()


def test_the_factory_picks_the_adapter_by_name():
    assert isinstance(tv_frame.factory(ROW), FrameAdapter2022)
    with pytest.raises(TvError, match="no adapter"):
        tv_frame.factory({**ROW, "adapter": "frame-2024"})


def test_a_nested_session_keeps_the_outer_one(paired, library):
    with paired.session():
        with paired.session():
            paired.read()
        assert paired.read().state is TvState.ART
    assert len(library) == 1 and library[0].closed


@pytest.mark.parametrize("power, current", [(["art"], {}), ("art", ["SAM-1"]), ("art", None)])
def test_an_odd_answer_is_read_without_failing(paired, library, power, current):
    with paired.session():
        library[0].power, library[0].current = power, current
        reading = paired.read()
    assert reading.content_id is None


# --- pairing (wandbild-private#53 slice 2) -------------------------------------------------------------------------------------

@pytest.fixture
def allow(monkeypatch):
    monkeypatch.setattr(Ip, "give", "ip-secret")
    monkeypatch.setattr(Art, "give", "art-secret")


def test_pairing_writes_both_tokens_0600(tmp_path, library, allow):
    tv_frame.pair(ROW, tmp_path / "state", wait=0.5)
    for name, value in (("tv-1.ip.token", "ip-secret"), ("tv-1.token", "art-secret")):
        path = tmp_path / "state" / name
        assert path.read_text() == value and path.stat().st_mode & 0o777 == 0o600
    assert FrameAdapter2022(ROW, tmp_path / "state").paired() and library[0].closed
    assert not list((tmp_path / "state").glob(".*part"))


def test_a_refused_art_pairing_keeps_no_art_token(tmp_path, library, allow, monkeypatch):
    monkeypatch.setattr(Art, "give", None)
    with pytest.raises(TvError, match="art channel"):
        tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert (tmp_path / "tv-1.ip.token").is_file() and not (tmp_path / "tv-1.token").exists()
    assert not FrameAdapter2022(ROW, tmp_path).paired() and not list(tmp_path.glob(".*part"))
    monkeypatch.setattr(Art, "give", "art-secret")  # a second run asks only for the missing one
    tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert (tmp_path / "tv-1.ip.token").read_text() == "ip-secret" and FrameAdapter2022(ROW, tmp_path).paired()


def test_an_empty_answer_is_not_a_token(tmp_path, library, allow, monkeypatch):
    monkeypatch.setattr(Ip, "give", "")
    with pytest.raises(TvError, match="no token"):
        tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert not (tmp_path / "tv-1.ip.token").exists()


def test_the_cli_never_prints_a_token(tmp_path, library, allow, monkeypatch, capsys):
    monkeypatch.setattr(tv_frame.store, "tvs", lambda: [ROW])
    monkeypatch.setattr(tv_frame.store, "migrate", lambda: None)
    monkeypatch.setattr(tv_frame.store, "state_dir", lambda: tmp_path)
    assert tv_frame.main(["pair", "living room"]) == 0
    assert tv_frame.main(["pair", "kitchen"]) == 2
    out = capsys.readouterr()
    assert "secret" not in out.out + out.err and "paired" in out.out


def test_an_empty_token_file_is_not_paired_and_is_paired_again(tmp_path, library, allow):
    (tmp_path / "tv-1.ip.token").write_text("")
    (tmp_path / "tv-1.token").write_text("x")
    assert not FrameAdapter2022(ROW, tmp_path).paired()
    tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert (tmp_path / "tv-1.ip.token").read_text() == "ip-secret" and (tmp_path / "tv-1.token").read_text() == "x"


def test_a_library_error_text_is_never_printed(tmp_path, library, allow, monkeypatch):
    async def leaky(self):
        raise ValueError("token ip-secret rejected")
    monkeypatch.setattr(Ip, "async_pair", leaky)
    with pytest.raises(TvError) as caught:
        tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert "secret" not in str(caught.value) and "ValueError" in str(caught.value)


def test_an_interrupt_leaves_no_part_file(tmp_path, library, allow, monkeypatch):
    async def interrupted(self):
        with open(self.token_file, "w") as handle:
            handle.write("ip-secret")
        raise KeyboardInterrupt
    monkeypatch.setattr(Ip, "async_pair", interrupted)
    with pytest.raises(KeyboardInterrupt):
        tv_frame.pair(ROW, tmp_path, wait=0.5)
    assert not list(tmp_path.glob(".*part")) and not (tmp_path / "tv-1.ip.token").exists()


def test_a_second_run_at_once_is_refused(tmp_path, library, allow):
    import fcntl
    import os
    tmp_path.mkdir(exist_ok=True)
    held = os.open(tmp_path / ".tv-1.pairing", os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    try:
        with pytest.raises(TvError, match="another pairing"):
            tv_frame.pair(ROW, tmp_path, wait=0.5)
    finally:
        os.close(held)


def test_another_adapter_is_not_paired(tmp_path, library):
    with pytest.raises(TvError, match="only frame-2022"):
        tv_frame.pair({**ROW, "adapter": "frame-2024"}, tmp_path)


def test_the_cli_reports_an_unreadable_store(monkeypatch, capsys):
    def broken():
        raise OSError("unable to open database file")
    monkeypatch.setattr(tv_frame.store, "migrate", broken)
    assert tv_frame.main(["pair", "living room"]) == 2 and "cannot read the store" in capsys.readouterr().err


def test_no_allow_in_time_cancels_the_step_and_closes_the_art_channel(tmp_path, library, allow, monkeypatch):
    (tmp_path / "tv-1.ip.token").write_text("ip")

    async def slow(self, timeout):
        await asyncio.sleep(5)
    monkeypatch.setattr(Art, "pair", slow)
    with pytest.raises(TvError, match="no Allow within"):
        tv_frame.pair(ROW, tmp_path, wait=0.1, timeout=0.1)
    assert library[0].closed and not (tmp_path / "tv-1.token").exists()


def test_a_socket_timeout_names_its_type(tmp_path, library, allow, monkeypatch):
    async def socket_timeout(self):
        raise TimeoutError("timed out")
    monkeypatch.setattr(Ip, "async_pair", socket_timeout)
    with pytest.raises(TvError, match="IP control: TimeoutError"):
        tv_frame.pair(ROW, tmp_path, wait=0.5)


def test_a_lock_error_is_not_a_second_run(tmp_path, library, allow, monkeypatch):
    def nolock(*_args):
        raise OSError(errno.ENOLCK, "No locks available")
    monkeypatch.setattr(tv_frame.fcntl, "flock", nolock)
    with pytest.raises(TvError, match="cannot lock"):
        tv_frame.pair(ROW, tmp_path, wait=0.5)


def test_ctrl_c_during_the_wait_closes_the_art_channel(tmp_path, library, allow, monkeypatch):
    (tmp_path / "tv-1.ip.token").write_text("ip")

    async def waits(self, timeout):
        asyncio.get_running_loop().call_later(0.05, _interrupt)
        await asyncio.sleep(5)
    monkeypatch.setattr(Art, "pair", waits)
    with pytest.raises(KeyboardInterrupt):
        tv_frame.pair(ROW, tmp_path, wait=1, timeout=0.5)
    assert library[0].closed and not list(tmp_path.glob(".*part"))


def _interrupt():
    raise KeyboardInterrupt  # raised by the loop out of run_until_complete, as a signal would be
