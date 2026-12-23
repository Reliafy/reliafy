"""Adjust a life model for conditions: a known hazard ratio (SurPyval's ``hr``), or a known
factor on its life (SurPyval's ``rescale_time``).

A model with hazard ratio ``hr`` has ``hr`` times the hazard of the model it
came from at every age, so its reliability is the original's raised to ``hr``:
``R(t) = R0(t) ** hr``. It keeps the original's shape. A part run hotter than
the fleet it was fitted on, a harsher site, a handbook's environment factor:
"1.5 times the hazard" is ``hr = 1.5``.

The result is a new saved model, "<name> (×1.5 hazard)", that records the
model it came from and the ratio (``spec.adjusted``); the original is left as
it is. Everything that takes a model (RBD blocks, positions, forecasts,
Optimise, missions) rebuilds it with ``hr`` through ``fitting.surpyval_extras``.

The numbers are SurPyval's own. A fitted original keeps its fit: the adjusted
model is the same fit with ``hr`` set (SurPyval's ``to_dict`` / ``from_dict``),
so its Wald bounds hold ``hr`` fixed as a known constant, the mean life's too
(SurPyval 0.30 on; it refused that bound before). Should SurPyval refuse it,
that is said in words (``life_bounds.HR_MEAN_NOTE``), never worked out here.

A life scale ("lasts 8 times as long", an assumed acceleration factor) stretches
time instead: ``R(t) = R0(t / k)``. Every life, its bounds and an offset are ``k``
times the original's, and the shape stays. It is SurPyval's ``rescale_time(1 / k)``,
exact for every distribution but the Beta (whose support is 0 to 1). The result is
an ordinary model with its own parameters (``alpha * k``), so whatever takes a model
needs nothing more. It isn't the same as the hazard ratio that moves the lives by
``k`` (``k ** -beta`` for a Weibull): that ratio leans on the fitted beta, so holding it
fixed gives bounds that are too low for one set of data and too high for another (a B10
of 388 days bounded at 304, where 8 times the original's bound is 337). Models saved before Dec 2026 as a life scale keep the ratio they were
saved with (``extras.hr``, and no ``total_life_scale`` on the record).
"""

from __future__ import annotations

import copy
import math
import uuid
from typing import Optional

import numpy as np
import surpyval

from backend import fitting, life_bounds, param_intervals
from backend.db import to_doc
from backend.schema import Model
from backend.services import models as models_service

#: The hazard ratios taken: a positive number, not absurdly far from 1.
HR_MIN, HR_MAX = 0.001, 1000.0
#: What the adjustment assumes, said wherever it's shown.
SAME_SHAPE = ("It assumes the conditions multiply the hazard by the same factor at every age, so the shape "
              "stays the same: only how soon failures come changes.")
#: The life scales taken, and what one assumes.
SCALE_MIN, SCALE_MAX = 0.001, 1000.0
SAME_LIFE_FACTOR = ("It assumes the conditions stretch every life by the same factor, so the shape stays the "
                    "same. The factor is taken as known: nothing here tests it.")


class AdjustError(ValueError):
    """The model can't be adjusted, or the ratio isn't one: the message says what to do."""


def _dist_id(model: Model) -> str:
    return (model.results or {}).get("distribution_id") or model.distribution_id or ""


def why_not(model: Model) -> Optional[str]:
    """Why ``model`` can't be adjusted, in words, or None when it can: a single parametric
    distribution (fitted to data or made from parameters)."""
    results = model.results or {}
    spec = model.spec or {}
    if model.kind != "distribution" or _dist_id(model) not in fitting.DISTRIBUTIONS:
        return ("Adjust for conditions works on a single-distribution life model (Weibull, exponential, "
                "lognormal and the like), not on this kind of model.")
    if spec.get("method") == "bayesian_update" or results.get("method") == "bayesian_update":
        return "A Bayesian update can't be adjusted yet: adjust its prior model, then update that."
    if spec.get("per_demand") or not results.get("params"):
        return "This model has no distribution parameters to adjust."
    if results.get("no_finite_maximum"):
        return "This fit has no finite maximum, so its numbers aren't estimates to adjust. Refit it first."
    return None


def check_hr(value) -> float:
    """``value`` as a hazard ratio, or AdjustError in words."""
    try:
        hr = float(value)
    except (TypeError, ValueError):
        raise AdjustError("The hazard ratio must be a number above 0, e.g. 1.5 for harsher conditions.") from None
    if not math.isfinite(hr) or hr <= 0:
        raise AdjustError("The hazard ratio must be a number above 0, e.g. 1.5 for harsher conditions.")
    if not HR_MIN <= hr <= HR_MAX:
        raise AdjustError(f"Give a hazard ratio between {HR_MIN:g} and {HR_MAX:g}.")
    return hr


def _param(results: dict, name: str) -> Optional[float]:
    p = next((p for p in results.get("params") or [] if p.get("name") == name), None)
    try:
        return float(p["value"]) if p else None
    except (TypeError, ValueError):
        return None


def life_scale_note(model: Model) -> Optional[str]:
    """Why ``model``'s life can't be scaled (so only a hazard ratio is taken), or None when it can."""
    if _dist_id(model) == "beta":
        return ("A Beta model's lives run from 0 to 1, so they can't be made longer or shorter: give the hazard "
                "ratio itself.")
    return None


def check_scale(model: Model, value) -> float:
    """``value`` as a life scale for ``model``, or AdjustError in words."""
    note = life_scale_note(model)
    if note:
        raise AdjustError(note)
    try:
        k = float(value)
    except (TypeError, ValueError):
        raise AdjustError("The life scale must be a number above 0, e.g. 0.67 for lasting about 2/3 as long.") from None
    if not math.isfinite(k) or k <= 0:
        raise AdjustError("The life scale must be a number above 0, e.g. 0.67 for lasting about 2/3 as long.")
    if not SCALE_MIN <= k <= SCALE_MAX:
        raise AdjustError(f"Give a life scale between {SCALE_MIN:g} and {SCALE_MAX:g}.")
    return k


def hr_of_scale(model: Model, k: float) -> Optional[float]:
    """The hazard ratio with the same lives as a life scale of ``k``, where there is one: a Weibull
    (``k ** -beta``) or an exponential (``1 / k``), with no offset, LFP or zero inflation. Said beside
    the answer; the model isn't made from it."""
    results = model.results or {}
    extras = results.get("extras") or {}
    if any(extras.get(name) is not None for name in ("gamma", "p", "f0")):
        return None
    if _dist_id(model) == "exponential":
        return 1.0 / k
    beta = _param(results, "beta") if _dist_id(model) == "weibull" else None
    return k ** (-beta) if beta else None


def _hr_of(model: Model) -> float:
    try:
        return float(((model.results or {}).get("extras") or {}).get("hr") or 1.0)
    except (TypeError, ValueError):
        return 1.0


def _scale_of(model: Model) -> float:
    """How many times its original's life an adjusted model already lasts (1 when it isn't scaled)."""
    try:
        return float(((model.results or {}).get("adjusted") or {}).get("total_life_scale") or 1.0)
    except (TypeError, ValueError):
        return 1.0


def _live_of(db, model: Model, owners):
    """The parent's live SurPyval model (its fit, or built from its parameters)."""
    if models_service.is_params_only(model):
        results = model.results or {}
        entry = fitting.DISTRIBUTIONS[_dist_id(model)]
        live = entry["dist"].from_params(fitting.param_values(_dist_id(model), results["params"]),
                                         **fitting.surpyval_extras(results.get("extras")))
        if results.get("rate_evidence"):
            live.rate_evidence = results["rate_evidence"]
        return live
    entry = models_service.get_live_model(db, model.id, owners)
    if not entry or entry.get("model") is None:
        raise AdjustError("This model's fit couldn't be brought back (its data may be gone), so it can't be adjusted.")
    return entry["model"]


def with_hr(live, hr: float):
    """``live`` with hazard ratio ``hr``: for a fit, the same fit (data, covariance) with ``hr``
    set, by SurPyval's own save and load (``to_dict`` / ``from_dict``), so its bounds hold ``hr``
    fixed; for a model from parameters, ``with_params(..., hr=)``."""
    if getattr(live, "method", None) == "given parameters" or getattr(live, "data", None) is None:
        return live.with_params(live.params, hr=hr)
    saved = live.to_dict()
    saved["hr"] = hr
    return surpyval.from_dict(saved)


def with_scale(live, k: float):
    """``live`` lasting ``k`` times as long: SurPyval's own rescaling, with its data, covariance and
    any hazard ratio carried over, so its bounds are ``k`` times the original's."""
    return live.rescale_time(1.0 / float(k))


def _b10_and_mean(life: Optional[dict]) -> dict:
    """{b10, b10_lower, mean, mean_lower, mean_note} from a life summary."""
    life = life or {}
    b10 = next((b for b in life.get("b_lives") or [] if b.get("label") == "B10"), {}) or {}
    mttf = life.get("mttf") or {}
    return {"b10": b10.get("value"), "b10_lower": b10.get("lower"),
            "mean": mttf.get("value"), "mean_lower": mttf.get("lower"),
            **({"mean_note": mttf["note"]} if mttf.get("note") else {}),
            "bounds_note": life.get("bounds_note")}


def words(hr: float) -> str:
    """The ratio in words: "1.5 times the hazard (harsher)"."""
    if abs(hr - 1.0) < 1e-12:
        return "the same hazard (no change)"
    how = "harsher" if hr > 1 else "milder"
    return f"{hr:.4g} times the hazard at every age ({how} conditions)"


def scale_words(k: float) -> str:
    """The life scale in words: "lasts 8 times as long (milder conditions)"."""
    if abs(k - 1.0) < 1e-12:
        return "lasts as long (no change)"
    return f"lasts {k:.4g} times as long ({'milder' if k > 1 else 'harsher'} conditions)"


def default_name(parent_name: str, hr: Optional[float], scale: Optional[float] = None) -> str:
    return f"{parent_name} ({f'life ×{scale:.4g}' if scale is not None else f'×{hr:.4g} hazard'})"[:200]


#: The longest reason kept: the temperatures' own words, then a source of up to 200 characters.
REASON_MOST = 300


def clean_reason(reason) -> Optional[str]:
    """Where the factor comes from, in the user's words, or None."""
    return " ".join(str(reason or "").split())[:REASON_MOST] or None


def _resolve(model: Model, hazard_ratio=None, life_scale=None) -> tuple[Optional[float], Optional[float]]:
    """(hazard ratio, None) or (None, life scale), whichever was asked for, checked."""
    if (hazard_ratio is None) == (life_scale is None):
        raise AdjustError("Give a hazard ratio (e.g. 1.5 for 1.5 times the hazard), or a life scale (e.g. 0.67 for "
                          "lasting about 2/3 as long), not both.")
    if hazard_ratio is not None:
        return check_hr(hazard_ratio), None
    return None, check_scale(model, life_scale)


def _adjusted_live(model: Model, live, hr: Optional[float], scale: Optional[float]):
    if scale is None:
        return with_hr(live, _hr_of(model) * hr)
    try:
        child = with_scale(live, scale)
    except ValueError as exc:
        raise AdjustError(f"This model's life can't be scaled: {exc}") from None
    seen = getattr(live, "rate_evidence", None)
    if seen:  # the same failures, in as many times the total time
        child.rate_evidence = {**seen, "T": seen["T"] * scale}
    return child


def _adjustment(model: Model, hr: Optional[float], scale: Optional[float]) -> dict:
    """What's said about an adjustment, the same in a preview and on the saved model."""
    if scale is None:
        return {"hazard_ratio": hr, "total_hazard_ratio": _hr_of(model) * hr, "words": words(hr),
                "assumes": SAME_SHAPE}
    same = hr_of_scale(model, scale)
    return {"hazard_ratio": same, "total_hazard_ratio": _hr_of(model), "life_scale": scale,
            "total_life_scale": _scale_of(model) * scale, "words": scale_words(scale), "assumes": SAME_LIFE_FACTOR}


def preview(db, model: Model, owners, hazard_ratio=None, life_scale=None) -> dict:
    """What adjusting ``model`` does, saving nothing: the ratio, B10 and mean life before and
    after (with their 90% one-sided lower bounds where SurPyval gives them) and the words."""
    reason = why_not(model)
    if reason:
        raise AdjustError(reason)
    hr, scale = _resolve(model, hazard_ratio, life_scale)
    live = _live_of(db, model, owners)
    after = _adjusted_live(model, live, hr, scale)
    no_max = bool((model.results or {}).get("no_finite_maximum"))
    unit = (model.results or {}).get("unit") or (model.spec or {}).get("unit") or ""
    return {
        "model_id": model.id, "name": model.name,
        **_adjustment(model, hr, scale),
        "unit": unit,
        "life_scale_note": life_scale_note(model),
        "before": _b10_and_mean(life_bounds.life_for(live, no_max)),
        "after": _b10_and_mean(life_bounds.life_for(after, no_max)),
        "default_name": default_name(model.name, hr, scale),
        "bound": "90% one-sided lower bounds on the B10 and the mean life",
    }


def _scale_results(results: dict, dist_id: str, child, k: float) -> None:
    """The parts of a fit's result that are times, or made of them, for its life scaled by ``k``: the
    parameters with their errors and intervals (SurPyval's, on the scaled model), the ages the data
    covers (the note on reading past them) and a parameter held at a value."""
    dist = fitting.DISTRIBUTIONS[dist_id]["dist"]
    names = [p.get("name") for p in results.get("params") or []]
    results["params"] = param_intervals.without_end_intervals(
        dist_id, fitting._params_with_uncertainty(child, names, param_intervals.bounds_of(dist)))
    if results.get("data_range"):
        results["data_range"] = {key: None if v is None else v * k for key, v in results["data_range"].items()}
    held = (results.get("options") or {}).get("fixed")
    if held:
        now = {p["name"]: p["value"] for p in results["params"]}
        results["options"]["fixed"] = {n: now.get(n, v * k if n == "gamma" else v) for n, v in held.items()}


def adjust(db, model: Model, owners, owner_id: str, hazard_ratio=None, life_scale=None,
           name: Optional[str] = None, reason: Optional[str] = None) -> Model:
    """Save ``model`` adjusted by a hazard ratio or a life scale as a new model of ``owner_id``'s; the
    parent is unchanged. ``reason``: where the factor comes from, kept with it. Raises AdjustError in words."""
    refused = why_not(model)
    if refused:
        raise AdjustError(refused)
    hr, scale = _resolve(model, hazard_ratio, life_scale)
    live = _live_of(db, model, owners)
    child = _adjusted_live(model, live, hr, scale)
    why = clean_reason(reason)
    parent_results = model.results or {}
    no_max = bool(parent_results.get("no_finite_maximum"))
    grid = np.asarray(((parent_results.get("functions") or {}).get("curves") or {}).get("x") or [], dtype=float)
    if grid.size < 2:
        grid = np.asarray(fitting._function_curves(child)["x"], dtype=float)
    elif scale is not None:
        grid = grid * scale
    said = _adjustment(model, hr, scale)
    record = {"from_model_id": model.id, "from_name": model.name, **said, **({"reason": why} if why else {})}
    if scale is None and _scale_of(model) != 1.0:
        record["total_life_scale"] = _scale_of(model)
    extras = dict(parent_results.get("extras") or {})
    if scale is None:
        extras["hr"] = said["total_hazard_ratio"]
    elif extras.get("gamma") is not None:
        extras["gamma"] = float(extras["gamma"]) * scale
    params_only = models_service.is_params_only(model)
    if params_only:
        params = [{**p, "value": float(v)} for p, v in zip(parent_results["params"], child.params)]
        results = fitting.result_from_params(_dist_id(model), params, extras,
                                             parent_results.get("unit") or (model.spec or {}).get("unit"),
                                             getattr(child, "rate_evidence", None))
        serialized = None
    else:
        results = copy.deepcopy(parent_results)
        if scale is not None:
            _scale_results(results, _dist_id(model), child, scale)
        cache_id = fitting.store_live(child, grid)
        results["functions"] = {"meta": fitting.FUNCTIONS, "curves": fitting._eval_functions(child, grid),
                                "model_id": cache_id}
        results["extras"] = extras
        # An offset is a time; the shares, and the intervals they were fitted with, are as they were.
        kept = {p.get("name"): p for p in parent_results.get("extra_params") or []} if scale is not None else {}
        results["extra_params"] = [{**kept.get(fitting._EXTRA_LABELS[k], {}), "name": fitting._EXTRA_LABELS[k], "value": v}
                                   for k, v in extras.items() if k in fitting._EXTRA_LABELS]
        # The probability plot and goodness of fit are the original fit's to its data: the
        # adjusted curve isn't fitted to those points, so neither is shown with it.
        results["plot"] = None
        results["gof"] = []
        life = life_bounds.life_for(child, no_max)
        if life:
            results["life"] = life
        else:
            results.pop("life", None)
        for key in ("selection", "randomness_note", "validation", "gof_test"):
            results.pop(key, None)
        serialized = {"model": child.to_dict(), "grid": grid.tolist(), "fields": []}
    results["adjusted"] = record
    spec = copy.deepcopy(model.spec or {})
    spec["adjusted"] = record
    notes = f"Adjusted for conditions from “{model.name}”: {said['words']}. {said['assumes']}"
    if why:
        notes += f" Where it comes from: {why}{'' if why.endswith('.') else '.'}"
    if (spec.get("notes") or "").strip():
        notes += f" Its notes: {spec['notes'].strip()}"
    spec["notes"] = notes[:4000]
    for key in ("library_record_id", "library_component_id"):
        spec.pop(key, None)
    doc = Model(
        id=uuid.uuid4().hex,
        name=(name or "").strip()[:200] or default_name(model.name, hr, scale),
        owner_id=owner_id,
        dataset_id=model.dataset_id or "",
        kind="distribution",
        distribution_id=_dist_id(model),
        spec=spec,
        results=fitting._json_safe(results),
        serialized=serialized,
        surpyval_version=getattr(surpyval, "__version__", None),
        status="ready",
    )
    db.models.insert_one(to_doc(doc))
    if not params_only:
        models_service.keep_live(doc.id, results["functions"]["model_id"])
    return doc


def summary(doc: Model, before: Optional[dict] = None) -> dict:
    """The saved adjusted model in brief, for the tools: its id, name, the ratio and its B10 and mean."""
    results = doc.results or {}
    return {"model_id": doc.id, "name": doc.name, "adjusted": results.get("adjusted"),
            "unit": results.get("unit") or "", "after": _b10_and_mean(results.get("life")),
            **({"before": before} if before else {})}
