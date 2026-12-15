"""How a card's `framing` shapes its picture on the screen (#21, slice 2). Pure: numbers in, numbers or style text out.

`framing` is {mode: fit|fill, zoom 1.0-1.5, mat 0-0.10 of the screen height, mat_colour #rrggbb}, checked by
`vault.check_card`. A card without it renders as before: by `trim` and the focal point `focus`. The picture file is
never changed; every number here says what to show of it.
"""
from __future__ import annotations

SCREEN_HEIGHT = 1080  # the design's screen height in pixels: the `mat` share is of this
SAFE_COLOUR = "#f4efe6"  # the mat's colour when a stored value is not #rrggbb (it never is, after check_card)


def colour(framing: dict) -> str:
    """The mat colour, checked again where it enters a page's style: only #rrggbb passes."""
    value = framing.get("mat_colour")
    ok = isinstance(value, str) and len(value) == 7 and value[0] == "#" and not set(value[1:].lower()) - set("0123456789abcdef")
    return value if ok else SAFE_COLOUR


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


def _view(card: dict) -> list[str]:
    """object-position (the focal point, read inside the zoom window) and, with zoom, the object-view-box."""
    x, y = card["focus"]
    framing = card["framing"]
    parts = []
    if framing["zoom"] > 1:
        top, right, bottom, left = window(framing, card["focus"])
        x = min(max((x - left) / (1 - left - right), 0.0), 1.0)
        y = min(max((y - top) / (1 - top - bottom), 0.0), 1.0)
        parts.append(f"object-view-box:inset({top * 100:g}% {right * 100:g}% {bottom * 100:g}% {left * 100:g}%)")
    return [f"object-position:{x * 100:g}% {y * 100:g}%"] + parts


SIGN_ROOM = 232      # below a hung picture: the frame and a sign of two lines
SIGN_ROOM_CREDIT = 266  # with the credit line the sign can be five lines high in a narrow area (#301)


def art_style(card: dict, hung: bool, room: int = SIGN_ROOM, frame: int | None = None) -> dict[str, str]:
    """The big art area's look for a card that has `framing`: {"art", "img", "hang"} style text (`hang` is empty
    unless `hung`). The art area is a size container, so its box is worked out in CSS (cqw, cqh): fit puts the whole zoom window
    in the area, fill covers it. The mat is the picture's own border, or, on the white wall (`hung`, which keeps room for
    the frame and the sign: 100 px beside, `room` px below, 232 by default) the hang's border. A hung picture in a moulding (`frame`, its width in px: the wood frame, #24) has no mat: the moulding
    takes the mat's place in the sums and the hang's border is left to the page's CSS. The picture is never changed."""
    framing = card["framing"]
    mat = frame if hung and frame is not None else mat_px(framing)
    top, right, bottom, left = window(framing, card["focus"])
    ratio = card["w"] * (1 - left - right) / (card["h"] * (1 - top - bottom))
    across = f"100cqw - {100 + 2 * mat}px" if hung else f"100cqw - {2 * mat}px"
    down = f"100cqh - {room + 2 * mat}px" if hung else f"100cqh - {2 * mat}px"
    own = "" if hung else f"{2 * mat}px"
    if framing["mode"] == "fill":
        width, height, fit = f"calc({across} + {own or '0px'})", f"calc({down} + {own or '0px'})", "cover"
    else:
        add = f" + {own}" if own else ""
        width = f"calc(min({across}, ({down}) * {ratio:.9g}){add})"
        height = f"calc(min(({across}) / {ratio:.9g}, {down}){add})"
        fit = "contain"
    img = [f"width:{width}", f"height:{height}", "max-width:none", "max-height:none", f"object-fit:{fit}", *_view(card)]
    box = f"{mat}px solid {colour(framing)}"
    if hung:
        return {"art": "container-type:size", "img": ";".join(img),
                "hang": f"--fc:{colour(framing)}" if frame is not None else f"border:{box};--fc:{colour(framing)}"}
    return {"art": "container-type:size", "img": ";".join([*img, "box-sizing:border-box", f"border:{box}"]), "hang": ""}


def pic_style(card: dict) -> str:
    """The inline style of a small block's picture (a frame the design sizes, filled with `object-fit: cover`). Without
    `framing` only the focal point. With it: fit shows the whole picture (`contain`), zoom cuts the window out of the
    picture and the frame clips it (`object-view-box`), the focal point is then read inside the window, and the mat is a
    border in its colour."""
    x, y = card["focus"]
    framing = card.get("framing")
    if not framing:
        return f"object-position:{x * 100:g}% {y * 100:g}%"
    parts = []
    if framing["zoom"] > 1:
        top, right, bottom, left = window(framing, card["focus"])
        x = min(max((x - left) / (1 - left - right), 0.0), 1.0)
        y = min(max((y - top) / (1 - top - bottom), 0.0), 1.0)
        parts.append(f"object-view-box:inset({top * 100:g}% {right * 100:g}% {bottom * 100:g}% {left * 100:g}%)")
    parts.insert(0, f"object-position:{x * 100:g}% {y * 100:g}%")
    if framing["mode"] == "fit":
        parts.insert(1, "object-fit:contain")
    if framing["mat"] > 0:
        parts.append(f"border:{mat_px(framing)}px solid {colour(framing)}")
    return ";".join(parts)
