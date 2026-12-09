"""The registries: every distribution, discrete distribution, non-parametric estimator and
regression model the app fits, by id, and the candidates Best fit compares.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from surpyval import (
    Exponential, ExponentialPH, Gamma, GammaPH, LogNormal, LogNormalPH, Normal, NormalPH, Weibull, WeibullPH,
)
from surpyval import ExpoWeibull, Gumbel, Logistic, LogLogistic
from surpyval import GumbelLEV, Rayleigh
from surpyval import FlemingHarrington, KaplanMeier, NelsonAalen, Turnbull
from surpyval import BetaGeometric, DiscreteWeibull, Geometric, NegativeBinomial, Poisson
from surpyval import ExponentialAFT, GammaAFT, GumbelAFT, LogisticAFT, LogNormalAFT, NormalAFT, WeibullAFT
from surpyval import ExponentialPO, GammaPO, GumbelPO, LogisticPO, LogNormalPO, NormalPO, WeibullPO
from surpyval import ExponentialAH, GammaAH, GumbelAH, LogisticAH, LogNormalAH, NormalAH, WeibullAH
from surpyval import GumbelPH, LogisticPH
from surpyval import AFT, AH, PH, PO
from surpyval.univariate.regression import CoxPH


# Plain distributions (no covariates), keyed by the id used in the API/URL.
# ``offsetable``: supports the 3-parameter offset (failure-free period) —
# only distributions on the half real line; a location shift is meaningless
# for full-real-line supports (Normal, Gumbel, Logistic).
DISTRIBUTIONS = {
    "weibull": {"name": "Weibull", "dist": Weibull, "offsetable": True},
    "exponential": {"name": "Exponential", "dist": Exponential, "offsetable": True},
    "normal": {"name": "Normal", "dist": Normal, "offsetable": False},
    "lognormal": {"name": "Lognormal", "dist": LogNormal, "offsetable": True},
    "gamma": {"name": "Gamma", "dist": Gamma, "offsetable": True},
    "loglogistic": {"name": "LogLogistic", "dist": LogLogistic, "offsetable": True},
    "expo_weibull": {"name": "Exponentiated Weibull", "dist": ExpoWeibull, "offsetable": True},
    "gumbel": {"name": "Gumbel (smallest EV)", "dist": Gumbel, "offsetable": False},
    "gumbel_lev": {"name": "Gumbel (largest EV)", "dist": GumbelLEV, "offsetable": False},
    "logistic": {"name": "Logistic", "dist": Logistic, "offsetable": False},
    "rayleigh": {"name": "Rayleigh", "dist": Rayleigh, "offsetable": True},
}

# Discrete lifetime distributions: for life measured in whole counts — cycles,
# shocks, or demands to failure — rather than continuous time. Same x/c/n
# mapping and standard ``.fit`` interface as the continuous distributions, but
# there's no probability paper (no ``mpp`` transforms), so they produce fitted
# parameters, reliability functions and goodness-of-fit without a probability
# plot. Kept separate from ``DISTRIBUTIONS`` so they don't enter the continuous
# "best fit" comparison, which mixes incompatible supports.
DISCRETE = {
    "discrete_weibull": {"name": "Discrete Weibull", "dist": DiscreteWeibull},
    "geometric": {"name": "Geometric", "dist": Geometric},
    "beta_geometric": {"name": "Beta-Geometric", "dist": BetaGeometric},
    "negative_binomial": {"name": "Negative Binomial", "dist": NegativeBinomial},
    "poisson": {"name": "Poisson", "dist": Poisson},
}

# Non-parametric estimators (no distribution assumed): the "estimation axis"
# of the same single-event life data. Same x/c/n/xl/xr/tl/tr mapping as the
# distributions; produce an empirical survival curve, not fitted parameters.
NONPARAMETRIC = {
    "kaplan_meier": {"name": "Kaplan-Meier", "est": KaplanMeier},
    "nelson_aalen": {"name": "Nelson-Aalen", "est": NelsonAalen},
    "fleming_harrington": {"name": "Fleming-Harrington", "est": FlemingHarrington},
    # The Turnbull NPMLE: SurPyval's default turnbull_estimator is Fleming-Harrington (R = exp(-H) over
    # Turnbull's risk sets), close to but not the self-consistent estimate an analyst expects by that name.
    # The product-limit over the same sets is the NPMLE itself (0.900, not 0.9012, on 9 of 10 surviving).
    "turnbull": {"name": "Turnbull", "est": Turnbull, "fit_kwargs": {"turnbull_estimator": "Kaplan-Meier"}},
}
#: The Turnbull estimate the app shows: the NPMLE (see NONPARAMETRIC).
TURNBULL_NPMLE = {"turnbull_estimator": "Kaplan-Meier"}

# Regression models (require covariates). Each is fit with ``fitter.fit_from_df``
# using covariate columns or a formula. ``effect`` is what exp(coefficient)
# means: "hazard" (hazard ratio, proportional-hazards) or "aft" (time ratio /
# acceleration factor, accelerated-failure-time).
REGRESSION_MODELS = {
    "weibull_ph": {"name": "Weibull PH", "fitter": WeibullPH, "effect": "hazard"},
    "exponential_ph": {"name": "Exponential PH", "fitter": ExponentialPH, "effect": "hazard"},
    "lognormal_ph": {"name": "Lognormal PH", "fitter": LogNormalPH, "effect": "hazard"},
    "normal_ph": {"name": "Normal PH", "fitter": NormalPH, "effect": "hazard"},
    "gamma_ph": {"name": "Gamma PH", "fitter": GammaPH, "effect": "hazard"},
    "logistic_ph": {"name": "Logistic PH", "fitter": LogisticPH, "effect": "hazard"},
    "gumbel_ph": {"name": "Gumbel PH", "fitter": GumbelPH, "effect": "hazard"},
    "cox_ph": {"name": "Cox PH (semi-parametric)", "fitter": CoxPH, "effect": "hazard"},
    "weibull_aft": {"name": "Weibull AFT", "fitter": WeibullAFT, "effect": "aft"},
    "exponential_aft": {"name": "Exponential AFT", "fitter": ExponentialAFT, "effect": "aft"},
    "lognormal_aft": {"name": "Lognormal AFT", "fitter": LogNormalAFT, "effect": "aft"},
    "normal_aft": {"name": "Normal AFT", "fitter": NormalAFT, "effect": "aft"},
    "gamma_aft": {"name": "Gamma AFT", "fitter": GammaAFT, "effect": "aft"},
    "logistic_aft": {"name": "Logistic AFT", "fitter": LogisticAFT, "effect": "aft"},
    "gumbel_aft": {"name": "Gumbel AFT", "fitter": GumbelAFT, "effect": "aft"},
    "weibull_po": {"name": "Weibull PO", "fitter": WeibullPO, "effect": "odds"},
    "exponential_po": {"name": "Exponential PO", "fitter": ExponentialPO, "effect": "odds"},
    "lognormal_po": {"name": "Lognormal PO", "fitter": LogNormalPO, "effect": "odds"},
    "normal_po": {"name": "Normal PO", "fitter": NormalPO, "effect": "odds"},
    "gamma_po": {"name": "Gamma PO", "fitter": GammaPO, "effect": "odds"},
    "logistic_po": {"name": "Logistic PO", "fitter": LogisticPO, "effect": "odds"},
    "gumbel_po": {"name": "Gumbel PO", "fitter": GumbelPO, "effect": "odds"},
    "weibull_ah": {"name": "Weibull AH", "fitter": WeibullAH, "effect": "additive"},
    "exponential_ah": {"name": "Exponential AH", "fitter": ExponentialAH, "effect": "additive"},
    "lognormal_ah": {"name": "Lognormal AH", "fitter": LogNormalAH, "effect": "additive"},
    "normal_ah": {"name": "Normal AH", "fitter": NormalAH, "effect": "additive"},
    "gamma_ah": {"name": "Gamma AH", "fitter": GammaAH, "effect": "additive"},
    "logistic_ah": {"name": "Logistic AH", "fitter": LogisticAH, "effect": "additive"},
    "gumbel_ah": {"name": "Gumbel AH", "fitter": GumbelAH, "effect": "additive"},
    # Log-logistic baselines (SurPyval's generic PH/AFT/PO/AH on LogLogistic): the
    # usual alternative to Weibull and lognormal when the hazard rises then falls.
    # For the log-logistic, proportional odds and AFT are the same model.
    "loglogistic_ph": {"name": "LogLogistic PH", "fitter": PH(LogLogistic), "effect": "hazard"},
    "loglogistic_aft": {"name": "LogLogistic AFT", "fitter": AFT(LogLogistic), "effect": "aft"},
    "loglogistic_po": {"name": "LogLogistic PO", "fitter": PO(LogLogistic), "effect": "odds"},
    "loglogistic_ah": {"name": "LogLogistic AH", "fitter": AH(LogLogistic), "effect": "additive"},
}

# More models (#179, #72, #63) — bounded and discretized distributions, the
# semi-parametric and shared-frailty regressions, Royston-Parmar — are
# registered from their own module, into the same registries.
from backend import more_models  # noqa: E402

DISTRIBUTIONS.update(more_models.BOUNDED)
DISCRETE.update(more_models.DISCRETIZED)
REGRESSION_MODELS.update(more_models.REGRESSION)
FLEXIBLE = more_models.FLEXIBLE


def best_candidates() -> dict:
    """The plain distributions Best fit (and a mixture) can use: every one
    but the bounded ones, whose finite support can't fit most life data.
    Best fit adds those back when the data allow (:func:`bounded_candidates`)."""
    return {k: v for k, v in DISTRIBUTIONS.items() if not v.get("bounded")}


def bounded_candidates(kwargs: dict, options: Optional[dict] = None) -> tuple[dict, list]:
    """The bounded distributions Best fit can also rank on these data, and the ones left out with why:
    ``({id: entry}, [{"id", "name", "reason"}])``.

    - Beta (0 to 1) competes when every time (and every censoring or inspection time) lies in [0, 1]:
      shares, fractions, proportions.
    - Beta (four-parameter) and Uniform never compete, and say why: their ends are fitted to the data's
      own extremes, a likelihood that isn't regular, so their AIC is overstated. Ranked, the Uniform won
      9 of 20 samples of 30 Weibull lives (shape 2) it doesn't describe. Each can still be fitted on
      purpose.
    Beta (0 to 1) takes no offset, cure fraction or zero-inflation, so with any of those it sits out."""
    bounded = {k: v for k, v in DISTRIBUTIONS.items() if v.get("bounded")}
    options = options or {}
    keep, left = {}, []
    adjusted = [label for key, label in (("offset", "an offset"), ("lfp", "a limited failure population"),
                                         ("zi", "zero-inflation")) if options.get(key)]
    values = [np.asarray(kwargs[k], dtype=float).ravel() for k in ("x", "xl", "xr") if kwargs.get(k) is not None]
    allv = np.concatenate(values) if values else np.array([])
    allv = allv[np.isfinite(allv)]
    for k, entry in bounded.items():
        if k != "beta":
            reason = ("its ends are fitted to the data's extremes, which overstates its AIC, so it isn't ranked "
                      "(fit it on purpose to see it)")
        elif adjusted:
            reason = f"it can't take {' or '.join(adjusted)}"
        elif not (allv.size and allv.min() >= 0 and allv.max() <= 1):
            reason = (f"the data run outside 0 to 1 (from {allv.min():,.4g} to {allv.max():,.4g})" if allv.size
                      else "no data")
        else:
            reason = None
        if reason:
            left.append({"id": k, "name": entry["name"], "reason": reason})
        else:
            keep[k] = entry
    return keep, left
