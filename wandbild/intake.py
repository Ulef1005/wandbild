"""A picture that comes in: read what the file knows about itself, then keep a clean copy.

`take(data)` hands the bytes to a child process (`python -m wandbild.intake`) with a hard time limit, so a broken or
hostile file costs one process and never the app. The child
- decodes JPEG, PNG and WebP (HEIC when `pillow-heif` is installed), judged by content and never by the file name;
- reads the date taken, title, artist and keywords, and never the location;
- writes a new JPEG of at most 3840 px and a thumbnail on fresh canvases, so no hidden data of the original is kept.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from threading import BoundedSemaphore

MAX_BYTES = 60 * 1024 * 1024
CHECK_MAX_BYTES = 100 << 20
MAX_PIXELS = {"JPEG": 120_000_000, "PNG": 50_000_000, "WEBP": 50_000_000, "HEIF": 50_000_000}
LONG_SIDE, THUMB = 3840, 640
TIMEOUT = 60
CHECK_TIMEOUT_BASE = 60  # headroom for starting the child and decoding a few large pictures
CHECK_TIMEOUT_PER_FILE = 5  # extra seconds per file in the backup
_TOO_LONG = "The picture took too long to read."
_CHECK_TOO_LONG = "The backup took too long to check."
AT_ONCE = 2  # decoding is heavy: a small server stays usable during a large upload
_slots = BoundedSemaphore(AT_ONCE)


class Refused(Exception):
    """The file cannot be used; the text is shown to the person who sent it."""


@dataclass
class Taken:
    sha: str
    picture: bytes
    thumb: bytes
    width: int
    height: int
    colour: str
    title: str = ""
    artist: str = ""
    taken: str | None = None  # YYYY-MM-DD
    keywords: list[str] = field(default_factory=list)


def kind_of(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"):
        return "HEIF"
    return None


def _run(args: list[str], data: bytes | None = None, timeout: float = TIMEOUT) -> bytes:
    with _slots:
        child = subprocess.Popen([sys.executable, "-m", "wandbild.intake", *args],
                                 stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                                 cwd=Path(__file__).resolve().parent.parent)
        try:
            out, err = child.communicate(data, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise Refused(_TOO_LONG) from None
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
        if child.returncode:
            text = err.decode("utf-8", "replace").strip().splitlines()
            raise Refused(text[-1][7:] if text and text[-1].startswith("REFUSED") else "The picture cannot be read.")
        return out


def take(data: bytes) -> Taken:
    if not data:
        raise Refused("The file is empty.")
    if len(data) > MAX_BYTES:
        raise Refused("The file is larger than 60 MB.")
    if kind_of(data) is None:
        raise Refused("Only JPEG, PNG and WebP pictures can be added.")
    with tempfile.TemporaryDirectory(prefix="wandbild-") as folder:
        out = _run([folder], data)
        return Taken(sha=hashlib.sha256(data).hexdigest(), picture=(Path(folder) / "picture.jpg").read_bytes(),
                     thumb=(Path(folder) / "thumb.jpg").read_bytes(), **json.loads(out))


def check_folder(folder: Path) -> None:
    """Verify in one isolated child that every file in `folder` is a whole JPEG within the pixel limit."""
    count = sum(1 for path in folder.glob("*") if path.is_file())
    try:
        _run(["--check", str(folder.resolve())], timeout=CHECK_TIMEOUT_BASE + count * CHECK_TIMEOUT_PER_FILE)
    except Refused as error:
        if str(error) == _TOO_LONG:
            raise Refused(_CHECK_TOO_LONG) from None
        raise


# --- the child ---------------------------------------------------------------------------------------------------

def _text(value) -> str:
    if isinstance(value, (tuple, list)):
        value = value[0] if value else ""
    if isinstance(value, bytes):
        try:
            value = value.decode("utf-8")
        except UnicodeDecodeError:
            value = value.decode("latin-1")
    return " ".join(str(value or "").replace("\0", " ").split())[:200]


def _facts(source) -> dict:
    """Title, artist, date taken and keywords from EXIF and IPTC. The location is never read."""
    from PIL import IptcImagePlugin
    exif = source.getexif()
    try:
        iptc = IptcImagePlugin.getiptcinfo(source) or {}
    except Exception:  # noqa: BLE001 - damaged extras never cost the picture
        iptc = {}
    words = iptc.get((2, 25)) or []
    keywords = [_text(word) for word in (words if isinstance(words, list) else [words])]
    windows = exif.get(0x9C9E)  # Windows' own keywords, UTF-16 and separated by semicolons
    if windows:
        raw = windows if isinstance(windows, bytes) else bytes(windows)
        keywords += [_text(word) for word in raw.decode("utf-16-le", "ignore").split(";")]
    when = _text(exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132))[:10].replace(":", "-")
    return {"title": _text(iptc.get((2, 5)) or exif.get(0x010E)), "artist": _text(iptc.get((2, 80)) or exif.get(0x013B)),
            "taken": day(when), "keywords": list(dict.fromkeys(word for word in keywords if word))[:40]}


def day(text: str) -> str | None:
    from datetime import date
    try:
        found = date.fromisoformat(text)
    except ValueError:
        return None
    return text if 1840 <= found.year <= date.today().year + 1 else None


def _edge_colour(picture) -> str:
    """The average colour of the outer ring: a calm wall colour behind a picture that does not fill the screen."""
    small = picture.resize((32, 32))
    ring = [small.getpixel((x, y)) for x in range(32) for y in range(32) if x in (0, 31) or y in (0, 31)]
    return "#%02x%02x%02x" % tuple(round(sum(pixel[i] for pixel in ring) / len(ring)) for i in range(3))


def _refuse(text: str):
    sys.stderr.write(f"REFUSED{text}\n")
    raise SystemExit(3)


def _limit_child() -> None:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    except (ImportError, ValueError, OSError):
        pass  # not every system has the limit; the time limit still holds
    os.umask(0o077)


def _check_main(folder: Path) -> None:
    _limit_child()
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS["JPEG"]
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    for path in sorted(folder.glob("*")):
        if not path.is_file():
            continue
        try:
            with path.open("rb") as file:
                data = file.read(CHECK_MAX_BYTES + 1)
            # the decoder may accept a picture without its end, so both markers are asked for too;
            # trailing zero bytes after EOI are valid padding
            if len(data) > CHECK_MAX_BYTES or kind_of(data) != "JPEG" or not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
                _refuse("The picture is damaged.")
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
                if image.format != "JPEG":
                    _refuse("The picture is damaged.")
                image.load()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            _refuse("The picture is damaged.")


def main(folder: str, *more: str) -> None:
    if folder == "--check":
        _check_main(Path(more[0]))
        return
    _limit_child()
    from PIL import Image, ImageOps
    data = sys.stdin.buffer.read(MAX_BYTES + 1)
    kind = kind_of(data)
    if kind == "HEIF":
        try:
            import pillow_heif
        except ImportError:
            _refuse("This HEIC photo cannot be read here. Send it from the phone's browser, or export it as JPEG.")
        pillow_heif.register_heif_opener()
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS[kind]
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    with Image.open(io.BytesIO(data), formats=[kind]) as source:
        if getattr(source, "is_animated", False):
            _refuse("Animated pictures cannot be shown.")
        facts = _facts(source)
        source.draft("RGB", (LONG_SIDE, LONG_SIDE))  # a large JPEG is decoded smaller, which saves most of the memory
        picture = ImageOps.exif_transpose(source)
        if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
            picture = picture.convert("RGBA")
            picture = Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture)
        picture = picture.convert("RGB")
    if min(picture.size) < 200:
        _refuse("The picture is too small for a wall: it needs at least 200 pixels on each side.")
    for name, side, quality in (("picture.jpg", LONG_SIDE, 92), ("thumb.jpg", THUMB, 82)):
        picture.thumbnail((side, side), Image.Resampling.LANCZOS)
        if name == "picture.jpg":
            facts |= {"width": picture.width, "height": picture.height, "colour": _edge_colour(picture)}
        clean = Image.new("RGB", picture.size)
        clean.paste(picture)
        clean.save(Path(folder) / name, "JPEG", quality=quality, optimize=True)
    print(json.dumps(facts))


if __name__ == "__main__":
    main(*sys.argv[1:])
