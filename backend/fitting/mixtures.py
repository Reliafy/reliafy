"""Mixture models: the fit, its likelihood, and how Best fit decides for or against one."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import MixtureModel
from surpyval.univariate.information_criteria import corrected_aic, ic_sample_size

from backend.method_labels import note_fit

from backend.fitting.common import FitError
from backend.fitting.distributions import DISTRIBUTIONS
from backend.fitting.store import _store_model, surpyval_unit
from backend.fitting.censoring import check_fittable, uses_codes
from backend.fitting.messages import _fit_failure_hint
from backend.fitting.inputs import build_fit_inputs
from backend.fitting.curves import FUNCTIONS, _function_curves, _shape_plot
from backend.fitting.metrics import _goodness_of_fit


# Best fit's mixture candidates (#236): two components of each, opt-in.
BEST_MIXTURE_BASES = ("weibull", "lognormal")
BEST_MIXTURE_COMPONENTS = 2
MIXTURE_CRITERION = "bic"  # decides only whether the best mixture beats the best single


def _ic(value: float) -> str:
    return f"{float(value):,.1f}"


def mixture_decision(singles: list, mixtures: list) -> dict:
    """Whether Best fit's best two-mode mixture beats its best single
    distribution (#236), on BIC only: ``{criterion, mixture_wins, mixture,
    single, margin, summary}``, ``margin`` the single's BIC less the
    mixture's (positive when the mixture wins). ``singles`` are ranked by
    AIC, ``mixtures`` by BIC, best first."""
    single = singles[0] if singles else None
    mix = mixtures[0] if mixtures else None
    out = {"criterion": MIXTURE_CRITERION, "mixture_wins": False,
           "mixture": mix["id"] if mix else None, "single": single["id"] if single else None, "margin": None}
    rule = ("The single distributions are ranked by AIC, as without mixtures; BIC decides only whether "
            "a mixture beats the best of them.")
    if mix is None:
        out["summary"] = ("No two-mode mixture could be fitted, so the single distributions are ranked by AIC "
                          "as usual.")
    elif single is None:
        out["mixture_wins"] = True
        out["summary"] = (f"No single distribution could be fitted, so the best two-mode mixture by BIC, "
                          f"the {mix['name']}, is kept.")
    elif MIXTURE_CRITERION not in single:
        out["summary"] = (f"The best single distribution, {single['name']}, has no finite BIC to compare a "
                          f"mixture with, so it is kept. {rule}")
    else:
        margin = float(single[MIXTURE_CRITERION]) - float(mix[MIXTURE_CRITERION])
        out["margin"] = margin
        out["mixture_wins"] = margin > 0
        if margin > 0:
            out["summary"] = (f"A two-mode mixture beats the best single distribution by {_ic(margin)} on BIC: "
                              f"the {mix['name']}, BIC {_ic(mix['bic'])}, against {single['name']}, "
                              f"BIC {_ic(single['bic'])}. {rule}")
        else:
            out["summary"] = (f"No two-mode mixture beats the best single distribution on BIC: "
                              f"{single['name']}, BIC {_ic(single['bic'])}, is ahead of the {mix['name']}, "
                              f"BIC {_ic(mix['bic'])}, by {_ic(-margin)}, so it is kept. {rule}")
    return out


def _num(value: float) -> str:
    """A number for a sentence: two or three significant figures."""
    v = float(value)
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:.2g}" if abs(v) < 1 else f"{v:.3g}"


def mixture_summary(result: dict, unit: Optional[str] = None) -> Optional[str]:
    """A two-component mixture in plain words (#236): what share fails early
    and how, and how the rest fail. For a Weibull mixture the shapes say
    whether each mode is early failures, random or wear-out; for any mixture
    each mode's median life is given."""
    if result.get("mixture") != 2:
        return None
    by = {p["name"]: float(p["value"]) for p in result.get("params") or []}
    base = result.get("base_distribution_id")
    unit = f" {unit}" if unit else ""
    try:
        dist = DISTRIBUTIONS[base]["dist"]
        names = list(getattr(dist, "parameter_names", []) or [])
        comps = []
        for j in (1, 2):
            values = [by[f"{name}{j}"] for name in names]
            median = float(np.ravel(dist.qf(0.5, *values))[0])
            comps.append({"w": by[f"weight{j}"], "values": dict(zip(names, values)), "median": median})
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    early, late = sorted(comps, key=lambda comp: comp["median"])
    share = round(100 * early["w"])
    if base == "weibull":
        def mode(beta: float) -> str:
            if beta < 0.95:
                return "early failures"
            if beta <= 1.05:
                return "random failures"
            return "wear-out"
        b_early, b_late = early["values"]["beta"], late["values"]["beta"]
        text = (f"Two failure modes: about {share}% {mode(b_early)} with β ≈ {_num(b_early)} "
                f"(median life {_num(early['median'])}{unit}), the rest {mode(b_late)} with "
                f"β ≈ {_num(b_late)} (median {_num(late['median'])}{unit}).")
    else:
        text = (f"Two failure modes: about {share}% fail early (median life {_num(early['median'])}{unit}), "
                f"the rest later (median {_num(late['median'])}{unit}).")
    return (f"{text} If your records say which mode each failure was, split the data by failure mode "
            "and fit each mode on its own.")


# Mixtures beyond three components are rarely identifiable from field data —
# the extra weights soak up noise and the components stop meaning anything.
MIXTURE_MAX_COMPONENTS = 4
MIXTURE_DEFAULT_COMPONENTS = 2
MIXTURE_DEFAULT_DISTRIBUTION = "weibull"

# Pseudo-distribution id, like BEST_ID: one entry in the model list. Which
# distribution to mix and how many components are fit *options*, so the picker
# stays one line per concept instead of gaining a near-duplicate of every
# continuous distribution.
MIXTURE_ID = "mixture"


def mixture_base(options: Optional[dict]) -> str:
    """The distribution being mixed, defaulting to Weibull."""
    return (options or {}).get("mixture_distribution") or MIXTURE_DEFAULT_DISTRIBUTION


def _mixture_log_likelihood(model, x=None, c=None, n=None) -> float:
    """Observed-data log-likelihood of a fitted mixture.

    SurPyval's ``MixtureModel.loglike`` was the **EM objective**, not this — it
    is not comparable with a single distribution's log-likelihood, and using it
    for AIC makes a mixture look better than a single fit even on single-mode
    data. So we compute the real thing: each observation contributes the mixed
    density (exact), the mixed survival (right-censored), the mixed CDF
    (left-censored) or the mixed probability of its interval
    (interval-censored), and a truncated observation is conditioned on the
    mixed probability of its truncation window.

    SurPyval 0.23's ``MixtureModel.log_likelihood`` is this same quantity
    (#572); a test holds the two together on every kind of data, so Best fit
    can rank a mixture beside single distributions (#236). With ``x`` omitted
    the data are the ones the mixture was fitted to (with their truncation);
    given ``x`` (``c``, ``n``), the rows are exact / right / left-censored.
    """
    if x is None:
        data = model.data
        x = np.asarray(data.x, dtype=float)
        c = np.asarray(data.c, dtype=float)
        n = np.asarray(data.n, dtype=float)
        t = np.asarray(data.t, dtype=float)
    else:
        x = np.asarray(x, dtype=float)
        c = np.zeros(x.shape[0]) if c is None else np.asarray(c, dtype=float)
        n = np.ones(x.shape[0]) if n is None else np.asarray(n, dtype=float)
        t = None
    rows = x.shape[0]
    lead = x[:, 0] if x.ndim == 2 else x
    trail = x[:, -1] if x.ndim == 2 else x
    tl = np.full(rows, -np.inf) if t is None else t[:, 0]
    tr = np.full(rows, np.inf) if t is None else t[:, 1]
    # As SurPyval reads the rows (#310): a censored row with a finite
    # truncation bound on its censored side is the interval up to that bound.
    left_iv = (c == -1) & np.isfinite(tl)
    right_iv = (c == 1) & np.isfinite(tr)
    interval = (c == 2) | left_iv | right_iv
    lo = np.where(left_iv, tl, lead)
    hi = np.where(right_iv, tr, np.where(c == 2, trail, lead))
    truncated = np.isfinite(tl) | np.isfinite(tr)

    params = np.asarray(model.params, dtype=float).reshape(model.m, -1)
    weights = np.ravel(np.asarray(model.w, dtype=float))
    dist = model.dist

    def cdf_at(v, pj):  # F(v), with F(-inf) = 0 and F(inf) = 1
        finite = np.isfinite(v)
        inner = np.ravel(dist.ff(np.where(finite, v, 0.0), *pj))
        return np.where(finite, inner, np.where(v > 0, 1.0, 0.0))

    dens, surv, cdf, window, kept = (np.zeros(rows) for _ in range(5))
    with np.errstate(all="ignore"):
        for wj, pj in zip(weights, params):
            dens += wj * np.ravel(dist.df(lead, *pj))
            surv += wj * np.ravel(dist.sf(lead, *pj))
            cdf += wj * np.ravel(dist.ff(lead, *pj))
            if interval.any():
                window += wj * (cdf_at(hi, pj) - cdf_at(lo, pj))
            if truncated.any():
                kept += wj * (cdf_at(tr, pj) - cdf_at(tl, pj))
        floor = 1e-300
        like = np.where(interval, window,
                        np.where(c == 0, dens, np.where(c == 1, surv, cdf)))
        ll = np.log(np.clip(like, floor, None))
        if truncated.any():
            ll = ll - np.where(truncated, np.log(np.clip(kept, floor, None)), 0.0)
    total = float(np.sum(n * ll))
    return total if math.isfinite(total) else float("nan")


class _MixtureFit:
    """Gives SurPyval's ``MixtureModel`` the surface the payload builders expect.

    A ``MixtureModel`` has sf/ff/df/mean/get_plot_data but no ``hf`` (derived
    here as f/R), no ``qf`` (inverted numerically, so B-life still works), no
    ``aic``/``bic`` (computed from the real log-likelihood above) and no
    covariance — so parameters come back without confidence intervals, which is
    honest: the fit doesn't produce them.
    """

    def __init__(self, model, n_obs: int, log_likelihood: float, ic_n: float | None = None):
        self._model = model
        self.log_likelihood = log_likelihood
        self._n_obs = int(n_obs)
        # BIC's and AICc's sample size: the observed failures, as SurPyval
        # counts it for every model (ic_sample_size), so a mixture's BIC sits
        # on the same scale as a single distribution's in Best fit (#236).
        self._ic_n = float(n_obs) if ic_n is None else float(ic_n)
        # m components x per-component params, plus m-1 free weights.
        self._k = int(model.m) * int(np.asarray(model.params).reshape(model.m, -1).shape[1]) \
            + int(model.m) - 1

    def __getattr__(self, name):  # delegate everything not overridden
        return getattr(self._model, name)

    def hf(self, x):
        with np.errstate(all="ignore"):
            sf = np.asarray(self._model.sf(x), dtype=float)
            return np.asarray(self._model.df(x), dtype=float) / np.where(sf > 0, sf, np.nan)

    def qf(self, p):
        """Quantiles by bisection on the (monotone) mixed CDF."""
        p = np.atleast_1d(np.asarray(p, dtype=float))
        hi = np.full(p.shape, 1.0)
        with np.errstate(all="ignore"):
            for _ in range(200):  # grow until the CDF exceeds every target
                if np.all(np.ravel(self._model.ff(hi)) >= p) or np.all(hi > 1e12):
                    break
                hi = hi * 2.0
            lo = np.zeros_like(hi)
            for _ in range(100):
                mid = 0.5 * (lo + hi)
                too_low = np.ravel(self._model.ff(mid)) < p
                lo = np.where(too_low, mid, lo)
                hi = np.where(too_low, hi, mid)
        out = 0.5 * (lo + hi)
        return out if out.size > 1 else float(out[0])

    def aic(self) -> float:
        return 2 * self._k - 2 * self.log_likelihood

    def aic_c(self) -> float:
        return corrected_aic(self.aic(), self._k, self._ic_n)

    def bic(self) -> float:
        return self._k * math.log(max(self._ic_n, 1)) - 2 * self.log_likelihood


def _fit_raw_mixture(dist, m: int, kwargs: dict, unit: Optional[str] = None):
    """A SurPyval mixture of ``m`` copies of ``dist`` fitted to ``kwargs``, in ``unit``."""
    raw = MixtureModel(dist=dist, m=int(m))
    raw.fit(**kwargs, unit=surpyval_unit(unit))
    return note_fit(raw)


def _fit_mixture(distribution: str, df: pd.DataFrame, mapping: dict, m: int, raw=None, *,
                 unit: Optional[str] = None) -> dict:
    """Fit a mixture of ``m`` copies of a plain distribution — two or more
    failure modes muddled into one dataset, which on probability paper is the
    classic S-curve that no single distribution can follow.

    ``distribution`` is the base distribution id whose copies form the mixture.
    ``raw``, a SurPyval mixture already fitted to these data (Best fit's
    candidate), is used as it is rather than fitted again.
    """
    base = distribution
    entry = DISTRIBUTIONS[base]
    dist = entry["dist"]
    kwargs = {}
    try:
        kwargs = build_fit_inputs(df, mapping)
        check_fittable(kwargs, f"a {entry['name']} mixture", uses_codes(df, mapping))
        if raw is None:
            raw = _fit_raw_mixture(dist, m, kwargs, unit=unit)
        # MixtureModel exposes a SurpyvalData object (attribute access), unlike a
        # plain Parametric whose .data is a dict.
        x = np.asarray(raw.data.x, dtype=float)
        nn = np.asarray(raw.data.n, dtype=float) if getattr(raw.data, "n", None) is not None else None
        c = np.asarray(raw.data.c, dtype=float)
        model = _MixtureFit(raw, n_obs=int(np.sum(nn)) if nn is not None else x.shape[0],
                            log_likelihood=_mixture_log_likelihood(raw),
                            ic_n=ic_sample_size(c, nn if nn is not None else np.ones(c.shape[0])))
        # Draw on the paper of the first component — see _shape_plot.
        paper = np.asarray(raw.params, dtype=float).reshape(raw.m, -1)[0]
        # Inspection windows (interval or left censoring) and right truncation take Turnbull's
        # plotting positions, as a single fit's do; Nelson-Aalen refuses them.
        t = getattr(raw.data, "t", None)
        right_truncated = t is not None and np.any(np.isfinite(np.asarray(t, dtype=float)[..., -1]))
        heuristic = "Turnbull" if np.any((c == -1) | (c == 2)) or right_truncated else "Nelson-Aalen"
        plot = _shape_plot(model, dist, heuristic=heuristic, paper_params=paper)
        curves = _function_curves(model)
        gof = _goodness_of_fit(model)
    except FitError:
        raise
    except Exception as exc:
        raise FitError(_fit_failure_hint(exc, kwargs, f"a {entry['name']} mixture",
                                         codes=uses_codes(df, mapping))) from exc

    base_names = list(getattr(dist, "parameter_names", []) or [])
    values = np.asarray(raw.params, dtype=float).reshape(raw.m, -1)
    weights = np.ravel(np.asarray(raw.w, dtype=float))
    params = []
    for j in range(raw.m):
        for k, name in enumerate(base_names or [f"p{k}" for k in range(values.shape[1])]):
            params.append({"name": f"{name}{j + 1}", "value": float(values[j][k])})
        params.append({"name": f"weight{j + 1}", "value": float(weights[j])})

    cache_id = _store_model(model, np.asarray(curves["x"], dtype=float), [])
    return {
        "distribution": f"{entry['name']} mixture ({raw.m} components)",
        "distribution_id": MIXTURE_ID,
        "base_distribution_id": base,
        "kind": "distribution",
        "mixture": int(raw.m),
        "params": params,
        "n": int(np.sum(nn)) if nn is not None else int(x.shape[0]),
        "plot": plot,
        "functions": {"meta": FUNCTIONS, "curves": curves, "model_id": cache_id},
        "gof": gof,
        # Echoed so the saved spec carries it — models.save_model persists
        # result["options"], and without this a saved mixture would silently
        # refit as a single distribution when reopened.
        "options": {"mixture": int(raw.m), "mixture_distribution": base},
    }
