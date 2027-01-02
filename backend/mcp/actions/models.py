"""list kind models and get kind model, for every type of saved model.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.optional import noted
from backend import competing_risks
from backend import correlated_lives
from backend import fitting
from backend.fitting import FitError
from backend.services import joint as joint_service
from backend.services import models as models_service
from backend.services import regression_diagnostics as checks_service
from backend.services import recurrent as recurrent_service

from backend.mcp.context import _db

from backend.mcp.actions.degradation import _degradation_brief, _degradation_report
from backend.mcp.actions.joint import _joint_brief, _joint_report
from backend.mcp.actions.model_summaries import (
    _MORE_MODEL_KEYS, _correlated_summary, _cr_summary, _fit_failure_warning, _life_brief, _live_metrics,
    _recurrent_brief, _recurrent_evidence, _saved_life,
)
from backend.mcp.actions.recurrent import _projection_brief
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

def list_models(
    ctx: Context,
    kind: Annotated[Literal["all", "life", "recurrent", "joint", "degradation"], Field(
        description="all (default); life = life distributions (for reliability_at, the calculators and RBD "
                    "blocks); recurrent = repairable-system (event history) models; joint = condition-based "
                    "risk models (readings and failures); degradation = readings to a threshold.")] = "all",
) -> dict[str, Any]:
    """Saved models: id, name, kind, distribution, fitted params, time unit (model_type: life or recurrent).
    Call before referring to a model by id."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    out: dict[str, Any] = {}
    if kind in ("all", "life"):
        out["life_models"] = [_life_brief(m) for m in models_service.list_models(db, owners)]
    if kind == "all":
        # Several lives of one unit joined by a copula: not one life, so never a block or a calculator's model.
        corr = models_service.list_models(db, owners, kinds=(correlated_lives.KIND,))
        if corr:
            out["correlated_lives_models"] = [_life_brief(m) for m in corr]
    if kind in ("all", "recurrent"):
        out["recurrent_models"] = [_recurrent_brief(d) for d in recurrent_service.list_models(db, owners)]
    if kind in ("all", "joint"):
        out["joint_models"] = [_joint_brief(m) for m in joint_service.list_models(db, owners)]
    if kind in ("all", "degradation"):
        from backend.services import degradation as degradation_service

        out["degradation_models"] = [_degradation_brief(d) for d in degradation_service.list_models(db, owners)]
    return out


def get_model(
    ctx: Context,
    model_id: Annotated[str, Field(description="A model id from list kind models.")],
    contour: Annotated[Optional[bool], Field(description=(
        "True: a two-parameter distribution adds `contour`, its 90% joint likelihood-ratio region: the "
        "boundary's points over the two parameters, each one's least and greatest value in it, and the method "
        "(available false, with the reason, for other models)."))] = None,
) -> dict[str, Any]:
    """A saved model in full, life or recurrent. Life: parameters with 90% CIs, goodness of fit, metrics and
    `life` (B1–B50 and MTTF with one-sided 90% lower bounds); regression models add `validation` (Harrell's C,
    Brier score, time-dependent AUC) and `diagnostics` (the proportional-hazards test with a plain reading;
    Cox PH: robust errors, ties, strata); by failure mode (competing_risks): each mode's share with 90%
    intervals, Gray's test, each mode's own Weibull and the life if each mode were eliminated. Recurrent: the growth shape β with its 90% interval and what it means (no verdict), ROCOF and MTBF with bounds,
    the demonstrated MTBF's lower bound, trend and goodness-of-fit tests, systems_vs_model, and where they
    apply covariate_effects, repair_effectiveness, repair_test, next_failure_by_system and by_cause."""
    user, db = _auth._caller(ctx), _db()
    owners = _auth._owners(user["uid"])
    m = models_service.get_model(db, model_id, owners)
    if m is not None and m.kind == joint_service.KIND:
        return {**_joint_brief(m), **_joint_report(m.results or {})}
    if m is not None and m.kind == "competing_risks":
        # One saved before the 90% rule and the counts by the horizon is refitted from its data.
        out = {**_life_brief(m), **_cr_summary(competing_risks.refreshed(db, m))}
        out.pop("params", None)
        if (m.spec or {}).get("notes"):
            out["notes"] = m.spec["notes"]
        return out
    if m is not None and m.kind == correlated_lives.KIND:
        return {**_life_brief(m), **_correlated_summary(models_service.public_results(m))}
    if m is not None:
        r = models_service.public_results(m)
        metrics = r.get("metrics")
        if not metrics and m.kind in ("distribution", fitting.more_models.FLEXIBLE_KIND):
            try:
                metrics = _live_metrics(models_service._live_cache_id(db, m.id, owners))
            except Exception:  # noqa: BLE001 - metrics are a convenience
                noted("mcp.actions.models.get_model")
                metrics = None
        out = {**_life_brief(m), "params": r.get("params", []), "gof": {g["id"]: g["value"] for g in r.get("gof") or []},
               "metrics": metrics}
        life = _saved_life(db, m, r, owners)
        if life:
            out["life"] = life
        for key in ("coefficients", "extra_params", "randomness", "options", "warnings", "tvc",
                    *_MORE_MODEL_KEYS):
            if r.get(key):
                out[key] = r[key]
        if (r.get("functions") or {}).get("covariates"):
            out["covariates"] = r["functions"]["covariates"]
        if m.kind == "regression":
            out["validation"] = models_service.ensure_validation(db, m)
            # #61: does the model's assumption hold?
            out["diagnostics"] = checks_service.ensure_diagnostics(db, m)
        # #265: interval scale, regression life metrics and covariate units.
        for key in ("ci_note", "metrics_note", "covariate_units"):
            if r.get(key):
                out[key] = r[key]
        if m.kind == "regression" and not out.get("metrics"):
            at_means = models_service.metrics_at_covariate_means(db, m, owners)
            if at_means is not None:
                out["at_covariate_means"] = at_means
        if (m.spec or {}).get("notes"):
            out["notes"] = m.spec["notes"]
        for key in ("maximum", "gof_note"):
            if r.get(key):
                out[key] = r[key]
        no_max = r.get("no_finite_maximum")
        if no_max:
            # #230: lead with it, as the fit tools do.
            out = {"fit_ok": False, "maximum": "no finite maximum",
                   "warning": f"{no_max['message']} {no_max['suggestion']}", **out}
        elif r.get("fit_ok") is False or r.get("fit_warning"):
            # Lead with it, as the fit tools do.
            out = {"fit_ok": False, "warning": _fit_failure_warning(r.get("fit_warning")), **out}
        if contour:
            out["contour"] = _model_contour(db, m, owners)
        return out
    doc = recurrent_service.get_model(db, model_id, owners)
    if doc is not None:
        doc = recurrent_service.ensure_diagnostics(db, doc)  # #81: bounds and tests for older saves
        doc = recurrent_service.current_results(db, doc)  # 90% intervals and today's verdicts, on read
        r = doc.results or {}
        out = {**_recurrent_brief(doc), "params": r.get("params"), **_recurrent_evidence(r)}
        if r.get("projection"):
            out["growth_projection"] = _projection_brief(r["projection"],
                                                         recurrent_service.saved_model_kind(doc))
        if (doc.spec or {}).get("notes"):
            out["notes"] = doc.spec["notes"]
        return out
    from backend.services import degradation as degradation_service

    deg = degradation_service.get_model(db, model_id, owners)
    if deg is not None:
        return {**_degradation_brief(deg),
                **_degradation_report(degradation_service.current_results(db, deg, owners) or {})}
    raise ToolError("Model not found.")


def _model_contour(db, m, owners) -> dict[str, Any]:
    """get model's ``contour``: the 90% joint region of a saved two-parameter distribution (its boundary, not
    the Diagnostics chart's grid), or why there's none."""
    from backend import likelihood_contour

    if m.kind != "distribution" or (m.results or {}).get("no_finite_maximum"):
        return likelihood_contour._refusal(likelihood_contour.NOT_TWO)
    try:
        entry = models_service.live_entry_with_data(db, m.id, owners) or {}
    except (models_service.ModelNotFound, FitError):
        entry = {}
    return likelihood_contour.brief(likelihood_contour.contour(entry.get("model")))
