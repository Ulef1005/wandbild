---
audience: developer
verified: 0.1
---

# Add a plug-in

A plug-in brings one data source to Wandbild: a folder with its fetch code, how often it runs, its settings and invented sample data (wandbild-private ADR 0003). The runner fetches each plug-in in a thread of its own and keeps its last good data, so a plug-in that fails or hangs never stops the others.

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
5. Test it in `tests/test_plugins.py` with a fake source: no test reaches the network.
6. Check it: `GET /preview/plugins/<name>?source=sample` gives the sample; with `APP_PLUGINS=1` and its settings set, `GET /preview/plugins/<name>` gives its last good data and whether it is old.

The hallway plug-in, `wandbild/plugins/hallway/`, is a short example.
