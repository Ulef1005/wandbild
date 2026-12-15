"""Topics and tags (#17 slice 2): the word list of the vault, kept in the store, and what a change to it rewrites.

A tag is a vault word; a topic is a heading over tags. A card keeps tag names in `words` and `also`, a plan screen
keeps one in its `word`, a display's hold may keep one in `hold.inline.word`. A rename or merge rewrites all of them
in one `BEGIN IMMEDIATE`, so no card, plan or hold that the app can read names a word that is gone (a card the vault
import adds from a folder while a rename runs can still name the old word: the next import reports it); every card it rewrites gets `edited_at`
(the folder import then leaves it alone). A remove is refused while a plan or a hold still names the word or a card
would be left with no tag: merge into another tag instead. Saved templates hold no words, so they need no rewrite."""
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from . import artrules, blocks, cards, store, vault

COLOURS = tuple(colour for _, colour in store.TOPICS)  # the design tokens of the topics (tag-1 … tag-8)


class TagsError(ValueError):
    """The change cannot be made and nothing was written. `status` is what a route answers: 422 a value that is not
    allowed, 404 something that is not there, 409 a change that the current data refuses (`detail` names why)."""

    def __init__(self, message: str, status: int = 422, **detail):
        super().__init__(message)
        self.status = status
        self.detail = detail


def _word(name) -> str:
    if not (isinstance(name, str) and blocks.WORD.fullmatch(name)):
        raise TagsError("a tag is 1 to 30 lower-case letters and hyphens, starting with a letter")
    return name


def _topic_name(name) -> str:
    if not (isinstance(name, str) and len(name) <= 60 and name == name.strip() and "  " not in name and name and name.isprintable()):
        raise TagsError("a topic's name is 1 to 60 printable characters, with no blank at either end")
    return name


def _colour(colour) -> str:
    if colour not in COLOURS:
        raise TagsError(f"colour is one of {', '.join(COLOURS)}")
    return colour


def _use(call, path: Path | None):
    """Runs `call(connection)` in one write transaction on the store; a busy store is 409, any other fault the caller's."""
    with closing(store.connect(path)) as connection:
        try:
            connection.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if "locked" in str(error) or "busy" in str(error):
                raise TagsError("the store is busy, try again", 409) from error
            raise
        try:
            found = call(connection)
            connection.commit()
            return found
        except BaseException:
            connection.rollback()
            raise


def _plans_using(connection: sqlite3.Connection, word: str) -> list[tuple[str, dict]]:
    """The plans (name, body) whose template screens use `word` for their art. A plan whose text cannot be read and
    names the word counts too (as an unreadable body: `None`), so nothing is rewritten around it."""
    found = []
    for name, text in connection.execute("SELECT name, body FROM playlists ORDER BY id").fetchall():
        try:
            body = json.loads(text)
            screens = [s for s in body["screens"].values() if isinstance(s, dict) and s.get("word") == word]
        except (TypeError, ValueError, KeyError, AttributeError):
            if json.dumps(word) in text:
                found.append((name, None))
            continue
        if screens:
            found.append((name, body))
    return found


def _holds_using(connection: sqlite3.Connection, word: str, lasting: bool = False) -> list[tuple[int, dict]]:
    """The displays whose hold names `word`; with `lasting`, only a live display's hold that has not run out (what
    blocks a remove: a retired display's or an expired hold shows nothing any more)."""
    found = []
    now = datetime.now(UTC)
    for tv_id, text, until, retired in connection.execute("SELECT id, hold, hold_until, retired_at FROM tvs WHERE hold IS NOT NULL").fetchall():
        try:
            hold = json.loads(text)
        except (TypeError, ValueError):
            continue
        if lasting:
            try:
                over = not until or datetime.fromisoformat(until) <= now
            except (TypeError, ValueError):  # a hold_until that cannot be read: treat it as running, never remove under it
                over = False
            if retired or over:
                continue
        if isinstance(hold, dict) and isinstance(hold.get("inline"), dict) and hold["inline"].get("word") == word:
            found.append((tv_id, hold))
    return found


def _cards_using(connection: sqlite3.Connection, word: str) -> list[tuple[str, dict, str, bool]]:
    """(card id, card, stored text, retired) for every card that names `word` in `words` or `also`. A row whose
    `words` or `also` is not a list is damaged: it is left as it is (the import replaces it)."""
    found = []
    for card_id, text, retired in connection.execute("SELECT card_id, card, retired_at FROM vault_cards").fetchall():
        card = store._card(text)
        lists = [card.get(key) or [] for key in ("words", "also")]
        if all(isinstance(each, list) for each in lists) and any(word in each for each in lists):
            found.append((card_id, card, text, bool(retired)))
    return found


def usage(connection: sqlite3.Connection, word: str) -> dict:
    """`{pictures, plans}`: how many live pictures carry the word and how many plans use it for a screen's art."""
    live = [found for found in _cards_using(connection, word) if not found[3] and vault._whole(found[1])]  # as cards.counts
    return {"pictures": len(live), "plans": len(_plans_using(connection, word))}


def listing(path: Path | None = None) -> list[dict]:
    """Every topic in its order with its tags (id, name, pictures: how many live pictures carry it, main: how many carry it as a main tag, few: under 5 pictures)."""
    found = cards.counts(path)
    counts, mains = {row["tag"]: row["count"] for row in found}, {row["tag"]: row["main"] for row in found}
    with closing(store.connect(path)) as connection:
        topics = connection.execute("SELECT id, name, colour, position FROM topics ORDER BY position, id").fetchall()
        tags = connection.execute("SELECT id, name, topic_id FROM tags ORDER BY id").fetchall()
    return [{"id": topic_id, "name": name, "colour": colour, "position": position,
             "tags": [{"id": tag_id, "name": tag, "pictures": counts.get(tag, 0), "main": mains.get(tag, 0),
                      "few": counts.get(tag, 0) < cards.FEW}
                      for tag_id, tag, owner in tags if owner == topic_id]}
            for topic_id, name, colour, position in topics]


def _topic(connection: sqlite3.Connection, topic_id) -> tuple:
    row = connection.execute("SELECT id, name, colour, position FROM topics WHERE id = ?", (topic_id,)).fetchone() \
        if isinstance(topic_id, int) and not isinstance(topic_id, bool) and abs(topic_id) < 2 ** 62 else None
    if row is None:
        raise TagsError("no such topic", 404)
    return row


def _tag(connection: sqlite3.Connection, tag_id) -> tuple:
    row = connection.execute("SELECT id, name, topic_id FROM tags WHERE id = ?", (tag_id,)).fetchone() \
        if isinstance(tag_id, int) and not isinstance(tag_id, bool) and abs(tag_id) < 2 ** 62 else None
    if row is None:
        raise TagsError("no such tag", 404)
    return row


def create_topic(name, colour=None, path: Path | None = None) -> dict:
    """A new topic at the end of the list; without a colour it takes the next token round the eight."""
    name = _topic_name(name)

    def run(connection):
        if connection.execute("SELECT 1 FROM topics WHERE name = ?", (name,)).fetchone():
            raise TagsError(f"a topic named {name!r} already exists")
        position = (connection.execute("SELECT MAX(position) FROM topics").fetchone()[0] or 0) + 1
        chosen = _colour(colour) if colour is not None else COLOURS[(position - 1) % len(COLOURS)]
        topic_id = connection.execute("INSERT INTO topics(name, colour, position) VALUES (?, ?, ?)", (name, chosen, position)).lastrowid
        return {"id": topic_id, "name": name, "colour": chosen, "position": position, "tags": []}
    return _use(run, path)


def change_topic(topic_id, changes: dict, path: Path | None = None) -> dict:
    """Rename a topic or give it another colour; only the keys sent change."""
    if not isinstance(changes, dict) or not changes or set(changes) - {"name", "colour"}:
        raise TagsError("send name and/or colour")

    def run(connection):
        found = _topic(connection, topic_id)
        name = _topic_name(changes["name"]) if "name" in changes else found[1]
        colour = _colour(changes["colour"]) if "colour" in changes else found[2]
        if connection.execute("SELECT 1 FROM topics WHERE name = ? AND id != ?", (name, topic_id)).fetchone():
            raise TagsError(f"a topic named {name!r} already exists")
        connection.execute("UPDATE topics SET name = ?, colour = ? WHERE id = ?", (name, colour, topic_id))
        return {"id": found[0], "name": name, "colour": colour, "position": found[3]}
    return _use(run, path)


def remove_topic(topic_id, path: Path | None = None) -> int:
    """Remove an empty topic. 409 while it holds tags: move them to another topic or remove them first."""
    def run(connection):
        _topic(connection, topic_id)
        held = connection.execute("SELECT COUNT(*) FROM tags WHERE topic_id = ?", (topic_id,)).fetchone()[0]
        if held:
            raise TagsError(f"the topic still holds {held} tag(s): move or remove them first", 409, tags=held)
        connection.execute("DELETE FROM topics WHERE id = ?", (topic_id,))
        return topic_id
    return _use(run, path)


def add_tag(name, topic_id, path: Path | None = None) -> dict:
    name = _word(name)

    def run(connection):
        _topic(connection, topic_id)
        if connection.execute("SELECT 1 FROM tags WHERE name = ?", (name,)).fetchone():
            raise TagsError(f"a tag named {name!r} already exists")
        return {"id": connection.execute("INSERT INTO tags(name, topic_id) VALUES (?, ?)", (name, topic_id)).lastrowid,
                "name": name, "topic_id": topic_id, "pictures": 0, "few": True}
    return _use(run, path)


def _rewrite(connection: sqlite3.Connection, old: str, new: str, now: datetime | None, merge: bool = False) -> dict:
    """Every place that names `old` names `new` instead (cards, plans, holds), in the caller's transaction. A merge
    drops a word a card then has twice; a rename to a name nobody has creates no duplicate and leaves the lists as they are."""
    stamp = (now or datetime.now().astimezone()).isoformat()
    done = {"pictures": 0, "plans": 0}
    for card_id, card, text, retired in _cards_using(connection, old):
        words = [new if tag == old else tag for tag in card.get("words") or []]
        also = [new if tag == old else tag for tag in card.get("also") or []]
        if merge:
            words = list(dict.fromkeys(words))
            also = [tag for tag in dict.fromkeys(also) if tag not in words]
        edited = {**card, "words": words, "also": also}
        if isinstance(card.get("ai_tags"), list):  # the record of the AI's tags follows the rename or merge (#472)
            edited["ai_tags"] = list(dict.fromkeys(new if tag == old else tag for tag in card["ai_tags"]))
        changed = connection.execute("UPDATE vault_cards SET card = ?, edited_at = ? WHERE card_id = ? AND card = ?",
                                     (json.dumps(edited), stamp, card_id, text)).rowcount
        if not changed:
            raise TagsError(f"card {card_id} changed meanwhile, try again", 409)
        done["pictures"] += 0 if retired else 1
    for name, body in _plans_using(connection, old):
        if body is None:
            raise TagsError(f"the plan {name!r} names the tag and cannot be read, so it cannot be rewritten", 409)
        for screen in body["screens"].values():
            if isinstance(screen, dict) and screen.get("word") == old:
                screen["word"] = new
        try:
            text = json.dumps(body, ensure_ascii=False, allow_nan=False)
        except ValueError:
            raise TagsError(f"the plan {name!r} cannot be written back (a number that is not valid JSON)", 409) from None
        connection.execute("UPDATE playlists SET body = ? WHERE name = ?", (text, name))
        done["plans"] += 1
    for tv_id, hold in _holds_using(connection, old):
        hold["inline"]["word"] = new
        connection.execute("UPDATE tvs SET hold = ? WHERE id = ?", (json.dumps(hold), tv_id))
    try:
        artrules.rename(connection, old, new)  # the art selection's rules and exceptions follow too (#288)
    except artrules.RulesError as error:
        raise TagsError(f"the art selection's rules name the tag and {error}, so they cannot be rewritten", 409) from None
    return done


def change_tag(tag_id, changes: dict, path: Path | None = None, now: datetime | None = None) -> dict:
    """Rename a tag (every card, plan and hold that names it follows) and/or move it to another topic."""
    if not isinstance(changes, dict) or not changes or set(changes) - {"name", "topic_id"}:
        raise TagsError("send name and/or topic_id")
    if now is not None and now.tzinfo is None:
        raise TagsError("now must carry its offset")

    def run(connection):
        found = _tag(connection, tag_id)
        name = _word(changes["name"]) if "name" in changes else found[1]
        topic = _topic(connection, changes["topic_id"])[0] if "topic_id" in changes else found[2]
        if name != found[1]:
            if connection.execute("SELECT 1 FROM tags WHERE name = ?", (name,)).fetchone():
                raise TagsError(f"a tag named {name!r} already exists (merge them instead)")
            _rewrite(connection, found[1], name, now)
        connection.execute("UPDATE tags SET name = ?, topic_id = ? WHERE id = ?", (name, topic, tag_id))
        return {"id": found[0], "name": name, "topic_id": topic, **usage(connection, name)}
    return _use(run, path)


def merge_tag(tag_id, into, path: Path | None = None, now: datetime | None = None) -> dict:
    """Fold a tag into another: everything that named it names `into`, then the tag is gone."""
    if now is not None and now.tzinfo is None:
        raise TagsError("now must carry its offset")

    def run(connection):
        source = _tag(connection, tag_id)
        target = _tag(connection, into) if isinstance(into, int) else None
        if target is None:
            raise TagsError("into is the id of the tag to keep")
        if target[0] == source[0]:
            raise TagsError("a tag cannot be merged into itself")
        _rewrite(connection, source[1], target[1], now, merge=True)
        connection.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
        return {"merged": tag_id, "into": {"id": target[0], "name": target[1], **usage(connection, target[1])}}
    return _use(run, path)


def remove_tag(tag_id, confirm: bool = False, path: Path | None = None, now: datetime | None = None) -> dict:
    """Without `confirm` a tag that is in use is not removed: the answer is `{removed: false, pictures, plans, holds}`, the
    counts the person sees first. With it, the tag leaves every card. Refused with 409 (counts in `detail`) while a
    plan or a display's hold uses it for art, or when a card would be left with no tag: merge it into another."""
    def run(connection):
        found = _tag(connection, tag_id)
        counts = usage(connection, found[1])
        holds = _holds_using(connection, found[1], lasting=True)
        try:
            rules = artrules.uses(connection, found[1])
        except artrules.RulesError:
            rules = 1  # stored rules that cannot be read may name it: refuse rather than guess
        if (counts["pictures"] or counts["plans"] or holds or rules) and not confirm:
            return {"removed": False, **counts, "holds": len(holds), **({"rules": rules} if rules else {})}
        if counts["plans"] or holds or rules:
            raise TagsError(f"{counts['plans']} plan(s), {len(holds)} hold(s) and {rules} art rule(s) use it for art: merge it into another tag instead",
                            409, **counts, **({"rules": rules} if rules else {}))
        stamp = (now or datetime.now().astimezone()).isoformat()
        edits = []
        for card_id, card, text, retired in _cards_using(connection, found[1]):
            words = [tag for tag in card.get("words") or [] if tag != found[1]]
            if not words:
                raise TagsError(f"card {card_id} would have no tag: merge it into another tag instead", 409, **counts)
            gone = {**card, "words": words, "also": [tag for tag in card.get("also") or [] if tag != found[1]]}
            if isinstance(card.get("ai_tags"), list):
                gone["ai_tags"] = [tag for tag in card["ai_tags"] if tag != found[1]]
            edits.append((card_id, text, gone))
        for card_id, text, edited in edits:
            if not connection.execute("UPDATE vault_cards SET card = ?, edited_at = ? WHERE card_id = ? AND card = ?",
                                      (json.dumps(edited), stamp, card_id, text)).rowcount:
                raise TagsError(f"card {card_id} changed meanwhile, try again", 409)
        connection.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
        return {"removed": True, **counts}
    return _use(run, path)
