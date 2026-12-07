"""Recurrent-event (repairable-system) analysis.

Where the rest of Reliafy models *time to a single failure*, this models a
*sequence* of failures/repairs per system — the repairable-systems question:
is the system getting better or worse, and how often will it fail?

Wraps :mod:`surpyval.recurrent`. From long-format event data (one row per
event: which system, at what time) plus each system's observation window, we
fit a nonparametric **MCF** (mean cumulative function, with confidence bounds),
a parametric model (the **Crow-AMSAA** power-law NHPP by default — the
reliability-growth model — or Duane, HPP or the Cox-Lewis log-linear NHPP),
two **trend tests** (Laplace and MIL-HDBK-189C) and a **goodness-of-fit** test
(Cramér-von Mises) — and derive the ROCOF / MTBF at the end of observation with
confidence bounds, the demonstrated MTBF, and a growth verdict from the growth
parameter's 90% interval (#81).

Like the other fits, live surpyval objects can't be pickled, so they're kept in
a bounded in-memory store and re-fitted on demand from the dataset + spec.
"""

from __future__ import annotations

import re
import uuid
from collections import OrderedDict

import numpy as np
import pandas as pd

from backend.fitting import FitError, _json_safe, surpyval_unit
from backend.services.method_labels import hides_solver_names, note_fit
from backend.units import canonical_unit
from surpyval.recurrent import (
    CoxLewis, CrowAMSAA, Duane, GoelOkumoto, HPP, InflectionS, MusaOkumoto, NonParametricCounting, YamadaDelayedS,
)
from backend.errors import client_message
from backend.warn_capture import ignore_warnings

# Parametric recurrence models offered: the power-law (Crow-AMSAA, Duane) and
# constant (HPP) intensities, the Cox-Lewis log-linear intensity
# exp(alpha + beta·t) as an alternative trend shape, and the software
# reliability growth models (Goel-Okumoto, Yamada delayed S-shaped,
# inflection S-shaped, Musa-Okumoto): Poisson processes whose failures
# level off as faults are found and fixed.
MODELS = {
    "crow_amsaa": {"name": "Crow-AMSAA (NHPP)", "fitter": CrowAMSAA},
    "duane": {"name": "Duane", "fitter": Duane},
    "hpp": {"name": "Homogeneous Poisson (HPP)", "fitter": HPP},
    "cox_lewis": {"name": "Cox-Lewis (log-linear NHPP)", "fitter": CoxLewis},
    "goel_okumoto": {"name": "Goel-Okumoto (NHPP)", "fitter": GoelOkumoto},
    "yamada_delayed_s": {"name": "Yamada delayed S-shaped (NHPP)", "fitter": YamadaDelayedS},
    "inflection_s": {"name": "Inflection S-shaped (NHPP)", "fitter": InflectionS},
    "musa_okumoto": {"name": "Musa-Okumoto (NHPP)", "fitter": MusaOkumoto},
}
MODEL_CHOICES = list(MODELS.keys())
# The models the (alpha = scale, beta = shape) parameter form builds: the power laws.
FROM_PARAMS_MODELS = ("crow_amsaa", "duane")

# Each model's growth parameter and its no-trend value. The growth verdict is
# "deteriorating" when the parameter's 90% interval lies wholly above that
# value, "improving" when wholly below, else "stable" (#81). Duane's shape is
# SurPyval's ``alpha``; Cox-Lewis's ``beta`` is a log-linear slope (0 = flat).
_GROWTH_PARAM = {
    "crow_amsaa": {"param": "beta", "symbol": "β", "what": "growth shape", "no_trend": 1.0},
    "duane": {"param": "alpha", "symbol": "β", "what": "growth shape", "no_trend": 1.0},
    "cox_lewis": {"param": "beta", "symbol": "β", "what": "log-linear slope", "no_trend": 0.0},
}
# The software reliability growth models, and those of them with a finite
# expected number of faults (``a``, where the expected failures level off):
# Musa-Okumoto's failures go on without limit, only ever slower.
SOFTWARE_GROWTH = ("goel_okumoto", "yamada_delayed_s", "inflection_s", "musa_okumoto")
FINITE_FAULTS = ("goel_okumoto", "yamada_delayed_s", "inflection_s")
#: The share of all faults the "testing to find most of them" answer is for.
FAULT_SHARE = 0.95
CI_LEVEL = 0.90            # parameter, ROCOF, MTBF and MCF intervals, two-sided (backend.levels)
DEMONSTRATED_LEVEL = 0.90  # the one-sided demonstrated-MTBF bound (MIL-HDBK-189C's usual level)
_CVM_BUDGET = 400_000      # events x bootstrap replicates for the Cramér-von Mises p-value (about 4 s)
_CVM_MAX_BOOT, _CVM_MIN_BOOT = 200, 40
_RESIDUAL_ROWS = 50        # systems kept in the per-system residual table, most excess failures first

_STORE: "OrderedDict[str, object]" = OrderedDict()
_STORE_MAX = 64


def store_live(model) -> str:
    cache_id = uuid.uuid4().hex
    _STORE[cache_id] = model
    while len(_STORE) > _STORE_MAX:
        _STORE.popitem(last=False)
    return cache_id


def get_live(cache_id: str):
    return _STORE.get(cache_id)


def _is_renewal(model) -> bool:
    """An imperfect-repair (renewal / virtual-age) model (#65)."""
    return type(model).__name__ == "RenewalModel"


def _is_regression(model) -> bool:
    """A proportional-intensity model: its intensity needs covariates (#65)."""
    return getattr(model, "coeffs", None) is not None and hasattr(model, "feature_names")


def live_family(model) -> str:
    return "renewal" if _is_renewal(model) else "regression" if _is_regression(model) else "nhpp"


MINIMAL_REPAIR_ONLY = ("{what} needs a minimal-repair model (Crow-AMSAA, Duane, HPP or Cox-Lewis): {why}")
_FAMILY_WHY = {
    "renewal": "this imperfect-repair model has no closed-form failure intensity.",
    "regression": "this model's failure rate depends on each system's covariates.",
}


def serialize_live(cache_id: str) -> dict | None:
    """Serialise a stored live recurrent model so it can be persisted and
    rehydrated without re-fitting. ``None`` if there's nothing to serialise,
    or for an imperfect-repair model: its predictions start from each
    system's history, which a restored model doesn't carry, so it is re-fitted
    (quickly) instead."""
    m = _STORE.get(cache_id)
    if m is None or not hasattr(m, "to_dict") or _is_renewal(m):
        return None
    try:
        return {"model": m.to_dict()}
    except Exception:  # noqa: BLE001 - never block a save on serialisation
        return None


def restore_live(serialized: dict) -> str:
    """Rehydrate a serialised recurrent model into the store; returns a cache id."""
    import surpyval

    return store_live(surpyval.from_dict(serialized["model"]))


def build_inputs(df: pd.DataFrame, mapping: dict) -> dict:
    """Extract the SurPyval recurrent inputs from a long-format DataFrame.

    Required: ``i`` (system id) and ``x`` (event time). Optional modifiers,
    matching the life-data column surface: ``c`` (censor flag), ``n`` (count of
    events per row), ``tl``/``tr`` (left/right truncation) — ``tr`` is each
    system's observation window; the legacy ``t`` key is accepted as an alias
    for ``tr``. Returns a fitter kwargs dict with only the provided inputs.
    """
    for key in ("i", "x"):
        col = mapping.get(key)
        if not col:
            raise FitError(f"Column mapping is missing '{key}'.")
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    i = df[mapping["i"]].astype(str)
    # A blank system id is no system: astype(str) would make it one called "nan".
    keep = x.notna() & ~_blank_ids(df[mapping["i"]])
    if not keep.any():
        raise FitError("No usable rows: each row needs a system id and a numeric event time.")
    x = x[keep].to_numpy(dtype=float)
    i = i[keep].to_numpy()
    out: dict = {"x": x, "i": i}

    def _numeric(key):
        col = mapping.get(key)
        if not col:
            return None
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
        return pd.to_numeric(df[col], errors="coerce")[keep].to_numpy(dtype=float)

    c = None
    if mapping.get("c"):
        if mapping["c"] not in df.columns:
            raise FitError(f"Column '{mapping['c']}' is not in the dataset.")
        c = censor_flags(df, mapping["c"])[keep].to_numpy(dtype=float)
    if c is not None:
        out["c"] = np.nan_to_num(c, nan=0.0).astype(int)  # missing -> observed
    n = _numeric("n")
    if n is not None:
        nn = np.nan_to_num(n, nan=1.0)
        nn[nn < 1] = 1
        out["n"] = nn.astype(int)
    tl = _numeric("tl")
    if tl is not None and not np.isnan(tl).all():
        out["tl"] = np.nan_to_num(tl, nan=0.0)  # missing -> observed from 0

    # Right-truncation / observation window: each event carries its system's
    # observation end. Optional; ``t`` is the legacy key for the same input.
    tr = _numeric("tr")
    if tr is None:
        tr = _numeric("t")
    if tr is not None and not np.isnan(tr).all():
        fill = float(np.nanmax(tr))
        tr = np.where(np.isnan(tr), np.maximum(x, fill), tr)
        out["tr"] = np.maximum(tr, x)  # window can't precede the event
    return out


def _blank_ids(col: pd.Series) -> pd.Series:
    """Rows whose system id is missing: empty, blank, or read as missing."""
    return col.isna() | col.astype(str).str.strip().isin(["", "nan", "NaN", "None"])


# Words that close a system's record in a status column (c = 1): the end of
# observation, on top of the still-running words a life-data status column
# already takes (censored, running, suspended, ...). "now" is the row that
# says "this system was still being watched at this time", never a failure.
_END_OF_RECORD_RE = re.compile(
    r"(now|end|ended|end of (record|observation|test|data|study|period)|record end|observation end|test end"
    r"|eor|eoo|eot|current|today|censor|right censored|still in service)", re.IGNORECASE)


def _status_words(value) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_\-./]+", " ", str(value))).strip()


def censor_flags(df: pd.DataFrame, col: str) -> pd.Series:
    """The status column ``col`` as recurrent censor flags: 0 a failure, 1
    the system's end of record, NaN where blank. Numbers are used as they
    are. Words are read explicitly: failure words ("failed", "failure", "F")
    are 0; end-of-record words ("now", "end of record") and the still-running
    words a life-data status column takes ("censored", "running",
    "suspended", "S") are 1. Any other word is refused, named, rather than
    guessed (a word read as a number is NaN, which would count as a failure)."""
    from backend.services.datasets import status_code

    raw = df[col]
    flags = pd.to_numeric(raw, errors="coerce")
    words = raw[flags.isna() & raw.notna()].astype(str).map(_status_words)
    words = words[words != ""]
    if words.empty:
        return flags
    codes, unknown = {}, []
    for w in pd.unique(words):
        code = 1 if _END_OF_RECORD_RE.fullmatch(w) else status_code(w, str(col))
        if code not in (0, 1):
            unknown.append(w)
        codes[w] = code
    if unknown:
        shown = ", ".join(repr(w) for w in sorted(unknown)[:5])
        more = f" and {len(unknown) - 5} more" if len(unknown) > 5 else ""
        raise FitError(f"'{col}' has value{'s' if len(unknown) != 1 else ''} the fit can't read as a failure or an "
                       f"end of record: {shown}{more}. Use a failure word (failed, failure, F) or an end-of-record "
                       "word (now, end of record, censored, running, suspended), or 0 for a failure and 1 for the "
                       "end of record.")
    out = flags.copy()
    out[words.index] = words.map(codes).astype(float)
    return out


_LISTED_ROWS = 5  # rows named in a data note before "and N more"


def _rows_text(rows) -> str:
    rows = [int(r) for r in rows]
    shown = ", ".join(str(r) for r in rows[:_LISTED_ROWS])
    more = f" and {len(rows) - _LISTED_ROWS} more" if len(rows) > _LISTED_ROWS else ""
    return f"row{'s' if len(rows) != 1 else ''} {shown}{more}"


def data_notes(df: pd.DataFrame, mapping: dict) -> list[dict]:
    """What the fit did with rows that don't read cleanly, each said rather
    than silently fixed (rows counted from 1, as the dataset lists them):
    rows with no system id or no numeric time are left out; a failure after
    its system's end of record moves that system's end to the failure (the
    record can't end before a failure in it), which changes the fit, so it
    is named; two failures of one system at the same time are pointed out in
    case one is a duplicate."""
    xcol, icol = mapping.get("x"), mapping.get("i")
    if not xcol or not icol or xcol not in df.columns or icol not in df.columns:
        return []
    out = []
    pos = pd.Series(np.arange(1, len(df) + 1), index=df.index)
    blank = _blank_ids(df[icol])
    if blank.any():
        many = blank.sum() != 1
        out.append({"id": "blank_system", "text": f"{_rows_text(pos[blank]).capitalize()} {'have' if many else 'has'} "
                    f"no system id, so the fit leaves {'them' if many else 'it'} out. Give each row its system, or "
                    f"remove {'them' if many else 'it'}."})
    x = pd.to_numeric(df[xcol], errors="coerce")
    bad_x = x.isna() & ~blank
    if bad_x.any():
        many = bad_x.sum() != 1
        vals = [str(v) for v in df[xcol][bad_x].unique()[:3] if pd.notna(v) and str(v).strip()]
        what = f" ({', '.join(repr(v) for v in vals)})" if vals else ""
        out.append({"id": "bad_time", "text": f"{_rows_text(pos[bad_x]).capitalize()} {'have' if many else 'has'} no "
                    f"time, or one that isn't a number{what}, so the fit leaves {'them' if many else 'it'} out."})
    good = x.notna() & ~blank
    ids = df[icol].astype(str).str.strip()
    c = None
    if mapping.get("c") and mapping["c"] in df.columns:
        c = censor_flags(df, mapping["c"]).fillna(0)
    fails = good & (c.eq(0) if c is not None else True)
    tr_col = mapping.get("tr") or mapping.get("t")
    if tr_col and tr_col in df.columns:
        end = pd.to_numeric(df[tr_col], errors="coerce")
        late = fails & end.notna() & (x > end)
        for k in list(np.flatnonzero(late.to_numpy()))[:_LISTED_ROWS]:
            idx = df.index[k]
            out.append({"id": "event_after_record_end",
                        "text": (f"{ids[idx]} has a failure at {x[idx]:,.6g} (row {int(pos[idx])}), after its end of "
                                 f"record at {end[idx]:,.6g}. A record can't end before a failure in it, so the fit "
                                 f"takes {ids[idx]}'s record to end at {x[idx]:,.6g}, which changes the numbers. Check "
                                 "the end of record or the time, and fix the data if either is wrong.")})
    gap = gap_column_note(df, xcol, ids, x, fails)
    if gap:
        out.append(gap)
    dup = fails & pd.DataFrame({"i": ids, "x": x}).duplicated(keep=False)
    if dup.any():
        pairs = pd.DataFrame({"i": ids[dup], "x": x[dup]}).drop_duplicates().head(_LISTED_ROWS)
        named = "; ".join(f"{r.i} at {r.x:,.6g}" for r in pairs.itertuples())
        out.append({"id": "same_time_failures",
                    "text": (f"Two or more failures of one system at the same time ({named}). The fit counts each; "
                             "if one is a duplicate row, remove it.")})
    return out


#: A column name that says it holds the times between failures, not each failure's time.
GAP_WORDS = re.compile(r"gap|interval|between|tbf|inter.?arrival|since.?(last|prev)", re.I)


def gap_column_note(df: pd.DataFrame, xcol: str, ids: pd.Series, x: pd.Series, fails) -> dict | None:
    """SWR-J04: an x column named like gaps (gap, interval, between, TBF)
    whose values fall within a system, in row order, most likely holds the
    times between failures. Read as failure times they give a confident,
    wrong answer ("0 faults left"), so it's said: the fit reads x as each
    failure's time from the start, and the gaps can be summed."""
    if not GAP_WORDS.search(str(xcol)):
        return None
    keep = fails & x.notna()
    frame = pd.DataFrame({"i": ids[keep], "x": x[keep]})
    falls = frame.groupby("i", sort=False)["x"].apply(lambda v: bool((np.diff(v.to_numpy(dtype=float)) < 0).any()))
    if not falls.any():
        return None
    return {"id": "gaps_as_times",
            "text": (f"x ('{xcol}') isn't increasing within a system, and its name says it may hold the times "
                     "between failures. This fit reads x as each failure's time, counted from the start. If the "
                     "column holds gaps, sum them within each system into failure times (Sum the gaps, on the "
                     "Model step) and fit again.")}


def all_models() -> list[dict]:
    """Every recurrent model the app offers, by family (#65): the minimal-
    repair Poisson processes, intensity regression and imperfect repair."""
    from backend import recurrent_models as extra

    from backend import recurrent_software as software

    out = [{"id": k, "name": v["name"], "family": "nhpp"} for k, v in MODELS.items()]
    out += [{"id": k, "name": v["name"], "short": v["short"], "family": "nhpp", "fault_count": True}
            for k, v in software.FAULT_COUNT.items()]
    out += [{"id": k, "name": v["name"], "short": v["short"], "family": v["family"], "desc": v["desc"]}
            for k, v in extra.EXTRA_MODELS.items()]
    return out


def fit_spec(df: pd.DataFrame, spec: dict, gof_test: bool = True) -> tuple[dict, str]:
    """:func:`fit` from a saved model's spec (mapping, model, unit, options,
    observation windows and the end of test, ``record_end``)."""
    return fit(df, spec.get("mapping", {}), model_id=spec.get("model_id", "crow_amsaa"),
               unit=spec.get("unit", ""), gof_test=gof_test, options=spec.get("options"),
               windows=spec.get("windows"), record_end=spec.get("record_end"), systems=spec.get("systems"))


RECORD_END_COLUMN = "__record_end__"  # the column a typed end of test becomes
#: The item column "every row is one stream" becomes, and the stream's name.
ONE_STREAM_COLUMN = "__one_stream__"
ONE_STREAM_NAME = "All rows"


def one_stream(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """A mapping with no item column that says every row is one stream of
    events (``one_stream``: one fleet's replacements against fleet hours, one
    system's failures) as a fit takes it: one system, named "All rows". The
    dataset itself is never changed; this frame is the fit's own copy."""
    if not mapping.get("one_stream") or mapping.get("i"):
        return df, mapping
    return df.assign(**{ONE_STREAM_COLUMN: ONE_STREAM_NAME}), {**mapping, "i": ONE_STREAM_COLUMN}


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
                lower = upper = None
    return {"x": xs.tolist(), "mcf": est.tolist(), "lower": lower, "upper": upper}


def _fit_panel(df: pd.DataFrame, mapping: dict, model_id: str, unit: str, gof_test: bool, windows,
               chosen) -> tuple[dict, str]:
    """A minimal-repair model fitted to counts at inspections: the Poisson
    process's likelihood of each count over its interval."""
    from backend import recurrent_models as extra
    from backend import recurrent_software as software

    if model_id not in MODELS:
        name = (software.FAULT_COUNT.get(model_id) or extra.EXTRA_MODELS.get(model_id) or {}).get("name")
        if name:
            raise FitError(f"{name} needs each failure's time; counts at inspections don't say when each failure "
                           "happened. Fit a minimal-repair model (Crow-AMSAA, HPP, Cox-Lewis or a software growth "
                           "model) to counts.")
        raise FitError(f"Unknown model '{model_id}'.")
    if windows or mapping.get("ws") or mapping.get("we"):
        raise FitError("Counts at inspections take no gaps in the records: each count covers the time since the "
                       "inspection before. Clear the gaps.")
    inputs = panel_inputs(df, mapping)
    fit_in = {k: v for k, v in inputs.items() if k != "times"}
    try:
        with np.errstate(all="ignore"):
            para = note_fit(_fit_nhpp(model_id, fit_in, unit))
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(extra.plain_error(exc)) from exc
    payload = _build_payload(None, para, fit_in, model_id, unit, gof_test=False, obs=panel_observed(inputs, band=gof_test))
    payload["data_layout"] = "panel"
    payload["panel"] = {
        "inspections": int(len(inputs["times"])),
        "method": ("Counts at inspections: each count is the failures in the interval since the system's previous "
                   "inspection, and the model is fitted to the counts by maximum likelihood (a Poisson count for "
                   "each interval). The observed MCF is the panel-count maximum likelihood estimate (Wellner and "
                   "Zhang 2000)" + (f", its 90% two-sided band from {panel_boots(len(inputs['times']))} resamples of "
                                    "the systems." if panel_boots(len(inputs["times"])) else
                                    "; no band past 500 inspections (each resample refits the estimate).")),
    }
    # Cramér-von Mises and the residuals need each failure's time.
    payload["gof_test"] = None
    payload["termination"] = {"kind": "time", "end": payload.get("end_of_observation"), "source": "inspections"}
    if chosen:
        payload["subset"] = chosen
    return _json_safe(payload), store_live(para)


def parse_record_end(value) -> float | None:
    """A typed end of test as a number (``None`` when blank), or a
    :class:`FitError` saying what to enter."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError("The end of test must be a number: the time the test stopped, in the same unit as the "
                       "failure times.") from None
    if not np.isfinite(v) or v <= 0:
        raise FitError("The end of test must be a positive number: the time the test stopped.")
    return v


def dataset_record_end(dataset) -> float | None:
    """The end of record a dataset's reading carries (``record_end``), or
    ``None``: where observation stopped, the default for a fit's end of test."""
    reading = getattr(dataset, "reading", None)
    if not isinstance(reading, dict):
        return None
    try:
        return parse_record_end(reading.get("record_end"))
    except FitError:
        return None


def with_record_end(df: pd.DataFrame, mapping: dict, record_end) -> tuple[pd.DataFrame, dict]:
    """``(df, mapping)`` with one typed end of test (``record_end``) as each
    system's end of record: it fills an end-of-record column (``tr``) where
    that is blank, or becomes that column when none is mapped. A system whose
    own ``c = 1`` row or end-of-record value says where it ends keeps it.
    A test can't end before a failure it saw, so an end before a system's
    last failure is refused."""
    end = parse_record_end(record_end)
    if end is None:
        return df, mapping
    for key in ("i", "x"):
        if not mapping.get(key) or mapping[key] not in df.columns:
            return df, mapping  # build_inputs says what's missing
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    i = df[mapping["i"]].astype(str)
    own = pd.Series(np.nan, index=df.index)
    tr_col = mapping.get("tr") or mapping.get("t")
    if tr_col and tr_col in df.columns:
        own = pd.to_numeric(df[tr_col], errors="coerce")
    closed = pd.Series(False, index=df.index)
    if mapping.get("c") and mapping["c"] in df.columns:
        flags = censor_flags(df, mapping["c"])
        closed = i.isin(set(i[flags == 1]))
    open_rows = closed.eq(False) & own.isna() & x.notna()
    if open_rows.any():
        last = x[open_rows].groupby(i[open_rows]).max()
        late = last[last > end]
        if len(late):
            sys_id, t = str(late.index[0]), float(late.iloc[0])
            raise FitError(f"The test is said to end at {end:g}, but {sys_id} has a failure later, at {t:g}. "
                           "Enter the time the test stopped (at or after its last failure), or leave it empty "
                           "if the test stopped at the last failure.")
    out = df.copy()
    out[RECORD_END_COLUMN] = own.where(own.notna(), end)
    m = {k: v for k, v in mapping.items() if k != "t"}
    m["tr"] = RECORD_END_COLUMN
    return out, m


@hides_solver_names
def fit(df: pd.DataFrame, mapping: dict, model_id: str = "crow_amsaa", unit: str = "",
        gof_test: bool = True, options: dict | None = None, windows=None,
        record_end=None, systems=None) -> tuple[dict, str]:
    """Fit the recurrent model and build the JSON-safe results payload.

    Returns ``(payload, cache_id)`` addressing the live parametric model.
    ``gof_test=False`` skips the (bootstrapped) Cramér-von Mises test, for a
    re-fit that only wants the live model. ``options`` are the model's own
    settings (a baseline, a memory) and ``windows`` each system's observation
    windows, entered by hand ({system: [[start, end], ...]} or text); window
    columns come in the mapping (``ws`` / ``we``). A cause column (``mode``)
    adds the MCF of each cause (#65). ``record_end`` is one end of test for
    every system with no end of record of its own (:func:`with_record_end`).
    ``systems`` fits only those systems (one, or a chosen set) by themselves
    (:func:`backend.recurrent_systems.only_systems`); empty fits every system.
    """
    from backend import recurrent_models as extra
    from backend import recurrent_systems as per

    if model_id == BEST:
        return fit_best(df, mapping, unit, gof_test=gof_test, windows=windows, record_end=record_end,
                        systems=systems)
    from backend import recurrent_software as software

    df, mapping = one_stream(df, mapping)
    given = mapping
    df, chosen = per.only_systems(df, mapping, systems)
    if is_panel(mapping):
        return _fit_panel(df, mapping, model_id, unit, gof_test=gof_test, windows=windows, chosen=chosen)
    df, mapping = with_record_end(df, mapping, record_end)

    if model_id in software.FAULT_COUNT:
        if windows or mapping.get("ws"):
            raise FitError(f"{software.FAULT_COUNT[model_id]['short']} takes one unbroken test: clear the gaps "
                           "in the records, or fit Goel-Okumoto.")
        payload, live = software.fit_fault_count(df, mapping, model_id, unit)
        _record_end_note(payload, df, mapping, windows)
        _add_data_notes(payload, df, mapping)
        _termination(payload, given, record_end)
        _per_system(payload, df, mapping, windows, chosen)
        return payload, store_live(live)

    if model_id in extra.EXTRA_MODELS:
        windows = extra.windows_from(df, mapping, windows) if (windows or mapping.get("ws")) else None
        payload, live = extra.fit(df, mapping, model_id, unit, gof_test=gof_test, options=options,
                                  windows=windows)
        _add_marks(payload, df, mapping)
        _record_end_note(payload, df, mapping, windows)
        _add_data_notes(payload, df, mapping)
        _termination(payload, given, record_end)
        _per_system(payload, df, mapping, windows, chosen)
        return payload, store_live(live)
    if model_id not in MODELS:
        choices = MODEL_CHOICES + list(software.FAULT_COUNT) + list(extra.EXTRA_MODELS)
        raise FitError(f"Unknown model '{model_id}'. Choose one of: {', '.join(choices)}.")
    inputs = build_inputs(df, mapping)
    gaps = None
    if windows or mapping.get("ws"):
        spans = extra.windows_from(df, mapping, windows)
        if spans:
            inputs, gaps = extra.apply_windows(inputs, spans)
    # Each system's end of record (tr) goes to the nonparametric MCF as an
    # end-of-observation (c = 1) row, as it does to the parametric fit. Dropping
    # it ended every system at its last failure, so the risk set shrank too
    # early and the observed MCF curved upwards at the end.
    np_inputs = extra.observed(inputs)[0]

    try:
        with np.errstate(all="ignore"):
            np_model = note_fit(NonParametricCounting.fit(**np_inputs, unit=surpyval_unit(unit)))
            para = note_fit(_fit_nhpp(model_id, inputs, unit))
    except FitError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(extra.plain_error(exc)) from exc

    payload = _build_payload(np_model, para, inputs, model_id, unit, gof_test=gof_test)
    if gaps:
        payload["windows"] = gaps
    _add_marks(payload, df, mapping, inputs=None if gaps else inputs)
    _record_end_note(payload, df, mapping, windows)
    _add_data_notes(payload, df, mapping)
    _termination(payload, given, record_end)
    _per_system(payload, df, mapping, windows, chosen)
    return payload, store_live(para)


# ---------------------------------------------------------------------------
# Fit best: every repairable model fitted to the same data, ranked by AIC
# ---------------------------------------------------------------------------

BEST = "best"
#: The candidates, in the order the table lists a tie: (model id, options).
BEST_CANDIDATES = (
    # Goel-Okumoto before Cox-Lewis: a Cox-Lewis fit with a falling rate is the
    # same process (exp(α + βt), β < 0, is a·b·e^(−bt)), so on such data they
    # tie, and Goel-Okumoto also says how many faults are left.
    ("crow_amsaa", {}), ("hpp", {}), ("goel_okumoto", {}), ("cox_lewis", {}),
    ("yamada_delayed_s", {}), ("inflection_s", {}), ("musa_okumoto", {}),
    ("grp_i", {}), ("grp_ii", {}), ("ara", {"m": 2}), ("ari", {"m": 1}), ("g1", {}),
    ("renewal", {"dist": "weibull"}), ("renewal", {"dist": "lognormal"}), ("renewal", {"dist": "gamma"}),
)
#: Models left out of the ranking, and why: each would only repeat another
#: candidate's likelihood, or needs inputs a plain event history doesn't have.
BEST_LEFT_OUT = (
    {"id": "duane", "name": "Duane",
     "reason": "the same power-law process and likelihood as Crow-AMSAA, written another way, so the same AIC"},
    {"id": "renewal:exponential", "name": "Renewal, exponential gaps",
     "reason": "the same process and likelihood as the constant rate (HPP)"},
    {"id": "pi_nhpp", "name": "Proportional intensity (covariates)",
     "reason": "needs covariates: fit it by itself under Covariates"},
)
# Jelinski-Moranda and Littlewood-Verrall take one test campaign, not a fleet: compared by their predictions.
BEST_LEFT_OUT += (
    {"id": "jelinski_moranda", "name": "Jelinski-Moranda",
     "reason": "takes one test campaign's failures: compare it under Diagnostics › Prediction check"},
    {"id": "littlewood_verrall", "name": "Littlewood-Verrall",
     "reason": "takes one test campaign's failures: compare it under Diagnostics › Prediction check"},
)
#: Counts at inspections: the models that need each failure's time are left out.
PANEL_LEFT_OUT = (
    {"id": "imperfect_repair", "name": "Imperfect repair and renewal",
     "reason": "need each failure's time; counts at inspections don't say when each failure happened"},
)
BEST_CRITERION = "aic"


def _candidate_id(model_id: str, opts: dict) -> str:
    return f"renewal:{opts['dist']}" if model_id == "renewal" else model_id


def _candidate_name(model_id: str, opts: dict) -> str:
    from backend import recurrent_models as extra

    if model_id in MODELS:
        return MODELS[model_id]["name"]
    return extra.model_name(model_id, extra.clean_options(model_id, opts))


def fit_best(df: pd.DataFrame, mapping: dict, unit: str = "", gof_test: bool = True, windows=None,
             record_end=None, systems=None) -> tuple[dict, str]:
    """Fit every repairable model to the same data and keep the one with the
    lowest AIC (``2k - 2 log L``, k the number of parameters): the minimal-
    repair Poisson processes, the imperfect-repair models and the renewal
    process with three distributions. Every likelihood is of the same event
    times, so their AICs compare (a renewal with exponential gaps and the
    HPP give the same one, as they should). Returns the winner's full result
    with ``selection``: each candidate's parameter count, AIC, BIC and log-
    likelihood and its distance from the best; the ones that couldn't be
    fitted, each with why; and the ones left out, each with why."""
    ranking, failed = [], []
    panel = is_panel(mapping)
    candidates = [(m, o) for m, o in BEST_CANDIDATES if not panel or m in MODELS]
    for model_id, opts in candidates:
        cid, name = _candidate_id(model_id, opts), _candidate_name(model_id, opts)
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                payload, _ = fit(df, mapping, model_id, unit, gof_test=False, options=opts or None,
                                 windows=windows, record_end=record_end, systems=systems)
        except FitError as exc:
            failed.append({"id": cid, "name": name, "reason": plain_fit_reason(client_message(exc), df, mapping, unit)})
            continue
        except Exception as exc:  # noqa: BLE001 - one model failing never stops the rest
            failed.append({"id": cid, "name": name,
                           "reason": plain_fit_reason(client_message(exc) or "", df, mapping, unit)})
            continue
        gof = {g["id"]: g["value"] for g in payload.get("gof") or []}
        if payload.get("fit_warning"):
            failed.append({"id": cid, "name": name, "reason": "its fit didn't reach a verified best fit"})
            continue
        if not np.isfinite(gof.get(BEST_CRITERION, np.nan)):
            failed.append({"id": cid, "name": name, "reason": "no finite AIC (no likelihood to rank it by)"})
            continue
        ranking.append({"id": cid, "name": name, "model_id": model_id, "options": opts,
                        "k": len(payload.get("params") or []), "aic": gof["aic"], "bic": gof.get("bic"),
                        "neg_ll": gof.get("neg_ll")})
    if not ranking:
        reasons = "; ".join(f"{f['name']}: {f['reason']}" for f in failed[:3])
        raise FitError(f"None of the repairable models could be fitted to this data ({reasons}).")
    order = {_candidate_id(m, o): j for j, (m, o) in enumerate(BEST_CANDIDATES)}
    # (AICs equal to a millionth are a tie: the same likelihood written two ways)
    ranking.sort(key=lambda r: (round(r[BEST_CRITERION], 6), order[r["id"]]))
    top = ranking[0][BEST_CRITERION]
    for row in ranking:
        row["delta"] = row[BEST_CRITERION] - top
    win = ranking[0]
    payload, cache_id = fit(df, mapping, win["model_id"], unit, gof_test=gof_test, options=win["options"] or None,
                            windows=windows, record_end=record_end, systems=systems)
    payload["selection"] = _json_safe({
        "criterion": BEST_CRITERION, "criterion_label": "AIC",
        "candidates": ranking, "failed": failed,
        "left_out": list(BEST_LEFT_OUT) + (list(PANEL_LEFT_OUT) if panel else []),
        "winner": {"id": win["id"], "model_id": win["model_id"], "options": win["options"]},
        "note": ("Every repairable model fitted to the same data and ranked by AIC (2k − 2 × log-likelihood, k "
                 "the number of parameters): lower is better, and under 2 apart the data can't tell two models "
                 "apart. BIC counts n as the number of failures."),
    })
    return payload, cache_id


#: Library wording that isn't for a results table: code (``zi=True``), class
#: names (GeneralizedOneRenewal) or a distribution's support.
_LIBRARY_WORDS = re.compile(r"`|\b[A-Z][a-z]+(?:[A-Z][a-z]+){2,}\b|outside the support|zi=True")
_TIE_WORDS = re.compile(r"tied event times|two failures at|time between failures above 0|outside the support")


def _first_tie(df: pd.DataFrame, mapping: dict) -> tuple | None:
    """The first system with two failures at the same time, and that time."""
    try:
        d, m = one_stream(df, mapping)
        ins = build_inputs(d, m)
        x, i = np.asarray(ins["x"], dtype=float), np.asarray(ins["i"])
        c = np.asarray(ins.get("c") if ins.get("c") is not None else np.zeros(x.size))
        n = np.asarray(ins.get("n") if ins.get("n") is not None else np.ones(x.size))
    except Exception:  # noqa: BLE001 - no tie to name
        return None
    seen: set = set()
    for xv, iv, cv, nv in zip(x, i, c, n):
        if cv != 0 or not np.isfinite(xv):
            continue
        if (iv, xv) in seen or nv > 1:
            return iv, xv
        seen.add((iv, xv))
    return None


def plain_fit_reason(reason: str, df: pd.DataFrame, mapping: dict, unit: str = "") -> str:
    """Why a Fit best candidate couldn't be fitted, in plain words with no
    closing full stop (the table adds it): a tie between two failures of
    one system (a renewal or imperfect-repair model needs a gap above 0) is
    named with its time; other library wording (code, class names) becomes
    one plain sentence (SWR-J01)."""
    text = (reason or "").strip().rstrip(".")
    if _TIE_WORDS.search(text):
        tie = _first_tie(df, mapping)
        if tie is not None:
            system, at = tie
            who = "" if mapping.get("one_stream") or not mapping.get("i") else f" of system {system}"
            u = f" {canonical_unit(unit).lower()}" if canonical_unit(unit) else ""
            return (f"two failures{who} at the same time (at {at:.6g}{u}): this model needs a time above 0 "
                    "between failures")
        return "this model needs a time above 0 between failures, and some are 0"
    if not text or _LIBRARY_WORDS.search(text):
        return "the fit's search found no best fit on this data"
    return text


def _per_system(payload: dict, df: pd.DataFrame, mapping: dict, windows, chosen: dict | None) -> None:
    """System by system: which systems the fit covers (``subset``, when only
    some), where each system's record ends (``termination.ends``, on a
    time-terminated fit without windows) and each system's downtime and cost
    (``system_costs``, when those columns are mapped)."""
    from backend import recurrent_systems as per

    if chosen:
        payload["subset"] = chosen
    term = payload.get("termination")
    if term and term.get("kind") == "time" and not (windows or mapping.get("ws")):
        try:
            ends = per.record_ends(build_inputs(df, mapping))
        except FitError:
            ends = None
        if ends:
            term["ends"] = _json_safe(ends)
    costs = per.system_costs(df, mapping, chosen)
    if costs:
        payload["system_costs"] = _json_safe(costs)


RECORD_END_NOTE = ("No end of record is given, so each system's record is taken to end at its last failure "
                   "(failure-terminated). That makes failures look closer together at the end than they were if "
                   "the test ran on: enter when the test ended, or map the column that says how far each "
                   "system's records go (End of record), for a fair trend and MTBF.")


def _termination(payload: dict, mapping: dict, record_end) -> None:
    """How the record ends, said on every result: ``time`` (an end of test
    or end of record was given; ``end`` is the latest) or ``failure`` (each
    system ends at its last failure). ``source`` is what gave it: ``value``
    (a typed end of test), else ``data`` (a column, ``c = 1`` rows or
    observation windows)."""
    failure = any(w.get("id") == "no_record_end" for w in payload.get("warnings") or [])
    end = payload.get("end_of_observation")
    out = {"kind": "failure" if failure else "time", "end": end}
    if not failure:
        typed = record_end is not None and not (mapping.get("tr") or mapping.get("t"))
        out["source"] = "value" if typed else "data"
    payload["termination"] = _json_safe(out)


def _record_end_note(payload: dict, df: pd.DataFrame, mapping: dict, windows=None) -> None:
    """Warn when nothing says where each system's record ends: no window
    (``tr``), no window columns or typed windows, and no end-of-record row
    (``c = 1``). The fit then ends each system at its last failure."""
    if mapping.get("tr") or mapping.get("t") or mapping.get("ws") or mapping.get("we") or windows:
        return
    col = mapping.get("c")
    if col and col in df.columns:
        flags = censor_flags(df, col)
        if (flags == 1).any():
            return
    payload.setdefault("warnings", []).append({"id": "no_record_end", "text": RECORD_END_NOTE})


def _add_data_notes(payload: dict, df: pd.DataFrame, mapping: dict) -> None:
    notes = data_notes(df, mapping)
    if notes:
        payload.setdefault("warnings", []).extend(notes)


def _fit_nhpp(model_id: str, inputs: dict, unit: str | None = None):
    """Fit a Poisson-process model. A Crow-AMSAA search that doesn't reach a
    verified maximum (it can wander off from its default start when systems
    are watched for different lengths) is started again from the same fit to
    the times rescaled to the unit interval, whose scale maps back exactly.
    Each system's window (``tr``) goes in as its end-of-observation row
    (:func:`backend.recurrent_models.observed`): SurPyval reads ``tr`` as
    right truncation since 0.25."""
    from backend.recurrent_models import observed

    fitter = MODELS[model_id]["fitter"]
    inputs = observed(inputs)[0]
    u = surpyval_unit(unit)  # the model's unit; the rescaled search below has none
    if model_id == "duane":
        para = fitter.fit(**inputs, unit=u)
        if duane_needs_twin():
            _attach_crow_twin(para, inputs)
        return para
    if model_id in SOFTWARE_GROWTH:
        try:
            return fitter.fit(**inputs, unit=u)
        except ValueError as exc:
            if "no reliability growth" not in str(exc):
                raise
            what = "the expected total number of faults" if model_id in FINITE_FAULTS else "how fast the rate falls"
            raise FitError(f"The data show no reliability growth for {MODELS[model_id]['name']} to fit: the "
                           f"failures don't come slower as time goes on, so there's no estimate of {what}. Fit "
                           "Crow-AMSAA or a constant rate (HPP) instead, or test for longer, until the failures "
                           "slow.") from None
    if model_id != "crow_amsaa":
        return fitter.fit(**inputs, unit=u)
    with ignore_warnings(UserWarning):
        # an unverified maximum is retried below
        para = fitter.fit(**inputs, unit=u)
    if getattr(para, "maximum", "verified") == "verified":
        return para
    scale = float(np.max(inputs["x"])) if np.size(inputs["x"]) else 0.0
    if not np.isfinite(scale) or scale <= 0:
        return para
    scaled = dict(inputs, x=np.asarray(inputs["x"], dtype=float) / scale)
    if inputs.get("tl") is not None:
        scaled["tl"] = np.asarray(inputs["tl"], dtype=float) / scale
    if inputs.get("windows"):
        scaled["windows"] = {k: [(a / scale, b / scale) for a, b in v] for k, v in inputs["windows"].items()}
    try:
        with ignore_warnings():
            unit_fit = fitter.fit(**scaled)
        alpha, beta = (float(v) for v in np.asarray(unit_fit.params, dtype=float))
        if not (np.isfinite(alpha) and np.isfinite(beta)):
            return para
        retry = fitter.fit(**inputs, init=[alpha * scale, beta], unit=u)
    except Exception:  # noqa: BLE001 - keep the first fit
        return para
    return retry if -retry.neg_ll() >= -para.neg_ll() or not np.all(np.isfinite(para.params)) else para


# ---- Duane intervals on SurPyval 0.26 and earlier ---------------------------
#
# WORKAROUND, remove when the app adopts the next SurPyval release. SurPyval
# 0.26's Duane fit takes its numerical Hessian with a step far larger than
# its rate constant b (about 5e-6 in hours), so its standard errors come out
# about 5x too small: on a 12-truck fleet its 90% interval on the growth
# shape read 1.51-1.59 where the likelihood gives 1.34-1.79. Duane is the
# same power-law process as Crow-AMSAA (Duane's alpha is Crow-AMSAA's beta,
# and b = scale^-beta), with the same likelihood, so the Crow-AMSAA fit to
# the same data gives Duane's covariance exactly. SurPyval's dev branch
# fixes the step; the gate below turns this off for any later release.

_DUANE_FIXED_IN = (0, 27)


def duane_needs_twin() -> bool:
    """Whether the installed SurPyval still has the Duane Hessian fault."""
    from importlib.metadata import version

    try:
        parts = tuple(int(p) for p in version("surpyval").split(".")[:2])
    except Exception:  # noqa: BLE001 - an unreadable version: keep the workaround
        return True
    return parts < _DUANE_FIXED_IN


def _attach_crow_twin(para, inputs: dict) -> None:
    """Keep the Crow-AMSAA fit to the same data on a Duane fit, for its
    intervals (see above). Nothing is attached if that fit fails."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            twin = CrowAMSAA.fit(**inputs)
        if np.all(np.isfinite(np.asarray(twin.params, dtype=float))):
            para._reliafy_crow_twin = twin
    except Exception:  # noqa: BLE001 - keep SurPyval's own intervals
        pass


def crow_twin(model):
    """The Crow-AMSAA twin of a Duane fit on SurPyval 0.26, else None."""
    return getattr(model, "_reliafy_crow_twin", None)


def duane_cov_from_twin(twin) -> np.ndarray:
    """Duane's ``[alpha, b]`` covariance from the Crow-AMSAA twin's
    ``[scale, beta]`` one, by the delta method: alpha = beta and
    b = scale^-beta."""
    scale, beta = (float(v) for v in np.asarray(twin.params, dtype=float))
    b = scale ** (-beta)
    J = np.array([[0.0, 1.0], [-beta * b / scale, -b * np.log(scale)]])
    return J @ np.asarray(twin.covariance(), dtype=float) @ J.T


def model_covariance(model) -> np.ndarray | None:
    """A fit's parameter covariance (in ``parameter_names`` order), with the
    Duane workaround; None when the model has none (built from parameters,
    restored without its data)."""
    twin = crow_twin(model)
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            cov = duane_cov_from_twin(twin) if twin is not None else np.asarray(model.covariance(), dtype=float)
    except Exception:  # noqa: BLE001 - no likelihood
        return None
    return cov if cov.ndim == 2 and cov.size else None


def _duane_intervals(twin) -> dict:
    """Duane's 90% intervals from its Crow-AMSAA twin: alpha is the twin's
    beta; b's interval is Wald on the log scale from the mapped covariance."""
    from backend.levels import Z

    out = {}
    lo, hi = (float(v) for v in np.asarray(twin.param_cb("beta", alpha_ci=1 - CI_LEVEL), dtype=float))
    out["alpha"] = [lo, hi]
    scale, beta = (float(v) for v in np.asarray(twin.params, dtype=float))
    b = scale ** (-beta)
    var = float(duane_cov_from_twin(twin)[1, 1])
    if b > 0 and np.isfinite(var) and var >= 0:
        se_log = np.sqrt(var) / b
        out["b"] = [float(b * np.exp(-Z * se_log)), float(b * np.exp(Z * se_log))]
    return out


def _add_marks(payload: dict, df: pd.DataFrame, mapping: dict, inputs: dict | None = None) -> None:
    """With a cause (failure-mode) column: the failure modes a growth
    projection classifies (#232), and the MCF of each cause (#65). Not for a
    gapped fit (the by-cause models take no windows)."""
    from backend import recurrent_models as extra

    if not mapping.get("mode"):
        return
    try:
        payload["failure_modes"] = failure_modes(df, mapping)
    except FitError:
        payload["failure_modes"] = None
    if payload.get("windows"):
        payload["by_cause"] = {"causes": [], "reason": "Failures by cause aren't available with observation "
                                                       "gaps (windows) yet."}
        return
    try:
        ins = build_inputs(df, mapping) if inputs is None else inputs
        keep = extra.keep_mask(df, mapping)
        payload["by_cause"] = _json_safe(extra.by_cause(ins, extra.cause_labels(df, mapping, keep),
                                                        payload.get("unit", "")))
    except FitError as exc:
        payload["by_cause"] = {"causes": [], "reason": client_message(exc)}


def _power_law(model_id: str, params) -> tuple:
    """(shape, scale) of the model's power-law MCF in Crow-AMSAA form,
    MCF(t) = (t/scale)^shape, whatever the fitter's own parameterisation.

    Crow-AMSAA is ``[alpha, beta]`` = (scale, shape). SurPyval's Duane is
    ``[alpha, b]`` with MCF(t) = b * t^alpha — alpha is the *shape* and b a
    rate constant, so scale = b^(-1/alpha). Reading ``params[1]`` as the shape
    for both (as this module used to) gave Duane a shape of ~0: every Duane fit
    was labelled "improving" and its ROCOF/MTBF were meaningless (#88).
    """
    p = np.asarray(params, dtype=float)
    # HPP has no shape; Cox-Lewis and the software growth models aren't power laws
    if p.size < 2 or model_id == "cox_lewis" or model_id in SOFTWARE_GROWTH:
        return None, None
    if model_id == "duane":
        shape, b = float(p[0]), float(p[1])
        scale = float(b ** (-1.0 / shape)) if b > 0 and shape > 0 else None
        return shape, scale
    return float(p[1]), float(p[0])


def _param_names(model_id: str, n: int) -> list:
    fitter = MODELS.get(model_id, {}).get("fitter")
    names = list(getattr(fitter, "parameter_names", []) or [])
    return names if len(names) == n else [f"p{k}" for k in range(n)]


def fit_method(model_id: str) -> dict:
    """How a minimal-repair model is fitted, said on the result. Every one by
    maximum likelihood (SurPyval's fit); Duane too, not by the classic least-
    squares line through the Duane plot, so it is the same likelihood as
    Crow-AMSAA with other parameters and its numbers match Crow-AMSAA's."""
    text = f"{MODELS[model_id]['name']}, fitted by maximum likelihood."
    if model_id in SOFTWARE_GROWTH:
        text = (f"{MODELS[model_id]['name']}, a software reliability growth model, fitted by maximum likelihood: "
                "a Poisson process whose failures come slower as faults are found and fixed.")
    if model_id == "duane":
        text = ("Duane, fitted by maximum likelihood: not the classic straight line through the Duane plot "
                "(least squares on the cumulative MTBF, whose points aren't independent). It is the same power "
                "law and likelihood as Crow-AMSAA with other parameters (Duane's α is Crow-AMSAA's β), so its "
                "curve, rates and bounds match Crow-AMSAA's.")
    return {"id": "mle", "text": text}


def _build_payload(np_model, para, inputs: dict, model_id: str, unit: str, gof_test: bool = True,
                   obs: dict | None = None) -> dict:
    x, i = inputs["x"], inputs["i"]
    n_systems = int(len(set(i.tolist())))
    n_events = failure_count(inputs)

    # Nonparametric MCF step (observed) with a 90% confidence band (``obs``:
    # counts at inspections bring their own, the panel-count MCF).
    from backend.recurrent_models import _observed
    if obs is None:
        obs = _observed(np_model, x if inputs.get("tr") is not None else None)
    nx, mcf_obs, lower, upper = obs["x"], obs["mcf"], obs["lower"], obs["upper"]

    # Parametric fit + fitted MCF over a smooth grid to the last observation.
    params_arr = np.asarray(para.params, dtype=float)
    # To the end of observation (a test that ran on past its last failure:
    # the curve reaches "now").
    t_hi = max(float(np.max(x)) if x.size else 1.0, end_of_observation(inputs))
    grid = np.linspace(0.0, t_hi, 200)
    with np.errstate(all="ignore"):
        fitted = np.asarray(para.mcf(grid), dtype=float)

    # The end of observation: the last event or end-of-test row, or the
    # latest observation window. The current ROCOF / MTBF and their bounds
    # are reported there — for a growth test, the demonstrated MTBF.
    t_end = end_of_observation(inputs)
    beta, _ = _power_law(model_id, params_arr)
    rocof, mtbf = _rates_at(para, t_end)

    param_names = _param_names(model_id, params_arr.size)
    cis = param_intervals(model_id, para)
    growth, growth_basis = growth_verdict(model_id, params_arr, cis)
    tests = trend_tests(para)
    payload = {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,  # every interval and band, two-sided; one saved before has none (95%)
        "family": "nhpp",
        "unit": canonical_unit(unit),
        "n_systems": n_systems,
        "n_events": n_events,
        "n_events_basis": "failures",  # end-of-record rows not counted (results saved before counted them)
        "model": {"id": model_id, "name": MODELS[model_id]["name"]},
        "fit_method": fit_method(model_id),
        "params": [{"name": n, "value": float(v), **({"ci": cis[n]} if n in cis else {})}
                   for n, v in zip(param_names, params_arr)],
        "beta": beta,
        "beta_ci": _shape_ci(model_id, cis),
        "growth": growth,
        "growth_basis": growth_basis,
        "end_of_observation": t_end,
        "rocof": rocof,
        "mtbf": mtbf,
        **rate_bounds(model_id, para, t_end),
        "mcf": {
            "observed": {"x": nx, "mcf": mcf_obs, "lower": lower, "upper": upper},
            "fitted": {"x": grid.tolist(), "mcf": fitted.tolist()},
        },
        # ``trend`` (Laplace) is kept for older readers; ``trend_tests`` has both.
        "trend": next((t for t in tests if t["id"] == "laplace"), None),
        "trend_tests": tests,
        "gof": _gof(para),
        "gof_test": cramer_von_mises(para, n_events) if gof_test else None,
        "system_residuals": system_residuals(para) if n_systems > 1 else None,
    }
    if model_id == "hpp":
        _exact_hpp(payload, inputs, params_arr, n_events, n_systems, t_end)
    if model_id in SOFTWARE_GROWTH:
        payload["faults"] = growth_faults(model_id, para, n_events, n_systems, t_end, cis)
        note = no_slowing_note(model_id, para, unit)
        if note:
            payload.setdefault("warnings", []).append(note)
    return _json_safe(payload)


#: The finite-faults models that fit data whose failures aren't yet slowing:
#: an S-shaped curve rises before it levels off, so SurPyval fits it where
#: Goel-Okumoto (whose limit is a constant rate) refuses the same data.
S_SHAPED = ("yamada_delayed_s", "inflection_s")


def no_slowing_note(model_id: str, para, unit: str = "") -> dict | None:
    """A warning on an S-shaped fit to failures that don't come slower as
    time goes on: the same mean-time rule Goel-Okumoto's refusal uses (the
    failures' mean time is not earlier than a constant rate would put it over
    the same observation). The total and the faults left then come only
    from where the S-shape is assumed to level off. None when the failures
    do slow, or the rule can't be worked out (gaps in the records)."""
    if model_id not in S_SHAPED:
        return None
    try:
        from surpyval.recurrent.parametric.software_growth import limit_centroids
        from surpyval.utils.model_data import event_data

        # The histories the fit kept (a recurrent model's ``data`` is rows from SurPyval 0.31).
        split = event_data(para).split_for_nhpp_likelihood()
        if np.size(split.get("sel_to", [])) or np.size(split.get("gap_to", [])):
            return None
        seen, limit = (float(v) for v in limit_centroids(split, 1))
    except Exception:  # noqa: BLE001 - no data on the model (restored), or a shape the rule doesn't cover
        return None
    if not (np.isfinite(seen) and np.isfinite(limit)) or seen < limit:
        return None
    u = f" {canonical_unit(unit).lower()}" if canonical_unit(unit) else ""
    name = MODELS[model_id]["name"]
    return {"id": "no_slowing", "text": (
        f"The failures don't come slower as time goes on: their mean time, {seen:.4g}{u}, is not earlier than "
        f"the {limit:.4g}{u} a constant rate would give over the same test (Goel-Okumoto refuses this data). "
        f"{name}'s expected total and faults left come from where its curve is assumed to level off, beyond "
        "the data. Compare it with Crow-AMSAA and a constant rate (HPP), or test for longer, until the "
        "failures slow.")}


def _cb_pair(values) -> list | None:
    a = np.asarray(values, dtype=float).ravel()
    return [float(a[0]), float(a[1])] if a.size >= 2 and np.all(np.isfinite(a[:2])) else None


def growth_faults(model_id: str, para, n_events: int, n_systems: int, t_end: float, cis: dict) -> dict:
    """What a software reliability growth model says about the faults: the
    expected number in all (``total``, the model's ``a``) and how many of them
    are left after testing to ``t_end`` (``remaining``), each with its 90%
    two-sided interval; the share of the total found by then; and the testing
    that would find 95% of all faults (``to_share``: the time, how much more
    than ``t_end``, and the time's 90% two-sided range from the fit's
    parameter draws). With several systems, every count is per system.

    Musa-Okumoto expects failures without limit (only ever slower), so it has
    no total or faults left: ``finite`` is False and ``reason`` says why. Its
    failure rate now and the failures expected over a stretch (Calculator)
    still apply. The bounds are Wald (delta method on the log), from
    SurPyval's ``remaining_faults_cb``; with few faults found, or little of
    the levelling off seen, the upper one is too low, as the note says."""
    from backend import recurrent_forecast as rf
    from backend.levels import Q_HIGH, Q_LOW

    out: dict = {"model": model_id, "finite": model_id in FINITE_FAULTS, "at": float(t_end),
                 "found": float(n_events) / max(n_systems, 1), "per_system": n_systems > 1,
                 "share": FAULT_SHARE, "level": CI_LEVEL}
    if not out["finite"]:
        out["reason"] = ("Musa-Okumoto expects failures to go on without limit, only ever slower, so it has no "
                         "total number of faults and none “left”. Read the failure rate now, and the "
                         "failures to expect over more testing in the Calculator. For faults left, fit "
                         "Goel-Okumoto or an S-shaped model.")
        return out
    t = np.array([float(t_end)])
    with ignore_warnings(), np.errstate(all="ignore"):
        expected_found = float(np.asarray(para.cif(t), dtype=float).ravel()[0])
        remaining = float(np.asarray(para.remaining_faults(t), dtype=float).ravel()[0])
        total = expected_found + remaining
        try:
            remaining_ci = _cb_pair(para.remaining_faults_cb(t, alpha_ci=1 - CI_LEVEL))
        except Exception:  # noqa: BLE001 - no likelihood (restored without data): no interval
            remaining_ci = None
        target_t = float(np.asarray(para.inv_cif(np.array([FAULT_SHARE * total])), dtype=float).ravel()[0])
    # The expected total can't be fewer than the faults already found: a Wald
    # interval on ``a`` (symmetric on the log) can reach below them, so its
    # lower end is raised to the number found (SWR-J08: 39.8 with 40 found).
    total_ci = cis.get("a")
    if total_ci is not None:
        found = out["found"]
        total_ci = [max(float(total_ci[0]), found), max(float(total_ci[1]), found)]
        out["total_floor"] = found
    out.update({
        "total": total, "total_ci": total_ci,
        "remaining": remaining, "remaining_ci": remaining_ci,
        "expected_found": expected_found,
        "share_found": expected_found / total if total > 0 else None,
    })
    to = {"share": FAULT_SHARE, "at": target_t if np.isfinite(target_t) else None, "ci": None}
    if to["at"] is not None:
        to["more"] = max(0.0, target_t - float(t_end))
        to["reached"] = target_t <= float(t_end)
        P = rf.param_draws(para)
        if P is not None:
            fitter = MODELS[model_id]["fitter"]
            times = np.full(P.shape[0], np.nan)
            with ignore_warnings(), np.errstate(all="ignore"):
                for d, row in enumerate(P):
                    try:
                        m = fitter.from_params(list(row))
                        times[d] = float(np.asarray(m.inv_cif(np.array([FAULT_SHARE * row[0]])),
                                                    dtype=float).ravel()[0])
                    except Exception:  # noqa: BLE001 - a draw outside the support
                        continue
            ok = times[np.isfinite(times)]
            if ok.size >= 0.9 * P.shape[0]:
                lo, hi = np.quantile(ok, [Q_LOW, Q_HIGH])
                to["ci"] = [float(lo), float(hi)]
                to["method"] = "parameter draws"
    out["to_share"] = to
    out["note"] = ("Wald bounds (delta method on the log, from the fit). With few faults found, or little of the "
                   "levelling off seen yet, the upper bound on the faults left is too low.")
    return out


def _exact_hpp(payload: dict, inputs: dict, params, n_events: int, n_systems: int, t_end: float) -> None:
    """A constant rate (HPP): the exact chi-square bounds on the rate, the MTBF and the demonstrated MTBF
    (backend.exact_exponential), in place of Wald's, which are optimistic with few failures."""
    from backend import exact_exponential as ee

    x = np.asarray(inputs["x"], dtype=float)
    c = np.asarray(inputs.get("c", np.zeros(x.size, dtype=int)), dtype=int)
    failures = x[c == 0]
    last_is_failure = bool(failures.size) and float(failures.max()) >= float(t_end)
    info = ee.process_data(n_events, float(params[0]) if np.size(params) else None, n_systems, last_is_failure)
    if info is None:
        return
    lo, hi = ee.rate_interval(info, 1 - CI_LEVEL)
    for p in payload["params"]:
        p["ci"] = [lo, hi]
    payload["rocof_ci"] = [lo, hi]
    payload["mtbf_ci"] = [1.0 / hi, 1.0 / lo if lo > 0 else None]
    demonstrated = payload.get("demonstrated_mtbf") or {"at": float(t_end), "mtbf": payload.get("mtbf")}
    payload["demonstrated_mtbf"] = {**demonstrated, "lower": ee.mttf_lower(info, 1 - DEMONSTRATED_LEVEL),
                                    "confidence": DEMONSTRATED_LEVEL, "method": "chi_square"}
    payload["bounds_method"] = "chi_square"
    payload["bounds_text"] = (
        f"Rate bounds: exact (chi-square) for a constant rate, {n_events} failure{'s' if n_events != 1 else ''} in "
        f"{info['T']:,.6g} of total time, "
        + ("failure-terminated (the record stops at the last failure: 2r degrees of freedom)"
           if info["terminated"] == ee.FAILURE else
           "time-terminated (observed past the last failure: 2r + 2 degrees of freedom on the lower MTBF bound)")
        + ": 90% two-sided intervals, and a 90% one-sided lower bound on the MTBF.")


def beyond_data(t: float, data_end) -> dict | None:
    """A time past the end of the data (``data_end``, the longest record the
    model was fitted to): ``{data_end, times, note}``, or None when ``t`` is
    inside the data or there is no data end (a model from parameters). A
    fitted trend says nothing about what happens after the last record, so an
    answer out there leans on the trend carrying on."""
    try:
        end = float(data_end)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(end) or end <= 0 or not np.isfinite(t) or t <= end:
        return None
    times = t / end
    return {"data_end": end, "times": times,
            "note": (f"This is {times:.1f}× the longest record in the data ({end:,.0f}). The data stop there, so "
                     "the answer assumes the fitted trend carries on unchanged past them.")}


def end_of_observation(inputs: dict) -> float:
    """The latest time any system was observed: its last event (or end-of-
    test row), or its observation window (``tr``) when that's later."""
    t = float(np.max(inputs["x"])) if np.size(inputs["x"]) else 0.0
    tr = inputs.get("tr")
    if tr is not None and np.size(tr):
        t = max(t, float(np.nanmax(tr)))
    for spans in (inputs.get("windows") or {}).values():  # a gapped fit (#65)
        t = max([t, *(float(b) for _, b in spans)])
    return t


def failure_count(inputs: dict) -> int:
    """The failures in the data: the rows that are failures (``c = 0``), each
    counting its ``n``. An end-of-record row (``c = 1``) says where a system's
    record ends; it isn't a failure, so it isn't counted."""
    x = np.asarray(inputs["x"])
    c = np.asarray(inputs.get("c", np.zeros(len(x), dtype=int)), dtype=int)
    n = np.asarray(inputs.get("n", np.ones(len(x), dtype=int)), dtype=int)
    # (c = 2: a count found at an inspection, the failures between it and the one before)
    return int(n[(c == 0) | (c == 2)].sum())


def _first(values) -> float | None:
    v = float(np.asarray(values, dtype=float).ravel()[0])
    return v if np.isfinite(v) else None


def _rates_at(model, t: float) -> tuple:
    """``(rocof, mtbf)``: the fitted intensity at ``t`` and its reciprocal,
    the instantaneous MTBF (``None`` where not finite and positive)."""
    if not t or t <= 0:
        return None, None
    try:
        with np.errstate(all="ignore"):
            rocof = _first(model.iif(np.array([float(t)])))
    except Exception:  # noqa: BLE001 - no intensity: no rates
        return None, None
    if rocof is None or rocof <= 0:
        return rocof, None
    return rocof, 1.0 / rocof


def _shape_ci(model_id: str, cis: dict) -> list | None:
    """The 90% interval on the power-law growth shape β (Crow-AMSAA's
    ``beta``, Duane's ``alpha``); None for HPP and Cox-Lewis."""
    if model_id not in ("crow_amsaa", "duane"):
        return None
    return cis.get(_GROWTH_PARAM[model_id]["param"])


def growth_verdict(model_id: str, params, cis: dict | None = None) -> tuple:
    """``(growth, basis)``: improving / stable / deteriorating, and why.

    With the growth parameter's 90% interval (a fit to data), the verdict is
    whether that interval excludes the no-trend value (β = 1 for a power law,
    a slope of 0 for Cox-Lewis): wholly above is deteriorating, wholly below
    improving, and an interval that includes it is "stable" — the data don't
    show a trend. A model built from known parameters has no interval, so the
    value itself decides. ``(None, None)`` for HPP (no trend by construction)."""
    g = _GROWTH_PARAM.get(model_id)
    if g is None:
        return None, None
    names = _param_names(model_id, len(params))
    if g["param"] not in names:
        return None, None
    value = float(params[names.index(g["param"])])
    null = g["no_trend"]
    ci = (cis or {}).get(g["param"])
    basis = {"parameter": g["param"], "symbol": g["symbol"], "what": g["what"], "estimate": value,
             "no_trend": null}
    if ci:
        lo, hi = float(ci[0]), float(ci[1])
        growth = "deteriorating" if lo > null else "improving" if hi < null else "stable"
        return growth, {**basis, "ci": [lo, hi], "level": CI_LEVEL, "rule": "interval"}
    if not np.isfinite(value):
        return None, None
    growth = "deteriorating" if value > null else "improving" if value < null else "stable"
    return growth, {**basis, "ci": None, "level": None, "rule": "value"}


def rate_bounds(model_id: str, model, t_end: float) -> dict:
    """Confidence bounds at the end of observation (#81): the 90% intervals on
    the ROCOF and the instantaneous MTBF, and the demonstrated MTBF's one-
    sided 90% lower bound ("demonstrated MTBF ≥ X at 90%").

    A Crow-AMSAA fit to a time-terminated test (every system observed from 0
    to the same end) or a failure-terminated test of one system gets Crow's
    exact bounds, as MIL-HDBK-189C tabulates; any other data, or another
    model, gets Wald (delta-method) bounds. ``bounds_method`` says which."""
    out = {"rocof_ci": None, "mtbf_ci": None, "demonstrated_mtbf": None, "bounds_method": None}
    if not t_end or t_end <= 0:
        return out
    t = np.array([float(t_end)])
    methods = ("crow", "wald") if model_id == "crow_amsaa" else ("wald",)
    # A Duane fit on SurPyval 0.26 takes its bounds from its Crow-AMSAA twin:
    # the same curve, with the right covariance (see duane_needs_twin).
    model = crow_twin(model) or model
    for method in methods:
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                mtbf_ci = np.asarray(model.mtbf_cb(t, alpha_ci=1 - CI_LEVEL, method=method), dtype=float).ravel()
                rocof_ci = np.asarray(model.iif_cb(t, alpha_ci=1 - CI_LEVEL, method=method), dtype=float).ravel()
                lower = _first(model.mtbf_cb(t, alpha_ci=1 - DEMONSTRATED_LEVEL, bound="lower", method=method))
        except Exception:  # noqa: BLE001 - Crow's bounds don't apply here (or no likelihood): next method
            continue
        point = _rates_at(model, t_end)[1]
        return {
            "rocof_ci": [float(rocof_ci[0]), float(rocof_ci[1])],
            "mtbf_ci": [float(mtbf_ci[0]), float(mtbf_ci[1])],
            "demonstrated_mtbf": {"at": float(t_end), "mtbf": point, "lower": lower,
                                  "confidence": DEMONSTRATED_LEVEL, "method": method},
            "bounds_method": method,
        }
    return out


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
        out.append(row)
    return out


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
        return None
    p = float(g.p_value)
    return {**base, "statistic": float(g.statistic), "p_value": p, "n_boot": int(g.n_boot),
            "adequate": bool(p >= 0.05)}


def system_residuals(model) -> list | None:
    """Each system's failures against the model's expectation over its own
    observation window — SurPyval's martingale residuals (observed minus
    expected) — most excess failures first, capped at the top 50: the
    systems failing more (or less) than the fleet model explains."""
    try:
        with ignore_warnings(), np.errstate(all="ignore"):
            res = np.asarray(model.residuals("martingale"), dtype=float)
        data = model.data
        items = list(data.item_ids)
    except Exception:  # noqa: BLE001 - no data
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


def param_intervals(model_id: str, model) -> dict:
    """``{name: [lower, upper]}``: the 90% confidence interval on each of a
    fit's parameters (SurPyval's Wald bounds from the observed information,
    kept inside each parameter's support). Only a maximum-likelihood fit to
    data has them: {} for a model built from its parameters or one restored
    without its data."""
    if model_id not in MODELS:
        return {}
    twin = crow_twin(model)
    if twin is not None:  # SurPyval 0.26's Duane intervals (see duane_needs_twin)
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                return _duane_intervals(twin)
        except Exception:  # noqa: BLE001 - fall back to SurPyval's own
            pass
    out = {}
    for name in getattr(model, "parameter_names", None) or []:
        try:
            with ignore_warnings(), np.errstate(all="ignore"):
                lo, hi = (float(v) for v in np.asarray(model.param_cb(name, alpha_ci=1 - CI_LEVEL), dtype=float))
        except Exception:  # noqa: BLE001 - no likelihood (from params / restored): no interval
            return {}
        if np.isfinite(lo) and np.isfinite(hi) and lo <= hi:
            out[name] = [lo, hi]
    return out


def _gof(model) -> list:
    out = []
    for attr, label in (("aic", "AIC"), ("bic", "BIC"), ("neg_ll", "Neg. log-likelihood")):
        v = getattr(model, attr, None)
        if callable(v):
            try:
                v = v()
            except Exception:
                v = None
        if v is not None and np.isfinite(float(v)):
            out.append({"id": attr, "label": label, "value": float(v)})
    return out


def fit_from_params(model_id: str, params: list, horizon: float, unit: str = "") -> tuple:
    """Build a recurrent model from known parameters — no data. ``params`` is an
    ordered list of ``{name, value}`` (Crow-AMSAA / Duane: alpha, beta).
    ``horizon`` sets the time range for the fitted MCF curve and the point at
    which ROCOF/MTBF are reported. Returns ``(payload, cache_id)``. The observed
    MCF step, confidence band, and trend test need data, so are omitted."""
    if model_id not in MODELS:
        raise FitError(f"Unknown model '{model_id}'. Choose one of: {', '.join(MODEL_CHOICES)}.")
    fitter = MODELS[model_id]["fitter"]
    if model_id not in FROM_PARAMS_MODELS or not hasattr(fitter, "from_params"):
        raise FitError(f"“{MODELS[model_id]['name']}” can't be built from parameters: fit it to event data.")
    values = [float(p["value"]) for p in (params or []) if p.get("value") is not None]
    if len(values) < 2:
        raise FitError("Provide both parameters (alpha and beta).")
    try:
        horizon = float(horizon)
    except (TypeError, ValueError):
        raise FitError("Horizon must be a number.")
    if horizon <= 0:
        raise FitError("Horizon must be a positive time.")
    # The form always takes Crow-AMSAA-style (alpha = scale, beta = shape).
    # Duane's own parameters are (shape, b) with b = scale^(-shape).
    native = values
    if model_id == "duane":
        scale, shape = values[0], values[1]
        if scale <= 0 or shape <= 0:
            raise FitError("Both parameters must be positive.")
        native = [shape, scale ** (-shape)]
    try:
        para = fitter.from_params(native, unit=surpyval_unit(unit))
    except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
        raise FitError(str(exc)) from exc
    return _params_payload(para, model_id, native, horizon, unit), store_live(para)


def _params_payload(para, model_id: str, values: list, horizon: float, unit: str) -> dict:
    grid = np.linspace(0.0, horizon, 200)
    with np.errstate(all="ignore"):
        fitted = np.asarray(para.mcf(grid), dtype=float)
    beta, _ = _power_law(model_id, values)
    # The ROCOF/MTBF at the horizon. Known parameters have no interval, so
    # the growth verdict is β against 1 itself.
    rocof, mtbf = _rates_at(para, horizon)
    growth, growth_basis = growth_verdict(model_id, values)
    payload = {
        "kind": "recurrent",
        "ci_level": CI_LEVEL,  # every interval and band, two-sided; one saved before has none (95%)
        "unit": canonical_unit(unit),
        "n_systems": None,
        "n_events": None,
        "model": {"id": model_id, "name": MODELS[model_id]["name"]},
        "params": [{"name": n, "value": float(v)} for n, v in zip(_param_names(model_id, len(values)), values)],
        "beta": beta,
        "beta_ci": None,
        "growth": growth,
        "growth_basis": growth_basis,
        "rocof": rocof,
        "mtbf": mtbf,
        "mcf": {"observed": None, "fitted": {"x": grid.tolist(), "mcf": fitted.tolist()}},
        "trend": None,
        "trend_tests": [],  # trend tests, bounds and goodness of fit need event data
        "gof": [],  # no likelihood for a params-built model
        "from_params": True,
        "horizon": horizon,
    }
    return _json_safe(payload)


def predict(model, horizon: float) -> dict:
    """Expected cumulative failures by ``horizon`` from a fitted model (an
    imperfect-repair model's by simulation, with a fixed seed)."""
    if _is_regression(model):
        raise FitError("This model's failure rate depends on each system's covariates: read the expected "
                       "failures off its chart for the average system, or per level.")
    with np.errstate(all="ignore"):
        x = np.array([float(horizon)])
        values = model.mcf(x, random_state=0) if _is_renewal(model) else model.mcf(x)
        expected = float(np.asarray(values, dtype=float).ravel()[0])
    return _json_safe({"horizon": float(horizon), "expected_events": expected})


# ---------------------------------------------------------------------------
# Reliability growth projection (AMSAA-Crow / Crow extended; #232)
# ---------------------------------------------------------------------------
#
# SurPyval 0.23's ``CrowAMSAA.projection``: the MTBF once the fixes found in
# a growth test are put in. Each failure carries a failure-mode label; BD
# modes (keys of ``fef``) are fixed after the test with a fix-effectiveness
# factor, BC modes (``bc``) were fixed during it, every other mode is an A
# mode (not fixed). Exact, closed form, fast: no simulation, no job.

DEFAULT_FEF = 0.7  # MIL-HDBK-189C's typical fix effectiveness
_MAX_MODES = 500


def _mode_label(value) -> str | None:
    """A failure-mode cell as a label: trimmed text, or None when blank."""
    if value is None:
        return None
    if isinstance(value, float):
        if not np.isfinite(value):
            return None
        if value.is_integer():
            value = int(value)  # a numeric mode column reads "3", not "3.0"
    label = str(value).strip()
    return label or None


def projection_inputs(df: pd.DataFrame, mapping: dict, test_end=None) -> dict:
    """``{x, i, c, modes}`` for :meth:`CrowAMSAA.projection` from the event
    data: one row per failure (``n`` expanded), plus each system's
    end-of-test row (``c = 1``). The end of the test comes from the data's
    own ``c = 1`` rows, else its observation window (``tr``), else
    ``test_end`` — the time every system's test stopped."""
    df, mapping = one_stream(df, mapping)
    for key in ("i", "x", "mode"):
        col = mapping.get(key)
        if not col:
            raise FitError("Map the failure-mode column to project growth." if key == "mode"
                           else f"Column mapping is missing '{key}'.")
        if col not in df.columns:
            raise FitError(f"Column '{col}' is not in the dataset.")
    x = pd.to_numeric(df[mapping["x"]], errors="coerce")
    keep = x.notna() & df[mapping["i"]].notna()
    if not keep.any():
        raise FitError("No usable rows: event time must be numeric.")
    x = x[keep].to_numpy(dtype=float)
    i = df[mapping["i"]][keep].astype(str).to_numpy()
    modes = [_mode_label(v) for v in df[mapping["mode"]][keep].tolist()]

    def _numeric(key, fill):
        col = mapping.get(key)
        if not col or col not in df.columns:
            return None
        return np.nan_to_num(pd.to_numeric(df[col], errors="coerce")[keep].to_numpy(dtype=float), nan=fill)

    c = None
    if mapping.get("c") and mapping["c"] in df.columns:
        c = np.nan_to_num(censor_flags(df, mapping["c"])[keep].to_numpy(dtype=float), nan=0.0)
    c = np.zeros(x.size, dtype=int) if c is None else c.astype(int)
    if np.any((c != 0) & (c != 1)):
        raise FitError("A growth projection takes failures (c = 0) and each system's end of test (c = 1) only; "
                       "left- or interval-censored rows can't be used.")
    tl = _numeric("tl", 0.0)
    if tl is not None and np.any(tl != 0):
        raise FitError("A growth projection needs every system tested from time 0 (no delayed entry).")
    n = _numeric("n", 1.0)
    if n is not None:
        reps = np.maximum(n, 1).astype(int)
        x, i, c = np.repeat(x, reps), np.repeat(i, reps), np.repeat(c, reps)
        modes = [m for m, k in zip(modes, reps) for _ in range(k)]

    # Each system's end of test: its own c = 1 row, else its window (tr),
    # else the test_end given.
    tr = _numeric("tr", np.nan)
    if tr is None:
        tr = _numeric("t", np.nan)
    ends: dict = {}
    if tr is not None and not np.all(np.isnan(tr)):
        tr_full = np.repeat(tr, reps) if n is not None else tr
        for sys_id, t in zip(i, tr_full):
            if np.isfinite(t):
                ends[sys_id] = max(ends.get(sys_id, 0.0), float(t))
    if test_end is not None:
        test_end = _positive(test_end, "The end of the test")
    # Each system's own end: its c = 1 row, else its window, else the test end.
    for sys_id, t in zip(i[c == 1], x[c == 1]):
        ends[sys_id] = max(ends.get(sys_id, 0.0), float(t))
    systems = list(dict.fromkeys(i.tolist()))
    for sys_id in systems:
        if sys_id not in ends and test_end is not None:
            ends[sys_id] = test_end
    cut = None
    known = [ends[s] for s in systems if s in ends]
    if len(known) == len(systems) and known and (len(set(known)) > 1 or (test_end is not None
                                                                          and set(known) != {test_end})):
        # Staggered ends (a field trial): a growth projection needs every
        # system on test over the same (0, T]. Cut each at a common T — the
        # one typed, else the earliest end — leaving out later failures and
        # any system whose record stops before T, and say so.
        T = test_end if test_end is not None else min(known)
        keep_sys = {s for s in systems if ends[s] >= T}
        if not keep_sys:
            raise FitError(f"No system's record reaches {T:g}: choose an end of test no later than "
                           f"{max(known):g}.")
        events = (c == 0) & np.isin(i, list(keep_sys))
        dropped = int(((c == 0) & np.isin(i, list(keep_sys)) & (x > T)).sum())
        events &= x <= T
        excluded = sorted(set(systems) - keep_sys)
        lost = int(((c == 0) & np.isin(i, excluded)).sum())
        x, i = x[events], i[events]
        modes = [m for m, e in zip(modes, events) if e]
        order = [s for s in systems if s in keep_sys]
        x = np.concatenate([x, np.full(len(order), T)])
        i = np.concatenate([i, np.asarray(order, dtype=i.dtype if i.size else object)])
        c = np.concatenate([np.zeros(int(events.sum()), dtype=int), np.ones(len(order), dtype=int)])
        modes = modes + [None] * len(order)
        cut = {"T": float(T), "chosen": test_end is not None, "dropped_failures": dropped,
               "excluded_systems": excluded, "excluded_failures": lost, "systems": len(order)}
    else:
        closed = set(i[c == 1].tolist())
        extra = []
        for sys_id in systems:
            if sys_id in closed:
                continue
            end = ends.get(sys_id, test_end)
            if end is not None:
                extra.append((end, sys_id))
        if extra:
            x = np.concatenate([x, [e for e, _ in extra]])
            i = np.concatenate([i, [s for _, s in extra]])
            c = np.concatenate([c, np.ones(len(extra), dtype=int)])
            modes = modes + [None] * len(extra)
    if len(set(m for m, cc in zip(modes, c) if cc == 0 and m is not None)) > _MAX_MODES:
        raise FitError(f"More than {_MAX_MODES} distinct failure modes; group them first.")
    return {"x": x, "i": i, "c": c, "modes": modes, "cut": cut}


def failure_modes(df: pd.DataFrame, mapping: dict) -> list[dict]:
    """``[{label, failures, first}]``: each failure mode in the data, its
    number of failures and its first occurrence, most failures first.
    Failures with no label are counted under ``label: None``."""
    ins = projection_inputs(df, mapping)
    events = ins["c"] == 0
    rows: dict = {}
    for t, m in zip(ins["x"][events], np.asarray(ins["modes"], dtype=object)[events]):
        row = rows.setdefault(m, {"label": m, "failures": 0, "first": float(t)})
        row["failures"] += 1
        row["first"] = min(row["first"], float(t))
    return _json_safe(sorted(rows.values(), key=lambda r: (-r["failures"], r["first"])))


def clean_projection_settings(fef, bc=None) -> tuple[dict, list]:
    """``(fef, bc)`` validated: ``fef`` a {mode: factor in [0, 1]} dict,
    ``bc`` a list of mode labels, no mode in both."""
    if fef is None:
        fef = {}
    if not isinstance(fef, dict):
        raise FitError("fef must map each BD mode to its fix-effectiveness factor, e.g. {\"seal\": 0.7}.")
    clean_fef = {}
    for label, value in fef.items():
        key = _mode_label(label)
        if key is None:
            raise FitError("A BD mode needs a label.")
        try:
            d = float(value)
        except (TypeError, ValueError):
            raise FitError(f"Mode “{key}”: the fix-effectiveness factor must be a number from 0 to 1.")
        if not (np.isfinite(d) and 0.0 <= d <= 1.0):
            raise FitError(f"Mode “{key}”: the fix-effectiveness factor must be from 0 to 1 (got {value}).")
        clean_fef[key] = d
    if bc is None:
        bc = []
    if isinstance(bc, str) or not isinstance(bc, (list, tuple)):
        raise FitError("bc must be a list of the modes fixed during the test.")
    clean_bc = list(dict.fromkeys(k for k in (_mode_label(b) for b in bc) if k is not None))
    both = sorted(set(clean_fef) & set(clean_bc))
    if both:
        raise FitError(f"A mode is either fixed during the test (BC) or after it (BD), not both: {', '.join(both)}.")
    return clean_fef, clean_bc


_SHORT_NAMES = {"crow_amsaa": "Crow-AMSAA", "duane": "Duane", "hpp": "HPP", "cox_lewis": "Cox-Lewis"}


def projection_basis(saved_model: str | None = None) -> dict:
    """What a growth projection was computed with (#232). The projection is
    always a Crow-AMSAA fit to the event data; when it comes from a saved
    model of another kind (Duane, HPP) it says so, plainly:
    ``{projected_with, saved_model, basis_note}``."""
    out = {"projected_with": "crow_amsaa", "saved_model": saved_model or None, "basis_note": None}
    if saved_model and saved_model != "crow_amsaa":
        name = _SHORT_NAMES.get(saved_model) or MODELS.get(saved_model, {}).get("name") or str(saved_model)
        out["basis_note"] = f"Projected with a Crow-AMSAA fit to the same data (your saved model is {name})."
    return out


def growth_projection(df: pd.DataFrame, mapping: dict, fef, bc=None, test_end=None, unit: str = "",
                      saved_model: str | None = None) -> dict:
    """The AMSAA-Crow growth projection of a test's event data: the
    demonstrated, projected and growth-potential intensity and MTBF (of one
    system), each failure mode's share, and h(T). ``saved_model`` is the
    kind of the saved model the data came from, if any: a projection from a
    Duane or HPP model is still a Crow-AMSAA fit, and says so."""
    fef, bc = clean_projection_settings(fef, bc)
    ins = projection_inputs(df, mapping, test_end=test_end)
    return {**projection_payload(ins, fef, bc, unit=unit, test_end=test_end), **projection_basis(saved_model)}


def projection_payload(ins: dict, fef: dict, bc: list, unit: str = "", test_end=None) -> dict:
    """:func:`growth_projection` from ready inputs ``{x, i, c, modes}``."""
    events = np.asarray(ins["c"]) == 0
    missing = int(sum(1 for m, e in zip(ins["modes"], events) if e and m is None))
    if missing:
        raise FitError(f"{missing} failure{'s have' if missing != 1 else ' has'} no failure mode. Every failure "
                       "needs one to project growth.")
    seen = set(m for m, e in zip(ins["modes"], events) if e)
    unknown = sorted((set(fef) | set(bc)) - seen)
    if unknown:
        raise FitError(f"No failures of {', '.join(map(repr, unknown))} in the data: only modes seen in the test "
                       "can be classified.")
    try:
        with ignore_warnings(RuntimeWarning), np.errstate(all="ignore"):
            gp = CrowAMSAA.projection(ins["x"], np.asarray(ins["modes"], dtype=object), fef,
                                      i=ins["i"], c=ins["c"], bc=bc or None)
    except ValueError as exc:
        msg = str(exc)
        if "time-terminated" in msg:
            msg = ("A growth projection needs a time-terminated test: every system run from 0 to an end of test. "
                   "Map each system's End of record column or type the end of the test.")
        raise FitError(msg) from exc

    total = gp.systems * gp.T
    kind_of = {m: ("BD" if m in fef else "BC" if m in bc else "A") for m in seen}
    counts: dict = {}
    first: dict = {}
    for t, m in zip(np.asarray(ins["x"])[events], np.asarray(ins["modes"], dtype=object)[events]):
        counts[m] = counts.get(m, 0) + 1
        first[m] = min(first.get(m, np.inf), float(t))
    table = gp.modes
    modes = []
    for m in seen:
        row = {"label": m, "kind": kind_of[m], "failures": counts[m], "first": first[m],
               "intensity": counts[m] / total}
        if m in fef:
            row["fef"] = float(table.loc[m, "fef"])
            row["projected"] = float(table.loc[m, "projected"])
            row["removed"] = row["intensity"] - row["projected"]
        modes.append(row)
    modes.sort(key=lambda r: (-r["failures"], r["first"], str(r["label"])))

    bd_total = float(table["intensity"].sum()) if len(table) else 0.0
    unseen = gp.projected_intensity - gp.growth_potential_intensity
    return _json_safe({
        "T": gp.T,
        "systems": gp.systems,
        "total_time": total,
        "unit": canonical_unit(unit),
        "failures": dict(gp.failures),
        "n_bd_modes": int(len(table)),
        "demonstrated": {"intensity": gp.demonstrated_intensity, "mtbf": gp.demonstrated_mtbf},
        "projected": {"intensity": gp.projected_intensity, "mtbf": gp.projected_mtbf},
        "growth_potential": {"intensity": gp.growth_potential_intensity, "mtbf": gp.growth_potential_mtbf},
        "demonstrated_basis": "crow_amsaa" if gp.failures.get("BC") else "average",
        "mean_fef": gp.mean_fef,
        "beta_bd": gp.beta,
        "new_mode_intensity": gp.new_mode_intensity,
        # The projected intensity's parts: what isn't fixed (A and BC modes, as
        # demonstrated), what the BD fixes leave, and the new BD modes still
        # expected (mean FEF × h(T)).
        "components": {
            "unfixed": gp.demonstrated_intensity - bd_total,
            "bd_residual": float(table["projected"].sum()) if len(table) else 0.0,
            "unseen_bd": unseen,
        },
        "modes": modes,
        "fef": fef,
        "bc": bc,
        "test_end": float(test_end) if test_end is not None else None,
        "common_end": _cut_words(ins.get("cut"), unit),
        "model": {"alpha": float(gp.model.params[0]), "beta": float(gp.model.params[1])},
    })


def _cut_words(cut: dict | None, unit: str = "") -> dict | None:
    """The common end of test a staggered trial was cut to, in words."""
    if not cut:
        return None
    u = f" {canonical_unit(unit).lower()}" if unit else ""
    how = "the end of test you gave" if cut["chosen"] else "the earliest end of record"
    text = f"Every system is taken to {cut['T']:,.6g}{u}, {how}, so all were on test for the same time"
    parts = []
    if cut["dropped_failures"]:
        k = cut["dropped_failures"]
        parts.append(f"{k} later failure{'s' if k != 1 else ''} left out")
    if cut["excluded_systems"]:
        k = len(cut["excluded_systems"])
        parts.append(f"{k} system{'s' if k != 1 else ''} whose record stops earlier left out "
                     f"({cut['excluded_failures']} failures)")
    text += (": " + "; ".join(parts) + "." if parts else ".")
    if not cut["chosen"]:
        text += " Type an end of test to choose another."
    return {**cut, "text": text}


# ---------------------------------------------------------------------------
# A system's next failure under a Poisson-process model (#235)
# ---------------------------------------------------------------------------

def next_failure(model, age, within=None, quantiles=None) -> dict:
    """The next failure of a repairable system at ``age`` under a Poisson-
    process (minimal repair) model, in closed form: the chance it fails
    within ``t`` more is ``1 − exp(−(Λ(age + t) − Λ(age)))``, the ``q``
    quantile of the time to it ``Λ⁻¹(Λ(age) − ln(1 − q)) − age``, and its mean
    ``∫ exp(−(Λ(age + t) − Λ(age))) dt``."""
    from scipy.integrate import quad

    if _is_renewal(model):
        from backend import recurrent_models as extra

        out = extra.renewal_next_failure(model, age, within=within, quantiles=quantiles)
        out["level"] = NEXT_FAILURE_LEVEL
        out["bounds_note"] = _renewal_next_failure_bounds(model, out["age"], out["within"], out["quantiles"])
        return _json_safe(out)
    age = float(age)
    if not np.isfinite(age) or age < 0:
        raise FitError("The age must be zero or a positive time.")
    within = [float(w) for w in (within or [])]
    if any(not np.isfinite(w) or w <= 0 for w in within):
        raise FitError("Each 'within' time must be a positive time ahead.")
    quantiles = [0.1, 0.5, 0.9] if quantiles is None else [float(q) for q in quantiles]
    if any(not 0 < q < 1 for q in quantiles):
        raise FitError("Quantiles must be between 0 and 1 (e.g. 0.5 for the median).")
    model = _as_cif_model(model)
    with np.errstate(all="ignore"):
        lam_a = _cif_at(model, age)
        rocof = float(np.asarray(model.iif(np.array([age])), dtype=float).ravel()[0]) if age > 0 else None

        def ahead(t):
            return _cif_at(model, age + t) - lam_a

        rows = []
        for w in within:
            mu = ahead(w)
            rows.append({"time_ahead": w, "prob_failure": float(-np.expm1(-mu)), "expected_failures": mu})
        qs = []
        targets = np.array([lam_a - np.log1p(-q) for q in quantiles])
        times = np.asarray(model.inv_cif(targets), dtype=float) - age
        for q, t in zip(quantiles, times):
            qs.append({"q": q, "time_ahead": float(t), "age_at": float(t + age)})
        with ignore_warnings():
            mean, _ = quad(lambda t: np.exp(-ahead(t)), 0.0, np.inf, limit=200)
    bounds_note = _next_failure_bounds(model, age, rows, qs)
    return _json_safe({
        "age": age,
        "rocof": rocof,
        "instantaneous_mtbf": (1.0 / rocof) if rocof else None,
        "mean_time_to_next_failure": float(mean),
        "quantiles": qs,
        "within": rows,
        "level": NEXT_FAILURE_LEVEL,
        "bounds_note": bounds_note,
        "assumption": ("Minimal repair: each failure is repaired to the state just before it, so the system's "
                       "failures follow the model's Poisson process from its current age."),
    })


#: The level of the next-failure bounds: one-sided, on the safe side (an
#: upper bound on the chance of a failure, a lower bound on the time to it),
#: as backend.levels has it for a probability of failure and a life.
NEXT_FAILURE_LEVEL = 0.90


def _next_failure_bounds(model, age: float, rows: list, qs: list) -> str:
    """Add the fit's uncertainty to a minimal-repair next failure, in place:
    each ``within`` row's 90% one-sided upper bound on the chance of a
    failure (``prob_failure_upper``) and each quantile's 90% one-sided lower
    bound on the time to it (``time_ahead_lower``). From the same parameter
    draws the Calculator's window range uses (normal on the log scale for a
    positive parameter, from the fit's covariance; a fixed seed, so a repeat
    reads the same): the chance and the time are worked out under each draw
    and the bound is their 90th or 10th percentile. Returns the note the
    result states; a model with no covariance (built from parameters) gets
    no bounds and says why."""
    from backend import recurrent_forecast as rf

    src = rf._same_curve(model)
    model_id = rf.nhpp_id(src)
    P = rf.param_draws(src) if model_id else None
    if P is None:
        return "No bounds: this model has no fit uncertainty (it was built from parameters)."
    fitter = MODELS[model_id]["fitter"]
    hi_q, lo_q = NEXT_FAILURE_LEVEL, 1.0 - NEXT_FAILURE_LEVEL
    probs = np.full((P.shape[0], len(rows)), np.nan)
    times = np.full((P.shape[0], len(qs)), np.nan)
    ahead = np.array([r["time_ahead"] for r in rows], dtype=float)
    targets = np.array([-np.log1p(-q["q"]) for q in qs], dtype=float)
    with ignore_warnings(), np.errstate(all="ignore"):
        for d, row in enumerate(P):
            m = fitter.from_params(list(row))
            lam_a = _cif_at(m, age)
            if ahead.size:
                lam = np.asarray(m.cif(age + ahead), dtype=float).ravel()
                probs[d] = -np.expm1(-(lam - lam_a))
            if targets.size:
                times[d] = np.asarray(m.inv_cif(lam_a + targets), dtype=float).ravel() - age
    for k, r in enumerate(rows):
        v = probs[:, k]
        v = v[np.isfinite(v)]
        r["prob_failure_upper"] = float(np.quantile(v, hi_q)) if v.size else None
    for k, q in enumerate(qs):
        v = times[:, k]
        v = v[np.isfinite(v)]
        q["time_ahead_lower"] = max(0.0, float(np.quantile(v, lo_q))) if v.size else None
    return ("90% one-sided bounds on the safe side (an upper bound on the chance of a failure, a lower bound on the "
            f"time to it), from {P.shape[0]:,} draws of the fitted parameters.")



def _renewal_next_failure_bounds(model, age: float, rows: list, qs: list) -> str:
    """Add the fit's uncertainty to an imperfect-repair (or renewal) model's next failure, in place,
    as :func:`_next_failure_bounds` does for minimal repair: each ``within`` row's 90% one-sided upper
    bound on the chance of a failure and each quantile's 90% one-sided lower bound on the time to it.

    The answer is for a system that has run ``age`` since new (or since its last renewal) with no
    failure since, so no repair has happened yet and the repair parameter (Kijima q, ARA/ARI rho, G1 q)
    doesn't enter: the next failure depends on the life parameters alone. They are drawn from their
    block of the fit's covariance, which carries their correlation with the repair parameter (normal on
    the log scale for a positive parameter, the same 2,000 draws and fixed seed as the minimal-repair
    bounds), the chance and the time worked out under each draw, and the bound is their 90th or 10th
    percentile. Returns the note the result states; a model with no covariance gets no bounds."""
    from backend import recurrent_forecast as rf

    cov = model_covariance(model)
    p = np.asarray(model.params, dtype=float)
    none = "No bounds: this model has no fit uncertainty (it was built from parameters)."
    if cov is None or cov.shape != (p.size, p.size) or p.size < 2:
        return none
    life, sub = p[1:], cov[1:, 1:]  # the repair parameter leads
    if not np.all(np.isfinite(sub)) or not np.all(np.diag(sub) > 0):
        return none
    logs = life > 0
    J = np.where(logs, 1.0 / np.where(logs, life, 1.0), 1.0)
    sub = sub * np.outer(J, J)
    centre = np.where(logs, np.log(np.where(logs, life, 1.0)), life)
    try:
        z = rf._rng().multivariate_normal(centre, (sub + sub.T) / 2.0, size=rf.DRAWS, check_valid="raise",
                                          method="eigh")
    except (ValueError, np.linalg.LinAlgError):
        return "No bounds: the fit's covariance can't be sampled (it isn't positive definite)."
    draws = np.where(logs, np.exp(z), z)
    spec = model.to_dict()
    ahead = np.array([r["time_ahead"] for r in rows], dtype=float)
    targets = np.array([1.0 - q["q"] for q in qs], dtype=float)  # the survival each quantile is reached at
    probs = np.full((draws.shape[0], ahead.size), np.nan)
    times = np.full((draws.shape[0], targets.size), np.nan)
    horizon = max(float(age), 1.0)
    with ignore_warnings(), np.errstate(all="ignore"):
        for d, row in enumerate(draws):
            try:
                m = type(model).from_dict({**spec, "params": [float(v) for v in row]})
                if ahead.size:
                    sf = np.asarray(m.next_failure_sf(ahead, age=[age]), dtype=float).reshape(-1)
                    probs[d] = 1.0 - sf
                if targets.size:
                    h = horizon
                    for _ in range(40):
                        grid = np.linspace(0.0, h, 2000)
                        sf = np.asarray(m.next_failure_sf(grid, age=[age]), dtype=float).reshape(-1)
                        if sf[-1] < 1e-4:
                            break
                        h *= 2.0
                    if np.all(np.isfinite(sf)):
                        times[d] = np.interp(targets, sf[::-1], grid[::-1])
            except Exception:  # noqa: BLE001 - a draw the model can't take is left out
                continue
    hi_q, lo_q = NEXT_FAILURE_LEVEL, 1.0 - NEXT_FAILURE_LEVEL
    for k, r in enumerate(rows):
        v = probs[:, k]
        v = v[np.isfinite(v)]
        r["prob_failure_upper"] = float(np.quantile(v, hi_q)) if v.size else None
    for k, q in enumerate(qs):
        v = times[:, k]
        v = v[np.isfinite(v)]
        q["time_ahead_lower"] = max(0.0, float(np.quantile(v, lo_q))) if v.size else None
    return ("90% one-sided bounds on the safe side (an upper bound on the chance of a failure, a lower bound on the "
            f"time to it), from {draws.shape[0]:,} draws of the fitted life parameters. With no repair since that "
            "age, the repair parameter doesn't change the next failure, so only the life parameters' uncertainty "
            "enters.")

# ---------------------------------------------------------------------------
# Optimal overhaul interval (Barlow–Hunter minimal repair + overhaul)
# ---------------------------------------------------------------------------

_OVERHAUL_GRID_POINTS = 200


def _as_cif_model(model_or_params):
    """A model exposing ``cif(t)`` from either a live surpyval recurrence model
    or a ``{"model_id", "params"}`` spec (params as floats or ``{name, value}``)."""
    fam = live_family(model_or_params)
    if fam != "nhpp" and not isinstance(model_or_params, dict):
        raise FitError(MINIMAL_REPAIR_ONLY.format(what="This", why=_FAMILY_WHY[fam]))
    if hasattr(model_or_params, "cif"):
        return model_or_params
    if isinstance(model_or_params, dict):
        model_id = model_or_params.get("model_id") or "crow_amsaa"
        if model_id not in MODELS:
            raise FitError(f"Unknown model '{model_id}'.")
        values = [float(p["value"]) if isinstance(p, dict) else float(p) for p in model_or_params.get("params") or []]
        fitter = MODELS[model_id]["fitter"]
        if not hasattr(fitter, "from_params"):
            raise FitError(f"“{MODELS[model_id]['name']}” can't be built from parameters.")
        try:
            return fitter.from_params(values)
        except Exception as exc:  # noqa: BLE001 - surface SurPyval's message
            raise FitError(str(exc)) from exc
    raise FitError("Model must be a fitted recurrence model or a parameter spec.")


FALLING_ONLY = ("{name}'s failure rate doesn't rise with age (it falls as faults are found and fixed), so an "
                "overhaul never pays: there's nothing to time. Overhauls need a model whose rate rises, such as "
                "Crow-AMSAA with β above 1.")


def refuse_falling(model) -> None:
    """A software growth or fault-count model can't be overhauled (planning #1068: their rate falls, or
    rises only briefly at the start of testing); said in words rather than an empty optimum."""
    from backend import recurrent_forecast as rf

    kind = rf.nhpp_id(model)
    name = getattr(getattr(model, "dist", None), "name", None)
    if kind in SOFTWARE_GROWTH or name in ("Jelinski-Moranda", "Littlewood-Verrall"):
        raise FitError(FALLING_ONLY.format(name=MODELS[kind]["name"] if kind in MODELS else name))


def _positive(value, label: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FitError(f"{label} must be a number.")
    if not np.isfinite(v) or v <= 0:
        raise FitError(f"{label} must be a positive number.")
    return v


def _cif_at(model, t: float) -> float:
    return float(np.asarray(model.cif(np.array([float(t)])), dtype=float).ravel()[0])


def _is_log_linear(model) -> bool:
    """A Cox-Lewis (log-linear intensity) model."""
    return getattr(getattr(model, "dist", None), "name", None) == "Cox-Lewis"


def _growth_exponent(model) -> float:
    """Local log–log slope of the cumulative intensity, d ln Λ / d ln t, taken
    where Λ ≈ 1. For the power-law models Reliafy fits (Crow-AMSAA, Duane, HPP)
    this is the constant shape β (1 for HPP) whatever the parameterisation."""
    t_ref = 1.0
    inv = getattr(model, "inv_cif", None)
    if callable(inv):
        try:
            with np.errstate(all="ignore"):
                tr = float(np.asarray(inv(np.array([1.0])), dtype=float).ravel()[0])
            if np.isfinite(tr) and tr > 0:
                t_ref = tr
        except Exception:  # noqa: BLE001 - fall back to t = 1
            pass
    with np.errstate(all="ignore"):
        a, b = _cif_at(model, t_ref), _cif_at(model, 2.0 * t_ref)
    if not (np.isfinite(a) and np.isfinite(b) and a > 0 and b > 0):
        return float("nan"), t_ref
    return float(np.log(b / a) / np.log(2.0)), t_ref


def optimal_overhaul(model_or_params, cost_repair, cost_overhaul, t_max=None, horizon=None,
                     data_end=None) -> dict:
    """Optimal overhaul interval for a repairable system under minimal repair.

    Between overhauls each failure is minimally repaired (cost ``cost_repair``,
    "as bad as old"); an overhaul (cost ``cost_overhaul``) restores the system
    to as-good-as-new. Overhauling every ``T`` makes each cycle a renewal cycle,
    so the long-run cost rate is ``g(T) = (cr·Λ(T) + co) / T`` with ``Λ`` the
    model's cumulative intensity. RePyability's ``Repairable`` minimises it.

    A finite optimum exists only when the system deteriorates (Λ grows
    super-linearly, β > 1); otherwise ``g`` keeps falling as ``T`` grows and
    ``optimal`` is ``None`` with a ``reason``.

    "Never overhaul" has no finite long-run rate when β > 1 — the repair rate
    grows without bound, so ``g(T) → ∞``. It is reported instead as the
    repairs-only cost rate ``cr·Λ(H)/H`` averaged over a horizon ``H``
    (``horizon`` if given, else the curve's end ``t_max``, default 3·T*).
    For β < 1 its limit is 0; for an HPP it is ``cr·λ``.
    """
    from repyability.repairable import Repairable

    cr = _positive(cost_repair, "Repair cost")
    co = _positive(cost_overhaul, "Overhaul cost")
    if co <= cr:
        # The maths only needs co > 0, but RePyability's minimal-repair policy
        # requires co > cr: if an overhaul costs no more than a repair you'd
        # simply overhaul at every failure rather than repair.
        raise FitError("Overhaul cost must be greater than the repair cost (otherwise just overhaul at every failure).")
    t_max = _positive(t_max, "Chart horizon") if t_max is not None else None
    horizon = _positive(horizon, "Horizon") if horizon is not None else None

    model = _as_cif_model(model_or_params)
    refuse_falling(model)
    shape, t_ref = _growth_exponent(model)
    base = {"cost_repair": cr, "cost_overhaul": co, "shape": shape}

    def _none(reason: str, limit):
        return _json_safe({**base, "optimal": None, "reason": reason,
                           "never_overhaul": {"limit_cost_rate": limit}})

    if _is_log_linear(model):
        # Cox-Lewis, λ(t) = exp(α + β·t): no constant shape. Its slope β decides —
        # rising intensity (β > 0) always has a finite optimum.
        slope = float(np.asarray(model.params, dtype=float)[1])
        base = {**base, "shape": None, "log_linear_slope": slope}
        if not np.isfinite(slope):
            return _none("The model's slope can't be evaluated, so no overhaul interval can be computed.", None)
        if slope < -1e-12:
            return _none(
                f"The failure intensity is decreasing (log-linear slope β = {slope:.3g} < 0): failures get rarer "
                "with age, so an overhaul never pays — the cost rate keeps falling the longer you run between "
                "overhauls.", 0.0)
        if slope <= 1e-12:
            return _none(
                "The failure intensity is constant (slope β = 0): an overhaul doesn't lower the failure rate, so it "
                "only adds cost. Repair on failure; don't overhaul.", cr * _cif_at(model, t_ref) / t_ref)
    elif not np.isfinite(shape):
        return _none("The model's cumulative intensity can't be evaluated, so no overhaul interval can be computed.", None)
    elif shape < 1.0 - 1e-6:
        return _none(
            f"The failure intensity is decreasing (β = {shape:.3g} < 1): failures get rarer with age, so an "
            "overhaul never pays — the cost rate keeps falling the longer you run between overhauls.", 0.0)
    elif shape <= 1.0 + 1e-6:
        return _none(
            "The failure intensity is constant (β = 1, e.g. HPP): an overhaul doesn't lower the failure rate, "
            "so it only adds cost. Repair on failure; don't overhaul.", cr * _cif_at(model, t_ref) / t_ref)

    rep = Repairable(model)
    rep.set_repair_and_overhaul_costs(cr, co)
    with np.errstate(all="ignore"):  # the search can overflow a log-linear Λ far out
        policy = rep.optimal_overhaul_policy()
    t_star = float(policy.interval)
    if not np.isfinite(t_star) or t_star <= 0:
        return _none("Overhauling never pays for this model: the cost rate keeps falling the longer you run.",
                     float(policy.cost_rate))
    g_star = float(rep.cost_rate(t_star))

    # Chart grid: always show the minimum and the rise after it, and start at
    # 0.1·T* so the co/T blow-up near zero doesn't flatten the curve.
    t_hi = max(t_max if t_max is not None else 3.0 * t_star, 1.5 * t_star)
    grid = np.linspace(0.1 * t_star, t_hi, _OVERHAUL_GRID_POINTS)
    with np.errstate(all="ignore"):
        curve = np.asarray(rep.cost_rate(grid), dtype=float)

    h = horizon if horizon is not None else t_hi
    with np.errstate(all="ignore"):
        none_rate = cr * _cif_at(model, h) / h
    saving = (none_rate - g_star) / none_rate * 100.0 if none_rate > 0 else None

    try:  # the optimum's 90% range from the fit's uncertainty (a fit to data only)
        from backend.recurrent_forecast import overhaul_range

        spread = (overhaul_range(model_or_params, cr, co) if not isinstance(model_or_params, dict)
                  else {"ci": None, "reason": "No range: built from parameters, so there's no fit uncertainty."})
    except Exception:  # noqa: BLE001 - the optimum stands without its range
        spread = {"ci": None, "reason": "No range could be worked out for this fit."}
    return _json_safe({
        **base,
        "interval_range": spread,
        "beyond_data": beyond_data(t_star, data_end),
        "optimal": {
            "interval": t_star,
            "cost_rate": g_star,
            "expected_failures_per_cycle": _cif_at(model, t_star),
        },
        "never_overhaul": {"horizon": h, "cost_rate": none_rate, "limit_cost_rate": None},  # unbounded as T → ∞
        "saving_pct": saving,
        "curve": {"t": grid.tolist(), "cost_rate": curve.tolist()},
    })
