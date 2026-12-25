"""Model persistence and re-fit-on-demand.

A saved Model stores only the recipe (dataset + fit spec) and a cache of the
computed results. Fitted SurPyval models can't be pickled, so when the
calculator needs a *live* model (to evaluate functions at covariate values) we
re-fit from the dataset + spec and cache the live model in memory, keyed by the
persistent model id.
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

import numpy as np
import surpyval

from backend import fitting, life_bounds, regression_bands
from backend.services import access
from backend.db import from_doc, to_doc
from backend.schema import Model
from backend.units import canonical_unit
from backend.services import datasets as datasets_service
from backend.services.access import list_query as _list_query
from backend.optional import left_out

# Maps a persistent model id -> the ephemeral fitting cache id of its live,
# re-fitted model. Bounded; entries are rebuilt on a miss.
_LIVE: "OrderedDict[str, str]" = OrderedDict()
_LIVE_MAX = 64
# The saved model's ``updated_at`` each live model was built from, where known.
# With several worker processes, another one may refit or change the model:
# a live model built from an older version is then rebuilt, not served.
_LIVE_AT: dict[str, str] = {}


def _version(updated_at) -> str:
    """``updated_at`` as stored: MongoDB keeps milliseconds, and may hand it
    back without a time zone (UTC)."""
    if isinstance(updated_at, datetime):
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        updated_at = updated_at.astimezone(timezone.utc)
        return updated_at.replace(microsecond=updated_at.microsecond // 1000 * 1000).isoformat()
    return str(updated_at)


def _stale(model_id: str, model) -> bool:
    """Whether the live model kept for ``model_id`` was built from an older
    version of the saved model than ``model`` (another worker changed it)."""
    seen = _LIVE_AT.get(model_id)
    return seen is not None and seen != _version(getattr(model, "updated_at", None))


def _forget_live(model_id: str) -> None:
    _LIVE.pop(model_id, None)
    _LIVE_AT.pop(model_id, None)



class ModelNotFound(KeyError):
    """Raised when a model id is unknown."""


def _spec(model: Model) -> dict:
    return model.spec or {}


#: Rows that may be one period's failures and what was in service at its end, every unit counted from new:
#: the fit page's question wasn't answered, or was answered yes.
ONE_PERIOD = ("unanswered", "yes")


def save_model(
    db,
    name: str,
    dataset,
    distribution_id: str,
    mapping: dict,
    covariates: list | None,
    formula: str | None,
    unit: str | None = None,
    owner_id: str = "",
    options: dict | None = None,
    covariate_units: dict | None = None,
    reading_once: bool = False,
    one_period: str | None = None,
) -> Model:
    """Fit and persist a model. Raises ``fitting.FitError`` on a bad fit.
    ``reading_once``: the columns were read this way for this fit only
    (``dataset_reading.last_model_mapping``).
    ``covariate_units`` (optional, regression only: ``{column: unit}``) is
    kept in the spec, so a refit shows the same units (#265).
    ``one_period`` (ONE_PERIOD): kept with the results, for the note beside the life."""
    df = datasets_service.load_dataframe(dataset)
    result = fitting.fit(
        distribution_id, df, mapping, covariates, formula, unit, options=options,
        covariate_units=covariate_units,
    )
    if one_period in ONE_PERIOD:
        result["one_period"] = one_period
    # "Best fit" resolves to a concrete winner at fit time: persist that, so
    # the saved model (and its refit-on-demand spec) is stable forever.
    resolved_id = result.get("distribution_id", distribution_id)
    # Persist the fitted model itself so the calculator/confidence bounds
    # rehydrate it directly instead of re-fitting from the dataset on demand.
    # Skip regression models: surpyval's from_dict doesn't restore the formula /
    # design-matrix transformer, so those still refit on demand (#59 follow-up).
    fcache = (result.get("functions") or {}).get("model_id")
    serialized = fitting.serialize_live(fcache) if (fcache and result.get("kind") != "regression") else None

    model = Model(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=owner_id or dataset.owner_id,
        dataset_id=dataset.id,
        kind=result.get("kind", "distribution"),
        distribution_id=resolved_id,
        spec={
            "distribution_id": resolved_id,
            "mapping": {k: v for k, v in mapping.items() if v},
            "covariates": list(covariates or []),
            "formula": formula or None,
            "unit": canonical_unit(unit),
            "options": result.get("options") or None,
            **({"covariate_units": result["covariate_units"]} if result.get("covariate_units") else {}),
            # How the dataset read its columns when this model was fitted.
            **({"reading": dict(dataset.reading)} if getattr(dataset, "reading", None) else {}),
            **({"reading_once": True} if reading_once else {}),
        },
        results=result,
        serialized=serialized,
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.models.insert_one(to_doc(model))
    # The fit just made is the saved model's live one: the calculator answers
    # from it at once, rather than each of its first requests fitting again.
    keep_live(model.id, fcache, updated_at=model.updated_at)
    return model


def import_model(
    db,
    uid: str,
    name: str,
    distribution: str,
    unit: str | None = None,
    data: dict | None = None,
    params: list | None = None,
    options: dict | None = None,
    extras: dict | None = None,
    notes: str | None = None,
    source_dataset_id: str | None = None,
    evidence: dict | None = None,
) -> Model:
    """Create a model from an external fit (e.g. a SurPyval notebook).

    Two modes:

    * **with data** — ``data`` holds arrays (``x`` required, optional ``c``/``n``).
      A dataset is created from them and the model is fit through the normal
      path, so the result is identical to an in-app fit (probability plot,
      bounds, goodness-of-fit) and stays editable/refittable.
    * **params-only** — no data, just ``params`` (+ optional ``options`` extras).
      Reliability functions and life metrics are available; there's no plot.
      ``notes`` and ``source_dataset_id`` (the dataset the parameters were
      fitted to elsewhere) are kept in the spec as references only — the
      model is never refitted from that dataset. ``evidence`` (``{"failures",
      "total_time", "terminated"?}``) in place of ``params``: a constant rate
      known as failures in a total time, with its exact bounds.

    Raises ``fitting.FitError`` on a bad distribution/params/data.
    """
    import pandas as pd

    distribution_id = fitting.resolve_distribution_id(distribution)
    seen = None
    if evidence:
        from backend import exact_exponential

        if distribution_id != "exponential":
            raise fitting.FitError("Failures in a total time give a constant rate: use the exponential distribution.")
        try:
            seen = exact_exponential.experience(evidence.get("failures"), evidence.get("total_time"),
                                                evidence.get("terminated") or exact_exponential.TIME)
        except ValueError as exc:
            raise fitting.FitError(str(exc)) from exc
        params = [{"name": "failure_rate", "value": seen["r"] / seen["T"]}]

    if data and data.get("x"):
        x = list(data["x"])
        cols = {"x": x}
        mapping = {"x": "x"}
        c = data.get("c")
        if c is not None and any(int(v) != 0 for v in c):
            cols["c"] = list(c)
            mapping["c"] = "c"
        n = data.get("n")
        if n is not None and any(int(v) != 1 for v in n):
            cols["n"] = list(n)
            mapping["n"] = "n"
        lengths = {len(v) for v in cols.values()}
        if len(lengths) != 1:
            raise fitting.FitError("data arrays x/c/n must all be the same length.")
        csv_bytes = pd.DataFrame(cols).to_csv(index=False).encode()
        dataset = datasets_service.create_dataset(db, f"{name} (imported)", csv_bytes, uid)
        return save_model(
            db, name, dataset, distribution_id, mapping, [], None, unit, uid, options=options
        )

    # Params-only: extras carry actual fitted values (gamma/p/f0). Drop the
    # no-op defaults (offset 0, lfp 1, zi 0) so a plain model stays plain.
    clean = {}
    for key, default in (("gamma", 0.0), ("p", 1.0), ("f0", 0.0)):
        v = (extras or {}).get(key)
        if v is not None and float(v) != default:
            clean[key] = float(v)
    result = fitting.result_from_params(distribution_id, params, clean or None, unit, seen)
    spec = {"distribution_id": distribution_id, "unit": canonical_unit(unit),
            "params_only": True, "options": result.get("options") or None}
    if (notes or "").strip():
        spec["notes"] = notes.strip()
    if source_dataset_id:
        spec["source_dataset_id"] = source_dataset_id
    model = Model(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=uid,
        dataset_id="",
        kind="distribution",
        distribution_id=distribution_id,
        spec=spec,
        results=result,
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.models.insert_one(to_doc(model))
    return model


def save_two_clock_from_params(db, uid: str, name: str, distribution: str, params: dict, unit: str | None = None,
                               second_unit: str | None = None, usage_rate=None, notes: str | None = None) -> Model:
    """Save a model on two clocks typed in from its parameters (``params``: the distribution's by
    SurPyval name plus ``k``). Saved like a fitted one (kind two_clock, its live model serialised),
    so missions, RBD blocks, the Explorer and forecasts take it the same way. Raises FitError."""
    from backend import two_clocks

    try:
        live = two_clocks.from_params(distribution, params, canonical_unit(unit), second_unit or "")
        result = two_clocks.params_result(live, distribution, canonical_unit(unit), usage_rate)
    except two_clocks.TwoClockError as exc:
        raise fitting.FitError(str(exc)) from None
    grid = (result.get("at_rate") or {}).get("curves", {}).get("x") or [0.0, 1.0]
    cache_id = fitting.store_live(live, grid)
    fitting.stamp_unit(live, unit)
    result["unit"] = fitting.model_unit(live, unit)
    result["options"] = {two_clocks.UNIT_KEY: result["second_unit"]}
    result["functions"] = {"model_id": cache_id}
    result = fitting._json_safe(result)
    spec = {"distribution_id": distribution, "unit": canonical_unit(unit), "params_only": True,
            "options": result["options"]}
    if (notes or "").strip():
        spec["notes"] = notes.strip()
    model = Model(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=uid,
        dataset_id="",
        kind=two_clocks.KIND,
        distribution_id=distribution,
        spec=spec,
        results=result,
        serialized=fitting.serialize_live(cache_id),
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.models.insert_one(to_doc(model))
    keep_live(model.id, cache_id, updated_at=model.updated_at)
    return model


#: Earlier versions kept on a model edited from parameters (spec.versions).
MAX_VERSIONS = 50


def update_params(db, model_id: str, owner_id: str, distribution: str, params: list, unit: str | None = None) -> Model:
    """Change a parameters-only model's numbers or unit as a new version (same id: everything using
    it takes them): a figure typed in wrong (an MTBF typed as a rate, a life saved in running hours
    that's in flight hours) is put right without unlinking and entering it again. The version it
    replaces is kept in ``spec.versions`` ({version, distribution_id, unit, params, from, to}) and
    ``spec.version`` counts up, so its rows, missions and forecasts say it was edited. Only for a
    distribution saved from parameters alone; its notes and references stay.
    Raises ModelNotFound, or FitError for one fitted to data or bad parameters."""
    model = get_model(db, model_id, owner_id)
    if model is None or model.owner_id != owner_id:
        raise ModelNotFound(model_id)
    spec = dict(model.spec or {})
    if not spec.get("params_only") or model.kind != "distribution" or spec.get("per_demand"):
        raise fitting.FitError("Only a model saved from parameters can have its parameters changed: refit one "
                               "fitted to data.")
    distribution_id = fitting.resolve_distribution_id(distribution)
    extras = {k: v for k, v in ((model.results or {}).get("extras") or {}).items() if k in ("gamma", "p", "f0", "hr")}
    before = model.results
    # A rate entered as failures in a total time keeps them while its figure stands (its unit put right);
    # another figure has nothing behind it.
    seen = (before or {}).get("rate_evidence") if [q.get("value") for q in (before or {}).get("params") or []] == \
        fitting.param_values(distribution_id, params) else None
    result = fitting.result_from_params(distribution_id, params, extras or None, unit, seen)
    now = datetime.now(timezone.utc)
    # Each edit is a new version: the one it replaces is kept (its distribution, unit and numbers, and
    # when it was made), so its history stays and what uses it can say it changed (never silently).
    kept = [v for v in spec.get("versions") or [] if isinstance(v, dict)]
    was = int(spec.get("version") or 1)
    kept.append({"version": was, "distribution_id": model.distribution_id or spec.get("distribution_id"),
                 "unit": (before or {}).get("unit") or spec.get("unit") or "",
                 "params": [{"name": q.get("name"), "value": q.get("value")}
                            for q in (before or {}).get("params") or [] if isinstance(q, dict)],
                 "from": _version(model.updated_at), "to": now.isoformat()})
    spec.update(distribution_id=distribution_id, unit=canonical_unit(unit), options=result.get("options") or None,
                version=was + 1, versions=kept[-MAX_VERSIONS:], edited_at=now.isoformat())
    db.models.update_one({"_id": model_id, "owner_id": owner_id}, {"$set": {
        "results": result, "distribution_id": distribution_id, "spec": spec, "updated_at": now,
        "figures_changed_at": now, "surpyval_version": getattr(surpyval, "__version__", None)}})
    _forget_live(model_id)
    from backend.services import workspace_changes

    workspace_changes.record_refit(db, model_id, owner_id, before, result)
    model.results, model.spec, model.distribution_id, model.updated_at = result, spec, distribution_id, now
    model.figures_changed_at = now
    return model


def create_per_demand(db, uid: str, name: str, demands=None, failures=None, confidence: float = 0.90,
                      batches=None, source_dataset_id: str | None = None) -> Model:
    """Create a per-demand (Binomial) model from a demands/failures count, or
    from several batches (``[{label, demands, failures}]``) pooled with exact
    bounds (#233).

    ``confidence`` sets the level of the exact bounds; with zero failures the
    one-sided bound is the success-run demonstration (default 90%, the app's rule)."""
    result = fitting.result_per_demand(demands, failures, confidence, batches=batches)
    pd_ = result["per_demand"]
    stored = {"demands": int(pd_["demands"]), "failures": int(pd_["failures"]),
              "confidence": float(confidence)}
    if pd_.get("batches"):
        stored["batches"] = [{k: b[k] for k in ("label", "demands", "failures")} for b in pd_["batches"]]
    model = Model(
        id=uuid.uuid4().hex,
        name=name,
        owner_id=uid,
        dataset_id="",
        kind="per_demand",
        distribution_id="binomial",
        spec={"distribution_id": "binomial", "params_only": True, "per_demand": stored,
              **({"source_dataset_id": source_dataset_id} if source_dataset_id else {})},
        results=result,
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.models.insert_one(to_doc(model))
    return model


# Saved-model kinds kept out of the life-model list (and so out of every
# picker built on it): condition-based (joint) models, which are fitted to
# two tables and predict a unit given its readings, not a population's life.
# They have their own list (``backend.services.joint``).
# Correlated lives (a copula over two or more lives of one unit) are listed with
# the non-repairable models on the Models page only (``list_models(...,
# with_correlated=True)``): they are not one life, so no picker of a life model
# (an RBD block, a calculator, a forecast) may offer them.
SEPARATE_KINDS = ("joint", "correlated_lives")


# What a list of models leaves in the database: the serialised live model (the calculator's)
# and the results' curves and plot points, about 50 kB of a 50 kB model. A list of 500 models
# read 25 MB for names, distributions and sizes.
BRIEF_PROJECTION = {
    "serialized": 0,
    **{f"results.{k}": 0 for k in ("functions", "plot", "curves", "path", "survival_new", "risk", "one_sided",
                                    "diagnostics")},
}


def list_models(db, owner_id: str | list[str], hidden=frozenset(), shared=frozenset(),
                kinds: tuple | None = None, brief: bool = False, with_correlated: bool = False) -> list[Model]:
    """The owner's models plus the shared samples, minus hidden samples.
    ``kinds``: only those kinds; by default every kind but the
    :data:`SEPARATE_KINDS`. ``brief``: without the serialised live model and
    the results' curves (:data:`BRIEF_PROJECTION`), which only a model's own
    page needs, for a list of hundreds."""
    query = _list_query(owner_id, shared)
    separate = [k for k in SEPARATE_KINDS if not (with_correlated and k == "correlated_lives")]
    kind_filter = {"kind": {"$in": list(kinds)}} if kinds else {"kind": {"$nin": separate}}
    return [
        from_doc(Model, m)
        for m in db.models.find(
            {"$and": [query, kind_filter]}, BRIEF_PROJECTION if brief else None
        ).sort("created_at", -1)
        if m["_id"] not in hidden
    ]


def get_model(db, model_id: str, owner_id: str | list[str] | None = None) -> Model | None:
    """Fetch a model by id. Shared sample models are visible to every owner.
    Ids are strings; anything else (e.g. from a JSON body) matches nothing."""
    if not isinstance(model_id, str) or not model_id:
        return None
    if model_id.startswith("repairable:"):
        # A saved repairable model as an RBD block (rbd_repairable_blocks): its own collection.
        from backend.services import recurrent as recurrent_service

        return recurrent_service.get_model(db, model_id[len("repairable:"):], owner_id)
    # ``$eq`` keeps the id a value to match, never an operator.
    query = {"_id": {"$eq": str(model_id)}}
    if owner_id is not None:
        query["owner_id"] = {"$in": access.owner_in(owner_id)}
    return from_doc(Model, db.models.find_one(query))


def update_fit(
    db,
    model_id: str,
    owner_id: str,
    distribution_id: str,
    mapping: dict,
    covariates: list | None,
    formula: str | None,
    unit: str | None,
    options: dict | None,
    covariate_units: dict | None = None,
) -> Model:
    """Refit a saved model in place with a new fit spec (same dataset).

    The model keeps its id, so everything that references it — RCM evidence,
    RBD blocks, fleet forecasts — sees the updated fit live, exactly like the
    rest of the evidence-linking behaviour. Raises ``fitting.FitError`` on a
    bad fit (the stored model is untouched in that case). ``covariate_units``
    None keeps the model's own (#265); ``{}`` clears them.
    """
    model = get_model(db, model_id, owner_id)
    if model is None or model.owner_id != owner_id:
        raise ModelNotFound(model_id)
    if (model.spec or {}).get("adjusted"):
        # Its numbers are another model's fit with a hazard ratio: a refit here would drop the ratio.
        raise fitting.FitError("This model is another one adjusted for conditions: refit the original, then "
                               "adjust it again.")
    dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id)
    if dataset is None:
        raise fitting.FitError(
            "The model's dataset no longer exists, so it can't be refit."
        )
    if covariate_units is None:
        covariate_units = (model.spec or {}).get("covariate_units")
    df = datasets_service.load_dataframe(dataset)
    result = fitting.fit(
        distribution_id, df, mapping, covariates, formula, unit, options=options,
        covariate_units=covariate_units,
    )
    resolved_id = result.get("distribution_id", distribution_id)

    before_results = model.results
    model.results = result
    model.kind = result.get("kind", "distribution")
    model.distribution_id = resolved_id
    model.spec = {
        "distribution_id": resolved_id,
        "mapping": {k: v for k, v in mapping.items() if v},
        "covariates": list(covariates or []),
        "formula": formula or None,
        "unit": canonical_unit(unit),
        "options": result.get("options") or None,
        **({"covariate_units": result["covariate_units"]} if result.get("covariate_units") else {}),
    }
    model.updated_at = model.figures_changed_at = datetime.now(timezone.utc)
    fcache = (result.get("functions") or {}).get("model_id")
    model.serialized = fitting.serialize_live(fcache) if (fcache and result.get("kind") != "regression") else None
    db.models.update_one(
        {"_id": model_id, "owner_id": owner_id},
        {"$set": {
            "results": result,
            "kind": model.kind,
            "distribution_id": resolved_id,
            "spec": model.spec,
            "serialized": model.serialized,
            "surpyval_version": getattr(surpyval, "__version__", None),
            "updated_at": model.updated_at,
            "figures_changed_at": model.figures_changed_at,
        }},
    )
    # The cached live model is stale now: this refit's takes its place.
    _forget_live(model_id)
    keep_live(model_id, fcache, updated_at=model.updated_at)
    # Its answer before and after, for "what changed" (#41).
    from backend.services import workspace_changes

    workspace_changes.record_refit(db, model_id, owner_id, before_results, result)
    return model


def figures_changed_at(db, model: Model) -> str | None:
    """When the model's figures last changed (ISO), or None when that isn't known. For a model saved before
    the date was recorded: its last change of parameters (``spec.edited_at``) or the last refit logged."""
    if model.figures_changed_at is not None:
        return model.figures_changed_at.isoformat()
    edited = (model.spec or {}).get("edited_at")
    if edited:
        return str(edited)
    row = db.model_refits.find_one({"model_id": model.id}, {"at": 1}, sort=[("at", -1)])
    if row is None or not isinstance(row.get("at"), datetime):
        return None
    at = row["at"]
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).isoformat()


def rename_model(db, model_id: str, name: str, owner_id: str) -> Model:
    model = get_model(db, model_id, owner_id)
    if model is None or model.owner_id != owner_id:
        # Unknown, not owned, or a shared sample (read-only) -> not renamable.
        raise ModelNotFound(model_id)
    model.name = name
    model.updated_at = datetime.now(timezone.utc)
    db.models.update_one(
        {"_id": model_id, "owner_id": owner_id},
        {"$set": {"name": model.name, "updated_at": model.updated_at}},
    )
    _restamp(model_id, model.updated_at)
    return model


def set_notes(db, model_id: str, notes: str, owner_id: str) -> Model:
    """Set (or, with ``""``, clear) an owned model's notes, kept in its spec
    alongside the ones ``import_model`` stores. Never touches the fit."""
    model = get_model(db, model_id, owner_id)
    if model is None or model.owner_id != owner_id:
        raise ModelNotFound(model_id)
    model.updated_at = datetime.now(timezone.utc)
    update = {"$set": {"updated_at": model.updated_at}}
    if notes:
        update["$set"]["spec.notes"] = notes
        model.spec = {**(model.spec or {}), "notes": notes}
    else:
        update["$unset"] = {"spec.notes": ""}
        model.spec = {k: v for k, v in (model.spec or {}).items() if k != "notes"}
    db.models.update_one({"_id": model_id, "owner_id": owner_id}, update)
    _restamp(model_id, model.updated_at)
    return model


def delete_model(db, model_id: str, owner_id: str) -> None:
    result = db.models.delete_one({"_id": model_id, "owner_id": owner_id})
    if result.deleted_count == 0:
        raise ModelNotFound(model_id)
    _forget_live(model_id)


def public_results(model: Model) -> dict:
    """Results shaped for the client, with the evaluate / confidence paths
    pointed at this saved model (so the calculator re-evaluates and recomputes
    confidence bounds via the persistent id)."""
    results = dict(model.results or {})
    unc = rate_uncertainty_of(model)
    if unc and not results.get("rate_uncertainty"):
        # Saved from an NRC/INL rate record before models kept its gamma: shown from the record.
        from backend.maintenance import library_models

        results["rate_uncertainty"] = unc
        results["ci_note"] = library_models.CI_NOTE
    if results.get("method") == "library" and isinstance(results.get("library"), dict) \
            and "covariates" not in results["library"]:
        # Saved before records had covariates: its pipe length shown as a fixed covariate (read-time only).
        from backend.maintenance import library_models

        cov = library_models.covariates_of(results)
        results["library"] = {**results["library"], "covariates": cov["values"], "covariates_words": cov["words"]}
    if model.kind == "regression" and not results.get("metrics_note"):
        # #265: a model saved before says why it has no median / B10 / MTTF too.
        results["metrics_note"] = fitting.REGRESSION_METRICS_NOTE
    functions = results.get("functions")
    if functions and functions.get("model_id"):
        functions = dict(functions)
        functions["model_id"] = model.id
        functions["evaluate_path"] = f"/api/models/{model.id}/evaluate"
        # A parametric regression model has bands at its covariates (#54);
        # Cox PH has none, and says why.
        if results.get("method") == "bayesian_update":
            # Credible intervals, not confidence bounds: the same paths answer with the posterior's
            # cri / quantile_cri (life_bounds, fitting.confidence_bounds), and the note says what they are
            # at whatever level is asked (the stored ``ci_note`` is the parameters', at 90%).
            functions["bands_note"] = life_bounds.CREDIBLE_CURVE_NOTE
            functions["confidence_path"] = f"/api/models/{model.id}/confidence"
            functions["life_path"] = f"/api/models/{model.id}/life"
        elif model.kind in ("distribution", "discrete", "nonparametric", fitting.more_models.FLEXIBLE_KIND) or \
                regression_bands.result_has_bands(results):
            functions["confidence_path"] = f"/api/models/{model.id}/confidence"
            functions["life_path"] = f"/api/models/{model.id}/life"
        else:
            functions.update(regression_bands.notes(results))
        if model.kind == "regression":  # the residual plots (#61)
            functions["residuals_path"] = f"/api/models/{model.id}/residuals"
        if model.kind == "correlated_lives":  # the joint reliability at one time per life
            for key in ("confidence_path", "life_path", "evaluate_path"):
                functions.pop(key, None)
            functions["joint_path"] = f"/api/models/{model.id}/joint-reliability"
        results["functions"] = functions
    elif functions and is_params_only(model):
        # Made from parameters: the model is its parameters, so the calculator answers from them —
        # exact times at a reliability, curves over any axis — with no bounds: there's no fit behind it.
        functions = dict(functions)
        functions["evaluate_path"] = f"/api/models/{model.id}/evaluate"
        functions["life_path"] = f"/api/models/{model.id}/life"
        if results.get("rate_evidence"):  # failures in a total time: bounded exactly
            functions["confidence_path"] = f"/api/models/{model.id}/confidence"
        elif not results.get("rate_uncertainty"):  # a library rate shows its spread across plants instead
            functions["bands_note"] = PARAMS_ONLY_BOUNDS_NOTE
        results["functions"] = functions
    return results


#: Why a model made from parameters has no confidence bounds, wherever it's asked.
PARAMS_ONLY_BOUNDS_NOTE = ("No confidence bounds: this model was entered from parameters, not fitted to data, "
                           "so there's nothing to base them on.")


def is_params_only(model: Model) -> bool:
    """A model made from parameters alone: no data and no fit, just the distribution's parameters."""
    return bool((model.results or {}).get("params_only") or (model.spec or {}).get("params_only"))


def _params_live(model: Model) -> str | None:
    """A params-only model's live distribution, rebuilt from its parameters: the cache id, or None when it
    isn't one (or its parameters no longer make a model)."""
    if not is_params_only(model):
        return None

    results = model.results or {}
    dist_id = results.get("distribution_id") or model.distribution_id
    entry = fitting.DISTRIBUTIONS.get(dist_id) or fitting.DISCRETE.get(dist_id)
    if entry is None or not results.get("params"):
        return None
    try:
        live = entry["dist"].from_params(fitting.param_values(dist_id, results["params"]),
                                         **fitting.surpyval_extras(results.get("extras")))
        if results.get("rate_evidence"):
            live.rate_evidence = results["rate_evidence"]
    except Exception:  # noqa: BLE001 - parameters that make no model: not found, as before
        left_out("models._params_live")
        return None
    grid = ((results.get("functions") or {}).get("curves") or {}).get("x") or []
    return fitting.store_live(live, np.asarray(grid, dtype=float))


def rate_uncertainty_of(model: Model) -> dict | None:
    """The distribution on a library model's failure rate (NRC/INL give the rate as a gamma across
    plants): as saved, or, for a model saved before models kept it, rebuilt from its record."""
    results = model.results or {}
    if results.get("rate_uncertainty"):
        return results["rate_uncertainty"]
    if results.get("method") != "library":
        return None
    from backend.maintenance import library_models

    return library_models.reattach_rate_uncertainty(results, model.spec)


_RESTORE_LOCKS: dict[str, threading.Lock] = {}
_RESTORE_GUARD = threading.Lock()


def _restore_lock(model_id: str) -> threading.Lock:
    with _RESTORE_GUARD:
        if len(_RESTORE_LOCKS) > 4 * _LIVE_MAX:
            for key in [k for k, lock in _RESTORE_LOCKS.items() if not lock.locked()]:
                del _RESTORE_LOCKS[key]
        return _RESTORE_LOCKS.setdefault(model_id, threading.Lock())


def _live_cache_id(db, model_id: str, owner_id: str | list[str]) -> str:
    """Resolve a saved model to its live fitting-cache id, re-fitting on demand.

    Raises ``ModelNotFound`` if the model is unknown/not owned.
    """
    model = get_model(db, model_id, owner_id)
    if model is None:
        raise ModelNotFound(model_id)

    def cached():
        cache_id = _LIVE.get(model_id)
        if cache_id is None or cache_id not in fitting._MODEL_STORE or _stale(model_id, model):
            return None
        return cache_id

    cache_id = cached()
    if cache_id is not None:
        return cache_id
    # One request at a time brings a model back: the calculator's first
    # requests arrive together, and each would otherwise fit it again.
    with _restore_lock(model_id):
        cache_id = cached()
        if cache_id is None:
            # Prefer rehydrating the persisted fit; only re-fit from the dataset if
            # there's no serialised model (older docs / per-demand) or it won't load.
            if model.serialized:
                try:
                    cache_id = fitting.restore_live(model.serialized)
                except Exception:  # noqa: BLE001 - fall back to a fresh fit
                    left_out("models._live_cache_id")
                    cache_id = None
            if cache_id is None:
                cache_id = _params_live(model)  # no data to refit: the model is its parameters
            if cache_id is None:
                cache_id = _with_adjustment(model, _refit(model))
            if model.kind == "two_clock":
                # The second clock's unit is the saved model's ("starts" for one saved before it had one),
                # however the live fit came back (its to_dict, or a refit that guesses from the column).
                from backend import two_clocks

                live = (fitting._MODEL_STORE.get(cache_id) or {}).get("model")
                if live is not None:
                    live.second_unit = two_clocks.unit_of(None, model.results)
            # The unit is the model's own (SurPyval's ``model.unit``); one saved before it went into
            # SurPyval, or rebuilt from its parameters, takes the saved unit. In memory only.
            fitting.stamp_unit((fitting._MODEL_STORE.get(cache_id) or {}).get("model"),
                               (model.results or {}).get("unit") or _spec(model).get("unit"))
            _LIVE[model_id] = cache_id
            _LIVE_AT[model_id] = _version(model.updated_at)
            while len(_LIVE) > _LIVE_MAX:
                _LIVE_AT.pop(_LIVE.popitem(last=False)[0], None)
    return cache_id


def live_model(db, model: Model, owner_id) -> object:
    """A saved model's live SurPyval model (rehydrated from its saved fit, else refitted).
    Raises ``ModelNotFound``."""
    entry = fitting._MODEL_STORE.get(_live_cache_id(db, model.id, owner_id))
    live = (entry or {}).get("model")
    if live is None:
        raise ModelNotFound(model.id)
    return live


def two_clock_live(db, model: Model, owner_id) -> object:
    """A saved model on two clocks as SurPyval's ``EquivalenceModel`` (from its saved
    ``to_dict``, else refitted), carrying the second clock's unit the saved results give
    ("starts" for a model saved before it had one). Raises ``ModelNotFound``."""
    from backend import two_clocks

    entry = fitting._MODEL_STORE.get(_live_cache_id(db, model.id, owner_id))
    live = (entry or {}).get("model")
    if not two_clocks.is_model(live):
        raise ModelNotFound(model.id)
    live.second_unit = two_clocks.unit_of(None, model.results)
    return live


def evaluate(db, model_id: str, values: dict, owner_id: str, x_min=None, x_max=None, at=None) -> dict:
    """Evaluate the model's functions at covariate ``values``, re-fitting if the
    live model isn't cached. ``x_min``/``x_max`` recompute over a custom grid;
    ``at`` evaluates at exactly those times instead."""
    return fitting.evaluate(
        _live_cache_id(db, model_id, owner_id), values, x_min=x_min, x_max=x_max, at=at
    )


EVAL_FUNCTIONS = ("sf", "ff", "hf", "Hf", "df")


def _covariate_row(fields: list, values: dict | None) -> tuple[dict, list[dict]]:
    """The covariate row a regression model is evaluated at, and a
    description of it: each field's value and whether it was ``given`` or is
    the fit's ``default`` (the training-data mean for a numeric covariate, the
    most common level for a categorical one — as the calculator uses)."""
    values = dict(values or {})
    known = [f["name"] for f in fields]
    unknown = sorted(set(values) - set(known))
    if unknown:
        raise fitting.FitError(
            f"Unknown covariate(s): {', '.join(unknown)}. This model's covariates are: "
            f"{', '.join(known) or 'none'}."
        )
    row, used = {}, []
    for f in fields:
        given = f["name"] in values and values[f["name"]] not in (None, "")
        value = values[f["name"]] if given else f.get("default")
        if f.get("type") == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise fitting.FitError(f"Covariate '{f['name']}' must be a number.") from None
        else:
            value = str(value)
            if given and f.get("options") and value not in f["options"]:
                raise fitting.FitError(
                    f"Covariate '{f['name']}' must be one of: {', '.join(map(str, f['options']))}.")
        row[f["name"]] = [value]
        used.append({"name": f["name"], "value": value, "source": "given" if given else "default"})
    return row, used


def evaluate_at(db, model: Model, times, owner_id, covariates: dict | None = None) -> dict:
    """Evaluate a saved non-repairable model's reliability functions at ``times``.

    Parametric models are evaluated from the distribution itself — plain and
    discrete ones rebuilt from their stored parameters, regression
    (proportional-hazards etc.) models from the live fit at a covariate row —
    so values are exact at any time, however far past the stored plot grid.
    Models with no closed form to rebuild (non-parametric estimators,
    mixtures) fall back to linear interpolation on the stored function grid,
    which holds the end value past the grid.

    Returns ``{"method": "exact" | "interpolated", "values": {fn: [...]},
    "x_max"}`` (``x_max`` is the grid end, interpolated only) plus, for
    regression models, ``"covariates": [{name, value, source}]``. Non-finite
    values are None. Raises ``fitting.FitError`` for bad covariates.
    """
    import pandas as pd

    t = np.asarray([float(v) for v in times], dtype=float)
    results = model.results or {}
    dist_id = results.get("distribution_id") or model.distribution_id
    live, Z, used = None, None, None
    if model.kind == "regression":
        entry = get_live_model(db, model.id, owner_id)
        if entry is None:
            raise ModelNotFound(model.id)
        live = entry["model"]
        row, used = _covariate_row(entry.get("fields") or [], covariates)
        Z = pd.DataFrame(row) if row else None
    elif model.kind == fitting.more_models.FLEXIBLE_KIND:
        # Royston-Parmar (#179): no from_params, so the live (rehydrated) fit.
        entry = get_live_model(db, model.id, owner_id)
        if entry is None:
            raise ModelNotFound(model.id)
        live = entry["model"]
    elif model.kind in ("distribution", "discrete") and results.get("params") and (
        dist_id in fitting.DISTRIBUTIONS or dist_id in fitting.DISCRETE
    ):
        entry = fitting.DISTRIBUTIONS.get(dist_id) or fitting.DISCRETE[dist_id]
        live = entry["dist"].from_params(fitting.param_values(dist_id, results["params"]),
                                         **fitting.surpyval_extras(results.get("extras")))

    out: dict = {"values": {}}
    if live is not None:
        out["method"] = "exact"
        for fn in EVAL_FUNCTIONS:
            try:
                with np.errstate(all="ignore"):
                    f = getattr(live, fn)
                    y = np.asarray(f(t) if Z is None else f(t, Z), dtype=float).ravel()
            except Exception:  # noqa: BLE001 - a function the model lacks is just absent
                left_out("models.evaluate_at")
                y = np.full(t.shape, np.nan)
            out["values"][fn] = [float(v) if np.isfinite(v) else None for v in y]
        if used is not None:
            out["covariates"] = used
        return out

    curves = (public_results(model).get("functions") or {}).get("curves") or {}
    if not curves.get("x"):
        raise fitting.FitError("This model has no reliability functions to evaluate.")
    x = np.asarray(curves["x"], dtype=float)
    out["method"] = "interpolated"
    out["x_max"] = float(np.nanmax(x))
    for fn in EVAL_FUNCTIONS:
        ys = curves.get(fn)
        if ys is None:
            out["values"][fn] = [None] * t.size
            continue
        yv = np.array([np.nan if v is None else v for v in ys], dtype=float)
        y = np.interp(t, x, yv)
        out["values"][fn] = [float(v) if np.isfinite(v) else None for v in y]
    return out


def confidence(db, model_id: str, params: dict, owner_id: str, x_min=None, x_max=None, at=None) -> dict:
    """Confidence bounds of a saved model's function (configurable level /
    bound), re-fitting on demand if the live model isn't cached."""
    model = get_model(db, model_id, owner_id)
    if model is not None and is_params_only(model) and not (model.results or {}).get("rate_evidence"):
        raise fitting.FitError(PARAMS_ONLY_BOUNDS_NOTE)
    return fitting.confidence_bounds(
        _live_cache_id(db, model_id, owner_id),
        on=params.get("on", "sf"),
        alpha_ci=float(params.get("alpha_ci", 0.10)),  # 90% two-sided by default
        bound=params.get("bound", "two-sided"),
        x_min=x_min,
        x_max=x_max,
        values=params.get("values"),
        at=at,
    )


def life(db, model_id: str, body: dict, owner_id) -> dict:
    """B-lives and MTTF with one-sided lower bounds, or the time at given
    reliabilities (#288), of a saved model — see
    :func:`backend.life_bounds.answer`. Re-fits on demand like
    :func:`confidence`; a fit with no finite maximum gets values only."""
    model = get_model(db, model_id, owner_id)
    if model is None:
        raise ModelNotFound(model_id)
    entry = fitting._MODEL_STORE.get(_live_cache_id(db, model_id, owner_id)) or {}
    no_max = bool((model.results or {}).get("no_finite_maximum"))
    if regression_bands.is_regression(entry):  # at the body's covariates (#54)
        return regression_bands.life_answer(entry.get("model"), entry["fields"], body, no_finite_maximum=no_max)
    out = life_bounds.answer(entry.get("model"), body, no_finite_maximum=no_max)
    if is_params_only(model) and out.get("bounds_note") and not (model.results or {}).get("rate_evidence"):
        out["bounds_note"] = PARAMS_ONLY_BOUNDS_NOTE
    return out


def compare(db, model: Model) -> dict:
    """Best fit's comparison of every plain distribution on a saved model's
    own data and fit options (#293): ``{"criterion", "candidates", "failed"?}``
    ranked best first, as a Best fit's ``selection``. Raises ``ModelNotFound``
    when the dataset is gone, ``fitting.FitError`` when nothing fits."""
    dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id) \
        if model.dataset_id else None
    if dataset is None:
        raise ModelNotFound(model.id)
    spec = _spec(model)
    # Only the options Best fit applies to every candidate, and how the fit read
    # the censor column (the flip, or a status column's words: "F"/"S" mapped to
    # 0/1). Without the mapping a status column isn't numbers and nothing fits.
    # The fit method too: an MPS fit is ranked among MPS fits, never against
    # maximum-likelihood ones (their AICs aren't comparable). A probability-plot
    # fit's own plotting choices apply to one distribution, so they stay out.
    options = {k: v for k, v in (spec.get("options") or {}).items()
               if k in ("offset", "zi", "lfp", "how", fitting.CENSOR_INVERT_KEY, fitting.CENSOR_MAP_KEY)}
    result = fitting.fit(fitting.BEST_ID, datasets_service.load_dataframe(dataset),
                         spec.get("mapping", {}), unit=spec.get("unit"), options=options)
    selection = result.get("selection") or {}
    return {k: selection[k] for k in ("criterion", "candidates", "failed", "left_out") if k in selection}


def get_live_model(db, model_id: str, owner_id: str | list[str]) -> dict | None:
    """Return the live (re-fitted) model entry for a saved model id.

    The entry is the one cached by :mod:`backend.fitting`:
    ``{"model", "grid", "fields"}`` — used by the RBD analysis to evaluate a
    proportional-hazards node's reliability at chosen covariate values. Scoped
    to ``owner_id`` so a user can't embed another user's model id in their RBD
    graph and read it. Returns ``None`` if the model id is unknown/not owned,
    and raises ``fitting.FitError`` if the model has no covariate functions.
    """
    if isinstance(model_id, str) and model_id.startswith("repairable:"):
        # A block on a saved repairable model (rbd_repairable_blocks): its live fit and saved results.
        from backend.services import recurrent as recurrent_service

        ref = model_id[len("repairable:"):]
        doc = recurrent_service.get_model(db, ref, owner_id)
        if doc is None:
            return None
        try:
            live = recurrent_service.get_live_model(db, ref, owner_id)
        except Exception:  # noqa: BLE001 - a fit that can't be rebuilt reads as not found
            left_out("models.get_live_model")
            return None
        return {"model": live, "name": doc.name, "results": doc.results or {}, "spec": doc.spec or {}}
    if isinstance(model_id, str) and model_id.startswith("rbd:"):
        # A sub-system block on a repairable diagram (rbd_repairable_expand): the saved diagram's
        # graph, in the same owner scope as every other block's model.
        from backend.services import rbds as rbds_service

        doc = rbds_service.get_rbd(db, model_id[len("rbd:"):], owner_id)
        return {"graph": doc.graph or {}, "name": doc.name} if doc is not None else None
    model = get_model(db, model_id, owner_id)
    if model is None:
        return None
    if model.kind == "joint":
        # A condition-based (joint) model: SurPyval's JointModel, rehydrated
        # from its saved to_dict, with its running units' inputs.
        from backend.services import joint as joint_service

        return joint_service.live_entry(model)
    unc = rate_uncertainty_of(model)
    if unc and (model.results or {}).get("params_only"):
        # A library model (made from a record's rate, no data to refit): the exponential at its rate,
        # with the distribution on that rate, which the RBD band draws from (rbd_uncertainty).
        params = (model.results or {}).get("params") or []
        rate = next((float(p["value"]) for p in params if p.get("name") == "failure_rate"), None)
        if rate and rate > 0:
            return {"model": surpyval.Exponential.from_params([rate]), "rate_uncertainty": unc}
    return fitting._MODEL_STORE.get(_live_cache_id(db, model_id, owner_id))


def live_entry_with_data(db, model_id: str, owner_id: str | list[str]) -> dict | None:
    """:func:`get_live_model`, but with the fit's data on it, for what needs the data as well as the
    parameters (the likelihood contour, the goodness-of-fit test). A saved fit rehydrated from its
    ``to_dict`` (another worker, a restart: so any model fitted through the API and opened in the app
    elsewhere) has no data; it's refitted from its dataset here, same spec, so same parameters, and kept
    as the live model. ``None``, or the entry without data, when there's no dataset to refit from."""
    entry = get_live_model(db, model_id, owner_id)
    live = (entry or {}).get("model")
    if live is None or getattr(live, "data", None) is not None:
        return entry
    model = get_model(db, model_id, owner_id)
    if model is None or not model.dataset_id or _spec(model).get("method") == "bayesian_update":
        return entry
    try:
        cache_id = _with_adjustment(model, _refit(model))
    except (ModelNotFound, fitting.FitError):
        return entry
    refit = fitting._MODEL_STORE.get(cache_id)
    if not refit or getattr(refit.get("model"), "data", None) is None:
        return entry
    keep_live(model_id, cache_id, replace=True, updated_at=model.updated_at)
    return refit


def metrics_at_covariate_means(db, model: Model, owner_id) -> dict | None:
    """A regression model's median / B10 / MTTF at its covariate means (#265):
    as stored with the fit, or — for a model saved before — from the live
    model. None for another kind, a Cox model, or when it can't be had."""
    if model.kind != "regression":
        return None
    stored = (model.results or {}).get("at_covariate_means")
    if stored:
        return stored
    if (model.results or {}).get("no_finite_maximum"):
        return None
    try:
        entry = get_live_model(db, model.id, owner_id)
    except Exception:  # noqa: BLE001 - dataset gone / no longer fits: none
        left_out("models.metrics_at_covariate_means")
        return None
    if not entry or entry.get("model") is None:
        return None
    return fitting.regression_metrics_at_defaults(entry["model"], entry.get("fields") or [])


def _refit(model: Model) -> str:
    """Re-fit the model and return the ephemeral fitting cache id of the live
    model."""
    from backend.db import get_db  # local import to avoid a cycle

    if _spec(model).get("method") == "bayesian_update":
        # A Bayesian update is rebuilt from its recipe (the data and the prior), not refitted by MLE.
        from backend.services import bayes_life

        return bayes_life.live_cache_id(_spec(model))
    dataset = datasets_service.get_dataset(
        get_db(), model.dataset_id, owner_id=model.owner_id
    )
    if dataset is None:
        raise ModelNotFound(model.id)
    functions = _refit_result(model, dataset).get("functions") or {}
    cache_id = functions.get("model_id")
    if cache_id is None:
        raise fitting.FitError("This model has no covariate functions to evaluate.")
    return cache_id


def _with_adjustment(model: Model, cache_id: str) -> str:
    """A refit of a model adjusted for conditions (model_adjust.py) is its original's fit: the
    saved hazard ratio is set on it again (SurPyval's ``hr``) and its life scaled again
    (``rescale_time``), so the live model is the saved one."""
    results = model.results or {}
    hr = (results.get("extras") or {}).get("hr")
    scale = (results.get("adjusted") or {}).get("total_life_scale")
    entry = fitting._MODEL_STORE.get(cache_id) or {}
    live, grid = entry.get("model"), entry.get("grid")
    if live is None:
        return cache_id
    from backend.services import model_adjust

    adjusted = live
    if hr is not None and getattr(live, "hr", 1) != float(hr):
        adjusted = model_adjust.with_hr(adjusted, float(hr))
    if scale is not None and float(scale) != 1.0:
        adjusted = model_adjust.with_scale(adjusted, float(scale))
        grid = None if grid is None else np.asarray(grid, dtype=float) * float(scale)
    return cache_id if adjusted is live else fitting.store_live(adjusted, grid)


def _refit_result(model: Model, dataset) -> dict:
    """The full fit payload of the model's spec re-fitted to ``dataset``."""
    df = datasets_service.load_dataframe(dataset)
    spec = _spec(model)
    result = fitting.fit(
        spec.get("distribution_id", model.distribution_id),
        df,
        spec.get("mapping", {}),
        spec.get("covariates", []),
        spec.get("formula"),
        spec.get("unit"),
        options=spec.get("options"),
        covariate_units=spec.get("covariate_units"),
    )
    return result


def keep_live(model_id: str, cache_id: str | None, replace: bool = False, updated_at=None) -> None:
    """Keep a refit's live model as the saved model's (for the calculator),
    unless it already has one and ``replace`` is false. ``updated_at`` is the
    saved version it was fitted for, when known (see :func:`_stale`)."""
    if not cache_id or (model_id in _LIVE and not replace):
        return
    _LIVE[model_id] = cache_id
    _LIVE.move_to_end(model_id)
    if updated_at is not None:
        _LIVE_AT[model_id] = _version(updated_at)
    else:
        _LIVE_AT.pop(model_id, None)
    while len(_LIVE) > _LIVE_MAX:
        _LIVE_AT.pop(_LIVE.popitem(last=False)[0], None)


def _restamp(model_id: str, updated_at) -> None:
    """A change that leaves the fit as it was (a name, notes): the live model
    kept here still stands for the new version."""
    if model_id in _LIVE_AT:
        _LIVE_AT[model_id] = _version(updated_at)


def ensure_validation(db, model: Model) -> dict | None:
    """A regression model's "how good is this model?" scores (#176).

    Models fitted since #176 carry them in their results. For one saved
    before, they are computed now by re-fitting the model to its dataset,
    and cached on the model. If the dataset is gone, the result says the
    scores are not available (not cached: nothing to compute them from).
    ``None`` for any other kind of model.
    """
    from backend.model_validation import unavailable

    if model.kind != "regression":
        return None
    cached = (model.results or {}).get("validation")
    if cached:
        return cached
    dataset = (datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id)
               if model.dataset_id else None)
    if dataset is None:
        return unavailable("Not available: the data this model was fitted to is no longer in Reliafy.")
    try:
        result = _refit_result(model, dataset)
    except fitting.FitError:
        validation = unavailable("Not available: the model couldn't be re-fitted to its data.")
    else:
        validation = result.get("validation") or unavailable(
            "These scores couldn't be computed for this model.")
        # The refit is the live model too: keep it for the calculator.
        cache_id = (result.get("functions") or {}).get("model_id")
        if cache_id and model.id not in _LIVE:
            _LIVE[model.id] = cache_id
            while len(_LIVE) > _LIVE_MAX:
                _LIVE.popitem(last=False)
    # Only where no refit has stored scores since (update_fit replaces the
    # whole results, its own scores included).
    db.models.update_one(
        {"_id": model.id, "results.validation": {"$exists": False}},
        {"$set": {"results.validation": validation}},
    )
    model.results = {**(model.results or {}), "validation": validation}
    return validation
