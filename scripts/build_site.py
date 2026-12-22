"""Build the website: its own pages from scripts/site/ and the docs from docs/, which Zensical renders.

    python scripts/build_site.py OUT_DIR

The colours come from web/app.css, the pictures from docs/assets/img/ (scripts/screenshots.py takes them). Each picture is
written in two sizes as AVIF and WebP. Every link and picture of the finished site is checked; a broken one stops the
build. SITE_URL is the address the site will have, https://ulef1005.github.io/wandbild/ by default.
"""
import argparse
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urlsplit

import markdown
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts/site")]
import nav  # noqa: E402
from tokens_base import colours  # noqa: E402

SITE_URL = os.environ.get("SITE_URL") or "https://ulef1005.github.io/wandbild/"
MARKER = ".wandbild-site"
IMG = ROOT / "docs/assets/img"
PAGES = {  # page -> its title, its description, its entry in the bar
    "home": ("Wandbild: your home has a museum in it", "Wandbild hangs paintings, family photos and children's drawings on a Samsung "
             "Frame or any screen, each at the right time. Free, open source and at home on your own computer.", None),
    "contribute": ("Contribute to Wandbild", "Write a plug-in, connect a display or try Wandbild on your TV.", "Contribute"),
    "changelog": ("Changes to Wandbild", "What is new in each version of Wandbild.", None),
    "impressum": ("Impressum of Wandbild", "Who is behind this website.", None),
    "privacy": ("Privacy on this website", "This website sets no cookies and has no analytics.", None),
    "404": ("Page not found on Wandbild", "There is no page at this address.", None)}
PICTURES = {  # name in home.html -> file, what it shows, how wide it is on a large and on a small page
    "room": ("room", "A Samsung Frame TV above a walnut sideboard. It shows a woodblock print of a village in the snow beside the date, the "
             "weather, three appointments and the paper bin for tomorrow.", "100vw"),
    "wall-morning": ("wall-morning", "A woodblock print of a village in the snow, beside Thursday, minus two degrees, three appointments and the bins.",
                     "(max-width: 860px) 92vw, 940px"),
    "wall-day": ("wall-day", "A pink house among trees by the sea, in a gilt frame with a small label.", "(max-width: 860px) 92vw, 940px"),
    "wall-evening": ("wall-evening", "A burning red evening sky above a dark lake, filling the whole screen.", "(max-width: 860px) 92vw, 940px"),
    "wall-drawing": ("wall-drawing", "A child's drawing in an oak frame with a wide mat, on a wall in the drawing's own colour.",
                     "(max-width: 860px) 92vw, 680px")}
MOVED = {  # addresses the earlier site had
    "roadmap": nav.GITHUB + "/milestones", "about": "", "design/site/index.html": "", "design/site/wireframes.html": "",
    "docs/how-to/preview-the-day": "docs/how-to/plan-the-day/", "docs/developer/add-a-plugin": "docs/developer/plugins/",
    "docs/developer/add-a-display": "docs/developer/displays/", "docs/developer/send-to-a-display": "docs/developer/api/",
    "docs/developer/build-a-plugin-with-ai": "docs/developer/plugins/"}


class SiteError(Exception):
    """The site cannot be built, and the text says what to change."""


def _tokens() -> str:
    light, dark = colours()["light"], colours()["dark"]
    rule = ":root {{ {} }}".format
    names = [";".join(f"--{key}: {value}" for key, value in known.items()) for known in (light, dark)]
    return f":root {{ color-scheme: light dark; }} {rule(names[0])}\n@media (prefers-color-scheme: dark) {{ {rule(names[1])} }}\n"


@functools.cache
def _sized(out: Path, name: str) -> list[int]:
    """The picture as AVIF and WebP, at its own width and at 1000 pixels."""
    with Image.open(IMG / f"{name}.webp") as picture:
        picture = picture.convert("RGB")
        widths = sorted({min(1000, picture.width), picture.width})
        for width in widths:
            sized = picture.resize((width, round(width * picture.height / picture.width)), Image.Resampling.LANCZOS)
            sized.save(out / f"{name}-{width}.webp", quality=82, method=6)
            sized.save(out / f"{name}-{width}.avif", quality=62, speed=7)
    return widths


def _picture(out: Path, up: str, name: str, alt: str, sizes: str, first: bool) -> str:
    def rows(file: str, kind: str, media: str = "") -> str:
        with_widths = ", ".join(f"{up}site/{file}-{width}.{kind} {width}w" for width in made[file])
        return f'<source{media} type="image/{kind}" srcset="{with_widths}" sizes="{sizes}">'
    files = [name] if (IMG / f"{name}.webp").is_file() else [f"{name}-dark", f"{name}-light"]
    made = {file: _sized(out / "site", file) for file in files}
    dark = ' media="(prefers-color-scheme: dark)"'
    sources = "".join(rows(file, kind, dark if file.endswith("-dark") else "") for file in files for kind in ("avif", "webp"))
    with Image.open(IMG / f"{files[-1]}.webp") as picture:
        width, height = picture.size
    when = 'fetchpriority="high"' if first else 'loading="lazy"'
    return (f'<picture>{sources}<img src="{up}site/{files[-1]}-{made[files[-1]][-1]}.webp" width="{width}" height="{height}" '
            f'alt="{alt}" {when} decoding="async"></picture>')


def _changelog() -> str:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").partition("\n")[2]
    return "<h1>Changes</h1>\n" + markdown.markdown(re.sub(r"\(#(\d+)\)", rf"([#\1]({nav.GITHUB}/issues/\1))", text))


def own_pages(out: Path) -> None:
    (out / "site").mkdir()
    fonts = ROOT / "wandbild/wall/fonts"
    for source in (fonts / "bodoni-moda.woff2", fonts / "bodoni-moda-italic.woff2", ROOT / "design/logo/mark.svg", ROOT / "web/brand/icon-180.png",
                   ROOT / "scripts/site/bar.css"):
        shutil.copy(source, out / "site")
    (out / "site/site.css").write_text(_tokens() + "".join((ROOT / f"scripts/site/{name}.css").read_text(encoding="utf-8") for name in ("bar", "site")),
                                       encoding="utf-8")
    with Image.open(IMG / "room.webp") as room:
        high = round(room.width * 630 / 1200)
        top = round((room.height - high) * .45)
        room.convert("RGB").crop((0, top, room.width, top + high)).resize((1200, 630), Image.Resampling.LANCZOS).save(out / "site/social.jpg", quality=86)
    for name, (title, description, current) in PAGES.items():
        home, lost = name == "home", name == "404"
        up = urlsplit(SITE_URL).path if lost else "" if home else "../"
        address = None if lost else SITE_URL + ("" if home else f"{name}/")
        body = _changelog() if name == "changelog" else (ROOT / f"scripts/site/{name}.html").read_text(encoding="utf-8").replace("{up}", up)
        if home:
            files = [file for file, *_ in PICTURES.values()] + ["today-desktop-light", "today-desktop-dark"]
            with ThreadPoolExecutor(3) as pool:  # made first and side by side, because AVIF takes seconds for each picture
                list(pool.map(functools.partial(_sized, out / "site"), files))
            for key, (file, alt, sizes) in PICTURES.items():
                body = body.replace(f"{{{key}}}", _picture(out, up, file, alt, sizes, key == "room"))
            body = body.replace("{today}", _picture(out, up, "today-desktop", "The Today page of the app: a TV on a gallery wall, and beside it a "
                                                    "label with the painting's title, artist and the reason it hangs there.",
                                                    "(max-width: 860px) 92vw, 780px", False))
        path = out / ("index.html" if home else "404.html" if lost else f"{name}/index.html")
        path.parent.mkdir(exist_ok=True)
        path.write_text(nav.page(nav.head(title, description, address, up, home), body, up, current, home), encoding="utf-8")


def docs(out: Path) -> None:
    """Zensical writes only inside the project, so it builds into a temporary folder here, which is then copied."""
    program = Path(sys.executable).with_name("zensical")
    with tempfile.TemporaryDirectory(prefix=".build-site-", dir=ROOT) as folder:
        config = yaml.safe_load((ROOT / "mkdocs.yml").read_text(encoding="utf-8")) | {"site_dir": f"{folder}/site", "site_url": SITE_URL + "docs/"}
        path = ROOT / f"{Path(folder).name}.yml"
        path.write_text(yaml.safe_dump(config, sort_keys=False, allow_unicode=True), encoding="utf-8")
        try:
            subprocess.run((str(program) if program.exists() else "zensical", "build", "--strict", "--clean", "--config-file", str(path)), check=True)
        finally:
            path.unlink()
        shutil.copytree(f"{folder}/site", out / "docs")
    for page in sorted((out / "docs").rglob("*.html")):
        parts = page.relative_to(out).parts
        up = urlsplit(SITE_URL).path if page.name == "404.html" else "../" * (len(parts) - 1)
        page.write_text(nav.into_docs(page.read_text(encoding="utf-8"), up, "Developers" if parts[1] == "developer" else "Docs", ""), encoding="utf-8")


def moved(out: Path) -> None:
    for old, new in MOVED.items():
        path = out / old if old.endswith(".html") else out / old / "index.html"
        target = new if new.startswith("https:") else SITE_URL + new
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'<!doctype html><html lang="en"><meta charset="utf-8"><title>This page has moved</title><link rel="canonical" href="{target}">'
                        f'<meta http-equiv="refresh" content="0; url={target}"><p>This page has moved to <a href="{target}">{target}</a>.</p></html>\n',
                        encoding="utf-8")


def for_search_engines(out: Path) -> None:
    gone = {out / old if old.endswith(".html") else out / old / "index.html" for old in MOVED}
    pages = sorted(path for path in out.rglob("*.html") if path.name != "404.html" and path not in gone)
    rows = "".join(f"<url><loc>{SITE_URL}{path.relative_to(out).as_posix().removesuffix('index.html')}</loc></url>\n" for path in pages)
    (out / "docs/sitemap.xml").unlink(missing_ok=True)
    (out / "docs/sitemap.xml.gz").unlink(missing_ok=True)
    (out / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}</urlset>\n')
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")


def broken(out: Path) -> list[str]:
    """Every link and picture that leads to nothing on this site, and everything a page would load from another one."""
    base, found = urlsplit(SITE_URL).path, []
    ids: dict[Path, set[str]] = {}
    for page in sorted(out.rglob("*.html")):
        html = page.read_text(encoding="utf-8")
        name = page.relative_to(out)
        for tag, attributes in re.findall(r"(?i)<(a|img|link|script|source|iframe)\b([^>]*)>", html):
            links = [unescape(value) for key, value in re.findall(r'\b(href|src)="([^"]*)"', attributes)]
            links += [part.split()[0] for value in re.findall(r'\bsrcset="([^"]*)"', attributes) for part in value.split(",")]
            for link in links:
                parts = urlsplit(link)
                if parts.scheme or parts.netloc:
                    if tag != "a" and not link.startswith("data:") and 'rel="canonical"' not in attributes:
                        found.append(f"{name}: loads {link}")
                    continue
                place = page if not parts.path else out / unquote(parts.path).removeprefix(base) if parts.path.startswith("/") else page.parent / unquote(parts.path)
                place = place.resolve()
                place = place / "index.html" if place.is_dir() else place
                if not place.is_file() or not place.is_relative_to(out):
                    found.append(f"{name}: {link}")
                elif tag == "a" and parts.fragment and place.suffix == ".html":
                    known = ids.setdefault(place, set(re.findall(r'\b(?:id|name)="([^"]+)"', place.read_text(encoding="utf-8"))))
                    if unquote(parts.fragment) not in known:
                        found.append(f"{name}: {link}")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out.resolve()
    if not re.fullmatch(r"https?://[^/]+/(.*/)?", SITE_URL):
        raise SiteError(f"SITE_URL must be a full address that ends with a slash, not {SITE_URL!r}")
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise SiteError(f"{out} is not empty and holds no earlier build. Give a new folder.")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / MARKER).write_text("Written by scripts/build_site.py. The next build replaces this folder.\n")
    own_pages(out)
    docs(out)
    moved(out)
    for_search_engines(out)
    if wrong := broken(out):
        raise SiteError("These lead to nothing:\n" + "\n".join(wrong))
    print(f"Built {len(list(out.rglob('*.html')))} pages into {out}")


if __name__ == "__main__":
    try:
        main()
    except SiteError as error:
        sys.exit(f"build_site: {error}")
