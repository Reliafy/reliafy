"""Life models on positions: reliability prediction rows (the parts-count method).
See position_models.py.
"""

from __future__ import annotations

from backend.maintenance.core import errors as _errors
from backend.maintenance import store as _store_mod
from backend.maintenance.position_model_store import prediction_doc_of

# ---- reliability prediction rows (the parts-count method) ---------------------------------
#
# A position's predicted failure rate from its parts list (Derryn, 9 Nov 2026: "failure
# prediction in the sense of the parts/component method; this is the only place that should
# go"): the parts listed at the position and every position inside it (replacement parts and
# components; consumables aren't in it), together with, on a product's design, the parts of its
# bill of materials that no parts list in it has (a part on both is counted once, from the parts
# lists, with what's inside it). Each part takes a handbook part type (MIL-HDBK-217F base rate) and a
# quality factor, or an NSWC-11 mechanical component with its conditions (a covariate model); the environment is set once on the position (default: the nearest position
# above with a prediction, else the handbook's ground fixed). The parts count itself is
# backend/services/reliability_prediction.py. It's saved as a reliability prediction (on the
# Predictions page, linked back to the position) and as an exponential model at its rate, so
# the RCM, the calculators and RBDs use it like any model; the link (role prediction) names the
# model and the prediction.

PREDICTION_ROLES = ("replacement", "component")


def _branch(m, root_id: str) -> list[tuple[str, list[str]]]:
    """The position and every position inside it, each with its path below the root."""
    out, stack = [], [(root_id, [])]
    while stack:
        pid, path = stack.pop()
        out.append((pid, path))
        kids = sorted([c for c in m.s.inn(m.org, pid, "PART_OF") if c["label"] == "Position" and not c.get("retired")],
                      key=lambda c: c["name"].lower(), reverse=True)
        stack += [(c["id"], path + [c["name"]]) for c in kids]
    return out


def _assigned(assign: dict | None, previous: dict, part_id, reference) -> dict:
    a = (assign or {}).get(part_id) or (assign or {}).get(reference) or previous.get(reference) or {}
    return a if isinstance(a, dict) else {"record_id": a}


def _line_type(a: dict) -> dict:
    """What a line takes from its assignment: a handbook part type (and a quality factor, or
    None for the part type's default; an NSWC-11 part type: its conditions and, for a rate per
    cycle, its cycles an hour), a rate of the user's own per part, or left out as not an
    electronic part."""
    out = {"record_id": a.get("record_id") or None, "quality_factor": a.get("quality_factor") or None}
    if a.get("record_id") and isinstance(a.get("conditions"), dict) and a["conditions"]:
        out["conditions"] = dict(a["conditions"])
    if a.get("record_id") and a.get("cycles_per_hour") not in (None, ""):
        out["cycles_per_hour"] = a["cycles_per_hour"]
    for k in ("environment", "quality"):  # a handbook part's own covariates (record_covariates.py)
        if a.get("record_id") and a.get(k) not in (None, ""):
            out[k] = a[k]
    if a.get("record_id") and isinstance(a.get("covariates"), dict) and a["covariates"]:
        out["covariates"] = dict(a["covariates"])
    if a.get("rate_per_million_hours") not in (None, ""):
        out["rate_per_million_hours"] = a["rate_per_million_hours"]
    if a.get("excluded"):
        out["excluded"] = True
    return out


def _left_out_keys(left_out) -> set[str]:
    return {str(k) for k in (left_out or []) if isinstance(k, (str, int)) and str(k)}


def prediction_lines(m, position_id: str, assign: dict | None = None, previous: dict | None = None,
                     left_out=None) -> dict:
    """The parts-count lines for a position: {lines (each with part_id, and listing_id and
    position {id, name} when it's on a parts list), source ("parts lists", "bill of materials" or
    "parts lists and bill of materials"), positions, warnings}. A product's design counts both: its
    positions' parts lists, then the parts of its bill of materials that none of them lists (so a
    part added to a parts list never takes the bill of materials' other lines away, and a part on
    both is counted once, as its parts lists have it). ``assign`` {part id or part number:
    {record_id, quality_factor} or {rate_per_million_hours} or {excluded: true}} and ``previous`` (the last prediction's, by part
    number) give part types. ``left_out`` [listing id or part number]: lines left out of this
    prediction (they stay on the parts list); None takes the last prediction's (``previous``'s
    ``_left_out``)."""
    from backend.services import reliability_prediction as rp

    root = m._get(position_id, "Position")
    previous = previous or {}
    out_keys = _left_out_keys(previous.get("_left_out") if left_out is None else left_out)
    lines, warnings, n, branch = [], [], 0, []
    for pid, path in _branch(m, position_id):
        n += 1
        branch.append({"id": pid, "name": path[-1] if path else root["name"], "depth": len(path)})
        here = None
        for x in m._listings_at(pid):
            view = m._listing_view(x)
            if view["role"] not in PREDICTION_ROLES:
                continue
            here = here or view["position"]
            part = view["part"]
            ref = part.get("part_number") or ""
            a = _assigned(assign, previous, part["id"], ref)
            if a.get("record_id") and not a.get("conditions"):
                # A part on an NSWC-11 model its position fixes covariates of starts from them.
                from backend.maintenance import covariate_positions

                fixed = covariate_positions.prediction_conditions(m, pid, a["record_id"])
                if fixed:
                    a = {**a, "conditions": {k: v for k, v in fixed.items() if k != "cycles_per_hour"},
                         **({"cycles_per_hour": fixed["cycles_per_hour"]} if "cycles_per_hour" in fixed else {})}
            lines.append({"part_id": part["id"], "listing_id": view["id"], "position": dict(here), "role": view["role"],
                          "name": part.get("name") or ref or "Part", "reference": ref,
                          "quantity": view.get("quantity") or 1, "assembly": list(path), **_line_type(a),
                          "left_out": view["id"] in out_keys})
    source = "parts lists"
    if root.get("design"):
        # A product's design: its bill of materials too, less the parts a parts list has already.
        on_lists = len(lines)
        bom = rp.lines_from_product(m, position_id, skip=frozenset(ln["reference"].lower() for ln in lines
                                                                   if ln["reference"]))
        if bom.get("lines") or not on_lists:
            warnings += bom.get("warnings") or []
        for ln in bom.get("lines") or []:
            a = _assigned(assign, previous, None, ln.get("reference"))
            lines.append({**ln, "part_id": None, **_line_type(a),
                          "left_out": bool(ln.get("reference")) and ln.get("reference") in out_keys})
        if len(lines) > on_lists or not on_lists:
            source = "parts lists and bill of materials" if on_lists else "bill of materials"
    return {"lines": lines, "source": source, "positions": n, "warnings": warnings,
            "position": {"id": root["id"], "name": root["name"]}, "branch": branch}


def _prediction_links(m, position_id: str) -> list[dict]:
    return [x for x in m.position_models(position_id) if x.get("role") == "prediction"]


def default_environment(m, position_id: str) -> str:
    """The environment a new prediction starts from: this position's last, else the nearest
    position above with one, else the handbook's default."""
    from backend.services import reliability_prediction as rp

    pid = position_id
    seen = set()
    while pid and pid not in seen:
        seen.add(pid)
        for x in _prediction_links(m, pid):
            env = (x.get("source") or {}).get("environment")
            if env:
                return env
        parent = m._parent(pid)
        pid = parent["id"] if parent and parent.get("label") == "Position" else None
    return rp.DEFAULT_ENVIRONMENT


def _previous_types(db, owners, m, position_id: str) -> dict:
    """The part types the position's last prediction used, by part number."""
    from backend.services import reliability_prediction as rp

    out = {}
    for x in _prediction_links(m, position_id):
        doc = rp.get_prediction(db, (x.get("source") or {}).get("prediction_id") or "", owners)
        inputs = (doc.inputs or {}) if doc else {}
        for ln in (inputs.get("lines") or []) + (inputs.get("left_out") or []):
            if ln.get("reference") and (ln.get("record_id") or ln.get("excluded")
                                        or ln.get("rate_per_million_hours") is not None):
                out[ln["reference"]] = _line_type(ln)
        # The lines left out of it (by parts-list entry; a bill of materials' by part number).
        keys = [ln.get("listing_id") or ln.get("reference") for ln in inputs.get("left_out") or []]
        out["_left_out"] = [k for k in keys if k]
    return out


def _no_lines_result(environment: str, mission_time) -> dict:
    """The result when every line is left out of the prediction: nothing counted."""
    from backend.services import reliability_prediction as rp

    env = rp.environment_code(environment or rp.DEFAULT_ENVIRONMENT)
    hours = mission_time if isinstance(mission_time, (int, float)) and mission_time > 0 else rp.DEFAULT_MISSION_HOURS
    return {"failure_rate_per_million_hours": 0.0, "failure_rate_per_hour": 0.0, "mtbf_hours": None,
            "reliability_at_mission": None, "mission_time_hours": hours, "lines": [], "excluded": [],
            "unassigned": [], "warnings": [], "counts": {"lines": 0, "assigned": 0, "unassigned": 0, "excluded": 0},
            "environment": {"code": env}}


def predict_position(m, db, owners, hidden, position_id: str, environment: str | None = None,
                     mission_time=None, assign: dict | None = None, save: bool = False, note: str = "",
                     replace_link_id: str | None = None, owner_id: str | None = None, left_out=None) -> dict:
    """The parts count for a position: previewed (``save`` false: the lines with their part
    types, the environment and the result), or saved as a prediction and an exponential model and
    attached (role prediction; an earlier prediction on the position is replaced). ``left_out``
    [parts-list entry id or part number]: lines kept on the parts list but left out of this
    prediction (None: the last prediction's). The result's lines are the counted lines only, in
    order; the left-out ones are its ``left_out`` and the saved inputs' ``left_out``."""
    from backend.db import to_doc
    from backend.schema import ReliabilityPrediction
    from backend.services import models as models_service
    from backend.services import reliability_prediction as rp

    p = m._get(position_id, "Position")
    if p.get("retired"):
        raise _errors.Invalid(f"{p['name']} has been retired: restore it first.")
    env = environment or default_environment(m, position_id)
    if left_out is not None and not isinstance(left_out, list):
        raise _errors.Invalid("left_out must be a list of parts-list entry ids (or part numbers).")
    got = prediction_lines(m, position_id, assign, _previous_types(db, owners, m, position_id), left_out)
    if not got["lines"] and save:
        raise _errors.Invalid(f"{p['name']} has no parts list (nor anything inside it): add the parts it's made of to its "
                         "parts list first.")
    plain = ("part_id", "listing_id", "position", "role", "left_out")
    counted = [{k: v for k, v in ln.items() if k not in plain} for ln in got["lines"] if not ln["left_out"]]
    skipped = [ln for ln in got["lines"] if ln["left_out"]]
    raw = {"environment": env, "mission_time": mission_time, "notes": note or "",
           "lines": counted or [{"name": "-"}]}
    try:
        inputs = rp.normalise_inputs(raw)
        if counted:
            results = rp.results_for(inputs)
        else:
            inputs["lines"] = []
            results = _no_lines_result(inputs["environment"], inputs["mission_time"])
    except rp.PredictionError as err:
        raise _errors.Invalid(str(err)) from None
    # What was left out, kept with the prediction (so refreshing it leaves them out again).
    inputs["left_out"] = [{"listing_id": ln.get("listing_id"), "name": ln["name"], "reference": ln.get("reference") or "",
                           "quantity": ln.get("quantity") or 1, "assembly": list(ln.get("assembly") or []),
                           **{k: v for k, v in _line_type(ln).items() if v is not None}} for ln in skipped]
    results["left_out"] = [{"name": ln["name"], "reference": ln.get("reference") or "", "quantity": ln.get("quantity") or 1}
                           for ln in skipped]
    results.setdefault("counts", {})["left_out"] = len(skipped)
    preview = {**got, "environment": inputs["environment"], "mission_time": inputs["mission_time"], "results": results}
    if not save:
        return preview
    rate = results.get("failure_rate_per_hour")
    if not rate:
        raise _errors.Invalid("No part on the list has a handbook part type yet: choose one for each part (the "
                         "others are left out), then save.")
    owner = owner_id or m.org
    inputs["position"] = {"id": p["id"], "name": p["name"]}
    name = f"{p['name']}: parts count"[:200]
    pred = ReliabilityPrediction(id=_store_mod.new_id(), name=name, owner_id=owner, inputs=inputs, results=results)
    db[rp.COLLECTION].insert_one(to_doc(pred))
    env_info = results.get("environment") or {}
    model = models_service.import_model(
        db, owner, f"{p['name']} (predicted, parts count)"[:200], "exponential", unit="Hours",
        params=[{"name": "failure_rate", "value": float(rate)}],
        notes=_model_note(p["name"], results, env_info.get("name") or inputs["environment"]))
    db.models.update_one({"_id": model.id}, {"$set": {"results.method": "parts_count",
                                                      "results.prediction_id": pred.id}})
    old = replace_link_id or next((x["id"] for x in _prediction_links(m, position_id)), None)
    counts = results.get("counts") or {}
    source = {"prediction_id": pred.id, "environment": inputs["environment"],
              "environment_name": env_info.get("name"), "mission_time": inputs["mission_time"],
              "rate_per_million_hours": results.get("failure_rate_per_million_hours"),
              "mtbf_hours": results.get("mtbf_hours"), "lines": counts.get("lines"), "assigned": counts.get("assigned"),
              "parts_source": got["source"]}
    link = m.link_position_model(position_id, "model", model.id, "prediction", None, model.name, note, source, old)
    return {**link, "prediction": {"id": pred.id, "results": results}}


def _model_note(name: str, results: dict, environment: str) -> str:
    """The saved model's note: which handbooks its parts count used (and the Navy's statement when
    NSWC-11 is one)."""
    books = [h["short_name"] for h in results.get("handbooks") or []] or ["MIL-HDBK-217F"]
    note = f"A {' and '.join(books)} parts count of {name}'s parts list in {environment}."
    if results.get("disclaimer"):
        note += " " + results["disclaimer"]
    return note


def prediction_detail(db, owners, link: dict, model_doc=None) -> dict | None:
    """The saved prediction behind a prediction row (or a built item's copy of one): every line's
    contribution, the factors and the handbook, as the Predictions page shows them."""
    doc = prediction_doc_of(db, owners, link, model_doc)
    if doc is None:
        return None
    return {"id": doc.id, "name": doc.name, "results": doc.results, "environment": (doc.inputs or {}).get("environment"),
            "mission_time": (doc.inputs or {}).get("mission_time")}
