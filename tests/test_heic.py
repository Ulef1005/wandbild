"""HEIC is optional (#281): read only when `pillow-heif` is installed, skipped like any unreadable picture when not.
The package is never in requirements.txt (its binary wheels are GPLv2); the tests with it skip when it is absent."""
import hashlib
import io
from datetime import datetime, timezone

import pytest
from PIL import Image

from test_imports import Provider, home, start  # noqa: F401 - the fixture and the stand-in provider
from wandbild import imports, store, thumb, upload, vault

FAKE = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00heicmif1" + b"\x00" * 64  # the header only: enough to be named a HEIC
NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def heic_bytes():
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    out = io.BytesIO()
    try:
        Image.new("RGB", (64, 48), (20, 90, 160)).save(out, "HEIF")
    except OSError:
        pytest.skip("pillow-heif has no encoder here")
    return out.getvalue()


def test_without_the_reader_a_heic_is_skipped_as_unreadable_and_the_batch_goes_on(home, monkeypatch):
    monkeypatch.setattr(upload, "heif_available", lambda: False)
    assert upload.is_heic(FAKE) and upload.sniff_vault(FAKE) is None
    jpg = Image.new("RGB", (60, 40), (200, 30, 30))
    out = io.BytesIO()
    jpg.save(out, "JPEG")
    job = start(("a.heic", FAKE), ("b.jpg", out.getvalue()))
    done = imports.run(job, transport=Provider(), now=NOW)
    items = {item["name"]: item for item in done["items"]}
    assert items["a.heic"]["state"] == "failed" and items["a.heic"]["error"] == "the picture cannot be read"
    assert items["b.jpg"]["state"] in ("done", "skipped") and done["state"] == "done"
    sha = hashlib.sha256(FAKE).hexdigest()
    place = home / "state" / "vault" / "pictures"
    place.mkdir(parents=True, exist_ok=True)
    (place / f"{sha}.heic").write_bytes(FAKE)
    store.add_app_card("x", {"id": "x", "file": f"{sha}.heic", "title": "x", "words": ["rain"], "also": [], "family": "ok",
                             "places": "w", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False, "w": 8, "h": 6},
                       sha, NOW.isoformat())
    with pytest.raises(thumb.NoThumb, match="cannot be read"):
        thumb.for_card("x")


def test_with_the_reader_a_heic_imports_and_gets_a_thumbnail(home):
    data = heic_bytes()
    assert upload.sniff_vault(data) == "heic"
    job = start(("a.heic", data))
    done = imports.run(job, transport=Provider(), now=NOW)
    item = done["items"][0]
    assert item["state"] == "done"
    card = store.vault_cards()[item["card_id"]]["card"]
    assert card["file"].endswith(".heic") and (card["w"], card["h"]) == (64, 48)
    made = thumb.for_card(item["card_id"])
    assert Image.open(made).size == (64, 48)


def test_a_jpeg_whose_header_spells_a_heic_box_is_still_a_jpeg(monkeypatch):
    monkeypatch.setattr(upload, "heif_available", lambda: False)
    tricky = b"\xff\xd8\xff\xe1\x66\x74ypheic" + b"\x00" * 32  # bytes 4 to 11 read `ftypheic`
    assert upload.is_heic(tricky) and upload.sniff_vault(tricky) == "jpeg"


def test_a_heic_card_is_never_picked_for_a_tv(home):
    pytest.importorskip("pillow_heif")
    data = heic_bytes()
    job = start(("a.heic", data))
    done = imports.run(job, transport=Provider(family="ok"), now=NOW)
    card_id = done["items"][0]["card_id"]
    assert vault.card(card_id) is None and store.vault_cards()[card_id]["card"]["family"] == "ok"
