"""Re-tagging the vault (#472 slice 2): the AI looks again at pictures already in the vault, for some tags only.

A re-tag is one `imports` row with `source = 'retag'` and one item per card (the item's `name` is the card id), so the
job rows, the pause reasons (`cap`, `key`, `provider`, `not_set`, `no_price`, and `stopped`), resume, the single worker
and the monthly cap are the import's own (`imports.py`); `imports._run` hands such a job to `run` here. The tags to ask
about and the mode live beside the job, in `APP_STATE/imports/<id>/retag.json`, so a killed run resumes with the same
question.

What a run may write: `words`, `also` and `ai_tags` of a card, nothing else (not the family, title, kind, framing or the
review state). A picture the provider cannot answer for stays exactly as it was and is listed as failed. Each picture goes
through `tagging.propose`, which sends the same 1024 px EXIF-free JPEG as the import, and nothing but the fixed prompt
and the tag list with it.

`ai_tags` is the card's record of the tags the AI set: the import writes it, a re-tag keeps it, a hand edit trims it. A card
from before the record has none, and its tags count as the owner's: "replace" removes only tags that are in `ai_tags`,
were asked about in this run and no longer fit; the owner's tags are never removed, in either mode."""
import json
import logging
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import ai, cards, config_store, imports, store, tagging, vault

log = logging.getLogger(__name__)
PARAMS = "retag.json"
MODES = ("add", "replace")
MAX_CARDS = 20000


class NotStoppable(Exception):
    """The re-tag was not queued or running when the stop reached it (it finished, paused or was stopped first)."""


class Busy(Exception):
    """A re-tag is already queued, running or paused: one at a time."""


def mode(path: Path | None = None) -> str:
    """The setting for the AI's earlier tags: `add` (only add, never remove) unless the owner chose `replace`."""
    found = config_store.get(config_store.RETAG_MODE, path)
    return found if found in MODES else "add"


def last(path: Path | None = None) -> int | None:
    """The id of the newest tag the last finished re-tag covered, or None before there was one."""
    try:
        found = json.loads(config_store.get(config_store.RETAG_LAST, path) or "null")
    except ValueError:
        return None
    tag = found.get("tag_id") if isinstance(found, dict) else None
    return tag if isinstance(tag, int) and not isinstance(tag, bool) and tag > 0 else None


def last_at(path: Path | None = None) -> str | None:
    """When the last finished re-tag ended (the time saved with its marker), or None."""
    try:
        found = json.loads(config_store.get(config_store.RETAG_LAST, path) or "null")
    except ValueError:
        return None
    at = found.get("at") if isinstance(found, dict) else None
    return at if isinstance(at, str) else None


def all_tags(path: Path | None = None) -> list[dict]:
    """Every tag as `{id, name}`, oldest first. Tag ids only grow, so a higher id is a newer tag."""
    with closing(store.connect(path)) as connection:
        return [{"id": row[0], "name": row[1]} for row in connection.execute("SELECT id, name FROM tags ORDER BY id")]


def new_tags(path: Path | None = None) -> list[dict]:
    """The tags added since the last finished re-tag. Before the first run there is no baseline: none are new, and the
    owner picks the tags to ask about."""
    since = last(path)
    return [] if since is None else [tag for tag in all_tags(path) if tag["id"] > since]


def live_cards(path: Path | None = None) -> list[str]:
    """The ids of the pictures in the vault that are not retired."""
    return sorted(card_id for card_id, row in store.vault_cards(path).items() if not row["retired_at"])


def marker_for(tags: list[str], path: Path | None = None) -> int | None:
    """The marker a run for `tags` over the whole vault saves when it finishes: the newest tag id, when `tags` holds every
    tag newer than the last run (an unticked new tag stays new); else None."""
    found = all_tags(path)
    if not found:
        return None
    since = last(path)
    missing = [tag for tag in found if since is not None and tag["id"] > since and tag["name"] not in tags]
    return None if missing else found[-1]["id"]


def unfinished(path: Path | None = None) -> int | None:
    """The id of the re-tag that is queued, running or paused, else None."""
    with closing(store.connect(path)) as connection:
        row = connection.execute("SELECT id FROM imports WHERE source = 'retag' AND state IN ('queued', 'running', 'paused') "
                                 "ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def begin(card_ids: list[str] | None, tags: list[str], *, marker: int | None = None, how: str | None = None,
          state: Path | None = None, path: Path | None = None, now: datetime | None = None) -> int:
    """A re-tag of `card_ids` for `tags`, queued: the AI is asked, per picture, which of these tags fit. `how` is `add` or
    `replace` (default: the setting); `card_ids` None is every picture in the vault; `marker` is the newest tag id this run covers, kept as the last re-tag when the run
    finishes. `imports.Refused` for a bad list, an unknown tag or a card that is not in the vault; `Busy` while another
    re-tag is open."""
    everything = card_ids is None
    if everything:
        card_ids = live_cards(path)  # read here, so a picture retired a moment ago is not asked for
    if not isinstance(card_ids, list) or not card_ids or len(card_ids) > MAX_CARDS or not all(isinstance(c, str) and c for c in card_ids):
        raise imports.Refused("there is no picture to re-tag")
    if not isinstance(tags, list) or not tags or not all(isinstance(t, str) for t in tags):
        raise imports.Refused("there is no tag to ask about")
    how = how or mode(path)
    if how not in MODES:
        raise imports.Refused("re-tagging is add or replace")
    known = set(tagging.known_words(path))
    unknown = sorted(set(tags) - known)
    if unknown:
        raise imports.Refused(f"not in the tag list: {', '.join(unknown[:10])}")
    wanted = list(dict.fromkeys(card_ids))
    rows = store.vault_cards(path)
    missing = [c for c in wanted if c not in rows or rows[c]["retired_at"]]
    if missing:
        raise imports.Refused(f"not a picture in the vault: {', '.join(missing[:5])}")
    if unfinished(path) is not None:
        raise Busy()
    job = imports.begin("retag", path=path, now=now, staging=True)
    try:
        if _older_open(job, path):  # two starts at once: the later one gives way
            raise Busy()
        for card_id in wanted:
            item = imports._item(job, card_id, None, path)
            imports._mark(item, "waiting", path, card_id=card_id)
        place = imports._home(job, state)
        place.mkdir(parents=True, exist_ok=True)
        part = place / (PARAMS + ".part")
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as out:
            json.dump({"tags": list(dict.fromkeys(tags)), "mode": how, "marker": marker}, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, place / PARAMS)
        imports.queue(job, path=path, now=now)
    except BaseException:
        imports.discard(job, state=state, path=path)
        raise
    return job


def _older_open(job: int, path: Path | None) -> bool:
    with closing(store.connect(path)) as connection:
        return connection.execute("SELECT 1 FROM imports WHERE source = 'retag' AND id < ? AND state IN ('queued', 'running', 'paused')",
                                  (job,)).fetchone() is not None


def stop(import_id: int, *, path: Path | None = None, now: datetime | None = None) -> dict | None:
    """Pause a queued or running re-tag for the reason `stopped`; the picture being asked about finishes first. Resume is the
    import's own. None for an unknown id; `NotStoppable` when the job is not a queued or running re-tag at that moment."""
    found = imports.status(import_id, path=path)
    if found is None:
        return None
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        changed = connection.execute("UPDATE imports SET state = 'paused', pause_reason = 'stopped', updated_at = ? "
                                     "WHERE id = ? AND source = 'retag' AND state IN ('queued', 'running')", (stamp, int(import_id))).rowcount
    if not changed:
        raise NotStoppable()
    return imports.status(import_id, path=path)


def _params(import_id: int, state: Path | None) -> dict | None:
    try:
        found = json.loads((imports._home(import_id, state) / PARAMS).read_text())
    except (OSError, ValueError):
        return None
    ok = isinstance(found, dict) and isinstance(found.get("tags"), list) and found["tags"] \
        and all(isinstance(tag, str) for tag in found["tags"]) and found.get("mode") in MODES
    return found if ok else None


def _state(import_id: int, path: Path | None) -> str:
    with closing(store.connect(path)) as connection:
        row = connection.execute("SELECT state FROM imports WHERE id = ?", (import_id,)).fetchone()
    return row[0] if row else "failed"


def _to(import_id: int, state: str, reason: str | None, path: Path | None, now: datetime | None) -> bool:
    """A state change that never overwrites a stop: False when the job was stopped (or is gone) meanwhile."""
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("UPDATE imports SET state = ?, pause_reason = ?, updated_at = ? "
                                  "WHERE id = ? AND NOT (state = 'paused' AND pause_reason = 'stopped')",
                                  (state, reason, stamp, import_id)).rowcount > 0


def _start(import_id: int, path: Path | None, now: datetime | None) -> bool:
    """`running` for a job that is queued or running, in one statement; False when a stop or something else got there first."""
    stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
    with closing(store.connect(path)) as connection, connection:
        return connection.execute("UPDATE imports SET state = 'running', pause_reason = NULL, updated_at = ? "
                                  "WHERE id = ? AND state IN ('queued', 'running')", (stamp, import_id)).rowcount > 0


def decide(card: dict, asked: list[str], fit: list[str], how: str) -> tuple[list[str], list[str], list[str]] | None:
    """`(words, also, ai_tags)` the card gets from the answer, or None when nothing changes. `fit` is what the AI said fits
    out of `asked`. A tag the card already has stays where it is; a new one goes to `words`. With `replace`, a tag in the
    card's `ai_tags` that was asked about and no longer fits is taken off, unless that would leave the card without a tag
    in `words`; the owner's tags are never taken off."""
    words, also = list(card.get("words") or []), list(card.get("also") or [])
    have = set(words) | set(also)
    recorded = [tag for tag in card.get("ai_tags") or [] if isinstance(tag, str) and tag in have]
    added = [tag for tag in dict.fromkeys(fit) if tag in asked and tag not in have]
    dropped = set()
    if how == "replace":
        dropped = {tag for tag in recorded if tag in asked and tag not in fit}
        if not [tag for tag in words + added if tag not in dropped]:
            dropped = set()
    new_words = [tag for tag in words + added if tag not in dropped]
    new_also = [tag for tag in also if tag not in dropped]
    new_ai = [tag for tag in recorded if tag not in dropped] + [tag for tag in added if tag not in recorded]
    if not added and not dropped:
        return None
    return new_words, new_also, new_ai


def _apply(card_id: str, asked: list[str], fit: list[str], how: str, path: Path | None, now: datetime | None) -> list[str] | None:
    """Write the answer to the card; the tags it got, or None when nothing was written (a card only losing tags gives `[]`). The card is read and written in one write transaction, so a
    change made meanwhile (by hand, a rename) is part of what is decided on and is never overwritten. A busy vault or a
    card changed meanwhile is tried again a few times before the picture counts as failed."""
    for attempt in range(4):
        try:
            with closing(store.connect(path)) as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    row = connection.execute("SELECT card, retired_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
                    if row is None or row[1]:
                        raise imports.Refused("the picture is no longer in the vault")
                    result = decide(store._card(row[0]), asked, fit, how)
                    if result is None:
                        connection.rollback()
                        return None
                    words, also, ai_tags = result
                    before = store._card(row[0])
                    got = [tag for tag in words + also if tag not in (before.get("words") or []) + (before.get("also") or [])]
                    cards.change(card_id, {"words": words, "also": also}, connection, now, ai_tags=ai_tags)
                    connection.commit()
                    return got
                except BaseException:
                    if connection.in_transaction:
                        connection.rollback()
                    raise
        except cards.CardsError as error:
            if error.status == 409 and attempt < 3:
                continue
            raise imports.Refused(str(error)) from None
        except sqlite3.OperationalError as error:
            if ("locked" in str(error) or "busy" in str(error)) and attempt < 3:
                continue
            raise
    return None


def run(import_id: int, *, state: Path | None = None, path: Path | None = None, transport=None,
        now: datetime | None = None) -> dict:
    """Work through the re-tag's waiting pictures, one provider call each, and return `imports.status`. It ends `done`, or
    `paused` with `key`, `cap`, `provider`, `not_set`, `no_price` (as the import) or `stopped` (`stop`). `imports.resume`
    continues it; the next picture is asked about, never one already answered."""
    if not imports._running.acquire(blocking=False):
        return imports.status(import_id, path=path)
    try:
        return _run(int(import_id), state, path, transport, now)
    finally:
        imports._running.release()


def _run(import_id: int, state: Path | None, path: Path | None, transport, now: datetime | None) -> dict:
    params = _params(import_id, state)
    if params is None:
        with closing(store.connect(path)) as connection, connection:
            connection.execute("UPDATE import_items SET state = 'failed', error = 'the re-tag lost its question' "
                               "WHERE import_id = ? AND state IN ('waiting', 'working')", (import_id,))
        _to(import_id, "done", None, path, now)
        return imports.status(import_id, path=path)
    with closing(store.connect(path)) as connection:
        todo = connection.execute("SELECT id, COALESCE(card_id, name) FROM import_items WHERE import_id = ? AND state IN ('waiting', 'working') "
                                  "ORDER BY id", (import_id,)).fetchall()
    asked, how = params["tags"], params["mode"]
    cfg = None
    if todo:
        try:
            cfg = tagging.config(path)
        except tagging.KeyRefused:
            _to(import_id, "paused", "key", path, now)
            return imports.status(import_id, path=path)
        except tagging.Unpriced:
            _to(import_id, "paused", "not_set", path, now)
            return imports.status(import_id, path=path)
        if not tagging.priced(cfg):
            _to(import_id, "paused", "no_price", path, now)
            return imports.status(import_id, path=path)
    if not _start(import_id, path, now):
        return imports.status(import_id, path=path)
    folder = vault.vault_folder()
    for item, card_id in todo:
        if _state(import_id, path) != "running":  # stopped between two pictures
            return imports.status(import_id, path=path)
        imports._mark(item, "working", path)
        try:
            if _state(import_id, path) != "running":  # stopped while the picture was being looked up
                imports._mark(item, "waiting", path)
                return imports.status(import_id, path=path)
            clock = now or datetime.now(timezone.utc)
            if ai.spend(ai.month_of(clock), path) + ai.estimate(path) > ai.cap(path):
                raise tagging.CapReached()
            with closing(store.connect(path)) as connection:
                found = connection.execute("SELECT card, origin, sha256, retired_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
            if found is None or found[3]:
                raise imports.Refused("the picture is no longer in the vault")
            picture = vault._usable({"card": store._card(found[0]), "origin": found[1], "sha256": found[2]}, folder)
            if picture is None:
                raise imports.Refused("the picture file is missing")

            def record(usage, clock=clock):
                ai.record(clock, usage["tokens_in"], usage["tokens_out"], usage["cost"], import_id, path)
            answer = tagging.propose(imports._read(picture), cfg, asked, transport=transport, record=record, retag=True)
            changed = _apply(card_id, asked, [*answer["words"], *answer["also"]], how, path, now)
            if changed:
                _tally(import_id, params, changed, state)
        except tagging.CapReached:
            imports._mark(item, "waiting", path)
            _to(import_id, "paused", "cap", path, now)
            return imports.status(import_id, path=path)
        except tagging.KeyRefused:
            imports._mark(item, "waiting", path)
            _to(import_id, "paused", "key", path, now)
            return imports.status(import_id, path=path)
        except (tagging.Transient, tagging.Unpriced):
            imports._mark(item, "waiting", path)
            _to(import_id, "paused", "provider", path, now)
            return imports.status(import_id, path=path)
        except (tagging.BadAnswer, imports.Refused) as error:
            imports._mark(item, "failed", path, error=str(error)[:200])
            continue
        except Exception:  # noqa: BLE001 - one picture must never leave the job `running`, nor be asked about again and again
            log.exception("re-tag %s card %s failed", import_id, card_id)
            imports._mark(item, "failed", path, error="the picture could not be re-tagged")
            continue
        imports._mark(item, "done" if changed is not None else "skipped", path, error=None)
    if _state(import_id, path) != "running":
        return imports.status(import_id, path=path)
    _finish(import_id, params, state, path, now)
    return imports.status(import_id, path=path)


def _tally(import_id: int, params: dict, got: list[str], state: Path | None) -> None:
    """Count the tags a run has added, per tag, in the question's file (for the progress line). Best effort."""
    if not isinstance(params.get("added"), dict):
        params["added"] = {}
    added = params["added"]
    for tag in got:
        added[tag] = added.get(tag, 0) + 1
    try:
        place = imports._home(import_id, state)
        part = place / (PARAMS + ".part")
        descriptor = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as out:
            json.dump(params, out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, place / PARAMS)
    except OSError:
        log.warning("re-tag %s: the tally was not saved", import_id)


def details(import_id: int, *, state: Path | None = None) -> dict | None:
    """What a re-tag asked and did, for its status: `{tags, mode, added: {tag: pictures}}`; None when the file is gone."""
    found = _params(import_id, state)
    if found is None:
        return None
    added = found.get("added")
    clean = {tag: n for tag, n in added.items() if isinstance(tag, str) and isinstance(n, int)} if isinstance(added, dict) else {}
    return {"tags": found["tags"], "mode": found["mode"], "added": clean}


def _finish(import_id: int, params: dict, state: Path | None, path: Path | None, now: datetime | None) -> None:
    """The run is over: the newest covered tag becomes the marker for the next run. The question's file stays: it holds what
    the run asked and added, which its status shows. A run that was stopped meanwhile is not finished."""
    if not _to(import_id, "done", None, path, now):
        return
    marker = params.get("marker")
    if isinstance(marker, int) and not isinstance(marker, bool) and marker > 0:
        stamp = (now or datetime.now(timezone.utc)).astimezone().isoformat()
        try:
            config_store.put_setting(config_store.RETAG_LAST, json.dumps({"tag_id": marker, "at": stamp}), path)
        except Exception:  # noqa: BLE001 - the pictures are done; the marker is retried by the next run's own list
            log.exception("re-tag %s: the marker was not saved", import_id)
