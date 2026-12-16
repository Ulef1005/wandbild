"""Authenticated API plus the self-hosted PWA shell."""
import asyncio
import base64
import threading
import functools
import ipaddress
import json
import logging
import os
import re
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import UTC, date as date_type, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from fastapi import Body, Depends, FastAPI, HTTPException, Path as PathParam, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from typing import Annotated, Literal

from .plugins import configured, http as plugin_http
from . import __version__, designs, artrules, artsearch, artselect, artsettings, calendars, callers, cards, imports, tags, config_store, connections, setupstatus, compose, daytype, displays, displaysetup, engine, gallery, logfilter, notice, pairing, people, playlist, plugins, refresh, render, retag, setuplink, store, templates, thumb, upload, vault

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
        log.warning("APP_PLUGINS is not 1: nothing fetches data, so every block of a template screen says it has none")
    composer = compose.Composer(compose.runner_data(getattr(app.state, "plugins", None)),
                                design_for=compose.runner_designs(getattr(app.state, "plugins", None)))
    renderer = getattr(app.state, "render", None) or render.Renderer(composer=composer)
    machine = engine.Engine(factory, renderer)
    machine.start()
    return machine


def start_plugins(app: FastAPI) -> plugins.Runner:
    """The plug-ins are found on every start, for the preview; they are fetched only with APP_PLUGINS=1."""
    folders = plugins.discover()
    runner = plugins.Runner(folders + configured.load(taken=set(plugins.folder_names())))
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
    if os.environ.get("APP_HOME_ONLY") != "0" and not _trusted_proxies():
        log.warning("APP_TRUSTED_PROXIES is empty: the home-network rule sees the address of the peer. Behind a reverse "
                    "on this host that is 127.0.0.1, so every request counts as home: set it to the proxy's address")
    runner = start_plugins(app)
    machine = notifier = watching = watch = None
    try:
        notifier = start_notice(app, runner)
        machine = app.state.engine = start_engine(app)
        await asyncio.to_thread(imports.sweep_staging)  # an upload a restart cut off is forgotten
        imports.kick()  # an import a restart cut short goes on
        watching = threading.Event()
        watch = imports.watch(watching)  # the 1st of the next month wakes an import the cap paused
        yield
    finally:
        if watching is not None:
            watching.set()
            await asyncio.to_thread(watch.join, 10)  # it may be mid-round: wait before the rest stops
        if notifier:
            await asyncio.to_thread(notifier.stop)
        app.state.engine = None  # nothing to wake once it stops: Try now answers 503
        if machine:
            await asyncio.to_thread(machine.stop)  # waits for a running upload; selects nothing after it
        await asyncio.to_thread(runner.stop)


app = FastAPI(title="Wandbild", version=__version__, lifespan=lifespan,
              openapi_url="/api/v1/openapi.json", docs_url=None, redoc_url=None)  # the docs are docs/openapi.json on the site


HOME_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",  # private, loopback, link-local
    "::1/128", "fc00::/7", "fe80::/10",
    "100.64.0.0/10"))  # shared CGNAT space, which Tailscale uses: the maintainer counts a tailnet as home (2026-12-13)


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        found = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return found.ipv4_mapped or found if isinstance(found, ipaddress.IPv6Address) else found


def _trusted_proxies() -> list:
    return list(_parse_proxies(os.environ.get("APP_TRUSTED_PROXIES", "")))


@functools.lru_cache(maxsize=8)
def _parse_proxies(value: str) -> tuple:
    """Parsed once per value, so a typo is logged once and not at request rate."""
    networks = []
    for number, item in enumerate(value.split(","), start=1):
        if item.strip():
            try:
                networks.append(ipaddress.ip_network(item.strip(), strict=False))
            except ValueError:  # the entry itself stays out of the log: it comes from the environment
                log.warning("APP_TRUSTED_PROXIES: entry %d is not an address", number)
    return tuple(networks)


def client_address(peer: str | None, forwarded: str | None):
    """The address a request comes from. X-Forwarded-For counts only when the peer is a trusted proxy
    (APP_TRUSTED_PROXIES); then the rightmost entry that is not itself a trusted proxy is the client."""
    address = _address(peer or "")
    if address is None:
        return None
    proxies = _trusted_proxies()
    if not forwarded or not any(address in net for net in proxies):
        return address
    for hop in reversed(forwarded.split(",")):
        if not hop.strip():
            continue  # an empty element, as in "192.168.1.5,"
        hop_address = _address(hop.split("%")[0])  # an IPv6 zone id is no part of the address
        if hop_address is None:
            return None
        if not any(hop_address in net for net in proxies):
            return hop_address
    return address


@app.middleware("http")
async def home_network_only(request: Request, call_next):
    """The API answers on the home network only (APP_HOME_ONLY=0 turns this off, for the tests)."""
    if request.url.path.startswith("/api/") and os.environ.get("APP_HOME_ONLY") != "0":
        address = client_address(request.client.host if request.client else None, request.headers.get("x-forwarded-for"))
        if address is None or not any(address in net for net in HOME_NETWORKS):
            return JSONResponse({"detail": "The API answers on the home network only"}, status_code=403)
    return await call_next(request)


def _authenticate(token: str, display_only: bool = False) -> callers.Caller | None:
    try:
        return callers.authenticate(token, display_only=display_only)
    except sqlite3.Error as error:  # a locked, read-only or unmigrated store: no answer is better than a wrong one
        log.warning("callers cannot be read: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The caller store cannot be read") from None


logfilter.install()  # no query string in any log line
access = logging.getLogger("wandbild.access")
access.setLevel(logging.INFO)  # the root logger is not configured: a write line needs its own level (run.py gives it a handler)  # one line per write: who, what, the answer; never a token or a query


@app.middleware("http")
async def log_writes(request: Request, call_next):
    """One line per write to /api/ naming the caller; a refused call of any method is logged too. The path is
    logged without its query (a display token may travel there) and uvicorn's own access log is off (run.py)."""
    status = 500  # a handler that raises is a failed write too
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        path = request.url.path
        if path.startswith("/api/"):
            write = request.method not in ("GET", "HEAD", "OPTIONS")
            if write or status in (401, 403):
                who = getattr(request.state, "caller_name", None)
                access.log(logging.INFO if write and status < 400 else logging.WARNING,
                           "%s %s -> %s by %s", request.method, path.replace("\n", " ").replace("\r", " "), status,
                           repr(who) if who else "nobody")


def caller(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> callers.Caller:
    """The live caller behind the bearer token. A display caller belongs to one display and gets 403 here."""
    found = _authenticate(credentials.credentials if credentials else "")
    request.state.caller_name = found.name if found else None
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


def display_token(tv_id: int, request: Request, token: str | None = None,
                  credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> callers.Caller:
    """A display's own token, as a bearer or `?token=`: only a live display caller of exactly this display."""
    found = _authenticate(credentials.credentials if credentials else token or "")
    request.state.caller_name = found.name if found else None
    if found is None or found.role != "display" or found.tv_id != tv_id:
        raise HTTPException(status_code=401, detail="Invalid display token", headers={"WWW-Authenticate": "Bearer"})
    return found


@app.get("/api/v1/me")
def me(found: callers.Caller = Depends(caller)) -> dict:
    return {"name": found.name, "role": found.role, "person_id": found.person_id}


class NewCaller(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    role: str
    person_id: int | None = None


@app.get("/api/v1/callers", dependencies=[Depends(require_role("admin"))])
def list_callers() -> JSONResponse:
    """The admin and family callers (a display's token is managed under its display), revoked ones included with
    `revoked_at`. Never a token."""
    try:
        return JSONResponse({"callers": callers.people_callers()}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.post("/api/v1/callers", status_code=201, dependencies=[Depends(require_role("admin"))])
def create_caller(body: NewCaller) -> JSONResponse:
    """A new admin or family caller; its `token` is in this answer only. 409 for a name a live caller holds, 422 for
    a role other than admin or family."""
    name = body.name.strip()
    if not 1 <= len(name) <= 100:
        raise HTTPException(status_code=422, detail="The name must be 1 to 100 characters")
    if body.role not in ("admin", "family"):
        raise HTTPException(status_code=422, detail="The role is admin or family")
    if name.lower().startswith("display-") or any(ord(char) < 32 for char in name):
        raise HTTPException(status_code=422, detail="The name may not start with display- or hold control characters")
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        raise HTTPException(status_code=422, detail="The name is not valid text") from None
    try:
        return JSONResponse(callers.create_person_caller(name, body.role, body.person_id), status_code=201,
                            headers=NO_STORE)
    except ValueError as error:
        raise HTTPException(status_code=409, detail="A live caller has this name, or the person does not exist") from error
    except OverflowError:
        raise HTTPException(status_code=422, detail="The person is not a valid id") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


@app.delete("/api/v1/callers/{caller_id}", dependencies=[Depends(require_role("admin"))])
def revoke_caller(caller_id: int) -> JSONResponse:
    """Revoke a live admin or family caller: its token stops working at once. 404 for an unknown, already revoked or
    display caller; 409 for the last live Admin."""
    try:
        found = callers.revoke_person_caller(caller_id)
    except callers.LastAdmin:
        raise HTTPException(status_code=409, detail="This is the last Admin: make another Admin first") from None
    except OverflowError:
        raise HTTPException(status_code=404, detail="No such live caller") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    if found is None:
        raise HTTPException(status_code=404, detail="No such live caller")
    return JSONResponse(found, headers=NO_STORE)



class NewPerson(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    kind: str
    colour: str | None = None
    birthday: str | None = None
    role: str = "none"


class PersonChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    kind: str | None = None
    colour: str | None = None
    birthday: str | None = None
    role: str | None = None


def _people(call, *args):
    try:
        return call(*args)
    except people.PersonError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except OverflowError:  # an id too large for the store
        raise HTTPException(status_code=404, detail="no such person") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


def _person_answer(person: dict, token: str | None, status: int = 200) -> JSONResponse:
    return JSONResponse({**person, **({"token": token} if token else {})}, status_code=status, headers=NO_STORE)


class TemplateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=60)
    body: dict


def _template_answer(template_id: str, name: str, body: dict, shipped: bool, used_by: list, extra: dict | None = None) -> dict:
    return {"id": template_id, "name": name, "shipped": shipped, "body": body, "used_by": used_by, **(extra or {})}


@app.get("/api/v1/templates", dependencies=[Depends(require_role("admin", "family"))])
def list_templates() -> JSONResponse:
    """The templates a screen may use (#14, #13), each as `{id, name, shipped, art, side, columns}`: the shipped files
    first, sorted by id (`name` is the id), then the saved ones, oldest first. `art` is the share of the screen
    (`1`, `3/4`, `2/3`, `1/2`, `1/3`), `side` the side it hangs on and `columns` the number of data columns beside
    it. A file or row that fails its check is left out, and so is an area template (one with an `area`), which this list does not offer yet."""
    found = []
    try:
        names = templates.listing()
        saved = store.saved_templates()
    except templates.TemplateError:
        raise HTTPException(status_code=503, detail="The templates could not be read") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    for name in names:
        try:
            shape = templates.load(name)
        except templates.TemplateError:
            continue
        if "area" not in shape:
            found.append({"id": name, "name": name, "shipped": True, "art": shape["art"], "side": shape.get("side"),
                          "columns": shape.get("columns", 0)})
    for row in saved:
        try:
            shape = templates.check(row["body"], row["id"])
        except templates.TemplateError:
            continue
        if "area" not in shape:
            found.append({"id": row["id"], "name": row["name"], "shipped": False, "art": shape["art"],
                          "side": shape.get("side"), "columns": shape.get("columns", 0)})
    return JSONResponse({"templates": found}, headers=NO_STORE)


def _template_store(call, *args):
    try:
        return call(*args)
    except store.TemplateBreaksPlans as error:
        raise HTTPException(status_code=409, detail={"message": str(error), "used_by": error.used_by}) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="no such template") from None
    except ValueError as error:  # a body the template check refuses, an area, a name that is taken
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


def _saved_answer(row: dict) -> dict:
    return _template_answer(row["id"], row["name"], row["body"], False, row["used_by"],
                            {"created_at": row["created_at"], "updated_at": row["updated_at"]})


def _is_shipped(template_id: str) -> bool:
    """Whether the id names a shipped file that passes its check; a saved id (`my-<n>`) never does."""
    if templates.SAVED.fullmatch(template_id):
        return False
    try:
        return template_id in templates.listing() and "area" not in templates.load(template_id)
    except templates.TemplateError:
        return False


def _read_template(template_id: str) -> dict:
    """One template with its `used_by`, shipped or saved; 404 for an id that is neither."""
    try:
        if _is_shipped(template_id):
            body, row = templates.load(template_id), None
        else:
            row = store.saved_template(template_id)
            if row is None:
                raise HTTPException(status_code=404, detail="no such template")
            body = row["body"]
        with closing(store.connect()) as connection:
            used = store.template_use(template_id, connection)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    if row is None:
        return _template_answer(template_id, template_id, body, True, used)
    return _saved_answer({**row, "used_by": used})


@app.post("/api/v1/templates", status_code=201, dependencies=[Depends(require_role("admin"))],
          responses={422: {"description": "a body the template check refuses, an area, or a name that is taken"}})
def create_template(body: TemplateIn) -> JSONResponse:
    """Save a template: `{name, body}` with the body's keys as in a template file (`art`, `side`, `columns`, `wall`).
    The server mints the id `my-<n>`; a shipped id is never given. Names are unique among the saved templates, whatever
    their case; a saved template may share a shipped template's name."""
    row = _template_store(store.add_template, body.name, body.body)
    return JSONResponse(_saved_answer(row), status_code=201, headers=NO_STORE)


@app.get("/api/v1/templates/{template_id}", dependencies=[Depends(require_role("admin", "family"))])
def read_template(template_id: str) -> JSONResponse:
    """One template, shipped or saved: `{id, name, shipped, body, used_by}` (a saved one also `created_at` and
    `updated_at`). `used_by` lists where the template is used: one entry per screen with its plan, the slots that show
    it (`{day_type, slot}`) and the displays that show the plan."""
    return JSONResponse(_read_template(template_id), headers=NO_STORE)


@app.put("/api/v1/templates/{template_id}", dependencies=[Depends(require_role("admin"))],
         responses={409: {"description": "a shipped template, or a plan that uses this one would no longer resolve"}})
def change_template(template_id: str, body: TemplateIn) -> JSONResponse:
    """Replace a saved template's name and body. The body is checked first (422), then a shipped template is refused
    (409). Every plan that uses the template is checked against the new body in the same step: if one that worked
    before would not (for example 2 columns to 1), nothing changes and the answer is 409 with `used_by`."""
    if _is_shipped(template_id):
        _template_store(store.template_input, body.name, body.body)
        raise HTTPException(status_code=409, detail="a shipped template cannot be changed")
    row = _template_store(store.change_template, template_id, body.name, body.body)
    return JSONResponse(_saved_answer(row), headers=NO_STORE)


@app.delete("/api/v1/templates/{template_id}", dependencies=[Depends(require_role("admin"))],
            responses={409: {"description": "a shipped template, or a plan the rewrite would break"}})
def delete_template(template_id: str) -> JSONResponse:
    """Delete a saved template. Every screen that named it shows the whole-screen art instead (`template: "art"`, no
    blocks, the same `word`). 200 `{"id", "used_by"}`: the screens that changed, as `GET /templates/{id}` lists them.
    A shipped template is 409, an unknown id 404; if a rewritten plan would fail its check nothing changes (409 with
    `used_by`)."""
    if _is_shipped(template_id):
        raise HTTPException(status_code=409, detail="a shipped template cannot be deleted")
    changed = _template_store(store.delete_template, template_id)
    return JSONResponse({"id": template_id, "used_by": changed}, headers=NO_STORE)


@app.get("/api/v1/people", dependencies=[Depends(caller)])
def list_people() -> JSONResponse:
    """The household's people with their `role` (none, family or admin), for any signed-in caller."""
    return JSONResponse({"people": _people(people.listing)}, headers=NO_STORE)


@app.get("/api/v1/people/{person_id}", dependencies=[Depends(caller)])
def get_person(person_id: int) -> JSONResponse:
    found = _people(people.get, person_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such person")
    return JSONResponse(found, headers=NO_STORE)


@app.post("/api/v1/people", status_code=201, dependencies=[Depends(require_role("admin"))])
def create_person(body: NewPerson) -> JSONResponse:
    """Add a person. `role` family or admin also makes their caller; its `token` is in this answer only."""
    return _person_answer(*_people(people.create, body.model_dump()), status=201)


@app.put("/api/v1/people/{person_id}", dependencies=[Depends(require_role("admin"))])
def change_person(person_id: int, body: PersonChange) -> JSONResponse:
    """Change what is sent. A new `role` revokes the person's caller and, for family or admin, makes a new one whose
    `token` is in this answer only. 409 for the last Admin or a caller name already live."""
    return _person_answer(*_people(people.update, person_id, body.model_dump(exclude_unset=True)))


@app.delete("/api/v1/people/{person_id}", dependencies=[Depends(require_role("admin"))])
def remove_person(person_id: int) -> JSONResponse:
    """Remove a person: their callers are revoked and lose their `person_id`. 409 for the last Admin."""
    _people(people.remove, person_id)
    return JSONResponse({"removed": person_id}, headers=NO_STORE)


class PicturesChange(BaseModel):
    """`PATCH /api/v1/pictures`: the cards by id and what to change on all of them (only what is sent)."""
    model_config = ConfigDict(extra="forbid")
    ids: list[str | int] = Field(min_length=1, max_length=500)
    add_tags: list[Annotated[str, Field(max_length=30)]] | None = Field(default=None, max_length=200)
    remove_tags: list[Annotated[str, Field(max_length=30)]] | None = Field(default=None, max_length=200)
    kind: str | None = None
    family: str | None = None


class ReviewDecision(BaseModel):
    """`POST /api/v1/review/decisions`: one decision on the cards by id."""
    model_config = ConfigDict(extra="forbid")
    ids: list[str | int] = Field(min_length=1, max_length=500)
    decision: str
    family: str | None = None
    drawn_by: StrictInt | None = Field(None, ge=1, le=2**62)


def _cards(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except cards.CardsError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


@app.get("/api/v1/review", dependencies=[Depends(caller)])
def get_review(tab: str = "needs") -> JSONResponse:
    """The art review (any signed-in caller): `{tab, tabs: {needs, done, refused}, pictures}`. `tabs` counts every
    picture that is not retired by its review state (a card with none is `done`); `pictures` are those of `tab`
    (`needs`, `done` or `refused`; 422 otherwise) as the vault lists them plus `review` and `drawn_by`."""
    return JSONResponse(_cards(cards.review_listing, tab), headers=NO_STORE)


@app.post("/api/v1/review/decisions", dependencies=[Depends(require_role("admin"))],
          responses={404: {"description": "A card is not in the vault or is retired."},
                     409: {"description": "The vault is busy or a card changed meanwhile: try again."}})
def decide_review(body: ReviewDecision) -> JSONResponse:
    """Decide on several pictures at once (Admin only), all or nothing. `decision` is `keep` (review done and family
    friendly Yes unless `family` says `ok`, `ask` or `no`), `refuse` (review refused and family No; the card stays) or
    `bring_back` (review needs again). `drawn_by` is a person's id and may be sent with any decision; null clears it.
    404 for a card that is not there, 422 for a value that is not allowed or a person that is not in the household,
    409 while the vault is busy. Answer `{"changed": [card_id]}`: a card the decision would not alter is not listed."""
    given = "drawn_by" in body.model_fields_set

    def run():
        with closing(store.connect()) as connection:
            found = cards.decide(body.ids, body.decision, connection, body.family, body.drawn_by if given else ...)
            connection.commit()
            return found
    return JSONResponse({"changed": _cards(run)}, headers=NO_STORE)


@app.get("/api/v1/pictures", dependencies=[Depends(caller)])
def list_pictures(tag: str | None = None, kind: str | None = None, review: bool = False) -> JSONResponse:
    """The vault's pictures that are not retired, by card id: with `tag` in their words, of `kind` (poster, artwork,
    drawing or photo), and with `review=true` only those marked Check first. 422 for a kind that is not one of the four."""
    return JSONResponse({"pictures": _cards(cards.listing, tag, kind, review)}, headers=NO_STORE)


@app.get("/api/v1/tags/counts", dependencies=[Depends(caller)])
def tag_counts() -> JSONResponse:
    """Every tag with its topic and the number of pictures that carry it (`count`; `main` of them as a main tag, in
    `words`); `few` is true under 5 pictures."""
    return JSONResponse({"tags": _cards(cards.counts)}, headers=NO_STORE)


@app.patch("/api/v1/pictures", dependencies=[Depends(require_role("admin"))],
           responses={404: {"description": "A card is not in the vault or is retired."},
                      409: {"description": "The vault is busy or a card changed meanwhile: try again."}})
def change_pictures(body: PicturesChange) -> JSONResponse:
    """Change several pictures at once (Admin only): add or remove tags, set `kind` (null clears it) or `family`
    (ok, ask or no). All or nothing: 404 for a card that is not in the vault or is retired, 422 for a tag that is not
    in the word list or a value that is not allowed, 409 when the vault is busy. A picture the change would not alter
    is left as it is and not listed in `changed`."""
    changes = {key: value for key, value in body.model_dump(exclude_unset=True, exclude={"ids"}).items()
               if key == "kind" or value is not None}  # null kind clears it; a null elsewhere is not a change

    def run():
        with closing(store.connect()) as connection:
            found = cards.edit(body.ids, changes, connection)
            connection.commit()
            return found
    return JSONResponse({"changed": _cards(run)}, headers=NO_STORE)


class PictureIn(BaseModel):
    """The fields of one card that a person sets; the ones sent change, the others stay. Null clears `kind` and
    `framing`; a null elsewhere is refused by the card's own check."""
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(None, max_length=200)
    artist: str | None = Field(None, max_length=120)
    year: str | None = Field(None, max_length=20)
    technique: str | None = Field(None, max_length=120)
    kind: str | None = None
    family: str | None = None
    words: list[str] | None = Field(None, max_length=30)
    also: list[str] | None = Field(None, max_length=60)
    utility: StrictBool | None = None
    source: str | None = Field(None, max_length=200)
    focus: list[float] | None = Field(None, min_length=2, max_length=2)
    framing: dict | None = None


_CARD_GONE = {404: {"description": "The picture is not in the vault or is retired."}}


@app.get("/api/v1/pictures/{card_id}", dependencies=[Depends(caller)], responses=_CARD_GONE)
def get_picture(card_id: str) -> JSONResponse:
    """One picture's whole card (any caller): title, artist, year, technique, kind, family, words, also, utility,
    source, focus, trim, framing (when set), `origin`, `edited_at`, `shown` (`count` of days it was shown and the `last` day) and
    `file_shared` (another live card uses the same picture file). 404 for a card that is not there or is retired."""
    return JSONResponse({"picture": _cards(cards.get, card_id)}, headers=NO_STORE)


@app.post("/api/v1/pictures/{card_id}/pin", status_code=201, dependencies=[Depends(require_role("admin"))], responses=_CARD_GONE)
def pin_picture(card_id: str, body: dict | None = Body(default=None)) -> JSONResponse:
    """Pin this picture (Admin, #21 slice 4): the body is optional `{from?, to?, slot?}` as `POST /api/v1/pins` takes it
    without `card_id` (`from` defaults to today, `to` to `from`). Returns the pin `{id, card_id, from, to, slot}` with
    201; a pin for the same picture, days and slot that is already stored is answered as it is with 200 (#465), so a
    retry makes no second one. 404 for a card that is not there or is retired; 422 for a bad date or more than 200 pins."""
    _cards(cards.get, card_id)  # 404 first
    given = dict(body or {})
    if "card_id" in given:
        raise HTTPException(status_code=422, detail="the card is the one in the address")
    given.setdefault("from", datetime.now(playlist.TZ).date().isoformat())
    pin, created = _selection(artrules.add_pin_once, {**given, "card_id": card_id})
    return JSONResponse(pin, status_code=201 if created else 200, headers=NO_STORE)


@app.get("/api/v1/pictures/{card_id}/next", dependencies=[Depends(require_role("admin", "family"))], responses=_CARD_GONE)
def get_picture_next(card_id: str, days: int = Query(default=14, ge=1, le=31), display: int | None = Query(default=None, ge=1, le=2**31),
                      start: date_type | None = None) -> JSONResponse:
    """When this picture is next up and by which rule (#21 slice 4): `{next: {date, slot, rule, pinned} | null, display: {id, name} | null, sample, pins}`.
    `next` is the first of the coming `days` (1 to 31, default 14, from `start`, default today in Europe/Vienna, within a year of today) on which the picture is pinned or is among the pictures
    the day's rule leaves, for a display's plan (the first display's, or `?display=`; `display` names the one asked, null when there is none); `rule` is `{id, name}` of the rule whose own words hold the
    picture, null for a pin or when the screen's own word holds; every art slot of a day is asked; `pinned` is true for a pin. Which of several fitting pictures is drawn is not decided: this is the
    first day it is a candidate. `pins` lists this picture's pins that have not ended. Writes nothing. 404 for a card that is not
    there or is retired or a display that is not there."""
    _cards(cards.get, card_id)
    today = datetime.now(playlist.TZ).date()
    first = start or today
    if not today - timedelta(days=366) <= first <= today + timedelta(days=366):
        raise HTTPException(status_code=422, detail="start runs from a year ago to a year ahead")
    try:
        shown = display
        live = store.tvs()
        if display is None:  # the preview's plan is the first live display's that has one: that display is the one asked
            planned = next((tv for tv in live if tv["playlist"] is not None), None)
            shown = (planned or live[0])["id"] if live else None
            named = {"id": planned["id"], "name": planned["name"]} if planned else None
        else:
            named = next(({"id": tv["id"], "name": tv["name"]} for tv in live if tv["id"] == shown), None)
        stored = store.preview_playlist() if display is None else store.display_playlist(display)
        found = artselect.next_for(card_id, stored or SAMPLE, shown, first, days, calendars.load())
        mine = [pin for pin in _selection(artrules.pins) if pin["card_id"] == card_id and pin["to"] >= today.isoformat()]
    except store.NoSuchDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except artrules.RulesError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        raise HTTPException(status_code=503, detail="The art selection could not be read") from None
    return JSONResponse({"next": found, "display": named, "sample": not stored, "pins": mine}, headers=NO_STORE)


@app.get("/api/v1/pictures/{card_id}/thumb", dependencies=[Depends(caller)], response_class=Response,
         responses={200: {"content": {"image/jpeg": {}}, "description": "A JPEG, long edge at most 400 px, no metadata."},
                    404: {"description": "The picture is not in the vault, is retired, or its file cannot be read."}})
def picture_thumb(card_id: str) -> Response:
    """A small JPEG of the picture (any signed-in caller): long edge at most 400 px, made by a child process from the
    vault's file, no EXIF or other metadata, kept so each is made once. The original is never served. 404 for a card
    that is not in the vault, is retired, or whose file cannot be read."""
    try:
        file = thumb.for_card(card_id)
        body = file.read_bytes()
    except (thumb.NoThumb, OSError, sqlite3.Error) as error:
        if not isinstance(error, thumb.NoThumb):
            log.warning("thumbnail for %s failed: %s", card_id, error)
        raise HTTPException(status_code=404, detail="No picture to show") from None
    return Response(body, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


@app.put("/api/v1/pictures/{card_id}", dependencies=[Depends(require_role("admin"))],
         responses={**_CARD_GONE, 409: {"description": "The vault is busy or the card changed meanwhile: try again."}})
def put_picture(card_id: str, body: PictureIn) -> JSONResponse:
    """Set the fields sent on one picture (Admin only); the others stay. `framing` is `{mode: fit|fill, zoom 1.0 to
    1.5, mat 0 to 0.10, mat_colour #rrggbb}` or null to remove it; `kind` null clears it. The picture file is never
    changed. 422 for a value that is not allowed or a tag that is not in the word list; answers the card whole."""
    fields = body.model_dump(exclude_unset=True)

    def run():
        with closing(store.connect()) as connection:
            found = cards.change(card_id, fields, connection)
            connection.commit()
            return found
    return JSONResponse({"picture": _cards(run)}, headers=NO_STORE)


@app.delete("/api/v1/pictures/{card_id}", dependencies=[Depends(require_role("admin"))],
            responses={**_CARD_GONE, 409: {"description": "The vault is busy or the card changed meanwhile: try again."}})
def delete_picture(card_id: str) -> JSONResponse:
    """Retire a picture from the vault (Admin only): it is no longer listed or shown, and a retirement is never undone.
    The picture file is removed only for a picture the app owns; a folder picture's file is left where it is.
    `file_removed` says whether a file was removed. 404 for a card that is not there or already retired."""
    def run():
        with closing(store.connect()) as connection:
            found = cards.retire(card_id, connection)
            connection.commit()
            return found
    done = _cards(run)
    removed = False
    if done["file"]:
        target = vault._picture(vault.app_folder() if done["origin"] == "app" else vault.vault_folder(), done["file"])
        try:
            if target is not None:
                target.unlink()
                removed = True
        except OSError:
            log.warning("picture file of retired card %s could not be removed", card_id)
    return JSONResponse({"retired": done["card_id"], "file_removed": removed}, headers=NO_STORE)


class TopicIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    colour: str | None = None


class TopicChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    colour: str | None = None


class TagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    topic_id: int


class TagChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    topic_id: int | None = None


class TagMerge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    into: int


def _tags(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except tags.TagsError as error:
        body = {"message": str(error), **error.detail}  # `message` is what the admin client shows
        raise HTTPException(status_code=error.status, detail=body if error.detail else str(error)) from None
    except cards.CardsError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except OverflowError:
        raise HTTPException(status_code=404, detail="no such topic or tag") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


def _sent(body: BaseModel) -> dict:
    """What a PUT body changes: the fields sent with a value (a null is not a change)."""
    return {key: value for key, value in body.model_dump(exclude_unset=True).items() if value is not None}


_TAG_ERRORS = {404: {"description": "No such topic or tag."}, 409: {"description": "The data refuses the change: busy, or the topic holds tags, or a plan uses the tag."}}


@app.get("/api/v1/topics", dependencies=[Depends(caller)])
def list_topics() -> JSONResponse:
    """The topics in their order, each with its colour token and its tags (`id`, `name`, `pictures`, `main`, `few`)."""
    return JSONResponse({"topics": _tags(tags.listing)}, headers=NO_STORE)


@app.post("/api/v1/topics", status_code=201, dependencies=[Depends(require_role("admin"))], responses={409: _TAG_ERRORS[409]})
def create_topic(body: TopicIn) -> JSONResponse:
    """Add a topic at the end (Admin only). Without `colour` it takes the next of the eight tokens. 422 for a name that is taken."""
    return JSONResponse(_tags(tags.create_topic, body.name, body.colour), status_code=201, headers=NO_STORE)


@app.put("/api/v1/topics/{topic_id}", dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def change_topic(topic_id: int, body: TopicChange) -> JSONResponse:
    """Rename a topic or change its colour token (Admin only); only the fields sent change."""
    return JSONResponse(_tags(tags.change_topic, topic_id, _sent(body)), headers=NO_STORE)


@app.delete("/api/v1/topics/{topic_id}", dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def remove_topic(topic_id: int) -> JSONResponse:
    """Remove a topic (Admin only). 409 with `tags` while it still holds tags."""
    return JSONResponse({"removed": _tags(tags.remove_topic, topic_id)}, headers=NO_STORE)


@app.post("/api/v1/tags", status_code=201, dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def create_tag(body: TagIn) -> JSONResponse:
    """Add a tag to a topic (Admin only). 422 for a name that is not a vault word or is taken."""
    return JSONResponse(_tags(tags.add_tag, body.name, body.topic_id), status_code=201, headers=NO_STORE)


@app.put("/api/v1/tags/{tag_id}", dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def change_tag(tag_id: int, body: TagChange) -> JSONResponse:
    """Rename a tag and/or move it to another topic (Admin only). A rename rewrites every card, plan screen and hold
    that names it, in one step; 422 when the new name is taken (use merge)."""
    return JSONResponse(_tags(tags.change_tag, tag_id, _sent(body)), headers=NO_STORE)


@app.post("/api/v1/tags/{tag_id}/merge", dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def merge_tag(tag_id: int, body: TagMerge) -> JSONResponse:
    """Fold the tag into `into` (Admin only): every card, plan screen and hold that named it names `into`, then it is gone."""
    return JSONResponse(_tags(tags.merge_tag, tag_id, body.into), headers=NO_STORE)


@app.delete("/api/v1/tags/{tag_id}", dependencies=[Depends(require_role("admin"))], responses=_TAG_ERRORS)
def remove_tag(tag_id: int, confirm: bool = False) -> JSONResponse:
    """Remove a tag (Admin only). A tag in use is not removed until `confirm=true`: the answer is `{removed: false,
    pictures, plans}`, the counts to show first (`rules` too, when art rules name it). 409 while a plan, a hold or an art rule uses it for art or a card would be left with no tag. A rename or merge rewrites the art rules that name the tag."""
    return JSONResponse(_tags(tags.remove_tag, tag_id, confirm), headers=NO_STORE)


class SecretValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str


def _standard_art() -> dict:
    """The art sources Wandbild ships (role "art", kind `standard`, such as Family photos) by name. The runner never fetches
    them, but they have settings, a secret and a test like any standard plug-in."""
    try:
        found = artsearch._sources()
    except Exception as error:  # noqa: BLE001 - a source that does not load is left out, as `discover` does
        log.warning("the art sources could not be loaded: %s", type(error).__name__)
        return {}
    return {name: plugin for name, plugin in found.items() if isinstance(plugin, plugins.Plugin) and plugin.kind == "standard"}


def _known_plugins() -> dict:
    runner = getattr(app.state, "plugins", None)
    return {**_standard_art(), **runner.plugins} if runner is not None else {}


def _secret_name(name: str) -> str:
    if name not in config_store.known(_known_plugins()) and not config_store.is_plugin_name(name):
        raise HTTPException(status_code=404, detail="No such secret")
    return name


@app.get("/api/v1/secrets", dependencies=[Depends(require_role("admin", "family"))])
def list_secrets() -> JSONResponse:
    """Each secret's name, state (`set`, `missing` or `pairing`) and the plug-ins that use it, never a value. Every stored `PLUGIN_` name is listed, used or not."""
    try:
        return JSONResponse({"secrets": config_store.listing(_known_plugins())}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.put("/api/v1/secrets/{name}", dependencies=[Depends(require_role("admin"))])
def put_secret(name: str, body: SecretValue) -> JSONResponse:
    """Save a secret's value (encrypted). The answer has the state, never the value. A `PLUGIN_` name that no plug-in declares is accepted (the secret of a config plug-in); any other unknown name is 404."""
    _secret_name(name)
    try:
        config_store.put_secret(name, body.value)
        return JSONResponse(config_store.entry(name, _known_plugins()), headers=NO_STORE)
    except config_store.Unavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


@app.delete("/api/v1/secrets/{name}", dependencies=[Depends(require_role("admin"))])
def delete_secret(name: str) -> JSONResponse:
    """Remove the saved value; a value in the environment still counts, so the state may stay `set`."""
    _secret_name(name)
    try:
        config_store.delete_secret(name)
        return JSONResponse(config_store.entry(name, _known_plugins()), headers=NO_STORE)
    except config_store.Unavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


def _plugin_runner() -> plugins.Runner:
    runner = getattr(app.state, "plugins", None)  # None when the app runs without its lifespan
    if runner is None:
        raise HTTPException(status_code=503, detail="Plug-ins are not running")
    return runner


def _plugin_entry(runner: plugins.Runner, plugin: plugins.Plugin, detail: bool = False) -> dict:
    """A data plug-in for the API: its status (`id` is the plug-in's name in the runner), its title, cadence in seconds and, for a config plug-in's detail, its definition (the secret by name only)."""
    status = runner.status_of(plugin, runner.clock())
    entry = {"id": status.pop("name"), "name": plugin.manifest.name, **status,
             "interval": None if plugin.on_demand else int(plugin.interval.total_seconds()),
             "old_after": int(plugin.old_after.total_seconds()),
             "role": getattr(plugin.manifest, "role", None)}
    if detail and plugin.kind == "config":
        entry.update({key: plugin.body[key] for key in ("url", "secret", "header", "fields")})
        entry["used_in"] = store.plugin_places().get(entry["id"], [])
    return entry


def _plugin_body(body: object) -> dict:
    try:
        return configured.check(body)
    except configured.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


def _config_plugin(runner: plugins.Runner, plugin_id: str) -> plugins.Plugin:
    """The plug-in `plugin_id` for a change: 404 when there is none, 409 for a plug-in folder."""
    plugin = runner.plugins.get(plugin_id)
    if plugin is None:
        if plugin_id in plugins.folder_names():
            raise HTTPException(status_code=409, detail="This plug-in comes with Wandbild and cannot be changed here")
        raise HTTPException(status_code=404, detail="No such plug-in")
    if plugin.kind != "config":
        raise HTTPException(status_code=409, detail="This plug-in comes with Wandbild and cannot be changed here")
    return plugin


@app.get("/api/v1/plugins", dependencies=[Depends(require_role("admin", "family"))])
def list_plugins() -> JSONResponse:
    """Every data plug-in, and the art sources Wandbild ships that have settings (Family photos; Commons is not listed): its kind (`standard`, `code` or `config`), cadence (`interval` in seconds, null when it is on demand; 0 for an art source), `configured`, `fetched_at`, `old`, `idle`, `busy_since`, `last_error`, `failing` and `role` (`art` for an art source, else null)."""
    runner = _plugin_runner()
    try:
        shown = [*runner.members(), *(plugin for name, plugin in _standard_art().items() if name not in runner.plugins)]
        return JSONResponse({"plugins": [_plugin_entry(runner, plugin) for plugin in sorted(shown, key=lambda item: item.name)]}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


def _is_shipped_art(plugin: plugins.Plugin) -> bool:
    return plugin.kind == "standard" and getattr(plugin.manifest, "role", None) == "art"


def _shipped_art_settings(plugin: plugins.Plugin) -> dict:
    """The stored settings of a shipped art plug-in for the admin screen: the address, the chosen album ids, `tag_ai` as a
    boolean, and each secret as `{"set": bool}` only, never its value. Raises sqlite3.Error when the store cannot be read."""
    manifest = plugin.manifest
    shown: dict = {}
    for setting in manifest.settings:
        name = manifest.env_name(setting)
        if setting.secret:
            try:
                shown[setting.key] = {"set": config_store.state(name) != "missing"}
            except config_store.Undecryptable:  # a saved value that cannot be read: the save that just worked still answers 200
                shown[setting.key] = {"set": True}
            continue
        stored = config_store.setting(name) or ""  # the plain setting only: a secret of the same name is never shown
        if setting.key == "albums":
            shown[setting.key] = plugin.module.chosen({"albums": stored})
        elif setting.type == "boolean":
            shown[setting.key] = plugin.module.tag_ai({setting.key: stored})
        else:
            shown[setting.key] = stored
    return shown


@app.get("/api/v1/plugins/{plugin_id}", dependencies=[Depends(require_role("admin", "family"))])
def get_plugin(plugin_id: str, found: callers.Caller = Depends(caller)) -> JSONResponse:
    """One plug-in as the list has it; a config plug-in also has `url`, `secret` (a name, never a value), `header` and `fields`. A shipped art plug-in (Family photos) also has `settings` for an Admin only: `{url, albums: [id], tag_ai, api_key: {set}}`, never the key."""
    runner = _plugin_runner()
    plugin = runner.plugins.get(plugin_id) or _standard_art().get(plugin_id)
    if plugin is None:
        raise HTTPException(status_code=404, detail="No such plug-in")
    try:
        entry = _plugin_entry(runner, plugin, detail=True)
        if found.role == "admin" and _is_shipped_art(plugin):
            entry["settings"] = _shipped_art_settings(plugin)
        return JSONResponse(entry, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


def _shipped_art_changes(plugin: plugins.Plugin, body: object) -> tuple[dict, tuple]:
    """Checks every field of a settings body before anything is written: `(values to store, names to clear)` by env name. 422 for
    a body that is not an object, an unknown key, a secret's key, or a value that does not pass."""
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Send a JSON object of settings")
    manifest = plugin.manifest
    by_key = {setting.key: setting for setting in manifest.settings}
    for key in body:
        setting = by_key.get(key)
        if setting is None:
            raise HTTPException(status_code=422, detail=f"No such setting: {str(key)[:60]!r}")
        if setting.secret:
            raise HTTPException(status_code=422, detail=f"{key}: save the key through the secrets route (PUT /api/v1/secrets/{manifest.env_name(setting)})")
    values: dict = {}
    clear: list = []
    for key, value in body.items():
        setting = by_key[key]
        name = manifest.env_name(setting)
        if setting.type == "boolean":
            if not isinstance(value, bool):
                raise HTTPException(status_code=422, detail=f"{key}: true or false")
            values[name] = "true" if value else "false"
            continue
        if not isinstance(value, str):
            raise HTTPException(status_code=422, detail=f"{key}: a string")
        text = value.strip()
        try:
            if text and setting.type == "url":
                text = connections.check_url(text)
            elif text and key == "albums":
                ids = []
                for part in text.split(","):
                    if part.strip():
                        ids.append(plugin.module._id(part))
                text = ",".join(plugin.module.chosen({"albums": ",".join(ids)}))
            elif text:
                config_store.check_value(text)
        except config_store.ConfigError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        except ValueError:
            raise HTTPException(status_code=422, detail=f"{key}: not a valid album id") from None
        if text:
            values[name] = text
        else:
            clear.append(name)
    return values, tuple(clear)


@app.put("/api/v1/plugins/{plugin_id}/settings", dependencies=[Depends(require_role("admin"))],
         responses={404: {"description": "not a shipped art plug-in"}, 409: {"description": "a plug-in whose settings are not edited here"},
                    422: {"description": "an unknown key, the API key, or a value that does not pass"}})
def put_plugin_settings(plugin_id: str, body: dict = Body(...)) -> JSONResponse:
    """Saves the settings of a shipped art plug-in (Family photos; Admin only): any of `url` (an http or https address), `albums` (album ids, a string separated by commas) and `tag_ai` (a boolean); an empty string clears a setting. Every field is checked first, then all are written in one step: a bad field writes nothing. The API key is never sent here: a body that names it is 422, save it with `PUT /api/v1/secrets/{name}`. 404 for any other plug-in, 409 for a data plug-in whose settings are not edited here. Answers as `GET /api/v1/plugins/{id}`."""
    runner = _plugin_runner()
    plugin = _standard_art().get(plugin_id)
    if plugin is None:
        if plugin_id in runner.plugins:
            raise HTTPException(status_code=409, detail="This plug-in has no settings to edit here")
        raise HTTPException(status_code=404, detail="No such plug-in")
    values, clear = _shipped_art_changes(plugin, body)
    try:
        config_store.apply_settings(values, clear)
        entry = _plugin_entry(runner, plugin, detail=True)
        entry["settings"] = _shipped_art_settings(plugin)
        return JSONResponse(entry, headers=NO_STORE)
    except config_store.Unavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


def _save_plugin(runner: plugins.Runner, plugin_id: str, body: dict, created: bool) -> JSONResponse:
    plugin = configured.ConfiguredPlugin(plugin_id, body)
    try:
        try:
            store.save_config_plugin(plugin_id, body, new=created, forget=not created)
        except sqlite3.IntegrityError:  # another create took the id first
            raise HTTPException(status_code=409, detail="A plug-in with this id exists") from None
        try:
            runner.put(plugin)
        except ValueError as error:  # a plug-in folder took the id meanwhile
            if created:
                store.delete_config_plugin(plugin_id)
            raise HTTPException(status_code=409, detail=str(error)) from None
        return JSONResponse(_plugin_entry(runner, plugin, detail=True), status_code=201 if created else 200, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


@app.post("/api/v1/plugins", status_code=201, dependencies=[Depends(require_role("admin"))])
def create_plugin(body: dict = Body(...)) -> JSONResponse:
    """Add a config plug-in: `{name, url, secret?, header?, interval?, old_after?, fields: [{path, key}]}` (https only, no private address, `secret` a name starting with PLUGIN_). Its id is the slug of its name: 409 when a plug-in holds it, 422 for a body that does not pass."""
    runner = _plugin_runner()
    checked = _plugin_body(body)
    plugin_id = configured.slug(checked["name"])
    try:
        taken = plugin_id in runner.plugins or plugin_id in plugins.folder_names() or store.config_plugin(plugin_id) is not None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    if taken:
        raise HTTPException(status_code=409, detail="A plug-in with this id exists")
    return _save_plugin(runner, plugin_id, checked, created=True)


@app.put("/api/v1/plugins/{plugin_id}", dependencies=[Depends(require_role("admin"))])
def replace_plugin(plugin_id: str, body: dict = Body(...)) -> JSONResponse:
    """Replace a config plug-in's definition; its id stays, whatever the name becomes. What it fetched before is forgotten. 404 unknown, 409 a plug-in folder, 422 a body that does not pass."""
    runner = _plugin_runner()
    _config_plugin(runner, plugin_id)
    return _save_plugin(runner, plugin_id, _plugin_body(body), created=False)


@app.delete("/api/v1/plugins/{plugin_id}", dependencies=[Depends(require_role("admin"))])
def delete_plugin(plugin_id: str) -> JSONResponse:
    """Remove a config plug-in and the data it fetched. 404 unknown, 409 a plug-in folder or a plug-in a template area or a block of a plan uses (the detail names where: `plan <name>, screen <screen>`)."""
    runner = _plugin_runner()
    try:
        orphan = plugin_id not in runner.plugins and plugin_id not in plugins.folder_names() and store.config_plugin(plugin_id) is not None
        if not orphan:  # a stored row the runner skipped (a body that no longer passes) can still be removed
            _config_plugin(runner, plugin_id)
        used = store.plugin_places().get(plugin_id)
        if used:
            raise HTTPException(status_code=409, detail=f"A plan uses this plug-in: {'; '.join(used)}")
        runner.remove(plugin_id)  # first: a fetch in flight saves nothing once it is gone
        store.delete_config_plugin(plugin_id)
        store.delete_plugin_data(plugin_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    return JSONResponse({"id": plugin_id, "deleted": True}, headers=NO_STORE)


@app.get("/api/v1/plugins/{plugin_id}/designs", dependencies=[Depends(require_role("admin", "family"))])
def get_plugin_designs(plugin_id: str) -> JSONResponse:
    """The designs a plug-in brings (#27): each with its name, the room it `needs` (`cell`, `wide` or `full`), whether an Admin has `approved` it (a changed design file counts as not approved) and `used_in`, the templates that place it. A plug-in without designs, a config plug-in too, lists none; 404 for an unknown plug-in."""
    plugin = _plugin_runner().plugins.get(plugin_id)
    if plugin is None:
        raise HTTPException(status_code=404, detail="No such plug-in")
    try:
        return JSONResponse({"designs": designs.listing(plugin)}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.get("/api/v1/plugins/{plugin_id}/designs/{design_id}/preview", dependencies=[Depends(require_role("admin"))])
def preview_plugin_design(plugin_id: str, design_id: str) -> JSONResponse:
    """What the design looks like before it is approved (#27): `{design, sha256, refused, reason, previews, plain}` (`reason`: `file` when the file is refused, `sample` when the plug-in's sample data cannot fill it, else null). The design file is read
    once and checked every time; `sha256` is that of the bytes previewed (send it to approve, which then refuses a file that
    changed). `previews` holds one picture per size the design fits (`cell`, `wide`, `full`: its `needs` and larger), each
    `{size, image}` with `image` a `data:image/jpeg;base64,` URL, rendered from the plug-in's sample data; nothing is stored
    and only the picture leaves the server, never the file. `plain` is what the TV shows instead, the lines of the plain block for the sample data (also for a refused design). A file the check refuses, or sample data without a key it names,
    answers 200 with the reason in `refused` and no picture. 404 for an unknown plug-in or design, 409 for a missing, unreadable
    or oversized file, 503 when the picture cannot be made."""
    plugin = _plugin_runner().plugins.get(plugin_id)
    if plugin is None:
        raise HTTPException(status_code=404, detail="No such plug-in")
    try:
        made = compose.render_design_previews(getattr(app.state, "plugins", None), plugin, design_id)
    except compose.NoSuchDesign:
        raise HTTPException(status_code=404, detail="No such design") from None
    except designs.DesignError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except (render.RenderError, OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError) as error:
        log.warning("design preview of %s/%s not made: %s", plugin_id, design_id, type(error).__name__)
        raise HTTPException(status_code=503, detail="The preview could not be made") from None
    images = [{"size": item["size"], "image": "data:image/jpeg;base64," + base64.b64encode(item["jpeg"]).decode("ascii")}
              for item in made["previews"]]
    return JSONResponse({"design": design_id, "sha256": made["sha256"], "refused": made["refused"], "reason": made["reason"], "previews": images,
                         "plain": made["plain"]}, headers=NO_STORE)


@app.post("/api/v1/plugins/{plugin_id}/designs/{design_id}/approve", dependencies=[Depends(require_role("admin"))])
def approve_plugin_design(plugin_id: str, design_id: str, body: dict | None = Body(default=None)) -> JSONResponse:
    """Approves a design once: saves the hash of its file, so the design is used on a screen until the file changes. Answers the design as the list has it; 404 for an unknown plug-in or design. Not undone here."""
    plugin = _plugin_runner().plugins.get(plugin_id)
    if plugin is None:
        raise HTTPException(status_code=404, detail="No such plug-in")
    try:
        wanted = (body or {}).get("sha256")
        if wanted is not None and not (isinstance(wanted, str) and re.fullmatch(r"[0-9a-f]{64}", wanted)):
            raise HTTPException(status_code=422, detail="sha256 must be the 64 hex digits the preview gave")
        return JSONResponse(designs.approve(plugin, design_id, None, wanted), headers=NO_STORE)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such design") from None
    except designs.DesignError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except config_store.Unavailable:
        raise HTTPException(status_code=503, detail="The store is not set up") from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


@app.post("/api/v1/plugins/{plugin_id}/test", dependencies=[Depends(require_role("admin"))])
def test_plugin(plugin_id: str, save: bool = False, body: dict | None = Body(default=None)) -> JSONResponse:
    """Fetch a plug-in once and answer `{ok, error, values, fetched_at}`; a failed fetch is `ok: false` with the error (the secret cut out), not an HTTP error. For a config plug-in: with a body, that unsaved definition is tested; without, the stored one; `save=true` (Fetch now, stored definition only) saves the values as a normal fetch does. For a standard plug-in (#29): the stored settings only, no body and no `save` (422), nothing is saved; 409 for the vault plug-in (its fetch imports); an art source answers 409 as before unless its module has a `test(settings)` (Family photos: `values` is `{albums: <count>}`; the stored settings only, no body, no `save`, nothing is saved); one fetch at a time (a running one makes `ok: false`). It makes the plug-in's own outbound requests."""
    runner = _plugin_runner()
    held = runner.plugins.get(plugin_id)
    art = _standard_art().get(plugin_id) if held is None else None
    if art is not None and callable(getattr(art.module, "test", None)):
        if body is not None or save:
            raise HTTPException(status_code=422, detail="A plug-in that comes with Wandbild is tested with its stored settings: send no body and no save")
        try:
            return JSONResponse({"ok": True, "error": None, "values": art.module.test(art.values()), "fetched_at": None}, headers=NO_STORE)
        except Exception as failure:  # noqa: BLE001 - the answer of a test is its result
            error = f"{type(failure).__name__}: {failure}"
            for secret in art.secrets():
                error = error.replace(secret, "***")
            return JSONResponse({"ok": False, "error": error[:200], "values": None, "fetched_at": None}, headers=NO_STORE)
    if held is not None and held.kind == "standard":
        if body is not None or save:
            raise HTTPException(status_code=422, detail="A plug-in that comes with Wandbild is tested with its stored settings: send no body and no save")
        if getattr(held.module, "FETCH_WRITES", False):
            raise HTTPException(status_code=409, detail="This plug-in cannot be test-fetched")
        plugin = held
    elif body is None:
        plugin = _config_plugin(runner, plugin_id)
    else:
        if save:
            raise HTTPException(status_code=422, detail="save needs the stored definition: send no body")
        held = runner.plugins.get(plugin_id)
        if held is not None and held.kind != "config" or plugin_id in plugins.folder_names():
            raise HTTPException(status_code=409, detail="This plug-in comes with Wandbild and cannot be changed here")
        plugin = configured.ConfiguredPlugin(plugin_id, _plugin_body(body))
    if save:
        try:
            error = runner.fetch_now(plugin_id)
            found = runner.data(plugin_id) or {}
        except KeyError:  # removed while this ran
            raise HTTPException(status_code=404, detail="No such plug-in") from None
        except sqlite3.Error:
            raise HTTPException(status_code=503, detail="The store could not be read") from None
        return JSONResponse({"ok": error is None, "error": error, "values": found.get("data") if error is None else None,
                             "fetched_at": found.get("fetched_at")}, headers=NO_STORE)
    try:
        values = runner.try_fetch(plugin)
        return JSONResponse({"ok": True, "error": None, "values": values, "fetched_at": None}, headers=NO_STORE)
    except Exception as failure:  # noqa: BLE001 - the answer of a test is its result
        error = f"{type(failure).__name__}: {failure}"
        for secret in plugin.secrets():
            error = error.replace(secret, "***")
        return JSONResponse({"ok": False, "error": error[:200], "values": None, "fetched_at": None}, headers=NO_STORE)


class HaConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str


@app.get("/api/v1/connections/ha", dependencies=[Depends(require_role("admin", "family"))])
def get_ha_connection() -> JSONResponse:
    """The Home Assistant address, whether its token is set, and the last test; never the token."""
    return JSONResponse(_connection(connections.status), headers=NO_STORE)


@app.put("/api/v1/connections/ha", dependencies=[Depends(require_role("admin"))])
def put_ha_connection(body: HaConnection) -> JSONResponse:
    """Save the Home Assistant address (the token goes to `/api/v1/secrets/HA_LONG_LIVED_TOKEN`)."""
    _connection(connections.save_ha_url, body.url)
    return JSONResponse(_connection(connections.status), headers=NO_STORE)


@app.post("/api/v1/connections/ha/test", dependencies=[Depends(require_role("admin"))])
def test_ha_connection() -> JSONResponse:
    """Ask Home Assistant for its version; the result is kept. A wrong token is `NotAllowed`, no answer `Offline`."""
    return JSONResponse(_connection(connections.test_ha), headers=NO_STORE)


class AiConnection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str
    base_url: str | None = None


@app.get("/api/v1/connections/ai", dependencies=[Depends(require_role("admin", "family"))])
def get_ai_connection(pictures: int | None = Query(default=None, ge=0, le=100000)) -> JSONResponse:
    """The AI provider, model and address, whether its key is set, the last test, `cost_per_picture`, `estimate_per_picture_eur`,
    `spent` (this month) and `limits` (cap and prices); never the key. With `?pictures=N`, `estimate_eur` is N times the price
    of one picture (null when there is no price: no connection or on-device), the expected cost before an import starts."""
    return JSONResponse(_connection(connections.ai_status, None, pictures), headers=NO_STORE)


@app.put("/api/v1/connections/ai", dependencies=[Depends(require_role("admin"))])
def put_ai_connection(body: AiConnection) -> JSONResponse:
    """Save provider (`anthropic`, `openrouter`, `on-device`), model and an optional address; the key goes to
    `/api/v1/secrets/AI_API_KEY`."""
    _connection(connections.save_ai, body.provider, body.model, body.base_url)
    return JSONResponse(_connection(connections.ai_status), headers=NO_STORE)


class AiLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cap_eur: float | None = None
    price_in_eur: float | None = None
    price_out_eur: float | None = None
    retag_mode: Literal["add", "replace"] | None = None


@app.put("/api/v1/connections/ai/limits", dependencies=[Depends(require_role("admin"))])
def put_ai_limits(body: AiLimits) -> JSONResponse:
    """The monthly cap and the two prices (#373): `cap_eur` (0 to 10000, default 5 when cleared), `price_in_eur` and
    `price_out_eur` (EUR per million tokens, 0 to 100000; a provider that reports no cost is billed at them) and `retag_mode`
    (#472: `add`, the default, or `replace`: what a re-tag does with the AI's earlier tags). Only the names sent change; `null` clears one. Answers like `GET /api/v1/connections/ai`."""
    _connection(connections.save_limits, {name: getattr(body, name) for name in body.model_fields_set})
    return JSONResponse(_connection(connections.ai_status), headers=NO_STORE)


@app.post("/api/v1/connections/ai/test", dependencies=[Depends(require_role("admin"))])
def test_ai_connection() -> JSONResponse:
    """List the provider's models with the saved key and say whether the chosen model is among them."""
    return JSONResponse(_connection(connections.test_ai), headers=NO_STORE)


def _connection(call, *args):
    try:
        return call(*args)
    except config_store.Unavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


@app.get("/api/v1/setup", dependencies=[Depends(require_role("admin", "family"))])
def setup_steps() -> JSONResponse:
    """Seven setup steps, each `{id, title, done, detail}`, and how many are done; read-only, no values."""
    try:
        return JSONResponse(setupstatus.overview(getattr(app.state, "plugins", None), datetime.now().astimezone()),
                            headers=NO_STORE)
    except (sqlite3.Error, ValueError, TypeError, AttributeError):  # a damaged row or text: no answer, not a 500
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.get("/api/v1/display-types", dependencies=[Depends(caller)])
def display_types() -> dict:
    """Every kind of display Wandbild can drive, from the manifests of wandbild/displays/ (ADR 0013): what it
    can do, and whether it has a pairing step (`pair` in its folder)."""
    return {"display_types": [
        {"id": found.manifest.id, "name": found.manifest.name,
         "capabilities": found.manifest.capabilities.model_dump(),
         "pairing": callable(getattr(found.module, "pair", None))}
        for found in sorted(displays.known().values(), key=lambda item: item.manifest.id)]}


@app.get("/api/v1/health", dependencies=[Depends(caller)])
def health():
    return {"status": "ok", "version": __version__, "store": store.health()}


def picture_url(tv_id: int, content_id: str | None) -> str | None:
    """The one place that builds a picture's URL."""
    return f"/api/v1/displays/{tv_id}/picture?content_id={quote(content_id)}" if content_id else None


@app.get("/api/v1/displays", dependencies=[Depends(caller)])
def displays_status(at: datetime | None = None):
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
        status.pop("result", None)  # the notice's, not part of the contract
        result.append({"id": tv["id"], "name": tv["name"], "plan": tv["plan"], **status, "picture": picture_url(tv["id"], picture)})
    return {"displays": result}


SETUP_BODY = {"requestBody": {"required": True, "content": {"application/json": {"schema": {
    "type": "object", "required": ["secret"], "properties": {"secret": {"type": "string", "maxLength": 256}}}}}}}


@app.get("/api/v1/setup-link", include_in_schema=False)
def setup_link_is_post_only() -> None:
    """The static shell is mounted at `/`: without this a GET here would read as a missing file (404)."""
    raise HTTPException(status_code=405, detail="Redeem a link with POST", headers={"Allow": "POST"})


@app.post("/api/v1/setup-link", openapi_extra=SETUP_BODY, responses={410: {"description": "used, expired or unknown"}})
async def redeem_setup_link(request: Request) -> JSONResponse:
    """Redeem the one-time setup link (#5): `{"secret"}` from the link's `#setup=` fragment. No bearer token. 200 with
    `{token, name, role}`, an Admin caller made on the spot; the token is shown once. 410 for a link that is used,
    expired or unknown (one answer for all three). The body is read by hand (at most 4 KiB, only the key `secret`)
    so that no validation error ever echoes it."""
    raw = b""
    async for chunk in request.stream():  # at most 4 KiB: this route has no token to protect it from a big body
        raw += chunk
        if len(raw) > 4096:
            raise HTTPException(status_code=413, detail="The body is too large")
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    secret = body.get("secret") if isinstance(body, dict) and set(body) == {"secret"} else None
    if not isinstance(secret, str) or len(secret) > setuplink.MAX_SECRET:
        raise HTTPException(status_code=422, detail="the body is {\"secret\": \"...\"}")
    try:
        token, name, role = await asyncio.to_thread(setuplink.redeem, secret)
    except setuplink.SetupLinkError:
        raise HTTPException(status_code=410, detail=f"This link is used, expired or unknown. Ask an Admin, or on the "
                                                    f"server run: {setuplink.COMMAND}") from None
    except (sqlite3.Error, OSError) as error:
        log.warning("setup link could not be redeemed: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The caller store cannot be written") from None
    request.state.caller_name = name  # the write log names the new caller, never the secret or the token
    return JSONResponse({"token": token, "name": name, "role": role}, headers=NO_STORE)


def _live_display(tv_id: int) -> dict:
    """The stored, live display, or 404 (a retired display has no now, log or check)."""
    found = next((tv for tv in store.tv_names() if tv["id"] == tv_id), None)
    if found is None:
        raise HTTPException(status_code=404, detail="No such display")
    return found


@app.get("/api/v1/displays/{tv_id}/now", dependencies=[Depends(caller)])
def display_now(tv_id: int) -> dict:
    """What the display shows and why: its status (`tv_status`) and, from its newest log row, the slot, the day type,
    the screen expected and the reason. From the store only; a display with no log yet gives nulls."""
    tv = _live_display(tv_id)
    status = store.tv_status(tv_id, datetime.now(playlist.TZ), max(3 * engine.interval(), 180))
    picture = status.pop("picture")
    status.pop("result", None)  # the notice's, as in the list
    last = store.log_rows(tv_id, limit=1)
    row = last[0] if last else {}
    held, options = _hold_now(tv_id)
    return {"id": tv_id, "name": tv["name"], **status, "picture": picture_url(tv_id, picture),
            "slot": row.get("slot"), "day_type": row.get("day_type"), "slot_start": row.get("slot_start"),
            "screen_expected": status["screen_expected"] or row.get("screen_expected"),
            "reason": status["reason"] or row.get("reason"), "hold": held, "hold_options": options}


def _hold_now(tv_id: int) -> tuple[dict | None, dict]:
    """The display's hold while it lasts, `{until, kind}` (kind `picture` for an uploaded picture or a held vault card, else `screen`), and
    when "until this slot ends" and "until tonight" would end a hold started now (#310): the values `POST /show`
    computes. Nothing is written; what cannot be worked out (no plan, an off slot now, a damaged plan or window) is null."""
    held, options = None, {"slot_end": None, "tonight": None}
    try:
        tv = next((row for row in store.tvs() if row["id"] == tv_id), None)
        if tv is None:
            return held, options
        until = datetime.fromisoformat(tv["hold_until"]) if tv.get("hold") and tv.get("hold_until") else None
        if until is not None and until > datetime.now(UTC):
            text = json.loads(tv["hold"])
            kind = "picture" if isinstance(text, dict) and {"upload", "card"} & set(text) else "screen"
            held = {"until": until.astimezone(playlist.TZ).isoformat(), "kind": kind}
            if isinstance(text, dict) and isinstance(text.get("card"), str):  # Show it now with a vault picture (#361)
                title = (store.vault_cards().get(text["card"]) or {}).get("card", {}).get("title")
                held["card"] = {"title": title.strip() if isinstance(title, str) and title.strip() else None}
        if tv.get("playlist"):
            windows = store.display_gate_inputs(tv_id)[0]
            machine = getattr(app.state, "engine", None)  # the engine's clock and calendar when it runs, as POST /show reads them
            now = machine.clock() if machine else datetime.now(playlist.TZ)
            lookup = machine.lookup(now) if machine else calendars.load()
            for key, hold in (("slot_end", None), ("tonight", "tonight")):
                try:
                    options[key] = playlist.hold_end(tv["playlist"], now, hold, windows[0] if windows else None, lookup).isoformat()
                except ValueError:  # an off slot now: nothing can be held
                    pass
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, store.NoSuchDisplay) as error:
        log.warning("hold of display %s not read: %s", tv_id, type(error).__name__)
    return held, options


@app.get("/api/v1/displays/{tv_id}/log", dependencies=[Depends(caller)])
def display_log(tv_id: int, limit: int = 100, before: int | None = None) -> dict:
    """The display's log rows, newest first. `limit` is 1 to 500; `before` is a row id: only older rows, to page back.
    `next` is the id to pass as `before` for the next page, or null at the end."""
    _live_display(tv_id)
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit is 1 to 500")
    if before is not None and not 0 <= before < 2 ** 63:
        raise HTTPException(status_code=422, detail="before is not a row id")
    rows = store.log_rows(tv_id, limit=limit + 1, before=before)
    return {"rows": rows[:limit], "next": rows[limit - 1]["id"] if len(rows) > limit else None}


@app.post("/api/v1/displays/{tv_id}/check", status_code=202,
          dependencies=[Depends(require_role("admin", "family"))])
def display_check(tv_id: int, request: Request) -> dict:
    """Try now: the engine makes one pass for this display at once. 202 when it is asked (the pass runs after this
    answer), 503 while the engine is off."""
    _live_display(tv_id)
    machine = getattr(request.app.state, "engine", None)
    if machine is None:
        raise HTTPException(status_code=503, detail="The engine is off")
    machine.wake(tv_id)
    return {"queued": True}


class ShowIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    screen: str | None = None      # a screen of the display's own plan
    inline: dict | None = None     # or {template, blocks, word}
    card: str | None = Field(None, max_length=200)  # or one vault card, in the art area of the slot's screen (#353)
    hold: StrictInt | Literal["tonight"] | None = None  # minutes (1 to 1440), "tonight", or None: until the slot ends


@app.post("/api/v1/displays/{tv_id}/show", status_code=202, dependencies=[Depends(require_role("admin"))],
          responses={404: {"description": "no such display, or a `card` that is not in the vault or is retired"},
                      409: {"description": "no plan, or switched off in this slot"}, 503: {"description": "the engine is off"}})
def show_now(tv_id: int, body: ShowIn, request: Request) -> JSONResponse:
    try:
        return _show_now(tv_id, body, request)
    except (sqlite3.Error, ValueError) as error:  # a store that cannot be read or written, or a plan that cannot be read
        log.warning("show now: %s: %s", type(error).__name__, error)
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None


def _picture_target(tv_id: int, machine, hold) -> dict:
    """The checks of `/show/picture` that need no body: 404, 409, 503, 422. Returns the stored display."""
    _live_display(tv_id)
    tv = next((row for row in store.tvs() if row["id"] == tv_id), None)
    if tv is None:
        _live_display(tv_id)  # retired between the two reads: 404, not "no plan"
    if tv is None or not tv["playlist"]:
        raise HTTPException(status_code=409, detail="The display has no plan to show a picture in")
    if machine is None:
        raise HTTPException(status_code=503, detail="The engine is off")
    try:
        upload.size_of(tv.get("resolution"))
    except upload.UploadError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    _hold_until(tv, machine, hold)
    return tv


def _hold_until(tv: dict, machine, hold) -> datetime:
    """The end of a hold for this display now: 422 for a bad `hold`, 409 when the slot now on is an off slot."""
    try:
        windows = machine._quiet_windows(tv)
        now = machine.clock()
        return playlist.hold_end(tv["playlist"], now, hold, windows[0] if windows else None, machine.lookup(now))
    except ValueError as error:
        status = 409 if "switched off" in str(error) else 422
        raise HTTPException(status_code=status, detail=str(error)) from None


def _show_now(tv_id: int, body: ShowIn, request: Request) -> JSONResponse:
    """Show now (#84): put a screen on the display in place of the plan's, until `hold` is over, and make one pass for
    it at once (quiet hours do not hold it back). `screen` names a screen of the display's own plan, `inline` gives
    `{template, blocks, word}`, checked as a plan screen is, or `card` names one vault card (404 when it is not there),
    shown in the art area of the slot's template framed as the card says (#353); exactly one of the three. `hold` is 1 to 1440 minutes or `"tonight"` (the display's
    quiet window or its next off slot, whichever comes first, else midnight); without it the screen stays until the
    slot now on ends. A new hold replaces the old one. 202 with `{queued, hold_until}`."""
    if sum(value is not None for value in (body.screen, body.inline, body.card)) != 1:
        raise HTTPException(status_code=422, detail="give screen, inline or card, one of them")
    _live_display(tv_id)
    if body.card is not None and not vault.exists(body.card):
        raise HTTPException(status_code=404, detail="This picture is not in the vault")
    tv = next((row for row in store.tvs() if row["id"] == tv_id), None)
    if tv is None or not tv["playlist"]:
        raise HTTPException(status_code=409, detail="The display has no plan to show a screen in")
    machine = getattr(request.app.state, "engine", None)
    if machine is None:
        raise HTTPException(status_code=503, detail="The engine is off")
    plan = tv["playlist"]
    if body.screen is not None:
        screen = plan["screens"].get(body.screen)
        if screen is None or screen.get("kind") != "screen":
            raise HTTPException(status_code=422, detail="No such screen in the display's plan")
        held = {"screen": body.screen}
    elif body.card is not None:
        held = {"card": body.card}
    else:
        try:
            with closing(store.connect()) as connection:
                held = {"inline": store.check_inline(body.inline, connection)}
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
    until = _hold_until(tv, machine, body.hold)
    if not store.set_hold(tv_id, held, until):
        raise HTTPException(status_code=404, detail="No such display")  # retired since the check
    machine.wake(tv_id)
    return JSONResponse({"queued": True, "hold_until": until.isoformat()}, status_code=202, headers=NO_STORE)


PICTURE_TYPES = {"image/jpeg", "image/png"}


@app.post("/api/v1/displays/{tv_id}/show/picture", status_code=202, dependencies=[Depends(require_role("admin"))],
          openapi_extra={"requestBody": {"required": True, "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}},
                                                                       "image/png": {"schema": {"type": "string", "format": "binary"}}}}},
          responses={404: {"description": "no such display"},
                     409: {"description": "no plan, or the slot now on is an off slot"},
                     413: {"description": "the picture is over 20 MB"}, 415: {"description": "not a JPEG or PNG"},
                     422: {"description": "the picture cannot be read, or a bad hold"},
                     503: {"description": "the engine is off or the store cannot be written"}})
async def show_picture(tv_id: int, request: Request, hold: str | None = None) -> JSONResponse:
    """Show now with a picture (#84): the body is the raw image (`Content-Type: image/jpeg` or `image/png`, at most
    20 MB). It is decoded in a child process and shown on the display's size on black, never cropped, with no
    metadata. `hold` is 1 to 1440 minutes or `tonight`; without it the picture stays until the slot now on ends. A new
    one replaces the old hold. 202 with `{queued, hold_until}`. Every check that needs no body runs before the body is
    read."""
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in PICTURE_TYPES:
        raise HTTPException(status_code=415, detail="Send a JPEG or PNG with that Content-Type")
    minutes: int | str | None = None
    if hold is not None:
        minutes = "tonight" if hold == "tonight" else int(hold) if hold.isascii() and hold.isdigit() and len(hold) <= 5 else -1
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > upload.MAX_BYTES:
        raise HTTPException(status_code=413, detail="The picture is bigger than 20 MB")
    machine = getattr(request.app.state, "engine", None)
    try:
        tv = await asyncio.to_thread(_picture_target, tv_id, machine, minutes)  # store and calendar reads, off the loop
    except (sqlite3.Error, ValueError, OSError) as error:
        log.warning("show picture: %s: %s", type(error).__name__, error)
        raise HTTPException(status_code=503, detail="The store could not be read or written") from None
    raw = bytearray()
    async for chunk in request.stream():  # stopped at 20 MB: the rest is never read
        raw += chunk
        if len(raw) > upload.MAX_BYTES:
            raise HTTPException(status_code=413, detail="The picture is bigger than 20 MB")
    try:
        sha = await asyncio.to_thread(upload.make, bytes(raw), tv.get("resolution"))
    except upload.UploadError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except OSError as error:  # a full or unwritable picture folder
        log.warning("show picture: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The picture could not be stored") from None
    try:
        # the hold starts when the picture is ready, not when the request began: reading and decoding took time
        until = await asyncio.to_thread(_hold_until, tv, machine, minutes)
        written = await asyncio.to_thread(store.set_hold, tv_id, {"upload": sha}, until)
    except (sqlite3.Error, ValueError, OSError) as error:
        log.warning("show picture: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    finally:
        await asyncio.to_thread(upload.tidy)  # a file no hold names goes after ten minutes, also with no render running
    if not written:
        raise HTTPException(status_code=404, detail="No such display")  # retired since the check
    machine.wake(tv_id)
    return JSONResponse({"queued": True, "hold_until": until.isoformat()}, status_code=202, headers=NO_STORE)


IMPORT_BYTES = 200 * 1024 * 1024  # one upload: a zip of pictures, kept whole in memory while it is unpacked
_import_one_at_a_time = asyncio.Lock()


@app.post("/api/v1/imports", status_code=202, dependencies=[Depends(require_role("admin"))],
          openapi_extra={"requestBody": {"required": True, "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}},
          responses={413: {"description": "the upload is over 200 MB"}, 422: {"description": "nothing to import, or a zip that is refused"},
                     503: {"description": "the store cannot be written"}})
async def create_import(request: Request, name: str = "picture", kind: str | None = None) -> JSONResponse:
    """Start an import (#282, art import): the body is one picture (JPEG, PNG, WebP, or HEIC when the server can read it)
    or one zip of pictures, at most 200 MB, whatever its `Content-Type`: the kind is read from the content, never
    from `name` or a header. `name` is the file's name, shown in the progress list (default `picture`). `kind` (`poster`, `artwork`, `drawing` or `photo`, else 422) is set on every card of the import and wins over the tagger's proposal. 202 with the
    import as `GET /api/v1/imports/{id}` shows it; the work goes on in the background, also when the app is closed
    and after a restart. A picture that cannot be read does not refuse the upload: it is an item with an `error`."""
    if kind is not None and kind not in imports.KINDS:
        raise HTTPException(status_code=422, detail="The kind is poster, artwork, drawing or photo")
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        declared = 0
    if declared > IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="The upload is bigger than 200 MB")
    async with _import_one_at_a_time:  # one body in memory at a time: the others wait their turn
        raw = bytearray()
        async for chunk in request.stream():  # stopped at the cap: the rest is never read
            raw += chunk
            if len(raw) > IMPORT_BYTES:
                raise HTTPException(status_code=413, detail="The upload is bigger than 200 MB")
        if not raw:
            raise HTTPException(status_code=422, detail="Send a picture or a zip as the body")
        try:
            found = await asyncio.to_thread(_start_import, raw, name, kind)
        except imports.Refused as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        except (sqlite3.Error, OSError) as error:
            log.warning("import: %s", type(error).__name__)
            raise HTTPException(status_code=503, detail="The import could not be stored") from None
        finally:
            del raw
    imports.kick()
    return JSONResponse(found, status_code=202, headers=NO_STORE)


def _start_import(data: bytes, name: str, kind: str | None = None) -> dict:
    job = imports.begin("zip" if data[:4] in (b"PK\x03\x04", b"PK\x05\x06") else "upload", staging=True)  # the worker leaves it alone
    try:
        if kind:
            imports.set_kind(job, kind)
        imports.stage(job, name if name.isprintable() else "picture", data)
        imports.queue(job)
    except Exception:
        imports.discard(job)  # nothing half-staged is left to be run
        raise
    return imports.status(job)


@app.post("/api/v1/imports/{import_id}/resume", status_code=202, dependencies=[Depends(require_role("admin"))],
          responses={404: {"description": "no such import"}, 409: {"description": "the import is not paused"}})
def resume_import(import_id: int) -> JSONResponse:
    """Take a paused import up again (#373): 202 with the import, now `queued`. The worker checks the cause first; when it
    still holds (key refused, over the cap, no price) the import pauses again with the same reason. 409 when it is not
    paused (queued, running, done or failed); 404 for an unknown id. The pictures already done stay done."""
    try:
        found = imports.resume(import_id)
    except imports.NotPaused:
        raise HTTPException(status_code=409, detail="The import is not paused") from None
    except OverflowError:
        found = None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    if found is None:
        raise HTTPException(status_code=404, detail="No such import")
    imports.kick()
    return JSONResponse(found, status_code=202, headers=NO_STORE)


@app.get("/api/v1/imports", dependencies=[Depends(require_role("admin"))],
         responses={503: {"description": "the store cannot be read"}})
def list_imports() -> JSONResponse:
    """The last 20 imports, newest first (#283): `{imports: [{id, source, state, pause_reason, created_at, updated_at,
    counts, total}]}`. An import still being put in is not listed; `GET /api/v1/imports/{id}` has the items."""
    try:
        return JSONResponse({"imports": imports.recent(20)}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.get("/api/v1/imports/{import_id}", dependencies=[Depends(require_role("admin"))],
         responses={404: {"description": "no such import"}})
def get_import(import_id: int) -> JSONResponse:
    """One import (#282): `{id, source, state, pause_reason, created_at, updated_at, counts, with_mat, to_review, items}`. `state` is `queued`,
    `running`, `paused` (with a `pause_reason`: `key`, `cap`, `provider`, `not_set`, `no_price` or, for a re-tag, `stopped`), `done` or `failed`;
    `counts` has `waiting`, `working`, `done`, `skipped` and `failed` pictures; each item has `id`, `name`, `state`,
    `error` and, once it has a card, `card_id`. A re-tag (`source: retag`, #472) also has `retag: {tags, mode, added}`: the tags it
    asks about, its mode and how many pictures got each tag so far. Poll it for progress."""
    try:
        found = imports.status(import_id)
    except OverflowError:  # an id no import can have
        found = None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    if found is None:
        raise HTTPException(status_code=404, detail="No such import")
    return JSONResponse(_with_retag(found), headers=NO_STORE)


def _with_retag(found: dict) -> dict:
    """A re-tag's status carries what it asked and added (#472)."""
    if found.get("source") != "retag":
        return found
    return {**found, "retag": retag.details(found["id"])}


def _retag_tags(names: list[str] | None) -> list[str]:
    """The tags a re-tag asks about: `names` as given, else the tags added since the last run."""
    return list(dict.fromkeys(names)) if names is not None else [tag["name"] for tag in retag.new_tags()]


@app.get("/api/v1/retag/preview", dependencies=[Depends(require_role("admin"))],
         responses={422: {"description": "a tag that is not in the tag list"}, 503: {"description": "the store cannot be read"}})
def retag_preview(tags: Annotated[str | None, Query(max_length=16000)] = None) -> JSONResponse:
    """What a re-tag would do, before it starts (#472): `{tags, new, since, since_at, pictures, estimate_eur, cap_eur, spent_eur, provider,
    model, leaves_house, mode, running}`. `tags` (comma-separated names) is the question; left out, it is the tags added
    since the last finished re-tag (`new`, none before the first run, then the owner picks). `pictures` counts the pictures
    in the vault, `estimate_eur` is that many calls at the expected price (0 on the device), `leaves_house` is true when
    the pictures go to an outside provider, `mode` is `add` or `replace` and `running` the id of a re-tag that is open."""
    try:
        names = [name for name in tags.split(",") if name] if tags else None  # an empty `tags=` is no `tags`
        if names is not None and len(names) > 500:
            raise HTTPException(status_code=422, detail="Ask about at most 500 tags")
        known = {tag["name"] for tag in retag.all_tags()}
        asked = _retag_tags(names)
        unknown = sorted(set(asked) - known)
        if unknown:
            raise HTTPException(status_code=422, detail=f"Not in the tag list: {', '.join(unknown[:10])}")
        count = len(retag.live_cards())
        status = connections.ai_status(pictures=count)
        return JSONResponse({"tags": asked, "new": [tag["name"] for tag in retag.new_tags()], "since": retag.last(), "since_at": retag.last_at(), "pictures": count,
                             "estimate_eur": status["estimate_eur"] if status["estimate_eur"] is not None else 0.0,
                             "cap_eur": status["limits"]["cap_eur"], "spent_eur": status["spent"]["eur"],
                             "provider": status["provider"], "model": status["model"],
                             "leaves_house": status["provider"] not in (None, "on-device"),
                             "mode": retag.mode(), "running": retag.unfinished()}, headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


class RetagStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tags: list[Annotated[str, Field(min_length=1, max_length=30)]] | None = Field(default=None, max_length=500)
    card_ids: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = Field(default=None, max_length=20000)


@app.post("/api/v1/retag", status_code=202, dependencies=[Depends(require_role("admin"))],
          responses={409: {"description": "a re-tag is already open"}, 422: {"description": "no tag to ask about, an unknown tag, or a picture that is not in the vault"},
                     503: {"description": "the store cannot be written"}})
def start_retag(body: RetagStart) -> JSONResponse:
    """Start a re-tag (#472): the AI looks again at pictures already in the vault and says which of the tags asked about fit.
    `tags` (names) is the question, default the tags added since the last finished re-tag; `card_ids` the pictures,
    default every picture in the vault. The answer is 202 with the import, as `GET /api/v1/imports/{id}` shows it
    (`source` is `retag`); it counts and pauses like an import (`cap`, `key`, `provider`, `not_set`, `no_price`, and `stopped`),
    `POST /api/v1/imports/{id}/resume` goes on, `POST /api/v1/imports/{id}/stop` pauses it. What a run adds or removes follows the
    `mode` of the preview (`add` never removes a tag; `replace` removes only tags the AI set earlier, asked about and
    no longer fitting; the owner's tags stay). A run over the whole vault moves the last-run marker to the newest tag when it finishes, unless it left out a tag that was new (that one stays new); the first run sets the baseline.
    409 while another re-tag is queued, running or paused; 422 for no tag, an unknown tag or an unknown picture."""
    try:
        asked = _retag_tags(body.tags or None)  # an empty list is no list: the new tags
        marker = retag.marker_for(asked) if body.card_ids is None else None
        found = retag.begin(body.card_ids, asked, marker=marker)
        started = _with_retag(imports.status(found))  # before the worker is woken: the 202 shows the job as queued
    except imports.Refused as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except retag.Busy:
        raise HTTPException(status_code=409, detail="A re-tag is already open") from None
    except (sqlite3.Error, OSError):
        raise HTTPException(status_code=503, detail="The re-tag could not be stored") from None
    imports.kick()
    return JSONResponse(started, status_code=202, headers=NO_STORE)


@app.post("/api/v1/imports/{import_id}/stop", dependencies=[Depends(require_role("admin"))],
          responses={404: {"description": "no such import"}, 409: {"description": "only a queued or running re-tag can be stopped"},
                     503: {"description": "the store cannot be written"}})
def stop_import(import_id: int) -> JSONResponse:
    """Pause a re-tag (#472) with the reason `stopped`: the picture being asked about finishes first, then the run waits;
    `POST /api/v1/imports/{id}/resume` goes on. 404 for an unknown id; 409 for an import that is not a queued or running re-tag."""
    try:
        before = imports.status(import_id)
        if before is None:
            raise HTTPException(status_code=404, detail="No such import")
        if before["source"] != "retag" or before["state"] not in ("queued", "running"):
            raise HTTPException(status_code=409, detail="Only a queued or running re-tag can be stopped")
        found = retag.stop(import_id)
    except retag.NotStoppable:  # it finished or paused between the check and the stop
        raise HTTPException(status_code=409, detail="Only a queued or running re-tag can be stopped") from None
    except OverflowError:
        raise HTTPException(status_code=404, detail="No such import") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    return JSONResponse(found, headers=NO_STORE)


class ArtImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1, max_length=40)
    id: str = Field(min_length=1, max_length=300)


@app.get("/api/v1/art-search", dependencies=[Depends(require_role("admin"))],
         responses={422: {"description": "no such art source, or nothing to search for"},
                    429: {"description": "the source asks us to wait"}, 502: {"description": "the source cannot be reached"},
                    503: {"description": "the store cannot be read"}})
def art_search(source: str, q: str = Query(max_length=200)) -> JSONResponse:
    """Searches an art source (#300; `source=commons`, Wikimedia Commons) for pictures Wandbild may take: `{source, q, results}`,
    each result with its `id`, `title`, `author`, `credit`, `licence`, `source`, size and `thumb`, and `vault`: the id of the card
    that already holds it, else null. A search text, a `Category:` or a `File:` title. A request goes out only when this is
    called: nothing is searched or fetched by itself."""
    if not q.strip():
        raise HTTPException(status_code=422, detail="Search for a text, a Category: or a File: title")
    try:
        results = artsearch.search(source, q)
    except artsearch.NoSuchSource as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error).split(": ", 1)[-1]) from None
    except artsearch.Unavailable as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    return JSONResponse({"source": source, "q": q.strip(), "results": results}, headers=NO_STORE)


@app.post("/api/v1/art-search/import", dependencies=[Depends(require_role("admin"))],
          responses={200: {"description": "the vault already holds this picture: `{card_id, added: false, skipped: duplicate}`, nothing downloaded"},
                     202: {"description": "the picture is downloaded and queued as an import (source: the art source): the import, as `GET /api/v1/imports/{id}` shows it"},
                     422: {"description": "a licence or an author the source does not allow, or an id the source does not know"},
                     429: {"description": "the source asks us to wait"}, 502: {"description": "the source cannot be reached"},
                     503: {"description": "the store cannot be written"}})
def art_import(body: ArtImport) -> JSONResponse:
    """Imports one picture of an art source (#300): the picture is downloaded and a normal import job is queued for it, so the AI
    tagging, the monthly cap, pause and resume and the progress list work as for an upload. 202 with the import (`source` is the
    art source's name); the card keeps the title, author, source, licence and credit and is `family: ask` until reviewed. A
    picture the vault holds already (by its source) is 200 `{card_id, added: false, skipped: duplicate}` with no download; the same
    bytes under another id end as a skipped item of the import."""
    try:
        done = artsearch.import_picture(body.source, body.id)
    except artsearch.NoSuchSource as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except imports.Refused as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except artsearch.Unavailable as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except (sqlite3.Error, OSError):
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    if "skipped" not in done:
        imports.kick()
    return JSONResponse(done, status_code=200 if "skipped" in done else 202, headers=NO_STORE)


IMMICH_CAP = 100  # photos downloaded by one press of the import button
IMMICH_OFF = "Immich is not set up: save its address and API key first."
IMMICH_SILENT = "Immich does not answer."  # never the address, the key or a photo's name


def _immich() -> plugins.Plugin:
    """The Family photos plug-in, set up: 404 when it is not there, 422 when its address or key is missing."""
    try:
        found = artsearch.source("immich")
    except artsearch.NoSuchSource:
        raise HTTPException(status_code=404, detail="No such plug-in") from None
    if not found.configured():
        raise HTTPException(status_code=422, detail=IMMICH_OFF)
    return found


def _immich_ask(call):
    """One request to Immich: a stored address that is not valid is 422, any failure of the network or of the answer is 502."""
    try:
        return call()
    except config_store.ConfigError:
        raise HTTPException(status_code=422, detail=IMMICH_OFF) from None
    except (plugin_http.FetchError, ValueError):  # http.TooLarge and a bad body are ValueErrors
        raise HTTPException(status_code=502, detail=IMMICH_SILENT) from None


@app.get("/api/v1/immich/albums", dependencies=[Depends(require_role("admin"))],
         responses={422: {"description": "the address or the API key is not set"}, 502: {"description": "Immich does not answer"},
                    503: {"description": "the store cannot be read"}})
def immich_albums() -> JSONResponse:
    """The albums of the family's Immich server (Admin only, #29): `{albums: [{id, name, count, chosen, new}]}`. `chosen` is true for
    an album in the plug-in's `albums` setting; `new` is how many of its photos the vault does not hold yet (a video, a trashed
    and an archived asset do not count), and null for an album that is not chosen. A request goes out only when this is called.
    422 while the address or the key is not set; 502 `Immich does not answer.` for any failure of the network or of the answer
    (never the address or the key)."""
    plugin = _immich()
    settings = plugin.values()
    found = _immich_ask(lambda: plugin.module.albums(settings))
    wanted = set(plugin.module.chosen(settings))
    try:
        held = artsearch.in_vault("immich", retired=True) if wanted else {}
        listed = []
        for album in found:
            new = None
            if album["id"] in wanted:
                every = _immich_ask(lambda: plugin.module.photos(settings, album["id"]))
                new = sum(1 for photo in every if photo["id"] not in held)
            listed.append({**album, "chosen": album["id"] in wanted, "new": new})
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    return JSONResponse({"albums": listed}, headers=NO_STORE)


@app.post("/api/v1/immich/import", dependencies=[Depends(require_role("admin"))],
          responses={200: {"description": "`{added: 0, skipped: \"none new\"}`: every photo of the chosen albums is in the vault already"},
                     202: {"description": "the new photos are downloaded and queued as one import (source: immich)"},
                     422: {"description": "the address or the API key is not set"}, 502: {"description": "Immich does not answer"},
                     503: {"description": "the store cannot be written"}})
def immich_import() -> JSONResponse:
    """Imports the new photos of the chosen albums (Admin only, #29), no body. Each photo the vault does not hold yet (by its
    Immich id) is downloaded, at most 100 per press (`capped: true` and `cap: 100` in the answer when more are left: press again),
    and one import job is queued (source `immich`) as for any import: 202 with the import, as `GET /api/v1/imports/{id}` shows
    it, plus `capped` and `cap`. 200 `{added: 0, skipped: "none new"}` when nothing is new. Each card is a private photo
    with the file name (without its extension) as title and no artist or licence. With the plug-in's `tag_ai` off the cards
    are `family: ok`, `review: done` and have no tags, and no AI connection is needed or used; with it on they are
    `family: ask`, `review: needs` and the normal AI tagging runs. The same bytes are never added twice."""
    plugin = _immich()
    module, settings = plugin.module, plugin.values()
    tagging_on = module.tag_ai(settings)
    try:
        held = artsearch.in_vault("immich", retired=True)  # a photo the owner retired is not fetched again
        new, seen, capped = [], set(), False
        for album in module.chosen(settings):
            for photo in _immich_ask(lambda: module.photos(settings, album)):
                if photo["id"] in held or photo["id"] in seen:
                    continue
                if len(new) >= IMMICH_CAP:
                    capped = True
                    break
                seen.add(photo["id"])
                new.append(photo)
            if capped:
                break
        if not new:
            return JSONResponse({"added": 0, "skipped": "none new"}, headers=NO_STORE)
        job = imports.begin("immich", staging=True)  # the worker leaves it alone while it is staged
        staged = 0
        try:
            imports.set_kind(job, "photo")
            for photo in new:
                def one(photo=photo):
                    try:
                        return module.download(settings, photo["id"])
                    except plugin_http.TooLarge:  # a file over 20 MB is left out, the others go on
                        return None
                data = _immich_ask(one)
                if data is None:
                    continue
                title = imports._title(photo["name"])
                fields = {"title": title, "artist": "", "source": {"site": "immich", "id": photo["id"]}, "kind": "photo",
                          "private": True, **({"family": "ok", "review": "done", "words": []} if not tagging_on
                                              else {"family": "ask", "review": "needs"})}
                try:
                    staged += len(imports.stage_with_fields(job, title, data, fields))
                except imports.Refused:  # one asset that is not a picture is left out, the others go on
                    continue
            if not staged:  # every photo was too big: nothing to run
                imports.discard(job)
                return JSONResponse({"added": 0, "skipped": "none new"}, headers=NO_STORE)
            imports.queue(job)
        except Exception:
            imports.discard(job)  # nothing half-staged is left to be run
            raise
        imports.kick()
        started = imports.status(job)
    except imports.Refused as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except (sqlite3.Error, OSError):
        raise HTTPException(status_code=503, detail="The import could not be stored") from None
    return JSONResponse({**started, "capped": capped, "cap": IMMICH_CAP}, status_code=202, headers=NO_STORE)


@app.delete("/api/v1/displays/{tv_id}/show", status_code=202, dependencies=[Depends(require_role("admin"))],
            responses={503: {"description": "the engine is off"}})
def end_show_now(tv_id: int, request: Request) -> JSONResponse:
    """End the hold (#84): the display goes back to the plan's screen at once. Also 202 when it has none."""
    _live_display(tv_id)
    machine = getattr(request.app.state, "engine", None)
    if machine is None:
        raise HTTPException(status_code=503, detail="The engine is off")
    try:
        store.clear_hold(tv_id)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    machine.wake(tv_id)
    return JSONResponse({"queued": True}, status_code=202, headers=NO_STORE)


SCREEN_PAGE = Path(__file__).with_name("screen.html")


@app.get("/api/v1/displays/{tv_id}/screen", response_class=HTMLResponse)
def display_screen(tv_id: int) -> HTMLResponse:
    """The web screen's page (#52): a static shell that holds no token and no id. It reads the token from its own
    address (the fragment, or `?token=`) and fetches `/picture` with it, so the shell itself needs no login; the
    picture route is what the token guards."""
    try:
        page = SCREEN_PAGE.read_text(encoding="utf-8")
    except OSError as error:
        log.error("the screen page cannot be read: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The screen page is not available") from None
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def picture_access(tv_id: int, request: Request, token: str | None = None,
                   credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> callers.Caller:
    """Who may fetch a display's picture: any bearer token of a user caller, or a display token of exactly this
    display. This is the one route that also takes `?token=` (a screen that cannot send a header), and there only
    a display token counts. A display token of another display is 403, no valid token 401."""
    if credentials:
        found = _authenticate(credentials.credentials)
    else:
        found = _authenticate(token, display_only=True) if token else None  # a user's token in an address would end
        #                                                                    up in histories and logs: never accepted
    request.state.caller_name = found.name if found else None
    if found is None:
        raise HTTPException(status_code=401, detail="Invalid bearer token", headers={"WWW-Authenticate": "Bearer"})
    if found.role == "display" and found.tv_id != tv_id:
        raise HTTPException(status_code=403, detail="A display token reaches only its own screen")
    return found


def _etag(sha: str) -> str:
    return f'"{sha}"'


def _matches(headers: list[str], etag: str) -> bool:
    return any(part.strip().removeprefix("W/") in (etag, "*") for header in headers for part in header.split(","))


@app.get("/api/v1/displays/{tv_id}/picture")
def display_picture(tv_id: int, request: Request, content_id: str | None = None,
                    found: callers.Caller = Depends(picture_access)):
    """A picture of ours. With `content_id` (a user caller): that one, as the bar's thumbnail. Without it, or from
    a display's own token: the picture the display shows now, the newest successful select, with an ETag (its
    sha256) and 304 for a screen that already holds it. A display token's fetch is the screen's check-in. The TV is
    never asked for a picture."""
    headers = {"Referrer-Policy": "no-referrer"}
    screen = found.role == "display"
    if content_id is not None and not screen:
        file = store.picture_file(tv_id, content_id)
        if file is None:
            raise HTTPException(status_code=404, detail="no such picture of ours")
        return FileResponse(file, media_type="image/jpeg", headers={**headers, "Cache-Control": "private, max-age=3600"})
    current = (store.selected(tv_id) or [None])[0]
    file = store.picture_file(tv_id, current) if current else None
    sha = store.picture_sha(tv_id, current) if file else None
    if screen:  # every display fetch is a check-in, also one that finds nothing to show (the screen holds nothing)
        kind = displays.known().get(store.display_adapter(tv_id) or "")
        check_in = getattr(kind.module, "check_in", None) if kind else None
        if check_in:
            check_in(tv_id, current if file and sha else None)
    if file is None or not sha:  # never cached: the screen polls this address until the first picture exists
        raise HTTPException(status_code=404, detail="no picture selected yet", headers={"Cache-Control": "no-store"})
    headers |= {"Cache-Control": "no-cache, private", "ETag": _etag(sha)}
    if _matches(request.headers.getlist("if-none-match"), headers["ETag"]):
        return Response(status_code=304, headers=headers)
    return FileResponse(file, media_type="image/jpeg", headers=headers)


class NewDisplay(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    adapter: str
    resolution: str
    address: str | None = None
    plan: str | None = None


class DisplayChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    resolution: str | None = None
    plan: str | None = None
    quiet_hours: str | None = None  # HH:MM-HH:MM; null clears the display's own window
    refresh: StrictInt | None = None  # 1, 3, 6 or 24 hours between pictures; null: the house's rate (#293)
    kinds: list[str] | None = None  # the card kinds this display may show (#415); null or all four: no limit; an empty list is 422


class OwnPlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str | None = Field(None, alias="from")  # the plan a display with no plan starts from


class RefreshIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh: StrictInt | None


class QuietHoursIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quiet_hours: str | None


def _setup(call, *args):
    try:
        return call(*args)
    except displaysetup.DisplayError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except OverflowError:  # an id too large for the store
        raise HTTPException(status_code=404, detail="no such display") from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


NO_STORE = {"Cache-Control": "no-store"}


@app.post("/api/v1/displays", status_code=201, dependencies=[Depends(require_role("admin"))])
def create_display(body: NewDisplay) -> JSONResponse:
    """Create a display. A pull display (the web screen) also gets its display token, shown once in `token`."""
    created, token = _setup(displaysetup.create, body.name, body.adapter, body.resolution, body.address, body.plan)
    return JSONResponse({**created, **({"token": token} if token else {})}, status_code=201, headers=NO_STORE)


@app.get("/api/v1/displays/{tv_id}", dependencies=[Depends(require_role("admin"))])
def read_display(tv_id: int) -> dict:
    found = _setup(displaysetup.get, tv_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such display")
    return found


@app.get("/api/v1/quiet-hours", dependencies=[Depends(require_role("admin", "family"))])
def get_quiet_hours() -> JSONResponse:
    """The house's quiet-hours window (#83): `{quiet_hours}`, `HH:MM-HH:MM` in Europe/Vienna, or null for none."""
    return JSONResponse({"quiet_hours": config_store.get(config_store.QUIET_HOURS)}, headers=NO_STORE)


@app.put("/api/v1/quiet-hours", dependencies=[Depends(require_role("admin"))])
def put_quiet_hours(body: QuietHoursIn) -> JSONResponse:
    """Set the house's window, or `null` to remove it. The screens and Art Mode are not sent inside it; an off slot and
    Try now are not held back. A display's own window replaces it for that display."""
    try:
        if body.quiet_hours is None:
            config_store.delete_setting(config_store.QUIET_HOURS)
        else:
            config_store.put_setting(config_store.QUIET_HOURS, body.quiet_hours)
    except config_store.Unavailable as error:  # first: it is a ConfigError too
        raise HTTPException(status_code=503, detail=str(error)) from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    return JSONResponse({"quiet_hours": config_store.get(config_store.QUIET_HOURS)}, headers=NO_STORE)


def _house_refresh() -> JSONResponse:
    return JSONResponse({"refresh": refresh.effective(None, config_store.get(refresh.SETTING))}, headers=NO_STORE)


@app.get("/api/v1/refresh", dependencies=[Depends(require_role("admin", "family"))])
def get_refresh() -> JSONResponse:
    """The house's refresh rate (#293): `{refresh}`, hours between pictures on a display with no rate of its own: 1, 3, 6 or 24 (the default)."""
    try:
        return _house_refresh()
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None


@app.put("/api/v1/refresh", dependencies=[Depends(require_role("admin"))])
def put_refresh(body: RefreshIn) -> JSONResponse:
    """Set the house's rate to 1, 3, 6 or 24 hours; `null` returns it to the default, 24. A display's own rate replaces it for that display."""
    try:
        if body.refresh is None:
            config_store.delete_setting(refresh.SETTING)
        else:
            try:
                refresh.check(body.refresh)
            except ValueError as error:
                raise HTTPException(status_code=422, detail=str(error)) from None
            config_store.put_setting(refresh.SETTING, str(body.refresh))
        return _house_refresh()
    except config_store.Unavailable as error:  # first: it is a ConfigError too
        raise HTTPException(status_code=503, detail=str(error)) from None
    except config_store.ConfigError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


@app.put("/api/v1/displays/{tv_id}", dependencies=[Depends(require_role("admin"))])
def change_display(tv_id: int, body: DisplayChange) -> dict:
    return _setup(displaysetup.update, tv_id, body.model_dump(exclude_unset=True))


@app.post("/api/v1/displays/{tv_id}/plan/own", dependencies=[Depends(require_role("admin"))],
          responses={201: {"description": "a new copy was made"}, 409: {"description": "retired, a display name that cannot be a plan name, or the name is taken"},
                     422: {"description": "`from` is not a plan"}})
def own_display_plan(tv_id: int, body: OwnPlanIn | None = None) -> JSONResponse:
    """Copy the plan this display shows to "<display> plan" and show the copy, so a change to it leaves the other
    displays alone. 201 for a new copy; a repeat answers 200 with the same copy and changes nothing. A display with no
    plan starts from `from` (a plan name), or, with no `from`, from the starter plan (#314)."""
    shown, made = _setup(displaysetup.own_plan, tv_id, None, body.source if body else None)
    return JSONResponse(shown, status_code=201 if made else 200, headers=NO_STORE)


@app.delete("/api/v1/displays/{tv_id}", dependencies=[Depends(require_role("admin"))])
def retire_display(tv_id: int) -> dict:
    """Retire a display: it leaves the engine, the lists and the notice, its tokens stop working, and its pictures
    and log stay. `POST .../restore` brings it back."""
    shown = _setup(displaysetup.retire, tv_id)
    pairing.forget(tv_id)
    return shown


@app.post("/api/v1/displays/{tv_id}/restore", dependencies=[Depends(require_role("admin"))])
def restore_display(tv_id: int) -> JSONResponse:
    """Bring a retired display back; a pull display gets a new token, shown once."""
    restored, token = _setup(displaysetup.restore, tv_id)
    pairing.forget(tv_id)
    return JSONResponse({**restored, **({"token": token} if token else {})}, headers=NO_STORE)


def _pair_target(tv_id: int):
    """The live display's row and its display module, for pairing."""
    row = _setup(displaysetup.get, tv_id)
    if row is None or row["retired_at"]:
        raise HTTPException(status_code=404, detail="no such display")
    return row, displays.known().get(row["adapter"])


@app.post("/api/v1/displays/{tv_id}/pair", status_code=202, dependencies=[Depends(require_role("admin"))])
def pair_display(tv_id: int) -> JSONResponse:
    """Start pairing: the display shows an Allow prompt for each step. Returns at once; read `GET .../pair` for the
    step. 422 for a display with no pairing, 409 while a pairing of this display runs."""
    row, display = _pair_target(tv_id)
    try:
        return JSONResponse(pairing.start(row, display.module if display else None), status_code=202, headers=NO_STORE)
    except pairing.PairError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None


@app.get("/api/v1/displays/{tv_id}/pair", dependencies=[Depends(require_role("admin"))])
def pair_progress(tv_id: int) -> JSONResponse:
    """The pairing's step in memory: `state` idle, running, done or failed; `step` of `steps`; `error` on failure."""
    _pair_target(tv_id)
    return JSONResponse(pairing.progress(tv_id), headers=NO_STORE)


@app.post("/api/v1/displays/{tv_id}/token", dependencies=[Depends(require_role("admin"))])
def new_display_token(tv_id: int) -> JSONResponse:
    """A new token for a pull display, shown once; the old one stops working."""
    return JSONResponse({"token": _setup(displaysetup.mint_token, tv_id)}, headers=NO_STORE)


SAMPLE = playlist.load_sample()


@app.get("/api/v1/preview/plugins/{name}", dependencies=[Depends(caller)])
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


@app.get("/api/v1/preview/gallery", dependencies=[Depends(caller)])
def preview_gallery() -> HTMLResponse:
    """Every plug-in folder as a card with its sample (#88); never composed, so no vault picture reaches it."""
    page, _ = gallery.build()
    return HTMLResponse(page)


def _render_screen(tv_id: int, plan: dict | None, at: datetime | None) -> Response:
    """The JPEG of the screen `plan` shows on display `tv_id` at `at`; nothing is stored."""
    try:
        display = _setup(displaysetup.get, tv_id)
        if display is None or display["retired_at"]:
            raise HTTPException(status_code=404, detail="no such display")
        if plan is None:
            plan = store.display_playlist(tv_id)
        if plan is None:
            raise HTTPException(status_code=409, detail="the display has no plan")
        when = playlist.local(at) if at else datetime.now(playlist.TZ)
        slot = playlist.timeline(plan, when, 3, calendars.load())[0]
    except store.NoSuchDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except OverflowError:
        raise HTTPException(status_code=422, detail="at is out of range") from None
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        log.warning("render of display %s: the plan could not be resolved: %s", tv_id, type(error).__name__)
        raise HTTPException(status_code=503, detail="The plan could not be read") from None
    return _render_slot(tv_id, slot, display)


def _render_slot(tv_id: int, slot: dict, display: dict) -> Response:
    """The JPEG of one plan slot, rendered from live data for a person to look at; nothing is stored and no vault
    picture is remembered."""
    if slot["kind"] != "screen":
        raise HTTPException(status_code=409, detail=f"the display shows {slot['kind']} then, not a screen of ours")
    try:
        data = compose.render_slot({**slot, "display_id": tv_id}, getattr(app.state, "plugins", None), "live",
                                   display["resolution"])
    except (render.RenderError, sqlite3.Error, OSError, TypeError, KeyError, ValueError, IndexError,
            AttributeError) as error:
        log.warning("render of display %s not made: %s", tv_id, type(error).__name__)
        raise HTTPException(status_code=503, detail="The screen could not be rendered") from None
    return Response(data, media_type="image/jpeg", headers=NO_STORE)


@app.get("/api/v1/preview/picture", dependencies=[Depends(require_role("admin", "family"))],
         responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "no such display or slot"},
                    409: {"description": "no plan, or the slot is not a screen of ours"},
                    422: {"description": "a date out of range, or a missing or unreadable parameter"},
                    503: {"description": "the screen could not be rendered"}})
def preview_picture(display: int, date: date_type, slot: str) -> Response:
    """The picture of one slot of one date for a display (#15): what `GET /api/v1/preview?display=&date=` lists, rendered
    from live data when asked: the plan's screen, without a hold or the quiet-hours gate. Nothing is stored and no vault picture is
    remembered. `date` runs from yesterday to 62 days ahead."""
    today = datetime.now(playlist.TZ).date()
    if not today - timedelta(days=1) <= date <= today + timedelta(days=62):
        raise HTTPException(status_code=422, detail="date runs from yesterday to 62 days ahead")
    try:
        shown = _setup(displaysetup.get, display)
        if shown is None or shown["retired_at"]:
            raise HTTPException(status_code=404, detail="no such display")
        plan = store.display_playlist(display)
        if plan is None:
            raise HTTPException(status_code=409, detail="the display has no plan")
        entry = next((e for e in playlist.day(plan, date, calendars.load()) if e["slot"] == slot), None)
    except store.NoSuchDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
        log.warning("preview picture of display %s: the plan could not be resolved: %s", display, type(error).__name__)
        raise HTTPException(status_code=503, detail="The plan could not be read") from None
    if entry is None:
        raise HTTPException(status_code=404, detail="no such slot on that date")
    return _render_slot(display, entry, shown)


@app.get("/api/v1/displays/{tv_id}/render", dependencies=[Depends(require_role("admin", "family"))],
         responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "no such display"},
                    409: {"description": "no plan, or no screen of ours at that time"}})
def render_display(tv_id: int, at: datetime | None = None) -> Response:
    """The picture the display's plan shows at `at` (default now), rendered from live data, 1 JPEG; stores nothing."""
    return _render_screen(tv_id, None, at)


def _draft_size(request: Request) -> None:
    """A draft plan is small: refuse a big one by its declared length before the body is read."""
    try:
        size = int(request.headers.get("content-length", "0"))
    except ValueError:
        size = 0
    if size > 256 * 1024:
        raise HTTPException(status_code=413, detail="The draft plan is too big")


@app.post("/api/v1/displays/{tv_id}/render", dependencies=[Depends(_draft_size), Depends(require_role("admin"))],
          responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "no such display"},
                     409: {"description": "no screen of ours at that time"}})
def render_draft(tv_id: int, body: dict, at: datetime | None = None) -> Response:
    """The picture a draft plan (the body) would show on the display at `at`; the draft goes through the plan
    check first (422) and is never stored. The body is at most 256 KiB (413)."""
    shown = _setup(displaysetup.get, tv_id)
    if shown is None or shown["retired_at"]:
        raise HTTPException(status_code=404, detail="no such display")
    try:
        store.check_playlist(body)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    return _render_screen(tv_id, body, at)


@app.get("/api/v1/daytypes", dependencies=[Depends(caller)])
def daytypes(days: int = 14, at: datetime | None = None):
    """Each child's day type and the TV's for the coming days (#11, WF07), with each calendar's state. Read
    through calendars.load, so the request never waits for a calendar: it gets the data there is."""
    if not 1 <= days <= 62:
        raise HTTPException(status_code=422, detail="days must be 1 to 62")
    try:
        now = playlist.local(at) if at else datetime.now(playlist.TZ)
        types = calendars.load()  # the real clock decides a read, never `at`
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
                           "source": "calendar" if covered else "rules"})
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


def _plan_name(name: str) -> str:
    try:
        return store.check_plan_name(name)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@app.get("/api/v1/plans/{name}", dependencies=[Depends(require_role("admin", "family"))])
def get_plan(name: str) -> JSONResponse:
    """A stored plan as the playlist file reads it: slots, screens, the playlist."""
    _plan_name(name)
    try:
        found = store.get_plan(name)
    except (sqlite3.Error, ValueError):
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    if found is None:
        raise HTTPException(status_code=404, detail="no such plan")
    return JSONResponse(found, headers=NO_STORE)


@app.put("/api/v1/plans/{name}", dependencies=[Depends(require_role("admin"))])
def put_plan(name: str, body: dict) -> JSONResponse:
    """Create or replace a plan. The body is checked as a stored plan is (every slot of every day type resolves to
    a screen; a page is under design/): 422 with the reason, and nothing is stored. A display that uses the plan
    shows the new one at its next check."""
    _plan_name(name)
    try:
        store.put_plan(name, body)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None
    return JSONResponse(body, headers=NO_STORE)


class DaytypeRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendars: list[dict] | None = None
    rules: list[dict] | None = None


def _daytype_rules() -> dict:
    """The house's calendars and rules as they apply (the defaults for a key not saved), and whether a row is saved."""
    saved = store.house_rules()
    sources, rules = calendars.check_config(saved)
    return {"calendars": list(sources), "rules": list(rules), "saved": bool(saved)}


def _selection(call, *args):
    try:
        return call(*args)
    except artrules.RulesError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except (sqlite3.Error, ValueError, OverflowError):
        raise HTTPException(status_code=503, detail="The art selection could not be read or written") from None


def _art_settings(call, *args):
    try:
        return call(*args)
    except artsettings.SettingsError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except artsettings.NoDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except (artsettings.Damaged, sqlite3.Error, OverflowError):
        raise HTTPException(status_code=503, detail="The art settings could not be read or written") from None


@app.get("/api/v1/art-settings", dependencies=[Depends(require_role("admin", "family"))])
def get_art_settings() -> JSONResponse:
    """How a picture hangs on the TV, the house's (#23): `{settings: {wall, frame, frame_colour, shadow_box, art_full,
    label}, own: false}`, the defaults while none are saved."""
    return JSONResponse(_art_settings(artsettings.get), headers=NO_STORE)


@app.put("/api/v1/art-settings", dependencies=[Depends(require_role("admin"))])
def put_art_settings(body: dict = Body()) -> JSONResponse:
    """Change the house's settings: the fields sent are laid over what holds (`label` switches one kind at a time) and
    the whole object is kept. 422 for an unknown field or a value that is not allowed (`wall` is `slot`, `white`,
    `warm-grey`, `plaster`, `brick` or `wood-panel`; `frame` is `solid`, `wood`, `carved-walnut`, `carved-black` or `carved-gilt`)."""
    return JSONResponse(_art_settings(artsettings.put, body), headers=NO_STORE)


@app.get("/api/v1/displays/{display}/art-settings", dependencies=[Depends(require_role("admin", "family"))])
def get_display_art_settings(display: int = PathParam(ge=1, le=2**31)) -> JSONResponse:
    """A display's own settings when it has them (`own: true`), else the house's. 404 for a display that is not there."""
    return JSONResponse(_art_settings(artsettings.get, display), headers=NO_STORE)


@app.put("/api/v1/displays/{display}/art-settings", dependencies=[Depends(require_role("admin"))])
def put_display_art_settings(display: int = PathParam(ge=1, le=2**31), body: dict | None = Body()) -> JSONResponse:
    """Give a display its own settings (fields laid over what holds for it now, the whole object kept), or `null` to
    use the house's again. 404 for a display that is not there; 422 as for the house's."""
    if body is None:
        return JSONResponse(_art_settings(artsettings.share, display), headers=NO_STORE)
    return JSONResponse(_art_settings(artsettings.put, body, display), headers=NO_STORE)


class SelectionRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: list | None = None
    never: list | None = None
    shared: StrictBool = False


@app.get("/api/v1/selection/rules", dependencies=[Depends(require_role("admin", "family"))])
def get_selection_rules(display: int | None = Query(default=None, ge=1, le=2**31)) -> JSONResponse:
    """The art selection's rules, in the order that holds (the first that matches picks), and the exceptions that never
    show (#22): `{rules, never, own}`. A rule is `{id, name, on, order, when: {from, to, day_type, slot, season}, words,
    never}` (words and never are tags); an exception has `never` and no `words`. With `?display=` a display's own when it
    has them (`own: true`), else the house's. 404 for a display that is not there."""
    return JSONResponse(_selection(artrules.get, display), headers=NO_STORE)


@app.put("/api/v1/selection/rules", dependencies=[Depends(require_role("admin"))])
def put_selection_rules(body: SelectionRules, display: int | None = Query(default=None, ge=1, le=2**31)) -> JSONResponse:
    """Replace the rules and exceptions (`rules` and `never`, both lists; the list's order is the order that holds).
    With `?display=` they are that display's own; `{"shared": true}` with `?display=` gives it the house's again.
    Missing `id`s are made. 422 for an unknown tag in `words` or `never`, a bad date, day type or season, a slot without
    its day type, a rule with nothing to show or hide, or a list over 200; 404 for a display that is not there."""
    if body.shared:
        if display is None or body.rules is not None or body.never is not None:
            raise HTTPException(status_code=422, detail="shared goes with ?display= and nothing else")
        return JSONResponse(_selection(artrules.share, display), headers=NO_STORE)
    if body.rules is None or body.never is None:
        raise HTTPException(status_code=422, detail="rules and never are both required (lists, empty when there are none)")
    return JSONResponse(_selection(artrules.put, body.rules, body.never, display), headers=NO_STORE)


@app.get("/api/v1/selection/matches", dependencies=[Depends(require_role("admin", "family"))])
def get_selection_matches(words: list[str] = Query(default=[], max_length=200), never: list[str] = Query(default=[], max_length=200),
                          display: int | None = Query(default=None, ge=1, le=2**31)) -> JSONResponse:
    """How many pictures a rule with these tags would pick from (#291, the edit panel's "N pictures match"): `{pictures}`.
    `words` are the tags to show (main tags; none: every picture counts), `never` the tags or card ids that are held back
    (main and other tags). Pictures that are not retired, are Family friendly and fit the whole screen count; it is the
    count `GET /selection/check` makes for a rule, without its dates. With `?display=` only the kinds that display may show count (#415). Nothing is stored."""
    try:
        rows = store.vault_cards()
    except (sqlite3.Error, OSError) as error:
        log.warning("selection matches: the vault could not be read: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The pictures could not be read") from None
    wanted = list(words) or sorted({word for row in rows.values() for word in (row["card"].get("words") if isinstance(row["card"].get("words"), list) else []) if isinstance(word, str)})
    try:
        if display is not None and not any(tv["id"] == display and not tv.get("retired_at") for tv in store.tvs()):
            raise HTTPException(status_code=404, detail="no such display")
        kinds = store.display_kinds(display)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    return JSONResponse({"pictures": len(vault.fitting_cards(wanted, "f", rows, list(never), kinds=kinds))}, headers=NO_STORE)


@app.get("/api/v1/selection/check", dependencies=[Depends(require_role("admin", "family"))])
def get_selection_check(days: int = Query(default=7, ge=1, le=14), display: int | None = Query(default=None, ge=1, le=2**31),
                        start: date_type | None = None) -> JSONResponse:
    """What the art selection picks for the coming `days` (1 to 14, default 7) from `start` (default today in Europe/Vienna)
    for a display's plan (the first display's, or `?display=`'s): `{days: [{date, slot, day_type, rule, word, later,
    pictures, pinned, none_left}], sample}` (#22). The slot is the art slot that is on longest that day (a screen with a template);
    `rule` is `{id, name}` of the first rule that matches, null when the screen's own `word` holds; `later` names the
    rules that also match but come after; `pictures` counts the pictures that fit; `pinned` is a pinned card id; `none_left` is null,
    or `{reason, words}` with `reason` one of `no_picture`, `not_family_friendly`, `not_a_poster`, `never_show`, `kind_limit` (the display's kinds leave nothing, #415). A day with no art slot has `slot` null. Reads
    the calendars as the preview does; writes nothing. 404 for a display that is not there."""
    first = start or datetime.now(playlist.TZ).date()
    if not datetime.now(playlist.TZ).date() - timedelta(days=366) <= first <= datetime.now(playlist.TZ).date() + timedelta(days=366):
        raise HTTPException(status_code=422, detail="start runs from a year ago to a year ahead")
    try:
        shown = display
        if display is None:  # the plan of the first display, with that display's own rules
            live = store.tvs()
            shown = live[0]["id"] if live else None
        stored = store.preview_playlist() if display is None else store.display_playlist(display)
        found = artselect.check(stored or SAMPLE, shown, first, days, calendars.load())
    except store.NoSuchDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except artrules.RulesError as error:
        raise HTTPException(status_code=error.status, detail=str(error)) from None
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        raise HTTPException(status_code=503, detail="The art selection could not be read") from None
    return JSONResponse({"days": found, "sample": not stored}, headers=NO_STORE)


@app.get("/api/v1/pins", dependencies=[Depends(require_role("admin", "family"))])
def get_pins() -> JSONResponse:
    """The pins (#22), by date: `{pins: [{id, card_id, from, to, slot}]}`. A pin puts a picture in front of every rule for
    a day, a range (both ends included) or one slot (`slot` null: all day)."""
    return JSONResponse({"pins": _selection(artrules.pins)}, headers=NO_STORE)


@app.post("/api/v1/pins", status_code=201, dependencies=[Depends(require_role("admin"))])
def post_pin(body: dict = Body()) -> JSONResponse:
    """Pin a picture: `{card_id, from, to?, slot?}` (`from` and `to` are dates; `to` defaults to `from`). 422 for a card
    that is not in the vault or is retired, a bad date, or more than 200 pins. Returns the pin with its `id`."""
    return JSONResponse(_selection(artrules.add_pin, body), status_code=201, headers=NO_STORE)


@app.delete("/api/v1/pins/{pin_id}", dependencies=[Depends(require_role("admin"))])
def delete_pin(pin_id: str) -> JSONResponse:
    """Remove a pin. 404 when there is none with that id."""
    _selection(artrules.remove_pin, pin_id)
    return JSONResponse({"deleted": pin_id}, headers=NO_STORE)


@app.get("/api/v1/daytypes/rules", dependencies=[Depends(require_role("admin", "family"))])
def get_daytype_rules() -> JSONResponse:
    """The house's calendars and day-type rules (#11), with the defaults filled in; `saved` says whether any are stored."""
    try:
        return JSONResponse(_daytype_rules(), headers=NO_STORE)
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be read") from None
    except ValueError:
        raise HTTPException(status_code=503, detail="The saved day-type rules cannot be read") from None


class CalendarTest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a link in the body is a 422: the client never sends an address
    name: str


@app.post("/api/v1/calendars/test", dependencies=[Depends(require_role("admin"))])
def test_calendar(body: CalendarTest) -> JSONResponse:
    """Read one calendar of the house now (#11) and say how many entries it holds and their date range:
    `{at, ok, entries, from, to, error}`. Writes nothing. A failed read is 200 with `ok: false` and an error kind;
    404 for a name the house has not."""
    try:
        return JSONResponse(calendars.test(body.name), headers=NO_STORE)
    except KeyError:
        raise HTTPException(status_code=404, detail="No such calendar") from None
    except calendars.TestBusy:
        raise HTTPException(status_code=429, detail="A test read is already running. Try again in a moment.") from None
    except (sqlite3.Error, ValueError):
        raise HTTPException(status_code=503, detail="The calendars cannot be read") from None


@app.put("/api/v1/daytypes/rules", dependencies=[Depends(require_role("admin"))])
def put_daytype_rules(body: DaytypeRules) -> JSONResponse:
    """Replace the house's calendars and rules. A calendar names where it is read, never a URL: a Home Assistant
    entity, or the name of an environment variable (WANDBILD_CAL_*) that holds the address. 422 for anything
    the calendars plug-in cannot read, a raw URL included. A key left out stays as stored (the defaults when
    none are); the rules must name only calendars that exist after the change."""
    given = body.model_dump(exclude_none=True)
    try:
        if empty := [key for key, value in given.items() if value == []]:  # an empty list would read as the defaults
            raise ValueError(f"{empty[0]}: at least one entry, or leave the key out for the defaults")
        store.put_house_rules({**store.house_rules(), **given})  # a key left out stays as stored
        return JSONResponse(_daytype_rules(), headers=NO_STORE)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="The store could not be written") from None


def _preview_slots(body: dict, at: datetime, hours: int, on: date_type | None, windows: list, held) -> list[dict]:
    """The preview's entries: the slots from `at` for `hours`, or the slots of the date `on`, each with `why` and
    `gate`. In a date's list `now` marks the slot that is on at the real time."""
    lookup = calendars.load()
    if on is None:
        return playlist.timeline(body, at, hours, lookup, explain=True, windows=windows, hold=held)
    entries = playlist.day(body, on, lookup, windows, held)
    now = datetime.now(playlist.TZ)
    for entry in entries:
        entry["now"] = datetime.fromisoformat(entry["start"]) <= now < datetime.fromisoformat(entry["end"])
    return entries


def _empty(entry: dict, asked: dict | None = None, kinds: list[str] | None = None) -> dict | None:
    """`{rule, reason}` when the art of a template screen has no picture left in the vault (#201), else null: the art
    word is the rule, the reason the first condition no card meets (`vault.explain`). Only the art is asked, not the
    pictures of the data blocks; a screen of ours that is not a template, Art Mode and Off have none."""
    if entry.get("kind") != "screen" or not entry.get("template") or not entry.get("word"):
        return None
    if asked is not None and entry["word"] in asked:  # one look at the vault per word and request
        return asked[entry["word"]]
    try:
        found = vault.explain(entry["word"], "f", kinds=kinds)
        if asked is not None:
            asked[entry["word"]] = found
        return found
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as error:
        log.warning("preview: the vault could not say why %r has no picture: %s", entry.get("word"), type(error).__name__)
        return None


@app.get("/api/v1/preview", dependencies=[Depends(caller)])
def preview(hours: int = 12, at: datetime | None = None, display: int | None = None,
            date: date_type | None = None):
    """The coming slots with their screens, from the stored playlist (the first TV's, or the live display `display`'s),
    or the sample while none is stored; the day types come from the calendars, which this may read again from Home
    Assistant when they are older than 6 hours. With `date` (YYYY-MM-DD, from yesterday to 62 days ahead) the slots
    that start on that day instead; `date` and `at` together are 422. Each entry carries `why` and `gate` (#15)."""
    if hours not in playlist.HOURS:
        raise HTTPException(status_code=422, detail=f"hours must be one of {playlist.HOURS}")
    if date is not None and at is not None:
        raise HTTPException(status_code=422, detail="give date or at, not both")
    today = datetime.now(playlist.TZ).date()
    if date is not None and not today - timedelta(days=1) <= date <= today + timedelta(days=62):
        raise HTTPException(status_code=422, detail="date runs from yesterday to 62 days ahead")
    try:
        at = playlist.local(at) if at else datetime.now(playlist.TZ)
        body, timeline = SAMPLE, None
        try:
            windows, held = store.display_gate_inputs(display)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("preview: the quiet hours could not be read, no gate shown: %s: %s", type(error).__name__, error)
            windows, held = [], None  # the gate is a note on the preview: a store that cannot say shows none
        try:
            stored = store.preview_playlist() if display is None else store.display_playlist(display)
            if stored:
                timeline = _preview_slots(stored, at, hours, date, windows, held)
                body = stored
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            log.warning("preview: reading or resolving the stored playlist failed, showing the sample: %s: %s",
                        type(error).__name__, error)
        if timeline is None:
            timeline = _preview_slots(SAMPLE, at, hours, date, windows, held)
        asked: dict = {}
        try:
            allowed = store.display_kinds(display)  # the display's own kinds (#415); none for the first display's plan
        except sqlite3.Error:
            allowed = None
        for entry in timeline:
            entry["empty"] = _empty(entry, asked, allowed)
            entry.pop("html", None)  # the renderer's page, not part of the preview (docs/contract.md)
            for key in ("template", "blocks", "word"):  # and the template, cell blocks and art word of one (#14)
                entry.pop(key, None)
    except store.NoSuchDisplay:
        raise HTTPException(status_code=404, detail="no such display") from None
    except OverflowError:  # a time at the very edge of the calendar
        raise HTTPException(status_code=422, detail="at is out of range") from None
    answer = {
        "at": at.isoformat(),
        "hours": hours,
        "sample": body is SAMPLE,
        "timeline": timeline,
    }
    if date is not None:
        answer["date"] = date.isoformat()
        answer["hours"] = None  # a date shows its whole day, not a window of hours
    return answer


app.mount("/design", StaticFiles(directory=ROOT / "design"), name="design")
app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="web")
