"""Competing risks: life data by failure mode (#177).

A unit that fails from one mode (bearing wear) can't then fail from another
(a seal leak): the modes compete. Fitting each mode on its own, with the
other modes' failures treated as still running, overstates every mode. The
cumulative incidence of a mode is the chance of failing *from it* by a time,
with the others still acting; the modes' incidences add up to the all-cause
failure probability (one minus the Kaplan-Meier survival).

Everything here is SurPyval's:

* ``CompetingRisks`` (Aalen-Johansen) gives each mode's cumulative incidence
  and, fitted with ``how="Kaplan-Meier"``, the all-cause failure probability;
  ``KaplanMeier``'s ``cb`` bounds the all-cause curve (Greenwood). Each
  mode's band is ``CompetingRisks.cb`` (Aalen's variance, as R's
  ``cmprsk::cuminc``; SurPyval 0.24 and later); where there is none the
  curve comes without a band (``mode_bounds`` false, and the app says so);
* ``gray_test`` compares one mode's incidence across groups of units (sites,
  suppliers) when a group column is given;
* ``CompetingRisksProportionalHazards`` (the advanced choice, with covariates)
  fits a cause-specific Cox model or a Fine-Gray model per mode; each mode's
  standard errors and p-values come from SurPyval's own one-mode fit of the
  same model (``CoxPH`` with the other modes' failures as still running, or
  ``FineGray`` for that mode), which gives the same coefficients.

The data: a time per unit, a failure-mode column that is blank for a unit
still running, and optionally the usual status and count columns. This
module only shapes SurPyval's numbers for the app and the agent tools, and
words them; it computes nothing itself.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np
import pandas as pd
from surpyval import CompetingRisks, CompetingRisksProportionalHazards, CoxPH, FineGray, KaplanMeier, gray_test

from backend import fit_state
from backend.services.compare_groups import FailureModeError, _label, _named, _p_text, statuses_from_modes
from backend.services.strategy import fmt_num
from backend.units import unit_in_text
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.errors import client_reason
from backend.numbers import finite_or_none as _num
from backend.optional import left_out

# The mapping keys this model reads beyond x / c / n.
CAUSE_KEY = "e"
GROUP_KEY = "g"
EXTRA_KEYS = (CAUSE_KEY, GROUP_KEY)

NONPARAMETRIC_ID = "competing_risks"
CR_MODELS = {
    NONPARAMETRIC_ID: {"name": "Competing risks (by failure mode)", "regression": None},
    "competing_risks_cox": {"name": "Competing risks, cause-specific Cox (by failure mode)", "regression": "Cox"},
    "competing_risks_fine_gray": {"name": "Competing risks, Fine-Gray (by failure mode)", "regression": "Fine-Gray"},
}
RATIO_LABELS = {"Cox": "hazard ratio", "Fine-Gray": "subdistribution hazard ratio"}

ALPHA = 0.10  # 90% two-sided bounds on the incidence curves (backend.levels)
# What a result holds: 2 adds the failures counted by the horizon, the
# one-sided bounds a time to a share reads, and life with a mode eliminated;
# 3 the life as now on the same (Weibull) basis, each mode's gain read against it;
# 4 each mode's own Weibull (:func:`own_lives`).
# A model saved before is refitted from its data when read (:func:`refreshed`).
VERSION = 4
# Life with one mode eliminated: the B-life it quotes, with its 90% one-sided lower bound.
ELIMINATED_B = 0.10
SIGNIFICANCE = 0.05  # Gray's test and the coefficients' p-values: a test, not a bound
MAX_CAUSES = 12
MAX_GROUPS = 12
CURVE_POINTS = 400
# A lead that holds for less than this share of the time range is noise.
_LEAD_MIN_SHARE = 0.1


class CompetingRisksError(ValueError):
    """The data can't be fitted by failure mode (a message for the user)."""


def is_competing_risks(distribution: str) -> bool:
    return distribution in CR_MODELS


def plain_mapping(mapping: dict) -> dict:
    """``mapping`` without the failure-mode and group columns, for every
    other model: a single distribution reads x / c / n / … only."""
    return {k: v for k, v in (mapping or {}).items() if k not in EXTRA_KEYS}


def _nums(a) -> list:
    return [_num(v) for v in np.asarray(a, dtype=float).ravel()]


def nice_time(t: float) -> float:
    """A round time at or just below ``t`` to read the result at: 5,320 →
    5,000, but 1,450 → 1,400 (5,000 or 1,000 would give away too much)."""
    if not t or t <= 0 or not math.isfinite(t):
        return t
    step = 10 ** math.floor(math.log10(t))
    one = math.floor(t / step) * step
    if one >= 0.75 * t:
        return float(f"{one:.12g}")
    step /= 10
    return float(f"{math.floor(t / step) * step:.12g}")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def _rows(n: int) -> str:
    return f"{n:,} row{'s' if n != 1 else ''}"


def prepare(df: pd.DataFrame, mapping: dict) -> dict:
    """Times, causes (None for a unit still running), censoring flags, counts
    and groups from the mapped columns. Raises CompetingRisksError with a
    plain reason."""
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    for key in ("xl", "xr", "tl", "tr"):
        if mapping.get(key):
            raise CompetingRisksError(
                "Failure modes take one time per unit: inspection intervals and truncated data "
                "can't be split by mode. Use a single time column.")
    if not mapping.get("x"):
        raise CompetingRisksError("Pick the column that holds the time to failure or removal.")
    if not mapping.get(CAUSE_KEY):
        raise CompetingRisksError("Pick the column that names each failure's mode.")
    for key, col in mapping.items():
        if col not in df.columns:
            raise CompetingRisksError(f"The data has no column named '{col}'.")

    x = pd.to_numeric(df[mapping["x"]], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(x).all():
        raise CompetingRisksError(
            f"{_rows(int((~np.isfinite(x)).sum()))} no time in “{mapping['x']}”. Fill them in or delete "
            "those rows.")
    cause = [_label(v) for v in df[mapping[CAUSE_KEY]].tolist()]

    if mapping.get("c"):
        c = pd.to_numeric(df[mapping["c"]], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(c).all():
            raise CompetingRisksError(f"{_rows(int((~np.isfinite(c)).sum()))} no status in “{mapping['c']}”.")
        if not np.isin(c, (0, 1)).all():
            raise CompetingRisksError(
                "Failure modes take units that failed and units still running only: left- or "
                "interval-censored rows can't be split by mode.")
    else:
        c = None
    # A blank mode is a unit still running when there is no status column;
    # the same helper sets compare groups' statuses, so the two agree.
    try:
        c, cause = statuses_from_modes(cause, c, f"“{mapping[CAUSE_KEY]}”")
    except FailureModeError as exc:
        raise CompetingRisksError(str(exc)) from exc
    # A time below 0, or a failure at 0, named by row as every life fit does:
    # the all-cause Kaplan-Meier curve would otherwise start below 0.
    from backend.fitting import nonparametric_range_message

    refused = nonparametric_range_message({"x": x, "c": c}, "Kaplan-Meier", what="failure modes", ranges=False)
    if refused:
        raise CompetingRisksError(refused)

    if mapping.get("n"):
        n = pd.to_numeric(df[mapping["n"]], errors="coerce").to_numpy(dtype=float)
        if not np.isfinite(n).all() or (n <= 0).any():
            raise CompetingRisksError(f"Every count in “{mapping['n']}” must be a number above 0.")
    else:
        n = np.ones(len(x))

    failed = c == 0
    if not failed.any():
        raise CompetingRisksError(
            "No unit is marked failed, so there is nothing to fit. Check the failure-mode column: "
            "a blank mode means still running.")
    e = np.array(cause, dtype=object)
    counts = pd.Series(n[failed], index=e[failed]).groupby(level=0).sum()
    causes = sorted(counts.index, key=lambda k: (-counts[k], k))
    if len(causes) > MAX_CAUSES:
        raise CompetingRisksError(
            f"“{mapping[CAUSE_KEY]}” has {len(causes)} different failure modes; at most {MAX_CAUSES} can "
            "compete. Group the rare ones (as “other”), or pick the failure-mode column.")

    group = None
    if mapping.get(GROUP_KEY):
        group = [_label(v) for v in df[mapping[GROUP_KEY]].tolist()]
        blank = sum(1 for g in group if g is None)
        if blank:
            raise CompetingRisksError(
                f"{_rows(blank)} no value in “{mapping[GROUP_KEY]}”, the column to compare groups by.")
        group = np.array(group, dtype=object)
    return {"x": x, "e": e, "c": c, "n": n, "causes": causes, "group": group,
            "failures": {k: float(counts[k]) for k in causes}}


# ---------------------------------------------------------------------------
# The fit
# ---------------------------------------------------------------------------

def _grid(x: np.ndarray) -> np.ndarray:
    xs = np.unique(np.concatenate([[0.0], x[np.isfinite(x)]]))
    if xs.size > CURVE_POINTS:
        idx = np.unique(np.linspace(0, xs.size - 1, CURVE_POINTS).round().astype(int))
        xs = xs[idx]
    return xs


def _incidence(model, cause, t) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.asarray(model.cif(t, cause), dtype=float).ravel()


def _cif_bounds(model, cause, t) -> Optional[np.ndarray]:
    """A mode's pointwise 90% bounds, where SurPyval gives them
    (``CompetingRisks.cb``, since 0.24): None otherwise."""
    cb = getattr(model, "cb", None)
    if not callable(cb):
        return None
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        return np.asarray(cb(t, cause, on="cif", alpha_ci=ALPHA), dtype=float).reshape(-1, 2)


def _cif_upper_one(model, cause, t) -> Optional[np.ndarray]:
    """A mode's 90% one-sided upper bound on its chance of failing by each
    time: the time by which a share has failed then has a 90% one-sided
    lower bound where this crosses the share (the B-life rule)."""
    cb = getattr(model, "cb", None)
    if not callable(cb):
        return None
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        try:
            return np.asarray(cb(t, cause, on="cif", alpha_ci=ALPHA, bound="upper"), dtype=float).ravel()
        except Exception:  # noqa: BLE001 - the time then goes without its bound
            left_out("competing_risks._cif_upper_one")
            return None


def _all_cause_upper_one(prep: dict, grid: np.ndarray, everything: np.ndarray) -> np.ndarray:
    """The all-cause failure probability's 90% one-sided upper bound (the
    Kaplan-Meier one): the upper end of its 80% two-sided interval."""
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        km = KaplanMeier.fit(prep["x"], c=prep["c"], n=prep["n"])
        cb = np.asarray(km.cb(grid, on="ff", alpha_ci=2 * ALPHA), dtype=float).reshape(-1, 2)[:, 1]
    cb[(everything == 0) & ~np.isfinite(cb)] = 0.0
    return cb


GAIN_REASON = ("No gain shown: this B10 is below the Weibull fitted to every mode's failures, so that single "
               "Weibull doesn't describe the modes together (their shapes differ) and the difference isn't a gain.")


def _weibull_b10(prep: dict, keep: np.ndarray, params: bool = False) -> dict:
    """A Weibull fitted to the failures in ``keep`` (every other row counted as still running at its
    time): ``{"alpha", "beta", "b_life", "lower", "confidence"}``, or ``{"reason"}``. ``params`` adds
    the two parameters with their 90% two-sided intervals."""
    from surpyval import Weibull

    from backend import life_bounds

    x, n = prep["x"], prep["n"]
    cc = np.where(keep, 0, 1)
    try:
        with np.errstate(all="ignore"), ignore_warnings():
            m = Weibull.fit(x, c=cc, n=n)
            life = life_bounds.time_at_reliability(m, [1.0 - ELIMINATED_B], 1.0 - ALPHA, "lower")
    except Exception as exc:  # noqa: BLE001 - the rest of the result stands
        left_out("competing_risks.eliminated")
        return {"reason": f"The Weibull fit didn't converge ({client_reason(exc, where='competing risks')})."}
    point = life["points"][0]
    out = {"alpha": _num(m.params[0]), "beta": _num(m.params[1]),
           "b_life": point["time"], "lower": point["lower"], "confidence": 1.0 - ALPHA}
    if params:
        from backend import param_intervals
        from backend.fitting.covariance import _params_with_uncertainty

        rows = _params_with_uncertainty(m, ["alpha", "beta"], param_intervals.bounds_of(Weibull))
        out["params"] = [{"name": r["name"], "value": r["value"], "ci": r.get("ci")} for r in rows]
    return out


def own_lives(prep: dict) -> list[dict]:
    """Each mode's own life: a Weibull fitted to its failures, with every other mode's failures counted
    as still running at the time they failed. The life if it were the only mode: its scale and shape
    (each with its 90% two-sided interval) and its B10 with the 90% one-sided lower bound, or a plain
    reason when it can't be fitted (the page said "Parameters: None")."""
    out = []
    for cause in prep["causes"]:
        row = {"cause": cause, "failures": prep["failures"][cause], "distribution": "Weibull", "b": ELIMINATED_B}
        if row["failures"] < 2:
            row["reason"] = "One failure: too few to fit a life to."
        else:
            row.update(_weibull_b10(prep, (prep["c"] == 0) & (prep["e"] == cause), params=True))
        out.append(row)
    return out


def as_now(prep: dict) -> dict:
    """Life as it is now on the same basis as :func:`eliminated`: a Weibull fitted to every mode's
    failures, its B10 with the 90% one-sided lower bound. Each eliminated mode's gain is read against
    this, never against the curves' (non-parametric) B10: two methods' difference isn't a gain
    (REL-04: +203 h shown where the like-for-like gain is +67 h; ANA-NRP-12: a negative one)."""
    keep = prep["c"] == 0
    out = {"failures": float(prep["n"][keep].sum()), "distribution": "Weibull", "b": ELIMINATED_B}
    if out["failures"] < 2:
        out["reason"] = "Fewer than two failures: nothing to fit a life to."
        return out
    out.update(_weibull_b10(prep, keep))
    return out


def eliminated(prep: dict, cause: str, now: dict | None = None) -> dict:
    """Life if ``cause`` were eliminated: a Weibull fitted to the other
    modes' failures, with this mode's failures treated as still running at
    the time they failed (the standard approach; it assumes the modes act
    independently). Its shape, scale and B10 with the 90% one-sided lower
    bound, and ``gain`` on ``now`` (:func:`as_now`, the same method on every
    mode); a plain reason when it can't be fitted."""
    e, c, n = prep["e"], prep["c"], prep["n"]
    keep = (c == 0) & (e != cause)
    others = [k for k in prep["causes"] if k != cause]
    out = {"cause": cause, "remaining": others, "failures": float(n[keep].sum()), "distribution": "Weibull",
           "b": ELIMINATED_B}
    if out["failures"] < 2:
        out["reason"] = ("Fewer than two failures from the other modes: nothing to fit a life to." if others
                         else "With this mode gone no failures remain: no other mode has been seen.")
        return out
    out.update(_weibull_b10(prep, keep))
    base = (now or {}).get("b_life")
    if out.get("b_life") is not None and base is not None:
        gain = out["b_life"] - base
        if gain >= 0:
            out["gain"] = gain
        else:
            # Taking a mode out can't shorten life: below the all-mode Weibull means one Weibull doesn't
            # describe every mode's failures together (ANA-NRP-12: −42 h), so no gain is given.
            out["gain_reason"] = GAIN_REASON
    return out


def _eliminated_all(prep: dict, causes: list) -> dict:
    """``{"eliminated", "eliminated_now"}``: each mode taken out, and every mode on the same basis."""
    if len(causes) <= 1:
        return {"eliminated": []}
    now = as_now(prep)
    return {"eliminated": [eliminated(prep, k, now) for k in causes], "eliminated_now": now}


def _all_cause_bounds(prep: dict, grid: np.ndarray, everything: np.ndarray) -> np.ndarray:
    """The all-cause failure probability's pointwise 90% bounds: SurPyval's
    Kaplan-Meier ``cb`` on the same data (the all-cause curve *is* the
    Kaplan-Meier one). Before the first failure the curve is 0 for certain,
    so the bound there is 0."""
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        km = KaplanMeier.fit(prep["x"], c=prep["c"], n=prep["n"])
        cb = np.asarray(km.cb(grid, on="ff", alpha_ci=ALPHA), dtype=float).reshape(-1, 2)
    certain = (everything == 0) & ~np.isfinite(cb).all(axis=1)
    cb[certain] = 0.0
    return cb


def _leads(grid: np.ndarray, cifs: dict) -> list[dict]:
    """Which mode has caused the most failures, and when that changes:
    ``[{"cause", "from"}]``. A lead held for under a tenth of the time
    range is folded into its neighbour."""
    names = list(cifs)
    stack = np.vstack([cifs[k] for k in names])
    on = stack.max(axis=0) > 0
    if not on.any():
        return []
    t = grid[on]
    lead = stack[:, on].argmax(axis=0)
    runs = []
    for i, k in enumerate(lead):
        if runs and runs[-1]["i"] == k:
            continue
        runs.append({"i": int(k), "from": float(t[i])})
    span = float(t[-1] - t[0]) or 1.0
    ends = [r["from"] for r in runs[1:]] + [float(t[-1])]
    held = [end - r["from"] for r, end in zip(runs, ends)]
    long = [r for r, h in zip(runs, held) if h >= _LEAD_MIN_SHARE * span] or [runs[int(np.argmax(held))]]
    kept = []
    for r in long:
        if not kept or kept[-1]["i"] != r["i"]:
            kept.append(r)
    return [{"cause": names[r["i"]], "from": r["from"]} for r in kept]


def _pct(p: Optional[float]) -> str:
    """A probability as a percentage, as the app writes one: whole numbers
    from 10%, two significant figures below."""
    if p is None:
        return "—"
    v = 100 * p
    if v == 0:
        return "0%"
    return f"{round(v):,}%" if abs(v) >= 10 else f"{float(f'{v:.2g}'):g}%"


def _reading(causes: list[dict], horizon: float, leads: list[dict], us: str) -> str:
    """The answer in words: which mode causes most failures by the horizon,
    and when the lead changes."""
    if not causes:
        return ""
    top = max(causes, key=lambda k: k["at"]["cif"] or 0)
    at = top["at"]
    when = f"{fmt_num(horizon)}{us}"
    if len(causes) == 1:
        text = (f"Every failure is {top['name']}: {_pct(at['cif'])} of units have failed from it by {when}. "
                "With one mode there are no competing risks.")
        return text
    text = (f"{top['name'][:1].upper()}{top['name'][1:]} causes {_pct(top['share'])} of failures by {when}: "
            f"{_pct(at['cif'])} of units fail from it by then")
    if at.get("lower") is not None and at.get("upper") is not None:
        text += f" (90% two-sided: {_pct(at['lower'])} to {_pct(at['upper'])})"
    text += "."
    if len(leads) > 1:
        first, then = leads[0], leads[1]
        text += (f" {first['cause'][:1].upper()}{first['cause'][1:]} leads early; {then['cause']} overtakes it "
                 f"at about {fmt_num(then['from'])}{us}.")
    return text


def _gray(prep: dict, horizon: float, group_column: str, us: str) -> dict:
    """Gray's test per failure mode across the groups, with each group's
    incidence of that mode at the horizon, and a sentence."""
    x, e, c, n, group = prep["x"], prep["e"], prep["c"], prep["n"], prep["group"]
    labels = sorted(set(group.tolist()), key=lambda s: (len(s), s))
    if len(labels) < 2:
        return {"available": False, "group_column": group_column,
                "reason": f"“{group_column}” has one value only, so there are no groups to compare."}
    if len(labels) > MAX_GROUPS:
        return {"available": False, "group_column": group_column,
                "reason": f"“{group_column}” has {len(labels)} values; at most {MAX_GROUPS} groups can be "
                          "compared. Pick a column with a few repeated values."}
    if len(prep["causes"]) < 2:
        return {"available": False, "group_column": group_column,
                "reason": "Every failure has the same mode, so there are no competing risks to compare."}
    per_group = {}
    for g in labels:
        sel = group == g
        try:
            per_group[g] = CompetingRisks.fit(x[sel], e[sel], c[sel], n[sel], how="Kaplan-Meier")
        except Exception:  # noqa: BLE001 - a group with no failures has no curve
            left_out("competing_risks._gray")
            per_group[g] = None
    results = []
    for cause in prep["causes"]:
        by_group = []
        for g in labels:
            m = per_group[g]
            v = None
            if m is not None:
                try:
                    v = _num(_incidence(m, cause, [horizon])[0])
                except ValueError:  # the mode never happened in this group
                    v = 0.0
            elif not ((group == g) & (c == 0)).any():
                v = 0.0
            by_group.append({"group": g, "cif": v})
        row = {"cause": cause, "by_group": by_group}
        try:
            with ignore_warnings(RuntimeWarning):
                r = gray_test(x, e, group, event=cause, c=c, n=n)
            p = _num(r.p_value)
            row.update({"statistic": _num(r.statistic), "df": int(r.df), "p_value": p,
                        "significant": p is not None and p < SIGNIFICANCE})
        except Exception as exc:  # noqa: BLE001 - one mode failing shouldn't sink the rest
            left_out("competing_risks._gray#2")
            row.update({"error": fit_state.reason(exc) or type(exc).__name__, "significant": False})
        results.append(row)
    name = _named(group_column)
    hits = sorted((r for r in results if r.get("significant")), key=lambda r: r["p_value"])
    when = f"{fmt_num(horizon)}{us}"
    if hits:
        r = hits[0]
        known = [b for b in r["by_group"] if b["cif"] is not None]
        hi = max(known, key=lambda b: b["cif"]) if known else None
        lo = min(known, key=lambda b: b["cif"]) if known else None
        text = (f"{r['cause'][:1].upper()}{r['cause'][1:]} differs by {group_column} "
                f"(Gray's test, {_p_text(r['p_value'])})")
        if hi and lo and hi is not lo:
            text += (f": by {when}, {_pct(hi['cif'])} of {name(hi['group'])}'s units fail from it, against "
                     f"{_pct(lo['cif'])} of {name(lo['group'])}'s")
        text += "."
        if len(hits) > 1:
            others = ", ".join(h["cause"] for h in hits[1:])
            text += f" So {'does' if len(hits) == 2 else 'do'} {others}."
    else:
        text = f"No failure mode differs clearly by {group_column} (Gray's test, every p ≥ 0.05)."
    return {"available": True, "group_column": group_column, "groups": labels, "results": results,
            "horizon": horizon, "sentence": text}


def _one_mode(kind: str, frame: pd.DataFrame, cause, covariates: list):
    """SurPyval's own one-mode fit behind ``CompetingRisksProportionalHazards``:
    a cause-specific Cox model is ``CoxPH`` with the other modes' failures
    as still running; Fine-Gray is ``FineGray`` for that mode."""
    if kind == "Cox":
        own = frame.assign(c=np.where(frame["e"].to_numpy(dtype=object) == cause, 0, 1))
        return CoxPH.fit_from_df(own, x_col="x", c_col="c", n_col="n", Z_cols=list(covariates))
    return FineGray.fit_from_df(frame, x_col="x", e_col="e", Z_cols=list(covariates), c_col="c", n_col="n",
                                event=cause)


def _exp(v: Optional[float]) -> Optional[float]:
    """exp(v), None for None or an overflow (a fit with no finite maximum)."""
    if v is None:
        return None
    with np.errstate(over="ignore"):
        return _num(np.exp(v))


def _values(model, name: str, k: int) -> list:
    """``model.<name>`` (a method or an array, by model) as ``k`` floats or
    Nones."""
    v = getattr(model, name, None)
    try:
        v = v() if callable(v) else v
        arr = np.asarray(v, dtype=float).ravel()
    except Exception:  # noqa: BLE001 - not available: shown as a dash
        left_out("competing_risks._values")
        return [None] * k
    return [_num(a) for a in arr] if arr.size == k else [None] * k


def _regression(kind: str, prep: dict, df: pd.DataFrame, covariates: list) -> dict:
    """Cause-specific Cox or Fine-Gray coefficients per failure mode, with
    their ratios, 90% intervals and p-values: the coefficients from
    ``CompetingRisksProportionalHazards``, the standard errors and p-values
    from SurPyval's one-mode fit of the same model (:func:`_one_mode`)."""
    if not covariates:
        raise CompetingRisksError(
            "A regression by failure mode needs covariates: tick them under Advanced on the Data step.")
    frame = pd.DataFrame({"x": prep["x"], "e": prep["e"], "c": prep["c"], "n": prep["n"]})
    for col in covariates:
        if col not in df.columns:
            raise CompetingRisksError(f"The data has no column named '{col}'.")
        values = pd.to_numeric(df[col], errors="coerce")
        if values.isna().all():
            raise CompetingRisksError(
                f"“{col}” holds text; a regression by failure mode takes numeric covariates only.")
        frame[col] = values.to_numpy(dtype=float)
    with collect_warnings() as caught:
        try:
            model = CompetingRisksProportionalHazards.fit_from_df(
                frame, x_col="x", e_col="e", Z_cols=list(covariates), c_col="c", n_col="n", model=kind)
        except Exception as exc:  # noqa: BLE001 - SurPyval's reason, as the fit's error
            raise CompetingRisksError(fit_state.reason(exc) or type(exc).__name__) from exc
        causes_sorted = sorted(getattr(model, "event_idx_map", {}), key=lambda c: model.event_idx_map[c])
        k = len(covariates)
        betas = np.asarray(model.betas, dtype=float).reshape(len(causes_sorted), k)
        ses, ps = {}, {}
        for cause in causes_sorted:
            try:
                own = _one_mode(kind, frame, cause, covariates)
                ses[cause], ps[cause] = _values(own, "standard_errors", k), _values(own, "p_values", k)
            except Exception:  # noqa: BLE001 - the coefficients stand without their intervals
                left_out("competing_risks._regression")
                ses[cause] = ps[cause] = [None] * k
    from backend.fitting import reissue_deprecations  # local: fitting imports this module
    from backend.param_intervals import wald_interval

    reissue_deprecations(caught)
    coefficients = []
    for row, cause in enumerate(causes_sorted):
        for j, covariate in enumerate(covariates):
            coef, se = _num(betas[row, j]), ses[cause][j]
            ci = wald_interval(coef, se) if coef is not None and se is not None else None
            coefficients.append({
                "cause": cause, "covariate": covariate, "coef": coef, "se": se,
                "ratio": _exp(coef),
                "ratio_ci": [_exp(v) for v in ci] if ci else [None, None],
                "p_value": ps[cause][j],
            })
    out = {"model": kind, "ratio_label": RATIO_LABELS[kind], "covariates": list(covariates),
           "coefficients": coefficients, "maximum": fit_state.state(model)}
    if kind == "Cox":
        try:
            out["aic"] = _num(model.aic())
        except Exception:  # noqa: BLE001 - the coefficients stand without it
            left_out("competing_risks._regression#2")
            pass
    notes = sorted({str(w.message).strip() for w in caught
                    if not issubclass(w.category, (DeprecationWarning, FutureWarning))})
    if notes:
        out["warnings"] = notes[:3]
    return out


def fit(distribution: str, df: pd.DataFrame, mapping: dict, covariates: Optional[list] = None,
        unit: Optional[str] = None) -> dict:
    """Fit life data by failure mode and build the payload: each mode's
    cumulative incidence with 90% bounds, the all-cause failure probability,
    each mode at a round horizon near the last failure, which mode leads
    when, Gray's test across groups (a ``g`` column), a sentence, and — for
    the regression ids — the coefficients per mode."""
    entry = CR_MODELS[distribution]
    prep = prepare(df, mapping)
    x, e, c, n = prep["x"], prep["e"], prep["c"], prep["n"]
    us = f" {unit_in_text(unit)}" if unit else ""
    try:
        with np.errstate(all="ignore"):
            model = CompetingRisks.fit(x, e, c, n, how="Kaplan-Meier")
    except Exception as exc:  # noqa: BLE001 - SurPyval's reason, as the fit's error
        raise CompetingRisksError(fit_state.reason(exc) or type(exc).__name__) from exc

    grid = _grid(x)
    causes = prep["causes"]
    cifs = {k: _incidence(model, k, grid) for k in causes}
    bounds = {k: _cif_bounds(model, k, grid) for k in causes}
    mode_bounds = all(b is not None for b in bounds.values())
    with np.errstate(all="ignore"), ignore_warnings(RuntimeWarning):
        everything = np.asarray(model.ff(grid), dtype=float).ravel()
    all_cb = _all_cause_bounds(prep, grid, everything)

    last_failure = float(x[c == 0].max())
    horizon = nice_time(last_failure)
    total = float(np.ravel(model.ff([horizon]))[0])
    rows = []
    for k in causes:
        v = float(_incidence(model, k, [horizon])[0])
        at = _cif_bounds(model, k, [horizon])
        lo, hi = at[0] if at is not None else (None, None)
        rows.append({
            "name": k, "failures": prep["failures"][k],
            # Failures from this mode up to the horizon the panel reads at
            # ("by 7,000 hours"), as well as in all.
            "failures_by": float(n[(c == 0) & (e == k) & (x <= horizon)].sum()),
            # The mode's part of the failures by the horizon: its chance by
            # then over any mode's (the estimate, which allows for the units
            # still running), the one share every tab quotes.
            "share": _num(v / total) if total > 0 else None,
            "at": {"cif": _num(v), "lower": _num(lo), "upper": _num(hi)},
        })
    leads = _leads(grid, cifs)
    total_n = float(n.sum())
    result = {
        "distribution": entry["name"],
        "distribution_id": distribution,
        "kind": "competing_risks",
        "params": [],
        "gof": [],
        "n": int(round(total_n)),
        "failed": float(n[c == 0].sum()),
        "running": float(n[c == 1].sum()),
        "causes": rows,
        "horizon": horizon,
        "last_failure": last_failure,
        "leads": leads,
        "curves": {
            "x": _nums(grid),
            "cif": {k: _nums(cifs[k]) for k in causes},
            "lower": {k: _nums(bounds[k][:, 0]) for k in causes} if mode_bounds else {},
            "upper": {k: _nums(bounds[k][:, 1]) for k in causes} if mode_bounds else {},
            "all": _nums(everything),
            "all_lower": _nums(all_cb[:, 0]),
            "all_upper": _nums(all_cb[:, 1]),
        },
        "mode_bounds": mode_bounds,
        "ci_level": round(1.0 - ALPHA, 6),  # every band and interval here, two-sided
        # A time to a share failed is a life: its bound is 90% one-sided lower,
        # read where these one-sided upper bounds on the chance cross the share.
        "one_sided": {
            "level": round(1.0 - ALPHA, 6),
            "upper": {k: _nums(u) for k in causes if (u := _cif_upper_one(model, k, grid)) is not None},
            "all_upper": _nums(_all_cause_upper_one(prep, grid, everything)),
        },
        # Each mode's own Weibull (the other modes' failures as still running).
        "own_lives": own_lives(prep),
        # Life if each mode were eliminated (the others' failures fitted, this one's as still running).
        **_eliminated_all(prep, causes),
        "version": VERSION,
        "reading": _reading(rows, horizon, leads, us),
        "cause_column": mapping.get(CAUSE_KEY),
    }
    if prep["group"] is not None:
        result["gray"] = _gray(prep, horizon, mapping[GROUP_KEY], us)
    if entry["regression"]:
        result["regression"] = _regression(entry["regression"], prep, df, list(covariates or []))
    return result


def refreshed(db, model):
    """A saved competing-risks model's results as a fit today gives them:
    one saved before :data:`VERSION` (95% bands, all-time failure counts, no
    life with a mode eliminated) is refitted from its dataset and served with
    the new numbers; nothing is written back. Any other model, or one whose
    data has gone, comes back as saved."""
    results = model.results or {}
    if results.get("kind") != "competing_risks" or (results.get("version") or 0) >= VERSION \
            or not model.dataset_id:
        return results
    key = (model.id, str(model.updated_at))
    if key in _REFRESHED:
        return _REFRESHED[key]
    from backend import fitting
    from backend.services import datasets as datasets_service

    out = results
    try:
        spec = model.spec or {}
        dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id)
        if dataset is not None:
            df = datasets_service.load_dataframe(dataset)
            fresh = fitting.fit(model.distribution_id or results.get("distribution_id"), df,
                                spec.get("mapping") or {}, covariates=spec.get("covariates") or [],
                                unit=results.get("unit") or spec.get("unit"),
                                options=spec.get("options") or None)
            out = {**results, **{k: v for k, v in fresh.items() if k not in ("functions",)}}
    except Exception:  # noqa: BLE001 - serve the saved results rather than fail the page
        left_out("competing_risks.refreshed")
        out = results
    _REFRESHED[key] = out
    if len(_REFRESHED) > 500:
        _REFRESHED.pop(next(iter(_REFRESHED)))
    return out


_REFRESHED: dict = {}
