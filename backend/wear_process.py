"""Wear processes on the Degradation page: wear that builds up in random steps
(a gamma process, which only grows) or wanders with a drift (a Wiener process,
which can dip), fitted to each item's readings, with a failure limit.

Unlike a path model, a process doesn't give every item a curve of its own: the
whole population shares two parameters, read off the increments between each
item's readings. An item's life is the time its wear takes to first reach the
limit from where it started (the first passage). SurPyval fits both
(``GammaProcess.fit`` / ``WienerProcess.fit``); this module turns the fit into
the page's numbers:

* the two parameters with 90% two-sided Wald intervals (SurPyval's, on the log
  scale so they stay positive) and the mean wear rate;
* the time-to-limit distribution: reliability with its 90% two-sided band, and
  B50, B10 and B1, B10 and B1 with 90% one-sided lower bounds (the life we're
  90% sure is at least that: where the 90% upper bound on the chance of having
  reached the limit crosses 10% or 1%);
* the RBD wear block it plugs into (``backend/services/rbd_wear.py``).

``y0`` is a new part's wear. When it is given, every item is taken to start at
it at time 0, so the step from (0, y0) to an item's first reading counts as an
increment too (an item already read at time 0 keeps its own reading). Left
blank, SurPyval estimates it, and only the steps between readings count.

Falling signals (a pad's thickness down to a minimum) are fitted as wear lost:
the readings, the limit and y0 change sign, so the process still grows.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

from backend import levels as rule
from backend.fitting import FitError, _json_safe, surpyval_unit
from backend.units import canonical_unit

PROCESSES = ("gamma", "wiener")
PROCESS_NAMES = {"gamma": "Gamma process (wear only grows)", "wiener": "Wiener process (wear can dip)"}
_PARAM_WORDS = {
    "alpha": "shape per unit of time",
    "beta": "rate per unit of wear",
    "mu": "drift per unit of time",
    "sigma": "spread per square root of time",
}
B_LIVES = (0.5, 0.1, 0.01)
_GRID = 200
# Where the chance of having reached the limit is below this, SurPyval's Wald
# band (on the logit of F) is rounding noise: at F near 1e-14 it can read 1 at
# isolated points. There the band is taken as the curve itself; every bound
# the page reads (B10, B1, the 90% band) lies far above it.
_F_NOISE = 1e-9


def _surpyval(process: str):
    from surpyval.degradation import GammaProcess, WienerProcess

    return GammaProcess if process == "gamma" else WienerProcess


def direction(x, y, i, threshold: float) -> int:
    """+1 when the wear rises towards the limit, -1 when it falls to it: the
    limit below where the items start and their readings mostly falling."""
    starts, change = [], 0.0
    for u in np.unique(i):
        m = i == u
        order = np.argsort(x[m])
        yy = y[m][order]
        starts.append(yy[0])
        change += yy[-1] - yy[0]
    return -1 if threshold < float(np.median(starts)) and change < 0 else 1


def prepared(x, y, i, threshold: float, y0: Optional[float]) -> dict:
    """The readings as the fit takes them: with the start (0, y0) for each item
    not already read at time 0 when ``y0`` is given, and sign-flipped for a
    falling signal. ``{x, y, i, threshold, y0, sign, n_start}``."""
    x, y, i = np.asarray(x, float), np.asarray(y, float), np.asarray(i)
    sign = direction(x, y, i, threshold)
    added = 0
    if y0 is not None:
        xs, ys, is_ = [x], [y], [i]
        for u in np.unique(i):
            if not np.any((i == u) & (x <= 0)):
                xs.append(np.array([0.0]))
                ys.append(np.array([float(y0)]))
                is_.append(np.array([u], dtype=i.dtype))
                added += 1
        x, y, i = np.concatenate(xs), np.concatenate(ys), np.concatenate(is_)
    return {"x": x, "y": sign * y, "i": i, "threshold": sign * float(threshold),
            "y0": None if y0 is None else sign * float(y0), "sign": sign, "n_start": added}


def fit_model(process: str, x, y, i, threshold: float, y0: Optional[float] = None, unit: str = ""):
    """SurPyval's fitted process and the prepared readings."""
    if process not in PROCESSES:
        raise FitError(f"Unknown wear process '{process}'. Choose gamma (wear only grows) or wiener (it can dip).")
    p = prepared(x, y, i, threshold, y0)
    if p["y0"] is not None and not p["threshold"] > p["y0"]:
        raise FitError("The wear limit must lie beyond a new part's wear, in the direction the readings move.")
    try:
        model = _surpyval(process).fit(p["x"], p["y"], p["i"], threshold=p["threshold"], y0=p["y0"],
                                       unit=surpyval_unit(unit))
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, in plain words
        text = str(exc).strip() or type(exc).__name__
        if process == "gamma" and "decreas" in text.lower():
            raise FitError("A gamma process needs wear that only grows, and some readings go down: fit a Wiener "
                           "process (wear can dip) instead.") from exc
        raise FitError(text) from exc
    return model, p


def _num(v) -> Optional[float]:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _first_crossing(t, f, target: float) -> Optional[float]:
    """Where a rising curve ``f`` over ``t`` first reaches ``target`` (linear between points)."""
    for k in range(1, len(t)):
        a, b = f[k - 1], f[k]
        if np.isfinite(a) and np.isfinite(b) and a < target <= b:
            return float(t[k - 1] + (target - a) / (b - a) * (t[k] - t[k - 1]))
    return None


def life_numbers(model) -> dict:
    """The time-to-limit distribution: reliability with its 90% two-sided band
    on a grid, the mean life, and the B-lives with 90% one-sided lower bounds."""
    hi = _num(model.qf(np.array([0.995]))[0])
    if not hi or hi <= 0:
        raise FitError("The fitted process never reaches the limit, so it has no time to failure.")
    grid = np.linspace(0.0, hi, _GRID)
    sf = np.asarray(model.sf(grid), dtype=float)
    curves = {"x": grid.tolist(), "sf": [_num(v) for v in sf], "alpha_ci": rule.ALPHA,
              "level": 1.0 - rule.ALPHA, "side": "two-sided"}
    try:
        cb = np.asarray(model.cb(grid, on="sf", alpha_ci=rule.ALPHA, bound="two-sided"), dtype=float)
        noise = (1.0 - sf) < _F_NOISE
        lo = np.where(noise, sf, cb[:, 0])
        up = np.where(noise, sf, cb[:, 1])
        curves["lower"] = [_num(v) for v in np.fmax.accumulate(lo[::-1])[::-1]]
        curves["upper"] = [_num(v) for v in np.fmin.accumulate(up)]
    except Exception:  # noqa: BLE001 - the curve reads without its band
        pass
    # The 90% one-sided upper bound on F (the chance of having reached the
    # limit) on a finer grid, for the B-lives' lower bounds.
    fine = np.linspace(0.0, hi, 2000)
    try:
        f_up = np.asarray(model.cb(fine, on="ff", alpha_ci=rule.ALPHA, bound="upper"), dtype=float).ravel()
        f_pt = np.asarray(model.ff(fine), dtype=float).ravel()
        f_up = np.where(np.isfinite(f_up) & (f_pt >= _F_NOISE), f_up, np.nan_to_num(f_pt))
        f_up = np.fmax.accumulate(f_up)
    except Exception:  # noqa: BLE001
        f_up = None
    q = np.asarray(model.qf(np.array(B_LIVES)), dtype=float)
    b_lives = []
    for p, value in zip(B_LIVES, q):
        row = {"p": p, "value": _num(value)}
        if p < 0.5:
            row["lower"] = _first_crossing(fine, f_up, p) if f_up is not None else None
            row["level"] = 1.0 - rule.ALPHA
            row["side"] = "lower"
        b_lives.append(row)
    return {"curves": curves, "b_lives": b_lives, "mean": _num(model.mean())}


def parameters(model) -> list:
    out = []
    for name in model.parameter_names:
        ci = None
        try:
            c = np.asarray(model.param_cb(name, alpha_ci=rule.ALPHA, bound="two-sided"), dtype=float).ravel()
            if c.size == 2 and np.all(np.isfinite(c)):
                ci = [float(c[0]), float(c[1])]
        except Exception:  # noqa: BLE001 - no covariance: the value alone
            ci = None
        out.append({"name": name, "words": _PARAM_WORDS.get(name, name), "value": float(getattr(model, name)),
                    "ci": ci, "level": 1.0 - rule.ALPHA, "side": "two-sided"})
    return out


def mean_rate(process: str, params: dict) -> float:
    """Mean wear per unit of time: alpha / beta (gamma), mu (Wiener)."""
    return params["alpha"] / params["beta"] if process == "gamma" else params["mu"]


def wear_block(process: str, params: dict, threshold: float, y0: float, unit: str, level_unit: str,
               sign: int = 1) -> dict:
    """The RBD wear block this model is (``backend/services/rbd_wear.py``). A
    falling signal's block counts wear lost from a new part's level."""
    names = ("alpha", "beta") if process == "gamma" else ("mu", "sigma")
    start = float(y0 or 0.0)
    limit = float(threshold)
    if sign < 0:
        limit, start = start - limit, 0.0  # wear lost from new to the limit
    block = {"kind": "wear", "process": process, names[0]: float(params[names[0]]),
             names[1]: float(params[names[1]]), "threshold": limit, "unit": unit}
    if start:
        block["y0"] = start
    if level_unit:
        block["level_unit"] = level_unit
    return block


def fit(df, mapping: dict, threshold, process: str, y0=None, unit: str = "", measurement_unit: str = ""):
    """Fit a wear process to the readings (``mapping``: i, x, y) and build the
    page's payload. Returns ``(payload, model)``."""
    from backend.degradation import build_inputs

    try:
        threshold = float(threshold)
    except (TypeError, ValueError):
        raise FitError("Threshold must be a number.") from None
    if not math.isfinite(threshold):
        raise FitError("Threshold must be finite.")
    if y0 not in (None, ""):
        try:
            y0 = float(y0)
        except (TypeError, ValueError):
            raise FitError("A new part's wear must be a number.") from None
    else:
        y0 = None
    x, y, i = build_inputs(df, mapping)
    model, p = fit_model(process, x, y, i, threshold, y0, unit)
    if getattr(model, "maximum", "verified") not in (None, "verified"):
        raise FitError("The fit didn't reach a verified maximum: the readings can't pin the process down "
                       "(a gauge coarser than the wear between readings, or too few readings).")
    params = parameters(model)
    pv = {q["name"]: q["value"] for q in params}
    sign = p["sign"]
    fitted_y0 = float(getattr(model, "y0", 0.0) or 0.0) * sign
    life = life_numbers(model)
    units = []
    for u in np.unique(i):
        m = i == u
        order = np.argsort(x[m])
        units.append({"id": str(u), "scatter": {"x": x[m][order].tolist(), "y": y[m][order].tolist()}})
    rate = mean_rate(process, pv)
    horizon = (life["curves"]["x"] or [0.0])[-1]
    mean_path = {"x": [0.0, horizon], "y": [fitted_y0, fitted_y0 + sign * rate * horizon]}
    gof = []
    for key, label, val in (("log_likelihood", "Log-likelihood", model.log_likelihood),
                            ("aic", "AIC", model.aic()), ("bic", "BIC", model.bic())):
        v = _num(val)
        if v is not None:
            gof.append({"id": key, "label": label, "value": v})
    n_inc = int(sum(max(int(np.sum(p["i"] == u)) - 1, 0) for u in np.unique(p["i"])))
    payload = {
        "kind": "degradation",
        "model_type": "process",
        "process": process,
        "process_name": PROCESS_NAMES[process],
        "threshold": threshold,
        "y0": fitted_y0,
        "y0_given": y0 is not None,
        "falling": sign < 0,
        "unit": canonical_unit(unit),
        "measurement_unit": (measurement_unit or "").strip(),
        "n_units": int(len(np.unique(i))),
        "n_measurements": int(len(x)),
        "n_increments": n_inc,
        "n_start_readings": p["n_start"],
        "params": params,
        "mean_rate": rate,
        "units": units,
        "mean_path": mean_path,
        "gof": gof,
        "life": life,
        "wear_block": wear_block(process, pv, threshold, fitted_y0, canonical_unit(unit),
                                 (measurement_unit or "").strip(), sign),
    }
    return _json_safe(payload), model


def from_params(process: str, params: dict, threshold, y0=None, unit: str = "", measurement_unit: str = ""):
    """A wear process typed in from its two parameters (gamma: alpha, the shape per unit of time,
    and beta, the rate per unit of wear; Wiener: mu and sigma), a failure limit and a new part's
    wear (0 when blank). A limit below the new part's wear is a falling signal (a thickness worn
    down), counted as wear lost, as a fit does. Same payload as :func:`fit` without the data's parts
    (no bounds: no covariance). Returns ``(payload, model)``. Raises FitError."""
    from surpyval.degradation import GammaProcessModel, WienerProcessModel

    if process not in PROCESSES:
        raise FitError(f"Unknown wear process '{process}'. Choose gamma (wear only grows) or wiener (it can dip).")
    names = ("alpha", "beta") if process == "gamma" else ("mu", "sigma")
    given = {str(k).strip(): v for k, v in (params or {}).items()}
    unknown, missing = sorted(set(given) - set(names)), [n for n in names if n not in given]
    if unknown or missing:
        raise FitError(f"A {process} process takes {', '.join(names)}"
                       + (f"; missing {', '.join(missing)}" if missing else "")
                       + (f"; unknown {', '.join(unknown)}" if unknown else "") + ".")
    a, b = (_num(given[n]) for n in names)
    if a is None or b is None or b <= 0 or (process == "gamma" and a <= 0):
        raise FitError(f"{names[0]} and {names[1]} must be numbers above 0"
                       + (" (mu may be any number)." if process == "wiener" else "."))
    limit, start = _num(threshold), _num(0.0 if y0 in (None, "") else y0)
    if limit is None or start is None:
        raise FitError("The wear limit and a new part's wear must be numbers.")
    if limit == start:
        raise FitError("The wear limit must differ from a new part's wear.")
    sign = 1 if limit > start else -1
    cls = GammaProcessModel if process == "gamma" else WienerProcessModel
    model = cls(a, b, sign * limit, y0=sign * start)
    try:
        model.unit = canonical_unit(unit) or None
    except Exception:  # noqa: BLE001 - the unit is a label
        pass
    pv = {names[0]: a, names[1]: b}
    params_out = [{"name": n, "words": _PARAM_WORDS.get(n, n), "value": pv[n], "ci": None,
                   "level": 1.0 - rule.ALPHA, "side": "two-sided"} for n in names]
    life = life_numbers(model)
    rate = mean_rate(process, pv)
    horizon = (life["curves"]["x"] or [0.0])[-1]
    payload = {
        "kind": "degradation",
        "model_type": "process",
        "process": process,
        "process_name": PROCESS_NAMES[process],
        "threshold": limit,
        "y0": start,
        "y0_given": True,
        "falling": sign < 0,
        "unit": canonical_unit(unit),
        "measurement_unit": (measurement_unit or "").strip(),
        "n_units": 0,
        "n_measurements": 0,
        "n_increments": 0,
        "n_start_readings": 0,
        "params": params_out,
        "mean_rate": rate,
        "units": [],
        "mean_path": {"x": [0.0, horizon], "y": [start, start + sign * rate * horizon]},
        "gof": [],
        "life": life,
        "wear_block": wear_block(process, pv, limit, start, canonical_unit(unit),
                                 (measurement_unit or "").strip(), sign),
        "params_only": True,
    }
    return _json_safe(payload), model
