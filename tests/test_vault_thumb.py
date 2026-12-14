"""The thumbnail of a vault card (#343). Every picture here is drawn by the test."""
import io
import os
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from wandbild import store, vault
from wandbild.app import app

ADMIN = {"Authorization": "Bearer test-token"}


def jpeg(size, exif=False):
    image = Image.new("RGB", size, (200, 30, 30))
    out = io.BytesIO()
    if exif:
        tags = Image.Exif()
        tags[0x010F] = "Invented Camera Maker"  # Make
        tags[0x0112] = 1
        image.save(out, "JPEG", exif=tags)
    else:
        image.save(out, "JPEG")
    return out.getvalue()


def _exif():
    tags = Image.Exif()
    tags[0x010F] = "Invented Camera Maker"
    return tags


def card(card_id, file):
    return {"id": card_id, "title": card_id, "words": ["rain"], "also": [], "family": "ok", "places": "w", "focus": [0.5, 0.5],
            "trim": [0, 0, 0, 0], "file": file, "private": False, "w": 8, "h": 6}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    pictures = tmp_path / "pictures"
    pictures.mkdir()
    (pictures / "wide.jpg").write_bytes(jpeg((1600, 800), exif=True))
    (pictures / "tiny.jpg").write_bytes(jpeg((100, 50)))
    (pictures / "tall.jpg").write_bytes(jpeg((300, 900)))
    (pictures / "bad.jpg").write_bytes(b"not a picture")
    webp = io.BytesIO()
    Image.new("RGB", (1200, 600), (30, 30, 200)).save(webp, "WEBP", exif=_exif())
    (pictures / "poster.webp").write_bytes(webp.getvalue())
    moving = io.BytesIO()
    frames = [Image.new("RGB", (64, 64), colour) for colour in ((255, 0, 0), (0, 255, 0))]
    frames[0].save(moving, "WEBP", save_all=True, append_images=frames[1:], duration=100)
    bigger = io.BytesIO()
    Image.new("RGB", (6000, 5000), (90, 30, 200)).save(bigger, "WEBP", quality=1, method=0)
    (pictures / "big.webp").write_bytes(bigger.getvalue())
    (pictures / "moving.webp").write_bytes(moving.getvalue())
    clear = io.BytesIO()
    Image.new("RGBA", (200, 100), (0, 0, 0, 0)).save(clear, "WEBP")
    (pictures / "clear.webp").write_bytes(clear.getvalue())
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(jpeg((50, 50)))
    (pictures / "link.jpg").symlink_to(outside)
    store.migrate()
    rows = [(name, card(name, f"{name}.jpg"), vault._sha256(pictures / f"{name}.jpg"), "2026-12-14T00:00:00+01:00", "2026-12-14" if name == "gone" else None)
            for name in ("wide", "tiny", "tall", "bad", "link")]
    rows += [(name, card(name, f"{name}.webp"), vault._sha256(pictures / f"{name}.webp"), "2026-12-14T00:00:00+01:00", None)
             for name in ("poster", "moving", "clear", "big")]
    (pictures / "gone.jpg").write_bytes(jpeg((60, 60)))
    rows.append(("gone", card("gone", "gone.jpg"), vault._sha256(pictures / "gone.jpg"), "2026-12-14T00:00:00+01:00", "2026-12-14"))
    store.save_vault_cards(rows)
    with TestClient(app) as test:
        test.get("/api/v1/me", headers=ADMIN)
        yield test


def thumb(client, card_id, headers=ADMIN):
    return client.get(f"/api/v1/pictures/{card_id}/thumb", headers=headers)


def test_a_wide_picture_is_shrunk_to_400_on_its_long_edge_without_exif(client):
    answer = thumb(client, "wide")
    assert answer.status_code == 200 and answer.headers["content-type"] == "image/jpeg"
    assert answer.headers["cache-control"] == "private, max-age=3600"
    image = Image.open(io.BytesIO(answer.content))
    assert image.format == "JPEG" and image.size == (400, 200) and not image.getexif() and "exif" not in image.info
    assert b"Invented Camera Maker" not in answer.content


def test_a_webp_picture_gets_a_thumbnail_as_most_of_the_live_vault_is_webp(client):
    """#357: 990 of the 1138 files on the live vault are WebP; every one of them was a 404 and an empty box."""
    answer = thumb(client, "poster")
    assert answer.status_code == 200 and answer.headers["content-type"] == "image/jpeg"
    image = Image.open(io.BytesIO(answer.content))
    assert image.format == "JPEG" and image.size == (400, 200) and b"Invented Camera Maker" not in answer.content


def test_an_animated_webp_is_a_404_before_any_child_runs_and_an_alpha_webp_goes_on_white(client, monkeypatch):
    from wandbild import thumb as thumbs
    real = thumbs._make
    monkeypatch.setattr(thumbs, "_make", lambda *a, **k: pytest.fail("a child was started"))
    assert thumb(client, "moving").status_code == 404
    monkeypatch.setattr(thumbs, "_make", real)
    answer = thumb(client, "clear")
    assert answer.status_code == 200 and Image.open(io.BytesIO(answer.content)).convert("RGB").getpixel((10, 10)) == (255, 255, 255)


def test_a_webp_over_its_pixel_budget_is_a_404(client):
    assert thumb(client, "big").status_code == 404


def test_a_display_upload_still_takes_only_jpeg_and_png():
    from wandbild import upload
    assert upload.sniff(Image_bytes("WEBP")) is None and upload.sniff_vault(Image_bytes("WEBP")) == "webp"


def Image_bytes(kind):
    out = io.BytesIO()
    Image.new("RGB", (8, 8)).save(out, kind)
    return out.getvalue()


def test_a_tall_picture_is_limited_on_its_height_and_a_small_one_is_not_enlarged(client):
    assert Image.open(io.BytesIO(thumb(client, "tall").content)).size == (133, 400)
    assert Image.open(io.BytesIO(thumb(client, "tiny").content)).size == (100, 50)


def test_the_original_is_never_served(client):
    assert thumb(client, "wide").content != (vault.vault_folder() / "pictures" / "wide.jpg").read_bytes()


@pytest.mark.parametrize("card_id", ["nope", "gone", "link", "bad"])
def test_an_unknown_retired_linked_or_unreadable_picture_is_404(client, card_id):
    assert thumb(client, card_id).status_code == 404


def test_a_file_gone_from_the_folder_is_404_even_when_a_thumbnail_was_made(client):
    assert thumb(client, "tiny").status_code == 200
    os.remove(vault.vault_folder() / "pictures" / "tiny.jpg")
    assert thumb(client, "tiny").status_code == 404


def test_it_needs_a_signed_in_caller_and_a_family_caller_may_read(client):
    assert client.get("/api/v1/pictures/wide/thumb").status_code == 401
    made = client.post("/api/v1/people", json={"name": "Mama", "kind": "adult", "role": "family"}, headers=ADMIN).json()
    assert thumb(client, "wide", {"Authorization": f"Bearer {made['token']}"}).status_code == 200


def test_each_thumbnail_is_made_once(client, tmp_path):
    thumb(client, "wide")
    first = list((store.state_dir() / "thumbs").glob("*.jpg"))
    assert len(first) == 1 and first[0].stat().st_mode & 0o077 == 0
    stamp = first[0].stat().st_mtime_ns
    thumb(client, "wide")
    assert first[0].stat().st_mtime_ns == stamp and not list((store.state_dir() / "thumbs").glob("*.part"))


def test_a_picture_over_20_mb_has_no_thumbnail_and_is_not_read(client, monkeypatch):
    from wandbild import upload
    monkeypatch.setattr(upload, "MAX_BYTES", 100)
    assert thumb(client, "wide").status_code == 404
    assert not list((store.state_dir() / "thumbs").glob("*.jpg"))


def test_old_part_files_are_removed_and_a_busy_server_answers_404(client, monkeypatch):
    from wandbild import thumb as thumbs
    place = thumbs.folder()
    old = place / "x-1.part"
    old.write_bytes(b"1")
    os.utime(old, (1, 1))
    assert thumb(client, "wide").status_code == 200 and not old.exists()
    with monkeypatch.context() as short:
        short.setattr(thumbs, "TIMEOUT", 0.05)
        held = [thumbs._slots.acquire() for _ in range(3)]
        try:
            assert thumb(client, "tall").status_code == 404
        finally:
            for _ in held:
                thumbs._slots.release()
    assert thumb(client, "tall").status_code == 200
