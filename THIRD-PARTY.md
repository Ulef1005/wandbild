# Third-party code, fonts, pictures and services

Wandbild is MIT-licensed (see [LICENSE](LICENSE)). This page lists what it uses from others and under which terms. Checked on 2026-12-10.

## Bundled in this repository

| What | Where | Licence |
|---|---|---|
| htm 3.1.1, standalone build with Preact 10 | `web/vendor/htm-preact-3.1.1.module.js` | htm: Apache-2.0 (`web/vendor/LICENSE-htm.txt`); Preact: MIT (`web/vendor/LICENSE-preact.txt`) |
| Hanken Grotesk 5.3.1 (latin subset) | `design/fonts/`, `docs/assets/fonts/` | SIL Open Font License 1.1 (`LICENSE-HankenGrotesk.txt` beside the files) |
| Vale style packs Google v0.7.1 and Microsoft v0.15.1 | `.vale/styles/Google/`, `.vale/styles/Microsoft/` | MIT (`LICENSE` in each folder) |
| Museum pictures in the design frames | `design/sources/*/pics/` | Public domain or CC0, from The Metropolitan Museum of Art Open Access and The Cleveland Museum of Art Open Access; each picture's record (museum, object, link, licence) is in the `pictures.json` beside it |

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
