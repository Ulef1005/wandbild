# Third-party code, fonts, pictures and services

Wandbild is MIT-licensed (see [LICENSE](LICENSE)). This page lists what it uses from others and under which terms. Checked on 2026-12-22.

## Bundled in this repository

| What | Where | Licence |
|---|---|---|
| htm 3.1.1, standalone build with Preact 10 | `web/vendor/htm-preact-3.1.1.module.js` | htm: Apache-2.0 (`web/vendor/LICENSE-htm.txt`); Preact: MIT (`web/vendor/LICENSE-preact.txt`) |
| Hanken Grotesk (latin subset) | `wandbild/wall/fonts/` | SIL Open Font License 1.1, beside the files |
| Bodoni Moda (latin subset) | `wandbild/wall/fonts/`, `docs/assets/fonts/` | SIL Open Font License 1.1, in `wandbild/wall/fonts/` |
| Vale style packs Google v0.7.1 and Microsoft v0.15.1 | `.vale/styles/Google/`, `.vale/styles/Microsoft/` | MIT (`LICENSE` in each folder) |
| 30 paintings, also in the pictures of the docs | `wandbild/starter/` | CC0 1.0, from The Cleveland Museum of Art Open Access; `collection.json` names the record of each. Every artist died more than 70 years ago. Some are cropped at the edge of the scan. |

Everything else in the repository (code, design, logo, drawings, the photo of the living room, documentation) is Wandbild's own work under the MIT licence.

## Installed dependencies

Installed from PyPI by `requirements.txt` and `requirements-dev.txt`, not bundled. All of them allow use in an MIT project:

- **Permissive (MIT, BSD, ISC, Apache-2.0, PSF-2.0, MIT-CMU):** Pillow (MIT-CMU, a permissive licence close to MIT; its wheels also carry libjpeg-turbo, zlib, FreeType and other permissive libraries; it turns a picture sent to a display into a safe JPEG, in a child process), FastAPI, Starlette, Pydantic, Uvicorn, AnyIO, Click, h11, idna, Playwright, greenlet, pyee, aiohttp and its helpers, requests, urllib3, websockets, websocket-client, icalendar, python-dateutil, cryptography (Apache-2.0 or BSD-3-Clause; it encrypts the saved secrets) with cffi and pycparser, tzdata, OpenTelemetry API, typing_extensions, and the test and documentation tools (pytest, httpx, Zensical, mkdocstrings, Jinja2, Markdown, PyYAML and the rest).
- **MPL-2.0:** certifi, pathspec. Used unchanged.
- **LGPL-3.0:** samsungframetv (the Samsung Frame connection), recurring-ical-events and x-wr-timezone (calendar repeats). Wandbild imports them as installed libraries and does not change or bundle them, so its own code stays MIT; a user can replace each with another version.
- **Optional, GPLv2 in its binary wheels: pillow-heif.** Wandbild reads a HEIC picture (an iPhone photo) only when `pillow-heif` is installed in the deployment. It is not in `requirements.txt` and no code of it is bundled. Its source is BSD-3-Clause, but its binary wheels bundle libheif, libde265 and libx265 and state "GPLv2" for the wheels (its `LICENSES_bundled.txt`). Whoever installs it takes that licence on for their deployment. Without it a HEIC file is skipped like any picture that cannot be read.

No dependency is under a source-available licence (such as BSL or SSPL).

## The container image

The image `ghcr.io/ulef1005/wandbild` also contains Debian packages, Python, and the headless Chromium that Playwright installs, each under its own licence. Debian's are in `/usr/share/doc` of the image, those of the Python packages beside the packages. A list of everything inside (SBOM) is attached to each published image. The LGPL libraries named above are in it unchanged, as ordinary Python packages that can be replaced.

## Outside services

Wandbild ships no data or pictures from these services. Each user connects their own account or device:

- **Open-Meteo:** the weather, asked without a key and only when the Weather card is added. Its free service is for non-commercial use; the data is CC BY 4.0.
- **The Cleveland Museum of Art and The Metropolitan Museum of Art:** their open-access APIs, asked only when someone searches. Wandbild offers only works that the museum marks as CC0 or public domain.
- **NASA Image and Video Library:** its search API, asked without a key only when someone searches. Wandbild offers only pictures credited to NASA; NASA's media usage guidelines say they are generally not subject to copyright, and the NASA insignia and logotype are not offered.
- **Home Assistant, Immich and iCal links:** read from the user's own server or link.
- **Claude (Anthropic) and Ollama:** can suggest tags, with the user's own key or own computer. Both are off until someone connects them, and are called over their published web interfaces; none of their software or models is bundled.
- **Samsung Frame TV:** controlled over the home network through the TV's local interface, via samsungframetv. No Samsung software is bundled.

## Names

Wandbild is not affiliated with Samsung, Hisense or any other maker of displays. The Frame is a trademark of Samsung Electronics Co., Ltd.; Claude is a trademark of Anthropic, PBC; Hisense and CanvasTV are trademarks of Hisense; other names are the trademarks of their owners and are used only to say which devices Wandbild works with.
