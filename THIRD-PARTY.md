# Third-party code, fonts, pictures and services

Wandbild is MIT-licensed (see [LICENSE](LICENSE)). This page lists what it uses from others and under which terms. Checked on 2026-12-10.

## Bundled in this repository

| What | Where | Licence |
|---|---|---|
| htm 3.1.1, standalone build with Preact 10 | `web/vendor/htm-preact-3.1.1.module.js` | htm: Apache-2.0 (`web/vendor/LICENSE-htm.txt`); Preact: MIT (`web/vendor/LICENSE-preact.txt`) |
| Hanken Grotesk 5.3.1 (latin subset) | `design/fonts/`, `docs/assets/fonts/` | SIL Open Font License 1.1 (`LICENSE-HankenGrotesk.txt` beside the files) |
| Vale style packs Google v0.7.1 and Microsoft v0.15.1 | `.vale/styles/Google/`, `.vale/styles/Microsoft/` | MIT (`LICENSE` in each folder) |
| Museum pictures in the design frames | `design/sources/*/pics/` | Public domain or CC0, from The Metropolitan Museum of Art Open Access and The Cleveland Museum of Art Open Access; each picture's record (museum, object, link, licence) is in the `pictures.json` beside it |

### Wall and frame textures (CC0)

Colour maps only (no normal or roughness maps), the 1K JPEG as Poly Haven publishes it, re-encoded at quality 80. All four are seamless tiles. Poly Haven licenses every asset as CC0 ([polyhaven.com/license](https://polyhaven.com/license)); the licence was read on 2026-12-15, the same day as each asset page. No credit is required; it is given here anyway.

| What | Where | Source and asset ID | Licence | Author on the asset page |
|---|---|---|---|---|
| Plaster wall | `design/textures/walls/plaster.jpg` | [White Stucco](https://polyhaven.com/a/white_stucco), `white_stucco` | CC0 1.0 | Amal Kumar |
| Brick wall (calm, low contrast) | `design/textures/walls/brick.jpg` | [Brick Wall 003](https://polyhaven.com/a/brick_wall_003), `brick_wall_003` | CC0 1.0 | Rob Tuytel (processing), Dimitrios Savva (photography) |
| Wood panel wall | `design/textures/walls/wood-panel.jpg` | [Brown Planks 04](https://polyhaven.com/a/brown_planks_04), `brown_planks_04` | CC0 1.0 | Rob Tuytel |
| Wood grain for the plain wood frame | `design/textures/frames/wood-grain.jpg` | [Dark Wood](https://polyhaven.com/a/dark_wood), `dark_wood` | CC0 1.0 | Dario Barresi (baking), Dimitrios Savva (photography), Rico Cilliers (tiling) |
| Plain wood frame | `design/textures/frames/wood-frame.jpg` | made from `wood-grain.jpg` (Dark Wood, `dark_wood`) by `make-wood-frame.py`: grain turned for the sides, mitred corners, bevel | CC0 1.0 | as `wood-grain.jpg` |

### Carved frames (AI-generated)

Three picture-frame images made by wandbild-design on 2026-12-15 with Nano Banana through Google Antigravity (the tool gives no exact model ID), from the prompts kept in design's drafts. **Licence: AI-generated, no copyright claimed.** Google: "Google won't claim ownership over that content." `design/textures/frames/make-carved-frames.py` makes the files from the drafts: the white the generator left outside the rounded corners becomes transparent. **Re-read the terms after the Prohibited Use Policy update on 2027-01-05.**

Terms read 2026-12-15: [Google Terms of Service](https://policies.google.com/terms) (effective 2026-07-30); [Google Antigravity Additional Terms of Service](https://antigravity.google/terms) (no date shown); [Gemini API Additional Terms of Service](https://aistudio.google.com/docs/terms) (effective 2026-03-23); [Generative AI Prohibited Use Policy](https://policies.google.com/terms/generative-ai/use-policy) (last modified 2024-12-17; update due 2027-01-05).

| What | Where | Source | Licence | Nine-slice insets (top, right, bottom, left, px) |
|---|---|---|---|---|
| Carved walnut frame | `design/textures/frames/carved-walnut.png` | AI-generated (draft carved-2: dark walnut, acanthus corners, beaded inner edge) | AI-generated, no copyright claimed | 118, 120, 119, 120 |
| Carved black and gilt frame | `design/textures/frames/carved-black.png` | AI-generated (draft carved-4: black lacquer, thin gilt lip, gilt corners) | AI-generated, no copyright claimed | 113, 113, 113, 113 |
| Carved gilded frame | `design/textures/frames/carved-gilt.png` | AI-generated (draft carved-1: gilded acanthus frame) | AI-generated, no copyright claimed | 137, 141, 137, 140 |

Everything else in the repository (code, design, logo, painted and drawn pictures, documentation) is Wandbild's own work under the MIT licence.

## Installed dependencies

Installed from PyPI by `requirements.txt` and `requirements-dev.txt`, not bundled. All of them allow use in an MIT project:

- **Permissive (MIT, BSD, ISC, Apache-2.0, PSF-2.0, MIT-CMU):** Pillow (MIT-CMU, a permissive licence close to MIT; its wheels also carry libjpeg-turbo, zlib, FreeType and other permissive libraries; it turns a picture sent to a display into a safe JPEG, in a child process), FastAPI, Starlette, Pydantic, Uvicorn, AnyIO, Click, h11, idna, Playwright, greenlet, pyee, aiohttp and its helpers, requests, urllib3, websockets, websocket-client, icalendar, python-dateutil, cryptography (Apache-2.0 or BSD-3-Clause; it encrypts the saved secrets) with cffi and pycparser, tzdata, OpenTelemetry API, typing_extensions, and the test and documentation tools (pytest, httpx, Zensical, mkdocstrings, Jinja2, Markdown, PyYAML and the rest).
- **MPL-2.0:** certifi, pathspec. Used unchanged.
- **LGPL-3.0:** samsungframetv (the Samsung Frame connection), recurring-ical-events and x-wr-timezone (calendar repeats). Wandbild imports them as installed libraries and does not change or bundle them, so its own code stays MIT; a user can replace each with another version.
- **Optional, GPLv2 in its binary wheels: pillow-heif.** Wandbild reads a HEIC picture (an iPhone photo) only when `pillow-heif` is installed in the deployment. It is not in `requirements.txt` and no code of it is bundled. Its source is BSD-3-Clause, but its binary wheels bundle libheif, libde265 and libx265 and state "GPLv2" for the wheels (its `LICENSES_bundled.txt`). Whoever installs it takes that licence on for their deployment. Without it a HEIC file is skipped like any picture that cannot be read.

No dependency is under a source-available licence (such as BSL or SSPL).

## Outside services

Wandbild ships no data or pictures from these services. Each user connects their own account or device:

- **Telegram Bot API:** alerts go through the user's own bot and token, under Telegram's terms for bots.
- **Home Assistant, iCal and CalDAV:** calendars are read from the user's own server or link.
- **Samsung Frame TV:** controlled over the home network through the TV's local interface, via samsungframetv. No Samsung software is bundled.

## Names

Wandbild is not affiliated with Samsung, Hisense or any other maker of displays. The Frame is a trademark of Samsung Electronics Co., Ltd.; Hisense and CanvasTV are trademarks of Hisense; other names are the trademarks of their owners and are used only to say which devices Wandbild works with.
