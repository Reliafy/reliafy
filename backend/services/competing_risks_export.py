"""Download as Python for a model fitted by failure mode (competing risks).

The script embeds the data as the app read it (one time per unit, its failure mode, blank while still
running), makes the same SurPyval calls, and prints the page's numbers: each mode's chance of failing by
the horizon with its 90% band, the chance from any mode, each mode's own Weibull, the B10 with each mode
eliminated, Gray's test when groups were compared, and the regression by mode when there is one.
"""
from __future__ import annotations

import pandas as pd

from backend import competing_risks as cr
from backend.schema import Model
from backend.services import model_export as mx
from backend.services import python_export as px

_DATA_WORDS = [
    "  x      the time it failed, or was last seen running",
    "  mode   the failure mode; blank for a unit still running",
    "  n      how many units the row stands for",
]

_READ = '''
data = pd.read_csv(io.StringIO(DATA), dtype={"mode": str, "group": str}, keep_default_na=False)
x = data["x"].to_numpy(dtype=float)
n = data["n"].to_numpy(dtype=float)
e = np.array([mode or None for mode in data["mode"]], dtype=object)
c = np.array([0 if mode else 1 for mode in e])  # 0 = failed, 1 = still running
'''.strip("\n").splitlines()

_INCIDENCE = '''
# The chance of failing from each mode by the horizon, while the other modes still act
# (cumulative incidence, Aalen-Johansen). No distribution is assumed. The bands are 90% two-sided.
model = CompetingRisks.fit(x, e, c, n, how="Kaplan-Meier")
print("Chance of failing by", fmt(HORIZON), UNIT)
for mode in MODES:
    chance = float(np.ravel(model.cif([HORIZON], mode))[0])
    low, high = np.ravel(model.cb([HORIZON], mode, on="cif", alpha_ci=0.10))
    print_interval(f"{mode} (chance)", chance, low, high)
low, high = np.ravel(KaplanMeier.fit(x, c=c, n=n).cb([HORIZON], on="ff", alpha_ci=0.10))
print_interval("any mode (chance)", float(np.ravel(model.ff([HORIZON]))[0]), low, high)


def weibull(failed):
    """A Weibull fitted to the failures in `failed`; every other row counts as still running
    at its time. Returns the fit and its B10 with the 90% one-sided lower bound."""
    fit = Weibull.fit(x, c=np.where(failed, 0, 1), n=n)
    b10 = float(np.ravel(fit.qf(np.array([0.10])))[0])
    lower = float(np.ravel(fit.quantile_cb(np.array([0.10]), alpha_ci=0.10, bound="lower"))[0])
    return fit, b10, lower


# Each mode's own Weibull: the life if it were the only mode.
print()
for mode in MODES:
    failed = np.array([m == mode for m in e])
    if n[failed].sum() < 2:
        print(f"{mode}: one failure, too few to fit a life to")
        continue
    fit, b10, lower = weibull(failed)
    fill_covariance(fit)
    errors = standard_errors(fit, 2)
    for name, value, se, (low_limit, high_limit) in zip(Weibull.parameter_names, fit.params, errors, Weibull.bounds):
        print_interval(f"{mode} {name}", value, *interval(value, se, low_limit, high_limit))
    print_bound(f"{mode} B10", b10, lower, unit=UNIT)
'''.strip("\n").splitlines()

_ELIMINATED = '''

# The B10 if one mode were eliminated: its failures count as still running at the time they failed.
# "Now" is one Weibull fitted to every mode's failures, so the two compare like with like.
print()
_, b10, lower = weibull(c == 0)
print_bound("Now B10", b10, lower, unit=UNIT)
for mode in MODES:
    failed = np.array([m is not None and m != mode for m in e])
    if n[failed].sum() < 2:
        continue
    _, b10, lower = weibull(failed)
    print_bound(f"No {mode} B10", b10, lower, unit=UNIT)
'''.strip("\n").splitlines()

_GRAY = '''

# Do the modes differ between the groups? Gray's test, one p-value per mode.
print()
group = data["group"].to_numpy(dtype=object)
for mode in MODES:
    print_value(f"{mode} Gray p-value", gray_test(x, e, group, event=mode, c=c, n=n).p_value)
'''.strip("\n").splitlines()

_REGRESSION = '''

# The regression by failure mode: each covariate's coefficient and its ratio, exp(coefficient).
print()
frame = data[COVARIATES].apply(pd.to_numeric, errors="coerce").assign(x=x, e=e, c=c, n=n)
regression = CompetingRisksProportionalHazards.fit_from_df(
    frame, x_col="x", e_col="e", Z_cols=COVARIATES, c_col="c", n_col="n", model=REGRESSION)
for mode, row in regression.event_idx_map.items():
    for covariate, coefficient in zip(COVARIATES, np.reshape(regression.betas, (-1, len(COVARIATES)))[row]):
        print_value(f"{mode}, {covariate} coefficient", coefficient)
        print_value(f"{mode}, {covariate} ratio", np.exp(coefficient))
'''.strip("\n").splitlines()


def script(model: Model, df: pd.DataFrame) -> str:
    """The script for a model fitted by failure mode, from the data it was fitted to."""
    spec, results = model.spec or {}, model.results or {}
    entry = cr.CR_MODELS[spec.get("distribution_id") or model.distribution_id or cr.NONPARAMETRIC_ID]
    unit = mx._unit_words(model)
    # mx.prepare drops the two keys only a failure-mode fit uses, so they are put back.
    extra = {k: v for k, v in (spec.get("mapping") or {}).items() if k in cr.EXTRA_KEYS and v}
    df, mapping, _, notes = mx.prepare(df, spec, results.get("unit") or spec.get("unit"))
    prep = cr.prepare(df, {**mapping, **extra})
    data = pd.DataFrame({"x": prep["x"], "mode": [m or "" for m in prep["e"]], "n": prep["n"]})
    words = list(_DATA_WORDS)
    if prep["group"] is not None:
        data["group"] = prep["group"]
        words.append("  group  the group it belongs to")
    covariates = list(spec.get("covariates") or []) if entry["regression"] else []
    for col in covariates:
        data[col] = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
    gray = (results.get("gray") or {}).get("available")
    several = len(prep["causes"]) > 1
    imports = ["CompetingRisks", "KaplanMeier", "Weibull"]
    if gray:
        imports.append("gray_test")
    if covariates:
        imports.append("CompetingRisksProportionalHazards")
    body = [
        "# The data, one row per unit (or group of identical units):",
        *[f"# {w}" for w in words],
        *px.csv_block("DATA", data),
        f"UNIT = {unit!r}",
        f"MODES = {px.literal(list(prep['causes']))}",
        f"HORIZON = {px.num(results.get('horizon') or cr.nice_time(float(prep['x'][prep['c'] == 0].max())))}",
        *([f"COVARIATES = {px.literal(covariates)}", f"REGRESSION = {entry['regression']!r}"] if covariates else []),
        "",
        *_READ,
        "",
        *_INCIDENCE,
        *(_ELIMINATED if several else []),
        *(_GRAY if gray else []),
        *(_REGRESSION if covariates else []),
    ]
    return px.assemble(
        px.header(model.name, "life data by failure mode (competing risks).", notes=notes, unit=unit),
        mx._imports(*imports), px.PRINT_HELPERS, [""], mx._WALD, ["", ""], body)
