"""Builds the three carved frame files from design's drafts (AI-generated, see THIRD-PARTY.md) for border-image: the white the
generator left outside the frame's rounded corners becomes transparent (a flood fill from the edge, then a one pixel fringe
of near-white), so no white shows against a wall. The opening stays as it is: border-image never paints it.
Run with the repo's venv python: python make-carved-frames.py <drafts folder> <out folder>"""
import sys
from pathlib import Path
from PIL import Image, ImageDraw

FILES = {"carved-2.png": "carved-walnut.png", "carved-4.png": "carved-black.png", "carved-1.png": "carved-gilt.png"}
WHITE = 240    # a pixel this bright in every channel can be the generator's background
FRINGE = 215   # a pixel this bright next to a cleared one is the edge's blend with the background


def build(src: Path, dest: Path) -> None:
    image = Image.open(src).convert("RGB")
    w, h = image.size
    pixels = image.load()
    work = Image.new("L", (w, h), 0)
    marks = work.load()
    for y in range(h):
        for x in range(w):
            if min(pixels[x, y]) >= WHITE:
                marks[x, y] = 255
    edge = [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)] + [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
    for x, y in edge:
        if marks[x, y] == 255:
            ImageDraw.floodfill(work, (x, y), 128, thresh=0)  # the white connected to the edge
    alpha = Image.new("L", (w, h), 255)
    cleared = alpha.load()
    for y in range(h):
        for x in range(w):
            if marks[x, y] == 128:
                cleared[x, y] = 0
    fringe = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if cleared[x, y] == 255 and min(pixels[x, y]) >= FRINGE and 0 in (cleared[x - 1, y], cleared[x + 1, y], cleared[x, y - 1], cleared[x, y + 1]):
                fringe.append((x, y))
    for x, y in fringe:
        cleared[x, y] = 0
    result = image.convert("RGBA")
    result.putalpha(alpha)
    result.save(dest, optimize=True)


if __name__ == "__main__":
    drafts, out = Path(sys.argv[1]), Path(sys.argv[2])
    for name, target in FILES.items():
        build(drafts / name, out / target)
