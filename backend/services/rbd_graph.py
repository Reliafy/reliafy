"""Compact <-> persisted RBD graphs, server side.

A Python port of ``frontend/src/rbdGraph.js`` (``normalizeRbdGraph`` /
``compactGraph``) so programmatic callers — the MCP server — speak the same
compact node format as the in-app assistant and get diagrams that open on the
builder canvas exactly as if the assistant had drawn them: input/output
handles, fleshed-out non-repairable models and a tidy left-to-right layered layout.

Compact node (what an assistant writes and reads)::

    {"id": "p1", "type": "component", "label": "Pump A",
     "model": {"distribution_id": "weibull",
               "params": [{"name": "alpha", "value": 900}, {"name": "beta", "value": 1.4}],
               "placeholder": true,           # optional: a guessed value
               "extras": {"gamma": 100}},     # optional: offset gamma, LFP p, ZI f0
     "repair": {...},                         # repairable diagrams only
     "instant_repair": true,                  # repairable: repaired in zero time
     "costs": {"repair": 200, "replace": 1500, "downtime": 50, "acquisition": 20000},
     "preventive": {"policy": "age", "interval": 580, "duration": 7, "cost": 1000},
     "inspection": {"interval": 8760, "duration": 0, "cost": 300},  # hidden failures
     # a task counted in running hours: "basis": "operating" in preventive or inspection
     "duty": 0.25,                            # repairable: runs a quarter of the time (life in operating time)
     "start_chance": 0.98,                    # repairable component: chance it starts at the window's start
     "state": "working",                      # pinned: never fails (a frame, a base; needs no model) or "failed"
     # a per-action cost may be a range, drawn uniformly: "repair": {"min": 150, "max": 250}
     "n": 2, "k": 3, "spares": 1, "cold": true,
     "standbyModel": {...}, "startProb": 0.98,  # every spare's own model; chance a spare starts
     "runningModels": [null, {...}], "spareModels": [{...}],  # standby: single units' own models
     "simulate": true,                        # standby with no exact reliability: simulated (Pro)
     "dormancy": 0.3,                         # standby: 0 cold, 1 hot, between = warm
     "subsystem_rbd_id": "<saved rbd id>",
     "covariate_schedules": {"load_pct": {"expression": "90 if t % 24 < 8 else 30"}}}  # #52

A block on a saved regression model may set ``covariate_schedules``: each
covariate's path over time (see :mod:`backend.services.rbd_tvc`).

A repeated block — the same physical component drawn again elsewhere — is a
component node with ``"repeat_of": "<id of the component it repeats>"`` and
no model of its own (see :mod:`backend.services.rbd_repeats`).

A node may instead carry the persisted ``data: {...}`` object; both are
accepted. ``model.saved_model_id`` references a saved plain non-repairable model; it is
resolved (owner-scoped) into the same shape the builder's model picker stores.
A repairable diagram may carry ``"costs": {"downtime_rate": 500, "horizon":
87600}`` (see :mod:`backend.services.rbd_maintenance` for the cost and
maintenance fields), ``"repair_crews": {"crews": 2}``, ``"maintenance_groups":
{name: {"setup_cost", "system_down"}}``, ``"safety_function": true`` and
``"target_sil"`` (see :mod:`backend.services.rbd_policies`).
"""

from __future__ import annotations

import math
from typing import Callable, Optional

from backend.services import rbd_repeats
from backend.services.rbd_network_layout import layout_network

COL_GAP = 280
ROW_GAP = 150
BAND_GAP = 260  # between the bands of a folded layout (wrap_layout): a row and the turn of its wire

NODE_TYPES = ("input", "output", "component", "series", "parallel", "knode", "standby", "subsystem")

_ARROW = {"type": "arrowclosed", "width": 18, "height": 18}
#: Repairable block fields beyond the models (#99/#100), carried as given.
MAINTENANCE_KEYS = ("instant_repair", "costs", "preventive", "inspection",
                    "maintenance_group", "crew_priority", "repair_one_at_a_time", "repair_quality", "duty",
                    "replacement", "start_chance")
#: Diagram-level settings of a repairable diagram (#99, #156, #157), carried as given.
DIAGRAM_KEYS = ("costs", "repair_crews", "maintenance_groups", "safety_function", "target_sil", "conditions")
#: A block's values for the covariates its position left open, and which of the diagram's
#: conditions an input takes where the names differ (covariate_binding.py).
COVARIATE_KEYS = ("covariate_values", "covariate_map")
#: A block's capacity and the diagram's demand (#122, :mod:`.rbd_capacity`).
CAPACITY_KEYS = ("capacity",)
PRODUCTION_KEYS = ("production",)
#: A block pinned working (it never fails: structure such as a frame, needing no model; the builder's
#: "Never fails" and Status > Working) or failed, on the block types that take a model.
STATES = ("working", "failed")
STATE_TYPES = ("component", "series", "parallel", "standby")
#: A junction (knode) never fails, so "working" says nothing there; it can be pinned failed, a gate
#: that cuts off every path through it (BlockSim's "set as failed" node or subdiagram). The analysis
#: holds it broken: non-repairable through RePyability's broken nodes, repairable as a stand-in held down.
FAILED_ONLY_TYPES = ("knode",)


def check_state(ntype: str, data: dict, where: str) -> None:
    """A block's pinned ``state``: working or failed, on a block that takes a model, or failed on a
    junction (a cut-off gate); blank drops it."""
    if data.get("state") in (None, ""):
        data.pop("state", None)
        return
    if data["state"] not in STATES:
        raise GraphError(f"{where}: state is working (never fails) or failed.")
    if ntype in FAILED_ONLY_TYPES:
        if data["state"] != "failed":
            raise GraphError(f"{where}: a junction never fails already; its state can only be failed.")
        return
    if ntype not in STATE_TYPES:
        raise GraphError(f"{where}: only {', '.join(STATE_TYPES)} blocks take a state "
                         "(a junction takes failed only).")


class GraphError(ValueError):
    """A compact graph that can't be turned into a diagram (user-facing text)."""


# Size limits for any diagram, however it arrives (builder save, import, the
# assistant, the MCP server) — the same ceilings as the importers'.
MAX_BLOCKS = 5000               # blocks, besides the input and output nodes
MAX_EDGES = 50_000
MAX_UNITS = 1000                # identical units / spares in one block
#: Count fields per node type: ``(field, what, upper bound)``. A vote node's
#: ``n`` (inputs required) and ``k`` (inputs wired) are bounded by the
#: diagram's size; the unit counts expand into that many units each.
_COUNT_FIELDS = {
    "series": (("n", "the number of identical units (n)", MAX_UNITS),),
    "parallel": (("n", "the number of identical units (n)", MAX_UNITS),),
    "standby": (("spares", "the number of spares", MAX_UNITS),
                ("k", "the number of units running (k)", MAX_UNITS)),
    "loadshare": (("units", "the number of units", MAX_UNITS),
                  ("k", "the number of units required (k)", MAX_UNITS)),
    "knode": (("n", "the number of working inputs required (n)", MAX_BLOCKS),
              ("k", "the number of inputs (k)", MAX_BLOCKS)),
}


def _count(value, where: str, what: str, upper: int) -> int:
    if isinstance(value, bool):
        raise GraphError(f"{where}: {what} must be a whole number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise GraphError(f"{where}: {what} must be a whole number.") from None
    if not math.isfinite(number) or number != int(number):
        raise GraphError(f"{where}: {what} must be a whole number.")
    if not 1 <= number <= upper:
        raise GraphError(f"{where}: {what} must be from 1 to {upper:,} (got {value}).")
    return int(number)


def check_counts(ntype: str, data: dict, where: str) -> None:
    """Validate a block's unit counts (``n``, ``k``, ``spares``, ``units``):
    whole numbers from 1 to their bound, and a load-sharing group's ``k`` no
    more than its ``units``. A vote node's ``n`` is checked against the
    branches actually wired into it when the diagram is validated (its ``k``
    is only the count the builder shows). Missing fields are left to their
    defaults."""
    got = {}
    for key, what, upper in _COUNT_FIELDS.get(ntype, ()):
        value = data.get(key)
        if value is None or value == "":
            continue
        if ntype == "standby" and key == "spares" and value in (0, "0", 0.0):
            continue  # older diagrams hold 0; the analysis has always read it as 1
        got[key] = _count(value, where, what, upper)
    if ntype == "loadshare" and "k" in got and "units" in got and got["k"] > got["units"]:
        raise GraphError(f"{where}: k ({got['k']}) can't exceed the number of units ({got['units']}).")


def check_size(nodes, edges) -> None:
    """At most :data:`MAX_BLOCKS` blocks and :data:`MAX_EDGES` connections."""
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise GraphError("nodes and edges must be lists.")
    blocks = sum(1 for n in nodes if not (isinstance(n, dict) and n.get("type") in ("input", "output")))
    if blocks > MAX_BLOCKS:
        raise GraphError(f"the diagram has {blocks:,} blocks; a diagram can hold at most {MAX_BLOCKS:,} "
                         "(group parts of it into sub-systems).")
    if len(edges) > MAX_EDGES:
        raise GraphError(f"the diagram has {len(edges):,} connections; a diagram can hold at most "
                         f"{MAX_EDGES:,} (group parts of it into sub-systems).")


def check_limits(graph) -> None:
    """Size and unit-count limits for a whole graph, compact or persisted
    (a node's fields may sit on it or in its ``data``). Raises
    :class:`GraphError`."""
    if not isinstance(graph, dict):
        raise GraphError("the diagram must be an object.")
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    check_size(nodes, edges)
    for raw in nodes:
        if not isinstance(raw, dict):
            continue
        fields = {k: raw[k] for k in ("n", "k", "spares", "units", "label") if raw.get(k) is not None}
        if isinstance(raw.get("data"), dict):
            fields.update(raw["data"])
        label = fields.get("label") or raw.get("id")
        check_counts(str(raw.get("type") or ""), fields, f"node '{label}'")


def listed_params(graph: dict) -> dict:
    """The graph with each block's life and repair parameters as the list every reader takes. A client
    that saved ``{"alpha": 3200, "beta": 2}`` had a diagram the builder couldn't open; the same graph
    when there's nothing to change."""
    def listed(node):
        data = node.get("data") if isinstance(node, dict) else None
        if not isinstance(data, dict):
            return node
        new = {key: {**data[key], "params": [{"name": str(k), "value": v} for k, v in data[key]["params"].items()]}
               for key in ("model", "repair")
               if isinstance(data.get(key), dict) and isinstance(data[key].get("params"), dict)}
        return {**node, "data": {**data, **new}} if new else node

    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    if not isinstance(nodes, list):
        return graph
    out = [listed(n) for n in nodes]
    return graph if all(a is b for a, b in zip(out, nodes)) else {**graph, "nodes": out}


# A diagram with nothing to analyse yet (#271): only Input and Output, or
# blocks with no path through them from Input to Output. Every analysis
# answers these in the same plain words (a 422 for the API and MCP callers);
# the app shows its own empty state and doesn't ask.
NO_BLOCKS = "no_blocks"
NOT_CONNECTED = "not_connected"
GAP_MESSAGES = {
    NO_BLOCKS: "The diagram has no blocks yet. Add blocks between Input and Output, and connect them.",
    NOT_CONNECTED: ("The diagram's blocks aren't connected from Input to Output yet. Connect them so at least "
                    "one path runs from Input, through the blocks, to Output."),
}


def diagram_gap(graph) -> Optional[str]:
    """:data:`NO_BLOCKS` when the diagram has no blocks besides Input and
    Output, :data:`NOT_CONNECTED` when no block lies on a path from Input to
    Output, else None. A diagram without exactly one Input and one Output is
    left to the analyses' own messages (None)."""
    if not isinstance(graph, dict):
        return None
    nodes = [n for n in graph.get("nodes") or [] if isinstance(n, dict)]
    blocks = {n.get("id") for n in nodes if n.get("type") not in ("input", "output")}
    if not blocks:
        return NO_BLOCKS
    ends = {kind: [n.get("id") for n in nodes if n.get("type") == kind] for kind in ("input", "output")}
    if len(ends["input"]) != 1 or len(ends["output"]) != 1:
        return None
    forward: dict = {}
    backward: dict = {}
    for e in graph.get("edges") or []:
        if isinstance(e, dict) and e.get("source") is not None and e.get("target") is not None:
            forward.setdefault(e["source"], []).append(e["target"])
            backward.setdefault(e["target"], []).append(e["source"])

    def reach(start, adjacency) -> set:
        seen, stack = {start}, [start]
        while stack:
            for nxt in adjacency.get(stack.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return seen

    on_path = reach(ends["input"][0], forward) & reach(ends["output"][0], backward) & blocks
    return None if on_path else NOT_CONNECTED


def gap_message(graph) -> Optional[str]:
    """The plain message for :func:`diagram_gap`, or None."""
    gap = diagram_gap(graph)
    return GAP_MESSAGES[gap] if gap else None


def arrange(nodes: list[dict], edges: list[dict], network: bool = False) -> list[dict]:
    """The nodes placed for reading: a block diagram left to right in columns, a network by what joins
    what (:mod:`rbd_network_layout`)."""
    return (layout_network(nodes, edges) if network else None) or layout_graph(nodes, edges)


def layout_graph(nodes: list[dict], edges: list[dict]) -> list[dict]:
    """Longest-path layered layout (mirrors the builder's Auto-arrange)."""
    ids = {n["id"] for n in nodes}
    indeg = {n["id"]: 0 for n in nodes}
    adj: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for e in edges:
        if e["source"] not in ids or e["target"] not in ids:
            continue
        adj[e["source"]].append(e["target"])
        indeg[e["target"]] += 1

    rank: dict[str, int] = {}
    remaining = dict(indeg)
    queue = [n["id"] for n in nodes if remaining[n["id"]] == 0]
    for nid in queue:
        rank[nid] = 0
    while queue:
        nid = queue.pop(0)
        r = rank.get(nid, 0)
        for t in adj[nid]:
            rank[t] = max(rank.get(t, 0), r + 1)
            remaining[t] -= 1
            if remaining[t] == 0:
                queue.append(t)
    for n in nodes:
        rank.setdefault(n["id"], 0)

    max_rank = max(rank.values(), default=0)
    if "input" in ids:
        rank["input"] = 0
    if "output" in ids:
        rank["output"] = max(max_rank, 1)

    cols: dict[int, list[dict]] = {}
    for n in nodes:
        cols.setdefault(rank[n["id"]], []).append(n)
    out = []
    for r, members in cols.items():
        members.sort(key=lambda n: n["id"])
        m = len(members)
        for i, n in enumerate(members):
            out.append({**n, "position": {"x": r * COL_GAP, "y": (i - (m - 1) / 2) * ROW_GAP}})
    return out


def wrap_layout(nodes: list[dict], cols: int = 5) -> list[dict]:
    """A left-to-right layout (see :func:`layout_graph`) longer than ``cols`` columns, folded into
    bands of at most ``cols`` read like lines of text, so a long chain fits a screen instead of
    running off one side. A diagram that already fits, or one not laid out, comes back as it is."""
    if not nodes or any(not isinstance(n.get("position"), dict) for n in nodes):
        return nodes
    col = {n["id"]: round(n["position"]["x"] / COL_GAP) for n in nodes}
    first, last = min(col.values()), max(col.values())
    count = last - first + 1
    if count <= cols:
        return nodes
    per = -(-count // (-(-count // cols)))  # the same number of columns in every band but the last
    ys = [n["position"]["y"] for n in nodes]
    band_gap = (max(ys) - min(ys)) + BAND_GAP
    return [{**n, "position": {"x": ((col[n["id"]] - first) % per) * COL_GAP,
                               "y": n["position"]["y"] + ((col[n["id"]] - first) // per) * band_gap}}
            for n in nodes]


def _params(raw, where: str) -> list[dict]:
    out = []
    for p in raw or []:
        if not isinstance(p, dict) or p.get("name") is None or p.get("value") is None:
            raise GraphError(f"{where}: params must be a list of {{name, value}}.")
        try:
            out.append({"name": str(p["name"]), "value": float(p["value"])})
        except (TypeError, ValueError):
            raise GraphError(f"{where}: parameter '{p['name']}' must be a number.") from None
    return out


def _inline_model(model: dict, where: str) -> dict:
    """Flesh out an inline ``{distribution_id, params}`` model."""
    from backend import fitting
    from backend.services import rbd_mixture

    dist = str(model.get("distribution_id") or model.get("distribution") or "").strip()
    if dist == rbd_mixture.MIXTURE_ID:
        # Two failure modes (#318): base_distribution_id + numbered params.
        try:
            return rbd_mixture.normalize(model, where)
        except rbd_mixture.MixtureError as exc:
            raise GraphError(str(exc)) from None
    if not dist:
        raise GraphError(f"{where}: the model needs a distribution_id (or a saved_model_id).")
    try:
        dist_id = fitting.resolve_distribution_id(dist)
    except fitting.FitError:
        raise GraphError(
            f"{where}: unsupported distribution '{dist}' — use one of {', '.join(fitting.DISTRIBUTIONS)}."
        ) from None
    params = _params(model.get("params"), where)
    if not params and model.get("mean") is not None:
        params = _params_from_mean(dist_id, model, where)
    if not params:
        raise GraphError(f"{where}: the model needs params, e.g. [{{\"name\": \"alpha\", \"value\": 900}}].")
    try:
        fitting.param_values(dist_id, params, where)  # SurPyval names only
    except fitting.FitError as exc:
        raise GraphError(str(exc)) from None
    out = {
        "source": "params",
        "distribution": fitting.DISTRIBUTIONS[dist_id]["name"],
        "distribution_id": dist_id,
        "params": params,
    }
    extras = _extras(model.get("extras"), where)
    if extras:
        out["extras"] = extras
    if model.get("placeholder"):
        out["placeholder"] = True
    return out


def _params_from_mean(dist_id: str, model: dict, where: str) -> list[dict]:
    """A model given as its ``mean`` (an MTBF or MTTR) and the shape or spread
    in ``given`` (#299): SurPyval's parameters with that mean."""
    from backend.services import rbd_block_inputs

    given = model.get("given") or {}
    if not isinstance(given, dict):
        raise GraphError(f"{where}: given must be an object, e.g. {{\"beta\": 1.6}}.")
    try:
        return rbd_block_inputs.from_mean(dist_id, model.get("mean"), given)["params"]
    except rbd_block_inputs.BlockInputError as exc:
        raise GraphError(f"{where}: {exc}") from None


def _extras(raw, where: str) -> dict:
    """A model's fitted extras the analysis rebuilds it with: an offset
    ``gamma``, an LFP ``p``, a zero-inflation ``f0`` (finite numbers) and a known
    hazard ratio ``hr`` (above 0: "Adjust for conditions")."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise GraphError(f"{where}: extras must be an object of gamma, p, f0 and hr.")
    out = {}
    for key in ("gamma", "p", "f0", "hr"):
        value = raw.get(key)
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise GraphError(f"{where}: {key} must be a number.") from None
        if isinstance(value, bool) or not math.isfinite(number):
            raise GraphError(f"{where}: {key} must be a finite number.")
        if key == "hr" and not number > 0:
            raise GraphError(f"{where}: hr, the hazard ratio, must be above 0.")
        out[key] = number
    return out


def _positions(nodes: list) -> Optional[dict]:
    """``{id: position}`` when every node already has a finite ``{x, y}``
    (a diagram drawn elsewhere keeps its layout), else None."""
    out = {}
    for n in nodes:
        pos = n.get("position") if isinstance(n, dict) else None
        if not isinstance(pos, dict):
            return None
        try:
            x, y = float(pos.get("x")), float(pos.get("y"))
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        out[str(n.get("id") or "").strip()] = {"x": x, "y": y}
    return out


def _joint_unit(raw, saved, where: str) -> dict:
    """A condition-based block's unit: ``{"id"}`` (a running unit of the
    saved joint model) or ``{"age", "markers": [[age, value], ...],
    "covariates": {name: value}}`` (``readings`` is taken for ``markers``)."""
    if not isinstance(raw, dict) or not raw:
        raise GraphError(
            f"{where}: model “{saved.name}” is a condition-based (joint) model: give joint_unit, either "
            '{"id": "<running unit id>"} or {"age": <age now since new>, "readings": [[age, value], ...], '
            '"covariates": {...}}.')
    if raw.get("id") not in (None, ""):
        units = (getattr(saved, "serialized", None) or {}).get("units") or {}
        uid = str(raw["id"])
        if uid not in units:
            shown = ", ".join(list(units)[:8]) or "none"
            raise GraphError(f"{where}: {uid!r} isn't a running unit of “{saved.name}” (running units: {shown}).")
        return {"id": uid}
    try:
        age = float(raw.get("age"))
    except (TypeError, ValueError):
        raise GraphError(f"{where}: joint_unit needs the unit's age now (since new), or a running unit's id.") from None
    if not math.isfinite(age) or age < 0:
        raise GraphError(f"{where}: joint_unit age must be 0 or more.")
    readings = raw.get("markers", raw.get("readings")) or []
    if isinstance(readings, dict):
        readings = [[a, v] for a, v in readings.items()]
    try:
        markers = [[float(a), float(v)] for a, v in readings]
    except (TypeError, ValueError):
        raise GraphError(f"{where}: joint_unit readings are [age, value] pairs of numbers.") from None
    covs = raw.get("covariates") or {}
    if not isinstance(covs, dict):
        raise GraphError(f"{where}: joint_unit covariates are an object, {{name: value}}.")
    try:
        covariates = {str(k): float(v) for k, v in covs.items()}
    except (TypeError, ValueError):
        raise GraphError(f"{where}: joint_unit covariates must be numbers.") from None
    return {"age": age, "markers": markers, "covariates": covariates}


def two_clocks_words(results: dict) -> dict:
    """How to say a saved two-clock model's clocks (``two_clocks.results_words``)."""
    from backend import two_clocks  # here: it loads SurPyval

    return two_clocks.results_words(results)


def _saved_model(model_id: str, where: str, resolve_saved_model, joint_unit=None) -> dict:
    """The builder model-picker shape for a saved model reference."""
    saved = resolve_saved_model(model_id) if resolve_saved_model else None
    if saved is None:
        raise GraphError(f"{where}: saved model '{model_id}' not found.")
    r = saved.results or {}
    if saved.kind == "joint":
        # A condition-based block: one unit of the joint model, given its readings.
        return {
            "source": "joint",
            "kind": "joint",
            "modelId": saved.id,
            "name": saved.name,
            "distribution": "Condition and life",
            "unit": r.get("unit") or "",
            "joint_unit": _joint_unit(joint_unit, saved, where),
        }
    if saved.kind == "nonparametric":
        # RePyability 0.12 refuses a non-parametric node in a diagram.
        raise GraphError(
            f"{where}: model “{saved.name}” is non-parametric ({r.get('distribution') or 'an empirical estimate'}), "
            "which an RBD block can't take. Fit a parametric distribution (Weibull, say) to the same "
            "data and use that, or give distribution_id + params inline."
        )
    if saved.kind == "two_clock":
        # Two clocks: the block's usage rate (second clock per unit of the first) turns it into a life.
        return {
            "source": "saved",
            "kind": "two_clock",
            "modelId": saved.id,
            "name": saved.name,
            "distribution": r.get("distribution"),
            "distribution_id": r.get("distribution_id") or saved.distribution_id,
            "params": [{"name": p.get("name"), "value": p.get("value")} for p in (r.get("params") or [])],
            "unit": r.get("unit") or "",
            "default_rate": r.get("default_rate"),
            # How to say its clocks ("landings per hour"): a model saved before the unit existed reads starts.
            "clocks": two_clocks_words(r),
        }
    if saved.kind == "per_demand":
        # A per-demand (one-shot) fit: its chance per demand, with the bound from its test counts.
        from backend.services import rbd_one_shot

        return rbd_one_shot.from_saved(saved)
    if saved.kind not in ("distribution", "regression"):
        raise GraphError(
            f"{where}: model “{saved.name}” is a {saved.kind} model — RBD blocks need a "
            "life distribution; give distribution_id + params inline instead."
        )
    return {
        "source": "saved",
        "kind": saved.kind,
        "modelId": saved.id,
        "name": saved.name,
        "distribution": r.get("distribution"),
        "distribution_id": r.get("distribution_id") or saved.distribution_id,
        "params": [{"name": p.get("name"), "value": p.get("value")} for p in (r.get("params") or [])],
        "extras": r.get("extras"),
        "covariates": (r.get("functions") or {}).get("covariates") or [],
        "unit": r.get("unit") or "",
        # A mixture fit's modes (#318): the distribution each follows.
        **({"base_distribution_id": r.get("base_distribution_id") or "weibull", "mixture": r.get("mixture")}
           if r.get("distribution_id") == "mixture" else {}),
    }


def _model(model, where: str, resolve_saved_model) -> dict:
    if not isinstance(model, dict):
        raise GraphError(f"{where}: model must be an object.")
    if model.get("wear_model_id"):
        # The MCP spelling of a block linked to a saved wear-process model (gamma or Wiener).
        model = {**{k: v for k, v in model.items() if k != "wear_model_id"}, "kind": "wear",
                 "saved_model_id": str(model["wear_model_id"])}
    if model.get("kind") == "subsystem" or model.get("subsystem_rbd_id"):
        # A standby block's unit that is a whole saved diagram (duty/standby pump sets).
        ref = model.get("rbd") if isinstance(model.get("rbd"), dict) else {}
        sub_id = str(model.get("subsystem_rbd_id") or ref.get("id") or "").strip()
        if not sub_id:
            raise GraphError(f"{where}: a sub-system unit needs subsystem_rbd_id (the saved RBD it is).")
        name = model.get("name") or ref.get("name")
        return {"kind": "subsystem", "rbd": {"id": sub_id, **({"name": str(name)} if name else {})}}
    if model.get("kind") == "bound":
        # A covariate model with some covariates left open at its position (covariate_binding.py):
        # the binding as given; the block's and the diagram's values fill the rest at calculation.
        b = model.get("binding")
        if not isinstance(b, dict) or b.get("source") not in ("nswc", "library", "component", "alt", "ph") or not b.get("ref"):
            raise GraphError(f"{where}: a bound model needs binding {{source: nswc, library, component, alt or ph, ref, "
                             "fixed}}.")
        out = {"kind": "bound", "binding": {"source": b["source"], "ref": str(b["ref"]),
                                            "fixed": dict(b.get("fixed") or {}), "roles": dict(b.get("roles") or {})}}
        for key in ("name", "position"):
            if model.get(key):
                out[key] = model[key]
        return out
    from backend.services import rbd_degrading

    if model.get("stages") and not model.get("kind") and not model.get("distribution_id"):
        model = {**model, "kind": rbd_degrading.KIND}  # an agent's stages, kind left out
    if rbd_degrading.is_degrading(model):
        # Stages, each a capacity and a life model (any a block takes): each life normalised as a block's.
        try:
            return rbd_degrading.normalise(model, where, lambda m, w: _model(m, w, resolve_saved_model))
        except rbd_degrading.DegradingError as exc:
            raise GraphError(str(exc)) from None
    from backend.services import rbd_one_shot

    if rbd_one_shot.is_one_shot(model) and not (model.get("saved_model_id") or model.get("modelId")
                                                 or model.get("model_id")):
        # A chance per demand (a one-shot block), typed or from a library record.
        try:
            return rbd_one_shot.normalise(model, where)
        except rbd_one_shot.OneShotError as exc:
            raise GraphError(str(exc)) from None
    from backend.services import rbd_wear

    if rbd_wear.is_wear(model):
        # A wear process to a limit (gamma or Wiener), typed or linked to a saved wear-process model
        # (the Degradation page's), whose current fit every read and analysis puts in
        # (rbd_live_models): its settings as given, checked.
        link = rbd_wear.linked_id(model)
        if link and not any(model.get(k) not in (None, "") for k in ("alpha", "beta", "mu", "sigma")):
            # Linked by id alone (an agent's saved_model_id): the model's fit fills it on refresh.
            return {"kind": "wear", "source": "saved", "modelId": link,
                    **{k: str(model[k])[:40] for k in ("name",) if model.get(k)}}
        try:
            s = rbd_wear.spec(model, where)
        except rbd_wear.WearError as exc:
            raise GraphError(str(exc)) from None
        names = ("alpha", "beta") if s["process"] == "gamma" else ("mu", "sigma")
        out = {"kind": "wear", "source": "saved" if link else "params", "process": s["process"],
               names[0]: s["a"], names[1]: s["b"], "threshold": s["threshold"]}
        if link:
            out["modelId"] = link
        if s["y0"]:
            out["y0"] = s["y0"]
        for key in ("unit", "level_unit", "name"):
            if model.get(key):
                out[key] = str(model[key])[:40]
        return out
    if model.get("repairable_form") and not model.get("form"):  # the MCP spelling
        model = {**model, "kind": "repairable", "form": model["repairable_form"],
                 **({"options": model["repairable_options"]} if model.get("repairable_options") else {})}
    if model.get("kind") == "repairable" or model.get("repairable_model_id"):
        return _repairable_model(model, where, resolve_saved_model)
    saved_id = model.get("saved_model_id") or model.get("modelId") or model.get("model_id")
    if saved_id:
        out = _saved_model(str(saved_id), where, resolve_saved_model, model.get("joint_unit"))
        if out.get("kind") == rbd_one_shot.KIND:  # a saved per-demand fit: its demands are the block's
            try:
                return rbd_one_shot.normalise({**out, **{k: model[k] for k in (
                    "demands", "demand_rate", "demand_rate_unit", "demands_per") if model.get(k) not in (None, "")}}, where)
            except rbd_one_shot.OneShotError as exc:
                raise GraphError(str(exc)) from None
        if out.get("kind") == "joint":
            if model.get("distribution_id") or model.get("params"):
                raise GraphError(f"{where}: a condition-based block takes saved_model_id and joint_unit only.")
            return out
        if out.get("kind") == "two_clock":
            rate = model.get("usage_rate")
            if rate not in (None, ""):
                from backend import two_clocks

                try:
                    out["usage_rate"] = two_clocks.check_rate(rate, out.get("clocks"))
                except two_clocks.TwoClockError as exc:
                    raise GraphError(f"{where}: {exc}") from None
            for key in ("usage_rate_source", "placeholder"):
                if model.get(key):
                    out[key] = model[key]
            return out
        if model.get("source") != "saved" and _inline_disagrees(model, out):
            # The compact form get kind rbd returns repeats a saved model's own
            # distribution + params, so those round-trip; different ones are
            # a conflict, never silently dropped.
            raise GraphError(
                f"{where}: give exactly one of saved_model_id or distribution_id + params — the inline "
                f"values disagree with the saved model “{out.get('name')}”. Drop them to use the saved "
                "model, or drop saved_model_id to use them.")
        if model.get("placeholder"):
            out["placeholder"] = True
        return _with_usage_rate(out, model, where)
    return _with_usage_rate(_inline_model(model, where), model, where)


def _with_usage_rate(out: dict, model: dict, where: str) -> dict:
    """``out`` with the block's usage rate (``usage_rate``: the model's units per diagram unit, 30
    cycles per hour), for a model counted in another kind of unit from the diagram's."""
    raw = model.get("usage_rate")
    if raw in (None, ""):
        return out
    try:
        rate = float(raw)
    except (TypeError, ValueError):
        rate = None
    if isinstance(raw, bool) or rate is None or not math.isfinite(rate) or rate <= 0:
        raise GraphError(f"{where}: usage_rate is how many of the model's units the block uses per unit of the "
                         "diagram (30 cycles per hour is 30): a number above 0.")
    return {**out, "usage_rate": rate}


def _repairable_model(model: dict, where: str, resolve_saved_model) -> dict:
    """A fitted repairable model as a block (#367, :mod:`.rbd_repairable_blocks`): a saved one by
    ``repairable_model_id`` (resolved owner-scoped, as the picker stores it), or its form and
    parameters inline."""
    from backend.services import rbd_repairable_blocks as rrb
    from backend.services.rbd_analysis import AnalysisError

    saved_id = model.get("repairable_model_id") or (model.get("modelId") if model.get("source") == "saved" else None)
    try:
        if saved_id:
            doc = resolve_saved_model(rrb.PREFIX + str(saved_id)) if resolve_saved_model else None
            if doc is None:
                if model.get("form") and model.get("params"):  # no resolver here: kept as stored
                    kept = {k: model[k] for k in ("name", "form", "params", "options", "unit") if k in model}
                    return {**kept, "kind": "repairable", "source": "saved", "modelId": str(saved_id)}
                raise GraphError(f"{where}: saved repairable model '{saved_id}' not found (list kind "
                                 "recurrent_models).")
            return rrb.persisted(doc, where)
        out = {"kind": "repairable", "source": "params", "form": model.get("form"),
               "params": [{"name": str(p.get("name")), "value": p.get("value")}
                          for p in model.get("params") or [] if isinstance(p, dict)]}
        if model.get("options"):
            out["options"] = dict(model["options"])
        out["name"] = str(model.get("name") or rrb.NAMES.get(out["form"]) or "Repairable model")[:120]
        rrb.build_from_params(out, where)  # checks the form and parameters
        return out
    except AnalysisError as exc:
        raise GraphError(str(exc)) from None


def _inline_disagrees(model: dict, saved: dict) -> bool:
    """Whether a compact model's inline distribution/params differ from the
    saved model it also references."""
    from backend import fitting

    dist = model.get("distribution_id") or model.get("distribution")
    if dist == "mixture" or saved.get("distribution_id") == "mixture":
        if dist and dist != saved.get("distribution_id"):
            return True
    elif dist:
        try:
            if fitting.resolve_distribution_id(str(dist)) != saved.get("distribution_id"):
                return True
        except fitting.FitError:
            return True
    if model.get("params"):
        mine = {str(p.get("name")): p.get("value") for p in model["params"] if isinstance(p, dict)}
        theirs = {str(p.get("name")): p.get("value") for p in saved.get("params") or []}
        if set(mine) != set(theirs):
            return True
        for name, value in mine.items():
            try:
                if abs(float(value) - float(theirs[name])) > 1e-9 * max(1.0, abs(float(theirs[name]))):
                    return True
            except (TypeError, ValueError):
                return True
    return False


def normalize_model(model, where: str, resolve_saved_model=None) -> dict:
    """A compact non-repairable model (inline, or a ``saved_model_id``) in the persisted shape."""
    return _model(model, where, resolve_saved_model)


def normalize_repair(repair, where: str) -> dict:
    """A compact time-to-repair model (inline only) in the persisted shape."""
    if not isinstance(repair, dict):
        raise GraphError(f"{where}: repair must be an object.")
    return _inline_model(repair, f"{where} repair")


def normalize_node(raw, resolve_saved_model: Optional[Callable[[str], object]] = None) -> dict:
    """One compact (or persisted) node in the persisted builder shape, without
    a position (:func:`layout_graph` places it). Raises :class:`GraphError`."""
    if not isinstance(raw, dict):
        raise GraphError("each node must be an object.")
    nid = str(raw.get("id") or "").strip()
    ntype = str(raw.get("type") or "").strip()
    if not nid:
        raise GraphError("every node needs an id.")
    if ntype not in NODE_TYPES:
        raise GraphError(f"node '{nid}': type must be one of {', '.join(NODE_TYPES)}.")

    data = dict(raw.get("data") or {})
    for key in ("label", "model", "repair", "n", "k", "spares", "cold", "dormancy",
                "standbyModel", "startProb", "runningModels", "spareModels", "simulate",
                "repeat_of", "separate_from", "state") + MAINTENANCE_KEYS + CAPACITY_KEYS + COVARIATE_KEYS:
        if raw.get(key) is not None and key not in data:
            data[key] = raw[key]
    if raw.get("subsystem_rbd_id") and "rbd" not in data:
        data["rbd"] = {"id": str(raw["subsystem_rbd_id"])}
    where = f"node '{data.get('label') or nid}'"
    if data.get("model") is not None:
        data["model"] = normalize_model(data["model"], where, resolve_saved_model)
    if data.get("standbyModel") is not None:
        data["standbyModel"] = normalize_model(data["standbyModel"], f"{where} spare", resolve_saved_model)
    for key, what in (("runningModels", "running unit"), ("spareModels", "spare")):
        if data.get(key) is None:
            continue
        if not isinstance(data[key], list):
            raise GraphError(f"{where}: {key} must be a list of models (null keeps the block's model).")
        data[key] = [normalize_model(m, f"{where} {what} {i + 1}", resolve_saved_model) if m is not None else None
                     for i, m in enumerate(data[key])]
    if ntype != "standby" and (data.get("model") or {}).get("kind") == "subsystem":
        raise GraphError(f"{where}: a whole saved RBD is a sub-system block (type subsystem, subsystem_rbd_id); "
                         "only a standby block takes one as a unit's model.")
    if data.get("simulate") is not None:
        data["simulate"] = bool(data["simulate"]) or None
        if data["simulate"] is None:
            data.pop("simulate")
    if data.get("repair") is not None:
        data["repair"] = normalize_repair(data["repair"], where)
    if raw.get("covariate_schedules") is not None and "covariate_schedules" not in data:
        data["covariate_schedules"] = raw["covariate_schedules"]
    if data.get("covariate_schedules") is not None:  # #52
        from backend.services import rbd_tvc

        try:
            data["covariate_schedules"] = rbd_tvc.on_node(data, ntype)
        except rbd_tvc.ScheduleError as exc:
            raise GraphError(f"{where}: {exc}") from None
        if data["covariate_schedules"] is None:
            del data["covariate_schedules"]
    for key in ("costs", "preventive", "inspection", "repair_quality", "replacement") + COVARIATE_KEYS:
        if data.get(key) is not None and not isinstance(data[key], dict):
            raise GraphError(f"{where}: {key} must be an object.")
    if isinstance(data.get("repair_quality"), dict) and data["repair_quality"].get("model", "perfect") == "perfect" \
            and data["repair_quality"].get("replace_after") is None:
        data.pop("repair_quality")  # perfect repair is the default (#68)
    if data.get("maintenance_group") is not None and not isinstance(data["maintenance_group"], str):
        raise GraphError(f"{where}: maintenance_group must be a group name.")
    if data.get("preventive") or data.get("inspection"):
        # A task's unit (#365): "calendar" or "operating" (running hours); a replacement saved with
        # operating_interval is read as a running-hours one, with the same numbers.
        from backend.services import rbd_maintenance

        data = rbd_maintenance.with_task_basis(data)
        for key in ("preventive", "inspection"):
            basis = (data.get(key) or {}).get("basis")
            if basis is not None and basis not in rbd_maintenance.BASES:
                raise GraphError(f"{where}: {key}.basis must be “calendar” or “operating” (running hours).")
            if basis == "calendar":
                data[key] = {k: v for k, v in data[key].items() if k != "basis"}
    for key in ("preventive", "inspection"):
        spec = data.get(key)
        if spec and isinstance(spec.get("duration"), dict):
            data[key] = {**spec, "duration": _inline_model(spec["duration"], f"{where} {key} duration")}
    check_counts(ntype, data, where)
    _check_capacity(ntype, data, where)
    check_state(ntype, data, where)
    if not data.get("label"):
        data["label"] = "Input" if ntype == "input" else "Output" if ntype == "output" else nid

    node = {"id": nid, "type": ntype, "data": data}
    if ntype == "input":
        node.update(sourcePosition="right", deletable=False, className="rbd-node rbd-io")
    elif ntype == "output":
        node.update(targetPosition="left", deletable=False, className="rbd-node rbd-io")
    return node


def _check_capacity(ntype: str, data: dict, where: str) -> None:
    """A block's capacity, checked and stored as :mod:`.rbd_capacity` reads
    it (#122)."""
    from backend.services import rbd_capacity

    if data.get("capacity") in (None, "", []):
        data.pop("capacity", None)
        return
    if ntype not in rbd_capacity.CAPACITY_TYPES + rbd_capacity.COUNT_TYPES:
        raise GraphError(f"{where}: only component, series, parallel (each unit's) and standby blocks take a capacity.")
    try:
        data["capacity"] = rbd_capacity.parse_capacity(data["capacity"], where)
    except rbd_capacity.CapacityError as exc:
        raise GraphError(str(exc)) from None


def make_edge(source: str, target: str, edge_id: str) -> dict:
    """A persisted builder edge source -> target."""
    return {"id": edge_id, "source": source, "target": target, "type": "smoothstep", "markerEnd": dict(_ARROW)}


def normalize_graph(
    graph: dict,
    resolve_saved_model: Optional[Callable[[str], object]] = None,
) -> dict:
    """Turn a compact ``{nodes, edges, unit, repairable?}`` into the persisted
    builder shape, laid out left to right — unless every node already has a
    ``position`` (a diagram drawn elsewhere, e.g. a RePyability JSON file
    Reliafy wrote), which is kept. Raises :class:`GraphError` with a fixable
    message."""
    raw_nodes = graph.get("nodes") or []
    raw_edges = graph.get("edges") or []
    check_size(raw_nodes, raw_edges)

    nodes, seen = [], set()
    for raw in raw_nodes:
        if isinstance(raw, dict) and str(raw.get("id") or "").strip() in seen:
            raise GraphError(f"duplicate node id '{str(raw['id']).strip()}'.")
        node = normalize_node(raw, resolve_saved_model)
        seen.add(node["id"])
        nodes.append(node)

    _, problems = rbd_repeats.find_repeats(nodes)
    if problems:
        raise GraphError(next(iter(problems.values())))

    edges = []
    for i, e in enumerate(raw_edges):
        if not isinstance(e, dict) or not e.get("source") or not e.get("target"):
            raise GraphError("each edge needs a source and a target node id.")
        src, tgt = str(e["source"]), str(e["target"])
        for end in (src, tgt):
            if end not in seen:
                raise GraphError(f"edge {src} -> {tgt} references unknown node '{end}'.")
        edges.append(make_edge(src, tgt, e.get("id") or f"e-{src}-{tgt}-{i}"))

    positions = _positions(raw_nodes) if raw_nodes else None
    if positions is not None:
        placed = [{**n, "position": positions[n["id"]]} for n in nodes]
    else:
        placed = arrange(nodes, edges, network=bool(graph.get("network")))
    out = {"nodes": placed, "edges": edges, "unit": str(graph.get("unit") or "")}
    if graph.get("repairable"):
        out["repairable"] = True
    if graph.get("ccf_groups"):
        out["ccf_groups"] = graph["ccf_groups"]
    for key in DIAGRAM_KEYS:
        if graph.get(key):
            out[key] = graph[key]
    if out.get("conditions") is not None:
        out["conditions"] = _conditions(out["conditions"])
    if graph.get("production"):
        from backend.services import rbd_capacity

        try:
            production = rbd_capacity.parse_production(graph["production"])
        except rbd_capacity.CapacityError as exc:
            raise GraphError(str(exc)) from None
        if production:
            out["production"] = production
    _carry_mission(graph, out)
    return out


def _carry_mission(graph: dict, out: dict) -> None:
    """A phased mission's phases and a network's terminals (#160), cleaned."""
    from backend.services import rbd_network, rbd_phases

    rbd_phases.carry(graph, out)
    rbd_network.carry(graph, out)


def _conditions(raw) -> list:
    """The diagram's Use and Environment values (covariate_binding.py): [{name, role, unit,
    value}], each named once; a bound block's open covariate takes the one matching it."""
    if not isinstance(raw, list):
        raise GraphError("conditions is a list of {name, role (use or environment), unit, value}.")
    out, seen = [], set()
    for c in raw:
        if not isinstance(c, dict) or not str(c.get("name") or "").strip():
            raise GraphError("each condition needs a name.")
        name = " ".join(str(c["name"]).split())[:80]
        if name.lower() in seen:
            raise GraphError(f"the condition '{name}' is named twice.")
        seen.add(name.lower())
        role = c.get("role") or "environment"
        if role not in ("use", "environment"):
            raise GraphError(f"condition '{name}': role is use or environment.")
        value = c.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float, str)) or (
                isinstance(value, float) and not math.isfinite(value)):
            raise GraphError(f"condition '{name}': value must be a number (or a choice).")
        out.append({"name": name, "role": role, "unit": str(c.get("unit") or "")[:40], "value": value})
    return out


def _compact_model(m: dict) -> dict:
    """A persisted model in the compact shape an assistant reads."""
    cm = {"distribution_id": m.get("distribution_id"), "params": m.get("params")}
    if m.get("base_distribution_id"):
        cm["base_distribution_id"] = m["base_distribution_id"]  # a mixture's modes (#318)
    if m.get("modelId"):
        cm["saved_model_id"] = m["modelId"]
    if m.get("kind") == "joint":  # a condition-based block: its unit
        cm = {"saved_model_id": m.get("modelId"), "joint_unit": m.get("joint_unit")}
    if m.get("kind") == "bound":  # covariates left open at its position
        cm = {"kind": "bound", "binding": m.get("binding")}
    if m.get("kind") == "subsystem":  # a standby unit that is a saved diagram
        cm = {"kind": "subsystem", "subsystem_rbd_id": (m.get("rbd") or {}).get("id")}
    if m.get("kind") == "repairable":  # a fitted repairable model (#367)
        cm = {"repairable_form": m.get("form"), "params": m.get("params")}
        if m.get("options"):
            cm["repairable_options"] = m["options"]
        if m.get("source") == "saved" and m.get("modelId"):
            cm["repairable_model_id"] = m["modelId"]
    if m.get("kind") == "wear":  # a wear process to a limit
        cm = {k: m[k] for k in ("kind", "process", "alpha", "beta", "mu", "sigma", "threshold", "y0", "unit",
                                "level_unit") if m.get(k) is not None}
        if str(m.get("modelId") or "").startswith("degradation:"):
            cm["wear_model_id"] = m["modelId"].split(":", 1)[1]
    if m.get("kind") == "per_demand":  # a one-shot block: its chance per demand and its demands
        cm = {k: m[k] for k in ("kind", "reliability", "demands", "demand_rate", "demand_rate_unit", "demands_per", "bound")
              if m.get(k) is not None}
        if m.get("modelId"):
            cm["saved_model_id"] = m["modelId"]
    if m.get("kind") == "degrading":  # stages, each a capacity and a life in the same compact form
        cm = {"kind": "degrading", "stages": [
            {"capacity": st.get("capacity"),
             "model": _compact_model(st["model"]) if isinstance(st.get("model"), dict) else st.get("model")}
            for st in m.get("stages") or [] if isinstance(st, dict)]}
    if m.get("placeholder"):
        cm["placeholder"] = True
    if m.get("usage_rate") and m.get("kind") in (None, "", "distribution", "regression"):
        cm["usage_rate"] = m["usage_rate"]  # its units per diagram unit (30 cycles per hour)
    if m.get("extras") and not m.get("modelId"):
        cm["extras"] = m["extras"]
    return cm


def compact_graph(graph: dict) -> dict:
    """Strip a persisted graph to what an assistant needs to read and edit."""
    nodes = []
    for n in graph.get("nodes") or []:
        d = n.get("data") or {}
        node = {"id": n.get("id"), "type": n.get("type")}
        if d.get("label"):
            node["label"] = d["label"]
        for key in ("model", "repair", "standbyModel"):
            m = d.get(key)
            if isinstance(m, dict):
                node[key] = _compact_model(m)
        for key in ("runningModels", "spareModels"):  # standby units with models of their own
            if isinstance(d.get(key), list) and any(isinstance(m, dict) for m in d[key]):
                node[key] = [_compact_model(m) if isinstance(m, dict) else None for m in d[key]]
        for key in ("n", "k", "spares", "cold", "dormancy", "startProb", "simulate", "repeat_of", "separate_from",
                    "state") \
                + MAINTENANCE_KEYS + CAPACITY_KEYS:
            if d.get(key) is not None:
                node[key] = d[key]
        if isinstance(d.get("rbd"), dict) and d["rbd"].get("id"):
            node["subsystem_rbd_id"] = d["rbd"]["id"]
        if d.get("covariate_schedules"):  # #52
            node["covariate_schedules"] = d["covariate_schedules"]
        for key in COVARIATE_KEYS:
            if d.get(key):
                node[key] = d[key]
        nodes.append(node)
    edges = [{"source": e.get("source"), "target": e.get("target")} for e in graph.get("edges") or []]
    out = {"nodes": nodes, "edges": edges, "unit": graph.get("unit") or ""}
    if graph.get("repairable"):
        out["repairable"] = True
    if graph.get("ccf_groups"):
        out["ccf_groups"] = graph["ccf_groups"]
    for key in DIAGRAM_KEYS + PRODUCTION_KEYS:
        if graph.get(key):
            out[key] = graph[key]
    try:
        _carry_mission(graph, out)
    except GraphError:
        pass  # a malformed saved setting: left out of the compact view
    return out


def placeholder_labels(graph: dict) -> list[str]:
    """Labels of blocks whose non-repairable model is a guessed placeholder."""
    return [
        (n.get("data") or {}).get("label") or n.get("id")
        for n in graph.get("nodes") or []
        if isinstance((n.get("data") or {}).get("model"), dict) and n["data"]["model"].get("placeholder")
    ]
