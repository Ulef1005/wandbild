"""Framing in compose (#275, #21 slice 2): zoom window, fit and fill, mat; a card with only `trim` renders as before."""
from datetime import date

import pytest

from wandbild import blocks, framing, vault

FRAME = {"mode": "fit", "zoom": 1.0, "mat": 0.0, "mat_colour": "#f4efe6"}
CARD = {"uri": "file:///v/pictures/a.jpg", "sha256": "ab" * 32, "w": 1000, "h": 2000, "focus": [0.5, 0.5], "trim": [0.1, 0, 0.1, 0],
        "title": "Junge Frau", "artist": "Invented", "year": "1662", "technique": "oil"}


def block(card):
    entry = {"block": "picture", "at": 4, "word": "winter"}
    return blocks.render(entry, blocks.Part(blocks.SAMPLE if hasattr(blocks, "SAMPLE") else {}), date(2026, 12, 9), lambda *a: "", "s/4", lambda *a: card)


def test_zoom_one_shows_the_whole_picture_and_a_larger_zoom_a_window_round_the_focus():
    assert framing.window({**FRAME, "zoom": 1.0}, [0.5, 0.5]) == (0, 0, 0, 0)
    top, right, bottom, left = framing.window({**FRAME, "zoom": 1.25}, [0.5, 0.5])
    assert (top, bottom, left, right) == pytest.approx((0.1, 0.1, 0.1, 0.1))


def test_the_window_stays_inside_the_picture():
    for focus in ([0, 0], [1, 1], [0.05, 0.95], [0.5, 0.5]):
        top, right, bottom, left = framing.window({**FRAME, "zoom": 1.5}, focus)
        assert min(top, right, bottom, left) >= -1e-9 and top + bottom == pytest.approx(1 / 3) and left + right == pytest.approx(1 / 3)


def test_a_card_without_framing_uses_its_trim_and_the_design_border():
    assert framing.trim_for(CARD) == (0.1, 0.0, 0.1, 0.0)
    markup = block(CARD)
    assert '<div class="box" style="width:285px;height:446px">' in markup and "border:" not in markup
    assert "width:269.0px;height:537.5px;left:0.0px;top:-53.8px" in markup
    assert framing.pic_style({"focus": [0.2, 0.7]}) == "object-position:20% 70%"


def test_framing_replaces_trim_and_zoom_crops_the_picture():
    markup = block({**CARD, "framing": {**FRAME, "zoom": 1.25}})
    # window 0.8 x 0.8 of 1000 x 2000: 800 x 1600, ratio 0.5: 430 high, 215 wide; the full picture 268.75 x 537.5
    assert "width:268.8px;height:537.5px;left:-26.9px;top:-53.7px" in markup and 'style="width:215px;height:430px;border:0px solid #f4efe6"' in markup


def test_the_mat_is_a_border_of_its_width_and_colour():
    markup = block({**CARD, "framing": {**FRAME, "mat": 0.05, "mat_colour": "#112233"}})
    assert framing.mat_px({**FRAME, "mat": 0.05}) == 54
    # the whole picture, framing replaces trim; the mat takes its width from the picture, so the box keeps its 446
    assert "border:54px solid #112233" in markup and 'style="width:277px;height:446px;border' in markup


def test_fill_crops_the_picture_to_the_whole_area_round_the_focus():
    card = {**CARD, "w": 4000, "h": 1000, "framing": {**FRAME, "mode": "fill"}, "focus": [0.0, 0.5]}
    markup = block(card)
    assert '<div class="box" style="width:820px;height:430px;border:0px solid #f4efe6">' in markup
    place = framing.cover(card, 820, 430)
    assert place["full_h"] == pytest.approx(430) and place["full_w"] == pytest.approx(1720) and place["left"] == pytest.approx(0)
    right = framing.cover({**card, "focus": [1.0, 0.5]}, 820, 430)
    assert right["left"] == pytest.approx(-(1720 - 820))


def test_a_small_block_picture_gets_fit_zoom_and_mat_in_its_style():
    style = framing.pic_style({"focus": [0.25, 0.5], "framing": {"mode": "fit", "zoom": 1.5, "mat": 0.02, "mat_colour": "#ffffff"}})
    # zoom 1.5 round x 0.25: the window starts at the left edge and spans a third less; the focal point reads 37.5% of the way inside it
    assert style == ("object-position:37.5% 50%;object-fit:contain;"
                     "object-view-box:inset(16.6667% 33.3333% 16.6667% 0%);border:22px solid #ffffff")
    assert "object-fit" not in framing.pic_style({"focus": [0.5, 0.5], "framing": {**FRAME, "mode": "fill"}})


def test_a_colour_that_is_not_a_hex_never_reaches_the_style():
    bad = {"focus": [0.5, 0.5], "framing": {**FRAME, "mat": 0.05, "mat_colour": 'red" onerror="x'}}
    assert 'onerror' not in framing.pic_style(bad) and framing.colour(bad["framing"]) == framing.SAFE_COLOUR
    assert "onerror" not in block({**CARD, "framing": bad["framing"]})


def test_pick_carries_framing_only_for_a_framed_card(tmp_path, monkeypatch):
    from wandbild import store
    monkeypatch.setenv("APP_VAULT", str(tmp_path))
    (tmp_path / "pictures").mkdir()
    (tmp_path / "pictures" / "a.jpg").write_bytes(b"x")
    (tmp_path / "pictures" / "b.jpg").write_bytes(b"x")
    store.migrate()
    sha = vault._sha256(tmp_path / "pictures" / "a.jpg")
    base = {"title": "t", "words": ["rain"], "also": [], "family": "ok", "places": "w", "focus": [0.5, 0.5], "trim": [0, 0, 0, 0], "private": False, "w": 8, "h": 6}
    store.save_vault_cards([("a", {**base, "id": "a", "file": "a.jpg", "framing": FRAME}, sha, "2026-12-14T00:00:00+01:00", None),
                            ("b", {**base, "id": "b", "file": "b.jpg"}, sha, "2026-12-14T00:00:00+01:00", None)])
    framed = vault.pick("rain", "w", "x/1", date(2026, 12, 14), remember=False, avoid={"b"})
    plain = vault.pick("rain", "w", "x/2", date(2026, 12, 14), remember=False, avoid={"a"})
    assert framed["framing"] == FRAME and "framing" not in plain


# --- the big art area (#346) ---------------------------------------------------------------------------------------
import json
import shutil
from pathlib import Path

from wandbild import artsettings, compose, store

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = json.loads((ROOT / "wandbild" / "plugins" / "hallway" / "sample.json").read_text())
ONE = [[{"block": "tomorrow"}]]
DAY = date(2026, 12, 9)


def art_page(tmp_path, card_extra, fraction="2/3"):
    store.migrate()
    folder = tmp_path / "vault"
    (folder / "pictures").mkdir(parents=True)
    shutil.copy(ROOT / "design" / "sources" / "blocks" / "pics" / "sun.jpg", folder / "pictures" / "sun.jpg")
    card = {"id": 1, "title": "Invented", "words": ["sun"], "also": [], "family": "ok", "places": "f", "focus": [0.5, 0.5],
            "trim": [0, 0, 0, 0], "file": "sun.jpg", "private": False, "w": 800, "h": 600, **card_extra}
    (folder / "cards.json").write_text(json.dumps({"list": vault.word_list(), "cards": [card]}))
    vault.import_(folder)
    template = {"art": fraction} if fraction == "1" else {"art": fraction, "side": "left", "columns": 1}
    composer = compose.Composer(lambda name: blocks.Part(SAMPLE), state=tmp_path / "state", folder=folder, remember=False)
    return composer.template_html(template, [] if fraction == "1" else ONE, "sun", DAY, "t")


def test_a_card_without_framing_and_one_with_only_trim_render_the_big_art_as_before(tmp_path):
    plain = art_page(tmp_path / "a", {})
    trimmed = art_page(tmp_path / "b", {"trim": [0.1, 0, 0.1, 0]})
    for html in (plain, trimmed):
        assert "container-type" not in html and "object-view-box" not in html
        assert '<div class="hang" style="--fc:oklch(.88 .022 85);--dk:oklch(.78 .022 85);--lt:oklch(.97 .013 85)"><img src=' in html
    assert plain.count("<img") == 1 and 'alt="" data-sha256="' in plain


def test_a_framed_card_on_the_white_wall_hangs_with_its_mat_width_and_colour(tmp_path):
    html = art_page(tmp_path, {"framing": {"mode": "fit", "zoom": 1.0, "mat": 0.05, "mat_colour": "#112233"}})
    assert "border:54px solid #112233;--fc:#112233" in html
    assert '<div class="art" style="container-type:size">' in html and "object-fit:contain" in html


def test_fill_zoom_and_the_focal_point_crop_the_big_art_as_the_small_blocks_do(tmp_path):
    framed = {"mode": "fill", "zoom": 1.5, "mat": 0.0, "mat_colour": "#f4efe6"}
    html = art_page(tmp_path, {"framing": framed, "focus": [0.2, 0.7]})
    small = framing.pic_style({"focus": [0.2, 0.7], "framing": framed})
    for part in small.split(";"):
        if part.startswith("object-"):
            assert part in html
    assert "object-fit:cover" in html


def test_the_zoom_window_is_cut_from_the_right_sides_and_a_thin_picture_keeps_its_ratio():
    card = {**CARD, "focus": [0.0, 0.0], "w": 1, "h": 3_000_000, "framing": {**FRAME, "zoom": 2.0}}
    look = framing.art_style(card, False)["img"]
    assert "object-view-box:inset(0% 50% 50% 0%)" in look and "object-position:0% 0%" in look
    assert "0.000000" not in look and "/ 0," not in look


def test_at_full_screen_the_mat_is_the_pictures_own_border(tmp_path):
    html = art_page(tmp_path, {"framing": {"mode": "fit", "zoom": 1.0, "mat": 0.03, "mat_colour": "#abcdef"}}, "1")
    assert "box-sizing:border-box;border:32px solid #abcdef" in html and 'class="hang' not in html


def test_a_stored_mat_colour_that_is_not_a_colour_never_reaches_the_style():
    card = {**CARD, "framing": {**FRAME, "mat": 0.02, "mat_colour": "red;}</style><x"}}
    for hung in (True, False):
        text = ";".join(framing.art_style(card, hung).values())
        assert "red" not in text and "#f4efe6" in text


@pytest.mark.skipif(not __import__("test_render").chromium_runs(), reason="needs Chromium")
@pytest.mark.parametrize("mode, fraction", [("fit", "2/3"), ("fill", "2/3"), ("fit", "1"), ("fill", "1")])
def test_the_big_art_fits_its_area_in_a_real_browser(tmp_path, mode, fraction):
    import os

    from playwright.sync_api import sync_playwright
    html = art_page(tmp_path, {"framing": {"mode": mode, "zoom": 1.25, "mat": 0.04, "mat_colour": "#223344"}}, fraction)
    page_file = tmp_path / "page.html"
    page_file.write_text(html)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(page_file.as_uri())
        box = page.evaluate("""() => { const a = document.querySelector('.art').getBoundingClientRect();
            const i = document.querySelector('.art img').getBoundingClientRect();
            const h = document.querySelector('.hang'); const hb = h && h.getBoundingClientRect();
            return {a: [a.width, a.height], i: [i.width, i.height], h: hb && [hb.width, hb.height]}; }""")
        browser.close()
    outer = box["h"] or box["i"]  # the framed box, mat included
    room = [box["a"][0] - (100 if box["h"] else 68), box["a"][1] - (232 if box["h"] else 68)]  # the hang keeps room for its sign; the design's mount has 34 px padding
    assert outer[0] <= room[0] + 1 and outer[1] <= room[1] + 1
    if mode == "fill":  # it takes the whole room
        assert abs(outer[0] - room[0]) < 2 and abs(outer[1] - room[1]) < 2
    else:  # the whole window, in its own ratio
        inner = box["i"] if box["h"] else [box["i"][0] - 86, box["i"][1] - 86]
        assert abs(inner[0] / inner[1] - 800 * 0.8 / (600 * 0.8)) < 0.01


@pytest.mark.skipif(not __import__("test_render").chromium_runs(), reason="needs Chromium")
@pytest.mark.parametrize("wall, frame, width", [("brick", "wood", 44), ("wood-panel", "wood", 44), ("plaster", "wood", 44),
                                                ("brick", "carved-walnut", 72), ("brick", "carved-black", 72), ("brick", "carved-gilt", 72),
                                                ("plaster", "carved-gilt", 72)])
@pytest.mark.parametrize("w, h", [(800, 800), (900, 600), (1600, 900), (600, 1000)])
@pytest.mark.parametrize("own", [False, True])
def test_the_wood_frame_stays_inside_the_art_area_at_every_ratio(tmp_path, wall, frame, width, w, h, own):
    """#24: the wood (44 px) or carved (72 px) moulding on a texture wall, no bevel: inside the art area, clear of the sign."""
    import os

    from playwright.sync_api import sync_playwright
    store.migrate()
    artsettings.put({"wall": wall, "frame": frame})
    extra = {"w": w, "h": h, "artist": "A. Painter"}
    if own:
        extra["framing"] = {"mode": "fit", "zoom": 1, "mat": 0.04, "mat_colour": "#223344"}
    html = art_page(tmp_path, extra, "2/3")
    page_file = tmp_path / "page.html"
    page_file.write_text(html)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("APP_CHROMIUM") or None)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(page_file.as_uri())
        box = page.evaluate("""() => { const a = document.querySelector('.art').getBoundingClientRect();
            const h = document.querySelector('.hang').getBoundingClientRect(); const s = document.querySelector('.sign').getBoundingClientRect();
            const c = getComputedStyle(document.querySelector('.hang')); const g = getComputedStyle(document.querySelector('.art'));
            return {a: [a.left, a.top, a.right, a.bottom], h: [h.left, h.top, h.right, h.bottom], s: [s.top, s.bottom], border: c.borderTopWidth,
                    image: c.borderImageSource, wall: g.backgroundImage, before: getComputedStyle(document.querySelector('.hang'), '::before').display}; }""")
        browser.close()
    assert box["border"] == f"{width}px" and (frame == "wood" and "wood-frame.jpg" in box["image"] or f"{frame}.png" in box["image"])
    assert f"{wall}.jpg" in box["wall"] and box["before"] == "none"
    a, h = box["a"], box["h"]
    assert h[0] >= a[0] + 10 and h[2] <= a[2] - 10 and h[1] >= a[1] and h[3] <= box["s"][0]  # inside the art area, above its sign
    assert box["s"][1] <= a[3] + 1
