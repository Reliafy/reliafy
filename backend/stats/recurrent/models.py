"""The minimal-repair models offered and the confidence levels every recurrent result uses.

Holds the table of Poisson-process models (power law, constant, log-linear and the software
reliability growth models), the list the model picker shows and how a fit's method is worded.
"""

from __future__ import annotations

from surpyval.recurrent import CoxLewis, CrowAMSAA, Duane, GoelOkumoto, HPP, InflectionS, MusaOkumoto, YamadaDelayedS

# Parametric recurrence models offered: the power-law (Crow-AMSAA, Duane) and
# constant (HPP) intensities, the Cox-Lewis log-linear intensity
# exp(alpha + beta·t) as an alternative trend shape, and the software
# reliability growth models (Goel-Okumoto, Yamada delayed S-shaped,
# inflection S-shaped, Musa-Okumoto): Poisson processes whose failures
# level off as faults are found and fixed.
MODELS = {
    "crow_amsaa": {"name": "Crow-AMSAA (NHPP)", "fitter": CrowAMSAA},
    "duane": {"name": "Duane", "fitter": Duane},
    "hpp": {"name": "Homogeneous Poisson (HPP)", "fitter": HPP},
    "cox_lewis": {"name": "Cox-Lewis (log-linear NHPP)", "fitter": CoxLewis},
    "goel_okumoto": {"name": "Goel-Okumoto (NHPP)", "fitter": GoelOkumoto},
    "yamada_delayed_s": {"name": "Yamada delayed S-shaped (NHPP)", "fitter": YamadaDelayedS},
    "inflection_s": {"name": "Inflection S-shaped (NHPP)", "fitter": InflectionS},
    "musa_okumoto": {"name": "Musa-Okumoto (NHPP)", "fitter": MusaOkumoto},
}
MODEL_CHOICES = list(MODELS.keys())
# The models the (alpha = scale, beta = shape) parameter form builds: the power laws.
FROM_PARAMS_MODELS = ("crow_amsaa", "duane")

# The software reliability growth models, and those of them with a finite
# expected number of faults (``a``, where the expected failures level off):
# Musa-Okumoto's failures go on without limit, only ever slower.
SOFTWARE_GROWTH = ("goel_okumoto", "yamada_delayed_s", "inflection_s", "musa_okumoto")
FINITE_FAULTS = ("goel_okumoto", "yamada_delayed_s", "inflection_s")
#: The share of all faults the "testing to find most of them" answer is for.
FAULT_SHARE = 0.95
CI_LEVEL = 0.90            # parameter, ROCOF, MTBF and MCF intervals, two-sided (backend.levels)
DEMONSTRATED_LEVEL = 0.90  # the one-sided demonstrated-MTBF bound (MIL-HDBK-189C's usual level)


def all_models() -> list[dict]:
    """Every recurrent model the app offers, by family (#65): the minimal-
    repair Poisson processes, intensity regression and imperfect repair."""
    from backend import recurrent_models as extra

    from backend import recurrent_software as software

    out = [{"id": k, "name": v["name"], "family": "nhpp"} for k, v in MODELS.items()]
    out += [{"id": k, "name": v["name"], "short": v["short"], "family": "nhpp", "fault_count": True}
            for k, v in software.FAULT_COUNT.items()]
    out += [{"id": k, "name": v["name"], "short": v["short"], "family": v["family"], "desc": v["desc"]}
            for k, v in extra.EXTRA_MODELS.items()]
    return out


def _param_names(model_id: str, n: int) -> list:
    fitter = MODELS.get(model_id, {}).get("fitter")
    names = list(getattr(fitter, "parameter_names", []) or [])
    return names if len(names) == n else [f"p{k}" for k in range(n)]


def fit_method(model_id: str) -> dict:
    """How a minimal-repair model is fitted, said on the result. Every one by
    maximum likelihood (SurPyval's fit); Duane too, not by the classic least-
    squares line through the Duane plot, so it is the same likelihood as
    Crow-AMSAA with other parameters and its numbers match Crow-AMSAA's."""
    text = f"{MODELS[model_id]['name']}, fitted by maximum likelihood."
    if model_id in SOFTWARE_GROWTH:
        text = (f"{MODELS[model_id]['name']}, a software reliability growth model, fitted by maximum likelihood: "
                "a Poisson process whose failures come slower as faults are found and fixed.")
    if model_id == "duane":
        text = ("Duane, fitted by maximum likelihood: not the classic straight line through the Duane plot "
                "(least squares on the cumulative MTBF, whose points aren't independent). It is the same power "
                "law and likelihood as Crow-AMSAA with other parameters (Duane's α is Crow-AMSAA's β), so its "
                "curve, rates and bounds match Crow-AMSAA's.")
    return {"id": "mle", "text": text}
