"""A phased mission in Download as Python: the section added to a diagram's script. The code
it writes is text; the script carries its own helpers.
"""

from __future__ import annotations

from typing import Optional

from backend.errors import client_message
from backend.services import rbd_mission_clock, rbd_repeats
from backend.services.rbd.phases.notes import PhaseError, SIM_CONFIDENCE, SIM_MISSIONS, SIM_SEED
from backend.services.rbd.phases.parse import has_phases, parse_phases

# ---------------------------------------------------------------------------
# Download as Python
# ---------------------------------------------------------------------------
_MISSION_CODE = '''
# ---------------------------------------------------------------------------
# Phased mission: the drawn diagram run through its phases in order
# (RePyability's PhasedMission.from_diagram). Each phase has its duration, how
# some blocks behave in it (a BlockSetting: "not_needed" — taken as working,
# while it still ages; "standby" — idle until the phase needs it; "guaranteed"
# — it runs but can't fail; or a life model of the phase's own) and the vote
# nodes whose required count differs.
# ---------------------------------------------------------------------------
__MODELS__PHASES = [
__PHASES__
]
SIM_MISSIONS = __SIMS__
SIM_SEED = __SEED__
SIM_CONFIDENCE = __CONF__


def mission_diagram():
    """The diagram the mission runs on, with the blocks pinned working or failed."""
    reliabilities = dict(RELIABILITIES)
    for node in WORKING_NODES:
        reliabilities[node] = PerfectReliability
    for node in BROKEN_NODES:
        reliabilities[node] = PerfectUnreliability
    return NonRepairableRBD(
        EDGES,
        reliabilities,
        k=K,
__IO__    )


mission = PhasedMission.from_diagram(mission_diagram(), PHASES)


def report_mission():
    """The mission's reliability and where it fails, as Reliafy reports it:
    exact where RePyability is (a Markov chain for blocks on standby with
    constant failure rates); simulated, seeded, where blocks on standby can
    only be simulated; simulated as well when it is too large to work out
    exactly."""
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""
    route = mission.analysis_routes()["summary"].route
    if route == "simulated":
        summary = mission.summary(
            method="simulate", mc_samples=SIM_MISSIONS, seed=SIM_SEED,
            confidence=SIM_CONFIDENCE,
        )
        reliability = summary.reliability
        failing = {p.name: p.failure_probability for p in summary.phases}
        method = f"simulated, {SIM_MISSIONS:,} missions"
    elif route == "refused":
        interval = mission.reliability_interval(
            SIM_MISSIONS, seed=SIM_SEED, confidence=SIM_CONFIDENCE
        )
        reliability = interval.estimate
        failing = mission.phase_failure_probabilities(
            "simulate", mc_samples=SIM_MISSIONS, seed=SIM_SEED
        )
        method = f"simulated, {SIM_MISSIONS:,} missions"
    else:
        reliability = mission.reliability()
        failing = mission.phase_failure_probabilities()
        method = "exact"
    print(f"\\nPhased mission ({method}): reliability {reliability:.6f} "
          f"over {mission.duration:,.6g}{unit}")
    reached = 1.0
    rows = []
    for phase in PHASES:
        fail = failing[phase.name]
        reached = max(reached - fail, 0.0)
        rows.append((phase.name, fail, reached))
        print(f"  {phase.name[:28]:<28} fails in it: {fail:.4g}  "
              f"reliability at its end: {reached:.6f}")
    riskiest = max(rows, key=lambda r: r[1])
    print(f"Riskiest phase: {riskiest[0]}")
    return {"method": method, "reliability": reliability,
            "phase_failure_probabilities": failing}
'''


def _covariate_comment(phases: list[dict]) -> str:
    """The phases' covariate values in words, for the script (#372): a value set once, or a
    schedule over the phase (t from its start). The blocks they feed are covariate models, which
    the script leaves as placeholders, so these say what Reliafy used."""
    from backend.services import rbd_tvc

    rows = []
    for p in phases:
        parts = [f"{k} = {rbd_tvc.describe(v) if rbd_tvc.is_schedule(v) else v}"
                 for k, v in (p.get("values") or {}).items()]
        for nid, vals in (p.get("block_values") or {}).items():
            parts += [f"{k} on block {nid} = {rbd_tvc.describe(v) if rbd_tvc.is_schedule(v) else v}"
                      for k, v in vals.items()]
        if parts:
            rows.append(f"#   {p['name']}: " + "; ".join(parts))
    if not rows:
        return ""
    import textwrap as tw

    head = ("# Covariates set per phase in Reliafy (a schedule's t runs from the start of its phase; the "
            "blocks they feed follow them on the mission's clock, their age carried on):")
    out = tw.wrap(head, 79, subsequent_indent="# ")
    for r in rows:
        out += tw.wrap(r, 79, subsequent_indent="#     ")
    return "\n".join(out)


def _phase_lines(graph: dict, phases: list[dict], unit: str) -> tuple[list[str], list[str]]:
    """``(model lines, phase lines)``: each phase as a ``MissionPhase`` literal, the blocks' settings
    as Reliafy builds them (:func:`build_mission`), and the phases' own models as named constants."""
    from backend.services.rbd_export import _Missing, _dist_expr, _lit, _num

    nodes = graph.get("nodes") or []
    by_id = {n.get("id"): n for n in nodes}
    knodes = {nid for nid, n in by_id.items() if n.get("type") == "knode"}
    repeats, _ = rbd_repeats.find_repeats(nodes)
    blocks = {nid for nid, n in by_id.items() if n.get("type") not in ("input", "output", "knode")
              and nid not in repeats}
    state = {nid: (n.get("data") or {}).get("state") for nid, n in by_id.items()}
    pinned = {nid for nid, st in state.items() if st in ("working", "failed")}
    model_lines: list[str] = []
    lines: list[str] = []
    for j, p in enumerate(phases):
        settings: dict = {}
        models = p.get("models") or {}
        named: dict = {}
        for nid, spec in models.items():
            node = by_id.get(nid)
            if nid not in blocks or nid in pinned or node is None or node.get("type") != "component":
                continue
            label = (node.get("data") or {}).get("label") or nid
            try:
                expr, desc = _dist_expr(spec, label, unit)
            except _Missing as exc:
                model_lines.append(f"# {label} in phase {p['name']}: {client_message(exc)}")
                continue
            var = f"MODEL_{j + 1}_{len(model_lines) + 1}"
            model_lines.append(f"{var} = {expr}  # {label[:30]} in {p['name'][:20]}: {desc}"[:200])
            named[nid] = var

        def setting(nid: str, state: Optional[str] = None, **extra) -> str:
            args = [f"state={_lit(state)}"] if state else []
            if nid in named:
                args.append(f"model={named[nid]}")
            args += [f"{k}={_num(v)}" for k, v in extra.items()]
            return f"BlockSetting({', '.join(args)})"

        for nid in p.get("not_needed", []):
            original = repeats.get(nid, nid)
            if original in blocks and state.get(original) != "working":
                settings[original] = setting(original, "not_needed")
        for nid in p.get("standby", []):
            if nid in blocks and nid not in pinned:
                extra = {}
                if (p.get("dormancy") or {}).get(nid):
                    extra["dormancy_factor"] = float(p["dormancy"][nid])
                if nid in (p.get("start_probability") or {}):
                    extra["start_probability"] = float(p["start_probability"][nid])
                settings[nid] = setting(nid, "standby", **extra)
        for nid in p.get("guaranteed", []):
            if nid in blocks and nid not in pinned:
                settings[nid] = setting(nid, "guaranteed")
        for nid in named:
            if nid not in settings:
                settings[nid] = setting(nid)
        votes = {n: v for n, v in (p.get("votes") or {}).items() if n in knodes}
        args = [_lit(p["name"]), _num(p["duration"])]
        if settings:
            inner = "".join(f"            {_lit(n)}: {v},\n" for n, v in settings.items())
            args.append("blocks={\n" + inner + "        }")
        if votes:
            args.append("k={" + ", ".join(f"{_lit(n)}: {v}" for n, v in votes.items()) + "}")
        lines.append("    MissionPhase(\n        " + ",\n        ".join(args) + ",\n    ),")
    return model_lines, lines


#: Said in "Download as Python" where a mission's phases count starts, landings or demands.
COUNTED_EXPORT_NOTE = ("# The diagram's phased mission isn't exported: its phases count starts, landings\n"
                       "# or demands, which Reliafy works out on the mission's own clock (each block on\n"
                       "# its share of its own measure in each phase). Its figures are in the app and\n"
                       "# from analyse rbd_mission.")


def python_section(body: str, graph: dict, script) -> str:
    """Add the phased mission to a non-repairable "Download as Python" body:
    ``PhasedMission.from_diagram`` over the diagram, a ``MissionPhase`` per
    phase and ``report_mission()``, run after the diagram's own calculation,
    with the same route, seed and number of missions as Reliafy, so it gives
    the same numbers. A diagram with common-cause groups gets a comment
    instead (the app refuses those missions too)."""
    if not has_phases(graph) or graph.get("repairable") or graph.get("network"):
        return body
    try:
        phases = parse_phases(graph.get("phases"))
    except PhaseError:
        return body
    if not phases:
        return body
    tail = '\n\nif __name__ == "__main__":\n    main()'
    if not body.rstrip().endswith(tail.strip()):
        return body
    head = body.rstrip()[: -len(tail.strip())].rstrip()
    ccf = [g for g in graph.get("ccf_groups") or [] if isinstance(g, dict) and len(g.get("members") or []) >= 2]
    if ccf:
        note = ("# The diagram's phased mission isn't exported: a phased mission doesn't model\n"
                "# common-cause groups (Reliafy doesn't analyse it either).")
        return f"{head}\n\n\n{note}\n\n\nif __name__ == \"__main__\":\n    main()\n"
    if rbd_mission_clock.wanted(phases):
        # Phases that count starts, landings or demands: Reliafy puts each block on the mission's own
        # clock (rbd_mission_clock). The plain MissionPhase literals would leave the counts out, and a
        # life at a usage rate switched by phase (BlockSetting(model=...at_usage(rate))) keeps its age in
        # hours inside RePyability, so the section isn't written rather than mislead.
        return f"{head}\n\n\n{COUNTED_EXPORT_NOTE}\n\n\nif __name__ == \"__main__\":\n    main()\n"
    ids = {n.get("id") for n in graph.get("nodes") or []}
    model_lines, lines = _phase_lines(graph, phases, getattr(script, "unit", "") or "")
    io = ""
    if "input" in ids:
        io += "        input_node=\"input\",\n"
    if "output" in ids:
        io += "        output_node=\"output\",\n"
    if any("surv." in line for line in model_lines):
        script.uses_surv = True
    models = ("# Life models some blocks run on in a phase of their own.\n" + "\n".join(model_lines) + "\n\n"
              if model_lines else "")
    code = (_MISSION_CODE.replace("__MODELS__", models).replace("__PHASES__", "\n".join(lines))
            .replace("__SIMS__", f"{SIM_MISSIONS:_}").replace("__SEED__", str(SIM_SEED))
            .replace("__CONF__", repr(SIM_CONFIDENCE)).replace("__IO__", io)).strip("\n")
    covs = _covariate_comment(phases)
    if covs:
        code = covs + "\n" + code
    script.imports.update({"PhasedMission", "MissionPhase", "BlockSetting", "PerfectReliability",
                           "PerfectUnreliability"})
    return (f"{head}\n\n\n{code}\n\n\nif __name__ == \"__main__\":\n    results = main()\n"
            "    results[\"phased_mission\"] = report_mission()\n    save_results(results)\n")
