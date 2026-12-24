"""A regression model with one category, drawn over its data: for each group, the model's reliability curve
beside the group's own estimate with no distribution assumed (Kaplan-Meier, or Turnbull where failures were
found at inspections). The residual plots need each failure's exact age; this doesn't, so it's the picture of
the fit there is for inspection windows.

The groups' own curves come from the comparison of groups (:mod:`backend.services.compare_groups`), read with the
columns the model was fitted with, so the two pages can't say different things about the same data."""

from __future__ import annotations

from backend import fitting
from backend.regression_diagnostics import unavailable
from backend.schema import Model
from backend.services import compare_groups as cg
from backend.services import datasets as datasets_service
from backend.services import models as models_service

#: More curves than this over one another can't be read.
MAX_GROUPS = 6


def group_curves(db, model: Model, owners) -> dict:
    """``{available, column, unit, windows, groups: [{group, units, failures, data: {x, R}, model: {x, R}}]}``;
    ``unavailable`` with the reason where the model has no one category to split by, or its data is gone."""
    results = model.results or {}
    fields = (results.get("functions") or {}).get("covariates") or []
    if model.kind != "regression" or results.get("tvc") or len(fields) != 1 or not fields[0].get("options"):
        return unavailable("Drawn for a model with one covariate, a category: the data then splits into its groups.")
    column, options = fields[0]["name"], fields[0]["options"]
    if not 2 <= len(options) <= MAX_GROUPS:
        return unavailable(f"Drawn for 2 to {MAX_GROUPS} groups; {column} has {len(options)}.")
    spec = model.spec or {}
    mapping = {k: v for k, v in (spec.get("mapping") or {}).items() if v}
    if mapping.get("tr"):
        return unavailable("Not available for right-truncated data.")
    dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id) if model.dataset_id else None
    if dataset is None:
        return unavailable("The data this model was fitted to is no longer in Reliafy.")
    how = spec.get("options") or {}
    reading = {**mapping, "c_invert": bool(how.get("c_invert")), "c_map": how.get("c_map")}
    try:
        data = cg.from_dataset(datasets_service.load_dataframe(dataset), reading,
                               time_column=mapping.get("x") or mapping.get("xl"), group_column=column,
                               censor_column=mapping.get("c"), count_column=mapping.get("n"),
                               entry_column=mapping.get("tl"), c_invert=reading["c_invert"], c_map=reading["c_map"],
                               all_failed=not mapping.get("c"))
        found = cg.compare_groups(data, unit=results.get("unit"), group_column=column)
        cache_id = models_service._live_cache_id(db, model.id, owners)
        end = max((g["curve"]["x"][-1] for g in found["groups"]), default=0.0)
        groups = []
        for g in found["groups"]:
            curve = fitting.evaluate(cache_id, {column: g["group"]}, 0, end)["curves"]
            groups.append({"group": g["group"], "units": g["units"], "failures": g["failures"], "data": g["curve"],
                           "model": {"x": curve["x"], "R": curve["sf"]}})
    except (cg.CompareGroupsError, fitting.FitError) as exc:
        return unavailable(str(exc))
    return {"available": True, "column": column, "unit": results.get("unit") or "", "windows": bool(found.get("windows")),
            "groups": groups}
