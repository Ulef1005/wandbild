# 0012. Plug-ins: one folder per data source

- **Status:** superseded by [0013](0013-plugin-and-display-contract.md) (its Decision section)
- **Date:** 2026-12-10
- **Decided by:** the maintainer; this public record restates the plug-in part of a decision that was recorded in the private repository before the public snapshot (2026-12-08)

## Context

Wandbild's screens show data from several sources: school timetables, calendars, weather, the picture vault. New sources must be quick to add, also by contributors who have never seen the code, and one broken source must never stop the others or empty a screen.

## Options considered

1. **One module per source, wired by hand.** Simple, but every new source touches the engine and the app, and contributors collide in the same files.
2. **A plug-in folder per source, found by itself.** The runner does the fetching, the keeping of the last good data and the error handling for all of them; a source only says what it needs and how to fetch.
3. **Plug-ins installed from outside the repo.** Most open, but it would run foreign code on the home server.

Option 2 was chosen; option 3 is ruled out.

## Decision

Every data source is a plug-in: one folder `wandbild/plugins/<name>/` in this repo, holding `__init__.py` and `sample.json` (invented data, never real personal data). `__init__.py` defines:

- `INTERVAL`: seconds between fetches. Data counts as old after twice that.
- `SETTINGS`: environment name to default (strings), handed to `fetch`. Settings are named `APP_<PLUGIN>_<NAME>`. A list is one string: `;` between items, `|` between fields.
- `SECRETS`: environment names only. While one is unset the plug-in is not configured and never fetched. Secrets come from the host's secret manager, never from the repo.
- `REQUIRED` (optional): setting names that must be set too.
- `configured()` (optional): asked after `SECRETS` and `REQUIRED`, for a plug-in whose environment names come from the plan.
- `fetch(settings, now)`: returns the data (a dict), or `(data, as_of)` when the data has its own time. It raises on any failure, including an invalid setting.
- `TIMEOUT` (optional): seconds a fetch may take before the runner counts it as hanging (default 60). A plug-in that calls the network keeps its own, shorter limit per call, for example `READ_TIMEOUT`.

Wandbild finds a new folder by itself; nothing else is registered. The runner fetches each plug-in in a thread of its own, keeps the last good data in the store when a fetch fails, never starts a fetch that is still running, and shows errors and old data in the app and the notice. `GET /preview/plugins/{name}` shows a plug-in's data, from its sample or live.

## Consequences

- A new source is one folder and its tests (in a test file of its own), and a new block only if no existing block can show its data.
- A plug-in shows on the TV only through a block. A plug-in's own designs come later, each approved once; until then a new plug-in's data is shown on the preview route, and each data dict carries a ready plain-text `line` for that later step.
- No test reaches the network: a plug-in's reader is one module-level function that tests replace with a fake.
- Plug-ins come only from this repo.

## Links

[Add a plug-in](../developer/add-a-plugin.md), [ADR 0007](0007-data-model-and-engine.md) (the store keeps each plug-in's last data), [ADR 0011](0011-api-first.md) (the preview route)
