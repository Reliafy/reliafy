"""Panel-count data: failures counted between inspections, not timed one by one.

Holds the inputs for inspection counts and their nonparametric mean cumulative function with its
bootstrap band.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend.fitting import FitError
from backend.optional import left_out
from backend.stats.recurrent.data import _blank_ids
from backend.stats.recurrent.models import CI_LEVEL
from backend.warn_capture import ignore_warnings

# ---------------------------------------------------------------------------
# Counts at inspections (panel counts)
# ---------------------------------------------------------------------------
#: The bootstrap behind the panel-count MCF's band: resamples of systems, seeded;
#: fewer for more inspections (each resample refits the estimate), none past the last.
PANEL_BOOTS = ((100, 400), (500, 200))
PANEL_SEED = 0


def panel_boots(rows: int) -> int:
    """The resamples behind the panel-count band for ``rows`` inspections (0: no band)."""
    return next((b for most, b in PANEL_BOOTS if rows <= most), 0)


def is_panel(mapping: dict | None) -> bool:
    """Whether the rows are counts found at inspections (``panel``): each row
    an inspection of a system at time x, n the failures found since the one
    before (0 counts too). The failure times themselves are never seen."""
    return bool((mapping or {}).get("panel"))


def panel_inputs(df: pd.DataFrame, mapping: dict) -> dict:
    """The fitters' inputs from counts at inspections: each row the interval
    from the system's previous inspection (0 at its first) to this one
    (``x`` as ``[start, end]`` pairs), interval-censored (``c = 2``) with its
    count (``n``, 0 allowed). Each system is watched to its last inspection.
    ``times`` keeps each row's inspection time for the panel-count MCF."""
    for key, what in (("x", "x: the time of each inspection"),
                      ("n", "n: how many failures each inspection found since the one before")):
        col = mapping.get(key)
        if not col:
            raise FitError(f"Counts at inspections need {what}. Change the reading to pick it.")
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
    if not mapping.get("i") or mapping["i"] not in df.columns:
        raise FitError("Column mapping is missing 'i'.")
    for key in ("c", "tl", "tr", "t"):
        if mapping.get(key):
            raise FitError("Counts at inspections take no status, start or end of record: each system is watched "
                           "from 0 to its last inspection. Change the reading to leave them out, or choose Each "
                           "failure's time.")
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    n = pd.to_numeric(df[mapping["n"]], errors="coerce")
    keep = x.notna() & n.notna() & ~_blank_ids(df[mapping["i"]])
    if not keep.any():
        raise FitError("No usable rows: each inspection needs a system, a numeric time and a count.")
    frame = pd.DataFrame({"i": df[mapping["i"]][keep].astype(str).to_numpy(), "x": x[keep].to_numpy(dtype=float),
                          "n": n[keep].to_numpy(dtype=float)})
    if (frame.x <= 0).any():
        raise FitError("Every inspection time must be above 0: the time since the system was new (or its records "
                       "started).")
    if (frame.n < 0).any() or (frame.n != np.round(frame.n)).any():
        raise FitError("Each count must be a whole number of failures, 0 or more.")
    dup = frame.duplicated(["i", "x"])
    if dup.any():
        row = frame[dup].iloc[0]
        raise FitError(f"{row.i} has two inspections at {row.x:g}. Give each inspection one row, with the "
                       "failures found since the one before.")
    if frame.n.sum() <= 0:
        raise FitError("No failures were counted at any inspection, so there's nothing to fit.")
    frame = frame.sort_values(["i", "x"], kind="stable")
    start = frame.groupby("i")["x"].shift(1).fillna(0.0).to_numpy(dtype=float)
    return {"x": np.column_stack([start, frame.x.to_numpy(dtype=float)]), "i": frame.i.to_numpy(),
            "c": np.full(len(frame), 2, dtype=int), "n": frame.n.to_numpy(dtype=int),
            "times": frame.x.to_numpy(dtype=float)}


def panel_observed(inputs: dict, band: bool = True) -> dict:
    """The observed MCF from counts at inspections: SurPyval's panel-count
    MCF (maximum likelihood, Wellner and Zhang 2000) at the inspection times,
    with its 90% two-sided band from resampling systems (seeded)."""
    from surpyval.recurrent import PanelCountMCF

    with ignore_warnings(), np.errstate(all="ignore"):
        pm = PanelCountMCF.fit(inputs["times"], inputs["n"], i=inputs["i"], how="MLE")
        xs = np.asarray(pm.x, dtype=float)
        est = np.asarray(pm.mcf_hat, dtype=float)
        lower = upper = None
        boots = panel_boots(len(inputs["times"]))
        if band and boots and len(set(np.asarray(inputs["i"]).tolist())) > 1:
            try:
                cb = np.asarray(pm.mcf_cb(xs, alpha_ci=1 - CI_LEVEL, n_boot=boots, random_state=PANEL_SEED),
                                dtype=float)
                lower, upper = cb[:, 0].tolist(), cb[:, 1].tolist()
            except Exception:  # noqa: BLE001 - the band is optional
                left_out("recurrent.panel_observed")
                lower = upper = None
    return {"x": xs.tolist(), "mcf": est.tolist(), "lower": lower, "upper": upper}
