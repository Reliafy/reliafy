"""The charts and tables of a fitted accelerated-life model: the life-stress plot, the probability plot
with each stress level's own fit, and the goodness-of-fit rows."""

from __future__ import annotations

from collections import OrderedDict

import numpy as np

from backend import levels as rule
from backend.fitting import failure_positions_mask
from backend.optional import left_out
from backend.services.method_labels import note_fit
from backend.warn_capture import ignore_warnings
from backend.stats.alt.inputs import is_interval
from backend.stats.alt.models import (
    _characteristic_life,
    _dist_name,
    dist_params_at,
    life_index,
    param_to_life,
    shape_indices,
)
from backend.stats.alt.wording import _num


def _unique_rows(Z: np.ndarray):
    """Unique stress rows and their counts, order-stable by first appearance."""
    Z = np.atleast_2d(Z)
    seen: "OrderedDict[tuple, int]" = OrderedDict()
    for row in Z:
        key = tuple(np.round(row, 9).tolist())
        seen[key] = seen.get(key, 0) + 1
    rows = np.array([list(k) for k in seen.keys()], dtype=float)
    counts = np.array(list(seen.values()), dtype=int)
    return rows, counts


def _level_failures(inputs: dict, uniq: np.ndarray) -> np.ndarray:
    """The failures at each tested level (``uniq``'s rows): the rows not
    right-censored (seen to fail, found failed between inspections, or
    before the first), weighted by their counts."""
    Z = np.atleast_2d(np.asarray(inputs["Z"], dtype=float))
    c = inputs.get("c")
    failed = np.ones(Z.shape[0]) if c is None else (np.asarray(c) != 1).astype(float)
    n = inputs.get("n")
    if n is not None:
        failed = failed * np.asarray(n, dtype=float)
    keys = np.round(Z, 9)
    out = np.zeros(len(uniq))
    for i, row in enumerate(np.round(np.atleast_2d(uniq), 9)):
        out[i] = float(failed[np.all(keys == row, axis=1)].sum())
    return out


#: Levels fitted on their own (:func:`_own_fits`), at most: past this the
#: stress is continuous (each unit at its own), and no level has a fit.
_MAX_OWN_FITS = 40


def _own_fits(dist, inputs: dict, uniq: np.ndarray, failed: np.ndarray, distribution_id: str = "weibull") -> list:
    """Each tested level's distribution fitted on its own data alone (as the
    probability plot's points are placed): its own characteristic life (the
    parameter the life-stress model replaces) and shape, with 90% intervals,
    for the Diagnostics tab's "is the shape the same at every stress?" and
    "do the levels follow the life model?" charts. None for a level with
    fewer than two failures or no verified fit."""
    out: list = [None] * len(uniq)
    if len(uniq) > _MAX_OWN_FITS:
        return out
    x, Z = inputs["x"], np.round(np.atleast_2d(np.asarray(inputs["Z"], dtype=float)), 9)
    names = list(getattr(dist, "param_names", None) or getattr(dist, "parameter_names", []) or [])
    for i, row in enumerate(np.round(np.atleast_2d(uniq), 9)):
        if failed[i] < 2:
            continue
        mask = np.all(Z == row, axis=1)
        kwargs = {"x": x[mask]}
        for key in ("c", "n", "t"):
            if inputs.get(key) is not None:
                kwargs[key] = np.asarray(inputs[key])[mask]
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                fit = dist.fit(**kwargs)
        except Exception:  # noqa: BLE001 - a level too small or all censored
            left_out("alt._own_fits")
            continue
        if getattr(fit, "maximum", "verified") not in (None, "verified"):
            continue
        params = np.asarray(fit.params, dtype=float)
        if not np.all(np.isfinite(params)):
            continue
        fit_names = list(getattr(fit, "param_names", None) or names or [f"p{k}" for k in range(params.size)])

        def interval(name):
            try:
                with ignore_warnings(), np.errstate(all="ignore"):
                    ci = np.asarray(fit.param_cb(name, alpha_ci=rule.ALPHA, bound="two-sided"), dtype=float).ravel()
            except Exception:  # noqa: BLE001 - no covariance
                left_out("alt._own_fits.interval")
                return None
            return [float(ci[0]), float(ci[1])] if ci.size == 2 and np.all(np.isfinite(ci)) else None

        # On the model's scale: the characteristic life the life parameter
        # stands for (a lognormal's exp(mu), a gamma's 1/beta), its interval
        # mapped the same way (the reciprocal swaps the ends).
        li = life_index(distribution_id)
        ci = interval(fit_names[li]) if li < len(fit_names) else None
        life_ci = sorted(float(v) for v in param_to_life(distribution_id, ci)) if ci else None
        out[i] = {
            "life": float(param_to_life(distribution_id, params[li])),
            "life_ci": life_ci if life_ci and all(np.isfinite(life_ci)) else None,
            "shape": [{"name": fit_names[k], "value": float(params[k]), "ci": interval(fit_names[k])}
                      for k in shape_indices(distribution_id) if k < min(params.size, len(fit_names))],
        }
    return out


def _life_stress_plot(model, Z, uniq, life_at_uniq, entry, labels, inputs=None, primary: int = 0) -> dict:
    """Characteristic-life-vs-stress data: fitted line(s) over the stress range
    (extended below the lowest tested stress toward use level), plus the fitted
    point at each tested level. For two stresses we draw one line per unique
    level of the other stress, plotted against the ``primary`` one (0: the
    first stress, 1: the second)."""
    two = Z.shape[1] > 1
    other = 1 - primary if two else None
    zc = Z[:, primary]
    lo, hi = float(np.min(zc)), float(np.max(zc))
    span = hi - lo or max(abs(hi), 1.0)
    grid = np.linspace(lo - 0.4 * span, hi + 0.1 * span, 120)

    def line_for(secondary_val):
        if not two:
            G = grid.reshape(-1, 1)
        else:
            G = np.empty((grid.size, 2))
            G[:, primary] = grid
            G[:, other] = secondary_val
        life = _characteristic_life(model, G)
        keep = np.isfinite(life) & (life > 0)
        return {
            "stress": grid[keep].tolist(),
            "life": life[keep].tolist(),
            "secondary": None if not two else float(secondary_val),
        }

    if not two:
        lines = [line_for(None)]
    else:
        sec_levels = sorted({float(v) for v in np.round(uniq[:, other], 9)})
        lines = [line_for(s) for s in sec_levels]

    points = [
        {"stress": float(row[primary]),
         "life": float(life) if np.isfinite(life) else None,
         "secondary": None if not two else float(row[other])}
        for row, life in zip(uniq, life_at_uniq)
    ]
    out = {
        "x_label": labels[primary],
        "y_label": "Characteristic life",
        "log_y": bool(entry["log_y"]),
        "lines": lines,
        "points": points,
        "secondary_label": labels[other] if two else None,
    }
    if inputs is not None and is_interval(inputs):
        out["observations"] = _interval_observations(inputs, primary)
    return out


# Rows drawn on the life-stress plot for inspection data, at most.
_MAX_PLOTTED_ROWS = 2000


def _interval_observations(inputs: dict, primary: int = 0) -> dict:
    """Inspection data on the life-stress plot (#237): each unit found failed
    between two inspections as a vertical range at its stress, and each one
    seen to fail at a known time as a point. Units still running aren't drawn
    (they have no failure time). Past ``_MAX_PLOTTED_ROWS`` rows an evenly
    spaced subset is drawn and ``shown`` says how many."""
    x = np.asarray(inputs["x"], dtype=float)
    s = np.asarray(inputs["Z"], dtype=float)[:, primary]
    c = inputs.get("c")
    lo, hi = x[:, 0], x[:, 1]
    if c is None:
        c = np.where(lo == hi, 0, np.where(np.isfinite(hi), 2, 1))
    c = np.asarray(c)
    ranged = (c == 2) & np.isfinite(hi) & (hi > lo)
    exact = (c == 0) & np.isfinite(lo)
    idx_r, idx_e = np.flatnonzero(ranged), np.flatnonzero(exact)
    total = idx_r.size + idx_e.size
    if total > _MAX_PLOTTED_ROWS:
        idx_r = idx_r[np.linspace(0, idx_r.size - 1, _MAX_PLOTTED_ROWS * idx_r.size // total).astype(int)] \
            if idx_r.size else idx_r
        idx_e = idx_e[np.linspace(0, idx_e.size - 1, _MAX_PLOTTED_ROWS * idx_e.size // total).astype(int)] \
            if idx_e.size else idx_e
    ranges = {"stress": [], "time": []}
    for i in idx_r:
        # One trace, segments split by gaps (null), so the plot stays light.
        ranges["stress"] += [float(s[i]), float(s[i]), None]
        # A lower bound of 0 (failed before the first inspection) is kept: the
        # app draws it to the foot of a logarithmic axis.
        ranges["time"] += [float(max(lo[i], 0.0)), float(hi[i]), None]
    return {
        "ranges": ranges,
        "failures": {"stress": s[idx_e].tolist(), "time": lo[idx_e].tolist()},
        "n_ranges": int(ranged.sum()),
        "n_failures": int(exact.sum()),
        "shown": int(idx_r.size + idx_e.size),
    }


_EPS = 1e-6


def _stress_label(row, labels) -> str:
    """Legend label for a stress level, e.g. ``Voltage (kV)=30`` or, for two
    stresses, ``Temperature (°C)=80 · Load=0.9``."""
    return " · ".join(f"{labels[j]}={_num(float(v))}" for j, v in enumerate(row))


def _probability_plot(model, dist, inputs, k_dist, uniq, life_at_uniq, labels,
                      distribution_id: str = "weibull") -> dict | None:
    """Per-stress-level probability plot on the distribution's own paper.

    For each tested stress level: the failure points (empirical plotting
    positions) as a scatter, and the model's fitted CDF for that level as a
    line — all linearised with the distribution's ``mpp`` transforms, so a good
    fit at every level plots as parallel straight lines (common shape) and the
    data hugging them confirms the fit. Returns ``None`` if the distribution has
    no probability paper.
    """
    if not (hasattr(dist, "mpp_x_transform") and hasattr(dist, "mpp_y_transform")):
        return None
    x, Z = inputs["x"], inputs["Z"]
    c = inputs.get("c")
    n = inputs.get("n")
    t = inputs.get("t")
    shape = [float(np.asarray(model.params, dtype=float)[i]) for i in shape_indices(distribution_id)]

    def tx(vals):
        return np.asarray(dist.mpp_x_transform(np.asarray(vals, dtype=float)), dtype=float)

    def ty(p):
        p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
        return np.asarray(dist.mpp_y_transform(p, *shape), dtype=float)

    series = []
    all_x, all_t = [], []
    for row, life in zip(uniq, life_at_uniq):
        if not np.isfinite(life) or life <= 0:
            continue
        mask = np.all(np.isclose(Z, row, rtol=0, atol=0), axis=1)
        xs = x[mask]
        if xs.size == 0:
            continue
        cs = c[mask] if c is not None else None
        ns = n[mask] if n is not None else None

        # Empirical plotting positions from a quick per-level fit of the base
        # distribution (positions are the data's median ranks — the line we draw
        # is the ALT model's, not this throwaway fit).
        scatter = None
        try:
            fit_kwargs = {"x": xs}
            if cs is not None:
                fit_kwargs["c"] = cs
            if ns is not None:
                fit_kwargs["n"] = ns
            if t is not None:
                fit_kwargs["t"] = t[mask]
            per_level = note_fit(dist.fit(**fit_kwargs))
            # Inspection (interval) and left-censored data have no exact
            # failure times to rank: the Turnbull estimate places them (#237).
            turnbull = xs.ndim == 2 or (cs is not None and np.any(np.isin(cs, (-1, 2))))
            pdata = per_level.get_plot_data(heuristic="Turnbull" if turnbull else "Nelson-Aalen")
            sx = np.asarray(pdata["x_"], dtype=float)
            sF = np.asarray(pdata["F"], dtype=float)
            # Only failures are plotted; censored units adjust the positions.
            keep = (np.ones(sx.size, dtype=bool) if turnbull
                    else failure_positions_mask(per_level, sx.size))
            keep &= np.isfinite(sx) & (sx > 0) & np.isfinite(sF) & (sF > 0)
            if keep.any():
                scatter = {"x": tx(sx[keep]).tolist(), "y": ty(sF[keep]).tolist()}
                all_t.extend(sx[keep].tolist())
        except Exception:  # noqa: BLE001 - a level may be too small / all-censored
            left_out("alt._probability_plot")
            scatter = None

        # Fitted line for this level: the base distribution at (characteristic
        # life, shape) evaluated over the level's time range.
        lv = dist.from_params(dist_params_at(distribution_id, model, float(life)))
        obs = np.asarray(xs, dtype=float).ravel()
        obs = obs[np.isfinite(obs) & (obs > 0)]
        lo = float(obs.min()) * 0.6 if obs.size else float(life) * 0.1
        hi = float(obs.max()) * 1.4 if obs.size else float(life) * 2.0
        grid = np.linspace(max(lo, _EPS), hi, 80)
        with np.errstate(all="ignore"):
            cdf = np.asarray(lv.ff(grid), dtype=float)
        lk = np.isfinite(cdf) & (cdf > _EPS) & (cdf < 1 - _EPS)
        line = {"x": tx(grid[lk]).tolist(), "y": ty(cdf[lk]).tolist()}
        all_t.extend(grid[lk].tolist())

        series.append({
            "label": _stress_label(row, labels),
            "stress": [float(v) for v in row],
            "scatter": scatter,
            "line": line,
        })
        all_x.extend(line["x"])

    if not series:
        return None

    # Axis ticks: real times on the (transformed) x-axis, standard probability
    # levels on the y-axis.
    t_arr = np.asarray(all_t, dtype=float)
    x_ticks = _time_ticks(dist, t_arr, tx)
    probs = [0.01, 0.05, 0.1, 0.25, 0.5, 0.9, 0.99]
    y_ticks = {
        "vals": ty(np.asarray(probs)).tolist(),
        "labels": [f"{int(p * 100)}%" if p * 100 >= 1 else f"{p * 100:g}%" for p in probs],
    }
    return {
        "distribution": _dist_name(dist),
        "series": series,
        "x_ticks": x_ticks,
        "y_ticks": y_ticks,
    }


def _time_ticks(dist, times: np.ndarray, tx) -> dict:
    """Nice real-time ticks placed on the transformed x-axis. Uses decades when
    the x-transform is logarithmic (Weibull/Lognormal/…), else linear ticks."""
    times = times[np.isfinite(times) & (times > 0)]
    if times.size == 0:
        return {"vals": [], "labels": []}
    lo, hi = float(times.min()), float(times.max())
    # Detect a log-like transform: ln stretches [1,10] by ~2.30.
    d1 = float(tx(np.array([1.0, 10.0]))[1] - tx(np.array([1.0, 10.0]))[0])
    log_like = abs(d1 - np.log(10.0)) < 1e-6
    if log_like:
        # 1-2-5 steps per decade, clipped to the data range: plain decades often
        # put only a single tick inside the plotted span.
        import math
        e0, e1 = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
        vals = [m * 10.0 ** e for e in range(e0, e1 + 1) for m in (1, 2, 5)]
        vals = [v for v in vals if lo * 0.95 <= v <= hi * 1.05]
        if len(vals) < 2:  # very narrow span — fall back to the endpoints
            vals = [lo, hi]
    else:
        vals = list(np.linspace(lo, hi, 6))
    vals = sorted(v for v in vals if v > 0)
    return {"vals": tx(np.asarray(vals)).tolist(), "labels": [_tick_label(v) for v in vals]}


def _tick_label(v: float) -> str:
    """Readable axis label: plain integers with separators up to 1e7, else 1e/sci."""
    if v >= 1 and v < 1e7 and abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}"
    return f"{v:g}"


def _gof(model) -> list:
    out = []
    for attr, label in (("aic", "AIC"), ("bic", "BIC"), ("neg_ll", "Neg. log-likelihood")):
        v = getattr(model, attr, None)
        if callable(v):
            try:
                v = v()
            except Exception:
                left_out("alt._gof")
                v = None
        if v is not None and np.isfinite(float(v)):
            out.append({"id": attr, "label": label, "value": float(v)})
    return out
