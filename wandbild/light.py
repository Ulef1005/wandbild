"""How bright and how warm a display's picture is: what a moment asks for, a light sensor, and what a person set.

Two numbers: `brightness` from 0 to 10, and `tone` from -5 (cool) to 5 (warm). A moment that names neither changes
nothing. When it follows one that did, the display gets back what it had before. A value that someone changed on the
display itself stays until the next moment, and is then the one to go back to.
"""
from __future__ import annotations

import math

LIMITS = {"brightness": (0, 10), "tone": (-5, 5)}
SENSOR = {"dark": 5, "low": 1, "bright": 300, "high": 8}  # lux and brightness, at both ends
TRIES = 3  # for each wish, on a display that refuses


def _finite(value) -> bool:
    try:
        return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:  # a whole number too large for the machine
        return False


def checked(value) -> dict:
    """The part of a moment's `light` that is set. Raises ValueError with a sentence for the page."""
    if not isinstance(value, dict) or set(value) - set(LIMITS):
        raise ValueError("light has a brightness and a tone")
    out = {key: item for key, item in value.items() if item is not None}
    for key, item in out.items():
        low, high = LIMITS[key]
        if isinstance(item, bool) or not isinstance(item, int) or not low <= item <= high:
            raise ValueError(f"The {key} goes from {low} to {high}.")
    return out


def checked_sensor(value) -> dict | None:
    """A display's light sensor: the card that knows its value, and what the two ends mean."""
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) - {"card", *SENSOR}:
        raise ValueError("a sensor has a card, dark, low, bright and high")
    out = SENSOR | value
    if isinstance(out.get("card"), bool) or not isinstance(out.get("card"), int):
        raise ValueError("Choose the card that shows the sensor.")
    if not all(_finite(out[key]) for key in SENSOR):
        raise ValueError("Enter a number in all four fields.")
    if not 0 <= out["dark"] < out["bright"] <= 200_000:
        raise ValueError("The bright room needs a higher number than the dark one.")
    if any(out[key] != int(out[key]) or not 0 <= out[key] <= 10 for key in ("low", "high")):
        raise ValueError("The brightness goes from 0 to 10.")
    return out | {"low": int(out["low"]), "high": int(out["high"])}


def number(result: dict | None) -> float | None:
    """The sensor's value in a card's last answer."""
    for item in ((result or {}).get("facts") or {}).values():
        try:
            found = float(item)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(found):
            return found
    return None


def from_sensor(sensor: dict, lux: float, last: int | None) -> int:
    """The brightness for this much light. An eye counts in ratios, so the scale is logarithmic. A value close to the
    last one keeps it: a cloud must not make the picture flicker."""
    low, high = math.log1p(sensor["dark"]), math.log1p(sensor["bright"])
    share = min(1.0, max(0.0, (math.log1p(max(0.0, lux)) - low) / (high - low)))
    exact = sensor["low"] + share * (sensor["high"] - sensor["low"])
    if last is not None and abs(exact - last) < 0.8 and share not in (0.0, 1.0):
        return last
    return round(exact)


def wanted(moment: dict, sensor: dict | None, result: dict | None, memory: dict) -> dict:
    """What a display should have now. A sensor decides on the brightness; while it is silent, the last one stays."""
    want = dict(moment.get("light") or {})
    if sensor:
        last, lux = (memory.get("set") or {}).get("brightness"), number(result)
        if lux is not None:
            want["brightness"] = from_sensor(sensor, lux, last)
        elif last is not None:
            want["brightness"] = last
    return want


def due(want: dict, moment: str, memory: dict) -> bool:
    """Whether there is anything to do. Only then the display is asked for its values."""
    if not want and not memory.get("set") and not memory.get("sending"):
        return False
    return memory.get("done") != [moment, want] and not (memory.get("tried") == [moment, want] and memory.get("tries", 0) >= TRIES)


def sane(reading: dict) -> dict:
    """Without values that no display can mean, so that none of them is ever sent back."""
    return {key: round(reading[key]) for key, (low, high) in LIMITS.items()
            if _finite(reading.get(key)) and low <= reading[key] <= high}


def step(want: dict, moment: str, reading: dict, memory: dict) -> tuple[dict, dict]:
    """What to send, and the new memory once all of it is sent."""
    if memory.get("sending"):  # it ended in the middle: what the display has now tells which commands arrived
        memory = _arrived(memory, [key for key, value in memory["sending"].items() if reading.get(key) == value])
    ours, before = dict(memory.get("set") or {}), dict(memory.get("before") or {})
    same = memory.get("moment") == moment
    by_hand = set(memory.get("by_hand") or ()) if same else set()
    send = {}
    for key in LIMITS:
        now = reading.get(key)
        if now is None:  # this display has no such value
            continue
        if key in ours and now != ours[key]:  # someone changed it
            del ours[key]
            before.pop(key, None)
            if same:
                by_hand.add(key)
        if key in by_hand:
            continue
        if key in want:
            before.setdefault(key, now)
            ours[key] = want[key]
            if now != want[key]:
                send[key] = want[key]
        elif key in ours:
            del ours[key]
            if (old := before.pop(key, now)) != now:
                send[key] = old
    return send, {"set": ours, "before": before, "moment": moment, "by_hand": sorted(by_hand), "done": [moment, want]}


def sending(memory: dict, send: dict, after: dict) -> dict:
    """The memory to save before the first command, so that the display's own values survive whatever happens next."""
    return {key: item for key, item in memory.items() if key not in ("done", "sending", "after")} | (
        {"sending": send, "after": {"set": after["set"], "before": after["before"]}} if send else {})


def _arrived(memory: dict, keys: list[str]) -> dict:
    out = dict(memory)
    for part in ("set", "before"):
        rest = {key: item for key, item in (memory.get(part) or {}).items() if key not in keys}
        out[part] = rest | {key: item for key, item in memory["after"][part].items() if key in keys}
    return out
