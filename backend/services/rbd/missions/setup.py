"""What the Missions tab keeps around a mission's phases: a starting age on a plain life model,
and the start, calendar and starting state of a mission with its own RBD.
"""

from __future__ import annotations

from typing import Optional

from backend.services.rbd_analysis import AnalysisError
from backend.services.rbd.missions.shape import MissionError
from backend.services.rbd.missions.schedules import PAST_KEY, clean_past

# ---- a mission on a plain life model: a length and a starting age (Derryn, 22 Nov 2026) -----------
#
# A mission flown on a life model with no covariates (a Weibull, a mixture…) is just a length: the
# chance of completing it is R(age + length) / R(age), from the age the item starts it at. The
# starting age is stored on the mission's own RBD (``graph["mission_start"]``): ``{"age": t}`` (in
# the diagram's unit), ``{"now": true}`` (the fitted item's age now, read when it's worked out), or
# absent (new). Phases are optional there: with one phase the mission is its length.

START_KEY = "mission_start"


def parse_start(raw) -> Optional[dict]:
    """A mission's starting age in its stored shape: {"age": t} (t > 0), {"now": True}, or None
    (new). Raises :class:`MissionError`."""
    if raw is None or raw == {} or raw == "new":
        return None
    if raw == "now" or (isinstance(raw, dict) and raw.get("now") is True):
        return {"now": True}
    age = raw.get("age") if isinstance(raw, dict) else raw
    if isinstance(age, bool):
        raise MissionError("The starting age must be a number of 0 or more, or “now”.")
    try:
        age = float(age)
    except (TypeError, ValueError):
        raise MissionError("The starting age must be a number of 0 or more, or “now”.") from None
    if not age >= 0 or age == float("inf"):
        raise MissionError("The starting age must be a number of 0 or more, or “now”.")
    return {"age": age} if age > 0 else None


# ---- a mission's start, calendar and starting state (Missions tab, 23 Nov 2026) -------------------
#
# A mission is its phases (above); its own RBD also keeps, in ``graph["mission_setup"]``, what the
# Missions tab adds around them: when it starts (a date, or "now"), the calendar its running time
# meets the dates through (the position's duty from Operations, or a simple duty of its own), the
# state its blocks start in (new, or as today: each block's item at its age now) and the length as
# it was entered (a new mission's one phase is that length in running time). The phases rule: the
# mission's length is always their sum.

SETUP_KEY = "mission_setup"

#: Operating units (the models' own clock: hours of operation, cycles, km) and calendar units.
OPERATING_UNITS = ("hours", "cycles", "km")
CALENDAR_UNITS = ("days", "weeks", "months", "years")
LENGTH_UNITS = OPERATING_UNITS + CALENDAR_UNITS
CLOCKS = ("operating", "calendar")
MAX_LABEL = 40


def clock_of(setup: Optional[dict]) -> str:
    """A mission's clock: "operating" (its length and phases in operating units: flight hours, running
    hours, cycles; no calendar needed) or "calendar" (a start date and a length on the calendar,
    turned into operating time through its duty). Saved before the choice existed: calendar where it
    has a start date, its own duty or a calendar length; else operating (Derryn, 23 Nov 2026)."""
    setup = setup or {}
    if setup.get("clock") in CLOCKS:
        return setup["clock"]
    length = setup.get("length") or {}
    if setup.get("start", "now") != "now" or not (setup.get("calendar") or {"linked": True}).get("linked") \
            or length.get("unit") in CALENDAR_UNITS:
        return "calendar"
    return "operating"


def parse_setup(raw) -> Optional[dict]:
    """A mission's setup in its stored shape, or None for none: {start: "now" | "YYYY-MM-DD",
    calendar: {linked: true} | {hours_per_day, days_per_week}, from: "new" | "today", clock?:
    "operating" | "calendar", label?: what its operating hours are called, length?: {value, unit}}.
    Raises :class:`MissionError`."""
    from datetime import date

    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise MissionError("A mission's setup is an object: start, calendar, from and length.")
    start = raw.get("start") or "now"
    if start != "now":
        try:
            start = date.fromisoformat(str(start)).isoformat()
        except ValueError:
            raise MissionError("The mission's start is a date (YYYY-MM-DD) or “now”.") from None
    cal = raw.get("calendar") or {"linked": True}
    if not isinstance(cal, dict):
        raise MissionError("The calendar is {linked: true} or {hours_per_day, days_per_week}.")
    if cal.get("linked", "hours_per_day" not in cal) is True:
        cal = {"linked": True}
    else:
        try:
            h, d = float(cal.get("hours_per_day")), float(cal.get("days_per_week"))
        except (TypeError, ValueError):
            raise MissionError("Its own duty needs hours a day (0 to 24) and days a week (1 to 7).") from None
        if not (0 < h <= 24 and 1 <= d <= 7) or d != int(d):
            raise MissionError("Its own duty needs hours a day (more than 0, up to 24) and days a week (1 to 7).")
        cal = {"hours_per_day": h, "days_per_week": int(d)}
    frm = raw.get("from") or "new"
    if frm not in ("new", "today"):
        raise MissionError("The starting state is “new” or “today” (each block at its item's age now).")
    out = {"start": start, "calendar": cal, "from": frm}
    if raw.get("clock") is not None:
        if raw["clock"] not in CLOCKS:
            raise MissionError("A mission's clock is “operating” (operating time) or “calendar” (calendar time).")
        out["clock"] = raw["clock"]
    # What its operating hours are called ("flight hours", "running hours"); shown, never converted.
    label = " ".join(str(raw.get("label") or "").split())[:MAX_LABEL]
    if label:
        out["label"] = label
    length = raw.get("length")
    if isinstance(length, dict) and length.get("value") not in (None, ""):
        try:
            v = float(length.get("value"))
        except (TypeError, ValueError):
            v = float("nan")
        if not (v > 0 and v != float("inf")) or length.get("unit") not in LENGTH_UNITS:
            raise MissionError("The length is a number more than 0: in operating hours, cycles or km, or in days, "
                               "weeks, months or years.")
        clock = out.get("clock") or ("calendar" if length["unit"] in CALENDAR_UNITS else "operating")
        if (clock == "operating") != (length["unit"] in OPERATING_UNITS):
            raise MissionError("An operating-time mission's length is in operating hours, cycles or km; a calendar-time "
                               "one's in days, weeks, months or years.")
        out["length"] = {"value": v, "unit": length["unit"]}
    # The starting state's what-ifs, used when it starts as today (#906, #909): blocks renewed before the
    # mission (each starts new), and each aged block's stress so far (the covariate values it ran at).
    renew = raw.get("renew")
    if renew not in (None, []):
        if not isinstance(renew, list) or len(renew) > MAX_SETUP_BLOCKS \
                or not all(isinstance(x, str) and x.strip() for x in renew):
            raise MissionError(f"renew is a list of block ids (at most {MAX_SETUP_BLOCKS}) to start new.")
        out["renew"] = sorted({x.strip() for x in renew})
    past = raw.get(PAST_KEY)
    if past not in (None, {}):
        if not isinstance(past, dict) or len(past) > MAX_SETUP_BLOCKS:
            raise MissionError(f"stress_so_far maps a block id to its covariate values before the mission "
                               f"(at most {MAX_SETUP_BLOCKS} blocks).")
        kept = {}
        for nid, vals in past.items():
            try:
                got = clean_past(vals, str(nid))
            except AnalysisError as exc:
                raise MissionError(str(exc)) from None
            if got:
                kept[str(nid)] = got
        if kept:
            out[PAST_KEY] = kept
    return out


#: The most blocks a setup's renew list or stress so far names.
MAX_SETUP_BLOCKS = 200


def starting_state(state: Optional[dict], setup: Optional[dict], graph: dict,
                   rows: Optional[list] = None) -> tuple[Optional[dict], list[str]]:
    """A mission's state as today (``today_state``) with its setup's what-ifs: each block in ``renew``
    starts new (renewed before the mission), and each aged block takes its ``stress_so_far``. ``rows``
    (the Starting ages) are marked ``renewed``. ``(state, notes)``."""
    setup = setup or {}
    renew, past = set(setup.get("renew") or []), setup.get(PAST_KEY) or {}
    if not renew and not past:
        return state, []
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in (graph or {}).get("nodes") or []
              if isinstance(n, dict)}
    out = {nid: dict(v) for nid, v in (state or {}).items() if nid not in renew}
    for nid, vals in past.items():
        if nid in out and not out[nid].get("failed"):
            out[nid][PAST_KEY] = dict(vals)
    for row in rows or []:
        if row.get("block") in renew:
            row["renewed"] = True
    notes = []
    named = [labels[n] for n in sorted(renew) if n in labels]
    if named:
        notes.append(f"Renewed before the mission (a what-if, nothing recorded): {', '.join(named)} start new.")
    return (out or None), notes


def with_what_ifs(graph: dict, what_if) -> dict:
    """The graph with its setup's starting-state what-ifs (``renew``, ``stress_so_far``) replaced by
    ``what_if``'s, unsaved: Calculate and the answers work a mission out with the Starting state on
    screen before it's saved (persona SUP-MIS-04). A new dict; ``None`` leaves the graph as it is.
    Raises :class:`MissionError` for a what-if :func:`parse_setup` refuses."""
    if what_if is None:
        return graph
    if not isinstance(what_if, dict) or set(what_if) - {"renew", PAST_KEY}:
        raise MissionError("what_if is {renew: [block ids], stress_so_far: {block id: values}}.")
    base = {k: v for k, v in (setup_of(graph) or {"start": "now", "calendar": {"linked": True}, "from": "new"}).items()
            if k not in ("renew", PAST_KEY)}
    clean = parse_setup({**base, **{k: v for k, v in what_if.items() if v not in (None, [], {})}})
    return {**(graph or {}), SETUP_KEY: clean}


def setup_of(graph: dict) -> Optional[dict]:
    try:
        return parse_setup((graph or {}).get(SETUP_KEY))
    except MissionError:
        return None
