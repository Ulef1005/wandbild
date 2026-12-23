"""Photo albums that live somewhere else, such as in Immich: people choose albums, and Wandbild keeps up with them.

A photo is copied once, so the wall doesn't depend on the other server. New photos follow within the hour. One that left
all chosen albums is removed here; the other server is only read. When it doesn't answer, everything stays.

What is kept, as settings: `albums.<source>` (the connection and the chosen albums), `.photos` (what became of each photo;
only an update writes it) and `.state` (how the last update went).
"""
from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from itertools import islice

from . import cards, db, intake, kit, library, secrets, web

log = logging.getLogger(__name__)
EVERY, AGAIN = 3600, 600  # seconds between two updates, and after one that failed
MOST = 1000  # photos copied from one album, the newest; one that is here stays while it is in the album
LISTED = 100_000  # photos of one album that are looked through
GIVE_UP = 5  # photos in a row that could not be fetched
FREE = 2_000_000_000  # bytes that stay free on the disk
_guard = threading.Lock()
_one = threading.Lock()  # one update at a time, also when the engine was stopped and started again
_changes: dict[str, int] = {}  # how often a person changed something, so an update that runs starts over
_failed: dict[str, set[str]] = {}  # photos that could not be fetched; they are tried after all others
_running: dict[str, dict] = {}  # source -> {"done", "total"}


class Wrong(ValueError):
    pass


def _source(source: str) -> kit.AddOn:
    found = kit.add_ons("albums").get(source)
    if found is None:
        raise Wrong("This place for albums is not installed.")
    return found


def _saved(source: str) -> dict | None:
    return db.setting(f"albums.{source}")


def _known() -> list[str]:
    """The installed sources, and those that are still connected although their file is gone."""
    with db.connect() as c:
        rows = c.execute("SELECT key FROM settings WHERE key LIKE 'albums.%.state'").fetchall()
    return list(kit.add_ons("albums") | dict.fromkeys(row["key"].split(".")[1] for row in rows))


def _values(source: str) -> dict:
    prefix = f"albums.{source}."
    return (_saved(source) or {}).get("settings", {}) | {key: secrets.get(prefix + key) for key in secrets.names(prefix)}


def _open(source: str, values: dict) -> kit.Albums:
    add_on = _source(source)
    return _ask(add_on.make, kit.checked(add_on.settings, values), kit.Home())


def _ask(call, *given):
    """Ask an add-on. NeedsSetup has a sentence for a person, whatever went wrong inside."""
    try:
        return call(*given)
    except (kit.NeedsSetup, kit.NotThere):
        raise
    except (web.FetchError, web.TooLarge) as error:
        raise kit.NeedsSetup(next(text for kind, text in cards.SENTENCES.items() if isinstance(error, kind))) from None
    except Exception as error:  # noqa: BLE001 - an add-on's mistake is its own; the text may hold private data
        log.warning("albums: the add-on failed: %s", type(error).__name__)
        raise kit.NeedsSetup("The answer could not be understood. Check the address.") from None


def _list(place: kit.Albums) -> list[kit.Album]:
    try:
        return list(_ask(place.albums))
    except kit.NotThere:
        raise kit.NeedsSetup(cards.SENTENCES[web.HTTPFailed]) from None


# --- what a person does ------------------------------------------------------------------------------------------

def sources() -> list[dict]:
    out = []
    for source in _known():
        add_on = kit.add_ons("albums").get(source)
        saved, state = _saved(source), db.setting(f"albums.{source}.state", {})
        photos = db.setting(f"albums.{source}.photos", {})
        about = add_on.public() if add_on else {"id": source, "name": source, "icon": "puzzle", "about": "Its plug-in is no longer installed.",
                                                "settings": []}
        out.append(about | {
            "connected": saved is not None, "values": (saved or {}).get("settings", {}),
            "secrets": sorted(secrets.names(f"albums.{source}.")), "chosen": (saved or {}).get("chosen", []),
            "photos": sum("picture" in photo for photo in photos.values()),
            "refused": sorted({f"{photo['name']}: {photo['refused']}" for photo in photos.values() if "refused" in photo}),
            "at": state.get("at"), "error": state.get("error"), "running": _running.get(source)})
    return out


def offered(source: str) -> list[dict]:
    """The albums there are now, by name, and whether each is chosen."""
    if _saved(source) is None:
        raise Wrong("Connect it first.")
    chosen = {album["id"] for album in _saved(source)["chosen"]}
    found = _list(_open(source, _values(source)))
    return [{"id": album.id, "name": album.name, "count": album.count, "chosen": album.id in chosen}
            for album in sorted(found, key=lambda album: album.name.casefold())]


def connect(source: str, values: dict) -> None:
    add_on = _source(source)
    types = {item.key: item.type for item in add_on.settings}
    if not isinstance(values, dict) or set(values) - set(types):
        raise Wrong("unknown setting")
    given = {key: value for key, value in values.items() if types[key] != "secret" or value}
    _list(_open(source, _values(source) | given))
    old = _saved(source) or {"settings": {}, "chosen": []}
    keys = {key: value for key, value in given.items() if types[key] == "secret"}
    plain = {key: value for key, value in given.items() if key not in keys}
    _change(source, old | {"settings": old["settings"] | plain}, keys=keys)


def choose(source: str, wanted) -> None:
    if not isinstance(wanted, list) or not all(isinstance(album, str) for album in wanted):
        raise Wrong("albums are a list")
    found = {album["id"]: album["name"] for album in offered(source)}
    if set(wanted) - set(found):
        raise Wrong("This album no longer exists.")
    _change(source, _saved(source) | {"chosen": [{"id": album, "name": name} for album, name in found.items() if album in wanted]})


def look(source: str) -> None:
    if _saved(source) is None:
        raise Wrong("Connect it first.")
    _change(source, _saved(source), again=True)


def disconnect(source: str) -> None:
    """Forget the address and the key. The next update takes the photos away."""
    if source not in _known():
        raise Wrong("This place for albums is not installed.")
    secrets.forget(f"albums.{source}.")  # first: cut off in between, it can still be disconnected again
    _change(source, None)


def _change(source: str, saved: dict | None, again: bool = False, keys: dict | None = None) -> None:
    with _guard, db.connect() as c:  # an address and its key belong together: both or none
        _changes[source] = _changes.get(source, 0) + 1
        for key, value in (keys or {}).items():
            secrets.put(f"albums.{source}.{key}", value, c)
        db.put_settings({f"albums.{source}": saved, f"albums.{source}.state": {"again": again}}, c)  # no `at`: it is due now


# --- keeping up --------------------------------------------------------------------------------------------------

def update_due(stop: threading.Event | None = None) -> None:
    for source in _known():
        state = db.setting(f"albums.{source}.state")
        if state is None:
            continue  # never connected
        wait = AGAIN if state.get("error") else EVERY
        if not state.get("at") or not 0 <= time.time() - state["at"] < wait:
            update(source, stop)


def update(source: str, stop: threading.Event | None = None) -> None:
    """Bring the copies up to date. A change that a person makes meanwhile starts it again."""
    with _one:
        _until_current(source, stop or threading.Event())


def _until_current(source: str, stop: threading.Event) -> None:
    while not stop.is_set():
        change, error = _changes.get(source, 0), None

        def current() -> bool:
            return not stop.is_set() and _changes.get(source, 0) == change
        try:
            _update(source, current)
        except (kit.NeedsSetup, Wrong) as problem:
            error = str(problem)
        except Exception as problem:  # noqa: BLE001 - it waits like any other error, instead of asking again at once
            log.exception("updating the albums of %s failed", source)
            error = f"Something went wrong ({type(problem).__name__}). It is tried again."
        finally:
            _running.pop(source, None)
        with _guard:
            if current():
                done = _saved(source) is None and not error  # photos that could not be removed are tried again
                db.put_setting(f"albums.{source}.state", None if done else {"at": time.time(), "error": error})
                return


def _update(source: str, current) -> None:
    saved, photos = _saved(source), db.setting(f"albums.{source}.photos", {})
    wanted: dict[str, tuple[kit.Photo | None, list[str]]] = {}
    names, lost, place = {}, [], None
    if saved and saved["chosen"]:
        place = _open(source, _values(source))
        there = {album.id: album for album in _list(place)}
        for album in saved["chosen"]:
            names[album["id"]] = album["name"]
            if album["id"] in there:
                try:
                    found = _ask(lambda: list(islice(place.photos(there[album["id"]]), LISTED)))
                except kit.NotThere:
                    raise kit.NeedsSetup("The photos of an album could not be read. Check the key and the version.") from None
                if len(found) == LISTED:  # what comes after them is unknown, and must not look as if it had left the album
                    raise kit.NeedsSetup(f"The album {album['name']} is too large. Choose a smaller one.")
            else:  # deleted, or no longer shared: a person decides, not a wrong key
                lost.append(album["name"])
                found = [kit.Photo(key) for key, photo in photos.items() if album["id"] in photo["albums"]]
            for photo in [photo for index, photo in enumerate(found) if index < MOST or photo.id in photos]:
                wanted.setdefault(photo.id, (photo, []))[1].append(album["id"])
    if db.setting(f"albums.{source}.state", {}).get("again"):
        photos = {key: photo for key, photo in photos.items() if "refused" not in photo}
    with _guard:  # an album chosen just now must not lose the photos that are here already
        if not current():
            return
        _leave(source, photos, wanted)
    for key, photo in photos.items():
        _retag(photo, wanted[key][1], names, photos)
    _keep(source, photos)
    new = [(photo, albums) for key, (photo, albums) in wanted.items() if key not in photos]
    late = set(_failed.get(source, ()))
    new.sort(key=lambda item: item[0].id in late)  # so that a few damaged photos never keep the others away
    failed, row = _failed.setdefault(source, set()), 0
    failed.clear()
    try:
        for number, (photo, albums) in enumerate(new):
            _running[source] = {"done": number, "total": len(new)}
            if not current():
                return
            if shutil.disk_usage(db.data_dir()).free < FREE:
                raise kit.NeedsSetup("The disk is almost full, so no more photos are copied.")
            try:
                photos[photo.id] = _copy(source, place, photo) | {"albums": []}
            except (kit.NotThere, web.ServerError):
                failed.add(photo.id)
                row += 1
                if row == GIVE_UP:
                    break
                continue
            except web.NotAllowed:
                raise kit.NeedsSetup("The key may list photos but not fetch them. Check its permissions.") from None
            except (intake.Refused, web.TooLarge) as error:
                photos[photo.id] = {"name": (photo.name or photo.taken or "No date")[:80], "refused": str(error), "albums": albums}
                row = 0
                continue
            row = 0
            _retag(photos[photo.id], albums, names, photos)
            if number % 10 == 0:
                _keep(source, photos)
    finally:
        _keep(source, photos)
    if lost:
        raise kit.NeedsSetup(f"No longer there: {', '.join(lost)}. The photos stay until you change your choice.")
    if failed:
        raise kit.NeedsSetup(f"{len(failed)} {'photo' if len(failed) == 1 else 'photos'} could not be fetched. They are tried again.")


def _keep(source: str, photos: dict) -> None:
    db.put_setting(f"albums.{source}.photos", photos or None)


def _copy(source: str, place: kit.Albums, photo: kit.Photo) -> dict:
    with db.connect() as c:  # an update that was cut off may have kept it already
        row = c.execute("SELECT id FROM pictures WHERE origin=? AND origin_id=?", (source, photo.id)).fetchone()
    if row:
        return {"picture": row["id"]}
    try:
        data = place.picture(photo)
    except web.TooLarge:
        raise intake.Refused("The file is larger than 60 MB.") from None
    except (web.HTTPFailed, web.ServerError, web.NotAllowed):
        raise
    except Exception as error:  # noqa: BLE001 - the same sentences as everywhere
        _ask(_raise, error)
    taken = intake.day(photo.taken)
    facts = {"taken": taken, "date": taken[:4]} if taken else {}
    return {"picture": library.add(data, photo.name, origin=source, origin_id=photo.id, photo=True, private=1, reviewed=1,
                                   **facts)["id"]}


def _raise(error: Exception):
    raise error


def tag_of(album: str) -> str | None:
    """'Summer 2025: Lake' becomes the tag summer-2025-lake. The tags that Wandbild sets itself are not used."""
    name = library.tag_name(re.sub(r"\W+", "-", album)).strip("-")
    return name if name and name not in library.SHIPPED["shape"].split() else None


def _retag(photo: dict, albums: list[str], names: dict[str, str], photos: dict) -> None:
    """Each album is a tag, so that a moment of the day can ask for it. Only a change is written: a tag that a person
    took off stays off, and one that the picture had before is never ours to take away."""
    before = photo["albums"]
    picture = library.get(photo["picture"]) if "picture" in photo else None
    if picture is None or set(before) == set(albums):
        photo["albums"] = albums
        return
    old, others = photo.get("tags", {}), _tags_of_others(photo, photos)
    theirs = set(picture["tags"]) - set(old.values()) - others
    tags = {album: tag for album in albums if (tag := tag_of(names[album])) and (album in old or tag not in theirs)}
    library.change([picture["id"]], {"add_tags": [tags[album] for album in tags if album not in before],
                                     "remove_tags": _to_remove(set(old.values()) - set(tags.values()) - others)})
    photo["tags"], photo["albums"] = tags, albums


def _tags_of_others(photo: dict, photos: dict) -> set[str]:
    """The same picture can be there twice, in two albums."""
    return {tag for other in photos.values() if other is not photo and other.get("picture") == photo["picture"]
            for tag in other.get("tags", {}).values()}


def _to_remove(tags: set[str]) -> list[str]:
    return sorted(tags - set(" ".join(library.SHIPPED.values()).split()))  # a season stays when the album Summer goes


def _leave(source: str, photos: dict, wanted: dict) -> None:
    """Remove the copies of photos that are in no chosen album. A picture that a person added stays."""
    gone = [photos.pop(key) for key in list(photos) if key not in wanted]
    still = {photo.get("picture") for photo in photos.values()}
    for photo in gone:
        picture = library.get(photo["picture"]) if "picture" in photo else None
        if picture is None:
            continue
        if picture["origin"] == source and picture["id"] not in still:
            library.remove([picture["id"]])
        else:
            library.change([picture["id"]], {"remove_tags": _to_remove(set(photo.get("tags", {}).values())
                                                                       - _tags_of_others(photo, photos))})
