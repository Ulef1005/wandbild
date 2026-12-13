Serves App Standard stages 5 and 6: deployment and operations.

# Wandbild runbook

## Install

Use Python 3.13. In the checkout: `python3.13 -m venv .venv`, `.venv/bin/pip install -r requirements-dev.txt`, then `scripts/check.sh`. Production may install requirements.txt only; it includes `cryptography`, which encrypts the secrets saved in the app, with the key in `secrets.key` in `APP_STATE` (mode 0600; ADR 0015: a backup that holds it can read them, and losing it makes them read as missing). Set APP_URL to the address people open Wandbild at (for example `https://wandbild.example.com`). The install step then runs `python -m wandbild.store caller link` as the service's user with the service's environment, so `APP_URL` and `APP_STATE` match the server's, and prints one setup link (15 minutes, works once): the first person opens it on their device and becomes Admin there. An Admin who lost their device runs the same command for a new link. Create further callers with `python -m wandbild.store caller add <name> --role admin|family|display` as the service's user (`--tv <id>` for a display, which belongs to one display and no other role takes one): it prints the token once, and only its hash is kept; names are compared without regard to case (`caller revoke <name>` ends it; an `APP_TOKEN_<CALLER>` value still works and becomes an admin caller on first use). Set APP_TRUSTED_PROXIES to the address of the reverse proxy in front of Wandbild (for example `127.0.0.1` for Caddy on the same host) so the home-network rule reads the client address from `X-Forwarded-For`; without it the proxy's own address is the client and a proxy on the same host lets every request in. Configure APP_DB, APP_STATE, APP_HOST and APP_PORT; APP_PLUGINS=1 starts the plug-in runner that fetches the data sources, which a screen made from a template needs: without it every block says it has no data; APP_VAULT names the picture vault folder (default `~/wandbild-vault`, read only), which the vault plug-in imports again when `cards.json`, a picture or the word list changes (it never retires a card missing from `cards.json`: it counts it in `gone`, and `python -m wandbild.vault import` retires it, with `--retire-many` when more than half of the live cards and more than 5 would go, or none would be left); TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (both set) start the something-wrong notice: one plain-text message when a TV does not answer for 15 minutes, is not checked for 15 minutes, shows the wrong screen for 10 minutes (with a slow APP_CHECK_INTERVAL: two intervals for no answer and the wrong screen, three for no checks, whichever is longer), cannot be checked or read, the engine gives up, or a plug-in's data is old, and one when it is fixed; TVs only with APP_ENGINE=1, plug-ins only with APP_PLUGINS=1; APP_HALLWAY_FILE names the file the hallway display's push writes (the hallway plug-in's `file` setting), read every 30 minutes, its modification time the data's time; APP_ENGINE=1 starts the engine that sends to the TVs, and APP_CHECK_INTERVAL sets its check interval in seconds (default 60). After a failed or wrong check the engine tries again up to APP_RETRY_LIMIT times (a whole number, default 3, 0 to 10), the first try APP_RETRY_DELAY seconds later and each next one twice as long (default 10, 1 to 600); the loop wakes early for a try, so no pass waits and one TV's tries never hold up another. A normal check before a planned try counts as no try. The retry row is written when the try is planned, so a stop can leave one with no try after it. When the TV has not shown the right screen APP_GIVE_UP_AFTER seconds after the first failed check of the slot (default 900, 60 to 86400; read back from the log after a restart), it logs one give-up row and stops the quick tries; the check every interval goes on, so a TV that comes back gets its screen by the next check, and an ok check ends the run. Normal TV is never tried again. The engine talks to a TV only once both of its pairing tokens are in APP_STATE; until then every check reads unknown and sends nothing. It renders each screen with Playwright's Chromium: requirements.txt pins Playwright 1.64.1, whose browser is build 1248 in `~/.cache/ms-playwright`; `python -m playwright install chromium-headless-shell` puts it there for the service's user, without root. APP_CHROMIUM names another Chromium, and APP_JPEG_QUALITY sets the JPEG quality (default 90); `run.py` defaults to 127.0.0.1:9100. Blank APP_DB, APP_STATE and APP_PORT use defaults. Seed the TVs and playlists once with `python -m wandbild.store seed <file.json>` (a file kept outside Git; docs/data-model.md). Then pair each TV once with `python -m wandbild.tv_frame pair <tv name>` (the Frame adapter, `wandbild/displays/frame_2022/`), run as the service's user with its APP_STATE: switch the TV to normal TV and press Allow on it twice (IP control, then the art channel). Pair on a TV input or live channel, not inside an app: on 2026-12-09, with YouTube open, the TV answered the IP control pairing with an empty reply and showed no Allow prompt (IPControlUnreachableError); on the TV input it paired at once. The tokens go to APP_STATE as `tv-<id>.ip.token` and `tv-<id>.token`, mode 0600, and are never printed; a refused, failed or interrupted step keeps no token file (a killed run may leave a 0600 part file, which the next run removes), a second run asks only for a missing or empty token, and two runs at once are refused. Never commit resolved tokens.

## One instance

The maintainer's set-up runs one instance and no test instance. A change is reviewed, merged on a green `check` and deployed to that instance. The host files (systemd unit, environment template, reverse proxy, backup unit) are the operator's and are not in this repo.

The unit runs as the service user, with secrets injected by a secret manager (the maintainer uses 1Password `op run`). The state directory belongs to the service user with mode 0700, `app.log` with mode 0600; create `app.log` as the service user before the first start, because systemd opens the append log before Python starts. The env template sets APP_HOST=0.0.0.0 so Caddy reaches the app from Docker; restrict direct access with the host firewall. Validate the Caddy configuration before a reload.

A deploy that changes the schema takes a checked copy of the database first and names the rollback commit. As the service user, with `D=~/.local/share/wandbild`:

```bash
sqlite3 "$D/wandbild.db" ".backup $D/wandbild-pre-<issue>.db" && chmod 600 "$D/wandbild-pre-<issue>.db"
sqlite3 "$D/wandbild-pre-<issue>.db" "PRAGMA integrity_check"   # must print ok
```

If either step fails or the check does not print `ok`, do not deploy. The copy stays in the data folder until the next schema deploy has been live a week.

## Rollback

Check out the previous commit in the app checkout, reinstall its requirements into the venv, restart `wandbild.service` and check authenticated `/health` and expected rows.

A code rollback does not undo schema migrations: older code refuses a newer user_version. A forward-only migration requires restoring the matching pre-upgrade database from Borg as well. Follow the restore procedure while prod is stopped; restoring loses writes since that backup. Do not lower user_version manually. The checked copy taken before the deploy is the newest pre-upgrade database.

## Backup

The one instance is backed up and monitored. The Borg pre-hook calls `sqlite_backup source destination label`, with label `Wandbild`, to create `$DUMPDIR/wandbild.db`. A missing database file fails the run instead of archiving an empty one. Borg includes that consistent dump, not raw live WAL files. Retention is daily 7, weekly 4, monthly 6. Verify archive contents on the host. Logs and browser localStorage are not backed up by default; tokens can be re-entered from 1Password.

## Restore procedure

1. Choose the database to restore and the compatible app revision; stop prod. After a failed schema deploy, use that deploy's `wandbild-pre-<issue>.db`: it is newer than any Borg archive. Otherwise choose a known Borg archive.
2. Copy the chosen database, or extract the Borg SQLite dump, to a staging path; run `PRAGMA integrity_check` and inspect `PRAGMA user_version` with sqlite3.
3. Preserve the existing DB for recovery. With the service stopped, move aside its DB, WAL and SHM together; never mix old sidecars with a restored database.
4. Place the dump at `~/.local/share/wandbild/wandbild.db` of the service user, owned by it, mode 0600, with a private parent directory.
5. Start the compatible app (pending migrations apply), check authenticated `/health` and expected rows, and record the result below.

## Tested restores

| Date | Result |
| --- | --- |
| Pending | Fill in after a host restore drill; no restore has been tested. |

## Open operational decisions

Fill in prod backup monitoring, log rotation and provision 1Password service authentication.
