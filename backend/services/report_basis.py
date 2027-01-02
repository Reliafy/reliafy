"""What a report was made of, to tell whether it has changed since it was issued.

An issue (:mod:`backend.services.report_issues`) keeps the page as it read, and beside it this: the
saved work behind each section. "Changed since issue 2" compares the work, never the page, because
the page moves on its own. A simulated diagram gives other figures each time it's run, a forecast
runs from today, and a new version of the app rounds or words a figure another way. None of those is
a change to the report.

So what is compared is what somebody typed, picked or fitted: a model's settings and the parameters
it found, a dataset's rows, a diagram's blocks and connections with the models behind them, a
forecast's items and settings, an analysis' inputs, and the report's own words and order. Numbers are
the same within :data:`SAME`, finer than anything a page shows.

What's kept is the work itself and not a hash of it, so next year's code can compare the parts it
still has in common with an issue made today, and leave out a part one of the two doesn't know.
"""

from __future__ import annotations

import math
from typing import Any, Callable

from backend.services import rbds as rbds_service
from backend.units import canonical_unit

#: A diagram as its shared page draws it, given (db, workspace, its owner, its id, its graph): the planned
#: work of the positions its blocks stand for comes from the maintenance side, which this doesn't import.
Drawn = Callable[[Any, str, str, str, dict], dict]

VERSION = 1

#: Two numbers are the same within this fraction: a page shows four figures, and a fit done again on
#: the same data can differ in the seventh.
SAME = 1e-5

#: Names and notes that aren't on the page, and ids that say where a thing is kept, not what it is.
_NOT_SHOWN = frozenset({"id", "_id", "notes", "dataset_id", "modelId", "saved_model_id", "owner_id", "updated_by",
                        "from_library"})

#: An item's own record of when it was last heard from: the date moves with nothing else changing.
_ITEM_DATES = frozenset({"last_reading_at", "last_reading_use", "latest_read_at", "estimated_rate_n"})

#: How deep diagrams nested in diagrams are followed (the analysis' own limit is below this).
_DEPTH = 6


def _tidy(value: Any, drop: frozenset = _NOT_SHOWN) -> Any:
    """``value`` without the keys in ``drop`` and without anything empty, so a setting left out and one
    saved as blank, off or null are the same."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in drop:
                continue
            if (kept := _tidy(v, drop)) is not None:
                out[str(k)] = kept
        return out or None
    if isinstance(value, (list, tuple)):
        rows = [_tidy(v, drop) for v in value]
        return rows if any(r is not None for r in rows) else None
    if isinstance(value, str):
        return value.strip() or None
    if value is False or (isinstance(value, float) and not math.isfinite(value)):
        return None
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _named(params: Any) -> dict | None:
    """A parameter list as {name: value}: the values the fit found, without their intervals."""
    out = {}
    for i, p in enumerate(params if isinstance(params, list) else []):
        if isinstance(p, dict):
            out[f"{p.get('part') or ''}{p.get('name') or i}"] = p.get("value")
        else:
            out[str(i)] = p
    return _tidy(out)


def _fit(doc: dict) -> dict:
    """What a saved model found, whichever kind it is."""
    results = doc.get("results") or {}
    life = results.get("life_model")
    fit: dict[str, Any] = {
        "distribution": results.get("distribution_id") or doc.get("distribution_id") or None,
        "unit": canonical_unit(results.get("unit")) or None,
        "threshold": results.get("threshold"),
        "params": _named(results.get("params")),
        "coefficients": _named(results.get("coefficients")),
        "path": _tidy(results.get("path_param_mean")),
        "life": _named(life.get("params")) if isinstance(life, dict) else _tidy(life),
    }
    if not any(fit[k] for k in ("params", "coefficients", "path")):
        # An estimate has no parameters: it is its curve. Failures by mode, each mode's own.
        curves = (results.get("functions") or {}).get("curves") or results.get("curves") or {}
        fit["curve"] = _tidy({k: curves.get(k) for k in ("x", "sf", "cif")})
    return fit


def _model(doc: dict) -> dict:
    return {"kind": doc.get("kind") or None, "spec": _tidy(doc.get("spec")), "fit": _fit(doc)}


def _dataset(doc: dict) -> dict:
    return {"rows": doc.get("checksum") or None, "measurements": (doc.get("measurements") or {}).get("checksum") or None}


def _place(value: Any) -> Any:
    """A block's place on the canvas to the nearest half pixel, as the builder's own check has it."""
    return round(value * 2) / 2 if isinstance(value, (int, float)) and math.isfinite(value) else value


def _with_named_params(value: Any) -> Any:
    """A block's settings with each parameter list as {name: value}: an interval kept with a fit's
    parameters isn't part of the diagram."""
    if isinstance(value, dict):
        return {k: _named(v) if k == "params" and isinstance(v, list) else _with_named_params(v)
                for k, v in value.items()}
    return [_with_named_params(v) for v in value] if isinstance(value, list) else value


def _drawing(graph: dict) -> dict:
    """A diagram as drawn: its blocks by id with their place and settings, its connections, and its own
    settings. Not what was typed on its Design and Targets tabs, nor what the canvas adds on a save
    (:func:`rbds._drawn` draws the same line for "last edited")."""
    blocks = {}
    for n in graph.get("nodes") or []:
        if isinstance(n, dict):
            at = n.get("position") or {}
            blocks[str(n.get("id"))] = {
                "type": n.get("type"), "x": _place(at.get("x")), "y": _place(at.get("y")),
                "in": n.get("parentNode") or n.get("parentId"), "data": _tidy(_with_named_params(n.get("data") or {}))}
    links = {}
    for e in graph.get("edges") or []:
        if isinstance(e, dict):
            ends = [str(e.get(k) or "") for k in ("source", "sourceHandle", "target", "targetHandle")]
            links[">".join(ends)] = _tidy(e.get("data")) or True
    settings = {k: v for k, v in graph.items() if k not in ("nodes", "edges", "tab_settings", "unit")}
    return {"blocks": blocks, "links": links, "settings": _tidy(settings),
            "unit": canonical_unit(graph.get("unit")) or None}


def _models_used(db, value: Any, owners: list) -> dict | None:
    """The fits a diagram or a fault tree reads from saved models as they are now (a block on a
    regression or a repairable model carries only the model's id): {id: fit}."""
    refs = rbds_service._resolved_refs(value, set())
    for n in (value or {}).get("nodes") or []:
        if isinstance(n, dict) and n.get("type") == "loadshare":
            refs.add(rbds_service._ref_id((n.get("data") or {}).get("model")))
    out = {}
    for ref in sorted(r for r in refs if r):
        kind, _, rest = ref.partition(":")
        coll, item = {"alt": ("alt_models", rest), "repairable": ("recurrent_models", rest)}.get(kind, ("models", ref))
        doc = db[coll].find_one({"_id": item, "owner_id": {"$in": owners}})
        if doc is None and coll == "models":
            doc = db.recurrent_models.find_one({"_id": item, "owner_id": {"$in": owners}})
        out[ref] = _fit(doc) if doc else None
    return out or None


def _nested(db, graph: dict, owners: list, depth: int = 0, seen: frozenset = frozenset()) -> dict | None:
    """The saved diagrams drawn inside this one, at any depth: {id: name, drawing, models}."""
    out: dict[str, Any] = {}
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict) or n.get("type") != "subsystem":
            continue
        ref = ((n.get("data") or {}).get("rbd") or {}).get("id")
        if not ref or ref in seen or depth >= _DEPTH:
            continue
        sub = rbds_service.get_rbd(db, ref, owners)
        out[ref] = None if sub is None else {"name": sub.name, "drawing": _drawing(sub.graph or {}),
                                             "models": _models_used(db, sub.graph or {}, owners)}
        if sub is not None:
            out.update(_nested(db, sub.graph or {}, owners, depth + 1, seen | {ref}) or {})
    return out or None


def _shown(doc: dict, graph: dict, at: float | None) -> dict:
    """What a diagram's figures are for: the time (and band) it's read at, or for an availability
    diagram the window it was last calculated over. Never the figures: each simulation has its own."""
    if not graph.get("repairable"):
        calc = rbds_service.saved_calc(doc)
        return {"time": at or calc["evaluate_at"], "band": _tidy(calc["band"])}
    simulated = (doc.get("availability_cache") or {}).get("result") or {}
    if simulated:
        return {"calculated": True, "window": simulated.get("t_simulation")}
    exact = [e for e in (doc.get("exact_cache") or {}).values() if isinstance(e, dict) and e.get("result")]
    if not exact:
        return {"calculated": None, "window": None}
    last = max(exact, key=lambda e: str(e.get("computed_at") or ""))
    return {"calculated": True, "window": ((last["result"] or {}).get("exact") or {}).get("window")}


def _diagram(db, doc: dict, owner: str, owners: list, at: float | None, drawn: Drawn) -> dict:
    from backend.services import rbd_live_models

    graph = rbd_live_models.refresh(db, doc.get("graph") or {}, owners)
    # A block that stands for a position is drawn with the position's planned work, as the page draws it.
    graph = drawn(db, owner, doc["owner_id"], doc["_id"], graph)
    return {"drawing": _drawing(graph), "models": _models_used(db, graph, owners),
            "nested": _nested(db, graph, owners), "shown": _shown(doc, graph, at)}


def _forecast(db, doc: dict, owners: list) -> dict:
    from backend.schema import FLEET_MODEL_COLLECTIONS, fleet_model_kind

    kind = fleet_model_kind(doc)
    model = db[FLEET_MODEL_COLLECTIONS[kind]].find_one({"_id": doc.get("model_id"), "owner_id": {"$in": owners}})
    return {"settings": _tidy(doc.get("settings")), "items": _tidy(doc.get("items"), _NOT_SHOWN | _ITEM_DATES),
            "model": {"name": model.get("name"), **_model(model)} if model else None}


def of_item(db, collection: str, artifact_id: str, owner: str, drawn: Drawn, at: float | None = None) -> dict | None:
    """What one section's item is made of; None when it isn't in the workspace (any more)."""
    from backend.config import SAMPLE_OWNER
    from backend.services import reports as reports_service

    doc = db[collection].find_one({"_id": artifact_id})
    if doc is None or not reports_service.item_allowed(doc, owner):
        return None
    owners = [owner, SAMPLE_OWNER]
    if collection == "rbds":
        made = _diagram(db, doc, owner, owners, at, drawn)
    elif collection == "datasets":
        made = _dataset(doc)
    elif collection == "fleets":
        made = _forecast(db, doc, owners)
    elif collection == "fault_trees":
        made = {"tree": _tidy(_with_named_params(doc.get("tree") or {}), _NOT_SHOWN - {"id"}),
                "models": _models_used(db, doc.get("tree") or {}, owners)}
    elif "inputs" in doc:  # an analysis or a prediction: worked out from its inputs when it was saved
        made = {"kind": doc.get("kind") or None, "inputs": _tidy(doc.get("inputs"))}
    else:
        made = _model(doc)
    return {"name": doc.get("name") or None, **made}


def of_report(db, report: dict, owner: str, drawn: Drawn) -> dict:
    """What a whole report is made of, for :func:`changes` to compare with later (``report_view.made_of``)."""
    return {
        "v": VERSION,
        "words": {"title": report.get("name") or "", "author": report.get("author") or "",
                  "introduction": report.get("introduction") or ""},
        "sections": [{
            "collection": s["collection"],
            "artifact_id": s["artifact_id"],
            "note": s.get("note") or "",
            "item": of_item(db, s["collection"], s["artifact_id"], owner, drawn, s.get("at")),
        } for s in report.get("sections") or []],
    }


def same(a: Any, b: Any) -> bool:
    """Whether two parts say the same: numbers within :data:`SAME`, the rest exactly."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    number = (int, float)
    if isinstance(a, number) and isinstance(b, number) and not isinstance(a, bool) and not isinstance(b, bool):
        return math.isclose(a, b, rel_tol=SAME)  # none of its own near 0: an ALT constant can be 5e-26
    return a == b


def _same_part(then: dict | None, now: dict | None) -> bool:
    """As :func:`same`, over the parts both know: one added to the app since the issue was made isn't
    a change to the report."""
    if then is None or now is None:
        return then is now
    return all(same(then[k], now[k]) for k in then.keys() & now.keys())


def changes(then: dict, now: dict) -> list[dict]:
    """What differs in a report since an issue, in the order it's read: ``{"what": "title" | "author" |
    "introduction"}``, ``{"what": "section", "name", "how": "changed" | "added" | "removed"}`` and
    ``{"what": "order"}``. Empty when nothing has changed."""
    out: list[dict] = []
    words_then, words_now = then.get("words") or {}, now.get("words") or {}
    out += [{"what": k} for k in ("title", "author", "introduction")
            if k in words_then and k in words_now and words_then[k] != words_now[k]]

    def by_item(basis: dict) -> dict:
        return {(s["collection"], s["artifact_id"]): s for s in basis.get("sections") or []}

    def name(*sections: dict) -> str | None:
        return next((n for s in sections if (n := (s.get("item") or {}).get("name"))), None)

    was, are = by_item(then), by_item(now)
    for key, s in are.items():
        old = was.get(key)
        if old is None:
            out.append({"what": "section", "name": name(s), "how": "added"})
        elif old.get("note") != s.get("note") or not _same_part(old.get("item"), s.get("item")):
            out.append({"what": "section", "name": name(s, old), "how": "changed"})
    out += [{"what": "section", "name": name(s), "how": "removed"} for key, s in was.items() if key not in are]
    if [k for k in was if k in are] != [k for k in are if k in was]:
        out.append({"what": "order"})
    return out
