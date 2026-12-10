"""Stress that changes over time: a covariate that follows a schedule within a phase, and an aged
block's stress so far (what it ran at before the mission, joined to the mission's own steps).
"""

from __future__ import annotations

import json
from typing import Optional

from backend.services import covariate_binding as cb
from backend.services import rbd_tvc
from backend.services.rbd_analysis import AnalysisError
from backend.errors import client_message
from backend.services.rbd.missions.covariates import (_same, phase_graph, phase_rows,
                                                      regression_values)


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
