"""Fit options: what the form sends, the fit methods and plotting positions, the Best fit ids
and criteria, and the options made ready for a fit.
"""

from __future__ import annotations

import json
import math
from typing import Optional

from backend import correlated_lives
from backend import two_clocks
from backend import more_models

from backend.fitting.common import FitError
from backend.fitting.distributions import DISTRIBUTIONS, best_candidates
from backend.fitting.censoring import CENSOR_INVERT_KEY, CENSOR_MAP_KEY
from backend.fitting.inputs import ITEM_LIVES_KEY
from backend.fitting.mixtures import MIXTURE_DEFAULT_COMPONENTS, MIXTURE_ID, MIXTURE_MAX_COMPONENTS, mixture_base


def covariate_units_from_form(text: Optional[str]) -> Optional[dict]:
    """The optional ``covariate_units`` form field (#265): a JSON object,
    ``{"temp_C": "°C"}``; blank gives None."""
    if not text or not str(text).strip():
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        raise FitError('covariate_units must be a JSON object, e.g. {"temp_C": "°C"}.')
    if not isinstance(value, dict):
        raise FitError('covariate_units must be a JSON object, e.g. {"temp_C": "°C"}.')
    return value


def options_from_form(
    offset: Optional[str] = None,
    zi: Optional[str] = None,
    lfp: Optional[str] = None,
    fixed: Optional[str] = None,
    mixture: Optional[str] = None,
    mixture_distribution: Optional[str] = None,
    how: Optional[str] = None,
    c_invert: Optional[str] = None,
    include_mixtures: Optional[str] = None,
    c_map: Optional[str] = None,
    criterion: Optional[str] = None,
    frailty_family: Optional[str] = None,
    u_col: Optional[str] = None,
    item_lives: Optional[str] = None,
    x2_unit: Optional[str] = None,
    heuristic: Optional[str] = None,
    rr: Optional[str] = None,
    correlated: Optional[str] = None,
) -> Optional[dict]:
    """Build an options dict from HTML-form string fields (both fit routers).
    ``c_map`` is a JSON object of status words to censor codes; ``x2_unit`` the
    second clock's unit of a fit on two clocks ("cycles"); ``correlated`` a JSON
    object of a correlated-lives fit's other lives, their distributions and the
    copula (``correlated_lives.clean_options``)."""

    def truthy(v):
        return str(v or "").strip().lower() in {"1", "true", "yes", "on"}

    opts = {"offset": truthy(offset), "zi": truthy(zi), "lfp": truthy(lfp)}
    if truthy(c_invert):
        opts[CENSOR_INVERT_KEY] = True
    if c_map and str(c_map).strip():
        try:
            value = json.loads(c_map)
        except json.JSONDecodeError:
            value = None
        if not isinstance(value, dict) or not value:
            raise FitError('c_map must be a JSON object, e.g. {"Failed": 0, "Running": 1}.')
        opts[CENSOR_MAP_KEY] = value
    if fixed and str(fixed).strip():
        try:
            opts["fixed"] = json.loads(fixed)
        except json.JSONDecodeError:
            raise FitError('fixed must be valid JSON, e.g. {"beta": 2}.')
    if mixture and str(mixture).strip():
        try:
            opts["mixture"] = int(str(mixture).strip())
        except ValueError:
            raise FitError("mixture must be a whole number of components.")
    if mixture_distribution and str(mixture_distribution).strip():
        opts["mixture_distribution"] = str(mixture_distribution).strip()
    if how and str(how).strip():
        opts["how"] = str(how).strip()
    if heuristic and str(heuristic).strip():
        opts["heuristic"] = str(heuristic).strip()
    if rr and str(rr).strip():
        opts["rr"] = str(rr).strip()
    if truthy(include_mixtures):
        opts["include_mixtures"] = True
    if criterion and str(criterion).strip():
        opts[CRITERION_KEY] = str(criterion).strip()
    if frailty_family and str(frailty_family).strip():
        opts[more_models.FAMILY_KEY] = str(frailty_family).strip()
    if u_col and str(u_col).strip():
        opts["u_col"] = str(u_col).strip()  # unit_column.UNIT_COLUMN_KEY
    if truthy(item_lives):
        opts[ITEM_LIVES_KEY] = True
    if x2_unit and str(x2_unit).strip():
        opts[two_clocks.UNIT_KEY] = two_clocks.clean_unit(x2_unit)
    if correlated and str(correlated).strip():
        try:
            value = json.loads(correlated)
        except json.JSONDecodeError:
            raise FitError('correlated must be a JSON object, e.g. {"lives": [{"x": "right_hours"}], '
                           '"copula": "best"}.')
        if not isinstance(value, dict):
            raise FitError("correlated must be a JSON object: lives, margins and copula.")
        opts[correlated_lives.KEY] = value
    return opts if any(opts.values()) else None


# ---------------------------------------------------------------------------
# Fit methods (SurPyval's ``how=``) and what each distribution / option allows.
#
# Every rule below is SurPyval's, read off ``_validate_fit_inputs`` and then
# confirmed by actually fitting each combination. They are DERIVED, not listed
# by hand: a hand-written capability table is exactly the kind of thing that
# drifts silently when the library moves.
# ---------------------------------------------------------------------------
FIT_METHODS = [
    {"id": "MLE", "name": "Maximum likelihood (MLE)",
     "hint": "The default. Uses all the information in the data, including censoring."},
    {"id": "MPP", "name": "Probability plot (MPP)",
     "hint": "A straight line through the plotting positions on probability paper — what a hand-drawn fit "
             "does. Choose the plotting position and the regression direction below."},
    {"id": "MPS", "name": "Maximum product spacing (MPS)",
     "hint": "Robust where MLE struggles, e.g. small samples or a threshold near the data."},
    {"id": "MSE", "name": "Mean square error (MSE)",
     "hint": "Least squares against the empirical estimate."},
    {"id": "MOM", "name": "Method of moments (MOM)",
     "hint": "Matches the distribution's moments to the sample's. No censoring or truncation."},
]
FIT_METHOD_IDS = [m["id"] for m in FIT_METHODS]
DEFAULT_FIT_METHOD = "MLE"

# A probability-plot (MPP) fit's plotting position (SurPyval's ``heuristic``) and which way the line is
# regressed (``rr``). The defaults are SurPyval's: Nelson-Aalen positions, y (probability) on x (time).
# Desktop Weibull tools usually use median ranks (Benard) and regress x on y; both are a choice here.
MPP_POSITIONS = [
    {"id": "Nelson-Aalen", "name": "Nelson-Aalen (default)",
     "hint": "From the cumulative hazard; handles suspensions directly."},
    {"id": "Median", "name": "Median ranks (Benard)",
     "hint": "(i − 0.3) / (n + 0.4), with Johnson's adjusted ranks for suspensions: the usual hand-plotted "
             "Weibull paper."},
    {"id": "Kaplan-Meier", "name": "Kaplan-Meier",
     "hint": "The product-limit estimate at each failure."},
    {"id": "Fleming-Harrington", "name": "Fleming-Harrington",
     "hint": "Nelson-Aalen with tied failures counted one at a time."},
    {"id": "Mean", "name": "Mean ranks (Herd-Johnson)", "hint": "i / (n + 1)."},
    {"id": "Blom", "name": "Blom", "hint": "(i − 0.375) / (n + 0.25)."},
    {"id": "Hazen", "name": "Hazen (midpoint)", "hint": "(i − 0.5) / n."},
    {"id": "Filliben", "name": "Filliben", "hint": "Filliben's order-statistic medians."},
]
MPP_POSITION_IDS = [m["id"] for m in MPP_POSITIONS]
DEFAULT_MPP_POSITION = "Nelson-Aalen"
MPP_DIRECTIONS = [
    {"id": "y", "name": "Probability on time (y on x, default)",
     "hint": "Minimises the vertical distances: the error is taken to be in the plotted probability."},
    {"id": "x", "name": "Time on probability (x on y)",
     "hint": "Minimises the horizontal distances: the error is taken to be in the time, as most desktop "
             "Weibull tools do."},
]
MPP_DIRECTION_IDS = [m["id"] for m in MPP_DIRECTIONS]
DEFAULT_MPP_DIRECTION = "y"


def mpp_words(options: Optional[dict]) -> Optional[str]:
    """'Median ranks (Benard), time on probability (x on y)' for an MPP fit's choices, or None."""
    options = options or {}
    if (options.get("how") or "").upper() != "MPP":
        return None
    pos = options.get("heuristic") or DEFAULT_MPP_POSITION
    rr = options.get("rr") or DEFAULT_MPP_DIRECTION
    pos_name = next(m["name"] for m in MPP_POSITIONS if m["id"] == pos).replace(" (default)", "")
    dir_name = next(m["name"] for m in MPP_DIRECTIONS if m["id"] == rr).replace(", default", "")
    return f"{pos_name} plotting positions, {dir_name[0].lower()}{dir_name[1:]}"


def _supports_offset(dist) -> bool:
    """SurPyval allows an offset only on a half-line ``[0, inf)`` support."""
    lo, hi = dist.support
    return lo == 0 and math.isinf(hi)


def _supports_zi(dist) -> bool:
    """Zero-inflation needs mass at exactly zero, so the support must start there."""
    return dist.support[0] == 0


def distribution_capabilities(dist_id: str) -> dict:
    """What a plain distribution supports, for the picker and for validation."""
    dist = DISTRIBUTIONS[dist_id]["dist"]
    return {
        "methods": [m for m in FIT_METHOD_IDS
                    if m != "MPP" or bool(getattr(dist, "supports_mpp", True))],
        "offsetable": _supports_offset(dist),
        "zi": _supports_zi(dist),
        "lfp": True,
    }


def methods_for_data(mapping: Optional[dict]) -> dict:
    """Methods the *data* rules out, keyed by method id -> why.

    MOM can't take censoring or truncation; MSE can't take truncation; MPS
    and MPP (without the Turnbull heuristic, which isn't offered) can't take
    interval bounds. Known from the column mapping alone, so the picker can
    grey them out rather than letting the fit fail.
    """
    mapping = mapping or {}
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    censored = bool(mapping.get("c")) or interval
    truncated = bool(mapping.get("tl") or mapping.get("tr"))
    out = {}
    if censored:
        out["MOM"] = "Method of moments doesn't support censored data."
    if interval:
        out["MPS"] = "Maximum product spacing doesn't support interval-censored data."
        out["MPP"] = "Probability plotting doesn't support interval-censored data."
    if truncated:
        out["MOM"] = "Method of moments doesn't support truncation."
        out["MSE"] = "Mean square error doesn't support truncation."
    return out


# Pseudo-distribution id: fit every plain distribution and keep the lowest-AIC.
BEST_ID = "best"
# The same for count data (cycles, demands, shots): every discrete model, ranked the same way (#927).
DISCRETE_BEST_ID = "best_discrete"

# Best fit's score: AIC unless asked (SurPyval's fit_best metrics).
CRITERION_KEY = "criterion"
CRITERIA = {
    "aic": "AIC",
    "aic_c": "AICc (AIC corrected for few failures)",
    "bic": "BIC",
    "neg_ll": "Negative log-likelihood",
}
DEFAULT_CRITERION = "aic"


def clean_criterion(distribution: str, value) -> Optional[str]:
    """Best fit's ranking score, None for the default (AIC) or when not
    given. Refused where it doesn't apply."""
    if value in (None, ""):
        return None
    key = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    key = {"aicc": "aic_c", "nll": "neg_ll", "negll": "neg_ll", "neg_log_likelihood": "neg_ll"}.get(key, key)
    if key not in CRITERIA:
        raise FitError(f"criterion must be one of: {', '.join(CRITERIA)}.")
    if distribution not in (BEST_ID, DISCRETE_BEST_ID):
        raise FitError("criterion chooses how Best fit ranks the distributions: choose Best fit "
                       "(distribution 'best', or 'best_discrete' for counts), or drop it.")
    return None if key == DEFAULT_CRITERION else key


def _normalize_mixture(value) -> int:
    """``mixture`` is the component count: absent/1 means an ordinary single fit."""
    if value in (None, "", False):
        return 0
    try:
        m = int(value)
    except (TypeError, ValueError):
        raise FitError("mixture must be a whole number of components.")
    if m <= 1:
        return 0
    if m > MIXTURE_MAX_COMPONENTS:
        raise FitError(
            f"At most {MIXTURE_MAX_COMPONENTS} mixture components — beyond that "
            "the components stop being identifiable from field data."
        )
    return m


def _clean_choice(value, allowed: list, what: str) -> Optional[str]:
    """``value`` matched (case and spaces aside) to one of ``allowed``, None when blank; FitError otherwise."""
    if value in (None, ""):
        return None
    key = str(value).strip().lower().replace(" ", "-").replace("_", "-")
    for a in allowed:
        if a.lower() == key:
            return a
    raise FitError(f"Unknown {what} '{value}'. Choose one of: {', '.join(allowed)}.")


def normalize_options(distribution: str, options: Optional[dict]) -> dict:
    """Validate/clean fit options (offset, zi, lfp, fixed) for a distribution.

    Raises :class:`FitError` on invalid combinations so both routers share the
    same messages.
    """
    opts = dict(options or {})
    out = {
        "offset": bool(opts.get("offset")),
        "zi": bool(opts.get("zi")),
        "lfp": bool(opts.get("lfp")),
        "fixed": opts.get("fixed") or None,
        "mixture": _normalize_mixture(opts.get("mixture")),
        "how": (opts.get("how") or "").strip().upper() or None,
        # Best fit only: let two-component mixtures compete (#236).
        "include_mixtures": bool(opts.get("include_mixtures")),
        # MPP only: the plotting position and the regression direction.
        "heuristic": _clean_choice(opts.get("heuristic"), MPP_POSITION_IDS, "plotting position"),
        "rr": _clean_choice(opts.get("rr"), MPP_DIRECTION_IDS, "regression direction"),
    }
    if out["heuristic"] or out["rr"]:
        if out["how"] != "MPP":
            raise FitError("The plotting position and regression direction apply to a probability-plot fit: "
                           "set the fit method to MPP, or drop them.")
        if distribution in (BEST_ID, MIXTURE_ID):
            raise FitError("The plotting position and regression direction apply to one distribution fitted by "
                           "probability plotting: choose a distribution, not Best fit or a mixture.")
    if out["heuristic"] == DEFAULT_MPP_POSITION:
        out["heuristic"] = None  # the default carries no information; keep specs clean
    if out["rr"] == DEFAULT_MPP_DIRECTION:
        out["rr"] = None
    # Shared-frailty models: the frailty's own distribution (gamma or log-normal).
    family = more_models.clean_family(distribution, opts.get(more_models.FAMILY_KEY))
    # Best fit only: the score the candidates are ranked by.
    criterion = clean_criterion(distribution, opts.get(CRITERION_KEY))
    if family:
        extra = {more_models.FAMILY_KEY: family}
        if any([out["offset"], out["zi"], out["lfp"], out["fixed"], out["how"], out["include_mixtures"],
                out["mixture"], out["heuristic"], out["rr"]]):
            raise FitError("Fit options (offset/zi/lfp/fixed/method) apply to plain distributions only, "
                           "not regression models.")
        return extra
    if criterion:
        out[CRITERION_KEY] = criterion
    if out["include_mixtures"] and distribution != BEST_ID:
        raise FitError(
            "Two-mode mixtures compete only in Best fit — choose Best fit, or the Mixture "
            "model to fit one on purpose."
        )
    if out["how"] == DEFAULT_FIT_METHOD:
        out["how"] = None  # the default carries no information; keep specs clean
    if out["how"] and out["how"] not in FIT_METHOD_IDS:
        raise FitError(
            f"Unknown fit method '{out['how']}'. Choose one of: "
            f"{', '.join(FIT_METHOD_IDS)}."
        )
    if distribution == MIXTURE_ID:
        # SurPyval's MixtureModel.fit takes the data arguments only — there is
        # nowhere to put an offset, a cure fraction or a fixed parameter, so
        # refuse the combination rather than silently dropping it.
        clashes = [k for k in ("offset", "zi", "lfp", "fixed") if out[k]]
        if clashes:
            raise FitError(
                "A mixture can't be combined with "
                f"{', '.join(sorted(clashes))} — fit those on a single distribution."
            )
        if out["how"]:
            raise FitError(
                "A mixture is always fitted by expectation-maximisation — the "
                "fit method can't be chosen for it."
            )
        base = mixture_base(opts)
        if base not in best_candidates():
            raise FitError(
                f"'{base}' can't be mixed. Choose one of: {', '.join(best_candidates())}."
            )
        return {"mixture": out["mixture"] or MIXTURE_DEFAULT_COMPONENTS,
                "mixture_distribution": base}
    if out["mixture"] or opts.get("mixture_distribution"):
        raise FitError(
            "Mixture settings only apply to the Mixture model — select it in the "
            "model list first."
        )
    if not any([out["offset"], out["zi"], out["lfp"], out["fixed"], out["how"],
                out["include_mixtures"], out["heuristic"], out["rr"]]):
        return {CRITERION_KEY: criterion} if criterion else {}
    if out["include_mixtures"]:
        # A mixture is fitted by maximum likelihood (EM) with none of these:
        # ranked beside fits that have them, it wouldn't be the same contest.
        clashes = [label for key, label in (
            ("offset", "an offset"), ("zi", "zero-inflation"), ("lfp", "a limited failure population"),
        ) if out[key]]
        if out["how"] and out["how"] != "MLE":
            clashes.append(f"the {out['how']} fit method")
        if clashes:
            raise FitError(
                "Two-mode mixtures are fitted by maximum likelihood with no offset, cure fraction or "
                f"zero-inflation, so they can't compete with {' or '.join(clashes)} — turn "
                f"{'that' if len(clashes) == 1 else 'those'} off, or the mixtures."
            )

    # SurPyval's cross-option rules, enforced here so the message is ours.
    if out["how"] and out["how"] != "MLE" and (out["lfp"] or out["zi"]):
        which = " and ".join(
            n for n, on in (("limited failure population", out["lfp"]),
                            ("zero-inflation", out["zi"])) if on)
        raise FitError(
            f"A model with {which} can only be fitted by maximum likelihood."
        )
    if out["how"] == "MPP" and out["fixed"]:
        raise FitError("Probability plotting (MPP) can't hold parameters fixed.")
    if distribution == BEST_ID:
        if out["fixed"]:
            raise FitError(
                "Fix parameters after choosing a specific distribution — "
                "'Best fit' compares models with different parameter sets."
            )
        # offset applies only to the offsetable candidates; handled per-fit.
        return {k: v for k, v in out.items() if v}
    entry = DISTRIBUTIONS.get(distribution)
    if entry is None:
        raise FitError(
            "Fit options (offset/zi/lfp/fixed) apply to plain distributions only, "
            "not regression models."
        )
    caps = distribution_capabilities(distribution)
    if out["how"] and out["how"] not in caps["methods"]:
        raise FitError(
            f"{entry['name']} can't be fitted by {out['how']}. Available: "
            f"{', '.join(caps['methods'])}."
        )
    if out["zi"] and not caps["zi"]:
        raise FitError(
            f"{entry['name']} can't be zero-inflated — zero-inflation needs a "
            "distribution whose support starts at 0."
        )
    if out["offset"] and not entry.get("offsetable"):
        raise FitError(
            f"{entry['name']} doesn't support an offset — its support is the "
            "whole real line, so a failure-free period isn't meaningful."
        )
    fixed = out["fixed"]
    if fixed is not None:
        if not isinstance(fixed, dict):
            raise FitError('fixed must be an object like {"beta": 2}.')
        names = set(getattr(entry["dist"], "parameter_names", []) or [])
        # Extras can be fixed too when their option is active.
        if out["offset"]:
            names.add("gamma")
        if out["lfp"]:
            names.add("p")
        if out["zi"]:
            names.add("f0")
        unknown = set(fixed) - names
        if unknown:
            raise FitError(
                f"Can't fix {', '.join(sorted(unknown))} — {entry['name']}'s "
                f"parameters are: {', '.join(sorted(names))}."
            )
        try:
            out["fixed"] = {k: float(v) for k, v in fixed.items()}
        except (TypeError, ValueError):
            raise FitError("Fixed parameter values must be numbers.")
    return {k: v for k, v in out.items() if v}
