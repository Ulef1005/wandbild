# 0013. Plug-ins and display adapters: one folder, a manifest, a fixed interface

- **Status:** accepted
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

## Links

#79, #96, [ADR 0012](0012-plugin-contract.md), [ADR 0007](0007-data-model-and-engine.md), [Add a plug-in](../developer/add-a-plugin.md)
