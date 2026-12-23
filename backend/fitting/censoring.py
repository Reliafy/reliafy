"""The censoring flag column: its convention, mapping a status column to it, inverting it,
and whether the data has enough failures to fit.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting.common import FitError
from backend.fitting.files import _status_key, _status_label


# The censoring convention, stated once and reused in every message that needs
# to explain it. Getting this backwards is the single most common upload error:
# a spreadsheet where 1 means "this one failed" is the exact inverse of what
# SurPyval (and every other survival tool) expects.
# The last sentence is the web app's remedy; programmatic callers (the MCP
# server) swap it for their own parameter via ``CENSOR_INVERT_HINT``.
CENSOR_INVERT_HINT = (
    "If your column marks failures with a 1, invert it: tick "
    "\"My censor column uses 1 = failed\" under the column mapping."
)
CENSOR_CONVENTION = (
    "Reliafy uses the survival-analysis convention: 0 = the unit failed "
    "(an observed event), 1 = it was still running when observation stopped "
    "(right-censored). " + CENSOR_INVERT_HINT
)

# Fit option that flips a 1 = failed censor column into the convention above.
# Lives in the options dict (and so in a saved model's ``spec.options``) rather
# than the mapping, because the mapping is column *names* only.
CENSOR_INVERT_KEY = "c_invert"

# Fit option that reads a status column of words ("Failed" / "Running",
# "F" / "S", "yes" / "no") as censor codes: ``{value: 0 | 1}``, matched
# case-insensitively. Stored with the fit options like ``c_invert``.
CENSOR_MAP_KEY = "c_map"

# Censor codes SurPyval understands (see the module docstring).
_CENSOR_CODES = (0, 1, -1, 2)

# Set on a table's ``attrs`` when its status column held words, not codes (``uses_codes``).
_WORDS = "status_words"


def map_censor_column(df: pd.DataFrame, column: str, codes: dict) -> pd.DataFrame:
    """Return a copy of ``df`` with ``column``'s values replaced by the censor
    codes ``codes`` gives them (``{"Failed": 0, "Running": 1}``).

    Every non-blank value must be in ``codes``; a blank or unmapped value is
    refused in plain words rather than reaching SurPyval as NaN.
    """
    if column not in df.columns:
        raise FitError(f"Status column '{column}' isn't in the data.")
    lookup = {}
    for value, code in (codes or {}).items():
        try:
            code = int(code)
        except (TypeError, ValueError):
            code = None
        if code not in _CENSOR_CODES:
            raise FitError(f"'{value}' in '{column}' must mean failed (0) or still running (1).")
        lookup[_status_key(value)] = code
    blank = df[column].isna() | (df[column].astype(str).str.strip() == "")
    # A blank cell can be given a meaning too ("" in ``codes``): a failure-mode
    # column used as the status is blank for the units still running.
    blank_code = lookup.get("")
    if blank.any() and blank_code is None:
        n = int(blank.sum())
        raise FitError(
            f"{n} row{'s' if n != 1 else ''} {'have' if n != 1 else 'has'} no value in '{column}'. "
            "Say what a blank means (failed or still running), or fill each one in, then try again."
        )
    mapped = df[column].map(lambda v: lookup.get(_status_key(v)))
    if blank.any():
        mapped = mapped.where(~blank, blank_code)
    if mapped.isna().any():
        shown = ", ".join(sorted({_status_label(v) for v in df[column][mapped.isna()]})[:5])
        raise FitError(f"Say whether these values in '{column}' mean failed or still running: {shown}.")
    out = df.copy()
    out[column] = mapped.astype(int)
    out.attrs[_WORDS] = not set(lookup) <= {str(k) for k in _CENSOR_CODES}
    return out


def status_words_map(df: pd.DataFrame, column: str) -> Optional[dict]:
    """A status column of words with no map given (``"failed"``, ``"in
    service"``): each value's censor code, read the way the dataset page reads
    it (``services.datasets.status_code``), or None when the column is
    numeric. Codes written as text ("0", "1", "-1", "2") keep their meaning.
    A value that can't be read is refused by name, with how to map it
    (ANA-API-01: an unmapped "in service" reached SurPyval as NaN)."""
    if column not in df.columns or pd.api.types.is_numeric_dtype(df[column]):
        return None
    from backend.services.datasets import status_code  # local: services import this module

    codes, unknown = {}, {}
    for v in df[column].dropna().tolist():
        label = _status_label(v)
        if not label or label in codes or label in unknown:
            if label in unknown:
                unknown[label] += 1
            continue
        key = _status_key(v)
        if key in ("0", "1", "-1", "2"):
            codes[label] = int(key)
            continue
        code = status_code(label, str(column))
        if code is None:
            unknown[label] = 1
        else:
            codes[label] = code
    if unknown:
        shown = ", ".join(f"'{k}' ({n} row{'s' if n != 1 else ''})" for k, n in sorted(unknown.items())[:5])
        example = next(iter(sorted(unknown)))
        raise FitError(
            f"Reliafy can't tell whether these values in '{column}' mean failed or still running: {shown}. "
            f"Map each one to 0 (failed) or 1 (still running), for example c_meanings "
            f'{{"{example}": 1}} when you upload the dataset (c_map on a fit), or choose its meaning on the '
            "dataset's page.")
    return codes or None


def invert_censor_column(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Return a copy of ``df`` with ``column``'s 0/1 flags swapped.

    Only the right-censoring pair is flipped (0 -> 1, 1 -> 0); left (-1) and
    interval (2) codes have no "other way round" and pass through untouched.
    Anything else in the column is refused up front — silently inverting a
    column of 3s and blanks would only move the confusion downstream.
    """
    if column not in df.columns:
        raise FitError(f"Censor column '{column}' isn't in the data.")
    raw = pd.to_numeric(df[column], errors="coerce")
    bad = df[column][raw.isna() | ~raw.isin(_CENSOR_CODES)]
    if len(bad):
        shown = ", ".join(str(v) for v in pd.unique(bad.astype(str))[:5])
        raise FitError(
            f"Censor column '{column}' can only be inverted when it holds "
            f"0/1 (with -1 or 2 for left/interval censoring); found: {shown}. "
            "Fix those values or clear the 1 = failed option."
        )
    out = df.copy()
    out[column] = raw.where(~raw.isin((0, 1)), 1 - raw)
    return out


def failure_count(kwargs: dict) -> tuple[int, int]:
    """(observed failures, total observations) from built fit inputs.

    An observation counts as a failure when its censor flag is 0. Interval and
    left censoring (2 / -1) are events too, but they enter through xl/xr and are
    counted here as observed rather than suspended.
    """
    x = kwargs.get("x")
    xl = kwargs.get("xl")
    total = int(np.size(x if x is not None else xl) or 0)
    c = kwargs.get("c")
    if c is None:
        return total, total
    c = np.asarray(c)
    n = kwargs.get("n")
    weights = np.asarray(n, dtype=float) if n is not None else np.ones_like(c, dtype=float)
    return int(np.sum(weights[c != 1])), int(np.sum(weights))


def uses_codes(df: pd.DataFrame, mapping: dict) -> bool:
    """Whether the data's status is a column of codes (0, 1), which can be the wrong way round: not
    words ("clear", "finding") already read one by one, nor the ends of an inspection window."""
    return bool(mapping.get("c")) and not df.attrs.get(_WORDS)


# Named so the MCP server can say which action each is (backend/mcp/actions/fitting.py).
PRIOR_WAY = "a fit with a prior (a life you already have, updated by these rows)"
PER_CHECK_WAY = "if each row is one check or one demand, the chance per check"


def few_failures_ways(kwargs: dict, failures: int, total: int) -> str:
    """What the same rows can still answer with one failure or none, in words."""
    ways = []
    if kwargs.get("x") is not None:  # a prior takes one time per row, not the ends of a window
        ways.append(PRIOR_WAY)
    if failures == 1:
        ways.append("an Exponential (a constant rate, from one failure)")
    ways.append(f"{PER_CHECK_WAY} ({failures} in {total})")
    return f"What these rows can give: {'; '.join(ways)}."


def check_fittable(kwargs: dict, distribution_name: str, codes: bool = True) -> None:
    """Refuse a fit that cannot work, with a message that names the likely cause.

    SurPyval guards the all-censored case but raises a bare ``IndexError`` when
    exactly one observation is a failure, which reaches the user as "list index
    out of range". With a column of 0s and 1s (``codes``) both cases nearly
    always mean it is inverted.
    """
    failures, total = failure_count(kwargs)
    if total and failures == 0:
        raise FitError(
            f"Every one of the {total} rows is marked as censored, so there is "
            f"nothing for {distribution_name} to fit. " + (CENSOR_CONVENTION + " " if codes else "")
            + "If no unit really has failed, the zero-failure bound says what you can still claim (in the "
              "app, on the Model step; over the API, analyse zero_failure). " + few_failures_ways(kwargs, failures, total)
        )
