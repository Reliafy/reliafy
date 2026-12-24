"""Download as Python for a repairable (recurrent-event) model.

The script embeds the events exactly as the app hands them to SurPyval: each
system's end of observation already added as a ``censored = 1`` row (see
``backend.recurrent_models.observed``), covariates already coded (a text
column as one 0/1 column per level against its reference level), and any
observation windows. It then makes the same SurPyval call the app made and
prints the numbers the model page shows, at the app's levels (90% two-sided
intervals; the demonstrated MTBF's 90% one-sided lower bound).

Every saved kind is covered: the minimal-repair processes (Crow-AMSAA,
Duane, HPP, Cox-Lewis and the software reliability growth models; with
observation gaps too), proportional intensity
(covariates), the imperfect-repair models (Kijima I and II, ARA, ARI, G1)
and a model built from typed-in parameters (rebuilt from them).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend import recurrent as rec
from backend import recurrent_models as extra
from backend import recurrent_systems as rec_systems
from backend.stats.recurrent.data import blank_modes_not_failures
from backend.fitting import FitError, surpyval_unit
from backend.services import datasets as datasets_service
from backend.services import python_export as px
from backend.units import unit_in_text

_NHPP_CLASS = {"crow_amsaa": "CrowAMSAA", "duane": "Duane", "hpp": "HPP", "cox_lewis": "CoxLewis",
               "goel_okumoto": "GoelOkumoto", "yamada_delayed_s": "YamadaDelayedS", "inflection_s": "InflectionS",
               "musa_okumoto": "MusaOkumoto"}
_BASELINE_CLASS = {"crow_amsaa": "CrowAMSAA", "duane": "Duane", "cox_lewis": "CoxLewis"}


def _unit_words(doc) -> str:
    unit = (doc.results or {}).get("unit") or (doc.spec or {}).get("unit") or ""
    return unit_in_text(unit) or ""


def _frame(data: dict, extra_cols: pd.DataFrame | None = None) -> pd.DataFrame:
    """The fitter's per-row inputs as a table: system, time, censored and,
    when given, count and entry (left truncation)."""
    out = pd.DataFrame({"system": np.asarray(data["i"]).astype(str),
                        "time": np.asarray(data["x"], dtype=float),
                        "censored": np.asarray(data["c"], dtype=int)})
    if data.get("n") is not None:
        out["count"] = np.asarray(data["n"], dtype=int)
    if data.get("tl") is not None:
        out["entry"] = np.asarray(data["tl"], dtype=float)
    if extra_cols is not None:
        out = pd.concat([out, extra_cols.reset_index(drop=True)], axis=1)
    return out


_READ = '''
events = pd.read_csv(io.StringIO(EVENTS), dtype={"system": str}, keep_default_na=False)
data = {
    "x": events["time"].to_numpy(dtype=float),   # when each event happened
    "i": events["system"].to_numpy(),            # which system it happened to
    "c": events["censored"].to_numpy(dtype=int),  # 0 = a failure, 1 = end of observation
}
if "count" in events.columns:
    data["n"] = events["count"].to_numpy(dtype=int)  # failures on that row
if "entry" in events.columns:
    data["tl"] = events["entry"].to_numpy(dtype=float)  # when the system came under observation
# The failures: rows with censored = 0 (each counting its count); an end-of-
# observation row isn't a failure.
counts = data.get("n", np.ones(len(data["x"]), dtype=int))
print_value("Failures", int(np.sum(counts[data["c"] == 0])))
'''.strip("\n").splitlines()


_PANEL_READ = '''
events = pd.read_csv(io.StringIO(EVENTS), dtype={"system": str}, keep_default_na=False)
data = {
    "x": events[["start", "end"]].to_numpy(dtype=float),  # the interval each count covers
    "i": events["system"].to_numpy(),                      # which system was inspected
    "c": np.full(len(events), 2, dtype=int),               # 2 = interval-censored: when in it isn't known
    "n": events["count"].to_numpy(dtype=int),              # the failures found (0 counts too)
}
print_value("Failures", int(np.sum(data["n"])))
'''.strip("\n").splitlines()


_SUMMARY = '''

def parameter_table(model):
    """Each parameter's estimate and 90% two-sided interval, as the app reads
    them: SurPyval's summary() where the model has one, else param_cb."""
    params = np.ravel(np.asarray(model.params, dtype=float))
    coeffs = getattr(model, "coeffs", None)
    if coeffs is not None and params.size < len(model.parameter_names):
        params = np.concatenate([params, np.ravel(np.asarray(coeffs, dtype=float))])
    rows = {}
    if callable(getattr(model, "summary", None)):
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                table = model.summary(alpha_ci=1 - LEVEL)
        except Exception:
            return {str(n): (float(v), None, None) for n, v in zip(model.parameter_names, params)}
        lo_col = next(c for c in table.columns if str(c).startswith("lower"))
        hi_col = next(c for c in table.columns if str(c).startswith("upper"))
        for name, row in table.iterrows():
            lo, hi = float(row[lo_col]), float(row[hi_col])
            ok = np.isfinite(lo) and np.isfinite(hi)
            rows[str(name)] = (float(row["estimate"]), lo if ok else None, hi if ok else None)
        return rows
    for name, value in zip(model.parameter_names, params):
        lo = hi = None
        try:
            with warnings.catch_warnings(), np.errstate(all="ignore"):
                warnings.simplefilter("ignore")
                cb = np.asarray(model.param_cb(name, alpha_ci=1 - LEVEL), dtype=float).ravel()
            if cb.size == 2 and np.all(np.isfinite(cb)):
                lo, hi = float(cb[0]), float(cb[1])
        except Exception:
            pass
        rows[str(name)] = (float(value), lo, hi)
    return rows
'''.splitlines()


def _common_head(doc, what: str, notes: list[str], imports: list[str]) -> list[str]:
    unit = _unit_words(doc)
    lines = px.header(doc.name or "Repairable model", what, notes=notes, unit=unit)
    lines += [
        "import io",
        "import warnings",
        "",
        "import numpy as np",
        "import pandas as pd",
        "import surpyval",
        *([f"from surpyval.recurrent import {', '.join(sorted(set(imports)))}"] if imports else []),
        "",
        *px.PRINT_HELPERS,
        "",
        "LEVEL = 0.90  # every interval is 90% two-sided; the demonstrated MTBF's bound is 90% one-sided",
        f"UNIT = {unit!r}",
        f"MODEL_UNIT = {surpyval_unit((doc.results or {}).get('unit') or (doc.spec or {}).get('unit'))!r}"
        "  # the unit the model carries, as the app's does",
        "",
    ]
    return lines


# ---- Minimal repair: Crow-AMSAA, Duane, HPP, Cox-Lewis -------------------------------


def _nhpp_script(doc, df: pd.DataFrame) -> str:
    spec = doc.spec or {}
    mapping = spec.get("mapping") or {}
    model_id = spec.get("model_id", "crow_amsaa")
    panel = rec.is_panel(mapping)
    inputs = ({k: v for k, v in rec.panel_inputs(df, mapping).items() if k != "times"} if panel
              else rec.build_inputs(df, mapping))
    windows = None
    if not panel and (spec.get("windows") or mapping.get("ws")):
        spans = extra.windows_from(df, mapping, spec.get("windows"))
        if spans:
            inputs, _ = extra.apply_windows(inputs, spans)
            windows = inputs["windows"]
    t_end = rec.end_of_observation(inputs)
    data = extra.observed(inputs)[0]
    cls = _NHPP_CLASS[model_id]
    twin = model_id == "duane" and rec.duane_needs_twin()
    notes = [
        f"Model: {rec.MODELS[model_id]['name']}, a minimal-repair model: each repair puts the system back as "
        "it was just before the failure, and the failure rate follows a trend over the system's age.",
        "Each row is one event: a failure (censored = 0), or where a system's record ends with no failure "
        "(censored = 1).",
    ]
    if windows:
        notes.append("Each system was watched over the windows in WINDOWS; time outside them is a gap.")
    if panel:
        notes[1] = ("Each row is one inspection: the failures found (count) between the system's previous "
                    "inspection (start, 0 at its first) and this one (end). The failure times aren't known, so "
                    "each count is interval-censored (c = 2).")
    imports = [cls] + (["CrowAMSAA"] if model_id in ("crow_amsaa", "duane") else [])
    lines = _common_head(doc, "a repairable-system model (failures over time)", notes, imports)
    if panel:
        frame = pd.DataFrame({"system": np.asarray(data["i"]).astype(str),
                              "start": np.asarray(data["x"], dtype=float)[:, 0],
                              "end": np.asarray(data["x"], dtype=float)[:, 1],
                              "count": np.asarray(data["n"], dtype=int)})
        lines += ["# The inspections, after the app's preparation.", *px.csv_block("EVENTS", frame), ""]
        lines += _PANEL_READ
    else:
        lines += ["# The events, after the app's preparation.", *px.csv_block("EVENTS", _frame(data)), ""]
        lines += _READ
    if windows:
        lines += ["", "# Each system's observation windows: [start, end] pairs.",
                  f"WINDOWS = {px.literal({str(k): [list(map(float, w)) for w in v] for k, v in windows.items()})}",
                  'data["windows"] = {k: [tuple(w) for w in v] for k, v in WINDOWS.items()}']
    lines += ["", "# The latest time any system was watched: the rates below are worked out here.",
              f"END = {px.num(t_end)}", ""]
    if model_id == "crow_amsaa":
        lines += _CROW_FIT
    else:
        lines += ["# Fit the model by maximum likelihood.",
                  "with warnings.catch_warnings():",
                  '    warnings.simplefilter("ignore")',
                  f"    model = {cls}.fit(**data, unit=MODEL_UNIT)"]
    if twin:
        lines += _DUANE_TWIN
    elif model_id == "duane":
        lines += _DUANE_BOUNDS
    else:
        lines += ["bounds_model = rate_model = model"]
    lines += ["", f"MODEL_ID = {model_id!r}", f"FITTER = {cls}", *_NHPP_REPORT]
    if model_id in rec.FINITE_FAULTS:
        lines += [*_FAULTS_REPORT]
    return px.assemble(lines)


_FAULTS_REPORT = '''

# The faults (a software reliability growth model with a finite number of
# them): the number expected in all (the parameter a) and how many are left
# after testing to END, with 90% two-sided intervals (SurPyval's Wald bounds,
# by the delta method on the log); and the testing that would find 95% of all
# faults, its 90% two-sided range from 2,000 draws of the fitted parameters
# (normal on the log scale for a positive parameter, seed 0), as the app's.
# With several systems, every count is per system.
SHARE = 0.95
with warnings.catch_warnings(), np.errstate(all="ignore"):
    warnings.simplefilter("ignore")
    found_by_end = float(np.ravel(model.cif(np.array([END])))[0])
    left = float(np.ravel(model.remaining_faults(np.array([END])))[0])
    total = found_by_end + left
    try:
        left_ci = np.ravel(np.asarray(model.remaining_faults_cb(np.array([END]), alpha_ci=1 - LEVEL), dtype=float))
    except Exception:
        left_ci = (None, None)
    to_share = float(np.ravel(model.inv_cif(np.array([SHARE * total])))[0])
print_interval("Faults expected in all", total, *(intervals.get("a") or (None, None)))
print_interval("Faults left", left, *left_ci)
print_value("Share found by the end", found_by_end / total)
to_ci = (None, None)
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        cov = np.asarray(model.covariance(), dtype=float)
        p = np.asarray(model.params, dtype=float)
        logs = p > 0
        if MODEL_ID == "inflection_s":
            logs[2] = False  # psi is above -1, either sign
        J = np.where(logs, 1.0 / np.where(logs, p, 1.0), 1.0)
        cov_t = cov * np.outer(J, J)
        centre = np.where(logs, np.log(np.where(logs, p, 1.0)), p)
        draws = np.random.default_rng(0).multivariate_normal(centre, (cov_t + cov_t.T) / 2.0, size=2000,
                                                              check_valid="raise", method="eigh")
        draws = np.where(logs, np.exp(draws), draws)
        times = []
        for row in draws:
            try:
                times.append(float(np.ravel(FITTER.from_params(list(row)).inv_cif(np.array([SHARE * row[0]])))[0]))
            except Exception:
                times.append(np.nan)
    times = np.asarray(times)
    ok = times[np.isfinite(times)]
    if ok.size >= 0.9 * len(times):
        to_ci = tuple(float(v) for v in np.quantile(ok, [0.05, 0.95]))
except Exception:
    pass
print_interval(f"Testing to find {SHARE:.0%} of all faults", to_share, *to_ci, unit=UNIT)
print_value("More testing than END", max(0.0, to_share - END), UNIT)'''.splitlines()


_CROW_FIT = '''
# Fit Crow-AMSAA by maximum likelihood. When the search doesn't reach a
# verified best fit (it can wander when systems are watched for different
# lengths), the app starts it again from the same fit to the times rescaled
# to 0..1, and keeps whichever fits the data better. This does the same.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", UserWarning)
    model = CrowAMSAA.fit(**data, unit=MODEL_UNIT)
if getattr(model, "maximum", "verified") != "verified":
    scale = float(np.max(data["x"])) if np.size(data["x"]) else 0.0
    if np.isfinite(scale) and scale > 0:
        scaled = dict(data, x=np.asarray(data["x"], dtype=float) / scale)
        if data.get("tl") is not None:
            scaled["tl"] = np.asarray(data["tl"], dtype=float) / scale
        if data.get("windows"):
            scaled["windows"] = {k: [(a / scale, b / scale) for a, b in v] for k, v in data["windows"].items()}
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                unit_fit = CrowAMSAA.fit(**scaled)
            a0, b0 = (float(v) for v in np.asarray(unit_fit.params, dtype=float))
            if np.isfinite(a0) and np.isfinite(b0):
                retry = CrowAMSAA.fit(**data, init=[a0 * scale, b0], unit=MODEL_UNIT)
                if -retry.neg_ll() >= -model.neg_ll() or not np.all(np.isfinite(model.params)):
                    model = retry
        except Exception:
            pass'''.strip("\n").splitlines()


_DUANE_TWIN = '''
# SurPyval 0.26's Duane fit gives standard errors that are too small (its
# numerical step is too big for the rate constant b). Duane is the same
# power-law process as Crow-AMSAA, with the same likelihood, so the app takes
# Duane's intervals from the Crow-AMSAA fit to the same data. Fixed in later
# SurPyval releases, where this step isn't needed.
twin = None
if tuple(int(p) for p in surpyval.__version__.split(".")[:2]) < (0, 27):
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            twin = CrowAMSAA.fit(**data, unit=MODEL_UNIT)
        if not np.all(np.isfinite(np.asarray(twin.params, dtype=float))):
            twin = None
    except Exception:
        twin = None
bounds_model = rate_model = twin if twin is not None else model'''.strip("\n").splitlines()

_DUANE_BOUNDS = '''
# Duane is the same power law and likelihood as Crow-AMSAA (Duane's alpha is
# Crow-AMSAA's beta), so its rate and MTBF bounds come from the Crow-AMSAA fit
# to the same data: Crow's exact bounds where they apply, as for Crow-AMSAA.
# Its parameter intervals are its own.
bounds_model = rate_model = model
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        crow = CrowAMSAA.fit(**data, unit=MODEL_UNIT)
    if np.all(np.isfinite(np.asarray(crow.params, dtype=float))):
        rate_model = crow
except Exception:
    pass'''.strip("\n").splitlines()


_NHPP_REPORT = '''

def interval(m, name):
    """A parameter's 90% two-sided interval (None when there isn't one)."""
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        lo, hi = (float(v) for v in np.asarray(m.param_cb(name, alpha_ci=1 - LEVEL), dtype=float))
    return [lo, hi] if np.isfinite(lo) and np.isfinite(hi) and lo <= hi else None


names = list(model.parameter_names)
values = [float(v) for v in np.asarray(model.params, dtype=float)]
intervals = {}
if bounds_model is not model:
    # Duane from its Crow-AMSAA twin: Duane's alpha is the twin's beta, and
    # b = scale ** -beta, its interval by the delta method on the log scale.
    from statistics import NormalDist

    z = NormalDist().inv_cdf(1 - (1 - LEVEL) / 2)
    intervals["alpha"] = interval(twin, "beta")
    scale_, beta_ = (float(v) for v in np.asarray(twin.params, dtype=float))
    b = scale_ ** (-beta_)
    J = np.array([[0.0, 1.0], [-beta_ * b / scale_, -b * np.log(scale_)]])
    var = float((J @ np.asarray(twin.covariance(), dtype=float) @ J.T)[1, 1])
    if b > 0 and np.isfinite(var) and var >= 0:
        se_log = np.sqrt(var) / b
        intervals["b"] = [b * np.exp(-z * se_log), b * np.exp(z * se_log)]
else:
    try:
        for name in names:
            ci = interval(model, name)
            if ci is not None:
                intervals[name] = ci
    except Exception:
        intervals = {}

exact = None
if MODEL_ID == "hpp":
    # A constant rate: exact chi-square bounds, not Wald's (optimistic with few failures). r failures in a
    # total time T (the HPP's rate is r / T); time-terminated (watched past the last failure) puts 2r + 2
    # degrees of freedom on the rate's upper end, failure-terminated (one system ending at its last failure)
    # 2r. The lower end uses 2r either way.
    from scipy.stats import chi2

    c_ = np.asarray(data.get("c", np.zeros(len(data["x"]))), dtype=int)
    n_ = np.asarray(data.get("n", np.ones(len(data["x"]))), dtype=float)
    r = float(n_[(c_ == 0) | (c_ == 2)].sum())  # 2: a count found at an inspection
    T = r / values[0]
    fails = np.asarray(data["x"], dtype=float)[c_ == 0]
    ends_at_failure = len(set(np.asarray(data["i"]).tolist())) == 1 and fails.size and fails.max() >= END
    df_up = 2 * r + (0 if ends_at_failure else 2)
    a = 1 - LEVEL
    exact = {"lo": chi2.ppf(a / 2, 2 * r) / (2 * T), "hi": chi2.ppf(1 - a / 2, df_up) / (2 * T),
             "demonstrated_lower": 2 * T / chi2.ppf(LEVEL, df_up)}
    intervals[names[0]] = [exact["lo"], exact["hi"]]

print(f"{MODEL_ID} fitted to {len(set(data['i'].tolist()))} systems")
for name, value in zip(names, values):
    ci = intervals.get(name)
    print_interval(f"Parameter {name}", value, *(ci or (None, None)))

# The growth shape: above 1 the failures come faster as the systems age,
# below 1 slower. The evidence is printed; the analyst judges it.
GROWTH = {"crow_amsaa": ("beta", 1.0), "duane": ("alpha", 1.0), "cox_lewis": ("beta", 0.0)}
if MODEL_ID in ("crow_amsaa", "duane"):
    shape = GROWTH[MODEL_ID][0]
    ci = intervals.get(shape)
    print_interval("Growth shape (beta)", values[names.index(shape)], *(ci or (None, None)))
if MODEL_ID in GROWTH:
    shape, no_trend = GROWTH[MODEL_ID]
    value, ci = values[names.index(shape)], intervals.get(shape)
    print(f"Above {no_trend:g} failures come faster as time goes on; below {no_trend:g}, slower.")

# The failure rate (ROCOF) and the MTBF (its reciprocal) at the end of
# observation, with 90% two-sided intervals, and the demonstrated MTBF: the
# MTBF we can be 90% sure is at least this. Crow-AMSAA and Duane use Crow's
# exact bounds where they apply (every system watched over the same time),
# else the Wald (delta-method) bounds.
t = np.array([float(END)])
with np.errstate(all="ignore"):
    rocof = float(np.ravel(np.asarray(model.iif(t), dtype=float))[0])
mtbf = 1.0 / rocof if np.isfinite(rocof) and rocof > 0 else None
rocof_ci = mtbf_ci = demonstrated = None
methods = {"wald": "wald"}  # the name printed, and SurPyval's
if MODEL_ID in ("crow_amsaa", "duane"):
    methods = {"crow": "exact", "wald": "wald"}
for method, theirs in methods.items():
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            mtbf_ci = np.ravel(np.asarray(rate_model.mtbf_cb(t, alpha_ci=1 - LEVEL, method=theirs), dtype=float))
            rocof_ci = np.ravel(np.asarray(rate_model.iif_cb(t, alpha_ci=1 - LEVEL, method=theirs), dtype=float))
            lower = float(np.ravel(np.asarray(rate_model.mtbf_cb(t, alpha_ci=1 - LEVEL, bound="lower",
                                                                   method=theirs), dtype=float))[0])
            point = rocof  # the model's own rate; only the bounds come from rate_model
    except Exception:
        rocof_ci = mtbf_ci = None
        continue
    demonstrated = (1.0 / point if point > 0 else None, lower if np.isfinite(lower) else None)
    if not exact:
        print(f"Bounds method: {method}")
    break
if exact:
    rocof_ci = [exact["lo"], exact["hi"]]
    mtbf_ci = [1 / exact["hi"], 1 / exact["lo"] if exact["lo"] > 0 else None]
    demonstrated = (mtbf, exact["demonstrated_lower"])
    print("Bounds method: chi_square")
print_value("End of observation", END, UNIT)
print_interval("ROCOF at end", rocof, *(rocof_ci if rocof_ci is not None else (None, None)))
print_interval("MTBF at end", mtbf, *(mtbf_ci if mtbf_ci is not None else (None, None)), unit=UNIT)
if demonstrated:
    print_bound("Demonstrated MTBF", demonstrated[0], demonstrated[1], unit=UNIT)

# Two trend tests of "no trend" (a constant failure rate): a small p-value
# (below 0.05) says the rate is changing.
for test_id, label in (("laplace", "Laplace"), ("mil_hdbk_189c", "MIL-HDBK-189C")):
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            tt = model.trend_test(test_id)
    except Exception:
        continue
    print_value(f"{label} trend test p-value", float(tt.p_value))

# A system's next failure (the Calculator's "Next failure" card, minimal
# repair): at AGE, the chance of a failure in the next AHEAD is
# 1 - exp(-(L(AGE + AHEAD) - L(AGE))), L the cumulative failures. Its 90%
# one-sided upper bound, and the median time's 90% one-sided lower bound,
# come from 2,000 draws of the fitted parameters (normal on the log scale
# for a positive one, from the fit's covariance, seed 0), as the app's do.
# Change AGE and AHEAD to the system's age now and the stretch you ask about.
AGE = float(END)
AHEAD = float(END) / 10


def next_failure(m, age, ahead):
    lam_a = float(np.ravel(m.cif(np.array([age])))[0])
    mu = float(np.ravel(m.cif(np.array([age + ahead])))[0]) - lam_a
    median = float(np.ravel(m.inv_cif(np.array([lam_a + np.log(2.0)])))[0]) - age
    return -np.expm1(-mu), median


chance, median = next_failure(model, AGE, AHEAD)
chance_up = median_low = None
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        cov = np.asarray(bounds_model.covariance(), dtype=float)
        p = np.asarray(bounds_model.params, dtype=float)
        logs = np.zeros(p.size, dtype=bool) if MODEL_ID == "cox_lewis" else p > 0
        J = np.where(logs, 1.0 / np.where(logs, p, 1.0), 1.0)
        cov_t = cov * np.outer(J, J)
        centre = np.where(logs, np.log(np.where(logs, p, 1.0)), p)
        draws = np.random.default_rng(0).multivariate_normal(centre, (cov_t + cov_t.T) / 2.0, size=2000,
                                                              check_valid="raise", method="eigh")
        draws = np.where(logs, np.exp(draws), draws)
        fitter = CrowAMSAA if bounds_model is not model else FITTER  # Duane's twin on SurPyval 0.26
        pairs = np.array([next_failure(fitter.from_params(list(row)), AGE, AHEAD) for row in draws])
    ok_c, ok_m = pairs[np.isfinite(pairs[:, 0]), 0], pairs[np.isfinite(pairs[:, 1]), 1]
    chance_up = float(np.quantile(ok_c, 0.90)) if ok_c.size else None
    median_low = max(0.0, float(np.quantile(ok_m, 0.10))) if ok_m.size else None
except Exception:
    pass
print_value("Next failure: system age", AGE, UNIT)
print_bound(f"Chance of a failure in the next {AHEAD:g}", chance, chance_up, side="upper")
print_bound("Median time to the next failure", median, median_low, unit=UNIT)'''.splitlines()


# ---- Proportional intensity (covariates) --------------------------------------------


def _regression_script(doc, df: pd.DataFrame) -> str:
    spec = doc.spec or {}
    mapping = spec.get("mapping") or {}
    opts = extra.clean_options("pi_nhpp", spec.get("options"))
    inputs = rec.build_inputs(df, mapping)
    keep = extra.keep_mask(df, mapping)
    Z, names, meta = extra.covariates(df, mapping, keep)
    data, src = extra.observed(inputs)
    zf = pd.DataFrame(np.asarray(Z)[src], columns=names)
    t_end = rec.end_of_observation(inputs)
    base = opts["baseline"]
    cat = next((m for m in meta if m["kind"] == "category"), None)
    groups = None
    if cat:
        groups = {"column": cat["column"], "levels": cat["levels"]}
    coding = [f"{m['column']}: a number, used as it is" if m["kind"] == "number"
              else f"{m['column']}: text, one 0/1 column per level against {m['reference']} (the level most "
                   "systems have)" for m in meta]
    notes = [
        "Model: proportional intensity. Each system's failure rate is a shared baseline "
        f"({extra.BASELINE_NAMES[base]}) multiplied by exp(coefficient x covariate) for each covariate: which "
        "site, duty or condition drives the repair rate.",
        "Covariates: " + "; ".join(coding) + ".",
        "Each row is one event: a failure (censored = 0), or where a system's record ends (censored = 1).",
    ]
    cls = _BASELINE_CLASS[base]
    lines = _common_head(doc, "a repairable-system model with covariates", notes,
                         ["ProportionalIntensityNHPP", cls])
    lines += ["# The events, after the app's preparation; the covariate columns are as coded above.",
              *px.csv_block("EVENTS", _frame(data, zf)), ""]
    lines += _READ
    lines += [
        f"COVARIATES = {px.literal(list(names))}",
        "Z = events[COVARIATES].astype(float)",
        f"END = {px.num(t_end)}  # the latest time any system was watched",
        f"GROUPS = {px.literal(groups)}  # the first text covariate's levels, for the MTBF of each",
        "",
        "# Fit by maximum likelihood.",
        "with warnings.catch_warnings(), np.errstate(all='ignore'):",
        "    warnings.simplefilter('ignore')",
        "    kw = {k: data[k] for k in ('i', 'c', 'n', 'tl') if data.get(k) is not None}",
        f"    model = ProportionalIntensityNHPP.fit(data['x'], Z, baseline={cls}, **kw, unit=MODEL_UNIT)",
        *_SUMMARY,
        *_REGRESSION_REPORT,
    ]
    return px.assemble(lines)


_REGRESSION_REPORT = '''

rows = parameter_table(model)
features = list(model.feature_names or [])
for name in model.parameter_names:
    if str(name) in features:
        continue
    est, lo, hi = rows.get(str(name), (None, None, None))
    if est is not None:
        print_interval(f"Parameter {name}", est, lo, hi)

# Each covariate's effect. The rate ratio exp(coefficient) is how many
# times as often failures come: for a level, against the reference level;
# for a number, for each 1 more of it.
for name in features:
    est, lo, hi = rows.get(name, (None, None, None))
    if est is None or not np.isfinite(est):
        print(f"{name.replace(':', ' =')} - the data can't estimate this effect")
        continue
    label = name.replace(":", " =")  # "site: Inland" reads "site = Inland"
    print_interval(f"Coefficient {label}", est, lo, hi)
    print_interval(f"Rate ratio {label}", np.exp(est), *((np.exp(lo), np.exp(hi)) if lo is not None else (None, None)))

# The fleet's average system: each covariate averaged over systems (so a
# system with many failures doesn't count more).
ids = np.asarray(data["i"])
_, first = np.unique(ids, return_index=True)
average = Z.to_numpy(dtype=float)[first].mean(axis=0)
t = np.array([float(END)])


def rates(z):
    """The failure rate at the end of observation for covariates z, its 90%
    interval, and the MTBF's 90% one-sided lower bound."""
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        r = float(np.ravel(np.asarray(model.iif(t, z), dtype=float))[0])
        try:
            cb = np.ravel(np.asarray(model.iif_cb(t, z, alpha_ci=1 - LEVEL), dtype=float))
            up = float(np.ravel(np.asarray(model.iif_cb(t, z, alpha_ci=1 - LEVEL, bound="upper"), dtype=float))[0])
        except Exception:
            cb, up = None, None
    if cb is not None and not np.all(np.isfinite(cb)):
        cb = None  # no interval (the fit gives no usable covariance)
    return r, cb, up


print_value("End of observation", END, UNIT)
r, cb, _ = rates(average)
mtbf = 1.0 / r if np.isfinite(r) and r > 0 else None
ok = cb is not None and cb[0] > 0
print_interval("ROCOF at end (average system)", r, *(cb if cb is not None else (None, None)))
print_interval("MTBF at end (average system)", mtbf, *((1.0 / cb[1], 1.0 / cb[0]) if ok else (None, None)), unit=UNIT)

# Each level of the first text covariate (the others at the fleet's average).
if GROUPS:
    cols = [k for k, nm in enumerate(COVARIATES) if nm.startswith(GROUPS["column"] + ": ")]
    for level in GROUPS["levels"]:
        z = average.copy()
        z[cols] = 0.0
        name = f"{GROUPS['column']}: {level}"
        if name in COVARIATES:
            z[COVARIATES.index(name)] = 1.0
        r, cb, up = rates(z)
        label = f"{GROUPS['column']} {level}"
        mtbf = 1.0 / r if r and r > 0 else None
        ok = cb is not None and cb[0] > 0
        print_interval(f"MTBF at end, {label}", mtbf, *((1.0 / cb[1], 1.0 / cb[0]) if ok else (None, None)), unit=UNIT)
        if up and up > 0:
            print_bound(f"MTBF at end at least, {label}", mtbf, 1.0 / up, unit=UNIT)'''.splitlines()


# ---- Imperfect repair: Kijima I/II, ARA, ARI, G1 --------------------------------------

_RENEWAL_CALL = {
    "grp_i": ("GeneralizedRenewal", "GeneralizedRenewal.fit(data['x'], kijima='i', **kw, unit=MODEL_UNIT)"),
    "grp_ii": ("GeneralizedRenewal", "GeneralizedRenewal.fit(data['x'], kijima='ii', **kw, unit=MODEL_UNIT)"),
    "g1": ("GeneralizedOneRenewal", "GeneralizedOneRenewal.fit(data['x'], **kw, unit=MODEL_UNIT)"),
    "ara": ("ARA", "ARA.fit(data['x'], m=MEMORY, **kw, unit=MODEL_UNIT)"),
    "ari": ("ARI", "ARI.fit(data['x'], m=MEMORY, baseline=BASELINE, **kw, unit=MODEL_UNIT)"),
}
_RESTORE_WORDS = {
    "grp_i": "q: 0 = as good as new, 1 = as bad as old; each repair takes off part of the age gained since "
             "the last repair",
    "grp_ii": "q: 0 = as good as new, 1 = as bad as old; each repair takes off part of the system's whole age",
    "ara": "rho: the share of the recent age each repair takes off (1 = as good as new, 0 = as bad as old)",
    "ari": "rho: the share of the recent rise in failure rate each repair takes off",
    "g1": "q: each time between failures is (1 + q) times the one before",
}


def _renewal_script(doc, df: pd.DataFrame) -> str:
    spec = doc.spec or {}
    mapping = spec.get("mapping") or {}
    model_id = spec["model_id"]
    opts = extra.clean_options(model_id, spec.get("options"))
    inputs = rec.build_inputs(df, mapping)
    data = extra.with_end_rows(inputs)
    if "c" not in data:
        data["c"] = np.zeros(np.size(data["x"]), dtype=int)
    cls, call = _RENEWAL_CALL[model_id]
    imports = [cls]
    head = []
    if model_id in ("ara", "ari"):
        m = opts.get("m", 1)
        head.append(f"MEMORY = {'np.inf' if m == 'all' else int(m)}  # how many past repairs each repair reaches back")
    if model_id == "ari":
        b = _BASELINE_CLASS[opts["baseline"]]
        imports.append(b)
        head.append(f"BASELINE = {b}  # the failure rate before any repair")
    rest_name = extra._RESTORATION[model_id][0]
    notes = [
        f"Model: {extra.model_name(model_id, opts)}, an imperfect-repair model: each repair puts the system "
        "somewhere between as good as new and as bad as old.",
        "Repair parameter " + _RESTORE_WORDS[model_id] + ".",
        "Each row is one event: a failure (censored = 0), or where a system's record ends (censored = 1).",
    ]
    lines = _common_head(doc, "a repairable-system model (imperfect repair)", notes, imports)
    lines += ["# The events, after the app's preparation.", *px.csv_block("EVENTS", _frame(data)), ""]
    lines += _READ
    age = float(np.max(np.asarray(data["x"], dtype=float))) / 10
    lines += [*head, f"MODEL_ID = {model_id!r}", f"REPAIR_PARAMETER = {rest_name!r}",
              "# The Next failure card's system: its age (time since new with no failure since) and the stretch",
              "# ahead. Change them to the system's age now and the stretch you ask about.",
              f"AGE = {px.num(age)}", f"AHEAD = {px.num(age)}", "",
              "# Fit by maximum likelihood.",
              "with warnings.catch_warnings(), np.errstate(all='ignore'):",
              "    warnings.simplefilter('ignore')",
              "    kw = {k: data[k] for k in ('i', 'c', 'n', 'tl') if data.get(k) is not None}",
              f"    model = {call}",
              *_SUMMARY, *_RENEWAL_REPORT]
    return px.assemble(lines)


_RENEWAL_REPORT = '''

rows = parameter_table(model)
# The repair parameter's interval is the profile-likelihood one (it agrees
# with the likelihood-ratio repair test), the Wald one when that can't be had.
est, lo, hi = rows.get(REPAIR_PARAMETER, (None, None, None))
repair_ci = [lo, hi] if lo is not None else None
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        cb = np.ravel(np.asarray(model.param_cb(REPAIR_PARAMETER, alpha_ci=1 - LEVEL, method="lr"), dtype=float))
    if cb.size == 2 and np.all(np.isfinite(cb)) and cb[0] <= cb[1]:
        repair_ci = [float(cb[0]), float(cb[1])]
except Exception:
    pass
for name in model.parameter_names:
    value, low, high = rows.get(str(name), (None, None, None))
    if value is None:
        continue
    if str(name) == REPAIR_PARAMETER and repair_ci:
        low, high = repair_ci
    print_interval(f"Parameter {name}", value, low, high)

# How much each repair restores, in words the page uses.
if est is not None:
    ci = repair_ci
    if MODEL_ID == "g1":
        print_interval("Gap ratio (each gap / the one before)", 1.0 + est, *((1.0 + ci[0], 1.0 + ci[1]) if ci else (None, None)))
    elif MODEL_ID in ("grp_i", "grp_ii"):
        print_interval("Share restored by each repair", 1.0 - est, *((1.0 - ci[1], 1.0 - ci[0]) if ci else (None, None)))
    else:
        print_interval("Share restored by each repair", est, *(ci or (None, None)))

# The model's own next-failure survival, and the same model with other life parameters.
LIFE = np.s_[1:]  # the repair parameter leads
SPEC = model.to_dict()


def SF_AHEAD(m):
    return lambda x: m.next_failure_sf(x, age=[AGE])


def WITH_LIFE(row):
    return type(model).from_dict({**SPEC, "params": [float(v) for v in row]})

# A system's next failure (the Calculator's "Next failure" card): a system
# that has run AGE with no failure since has had no repair yet, so the repair
# parameter doesn't change it; the chance of a failure in the next AHEAD and
# the median time to it come from the life parameters. Their 90% one-sided
# bounds (an upper bound on the chance, a lower bound on the time) come from
# 2,000 draws of the life parameters from their block of the fit's
# covariance (normal on the log scale for a positive one, seed 0), as the
# app's do.
def next_failure(sf_ahead):
    h = max(AGE, 1.0)
    for _ in range(40):
        grid = np.linspace(0.0, h, 2000)
        sf = np.ravel(np.asarray(sf_ahead(grid), dtype=float))
        if sf[-1] < 1e-4:
            break
        h *= 2.0
    chance = 1.0 - float(np.ravel(np.asarray(sf_ahead(np.array([AHEAD])), dtype=float))[0])
    return chance, float(np.interp(0.5, sf[::-1], grid[::-1]))


chance, median = next_failure(SF_AHEAD(model))
chance_up = median_low = None
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        cov = np.asarray(model.covariance(), dtype=float)
        life = np.asarray(model.params, dtype=float)[LIFE]
        sub = cov[LIFE, LIFE]
        logs = life > 0
        J = np.where(logs, 1.0 / np.where(logs, life, 1.0), 1.0)
        sub = sub * np.outer(J, J)
        centre = np.where(logs, np.log(np.where(logs, life, 1.0)), life)
        draws = np.random.default_rng(0).multivariate_normal(centre, (sub + sub.T) / 2.0, size=2000,
                                                              check_valid="raise", method="eigh")
        draws = np.where(logs, np.exp(draws), draws)
        pairs = []
        for row in draws:
            try:
                pairs.append(next_failure(SF_AHEAD(WITH_LIFE(row))))
            except Exception:
                continue
        pairs = np.array(pairs, dtype=float)
    ok_c, ok_m = pairs[np.isfinite(pairs[:, 0]), 0], pairs[np.isfinite(pairs[:, 1]), 1]
    chance_up = float(np.quantile(ok_c, 0.90)) if ok_c.size else None
    median_low = max(0.0, float(np.quantile(ok_m, 0.10))) if ok_m.size else None
except Exception:
    pass
print_value("Next failure: system age", AGE, UNIT)
print_bound(f"Chance of a failure in the next {AHEAD:g}", chance, chance_up, side="upper")
print_bound("Median time to the next failure", median, median_low, unit=UNIT)'''.splitlines()


# ---- Renewal (as good as new) -----------------------------------------------------------

_DIST_CLASS = {"weibull": "Weibull", "lognormal": "LogNormal", "gamma": "Gamma", "exponential": "Exponential"}


def _plain_renewal_script(doc, df: pd.DataFrame) -> str:
    spec = doc.spec or {}
    mapping = spec.get("mapping") or {}
    opts = extra.clean_options("renewal", spec.get("options"))
    inputs = rec.build_inputs(df, mapping)
    gaps, c, _ = extra.renewal_gaps(inputs)
    cls = _DIST_CLASS[opts["dist"]]
    age = float(np.max(np.asarray(extra.with_end_rows(inputs)["x"], dtype=float))) / 10
    notes = [
        f"Model: {extra.model_name('renewal', opts)}: every repair leaves the system as good as new, so each "
        "time between failures comes from one distribution.",
        "Each row is one time between failures: from new to a system's first failure, from each failure to "
        "the next, and from its last failure to the end of its record (censored = 1, still running).",
    ]
    lines = _common_head(doc, "a repairable-system model (renewal, as good as new)", notes, [])
    lines += [f"{cls} = surpyval.{cls}", "",
              "# The times between failures, after the app's preparation.",
              *px.csv_block("GAPS", pd.DataFrame({"gap": gaps, "censored": c.astype(int)})), "",
              'gaps = pd.read_csv(io.StringIO(GAPS))',
              "",
              "# Fit the distribution by maximum likelihood: the renewal process's likelihood.",
              "with warnings.catch_warnings(), np.errstate(all='ignore'):",
              "    warnings.simplefilter('ignore')",
              f"    model = {cls}.fit(gaps['gap'].to_numpy(dtype=float), gaps['censored'].to_numpy(dtype=int), "
              "unit=MODEL_UNIT)",
              "",
              "# The Next failure card's system: its time since its last repair (as good as new) and the stretch",
              "# ahead. Change them to the system's age now and the stretch you ask about.",
              f"AGE = {px.num(age)}", f"AHEAD = {px.num(age)}", f"LIFE_FITTER = {cls}",
              *_PLAIN_RENEWAL_REPORT]
    return px.assemble(lines)


_PLAIN_RENEWAL_REPORT = '''
for name, value in zip(model.parameter_names, np.asarray(model.params, dtype=float)):
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        lo, hi = (float(v) for v in np.ravel(model.param_cb(name, alpha_ci=1 - LEVEL)))
    print_interval(f"Parameter {name}", float(value), lo, hi)

# The mean time between failures: in a renewal process failures come on
# average once per mean gap in the long run. Its 90% one-sided lower bound.
with warnings.catch_warnings(), np.errstate(all="ignore"):
    warnings.simplefilter("ignore")
    lower = float(np.ravel(model.mean_cb(alpha_ci=1 - LEVEL, bound="lower"))[0])
print_bound("Mean time between failures", float(model.mean()), lower, unit=UNIT)
print_value("AIC", float(model.aic()))

# The next failure from the system's time since its last repair: the gap's
# survival from AGE on, sf(AGE + x) / sf(AGE).
LIFE = np.s_[:]


def SF_AHEAD(m):
    return lambda x: np.asarray(m.sf(AGE + np.asarray(x, dtype=float)), dtype=float) / float(np.ravel(m.sf(AGE))[0])


def WITH_LIFE(row):
    return LIFE_FITTER.from_params([float(v) for v in row])

# A system's next failure (the Calculator's "Next failure" card): a system
# that has run AGE with no failure since has had no repair yet, so the repair
# parameter doesn't change it; the chance of a failure in the next AHEAD and
# the median time to it come from the life parameters. Their 90% one-sided
# bounds (an upper bound on the chance, a lower bound on the time) come from
# 2,000 draws of the life parameters from their block of the fit's
# covariance (normal on the log scale for a positive one, seed 0), as the
# app's do.
def next_failure(sf_ahead):
    h = max(AGE, 1.0)
    for _ in range(40):
        grid = np.linspace(0.0, h, 2000)
        sf = np.ravel(np.asarray(sf_ahead(grid), dtype=float))
        if sf[-1] < 1e-4:
            break
        h *= 2.0
    chance = 1.0 - float(np.ravel(np.asarray(sf_ahead(np.array([AHEAD])), dtype=float))[0])
    return chance, float(np.interp(0.5, sf[::-1], grid[::-1]))


chance, median = next_failure(SF_AHEAD(model))
chance_up = median_low = None
try:
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore")
        cov = np.asarray(model.covariance(), dtype=float)
        life = np.asarray(model.params, dtype=float)[LIFE]
        sub = cov[LIFE, LIFE]
        logs = life > 0
        J = np.where(logs, 1.0 / np.where(logs, life, 1.0), 1.0)
        sub = sub * np.outer(J, J)
        centre = np.where(logs, np.log(np.where(logs, life, 1.0)), life)
        draws = np.random.default_rng(0).multivariate_normal(centre, (sub + sub.T) / 2.0, size=2000,
                                                              check_valid="raise", method="eigh")
        draws = np.where(logs, np.exp(draws), draws)
        pairs = []
        for row in draws:
            try:
                pairs.append(next_failure(SF_AHEAD(WITH_LIFE(row))))
            except Exception:
                continue
        pairs = np.array(pairs, dtype=float)
    ok_c, ok_m = pairs[np.isfinite(pairs[:, 0]), 0], pairs[np.isfinite(pairs[:, 1]), 1]
    chance_up = float(np.quantile(ok_c, 0.90)) if ok_c.size else None
    median_low = max(0.0, float(np.quantile(ok_m, 0.10))) if ok_m.size else None
except Exception:
    pass
print_value("Next failure: system age", AGE, UNIT)
print_bound(f"Chance of a failure in the next {AHEAD:g}", chance, chance_up, side="upper")
print_bound("Median time to the next failure", median, median_low, unit=UNIT)'''.splitlines()


# ---- Built from parameters (no data) ---------------------------------------------------


def _params_script(doc) -> str:
    spec = doc.spec or {}
    model_id = spec.get("model_id", "crow_amsaa")
    values = [float(p["value"]) for p in spec.get("params") or []]
    horizon = float(spec.get("horizon") or (doc.results or {}).get("horizon") or 0)
    cls = _NHPP_CLASS[model_id]
    notes = [
        f"Model: {rec.MODELS[model_id]['name']}, built from parameters typed in (no data, so no intervals).",
        "The parameters were entered as Crow-AMSAA's alpha (scale) and beta (shape).",
    ]
    lines = _common_head(doc, "a repairable-system model from known parameters", notes, [cls])
    lines += [f"ALPHA, BETA = {px.num(values[0])}, {px.num(values[1])}  # as entered: scale and shape",
              f"HORIZON = {px.num(horizon)}  # the rates are worked out at this time"]
    if model_id == "duane":
        lines += ["# SurPyval's Duane takes (shape, b) with b = scale ** -shape.",
                  "params = [BETA, ALPHA ** (-BETA)]"]
    else:
        lines += ["params = [ALPHA, BETA]"]
    lines += [
        f"model = {cls}.from_params(params, unit=MODEL_UNIT)",
        "for name, value in zip(model.parameter_names, params):",
        '    print_value(f"Parameter {name}", value)',
        "with np.errstate(all='ignore'):",
        "    rocof = float(np.ravel(np.asarray(model.iif(np.array([HORIZON])), dtype=float))[0])",
        'print_value("ROCOF at horizon", rocof)',
        'print_value("MTBF at horizon", 1.0 / rocof if rocof > 0 else None, UNIT)',
    ]
    return px.assemble(lines)


# ---- Fault-count models: Jelinski-Moranda, Littlewood-Verrall ------------------------


def _fault_count_script(doc, df: pd.DataFrame) -> str:
    from backend import recurrent_software as software

    spec = doc.spec or {}
    model_id = spec.get("model_id")
    x, c = software._one_campaign(rec.build_inputs(df, spec.get("mapping") or {}), model_id)
    cls = {"jelinski_moranda": "JelinskiMoranda", "littlewood_verrall": "LittlewoodVerrall"}[model_id]
    notes = [f"Model: {software.FAULT_COUNT[model_id]['name']}, fitted to one test campaign's failure times.",
             "Each row is a failure (censored = 0), or the end of testing after the last one (censored = 1)."]
    lines = _common_head(doc, "a software reliability model (failures in testing)", notes, [cls])
    frame = pd.DataFrame({"time": x, "censored": c})
    lines += ["# The campaign, after the app's preparation.", *px.csv_block("EVENTS", frame), ""]
    lines += [
        'events = pd.read_csv(io.StringIO(EVENTS))',
        'x = events["time"].to_numpy(dtype=float)',
        'c = events["censored"].to_numpy(dtype=int)',
        'print_value("Failures", int(np.sum(c == 0)))',
        "",
        "# Fit the model by maximum likelihood.",
        "with warnings.catch_warnings():",
        '    warnings.simplefilter("ignore")',
        f"    model = {cls}.fit(x, c=c, unit=MODEL_UNIT)",
        f"MODEL_ID = {model_id!r}",
        *_FAULT_COUNT_REPORT,
    ]
    return px.assemble(lines)


_FAULT_COUNT_REPORT = '''

def pair(values):
    """A 90% two-sided interval; an infinite upper end is no limit (None)."""
    a = np.ravel(np.asarray(values, dtype=float))
    return (float(a[0]), float(a[1]) if np.isfinite(a[1]) else None)


with warnings.catch_warnings(), np.errstate(all="ignore"):
    warnings.simplefilter("ignore")
    for name, value in zip(model.parameter_names, np.ravel(np.asarray(model.params, dtype=float))):
        try:
            lo, hi = pair(model.param_cb(name, alpha_ci=1 - LEVEL))
        except Exception:
            lo = hi = None
        print_interval(f"Parameter {name}", float(value), lo, hi)
    rate = float(model.current_rate())
    print_value("Failure rate now", rate)
    print_value("MTBF now", float(model.mtbf()), UNIT)
    if MODEL_ID == "jelinski_moranda":
        # Likelihood-ratio bounds; the number of faults is a whole number.
        print_interval("Failure rate now (interval)", rate, *pair(model.current_rate_cb(alpha_ci=1 - LEVEL)))
        print_interval("Faults expected in all", float(model.N), *pair(model.param_cb("N", alpha_ci=1 - LEVEL)))
        print_interval("Faults left", float(model.remaining_faults()),
                       *pair(model.remaining_faults_cb(alpha_ci=1 - LEVEL)))
        # Each fault is found by t with chance 1 - exp(-phi t): 95% of them by -log(0.05) / phi.
        lo, hi = pair(model.param_cb("phi", alpha_ci=1 - LEVEL))
        k = -np.log(0.05)
        print_interval("Testing to find 95% of all faults", k / model.phi, k / hi if hi else None,
                       k / lo if lo else None, unit=UNIT)'''.splitlines()


def export_python(db, model, owners=None) -> tuple[str, str]:
    """``(filename, source)``: a script that refits the saved repairable
    model ``model`` (a ``RecurrentModelDoc``) from its data and prints the
    page's numbers. Raises :class:`FitError` when its data is gone."""
    spec = model.spec or {}
    name = px.filename(model.name, "repairable_model")
    if spec.get("params_only") or not model.dataset_id:
        return name, _params_script(model)
    dataset = datasets_service.get_dataset(db, model.dataset_id, owner_id=model.owner_id)
    if dataset is None:
        raise FitError("This model's dataset is gone, so there's no data to put in the script.")
    df = datasets_service.load_dataframe(dataset)
    given = spec.get("mapping") or {}
    if given.get("one_stream") or given.get("same_ids"):  # every row one stream, or ids typed two ways: as the fit read them
        df, mapping = rec.one_stream(df, spec["mapping"])
        spec = {**spec, "mapping": mapping}
        model = model.model_copy(update={"spec": spec})
    if spec.get("systems"):  # fitted to some systems only: the script's data is theirs
        df, _ = rec_systems.only_systems(df, spec.get("mapping") or {}, spec["systems"])
    if spec.get("record_end") is not None:  # a typed end of test: the column it stands for
        df, mapping = rec.with_record_end(df, spec.get("mapping") or {}, spec["record_end"])
        model = model.model_copy(update={"spec": {**spec, "mapping": mapping}})
    # Blank failure modes aren't failures (no status column), as the fit reads them.
    spec = model.spec or {}
    df, mapping, n_blank = blank_modes_not_failures(df, spec.get("mapping") or {})
    df, mapping, added = rec.with_event_free(df, mapping, spec.get("windows"))
    if n_blank or added:
        model = model.model_copy(update={"spec": {**spec, "mapping": mapping}})
    model_id = spec.get("model_id", "crow_amsaa")
    if spec.get("fit_best"):
        return name, _with_ranking(_script_for(model, df, model_id), model, df)
    return name, _script_for(model, df, model_id)


def _script_for(model, df: pd.DataFrame, model_id: str) -> str:
    from backend import recurrent_software as software

    if model_id in rec.MODELS:
        return _nhpp_script(model, df)
    if model_id in software.FAULT_COUNT:
        return _fault_count_script(model, df)
    if model_id == "pi_nhpp":
        return _regression_script(model, df)
    if model_id == "renewal":
        return _plain_renewal_script(model, df)
    if model_id in _RENEWAL_CALL:
        return _renewal_script(model, df)
    raise FitError(f"Download as Python doesn't cover “{model_id}” models yet.")


def _with_ranking(source: str, doc, df: pd.DataFrame) -> str:
    """A Fit best model's script, then the ranking it was chosen from: every
    candidate fitted to the same events and its AIC printed."""
    mapping = (doc.spec or {}).get("mapping") or {}
    data = extra.with_end_rows(rec.build_inputs(df, mapping))
    if "c" not in data:
        data["c"] = np.zeros(np.size(data["x"]), dtype=int)
    lines = ["", "", "# ---- Fit best: every candidate fitted to the same events, ranked by AIC ----",
             "# AIC = 2k - 2 log-likelihood (k parameters); lower is better. The app's ranking.",
             "from surpyval.recurrent import ARA, ARI, CoxLewis, CrowAMSAA, GeneralizedOneRenewal, "
             "GeneralizedRenewal, GoelOkumoto, HPP, InflectionS, MusaOkumoto, YamadaDelayedS",
             *px.csv_block("BEST_EVENTS", _frame(data)), *_BEST_REPORT]
    return source.rstrip("\n") + "\n" + px.assemble(lines)


_BEST_REPORT = '''
best_events = pd.read_csv(io.StringIO(BEST_EVENTS), dtype={"system": str}, keep_default_na=False)
bx = best_events["time"].to_numpy(dtype=float)
bi = best_events["system"].to_numpy()
bc = best_events["censored"].to_numpy(dtype=int)
kw = {"i": bi, "c": bc}


def gaps_of(x, i, c):
    """Each system's times between failures, its last one to the end of its record censored."""
    order = np.lexsort((c, x, i))
    x, i, c = x[order], i[order], c[order]
    g, gc = [], []
    for sys_id in dict.fromkeys(i.tolist()):
        prev = 0.0
        for t, cc in zip(x[i == sys_id], c[i == sys_id]):
            if t - prev > 0 or cc == 0:
                g.append(t - prev)
                gc.append(cc)
            prev = t
    return np.array(g), np.array(gc)


gx, gc = gaps_of(bx, bi, bc)
CANDIDATES = {
    "Crow-AMSAA (NHPP)": lambda: CrowAMSAA.fit(bx, **kw),
    "Homogeneous Poisson (HPP)": lambda: HPP.fit(bx, **kw),
    "Goel-Okumoto (NHPP)": lambda: GoelOkumoto.fit(bx, **kw),
    "Cox-Lewis (log-linear NHPP)": lambda: CoxLewis.fit(bx, **kw),
    "Yamada delayed S-shaped (NHPP)": lambda: YamadaDelayedS.fit(bx, **kw),
    "Inflection S-shaped (NHPP)": lambda: InflectionS.fit(bx, **kw),
    "Musa-Okumoto (NHPP)": lambda: MusaOkumoto.fit(bx, **kw),
    "Generalised renewal (Kijima I)": lambda: GeneralizedRenewal.fit(bx, kijima="i", **kw),
    "Generalised renewal (Kijima II)": lambda: GeneralizedRenewal.fit(bx, kijima="ii", **kw),
    "Arithmetic reduction of age (ARA, last 2 repairs)": lambda: ARA.fit(bx, m=2, **kw),
    "Arithmetic reduction of intensity (ARI, last repair)": lambda: ARI.fit(bx, m=1, baseline=CrowAMSAA, **kw),
    "G1 renewal (geometric gaps)": lambda: GeneralizedOneRenewal.fit(bx, **kw),
    "Renewal (as good as new), Weibull gaps": lambda: surpyval.Weibull.fit(gx, gc),
    "Renewal (as good as new), lognormal gaps": lambda: surpyval.LogNormal.fit(gx, gc),
    "Renewal (as good as new), gamma gaps": lambda: surpyval.Gamma.fit(gx, gc),
}
for label, make in CANDIDATES.items():
    try:
        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.simplefilter("ignore")
            m = make()
            aic = float(m.aic())
    except Exception as exc:
        print(f"AIC {label}: could not be fitted ({exc})")
        continue
    print_value(f"AIC {label}", aic)'''.splitlines()


