"""Tests and diagnostics on a fitted model.

Holds the trend tests (Laplace and MIL-HDBK-189C), the Cramér-von Mises goodness-of-fit test,
the per-system residuals and the fit statistics.
"""

from __future__ import annotations

import numpy as np

from backend.optional import left_out
from backend.warn_capture import ignore_warnings

_CVM_BUDGET = 400_000      # events x bootstrap replicates for the Cramér-von Mises p-value (about 4 s)
_CVM_MAX_BOOT, _CVM_MIN_BOOT = 200, 40
_RESIDUAL_ROWS = 50        # systems kept in the per-system residual table, most excess failures first

_TREND_TESTS = (("laplace", "Laplace"), ("mil_hdbk_189c", "MIL-HDBK-189C"))


def trend_tests(model) -> list:
    """The Laplace and MIL-HDBK-189C trend tests (null: a homogeneous Poisson
    process) of the data the model was fitted to — each system tested on its
    own observation window, from its entry (``tl``) to its close (#81).
    ``trend`` is the trend concluded at 5% ("no trend" when not
    significant); ``direction`` the sign of the statistic either way."""
    out = []
    for test_id, label in _TREND_TESTS:
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                tt = model.trend_test(test_id)
        except Exception:  # noqa: BLE001 - no data (built from parameters) or too few events
            left_out("recurrent.trend_tests")
            continue
        p = float(tt.p_value)
        trend = getattr(tt, "trend", None)
        row = {
            "id": test_id,
            "test": label,
            "statistic": float(tt.statistic),
            "p_value": p,
            "trend": "no trend" if trend in (None, "none") else trend,
            "direction": getattr(tt, "direction", None),
            "significant": bool(p < 0.05),
        }
        if getattr(tt, "dof", None) is not None:
            row["dof"] = int(tt.dof)
        if test_id == "laplace" and (halves := failures_by_half(model)) is not None:
            row["halves"] = halves
        out.append(row)
    return out


def failures_by_half(model) -> list | None:
    """``[first, second]``: the failures in each half of the record, each system's own (its entry to its
    close), which is what the Laplace test compares. None when the model holds no data."""
    d = getattr(model, "data", None)
    if d is None or any(getattr(d, k, None) is None for k in ("x", "c", "i")):
        return None
    x, c, item = np.asarray(d.x, dtype=float), np.asarray(d.c), np.asarray(d.i)
    if x.ndim != 1:  # failures counted between inspections have no time of their own
        return None
    n = np.asarray(d.n, dtype=float) if d.n is not None else np.ones(x.size)
    tl = np.asarray(d.tl, dtype=float) if d.tl is not None else np.zeros(x.size)
    start = np.where(np.isfinite(tl), np.maximum(tl, 0.0), 0.0)
    first = total = 0.0
    for s in np.unique(item):
        mine, failed = item == s, (item == s) & (c == 0)
        middle = (start[mine].min() + x[mine].max()) / 2
        first += float(n[failed & (x <= middle)].sum())
        total += float(n[failed].sum())
    return [int(round(first)), int(round(total - first))] if total else None


def cramer_von_mises(model, n_events: int) -> dict | None:
    """The Cramér-von Mises goodness-of-fit test of the fitted intensity, its
    p-value by parametric bootstrap (a fixed seed, so a refit reads the
    same). The replicates shrink as the data grow, to keep it to a few
    seconds; past that it's skipped with a reason. None with no data."""
    n_boot = min(_CVM_MAX_BOOT, _CVM_BUDGET // max(int(n_events), 1))
    base = {"test": "Cramér-von Mises", "null": "the events follow the fitted intensity"}
    if n_boot < _CVM_MIN_BOOT:
        return {**base, "statistic": None, "p_value": None, "n_boot": 0, "adequate": None,
                "reason": f"Skipped: with {n_events:,} events the bootstrap p-value would take too long."}
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            g = model.cramer_von_mises(n_boot=n_boot, random_state=0)
    except Exception:  # noqa: BLE001 - no data or likelihood (built from parameters, restored)
        left_out("recurrent.cramer_von_mises")
        return None
    p = float(g.p_value)
    return {**base, "statistic": float(g.statistic), "p_value": p, "n_boot": int(g.n_boot),
            "adequate": bool(p >= 0.05)}


def system_residuals(model, windows: dict | None = None, inputs: dict | None = None) -> list | None:
    """Each system's failures against the model's expectation over its own
    observation window — SurPyval's martingale residuals (observed minus
    expected) — most excess failures first, capped at the top 50: the
    systems failing more (or less) than the fleet model explains.

    With observation ``windows`` ({system: [(start, end), ...]}, the gapped
    fit's ``inputs``), SurPyval's residuals are one per window, not per
    system, so each system's expected count is summed over its own windows
    here (ANA-RCE-12): N(end) - N(start) for each, against its failures in
    ``inputs``."""
    if windows:
        return _windowed_residuals(model, windows, inputs or {})
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            res = np.asarray(model.residuals("martingale"), dtype=float)
        data = model.data
        items = list(data.item_ids)
    except Exception:  # noqa: BLE001 - no data
        left_out("recurrent.system_residuals")
        return None
    c = np.asarray(data.c)
    n = np.asarray(data.n) if getattr(data, "n", None) is not None else np.ones(len(c))
    ids = np.asarray(data.i)
    rows = []
    for item, r in zip(items, res):
        observed = float(n[(ids == item) & (c == 0)].sum())
        rows.append({"system": str(item), "failures": observed, "expected": observed - float(r),
                     "excess": float(r)})
    rows.sort(key=lambda row: -row["excess"])
    return rows[:_RESIDUAL_ROWS]


def _windowed_residuals(model, windows: dict, inputs: dict) -> list | None:
    x = np.asarray(inputs.get("x", []), dtype=float)
    ids = np.asarray(inputs.get("i", [])).astype(str)
    n = np.asarray(inputs["n"], dtype=float) if inputs.get("n") is not None else np.ones(x.size)
    rows = []
    try:
        for system, spans in windows.items():
            ends = np.asarray([float(v) for span in spans for v in span], dtype=float)
            with ignore_warnings(), np.errstate(all="ignore"):
                cif = np.asarray(model.cif(ends), dtype=float).ravel()
            expected = float(np.sum(cif[1::2] - cif[0::2]))
            observed = float(n[ids == str(system)].sum())
            if not np.isfinite(expected):
                return None
            rows.append({"system": str(system), "failures": observed, "expected": expected,
                         "excess": observed - expected})
    except Exception:  # noqa: BLE001 - no curve to read
        left_out("recurrent._windowed_residuals")
        return None
    rows.sort(key=lambda row: -row["excess"])
    return rows[:_RESIDUAL_ROWS]


def _gof(model) -> list:
    out = []
    for attr, label in (("aic", "AIC"), ("bic", "BIC"), ("neg_ll", "Neg. log-likelihood")):
        v = getattr(model, attr, None)
        if callable(v):
            try:
                v = v()
            except Exception:
                left_out("recurrent._gof")
                v = None
        if v is not None and np.isfinite(float(v)):
            out.append({"id": attr, "label": label, "value": float(v)})
    return out
