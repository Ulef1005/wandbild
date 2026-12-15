"""One SQLite database; ordered, transactional schema migrations; the queries the engine and the measure use.

The tables and their writers are in docs/data-model.md.
"""
import argparse
import json
import logging
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import daytype, playlist


ON_TIME = timedelta(minutes=5)  # the measure: the expected screen up within 5 minutes of the slot's start (#42)
MEASURED_SLOT, MEASURED_DAY_TYPE = "Early", "School day"
NORMAL_TV = "normal TV"  # the skip reason of the normal-TV guard
QUIET = "quiet hours"  # a skip reason starts so when the quiet-hours gate held the slot back (playlist.gate)


def is_quiet(reason: str | None) -> bool:
    return isinstance(reason, str) and reason.startswith(QUIET)


def database_path() -> Path:
    return Path(os.environ.get("APP_DB") or "~/.local/share/wandbild/wandbild.db").expanduser()


def state_dir() -> Path:
    """Files beside the database: the rendered pictures and the TVs' pairing tokens."""
    return Path(os.environ.get("APP_STATE") or "~/.local/share/wandbild").expanduser().resolve()  # a relative APP_STATE would be read against the renderer's cwd


def connect(path: Path | None = None) -> sqlite3.Connection:
    """Every connection opens here: FULL sync so a power cut never loses the row that proves a picture is ours
    (ADR 0001) or a log row the measure needs. synchronous is set per connection; WAL stays set in the file
    once migrate() has switched it on."""
    connection = sqlite3.connect(path or database_path())
    try:
        connection.execute("PRAGMA synchronous=FULL")
        connection.execute("PRAGMA foreign_keys=ON")
    except sqlite3.Error:
        connection.close()
        raise
    return connection


class MigrationConnection:
    """What a migration gets: statements inside the runner's BEGIN IMMEDIATE transaction.

    No executescript(): sqlite3 commits the open transaction before running a script, which would end the
    lock and make the remaining migrations non-atomic. Run one execute() per statement instead.
    """

    def __init__(self, connection: sqlite3.Connection):
        self.execute = connection.execute
        self.executemany = connection.executemany


def migration_1(connection: MigrationConnection) -> None:
    connection.execute(
        "CREATE TABLE items(id INTEGER PRIMARY KEY, title TEXT NOT NULL, created TEXT NOT NULL)"
    )


def migration_2(connection: MigrationConnection) -> None:
    for statement in (
        """CREATE TABLE playlists(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            body TEXT NOT NULL)""",
        """CREATE TABLE tvs(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE,
            address TEXT NOT NULL,
            model TEXT NOT NULL,
            adapter TEXT NOT NULL,
            resolution TEXT NOT NULL,
            playlist_id INTEGER REFERENCES playlists(id),
            art_before TEXT)""",
        """CREATE TABLE pictures(
            id INTEGER PRIMARY KEY,
            tv_id INTEGER NOT NULL REFERENCES tvs(id),
            content_id TEXT NOT NULL,
            screen TEXT NOT NULL,
            slot TEXT NOT NULL,
            slot_start TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            file TEXT NOT NULL,
            uploaded_at TEXT NOT NULL,
            deleted_at TEXT,
            UNIQUE(tv_id, content_id))""",
        """CREATE TABLE log(
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            tv_id INTEGER NOT NULL REFERENCES tvs(id),
            slot TEXT NOT NULL,
            slot_start TEXT NOT NULL,
            day_type TEXT NOT NULL,
            action TEXT NOT NULL CHECK(action IN
                ('upload', 'select', 'delete', 'check', 'power', 'retry', 'give-up', 'skip')),
            screen_expected TEXT,
            tv_state TEXT,
            tv_content_id TEXT,
            tv_screen TEXT,
            result TEXT NOT NULL CHECK(result IN ('ok', 'mismatch', 'failed', 'skipped')),
            reason TEXT,
            help INTEGER NOT NULL DEFAULT 0 CHECK(help IN (0, 1)))""",
        "CREATE INDEX log_slot_run ON log(tv_id, slot, slot_start)",
        """CREATE TABLE plugin_data(
            plugin TEXT PRIMARY KEY,
            data TEXT NOT NULL,
            fetched_at TEXT NOT NULL)""",
        """CREATE TABLE vault_cards(
            card_id TEXT PRIMARY KEY,
            card TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            retired_at TEXT)""",
    ):
        connection.execute(statement)


def migration_3(connection: MigrationConnection) -> None:
    connection.execute("DROP TABLE IF EXISTS items")  # the template's example table; nothing wrote it (the maintainer, 2026-12-09)


def migration_4(connection: MigrationConnection) -> None:
    """Callers, people, secrets and settings for the API (#3, ADR 0011): who calls Wandbild, and what the admin app keeps."""
    for statement in (
        "ALTER TABLE tvs ADD COLUMN retired_at TEXT",
        """CREATE TABLE people(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            kind TEXT NOT NULL CHECK(kind IN ('child', 'adult', 'guest')),
            colour TEXT,
            birthday TEXT,
            created_at TEXT NOT NULL)""",
        """CREATE TABLE callers(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL COLLATE NOCASE CHECK(name <> ''),
            role TEXT NOT NULL CHECK(role IN ('admin', 'family', 'display')),
            token_sha256 TEXT NOT NULL UNIQUE,
            person_id INTEGER REFERENCES people(id),
            tv_id INTEGER REFERENCES tvs(id),
            created_at TEXT NOT NULL,
            last_used_at TEXT,
            revoked_at TEXT,
            CHECK((role = 'display') = (tv_id IS NOT NULL)),
            CHECK(role <> 'display' OR person_id IS NULL))""",
        "CREATE UNIQUE INDEX callers_live_name ON callers(name) WHERE revoked_at IS NULL",
        """CREATE TABLE secrets(
            name TEXT PRIMARY KEY,
            value BLOB NOT NULL,
            source TEXT NOT NULL CHECK(source IN ('set', 'pairing')),
            updated_at TEXT NOT NULL)""",
        """CREATE TABLE settings(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL)""",
    ):
        connection.execute(statement)


def check_house_rules(body: object) -> dict:
    """The house's calendars and rules as the calendars plug-in will read them, or ValueError. Only those two keys."""
    if not isinstance(body, dict):
        raise ValueError("the day-type rules are not an object")
    kept = {key: body[key] for key in ("calendars", "rules") if body.get(key) is not None}
    if not kept:
        raise ValueError("the day-type rules need calendars or rules")
    from .plugins import calendars
    calendars.check_config(kept)  # the checks of the plug-in
    return kept


def migration_5(connection: MigrationConnection) -> None:
    """The day-type rules and calendars of the house, in one row (#11, ADR 0016). A live deployment keeps what the
    first live display's plan already had under `calendars` and `rules`."""
    connection.execute(
        """CREATE TABLE IF NOT EXISTS daytypes(
            id INTEGER PRIMARY KEY CHECK(id = 1),
            body TEXT NOT NULL,
            updated_at TEXT NOT NULL)""")
    row = connection.execute(
        """SELECT playlists.body FROM tvs JOIN playlists ON playlists.id = tvs.playlist_id
           WHERE tvs.retired_at IS NULL ORDER BY tvs.id LIMIT 1""").fetchone()
    if row:
        try:
            plan = json.loads(row[0])
        except ValueError:
            plan = None
        kept = {key: plan[key] for key in ("calendars", "rules") if isinstance(plan, dict) and isinstance(plan.get(key), list)}
        try:
            if kept:
                check_house_rules(kept)
        except ValueError as error:  # a plan the calendars refuse: the defaults, as for a house with no row
            print(f"migration 5: the plan's day-type keys were not copied: {error}", file=sys.stderr)
            kept = {}
        if kept:
            connection.execute("INSERT OR IGNORE INTO daytypes(id, body, updated_at) VALUES (1, ?, ?)",
                               (json.dumps(kept, sort_keys=True), datetime.now(UTC).isoformat()))


def migration_6(connection: MigrationConnection) -> None:
    """Saved templates (#13): the layouts the family makes in the admin app. AUTOINCREMENT, so the id of a deleted
    template is never given again: a stale plan that names `my-3` must not point at another template."""
    connection.execute(
        """CREATE TABLE templates(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(name) BETWEEN 1 AND 60),
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL)""")


def migration_7(connection: MigrationConnection) -> None:
    """Quiet hours and the hold of a display (#83, #84): three nullable columns, nothing copied. `quiet_hours` is
    `HH:MM-HH:MM`; `hold` and `hold_until` are read by the hold slice."""
    for column in ("quiet_hours", "hold", "hold_until"):
        connection.execute(f"ALTER TABLE tvs ADD COLUMN {column} TEXT")


# The default topics, each with one fixed colour from the design tokens (--wb-tag-N), and where the five old groups of
# vault-words.json go (#17): a tag is a vault word, a topic is a heading over tags. "Family friendly" holds no tags: it
# shows the card field `family`.
TOPICS = [("Seasons", "tag-1"), ("Weather", "tag-2"), ("Occasions", "tag-3"), ("Places", "tag-4"), ("Subjects", "tag-5"),
          ("Moods", "tag-6"), ("Style", "tag-7"), ("Family friendly", "tag-8")]
OLD_GROUPS = {"Weather": "Weather", "Nature": "Subjects", "Doing": "Subjects", "Family": "Occasions", "Places": "Places"}


def migration_8(connection: MigrationConnection) -> None:
    """Topics and tags (#17): the vault's word list moves from wandbild/vault-words.json into the store, so the app can
    rename, merge and remove tags. Cards keep tag names in `words` and `also`. `vault_cards.origin` says who owns a
    card (`folder`, `app`) and `edited_at` when the app last changed it: the folder import leaves both kinds alone."""
    connection.execute(
        """CREATE TABLE topics(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(name) BETWEEN 1 AND 60),
            colour TEXT NOT NULL,
            position INTEGER NOT NULL)""")
    connection.execute(
        """CREATE TABLE tags(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE CHECK(length(name) BETWEEN 1 AND 30 AND name NOT GLOB '*[ ]*'),
            topic_id INTEGER NOT NULL REFERENCES topics(id))""")
    for position, (name, colour) in enumerate(TOPICS, start=1):
        connection.execute("INSERT INTO topics(name, colour, position) VALUES (?, ?, ?)", (name, colour, position))
    try:
        groups = json.loads(Path(__file__).with_name("vault-words.json").read_text(encoding="utf-8"))
        if not isinstance(groups, dict):
            raise ValueError("not an object of groups")
    except (OSError, ValueError) as error:  # no seed: the tags are added in the app
        print(f"migration 8: the word list was not copied: {error}", file=sys.stderr)
        groups = {}
    for group, text in groups.items():
        topic = connection.execute("SELECT id FROM topics WHERE name=?", (OLD_GROUPS.get(group, "Subjects"),)).fetchone()[0]
        for word in (text.split() if isinstance(text, str) else []):
            if len(word) <= 30:
                connection.execute("INSERT OR IGNORE INTO tags(name, topic_id) VALUES (?, ?)", (word, topic))
    connection.execute("ALTER TABLE vault_cards ADD COLUMN origin TEXT NOT NULL DEFAULT 'folder' CHECK(origin IN ('folder', 'app'))")
    connection.execute("ALTER TABLE vault_cards ADD COLUMN edited_at TEXT")


def migration_9(connection: MigrationConnection) -> None:
    """Art rules and settings, and the refresh rate (#60): the house's own in one row (the `daytypes` pattern) and a
    display's own in nullable columns. Nothing is copied; null means "the house's" (or, for `refresh`, the default of
    one picture a day). The routes and the engine read them in later slices."""
    connection.execute(
        """CREATE TABLE art(
            id INTEGER PRIMARY KEY CHECK(id = 1),
            rules TEXT NOT NULL,
            settings TEXT NOT NULL,
            updated_at TEXT NOT NULL)""")
    for column in ("art_rules", "art_settings", "refresh"):
        connection.execute(f"ALTER TABLE tvs ADD COLUMN {column} TEXT")


def migration_10(connection: MigrationConnection) -> None:
    """Art import (#18 slice 1): a job per import, one row per picture in it, and what each outside tagging call cost
    (EUR) so the monthly cap can be read. Nothing is copied; the routes and the worker read them in later slices."""
    connection.execute(
        """CREATE TABLE imports(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'upload',
            state TEXT NOT NULL DEFAULT 'queued' CHECK(state IN ('queued', 'running', 'paused', 'done', 'failed')),
            pause_reason TEXT,
            updated_at TEXT NOT NULL)""")
    connection.execute(
        """CREATE TABLE import_items(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            import_id INTEGER NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting', 'working', 'done', 'skipped', 'failed')),
            error TEXT,
            sha256 TEXT,
            card_id TEXT)""")
    connection.execute("CREATE INDEX import_items_import ON import_items(import_id, state)")
    connection.execute(
        """CREATE TABLE ai_usage(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            import_id INTEGER REFERENCES imports(id) ON DELETE SET NULL,
            tokens_in INTEGER NOT NULL CHECK(tokens_in >= 0),
            tokens_out INTEGER NOT NULL CHECK(tokens_out >= 0),
            cost REAL NOT NULL CHECK(cost >= 0))""")
    connection.execute("CREATE INDEX ai_usage_at ON ai_usage(at)")


def migration_11(connection: MigrationConnection) -> None:
    """The kinds a display may show (#415): a JSON list of card kinds on the display, like its refresh rate and apart from
    its selection rules. Null means every kind, no limit. Nothing is copied."""
    connection.execute("ALTER TABLE tvs ADD COLUMN kinds TEXT")


def read_kinds(stored: object) -> list[str] | None:
    """The kinds a display's stored `kinds` text limits it to, or None for no limit (nothing stored, all four kinds, or a value
    that is not a list of known kinds, which is then no limit and never a crash)."""
    from . import vault  # the one list of kinds; vault imports this module
    try:
        found = json.loads(stored) if isinstance(stored, str) and stored else None
    except (ValueError, RecursionError):
        return None
    if not isinstance(found, list) or not found or not all(isinstance(kind, str) and kind in vault.KINDS for kind in found) \
            or set(found) == set(vault.KINDS):
        return None
    return [kind for kind in vault.KINDS if kind in found]


def display_kinds(display_id: int | None, path: Path | None = None) -> list[str] | None:
    """The kinds a display is limited to, or None for no limit (no display, no value: see `read_kinds`)."""
    if display_id is None:
        return None
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT kinds FROM tvs WHERE id = ?", (display_id,)).fetchone()
    return read_kinds(row[0]) if row else None


def migration_12(connection: MigrationConnection) -> None:
    """Config plug-ins (#25): a data source the admin defines (address, secret name, fields) as one JSON body, with the
    plug-in's id (the slug of its name) as the key. The settings table holds values of 4096 characters at most, so it
    cannot hold a definition. Nothing is copied. The code before this one refuses a database of a newer version, so a
    rollback after the deploy restores the backup taken before it."""
    connection.execute(
        """CREATE TABLE config_plugins(
            id TEXT PRIMARY KEY,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL)""")


MIGRATIONS = [migration_1, migration_2, migration_3, migration_4, migration_5, migration_6, migration_7, migration_8, migration_9, migration_10, migration_11, migration_12]


def migrate(path: Path | None = None) -> None:
    path = path or database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as connection, connection:
        if connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise RuntimeError(f"{path} cannot use WAL")
        # Serialize schema checks and upgrades across simultaneous starts.
        connection.execute("BEGIN IMMEDIATE")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(f"Unknown database schema version {version}; latest is {len(MIGRATIONS)}")
        for number, migration in enumerate(MIGRATIONS, start=1):
            if number > version:
                migration(MigrationConnection(connection))
                connection.execute(f"PRAGMA user_version={number}")


def health() -> int:
    """The schema version, which must be the newest: a missing or unmigrated database fails the check."""
    with closing(connect()) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version != len(MIGRATIONS):
        raise RuntimeError(f"database at schema version {version}, expected {len(MIGRATIONS)}")
    return version


# --- TVs and playlists -------------------------------------------------------------------------------------------

PLAYLIST_KEYS = ("slots", "screens", "playlist")  # a stored plan may still carry `weekdays`: tolerated, not read
TV_FIELDS = ("address", "model", "adapter", "resolution")


REPO = Path(__file__).resolve().parent.parent
PAGES = "design"  # every page a screen names lives here, and is served without a token: never real family data
SCREEN_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
SCREEN_KINDS = ("screen", "art-mode", "off")  # the engine renders any other kind as a screen of ours (and fails)
STATUS_WORDS = frozenset({"off", "tv", "art", "unknown", "no-answer", "never"})  # never a screen of ours


def page_in_repo(page: str) -> Path | None:
    """The file a screen's `html` names, when it is a file in the repo's design/ folder (the renderer opens only
    those); else None."""
    try:
        pages = os.path.realpath(REPO / PAGES)
        full = os.path.realpath(os.path.join(REPO, page))  # an absolute page replaces the repo: outside design/ below
        if not full.startswith(pages + os.sep) or not os.path.isfile(full):
            return None
        return Path(full)
    except (OSError, RuntimeError, ValueError, TypeError):  # a name too long, a symlink loop, a NUL byte
        return None


def check_playlist(body: dict, connection: sqlite3.Connection | None = None) -> None:
    """The shape playlist.py reads (sample_playlist.json): every slot of every weekday resolves to a screen.
    `connection` is the caller's open one, for the saved templates a screen may name; None opens its own."""
    if not isinstance(body, dict):
        raise ValueError("playlist is not an object")
    missing = [key for key in PLAYLIST_KEYS if key not in body]
    if missing:
        raise ValueError(f"playlist lacks {', '.join(missing)}")
    monday = date(2026, 1, 5)
    try:
        if not isinstance(body["slots"], list) and not isinstance(body["slots"].get(daytype.FREE_DAY), list):
            raise ValueError("slots per day type need a list for Free day")
        if "playlist" in body and not isinstance(body["playlist"].get(daytype.FREE_DAY), dict):
            raise ValueError("playlist needs a column for Free day")
        for kind in daytype.HOUSE_TYPES:  # each day type has its own slot times, in order
            starts = [start for _, start in playlist._starts(body, monday, kind)]
            if not starts or starts != sorted(set(starts)):
                raise ValueError(f"slots of {kind} need distinct start times in ascending order")
        for screen_id, screen in body["screens"].items():
            if not SCREEN_ID.fullmatch(screen_id):
                raise ValueError(f"screen id {screen_id!r}: lower-case letters, digits and hyphens only")  # the renderer needs the page of each screen of ours
            if screen["kind"] not in SCREEN_KINDS:
                raise ValueError(f"screen {screen_id}: kind must be one of {', '.join(SCREEN_KINDS)}")
            if screen["kind"] == "screen":
                if screen_id in STATUS_WORDS:
                    raise ValueError(f"screen id {screen_id!r} is a word of the TV status")
                page, template = screen.get("html"), screen.get("template")
                if "layout" in screen:
                    raise ValueError(f"screen {screen_id}: layout files are retired; use a template")
                if [page, template].count(None) != 1:
                    raise ValueError(f"screen {screen_id} needs exactly one of html and template")
                if template is not None:
                    from . import blocks, templates
                    shape = templates.load(template, connection)  # a wrong template refuses the playlist, never a broken screen
                    templates.check_blocks(shape, screen.get("blocks"), f"screen {screen_id}")
                    if "area" in shape and screen.get("word") is not None:
                        raise ValueError(f"screen {screen_id}: a plug-in's area has no art, so no word")
                    if "area" not in shape and not (isinstance(screen.get("word"), str) and blocks.WORD.fullmatch(screen["word"])):  # an area has no art
                        raise ValueError(f"screen {screen_id}: word must be one lower-case vault word for the art")
                else:
                    if not (isinstance(page, str) and page.strip()):
                        raise ValueError(f"screen {screen_id} has no html")
                    if not page_in_repo(page):
                        raise ValueError(f"screen {screen_id}: {page} is not a page in the repo (a path under design/)")
        for kind in daytype.HOUSE_TYPES:  # every slot of every day type, and each next-day rule of the Evening
            for slot in playlist.slots_of(body, kind):
                column = playlist.column_of(body, kind)[slot["slot"]]
                if isinstance(column, dict) and daytype.FREE_DAY not in column:
                    raise ValueError(f"slot {slot['slot']} (column {kind}): the next-day map needs Free day")
                for following in (column.values() if isinstance(column, dict) else [column]):
                    if following not in body["screens"]:
                        raise ValueError(f"slot {slot['slot']} of {kind} names no screen {following}")
                    for key in ("kind", "title", "sources", "picture"):  # what playlist._screen reads
                        body["screens"][following][key]
        # `calendars`, `rules` and `children` in a stored plan are tolerated and not read: they live house-wide (#11)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
        raise ValueError(f"playlist does not resolve: {error}") from None


def check_inline(inline: object, connection: sqlite3.Connection) -> dict:
    """The `{template, blocks, word}` of a Show now (#84) checked as a plan screen is. ValueError when it fails."""
    from . import blocks, templates
    if not isinstance(inline, dict) or set(inline) - {"template", "blocks", "word"} or "template" not in inline:
        raise ValueError("inline is {template, blocks, word}")
    try:
        shape = templates.load(inline["template"], connection)
    except (templates.TemplateError, TypeError, KeyError, OSError) as error:
        raise ValueError(f"template: {error}") from None
    templates.check_blocks(shape, inline.get("blocks"), "inline")
    if "area" in shape and inline.get("word") is not None:
        raise ValueError("a plug-in's area has no art, so no word")
    if "area" not in shape and not (isinstance(inline.get("word"), str) and blocks.WORD.fullmatch(inline["word"])):
        raise ValueError("word must be one lower-case vault word for the art")
    return {"template": inline["template"], "blocks": inline.get("blocks"), "word": inline.get("word")}


def seed(data: dict, path: Path | None = None) -> None:
    """Insert or update playlists and TVs by name, all or nothing. Rows the file does not name are kept."""
    with closing(connect(path)) as connection, connection:
        if not isinstance(data, dict):
            raise ValueError("seed file is not an object")
        connection.execute("BEGIN IMMEDIATE")  # each check sees the templates its write will see (#13)
        playlists = data.get("playlists") or {}
        if not isinstance(playlists, dict):
            raise ValueError("playlists is not an object")
        for name, body in playlists.items():
            check_playlist(body, connection)
            connection.execute(
                "INSERT INTO playlists(name, body) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET body=excluded.body",
                (name, json.dumps(body, ensure_ascii=False)))
        tvs_ = data.get("tvs") or []
        if not isinstance(tvs_, list):
            raise ValueError("tvs is not a list")
        for tv in tvs_:
            if not isinstance(tv, dict):
                raise ValueError(f"TV entry is not an object: {tv!r}")
            missing = [field for field in ("name", *TV_FIELDS, "playlist") if not tv.get(field)]
            if missing:
                raise ValueError(f"TV {tv.get('name', '?')} lacks {', '.join(missing)}")
            row = connection.execute("SELECT id FROM playlists WHERE name=?", (tv["playlist"],)).fetchone()
            if row is None:
                raise ValueError(f"TV {tv['name']}: no playlist {tv['playlist']}")
            connection.execute(
                """INSERT INTO tvs(name, address, model, adapter, resolution, playlist_id) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(name) DO UPDATE SET address=excluded.address, model=excluded.model,
                   adapter=excluded.adapter, resolution=excluded.resolution, playlist_id=excluded.playlist_id,
                   retired_at=NULL""",
                (tv["name"], *(tv[field] for field in TV_FIELDS), row[0]))


def check_plan_name(name: object) -> str:
    """A plan's name: 1 to 80 characters, no control character, no slash (it is a URL segment). ValueError otherwise."""
    if not isinstance(name, str) or name != name.strip() or not 1 <= len(name) <= 80 \
            or any(ord(char) < 32 or char in "/\\" for char in name):
        raise ValueError("plan name: 1 to 80 characters, no slash, no control character, no space at either end")
    return name


def get_plan(name: str, path: Path | None = None) -> dict | None:
    """A stored plan's body by name; None when there is none."""
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT body FROM playlists WHERE name=?", (name,)).fetchone()
    return json.loads(row[0]) if row else None


def check_words(body: dict, connection: sqlite3.Connection) -> None:
    """Every template screen's art word is a tag of the house (#385): a plan that names a tag that is gone (renamed or
    removed) is refused on write, with the screen named, never saved with a word that shows nothing. ValueError."""
    known = {row[0] for row in connection.execute("SELECT name FROM tags")}
    for screen_id, screen in (body.get("screens") or {}).items():
        if isinstance(screen, dict) and screen.get("kind") == "screen" and screen.get("template") is not None \
                and screen.get("word") is not None and screen.get("word") not in known:  # a screen with no word is an area (check_playlist refuses any other)
            raise ValueError(f"screen {screen_id}: word {screen.get('word')!r} is not a tag; pick one of the Tags page")


def put_plan(name: str, body: dict, path: Path | None = None) -> None:
    """Create or replace the plan `name` after the plan check, which refuses a body playlist.py cannot read
    (ValueError). A display that uses the plan shows the new body at its next check."""
    check_plan_name(name)
    text = json.dumps(body, ensure_ascii=False, allow_nan=False)  # NaN or Infinity would be stored and never read back
    with closing(connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")  # the check and the write see the same saved templates (#13)
        check_playlist(body, connection)
        check_words(body, connection)
        connection.execute(
            "INSERT INTO playlists(name, body) VALUES (?, ?) ON CONFLICT(name) DO UPDATE SET body=excluded.body",
            (name, text))


def saved_templates(connection: sqlite3.Connection | None = None) -> list[dict]:
    """The saved templates, oldest first: `{id: "my-<n>", name, body, created_at, updated_at}`, the body as the
    template dict. A row whose body cannot be read as JSON is left out. `connection` None opens its own."""
    def read(open_connection):
        return open_connection.execute("SELECT id, name, body, created_at, updated_at FROM templates ORDER BY id").fetchall()
    if connection is None:
        with closing(connect()) as own:
            rows = read(own)
    else:
        rows = read(connection)
    found = []
    for number, name, body, created, updated in rows:
        try:
            found.append({"id": f"my-{number}", "name": name, "body": json.loads(body), "created_at": created,
                          "updated_at": updated})
        except (TypeError, ValueError):
            continue
    return found


def template_use(template_id: str, connection: sqlite3.Connection) -> list[dict]:
    """Where the template is used: plan, then screen, then the slots that show the screen, then the live displays
    that show the plan. The slots are the plan's columns as written (a day type without a column of its own shows Free day's, and is not repeated). One entry per screen: `{plan, screen, slots: [{day_type, slot}], displays: [name]}`. Templates sit
    on screens, so this is the one walk both the list of uses and a delete's rewrite follow. A plan that cannot be read
    is skipped."""
    shown = {}
    for plan_id, tv in connection.execute(
            "SELECT playlist_id, name FROM tvs WHERE playlist_id IS NOT NULL AND retired_at IS NULL ORDER BY id").fetchall():
        shown.setdefault(plan_id, []).append(tv)
    uses = []
    for plan_id, name, text in connection.execute("SELECT id, name, body FROM playlists ORDER BY id").fetchall():
        try:
            body = json.loads(text)
            for screen_id, screen in body["screens"].items():
                if not (isinstance(screen, dict) and screen.get("template") == template_id):
                    continue
                slots = []
                for kind, column in body["playlist"].items():  # the columns as written: a type without one shows Free day's
                    if not isinstance(column, dict):
                        continue  # an extra key of the plan is no column
                    for slot, cell in column.items():
                        if screen_id in (cell.values() if isinstance(cell, dict) else [cell]):
                            slots.append({"day_type": kind, "slot": slot})
                uses.append({"plan": name, "screen": screen_id, "slots": slots, "displays": list(shown.get(plan_id, []))})
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return uses


class TemplateBreaksPlans(Exception):
    """A change to a saved template that a plan using it would not survive; `used_by` is `template_use`'s list."""

    def __init__(self, used_by: list[dict]):
        super().__init__("a plan that uses this template would no longer resolve")
        self.used_by = used_by


def _saved_row(number: int, connection: sqlite3.Connection) -> dict | None:
    """The saved template `number`, or None. A row whose body is no JSON is a damaged store (sqlite3.DatabaseError)."""
    row = connection.execute("SELECT id, name, body, created_at, updated_at FROM templates WHERE id = ?",
                             (number,)).fetchone()
    if row is None:
        return None
    try:
        body = json.loads(row[2])
    except (TypeError, ValueError):
        raise sqlite3.DatabaseError(f"the body of template my-{row[0]} is not JSON") from None
    return {"id": f"my-{row[0]}", "name": row[1], "body": body, "created_at": row[3], "updated_at": row[4]}


def saved_template(template_id: str, path: Path | None = None) -> dict | None:
    """One saved template as `saved_templates` lists it, or None for an id that is no saved template."""
    from . import templates
    if not templates.SAVED.fullmatch(template_id):
        return None
    with closing(connect(path)) as connection:
        return _saved_row(int(template_id[3:]), connection)


def template_input(name: object, body: object) -> str:
    """The name, trimmed, of a template that may be saved; ValueError for a name outside 1 to 60 characters, a body
    `templates.check` refuses or a plug-in's `area` body."""
    from . import templates
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
        raise ValueError("a template's name is 1 to 60 characters")
    templates.check(body, "template")
    return name.strip()


def _name_taken(name: str, connection: sqlite3.Connection, own: int | None = None) -> bool:
    """Whether another saved template has this name, whatever its case (SQLite's NOCASE folds ASCII only)."""
    return any(other != own and existing.casefold() == name.casefold()
               for other, existing in connection.execute("SELECT id, name FROM templates"))


def add_template(name: str, body: dict, path: Path | None = None) -> dict:
    """Save a template under a new `my-<n>` id and return it as `saved_templates` lists it, plus `used_by` (empty).
    ValueError as for `template_input`, or for a name another saved template has."""
    name = template_input(name, body)
    now = datetime.now(UTC).isoformat()
    with closing(connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        if _name_taken(name, connection):
            raise ValueError(f"a template named {name!r} already exists")
        cursor = connection.execute("INSERT INTO templates(name, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
                                    (name, json.dumps(body, sort_keys=True), now, now))
        return {**_saved_row(cursor.lastrowid, connection), "used_by": []}


def change_template(template_id: str, name: str, body: dict, path: Path | None = None) -> dict:
    """Replace a saved template's name and body and return it as `add_template` does, with its `used_by` from the same
    transaction. KeyError for an id that is no saved template; ValueError as for `add_template`;
    TemplateBreaksPlans, with the row left as it was, when a plan that resolved before would not resolve now. A plan
    that was already broken for another reason is not counted."""
    from . import templates
    name = template_input(name, body)
    if not templates.SAVED.fullmatch(template_id):
        raise KeyError(template_id)
    number = int(template_id[3:])
    with closing(connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        if _saved_row(number, connection) is None:
            raise KeyError(template_id)
        if _name_taken(name, connection, number):
            raise ValueError(f"a template named {name!r} already exists")
        uses = template_use(template_id, connection)
        plans = {}
        for plan in {use["plan"] for use in uses}:
            plans[plan] = json.loads(connection.execute("SELECT body FROM playlists WHERE name = ?", (plan,)).fetchone()[0])
        before = {plan for plan, plan_body in plans.items() if _resolves(plan_body, connection)}
        connection.execute("UPDATE templates SET name = ?, body = ?, updated_at = ? WHERE id = ?",
                           (name, json.dumps(body, sort_keys=True), datetime.now(UTC).isoformat(), number))
        broken = [plan for plan in before if not _resolves(plans[plan], connection)]
        if broken:
            raise TemplateBreaksPlans([use for use in uses if use["plan"] in broken])  # the with-block rolls back
        return {**_saved_row(number, connection), "used_by": uses}


def delete_template(template_id: str, path: Path | None = None) -> list[dict]:
    """Delete a saved template and give every screen that named it the whole-screen art (`template: "art"`, no
    blocks, the same `word`), all in one transaction. Returns what changed, as `template_use` lists it (plan,
    screen, slots, displays). KeyError for an id that is no saved template. TemplateBreaksPlans, with nothing
    changed, when a plan that resolved before would fail the plan check after the rewrite, or when a plan's text
    names the id and cannot be read (it could not be rewritten). A plan that was already broken for another reason is
    rewritten all the same and does not stop the delete."""
    from . import templates
    if not templates.SAVED.fullmatch(template_id):
        raise KeyError(template_id)
    number = int(template_id[3:])
    with closing(connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute("SELECT 1 FROM templates WHERE id = ?", (number,)).fetchone() is None:
            raise KeyError(template_id)
        uses = template_use(template_id, connection)
        rewrites, failed = [], []
        for plan, text in connection.execute("SELECT name, body FROM playlists ORDER BY id").fetchall():
            try:
                body = json.loads(text)
                screens = [screen for screen in body["screens"].values()
                           if isinstance(screen, dict) and screen.get("template") == template_id]
            except (TypeError, ValueError, KeyError, AttributeError):
                if json.dumps(template_id) in text:  # it names the id and cannot be read, so it cannot be rewritten
                    failed.append({"plan": plan, "screen": None, "slots": [], "displays": []})
                continue
            if not screens:
                continue
            was_fine = _resolves(body, connection)
            for screen in screens:
                screen["template"] = "art"
                screen.pop("blocks", None)
            rewrites.append((plan, body, was_fine))
        connection.execute("DELETE FROM templates WHERE id = ?", (number,))
        for plan, body, was_fine in rewrites:
            if was_fine and not _resolves(body, connection):
                failed += [use for use in uses if use["plan"] == plan]
                continue
            connection.execute("UPDATE playlists SET body = ? WHERE name = ?",
                               (json.dumps(body, ensure_ascii=False, allow_nan=False), plan))
        if failed:
            raise TemplateBreaksPlans(failed)  # the with-block rolls the delete and every rewrite back
        return uses


def _resolves(plan_body: dict, connection: sqlite3.Connection) -> bool:
    try:
        check_playlist(plan_body, connection)
    except ValueError:
        return False
    return True


class NoSuchDisplay(Exception):
    """A display id that is not a live display."""


def display_playlist(tv_id: int, path: Path | None = None) -> dict | None:
    """The plan the live display `tv_id` shows; None when it has no plan. NoSuchDisplay for a display that does not
    exist or is retired (NoSuchDisplay)."""
    for tv in tvs(path):
        if tv["id"] == tv_id:
            return tv["playlist"]
    raise NoSuchDisplay(f"no live display {tv_id}")


def display_gate_inputs(tv_id: int | None = None, path: Path | None = None) -> tuple[list[str], dict | None]:
    """What the preview needs to replay the quiet-hours gate for a display (#15): `(windows, hold)`. `windows` is the
    window in force as the engine reads it (the display's own, else the house's `APP_QUIET_HOURS`; a value that is no
    window is ignored), as a list of zero or one text. `hold` is the display's hold while it lasts (`hold_until` in the
    future), else None; `playlist.gate` does not read it yet. Without `tv_id` it is the lowest-numbered live display
    that has a plan, the one whose plan `preview_playlist` shows; with none, the house window alone. NoSuchDisplay for
    an id that is not a live display. Reads no plan body, so a damaged plan hides nothing here."""
    from . import config_store, playlist  # these import this module
    with closing(connect(path)) as connection:
        rows = [dict(zip(("id", "quiet_hours", "hold", "hold_until", "plan"), row)) for row in connection.execute(
            "SELECT id, quiet_hours, hold, hold_until, playlist_id FROM tvs WHERE retired_at IS NULL ORDER BY id")]
    if tv_id is None:
        tv = next((row for row in rows if row["plan"] is not None), {})
    else:
        tv = next((row for row in rows if row["id"] == tv_id), None)
        if tv is None:
            raise NoSuchDisplay(f"no live display {tv_id}")
    windows = []
    for text in (tv.get("quiet_hours"), config_store.get("APP_QUIET_HOURS", path)):
        if text:
            try:
                playlist.parse_window(text)
            except ValueError:
                continue
            windows = [text]
            break
    hold = None
    try:
        if tv.get("hold") and datetime.fromisoformat(tv["hold_until"]) > datetime.now(UTC):
            hold = json.loads(tv["hold"])
    except (ValueError, TypeError):
        hold = None
    return windows, hold


def preview_playlist(path: Path | None = None) -> dict | None:
    """The playlist the preview shows: the first live TV's, else the first stored one; None when none is stored."""
    with closing(connect(path)) as connection:
        row = connection.execute(
            """SELECT body FROM playlists ORDER BY
               (SELECT MIN(tvs.id) FROM tvs WHERE tvs.playlist_id = playlists.id AND tvs.retired_at IS NULL) IS NULL,
               (SELECT MIN(tvs.id) FROM tvs WHERE tvs.playlist_id = playlists.id AND tvs.retired_at IS NULL), id
               LIMIT 1""").fetchone()
    return json.loads(row[0]) if row else None


def house_rules(path: Path | None = None) -> dict:
    """The house's calendars and day-type rules, `{"calendars": [...], "rules": [...]}`; {} when none were saved,
    which means the defaults (#11)."""
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT body FROM daytypes WHERE id = 1").fetchone()
    return json.loads(row[0]) if row else {}


def put_house_rules(body: dict, path: Path | None = None) -> None:
    """Replace the house's calendars and rules. Only those two keys are kept, after the plug-in's own checks;
    ValueError for a body it refuses."""
    body = check_house_rules(body)
    with closing(connect(path)) as connection, connection:
        connection.execute(
            """INSERT INTO daytypes(id, body, updated_at) VALUES (1, ?, ?)
               ON CONFLICT(id) DO UPDATE SET body=excluded.body, updated_at=excluded.updated_at""",
            (json.dumps(body, sort_keys=True), datetime.now(UTC).isoformat()))


def tvs(path: Path | None = None) -> list[dict]:
    """Every live TV with its playlist body, as playlist.py reads it. A retired display (#9) is left out."""
    with closing(connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT tvs.*, playlists.body AS playlist FROM tvs LEFT JOIN playlists ON playlists.id = tvs.playlist_id
               WHERE tvs.retired_at IS NULL ORDER BY tvs.id""").fetchall()
    return [dict(row, playlist=json.loads(row["playlist"]) if row["playlist"] else None) for row in rows]


# --- Pictures: only our own ids are ever deleted (ADR 0001) -----------------------------------------------------

def record_picture(tv_id: int, content_id: str, screen: str, slot: str, slot_start: str, sha256: str, file: str,
                   uploaded_at: str, path: Path | None = None) -> None:
    """Called right after an upload returns, before the select: this row is the only proof the id is ours."""
    with closing(connect(path)) as connection, connection:
        connection.execute(
            """INSERT INTO pictures(tv_id, content_id, screen, slot, slot_start, sha256, file, uploaded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(tv_id, content_id) DO UPDATE SET screen=excluded.screen, slot=excluded.slot,
               slot_start=excluded.slot_start, sha256=excluded.sha256, file=excluded.file,
               uploaded_at=excluded.uploaded_at, deleted_at=NULL""",
            (tv_id, content_id, screen, slot, slot_start, sha256, file, uploaded_at))


def own_ids(tv_id: int, path: Path | None = None) -> list[str]:
    """The ids a delete may take: pictures we uploaded to this TV and have not deleted yet."""
    with closing(connect(path)) as connection:
        return [row[0] for row in connection.execute(
            "SELECT content_id FROM pictures WHERE tv_id=? AND deleted_at IS NULL ORDER BY id", (tv_id,))]


def mark_deleted(tv_id: int, content_ids: list[str], at: str, path: Path | None = None) -> None:
    with closing(connect(path)) as connection, connection:
        connection.executemany(
            "UPDATE pictures SET deleted_at=? WHERE tv_id=? AND content_id=? AND deleted_at IS NULL",
            [(at, tv_id, content_id) for content_id in content_ids])


def picture_by_hash(tv_id: int, sha256: str, path: Path | None = None) -> str | None:
    """Our newest picture on this TV with these bytes and not deleted: the engine selects it instead of uploading."""
    with closing(connect(path)) as connection:
        row = connection.execute(
            "SELECT content_id FROM pictures WHERE tv_id=? AND sha256=? AND deleted_at IS NULL ORDER BY id DESC",
            (tv_id, sha256)).fetchone()
    return row[0] if row else None


def selected(tv_id: int, count: int = 1, path: Path | None = None) -> list[str]:
    """The content ids of the newest successful select rows, newest first, each id once: for a pull display the first
    is the current picture (the one its screen fetches) and the second the previous one."""
    found: list[str] = []
    with closing(connect(path)) as connection:
        for (content_id,) in connection.execute(
                "SELECT tv_content_id FROM log WHERE tv_id=? AND action='select' AND result='ok' "
                "AND tv_content_id IS NOT NULL ORDER BY id DESC LIMIT 200", (tv_id,)):
            if content_id not in found:
                found.append(content_id)
                if len(found) == count:
                    break
    return found


def display_adapter(tv_id: int, path: Path | None = None) -> str | None:
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT adapter FROM tvs WHERE id=?", (tv_id,)).fetchone()
    return row[0] if row else None


def picture_sha(tv_id: int, content_id: str, path: Path | None = None) -> str | None:
    """The sha256 of the bytes of one of our pictures: the ETag of a pull display's picture."""
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT sha256 FROM pictures WHERE tv_id=? AND content_id=? ORDER BY id DESC",
                                 (tv_id, content_id)).fetchone()
    return row[0] if row else None


def last_screen(tv_id: int, path: Path | None = None) -> str | None:
    """What the TV's newest check that read it showed (`off`, `tv`, `art`, a screen id), None when there is none:
    a check with no reading (`unknown`, or a quiet-hours skip that carried the earlier reading on) is no news."""
    with closing(connect(path)) as connection:
        row = connection.execute(  # the newest 200 checks only: a quiet window writes a carried-over reading each pass
            "SELECT tv_screen FROM (SELECT id, tv_screen FROM log WHERE tv_id=? AND action='check' ORDER BY id DESC LIMIT 200) "
            "WHERE tv_screen IS NOT NULL AND tv_screen != 'unknown' ORDER BY id DESC LIMIT 1", (tv_id,)).fetchone()
    return row[0] if row else None


def screen_of(tv_id: int, content_id: str | None, path: Path | None = None) -> str | None:
    """The screen id of one of our pictures (deleted or not), or None for an id we never uploaded."""
    if not content_id:
        return None
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT screen FROM pictures WHERE tv_id=? AND content_id=?",
                                 (tv_id, content_id)).fetchone()
    return row[0] if row else None


def set_hold(tv_id: int, hold: dict, until: str | datetime, path: Path | None = None) -> bool:
    """Show now (#84): `hold` replaces the plan's screen for the display until `until` (aware). One hold per display:
    a new one replaces the old. False when there is no live display of that id (retired meanwhile)."""
    end = aware(until)
    with closing(connect(path)) as connection, connection:
        return connection.execute("UPDATE tvs SET hold=?, hold_until=? WHERE id=? AND retired_at IS NULL",
                                  (json.dumps(hold, sort_keys=True), end.isoformat(), tv_id)).rowcount > 0


def clear_hold(tv_id: int, path: Path | None = None, hold: str | None = ..., until: str | None = ...) -> bool:
    """Remove a display's hold. With `hold` and `until` (the values the caller read) only that hold goes: a newer one
    written since (Show now between the engine's read and this call) stays. True when a row changed."""
    sql, args = "UPDATE tvs SET hold=NULL, hold_until=NULL WHERE id=?", [tv_id]
    if hold is not ...:
        sql += " AND hold IS ? AND hold_until IS ?"
        args += [hold, until]
    with closing(connect(path)) as connection, connection:
        return connection.execute(sql, args).rowcount > 0


def set_art_before(tv_id: int, content_id: str, path: Path | None = None) -> None:
    """The art the family had on before our picture: the way back for an Art Mode slot (ADR 0007)."""
    with closing(connect(path)) as connection, connection:
        connection.execute("UPDATE tvs SET art_before=? WHERE id=?", (content_id, tv_id))


# --- Plug-in data: each plug-in's last good data ---------------------------------------------------------------

def save_plugin(plugin: str, data: dict, fetched_at: str | datetime, path: Path | None = None) -> None:
    """Replace a plug-in's last good data; only a successful read calls this."""
    with closing(connect(path)) as connection, connection:
        connection.execute(
            "INSERT INTO plugin_data(plugin, data, fetched_at) VALUES (?, ?, ?) "
            "ON CONFLICT(plugin) DO UPDATE SET data=excluded.data, fetched_at=excluded.fetched_at",
            (plugin, json.dumps(data), aware(fetched_at).isoformat()))


def vault_cards(path: Path | None = None) -> dict[str, dict]:
    """Every vault card: card_id -> {card, sha256, imported_at, retired_at, origin, edited_at}."""
    with closing(connect(path)) as connection:
        rows = connection.execute(
            "SELECT card_id, card, sha256, imported_at, retired_at, origin, edited_at FROM vault_cards").fetchall()
    return {row[0]: {"card": _card(row[1]), "sha256": row[2], "imported_at": row[3], "retired_at": row[4],
                     "origin": row[5], "edited_at": row[6]} for row in rows}


def tag_groups(path: Path | None = None) -> dict[str, str]:
    """The word list: topic name -> its tags, separated by spaces, topics in their order (the shape of `list` in
    cards.json). A topic with no tags is there with an empty string."""
    with closing(connect(path)) as connection:
        topics = connection.execute("SELECT id, name FROM topics ORDER BY position, id").fetchall()
        tags = connection.execute("SELECT topic_id, name FROM tags ORDER BY id").fetchall()
    return {name: " ".join(tag for topic_id, tag in tags if topic_id == id) for id, name in topics}


def _card(text: str) -> dict:
    """A stored card; a damaged row reads as an empty card, which pick skips and an import replaces."""
    try:
        card = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return card if isinstance(card, dict) else {}


def save_vault_cards(rows: list[tuple[str, dict, str, str, str | None]], path: Path | None = None) -> None:
    """Writes the import's rows (card_id, card, sha256, imported_at, retired_at) in one transaction; a retired_at
    once set is never cleared."""
    with closing(connect(path)) as connection, connection:
        connection.executemany(
            "INSERT INTO vault_cards(card_id, card, sha256, imported_at, retired_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(card_id) DO UPDATE SET card=excluded.card, sha256=excluded.sha256, "
            "imported_at=excluded.imported_at, retired_at=COALESCE(vault_cards.retired_at, excluded.retired_at) "
            "WHERE vault_cards.origin = 'folder' AND vault_cards.edited_at IS NULL",  # the app's cards are the app's
            [(card_id, json.dumps(card, ensure_ascii=False), sha, at, retired) for card_id, card, sha, at, retired in rows])


def add_app_card(card_id: str, card: dict, sha256: str, at: str, path: Path | None = None) -> bool:
    """One card the app owns (origin `app`, #18). False, and nothing written, when the id or the picture's sha256 is
    already in the vault (retired cards count): a picture is in the vault once."""
    with closing(connect(path)) as connection, connection:  # one statement: two callers cannot both pass the check
        return connection.execute(
            "INSERT INTO vault_cards(card_id, card, sha256, imported_at, origin) SELECT ?, ?, ?, ?, 'app' "
            "WHERE NOT EXISTS (SELECT 1 FROM vault_cards WHERE card_id = ? OR sha256 = ?)",
            (card_id, json.dumps(card, ensure_ascii=False), sha256, at, card_id, sha256)).rowcount == 1


def plugin(plugin: str, path: Path | None = None) -> tuple[dict, datetime] | None:
    """A plug-in's last good data and when it was fetched, or None if it never was."""
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT data, fetched_at FROM plugin_data WHERE plugin=?", (plugin,)).fetchone()
    return (json.loads(row[0]), aware(row[1])) if row else None

def config_plugins(path: Path | None = None) -> list[dict]:
    """Every config plug-in, by id: `{id, body, created_at, updated_at}`. A row whose body is no JSON object is left out
    and logged, so one damaged row hides no other."""
    with closing(connect(path)) as connection:
        rows = connection.execute("SELECT id, body, created_at, updated_at FROM config_plugins ORDER BY id").fetchall()
    found = []
    for plugin_id, text, created, updated in rows:
        try:
            body = json.loads(text)
        except (TypeError, ValueError, RecursionError):
            body = None
        if isinstance(body, dict):
            found.append({"id": plugin_id, "body": body, "created_at": created, "updated_at": updated})
        else:
            logging.getLogger(__name__).warning("config plug-in %s: its stored body is no JSON object; left out", plugin_id)
    return found


def config_plugin(plugin_id: str, path: Path | None = None) -> dict | None:
    """One config plug-in as `config_plugins` lists it, or None."""
    return next((item for item in config_plugins(path) if item["id"] == plugin_id), None)


def save_config_plugin(plugin_id: str, body: dict, path: Path | None = None, *, new: bool = False, forget: bool = False) -> dict:
    """Create the config plug-in `plugin_id` or replace its body (its creation time stays); returns it as
    `config_plugin` does. The body is checked before (wandbild.plugins.configured.check), not here. `new` refuses an id
    that is taken (sqlite3.IntegrityError), so two creates cannot both win; `forget` drops what the old body fetched in
    the same transaction."""
    now = datetime.now(UTC).isoformat()
    with closing(connect(path)) as connection, connection:
        if new:
            connection.execute("INSERT INTO config_plugins(id, body, created_at, updated_at) VALUES (?, ?, ?, ?)",
                               (plugin_id, json.dumps(body, ensure_ascii=False, sort_keys=True, allow_nan=False), now, now))
            return config_plugin(plugin_id, path)
        if forget:
            connection.execute("DELETE FROM plugin_data WHERE plugin = ?", (plugin_id,))
        connection.execute(
            "INSERT INTO config_plugins(id, body, created_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET body=excluded.body, updated_at=excluded.updated_at",
            (plugin_id, json.dumps(body, ensure_ascii=False, sort_keys=True, allow_nan=False), now, now))
    return config_plugin(plugin_id, path)


def delete_config_plugin(plugin_id: str, path: Path | None = None) -> bool:
    """Remove a config plug-in and the data it fetched. False when there was none."""
    with closing(connect(path)) as connection, connection:
        if connection.execute("DELETE FROM config_plugins WHERE id = ?", (plugin_id,)).rowcount == 0:
            return False  # none by this name: a folder plug-in's data is not touched
        connection.execute("DELETE FROM plugin_data WHERE plugin = ?", (plugin_id,))
        return True


def delete_plugin_data(plugin_id: str, path: Path | None = None) -> None:
    """Forget what a plug-in last fetched (a config plug-in whose definition changed)."""
    with closing(connect(path)) as connection, connection:
        connection.execute("DELETE FROM plugin_data WHERE plugin = ?", (plugin_id,))


def plugin_places(path: Path | None = None) -> dict[str, list[str]]:
    """The plug-ins a stored plan names (#25), each with where: `plan <name>, screen <screen>` for the area of a template a
    screen uses and for a block that names a plug-in (`{"block": ..., "plugin": id}`). A plan or template that cannot be read
    names none, and hides no other."""
    from . import templates
    places: dict[str, list[str]] = {}
    areas: dict[str, str | None] = {}

    def add(name: str, where: str) -> None:
        if where not in places.setdefault(name, []):
            places[name].append(where)
    with closing(connect(path)) as connection:
        rows = connection.execute("SELECT name, body FROM playlists ORDER BY name").fetchall()
        for plan, text in rows:
            try:
                screens = list(json.loads(text)["screens"].items())
            except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
                continue  # a plan that cannot be read names none
            for screen_name, screen in screens:
                try:  # one damaged screen hides no other
                    if not isinstance(screen, dict):
                        continue
                    where = f"plan {plan}, screen {screen_name}"
                    template_id = screen.get("template")
                    if isinstance(template_id, str):
                        if template_id not in areas:
                            try:
                                areas[template_id] = templates.load(template_id, connection).get("area")
                            except (templates.TemplateError, sqlite3.DatabaseError):
                                areas[template_id] = None
                        if areas[template_id]:
                            add(areas[template_id], where)
                    columns = screen.get("blocks")
                    for column in columns if isinstance(columns, list) else ():
                        for entry in column if isinstance(column, list) else ():
                            if isinstance(entry, dict) and isinstance(entry.get("plugin"), str):
                                add(entry["plugin"], where)
                except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
                    continue
    return places


def plugins_used(path: Path | None = None) -> set[str]:
    """The names of the plug-ins a stored plan names (`plugin_places`)."""
    return set(plugin_places(path))


# --- The send and check log, and the measure --------------------------------------------------------------------

LOG_FIELDS = ("at", "tv_id", "slot", "slot_start", "day_type", "action", "screen_expected", "tv_state",
              "tv_content_id", "tv_screen", "result", "reason", "help")


def aware(value: str | datetime) -> datetime:
    """A log time: ISO-8601 with its UTC offset, so times of one slot run compare and sort."""
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"time without offset: {value}")
    return parsed


def log(path: Path | None = None, **row) -> None:
    """One row of the send and check log; help defaults to 0 (the engine's own actions are never help)."""
    unknown = set(row) - set(LOG_FIELDS)
    if unknown:
        raise TypeError(f"unknown log fields: {', '.join(sorted(unknown))}")
    for field in ("at", "slot_start"):
        if field in row:
            row[field] = aware(row[field]).isoformat()
    row.setdefault("help", 0)
    with closing(connect(path)) as connection, connection:
        connection.execute(f"INSERT INTO log({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                           [int(value) if isinstance(value, bool) else value for value in row.values()])


def readable(row) -> bool:
    try:
        aware(row["at"]), aware(row["slot_start"])
    except (TypeError, ValueError):
        return False
    return True


# --- TV status for the app's bar: read from the log alone, never from the TV ------------------------------

STATUS_PAGE = 500  # check rows read at a time, going back to where the current run began
STATUS_LIMIT = 10_000  # at most this many check rows back (about a week at 60 s): every request stays bounded
ANSWERED = ("off", "art", "tv")  # tv_state values of a read the TV answered


def _shown(row) -> str:
    """What one check row says the TV showed: off, tv, art, a screen id of ours, unknown (the TV's state could not be
    read: unpaired, a timeout or a state the adapter does not know), or no-answer (the check failed: the read, or an
    earlier step of that pass)."""
    return row["tv_screen"] or "no-answer"


def gave_up_slot(tv_id: int, path: Path | None = None) -> str | None:
    """The slot of the TV's newest give-up row ("unknown" for one that could not be worked out, else its start), so a
    restarted engine writes no second give-up row for the same failing run. None once a later check was ok
    or skipped: that run is over."""
    with closing(connect(path)) as connection:
        found = connection.execute("SELECT id, slot, slot_start FROM log WHERE tv_id=? AND action='give-up' "
                                   "ORDER BY id DESC LIMIT 1", (tv_id,)).fetchone()
        if found is None or connection.execute(
                "SELECT 1 FROM log WHERE tv_id=? AND action='check' AND result IN ('ok', 'skipped') AND id>? LIMIT 1",
                (tv_id, found[0])).fetchone():
            return None
    if found[1] == "unknown":
        return "unknown"
    try:
        return aware(found[2]).isoformat()
    except (TypeError, ValueError):  # an unreadable time: as if there were no give-up row
        return None


def first_failure(tv_id: int, slot: str, slot_start: str, path: Path | None = None) -> datetime | None:
    """When the TV's current failing run in this slot began: the first failed or wrong check of the slot after its
    last ok or skipped one, so the give-up time counts across a restart. For the slot "unknown" (no slot could
    be worked out, each pass its own start) the run is the TV's newest checks without a slot. Rows whose time cannot
    be read are skipped."""
    with closing(connect(path)) as connection:
        if slot == "unknown":
            rows = connection.execute("SELECT at, result, slot FROM log WHERE tv_id=? AND action='check' "
                                      "ORDER BY id DESC LIMIT 2000", (tv_id,)).fetchall()
        else:
            rows = connection.execute(
                "SELECT at, result, slot FROM log WHERE tv_id=? AND action='check' AND slot=? AND slot_start=? "
                "ORDER BY id DESC LIMIT 2000", (tv_id, slot, slot_start)).fetchall()
    first = None
    for at, result, row_slot in rows:
        if result in ("ok", "skipped") or row_slot != slot:
            break
        if result in ("failed", "mismatch"):
            try:
                first = aware(at)
            except (TypeError, ValueError):
                continue
    return first


def mismatch_since(tv_id: int, path: Path | None = None) -> datetime | None:
    """When the TV's newest run of mismatch checks began; None when the newest check is no mismatch. Any other
    check result ends the run: a normal-TV check is skipped, so normal TV never counts. Unreadable times are skipped."""
    with closing(connect(path)) as connection:
        rows = connection.execute("SELECT at, result FROM log WHERE tv_id=? AND action='check' "
                                  "ORDER BY id DESC LIMIT 2000", (tv_id,)).fetchall()
    first = None
    for at, result in rows:
        if result != "mismatch":
            break
        try:
            first = aware(at)
        except (TypeError, ValueError):
            continue
    return first


def give_up_since(tv_id: int, path: Path | None = None) -> datetime | None:
    """For a give-up run that has not recovered: when that run's first failure was, else the give-up row's
    time. None when there is no open give-up."""
    if gave_up_slot(tv_id, path) is None:
        return None
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT at, slot, slot_start FROM log WHERE tv_id=? AND action='give-up' "
                                 "ORDER BY id DESC LIMIT 1", (tv_id,)).fetchone()
    try:
        return first_failure(tv_id, row[1], row[2], path) or aware(row[0])
    except (TypeError, ValueError):
        return None


def first_check(tv_id: int, path: Path | None = None) -> datetime | None:
    """The TV's oldest readable check (since when a TV that never answered has not answered)."""
    with closing(connect(path)) as connection:
        rows = connection.execute("SELECT at FROM log WHERE tv_id=? AND action='check' ORDER BY id LIMIT 50",
                                  (tv_id,)).fetchall()
    for (at,) in rows:
        try:
            return aware(at)
        except (TypeError, ValueError):
            continue
    return None


def tv_status(tv_id: int, now: datetime, stale_after: float, path: Path | None = None) -> dict:
    """The TV's newest check, since when it shows that, when it last answered and whether that matches the playlist.
    `now` is only the clock for `stale`: true when the newest check is older than stale_after seconds (the engine is
    not checking); then nothing is current. `picture` is the content id of our picture only while the TV shows one
    of our screens. Rows whose time cannot be read are skipped. At most STATUS_LIMIT check rows are read back, so a
    state older than that shows the oldest of them as `since`, and an older answer as no answer."""
    with closing(connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        query = """SELECT id, at, tv_content_id, tv_screen, result, screen_expected, reason FROM log
                   WHERE tv_id=? AND action='check' AND id<? ORDER BY id DESC LIMIT ?"""
        newest = shown = since = None
        before, read, top = 2 ** 63 - 1, 0, 0
        while read < STATUS_LIMIT:
            size = min(STATUS_PAGE, STATUS_LIMIT - read)
            rows = connection.execute(query, (tv_id, before, size)).fetchall()
            read += len(rows)
            top = top or (rows[0]["id"] if rows else 0)  # rows written after this are not part of this answer
            for row in rows:
                if not readable({"at": row["at"], "slot_start": row["at"]}):
                    continue
                if newest is None:
                    newest, shown = row, _shown(row)
                elif _shown(row) != shown:
                    break
                since = row["at"]
            else:
                if len(rows) == size and read < STATUS_LIMIT:  # a short page was the last
                    before = rows[-1]["id"]
                    continue
            break
        floor = connection.execute(  # the oldest of the newest STATUS_LIMIT checks: the window for the answer too
            "SELECT id FROM log WHERE tv_id=? AND action='check' AND id<=? ORDER BY id DESC LIMIT 1 OFFSET ?",
            (tv_id, top, STATUS_LIMIT - 1)).fetchone()
        oldest = floor[0] if floor else 0
        answers = connection.execute(
            f"""SELECT at FROM log WHERE tv_id=? AND action='check' AND id>=? AND id<=?
                AND tv_state IN ({', '.join('?' * len(ANSWERED))}) ORDER BY id DESC""", (tv_id, oldest, top, *ANSWERED))
        answer = next((row[0] for row in answers if readable({"at": row[0], "slot_start": row[0]})), None)
    if newest is None:
        return {"shown": "never", "since": None, "checked_at": None, "last_answer": answer, "stale": False,
                "mismatch": False, "screen_expected": None, "picture": None, "result": None, "reason": None}
    stale = (aware(now) - aware(newest["at"])).total_seconds() > stale_after
    ours = shown not in STATUS_WORDS
    return {"shown": shown, "since": aware(since).isoformat(), "checked_at": aware(newest["at"]).isoformat(),
            "last_answer": aware(answer).isoformat() if answer else None, "stale": stale,
            "mismatch": newest["result"] == "mismatch", "screen_expected": newest["screen_expected"],
            "result": newest["result"], "reason": newest["reason"],
            "picture": newest["tv_content_id"] if ours and not stale else None}


def log_rows(tv_id: int, *, limit: int = 100, before: int | None = None, path: Path | None = None) -> list[dict]:
    """The display's log rows, newest first; `before` is a row id (only older rows)."""
    with closing(connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT id, " + ", ".join(LOG_FIELDS) + " FROM log WHERE tv_id=? AND id<? ORDER BY id DESC LIMIT ?",
            (tv_id, before if before is not None else 2 ** 63 - 1, limit)).fetchall()
    return [dict(row) for row in rows]


def tv_names(path: Path | None = None) -> list[dict]:
    """Every live TV's id, name and plan name (None without one), without the playlist body (a broken playlist body
    never hides the status bar)."""
    with closing(connect(path)) as connection:
        return [{"id": row[0], "name": row[1], "plan": row[2]} for row in connection.execute(
            """SELECT tvs.id, tvs.name, playlists.name FROM tvs LEFT JOIN playlists ON playlists.id = tvs.playlist_id
               WHERE tvs.retired_at IS NULL ORDER BY tvs.id""")]


def picture_files(path: Path | None = None) -> set[str]:
    """The rendered files that stay (#77): those of the pictures still on a TV (not marked deleted), the newest picture row of
    each TV and the pictures the bar can show for a TV: the one its newest check row names (the bar's own) and the one its newest
    successful select named. The file of any other row marked deleted is tidied like any other old picture of its screen.
    The log is read per TV, newest first and bounded, never scanned whole."""
    with closing(connect(path)) as connection:
        rows = connection.execute(
            "SELECT file FROM pictures WHERE deleted_at IS NULL "
            "UNION SELECT file FROM pictures WHERE id IN (SELECT MAX(id) FROM pictures GROUP BY tv_id)").fetchall()
        files = {row[0] for row in rows if row[0]}
        for (tv_id,) in connection.execute("SELECT DISTINCT tv_id FROM pictures").fetchall():
            wanted = {"check", "select"}
            for action, result, content_id in connection.execute(
                    "SELECT action, result, tv_content_id FROM log WHERE tv_id=? AND tv_content_id IS NOT NULL "
                    "AND action IN ('check', 'select') ORDER BY id DESC LIMIT 200", (tv_id,)):
                if action in wanted and (action == "check" or result == "ok"):
                    wanted.discard(action)
                    for (file,) in connection.execute("SELECT file FROM pictures WHERE tv_id=? AND content_id=?",
                                                      (tv_id, content_id)):
                        if file:
                            files.add(file)
                if not wanted:
                    break
        return files


def live_picture_files(path: Path | None = None) -> set[str]:
    """The files of the pictures still on a TV (not marked deleted)."""
    with closing(connect(path)) as connection:
        return {row[0] for row in connection.execute("SELECT DISTINCT file FROM pictures WHERE deleted_at IS NULL")
                if row[0]}


def picture_file(tv_id: int, content_id: str, path: Path | None = None) -> Path | None:
    """The rendered file of one of our pictures, only if it lies under APP_STATE/pictures and still exists."""
    with closing(connect(path)) as connection:
        row = connection.execute("SELECT file FROM pictures WHERE tv_id=? AND content_id=? ORDER BY id DESC",
                                 (tv_id, content_id)).fetchone()
    if not row or not row[0]:
        return None
    try:
        folder, file = (state_dir() / "pictures").resolve(), Path(row[0]).resolve()
        return file if file.is_relative_to(folder) and file.is_file() else None
    except (OSError, RuntimeError, ValueError):  # a symlink loop, a permission error, a broken path
        return None


def measure(day: date, tv_id: int, path: Path | None = None) -> dict | None:
    """One school day's Early slot, read from the log alone: on_time, skipped_normal_tv, late or missed, and help.

    Rows belong to a slot run by their slot and slot_start, so "before the slot ends" means "logged in this run".
    The first rule that holds wins: on_time (a check row showing the expected screen by start + 5 minutes),
    skipped_normal_tv (a normal-TV skip in those 5 minutes), late (shown later in the slot), missed.
    None when the log holds no row of that day's Early slot (the engine did not run, or it is not a school day), or
    when the quiet hours held the slot back (a quiet skip within those 5 minutes and no screen shown by then): the
    caller (#42) decides how such a day counts, as it decides whether a normal-TV skip counts.
    """
    with closing(connect(path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT * FROM log WHERE tv_id=? AND slot=? AND day_type=? AND substr(slot_start, 1, 10)=?
               ORDER BY id""", (tv_id, MEASURED_SLOT, MEASURED_DAY_TYPE, day.isoformat())).fetchall()
    rows = [row for row in rows if readable(row)]  # a row written outside log() never stops the measure
    if not rows:
        return None
    start = aware(rows[0]["slot_start"])
    deadline = start + ON_TIME
    shown = sorted(aware(row["at"]) for row in rows
                   if row["action"] == "check" and row["tv_screen"] is not None and not is_quiet(row["reason"])
                   and row["tv_screen"] == row["screen_expected"] and aware(row["at"]) >= start)  # a quiet skip reads nothing
    if shown and shown[0] <= deadline:
        result = "on_time"
    elif any(row["action"] == "skip" and row["reason"] == NORMAL_TV
             and start <= aware(row["at"]) <= deadline for row in rows):
        result = "skipped_normal_tv"
    elif shown:
        result = "late"
    else:
        result = "missed"
    if result in ("late", "missed") and any(row["action"] == "check" and is_quiet(row["reason"])
                                            and aware(row["at"]) <= deadline for row in rows):
        return None  # the quiet hours held the slot back at its start: neither shown nor missed (#265)
    return {"result": result, "help": any(row["help"] for row in rows)}


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    if arguments[:1] == ["caller"]:
        from . import callers  # imports this module, so only here
        return callers.main(arguments[1:])
    parser = argparse.ArgumentParser(prog="python -m wandbild.store", description="Wandbild store commands.")
    commands = parser.add_subparsers(dest="command", required=True)
    seed_command = commands.add_parser("seed", help="insert or update TVs and playlists from a JSON file")
    seed_command.add_argument("file", type=Path)
    commands.add_parser("caller", help="manage API callers: add, revoke, list (python -m wandbild.store caller -h)")
    args = parser.parse_args(arguments)
    try:
        data = json.loads(args.file.read_text(encoding="utf-8"))
        migrate()
        seed(data)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:  # JSONDecodeError is a ValueError
        print(f"seed failed, no TV or playlist written: {error}", file=sys.stderr)
        return 1
    print(f"seeded {database_path()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
