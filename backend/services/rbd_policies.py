"""Diagram-level settings of a repairable RBD on RePyability (#156,
#157): repair crews, maintenance groups, standby groups, and the PFDavg and
SIL band of a safety function.

Graph format (all optional; a diagram without any of them is built exactly as
before)::

    graph["repair_crews"] = {"crews": 2}       # at most 2 jobs at once (#89, #90)
    graph["maintenance_groups"] = {            # opportunistic maintenance (#108)
        "north pumps": {"setup_cost": 2000,    #   charged once per group stop
                        "system_down": false}, #   every system outage is a stop
    }
    graph["safety_function"] = true            # report PFDavg and its SIL band
    graph["target_sil"] = 2                    #   (optional) the SIL it must meet

    # A standby node in a repairable diagram (#91): a duty unit plus spares,
    # identical units each repaired on its own (a job for the crews).
    node.data = {"model": {...}, "repair": {...}, "spares": 2,
                 "dormancy": 0,                # 0 cold, 1 hot, between warm
                 "startProb": 0.98,            # cold: the switch succeeds
                 "repair_one_at_a_time": true, # its own repairer: one unit at a time
                 "costs": {...}, "crew_priority": 1}

Block fields (preventive, inspection, maintenance group, crew priority) are
in :mod:`backend.services.rbd_maintenance`.

RePyability gives a diagram one pool of crews: every component (and each
unit of a standby group) is a job for it, in order of ``crew_priority`` and
then of when it fell due. A standby group repaired one unit at a time is its
own sub-diagram with one crew, so it doesn't wait for the diagram's crews.
With the diagram's crews limited, such a diagram's expected events and cost
over a window are worked out (numerically) since RePyability 0.12 (#222,
its #162): 0.11 refused them, leaving only the simulation. The group's own
costs still stay out of the diagram's, so it takes none.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np

from backend.errors import client_message
from backend.services import rbd_maintenance as rm
from backend.services import repy_compat
from backend.method_labels import route_reason
from backend.services.rbd_analysis import AnalysisError, _f
from backend.optional import left_out

#: The most repair crews a diagram can name (more than any block count we draw).
MAX_CREWS = 1000
#: SIL bands for a low-demand safety function (IEC 61508-1 table 2):
#: (SIL, lowest PFDavg, highest PFDavg), the band including its lower end.
SIL_BANDS = ((4, 1e-5, 1e-4), (3, 1e-4, 1e-3), (2, 1e-3, 1e-2), (1, 1e-2, 1e-1))
GROUP_KEYS = ("setup_cost", "system_down")
_STANDBY_EXTRAS = ("preventive", "inspection", "maintenance_group", "repair_quality")


def _whole(value) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return int(x) if np.isfinite(x) and x == int(x) else None


# ---------------------------------------------------------------------------
# Repair crews (#156)
# ---------------------------------------------------------------------------
def repair_crews(graph: dict) -> Optional[int]:
    """The number of repair crews, or None for as many as are needed."""
    raw = graph.get("repair_crews")
    if isinstance(raw, dict):
        raw = raw.get("crews")
    if raw is None or raw is False or (isinstance(raw, str) and not raw.strip()):
        return None
    n = _whole(raw)
    if n is None or not 1 <= n <= MAX_CREWS:
        raise AnalysisError(
            "The number of repair crews must be a whole number, 1 or more (leave it blank for as "
            "many as are needed).")
    return n


# ---------------------------------------------------------------------------
# Maintenance groups (#108)
# ---------------------------------------------------------------------------
def group_options(graph: dict) -> dict:
    """The diagram's maintenance-group options, validated: ``{name:
    {"setup_cost": float, "system_down": bool}}``."""
    raw = graph.get("maintenance_groups")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise AnalysisError("The diagram's maintenance groups must be an object of group names.")
    out: dict[str, dict] = {}
    for name, options in raw.items():
        where = f"Maintenance group “{name}”"
        options = options or {}
        if not isinstance(options, dict):
            raise AnalysisError(f"{where}: its options must be an object (setup_cost, system_down).")
        unknown = set(options) - set(GROUP_KEYS)
        if unknown:
            raise AnalysisError(
                f"{where}: unknown option(s) {', '.join(sorted(map(str, unknown)))} — use "
                f"{', '.join(GROUP_KEYS)}.")
        setup = rm._number(options.get("setup_cost"), "set-up cost", str(name))
        down = options.get("system_down", False)
        if down is None:
            down = False
        if not isinstance(down, bool):
            raise AnalysisError(f"{where}: system_down must be true or false.")
        out[str(name).strip()] = {"setup_cost": setup or 0.0, "system_down": down}
    return out


def maintenance_groups(graph: dict, members: dict) -> Optional[dict]:
    """RePyability's ``maintenance_groups`` for the groups some block is in
    (``members``: group -> block ids); options for an empty group are left
    out, as the builder may keep a group whose blocks were removed."""
    options = group_options(graph)
    out = {name: options[name] for name in members if name in options}
    return out or None


# ---------------------------------------------------------------------------
# Standby groups (#156)
# ---------------------------------------------------------------------------
def _same_model(a: Optional[dict], b: Optional[dict]) -> bool:
    if not a or not b:
        return True
    if a.get("modelId") or b.get("modelId"):
        return a.get("modelId") == b.get("modelId")
    pa = {p.get("name"): p.get("value") for p in a.get("params") or []}
    pb = {p.get("name"): p.get("value") for p in b.get("params") or []}
    return a.get("distribution_id") == b.get("distribution_id") and pa == pb


def standby_errors(data: dict, label: str) -> list[str]:
    """What stops a standby node from being a repairable standby group."""
    errors = []
    spares = _whole(data.get("spares") if data.get("spares") is not None else 1)
    if spares is None or spares < 1:
        errors.append(f"“{label}”: a standby group needs a whole number of spares, 1 or more.")
    if data.get("instant_repair"):
        errors.append(
            f"“{label}”: a standby group's units need a repair time — repaired instantly, a spare "
            "would never be needed.")
    from backend.services.rbd_standby import own_units

    if not _same_model(data.get("model"), data.get("standbyModel")) or own_units(data):
        errors.append(
            f"“{label}”: in a repairable diagram a standby group's units are identical — remove the "
            "spares' and units' own non-repairable models (each unit fails and is repaired by the block's models).")
    for key in _STANDBY_EXTRAS:
        if data.get(key) not in (None, "", {}):
            what = {"preventive": "scheduled replacement", "inspection": "proof tests",
                    "maintenance_group": "a maintenance group", "repair_quality": "imperfect repair"}[key]
            errors.append(f"“{label}”: a standby group takes no {what} (as in RePyability).")
    if data.get("repair_one_at_a_time") and (data.get("costs") or {}):
        errors.append(
            f"“{label}”: a standby group repaired one unit at a time is its own sub-diagram, whose "
            "costs RePyability doesn't count in the diagram's — remove its costs, or let the "
            "diagram's repair crews repair it.")
    return errors


def standby_spec(data: dict, label: str, reliability, repair) -> dict:
    """The block's RePyability component spec as a standby group: ``1 +
    spares`` identical units, one operating."""
    from backend.services.rbd_analysis import _standby_dormancy

    errors = standby_errors(data, label)
    if errors:
        raise AnalysisError(errors[0])
    dormancy = _standby_dormancy(data, label)
    switching = 1.0
    if dormancy == 0.0 and data.get("startProb") not in (None, ""):
        switching = rm._probability(data.get("startProb"), "switch-in probability", label)
    from backend.services.rbd_standby import operating

    k = operating(data, label)  # k-of-n standby (#84): k units running
    spec: dict[str, Any] = {
        "reliability": reliability,
        "repairability": repair,
        "standby": {
            "units": k + _whole(data.get("spares") if data.get("spares") is not None else 1),
            "k": k,
            "dormancy_factor": dormancy,
            "switching_probability": switching,
        },
    }
    spec.update(rm.block_costs(data, label))
    priority = rm.crew_priority(data, label)
    if priority is not None:
        spec["priority"] = priority
    return spec


def standby_component(nid, data: dict, label: str, reliability, repair):
    """A standby node of a repairable diagram: the group's spec, or, repaired
    one unit at a time, a one-node sub-diagram with a single crew."""
    from repyability import RepairableRBD

    spec = standby_spec(data, label, reliability, repair)
    if not data.get("repair_one_at_a_time"):
        return spec
    spec.pop("priority", None)  # its own crew: no queue with the diagram's jobs
    return RepairableRBD([("in", nid), (nid, "out")], {nid: spec}, repair_crews=1)


# ---------------------------------------------------------------------------
# Safety functions: PFDavg and SIL (#136)
# ---------------------------------------------------------------------------
def target_sil(graph: dict) -> Optional[int]:
    raw = graph.get("target_sil")
    if raw in (None, "", False):
        return None
    n = _whole(raw)
    if n is None or not 1 <= n <= 4:
        raise AnalysisError("The target SIL must be 1, 2, 3 or 4.")
    return n


def sil_band(pfd: Optional[float]) -> Optional[int]:
    """The SIL a low-demand PFDavg falls in (4 also below its band), or None
    (PFDavg of 0.1 or more: no SIL)."""
    if pfd is None or not np.isfinite(pfd):
        return None
    for sil, low, high in SIL_BANDS:
        if pfd < high and (pfd >= low or sil == 4):
            return sil
    return None


def _route_basis(rbd) -> tuple[str, str]:
    try:
        route = rbd.analysis_routes()["mean_unavailability"]
        return route.route, route_reason(route)
    except Exception:  # noqa: BLE001
        left_out("rbd_policies._route_basis")
        return "exact", ""


def safety_summary(graph: dict, rbd, resolve_model, overrides: dict, steady, res,
                   t_sim: float) -> Optional[dict]:
    """PFDavg of a diagram marked as a safety function: its long-run
    unavailability (the mean over the proof-test cycle), with its common-cause
    groups (#136) where RePyability's chain covers them, and the SIL band.

    Since #226 ``rbd`` holds the groups wherever RePyability follows them in
    every figure, and the PFDavg is then its own; otherwise a twin built for
    the long run alone takes them where the long-run chain covers them (an
    as-of-now run, say, whose members start from a state)."""
    if not graph.get("safety_function"):
        return None
    from backend.services import rbd_analysis as ra

    groups = [g for g in graph.get("ccf_groups") or [] if len(g.get("members") or []) >= 2]
    out: dict[str, Any] = {"target_sil": target_sil(graph), "common_cause": None}
    pfd = basis = reason = None
    source = None  # the diagram the PFDavg came from, for its shares (#298)
    if groups:
        labels = {n.get("id"): (n.get("data") or {}).get("label") or n.get("id")
                  for n in graph.get("nodes") or []}
        note = None
        status = ra.common_cause_status(rbd) or {}
        try:
            twin = rbd if status.get("included") else ra._build_repairable_rbd(
                graph, resolve_model, with_ccf="long_run")[0]
            twin_status = ra.common_cause_status(twin) or {}
            if not twin_status.get("included"):
                note = twin_status.get("reason") or None
            else:
                with np.errstate(all="ignore"):
                    pfd = float(twin.mean_unavailability(**overrides))
                basis, reason = _route_basis(twin)
                source = twin
        except (NotImplementedError, ValueError, AnalysisError) as exc:
            pfd = None
            note = _named(client_message(exc), labels)
        out["common_cause"] = {"groups": len(groups), "included": pfd is not None, "note": note}
    if pfd is None and steady is not None:
        try:
            with np.errstate(all="ignore"):
                pfd = float(rbd.mean_unavailability(**overrides))
            basis, reason = _route_basis(rbd)
            source = rbd
        except (NotImplementedError, ValueError):
            pfd = None
    if pfd is None and res is not None and getattr(res, "n_simulations", 0) and t_sim:
        pfd = 1.0 - float(res.system_uptime) / (res.n_simulations * t_sim)
        basis, reason = "simulated", "The simulated window's mean unavailability."
    tested = rm.maintained_blocks(graph)
    tests = [(n.get("data") or {}).get("inspection") or {} for n in tested]
    out.update(
        pfd_avg=ra._f(pfd) if pfd is not None else None,
        basis=basis,
        reason=reason,
        sil=sil_band(pfd),
        proof_tested_blocks=sum(1 for t in tests if t),
        staggered=any(t.get("offset") not in (None, "", 0) for t in tests),
        imperfect_tests=any(t.get("coverage") not in (None, "") and float(t["coverage"]) < 1
                            for t in tests),
    )
    if out["target_sil"] is not None:
        out["meets_target"] = out["sil"] is not None and out["sil"] >= out["target_sil"]
    # The PFDavg (the library's unavailability) against the band's limit (#322).
    from backend.services import rbd_unavailability

    out["margin"] = rbd_unavailability.margin(out["pfd_avg"], out["target_sil"], out["sil"])
    # Hardware fault tolerance per subsystem, from the diagram's cut sets (architecture only).
    from backend.services import rbd_hft

    try:
        hft = rbd_hft.fault_tolerance(rbd, graph)
    except Exception:  # noqa: BLE001 - never lose the PFDavg
        left_out("rbd_policies.safety_summary")
        hft = None
    if hft:
        out["fault_tolerance"] = hft
    if source is not None and pfd is not None:
        # Each element's share of the PFDavg and of the dangerous failures (#298).
        from backend.services import rbd_safety_shares

        try:
            shares = rbd_safety_shares.pfd_shares(source, graph, overrides)
        except Exception:  # noqa: BLE001 - never lose the PFDavg
            left_out("rbd_policies.safety_summary#2")
            shares = None
        if shares:
            out["shares"] = shares
    return out


#: A safety function with no proof-tested block (#265): every failure is then
#: revealed (and repaired) at once, so the PFDavg is the plain unavailability.
NO_PROOF_TESTS = ("No proof tests configured: PFDavg assumes failures are revealed and repaired at once, which is "
                  "optimistic for a low-demand safety function. Add proof-test intervals to the blocks whose "
                  "failures stay hidden until tested.")
SIL_OPTIMISTIC = ("The SIL band is optimistic: with no proof tests the PFDavg leaves out the time a hidden failure "
                  "waits to be found.")


def proof_tested_labels(graph: dict) -> list[str]:
    """The labels of a diagram's blocks with proof tests (hidden failures)."""
    return [(n.get("data") or {}).get("label") or n.get("id") for n in rm.maintained_blocks(graph or {})
            if isinstance((n.get("data") or {}).get("inspection"), dict)]


def untested_labels(graph: dict) -> list[str]:
    """The labels of a safety function's blocks that add nothing to its PFDavg: no proof test, and
    repaired instantly, so a failure on one is never down. (A block that never fails is meant to add
    nothing, and one with a repair time adds that.)"""
    return [(n.get("data") or {}).get("label") or n.get("id") for n in (graph or {}).get("nodes") or []
            if n.get("type") in ("component", "series", "parallel") and _adds_nothing(n.get("data") or {})]


def _adds_nothing(data: dict) -> bool:
    return bool(data.get("instant_repair")) and not isinstance(data.get("inspection"), dict) \
        and not data.get("state") and not data.get("repeat_of")


def untested_message(labels: list[str]) -> str:
    """What a PFDavg leaves out when only some of its blocks are proof-tested, naming them."""
    names = ", ".join(f"“{x}”" for x in labels[:6]) + (f" and {len(labels) - 6} more" if len(labels) > 6 else "")
    one = len(labels) == 1
    return (f"{names} {'has' if one else 'have'} no proof test and {'is' if one else 'are'} repaired instantly, so "
            f"the PFDavg counts nothing for {'it' if one else 'them'}. Add a proof test, or a repair time if "
            f"{'its' if one else 'their'} failures show at once.")


def proof_test_note(graph: dict) -> Optional[str]:
    """One line on why A(t) saw-tooths (#265): it falls between proof tests as
    hidden failures build up and recovers at each test."""
    labels = proof_tested_labels(graph)
    if not labels:
        return None
    shown = ", ".join(f"“{x}”" for x in labels[:6]) + (f" and {len(labels) - 6} more" if len(labels) > 6 else "")
    return (f"A(t) oscillates with the proof-test cycle on {shown}: it falls between tests as hidden failures "
            "build up and recovers at each test; the long-run figures are its mean over the cycle.")


def safety_notes(graph: dict, payload: dict) -> dict:
    """An availability payload with what a safety function's figures need
    said beside them (#265), also on a result saved before:

    * no block proof-tested: ``NO_PROOF_TESTS`` in ``warnings`` and in
      ``safety.warning``, with ``safety.proof_tests: "none"`` and, when a
      band is given, ``safety.sil_optimistic`` and its note;
    * some blocks proof-tested and others neither tested nor ever down: ``untested_message`` in the
      same two places, with ``safety.untested`` (their labels) and the band flagged as above;
    * common-cause groups: ``safety.common_cause_included`` at the top of the
      safety summary;
    * any proof-tested block: ``proof_test_note`` (A(t) oscillates).

    Idempotent; a payload without ``safety`` only gets the proof-test note."""
    out = dict(payload)
    note = proof_test_note(graph)
    if note:
        out["proof_test_note"] = note
    safety = out.get("safety")
    if not isinstance(safety, dict):
        return out
    safety = dict(safety)
    if not proof_tested_labels(graph):
        safety["proof_tests"] = "none"
        safety["warning"] = NO_PROOF_TESTS
        if safety.get("sil") is not None:
            safety["sil_optimistic"] = True
            safety["sil_note"] = SIL_OPTIMISTIC
        warnings = list(out.get("warnings") or [])
        if NO_PROOF_TESTS not in warnings:
            out["warnings"] = [NO_PROOF_TESTS, *warnings]
    elif untested_labels(graph):
        said = untested_message(untested_labels(graph))
        safety["untested"] = untested_labels(graph)
        safety["warning"] = said
        if safety.get("sil") is not None:
            safety["sil_optimistic"] = True
            safety["sil_note"] = "The SIL band is optimistic: " + said
        warnings = list(out.get("warnings") or [])
        if said not in warnings:
            out["warnings"] = [said, *warnings]
    common = safety.get("common_cause")
    if isinstance(common, dict):
        # Lead the summary with it: is the PFDavg (and SIL) with common cause?
        safety = {"common_cause_included": bool(common.get("included")), **safety}
    out["safety"] = safety
    return out


def common_cause_note(graph: dict, result: dict) -> Optional[dict]:
    """Beside the availability figures, whether they take the diagram's
    common-cause groups in (#185, #226). None for a diagram without groups.

    Since #226 the analysis says so itself (``result["common_cause"]``, from
    :func:`rbd_analysis.common_cause_summary`): the groups are in every
    figure — the long run, the figures over time, the simulation and the
    costs — or, where RePyability refuses them, in none, with its reason
    (``note``). Left out of a safety function's figures, its PFDavg may still
    take them (the long-run chain alone): ``availability_with_common_cause``
    (1 − PFDavg) is then the long-run value with them.

    A result saved before #226 left the groups out of every availability
    figure: it says so, and that a new run takes them in."""
    groups = [g for g in (graph or {}).get("ccf_groups") or [] if len(g.get("members") or []) >= 2]
    if not groups:
        return None
    from backend.services import rbd_analysis as ra

    n = len(groups)
    them = f"{n} common-cause group{'s' if n != 1 else ''}"
    safety = (result or {}).get("safety") or {}
    ccf = safety.get("common_cause") or {}
    pfd = safety.get("pfd_avg")
    common = (result or {}).get("common_cause")
    if isinstance(common, dict) and "reason" in common:
        out: dict[str, Any] = {k: v for k, v in common.items() if k not in ("note", "availability_with_common_cause")}
        if out.get("included"):
            # In every figure, or every one but the exact failure frequency (#328).
            out["note"] = out.get("frequency_left_out")
            return out
        note = ra.common_cause_left_out(n, out.get("reason"), bool(safety and ccf.get("included")))
        if ccf.get("included") and pfd is not None:
            out["availability_with_common_cause"] = 1.0 - float(pfd)
            note += (f" With them, the long-run availability is {1.0 - float(pfd):.6g} (1 − PFDavg): quote that one "
                     "for the safety function.")
        out["note"] = note
        return out
    out = {"groups": n, "included": False}
    left_out = (f"This result was worked out before Reliafy followed common cause over time: its availability "
                f"figures leave out the diagram's {them}")
    if ccf.get("included") and pfd is not None:
        out["availability_with_common_cause"] = 1.0 - float(pfd)
        out["note"] = (f"{left_out}; safety.pfd_avg includes them. With them, the long-run availability is "
                       f"{1.0 - float(pfd):.6g} (1 − PFDavg): quote that one for the safety function. Run the "
                       "analysis again to take them into every figure.")
    else:
        out["note"] = (f"{left_out}. Run the analysis again to take them in; until then the figures are optimistic "
                       "by the groups' contribution.")
    return out


# ---------------------------------------------------------------------------
# How the long-run values are found, and the crews' share of the work
# ---------------------------------------------------------------------------
def averaged_over(rbd) -> Optional[str]:
    """What the exact long-run values are averaged over, where a block's chance of being up follows a calendar:
    ``"tests"`` with proof-tested blocks (RePyability works the diagram out at each moment of the test cycle and
    averages that: blocks tested together are down together more often than their own averages say),
    ``"calendar"`` with replacements at set times or on condition. None where each block's long-run availability
    is one number, and the diagram is worked out from those."""
    if rbd._inspection:
        return "tests"
    if any(schedule.policy in ("block", "condition") for schedule in rbd._preventive.values()):
        return "calendar"
    return None


def long_run_method(rbd, labels: dict) -> Optional[dict]:
    """How RePyability finds the long-run values (``analysis_routes``):
    exactly, numerically, by simulation or not at all, why, and the blocks
    that decide it."""
    try:
        route = rbd.analysis_routes()["mean_availability"]
    except Exception:  # noqa: BLE001
        left_out("rbd_policies.long_run_method")
        return None
    return {"route": route.route, "reason": _named(route_reason(route), labels),
            "blocks": [labels.get(n, str(n)) for n in route.nodes or ()]}


def _named(text: str, labels: dict) -> str:
    """RePyability's text with block ids replaced by their labels."""
    from backend.services.rbd_analysis import _component_message

    return _component_message(text, labels)


def crews_summary(rbd, graph: dict, labels: dict, gate_ids: set) -> Optional[dict]:
    """The repair crews and the jobs they share, for the result."""
    crews = rbd.repair_crews
    if crews is None:
        return None
    jobs = [k for k in repy_compat.crew_served(rbd) if getattr(k, "node", k) not in gate_ids]
    owners = {getattr(k, "node", k) for k in jobs}
    priority = {labels.get(n, str(n)): p for n, p in rbd._priority.items() if p}
    own = [labels.get(n["id"], n["id"]) for n in graph.get("nodes") or []
           if n.get("type") == "standby" and (n.get("data") or {}).get("repair_one_at_a_time")]
    return {"crews": crews, "jobs": len(jobs), "blocks": len(owners),
            "limited": crews < len(jobs), "priorities": priority, "own_repairer": own,
            **(_repair_work(rbd, jobs) if crews < len(jobs) else {})}


def _repair_work(rbd, jobs: list) -> dict:
    """The repair work that comes in with every block running: ``failures`` a time unit, and ``work``,
    the crews it would keep busy (each block's mean repair over its mean life, added up). More work than
    crews and the queue only empties because failed blocks can't fail again. {} when a mean isn't known,
    or for a standby group, whose spares don't all run."""
    failures = work = 0.0
    try:
        for key in jobs:
            if key not in rbd.components or key in rbd._standby:
                return {}
            part = rbd.components[key]
            life, repair = float(part.reliability.mean()), float(part.time_to_replace.mean())
            if not (life > 0 and repair >= 0 and math.isfinite(life + repair)):
                return {}
            failures += 1 / life
            work += repair / life
    except (AttributeError, NotImplementedError, TypeError, ValueError):
        return {}
    return {"failures": failures, "work": work}


def result_extras(rbd, graph: dict, resolve_model, labels: dict, gate_ids: set, overrides: dict,
                  steady, res, t_sim: float) -> dict:
    """What an availability result adds for #156/#157: how the long-run
    values were found, the repair crews, and a safety function's PFDavg."""
    out: dict[str, Any] = {}
    method = long_run_method(rbd, labels)
    if method is not None:
        out["long_run_method"] = method
        if method["route"] != "refused" and (over := averaged_over(rbd)):
            method["averaged_over"] = over
    crews = crews_summary(rbd, graph, labels, gate_ids)
    if crews is not None:
        out["repair_crews"] = crews
    safety = safety_summary(graph, rbd, resolve_model, overrides, steady, res, t_sim)
    if safety is not None:
        out["safety"] = safety
    renewals = getattr(res, "opportunistic_renewals", None) if res is not None else None
    if renewals and getattr(res, "n_simulations", 0):
        out["opportunistic_renewals"] = {
            labels.get(n, str(n)): _f(v / res.n_simulations) for n, v in renewals.items()}
    return out


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validation_errors(graph: dict) -> list[str]:
    """Problems with a repairable diagram's crews, groups, standby groups and
    safety settings (the Validate step reports them before Calculate)."""
    errors: list[str] = []
    for check in (repair_crews, group_options, target_sil):
        try:
            check(graph)
        except AnalysisError as exc:
            errors.append(client_message(exc))
    for node in graph.get("nodes") or []:
        if node.get("type") != "standby":
            continue
        data = node.get("data") or {}
        label = data.get("label") or node.get("id")
        errors.extend(standby_errors(data, label))
        try:
            rm.block_costs(data, label)
            rm.crew_priority(data, label)
        except AnalysisError as exc:
            errors.append(client_message(exc))
    return errors


def validation_warnings(graph: dict) -> list[str]:
    """Notes on settings that won't change the analysis as drawn."""
    warnings: list[str] = []
    try:
        options = group_options(graph)
    except AnalysisError:
        options = {}
    used = {(n.get("data") or {}).get("maintenance_group") for n in graph.get("nodes") or []}
    for name in options:
        if name not in used:
            warnings.append(f"Maintenance group “{name}” has no blocks, so its set-up cost is never charged.")
    # Common-cause groups (#226) are in every figure where RePyability follows
    # them; the Validate step says when it doesn't, and why
    # (rbd_analysis.common_cause_left_out).
    if graph.get("safety_function") and graph.get("repairable") and not proof_tested_labels(graph):
        warnings.append(NO_PROOF_TESTS)
    elif graph.get("safety_function") and graph.get("repairable") and untested_labels(graph):
        warnings.append(untested_message(untested_labels(graph)))
    return warnings
