"""The body of a repairable diagram's script: the blocks with their repairs and maintenance,
common-cause groups, start chances, and the ``main()`` that runs the availability figures.
"""

from __future__ import annotations

import json
from typing import Any, Optional

import numpy as np

from backend.optional import noted
from backend.services import (rbd_analysis, rbd_ccf, rbd_next_failure, rbd_repeats, rbd_sensitivity,
                              rbd_start_chance)
from backend.units import unit_in_text
from backend.services.rbd_analysis import planned_times
from backend.services.rbd.export.text import _lit, _num, _one_line
from backend.services.rbd.export.models import _beta_factor, _ccf_imports, _wrapped
from backend.services.rbd.export.script import _Script
from backend.services.rbd.export.sections import _edges_lines
from backend.services.rbd.export.nonrepairable import _capacity_lines, _pins


# ---------------------------------------------------------------------------
# Repairable (availability)
# ---------------------------------------------------------------------------
def _scheduled_life(script: _Script, data: dict, label: str, var: str) -> tuple[str, Optional[str]]:
    """``(life, schedule)`` variables for a repairable block on a covariate schedule (#372): the
    fitted regression model rebuilt from its parameters (``surv.from_dict``) and the schedule as
    the app lowers it (:func:`rbd_tvc.repairable_schedule`), so the script simulates what Reliafy
    does. A placeholder when the fit can't be read here."""
    from backend.services import rbd_tvc
    from backend.services.python_export import literal

    life_var = script.names.make(f"{var}_life")
    try:
        got = rbd_tvc.repairable_schedule(data, "component", label, script.resolve_model)
    except rbd_analysis.AnalysisError as exc:
        return script.missing(life_var, str(exc), label), None
    if got is None:
        return script.missing(life_var, (
            f"Block '{label}' uses a fitted covariate model on a schedule, which couldn't be read for this "
            "script. Fit it with SurPyval and give it with its StepSchedule as the component's "
            "'covariates'."), label), None
    model, schedule, notes = got
    try:
        saved = json.loads(model.to_json())
    except Exception:  # noqa: BLE001 - a model surpyval can't write
        noted("services.rbd.export.repairable._scheduled_life")
        return script.missing(life_var, (
            f"Block '{label}': its fitted covariate model can't be written out here. Fit it with SurPyval and "
            "give it with its StepSchedule as the component's 'covariates'."), label), None
    script.uses_surv = True
    L = script.lines
    paths = "; ".join(f"{n} = {rbd_tvc.describe(sp)}" for n, sp in (rbd_tvc.of_node(data) or {}).items())
    script.comment(f"{label}: life from a covariate model fitted in Reliafy (its parameters below), under a "
                   f"schedule on the diagram's clock - {paths}. A repaired or replaced unit carries on under the "
                   "load in force at that time (repairs reset its age, never the schedule).")
    for note in notes:
        script.comment(note)
    L.append(f"{life_var} = surv.from_dict(")
    L += ["    " + line for line in _wrapped(saved, "    ", 4)]
    L.append(")")
    sched_var = script.names.make(f"{var}_schedule")
    def edge(e: float) -> str:
        return repr(float(e)) if np.isfinite(e) else ("-np.inf" if e < 0 else "np.inf")

    edges = [edge(e) for e in np.asarray(schedule.edges, dtype=float)]
    rows = np.asarray(schedule.Z, dtype=float).tolist()
    L.append(f"{sched_var} = surv.StepSchedule(")
    L.append("    [")
    line = "       "
    for e in edges:
        if len(line) + len(e) + 2 > 79:
            L.append(line.rstrip())
            line = "       "
        line += f" {e},"
    L.append(line.rstrip())
    L.append("    ],")
    L += ["    " + ln for ln in _wrapped(rows, "    ", 4, 1)]
    L[-1] += ","
    L.append(f"    period={literal(None if schedule.period is None else float(schedule.period))},")
    L.append(")")
    return life_var, sched_var


def _repairable_body(script: _Script, graph, window=None) -> str:
    from backend.services import rbd_export_costs, rbd_maintenance

    L = script.lines
    L.append("# " + "-" * 75)
    L.append("# Blocks: each component fails by its non-repairable model and")
    L.append("# is restored by its repair-time model (a NonRepairable")
    L.append("# component in RePyability).")
    L.append("# " + "-" * 75)
    script.imports.update({"NodeState", "NonRepairable", "RepairableRBD"})
    nodes = graph.get("nodes") or []
    node_ids = {n.get("id") for n in nodes}
    edges = [
        (e["source"], e["target"])
        for e in graph.get("edges") or []
        if e.get("source") and e.get("target")
    ]
    comps: list[tuple[Any, str, str]] = []
    k: dict[Any, int] = {}
    working, broken = [], []
    for node in nodes:
        ntype = node.get("type")
        if ntype in ("input", "output"):
            continue
        nid = node.get("id")
        data = node.get("data") or {}
        label = _one_line(data.get("label") or nid)
        state = data.get("state")
        if state == "working":
            working.append(nid)
        elif state == "failed":
            broken.append(nid)
        pinned = state in ("working", "failed")
        if ntype == "knode":
            k[nid] = max(int(data.get("n") or 1), 1)
            if state == "failed":
                # A vote point pinned failed: a stand-in held broken.
                script.uses_stand_in = True
                comps.append((nid, "pinned_stand_in()", label))
                continue
            # A junction (RePyability 0.12): it never fails, is folded out of
            # every analysis, and can't be pinned.
            if state == "working":
                working.remove(nid)
            script.imports.add("PerfectReliability")
            comps.append((nid, "PerfectReliability", label))
            continue
        var = script.names.make(label)
        L.append("")
        if rbd_repeats.repeat_of(node) is not None:
            # As in Reliafy: availability analysis can't honour a repeated
            # block, so the script stops here rather than approximate it.
            script.missing(var, rbd_repeats.repairable_message(
                nodes, {nid: rbd_repeats.repeat_of(node)}), label)
            comps.append((nid, var, label))
            continue
        if ntype not in ("component", "standby"):
            script.missing(var, (
                f"Block '{label}' is a '{ntype}' block, which Reliafy doesn't "
                "support in repairable (availability) diagrams - use "
                "component and standby blocks (each with a non-repairable model and a "
                "repair time) and k-of-n gates."
            ), label)
            comps.append((nid, var, label))
            continue
        if pinned and not (data.get("model") and (data.get("repair") or data.get("instant_repair"))):
            script.uses_stand_in = True
            script.comment(
                f"{label}: pinned {state} in Reliafy with no life/repair "
                "model - the override fixes its state, so a never-failing "
                "stand-in is used."
            )
            L.append(f"{var} = pinned_stand_in()")
            comps.append((nid, var, label))
            continue
        schedule_var = None
        if (data.get("covariate_schedules") and ntype == "component"
                and (data.get("model") or {}).get("kind") == "regression"):
            # #372: the fitted regression model run under its covariate schedule on the diagram's clock.
            life, schedule_var = _scheduled_life(script, data, label, var)
        else:
            life = script.dist(data.get("model"), f"{label} (life)",
                               script.names.make(f"{var}_life"))
        repair_var = script.names.make(f"{var}_repair")
        if data.get("instant_repair"):
            repair = '"instant"'  # repaired in zero time: fails, never down
        elif not data.get("repair"):
            repair = script.missing(repair_var, (
                f"Block '{label}' has no repair-time distribution. Repairable "
                "diagrams need one on every component, e.g. "
                "surv.LogNormal.from_params([mu, sigma])."
            ), label)
        else:
            repair = script.dist(data.get("repair"), f"{label} (repair time)",
                                 repair_var)
        if ntype == "standby":
            # A duty unit plus spares, each repaired on its own (#156).
            rbd_export_costs.standby(script, nid, data, label, var, life, repair)
            comps.append((nid, var, label))
            continue
        if schedule_var is not None:
            if rbd_maintenance.has_extras(data):
                rbd_export_costs.component(script, data, label, var, life, repair)
                L.append(f'{var}["covariates"] = {schedule_var}')
            else:
                L.append(f"{var} = {{")
                L.append(f'    "reliability": {life},')
                L.append(f'    "repairability": {repair},')
                L.append(f'    "covariates": {schedule_var},')
                L.append("}")
            comps.append((nid, var, label))
            continue
        if rbd_maintenance.has_extras(data) or (data.get("model") or {}).get("kind") == "repairable":
            # Costs, instant repair, maintenance (#99/#100), a repairable model and its
            # replacement rule (#367): a component spec.
            rbd_export_costs.component(script, data, label, var, life, repair)
            comps.append((nid, var, label))
            continue
        line = f"{var} = NonRepairable({life}, {repair})"
        if len(line) > 79:
            line = f"{var} = NonRepairable(\n    {life},\n    {repair},\n)"
        L.append(line)
        comps.append((nid, var, label))

    horizon = window or rbd_analysis._availability_horizon(graph)

    out = list(L)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The diagram")
    out.append("# " + "-" * 75)
    out += _edges_lines(edges)
    out.append("")
    out.append("# Each block's repairable component.")
    out.append("COMPONENTS = {")
    for nid, expr, label in comps:
        out.append(f"    {_lit(nid)}: {expr},")
    out.append("}")
    out.append("")
    out.append("# k-out-of-n voting gates: how many incoming branches must work.")
    out.append("K = {" + ", ".join(f"{_lit(n)}: {v}" for n, v in k.items()) + "}")
    out.append("")
    out.append("LABELS = {")
    for nid, _, label in comps:
        out.append(f"    {_lit(nid)}: {_lit(label)},")
    out.append("}")
    out.append("")
    out += _pins({"working": working, "broken": broken})
    out.append("")
    groups = rbd_export_costs.diagram_lines(graph)
    if groups:
        out += groups
        out.append("")
    ccf = _repairable_ccf(graph, {nid for nid, _, _ in comps})
    io = []
    if "input" in node_ids:
        io.append("input_node='input'")
    if "output" in node_ids:
        io.append("output_node='output'")
    io += rbd_export_costs.rbd_kwargs(graph)
    io += _capacity_lines(graph, out)
    if ccf:
        # Common-cause groups (#226): followed over time, in every figure, or
        # left out of every figure where RePyability refuses them (main()).
        script.imports.update(_ccf_imports(ccf))
        out.append("# Common-cause groups (beta factor): each splits its members' failure rate")
        out.append("# between their own causes and a shared one that fails them together. As in")
        out.append("# Reliafy they are in every figure, or - where RePyability refuses them (a")
        out.append("# member whose life isn't exponential, limited repair crews, ...) - in none,")
        out.append("# and main() says why (see common_cause_refusal).")
        out.append("CCF_GROUPS = [")
        for members, beta, basis in ccf:
            out.append(f"    CCFGroup(members={members!r}, model={_beta_factor(beta, basis)}),")
        out.append("]")
        out.append("")
        out.append("")
        out.append("def build_rbd(ccf_groups=None):")
        out.append('    """The diagram, with these common-cause groups (None: without any)."""')
        out.append("    return RepairableRBD(\n        EDGES,\n        COMPONENTS,\n        k=K,\n"
                   + "".join(f"        {a},\n" for a in io) + "        ccf_groups=ccf_groups,\n    )")
        out.append("")
        out.append("")
        out.append("rbd = build_rbd(CCF_GROUPS)")
    else:
        out.append("rbd = RepairableRBD(\n    EDGES,\n    COMPONENTS,\n    k=K,\n"
                   + "".join(f"    {a},\n" for a in io) + ")")
    if graph.get("safety_function"):
        out.append("")
        out += rbd_export_costs.safety_constants(graph, "build_rbd(CCF_GROUPS)" if ccf else None)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The calculation")
    out.append("# " + "-" * 75)
    out.append(f"UNIT = {_lit(script.unit)}")
    out.append(f"UNIT_TEXT = {_lit(unit_in_text(script.unit))}  # the unit in sentences")
    if window:
        out.append("# The window the availability was last calculated over in Reliafy.")
    else:
        out.append("# Reliafy's default simulation length: 10x the largest "
                   "parameter in the")
        out.append("# diagram, long enough to reach steady state.")
    out.append(f"T_SIMULATION = {_num(horizon)}")
    out.append("# Reliafy runs the simulation to a precision target: antithetic "
               "pairs of")
    out.append("# histories, in batches of BATCH, until the confidence interval "
               "of the")
    out.append("# window's mean availability is within the tolerance (see "
               "availability_tolerance)")
    out.append("# or MAX_SIMS have run (Reliafy's limit comes from a time "
               "budget).")
    out.append(f"STOP_CONFIDENCE = {rbd_analysis._AVAIL_STOP_CONFIDENCE!r}  # the precision target's level")
    out.append(f"CONFIDENCE = {rbd_analysis._AVAIL_CONFIDENCE!r}  # the interval shown, as Reliafy's results")
    out.append(f"BATCH = {rbd_analysis._AVAIL_BATCH}")
    out.append(f"REL_TOLERANCE = {rbd_analysis._AVAIL_REL_TOLERANCE!r}")
    out.append(f"MAX_TOLERANCE = {rbd_analysis._AVAIL_MAX_TOLERANCE!r}")
    out.append(f"MIN_TOLERANCE = {rbd_analysis._AVAIL_MIN_TOLERANCE!r}")
    out.append('MAX_SIMS = int(os.environ.get("RELIAFY_MAX_SIMS", '
               f'"{rbd_analysis._AVAIL_SIMS}"))')
    out.append("# Set RELIAFY_N_SIMS to run exactly that many histories instead.")
    out.append('N_SIMS = int(os.environ.get("RELIAFY_N_SIMS") or 0)')
    out.append("")
    out.append("# The exact figures over time (no simulation) cover WINDOW, on "
               "Reliafy's grid:")
    out.append("# EXACT_POINTS evenly spaced times plus EXACT_EARLY_POINTS "
               "log-spaced ones near")
    out.append("# the start.")
    out.append("WINDOW = T_SIMULATION")
    out.append(f"EXACT_POINTS = {rbd_analysis.EXACT_POINTS}")
    out.append(f"EXACT_EARLY_POINTS = {rbd_analysis.EXACT_EARLY_POINTS}")
    planned = planned_times.planned_work(graph, None, script.resolve_model)
    out.append("# and the times around each planned stop, a short dip the others step over: (first, then "
               "every, takes)")
    out.append(f"MAX_STOPS = {planned_times.MAX_STOPS}")
    out.append(f"READ_AT = {planned_times.READ_AT!r}")
    out.append("PLANNED = [" + ", ".join(f"({_num(a)}, {_num(b)}, {_num(c)})" for a, b, c in planned) + "]")
    out.append("# The simulated window's mean availability (and cost) is "
               "reported exactly, as")
    out.append("# in Reliafy, for a diagram of up to EXACT_WINDOW_MEAN_MAX_BLOCKS "
               "blocks; above it")
    out.append("# Reliafy reports the simulated mean, and so does this script "
               "(see window_mean).")
    out.append(f"N_BLOCKS = {rbd_analysis.count_blocks(graph)}  "
               "# components and standby groups, as Reliafy counts them")
    out.append(f"EXACT_WINDOW_MEAN_MAX_BLOCKS = {rbd_analysis.EXACT_WINDOW_MEAN_MAX_BLOCKS}")
    out.append("# Start them from the blocks' current states instead of new, "
               "as Reliafy's")
    out.append('# "As of now": by block id, {"down": True, "since": <time into '
               'the repair>}')
    out.append('# or {"age": <time since new>}; blocks left out are new. '
               'For example')
    first = next((nid for nid, _, _ in comps if nid not in k and nid not in working and nid not in broken),
                 None)
    if first is not None:
        out.append(f'# STATE = {{{_lit(first)}: {{"down": True, "since": 2.0}}}}')
    out.append("# (As of now, Reliafy sizes its default window to the blocks' remaining")
    out.append("# life; set WINDOW to the window the app shows to match it exactly.)")
    out.append("STATE = {}")
    starts = _start_chances(graph)
    if starts:
        out.append("# Each block's chance of starting when the window starts with a demand, as")
        out.append("# Reliafy counts it: once, at the start of the window. A block that fails to")
        out.append("# start goes straight into repair; after any repair it is taken to start. A")
        out.append("# block down in STATE is in repair, so its chance doesn't apply. The window")
        out.append("# figures and the simulation are mixed over the start states (start_outcomes,")
        out.append("# StartChanceMix); the long-run figures don't depend on the start.")
        out.append("START_CHANCE = {" + ", ".join(f"{_lit(n)}: {p!r}" for n, p in starts.items()) + "}")
    if rbd_export_costs.uses_extras(graph):
        out += rbd_export_costs.pilot_constant() + rbd_export_costs.constants(graph)
    out.append("")
    out.append("")
    main = rbd_export_costs.main_source(_REPAIRABLE_MAIN, graph).strip("\n")
    if ccf:
        assert main.count(_MAIN_START) == 1 and main.count(_MAIN_RESULTS) == 1
        main = main.replace(_MAIN_START, _MAIN_START_CCF).replace(_MAIN_RESULTS, _MAIN_RESULTS_CCF)
    # As of now (#220, #221): the next failure's code, as the app runs it.
    helpers = (rbd_next_failure.export_source() + "\n\n" + _NEXT_FAILURE_REPORT.strip("\n") + "\n\n\n"
               + rbd_sensitivity.export_source() + "\n\n")
    if ccf:
        # Common cause in every figure or none, as the app decides (#226).
        helpers += "\n" + rbd_ccf.export_source() + "\n\n"
    if starts:
        # A block's start chance, mixed over the start states as the app does.
        helpers += "\n" + rbd_start_chance.export_source() + "\n\n" + _START_HELPER.strip("\n") + "\n\n\n"
        assert main.count(_MAIN_OVERRIDES) == 1
        main = main.replace(_MAIN_OVERRIDES, _MAIN_START_CHANCE + _MAIN_OVERRIDES, 1)
        if not ccf:
            main = main.replace("\ndef main():\n", "\ndef main():\n    global rbd\n", 1)
    out.append(main.replace("\ndef main():", "\n" + helpers + "\ndef main():", 1))
    return "\n".join(out)


_NEXT_FAILURE_REPORT = '''
def report_next_failure(overrides):
    """The time to the next system failure from STATE (simulated, as in
    Reliafy): its mean, the mean residual life (a lower bound while some
    histories haven't failed in the window), percentiles and causes."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    runs, antithetic, window, _, _ = next_failure_simulation(
        rbd, T_SIMULATION, {**overrides, "state": node_states()})
    times, causes, up_now = first_failures(runs)
    out = next_failure_summary(times, causes, up_now, window, antithetic, LABELS)
    bound = "at least " if out["mean_is_lower_bound"] else ""
    print(f"\\nNext system failure from now ({out['n_simulations']} histories over "
          f"{window:,.6g}{unit}):")
    if out["down_now"] > 0:
        print(f"  the system is down now in {out['down_now']:.0%} of them: "
              "their next failure is after it is restored")
    print(f"  mean time to it (mean residual life): {bound}{out['mean'] or 0:,.6g}{unit} "
          f"({out['confidence']:.0%} CI {out['mean_lower'] or 0:,.6g} to {out['mean_upper'] or 0:,.6g})")
    for key, value in out["percentiles"].items():
        print(f"  {key}: " + (f"{value:,.6g}{unit}" if value is not None else "after the window"))
    for row in out["causes"]:
        print(f"  caused by {row['label']}: {row['share']:.1%}")
    return {"from": "now", "method": "simulated", **out}
'''


def _start_chances(graph: dict) -> dict:
    """``{block id: chance it starts}`` for the blocks whose start chance counts (not pinned)."""
    try:
        return {b["id"]: b["chance"] for b in rbd_start_chance.blocks(graph) if not b["pinned"]}
    except rbd_start_chance.StartChanceError:
        return {}


_MAIN_OVERRIDES = '''    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
'''
_MAIN_START_CHANCE = '''    # Blocks that may not start at the window's start (START_CHANCE), as in Reliafy.
    rbd = with_start_chances(rbd)
'''
_START_HELPER = '''
def with_start_chances(plain):
    """The diagram with START_CHANCE: its window figures and simulation mixed
    over the start states (the blocks down in STATE are in repair, so theirs
    don't apply). The diagram itself when no chance counts."""
    chances = {node: p for node, p in START_CHANCE.items() if not STATE.get(node, {}).get("down")}
    outcomes = start_outcomes(chances)
    if len(outcomes) == 1 and not outcomes[0][1]:
        return plain
    print("Start chances, counted once at the start of the window: "
          + ", ".join(f"{LABELS.get(node, node)} {p:.4%}" for node, p in chances.items()))
    return StartChanceMix(plain, [
        (weight, {node: NodeState(alive=False, down_for=0.0) for node in failed})
        for weight, failed in outcomes
    ])
'''

# main() with common-cause groups (#226): in every figure, or in none.
_MAIN_START = '''
def main():
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
'''
_MAIN_START_CCF = '''
def main():
    global rbd
    # Common cause in every figure or in none, as in Reliafy: where
    # RePyability's chains or its simulation refuse a group (from STATE, with
    # the pins), the diagram is analysed without its groups, and says why.
    left_out = common_cause_refusal(rbd, WORKING_NODES, BROKEN_NODES, node_states())
    if left_out:
        print(f"Common-cause groups left out of every figure: {left_out}")
        rbd = build_rbd()
    common_cause = {"groups": len(CCF_GROUPS), "included": not left_out, "reason": left_out}
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
'''
_MAIN_RESULTS = '''        "exact": exact,
    }
'''
_MAIN_RESULTS_CCF = '''        "exact": exact,
        "common_cause": common_cause,
    }
'''


def _repairable_ccf(graph: dict, nodes: set) -> list:
    """``(members, beta, basis)`` of the common-cause groups Reliafy builds
    for a repairable diagram (as :func:`rbd_analysis._ccf_groups`; the basis
    doesn't change RePyability's chains)."""
    out = []
    for g in graph.get("ccf_groups") or []:
        members = list(dict.fromkeys(m for m in g.get("members") or [] if m in nodes))
        from backend.services import rbd_ccf_models

        beta = rbd_analysis._group_beta(g)
        if len(members) >= 2 and ((beta is not None and 0.0 < beta < 1.0) or rbd_ccf_models.is_shocks(g)):
            out.append((members, rbd_ccf_models.model_fields(g), rbd_analysis.ccf_basis(g, repairable=True)))
    return out


_REPAIRABLE_MAIN = '''
def show_or_save(fig, plt):
    """Save the plot beside this script; open a window only in an interactive
    run, so a run from a scheduler or a pipeline never waits on one."""
    png = os.path.splitext(os.path.abspath(__file__))[0] + ".png"
    fig.savefig(png, dpi=150, bbox_inches="tight")
    print(f"Plot saved to {png}")
    if sys.stdout.isatty() and plt.get_backend().lower() != "agg":
        plt.show()


def save_results(results):
    """Write the numbers to $RELIAFY_RESULTS_JSON, when it is set."""
    path = os.environ.get("RELIAFY_RESULTS_JSON")
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=2)


def availability_tolerance(unavailability):
    """The precision target for the window's mean availability, as in
    Reliafy: REL_TOLERANCE of the unavailability (of the availability, for a
    system that is mostly down), never looser than MAX_TOLERANCE."""
    if not np.isfinite(unavailability):
        return MAX_TOLERANCE
    scale = min(max(unavailability, 0.0), max(1.0 - unavailability, 0.0))
    return float(min(max(REL_TOLERANCE * scale, MIN_TOLERANCE), MAX_TOLERANCE))


def simulate(availability, tolerance, overrides):
    """The seeded availability simulation, in antithetic pairs: N_SIMS
    histories when set, else run to the tolerance."""
    # A plain simulation, as in Reliafy: RePyability's default intervals
    # are the exact mean's, with no error, so a run to the tolerance would
    # stop after one batch.
    # From the blocks' states now when STATE is set, as Reliafy's As of now.
    run = dict(t_simulation=T_SIMULATION, method="c", seed=1, antithetic=True,
               control_variate=False, conditional=False, state=node_states())
    if N_SIMS:
        return rbd.availability(mc_samples=N_SIMS + N_SIMS % 2, **run, **overrides)
    max_n = max(2, MAX_SIMS - MAX_SIMS % 2)
    batch = min(BATCH, max_n)
    sim = rbd.availability(mc_samples=batch, tolerance=tolerance, confidence=STOP_CONFIDENCE,
                           max_samples=max_n, **run, **overrides)
    # One batch that saw no system downtime has a zero-width interval: for a
    # system that does go down, that's a lack of evidence, not precision.
    if availability < 1.0 and not sim.system_downtime > 0 and sim.n_simulations < max_n:
        sim = rbd.availability(mc_samples=max_n, **run, **overrides)
    return sim


def node_states():
    """STATE as RePyability NodeStates (None: every block new)."""
    return {
        node: (NodeState(alive=False, down_for=float(s.get("since") or 0.0))
               if s.get("down") else NodeState(age=float(s.get("age") or 0.0)))
        for node, s in STATE.items()
    } or None


def window_mean(overrides, name):
    """``(value, basis)``: the simulated window's expected availability
    (``"mission_availability"``) or cost (``"expected_cost"``), exact where
    RePyability works it out (basis "exact" or "numerical"), as Reliafy
    reports it beside the simulation's interval; ``(None, "simulation")``
    otherwise."""
    if N_BLOCKS > EXACT_WINDOW_MEAN_MAX_BLOCKS:
        # Above EXACT_WINDOW_MEAN_MAX_BLOCKS blocks Reliafy doesn't compute
        # the window's exact mean with every run (it takes too long), so it
        # reports the simulated mean: this script does too, to match it.
        return None, "simulation"
    route = rbd.analysis_routes()[name].route
    if route not in ("exact", "numerical"):
        return None, "simulation"
    with np.errstate(all="ignore"):
        if name == "expected_cost":
            return float(rbd.expected_cost(T_SIMULATION, state=node_states(), **overrides).mean), route
        value = float(rbd.mission_availability(T_SIMULATION, state=node_states(), **overrides))
    return min(1.0, max(0.0, value)), route


def grid_times():
    """The times the availability curve is read at, as Reliafy reads them."""
    times = np.concatenate([
        np.linspace(0.0, WINDOW, EXACT_POINTS),
        np.geomspace(WINDOW * 1e-4, WINDOW * 0.05, EXACT_EARLY_POINTS),
    ])
    stops = sorted({(first + k * every, takes) for first, every, takes in PLANNED
                    for k in range(MAX_STOPS) if first + k * every <= WINDOW})[:MAX_STOPS]
    near = np.array([t for at, takes in stops
                     for t in (at * (1.0 - 1e-9), *(at + f * takes for f in READ_AT))])
    return np.unique(np.concatenate([times, near[near <= WINDOW]]))


def exact_over_window(overrides):
    """The availability over WINDOW, computed exactly with no simulation, as
    Reliafy's free figures: A(t) on the app's grid, the mission availability,
    and the expected system failures, outages, downtime and cost. None when
    RePyability's analysis_routes() has no exact route for this diagram."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    routes = rbd.analysis_routes()
    for name in ("point_availability", "expected_events"):
        if routes[name].route not in ("exact", "numerical"):
            print(f"\\nNo exact availability over time ({routes[name].route}): "
                  f"{routes[name].reason}")
            return None
    state = node_states()
    times = grid_times()
    try:
        with np.errstate(all="ignore"):
            curve = rbd.point_availability(times, state=state, **overrides)
            events = rbd.expected_events(WINDOW, state=state, **overrides)
            cost = None
            if rbd.has_costs and routes["expected_cost"].route in ("exact", "numerical"):
                cost = rbd.expected_cost(WINDOW, state=state, **overrides)
    except NotImplementedError as exc:
        print(f"\\nNo exact availability over time: {exc}")
        return None
    mission = 1.0 - events.system_downtime / WINDOW
    outages = events.system_failures + events.system_planned_outages
    start = "now" if state else "new"
    print(f"\\nExact over {WINDOW:,.6g}{unit} from {start} "
          f"({routes['point_availability'].route}, no simulation):")
    print(f"  mission availability: {mission:.6f}")
    print(f"  availability at the end: {curve[-1]:.6f} (lowest {curve.min():.6f})")
    print(f"  expected system failures: {events.system_failures:,.6g}")
    print(f"  expected outages (failures + planned): {outages:,.6g}")
    print(f"  expected downtime: {events.system_downtime:,.6g}{unit}")
    if cost is not None:
        print(f"  expected running cost: {cost.mean:,.6g}")
    return {
        "from": start,
        "window": WINDOW,
        "times": times.tolist(),
        "availability": np.asarray(curve, dtype=float).tolist(),
        "mission_availability": mission,
        "expected_failures": events.system_failures,
        "planned_outages": events.system_planned_outages,
        "expected_outages": outages,
        "downtime": events.system_downtime,
        "cost": None if cost is None else float(cost.mean),
    }


def no_stoppage_over_window(overrides):
    """The chance of no system failure (no stoppage) over WINDOW, from new or
    from STATE, with no simulation, as Reliafy's free figure: RePyability's
    first_failure_sf, exact for a series structure (any lives) or for
    exponential lives and repairs. None, with the reason, where only the
    simulation gives it."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    start = "now" if node_states() else "new"
    if overrides["working_nodes"] or overrides["broken_nodes"]:
        print("No exact chance of no stoppage: blocks are pinned working or failed.")
        return None
    route = rbd.analysis_routes()["first_failure_sf"]
    if route.route not in ("exact", "numerical"):
        print(f"No exact chance of no stoppage ({route.route}): {route.reason}")
        return None
    try:
        with np.errstate(all="ignore"):
            value = float(np.asarray(rbd.first_failure_sf(WINDOW, state=node_states())).reshape(-1)[0])
    except NotImplementedError as exc:
        print(f"No exact chance of no stoppage: {exc}")
        return None
    value = min(1.0, max(0.0, value))
    print(f"Chance of no stoppage over {WINDOW:,.6g}{unit} from {start} ({route.route}): {value:.6f}")
    # The calculator's Reliability view: the mean time to the first system failure, exact on the same route.
    try:
        with np.errstate(all="ignore"):
            mean = float(rbd.mean_time_to_first_failure(state=node_states()))
        print(f"Mean time to the first system failure from {start} ({route.route}): {mean:,.6g}{unit}")
    except (NotImplementedError, ArithmeticError, RuntimeError, ValueError) as exc:
        mean = None
        print(f"No exact mean time to the first system failure: {exc}")
    return {"from": start, "window": WINDOW, "value": value, "method": route.route,
            "mean_time_to_first_failure": mean}


def main():
    # Voting gates (the ids in K) are junctions: perfect, and never pinned.
    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    blocks = [n for n in LABELS if n not in K]  # voting gates aren't blocks

    # Exact long-run figures (independent blocks; Birnbaum/Vesely formula).
    with np.errstate(all="ignore"):
        availability = float(rbd.mean_availability(**overrides))
        mean_up = float(rbd.mean_up_time(**overrides))
        mean_down = float(rbd.mean_down_time(**overrides))
        frequency = float(rbd.system_failure_frequency(**overrides))
        birnbaum = rbd.birnbaum_importance(**overrides)
    print(f"Steady-state availability: {availability:.6f}")
    print(f"Unavailability: {1.0 - availability:.3e}")
    print(f"Mean up time: {mean_up:,.6g}{unit}")
    print(f"Mean down time: {mean_down:,.6g}{unit}")
    print(f"Failure frequency: {frequency:.6g} per unit time"
          + (f" ({UNIT})" if UNIT else ""))

    # Exact availability over the window, no simulation (as in Reliafy).
    exact = exact_over_window(overrides)

    # Monte-Carlo availability over time, seeded exactly as in Reliafy.
    tolerance = availability_tolerance(1.0 - availability)
    if N_SIMS:
        print(f"\\nSimulating {N_SIMS} histories of {T_SIMULATION:,.6g}{unit}...")
    else:
        print(f"\\nSimulating histories of {T_SIMULATION:,.6g}{unit} until the "
              f"window's mean availability is known to +/-{tolerance:.3g}...")
    sim = simulate(availability, tolerance, overrides)
    window = sim.mean_availability_interval(CONFIDENCE)
    print(f"  window mean availability: {window.estimate:.6f} "
          f"({CONFIDENCE:.0%} CI {window.lower:.6f} to {window.upper:.6f}, "
          f"{sim.n_simulations} histories)")
    # The window's mean, exact where RePyability works it out (as in
    # Reliafy); the interval above stays the simulation's.
    window_exact, window_basis = window_mean(overrides, "mission_availability")
    if window_exact is not None:
        print(f"  window mean availability ({window_basis}): {window_exact:.6f}")
    elif N_BLOCKS > EXACT_WINDOW_MEAN_MAX_BLOCKS:
        print(f"  (the simulated mean stands, as in Reliafy: {N_BLOCKS} blocks is more "
              f"than the {EXACT_WINDOW_MEAN_MAX_BLOCKS} its exact window mean is computed for)")
    print(f"  simulated mean up time: {sim.mean_up_time:,.6g}{unit}")
    print(f"  simulated mean down time: {sim.mean_down_time:,.6g}{unit}")
    print(f"  simulated failure frequency: {sim.failure_frequency:.6g}")

    node_availability = rbd.node_availability()
    # Share of system downtime, as on Reliafy's Block importance table: the
    # failure-oriented criticality, Birnbaum x block unavailability / system
    # unavailability, exact at the long-run availabilities (pinned blocks count
    # as always up or always down). The simulated split of summed block
    # downtime is a different measure, so it is kept apart and named as such.
    unavailability = 1.0 - availability
    block_downtime = {n: sim.node_downtime.get(n, 0.0) for n in blocks}
    total_block_downtime = sum(block_downtime.values()) or 1.0
    width = max([len(LABELS[n][:28]) for n in blocks] + [5])
    print("\\n  " + "Block".ljust(width) + f"{'Availability':>15}"
          f"{'Birnbaum':>12}{'Share of system downtime':>26}")
    per_block = {}
    for node in blocks:
        if node in WORKING_NODES:
            a_i = 1.0
        elif node in BROKEN_NODES:
            a_i = 0.0
        else:
            a_i = float(node_availability[node])
        b = float(birnbaum[node])
        share = b * (1.0 - a_i) / unavailability if unavailability > 0 and np.isfinite(b) else None
        per_block[node] = {
            "availability": node_availability[node],
            "birnbaum": b,
            "share_of_system_downtime": share,
            "simulated_share_of_block_downtime": block_downtime[node] / total_block_downtime,
        }
        shown = f"{share:>26.1%}" if share is not None else f"{'-':>26}"
        print("  " + LABELS[node][:28].ljust(width)
              + f"{node_availability[node]:>15.6f}"
              + f"{b:>12.4g}" + shown)
    print("  (Share of system downtime: Birnbaum x block unavailability / system "
          "unavailability, exact, long run.)")

    results = {
        "unit": UNIT,
        "steady_state_availability": availability,
        "mean_up_time": mean_up,
        "mean_down_time": mean_down,
        "failure_frequency": frequency,
        "t_simulation": T_SIMULATION,
        "n_simulations": int(sim.n_simulations),
        "precision": {
            "window_availability": window.estimate if window_exact is None else window_exact,
            "window_availability_basis": window_basis,
            "simulated_window_availability": window.estimate,
            "lower": window.lower,
            "upper": window.upper,
            "standard_error": window.standard_error,
            "tolerance": tolerance,
        },
        "simulated": {
            "mean_up_time": sim.mean_up_time,
            "mean_down_time": sim.mean_down_time,
            "failure_frequency": sim.failure_frequency,
        },
        "blocks": per_block,
        "exact": exact,
    }
    # What to improve (#225): each lever moved a step the way that raises the
    # long-run availability, ranked as Reliafy's panel ranks it.
    results["what_to_improve"] = what_to_improve(rbd, overrides, LABELS, K, WHAT_TO_IMPROVE_STEP)
    # The chance of no stoppage over the window, exact where it can be (as in Reliafy).
    results["no_stoppage"] = no_stoppage_over_window(overrides)
    # As of now (STATE): the time to the next system failure from the blocks'
    # states, its mean (the mean residual life) and the blocks that cause it.
    if node_states():
        results["next_failure"] = report_next_failure(overrides)
    save_results(results)

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("(Install matplotlib to plot the availability curve.)")
    else:
        fig, ax = plt.subplots()
        ax.step(sim.timeline, sim.availability, where="post", label="simulated")
        if exact is not None:
            ax.plot(exact["times"], exact["availability"], label="exact A(t)")
        ax.axhline(availability, linestyle="--", label="steady state")
        ax.set_xlabel(f"Time ({UNIT})" if UNIT else "Time")
        ax.set_ylabel("System availability A(t)")
        ax.legend()
        ax.grid(True, alpha=0.3)
        show_or_save(fig, plt)
    return results


if __name__ == "__main__":
    main()
'''
