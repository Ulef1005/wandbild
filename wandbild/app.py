"""The web app: the pages, the API under /api/v1, and the page a web screen opens.

Every route but the ones that open the door needs the password's cookie or the API key. Errors are one sentence for a
person: {"error": "…"}.
"""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import mimetypes
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from itertools import islice
from pathlib import Path
from urllib.parse import unquote

from fastapi import APIRouter, Body, Depends, FastAPI, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from . import __version__, albums, auth, backup, cards, collage, db, engine, icons, intake, kit, library, logfilter, look, plan, render, suggest, walls, web
from .auth import Refused

log = logging.getLogger("wandbild.access")
WEB = Path(__file__).resolve().parent.parent / "web"
JSON_MOST = 2_000_000
runner = engine.Engine()
_pairing: dict[int, dict] = {}
_pairing_lock = threading.Lock()
_works: OrderedDict[tuple[str, str], kit.Work] = OrderedDict()  # what was found last: only these can be added


@asynccontextmanager
async def _life(app: FastAPI):
    logfilter.install()
    backup.finish()
    db.migrate()
    library.seed_tags()
    if not os.environ.get("APP_NO_ENGINE"):
        runner.start()
    yield
    runner.stop()


app = FastAPI(title="Wandbild", version=__version__, lifespan=_life, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def _around(request: Request, call_next):
    size = int(request.headers.get("content-length") or 0)
    if request.url.path == "/api/v1/restore":
        if not backup.room_for(size):
            return JSONResponse({"error": "There is not enough room on the disk for this backup."}, 413)
    elif size > (intake.MAX_BYTES if request.url.path == "/api/v1/pictures" else JSON_MOST):
        return JSONResponse({"error": "This is too large."}, 413)
    if "transfer-encoding" in request.headers and request.url.path != "/api/v1/pictures":  # a body of unknown size
        return JSONResponse({"error": "Say how long this is, with Content-Length."}, 411)
    response = await call_next(request)
    response.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; object-src "
                                "'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith(("/api", "/screen")):
        response.headers.setdefault("Cache-Control", "no-store")
    if request.method not in ("GET", "HEAD"):
        log.info("%s %s %s", request.method, logfilter.safe(re.sub(r"^/screen/[^/]+", "/screen/…", request.url.path)), response.status_code)
    return response


def _error(status: int, text: str) -> JSONResponse:
    return JSONResponse({"error": text}, status)


for kind in (backup.Wrong, library.Wrong, look.Wrong, plan.Wrong, cards.Wrong, albums.Wrong, suggest.Wrong, walls.Wrong, kit.NeedsSetup, intake.Refused):
    app.add_exception_handler(kind, lambda request, error: _error(422, str(error)))
app.add_exception_handler(Refused, lambda request, error: _error(error.status, str(error)))
app.add_exception_handler(render.Failed, lambda request, error: _error(503, str(error)))
app.add_exception_handler(web.FetchError, lambda request, error: _error(502, "The museum did not answer. Try again later."))
app.add_exception_handler(web.TooLarge, lambda request, error: _error(502, "The museum sent too much. Try another work."))
app.add_exception_handler(HTTPException, lambda request, error: _error(error.status_code, str(error.detail)))


async def _allow(request: Request) -> None:
    if not await run_in_threadpool(auth.allowed, request):
        raise Refused(401, "Sign in first.")


api = APIRouter(prefix="/api/v1", dependencies=[Depends(_allow)])
door = APIRouter(prefix="/api/v1")


def _changed(again: bool = False) -> dict:
    """After every change: the displays are checked at once, not half a minute later."""
    runner.nudge(again)
    return {"ok": True}


# --- the door ----------------------------------------------------------------------------------------------------

def _sign_in(request: Request, response: Response) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(auth.COOKIE, auth.new_session(), max_age=auth.LASTS, httponly=True, samesite="strict", secure=secure)


@door.get("/state")
def state(request: Request):
    """Whether a password is set and this browser is signed in. No sign-in needed."""
    return {"set_up": auth.is_set(), "signed_in": auth.allowed(request), "at_home": auth.from_home(request)}


@door.post("/setup")
def first_password(request: Request, response: Response, body: dict = Body()):
    """The first password, once, and only from the home network."""
    if not auth.from_home(request) or request.headers.get("x-wandbild") != "1":
        raise Refused(403, "Set Wandbild up from your home network.")
    with auth.door:
        if auth.is_set():
            raise Refused(409, "A password is already set. Sign in with it.")
        auth.check_new(body.get("password"))
        db.put_setting("language", "de" if str(body.get("language")).startswith("de") else "en")
        if body.get("paintings", True):
            library.add_starter()
        if not plan.moments():
            plan.reset_moments()
        auth.set_password(body["password"])  # last: when something above fails, the setup can be tried again
        _sign_in(request, response)
    return _changed()


@door.post("/session")
def sign_in(request: Request, response: Response, body: dict = Body()):
    if request.headers.get("x-wandbild") != "1":
        raise Refused(403, "This request did not come from the app.")
    with auth.door:
        auth.check_password(request, body.get("password"))
        _sign_in(request, response)
    return {"ok": True}


@api.delete("/session")
def sign_out(request: Request, response: Response):
    auth.end_session(request.cookies.get(auth.COOKIE, ""))
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@api.get("/health")
def health():
    checked = [display["checked_at"] for display in walls.every() if display["enabled"]]
    late = any(at is None or time.time() - at > 300 for at in checked)
    return JSONResponse({"ok": not late, "version": __version__}, 503 if late else 200)


# --- today -------------------------------------------------------------------------------------------------------

def _public(display: dict, kinds: dict[str, kit.AddOn]) -> dict:
    kind = kinds.get(display["kind"])
    out = {key: display[key] for key in ("id", "name", "kind", "settings", "secrets", "look", "shows_private", "enabled", "sensor",
                                         "hold", "now", "checked_at")}
    out |= {"kind_name": kind.name if kind else display["kind"], "icon": kind.icon if kind else "display",
            "pulls": bool(kind and kind.pulls), "dims": bool(kind and kind.public()["dims"]), "pairs": bool(kind and kind.pair), "needs": None}
    if kind is None:
        out["needs"] = "missing"
    elif kind.pair and kind.id == "samsung-frame" and not walls.adapter(display).paired():
        out["needs"] = "pairing"
    if kind and kind.pulls:
        out["screen"] = f"/screen/{display['token']}"
    return out


@api.get("/today")
def today():
    """Every display: what it shows now, why, and what comes next."""
    kinds, now, facts = kit.add_ons("display"), datetime.now(), cards.facts()
    pictures = {picture["id"]: picture for picture in library.find()}
    out = []
    for display in walls.every():
        rows = [row for day in plan.week(display, now, facts=facts, days=2) for row in day["moments"]]
        later = [row for row in rows if row["start"] > now.isoformat()]
        shown = (display["now"] or {}).get("picture")
        running = plan.at(now, display["id"])
        if running and running.began and (display["now"] or {}).get("state") == "showing" and not display["hold"] \
                and (not later or running.end.isoformat() < later[0]["start"]):  # a new picture within the same moment
            later = [{"name": running.moment["name"], "show": "new", "start": running.end.isoformat(), "picture": None}]
        after = later[0]["picture"] if later else None
        out.append(_public(display, kinds) | {"next": later[0] if later else None, "picture": pictures.get(shown),
                                              "next_picture": pictures.get(after)})
    return {"displays": out, "pictures": len(pictures), "new": len(library.find(only="new")),
            "problems": [card["name"] for card in cards.every() if card["enabled"] and card["error"]]}


@api.post("/displays/{number}/hold")
def show_now(number: int, body: dict = Body()):
    """Show one picture now ({"picture": 5}), or go dark ({"rest": true}), for `hours` or until taken back."""
    walls.get(number)
    hours = body.get("hours")
    if hours is not None and (isinstance(hours, bool) or not isinstance(hours, (int, float)) or not 0 < hours <= 24 * 60):
        raise walls.Wrong("Choose how long.")
    until = (datetime.now() + timedelta(hours=hours)).isoformat(timespec="seconds") if hours else None
    if body.get("rest") is True:
        walls.hold(number, {"show": "rest", "picture": None, "until": until})
    else:
        picture = library.get(body.get("picture")) if isinstance(body.get("picture"), int) else None
        if picture is None:
            raise walls.Wrong("This picture no longer exists.")
        walls.hold(number, {"show": "art", "picture": picture["id"], "until": until})
    return _changed()


@api.delete("/displays/{number}/hold")
def back_to_plan(number: int):
    walls.get(number)
    walls.hold(number, None)
    return _changed()


@api.post("/displays/{number}/another")
def another(number: int):
    """Hang another picture for the rest of this moment."""
    display = walls.get(number)
    walls.save(number, hold=None, now=(display["now"] or {}) | {"again": time.time(), "seen": time.time()})
    return _changed()


@api.get("/displays/{number}/wall.jpg")
def wall(number: int):
    """What the display shows now, small. Drawn here when the display itself did not need it yet."""
    display = walls.get(number)
    now = engine.work_out(display, datetime.now())
    if now["show"] in ("rest", "leave"):
        raise HTTPException(404, "The display is dark.")
    page = engine.draw(display, now)
    render.jpeg(page)
    return FileResponse(render.file_of(page.id, small=True), headers={"Cache-Control": "private, max-age=60"})


@api.post("/preview")
def preview(body: dict = Body()):
    """How a picture would hang with a look, or what a moment would show. Returns the address of the drawing."""
    display = walls.get(body["display"]) if body.get("display") else {"look": {}}
    picture = library.get(body["picture"]) if isinstance(body.get("picture"), int) else None
    house = look.checked(body["house"]) if "house" in body else db.setting("look", {})
    own = look.checked(body["look"]) if "look" in body else (picture or {}).get("look", {})
    shown = look.checked(body["display_look"]) if "display_look" in body else display["look"]
    fresh = cards.fresh()
    page = render.page(body.get("show") if body.get("show") in ("art", "art_info", "info") else "art", picture,
                       look.resolve(house, shown, own), [fresh[n] for n in body.get("cards") or [] if n in fresh], kit.Home())
    render.jpeg(page)
    return {"image": f"/api/v1/drawn/{page.id}.jpg"}


@api.get("/drawn/{number}.jpg")
def drawn(number: str):
    path = render.file_of(number, small=True)
    if path is None:
        raise HTTPException(404, "This drawing is gone.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400, immutable"})


# --- displays ----------------------------------------------------------------------------------------------------

@api.get("/displays")
def displays():
    kinds = kit.add_ons("display")
    return {"displays": [_public(display, kinds) for display in walls.every()],
            "kinds": [kind.public() for kind in kinds.values()]}


@api.post("/displays")
def new_display(body: dict = Body()):
    number = walls.put(body)
    _changed()
    return _public(walls.get(number), kit.add_ons("display"))


_finding = threading.Lock()


@api.post("/displays/find")
def find_displays(body: dict = Body()):
    """Look for displays of a kind in the home network. It takes a few seconds, adds nothing and changes no device."""
    kind = kit.add_ons("display").get(str(body.get("kind")))
    if kind is None or kind.find is None:
        raise walls.Wrong("This kind of display can't be searched for.")
    if not _finding.acquire(timeout=10):
        raise walls.Wrong("A search is already running. Try again in a moment.")
    try:
        home = kit.Home()
        home.inside = True
        fields = {item.key for item in kind.settings if item.type != "secret"}
        here = [display for display in walls.every() if display["kind"] == kind.id]
        found = []
        for item in islice(kind.find(home), 8):
            settings = {key: value for key, value in item.settings.items() if key in fields}
            if not all(isinstance(value, (str, int, float)) and len(str(value)) <= 4000 for value in settings.values()):
                continue
            same = next((display["name"] for display in here if settings and settings.items() <= display["settings"].items()), None)
            found.append({"name": str(item.name)[:80], "about": str(item.about)[:120], "settings": settings, "display": same})
        return {"found": found}
    except Exception as error:  # noqa: BLE001 - an add-on's search; the address can still be typed
        log.warning("searching for %s failed: %s", kind.id, type(error).__name__)
        return {"found": []}
    finally:
        _finding.release()


@api.patch("/displays/{number}")
def change_display(number: int, body: dict = Body()):
    walls.put(body, number)
    _changed(again="shows_private" in body)
    return _public(walls.get(number), kit.add_ons("display"))


@api.delete("/displays/{number}")
def remove_display(number: int):
    walls.remove(number)
    return _changed()


@api.post("/displays/{number}/pair")
def pair(number: int):
    """Ask the display for permission. Someone allows it on its own screen; GET the same address for the progress."""
    display = walls.get(number)
    with _pairing_lock:
        if _pairing.get(number, {}).get("state") == "running":
            return dict(_pairing[number])
        status = _pairing[number] = {"state": "running", "step": 0, "error": None}

    def work():
        try:
            walls.pair(display, lambda step: status.update(step=step))
            status["state"] = "done"
            runner.nudge()
        except Exception as error:  # noqa: BLE001 - told to the person who waits
            log.warning("pairing display %s failed: %s", number, type(error).__name__)
            status.update(state="failed", error=str(error) if isinstance(error, (kit.DisplayError, walls.Wrong, kit.NeedsSetup))
                          else "The display did not answer.")
        finally:
            walls.forget_if_gone(number)
    threading.Thread(target=work, daemon=True, name=f"pair-{number}").start()
    return dict(status)


@api.get("/displays/{number}/pair")
def pairing(number: int):
    with _pairing_lock:
        status = _pairing.get(number)
    return dict(status) if status else {"state": "none", "step": 0, "error": None}


# --- pictures ----------------------------------------------------------------------------------------------------

@api.get("/pictures")
def pictures(request: Request, q: str = "", tag: str = "", only: str | None = None):
    found = {"pictures": library.find(q, [name for name in tag.split(",") if name], only), "tags": library.tags(),
             "topics": library.TOPICS}
    data = json.dumps(found, ensure_ascii=False, separators=(",", ":")).encode()  # a few thousand: quick, and packed small
    if "gzip" not in request.headers.get("accept-encoding", ""):
        return Response(data, media_type="application/json")
    return Response(gzip.compress(data, 3), media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})


@api.get("/tags")
def tags():
    return {"tags": library.tags()}


@api.post("/pictures")
async def upload(request: Request):
    """One picture as the request's body, its name in the header X-File-Name. Send several requests for several."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > intake.MAX_BYTES:
            return _error(413, "The picture is larger than 60 MB.")
    private = request.headers.get("x-private", "1") != "0"
    tags = [unquote(tag) for tag in request.headers.get("x-tags", "").split(",") if tag]
    added = await run_in_threadpool(library.add, bytes(data), unquote(request.headers.get("x-file-name", "")),
                                    tags=tags, private=int(private))
    return added


@api.patch("/pictures")
def change_pictures(body: dict = Body()):
    """{"ids": [1, 2], "change": {"add_tags": ["mia"], "topic": "people", "private": true}}"""
    changed = library.change(_ids(body), body.get("change") or {})
    _changed(again=True)
    return {"pictures": changed, "tags": library.tags()}


@api.post("/pictures/remove")
def remove_pictures(body: dict = Body()):
    library.remove(_ids(body))
    return _changed()


def _ids(body: dict) -> list[int]:
    ids = body.get("ids")
    if not isinstance(ids, list) or not ids or any(isinstance(n, bool) or not isinstance(n, int) for n in ids):
        raise library.Wrong("Choose at least one picture.")
    return ids


@api.get("/pictures/{sha}/{size}.jpg")
def picture_file(sha: str, size: str):
    path = library.file_of(sha, thumb=size == "small")
    if size not in ("small", "large") or not path.is_file():
        raise HTTPException(404, "This picture no longer exists.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000, immutable"})


# --- museums -----------------------------------------------------------------------------------------------------

@api.get("/museums")
def museums():
    off = db.setting("museums_off", [])
    return {"museums": [{"id": f"{source.id}:{museum.id}", "source": source.id, "from": source.name, "name": museum.name, "country": museum.country,
                         "on": f"{source.id}:{museum.id}" not in off}
                        for source in kit.add_ons("art").values() for museum in source.museums]}


@api.put("/museums")
def choose_museums(body: dict = Body()):
    """The museums a search leaves out, as a list of ids in `off`."""
    known = {museum["id"] for museum in museums()["museums"]}
    off = body.get("off")
    if not isinstance(off, list) or not all(isinstance(number, str) and number in known for number in off):
        raise HTTPException(422, "This museum is not installed.")
    db.put_setting("museums_off", sorted(set(off)))
    return museums()


@api.get("/museums/{source}")
def search(source: str, q: str, page: int = Query(0, ge=0, le=100)):
    """One page of works. `more` says whether there is another one."""
    found = kit.add_ons("art").get(source)
    if found is None:
        raise HTTPException(404, "This museum is not installed.")
    off = db.setting("museums_off", [])
    home = kit.Search(page, [museum.id for museum in found.museums if f"{source}:{museum.id}" not in off])
    works = found.make(q[:100], home) if home.museums and q.strip() else []
    with db.connect() as c:
        here = {row["origin_id"] for row in c.execute("SELECT origin_id FROM pictures WHERE origin=?", (source,))}
    with _found:
        for work in works:
            _works[(source, work.id)] = work
            _works.move_to_end((source, work.id))
        while len(_works) > 2000:
            _works.popitem(last=False)
    return {"more": home.more and page < 100, "works": [{"id": work.id, "source": source, "museum": work.credit, "licence": work.licence, "title": work.title, "artist": work.artist, "date": work.date, "url": work.url,
                       "thumb": f"/api/v1/museums/{source}/{work.id}.jpg", "here": work.id in here} for work in works]}


_found = threading.Lock()  # several museums are searched at the same time
_thumbs = ThreadPoolExecutor(2, "thumbs")  # a page has many: they wait here, and not where every other request is answered


def _work(source: str, number: str) -> kit.Work:
    with _found:
        work = _works.get((source, number))
    if work is None:
        raise HTTPException(404, "Search again.")
    return work


@api.get("/museums/{source}/{number}.jpg")
async def museum_thumb(source: str, number: str):
    """The museum's small picture, fetched by the server, so that the museum does not see who looks."""
    work = _work(source, number)
    data = await asyncio.get_running_loop().run_in_executor(_thumbs, lambda: kit.Home().picture(work.thumb))
    if intake.kind_of(data) != "JPEG":
        raise HTTPException(404, "There is no picture.")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@api.post("/museums/{source}/{number}")
def add_work(source: str, number: str):
    work = _work(source, number)
    added = library.add(kit.Home().picture(work.image, limit=intake.MAX_BYTES), origin=source, origin_id=work.id, title=work.title,
                        artist=work.artist, date=work.date, credit=work.credit, url=work.url, licence=work.licence, private=0)
    _changed()
    return added


# --- photo albums ------------------------------------------------------------------------------------------------

@api.get("/albums")
def album_sources():
    """The places with albums, and which of them are connected."""
    return {"sources": albums.sources()}


@api.get("/albums/{source}")
def album_list(source: str):
    return {"albums": albums.offered(source)}


@api.put("/albums/{source}")
def connect_albums(source: str, body: dict = Body()):
    """Connect, or change the connection. It is tried first; a secret that is left out keeps its value."""
    albums.connect(source, body.get("settings") or {})
    return {"albums": albums.offered(source)}


@api.put("/albums/{source}/chosen")
def choose_albums(source: str, body: dict = Body()):
    """The albums whose photos hang. Photos of an album that is left out leave Wandbild."""
    albums.choose(source, body.get("albums"))
    return {"ok": True}


@api.post("/albums/{source}/look")
def look_at_albums(source: str):
    """Look for new photos now, and try those again that could not be read."""
    albums.look(source)
    return {"ok": True}


@api.delete("/albums/{source}")
def disconnect_albums(source: str):
    albums.disconnect(source)
    return {"ok": True}


# --- suggested tags ------------------------------------------------------------------------------------------------

@api.get("/suggestions")
def suggestions():
    """The service, what it may do, what it spent this month, and every picture with tags that wait for a decision."""
    return suggest.overview()


@api.put("/suggestions/service/{service}")
def connect_tagger(service: str, body: dict = Body()):
    """Connect a service, or change its settings. It is tried first, without a picture."""
    suggest.connect(service, body.get("settings") or {})
    return suggest.overview()


@api.patch("/suggestions/service")
def change_tagger(body: dict = Body()):
    """{"private": false, "new": true, "limit": 5}"""
    suggest.choose(body)
    return suggest.overview()


@api.delete("/suggestions/service")
def disconnect_tagger():
    suggest.disconnect()
    return {"ok": True}


@api.post("/suggestions/ask")
def ask_for_tags(body: dict = Body()):
    """{"ids": [1, 2]}, or {"older": true} for every picture that was never looked at."""
    return {"asked": suggest.ask(None if body.get("older") is True else _ids(body))}


@api.post("/suggestions/stop")
def stop_tagger():
    suggest.stop()
    return {"ok": True}


@api.post("/suggestions/decide")
def decide_on_tags(body: dict = Body()):
    """{"decisions": [{"picture": 7, "tags": ["sea"]}]}: these are added, the other suggestions are left out for good."""
    done = suggest.decide(body.get("decisions"))
    _changed(again=True)
    return {"pictures": [library.get(picture) for picture in done], "tags": library.tags()}


# --- the plan ----------------------------------------------------------------------------------------------------

@api.get("/plan")
def the_plan():
    return {"moments": plan.moments(), "days": list(plan.special_days().values()), "rules": plan.rules(),
            "cards": [{"id": card["id"], "name": card["name"]} for card in cards.every()],
            "custom_rules": plan.custom_rules(), "rule_kinds": [kind.public() for kind in kit.add_ons("rule").values()],
            "layouts": [found.public() for found, _ in collage.layouts().values()]}


@api.get("/plan/week")
def week(display: int, days: int = 7):
    ahead = plan.week(walls.get(display), datetime.now(), facts=cards.facts(), days=min(max(days, 1), 14))
    hang = {number for day in ahead for row in day["moments"] for number in [row["picture"], *row["pictures"]]}
    return {"days": ahead, "pictures": {picture["id"]: picture for picture in library.find() if picture["id"] in hang}}


@api.post("/plan/moments")
def new_moment(body: dict = Body()):
    number = plan.put_moment(body)
    _changed()
    return {"id": number}


@api.patch("/plan/moments/{number}")
def change_moment(number: int, body: dict = Body()):
    plan.put_moment(body, number)
    return _changed(again=True)


@api.delete("/plan/moments/{number}")
def remove_moment(number: int):
    plan.remove_moment(number)
    return _changed()


@api.post("/plan/reset")
def reset_plan():
    plan.reset_moments([card["id"] for card in cards.every() if card["enabled"]])
    return _changed()


@api.put("/plan/days/{day}")
def mark_day(day: date, body: dict = Body()):
    """{"day": "free", "name": "Holiday"}; {"day": null} removes the mark."""
    plan.set_day(day, body.get("day"), str(body.get("name") or ""))
    return _changed()


@api.post("/plan/rules")
def new_rule(body: dict = Body()):
    number = plan.put_rule(None, body)
    _changed(again=True)
    return {"id": number}


@api.patch("/plan/rules/{number}")
def change_rule(number: str, body: dict = Body()):
    plan.put_rule(number, body)
    return _changed(again=True)


@api.delete("/plan/rules/{number}")
def reset_rule(number: str):
    plan.reset_rule(number)
    return _changed(again=True)


@api.post("/plan/custom-rules")
def new_custom_rule(body: dict = Body()):
    """{"rule": "custom", "settings": {"show": "art", "use": "only", "tags": ["wide"]}}"""
    number = plan.put_custom_rule(body)
    _changed(again=True)
    return {"id": number}


@api.patch("/plan/custom-rules/{number}")
def change_custom_rule(number: int, body: dict = Body()):
    plan.put_custom_rule(body, number)
    return _changed(again=True)


@api.delete("/plan/custom-rules/{number}")
def remove_custom_rule(number: int):
    plan.remove_custom_rule(number)
    return _changed(again=True)


# --- plug-ins and their cards ------------------------------------------------------------------------------------

@api.get("/cards")
def every_card():
    return {"cards": cards.every(), "plugins": [plugin.public() | {"sample": _sample(plugin.id)}
                                                for plugin in kit.add_ons("plugin").values()],
            "problems": kit.problems(), "folder": str(db.data_dir() / "plugins")}


def _sample(plugin: str) -> dict | None:
    try:
        return cards.sample(plugin)
    except kit.NeedsSetup:
        return None


@api.post("/cards/try")
def try_card(body: dict = Body()):
    """What a plug-in would say with these settings. Nothing is saved."""
    return {"card": cards.try_out(str(body.get("plugin")), body.get("settings") or {}, body.get("id"))}


@api.post("/cards")
def new_card(body: dict = Body()):
    """A new card is shown at once in every moment that carries information."""
    number = cards.put(body)
    for moment in plan.moments():
        if moment["show"] in ("art_info", "info"):
            plan.put_moment({"cards": [*moment["cards"], number]}, moment["id"])
    cards.update(number)
    _changed()
    return cards.get(number)


@api.patch("/cards/{number}")
def change_card(number: int, body: dict = Body()):
    cards.put(body, number)
    cards.update(number)
    _changed()
    return cards.get(number)


@api.delete("/cards/{number}")
def remove_card(number: int):
    for moment in plan.moments():
        if number in moment["cards"]:
            plan.put_moment({"cards": [card for card in moment["cards"] if card != number]}, moment["id"])
    walls.forget_card(number)
    cards.remove(number)  # last: when the app stops in between, no moment names a card that is gone
    return _changed()


# --- settings ----------------------------------------------------------------------------------------------------

@api.get("/settings")
def settings():
    return {"language": db.setting("language", "en"), "southern": db.setting("southern", False),
            "holidays": db.setting("holidays", ""), "look": look.SHIPPED | db.setting("look", {}), "look_default": look.SHIPPED,
            "api_key": bool(db.setting("api_key")), "version": __version__, "folder": str(db.data_dir()),
            "icons": icons.PATHS, "sample": library.sample()}


@api.patch("/settings")
def change_settings(body: dict = Body()):
    good = {"language": lambda v: v in ("en", "de"), "southern": lambda v: isinstance(v, bool),
            "holidays": lambda v: isinstance(v, str) and (not v or re.match(r"(https?|webcal)://", v)) and len(v) < 2000,
            "look": lambda v: v is None or look.checked(v) is not None}
    for key, value in body.items():
        if key not in good or not good[key](value):
            raise library.Wrong("This address does not work. It starts with https://." if key == "holidays"
                                else "This setting cannot be saved.")
    for key, value in body.items():
        db.put_setting(key, value if value != "" else None)
    if body.get("holidays"):
        engine.holidays()
    return settings() | _changed(again="southern" in body)


@api.post("/password")
def change_password(request: Request, response: Response, body: dict = Body()):
    with auth.door:
        auth.check_password(request, body.get("old"))
        auth.set_password(body.get("new"))
        _sign_in(request, response)
    return {"ok": True}


@api.post("/key")
def new_key():
    """A key for programs, shown once. A new one replaces the old one."""
    return {"key": auth.new_key()}


@api.delete("/key")
def remove_key():
    db.put_setting("api_key", None)
    return {"ok": True}


# --- backup ------------------------------------------------------------------------------------------------------

TICKET = {"name": "X-Ticket", "in": "header", "required": True, "schema": {"type": "string"}}


@api.post("/backup")
def backup_ticket(request: Request, body: dict = Body()):
    """The password once more, for a ticket that is good for one download within ten minutes: a backup holds every secret of the house."""
    auth.check_password(request, body.get("password"))
    return {"ticket": backup.ticket()}


def _ticket(ticket: str, once: bool = False) -> None:
    if not (backup.use(ticket) if once else backup.valid(ticket)):
        raise Refused(403, "Enter the password again.")


@api.get("/backup", response_class=StreamingResponse, responses={200: {"content": {"application/x-tar": {}}}})
def download_backup(ticket: str = ""):
    """Everything in one tar file: pictures, settings, secrets and your own add-ons."""
    _ticket(ticket)
    backup.ready()
    _ticket(ticket, once=True)
    return StreamingResponse(backup.write(), media_type="application/x-tar",
                             headers={"Content-Disposition": f'attachment; filename="{backup.name()}"'})


@api.post("/restore", openapi_extra={
    "parameters": [TICKET], "requestBody": {"required": True, "content": {"application/x-tar": {"schema": {"type": "string", "format": "binary"}}}}})
async def check_backup(request: Request):
    """A backup as the request's body, the ticket in the header X-Ticket. It is checked, and nothing is changed yet."""
    _ticket(request.headers.get("x-ticket", ""))
    pipe = backup.Pipe()

    def check() -> dict:
        try:
            return backup.check(pipe)
        finally:
            pipe.stop()  # what still comes in is read and dropped, so the browser gets the answer
    work = asyncio.ensure_future(run_in_threadpool(check))
    try:
        async for part in request.stream():
            if part and not work.done():
                await run_in_threadpool(pipe.give, part)
        await run_in_threadpool(pipe.give, None)
    except BaseException:  # the browser went away
        pipe.stop()
        await asyncio.gather(work, return_exceptions=True)
        raise
    return await work


@api.post("/restore/now", openapi_extra={"parameters": [TICKET]})
def restore_now(request: Request, body: dict = Body()):
    """Put the checked backup in the place of what is here: `id` is the one its check gave. Wandbild starts again for it."""
    _ticket(request.headers.get("x-ticket", ""))
    backup.accept(str(body.get("id") or ""))
    if backup.restart:
        threading.Timer(0.5, backup.restart).start()  # after this answer
    return {"restarts": bool(backup.restart)}


# --- web screens -------------------------------------------------------------------------------------------------

def _screen(token: str) -> dict:
    display = walls.by_token(token)
    if display is None:
        raise HTTPException(404, "This screen was removed. Open Wandbild for its new address.")
    return display


@app.get("/screen/{token}", response_class=HTMLResponse)
def screen(token: str):
    _screen(token)
    return HTMLResponse((WEB / "screen.html").read_text(encoding="utf-8"))


@app.get("/screen/{token}/now")
def screen_now(token: str):
    now = _screen(token)["now"] or {}
    picture = now.get("drawn")
    return {"show": "nothing" if now.get("state") == "resting" else "same" if not picture else "picture",  # null: being drawn
            "picture": picture if picture and render.file_of(picture) else None}


@app.get("/screen/{token}/{number}.jpg")
def screen_picture(token: str, number: str):
    path = render.file_of(number) if (_screen(token)["now"] or {}).get("drawn") == number else None
    if path is None:
        raise HTTPException(404, "This picture is no longer shown.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400, immutable"})


app.include_router(door)
app.include_router(api)


# --- the pages ---------------------------------------------------------------------------------------------------

PAGES = {file.relative_to(WEB).as_posix(): file for file in WEB.rglob("*") if file.is_file() and not file.name.startswith(".")}


@app.get("/{path:path}", include_in_schema=False)
def page(path: str):
    file = PAGES.get(path or "index.html")  # looked up, so an address never becomes a path
    if file is None:
        raise HTTPException(404, "There is nothing here.")
    kind = {".webmanifest": "application/manifest+json", ".woff2": "font/woff2", ".js": "text/javascript"}.get(file.suffix)
    return FileResponse(file, media_type=kind or mimetypes.guess_type(file.name)[0], headers={"Cache-Control": "no-cache"})


def schema() -> dict:
    """The OpenAPI description, written to docs by `python -m wandbild openapi`."""
    return json.loads(json.dumps(app.openapi()))
