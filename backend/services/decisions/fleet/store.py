"""Saved fleets: create, copy, list, rename, delete and replace the items; the
stamp of the model a forecast was worked out from; and the list's headline.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid

from backend.db import from_doc, to_doc
from backend.schema import Fleet
from backend.services import access
from backend.services import alt as alt_service
from backend.services import models as models_service
from backend.services import recurrent as recurrent_service
from backend.services import time_zones
from backend.services.access import list_query as _list_query
from backend.units import normalize_unit, unit_in_text

from backend.services.decisions.fleet.validation import (
    ESTIMATE_KEYS,
    FleetNotFound,
    FleetValidationError,
    MODEL_COLLECTIONS,
    MODEL_KINDS,
    _clean_items,
    _clean_settings,
    period_days,
    unit_count,
)
from backend.services.decisions.fleet.repairable import REPAIRABLE_FAMILIES


NOT_ONE_LIFE_KINDS = ("competing_risks", "nonparametric", "per_demand", "joint", "two_clock", "correlated_lives")
#: Why a saved model that isn't one life distribution can't drive a forecast (its form's list says so too).
NOT_ONE_LIFE = ("A forecast needs a life distribution (or a regression, accelerated life or repairable model). A "
                "model by failure mode, a curve with no distribution, or a count of demands has no life to age each "
                "item along: fit every failure as one life, or as two groups, and forecast with that.")


def create_fleet(db, name: str, model_id: str, owner_id: str, model_kind: str | None = None) -> Fleet:
    """A new fleet on ``model_id``. ``model_kind`` says which collection it's
    in: "alt" (an ALT model), "recurrent" (a recurrent-event model), or "life"
    (the default) for a saved non-repairable model — stored as "regression" when that
    model is a regression model."""
    if not (name or "").strip():
        raise FleetValidationError("The fleet needs a name.")
    model_kind = model_kind or "life"
    if model_kind not in MODEL_KINDS:
        raise FleetValidationError(
            f"Unknown model kind '{model_kind}' (life, regression, alt or recurrent).")
    settings = _clean_settings(None)
    unit = None
    if model_kind == "recurrent":
        doc = recurrent_service.get_model(db, model_id, owner_id)
        if doc is None:
            raise FleetValidationError("Recurrent model not found.")
        if (doc.results or {}).get("family", "nhpp") == "regression":
            # Covariate models have no fleet forecast yet: items carry no covariates here.
            raise FleetValidationError(REPAIRABLE_FAMILIES)
        unit = (doc.results or {}).get("unit")
    elif model_kind == "alt":
        if alt_service.get_model(db, model_id, owner_id) is None:
            raise FleetValidationError("ALT model not found.")
        # Each item is forecast at its own stress: first failures (#234).
        settings["method"] = "single"
    else:
        model = models_service.get_model(db, model_id, owner_id)
        if model is None:
            raise FleetValidationError("Non-repairable model not found.")
        kind = (model.results or {}).get("kind")
        unit = (model.results or {}).get("unit")
        if kind in NOT_ONE_LIFE_KINDS:
            raise FleetValidationError(NOT_ONE_LIFE)
        if kind == "regression":
            model_kind = "regression"
            settings["method"] = "single"
        else:
            model_kind = "life"
    # A life in calendar time (months in service) passes by itself: a month of it a month.
    if period_days(unit):
        settings["default_rate"] = round(period_days(settings["period_label"]) / period_days(unit), 6)
    fleet = Fleet(
        id=uuid.uuid4().hex,
        name=name.strip(),
        owner_id=owner_id,
        model_id=model_id,
        model_kind=model_kind,
        settings=settings,
        items=[],
    )
    db.fleets.insert_one(to_doc(fleet))
    return fleet


def duplicate_fleet(db, source: Fleet, owner_id: str, name: str | None = None) -> Fleet:
    """A copy of ``source`` (its model, settings and items, each item with a
    new id) owned by ``owner_id``: another scenario to change and compare.
    Meter-reading state stays with the original."""
    name = (name or "").strip() or f"{source.name} (copy)"
    items = []
    for it in source.items or []:
        copy = {k: v for k, v in it.items() if k not in ESTIMATE_KEYS}
        copy["id"] = uuid.uuid4().hex
        items.append(copy)
    fleet = Fleet(
        id=uuid.uuid4().hex,
        name=name[:200],
        owner_id=owner_id,
        model_id=source.model_id,
        model_kind=source.model_kind,
        settings=dict(source.settings or {}),
        items=items,
    )
    db.fleets.insert_one(to_doc(fleet))
    return fleet


def list_fleets(db, owner_id, hidden=frozenset(), shared=frozenset()) -> list[Fleet]:
    return [
        from_doc(Fleet, d)
        for d in db.fleets.find(_list_query(owner_id, shared)).sort("created_at", -1)
        if d["_id"] not in hidden
    ]


def get_fleet(db, fleet_id: str, owner_id=None) -> Fleet | None:
    query = {"_id": fleet_id}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(Fleet, db.fleets.find_one(query))


def rename_fleet(db, fleet_id: str, name: str, owner_id: str) -> Fleet:
    fleet = get_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise FleetNotFound(fleet_id)
    fleet.name = name
    fleet.updated_at = access.next_updated_at(fleet.updated_at)
    db.fleets.update_one(
        {"_id": fleet_id, "owner_id": owner_id},
        {"$set": {"name": name, "updated_at": fleet.updated_at}},
    )
    return fleet


def change_model(db, fleet_id: str, model_id: str, owner_id: str) -> Fleet:
    """The same forecast (its items, settings and spares) worked out from another saved life: a refit
    with six more months of data, saved as a model of its own. Only from one plain life to another
    counted in the same unit: the items' use and rates are in it, and a model with covariates or a
    repairable one needs other things of each item."""
    fleet = get_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise FleetNotFound(fleet_id)
    model = models_service.get_model(db, model_id, owner_id)
    if model is None:
        raise FleetValidationError("Non-repairable model not found.")
    results = model.results or {}
    if results.get("kind") in NOT_ONE_LIFE_KINDS:
        raise FleetValidationError(NOT_ONE_LIFE)
    if fleet.model_kind != "life" or results.get("kind") == "regression":
        raise FleetValidationError("Only a forecast on a plain life can change to another one. For a model with "
                                   "covariates, an accelerated life or a repairable model, make a new forecast.")
    now = models_service.get_model(db, fleet.model_id, owner_id)
    was = normalize_unit((now.results or {}).get("unit")) if now is not None else None
    unit = normalize_unit(results.get("unit"))
    if was and unit and was != unit:
        raise FleetValidationError(f"{model.name} is in {unit_in_text(results.get('unit'))} and this forecast's items "
                                   f"are in {unit_in_text(now.results.get('unit'))}: make a new forecast with it.")
    fleet.model_id = model_id
    fleet.updated_at = access.next_updated_at(fleet.updated_at)
    db.fleets.update_one({"_id": fleet_id, "owner_id": owner_id},
                         {"$set": {"model_id": model_id, "updated_at": fleet.updated_at}})
    return fleet


def delete_fleet(db, fleet_id: str, owner_id: str) -> None:
    result = db.fleets.delete_one({"_id": fleet_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise FleetNotFound(fleet_id)


def replace_items(db, fleet_id: str, settings, items, owner_id: str,
                  expected_updated_at: str | None = None) -> Fleet:
    fleet = get_fleet(db, fleet_id, owner_id)
    if fleet is None or fleet.owner_id != owner_id:
        raise FleetNotFound(fleet_id)
    query = {"_id": fleet_id, "owner_id": owner_id}
    if expected_updated_at and fleet.updated_at is not None:
        if not access.timestamps_match(fleet.updated_at, expected_updated_at):
            raise access.EditConflict()
        # Conditional on the stamp checked: a save racing in between conflicts.
        query["updated_at"] = fleet.updated_at
    fleet.settings = _clean_settings(settings)
    previous = {it.get("id"): it for it in (fleet.items or [])}
    fleet.items = _clean_items(items)
    today = time_zones.today(time_zones.of_owner(db, fleet.owner_id)).isoformat()
    for it in fleet.items:
        # Rate-estimator state belongs to the server; keep it across UI saves.
        old = previous.get(it["id"]) or {}
        for key in ESTIMATE_KEYS:
            if key in old:
                it[key] = old[key]
        # The day its current use was entered: kept while the use is unchanged, today when it's new
        # or changed (a passed start date carries the use forward from it, _carry_use).
        same = old and abs(float(old.get("current_use") or 0.0) - it["current_use"]) <= 1e-12
        if same and old.get("use_as_at"):
            it["use_as_at"] = old["use_as_at"]
        elif not same:
            it["use_as_at"] = today
    fleet.updated_at = access.next_updated_at(fleet.updated_at)
    result = db.fleets.update_one(
        query,
        {"$set": {"settings": fleet.settings, "items": fleet.items,
                  "updated_at": fleet.updated_at}},
    )
    if result.matched_count == 0:
        raise access.EditConflict()
    return fleet


# The saved results a forecast reads from any kind of model: a change in any of them is a change of
# model (a refit, new parameters), a rename isn't.
_STAMP_KEYS = ("kind", "family", "distribution_id", "distribution", "params", "extras", "coefficients", "unit")


def model_stamp(db, fleet: Fleet, owners=None) -> dict | None:
    """The fleet's model as it is now, to tell later whether it changed: ``{"key"`` (a fingerprint
    of what the forecast reads), ``"model"`` ({name, distribution, distribution_id, unit, params:
    [{name, value}]}, a short summary to show)}``; None when the model is gone."""
    kind = fleet.model_kind
    if kind == "recurrent":
        doc = recurrent_service.get_model(db, fleet.model_id, owners)
    elif kind == "alt":
        doc = alt_service.get_model(db, fleet.model_id, owners)
    else:
        doc = models_service.get_model(db, fleet.model_id, owners)
    if doc is None:
        return None
    results = doc.results or {}
    raw = json.dumps({k: results.get(k) for k in _STAMP_KEYS}, sort_keys=True, default=str)
    params = [{"name": str(p.get("name") or ""), "value": float(p["value"])}
              for p in results.get("params") or []
              if isinstance(p, dict) and isinstance(p.get("value"), (int, float)) and math.isfinite(p["value"])]
    return {
        "key": hashlib.sha256(raw.encode()).hexdigest()[:24],
        "model": {"name": doc.name, "distribution": results.get("distribution"),
                  "distribution_id": results.get("distribution_id"), "unit": results.get("unit") or "",
                  "params": params[:6]},
    }


def models_changed_at(db, fleets) -> dict:
    """{model id: when its figures last changed (aware UTC; None when unknown)} for the fleets' models that
    still exist, one read per kind of model. A model saved before that was kept gives its last change of any
    kind, a rename included."""
    from backend.services.workspace_changes import aware

    by_collection: dict = {}
    for f in fleets or []:
        by_collection.setdefault(MODEL_COLLECTIONS.get(f.model_kind, "models"), set()).add(f.model_id)
    out = {}
    for collection, ids in by_collection.items():
        for doc in db[collection].find({"_id": {"$in": sorted(i for i in ids if isinstance(i, str))}},
                                       {"updated_at": 1, "figures_changed_at": 1}):
            out[doc["_id"]] = aware(doc.get("figures_changed_at") or doc.get("updated_at"))
    return out


def headline(fleet: Fleet, forecast: dict) -> str:
    if forecast.get("status") != "ok":
        return "Needs attention — the linked model is unavailable."
    label = forecast.get("period_label", "periods")
    return (
        f"≈ {forecast.get('expected', 0):.1f} failures expected over "
        f"{forecast.get('periods', 0)} {label} ({unit_count(fleet.items)} items)"
    )
