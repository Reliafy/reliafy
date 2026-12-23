"""Correlated lives: two or more lives of one unit, fitted together (a copula).

In plain words: some units have several lives that move together. The left
and right brakes of one vehicle, the two bearings of one shaft, the pump and
the seal on one skid: when one lasts long the other tends to as well (they
share the duty, the site, the operator). Fitting each life on its own gives
each one's reliability correctly, but the chance that *both* survive a time
is then not the product of the two, which assumes they are unrelated.

A copula joins the lives: each life keeps its own distribution (its
*margin*, a Weibull say), and the copula says how they move together, with
a dependence parameter (and Kendall's tau, the same dependence on a 0-to-1
scale for positive dependence, -1 to 1 in general). From the two, the joint
reliability: the chance that every life survives its own time.

The data is one dataset with a column per life (and an optional status
column per life), one row per unit. The dataset is never paired with
another: datasets are atomic, so the lives are columns of the same rows.

Every number is SurPyval's (0.29, ``surpyval.multivariate``): the copula
family's ``fit_from_df`` fits the margins one at a time and then the copula
(IFM, the two-stage estimator), ``param_cb`` and ``kendall_tau_cb`` give the
90% two-sided intervals (Wald, on a scale where the parameter's range is the
whole line, with the Godambe covariance of the two-stage fit), and ``cb``
the joint reliability's 90% one-sided lower bound. This module only checks
the request and shapes those numbers for the app and the API.

Free: a copula fit is a numerical maximum-likelihood fit like any other.
"""

from __future__ import annotations

import math
from typing import Any, Optional

import numpy as np
import pandas as pd
import surpyval as sp
from surpyval.multivariate import Clayton, Frank, Gaussian, Gumbel, Joe, StudentT

from backend import levels
from backend.warn_capture import collect_warnings, ignore_warnings
from backend.numbers import finite_or_none as _f
from backend.optional import left_out

#: The model id in the picker, the API and a saved model's ``distribution_id``.
ID = "correlated_lives"
#: The saved model's kind (kept out of every list of one-life models).
KIND = "correlated_lives"
#: The fit option holding the other lives, the margins and the copula.
KEY = "correlated"
NAME = "Correlated lives (copula)"
#: The most lives one fit takes (the Gaussian and Student-t copulas take any number).
MAX_LIVES = 6
#: The most units drawn on the chart of one life against another (evenly spread through the rows when more).
MAX_POINTS = 500
#: The regions drawn on it: the shares of units the fitted model puts inside each.
REGIONS = (0.5, 0.9)
#: The comparison's row for lives that don't move together (each life's own fit, no copula).
UNRELATED = "unrelated"

#: The copula families offered: id -> (SurPyval family, name, how many lives it takes (None: any)).
FAMILIES = {
    "gaussian": {"copula": Gaussian, "name": "Gaussian", "max_lives": None},
    "student_t": {"copula": StudentT, "name": "Student-t", "max_lives": None},
    "frank": {"copula": Frank, "name": "Frank", "max_lives": 2},
    "clayton": {"copula": Clayton, "name": "Clayton", "max_lives": 2},
    "gumbel": {"copula": Gumbel, "name": "Gumbel", "max_lives": 2},
    "joe": {"copula": Joe, "name": "Joe", "max_lives": 2},
    # The same three turned round (rotated 180 degrees, SurPyval's ``rotation``): their strong
    # tail moves from late failures together to early failures together. Gumbel, Clayton and Joe
    # are set on the chance of failure F; without these, Best couldn't see a pair of parts that
    # fail early together and fell back to a weaker fit (MNE-COP-01: Gaussian, joint 73.7%
    # against the survival Gumbel's 75.1%).
    "gumbel_survival": {"copula": Gumbel.rotated(180), "name": "Survival Gumbel", "max_lives": 2},
    "clayton_survival": {"copula": Clayton.rotated(180), "name": "Survival Clayton", "max_lives": 2},
    "joe_survival": {"copula": Joe.rotated(180), "name": "Survival Joe", "max_lives": 2},
}
#: Fits every family that takes this many lives and keeps the lowest AIC.
BEST = "best"
DEFAULT_FAMILY = BEST

#: The distributions a life (a margin) may take: the app's ids.
MARGINS = {
    "weibull": {"dist": sp.Weibull, "name": "Weibull"},
    "lognormal": {"dist": sp.LogNormal, "name": "Lognormal"},
    "exponential": {"dist": sp.Exponential, "name": "Exponential"},
    "gamma": {"dist": sp.Gamma, "name": "Gamma"},
    "loglogistic": {"dist": sp.LogLogistic, "name": "LogLogistic"},
    "normal": {"dist": sp.Normal, "name": "Normal"},
}
DEFAULT_MARGIN = "weibull"
#: A life may also ask for ``BEST``: every distribution above fitted to that life on its own, the lowest AIC kept.

#: What a copula's parameters are, in words (the dependence parameter's range differs per family).
PARAM_WORDS = {
    "theta": "dependence θ",
    "rho": "correlation ρ",
    "nu": "degrees of freedom ν",
}
METHOD = ("Each life's distribution fitted on its own, then the copula on the fitted lives (IFM, two-stage "
          "maximum likelihood). Intervals are Wald intervals on a scale where each parameter's range is the "
          "whole line, from the two-stage (Godambe) covariance.")
#: The mapping keys a correlated-lives fit can't take, said in words (never dropped).
_REFUSED = {"xl": "inspection ranges", "xr": "inspection ranges", "tl": "late entry", "tr": "an observation end",
            "i": "an item timeline", "e": "failure modes", "g": "groups", "group": "groups",
            "x2": "a second clock", "u": "a unit column"}


class CorrelatedLivesError(ValueError):
    """A request the correlated-lives fit can't do, said in words."""


def is_correlated(distribution: str) -> bool:
    return distribution == ID


def is_model(model) -> bool:
    """A fitted SurPyval copula model."""
    from surpyval.multivariate import CopulaModel

    return isinstance(model, CopulaModel)


# ---- the request ----------------------------------------------------------------------

def clean_options(raw: Any) -> dict:
    """The ``correlated`` fit option checked: ``{"lives": [{"x", "c"}], "margins": [ids],
    "copula": id}``. ``lives`` are the lives after the first (the mapping's x and c); ``margins``
    may be one id for every life or one per life (the first life's first). Raises
    :class:`CorrelatedLivesError`."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise CorrelatedLivesError("The correlated-lives options must be an object: lives, margins and copula.")
    unknown = sorted(set(raw) - {"lives", "margins", "copula"})
    if unknown:
        raise CorrelatedLivesError(f"Correlated lives take lives, margins and copula; not {', '.join(unknown)}.")
    lives_in = raw.get("lives") or []
    if not isinstance(lives_in, list):
        raise CorrelatedLivesError("lives must be a list of the other lives' columns: [{\"x\": ..., \"c\": ...}].")
    lives = []
    for i, life in enumerate(lives_in):
        if isinstance(life, str):
            life = {"x": life}
        if not isinstance(life, dict):
            raise CorrelatedLivesError(f"Life {i + 2} must name its column: {{\"x\": ..., \"c\": ...}}.")
        extra = sorted(set(life) - {"x", "c"})
        if extra:
            raise CorrelatedLivesError(f"Life {i + 2} takes x (its column) and c (its status column); "
                                       f"not {', '.join(extra)}.")
        x = str(life.get("x") or "").strip()
        if not x:
            raise CorrelatedLivesError(f"Life {i + 2} needs its column (x).")
        c = str(life.get("c") or "").strip() or None
        lives.append({"x": x, **({"c": c} if c else {})})
    copula = str(raw.get("copula") or DEFAULT_FAMILY).strip().lower().replace("-", "_")
    if copula in ("t", "studentt", "student"):
        copula = "student_t"
    if copula != BEST and copula not in FAMILIES:
        raise CorrelatedLivesError(f"Unknown copula '{copula}'. Choose best, or one of: {', '.join(FAMILIES)}.")
    margins = raw.get("margins")
    if margins in (None, "", []):
        margins = []
    elif isinstance(margins, str):
        margins = [margins]
    if not isinstance(margins, list):
        raise CorrelatedLivesError("margins must be a distribution id, or a list of one per life.")
    margins = [str(m or DEFAULT_MARGIN).strip().lower() for m in margins]
    for m in margins:
        if m != BEST and m not in MARGINS:
            raise CorrelatedLivesError(f"Unknown life distribution '{m}'. Choose best, or one of: "
                                       f"{', '.join(MARGINS)}.")
    return {"lives": lives, "margins": margins, "copula": copula}


def _margins_for(n_lives: int, margins: list) -> list:
    if not margins:
        return [DEFAULT_MARGIN] * n_lives
    if len(margins) == 1:
        return margins * n_lives
    if len(margins) != n_lives:
        raise CorrelatedLivesError(f"Give one life distribution for every life ({n_lives}), or one for all; "
                                   f"got {len(margins)}.")
    return margins


def _status(df: pd.DataFrame, col: Optional[str], c_invert: bool, c_map: Optional[dict]) -> Optional[np.ndarray]:
    """A life's status column as codes (0 failed, 1 still running, -1 failed before), read the
    way the first life's status is read (its words or flipped flags)."""
    if not col:
        return None
    if c_map:
        from backend import fitting

        df = fitting.map_censor_column(df, col, c_map)
    values = pd.to_numeric(df[col], errors="coerce")
    if values.isna().any():
        rows = (np.flatnonzero(values.isna().to_numpy()) + 1)[:5]
        raise CorrelatedLivesError(f"'{col}' has a status that isn't a code (0 = failed, 1 = still running) on "
                                   f"row{'s' if len(rows) > 1 else ''} {', '.join(map(str, rows))}.")
    codes = values.to_numpy(dtype=float)
    if c_invert:
        codes = np.where(codes == 0, 1.0, np.where(codes == 1, 0.0, codes))
    bad = ~np.isin(codes, (0, 1, -1))
    if bad.any():
        if np.isin(codes[bad], (2,)).all():
            raise CorrelatedLivesError(f"'{col}' flags interval-censored rows (2): correlated lives take a time per "
                                       "life, failed or still running, not inspection ranges.")
        raise CorrelatedLivesError(f"'{col}' has codes other than 0 (failed), 1 (still running) and -1 (failed "
                                   "before this time).")
    return codes.astype(int)


def prepare(df: pd.DataFrame, mapping: dict, opts: dict, c_invert: bool = False,
            c_map: Optional[dict] = None) -> dict:
    """The data a copula fit takes, checked: ``{"frame", "x_cols", "c_cols", "n_col", "names",
    "dropped"}``, with the status columns read as codes into the frame's own columns. Raises
    :class:`CorrelatedLivesError`."""
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    refused = sorted({words for k, words in _REFUSED.items() if mapping.get(k)})
    if refused:
        raise CorrelatedLivesError(f"Correlated lives take a time per life (failed or still running) and an "
                                   f"optional count per row, not {', '.join(refused)}. Change the reading for "
                                   "this fit, or choose another model.")
    if not mapping.get("x"):
        raise CorrelatedLivesError("Correlated lives need the first life's column (x) and at least one more.")
    lives = [{"x": mapping["x"], **({"c": mapping["c"]} if mapping.get("c") else {})}, *opts["lives"]]
    if len(lives) < 2:
        raise CorrelatedLivesError("Correlated lives need two or more life columns: add the other lives' columns "
                                   "(lives).")
    if len(lives) > MAX_LIVES:
        raise CorrelatedLivesError(f"Correlated lives take at most {MAX_LIVES} lives in one fit.")
    columns = [life["x"] for life in lives]
    if len(set(columns)) != len(columns):
        raise CorrelatedLivesError("Each life needs its own column: the same column is given twice.")
    used = set(columns) | {mapping.get("n")} - {None}
    for life in lives:
        if life.get("c") in used or (life.get("c") and life["c"] in columns):
            raise CorrelatedLivesError(f"'{life['c']}' is already used as a life or count column; a status column "
                                       "needs its own column.")
    status_cols = [life.get("c") for life in lives if life.get("c")]
    if len(set(status_cols)) != len(status_cols):
        raise CorrelatedLivesError("Each life needs its own status column: the same status column is given twice.")
    for col in [*columns, *status_cols, *([mapping["n"]] if mapping.get("n") else [])]:
        if col not in df.columns:
            raise CorrelatedLivesError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(map(str, df.columns))}.")

    frame = pd.DataFrame(index=df.index)
    for k, col in enumerate(columns):
        frame[f"x{k}"] = pd.to_numeric(df[col], errors="coerce")
    blank = frame.isna().any(axis=1).to_numpy()
    if blank.all():
        raise CorrelatedLivesError("No row has a number in every life's column.")
    c_cols = []
    for k, life in enumerate(lives):
        # The first life's status is the mapping's c, already read (flipped or mapped) by the fit.
        codes = _status(df, life.get("c"), c_invert and k > 0, c_map if k > 0 else None)
        frame[f"c{k}"] = codes if codes is not None else 0
        c_cols.append(f"c{k}")
    n_col = None
    if mapping.get("n"):
        counts = pd.to_numeric(df[mapping["n"]], errors="coerce")
        if counts.isna().any() or (counts <= 0).any() or (counts % 1 != 0).any():
            raise CorrelatedLivesError(f"'{mapping['n']}' must be a whole number of units on every row.")
        frame["n"] = counts.astype(int)
        n_col = "n"
    frame = frame.loc[~blank].reset_index(drop=True)
    if (frame[[f"x{k}" for k in range(len(columns))]] < 0).any().any():
        raise CorrelatedLivesError("A life can't be negative: check the life columns.")
    for k, col in enumerate(columns):
        if not (frame[f"c{k}"] == 0).any():
            raise CorrelatedLivesError(f"'{col}' has no failures, so its life can't be fitted. Every life needs at "
                                       "least one failure.")
    return {"frame": frame, "x_cols": [f"x{k}" for k in range(len(columns))], "c_cols": c_cols, "n_col": n_col,
            "names": columns, "status": [life.get("c") for life in lives], "dropped": int(blank.sum())}


# ---- the fit --------------------------------------------------------------------------

def _best_margins(data: dict, margins: list) -> tuple[list, dict]:
    """``(margins, compared)``: each life that asks for ``BEST`` given the distribution with the lowest AIC on
    that life alone (the first of the two stages, so the lowest for the lives together before the copula), and
    what was tried for it: ``{life: [{"id", "name", "aic", "delta_aic", "chosen"}]}``, lowest first."""
    kept, compared = list(margins), {}
    frame = data["frame"]
    n = frame[data["n_col"]].to_numpy() if data["n_col"] else None
    for k, margin in enumerate(margins):
        if margin != BEST:
            continue
        x, c = frame[data["x_cols"][k]].to_numpy(dtype=float), frame[data["c_cols"][k]].to_numpy()
        tried = []
        for m, entry in MARGINS.items():
            try:
                with ignore_warnings():
                    aic = _aic(entry["dist"].fit(x=x, c=c, n=n))
            except Exception:  # noqa: BLE001 - a distribution that can't fit this life sits out
                left_out("correlated_lives._best_margins")
                aic = None
            if aic is not None:
                tried.append({"id": m, "name": entry["name"], "aic": aic})
        if not tried:
            raise CorrelatedLivesError(f"No distribution could be fitted to {data['names'][k]} on its own. "
                                       "Check that column.")
        tried.sort(key=lambda t: t["aic"])
        kept[k] = tried[0]["id"]
        compared[k] = [{**t, "delta_aic": t["aic"] - tried[0]["aic"], "chosen": i == 0} for i, t in enumerate(tried)]
    return kept, compared


def _fit_family(family: str, data: dict, margins: list, unit: Optional[str]):
    entry = FAMILIES[family]
    kwargs = {"x_cols": data["x_cols"], "c_cols": data["c_cols"],
              "margins": [MARGINS[m]["dist"] for m in margins]}
    if data["n_col"]:
        kwargs["n_col"] = data["n_col"]
    with collect_warnings() as caught:
        model = entry["copula"].fit_from_df(data["frame"], **kwargs, unit=unit)
    return model, [str(w.message) for w in caught]


def _aic(model) -> Optional[float]:
    try:
        return _f(model.aic())
    except Exception:  # noqa: BLE001
        left_out("correlated_lives._aic")
        return None


def _families_for(n_lives: int) -> list:
    return [k for k, e in FAMILIES.items() if e["max_lives"] is None or n_lives <= e["max_lives"]]


def fit(df: pd.DataFrame, mapping: dict, raw_options: Any, unit: Optional[str] = None,
        c_invert: bool = False, c_map: Optional[dict] = None) -> dict:
    """Fit the lives and their copula, and build the payload. Raises :class:`CorrelatedLivesError`."""
    from backend import fitting

    opts = clean_options(raw_options)
    data = prepare(df, mapping, opts, c_invert, c_map)
    n_lives = len(data["names"])
    margins, compared = _best_margins(data, _margins_for(n_lives, opts["margins"]))
    label = fitting.surpyval_unit(unit)
    family = opts["copula"]
    comparison = None
    if family == BEST:
        fits = []
        for fam in _families_for(n_lives):
            try:
                model, caught = _fit_family(fam, data, margins, label)
            except Exception as exc:  # noqa: BLE001 - a family that can't fit this data sits out, said so
                left_out("correlated_lives.fit")
                fits.append({"id": fam, "name": FAMILIES[fam]["name"], "aic": None, "error": str(exc)[:200]})
                continue
            fits.append({"id": fam, "name": FAMILIES[fam]["name"], "aic": _aic(model), "model": model,
                         "warnings": caught, "verified": getattr(model, "maximum", None) == "verified"})
        ranked = [f for f in fits if f.get("verified") and f.get("aic") is not None]
        if not ranked:
            raise CorrelatedLivesError("No copula family reached a verified maximum on this data. Try a named "
                                       "family, or check the lives' columns.")
        winner = min(ranked, key=lambda f: f["aic"])
        family, model, caught = winner["id"], winner["model"], winner["warnings"]
        comparison = [{"id": f["id"], "name": f["name"], "aic": f.get("aic"),
                       "delta_aic": (f["aic"] - winner["aic"]) if f.get("aic") is not None else None,
                       "chosen": f["id"] == family,
                       **({"note": "did not reach a verified maximum"} if f.get("aic") is not None
                          and not f.get("verified") else {}),
                       **({"note": f["error"]} if f.get("error") else {})}
                      for f in sorted(fits, key=lambda f: (f.get("aic") is None, f.get("aic") or 0))]
    else:
        if FAMILIES[family]["max_lives"] is not None and n_lives > FAMILIES[family]["max_lives"]:
            raise CorrelatedLivesError(f"The {FAMILIES[family]['name']} copula joins two lives; for {n_lives} "
                                       "choose Gaussian or Student-t (or best).")
        try:
            model, caught = _fit_family(family, data, margins, label)
        except CorrelatedLivesError:
            raise
        except Exception as exc:
            raise CorrelatedLivesError(str(exc) or type(exc).__name__) from exc
    result = build_result(model, data, margins, family, opts, caught, comparison, unit)
    for k, tried in compared.items():
        result["lives"][k]["compared"] = tried
    return result


def _margin_block(model, k: int, data: dict, margin_id: str) -> dict:
    from backend import fitting, life_bounds, param_intervals

    m = model.margins[k]
    dist = MARGINS[margin_id]["dist"]
    names = list(getattr(dist, "parameter_names", []) or [])
    params = fitting._params_with_uncertainty(m, names, param_intervals.bounds_of(dist))
    c = data["frame"][data["c_cols"][k]].to_numpy()
    n = data["frame"][data["n_col"]].to_numpy() if data["n_col"] else np.ones(len(c), dtype=int)
    life = life_bounds.life_for(m)
    return {
        "column": data["names"][k],
        "status_column": data["status"][k],
        "failures": int(n[c == 0].sum()),
        "running": int(n[c == 1].sum()),
        "distribution_id": margin_id,
        "distribution": MARGINS[margin_id]["name"],
        "params": [{"name": p["name"], "value": p["value"], "ci": p.get("ci")} for p in params],
        **({"life": life} if life else {}),
    }


def _copula_block(model, family: str) -> dict:
    params = []
    for name, value in zip(model.parameter_names, np.atleast_1d(model.params)):
        ci = None
        try:
            with ignore_warnings():
                cb = np.asarray(model.param_cb(name, alpha_ci=levels.ALPHA), dtype=float).ravel()
            if cb.size == 2 and np.all(np.isfinite(cb)):
                ci = [float(cb[0]), float(cb[1])]
        except Exception:  # noqa: BLE001 - no interval rather than a wrong one
            left_out("correlated_lives._copula_block")
            ci = None
        base = name.split("_")[0]
        pair = name[len(base) + 1:].split("_") if "_" in name else None
        params.append({"name": name, "value": _f(value), "ci": ci,
                       "words": PARAM_WORDS.get(base, name) + (f" between lives {int(pair[0]) + 1} and "
                                                              f"{int(pair[1]) + 1}" if pair and len(pair) == 2
                                                              and all(p.isdigit() for p in pair) else "")})
    tau = tau_ci = None
    if len(getattr(model, "margins", [])) == 2:
        try:
            tau = _f(model.kendall_tau())
            with ignore_warnings():
                cb = np.asarray(model.kendall_tau_cb(alpha_ci=levels.ALPHA), dtype=float).ravel()
            tau_ci = [float(cb[0]), float(cb[1])] if cb.size == 2 and np.all(np.isfinite(cb)) else None
        except Exception:  # noqa: BLE001
            left_out("correlated_lives._copula_block#2")
            pass
    return {"id": family, "name": FAMILIES[family]["name"], "params": params,
            **({"kendall_tau": tau, "kendall_tau_ci": tau_ci} if tau is not None else {}),
            "ci_level": levels.LEVEL, "ci_sides": "two-sided", "method": METHOD}


def joint(model, at) -> dict:
    """The joint reliability at one time per life: the chance every life survives its own time,
    with its 90% one-sided lower bound, each life's own reliability, and the product of those
    (what the joint reliability would be if the lives were unrelated). Also the chance every life
    has failed by its own time (``all_fail``, the joint CDF) with its 90% one-sided upper bound, and
    the product of each life's chance of failure (``all_fail_independent``). Raises
    :class:`CorrelatedLivesError` on a bad request."""
    d = len(model.margins)
    try:
        point = [float(v) for v in at]
    except (TypeError, ValueError):
        raise CorrelatedLivesError(f"Give one time per life ({d}) as numbers.") from None
    if len(point) != d:
        raise CorrelatedLivesError(f"Give one time per life: {d} times, in the lives' order.")
    if any(not math.isfinite(v) or v < 0 for v in point):
        raise CorrelatedLivesError("Each time must be a number of zero or more.")
    with ignore_warnings():
        r = _f(np.asarray(model.sf([point]), dtype=float).ravel()[0])
        lower = None
        try:
            lower = _f(np.asarray(model.cb([point], on="sf", bound="lower", alpha_ci=levels.ALPHA),
                                  dtype=float).ravel()[0])
        except Exception:  # noqa: BLE001 - no bound rather than a wrong one
            left_out("correlated_lives.joint")
            lower = None
        each = [_f(np.asarray(m.sf(t), dtype=float).ravel()[0]) for m, t in zip(model.margins, point)]
        # Every life failed by its own time (the joint CDF, DSC-J04), with its 90% one-sided upper
        # bound: a chance of failure takes the upper bound, as the joint reliability takes the lower.
        all_fail = all_fail_upper = None
        try:
            all_fail = _f(np.asarray(model.ff([point]), dtype=float).ravel()[0])
            all_fail_upper = _f(np.asarray(model.cb([point], on="ff", bound="upper", alpha_ci=levels.ALPHA),
                                           dtype=float).ravel()[0])
        except Exception:  # noqa: BLE001 - no bound rather than a wrong one
            left_out("correlated_lives.joint#2")
            all_fail_upper = None
    independent = float(np.prod(each)) if all(e is not None for e in each) else None
    all_fail_independent = float(np.prod([1.0 - e for e in each])) if all(e is not None for e in each) else None
    return {"at": point, "reliability": r, "lower": lower, "each": each, "independent": independent,
            "bound": "lower", "level": levels.LEVEL, "all_fail": all_fail, "all_fail_upper": all_fail_upper,
            "all_fail_independent": all_fail_independent}


def _quantile(margin, p: float) -> Optional[float]:
    try:
        return _f(np.asarray(margin.qf(p), dtype=float).ravel()[0])
    except Exception:  # noqa: BLE001
        left_out("correlated_lives._quantile")
        return None


def _joint_rows(model) -> list:
    """The joint reliability with every life at its own B10, and at its own median: two rows of
    labelled numbers, each with what it would be if the lives were unrelated."""
    rows = []
    for label, p in (("Each life at its own B10 life", 0.10), ("Each life at its own median life", 0.50)):
        at = [_quantile(m, p) for m in model.margins]
        if any(a is None for a in at):
            continue
        rows.append({"label": label, **joint(model, at)})
    return rows


def _unrelated_aic(model) -> Optional[float]:
    """The AIC with no copula: the lives' own fits, unrelated (a copula's log-likelihood is theirs plus its own)."""
    try:
        return _f(sum(float(m.aic()) for m in model.margins))
    except Exception:  # noqa: BLE001 - no row rather than a wrong one
        left_out("correlated_lives._unrelated_aic")
        return None


def _with_unrelated(comparison: Optional[list], model, family: str) -> Optional[list]:
    """The copulas compared, with a row for lives that don't move together, by AIC. A copula chosen by name has
    only that one beside it."""
    alone = _unrelated_aic(model)
    kept = _aic(model)
    if alone is None or kept is None:
        return comparison
    rows = comparison or [{"id": family, "name": FAMILIES[family]["name"], "aic": kept, "delta_aic": 0.0,
                           "chosen": True}]
    rows = [*rows, {"id": UNRELATED, "name": "None: lives unrelated", "aic": alone, "delta_aic": alone - kept,
                    "chosen": False}]
    return sorted(rows, key=lambda r: (r["aic"] is None, r["aic"] or 0))


def _pairs(data: dict) -> dict:
    """Each unit's lives, for the chart of one life against another: ``{"x": [[...] per life], "running": [[0/1]
    per life], "units", "drawn"}``. At most ``MAX_POINTS`` rows, evenly spread."""
    frame = data["frame"]
    rows = np.arange(len(frame))
    if len(rows) > MAX_POINTS:
        rows = np.unique(np.linspace(0, len(frame) - 1, MAX_POINTS).round().astype(int))
    picked = frame.iloc[rows]
    return {"x": [[_f(v) for v in picked[c]] for c in data["x_cols"]],
            "running": [[int(v == 1) for v in picked[c]] for c in data["c_cols"]],
            "rows": int(len(frame)), "drawn": int(len(rows))}


def _regions(model, data: dict, cells: int = 160) -> list:
    """Two lives: where the fitted model puts ``REGIONS`` of the units, and where it would if the lives were
    unrelated: ``[{"share", "related", "x", "y"}]``, each outline the density's contour that holds that share
    (``None`` between its pieces). Empty when the density can't be summed over the chart (a life whose density
    has no limit at 0), or without contourpy."""
    if len(model.margins) != 2:
        return []
    try:
        import contourpy
    except ImportError:  # pragma: no cover - matplotlib brings it
        return []
    try:
        with ignore_warnings():
            ends = [max(float(np.ravel(m.qf(0.9995))[0]), float(data["frame"][c].max()) * 1.05)
                    for m, c in zip(model.margins, data["x_cols"])]
            axes = [(np.arange(cells) + 0.5) * end / cells for end in ends]
            area = (ends[0] / cells) * (ends[1] / cells)
            grid = np.array([[a, b] for b in axes[1] for a in axes[0]])
            joint_pdf = np.asarray(model.pdf(grid), dtype=float).reshape(cells, cells)
            apart = np.outer(*[np.asarray(m.df(axis), dtype=float).ravel()
                               for m, axis in zip(reversed(model.margins), reversed(axes))])
        out = []
        for related, density in ((True, joint_pdf), (False, apart)):
            mass = density.ravel() * area
            if not np.isfinite(mass).all() or abs(mass.sum() - 1.0) > 0.02:
                continue
            order = np.sort(density.ravel())[::-1]
            held = np.cumsum(order) * area
            lines = contourpy.contour_generator(*axes, density, line_type=contourpy.LineType.Separate)
            for share in REGIONS:
                xs: list = []
                ys: list = []
                for seg in lines.lines(float(order[int(np.searchsorted(held, share))])):
                    if xs:
                        xs.append(None)
                        ys.append(None)
                    xs += [float(f"{v:.5g}") for v in seg[:, 0]]
                    ys += [float(f"{v:.5g}") for v in seg[:, 1]]
                if xs:
                    out.append({"share": share, "related": related, "x": xs, "y": ys})
        return out
    except Exception:  # noqa: BLE001 - the units alone are drawn, rather than a wrong outline
        left_out("correlated_lives._regions")
        return []


def _curve(model, data: dict, points: int = 60) -> Optional[dict]:
    """With every life at the same time t, over the data's range: the joint reliability (the chance all of them
    last to t), its lower bound and the product of the lives' own reliabilities; and the chance every life has
    failed by t (``all_fail``), its upper bound and the product of the lives' own chances of failure."""
    xs = data["frame"][data["x_cols"]].to_numpy(dtype=float)
    hi = float(np.nanmax(xs)) * 1.1 if xs.size else 1.0
    grid = np.linspace(0.0, hi, points)
    pts = np.repeat(grid[:, None], len(model.margins), axis=1)
    with ignore_warnings():
        try:
            r = np.asarray(model.sf(pts), dtype=float).ravel()
        except Exception:  # noqa: BLE001
            left_out("correlated_lives._curve")
            return None
        try:
            lower = np.asarray(model.cb(pts, on="sf", bound="lower", alpha_ci=levels.ALPHA), dtype=float).ravel()
        except Exception:  # noqa: BLE001
            left_out("correlated_lives._curve#2")
            lower = np.full_like(r, np.nan)
        own = [np.asarray(m.sf(grid), dtype=float).ravel() for m in model.margins]
        prod = np.prod(own, axis=0)
        try:
            fail = np.asarray(model.ff(pts), dtype=float).ravel()
            fail_upper = np.asarray(model.cb(pts, on="ff", bound="upper", alpha_ci=levels.ALPHA),
                                    dtype=float).ravel()
        except Exception:  # noqa: BLE001
            left_out("correlated_lives._curve#3")
            fail = fail_upper = None
    clean = lambda a: [_f(v) for v in a]  # noqa: E731
    out = {"x": grid.tolist(), "joint": clean(r), "lower": clean(lower), "independent": clean(prod)}
    if fail is not None:
        out.update(all_fail=clean(fail), all_fail_upper=clean(fail_upper),
                   all_fail_independent=clean(np.prod([1.0 - s for s in own], axis=0)))
    return out


def build_result(model, data: dict, margins: list, family: str, opts: dict, caught: list,
                 comparison: Optional[list], unit: Optional[str]) -> dict:
    from backend import fitting

    maximum = getattr(model, "maximum", None)
    lives = [_margin_block(model, k, data, margins[k]) for k in range(len(data["names"]))]
    cache_id = fitting._store_model(model, np.asarray([], dtype=float), [])
    ll = None
    try:
        v = getattr(model, "log_likelihood", None)
        ll = _f(v() if callable(v) else v)
    except Exception:  # noqa: BLE001
        left_out("correlated_lives.build_result")
        ll = None
    gof = [g for g in (
        {"id": "log_likelihood", "label": "Log-likelihood", "value": ll},
        {"id": "aic", "label": "AIC", "value": _aic(model)},
        {"id": "bic", "label": "BIC", "value": _f(model.bic()) if callable(getattr(model, "bic", None)) else None},
    ) if g["value"] is not None]
    n_units = int(data["frame"][data["n_col"]].sum()) if data["n_col"] else int(len(data["frame"]))
    warnings = list(dict.fromkeys(caught))
    if data["dropped"]:
        warnings.append(f"{data['dropped']} row{'s' if data['dropped'] != 1 else ''} with a blank life "
                        f"{'were' if data['dropped'] != 1 else 'was'} left out: every row needs a number in each "
                        "life's column.")
    result = {
        "kind": KIND,
        "distribution": f"Correlated lives ({FAMILIES[family]['name']} copula)",
        "distribution_id": ID,
        "n": n_units,
        "lives": lives,
        "copula": _copula_block(model, family),
        "joint": _joint_rows(model),
        "curve": _curve(model, data),
        "pairs": {**_pairs(data), "regions": _regions(model, data)},
        "gof": gof,
        "maximum": maximum,
        "fit_ok": maximum == "verified",
        "ci_level": levels.LEVEL,
        "functions": {"model_id": cache_id},
        # Kept with a saved model so a refit makes the same fit (the family chosen, not "best").
        "options": {KEY: {"lives": opts["lives"], "margins": margins, "copula": family}},
    }
    every = bool(comparison)
    comparison = _with_unrelated(comparison, model, family)
    if comparison:
        result["comparison"] = comparison
        result["comparison_note"] = ("Every family that takes this many lives was fitted; the lowest AIC was kept."
                                     if every else "The copula chosen, beside each life's own fit with no copula.")
    if warnings:
        result["warnings"] = warnings
    if maximum != "verified":
        result["fit_warning"] = ("The copula fit did not reach a verified maximum; check the lives' columns before "
                                 "relying on it.")
    return result


def joint_for(entry_model, body: Optional[dict]) -> dict:
    """The joint-reliability request on a live model (the app's calculator and the API):
    ``{"at": [t1, t2, ...]}``. Raises :class:`CorrelatedLivesError`."""
    if not is_model(entry_model):
        raise CorrelatedLivesError("This model isn't a correlated-lives model.")
    at = (body or {}).get("at")
    if not isinstance(at, list):
        raise CorrelatedLivesError("Give `at`: one time per life, in the lives' order.")
    return joint(entry_model, at)
