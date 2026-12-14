"""A picture sent to a display (#84, slice 2b): one test per guard of wandbild.upload."""
import hashlib
import io
import os
import subprocess
import sys
import zlib
from pathlib import Path

import pytest
from PIL import Image

from wandbild import render, upload
from wandbild.render import Renderer, RenderError

RES = "640x360"


def encode(size=(200, 100), color=(200, 30, 30), kind="PNG", **options) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, kind, **options)
    return out.getvalue()


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


def stored(state, sha) -> Image.Image:
    return Image.open(upload.file_for(sha, state))


def test_a_png_becomes_a_jpeg_of_the_display_size(state):
    sha = upload.make(encode(), RES, state)
    picture = stored(state, sha)
    assert picture.format == "JPEG" and picture.size == (640, 360)
    assert upload.file_for(sha, state).name == f"upload-{sha[:16]}.jpg"
    assert hashlib.sha256(upload.file_for(sha, state).read_bytes()).hexdigest() == sha


def test_a_jpeg_is_accepted(state):
    assert upload.make(encode(kind="JPEG"), RES, state)


def test_a_picture_that_does_not_fit_gets_black_bars_and_is_never_cropped(state):
    sha = upload.make(encode((100, 400), (255, 255, 255)), RES, state)  # tall: bars left and right
    picture = stored(state, sha).convert("RGB")
    assert picture.getpixel((5, 180))[0] < 20  # a bar
    assert picture.getpixel((320, 5))[0] > 230 and picture.getpixel((320, 355))[0] > 230  # top and bottom edge both there


def test_transparency_goes_onto_black(state):
    out = io.BytesIO()
    Image.new("RGBA", (64, 36), (255, 255, 255, 0)).save(out, "PNG")
    picture = stored(state, upload.make(out.getvalue(), RES, state)).convert("RGB")
    assert picture.getpixel((320, 180))[0] < 20


def test_exif_and_icc_do_not_survive(state):
    source = Image.new("RGB", (80, 40), (10, 200, 10))
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    exif[0x8825] = {1: "N", 2: (48.0, 18.0, 0.0)}
    out = io.BytesIO()
    source.save(out, "JPEG", exif=exif.tobytes(), icc_profile=b"x" * 200)
    assert b"SecretCamera" in out.getvalue()
    stored_bytes = upload.file_for(upload.make(out.getvalue(), RES, state), state).read_bytes()
    assert b"SecretCamera" not in stored_bytes and b"Exif" not in stored_bytes and b"ICC_PROFILE" not in stored_bytes


def test_the_camera_rotation_is_applied(state):
    source = Image.new("RGB", (200, 100), (255, 255, 255))
    source.paste((255, 0, 0), (0, 0, 100, 100))  # left half red
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 clockwise to show: the red half ends up on top
    out = io.BytesIO()
    source.save(out, "JPEG", exif=exif.tobytes(), quality=95)
    picture = stored(state, upload.make(out.getvalue(), "360x640", state)).convert("RGB")
    assert picture.getpixel((180, 100))[0] > 200 and picture.getpixel((180, 100))[1] < 80  # top: red
    assert picture.getpixel((180, 540))[1] > 200  # bottom: white


def test_the_bytes_decide_the_format_not_a_name(state):
    with pytest.raises(upload.UploadError) as caught:
        upload.make(b"GIF89a" + b"\x00" * 64, RES, state)
    assert caught.value.status == 415
    for other in ("WEBP", "BMP", "TIFF"):
        with pytest.raises(upload.UploadError) as caught:
            upload.make(encode(kind=other), RES, state)
        assert caught.value.status == 415


def test_an_animated_png_is_refused(state):
    out = io.BytesIO()
    frames = [Image.new("RGB", (20, 20), (i * 40, 0, 0)) for i in range(3)]
    frames[0].save(out, "PNG", save_all=True, append_images=frames[1:])
    with pytest.raises(upload.UploadError) as caught:
        upload.make(out.getvalue(), RES, state)
    assert caught.value.status == 422


def test_a_broken_or_empty_body_is_refused(state):
    for data in (b"", b"\x89PNG\r\n\x1a\n" + b"junk" * 20, encode()[:60], b"\xff\xd8\xff" + b"\x00" * 30):
        with pytest.raises(upload.UploadError) as caught:
            upload.make(data, RES, state)
        assert caught.value.status in (415, 422)
    assert not list((state / "pictures").glob("upload-*"))  # nothing is left behind


def test_more_than_20_mb_is_413(state):
    with pytest.raises(upload.UploadError) as caught:
        upload.make(b"\x89PNG\r\n\x1a\n" + b"\0" * upload.MAX_BYTES, RES, state)
    assert caught.value.status == 413


def png_claiming(width: int, height: int) -> bytes:
    """A tiny valid-looking PNG whose header says width x height: the decompression bomb."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")
    header = width.to_bytes(4, "big") + height.to_bytes(4, "big") + bytes([8, 0, 0, 0, 0])
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\0" * 100)) + chunk(b"IEND", b"")


def test_a_picture_over_40_megapixels_is_refused_before_it_is_decoded(state):
    with pytest.raises(upload.UploadError) as caught:
        upload.make(png_claiming(8000, 8000), RES, state)  # 64 MP
    assert caught.value.status == 422
    with pytest.raises(upload.UploadError):
        upload.make(png_claiming(60000, 60000), RES, state)  # 3.6 GP in a few hundred bytes


@pytest.mark.parametrize("resolution", [None, "", "wide", "0x0", "99999x99999", "640x360; rm", "-640x360"])
def test_an_odd_display_size_is_refused(state, resolution):
    with pytest.raises(upload.UploadError):
        upload.make(encode(), resolution, state)


def test_the_same_picture_is_the_same_file(state):
    assert upload.make(encode(), RES, state) == upload.make(encode(), RES, state)
    assert len(list((state / "pictures").glob("upload-*.jpg"))) == 1


def test_the_stored_file_is_private(state):
    path = upload.file_for(upload.make(encode(), RES, state), state)
    assert path.stat().st_mode & 0o077 == 0


# --- the renderer returns a stored upload, and only that ---------------------------------------------------------

def test_the_renderer_returns_the_stored_picture(state):
    sha = upload.make(encode(), RES, state)
    found = Renderer(state)({"screen": "upload-x", "upload": sha}, {"id": 1})
    assert found == upload.file_for(sha, state)


@pytest.mark.parametrize("bad", ["../../etc/passwd", "a" * 63, "A" * 64, "g" * 64, 5, ["a" * 64], "a" * 64 + "/.."])
def test_the_renderer_refuses_anything_but_a_sha(state, bad):
    with pytest.raises(RenderError):
        Renderer(state)({"screen": "x", "upload": bad}, {"id": 1})


def test_a_missing_or_changed_file_is_refused(state):
    sha = upload.make(encode(), RES, state)
    path = upload.file_for(sha, state)
    path.write_bytes(b"changed")
    with pytest.raises(RenderError):
        Renderer(state)({"screen": "x", "upload": sha}, {"id": 1})
    path.unlink()
    with pytest.raises(RenderError):
        Renderer(state)({"screen": "x", "upload": sha}, {"id": 1})


def test_a_symlink_out_of_the_folder_is_refused(state, tmp_path):
    sha = upload.make(encode(), RES, state)
    path = upload.file_for(sha, state)
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(RenderError):
        Renderer(state)({"screen": "x", "upload": sha}, {"id": 1})


# --- tidy --------------------------------------------------------------------------------------------------------

@pytest.fixture
def db(tmp_path, monkeypatch):
    from wandbild import store
    monkeypatch.setenv("APP_DB", str(tmp_path / "t.db"))
    store.migrate()
    return store


def a_display(store) -> int:
    from contextlib import closing
    with closing(store.connect()) as connection, connection:
        return connection.execute("INSERT INTO tvs(name, address, model, adapter, resolution) VALUES ('T', 'web:t', 'web', 'web', '1920x1080')").lastrowid


def test_tidy_removes_only_old_unnamed_uploads(state, db):
    old = upload.make(encode(color=(1, 2, 3)), RES, state)
    held = upload.make(encode(color=(9, 9, 9)), RES, state)
    other = state / "pictures" / ("school-morning-" + "0" * 32 + ".jpg")
    other.write_bytes(b"x")
    leftover = state / "pictures" / "upload-deadbeef.part.jpg"
    leftover.write_bytes(b"x")
    db.set_hold(a_display(db), {"upload": held}, "2099-01-01T00:00:00+01:00")
    later = os.stat(upload.file_for(old, state)).st_mtime + 3600
    assert upload.tidy(state, now=later, force=True) == 2
    assert not (state / "pictures" / f"upload-{old[:16]}.jpg").exists() and not leftover.exists()
    assert (state / "pictures" / f"upload-{held[:16]}.jpg").exists()
    assert other.exists()  # a screen's own picture is never this module's


def test_tidy_leaves_a_young_file_alone(state, db):
    sha = upload.make(encode(), RES, state)
    assert upload.tidy(state, force=True) == 0
    assert upload.file_for(sha, state).exists()


def test_a_very_wide_picture_is_not_refused_for_its_shape(state):
    out = io.BytesIO()
    Image.new("L", (30000, 3), 128).save(out, "PNG")
    assert upload.make(out.getvalue(), RES, state)


def test_the_child_writes_a_private_file_from_its_first_byte(state):
    place = upload.folder(state)
    out = place / "upload-test.part.jpg"
    run = subprocess.run([sys.executable, "-m", "wandbild.upload", str(out), "64x36", "80"], input=encode(),
                         capture_output=True, cwd=Path(__file__).resolve().parent.parent)
    assert run.returncode == 0 and out.stat().st_mode & 0o077 == 0


def test_a_timeout_kills_the_whole_group(state, monkeypatch):
    seen = []
    real = upload._kill
    monkeypatch.setattr(upload, "_kill", lambda child: (seen.append(child.pid), real(child)))
    popen = subprocess.Popen
    monkeypatch.setattr(upload.subprocess, "Popen", lambda command, **kw: popen(
        [sys.executable, "-c", "import time; time.sleep(30)"], **kw))
    with pytest.raises(upload.UploadError) as caught:
        upload.make(encode(), RES, state, timeout=0.5)
    assert caught.value.status == 422 and seen
    assert not list((state / "pictures").glob("upload-*"))


def test_a_directory_in_the_way_is_a_refusal_not_a_crash(state):
    sha = upload.make(encode(), RES, state)
    path = upload.file_for(sha, state)
    path.unlink()
    path.mkdir()
    with pytest.raises(upload.UploadError):
        upload.make(encode(), RES, state)
