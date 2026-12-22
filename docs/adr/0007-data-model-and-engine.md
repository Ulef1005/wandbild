# 0007. Data model and engine

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-09
- **Decided by:** the maintainer, on the architect's design for the first engine milestone

## Context

The first engine milestone sends screens to the TV on a plan. The store, the engine, the guard that never sends while normal TV runs, and recovery all share one data model and one engine, so their shapes were fixed once, before the code.

## Options considered

1. **One shared shape, written down before the code.** Each piece of work builds a part of it. A change to the shape is a change to this record.
2. **Each piece designs its own part.** Faster to start, but the on-time measure, the guard and recovery all read the same log and would drift apart.

The recommendation was option 1.

## Decision

- **Store.** One SQLite file with WAL and `synchronous=FULL`, migrated by `PRAGMA user_version`. The tables are TVs, playlists, pictures sent, the send and check log, plug-in data and vault cards ([data model](../data-model.md)). Every send writes log rows; the measure reads only the log.
- **TV.** A TV is read as one of four states: off, art, normal TV or unknown. Every call to it runs inside one session, which holds a lock per TV for the whole sequence. A failed or timed-out read is unknown, and the engine changes nothing on an unknown TV.
- **Engine.** One reconcile loop in the app, started only with `APP_ENGINE=1`. At every check it reads each TV, brings it to the screen its playlist names for now and logs a check row, also when nothing changed. Only pictures in the pictures table are deleted, never the one just selected. An upload that returns no id is a failed upload; the engine never claims an id by comparing the TV's list.
- **Art Mode.** The way back is the art that was on before Wandbild's picture (`art_before`), selected over the art channel. Art Mode is never switched over IP Remote.
- **Normal TV.** Never sent to and never switched off; the slot is skipped and logged.
- **Pairing tokens.** The TV library needs two: `tv-<id>.token` for the art channel and `tv-<id>.ip.token` for IP control, both in `APP_STATE` with mode 0600.
- **Rendering.** Chromium turns a screen's HTML into a 3840×2160 JPEG in `APP_STATE/pictures/`.

## Consequences

- A crash between an upload and its pictures row leaves at most one picture that is not Wandbild's by the table. It is never deleted automatically. While the app runs, it remembers its uploads, so such a picture is never taken for the owner's art; after a restart it could be, and is then put back in an Art Mode slot until other art is chosen.
- The TV lock holds within the app's process only. Another process that calls the same TV is not covered by it.
- Recovery retries and gives up on its own rules; a failed send is tried again at the next check.
- Two TV checks, the wake from standby and Art Mode over the art channel, were not run before the engine was built; they are checked live on the first sends.
- Under the plan format that follows this record, playlists become one plan per display.

## Update 2026-12-10: the something-wrong notice

The notice reads the store and the plug-in runner in its own thread, not in the engine's pass, so a stopped engine is noticed too. What was sent is kept in `APP_STATE/notices.json`, not in a table: no migration, and a rollback needs no database step. Thresholds: no checks 15 min or three check intervals, no answer 15 min and a mismatch 10 min, each or two intervals (whichever is longer), a plug-in old at twice its interval, a give-up at once. One message per TV names its worst problem, sent again only when the kind of problem changes; "fixed" is sent only once the TV's newest check is ok and was made since the process started. TV problems are watched only with APP_ENGINE=1 and plug-ins only with APP_PLUGINS=1; after a start nothing about missing checks is said for that grace, and downtime never counts as the TV not answering or as a mismatch. A failure inside Wandbild (render, store) reads "cannot check"; a TV whose state cannot be read reads "cannot read" (a silent TV and an unpaired one look the same to the adapter).

## Links

[ADR 0001](0001-stack-for-tv-and-views.md)
