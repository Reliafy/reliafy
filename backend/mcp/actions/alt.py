"""Accelerated life tests: fitting a model and reading it at a use level.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

import pandas as pd
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import alt as alt_fit
from backend import fitting
from backend import storage
from backend.fitting import FitError
from backend.services import alt as alt_service
from backend.services import billing as billing_service
from backend.services import datasets as datasets_service
from backend.services import rbd_jobs as rbd_jobs_service

from backend.mcp.context import _db, _finite, _url
from backend.mcp.plans import _cap, _soft_refusal, _upgrade_path

from backend.mcp.actions._shared import _await_job, _job_pending
from backend.mcp.actions.fitting import (
    _FitCensorCol, _FitCensored, _FitCountCol, _FitCounts, _FitData, _FitDataRight, _FitDataset, _FitInvert,
    _FitTimeCol, _FitTimeRightCol, _FitTruncLeft, _FitTruncLeftCol, _FitTruncRight, _FitTruncRightCol, _FitUnit,
    _censor_checks, _censoring, _mcp_fit_error, _per_row, _reading_unit,
)
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Accelerated life testing (#231, #237)
# ---------------------------------------------------------------------------

_AltStresses = Annotated[Optional[list[list[float]]], Field(
    description="Inline data: each row's stress level(s), one list per time in `data` — [T] for a "
                "single-stress model, [T, V] for a two-stress one (e.g. temperature in kelvin and voltage).")]


def _alt_brief(results: dict) -> dict:
    """An ALT fit's results for an MCP caller."""
    def ci(items):
        return [{"name": p["name"], "value": _finite(p["value"]), "ci": p.get("ci")} for p in items or []]

    # A fit saved before #262: positive coefficients' intervals on the log scale.
    results = alt_fit.positive_coefficient_intervals(results)
    out = {
        "distribution": results.get("distribution"),
        "life_model": results.get("life_model"),
        "unit": results.get("unit", ""),
        "n_rows": results.get("n"),
        "stresses": [s.get("label") for s in results.get("stresses") or []],
        "shape_params": ci(results.get("params")),
        "life_stress_coefficients": ci(results.get("coefficients")),
        "tested_levels": [{"stress": lvl["stress"], "n": lvl["n"],
                           "characteristic_life": _finite(lvl.get("characteristic_life"))}
                          for lvl in results.get("levels") or []],
        "gof": {g["id"]: _finite(g["value"]) for g in results.get("gof") or []},
        "bounds_methods": results.get("bounds_methods") or list(alt_fit.BOUND_METHODS),
    }
    if results.get("interval_censored"):
        out["interval_censored"] = True
    if results.get("no_finite_maximum"):
        out["no_finite_maximum"] = results["no_finite_maximum"]
    out.update(_alt_stress_units(results))
    return out


def _alt_selection_brief(results: dict) -> dict:
    """An ALT Best fit's ranking for an MCP caller (nothing for a chosen fit)."""
    sel = results.get("selection") or {}
    if not sel.get("candidates"):
        return {}
    key = sel.get("criterion") or "aic"
    rows = [{"distribution": r.get("distribution_id"), "life_model": r.get("life_model_id"), "name": r.get("name"),
             "k": r.get("k"), key: _finite(r.get(key)), "delta": _finite(r.get("delta")),
             **({"b10_at_use": _finite(r.get("b10_use"))} if "b10_use" in r else {})}
            for r in sel["candidates"]]
    out = {"best_fit": {"criterion": key, "ranking": rows, "guidance": sel.get("guidance") or []}}
    if sel.get("failed"):
        out["best_fit"]["failed"] = sel["failed"]
    if sel.get("summary"):
        out["best_fit"]["note"] = sel["summary"]
    return out


def _alt_stress_units(results: dict) -> dict:
    """#265: the stresses' units (one per stress, in order; "" for none) and
    any warning about them, when the model has units at all."""
    units = [s.get("unit") or "" for s in results.get("stresses") or []]
    out: dict[str, Any] = {}
    if any(units):
        out["stress_units"] = units
    if results.get("unit_warnings"):
        out["unit_warnings"] = results["unit_warnings"]
    entered = [s.get("entered_unit") or "" for s in results.get("stresses") or []]
    if any(entered):
        # A temperature given in °C or °F, fitted (and to be given back) in kelvin.
        out["entered_units"] = entered
    if results.get("fit_warnings"):
        out["fit_warnings"] = results["fit_warnings"]
    return out


def fit_alt_model(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Name for the saved ALT model.")],
    life_model: Annotated[Literal[(*alt_fit.LIFE_MODEL_CHOICES, alt_fit.BEST_ID)], Field(
        description="The life-stress relationship: " + "; ".join(
            f"{k} ({v['n_stress']} stress{'es' if v['n_stress'] > 1 else ''}) — {v['desc']}"
            for k, v in alt_fit.LIFE_MODELS.items())
        + "; best — fit every relationship taking the stresses given and keep the best (Best fit).")] = "arrhenius",
    distribution: Annotated[Literal[(*alt_fit.ALT_DISTRIBUTIONS, alt_fit.BEST_ID)], Field(
        description="The life distribution at each stress (its scale follows the life-stress "
                    "relationship); best — fit each and keep the best.")] = "weibull",
    criterion: Annotated[Optional[Literal["aic", "aic_c", "bic", "neg_ll"]], Field(
        description="Best fit only: the score that ranks the candidates (default aic).")] = None,
    use_stress: Annotated[Optional[list[float]], Field(
        max_length=2, description="Best fit only: a use stress (the stresses' units) to give each candidate's "
                                  "B10 life at.")] = None,
    data: _FitData = None,
    data_right: _FitDataRight = None,
    stresses: _AltStresses = None,
    censored: _FitCensored = None,
    counts: _FitCounts = None,
    trunc_left: _FitTruncLeft = None,
    trunc_right: _FitTruncRight = None,
    stress_names: Annotated[Optional[list[str]], Field(
        description="Inline data: a label per stress, e.g. ['Temperature (K)'].")] = None,
    c_invert: _FitInvert = False,
    dataset_id: _FitDataset = None,
    time_column: _FitTimeCol = None,
    time_right_column: _FitTimeRightCol = None,
    stress_columns: Annotated[Optional[list[str]], Field(
        description="With dataset_id: the stress column(s), in the life-stress relationship's order (one, or "
                    "two for the dual models).")] = None,
    censor_column: _FitCensorCol = None,
    count_column: _FitCountCol = None,
    trunc_left_column: _FitTruncLeftCol = None,
    trunc_right_column: _FitTruncRightCol = None,
    unit: _FitUnit = None,
    stress_units: Annotated[Optional[list[str]], Field(
        max_length=2, description="The unit of each stress, in order — e.g. ['°C'] or ['K', 'V'] (blank for "
                                  "none). A thermal model's temperature (arrhenius, eyring and the dual "
                                  "models' first stress) in °C or °F is converted to kelvin and fitted in K; "
                                  "with no unit, temperatures below 200 are refused as probably °C.")] = None,
) -> dict[str, Any]:
    """Fit and save an accelerated life test model: failure times at several stress levels and
    a life-stress relationship, inline (data + stresses) or from a dataset (time_column + stress_columns), with the
    usual censoring flags (inspection data: flag 2 with data_right) and delayed entry. Thermal models fit in kelvin.
    Reports the coefficients with 90% CIs, the life at each tested level and which bound methods
    analyse alt_use_level offers for it."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    best = alt_fit.BEST_ID in (life_model, distribution)
    if (criterion or use_stress is not None) and not best:
        raise ToolError("criterion and use_stress apply to Best fit only: set distribution and/or life_model "
                        "to 'best', or drop them.")
    if life_model == alt_fit.BEST_ID:
        # Best fit over the relationships taking as many stresses as given.
        given = (len(stresses[0]) if stresses and isinstance(stresses[0], (list, tuple)) else None) \
            if data is not None else (len(stress_columns) if stress_columns else None)
        if given not in (1, 2):
            raise ToolError("life_model 'best' needs the stresses: one or two per row (stresses), or one or two "
                            "stress_columns.")
        entry = {"name": "Best fit", "n_stress": given}
    else:
        entry = alt_fit.LIFE_MODELS[life_model]
    if (data is None) == (dataset_id is None):
        raise ToolError("Give either inline `data` (with `stresses`) or a `dataset_id` — exactly one.")
    stray = ([k for k, v in (("time_column", time_column), ("time_right_column", time_right_column),
                             ("stress_columns", stress_columns), ("censor_column", censor_column),
                             ("count_column", count_column), ("trunc_left_column", trunc_left_column),
                             ("trunc_right_column", trunc_right_column)) if v] if data is not None
             else [k for k, v in (("stresses", stresses), ("stress_names", stress_names), ("censored", censored),
                                  ("counts", counts), ("data_right", data_right), ("trunc_left", trunc_left),
                                  ("trunc_right", trunc_right)) if v is not None])
    if stray:
        other = "dataset_id" if data is not None else "inline data"
        raise ToolError(f"{', '.join(stray)} only appl{'ies' if len(stray) == 1 else 'y'} with {other} — "
                        "drop it, or switch to that form.")

    created = None
    if data is not None:
        if not data:
            raise ToolError("`data` is empty.")
        if not stresses or len(stresses) != len(data):
            raise ToolError(f"`stresses` needs one entry per time in `data` ({len(data)}).")
        if any(len(row) != entry["n_stress"] for row in stresses):
            raise ToolError(f"{entry['name']} takes {entry['n_stress']} stress value"
                            f"{'s' if entry['n_stress'] > 1 else ''} per row.")
        labels = list(stress_names or [])
        if labels and len(labels) != entry["n_stress"]:
            raise ToolError(f"`stress_names` needs {entry['n_stress']} label(s).")
        stress_cols = [f"stress{j + 1}" for j in range(entry["n_stress"])]
        cols: dict[str, list] = ({"xl": list(data), "xr": _per_row(data_right, len(data), "data_right")}
                                 if data_right is not None else {"x": list(data)})
        for j, col in enumerate(stress_cols):
            cols[col] = [row[j] for row in stresses]
        for key, values, label in (("c", censored, "censored"), ("n", counts, "counts"),
                                   ("tl", trunc_left, "trunc_left"), ("tr", trunc_right, "trunc_right")):
            if values is not None:
                cols[key] = _per_row(values, len(data), label)
        mapping = {k: k for k in cols if k not in stress_cols}
        df = pd.DataFrame(cols)
        labels = labels or stress_cols
    else:
        dataset = datasets_service.get_dataset(db, dataset_id, uid)
        if dataset is None:
            raise ToolError("Dataset not found.")
        names = [c["name"] for c in dataset.columns]
        if not time_column:
            raise ToolError(f"Say which column holds the times (time_column). Columns: {', '.join(names)}.")
        if not stress_columns or len(stress_columns) != entry["n_stress"]:
            raise ToolError(f"{entry['name']} needs {entry['n_stress']} stress column"
                            f"{'s' if entry['n_stress'] > 1 else ''} (stress_columns). Columns: {', '.join(names)}.")
        times = {"xl": time_column, "xr": time_right_column} if time_right_column else {"x": time_column}
        mapping = {k: v for k, v in {**times, "c": censor_column, "n": count_column, "tl": trunc_left_column,
                                     "tr": trunc_right_column}.items() if v}
        for col in [*mapping.values(), *stress_columns]:
            if col not in names:
                raise ToolError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(names)}.")
        stress_cols, labels = list(stress_columns), list(stress_columns)
        df = datasets_service.load_dataframe(dataset)
        if not (unit or "").strip():
            unit = _reading_unit(db, dataset, uid, time_column) or unit

    checks = _censor_checks(df, mapping, c_invert, censor_column)
    if c_invert:
        if "c" not in mapping:
            raise ToolError("c_invert flips censoring flags — pass `censored` (or censor_column) too.")
        df = fitting.invert_censor_column(df, mapping["c"])
    spec = {"mapping": mapping, "stress_cols": stress_cols, "stress_labels": labels,
            "distribution_id": distribution, "life_model_id": life_model, "unit": (unit or "").strip()}
    if stress_units and any((u or "").strip() for u in stress_units):
        try:
            spec["stress_units"] = alt_fit.clean_stress_units(stress_units, entry["n_stress"])
        except FitError as exc:
            raise ToolError(str(exc)) from None
    if use_stress is not None:
        if len(use_stress) != entry["n_stress"]:
            raise ToolError(f"use_stress needs {entry['n_stress']} value(s), one per stress.")
        spec["use_stress"] = [float(v) for v in use_stress]
    _cap(db, user, "models", "models")
    try:
        # Checked before anything is stored, with the same message the save gives.
        alt_fit.build_inputs(df, mapping, stress_cols)
        if data is not None or c_invert:
            # The dataset holds the data as fitted (flags already flipped), so the
            # app reopens the model with the same mapping.
            csv_bytes = df.to_csv(index=False).encode()
            reused = db.datasets.find_one({"checksum": storage.checksum(csv_bytes), "owner_id": uid})
            if reused is None:
                _cap(db, user, "datasets", "datasets")
            dataset = datasets_service.create_dataset(db, f"{name.strip()} (data)", csv_bytes, uid)
            created = None if reused is not None else dataset
        doc = alt_service.save_model(db, name.strip(), dataset, spec, uid, criterion=criterion)
    except FitError as exc:
        if created is not None:
            datasets_service.delete_dataset(db, created.id, uid)
        raise _mcp_fit_error(exc, c_invert) from exc
    return {
        "saved": True,
        "model_id": doc.id,
        **_alt_selection_brief(doc.results or {}),
        "name": doc.name,
        "dataset_id": dataset.id,
        "url": _url(f"/models/alt/{doc.id}"),
        **_censoring(checks),
        **({"warnings": [checks["warning"]]} if checks.get("warning") else {}),
        **_alt_brief(doc.results or {}),
    }


def _alt_bounds_summary(b: Optional[dict]) -> Optional[dict]:
    if not b:
        return None
    band = b.get("band") or {}
    xs, lo, hi = band.get("x") or [], band.get("lower") or [], band.get("upper") or []
    step = max(1, len(xs) // 20)
    return {
        "method": b.get("method"),
        "confidence": b.get("confidence"),
        **({"n_boot": b["n_boot"], "seed": b["seed"]} if b.get("n_boot") else {}),
        "b10": b.get("b_lives", {}).get("b10"),
        "b1": b.get("b_lives", {}).get("b1"),
        "mission": b.get("mission"),
        # The life at the use stress with its range ({value, ci, note?}), as the app's card shows it.
        "characteristic_life": b.get("characteristic_life"),
        "reliability_band": [{"t": xs[i], "lower": lo[i], "upper": hi[i]} for i in range(0, len(xs), step)],
        "parameter_intervals": [{"name": c["name"], "value": c["value"], "kind": c["kind"], "ci": c["ci"]}
                                for c in b.get("coefficients") or []],
        "warnings": b.get("warnings") or [],
        "note": b.get("note"),
    }


def alt_use_level(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved ALT model id (change model_fit_alt, or the app's Accelerated "
                                               "life page).")],
    use_stress: Annotated[list[float], Field(min_length=1, max_length=2, description=(
        "The use (field) stress level(s), in the model's units and order — a thermal model's temperature "
        "in kelvin, even when it was given in °C: e.g. [313.15] for 40 °C."))],
    ref_stress: Annotated[Optional[list[float]], Field(max_length=2, description=(
        "Optional test stress to report the acceleration factor against (life at use / life at this "
        "stress)."))] = None,
    mission_time: Annotated[Optional[float], Field(gt=0, description=(
        "Optional mission length (model's unit): adds the reliability over it with its lower bound."))] = None,
    confidence: Annotated[float, Field(ge=0.5, lt=1, description=(
        "Confidence level of the bounds (default 0.9): a two-sided band on R(t), one-sided lower bounds on "
        "B10, B1 and the mission reliability."))] = 0.90,
    bounds_method: Annotated[Literal["wald", "lr", "bootstrap"], Field(description=(
        "wald (Fisher matrix, instant; default), lr (likelihood ratio: needs no large-sample symmetry, a second "
        "or two) or bootstrap (200 parametric refits, BCa interval; best coverage when extrapolating with "
        "plenty of failures, but a paid feature that runs on the calculation service, and not available for "
        "interval- or left-censored data)."))] = "wald",
    wait_seconds: Annotated[float, Field(ge=0, le=60, description=(
        "bootstrap only: how long to wait for the job before returning its job_id (poll get kind job)."))] = 30,
) -> dict[str, Any]:
    """Extrapolate a saved ALT model to its use stress: characteristic, mean and B-lives, the
    mission reliability, the acceleration factor against ref_stress, with bounds (wald default, lr, or bootstrap:
    Pro, runs as a job). Quote the bounds with the values: it's an extrapolation, and a warning says when there
    are too few failures for any bound to hold."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    try:
        out = alt_service.evaluate(db, model_id, list(use_stress), owners,
                                   ref_stress=list(ref_stress) if ref_stress else None,
                                   mission_time=mission_time, confidence=confidence)
    except alt_service.ModelNotFound:
        raise ToolError("ALT model not found.") from None
    doc = alt_service.get_model(db, model_id, owners)
    results = doc.results or {}
    m = out.get("metrics") or {}
    answer: dict[str, Any] = {
        "model": doc.name,
        "model_id": doc.id,
        "url": _url(f"/models/alt/{doc.id}"),
        "unit": results.get("unit", ""),
        "use_stress": out.get("use_stress"),
        "metrics": {k: _finite(v) for k, v in m.items()},
        "acceleration_factor": (out.get("acceleration_factor") or {}).get("value"),
        "bounds_methods": out.get("bounds_methods"),
        **_alt_stress_units(results),
    }
    # The mean life (MTTF) at the use stress with its 90% two-sided Wald interval (SurPyval's mean_cb).
    if (out.get("mean_life") or {}).get("ci"):
        answer["mean_life_interval"] = {"lower": out["mean_life"]["ci"][0], "upper": out["mean_life"]["ci"][1],
                                        "level": out["mean_life"]["level"], "bound": "two-sided"}
    if out.get("activation_energy"):
        answer["activation_energy_ev"] = out["activation_energy"]
    if out.get("no_finite_maximum"):
        answer["no_finite_maximum"] = out["no_finite_maximum"]
    if bounds_method == "wald":
        answer["bounds"] = _alt_bounds_summary(out.get("bounds"))
        if out.get("bounds_note"):
            answer["bounds_note"] = out["bounds_note"]
        return answer
    if bounds_method == "bootstrap":
        if not billing_service.premium_compute_allowed(db, user):
            _soft_refusal("pro_only")
            answer["bounds"] = _alt_bounds_summary(out.get("bounds"))
            answer["bounds_note"] = (alt_service.BOOTSTRAP_PRO_PAYLOAD["detail"] + " These are the Wald bounds. "
                                     + _upgrade_path())
            return answer
    code, payload = alt_service.bounds(
        db, model_id, owners, uid=user["uid"], use_stress=list(use_stress), method=bounds_method,
        confidence=confidence, mission_time=mission_time, t_max=out.get("t_max"))
    if code == 202:
        job = _await_job(db, payload["job"]["job_id"], wait_seconds)
        if job is not None and job.get("status") == "done":
            payload, code = job.get("result") or {}, 200
        elif job is not None and job.get("status") == "failed":
            raise ToolError(job.get("error") or rbd_jobs_service.FAILED_ERROR)
        else:
            answer["bounds"] = None
            answer["job"] = {**_job_pending(db, job or {"_id": payload["job"]["job_id"]}),
                             "note": "The bootstrap bounds are running on Reliafy's calculation service. Call "
                                     "get kind job with this job_id in a few seconds for them."}
            return answer
    if code != 200:
        raise ToolError(payload.get("detail") or "Couldn't compute the bounds.")
    answer["bounds"] = _alt_bounds_summary(payload)
    return answer
