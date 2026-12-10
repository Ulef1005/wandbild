"""The app token layer: every token in the JSON role list is defined in the CSS, for both themes."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "design/tokens/wandbild-tokens.css").read_text()
ROLES = json.loads((ROOT / "design/tokens/wandbild-tokens.json").read_text())["themes"]


def block(opening: str) -> dict:
    """The declarations of the first rule whose selector starts with `opening`."""
    start = CSS.index(opening)
    body = CSS[CSS.index("{", start) + 1:CSS.index("}", start)]
    return dict(re.findall(r"(--[\w-]+):\s*([^;]+);", body))


def test_the_themes_are_light_and_dark_with_the_same_roles():
    assert set(ROLES) == {"light", "dark"}
    assert set(ROLES["light"]) == set(ROLES["dark"])


def test_every_json_token_is_defined_in_the_css_for_both_themes():
    css_themes = {
        "light": [block(":root {"), block(".tw-light {")],
        "dark": [block(":root:not(.tw-light) {"), block(".tw-dark {")],
    }
    for theme, tokens in ROLES.items():
        for blockset in css_themes[theme]:
            for name, value in tokens.items():
                assert blockset.get(name, "").strip() == value, f"{theme}: {name}"
