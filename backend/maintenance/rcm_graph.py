"""Evidence checks for the RCM on the maintenance positions.

A failure mode's decision on the graph links the saved model or analysis that
justifies it (``evidence`` on the mode). The check is
``backend/maintenance/rcm_decisions.py`` ``resolve_decision``: done on every
read, never stored.
"""

from __future__ import annotations

from backend.optional import noted
from backend.maintenance import rcm_decisions
from backend.services import running_clock
from backend.units import HOURS_PER


def resolve(db, worksheet: dict, owner_id, hidden=frozenset(), m=None, rates: bool = True) -> dict:
    """``worksheet`` (Maintenance.rcm_worksheet or rcm_all) with each decision's
    evidence status, and a rollup per position and for the whole of it (as a
    study's). A position's rollup counts its own failure modes and those of every
    position inside it (a closed row on the RCM tab still says what's inside);
    its ``own`` holds its own modes' counts alone. Each rollup also has
    undecided, needs_review (decided against the rules) and state (the status
    chip: empty, to_decide, needs_review or all_decided).

    With ``m`` (the reader's Maintenance), each failure mode also says which failure
    rate its criticality uses (``rate_from``, :func:`with_rate`): the one typed on it
    (an override), else the position's own (its parts count or model in use), and
    each position its ``rate``; a position's FME(C)A summary is worked out again from
    them. rates=False leaves the failure rates out (they change no count in a rollup).

    The linked models and analyses are read in one query per kind first, not one each."""
    fetch = rcm_decisions.evidence_fetcher(db, owner_id, hidden)
    fetch.prefetch(_evidence_refs(worksheet["positions"]))
    total = rcm_decisions.blank_rollup()
    positions = []
    owns = []
    with_rates = m is not None and rates
    rates = _rates(m, db, owner_id, hidden, worksheet["positions"]) if with_rates else {}
    for p in worksheet["positions"]:
        rollup = rcm_decisions.blank_rollup()
        rate = rates.get(p["id"])

        def mode_out(mode: dict) -> dict:
            if with_rates:
                mode = with_rate(mode, rate)
            rollup["modes"] += 1
            decision = mode.get("decision")
            if not decision:
                return mode
            rollup["decided"] += 1
            if mode.get("needs_review"):
                rollup["needs_review"] += 1
            # On the reader's graph, running hours meet the task's calendar interval at the
            # position's duty (else all the time): running_clock.
            clock = running_clock.for_position(m, p["id"]) if m is not None else None
            resolved = rcm_decisions.resolve_decision(decision, fetch, clock, running_clock.for_built(m, p["id"]))
            changes = cost_changes(mode, decision, fetch)
            if changes:
                resolved = {**resolved, "cost_changed": changes}
            status = resolved.get("status")
            if status in rollup and status not in ("modes", "decided", "needs_review"):
                rollup[status] += 1
            return {**mode, "decision": {**decision, **resolved}}

        # A function's own modes (directly under it, no functional failure yet) count too.
        functions = [{**fn, "failures": [{**ff, "modes": [mode_out(m) for m in ff["modes"]]}
                                         for ff in fn["failures"]],
                      "modes": [mode_out(m) for m in fn.get("modes") or []]} for fn in p["functions"]]
        unassigned = [mode_out(m) for m in p["unassigned"]]
        for k, v in rollup.items():
            total[k] += v
        owns.append(rollup)
        row = {**p, "functions": functions, "unassigned": unassigned}
        if m is not None:
            from backend.maintenance import fmea

            views = [md for fn in functions for ff in fn["failures"] for md in ff["modes"]] + \
                [md for fn in functions for md in fn.get("modes") or []] + unassigned
            from backend.maintenance.position_rates import public

            row["rate"] = public(rate)
            if "fmea" in p:
                row["fmea"] = fmea.position_summary(views)
        positions.append(row)
    whole = [dict(r) for r in owns]
    at = {p["id"]: i for i, p in enumerate(positions)}
    for i, p in enumerate(positions):
        for j in _listed_above(positions, i, worksheet.get("parents"), at):
            for k, v in owns[i].items():
                whole[j][k] += v
    for i, p in enumerate(positions):
        p["rollup"] = {**rcm_decisions.finish_rollup(whole[i]), "own": rcm_decisions.finish_rollup(owns[i])}
    return {**worksheet, "positions": positions, "rollup": rcm_decisions.finish_rollup(total)}


def _evidence_refs(positions) -> list[tuple]:
    """(type, id) of every model or analysis the positions' decisions link."""
    refs = []
    for p in positions:
        modes = [md for fn in p.get("functions") or [] for ff in fn.get("failures") or [] for md in ff.get("modes") or []]
        modes += [md for fn in p.get("functions") or [] for md in fn.get("modes") or []]
        modes += p.get("unassigned") or []
        for mode in modes:
            decision = mode.get("decision") or {}
            for ev in [decision.get("evidence"), *[o.get("evidence") for o in decision.get("outcomes") or []
                                                   if isinstance(o, dict)]]:
                if isinstance(ev, dict) and isinstance(ev.get("type"), str) and isinstance(ev.get("id"), str):
                    refs.append((ev["type"], ev["id"]))
    return refs


def _rates(m, db, owner_id, hidden, rows) -> dict:
    """{position id: its failure rate (position_rates.position_rate) or None}, for the positions
    with failure modes."""
    from backend.maintenance import position_models, position_rates

    fetch = position_models.fetcher(db, owner_id, hidden)
    out = {}
    for p in rows:
        has = p.get("unassigned") or any(fn.get("modes") or any(ff.get("modes") for ff in fn.get("failures") or [])
                                         for fn in p.get("functions") or [])
        if not has:
            continue
        try:
            out[p["id"]] = position_rates.position_rate(m, db, owner_id, p["id"], fetch)
        except Exception:  # noqa: BLE001 - a rate that can't be read leaves the typed ones as they are
            noted("maintenance.rcm_graph._rates")
            out[p["id"]] = None
    return out


_PER_HOUR = HOURS_PER  # the one table (backend/units.py)


def _rate_in(rate: dict | None, unit_text: str, t) -> float | None:
    """The position's failure rate in the mode's time unit, over its operating time ``t``: the
    rate per operating hour for an hour; for a calendar unit, that at the position's hours a day.
    A rate that depends on time (a Weibull in use) is H(t) / t over ``t`` (None without one)."""
    from backend.services import running_clock
    from backend.units import normalize_unit

    if rate is None:
        return None
    unit = normalize_unit(unit_text) or ""
    if unit == "hour" or running_clock.is_running_hours(unit):
        per = 1.0
    elif unit in running_clock.CALENDAR_DAYS and rate.get("hours_per_day") is not None:
        per = running_clock.CALENDAR_DAYS[unit] * float(rate["hours_per_day"])
    else:
        per = _PER_HOUR.get(unit)
    if per is None:
        return None
    if rate.get("cum_hazard") is not None:
        try:
            t = float(t)
        except (TypeError, ValueError):
            return None
        h = rate["cum_hazard"](t * per) if t > 0 else None
        return h / t if h is not None else None
    return rate["per_hour"] * per if rate.get("per_hour") is not None else None


def with_rate(mode: dict, rate: dict | None) -> dict:
    """A failure mode with ``rate_from``: the failure rate its criticality uses and where it came
    from. A rate typed on the mode is kept, as an override, with the position's beside it
    (``position_rate``); with none typed, the position's rate (in the mode's time unit, hours
    unless set, per operating hour: a calendar unit at the position's duty) is used and Cm worked
    out from it. Nothing is stored."""
    from backend.maintenance import fmea
    from backend.units import normalize_unit

    unit_text = mode.get("time_unit") or "hours"
    theirs = _rate_in(rate, unit_text, mode.get("operating_time"))
    if mode.get("failure_rate") is not None:
        out = {"source": "typed", "value": mode["failure_rate"], "time_unit": unit_text}
        if theirs is not None:
            out.update({"position_rate": theirs, "position_source": rate["source"], "text": rate["text"]})
        return {**mode, "rate_from": out}
    if theirs is None:
        if rate is not None and rate.get("cum_hazard") is not None and normalize_unit(unit_text) in _PER_HOUR:
            # A rate that depends on time needs the time it's taken over.
            return {**mode, "cm_note": "The position's model in use gives a rate that changes with age: "
                                       "set the operating time to get its average over it."}
        if rate is not None:
            # The position has a rate, per hour, but the mode's time unit isn't one it can be put in
            # ("flights"): no Cm rather than a wrong one, and the way to get one.
            return {**mode, "cm_note": f"The position's rate is per hour and this mode's time unit, "
                                       f"\"{unit_text}\", isn't a unit of time it can be turned into: "
                                       f"type a rate per {unit_text} on the mode, or set its time unit to hours."}
        return mode
    cm = fmea.mode_criticality(mode.get("loss_probability"), mode.get("mode_ratio"), theirs, mode.get("operating_time"))
    return {**mode, "cm": cm, "rate_from": {"source": rate["source"], "value": theirs, "time_unit": unit_text,
                                            "text": rate["text"]}}


def _listed_above(positions: list[dict], i: int, parents, at: dict) -> list[int]:
    """The indexes of the listed positions above positions[i]: from ``parents``
    (rcm_all's {id: parent}), else from the depths of a worksheet read depth
    first (each position's parent is the last one before it a level up)."""
    out = []
    if parents is not None:
        seen = set()
        up = parents.get(positions[i]["id"])
        while up is not None and up not in seen:
            seen.add(up)
            if up in at:
                out.append(at[up])
            up = parents.get(up)
        return out
    depth = positions[i].get("depth") or 0
    for j in range(i - 1, -1, -1):
        d = positions[j].get("depth") or 0
        if d < depth:
            out.append(j)
            depth = d
            if d == 0:
                break
    return out


def mode_status(db, mode: dict, owner_id, hidden=frozenset(), m=None, position_id=None) -> dict:
    """One failure mode (Maintenance.rcm_mode) with its evidence status; with ``m`` and its
    ``position_id``, checked at that position's duty (running_clock)."""
    decision = mode.get("decision")
    if not decision:
        return mode
    fetch = rcm_decisions.evidence_fetcher(db, owner_id, hidden)
    if m is not None and not position_id and mode.get("id"):
        try:
            position_id = m._live_mode(mode["id"])[1]["id"]
        except Exception:  # noqa: BLE001 - a mode off any position: checked as off one
            noted("maintenance.rcm_graph.mode_status")
            position_id = None
    clock = running_clock.for_position(m, position_id) if m is not None and position_id else None
    built = running_clock.for_built(m, position_id) if clock is not None else None
    resolved = rcm_decisions.resolve_decision(decision, fetch, clock, built)
    changes = cost_changes(mode, decision, fetch)
    return {**mode, "decision": {**decision, **resolved, **({"cost_changed": changes} if changes else {})}}


def cost_changes(mode: dict, decision: dict, fetch) -> list[dict]:
    """Where a saved interval calculation linked as evidence used a task cost that the task no
    longer has (Nov 2026: the task's cost lives on the task, task_costs.py). The decision keeps
    its saved figures until the calculation is run again; this only says the cost has moved:
    [{task_id, task, used, now, analysis_id}]."""
    from backend.maintenance.task_costs import COST_INPUT, changed_since

    tasks = {t["id"]: t for t in mode.get("tasks") or []}
    pairs = [(decision.get("evidence"), decision.get("task_id"))]
    pairs += [(m.get("evidence"), m.get("task_id")) for m in decision.get("outcomes") or []]
    out, seen = [], set()
    for evidence, task_id in pairs:
        if not evidence or evidence.get("type") != "strategy_analysis" or not task_id:
            continue
        key = (evidence.get("id"), task_id)
        if key in seen or task_id not in tasks:
            continue
        seen.add(key)
        analysis = fetch("strategy_analysis", evidence.get("id"))
        field = COST_INPUT.get(getattr(analysis, "kind", None)) if analysis is not None else None
        if not field:
            continue
        used = (getattr(analysis, "inputs", None) or {}).get(field)
        now = (tasks[task_id].get("cost") or {}).get("amount")
        if changed_since(used, now):
            out.append({"task_id": task_id, "task": tasks[task_id].get("name"), "used": float(used),
                        "now": now, "analysis_id": evidence.get("id")})
    return out


def evidence_refs(decision) -> list[tuple[str, str]]:
    """The (collection, id) a decision links as evidence, for access.check_references."""
    from backend.services import access

    return access.refs_of_decision(decision)


# What an RCM still needs, as short lists (an agent's "which modes have no
# task?", the RCM tab's chips): from a resolved worksheet (resolve above).
GAPS_LIMIT = 200
_CHECK = ("contradicted", "inconclusive", "stale", *rcm_decisions.INTERVAL_DIFFERS)


def gaps(sheet: dict, limit: int = GAPS_LIMIT) -> dict:
    """Each list names the things by id with where they are: failure modes
    with no decision (undecided), with no task (no_task: every live mode with
    none, with its outcome, so a run-to-failure one shows as such), hidden
    ones with no failure-finding task, decisions whose evidence needs a look
    (contradicted, inconclusive or gone), decisions that break the decision
    rules (needs_review, with the advice saying why); failure modes directly under a
    function with no functional failure yet (no_functional_failure: an FMEA
    row the RCM hasn't finished); functions with no functional failure,
    performance standards no functional failure breaches, and functional
    failures with no failure modes and nothing linked below. At most
    ``limit`` rows a list (counts are always whole)."""
    lists: dict[str, list] = {k: [] for k in (
        "undecided", "no_task", "hidden_without_failure_finding", "evidence_to_check", "needs_review",
        "no_functional_failure", "functions_without_failure", "standards_without_failure", "functional_failures_empty")}

    def mode_row(mode, pos, ff, fn=None):
        d = mode.get("decision") or {}
        row = {"id": mode["id"], "text": mode["text"], "position": pos,
               "functional_failure": {"id": ff["id"], "text": ff["text"]} if ff else None,
               "hidden": mode.get("hidden"), "consequence": mode.get("consequence"), "outcome": d.get("outcome")}
        if fn is not None:
            lists["no_functional_failure"].append(row | {"function": fn})
        if not d:
            lists["undecided"].append(row)
        tasks = mode.get("tasks") or []
        if not tasks:
            lists["no_task"].append(row)
        if rcm_decisions.mode_consequence(mode)[0] and not any(t.get("outcome") == "failure_finding" for t in tasks):
            lists["hidden_without_failure_finding"].append(
                row | {"tasks": [{"id": t["id"], "name": t["name"], "outcome": t.get("outcome")} for t in tasks]})
        if d.get("status") in _CHECK:
            lists["evidence_to_check"].append(row | {"status": d["status"], "reason": d.get("reason") or d.get("summary")})
        if mode.get("needs_review"):
            lists["needs_review"].append(row | {"advice": mode.get("advice")})

    for p in sheet.get("positions") or []:
        pos = {"id": p["id"], "name": p["name"]}
        for fn in p.get("functions") or []:
            fn_ref = {"id": fn["id"], "text": fn["text"]}
            if not fn.get("failures"):
                lists["functions_without_failure"].append({**fn_ref, "position": pos})
            for mode in fn.get("modes") or []:  # directly under the function, no functional failure between
                mode_row(mode, pos, None, fn_ref)
            for st in fn.get("standards") or []:
                if not st.get("failures"):
                    lists["standards_without_failure"].append(
                        {"id": st["id"], "text": st["text"], "function": fn_ref, "position": pos})
            for ff in fn.get("failures") or []:
                if not ff.get("modes") and not ff.get("causes"):
                    lists["functional_failures_empty"].append(
                        {"id": ff["id"], "text": ff["text"], "function": fn_ref, "position": pos})
                for mode in ff.get("modes") or []:
                    mode_row(mode, pos, ff)
        for mode in p.get("unassigned") or []:
            mode_row(mode, pos, None)
    out: dict = {"counts": {k: len(v) for k, v in lists.items()},
                 "positions": len(sheet.get("positions") or []),
                 "modes": (sheet.get("rollup") or {}).get("modes", 0)}
    for k, v in lists.items():
        out[k] = v[:limit]
    if any(len(v) > limit for v in lists.values()):
        out["truncated"] = f"Each list shows at most {limit}: narrow it to a position (it and what's inside it)."
    return out
