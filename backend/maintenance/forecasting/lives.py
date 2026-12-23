"""The life models in use on a position and what its tasks do to them: the cost of a failure,
the lives and the failure modes they cover, the tasks that serve those modes, and the effect of
each task (a renewal, or a check with its P-F interval) in the life's unit."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np

from backend.maintenance import service as svc
from backend.maintenance.service import Maintenance
from backend.maintenance.forecasting.windows import _LIB_UNITS, _num
from backend.maintenance.forecasting.tasks import _lib_task


# ---- failures from the life models on positions -----------------------------------------------

def _cost_per_failure(m: Maintenance, pos: dict, mode_ids=None) -> tuple[float | None, str, dict]:
    """What a failure here costs, all in (repair plus downtime at its cost an hour), by the one rule
    (failure_costs.py: each figure the failure mode's own, else the position class's; a life for
    several modes the costliest): (per failure or None, where it comes from in words, the figures)."""
    c = m.failure_consequence(pos, mode_ids)
    return c["per_failure"], c["text"], c


def _lives_on(m: Maintenance, pos: dict) -> tuple[list[tuple[dict, list | None]], list[dict]]:
    """The lives forecast on a position: [(link view, the failure-mode ids it's for, or None for
    every failure of the position)], and the links left out ({link brief, reason}).

    A position's links that name failure modes of their own (a life for each mode) are
    forecast, one each, the modes failing independently; the position's whole-life model in
    use is then left out, so no failure is counted twice. Otherwise the model in use is."""
    views = m.position_models(pos["id"])
    own, covered, skipped = [], set(), []
    for v in reversed(views):  # the latest first
        # A degradation model on a failure mode: its time to the limit is that mode's life.
        if v.get("model_type") not in ("model", "degradation_model"):
            continue
        ids = [x["id"] for x in v.get("failure_modes") or [] if not x.get("gone")]
        if not ids:
            continue
        fresh = [i for i in ids if i not in covered]
        if not fresh:
            skipped.append({"link_id": v["id"], "name": v.get("name") or "", "model_type": v["model_type"],
                            "reason": "a later life on this position covers the same failure modes"})
            continue
        covered.update(fresh)
        own.append((v, fresh))
    if own:
        used = next((v for v in views if v.get("in_use")), None)
        if used and not any(v["id"] == used["id"] for v, _ in own) and used.get("model_type") == "model":
            skipped.append({"link_id": used["id"], "name": used.get("name") or "", "model_type": used["model_type"],
                            "reason": "left out: this position's failure modes have lives of their own, "
                                      "forecast instead (so no failure is counted twice)"})
        return list(reversed(own)), skipped
    link = m.in_use_link(pos["id"]) or class_link(m, pos["id"])
    return ([(link, None)] if link else []), skipped


def class_link(m: Maintenance, position_id: str) -> dict | None:
    """The position class's fitted model, as a link view, for a position with no model of its
    own: the model the Models tab shows for it (position's own, else the class's). Not attached:
    ``id`` is None and ``class_model`` names the class, so its out-of-date check is the class's."""
    try:
        cm = m.class_model_of(position_id)
    except (svc.NotFound, svc.Invalid):
        return None
    if not cm:
        return None
    return {"id": None, "role": "class", "model_type": "model", "model_id": cm["model_id"],
            "name": f"{cm['position_class']} class model", "source": {"class_key": cm["class_key"]},
            "class_model": {"position_class": cm["position_class"], "class_key": cm["class_key"]}}


def _lives_served(m: Maintenance, pos: dict, lives, served: set):
    """The lives a task's (or package's) forecast counts: a life for failure modes, those the tasks
    serve (just those modes); the position's whole life, when they serve any mode on it."""
    out = []
    for link, mode_ids in lives:
        if mode_ids is None:
            mine = [fm["id"] for fm in m._modes_on(pos["id"]) if fm["id"] in served]
            if mine:
                out.append((link, None))
        else:
            mine = [i for i in mode_ids if i in served]
            if mine:
                out.append((link, mine))
    return out


#: A task with no RCM outcome whose name starts with one of these is taken as a planned replacement.
REPLACING_WORDS = ("replace", "renew", "exchange")


def _replaces_by_name(task: dict) -> bool:
    words = str(task.get("name") or "").strip().lower().split()
    return bool(words) and words[0].strip(",.:;") in REPLACING_WORDS


def _mode_tasks(m: Maintenance, pos: dict, mode_ids) -> list[dict]:
    """The live tasks serving the failure modes (``mode_ids``, None: every mode on the
    position), each with its outcome in the mode's decision and the evidence behind it:
    [{task, outcome, evidence, mode}]."""
    modes = m._modes_on(pos["id"]) if mode_ids is None else [
        fm for fm in (m.s.node(m.org, i) for i in mode_ids)
        if fm and not fm.get("retired") and not fm.get("merged_into")]
    out = []
    for fm in modes:
        members = {o.get("task_id"): o for o in fm.get("outcomes") or [] if o.get("task_id")}
        for task in m.s.inn(m.org, fm["id"], "MITIGATES"):
            if task.get("label") != "Task" or task.get("retired"):
                continue
            member = members.get(task["id"]) or {}
            outcome = member.get("outcome") or fm.get("outcome") or task.get("outcome")
            assumed = False
            if outcome is None and _replaces_by_name(task):
                # No RCM decision says what it does: a task named "Replace …" on the mode is taken as
                # its planned replacement, and the forecast says so (MGR-J07: a 182-day seal change
                # left out gave 18.6 failures in 5 years for about 2.1).
                outcome, assumed = "fixed_interval", True
            evidence = member.get("evidence") or fm.get("evidence")
            out.append({"task": task, "outcome": outcome, "evidence": evidence, "mode": fm, "assumed": assumed})
    return sorted(out, key=lambda x: (x["task"].get("name") or "", x["task"]["id"], x["mode"]["id"]))


def _in_life_unit(value, unit, life_unit: str):
    """``value`` ``unit`` in the life's unit, when both are operating hours or both calendar
    time; None otherwise (they meet only through a duty, not counted here yet)."""
    task_unit = svc._norm_unit(unit) or "days"
    if task_unit == "hours" and life_unit == "hours":
        return float(value)
    if task_unit in svc.CALENDAR_UNITS and life_unit in svc.CALENDAR_UNITS:
        return float(value) * svc._DAYS_PER[task_unit] / svc._DAYS_PER[life_unit]
    return None


def _pf_of(fetch, evidence) -> tuple[float, str, float] | None:
    """The P-F interval an on-condition task's evidence gives (a saved P-F calculation):
    (P-F, its unit, the chance a check finds the warning), or None."""
    if not evidence or evidence.get("type") != "strategy_analysis" or fetch is None:
        return None
    doc = fetch("strategy_analysis", evidence.get("id"))
    if doc is None or getattr(doc, "kind", "") != "on_condition_interval":
        return None
    inputs = dict(getattr(doc, "inputs", None) or {})
    try:
        pf = float(inputs.get("pf_interval"))
    except (TypeError, ValueError):
        return None
    try:
        p = float(inputs.get("detection_probability") or 1.0)
    except (TypeError, ValueError):
        p = 1.0
    if not pf > 0 or not 0 < p <= 1:
        return None
    return pf, svc._norm_unit(inputs.get("pf_unit")) or "days", p


def _task_effects(m: Maintenance, fetch, pos: dict, mode_ids, life_unit: str, usage, hours_map, start: date,
                  end: date) -> dict:
    """What the maintenance tasks do to a life (the RCM decisions of the modes it's for):
    {every, since_renewal, miss, credited [{task, effect}], not_credited [{task, reason}]}.

    * a fixed-interval task that leaves the item as new (the default) is a planned
      replacement at its interval (block replacement: done on its dates, failures or not);
      one that restores nothing (restores 0%) leaves the failures as they are; a partial
      restoration isn't counted yet;
    * an on-condition check with a P-F interval (its saved P-F calculation) finds the warning
      with RePyability's ``on_condition`` detection probability; the failures left are those
      it misses. With no P-F interval linked the check isn't counted;
    * failure-finding tests, redesigns and run to failure leave the failures as they are."""
    from repyability import on_condition

    credited, not_credited = [], []
    renew: list[tuple[float, dict]] = []
    named: set = set()
    miss = 1.0
    seen = set()
    for x in _mode_tasks(m, pos, mode_ids):
        task, outcome = x["task"], x["outcome"]
        key = (task["id"], outcome)
        if key in seen:
            continue
        seen.add(key)
        brief = {"id": task["id"], "name": task.get("name") or ""}
        if svc._on_event_only(task) or not task.get("interval"):
            continue
        if task.get("support"):
            # A supporting task keeps the item on its life (supporting.py): the life model already
            # assumes it, so it changes no failure while done as planned (forecast-rules 4.1).
            from backend.maintenance import supporting

            not_credited.append({"task": brief, "support": True,
                                 "reason": "it supports this life (keeps it on its life): the life model already "
                                           "assumes it, so the failures are as the model gives ("
                                           + supporting.impact_words(task["support"].get("impact")) + ")"})
            continue
        if outcome == "fixed_interval":
            from backend.maintenance import restoration as rs

            r = (task.get("restorations") or {}).get(x["mode"]["id"]) or task.get("restoration")
            assumed = False
            if r is None:
                r = rs.default_for(task)
                assumed = r is not None
            if r and r.get("kind") != "as_new":
                q = float(r.get("q") or 0.0)
                if q >= 1 - 1e-9:
                    why = ("it restores none of the item's age" + (" (assumed from its name: say what it leaves the "
                                                                    "item as if it does more)" if assumed else "")
                           + ", so the failures are as they would be without it")
                    not_credited.append({"task": brief, "reason": why, "fix": "effect"})
                else:
                    not_credited.append({"task": brief, "reason": "a partial restoration isn't counted in the "
                                                                  "forecast yet: its failures are as without it",
                                         "fix": "effect"})
                continue
            every = _in_life_unit(task["interval"], task["unit"], life_unit)
            if every is None:
                same = svc._norm_unit(task["unit"]) == life_unit
                not_credited.append({"task": brief, "reason": (
                    f"a replacement by {life_unit} isn't counted in the forecast yet, only one by operating hours or "
                    "calendar time: its failures are as without it" if same else
                    f"its interval is in {task['unit']} and the life in {life_unit}: not counted in the forecast yet")})
                continue
            renew.append((every, task))
            if x.get("assumed"):
                named.add(task["id"])
        elif outcome == "on_condition":
            pf = _pf_of(fetch, x["evidence"])
            if pf is None:
                not_credited.append({"task": brief, "reason": "no P-F interval linked (a saved P-F calculation as "
                                                              "its evidence), so the check isn't counted",
                                     "fix": "pf", "mode": {"id": x["mode"]["id"], "text": x["mode"].get("text") or ""}})
                continue
            tau = _in_life_unit(task["interval"], task["unit"], life_unit)
            pf_life = _in_life_unit(pf[0], pf[1], life_unit)
            if tau is None or pf_life is None:
                not_credited.append({"task": brief, "reason": f"its interval or P-F interval isn't in {life_unit}, "
                                                              "the life's unit: not counted in the forecast yet"})
                continue
            found = float(on_condition(pf_life, tau, onset_rate=1.0, detection_probability=pf[2])
                          .detection_probability)
            miss *= 1.0 - found
            credited.append({"task": brief, "effect": (
                f"a check every {_num(tau, 4):g} {life_unit} against a P-F interval of {_num(pf_life, 4):g} "
                f"{life_unit} finds {found:.0%} of warnings in time")})
        elif outcome == "failure_finding":
            not_credited.append({"task": brief, "reason": "a failure-finding test: it finds hidden failures, which "
                                                          "this forecast doesn't count yet"})
        else:
            not_credited.append({"task": brief, "reason": "it has no modelled effect on failures (not a replacement "
                                                          "or a check in its RCM decision)", "fix": "effect"})
    every = since = None
    resets, renew_task = False, None
    if renew:
        every, task = min(renew, key=lambda r: r[0])
        renew_task = task
        # Restart (the default for a task on its own): age replacement; keep: block replacement (restart.py).
        resets = m.task_on_replace(task)["value"] == "restart"
        for other_every, other in renew:
            if other is not task:
                not_credited.append({"task": {"id": other["id"], "name": other.get("name") or ""},
                                     "reason": "another replacement on these failure modes comes sooner"})
        # How far into its interval it is now: from the first date it falls due.
        found, why = _lib_task(m, task, hours_map, end)
        first_at = None
        if found is not None:
            lib, _view, _basis, first, by_use = found
            due = lib.due(start, end, usage=usage if by_use else None)
            if first:
                first_at = datetime.combine(max(date.fromisoformat(first), start), datetime.min.time())
            elif by_use and due.moments and due.moments[0] is not None:
                first_at = due.moments[0]
            elif due.done:
                first_at = datetime.combine(due.done[0], datetime.min.time())
        if first_at is None:
            # Not due before the horizon's end: no replacement inside it.
            not_credited.append({"task": {"id": task["id"], "name": task.get("name") or ""},
                                 "reason": "not due before the forecast ends"})
            every = None
        else:
            to_first = float(np.atleast_1d(usage.model_time([first_at], unit=_LIB_UNITS[life_unit]))[0])
            since = min(max(0.0, every - max(0.0, to_first)), every * (1 - 1e-9))
            credited.insert(0, {"task": {"id": task["id"], "name": task.get("name") or ""},
                                "effect": f"a planned replacement every {_num(every, 4):g} {life_unit} of "
                                          + ("age, restarting after a failure (age replacement)" if resets else
                                             "the schedule, kept after a failure (block replacement)")
                                          + ("; taken as a replacement from its name, as no RCM decision says what "
                                             "it does" if task["id"] in named else "")})
    return {"every": every, "since_renewal": since, "miss": miss, "credited": credited,
            "not_credited": not_credited, "resets": resets, "renew_task": renew_task if every is not None else None}
