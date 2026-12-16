Serves App Standard stage 1: versioned API contract.

# Wandbild API contract v0.1.0

## Authentication

Every route is under `/api/v1`. The routes of the first versions (`/health`, `/tv`, `/preview…`, `/daytypes`) moved there on 2026-12-12 and no longer answer under their old paths. The OpenAPI file is `docs/openapi.json`, published with these docs and served at `GET /api/v1/openapi.json` (no token); a test fails when it differs from the served routes (`python -m wandbild.openapi` writes it). FastAPI's `/docs` and `/redoc` are off. The API answers on the home network only, as the server sees the client (behind a reverse proxy on the same host that is the proxy, unless `APP_TRUSTED_PROXIES` names it; the server warns at start when it is empty): a client address that is private, loopback, link-local or in the shared block 100.64.0.0/10 that Tailscale uses, else 403. `X-Forwarded-For` counts only when the peer is in `APP_TRUSTED_PROXIES` (a comma-separated list of addresses or networks); then the rightmost address that is not itself a trusted proxy is the client. Each write is logged with the caller's name, its path without the query and the status, never a token.

`Authorization: Bearer <token>`. Each caller has its own token, kept only as a hash (ADR 0014). A caller has a role: `admin`, `family` or `display`. Missing, malformed, unknown or revoked tokens return 401 with WWW-Authenticate: Bearer. A route that needs another role returns 403. A `display` token belongs to one display and gets 403 on every other route. A nonempty `APP_TOKEN_<CALLER>` value still works: the first time it is used it becomes an admin caller of that name, unless a caller of that name exists, so a revoked one stays revoked. Callers are managed with `python -m wandbild.store caller add|revoke|list`. A display token may also be sent as `?token=` on that display's own screen routes only. Caller names and tokens are never logged together. Static shell assets are public.

## Setup

`GET /api/v1/setup` (admin, family): `{steps, done, total}`. Each step is `{id, title, done, detail}`; `detail` says in a few words what is open, never a value. Nothing is stored for it: every call works the steps out again. The steps, in order:

1. `plugins`: every plug-in is configured; `detail` names those waiting for a setting.
2. `home-assistant`: the last Home Assistant test was ok.
3. `ai`: the last AI test was ok.
4. `display`: a live display is ready: a push display is paired, a pull display's token was used.
5. `people`: at least one person.
6. `pictures`: at least one picture card that is not retired.
7. `day-types`: the calendars were read lately with no failing calendar, and a live display has a plan the app accepts.

## Secrets

A secret is kept encrypted (ADR 0015) and read through one resolver: a value saved in the app, else the environment. No route returns a value.

- `GET /api/v1/secrets` (admin, family): `{secrets: [{name, state, used_by: [{plugin, stopped}]}]}`. `state` is `set` (saved or in the environment), `missing`, or `pairing` (reserved: no display writes a secret yet; the Frame's tokens are files on the host). `used_by` names the plug-ins that read it, and `notice` for the Telegram settings; `stopped` is true while the secret is missing and that plug-in cannot run. The names are the plug-ins' secret settings, the calendars of the plan (link, user and password names) and `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- `PUT /api/v1/secrets/{name}` (admin) with `{value}`: saves it, 1 to 4096 characters, no control characters and no space or line break at the start or end (nothing is trimmed); answers the entry. 404 for a name the app does not know, 422 for a bad value or a name already saved as a plain setting, 503 when the store or the key file cannot be used. A saved value that cannot be decrypted (the key file was lost or changed) reads as not set: the list answers 503 until it is saved again.
- `DELETE /api/v1/secrets/{name}` (admin): removes the saved value; a value in the environment still counts, so the state may stay `set`.
- A name that starts with `PLUGIN_` (and has more after it) is accepted by `PUT` and `DELETE` although no plug-in declares it: it is the secret of a config plug-in (#25). `GET` lists every stored `PLUGIN_` name, used or not (`used_by: []`). Any other unknown name, and a malformed `PLUGIN_` name, is 404.
- Family gets 403 on both writes.

## Connections

- `GET /api/v1/connections/ha` (admin, family): `{url, token, last_test}`. `url` is the saved Home Assistant address or null; `token` is the state of `HA_LONG_LIVED_TOKEN` (`set`, `missing`, `pairing`, or `unreadable` when a saved value cannot be decrypted); `last_test` is the last test or null. Never the token.
- `PUT /api/v1/connections/ha` (admin) with `{url}`: saves the address, `http://` or `https://` with a host and no user, query, fragment or space (422 otherwise); a changed address clears `last_test`, which belongs to the address it asked. The calendars read it at once. The token is saved with `PUT /api/v1/secrets/HA_LONG_LIVED_TOKEN`.
- `POST /api/v1/connections/ha/test` (admin): asks Home Assistant for its version, without following a redirect, and keeps and returns `{at, ok, version, error}`. `error` is null, or one of `NotSet` (no address or token), `Offline`, `NotAllowed` (the token was refused), `RateLimited`, `ServerError`, `HTTPFailed`, `BadAnswer` (no printable version of up to 100 characters in the answer). 503, with nothing stored, when a saved secret cannot be decrypted. Family gets 403 on both writes.

- `GET /api/v1/connections/ai` (admin, family): `{provider, model, base_url, key, last_test, cost_per_picture}`; `key` is the state of `AI_API_KEY`. Never the key. `estimate_per_picture_eur` and `spent` (#283, add-only): the job's own estimate of one picture in EUR (the same mean or floor, null for `on-device` and while no provider is set) and `{month, eur, pictures}`, what the current month (house time, `YYYY-MM`) has spent on tagging and on how many calls. `cost_per_picture` (#284, add-only) is `{eur, basis, calls}`: the mean cost of the last 20 recorded tagging calls (`basis` `average`), the 0.02 floor before any call (`estimate`), or 0 for `on-device`. OpenRouter's cost is in US dollars and counted 1:1.
- `PUT /api/v1/connections/ai` (admin) with `{provider, model, base_url?}`: `provider` is `anthropic`, `openrouter` or `on-device`; `model` is 1 to 100 letters, digits and `. _ : / @ -`; `base_url` is an optional address (a test server, or the on-device server, which needs one). 422 for anything else. The key is saved with `PUT /api/v1/secrets/AI_API_KEY`; its `used_by` is `tagging`.
- `POST /api/v1/connections/ai/test` (admin): lists the provider's models with the saved key (no redirect) and keeps and returns `{at, ok, model_listed, error}`. `model_listed` says whether the chosen model is in the list, or null when the answer has no list. On-device never sends a key, saved or not. `error` is null, `NotSet` (hosted providers need a key), `Offline`, `NotAllowed`, `RateLimited`, `ServerError`, `HTTPFailed` or `BadAnswer`. Family gets 403 on both writes.

## People

- `GET /api/v1/people` and `GET /api/v1/people/{id}` (any signed-in caller): a person is `{id, name, kind, colour, birthday, created_at, role}`. `kind` is `child`, `adult` or `guest`; `colour` is `#rrggbb` or null; `birthday` is `YYYY-MM-DD` (1900 until today) or null; `role` is `none`, `family` or `admin`, read from the person's live caller. Never a token.
- `POST /api/v1/people` (admin) with `{name, kind, colour?, birthday?, role?}`: 201. With `role` `family` or `admin` it also makes the person's caller, named like the person, and the answer holds its `token`, shown once. 409 when a live caller already has that name (nothing is written).
- `PUT /api/v1/people/{id}` (admin): changes what is sent. A different `role` revokes all the person's live admin and family callers and, for `family` or `admin`, makes a new one; its `token` is in this answer only. The same role changes nothing. Renaming the person does not rename an existing caller.
- `DELETE /api/v1/people/{id}` (admin): revokes the person's callers, clears their `person_id` and removes the person.
- A person is `admin` when any of their live callers is. A name may not start with `display-`. The last live Admin can be neither demoted, nor given `none`, nor removed: 409. A family caller gets 403 on every write. 422 for a bad field or an unknown key; 404 for an unknown or huge id.

## Callers: API access

Admin only. These routes manage the admin and family callers; a display's token is managed under its display (`POST /api/v1/displays/{id}/token`), so a display caller is not listed here and `DELETE` on its id is 404.

- `GET /api/v1/callers`: `{"callers": [...]}` with `id`, `name`, `role`, `person_id`, `created_at`, `last_used_at`, `revoked_at` (null while live). Never a token.
- `POST /api/v1/callers` with `{"name", "role": "admin" | "family", "person_id"?}`: 201 with the caller and its `token`, shown once, `Cache-Control: no-store`. 409 for a name a live caller holds (compared without regard to case) or a person that does not exist; a revoked name can be made again. 422 for an empty or long name (1 to 100 characters), a name that starts with `display-` (kept for display callers) or holds control characters, another role or an unknown key. 503 when the store cannot be written; for `DELETE` that means nothing was revoked.
- `DELETE /api/v1/callers/{id}`: revokes it; its token gives 401 at once. 404 for an unknown, already revoked or display caller. 409 when it is the last live Admin.

## POST /api/v1/setup-link

The one-time setup link (#5): how the first person of an install becomes Admin on a device, without a password.

- On the server, as the service's user with the service's environment: `python -m wandbild.store caller link [--name admin]`. It prints one line, `<APP_URL>/#setup=<secret>`, valid 15 minutes and good once; a new link removes the older ones. Without `APP_URL` it exits non-zero and names the variable. It also works when an Admin exists (a lost device) but needs shell access to the server. The service itself never makes a link, so no secret reaches its journal.
- `POST /api/v1/setup-link` with `{"secret": "<the part after #setup=>"}`, no bearer token. 200 with `{token, name, role}` and `Cache-Control: no-store`: an Admin caller made on the spot (a taken name gets `-2`, `-3`), its token shown once. 410 for a link that is used, expired or unknown (one answer, naming the command). 422 for a body that is not exactly `{"secret": "..."}` (also a secret over 256 characters); it never repeats what was sent. 413 for a body over 4 KiB. 503 when the store cannot be written; the link is kept, so try again. The write log names the new caller, never the secret or the token. `GET` is 405.
- The server keeps only `APP_STATE/setup-<sha256 of the secret>.json` (0600, `{name, expires_at}`), claimed by renaming it, so of two requests at once one wins. A crash right after the claim burns the link: make another. A new link replaces the old ones only once it is fully written.

## GET /api/v1/health

200 JSON: `{"status":"ok","version":"0.1.0","store":<schema version>}`. The version comes from wandbild.__version__; store is the database schema version (`PRAGMA user_version`), which equals the number of migrations. The app migrates the database at start, creating it if it is missing, so a fresh empty database also reports the newest version. A database that cannot be read, or one replaced by an older version while the app runs, surfaces as a server error. Clients must not cache this endpoint.

## GET /api/v1/preview

Changes no data of its own, apart from the caller's last-used time; it may start a new read of the school calendars from Home Assistant, which stores them after the answer, and never waits for it. Query: `hours` (3, 12 or 24, default 12), `at` (ISO date and time; without an offset it is local time, Europe/Vienna; default now) and `display` (a live display's id: the timeline of that display's plan instead of the first display's; 404 for an unknown or retired display, and the sample with `"sample": true` for a display with no plan). `date` (YYYY-MM-DD, from yesterday to 62 days ahead, as the clock of Europe/Vienna reads) lists the slots that start on that day instead, with the answer's `date` set and `hours` null; `date` together with `at`, a date out of that range or an unreadable one is 422. Any other `hours` or an unreadable `at` returns 422. 200 JSON:

```json
{"at": "2026-12-09T06:30:00+01:00", "hours": 12, "sample": true,
 "timeline": [{"slot": "Early", "date": "2026-12-09", "start": "2026-12-09T06:00:00+01:00",
               "end": "2026-12-09T08:00:00+01:00", "screen": "school-morning", "kind": "screen",
               "title": "School morning", "sources": ["School morning", "Art Archive"],
               "picture": "/design/screens/02-school-morning/light-1920.png", "day_type": "School day",
               "children": {"Mia": "school", "Jonas": "day-off"}, "now": true},
              {"slot": "Day", "date": "2026-12-09", "start": "2026-12-09T08:00:00+01:00",
               "end": "2026-12-09T13:00:00+01:00", "screen": "art-mode", "kind": "art-mode",
               "title": "Art Mode", "sources": [], "picture": null, "day_type": "School day",
               "children": {"Mia": "school", "Jonas": "day-off"}, "now": false}]}
```

`timeline` holds every slot that overlaps `at` to `at + hours`, each with its own start and end; the first entry is the slot showing now (`now: true`). A window that reaches the first or last day of the calendar returns 422. Each entry carries its `day_type` (one of the five house words, the TV's day type of `GET /daytypes`; a slot belongs to the day it starts on, so Monday 02:00 is Sunday's Night) its `children` (each child's day: `school`, `weekend`, `public-holiday`, `school-holidays` or `day-off`, from the calendars, or by the rules alone when there is no calendar data) and its screen's `kind`: `screen` (one of ours), `art-mode` (the TV's own art, no picture) or `off` (TV off: `screen: "off"`, title "TV off", no picture). Each entry also carries `why`, one sentence that names the day type that chose the screen (for the Evening, tomorrow's), and `gate`: null, or `{reason, until}` when the slot's start lies in the quiet hours of that display (its own, else the house's); the display's own window shows to every caller of the preview in `reason`. An off slot is never gated. In a date's list `now` marks the slot on at the real time. `picture` is null for every screen without a picture of ours. `empty` is null, or `{rule, reason}` when the art of a template screen has no picture left in the vault: `rule` is the art's word and `reason` the first condition no card meets, worded to finish "the rule <rule> finds none ..." (`in the vault`, `tagged with that word`, `marked ok for the family`, `that is a whole poster`, `whose picture file can be read`). Only the art is asked, not the pictures of the data blocks; Art Mode, Off and a screen that is not a template have none. It reads the vault and remembers nothing. The playlist is the first TV's stored playlist, else the first one stored (`"sample": false`). While none is stored, or when the database cannot be read, it is the sample of the draft playlist with its approved pictures (`"sample": true`).

## GET /api/v1/templates

Admin and family. 200 `{"templates": [{"id", "name", "shipped", "art", "side", "columns"}]}`: the template files that pass their check, sorted by `id` (`name` is the id, `shipped` is true), then the saved templates, oldest first (`id` is `my-<n>`, `shipped` is false). An area template (`area`) is left out. `art` is the art's share of the screen (`1`, `3/4`, `2/3`, `1/2` or `1/3`), `side` is `left` or `right` (`null` for a whole-screen art), `columns` is the number of data columns beside it (0 to 2). `Cache-Control: no-store`. The slot plan editor lists these (#12 slice 4).

## POST /api/v1/templates

Admin only. Body `{name, body}` and nothing else (422): `name` is 1 to 60 characters after trimming and unique among the saved templates whatever its case (a duplicate is 422; a saved template may share a shipped template's name, the `shipped` flag tells them apart), `body` has the keys of a template file (`art`, `side`, `columns`, `wall`) and passes the template check; a body with an `area` is 422. 201 with the template as `GET /api/v1/templates/{id}` shows it. The server mints the id `my-<n>`; the number of a deleted template is never given again.

## GET /api/v1/templates/{id}

Admin and family. A shipped or a saved template: `{id, name, shipped, body, used_by}`, a saved one also `created_at` and `updated_at`. `used_by` is one entry per screen that names the template: `{plan, screen, slots: [{day_type, slot}], displays: [name]}`: the plan, the screen, the slots of the plan's columns that show the screen (the next-day map of an Evening counts) and the live displays that show the plan. A plan no display shows is listed with no displays. An unknown id is 404.

## PUT /api/v1/templates/{id}

Admin only. Body `{name, body}` as for POST. A refused body or a taken name is 422, also on a shipped id; then a shipped template cannot be changed (409); an unknown id is 404; a saved template whose stored body is damaged is 503. In one transaction the row is replaced and every plan that uses the template is checked against the new body: if a plan that resolved before would not now (for example two columns to one), nothing changes and the answer is 409 `{"detail": {"message", "used_by"}}` with the entries of the plans that would break. A plan that was already broken for another reason is not counted. 200 with the template as GET shows it. A screen's picture is made from the composed page's bytes, so the next render shows the change.

## DELETE /api/v1/templates/{id}

Admin only. Deletes a saved template. A shipped template is 409; an unknown id is 404. In one transaction every screen of every plan whose `template` is this id gets `template: "art"` (the whole-screen art) with its `blocks` removed and its `word` kept, each plan that resolved before is checked with the plan check after the rewrite, and the row is deleted. If such a plan would fail the check, or a plan's text names the id and cannot be read, nothing changes and the answer is 409 `{"detail": {"message", "used_by"}}`. A plan that was already broken for another reason is rewritten all the same and does not stop the delete. 200 `{"id", "used_by"}`: the screens that changed, in the shape `GET /api/v1/templates/{id}` gives (plan, screen, slots, displays). The number of a deleted template is never given again.

## GET /api/v1/displays

Read-only, from the store alone: it never talks to a TV. Query: `at` (as for `/preview`, default now; a time outside the years 2000 to 2100 is 422). `at` is only the clock for `stale`: the status is always the newest check. 200 JSON, one entry per TV:

```json
{"displays": [{"id": 1, "name": "living room", "plan": "living room plan", "shown": "school-morning", "since": "2026-12-14T06:01:00+01:00",
          "checked_at": "2026-12-14T06:03:00+01:00", "last_answer": "2026-12-14T06:03:00+01:00",
          "stale": false, "mismatch": false, "screen_expected": "school-morning",
          "picture": "/api/v1/displays/1/picture?content_id=MY_F0001", "reason": null}]}
```

`plan` is the name of the plan the display shows (`null` without one), so a client finds the displays that share a plan (added 2026-12-13, #12 slice 4). `reason` is the engine's own free text for its newest check (for example why a skip happened or an error's name and message): it is for a person to read, not a fixed vocabulary, and it can name an address.

`shown` is what the engine's newest check found: `off`, `tv` (normal TV), `art` (Art Mode with other art), a screen id of ours, `unknown` (the TV's state could not be read: unpaired, a timeout or a state the adapter does not know), `no-answer` (the check failed: the read, or an earlier step of that pass) or `never` (no check yet). These words are never a screen id of ours: a playlist naming a screen so is refused. `since` is the first of the unbroken checks that showed the same, reading at most 10,000 checks back (about a week at 60 s), `last_answer` the newest check the TV answered with off, Art Mode or normal TV. Check rows whose time cannot be read are skipped. `stale` is true when the newest check is older than three check intervals (at least 3 minutes): the engine is not checking, so nothing is current. `mismatch` says the newest check did not show what the playlist wants (`screen_expected`); normal TV is never a mismatch. `picture` is set only for a screen of ours while not stale; other art never gets one.

## GET /api/v1/preview/plugins/{name}

Read-only. Query: `source`, `live` (default) or `sample`. 200 JSON: `{"name", "source", "data", "fetched_at", "old"}`; `data` is the plug-in's invented sample, or its last good data (null when it was never fetched) with the time of that data and whether it is old (older than the plug-in's `old_after`: twice its interval; a config plug-in's own value, #25). An unknown name is 404.

## GET /api/v1/display-types

Read-only. 200 JSON: `{"display_types": [{"id", "name", "capabilities": {"sizes", "power", "read", "delivery"}, "pairing"}]}`, one per display folder under `wandbild/displays/` that loads, sorted by `id`; `pairing` is true when the display has a pairing step. 401 without a token, 403 for a display token.

## Displays: create, read, edit and the display token

All four need the admin role (403 for family and display tokens, 401 without a token).

- `POST /api/v1/displays`, body `{"name", "adapter", "resolution", "address"?, "plan"?}`, no other fields. 201 with the display: `{"id", "name", "adapter", "model", "address", "resolution", "plan", "retired_at", "quiet_hours", "refresh", "kinds"}`. `adapter` must be an `id` from `/api/v1/display-types`, `resolution` one of its `capabilities.sizes`, `plan` the name of a playlist; a failure is 422 naming the field, a name already used is 409. A push display needs `address` (the screen's network address). A pull display (the web screen) takes none: the server stores `<adapter id>:<name>` as a label, never used for networking and unchanged by a rename, and answers `address: null`. For a pull display the answer also holds `token`, its display token, shown once.
- `GET /api/v1/displays/{id}`: the same object, without a token. 404 for an unknown id.
- `PUT /api/v1/displays/{id}`, body any of `name`, `resolution`, `plan` (`null` clears the plan), `quiet_hours` (`HH:MM-HH:MM`, `null` clears the display's own window; 422 for anything else, and for a start equal to the end), `refresh` (hours between pictures: 1, 3, 6 or 24; `null` returns it to the house's rate; 422 for any other number or a non-number); `kinds` (#415, the card kinds the display may show: a list of `photo`, `drawing`, `artwork` and `poster`; each once, 422 for an empty list, an unknown or repeated kind or a non-list; `null`, or all four, removes the limit; the display answers all four kinds when it has no limit; it applies on top of the selection rules, shared or own, and is kept when the display goes back to the shared rules; with a limit a card with no kind never shows, except a pinned one); the adapter cannot change. 200 with the display; 422, 404 or 409 as above.
- `POST /api/v1/displays/{id}/token`: a new display token for a pull display, shown once in `{"token"}`; the old one stops working at once. 422 for a push display, 404 for an unknown id.

## Displays: retire and restore

Both need the admin role.

- `DELETE /api/v1/displays/{id}`: retires the display. 200 with the display, `retired_at` set. The engine, `GET /api/v1/displays`, the notice and the preview leave it out; its callers are revoked, so its tokens give 401; its pictures and log rows stay. Retiring a retired display changes nothing; an unknown id is 404.
- `POST /api/v1/displays/{id}/restore`: brings a retired display back. 200 with the display; a pull display also gets a new `token`, shown once, because the old ones stay revoked. 409 when it is not retired.
- A retired display cannot be edited or given a token (409). `POST /api/v1/displays` with a retired display's name is 409 and names the restore call. `python -m wandbild.store seed` with a retired name restores it too, but mints no token: a pull display then needs `POST /api/v1/displays/{id}/token`.

## Displays: now, log and Try now

- `GET /api/v1/displays/{id}/now` (any user caller): what the display shows and why. The display's status as in `GET /api/v1/displays` (`shown`, `since`, `checked_at`, `last_answer`, `stale`, `mismatch`, `picture`, `screen_expected`, `reason`) plus, from its newest log row, `slot`, `slot_start` and `day_type`. A display with no log yet gives `shown: "never"` and nulls. It reads the store only and never talks to the display. It also answers `hold`, the hold now on the display, `{until, kind}` (`kind` is `screen` for a plan or inline screen, `picture` for an uploaded one; `until` an ISO time) or `null` when none lasts, and `hold_options`, `{slot_end, tonight}`: the ISO times at which a hold started now would end for "until this slot ends" and for `"tonight"`, as `POST /show` computes them, each `null` when none can be worked out (no plan, an off slot now, a plan or window that cannot be read). It writes nothing.
- `GET /api/v1/displays/{id}/log` (any user caller): the log rows, newest first. `limit` is 1 to 500 (default 100, else 422); `before` is a row id, to page back. `next` is the id to pass as `before` for the next page, or null at the end.
- `POST /api/v1/displays/{id}/check` (admin or family), "Try now": the engine makes one pass for this display at once, with its give-up forgotten. 202 `{"queued": true}`; the pass runs after the answer. 503 while the engine is off. A display token gets 403.
- An unknown or retired display is 404 on all three.

## Displays: pairing

Both need the admin role. Only a display whose module has a `pair` (today the Frame 2022) can be paired.

- `POST /api/v1/displays/{id}/pair`: starts pairing and returns 202 at once with the progress. The display shows an Allow prompt for each step. 422 when the display has no pairing; 409 while a pairing of this display runs; 404 for an unknown or retired display. The pairing runs under the display's lock, so an engine pass waits for it.
- `GET /api/v1/displays/{id}/pair`: `state` (`idle`, `running`, `done` or `failed`), `step` of `steps` (1 and 2 are the module's steps, each a prompt on the display unless it was paired before; 3 is done; 0 while it waits for the lock), and `error` on failure. The progress is kept in memory only: after a restart it reads `idle`. The tokens stay in their own files.

## Quiet hours: GET and PUT /api/v1/quiet-hours

`GET` (Admin, Family) answers `{quiet_hours}`: the house's window as `HH:MM-HH:MM` in Europe/Vienna, or `null`. `PUT` (Admin) takes `{quiet_hours}` with the same text, or `null` to remove it, and answers as `GET` does; `25:00-06:00`, `22:00-22:00` and anything not in the form are 422, a Family caller is 403. A window that ends before it starts crosses midnight (`22:00-06:00`: 22:00 up to, not including, 06:00). A display with its own `quiet_hours` (`PUT /displays/{id}`, also in the display's read) uses that window instead of the house's. Inside the window the engine sends nothing to a screen or Art Mode slot and writes one skipped check, "quiet hours until HH:MM", that keeps the screen the display showed before (`unknown` when none is known). It is no reading: the "fixed" notice waits for a real check, and a school morning held back at its start is left out of the measure. As any skip, it ends a "gave up" run. An off slot and Try now are not held back. The value may also come from the `APP_QUIET_HOURS` environment variable until a window is saved.

## Refresh rate: GET and PUT /api/v1/refresh

Add-only (#293). `GET` (Admin, Family) answers `{refresh}`: the hours between two pictures on a display that has no rate of its own, 1, 3, 6 or 24 (the default: one picture a day, as before). `PUT` (Admin) takes `{refresh}` with one of the four numbers, or `null` to return to 24, and answers as `GET` does (a value in the environment as `APP_REFRESH` applies until one is saved, as for the quiet hours; `null` removes the saved one); any other value is 422 and changes nothing. A display's own rate is `refresh` on `PUT /api/v1/displays/{id}` (the same four numbers, or `null` for the house's). The hours count from local midnight (Europe/Vienna): at 1 hour a new picture is chosen at every full hour, at 3 hours at 00, 03, 06 and so on. The engine uploads the new picture only if its bytes are new to the display; Art Mode and a normal TV are not changed by it, quiet hours and a hold still win (a held screen is chosen as it was before this setting), and a display with several uploads a day at "every hour" wears the TV's own storage (not measured). A display's picture in a block is its own: displays that share a screen do not share the card of an hourly display.
## Show now: POST and DELETE /api/v1/displays/{id}/show

`POST` (Admin only: 403 for family and display tokens) puts one screen on the display in place of the plan's and makes one pass for it at once, which quiet hours do not hold back. The body is `{screen | inline, hold?}`: `screen` names a screen of the display's own plan (a screen of kind `screen`), or `inline` is `{template, blocks?, word}`, checked as a plan screen is; exactly one of them. `hold` is 1 to 1440 minutes, or `"tonight"` (whichever comes first of the start of the display's quiet-hours window, or its end when it is running now, and its next off slot, else midnight, Europe/Vienna); without it the screen stays until the slot now on ends. A new hold replaces the old one. 202 with `{queued: true, hold_until}`. 422 for a body that is not exactly one screen, an unknown screen, a bad inline screen or a `hold` out of range; 404 for an unknown or retired display; 409 when the display has no plan or the slot now on is an off slot; 503 while the engine is off or the store cannot be read. When the hold ends the display returns to the plan; an off slot switches the display off and ends the hold; Try now sends the held screen again and keeps the hold.

`DELETE` (Admin) ends the hold and makes one pass: 202 `{queued: true}`, also when nothing is held; 404, 503 as above.

## Show now with a picture: POST /api/v1/displays/{id}/show/picture

`POST` (Admin only, as `/show`) puts an uploaded picture on the display. The body is the raw image, with `Content-Type: image/jpeg` or `image/png`; query `hold` is as in `/show` (1 to 1440 minutes, `tonight`, or none for until the slot ends). The picture is read as a stream and stopped at 20 MB, decoded in a child process (30 s, 40 megapixels, no animation) and saved as a new JPEG of exactly the display's size on black, never cropped, with no EXIF, GPS or colour profile. It goes through the normal slot path, so the display's check and its log show it like any screen. A new picture or `/show` replaces the hold; the older file is removed after ten minutes. 202 with `{queued: true, hold_until}`. Every check that needs no body runs first: 415 for another `Content-Type` (and for bytes that are not a JPEG or PNG), 413 for over 20 MB (by `Content-Length` or by the stream), 404, 409 (no plan, or the slot now on is an off slot), 422 for a bad `hold` or a display with no usable size, 503 while the engine is off or the store fails. 422 also for a picture that cannot be read, is animated, is over 40 megapixels or takes over 30 s.

## GET /api/v1/preview/picture

Admin and family (a display's own token is 403, no token 401). Query, all three required: `display` (a live display's id), `date` (YYYY-MM-DD, from yesterday to 62 days ahead) and `slot` (a slot name of the display's own plan on that date, as `GET /api/v1/preview?display=&date=` lists it for a display with a plan, exact case; a display without a plan lists the sample there and has no picture here). 200 `image/jpeg` at the display's resolution, `Cache-Control: no-store`: the plan's screen for the slot on that date (no hold and no quiet-hours gate: `gate` in the list says that), rendered from live data when asked, so a request can take several seconds. It stores nothing and remembers no vault picture, so looking never changes which poster comes next. 404 for an unknown or retired display or a slot the date does not have; 409 when the display has no plan or the slot shows Art Mode or Off (no screen of ours); 422 for a date out of range or a missing or unreadable parameter; 503 when the plan cannot be read, the screen cannot be rendered or another render has run for 15 seconds, without the reason. One render runs at a time in the process, as for `/render`.

## GET /api/v1/preview/gallery

Read-only. 200 `text/html`: every plug-in folder as a card with its sizes, `hosts`, `reads` and sample data. It is never composed from live data, so no vault picture reaches it.

## GET /api/v1/displays/{id}/picture

Query: `content_id` (optional). Our rendered JPEG, from APP_STATE/pictures; the TV is never asked for a thumbnail.

- With `content_id`, for a user caller: that picture (the bar's thumbnail); any other id, or a file outside that folder, is 404.
- Without it, or with a display token: the picture the display shows now, the newest successful `select` row of its log; 404 before the first one. The answer has an `ETag` (the picture's sha256, quoted), `Cache-Control: no-cache, private` and `Referrer-Policy: no-referrer`. A request whose `If-None-Match` names that ETag gets 304 with an empty body.
- Who: any user caller's bearer token, or the display token of exactly this display, as a bearer or as `?token=` (for a screen that cannot send a header). This is the only route that takes `?token=`, and only a display token counts there; on every other route a query token is ignored, so the call is 401. A display token of another display is 403; no valid token is 401, also for a request that would be 304.
- A fetch with a display token is the screen's check-in: the display's state reads from it (`unknown` after 60 s without one). A user caller's fetch is not.
- Log lines never hold a query string (a filter on `uvicorn.access` and `wandbild.access`).

## GET /api/v1/displays/{id}/screen

200 `text/html`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`. The web screen's page: a static shell that holds no token and no display id and needs no login. Its script reads the display token from its own address, the fragment (`#token=…` or `#…`) or, for a device that cannot set one, `?token=`, takes the id from the path, and fetches `/api/v1/displays/{id}/picture` every 30 s with `Authorization: Bearer` and `If-None-Match`, so an unchanged picture costs a 304. It shows the picture full screen on black, and one line of text when the token is not valid, there is no picture yet, or the connection fails. The fragment is never sent to a server; a `?token=` is, but is kept out of the log.

## Render: GET and POST /api/v1/displays/{id}/render

A picture of what a display shows, for the editor to look at; stored nowhere (no row, no file, no vault pick). Query `at` (ISO date and time, default now). `GET` (admin, family) renders the screen the display's plan shows at `at`, from live data. `POST` (admin only) takes a draft plan as the body, runs the plan check first (422 with the reason, nothing rendered) and renders the screen the draft would show on that display. 200 `image/jpeg`, `Cache-Control: no-store`, at the display's resolution. 404 for an unknown or retired display; 409 when the display has no plan or the plan shows art mode or off at `at` (no screen of ours); 413 for a draft over 256 KiB (by its declared length); 422 for an unreadable `at`; 503 when the screen cannot be rendered or another render has run for 15 seconds, without the reason. A display's own token is 403, no token 401. One render runs at a time in the process; a render waits up to 15 seconds for the one before it.

## Plans: GET and PUT /api/v1/plans/{name}, POST /api/v1/displays/{id}/plan/own

- `GET /api/v1/plans/{name}` (admin, family): the stored plan as the playlist file reads it (`slots`, `screens`, `playlist`, `note`); 404 for an unknown name. `Cache-Control: no-store`.
- `PUT /api/v1/plans/{name}` (admin) with the plan as the body: creates or replaces it and answers with it. The plan is checked as a stored plan always is (every slot of every day type resolves to a screen, each template loads, an `html` page is a file under `design/`); a body the check refuses is 422 with the reason and nothing is stored. The `word` of a screen with a template must be a tag of the house (#385): a plan that names a tag that is gone (renamed, merged or removed) is 422 with the screen named (a write by `PUT` only: "Start its own plan" and "Make an own copy" copy a plan as it is). A display that uses the plan shows the new one at its next check. A name is 1 to 80 characters with no slash, no control character and no space at either end (422).
- `POST /api/v1/displays/{id}/plan/own` (admin), body optional `{"from": "<plan name>"}` (any other key is 422): copies the plan the display shows to `"<display name> plan"` and makes the display use the copy, so changing it leaves the other displays alone. A display with no plan starts from `from` instead (422 when it is not a plan); with no `from` it copies the starter plan the seed ships, whether or not another plan exists. A display with a plan ignores `from`. 201 with the display for a new copy; a repeat finds the display already on its copy and answers 200 with the same display and changes nothing. 409 for a retired display, a display name that cannot be a plan name (a slash, over 75 characters), or when another plan already has that name (nothing is overwritten; no route deletes or renames a plan, so rename the display); 404 for an unknown display. A screen's `kind` is `screen`, `art-mode` or `off`: any other is 422 on a `PUT` and in the seed.
- Family gets 403 on both writes.

## GET and PUT /api/v1/daytypes/rules

- `GET` (admin, family): `{calendars: [...], rules: [...], saved}`. The calendars and rules of the whole house, with the defaults filled in for a key that was never saved; `saved` is true once a `PUT` stored them. `Cache-Control: no-store`.
- `PUT` (admin) with `{calendars?, rules?}` (at least one; any other key is 422): replaces them and answers like `GET`. A calendar is `{name, kind: "ha", entity: "calendar.<id>"}`, or `{name, kind: "ical"|"caldav", url_env, ...}` where `url_env`, `user_env` and `password_env` name environment variables starting `WANDBILD_CAL_`. A raw URL, a password or any other key is 422, and so is a rule the resolver cannot read; the message names the calendar or the rule. An empty list is 422 (leave the key out for the stored value or the defaults). A key left out stays as stored, or the defaults when nothing was saved, and the whole is checked together: the rules may name only calendars that exist after the change, so a new calendar name needs the rules in the same `PUT`. Family gets 403.

## Art settings (#23)

How a picture hangs on the TV. `GET /api/v1/art-settings` (Admin and Family) answers `{settings, own: false}`: `settings` holds `wall` (`slot`, `white`, `warm-grey`; since 2026-12-15 also `plaster`, `brick`, `wood-panel`), `frame` (`solid`; since 2026-12-15 also `wood`, `carved-walnut`, `carved-black`, `carved-gilt`), `frame_colour` (`mat` or `#rrggbb`), `shadow_box` (true or false), `art_full` (`approved` or `white-wall`) and `label` (`artworks`, `drawings`, `photos`, `posters`, each true or false); the defaults hold while none are saved. `PUT /api/v1/art-settings` (Admin) lays the fields sent over what holds (`label` switches one kind at a time) and keeps the whole object. `GET` and `PUT /api/v1/displays/{id}/art-settings` do the same for one display: `own` is true when the display has its own, and a `PUT` with the body `null` gives it the house's again. 422 for an unknown field or a value that is not allowed (`carved` alone needs a finish); 404 for a display that is not there; 503 when the stored settings cannot be read (a `PUT` replaces a stored object that cannot be read; a `PUT` with a bad body is 422 whatever the display or the stored row). The pages the TV shows apply them (#297): a template screen takes the settings of its display, else the house's. `wall` paints the whole screen (`slot` keeps the template's own wall); a texture wall paints the art area of a framed screen only, `art_full` `white-wall` hangs the Art 100 % screen framed on the white wall, `frame_colour` replaces the mat colour (a card with its own framing keeps its own mat, #346), `shadow_box` false leaves the picture flat, and a `label` switch off hides the paper sign under that kind of picture (a card with no kind counts as an artwork). With the defaults a page is written as before.

## Art selection: rules and pins (#22)

`GET /api/v1/selection/rules?display=` (Admin and Family) answers `{rules, never, own}`. A rule is `{id, name, on, order, when: {from, to, day_type, slot, season, weather, birthday, entry}, words, never}`: the first rule that is on and whose conditions all hold picks `words` (tags) and hides `never` (tags or card ids); `when` holds only the conditions the rule cares about. `from` and `to` are dates `YYYY-MM-DD` or, every year, `MM-DD` (`from` after `to` wraps over New Year); `day_type` is one of the house's day types, `slot` goes with its `day_type`, `season` is `spring`, `summer`, `autumn` or `winter`; `weather` (#290) is one of `snow`, `rain`, `storm`, `hail`, `fog`, `wind`, `sun`, `clouds` and holds only today, when the hallway weather data names that weather (any other day, or no weather data: it does not hold); `birthday` (#290) is `true` and holds on a day a person of the People list has their birthday (a 29 February birthday counts on 28 February in a year without one). `entry` (#455) is a calendar entry's title (1 to 100 characters; case and repeated spaces do not count) and holds on a day the stored calendar data has an entry of that title; the calendars plug-in keeps, besides what the day-type rules read, only the titles that rules and exceptions name (the list is derived from them, never typed): a title no rule names is never stored and never read, and a rule that names a new title is read at the next calendar read (the plug-in's plan marker changes, so the next request starts one). `weather: false` or `birthday: false` is 422, and the 7-day check never matches a weather rule (it reads no weather). An exception (`never`) has the same shape with `never` and no `words` key (sending one is 422). With `?display=` the answer is that display's own when it has them (`own: true`), else the house's. 404 for a display that is not there.

`PUT /api/v1/selection/rules?display=` (Admin) replaces both lists, `{rules, never}`; the order of the list is the order that holds (`order` is set from it) and a missing `id` is made. `{"shared": true}` with `?display=` gives the display the house's rules again. 422, and nothing stored, for an unknown tag in `words` or `never`, a card in `never` that is not in the vault, a bad date, day type or season, a slot without its day type, a rule with nothing to show or hide, an exception with `words`, a twice used `id`, an unknown field, or more than 200 in a list. Family gets 403.

`GET /api/v1/selection/matches?words=a&words=b&never=c` (Admin and Family, #291; up to 200 of each) answers `{pictures}`: how many pictures a rule with those `words` (any of them, as a main tag; none: every picture) and those `never` tags or card ids would pick from, Family friendly and whole-screen pictures only. 503 when the vault cannot be read. With `display=` only the kinds that display may show count (#415).

`GET /api/v1/selection/check?days=7&display=&start=` (Admin and Family, #289) answers `{days: [{date, slot, day_type, rule, word, later, pictures, pinned, none_left}]}` for `days` (1 to 14) from `start` (default today, Europe/Vienna), for the plan of `display` (default the first display's). `slot` is the art slot that is on longest that day, a slot whose screen has a template (the TV's own Art Mode picks no Wandbild picture: a day with only that has `slot` null); `rule` is `{id, name}` of the first rule that matches, `null` when none does; `word` is the screen's own word when no rule matched, the matching rule has no words, or none of its words has a picture left (the renderer then tries the screen's own word, and `pictures` counts that); `later` names the rules that also match but come after; `pictures` is how many pictures fit; `pinned` is a pinned card id or null; `none_left` is null or `{reason, words}` with `reason` one of `no_picture`, `not_family_friendly`, `not_a_poster`, `never_show`, `kind_limit` (the display's kinds leave nothing, #415). `pictures` counts pictures by their data (retired, Family friendly, place, tag, never-show), not by whether their file is readable; `sample` is true when the answer comes from the sample plan because none is stored. Without `?display=` the plan and the own rules of the first display are used. 404 for a display that is not there, 422 for a `start` more than a year away. The renderer applies the same decision when it composes a template screen: a pin for the day (or its slot) first, else the matching rule's words in turn, else the screen's own word, with the never-show tags held back each time.

`GET /api/v1/pins` (Admin and Family) answers `{pins: [{id, card_id, from, to, slot}]}` by date. `POST /api/v1/pins` (Admin) takes `{card_id, from, to?, slot?}` and answers 201 with the pin: a picture for a day, a date range (both ends included, `to` defaults to `from`) or one slot (`slot` null is all day) that goes in front of every rule. 422 for a card that is not in the vault or is retired, a bad date, or more than 200 pins. `DELETE /api/v1/pins/{id}` (Admin) removes one, 404 when there is none. Pins are the house's, for every display; a pin whose picture was retired is not listed. A tag renamed or merged is renamed in the rules and exceptions that name it, and a tag that a rule names is not removed (409, `rules` in the counts): merge it into another.

`POST /api/v1/pictures/{card_id}/pin` (Admin, #21) pins that picture: the body is optional `{from?, to?, slot?}` as `POST /api/v1/pins` takes it (`from` defaults to today in Europe/Vienna, `to` to `from`); 201 with the pin. A pin for the same picture, days and slot that is already stored is answered as it is with 200 and no second one is made (#465: a retry after a lost answer is safe); other days or another slot make a new pin. A `card_id` in the body is 422. 404 for a card that is not there or is retired, 422 for a bad date or more than 200 pins.

`GET /api/v1/pictures/{card_id}/next?days=14&display=&start=` (Admin and Family) answers `{next, display, sample, pins}` (`display` is `{id, name}` of the display whose plan it asked, null when there is none): `next` is `{date, slot, rule, pinned}` for the first of the coming `days` (1 to 31) from `start` (default today, within a year of today, else 422) on which the picture is pinned or is among the pictures a slot's rule leaves (every art slot of a day is asked), for the plan of `display` (default the first display's), else `null`. `rule` is `{id, name}` of the rule whose own words hold the picture, `null` for a pin or when the screen's own word holds. Which of several fitting pictures is drawn is not decided: `next` is the first day it is a candidate. `pins` lists this picture's pins that have not ended. Writes nothing. 404 for a card that is not there or is retired, or a display that is not there.

## POST /api/v1/calendars/test

Admin only (Family gets 403). Body `{name}`: a calendar of the house, as in `GET /api/v1/daytypes/rules`; any other key, a link included, is 422, and a name the house does not have is 404. It reads that calendar once, now, with the limits of every read (30 s, 5 MB, 20,000 entries, https only, no redirect), and answers `{at, ok, entries, from, to, error}`: `entries` counts the entries in the read window (from yesterday, 65 days) before any rule filter, `from` and `to` are the first and last entry's start date, both null at 0 entries, and no title is ever in the answer. A failed read is 200 with `ok: false` and `error` one of `NotSet`, `NotHttps`, `Offline`, `NotAllowed`, `RateLimited`, `ServerError`, `HTTPFailed`, `BadAnswer`. It writes nothing: no plug-in row, no retry timer, no setting. 429 while another test read is running (one at a time). 503 when the house's rules cannot be read. The worst case is about 60 s.

## GET /api/v1/daytypes

Query: `days` (1 to 62, default 14), `at` (default now; it sets only the first day shown). Changes no data of its own, apart from the caller's last-used time; like `/preview` it may start a new read of the calendars, decided by the real clock, which stores them after the answer, and it never waits for it (#11). Answer:

```json
{"at": "2026-12-08T07:00:00+01:00",
 "days": [{"date": "2026-12-08", "children": {"Mia": "public-holiday", "Jonas": "public-holiday"},
           "house": "Public holiday", "source": "calendar"}],
 "calendars": [{"name": "familie", "kind": "ha", "ready": true, "fetched_at": "2026-12-07T05:00:00+01:00",
                "error": "OSError", "failing": true}]}
```

A child's type is one of `school`, `weekend`, `public-holiday`, `school-holidays`, `day-off`. `house` is the TV's: `School day` when one child has school, else the first of `Public holiday`, `School holidays`, `Day off` that any child has, else `Free day`. `source` is `rules` for a day the stored calendars do not cover (the rules alone). Per calendar: `ready` (its env is set), its own `fetched_at`, the kind of its last `error` and whether it is `failing` (it keeps its last good events).

## GET /api/v1/me

Returns the caller behind the token: `{"name", "role", "person_id"}`. 401 for a missing, unknown or revoked token; 403 for a display token.

## Compatibility policy

Under `/api/v1` a change only adds: a new route, a new optional field, a new allowed value. A rename, a removal or a stricter rule needs `/api/v2` or, before the first public release, a dated addendum in this file and a line in `CHANGELOG.md`. Unknown newer database schemas refuse startup.

## Dated addenda

### 2026-12-16 (settings of a shipped art plug-in, #29 slice 29-3b)
`PUT /api/v1/plugins/{id}/settings` (Admin) saves the settings of a plug-in that ships with Wandbild and has role `art` (Family photos, `immich`): any of `url` (an http or https address), `albums` (album ids separated by commas, cleaned and stored once each) and `tag_ai` (a boolean). An empty string clears a setting. Every field is checked before anything is written; a bad one writes nothing (422). The answer is the plug-in's detail. A secret setting such as `api_key` is refused (422): the key is saved only through `PUT /api/v1/secrets/IMMICH_API_KEY`. 404 for an unknown plug-in, 409 for a plug-in of the runner. No setting value is logged.
`GET /api/v1/plugins/{id}` for such a plug-in has, for an Admin only, `settings`: `{url, albums: [id], tag_ai: bool, api_key: {set: bool}}`; the key value is never sent.

### 2026-12-16 (Family photos: the Immich plug-in, #29 slice 29-3a)
A standard plug-in `immich` (name "Family photos", role `art`) imports photos from the family's Immich server as cards of kind Photo, only when an Admin presses the import; nothing runs on its own. Settings: the Immich address (`http` or `https`, a private address is allowed as for the Home Assistant connection), the API key (secret, stored as `IMMICH_API_KEY`), the album ids and "Tag photos with AI" (`tag_ai`, off by default).
- `GET /api/v1/plugins` lists it (and every entry has the additive field `role`: `"art"` or null); `POST /api/v1/plugins/immich/test` asks Immich for its albums with the stored settings, saves nothing and answers `values: {albums: <count>}`.
- A card of kind `photo` may have an empty `words` list (every other kind still needs a word). A photo the owner retired is not offered or imported again (its Immich id stays known).
- `GET /api/v1/immich/albums` (Admin): `{albums: [{id, name, count, chosen, new}]}`; `new` (photos the vault does not hold, by Immich id) is null for an album that is not chosen. 422 while the address or key is not set, 502 `Immich does not answer.` for any failure (never the address or key).
- `POST /api/v1/immich/import` (Admin, no body): downloads the new photos of the chosen albums (at most 100 per press, `capped` and `cap` in the answer) and queues one import (source `immich`). Each card is private with the file name as title. With `tag_ai` off the cards are `family: ok`, `review: done` and have no tags, and no AI connection is needed or used; with it on they are `family: ask`, `review: needs` and the normal AI tagging runs. 200 `{added: 0, skipped: "none new"}` when nothing is new.

### 2026-12-16 (a card without framing starts at the house mat in the Picture form, #431)
The Picture page showed "Mat width 0" for a card without `framing`, but the TV hangs such a card in the house mat (about 3 %), so a mat of 0 could not be set: choosing 0 changed nothing and nothing was saved. The form now starts a card without `framing` at 3 %; moving it to 0 saves `framing.mat` 0, which has no mat, frame or sign on the TV (as since #435). No route, field or server rule changes.

### 2026-12-15 (the birthday block reads People first, #29)
The TV's `birthday` block takes its data from the `birthdays` plug-in (People list) when that has data of the day shown (both keys, read that day, not too old), also when nobody has a birthday ("keiner"); otherwise it reads the hallway data as before. No route or answer changes.

### 2026-12-15 (test fetch for standard plug-ins, #29)
Add-only. `POST /api/v1/plugins/{id}/test` (admin) now also serves the plug-ins that come with Wandbild, with their stored settings: one fetch, answered `{ok, error, values, fetched_at: null}` as for a config plug-in (a failed fetch is `ok: false`, the plug-in's secrets cut out of the error); the test itself saves nothing. It takes no body and no `save` (422). 409 for the `vault` plug-in, whose fetch imports cards; an art source, a code plug-in and an unknown id are as before (409, 409, 404). One fetch of a plug-in runs at a time, the runner\'s too: a test while one runs answers `ok: false`. The secrets cut from an error include those a plan names (the calendars\' link, user and password). The plug-in makes its own outbound requests, so a test of `calendars` can take as long as its read.

### 2026-12-15 (birthdays plug-in, #29)
Add-only. A standard plug-in `birthdays` joins `calendars`, `hallway` and `vault` in `GET /api/v1/plugins`: no settings, no host, read every hour. Its data is `{birthday, birthday_tomorrow}`, the names (People list order, joined with ", ") of the people born on today's and tomorrow's month and day, an empty text for none; a 29 February birthday counts on 28 February in a year without one. It reads the People list only and asks no source. A template or plan can show it through a plain block of that plug-in; the hallway data's birthday block is unchanged.

### 2026-12-15 (designs in the admin app, #27 slice 7)

Add-only. `GET /api/v1/plugins/{id}/designs` lists each design with `changed` (an earlier version was approved and the file is another now; with `approved: false` the design is *waiting* when `changed` is false and *changed since approval* when true). The preview answer has `plain`: the lines of the plain block for the sample data, which is what the TV shows instead of a design (also for a refused design), and `reason`: `file` when the check refuses the file, `sample` when the plug-in's sample data cannot fill it (the design may be approved all the same), else null. `changed` is false for a missing or unreadable file. The admin app's Plug-ins page shows, per design of a plug-in, the preview pictures per size, the plain text, the state and, for an Admin, "Approve this version", which sends the `sha256` of the previewed file.

### 2026-12-15 (design preview, #27)

Add-only. `GET /api/v1/plugins/{id}/designs/{design}/preview` (Admin) answers `{design, sha256, refused, previews}`: the design file is read once and checked on every call; `sha256` is that of the bytes previewed; `previews` has one `{size, image}` per size the design fits (`cell`, `wide`, `full`: its `needs` and larger), `image` a `data:image/jpeg;base64,` URL rendered from the plug-in's sample data (nothing is stored; only the picture leaves the server, never the file). A file the check refuses, or sample data without a key the design names, answers 200 with the reason in `refused` and no picture. 404 for an unknown plug-in or design, 409 for a missing, unreadable or oversized file, 503 when the picture cannot be made. `POST .../approve` takes an optional body `{"sha256": "<64 hex>"}`: when given, it approves only if the file still has that hash (409 otherwise); without a body it approves the file as it is, as before.

### 2026-12-15 (a plug-in's area on a screen, #27)

Add-only. A template `{"area": "<plug-in>", "design": "<design id>", "wall": ...}` (`design` and `wall` optional) can now be saved (`POST/PUT /api/v1/templates`), named by a plan's screen, held with `inline`, and shown: the area fills the screen, and a screen or hold of such a template has no art `word` and no `blocks`. `design` is only valid beside `area`. The screen shows the plug-in's design when its file is the one an Admin approved (hash), it fits the area (an area is `full`) and it passes the server's check (`wandbild/designcheck.py`: a closed list of tags, `class` from a named list, text and `{{ key }}` placeholders, escaped); the design sits in a clipping box and nothing of the file reaches the page unchecked. In every other case, and when the data lacks a key the design names, the plug-in's data shows as the plain block. A design is shown only for current data (old or too old data shows the plain block with its "Stand" line). A screen or hold of an area template that carries a `word` is refused. A saved area template that a plan uses cannot be deleted (409): the plan changes its screen first. `GET /api/v1/templates` still lists only art templates, and the art selection ignores area screens.

### 2026-12-15 (plug-in designs, #27)

Add-only. A plug-in's `plugin.json` may carry `designs: [{id, name, needs, file}]`: `id` is lower-case letters and digits (no underscore, so the approval's name reads one way), `needs` is `cell`, `wide` or `full` (the room the design takes; it fits an area of that size word or a larger one) and `file` lies inside the plug-in's folder. `GET /api/v1/plugins/{id}/designs` (admin, family) answers `{designs: [{id, name, needs, approved, used_in}]}`: `approved` is true while the file is the one an Admin approved (a changed file is not approved again), `used_in` lists `{id, name}` of the templates that place the design (an area of this plug-in with this `design`). A plug-in without designs, a config plug-in too, lists none; 404 for an unknown plug-in. `POST /api/v1/plugins/{id}/designs/{design}/approve` (admin) saves the file's sha256 as the setting `DESIGN_OK_<plug-in>_<design>` and answers the design as the list has it; 404 for an unknown plug-in or design, 409 when the file is missing. It is not undone through the API. Until a design is approved its data shows as plain text.

### 2026-12-15 (carved frames, #24)

Add-only. `frame` accepts `carved-walnut`, `carved-black` and `carved-gilt`; before, they were refused with 422 (and `carved` alone still is). A carved frame is a 72 px moulding drawn from its file, no bevel and no mat inside it; the picture's box shrinks by twice the 38 px it gains over the solid frame. Reverting the code is safe for the screens: the TV page falls back to the defaults for a stored value the code does not know (the settings routes then answer 503 until it is saved again).

### 2026-12-15 (walls and the wood frame, #24)

Add-only. `wall` accepts `plaster`, `brick` and `wood-panel` and `frame` accepts `wood`; before, they were refused with 422. A texture wall paints the art area of a framed screen (the data column stays white); `wood` is a 44 px moulding in place of the mat border, with no bevel and no mat inside it, and the picture's box shrinks by twice the 10 px it gains over the solid frame. `carved` is still refused. Reverting the code is safe: a stored value the code does not know falls back to the defaults.

### 2026-12-15 (config plug-ins, #25)

Add-only. `GET /api/v1/plugins` (admin, family) lists every data plug-in, not art sources: `{plugins: [{id, name, kind, interval, old_after, on_demand, idle, configured, fetched_at, old, busy_since, last_error, failing}]}`. `kind` is `standard` (ships with Wandbild), `code` (another plug-in folder) or `config` (made in the app); `interval` and `old_after` are seconds, `interval` is null while the plug-in is on demand (fetched only while a template or plan uses it). `GET /api/v1/plugins/{id}` is the same entry; a config plug-in also has `url`, `secret` (a name, never a value), `header` and `fields: [{path, key}]`.

`POST /api/v1/plugins` (admin) adds a config plug-in with `{name, url, secret?, header?, interval?, old_after?, fields}`: `url` is https with no user and no private or loopback address, `secret` a `PLUGIN_` name, `interval` and `old_after` seconds (at least 60, at most 30 days), `fields` 1 to 20 entries of a dotted `path` (`daily.0.max`) and a `key`. The id is the slug of the name. 201 with the entry; 409 when a plug-in holds the id; 422 names the field that fails. `PUT /api/v1/plugins/{id}` replaces the definition (the id stays, what it fetched is forgotten); `DELETE` removes it and its data (also a stored row the runner skipped, whose body no longer passes). Both are 404 for an unknown id and 409 for a plug-in folder; `DELETE` is also 409 while a plan uses the plug-in (a template area or a block with its `plugin`), the detail naming each place as `plan <name>, screen <screen>`. A config plug-in's detail has `used_in`, the same places as a list.

A screen's `blocks` may hold `{"block": "plain", "plugin": "<id>"}` (a plug-in id: lower-case letters, digits and hyphens): the plug-in's values as `key: value` lines under its name, up to 7 lines (more end in `und N weitere`), `Stand HH:MM` once the data is old, and `Keine aktuellen Daten` once it is older than three times the plug-in's `old_after`. A plug-in with no data shows `Keine Daten`. Only the screen's checks know the block; whether the plug-in exists is judged at render.

`POST /api/v1/plugins/{id}/test` (admin) fetches once and answers `{ok, error, values, fetched_at}`; a failed fetch is `ok: false` with the error, the secret cut out, not an HTTP error. With a JSON body (a definition, id free) it tests that unsaved definition; with none it tests the stored one. `?save=true` (Fetch now, no body) saves the values as a normal fetch does. It makes an outbound request.

### 2026-12-14 (topics and tags, #267)
Add-only. `GET /api/v1/topics` (any signed-in caller): `{"topics": [{id, name, colour, position, tags: [{id, name, pictures, few}]}]}` in the topics' order; `colour` is a design token `tag-1` to `tag-8`. Admin only: `POST /api/v1/topics` `{name, colour?}` (201; no colour takes the next token), `PUT /api/v1/topics/{id}` `{name?, colour?}`, `DELETE /api/v1/topics/{id}` (409 with `detail.tags` while it holds tags), `POST /api/v1/tags` `{name, topic_id}` (201), `PUT /api/v1/tags/{id}` `{name?, topic_id?}`, `POST /api/v1/tags/{id}/merge` `{into}` (the tag's id to keep) and `DELETE /api/v1/tags/{id}?confirm=`. A tag name is a vault word (1 to 30 lower-case letters and hyphens, starting with a letter) and unique; a topic name is unique without regard to case; both answer 422 when taken, 404 for an id that is not there. A rename or merge rewrites, in one step, `words` and `also` of every card (retired ones too; each rewritten card gets `edited_at`, so the folder import leaves it alone), the `word` of every plan screen and the `word` of a display's hold; a merge drops a word the card then has twice, a rename leaves the lists as they are; a card whose `words` or `also` is not a list is left alone. A null in a PUT body is no change. Removing a tag that is in use answers `{"removed": false, "pictures", "plans", "holds"}` first: the counts to show; with `confirm=true` it leaves every card. It is refused with 409 (`detail` is `{message, pictures, plans}`) while a plan or a hold that is still running on a live display uses it for art, or when a card would be left with no tag: merge it into another tag. Saved templates hold no words and need no rewrite. The list route of the counts alone stays `GET /api/v1/tags/counts` (#270).

### 2026-12-14 (pictures and tag counts, #270)
Add-only. `GET /api/v1/pictures?tag=&kind=&review=` (any signed-in caller): `{"pictures": [{card_id, title, words, also, kind, family, places, artist, private, origin, framing, focus, w, h}]}`, the vault's cards that are not retired, by card id; `tag` matches `words` or `also`, `kind` is `poster`, `artwork`, `drawing` or `photo` (422 otherwise), `review=true` keeps those marked Check first (`family` ask). `GET /api/v1/tags/counts` (any signed-in caller): `{"tags": [{tag, topic, count, few}]}`, every tag in its topic's order, `count` the pictures that are not retired with the tag, `few` true under 5. `PATCH /api/v1/pictures` (Admin only): `{ids: [card_id], add_tags?, remove_tags?, kind?, family?}`; `kind` null clears it, `family` is `ok`, `ask` or `no`. All or nothing: 404 for a card that is not in the vault or is retired, 422 for a tag that is not in the word list, a value that is not allowed, a tag both added and removed or a change that leaves a card with no tag, more than 500 ids or 200 tags, a card whose stored JSON is damaged, 409 while the vault is busy or a card changed meanwhile (a full disk or a read-only store is 503). An empty `tag` or `kind` in the list is no filter; a null `add_tags`, `remove_tags` or `family` is not a change. Answer `{"changed": [card_id]}`: a picture the change would not alter is left as it is and not listed. A card changed here is the app's from then on: the folder import leaves it alone. A card id is text (the `pictures` of a TV upload are another thing).

Add-only (#424). Each picture in `GET /api/v1/pictures` and `GET /api/v1/review` also carries `framing` (the card's framing object, or null), `focus` (`[x, y]`, or null) and `w`, `h` (the picture's size in pixels, or null), so the Vault can draw each card as it hangs on the wall without a call per card.

### 2026-12-15 (re-tag, #472)

Add-only, admin. `GET /api/v1/retag/preview?tags=a,b`: what a re-tag would do before it starts: `{tags, new, since, pictures, estimate_eur, cap_eur, spent_eur, provider, model, leaves_house, mode, running}`. Without `tags` the question is the tags added since the last finished re-tag (`new`; none before the first run, then the owner picks); 422 for a tag that is not in the tag list. `POST /api/v1/retag` with `{tags?: [name], card_ids?: [id]}` (defaults: the new tags, every picture in the vault) answers 202 with the import (`source: retag`, one item per picture, `card_id` set): 409 while another re-tag is queued, running or paused; 422 for no tag, an unknown tag or a picture that is not in the vault. It pauses and resumes like an import (`cap`, `key`, `provider`, `not_set`, `no_price`, and the new reason `stopped`). `POST /api/v1/imports/{id}/stop` pauses a queued or running re-tag with `stopped` (409 for anything else, also when it finished or paused just before, 404 for an unknown id). An empty `tags=` in the preview is no `tags`; a tag name is at most 30 characters and a picture id at most 200; `POST /api/v1/imports/{id}/resume` goes on. A re-tag adds tags to `words`; the setting `RETAG_MODE` (`add`, the default, or `replace`) says whether the AI's earlier tags, and only those, may be taken off; the owner's tags never are. Re-tag runs are not in `GET /api/v1/imports`.

### 2026-12-15 (re-tag client, #472)

Add-only. `GET /api/v1/retag/preview` also returns `since_at`, the time the last finished re-tag ended (null before the first). `GET /api/v1/imports/{id}` and the 202 of `POST /api/v1/retag` carry `retag: {tags, mode, added}` for a re-tag: the tags it asked about, the mode and, per tag, how many pictures got it so far. `GET /api/v1/connections/ai` returns `retag_mode` (`add` or `replace`) and `PUT /api/v1/connections/ai/limits` takes it (`null` clears it back to `add`).

### 2026-12-14 (resume, cap and prices, #373)

Add-only, admin. `POST /api/v1/imports/{id}/resume`: 202 with the import, now `queued`, when it was `paused`; 409 when it is queued, running, done, failed or still being put in; 404 for an unknown id. The worker re-checks the cause before it calls the provider, so one that still holds (key refused, over the cap, no price) pauses it again with the same reason; the pictures already done stay done. An import the cap paused in an earlier month (house time) is queued by the app itself, checked every 15 minutes; every other pause waits for this call, because tagging can cost money. `GET /api/v1/connections/ai` adds `limits`: `{cap_eur, price_in_eur, price_out_eur}` (the cap in force, 5 by default; a price is null while unset). `PUT /api/v1/connections/ai/limits` sets any of them: `cap_eur` 0 to 10000, the prices in EUR per million tokens 0 to 100000 (what a provider that reports no cost is billed at); only the names sent change, `null` clears one (the cap goes back to 5); 422 for a value out of range or an unknown name; the answer is the connection's status.

### 2026-12-14 (import routes, #282)

Add-only, admin. `POST /api/v1/imports?name=<file name>`: the body is one picture (JPEG, PNG, WebP, HEIC when the server can read it) or one zip, at most 200 MB (413), the kind read from the content whatever the `Content-Type`; an empty body or a refused zip is 422 and leaves no import. 202 with the import: `{id, source, state, pause_reason, created_at, updated_at, counts, items}`. A picture that cannot be read is an item with an `error`, not a refused upload. `GET /api/v1/imports/{id}` returns the same object (404 for an unknown id). `state` is `queued`, `running`, `paused` (`pause_reason`: `key`, `cap`, `provider`, `not_set`, `no_price`), `done` or `failed`; `counts` has `waiting`, `working`, `done`, `skipped`, `failed`; an item has `id`, `name`, `state`, `error`, `card_id`. The work runs in one background thread, also after the app is closed, and a restart goes on with a queued or interrupted import. One upload is read at a time (the others wait). An upload cut off while it was put in is forgotten at the next start. `GET /api/v1/connections/ai?pictures=N` (#285) adds `estimate_eur`, N times the price of one picture (`null` when there is no price: no connection, or on-device; N is 0 to 100000, else 422), the expected cost before an import starts; the same answer holds `spent` (this month) and `limits.cap_eur`. `POST /api/v1/imports?kind=` (#377, optional: `poster`, `artwork`, `drawing` or `photo`, else 422) sets that kind on every card of the import, and it wins over the tagger's proposal; without it the tagger proposes. The import object (also `GET /api/v1/imports/{id}`) has `with_mat` (cards made with a mat colour) and `to_review` (cards waiting in Art review; a retired card is not counted). A card of kind `drawing`, chosen or proposed, always goes to Art review, which asks who drew it. `GET /api/v1/imports` (#283) lists the last 20, newest first, as `{imports: [{id, source, state, pause_reason, created_at, updated_at, counts, total}]}` (an import still being put in is left out; the items are on `GET /api/v1/imports/{id}`). `POST /api/v1/imports/{id}/resume` takes a paused one up again.

Add-only, admin (#300). `GET /api/v1/art-search?source=<name>&q=<text>` searches an art source (a plug-in with role `art`; `commons` is Wikimedia Commons, which takes public domain, CC0 and the Creative Commons licences BY, BY-SA and BY-NC of any version, never ND or NC-SA; a picture under a NC licence is for non-commercial use only): `{source, q, results}`, each result `{id, title, author, credit, licence: {code, name, url}, source: {site, id, url}, width, height, thumb, vault}`; `vault` is the id of the card that already holds the picture (matched by `source.site` and `source.id`; a retired card does not count) or null. `q` is a search text, a `Category:` or a `File:` title. 422 for an unknown source or an empty or missing `q`; 429 when the source asks us to wait (the detail says so); 502 when it cannot be reached. `POST /api/v1/art-search/import` with `{source, id}` downloads the picture and queues a normal import for it: 202 with the import (`source` is the art source's name; poll `GET /api/v1/imports/{id}`; the tagging, the monthly cap, pause and resume work as for an upload), and the card keeps the title, author, source, licence and credit the source gave and is `family: ask` until reviewed. A picture the vault already holds from this source is 200 `{card_id, added: false, skipped: "duplicate"}` with no download; the same bytes under another id end as a skipped item. 422 with the source's sentence for a licence or author Wandbild does not take, or an id the source does not know; 429 and 502 as for the search. The app calls a source only when one of these is called, never at start-up or in the background. Privacy: the Art import page shows each result's `thumb` straight from the source's host in the admin's browser (no referrer, loaded only after a search), so the source sees that browser's address; the server sends no picture bytes until an import.

### 2026-12-14 (main tags, #365)

Add-only. `GET /api/v1/tags/counts` rows and the tags of `GET /api/v1/topics` carry `main`: the number of live pictures that carry the tag in `words` (a main tag, the kind a rule picks by). `count` and `pictures` still count `words` and `also` together; `few` keeps its meaning (under 5 of those). The admin app marks a tag Few by `main`. The card fields do not change: the app calls `words` "Main tags" and `also` "Other tags".

### 2026-12-14 (a held vault picture names its card, #361)

Add-only. `GET /api/v1/displays/{id}/now`: while a vault picture is held (`POST /show` with `card`), `hold` also carries `card`, `{"title": string | null}` (the card's title, `null` when it has none or the card is gone). `hold.kind` stays `picture`, so a client that does not know `card` reads it as before. An uploaded picture and a plan or inline screen have no `card`.

### 2026-12-14 (thumbnails of WebP pictures, #357)

Add-only. `GET /api/v1/pictures/{card_id}/thumb` also reads a WebP original (a still one; an animated WebP stays a 404). The answer is the same JPEG. Uploads to a display (`POST /displays/{id}/show` with a body) still take only JPEG and PNG.
### 2026-12-14 (Show it now with a card, #353)

Add-only. `POST /api/v1/displays/{id}/show` also accepts `card` (a card id), exclusive with `screen` and `inline`: none or two of the three is 422. The display shows that card in the art area of the template of the slot now on (the art-only template when the slot's screen has none), framed as the card says (#346), held as for `screen` (`hold` minutes, `"tonight"`, else until the slot ends). 404 for a card that is not in the vault or is retired, 409 and 503 as before. A card marked private, Check first or No is shown like any other: a person chose it. A held card is not counted as shown. A card whose file cannot be read when the page is drawn drops the hold, as any hold that cannot be drawn does. `GET /displays/{id}/now` reports a held card as `hold.kind` `picture`.

### 2026-12-14 (shown and file_shared on one picture, #278)
Add-only. `GET /api/v1/pictures/{card_id}` also answers `shown` (`{count, last}`: the number of days the card was shown and the latest day, `0` and `null` for a card never shown) and `file_shared` (`true` when another live card names the same picture file, the test the delete uses to decide whether the file goes). The answers of `PUT` and the list do not carry them. A picture that comes from an art source (#300) has an object `source` (`{site, id, url}`) with `licence`, `author` credit and `credit`; `PUT` with `source` on such a card is 422 (the provenance is not retyped), and the Picture page shows no editable Source field for it. A card whose `source` is text is unchanged.

### 2026-12-14 (a picture's thumbnail, #343)
Add-only. `GET /api/v1/pictures/{card_id}/thumb` (any signed-in caller): a JPEG, long edge at most 400 px (a smaller picture is not enlarged), no EXIF, GPS or other metadata, `Cache-Control: private, max-age=3600`. The picture is read through the vault's own file check (a plain file inside `pictures/`, unchanged since the import) and made by a child process; the original is never served. 404 for a card that is not in the vault, is retired, or whose file cannot be read, is not a JPEG, PNG or WebP, or is refused by the decoder, or is bigger than 20 MB, or the server already makes three thumbnails (a later request succeeds). A client that sends the token in a header fetches it and shows it from a blob URL.

### 2026-12-14 (one picture's card, #274)
Add-only. `GET /api/v1/pictures/{card_id}` (any signed-in caller): `{"picture": {...the whole stored card, card_id, origin, edited_at}}`; 404 for a card that is not in the vault or is retired. `PUT /api/v1/pictures/{card_id}` (Admin only) sets the fields sent and leaves the others: `title` (200 characters), `artist` (120), `year` (20), `technique` (120), all printable text, no line breaks, `kind` (null clears it), `family` (`ok`, `ask`, `no`), `words` (not empty, at most 30) and `also` (at most 60; tag names of the word list), `utility` (true or false), `source` (printable text, 200 characters), `focus` (`[x, y]`, 0 to 1) and `framing`; any other key is 422, a null in a field that is not `kind` or `framing` is 422 (it is not "no change"). A card whose stored JSON is damaged answers 422 on GET and PUT. The file of a retired app picture is removed after the retirement is committed; a stop in between leaves the file behind. `framing` is `{mode, zoom, mat, mat_colour}`, all four: `mode` `fit` (the whole picture) or `fill` (crop to the screen), `zoom` 1.0 to 1.5, `mat` 0 to 0.10 of the screen height, `mat_colour` `#rrggbb`; null removes it, and a card without it keeps rendering by `trim`. The picture file is never changed. The answer is the card whole; a card changed here is the app's from then on (`edited_at`). `DELETE /api/v1/pictures/{card_id}` (Admin only) retires the card: it is no longer listed or shown, and a retirement is never undone; `{"retired", "file_removed"}`, the file removed only for a picture the app owns (origin `app`) and no other live card names. 404 for a card not there or already retired; 409 while the vault is busy or the card changed meanwhile.

### 2026-12-14 (the TV's person cards, #333)
A timetable card is drawn in the colour stored on the person of kind child whose name matches the card's name (any case): the design's token (`--wb-person-plum` to `--wb-person-stone`) when the stored `#rrggbb` is one of the eleven, else that hex. A child with no colour, or a name with no person, keeps today's look (`plan` and `plan two` by the child's number). No route changes: the children of `GET /daytypes` and `GET /preview` are still a name-to-day-type map and carry no colour; the colour is read from People when the screen is composed.

### 2026-12-14 (art review routes, #272)

Add-only. A card may carry `review` (`needs`, `done` or `refused`; a missing value reads as `done`, so folder cards need no change) and `drawn_by` (a `people.id`, integer). `GET /api/v1/review?tab=needs|done|refused` (any signed-in caller; 422 for another tab): `{"tab", "tabs": {"needs", "done", "refused"}, "pictures": [{card_id, title, words, also, kind, family, places, private, origin, review, drawn_by}]}`; `tabs` counts every card that is not retired, `pictures` are those of `tab`, by card id. `POST /api/v1/review/decisions` (Admin only): `{ids: [card_id], decision: keep|refuse|bring_back, family?, drawn_by?}`. `keep` sets `review` done and `family` ok unless `family` (`ok`, `ask` or `no`) says another; `refuse` sets `review` refused and `family` no and keeps the card; `bring_back` sets `review` needs; `family` with any decision but `keep` is 422. `drawn_by` may go with any decision: a person's id, or null to clear it; an id that is not in `people` is 422. All or nothing: 404 for a card not in the vault or retired, 409 while the vault is busy or a card changed meanwhile. A card whose stored JSON is damaged is 422. A Keep on a card with no `review` (it already reads done) changes nothing. Answer `{"changed": [card_id]}`; a card the decision would not alter is not listed. A card decided here is the app's from then on (`edited_at`).

### 2026-12-14 (#314)

`POST /api/v1/displays/{id}/plan/own` takes an optional body `{"from"}` and refuses any other key with 422, and a display with no plan no longer answers 409 but starts its own plan: from `from`, or from the starter plan when no plan exists at all (422 when another plan exists and `from` is missing). The route had no body contract before.

Changed 2026-12-14 (product): with no `from`, a display with no plan always starts from the starter plan, whether or not another plan exists; 422 stays for a `from` that is not a plan.

### 2026-12-13 (#13 slice 2)

Templates can be saved. Added: `POST /api/v1/templates`, `GET`, `PUT` and `DELETE /api/v1/templates/{id}`, and the fields `name` and `shipped` on each entry of `GET /api/v1/templates`, which also lists the saved templates after the shipped ones. A screen's `template` may be a saved id `my-<n>`.

### 2026-12-13 (#14 slice 6)

The layout model is retired, with Ulf's yes (Hard Rule 13). Removed: the layout preview route and the sheet preview route (both under `/api/v1/preview`; they answer 404 now), the `layout` field of a screen, and the layout files. A plan check refuses a screen with a `layout` (422 on `PUT /api/v1/plans/{name}` and in the seed); a screen has exactly one of `html` and `template`. The blocks and their parameters stay: a template's cell names them. No stored plan on the live instance used a layout. `GET /api/v1/displays/{id}/render` shows any screen of a plan.

### 2026-12-13 (#12 slice 2)

A screen's `kind` must be `screen`, `art-mode` or `off`. The plan check refuses any other value: 422 on `PUT /api/v1/plans/{name}` and in the seed. Before, a plan with another kind was stored and the engine rendered it as a screen of ours, which failed at the next pass. Every stored and sample plan uses these three.

### 2026-12-13 (#11 slice 4)

A plan has no weekday table: `weekdays` is neither required nor read (a stored plan that still has it is accepted). A day no calendar covers resolves by the rules alone (with the default rules, an uncovered Saturday or Sunday is a Free day and any other uncovered day is a School day for a child). In `GET /daytypes`, `source` is `calendar` or `rules` (it was `weekdays`).

### 2026-12-13 (#14 slice 3)

A screen of a stored plan may be a template: `template` (a file in `wandbild/templates/`), `blocks` (one list of at most three blocks per data column) and `word` (the art's vault word), in place of `html` or `layout`. A screen has exactly one of the three. `GET /preview` entries never carry `template`, `blocks` or `word`, as they never carry `html` or `layout`.

### 2026-12-13 (#12 slice 1)

A plan reads the five day-type words. `playlist` may have a column for each; a day type without one shows the Free day's column, so `Free day` is required. A map for the Evening names the next day's type and needs a `Free day` key; a next day with no key uses it. `slots` is still one list for every type, or an object with one list per day type, each in ascending order with `Free day` required; a type without a list uses the Free day's. A day's last slot ends at the first start of the next day's type, so Sunday's Night ends at Monday's School day start. `day_type` in `GET /preview` and in the engine's checks is now any of the five words, where it was `School day` or `Free day`.

### 2026-12-13 (#11 slice 2)

The children of `GET /daytypes` and `GET /preview` are the people of kind child in People, in the order they were added. With none, `children` is `{}` and `house` is `Free day` every day. The calendars and rules are the house's, not the plan's; a plan that still carries `calendars`, `rules` or `children` is accepted and those keys are not read.

### 2026-12-13 (#11 slice 1, [ADR 0016](adr/0016-plan-day-types-and-templates.md))

The house's day-type words are `School day`, `Public holiday`, `School holidays`, `Day off` and `Free day`. `Bank holiday` and `Holiday` are gone; `house` in `GET /daytypes` answers the new words. The plan's cells read the five words from #12 slice 1 on (see that addendum).

### 2026-12-12 (#3)

Callers, roles and `GET /api/v1/me`. Every route moved under `/api/v1`: `/tv` is `/api/v1/displays` and answers `{"displays": […]}` with each display's `reason`; `/tv/{id}/picture` is `/api/v1/displays/{id}/picture`. `/api/v1/preview/gallery` is documented. The OpenAPI file, the home-network rule and the write log came with it.

### 2026-12-10 (#11)

New read-only `GET /daytypes`. The day-type words gain `Bank holiday` and `Holiday` for the TV (replaced on 2026-12-13, see above); `/preview` keeps `School day` and `Free day` until the slot plan (#12) uses the new words.

### 2026-12-10 (layouts and sheet)

New read-only layout preview and sheet preview routes under `/preview`: a layout, or every block on one sheet, rendered from the plug-ins' data. `/preview` entries never carry a screen's `layout`. Both routes are retired, see 2026-12-13 (#14 slice 6).

### 2026-12-09 (plug-in data)

New read-only `GET /preview/plugins/{name}`: a plug-in's sample or last good data.

### 2026-12-09 (TV status)

New read-only `GET /tv` and `GET /tv/{id}/picture` for the TV status bar.

### 2026-12-09 (stored playlist)

No change to the shape. `/preview` shows the stored playlist of the first TV, and the sample only while none is stored; `sample` says which.

### 2026-12-09 (children)

Each `/preview` entry gains `children`. `day_type` comes from the calendars: a school day when at least one child has school. The endpoint may read Home Assistant and store the result.

### 2026-12-09 (items dropped)

`GET /health`: `store` is the database schema version instead of the count of rows in the example `items` table, which is gone. A database not at the newest version while the app runs answers 500.

### 2026-12-09 (tomorrow picture)

No change to the shape. In the sample, the screen `tomorrow` now has a picture: `/design/screens/09-evening/light-1920-evening.png`, the approved evening before a school day.

### 2026-12-09 (timeline entries)

`GET /preview` drops the top-level `day_type` and `playlist`; each timeline entry gains `kind` and `day_type`. TV off is the screen `off` instead of null. The sample holds both day types of the draft playlist.

### 2026-12-09 (preview)

Read-only `GET /preview` for the preview pane, serving sample data.

### 2026-10-12

Initial authenticated health endpoint and static PWA shell.
