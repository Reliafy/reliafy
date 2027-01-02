"""Compare two models: which item is more reliable, on the decision metrics
and by the tests of a difference between the two samples.
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend import log_facts
from backend.fitting import nonparametric_range_message
from backend.services import model_units
from backend.units import unit_in_text

from surpyval import KaplanMeier, logrank

from backend.optional import left_out

from backend.services.decisions.strategy.common import (
    StrategyError,
    _GRID_POINTS,
    _clean,
    _life_metrics,
    _model_from_params,
    _scalar,
    fmt_num,
)


def _crossing(grid: np.ndarray, sf: np.ndarray, level: float) -> Optional[float]:
    """First time the (decreasing) survival curve drops to ``level``."""
    sf = np.asarray(sf, dtype=float)
    below = np.where(sf <= level)[0]
    if below.size == 0:
        return None
    i = int(below[0])
    if i == 0:
        return float(grid[0])
    s0, s1, t0, t1 = sf[i - 1], sf[i], grid[i - 1], grid[i]
    if s0 == s1:
        return float(t1)
    return float(t0 + (s0 - level) / (s0 - s1) * (t1 - t0))


def _side_hi(spec: dict) -> Optional[float]:
    if spec.get("kind") == "nonparametric":
        x = np.asarray(spec.get("x") or [], dtype=float)
        x = x[np.isfinite(x)]
        return float(x.max()) if x.size else None
    model, _ = _model_from_params(spec.get("distribution_id"), spec.get("params"), spec.get("extras"))
    try:
        return _scalar(model.qf(0.99))
    except NotImplementedError:
        return None  # LFP models have no quantile function; grid falls back.


def _km_quantile(km, p: float) -> Optional[float]:
    """The Kaplan-Meier step curve's own quantile: the first observed time at which
    the share failed reaches ``p`` (never a line drawn between two steps)."""
    with np.errstate(all="ignore"):
        try:
            q = float(np.ravel(np.asarray(km.qf(np.array([p])), dtype=float))[0])
        except Exception:  # noqa: BLE001 - not reached in the data: shown as a dash
            left_out("strategy._km_quantile")
            return None
    return q if np.isfinite(q) else None


def _eval_side(spec: dict, grid: np.ndarray, tau: Optional[float] = None) -> dict:
    """Evaluate one side of a comparison (parametric model or KM of raw data).

    A Kaplan-Meier side's MTTF is its restricted mean: the area under the step
    curve from 0 to ``tau`` (default its own last time), stated as ``mttf_tau``."""
    label = spec.get("label") or "Model"
    if spec.get("kind") == "nonparametric":
        raw = np.asarray(spec.get("x") or [], dtype=float)
        c = spec.get("c")
        c = None if c is None else np.asarray(c, dtype=float)
        # A time below 0, or a failure at 0, named by its place in the data:
        # the Kaplan-Meier curve would otherwise give a life below 0.
        same = c is not None and c.size == raw.size
        refused = nonparametric_range_message({"x": raw, "c": c if same else None}, "Kaplan-Meier", ranges=False)
        if refused:
            raise StrategyError(f"{label}: {refused}")
        x = raw[np.isfinite(raw)]
        if x.size == 0:
            raise StrategyError(f"{label}: no usable data values.")
        fit_kwargs: dict = {"x": x}
        if same:
            fit_kwargs["c"] = c[np.isfinite(raw)].astype(int)
        elif c is not None and c.size == x.size:
            fit_kwargs["c"] = c.astype(int)
        try:
            km = KaplanMeier.fit(**fit_kwargs)
        except Exception as exc:
            raise StrategyError(f"{label}: {exc}") from exc
        with np.errstate(all="ignore"):
            sf = np.clip(np.asarray(km.sf(grid), dtype=float), 0.0, 1.0)
        horizon = float(tau) if tau else float(np.max(x))
        with np.errstate(all="ignore"):
            rmst = float(km.mean(tau=horizon))
        return {
            "label": label,
            "kind": "nonparametric",
            "n": int(x.size),
            "sf": _clean(sf),
            "metrics": {
                "b10": _km_quantile(km, 0.10),
                "median": _km_quantile(km, 0.50),
                "mttf": rmst if np.isfinite(rmst) else None,
                "mttf_restricted": True,
                "mttf_tau": horizon,
            },
        }
    model, name = _model_from_params(spec.get("distribution_id"), spec.get("params"), spec.get("extras"))
    with np.errstate(all="ignore"):
        sf = np.clip(np.asarray(model.sf(grid), dtype=float), 0.0, 1.0)
    metrics = _life_metrics(model)
    metrics["mttf_restricted"] = False
    return {
        "label": spec.get("label") or name,
        "kind": "parametric",
        "distribution": name,
        "sf": _clean(sf),
        "metrics": metrics,
    }


@log_facts.logged("calculation", log_facts.only("compare"))
def compare_two(spec_a: dict, spec_b: dict, unit: Optional[str] = None) -> dict:
    """Compare two models' reliability so an engineer can see which item is
    more reliable. Each side is a parametric model (distribution + params) or a
    non-parametric Kaplan-Meier fit of raw data (``x`` with optional ``c``).
    """
    # A side's model in another unit of the same kind as the comparison's (B in months, the
    # comparison in days) is converted to it, never compared as if its months were days. The
    # comparison's unit is the one asked for, else side A's, else side B's.
    target = (unit or "").strip() or str(spec_a.get("unit") or "").strip() or str(spec_b.get("unit") or "").strip()
    spec_a, conv_a = _side_in_unit(spec_a, target)
    spec_b, conv_b = _side_in_unit(spec_b, target)
    his = [h for h in (_side_hi(spec_a), _side_hi(spec_b)) if h]
    hi = max(his) if his else 1.0
    grid = np.linspace(0.0, hi, _GRID_POINTS)
    # Two sets of raw data: both restricted means to the same window, the shorter record's
    # last time, so the two areas measure the same span.
    ends = [_side_hi(s) for s in (spec_a, spec_b) if s.get("kind") == "nonparametric"]
    tau = min(ends) if len(ends) == 2 and all(ends) else None
    a = _eval_side(spec_a, grid, tau)
    b = _eval_side(spec_b, grid, tau)
    out = {
        "unit": target,
        "time": grid.tolist(),
        "a": a,
        "b": b,
        "verdict": _reliability_verdict(grid, a, b, target, (spec_a, spec_b)),
        "tests": _difference_tests(spec_a, spec_b, a["label"], b["label"]),
    }
    notes = [f"{side['label']}: {model_units.used_note(conv, 'comparison')}."
             for side, conv in ((a, conv_a), (b, conv_b)) if conv is not None]
    if notes:
        out["unit_conversions"] = notes
        out["factors"] = {k: conv["factor"] for k, conv in (("a", conv_a), ("b", conv_b)) if conv is not None}
    return out


def _side_in_unit(spec: dict, unit: str) -> tuple[dict, Optional[dict]]:
    """A comparison side's parametric model in ``unit`` when its own ``unit`` converts to it."""
    if spec.get("kind") == "nonparametric" or not spec.get("unit") or not unit:
        return spec, None
    params, extras, conv = model_units.convert_spec(spec.get("distribution_id"), spec.get("params") or [],
                                                    spec.get("extras"), spec.get("unit"), unit)
    if conv is None:
        return spec, None
    return {**spec, "params": params, "extras": extras, "unit": conv["to"]}, conv


def with_life_bounds(result: dict, bounds: dict) -> dict:
    """``compare_two``'s result with each saved side's own B10, median and MTTF
    and their 90% one-sided lower bounds (``bounds``: ``{"a": {"b10": lo,
    "median": lo, "mttf": lo, "values": {...}, "credible", "note"}, ...}``, from
    the saved models' own fits), and one sentence on whether the B10s are
    clearly apart: the longer one's lower bound above the other's estimate.

    ``values`` replaces the numbers worked out from the side's parameters: a
    Bayesian update's B10 is the posterior median of B10, not the B10 of the
    posterior-median parameters, and its mean is the posterior mean life."""
    out = dict(result)
    for k in ("a", "b"):
        if bounds.get(k):
            got = bounds[k]
            metrics = {**out[k]["metrics"], **{m: v for m, v in (got.get("values") or {}).items() if v is not None}}
            out[k] = {**out[k], "metrics": metrics,
                      "lower": {m: got.get(m) for m in ("b10", "median", "mttf")},
                      **({"credible": True} if got.get("credible") else {}),
                      **({"bounds_note": got["note"]} if got.get("note") else {})}
    a, b = out["a"], out["b"]
    ea, eb = a["metrics"].get("b10"), b["metrics"].get("b10")
    la, lb = (a.get("lower") or {}).get("b10"), (b.get("lower") or {}).get("b10")
    us = f" {unit_in_text(out.get('unit'))}" if out.get("unit") else ""
    if ea and eb and (la is not None or lb is not None):
        long_, short_ = (a, b) if ea >= eb else (b, a)
        lo = (long_.get("lower") or {}).get("b10")
        # Labelled numbers only: the longer B10's lower bound against the other's estimate.
        other = f"{short_['label']}'s B10 estimate ({fmt_num(short_['metrics']['b10'])}{us})"
        if lo is not None:
            side = "above" if lo > short_["metrics"]["b10"] else "below"
            kind = "credible bound" if long_.get("credible") else "lower bound"
            text = (f"{long_['label']}'s B10 {kind} (90% one-sided): {fmt_num(lo)}{us}, {side} {other}.")
        else:
            text = (f"{long_['label']}'s B10 estimate: {fmt_num(long_['metrics']['b10'])}{us}, no bound; "
                    f"{other}.")
        out["b10_reading"] = text
    return out


_ALPHA = 0.05
_WEIGHTINGS = [
    ("log-rank", "Log-rank", "log-rank"),
    ("gehan", "Gehan–Wilcoxon", "gehan"),
    ("tarone-ware", "Tarone–Ware", "tarone-ware"),
]


def _prep_sample(spec: dict):
    """Right-censored sample (x, c) from a non-parametric spec, or None."""
    if spec.get("kind") != "nonparametric":
        return None
    x = np.asarray(spec.get("x") or [], dtype=float)
    finite = np.isfinite(x)
    x = x[finite]
    if x.size == 0:
        return None
    c = spec.get("c")
    if c is not None:
        c = np.asarray(c, dtype=float)
        c = c[finite] if c.size == finite.size else np.zeros_like(x)
    else:
        c = np.zeros_like(x)
    return x, c


def _difference_tests(spec_a: dict, spec_b: dict, la: str, lb: str) -> dict:
    """Weighted log-rank tests of whether the two samples differ significantly.

    Needs raw (right-censored) data on both sides — a parametric model alone
    has no sample to test.
    """
    sample_a = _prep_sample(spec_a)
    sample_b = _prep_sample(spec_b)
    if sample_a is None or sample_b is None:
        return {
            "available": False,
            "reason": (
                "Use raw data (non-parametric) on both sides to test whether the "
                "difference is statistically significant."
            ),
        }
    xa, ca = sample_a
    xb, cb = sample_b
    if not (np.isin(ca, [0, 1]).all() and np.isin(cb, [0, 1]).all()):
        return {
            "available": False,
            "reason": (
                "The log-rank test supports only right-censored data "
                "(censor flags 0 or 1)."
            ),
        }

    x = np.concatenate([xa, xb])
    c = np.concatenate([ca, cb]).astype(int)
    z = np.array([0] * len(xa) + [1] * len(xb))

    results = []
    for wid, label, weighting in _WEIGHTINGS:
        try:
            r = logrank(x, z, c=c, weighting=weighting)
            results.append(
                {
                    "id": wid,
                    "label": label,
                    "statistic": float(r.statistic),
                    "dof": int(r.dof),
                    "p_value": float(r.p_value),
                }
            )
        except Exception:
            left_out("strategy._difference_tests")
            continue
    if not results:
        return {"available": False, "reason": "The test could not be computed."}

    primary = next((r for r in results if r["id"] == "log-rank"), results[0])
    p = primary["p_value"]
    significant = p < _ALPHA
    failures = {"a": int(np.sum(ca == 0)), "b": int(np.sum(cb == 0))}
    if significant:
        summary = (
            f"The difference is statistically significant (log-rank p = {p:.3g} < {_ALPHA}): "
            f"a gap this large would be unusual if {la} and {lb} had the same reliability."
        )
    else:
        summary = (
            f"No statistically significant difference (log-rank p = {p:.3g} "
            f"≥ {_ALPHA}). The data don't establish that {la} and {lb} differ."
        )
    caveat = _few_failures_caveat(failures, la, lb, significant)
    if caveat:
        summary += " " + caveat
    return {
        "available": True,
        "alpha": _ALPHA,
        "primary": "log-rank",
        "significant": significant,
        "summary": summary,
        "failures": failures,
        "caveat": caveat,
        "results": results,
    }


#: Below this many failures on a side, one failure more or fewer can move a test's p across 0.05.
_FEW_FAILURES = 5


def _few_failures_caveat(failures: dict, la: str, lb: str, significant: bool) -> str | None:
    """A plain caveat when either side has only a few failures: the test rests on them."""
    few = [(n, lab) for n, lab in ((failures["a"], la), (failures["b"], lb)) if n < _FEW_FAILURES]
    if not few:
        return None
    n, lab = min(few)
    what = f"{n} failure{'s' if n != 1 else ''}"
    if significant:
        return f"This is based on {what} in {lab}: one more or fewer could change this."
    return f"This is based on {what} in {lab}: with so few, a real difference can go undetected."


def verdict_words(more, cross, la, lb, da, db, unit, early_a: bool = True) -> str:
    """The comparison as labelled numbers, no verdict: "Median life: A 4,310 vs
    B 6,484 hours; reliability curves cross at 1,200 hours." (the crossing only
    when the curves cross). ``early_a`` is kept for older callers."""
    us = f" {unit_in_text(unit)}" if unit else ""
    text = f"Median life: {la} {fmt_num(da)} vs {lb} {fmt_num(db)}{us}" if da and db else f"{la} vs {lb}"
    if more == "mixed" and cross is not None:
        text += f"; reliability curves cross at {fmt_num(cross)}{us}"
    return text + "."


def compare_headline(results: dict) -> Optional[str]:
    """A saved comparison's headline from its parts (so a comparison saved before
    the wording changed reads the same); None when the parts are missing."""
    v = (results or {}).get("verdict") or {}
    a, b = (results or {}).get("a") or {}, (results or {}).get("b") or {}
    if v.get("more_reliable") not in ("a", "b", "tie", "mixed") or not a.get("label") or not b.get("label"):
        return None
    return verdict_words(v["more_reliable"], v.get("crossover_time"), a["label"], b["label"],
                         (a.get("metrics") or {}).get("median"), (b.get("metrics") or {}).get("median"),
                         results.get("unit"))


def _refine_crossing(specs, t0: float, t1: float) -> Optional[float]:
    """Where two parametric curves cross between grid times ``t0`` and ``t1``, by a
    root-finder on the difference of their survival functions; None when either side
    is a step curve (raw data) or the root can't be bracketed."""
    if not specs or any(s.get("kind") == "nonparametric" for s in specs):
        return None
    from scipy.optimize import brentq

    try:
        ma, _ = _model_from_params(specs[0].get("distribution_id"), specs[0].get("params"), specs[0].get("extras"))
        mb, _ = _model_from_params(specs[1].get("distribution_id"), specs[1].get("params"), specs[1].get("extras"))

        def diff(t: float) -> float:
            with np.errstate(all="ignore"):
                return float(np.ravel(ma.sf(np.array([t])))[0] - np.ravel(mb.sf(np.array([t])))[0])

        if diff(t0) * diff(t1) > 0:
            return None
        return float(brentq(diff, t0, t1, xtol=1e-9 * max(1.0, abs(t1))))
    except Exception:  # noqa: BLE001 - the grid's estimate stands
        left_out("strategy._refine_crossing")
        return None


def _reliability_verdict(grid: np.ndarray, a: dict, b: dict, unit, specs=None) -> dict:
    sfa = np.array([np.nan if v is None else v for v in a["sf"]])
    sfb = np.array([np.nan if v is None else v for v in b["sf"]])
    diff = sfa - sfb
    valid = np.isfinite(diff)
    g, d = grid[valid], diff[valid]
    la, lb = a["label"], b["label"]
    cross = None

    # Ignore differences smaller than 1 reliability-point so near-equal regions
    # (and floating-point noise near t=0) don't read as a crossover.
    tol = 0.01
    sig = np.where(np.abs(d) < tol, 0.0, d)
    nz = np.nonzero(sig)[0]

    if nz.size == 0:
        more = "tie"
    elif np.all(sig[nz] >= 0):
        more = "a"
    elif np.all(sig[nz] <= 0):
        more = "b"
    else:
        more = "mixed"
        s = np.sign(d)
        flips = np.where(s[:-1] * s[1:] < 0)[0]
        if flips.size:
            k = int(flips[0])
            cross = _refine_crossing(specs, float(g[k]), float(g[k + 1])) or (
                float(np.interp(0.0, [d[k + 1], d[k]], [g[k + 1], g[k]]))
                if d[k] != d[k + 1]
                else float(g[k])
            )
    early_a = bool(nz.size) and bool(sig[nz][0] > 0)
    text = verdict_words(more, cross, la, lb, a["metrics"].get("median"), b["metrics"].get("median"),
                         unit, early_a=early_a)
    return {"more_reliable": more, "crossover_time": cross, "text": text}
