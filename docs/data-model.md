Serves App Standard stage 3: data model and store ownership.

# Wandbild data model

## Stores and writers

- **SQLite:** `~/.local/share/wandbild/wandbild.db` (override with APP_DB). Only Wandbild writes it: the backend with its engine, the seed command and the vault import (`vault_cards` only); the migration runner owns schema changes and switches on WAL. Every connection opens through `store.connect()`: `synchronous=FULL` (a power cut never loses the row that proves a picture is ours, or a log row the measure needs), foreign keys on. Log times are ISO-8601 with their UTC offset; `store.log()` refuses a time without one. Schema version in PRAGMA user_version; an unknown version refuses to start.
- **State folder:** `~/.local/share/wandbild/` (override with APP_STATE). It holds `pages/`, the composed pages of template screens (family data, never served without the token), `pictures/`, the rendered screens the engine uploads, and `tv-<id>.token` and `tv-<id>.ip.token`, a TV's pairing tokens for the art channel and IP control (mode 0600, written by the TV adapter at pairing; ADR 0007). The token stays out of the database, so it stays out of the database dumps; losing it means pairing the TV again. `notices.json` (mode 0600, written atomically by the notice thread) keeps the problems a Telegram message was sent for, `{key: {text, since, kind, sent_at}}`, so a restart sends nothing twice; losing it means a problem still open is sent once more. `vault-shown.json` keeps which vault card each block showed and on which day: `{"cards": {card_id: day}, "blocks": {block: {day, word, card_id}}}`, written only by `vault.pick` with remember on (the engine), atomically; losing it only means the next picks start from the oldest card again. `thumbs/<sha256 of the original>-400.jpg` in the state folder holds the thumbnails of vault pictures, made once each by the thumbnail route (#343; a picture that changes gets a new checksum at the import, so an old thumbnail is simply no longer asked for; a thumbnail of a retired card stays until the folder is cleared; a `.part` file an interrupted run left is removed after an hour). `vault-shown-count.json` beside it keeps how often each card was shown, `{"cards": {card_id: {count, last}}}`: `count` is the number of days the card was picked for a block (one block keeps its card all day, two blocks showing it the same day count once), `last` the latest such day; written by `vault.pick` with remember on, atomically, and a count that cannot be written never stops a picture; losing it means the counts start from zero (#276).
- **Picture vault:** `~/wandbild-vault` (override with APP_VAULT), `cards.json` and `pictures/`. The poster-cards skill writes it; with APP_PLUGINS=1 and APP_VAULT set, the vault plug-in imports it again whenever `cards.json`, a picture or the word list changes, and never retires a card by its absence; Wandbild only reads it (`python -m wandbild.vault import`). One run never retires more than half of the live cards (more than 5 at the least), nor leaves no live card, unless `--retire-many` is given, since a retirement is never undone; a file that lists no live card is refused, and every entry of an id listed twice is refused. The pictures stay there; the store keeps each card and its picture's hash.
- **Seed:** `python -m wandbild.store seed <file.json>` inserts or updates TVs and playlists by name, all or nothing, from a file kept outside Git; a playlist is refused unless every slot of every weekday resolves to a screen (`{"playlists": {name: body}, "tvs": [{name, address, model, adapter, resolution, playlist}]}`).

## Tables

Migration 1 made the template's `items` table, which nothing wrote; migration 3 drops it (the maintainer, 2026-12-09). `health()` returns the schema version.

### playlists (migration 2)

Writer: the seed command, `PUT /api/v1/plans/{name}` and `POST /api/v1/displays/{id}/plan/own` (a display's own copy); later the playlist editor, D2.

- `id`: INTEGER PRIMARY KEY.
- `name`: TEXT NOT NULL UNIQUE; the seed's key.
- `body`: TEXT NOT NULL; JSON in the shape of `wandbild/sample_playlist.json` (slots with start times, one list or one list per day type, screens with their kind, the screen per day type and slot, with Free day as the column a type without one uses). A screen of kind `screen` names exactly one of `html`, a page under `design/` that the renderer opens, or `template`, the name of a template file in `wandbild/templates/` or a saved template `my-<n>` (the `templates` table) with `blocks` (one list of blocks per data column) and `word` (the art's vault word); the seed refuses a screen with both or neither, a `layout` (retired), or a template that fails its check, which `playlist.py` reads. The day types are the five house words; `Free day` is required and is the column a type without one uses. The calendars and rules pick the day (#11).

### tvs (migration 2)

Writer: the seed command; `art_before` the engine.

- `id`: INTEGER PRIMARY KEY.
- `name`: TEXT NOT NULL UNIQUE; the seed's key.
- `address`: TEXT NOT NULL; the fixed IP address the router gives the TV; for a pull display (the web screen) a unique label `<adapter id>:<name>`, never used for networking (no discovery).
- `model`: TEXT NOT NULL; the TV's model, such as `QE55LS03B`.
- `adapter`: TEXT NOT NULL; which TV adapter speaks to it, such as `frame-2022`.
- `resolution`: TEXT NOT NULL; the picture size the renderer makes, such as `3840x2160`.
- `playlist_id`: INTEGER; the TV's playlist.
- `art_before`: TEXT; the TV's own art content ID last seen in Art Mode, the way back after our screen.
- `retired_at`: TEXT; set when a display is removed (migration 4, #9); its rows stay for the log.
- `quiet_hours`: TEXT, nullable (migration 7, #83); the display's own quiet-hours window `HH:MM-HH:MM`, Europe/Vienna; null means the house window applies. Reader: the engine, which uses it instead of the house window. Writer: `PUT /api/v1/displays/{id}` (`displaysetup.update`), which refuses text that is no window.
- `hold`: TEXT, nullable (migration 7, #84); Show now: JSON `{"screen": <id in the display's plan>}`, `{"inline": {template, blocks, word}}` or `{"card": <vault card id>}` (Show it now, #353) or `{"upload": <sha256>}` (a picture in `pictures/upload-<first 16 of the sha256>.jpg`, made by `wandbild.upload`, mode 0600, removed when no hold and no picture still on a TV names it). The engine shows it in place of the plan's screen until `hold_until`, and removes a hold that has ended, that an off slot interrupts, or that cannot be read. Writer: `POST /api/v1/displays/{id}/show` (`store.set_hold`); `DELETE` of it and the engine clear.
- `hold_until`: TEXT, nullable (migration 7, #84); when the hold ends, ISO-8601 with an offset; set and cleared with `hold`.
- `art_rules`: TEXT, nullable (migration 9, #60); the display's own art rules as JSON; null means the house's (`art` table).
- `art_settings`: TEXT, nullable (migration 9, #60); the display's own art settings as JSON; null means the house's.
- `refresh`: TEXT, nullable (migration 9, #60); how often the display's picture changes; null means the default, one picture a day. The format of the value is fixed by the slice that writes it (#293). `art_rules`, `art_settings` and `refresh` are written by the art routes of #22 and #23 and the refresh slice, never by the seed (the art settings values, including the texture walls and the wood frame, are listed in the contract).
- `kinds`: TEXT, nullable (migration 11, #415); the card kinds the display may show, a JSON list in the order of `vault.KINDS`; null means all four, no limit. Written by `displaysetup.update`, read by `store.read_kinds`; a value that is no list of kinds reads as no limit.

### art (migration 9)

Writer: none yet; the art routes of #22 and #23 write it. One row (`id` must be 1) like `daytypes`: the house's art rules and settings.

- `id`: INTEGER PRIMARY KEY CHECK(id = 1).
- `rules`: TEXT NOT NULL; the house art rules as JSON.
- `settings`: TEXT NOT NULL; the house art settings as JSON.
- `updated_at`: TEXT NOT NULL; ISO-8601 with an offset.

### imports, import_items and ai_usage (migration 10, #18)

An art import is a job in the store: a restart resumes it. The job (`imports.run`, #281) writes them; the routes (slice 3) will start it.

- `imports`: `id`, `created_at`, `source` (`upload`), `state` (`queued`, `running`, `paused`, `done`, `failed`), `pause_reason` (TEXT, nullable: a refused key, the monthly cap), `updated_at`.
- `import_items`: one row per picture of an import: `import_id` (deleted with the import), `name` (the name it came with, shown to the person, never sent anywhere), `state` (`waiting`, `working`, `done`, `skipped`, `failed`), `error`, `sha256`, `card_id`.
- `ai_usage`: one row per outside tagging call: `at` (ISO-8601 with an offset), `import_id` (null when the import is gone), `tokens_in`, `tokens_out`, `cost` (EUR, REAL). `ai.spend(month)` sums `cost` by the month of `at`. The monthly cap is the plain setting `AI_CAP_EUR` (EUR, default 5; the issue wrote `ai_cap_eur`, setting names here are upper case like `AI_PROVIDER`).
- A card the import adds is written by `imports.add_picture` (`store.add_app_card`): `origin = 'app'`, file `APP_STATE/vault/pictures/<sha256>.<ext>`, `family: ask` unless told. An `app` card's file is read from `APP_STATE/vault/pictures/` (`vault.app_folder()`), a folder card's from the poster-cards folder: the card's `origin` chooses, for the TV, the thumbnails and a delete.
- A HEIC or HEIF picture is read only when the optional `pillow-heif` is installed (`pip install pillow-heif`; GPLv2 in its binary wheels, see THIRD-PARTY.md); an imported HEIC (a card imported while `pillow-heif` was installed before this change stays a HEIC card, not shown on a screen, and is not deduped against its JPEG) is converted at once to a JPEG (quality 92, upright, no EXIF, long edge up to 4096 px) and the original is not kept, so the card, its thumbnail and the TV need no HEIC reader and the dedupe uses the JPEG; a HEIC in a folder the app only reads is not converted, keeps its thumbnail and is not picked for a screen; without it the item fails with "the picture cannot be read" and the batch goes on. One worker process runs the jobs (`imports.run` holds an in-process lock; a second process on the same database is not supported). `stage` refuses a running or finished import. A provider answer that reports no cost is counted at the estimate when no price is set (OpenRouter), so spend never misses a paid call.
- The job's files wait in `APP_STATE/imports/<import id>/<item id>.<ext>` (never under the name they came with) and go when the import is done. An item left `working` by a killed run is taken up again; a card it had already added ends the item `done` with its `card_id`, a picture the vault already had ends it `skipped`.
- `imports.pause_reason`: `key` (the provider refused the key), `cap` (the monthly cap would be passed by the next call), `provider` (no answer), `not_set` (no AI connection), `no_price` (the provider reports no cost and no price is set).
- Settings: `AI_CAP_EUR` (default 5), `AI_PRICE_IN_EUR` and `AI_PRICE_OUT_EUR` (EUR per million tokens; used for a provider that reports no cost, i.e. Anthropic; OpenRouter reports its own cost, on-device costs 0). The next call is estimated at the average of the last 20 recorded calls (0.02 EUR while there are none); the real cost is recorded after the call, so one call may pass the cap by the estimation error.
- What leaves the house: only a copy of at most 1024 px on its long side, re-encoded as JPEG without EXIF, with the fixed prompt and the word list (private cards too). Never the file name, the card id or another card.

### pictures (migration 2)

Writer: the engine, right after an upload returns and before the select. A delete takes its IDs only from here (`own_ids`), so a picture the TV holds from anyone else is never deleted (ADR 0001). If the process dies between an upload and this row, the TV keeps one picture the app does not know; the app never deletes it, and a person can remove it on the TV.

- `id`: INTEGER PRIMARY KEY.
- `tv_id`: INTEGER NOT NULL; the TV it was sent to.
- `content_id`: TEXT NOT NULL; the TV's ID for the picture; unique per TV.
- `screen`: TEXT NOT NULL; the playlist's screen it shows.
- `slot`: TEXT NOT NULL; the slot it was made for.
- `slot_start`: TEXT NOT NULL; local ISO-8601 start of that slot.
- `sha256`: TEXT NOT NULL; hash of the picture, so an unchanged screen is only selected, not uploaded.
- `file`: TEXT NOT NULL; the rendered picture under the state folder.
- `uploaded_at`: TEXT NOT NULL; local ISO-8601 time.
- `deleted_at`: TEXT; set when the engine deleted it from the TV.

### log (migration 2)

The send and check log. Writer: the engine; person actions later from the app. The measure reads it alone.

- `id`: INTEGER PRIMARY KEY.
- `at`: TEXT NOT NULL; local ISO-8601 time.
- `tv_id`: INTEGER NOT NULL; the TV.
- `slot`, `slot_start`: TEXT NOT NULL; the slot run the row belongs to.
- `day_type`: TEXT NOT NULL; the day type of that run, such as School day.
- `action`: TEXT NOT NULL; upload, select, delete, check, power, retry, give-up or skip.
- `screen_expected`: TEXT; the playlist's screen for the slot.
- `tv_state`: TEXT; what the TV reported: OFF, ART, TV (normal TV) or UNKNOWN.
- `tv_content_id`: TEXT; the content ID the TV reported.
- `tv_screen`: TEXT; the screen the TV showed: the playlist's screen ID for our own picture, else art, off, tv or unknown. A skipped check for the quiet hours carries the last known one forward (nothing was read).
- `result`: TEXT NOT NULL; ok, mismatch, failed or skipped. A check that finds normal TV is `skipped` with reason `normal TV`, never a mismatch: watching TV is the family's choice, and recovery leaves it alone.
- `reason`: TEXT; why, such as `normal TV` for a skip.
- `help`: INTEGER NOT NULL, 0 or 1; 1 for every action by a person. The engine's own re-sends are 0. Nothing writes 1 until the remote buttons; help outside the app is recorded on the issue.

### plugin_data (migration 2)

Writer: the plug-in runner (`wandbild/plugins/`), for each plug-in folder; the calendars plug-in also when a read finds its data older than 6 hours. One row per plug-in, overwritten only by good data. Data is old when `fetched_at` is more than twice the plug-in's `interval` (its `plugin.json`) ago; a failed or hanging fetch keeps the row, so old data is how a fetch that keeps failing shows.

The first row is `calendars`, written by the calendars plug-in, `wandbild/plugins/calendars/` (#11), when at least one of its calendars answered. The calendars and the ordered day-type rules come from the house's `daytypes` row; without it the plug-in uses the default configuration: `feiertage` and `familie` from Home Assistant. The children are the people of kind child in People; with none, no child has a day type and every day is a free day. A calendar is read from Home Assistant (`entity`), an iCal link or a CalDAV server (`url_env`, and for CalDAV `user_env` and `password_env`: env names starting `WANDBILD_CAL_`, so the link and the password never sit in the plan or the store; the link must be https). iCal texts are parsed with `icalendar` and `recurring-ical-events`, which expand repeating entries over the window. Its `data`: `from` and `until` (the dates covered, `until` exclusive: from yesterday up to and with today + 63 days, so a 24-hour preview from day 60 still knows the next day of each Evening, also when the row was read the evening before); one key per calendar, holding only the events a rule on that calendar reads (a rule without words keeps all of that calendar's events, one with words only those whose title matches; timed events only for a rule with `all_day: false`; besides these, an entry whose title an art rule or exception names in `when.entry` (#455; the list is derived from the rules, case and repeated spaces ignored, any calendar, any kind); no other entries are stored, at most 2,000 per calendar); `sources` (per calendar its own `fetched_at` and `error`, the error's kind only); and `failing` (the calendars whose last read failed: they keep their last good events, and the row is read again after 10 minutes). When every calendar fails, the last good row is kept with its old `fetched_at`, every calendar marked failing. Each `sources` entry also holds the `from` and `until` its events were read for. A calendar that never answered has no key in the row; for a day without a calendar's events (never answered, or past the window of its last good events) what the other calendars say holds, and a child no rule matches gets the rules alone, never "no entries". `plan` (the key keeps its name) holds a short hash of the calendars and rules the row was read for: other calendars or rules are read again. The rules need Saturday and Sunday in a rule with weekdays and no calendar (the weekend), and at most four calendars. A stored plan may still carry `calendars`, `rules` or `children`: they are tolerated and not read. Each event keeps only `start`, `end` and `summary`. A row from before #11 has only `from`, `until`, `feiertage` and `familie`, and is read the same way. It is read again when `fetched_at` is older than 6 hours, in a thread of its own: the request that notices it gets the data there is, and after a successful read the next request gets the new data. A read has 30 s per calendar for connecting and for each receive, and the body's 30 s are checked between receives, so one calendar can take up to about 60 s. An iCal answer must be a VCALENDAR and a CalDAV answer a multistatus whose entries carry calendar data, else the calendar counts as failing, never as "no entries". A calendar no rule reads never changes a day type.

- `plugin`: TEXT PRIMARY KEY; the plug-in's folder name.
- `data`: TEXT NOT NULL; its last good data as JSON.
- `fetched_at`: TEXT NOT NULL; the time of the data: when it was fetched, or the source's own time when the plug-in gives one (the hallway file's modification time).

### vault_cards (migration 2)

Writers: the vault import (`python -m wandbild.vault import [folder]`) and, for cards the app edits, `cards.edit` (#20). Every card is checked against `vault.check_card` and the word list in the `tags` table; a refused card is named and left as it was. A retired card is kept, and stays retired.

- `card_id`: TEXT PRIMARY KEY; the card's ID in the vault.
- `card`: TEXT NOT NULL; the card as JSON, plus `_file` (the picture's size and modification time at the import, so a lookup hashes the picture again only when they changed).
- `sha256`: TEXT NOT NULL; the picture's hash.
- `imported_at`: TEXT NOT NULL; when it was imported.
- `retired_at`: TEXT; when the card was marked retired or left the vault. Set once, never cleared.
- `origin`: TEXT NOT NULL DEFAULT `folder`, `folder` or `app` (migration 8); `app` cards were made in the admin app.
- `edited_at`: TEXT (migration 8); when the app last changed the card. The folder import leaves a card with `origin = 'app'` or an `edited_at` as it is (it is counted in `kept`, never retired or brought back by the file).
- A stored card may carry `kind` (#20): `poster`, `artwork`, `drawing` or `photo`; it is optional. `cards.edit` (many cards: tags, `kind`, `family`) and `cards.change` (one card: text fields, `utility`, `source`, `focus`, `framing`) are the writers for the app and set `edited_at`; `cards.retire` retires one card; `cards.get`, `cards.listing` and `cards.counts` read. A card may also carry `framing` (#21): `{mode: fit|fill, zoom 1.0-1.5, mat 0-0.10 of the screen height, mat_colour #rrggbb}`, `utility` (true or false) and `source` (text); `focus` stays the focal point and `trim` is what a card without `framing` renders by. `wandbild/framing.py` turns it into what the screen shows (#275): zoom keeps a 1/zoom window round `focus`; in the museum block `fit` shows that window whole and `fill` crops it to the block's whole area; in the small blocks `fit` is `object-fit: contain` and zoom cuts the window out of the picture (`object-view-box`, clipped to the frame); the mat is a border of `mat` x 1080 px (the block's own pixels, before a column's zoom) in `mat_colour`; in the museum block a mat wider than the design's 8 px takes its width from the picture, so the block keeps its size. `vault.pick` returns `framing` only for a framed card. A card may carry `review` (needs, done, refused; none reads as done) and `drawn_by` (a `people.id`) for the art review (#272): `cards.review_listing` counts and lists by `review`, `cards.decide` sets it with `family` through `cards.edit`.
- A card the import tagged carries `ai_tags` (#472): the tags the AI set (`words` and `also` together at that time). It is how a later re-tag tells the AI's tags from the owner's; a card without it counts all its tags as the owner's. Optional, not checked, and not part of the API shape beyond the card JSON.
- `ai_tags` is kept right by every later edit (#472): a tag added by hand is the owner's and is not in it; a tag removed by hand, a tag removed from the word list, and a rename or merge update it. A re-tag (`source = 'retag'` in `imports`, one item per card named by its card id) extends it. Two plain settings belong to the re-tag: `RETAG_MODE` (`add`, the default, or `replace`) and `RETAG_LAST` (`{tag_id, at}` of the last finished run). See ADR 0017.
- The big art area of a template screen (`compose._template_art`, #346) reads a card's `framing` through `framing.art_style`: fit puts the whole zoom window in the area, fill covers it, zoom and the focal point use `object-view-box` and `object-position`, the mat is the picture's border at full screen and the hang's border on the white wall. A card without `framing` renders as before (the art settings of the template; `trim` is not read there). A card whose `framing.mat` is 0 has no mat at all (#431): it is not hung, so no frame, shadow or sign, and the picture fills the art area edge to edge, fit or fill.

### topics and tags (migration 8)

Writers: `wandbild/tags.py` (the Tags routes, #267) and migration 8, which seeds them. The word list lives here, not in a file: `wandbild/vault-words.json` only seeds a new database (its five old groups become tags under the eight default topics). A card keeps tag names in `words` and `also`.

- `topics.id`: INTEGER PRIMARY KEY AUTOINCREMENT; `name`: TEXT NOT NULL UNIQUE (case-insensitive, 1 to 60 characters); `colour`: TEXT NOT NULL, a design token (`tag-1` to `tag-8`); `position`: INTEGER NOT NULL, the order shown.
- `tags.id`: INTEGER PRIMARY KEY AUTOINCREMENT; `name`: TEXT NOT NULL UNIQUE (1 to 30 characters; the word of a card, a screen and a block); `topic_id`: INTEGER NOT NULL, the topic it sits under.
- Seeded topics: Seasons, Weather, Occasions, Places, Subjects, Moods, Style, Family friendly (the last holds no tags: it shows the card field `family`).

### daytypes (migration 5)

One row, `id` 1 (a check keeps it single): `body` TEXT NOT NULL, the house's day-type configuration as JSON with `calendars` and `rules` (the shape the calendars plug-in reads, ADR 0016); `updated_at` TEXT NOT NULL. No row means the defaults. Writer: the day-type rules route (#11 slice 3). Migration 5 copies `calendars` and `rules` from the first live display's plan when it has them; the children are not copied, they come from People. Calendar links are never stored, only the `WANDBILD_CAL_*` names. Migration 5 copies only keys the calendars plug-in accepts, from the plan of the first live display, else nothing.

### config_plugins (migration 12, #25)

The data sources the admin defines in Settings, with no code. Writer: the plug-in routes (#25 slice 2); the runner reads it at start and `Runner.put` adds a change without a restart. The `settings` table holds values of 4096 characters at most, so it cannot hold a definition.

- `id`: TEXT PRIMARY KEY; the slug of the plug-in's name (lower-case, hyphens). It is also the plug-in's name in `plugin_data`, and it never equals a plug-in folder's id.
- `body`: TEXT NOT NULL; JSON: `name`, `url` (https), `secret` (the name of a secret saved in Settings, or null), `header` (the header the secret travels in, or null for `Authorization`), `interval` (seconds, or null: fetched only while a template or plan uses it), `old_after` (seconds, or null), `fields` (`[{path, key}]`, a dotted path of the answer to a key of the data).
- `created_at`, `updated_at`: TEXT NOT NULL, ISO 8601.

Deleting a config plug-in deletes its `plugin_data` row. Rollback: the migration only adds a table, but the code before it refuses a database of a newer schema version, so a rollback after the deploy restores the backup taken before it.

### templates (migration 6)

The saved templates of the house (#13): layouts the family makes in the admin app. A shipped template is a file in `wandbild/templates/`; a saved one is a row here, and a plan's screen names it as `my-<id>`.

- `id`: INTEGER PRIMARY KEY AUTOINCREMENT, so the id of a deleted template is never given again; a plan that still names `my-3` must not point at another template. The server mints the plan's name for it as `my-<id>`, so it never collides with a shipped file (none starts with `my-`).
- `name`: TEXT NOT NULL, unique whatever its case, 1 to 60 characters.
- `body`: TEXT NOT NULL; JSON with the keys `templates.check` accepts (`art`, `side`, `columns`, `area`, `wall`).
- `created_at`, `updated_at`: TEXT NOT NULL, ISO 8601.

`templates.load(id, connection=None)` reads the shipped file first, then the row; `store.saved_templates()` lists the rows and `store.template_use(id, connection)` finds where one is used (plan, screen, slots, live displays).

### callers (migration 4)

Who calls the API (ADR 0011). Writer: `python -m wandbild.store caller add|revoke|list|link`, the API access routes (`/api/v1/callers`, #6) and the people routes (`/api/v1/people`, #8: a change of role revokes and mints callers) (`link` writes no row itself: it leaves a file in `APP_STATE`, and `POST /api/v1/setup-link` makes the Admin row, #5) and the first use of an `APP_TOKEN_<NAME>` value (#3); later the admin app's People, API access and Displays screens (#5 to #9). The token itself is never stored, only its hash.

- `id`: INTEGER PRIMARY KEY.
- `name`: TEXT NOT NULL, not empty, compared without regard to case (`Ha` and `ha` are one name). Unique among live callers only (`callers_live_name`, a partial index on `revoked_at IS NULL`), so a revoked name can be used again and an environment caller that was revoked stays revoked.
- `role`: TEXT NOT NULL; `admin`, `family` or `display`.
- `token_sha256`: TEXT NOT NULL UNIQUE; the SHA-256 of the bearer token.
- `person_id`: INTEGER, references `people`; the person a sign-in belongs to. Never set on a `display` caller.
- `tv_id`: INTEGER, references `tvs`. Set if and only if the role is `display`: a display caller belongs to one display and nothing else.
- `created_at`: TEXT NOT NULL; ISO-8601 with its UTC offset.
- `last_used_at`: TEXT; written at most once a minute.
- `revoked_at`: TEXT; set once, never cleared. A revoked caller gets 401 on its next call.

### people (migration 4)

Writer: the admin app through the API (#8). The role is not here: it lives on the person's caller.

- `id`: INTEGER PRIMARY KEY.
- `name`: TEXT NOT NULL.
- `kind`: TEXT NOT NULL; `child`, `adult` or `guest`.
- `colour`: TEXT; the person's colour in the app and on screens.
- `birthday`: TEXT; a date.
- `created_at`: TEXT NOT NULL.

### secrets (migration 4)

Writer: the admin app's Settings (#7), and pairing. Values are encrypted with the key file `secrets.key` in the state folder (ADR 0015); no route returns a value. `wandbild/config_store.py` reads a name from `settings`, then `secrets`, then the environment.

- `name`: TEXT PRIMARY KEY.
- `value`: BLOB NOT NULL; the encrypted value.
- `source`: TEXT NOT NULL; `set` (typed in) or `pairing` (reserved for a display that stores a real secret; no display writes it yet: the Frame's tokens are the files `tv-<id>.token` and `tv-<id>.ip.token` in the state folder).
- `updated_at`: TEXT NOT NULL.

### settings (migration 4)

Writer: the admin app's Settings (#7) and `PUT /api/v1/quiet-hours` (the key `APP_QUIET_HOURS`).

- `key`: TEXT PRIMARY KEY.
- `value`: TEXT NOT NULL.
- `updated_at`: TEXT NOT NULL.

## The measure

`store.measure(day, tv_id)` reads one school day's Early slot from the log alone. The first rule that holds wins:

1. `on_time`: a check row at or after the slot's start shows the expected screen by the start plus 5 minutes.
2. `skipped_normal_tv`: a skip with reason `normal TV` in those 5 minutes. Whether it counts against the measure is #42's.
3. `late`: a later check row of the same slot run shows it. The engine tags every row with the slot that is on at that moment, so a row of the Early run is logged within the Early slot.
4. `missed`: no check row of the run shows it. A row whose time cannot be read is left out.

A skipped check for the quiet hours shows nothing. When one lies within those 5 minutes and the result would be `late` or `missed`, the slot is left out (the result is empty): it was held back, not missed.

`help` is true when any row of that slot has help 1. With no row for that day's Early slot, the result is empty and the caller decides.

## Retention

Nothing is pruned yet. The log grows by a few rows per check interval; pruning is decided when its size matters.
