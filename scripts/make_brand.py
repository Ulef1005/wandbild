"""Draw every size of the logo from web/brand/mark.svg: icons for the app and the website.

    python scripts/make_brand.py            write the files
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "web/brand"
SIZES = {"favicon-32.png": 32, "icon-180.png": 180, "icon-192.png": 192, "icon-512.png": 512, "icon-maskable.png": 512}


def main() -> None:
    mark = (BRAND / "mark.svg").read_text()  # it fills its square, so a round or rounded mask only trims the X's ends
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, size in SIZES.items():
            page = browser.new_page(viewport={"width": size, "height": size})
            page.set_content(f'<body style="margin:0"><div style="width:{size}px;height:{size}px">{mark}</div>')
            page.screenshot(path=BRAND / name)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
