"""How a card's `framing` shapes its picture on the screen (#21, slice 2). Pure: numbers in, numbers or style text out.

`framing` is {mode: fit|fill, zoom 1.0-1.5, mat 0-0.10 of the screen height, mat_colour #rrggbb}, checked by
`vault.check_card`. A card without it renders as before: by `trim` and the focal point `focus`. The picture file is
never changed; every number here says what to show of it.
"""
from __future__ import annotations

SCREEN_HEIGHT = 1080  # the design's screen height in pixels: the `mat` share is of this


def window(framing: dict, focus: list[float]) -> tuple[float, float, float, float]:
    """The part of the picture that zoom keeps, as shares cut away, (top, right, bottom, left): a window of 1/zoom of
    each side, centred on `focus` and moved inside the picture."""
    share = 1 / framing["zoom"]
    fx, fy = focus
    left = min(max(fx - share / 2, 0.0), 1 - share)
    top = min(max(fy - share / 2, 0.0), 1 - share)
    return top, 1 - share - left, 1 - share - top, left


def trim_for(card: dict) -> tuple[float, float, float, float]:
    """The shares cut away at the top, right, bottom and left: the zoom window when the card has `framing`, else its
    own `trim`."""
    framing = card.get("framing")
    if framing:
        return window(framing, card["focus"])
    return tuple(float(share) for share in card["trim"])


def mat_px(framing: dict | None, default: int = 0) -> int:
    """The mat's width in pixels; `default` for a card without framing."""
    return round(framing["mat"] * SCREEN_HEIGHT) if framing else default


def cover(card: dict, width: int, height: int) -> dict:
    """A picture that fills a `width` x `height` box, cropped: the window's size, the whole picture's scaled size and
    the offset of its top left corner in the box. The overflow is shared by the focal point inside the window."""
    top, right, bottom, left = trim_for(card)
    window_w, window_h = card["w"] * (1 - left - right), card["h"] * (1 - top - bottom)
    scale = max(width / window_w, height / window_h)
    full_w, full_h = card["w"] * scale, card["h"] * scale
    fx = min(max((card["focus"][0] - left) / (1 - left - right), 0.0), 1.0)
    fy = min(max((card["focus"][1] - top) / (1 - top - bottom), 0.0), 1.0)
    return {"full_w": full_w, "full_h": full_h,
            "left": -(left * full_w + (window_w * scale - width) * fx), "top": -(top * full_h + (window_h * scale - height) * fy)}


def pic_style(card: dict) -> str:
    """The inline style of a small block's picture (a frame the design sizes, filled with `object-fit: cover`). Without
    `framing` only the focal point; with it: fit shows the whole picture, zoom magnifies around the focal point, the mat
    is a border in its colour."""
    x, y = card["focus"]
    framing = card.get("framing")
    style = f"object-position:{x * 100:g}% {y * 100:g}%"
    if not framing:
        return style
    if framing["mode"] == "fit":
        style += ";object-fit:contain"
    if framing["zoom"] > 1:
        style += f";transform:scale({framing['zoom']:g});transform-origin:{x * 100:g}% {y * 100:g}%"
    if framing["mat"] > 0:
        style += f";border:{mat_px(framing)}px solid {framing['mat_colour']}"
    return style
