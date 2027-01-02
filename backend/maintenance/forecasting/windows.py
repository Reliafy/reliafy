"""The forecast's window and the small shared pieces: its limits and words, the horizon and
where a window starts, the positions under the one opened, and how numbers, money and days are
written."""

from __future__ import annotations

from datetime import date, timedelta

from dateutil.relativedelta import relativedelta
import numpy as np

from backend.maintenance import service as svc
from backend.maintenance.service import Invalid, Maintenance


PERIODS = ("day", "week", "month", "quarter", "year")
MAX_MONTHS = 120
CONTINUOUS_NOTE = svc.CONTINUOUS_TEXT
# Said on a failures figure that rests on running all the time (#1010: 1.94 read as the answer).
ASSUMES_24H = "assuming it runs 24 h a day: no duty or hours counter set"
MAX_ROWS = 400  # periods in one read (a year by day; ten years by week is too many)
MAX_POSITIONS = 1000  # positions under the one opened, forecast in one read (a fleet of 32 units, 16 doors each: 545)
MAX_TASKS = 2000
RANGE_LEVEL = 0.90
RANGE_WORDS = "90% range: the 5th to 95th percentile of outcomes"
SAMPLES = 20_000  # draws for the range of a sum over positions (independent positions)
_MONTHS_OF = {"month": 1, "quarter": 3, "year": 12}
_LIB_UNITS = {"hours": "hours", "days": "days", "weeks": "weeks", "years": "years"}


def horizon(today: str, period: str, periods: int) -> tuple[date, date]:
    """From today for ``periods`` periods: the last date included. A window begun mid-period is
    exactly that long (12 months from 2 Dec 2026 ends on 1 Dec 2027, 365 days), so its first and
    last rows are part periods; begun on a period's first day, every row is whole."""
    start = date.fromisoformat(today)
    if period == "day":
        return start, start + timedelta(days=periods - 1)
    if period == "week":
        return start, start + timedelta(days=7 * periods - 1)
    return start, start + relativedelta(months=_MONTHS_OF[period] * periods) - timedelta(days=1)


def _check(period, periods) -> tuple[str, int]:
    period = (period or "month").strip().lower()
    if period not in PERIODS:
        raise Invalid(f"The period is one of {', '.join(PERIODS)}.")
    try:
        periods = int(periods if periods not in (None, "") else 12)
    except (TypeError, ValueError):
        raise Invalid("periods must be a whole number.") from None
    days = {"day": 1, "week": 7}.get(period)
    too_far = periods * days > MAX_MONTHS * 366 // 12 if days else periods * _MONTHS_OF[period] > MAX_MONTHS
    if not 1 <= periods or too_far or periods > MAX_ROWS:
        raise Invalid("Forecast 1 period or more, at most 10 years ahead.")
    return period, periods


def window_start(today: str, start) -> date:
    """A window's first day (``start``, an ISO date; default today): today or later, at most 10
    years on. The window runs from 00:00 that day in the site's time."""
    first = date.fromisoformat(today)
    if start in (None, ""):
        return first
    try:
        day = date.fromisoformat(str(start)[:10])
    except ValueError:
        raise Invalid("start is a date, such as 2026-12-07.") from None
    if day < first:
        raise Invalid(f"A forecast window starts today or later: from {_short(first)} on.")
    if day > first + relativedelta(months=MAX_MONTHS):
        raise Invalid("A forecast window starts at most 10 years ahead.")
    return day


def _until(start: date, end) -> date:
    """A horizon's last day, given (``end``, an ISO date): from today, at most 10 years on."""
    try:
        last = date.fromisoformat(str(end)[:10])
    except ValueError:
        raise Invalid("end is a date, such as 2027-11-30.") from None
    if last < start:
        raise Invalid(f"The horizon ends before it starts: end on {_short(start)} or later.")
    if last > start + relativedelta(months=MAX_MONTHS):
        raise Invalid("Forecast at most 10 years ahead.")
    return last


def _subtree(m: Maintenance, position_id: str, within: set | None = None) -> list[tuple[dict, int]]:
    """The position and the live positions inside it, depth first, with their depth.
    ``within`` (Maintenance.forecast_within: the asset opened): only those positions, so
    nothing of another asset is counted (a row above a place's own keeps what's in the place)."""
    out, stack, seen = [], [(m._get(position_id, "Position"), 0)], set()
    while stack and len(out) < MAX_POSITIONS:
        node, depth = stack.pop()
        if node["id"] in seen:
            continue
        seen.add(node["id"])
        if within is None or node["id"] in within:
            out.append((node, depth))
        kids = [c for c in m.s.inn(m.org, node["id"], "PART_OF") if c["label"] == "Position" and not c.get("retired")]
        stack.extend((c, depth + 1) for c in sorted(kids, key=lambda c: c.get("name", "").lower(), reverse=True))
    return out


def cut_short() -> str:
    """Said beside a forecast that stopped at MAX_POSITIONS, never left silent."""
    return (f"Only the first {MAX_POSITIONS:,} positions here are counted. Open a part of it to forecast what's in "
            "that part")


def _num(v, digits: int = 4):
    """A number to 4 significant figures (no 15-digit floats on screen)."""
    if v is None:
        return None
    v = float(v)
    if not np.isfinite(v):
        return None
    return float(f"{v:.{digits}g}")


def _money(v):
    return None if v is None else round(float(v), 2)


def _short(day) -> str:
    d = day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
    return f"{d.day} {d.strftime('%b')} {d.year}"
