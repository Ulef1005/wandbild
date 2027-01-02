"""What is really painted on the wall."""
import io
from pathlib import Path

import pytest
from PIL import Image

from pictures import jpeg
from wandbild import kit, library, look, render


@pytest.mark.parametrize("mat, expected", [(0, (0, 0, 128)), (8, (242, 239, 232))])
def test_without_a_mat_the_picture_touches_its_frame(home, mat, expected):
    """#526: a mat of 0 on the picture wins over the house's and is what the display gets."""
    picture = library.change([library.add(jpeg("navy", (1600, 900)))["id"]], {"look": {"mat": mat}})[0]
    drawn = render.page("art", picture, look.resolve({"mat": 6, "frame": "black"}, {}, picture["look"]), [], kit.Home())
    with Image.open(render.jpeg(drawn)) as wall:
        row = [wall.getpixel((x, wall.height // 2)) for x in range(0, wall.width // 2, 4)]
    frame = max(x for x, colour in enumerate(row) if sum(colour) < 100 and colour[2] < 60)
    inside = row[frame + 3]
    assert all(abs(a - b) < 12 for a, b in zip(inside, expected, strict=True)), inside


@pytest.mark.parametrize("fit", ["fill", "whole"])
def test_a_border_of_paper_is_cut_off(home, fit):
    scan = Image.new("RGB", (1600, 900), "white")
    scan.paste("navy", (16, 9, 1584, 891))  # one percent of paper on each side
    file = io.BytesIO()
    scan.save(file, "JPEG", quality=95)
    picture = library.add(file.getvalue())

    def left_edge(style):
        page = render.page("art", picture, look.resolve({"fit": fit}, {}, look.checked(style)), [], kit.Home())
        return Image.open(render.jpeg(page)).convert("L").getpixel((8, 1080))

    assert left_edge({}) > 200 and left_edge({"trim": 2}) < 60


def test_a_missing_picture_file_fails_instead_of_drawing_a_blank_wall(home):
    picture = library.add(jpeg("navy", (1600, 900)))
    library.file_of(picture["sha"]).unlink()
    with pytest.raises(render.Failed):
        render.page("art", picture, look.resolve({}, {}, {}), [], kit.Home())


def test_render_jpeg_fails_when_a_referenced_file_is_missing(home, monkeypatch):
    picture = library.add(jpeg("navy", (1600, 900)))
    page = render.page("art", picture, look.resolve({}, {}, {}), [], kit.Home())
    library.file_of(picture["sha"]).unlink()
    called = []
    monkeypatch.setattr(render.subprocess, "Popen", lambda *a, **k: called.append(1))
    with pytest.raises(render.Failed):
        render.jpeg(page)
    assert called == [] and render.file_of(page.id) is None


def test_an_empty_cached_drawing_is_rendered_again(home):
    picture = library.add(jpeg("navy", (1600, 900)))
    drawn = render.page("art", picture, look.resolve({}, {}, {}), [], kit.Home())
    cached = render.folder() / f"{drawn.id}.jpg"
    cached.write_bytes(b"")
    assert render.file_of(drawn.id) is None
    out = render.jpeg(drawn)
    assert out.stat().st_size > 0 and render.file_of(drawn.id) == out


def test_old_drawings_are_removed_even_when_rendering_fails(home, monkeypatch):
    import os
    import time
    old = render.folder() / f"{'0' * 32}.jpg"
    fresh = render.folder() / f"{'1' * 32}.jpg"
    old.write_bytes(b"old")
    fresh.write_bytes(b"fresh")
    past = time.time() - render.KEEP - 60
    os.utime(old, (past, past))
    page = render.Page("<!doctype html><html><body>x</body></html>")

    def fail(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(render.subprocess, "Popen", fail)
    with pytest.raises(OSError, match="disk full"):
        render.jpeg(page)
    assert not old.exists() and fresh.exists()


def test_an_empty_small_cached_drawing_is_rendered_again(home):
    picture = library.add(jpeg("navy", (1600, 900)))
    drawn = render.page("art", picture, look.resolve({}, {}, {}), [], kit.Home())
    big = render.jpeg(drawn)
    small = big.with_suffix(".small.jpg")
    assert big.stat().st_size > 0 and small.stat().st_size > 0
    small.write_bytes(b"")
    assert render.file_of(drawn.id, small=True) is None
    out = render.jpeg(drawn)
    assert out == big and out.stat().st_size > 0 and small.stat().st_size > 0
    assert render.file_of(drawn.id, small=True) == small


def test_a_file_vanishing_before_stat_raises_failed_not_file_not_found(home, monkeypatch):
    picture = library.add(jpeg("navy", (1600, 900)))
    target = library.file_of(picture["sha"])
    real_stat = Path.stat
    raised = False

    def vanish_once(self, *args, **kwargs):
        nonlocal raised
        if self == target and not raised:
            raised = True
            raise FileNotFoundError(self)
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", vanish_once)
    with pytest.raises(render.Failed):
        render.page("art", picture, look.resolve({}, {}, {}), [], kit.Home())
    assert raised
