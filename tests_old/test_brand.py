"""The approved brand files as the web app uses them, and the brand texts' own links (App Standard, Identity & Design)."""
import hashlib
import json
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "design"
INDEX = (ROOT / "web/index.html").read_text()
MANIFEST = json.loads((ROOT / "web/manifest.webmanifest").read_text())
TOKENS = json.loads((DESIGN / "tokens/wandbild-tokens.json").read_text())["themes"]


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", data[16:24])


def test_every_icon_has_the_size_in_its_name():
    icons = sorted((DESIGN / "app-icon").glob("icon-*.png"))
    assert {int(re.search(r"\d+", p.name)[0]) for p in icons} == {120, 152, 167, 180, 192, 512, 1024}
    for path in icons:
        side = int(re.search(r"\d+", path.name)[0])
        assert png_size(path) == (side, side), path.name
    assert png_size(DESIGN / "app-icon/favicon-32.png") == (32, 32)
    assert png_size(DESIGN / "app-icon/splash-light.png") == png_size(DESIGN / "app-icon/splash-dark.png") == (1170, 2532)


def test_the_manifest_names_real_icons_and_one_maskable():
    for icon in MANIFEST["icons"]:
        side = int(icon["sizes"].split("x")[0])
        assert png_size(ROOT / icon["src"].lstrip("/")) == (side, side), icon["src"]
    assert [i["src"] for i in MANIFEST["icons"] if i.get("purpose") == "maskable"] == ["/design/app-icon/icon-512-maskable.png"]


def test_the_page_links_the_favicon_the_home_screen_icon_and_both_start_pictures():
    links = re.findall(r'<link rel="(icon|apple-touch-icon|apple-touch-startup-image)" href="([^"]+)"', INDEX)
    assert [name for _, name in links] == [f"/design/app-icon/{n}" for n in (
        "favicon.svg", "favicon-32.png", "icon-180.png", "splash-light.png", "splash-dark.png")]
    assert all((ROOT / name.lstrip("/")).is_file() for _, name in links)


def test_the_browser_colours_are_the_page_colours_from_the_tokens():
    found = re.findall(r'name="theme-color" content="(#\w+)" media="\(prefers-color-scheme: (\w+)\)"', INDEX)
    assert {theme: colour.upper() for colour, theme in found} == {t: TOKENS[t]["--tw-bg"].upper() for t in ("light", "dark")}
    assert MANIFEST["background_color"].upper() == MANIFEST["theme_color"].upper() == TOKENS["light"]["--tw-bg"].upper()


def test_the_font_files_match_their_recorded_hashes_and_the_app_loads_them():
    recorded = dict(re.findall(r"^([0-9a-f]{64})  (\S+)$", (DESIGN / "fonts/README.txt").read_text(), re.M))
    sums = {v: k for k, v in recorded.items()}
    files = sorted(p.name for p in (DESIGN / "fonts").glob("hanken-*.woff2"))
    assert sorted(sums) == files
    for name in files:
        assert hashlib.sha256((DESIGN / "fonts" / name).read_bytes()).hexdigest() == sums[name], name
    css = (ROOT / "web/app.css").read_text()
    assert re.findall(r"font-family: '?([\w ]+)'?;.*?font-weight: (\d+)", css) == [("Hanken Grotesk", w) for w in ("400", "600", "800")]


def test_every_id_and_file_the_brand_guide_names_exists():
    """Approvals are quoted in the pull requests; what stays checkable here is that every component and screen id
    the guide names exists, and that every component folder is named by the guide."""
    guide = (DESIGN / "BRAND.md").read_text()
    for target in re.findall(r"\]\(([^)#]+)\)", guide):
        assert target.startswith("http") or (DESIGN / target).exists(), target
    named = set(re.findall(r"\bCO\d\d\b", guide))
    for first, last in re.findall(r"\bCO(\d\d) to CO(\d\d)\b", guide):
        named |= {f"CO{n:02}" for n in range(int(first), int(last) + 1)}
    folders = {p.name[:4] for p in (DESIGN / "components").glob("CO*") if p.is_dir()}
    assert named == folders
    screens = {s["id"] for s in json.loads((DESIGN / "screens" / "manifest.json").read_text())["screens"]}
    named_screens = set(re.findall(r"\b(?:AD|PP|TV)\d\d\b", guide))
    for kind, a, b in re.findall(r"\b(AD|PP|TV)(\d\d) to (?:AD|PP|TV)(\d\d)\b", guide):
        named_screens |= {f"{kind}{n:02}" for n in range(int(a), int(b) + 1)}
    assert named_screens <= screens, named_screens - screens