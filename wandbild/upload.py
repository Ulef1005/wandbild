"""A picture a person sends to a display (#84, slice 2b): turned into a safe JPEG before anything else touches it.

`make(data, resolution)` never shows or stores what it was given. The bytes go to a child process
(`python -m wandbild.upload <out.jpg> <WxH> <quality>`, the bytes on stdin) with a hard timeout, so a decoder bug, a
decompression bomb or a hang costs one process and never the engine. The child decodes with Pillow (JPEG and PNG
only, detected from the content, never from a name or a header the sender chose; 40 megapixels at most; no animation),
applies the camera's rotation, puts the picture on black at exactly the display's size (black bars, never cropped)
and saves a new JPEG on a fresh canvas, so no EXIF, GPS, ICC profile or other metadata and nothing of the original
bytes survive. (Only the vault's children, `_thumb` and `_probe`, also read a still WebP and, when the optional `pillow-heif` is
installed, a HEIC, `sniff_vault`: 25 megapixels at most, as neither can be decoded at a smaller size.) The file is `APP_STATE/pictures/upload-<first 16 of its sha256>.jpg`; the sha256 (of the output) is
what the display's hold names. Chromium never opens it: `render.py` returns the file as it is (`file_for`).
"""
import hashlib
import json
import logging
import os
import re
import signal
import subprocess
import sys
import time
import uuid
import warnings
from pathlib import Path

from . import store

log = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000
TIMEOUT = 30.0
SHA = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"upload-[0-9a-f]{16}\.jpg")
RESOLUTION = re.compile(r"([1-9][0-9]{2,3})x([1-9][0-9]{2,3})")  # 100 to 9999 a side
MAX_SIDE = 7680
FRESH = 600  # seconds a file no hold and no picture names yet is left alone: the route is about to name it
_tidied = 0.0


class UploadError(Exception):
    """The picture is refused; `status` is the HTTP status the route answers with (413, 415 or 422)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def sniff(data: bytes) -> str | None:
    """"jpeg" or "png" from the first bytes, else None. The only judge of the format."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    return None


HEIC_BRANDS = (b"heic", b"heix", b"hevc", b"hevx", b"hevm", b"hevs", b"heim", b"heis", b"mif1", b"msf1")


def is_heic(data: bytes) -> bool:
    """A HEIC or HEIF file by its `ftyp` box, whether or not this installation can read it."""
    return data[4:8] == b"ftyp" and data[8:12] in HEIC_BRANDS


def heif_available() -> bool:
    """Whether the optional `pillow-heif` is installed. Wandbild is MIT and that package's binary wheels are GPLv2, so it
    is never in requirements.txt: whoever installs it takes its licence (THIRD-PARTY.md)."""
    import importlib.util
    return importlib.util.find_spec("pillow_heif") is not None


def sniff_vault(data: bytes) -> str | None:
    """`sniff`, plus "webp", and "heic" when `pillow-heif` is installed: the formats a vault picture may have for its
    thumbnail. Uploads to a display stay with `sniff`: a TV is sent only what the screen render can take (#357: 990 of
    the live vault's 1138 files are WebP)."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    found = sniff(data)  # a JPEG or PNG is judged by its own magic first: its header bytes cannot pass for a HEIC box
    if found is None and is_heic(data):
        return "heic" if heif_available() else None
    return found


def _opened(data: bytes, kind: str):
    """The picture, opened as its format only; a HEIC needs its opener registered, in the child only."""
    import io

    from PIL import Image

    if kind == "heic":
        import pillow_heif
        pillow_heif.register_heif_opener()
    return Image.open(io.BytesIO(data), formats=[{"jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "heic": "HEIF"}[kind]])


WEBP_PIXELS = 25_000_000  # a WebP is decoded whole (no `draft`), so its budget is lower than a JPEG's


def webp_animated(data: bytes) -> bool:
    """The animation flag of a WebP's VP8X header, read without decoding anything."""
    return data[12:16] == b"VP8X" and len(data) > 20 and bool(data[20] & 0x02)


def size_of(resolution: object) -> tuple[int, int]:
    found = RESOLUTION.fullmatch(resolution) if isinstance(resolution, str) else None
    if not found or max(int(found[1]), int(found[2])) > MAX_SIDE:
        raise UploadError("the display has no usable picture size", 422)
    return int(found[1]), int(found[2])


def folder(state: Path | None = None) -> Path:
    place = (state or store.state_dir()) / "pictures"
    place.mkdir(parents=True, exist_ok=True)
    return Path(os.path.realpath(place))


def make(data: bytes, resolution: str, state: Path | None = None, *, timeout: float = TIMEOUT, quality: int | None = None) -> str:
    """The sha256 of the safe JPEG made from `data`, now in the pictures folder. UploadError for a picture that is too
    big (413), not a JPEG or PNG (415), or that cannot be read in time (422)."""
    from .render import quality as default_quality
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise UploadError("no picture was sent", 422)
    if len(data) > MAX_BYTES:
        raise UploadError("the picture is bigger than 20 MB", 413)
    if sniff(bytes(data)) is None:
        raise UploadError("only JPEG and PNG pictures can be shown", 415)
    width, height = size_of(resolution)
    place = folder(state)
    part = Path(os.path.realpath(place / f"upload-{uuid.uuid4().hex}.part.jpg"))
    if part.parent != place:
        raise UploadError("the picture could not be stored", 422)
    command = [sys.executable, "-m", "wandbild.upload", str(part), f"{width}x{height}",
               str(quality or default_quality())]
    try:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, cwd=Path(__file__).resolve().parent.parent)
    except OSError as error:
        log.warning("upload child not started: %s", error)
        raise UploadError("the picture could not be read", 422) from None
    finished = False
    try:
        try:
            _, stderr = child.communicate(bytes(data), timeout=timeout)
            finished = True
        except subprocess.TimeoutExpired:
            raise UploadError("the picture took too long to read", 422) from None
        except OSError as error:  # the child closed its input early
            log.warning("upload child: %s", error)
            raise UploadError("the picture could not be read", 422) from None
        finally:
            if not finished:  # a timeout or an interrupt: the whole group goes, never an unbounded wait
                _kill(child)
        if child.returncode != 0 or not part.is_file():
            last = (stderr.decode("utf-8", "replace").strip().splitlines() or ["no output"])[-1]
            # a decode error is the sender's; anything else (a missing Pillow) is ours and is logged as such
            (log.info if last.startswith(("UnidentifiedImageError", "ValueError", "DecompressionBomb", "OSError",
                                          "SyntaxError", "Image")) else log.warning)("upload refused: %s", last[:200])
            raise UploadError("the picture could not be read", 422)
        try:
            sha = hashlib.sha256(part.read_bytes()).hexdigest()
            os.chmod(part, 0o600)
            part.replace(place / f"upload-{sha[:16]}.jpg")
        except OSError as error:
            log.warning("upload not stored: %s", error)
            raise UploadError("the picture could not be stored", 422) from None
        return sha
    finally:
        part.unlink(missing_ok=True)


def _kill(child: subprocess.Popen) -> None:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        child.communicate(timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        child.kill()


def file_for(sha: object, state: Path | None = None) -> Path:
    """The stored picture a hold names, for the renderer. Only a file of this shape, really inside the pictures
    folder, whose bytes still hash to `sha`. ValueError when it is none of these."""
    if not (isinstance(sha, str) and SHA.fullmatch(sha)):
        raise ValueError("an upload is named by the sha256 of its picture")
    place = folder(state)
    path = Path(os.path.realpath(place / f"upload-{sha[:16]}.jpg"))
    if path.parent != place or not NAME.fullmatch(path.name) or not path.is_file():
        raise ValueError("the uploaded picture is gone")
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError("the uploaded picture changed")
    return path


def tidy(state: Path | None = None, *, now: float | None = None, force: bool = False) -> int:
    """Remove the uploaded pictures nothing names any more: no display's hold and no picture row that is still on a TV
    (a replaced one is marked deleted), and a leftover `.part`. A file younger than `FRESH` seconds stays: the route
    names it a moment after `make`. Once a minute at most. Returns how many files went."""
    global _tidied
    moment = time.time() if now is None else now
    if not force and moment - _tidied < 60:
        return 0
    _tidied = moment
    place = folder(state)
    try:
        named = {str(Path(os.path.realpath(row))) for row in store.live_picture_files()}
        for tv in store.tvs():
            if tv.get("hold") and '"upload"' in str(tv["hold"]):
                try:
                    named.add(str(file_for(json.loads(tv["hold"]).get("upload"), state)))
                except (ValueError, TypeError, AttributeError, OSError):
                    pass
    except Exception as error:  # noqa: BLE001 - nothing is removed when the store cannot say what is named
        log.warning("uploaded pictures kept: %s", error)
        return 0
    gone = 0
    for old in place.glob("upload-*"):
        try:
            leftover = old.name.endswith(".part.jpg")
            if not (NAME.fullmatch(old.name) or leftover) or old.is_symlink():
                continue
            if moment - old.stat().st_mtime < FRESH or (not leftover and str(old) in named):
                continue
            old.unlink()
            gone += 1
        except OSError as error:
            log.warning("old upload %s not removed: %s", old.name, error)
    return gone


# --- the child ------------------------------------------------------------------------------------------------------

def _convert(data: bytes, width: int, height: int, quality: int, out: str) -> None:
    import io

    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)  # a bomb is an error, not a warning
    kind = sniff(data)
    if kind is None:
        raise ValueError("format")
    with Image.open(io.BytesIO(data), formats=["JPEG" if kind == "jpeg" else "PNG"]) as source:
        if getattr(source, "n_frames", 1) > 1 or getattr(source, "is_animated", False):
            raise ValueError("animated")
        if source.width * source.height > MAX_PIXELS:
            raise ValueError("pixels")
        source.load()
        picture = ImageOps.exif_transpose(source)  # the camera's rotation, before the metadata is dropped
    if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
        flat = picture.convert("RGBA")
        black = Image.new("RGBA", flat.size, (0, 0, 0, 255))
        picture = Image.alpha_composite(black, flat).convert("RGB")
    else:
        picture = picture.convert("RGB")
    scale = min(width / picture.width, height / picture.height)
    fitted = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))),
                            Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (width, height), (0, 0, 0))  # a fresh canvas: no metadata comes along
    canvas.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
    canvas.save(out, "JPEG", quality=quality, optimize=True)


def _thumb(data: bytes, side: int, quality: int, out: str) -> None:
    """A thumbnail for the admin app: the picture shrunk to fit `side` on its long edge (never enlarged, no bars),
    on a fresh image, so no EXIF, GPS or profile of the original comes along."""
    import io

    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    kind = sniff_vault(data)
    if kind is None:
        raise ValueError("format")
    with _opened(data, kind) as source:
        if getattr(source, "n_frames", 1) > 1 or getattr(source, "is_animated", False):
            raise ValueError("animated")
        if source.width * source.height > (WEBP_PIXELS if kind in ("webp", "heic") else MAX_PIXELS):
            raise ValueError("pixels")
        source.draft("RGB", (side * 2, side * 2))  # a JPEG decodes at a smaller size: fast and light (a PNG or WebP does not)
        source.load()
        picture = ImageOps.exif_transpose(source)
    if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
        flat = picture.convert("RGBA")
        picture = Image.alpha_composite(Image.new("RGBA", flat.size, (255, 255, 255, 255)), flat).convert("RGB")
    else:
        picture = picture.convert("RGB")
    picture.thumbnail((side, side), Image.Resampling.LANCZOS)
    fresh = Image.new("RGB", picture.size)
    fresh.paste(picture)
    fresh.save(out, "JPEG", quality=quality, optimize=True)


def _probe(data: bytes) -> dict:
    """What an import needs to know of a picture, worked out in the child: its size after the camera's rotation and a
    mat colour, the average of its outer ring of pixels, as #rrggbb. Nothing of the picture is kept."""
    import io

    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    kind = sniff_vault(data)
    if kind is None:
        raise ValueError("format")
    with _opened(data, kind) as source:
        if getattr(source, "n_frames", 1) > 1 or getattr(source, "is_animated", False):
            raise ValueError("animated")
        if source.width * source.height > (WEBP_PIXELS if kind in ("webp", "heic") else MAX_PIXELS):
            raise ValueError("pixels")
        full = source.size  # a JPEG's draft below shrinks `size`: the card needs the real one
        source.draft("RGB", (256, 256))
        source.load()
        picture = ImageOps.exif_transpose(source)
        turned = picture.size != source.size and picture.size == source.size[::-1]  # the camera's rotation swapped it
    width, height = full[::-1] if turned else full
    small = picture.convert("RGBA")
    flat = Image.alpha_composite(Image.new("RGBA", small.size, (255, 255, 255, 255)), small).convert("RGB")
    flat.thumbnail((64, 64), Image.Resampling.BOX)
    pixels, (w, h) = flat.load(), flat.size
    ring = [pixels[x, y] for x in range(w) for y in range(h) if x in (0, w - 1) or y in (0, h - 1)]
    mean = [round(sum(pixel[channel] for pixel in ring) / len(ring)) for channel in range(3)]
    return {"w": width, "h": height, "mat_colour": "#%02x%02x%02x" % tuple(mean)}


def main(argv: list[str]) -> int:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))  # a bomb that slips past the checks still ends here
    except (ImportError, ValueError, OSError):
        pass
    os.umask(0o077)  # the picture is private from its first byte
    out, size, quality = argv[1], argv[2], int(argv[3])
    try:
        if len(argv) > 4 and argv[4] == "probe":  # the answer is one line of JSON on stdout
            sys.stdout.write(json.dumps(_probe(sys.stdin.buffer.read(MAX_BYTES + 1))) + "\n")
            return 0
        if len(argv) > 4 and argv[4] == "thumb":  # `size` is the long edge
            _thumb(sys.stdin.buffer.read(MAX_BYTES + 1), int(size), quality, out)
            return 0
        width, height = (int(part) for part in size.split("x"))
        _convert(sys.stdin.buffer.read(MAX_BYTES + 1), width, height, quality, out)
    except Exception as error:  # noqa: BLE001 - every failure is one line for the parent's log
        sys.stderr.write(f"{type(error).__name__}: {str(error)[:100]}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
