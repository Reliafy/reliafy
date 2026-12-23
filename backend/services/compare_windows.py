"""Compare groups when failures are found at inspections: each unit's failure age is only known to lie
between the age it was last seen working and the age it was found failed.

The same question as :mod:`backend.services.compare_groups` and the same shape of answer, with the figures
such data can give: each group's curve is the Turnbull estimate, the tests are the k-sample tests for
inspection windows (Sun's log-rank scores first), and each group's Weibull is fitted to its windows. What needs
an exact age isn't given: an average life within the window, a failure rate over the time watched, Gray's test
and the age two groups' rates swap at.

Why its own module: the Kaplan-Meier path reads one time a row. Taking the age a failure was found as that time
drops every unit still running (it has none) and reads each failure as later than it was.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend import fitting
from backend.fitting.distributions import TURNBULL_NPMLE
from backend.numbers import finite_or_none
from backend.optional import left_out
from backend.services import compare_groups as cg
from backend.units import unit_in_text
from backend.warn_capture import ignore_warnings
from surpyval import Turnbull, interval_logrank

_SCORES = (
    ("log-rank", "Log-rank for inspection windows"),
    ("finkelstein", "Log-rank, Finkelstein's scores"),
    ("wilcoxon", "Wilcoxon"),
)
_NO_GRAY = ("Gray's test needs the age of each failure, and here only a window is known. To compare failure modes, "
            "fit the data by failure mode.")


def the_data_has(reading: Optional[dict], *, time_column: str, group_column: str,
                 time_right_column: Optional[str]) -> Optional[dict]:
    """The columns of the inspection windows to compare by: ``{"xl", "xr"}``, with ``"x"`` where some rows hold an
    exact age instead, or None for one age a row. ``time_right_column`` names the age each unit was found failed
    (then ``time_column`` is when it was last seen working); None takes the windows the dataset's own reading has,
    as a fit from it would; "" says there are none."""
    if time_right_column:
        return {"xl": time_column, "xr": time_right_column}
    r = reading or {}
    xl, xr, x = r.get("xl"), r.get("xr"), r.get("x")
    if time_right_column == "" or r.get("i") or not (xl and xr) or group_column in (xl, xr):
        return None
    if x:  # an exact age on some rows, a window on the others
        return {"xl": xl, "xr": xr, "x": x} if time_column in (x, xl, xr) else None
    return {"xl": xl, "xr": xr} if time_column in (xl, xr) else None


def read(df: pd.DataFrame, windows: dict, *, labels: np.ndarray, censor_column: Optional[str],
         count_column: Optional[str], entry_column: Optional[str], cause_column: Optional[str]) -> dict:
    """The rows as windows, read as a fit reads them (:func:`backend.fitting.build_fit_inputs`): a blank found-failed
    age is a unit still running, a blank last-seen-working age one found failed at its first look. Rows with no
    group are left out. The status column, if any, is codes by now."""
    if entry_column:
        raise cg.CompareGroupsError(
            f"These tests take units watched from new, and '{entry_column}' says some were first seen later. Clear "
            "Observed from, or give each unit one age to compare.")
    named = np.array([lab is not None for lab in labels])
    rows = df.loc[named].reset_index(drop=True)
    mapping = {**windows, **({"c": censor_column} if censor_column else {}), **({"n": count_column} if count_column else {})}
    try:
        combined, roles = fitting.combine_exact_and_ranges(rows, mapping)
        k = fitting.build_fit_inputs(combined, roles)
    except fitting.FitError as exc:
        raise cg.CompareGroupsError(str(exc)) from exc
    kept = np.setdiff1d(np.arange(len(rows)), combined.attrs.get(fitting.BOTH_FILLED_KEY) or [])
    lab = labels[named][kept]
    xl, xr = np.asarray(k["xl"], float), np.asarray(k["xr"], float)
    c = np.asarray(k["c"], int) if k.get("c") is not None else np.where(xl == xr, 0, 2)
    c = np.where((c == 2) & (xl <= 0), -1, c)  # last seen working at 0: found at its first look
    n = np.asarray(k["n"], float) if k.get("n") is not None else np.ones(xl.size)
    if np.any(xr < 0) or np.any((c == 0) & (xr <= 0)):
        raise cg.CompareGroupsError("An age is below 0, or a unit failed at 0. Correct those rows to compare the groups.")
    failed = c != 1
    return {
        "lo": np.where(c == -1, -np.inf, xl), "hi": np.where(c == 1, np.inf, xr), "c": c, "n": n, "group": lab,
        "dropped": int(len(df) - lab.size), "windows": windows, "has_modes": bool(cause_column),
        "read_as": {
            "failed": int(round(float(n[failed].sum()))), "running": int(round(float(n[~failed].sum()))),
            "status_column": censor_column or None, "cause_column": None, "count_column": count_column or None,
            "entry_column": None, "entered_late": 0,
            "last_working_column": windows["xl"], "found_failed_column": windows["xr"], "exact_column": windows.get("x"),
        },
    }


def _seen_to(lo, hi) -> float:
    """The last age anything is known at in a group: a unit's last look, or the age it was found failed."""
    ends = np.concatenate([lo[np.isfinite(lo)], hi[np.isfinite(hi)]])
    return float(ends.max()) if ends.size else 0.0


def _failed_by(model, lo, hi, n, t: float) -> tuple[float, Optional[float], Optional[float], Optional[dict]]:
    """The share found failed by ``t``, its variance, its 90% one-sided upper bound, and its exact bounds where none
    or all were (compare_groups.exact_share). Only when no unit's window runs past ``t``: where some do, Greenwood's
    formula makes the range too narrow."""
    k = int(np.searchsorted(np.asarray(model.x, float), t, side="right")) - 1
    s = min(max(float(np.asarray(model.R, float)[k]), 0.0), 1.0) if k >= 0 else 1.0
    if np.any((lo < t) & (hi > t) & np.isfinite(hi)):
        return 1.0 - s, None, None, None
    exact = cg.exact_share(1.0 - s, float(n[lo >= t].sum()), float(n[hi <= t].sum()))
    if exact:
        return 1.0 - s, 0.0, exact["one_sided"], exact
    g = float(np.asarray(model.greenwood, float)[k])
    var = s * s * g if np.isfinite(g) else 0.0
    try:
        with ignore_warnings():
            up = finite_or_none(np.ravel(model.cb([t], on="ff", alpha_ci=cg.CI_ALPHA, bound="upper"))[0])
    except Exception:  # noqa: BLE001 - no bound beats a wrong one
        left_out("compare_windows._failed_by")
        up = None
    return 1.0 - s, var, None if up is None else min(max(up, 0.0), 1.0), None


def _median(model) -> tuple[Optional[float], Optional[float]]:
    """The window half the group had failed in: (from, to), None where it wasn't reached."""
    x, R = np.asarray(model.x, float), np.asarray(model.R, float)
    hit = np.nonzero(R <= 0.5 + 1e-9)[0]
    if not hit.size:
        return None, None
    k = int(hit[0])
    return (float(max(x[k - 1], 0.0)) if k else 0.0), float(x[k])


def _weibull(lo, hi, c, n, unit: Optional[str], tau: float) -> dict:
    """The Weibull the fit page gives these windows."""
    frame = pd.DataFrame({"xl": np.where(np.isfinite(lo), lo, np.nan), "xr": np.where(np.isfinite(hi), hi, np.nan),
                          "c": c, "n": n})
    return cg.weibull_of(frame, {"xl": "xl", "xr": "xr", "c": "c", "n": "n"}, int(round(float(n[c != 1].sum()))), unit, tau)


def _test(lo, hi, n, lab, scores: str):
    with ignore_warnings():
        return interval_logrank(xl=lo, xr=hi, Z=lab, n=n, scores=scores)


def compare(data: dict, *, order: list, reference: str, tau: Optional[float], unit: Optional[str],
            group_column: Optional[str]) -> dict:
    """The comparison of ``data`` (from :func:`read`, the chosen groups only), in the shape of
    :func:`backend.services.compare_groups.compare_groups`; ``windows`` names the two columns."""
    lo, hi, c, n, lab = data["lo"], data["hi"], data["c"], data["n"], data["group"]
    curves = {}
    for g in order:
        m = lab == g
        try:
            with ignore_warnings():
                curves[g] = Turnbull.fit(xl=lo[m], xr=hi[m], n=n[m], **TURNBULL_NPMLE)
        except Exception as exc:  # noqa: BLE001 - surfaced as a user message
            raise cg.CompareGroupsError(f"Group '{g}': {exc}") from exc
    seen_to = {g: _seen_to(lo[lab == g], hi[lab == g]) for g in order}
    us = f" {unit_in_text(unit)}" if unit and unit.strip() else " time units"
    tau, tau_source, notes = cg.window(tau, seen_to)

    summaries, shares = [], {}
    for g in order:
        m = lab == g
        failures, units = int(round(float(n[m & (c != 1)].sum()))), int(round(float(n[m].sum())))
        share, var, upper, exact = _failed_by(curves[g], lo[m], hi[m], n[m], tau)
        shares[g] = (share, cg.share_ends(share, var, exact))
        early, late = _median(curves[g])
        summaries.append({
            "group": g, "units": units, "failures": failures, "censored": units - failures,
            "median": late, "median_from": early, "rmst": None, "rmst_lower": None, "rmst_upper": None,
            "failed_by_tau": share, "failed_by_tau_upper": upper, "failed_by_tau_exact": exact is not None,
            "curve": cg.step_curve(curves[g]),
            "rate": {"watched": None, "value": None, "ci": None}, "weibull": _weibull(lo[m], hi[m], c[m], n[m], unit, tau),
        })
        notes += cg.few_failures(g, failures)

    any_failed = bool(np.any(c != 1))
    tests: list[dict] = []
    for key, label in _SCORES if any_failed else ():
        r = _test(lo, hi, n, lab, key)
        tests.append({"id": key, "label": label, "statistic": float(r.statistic), "dof": int(r.dof),
                      "p_value": float(r.p_value)})
        if key == "log-rank":
            per_unit = {g: float(r.U[g]) / float(n[lab == g].sum()) for g in order}
    comparable = any_failed and np.isfinite(tests[0]["p_value"]) and tests[0]["dof"] > 0
    if not comparable:
        tests = [{"id": "log-rank", "label": _SCORES[0][1], "statistic": 0.0, "dof": 0, "p_value": 1.0}]
        notes.append("No failure was found in any group, so there is nothing to compare.")

    differences = []
    s_ref, ends_ref = shares[reference]
    for g in order:
        if g == reference:
            continue
        s, ends = shares[g]
        low, high = cg.difference_ends(s, ends, s_ref, ends_ref)
        differences.append({"group": g, "reference": reference, "difference": s - s_ref,
                            "lower": None if low is None else max(low, -1.0),
                            "upper": None if high is None else min(high, 1.0)})
    if any(v is None for _, v in shares.values()):
        notes.append("No range is given for the share found failed where a unit's window runs past the end of the comparison.")
    if data["dropped"]:
        notes.append(f"{data['dropped']} row{'s' if data['dropped'] != 1 else ''} with no group, or with an exact age "
                     "and a window both, left out.")
    significant = comparable and tests[0]["p_value"] < cg.ALPHA
    ranked = sorted(order, key=lambda g: per_unit[g]) if comparable else []
    name = cg._named(group_column)
    lives = "; ".join(f"{name(g['group'])} {cg.fmt_num(g['failed_by_tau'] * 100)}%" for g in summaries)
    out = {
        "unit": (unit or "").strip(), "group_column": group_column, "windows": data["windows"],
        "pairwise": cg.holm(order, lambda m: _test(lo[m], hi[m], n[m], lab[m], "log-rank"), lab) if comparable else None,
        "trend": None, "swaps": [], "differences_adjusted": False, "groups": summaries, "reference": reference,
        "tau": float(tau), "tau_source": tau_source, "tau_group": min(seen_to, key=lambda g: seen_to[g]),
        "alpha": cg.ALPHA, "ci_level": round(1.0 - cg.CI_ALPHA, 6), "logrank": tests[0], "tests": tests,
        "rmst_differences": [], "failed_by_tau_differences": differences,
        "rows_used": int(lab.size), "rows_dropped": data["dropped"], "read_as": data["read_as"],
        "comparable": bool(comparable), "notes": notes,
        "verdict": {
            "significant": bool(significant), "better": ranked[0] if significant else None,
            "worse": ranked[-1] if significant else None,
            "text": (f"Log-rank for inspection windows {cg._p_text(tests[0]['p_value'])}. Found failed by "
                     f"{cg.fmt_num(tau)}{us}: {lives}." if comparable else "No failure was found in any group.")},
    }
    if data["has_modes"]:
        out["competing_risks"] = {"available": False, "reason": _NO_GRAY}
    return out
