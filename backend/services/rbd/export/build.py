"""``to_python``: a saved diagram as one standalone script, put together from its parts."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable, Optional

import numpy as np
from backend.optional import noted
from backend.services.rbd.export.versions import detect_versions
from backend.services.rbd.export.text import _one_line, filename
from backend.services.rbd.export.script import _Script
from backend.services.rbd.export.sections import _header, _helpers, _imports
from backend.services.rbd.export.nonrepairable import _nonrepairable_body
from backend.services.rbd.export.repairable import _repairable_body


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def to_python(
    graph: dict,
    name: str,
    resolve_model: Optional[Callable[[str], Optional[dict]]] = None,
    resolve_subsystem: Optional[Callable[[str], Optional[dict]]] = None,
    versions: Optional[dict] = None,
    exported_at: Optional[datetime] = None,
    evaluate_at: Optional[float] = None,
    window: Optional[float] = None,
) -> str:
    """Render ``graph`` as a standalone Python script.

    ``resolve_model(model_id)`` returns a saved model's summary —
    ``{"name", "kind", "distribution_id", "distribution", "params",
    "extras", "unit"}``, plus ``"bayes"`` (the recipe) for a Bayesian update
    — or ``None``; it fills in a saved-model block's fitted parameters when
    the block doesn't carry them, and a Bayesian update is refitted from its
    recipe and written as its posterior predictive.
    ``resolve_subsystem(rbd_id)`` returns a nested diagram's graph (or
    ``None``); without it sub-system blocks become explanatory placeholders.
    ``versions`` overrides :func:`detect_versions` and ``exported_at`` the
    export timestamp (both mainly for tests). ``evaluate_at`` (a
    non-repairable diagram) is the Calculator's "Running time": the script
    reads the importance measures at it, as the page does. ``window`` (a
    repairable diagram) is the window its availability was last calculated
    over; None runs the default one, and the header says which.
    """
    from backend.services import rbd_capacity

    graph = rbd_capacity.with_units(graph)  # identical units with a capacity each: drawn out, as calculated
    versions = {**detect_versions(), **(versions or {})}
    exported_at = exported_at or datetime.now(timezone.utc)
    unit = _one_line(graph.get("unit") or "")
    repairable = bool(graph.get("repairable"))
    script = _Script(unit, resolve_model, resolve_subsystem)
    # #160: a network has its own body; a phased mission adds to the diagram's.
    from backend.services import rbd_network, rbd_phases

    network = not repairable and rbd_network.is_network(graph)
    if repairable:
        good_w = window is not None and np.isfinite(window) and window > 0
        expanded = _expanded(graph, resolve_model, resolve_subsystem)
        body = _repairable_body(script, expanded, float(window) if good_w else None)
    elif network:
        body = rbd_network.python_body(script, graph, resolve_model,
                                       resolve_subsystem)
    else:
        good_t = evaluate_at is not None and np.isfinite(evaluate_at) and evaluate_at > 0
        body = _nonrepairable_body(script, graph, resolve_model,
                                   resolve_subsystem, float(evaluate_at) if good_t else None)
        body = rbd_phases.python_section(body, graph, script)
    header = _header(name, unit, repairable, versions, exported_at,
                     script.placeholders, filename(name), lfp=script.uses_lfp,
                     what=rbd_network.PYTHON_WHAT if network else None,
                     notes=_window_notes(graph, expanded, float(window) if good_w else None, unit)
                     if repairable else None)
    imports = _imports(script, repairable)
    helpers = _helpers(script)
    parts = [helpers] if helpers else []
    production = _production_main(graph)
    if production:
        # Production availability (#122): after main(), on the same diagram.
        body = body.replace(_MAIN_CALL, production)
    parts.append(body)
    # PEP 8: two blank lines around top-level definitions.
    from backend.services import python_export

    # The installed versions are checked before anything is imported.
    check = "\n".join(python_export.version_check(
        needs_repyability=bool(script.imports), versions=versions)).strip("\n")
    text = (header + "\n\n\n" + check + "\n\n\n" + imports + "\n\n\n"
            + "\n\n\n".join(p.strip("\n") for p in parts) + "\n")
    # Collapse runs of blank lines (PEP 8: at most two).
    return re.sub(r"\n{4,}", "\n\n\n", text)


def _window_notes(graph: dict, expanded: dict, window: Optional[float], unit: str) -> list[str]:
    """What a filed copy has to say for itself: the window its figures cover, and that a phased
    mission kept with an availability diagram isn't in the script."""
    from backend.services import rbd_analysis, rbd_phases
    from backend.units import unit_in_text

    length = window or rbd_analysis._availability_horizon(expanded)
    said = f"{length:,.6g} {unit_in_text(unit)}".strip()
    notes = [
        f"The figures over time cover {said}, the window last calculated in Reliafy."
        if window else
        f"The figures over time cover {said}: Reliafy's own window for this diagram, ten times its longest "
        "life or repair time, as no window had been calculated. Set T_SIMULATION to cover another."
    ]
    if rbd_phases.has_phases(graph):
        notes.append("The diagram's phased mission is not in this script.")
    return notes


def _expanded(graph: dict, resolve_model, resolve_subsystem) -> dict:
    """A repairable graph with its n-identical and sub-system blocks drawn out, exactly as the
    analysis does (rbd_repairable_expand), so the script runs the diagram Reliafy analysed
    (DSC-J09: a 'parallel' n=3 block was analysed but the script stopped on it). A block the
    analysis refuses (load-sharing, a sub-system that can't be read) stays, and the script stops
    on it in its own words."""
    from backend.services import rbd_repairable_expand

    try:
        return rbd_repairable_expand.expand(graph, resolve_model, resolve_subsystem)
    except Exception:  # noqa: BLE001 - the analysis's refusal; the script names the block
        noted("services.rbd.export.build._expanded")
        return graph


_MAIN_CALL = 'if __name__ == "__main__":\n    main()'


def _production_main(graph: dict):
    from backend.services import rbd_capacity

    return rbd_capacity.export_main(graph)
