"""Fitting life data (analyse fit, change model_fit), with the censoring checks, and per-demand and
zero-failure estimates.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import re
from typing import Annotated, Any, Literal, Optional, Union

import pandas as pd
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field

from backend.optional import noted
from backend import competing_risks
from backend import correlated_lives
from backend import fitting
from backend import two_clocks
from backend.regression_diagnostics import COX_KEY
from backend import storage
from backend.fitting import FitError
from backend.services import dataset_reading
from backend.services import datasets as datasets_service
from backend.services import models as models_service

from backend.mcp.context import _db, _url
from backend.mcp.plans import _cap
from backend.mcp.registry import _pointer

from backend.mcp.actions._shared import CoxOptions, DemandBatch, _DemandBatches, _DemandConfidence
from backend.mcp.actions.model_summaries import _fit_lead, _fit_summary
from backend.mcp import auth as _auth


_FitDistribution = Annotated[str, Field(
    description="A distribution id — weibull, exponential, normal, lognormal, gamma, loglogistic, "
                "expo_weibull, gumbel, logistic, … — or 'best' to fit every plain (unbounded) distribution and "
                "keep the lowest-AIC one. Bounded: beta (data in 0–1), beta4, uniform. Counts to failure (1, 2, "
                "…): discrete_weibull, geometric, …, discretized_lognormal, discretized_gamma, "
                "discretized_loglogistic, or 'best_discrete' to rank them all. Flexible spline: royston_parmar. Regression ids need covariates and a "
                "dataset: weibull_ph, weibull_aft, …, cox_ph, and the semi-parametric additive_hazards "
                "(Lin-Ying), proportional_odds and buckley_james; shared frailty (weibull_frailty, "
                "exponential_frailty, lognormal_frailty, gamma_frailty, cox_frailty) also needs group_column. "
                "competing_risks fits life data by failure mode (with causes / cause_column); "
                "competing_risks_cox and competing_risks_fine_gray add covariates per mode. Cure regression "
                "(weibull_cure, lognormal_cure, loglogistic_cure, exponential_cure, gamma_cure): covariates on "
                "the share that ever fails and on the life. correlated_lives: two or more lives of one unit "
                "joined by a copula, with lives and a dataset.")]
# Inline data: at most this many rows (larger data goes in a dataset).
_INLINE_MAX_ROWS = 20_000

_FitData = Annotated[Optional[list[float]], Field(
    max_length=_INLINE_MAX_ROWS,
    description="Inline failure/suspension times, one per unit (the interval's lower bound when data_right is "
                "given). Give this OR dataset_id.")]
_FitCensored = Annotated[Optional[list[int]], Field(
    max_length=_INLINE_MAX_ROWS,
    description="Censoring flag per time in `data`: 0 = FAILED at that time, 1 = still running "
                "(right-censored / suspended), -1 = left-censored (found failed at that time, having failed "
                "at some unknown earlier time), 2 = interval-censored (failed somewhere between data and "
                "data_right). Omit when every time is a failure.")]
_FitDataRight = Annotated[Optional[list[float]], Field(
    max_length=_INLINE_MAX_ROWS,
    description="Interval censoring: each row's upper bound, with `data` as the lower bound — e.g. the "
                "inspection that found it failed, with `data` the last one it passed. Interval rows take flag "
                "2; other rows repeat their time here. Without `censored`, equal bounds read as failures and "
                "unequal ones as intervals.")]
_FitTruncLeft = Annotated[Optional[Union[float, list[Optional[float]]]], Field(
    description="Left truncation (delayed entry): the age at which a unit came under observation, e.g. units "
                "already in service when records began. One number for every row, or one per row (null = not "
                "truncated). The fit conditions on survival to that age instead of treating the unit as new.")]
_FitTruncRight = Annotated[Optional[Union[float, list[Optional[float]]]], Field(
    description="Right truncation: the age beyond which a unit couldn't have been observed (a later failure "
                "would never have been recorded). One number for every row, or one per row (null = not "
                "truncated).")]
_FitMpp = Annotated[Optional[dict[str, str]], Field(
    description="method MPP only: {\"plotting_position\": Nelson-Aalen (default) | Median (Benard median "
                "ranks) | Kaplan-Meier | Fleming-Harrington | Mean | Blom | Hazen | Filliben, \"regress\": "
                "\"y_on_x\" (default) | \"x_on_y\" (as most desktop Weibull tools)}.")]
_FitMethod = Annotated[Optional[Literal["MLE", "MPS", "MPP", "MSE", "MOM"]], Field(
    description="Fit method (default MLE, maximum likelihood): MPP = probability-plot "
                "regression (choose its plotting position and direction with `mpp`), MPS = maximum product spacing, MSE = least squares against the empirical CDF, "
                "MOM = method of moments. MOM takes no censoring or truncation, MSE no truncation, and "
                "interval-censored data needs MLE or MSE.")]
_FitCounts = Annotated[Optional[list[int]], Field(
    max_length=_INLINE_MAX_ROWS,
    description="Optional count per row of `data` (identical units sharing that time and flag).")]
_FitInvert = Annotated[bool, Field(
    description="True when the censoring flags use the opposite convention (1 = failed, 0 = running); "
                "Reliafy flips the 0/1 flags before fitting (-1 and 2 are left as is).")]
_FitDataset = Annotated[Optional[str], Field(
    description="A saved dataset (list kind datasets) instead of inline data.")]
_FitTimeCol = Annotated[Optional[str], Field(description=(
    "Dataset column holding the times. Omit to use the dataset's reading (get kind dataset shows it)."))]
_FitCensorCol = Annotated[Optional[str], Field(description="Dataset column holding the censoring flags (0 = failed, "
                                                             "1 = running, -1 = left-censored, 2 = "
                                                             "interval-censored).")]
_FitCountCol = Annotated[Optional[str], Field(description="Dataset column holding counts.")]
_FitTimeRightCol = Annotated[Optional[str], Field(
    description="Interval censoring: the column holding each row's upper bound, with time_column as the lower "
                "bound. Interval rows take flag 2; other rows repeat their time in both columns. Works for "
                "plain distributions and for parametric regression models with covariates (not Cox PH).")]
_FitTruncLeftCol = Annotated[Optional[str], Field(
    description="Column holding each row's left-truncation age (delayed entry: the age it came under "
                "observation; blank = not truncated).")]
_FitSecondClock = Annotated[Optional[list[float]], Field(
    description="Two clocks: each unit's second measure of use (starts, cycles, landings...) beside its time in "
                "data, at its failure or now. With a *_two_clock distribution.")]
_FitSecondClockCol = Annotated[Optional[str], Field(
    description="Two clocks: the dataset column of each unit's second measure of use. With a *_two_clock "
                "distribution.")]
_FitSecondClockUnit = Annotated[Optional[str], Field(
    description="Two clocks: the second clock's unit, plural (cycles, landings, starts); default from its "
                "column's name.")]
_FitTruncRightCol = Annotated[Optional[str], Field(
    description="Column holding each row's right-truncation age (blank = not truncated).")]
_FitCovariates = Annotated[Optional[list[str]], Field(
    description="Dataset covariate columns — regression (proportional-hazards etc.) distributions only.")]
_FitIdCol = Annotated[Optional[str], Field(
    description="Covariates that change over time (a pump's load stepping between levels; regression models "
                "and a dataset only): the column naming each item. Then each row is one stretch of an item's "
                "life — time_column its start and time_right_column its stop, with censor_column 0 on the "
                "stretch that ended in a failure and 1 otherwise — or, with time_column alone, a timeline: "
                "each row's covariates take effect at its time and hold until the item's next row, whose last "
                "row is the failure (0) or removal (1). The result adds `tvc`: the layout, the items, rows and "
                "failures, and a plain reading per coefficient; analyse reliability_at's "
                "covariate_schedule then evaluates it along a schedule.")]
_FitUnit = Annotated[Optional[str], Field(description="Time unit of the data, e.g. 'hours', 'cycles', 'km'.")]
_FitCovariateUnits = Annotated[Optional[dict[str, str]], Field(
    description="Optional: the unit of each covariate, e.g. {\"temp_C\": \"°C\", \"load\": \"kN\"} — regression "
                "fits only. Shown with the coefficients (per unit of the covariate) and the covariate inputs, and "
                "kept with a saved model.")]
_FitCoxOptions = Annotated[Optional[CoxOptions], Field(
    description="cox_ph only, with a dataset: the tie method, a column to stratify on and a column to cluster the "
                "robust standard errors by.")]
# One parameter, two models (#177 / #179): the app maps them to different
# roles (``g`` for competing risks, ``group`` for a shared frailty).
_FitGroupColumn = Annotated[Optional[str], Field(
    description="With dataset_id, a column of groups (site, batch, supplier, unit). Shared-frailty models "
                "(…_frailty): the column naming each row's group — the units that share a frailty. The fit "
                "reports frailty.theta (the spread between groups, with a 90% interval: one reaching 0 means the "
                "groups may not differ) and each group's frailty (above 1 = fails sooner than average). Competing "
                "risks (competing_risks…): the groups to compare each failure mode across with Gray's test.")]
_FitIncludeMixtures = Annotated[bool, Field(
    description="With distribution='best' only: let two-component Weibull and LogNormal mixtures compete "
                "with the single distributions (two failure modes in one dataset, an S-curve on probability "
                "paper). The single distributions keep their usual AIC ranking; BIC decides only whether the "
                "best mixture beats the best single distribution (then it is listed first, else the mixtures "
                "follow the singles), and selection_summary says so in plain words. A winning mixture comes "
                "with mixture_summary, the two modes in plain words. Slower, so off by default.")]
_FitCriterion = Annotated[Optional[Literal["aic", "aic_c", "bic", "neg_ll"]], Field(
    description="With distribution='best' only: the score the distributions are ranked by, lower is better. "
                "aic (default); aic_c (AIC corrected for few failures); bic (a heavier penalty on parameters, "
                "favours simpler distributions); neg_ll (negative log-likelihood, no penalty at all: favours "
                "the most flexible). The result's selection lists each candidate's parameter count, score and "
                "delta to the best (under 2 is a tie), any it skipped and why, and guidance in words.")]


class LifeColumn(BaseModel):
    column: str = Field(description="The dataset column of this life's times (failed, or still running).")
    censor_column: Optional[str] = Field(
        default=None, description="Its status column: 0 = failed, 1 = still running (as censor_column). Blank: "
                                  "every row failed.")
    distribution: Optional[Literal["best", "weibull", "lognormal", "exponential", "gamma", "loglogistic", "normal"]] = \
        Field(default=None, description="This life's distribution (default weibull; best: the lowest AIC on this "
                                        "life alone).")


_FitLives = Annotated[Optional[list[LifeColumn]], Field(
    min_length=2, max_length=6,
    description="distribution='correlated_lives' with dataset_id: every life of the unit, one column each (the "
                "left and right brake, say), one row per unit; in place of time_column / censor_column.")]
_FitCopula = Annotated[Optional[Literal["best", "gaussian", "student_t", "frank", "clayton", "gumbel", "joe",
                                         "gumbel_survival", "clayton_survival", "joe_survival"]],
                       Field(description="correlated_lives: the copula (default best, the lowest AIC). Frank, "
                                         "Clayton, Gumbel and Joe (and their _survival turns, for early failures "
                                         "together) join two lives only.")]


_FitFrailtyFamily = Annotated[Optional[Literal["gamma", "lognormal"]], Field(
    description="Shared-frailty models (…_frailty) except cox_frailty: the distribution of the shared frailty "
                "itself. gamma (default) or lognormal (heavier tail: a few very frail groups weigh less).")]


_FitCauses = Annotated[Optional[list[Optional[str]]], Field(
    description="Competing risks (distribution='competing_risks'): the failure mode of each time in `data`, "
                "null for a unit still running — e.g. [\"bearing\", \"seal\", null]. The modes compete: each "
                "mode's cumulative incidence is the chance of failing from it with the others acting.")]
_FitGroups = Annotated[Optional[list[str]], Field(
    description="Competing risks only: a group per time in `data` (site, supplier). Adds Gray's test per "
                "failure mode — does each mode's chance differ between the groups?")]
_FitCauseCol = Annotated[Optional[str], Field(
    description="Competing risks (distribution='competing_risks'): the dataset column naming each failure's "
                "mode, blank for a unit still running.")]


def _mcp_fit_error(exc: FitError, c_invert: bool) -> FitError:
    """A fitting error reworded for an MCP caller: the app's remedy ("tick
    'My censor column uses 1 = failed'") becomes the c_invert parameter, and
    SurPyval's interval-censoring complaints name these tools' inputs."""
    hint = ("You passed c_invert=true, so the flags were flipped before fitting — if the data already uses "
            "0 = failed, drop c_invert." if c_invert else
            "If your flags mark failures with a 1, pass c_invert=true rather than rewriting the data.")
    text = str(exc).replace(fitting.CENSOR_INVERT_HINT, hint)
    text = text.replace(fitting.PRIOR_WAY, f"{fitting.PRIOR_WAY}, analyse bayes_update")
    text = text.replace(fitting.PER_CHECK_WAY, f"{fitting.PER_CHECK_WAY}, analyse fit_per_demand")
    text = text.replace("clear the 1 = failed option", "drop c_invert")
    if "Censoring value must only be one of" in text:
        text = ("Censoring flags must each be 0 (failed at that time), 1 (still running: right-censored), "
                "-1 (left-censored: failed at some unknown time before it) or 2 (interval-censored: failed "
                "between two times — give the upper bound in data_right, or time_right_column with a "
                "dataset); the data has other values. Units that came under observation late (delayed "
                "entry) are truncation, not a flag: use trunc_left / trunc_right (or trunc_left_column / "
                "trunc_right_column).")
    elif "not interval censored but has interval window" in text:
        text = ("A row's two times differ (an interval) but its censoring flag isn't 2. Flag interval rows 2; "
                "failed, right- and left-censored rows repeat their time as the upper bound.")
    elif "only works with Turnbull heuristic" in text:
        text = "MPP can't fit left- or interval-censored data; use MLE (the default) or MSE."
    return FitError(text)


# A censor column named like a failure flag ("failed", "is_failure", "Status")
# usually holds 1 = failed — the opposite of Reliafy's convention (#190).
_FAILURE_FLAG_WORDS = {"fail", "failed", "fails", "failure", "failures", "failing", "event", "events", "status",
                       "broken", "broke", "dead", "death", "died", "fault", "faulted", "faulty", "defect",
                       "defective", "rejected", "reject"}
_CENSOR_WORDS = {"censor", "censored", "censoring", "cens", "suspended", "suspension", "suspensions", "running",
                 "survived", "survival", "alive", "right", "rc"}


def _sounds_like_failure_flag(column: str) -> bool:
    """Whether a column name reads as "1 = failed" (and not as a censoring flag)."""
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", column or "").lower()
    words = set(re.findall(r"[a-z]+", spaced))
    return bool(words & _FAILURE_FLAG_WORDS or "fail" in spaced) and not words & _CENSOR_WORDS


def _censor_counts(df: pd.DataFrame, mapping: dict, invert: bool) -> Optional[dict]:
    """The failures and censored units a fit used (after any c_invert), so
    the caller can check them against what the user described (#190)."""
    if "c" not in mapping:
        return None
    try:
        c = pd.to_numeric(df[mapping["c"]], errors="coerce")
        n = pd.to_numeric(df[mapping["n"]], errors="coerce") if "n" in mapping else pd.Series(1, index=df.index)
        if invert:
            c = c.map({0: 1, 1: 0}).fillna(c)
        zero = pd.Series(False, index=df.index)
        if "xl" in mapping and "xr" in mapping:
            # SurPyval (0.26) fits a row flagged 2 whose bounds are equal as a
            # failure at that time, as fit_from_df always did: count it so.
            xl = pd.to_numeric(df[mapping["xl"]], errors="coerce")
            xr = pd.to_numeric(df[mapping["xr"]], errors="coerce")
            zero = (c == 2) & (xl == xr)
            c = c.where(~zero, 0)
        out = {"n_failed": int(n[c == 0].sum()), "n_right_censored": int(n[c == 1].sum()),
               "n_left_censored": int(n[c == -1].sum())}
        if zero.any():
            k = int(n[zero].sum())
            out["note"] = (f"{k} row{'s' if k != 1 else ''} flagged 2 (interval-censored) had equal lower and "
                           "upper bounds, so the fit took them as failures at that time (counted in n_failed). "
                           "If they failed between two times, give the upper bound in data_right / "
                           "time_right_column.")
        if (c == 2).any():
            out["n_interval_censored"] = int(n[c == 2].sum())
        return out
    except (KeyError, TypeError, ValueError):
        return None


def _censor_checks(df: pd.DataFrame, mapping: dict, c_invert: bool, censor_column: Optional[str]) -> dict:
    """``censoring`` counts plus, when the censor column is named like a
    failure flag and c_invert isn't set, a non-blocking warning."""
    out: dict[str, Any] = {}
    counts = _censor_counts(df, mapping, c_invert)
    if counts is not None:
        out["censoring"] = counts
    if censor_column and not c_invert and _sounds_like_failure_flag(censor_column):
        used = (f" This fit used {counts['n_failed']} failures and {counts['n_right_censored']} still running."
                if counts else "")
        out["warning"] = (
            f"The censor column “{censor_column}” sounds like 1 = failed, but Reliafy reads 1 as still running "
            f"(0 = failed).{used} If 1 marks failures in this column, refit with c_invert=true.")
    return out


def _censoring(checks: dict) -> dict:
    return {"censoring": checks["censoring"]} if "censoring" in checks else {}


def _with_censor_checks(summary: dict, checks: dict) -> dict:
    """The fit summary with the censor warning among its warnings."""
    if checks.get("warning"):
        summary = {**summary, "warnings": [*(summary.get("warnings") or []), checks["warning"]]}
    return summary


def _reading_unit(db, dataset, uid: str, time_column: str | None = None) -> str:
    """The time unit a saved dataset's reading gives its x (or xl/xr), for a fit
    from that dataset whose caller named no unit: a model saved without one
    reads as unitless everywhere. "" when the reading has none, or when the
    caller fits another column than the reading's time."""
    if dataset is None:
        return ""
    try:
        reading, _ = dataset_reading.for_dataset_db(db, dataset, _auth._owners(uid))
    except Exception:  # noqa: BLE001 - a reading that can't be made just gives no unit
        noted("mcp.actions.fitting._reading_unit")
        return ""
    if time_column and time_column not in {reading.get(k) for k in ("x", "xl", "xr") if reading.get(k)}:
        return ""
    return str(reading.get("unit") or "").strip()


def _fit(ctx: Context, **inputs) -> dict[str, Any]:
    """Shared body of analyse fit (report only) and change model_fit."""
    try:
        return _fit_body(ctx, **inputs)
    except FitError as exc:
        raise _mcp_fit_error(exc, inputs["c_invert"]) from exc


def _per_row(values, n: int, label: str) -> list:
    """An inline per-row input as a list of ``n``; a single number (allowed
    for truncation) applies to every row."""
    if not isinstance(values, list):
        return [values] * n
    if len(values) != n:
        raise ToolError(f"`{label}` must have one entry per time in `data` ({n}).")
    return list(values)


def _fit_body(ctx: Context, *, distribution, data, censored, counts, c_invert, dataset_id, time_column,
              censor_column, count_column, covariates, unit, data_right, trunc_left, trunc_right,
              time_right_column, trunc_left_column, trunc_right_column, method,
              save: bool, mpp: dict | None = None, name: str | None, include_mixtures: bool = False,
              criterion: str | None = None, frailty_family: str | None = None,
              covariate_units: dict | None = None, cox_options: CoxOptions | None = None,
              id_column: str | None = None, causes=None, groups=None, cause_column=None,
              group_column: str | None = None, second_clock=None,
              second_clock_column: str | None = None, second_clock_unit: str | None = None,
              lives: list | None = None, copula: str | None = None) -> dict[str, Any]:
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    if covariate_units:
        # #265: units name the covariates being fitted, nothing else.
        unknown = sorted(set(covariate_units) - set(covariates or []))
        if unknown:
            raise ToolError(f"covariate_units names {', '.join(unknown)}, which "
                            f"{'is' if len(unknown) == 1 else 'are'} not in covariates "
                            f"({', '.join(covariates or []) or 'none given'}).")
    known = {fitting.BEST_ID, fitting.DISCRETE_BEST_ID, fitting.MIXTURE_ID, *fitting.DISTRIBUTIONS, *fitting.DISCRETE,
             *fitting.NONPARAMETRIC, *fitting.REGRESSION_MODELS, *fitting.FLEXIBLE, *competing_risks.CR_MODELS,
             *two_clocks.MODELS, correlated_lives.ID}
    dist = (distribution or "weibull").strip()
    if dist not in known:
        dist = fitting.resolve_distribution_id(dist)  # FitError -> tool error listing the options
    correlated = None
    if dist == correlated_lives.ID or lives is not None or copula is not None:
        # Correlated lives: every life a column of one dataset (datasets are atomic: never two linked).
        if dist != correlated_lives.ID:
            raise ToolError("lives and copula apply to distribution='correlated_lives' only.")
        if dataset_id is None or not lives:
            raise ToolError("correlated_lives needs dataset_id and lives: one column per life of the unit, one row "
                            "per unit (upload one with change dataset_upload).")
        if time_column or censor_column:
            raise ToolError("With lives, name each life's columns there, not in time_column / censor_column.")
        time_column = lives[0].column
        censor_column = lives[0].censor_column
        correlated = {"lives": [{"x": life.column, **({"c": life.censor_column} if life.censor_column else {})}
                                for life in lives[1:]],
                      "margins": [life.distribution or correlated_lives.DEFAULT_MARGIN for life in lives],
                      "copula": copula or correlated_lives.DEFAULT_FAMILY}

    if (data is None) == (dataset_id is None):
        raise ToolError("Give either inline `data` (a list of times) or a `dataset_id` — exactly one.")
    # Arguments that only apply to the other input form would be ignored:
    # refuse them rather than fit something the caller didn't mean.
    stray = ([k for k, v in (("time_column", time_column), ("censor_column", censor_column),
                             ("count_column", count_column), ("time_right_column", time_right_column),
                             ("trunc_left_column", trunc_left_column),
                             ("trunc_right_column", trunc_right_column), ("cause_column", cause_column),
                             ("group_column", group_column), ("second_clock_column", second_clock_column)) if v]
             if data is not None
             else [k for k, v in (("censored", censored), ("counts", counts), ("data_right", data_right),
                                  ("trunc_left", trunc_left), ("trunc_right", trunc_right), ("causes", causes),
                                  ("groups", groups), ("second_clock", second_clock)) if v is not None])
    if stray:
        other = "dataset_id" if data is not None else "inline data"
        raise ToolError(f"{', '.join(stray)} only appl{'ies' if len(stray) == 1 else 'y'} with {other} — "
                        "drop it, or switch to that form.")

    dataset = None
    reading_options: dict[str, Any] = {}
    if data is not None:
        if not data:
            raise ToolError("`data` is empty.")
        # The app's x (or xl + xr) / c / n / tl / tr columns, so a saved
        # model's dataset reopens in the UI with the same mapping.
        cols: dict[str, list] = ({"xl": list(data), "xr": _per_row(data_right, len(data), "data_right")}
                                 if data_right is not None else {"x": list(data)})
        for key, values, label in (("c", censored, "censored"), ("n", counts, "counts"),
                                   ("tl", trunc_left, "trunc_left"), ("tr", trunc_right, "trunc_right"),
                                   ("e", causes, "causes"), ("g", groups, "groups"),
                                   ("x2", second_clock, "second_clock")):
            if values is not None:
                cols[key] = _per_row(values, len(data), label)
        mapping = {k: k for k in cols}
        if covariates or id_column:
            raise ToolError("Covariates need a dataset — upload one with change dataset_upload and pass dataset_id.")
        df = pd.DataFrame(cols)
    else:
        dataset = datasets_service.get_dataset(db, dataset_id, uid)
        if dataset is None:
            raise ToolError("Dataset not found.")
        names = [c["name"] for c in dataset.columns]
        # group_column is a shared frailty's Group by (#179) or competing risks' groups (#177).
        frailty = (fitting.REGRESSION_MODELS.get(dist) or {}).get("frailty")
        if not time_column:
            # No columns named: the dataset's reading says which is which.
            reading, _ = dataset_reading.for_dataset_db(db, dataset, _auth._owners(uid))
            mapping, from_reading = dataset_reading.life_mapping(reading)
            if not (mapping.get("x") or mapping.get("xl")):
                raise ToolError(f"Say which column holds the times (time_column), or set the dataset's reading "
                                f"(change dataset_update x_col). Columns: {', '.join(names)}.")
            if competing_risks.is_competing_risks(dist) and reading.get("e") and not cause_column:
                mapping["e"] = reading["e"]
            if two_clocks.is_two_clock(dist) and reading.get("x2") and not second_clock_column:
                mapping["x2"] = reading["x2"]
                reading_options = {**reading_options, two_clocks.UNIT_KEY: from_reading.get(two_clocks.UNIT_KEY)}
            if covariates is None and dist in fitting.REGRESSION_MODELS and reading.get("z"):
                covariates = list(reading["z"])
            mapping.update({k: v for k, v in (("c", censor_column), ("n", count_column), ("tl", trunc_left_column),
                                              ("tr", trunc_right_column), ("i", id_column), ("e", cause_column),
                                              ("group" if frailty else "g", group_column)) if v})
            if from_reading.get("c_map") and not censor_column:
                reading_options = {**reading_options, fitting.CENSOR_MAP_KEY: from_reading["c_map"]}
            elif from_reading.get("c_invert") and not censor_column:
                c_invert = True
            if from_reading.get("u_col"):
                reading_options = {**reading_options, "u_col": from_reading["u_col"]}
        else:
            times = {"xl": time_column, "xr": time_right_column} if time_right_column else {"x": time_column}
            mapping = {**times, "c": censor_column, "n": count_column, "tl": trunc_left_column,
                       "tr": trunc_right_column, "i": id_column, "e": cause_column,
                       ("group" if frailty else "g"): group_column}
        if second_clock_column:
            mapping["x2"] = second_clock_column
        mapping = {k: v for k, v in mapping.items() if v}
        for col in [*mapping.values(), *(covariates or [])]:
            if col not in names:
                raise ToolError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(names)}.")
        df = datasets_service.load_dataframe(dataset)
        if not (unit or "").strip():
            unit = _reading_unit(db, dataset, uid, time_column) or unit
    # #177: failure modes are read by the competing-risks ids only, and need them.
    by_mode = competing_risks.is_competing_risks(dist)
    if by_mode and "e" not in mapping:
        raise ToolError(f"{dist} fits life data by failure mode: give each failure's mode in `causes` (inline, "
                        "null for a unit still running) or `cause_column`.")
    if not by_mode and "e" in mapping:
        raise ToolError("causes / cause_column and groups / group_column fit competing risks: pass "
                        "distribution='competing_risks' (or competing_risks_cox / competing_risks_fine_gray "
                        "with covariates).")
    if not by_mode and "g" in mapping:
        # A group column without failure modes: groups for Gray's test (#177)
        # need modes, and a shared frailty's Group by (#179) a frailty model.
        raise ToolError("groups / group_column apply to a shared-frailty model (e.g. weibull_frailty, with "
                        "covariates) or to competing risks (with causes / cause_column) — choose one of "
                        "those, or drop the group column.")
    if second_clock_unit is not None:
        if "x2" not in mapping:
            raise ToolError("second_clock_unit names the second clock's unit: give second_clock (or "
                            "second_clock_column) too, or drop it.")
        if not two_clocks.clean_unit(second_clock_unit):
            raise ToolError("second_clock_unit is blank: name the second clock's unit (cycles, landings, starts).")
        reading_options = {**reading_options, two_clocks.UNIT_KEY: two_clocks.clean_unit(second_clock_unit)}
    # Flags sent as codes are read as they are: an interval row is flagged 2.
    options: dict[str, Any] = {fitting.STRICT_INTERVALS_KEY: True, **reading_options}
    if correlated is not None:
        if dataset is not None:
            names = [c["name"] for c in dataset.columns]
            for life in correlated["lives"]:
                for col in (life["x"], life.get("c")):
                    if col and col not in names:
                        raise ToolError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(names)}.")
        options[correlated_lives.KEY] = correlated
    if c_invert:
        if "c" not in mapping:
            raise ToolError("c_invert flips censoring flags — pass `censored` (or censor_column) too.")
        options[fitting.CENSOR_INVERT_KEY] = True
    if method:
        # The app greys these out from the mapping alone; say why here.
        ruled_out = fitting.methods_for_data(mapping)
        if method in ruled_out:
            raise ToolError(f"{ruled_out[method]} Use MLE (the default) or another method.")
        options["how"] = method
    if mpp:
        unknown = sorted(set(mpp) - {"plotting_position", "regress"})
        if unknown:
            raise ToolError(f"mpp takes plotting_position and regress; not {', '.join(unknown)}.")
        if method != "MPP":
            raise ToolError("mpp applies to method='MPP' (a probability-plot fit): set method, or drop mpp.")
        if mpp.get("plotting_position"):
            options["heuristic"] = mpp["plotting_position"]
        if mpp.get("regress"):
            regress = str(mpp["regress"]).strip().lower()
            if regress not in ("y_on_x", "x_on_y"):
                raise ToolError("mpp.regress is y_on_x (the default) or x_on_y.")
            options["rr"] = regress[0]
    if include_mixtures:
        if dist != fitting.BEST_ID:
            raise ToolError("include_mixtures applies to distribution='best' only. To fit a mixture on "
                            "purpose, use distribution='mixture'.")
        options["include_mixtures"] = True
    if criterion:
        if dist not in (fitting.BEST_ID, fitting.DISCRETE_BEST_ID):
            raise ToolError("criterion applies to distribution='best' or 'best_discrete' only (it chooses how "
                            "the distributions are ranked).")
        options[fitting.CRITERION_KEY] = criterion
    if frailty_family:
        if not (fitting.REGRESSION_MODELS.get(dist) or {}).get("frailty"):
            raise ToolError("frailty_family applies to the shared-frailty models only (e.g. weibull_frailty).")
        options["frailty_family"] = frailty_family
    if cox_options is not None:
        cox = {k: v for k, v in (("tie_method", cox_options.tie_method), ("strata", cox_options.strata_column),
                                 ("cluster", cox_options.cluster_column)) if v}
        if cox and dataset is None:
            raise ToolError("cox_options need a dataset (their columns are dataset columns) — pass dataset_id.")
        if cox:
            options[COX_KEY] = cox
    options = options or None

    # #60: rows are stretches of an item's life, not units — no per-row counts.
    counted = df
    if reading_options.get(fitting.CENSOR_MAP_KEY) and mapping.get("c"):
        # Status words from the reading: counted as the fit reads them.
        counted = fitting.map_censor_column(df, mapping["c"], reading_options[fitting.CENSOR_MAP_KEY])
    elif mapping.get("c") and not c_invert:
        # Status words with no map: the fit reads them itself (status_words_map), so count
        # them the same way, not as numbers (a words column coerced to NaN counted 0 / 0).
        try:
            words = fitting.status_words_map(df, mapping["c"])
        except fitting.FitError:
            words = None
        if words:
            counted = fitting.map_censor_column(df, mapping["c"], words)
    checks = _censor_checks(counted, {k: v for k, v in mapping.items() if k != "c"} if id_column else mapping,
                            c_invert, censor_column)
    if not save:
        result = fitting.fit(dist, df, mapping, covariates=covariates, unit=unit, options=options,
                             covariate_units=covariate_units)
        summary = _with_censor_checks(_fit_summary(result), checks)
        return {**_fit_lead(summary), "saved": False, **_censoring(checks), **summary}

    name = (name or "").strip()
    if not name:
        raise ToolError("A `name` is required to save the model.")
    _cap(db, user, "models", "models")
    created = None
    if dataset is None:
        csv_bytes = df.to_csv(index=False).encode()
        # Datasets are de-duplicated per owner by checksum: reuse an identical
        # one (never delete it below), otherwise this call creates it.
        reused = db.datasets.find_one({"checksum": storage.checksum(csv_bytes), "owner_id": uid})
        if reused is None:
            _cap(db, user, "datasets", "datasets")
        dataset = datasets_service.create_dataset(db, f"{name} (data)", csv_bytes, uid)
        created = None if reused is not None else dataset
    try:
        model = models_service.save_model(
            db, name, dataset, dist, mapping, covariates, None, unit, owner_id=uid, options=options,
            covariate_units=covariate_units,
        )
    except Exception:
        # A refused fit mustn't leave the dataset it just created behind.
        if created is not None:
            datasets_service.delete_dataset(db, created.id, uid)
        raise
    summary = _with_censor_checks(_fit_summary(model.results or {}), checks)
    return {
        **_fit_lead(summary),
        **_censoring(checks),
        "saved": True,
        "model_id": model.id,
        "name": model.name,
        "dataset_id": dataset.id,
        "url": _url(f"/models/m/{model.id}"),
        **summary,
    }


def fit_distribution(
    ctx: Context,
    distribution: _FitDistribution = "weibull",
    data: _FitData = None,
    data_right: _FitDataRight = None,
    censored: _FitCensored = None,
    counts: _FitCounts = None,
    trunc_left: _FitTruncLeft = None,
    trunc_right: _FitTruncRight = None,
    c_invert: _FitInvert = False,
    dataset_id: _FitDataset = None,
    time_column: _FitTimeCol = None,
    time_right_column: _FitTimeRightCol = None,
    censor_column: _FitCensorCol = None,
    count_column: _FitCountCol = None,
    trunc_left_column: _FitTruncLeftCol = None,
    trunc_right_column: _FitTruncRightCol = None,
    covariates: _FitCovariates = None,
    method: _FitMethod = None,
    mpp: _FitMpp = None,
    unit: _FitUnit = None,
    include_mixtures: _FitIncludeMixtures = False,
    criterion: _FitCriterion = None,
    frailty_family: _FitFrailtyFamily = None,
    covariate_units: _FitCovariateUnits = None,
    cox_options: _FitCoxOptions = None,
    id_column: _FitIdCol = None,
    causes: _FitCauses = None,
    groups: _FitGroups = None,
    cause_column: _FitCauseCol = None,
    group_column: _FitGroupColumn = None,
    second_clock: _FitSecondClock = None,
    second_clock_column: _FitSecondClockCol = None,
    second_clock_unit: _FitSecondClockUnit = None,
    lives: _FitLives = None,
    copula: _FitCopula = None,
) -> dict[str, Any]:
    """Fit a life distribution (SurPyval) to inline times or a saved dataset and report it:
    parameters with 90% CIs, goodness of fit, metrics, and `censoring`, the failures and censored units the fit
    used (check them against what the user said). Regression fits add validation and diagnostics, non-parametric
    ones `life`, competing_risks each failure mode's share. A fit that didn't converge leads with fit_ok false:
    don't quote it. Saves nothing (change model_fit keeps it). guide topic life_data has the options."""
    return _fit(ctx, distribution=distribution, data=data, data_right=data_right, censored=censored,
                counts=counts, trunc_left=trunc_left, trunc_right=trunc_right, c_invert=c_invert,
                dataset_id=dataset_id, time_column=time_column, time_right_column=time_right_column,
                censor_column=censor_column, count_column=count_column, trunc_left_column=trunc_left_column,
                trunc_right_column=trunc_right_column, covariates=covariates, method=method, mpp=mpp, unit=unit,
                include_mixtures=include_mixtures, criterion=criterion, frailty_family=frailty_family, save=False, name=None, covariate_units=covariate_units,
                cox_options=cox_options, id_column=id_column, causes=causes, groups=groups,
                cause_column=cause_column, group_column=group_column, second_clock=second_clock,
                second_clock_column=second_clock_column, second_clock_unit=second_clock_unit, lives=lives,
                copula=copula)


def fit_and_save_model(
    ctx: Context,
    name: Annotated[str, Field(min_length=1, description="Name for the saved model.")],
    distribution: _FitDistribution = "weibull",
    data: _FitData = None,
    data_right: _FitDataRight = None,
    censored: _FitCensored = None,
    counts: _FitCounts = None,
    trunc_left: _FitTruncLeft = None,
    trunc_right: _FitTruncRight = None,
    c_invert: _FitInvert = False,
    dataset_id: _FitDataset = None,
    time_column: _FitTimeCol = None,
    time_right_column: _FitTimeRightCol = None,
    censor_column: _FitCensorCol = None,
    count_column: _FitCountCol = None,
    trunc_left_column: _FitTruncLeftCol = None,
    trunc_right_column: _FitTruncRightCol = None,
    covariates: _FitCovariates = None,
    method: _FitMethod = None,
    mpp: _FitMpp = None,
    unit: _FitUnit = None,
    include_mixtures: _FitIncludeMixtures = False,
    criterion: _FitCriterion = None,
    frailty_family: _FitFrailtyFamily = None,
    covariate_units: _FitCovariateUnits = None,
    cox_options: _FitCoxOptions = None,
    id_column: _FitIdCol = None,
    causes: _FitCauses = None,
    groups: _FitGroups = None,
    cause_column: _FitCauseCol = None,
    group_column: _FitGroupColumn = None,
    second_clock: _FitSecondClock = None,
    second_clock_column: _FitSecondClockCol = None,
    second_clock_unit: _FitSecondClockUnit = None,
    lives: _FitLives = None,
    copula: _FitCopula = None,
    demand_batches: Annotated[Optional[list[DemandBatch]], Field(
        min_length=1, description=(
            "Save a per-demand (one-shot) model instead of a life distribution: one {demands, failures, "
            "label?} per batch, as analyse fit_per_demand takes them. Give only name (and "
            "demand_confidence) with it."))] = None,
    demand_confidence: Annotated[float, Field(
        gt=0, lt=1, description="Confidence of a per-demand model's exact bounds (default 0.9).")] = 0.90,
) -> dict[str, Any]:
    """Fit exactly as analyse fit does and save the model (inline data is
    saved as a dataset too); returns its id and url. With demand_batches (only name and demand_confidence beside
    it) it saves a per-demand (one-shot) model instead."""
    if demand_batches is not None:
        stray = [k for k, v in (("data", data), ("data_right", data_right), ("censored", censored),
                                ("counts", counts), ("trunc_left", trunc_left), ("trunc_right", trunc_right),
                                ("dataset_id", dataset_id), ("time_column", time_column),
                                ("time_right_column", time_right_column), ("censor_column", censor_column),
                                ("count_column", count_column), ("trunc_left_column", trunc_left_column),
                                ("trunc_right_column", trunc_right_column), ("covariates", covariates),
                                ("method", method), ("id_column", id_column), ("causes", causes),
                                ("groups", groups), ("cause_column", cause_column),
                                ("group_column", group_column)) if v is not None]
        if stray:
            raise ToolError(f"{', '.join(stray)} don't apply to a per-demand model — drop them.")
        return _save_per_demand(ctx, name, demand_batches, demand_confidence)
    return _fit(ctx, distribution=distribution, data=data, data_right=data_right, censored=censored,
                counts=counts, trunc_left=trunc_left, trunc_right=trunc_right, c_invert=c_invert,
                dataset_id=dataset_id, time_column=time_column, time_right_column=time_right_column,
                censor_column=censor_column, count_column=count_column, trunc_left_column=trunc_left_column,
                trunc_right_column=trunc_right_column, covariates=covariates, method=method, mpp=mpp, unit=unit,
                include_mixtures=include_mixtures, criterion=criterion, frailty_family=frailty_family, save=True, name=name, covariate_units=covariate_units,
                cox_options=cox_options, id_column=id_column, causes=causes, groups=groups,
                cause_column=cause_column, group_column=group_column, second_clock=second_clock,
                second_clock_column=second_clock_column, second_clock_unit=second_clock_unit, lives=lives,
                copula=copula)


def _per_demand_summary(result: dict) -> dict:
    """A per-demand result for an MCP caller (#233)."""
    d = result.get("per_demand") or {}
    c = d.get("confidence", 0.95)  # a model saved before the bounds' level was stored: 95%
    out = {
        "kind": "per_demand",
        "demands": d.get("demands"),
        "failures": d.get("failures"),
        "p": d.get("p"),
        "reliability": d.get("reliability"),
        "confidence": c,
        "bounds_method": "exact (Clopper-Pearson)",
        "p_interval": d.get("ci"),
        "reliability_interval": d.get("reliability_ci"),
        "p_upper_one_sided": d.get("p_upper"),
        "reliability_lower_one_sided": d.get("reliability_lower"),
        "note": (f"p is the failure probability per demand, pooled over every batch (assumes one p for all). "
                 f"The intervals are two-sided at {c:.0%}; the one-sided bounds are at {c:.0%} too, "
                 f"e.g. reliability per demand is at least {d.get('reliability_lower', 0):.4g} with "
                 f"{c:.0%} confidence."),
    }
    if d.get("batches"):
        out["batches"] = d["batches"]
    if d.get("success_run"):
        out["success_run"] = {**d["success_run"], "note": (
            "Zero failures: a success-run demonstration. reliability_lower is the demonstrated reliability "
            "per demand, R >= (1 - C)^(1/n).")}
    return out


def _demand_rows(batches, dataset_id, demands_column, failures_column, batch_column, uid) -> list[dict]:
    if (batches is None) == (dataset_id is None):
        raise ToolError("Give either `batches` (a list of {demands, failures}) or a `dataset_id` — exactly one.")
    if batches is not None:
        if demands_column or failures_column or batch_column:
            raise ToolError("The *_column arguments only apply with dataset_id — drop them, or switch to it.")
        return [b.model_dump() for b in batches]
    dataset = datasets_service.get_dataset(_db(), dataset_id, uid)
    if dataset is None:
        raise ToolError("Dataset not found.")
    names = [c["name"] for c in dataset.columns]
    if not (demands_column and failures_column):
        raise ToolError("Say which columns hold the demands and the failures (demands_column, "
                        f"failures_column). Columns: {', '.join(names)}.")
    for col in (demands_column, failures_column, batch_column):
        if col and col not in names:
            raise ToolError(f"Column '{col}' isn't in the dataset. Columns: {', '.join(names)}.")
    return fitting.per_demand_batches_from_df(
        datasets_service.load_dataframe(dataset), demands_column, failures_column, batch_column)


def fit_per_demand(
    ctx: Context,
    batches: _DemandBatches = None,
    dataset_id: Annotated[Optional[str], Field(
        description="A saved dataset with one row per batch, instead of `batches`.")] = None,
    demands_column: Annotated[Optional[str], Field(description="Dataset column of demands per batch.")] = None,
    failures_column: Annotated[Optional[str], Field(description="Dataset column of failures per batch.")] = None,
    batch_column: Annotated[Optional[str], Field(description="Optional dataset column naming each batch.")] = None,
    confidence: _DemandConfidence = 0.90,
) -> dict[str, Any]:
    """Per-demand (one-shot) reliability: a valve that must open, a standby start. From
    batches of demands and failures (inline, or a dataset with a row per batch): the failure probability per
    demand p and 1 - p, pooled, with exact (Clopper-Pearson) two-sided and one-sided bounds at confidence; zero
    failures is the success-run demonstration. Saves nothing (change model_fit with demand_batches keeps it)."""
    uid = _auth._caller(ctx)["uid"]
    rows = _demand_rows(batches, dataset_id, demands_column, failures_column, batch_column, uid)
    result = fitting.result_per_demand(confidence=confidence, batches=rows)
    return {"saved": False, **_per_demand_summary(result)}


def zero_failure(
    ctx: Context,
    times: Annotated[Optional[list[float]], Field(max_length=_INLINE_MAX_ROWS, description=(
        "Required: each unit's time on test, all still working (no failures), in one unit; or one time "
        "with counts."))] = None,
    counts: Annotated[Optional[list[int]], Field(description="How many units ran each time (default 1 each).")] = None,
    shape: Annotated[float, Field(gt=0, le=20, description=(
        "The assumed Weibull shape β (1 = exponential, a constant failure rate, the default). Not estimated: "
        "no failures can't give one. Quote it with the answer."))] = 1.0,
    confidence: Annotated[float, Field(gt=0, lt=1, description="Confidence of the one-sided lower bounds "
                                                                "(default 0.9).")] = 0.90,
    mission_time: Annotated[Optional[float], Field(gt=0, description=(
        "The time to give the reliability lower bound at (default the longest time on test)."))] = None,
    unit: Annotated[Optional[str], Field(description="The times' unit, for the answer's words.")] = None,
) -> dict[str, Any]:
    """Zero-failure bound: n units ran their times with no failure; lower bounds on the mean life (exponential),
    the reliability at mission_time and the B10 life at confidence, for an assumed Weibull shape (stated in the
    answer). Only for data with no failures; fit data that has them. Saves nothing."""
    from backend import zero_failure as zero_failure_bound

    _auth._caller(ctx)
    if not times:
        raise ToolError("zero_failure needs times: each unit's time on test." + _pointer("analyse", "zero_failure"))
    try:
        out = zero_failure_bound.bound(times, counts, shape, confidence, mission_time, unit or "")
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    out.pop("python", None)
    return out


def _save_per_demand(ctx: Context, name: str, batches: list, confidence: float) -> dict[str, Any]:
    user, db = _auth._caller(ctx), _db()
    name = (name or "").strip()
    if not name:
        raise ToolError("A `name` is required to save the model.")
    _cap(db, user, "models", "models")
    model = models_service.create_per_demand(db, user["uid"], name, confidence=confidence,
                                             batches=[b.model_dump() for b in batches])
    return {"saved": True, "model_id": model.id, "name": model.name,
            "url": _url(f"/models/m/{model.id}"), **_per_demand_summary(model.results or {})}
