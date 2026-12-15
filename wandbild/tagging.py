"""Tagging for the art import (#18 slice 2): one outside call per picture, with the provider saved in Settings (#7).

**What leaves the house** (provider anthropic or openrouter): one copy of the picture, at most 1024 px on the long side,
re-encoded as JPEG on a fresh image (no EXIF, GPS or profile), with the fixed prompt and the word list. Never sent: the
file name, the card id, a person's name or another card. A private card is sent like the others (Ulf, 14.12.). The
on-device provider is a server in the house: the same request, nothing leaves. The key is read by name, put in one
header and never logged or stored anywhere else.

What comes back is text from a stranger: `sanitize` keeps only what a card may hold (known words, a kind from the
list, bounded text, numbers in range), whatever the text says. `propose` returns the card fields and the call's usage;
the cost is the provider's own when it reports one, else tokens times the prices in Settings.
"""
from __future__ import annotations

import base64
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import ai, config_store, connections, store, upload, vault
from .plugins import http

log = logging.getLogger(__name__)

SIDE = 1024
QUALITY = 85
TIMEOUT = 90
CHILD_TIMEOUT = 30.0
ANSWER_LIMIT = 1_000_000
MAX_WORDS = 8
FAMILY = ("ok", "ask", "no")

PROMPT = """You describe one picture for a family's wall display. Answer with one JSON object and nothing else.
Fields: "words": 1 to 8 tags from the list below that fit the picture (most important first); "also": up to 8 more
tags from the list; "kind": one of poster, artwork, drawing, photo; "title": a short title; "artist": the artist, or
"" when unknown; "year": the year, or null; "utility": true only when the picture is a calendar, map, chart or other
useful sheet, not art; "family": "ok" only when you are sure it suits children of every age, "no" when it clearly does
not, else "ask"; "focus": [x, y], each 0 to 1, the main subject's centre; "framing": {"mode": "fit" or "fill",
"zoom": 1.0 to 1.5, "mat": 0 to 0.10 of the screen height}. Use only tags from this list, spelled exactly:
"""

RETAG_PROMPT = """You look at one picture in a family's art collection. Answer with one JSON object and nothing else.
Fields: "words": every tag from the list below that clearly fits the picture (most important first), or an empty list
when none fits; "also": up to 8 more tags from the list that fit less. Use only tags from this list, spelled exactly:
"""


class KeyRefused(Exception):
    """The provider refused the key (401 or 403): the import pauses until the value is replaced."""


class Transient(Exception):
    """No answer now (offline, rate limit, a server error): the import pauses and can be resumed."""


class CapReached(Exception):
    """The month's spend plus the estimate of one call passes the cap: the import pauses before the call."""


class Unpriced(Exception):
    """The provider reports no cost and no price is set: the job does not start."""


class BadAnswer(Exception):
    """The provider answered, but not with something a card can be made from; the picture is marked failed."""


def config(path: Path | None = None) -> dict:
    """What the call needs, read once: provider, model, address, key (None for on-device) and the two prices."""
    provider, model = config_store.get(connections.AI_PROVIDER, path), config_store.get(connections.AI_MODEL, path)
    base = config_store.get(connections.AI_BASE_URL, path) or connections.PROVIDERS.get(provider or "")
    if not provider or not model or not base:
        raise Unpriced("the AI connection is not set")
    key = None
    if provider != "on-device":
        config_store.state(connections.AI_KEY, path)  # an unreadable store raises here, before anything is sent
        key = config_store.get(connections.AI_KEY, path)
        if not key:
            raise KeyRefused("no key is saved")
    def price(name):
        try:
            found = float(config_store.get(name, path))
        except (TypeError, ValueError):
            return None
        return found if math.isfinite(found) and 0 <= found <= 100000 else None
    return {"provider": provider, "model": model, "base": base.rstrip("/"), "key": key,
            "price_in": price(config_store.AI_PRICE_IN), "price_out": price(config_store.AI_PRICE_OUT)}


def priced(cfg: dict) -> bool:
    """Whether a call's cost will be known: on-device costs nothing, openrouter reports it, the others need prices."""
    return cfg["provider"] in ("on-device", "openrouter") or (cfg["price_in"] is not None and cfg["price_out"] is not None)


def copy_for_provider(data: bytes, side: int = SIDE, quality: int = QUALITY, timeout: float = CHILD_TIMEOUT) -> bytes:
    """The one copy that leaves the house: at most 1024 px, JPEG, on a fresh image. Made in the upload child. The same
    copy at a larger size is how a HEIC becomes the JPEG the app keeps (`imports.add_picture`)."""
    try:
        folder = Path(tempfile.mkdtemp(prefix="wandbild-tag-"))
    except OSError:
        raise BadAnswer("the picture cannot be read") from None
    out = folder / "copy.jpg"
    try:
        child = subprocess.Popen([sys.executable, "-m", "wandbild.upload", str(out), str(side), str(quality), "thumb"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 start_new_session=True, cwd=Path(__file__).resolve().parent.parent)
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise BadAnswer("the picture cannot be read") from None
    finished = False
    try:
        try:
            child.communicate(data, timeout=timeout)
            finished = True
        except (subprocess.TimeoutExpired, OSError):
            raise BadAnswer("the picture takes too long to read") from None
        finally:
            if not finished:
                upload._kill(child)
        if child.returncode != 0 or not out.is_file():
            raise BadAnswer("the picture cannot be read")
        try:
            return out.read_bytes()
        except OSError:
            raise BadAnswer("the picture cannot be read") from None
    finally:
        out.unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            pass


def known_words(path: Path | None = None) -> list[str]:
    return sorted({name for tags in store.tag_groups(path).values() for name in tags.split()})


def build(cfg: dict, image: bytes, words: list[str], retag: bool = False) -> tuple[str, dict, bytes]:
    """The request: address, headers and body. Only the copy, the fixed prompt and the word list go in."""
    text = (RETAG_PROMPT if retag else PROMPT) + " ".join(words)
    encoded = base64.b64encode(image).decode("ascii")
    if cfg["provider"] == "anthropic":
        body = {"model": cfg["model"], "max_tokens": 700, "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": encoded}},
            {"type": "text", "text": text}]}]}
        return (f"{cfg['base']}/v1/messages", {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01",
                                               "Content-Type": "application/json"}, json.dumps(body).encode())
    body = {"model": cfg["model"], "max_tokens": 700, "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
        {"type": "text", "text": text}]}]}
    headers = {"Content-Type": "application/json"}
    if cfg["key"]:
        headers["Authorization"] = f"Bearer {cfg['key']}"
    if cfg["provider"] == "openrouter":
        body["usage"] = {"include": True}  # OpenRouter then reports what the call cost
    return f"{cfg['base']}/v1/chat/completions", headers, json.dumps(body).encode()


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10 ** 9 else 0


def parse(cfg: dict, answer: bytes) -> tuple[str, int, int, float | None]:
    """The reply's text, tokens in and out, and the cost when the provider reports it."""
    try:
        found = json.loads(answer)
        if cfg["provider"] == "anthropic":
            text = "".join(part.get("text", "") for part in found["content"] if isinstance(part, dict) and part.get("type") == "text")
            usage = found.get("usage") or {}
            return text, _count(usage.get("input_tokens")), _count(usage.get("output_tokens")), None
        text = found["choices"][0]["message"]["content"]
        usage = found.get("usage") or {}
        cost = usage.get("cost")
        cost = float(cost) if isinstance(cost, (int, float)) and not isinstance(cost, bool) and 0 <= cost <= 1000 else None
        return (text if isinstance(text, str) else ""), _count(usage.get("prompt_tokens")), _count(usage.get("completion_tokens")), cost
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise BadAnswer("the provider's answer could not be read") from None


def cost_of(cfg: dict, tokens_in: int, tokens_out: int, reported: float | None) -> float:
    if cfg["provider"] == "on-device":
        return 0.0
    if reported is not None:
        return reported
    if cfg["price_in"] is None or cfg["price_out"] is None:
        if cfg["provider"] == "openrouter":  # it started unpriced because it reports its cost; this answer did not:
            return ai.estimate()             # the call is counted at the estimate, never free and never repeated unrecorded
        raise Unpriced("the provider reports no cost and no price is set")
    return (tokens_in * cfg["price_in"] + tokens_out * cfg["price_out"]) / 1_000_000


def _text(value, longest: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())[:longest]
    return value if value and value.isprintable() else None


def _number(value, low: float, high: float, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    try:
        value = float(value)
    except OverflowError:  # a whole number too big for a float
        return default
    return min(max(value, low), high) if math.isfinite(value) else default


def sanitize(text: str, known: set[str], retag: bool = False) -> dict:
    """The card fields the reply may set. Anything else in the reply is ignored; nothing here can fail a card.
    With `retag` only `words` and `also` are read, and an empty answer is a valid answer ("none of them fits")."""
    start, end = text.find("{"), text.rfind("}")
    try:
        raw = json.loads(text[start:end + 1]) if 0 <= start < end else None
    except ValueError:
        raw = None
    if not isinstance(raw, dict):
        raise BadAnswer("the provider's answer is not a description")
    def tags(value, limit=MAX_WORDS):
        out = []
        for word in value if isinstance(value, list) else []:
            if isinstance(word, str) and word in known and word not in out:
                out.append(word)
        return out[:limit]
    if retag:  # every tag that fits counts, however many; a wrong type is a bad answer, "none fits" is an empty list
        for field in ("words", "also"):
            if field in raw and not isinstance(raw[field], list):
                raise BadAnswer(f"{field} in the provider's answer is not a list")
        words = tags(raw.get("words"), len(known))
        return {"words": words, "also": [word for word in tags(raw.get("also")) if word not in words]}
    words = tags(raw.get("words"))
    if not words:
        raise BadAnswer("no usable tag in the provider's answer")
    proposal = {"words": words, "also": [word for word in tags(raw.get("also")) if word not in words]}
    if raw.get("kind") in vault.KINDS:
        proposal["kind"] = raw["kind"]
    for name, longest in (("title", 120), ("artist", 120)):
        value = _text(raw.get(name), longest)
        if value:
            proposal[name] = value
    year = raw.get("year")
    if isinstance(year, int) and not isinstance(year, bool) and 1 <= year <= 2100:
        proposal["year"] = str(year)
    if isinstance(raw.get("utility"), bool):
        proposal["utility"] = raw["utility"]
    family = raw.get("family")
    proposal["family"] = family if family in FAMILY else "ask"
    focus = raw.get("focus")
    if isinstance(focus, list) and len(focus) == 2:
        proposal["focus"] = [_number(focus[0], 0, 1, 0.5), _number(focus[1], 0, 1, 0.5)]
    framing = raw.get("framing")
    if isinstance(framing, dict):
        proposal["framing_proposal"] = {"mode": framing.get("mode") if framing.get("mode") in vault.FRAMING_MODES else "fit",
                                        "zoom": _number(framing.get("zoom"), 1.0, 1.5, 1.0),
                                        "mat": _number(framing.get("mat"), 0.0, 0.10, 0.0)}
    return proposal


def propose(data: bytes, cfg: dict, words: list[str], *, transport=None, record=None, retag: bool = False) -> dict:
    """Ask the provider about one picture and return the card fields it proposes. `record(usage)` is called with
    `{tokens_in, tokens_out, cost}` as soon as the answer is in, before it is read: a call that cost money is counted
    even when its text is useless. `transport(url, headers, body) -> bytes` replaces the network in tests. The
    failures are the classes above. With `retag` (#472) the question is only which of `words` fit: the answer holds
    `words` and `also` and may be empty."""
    image = copy_for_provider(data)
    url, headers, body = build(cfg, image, words, retag)
    try:
        if transport is not None:
            answer = transport(url, headers, body)
        else:
            answer = http.request(url, label="AI provider", timeout=TIMEOUT, method="POST", data=body, headers=headers,
                                  retries=0, keep=False, limit=ANSWER_LIMIT)
    except http.NotAllowed:
        raise KeyRefused("the provider refused the key") from None
    except (http.Offline, http.RateLimited, http.ServerError):
        raise Transient("the provider did not answer") from None
    except (http.FetchError, ValueError):
        raise BadAnswer("the provider refused the request") from None
    text, tokens_in, tokens_out, reported = parse(cfg, answer)
    usage = {"tokens_in": tokens_in, "tokens_out": tokens_out, "cost": cost_of(cfg, tokens_in, tokens_out, reported)}
    if record is not None:
        record(usage)
    return sanitize(text, set(words), retag)
