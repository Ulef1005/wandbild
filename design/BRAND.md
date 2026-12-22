# Wandbild's look

Wandbild should feel like walking through a good museum: calm walls, one thing to look at, a small label beside it.

## Two rooms

- **Light** is a modern gallery: cool plaster, ink and deep green.
- **Dark** is the old masters' room: green walls and brass.

The system setting chooses the room. Every colour is named once, at the top of `web/app.css`. The docs and the website take them from there. `scripts/tokens_base.py check` fails when text is too weak to read.

## The logo

Four walls of a museum, seen from above, held together by a gilded X.

| File | Use |
| --- | --- |
| `logo/lockup.svg` | Mark and name, on light grounds |
| `logo/lockup-on-dark.svg` | Mark and name, on dark grounds |
| `logo/mark.svg` | The mark alone, from 16 pixels up |
| `logo/mark-mono.svg` | One colour, for print and engraving |

Leave half the mark's width free around it. Do not recolour, tilt or outline it. `web/brand/mark.svg` is the source; `scripts/make_brand.py` draws the icons from it.

| Plane | Colour |
| --- | --- |
| Plaster | `#E9E4D8` |
| Oxblood | `#9E3B2C` |
| Green | `#17352B` |
| Blue | `#2C5C8A` |
| Brass, the X | `#C9A45C` |

The website paints its rooms in these colours.

## Type

- **Bodoni Moda** for titles, and in italics for the names of pictures, as on a museum label.
- **The system's own font** for everything people operate. It is familiar, sharp and follows their text size.
- **Hanken Grotesk** for information on the wall, which is read from three metres.

All fonts are open and served by Wandbild itself.

## Rules

1. One thing to look at on each screen. The picture is always larger than what is written about it.
2. Words before icons. A button says what it does.
3. Say what is happening and why: "It is snowing", "Someone is watching".
4. Square corners and thin lines, as on frames. A shadow only under things that hang or float.
5. Targets are at least 44 pixels, text reaches a contrast of 4.5 to 1, and motion respects the system setting.
6. A change that can be undone happens at once and offers Undo. Only deleting asks first.

## Photos

`photos/frame-tv-living-room.jpg` shows a real TV on a real wall. `scripts/screenshots.py` places the picture on its screen. Say so in the caption wherever it is used.
