"""What a saved model's listing and a fit's answer carry: the briefs and summaries for life,
repairable, competing-risks, two-clock and correlated models.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import re
from typing import Any

from backend.optional import noted
from backend import correlated_lives
from backend import fitting
from backend import life_bounds
from backend import two_clocks
from backend.services import models as models_service
from backend.services import samples as samples_service

from backend.mcp.context import _url

from backend.mcp.actions._shared import _plain_params, _sig


def _life_brief(m) -> dict:
    r = m.results or {}
    return {
        "id": m.id,
        "name": m.name,
        "kind": m.kind,
        "distribution": r.get("distribution", m.distribution_id),
        "distribution_id": r.get("distribution_id") or m.distribution_id,
        "params": _plain_params(r),
        "n": r.get("n"),
        "unit": r.get("unit") or (m.spec or {}).get("unit", ""),
        "is_sample": samples_service.is_sample(m.owner_id),
        "created_at": m.created_at.isoformat(),
        "url": _url(f"/models/m/{m.id}"),
        # #230: a fit whose numbers aren't estimates is flagged in the list too.
        **({"maximum": "no finite maximum"} if r.get("no_finite_maximum") else {}),
    }


def _recurrent_brief(doc) -> dict:
    r = doc.results or {}
    return {
        "id": doc.id,
        "name": doc.name,
        "kind": "recurrent",
        "model": (r.get("model") or {}).get("name"),
        "family": r.get("family", "nhpp"),
        "beta": r.get("beta"),
        "n_systems": r.get("n_systems"),
        "n_events": r.get("n_events"),
        "unit": r.get("unit", ""),
        "is_sample": samples_service.is_sample(doc.owner_id),
        "created_at": doc.created_at.isoformat(),
        "url": _url(f"/models/recurrent/{doc.id}"),
    }


_RESIDUAL_SYSTEMS = 10  # get kind model lists this many systems, most excess failures first


def _recurrent_evidence(r: dict) -> dict:
    """A recurrent model's evidence (#81): the growth shape with its interval and
    what its no-trend value means (no verdict: the analyst decides), the ROCOF and instantaneous MTBF at
    the end of observation with their intervals (90% two-sided; ``ci_level``
    says the level, 95% for a fit saved before the rule), the demonstrated MTBF's 90% lower
    bound, both trend tests, the goodness of fit (AIC/BIC and the Cramér-von
    Mises test) and the systems failing most above the model."""
    out: dict[str, Any] = {}
    level = float(r.get("ci_level") or 0.95)
    out["ci_level"] = level
    basis = r.get("growth_basis")
    if basis:
        sym = f"{basis.get('symbol', 'β')} ({basis.get('what')})"
        if basis.get("ci"):
            lo, hi = basis["ci"]
            reading = (f"{sym} = {basis['estimate']:.4g}, {level:.0%} interval [{lo:.4g}, {hi:.4g}]")
        else:
            reading = (f"{sym} = {basis['estimate']:.4g} (no interval: built from parameters or the "
                       "information matrix is singular)")
        nt = basis["no_trend"]
        reading += (f". Above {nt:g} failures come faster as time goes on; below {nt:g}, slower. "
                    "Report the evidence; the analyst judges it")
        out["growth_basis"] = reading
    if r.get("beta_ci"):
        out["beta_ci"] = [_sig(v) for v in r["beta_ci"]]
    if r.get("end_of_observation") is not None:
        out["end_of_observation"] = _sig(r["end_of_observation"])
    term = r.get("termination")
    if term:
        out["record_ends"] = ("time-terminated (an end of test or end of record was given)"
                              if term["kind"] == "time" else "failure-terminated: each system ends at its last failure")
        ends = term.get("ends") or []
        if 1 < len(ends) <= 3:  # each system's own end, so a record cut short is seen
            out["record_ends"] += "; " + "; ".join(
                f"{', '.join(g['systems']) if len(g['systems']) <= 2 else str(len(g['systems'])) + ' systems'} "
                f"to {_sig(g['end'])}" for g in ends)
    if r.get("subset"):
        out["fitted_systems"] = r["subset"]
    out["rocof"] = _sig(r.get("rocof"))
    if r.get("rocof_ci"):
        out["rocof_ci"] = [_sig(v) for v in r["rocof_ci"]]
    out["mtbf"] = _sig(r.get("mtbf"))
    if r.get("mtbf_ci"):
        out["mtbf_ci"] = [_sig(v) for v in r["mtbf_ci"]]
    dm = r.get("demonstrated_mtbf")
    if dm:
        method = "Crow's exact bound (MIL-HDBK-189C)" if dm.get("method") == "crow" else "Wald bound"
        out["demonstrated_mtbf"] = {
            "mtbf": _sig(dm.get("mtbf")), "lower_bound": _sig(dm.get("lower")),
            "confidence": dm.get("confidence"), "at": _sig(dm.get("at")), "method": method}
    if r.get("trend_tests"):
        out["trend_tests"] = [{k: (_sig(v) if isinstance(v, float) else v) for k, v in t.items()
                               if k in ("test", "statistic", "p_value", "dof")}
                              for t in r["trend_tests"]]
        out["trend_tests_note"] = ("Null: a constant failure rate. A p-value is how often a pattern this strong "
                                   "arises by chance with no trend.")
    out["gof"] = {g["id"]: _sig(g["value"]) for g in r.get("gof") or []}
    cvm = r.get("gof_test")
    if cvm:
        out["gof_test"] = {k: (_sig(v) if isinstance(v, float) else v) for k, v in cvm.items() if k != "null"}
    rows = r.get("system_residuals")
    if rows:
        out["systems_vs_model"] = [
            {"system": row["system"], "failures": _sig(row["failures"]), "expected": _sig(row["expected"])}
            for row in rows[:_RESIDUAL_SYSTEMS]]
    if r.get("faults"):
        out["faults"] = _faults_evidence(r["faults"])
    out.update(_recurrent_extras(r))
    return out


def _faults_evidence(f: dict) -> dict:
    """A software growth model's faults: the total and those left, each with
    its 90% two-sided interval, and the testing that finds 95% of them."""
    if not f.get("finite"):
        return {"reason": f.get("reason")}
    to = f.get("to_share") or {}
    sig_all = lambda v: [_sig(x) for x in v] if v else None  # noqa: E731
    return {"found": _sig(f.get("found")), "total": _sig(f.get("total")), "total_ci": sig_all(f.get("total_ci")),
            "remaining": _sig(f.get("remaining")), "remaining_ci": sig_all(f.get("remaining_ci")),
            "share_found": _sig(f.get("share_found")), "at": _sig(f.get("at")),
            "time_to_95pct_found": _sig(to.get("at")), "time_to_95pct_ci": sig_all(to.get("ci")),
            "more_testing_to_95pct": _sig(to.get("more")), "per_system": f.get("per_system"),
            **({"other_models": [{"id": o["id"], "aic_difference": _sig(o["delta"]), "remaining": _sig(o.get("remaining")),
                                  "time_to_95pct_found": _sig(o.get("found_by"))}
                                 for o in f["others"] if o.get("params")]} if f.get("others") else {})}


_CAUSES_LISTED = 12
_UNITS_LISTED = 10


def _recurrent_extras(r: dict) -> dict:
    """#65: what a covariate, imperfect-repair, gapped or cause-marked fit
    adds — each covariate's rate ratio in words, the repair effectiveness
    and the repair tests, each system's next failure, the
    observation gaps and the growth of each cause."""
    out: dict[str, Any] = {}
    if r.get("fit_warning"):
        out["fit_warning"] = r["fit_warning"]
    if r.get("rates_at"):
        out["rates_at"] = r["rates_at"]
    if r.get("baseline"):
        out["baseline"] = r["baseline"].get("name")
    if r.get("coefficients"):
        out["covariate_effects"] = [
            {"covariate": c["name"], "rate_ratio": _sig(c.get("ratio")),
             "rate_ratio_ci": [_sig(v) for v in c["ratio_ci"]] if c.get("ratio_ci") else None,
             "effect": c.get("effect"), "reading": c.get("reading")}
            for c in r["coefficients"]]
        out["covariates"] = r.get("covariates")
    rest = r.get("restoration")
    if rest:
        out["repair_effectiveness"] = {
            "parameter": rest.get("parameter"), "value": _sig(rest.get("value")),
            "effectiveness": _sig(rest.get("effectiveness")),
            "effectiveness_ci": [_sig(v) for v in rest["effectiveness_ci"]] if rest.get("effectiveness_ci") else None,
            "reading": rest.get("sentence"), "scale": rest.get("scale")}
    rt = r.get("repair_test")
    if rt:
        out["repair_test"] = {"level": rt.get("level"),
                              **{k: {"p_value": _sig(rt[k]["p_value"]), "rejected": rt[k]["rejected"]}
                                 for k in ("perfect", "minimal") if rt.get(k)}}
    nf = r.get("next_failure")
    if nf and nf.get("units"):
        out["next_failure_by_system"] = [
            {"system": u["system"], "failures": u["failures"], "age": _sig(u["age"]),
             "median_time_to_next": _sig(u.get("median")), "time_to_10pct_chance": _sig(u.get("b10"))}
            for u in nf["units"][:_UNITS_LISTED]]
    if r.get("windows"):
        out["observation_gaps"] = r["windows"]
    ren = r.get("renewal")
    if ren:
        out["renewal"] = {"distribution": ren.get("dist"), "mean_time_between_failures": _sig(ren.get("mean_gap")),
                          "mean_time_between_failures_lower_90_one_sided": _sig(ren.get("mean_gap_lower")),
                          "reading": ren.get("sentence")}
    sel = r.get("selection")
    if sel:
        out["fit_best"] = {
            "criterion": sel.get("criterion"), "note": sel.get("note"),
            "ranking": [{"model": c["name"], "k": c["k"], "aic": _sig(c["aic"]), "bic": _sig(c.get("bic")),
                         "delta_aic": _sig(c["delta"]),
                         **({"faults_left": _sig(c["faults_left"]), "found_95pct_by": _sig(c.get("faults_found_by"))}
                            if c.get("faults_left") is not None else {})} for c in sel.get("candidates") or []],
            "failed": [{"model": f["name"], "reason": f["reason"]} for f in sel.get("failed") or []],
            "left_out": [{"model": f["name"], "reason": f["reason"]} for f in sel.get("left_out") or []]}
    bc = r.get("by_cause")
    if bc:
        if bc.get("causes"):
            out["by_cause"] = [
                {"cause": c["label"], "failures": c["failures"], "share": _sig(c["share"]),
                 **({"beta": _sig(c["fit"]["beta"]),
                     "beta_ci": [_sig(v) for v in c["fit"]["beta_ci"]] if c["fit"].get("beta_ci") else None} if c.get("fit") else {})}
                for c in bc["causes"][:_CAUSES_LISTED]]
        elif bc.get("reason"):
            out["by_cause_note"] = bc["reason"]
    return out


def _live_metrics(cache_id: str | None) -> dict | None:
    """Median / MTTF / B10 from a live fitted model, when it has them."""
    entry = fitting._MODEL_STORE.get(cache_id) if cache_id else None
    if not entry or entry.get("model") is None:
        return None
    try:
        return fitting._life_metrics(entry["model"])
    except Exception:  # noqa: BLE001 - regression models etc. have no plain metrics
        noted("mcp.actions.model_summaries._live_metrics")
        return None


def _saved_life(db, m, results: dict, owners) -> dict | None:
    """A saved life distribution's B-lives and MTTF with their 90% lower
    bounds (#288): as stored with the fit, or for one saved before, from the
    live model. None for another kind or a fit that didn't converge."""
    if m.kind not in ("distribution", "nonparametric", fitting.more_models.FLEXIBLE_KIND) \
            or results.get("no_finite_maximum") \
            or results.get("fit_warning"):
        return None
    if results.get("life"):
        return results["life"]
    try:
        entry = fitting._MODEL_STORE.get(models_service._live_cache_id(db, m.id, owners)) or {}
    except Exception:  # noqa: BLE001 - B-lives are a convenience
        noted("mcp.actions.model_summaries._saved_life")
        return None
    return life_bounds.life_for(entry.get("model"))


def _fit_lead(summary: dict) -> dict:
    """The keys of a fit summary that must come first in the response."""
    lead = ["fit_ok", "warning", "warnings"]
    if summary.get("maximum") == "no finite maximum":  # #230: say it first
        lead.insert(1, "maximum")
    return {k: summary[k] for k in lead if k in summary}


def _fit_failure_warning(fit_warning: str | None) -> str:
    """The single "didn't converge" warning for MCP callers: SurPyval's reason
    without its Python-API advice (``init`` in ``fit()``), plus what an agent
    can actually do about it."""
    reason = re.sub(r"\s*The parameters below came back from a fit.*$", "", (fit_warning or "").strip(),
                    flags=re.S)
    sentences = [s for s in re.split(r"(?<=[.;])\s+", reason) if s and "init" not in s and "fit()" not in s]
    reason = " ".join(sentences).rstrip(" ;")
    return ("The fit did NOT converge — the parameters and metrics below are not a valid result; don't quote "
            "them." + (f" Optimiser: {reason}" if reason else "") + " Try rescaling the times (e.g. a "
            "larger unit), checking for extreme or mistyped values, or another distribution.")


def _cr_summary(result: dict) -> dict:
    """A fit by failure mode (#177) for an agent: each mode's share of the
    failures and of the units by the horizon (with its interval, 90% two-sided;
    ``ci_level`` says the level, 95% for a fit saved before the rule), which
    mode leads when, the reading, Gray's test and any regression — without
    the plotting curves. Without a per-mode band (SurPyval gives none for
    one mode's incidence) ``ci`` is left out and ``how`` says so."""
    bounded = result.get("mode_bounds", True)
    level = float(result.get("ci_level") or 0.95)
    pct = f"{level:.0%}"
    out = {
        "ci_level": level,
        "distribution": result.get("distribution"),
        "distribution_id": result.get("distribution_id"),
        "kind": "competing_risks",
        "n": result.get("n"),
        "unit": result.get("unit", ""),
        "failed": result.get("failed"),
        "still_running": result.get("running"),
        "horizon": result.get("horizon"),
        "failure_modes": [{
            "mode": k["name"], "failures": k["failures"],
            **({"failures_by_horizon": k["failures_by"]} if k.get("failures_by") is not None else {}),
            "share_of_failures_by_horizon": k.get("share"),
            "units_failed_from_it_by_horizon": (k.get("at") or {}).get("cif"),
            **({"ci": [(k.get("at") or {}).get("lower"), (k.get("at") or {}).get("upper")]} if bounded else {}),
        } for k in result.get("causes") or []],
        "leads": result.get("leads"),
        "reading": result.get("reading"),
        "how": ("Non-parametric cumulative incidence (Aalen-Johansen)"
                + (f" with Aalen's {pct} pointwise bounds" if bounded else "")
                + ": the chance of failing from each mode by the horizon while the other modes still act. The "
                "modes add up to the all-cause failure probability"
                + ("." if bounded else f", which has Kaplan-Meier {pct} bounds; a single mode's incidence comes "
                   "without an interval.")),
    }
    if result.get("own_lives"):
        # Each mode's own Weibull: the life if it were the only mode (the others' failures as running).
        out["life_by_mode"] = [
            {k: e.get(k) for k in ("cause", "failures", "params", "b_life", "lower", "reason")
             if e.get(k) is not None} | {"distribution": "Weibull", "quantity": "B10", "bound": "90% one-sided lower"}
            for e in result["own_lives"]]
    if result.get("eliminated"):
        # Life if each mode were eliminated: a Weibull on the other modes' failures, this one's as running.
        out["if_mode_eliminated"] = [
            {k: e.get(k) for k in ("cause", "remaining", "failures", "alpha", "beta", "b_life", "lower", "gain",
                                   "gain_reason", "reason")
             if e.get(k) is not None} | {"quantity": "B10", "bound": "90% one-sided lower"}
            for e in result["eliminated"]]
        now = result.get("eliminated_now") or {}
        if now:
            # Every mode on the same basis (a Weibull to all failures): each gain is read against it.
            out["life_as_now"] = {k: now.get(k) for k in ("failures", "alpha", "beta", "b_life", "lower", "reason")
                                  if now.get(k) is not None} | {"quantity": "B10", "bound": "90% one-sided lower"}
    for key in ("gray", "regression"):
        if result.get(key):
            out[key] = result[key]
    return out


# What the models of #179 / #63 add (more_models): the full coefficient
# table, the coefficient intervals' method where it isn't Wald, the shared
# frailty and the Royston-Parmar spline.
_MORE_MODEL_KEYS = ("coef_table", "ci_method", "frailty", "semi_parametric", "spline", "cure", "ratio_labels")


def _two_clock_summary(result: dict) -> dict:
    """A fit on two clocks for an agent: k (what one unit of the second clock is worth on the first) and the
    parameters with 90% intervals, the test that the second clock matters, and the life at the fleet's low,
    typical and high rates."""
    at = result.get("at_rate") or {}
    words = result.get("clocks") or {}
    return {
        **({"warnings": result["warnings"]} if result.get("warnings") else {}),
        "kind": result.get("kind"), "distribution": result.get("distribution"),
        "distribution_id": result.get("distribution_id"), "unit": result.get("unit", ""),
        "second_clock_unit": result.get("second_unit") or two_clocks.LEGACY_UNIT, "n": result.get("n"),
        "answer": result.get("headline"), "params": result.get("params", []), "k_test": result.get("k_test"),
        "fleet_rates": result.get("rates"), "at_rates": result.get("rate_table"),
        "at_typical_rate": {"rate": at.get("rate"), "rate_words": at.get("rate_words"),
                            "b_lives": (at.get("life") or {}).get("b_lives"),
                            "mean_life": ((at.get("life") or {}).get("mttf") or {}).get("value")} if at else None,
        "use": f"Pass usage_rate ({words.get('rate_unit') or 'second clock per first-clock unit'}) to analyse "
               "reliability_at, or on an RBD block's model.",
    }


def _correlated_summary(result: dict) -> dict:
    """A correlated-lives fit for an agent: each life's distribution with 90% two-sided parameter
    intervals and B-lives (90% one-sided lower bounds), the copula's parameters with 90% two-sided
    intervals and Kendall's tau, and the joint reliability rows (90% one-sided lower bound) with
    each life's own reliability and their product."""
    ok = result.get("fit_ok") is not False
    out: dict[str, Any] = {} if ok else {"fit_ok": False, "warning": result.get("fit_warning")}
    out.update({
        "distribution": result.get("distribution"), "distribution_id": result.get("distribution_id"),
        "kind": result.get("kind"), "n": result.get("n"), "unit": result.get("unit", ""),
        "lives": [{k: life.get(k) for k in ("column", "status_column", "failures", "running", "distribution_id",
                                            "params")}
                  | ({"b_lives": life["life"]["b_lives"]} if life.get("life") else {})
                  for life in result.get("lives") or []],
        "copula": {k: v for k, v in (result.get("copula") or {}).items() if k != "method"},
        "joint_reliability": result.get("joint"),
        "gof": {g["id"]: g["value"] for g in result.get("gof") or []},
        "method": (result.get("copula") or {}).get("method"),
    })
    for key in ("comparison", "warnings", "options"):
        if result.get(key):
            out[key] = result[key]
    return out


def _fit_summary(result: dict) -> dict:
    """The parts of a fit payload worth handing to a model (no plot arrays).

    A fit the optimiser reported as failed leads with ``fit_ok: false`` and
    the warning, ahead of the numbers, so they aren't quoted as a result."""
    if result.get("kind") == "competing_risks":
        return _cr_summary(result)
    if result.get("kind") == two_clocks.KIND:
        return _two_clock_summary(result)
    if result.get("kind") == correlated_lives.KIND:
        return _correlated_summary(result)
    no_max = result.get("no_finite_maximum")  # #230: SurPyval 0.23 says so
    failed = bool(no_max) or result.get("fit_ok") is False or bool(result.get("fit_warning"))
    metrics = None if failed else (
        result.get("metrics") or _live_metrics((result.get("functions") or {}).get("model_id")))
    lead: dict[str, Any] = {}
    if no_max:
        lead = {"fit_ok": False, "maximum": "no finite maximum",
                "warning": f"{no_max['message']} {no_max['suggestion']} Don't quote the parameters "
                           "or metrics below as a result."}
    elif failed:
        lead = {"fit_ok": False, "warning": _fit_failure_warning(result.get("fit_warning"))}
    if result.get("warnings"):
        lead["warnings"] = result["warnings"]
    out = {
        **lead,
        "distribution": result.get("distribution"),
        "distribution_id": result.get("distribution_id"),
        "kind": result.get("kind"),
        "n": result.get("n"),
        "unit": result.get("unit", ""),
        "params": result.get("params", []),
        "gof": {g["id"]: g["value"] for g in result.get("gof") or []},
        "metrics": metrics,
    }
    if result.get("maximum") and "maximum" not in out:
        out["maximum"] = result["maximum"]
    if result.get("mpp"):
        out["mpp"] = result["mpp"]  # the plotting position and regression direction of a probability-plot fit
    if result.get("gof_test"):
        # Anderson-Darling with its bootstrap p-value: whether the distribution fits at all (AIC only ranks).
        out["gof_test"] = {k: v for k, v in result["gof_test"].items() if k != "meaning"}
    if result.get("life") and not failed:
        # #288: B1/B5/B10/B50 and MTTF with 90% one-sided lower bounds.
        out["life"] = result["life"]
    if no_max:
        out["metrics_omitted"] = "The fit has no finite maximum, so no life metrics are given."
    elif failed:
        # #215: a median of 7.7e19 from a fit that didn't converge isn't a result.
        out["metrics_omitted"] = "The fit didn't converge, so no life metrics are given."
    for key in ("extra_params", "coefficients", "randomness", "options", "validation", "diagnostics",
                "gof_note", "mixture_summary", "tvc", *_MORE_MODEL_KEYS):
        if result.get(key):
            out[key] = result[key]
    # #265: how the parameter intervals are taken; why a regression model has
    # no single median / B10 / MTTF, and those at the covariate means; units.
    for key in ("ci_note", "metrics_note", "covariate_units"):
        if result.get(key):
            out[key] = result[key]
    if result.get("at_covariate_means") and not no_max and not failed:
        out["at_covariate_means"] = result["at_covariate_means"]
    if result.get("selection"):
        out["selection"] = result["selection"]
        if result["selection"].get("summary"):
            # #236: which criterion decided between a mixture and the singles, in words.
            out["selection_summary"] = result["selection"]["summary"]
    return out
