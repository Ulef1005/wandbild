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
