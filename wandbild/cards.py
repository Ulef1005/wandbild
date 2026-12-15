"""The vault's cards as the admin app lists and edits them (#20, slice 1): one listing and one writer, on `vault_cards`.

`listing` filters the cards that are not retired by tag, kind and the check-first state; `counts` says how many cards
each tag has and marks a thin one `few`; `edit` changes several cards at once (add or remove a tag, set the kind, set
`family`) in the caller's transaction and stamps `edited_at`, so the folder import leaves an edited card alone. The
routes (slice 2) and later slices (#19, #21) reuse both. A card id is text here, as `vault_cards.card_id` holds it:
the `pictures` table holds the TV's uploads.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import store, vault

FEW = 5  # a tag with fewer pictures is marked few
FAMILY = ("ok", "ask", "no")  # what a person may set; `template` and `retired` are not set here
CHANGES = ("add_tags", "remove_tags", "kind", "family", "review", "drawn_by")
DECISIONS = ("keep", "refuse", "bring_back")


class CardsError(ValueError):
    """The change cannot be made; the message names what is wrong, and nothing was written. `status` is the HTTP status
    a route answers: 422 for a value that is not allowed, 404 for a card that is not there, 409 for a vault busy or
    changed meanwhile (try again)."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def _summary(card_id: str, row: dict) -> dict:
    card = row["card"]
    return {"card_id": card_id, "title": str(card.get("title") or ""), "words": list(card.get("words") or []),
            "also": list(card.get("also") or []), "kind": card.get("kind") or None, "family": card.get("family"),
            "places": card.get("places"), "artist": str(card.get("artist") or ""), "private": bool(card.get("private")), "origin": row["origin"],
            "framing": card.get("framing"), "focus": card.get("focus"), "w": card.get("w"), "h": card.get("h")}


def listing(tag: str | None = None, kind: str | None = None, review: bool = False, path: Path | None = None) -> list[dict]:
    """The cards that are not retired and shaped as check_card wants, by card id: those with `tag` in `words` or
    `also`, of `kind`, and with `review` those marked Check first (`family` ask). No filter is every card."""
    tag, kind = tag or None, kind or None  # an empty filter is no filter
    if kind is not None and kind not in vault.KINDS:
        raise CardsError(f"kind is one of {', '.join(vault.KINDS)}")
    found = []
    for card_id, row in sorted(store.vault_cards(path).items(), key=lambda item: str(item[0])):
        card = row["card"]
        if row["retired_at"] or not vault._whole(card):
            continue
        if tag is not None and tag not in card["words"] and tag not in card["also"]:
            continue
        if kind is not None and card.get("kind") != kind:
            continue
        if review and card["family"] != "ask":
            continue
        found.append(_summary(card_id, row))
    return found


def state(card: dict) -> str:
    """The review state of a card: its `review`, `done` when it has none (folder cards need no change)."""
    return card.get("review") if card.get("review") in vault.REVIEW else "done"


def review_listing(tab: str = "needs", path: Path | None = None) -> dict:
    """The art review (#19): `{tab, tabs: {needs, done, refused}, pictures}`, the counts over every card that is not
    retired and the cards of `tab` (by card id) shaped as the vault's listing plus `review` and `drawn_by`."""
    if tab not in vault.REVIEW:
        raise CardsError(f"tab is one of {', '.join(vault.REVIEW)}")
    tabs = dict.fromkeys(vault.REVIEW, 0)
    found = []
    for card_id, row in sorted(store.vault_cards(path).items(), key=lambda item: str(item[0])):
        card = row["card"]
        if row["retired_at"] or not vault._whole(card):
            continue
        tabs[state(card)] += 1
        if state(card) == tab:
            found.append({**_summary(card_id, row), "review": tab, "drawn_by": card.get("drawn_by")})
    return {"tab": tab, "tabs": tabs, "pictures": found}


def decide(ids: list, decision: str, connection: sqlite3.Connection, family: str | None = None,
           drawn_by: object = ..., now: datetime | None = None) -> list[str]:
    """One decision on several cards of the art review, through `edit` (all or nothing, in the caller's transaction):
    `keep` (review done, `family` ok unless `family` says another), `refuse` (review refused, family no: the card stays)
    or `bring_back` (review needs). `drawn_by` (a person's id, or None to clear it) is set with any of them when given.
    Returns the ids changed."""
    if decision not in DECISIONS:
        raise CardsError(f"decision is one of {', '.join(DECISIONS)}")
    if family is not None and decision != "keep":
        raise CardsError("family is chosen with keep only")
    changes: dict = {"review": {"keep": "done", "refuse": "refused", "bring_back": "needs"}[decision]}
    if decision == "keep":
        changes["family"] = "ok" if family is None else family
    elif decision == "refuse":
        changes["family"] = "no"
    if drawn_by is not ...:
        changes["drawn_by"] = drawn_by
    return edit(ids, changes, connection, now)


def counts(path: Path | None = None) -> list[dict]:
    """Every tag of the word list, in its topic's order: `{tag, topic, count, main, few}`, `count` the cards that are not
    retired with the tag in `words` or `also`, `main` those with it in `words` (a rule picks only by main tags, #365).
    `few` stays under 5 of `count`. "Family friendly" holds no tags, so it is never marked."""
    with closing(store.connect(path)) as connection:
        tags = connection.execute("SELECT tags.name, topics.name FROM tags JOIN topics ON topics.id = tags.topic_id "
                                  "ORDER BY topics.position, topics.id, tags.id").fetchall()
    cards = [row["card"] for row in store.vault_cards(path).values() if not row["retired_at"] and vault._whole(row["card"])]
    return [{"tag": name, "topic": topic, "count": (count := sum(name in card["words"] or name in card["also"] for card in cards)),
             "main": sum(name in card["words"] for card in cards), "few": count < FEW} for name, topic in tags]


FIELDS = {"title": 200, "artist": 120, "year": 20, "technique": 120}  # text fields of the card and their longest length
PUT = ("title", "artist", "year", "technique", "kind", "family", "words", "also", "utility", "source", "focus", "framing")


def _full(card_id: str, row: dict) -> dict:
    """One card as the picture screen reads it: the whole stored card, its id, who owns it and when it was edited."""
    return {**row["card"], "card_id": card_id, "origin": row["origin"], "edited_at": row["edited_at"]}


def get(card_id: str, path: Path | None = None) -> dict:
    """The card `card_id` whole, with `shown` ({count, last}: the days it was shown and the latest, 0 and null for a
    card never shown) and `file_shared` (another live card names the same picture file: the same test as the delete's).
    404 when it is not in the vault or is retired."""
    rows = store.vault_cards(path)
    row = rows.get(str(card_id))
    if row is None or row["retired_at"]:
        raise CardsError(f"card {card_id} is {'retired' if row else 'not in the vault'}", 404)
    if not vault._whole(row["card"]):
        raise CardsError(f"card {card_id} is damaged: its stored card cannot be read")
    file = row["card"].get("file")
    shared = any(other != str(card_id) and not body["retired_at"] and body["card"].get("file") == file
                 for other, body in rows.items())
    seen = vault.shown_counts().get(str(card_id), {"count": 0, "last": None})
    return {**_full(str(card_id), row), "shown": seen, "file_shared": shared}


def change(card_id: str, fields: dict, connection: sqlite3.Connection, now: datetime | None = None,
           ai_tags: list | None = None) -> dict:
    """Sets the fields named in `fields` on one card (the others stay), in the caller's transaction, stamps `edited_at`
    and returns the card whole. `fields` holds some of: title, artist, year, technique (text), kind (null clears),
    family (ok, ask, no), words and also (tag names of the word list; words not empty), utility (true or false),
    source (text; 422 on a picture that comes from an art source, whose `source` is an object), focus ([x, y] in 0 to 1) and framing (`vault.check_card` names its shape; null removes it).
    Nothing is written when any value is refused; 404 for a card that is not there or is retired. `ai_tags` is for the
    re-tag run only (#472): it sets the card's record of the tags the AI set; an edit of `words` or `also` through the
    API keeps of that record only the tags that stay and were there before, so a tag added by hand is the owner's."""
    if not isinstance(fields, dict) or not fields:
        raise CardsError("send at least one field")
    if set(fields) - set(PUT):
        raise CardsError(f"unknown field: {', '.join(sorted(repr(name) for name in set(fields) - set(PUT)))}")
    for name, longest in FIELDS.items():
        value = fields.get(name)
        if name in fields and (not isinstance(value, str) or len(value) > longest or not value.isprintable()):
            raise CardsError(f"{name} is printable text of at most {longest} characters")
    if "family" in fields and fields["family"] not in FAMILY:
        raise CardsError(f"family is one of {', '.join(FAMILY)}")
    if "utility" in fields and not isinstance(fields["utility"], bool):
        raise CardsError("utility is true or false")
    if "source" in fields and (not isinstance(fields["source"], str) or len(fields["source"]) > 200 or not fields["source"].isprintable()):
        raise CardsError("source is printable text of at most 200 characters")
    if "kind" in fields and fields["kind"] is not None and fields["kind"] not in vault.KINDS:
        raise CardsError(f"kind is one of {', '.join(vault.KINDS)}, or null to clear it")
    if now is not None and now.tzinfo is None:
        raise CardsError("now must carry its offset")
    stamp = (now or datetime.now().astimezone()).isoformat()
    own = not connection.in_transaction
    try:
        if own:
            connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT card, retired_at, origin, edited_at FROM vault_cards WHERE card_id = ?", (str(card_id),)).fetchone()
        if row is None or row[1]:
            raise CardsError(f"card {card_id} is {'retired' if row else 'not in the vault'}", 404)
        before = store._card(row[0])
        if "kind" in fields and before.get("kind") not in (None, "", *vault.KINDS):
            before = {**before, "kind": None}
        if not vault._whole(before):
            raise CardsError(f"card {card_id} cannot be edited: its stored card is damaged")
        if "source" in fields and isinstance(before.get("source"), dict):  # an art source's provenance (#301) is not text to retype
            raise CardsError("source cannot be changed: the picture comes from an art source")
        edited = {**before, **{key: value for key, value in fields.items() if key not in ("kind", "framing")}}
        for key in ("kind", "framing"):
            if key in fields:
                edited[key] = fields[key]
            if key in fields and fields[key] is None:
                edited.pop(key, None)  # null is no key
        known = _known(connection)
        try:
            vault.check_card(edited, set(edited["words"]) | set(edited["also"]))
        except (ValueError, TypeError, KeyError) as error:
            raise CardsError(f"card {card_id}: {error}") from error
        edited["also"] = [tag for tag in edited["also"] if tag not in edited["words"]]
        if ai_tags is not None:
            edited["ai_tags"] = list(dict.fromkeys(ai_tags))
        elif isinstance(before.get("ai_tags"), list) and ("words" in fields or "also" in fields):
            now_tags, was = set(edited["words"]) | set(edited["also"]), set(before["words"]) | set(before["also"])
            edited["ai_tags"] = [tag for tag in before["ai_tags"] if tag in now_tags and tag in was]
        stale = sorted((set(edited["words"]) | set(edited["also"])) - known)
        if ("words" in fields or "also" in fields) and stale:
            raise CardsError(f"not in the word list: {', '.join(stale[:10])}{' and more' if len(stale) > 10 else ''}")
        if edited != store._card(row[0]):
            changed = connection.execute("UPDATE vault_cards SET card = ?, edited_at = ? WHERE card_id = ? AND card = ? AND retired_at IS NULL",
                                         (json.dumps(edited), stamp, str(card_id), row[0])).rowcount
            if not changed:
                raise CardsError(f"card {card_id} changed meanwhile, try again", 409)
            return _full(str(card_id), {"card": edited, "origin": row[2], "edited_at": stamp})
        return _full(str(card_id), {"card": edited, "origin": row[2], "edited_at": row[3]})
    except sqlite3.OperationalError as error:
        if own and connection.in_transaction:
            connection.rollback()
        if "locked" in str(error) or "busy" in str(error):
            raise CardsError("the vault is busy, try again", 409) from error
        raise
    except CardsError:
        if own and connection.in_transaction:
            connection.rollback()
        raise


def retire(card_id: str, connection: sqlite3.Connection, now: datetime | None = None) -> dict:
    """Retires one card (it stays in the store, a retirement is never undone) in the caller's transaction and returns
    `{card_id, origin, file}`. `file` is the picture file to remove, set only for a card the app owns (origin `app`)
    when no other live card names the same file; the caller removes it after the commit. 404 for a card not there."""
    stamp = (now or datetime.now().astimezone()).isoformat()
    own = not connection.in_transaction
    try:
        if own:
            connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT card, retired_at, origin FROM vault_cards WHERE card_id = ?", (str(card_id),)).fetchone()
        if row is None or row[1]:
            raise CardsError(f"card {card_id} is {'retired' if row else 'not in the vault'}", 404)
        if not connection.execute("UPDATE vault_cards SET retired_at = ?, edited_at = ? WHERE card_id = ? AND card = ? AND retired_at IS NULL",
                                  (stamp, stamp, str(card_id), row[0])).rowcount:
            raise CardsError(f"card {card_id} changed meanwhile, try again", 409)
        file = store._card(row[0]).get("file")
        shared = [other for other, body in connection.execute("SELECT card_id, card FROM vault_cards WHERE retired_at IS NULL")
                  if store._card(body).get("file") == file]
        return {"card_id": str(card_id), "origin": row[2], "file": file if row[2] == "app" and isinstance(file, str) and not shared else None}
    except sqlite3.OperationalError as error:
        if own and connection.in_transaction:
            connection.rollback()
        if "locked" in str(error) or "busy" in str(error):
            raise CardsError("the vault is busy, try again", 409) from error
        raise
    except CardsError:
        if own and connection.in_transaction:
            connection.rollback()
        raise


def _known(connection: sqlite3.Connection) -> set[str]:
    return {row[0] for row in connection.execute("SELECT name FROM tags")}


def edit(ids: list, changes: dict, connection: sqlite3.Connection, now: datetime | None = None) -> list[str]:
    """Applies `changes` to every card in `ids`, in the caller's transaction (the caller commits), and returns the ids
    changed (a card the changes would not alter is left as it is). `changes` may hold `add_tags` and `remove_tags` (tag names of the word list; a tag may not be in both),
    `kind` (one of vault.KINDS) and `family` (ok, ask or no). Each card changed gets `edited_at`. All of it is checked
    before anything is written: an unknown or retired card, an unknown tag, a bad value, a change that leaves a card
    with no tag in `words` or a card that no longer passes check_card raises CardsError and writes nothing."""
    if not isinstance(changes, dict) or not changes:
        raise CardsError("changes is an object with at least one change")
    if set(changes) - set(CHANGES):
        raise CardsError(f"unknown change: {', '.join(sorted(repr(name) for name in set(changes) - set(CHANGES)))}")
    if not isinstance(ids, list) or not ids or not all(isinstance(card_id, (str, int)) and not isinstance(card_id, bool) for card_id in ids):
        raise CardsError("ids is a list of card ids")
    known = _known(connection)
    add, remove = changes.get("add_tags", []), changes.get("remove_tags", [])
    for name, tags in (("add_tags", add), ("remove_tags", remove)):
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise CardsError(f"{name} is a list of tag names")
        if set(tags) - known:
            shown = sorted(set(tags) - known)
            raise CardsError(f"{name}: not in the word list: {', '.join(shown[:10])}{' and more' if len(shown) > 10 else ''}")
    if set(add) & set(remove):
        raise CardsError("a tag cannot be added and removed together")
    if "kind" in changes and changes["kind"] is not None and changes["kind"] not in vault.KINDS:
        raise CardsError(f"kind is one of {', '.join(vault.KINDS)}, or null to clear it")
    if "family" in changes and changes["family"] not in FAMILY:
        raise CardsError(f"family is one of {', '.join(FAMILY)}")
    if "review" in changes and changes["review"] not in vault.REVIEW:
        raise CardsError(f"review is one of {', '.join(vault.REVIEW)}")
    who = changes.get("drawn_by")
    if who is not None and (isinstance(who, bool) or not isinstance(who, int) or not 0 < who < 2**62):
        raise CardsError("drawn_by is the id of a person in the household")
    if now is not None and now.tzinfo is None:
        raise CardsError("now must carry its offset")
    stamp = (now or datetime.now().astimezone()).isoformat()
    wanted = list(dict.fromkeys(str(card_id) for card_id in ids))
    add = list(dict.fromkeys(add))
    own = not connection.in_transaction
    try:
        if own:
            connection.execute("BEGIN IMMEDIATE")  # the reads and writes below are one step: no other writer in between
        if who is not None and not connection.execute("SELECT 1 FROM people WHERE id = ?", (who,)).fetchone():
            raise CardsError("drawn_by is the id of a person in the household")  # checked inside the transaction
        return _write(connection, wanted, changes, add, remove, stamp)
    except sqlite3.OperationalError as error:
        if own and connection.in_transaction:
            connection.rollback()
        if "locked" in str(error) or "busy" in str(error):
            raise CardsError("the vault is busy, try again", 409) from error
        raise  # a full disk, a read-only or a missing table is the store's fault, not a busy vault: the route says 503
    except CardsError:
        if own and connection.in_transaction:
            connection.rollback()  # a transaction this call began is undone; the caller's own is the caller's
        raise


def _write(connection: sqlite3.Connection, wanted: list[str], changes: dict, add: list, remove: list, stamp: str) -> list[str]:
    updates = []
    for card_id in wanted:
        row = connection.execute("SELECT card, retired_at FROM vault_cards WHERE card_id = ?", (card_id,)).fetchone()
        if row is None or row[1]:
            raise CardsError(f"card {card_id} is {'retired' if row else 'not in the vault'}", 404)
        card = store._card(row[0])
        if "kind" in changes and card.get("kind") not in (None, "", *vault.KINDS):
            card = {**card, "kind": None}  # a stored kind outside the list is repaired by this change
        if not vault._whole(card):
            raise CardsError(f"card {card_id} cannot be edited: its stored card is damaged")
        words = [tag for tag in card["words"] + [t for t in add if t not in card["words"]] if tag not in remove]
        also = [tag for tag in card["also"] if tag not in remove and tag not in words]
        if not words:
            raise CardsError(f"card {card_id} would have no tag")
        edited = {**card, "words": words, "also": also}
        if isinstance(card.get("ai_tags"), list) and remove:
            edited["ai_tags"] = [tag for tag in card["ai_tags"] if tag not in remove]  # a tag taken off by hand is no longer the AI's
        for field in ("kind", "family", "review", "drawn_by"):
            if field in changes:
                if field == "review" and changes[field] == "done" and "review" not in card:
                    continue  # a card with no review already reads done: keep leaves a folder card as the folder's
                edited[field] = changes[field]
        for field in ("kind", "drawn_by"):
            if edited.get(field) is None:
                edited.pop(field, None)  # no kind and no artist are no key
        try:
            vault.check_card(edited, set(words) | set(also))
        except ValueError as error:
            raise CardsError(f"card {card_id}: {error}") from error
        if edited != store._card(row[0]):  # a no-op leaves the card unwritten and unstamped: it stays the folder's
            updates.append((card_id, row[0], edited))
    for card_id, before, edited in updates:
        changed = connection.execute("UPDATE vault_cards SET card = ?, edited_at = ? WHERE card_id = ? AND card = ? AND retired_at IS NULL",
                                     (json.dumps(edited), stamp, card_id, before)).rowcount
        if not changed:
            raise CardsError(f"card {card_id} changed meanwhile, try again", 409)
    return [card_id for card_id, _, _ in updates]
