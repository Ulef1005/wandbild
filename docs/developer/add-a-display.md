---
audience: developer
verified: 0.1
---

# Add a display

A display adapter lets Wandbild drive one kind of screen: a folder with a manifest (`display.json`) and an `Adapter` class ([ADR 0013](https://github.com/Ulef1005/wandbild/blob/main/docs/adr/0013-plugin-and-display-contract.md)). Wandbild has one, for the 2022 Samsung Frame, in `wandbild/displays/frame_2022/`.

## Steps

1. Copy `wandbild/displays/_template/` to `wandbild/displays/<folder>/`. The folder is the display's id with `_` for `-`: the id `inky-7` lives in `inky_7/`.
2. Fill in `display.json` (the full list is in [`docs/schema/display.schema.json`](https://github.com/Ulef1005/wandbild/blob/main/docs/schema/display.schema.json)):
    - `id`: what a TV's row in the store names in `adapter`. `name`, `version`, `wandbild`, `description`, `author` (your GitHub handle), and `settings` as in [Add a plug-in](add-a-plugin.md).
    - `capabilities`: `sizes` it takes (`"WIDTHxHEIGHT"`); `power`: it can switch the screen on and off; `read`: it can tell what the screen shows; `delivery`: `push` when Wandbild sends the picture, `pull` when the screen fetches it.
3. Write `Adapter`, a subclass of `wandbild.tv.Tv`, built from the TV's row (`id`, `name`, `address`, …). Implement the `_` methods your capabilities claim: `_read` (returns a `Reading`; never raises, it returns `UNKNOWN`), `_upload` and `_select` and `_delete` for `push`, `_screen_on` and `_screen_off` for `power`, and `_open` and `_close` when the screen needs a connection per session. Give every call a timeout and turn every failure into a `TvError`. Only ever delete pictures Wandbild uploaded. Push needs all three of `_upload`, `_select` and `_delete`, and a test fails without one of them. Push also needs `read`: without `read` the state is unknown, never guessed, so a display that cannot read says `unknown` and Wandbild does not claim to know what it shows. A display that cannot take a push is a pull display (`delivery: pull`): leave out `_upload`, `_select` and `_delete`, and the engine prepares the picture for the screen to fetch. A pull display gets no command from the engine: an off slot shows a black picture and an Art Mode slot keeps the last picture, with the check skipped. A push display without `power` is never switched; its off slot is skipped. `wandbild/displays/web/` is the example. `GET /api/v1/display-types` lists every display folder with its capabilities and whether it has a pairing step.
4. Copy `tests/test_template_display.py` to `tests/test_<folder>.py` and point it at your folder, with the screen's calls replaced by fakes: no test reaches the network or a real screen.
5. Run `.venv/bin/pytest tests/test_<folder>.py tests/test_displays.py`. `tests/test_displays.py` loads every display folder strictly and checks its capabilities against the methods its adapter implements.

A test against a real screen is done by hand and recorded in the pull request: what you ran, on which model and firmware, and what the screen showed. The [issue forms](https://github.com/Ulef1005/wandbild/issues/new/choose) have one for a new display.
