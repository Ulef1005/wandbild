"""What the outside tagging calls cost, and the monthly cap (#18 slice 1). Amounts are EUR. The job (slice 2) reads
`spend` before every call and pauses at the cap; the cap is a plain setting the Settings screen changes."""
from __future__ import annotations

import math
import re
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import config_store, playlist, store

CAP_KEY = config_store.AI_CAP
DEFAULT_CAP = 5.0
MAX_CAP = 10000.0
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def month_of(when: datetime) -> str:
    """The month a call belongs to, as `YYYY-MM`, in the house's time (Europe/Vienna), whatever offset `when` has."""
    if when.tzinfo is None:
        raise ValueError("time without offset")
    return when.astimezone(playlist.TZ).strftime("%Y-%m")


def cap(path: Path | None = None) -> float:
    """The monthly cap: the setting, else 5. A saved value that is no longer a number in range reads as the default."""
    with closing(store.connect(path)) as connection:  # an unreadable store raises: the cap never fails open
        row = connection.execute("SELECT value FROM settings WHERE key = ?", (CAP_KEY,)).fetchone()
    try:
        value = float(row[0] if row else "")
    except ValueError:
        return DEFAULT_CAP
    return value if 0 <= value <= MAX_CAP else DEFAULT_CAP  # also refuses nan and inf


def spend(month: str, path: Path | None = None) -> float:
    """The sum of the month's usage rows, 0 when there are none."""
    if not isinstance(month, str) or not MONTH.fullmatch(month):
        raise ValueError("month is YYYY-MM")
    with closing(store.connect(path)) as connection:
        found = connection.execute("SELECT COALESCE(SUM(cost), 0) FROM ai_usage WHERE substr(at, 1, 7) = ?", (month,)).fetchone()[0]
    return round(found, 6)


def spent_this_month(path: Path | None = None, now: datetime | None = None) -> dict:
    """`{month, eur, pictures}` for the current month in house time: the sum of its usage rows and how many calls made it (#283)."""
    month = month_of(now or datetime.now(timezone.utc))
    with closing(store.connect(path)) as connection:
        found = connection.execute("SELECT COALESCE(SUM(cost), 0), COUNT(*) FROM ai_usage WHERE substr(at, 1, 7) = ?", (month,)).fetchone()
    return {"month": month, "eur": round(found[0], 6), "pictures": found[1]}


def record(at: datetime, tokens_in: int, tokens_out: int, cost: float, import_id: int | None = None, path: Path | None = None) -> None:
    """One call's usage row; `at` carries its UTC offset, as every stored time does."""
    if at.tzinfo is None:
        raise ValueError("time without offset")
    if not all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in (tokens_in, tokens_out)):
        raise ValueError("tokens are whole numbers from 0")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(cost) or cost < 0:
        raise ValueError("cost is an amount in EUR from 0")
    with closing(store.connect(path)) as connection, connection:  # stored in house time, so a month is the month of its text
        connection.execute("INSERT INTO ai_usage(at, import_id, tokens_in, tokens_out, cost) VALUES (?, ?, ?, ?, ?)",
                           (at.astimezone(playlist.TZ).isoformat(), import_id, tokens_in, tokens_out, cost))


FLOOR = 0.02  # EUR: the estimate of one call while no call has been recorded
WINDOW = 20


def per_picture(path: Path | None = None) -> dict:
    """What tagging one picture costs, for the AI connection's status (#284): `{eur, basis, calls}`. `average` is the mean of
    the last 20 recorded calls; `estimate` is the 0.02 floor before any call; `on-device` costs nothing."""
    with closing(store.connect(path)) as connection:
        calls = connection.execute("SELECT COUNT(*) FROM (SELECT 1 FROM ai_usage ORDER BY id DESC LIMIT ?)", (WINDOW,)).fetchone()[0]
    return {"eur": estimate(path), "basis": "average" if calls else "estimate", "calls": calls}


def estimate(path: Path | None = None) -> float:
    """What the next call is expected to cost: the average of the last 20 recorded calls, else 0.02. The job pauses when
    the month's spend plus this passes the cap; the real cost is recorded after the call, so one call may overshoot
    by the estimation error."""
    with closing(store.connect(path)) as connection:
        rows = connection.execute("SELECT cost FROM ai_usage ORDER BY id DESC LIMIT ?", (WINDOW,)).fetchall()
    return round(sum(row[0] for row in rows) / len(rows), 6) if rows else FLOOR
