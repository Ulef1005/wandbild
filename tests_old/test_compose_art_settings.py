"""Compose applies the art settings (#23, slice 3): Art 100 %, the wall, the frame colour, the shadow box and the label per
kind. The defaults write the page the screens always had. No Chromium."""
import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from wandbild import artsettings, blocks, compose, displaysetup, store, vault

ROOT = Path(__file__).resolve().parent.parent
PICS = ROOT / "design" / "sources" / "blocks" / "pics"
SAMPLE = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
DAY = date(2026, 12, 9)
ONE = [[{"block": "tomorrow"}]]


@pytest.fixture(autouse=True)
def setup():
    store.migrate()


def vault_with(tmp_path, **card):
    folder = tmp_path / "vault"
    (folder / "pictures").mkdir(parents=True)
    shutil.copy(PICS / "sun.jpg", folder / "pictures" / "sun.jpg")
    one = {"id": 1, "title": "Invented", "words": ["sun"], "also": [], "family": "ok", "places": "f", "focus": [0.5, 0.3],
           "trim": [0, 0, 0, 0], "file": "sun.jpg", "private": False, "w": 800, "h": 600, "artist": "A. Painter", **card}
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [one]}))
    vault.import_(folder)
    return folder


def page(tmp_path, share="3/4", display_id=None, **card):
    folder = vault_with(tmp_path, **card)
    template = {"art": "1"} if share == "1" else {"art": share, "side": "left", "columns": 1}
    made = compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", folder=folder, remember=False)
    return made.template_html(template, [] if share == "1" else ONE, "sun", DAY, "t", display_id=display_id)


def classes(html):
    return re.search(r'<main class="([^"]*)"', html).group(1).split()


def test_the_defaults_write_the_page_the_screens_always_had(tmp_path):
    whole = page(tmp_path / "a", "1")
    beside = page(tmp_path / "b")
    assert 'class="hang' not in whole and "framed" not in classes(whole) and "wall-day" in classes(whole)
    assert "framed" in classes(beside) and 'class="sign"' in beside
    assert beside.count("<style>") == 1  # no extra CSS
    assert "color-mix" not in beside and "wall-warm-grey" not in beside


def test_art_100_hangs_framed_on_the_white_wall_when_chosen(tmp_path):
    artsettings.put({"art_full": "white-wall"})
    html = page(tmp_path, "1")
    assert "framed" in classes(html) and "art-all" in classes(html)
    assert re.search(r'<div class="art"><div class="hang"', html) and 'class="sign"' in html


def test_the_wall_follows_the_setting_and_slot_keeps_the_templates_own(tmp_path):
    artsettings.put({"wall": "white"})
    assert "wall-white" in classes(page(tmp_path / "a")) and "wall-day" not in classes(page(tmp_path / "b"))
    artsettings.put({"wall": "warm-grey"})
    beside = page(tmp_path / "c")
    assert "wall-warm-grey" in classes(beside) and ".tpl.framed.wall-warm-grey{--w:#E4E0DA}" in beside
    assert "wall-warm-grey" in classes(page(tmp_path / "d", "1"))
    artsettings.put({"wall": "slot"})
    assert "wall-day" in classes(page(tmp_path / "e", "1"))


def test_a_frame_colour_replaces_the_mat_and_the_edges_follow_it(tmp_path):
    artsettings.put({"frame_colour": "#8b5a2b"})
    html = page(tmp_path)
    hang = re.search(r'<div class="hang" style="([^"]*)"', html).group(1)
    assert hang.startswith("--fc:#8b5a2b;--dk:color-mix(") and "--lt:color-mix(" in hang and "oklch(.88" not in hang


def test_the_shadow_box_off_leaves_the_picture_flat(tmp_path):
    assert ".tpl .hang::after{display:none}" not in page(tmp_path / "a")
    artsettings.put({"shadow_box": False})
    assert ".tpl .hang::after{display:none}" in page(tmp_path / "b")


@pytest.mark.parametrize("kind, switch", [("artwork", "artworks"), ("drawing", "drawings"), ("photo", "photos"), ("poster", "posters")])
def test_a_label_off_hides_the_sign_of_that_kind_only(tmp_path, kind, switch):
    artsettings.put({"label": {switch: False}})
    assert 'class="sign"' not in page(tmp_path / "off", kind=kind)
    artsettings.put({"label": {switch: True}})
    assert 'class="sign"' in page(tmp_path / "on", kind=kind)


def test_a_display_uses_its_own_settings_and_the_house_the_rest(tmp_path):
    first = displaysetup.create("Hall", "web", "1920x1080")[0]["id"]
    second = displaysetup.create("Kitchen", "web", "1920x1080")[0]["id"]
    artsettings.put({"wall": "white"})
    artsettings.put({"wall": "warm-grey"}, second)
    assert "wall-white" in classes(page(tmp_path / "a", display_id=first))
    assert "wall-warm-grey" in classes(page(tmp_path / "b", display_id=second))


def test_settings_that_cannot_be_read_leave_the_defaults(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("gone")
    monkeypatch.setattr(artsettings, "get", broken)
    assert "wall-day" in classes(page(tmp_path, "1"))


def test_a_display_that_is_gone_uses_the_houses_settings(tmp_path):
    artsettings.put({"wall": "white"})
    assert "wall-white" in classes(page(tmp_path, display_id=9999))


def framing_of(mode, mat):
    return {"framing": {"mode": mode, "zoom": 1.0, "mat": mat, "mat_colour": "#f4efe6"}}


@pytest.mark.parametrize("mode", ["fit", "fill"])
def test_a_card_with_mat_0_has_no_mat_at_all_beside_data_and_on_the_white_wall(tmp_path, mode):
    artsettings.put({"art_full": "white-wall"})
    for share in ("3/4", "1"):
        html = page(tmp_path / f"{mode}{share.replace('/', '')}", share, **framing_of(mode, 0))
        assert 'class="hang' not in html and 'class="sign"' not in html  # no hang, no frame, no sign
        art = re.search(r'<div class="art"( style="[^"]*")?><img [^>]*style="([^"]*)"', html)
        assert art, html
        assert "border:0px solid" in art.group(2) and "- 0px" in art.group(2) and "100px" not in art.group(2) and "232px" not in art.group(2)
        assert ("cover" if mode == "fill" else "contain") in art.group(2)


@pytest.mark.parametrize("mode", ["fit", "fill"])
def test_a_card_with_a_mat_still_hangs_and_a_card_without_framing_is_unchanged(tmp_path, mode):
    matted = page(tmp_path / "a", **framing_of(mode, 0.03))
    assert 'class="hang"' in matted and "border:32px solid #f4efe6" in matted and 'class="sign"' in matted
    plain = page(tmp_path / "b")
    assert 'class="hang"' in plain and 'class="sign"' in plain and "border:" not in re.search(r'<div class="hang" style="([^"]*)"', plain).group(1)


def test_a_texture_wall_covers_the_art_area_of_a_framed_page_only(tmp_path):
    """#24: the file of the wall paints the art area (the data column stays white); the defaults and Art 100 % are untouched."""
    for wall in ("plaster", "brick", "wood-panel"):
        artsettings.put({"wall": wall})
        beside = page(tmp_path / wall)
        assert f"/design/textures/walls/{wall}.jpg" in beside and ".tpl.framed .art{background:url(" in beside
        assert (ROOT / "design" / "textures" / "walls" / f"{wall}.jpg").is_file()
        assert "textures/walls" not in page(tmp_path / (wall + "-all"), "1")  # Art 100 % approved: no frame, no wall paint
    artsettings.put({"wall": "slot"})
    assert "textures" not in page(tmp_path / "slot")


def test_the_wood_frame_is_a_44_px_moulding_without_bevel_and_the_picture_gives_room(tmp_path):
    plain = page(tmp_path / "a")
    assert "textures/frames" not in plain and plain.count("<style>") == 1
    artsettings.put({"frame": "wood"})
    wood = page(tmp_path / "b")
    assert "/design/textures/frames/wood-frame.jpg" in wood and "border:44px solid" in wood and ".tpl .hang::before{display:none}" in wood
    assert "max-width:calc(100% - 120px);max-height:calc(100% - 252px)" in wood and ".tpl .hang img{max-height:688px}" in wood
    assert (ROOT / "design" / "textures" / "frames" / "wood-frame.jpg").is_file()
    assert "textures/frames" not in page(tmp_path / "c", "1")  # Art 100 % approved: no hang


def test_a_card_with_its_own_framing_gets_the_moulding_in_place_of_its_mat(tmp_path):
    own = {"framing": {"mode": "fit", "zoom": 1, "mat": 0.04, "mat_colour": "#223344"}}
    solid = page(tmp_path / "a", **own)
    assert "border:" in re.search(r'class="hang" style="([^"]*)"', solid).group(1)
    artsettings.put({"frame": "wood"})
    wood = page(tmp_path / "b", **own)
    hang = re.search(r'class="hang" style="([^"]*)"', wood).group(1)
    assert "border:" not in hang and "223344" not in hang.replace("--fc:#223344", "")  # the moulding is the CSS's, no mat border inline
    assert "100cqw - 188px" in wood  # 100 beside plus twice the 44 px moulding


@pytest.mark.parametrize("frame, slice_", [("carved-walnut", "118 120 119 120"), ("carved-black", "113"), ("carved-gilt", "137 141 137 140")])
def test_a_carved_frame_is_a_72_px_moulding_of_its_file_and_the_picture_gives_room(tmp_path, frame, slice_):
    artsettings.put({"frame": frame})
    html = page(tmp_path / "a")
    assert f"/design/textures/frames/{frame}.png) {slice_} / 72px stretch" in html and "border:72px solid" in html
    assert ".tpl .hang::before{display:none}" in html and "max-width:calc(100% - 176px);max-height:calc(100% - 308px)" in html
    assert ".tpl .hang img{max-height:632px}" in html and ".tpl .art.has-cr .hang{max-height:calc(100% - 342px)}" in html
    assert (ROOT / "design" / "textures" / "frames" / f"{frame}.png").is_file()
    assert "textures/frames" not in page(tmp_path / "b", "1")  # Art 100 % approved: no hang


def test_the_carved_files_have_no_white_outside_the_frame():
    """The generator's white corners are transparent (make-carved-frames.py), so no white shows against a wall."""
    from PIL import Image
    for name in ("walnut", "black", "gilt"):
        image = Image.open(ROOT / "design" / "textures" / "frames" / f"carved-{name}.png")
        assert image.mode == "RGBA"
        width, height = image.size
        for corner in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
            red, green, blue, alpha = image.getpixel(corner)
            assert alpha == 0 or min(red, green, blue) < 235, (name, corner)
