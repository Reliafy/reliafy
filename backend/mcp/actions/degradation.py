"""Degradation models: readings that drift to a failure threshold.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import degradation as degradation_fit
from backend.fitting import FitError
from backend.services import access as access_service
from backend.services import datasets as datasets_service
from backend.units import canonical_unit

from backend.mcp.context import _db, _finite, _reader, _url
from backend.mcp.plans import _cap

from backend.mcp.actions._shared import _sig
from backend.mcp.actions.fitting import _reading_unit
from backend.mcp import auth as _auth


# ---- Degradation models: readings that drift to a failure threshold -----------------------
# The app's Degradation > Fit (backend/routers/degradation.py): the same fit and the same save.


def _deg_time_at(xs: list, curve: Optional[list], target: float) -> Optional[float]:
    """When ``curve`` (R over ``xs``) first falls to ``target``, by straight lines between grid
    points: the app's Calculator and the model's Download as Python read B-lives this way."""
    for k in range(1, min(len(xs), len(curve or []))):
        a, b = _finite(curve[k - 1]), _finite(curve[k])
        if a is None or b is None:
            continue
        if a >= target >= b:
            f = 0.0 if a == b else (a - target) / (a - b)
            return _sig(xs[k - 1] + f * (xs[k] - xs[k - 1]))
    return None


def _process_report(results: dict) -> dict:
    """A wear-process fit for an agent: its two parameters with 90% two-sided intervals, the
    mean wear rate, the B-lives with 90% one-sided lower bounds, and the RBD wear block it is."""
    life = results.get("life") or {}
    return {
        "process": results.get("process"), "threshold": results.get("threshold"), "y0": results.get("y0"),
        "unit": results.get("unit"), "measurement_unit": results.get("measurement_unit"),
        "counts": {"n_units": results.get("n_units"), "n_measurements": results.get("n_measurements"),
                   "n_increments": results.get("n_increments")},
        "params": [{"name": p.get("name"), "value": _sig(_finite(p.get("value"))),
                    "ci_90": [_sig(_finite(v)) for v in p.get("ci") or []] or None}
                   for p in results.get("params") or []],
        "mean_rate": _sig(_finite(results.get("mean_rate"))),
        "mean_life": _sig(_finite(life.get("mean"))),
        "b_lives": {f"B{round(b['p'] * 100):g}": {"value": _sig(_finite(b.get("value"))),
                                                   **({"lower_90": _sig(_finite(b.get("lower")))}
                                                      if "lower" in b else {})}
                    for b in life.get("b_lives") or []},
        "gof": {g["id"]: _finite(g["value"]) for g in results.get("gof") or []},
        "wear_block": results.get("wear_block"),
        "note": ("An RBD wear block takes this model by saved_model_id (it follows the model when refitted), "
                 "or wear_block's numbers inline."),
    }


def _degradation_report(results: dict, top: int = 20) -> dict:
    """A degradation fit for an agent: the path chosen (and the others by AICc), the life it
    implies with B-lives and their 90% one-sided lower bounds, and each unit's crossing."""
    if results.get("model_type") == "process":
        return _process_report(results)
    life = results.get("life_model") or {}
    curves = life.get("curves") or {}
    xs = curves.get("x") or []
    b_lives = {label: {"value": _deg_time_at(xs, curves.get("sf"), 1 - share),
                       "lower_90": _deg_time_at(xs, curves.get("life_lower"), 1 - share)}
               for label, share in (("B1", 0.01), ("B10", 0.10), ("B50", 0.50))}
    units = results.get("units") or []
    return {
        "threshold": results.get("threshold"), "unit": results.get("unit"),
        "measurement_unit": results.get("measurement_unit"),
        "counts": {"n_units": results.get("n_units"), "n_measurements": results.get("n_measurements"),
                   "n_censored": sum(1 for u in units if u.get("censored"))},
        **({"left_out": results["left_out"]} if results.get("left_out") else {}),
        "path_model": (results.get("path_model") or {}).get("name"),
        "path_selection": [{"name": p.get("name"), "aicc": _sig(_finite(p.get("aicc")))}
                           for p in (results.get("path_selection") or [])[:6]],
        **({"path_choice": results["path_choice"]} if results.get("path_choice") else {}),
        "population_method": results.get("population_method"),
        "life_model": {"distribution": life.get("distribution"),
                       "params": [{"name": p.get("name"), "value": _sig(_finite(p.get("value")))}
                                  for p in life.get("params") or []],
                       "mean": _sig(_finite(life.get("mean")))},
        "b_lives": b_lives,
        "b_lives_note": ("B10 is the time by which 10% reach the threshold; lower_90 is its 90% one-sided "
                         "lower bound, the cautious figure to plan with."),
        "crossings": [{"unit_id": u.get("id"), "time": _sig(_finite(u.get("pseudo_failure_time"))),
                       "censored": bool(u.get("censored"))} for u in units[:top]],
        **({"crossings_omitted": len(units) - top} if len(units) > top else {}),
    }


def _degradation_brief(doc) -> dict:
    r = doc.results or {}
    return {"id": doc.id, "name": doc.name, "model_type": "degradation",
            "path_model": (r.get("path_model") or {}).get("name") or r.get("process_name"),
            "threshold": r.get("threshold"),
            "unit": r.get("unit"), "measurement_unit": r.get("measurement_unit"),
            "dataset_id": doc.dataset_id, "url": _url(f"/models/degradation/{doc.id}")}


_DegPath = Annotated[Literal[tuple(degradation_fit.PATH_CHOICES)], Field(  # type: ignore[valid-type]
    description="The reading's path with age: best (the lowest AICc of them all) or one by name; "
                "gamma_process / wiener_process fit a wear process (shared parameters, no per-unit path).")]


def fit_degradation_model(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, max_length=200, description="The model's name.")],
    dataset_id: Annotated[str, Field(description=(
        "One of the user's datasets (list kind datasets) of readings, one row per reading: its "
        "measurements part when it has one, else its table."))],
    unit_id_column: Annotated[str, Field(description="Column naming the unit each reading is of.")],
    age_column: Annotated[str, Field(description="Column of each reading's age (since new).")],
    value_column: Annotated[str, Field(description="Column of the reading itself (wear, crack length, ...).")],
    threshold: Annotated[float, Field(description=(
        "The reading at which a unit counts as failed, rising or falling to it (in measurement_unit)."))],
    path: _DegPath = "best",
    distribution: Annotated[str, Field(description=(
        "The life distribution fitted to the crossing times: weibull, lognormal, normal, gamma, ..."))] = "weibull",
    population_method: Annotated[Literal["moments", "reml"], Field(description=(
        "moments (Lu-Meeker) or reml (linear paths, more robust)."))] = "moments",
    unit: Annotated[Optional[str], Field(description=(
        "The ages' time unit, e.g. hours. Default: the dataset's reading's."))] = None,
    measurement_unit: Annotated[Optional[str], Field(max_length=40, description="The reading's unit, e.g. mm.")] = None,
    y0: Annotated[Optional[float], Field(description=(
        "Wear processes only: a new part's reading; every unit then starts there at age 0."))] = None,
    dry_run: Annotated[bool, Field(description="true: fit and report only, nothing saved.")] = False,
) -> dict[str, Any]:
    """Fit a degradation model (readings drifting to a failure threshold) and save it, as the app's
    Degradation fit does: each unit's path, where it crosses the threshold, and the life
    distribution of those times with B-lives and 90% one-sided lower bounds. dry_run=true saves
    nothing."""
    from backend.services import degradation as degradation_service

    user, db = _auth._caller(ctx), _db()
    dataset = datasets_service.get_dataset(db, dataset_id, user["uid"])
    if dataset is None:
        raise ToolError("Dataset not found among the user's own datasets (list kind datasets). A shared sample "
                        "can't be fitted here: save its readings as the user's own with change dataset_upload.")
    if not unit:
        unit = _reading_unit(db, dataset, user["uid"], age_column)
    spec = {"mapping": {"i": unit_id_column, "x": age_column, "y": value_column}, "threshold": threshold,
            "path": path, "distribution_id": distribution, "population_method": population_method,
            "unit": canonical_unit(unit), "measurement_unit": (measurement_unit or "").strip()}
    if degradation_fit.is_process(spec):
        spec.pop("distribution_id")
        spec.pop("population_method")
        if y0 is not None:
            spec["y0"] = float(y0)
    elif y0 is not None:
        raise ToolError("y0 applies to a wear process only: path gamma_process or wiener_process.")
    if dry_run:
        try:
            payload, _ = degradation_fit.fit(
                datasets_service.load_measurements(dataset), spec["mapping"], threshold, path, distribution,
                population_method, spec["unit"], spec["measurement_unit"], y0=spec.get("y0"))
        except FitError as exc:
            raise ToolError(str(exc)) from None
        return {"saved": False, "dataset_id": dataset.id, **_degradation_report(payload),
                "note": "Nothing was saved: run again with dry_run false to save it."}
    _cap(db, user, "degradation_models", "degradation models")
    doc = degradation_service.save_model(db, name.strip(), dataset, spec, user["uid"])
    access_service.stamp_editor(db, "degradation_models", doc.id, _reader(user))
    return {"saved": True, **_degradation_brief(doc), **_degradation_report(doc.results or {})}
