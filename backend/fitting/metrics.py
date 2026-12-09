"""Figures said about a fit: the life table and life metrics, whether failures look random,
and goodness of fit.
"""

from __future__ import annotations

import numpy as np
from backend.optional import left_out


def _life_table(model, finite) -> dict:
    """``at_risk`` and ``failed`` beside a non-parametric estimate's times
    (Kaplan-Meier, Nelson-Aalen, Fleming-Harrington); {} for an estimator
    without them (Turnbull's are fractional and on intervals)."""
    try:
        r = np.asarray(model.r, dtype=float)[finite]
        d = np.asarray(model.d, dtype=float)[finite]
        if r.size != int(np.sum(finite)) or not (np.all(np.isfinite(r)) and np.all(np.isfinite(d))):
            return {}
        return {"at_risk": r.tolist(), "failed": d.tolist()}
    except Exception:  # noqa: BLE001
        left_out("fitting.metrics._life_table")
        return {}


def _life_metrics(model) -> dict:
    """Median / MTTF / B10 from any model exposing qf() and mean()."""
    def q(p):
        try:
            v = float(np.asarray(model.qf(p)).ravel()[0])
            return v if np.isfinite(v) else None
        except Exception:
            left_out("fitting.metrics._life_metrics.q")
            return None
    try:
        mttf = float(model.mean())
        mttf = mttf if np.isfinite(mttf) else None
    except Exception:
        left_out("fitting.metrics._life_metrics")
        mttf = None
    return {"median": q(0.5), "b10": q(0.1), "mttf": mttf}


def _randomness_verdict(distribution_id: str, params: list[dict]) -> dict | None:
    """Whether the fitted model is consistent with random (constant-rate)
    failures — the statistical evidence behind a run-to-failure decision.

    Weibull: read the shape parameter's 90% CI against 1. Exponential: random
    by construction (memoryless). Other distributions can't establish this and
    return no block.
    """
    if distribution_id == "exponential":
        return {"verdict": "random", "basis": "memoryless"}
    if distribution_id == "rayleigh":
        # A Weibull with β fixed at 2: wear-out by assumption.
        return {"verdict": "wear_out", "basis": "rayleigh"}
    if distribution_id != "weibull":
        return None

    beta = next((p for p in params if p["name"] == "beta"), None)
    if beta is None:
        return None
    block = {"basis": "beta_ci", "beta": beta["value"], "beta_ci": beta.get("ci")}
    ci = beta.get("ci")
    if not ci:
        block["verdict"] = "inconclusive"
    elif ci[0] <= 1.0 <= ci[1]:
        block["verdict"] = "random"
    elif ci[0] > 1.0:
        block["verdict"] = "wear_out"
    else:
        block["verdict"] = "infant_mortality"
    return block


def _goodness_of_fit(model) -> list:
    """Collect goodness-of-fit metrics as labelled, ordered entries."""

    def _value(attr):
        v = getattr(model, attr, None)
        if callable(v):  # aic/aic_c/bic are methods; log_likelihood is not
            try:
                v = v()
            except Exception:
                left_out("fitting.metrics._goodness_of_fit._value")
                return None
        return v

    # Plain distributions expose log_likelihood; regression models expose the
    # negative log-likelihood instead, so fall back to that.
    ll = _value("log_likelihood")
    if ll is None:
        nll = _value("_neg_ll")
        ll = -nll if nll is not None else None

    candidates = [
        ("log_likelihood", "Log-likelihood", ll),
        ("aic", "AIC", _value("aic")),
        ("aic_c", "AICc", _value("aic_c")),
        ("bic", "BIC", _value("bic")),
    ]

    # BIC's and AICc's sample size: SurPyval's, the number of observed failures (right-censored
    # rows add nothing), so the card can say which n they use rather than leave the row count
    # beside them. Only where the fit's data is SurPyval's plain xcnt dict.
    ic_n = None
    data = getattr(model, "data", None)
    if isinstance(data, dict) and data.get("c") is not None:
        try:
            from surpyval.univariate.information_criteria import ic_sample_size

            c = np.asarray(data["c"])
            n = data.get("n")
            v = float(ic_sample_size(c, np.ones(c.shape[0]) if n is None else np.asarray(n)))
            ic_n = v if np.isfinite(v) else None
        except Exception:  # noqa: BLE001 - an older SurPyval or odd data: no n said, as before
            left_out("fitting.metrics._goodness_of_fit")
            ic_n = None

    out = []
    for id_, label, value in candidates:
        if value is None:
            continue
        try:
            value = float(value)
        except (TypeError, ValueError):
            continue
        if np.isfinite(value):
            entry = {"id": id_, "label": label, "value": value}
            if ic_n is not None and id_ in ("aic_c", "bic"):
                entry["n"] = int(ic_n) if float(ic_n).is_integer() else ic_n
            out.append(entry)
    return out
