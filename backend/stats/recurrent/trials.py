"""Success or failure trials: the reliability of each block of trials, fitted and carried ahead.

The clock of these counts is the number of trials, so a block's expected failures over its trials is its
chance of failing, and one less that its reliability.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend import fit_state
from backend.optional import left_out
from backend.stats.recurrent.models import CI_LEVEL, MODELS
from backend.units import canonical_unit
from backend.warn_capture import ignore_warnings

#: The clock's unit that makes counts trials (frontend recurrentResults.trialsReliability reads the same word).
TRIALS_UNIT = "Trials"
#: Blocks the size of the last one, carried past the end of the data.
AHEAD = 5
#: Past this many blocks nothing is worked out: a table of blocks is for a test's versions, not a long record.
MOST_BLOCKS = 200
#: The models set beside the chosen one. Duane is Crow-AMSAA written another way, and a falling Cox-Lewis is
#: Goel-Okumoto, so each would only repeat a row.
BESIDE = ("crow_amsaa", "goel_okumoto", "yamada_delayed_s", "inflection_s", "musa_okumoto", "hpp")


def _reliability(model, starts, ends) -> np.ndarray:
    """One less the failures expected in each block over its trials: a share, so kept inside 0 and 1."""
    with np.errstate(all="ignore"):
        fails = np.asarray(model.cif(np.asarray(ends, dtype=float)), dtype=float) - np.asarray(
            model.cif(np.asarray(starts, dtype=float)), dtype=float)
    return np.clip(1.0 - fails / (np.asarray(ends) - np.asarray(starts)), 0.0, 1.0)


def block_names(df: pd.DataFrame, mapping: dict) -> dict:
    """``{trials so far: its block's name}`` from the ``block`` column, when one is named and says anything."""
    col = mapping.get("block")
    if not col or col not in df.columns or mapping.get("x") not in df.columns:
        return {}
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    return {float(t): str(v).strip() for t, v in zip(x, df[col])
            if np.isfinite(t) and not pd.isna(v) and str(v).strip()}


def by_block(para, model_id: str, inputs: dict, unit: str, names: dict | None = None, fit_other=None) -> dict | None:
    """What a model of one design's trials says of each block: its trials and failures, the reliability seen
    (``observed``) and fitted (``fitted``) with a two-sided range (``ci``) from the fit's parameter draws, for
    the blocks in the data and the next ones the size of the last (``ahead``: the trend carrying on).

    ``others``: the same blocks under the other models, each with its AIC (``fit_other(model_id)`` gives the
    fit), lowest first. None when the counts aren't one design's trials."""
    if canonical_unit(unit) != TRIALS_UNIT or len(set(np.asarray(inputs["i"]).tolist())) != 1:
        return None
    x = np.asarray(inputs["x"], dtype=float)
    n = np.asarray(inputs["n"], dtype=int)
    if x.ndim != 2 or not 2 <= len(n) <= MOST_BLOCKS or np.any(n > x[:, 1] - x[:, 0]):
        return None
    size = float(x[-1, 1] - x[-1, 0])
    last = float(x[-1, 1])
    starts = np.concatenate([x[:, 0], last + size * np.arange(AHEAD)])
    ends = np.concatenate([x[:, 1], last + size * np.arange(1, AHEAD + 1)])
    fitted = _reliability(para, starts, ends)
    ranges = _ranges(para, model_id, starts, ends)
    names = names or {}
    rows = []
    for k, (a, b) in enumerate(zip(starts, ends)):
        seen = k < len(n)
        rows.append({
            "block": k + 1, "name": names.get(float(b)) if seen else None, "from": float(a), "to": float(b),
            "trials": float(b - a), "failures": int(n[k]) if seen else None,
            "observed": 1.0 - float(n[k]) / float(b - a) if seen else None,
            "fitted": float(fitted[k]), "ci": ranges[k] if ranges else None,
        })
    out = {"blocks": rows[:len(n)], "ahead": rows[len(n):], "level": CI_LEVEL,
           "method": "Each range is the middle 90% of 2,000 draws of the fit's parameters."}
    if fit_other is not None:
        out["others"] = _others(model_id, para, fit_other, starts, ends)
    return out


def _ranges(para, model_id: str, starts, ends) -> list | None:
    from backend import recurrent_forecast as rf

    with ignore_warnings(), np.errstate(all="ignore"):
        P = rf.param_draws(para)
        if P is None:
            return None
        lam = rf._cif_draws(model_id, P, np.concatenate([starts, ends]))
        fails = lam[:, len(starts):] - lam[:, :len(starts)]
        lo, hi = rf._quantiles(np.clip(1.0 - fails / (np.asarray(ends) - np.asarray(starts)), 0.0, 1.0))
    return [[float(a), float(b)] if np.isfinite(a) and np.isfinite(b) else None for a, b in zip(lo, hi)]


def _others(model_id: str, para, fit_other, starts, ends) -> list[dict]:
    own = float(para.aic())
    rows, failed = [], []
    for other in BESIDE:
        if other == model_id or (model_id == "duane" and other == "crow_amsaa"):
            continue
        row = {"id": other, "name": MODELS[other]["name"]}
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                fitted = fit_other(other)
                aic = float(fitted.aic())
                values = _reliability(fitted, starts, ends)
            if not np.isfinite(aic) or not fit_state.passed(fitted):
                raise ValueError("no verified best fit")
            rows.append({**row, "aic": aic, "delta": aic - own, "fitted": [float(v) for v in values]})
        except Exception:  # noqa: BLE001 - one model failing never stops the fit it's shown beside
            left_out("recurrent.trials_others")
            failed.append({**row, "reason": "couldn't be fitted to this data"})
    return sorted(rows, key=lambda r: r["aic"]) + failed
