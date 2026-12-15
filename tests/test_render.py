"""The renderer: a screen's HTML to the JPEG the engine uploads."""
import os
import time
import importlib.util
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from wandbild import render
from wandbild.render import Renderer, RenderError

ROOT = Path(__file__).resolve().parent.parent
S2 = "design/screens/02-school-morning/light-1920.html"
TV = {"id": 1, "resolution": "3840x2160"}


def slot(html=S2, screen="school-morning"):
    return {"screen": screen, "html": html}


@pytest.mark.parametrize("resolution, factor", [("3840x2160", 2.0), ("1920x1080", 1.0), ("2560X1440", 4 / 3),
                                                (None, 1.0), ("wide", 1.0), ("0x0", 1.0)])
def test_the_scale_follows_the_tv_width(resolution, factor):
    assert render.scale(resolution) == pytest.approx(factor)


@pytest.mark.parametrize("raw, value", [("", 90), ("75", 75), ("0", 90), ("101", 90), ("high", 90)])
def test_jpeg_quality(monkeypatch, raw, value):
    monkeypatch.setenv("APP_JPEG_QUALITY", raw)
    assert render.quality() == value


class Child:
    """A stand-in for the render child: `act(command, timeout)` gives (returncode, stderr) or raises."""

    def __init__(self, command, act, **kwargs):
        self.command, self.act, self.pid, self.returncode = command, act, 99999999, None
        self.calls = 0

    def communicate(self, timeout=None):
        self.calls += 1
        if self.calls > 1:
            return "", ""
        self.returncode, stderr = self.act(self.command, timeout)
        return "", stderr


def fake_child(monkeypatch, act):
    monkeypatch.setattr(render.subprocess, "Popen", lambda command, **kwargs: Child(command, act, **kwargs))


@pytest.fixture
def child(monkeypatch):
    """A child process that writes the bytes of its arguments, and counts its runs."""
    runs = []

    def act(command, timeout):
        runs.append(command)
        Path(command[4]).write_bytes(" ".join(command[3:]).encode())
        return 0, ""
    fake_child(monkeypatch, act)
    return runs


def test_a_render_is_kept_per_input(tmp_path, child):
    renderer = Renderer(tmp_path)
    first = renderer(slot(), TV)
    assert first.parent == tmp_path / "pictures" and first.name.startswith("school-morning-")
    assert renderer(slot(), TV) == first and len(child) == 1
    assert renderer(slot(), {"resolution": "1920x1080"}) != first and len(child) == 2
    assert child[0][-3:] == ["2.0", "90", "1080"] and child[0][1:3] == ["-m", "wandbild.render"]
    assert not list((tmp_path / "pictures").glob("*.part.jpg"))


def test_a_deleted_file_is_rendered_again(tmp_path, child):
    renderer = Renderer(tmp_path)
    renderer(slot(), TV).unlink()
    assert renderer(slot(), TV).is_file() and len(child) == 2


@pytest.mark.parametrize("html", [None, "", "design/screens/nothing.html", "../outside.html", "/etc/hosts",
                                  "design/../wandbild/app.py"])
def test_a_screen_without_its_page_is_a_render_error(tmp_path, child, html):
    with pytest.raises(RenderError):
        Renderer(tmp_path)(slot(html), TV)
    assert child == []


def test_a_failed_child_is_a_render_error(tmp_path, monkeypatch):
    fake_child(monkeypatch, lambda command, timeout: (1, "Traceback\nplaywright._impl._errors.Error: Executable doesn't exist"))
    with pytest.raises(RenderError, match="Executable doesn't exist"):
        Renderer(tmp_path)(slot(), TV)


def test_a_slow_render_is_stopped(tmp_path, monkeypatch):
    killed = []

    def slow(command, timeout):
        Path(command[4]).write_bytes(b"half")
        raise subprocess.TimeoutExpired(command, timeout)
    fake_child(monkeypatch, slow)
    monkeypatch.setattr(render.os, "killpg", lambda pid, sig: killed.append(pid))
    with pytest.raises(RenderError, match="more than 5 s"):
        Renderer(tmp_path, timeout=5)(slot(), TV)
    assert not list((tmp_path / "pictures").iterdir()) and killed == [99999999]


def jpeg_size(data: bytes) -> tuple[int, int]:
    at = 2
    while at < len(data):
        marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if 0xC0 <= marker <= 0xC3:
            height, width = struct.unpack(">HH", data[at + 5:at + 9])
            return width, height
        at += 2 + length
    raise ValueError("no frame header")


def chromium_runs() -> bool:
    if importlib.util.find_spec("playwright") is None:
        return False
    try:
        probe = subprocess.run([sys.executable, "-c", "import os\nfrom playwright.sync_api import sync_playwright as s\n"
                                "with s() as p: p.chromium.launch(executable_path=os.environ.get('APP_CHROMIUM') or None)"
                                ".close()"], capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        return False
    return probe.returncode == 0


@pytest.mark.skipif(not chromium_runs(), reason="needs Playwright and its Chromium (CI has no browser)")
def test_s2_renders_to_a_4k_jpeg_with_the_same_bytes_twice(tmp_path):
    renderer = Renderer(tmp_path)
    first = renderer(slot(), TV)
    data = first.read_bytes()
    assert data[:2] == b"\xff\xd8" and jpeg_size(data) == (3840, 2160)
    again = Renderer(tmp_path / "again")(slot(), TV)
    assert again.read_bytes() == data


def test_a_changed_stylesheet_renders_again(tmp_path, child):
    root = tmp_path / "repo"
    (root / "design" / "tokens").mkdir(parents=True)
    page, css = root / "design" / "page.html", root / "design" / "tokens" / "a.css"
    page.write_text("<link rel=stylesheet href=tokens/a.css>")
    css.write_text("body{}")
    renderer = Renderer(tmp_path / "state", root=root)
    first = renderer(slot("design/page.html"), TV)
    import os
    os.utime(css, ns=(css.stat().st_mtime_ns + 10**9,) * 2)
    assert renderer(slot("design/page.html"), TV) != first and len(child) == 2


def test_the_file_name_keeps_to_the_pictures_folder(tmp_path, child):
    out = Renderer(tmp_path)(slot(screen="../../up"), TV)
    assert out.parent == tmp_path / "pictures"


def test_an_interrupted_render_kills_the_group(tmp_path, monkeypatch):
    killed = []

    def interrupted(command, timeout):
        raise KeyboardInterrupt
    fake_child(monkeypatch, interrupted)
    monkeypatch.setattr(render.os, "killpg", lambda pid, sig: killed.append(pid))
    with pytest.raises(KeyboardInterrupt):
        Renderer(tmp_path)(slot(), TV)
    assert killed == [99999999]


def test_a_removed_or_older_file_renders_again(tmp_path, child):
    import os
    root = tmp_path / "repo"
    (root / "design").mkdir(parents=True)
    page, old, new = root / "design" / "page.html", root / "design" / "old.css", root / "design" / "new.css"
    for file in (page, old, new):
        file.write_text("x")
    os.utime(old, ns=(10**18, 10**18))
    renderer = Renderer(tmp_path / "state", root=root)
    first = renderer(slot("design/page.html"), TV)
    old.write_text("longer")  # an older time kept by a copy, a new size
    os.utime(old, ns=(10**18, 10**18))
    second = renderer(slot("design/page.html"), TV)
    new.unlink()
    assert len({first, second, renderer(slot("design/page.html"), TV)}) == 3 and len(child) == 3


def test_only_pages_under_design_are_opened(tmp_path, child):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "page.html").write_text("x")
    with pytest.raises(RenderError, match="design/"):
        Renderer(tmp_path / "state", root=root)(slot("page.html"), TV)
    with pytest.raises(RenderError):
        Renderer(tmp_path / "state", root=root)(slot("design/\0.html"), TV)
    assert child == []


def test_an_odd_file_name_under_design_still_renders(tmp_path, child):
    import os
    root = tmp_path / "repo"
    (root / "design").mkdir(parents=True)
    (root / "design" / "page.html").write_text("x")
    try:
        (root / "design" / os.fsdecode(b"Gr\xff\xdfe.css")).write_text("x")
    except (OSError, UnicodeEncodeError):
        pytest.skip("this file system refuses a name that is not UTF-8")
    assert Renderer(tmp_path / "state", root=root)(slot("design/page.html"), TV).is_file()


def test_a_link_out_of_design_is_refused(tmp_path, child):
    root = tmp_path / "repo"
    (root / "design").mkdir(parents=True)
    (root / "page.html").write_text("x")
    (root / "design" / "page.html").symlink_to(root / "page.html")
    with pytest.raises(RenderError):
        Renderer(tmp_path / "state", root=root)(slot("design/page.html"), TV)


def test_a_root_through_a_link_still_finds_its_pages(tmp_path, child):
    root = tmp_path / "repo"
    (root / "design").mkdir(parents=True)
    (root / "design" / "page.html").write_text("x")
    (tmp_path / "link").symlink_to(root)
    assert Renderer(tmp_path / "state", root=tmp_path / "link")(slot("design/page.html"), TV).is_file()


def test_the_seed_and_the_renderer_share_the_pages_folder():
    from wandbild import store
    assert render.PAGES == store.PAGES == "design"


def test_older_pictures_of_a_screen_go_after_a_day(tmp_path, monkeypatch):
    monkeypatch.setattr(render.store, "picture_files", lambda: set())
    folder = tmp_path / "pictures"
    folder.mkdir()
    old, fresh, other = (folder / f"s-{'a' * 32}.jpg", folder / f"s-{'b' * 32}.jpg", folder / f"t-{'c' * 32}.jpg")
    for f in (old, fresh, other):
        f.write_bytes(b"x")
    past = time.time() - 2 * 24 * 3600
    os.utime(old, (past, past))
    os.utime(other, (past, past))
    keep = folder / f"s-{'d' * 32}.jpg"
    keep.write_bytes(b"x")
    render.Renderer._tidy(folder, "s", keep)
    assert not old.exists() and fresh.exists() and other.exists() and keep.exists()


def test_a_picture_a_row_names_stays_and_an_old_part_goes(tmp_path, monkeypatch):
    folder = tmp_path / "pictures"
    folder.mkdir()
    named, part = folder / f"s-{'a' * 32}.jpg", folder / f"s-{'b' * 32}.part.jpg"
    for f in (named, part):
        f.write_bytes(b"x")
        os.utime(f, (time.time() - 2 * 24 * 3600,) * 2)
    monkeypatch.setattr(render.store, "picture_files", lambda: {str(named)})
    render.Renderer._tidy(folder, "s", folder / f"s-{'c' * 32}.jpg")
    assert named.exists() and not part.exists()


TEMPLATE_SLOT = {"screen": "tomorrow-cell", "template": "art-1-2-right-2col", "start": "2026-12-09T18:00:00+01:00",
                 "blocks": [[{"block": "tomorrow"}], [{"block": "bin"}, {"block": "birthday"}]], "word": "sun"}


def template_composer(tmp_path):
    import json
    from wandbild import blocks, compose
    sample = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
    return compose.Composer(lambda name: blocks.Part(sample), state=tmp_path, folder=tmp_path / "none", remember=False)


def test_a_template_screen_is_composed_then_rendered(tmp_path, child):
    from wandbild import store
    store.migrate()
    out = Renderer(tmp_path, composer=template_composer(tmp_path))(TEMPLATE_SLOT, TV)
    page = Path(child[0][3])
    assert page.parent == tmp_path / "pages" and page.name.startswith("tomorrow-cell-")
    assert "--art:50%" in page.read_text() and out.parent == tmp_path / "pictures"


def test_a_template_screen_without_a_composer_or_with_a_bad_cell_is_a_render_error(tmp_path, child):
    from wandbild import store
    store.migrate()
    with pytest.raises(RenderError, match="no composer"):
        Renderer(tmp_path)(TEMPLATE_SLOT, TV)
    with pytest.raises(RenderError, match="template not composed"):
        Renderer(tmp_path, composer=template_composer(tmp_path))(dict(TEMPLATE_SLOT, blocks=[[]]), TV)
    with pytest.raises(RenderError, match="template not composed"):
        Renderer(tmp_path, composer=template_composer(tmp_path))(dict(TEMPLATE_SLOT, template="nothing"), TV)
    assert child == []


@pytest.mark.skipif(not chromium_runs(), reason="needs Playwright and its Chromium (CI has no browser)")
@pytest.mark.parametrize("name", ["art-3-4-left", "art-2-3-left", "art-1-2-left", "art-1-2-right-2col", "art-1-3-right-2col"])
def test_each_template_shape_renders_to_a_4k_jpeg(tmp_path, name):
    from wandbild import store, templates
    store.migrate()
    shape = templates.load(name)
    cell = [[{"block": "tomorrow"}, {"block": "bin"}] for _ in range(shape["columns"])]
    data = Renderer(tmp_path, composer=template_composer(tmp_path))(
        dict(TEMPLATE_SLOT, template=name, blocks=cell), TV).read_bytes()
    assert data[:2] == b"\xff\xd8" and jpeg_size(data) == (3840, 2160)


def test_the_files_of_deleted_rows_go_but_a_live_row_a_shared_file_and_a_tvs_newest_stay(isolated_db):
    """#77: a row marked deleted no longer keeps its file; what a TV still holds and what its bar shows stay."""
    import sqlite3
    from wandbild import store
    store.migrate()
    folder = store.state_dir() / "pictures"
    folder.mkdir(parents=True)
    names = {key: folder / f"s-{key * 32}.jpg" for key in "abcdefg"}
    names["h"] = names["g"]  # a deleted and a live row naming one file
    with sqlite3.connect(isolated_db) as connection:
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('A', 'a', 'm', 'x', 'r')")
        connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('B', 'b', 'm', 'x', 'r')")
    at = "2026-12-09T06:00:00+01:00"
    rows = ((1, "a"), (1, "b"), (1, "c"), (1, "f"), (2, "d"), (2, "e"), (2, "g"), (2, "h"))
    for tv, key in rows:
        store.record_picture(tv, f"id-{key}", "s", "Early", at, key, str(names[key]), at)
        names[key].write_bytes(b"x")
        os.utime(names[key], (time.time() - 2 * 24 * 3600,) * 2)
    store.mark_deleted(1, ["id-a", "id-b", "id-c", "id-f"], at)
    store.mark_deleted(2, ["id-d", "id-e", "id-g"], at)  # id-h stays live and names the same file as id-g
    log = dict(at=at, slot="Early", slot_start=at, day_type="school")
    store.log(tv_id=1, action="select", result="ok", tv_content_id="id-b", **log)
    store.log(tv_id=1, action="check", result="ok", tv_content_id="id-a", **log)  # the bar still names a deleted one
    kept = store.picture_files()
    assert {str(names[key]) for key in "abfh"} <= kept  # b select, a bar, f newest row of TV 1, g/h live shared file
    assert str(names["c"]) not in kept and str(names["d"]) not in kept
    render.Renderer._tidy(folder, "s", folder / f"s-{'z' * 32}.jpg")
    assert not names["c"].exists() and not names["d"].exists() and not names["e"].exists()
    assert all(names[key].exists() for key in "abfgh")
