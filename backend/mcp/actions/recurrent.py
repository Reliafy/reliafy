"""Repairable (recurrent) models: fitting, growth projection, the next failure, and comparing
groups.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional, Union
from urllib.parse import quote

import pandas as pd
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import recurrent as recurrent_fit
from backend import recurrent_models
from backend import storage
from backend.fitting import FitError
from backend.services import compare_groups as compare_groups_service
from backend.services import dataset_reading
from backend.services import datasets as datasets_service
from backend.services import recurrent as recurrent_service
from backend.units import unit_in_text

from backend.mcp.context import _db, _url
from backend.mcp.plans import PRO_PRICE, Refusal, _billing_url, _cap

from backend.mcp.actions._shared import _sig
from backend.mcp.actions.fitting import (
    _FitCountCol, _FitCounts, _FitData, _FitDataset, _FitTimeCol, _FitTruncLeft, _FitTruncLeftCol, _FitUnit, _per_row,
    _reading_unit,
)
from backend.mcp.actions.model_summaries import _recurrent_brief, _recurrent_evidence
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Reliability growth projection (#232) and a repairable system's next failure (#235)
# ---------------------------------------------------------------------------

_PROJECTION_MODES = 50  # analyse growth_projection lists this many modes, most failures first


def _projection_brief(p: dict, saved_model: str | None = None) -> dict:
    """The headline of a growth projection: the three MTBFs and h(T), and
    (#232) what it was projected with — a Crow-AMSAA fit, said plainly when
    the saved model is another kind (Duane, HPP or Cox-Lewis)."""
    basis = recurrent_fit.projection_basis(saved_model or p.get("saved_model"))
    lead = {"note": basis["basis_note"]} if basis["basis_note"] else {}
    return {
        **lead,
        "projected_with": basis["projected_with"], "saved_model": basis["saved_model"],
        "T": p.get("T"), "systems": p.get("systems"), "failures": p.get("failures"),
        "demonstrated_mtbf": _sig((p.get("demonstrated") or {}).get("mtbf")),
        "projected_mtbf": _sig((p.get("projected") or {}).get("mtbf")),
        "growth_potential_mtbf": _sig((p.get("growth_potential") or {}).get("mtbf")),
        "new_mode_intensity": _sig(p.get("new_mode_intensity")), "mean_fef": _sig(p.get("mean_fef")),
        "unit": p.get("unit", ""),
        **({"limit": (p.get("limit") or {}).get("text")} if p.get("limit") else {}),
    }


def _projection_out(payload: dict) -> dict:
    out = dict(payload)
    modes = out.get("modes") or []
    if len(modes) > _PROJECTION_MODES:
        out["modes"] = modes[:_PROJECTION_MODES]
        out["modes_note"] = f"The {_PROJECTION_MODES} modes with the most failures of {len(modes)}."
    u = f" {unit_in_text(payload['unit'])}" if payload.get("unit") else ""
    d, p, g = (payload.get(k, {}).get("mtbf") for k in ("demonstrated", "projected", "growth_potential"))
    note = payload.get("basis_note")
    if note:
        # #232: lead with it, so it isn't missed under the numbers.
        out = {"note": note, **out}
    if d and p and payload.get("limit"):
        out["summary"] = ((f"{note} " if note else "") + payload["limit"]["text"]
                          + f" Projected MTBF at most {p:.4g}{u}; growth potential at most "
                          + (f"{g:.4g}{u}." if g else "unbounded."))
    elif d and p:
        out["summary"] = ((f"{note} " if note else "")
                          + f"The test demonstrates an MTBF of {d:.4g}{u}; once the delayed (BD) fixes are in it is "
                          f"projected to be {p:.4g}{u}" + (f", short of the {g:.4g}{u} growth potential "
                                                          "(every BD mode found and fixed)." if g else "."))
    return out


def growth_projection(
    ctx: Context,
    model_id: Annotated[Optional[str], Field(description=(
        "A saved RECURRENT model fitted to the growth test's event data (list kind models, model_type recurrent) whose "
        "dataset has a failure-mode column — Crow-AMSAA, Duane, HPP or Cox-Lewis. The projection is always a "
        "Crow-AMSAA fit to that data; for any other model the result's note says so "
        "(projected_with, saved_model). Give this OR inline x + modes."))] = None,
    fef: Annotated[Optional[dict[str, float]], Field(description=(
        "The BD modes (fixed after the test) and each one's fix-effectiveness factor, the fraction of its "
        "failure intensity the fix removes, 0–1: e.g. {\"seal leak\": 0.8, \"connector\": 0.7}."))] = None,
    bd_modes: Annotated[Optional[list[str]], Field(description=(
        "BD modes at the default fix-effectiveness factor, 0.7 (MIL-HDBK-189C's typical value); `fef` "
        "overrides any listed in both."))] = None,
    bc_modes: Annotated[Optional[list[str]], Field(description=(
        "Modes fixed DURING the test (Crow's extended model: the demonstrated intensity is then the "
        "Crow-AMSAA fit's at T). Every mode not in fef/bd_modes/bc_modes is an A mode (not fixed)."))] = None,
    test_end: Annotated[Optional[float], Field(gt=0, description=(
        "The time the test stopped, T — every system run from 0 to T (time-terminated). Needed when the "
        "data has no end-of-test rows (c = 1) or observation window; a saved model's own end of test is used when left out."))] = None,
    mode_column: Annotated[Optional[str], Field(description=(
        "With model_id: the dataset column holding each failure's mode, when the model has none mapped."))] = None,
    x: Annotated[Optional[list[float]], Field(max_length=5000, description=(
        "Inline (Pro): failure times, one per failure, in system time from the test's start."))] = None,
    modes: Annotated[Optional[list[str]], Field(max_length=5000, description=(
        "Inline (Pro): the failure mode of each time in x."))] = None,
    systems: Annotated[Optional[list[str]], Field(max_length=5000, description=(
        "Inline (Pro): the system each failure belongs to, when several systems were tested side by side "
        "(one system by default)."))] = None,
    unit: Annotated[Optional[str], Field(description="Inline: the time unit (e.g. hours).")] = None,
) -> dict[str, Any]:
    """Reliability growth projection (AMSAA-Crow, MIL-HDBK-189C): the MTBF a growth test
    reaches once its fixes are in. From a saved recurrent model whose data has a failure-mode column, or inline x +
    modes (Pro). BD modes with fix-effectiveness factors (fef, bd_modes), BC modes fixed during the test. Returns
    the demonstrated, projected and growth-potential MTBF, each mode before and after its fix, and h(T)."""
    user, db = _auth._caller(ctx), _db()
    if (model_id is None) == (x is None):
        raise ToolError("Give either model_id (a saved recurrent model) or inline x + modes, not both.")
    if fef is None and bd_modes is None and bc_modes is None:
        settings = None
    else:
        settings = {**{m: recurrent_fit.DEFAULT_FEF for m in (bd_modes or [])}, **(fef or {})}
    if model_id is not None:
        owners = _auth._owners(user["uid"])
        doc = recurrent_service.get_model(db, model_id, owners)
        if doc is None:
            raise ToolError("Recurrent model not found — analyse growth_projection needs a recurrent "
                            "model id from list kind models (model_type recurrent).")
        saved = (doc.spec or {}).get("projection") or {}
        if settings is None:
            if not saved.get("fef") and not saved.get("bc"):
                view = recurrent_service.projection_view(db, doc, mode_column)
                raise ToolError("Say which modes are fixed: pass fef (BD modes with their fix-effectiveness "
                                "factors), bd_modes and/or bc_modes. The modes in this model's data: "
                                + (", ".join(f"{m['label']} ({m['failures']})" for m in view.get("modes") or [])
                                   or view.get("reason") or "none found") + ".")
            settings, bc_modes = saved.get("fef") or {}, saved.get("bc") or []
            test_end = test_end if test_end is not None else saved.get("test_end")
        payload = recurrent_service.run_projection(db, doc, fef=settings, bc=bc_modes or [], test_end=test_end,
                                                   mode_column=mode_column)
        return {**_projection_out(payload), "model_id": doc.id, "url": _url(f"/models/recurrent/{doc.id}")}

    if user.get("mcp_plan", "pro") != "pro":
        raise Refusal(
            f"A growth projection from inline data fits a Crow-AMSAA model in Reliafy, part of Reliafy Pro "
            f"({PRO_PRICE}). Fit the test data in the Reliafy app (Modelling › Models › Repairable, mapping the "
            "failure-mode column) and pass that model's id instead, or upgrade at "
            f"{_billing_url()} (or call get kind upgrade_link).", "pro_only")
    if modes is None or len(modes) != len(x):
        raise ToolError("Give one failure mode per time in x (modes, the same length as x).")
    if systems is not None and len(systems) != len(x):
        raise ToolError("systems must give one system per time in x.")
    if test_end is None:
        raise ToolError("Give test_end, the time the test stopped (every system run from 0 to it).")
    df = pd.DataFrame({"i": systems if systems is not None else ["1"] * len(x), "x": x, "mode": modes})
    payload = recurrent_fit.growth_projection(df, {"i": "i", "x": "x", "mode": "mode"}, settings or {},
                                              bc=bc_modes or [], test_end=test_end, unit=unit or "")
    return _projection_out(payload)


_RECURRENT_MODEL_IDS = tuple(recurrent_fit.MODELS) + ("jelinski_moranda", "littlewood_verrall", "pi_nhpp", "grp_i", "grp_ii", "ara", "ari", "g1", "renewal",
                                                     "best")


def fit_recurrent_model(
    ctx: Context,
    model: Annotated[Literal[_RECURRENT_MODEL_IDS], Field(description=(
        "Minimal repair (each repair leaves the system as bad as old): crow_amsaa (power law, the "
        "reliability-growth model), duane, hpp (constant rate), cox_lewis (log-linear). Software growth (faults "
        "found in testing; adds faults left): goel_okumoto, yamada_delayed_s, inflection_s, musa_okumoto (no "
        "faults-left total); fault-count models of one campaign: jelinski_moranda, littlewood_verrall (no total). "
        "Covariates on the repair "
        "rate: pi_nhpp (proportional intensity; needs covariates). Imperfect repair (each repair restores part "
        "of the age; Weibull time to failure): grp_i / grp_ii (generalized renewal, Kijima I / II), ara, ari, "
        "g1. renewal: every repair as good as new, the times between failures from one distribution (dist). "
        "best: fit every model, rank by AIC (selection: each one's parameter count k, AIC, BIC; failed with why) "
        "and keep the lowest."))] = "crow_amsaa",
    name: Annotated[Optional[str], Field(description="Name for the saved model (required unless save=false).")] = None,
    save: Annotated[bool, Field(description="Save the model (default). false: fit and report only, nothing "
                                            "stored.")] = True,
    times: Annotated[Optional[list[float]], Field(max_length=20000, description=(
        "Inline: event times, one row per failure (or end-of-observation row), each in its system's own "
        "time from new (or from the start of its records)."))] = None,
    systems: Annotated[Optional[list[str]], Field(max_length=20000, description=(
        "Inline: the system each row belongs to (one system if omitted)."))] = None,
    censored: Annotated[Optional[list[int]], Field(max_length=20000, description=(
        "Inline: 0 = a failure at that time, 1 = the system's end of observation (still running then). Omit "
        "when every row is a failure; then give observed_to."))] = None,
    observed_to: Annotated[Optional[Union[float, list[float]]], Field(description=(
        "Each system's end of observation (the end of test): inline, one number for all or one per row; with "
        "dataset_id, one number for every system with no end of record of its own. Without it (or c = 1 rows) "
        "a system is taken as watched only to its last failure (failure-terminated)."))] = None,
    causes: Annotated[Optional[list[Optional[str]]], Field(max_length=20000, description=(
        "Inline: each failure's cause or failure mode (null on end-of-observation rows): adds the MCF and a "
        "Crow-AMSAA fit per cause."))] = None,
    covariates: Annotated[Optional[dict[str, list[Union[float, str]]]], Field(description=(
        "Inline, for pi_nhpp: {name: one value per row}, constant within a system — numbers, or text levels "
        "(e.g. site), compared with the level most systems have."))] = None,
    windows: Annotated[Optional[dict[str, list[list[float]]]], Field(description=(
        "Observation gaps (minimal-repair models only): {system: [[start, end], ...]}, the periods each system "
        "was watched; a system not listed is watched from 0 to its end of observation. Rows are then failures "
        "only, each inside one of its system's windows."))] = None,
    dataset_id: _FitDataset = None,
    system_column: Annotated[Optional[str], Field(description="With dataset_id: the system id column.")] = None,
    time_column: _FitTimeCol = None,
    censor_column: Annotated[Optional[str], Field(description=(
        "With dataset_id: 0 or a failure word = failure; 1, now or censored = end of observation."))] = None,
    observed_to_column: Annotated[Optional[str], Field(description=(
        "With dataset_id: each system's end of observation."))] = None,
    cause_column: Annotated[Optional[str], Field(description="With dataset_id: each failure's cause.")] = None,
    covariate_columns: Annotated[Optional[list[str]], Field(description=(
        "With dataset_id, for pi_nhpp: covariate columns (numbers or text levels)."))] = None,
    window_start_column: Annotated[Optional[str], Field(description=(
        "With dataset_id: each row's observation-window start (with window_end_column; a row with a window and "
        "no time is a window with no failures)."))] = None,
    window_end_column: Annotated[Optional[str], Field(description="With dataset_id: each row's window end.")] = None,
    baseline: Annotated[Optional[Literal["crow_amsaa", "duane", "cox_lewis"]], Field(description=(
        "pi_nhpp and ari: the baseline failure-rate model (default crow_amsaa)."))] = None,
    memory: Annotated[Optional[Union[int, Literal["all"]]], Field(description=(
        "ara and ari: how many past repairs each repair acts on (default 2 for ara, 1 for ari), or 'all'."))] = None,
    dist: Annotated[Optional[Literal["weibull", "lognormal", "gamma", "exponential"]], Field(description=(
        "renewal: the distribution of the time between failures (default weibull)."))] = None,
    counts: Annotated[Optional[list[int]], Field(max_length=20000, description=(
        "Inline counts at inspections (panel counts): the failures found at each inspection since the one before "
        "(0 counts); times are then the inspection times. Minimal-repair models only."))] = None,
    count_column: Annotated[Optional[str], Field(description=(
        "With dataset_id: counts at inspections, as counts (time_column holds the inspection times)."))] = None,
    release_costs: Annotated[Optional[dict[str, float]], Field(description=(
        "Software growth models: adds the best release time (Okumoto-Goel) with its 90% interval. {test: cost "
        "per unit of testing time, fix: per fault fixed in testing, field: per fault found in use; optional "
        "life (needed for musa_okumoto), reliability with mission, per_week (testing done in a week: the answer "
        "in weeks too)}."))] = None,
    prediction_check: Annotated[bool, Field(description=(
        "One stream of failures: adds how well each software model and Crow-AMSAA would have predicted each "
        "next failure (prequential likelihood, u-plot, y-plot). Up to a minute."))] = False,
    unit: _FitUnit = None,
) -> dict[str, Any]:
    """Fit a recurrent-event (repairable-system) model to failure histories, many
    failures per system, and save it (save=false: report only). Inline times + systems or a dataset. Reports the
    growth shape β with its 90% interval (no verdict), ROCOF and MTBF with bounds; pi_nhpp each covariate's effect; imperfect
    repair the repair effectiveness, its test and each system's next failure; causes each cause's growth."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    if save and not (name or "").strip():
        raise ToolError("Give the model a name, or pass save=false to fit without saving.")
    if (times is None) == (dataset_id is None):
        raise ToolError("Give either inline `times` (with `systems`) or a `dataset_id` — exactly one.")
    if dataset_id is not None:
        dataset = datasets_service.get_dataset(db, dataset_id, uid)
        if dataset is None:
            raise ToolError("Dataset not found.")
        names = [c["name"] for c in dataset.columns]
        if not system_column or not time_column:
            raise ToolError(f"Say which columns hold the system and the time (system_column, time_column). "
                            f"Columns: {', '.join(names)}.")
        mapping = {k: v for k, v in {"i": system_column, "x": time_column, "c": censor_column,
                                     "tr": observed_to_column, "mode": cause_column, "ws": window_start_column,
                                     "we": window_end_column, "n": count_column}.items() if v}
        if count_column:
            mapping["panel"] = True
        for col in [*mapping.values(), *(covariate_columns or [])]:
            if col not in names:
                raise ToolError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(names)}.")
        if covariate_columns:
            mapping["z"] = list(covariate_columns)
        if isinstance(observed_to, list):
            raise ToolError("With dataset_id, give observed_to as one number (the end of test for every system), "
                            "or name the column with observed_to_column.")
        df = datasets_service.load_dataframe(dataset)
        if not (unit or "").strip():
            unit = _reading_unit(db, dataset, uid, time_column) or unit
    else:
        n = len(times)
        if not n:
            raise ToolError("`times` is empty.")
        cols: dict[str, list] = {"system": _per_row(systems, n, "systems") if systems is not None else ["1"] * n,
                                 "time": list(times)}
        mapping = {"i": "system", "x": "time"}
        if censored is not None:
            cols["c"] = _per_row(censored, n, "censored")
            mapping["c"] = "c"
        if observed_to is not None:
            cols["observed_to"] = (_per_row(observed_to, n, "observed_to") if isinstance(observed_to, list)
                                   else [float(observed_to)] * n)
            mapping["tr"] = "observed_to"
        if causes is not None:
            cols["cause"] = _per_row(causes, n, "causes")
            mapping["mode"] = "cause"
        if counts is not None:
            cols["count"] = _per_row(counts, n, "counts")
            mapping.update(n="count", panel=True)
        for cov, values in (covariates or {}).items():
            if cov in cols:
                raise ToolError(f"Covariate name '{cov}' clashes with a data column; rename it.")
            cols[cov] = _per_row(values, n, f"covariates['{cov}']")
        if covariates:
            mapping["z"] = list(covariates)
        df = pd.DataFrame(cols)
        dataset = None
    options = {k: v for k, v in (("baseline", baseline), ("m", memory), ("dist", dist)) if v is not None}
    spec = {"mapping": mapping, "model_id": model, "unit": (unit or "").strip(), **({"options": options} if options else {}),
            **({"windows": recurrent_models.parse_windows(windows)} if windows else {}),
            **({"record_end": float(observed_to)} if dataset is not None and observed_to is not None
               else {"record_end": recurrent_fit.dataset_record_end(dataset)}
               if dataset is not None and recurrent_fit.dataset_record_end(dataset) is not None else {})}
    if mapping.get("panel"):
        if mapping.get("tr") or mapping.get("c") or (observed_to is not None):
            raise ToolError("Counts at inspections take no censored, observed_to or end of record: each system "
                            "is watched to its last inspection.")
        spec.pop("record_end", None)
    if not save:
        payload, cache_id = recurrent_fit.fit_spec(df, spec)
        out = {"saved": False, "model": payload.get("model"), "family": payload.get("family"),
               "unit": payload.get("unit"), "n_systems": payload.get("n_systems"),
               "n_events": payload.get("n_events"), "params": payload.get("params"),
               **_recurrent_evidence(payload)}
        out.update(_software_extras(recurrent_fit.get_live(cache_id), df, spec, payload, release_costs,
                                    prediction_check))
        return out
    _cap(db, user, "models", "models")
    created = None
    try:
        recurrent_fit.fit_spec(df, spec, gof_test=False)  # checked before anything is stored
        if dataset is None:
            csv_bytes = df.to_csv(index=False).encode()
            reused = db.datasets.find_one({"checksum": storage.checksum(csv_bytes), "owner_id": uid})
            if reused is None:
                _cap(db, user, "datasets", "datasets")
            dataset = datasets_service.create_dataset(db, f"{name.strip()} (data)", csv_bytes, uid)
            created = None if reused is not None else dataset
        doc = recurrent_service.save_model(db, name.strip(), dataset, spec, uid)
    except FitError:
        if created is not None:
            datasets_service.delete_dataset(db, created.id, uid)
        raise
    r = doc.results or {}
    extras = {}
    if release_costs:
        live = recurrent_service.get_live_model(db, doc.id, [uid])
        extras = _software_extras(live, df, spec, r, release_costs, False)
    if prediction_check:
        try:
            extras["prediction_check"] = _prediction_brief(recurrent_service.prediction_check(db, doc))
        except FitError as exc:
            extras["prediction_check"] = {"reason": str(exc)}
    return {"saved": True, "model_id": doc.id, "dataset_id": dataset.id, **_recurrent_brief(doc),
            "params": r.get("params"), **_recurrent_evidence(r), **extras}


def _prediction_brief(p: dict) -> dict:
    """The prediction check's table, rounded: per model the steps predicted, its prequential log-likelihood
    and its distance below the highest, and the u- and y-plot distances with their 5% critical values."""
    keys = ("predicted", "failed", "log_likelihood", "delta", "u_distance", "u_critical", "u_side", "y_distance",
            "y_critical")
    return {"failures": p.get("failures"), "start": p.get("start"), "common_steps": p.get("common"),
            "models": [{"id": r["id"], **{k: (_sig(r[k]) if isinstance(r.get(k), float) else r.get(k)) for k in keys}}
                       for r in p.get("rows") or []]}


def _software_extras(live, df, spec: dict, payload: dict, release_costs, check: bool) -> dict:
    """The best release time and the prediction check, when asked for."""
    from backend import recurrent_software as software

    out: dict = {}
    if release_costs:
        rc = {str(k).lower(): v for k, v in release_costs.items()}
        try:
            plan = software.release_plan(live, rc.get("test"), rc.get("fix"), rc.get("field"), life=rc.get("life"),
                                         reliability=rc.get("reliability"), mission=rc.get("mission"),
                                         data_end=payload.get("end_of_observation"), per_week=rc.get("per_week"),
                                         others=(payload.get("faults") or {}).get("others"))
            out["release"] = {"time": _sig(plan["time"]), "ci": [_sig(v) for v in plan["ci"]] if plan["ci"] else None,
                              "more_testing": _sig(plan["more"]), "expected_cost": _sig(plan["cost"]),
                              "binding": plan["binding"], "near_best_band": [_sig(v) for v in plan["band"]],
                              "reliability_time": _sig(plan["reliability_time"]),
                              **({"weeks_more": _sig(plan["weeks"]["more"])} if plan["weeks"] else {}),
                              "other_models": [{"id": o["id"], "aic_difference": _sig(o["delta"]),
                                                "time": _sig(o.get("time")), "expected_cost": _sig(o.get("cost"))}
                                               for o in plan["others"]]}
        except FitError as exc:
            out["release"] = {"reason": str(exc)}
    if check:
        try:
            out["prediction_check"] = _prediction_brief(software.prediction_check(software.spec_inputs(df, spec)))
        except FitError as exc:
            out["prediction_check"] = {"reason": str(exc)}
    return out


def next_failure(
    ctx: Context,
    model_id: Annotated[str, Field(description="A saved RECURRENT model id (list kind models, model_type recurrent).")],
    age: Annotated[float, Field(ge=0, description=(
        "The system's current age (time since new, or since the start of the model's time scale), in the "
        "model's time unit."))],
    within: Annotated[Optional[list[float]], Field(max_length=50, description=(
        "Times ahead to give the chance of at least one failure within (e.g. the time to the next service)."))] = None,
    quantiles: Annotated[Optional[list[float]], Field(max_length=20, description=(
        "Quantiles of the time to the next failure, each in (0, 1); default 0.1, 0.5, 0.9."))] = None,
) -> dict[str, Any]:
    """A repairable system's next failure from a saved recurrent model at its age: the failure
    intensity and MTBF now, the mean and quantiles of the time to the next failure, and the chance of a failure
    within each time ahead. Exact; a fitted model adds 90% one-sided bounds on the safe side.
    An imperfect-repair model answers for a system that has run `age` since new."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    doc = recurrent_service.get_model(db, model_id, owners)
    if doc is None:
        raise ToolError("Recurrent model not found — analyse next_failure needs a recurrent "
                        "(repairable-system) model id from list kind models (model_type recurrent).")
    live = recurrent_service.get_live_model(db, model_id, owners)
    out = recurrent_fit.next_failure(live, age, within=within, quantiles=quantiles)
    return {**out, "unit": (doc.results or {}).get("unit", ""), "model": (doc.results or {}).get("model"),
            "model_id": doc.id, "url": _url(f"/models/recurrent/{doc.id}")}


def compare_groups(
    ctx: Context,
    dataset_id: _FitDataset = None,
    time_column: _FitTimeCol = None,
    time_right_column: Annotated[Optional[str], Field(description=(
        "Failures found at inspections: the column of the age each unit was found failed (blank = still running), "
        "with time_column the age it was last seen working. The dataset's own unless named; \"\" for none."))] = None,
    group_column: Annotated[Optional[str], Field(description="Dataset column to split by (supplier, site, design "
                                                            "revision…); required with dataset_id.")] = None,
    censor_column: Annotated[Optional[str], Field(description="Dataset column of censoring flags: 0 = failed, "
                                                              "1 = still running (right-censored only: these "
                                                              "tests don't take -1).")] = None,
    count_column: _FitCountCol = None,
    cause_column: Annotated[Optional[str], Field(description="Optional dataset column naming each failure's "
                                                             "mode: adds Gray's test per mode (competing "
                                                             "risks).")] = None,
    trunc_left_column: _FitTruncLeftCol = None,
    data: _FitData = None,
    group: Annotated[Optional[list[str]], Field(description="Inline: the group label of each time in `data`.")] = None,
    censored: Annotated[Optional[list[int]], Field(description="Inline: 0 = failed, 1 = still running, per time "
                                                               "in `data` (right-censored only: these tests "
                                                               "don't take -1).")] = None,
    counts: _FitCounts = None,
    trunc_left: _FitTruncLeft = None,
    cause: Annotated[Optional[list[Optional[str]]], Field(description="Inline: each failure's mode (null for a "
                                                                      "unit still running), for Gray's "
                                                                      "test.")] = None,
    c_invert: Annotated[bool, Field(description=(
        "True when the censoring flags use the opposite convention (1 = failed, 0 = running); Reliafy flips "
        "them before the tests."))] = False,
    c_map: Annotated[Optional[dict[str, int]], Field(description=(
        "A status column of words: what each means, 0 = failed, 1 = still running ({\"Failed\": 0, "
        "\"Removed, OK\": 1}). Without it, words are read by their meaning where they can be."))] = None,
    all_failed: Annotated[bool, Field(description=(
        "With dataset_id and no censor_column: every row really failed. Otherwise a status column the "
        "dataset has is read, so units still running aren't counted as failures."))] = False,
    groups: Annotated[Optional[list[str]], Field(description="Only these groups, in this order (default: "
                                                             "all, at most 12).")] = None,
    reference: Annotated[Optional[str], Field(description="Group the RMST differences are measured from "
                                                          "(default: the first).")] = None,
    tau: Annotated[Optional[float], Field(gt=0, description="Horizon for the restricted mean survival time "
                                                            "(default and most: the shortest group's longest "
                                                            "time; a longer one is capped there).")] = None,
    unit: _FitUnit = None,
    include_curves: Annotated[bool, Field(description="Return each group's Kaplan–Meier curve too.")] = False,
) -> dict[str, Any]:
    """Is A better than B? Split life data by a column (or a group per time) and compare
    without fitting: the log-rank test (and Gehan-Wilcoxon, Tarone-Ware), each group's restricted mean life to
    tau with 90% CIs and the difference from the reference, Gray's test per failure mode, and a one-line numeric summary.
    Right-censored (0 = failed, 1 = still running; c_invert flips) or, from a dataset, failures found between two
    inspections: those give the Turnbull curve and its tests, and no restricted mean life. Units first watched late count from then
    (trunc_left). From a dataset, its reading's count and entry-age columns are used unless named ("" for none)."""
    user, db = _auth._caller(ctx), _db()
    if (data is None) == (dataset_id is None):
        raise ToolError("Give either inline `data` (with `group`) or a `dataset_id` — exactly one.")
    url = None
    if data is not None:
        stray = [k for k, v in (("time_column", time_column), ("time_right_column", time_right_column),
                                ("group_column", group_column), ("censor_column", censor_column), ("count_column", count_column),
                                ("cause_column", cause_column), ("trunc_left_column", trunc_left_column)) if v]
        if stray:
            raise ToolError(f"{', '.join(stray)} only appl{'ies' if len(stray) == 1 else 'y'} with dataset_id.")
        if not data:
            raise ToolError("`data` is empty.")
        cols: dict[str, list] = {"x": list(data)}
        for key, values, label in (("g", group, "group"), ("c", censored, "censored"), ("n", counts, "counts"),
                                   ("e", cause, "cause"),
                                   ("tl", None if trunc_left is None else _per_row(trunc_left, len(data), "trunc_left"),
                                    "trunc_left")):
            if values is not None:
                if len(values) != len(data):
                    raise ToolError(f"`{label}` must have one entry per time in `data` ({len(data)}).")
                cols[key] = list(values)
        if "g" not in cols:
            raise ToolError("Give `group`: the group label of each time in `data`.")
        df = pd.DataFrame(cols)
        time_column, group_column = "x", "g"
        censor_column = "c" if censored is not None else None
        count_column = "n" if counts is not None else None
        cause_column = "e" if cause is not None else None
        trunc_left_column = "tl" if trunc_left is not None else None
        label = None
    else:
        stray = [k for k, v in (("group", group), ("censored", censored), ("counts", counts), ("cause", cause),
                             ("trunc_left", trunc_left))
                 if v is not None]
        if stray:
            raise ToolError(f"{', '.join(stray)} only appl{'ies' if len(stray) == 1 else 'y'} with inline data.")
        dataset = datasets_service.get_dataset(db, dataset_id, _auth._owners(user["uid"]))
        if dataset is None:
            raise ToolError("Dataset not found.")
        names = [c["name"] for c in dataset.columns]
        if not time_column or not group_column:
            raise ToolError("Say which column holds the times (time_column) and which to split by "
                            f"(group_column). Columns: {', '.join(names)}.")
        df = datasets_service.load_dataframe(dataset)
        label = group_column
        url = _url(f"/data/{dataset.id}?compare={quote(group_column)}")
    if data is None:
        reading, _ = dataset_reading.for_dataset_db(db, dataset, _auth._owners(user["uid"]))
        prepared = compare_groups_service.from_dataset(
            df, reading, time_column=time_column, group_column=group_column, time_right_column=time_right_column,
            censor_column=censor_column, count_column=count_column, cause_column=cause_column,
            entry_column=trunc_left_column, c_invert=c_invert, c_map=c_map, all_failed=all_failed)
    else:
        prepared = compare_groups_service.prepare(
            df, time_column=time_column, group_column=group_column, censor_column=censor_column,
            count_column=count_column, cause_column=cause_column, entry_column=trunc_left_column, c_invert=c_invert,
            c_map=c_map,
            # Errors name the arguments, not the frame's columns (#211).
            names={"c": "`censored`", "n": "`counts`", "e": "`cause`", "tl": "`trunc_left`"})
    result = compare_groups_service.compare_groups(
        prepared, groups=groups, reference=reference, tau=tau, unit=unit, group_column=label)
    verdict = result["verdict"]
    out = {"verdict": verdict["text"], "significant": verdict["significant"], "longest_lasting": verdict["better"],
           **{k: v for k, v in compare_groups_service.lean(result, include_curves).items() if k != "verdict"}}
    if url:
        out["url"] = url
    return out
