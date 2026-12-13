# Changelog

## Unreleased

- Display edit form says "Saved" after Cancel, as in the frame, after a successful change (#233); it goes when the form is edited again. A refused save still shows the server's sentence.
- Display edit form says "Saved." beside Save after a successful change (#233); it goes when the form is edited again. A refused save still shows the server's sentence.
- Calendar test route (#11): `POST /api/v1/calendars/test` (admin) with `{name}` reads one calendar of the house once and answers `{at, ok, entries, from, to, error}`: the count and date range of its entries in the read window, or the error kind. It writes nothing and never returns a title.
- Set-up reminder on the slot plan (#10): while set-up steps are open, Plan > Slot plan shows "Set-up: n of 7 steps done", the next step and a button to Setup > Start, for Admin and Family; it reads `GET /api/v1/setup` and is hidden when that call fails or all steps are done. No new route.
- Slot plan in the admin app (#12): a table per display with a template and the information per slot and day type, a preview of the draft before saving, a shared plan and an own copy. New `GET /api/v1/templates`; each entry of `GET /api/v1/displays` gains `plan`.
- Day types screen in the admin app (#11): the calendars with their newest read, the ordered rules (edit, delete, drag or arrow keys to reorder), today with its reason and the next 14 days. A calendar is added by a secret name, never a link.

- The layout model is retired (#14): the layout preview and sheet preview routes, `python -m wandbild.compose sheet`, a screen's `layout` field and the layout files are gone; a plan with a `layout` is refused. Use a template. Dated addendum in `docs/contract.md`.

- A screen's `kind` must be `screen`, `art-mode` or `off`; the plan check refuses any other (#12). See the dated addendum in `docs/contract.md`.

- Render route: `GET /api/v1/displays/{id}/render?at=` (admin, family) and `POST` with a draft plan (admin) return a JPEG of what the display shows, stored nowhere (#14).

- Plans by name at `GET` and `PUT /api/v1/plans/{name}`, and `POST /api/v1/displays/{id}/plan/own` for a display's own copy (#12): a plan the check refuses is 422 and nothing is stored.

- `GET /api/v1/preview?display={id}` shows that display's plan (#12); without it the first display's, as before. `GET /daytypes` takes no display: its rules are house-wide.

- The house's calendars and day-type rules at `GET` and `PUT /api/v1/daytypes/rules` (#11): the admin changes them without a file edit; a calendar names a Home Assistant entity or an environment variable, and a raw URL is refused with 422.

- Plug-in gallery at `GET /preview/gallery` (#88): one card per plug-in with its sizes, hosts, reads and sample data; a plug-in that does not load is a red card, and the check fails on it.
- Plug-ins share one HTTP helper, `wandbild/plugins/http.py` (#96): bounded answers and a deadline a watchdog enforces from the TLS handshake on, retries with growing waits, Retry-After on 429, If-None-Match and 304, and error kinds (`Offline`, `NotAllowed`, `RateLimited`, `ServerError`, `HTTPFailed`). The calendars plug-in uses it: any failed request is stored as one of these kinds (a local network or certificate fault counts as `Offline`, its type name in the text), and an answer over the size limit as `TooLarge`, a `ValueError` outside the kinds. A plug-in can read another plug-in's last good data by listing it in `reads`. The template fetches through the helper.

- Plug-ins and display adapters follow one contract (ADR 0013, #79): each folder has a manifest, `plugin.json` or `display.json`, checked on load with an error that names the field, and published as a JSON schema in `docs/schema/`. `fetch(settings, now)` now gets settings by key; the module constants `INTERVAL`, `SETTINGS`, `SECRETS`, `REQUIRED` and `TIMEOUT` are gone. Settings can show only when another has a value (`show_if`); a manifest can name its author. Templates to copy are in `wandbild/plugins/_template/` and `wandbild/displays/_template/`, with the guides Add a plug-in and Add a display. The Frame adapter moved to `wandbild/displays/frame_2022/`; `python -m wandbild.tv_frame pair` still works, and no environment name on a running host changes.

- The timetable block reads the hallway push's real lesson shape: each lesson's start time, cancelled and changed lessons marked as in CO18, the kit to bring; a child without school shows "Schulfrei" under their name

- The school morning (S6): the blocks today (CO26) and picture (CO27, a vault poster in the shadow box with its museum label) and the layout `school-morning`
- The preview sheet: every block once on three walls from live or sample data, at `GET /preview/sheet` or `python -m wandbild.compose sheet`, for the blocks' one approval.
- The first layout: the evening before a school day (`tomorrow`) is now composed from the hallway data in the sample playlist; `GET /preview/layouts/{id}` shows a layout rendered from live or sample data.
- The composer: a screen with a layout is composed from the blocks and the plug-ins' data into APP_STATE/pages/ and rendered from there; its pictures come from the vault by word.
- Blocks: weather, timetable, tomorrow, birthday, bin and joke, from the hallway plug-in's data, in the approved design; old data shows its time, a block without data stays calm.
- Layout files: a screen may name a layout in `wandbild/layouts/` instead of a page; a wrong layout file is refused at seed time with a message naming the file, the block and the field.
- The vault plug-in: with APP_PLUGINS=1 and APP_VAULT set, every 10 minutes it imports the vault again when `cards.json`, a picture or the word list changed; it never retires a card that is missing from `cards.json` (it counts it; the import command retires it, with `--retire-many` past half of the live cards and more than 5, or when no live card would be left); a file the import refuses whole turns its data old, which the notice reports.
- The something-wrong notice: with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID set, Wandbild sends one Telegram message when a TV does not answer for 15 minutes, is not checked for 15 minutes (the engine is not running), shows the wrong screen for 10 minutes, cannot be checked or read, or the engine gives up, or when a plug-in's data is old (the TV times are longer with a slow check interval), with what is wrong and since when, and one message when it is fixed. Plain text, no emojis; a restart sends nothing twice (APP_STATE/notices.json; a kill between a send and its save can repeat one); the same problem in the next slot is not sent again. Normal TV is never a problem.
- The picture vault: `python -m wandbild.vault import [folder]` checks every card of `cards.json` against the card schema and the word list now in the repo (`wandbild/vault-words.json`), names each card it refuses, and keeps the cards and their pictures' hashes in the store; it never writes the vault folder. A retired card, or one gone from the vault, stays retired. `vault.pick(word, place, block, day)` gives a block the fitting ok picture shown longest ago and keeps it all day; with none, the block shows the word. Settings: APP_VAULT. The picture reaches the TV with the layout screens.
- Plug-ins for data APIs (first part): one folder per source under `wandbild/plugins/` with its fetch code, interval, settings, secrets by name and invented sample data. The runner fetches each one in a thread of its own on its interval and keeps the last good data in the store; one plug-in failing or hanging never stops the others. Data older than twice its interval counts as old.
- The hallway plug-in: the day's data the hallway display already gathers, read from the file its push writes (APP_HALLWAY_FILE); a file that stops changing shows as old.
- The calendars are a plug-in now, in `wandbild/plugins/calendars/`: with APP_PLUGINS=1 the runner reads them every 6 hours; a read on use still happens when the data is older than that.
- The TV status bar is at the top of the preview pane: what each TV shows and since when, when it last answered, our picture for a Wandbild screen, "Normal TV, Wandbild waits" while normal TV runs, a red bar when the TV does not answer, and "Not as planned" when it differs from the playlist. It refreshes every minute, only reads, and shows no old picture as current. The look is CO25 (S5, PP06, PP07); the remote buttons come with the app's remote buttons.
- The engine recovers by itself: a failed or wrong check is tried again with a back-off, each try logged as a retry row; the loop wakes for a try, so one TV never holds up another. When the TV still has not shown the right screen after the give-up time, counted from the first failed check of the slot also across a restart, one give-up row is written. The check every interval goes on, so the right screen is back by the next check after the TV answers again. Normal TV is never tried again. Settings: APP_RETRY_LIMIT, APP_RETRY_DELAY, APP_GIVE_UP_AFTER. The notice to the maintainer follows with the notice.
- `GET /tv` and `GET /tv/{id}/picture` give each TV's status for the bar at the top of the app: what it shows and since when, when it last answered, a playlist mismatch and our picture as the thumbnail. They read the store only and never ask the TV.
- `python -m wandbild.tv_frame pair <tv name>` pairs a TV from the store: IP control, then the art channel, each with an Allow on the TV. The tokens are written 0600 and never printed.
- Nothing is sent while normal TV runs. Before every command (upload, select, delete, screen on or off) the engine reads the TV again. When normal TV is on it sends nothing and logs one skip "normal TV" a pass. Its check is `skipped`, not a mismatch. When normal TV ends, the next check sends the screen for now.
- The engine sends real pictures (second part). The renderer draws a screen's HTML at the TV's resolution: S2 comes out as a 3840 x 2160 JPEG, the same as the approved frame. The adapter for the 2022 Frame does the reads, uploads, selects, deletes and power calls on our TV. It connects only with both pairing tokens, and deletes only our own pictures. `/preview` shows the stored playlist, and the sample until one exists. Each screen of ours names its page in `html`.
- The engine (first part): every check interval it reads each TV, brings it to the screen its playlist names for now and logs a check row. It never sends to a TV running normal TV, never switches one off and never deletes a picture it did not upload. It starts only with APP_ENGINE=1 and a TV adapter; the adapter and the renderer follow. Decision recorded: ADR 0007, the data model and engine of the school morning.
- The calendars are read in a thread of their own, with 30 s per calendar: the family calendar took 7.5 to 10 s live, more than the 5 s allowed before, so no calendar data was stored. The preview no longer waits for the read.
- School days come from Home Assistant: public holidays, school holidays and each child's school days off ("Schulfrei (Ben)" in the family calendar). The school morning shows when at least one child has school; `/preview` entries carry each child's day. Without HA_URL and HA_LONG_LIVED_TOKEN nothing is read; with no calendar data, Monday to Friday stay school days.
- The template's empty `items` table is dropped (migration 3). `/health` reports the database schema version in `store` and fails when the database it reads is not at the newest version.
- The data model for the school morning: TVs, playlists, pictures sent, the send and check log with the measure, plug-in data and vault cards.
- Two design skills: `wandbild-design` for the brand and the admin app, `wandbild-tv` for the TV screens. A TV screen is approved in the app's preview on a picture of our wall, not on the live TV.
- The design is complete for the next milestone: block states for too much, old and missing data (CO21), the brand guide's SUCCESS and Wording sections, the design check, and the `wandbild-design` skill with its test. A new TV screen made only of approved blocks needs no review round. The documentation pages use Hanken Grotesk; Inter and Geist Mono are gone.
- The design check script closes its browser and removes its temporary copy after a failure.
- The web app uses the approved brand files: Hanken Grotesk, the favicon, the maskable icon, the start pictures and the page colours. New checks: `tests/test_brand.py`, and `design/sources/check.cjs`, which rebuilds every approved design file and compares it. The screen list now has the two TV screens.
- Eight approved TV blocks (week calendar, joke, weather, mountain weather, snow, timetable, Monstera, Mini) and three example screens in `design/`, built by `design/sources/blocks/`. Art takes the place of icons.
- Decision recorded: one vault of pictures for the blocks and the Art Archive, one card per picture.
- Decision recorded: screens are made of blocks and changed in a live preview; every data source is a plug-in, the hallway screen's data first; an editor comes with the admin app.
- Approved screens in `design/screens/`: art only with its mat rule and museum label, school morning, and the preview pane with its 3 h, 24 h, loading and error views, built by `design/sources/screens/build.cjs`.
- Approved colours, type (Hanken Grotesk) and twelve components in `design/`, built by `design/sources/`.
- Design direction Colour rooms, and the approved logo Hanging cords with its app icons, favicon and start pictures in `design/`, built by `design/sources/logo/build.cjs`.
- Terminology fixed: source, screen, slot, day type, playlist, occasion, rotation and page, with five slots a day.
- CONTRIBUTING and README: a squash merge keeps the pull request's trailers (`Docs: none`, an app's own such as `Rendered: passed`) in its own message (App Standard, Repo & checks).
- Review fixes: `scripts/tokens_base.py sync` reads the committed blob at the pinned commit and fails before writing on a dirty source, a failed lookup or a missing commit; the design gate needs a real, unskipped `test_screen_<id>_matches_frame` per built screen (parsed with ast).
- Design moved to the App Design Standard P2 layout: pinned neutral base `design/tokens/tokens.css` (design builder, one shared `scripts/tokens_base.py` for sync and drift check), app token layer stub with its JSON role list, BRAND/APPROVALS/DESIGN-CHECK and the inspiration, mockups, components, sources, logo and app-icon folders, `design/screens/manifest.json` and the design gate (`tests/test_design_screens.py`, "N of M approved screens built"), and the `<app>-design` skill stub. `design/icons/` is now `design/app-icon/`; `/design/tokens.css` is gone (App Design Standard, 2026-11-03).
- Community files (LICENSE, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT), the check workflow, Dependabot, labels.json and scripts/github-setup.sh; optional docker and pages workflows under docs/workflows (App Standard, 2026-10-19).
- Test deploy waits for /health with the test token and the expected version instead of systemd "active".
- refresh-test-data removes stale test WAL/SHM before the backup, not after.
- Migrations get execute()/executemany() only: executescript() would commit the runner transaction.
- A storage-unavailable notice is no longer cleared by the next successful sync.
- Drop the redundant /vendor mount; README points to the Test Standard.
- Add a pre-authorised test-only deploy script for the M1, permission-rule documentation and stubbed SSH tests.

## 0.1.0

Scaffolded from app-template
