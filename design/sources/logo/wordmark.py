"""Outline the word "Wandbild" (Hanken Grotesk 800, tracking -0.02 em, kerning on) to wordmark.json.

Usage: python wordmark.py <hanken-grotesk-latin-800-normal.woff2>. Needs fonttools, brotli and uharfbuzz.
"""

import io
import json
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
here = Path(__file__).parent
f = TTFont(sys.argv[1]); f.flavor = None
b = io.BytesIO(); f.save(b)
font = hb.Font(hb.Face(b.getvalue())); buf = hb.Buffer(); buf.add_str("Wandbild"); buf.guess_segment_properties(); hb.shape(font, buf)
upm = f["head"].unitsPerEm; gs = f.getGlyphSet(); k = 100 / upm; x = 0
pen = SVGPathPen(gs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
for i, p in zip(buf.glyph_infos, buf.glyph_positions):
    gs[f.getGlyphName(i.codepoint)].draw(TransformPen(pen, (k, 0, 0, -k, (x + p.x_offset) * k, 0)))
    x += p.x_advance - 0.02 * upm
(here / "wordmark.json").write_text(json.dumps({"d": pen.getCommands(), "w": round((x + 0.02 * upm) * k, 2), "cap": f["OS/2"].sCapHeight * k}))
print((here / "wordmark.json").read_text()[-60:])
