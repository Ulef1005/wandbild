---
audience: developer
verified: 0.1
---

# Add a plug-in

A plug-in brings one data source to Wandbild: a folder with a manifest (`plugin.json`), a `fetch` function and invented sample data ([ADR 0013](https://github.com/Ulef1005/wandbild/blob/main/docs/adr/0013-plugin-and-display-contract.md)). The runner fetches each plug-in in a thread of its own and keeps its last good data, so a plug-in that fails or hangs never stops the others.

| You want to … | You write |
| --- | --- |
| show data from a new source (a service, a file, a sensor) | a plug-in, this page |
| support a new kind of screen | a display adapter, see [Add a display](add-a-display.md) |
| change how the data looks on the TV | a block; ask in an issue first |

## Steps

1. Copy `wandbild/plugins/_template/` to `wandbild/plugins/<id>/`. The id is lower case, digits and `_`, for example `weather`; it is the plug-in's name in the store and in the preview route.
2. Fill in `plugin.json`. Its fields are checked when Wandbild loads the folder, and a wrong one is named in the error (the full list is in the published schema, [`docs/schema/plugin.schema.json`](https://github.com/Ulef1005/wandbild/blob/main/docs/schema/plugin.schema.json)):
    - `id` (the folder's name), `name`, `version`, `description`, and `author`: your GitHub handle, without `@`, so you are credited.
    - `wandbild`: the Wandbild versions it works with, for example `">=0.1,<1.0"`.
    - `settings`: each has a `key` (what `fetch` reads), a `label` and `help` for the settings form, a `type` (`text`, `number`, `boolean`, `choice` with `choices`, `url`, `path`) and a `default`. Mark a token or password `secret`: it is never shown or logged, and on the host it comes from a secret manager, never from the repo. Mark a setting `required` when the plug-in cannot run without it: until it is set, the plug-in is not fetched. `show_if` shows a setting only while another one `equals` a value, is `any_of` several, or is `not` one; a hidden setting never counts as required.
    - `sizes`: what its data can fill on a screen: `cell`, `wide`, `full`.
    - `hosts`: every host `fetch` calls. Review checks the code against this list.
    - `reads` (optional): other plug-ins whose last good data `fetch` needs, for example the calendars for a forecast at an event's place. A plug-in that both `reads` another plug-in and lists outside `hosts` needs a maintainer review of what it sends.
    - `interval`: seconds between fetches; the data counts as old after twice that. `timeout`: seconds a fetch may take before it counts as hanging (default 60). A thread cannot be ended, so a hanging fetch is not started again until it returns; give every call to the source its own, shorter timeout.
3. Write `fetch(settings, now)` in `__init__.py` (`fetch(settings, now, inputs)` when the manifest lists `reads`: `inputs[<id>]` holds that plug-in's last good `data`, its `fetched_at` and whether it is `old`. Its `data` is `None` until its first good fetch, and the whole entry is `None` when that plug-in did not load). `settings` holds each setting's value by its key, as a string. Call the source through `wandbild.plugins.http.request(url, label=..., timeout=...)`: it reads the whole answer within a size limit, retries with growing waits, honours Retry-After on 429 and sends If-None-Match. It never follows a redirect or a proxy. A failed request raises a kind the wall and Telegram can name: `Offline`, `NotAllowed`, `RateLimited`, `ServerError` or `HTTPFailed`; an answer over the size limit raises `TooLarge`, a `ValueError`. Keep its tries and waits under the manifest's `timeout`; the template shows how. Return the data as a dict. When the source has its own time, return `(data, as_of)`: the hallway plug-in gives its file's modification time. Raise on any failure: the runner logs it and keeps the last good data. Fail all or nothing: when one part is missing or invalid, raise.
4. Put invented data of the same shape in `sample.json` (or the file `sample` names), never real family data. The preview and the tests use it, so the plug-in can be shown without accounts or keys.
5. Copy `tests/test_template_plugin.py` to `tests/test_<id>.py` and point it at your folder. No test reaches the network: put the call to the source in one module-level function and replace it with `monkeypatch.setattr`. Keep the parsing in a pure function you can test against a saved response.
6. Run `.venv/bin/pytest tests/test_<id>.py tests/test_plugins.py`. `tests/test_plugins.py` loads every plug-in folder strictly and names the file and the field that is wrong.
7. Check it in the app: `GET /api/v1/preview/plugins/<id>?source=sample` gives the sample; with `APP_PLUGINS=1` and its settings set, `GET /api/v1/preview/plugins/<id>` gives its last good data and whether it is old.
   `GET /api/v1/preview/gallery` shows every plug-in as a card: its sizes, `hosts`, `reads` and sample. A plug-in that does not load shows as a red card with the reason, and the gallery test then fails the check.

## Settings on the host

A setting's value comes from the environment variable `APP_<ID>_<KEY>` in capitals, for example `APP_WEATHER_CITY`; unset, the default applies. Tests never see the host's values: `tests/conftest.py` clears every plug-in setting's variable before each test. Set one in a test with `monkeypatch.setenv`.

The hallway plug-in, `wandbild/plugins/hallway/`, is a short real example. A plug-in shows on the TV only through a block; until blocks for plug-ins come, the preview route is where its data is checked.

## A source of pictures

A plug-in that finds pictures to import instead of data to show sets `"role": "art"` in `plugin.json`. It has no `fetch`, `interval` or `sizes` (the runner never calls it); it exports `search(settings, query)`, which lists pictures, and `item(settings, id)`, which returns one picture with its bytes. Each picture carries its `licence` (`code`, `name`, `url`), its `author`, a `credit` line and its `source` (`site`, `id`, `url`). Refuse a picture whose licence or author is missing rather than guessing. Its `sample.json` is `{"results": [...]}`, invented pictures of the shape `search` returns. `wandbild/plugins/commons/` is the example: one request at a time, a User-Agent that names the repository, and only the hosts its manifest lists.

