"""Builds wood-frame.jpg from design/textures/frames/wood-grain.jpg (Poly Haven dark_wood, CC0) for border-image slice 128:
top and bottom bands keep the grain, left and right bands take the grain turned 90 degrees, the corners are mitred on the
diagonal, a soft bevel darkens the outer edge and lights the inner top and left edge. Run with the repo's venv python:
python make-wood-frame.py <wood-grain.jpg> <wood-frame.jpg>"""
import sys
from PIL import Image, ImageDraw
G = Image.open(sys.argv[1]).convert('RGB'); N, B = G.size[0], 128
top, bot = G.crop((0, 0, N, B)), G.crop((0, N - B, N, N)); V = G.rotate(90, expand=True)
out = Image.new('RGB', (N, N), (107, 58, 30)); out.paste(V.crop((0, 0, B, N)), (0, 0)); out.paste(V.crop((N - B, 0, N, N)), (N - B, 0))
for band, y in ((top, 0), (bot, N - B)):
    m = Image.new('L', (N, B), 255); d = ImageDraw.Draw(m)
    if y == 0: d.polygon([(0, 0), (0, B), (B, B)], fill=0); d.polygon([(N, 0), (N, B), (N - B, B)], fill=0)
    else: d.polygon([(0, 0), (0, B), (B, 0)], fill=0); d.polygon([(N, 0), (N, B), (N - B, 0)], fill=0)
    out.paste(band, (0, y), m)
sh = Image.new('L', (N, N), 0); d = ImageDraw.Draw(sh)
for i in range(10): d.rectangle([i, i, N - 1 - i, N - 1 - i], outline=int(70 * (1 - i / 10)))
out = Image.composite(Image.new('RGB', (N, N), (20, 10, 4)), out, sh)
hl = Image.new('L', (N, N), 0); d = ImageDraw.Draw(hl)
for i in range(6):
    a = int(60 * (1 - i / 6)); d.line([(B - 1 - i, B - 1 - i), (N - B + i, B - 1 - i)], fill=a); d.line([(B - 1 - i, B - 1 - i), (B - 1 - i, N - B + i)], fill=a)
out = Image.composite(Image.new('RGB', (N, N), (255, 235, 210)), out, hl)
out.save(sys.argv[2], quality=90)
