# 0013. Plug-ins and display adapters: one folder, a manifest, a fixed interface

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-10
- **Decided by:** the maintainer (issue #79: "a plugin needs a template to which it has to adhere to"); supersedes the Decision section of [ADR 0012](0012-plugin-contract.md)

## Context

ADR 0012 made every data source a plug-in folder, with its rules as Python constants in the module. A newcomer had to read the runner to learn them, nothing checked them before a plug-in ran, and an admin form had nothing to draw from. Screens other than the 2022 Frame (#51) need the same kind of seam. The approach of a folder with a manifest, sample data per plug-in and conditional settings follows [Tesserae](https://github.com/dmellok/tesserae)'s plug-in and device folders; Tesserae is AGPL, so this is our own design and no code is taken from it.

## Options considered

1. **Keep the module constants** and document them better. Nothing checks them before load, and a form needs typed settings anyway.
2. **A JSON manifest per folder, checked by one model.** The model checks every folder when Wandbild loads it and in CI, and publishes a JSON schema for editors and tools.
3. **The JSON schema as the source, checked with `jsonschema`.** A second validator beside pydantic, which Wandbild already uses, and a schema that can drift from the code that reads it.

Option 2 was chosen.

## Decision

**Plug-ins.** A plug-in is a folder `wandbild/plugins/<id>/` with `plugin.json`, a sample file (invented data of the shape `fetch` returns, so it can be shown without accounts or keys) and `__init__.py`. The code keeps `fetch(settings, now)`, which returns a dict or `(data, as_of)` and raises on any failure, and an optional `configured()` for a plug-in whose settings come from the stored plan (calendars). Everything else is in `plugin.json`:

- `id` (the folder's name, and its name in the store), `name`, `version`, `description`, and an optional `author` (a GitHub handle, for credit);
- `wandbild`: the Wandbild versions it works with, such as `">=0.1,<1.0"`, checked against `wandbild.__version__`;
- `settings`: each with `key`, `label`, `help`, `type` (text, number, boolean, choice, url, path), `default`, `choices`, `secret`, `required`. `fetch` gets them as a dict by key, each value a string as the environment holds it. A setting's value comes from the environment variable `APP_<ID>_<KEY>`; `env` names another one, only for the four names that existed before this ADR (`APP_VAULT`, `APP_HALLWAY_FILE`, `HA_URL`, `HA_LONG_LIVED_TOKEN`). A setting with `show_if` applies only while another setting `equals` a value, is `any_of` several, or is `not` one; the form hides it otherwise, and a hidden setting never counts as required. A plug-in is not configured while a `required` setting that applies is empty; `secret` marks a value never shown or logged;
- `sample`: the sample file's name, `sample.json` unless set;
- `sizes`: what its data can fill (`cell`, `wide`, `full`), read by the blocks from #27 on;
- `hosts`: the hosts it calls: a host name, `setting:<key>` when a setting holds it, or `plan` when the stored plan does;
- `interval` (seconds between fetches; data is old after twice that) and `timeout` (seconds before a fetch counts as hanging, default 60).

**Display adapters.** A display adapter is a folder `wandbild/displays/<id with _ for ->/` with `display.json` and `__init__.py`, which exports `Adapter`: a subclass of `wandbild.tv.Tv`, built from the display's row in the store. `display.json` has `id` (stored in `tvs.adapter`), `name`, `version`, `wandbild`, `description`, `author`, `settings` (as above) and `capabilities`: `sizes` (`"WIDTHxHEIGHT"`), `power` (it switches the screen on and off), `read` (it reads what the screen shows) and `delivery` (`push`: Wandbild sends the picture; `pull`: the screen fetches it). A test checks the capabilities against the methods the adapter overrides, so they cannot claim what the code does not do.

**One model.** `wandbild/manifest.py` defines both manifests as pydantic models. They check every folder when Wandbild loads it (a folder that does not match is logged and left out) and in a test that loads every folder strictly, so CI fails with the file and the field. They generate the published schemas in `docs/schema/`.

**Hosts are declared, not enforced.** Plug-ins run as threads inside Wandbild's own process, so a host list cannot be enforced there reliably, and the calendars' hosts come from the user's plan. Plug-ins come only from this repo: the review of a pull request checks that the code calls only the hosts its manifest declares, and tests never reach the network.

**Templates.** `wandbild/plugins/_template/` and `wandbild/displays/_template/` are the starting points; folders starting with `_` are never loaded. Their tests live in `tests/`, where the test set-up blocks the network.

Carried over from ADR 0012: the runner fetches each plug-in in a thread of its own and keeps the last good data; plug-ins come only from this repo; no test reaches the network.

## Consequences

- A newcomer copies a template, fills in one manifest and one function, and the tests say which field is wrong.
- The admin app (milestone 1) can draw each plug-in's and each display's settings form from its manifest.
- `fetch` now gets settings by key, not by environment name; the hallway and vault plug-ins and their tests move over, and no environment name on a running host changes. The calendars plug-in declares its Home Assistant settings and host but still reads them, and the plan's `WANDBILD_CAL_*` names, from the environment itself: its reads also run on use, outside `fetch` (#11).
- `secret` no longer stops a fetch by itself, as `SECRETS` did: a plug-in that needs its secret marks it `required` too. A secret has no default, and its value is cut from the error text the runner logs and keeps.
- Display settings are declared only; the adapter gets them with the admin app (milestone 1).
- A pydantic update can change the generated schema text: `python -m wandbild.manifest schema` writes it again, and a test says so.

## Note, 2026-12-10: the fetch helper and `reads` (#96)

- `wandbild/plugins/http.py` is the one HTTP path for plug-ins: no redirects or proxy, a size limit and a whole-answer deadline, retries with growing waits, Retry-After, ETag and 304 for plain GETs kept in memory, and error kinds (`Offline`, `NotAllowed`, `RateLimited`, `ServerError`, `HTTPFailed`) whose text never names the URL. The calendars plug-in reads through it with no retries, so its `timeout` still holds.
- A manifest may list `reads`; that plug-in gets `fetch(settings, now, inputs)` with each source's last good data, parsed afresh from the store. Like `hosts`, it is declared and checked in review, not enforced. A plug-in that both `reads` another plug-in and lists outside `hosts` needs a maintainer review of what it sends.
- Showing a kind as a line on the wall is #105.

## Note, 2026-12-12: capabilities and the list of display types (#51)

- Push means `_upload`, `_select` and `_delete`; a test fails when one is missing or when a pull display implements any of them.
- Without `read` the state is unknown, never guessed.
- `GET /api/v1/display-types` lists the display folders from their manifests: `id`, `name`, `capabilities` and `pairing` (whether the folder has a `pair` step).

## Note, 2026-12-13: pull displays and the web display (#52 slice 1)

- A display that does not implement push is a pull display: the engine never sends it a command. In a screen slot it renders and records the picture and writes a `select` row only when the picture changes; the newest successful `select` row is the picture the screen fetches. The current and the previous picture are kept, older rows are marked deleted.
- In an off slot a pull display gets one black picture. In an Art Mode slot the last picture stays and the check is `skipped` ("not supported by this display"), with no retry and no give-up. A push display without power is never sent a power command; its check is `skipped` too.
- `wandbild.tv.implements()` decides what an adapter can do. `read()` is `UNKNOWN` when `_read` is not implemented. A manifest with `delivery: push` and `read: false` is refused.
- `wandbild/displays/web/` is the first pull display. A screen checks in each time it fetches the picture (in memory only); no check-in for 60 s reads as `UNKNOWN`, the black picture as `OFF`, any other picture of ours as `ART`. After a slot change the state can read `mismatch` for up to 30 s, until the screen's next check-in.
- A web display that nobody watches reads `unknown` like an unreachable TV: quick tries, a give-up row and the notice follow, per slot. A closed tab is indistinguishable from a dead one.
- The picture route and the screen page are slices 2 and 3 of #52.

## Note, 2026-12-13: creating a display (#9 slice 1)

- `POST /api/v1/displays` takes the adapter from the registry and the resolution from its manifest sizes. A push display needs the screen's network address. A pull display gets the label `<adapter id>:<name>` (unique, never used for networking, unchanged by a rename) and its display caller, whose token is shown once; `POST …/token` mints a new one and revokes the old.

## Note, 2026-12-13: the picture route (#52 slice 2)

- `GET /api/v1/displays/{id}/picture` without `content_id` returns the newest selected picture with an ETag and 304; a display token (bearer or `?token=`, this route only) is the screen's check-in through the display module's `check_in`.

## Note, 2026-12-13: the screen page (#52 slice 3)

- `GET /api/v1/displays/{id}/screen` is a static shell (no token, no id, no login); the token guards only the picture route. The browser check was done by hand on Chromium: the picture loads from `#token=`, and a wrong token shows the "not valid" line.

## Note, 2026-12-13: retire and restore (#9 slice 2)

- A retired display (`tvs.retired_at`) is left out of `store.tvs()`, `tv_names()` and the preview playlist, so the engine, the list, the notice and the preview skip it. Its pictures and log rows stay, its callers are revoked, and restoring brings it back (a pull display gets a new token).

## Note, 2026-12-13: now, log and Try now (#9 slice 3)

- `Engine.wake(tv_id)` sets an event the loop waits on (`stop()` sets it too) and queues the id; the loop then makes one pass for that display only, after dropping its failing run and marking its give-up as forgotten (not read back from the log). A pass already running when a display is retired may still finish for it. Waking never blocks and never talks to a display. The loop's wait is `_wakeup`, not `_stopping`.

## Note, 2026-12-13: pairing from the app (#9 slice 4)

- A display module with a module-level `pair(tv, on_step=...)` can be paired through `POST /api/v1/displays/{id}/pair` (`wandbild/pairing.py`). The thread holds `tv.lock_for(address)`, the lock every adapter session takes, so an engine pass waits. The engine has one loop, so while a pairing holds the lock (up to the module's own limit, about 4½ minutes for the Frame) every display's pass waits, not only this one's. The steps live in memory; the token files stay the record. Retiring or restoring a display drops a finished run.

## Note, 2026-12-15: a plug-in's design file (#27)

- "Plug-ins come only from this repo" does not cover a design: a folder's `designs` entry names a file, and a design comes with the folder, but its markup still reaches a page that Chromium opens with scripts on and no request blocking. So a design is an HTML fragment with `{{ key }}` placeholders that the server **parses and writes out again** (`wandbild/designcheck.py`, standard-library `html.parser`): a closed list of tags, one attribute (`class`, from a named list of text-shaping block classes), text and placeholders only. No `script`, no `on*` attribute, no attribute that carries a URL, no `style`, `id` or `svg`, no comment or declaration. A placeholder holds one value of the plug-in's data (a dotted path), is escaped when filled, and never sits in an attribute. The file is read once; its sha256 is the approval and the bytes that were hashed are the ones that are checked and composed.
- A fragment that does not pass is refused whole, never cleaned. The allow-list may widen later by adding names, never by loosening a rule. A design that is unapproved, changed, too large for its area or refused shows the plain block instead.

## Links

#79, #96, [ADR 0012](0012-plugin-contract.md), [ADR 0007](0007-data-model-and-engine.md), [Add a plug-in](../developer/add-a-plugin.md)
