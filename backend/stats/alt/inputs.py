"""The data of an accelerated-life fit: a table and its column mapping read into the arrays SurPyval
takes (times, censoring, counts, stresses)."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting import (
    CENSOR_INVERT_KEY, CENSOR_MAP_KEY, FitError, combine_exact_and_ranges, invert_censor_column, map_censor_column,
    status_words_map,
)
from backend.stats.alt.bounds import BOUND_METHODS
from backend.stats.alt.stress import to_kelvin


def _time_column(df: pd.DataFrame, col: str) -> np.ndarray:
    if col not in df.columns:
        raise FitError(f"Column '{col}' is not in the dataset.")
    return pd.to_numeric(df[col], errors="coerce").to_numpy(float)


def with_status_codes(df: pd.DataFrame, spec: dict) -> pd.DataFrame:
    """``df`` with the status column of ``spec`` as SurPyval's codes: read by the meanings the model keeps
    (``c_map``: "failed" 0, "running" 1; ``c_invert``: 1 = failed), or, for words with no meanings given, as
    the dataset page reads them. Every reader of a model's data goes through here, so a refit, the bounds and
    the script read the column as the fit did."""
    c = (spec.get("mapping") or {}).get("c")
    if not c or c not in df.columns:
        return df
    if spec.get(CENSOR_MAP_KEY):
        return map_censor_column(df, c, spec[CENSOR_MAP_KEY])
    if spec.get(CENSOR_INVERT_KEY):
        return invert_censor_column(df, c)
    words = status_words_map(df, c)
    return map_censor_column(df, c, words) if words else df


def build_inputs(df: pd.DataFrame, mapping: dict, stress_cols: list, kelvin_from: Optional[list] = None) -> dict:
    """Extract SurPyval ALT inputs from a DataFrame.

    ``mapping`` carries the life-data columns: the failure time ``x``, or, for
    inspection data (#237), the interval ``xl`` (the last inspection the unit
    passed) and ``xr`` (the one that found it failed; blank = still running);
    ``c``/``n`` and the truncation ``tl``/``tr`` are optional. ``stress_cols``
    is the ordered list of one or two stress columns; ``kelvin_from`` (one
    entry per stress: "°C", "°F" or "") converts a temperature typed in °C
    or °F to kelvin (:func:`with_kelvin`). Returns a kwargs dict:
    ``x`` (times, or an n×2 array of interval bounds), ``Z`` (n×k stresses),
    and optional ``c``/``n``/``t`` (an n×2 truncation window).
    """
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    # x beside a range: an exact value where x is filled, the range elsewhere
    # (rows giving both are left out; the fit says so).
    df, mapping = combine_exact_and_ranges(df, mapping)
    interval = bool(mapping.get("xl") or mapping.get("xr"))
    if interval and (mapping.get("x") or not (mapping.get("xl") and mapping.get("xr"))):
        raise FitError("Map the failure time to x, or inspection data to both xl (the last inspection it "
                       "passed) and xr (the one that found it failed), not both.")
    if not interval and not mapping.get("x"):
        raise FitError("Column mapping is missing the failure-time column 'x'.")
    if not stress_cols:
        raise FitError("Select at least one stress column.")
    for s in stress_cols:
        if s not in df.columns:
            raise FitError(f"Stress column '{s}' is not in the dataset.")

    Z = np.column_stack([pd.to_numeric(df[s], errors="coerce").to_numpy(float) for s in stress_cols])
    for j, src in enumerate((kelvin_from or [])[: Z.shape[1]]):
        if src:
            Z[:, j] = to_kelvin(Z[:, j], src)
    if interval:
        lo = _time_column(df, mapping["xl"])
        hi = _time_column(df, mapping["xr"])
        # A blank (or infinite) upper bound: not found failed at any
        # inspection, so still running past the lower one — right-censored
        # there, the time repeated as SurPyval takes a censored row.
        open_ended = ~np.isfinite(hi)
        hi = np.where(open_ended, lo, hi)
        keep = np.isfinite(lo) & np.isfinite(Z).all(axis=1)
        x = np.column_stack([lo, hi])
        if not mapping.get("c"):
            # No flags: equal bounds are a failure seen at that time, unequal
            # ones an interval, an open end still running.
            inferred = np.where(open_ended, 1, np.where(lo == hi, 0, 2))
    else:
        x = _time_column(df, mapping["x"])
        keep = np.isfinite(x) & np.isfinite(Z).all(axis=1)
    if not keep.any():
        raise FitError("No usable rows: failure time and stresses must be numeric.")
    if len(np.unique(Z[keep], axis=0)) < 2:
        # Said here, in the file's own terms: SurPyval's message is about its fit arguments.
        rows = df.loc[keep]
        at = " and ".join(f"{s} {pd.to_numeric(rows[s], errors='coerce').iloc[0]:g}" for s in stress_cols)
        raise FitError(f"Every unit was tested at one stress ({at}), so these results can't say how life changes "
                       "with it. Test at a second level, or fit them as a life model and use its Adjust for other "
                       "conditions, with a factor from a standard or a handbook.")

    out: dict = {"x": x[keep], "Z": Z[keep]}

    def _numeric(key):
        col = mapping.get(key)
        if not col:
            return None
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
        return pd.to_numeric(df[col], errors="coerce").to_numpy(float)[keep]

    c = _numeric("c")
    if c is not None:
        out["c"] = np.nan_to_num(c, nan=0.0).astype(int)  # missing -> observed
    elif interval:
        out["c"] = inferred[keep]
    n = _numeric("n")
    if n is not None:
        nn = np.nan_to_num(n, nan=1.0)
        nn[nn < 1] = 1
        out["n"] = nn.astype(int)
    # Truncation (delayed entry, or failures past an age never recorded), as
    # the life-data fits take it; a blank cell is untruncated.
    tl, tr = _numeric("tl"), _numeric("tr")
    if tl is not None or tr is not None:
        size = int(keep.sum())
        tl = np.full(size, -np.inf) if tl is None else np.where(np.isnan(tl), -np.inf, tl)
        tr = np.full(size, np.inf) if tr is None else np.where(np.isnan(tr), np.inf, tr)
        out["t"] = np.column_stack([tl, tr])
    return out


def is_interval(inputs: dict) -> bool:
    """Whether ``build_inputs``' times are inspection intervals (n×2)."""
    return np.ndim(inputs.get("x")) == 2


def _lower_times(inputs: dict) -> np.ndarray:
    """One time per row: the time itself, or an interval's lower bound."""
    x = np.asarray(inputs["x"], dtype=float)
    return x[:, 0] if x.ndim == 2 else x


def bounds_methods(inputs: dict) -> list:
    """The bound methods SurPyval 0.23 offers for these data: the
    bootstrap resamples exact and right-censored data only (#617), so it's
    left out for interval- and left-censored data."""
    c = inputs.get("c")
    if is_interval(inputs) or (c is not None and np.any(np.isin(c, (-1, 2)))):
        return ["wald", "lr"]
    return list(BOUND_METHODS)
