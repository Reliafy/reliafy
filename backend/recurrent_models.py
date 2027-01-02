"""Recurrent-event models beyond minimal repair (#65).

:mod:`backend.recurrent` fits the minimal-repair (Poisson-process) models:
Crow-AMSAA, Duane, HPP and Cox-Lewis. This module adds, from
:mod:`surpyval.recurrent`:

- **intensity regression**: ``ProportionalIntensityNHPP``, the failure
  intensity of each system scaled by its covariates (site, duty, ...);
- **imperfect repair**: the generalized renewal process (Kijima I and II),
  ARA and ARI (Doyen and Gaudoin) and the G1 renewal process, each with its
  repair-effectiveness parameter in words, ``repair_test()`` as a verdict and
  each system's next-failure distribution;
- **gapped observation**: each system's observation windows (``windows=``),
  for the Poisson-process models;
- **cause marks**: ``CauseSpecificMCF`` and ``CauseSpecificNHPP`` when the
  data has a cause (failure-mode) column: the MCF of each cause with its
  90% band and a Crow-AMSAA fit per cause.

Every statistic comes from SurPyval; this module only prepares the inputs
and puts the results in words.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import surpyval

from backend import log_facts
from backend import fit_state
from backend.fitting import FitError, _json_safe, surpyval_unit
from backend.method_labels import note_fit
from backend.numbers import exp_interval
from backend.units import canonical_unit
from surpyval.recurrent import (
    ARA,
    ARI,
    CauseSpecificMCF,
    CauseSpecificNHPP,
    CoxLewis,
    CrowAMSAA,
    Duane,
    GeneralizedOneRenewal,
    GeneralizedRenewal,
    NonParametricCounting,
    ProportionalIntensityNHPP,
)
from backend.errors import client_message
from backend.warn_capture import ignore_warnings
from backend.optional import left_out

# The models this module fits, by family. ``regression``: a Poisson process
# whose intensity is scaled by covariates; ``renewal``: imperfect repair.
EXTRA_MODELS = {
    "pi_nhpp": {
        "name": "Proportional intensity (covariates)", "short": "Proportional intensity", "family": "regression",
        "desc": "Each system's failure rate is a shared baseline (Crow-AMSAA by default) scaled by its "
                "covariates: which site, duty or condition drives the repair rate.",
    },
    "grp_i": {
        "name": "Generalised renewal (Kijima I)", "short": "GRP Kijima I", "family": "renewal",
        "desc": "Imperfect repair: each repair takes off part of the age gained since the last repair "
                "(Weibull time to failure).",
    },
    "grp_ii": {
        "name": "Generalised renewal (Kijima II)", "short": "GRP Kijima II", "family": "renewal",
        "desc": "Imperfect repair: each repair takes off part of the system's whole age (Weibull time to failure).",
    },
    "ara": {
        "name": "Arithmetic reduction of age (ARA)", "short": "ARA", "family": "renewal",
        "desc": "Imperfect repair that takes off part of the age of the last few failures (Weibull time to "
                "failure). With a memory of 1 it is Kijima I; with all repairs, Kijima II.",
    },
    "ari": {
        "name": "Arithmetic reduction of intensity (ARI)", "short": "ARI", "family": "renewal",
        "desc": "Imperfect repair that lowers the failure rate itself after each repair, on a Crow-AMSAA "
                "baseline.",
    },
    "g1": {
        "name": "G1 renewal (geometric gaps)", "short": "G1 renewal", "family": "renewal",
        "desc": "Each time between failures is a fixed multiple of the one before: shrinking gaps mean "
                "deterioration (Weibull time to failure).",
    },
    "renewal": {
        "name": "Renewal (as good as new)", "short": "Renewal", "family": "renewal",
        "desc": "Every repair leaves the system as good as new: each time between failures comes from one "
                "fitted distribution (Weibull, lognormal, gamma or exponential).",
    },
}

#: The renewal model's distributions of the time between failures.
RENEWAL_DISTS = {"weibull": surpyval.Weibull, "lognormal": surpyval.LogNormal, "gamma": surpyval.Gamma,
                 "exponential": surpyval.Exponential}
RENEWAL_DIST_NAMES = {"weibull": "Weibull", "lognormal": "lognormal", "gamma": "gamma",
                      "exponential": "exponential"}

BASELINES = {"crow_amsaa": CrowAMSAA, "duane": Duane, "cox_lewis": CoxLewis}
BASELINE_NAMES = {"crow_amsaa": "Crow-AMSAA", "duane": "Duane", "cox_lewis": "Cox-Lewis"}

CI_LEVEL = 0.90  # two-sided, the app's rule (backend.levels)
_MAX_LEVELS = 12        # levels of one categorical covariate
_MAX_CAUSES = 12        # causes shown, most failures first
_UNIT_ROWS = 50         # systems in the next-failure table
_UNIT_CURVES = 8        # systems drawn in the next-failure chart
_GRID = 200
_SLOW_CVM_BOOT = 40     # bootstrap refits for the families whose refit is slow
_SLOW_CVM_EVENTS = 600  # ... skipped past this many events
_NO_CAUSE = "No cause given"


def family(model_id: str) -> str:
    """``nhpp``, ``regression`` or ``renewal``."""
    return EXTRA_MODELS.get(model_id, {}).get("family", "nhpp")


def model_name(model_id: str, options: dict | None = None) -> str:
    entry = EXTRA_MODELS[model_id]
    opts = options or {}
    if model_id == "pi_nhpp" and opts.get("baseline", "crow_amsaa") != "crow_amsaa":
        return f"{entry['name']}, {BASELINE_NAMES[opts['baseline']]} baseline"
    if model_id in ("ara", "ari"):
        return f"{entry['name'].split(' (')[0]} ({entry['short']}, {_memory_label(opts.get('m'))})"
    if model_id == "renewal":
        return f"{entry['name']}, {RENEWAL_DIST_NAMES[opts.get('dist', 'weibull')]} gaps"
    return entry["name"]


def _memory_label(m) -> str:
    """What each repair acts on, in words: "last repair", "last 2 repairs",
    "every repair" (the model's memory)."""
    if m in (None, "all") or (isinstance(m, float) and not np.isfinite(m)):
        return "every repair"
    m = int(m)
    return "last repair" if m == 1 else f"last {m} repairs"


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------

def clean_options(model_id: str, options: dict | None) -> dict:
    """The model's options, validated: ``baseline`` (proportional intensity,
    ARI) and ``m``, the memory of ARA / ARI (a whole number of repairs, or
    ``"all"``)."""
    opts = dict(options or {})
    out: dict = {}
    if model_id in ("pi_nhpp", "ari"):
        baseline = opts.get("baseline") or "crow_amsaa"
        if baseline not in BASELINES:
            raise FitError(f"Unknown baseline '{baseline}'. Choose one of: {', '.join(BASELINES)}.")
        out["baseline"] = baseline
    if model_id == "renewal":
        dist = str(opts.get("dist") or "weibull").strip().lower()
        if dist not in RENEWAL_DISTS:
            raise FitError(f"Unknown distribution '{dist}' for the renewal model. Choose one of: "
                           f"{', '.join(RENEWAL_DISTS)}.")
        out["dist"] = dist
    if model_id in ("ara", "ari"):
        m = opts.get("m")
        if m in (None, ""):
            m = 2 if model_id == "ara" else 1
        if isinstance(m, str) and m.strip().lower() in ("all", "inf", "infinity", "∞"):
            out["m"] = "all"
        else:
            try:
                m = int(float(m))
            except (TypeError, ValueError):
                raise FitError("The memory must be a whole number of repairs (1, 2, …) or 'all'.")
            if m < 1:
                raise FitError("The memory must be at least 1 repair.")
            out["m"] = m
    return out


def _memory(opts: dict):
    m = opts.get("m", 1)
    return np.inf if m == "all" else int(m)


# ---------------------------------------------------------------------------
# Inputs: covariates, end-of-observation rows, windows, causes
# ---------------------------------------------------------------------------

def keep_mask(df: pd.DataFrame, mapping: dict) -> pd.Series:
    """The event rows: a numeric event time and a system id."""
    from backend.recurrent import _blank_ids

    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    return x.notna() & ~_blank_ids(df[mapping["i"]])


def covariates(df: pd.DataFrame, mapping: dict, keep: pd.Series) -> tuple[np.ndarray, list, list]:
    """``(Z, names, meta)`` for the mapped covariate columns (``mapping['z']``),
    on the event rows. A numeric column is used as it is; a text column
    becomes one indicator per level against its reference level, the level
    most systems have (``"site: Inland"`` is Inland against the reference).
    ``meta`` describes each column: ``{column, kind, reference?, levels?,
    mean?}``."""
    cols = mapping.get("z") or []
    if isinstance(cols, str):
        cols = [c for c in cols.split(",") if c.strip()]
    if not cols:
        raise FitError("Choose at least one covariate column (e.g. site or duty) for proportional intensity.")
    systems = df[mapping["i"]][keep].astype(str)
    blocks, names, meta = [], [], []
    for col in cols:
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
        if col in (mapping.get("i"), mapping.get("x")):
            raise FitError(f"'{col}' is the system or time column, so it can't be a covariate too.")
        raw = df[col][keep]
        missing = int(raw.isna().sum())
        if missing:
            raise FitError(f"Covariate '{col}' is blank on {missing} event row{'s' if missing != 1 else ''}: "
                           "fill it in for every row of each system.")
        num = pd.to_numeric(raw, errors="coerce")
        if num.notna().all():
            blocks.append(num.to_numpy(dtype=float)[:, None])
            names.append(str(col))
            meta.append({"column": str(col), "kind": "number", "mean": float(num.mean())})
            continue
        labels = raw.astype(str).str.strip()
        # The reference is the level most systems have (ties: alphabetical).
        per_level = labels.groupby(systems.values).first().value_counts()
        levels = sorted(per_level.index.tolist(), key=lambda lv: (-int(per_level[lv]), lv))
        if len(levels) < 2:
            raise FitError(f"Covariate '{col}' has one value only ({levels[0]}), so there is nothing to compare.")
        if len(levels) > _MAX_LEVELS:
            raise FitError(f"Covariate '{col}' has {len(levels)} different values; group them into "
                           f"{_MAX_LEVELS} or fewer first.")
        ref = levels[0]
        for lv in levels[1:]:
            blocks.append((labels == lv).to_numpy(dtype=float)[:, None])
            names.append(f"{col}: {lv}")
        meta.append({"column": str(col), "kind": "category", "reference": ref, "levels": levels})
    return np.hstack(blocks), names, meta


def with_end_rows(inputs: dict) -> dict:
    """The renewal fitters' inputs: ``x``, ``i``, ``c`` (``n``, ``tl``), each
    system's end of observation a ``c = 1`` row (see :func:`observed`)."""
    out = observed(inputs)[0]
    return {k: out[k] for k in ("x", "i", "c", "n", "tl") if k in out}


def observed(inputs: dict) -> tuple[dict, np.ndarray]:
    """``inputs`` with each system's observation window (``tr``) given as an
    end-of-observation (``c = 1``) row, and ``tr`` dropped: ``(inputs, src)``,
    ``src`` the input row each row came from (an added row: its system's
    first), to extend per-row arrays such as covariates or causes.

    Reliafy's ``tr`` is where a system's observation ended. SurPyval 0.23 read
    a recurrent ``tr`` that way too, but since 0.25 it is right truncation (a
    system is in the data because it failed by ``tr``), which the parametric
    fits correct for and the other methods refuse. SurPyval's upgrade note:
    give the end of observation as a ``c = 1`` row instead, and the fits are
    as before. A system with its own ``c = 1`` row keeps it (0.23 required
    the two to agree); one whose window ends at its last failure needs none.
    """
    x, i = np.asarray(inputs["x"], dtype=float), np.asarray(inputs["i"])
    c = np.asarray(inputs.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    src = np.arange(x.size)
    out = {k: v for k, v in inputs.items() if k != "tr"}
    out.update(x=x, i=i, c=c)
    if inputs.get("n") is not None:
        out["n"] = np.asarray(inputs["n"], dtype=int)
    if inputs.get("tl") is not None:
        out["tl"] = np.asarray(inputs["tl"], dtype=float)
    tr = inputs.get("tr")
    if tr is None:
        return out, src
    tr = np.asarray(tr, dtype=float)
    closed = set(i[c == 1].tolist())
    add_x, add_src = [], []
    for sys_id in dict.fromkeys(i.tolist()):
        if sys_id in closed:
            continue
        rows = np.flatnonzero(i == sys_id)
        end = float(np.nanmax(tr[rows]))
        if end > float(np.max(x[rows])):
            add_x.append(end)
            add_src.append(int(rows[0]))
    if add_x:
        add_src = np.asarray(add_src, dtype=int)
        out["x"] = np.concatenate([x, add_x])
        out["i"] = np.concatenate([i, i[add_src]])
        out["c"] = np.concatenate([c, np.ones(len(add_x), dtype=int)])
        if "n" in out:
            out["n"] = np.concatenate([out["n"], np.ones(len(add_x), dtype=int)])
        if "tl" in out:
            out["tl"] = np.concatenate([out["tl"], out["tl"][add_src]])
        src = np.concatenate([src, add_src])
    return out, src


def parse_windows(value) -> dict:
    """``{system: [[start, end], ...]}`` from a dict, or from text with one
    window a line: ``system, start, end``."""
    if value in (None, "", {}):
        return {}
    if isinstance(value, str):
        out: dict = {}
        for k, line in enumerate(value.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [p.strip() for p in line.replace("\t", ",").replace(";", ",").split(",")]
            if len(parts) != 3:
                raise FitError(f"Window line {k}: write it as system, start, end (e.g. P-01, 0, 3000).")
            try:
                start, end = float(parts[1]), float(parts[2])
            except ValueError:
                raise FitError(f"Window line {k}: start and end must be numbers.")
            out.setdefault(parts[0], []).append([start, end])
        return out
    if not isinstance(value, dict):
        raise FitError("Windows must map each system to its [start, end] observation windows.")
    out = {}
    for sys_id, spans in value.items():
        rows = []
        for span in spans or []:
            try:
                start, end = float(span[0]), float(span[1])
            except (TypeError, ValueError, IndexError):
                raise FitError(f"System {sys_id}: each window is [start, end].")
            rows.append([start, end])
        if rows:
            out[str(sys_id)] = rows
    return out


def windows_from(df: pd.DataFrame, mapping: dict, manual=None) -> dict:
    """Each system's observation windows: the window-start / window-end
    columns (``ws`` / ``we``; a row with both and no event time is a window
    with no failures in it), plus any entered by hand. Validated: start
    before end, no overlaps."""
    out: dict = {k: list(v) for k, v in parse_windows(manual).items()}
    ws, we = mapping.get("ws"), mapping.get("we")
    if bool(ws) != bool(we):
        raise FitError("Map both the window start and the window end columns, or neither.")
    if ws:
        for col in (ws, we):
            if col not in df.columns:
                raise FitError(f"Column '{col}' is not in the dataset.")
        s = pd.to_numeric(df[ws], errors="coerce")
        e = pd.to_numeric(df[we], errors="coerce")
        ids = df[mapping["i"]]
        ok = s.notna() & e.notna() & ids.notna()
        for sys_id, a, b in zip(ids[ok].astype(str), s[ok], e[ok]):
            out.setdefault(sys_id, []).append([float(a), float(b)])
    clean = {}
    for sys_id, spans in out.items():
        spans = sorted({(float(a), float(b)) for a, b in spans})
        for a, b in spans:
            if not (np.isfinite(a) and np.isfinite(b)) or b <= a or a < 0:
                raise FitError(f"System {sys_id}: a window must start at 0 or later and end after it starts "
                               f"(got {a:g} to {b:g}).")
        for (a1, b1), (a2, b2) in zip(spans, spans[1:]):
            if a2 < b1:
                raise FitError(f"System {sys_id}: windows {a1:g}–{b1:g} and {a2:g}–{b2:g} overlap.")
        clean[sys_id] = [list(w) for w in spans]
    return clean


def apply_windows(inputs: dict, windows: dict) -> tuple[dict, dict]:
    """Inputs for a gapped fit: the events only (the windows give each
    system's ends) and every system's windows. A system with failures but no
    window is watched from its entry (or 0) to its end of observation (or its
    last failure). Returns ``(inputs, summary)``."""
    x, i = np.asarray(inputs["x"], dtype=float), np.asarray(inputs["i"]).astype(str)
    c = np.asarray(inputs.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    if np.any((c != 0) & (c != 1)):
        raise FitError("With observation windows, rows are failures (c = 0) or end-of-observation rows (c = 1) "
                       "only; left- or interval-censored counts can't be used.")
    tl, tr = inputs.get("tl"), inputs.get("tr")
    full = dict(windows)
    defaulted = []
    for sys_id in dict.fromkeys(i.tolist()):
        if sys_id in full:
            continue
        rows = i == sys_id
        start = float(np.nanmin(np.asarray(tl, dtype=float)[rows])) if tl is not None else 0.0
        end = float(np.nanmax(np.asarray(tr, dtype=float)[rows])) if tr is not None else float(np.max(x[rows]))
        full[sys_id] = [[start, end]]
        defaulted.append(sys_id)
    ev = c == 0
    out = {"x": x[ev], "i": i[ev], "windows": {k: [tuple(w) for w in v] for k, v in full.items()}}
    if inputs.get("n") is not None:
        out["n"] = np.asarray(inputs["n"])[ev]
    observed = sum(b - a for spans in full.values() for a, b in spans)
    span = sum(max(b for _, b in spans) - min(a for a, _ in spans) for spans in full.values())
    summary = {
        "systems_with_gaps": int(sum(1 for spans in full.values() if len(spans) > 1)),
        "windows": int(sum(len(spans) for spans in full.values())),
        "observed_time": float(observed),
        "gap_time": float(span - observed),
        "defaulted": defaulted[:20],
        "n_defaulted": len(defaulted),
    }
    return out, summary


_AT_ZERO = re.compile(r"event at t = 0(?:\.0+)?, the edge of the (.+?) intensity's support")


def plain_error(exc: Exception) -> str:
    """SurPyval's message, with its "item" read as a system; a failure at time 0, which most growth models
    can't take, in plain words."""
    msg = str(exc)
    at_zero = _AT_ZERO.search(msg)
    if at_zero:
        return (f"A failure is at time 0, and {at_zero.group(1)} needs every failure at a time above 0. Give it the "
                "time it was found after the start (0.1, say), or fit a constant rate (HPP) or Cox-Lewis, which take it.")
    return msg.replace("item ", "system ").replace("Item ", "System ")


def _first(values) -> float | None:
    v = float(np.asarray(values, dtype=float).ravel()[0])
    return v if np.isfinite(v) else None


def _estimates(model) -> np.ndarray:
    """Every parameter's estimate in ``parameter_names`` order: a
    proportional-intensity model keeps its baseline in ``params`` and its
    covariate coefficients in ``coeffs`` (SurPyval 0.23)."""
    params = np.ravel(np.asarray(model.params, dtype=float))
    coeffs = getattr(model, "coeffs", None)
    if coeffs is not None and params.size < len(model.parameter_names):
        params = np.concatenate([params, np.ravel(np.asarray(coeffs, dtype=float))])
    return params


def _param_cb_rows(model) -> dict:
    """``{name: (estimate, lower, upper)}`` from SurPyval's ``param_cb`` on
    each parameter, for a model whose ``summary()`` SurPyval doesn't have
    (0.23's proportional-intensity model); estimates only where it has no
    interval either."""
    out = {}
    for name, value in zip(model.parameter_names, _estimates(model)):
        lo = hi = None
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                cb = np.asarray(model.param_cb(name, alpha_ci=1 - CI_LEVEL), dtype=float).ravel()
            if cb.size == 2 and np.all(np.isfinite(cb)):
                lo, hi = float(cb[0]), float(cb[1])
        except Exception:  # noqa: BLE001 - no likelihood: the estimate alone
            left_out("recurrent_models._param_cb_rows")
            pass
        out[str(name)] = (float(value), lo, hi)
    return out


def _summary_rows(model) -> dict:
    """``{name: (estimate, lower, upper)}`` from SurPyval's ``summary()``, or
    its ``param_cb`` where the model has no ``summary()``."""
    if not callable(getattr(model, "summary", None)):
        return _param_cb_rows(model)
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            table = model.summary(alpha_ci=1 - CI_LEVEL)
    except Exception:  # noqa: BLE001 - no likelihood: estimates only
        left_out("recurrent_models._summary_rows")
        return {n: (float(v), None, None) for n, v in zip(model.parameter_names, _estimates(model))}
    lo_col = next(c for c in table.columns if str(c).startswith("lower"))
    hi_col = next(c for c in table.columns if str(c).startswith("upper"))
    out = {}
    for name, row in table.iterrows():
        lo, hi = float(row[lo_col]), float(row[hi_col])
        ok = np.isfinite(lo) and np.isfinite(hi)
        out[str(name)] = (float(row["estimate"]), lo if ok else None, hi if ok else None)
    return out


def _param_rows(rows: dict, names: list) -> list:
    out = []
    for name in names:
        est, lo, hi = rows.get(name, (None, None, None))
        if est is None:
            continue
        out.append({"name": name, "value": est, **({"ci": [lo, hi]} if lo is not None else {})})
    return out


def _pct(v: float) -> str:
    return f"{round(v * 100):.0f}%"


# ---------------------------------------------------------------------------
# Cause marks
# ---------------------------------------------------------------------------

def cause_labels(df: pd.DataFrame, mapping: dict, keep: pd.Series) -> np.ndarray:
    from backend.recurrent import _mode_label

    return np.asarray([_mode_label(v) for v in df[mapping["mode"]][keep].tolist()], dtype=object)


def by_cause(inputs: dict, causes: np.ndarray, unit: str = "") -> dict | None:
    """The MCF of each cause with its 90% band (``CauseSpecificMCF``) and a
    Crow-AMSAA fit per cause (``CauseSpecificNHPP``): its growth shape with
    the 90% interval, and its failures. Failures with no cause count under
    "No cause given"; end-of-observation rows carry none. The most frequent
    causes first, at most 12 (the MCFs of the rest are left out, the fit
    still uses them)."""
    from backend.recurrent import growth_verdict

    c = np.asarray(inputs.get("c", np.zeros(np.size(inputs["x"]), dtype=int)), dtype=int)
    if np.any((c != 0) & (c != 1)):
        return {"causes": [], "reason": "Failures by cause need exact failure times: the data has left- or "
                                        "interval-censored rows."}
    inputs, src = observed(inputs)
    x, i, c = inputs["x"], inputs["i"], inputs["c"]
    n = inputs.get("n")
    e = np.asarray(causes, dtype=object)[src].copy()
    e[(c == 0) & np.asarray([v is None for v in e])] = _NO_CAUSE
    e[c == 1] = None
    kw = {k: inputs[k] for k in ("tl",) if inputs.get(k) is not None}
    if n is not None and np.any(np.asarray(n) > 1):
        reps = np.maximum(np.asarray(n, dtype=int), 1)
        x, i, c, e = np.repeat(x, reps), np.repeat(i, reps), np.repeat(c, reps), np.repeat(e, reps)
        kw = {k: np.repeat(v, reps) for k, v in kw.items()}
    labels = [v for v in e[c == 0]]
    counts = pd.Series(labels).value_counts()
    if len(counts) < 2:
        return {"causes": [], "reason": "Only one cause in the data: the MCF by cause is the MCF."}
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            mcf = CauseSpecificMCF.fit(x, i=i, c=c, e=e, **kw, unit=surpyval_unit(unit))
            para = CauseSpecificNHPP.fit(x, i=i, c=c, e=e, dist=CrowAMSAA, **kw, unit=surpyval_unit(unit))
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's reason, keep the rest of the fit
        left_out("recurrent_models.by_cause")
        return {"causes": [], "reason": f"Couldn't fit by cause: {client_message(exc)}"}
    total = int(counts.sum())
    rows = []
    for label in sorted(counts.index, key=lambda k: (-int(counts[k]), str(k)))[:_MAX_CAUSES]:
        np_model = mcf.models[label]
        nx = np.asarray(np_model.x, dtype=float)
        est = np.asarray(np_model.mcf_hat, dtype=float)
        try:
            cb = np.asarray(mcf.mcf_cb(nx, label, alpha_ci=1 - CI_LEVEL), dtype=float)
            lower, upper = np.minimum(cb[:, 0], cb[:, 1]).tolist(), np.maximum(cb[:, 0], cb[:, 1]).tolist()
        except Exception:  # noqa: BLE001 - bounds are optional
            left_out("recurrent_models.by_cause#2")
            lower = upper = None
        row = {"label": str(label), "failures": int(counts[label]), "share": int(counts[label]) / total,
               "mcf": {"x": nx.tolist(), "mcf": est.tolist(), "lower": lower, "upper": upper}}
        model = para.models.get(label)
        if model is not None:
            params = np.asarray(model.params, dtype=float)
            cis = {}
            for name in ("alpha", "beta"):
                try:
                    with ignore_warnings(), np.errstate(all="ignore"):
                        lo, hi = (float(v) for v in np.asarray(model.param_cb(name, alpha_ci=1 - CI_LEVEL)))
                    if np.isfinite(lo) and np.isfinite(hi):
                        cis[name] = [lo, hi]
                except Exception:  # noqa: BLE001 - no interval
                    left_out("recurrent_models.by_cause#3")
                    pass
            growth, basis = growth_verdict("crow_amsaa", params, cis)
            row["fit"] = {"alpha": float(params[0]), "beta": float(params[1]), "alpha_ci": cis.get("alpha"),
                          "beta_ci": cis.get("beta"), "growth": growth, "growth_basis": basis,
                          "ci_level": CI_LEVEL}
        rows.append(row)
    try:
        # The causes' likelihoods are separate, so the joint AIC is the sum
        # of each cause's (what CauseSpecificNHPP.aic() gives where it has one).
        aic = float(para.aic()) if callable(getattr(para, "aic", None)) else float(
            sum(m.aic() for m in para.models.values()))
    except Exception:  # noqa: BLE001
        left_out("recurrent_models.by_cause#4")
        aic = None
    return {"causes": rows, "n_causes": int(len(counts)), "failures": total, "aic": aic, "ci_level": CI_LEVEL,
            "model": "Crow-AMSAA per cause", "unit": canonical_unit(unit),
            "note": None if len(counts) <= _MAX_CAUSES else
            f"The {_MAX_CAUSES} most frequent of {len(counts)} causes are shown."}


# ---------------------------------------------------------------------------
# Fitting
# ---------------------------------------------------------------------------

@log_facts.logged("fit", log_facts.repairable_facts)
def fit(df: pd.DataFrame, mapping: dict, model_id: str, unit: str = "", gof_test: bool = True,
        options: dict | None = None, windows=None) -> tuple[dict, object]:
    """Fit a proportional-intensity or imperfect-repair model; returns
    ``(payload, live model)``."""
    from backend.recurrent import build_inputs

    if windows:
        raise FitError("Observation gaps (windows) work with the Crow-AMSAA, Duane, HPP and Cox-Lewis models; "
                       f"{EXTRA_MODELS[model_id]['short']} needs each system watched without a break.")
    opts = clean_options(model_id, options)
    inputs = build_inputs(df, mapping)
    keep = keep_mask(df, mapping)
    np_inputs = observed(inputs)[0]  # each system's end of record as a c = 1 row, as in by_cause
    try:
        # An unverified maximum (UserWarning) is reported in the payload.
        with ignore_warnings(RuntimeWarning, UserWarning), np.errstate(all="ignore"):
            np_model = note_fit(NonParametricCounting.fit(**np_inputs, unit=surpyval_unit(unit)))
            if family(model_id) == "regression":
                Z, names, meta = covariates(df, mapping, keep)
                live = note_fit(_fit_regression(inputs, Z, names, opts, unit=unit))
            elif model_id == "renewal":
                live, gap_fit = fit_plain_renewal(inputs, opts, unit=unit)
                note_fit(gap_fit)
            else:
                live = note_fit(_fit_renewal(model_id, inputs, opts, unit=unit))
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(plain_error(exc)) from exc
    if family(model_id) == "regression":
        payload = regression_payload(np_model, live, inputs, Z, meta, model_id, opts, unit, gof_test)
    elif model_id == "renewal":
        payload = plain_renewal_payload(np_model, live, gap_fit, inputs, opts, unit)
    else:
        payload = renewal_payload(np_model, live, inputs, model_id, opts, unit, gof_test)
    if not fit_state.passed(live):
        payload["fit_warning"] = ("The fit didn't reach a verified best fit (the likelihood may have no maximum, "
                                  "or the search stalled): treat these numbers with care, or try another model.")
    return payload, live


def _fit_regression(inputs: dict, Z: np.ndarray, names: list, opts: dict, unit: str | None = None):
    ins, src = observed(inputs)
    frame = pd.DataFrame(np.asarray(Z)[src], columns=names)
    kw = {k: ins[k] for k in ("i", "c", "n", "tl") if ins.get(k) is not None}
    kw["unit"] = surpyval_unit(unit)
    return ProportionalIntensityNHPP.fit(ins["x"], frame, baseline=BASELINES[opts["baseline"]], **kw)


def _fit_renewal(model_id: str, inputs: dict, opts: dict, unit: str | None = None):
    ins = with_end_rows(inputs)
    kw = {k: ins[k] for k in ("i", "c", "n", "tl") if ins.get(k) is not None}
    kw["unit"] = surpyval_unit(unit)
    if model_id == "grp_i":
        return GeneralizedRenewal.fit(ins["x"], kijima="i", **kw)
    if model_id == "grp_ii":
        return GeneralizedRenewal.fit(ins["x"], kijima="ii", **kw)
    if model_id == "g1":
        return GeneralizedOneRenewal.fit(ins["x"], **kw)
    if model_id == "ara":
        return ARA.fit(ins["x"], m=_memory(opts), **kw)
    return ARI.fit(ins["x"], m=_memory(opts), baseline=BASELINES[opts["baseline"]], **kw)


def _observed(np_model, data_x=None) -> dict:
    """The observed MCF step with its 90% band, at the data's own times
    (``data_x``): the end-of-record rows :func:`observed` adds keep each
    system in the risk set to its end but aren't points of their own."""
    nx = np.asarray(np_model.x, dtype=float)
    est = np.asarray(np_model.mcf_hat, dtype=float)
    try:
        cb = np.asarray(np_model.mcf_cb(nx, alpha_ci=1 - CI_LEVEL), dtype=float)
        lower, upper = np.minimum(cb[:, 0], cb[:, 1]), np.maximum(cb[:, 0], cb[:, 1])
    except Exception:  # pragma: no cover - bounds are optional
        left_out("recurrent_models._observed")
        lower = upper = None
    keep = np.isin(nx, np.asarray(data_x, dtype=float)) if data_x is not None else np.ones(nx.size, dtype=bool)
    return {"x": nx[keep].tolist(), "mcf": est[keep].tolist(),
            "lower": None if lower is None else lower[keep].tolist(),
            "upper": None if upper is None else upper[keep].tolist()}


def _diagnostics(live, n_events: int, n_systems: int, gof_test: bool, slow: bool) -> dict:
    from backend.recurrent import _gof, cramer_von_mises, system_residuals, trend_tests

    tests = trend_tests(live)
    cvm = None
    if gof_test:
        if slow and n_events > _SLOW_CVM_EVENTS:
            cvm = {"test": "Cramér-von Mises", "null": "the events follow the fitted intensity", "statistic": None,
                   "p_value": None, "n_boot": 0, "adequate": None,
                   "reason": f"Skipped: with {n_events:,} events the bootstrap p-value would take too long."}
        elif slow:
            # Each bootstrap replicate refits the model, which is slower for
            # these families: a fixed, smaller number of replicates.
            cvm = _cvm_fixed(live)
        else:
            cvm = cramer_von_mises(live, n_events)
    return {
        "trend": next((t for t in tests if t["id"] == "laplace"), None),
        "trend_tests": tests,
        "gof": _gof(live),
        "gof_test": cvm,
        "system_residuals": system_residuals(live) if n_systems > 1 else None,
    }


def _cvm_fixed(live) -> dict | None:
    base = {"test": "Cramér-von Mises", "null": "the events follow the fitted intensity"}
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            g = live.cramer_von_mises(n_boot=_SLOW_CVM_BOOT, random_state=0)
    except Exception:  # noqa: BLE001
        left_out("recurrent_models._cvm_fixed")
        return None
    p = float(g.p_value)
    return {**base, "statistic": float(g.statistic), "p_value": p, "n_boot": int(g.n_boot),
            "adequate": bool(p >= 0.05)}


def _base(np_model, inputs: dict, model_id: str, opts: dict, unit: str) -> dict:
    from backend.recurrent import end_of_observation, failure_count

    x, i = inputs["x"], inputs["i"]
    return {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,  # every interval and band, two-sided
        "family": family(model_id),
        "unit": canonical_unit(unit),
        "n_systems": int(len(set(np.asarray(i).tolist()))),
        "n_events": failure_count(inputs),
        "n_events_basis": "failures",  # end-of-record rows not counted (results saved before counted them)
        "model": {"id": model_id, "name": model_name(model_id, opts)},
        "options": opts,
        "end_of_observation": end_of_observation(inputs),
        "mcf": {"observed": _observed(np_model, x if inputs.get("tr") is not None else None)},
    }


# ---- Proportional intensity -------------------------------------------------

def _ratio_reading(name: str, meta: list, ratio: float, ci) -> tuple[str, str]:
    """``(reading, effect)``: what a coefficient means, in words."""
    col = next((m for m in meta if name == m["column"] or name.startswith(m["column"] + ": ")), None)
    if col and col["kind"] == "category":
        level = name[len(col["column"]) + 2:]
        subject = f"{col['column']} {level}"
        versus = f" as at {col['reference']}"
    else:
        subject = f"each 1 more {name}"
        versus = ""
    effect = "unclear"
    if ci:
        effect = "higher" if ci[0] > 1 else "lower" if ci[1] < 1 else "unclear"
    # Labelled numbers only: the ratio and its 90% two-sided range, no reading of them. A range with no
    # finite upper end isn't written out.
    if ci and not np.isfinite(ci[1]):
        ci = None
    if col and col["kind"] == "category":
        text = f"Rate ratio at {subject}{versus}: {ratio:.2g}×"
        if ci:
            text += f" (90% two-sided: {ci[0]:.2g}× to {ci[1]:.2g}×)"
    else:
        text = f"Rate change with {subject}: {_change(ratio, short=True)} often"
        if ci:
            text += f" (90% two-sided: {_change(ci[0], short=True)} to {_change(ci[1], short=True)})"
    text += "." if effect != "unclear" else "; the 90% range includes no change."
    return text[0].upper() + text[1:], effect


def _change(ratio: float, short: bool = False) -> str:
    """A rate ratio as a change: "about 3.3% more often", "12% less"."""
    pct = (ratio - 1.0) * 100.0
    size = f"{abs(pct):.2g}%"
    word = "more" if pct >= 0 else "less"
    return f"{size} {word}" if short else f"about {size} {word} often"


def _profiles(meta: list, names: list, Z: np.ndarray, i: np.ndarray) -> tuple[np.ndarray, list]:
    """The fleet's average system (each covariate averaged over systems, so a
    system with many failures doesn't count more) and, for the first
    categorical covariate, one profile per level with the rest at that
    average: ``(average, [(label, z), ...])``."""
    ids = np.asarray(i)
    _, first = np.unique(ids, return_index=True)
    avg = Z[first].mean(axis=0)
    cat = next((m for m in meta if m["kind"] == "category"), None)
    groups = []
    if cat:
        cols = [k for k, nm in enumerate(names) if nm.startswith(cat["column"] + ": ")]
        for level in cat["levels"]:
            z = avg.copy()
            z[cols] = 0.0
            name = f"{cat['column']}: {level}"
            if name in names:
                z[names.index(name)] = 1.0
            groups.append((f"{cat['column']} {level}", z))
    return avg, groups


def regression_payload(np_model, live, inputs: dict, Z: np.ndarray, meta: list, model_id: str, opts: dict,
                       unit: str, gof_test: bool) -> dict:
    from backend.recurrent import growth_verdict

    out = _base(np_model, inputs, model_id, opts, unit)
    names = list(live.feature_names or [])
    rows = _summary_rows(live)
    baseline = opts["baseline"]
    rate_names = list(live._rate_names)
    params = _param_rows(rows, rate_names)
    cis = {p["name"]: p["ci"] for p in params if p.get("ci")}
    native = [p["value"] for p in params]
    growth, basis = growth_verdict(baseline, native, cis)
    coefs = []
    for name in names:
        est, lo, hi = rows.get(name, (None, None, None))
        if est is None or not np.isfinite(est):
            coefs.append({"name": name, "coef": None, "reading": f"{name}: the data can't estimate this effect "
                                                               "(it is constant or duplicates another)."})
            continue
        ratio = float(np.exp(est))
        with np.errstate(over="ignore"):
            ci = [float(np.exp(lo)), float(np.exp(hi))] if lo is not None else None
        reading, effect = _ratio_reading(name, meta, ratio, ci)
        coefs.append({"name": name, "coef": est, "coef_ci": [lo, hi] if lo is not None else None,
                      "ratio": ratio, "ratio_ci": exp_interval([lo, hi]), "effect": effect, "reading": reading})
    avg, groups = _profiles(meta, names, Z, np.asarray(inputs["i"]))
    t_end = out["end_of_observation"]
    grid = np.linspace(0.0, float(np.max(inputs["x"])) if len(inputs["x"]) else 1.0, _GRID)
    with np.errstate(all="ignore"):
        fitted = np.asarray(live.cif(grid, avg), dtype=float)
        curves = [{"label": label, "x": grid.tolist(), "mcf": np.asarray(live.cif(grid, z), dtype=float).tolist()}
                  for label, z in groups]
    rocof = mtbf = rocof_ci = mtbf_ci = None
    if t_end and t_end > 0:
        t = np.array([float(t_end)])
        with ignore_warnings(), np.errstate(all="ignore"):
            rocof = _first(live.iif(t, avg))
            try:
                cb = np.asarray(live.iif_cb(t, avg, alpha_ci=1 - CI_LEVEL), dtype=float).ravel()
                rocof_ci = [float(cb[0]), float(cb[1])]
                mtbf_ci = [1.0 / rocof_ci[1], 1.0 / rocof_ci[0]] if rocof_ci[0] > 0 else None
            except Exception:  # noqa: BLE001 - no likelihood
                left_out("recurrent_models.regression_payload")
                pass
        mtbf = 1.0 / rocof if rocof and rocof > 0 else None
    # Each level's MTBF now (the first categorical covariate, the others at the
    # fleet's average): the average-covariate system above is no real system.
    by_group = []
    if t_end and t_end > 0:
        t = np.array([float(t_end)])
        for label, z in groups:
            with ignore_warnings(), np.errstate(all="ignore"):
                r = _first(live.iif(t, z))
                try:
                    cb = np.asarray(live.iif_cb(t, z, alpha_ci=1 - CI_LEVEL), dtype=float).ravel()
                    up = _first(live.iif_cb(t, z, alpha_ci=1 - CI_LEVEL, bound="upper"))
                except Exception:  # noqa: BLE001
                    left_out("recurrent_models.regression_payload#2")
                    cb, up = None, None
            by_group.append({"label": label, "rocof": r, "mtbf": 1.0 / r if r and r > 0 else None,
                             "mtbf_ci": [1.0 / cb[1], 1.0 / cb[0]] if cb is not None and cb[0] > 0 else None,
                             "mtbf_lower": 1.0 / up if up and up > 0 else None})
    shape_name = "alpha" if baseline == "duane" else "beta"
    out.update({
        "params": params,
        "beta": dict((p["name"], p["value"]) for p in params).get(shape_name) if baseline != "cox_lewis" else None,
        "beta_ci": cis.get(shape_name) if baseline != "cox_lewis" else None,
        "growth": growth,
        "growth_basis": basis,
        "rocof": rocof, "mtbf": mtbf, "rocof_ci": rocof_ci, "mtbf_ci": mtbf_ci,
        "demonstrated_mtbf": None,
        "bounds_method": "wald" if rocof_ci else None,
        "rates_at": "a system at the fleet's average covariates",
        "rates_by_group": by_group,
        "baseline": {"id": baseline, "name": BASELINE_NAMES[baseline]},
        "covariates": meta,
        "coefficients": coefs,
        "average_profile": dict(zip(names, avg.tolist())),
        "mcf": {**out["mcf"], "fitted": {"x": grid.tolist(), "mcf": fitted.tolist(), "label": "Average system"},
                "groups": curves},
        **_diagnostics(live, out["n_events"], out["n_systems"], gof_test, slow=True),
    })
    return _json_safe(out)


# ---- Imperfect repair --------------------------------------------------------

_RESTORATION = {
    "grp_i": ("q", "Share of age kept q", "kijima"),
    "grp_ii": ("q", "Share of age kept q", "kijima"),
    "ara": ("rho", "Repair efficiency ρ", "rho"),
    "ari": ("rho", "Repair efficiency ρ", "rho"),
    "g1": ("q", "Gap factor q", "g1"),
}


def _signed_pct(v: float) -> str:
    """A share with its sign and enough digits to tell it from 0%: "−14%", "−0.5%"."""
    p = abs(v * 100)
    t = f"{round(p):.0f}" if p >= 10 else f"{float(f'{p:.2g}'):g}"
    return f"{'−' if v < 0 and float(t) != 0 else ''}{t}%"


def clipped_pct(v: float) -> str:
    """A restored share kept inside 0%–100%, labelled when clipped:
    "0% (clipped; unclipped −14%)". The Python export prints the unclipped value."""
    kept = min(max(v, 0.0), 1.0)
    if kept == v:
        return _pct(v)
    return f"{_pct(kept)} (clipped; unclipped {_signed_pct(v)})"


def restored_range_words(eci, model_id: str) -> str:
    """A restored share's 90% two-sided range in words, kept inside 0% (as bad
    as old) to 100% (as good as new): the fitted interval on q or ρ isn't
    bounded, so it can pass either end. A clipped end is labelled with its
    unclipped value, and an end it reaches is named ("90% two-sided range 0%
    (clipped; unclipped −14%) to 70%, reaching as bad as old")."""
    top = "the most a repair can remove" if model_id == "ari" else "as good as new"
    old, new = eci[0] <= 0.0, eci[1] >= 1.0
    reach = (f", from as bad as old to {top}" if old and new else ", reaching as bad as old" if old
             else f", reaching {top}" if new else "")
    return f"90% two-sided range {clipped_pct(eci[0])} to {clipped_pct(eci[1])}{reach}"


def restoration(model_id: str, opts: dict, value: float, ci, method: str = "wald") -> dict:
    """The repair-effectiveness parameter in words: how much of a system's
    age (or failure rate) each repair restores, with its 90% interval. One
    convention everywhere: "restores X% of the age gained" is 1 − q for the
    Kijima models (q = 0 as good as new, q = 1 as bad as old, as an RBD
    block's repair quality takes it) and ρ for ARA and ARI. ``method`` says
    how the interval was worked out (``lr``: profile likelihood)."""
    param, label, kind = _RESTORATION[model_id]
    out = {"parameter": param, "label": label, "value": value, "ci": ci, "ci_method": method}
    if kind == "g1":
        ratio = 1.0 + value
        rci = [1.0 + ci[0], 1.0 + ci[1]] if ci else None
        trend = "shrinks" if ratio < 1 else "grows" if ratio > 1 else "stays the same"
        text = f"Each time between failures is about {ratio:.2f}× the one before"
        short = f"{text}: the gap {trend} with every repair."
        if rci:
            text += f" (90% range {rci[0]:.2f}× to {rci[1]:.2f}×)"
        text += f": the gap {trend} with every repair"
        text += "."
        out.update({"effectiveness": None, "ratio": ratio, "ratio_ci": rci, "sentence": text, "short": short,
                    "scale": "Below 1, failures come closer together; above 1, further apart."})
        return out
    if kind == "kijima":
        eff = 1.0 - value
        eci = [1.0 - ci[1], 1.0 - ci[0]] if ci else None
        what = "the age gained since the last repair" if model_id == "grp_i" else "the system's age"
    elif model_id == "ara":
        eff = value
        eci = list(ci) if ci else None
        what = ("the age gained since the last repair" if opts.get("m") == 1
                else "the system's age" if opts.get("m") == "all"
                else f"the age gained over the last {opts.get('m')} repairs")
    else:  # ARI
        eff = value
        eci = list(ci) if ci else None
        what = ("the rise in failure rate since the last repair" if opts.get("m") == 1
                else "the failure rate built up so far" if opts.get("m") == "all"
                else f"the rise in failure rate over the last {opts.get('m')} repairs")
    # Worse than a minimal repair only when the interval says so: an estimate a
    # little below 0% with 0% inside its interval reads as a minimal repair,
    # so the words never contradict the verdict that follows the interval.
    if eff < -0.005 and (eci is None or eci[1] < 0):
        text = (f"Each repair leaves the system older than before it failed: {_pct(-eff)} more than {what} "
                "is added (worse than a minimal repair)")
    else:
        verb = "removes" if model_id == "ari" else "restores"
        text = f"Each repair {verb} about {_pct(max(eff, 0.0))} of {what}"
    short = text + "."
    if eci:
        text += f" ({restored_range_words(eci, model_id)})"
    if kind == "kijima":
        text += f"; q = {value:.3g} is the share of the age a repair leaves (1 − the share restored), as an RBD block's repair quality takes it"
    text += "."
    scale = ("0% is a minimal repair (as bad as old)." if model_id == "ari"
             else "100% is as good as new, 0% as bad as old.")
    out.update({"effectiveness": eff, "effectiveness_ci": eci, "what": what, "sentence": text, "short": short,
                "scale": scale})
    return out


def restoration_interval(model, name: str, fallback):
    """``(ci, method)``: the restoration parameter's 90% profile-likelihood
    interval (SurPyval's ``param_cb(method="lr")``), which agrees with the
    likelihood-ratio repair test and covers better than the Wald one at the
    usual sample sizes; the Wald ``fallback`` when it can't be had."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            cb = np.asarray(model.param_cb(name, alpha_ci=1 - CI_LEVEL, method="lr"), dtype=float).ravel()
        if cb.size == 2 and np.all(np.isfinite(cb)) and cb[0] <= cb[1]:
            return [float(cb[0]), float(cb[1])], "lr"
    except Exception:  # noqa: BLE001 - no likelihood, or a family without it
        left_out("recurrent_models.restoration_interval")
        pass
    return fallback, "wald"


def repair_verdict(model, model_id: str, rest: dict | None = None) -> dict | None:
    """The likelihood-ratio repair tests (SurPyval's ``repair_test``): each
    end's statistic and p-value at the 90% level, beside the restored share
    and its 90% interval. Labelled numbers only, no verdict or sentence."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            rt = model.repair_test(alpha_ci=1 - CI_LEVEL)
    except Exception:  # noqa: BLE001 - no likelihood
        left_out("recurrent_models.repair_verdict")
        rt = None

    def part(fit):
        if fit is None:
            return None
        return {"hypothesis": fit.hypothesis, "value": float(fit.value), "p_value": float(fit.p_value),
                "statistic": float(fit.statistic), "rejected": bool(fit.p_value < 1 - CI_LEVEL)}

    eff = (rest or {}).get("effectiveness")
    if rt is None and (model_id == "g1" or eff is None):
        return None
    out = {"level": round(1 - CI_LEVEL, 6),
           "perfect": part(rt.perfect) if rt is not None else None,
           "minimal": part(rt.minimal) if rt is not None else None}
    if model_id != "g1" and eff is not None:
        out.update({"effectiveness": eff, "effectiveness_ci": (rest or {}).get("effectiveness_ci")})
    return out


def _gap_scale(model, inputs: dict) -> float:
    x, i = np.asarray(inputs["x"], dtype=float), np.asarray(inputs["i"])
    gaps = []
    for sys_id in np.unique(i):
        t = np.sort(x[i == sys_id])
        gaps.extend(np.diff(np.r_[0.0, t]).tolist())
    gaps = [g for g in gaps if g > 0]
    return float(np.median(gaps)) if gaps else max(float(np.max(x)) / 10.0, 1.0)


#: Rounds and points of the local grids ``_sf_time`` refines a crossing on: each round narrows
#: the bracket 40 times, so three take a chart-grid step to about 1/64,000 of itself.
_SF_ROUNDS, _SF_POINTS = 3, 41


def _sf_time(model, k: int, grid: np.ndarray, curve: np.ndarray, target: float) -> float | None:
    """When unit ``k``'s next-failure survival falls to ``target``, solved on the model, not read
    off the chart grid (ANA-RCE-20: a median read by linear interpolation on the 0..h grid was
    2-3% high, 7.44 h for 7.275 h). The grid brackets the crossing; local grids narrow it until
    a straight line between its ends is exact to the shown figures. None where the curve never
    falls that far on the grid."""
    curve = np.asarray(curve, dtype=float)
    if not curve.size or curve[-1] > target:
        return None
    j = int(np.argmax(curve <= target))
    if j == 0:
        return float(grid[0])
    lo, hi, s_lo, s_hi = float(grid[j - 1]), float(grid[j]), float(curve[j - 1]), float(curve[j])
    try:
        for _ in range(_SF_ROUNDS):
            xs = np.linspace(lo, hi, _SF_POINTS)
            with ignore_warnings(), np.errstate(all="ignore"):
                ys = np.atleast_2d(np.asarray(model.next_failure_sf(xs), dtype=float))[k]
            if not np.all(np.isfinite(ys)):
                break
            m = int(np.argmax(ys <= target))
            if m == 0 or ys[m] > target:
                break
            lo, hi, s_lo, s_hi = float(xs[m - 1]), float(xs[m]), float(ys[m - 1]), float(ys[m])
    except Exception:  # noqa: BLE001 - keep the grid's bracket
        left_out("recurrent_models._sf_time")
    if s_lo == s_hi:
        return lo
    return lo + (s_lo - target) / (s_lo - s_hi) * (hi - lo)


def next_failures(model, inputs: dict) -> dict | None:
    """Each system's next failure from where its history leaves it
    (``unit_states``, ``next_failure_sf``): its failures and age now, the
    median time to its next failure and the time by which there's a 10%
    chance of it, soonest first; and the survival curves of the soonest."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            states = model.unit_states()
            h = _gap_scale(model, inputs)
            for _ in range(14):
                grid = np.linspace(0.0, h, _GRID)
                sf = np.atleast_2d(np.asarray(model.next_failure_sf(grid), dtype=float))
                if np.nanmax(sf[:, -1]) < 0.02:
                    break
                h *= 2.0
    except Exception:  # noqa: BLE001 - restored without data, or no prediction for this family
        left_out("recurrent_models.next_failures")
        return None
    sf = np.nan_to_num(sf, nan=0.0)
    units = []
    for k, (label, row) in enumerate(states.iterrows()):
        curve = sf[k]

        def at(p, k=k, curve=curve):
            return _sf_time(model, k, grid, curve, 1.0 - p)

        unit = {"system": str(label), "age": float(row["time"]), "failures": int(row["failures"]),
                "since_failure": float(row["since_failure"]), "median": at(0.5), "b10": at(0.1),
                "mean": float(np.trapezoid(curve, grid)) if curve[-1] < 0.02 else None}
        if "virtual_age" in row:
            unit["virtual_age"] = float(row["virtual_age"])
        if "reduction" in row:
            unit["intensity_reduction"] = float(row["reduction"])
        units.append((unit, curve))
    units.sort(key=lambda uc: (uc[0]["median"] is None, uc[0]["median"] or 0.0))
    return {
        "x": grid.tolist(),
        "units": [u for u, _ in units[:_UNIT_ROWS]],
        "curves": [{"system": u["system"], "sf": c.tolist()} for u, c in units[:_UNIT_CURVES]],
        "n_systems": len(units),
        "note": ("From each system's state at the end of its history: its age now, its failures and how long "
                 "since the last one."),
    }


def renewal_payload(np_model, live, inputs: dict, model_id: str, opts: dict, unit: str, gof_test: bool) -> dict:
    out = _base(np_model, inputs, model_id, opts, unit)
    rows = _summary_rows(live)
    names = list(live.parameter_names)
    params = _param_rows(rows, names)
    rest_name = _RESTORATION[model_id][0]
    est, lo, hi = rows.get(rest_name, (None, None, None))
    rest = None
    if est is not None:
        ci, how = restoration_interval(live, rest_name, [lo, hi] if lo is not None else None)
        rest = restoration(model_id, opts, float(est), ci, method=how)
        # The parameter table shows the same interval as the words.
        params = [{**p, "ci": ci, "ci_method": how} if p["name"] == rest_name and ci else p for p in params]
    grid = np.linspace(0.0, float(out["end_of_observation"]) or 1.0, _GRID)
    with ignore_warnings(), np.errstate(all="ignore"):
        fitted = np.asarray(live.mcf(grid, items=1000, random_state=0), dtype=float)
    shape = next((p for p in params if p["name"] == "beta"), None)
    out.update({
        "params": params,
        "beta": shape["value"] if shape and model_id != "ari" else None,
        "beta_ci": shape.get("ci") if shape and model_id != "ari" else None,
        "growth": None, "growth_basis": None,
        "rocof": None, "mtbf": None, "rocof_ci": None, "mtbf_ci": None, "demonstrated_mtbf": None,
        "bounds_method": None,
        "lifetime": "Weibull" if model_id != "ari" else None,
        "baseline": {"id": opts["baseline"], "name": BASELINE_NAMES[opts["baseline"]]} if model_id == "ari" else None,
        "restoration": rest,
        "repair_test": repair_verdict(live, model_id, rest),
        "next_failure": next_failures(live, inputs),
        "mcf": {**out["mcf"], "fitted": {"x": grid.tolist(), "mcf": fitted.tolist(), "simulated": True}},
        **_diagnostics(live, out["n_events"], out["n_systems"], gof_test, slow=True),
    })
    mismatch = mcf_mismatch(out["mcf"].get("observed"), grid, fitted, unit)
    if mismatch:
        out.setdefault("warnings", []).append({"id": "mcf_mismatch", "text": mismatch})
    return _json_safe(out)


_MCF_MISMATCH = 1.5  # fitted against observed failures per system, either way


def mcf_mismatch(observed: dict | None, grid, fitted, unit: str = "") -> str | None:
    """A plain warning when the fitted mean cumulative failures miss the
    observed ones by more than half again (either way) at the last observed
    time, outside the observed curve's 90% band: the model doesn't follow
    the data, whatever the goodness-of-fit test says. None otherwise."""
    if not observed or not observed.get("x"):
        return None
    x = np.asarray(observed["x"], dtype=float)
    mcf = np.asarray(observed["mcf"], dtype=float)
    if x.size == 0 or not np.isfinite(mcf[-1]) or mcf[-1] <= 0:
        return None
    t, obs = float(x[-1]), float(mcf[-1])
    fit = float(np.interp(t, np.asarray(grid, dtype=float), np.asarray(fitted, dtype=float)))
    if not np.isfinite(fit) or fit <= 0:
        return None
    lower, upper = observed.get("lower"), observed.get("upper")
    inside = (lower is not None and upper is not None and lower[-1] is not None and upper[-1] is not None
              and float(lower[-1]) <= fit <= float(upper[-1]))
    ratio = fit / obs
    if inside or 1 / _MCF_MISMATCH <= ratio <= _MCF_MISMATCH:
        return None
    u = f" {str(unit).strip().lower()}" if str(unit or "").strip() else ""
    return (f"The fitted curve doesn't follow the data: by {t:,.4g}{u} it expects about {fit:,.3g} failures per "
            f"system, where the data have {obs:,.3g}. Don't use this model's numbers; compare the models' AIC "
            "on Diagnostics and pick one that follows the data.")


# ---- The renewal process (as good as new) ----------------------------------------

def renewal_gaps(inputs: dict) -> tuple[np.ndarray, np.ndarray, object]:
    """``(gaps, c, data)``: each system's times between failures, from new
    to its first failure and from each failure to the next, and the time
    from its last failure to the end of its record as a censored gap
    (``c = 1``); ``data`` the same rows as SurPyval event-history data, so the
    model can say where each system is now. Refused with a reason where a
    renewal process can't be fitted as given: delayed entry, a row counting
    several failures, or two failures of one system at the same time."""
    if inputs.get("tl") is not None and np.any(np.asarray(inputs["tl"], dtype=float) > 0):
        raise FitError("The renewal model needs each system watched from new (time 0): this data has an "
                       "entry time (delayed entry). Fit an imperfect-repair or minimal-repair model instead.")
    ins = with_end_rows(inputs)
    if ins.get("n") is not None and np.any(np.asarray(ins["n"]) > 1):
        raise FitError("The renewal model takes one failure a row: repeat the row for failures at the same time.")
    x, i, c = np.asarray(ins["x"], dtype=float), np.asarray(ins["i"]).astype(str), np.asarray(ins["c"], dtype=int)
    order = np.lexsort((c, x, i))
    x, i, c = x[order], i[order], c[order]
    # One unit's rows together (sorted by unit, then time): each row's gap is its time less the row
    # before it in the same unit, a unit's first row from new (0).
    data = surpyval.SurpyvalData(x, c, np.ones(x.size, dtype=int), i=i)
    first = np.r_[True, i[1:] != i[:-1]]
    gaps = np.where(first, x, x - np.r_[0.0, x[:-1]])
    gc = c.copy()
    bad = (gaps <= 0) & (gc == 0)
    if bad.any():
        k = int(np.flatnonzero(bad)[0])
        raise FitError(f"{i[k]} has two failures at {x[k]:g}: the renewal model needs a time between "
                       "failures above 0. Remove the repeated row if it's a duplicate.")
    keep = ~((gaps <= 0) & (gc == 1))  # a record that ends at its last failure adds no censored gap
    return gaps[keep], gc[keep], data


def fit_plain_renewal(inputs: dict, opts: dict, unit: str | None = None) -> tuple[object, object]:
    """``(live, gap_fit)``: the renewal process (every repair as good as new)
    fitted by maximum likelihood. Its likelihood is the chosen distribution's
    for the times between failures, the time since the last failure
    censored: SurPyval's generalised renewal with the restoration q held at
    0 (as good as new), whose own start is this fit. ``live`` is that
    process (SurPyval's ``RenewalModel``, q = 0) with the gap fit's
    parameters and covariance and each system's history, so its expected
    failures, each system's next failure and the forecasts come from
    SurPyval's simulation as for the other renewal models."""
    dist = RENEWAL_DISTS[opts.get("dist", "weibull")]
    gaps, gc, data = renewal_gaps(inputs)
    if not np.any(gc == 0):
        raise FitError("No failures to fit: the renewal model needs at least one time between failures.")
    gap_fit = dist.fit(gaps, gc, unit=surpyval_unit(unit))
    params = np.asarray(gap_fit.params, dtype=float)
    if not np.all(np.isfinite(params)):
        raise FitError("The time between failures couldn't be fitted with this distribution: try another.")
    base = GeneralizedRenewal.from_params(params.tolist(), 0.0, kijima="i", dist=dist)
    d = base.to_dict()
    cov = np.full((params.size + 1, params.size + 1), np.nan)
    try:
        cov[1:, 1:] = np.asarray(gap_fit.covariance(), dtype=float)
    except Exception:  # noqa: BLE001 - no covariance: no bounds
        left_out("recurrent_models.fit_plain_renewal")
        pass
    d.update(covariance=cov.tolist(), how="MLE")
    live = type(base).from_dict(d)
    live.data = data
    try:
        live.unit = gap_fit.unit
    except Exception:  # noqa: BLE001
        left_out("recurrent_models.fit_plain_renewal#2")
        pass
    return live, gap_fit


def _gap_params(gap_fit) -> list:
    """The distribution's parameters with their 90% two-sided Wald intervals."""
    out = []
    for name, value in zip(gap_fit.parameter_names, np.asarray(gap_fit.params, dtype=float)):
        row = {"name": str(name), "value": float(value)}
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                lo, hi = (float(v) for v in np.asarray(gap_fit.param_cb(name, alpha_ci=1 - CI_LEVEL), dtype=float))
            if np.isfinite(lo) and np.isfinite(hi) and lo <= hi:
                row["ci"] = [lo, hi]
        except Exception:  # noqa: BLE001
            left_out("recurrent_models._gap_params")
            pass
        out.append(row)
    return out


def _gap_gof(gap_fit) -> list:
    out = []
    for attr, label in (("aic", "AIC"), ("bic", "BIC"), ("neg_ll", "Neg. log-likelihood")):
        try:
            v = float(getattr(gap_fit, attr)())
        except Exception:  # noqa: BLE001
            left_out("recurrent_models._gap_gof")
            continue
        if np.isfinite(v):
            out.append({"id": attr, "label": label, "value": v})
    return out


def _renewal_sentence(mean: float, lower, u: str) -> str:
    bound = f"; at least {lower:,.4g}{u}, 90% one-sided" if lower is not None and np.isfinite(lower) else ""
    return (f"Every repair leaves the system as good as new, so failures come on average once every {mean:,.4g}{u} "
            f"in the long run (the mean time between failures{bound}).")


def plain_renewal_payload(np_model, live, gap_fit, inputs: dict, opts: dict, unit: str) -> dict:
    """The renewal model's result: the distribution of the time between
    failures with its parameters' 90% intervals, the mean time between
    failures with its 90% one-sided lower bound (the long-run MTBF: in a
    renewal process failures come on average once per mean gap), the
    simulated expected failures per system, each system's next failure, the
    trend tests and the fit statistics."""
    out = _base(np_model, inputs, "renewal", opts, unit)
    dist = opts.get("dist", "weibull")
    grid = np.linspace(0.0, float(out["end_of_observation"]) or 1.0, _GRID)
    with ignore_warnings(), np.errstate(all="ignore"):
        fitted = np.asarray(live.mcf(grid, items=1000, random_state=0), dtype=float)
        mean = float(gap_fit.mean())
        try:
            mean_lower = float(np.ravel(gap_fit.mean_cb(alpha_ci=1 - CI_LEVEL, bound="lower"))[0])
        except Exception:  # noqa: BLE001
            left_out("recurrent_models.plain_renewal_payload")
            mean_lower = None
    params = _gap_params(gap_fit)
    shape = next((p for p in params if p["name"] == "beta"), None) if dist == "weibull" else None
    from backend.recurrent import trend_tests

    tests = trend_tests(live)
    u = f" {str(unit).strip().lower()}" if str(unit or "").strip() else ""
    out.update({
        "params": params,
        "beta": shape["value"] if shape else None,
        "beta_ci": shape.get("ci") if shape else None,
        "growth": None, "growth_basis": None,
        "rocof": None, "mtbf": None, "rocof_ci": None, "mtbf_ci": None, "demonstrated_mtbf": None,
        "bounds_method": None,
        "lifetime": RENEWAL_DIST_NAMES[dist][:1].upper() + RENEWAL_DIST_NAMES[dist][1:],
        "restoration": None,
        "repair_test": None,
        "renewal": {
            "dist": dist,
            "mean_gap": mean if np.isfinite(mean) else None,
            "mean_gap_lower": mean_lower if mean_lower is not None and np.isfinite(mean_lower) else None,
            "level": CI_LEVEL,
            "sentence": _renewal_sentence(mean, mean_lower, u),
            "method": (f"Maximum likelihood: a {RENEWAL_DIST_NAMES[dist]} distribution fitted to the times between "
                       "failures, each system's time since its last failure censored."),
        },
        "next_failure": next_failures(live, inputs),
        "mcf": {**out["mcf"], "fitted": {"x": grid.tolist(), "mcf": fitted.tolist(), "simulated": True}},
        "trend": next((t for t in tests if t["id"] == "laplace"), None),
        "trend_tests": tests,
        "gof": _gap_gof(gap_fit),
        "gof_test": {"test": "Cramér-von Mises", "null": "the events follow the fitted intensity", "statistic": None,
                     "p_value": None, "n_boot": 0, "adequate": None,
                     "reason": "Not available for the renewal model yet: compare it with the other models by AIC."},
        "system_residuals": None,
    })
    mismatch = mcf_mismatch(out["mcf"].get("observed"), grid, fitted, unit)
    if mismatch:
        out.setdefault("warnings", []).append({"id": "mcf_mismatch", "text": mismatch})
    return _json_safe(out)


# ---- A renewal model's next failure at a given age (MCP) ----------------------

def renewal_next_failure(model, age, within=None, quantiles=None) -> dict:
    """The next failure of a system that has run ``age`` since new without a
    failure, under a fitted imperfect-repair model (``next_failure_sf``)."""
    age = float(age)
    if not np.isfinite(age) or age < 0:
        raise FitError("The age must be zero or a positive time.")
    within = [float(w) for w in (within or [])]
    if any(not np.isfinite(w) or w <= 0 for w in within):
        raise FitError("Each 'within' time must be a positive time ahead.")
    quantiles = [0.1, 0.5, 0.9] if quantiles is None else [float(q) for q in quantiles]
    if any(not 0 < q < 1 for q in quantiles):
        raise FitError("Quantiles must be between 0 and 1 (e.g. 0.5 for the median).")
    with ignore_warnings(), np.errstate(all="ignore"):
        h = max(age, 1.0)
        try:
            for _ in range(40):
                grid = np.linspace(0.0, h, 2000)
                sf = np.asarray(model.next_failure_sf(grid, age=[age]), dtype=float).reshape(-1)
                if sf[-1] < 1e-4:
                    break
                h *= 2.0
            hf0 = _first(model.next_failure_hf(0.0, age=[age]))
            at = (np.asarray(model.next_failure_sf(np.asarray(within), age=[age]), dtype=float).reshape(-1)
                  if within else [])
        except Exception as exc:  # noqa: BLE001
            raise FitError(f"Can't predict the next failure from this model: {exc}") from exc
    rev_s, rev_x = sf[::-1], grid[::-1]
    return _json_safe({
        "age": age,
        "rocof": hf0,
        "instantaneous_mtbf": (1.0 / hf0) if hf0 else None,
        "mean_time_to_next_failure": float(np.trapezoid(sf, grid)),
        "mean_finite": True,
        "quantiles": [{"q": q, "time_ahead": float(np.interp(1 - q, rev_s, rev_x)),
                       "age_at": float(np.interp(1 - q, rev_s, rev_x)) + age} for q in quantiles],
        "within": [{"time_ahead": w, "prob_failure": float(1.0 - s)} for w, s in zip(within, at)],
        "assumption": ("As good as new: every repair renews the system, so its next failure depends only on the "
                       "time since its last repair (the age given here)."
                       if float(getattr(model, "restoration", 1.0)) == 0.0 and getattr(model, "kijima_type", None)
                       else "Imperfect repair: the system has run this long since new without a failure; its next "
                       "failure follows the fitted model from that state."),
    })
