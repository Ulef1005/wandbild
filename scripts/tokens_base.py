"""The colours of Wandbild: one list for light and one for dark, at the top of web/app.css.

    python3 scripts/tokens_base.py check    fail when a text colour is too weak on a ground it is used on (scripts/check.sh)

The app reads them there; the docs theme and the website take them from there through `colours`. Standard library only.
"""
import re
import sys
from pathlib import Path

CSS = Path(__file__).resolve().parent.parent / "web/app.css"
TEXT = (("ink", "wall"), ("ink", "lit"), ("ink", "sheet"), ("ink", "paper"), ("ink", "press"), ("ink", "floor"), ("soft", "wall"),
        ("soft", "sheet"), ("soft", "paper"), ("tint", "wall"), ("tint", "sheet"), ("tint", "paper"), ("on-main", "main"),
        ("alert", "paper"), ("alert", "wall"), ("alert", "sheet"))


def colours() -> dict[str, dict[str, str]]:
    """{"light": {"wall": "#e9eae6", ...}, "dark": {...}}; dark holds every name, changed or not."""
    light, dark = (dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{3,6})\b", block))
                   for block in re.findall(r":root\s*\{(.*?)\}", CSS.read_text(encoding="utf-8"), flags=re.S)[:2])
    return {"light": light, "dark": light | dark}


def _light(colour: str) -> float:
    digits = colour.lstrip("#")
    digits = "".join(c * 2 for c in digits) if len(digits) == 3 else digits
    parts = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in parts)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(one: str, other: str) -> float:
    high, low = sorted((_light(one), _light(other)), reverse=True)
    return (high + .05) / (low + .05)


def check() -> int:
    weak = [f"{scheme}: {text} on {ground} is {found:.2f}, needs 4.5" for scheme, known in colours().items()
            for text, ground in TEXT if (found := contrast(known[text], known[ground])) < 4.5]
    print("\n".join(weak) or f"Colours OK: {len(TEXT) * 2} pairs reach 4.5 to 1")
    return 1 if weak else 0


if __name__ == "__main__":
    sys.exit({"check": check}[sys.argv[1]]())
