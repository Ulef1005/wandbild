---
audience: developer
verified: 0.1
---

# Add a plug-in

A plug-in brings one data source to Wandbild: a folder with its fetch code, how often it runs, its settings and invented sample data (ADR 0012). The runner fetches each plug-in in a thread of its own and keeps its last good data, so a plug-in that fails or hangs never stops the others.

1. Make a folder under `wandbild/plugins/`, named after the source in lower case, for example `wandbild/plugins/weather/`. The name is the plug-in's name in the store and in the preview route.
2. In its `__init__.py`, set:
    - `INTERVAL`: seconds between fetches. The data counts as old after twice that.
    - `SETTINGS`: a dict of env names and their defaults, handed to `fetch`.
    - `SECRETS`: the env names of its secrets, names only. On the host they come from a secret manager, never as values in the repo.
    - `REQUIRED` (optional): setting names it cannot run without. While a secret or a required setting is unset, the plug-in is not configured and never fetched.
    - A plug-in whose module does not load, or whose `SECRETS`, `REQUIRED` or `sample.json` has the wrong shape, is left out with a warning in the log: it has no preview either.
    - `TIMEOUT` (optional): seconds a fetch may take before it counts as hanging (default 60). A thread cannot be ended, so a hanging fetch is not started again until the app restarts; its status says so. Give every call to a source its own timeout.
3. Write `fetch(settings, now)`. It returns the data as a dict, or `(data, as_of)` when the source has its own time (the hallway plug-in gives its file's modification time). It raises on any failure; the runner logs the error and keeps the last good data.
4. Add `sample.json` beside it: invented data in the same shape, never real family data. The preview and the tests use it.
5. Test it in a test file of its own, `tests/test_plugin_<name>.py`, with a fake source: no test reaches the network.
    - Put the call to the source in one module-level function, for example `read_forecast(...)`, and replace it in the tests with `monkeypatch.setattr`. Keep its parsing in a pure function you can test against a saved response.
    - Copy `T0`, `AUTH` and `_real_discover` from `tests/test_plugins.py`. The runner pattern: `store.migrate()`, `runner = plugins.Runner([plugin], clock=lambda: T0)`, `runner.tick(T0)`, join the runner's threads, then read `store.plugin(<name>)`.
    - Settings are named `APP_<PLUGIN>_<NAME>`. A list is one string: `;` between items, `|` between fields. Add each new env name to the tuple the test setup clears in `tests/conftest.py`, and set it in a test with `monkeypatch.setenv`.
    - Fail all or nothing: when one part is missing or invalid, `fetch` raises and the last good data stays.
    - Give the data a ready plain-text `line`, so a later screen can show it without a block of its own, and put an example env line in the module docstring.
6. Check it: `GET /preview/plugins/<name>?source=sample` gives the sample; with `APP_PLUGINS=1` and its settings set, `GET /preview/plugins/<name>` gives its last good data and whether it is old.

The hallway plug-in, `wandbild/plugins/hallway/`, is a short example. A plug-in shows on the TV only through a block; until blocks for plug-ins come, the preview route is where its data is checked (ADR 0012).
