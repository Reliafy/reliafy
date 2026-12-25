"""One spelling per time unit (#265) — the single definition.

"hours", "Hours", "hrs" and "h" are one unit, but saved models, diagrams, the
samples and agents over MCP spell it every way. :func:`normalize_unit` gives
the comparable form ("hour"); :func:`canonical_unit` gives the one spelling a
known unit is stored and shown in — the app's unit pickers' ("Hours",
"Months", "Cycles", …: ColumnMapper/Units/RecurrentColumnMapper COMMON_UNITS,
RbdBuilder TIME_UNITS); anything else is kept as typed (trimmed), and a blank
unit stays blank. :func:`unit_in_text` is the form for running text ("in
hours", "per month"), so a sentence never reads "in Hours".

Models, datasets, fleets and the RBD analysis (``rbd_analysis``, ``rbds``,
``rbd_maintenance``, ``rbd_intervals``) all import from here; don't copy
these tables elsewhere.
"""

from __future__ import annotations

import re
from typing import Optional

# Spellings of the same time unit, so "Hours", "hrs" and "h" compare equal.
UNIT_ALIASES = {
    "h": "hour", "hr": "hour", "hrs": "hour", "hours": "hour",
    "s": "second", "sec": "second", "secs": "second", "seconds": "second",
    "min": "minute", "mins": "minute", "minutes": "minute",
    "d": "day", "days": "day",
    "wk": "week", "wks": "week", "weeks": "week",
    "mo": "month", "mon": "month", "mth": "month", "mths": "month", "months": "month",
    "y": "year", "yr": "year", "yrs": "year", "years": "year",
    "cycles": "cycle", "kms": "km", "kilometre": "km", "kilometres": "km",
    "kilometer": "km", "kilometers": "km", "miles": "mile", "mi": "mile",
    "operations": "operation", "ops": "operation", "rounds": "round",
}

# The one spelling a known unit is stored and shown in: the app's pickers'.
CANONICAL_UNITS = {
    "second": "Seconds", "minute": "Minutes", "hour": "Hours", "day": "Days", "week": "Weeks",
    "month": "Months", "year": "Years", "cycle": "Cycles", "km": "Kilometres", "mile": "Miles",
    "operation": "Operations", "round": "Rounds",
}

_BLANK = ("-", "unit", "units", "unspecified", "none", "n/a")


def normalize_unit(unit) -> Optional[str]:
    """A comparable form of a time unit ("hour"), or None when it is blank or
    unspecified (unknown — never treated as a mismatch)."""
    key = str(unit or "").strip().lower().rstrip(".")
    if not key or key in _BLANK:
        return None
    return UNIT_ALIASES.get(key, key)


def canonical_unit(unit) -> str:
    """A time unit in its one stored and shown spelling: a known unit as the
    app's unit picker spells it ("hours", "hrs", "h" → "Hours"; "km" →
    "Kilometres"), anything else as typed (trimmed), blank as blank."""
    text = str(unit or "").strip()
    key = normalize_unit(text)
    return CANONICAL_UNITS.get(key, text) if key else text


def unit_in_text(unit) -> str:
    """A unit for running text — notes, verdicts, summaries, warnings: a
    known unit lower-case ("median life 77 hours", "fitted in months"),
    anything else as given (a typed "kWh" or "Flights" is left alone); blank
    as blank. Labels, headers and the ``unit`` field stay canonical."""
    text = str(unit or "").strip()
    return text.lower() if normalize_unit(text) in CANONICAL_UNITS else text


_SINGULAR_WORD = re.compile(r"^(.*?)([A-Za-z]{4,})$", re.S)
_NOT_PLAIN_PLURAL = re.compile(r"(ss|us|is|ies|ses|xes|zes|ches|shes)$", re.I)


def singular_unit(unit) -> str:
    """A plural unit read for exactly one: "hours" → "hour", "flight hours"
    → "flight hour". Only the last word changes, and only a plain word of
    four or more letters ending in a single "s"; anything that might not be
    a plain plural ("kWh", "ms", "Celsius", "batteries") is left alone. The
    frontend's twin is singularUnit in frontend/src/format.js."""
    text = str(unit or "")
    m = _SINGULAR_WORD.match(text)
    if not m:
        return text
    word = m.group(2)
    if not word.lower().endswith("s") or _NOT_PLAIN_PLURAL.search(word):
        return text
    return m.group(1) + word[:-1]


def with_unit(number_text: str, unit) -> str:
    """A formatted number and its unit for a sentence: ("1", "hours") →
    "1 hour", ("2", "hours") → "2 hours"; no unit, just the number."""
    if not unit:
        return number_text
    return f"{number_text} {singular_unit(unit) if number_text == '1' else unit}"


def canonical_results_unit(results):
    """Saved results with their ``unit`` in the canonical spelling (a read
    of a model saved before #265 shows "Hours", not "hours"). Anything that
    isn't a dict, or has no unit, comes back as it is."""
    if not isinstance(results, dict) or not isinstance(results.get("unit"), str):
        return results
    unit = canonical_unit(results["unit"])
    return results if unit == results["unit"] else {**results, "unit": unit}


def clean_label_unit(unit) -> str:
    """A stress or covariate unit ("K", "V", "°C", "kN"): trimmed and capped,
    case kept (K and k are different units); blank when not given."""
    return str(unit or "").strip()[:24]


# The app's one calendar convention (strategy_calendar.CONVENTION, rcm_intervals.DAYS_IN):
# 24 hours a day, 7 days a week, 365.25 / 12 days a month, 365.25 days a year.
DAYS_PER = {"second": 1 / 86400, "minute": 1 / 1440, "hour": 1 / 24, "day": 1.0, "week": 7.0,
            "month": 365.25 / 12, "year": 365.25}
# The same convention in hours (a month is 730.5 hours, a year 8,766), for the units a task
# interval, a duty or a rate is given in. No "second": nothing here is set by the second.
HOURS_PER = {"hour": 1.0, "day": 24.0, "week": 168.0, "month": 730.5, "year": 8766.0, "minute": 1 / 60}
# Distance, in kilometres.
KM_PER = {"km": 1.0, "mile": 1.609344}
_KINDS = (DAYS_PER, KM_PER)


def unit_factor(from_unit, to_unit) -> Optional[float]:
    """How many ``to_unit`` make one ``from_unit`` (days → hours: 24) when both are known units
    of the same kind (calendar time, or distance) and differ; None when they are the same, of
    different kinds (cycles and hours), or either is blank or unknown — never a guess."""
    a, b = normalize_unit(from_unit), normalize_unit(to_unit)
    if a is None or b is None or a == b:
        return None
    for table in _KINDS:
        if a in table and b in table:
            return table[a] / table[b]
    return None


def _number_words(x: float) -> str:
    return f"{x:,.6g}" if x < 1e6 else f"{x:,.0f}"


def conversion_note(from_unit, to_unit) -> str:
    """The rule a conversion used, in words: "1 day = 24 hours", "1 month = 730.5 hours,
    at 365.25 / 12 days a month"; blank when the units don't convert."""
    c = unit_factor(from_unit, to_unit)
    if c is None:
        return ""
    big, small, n = (from_unit, to_unit, c) if c >= 1 else (to_unit, from_unit, 1 / c)
    keys = {normalize_unit(from_unit), normalize_unit(to_unit)}
    text = with_unit("1", unit_in_text(canonical_unit(big))) + " = " + \
        with_unit(_number_words(n), unit_in_text(canonical_unit(small)))
    if "month" in keys:
        text += ", at 365.25 / 12 days a month"
    elif "year" in keys:
        text += ", at 365.25 days a year"
    return text
