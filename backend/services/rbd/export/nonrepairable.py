"""The body of a non-repairable diagram's script: the blocks, the diagram and the ``main()``
that prints reliability, MTTF, B-lives and importance measures.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.units import unit_in_text
from backend.services.rbd.export.text import _lit, _num
from backend.services.rbd.export.models import _beta_factor, _ccf_imports
from backend.services.rbd.export.script import _Script
from backend.services.rbd.export.defaults import _default_t_max, _seeded
from backend.services.rbd.export.sections import _edges_lines


def _nonrepairable_body(script: _Script, graph, resolve_model,
                        resolve_subsystem, evaluate_at: Optional[float] = None) -> str:
    L = script.lines
    L.append("# " + "-" * 75)
    L.append("# Blocks: one non-repairable model per block, built exactly as")
    L.append("# Reliafy builds them.")
    L.append("# " + "-" * 75)
    s = script.diagram(graph, frozenset(), top=True)
    script.imports.add("NonRepairableRBD")

    t_max = _seeded(_default_t_max, graph, resolve_model, resolve_subsystem)
    t_max = float(t_max) if t_max and np.isfinite(t_max) and t_max > 0 else 1.0

    out = list(L)
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The diagram")
    out.append("# " + "-" * 75)
    out += _edges_lines(s["edges"])
    out.append("")
    out.append("# Each block's reliability model.")
    if s["repeats"]:
        out.append("# A value naming another block makes that entry a repeated "
                   "block: one physical")
        out.append("# component drawn in several places, which works or has "
                   "failed in all of them")
        out.append("# at once. Its results are reported once, under the "
                   "original block.")
    out.append("RELIABILITIES = {")
    for nid, expr, label in s["rel"]:
        note = (f"  # voting gate: {s['k'][nid]} of its inputs must work"
                if nid in s["k"] else "")
        if nid in s["repeats"]:
            note = f"  # {label[:40]}: the same component, drawn again"
        out.append(f"    {_lit(nid)}: {expr},{note}")
    out.append("}")
    out.append("")
    out.append("# k-out-of-n voting gates: how many incoming branches must work.")
    out.append("K = {" + ", ".join(f"{_lit(n)}: {v}" for n, v in s["k"].items())
               + "}")
    out.append("")
    out.append("LABELS = {")
    for nid, _, label in s["rel"]:
        if nid in s["repeats"]:
            continue
        out.append(f"    {_lit(nid)}: {_lit(label)},")
    out.append("}")
    out.append("")
    out += _pins(s)
    out.append("")
    io = []
    if s["input"]:
        io.append(f"input_node={_lit(s['input'])}")
    if s["output"]:
        io.append(f"output_node={_lit(s['output'])}")
    io += _capacity_lines(graph, out)
    io_args = "".join(f"    {a},\n" for a in io)
    if s["ccf"]:
        script.imports.update(_ccf_imports(s["ccf"]))
        out.append("# Common-cause failure: a beta-factor share of each "
                   "member's failures takes")
        out.append("# the whole group out together. basis=\"rate\" splits "
                   "each member's failure")
        out.append("# rate, which holds over the whole life (RePyability's "
                   "default, the")
        out.append("# probability, is a rare-event model for short missions).")
        out.append("CCF_GROUPS = [")
        for members, beta, basis in s["ccf"]:
            out.append("    CCFGroup(")
            out.append(f"        members={_lit(members)},")
            out.append(f"        model={_beta_factor(beta, basis)},")
            out.append("    ),")
        out.append("]")
        out.append("")
        out.append("rbd = NonRepairableRBD(\n    EDGES,\n    RELIABILITIES,\n"
                   "    k=K,\n" + io_args + "    ccf_groups=CCF_GROUPS,\n)")
        out.append("")
        pinned = set(s["working"]) | set(s["broken"])
        if any(m in pinned for members, *_ in s["ccf"] for m in members):
            out.append("# RePyability's importance measures can't hold a "
                       "common-cause group's member")
            out.append("# working or failed, so (as in Reliafy) they are "
                       "evaluated on the same diagram")
            out.append("# without the coupling.")
            out.append("rbd_independent = NonRepairableRBD(\n    EDGES,\n"
                       "    RELIABILITIES,\n    k=K,\n" + io_args + ")")
            imp_rbd = "rbd_independent"
        else:
            # RePyability 0.11 (#140): the importance measures take the
            # groups in, as the app's do.
            out.append("# The importance measures take the common-cause "
                       "groups in: a member is")
            out.append("# conditioned on its state through the groups' "
                       "shocks.")
            imp_rbd = "rbd"
    else:
        out.append("rbd = NonRepairableRBD(\n    EDGES,\n    RELIABILITIES,\n"
                   "    k=K,\n" + io_args + ")")
        imp_rbd = "rbd"
    out.append("")
    out.append("")
    out.append("# " + "-" * 75)
    out.append("# The calculation")
    out.append("# " + "-" * 75)
    out.append(f"UNIT = {_lit(script.unit)}")
    out.append(f"UNIT_TEXT = {_lit(unit_in_text(script.unit))}  # the unit in sentences")
    out.append("# Upper bound for the time axis: the longest-lived block's "
               "99th-percentile")
    out.append("# life. The axis itself ends where the SYSTEM's reliability "
               "reaches 1%,")
    out.append("# found by system_horizon() below — exactly as Reliafy sizes it.")
    out.append(f"T_MAX_CEILING = {_num(t_max)}")
    out.append("GRID_POINTS = 200")
    out.append("# The Calculator's \"Evaluate at t\" when this was downloaded; None")
    out.append("# is the default, where the system reliability falls to 90%.")
    out.append("# Change it to rank the blocks at another time.")
    out.append(f"EVALUATE_AT = {_num(evaluate_at) if evaluate_at is not None else 'None'}")
    out.append("")
    out.append("")
    out.append(_NONREPAIRABLE_MAIN.replace("__IMP__", imp_rbd).strip("\n"))
    return "\n".join(out)


def _capacity_lines(graph: dict, out: list[str]) -> list[str]:
    """Block capacities and the demand (#122): their constants appended to
    ``out``, and the constructor argument that passes them on."""
    from backend.services import rbd_capacity

    lines = rbd_capacity.export_lines(graph)
    if not lines:
        return []
    out += lines
    out.append("")
    return ["capacity=CAPACITY"]


def _pins(s: dict) -> list[str]:
    return [
        "# What-if overrides: blocks pinned working (perfectly reliable) or "
        "failed",
        "# in Reliafy. Add block ids here to explore other scenarios.",
        f"WORKING_NODES = {_set_literal(s['working'])}",
        f"BROKEN_NODES = {_set_literal(s['broken'])}",
    ]


def _set_literal(items) -> str:
    return "{" + ", ".join(_lit(i) for i in items) + "}" if items else "set()"


_NONREPAIRABLE_MAIN = '''
def ccf_bases(model):
    """The bases of the common-cause groups in a diagram and those nested
    in it (empty without any)."""
    out = {g.model.basis for g in getattr(model, "ccf_groups", None) or []}
    for node in (getattr(model, "reliabilities", None) or {}).values():
        if isinstance(node, NonRepairableRBD):
            out |= ccf_bases(node)
    return out


def mean_time_to_failure(model, horizon, **overrides):
    """MTTF exactly as Reliafy computes it.

    A diagram with common-cause groups, with no block pinned: RePyability's
    exact ``rbd.mean()`` (adaptive quadrature). It refuses a group on the
    probability basis, which doesn't describe a lifetime, and so does
    Reliafy: then there is no MTTF (None). Otherwise the integral of R(t)
    dt: the horizon is doubled (up to 8 times) until R(t) has decayed below
    1e-4, then R(t) is integrated with the trapezoid rule on 4000 points.
    """
    bases = ccf_bases(model)
    if "probability" in bases:
        return None
    if bases and not any(overrides.values()):
        try:
            mean = float(model.mean())
            if np.isfinite(mean) and mean > 0:
                return mean
        except NotImplementedError:
            return None
        except Exception:  # the integral below still stands
            pass
    t_end = horizon
    for _ in range(8):
        if model.sf(np.array([t_end]), **overrides)[0] < 1e-4:
            break
        t_end *= 2.0
    grid = np.linspace(0.0, t_end, 4000)
    return float(np.trapezoid(model.sf(grid, **overrides), grid))


def system_horizon(model, ceiling, **overrides):
    """Where the time axis ends, exactly as Reliafy sizes it: about 15% past
    the time the SYSTEM's reliability first reaches 1%, searched on a log grid
    up to ``ceiling`` (falling back to the ceiling if it never gets that low).
    One very reliable block shouldn't stretch the axis while the system is
    long dead."""
    probe = np.geomspace(ceiling * 1e-6, ceiling, 400)
    sf = np.asarray(model.sf(probe, **overrides), dtype=float)
    if not np.all(np.isfinite(sf)) or sf[0] < 0.01:
        return ceiling
    below = np.nonzero(sf <= 0.01)[0]
    if below.size == 0:
        return ceiling
    return float(min(ceiling, probe[below[0]] * 1.15))


def b_life(model, times, sf, fraction, **sf_kwargs):
    """Time by which ``fraction`` of systems have failed: when the system
    reliability falls to 1 - fraction, solved exactly (as Reliafy does, so
    B10 matches its "Design life R >= 90%"). 0 when the reliability starts
    at or below it; None when it never falls to it. If the solve fails, it is
    read off the reliability curve (None if beyond the time axis)."""
    target = 1.0 - fraction
    if sf[0] <= target:
        return float(times[0])
    try:
        with np.errstate(all="ignore"):
            t = float(model.time_to_reliability(target, **sf_kwargs))
        return t if np.isfinite(t) else None
    except ValueError:
        return None  # the reliability never falls to the target
    except Exception:  # noqa: BLE001 - fall back to the curve below
        pass
    below = np.nonzero(sf <= target)[0]
    if not below.size:
        return None
    i = below[0]
    s0, s1 = sf[i - 1], sf[i]
    if s1 == s0:
        return float(times[i])
    step = (s0 - target) / (s0 - s1)
    return float(times[i - 1] + step * (times[i] - times[i - 1]))


def default_time(model, times, sf, **sf_kwargs):
    """The time Reliafy's read-outs default to: when the system reliability
    falls to 90%, solved exactly. If it doesn't cross 90% on the time axis,
    the point on the axis closest to 90% (or the middle of the axis)."""
    below = np.nonzero(sf <= 0.9)[0]
    if sf[0] > 0.9 and below.size:
        i = int(below[0])

        def gap(t):
            r = np.atleast_1d(model.sf(float(t), **sf_kwargs))
            return float(r[0]) - 0.9

        lo, hi = float(times[i - 1]), float(times[i])
        if gap(hi) == 0.0:
            return hi
        if gap(lo) > 0.0 > gap(hi):
            return float(brentq(gap, lo, hi, xtol=1e-12 * max(hi, 1.0),
                                rtol=1e-12))
    i = int(np.argmin(np.abs(sf - 0.9)))
    if not 0.0 < sf[i] < 1.0:
        i = len(times) // 2
    return float(times[i])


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


def main():
    overrides = {"working_nodes": WORKING_NODES, "broken_nodes": BROKEN_NODES}
    unit = f" {UNIT_TEXT}" if UNIT_TEXT else ""

    # System reliability R(t) over the time axis.
    t_max = system_horizon(rbd, T_MAX_CEILING, **overrides)
    # The time the answer is given at (EVALUATE_AT, else half the axis to
    # 4 significant figures) is a point of the curve, as in Reliafy.
    answer_t = (EVALUATE_AT if EVALUATE_AT is not None
                else float(f"{t_max / 2:.4g}"))
    times = np.union1d(np.linspace(0.0, t_max, GRID_POINTS), [answer_t])
    system_sf = np.asarray(rbd.sf(times, **overrides), dtype=float)

    mttf = mean_time_to_failure(rbd, t_max, **overrides)
    b10 = b_life(rbd, times, system_sf, 0.10, **overrides)
    b50 = b_life(rbd, times, system_sf, 0.50, **overrides)

    # The time the importance measures are read at: the Calculator's
    # "Evaluate at t" when one was typed (EVALUATE_AT), else Reliafy's
    # default, when the system reliability falls to 90%.
    t_rep = (EVALUATE_AT if EVALUATE_AT is not None
             else default_time(rbd, times, system_sf, **overrides))

    # R(t) at a few round times around the MTTF (around the middle of the
    # time axis without one), plus the default read-out time.
    centre = mttf if mttf is not None else t_max / 2
    checkpoints = [float(f"{centre * f:.2g}") for f in (0.25, 0.5, 1.0, 2.0)]
    checkpoints.append(t_rep)
    print("System reliability R(t)")
    reliability = {}
    for t in checkpoints:
        r = float(rbd.sf(t, **overrides))
        reliability[repr(t)] = r
        print(f"  R({t:,.6g}{unit}) = {r:.6f}")

    if mttf is None:
        print("MTTF: not given (a common-cause group on the probability "
              "basis doesn't describe a lifetime; use basis='rate')")
    else:
        print(f"MTTF: {mttf:,.6g}{unit}")
    for name, value in (("B10", b10), ("B50", b50)):
        shown = f"{value:,.6g}{unit}" if value is not None else "not reached"
        print(f"{name} life: {shown}")

    # Importance measures at the same default time.
    model = __IMP__
    with np.errstate(all="ignore"):
        measures = {
            "Birnbaum": model.birnbaum_importance(t_rep, **overrides),
            "Fussell-Vesely": model.fussell_vesely(
                t_rep, fv_type="c", **overrides
            ),
            "Criticality": model.criticality_importance(t_rep, **overrides),
            "RAW": model.risk_achievement_worth(t_rep, **overrides),
            "RRW": model.risk_reduction_worth(t_rep, **overrides),
            "Improvement": model.improvement_potential(t_rep, **overrides),
        }
    blocks = [n for n in LABELS if n not in K]  # voting gates aren't blocks
    width = max([len(LABELS[n][:28]) for n in blocks] + [5])
    print(f"\\nImportance at t = {t_rep:,.6g}{unit}")
    print("  " + "Block".ljust(width) + "".join(
        f"{name:>15}" for name in measures))
    importance = {name: {} for name in measures}
    for node in blocks:
        row = "  " + LABELS[node][:28].ljust(width)
        for name, values in measures.items():
            value = float(np.atleast_1d(values[node])[0])
            importance[name][node] = value
            row += f"{value:>15.4g}"
        print(row)

    results = {
        "unit": UNIT,
        "t_max": t_max,
        "reliability": reliability,
        "mttf": mttf,
        "b10": b10,
        "b50": b50,
        "importance_time": t_rep,
        "importance": importance,
        "curve": {"t": times.tolist(), "sf": system_sf.tolist()},
    }
    save_results(results)

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("(Install matplotlib to plot the reliability curve.)")
    else:
        fig, ax = plt.subplots()
        ax.plot(times, system_sf)
        ax.set_xlabel(f"Time ({UNIT})" if UNIT else "Time")
        ax.set_ylabel("System reliability R(t)")
        ax.set_ylim(0.0, 1.02)
        ax.grid(True, alpha=0.3)
        show_or_save(fig, plt)
    return results


if __name__ == "__main__":
    main()
'''
