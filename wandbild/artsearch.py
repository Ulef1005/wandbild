"""Searching an art source and importing one of its pictures (#300, slice 2 of #85).

The sources are the plug-ins with role "art" (ADR 0013): `search(settings, query)` lists pictures Wandbild may take, `item(settings,
id)` returns one with its bytes. This module owns the shared route's work: it picks the source by name, marks what the vault already
holds (a card whose `source.site` and `source.id` match: the vault is small, so a scan over the card rows is enough) and hands a
downloaded picture to `imports.add_picture`. Nothing runs by itself: a request happens only when a person searches or imports."""
import functools
from pathlib import Path

from . import imports, plugins, store
from .plugins import http

TITLE = 120  # as many characters of the title as a card keeps by default


class NoSuchSource(LookupError):
    """The name is not an art source."""


class Unavailable(Exception):
    """The source could not be asked or did not answer; `status` is what the caller gets (429 or 502)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@functools.lru_cache(maxsize=1)
def _sources() -> dict:
    return plugins.art_sources()


def source(name: str):
    found = _sources().get(name)
    if found is None:
        raise NoSuchSource(f"No art source is called {name}")
    return found


def _plain(error: Exception, name: str) -> str:
    """The sentence of a source's error without its `name: ` prefix."""
    text = str(error)
    return text.removeprefix(f"{name}: ") or "The source did not answer"


def _ask(name: str, call):
    try:
        return call()
    except http.RateLimited as error:
        raise Unavailable(429, _plain(error, name)) from None
    except (http.FetchError, http.TooLarge):
        raise Unavailable(502, "The source cannot be reached. Try again later.") from None


def in_vault(site: str, path: Path | None = None, retired: bool = False) -> dict[str, str]:
    """The source ids the vault already holds from `site`, by id: the card of each (cards that are retired do not count, unless `retired`: then they do, for a source whose photos are not offered again)."""
    held = {}
    for card_id, row in store.vault_cards(path).items():
        origin = row["card"].get("source") if retired or not row["retired_at"] else None
        if isinstance(origin, dict) and origin.get("site") == site and isinstance(origin.get("id"), str):
            held[origin["id"]] = card_id
    return held


def search(name: str, query: str, path: Path | None = None) -> list[dict]:
    """The source's results for `query`, each with `vault`: the card that already holds it, or None."""
    chosen = source(name)
    found = _ask(name, lambda: chosen.module.search(chosen.values(), query))
    held = in_vault(name, path)
    return [{**entry, "vault": held.get(entry.get("id"))} for entry in found]


def import_picture(name: str, id: str, path: Path | None = None, state: Path | None = None) -> dict:
    """Downloads one picture and starts a normal import job for it (source: the source's name), so the AI tagging, the monthly
    cap, pause and resume and the progress list work as for an upload. Its title, author, source, licence and credit come from the
    source and pre-fill the card (family: ask until reviewed). Answers the import (`imports.status`); a picture the vault
    already holds from this source answers `{"card_id", "added": False, "skipped": "duplicate"}` without a download. Raises
    `imports.Refused` (a licence or author the source does not allow) and `Unavailable`."""
    chosen = source(name)
    held = in_vault(name, path).get(id)
    if held:
        return {"card_id": held, "added": False, "skipped": "duplicate"}
    try:
        found = _ask(name, lambda: chosen.module.item(chosen.values(), id))
    except ValueError as error:  # Refused of the source, or an id it does not know
        raise imports.Refused(_plain(error, name)) from None
    try:
        title = found["title"] if isinstance(found["title"], str) and found["title"].strip() and found["title"].isprintable() else "Untitled"
        fields = {"title": title[:TITLE], "artist": found["author"], "source": found["source"], "licence": found["licence"],
                  "credit": found["credit"], "private": False,
                  "family": "ask", "review": "needs"}  # a person reviews a picture from outside; the tagger cannot clear it
        data, again = found["bytes"], found["source"]["id"]
    except (KeyError, TypeError):
        raise imports.Refused("the source gave an incomplete picture") from None
    held = in_vault(name, path).get(again)  # by the id the source itself gives: a request may spell it differently
    if held:
        return {"card_id": held, "added": False, "skipped": "duplicate"}
    job = imports.begin(name, path=path, staging=True)  # the worker leaves it alone while it is staged
    try:
        imports.stage_with_fields(job, fields["title"], data, fields, state=state, path=path)
        imports.queue(job, path=path)
    except Exception:
        imports.discard(job, state=state, path=path)  # nothing half-staged is left to be run
        raise
    return imports.status(job, path=path)
