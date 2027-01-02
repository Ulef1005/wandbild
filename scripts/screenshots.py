"""Take every picture the website, the docs and the README show, from the real app with invented data.

    python scripts/screenshots.py [name ...]     all of them, or only those whose name begins with one of the words

It starts Wandbild with an empty demo home in a temporary folder on this computer, where it is always a snowy Thursday
morning, 14 January 2027. Nothing is fetched and no display is contacted: `scripts/demo/invented.py` gives the answers,
the paintings are the CC0 ones that ship with the app, and the drawings were made for this. The files go to
docs/assets/img/. The TV in the photo is real; the picture on it is placed there by `room`.
"""
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/assets/img"
NOW = datetime(2027, 1, 14, 7, 10)
WAIT = 30  # seconds for the demo server to start
SIZES = {"desktop": {"viewport": {"width": 1280, "height": 800}, "device_scale_factor": 1.5},
         "phone": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "is_mobile": True, "has_touch": True}}
CORNERS = ((450, 213), (2022, 222), (1988, 1088), (474, 1089))  # the TV's screen in design/photos/frame-tv-living-room.jpg


with socket.socket() as free:  # any free port, so two runs for different pictures can go on at the same time
    free.bind(("127.0.0.1", 0))
    PORT = free.getsockname()[1]
URL = f"http://127.0.0.1:{PORT}"


class Fixed(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(NOW.timestamp(), tz) if tz else cls.fromisoformat(NOW.isoformat())


def serve(home: Path) -> None:
    """The real app in this process, with the clock stopped."""
    os.environ["APP_STATE"] = str(home)
    (home / "plugins").mkdir(parents=True)
    shutil.copy(ROOT / "scripts/demo/invented.py", home / "plugins/invented.py")
    sys.path.insert(0, str(ROOT))
    import uvicorn

    from wandbild import app
    for name, module in list(sys.modules.items()):
        if name.startswith("wandbild") and getattr(module, "datetime", None) is datetime:
            module.datetime = Fixed
    from wandbild import engine
    engine.check.__defaults__ = (Fixed.now,)
    server = uvicorn.Server(uvicorn.Config(app.app, port=PORT, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + WAIT
    while not server.started:
        if not thread.is_alive():
            raise RuntimeError(f"screenshot server failed to start on {URL}")
        if time.monotonic() >= deadline:
            server.should_exit = True
            raise TimeoutError(f"screenshot server did not start on {URL} within {WAIT} s")
        time.sleep(.05)


class Demo:
    def __init__(self, browser, wanted):
        self.browser, self.wanted, self.state = browser, wanted, None

    def tab(self, size="desktop", scheme="light"):
        context = self.browser.new_context(**SIZES[size], color_scheme=scheme, reduced_motion="reduce", storage_state=self.state,
                                           locale="en-GB")
        context.clock.set_fixed_time(NOW)
        page = context.new_page()
        page.set_default_timeout(30_000)
        return page

    def call(self, page, method, path, body=None):
        answer = page.request.fetch(f"{URL}/api/v1{path}", method=method, headers={"X-Wandbild": "1"}, data=body,
                                    timeout=180_000)
        assert answer.ok, f"{method} {path}: {answer.status} {answer.text()[:200]}"
        return answer.json()

    def furnish(self):
        """A home with a TV, three cards and the paintings."""
        page = self.tab()
        self.call(page, "POST", "/setup", {"password": "only-for-the-demo", "paintings": True, "language": "en"})
        for plugin, name, settings in (("weather", "Weather", {"place": "Vienna"}), ("calendar", "Family calendar", {}),
                                       ("bins", "Bins", {})):
            self.call(page, "POST", "/cards", {"plugin": plugin, "name": name, "settings": settings})
        self.call(page, "POST", "/displays", {"kind": "samsung-frame", "name": "Living room", "settings": {"address": "192.0.2.10"}})
        self.paintings = {picture["title"]: picture["id"] for picture in self.call(page, "GET", "/pictures")["pictures"]}
        until = time.monotonic() + 90
        while (self.call(page, "GET", "/today")["displays"][0]["now"] or {}).get("state") != "showing":
            assert time.monotonic() < until, "the demo display shows nothing"
            time.sleep(.5)
        self.state = page.context.storage_state()
        page.context.close()

    def shots(self, name, path, act=None, sizes=("desktop", "phone"), schemes=("light", "dark")):
        for size in sizes:
            for scheme in schemes:
                full = f"{name}-{size}-{scheme}"
                if self.wanted and not name.startswith(self.wanted):
                    continue
                page = self.tab(size, scheme)
                page.goto(f"{URL}/#/{path}")
                page.locator("h1").wait_for()
                if act:
                    act(page)
                page.wait_for_load_state("networkidle")
                page.evaluate("document.activeElement.blur()")
                page.wait_for_timeout(200)
                broken = page.evaluate("[...document.images].filter(i => i.complete && !i.naturalWidth).map(i => i.src)")
                assert not broken, f"{full}: {broken}"
                save(Image.open(BytesIO(page.screenshot())), full, quality=86)
                page.context.close()


def save(picture, name, quality=84):
    picture.convert("RGB").save(OUT / f"{name}.webp", quality=quality, method=6)
    print(name)


def hang(name, show, picture, cards=(), look=None, width=1920):
    """One wall as the app draws it; returns the large picture."""
    from wandbild import library, look as looks, render
    from wandbild.kit import Home
    style = looks.resolve({}, look or {}, {})
    page = render.page(show, library.get(picture) if picture else None, style, list(cards), Home(Fixed.now(), "en"))
    with Image.open(render.jpeg(page)) as drawn:
        big = drawn.convert("RGB")
    save(big.resize((width, width * 9 // 16), Image.Resampling.LANCZOS), name)
    return big


def room(picture):
    """The photo of a real TV on a real wall, with this picture on its screen."""
    with Image.open(ROOT / "design/photos/frame-tv-living-room.jpg") as photo:
        photo = photo.convert("RGB")
    w, h = picture.size
    rows = []  # the eight numbers that carry the photo's corners back to the picture's
    for (x, y), (u, v) in zip(CORNERS, ((0, 0), (w, 0), (w, h), (0, h))):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]]
    for i in range(8):
        best = max(range(i, 8), key=lambda r: abs(rows[r][i]))
        rows[i], rows[best] = rows[best], rows[i]
        rows[i] = [value / rows[i][i] for value in rows[i]]
        for r in range(8):
            if r != i:
                rows[r] = [a - rows[r][i] * b for a, b in zip(rows[r], rows[i])]
    placed = picture.transform(photo.size, Image.Transform.PERSPECTIVE, [row[8] for row in rows], Image.Resampling.BICUBIC)
    placed = ImageChops.multiply(placed, Image.new("RGB", photo.size, (246, 240, 228)))  # the warm light of the room
    mask = Image.new("L", photo.size)
    ImageDraw.Draw(mask).polygon(CORNERS, fill=255)
    photo.paste(placed, mask=mask.filter(ImageFilter.GaussianBlur(1)))
    save(photo.resize((2000, round(2000 * photo.height / photo.width)), Image.Resampling.LANCZOS), "room")


def main(words):
    OUT.mkdir(parents=True, exist_ok=True)
    wanted = tuple(words)
    want = lambda name: not wanted or name.startswith(wanted)  # noqa: E731
    with tempfile.TemporaryDirectory(prefix="wandbild-demo-") as folder, sync_playwright() as p:
        serve(Path(folder) / "home")
        browser = p.chromium.launch()
        demo = Demo(browser, wanted)
        demo.furnish()
        from wandbild import cards
        now = list(cards.fresh().values())
        art = demo.paintings
        if want("room") or want("wall-morning"):
            big = hang("wall-morning", "art_info", art["Evening Snow at Kambara"], now)
            room(big)
        for name, args in {
                "wall-day": ("art", art["Gardener's House at Antibes"], (), {"frame": "gilt", "mat": 0, "label": "on"}),
                "wall-evening": ("art", art["Twilight in the Wilderness"], (), {"fit": "fill", "frame": "none", "mat": 0, "label": "off"}),
                "wall-modern": ("art", art["Composition with Red, Yellow, and Blue"], (), {"frame": "black", "mat": 8, "label": "on"}),
                "wall-info": ("info", None, now)}.items():
            if want(name):
                hang(name, *args)

        demo.shots("today", "today", lambda page: page.locator(".screen img").wait_for())
        demo.shots("plan", "day/plan")
        demo.shots("week", "day/week", sizes=("desktop",))
        demo.shots("rules", "day/rules", sizes=("phone",))
        demo.shots("look", "setup/look", lambda page: page.locator(".exhibit:not(.busy) img").wait_for(), sizes=("desktop",))
        demo.shots("add", "art/add", lambda page: page.get_by_text("Who or what").wait_for(), sizes=("phone",))
        demo.shots("cards", "setup/cards", lambda page: page.get_by_role("button", name="Add", exact=True).click(), sizes=("desktop",))

        files = []
        for drawing in sorted((ROOT / "scripts/demo/drawings").glob("*.svg")):
            page = browser.new_page()
            svg = drawing.read_text()
            width, height = (int(part) for part in svg.split('viewBox="0 0 ')[1].split('"')[0].split())
            page.set_viewport_size({"width": width, "height": height})
            page.set_content(f'<body style="margin:0">{svg}')
            files.append({"name": f"{drawing.stem}.jpg", "mimeType": "image/jpeg", "buffer": page.screenshot(type="jpeg", quality=92)})
            page.close()
        page = demo.tab("phone")
        page.goto(f"{URL}/#/art/add")
        page.get_by_label("New in People").fill("Mia")
        page.keyboard.press("Enter")
        page.set_input_files("input[type=file]", files)
        page.get_by_role("heading", name="New pictures").wait_for()
        ids = [picture["id"] for picture in demo.call(page, "GET", "/pictures")["pictures"] if "mia" in picture["tags"]]
        page.context.close()
        demo.shots("new", "art/new", sizes=("phone",))
        demo.shots("describe", "art/new", lambda page: page.get_by_role("button", name="Describe all").click(), sizes=("phone",))
        page = demo.tab()
        demo.call(page, "PATCH", "/pictures", {"ids": ids, "change": {"reviewed": True}})
        demo.call(page, "POST", "/displays", {"kind": "web-screen", "name": "Kitchen", "settings": {}})
        time.sleep(6)
        page.context.close()
        demo.shots("art", "art")
        demo.shots("displays", "setup/displays", sizes=("phone",))
        if want("wall-drawing"):
            hang("wall-drawing", "art", ids[0], (), {"frame": "oak", "mat": 8, "label": "off"})
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
