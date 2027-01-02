"""Life models on positions: a position's missions, each an RBD made from its
diagram. See position_models.py.
"""

from __future__ import annotations

import logging

from backend.optional import noted
from backend.maintenance.core import errors as _errors
from backend.maintenance.position_model_store import fetcher, _placeholders
from backend.maintenance.position_rbd_rows import (
    built_rbd_link, _count_measure, MAX_NEST, _tree_graph, _tree_parts,
)

#: Keys of a position's diagram a mission's copy of it leaves behind (its missions and links).
_NOT_COPIED = ("phases", "missions", "mission_name", "mission_of")
#: What a repairable diagram has that a mission (non-repairable, phased) doesn't use: the diagram's
#: crews, groups and costs, and each block's repair, planned work and costs.
_REPAIR_DIAGRAM_KEYS = ("repairable", "repair_crews", "maintenance_groups", "costs")
_REPAIR_BLOCK_KEYS = ("repair", "instant_repair", "preventive", "inspection", "duty", "crew_priority",
                      "maintenance_group", "tree_settings", "tree_plan", "costs", "spares")


def _model_measure(doc) -> str | None:
    """What a saved model's phases would count besides time, as written: a life on two clocks its
    second clock (starts), a life in landings or cycles that unit; None for a life in time."""
    if doc is None:
        return None
    r = doc.results or {}
    if doc.kind == "two_clock":
        from backend import two_clocks

        word = two_clocks.results_words(r)["second_word"]
        return word[:1].upper() + word[1:] if word else None
    unit = r.get("unit")
    if doc.kind in ("distribution", "regression") and _count_measure(unit):
        return str(unit).strip()
    return None


def mission_measures(m, db, owners, hidden, position_id: str, link_id: str | None = None,
                     tree: bool = False) -> dict:
    """The measures besides time (landings, starts) a new mission's phases would count, before it is
    made, so the New mission form can ask for them with its length (usage counts are phase behaviour,
    Derryn 1 Dec 2026): from the RBD it would copy (``link_id`` an RBD), the one model it would fly
    (``link_id`` a model row, or a position with nothing inside), else the models in use at the
    positions inside. {measures: [as written]}."""
    from backend.services import rbd_missions
    from backend.units import normalize_unit

    p = m._get(position_id, "Position")
    fetch = fetcher(db, owners, hidden)
    seen: dict[str, str] = {}

    def add(word):
        if word and normalize_unit(word) not in seen:
            seen[normalize_unit(word)] = word

    on = None
    if link_id:
        on = next((x for x in m.all_position_models() if x.get("id") == link_id), None)
    if on is not None and on.get("model_type") == "rbd":
        doc = fetch("rbd", on.get("model_id"))
        for word in rbd_missions.counted_measures((doc.graph if doc is not None else None) or {}):
            add(word)
        return {"measures": list(seen.values())}
    if on is not None:
        add(_model_measure(fetch(on["model_type"], on["model_id"]) if on.get("model_type") == "model" else None))
        return {"measures": list(seen.values())}
    kids = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    if not kids:
        x = m.in_use_link(p["id"])
        add(_model_measure(fetch("model", x["model_id"]) if x and x.get("model_type") == "model" else None))
        return {"measures": list(seen.values())}
    if not tree:
        src = _mission_source_rbd(m, fetch, position_id)
        if src is not None:
            for word in rbd_missions.counted_measures(src.graph or {}):
                add(word)
            return {"measures": list(seen.values())}

    def walk(pid: str, depth: int = 0):
        if depth > MAX_NEST:
            return
        for c in m.s.inn(m.org, pid, "PART_OF"):
            if c["label"] != "Position" or c.get("retired"):
                continue
            x = m.in_use_link(c["id"])
            if x and x.get("model_type") == "model":
                add(_model_measure(fetch("model", x["model_id"])))
            elif not x:
                walk(c["id"], depth + 1)

    walk(position_id)
    return {"measures": list(seen.values())}


def _mission_source_rbd(m, fetch, position_id: str):
    """The position's own RBD a mission starts from: the one in use, else the one built there, else
    the first linked; never a network (a mission isn't flown on one). None where it has none."""
    links = [x for x in m.position_models(position_id) if x.get("model_type") == "rbd"]
    built = built_rbd_link(links)
    links.sort(key=lambda x: (not x.get("in_use"), x is not built))
    for x in links:
        doc = fetch("rbd", x["model_id"])
        if doc is not None and not (doc.graph or {}).get("network"):
            return doc
    return None


def _mission_copy(graph: dict) -> tuple[dict, bool]:
    """A copy of a position's diagram for a mission, wired as it is (redundancy stays redundancy):
    its missions left behind and, from a repairable diagram, its repairs and planned work (a phased
    mission is non-repairable). (graph, was repairable)."""
    repairable = bool((graph or {}).get("repairable"))
    drop = _NOT_COPIED + (_REPAIR_DIAGRAM_KEYS if repairable else ())
    out = {k: v for k, v in (graph or {}).items() if k not in drop}
    if repairable:
        out["nodes"] = [{**n, "data": {k: v for k, v in (n.get("data") or {}).items() if k not in _REPAIR_BLOCK_KEYS}}
                        if isinstance(n, dict) else n for n in out.get("nodes") or []]
    return out, repairable


def _mission_blocks(db, owners, hidden, graph: dict) -> tuple[dict, list[str]]:
    """A mission's own diagram with every sub-system block expanded into its own blocks, wired as they
    are inside it (rbd_flatten), so each phase can set the votes, standby and not-needed of the
    blocks inside a sub-assembly; and with no made-up life left on any block (an old diagram's
    placeholder rate is taken off, so the block says it needs a model). (graph, notes)."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_flatten
    from backend.services.rbd_analysis import _invented

    fetch = fetcher(db, owners, hidden)
    notes: list[str] = []
    try:
        # Each inner block named for its sub-system ("HLP-02 › Motor"), so per-block rows (As of now,
        # importance, a phase's settings) say whose block it is (#1125).
        graph, expanded = rbd_flatten.expand(graph, lambda sid: getattr(fetch("rbd", sid), "graph", None),
                                             name_inner=True)
        if expanded:
            notes.append(f"{', '.join(expanded)} {'is' if len(expanded) == 1 else 'are'} drawn block by block, "
                         "wired as inside, so each phase can set the blocks inside "
                         f"{'it' if len(expanded) == 1 else 'them'}.")
    except rbd_flatten.FlattenError as exc:
        notes.append(f"A sub-system stays one block, so a phase can't set the blocks inside it: {exc}")
    gone = []
    nodes = []
    for n in graph.get("nodes") or []:
        data = n.get("data") or {}
        model = data.get("model") if isinstance(data.get("model"), dict) else n.get("model")
        if n.get("type") == "component" and isinstance(model, dict) and _invented(model, data):
            data = {k: v for k, v in data.items() if k != "model"}
            data["model_source"] = rbd_derive.NO_MODEL_SOURCE
            n = {k: v for k, v in n.items() if k != "model"} | {"data": data}
            gone.append(data.get("label") or n.get("id"))
        nodes.append(n)
    if gone:
        notes.append(f"No made-up life is used: {', '.join(gone[:8])} had a placeholder rate from an older "
                     "diagram, taken off, so each needs a life model (or Working under Status).")
    return {**graph, "nodes": nodes}, notes


def build_mission_rbd(m, db, owners, hidden, position_id: str, owner_id: str, name: str | None = None,
                      link_id: str | None = None, tree: bool = False, setup: dict | None = None,
                      length: dict | None = None, ref: str | None = None, counts: dict | None = None) -> dict:
    """A new mission on a position, with an RBD of its own (one RBD per mission). It starts from a
    copy of the position's own RBD where it has one (wired as drawn there: parallel trains, standby
    and k-of-n stay as they are; a repairable one loses only its repairs and planned work), else is
    built from what's inside the position as Build from what's inside builds (placeholders flagged,
    never a made-up figure; blocks with no connections or redundancy groups go in series, and the
    mission then says so until its RBD is rewired), else is one block, its own model in use
    (``built_from``: copy, tree or model).
    Saved once as "<position> — <mission>", marked ``mission_of`` the position (not linked as one
    of its models). ``link_id``: one of the position's model rows to fly it on (Add a mission on a
    model's row): an RBD is copied, the model in use is the one block. The mission remembers it
    (``mission_of.on_link``), so it shows under that model. ``link_id`` may also be an RBD on a
    position inside this one (the Missions tab's "Runs on": a saved RBD at or below). ``tree``: built
    from the positions inside, in series where nothing says what's redundant, even where the
    position has an RBD of its own. ``setup`` (rbd_missions.parse_setup: start, calendar, starting
    state) and ``length`` ({value, unit}: hours of running, or days, months or years through the
    calendar): the mission starts with one phase of that length, in the RBD's unit; ``counts``
    ({"Landings": 50}): what that phase counts besides time (its usage).
    {rbd: {id, name}, mission: summary, notes, placeholders}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph

    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
    taken = {x["name"].casefold() for x in rbd_missions.own_missions(m, db, owners, position_id)}
    if name is not None and str(name).strip():
        try:
            name = rbd_missions._name(name)
        except rbd_missions.MissionError as exc:
            raise _errors.Invalid(str(exc)) from None
        if name.casefold() in taken:
            raise _errors.Invalid(f"{p['name']} already has a mission named “{name}”: give this one its own name.")
    else:
        k = len(taken) + 1
        while f"mission {k}" in taken:
            k += 1
        name = f"Mission {k}"
    kids = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    notes, placeholders, source = [], [], "tree"
    owner = {"position_id": position_id, **({"ref": str(ref)} if ref else {})}
    on = None
    if link_id:
        on = next((x for x in m.position_models(position_id) if x.get("id") == link_id), None)
        if on is None:
            # An RBD on a position inside this one (Runs on: a saved RBD at or below).
            on = next((x for x in m.all_position_models() if x.get("id") == link_id and x.get("model_type") == "rbd"
                       and _inside(m, x.get("position_id"), position_id)), None)
        if on is None:
            raise _errors.Invalid("That model isn't on this position or inside it any more: read the models again.")
        if on.get("model_type") == "rbd":
            src = fetcher(db, owners, hidden)("rbd", on.get("model_id"))
            if src is None:
                raise _errors.Invalid("That RBD has gone or isn't shared with you, so a mission can't start from it.")
            if (src.graph or {}).get("network"):
                raise _errors.Invalid(f"{src.name} is a network, which a mission isn't flown on.")
        else:
            # Any of its life or covariate models (in use or not), however it was fitted: one block.
            src = None
            kids = []  # flown on the position's own model: one block, whatever is inside it
        owner["on_link"] = on["id"]
    elif tree:
        src = None
        if not kids:
            raise _errors.Invalid(f"{p['name']} has no positions inside to build the mission from: run it on its model "
                             "or an RBD instead.")
    else:
        src = _mission_source_rbd(m, fetcher(db, owners, hidden), position_id)
    try:
        clean_setup = rbd_missions.parse_setup({**(setup or {}), **({"length": length} if length else {})}) \
            if (setup or length) else None
    except rbd_missions.MissionError as exc:
        raise _errors.Invalid(str(exc)) from None
    if src is not None:
        graph, was_repairable = _mission_copy(src.graph or {})
        notes = [f"Started from a copy of {src.name}, wired as it is there"
                 + (" (its repairs and planned work aren't part of a mission)." if was_repairable else ".")]
        source = "copy"
        owner["from_rbd"] = src.id  # listed under that diagram on Systems › RBDs
    elif kids:
        graph, built, _, _, _ = _tree_graph(m, db, owners, hidden, position_id, inline=True)
        notes, placeholders = built["notes"], built["placeholders"]
        if rbd_missions.all_in_series(graph) and not built.get("redundancy") \
                and not (rbd_missions.said_all_needed(graph) and not built.get("ask")):
            # The tree doesn't say which positions are redundant: said on the mission until it's rewired.
            # An all-needed set (k = n) is an answer, so with one and no look-alikes left unasked, it isn't.
            owner["built_in_series"] = True
    else:
        source = "model"
        graph, note = _one_block_graph(m, db, owners, hidden, p, link=on)
        notes = [note] if note else []
    graph, more = _mission_blocks(db, owners, hidden, graph)
    notes = [*notes, *more]
    placeholders = [*placeholders, *(x for x in _placeholders(graph) if x not in placeholders)]
    owner["built_from"] = source
    graph = {**graph, "mission_of": owner, "mission_name": name}
    if clean_setup:
        graph[rbd_missions.SETUP_KEY] = clean_setup
    if clean_setup and clean_setup.get("length") and counts:
        graph = _counted_on_hours(graph, counts)
    if clean_setup and clean_setup.get("length"):
        # One phase covering its whole length, in the RBD's running time (through its calendar).
        from backend.services import mission_answers
        from backend.services.rbd_analysis import AnalysisError

        try:
            run = mission_answers.running_length(clean_setup["length"], graph.get("unit") or "",
                                                 mission_answers.clock_for(m, position_id, clean_setup),
                                                 mission_answers.mission_start(clean_setup, m.today()))
        except AnalysisError as exc:
            raise _errors.Invalid(str(exc)) from None
        graph["phases"] = [{"name": "Whole mission", "duration": round(run, 6)}]
    if counts:
        # What the mission counts besides time (landings, starts), on its first phase: usage counts are
        # phase behaviour, so no block needs a usage rate for them.
        from backend.services import rbd_phases

        if not graph.get("phases"):
            raise _errors.Invalid("Give the mission its length to count landings or starts in it.")
        try:
            usage = rbd_phases._usage(counts, "The mission")
        except rbd_phases.PhaseError as exc:
            raise _errors.Invalid(str(exc)) from None
        if usage:
            graph["phases"][0]["usage"] = usage
    if rbd_missions.simple_block(graph) is not None:
        # A plain life model's mission (its own model, or a tree of one part) is a length from a starting
        # age: its age now (read each time it's worked out, as the Calculator's "As of now") when it's
        # flown "As today", or on its own model with an item fitted; else new. FLT-J08: a truck of one
        # part flown "As today" kept no starting age, so it flew from new under an "ages today" footnote.
        wants_today = (clean_setup or {}).get("from") == "today"
        if wants_today or (source == "model" and m.current_fitment(position_id) is not None):
            graph[rbd_missions.START_KEY] = {"now": True}
    try:
        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
        rbd = rbds_service.save_rbd(db, f"{p['name']} — {name}"[:200], graph, owner_id)
    except GraphError as err:
        raise _errors.Invalid(f"The mission's RBD couldn't be made: {err}") from None
    mission = rbd_missions.find(rbd.graph or graph, rbd_missions.LEGACY_ID)
    return {"rbd": {"id": rbd.id, "name": rbd.name, "updated_at": rbd.updated_at.isoformat() if rbd.updated_at else None},
            "mission": rbd_missions.summary(rbd.graph or graph, mission), "position_id": position_id,
            "notes": notes[:20], "placeholders": placeholders, "built_from": source,
            "series_warning": rbd_missions.series_warning(rbd.graph or graph)}


def _counted_on_hours(graph: dict, counts: dict) -> dict:
    """A diagram whose unit is a count the mission's phases carry (every life in cycles or landings,
    and the New mission form's Cycles box filled): on hours, so its length is given in hours and each
    block in that count wears by what the phases count (usage counts are phase behaviour, Derryn
    1 Dec 2026). Each block keeps its own unit."""
    from backend.services import running_clock
    from backend.units import normalize_unit

    unit = graph.get("unit") or ""
    counted = {normalize_unit(k) for k, v in (counts or {}).items() if v not in (None, "")}
    if not unit or normalize_unit(unit) not in counted or running_clock.is_running_hours(unit):
        return graph
    nodes = []
    for n in graph.get("nodes") or []:
        model = (n.get("data") or {}).get("model")
        if isinstance(model, dict) and not model.get("unit") and n.get("type") in ("component", "series", "parallel") \
                and model.get("kind") not in ("per_demand", "two_clock", "subsystem"):
            n = {**n, "data": {**n["data"], "model": {**model, "unit": unit}}}
        nodes.append(n)
    return {**graph, "unit": "Hours", "nodes": nodes}


def _block_model(node: dict):
    """A block's model as a mission compares it: the saved model it uses (by id), else its own
    distribution and parameters, else its sub-diagram; None for no model."""
    data = (node or {}).get("data") or {}
    model = data.get("model") if isinstance(data.get("model"), dict) else (node or {}).get("model")
    if isinstance(model, dict):
        saved = model.get("modelId") or model.get("saved_model_id")
        if saved:
            return ("saved", str(saved), model.get("usage_rate"))
        params = [(q.get("name"), q.get("value")) if isinstance(q, dict) else q for q in model.get("params") or []]
        return ("own", model.get("kind"), model.get("distribution_id"), repr(params), model.get("unit"))
    if isinstance(data.get("rbd"), dict):
        return ("rbd", str(data["rbd"].get("id")))
    return None


def _block_model_name(node: dict) -> str:
    data = (node or {}).get("data") or {}
    model = data.get("model") if isinstance(data.get("model"), dict) else (node or {}).get("model")
    if isinstance(model, dict):
        return str(model.get("name") or model.get("distribution") or model.get("distribution_id") or "its own model")
    if isinstance(data.get("rbd"), dict):
        return str(data["rbd"].get("name") or "a sub-diagram")
    return "no model"


def _fresh_mission_graph(m, db, owners, hidden, graph: dict) -> dict | None:
    """What a mission built from a position (from the tree, or one block from its model in use)
    would be built as now, before any edit; None for one copied from an RBD or flown on a chosen
    model row (those stay on what they were given), or where it can't be built."""
    from backend.services import rbd_missions

    owner = rbd_missions.mission_of(graph or {}) or {}
    pid, source = owner.get("position_id"), owner.get("built_from")
    if not pid or owner.get("on_link") or source not in ("tree", "model"):
        return None
    try:
        p = m._get(pid, "Position")
        if source == "tree":
            fresh, _, _, _, _ = _tree_graph(m, db, owners, hidden, pid, inline=True)
        else:
            fresh, _ = _one_block_graph(m, db, owners, hidden, p)
        fresh, _ = _mission_blocks(db, owners, hidden, fresh)
    except (_errors.Invalid, _errors.NotFound):
        return None
    except Exception:  # noqa: BLE001 - a check that can't run never blocks the mission
        noted("maintenance.position_mission_rbds._fresh_mission_graph")
        return None
    return fresh


def mission_out_of_date(m, db, owners, hidden, graph: dict, fresh: dict | None = None) -> dict | None:
    """Whether a mission built from a position's tree (or its model in use) still uses the models its
    positions use now: a position's model in use changed since it was built (the mission's RBD is
    a copy, made once). {blocks: [{id, label, was, now}], added: [labels], text} or None (up to
    date, or not built from a position). Its answers then aren't called exact until it's refreshed
    (:func:`refresh_mission_rbd`)."""
    fresh = fresh if fresh is not None else _fresh_mission_graph(m, db, owners, hidden, graph)
    if not fresh:
        return None
    now = {n.get("id"): n for n in fresh.get("nodes") or [] if n.get("type") in ("component", "subsystem")}
    blocks = []
    for n in (graph or {}).get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") not in ("component", "subsystem") or n.get("id") not in now:
            continue
        new = now[n["id"]]
        if _block_model(new) is not None and _block_model(new) != _block_model(n):
            label = (n.get("data") or {}).get("label") or n.get("label") or n["id"]
            blocks.append({"id": n["id"], "label": label, "was": _block_model_name(n), "now": _block_model_name(new)})
    have = {n.get("id") for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)}
    added = [(n.get("data") or {}).get("label") or n.get("label") or n.get("id") for nid, n in now.items() if nid not in have]
    if not blocks:
        return None
    names = "; ".join(f"{b['label']} now uses {b['now']}, this mission still uses {b['was']}" for b in blocks[:4])
    more = f" (and {len(blocks) - 4} more)" if len(blocks) > 4 else ""
    from backend.services import rbd_missions

    return {"position_id": (rbd_missions.mission_of(graph or {}) or {}).get("position_id"), "blocks": blocks,
            "added": added[:8],
            "text": f"Out of date: {names}{more}. Refresh to use the models in use now; until then its figures "
                    "are from the models it was built with."}


_PHASE_BLOCK_LISTS = ("not_needed", "standby", "guaranteed")
_PHASE_BLOCK_MAPS = ("dormancy", "start_probability", "models", "votes")


def _phase_block_ids(graph: dict) -> set:
    """Every block or vote id a diagram's phases (its own and its named missions') name."""
    out: set = set()
    for ph in [*((graph or {}).get("phases") or []),
               *(p for mm in (graph or {}).get("missions") or [] if isinstance(mm, dict) for p in mm.get("phases") or [])]:
        if not isinstance(ph, dict):
            continue
        for k in _PHASE_BLOCK_LISTS:
            out |= {str(x) for x in ph.get(k) or [] if isinstance(x, (str, int))}
        for k in _PHASE_BLOCK_MAPS:
            if isinstance(ph.get(k), dict):
                out |= {str(x) for x in ph[k]}
    return out


def follow_tree_redundancy(m, db, owners, hidden, graph: dict) -> tuple[dict, list[str]] | None:
    """A mission built from its tree before the tree said which positions are redundant (its blocks
    put in series, ``built_in_series``) and not rewired since, once the tree says (a redundancy set
    made on it, as Make an RBD from this structure does): its RBD wired as the tree is now, which is
    what "Built from its positions" promises. Its blocks keep their own settings, and its phases,
    setup and name stay. (graph, the sets in words), or None: nothing to follow (not built in
    series, rewired by hand, the tree still says nothing), or a phase names a block the tree's
    wiring takes away (a standby set's members become one block), where it stays as it is and says
    to rewire."""
    from backend.services import rbd_missions
    from backend.services.rbd_graph import GraphError, normalize_graph

    owner = rbd_missions.mission_of(graph or {}) or {}
    if not owner.get("built_in_series") or owner.get("built_from") != "tree" or owner.get("on_link") \
            or not rbd_missions.all_in_series(graph):
        return None
    try:
        fresh, built, _, _, _ = _tree_graph(m, db, owners, hidden, owner["position_id"], inline=True)
    except (_errors.Invalid, _errors.NotFound):
        return None
    if not built.get("redundancy"):
        return None
    fresh, _ = _mission_blocks(db, owners, hidden, fresh)
    old = {n.get("id"): n for n in graph.get("nodes") or [] if isinstance(n, dict)}
    now_ids = {n.get("id") for n in fresh.get("nodes") or [] if isinstance(n, dict)}
    if not _phase_block_ids(graph) <= now_ids:
        return None
    # Each block the mission already had keeps its own settings (a model or status set on it), placed
    # where the tree's wiring draws it.
    nodes = [{**old[n["id"]], **({"position": n["position"]} if n.get("position") else {})}
             if n.get("id") in old and old[n["id"]].get("type") == n.get("type")
             and n.get("type") not in ("input", "output") else n for n in fresh.get("nodes") or []]
    sets = [f"{g['name']}, {g['k']} of {g['n']} needed" + (" (standby)" if g.get("mode") == "standby" else "")
            for g in built["redundancy"]][:8]
    mission_of = {k: v for k, v in (graph.get("mission_of") or {}).items() if k != "built_in_series"}
    mission_of["wired_from_tree"] = sets
    out = {**graph, "nodes": nodes, "edges": fresh.get("edges") or [], "mission_of": mission_of}
    try:
        out = normalize_graph(out, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
    except GraphError:
        return None
    return out, sets


NEVER_FAILS_SOURCE = "Doesn't fail (always works): marked on its position, so it needs no life model."


def follow_never_fails(m, graph: dict, root_id: str | None = None) -> tuple[dict, list[str]] | None:
    """A diagram built from a position's tree (a mission's own, or Make an RBD from this structure)
    once a position in it is marked as never failing after it was built: that position's block, while
    it still has no model, is Working (what the mark says, and what a diagram built now would draw);
    marked back as one that can fail, a block made Working this way needs a model again. Blocks
    with a model or a status set by hand are never touched. ``root_id``: the position it was built
    from (a mission's own by default). (graph, the labels changed) or None: nothing to change."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_missions
    from backend.services.rbd_analysis import blocks_needing_models

    root_id = root_id or (rbd_missions.mission_of(graph or {}) or {}).get("position_id")
    if not root_id or not isinstance(graph, dict):
        return None
    nodes = [n for n in graph.get("nodes") or [] if isinstance(n, dict)]
    by_bid = {}
    for pid in m._below_ids(root_id):
        by_bid.setdefault(rbd_derive._bid(pid), pid)
    if not any(n.get("id") in by_bid for n in nodes):
        return None
    missing = {b["id"] for b in blocks_needing_models(graph)}
    changed, out = [], []
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") != "component" or n.get("id") not in by_bid:
            out.append(n)
            continue
        data = n.get("data") or {}
        never = bool((m.s.node(m.org, by_bid[n["id"]]) or {}).get("never_fails"))
        label = data.get("label") or n.get("label") or n["id"]
        if never and n["id"] in missing:
            data = {**data, "state": "working", "model_source": NEVER_FAILS_SOURCE, "never_fails": True}
            changed.append(label)
        elif not never and data.get("never_fails") and data.get("state") == "working":
            data = {k: v for k, v in data.items() if k not in ("state", "never_fails")}
            data["model_source"] = rbd_derive.NO_MODEL_SOURCE
            changed.append(label)
        else:
            out.append(n)
            continue
        out.append({**n, "data": data})
    if not changed:
        return None
    return {**graph, "nodes": out}, changed


def set_never_fails(m, db, position_id: str, never_fails=True) -> dict:
    """Mark a position as never failing (or back), and the RBD made from its parent's structure
    follows (its block Working, or needing a model again) where that block has no model of its
    own. Missions follow when next opened (routers.rbd_missions.follow_tree). The position."""
    from backend.services import rbds as rbds_service

    out = m.set_never_fails(position_id, never_fails)
    parent = next((p for p in m.s.out(m.org, position_id, "PART_OF") if p.get("label") == "Position"), None)
    rid = (parent or {}).get("rbd_id")
    if db is None or not rid:
        return out
    try:
        rbd = rbds_service.get_rbd(db, rid, m.org)
        if rbd is None or rbd.owner_id != m.org:
            return out
        got = follow_never_fails(m, rbd.graph or {}, parent["id"])
        if got:
            rbds_service.save_rbd(db, rbd.name, got[0], rbd.owner_id, rbd_id=rbd.id)
    except Exception:  # noqa: BLE001 - the mark stands; the diagram says what it needs
        logging.getLogger("backend.maintenance.position_models").exception("Couldn't update a structure RBD for a never-fails mark")
    return out


def refresh_mission_rbd(m, db, owners, hidden, position_id: str, rbd_id: str, owner_id: str) -> dict:
    """Refresh a mission built from a position: each block whose position's model in use changed
    takes the model it has now, keeping the mission's wiring, phases, setup and every other edit.
    {rbd: {id, name}, mission: summary, refreshed: [{label, was, now}], added: [labels not drawn]}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import EditConflict
    from backend.services.rbd_graph import GraphError, normalize_graph

    rbd = _mission_rbd_of(m, db, owners, hidden, position_id, rbd_id, None, None)
    graph = dict(rbd.graph or {})
    fresh = _fresh_mission_graph(m, db, owners, hidden, graph)
    if fresh is None:
        raise _errors.Invalid("This mission wasn't built from its position's tree or model in use (it's a copy of an "
                         "RBD, or flown on a chosen model), so there's nothing to refresh it from.")
    stale = mission_out_of_date(m, db, owners, hidden, graph, fresh) or {"blocks": [], "added": []}
    by_id = {n.get("id"): n for n in fresh.get("nodes") or []}
    changed = {b["id"] for b in stale["blocks"]}
    nodes = []
    for n in graph.get("nodes") or []:
        if isinstance(n, dict) and n.get("id") in changed:
            new = by_id[n["id"]]
            data = {k: v for k, v in (n.get("data") or {}).items() if k not in ("model", "model_source", "models_combined", "rbd")}
            for k in ("model", "model_source", "models_combined", "rbd"):
                if k in (new.get("data") or {}):
                    data[k] = new["data"][k]
            n = {**{k: v for k, v in n.items() if k != "model"}, "type": new.get("type") or n.get("type"), "data": data}
        nodes.append(n)
    if changed:
        try:
            graph = normalize_graph({**graph, "nodes": nodes},
                                    resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
            rbd = rbds_service.save_rbd(db, rbd.name, graph, owner_id, rbd_id=rbd.id,
                                        expected_updated_at=rbd.updated_at.isoformat() if rbd.updated_at else None)
        except EditConflict:
            raise _errors.Invalid("The mission was saved by someone else meanwhile. Nothing was changed: try again.") from None
        except GraphError as err:
            raise _errors.Invalid(f"The mission couldn't be refreshed: {err}") from None
    graph = rbd.graph or graph
    mission = rbd_missions.find(graph, rbd_missions.LEGACY_ID)
    return {"rbd": {"id": rbd.id, "name": rbd.name}, "position_id": position_id,
            "mission": rbd_missions.summary(graph, mission),
            "refreshed": [{k: b[k] for k in ("label", "was", "now")} for b in stale["blocks"]],
            "added": stale["added"]}


def _mission_rbd_of(m, db, owners, hidden, position_id: str, rbd_id: str | None, ref: str | None,
                    name: str | None):
    """A mission's own RBD on ``position_id``: by its id, its ``ref`` or its mission's name (the
    first that's given), or None where there's none. A diagram that isn't one of this position's
    missions' own is refused."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import owner_in

    if rbd_id:
        rbd = rbds_service.get_rbd(db, str(rbd_id), owners)
        owner = rbd_missions.mission_of((rbd.graph or {}) if rbd else {}) or {}
        if rbd is None or rbd.id in hidden or owner.get("position_id") != position_id:
            raise _errors.Invalid("That RBD isn't one of this position's missions: list them with get.position (missions true).")
        return rbd
    if not ref and not (name and str(name).strip()):
        return None
    key = " ".join(str(ref or "").split())[:80]
    want = " ".join(str(name or "").split()).casefold()
    query = {"graph.mission_of.position_id": position_id, "owner_id": {"$in": owner_in(owners)}}
    by_name = None
    for doc in db.rbds.find(query, {"_id": 1, "graph.mission_of": 1, "graph.mission_name": 1}).sort("created_at", 1):
        if doc["_id"] in hidden:
            continue
        g = doc.get("graph") or {}
        got = rbd_missions.mission_of(g) or {}
        if key and got.get("ref") == key:
            return rbds_service.get_rbd(db, doc["_id"], owners)
        if want and by_name is None and " ".join(str(g.get("mission_name") or "").split()).casefold() == want:
            by_name = (doc["_id"], got.get("ref"))
    if by_name is None:
        return None
    # No mission has the ref: the one with the name is it (made in the app, say), unless it has a ref of its own.
    if key and by_name[1]:
        raise _errors.Invalid(f"This position already has a mission named “{' '.join(str(name).split())}” (ref "
                         f"{by_name[1]}): give this one its own name, or send that ref.")
    return rbds_service.get_rbd(db, by_name[0], owners)


def _mission_phases(phases, length_unit: str, rbd_unit: str, clock, first=None) -> list[dict]:
    """Phases given in the mission's length unit, each duration turned into the RBD's unit as the
    length is (mission_answers.running_length): with ``first`` (the mission's first day) and a clock
    carrying its operating plan, calendar phases one after another, each the hours the plan really
    gives over its own days (mission_answers.phases_on_timeline)."""
    from backend.services import mission_answers
    from backend.services.rbd_analysis import AnalysisError

    if not isinstance(phases, list) or not phases:
        raise _errors.Invalid("Give the phases as a list: [{name, duration}, ...], in order.")
    try:
        factor = mission_answers.running_length({"value": 1.0, "unit": length_unit}, rbd_unit, clock)
    except AnalysisError as exc:
        raise _errors.Invalid(str(exc)) from None
    out = []
    for p in phases:
        if not isinstance(p, dict):
            raise _errors.Invalid("Each phase is {name, duration, ...}.")
        try:
            d = float(p.get("duration"))
        except (TypeError, ValueError):
            raise _errors.Invalid(f"Phase “{p.get('name') or len(out) + 1}” needs a duration: a number of 0 or more.") from None
        out.append({**p, "duration": d})
    hours = mission_answers.phases_on_timeline(out, length_unit, rbd_unit, clock, first) if first else None
    if hours is not None:
        return [{**p, "duration": round(h, 9)} for p, h in zip(out, hours)]
    return [{**p, "duration": round(p["duration"] * factor, 9)} for p in out]


def _mission_changes(m, db, owners, hidden, position_id, owner_id, rbd, created, name, setup, length, phases,
                     ref=None):
    """save_position_mission's second half: the phases, setup and name on the mission's RBD.
    (rbd, graph)."""
    from backend.services import mission_answers, rbd_missions
    from backend.services import rbds as rbds_service
    from backend.services.access import EditConflict
    from backend.services.rbd_analysis import AnalysisError
    from backend.services.rbd_graph import GraphError, check_limits

    graph = dict(rbd.graph or {})
    unit = graph.get("unit") or ""
    stored = rbd_missions.setup_of(graph) or {}
    # The setup after this call: what's stored, with what was given on top.
    after = {**stored, **(setup or {}), **({"length": length} if length else {})} if (setup or length) else None
    eff = rbd_missions.parse_setup(after) if after else (stored or None)
    clock = mission_answers.clock_for(m, position_id, eff)
    if phases is not None and isinstance(phases, list):
        # Phases that count the diagram's own count (cycles): the diagram goes on hours, as a new one does.
        counts = {k: v for p in phases if isinstance(p, dict) for k, v in (p.get("usage") or {}).items()}
        graph = _counted_on_hours(graph, counts)
        unit = graph.get("unit") or ""
    if phases is not None:
        # Durations in the length's unit (given, else stored, else the RBD's), turned into the RBD's.
        unit_of = (length or {}).get("unit") or (stored.get("length") or {}).get("unit") or unit or "hours"
        first = mission_answers.mission_start(eff, m.today() if m is not None else None)
        given = phases
        phases = _mission_phases(phases, unit_of, unit, clock, first)  # checked: each duration a number
        if not length and (eff or {}).get("length"):
            # The length as entered follows the phases (they always add up to it).
            total = sum(float(p["duration"]) for p in given)
            after = {**(after or stored), "length": {"value": round(total, 9), "unit": unit_of}}
    elif not created and length:
        # A new length with no phases: one phase of that length, as a new mission starts.
        try:
            run = mission_answers.running_length(eff["length"], unit, clock,
                                                 mission_answers.mission_start(eff, m.today() if m is not None else None))
        except AnalysisError as exc:
            raise _errors.Invalid(str(exc)) from None
        phases = [{"name": "Whole mission", "duration": round(run, 6)}]
    owner = rbd_missions.mission_of(graph) or {}
    adopt = ref if (not created and ref and not owner.get("ref")) else None
    if adopt:
        graph["mission_of"] = {**owner, "ref": " ".join(str(ref).split())[:80]}
    rename = None
    if not created and name and " ".join(str(name).split()) != (graph.get("mission_name") or ""):
        rename = name
        others = {x["name"].casefold() for row in rbd_missions.position_missions(m, db, owners, hidden, [position_id])
                  if (row.get("rbd") or {}).get("id") != rbd.id for x in row["missions"]}
        if " ".join(str(name).split()).casefold() in others:
            raise _errors.Invalid(f"This position already has a mission named “{' '.join(str(name).split())}”: give "
                             "this one its own name.")
    if phases is not None or (not created and after is not None) or rename or adopt:
        try:
            graph, _ = rbd_missions.save(graph, rbd_missions.LEGACY_ID, rename, phases,
                                         **({"setup": after} if after is not None else {}))
            check_limits(graph)
        except (rbd_missions.MissionError, GraphError) as exc:
            raise _errors.Invalid(f"Nothing was saved — {exc}") from None
        try:
            rbd = rbds_service.save_rbd(db, rbd_missions.rbd_name_after(rbd.name, rbd.graph or {}, graph), graph,
                                        owner_id, rbd_id=rbd.id,
                                        expected_updated_at=rbd.updated_at.isoformat() if rbd.updated_at else None)
        except EditConflict:
            raise _errors.Invalid("The mission was saved by someone else meanwhile. Nothing was saved: try again.") from None
    return rbd, rbd.graph or graph


def save_position_mission(m, db, owners, hidden, position_id: str, owner_id: str, *, name: str | None = None,
                          ref: str | None = None, rbd_id: str | None = None, link_id: str | None = None,
                          tree: bool = False, setup: dict | None = None, length: dict | None = None,
                          phases: list | None = None, cap_check=None) -> dict:
    """A mission on a position, made or changed in one call (the API's twin of the Missions tab's
    New mission… and its phase table). Made as :func:`build_mission_rbd` makes it, then its phases
    set; or, where the position already has a mission with this ``ref`` (the caller's own key) or,
    with no ref, this name (or ``rbd_id``: a mission's own RBD), that mission is changed instead,
    so a re-run doesn't make a second one. ``setup``: {clock, label, start, calendar, from}
    (rbd_missions.parse_setup); ``length``: {value, unit}; ``phases``: [{name, duration, ...}] with
    durations in the length's unit (default the RBD's), adding up to the length when both are
    given. ``cap_check()``: called before a new RBD is saved (the Free plan's cap).
    {created, rbd: {id, name}, mission_id, mission: summary, position_id, notes, ...}."""
    from backend.services import rbd_missions
    from backend.services import rbds as rbds_service

    m._get(position_id, "Position")
    try:
        clean = rbd_missions.parse_setup({**(setup or {}), **({"length": length} if length else {})}) \
            if (setup or length) else None
    except rbd_missions.MissionError as exc:
        raise _errors.Invalid(str(exc)) from None
    if phases is not None and clean and clean.get("length"):
        given = clean["length"]["value"]
        try:
            total = sum(float(p.get("duration")) for p in phases)
        except (TypeError, ValueError, AttributeError):
            total = None  # a phase with no duration: said below, phase by phase
        if total is not None and abs(total - given) > 1e-6 * max(1.0, given):
            raise _errors.Invalid(f"The phases add up to {total:g} {clean['length']['unit']}, not the length "
                             f"{given:g}: change one so they agree, or leave the length out.")
    existing = _mission_rbd_of(m, db, owners, hidden, position_id, rbd_id, ref, name)
    created = existing is None
    if created:
        if cap_check is not None:
            cap_check()
        # What the phases count (cycles), so a diagram in that count is made on hours for its length.
        counted = {k: v for p in (phases if isinstance(phases, list) else []) if isinstance(p, dict)
                   for k, v in (p.get("usage") if isinstance(p.get("usage"), dict) else {}).items()} or None
        made = build_mission_rbd(m, db, owners, hidden, position_id, owner_id, name, link_id, tree, setup, length, ref,
                                 counted)
        rbd = rbds_service.get_rbd(db, made["rbd"]["id"], owners)
        extra = {k: made[k] for k in ("notes", "placeholders", "built_from", "series_warning")}
    else:
        rbd, extra = existing, {}
    try:
        rbd, graph = _mission_changes(m, db, owners, hidden, position_id, owner_id, rbd, created, name, setup, length,
                                      phases, ref)
    except Exception:
        if created:
            db.rbds.delete_one({"_id": rbd.id})  # nothing half-made
        raise
    graph = rbd.graph or graph
    mission = rbd_missions.find(graph, rbd_missions.LEGACY_ID)
    return {"created": created, "rbd": {"id": rbd.id, "name": rbd.name}, "mission_id": rbd_missions.LEGACY_ID,
            "mission": rbd_missions.summary(graph, mission), "position_id": position_id,
            **({"ref": (rbd_missions.mission_of(graph) or {}).get("ref")}
               if (rbd_missions.mission_of(graph) or {}).get("ref") else {}), **extra}


def _inside(m, position_id: str | None, top_id: str) -> bool:
    """Is ``position_id`` the position ``top_id`` or one inside it (up its PART_OF chain)?"""
    seen, at = set(), position_id
    while at and at not in seen:
        if at == top_id:
            return True
        seen.add(at)
        up = [x for x in m.s.out(m.org, at, "PART_OF") if x.get("label") == "Position"]
        at = up[0]["id"] if up else None
    return False


def _one_block_graph(m, db, owners, hidden, p: dict, link: dict | None = None) -> tuple[dict, str | None]:
    """A leaf position's mission diagram: one block, the position's own model in use (as a block
    built from it would take it), or ``link``, one of its model rows (Add a mission on that row),
    In → block → Out. Raises Invalid when it has no model an RBD block can take (never a
    placeholder: there would be nothing to fly)."""
    from backend.maintenance import rbd_derive
    from backend.services.rbd_graph import wrap_layout

    _, _, _, unit, block, _ = _tree_parts(m, db, owners, hidden, p["id"], with_self=True, use_link=link,
                                          for_mission=True)
    fields, note = block(p)
    if link is not None and fields is None:
        raise _errors.Invalid(note or f"{link.get('name') or 'That model'} can't fly a mission: a mission's block takes a "
                                 "life model or a covariate model.")
    if fields is not None and ("subsystem_rbd_id" in fields or (fields.get("data") or {}).get("rbd")):
        raise _errors.Invalid(f"{p['name']}'s RBD is repairable or a network, which a mission isn't flown on. Make it "
                         "non-repairable, or give the position a life model.")
    if fields is None:
        raise _errors.Invalid(note or f"{p['name']} has nothing inside and no model in use to build the mission's RBD "
                                 "from. Give it a life model on its Models tab, or add the positions inside it.")
    bid = rbd_derive._bid(p["id"])
    fields = dict(fields)
    chain = fields.pop("chain", None) or []
    # A position with several life models: one block each, in series (each way of failing competes).
    blocks = [{"id": bid, "type": "component", "label": fields.pop("label", None) or p["name"], **fields}]
    blocks += [{"id": f"{bid}-{i + 2}", "type": "component", **f} for i, f in enumerate(chain)]
    ids = ["in", *(b["id"] for b in blocks), "out"]
    graph = {"unit": unit, "nodes": [{"id": "in", "type": "input"}, {"id": "out", "type": "output"}, *blocks],
             "edges": [{"source": a, "target": b} for a, b in zip(ids, ids[1:])]}
    try:
        from backend.services.rbd_graph import normalize_graph

        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetcher(db, owners, hidden)("model", mid))
    except Exception as err:  # noqa: BLE001 - shown in words
        raise _errors.Invalid(f"The mission's RBD couldn't be made: {err}") from None
    graph["nodes"] = wrap_layout(graph["nodes"])
    return graph, (note or f"One block: {p['name']}'s own model in use (it has no positions inside).")


#: Model kinds a mission can't be flown on yet: a condition-and-life (joint) model needs its unit's
#: readings, and a mission on one would be the chance of lasting the length given the readings so
#: far and how they're expected to go (not built yet); competing risks and the rest aren't one life.
def flyable_links(m, db, owners, hidden, links: list) -> list[str]:
    """Of the model rows in ``links`` (as all_position_models gives them), the ids of those a
    mission can be flown on as its one block: every life model (a distribution or a mixture) and
    every covariate model, however it was fitted (proportional hazards, accelerated life, NSWC-11,
    from readings that change over time), in use or not. RBDs are offered on their own rows."""
    from backend.maintenance import covariate_positions

    fetch = fetcher(db, owners, hidden)
    out = []
    for x in links:
        if x.get("model_type") == "rbd":
            continue
        if covariate_positions.block_model(x) is not None:
            out.append(x["id"])
            continue
        if x.get("model_type") != "model":
            continue
        d = fetch("model", x["model_id"])
        if d is not None and d.kind in ("distribution", "regression", "two_clock"):
            out.append(x["id"])
    return out


def blockable_positions(m, db, owners, hidden, links: list) -> list[str]:
    """Of the positions in ``links`` (model rows, as all_position_models gives them), those whose
    model in use a mission's one-block RBD can take (a life distribution or a covariate model): the
    Models tab offers Add a mission on such a leaf."""
    from backend.maintenance import covariate_positions

    fetch = fetcher(db, owners, hidden)
    out = []
    for x in links:
        if not x.get("in_use"):
            continue
        if covariate_positions.block_model(x) is not None:
            out.append(x["position_id"])
            continue
        d = fetch(x["model_type"], x["model_id"])
        if d is None:
            continue
        if x["model_type"] == "model" and d.kind in ("distribution", "regression", "two_clock"):
            out.append(x["position_id"])
    return sorted(set(out))
