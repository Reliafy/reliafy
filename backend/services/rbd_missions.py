"""Missions on an RBD: named phased missions over the one diagram (Derryn, 9 Nov 2026: "Missions
are RBDs, so they belong to positions").

A diagram can be flown, driven or run in more than one way: a survey drone has a corridor
inspection and a survey grid, each a mission through its own phases (take-off, transit, survey,
landing) over the same blocks. A mission is stored **on its RBD**, so the diagram stays the one
source of truth for the blocks a mission's phases switch off, the vote nodes they change, and the
covariates they set::

    graph["missions"] = [
      {"id": "a1b2c3d4", "name": "Corridor inspection",
       "phases": [{"name": "Take-off", "duration": 0.05, "votes": {"k1": 4},
                   "values": {"Air temperature": 35},            # set once for the phase
                   "block_values": {"m3": {"temp_C": 50}}},      # one block's own, over it
                  {"name": "Transit", "duration": 0.4, "not_needed": ["cam"]}]},
    ]

A mission can also have an RBD of its own (one RBD per mission, built from what's inside its
position): that diagram carries ``graph["mission_of"] = {"position_id": …}`` and its own mission
(``phases``, named by ``mission_name``) is the mission, kept even before it has phases. The
position finds it by that key; it isn't one of the position's models, so it never becomes the
model a parent's block takes. Deleting that mission deletes its RBD.

``graph["phases"]`` (the builder's "Phased mission…", #160) is the diagram's own mission and
stays where it is: it reads as one more mission (id ``mission``, named by ``mission_name`` or
"Mission"), so diagrams saved before missions keep working unchanged. A position has the
missions of the RBDs linked to it; nothing is inherited from a parent position.

Each phase's covariates reach the blocks whose covariates were left open at their positions
(:mod:`.covariate_binding`: NSWC-11, accelerated life and proportional-hazards models). For a
phase, its values are the diagram's Use and Environment values and its block values are each
block's own, so the usual order holds: fixed at the position, then the block's own (this phase's,
then the diagram's), then the phase's value, then the diagram's, then a default. A block whose
values differ between phases follows them along the mission's clock with its age carried on
(standard phased-mission analysis: the same parts age across the whole mission): an NSWC-11 rate
by the time spent at each rate, an accelerated life model by cumulative exposure, a
proportional-hazards model by its hazard at each phase's values (both SurPyval's step schedules).
A phase missing a value waits: the mission is worked out up to it and says which blocks need what.
"""

from __future__ import annotations

import logging

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from backend.services import covariate_binding as cb
from backend.services import model_units, rbd_phases, rbd_tvc
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message

#: The diagram's own mission (``graph["phases"]``) read as one of its missions.
LEGACY_ID = "mission"
LEGACY_NAME = "Mission"
MAX_MISSIONS = 20
MAX_NAME = 80
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class MissionError(ValueError):
    """A mission that can't be read or saved (user-facing text)."""


# ---- the stored shape ------------------------------------------------------------------------

def _name(raw, what: str = "A mission") -> str:
    name = " ".join(str(raw or "").split())[:MAX_NAME]
    if not name:
        raise MissionError(f"{what} needs a name.")
    return name


def _phases(raw, where: str) -> list[dict]:
    try:
        return rbd_phases.parse_phases(raw or [])
    except rbd_phases.PhaseError as exc:
        raise MissionError(f"{where}: {exc}") from None


def parse_missions(raw) -> list[dict]:
    """``graph["missions"]`` in its clean stored shape. Raises :class:`MissionError`."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise MissionError("missions must be a list of {id, name, phases}.")
    if len(raw) > MAX_MISSIONS:
        raise MissionError(f"a diagram can have at most {MAX_MISSIONS} missions.")
    out, ids, names = [], {LEGACY_ID}, set()
    for i, m in enumerate(raw):
        if not isinstance(m, dict):
            raise MissionError(f"mission {i + 1} must be an object with an id, a name and phases.")
        mid = str(m.get("id") or "")
        if not _ID.match(mid) or mid in ids:
            raise MissionError(f"mission {i + 1} needs an id of its own (letters, digits, - and _).")
        ids.add(mid)
        name = _name(m.get("name"), f"Mission {i + 1}")
        if name.casefold() in names:
            raise MissionError(f"two missions are named “{name}”: give each its own name.")
        names.add(name.casefold())
        out.append({"id": mid, "name": name, "phases": _phases(m.get("phases"), f"mission “{name}”")})
    return out


def carry(graph: dict, out: dict) -> None:
    """Copy a graph's missions and its own mission's name, cleaned, into ``out`` (a normalised or
    compact graph). Raises :class:`MissionError`."""
    missions = parse_missions(graph.get("missions"))
    if missions:
        out["missions"] = missions
    owner = mission_of(graph)
    if owner:
        out["mission_of"] = owner
    if graph.get("mission_name") and (graph.get("phases") or owner):
        out["mission_name"] = _name(graph["mission_name"])
    start = parse_start(graph.get(START_KEY)) if owner else None
    if start:
        out[START_KEY] = start
    setup = parse_setup(graph.get(SETUP_KEY)) if owner else None
    if setup:
        out[SETUP_KEY] = setup


def mission_of(graph: dict) -> Optional[dict]:
    """The position a mission's own RBD belongs to ({position_id}, built_in_series true when its
    blocks were put in series from the tree, which doesn't say what's redundant, and from_rbd: the
    diagram it was copied from), or None for any other diagram."""
    raw = (graph or {}).get("mission_of")
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("position_id") or "").strip()
    if not pid:
        return None
    # from_rbd: the position's diagram it was started from (a copy), so the RBD list shows it under that one.
    src = str(raw.get("from_rbd") or "").strip()
    # on_link: the position's model row the mission was started on (its RBD copied, or its model in
    # use as the one block), and built_from (copy, tree or model): where the Explorer's Models tab
    # shows the mission, as a row under that model.
    on = str(raw.get("on_link") or "").strip()
    built = raw.get("built_from") if raw.get("built_from") in ("copy", "tree", "model") else None
    # ref: the caller's own key for a mission made over the API, so a re-run finds it again.
    ref = " ".join(str(raw.get("ref") or "").split())[:80]
    # from_design: a built item's copy of its design's mission (built_missions.py): the design's
    # mission RBD and position, and the fingerprints that say whether either changed since.
    fd = raw.get("from_design") if isinstance(raw.get("from_design"), dict) else None
    design = {k: str(fd[k])[:80] for k in ("rbd_id", "position_id", "design_hash", "copy_hash")
              if fd.get(k)} if fd else {}
    # wired_from_tree: the redundancy sets a mission built in series took from the tree once the tree
    # said them (position_models.follow_tree_redundancy), in words, so its answers say so.
    wired = [" ".join(str(x).split())[:160] for x in raw.get("wired_from_tree") or [] if str(x).strip()][:8] \
        if isinstance(raw.get("wired_from_tree"), list) else []
    return {"position_id": pid[:80], **({"built_in_series": True} if raw.get("built_in_series") is True else {}),
            **({"wired_from_tree": wired} if wired else {}),
            **({"from_rbd": src[:80]} if src else {}), **({"on_link": on[:80]} if on else {}),
            **({"built_from": built} if built else {}), **({"ref": ref} if ref else {}),
            **({"from_design": design} if design.get("rbd_id") else {})}


# ---- a mission on a plain life model: a length and a starting age (Derryn, 22 Nov 2026) -----------
#
# A mission flown on a life model with no covariates (a Weibull, a mixture…) is just a length: the
# chance of completing it is R(age + length) / R(age), from the age the item starts it at. The
# starting age is stored on the mission's own RBD (``graph["mission_start"]``): ``{"age": t}`` (in
# the diagram's unit), ``{"now": true}`` (the fitted item's age now, read when it's worked out), or
# absent (new). Phases are optional there: with one phase the mission is its length.

START_KEY = "mission_start"
#: The one-sided level of a plain mission's bound (a chance of success: its lower bound).
SIMPLE_BOUND_LEVEL = 0.90
_COVARIATE_KINDS = frozenset({"regression", "bound", "alt_stress", "joint", "two_clock", "phase_rates"})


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


def start_of(graph: dict) -> Optional[dict]:
    """A plain mission's starting age (:func:`parse_start`). One with no starting age stored whose
    setup says "As today" starts at its item's age now (FLT-J08: such a mission, built from a tree of one
    part, was saved "As today" and flown from new)."""
    try:
        got = parse_start((graph or {}).get(START_KEY))
    except MissionError:
        return None
    if got is None and (graph or {}).get(SETUP_KEY) and mission_of(graph) and simple_block(graph) is not None \
            and (setup_of(graph) or {}).get("from") == "today":
        return {"now": True}
    return got


def simple_block(graph: dict) -> Optional[dict]:
    """The one block of a mission flown on a plain life model (no covariates, no phases that could
    change it): its node, or None for any other diagram."""
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    blocks = [n for n in nodes if n.get("type") not in ("input", "output")]
    if len(blocks) != 1 or blocks[0].get("type") != "component":
        return None
    data = blocks[0].get("data") or {}
    model = data.get("model") or {}
    if data.get("rbd") or data.get("covariate_schedules") or data.get("repeat_of") or not model:
        return None
    if model.get("placeholder") or model.get("kind") in _COVARIATE_KINDS or model.get("covariates"):
        return None
    if not (model.get("distribution_id") or model.get("modelId") or model.get("saved_model_id")):
        return None
    return blocks[0]


def is_simple(graph: dict, mission: Optional[dict] = None) -> bool:
    """A mission's own RBD of one plain life block (its phases, if any, can't change it)."""
    if not mission_of(graph) or simple_block(graph) is None:
        return False
    return mission is None or mission.get("id") == LEGACY_ID


def start_state(graph: dict, age_now: Optional[dict] = None) -> tuple[Optional[dict], Optional[dict]]:
    """(current_state, start) a plain mission flies from: its block at the stored starting age (or,
    for "now", ``age_now``: :func:`rbd_tree_plan.block_age`'s answer). ``start`` says what was
    used: {basis: "new" | "age" | "now", age, note?}. (None, None) for any other mission."""
    node = simple_block(graph) if mission_of(graph) else None
    if node is None:
        return None, None
    start = start_of(graph)
    if start is None:
        return None, {"basis": "new", "age": 0.0}
    if start.get("age") is not None:
        return {node["id"]: {"age": start["age"]}}, {"basis": "age", "age": start["age"]}
    if age_now and age_now.get("age") is not None:
        age = max(float(age_now["age"]), 0.0)
        info = {"basis": "now", "age": age, "note": age_now.get("note")}
        return ({node["id"]: {"age": age}} if age > 0 else None), info
    why = (age_now or {}).get("reason") or "its age now couldn't be read here"
    return None, {"basis": "new", "age": 0.0, "wanted": "now", "note": f"From new: {why}."}


def _live(db, owner_id, model: dict):
    """The fitted SurPyval model behind a block's saved model, or None (typed in, or gone)."""
    mid = model.get("modelId") or model.get("saved_model_id")
    if not mid:
        return None
    from backend.services import models as models_service

    doc = models_service.get_model(db, mid, owner_id)
    if doc is None or models_service.is_params_only(doc):
        return None  # typed in: no fit, so nothing to bound
    try:
        entry = models_service.get_live_model(db, mid, owner_id)
    except Exception:  # noqa: BLE001 - no fit to bound (said in the note)
        return None
    return (entry or {}).get("model")


def conditional_lower(live, age: float, length: float, level: float = SIMPLE_BOUND_LEVEL) -> Optional[float]:
    """The one-sided lower bound at ``level`` on R(age + length) / R(age) for a fitted parametric
    model: the Wald bound on the log of the cumulative hazard the mission adds, log(H(age + length)
    − H(age)), by the delta method on the fit's covariance. From new it is SurPyval's own lower
    bound on the survival (the same bound, on log H). None where the model has no covariance."""
    import numpy as np
    from scipy.stats import norm

    if age <= 0:
        try:
            got = np.ravel(live.cb(np.array([float(length)]), on="sf", alpha_ci=1.0 - level, bound="lower"))
            return float(got[0]) if np.isfinite(got[0]) else None
        except Exception:  # noqa: BLE001 - fall through to the delta method
            pass
    params = getattr(live, "params", None)
    cov = getattr(live, "hess_inv", None)
    dist = getattr(live, "dist", None)
    if params is None or cov is None or dist is None:
        return None
    if getattr(live, "offset", False) or getattr(live, "lfp", False) or getattr(live, "zi", False):
        return None  # a shifted, limited-failure or zero-inflated fit: its own parameters aren't all in params
    p = np.asarray(params, dtype=float)
    cov = np.asarray(cov, dtype=float)
    if cov.shape != (p.size, p.size) or not np.all(np.isfinite(cov)):
        return None

    def g(q):
        with np.errstate(all="ignore"):
            return float(np.log(np.log(dist.sf(age, *q)) - np.log(dist.sf(age + length, *q))))

    g0 = g(p)
    if not np.isfinite(g0):
        return None
    jac = np.zeros(p.size)
    for i in range(p.size):
        h = 1e-6 * max(abs(p[i]), 1.0)
        d = np.zeros(p.size)
        d[i] = h
        jac[i] = (g(p + d) - g(p - d)) / (2 * h)
    var = float(jac @ cov @ jac)
    if not np.isfinite(var) or var < 0:
        return None
    return float(np.exp(-np.exp(g0 + norm.ppf(level) * np.sqrt(var))))


def simple_bound(db, owner_id, graph: dict, length: float, age: float) -> dict:
    """A plain mission's 90% one-sided lower bound on its chance of completing: {lower_bound:
    {lower, confidence, side}} or {bound_note} saying why there's none."""
    node = simple_block(graph)
    model = ((node or {}).get("data") or {}).get("model") or {}
    level = SIMPLE_BOUND_LEVEL
    pct = f"{round(level * 100)}%"
    live = _live(db, owner_id, model)
    lower = conditional_lower(live, age, length, level) if live is not None and length > 0 else None
    if lower is None:
        why = ("its parameters were typed in, so there's no fitted uncertainty to bound"
               if live is None else "this kind of model has no covariance to bound it with")
        return {"bound_note": f"No bound: {why}."}
    return {"lower_bound": {"lower": lower, "confidence": level, "side": "lower"},
            "bound_note": (f"The bound is {pct} one-sided: at least this chance of completing, at {pct} "
                           "confidence (the fitted model's uncertainty, by the delta method on its "
                           "cumulative hazard).")}


def all_in_series(graph: dict) -> bool:
    """Two or more blocks, each the only one after the one before: one chain from In to Out."""
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    io = {n.get("id") for n in nodes if n.get("type") in ("input", "output")}
    blocks = [n for n in nodes if n.get("id") not in io]
    if len(blocks) < 2 or any(n.get("type") == "knode" for n in blocks):
        return False
    outs: dict = {}
    ins: dict = {}
    for e in (graph or {}).get("edges") or []:
        outs[e.get("source")] = outs.get(e.get("source"), 0) + 1
        ins[e.get("target")] = ins.get(e.get("target"), 0) + 1
    return all(outs.get(n.get("id"), 0) <= 1 and ins.get(n.get("id"), 0) <= 1 for n in nodes)


def said_all_needed(graph: dict) -> bool:
    """Whether the tree answered the redundancy question with an all-needed set (k = n, "No, both
    needed"; rbd_derive marks its blocks ``data.all_needed``): in series is then what the tree says, not
    a guess (FLT-J01)."""
    return any(isinstance(n, dict) and (n.get("data") or {}).get("all_needed")
               for n in (graph or {}).get("nodes") or [])


def series_warning(graph: dict) -> Optional[str]:
    """What a mission's RBD built from the tree with every block in series has to say until it's
    rewired: the tree doesn't say which positions are redundant, so the figure may be too low."""
    owner = mission_of(graph)
    if not owner or not owner.get("built_in_series") or not all_in_series(graph) or said_all_needed(graph):
        return None
    return ("Its blocks were placed in series when the mission was added: the tree doesn't say which positions "
            "are redundant (duty and standby sets, parallel trains). This figure counts every block as needed. "
            "If any are redundant, wire them so in the mission's RBD (open it) and calculate again.")


def tree_wiring_note(graph: dict) -> Optional[str]:
    """What a mission first built in series says once it has been wired as its tree's redundancy
    sets say (position_models.follow_tree_redundancy), or None."""
    sets = (mission_of(graph) or {}).get("wired_from_tree")
    if not sets:
        return None
    return ("Wired as the tree says: " + "; ".join(sets) + ". Its blocks were in series when the mission was "
            "added, before the tree said which positions are redundant.")


def standby_starts(graph: dict, phases: list) -> list[dict]:
    """Each standby block's chance of starting when called on, phase by phase, as the mission
    used it: [{phase, block, label, start_probability, set}] (``set`` False: none given, so a
    perfect start, 100%, was counted)."""
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in (graph or {}).get("nodes") or []}
    out = []
    for p in phases or []:
        starts = p.get("start_probability") or {}
        for b in p.get("standby") or []:
            given = b in starts
            out.append({"phase": p.get("name") or "", "block": b, "label": labels.get(b, b),
                        "start_probability": float(starts[b]) if given else 1.0, "set": given})
    return out


def standby_note(starts: list[dict]) -> Optional[str]:
    """The start chances a mission counted, in words: "Standby start chance used: Pump B 98% in
    Winter." A block with none set says so (a perfect start), so a 100% is never silent."""
    if not starts:
        return None

    def pct(x: float) -> str:
        v = round(x * 100, 2)
        return f"{v:g}%"

    bits = [f"{s['label']} {pct(s['start_probability'])} in {s['phase']}"
            + ("" if s["set"] else " (none set: a perfect start)") for s in starts]
    return "Standby start chance used: " + "; ".join(bits) + "."


def missions_of(graph: dict) -> list[dict]:
    """Every mission of a diagram: its own (``phases``) first, then its named ones. Each {id, name,
    phases, own (the diagram's own)}; a setting that can't be read is left out."""
    graph = graph or {}
    out = []
    if graph.get("phases") or mission_of(graph):
        try:
            phases = rbd_phases.parse_phases(graph.get("phases"))
        except rbd_phases.PhaseError:
            phases = None
        if phases or (phases is not None and mission_of(graph)):
            name = " ".join(str(graph.get("mission_name") or "").split())[:MAX_NAME] or LEGACY_NAME
            out.append({"id": LEGACY_ID, "name": name, "phases": phases, "own": True})
    try:
        named = parse_missions(graph.get("missions"))
    except MissionError:
        named = []
    out.extend({**m, "own": False} for m in named)
    return out


def find(graph: dict, mission_id: str) -> Optional[dict]:
    return next((m for m in missions_of(graph) if m["id"] == mission_id), None)


def _new_id(graph: dict) -> str:
    taken = {m["id"] for m in missions_of(graph)} | {LEGACY_ID}
    while True:
        mid = secrets.token_hex(4)
        if mid not in taken:
            return mid


_UNSET = object()


def save(graph: dict, mission_id: Optional[str] = None, name: Optional[str] = None,
         phases: Optional[list] = None, start=_UNSET, setup=_UNSET) -> tuple[dict, dict]:
    """A new mission (no ``mission_id``) or changes to one: ``(graph, mission)``, the graph a new
    dict. A new one is named "Mission N" unless named. The diagram's own mission keeps living in
    ``phases`` (its name in ``mission_name``); giving it no phases removes it. ``start``: a plain
    mission's starting age (:func:`parse_start`: a number, "now", or None for new). Raises
    :class:`MissionError`."""
    graph = dict(graph or {})
    if setup is not _UNSET:
        if mission_id != LEGACY_ID or not mission_of(graph):
            raise MissionError("A start, calendar and starting state are set on a mission with an RBD of its own.")
        clean_setup = parse_setup(setup)
        if clean_setup:
            graph[SETUP_KEY] = clean_setup
        else:
            graph.pop(SETUP_KEY, None)
    if start is not _UNSET:
        if mission_id != LEGACY_ID or not is_simple(graph):
            raise MissionError("A starting age is set on a mission flown on a life model with no covariates; "
                               "this mission's blocks start it as new.")
        clean_start = parse_start(start)
        if clean_start:
            graph[START_KEY] = clean_start
        else:
            graph.pop(START_KEY, None)
        if graph.get(SETUP_KEY):
            # The setup's starting state follows the plain mission's own (New, An age, Its age now), so
            # the two never disagree.
            kept = setup_of(graph) or {}
            graph[SETUP_KEY] = {**kept, "from": "today" if (clean_start or {}).get("now") else "new"}
    if graph.get("network"):
        raise MissionError("A network has no missions: missions are flown on a block diagram.")
    named = parse_missions(graph.get("missions"))
    others = {m["name"].casefold() for m in missions_of(graph) if m["id"] != mission_id}
    if name is not None:
        name = _name(name)
        if name.casefold() in others:
            raise MissionError(f"There's already a mission named “{name}”: give this one its own name.")
    if mission_id == LEGACY_ID:
        if not graph.get("phases") and not mission_of(graph):
            raise MissionError("This diagram has no mission of its own.")
        if phases is not None:
            clean = _phases(phases, "the mission")
            if clean:
                graph["phases"] = clean
            elif mission_of(graph):  # a mission's own RBD keeps its mission with no phases
                graph.pop("phases", None)
            else:
                graph.pop("phases", None)
                graph.pop("mission_name", None)
                return graph, {"id": LEGACY_ID, "name": LEGACY_NAME, "phases": [], "own": True}
        if name is not None:
            if name == LEGACY_NAME:
                graph.pop("mission_name", None)
            else:
                graph["mission_name"] = name
        return graph, find(graph, LEGACY_ID)
    if mission_id is None and mission_of(graph):
        raise MissionError("This RBD is one mission's own. Add a new mission on its position: it gets an RBD "
                           "of its own.")
    if mission_id is None:
        if len(missions_of(graph)) >= MAX_MISSIONS:
            raise MissionError(f"A diagram can have at most {MAX_MISSIONS} missions.")
        if name is None:
            k = len(missions_of(graph)) + 1
            while f"mission {k}" in others:
                k += 1
            name = f"Mission {k}"
        mission = {"id": _new_id(graph), "name": name,
                   "phases": _phases(phases, f"mission “{name}”") if phases is not None else []}
        graph["missions"] = [*named, mission]
        return graph, {**mission, "own": False}
    at = next((i for i, m in enumerate(named) if m["id"] == mission_id), None)
    if at is None:
        raise MissionError("That mission isn't on this diagram (deleted?).")
    mission = dict(named[at])
    if name is not None:
        mission["name"] = name
    if phases is not None:
        mission["phases"] = _phases(phases, f"mission “{mission['name']}”")
    named[at] = mission
    graph["missions"] = named
    return graph, {**mission, "own": False}


def rbd_name_after(rbd_name: str, before: dict, after: dict) -> str:
    """A mission's own RBD is saved as "<position> — <mission>": renamed with the mission, so the
    RBDs list doesn't keep "— Mission 1". A diagram renamed by hand (no longer ending in the old
    mission name), or any other diagram, keeps its name."""
    if not mission_of(after):
        return rbd_name
    old = " ".join(str((before or {}).get("mission_name") or "").split())
    new = " ".join(str((after or {}).get("mission_name") or "").split())
    tail = f" — {old}"
    if not old or not new or old == new or not str(rbd_name or "").endswith(tail):
        return rbd_name
    return f"{rbd_name[:-len(tail)]} — {new}"[:200]


def remove(graph: dict, mission_id: str) -> dict:
    """The graph without that mission. Raises :class:`MissionError`."""
    graph = dict(graph or {})
    if mission_id == LEGACY_ID:
        if mission_of(graph):
            raise MissionError("This RBD is the mission's own: delete the mission to delete its RBD with it.")
        if not graph.get("phases"):
            raise MissionError("This diagram has no mission of its own.")
        graph.pop("phases", None)
        graph.pop("mission_name", None)
        return graph
    named = parse_missions(graph.get("missions"))
    kept = [m for m in named if m["id"] != mission_id]
    if len(kept) == len(named):
        raise MissionError("That mission isn't on this diagram (deleted?).")
    if kept:
        graph["missions"] = kept
    else:
        graph.pop("missions", None)
    return graph


# ---- a mission in a list, and whether its last result still holds ---------------------------

def signature(graph: dict, phases: list) -> str:
    """What a mission's result depends on, hashed: the blocks and their models, the wiring, the
    unit, the diagram's values and the mission's phases (a saved model refitted since isn't seen)."""
    nodes = [{"id": n.get("id"), "type": n.get("type"), "data": n.get("data")} for n in (graph or {}).get("nodes") or []]
    edges = sorted((str(e.get("source")), str(e.get("target"))) for e in (graph or {}).get("edges") or [])
    body = {"nodes": nodes, "edges": edges, "unit": (graph or {}).get("unit") or "",
            "conditions": (graph or {}).get("conditions") or [], "ccf": (graph or {}).get("ccf_groups") or [],
            "phases": phases}
    if start_of(graph):  # a plain mission's starting age (absent: new, so older results still hold)
        body["start"] = start_of(graph)
    if any(isinstance(p, dict) and p.get("standby") for p in phases or []):
        # A18 (16 Nov 2026): standby is now RePyability's true standby, so a result kept from the
        # old stand-in no longer holds (missions without standby keep theirs: same numbers).
        body["standby"] = "phased-mission"
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:20]


def duration(phases: list) -> float:
    return float(sum(float(p.get("duration") or 0) for p in phases or []))


def summary(graph: dict, mission: dict, results: Optional[dict] = None) -> dict:
    """A mission as a row of a list: {id, name, own, phases (how many), phase_names, phase_durations
    (each phase's own length, in the same order), duration (all of them added up), unit, result (its
    last calculation, while it still holds: reliability, method, complete, at)}."""
    phases = mission.get("phases") or []
    out = {"id": mission["id"], "name": mission["name"], "own": bool(mission.get("own")),
           "phases": len(phases), "phase_names": [p["name"] for p in phases],
           "phase_durations": [float(p.get("duration") or 0) for p in phases],
           "duration": duration(phases), "unit": (graph or {}).get("unit") or ""}
    measures = counted_measures(graph or {}, mission)
    if measures:  # the measures besides time a phase can count (a box each in the phase editor)
        out["measures"] = measures
    shots = one_shot_blocks(graph or {})
    if shots:  # the one-shot blocks a phase can count demands for (a box each in the phase editor)
        out["one_shots"] = shots
        out["phase_demands"] = [dict(p.get("demands") or {}) for p in phases]
    if any(isinstance(p.get("usage"), dict) and p["usage"] for p in phases):
        # What each phase counts besides time ({Landings: 40}), so a phase of landings only doesn't
        # read "0 flight hours".
        out["phase_usage"] = [dict(p.get("usage") or {}) for p in phases]
    if mission.get("own") and setup_of(graph):
        out["setup"] = setup_of(graph)
    if is_simple(graph, mission):
        # A plain life model's mission: a length from a starting age (phases optional).
        out["simple"] = True
        out["start"] = start_of(graph) or {"new": True}
    got = (results or {}).get(mission["id"])
    changed = models_changed(graph, phases, got) if isinstance(got, dict) else None
    if isinstance(got, dict) and (got.get("signature") == signature(graph, phases) or changed):
        out["result"] = {k: got.get(k) for k in ("reliability", "method", "complete", "at", "through")}
        if changed:
            # Worked out on a saved model since edited: kept, and said, until it's worked out again.
            out["result"]["models_changed"] = changed
        for k in ("lower_bound", "start"):
            if got.get(k):
                out["result"][k] = got[k]
        if got.get("phases"):
            out["result"]["phases"] = list(got["phases"])
        if got.get("placeholders"):  # the blocks it rests on a placeholder for, and the figure without them
            out["result"]["placeholders"] = list(got["placeholders"])
            out["result"]["without_placeholders"] = got.get("without_placeholders")
        if got.get("placeholder_blocks"):
            out["result"]["placeholder_blocks"] = dict(got["placeholder_blocks"])
    return out


def _saved_models(graph: dict) -> dict:
    """{saved model id: {name, numbers}} of the blocks on a saved model: what a kept result was
    worked out on, so an edit to one since (a new version) can be said."""
    out = {}
    for n in (graph or {}).get("nodes") or []:
        data = (n or {}).get("data") or {}
        model = data.get("model") if isinstance(data.get("model"), dict) else (n or {}).get("model")
        mid = isinstance(model, dict) and (model.get("modelId") or model.get("saved_model_id"))
        if mid:
            body = {k: model.get(k) for k in ("distribution_id", "params", "unit", "extras")}
            out[str(mid)] = {"name": model.get("name") or "", "numbers": hashlib.sha1(
                json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:12]}
    return out


def _without_saved_numbers(graph: dict) -> dict:
    """The diagram with each saved-model block's numbers left out (only which model it is)."""
    nodes = []
    for n in (graph or {}).get("nodes") or []:
        data = dict((n or {}).get("data") or {})
        model = data.get("model")
        if isinstance(model, dict) and (model.get("modelId") or model.get("saved_model_id")):
            data["model"] = {"modelId": model.get("modelId") or model.get("saved_model_id")}
        nodes.append({**(n or {}), "data": data})
    return {**(graph or {}), "nodes": nodes}


def models_changed(graph: dict, phases: list, got: dict) -> list | None:
    """A kept result whose only difference from the diagram now is a saved model's numbers (edited
    since: a new version): the names of those models, else None (it still holds, or something
    else changed too, when it's dropped as before)."""
    if not isinstance(got, dict) or not got.get("base") or got.get("signature") == signature(graph, phases):
        return None
    if got["base"] != signature(_without_saved_numbers(graph), phases):
        return None
    was, now = got.get("models") or {}, _saved_models(graph)
    names = [now[k]["name"] or was[k].get("name") or "a saved model" for k in now
             if k in was and was[k].get("numbers") != now[k]["numbers"]]
    return list(dict.fromkeys(names)) or None


def result_record(graph: dict, phases: list, result: dict) -> dict:
    """What's kept of a calculation on the RBD (``mission_results.<id>``) for the lists; with what it
    rests on besides (``base``, ``models``), so a saved model edited since is said, not hidden."""
    out = {"signature": signature(graph, phases), "base": signature(_without_saved_numbers(graph), phases),
           "models": _saved_models(graph), "reliability": result.get("reliability"),
           "method": result.get("method"), "complete": not result.get("needs"),
           "through": result.get("through"), "at": datetime.now(timezone.utc).isoformat()}
    for k in ("lower_bound", "start"):
        if result.get(k):
            out[k] = result[k]
    if result.get("placeholders"):
        out["placeholders"] = [p["label"] for p in result["placeholders"]]
        out["without_placeholders"] = (result.get("without_placeholders") or {}).get("reliability")
    if result.get("placeholder_blocks"):
        out["placeholder_blocks"] = {k: result["placeholder_blocks"].get(k) for k in ("basic", "placeholders", "nested", "mostly")}
    # Each phase's own: the chance of getting through it once started, and the mission's at its end
    # (for the Explorer's phase rows and their details).
    out["phases"] = [{"name": p.get("name"), "waiting": bool(p.get("waiting")),
                      "conditional_failure": p.get("conditional_failure"),
                      "reliability_at_end": p.get("reliability_at_end")} for p in result.get("phases") or []]
    return out


# ---- the covariates a mission's phases can set ------------------------------------------------

def _inputs_cache(inputs_for: Callable[[dict], list]) -> Callable[[dict], list]:
    seen: dict = {}

    def get(binding: dict) -> list:
        key = json.dumps(binding, sort_keys=True, default=str)
        if key not in seen:
            try:
                seen[key] = inputs_for(binding)
            except cb.BindingError as exc:
                seen[key] = exc
        if isinstance(seen[key], Exception):
            raise seen[key]
        return seen[key]

    return get


def _norm(text) -> str:
    return cb._norm(text)


def gather(graph: dict, inputs_for: Callable[[dict], list]) -> dict:
    """Every Use and Environment covariate a mission's phases can set: the inputs left open at the
    positions of the diagram's bound blocks, one row per covariate however many blocks it feeds.
    {rows: [{name, role, unit, kind, choices, limits, help, symbol, diagram (the diagram's own value,
    or None), blocks: [{id, label, key, own (the block's own value, or None), default}]}],
    problems: [{id, label, problem}]}. Rows go Use first, then Environment, each A–Z; design
    covariates are fixed at the position and never appear."""
    conditions = (graph or {}).get("conditions") or []
    rows: dict = {}
    problems = []
    for n in (graph or {}).get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model") or {}
        if model.get("kind") == "regression" and not (data.get("repeat_of")):
            _regression_rows(rows, n, conditions)
            continue
        if model.get("kind") != "bound":
            continue
        nid = n.get("id")
        label = data.get("label") or nid
        binding = model.get("binding") or {}
        try:
            inputs = inputs_for(binding)
        except cb.BindingError as exc:
            problems.append({"id": nid, "label": label, "problem": client_message(exc)})
            continue
        fixed = binding.get("fixed") or {}
        own = data.get("covariate_values") or {}
        mapping = data.get("covariate_map") or {}
        for inp in inputs:
            key = inp["key"]
            if key in fixed or inp.get("role") == "design":
                continue
            c = cb.match_condition(inp, conditions, mapping.get(key))
            name = c["name"] if c else (mapping.get(key) or inp.get("label") or key)
            gk = (_norm(name), cb._unit(inp.get("unit")), inp.get("role") or "use")
            row = rows.get(gk)
            if row is None:
                row = rows[gk] = {
                    "name": name, "role": inp.get("role") or "use", "unit": inp.get("unit") or "",
                    "kind": inp.get("kind") or "number", "choices": inp.get("choices"),
                    "limits": inp.get("limits") or [], "help": inp.get("help") or "", "symbol": inp.get("symbol"),
                    "diagram": c.get("value") if c else None, "blocks": [],
                    # A temperature fitted in kelvin: typed in °C, K or °F (covariate_binding.temperature_kelvin).
                    **({"temperature": True, "units": inp.get("units"), "entered_unit": inp.get("entered_unit")}
                       if inp.get("temperature") else {})}
            value = own.get(key)
            row["blocks"].append({"id": nid, "label": label, "key": key,
                                  "own": None if value in (None, "") else value, "default": inp.get("default")})
    order = {"use": 0, "environment": 1}
    out = sorted(rows.values(), key=lambda r: (order.get(r["role"], 2), r["name"].casefold()))
    return {"rows": out, "problems": problems}


def _regression_rows(rows: dict, n: dict, conditions: list) -> None:
    """A block on a saved regression (proportional-hazards) model put straight in the diagram: each
    of its covariates is a row a phase can set, like a bound block's open input (the builder's "Set
    covariates" lists the same ones). Its value otherwise is the diagram's (matched by name) or the
    fit's default."""
    data = n.get("data") or {}
    model = data.get("model") or {}
    nid = n.get("id")
    label = data.get("label") or nid
    own = data.get("covariate_values") or {}
    for f in model.get("covariates") or []:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        name = str(f["name"])
        number = (f.get("type") or "number") == "number"
        unit = f.get("unit") or ""
        role = f.get("role") or cb._guess_role(name)
        hit = next((c for c in conditions if isinstance(c, dict) and _norm(c.get("name")) == _norm(name)), None)
        gk = (_norm(name), cb._unit(unit), role)
        row = rows.get(gk)
        if row is None:
            choices = None if number else [{"code": str(c), "label": str(c)} for c in f.get("choices") or f.get("levels") or []]
            row = rows[gk] = {
                "name": name, "role": role, "unit": unit, "kind": "number" if number else "choice",
                "choices": choices, "limits": [], "help": "A covariate of the proportional-hazards model.",
                "symbol": None, "diagram": hit.get("value") if hit else None, "blocks": []}
        value = own.get(name)
        row["blocks"].append({"id": nid, "label": label, "key": name, "own": None if value in (None, "") else value,
                              "default": f.get("default"), "regression": True})


def regression_values(rows: list[dict]) -> dict:
    """{block id: {covariate: value}} for the plain regression blocks of one phase's rows
    (:func:`phase_rows`): the value each uses there, where it has one."""
    out: dict = {}
    for row in rows:
        for b in row["blocks"]:
            if b.get("regression") and b.get("used") is not None:
                out.setdefault(b["id"], {})[b["key"]] = b["used"]
    return out


def _phase_value(phase: dict, name: str):
    values = phase.get("values") or {}
    want = _norm(name)
    return next((v for k, v in values.items() if _norm(k) == want), None)


def phase_rows(rows: list[dict], phase: dict) -> list[dict]:
    """``rows`` for one phase: each with the phase's value (``value``), and each block with this
    phase's own value for it (``override``), the value it uses and where that comes from
    (``used``, ``source``: override, own, phase, diagram, default), or ``missing``; a row's
    ``missing`` lists the blocks still without a value."""
    out = []
    block_values = phase.get("block_values") or {}
    for row in rows:
        value = _phase_value(phase, row["name"])
        blocks, missing = [], []
        for b in row["blocks"]:
            override = (block_values.get(b["id"]) or {}).get(b["key"])
            if override is not None:
                used, source = override, "override"
            elif b["own"] is not None:
                used, source = b["own"], "own"
            elif value is not None:
                used, source = value, "phase"
            elif row.get("diagram") not in (None, ""):
                used, source = row["diagram"], "diagram"
            elif b.get("default") is not None:
                used, source = b["default"], "default"
            else:
                used, source = None, None
            blocks.append({**b, "override": override, "used": used, "source": source, "missing": source is None})
            if source is None:
                missing.append(b["label"])
        out.append({**row, "value": value, "blocks": blocks, "missing": missing})
    return out


def phase_graph(graph: dict, phase: dict, rows: list[dict]) -> dict:
    """The diagram as one phase sees it: the phase's values as the diagram's Use and Environment
    values (over the diagram's own), and each block's values for the phase over its own."""
    conditions = [dict(c) for c in (graph or {}).get("conditions") or [] if isinstance(c, dict)]
    for row in rows:
        value = _phase_value(phase, row["name"])
        if value is None:
            continue
        hit = next((c for c in conditions if _norm(c.get("name")) == _norm(row["name"])), None)
        if hit is not None:
            hit["value"] = value
        else:
            conditions.append({"name": row["name"], "role": row["role"], "unit": row["unit"], "value": value})
    block_values = phase.get("block_values") or {}
    nodes = []
    for n in (graph or {}).get("nodes") or []:
        own = block_values.get(n.get("id"))
        if own:
            data = dict(n.get("data") or {})
            data["covariate_values"] = {**(data.get("covariate_values") or {}), **own}
            n = {**n, "data": data}
        nodes.append(n)
    return {**(graph or {}), "nodes": nodes, "conditions": conditions}


# ---- a covariate that follows a schedule within a phase (#372) --------------------------------

def phase_schedules(phase: dict) -> list[tuple]:
    """The covariates a phase gives a schedule over the phase: [(where, name, spec)], ``where``
    None for the phase's own value or a block id for that block's own."""
    from backend.services import rbd_tvc

    out = [(None, k, v) for k, v in (phase.get("values") or {}).items() if rbd_tvc.is_schedule(v)]
    for nid, vals in (phase.get("block_values") or {}).items():
        out += [(nid, k, v) for k, v in (vals or {}).items() if rbd_tvc.is_schedule(v)]
    return out


def flat_steps(phase: dict) -> list[tuple[float, dict]]:
    """A phase as steps of one value each: [(time from the phase's start, the phase with every
    schedule replaced by its value then)]; just [(0, phase)] when nothing in it follows a schedule.
    Each step runs to the next (the last to the phase's end), so the mission follows the schedule
    exactly. Raises AnalysisError in plain words."""
    import bisect

    from backend.services import rbd_tvc

    scheduled = phase_schedules(phase)
    if not scheduled:
        return [(0.0, phase)]
    duration = float(phase.get("duration") or 0.0)
    tracks = []
    for where, name, spec in scheduled:
        try:
            tracks.append((where, name, *rbd_tvc.phase_steps(spec, duration, name)))
        except rbd_tvc.ScheduleError as exc:
            raise AnalysisError(f"Phase “{phase['name']}”: {exc}") from None
    times = sorted({t for *_, ts, _ in tracks for t in ts})
    if len(times) > rbd_tvc.MAX_PHASE_STEPS:
        raise AnalysisError(f"Phase “{phase['name']}”: its schedules change {len(times):,} times in the phase, "
                            f"at most {rbd_tvc.MAX_PHASE_STEPS:,}. Use fewer, longer steps.")
    out = []
    for t in times:
        flat = {**phase, "values": dict(phase.get("values") or {}),
                "block_values": {k: dict(v) for k, v in (phase.get("block_values") or {}).items()}}
        for where, name, ts, vs in tracks:
            value = vs[max(bisect.bisect_right(ts, t) - 1, 0)]
            if where is None:
                flat["values"][name] = value
            else:
                flat["block_values"][where][name] = value
        out.append((t, flat))
    return out


# ---- one diagram for the whole mission -------------------------------------------------------

def _same(a, b) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _steps(starts: list[float], values: list) -> list[tuple[float, Any]]:
    """(time, value) from each phase's start, a phase of no length giving way to the next and a
    value the same as the one before it folded in."""
    out: list = []
    for t, v in zip(starts, values):
        if out and out[-1][0] == t:
            out[-1] = (t, v)
        elif not out or not _same(out[-1][1], v):
            out.append((t, v))
    return out


def combine(bound: list[dict], covs: list[Optional[dict]], starts: list[float]) -> tuple[dict, dict, frozenset]:
    """One diagram for the whole mission from each phase's bound diagram: a block whose model is
    the same in every phase as it is; one whose covariates change by phase as its model along the
    mission's clock. ``(graph, covariates, the blocks that change)``. Raises AnalysisError for a
    block whose kind can't change by phase."""
    first = bound[0]
    by_phase = [{n.get("id"): n for n in g.get("nodes") or []} for g in bound]
    merged_covs = dict(covs[0] or {})
    varying = set()
    nodes = []
    for n in first.get("nodes") or []:
        nid = n.get("id")
        datas = [(p.get(nid) or n).get("data") or {} for p in by_phase]
        models = [d.get("model") for d in datas]
        values = [(c or {}).get(nid) for c in covs]
        if all(_same(m, models[0]) for m in models) and all(_same(v, values[0]) for v in values):
            nodes.append(n)
            continue
        varying.add(nid)
        label = datas[0].get("label") or nid
        m0 = models[0] or {}
        data = dict(datas[0])
        if m0.get("kind") == "alt_stress":
            steps = _steps(starts, [m.get("stress") for m in models])
            data["model"] = {**m0, "steps": [{"t": t, "stress": s} for t, s in steps]}
        elif m0.get("kind") == "regression":
            rows = [dict(v or {}) for v in values]
            schedules = {}
            for key in rows[0]:
                track = _steps(starts, [r.get(key) for r in rows])
                if len(track) > 1:
                    schedules[key] = {"table": [{"t": t, "value": v} for t, v in track]}
            data["covariate_schedules"] = schedules
            data[rbd_tvc.MISSION_STEPS] = True  # one row a step: may be longer than a typed table
            merged_covs[nid] = rows[0]
        elif m0.get("distribution_id") == "exponential":
            rates = [float(((m or {}).get("params") or [{}])[0].get("value") or 0.0) for m in models]
            steps = _steps(starts, rates)
            data["model"] = {"kind": "phase_rates", "name": "Exponential", "steps": [{"t": t, "rate": r} for t, r in steps]}
        else:
            raise AnalysisError(f"{label}: its covariates can't change from phase to phase in this kind of block.")
        nodes.append({**n, "data": data})
    return {**first, "nodes": nodes}, merged_covs, frozenset(varying)


#: Said on a mission flown from today's ages when a block whose covariates change by phase has an age.
AGED_VARYING_NOTE = ("A block whose covariates change by phase starts the mission at its age, its past taken at the "
                     "first phase's values; the phases' values then apply from the mission's start.")


def _shift(rows: list, age: float) -> list:
    return [r if float(r.get("t") or 0.0) <= 0 else {**r, "t": float(r["t"]) + age} for r in rows]


def from_ages(graph: dict, varying: frozenset, current_state: Optional[dict],
              skip: frozenset = frozenset()) -> tuple[dict, bool]:
    """``graph`` (from :func:`combine`) with each aged block's phase schedule moved on by its age:
    the block's model is conditioned on its age (``rbd_phases.with_state``, R(age + t) / R(age)), so
    its schedule must change at age + the phase's start, not at the phase's start, and its past is
    the first phase's values. ``skip``: blocks given a stress so far (:func:`with_past` lays their
    schedule out). ``(graph, any block moved)``."""
    ages = {}
    for nid, v in (current_state or {}).items():
        try:
            age = float((v or {}).get("age") or 0.0)
        except (TypeError, ValueError, AttributeError):
            continue
        if nid in varying and nid not in skip and age > 0 and not (v or {}).get("failed"):
            ages[nid] = age
    if not ages:
        return graph, False
    nodes = []
    for n in graph.get("nodes") or []:
        age = ages.get(n.get("id"))
        if age is None:
            nodes.append(n)
            continue
        data = dict(n.get("data") or {})
        model = data.get("model") or {}
        if model.get("kind") in ("alt_stress", "phase_rates") and model.get("steps"):
            data["model"] = {**model, "steps": _shift(model["steps"], age)}
        if data.get("covariate_schedules"):
            data["covariate_schedules"] = {
                k: {**v, "table": _shift(v["table"], age)} if isinstance(v, dict) and v.get("table") else v
                for k, v in data["covariate_schedules"].items()}
        nodes.append({**n, "data": data})
    return {**graph, "nodes": nodes}, True


# ---- an aged block's stress so far (#906) ------------------------------------------------------
#
# An aged block starts a mission part-worn: R(age + t) / R(age) on its own clock. What it ran at
# over that age matters to an accelerated-life (cumulative exposure) model: two seals of 3,000 h, one
# at 60 °C and one at 75 °C, are not equally worn. By default the past is taken at the first phase's
# values (AGED_VARYING_NOTE). A block's state can say otherwise: {"age": 3000, "stress_so_far":
# {"temp_C": 75}}, keyed as a phase's block values (the covariates its phases set). Its model then
# runs at those values from 0 to its age, and at the phases' values from there; its age conditions it
# as before. A proportional-hazards block's answer doesn't change (its past cancels in R(age + t) /
# R(age)), nor a constant rate's; both are still taken.

#: The state field (and the Explorer setup's map) for a block's covariate values before the mission.
PAST_KEY = "stress_so_far"
MAX_PAST_KEYS = 20


def clean_past(raw, where: str) -> dict:
    """A block's stress so far, checked: {covariate key: a number or a choice}; {} for none.
    Raises AnalysisError in plain words."""
    if raw in (None, {}):
        return {}
    if not isinstance(raw, dict):
        raise AnalysisError(f"{where}: stress so far maps each covariate its phases set to the value it ran at "
                            "before the mission, e.g. {\"temp_C\": 75}.")
    if len(raw) > MAX_PAST_KEYS:
        raise AnalysisError(f"{where}: stress so far takes at most {MAX_PAST_KEYS} covariates.")
    out = {}
    for key, value in raw.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float, str)) or rbd_tvc.is_schedule(value):
            raise AnalysisError(f"{where}: stress so far for {key} is one value (a number or a choice), not "
                                f"{value!r}.")
        if isinstance(value, float) and value != value or value in (float("inf"), float("-inf")):
            raise AnalysisError(f"{where}: stress so far for {key} must be a finite number.")
        out[str(key)] = value.strip() if isinstance(value, str) else value
    return out


def split_past(current_state: Optional[dict]) -> tuple[Optional[dict], dict]:
    """``(current_state without stress so far, {block id: its stress so far})``. Raises AnalysisError."""
    if not isinstance(current_state, dict):
        return current_state, {}
    state, past = {}, {}
    for nid, v in current_state.items():
        if isinstance(v, dict) and PAST_KEY in v:
            got = clean_past(v.get(PAST_KEY), str(nid))
            if got:
                past[nid] = got
            v = {k: x for k, x in v.items() if k != PAST_KEY}
        state[nid] = v
    return state, past


def _past_feeds(rows: list[dict]) -> dict[str, set]:
    """{block id: the covariate keys its phases set}, from :func:`gather`'s rows."""
    out: dict[str, set] = {}
    for row in rows:
        for b in row.get("blocks") or []:
            out.setdefault(b["id"], set()).add(b["key"])
    return out


def past_bound(graph: dict, first: dict, rows: list[dict], inputs_for, covariates, past: dict,
               labels: dict) -> dict:
    """Each block's past bound as a phase binds it: the first phase (its first step) with the block's
    stress so far over its own values. {block id: {"data": its bound node data, "covs": its regression
    covariates}}. Raises AnalysisError for a key its phases don't set or a value its model refuses."""
    feeds = _past_feeds(rows)
    for nid, vals in past.items():
        keys = feeds.get(nid) or set()
        label = labels.get(nid, nid)
        if not keys:
            raise AnalysisError(f"{label}: its phases set no covariates, so it takes no stress so far.")
        unknown = sorted(set(vals) - keys)
        if unknown:
            raise AnalysisError(f"{label}: stress so far names {', '.join(unknown)}, which its phases don't set "
                                f"(they set {', '.join(sorted(keys))}).")
    step = flat_steps(first)[0][1]
    bv = {k: dict(v) for k, v in (step.get("block_values") or {}).items()}
    for nid, vals in past.items():
        bv[nid] = {**bv.get(nid, {}), **vals}
    phase = {**step, "block_values": bv}
    try:
        g, c, lines = cb.bind_graph(phase_graph(graph, phase, rows), inputs_for, covariates)
    except cb.BindingError as exc:
        raise AnalysisError(f"Stress so far: {client_message(exc)}") from None
    if lines:
        raise AnalysisError("Stress so far: " + "; ".join(lines))
    reg = regression_values(phase_rows(rows, phase))
    by_id = {n.get("id"): n for n in g.get("nodes") or []}
    return {nid: {"data": (by_id.get(nid) or {}).get("data") or {}, "given": dict(past[nid]),
                  "covs": {**((c or {}).get(nid) or {}), **(reg.get(nid) or {})}} for nid in past}


def _later(rows: list, age: float) -> list:
    return [{**r, "t": float(r.get("t") or 0.0) + age} for r in rows]


def with_past(graph: dict, covs: dict, current_state: Optional[dict], bound: dict,
              labels: dict) -> tuple[dict, dict, list[dict], list[str]]:
    """``graph`` and ``covs`` (from :func:`combine`) with each aged block given a stress so far run at
    it from 0 to its age, then at the phases' values (its schedule moved on by its age, as
    :func:`from_ages` moves it). ``(graph, covs, applied: [{block, label, age, values}], left out:
    the blocks given one with no age, which start new)``. Raises AnalysisError for a block whose kind
    can't take one."""
    ages, left = {}, []
    for nid in bound:
        v = (current_state or {}).get(nid) or {}
        try:
            age = float(v.get("age") or 0.0)
        except (TypeError, ValueError):
            age = 0.0
        if age > 0 and not v.get("failed"):
            ages[nid] = age
        else:
            left.append(labels.get(nid, nid))
    if not ages:
        return graph, covs, [], left
    covs = dict(covs or {})
    nodes, applied = [], []
    for n in graph.get("nodes") or []:
        nid = n.get("id")
        if nid not in ages:
            nodes.append(n)
            continue
        age, label = ages[nid], labels.get(nid, nid)
        data = dict(n.get("data") or {})
        model = data.get("model") or {}
        then = bound[nid]["data"].get("model") or {}
        if model.get("kind") == "alt_stress":
            if then.get("kind") != "alt_stress":
                raise AnalysisError(f"{label}: its stress so far didn't give an accelerated life stress.")
            steps = model.get("steps") or [{"t": 0.0, "stress": model.get("stress")}]
            data["model"] = {**model, "steps": [{"t": 0.0, "stress": then.get("stress")}, *_later(steps, age)]}
        elif model.get("kind") == "regression":
            now = dict(covs.get(nid) or {})
            was = dict(bound[nid]["covs"] or {})
            schedules = dict(data.get("covariate_schedules") or {})
            for key in sorted(set(now) | set(was) | set(schedules)):
                spec = schedules.get(key)
                if spec is not None and (not isinstance(spec, dict) or "table" not in spec or spec.get("period")):
                    raise AnalysisError(f"{label}: {key} follows a schedule that repeats or is a formula, so a stress "
                                        "so far can't be put before it. Give it a table of values instead.")
                table = list(spec["table"]) if spec else [{"t": 0.0, "value": now.get(key)}]
                start = was.get(key, table[0].get("value") if table else None)
                rows_ = [{"t": 0.0, "value": start}, *_later(table, age)]
                if len({json.dumps(r.get("value"), default=str) for r in rows_}) > 1:
                    schedules[key] = {**(spec or {}), "table": rows_}
            data["covariate_schedules"] = schedules
            data[rbd_tvc.MISSION_STEPS] = True
            covs[nid] = {**now, **was}
        elif model.get("kind") == "phase_rates" or model.get("distribution_id") == "exponential":
            pass  # a constant rate has no memory: the past makes no difference
        elif not _same(model, then):
            raise AnalysisError(f"{label}: this kind of block can't take a stress so far (it's for accelerated "
                                "life and covariate blocks).")
        applied.append({"block": nid, "label": label, "age": age, "values": dict(bound[nid].get("given") or {})})
        nodes.append({**n, "data": data})
    return {**graph, "nodes": nodes}, covs, applied, left


def past_note(applied: list[dict], left: list[str], unit: str) -> list[str]:
    """What the stress so far did, in words: labelled values, never a reading of the outcome."""
    from backend.services.strategy import fmt_num

    out = []
    if applied:
        parts = []
        for a in applied:
            vals = ", ".join(f"{k} {fmt_num(v) if isinstance(v, (int, float)) else v}" for k, v in a["values"].items())
            parts.append(f"{a['label']} ({vals} over its {fmt_num(a['age'])} {unit or 'units'})")
        out.append("Stress so far, before the mission: " + "; ".join(parts) + ". The phases' values apply from the "
                   "mission's start.")
    if left:
        out.append(f"Stress so far left out for {', '.join(left)}: no age, so it starts new.")
    return out


def needs_message(needs: list[dict]) -> str:
    """'Set the covariates these blocks need first: Take-off: Pump A needs Temperature (…).'"""
    parts = [f"{n['phase']}: {'; '.join(n['lines'])}" for n in needs]
    return "Set the covariates these blocks need first: " + " · ".join(parts) + "."


def analyze(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
            inputs_for: Optional[Callable[[dict], list]] = None, weakest: bool = True,
            current_state: Optional[dict] = None, age_now: Optional[dict] = None) -> dict:
    """A mission over ``graph`` (:func:`_analyze`). A mission flown on a plain life model starts at
    its stored starting age (``age_now``: the fitted item's age now, for a mission started "now"),
    unless ``current_state`` is given, and adds its 90% one-sided lower bound (``lower_bound``) and
    ``start`` (what age it flew from)."""
    start = None
    if is_simple(graph):
        if current_state is None:
            current_state, start = start_state(graph, age_now)
        else:
            node = simple_block(graph)
            age = float(((current_state or {}).get(node["id"]) or {}).get("age") or 0.0)
            start = {"basis": "given", "age": age}
    out = _analyze(db, owner_id, graph, phases, covariates, inputs_for, weakest, current_state)
    if start is None:
        return out
    out["start"] = start
    # One block, no covariates: the RBD notes about blocks, stresses and "As of now" say nothing here.
    out["notes"] = [start["note"]] if start.get("note") else []
    if out.get("reliability") is not None and out.get("method") == "exact" \
            and not ((current_state or {}).get(simple_block(graph)["id"]) or {}).get("failed"):
        out.pop("interval", None)
        out.update(simple_bound(db, owner_id, graph, float(out.get("duration") or 0.0), float(start["age"])))
    return out


def bind(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
         inputs_for: Optional[Callable[[dict], list]] = None) -> dict:
    """A mission's phases with their covariates bound to the blocks: {phases (clean), starts (each
    phase's start on the mission's clock), gap (how many phases, from the first, have every value
    they need), needs (what the rest wait for), bound / covs / step_starts (each step's bound
    diagram, its covariates and its start, for :func:`combine`)}. The one binding the chance of
    completing and the mission's other answers (mission_answers.py) both use. Raises AnalysisError."""
    try:
        clean = rbd_phases.parse_phases(phases or [])
    except rbd_phases.PhaseError as exc:
        raise AnalysisError(f"The mission's phases can't be read: {exc}") from None
    if not clean:
        raise AnalysisError("The mission has no phases yet. Add its phases, each with a name and a duration.")
    graph = rbd_phases.mission_graph(graph)  # a repairable diagram's next mission: no repairs during it
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    rows = gather(graph, inputs_for)["rows"]
    starts, t = [], 0.0
    for p in clean:
        starts.append(t)
        t += float(p["duration"])
    # Each phase as its steps (#372): a covariate given a schedule over the phase splits it into steps
    # of one value each, bound one by one; their changes are then on the mission's clock (combine).
    bound, covs, step_starts, needs = [], [], [], []
    gap = 0
    for p, start in zip(clean, starts):
        got, lines = [], None
        for offset, flat in flat_steps(p):
            g, c, lines = cb.bind_graph(phase_graph(graph, flat, rows), inputs_for, covariates)
            reg = regression_values(phase_rows(rows, flat))
            if reg:
                c = dict(c or {})
                for nid, vals in reg.items():
                    c[nid] = {**(c.get(nid) or {}), **vals}
            if lines:
                break
            got.append((g, c, start + offset))
        if lines:
            needs.append({"phase": p["name"], "lines": lines})
        if needs:
            continue
        gap += 1
        for g, c, at in got:
            bound.append(g)
            covs.append(c)
            step_starts.append(at)
    return {"phases": clean, "starts": starts, "gap": gap, "needs": needs, "bound": bound, "covs": covs,
            "step_starts": step_starts}


def _analyze(db, owner_id, graph: dict, phases, covariates: Optional[dict] = None,
             inputs_for: Optional[Callable[[dict], list]] = None, weakest: bool = True,
             current_state: Optional[dict] = None) -> dict:
    """A mission over ``graph``: rbd_phases.analyze_phases's result (the chance of completing it,
    each phase's failure probability, reliability at its end and weakest block), its phases' values
    reaching the blocks. A phase still missing a value: the mission is worked out up to it,
    ``reliability`` is None and ``through`` says how far it got ({phase, reliability}), each waiting
    phase is a row with ``waiting`` true, and ``needs`` says which blocks need what in each phase."""
    from backend.services import rbds as rbds_service

    current_state, past = split_past(current_state)
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    got = bind(db, owner_id, graph, phases, covariates, inputs_for)
    clean, starts, gap, needs = got["phases"], got["starts"], got["gap"], got["needs"]
    bound, covs, step_starts = got["bound"], got["covs"], got["step_starts"]
    if gap == 0:
        return {"unit": (graph.get("unit") or "").strip(), "method": None, "reliability": None,
                "unreliability": None, "duration": duration(clean), "riskiest": None, "through": None,
                "phases": [_waiting(p, s) for p, s in zip(clean, starts)], "needs": needs, "notes": []}
    merged, merged_covs, varying = combine(bound, covs, step_starts)
    both = sorted({b for p in clean[:gap] for b in p.get("standby", [])} & varying)
    if both:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        raise AnalysisError(f"{', '.join(labels.get(b, b) for b in both)}: its covariates change from phase to phase, "
                            "so it can't also stand by in a phase. Set it Working or Not needed there, or give it the "
                            "same values in every phase.")
    own = sorted({b for p in clean[:gap] for b in (p.get("models") or {})} & varying)
    if own:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        raise AnalysisError(f"{', '.join(labels.get(b, b) for b in own)}: its covariates change from phase to phase, "
                            "so it can't also take a life model of a phase's own. Give it one or the other.")
    resolve_subsystem, resolve_model = rbds_service.resolvers(db, owner_id)
    applied, left = [], []
    if past:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in graph.get("nodes") or []}
        rows = gather(rbd_phases.mission_graph(graph), inputs_for)["rows"]
        bound_past = past_bound(rbd_phases.mission_graph(graph), clean[0], rows, inputs_for, covariates, past, labels)
        merged, merged_covs, applied, left = with_past(merged, merged_covs, current_state, bound_past, labels)
    merged, aged = from_ages(merged, varying, current_state, skip=frozenset(a["block"] for a in applied))
    out = rbd_phases.analyze_phases(merged, resolve_subsystem, resolve_model, merged_covs or None,
                                    phases=clean[:gap], varying=varying, weakest=weakest,
                                    current_state=current_state)
    if aged:
        out["notes"] = [*(out.get("notes") or []), AGED_VARYING_NOTE]
    if applied or left:
        out["notes"] = [*(out.get("notes") or []), *past_note(applied, left, (graph.get("unit") or "").strip())]
    if applied:
        out[PAST_KEY] = applied
    out["duration"] = duration(clean)
    if gap < len(clean):
        last = out["phases"][-1]
        out["through"] = {"phase": last["name"], "reliability": last["reliability_at_end"]}
        out["reliability"] = out["unreliability"] = out["riskiest"] = None
        out["without_placeholders"] = None
        out.pop("interval", None)
        out.pop("bound_note", None)
        out["phases"] += [_waiting(p, s) for p, s in zip(clean[gap:], starts[gap:])]
        out["needs"] = needs
    else:
        out["through"] = None
    # The chance each standby block starts, as counted: said on the result, never a silent 100%.
    starts_used = standby_starts(graph, clean[:gap])
    if starts_used:
        out["standby_starts"] = starts_used
        out["notes"] = [*(out.get("notes") or []), standby_note(starts_used)]
    warn = series_warning(graph)
    if warn:
        out["series_warning"] = warn
        out["notes"] = [warn, *(out.get("notes") or [])]
    wired = tree_wiring_note(graph)
    if wired:
        out["notes"] = [wired, *(out.get("notes") or [])]
    return out


def _waiting(phase: dict, start: float) -> dict:
    return {"name": phase["name"], "duration": phase["duration"], "start": start,
            "end": start + float(phase["duration"]), "waiting": True}


def counted_measures(graph: dict, mission: Optional[dict] = None) -> list[str]:
    """The measures besides time (landings, starts) a phase of this mission can count, as written:
    each block's model in a unit of another kind from the diagram's, a two-clock block's second clock
    (its starts), then any measure the mission's phases already count. The Explorer's phase editor
    shows a box for each, as the builder's does. (A one-shot block's demands are counted per block:
    :func:`one_shot_blocks`.)"""
    from backend.services import rbd_mission_clock
    from backend.services.rbd_analysis import _operating_base
    from backend.units import normalize_unit

    diagram = (graph or {}).get("unit")
    seen: dict[str, str] = {}
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") not in ("component", "series", "parallel"):
            continue
        model = (node.get("data") or {}).get("model")
        if node.get("type") == "component" and isinstance(model, dict) and model.get("kind") == "per_demand" \
                and model.get("demands_per"):
            # A one-shot block called on once per landing: each phase counts its landings.
            per = str(model["demands_per"]).strip()
            if per and normalize_unit(per) != normalize_unit(diagram):
                seen.setdefault(normalize_unit(per) or per.lower(), per[:1].upper() + per[1:])
            continue
        if node.get("type") == "component" and isinstance(model, dict) and model.get("kind") == "two_clock":
            # A life on two clocks (hours and starts): each phase counts its second clock.
            second = str(((model.get("clocks") or {}).get("second_word")) or "starts").strip()
            if second and normalize_unit(second) != normalize_unit(diagram):
                seen.setdefault(normalize_unit(second) or second.lower(), second[:1].upper() + second[1:])
            continue
        if not model_units.convertible_kind(model) or model.get("kind") in ("per_demand", "two_clock"):
            continue
        unit = str(model.get("unit") or "").strip()
        if not model_units.other_kind(unit, diagram) or _operating_base(unit) == normalize_unit(diagram):
            continue
        seen.setdefault(normalize_unit(unit), unit)
    for key, unit in rbd_mission_clock.counted_units((mission or {}).get("phases") or []).items():
        seen.setdefault(key, unit)
    return list(seen.values())


def one_shot_blocks(graph: dict) -> list[dict]:
    """The blocks a phase can count demands for: one-shot blocks (a chance per demand) called on a
    number of times, not at a rate. [{id, label}], in the diagram's order."""
    from backend.services import rbd_one_shot

    out = []
    for node in (graph or {}).get("nodes") or []:
        if not isinstance(node, dict) or node.get("type") != "component":
            continue
        data = node.get("data") or {}
        model = data.get("model")
        if rbd_one_shot.is_one_shot(model) and model.get("demand_rate") in (None, "") and not data.get("repeat_of"):
            out.append({"id": node.get("id"), "label": data.get("label") or node.get("id")})
    return out


# ---- a mission in full, for its pane and the tools --------------------------------------------

def detail(db, owner_id, graph: dict, mission: dict, inputs_for: Optional[Callable] = None) -> dict:
    """A mission with what its phases can set: {mission, unit, blocks (those a phase can do
    without; ``placeholder`` true for one with no model, a placeholder standing in), votes (vote nodes, the inputs feeding each and the count drawn), covariates (the rows
    of :func:`gather`), problems, phases: [{name, covariates: phase_rows, needs (block labels)}]}."""
    inputs_for = _inputs_cache(inputs_for or (lambda b: cb.inputs_of(b, db, owner_id)))
    got = gather(graph, inputs_for)
    nodes = (graph or {}).get("nodes") or []
    feeding: dict = {}
    for e in (graph or {}).get("edges") or []:
        feeding[e.get("target")] = feeding.get(e.get("target"), 0) + 1
    from backend.services import rbd_placeholders
    from backend.services import rbds as rbds_service

    # A sub-system whose blocks are all placeholders is a placeholder too (W2).
    held = rbd_placeholders.tally(graph or {}, rbds_service.resolvers(db, owner_id)[0])
    guessed = set(rbd_phases.placeholder_ids(graph or {})) | set(rbd_placeholders.all_placeholder_ids(held))
    blocks = [{"id": n.get("id"), "label": (n.get("data") or {}).get("label") or n.get("id"),
               "placeholder": n.get("id") in guessed}
              for n in nodes if n.get("type") not in ("input", "output", "knode")
              and not (n.get("data") or {}).get("repeat_of")]
    votes = [{"id": n.get("id"), "label": (n.get("data") or {}).get("label") or "Vote node",
              "n": max(int((n.get("data") or {}).get("n") or 1), 1), "inputs": feeding.get(n.get("id"), 0)}
             for n in nodes if n.get("type") == "knode"]
    phases = []
    for p in mission.get("phases") or []:
        rows = phase_rows(got["rows"], p)
        phases.append({"name": p["name"], "covariates": rows,
                       "needs": sorted({b for r in rows for b in r["missing"]})})
    return {"mission": mission, "unit": (graph or {}).get("unit") or "", "blocks": blocks, "votes": votes,
            "measures": counted_measures(graph or {}, mission), "one_shots": one_shot_blocks(graph or {}),
            "covariates": got["rows"], "problems": got["problems"], "phases": phases,
            "series_warning": series_warning(graph or {})}



# ---- what the Explorer's tree shows under each phase -------------------------------------------

#: A block's state in a phase, as its phase stores it (working is the default: no rule).
RULE_STATES = ("standby", "guaranteed", "not_needed")


def phase_rules(phase: dict, labels: dict) -> list[dict]:
    """A phase's node status rules: one per block not left Working, in the diagram's block order
    ({block, label, state, dormancy and start_probability (standby only)}); blocks no longer in the
    diagram are left out."""
    out = []
    dormancy = phase.get("dormancy") or {}
    starts = phase.get("start_probability") or {}
    states = {}
    for state in RULE_STATES:
        for b in phase.get(state) or []:
            states.setdefault(b, state)
    for b, label in labels.items():
        if b in states:
            row = {"block": b, "label": label, "state": states[b]}
            if states[b] == "standby":
                row["dormancy"] = float(dormancy.get(b) or 0.0)
                row["start_probability"] = float(starts.get(b, 1.0))
            out.append(row)
    return out


def tree_info(graph: dict, mission: dict, rows: list[dict]) -> dict:
    """What the tree hangs under a mission's phases: {blocks: [{id, label}] (those a rule can
    set), covariates: [{name, role, unit, kind, choices, feeds: [labels]}] (every covariate a life
    model of the diagram leaves open, the same list the builder sets), phase_settings: per phase
    {covariates: [{name, value (the phase's own, or None), used (what its blocks take when they
    agree), source, missing (labels of blocks with no value at all)}], rules: phase_rules,
    votes}}. Automatic: built from the diagram's models every time, never stored."""
    nodes = (graph or {}).get("nodes") or []
    labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id") for n in nodes
              if n.get("type") not in ("input", "output", "knode") and not (n.get("data") or {}).get("repeat_of")}
    covs = [{"name": r["name"], "role": r["role"], "unit": r["unit"], "kind": r["kind"], "choices": r.get("choices"),
             "feeds": [b["label"] for b in r["blocks"]]} for r in rows]
    settings = []
    for p in mission.get("phases") or []:
        got = []
        for r in phase_rows(rows, p):
            used = {json.dumps(b["used"], default=str) for b in r["blocks"] if b["used"] is not None}
            sources = {b["source"] for b in r["blocks"] if b["source"]}
            one = len(used) == 1
            got.append({"name": r["name"], "value": r["value"],
                        "used": next((b["used"] for b in r["blocks"] if b["used"] is not None), None) if one else None,
                        "source": next(iter(sources)) if len(sources) == 1 else ("mixed" if sources else None),
                        "missing": r["missing"]})
        settings.append({"covariates": got, "rules": phase_rules(p, labels), "votes": p.get("votes") or {}})
    return {"blocks": [{"id": k, "label": v} for k, v in labels.items()], "covariates": covs,
            "phase_settings": settings}


# ---- the missions on positions (the Explorer's Models tab, under the model each is flown on) ---------------------------------

def position_missions(m, db, owners, hidden=frozenset(), position_ids=None) -> list[dict]:
    """For each RBD linked to a position (its own, never a parent's): {position_id, link_id,
    in_use, rbd: {id, name, unit, repairable, network, mission_rbd} (None for one that's gone),
    missions: [summary]}; then each mission's own RBD (``mission_of``) as a row of its position
    with no link (``link_id`` None) and that one mission."""
    from backend.services import rbds as rbds_service

    from backend.maintenance import built_missions

    try:  # a built item's copies of its design's missions, made or brought up to date first (#967)
        built_missions.sync(m, db, owners, hidden, position_ids)
    except Exception:  # noqa: BLE001 - the missions as they are still list
        logging.getLogger(__name__).exception("Couldn't bring built items' design missions up to date")
    inputs_for = _inputs_cache(lambda b: cb.inputs_of(b, db, owners))

    def with_tree(graph, x, results) -> dict:
        out = summary(graph, x, results)
        try:
            out.update(tree_info(graph, x, gather(graph, inputs_for)["rows"]))
        except Exception:  # pragma: no cover - a diagram the tree can't read still lists its missions
            pass
        return out

    def brief(rbd, graph) -> dict:
        owner = mission_of(graph) or {}
        # from_rbd, on_link, built_from: the model a mission's own RBD was started from, so the
        # Explorer shows the mission under that model's row (Models tab).
        return {"id": rbd.id, "name": rbd.name, "unit": graph.get("unit") or "",
                "repairable": bool(graph.get("repairable")), "network": bool(graph.get("network")),
                "mission_rbd": bool(owner), "from_rbd": owner.get("from_rbd"), "on_link": owner.get("on_link"),
                "built_from": owner.get("built_from")}

    out = []
    for link in m.all_position_models(position_ids):
        if link.get("model_type") != "rbd":
            continue
        rbd = rbds_service.get_rbd(db, link.get("model_id"), owners) if link.get("model_id") else None
        row = {"position_id": link["position_id"], "link_id": link["id"], "in_use": bool(link.get("in_use")),
               "rbd": None, "missions": []}
        if rbd is not None and rbd.id not in hidden:
            graph = rbd.graph or {}
            doc = db.rbds.find_one({"_id": rbd.id}, {"mission_results": 1}) or {}
            row["rbd"] = brief(rbd, graph)
            row["missions"] = [with_tree(graph, x, doc.get("mission_results") or {}) for x in missions_of(graph)]
        out.append(row)
    live = {p["id"] for p in m.s.nodes(m.org, "Position") if not p.get("retired")}
    wanted = live & set(position_ids) if position_ids is not None else live
    if not wanted:
        return out
    from backend.services.access import owner_in

    from backend.maintenance import position_models as pm

    query = {"graph.mission_of.position_id": {"$in": sorted(wanted)}, "owner_id": {"$in": owner_in(owners)}}
    fresh: dict = {}  # what a mission built from a position would be built as now, once per position
    for doc in db.rbds.find(query).sort("created_at", 1):
        if doc["_id"] in hidden:
            continue
        rbd = rbds_service.get_rbd(db, doc["_id"], owners)
        if rbd is None:
            continue
        graph = rbd.graph or {}
        missions = [with_tree(graph, x, doc.get("mission_results") or {}) for x in missions_of(graph)]
        owner = mission_of(graph) or {}
        key = (owner.get("position_id"), owner.get("built_from"), owner.get("on_link"))
        if key not in fresh:
            fresh[key] = pm._fresh_mission_graph(m, db, owners, hidden, graph)
        stale = pm.mission_out_of_date(m, db, owners, hidden, graph, fresh[key]) if fresh[key] else None
        if stale:
            for x in missions:
                mark_out_of_date(x, stale)
        out.append({"position_id": owner["position_id"], "link_id": None, "in_use": False,
                    "rbd": brief(rbd, graph), "missions": missions})
    return out


def mark_out_of_date(payload: dict, stale: dict, key: str = "result") -> dict:
    """A mission's summary, result or answers when a position's model in use changed since it was
    built (position_models.mission_out_of_date): ``out_of_date`` said, and no figure called exact
    (its method reads "out_of_date") until it's refreshed."""
    payload["out_of_date"] = stale
    got = payload.get(key)
    if isinstance(got, dict) and got.get("method"):
        got["method"] = "out_of_date"
    if key is None and payload.get("method"):
        payload["method"] = "out_of_date"
    return payload


def own_missions(m, db, owners, position_id: str) -> list[dict]:
    """The missions on one position (every RBD of its own, and each mission's own RBD), as
    summaries: for naming a new one."""
    return [x for row in position_missions(m, db, owners, position_ids=[position_id]) for x in row["missions"]]
