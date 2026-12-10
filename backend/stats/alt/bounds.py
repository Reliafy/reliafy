"""Confidence bounds of an accelerated-life model at the use stress: the life lines, B-lives, mean life
and activation energy with their ranges, and the band on the reliability curve by each method."""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import levels as rule
from backend.fitting import FitError, _json_safe
from backend.numbers import finite_or_none as _finite_or_none
from backend.optional import left_out
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.stats.alt.intervals import param_interval
from backend.stats.alt.models import LIFE_MODELS, _characteristic_life
from backend.stats.alt.wording import _plain_text, _plain_warning


#: SurPyval 0.23's bound methods on a regression model: Wald (delta method,
#: instant), likelihood ratio (#583: a search of the likelihood, about a
#: second or two) and the conditional parametric bootstrap (#617: BCa
#: interval over ``n_boot`` refits; tens of seconds, so a compute job).
BOUND_METHODS = ("wald", "lr", "bootstrap")


METHOD_NAMES = {"wald": "Wald (Fisher matrix)", "lr": "Likelihood ratio", "bootstrap": "Bootstrap (BCa)"}


DEFAULT_CONFIDENCE = rule.LEVEL  # the app's 90% (two-sided band, one-sided life bounds)


#: Bootstrap refits: SurPyval's default. 1000 is steadier at a 5% tail, at
#: five times the cost.
DEFAULT_N_BOOT = 200


MAX_N_BOOT = 1000


#: The bootstrap's seed: fixed, so a model's bootstrap bounds are the same
#: on every run (and the refits are shared by the band, the B-lives and the
#: coefficients, as SurPyval keeps them per integer seed).
BOOTSTRAP_SEED = 231


#: Points of the band on the reliability curve. The likelihood-ratio band
#: searches the likelihood at each one (~30 ms a point), so it gets fewer.
BAND_POINTS = {"wald": 120, "lr": 41, "bootstrap": 120}


#: Fewer failures than this and no method holds its nominal coverage when
#: extrapolating (SurPyval's study, #583/#617: 90% bounds covered 0.71-0.87
#: with 11 failures, 0.88-0.90 with 46).
FEW_FAILURES = 20


#: Rows the likelihood-ratio and bootstrap bounds take in one request.
MAX_ROWS_LR = 5_000


MAX_ROWS_BOOTSTRAP = 5_000


def life_lines(model, Zuse: np.ndarray, tested) -> list:
    """The life-stress line along each stress, through the use stress: one
    per stress column, over that stress from below the tested range (or the
    use stress, if lower) to above it (or the use stress, if higher), the
    other stress held at its use value. The model page draws it to the use
    point on the life-stress charts."""
    T = np.atleast_2d(np.asarray(tested, dtype=float))
    use = np.atleast_2d(np.asarray(Zuse, dtype=float))
    out = []
    for j in range(use.shape[1]):
        lo, hi = float(np.nanmin(T[:, j])), float(np.nanmax(T[:, j]))
        span = hi - lo or max(abs(hi), 1.0)
        a = min(lo - 0.4 * span, float(use[0, j]))
        b = max(hi + 0.1 * span, float(use[0, j]))
        grid = np.linspace(a, b, 120)
        G = np.repeat(use, grid.size, axis=0)
        G[:, j] = grid
        life = _characteristic_life(model, G)
        keep = np.isfinite(life) & (life > 0)
        line = {"stress": grid[keep].tolist(), "life": life[keep].tolist()}
        band = _life_band(model, G[keep], life[keep])
        if band:
            line.update(band)
        line["quantiles"] = _quantile_line(model, G[keep])
        out.append(line)
    return out


#: The lives the life-stress chart can draw beside the characteristic life:
#: the median (B50) and the B10, each with its one-sided lower bound.
CHART_LIVES = (("b50", 0.5), ("b10", 0.1))


def _quantile_line(model, G: np.ndarray, confidence: float = rule.LEVEL) -> dict:
    """SurPyval's median and B10 life at each stress row of ``G``
    (``qf``) with their one-sided lower bounds (``quantile_cb``, Wald), for
    the life-stress chart: ``{"b50": {"life", "lower"}, "b10": {...},
    "level", "bound": "lower"}``. A life or bound SurPyval can't give is
    None; a whole line it can't give is left out."""
    out: dict = {"level": confidence, "bound": rule.LIFE_BOUND}
    for key, p in CHART_LIVES:
        probs = np.full(G.shape[0], p)
        try:
            with np.errstate(all="ignore"), ignore_warnings():
                life = np.asarray(model.qf(probs, G), dtype=float).ravel()
                lower = np.asarray(model.quantile_cb(probs, G, alpha_ci=1.0 - confidence, bound="lower"),
                                   dtype=float).ravel()
        except Exception:  # noqa: BLE001 - no covariance: the line without it, or none
            left_out("alt._quantile_line")
            continue
        if life.size != G.shape[0] or lower.size != G.shape[0]:
            continue
        out[key] = {"life": [_finite_or_none(v) for v in life], "lower": [_finite_or_none(v) for v in lower]}
    return out


def tested_lives(model, tested, confidence: float = rule.LEVEL) -> list:
    """The median and B10 life (with their one-sided lower bounds) at each
    tested level's stress row, in the order given: the tested-level marks
    on the life-stress chart when it shows the median or the B10."""
    rows = [list(map(float, r)) for r in (tested or [])]
    if not rows:
        return []
    T = np.atleast_2d(np.asarray(rows, dtype=float))
    lives = _quantile_line(model, T, confidence)
    out = []
    for i, row in enumerate(rows):
        entry: dict = {"stress": row}
        for key, _ in CHART_LIVES:
            if key in lives:
                entry[key] = lives[key]["life"][i]
                entry[f"{key}_lower"] = lives[key]["lower"][i]
        out.append(entry)
    return out


def mean_at_use(model, Zuse: np.ndarray, confidence: float = rule.LEVEL) -> Optional[dict]:
    """SurPyval's mean life (MTTF) at the use stress (``mean``) with its
    two-sided interval (``mean_cb``, the delta method on the log of the
    mean): ``{"value", "ci", "level", "bound": "two-sided", "method":
    "wald"}``. None where the mean is infinite or can't be had (a mean is
    never shown where it can be infinite); ``ci`` None where it has no
    finite interval."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            value = float(np.asarray(model.mean(Zuse), dtype=float).ravel()[0])
    except Exception:  # noqa: BLE001 - no mean
        left_out("alt.mean_at_use")
        return None
    if not math.isfinite(value):
        return None
    ci = None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            b = np.asarray(model.mean_cb(Zuse, alpha_ci=1.0 - confidence, bound="two-sided"),
                           dtype=float).ravel()
        if b.size == 2 and np.all(np.isfinite(b)):
            ci = [float(min(b)), float(max(b))]
    except Exception:  # noqa: BLE001 - no covariance: the mean without its interval
        left_out("alt.mean_at_use#2")
        ci = None
    return {"value": value, "ci": ci, "level": confidence, "bound": "two-sided", "method": "wald"}


def activation_energy(model, confidence: float = rule.LEVEL) -> Optional[dict]:
    """SurPyval's activation energy of a thermally activated model
    (``activation_energy()``: Arrhenius and Eyring), in eV with its
    two-sided Wald interval, and ``E_a / k_B`` in kelvin: ``{"value", "ci",
    "kelvin", "level", "method"}``. None for a life model SurPyval gives
    none for."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            e = model.activation_energy(alpha_ci=1.0 - confidence)
    except Exception:  # noqa: BLE001 - not thermal, or no covariance
        left_out("alt.activation_energy")
        return None
    value = _finite_or_none(e.get("activation_energy"))
    if value is None:
        return None
    lo, hi = _finite_or_none(e.get("lower")), _finite_or_none(e.get("upper"))
    return {
        "value": value,
        "ci": [lo, hi] if lo is not None and hi is not None else None,
        "kelvin": _finite_or_none(e.get("kelvin")),
        "level": confidence,
        "method": "wald",
    }


def common_shape(model) -> Optional[dict]:
    """SurPyval's likelihood-ratio test that the shape is the same at every
    tested stress (``common_shape_test()``, Nelson 1990: each level's own
    shape against one shape for all, chi-squared on k - 1 degrees of
    freedom; a level with fewer than two failures is left out). ``{"computed":
    True, "statistic", "df", "p", "parameter", "common_shape", "shapes":
    [{"stress", "shape"}], "left_out": [{"stress", "failures"}]}``; ``{"computed":
    False, "detail"}`` where SurPyval can't run it (it says why); None for a
    distribution with no shape (the exponential)."""
    if len(list(getattr(model.distribution, "parameter_names", []) or [])) < 2:
        return None
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            t = model.common_shape_test()
    except ValueError as exc:
        return {"computed": False, "detail": _plain_text(str(exc)).rstrip(".")}
    return {
        "computed": True,
        "statistic": _finite_or_none(t.get("statistic")),
        "df": int(t.get("df")),
        "p": _finite_or_none(t.get("p_value")),
        "parameter": t.get("parameter"),
        "common_shape": _finite_or_none(t.get("common_shape")),
        "shapes": [{"stress": [float(v) for v in k], "shape": _finite_or_none(v)}
                   for k, v in (t.get("shapes") or {}).items()],
        "left_out": [{"stress": [float(v) for v in k], "failures": int(v)}
                     for k, v in (t.get("left_out") or {}).items()],
    }


def _life_band(model, G: np.ndarray, life: np.ndarray, confidence: float = rule.LEVEL) -> dict | None:
    """A two-sided Wald band on the life along a life-stress line (the delta
    method on the log life at each point, as :func:`life_at_use_interval`),
    so the chart shows how soft the extrapolated end is: ``{lower, upper,
    level}``, or None where the fit has no usable covariance."""
    from scipy.stats import norm

    z = float(norm.ppf(0.5 + confidence / 2.0))
    lower, upper = [], []
    for row, value in zip(G, life):
        se = _log_life_se(model, np.atleast_2d(row), float(value))
        if se is None:
            return None
        with np.errstate(all="ignore"):
            lo, hi = float(value * np.exp(-z * se)), float(value * np.exp(z * se))
        lower.append(lo if np.isfinite(lo) else None)
        upper.append(hi if np.isfinite(hi) else None)
    return {"lower": lower, "upper": upper, "level": confidence}


def _use_row(use_stress, life_model_id: str) -> np.ndarray:
    Zuse = np.atleast_2d(np.asarray(use_stress, dtype=float))
    if Zuse.shape[0] != 1 or Zuse.shape[1] != LIFE_MODELS[life_model_id]["n_stress"]:
        raise FitError("Use-stress dimensions don't match the fitted model.")
    if not np.all(np.isfinite(Zuse)):
        raise FitError("Use-level stresses must be finite numbers.")
    return Zuse


def _mission_time(value) -> float:
    try:
        t = float(value)
    except (TypeError, ValueError):
        raise FitError("The mission time must be a number.") from None
    if not np.isfinite(t) or t <= 0:
        raise FitError("The mission time must be a positive number.")
    return t


def check_method(method: Optional[str]) -> str:
    m = (method or "wald").strip().lower()
    if m not in BOUND_METHODS:
        raise FitError(f"Unknown bounds method '{method}'. Choose one of: {', '.join(BOUND_METHODS)}.")
    return m


def check_confidence(confidence) -> float:
    try:
        c = float(confidence)
    except (TypeError, ValueError):
        raise FitError("The confidence level must be a number between 0 and 1.") from None
    if not 0.5 <= c < 1.0:
        raise FitError("The confidence level must be at least 0.5 and below 1 (e.g. 0.9 or 0.95).")
    return c


def check_n_boot(n_boot) -> int:
    try:
        n = int(n_boot)
    except (TypeError, ValueError):
        raise FitError("n_boot must be a whole number.") from None
    if not 100 <= n <= MAX_N_BOOT:
        raise FitError(f"n_boot must be between 100 and {MAX_N_BOOT}.")
    return n


def _quantiles(model, Zuse: np.ndarray, probs: list) -> list:
    """B-lives from SurPyval's quantile function (``qf``, 0.23), None where it
    gives none."""
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            q = np.asarray(model.qf(np.asarray(probs, dtype=float), Zuse), dtype=float).ravel()
    except Exception:  # noqa: BLE001 - fall back to the grid
        left_out("alt._quantiles")
        return [None] * len(probs)
    return [float(v) if np.isfinite(v) else None for v in q]


def has_data(model) -> bool:
    """Whether a live model still holds the data it was fitted to: the
    likelihood-ratio and bootstrap bounds need it; a model rehydrated from
    its saved dict doesn't keep it."""
    return getattr(model, "data", None) is not None


def n_failures(model) -> Optional[float]:
    """Failures (and inspection-interval failures) the model was fitted to."""
    data = getattr(model, "data", None)
    try:
        c = np.asarray(data.c if hasattr(data, "c") else data["c"]).ravel()
        n = np.asarray(data.n if hasattr(data, "n") else data["n"], dtype=float).ravel()
        return float(n[np.isin(c, (0, 2))].sum())
    except Exception:  # noqa: BLE001
        left_out("alt.n_failures")
        return None


#: The probability at which each distribution's quantile *is* its
#: characteristic life (the scale the life-stress model replaces), whatever
#: the shape: 1 - 1/e for the Weibull and the exponential, the median for the
#: lognormal and the normal. The gamma's depends on its fitted shape, so it
#: has none.
_LIFE_QUANTILE = {
    "Weibull": 1.0 - math.exp(-1.0),
    "Exponential": 1.0 - math.exp(-1.0),
    "LogNormal": 0.5,
    "Normal": 0.5,
}


_NO_LIFE_RANGE = "No range on the life at the use stress: "


_METHOD_WORDS = {"wald": "Wald", "lr": "likelihood-ratio", "bootstrap": "bootstrap"}


def _log_life_se(model, Zuse: np.ndarray, life_use: float) -> Optional[float]:
    """The standard error of ``ln(life at the use stress)`` by the delta
    method: ``sqrt(g' V g)``, with ``V`` the fit's covariance of the
    life-stress coefficients (:meth:`covariance`, the one the Wald intervals
    on the coefficients use) and ``g`` the gradient of the log life in them
    (central differences, each step relative to its coefficient: SurPyval
    reports Arrhenius' ``b`` near 1e-6). None where there is no usable
    covariance or the life isn't a positive number."""
    phi = getattr(getattr(model, "reg_model", None), "phi", None)
    if not callable(phi) or not np.isfinite(life_use) or life_use <= 0:
        return None
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            coeffs = np.asarray(model.params, dtype=float)[k_dist:]
            cov = np.asarray(model.covariance(), dtype=float)[k_dist:, k_dist:]

            def log_life(q):
                return math.log(float(np.asarray(phi(Zuse, *q), dtype=float).ravel()[0]))

            # The life model alone must give the life the page shows: it
            # wouldn't for a model that keeps its coefficients on another
            # footing, and then there is no range rather than a wrong one.
            if cov.shape != (coeffs.size, coeffs.size) or not math.isclose(
                    log_life(coeffs), math.log(life_use), rel_tol=1e-9, abs_tol=1e-9):
                return None
            grad = np.zeros(coeffs.size)
            for i, value in enumerate(coeffs):
                h = float(np.finfo(float).eps) ** (1.0 / 3.0) * (abs(float(value)) or 1.0)
                up, down = coeffs.copy(), coeffs.copy()
                up[i], down[i] = value + h, value - h
                grad[i] = (log_life(up) - log_life(down)) / (2.0 * h)
            var = float(grad @ cov @ grad)
    except Exception:  # noqa: BLE001 - no covariance, or a life that isn't positive beside the estimate
        left_out("alt._log_life_se")
        return None
    return math.sqrt(var) if np.isfinite(var) and var >= 0 else None


def life_at_use_interval(model, Zuse: np.ndarray, life_use: float, confidence: float,
                         method: str = "wald", **boot) -> tuple:
    """A two-sided interval on the life at the use stress (the characteristic
    life :func:`_characteristic_life` gives there), as ``(ci, note)``:
    ``[lower, upper]`` and None, or None and the reason there is none.

    * ``wald``: the delta method on the log of the life, so both limits stay
      positive: ``life · exp(± z · se)``, ``se`` from :func:`_log_life_se`.
    * ``lr`` and ``bootstrap``: SurPyval's ``quantile_cb`` (as the B-lives)
      at the probability whose quantile is the characteristic life
      (:data:`_LIFE_QUANTILE`); a gamma model has no such probability, so no
      range by these two.
    """
    from scipy.stats import norm

    if not np.isfinite(life_use) or life_use <= 0:
        return None, _NO_LIFE_RANGE + "the life there isn't a positive number."
    if method == "wald":
        se = _log_life_se(model, Zuse, life_use)
        if se is None:
            return None, _NO_LIFE_RANGE + "the fit has no usable covariance for its life-stress coefficients."
        half = float(norm.ppf(0.5 + confidence / 2.0)) * se
        with np.errstate(all="ignore"):
            ci = [float(life_use * np.exp(-half)), float(life_use * np.exp(half))]
        if not (np.all(np.isfinite(ci)) and ci[0] > 0):
            return None, _NO_LIFE_RANGE + "it is too wide to state."
        return ci, None
    p = _LIFE_QUANTILE.get(getattr(getattr(model, "distribution", None), "name", None))
    if p is not None:
        # Only where that quantile is the life shown, to the last digits.
        q = _quantiles(model, Zuse, [p])[0]
        if q is None or not math.isclose(q, life_use, rel_tol=1e-6):
            p = None
    if p is None:
        return None, (_NO_LIFE_RANGE + f"the {_METHOD_WORDS[method]} method has none for this distribution. "
                      "The Wald method gives one.")
    try:
        with np.errstate(all="ignore"):
            ci = np.asarray(model.quantile_cb(np.array([p]), Zuse, alpha_ci=1.0 - confidence, bound="two-sided",
                                              method=method, **boot), dtype=float).ravel()
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, in the app's words
        left_out("alt.life_at_use_interval")
        return None, _NO_LIFE_RANGE + _plain_warning(str(exc).strip() or type(exc).__name__)
    if ci.size != 2 or not np.all(np.isfinite(ci)) or not 0 < ci[0] <= ci[1]:
        return None, _NO_LIFE_RANGE + f"the {_METHOD_WORDS[method]} method found none."
    return [float(ci[0]), float(ci[1])], None


def use_level_bounds(
    model,
    use_stress: list,
    life_model_id: str,
    *,
    method: str = "wald",
    confidence: float = DEFAULT_CONFIDENCE,
    mission_time: Optional[float] = None,
    t_max: Optional[float] = None,
    n_boot: int = DEFAULT_N_BOOT,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    """Confidence bounds at a use-level stress from SurPyval 0.23 (#231):

    * ``band``: a two-sided band on the reliability R(t) over ``[0, t_max]``
      (``cb``);
    * ``b_lives``: the B10 and B1 lives with a one-sided *lower* bound
      (``quantile_cb``): the life that, with this confidence, at least 90%
      (99%) of units reach;
    * ``mission``: R(mission_time) with its one-sided lower bound (``cb``);
    * ``coefficients``: two-sided intervals on the distribution's shape and
      the life-stress coefficients (``param_cb``);
    * ``characteristic_life``: the life at the use stress with a two-sided
      interval, ``ci`` (:func:`life_at_use_interval`); where it has none,
      ``ci`` is null and ``note`` says why.

    ``method`` is ``wald`` (default), ``lr`` or ``bootstrap``; the last two
    need the data the model was fitted to (:func:`has_data`), and the
    bootstrap can't take left- or interval-censored data. Raises
    :class:`FitError` with a plain reason when the bounds can't be had.
    """
    method = check_method(method)
    confidence = check_confidence(confidence)
    Zuse = _use_row(use_stress, life_model_id)
    if mission_time is not None:
        mission_time = _mission_time(mission_time)
    alpha = 1.0 - confidence
    boot = {}
    if method == "bootstrap":
        boot = {"n_boot": check_n_boot(n_boot), "random_state": int(seed)}
    if method != "wald" and not has_data(model):
        raise FitError(f"{METHOD_NAMES[method]} bounds need the data the model was fitted to.")
    if method == "bootstrap" and getattr(model, "data", None) is not None:
        c = np.asarray(getattr(model.data, "c", None) if hasattr(model.data, "c") else model.data["c"])
        if np.any(np.isin(c, (-1, 2))):
            raise FitError("Bootstrap bounds aren't available for inspection (interval-censored) or "
                           "left-censored data: a resample would need inspection times the data don't "
                           "record. Use the Wald or likelihood-ratio method.")
    life_use = float(_characteristic_life(model, Zuse)[0])
    if t_max is None:
        t_max = _grid_extent(model, Zuse, life_use, target=0.999)
    grid = np.linspace(0.0, float(t_max), BAND_POINTS[method])

    caught_all = []
    try:
        with np.errstate(all="ignore"), collect_warnings() as caught:
            band = np.asarray(model.cb(grid, Zuse, on="sf", alpha_ci=alpha, bound="two-sided",
                                       method=method, **boot), dtype=float).reshape(-1, 2)
            probs = np.array([0.1, 0.01])
            q_hat = np.asarray(model.qf(probs, Zuse), dtype=float).ravel()
            q_lo = np.asarray(model.quantile_cb(probs, Zuse, alpha_ci=alpha, bound="lower",
                                                method=method, **boot), dtype=float).ravel()
            mission = None
            if mission_time is not None:
                r_hat = float(np.asarray(model.sf(np.array([mission_time]), Zuse), dtype=float).ravel()[0])
                r_lo = float(np.asarray(model.cb(np.array([mission_time]), Zuse, on="sf", alpha_ci=alpha,
                                                 bound="lower", method=method, **boot),
                                        dtype=float).ravel()[0])
                mission = {"time": mission_time, "reliability": r_hat, "lower": r_lo}
        caught_all.extend(caught)
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, in the app's words
        reason = _plain_warning(str(exc).strip() or type(exc).__name__)
        raise FitError(f"No {METHOD_NAMES[method].lower()} bounds for this model: {reason}") from exc

    names = list(getattr(model, "parameter_names", []) or [])
    k_dist = int(getattr(model, "k_dist", 1) or 1)
    with collect_warnings() as caught:
        coefficients = []
        life_name = getattr(model, "life_parameter", None) or (names[0] if names else None)
        for i, name in enumerate(names):
            if i < k_dist and name == life_name:
                continue  # the substituted scale: the life-stress relation itself (the gamma's is beta)
            coefficients.append({
                "name": name,
                "value": float(np.asarray(model.params, dtype=float)[i]),
                "kind": "shape" if i < k_dist else "life_stress",
                "ci": param_interval(model, name, confidence, method, **boot),
            })
        life_ci, life_note = life_at_use_interval(model, Zuse, life_use, confidence, method, **boot)
    caught_all.extend(caught)

    warnings_out = []
    for w in caught_all:
        text = _plain_warning(str(w.message))
        if issubclass(w.category, (DeprecationWarning, FutureWarning)) or text in warnings_out:
            continue
        if issubclass(w.category, RuntimeWarning) and "invalid value" in text:
            continue
        warnings_out.append(text)
    fails = n_failures(model)
    if fails is not None and fails < FEW_FAILURES:
        warnings_out.insert(0, (
            f"Only {fails:g} failures. With this few, no bound method holds its stated confidence when "
            "extrapolating to the use stress: in SurPyval's study of an accelerated test extrapolated 40 °C "
            "below its coolest cell, 90% bounds covered 71-87% of the time with 11 failures, against "
            "88-90% with 46. Read these bounds as optimistic."))

    def _f(v):
        v = float(v)
        return v if np.isfinite(v) else None

    return _json_safe({
        "method": method,
        "method_name": METHOD_NAMES[method],
        "confidence": confidence,
        **({"n_boot": boot["n_boot"], "seed": boot["random_state"]} if boot else {}),
        "use_stress": [float(v) for v in Zuse.ravel()],
        "band": {"x": grid.tolist(), "lower": [_f(v) for v in band[:, 0]],
                 "upper": [_f(v) for v in band[:, 1]], "two_sided": True},
        "b_lives": {
            "b10": {"value": _f(q_hat[0]), "lower": _f(q_lo[0])},
            "b1": {"value": _f(q_hat[1]), "lower": _f(q_lo[1])},
        },
        "mission": mission,
        "coefficients": coefficients,
        "characteristic_life": {"value": _f(life_use), "ci": life_ci,
                                **({"note": life_note} if life_note else {})},
        "warnings": warnings_out,
        "note": (f"Two-sided {confidence * 100:g}% band on R(t); B-lives and the mission reliability "
                 f"carry one-sided {confidence * 100:g}% lower bounds; intervals on the parameters are "
                 f"two-sided {confidence * 100:g}%. Method: {METHOD_NAMES[method]}."),
    })


def _grid_extent(model, Z: np.ndarray, life: float, target: float) -> float:
    """A time span at stress ``Z`` that reaches ``ff = target`` — start from the
    characteristic life and double until the tail is covered (capped)."""
    hi = life * 4.0 if np.isfinite(life) and life > 0 else 1.0
    Z = np.atleast_2d(Z)
    for _ in range(8):
        grid = np.linspace(0.0, hi, 256)
        with np.errstate(all="ignore"):
            ff = np.asarray(model.ff(grid, np.repeat(Z, grid.size, axis=0)), dtype=float)
        if np.nanmax(ff) >= target:
            break
        hi *= 2.0
    return float(hi)


def _invert_ff(grid: np.ndarray, ff: np.ndarray, p: float):
    """The time at which ff first reaches ``p`` (a BX life), by grid inversion."""
    idx = int(np.searchsorted(ff, p))
    if idx <= 0 or idx >= grid.size:
        return None
    # Linear interpolation between the bracketing grid points.
    f0, f1 = ff[idx - 1], ff[idx]
    if f1 == f0:
        return float(grid[idx])
    frac = (p - f0) / (f1 - f0)
    return float(grid[idx - 1] + frac * (grid[idx] - grid[idx - 1]))
