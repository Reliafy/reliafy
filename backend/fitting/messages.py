"""What a fit says about its data and its failures: warnings, values outside a
distribution's support, and a likelihood with no finite maximum.
"""

from __future__ import annotations

import re
import warnings
from typing import Optional

import numpy as np

from backend import fit_state
from backend.fitting.common import _join_names
from backend.fitting.censoring import CENSOR_CONVENTION, failure_count, few_failures_ways
from backend.optional import left_out


def _short_reason(lines: list[str], limit: int = 300) -> str:
    """A candidate's failure reason for ``selection.failed``: its first line,
    cut (if it must be) at a sentence, else a word, boundary — never mid-word."""
    text = lines[0].strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = cut.rfind(". ")
    if end >= limit // 2:
        return cut[:end + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def data_warnings(kwargs: dict, distribution: Optional[str] = None) -> list[str]:
    """Warnings about the data itself that make any fit meaningless even
    when the optimiser reports success — today: every observed failure at the
    same time (zero variance), where no spread-describing distribution is
    identifiable and a "best fit" is decided by which fitters happen to
    converge. An exponential (``distribution``) is the exception: its rate is
    the failures over the running time, which yearly tests give as well as
    any other data."""
    x = kwargs.get("x")
    if x is None:
        return []
    x = np.asarray(x, dtype=float)
    c = kwargs.get("c")
    failed = x[np.asarray(c) == 0] if c is not None and np.size(c) == x.size else x
    failed = failed[np.isfinite(failed)]
    if failed.size >= 2 and float(np.ptp(failed)) == 0.0:
        if distribution == "exponential":
            return [
                f"All {failed.size} failures are at the same time ({failed[0]:g}), as when each was found at a set "
                "test. The rate is the failures over the running time, so it stands, with each failure counted at "
                "its test; whether the rate is constant can't be checked from these."
            ]
        return [
            f"All {failed.size} failure times are identical ({failed[0]:g}): the data has no spread, so no "
            "life distribution's shape can be estimated from it. Treat the fitted parameters and metrics as "
            "meaningless — check the data (units, rounding, a copied column). If each was found at a set test, "
            "an Exponential fit gives the rate."
        ]
    return []


def below_zero_warning(model, dist, name: str, kwargs: dict, unit: Optional[str] = None) -> Optional[str]:
    """A whole-line distribution (Normal, Logistic, Gumbel) fitted to times that are all 0 or more puts some
    chance on failing before time 0, which can't happen: said in words with the share, from 0.1% up, or
    None. Data with values below 0 aren't times from new, so they get nothing."""
    if np.isfinite(getattr(dist, "support", (0.0, np.inf))[0]):
        return None
    values = [np.asarray(kwargs[k], dtype=float).ravel() for k in ("x", "xl", "xr") if kwargs.get(k) is not None]
    allv = np.concatenate(values) if values else np.array([])
    allv = allv[np.isfinite(allv)]
    if not allv.size or allv.min() < 0:
        return None
    try:
        with np.errstate(all="ignore"):
            f0 = float(np.ravel(model.ff(np.array([0.0])))[0])
    except Exception:  # noqa: BLE001 - no warning rather than a wrong one
        left_out("fitting.messages.below_zero_warning")
        return None
    if not np.isfinite(f0) or f0 < 0.001:
        return None
    u = f" {str(unit).strip().lower()}" if unit and str(unit).strip() else ""
    share = f"{f0:.1%}" if f0 >= 0.01 else f"{f0:.2%}"
    return (f"This {name} puts the chance of failing before 0{u} at {share}, which can't happen: it runs over "
            "the whole number line, below zero too. For life data, a distribution that starts at 0 (Weibull, "
            "Lognormal, Gamma) avoids this; Best fit compares them.")


def _rows_phrase(rows: np.ndarray, times: np.ndarray, limit: int = 6) -> str:
    """'row 3 (time -1)' / 'rows 3, 7 and 9 (times -1, -2 and inf)', data rows
    counted from 1 under the header, at most ``limit`` named."""
    shown = [int(r) + 1 for r in rows[:limit]]
    vals = [f"{float(t):g}" for t in times[:limit]]
    more = len(rows) - len(shown)

    def join(items):
        if len(items) == 1:
            return items[0]
        return ", ".join(items[:-1]) + " and " + items[-1]

    if len(shown) == 1:
        text = f"row {shown[0]} (time {vals[0]})"
    else:
        text = f"rows {join([str(r) for r in shown])} (times {join(vals)})"
    if more > 0:
        text += f" and {more} more"
    return text


def outside_support_message(
    exc: Exception, times, c, distribution_name: str, support=(0.0, np.inf),
    offset: bool = False, zero_inflated: Optional[bool] = None,
) -> Optional[str]:
    """A plain sentence naming the rows SurPyval's ``OutsideSupportError``
    refused, or ``None`` for any other error (or when no row can be named).

    SurPyval 0.23 refuses a time *censored* below the support (e.g. -1 on a
    Weibull) as it already refused an observed one (#611, #565): those rows
    used to be fitted and silently ignored. An offset fit also refuses an
    infinite time (#622). ``times``/``c`` are the fit's ``x`` and censoring,
    row for row with the data.
    """
    if type(exc).__name__ != "OutsideSupportError" or times is None:
        return None
    x = np.asarray(times, dtype=float).ravel()
    flags = np.zeros_like(x) if c is None else np.asarray(c, dtype=float).ravel()
    if flags.size != x.size:
        return None
    infinite = np.isinf(x)  # NaN (a blank cell) is another error's business
    lower = -np.inf if offset else float(support[0])
    # A right-censored time AT the lower end is fine ("still running at 0");
    # an observed or left-censored one there, or anything below, is not.
    below = np.isfinite(x) & ((x < lower) | ((x == lower) & (flags != 1)))
    bad = np.flatnonzero(infinite | below)
    if bad.size == 0:
        return None
    rows = _rows_phrase(bad, x[bad])
    one = bad.size == 1
    which = f"an offset {distribution_name}" if offset else f"a {distribution_name}"
    if np.all(infinite[bad]):
        why = ("it can't take an infinite time (a unit still running goes in "
               "as censored at the last time it was seen)")
    else:
        why = (f"it has no probability at or below {lower:g}, so a unit can't "
               "fail, or be censored, there")
    text = (f"{rows[0].upper()}{rows[1:]} {'is' if one else 'are'} out of range "
            f"for {which}: {why}. Correct or remove "
            f"{'that row' if one else 'those rows'} in the data and fit again.")
    # Failures at exactly 0 on a distribution that starts there (EDU-J07): units dead on arrival have
    # two ways in that say so, so name them. ``zero_inflated``: None when not known (no pointer).
    at_zero = not offset and lower == 0 and bool(np.all((x[bad] == 0) & (flags[bad] != 1)))
    if at_zero and zero_inflated is False:
        text += (" If those units really failed at 0 (dead on arrival), choose Zero-inflated under Advanced "
                 "fit options, which fits the share failed at 0, or give each a range from 0 to its first "
                 "check (xl to xr).")
    return text


def nonparametric_range_message(kwargs: dict, estimator_name: str, what: Optional[str] = None,
                                ranges: bool = True) -> Optional[str]:
    """A plain sentence naming the rows a non-parametric estimate can't use,
    or ``None`` when every row is usable.

    The estimators (Kaplan-Meier, Nelson-Aalen, Fleming-Harrington, Turnbull)
    assume no distribution, so nothing in the library stops a time below 0:
    it used to become the first step of the curve, and a B10 life of -50.
    Life data starts at 0, so the rows are refused the way a Weibull refuses
    them, named:

    - any time below 0 (x, the range xl to xr, or late entry tl / tr);
    - a failure recorded at exactly 0 (observed, found failed by 0, or a range
      0 to 0). In an export a 0 is far more often a missing time than a unit
      that failed the instant it started, and every distribution refuses it
      too. A unit really dead on arrival has a way in that says so: a range
      from 0 to its first check, read by Turnbull.

    A unit still running at 0 (right-censored) adds nothing and is kept, and
    a range starting at 0 (failed before the first check) is fine.

    ``what`` names the analysis in place of "a <estimator> estimate" (e.g.
    "a comparison of groups"); ``ranges=False`` for one that takes a single
    time per unit, so it isn't offered the range from 0 to the first check.
    Times that are NaN (rows the caller leaves out) are skipped.
    """
    what = what or f"a {estimator_name} estimate"

    def arr(key):
        v = kwargs.get(key)
        return None if v is None else np.asarray(v, dtype=float).ravel()

    x, xl, xr, c = arr("x"), arr("xl"), arr("xr"), arr("c")
    size = next((a.size for a in (x, xl, xr) if a is not None), 0)
    if size == 0:
        return None
    flags = c if c is not None and c.size == size else np.zeros(size)
    neg = np.zeros(size, dtype=bool)
    value = np.full(size, np.nan)
    for a in (x, xl, xr, arr("tl"), arr("tr")):
        if a is None or a.size != size:
            continue
        below = np.isfinite(a) & (a < 0)
        value = np.where(below & ~neg, a, value)
        neg |= below
    out = []
    if neg.any():
        bad = np.flatnonzero(neg)
        one = bad.size == 1
        rows = _rows_phrase(bad, value[bad])
        out.append(f"{rows[0].upper()}{rows[1:]} {'is' if one else 'are'} out of range for {what}"
                   ": a time can't be below 0, as no unit fails, or is removed, before it starts. "
                   f"Correct or remove {'that row' if one else 'those rows'} in the data and fit again.")
    if x is not None:
        at_zero = (x == 0) & (flags != 1)
    else:
        lo = xl if xl is not None else xr
        hi = xr if xr is not None else xl
        # Found failed by 0, or failed between 0 and 0.
        at_zero = (hi == 0) & (flags != 1) & ((flags == -1) | (lo == 0))
    at_zero &= ~neg
    if at_zero.any():
        bad = np.flatnonzero(at_zero)
        one = bad.size == 1
        rows = _rows_phrase(bad, np.zeros(bad.size))
        then = "" if estimator_name == "Turnbull" else " and use Turnbull"
        doa = (f"If {'the unit was' if one else 'the units were'} dead on arrival, give "
               f"{'it' if one else 'each'} a range from 0 to the first check (xl to xr){then}. ") if ranges else ""
        out.append(f"{rows[0].upper()}{rows[1:]} {'is a failure' if one else 'are failures'} at 0, which "
                   f"{what} can't use: a 0 in a time column is usually a missing value. "
                   f"If 0 stands for a missing time, correct or remove {'that row' if one else 'those rows'}. "
                   f"{doa}A unit still running at 0 is fine.")
    return " ".join(out) or None


# ---------------------------------------------------------------------------
# No finite maximum (#230)
# ---------------------------------------------------------------------------
# SurPyval 0.23 recognises fits whose likelihood keeps rising as a parameter
# runs to the edge of its allowed range -- regression and accelerated-life fits (#628), offset
# fits running to the first failure or to a limiting family (#616, #622,
# #599), univariate runaways (#584) -- sets ``model.maximum`` to this and
# warns once, "No finite maximum: <what>. <consequence>; <advice>.".
NO_FINITE_MAXIMUM = "no finite maximum"
_NO_MAXIMUM_PREFIX = "No finite maximum"


def _runaway_parameters(text: str, coefficient_names: Optional[list]) -> list:
    """The parameters SurPyval's warning says run off, by name."""
    m = re.search(r"coefficient\(s\) \[([\d,\s]+)\]", text)
    if m:  # regression / accelerated life: numbers into the coefficients
        out = []
        for tok in m.group(1).split(","):
            j = int(tok)
            names = coefficient_names or []
            out.append(str(names[j]) if j < len(names) else f"coefficient {j}")
        return out
    m = re.search(r"keeps increasing as (.+?) (?:runs? on|falls? to 0)", text)
    if m:  # univariate: "alpha (1.2e+05), beta (0.3)" or "gamma (-177)"
        return re.findall(r"([A-Za-z_]\w*) \(", m.group(1))
    if "the offset gamma" in text:
        return ["gamma"]
    return []


def _runaway_suggestion(text: str, kind: str) -> str:
    """SurPyval's advice, in Reliafy's words."""
    m = re.search(r"fit surpyval\.(\w+) instead", text)
    if m:
        limit = m.group(1)
        return (f"Fit a {limit} distribution instead: as the offset runs off, the model "
                f"turns into a {limit}, which fits these data at least as well.")
    if "how='MPS'" in text:
        return ("Fit by maximum product of spacings (MPS), the standard remedy for an offset "
                "fit, or fit without an offset.")
    if kind == "alt":
        return ("Spread the failures across more stress levels: with the failures at too few "
                "of them, the data can't fix how life changes with stress.")
    if "removing or coarsening the covariate" in text:
        return ("A covariate separates the failures from the survivors (for example, a level "
                "with no failures): remove or coarsen it, or collect failures at every level.")
    if "a fit needs a failure observed exactly" in text:
        return "A fit needs at least one failure observed exactly, or known to lie in an interval."
    return "A simpler distribution may describe these data: compare the fits with Best fit."


def no_maximum_notice(model, caught=(), coefficient_names: Optional[list] = None,
                      kind: str = "distribution") -> Optional[dict]:
    """``{maximum, parameters, message, suggestion, detail}`` when ``model``'s
    likelihood has no finite maximum, else ``None``.

    ``caught`` are the warnings recorded during the fit (SurPyval names the
    parameter and the way out there); ``coefficient_names`` name the
    coefficients a regression or accelerated-life warning numbers.
    """
    if getattr(model, "maximum", None) != NO_FINITE_MAXIMUM:
        return None
    text = next((str(w.message) for w in caught
                 if str(w.message).startswith(_NO_MAXIMUM_PREFIX)), "")
    params = _runaway_parameters(text, coefficient_names)
    lead = "These data don't pin down the model: " + _runaway_words(params, text) + "."
    return {
        "maximum": NO_FINITE_MAXIMUM,
        "parameters": params,
        "message": lead + " The numbers below aren't estimates.",
        "suggestion": _runaway_suggestion(text, kind),
        "detail": text or None,
    }


# SurPyval 0.35 tells a third case apart: a fit that is the best near where it stands, with a better one that
# the model can only approach. Its numbers stand; the note says what they are.
LOCAL_MAXIMUM = "local maximum"
_LOCAL_MAXIMUM_PREFIX = "A local maximum"


def local_maximum_note(model, caught, name: str, unit: Optional[str] = None) -> Optional[str]:
    """What to say of a fit SurPyval warns is a local maximum, else ``None``.

    An additive hazards model has the same verdict and no warning: its likelihood often has no highest point,
    and SurPyval says that nothing is wrong with it. So does this."""
    if fit_state.state(model) != LOCAL_MAXIMUM:
        return None
    text = next((str(w.message) for w in caught if str(w.message).startswith(_LOCAL_MAXIMUM_PREFIX)), None)
    if text is None:
        return None
    end = re.search(r"\(b = ([-+0-9.eE]+),", text)
    if end:  # an Exponentiated Weibull, below the power law that it tends to
        better = (f"the closer the {name} gets to a curve on which every unit has failed by "
                  f"{float(end.group(1)):g}{f' {unit}' if unit else ''}, the better it fits these data, and it "
                  "never reaches it")
    elif "more than one place" in text:
        better = "from other starting values, these data can be fitted better"
    else:
        better = f"a curve that the {name} only approaches fits these data better"
    return (f"This is a good fit but not the best one: {better}. The intervals describe this fit only. "
            "Compare it with a model with fewer parameters.")


def reissue_deprecations(caught) -> None:
    """Re-issue the deprecation warnings a ``collect_warnings()`` block
    swallowed, so a call into SurPyval through a name it has
    deprecated still reaches the warnings filter (and fails the suite run
    with ``-W error::DeprecationWarning``)."""
    for w in caught:
        if issubclass(w.category, (DeprecationWarning, FutureWarning)):
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)


def without_intervals(params: list) -> list:
    """Parameters with their standard errors and intervals dropped: with no
    finite maximum they are meaningless (SurPyval says so), and a CI would
    read as an estimate's."""
    out = [{**p, "se": None, "ci": None} if "se" in p else {**p, "ci": None} for p in params]
    return [{**p, "ratio_ci": None} if "ratio_ci" in p else p for p in out]


def _runaway_words(params: list, text: str = "", short: bool = False) -> str:
    """What runs away, in words that are true of every case (ANA-DAT-01): a
    parameter runs to the edge of its allowed range -- an offset onto the
    first failure, a scale or coefficient without limit -- so it has no
    finite estimate. (It's the likelihood that grows without bound, not
    necessarily the parameter.)"""
    names = ["the offset gamma" if p == "gamma" else p for p in params] or ["a parameter"]
    one = len(names) == 1
    who = _join_names(names)
    words = f"{who} {'runs' if one else 'run'} to the edge of {'its' if one else 'their'} allowed range"
    m = re.search(r"ran onto the smallest observation ([-+0-9.eE]+)", text or "")
    if m and params == ["gamma"]:
        words += f" (the first failure, {float(m.group(1)):g})"
    if short:
        return words
    return words + ", so there is no finite estimate"


def no_maximum_reason(notice: dict) -> str:
    """One line for Best fit's "failed" list."""
    return "no finite maximum: " + _runaway_words(notice.get("parameters") or [], short=True)


def _fit_failure_hint(exc: Exception, kwargs: dict, distribution_name: str,
                      support=(0.0, np.inf), offset: bool = False, codes: bool = True) -> str:
    """Turn a fitter blow-up into something a user can act on. ``codes``: the status is a column of
    0s and 1s, so it may be the wrong way round (``censoring.uses_codes``)."""
    support_msg = outside_support_message(
        exc, kwargs.get("x"), kwargs.get("c"), distribution_name, support, offset,
        zero_inflated=bool(kwargs.get("zi")) if float(support[0]) == 0 else None)
    if support_msg:
        return support_msg
    failures, total = failure_count(kwargs)
    # SurPyval prints the arrays it was given after its message: keep the message.
    raw = re.split(r"\n\s*x:\s*\n", fit_state.reason(exc))[0].strip() or type(exc).__name__
    if total and failures <= 1:
        return (
            f"Only {failures} of the {total} rows is {'marked as ' if codes else ''}a failure: too "
            f"few for {distribution_name}, which needs at least two observed "
            f"failures to estimate its parameters. " + (CENSOR_CONVENTION + " " if codes else "")
            + few_failures_ways(kwargs, failures, total)
        )
    if isinstance(exc, IndexError):
        return (
            f"{distribution_name} couldn't be fitted to this data ({raw}). Check "
            "the column mapping — especially the censoring column."
        )
    return raw
