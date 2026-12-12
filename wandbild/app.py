"""Authenticated API plus the self-hosted PWA shell."""
import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from typing import Literal

from . import __version__, calendars, callers, compose, daytype, displays, engine, gallery, layouts, notice, playlist, plugins, render, store

ROOT = Path(__file__).resolve().parent.parent
bearer = HTTPBearer(auto_error=False)


log = logging.getLogger(__name__)


def start_engine(app: FastAPI) -> engine.Engine | None:
    """The engine runs only with APP_ENGINE=1 (ADR 0007). It uses the display adapters (wandbild.displays) and the renderer,
    unless app.state carries others (the tests)."""
    if os.environ.get("APP_ENGINE") != "1":
        return None
    factory = getattr(app.state, "tv_factory", None) or displays.factory
    if os.environ.get("APP_PLUGINS") != "1":
        log.warning("APP_PLUGINS is not 1: nothing fetches data, so every block of a layout screen says it has none")
    composer = compose.Composer(compose.runner_data(getattr(app.state, "plugins", None)))
    renderer = getattr(app.state, "render", None) or render.Renderer(composer=composer)
    machine = engine.Engine(factory, renderer)
    machine.start()
    return machine


def start_plugins(app: FastAPI) -> plugins.Runner:
    """The plug-ins are found on every start, for the preview; they are fetched only with APP_PLUGINS=1."""
    runner = plugins.Runner(plugins.discover())
    app.state.plugins = runner
    if os.environ.get("APP_PLUGINS") == "1":
        try:
            runner.start()
        except Exception:  # noqa: BLE001 - the app answers without fetched data; the preview says it is old
            log.exception("plug-in runner not started")
    return runner


def start_notice(app: FastAPI, runner: plugins.Runner) -> notice.Notifier | None:
    """The something-wrong notice runs only with TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID set, also without
    the engine. The app starts when it cannot."""
    notifier = getattr(app.state, "notifier", None) or notice.from_env(runner)
    if notifier is None:
        return None
    try:
        notifier.start()
    except Exception:  # noqa: BLE001 - the app answers without the notice
        log.exception("notice not started")
        return None
    return notifier


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.migrate()
    runner = start_plugins(app)
    machine = notifier = None
    try:
        notifier = start_notice(app, runner)
        machine = start_engine(app)
        yield
    finally:
        if notifier:
            await asyncio.to_thread(notifier.stop)
        if machine:
            await asyncio.to_thread(machine.stop)  # waits for a running upload; selects nothing after it
        await asyncio.to_thread(runner.stop)


app = FastAPI(title="Wandbild", lifespan=lifespan)


def _authenticate(token: str) -> callers.Caller | None:
    try:
        return callers.authenticate(token)
    except sqlite3.Error as error:  # a locked, read-only or unmigrated store: no answer is better than a wrong one
        log.warning("callers cannot be read: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The caller store cannot be read") from None


def caller(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> callers.Caller:
    """The live caller behind the bearer token. A display caller belongs to one display and gets 403 here."""
    found = _authenticate(credentials.credentials if credentials else "")
    if found is None:
        raise HTTPException(status_code=401, detail="Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})
    if found.role == "display":
        raise HTTPException(status_code=403, detail="A display token reaches only its own screen")
    return found


def require_role(*roles: str):
    """A dependency that lets only these roles through (403 for the rest); every write route uses it."""
    def check(found: callers.Caller = Depends(caller)) -> callers.Caller:
        if found.role not in roles:
            raise HTTPException(status_code=403, detail="This role may not do that")
        return found
    return check


def display_token(tv_id: int, token: str | None = None,
                  credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> callers.Caller:
    """A display's own token, as a bearer or `?token=`: only a live display caller of exactly this display."""
    found = _authenticate(credentials.credentials if credentials else token or "")
    if found is None or found.role != "display" or found.tv_id != tv_id:
        raise HTTPException(status_code=401, detail="Invalid display token", headers={"WWW-Authenticate": "Bearer"})
    return found


def require_token(found: callers.Caller = Depends(caller)) -> None:
    """The routes not yet under /api/v1 (#3 slice 3 moves them) keep one check: any live non-display caller."""


@app.get("/api/v1/me")
def me(found: callers.Caller = Depends(caller)) -> dict:
    return {"name": found.name, "role": found.role, "person_id": found.person_id}


@app.get("/health", dependencies=[Depends(require_token)])
def health():
    return {"status": "ok", "version": __version__, "store": store.health()}


@app.get("/tv", dependencies=[Depends(require_token)])
def tv_status(at: datetime | None = None):
    """Every TV's status for the bar, from the store only: this never talks to a TV. `at` is the clock for
    `stale` only (the tests); the status is always the newest check."""
    try:
        now = playlist.local(at) if at else datetime.now(playlist.TZ)
    except OverflowError:
        raise HTTPException(status_code=422, detail="at is out of range") from None
    if at and not 2000 <= now.year <= 2100:
        raise HTTPException(status_code=422, detail="at is out of range")
    stale_after = max(3 * engine.interval(), 180)
    result = []
    for tv in store.tv_names():
        status = store.tv_status(tv["id"], now, stale_after)
        picture = status.pop("picture")
        status.pop("result", None)  # the notice's, not part of the bar's contract
        status.pop("reason", None)
        result.append({"id": tv["id"], "name": tv["name"], **status,
                       "picture": f"/tv/{tv['id']}/picture?content_id={quote(picture)}" if picture else None})
    return {"tvs": result}


@app.get("/tv/{tv_id}/picture", dependencies=[Depends(require_token)])
def tv_picture(tv_id: int, content_id: str):
    """Our rendered picture with this content id, as the bar's thumbnail; never asks the TV for one."""
    file = store.picture_file(tv_id, content_id)
    if file is None:
        raise HTTPException(status_code=404, detail="no such picture of ours")
    return FileResponse(file, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


SAMPLE = playlist.load_sample()


@app.get("/preview/plugins/{name}", dependencies=[Depends(require_token)])
def plugin_data(name: str, source: Literal["sample", "live"] = "live") -> dict:
    """A plug-in's invented sample data or its last good data with its time; read-only."""
    try:
        found = getattr(app.state, "plugins", None)  # None when the app runs without its lifespan
        if found is None:
            raise HTTPException(status_code=503, detail="Plug-ins are not running")
        found = found.data(name, source)
    except (sqlite3.Error, OSError, ValueError, TypeError) as error:  # a locked store, a bad row, a bad sample file
        log.warning("plug-in %s cannot be read: %s: %s", name, type(error).__name__, error)
        raise HTTPException(status_code=503, detail="Plug-in data cannot be read") from None
    if found is None:
        raise HTTPException(status_code=404, detail="No such plug-in")
    return found


@app.get("/preview/gallery", dependencies=[Depends(require_token)])
def preview_gallery() -> HTMLResponse:
    """Every plug-in folder as a card with its sample (#88); never composed, so no vault picture reaches it."""
    page, _ = gallery.build()
    return HTMLResponse(page)


@app.get("/preview/layouts/{layout_id}", dependencies=[Depends(require_token)])
def layout_picture(layout_id: str, source: Literal["sample", "live"] = "live", day: date | None = None):
    """A layout composed from the plug-ins' sample or last good data and rendered at 1920 x 1080. It is a
    preview: it never changes which vault picture a block keeps (remember=False), and its files are not kept."""
    try:
        layouts.load(layout_id)
    except layouts.LayoutError as error:
        if "no such layout file" in str(error):
            raise HTTPException(status_code=404, detail="No such layout") from None
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _layout_preview(layout_id, source, day)


@app.get("/preview/sheet", dependencies=[Depends(require_token)])
def preview_sheet(source: Literal["sample", "live"] = "live", day: date | None = None):
    """Every block once on three walls, 1920 x 3240, for the maintainer's one approval of the blocks."""
    return _layout_preview(list(compose.SHEET), source, day)


def _layout_preview(layout_id, source: str, day: date | None) -> Response:
    when = day or datetime.now(playlist.TZ).date()
    try:
        data = compose.preview(layout_id, getattr(app.state, "plugins", None), source, when)
    except (render.RenderError, sqlite3.Error, OSError, TypeError, KeyError, ValueError, IndexError,
            AttributeError) as error:
        log.warning("layout preview %s not rendered: %s", layout_id, type(error).__name__)
        raise HTTPException(status_code=503, detail="The layout could not be rendered") from None
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.get("/daytypes", dependencies=[Depends(require_token)])
def daytypes(days: int = 14, at: datetime | None = None):
    """Each child's day type and the TV's for the coming days (#11, WF07), with each calendar's state. Read
    through calendars.load, so the request never waits for a calendar: it gets the data there is."""
    if not 1 <= days <= 62:
        raise HTTPException(status_code=422, detail="days must be 1 to 62")
    try:
        now = playlist.local(at) if at else datetime.now(playlist.TZ)
        weekdays = SAMPLE["weekdays"]
        try:
            stored = store.preview_playlist()
            weekdays = stored["weekdays"] if stored else weekdays
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as error:
            log.warning("daytypes: stored playlist not read, sample weekdays used: %s", type(error).__name__)
        types = calendars.load(weekdays=weekdays)  # the real clock decides a read, never `at`
        row = calendars.stored()
        data = row[0] if row and calendars.usable(row[0]) else None
        try:
            sources = calendars.config()[0]
        except Exception as error:  # noqa: BLE001 - a bad plan: the days still answer
            log.warning("daytypes: calendars not set up: %s: %s", type(error).__name__, error)
            sources = ()
        result = []
        for offset in range(days):
            day = now.date() + timedelta(days=offset)
            children = types(day)
            covered = bool(sources) and calendars.covers(data, day, sources)
            result.append({"date": day.isoformat(), "children": children, "house": daytype.house(children),
                           "source": "calendar" if covered else "weekdays"})
    except OverflowError:
        raise HTTPException(status_code=422, detail="at is out of range") from None
    states = (data or {}).get("sources") if isinstance((data or {}).get("sources"), dict) else {}
    failing = set((data or {}).get("failing") or ())
    listed = []
    for source in sources:
        state = states.get(source["name"]) if isinstance(states.get(source["name"]), dict) else {}
        listed.append({"name": source["name"], "kind": source["kind"], "ready": calendars.ready(source),
                       "fetched_at": state.get("fetched_at") if states else (row[1].isoformat() if row and data else None),
                       "error": state.get("error"), "failing": source["name"] in failing})
    return {"at": now.isoformat(), "days": result, "calendars": listed}


@app.get("/preview", dependencies=[Depends(require_token)])
def preview(hours: int = 12, at: datetime | None = None):
    """The coming slots with their screens, from the stored playlist (the first TV's), or the sample while none
    is stored; the day types come from the calendars, which this may read again from Home Assistant when
    they are older than 6 hours."""
    if hours not in playlist.HOURS:
        raise HTTPException(status_code=422, detail=f"hours must be one of {playlist.HOURS}")
    try:
        at = playlist.local(at) if at else datetime.now(playlist.TZ)
        body, timeline = SAMPLE, None
        try:
            stored = store.preview_playlist()
            if stored:
                timeline = playlist.timeline(stored, at, hours, calendars.load(weekdays=stored["weekdays"]))
                body = stored
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            log.warning("preview: reading or resolving the stored playlist failed, showing the sample: %s: %s",
                        type(error).__name__, error)
        if timeline is None:
            timeline = playlist.timeline(SAMPLE, at, hours, calendars.load(weekdays=SAMPLE["weekdays"]))
        for entry in timeline:
            entry.pop("html", None)  # the renderer's page, not part of the preview (docs/contract.md)
            entry.pop("layout", None)  # likewise the layout file a screen is composed from
    except OverflowError:  # a time at the very edge of the calendar
        raise HTTPException(status_code=422, detail="at is out of range") from None
    return {
        "at": at.isoformat(),
        "hours": hours,
        "sample": body is SAMPLE,
        "timeline": timeline,
    }


app.mount("/design", StaticFiles(directory=ROOT / "design"), name="design")
app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
