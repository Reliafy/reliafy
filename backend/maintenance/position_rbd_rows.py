"""Life models on positions: RBD rows, built from the positions inside or linked as
they are. See position_models.py.
"""

from __future__ import annotations

from backend.maintenance.core import errors as _errors
from backend.maintenance.position_model_store import fetcher, _num, _placeholders, usage_rate_for
from backend.units import HOURS_PER

# ---- RBD rows ---------------------------------------------------------------------------

def _model_words(model: dict) -> str:
    if not isinstance(model, dict):
        return ""
    name = model.get("name") or model.get("distribution") or model.get("distribution_id") or "model"
    params = ", ".join(f"{p.get('name')} {_num(p.get('value')):g}" for p in model.get("params") or []
                       if _num(p.get("value")) is not None)
    return f"{name}{(' (' + params + ')') if params and not model.get('name') else ''}"


def _rbd_resolver(db, owners):
    from backend.services import rbds as rbds_service

    return rbds_service.resolvers(db, owners)[0]


def rbd_blocks(m, link: dict, doc, resolve_subsystem=None) -> list[dict]:
    """An RBD's blocks for the panel: each block's label, its model in words (placeholder or not),
    and the position it came from (a block built from a position inside this one). A sub-system
    whose blocks are all placeholders is a placeholder too; one with some says how many
    (``inside``: {basic, placeholders})."""
    from backend.maintenance import rbd_derive
    from backend.services import rbd_placeholders

    t = rbd_placeholders.tally(doc.graph or {}, resolve_subsystem)

    kids = {rbd_derive._bid(c["id"]): c for c in m.s.inn(m.org, link["position_id"], "PART_OF")
            if c["label"] == "Position"}
    out = []
    for n in (doc.graph or {}).get("nodes") or []:
        if n.get("type") in ("input", "output"):
            continue
        d = n.get("data") or {}
        model = d.get("model") or {}
        sub = d.get("rbd") or {}
        kid = kids.get(n.get("id"))
        row = t["by_node"].get(str(n.get("id"))) or {}
        whole = bool(row) and row["basic"] > 0 and row["placeholders"] == row["basic"]
        out.append({"id": n.get("id"), "label": d.get("label") or n.get("id"), "type": n.get("type"),
                    "model": (f"RBD: {sub.get('name') or 'a sub-system'}" if sub else _model_words(model)) or "—",
                    "placeholder": bool(model.get("placeholder")) or (bool(sub) and whole) or (
                        not sub and not model and n.get("type") == "component" and d.get("state") not in ("working", "failed")),
                    **({"inside": {"basic": row["basic"], "placeholders": row["placeholders"]}}
                       if sub and row else {}),
                    "source": d.get("model_source") or None,
                    "position": {"id": kid["id"], "name": kid["name"]} if kid else None})
    return out


def _convert(dist_id: str, params: list[dict], factor: float) -> list[dict] | None:
    """A distribution's parameters with time multiplied by ``factor`` (one model unit = factor
    diagram units); None for one this can't convert."""
    import math

    p = {x["name"]: float(x["value"]) for x in params}
    if dist_id == "weibull" and {"alpha", "beta"} <= set(p):
        return [{"name": "alpha", "value": p["alpha"] * factor}, {"name": "beta", "value": p["beta"]}]
    if dist_id == "exponential" and "failure_rate" in p:
        return [{"name": "failure_rate", "value": p["failure_rate"] / factor}]
    if dist_id == "lognormal" and {"mu", "sigma"} <= set(p):
        return [{"name": "mu", "value": p["mu"] + math.log(factor)}, {"name": "sigma", "value": p["sigma"]}]
    if dist_id == "normal" and {"mu", "sigma"} <= set(p):
        return [{"name": "mu", "value": p["mu"] * factor}, {"name": "sigma", "value": p["sigma"] * factor}]
    return None


_HOURS_IN = HOURS_PER  # the one table (backend/units.py)


def _factor(model_unit: str, diagram_unit: str) -> float | None:
    """Diagram units in one model unit, for two time units; running time ("flight hours") counts in
    its clock unit (hours), as the diagram's analysis reads it. None for units of different kinds."""
    from backend.services.rbd_analysis import _operating_base
    from backend.units import normalize_unit

    a = _operating_base(model_unit) or normalize_unit(model_unit) or "hour"
    b = _operating_base(diagram_unit) or normalize_unit(diagram_unit) or "hour"
    if a == b:
        return 1.0
    if a in _HOURS_IN and b in _HOURS_IN:
        return _HOURS_IN[a] / _HOURS_IN[b]
    return None


_TIME_WORDS = ("second", "minute", "hour", "day", "week", "month", "year")


def _measure(unit) -> str:
    """What a model's life is counted in: "time" for any time unit, else the count (landings)."""
    from backend.units import normalize_unit

    from backend.services.rbd_analysis import _operating_base

    key = normalize_unit(unit) or "hour"
    return "time" if key in _TIME_WORDS or _operating_base(unit) in _TIME_WORDS else key


def _count_measure(unit) -> bool:
    return bool(unit) and _measure(unit) != "time"


def _one(unit) -> str:
    from backend.units import singular_unit, unit_in_text

    return (singular_unit(unit_in_text(unit or "hours")) or unit or "hour").lower()


def _rate_per(link: dict | None, diagram_unit: str):
    """A row's usage rate (its count per running hour) per unit of the diagram's time, or None."""
    raw = (link or {}).get("usage_rate")
    if raw in (None, ""):
        return None
    hours = _factor(diagram_unit, "Hours")
    return float(raw) * hours if hours else None


#: Model rows that are a life of another kind (not combined in series with the life models): named
#: on the mission when they're left out.
OTHER_LIFE_TYPES = {"alt_model": "an accelerated-life model", "degradation_model": "a degradation model",
                    "recurrent_model": "a repairable model"}

#: Saved-model kinds a position's life models are combined from (one block each).
COMBINED_KINDS = ("distribution", "regression", "two_clock")


def _modes(x: dict) -> set:
    return {f["id"] for f in x.get("failure_modes") or [] if not f.get("gone")}


def _alternative(a: dict, ad, b: dict, bd) -> str | None:
    """Why two life-model rows describe the same failures (so only one counts), or None when they
    are different ways of failing that compete: for failure modes that don't overlap, or for every
    failure but on different measures (flight hours and landings)."""
    ma, mb = _modes(a), _modes(b)
    if ma and mb:
        return None if not ma & mb else "both are for the same failure mode"
    if _measure((ad.results or {}).get("unit")) == _measure((bd.results or {}).get("unit")):
        return ("both cover every failure of the position on the same measure" if not ma and not mb else
                "one covers every failure of the position, on the same measure")
    return None


def combined_rows(m, fetch, position_id: str, in_use: dict, in_use_doc) -> tuple[list, list]:
    """The life models a position's block is made of: ([(row, model)] counted, [why each other
    row isn't]). The row in use first, then each other life model (latest first) that is a
    different way of failing (:func:`_alternative`); rows describing the same failures as one
    counted are alternatives (the one in use wins). Only when the row in use is itself a plain
    life model; an RBD, a parts count or a model with covariates left open stays one block."""
    from backend.maintenance import covariate_positions

    if in_use.get("model_type") != "model" or in_use.get("role") == "prediction" \
            or getattr(in_use_doc, "kind", None) not in COMBINED_KINDS \
            or covariate_positions.block_model(in_use) is not None:
        return [(in_use, in_use_doc)], []
    every = m.position_models(position_id)
    rows = [x for x in every if x.get("model_type") == "model"
            and x.get("role") != "prediction" and x["id"] != in_use["id"]]
    counted, left = [(in_use, in_use_doc)], []
    for x in every:  # other kinds of life model on the position: never left out without a word
        if x.get("model_type") in OTHER_LIFE_TYPES:
            left.append(f"{x.get('name') or 'a model'} ({OTHER_LIFE_TYPES[x['model_type']]}: make it the model "
                        "in use to fly it)")
    for x in reversed(rows):
        name = x.get("name") or "a model"
        d = fetch("model", x["model_id"])
        if d is None:
            left.append(f"{name} (its saved model is gone or not shared)")
            continue
        if d.kind not in COMBINED_KINDS or covariate_positions.block_model(x) is not None:
            left.append(f"{name} (a {d.kind} model, not one life a block can take)")
            continue
        clash = next(((c, why) for c, cd in counted if (why := _alternative(x, d, c, cd))), None)
        if clash:
            left.append(f"{name} (an alternative to {clash[0].get('name') or 'the model in use'}: {clash[1]})")
            continue
        counted.append((x, d))
    return counted, left


def combined_words(position: str, counted: list, left: list) -> str:
    """What a mission says about a position's life models: which were combined, and which weren't."""
    def one(x, d):
        return f"{x.get('name') or d.name} ({((d.results or {}).get('unit') or 'hours').lower()})"

    out = ""
    if len(counted) > 1:
        out = (f"{position} has {len(counted)} life models, combined in series (either way of failing ends it), "
               f"each on its own measure: {', '.join(one(x, d) for x, d in counted)}.")
    else:
        out = f"{position}'s model in use, {one(*counted[0])}, is counted."
    if left:
        out += (f" Not counted: {'; '.join(left)}. Give each model its failure mode on the Models tab to "
                "combine them.")
    return out


#: How deep Build from what's inside goes for a position inside with no model of its own.
MAX_NEST = 6


def _descendant_units(m, docs_of, position_id: str, depth: int = 0) -> list[str]:
    """The units of the models in use at and below the positions inside ``position_id``."""
    from backend.units import canonical_unit

    out = []
    if depth > MAX_NEST:
        return out
    for c in m.s.inn(m.org, position_id, "PART_OF"):
        if c["label"] != "Position" or c.get("retired"):
            continue
        x = m.in_use_link(c["id"])
        d = docs_of(x) if x else None
        if d is not None and x["model_type"] == "model" and (d.results or {}).get("unit"):
            out.append(canonical_unit(d.results["unit"]))
        elif d is None:
            out += _descendant_units(m, docs_of, c["id"], depth + 1)
    return out


def _open_covariates_below(m, position_id: str, depth: int = 0) -> bool:
    """Whether a position inside ``position_id`` (any depth) has a model in use with covariates
    left open at the position (a bound block, covariate_positions.py)."""
    from backend.maintenance import covariate_positions

    if depth > MAX_NEST:
        return False
    for c in m.s.inn(m.org, position_id, "PART_OF"):
        if c["label"] != "Position" or c.get("retired"):
            continue
        x = m.in_use_link(c["id"])
        if x is not None and covariate_positions.block_model(x) is not None:
            return True
        if _open_covariates_below(m, c["id"], depth + 1):
            return True
    return False


def _tree_parts(m, db, owners, hidden, position_id: str, with_self: bool = False, owner_id: str | None = None,
                unit: str | None = None, depth: int = 0, use_link: dict | None = None, inline: dict | None = None,
                for_mission: bool = False):
    """What Build from what's inside works from: (position, fetch, the live positions inside, the
    diagram's unit, block(child) -> (block data, note), nested placeholders).

    Each block is the child's life model in use; with none, its class's fitted model; with none
    and positions inside it (a sub-assembly whose lives are its parts': Propulsion's motors and
    propellers), its own RBD built from what's inside it (``owner_id`` given: saved, linked there,
    reused when it has one), as a sub-system block. Only a child with none of these is a placeholder
    (flagged, never invented). Each block says where its model came from (``data.model_source``).
    ``with_self``: block() also takes the position itself (a leaf's one-block diagram). ``unit``:
    the diagram's (a nested one takes its parent's); else the commonest of the models below."""
    from collections import Counter

    from backend.units import canonical_unit

    p = m._get(position_id, "Position")
    fetch = fetcher(db, owners, hidden)
    children = [c for c in m.s.inn(m.org, position_id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
    in_use = {c["id"]: m.in_use_link(c["id"]) for c in [*children, *([p] if with_self else [])]}
    if with_self and (in_use.get(p["id"]) or {}).get("model_type") not in (None, "model", "alt_model"):
        # The position's own block takes its life model (the latest), never one of its own RBDs.
        own = [x for x in m.position_models(p["id"]) if x.get("model_type") == "model" and x.get("role") != "prediction"]
        in_use[p["id"]] = own[-1] if own else None
    if with_self and use_link is not None:
        in_use[p["id"]] = use_link  # Add a mission on one of its model rows: that model, in use or not
    docs = {cid: fetch(x["model_type"], x["model_id"]) if x else None for cid, x in in_use.items()}
    if unit is None:
        units = Counter(canonical_unit((d.results or {}).get("unit") or "") for cid, d in docs.items()
                        if d is not None and in_use[cid]["model_type"] == "model" and (d.results or {}).get("unit"))
        if not units and (owner_id is not None or inline is not None):
            units = Counter(_descendant_units(m, lambda x: fetch(x["model_type"], x["model_id"]), position_id))
        # A time unit wherever any model is in time: the lives in counts (landings, cycles) then run on
        # their usage rate or the phases' counts, each on its own measure. A majority of counts never
        # puts the hours lives out of the diagram.
        timed = Counter({u: k for u, k in units.items() if _measure(u) == "time"})
        unit = (timed or units).most_common(1)[0][0] if units else "Hours"
    nested_placeholders: list[str] = []

    def life(child, d, source: str, link: dict | None = None):
        r = d.results or {}
        f = _factor(r.get("unit") or unit, unit)
        if f == 1.0:
            return {"model": {"saved_model_id": d.id}, "data": {"model_source": source}}, None
        if f is None and d.kind == "distribution" and _count_measure(r.get("unit")):
            # A life in a count (landings, cycles): the block keeps it in its own measure. Its row's
            # usage rate (per running hour) puts it on the diagram's clock; without one a mission whose
            # phases count that measure runs it on their counts, and anything else refuses it in words.
            rate = _rate_per(link, unit)
            what = (r.get("unit") or "").lower()
            if rate is not None:
                return ({"model": {"saved_model_id": d.id, "usage_rate": rate},
                         "data": {"model_source": f"{source}, in {what} at {rate:.4g} per {_one(unit)}"}}, None)
            return ({"model": {"saved_model_id": d.id}, "data": {"model_source": f"{source}, in {what}"}},
                    f"{child['name']}'s model ({d.name}) is in {what}: give each phase its {what}, or set the "
                    f"block's {what} per {_one(unit)}, before it's worked out.")
        conv = _convert(r.get("distribution_id") or d.distribution_id, r.get("params") or [], f) if f and \
            d.kind == "distribution" else None
        if conv is None:
            return None, f"{child['name']}'s model is in {r.get('unit')}, which can't be put in {unit}: it has no model in this diagram yet."
        return ({"model": {"distribution_id": r.get("distribution_id") or d.distribution_id, "params": conv,
                           **({"extras": r["extras"]} if r.get("extras") else {})},
                 "data": {"model_source": f"{source}, put in {unit}"}},
                f"{child['name']}'s model ({d.name}) is in {r.get('unit')}: its numbers were put in {unit}.")

    def block(child):
        x, d = in_use.get(child["id"]), docs.get(child["id"])
        if x is not None and d is not None and not (use_link is not None and child["id"] == p["id"]):
            counted, left = combined_rows(m, fetch, child["id"], x, d)
            if len(counted) > 1 or left:
                return _combined_block(child, counted, left)
        return single(child, x, d)

    def _combined_block(child, counted, left):
        """A position with more than one life model: one block per model, in series (each way of
        failing competes, each on its own measure), or a refusal in words, never one left out quietly."""
        if len(counted) == 1:
            fields, note = single(child, *counted[0])
            if fields is not None:
                fields.setdefault("data", {})["models_combined"] = combined_words(child["name"], counted, left)
            return fields, note
        standby = [g for g in m.groups_of(child["id"]) if g.get("mode") == "standby"]
        if standby:
            return None, (f"{child['name']} has {len(counted)} life models, and a standby unit runs on one: "
                          "it has no model in this diagram yet. Take the set off standby, or keep one model "
                          "on the position.")
        parts, notes = [], []
        for x, d in counted:
            fields, note = single(child, x, d)
            if note:
                notes.append(note)
            if fields is None or (fields.get("data") or {}).get("rbd"):
                return None, (f"{child['name']} has {len(counted)} life models, and {x.get('name') or d.name} "
                              f"can't be a block: {note or 'not a life distribution'}. Nothing is left out quietly, "
                              "so it has no model in this diagram yet.")
            fields = {**fields, "label": f"{child['name']}: {x.get('name') or d.name}"}
            parts.append(fields)
        words = combined_words(child["name"], counted, left)
        first = {**parts[0], "data": {**(parts[0].get("data") or {}), "models_combined": words}}
        first["chain"] = parts[1:]
        return first, " ".join([words, *notes])

    def single(child, x, d):
        if x is None or d is None:
            cm = m.class_model_of(child["id"])
            cd = fetch("model", cm["model_id"]) if cm else None
            if cd is not None and cd.kind in ("distribution", "regression"):
                return life(child, cd, f"Its class's fitted model ({cm['position_class']}: {cd.name})")
            inside = [c for c in m.s.inn(m.org, child["id"], "PART_OF") if c["label"] == "Position"
                      and not c.get("retired")]
            if not inside:
                # A leaf with no model but a parts-count rate: an exponential block at that rate,
                # marked as from the parts count (W3), never a placeholder life.
                from backend.maintenance import position_rates

                rate = position_rates.parts_count_rate(m, db, owners, child["id"])
                if rate is not None:
                    conv = _convert("exponential", [{"name": "failure_rate", "value": rate["per_hour"]}],
                                    _factor("Hours", unit) or 1.0)
                    if conv is not None:
                        return ({"model": {"distribution_id": "exponential", "params": conv},
                                 "data": {"model_source": rate["text"], "rate_source": "parts count"}}, None)
            if inside and inline is not None and depth < MAX_NEST and child["id"] != position_id:
                # A mission's own diagram: the sub-assembly's blocks are drawn in it, wired as inside
                # (its votes, standby and each block a phase can set), never one embedded block.
                _, _, _, _, sub_block, sub_nested = _tree_parts(m, db, owners, hidden, child["id"], unit=unit,
                                                                depth=depth + 1, inline=inline)
                sub = rbd_derive_build(m, child["id"], sub_block, unit)
                key = f"inline:{child['id']}"
                inline[key] = sub["graph"]
                inline.setdefault("_notes", []).extend(f"{child['name']}: {n}" for n in sub["notes"]
                                                       if not n.startswith("No life model yet"))
                nested_placeholders.extend(f"{child['name']} › {ph}" for ph in [*sub["placeholders"], *sub_nested])
                return ({"data": {"rbd": {"id": key, "name": child["name"]},
                                  "model_source": f"The {len(inside)} position{'s' if len(inside) != 1 else ''} "
                                                  "inside it, drawn block by block"}}, None)
            if inside and owner_id is not None and depth < MAX_NEST and child["id"] != position_id:
                if _open_covariates_below(m, child["id"]):
                    return None, (f"{child['name']}'s parts have models with covariates left open, which a "
                                  "sub-system's blocks can't take from this diagram yet: it has no model in this diagram yet.")
                # Its diagram built before is brought up to date in place (its edits kept), so a model in use
                # changed inside it since reaches this diagram too (SYS-J16).
                sub = build_rbd(m, db, owners, hidden, child["id"], owner_id, _unit=unit, _depth=depth + 1,
                                _refresh=True)
                nested_placeholders.extend(f"{child['name']} › {ph}" for ph in sub.get("placeholders") or [])
                if sub.get("existing"):
                    nested_placeholders.extend(f"{child['name']} › {ph}" for ph in
                                               _placeholders((fetch("rbd", sub["model_id"]).graph or {})))
                # sub_diagram: built for this diagram, so the RBD list shows it under this one.
                return ({"data": {"rbd": {"id": sub["model_id"], "name": sub["name"]}, "sub_diagram": True,
                                  "model_source": f"Its own RBD, built from the {len(inside)} position"
                                                  f"{'s' if len(inside) != 1 else ''} inside it ({sub['name']})"}},
                        None)
            return None, None
        from backend.maintenance import covariate_positions

        bound = covariate_positions.block_model(x)
        if bound is not None:  # covariates left open at the position: set on the block or the diagram
            return bound, None
        if x["model_type"] == "rbd":
            if (inline is None and not for_mission and owner_id is not None and depth < MAX_NEST and child["id"] != position_id
                    and (x.get("source") or {}).get("built_from") is not None):
                # Its own diagram, built from what's inside it: brought up to date in place first (its
                # edits kept), so a model in use changed inside it since reaches this diagram (SYS-J16).
                sub = build_rbd(m, db, owners, hidden, child["id"], owner_id, _unit=unit, _depth=depth + 1,
                                replace_link_id=x["id"], _refresh=True)
                nested_placeholders.extend(f"{child['name']} › {ph}" for ph in sub.get("placeholders") or [])
            return {"data": {"rbd": {"id": d.id, "name": d.name}, "model_source": f"Its RBD in use ({d.name})"}}, None
        if x["model_type"] == "alt_model":
            # An accelerated-life model linked as it is: every stress left open, so the block takes each
            # phase's stress (or the block's or diagram's value), and the mission says which it needs.
            return ({"model": {"kind": "bound", "binding": {"source": "alt", "ref": d.id, "fixed": {}, "roles": {}},
                               "name": x.get("name") or d.name},
                     "data": {"model_source": f"Its accelerated-life model ({d.name}), at each phase's stress"}},
                    None)
        if x["model_type"] == "model" and d.kind == "two_clock":
            # Two clocks: the block runs at the position's usage rate (its own, else its plan's or the fleet's).
            rate = usage_rate_for(m, x, d) or {}
            per = (rate.get("clocks") or {}).get("rate_unit") or "usage rate"
            mission = inline is not None or for_mission
            if mission and rate.get("rate") is None and _factor((d.results or {}).get("unit") or unit, unit) == 1.0:
                # A mission's diagram: its phases count the second clock (Derryn, 1 Dec 2026: usage counts
                # are phase behaviour), so no rate is needed on the block.
                second = ((rate.get("clocks") or {}).get("second_word")) or "starts"
                return ({"model": {"saved_model_id": d.id},
                         "data": {"model_source": f"Its model in use ({d.name}), on two clocks: each phase counts "
                                                  f"its {second}"}}, None)
            if rate.get("rate") is None or _factor((d.results or {}).get("unit") or unit, unit) != 1.0:
                return None, (f"{child['name']}'s model in use ({d.name}) is on two clocks and "
                              + (f"needs its {per}" if rate.get("rate") is None
                                 else f"is in {(d.results or {}).get('unit')}, not {unit}") + ": it has no model in this diagram yet.")
            return ({"model": {"saved_model_id": d.id, "usage_rate": rate["rate"],
                               "usage_rate_source": rate.get("source")},
                     "data": {"model_source": f"Its model in use ({d.name}), at {rate['rate']:.4g} {per}: "
                                              f"{rate.get('text') or ''}"}}, None)
        if x["model_type"] != "model" or d.kind not in ("distribution", "regression"):
            return None, (f"{child['name']}'s model in use ({d.name}) isn't a life distribution an RBD block can take: "
                          "a placeholder stands in.")
        if x.get("role") == "prediction":
            return life(child, d, f"From the parts count ({d.name})", x)
        return life(child, d, f"Its model in use ({d.name})" if (in_use.get(child["id"]) or {}).get("id") == x.get("id")
                    else f"Its model {x.get('name') or d.name}", x)

    return p, fetch, children, unit, block, nested_placeholders


def rbd_derive_build(m, position_id: str, block, unit: str) -> dict:
    from backend.maintenance import rbd_derive

    return rbd_derive.build(m, position_id, block_model=block, unit=unit)


def _tree_graph(m, db, owners, hidden, position_id: str, inline: bool = False):
    """A new diagram from the positions inside (normalised and laid out): (graph, built, position,
    children, fetch). ``inline`` (a mission's own diagram): a sub-assembly's positions are drawn in it
    block by block, wired as inside (rbd_flatten), not as an embedded sub-system. Raises Invalid
    where it can't be made."""
    from backend.services import rbd_flatten
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    subs: dict | None = {} if inline else None
    p, fetch, children, unit, block, nested = _tree_parts(m, db, owners, hidden, position_id, inline=subs)
    built = rbd_derive_build(m, position_id, block, unit)
    if subs:
        try:
            # Each inner block named for its sub-assembly ("HLP-02 › Motor"), so per-block rows say
            # whose it is (#1125); ids stay the positions' own, so ages and tasks still find them.
            built["graph"], _ = rbd_flatten.expand(built["graph"], subs.get, name_inner=True)
        except rbd_flatten.FlattenError as err:
            raise _errors.Invalid(f"The diagram couldn't be made: {err}") from None
        built["notes"] = [*built["notes"], *subs.get("_notes", [])]
        if nested:
            built["placeholders"] = [*built["placeholders"], *nested]
            built["notes"].append(f"No life model yet inside: {', '.join(nested[:8])}{' …' if len(nested) > 8 else ''}. "
                                  "Give each a model on its Models tab, or mark it Working under Status.")
    try:
        graph = normalize_graph(built["graph"], resolve_saved_model=lambda mid: fetch("model", mid))
    except GraphError as err:
        raise _errors.Invalid(f"The diagram couldn't be made: {err}") from None
    graph["nodes"] = wrap_layout(graph["nodes"])
    return graph, built, p, children, fetch


def build_rbd(m, db, owners, hidden, position_id: str, owner_id: str | None = None,
              replace_link_id: str | None = None, note: str = "", _unit: str | None = None,
              _depth: int = 0, name: str | None = None, arrangements=None, check: bool = False,
              _refresh: bool = False) -> dict:
    """"Build an RBD from what's inside": a new diagram whose blocks are the positions one level
    inside (each block the child's model in use: a saved model, or its own RBD as a sub-system;
    else a placeholder, flagged, never invented), wired by their connections and redundancy
    groups (in series with none), saved under Design › Systems and linked here (role rbd).
    ``replace_link_id`` (the position's built RBD row): rebuild into the same diagram, adding the
    positions inside that aren't blocks yet and keeping every edit made to it.

    One built diagram per position: asked to build where there is one already (no
    ``replace_link_id``), nothing is made or saved and that row comes back with ``existing``
    true, so building twice never leaves two diagrams. Where its diagram has since been deleted,
    the row is built again in place.

    ``name``: the new diagram's (asked once, in the app); else "<position> (from the tree)". A
    sub-assembly's own diagram (made only where it has no model of its own, so its life is its
    parts') is named after its position and marked on its block as a sub-diagram, so the RBD list
    shows it under this one.

    Rebuilt, a block whose position's model in use changed since (the block still on a model linked
    to its position, the position now using another) takes the model in use now, and the notes say
    which; a block given a model by hand that isn't one of its position's stays as it is.
    ``_refresh`` (a sub-assembly's own diagram, built for its parent's): one built before is
    rebuilt in place like that rather than handed back as it is.

    ``check``: only what to ask first ({ask}: positions inside that look alike and are in no
    redundancy set), nothing saved. ``arrangements``: the answers (rbd_derive.apply_arrangements:
    parallel or standby become redundancy sets on the tree; series is left as it is)."""
    from backend.maintenance import rbd_derive
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    if check:
        return {"ask": rbd_derive.ask(m, position_id)}
    said = rbd_derive.apply_arrangements(m, position_id, arrangements) if arrangements else []
    p, fetch, children, unit, block, nested = _tree_parts(m, db, owners, hidden, position_id,
                                                          owner_id=owner_id or m.org, unit=_unit, depth=_depth)
    old_link = None
    if not replace_link_id:
        had = built_rbd_link(m.position_models(position_id))
        if had is not None and fetch("rbd", had["model_id"]) is not None:
            if not _refresh:
                return {**had, "existing": True, "notes": [], "placeholders": []}
            replace_link_id = had["id"]  # brought up to date in place, its edits kept
            had = None
        if had is not None:  # its diagram is gone: built again into the same row
            replace_link_id = had["id"]
    if replace_link_id:
        old_link = next((x for x in m.position_models(position_id) if x["id"] == replace_link_id), None)
        if old_link is None or old_link["model_type"] != "rbd":
            raise _errors.Invalid("Rebuild names this position's RBD row (replace_link_id).")
    built = rbd_derive.build(m, position_id, block_model=block, unit=unit, said_series=said)
    kept_gone: list = []
    resolve = lambda mid: fetch("model", mid)  # noqa: E731
    try:
        graph = normalize_graph(built["graph"], resolve_saved_model=resolve)
        graph["nodes"] = wrap_layout(graph["nodes"])  # a long chain folds to fit the pane it opens in
        existing = None
        if old_link is not None:
            existing = fetch("rbd", old_link["model_id"])
            if existing is not None and built.get("redundancy") and _unrewired(existing.graph or {}):
                # Still in series as first built, and the tree now says which positions back each
                # other up: wired as the tree says, each block keeping what was set on it.
                graph = _rewired(existing.graph or {}, graph, resolve)
                built["notes"].insert(0, "Rewired from the redundancy sets marked in the tree ("
                                      + ", ".join(g["name"] for g in built["redundancy"]) + ").")
            elif existing is not None:
                stale = _stale_blocks(m, existing.graph or {}, built["graph"], children)
                graph = _add_new_blocks(existing.graph or {}, built["graph"], resolve, refresh=stale)
                if stale:
                    labels = [((n.get("data") or {}).get("label") or n.get("label") or n["id"])
                              for n in (existing.graph or {}).get("nodes") or [] if n.get("id") in stale]
                    built["notes"].insert(0, "Brought up to date with the model each position uses now: "
                                          + ", ".join(labels[:8]) + (" …" if len(labels) > 8 else "") + ".")
            if existing is not None:
                # Blocks for positions deleted or moved out since: kept (every edit is), but said.
                from backend.maintenance import rbd_tree_plan

                had_ids = (old_link.get("source") or {}).get("position_ids") or []
                gone = rbd_tree_plan.gone_blocks(m, position_id, graph, had_ids)
                kept_gone = [g["position"]["id"] for g in gone]
                said = rbd_tree_plan.gone_note(gone, p["name"])
                if said:
                    built["notes"].append(said)
        if existing is not None:
            name = existing.name
        elif _depth > 0:
            name = p["name"]  # a sub-diagram: named after its position, listed under its parent
        else:
            name = (str(name or "").strip() or f"{p['name']} (from the tree)")[:200]
        if existing is not None and graph is existing.graph:
            rbd = existing  # nothing new or out of date: left as it is (not saved again)
        else:
            rbd = rbds_service.save_rbd(db, name, graph, owner_id or m.org, rbd_id=existing.id if existing else None)
    except GraphError as err:
        raise _errors.Invalid(f"The diagram couldn't be made: {err}") from None
    if existing is not None and graph is existing.graph and old_link is not None and _depth > 0:
        # A sub-assembly's diagram already up to date: its row is left as it is too (nothing written).
        return {**old_link, "notes": built["notes"], "placeholders": built["placeholders"] + nested,
                "ask": built["ask"]}
    # Positions gone since but whose blocks the diagram still has stay listed, so the plan keeps naming them.
    source = {"built_from": len(children), "position_ids": [c["id"] for c in children] + kept_gone,
              "notes": built["notes"][:20]}
    # A rebuilt row stays the one in use if it was set to be.
    was_in_use = bool(replace_link_id and (m.s.node(m.org, replace_link_id) or {}).get("in_use"))
    link = m.link_position_model(position_id, "rbd", rbd.id, "rbd", None, rbd.name, note, source, replace_link_id)
    if was_in_use:
        m.use_position_model(position_id, link["id"])
    if nested:
        built["notes"].append(f"No life model yet inside sub-systems: {', '.join(nested[:8])}"
                              f"{' …' if len(nested) > 8 else ''}. Give each a model on its Models tab and rebuild.")
    return {**link, "notes": built["notes"], "placeholders": built["placeholders"] + nested, "ask": built["ask"]}


def new_rbd(m, db, owners, hidden, position_id: str, owner_id: str, repairable: bool = False,
            start: str = "blank", note: str = "") -> dict:
    """New blank RBD: a diagram of the position's own (any position, a leaf included), saved under
    Design › Systems and linked here as its RBD, as a built one is. ``start``: "blank" (just In and
    Out) or "self" (one block for the position itself, its life model in use; with none, a
    placeholder, flagged). ``repairable``: a repairable diagram (availability), else non-repairable.
    {link..., notes, placeholders}."""
    from backend.maintenance import rbd_derive
    from backend.services import rbds as rbds_service
    from backend.services.rbd_graph import GraphError, normalize_graph, wrap_layout

    if start not in ("blank", "self"):
        raise _errors.Invalid("start is blank (an empty diagram) or self (one block for the position itself).")
    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
    fetch = fetcher(db, owners, hidden)
    nodes = [{"id": "in", "type": "input"}, {"id": "out", "type": "output"}]
    edges, notes, placeholders, unit = [], [], [], "Hours"
    if start == "self":
        _, _, _, unit, block, _ = _tree_parts(m, db, owners, hidden, position_id, with_self=True)
        fields, said = block(p)
        if said:
            notes.append(said)
        if fields is None:
            fields = {"data": {"model_source": rbd_derive.NO_MODEL_SOURCE}}
            placeholders.append(p["name"])
            notes.append(f"{p['name']} has no life model in use, so the diagram can't be worked out yet. Give it one "
                         "on its Models tab, or set the block's model in the builder.")
        bid = rbd_derive._bid(p["id"])
        nodes.append({"id": bid, "type": "component", "label": p["name"], **fields})
        edges = [{"source": "in", "target": bid}, {"source": bid, "target": "out"}]
    graph = {"unit": unit, "nodes": nodes, "edges": edges, **({"repairable": True} if repairable else {})}
    try:
        graph = normalize_graph(graph, resolve_saved_model=lambda mid: fetch("model", mid))
        graph["nodes"] = wrap_layout(graph["nodes"])
        rbd = rbds_service.save_rbd(db, f"{p['name']} RBD"[:200], graph, owner_id or m.org)
    except GraphError as err:
        raise _errors.Invalid(f"The diagram couldn't be made: {err}") from None
    source = {"new": start, "repairable": bool(repairable)}
    link = m.link_position_model(position_id, "rbd", rbd.id, "rbd", None, rbd.name, note, source, None)
    return {**link, "notes": notes, "placeholders": placeholders}


def built_rbd_link(links: list) -> dict | None:
    """Of a position's model rows, its own RBD: built from what's inside, or started there (New blank
    RBD); the one in use first; or None."""
    built = [x for x in links or [] if x.get("model_type") == "rbd" and ((x.get("source") or {}).get("built_from") is not None
                                                                     or (x.get("source") or {}).get("new"))]
    return next((x for x in built if x.get("in_use")), built[0] if built else None)


def _unrewired(graph: dict) -> bool:
    """A diagram still wired as a first build with nothing redundant: every block in series."""
    from backend.services import rbd_missions

    return rbd_missions.all_in_series(graph) and not any(
        n.get("type") in ("knode", "standby", "parallel") for n in graph.get("nodes") or [])


def _rewired(old: dict, fresh: dict, resolve) -> dict:
    """``fresh`` (the tree's wiring, normalised) with each block's settings from ``old`` where it
    was there (its model, repair, costs, planned work, Runs share), the diagram's own settings
    (repairable, crews, costs) kept."""
    from backend.services.rbd_graph import normalize_graph, wrap_layout

    had = {n.get("id"): n for n in old.get("nodes") or [] if isinstance(n, dict)}
    nodes = []
    for n in fresh.get("nodes") or []:
        before = had.get(n.get("id"))
        if before is not None and before.get("type") == n.get("type") == "component":
            data = {**(n.get("data") or {}), **(before.get("data") or {})}
            if (n.get("data") or {}).get("duty") and not (before.get("data") or {}).get("duty"):
                data["duty"] = n["data"]["duty"]
            n = {**n, "data": data}
        nodes.append({k: v for k, v in n.items() if k != "position"})
    keep = {k: v for k, v in old.items() if k not in ("nodes", "edges")}
    out = normalize_graph({**keep, "nodes": nodes, "edges": fresh.get("edges") or []}, resolve_saved_model=resolve)
    out["nodes"] = wrap_layout(out["nodes"])
    return out


def _model_ref(node: dict) -> str | None:
    """The saved model or RBD a block is on (a built block's ``model``/``data.rbd``, or a saved one's
    ``data.model``), or None."""
    d = node.get("data") or {}
    model = node.get("model") or d.get("model") or {}
    return (model.get("modelId") or model.get("model_id") or model.get("saved_model_id")
            or (d.get("rbd") or {}).get("id") or None)


def _stale_blocks(m, old: dict, fresh: dict, children: list) -> set:
    """The blocks of a built diagram (``old``) whose position's model in use changed since: the block
    is still on a model linked to its position (or the sub-diagram built for it), and the position
    now gives another (``fresh``, the diagram built again). A model set on a block by hand that
    isn't one of its position's is never taken for out of date."""
    from backend.maintenance import rbd_derive

    position_of = {rbd_derive._bid(c["id"]): c["id"] for c in children}
    now = {n.get("id"): n for n in fresh.get("nodes") or []}
    out: set = set()
    for n in old.get("nodes") or []:
        pid, f = position_of.get(n.get("id")), now.get(n.get("id"))
        if pid is None or f is None or n.get("type") not in ("component", "subsystem"):
            continue
        was, then = _model_ref(n), _model_ref(f)
        if not was or not then or was == then:
            continue
        linked = {x.get("model_id") for x in m.position_models(pid)}
        if was in linked or (n.get("data") or {}).get("sub_diagram"):
            out.add(n["id"])
    return out


def _add_new_blocks(old: dict, fresh: dict, resolve, refresh=()) -> dict:
    """The diagram as it was, with the positions inside that aren't blocks yet added in series
    before the output (their models as built); every edit to the rest is kept. ``refresh``: blocks
    whose position's model in use changed (:func:`_stale_blocks`), which take the model it has now
    (nothing else about them changes)."""
    from backend.services.rbd_graph import normalize_graph, wrap_layout

    have = {n.get("id") for n in old.get("nodes") or []}
    new = [n for n in fresh.get("nodes") or [] if n.get("type") == "component" and n["id"] not in have]
    # A block still with no model (or on a placeholder) takes the model its position has now
    # (nothing else about it changes); a block given a model by hand, or marked as never failing
    # (Status › Working), is left as it is.
    found = {n["id"]: n for n in fresh.get("nodes") or [] if n.get("type") in ("component", "subsystem")
             and ((n.get("model") and not n["model"].get("placeholder")) or (n.get("data") or {}).get("rbd"))}
    filled = []
    for n in old.get("nodes") or []:
        d = n.get("data") or {}
        f = found.get(n.get("id"))
        bare = not d.get("model") and not d.get("rbd") and d.get("state") not in ("working", "failed")
        if f is None or not (bare or (d.get("model") or {}).get("placeholder") or n.get("id") in refresh):
            filled.append(n)
            continue
        d = {k: v for k, v in d.items() if k not in ("model", "rbd", "sub_diagram", "model_source")}
        if f.get("model") is not None:
            d["model"] = f["model"]
        d.update((f.get("data") or {}))
        filled.append({**n, "type": f.get("type") or n.get("type"), "data": d})
    if not new and filled == list(old.get("nodes") or []):
        return old
    nodes = [{k: v for k, v in n.items() if k != "position"} for n in filled] + new
    edges = [{"source": e.get("source"), "target": e.get("target")} for e in old.get("edges") or []]
    for b in new:
        into_out = [e for e in edges if e["target"] == "out"]
        edges = [e for e in edges if e["target"] != "out"] + [{"source": e["source"], "target": b["id"]} for e in into_out]
        edges.append({"source": b["id"], "target": "out"})
    out = normalize_graph({**{k: v for k, v in old.items() if k not in ("nodes", "edges")}, "nodes": nodes,
                           "edges": edges}, resolve_saved_model=resolve)
    out["nodes"] = wrap_layout(out["nodes"])
    return out


def link_rbd(m, db, owners, hidden, position_id: str, rbd_id: str, note: str = "",
             replace_link_id: str | None = None) -> dict:
    """Link an existing RBD (the reader's, or a sample) to a position, as it is."""
    doc = fetcher(db, owners, hidden)("rbd", str(rbd_id or ""))
    if doc is None:
        raise _errors.NotFound(f"RBD {rbd_id}")
    return m.link_position_model(position_id, "rbd", doc.id, "rbd", None, doc.name, note, None, replace_link_id)
