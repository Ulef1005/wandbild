"""Check shell references against the explicit service worker allowlist."""
import argparse
import json
import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit


class References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        self.urls.extend(value for key, value in attrs if key in {"src", "href"} and value)


def local_url(reference: str, base: str) -> str | None:
    url = urlsplit(reference)
    if url.scheme or url.netloc or not url.path:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(base), url.path))


def check(root: Path) -> list[str]:
    worker = (root / "web/sw.js").read_text()
    match = re.search(r"\bPRECACHE\s*=\s*\[([\s\S]*?)\]", worker)
    if not match:
        return ["sw.js has no PRECACHE array"]
    cached = set(re.findall(r"['\"]([^'\"]+)['\"]", match[1]))
    parser = References()
    parser.feed((root / "web/index.html").read_text())
    required = {"/", "/index.html", "/sw.js"}
    for reference in parser.urls:
        url = local_url(reference, "/index.html")
        if url:
            required.add(url)
    # Covers static imports, side-effect imports, exports-from and literal dynamic imports.
    imports = re.compile(r"(?:(?<!['\"])\bfrom\s*|\bimport\s*(?:\(\s*)?)[\"']([^\"']+)[\"']")
    for path in (root / "web").glob("*.js"):
        for reference in imports.findall(path.read_text()):
            url = local_url(reference, "/" + path.name)
            if url:
                required.add(url)
    # Fonts and other CSS resources are also part of the offline shell.
    for path in (root / "web").glob("*.css"):
        for reference in re.findall(r"url\(\s*['\"]?([^'\")\s]+)", path.read_text()):
            url = local_url(reference, "/" + path.name)
            if url:
                required.add(url)
    manifest = root / "web/manifest.webmanifest"
    if manifest.exists():
        for icon in json.loads(manifest.read_text()).get("icons", []):
            url = local_url(icon["src"], "/manifest.webmanifest")
            if url:
                required.add(url)
    web = (root / "web").resolve()
    missing = []
    for url in sorted(cached):
        rel = "index.html" if url == "/" else urlsplit(url).path.lstrip("/")
        target = (web / rel).resolve()
        if not target.is_relative_to(web) or not target.is_file():
            missing.append(f"PRECACHE file not found: {url}")
    return [f"Missing from PRECACHE: {url}" for url in sorted(required - cached)] + missing


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    errors = check(args.root)
    for error in errors:
        print(error)
    if not errors:
        print("Shell precache references OK")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
