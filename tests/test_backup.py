"""A backup holds everything, a restore brings it back, and no wrong file changes anything."""
import hashlib
import io
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from pictures import jpeg
from test_app import app, door  # noqa: F401 - fixtures
from wandbild import auth, backup, db, intake, library, secrets
from wandbild.__main__ import _backup, main

PASSWORD = "a long one"


@pytest.fixture
def house(home):
    """A house with two pictures, a paired TV, a secret and an own add-on."""
    auth.set_password(PASSWORD)
    for colour in ("navy", "red"):
        library.add(jpeg(colour), f"{colour}.jpg", tags=["sea"])
    secrets.put("card-1-key", "very secret")
    (home / "tv-1.token").write_text("paired")
    (home / "plugins").mkdir()
    (home / "plugins" / "mine.py").write_text("print('hello')\n")
    (home / "app.log").write_text("not in a backup")
    return home


def made() -> bytes:
    return b"".join(backup.write())


def names(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {item.name: tar.extractfile(item).read() for item in tar}


def built(files: dict[str, bytes], kind=tarfile.REGTYPE) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.type = len(data) if kind == tarfile.REGTYPE else 0, kind
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def listed(files: dict[str, bytes], **more) -> bytes:
    """The files with a list that fits them, as somebody would make who changes a backup by hand."""
    about = json.loads(files.pop(backup.LIST)) | {"files": {name: [len(data), hashlib.sha256(data).hexdigest()] for name, data in files.items()}} | more
    return built(files | {backup.LIST: json.dumps(about).encode()})


def state(folder: Path) -> dict:
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*")
            if path.is_file() and not path.name.endswith(("-wal", "-shm"))}


def test_everything_comes_back_in_an_empty_house(house, tmp_path_factory, monkeypatch):
    auth.new_session()
    data = made()
    inside = names(data)
    assert "app.log" not in inside and list(inside)[-1] == backup.LIST
    empty = tmp_path_factory.mktemp("empty")
    monkeypatch.setenv("APP_STATE", str(empty))
    db.migrate()
    auth.set_password("another one")
    before = state(empty)
    found = backup.check(io.BytesIO(data))
    assert (found["pictures"], found["add_ons"]) == (2, 1)
    assert {name: content for name, content in state(empty).items() if not name.startswith("restore/")} == before
    backup.accept(found["id"])
    assert backup.finish() is True
    db.migrate()
    assert {picture["title"] for picture in library.find()} == {"navy", "red"}
    assert all(library.file_of(picture["sha"], small).is_file() for picture in library.find() for small in (True, False))
    assert secrets.get("card-1-key") == "very secret"
    assert (empty / "tv-1.token").read_text() == "paired"
    assert auth._right(PASSWORD) and not auth._right("another one")
    with db.connect() as c:
        assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    assert not (empty / "plugins" / "mine.py").exists(), "a program is never put to work by a restore"
    assert (empty / "restored-add-ons/plugins/mine.py").is_file()
    assert (empty / "before-restore" / db.FILE).is_file() and not (empty / "restore").exists()
    assert all(path.stat().st_mode & 0o077 == 0 for path in empty.rglob("*") if path.is_file() and path.name != "app.log")
    assert backup.finish() is False


def test_a_second_restore_keeps_the_add_on_that_waits(house):
    def restore() -> None:
        backup.accept(backup.check(io.BytesIO(made()))["id"])
        assert backup.finish() is True
        db.migrate()

    waiting = house / "restored-add-ons/plugins"
    restore()
    first = (waiting / "mine.py").read_bytes()
    restore()
    assert [path.name for path in waiting.iterdir()] == ["mine.py"], "the same file waits only once"
    (waiting / "mine.py").write_bytes(first + b"# changed by hand\n")
    restore()
    assert (waiting / "mine.py").read_bytes() == first + b"# changed by hand\n"
    assert (waiting / "mine_2.py").read_bytes() == first


def test_a_backup_while_pictures_come_and_go(house):
    gone = library.find()[0]
    parts = backup.write()
    data = next(parts)
    library.remove([gone["id"]])
    library.add(jpeg("green"), "green.jpg")
    data += b"".join(parts)
    found = backup.check(io.BytesIO(data))
    assert found["pictures"] == 2
    with closing(sqlite3.connect(house / "restore/new" / db.FILE)) as c:
        assert {title for title, in c.execute("SELECT title FROM pictures")} == {"green", {"navy": "red", "red": "navy"}[gone["title"]]}


def test_no_wrong_file_changes_anything(house):
    good = made()
    files = names(good)
    database = files[db.FILE]
    picture = next(name for name in files if backup.PICTURE.fullmatch(name))

    def altered(sql: str) -> bytes:
        path = house.parent / "altered.db"
        path.write_bytes(database)
        with closing(sqlite3.connect(path)) as c:
            c.executescript(sql)
        return path.read_bytes()

    less = {name: data for name, data in files.items() if name != picture}
    wrong = {
        "nothing": b"", "a picture": jpeg(), "half": good[:len(good) // 2], "without its end": good[:-3000],
        "outside": listed(files | {"../evil.py": b"x"}), "absolute": listed(files | {"/etc/evil": b"x"}),
        "deeper": listed(files | {"plugins/../../evil.py": b"x"}), "foreign": listed(files | {"app.log": b"x"}),
        "a link": built({"tv-1.token": b""}, tarfile.SYMTYPE), "a hard link": built({"tv-1.token": b""}, tarfile.LNKTYPE),
        "no list": built({name: data for name, data in files.items() if name != backup.LIST}),
        "a false list": built(less | {backup.LIST: files[backup.LIST]}),
        "a missing picture": listed(dict(less)),
        "a damaged picture": listed(files | {picture: b"<html>"}),
        "a newer version": listed(dict(files), schema=len(db.STEPS) + 1),
        "a newer format": listed(dict(files), format=2),
        "another app": listed(dict(files), app="else"),
        "no database": listed(files | {db.FILE: b"SQLite format 3\0" + b"x" * 5000}),
        "a trigger": listed(files | {db.FILE: altered("CREATE TRIGGER t AFTER INSERT ON sessions BEGIN DELETE FROM pictures; END")}),
        "a newer database": listed(files | {db.FILE: altered(f"PRAGMA user_version={len(db.STEPS) + 1}")}),
        "a foreign picture name": listed(files | {db.FILE: altered("UPDATE pictures SET sha='../../x' WHERE id=1")}),
        "one wrong byte": good.replace(files[picture], files[picture][:200] + bytes([files[picture][200] ^ 1]) + files[picture][201:]),
        "half a picture": listed(files | {picture: files[picture][:-40]}),
        "a password nobody has": listed(files | {db.FILE: altered("UPDATE settings SET value='not-json' WHERE key='password'")}),
        "an empty password": listed(files | {db.FILE: altered("UPDATE settings SET value='\"$\"' WHERE key='password'")}),
        "no key": listed({name: data for name, data in files.items() if name != backup.KEY}),
        "a broken key": listed(files | {backup.KEY: b"x"}),
        "no password": listed(files | {db.FILE: altered("DELETE FROM settings WHERE key='password'")}),
    }
    before = state(house)
    for what, data in wrong.items():
        with pytest.raises(backup.Wrong):
            backup.check(io.BytesIO(data))
            pytest.fail(f"{what} was accepted")
        assert state(house) == before, what
        with pytest.raises(backup.Wrong):
            backup.accept(backup._checked)
    assert backup.finish() is False
    assert backup.check(io.BytesIO(good))["pictures"] == 2


def test_an_upload_in_the_smallest_pieces_is_whole(house):
    pipe, data = backup.Pipe(), made()

    def send():
        for start in range(0, len(data), 777):
            pipe.give(data[start:start + 777])
        pipe.give(None)
    thread = threading.Thread(target=send, daemon=True)
    thread.start()
    assert backup.check(pipe)["pictures"] == 2
    thread.join(10)
    assert not thread.is_alive()


def test_old_sessions_and_removed_pictures_do_not_come_back(house):
    files = names(made())
    path = house.parent / "with-session.db"
    path.write_bytes(files[db.FILE])
    with closing(sqlite3.connect(path)) as c:
        marks = ",".join("9999999999" for _ in c.execute("PRAGMA table_info(sessions)"))
        c.execute(f"INSERT INTO sessions VALUES ({marks})")
        c.commit()
    extra = f"pictures/{'a' * 64}.jpg"
    backup.check(io.BytesIO(listed(files | {db.FILE: path.read_bytes(), extra: jpeg()})))
    assert not (house / "restore/new" / extra).exists()
    with closing(sqlite3.connect(house / "restore/new" / db.FILE)) as c:
        assert c.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def _corrupt_jpeg(raw: bytes) -> bytes:
    """Corrupt the first DHT bit-count table so headers open as JPEG while a full decode fails."""
    pos = 2
    while pos + 4 <= len(raw) and raw[pos:pos + 2] != b"\xff\xc4":
        pos += 2 + int.from_bytes(raw[pos + 2:pos + 4], "big")
    assert raw[pos:pos + 2] == b"\xff\xc4"
    return raw[:pos + 5] + b"\xff" * 16 + raw[pos + 21:]


def test_a_picture_with_a_corrupt_middle_is_refused(house):
    files = names(made())
    picture = next(name for name in files if backup.PICTURE.fullmatch(name) and not name.endswith(".thumb.jpg"))
    raw = files[picture]
    corrupt = _corrupt_jpeg(raw)
    assert corrupt.startswith(b"\xff\xd8\xff") and corrupt.endswith(b"\xff\xd9") and len(corrupt) == len(raw)
    with Image.open(io.BytesIO(corrupt)) as image:
        assert image.format == "JPEG"
        with pytest.raises(OSError):
            image.load()
    before = state(house)
    with pytest.raises(backup.Wrong, match="damaged"):
        backup.check(io.BytesIO(listed(files | {picture: corrupt})))
    assert state(house) == before
    with pytest.raises(backup.Wrong, match="damaged"):
        backup.check(io.BytesIO(listed(files | {picture: raw[:-2]})))  # without its end marker


def test_damaged_picture_in_child_is_refused(house, tmp_path_factory):
    folder = tmp_path_factory.mktemp("set")
    (folder / "a.jpg").write_bytes(jpeg())
    intake.check_folder(folder)
    for bad in (_corrupt_jpeg(jpeg()), jpeg()[:-2], b"<html>"):
        (folder / "b.jpg").write_bytes(bad)
        with pytest.raises(intake.Refused, match="damaged"):
            intake.check_folder(folder)


def test_jpeg_with_trailing_zero_bytes_is_accepted(tmp_path_factory):
    folder = tmp_path_factory.mktemp("padded")
    (folder / "padded.jpg").write_bytes(jpeg() + b"\x00" * 16)
    intake.check_folder(folder)
    (folder / "truncated.jpg").write_bytes(jpeg()[:-2])
    with pytest.raises(intake.Refused, match="damaged"):
        intake.check_folder(folder)


def test_check_folder_timeout_grows_with_pictures(tmp_path_factory, monkeypatch):
    one = tmp_path_factory.mktemp("one")
    (one / "0.jpg").write_bytes(jpeg())
    many = tmp_path_factory.mktemp("many")
    for i in range(10):
        (many / f"{i}.jpg").write_bytes(jpeg())
    timeouts = []

    def fake_run(args, data=None, timeout=intake.TIMEOUT):
        timeouts.append(timeout)
        return b""

    monkeypatch.setattr(intake, "_run", fake_run)
    intake.check_folder(one)
    intake.check_folder(many)
    assert len(timeouts) == 2 and timeouts[1] > timeouts[0]


def test_check_folder_timeout_says_too_long_not_damaged(house, tmp_path_factory, monkeypatch):
    data = made()
    folder = tmp_path_factory.mktemp("slow")
    (folder / "a.jpg").write_bytes(jpeg())

    class SlowChild:
        pid = 123

        def communicate(self, data=None, timeout=None):
            raise subprocess.TimeoutExpired(cmd="wandbild.intake", timeout=timeout)

        def poll(self):
            return 0

    monkeypatch.setattr(intake.subprocess, "Popen", lambda *args, **kwargs: SlowChild())
    with pytest.raises(intake.Refused, match="too long") as caught:
        intake.check_folder(folder)
    assert "backup" in str(caught.value).lower() and "damaged" not in str(caught.value).lower()
    with pytest.raises(backup.Wrong, match="too long") as wrong:
        backup.check(io.BytesIO(data))
    assert "damaged" not in str(wrong.value).lower() and "Nothing was changed" in str(wrong.value)


def test_all_pictures_are_checked_by_one_child(house, monkeypatch):
    data = made()
    real, checked = intake.check_folder, []

    def counting(folder):
        checked.append(folder)
        real(folder)
    monkeypatch.setattr(intake, "check_folder", counting)
    assert backup.check(io.BytesIO(data))["pictures"] == 2
    assert checked == [house / "restore/new/pictures"]


def test_no_room_on_the_disk(house, monkeypatch):
    data = made()
    monkeypatch.setattr(backup, "room_for", lambda size: False)
    with pytest.raises(backup.Wrong, match="room"):
        backup.ready()
    with pytest.raises(backup.Wrong, match="room"):
        backup.check(io.BytesIO(data))
    assert not (house / "restore").exists()


def test_ready_checks_only_database_for_download_and_pictures_at_destination(house, tmp_path_factory, monkeypatch):
    database_size = (house / db.FILE).stat().st_size
    pictures_size = sum(path.stat().st_size for path in (house / "pictures").glob("*") if path.is_file())
    assert pictures_size > 0
    destination = tmp_path_factory.mktemp("backups") / "out.tar"
    checked = []

    def fake_disk_usage(where):
        checked.append(Path(where))
        return SimpleNamespace(free=backup.FREE + database_size + 1)
    monkeypatch.setattr(backup.shutil, "disk_usage", fake_disk_usage)
    backup.ready()
    assert checked == [house]
    with pytest.raises(backup.Wrong, match="room"):
        backup.ready(destination)
    assert checked == [house, house, destination.parent]
    with pytest.raises(backup.Wrong, match="room"):
        backup.ready(destination.parent)
    assert checked == [house, house, destination.parent, house, destination.parent]


def test_ready_for_a_download_needs_room_for_the_database_only(house, monkeypatch):
    database_size = (house / db.FILE).stat().st_size
    free = [backup.FREE + database_size + 1]
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda where: SimpleNamespace(free=free[0]))
    backup.ready()
    free[0] -= 1
    with pytest.raises(backup.Wrong, match="room"):
        backup.ready()


def test_ready_counts_database_twice_on_one_filesystem(house, tmp_path_factory, monkeypatch):
    database_size = (house / db.FILE).stat().st_size
    pictures_size = sum(path.stat().st_size for path in (house / "pictures").glob("*") if path.is_file())
    assert database_size > 1 and pictures_size > 0
    destination = tmp_path_factory.mktemp("backups") / "out.tar"
    free = backup.FREE + pictures_size + database_size + database_size // 2
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda where: SimpleNamespace(free=free))
    real_stat = os.stat
    devices = [1, 1]

    def fake_stat(path, *args, **kwargs):
        info = real_stat(path, *args, **kwargs)
        if isinstance(path, (str, os.PathLike)):
            p = Path(path)
            if p == house:
                return SimpleNamespace(st_dev=devices[0], st_size=info.st_size, st_mode=info.st_mode)
            if p == destination.parent:
                return SimpleNamespace(st_dev=devices[1], st_size=info.st_size, st_mode=info.st_mode)
        return info

    monkeypatch.setattr(backup.os, "stat", fake_stat)
    with pytest.raises(backup.Wrong, match="room"):
        backup.ready(destination)
    devices[:] = [1, 2]
    backup.ready(destination)


def test_the_command_line_says_when_the_destination_is_full(house, tmp_path_factory, monkeypatch, capsys):
    place = tmp_path_factory.mktemp("backups")
    part = place / f".{backup.name()}.part"
    part.write_bytes(b"left by a broken run")
    old = time.time() - 2 * 24 * 60 * 60
    os.utime(part, (old, old))
    stale = []

    def fake_disk_usage(where):
        if Path(where) != place:
            return SimpleNamespace(free=1 << 60)
        stale.append(part.exists())
        return SimpleNamespace(free=0)
    monkeypatch.setattr(backup.shutil, "disk_usage", fake_disk_usage)
    assert main(["backup", str(place)]) == 1
    assert "The backup was not written" in capsys.readouterr().out
    assert stale == [False], "the stale part is gone before the room is looked at"
    assert list(place.iterdir()) == []


def test_cli_backup_keeps_fresh_foreign_part_and_isolates_concurrent_runs(house, tmp_path_factory, monkeypatch):
    place = tmp_path_factory.mktemp("backups")
    target = place / backup.name()
    foreign_legacy = place / f".{target.name}.part"
    foreign_unique = place / f".{target.name}.999999.deadbeef.part"
    foreign_legacy.write_bytes(b"fresh legacy")
    foreign_unique.write_bytes(b"fresh unique")
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda where: SimpleNamespace(free=1 << 60))

    started, release = threading.Event(), threading.Event()
    local = threading.local()

    def fake_write():
        if getattr(local, "first", False):
            yield b"partial-from-first"
            started.set()
            assert release.wait(10)
            yield b"-rest"
        else:
            yield b"whole-from-second"

    monkeypatch.setattr(backup, "write", fake_write)
    results = []

    def first_run():
        local.first = True
        results.append(_backup(target))

    thread = threading.Thread(target=first_run)
    thread.start()
    try:
        assert started.wait(10)
        parts_before = {path for path in place.iterdir() if path.name.endswith(".part")
                        and path not in (foreign_legacy, foreign_unique)}
        assert len(parts_before) == 1
        first_part = next(iter(parts_before))
        assert _backup(target) == 0
        assert target.read_bytes() == b"whole-from-second"
        assert first_part.exists(), "a second run must not delete the first run's partial file"
        assert foreign_legacy.read_bytes() == b"fresh legacy"
        assert foreign_unique.read_bytes() == b"fresh unique"
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive()
    assert results == [1]
    assert target.read_bytes() == b"whole-from-second"
    assert not first_part.exists(), "a failed run removes its own partial file"
    assert foreign_legacy.exists() and foreign_unique.exists()


def test_a_power_cut_at_any_point_is_made_good(house, monkeypatch):
    data = made()
    library.add(jpeg("green"), "green.jpg")
    rename, unlink = Path.rename, Path.unlink
    points = 0
    while True:
        backup.accept(backup.check(io.BytesIO(data))["id"])
        left = [points]

        def cut(real):
            def move(self, *more, **named):
                if left[0] == 0:
                    raise KeyboardInterrupt
                left[0] -= 1
                return real(self, *more, **named)
            return move
        monkeypatch.setattr(Path, "rename", cut(rename))
        monkeypatch.setattr(Path, "unlink", cut(unlink))
        try:
            backup.finish()
            ended = True
        except KeyboardInterrupt:
            ended = False
        monkeypatch.setattr(Path, "rename", rename)
        monkeypatch.setattr(Path, "unlink", unlink)
        backup.finish()
        assert {picture["title"] for picture in library.find()} == {"navy", "red"}, points
        assert len(state(house / "before-restore")) >= 4, "what was there before is still there"
        if ended:
            break
        points += 1
        library.add(jpeg("green"), "green.jpg")
    assert points > 6


def test_a_backup_from_the_command_line(house, tmp_path_factory, monkeypatch, capsys):
    place = tmp_path_factory.mktemp("backups")
    assert main(["backup", str(place)]) == 0
    file = next(place.iterdir())
    assert re.fullmatch(r"wandbild-\d{4}-\d\d-\d\d\.tar", file.name) and file.stat().st_mode & 0o777 == 0o600
    assert main(["backup", str(place)]) == 1, "never over a file that is there"
    assert [path.name for path in place.iterdir()] == [file.name]
    library.remove([picture["id"] for picture in library.find()])
    monkeypatch.setattr("builtins.input", lambda text: "no")
    assert main(["restore", str(file)]) == 1 and library.find() == []
    monkeypatch.setattr("builtins.input", lambda text: "yes")
    assert main(["restore", str(file)]) == 0 and len(library.find()) == 2
    assert main(["restore", str(place / "nothing.tar")]) == 1


def test_the_way_through_the_app(app):  # noqa: F811
    library.add(jpeg(), "sea.jpg")
    assert app.get("/api/v1/backup").status_code == 403
    assert app.post("/api/v1/backup", json={"password": "wrong"}).status_code == 401
    ticket = app.post("/api/v1/backup", json={"password": PASSWORD}).json()["ticket"]
    answer = app.get(f"/api/v1/backup?ticket={ticket}")
    assert answer.status_code == 200 and "attachment" in answer.headers["content-disposition"]
    assert app.get(f"/api/v1/backup?ticket={ticket}").status_code == 403
    assert app.post("/api/v1/restore", content=answer.content).status_code == 403
    ask = {"X-Ticket": app.post("/api/v1/backup", json={"password": PASSWORD}).json()["ticket"]}
    refused = app.post("/api/v1/restore", content=answer.content[:5000], headers=ask)
    assert refused.status_code == 422 and "Nothing was changed" in refused.json()["error"]
    assert app.post("/api/v1/restore", content=jpeg(size=(4000, 3000)) * 200, headers=ask).status_code == 422
    assert app.post("/api/v1/restore/now", json={"id": ""}, headers=ask).status_code == 422, "nothing was checked"
    first = app.post("/api/v1/restore", content=answer.content, headers=ask).json()
    second = app.post("/api/v1/restore", content=answer.content, headers=ask).json()
    assert second["pictures"] == 1
    assert app.post("/api/v1/restore/now", json=second).status_code == 403
    assert app.post("/api/v1/restore/now", json=first, headers=ask).status_code == 422, "a yes is for one backup only"
    assert app.post("/api/v1/restore/now", json=second, headers=ask).json() == {"restarts": False}
    fresh = app.post("/api/v1/backup", json={"password": PASSWORD}).json()["ticket"]
    signed_in = app.get(f"/api/v1/backup?ticket={fresh}")
    assert signed_in.status_code == 200 and "attachment" in signed_in.headers["content-disposition"]
    app.cookies.clear()
    assert app.get(f"/api/v1/backup?ticket={fresh}").status_code == 401, "a ticket alone opens nothing"
    assert app.post(f"/api/v1/restore?ticket={fresh}", content=answer.content).status_code == 401


def test_a_failed_room_check_keeps_the_download_ticket(app, monkeypatch):  # noqa: F811
    ticket = app.post("/api/v1/backup", json={"password": PASSWORD}).json()["ticket"]
    monkeypatch.setattr(backup, "room_for", lambda size: False)
    assert app.get(f"/api/v1/backup?ticket={ticket}").status_code == 422
    monkeypatch.setattr(backup, "room_for", lambda size: True)
    assert app.get(f"/api/v1/backup?ticket={ticket}").status_code == 200
    assert app.get(f"/api/v1/backup?ticket={ticket}").status_code == 403


def test_a_ticket_ends(home, monkeypatch):
    ticket = backup.ticket()
    assert backup.valid(ticket) and not backup.valid("")
    later = time.time() + backup.LASTS + 1
    monkeypatch.setattr(backup.time, "time", lambda: later)
    assert not backup.valid(ticket)


def test_the_real_program_starts_again_with_the_backup(house):
    data = made()
    library.add(jpeg("green"), "green.jpg")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    program = subprocess.Popen([sys.executable, "-m", "wandbild"], cwd=Path(__file__).parents[1], stderr=subprocess.DEVNULL,
                               env=os.environ | {"APP_STATE": str(house), "APP_PORT": str(port), "APP_NO_ENGINE": "1"})
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/v1", headers={"X-Wandbild": "1"}, trust_env=False) as web:
            def until(ready):
                for _ in range(200):
                    try:
                        if ready():
                            return
                    except httpx.TransportError:
                        pass
                    time.sleep(.1)
                raise AssertionError("it did not come back")
            until(lambda: web.get("/state").status_code == 200)
            assert web.post("/session", json={"password": PASSWORD}).status_code == 200
            assert len(web.get("/pictures").json()["pictures"]) == 3
            ask = {"X-Ticket": web.post("/backup", json={"password": PASSWORD}).json()["ticket"]}
            found = web.post("/restore", content=data, headers=ask).json()
            assert web.post("/restore/now", json=found, headers=ask).json() == {"restarts": True}
            until(lambda: web.get("/pictures").status_code == 401)  # everyone signs in again
            assert web.post("/session", json={"password": PASSWORD}).status_code == 200
            assert len(web.get("/pictures").json()["pictures"]) == 2
            assert program.poll() is None, "the same process goes on"
    finally:
        program.terminate()
        assert program.wait(20) == 0
