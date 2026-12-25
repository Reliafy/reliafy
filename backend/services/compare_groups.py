"""Compare groups of life data: is A better than B? (#175)

Split one dataset by a column (supplier, site, design revision) and compare
the groups non-parametrically, with SurPyval:

* a Kaplan-Meier survival curve per group, overlaid;
* the k-sample log-rank test (with the Gehan-Wilcoxon and Tarone-Ware
  weightings alongside) of whether the groups share one survival curve;
* each group's restricted mean survival time (RMST: the average life over the
  first ``tau`` time units) and the difference from a reference group, with
  its confidence interval — the plain-words "how much longer";
* Gray's test, per failure mode, when a failure-mode column gives competing
  risks;
* the log-rank p-value and restricted mean lives as one labelled line.

Every figure of the comparison is a non-parametric estimate or a test. Beside
them each group carries a Weibull of its own rows, fitted as the fit page fits
one (:func:`_weibull`): the two lives side by side without splitting the file.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend import exact_exponential, fitting, levels
from backend.services.strategy import fmt_num
from backend.units import unit_in_text
from surpyval import KaplanMeier, gray_test, logrank, rmst_diff
from backend.errors import client_message
from backend.warn_capture import ignore_warnings
from backend.numbers import finite_or_none as _number
from backend.optional import left_out

ALPHA = 0.05  # the tests' significance level (a test, not a bound)
CI_ALPHA = 0.10  # the average lives' and their differences' intervals: 90% two-sided (backend.levels)
_Z_TWO_SIDED = levels.Z  # the normal quantile for a 90% two-sided interval
MAX_GROUPS = 12
MAX_CAUSES = 8
_CURVE_POINTS = 600  # per group; longer curves are thinned for the plot
_WEIGHTINGS = (
    ("log-rank", "Log-rank"),
    ("gehan", "Gehan–Wilcoxon"),
    ("tarone-ware", "Tarone–Ware"),
)


class CompareGroupsError(ValueError):
    """The comparison can't be run with these inputs (a message for the user)."""


class FailureModeError(ValueError):
    """A failure-mode column that contradicts the status column (a message
    for the user; each caller re-raises it as its own error)."""


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def _label(value) -> Optional[str]:
    """A group (or failure-mode) label as text: 30.0 reads "30", blanks are
    missing."""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (bool, np.bool_)):
        return str(bool(value))
    if isinstance(value, (int, float, np.integer, np.floating)):
        return f"{float(value):g}"
    text = str(value).strip()
    return text or None


def statuses_from_modes(cause: list, c: Optional[np.ndarray], mode_name: str) -> tuple[np.ndarray, list]:
    """Each row's status and failure mode, read the one way every analysis
    by failure mode reads them (the competing-risks fit, compare groups and
    its Gray's test): with no status column (``c`` None), a blank mode is a
    unit still running (1) and a named one a failure (0); with one, a unit
    still running has no mode, whatever the column says, and a failure with
    no mode is an error. ``cause`` holds :func:`_label` values (None for a
    blank). Returns ``(c, cause)``; raises FailureModeError, naming the
    column as ``mode_name``."""
    if c is None:
        return np.array([1 if v is None else 0 for v in cause], dtype=int), list(cause)
    c = np.asarray(c).astype(int)
    unnamed = int(sum(1 for i in range(len(c)) if c[i] == 0 and cause[i] is None))
    if unnamed:
        raise FailureModeError(
            f"{unnamed:,} row{'s' if unnamed != 1 else ''} failed with no failure mode in {mode_name}. Fill in "
            "each failure's mode, or mark those units still running.")
    return c, [None if c[i] == 1 else cause[i] for i in range(len(c))]


def _natural_order(labels) -> list[str]:
    """Numbers in numeric order when every group is a number; otherwise the order the groups first
    appear in the data (``labels`` in row order), never alphabetical: "Low, Medium, High" stays so,
    not "High, Low, Medium" (ANA-NRP-31)."""
    seen = list(dict.fromkeys(labels))
    if seen and all(_number(g) is not None for g in seen):
        return sorted(seen, key=lambda g: float(g))
    return seen


def _pairwise(x, c, n, lab, order, tl=None) -> Optional[dict]:
    """The log-rank test of each pair of groups (three groups or more), adjusted by :func:`holm`."""
    return holm(order, lambda m: logrank(x[m], lab[m], c=c[m], n=n[m], tl=_of(tl, m)), lab)


def holm(order, test, lab) -> Optional[dict]:
    """``test(rows)`` for each pair of groups (three groups or more; ``rows`` a mask of the two), with Holm's
    adjustment of the p-values for the number of pairs (step-down: the i-th smallest p times (m − i + 1), kept
    in order, capped at 1)."""
    if len(order) < 3:
        return None
    pairs = []
    with ignore_warnings():
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                r = test((lab == a) | (lab == b))
                pairs.append({"a": a, "b": b, "statistic": float(r.statistic), "dof": int(r.dof),
                              "p_value": float(r.p_value)})
    k = len(pairs)
    running = 0.0
    for rank, pair in enumerate(sorted(pairs, key=lambda q: q["p_value"])):
        running = max(running, min(1.0, (k - rank) * pair["p_value"]))
        pair["p_adjusted"] = running
    return {"method": "Holm", "pairs": pairs, "count": k}



#: How strong each half must be, in standard errors, for a pair's failure rates to be said to swap: with the age
#: they swap at chosen from the data, fewer than one in a hundred pairs of groups with one and the same life do.
_Z_SWAP = 2.2


def _at_risk(x, n, tl, t):
    """How many units are being watched just before each of the times ``t``: in by then, and not yet out."""
    def before(v, side):
        o = np.argsort(v)
        return np.concatenate([[0.0], np.cumsum(n[o])])[np.searchsorted(v[o], t, side=side)]
    entered = before(tl, "left") if tl is not None else np.full(t.size, float(n.sum()))
    return entered - before(x, "left")


def _swaps(x, c, n, lab, order, tl=None) -> list:
    """The pairs where the group that fails faster changes with age: one has more failures than its share up to
    ``at`` and fewer after it, each half beyond chance on its own. The log-rank test adds the two halves up, so
    such a pair can have a large p-value and very different lives. ``at`` is where the running sum of failures
    seen less those expected (the log-rank's own numerator) turns back."""
    out = []
    for i, a in enumerate(order):
        for b in order[i + 1:]:
            ma, mb = lab == a, lab == b
            t = np.unique(np.concatenate([x[ma & (c == 0)], x[mb & (c == 0)]]))
            if not t.size:
                continue
            ra, rb = (_at_risk(x[m], n[m], _of(tl, m), t) for m in (ma, mb))
            da, db = (np.bincount(np.searchsorted(t, x[m & (c == 0)]), weights=n[m & (c == 0)], minlength=t.size)
                      for m in (ma, mb))
            both = (ra > 0) & (rb > 0)
            t, ra, rb, da, db = t[both], ra[both], rb[both], da[both], db[both]
            if t.size < 2:
                continue
            r, d = ra + rb, da + db
            u = np.cumsum(da - d * ra / r)
            v = np.cumsum(d * ra * rb / r**2 * np.where(r > 1, (r - d) / np.maximum(r - 1, 1), 0.0))
            # It turns back at its highest point or its lowest, whichever has the stronger halves.
            best = (_Z_SWAP, None)
            for k in {int(np.argmax(u)), int(np.argmin(u))}:
                if k == t.size - 1 or v[k] <= 0 or v[-1] - v[k] <= 0:
                    continue
                early, late = u[k] / np.sqrt(v[k]), (u[-1] - u[k]) / np.sqrt(v[-1] - v[k])
                if early * late < 0 and min(abs(early), abs(late)) > best[0]:
                    best = (min(abs(early), abs(late)), {
                        "a": a, "b": b, "at": float(t[k]), "faster_before": a if early > 0 else b,
                        "faster_after": a if late > 0 else b})
            if best[1]:
                out.append(best[1])
    return out


def _trend(x, c, n, lab, order, tl=None) -> Optional[dict]:
    """The log-rank test for trend across ordered groups (three or more, every group a number, the
    numbers its scores): U = Σ s_j (O_j − E_j), V = Σ over event times of d (r − d) / (r − 1) ×
    [Σ s_j² r_j / r − (Σ s_j r_j / r)²]; χ² = U² / V on 1 degree of freedom."""
    scores = [_number(g) for g in order]
    if len(order) < 3 or any(s is None for s in scores):
        return None
    return _trend_test(x, c, n, lab, dict(zip(order, scores)), tl)


def _trend_test(x, c, n, lab, s_of: dict, tl=None) -> Optional[dict]:
    """:func:`_trend`'s statistic for the scores ``s_of`` ({group: score})."""
    from scipy.stats import chi2

    s = np.array([s_of[g] for g in lab], dtype=float)
    u = v = 0.0
    for t in np.unique(x[c == 0]):
        at_risk = (x >= t) if tl is None else (x >= t) & (tl < t)
        died = (x == t) & (c == 0)
        r = float(n[at_risk].sum())
        d = float(n[died].sum())
        if r <= 1 or d <= 0:
            continue
        sr = float((s[at_risk] * n[at_risk]).sum())
        s2r = float((s[at_risk] ** 2 * n[at_risk]).sum())
        u += float((s[died] * n[died]).sum()) - d * sr / r
        v += d * (r - d) / (r - 1.0) * (s2r / r - (sr / r) ** 2)
    if v <= 0:
        return None
    stat = u * u / v
    return {"statistic": stat, "dof": 1, "p_value": float(chi2.sf(stat, 1)), "scores": "the group values"}


def _of(values, mask):
    """A column's rows under ``mask``, or None where there's no such column."""
    return None if values is None else values[mask]


def read_as_the_data_is(reading: Optional[dict], *, time_column: str, group_column: str,
                        count_column: Optional[str], entry_column: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """The count and entry-age columns when none was named: the ones the dataset's own reading uses, as every fit
    from it does. A row standing for 40 units, or a unit first watched at 900 days, would otherwise be compared as
    one unit watched from new, with nothing said. "" says there is none. Returns ``(count_column, entry_column)``."""
    r = reading or {}
    stretches = bool(r.get("i")) and r.get("xr") == time_column  # start and stop rows: each stretch from its start
    if time_column not in (r.get("x"), r.get("xr")):
        r = {}
    taken = {time_column, group_column}
    if count_column is None and r.get("n") not in taken:
        count_column = r.get("n")
    if entry_column is None:
        found = r.get("xl") if stretches else r.get("tl")
        entry_column = found if found not in taken else None
    return count_column or None, entry_column or None


def entry_set_aside(reading: Optional[dict], df: pd.DataFrame, *, time_column: str, group_column: str) -> Optional[dict]:
    """The entry-age column the dataset is read with and how many units it says entered late, when a comparison was
    asked to count every unit from new instead: ``{"column", "entered_late"}``, for the answer to say so (it can
    change a group's failure rate by half). None when the data has none."""
    count, column = read_as_the_data_is(reading, time_column=time_column, group_column=group_column,
                                        count_column=None, entry_column=None)
    if not column or column not in df.columns:
        return None
    ages = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
    n = (pd.to_numeric(df[count], errors="coerce").to_numpy(dtype=float) if count and count in df.columns
         else np.ones(len(df)))
    late = int(round(float(np.nansum(np.where(ages > 0, n, 0.0)))))
    return {"column": column, "entered_late": late} if late else None


def _entry_ages(df: pd.DataFrame, column: str, x: np.ndarray, keep: np.ndarray, called: str) -> np.ndarray:
    """Each row's entry age, blank for a unit watched from new. One at or past the row's own time is refused, as
    every life fit refuses it: the unit was never seen running."""
    raw = pd.to_numeric(df[column], errors="coerce").to_numpy(dtype=float)
    blank = (df[column].isna() | (df[column].astype(str).str.strip() == "")).to_numpy()
    words = keep & np.isnan(raw) & ~blank
    if words.any():
        shown = ", ".join(pd.unique(df[column][words].astype(str))[:3])
        raise CompareGroupsError(f"{called} must hold the age each unit was first watched at, or be blank; found: {shown}.")
    late = keep & ~np.isnan(raw) & (raw >= x)
    if late.any():
        k = int(late.sum())
        rows = [str(int(i) + 1) for i in np.flatnonzero(late)[:5]]
        raise CompareGroupsError(
            f"{k:,} row{'s have an' if k != 1 else ' has an'} age first watched ({called}) at or after "
            f"{'their' if k != 1 else 'its'} own time: row{'s' if k != 1 else ''} {', '.join(rows)}"
            f"{f' and {k - 5:,} more' if k > 5 else ''}. A unit has to be seen running for some time to count.")
    return np.where(np.isnan(raw), -np.inf, raw)


def _windows():
    """The comparison for inspection windows, which is built on this module."""
    from backend.services import compare_windows

    return compare_windows


def _columns_check(df: pd.DataFrame, **columns) -> None:
    names = [str(c) for c in df.columns]
    for role, col in columns.items():
        if col and col not in df.columns:
            raise CompareGroupsError(
                f"Column '{col}' ({role.replace('_', ' ')}) isn't in the data. Columns: {', '.join(names)}.")


def prepare(
    df: pd.DataFrame,
    *,
    time_column: str,
    group_column: str,
    censor_column: Optional[str] = None,
    count_column: Optional[str] = None,
    cause_column: Optional[str] = None,
    entry_column: Optional[str] = None,
    c_invert: bool = False,
    c_map: Optional[dict] = None,
    names: Optional[dict] = None,
    windows: Optional[dict] = None,
) -> dict:
    """Pull times, flags, counts, group labels (and failure modes) out of a
    dataset, dropping rows with no time or no group. Only right-censoring
    (0 = failed, 1 = still running) is accepted: the log-rank test needs it.
    A status column of words ("Failed", "Removed, OK") is read as the fit
    reads it: by ``c_map`` (``{"Failed": 0, "Removed, OK": 1}``) when given,
    else by the words' meaning; a value whose meaning can't be told is
    refused with the values to map. ``entry_column`` is the age each unit was
    first watched at (late entry, left truncation; blank = from new): it's at
    risk only from then on. ``names`` says how a column reads in an
    error message (for inline data, the argument that filled it, e.g.
    ``{"c": "`censored`"}``, #211). ``windows`` (:func:`compare_windows.the_data_has`) names the two columns of
    data whose failures were found at inspections, compared as such."""
    names = names or {}

    def called(col: str, role: str) -> str:
        return names.get(col) or f"{role} column '{col}'"
    if not time_column:
        raise CompareGroupsError("Choose the column that holds the times.")
    if not group_column:
        raise CompareGroupsError("Choose the column to split the data by.")
    _columns_check(df, time_column=time_column, group_column=group_column,
                   time_right_column=(windows or {}).get("xr"), censor_column=censor_column, count_column=count_column, cause_column=cause_column,
                   entry_column=entry_column)
    if group_column == time_column:
        raise CompareGroupsError("Split by a column other than the time column.")
    status_words = None
    if censor_column and (c_map or not _numeric_flags(df[censor_column])):
        df, status_words = _read_status_words(df, censor_column, c_map, called(censor_column, "Status"))
    if c_invert and status_words is None:
        if not censor_column:
            raise CompareGroupsError("'1 = failed' flips the censor column: choose one too.")
        try:
            df = fitting.invert_censor_column(df, censor_column)
        except fitting.FitError as exc:
            text = str(exc)
            if censor_column in names:
                text = text.replace(f"Censor column '{censor_column}'", names[censor_column])
            raise CompareGroupsError(text) from exc

    labels = np.array([_label(v) for v in df[group_column]], dtype=object)
    if windows:
        if group_column in windows.values():
            raise CompareGroupsError("Split by a column other than the ones that hold the ages.")
        out = _windows().read(df, windows, labels=labels, censor_column=censor_column, count_column=count_column,
                              entry_column=entry_column, cause_column=cause_column)
        if status_words:
            out["read_as"]["meanings"] = status_words
        return out
    x = pd.to_numeric(df[time_column], errors="coerce").to_numpy(dtype=float)
    keep = np.isfinite(x) & np.array([lab is not None for lab in labels])
    dropped = int((~keep).sum())

    if censor_column:
        c = pd.to_numeric(df[censor_column], errors="coerce").to_numpy(dtype=float)
        bad = keep & ~np.isin(c, (0, 1))
        if bad.any():
            shown = ", ".join(pd.unique(df[censor_column][bad].astype(str))[:5])
            raise CompareGroupsError(
                f"{called(censor_column, 'Censor')} must hold 0 (failed) or 1 (still running) on every row; "
                f"found: {shown}. These tests need right-censored data only.")
    else:
        c = np.zeros_like(x)
    if count_column:
        n = pd.to_numeric(df[count_column], errors="coerce").to_numpy(dtype=float)
        bad = keep & ~(np.isfinite(n) & (n > 0))
        if bad.any():
            raise CompareGroupsError(f"{called(count_column, 'Count')} must hold a positive number on every row.")
    else:
        n = np.ones_like(x)
    tl = _entry_ages(df, entry_column, x, keep, called(entry_column, "Entry age")) if entry_column else None
    cause = None
    if cause_column:
        cause = np.array([_label(v) for v in df[cause_column]], dtype=object)

    x, c, n, labels, tl = x[keep], c[keep].astype(int), n[keep], labels[keep], _of(tl, keep)
    if cause is not None:
        # The failure-mode column sets the status as the competing-risks fit
        # reads it: with no status column a blank mode is a unit still
        # running, not a failure.
        try:
            c, modes = statuses_from_modes(list(cause[keep]), c if censor_column else None,
                                           names.get(cause_column) or f"“{cause_column}”")
        except FailureModeError as exc:
            raise CompareGroupsError(str(exc)) from exc
        cause = np.array(modes, dtype=object)
    # A time below 0, or a failure at 0, named by its row in the data (rows
    # left out above are skipped), as every life fit names them.
    full_x, full_c = np.full(keep.size, np.nan), np.ones(keep.size)
    full_x[keep], full_c[keep] = x, c
    refused = fitting.nonparametric_range_message({"x": full_x, "c": full_c}, "Kaplan-Meier",
                                                  what="a comparison of groups", ranges=False)
    if refused:
        raise CompareGroupsError(refused)
    out = {"x": x, "c": c, "n": n, "group": labels, "dropped": dropped}
    if cause is not None:
        out["cause"] = cause
    if tl is not None and np.isfinite(tl).any():
        out["tl"] = tl
    # How the rows were read, to show beside the answer: "35 failed, 25
    # still running", by the column (or none) that said so.
    out["read_as"] = {
        "failed": int(round(float(n[c == 0].sum()))), "running": int(round(float(n[c == 1].sum()))),
        "status_column": censor_column or None, "cause_column": cause_column or None,
        "count_column": count_column or None, "entry_column": entry_column or None,
        "entered_late": int(round(float(n[tl > 0].sum()))) if tl is not None else 0,
    }
    if status_words:
        out["read_as"]["meanings"] = status_words
    return out


def auto_status(df: pd.DataFrame, *, time_column: str, group_column: str, censor_column: Optional[str],
                cause_column: Optional[str], all_failed: bool = False) -> tuple[Optional[str], Optional[str], bool]:
    """The status column to read when none was chosen: a dataset that has one
    ("Status": Failed / Removed, OK) never has its still-running units counted
    as failures by default. ``all_failed`` says every row really failed.
    Returns ``(censor_column, note, c_invert)``: the note says which column was
    read; ``c_invert`` is true for a 0/1 flag named for failing ("failed",
    "event"), which is 1 when the unit failed."""
    if censor_column or cause_column or all_failed:
        return censor_column, None, False
    from backend.services.datasets import one_means_failed, status_column

    found = status_column(df, skip={time_column, group_column})
    if not found:
        return None, None, False
    invert = bool(_numeric_flags(df[found])) and one_means_failed(found)
    return found, status_note(found, invert), invert


def status_note(column: str, invert: bool) -> str:
    """Said when the caller named no status column and one was read anyway."""
    return (f"“{column}” was read as which units failed and which were still running"
            f"{' (1 = failed)' if invert else ''}. If every row really is a failure, say so (all_failed) "
            "and it is left out.")


def _numeric_flags(col: pd.Series) -> bool:
    """A column of numbers (or blanks) only: read as 0/1 codes, not words."""
    vals = col.dropna()
    return bool(vals.empty or pd.to_numeric(vals, errors="coerce").notna().all())


def _read_status_words(df: pd.DataFrame, column: str, c_map: Optional[dict], called: str):
    """``df`` with a status column of words turned into 0 / 1, and what each
    word was read as (``{"Failed": "failed", "Removed, OK": "still running"}``).
    ``c_map`` wins; otherwise each word by its meaning, as the fit wizard
    guesses it. A word whose meaning can't be told stops the comparison."""
    from backend.services.datasets import status_code

    if c_map:
        try:
            out = fitting.map_censor_column(df, column, c_map)
        except fitting.FitError as exc:
            raise CompareGroupsError(str(exc)) from exc
        bad = ~out[column].isin((0, 1))
        if bad.any():
            raise CompareGroupsError(f"{called} can only mean failed or still running here: these tests need "
                                     "right-censored data.")
        codes = {str(k): int(v) for k, v in c_map.items()}
    else:
        values = [str(v).strip() for v in pd.unique(df[column].dropna()) if str(v).strip()]
        codes = {v: status_code(v, column) for v in values}
        unknown = [v for v, code in codes.items() if code is None]
        if unknown:
            shown = ", ".join(f"“{v}”" for v in unknown[:5])
            raise CompareGroupsError(
                f"Say whether {shown} in {called} mean{'s' if len(unknown) == 1 else ''} failed or still running "
                "under the status column.")
        blank = df[column].isna() | (df[column].astype(str).str.strip() == "")
        if blank.any():
            k = int(blank.sum())
            raise CompareGroupsError(
                f"{k} row{'s' if k != 1 else ''} {'have' if k != 1 else 'has'} no value in {called}. Fill in "
                "whether each unit failed or was still running.")
        out = df.copy()
        out[column] = df[column].map(lambda v: codes.get(str(v).strip())).astype(int)
    words = {k: ("failed" if int(v) == 0 else "still running") for k, v in codes.items()}
    return out, words


def from_dataset(
    df: pd.DataFrame,
    reading: Optional[dict],
    *,
    time_column: str,
    group_column: str,
    time_right_column: Optional[str] = None,
    censor_column: Optional[str] = None,
    count_column: Optional[str] = None,
    cause_column: Optional[str] = None,
    entry_column: Optional[str] = None,
    c_invert: bool = False,
    c_map: Optional[dict] = None,
    all_failed: bool = False,
) -> dict:
    """:func:`prepare` for a saved dataset, read as its ``reading`` says wherever a column wasn't named: its
    inspection windows, its status column (never "all failed" by default), its count and its entry ages."""
    windows = _windows().the_data_has(reading, time_column=time_column, group_column=group_column,
                                      time_right_column=time_right_column)
    hint = None
    if windows is None:
        said = reading or {}
        if not censor_column and not cause_column and not all_failed and said.get("c") in df.columns \
                and said["c"] not in (time_column, group_column):
            # The status column the dataset's reading names, as every fit from it takes.
            censor_column, c_invert = said["c"], bool(said.get("c_invert"))
            hint = status_note(censor_column, c_invert)
        censor_column, guessed, flip = auto_status(
            df, time_column=time_column, group_column=group_column, censor_column=censor_column or None,
            cause_column=cause_column or None, all_failed=all_failed)
        c_invert, hint = c_invert or flip, hint or guessed
        if not c_map and not c_invert and censor_column and said.get("c") == censor_column:
            c_map = said.get("c_map")  # what its words mean was said when the data came in
    elif not censor_column and not all_failed and (reading or {}).get("c") not in (None, "", group_column):
        # A blank found-failed age says still running; a status column the windows were saved with says it too.
        censor_column, c_invert, c_map = reading["c"], bool(reading.get("c_invert")), reading.get("c_map")
    clock = windows["xr"] if windows else time_column
    aside = entry_set_aside(reading, df, time_column=clock, group_column=group_column) if entry_column == "" else None
    count_column, entry_column = read_as_the_data_is(
        reading, time_column=clock, group_column=group_column, count_column=count_column, entry_column=entry_column)
    data = prepare(df, time_column=time_column, group_column=group_column, censor_column=censor_column or None,
                   count_column=count_column, cause_column=cause_column or None, entry_column=entry_column,
                   c_invert=c_invert, c_map=c_map or None, windows=windows)
    data["status_hint"] = hint
    if aside:
        data["read_as"]["entry_set_aside"] = aside
    return data


# ---------------------------------------------------------------------------
# The comparison
# ---------------------------------------------------------------------------

def _p_text(p: float) -> str:
    if p is None or not np.isfinite(p):
        return "p = n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.2g}" if p < 0.01 else f"p = {p:.2f}"


def step_curve(km, band: bool = False) -> dict:
    """A non-parametric estimate's step curve from (0, 1), thinned for plotting. ``band``: with its 90% two-sided
    ``lower`` and ``upper`` at each point (SurPyval's own, as a non-parametric model's page draws them)."""
    xs = np.concatenate([[0.0], np.asarray(km.x, dtype=float)])
    R = np.concatenate([[1.0], np.asarray(km.R, dtype=float)])
    if xs.size > _CURVE_POINTS:
        idx = np.unique(np.linspace(0, xs.size - 1, _CURVE_POINTS).round().astype(int))
        xs, R = xs[idx], R[idx]
    out = {"x": [float(v) for v in xs], "R": [float(v) for v in R]}
    return {**out, **_curve_band(km, xs)} if band else out


def _curve_band(km, xs) -> dict:
    try:
        with ignore_warnings():
            ends = np.asarray(km.cb(xs, on="sf", alpha_ci=CI_ALPHA, bound="two-sided"), dtype=float)
    except Exception:  # noqa: BLE001 - a curve with no band beats no curve
        left_out("compare_groups._curve_band")
        return {}
    if ends.shape != (len(xs), 2):
        return {}
    return {k: [None if v is None else min(max(v, 0.0), 1.0) for v in map(_num, ends[:, i])]
            for i, k in enumerate(("lower", "upper"))}


def _median(km) -> Optional[float]:
    R = np.asarray(km.R, dtype=float)
    hit = np.nonzero(R <= 0.5)[0]
    return float(np.asarray(km.x, dtype=float)[hit[0]]) if hit.size else None


def _num(v) -> Optional[float]:
    v = float(v)
    return v if np.isfinite(v) else None


def _bounded(v, tau: float) -> Optional[float]:
    v = _num(v)
    return None if v is None else min(max(v, 0.0), float(tau))


def _failed_by(km, t: float) -> tuple[float, float]:
    """The Kaplan–Meier fraction failed by ``t``, F(t) = 1 − S(t), and its
    Greenwood variance, S(t)² · Σ d / (r (r − d)) over the failures up to t."""
    xs = np.asarray(km.x, dtype=float)
    k = int(np.searchsorted(xs, float(t), side="right")) - 1
    if k < 0:
        return 0.0, 0.0
    s = float(np.asarray(km.R, dtype=float)[k])
    g = float(np.asarray(km.greenwood, dtype=float)[k])
    var = 0.0 if s <= 0.0 or not np.isfinite(g) else s * s * g
    return 1.0 - s, var


def exact_share(share: float, survived: float, failed: float) -> Optional[dict]:
    """The bounds on a fraction failed of 0 or 1, where Greenwood's variance is 0: no failure among three units
    isn't proof that none fails. Exact binomial (Clopper–Pearson) on the units whose state at the end of the
    window is known: ``survived`` it, or ``failed`` by it. {lower, upper: 90% two-sided; one_sided: 90% upper};
    None for any other fraction, whose spread Greenwood gives."""
    a = CI_ALPHA / 2
    if share <= 1e-12:
        m = float(survived)
        none = m <= 0  # nobody watched to the end from new: nothing bounds it
        return {"lower": 0.0, "upper": 1.0 if none else 1.0 - a ** (1.0 / m),
                "one_sided": 1.0 if none else 1.0 - CI_ALPHA ** (1.0 / m)}
    if share >= 1.0 - 1e-12:
        return {"lower": 0.0 if failed <= 0 else a ** (1.0 / float(failed)), "upper": 1.0, "one_sided": 1.0}
    return None


def share_ends(share: float, var: Optional[float], exact: Optional[dict]) -> Optional[tuple[float, float]]:
    """A fraction failed's 90% two-sided ends: exact where all or none failed, else ± z · √variance."""
    if exact:
        return exact["lower"], exact["upper"]
    if var is None:
        return None
    half = float(_Z_TWO_SIDED) * float(np.sqrt(var))
    return share - half, share + half


def difference_ends(v: float, ends, v_ref: float, ends_ref) -> tuple[Optional[float], Optional[float]]:
    """The 90% two-sided ends of ``v − v_ref`` from each one's own ends, squared and added (the two are
    independent). With two normal intervals it is v − v_ref ± z · √(Var + Var_ref)."""
    if ends is None or ends_ref is None:
        return None, None
    d = v - v_ref
    return (d - float(np.hypot(v - ends[0], ends_ref[1] - v_ref)),
            d + float(np.hypot(ends[1] - v, v_ref - ends_ref[0])))


def _known_at(x, c, n, tl, t: float) -> tuple[float, float]:
    """How many units, of those watched from new, are known to have survived ``t`` and to have failed by it."""
    new = np.ones(len(x), dtype=bool) if tl is None else tl <= 0
    failed = (c == 0) & (x <= t)
    return float(n[new & ~failed & (x >= t)].sum()), float(n[new & failed].sum())


def _failed_by_upper(km, t: float) -> Optional[float]:
    """F(t)'s 90% one-sided upper bound (the app's rule for a failure
    probability), from SurPyval's Kaplan–Meier bounds."""
    try:
        with ignore_warnings():
            v = float(np.ravel(km.cb(float(t), on="ff", alpha_ci=CI_ALPHA, bound="upper"))[0])
    except Exception:  # noqa: BLE001 - no bound beats a wrong one
        left_out("compare_groups._failed_by_upper")
        return None
    return min(max(v, 0.0), 1.0) if np.isfinite(v) else None


def _rate(x, n, failures: int, tl=None) -> dict:
    """A group's failures over the time its units were watched, per unit of time, with its exact 90% two-sided
    interval (chi-squared, a set end of watching): the annualised failure rate a fleet is tracked by."""
    watched = float(np.sum(n * (x - (0.0 if tl is None else np.maximum(tl, 0.0)))))
    if watched <= 0:
        return {"watched": watched, "value": None, "ci": None}
    info = {"r": float(failures), "T": watched, "terminated": exact_exponential.TIME}
    return {"watched": watched, "value": failures / watched,
            "ci": [float(v) for v in exact_exponential.rate_interval(info, CI_ALPHA)]}


def _weibull(x, c, n, unit: Optional[str], tl=None, tau: Optional[float] = None) -> dict:
    """A plain Weibull of one group's rows, as the fit page gives it: the shape and scale with their 90%
    two-sided intervals, the B10 with its 90% one-sided lower bound and the fraction failed by ``tau`` with its
    90% one-sided upper one, as the Calculator gives it; or ``{"reason"}`` where there's none."""
    rows, roles = {"x": x, "c": c, "n": n}, {"x": "x", "c": "c", "n": "n"}
    if tl is not None:
        rows["tl"], roles["tl"] = np.where(np.isfinite(tl), tl, np.nan), "tl"
    return weibull_of(pd.DataFrame(rows), roles, int(n[c == 0].sum()), unit, tau)


def weibull_of(rows: pd.DataFrame, roles: dict, failures: int, unit: Optional[str], tau: Optional[float] = None) -> dict:
    """:func:`_weibull` for rows whose columns take the ``roles`` a fit reads."""
    if failures < 2:
        return {"reason": "needs at least 2 failures"}
    try:
        with ignore_warnings():
            fit = fitting.fit("weibull", rows, roles, unit=unit)
    except Exception:  # noqa: BLE001 - the comparison stands without it
        left_out("compare_groups._weibull")
        return {"reason": "no fit"}
    if not fit.get("fit_ok", True):
        return {"reason": "the fit didn't converge"}
    params = {p["name"]: p for p in fit["params"]}
    b10 = next((b for b in (fit.get("life") or {}).get("b_lives") or [] if b["label"] == "B10"), {})
    return {"beta": params["beta"]["value"], "beta_ci": params["beta"].get("ci"),
            "alpha": params["alpha"]["value"], "alpha_ci": params["alpha"].get("ci"),
            "b10": b10.get("value"), "b10_lower": b10.get("lower"), **_weibull_failed_by(params, fit, tau)}


def _weibull_failed_by(params: dict, fit: dict, tau: Optional[float]) -> dict:
    if tau is None:
        return {}
    share = float(-np.expm1(-((tau / params["alpha"]["value"]) ** params["beta"]["value"])))
    try:
        upper = fitting.confidence_bounds(fit["functions"]["model_id"], "ff", CI_ALPHA, "upper", at=[tau])["upper"][0]
    except Exception:  # noqa: BLE001 - no bound beats a wrong one
        left_out("compare_groups._weibull_failed_by")
        upper = None
    return {"failed_by_tau": share, "failed_by_tau_upper": upper}


def window(tau: Optional[float], longest: dict) -> tuple[float, str, list[str]]:
    """The time to compare over: ``tau``, or without one the last time seen in the group whose data ends first
    (``longest``: {group: its last time}), where a longer one is capped. Returns ``(tau, how it was set, notes)``."""
    short = min(longest, key=lambda g: longest[g])
    horizon = longest[short]
    notes: list[str] = []
    source = "given"
    if tau is None:
        tau, source = horizon, "auto"
    else:
        tau = float(tau)
        if not np.isfinite(tau) or tau <= 0:
            raise CompareGroupsError("The RMST horizon must be a positive time.")
        if tau > horizon:
            notes.append(
                f"The horizon {fmt_num(tau)} goes past the last time in group '{short}' "
                f"({fmt_num(horizon)}), so it was capped there: beyond it that group's curve has no data, "
                "and its average life would be extrapolated.")
            tau, source = horizon, "capped"
    if tau <= 0:
        raise CompareGroupsError("Every time in one group is 0: there is no window to average life over.")
    return tau, source, notes


def few_failures(group: str, failures: int) -> list[str]:
    """What to know about a group with no failures or only a few, as notes."""
    if failures == 0:
        return [f"Group '{group}' has no failures, so its curve stays at 1."]
    if failures < 5:
        return [f"Group '{group}' has only {failures} failure{'s' if failures > 1 else ''}: "
                "the tests have little power to find a difference."]
    return []


def compare_groups(
    data: dict,
    *,
    groups: Optional[list] = None,
    reference: Optional[str] = None,
    tau: Optional[float] = None,
    unit: Optional[str] = None,
    group_column: Optional[str] = None,
) -> dict:
    """Compare the groups in ``data`` (from :func:`prepare`).

    ``groups`` picks and orders the groups to compare (default: every group,
    numbers in numeric order); ``reference`` is the group the RMST differences
    are measured from (default: the first); ``tau`` is the RMST horizon
    (default: the shortest group's longest observed time, so every curve is
    backed by data up to it). A longer ``tau`` is capped there, with a note
    (#211): past it a curve would be held flat and the average life — and
    the verdict on it — extrapolated."""
    lab = data["group"]
    present = _natural_order(lab.tolist())
    if groups:
        wanted = [g for g in (_label(g) for g in groups) if g is not None]
        missing = [g for g in wanted if g not in present]
        if missing:
            raise CompareGroupsError(
                f"No rows in group(s) {', '.join(repr(g) for g in missing)}. Groups: {', '.join(present)}.")
        order = list(dict.fromkeys(wanted))
    else:
        order = present
    if len(order) < 2:
        what = f" '{group_column}'" if group_column else ""
        raise CompareGroupsError(
            f"The column{what} has only one group ({order[0] if order else 'none'}) — choose a column that "
            "splits the data into two or more groups." if not groups else "Choose at least two groups.")
    if len(order) > MAX_GROUPS:
        raise CompareGroupsError(
            f"That column splits the data into {len(order)} groups; compare at most {MAX_GROUPS} at once. "
            "A column with a different value on almost every row (a continuous measurement) isn't a "
            "grouping — to see its effect on life, fit a proportional-hazards model on it instead.")
    sel = np.isin(lab, order)
    if reference is not None:
        reference = _label(reference)
        if reference not in order:
            raise CompareGroupsError(f"The reference group '{reference}' isn't one of: {', '.join(order)}.")
    else:
        reference = order[0]
    if "windows" in data:
        rows = {k: data[k][sel] for k in ("lo", "hi", "c", "n", "group")}
        return _windows().compare({**data, **rows}, order=order, reference=reference, tau=tau, unit=unit,
                                  group_column=group_column)
    x, c, n, lab, tl = data["x"][sel], data["c"][sel], data["n"][sel], lab[sel], _of(data.get("tl"), sel)

    kms: dict = {}
    for g in order:
        m = lab == g
        try:
            kms[g] = KaplanMeier.fit(x[m], c=c[m], n=n[m], tl=_of(tl, m))
        except Exception as exc:  # noqa: BLE001 - surfaced as a user message
            raise CompareGroupsError(f"Group '{g}': {exc}") from exc

    # With no unit, say "time units" rather than leave a bare number (#211).
    us = f" {unit_in_text(unit)}" if unit and unit.strip() else " time units"
    longest = {g: float(np.max(x[lab == g])) for g in order}
    tau, tau_source, notes = window(tau, longest)
    # The group whose data ends first sets the longest window every curve has data for.
    ends_first = min(longest, key=lambda g: longest[g])
    summaries = []
    exact: dict = {}  # the groups where none, or all, had failed by the end of the window
    lives: dict = {}  # each group's average life and its 90% two-sided ends
    for g in order:
        m = lab == g
        failures = int(n[m][c[m] == 0].sum())
        units = int(round(n[m].sum()))
        r = kms[g].rmst(tau=tau, alpha_ci=CI_ALPHA)
        share = _failed_by(kms[g], tau)[0]
        exact[g] = exact_share(share, *_known_at(x[m], c[m], n[m], _of(tl, m), tau))
        lives[g] = (r["lower"], r["upper"])
        if share <= 1e-12:  # none failed: the average life is at least the window times the share surviving it
            lives[g] = (tau * (1.0 - exact[g]["upper"]), tau)
        summaries.append({
            "group": g,
            "units": units,
            "failures": failures,
            "censored": units - failures,
            "median": _median(kms[g]),
            "rmst": _num(r["rmst"]),
            # An average life over [0, tau] lies in [0, tau]: the normal
            # interval's bounds are clipped to it (#211).
            "rmst_lower": _bounded(lives[g][0], tau),
            "rmst_upper": _bounded(lives[g][1], tau),
            # The fraction failed by the end of the window (Kaplan–Meier), with its
            # 90% one-sided upper bound.
            "failed_by_tau": share,
            "failed_by_tau_upper": exact[g]["one_sided"] if exact[g] else _failed_by_upper(kms[g], tau),
            "failed_by_tau_exact": exact[g] is not None,
            "curve": step_curve(kms[g], band=True),
            "rate": _rate(x[m], n[m], failures, _of(tl, m)),
            "weibull": _weibull(x[m], c[m], n[m], unit, _of(tl, m), tau),
        })
        notes += few_failures(g, failures)

    if tl is not None:
        # Before a group's first entry age nobody was watched, so its curve can only start there.
        for g in order:
            starts = float(np.min(tl[lab == g]))
            if starts > 0:
                notes.append(f"Nobody in group '{g}' was watched before {fmt_num(starts)}{us}, so its curve starts "
                             "there, at 1: failures before it can't be seen.")

    # The k-sample log-rank test and its weighted variants.
    tests = []
    with ignore_warnings():
        for wid, label in _WEIGHTINGS:
            r = logrank(x, lab, c=c, n=n, weighting=wid, tl=tl)
            tests.append({"id": wid, "label": label, "statistic": float(r.statistic), "dof": int(r.dof),
                          "p_value": float(r.p_value)})
    primary = tests[0]

    differences = []
    for g in order:
        if g == reference:
            continue
        d = rmst_diff(kms[g], kms[reference], tau=tau, alpha_ci=CI_ALPHA)
        if any(k["failed_by_tau"] <= 1e-12 for k in summaries if k["group"] in (g, reference)):
            life = {k["group"]: k["rmst"] for k in summaries}
            low, high = difference_ends(life[g], lives[g], life[reference], lives[reference])
            d = {**d, "lower": low, "upper": high, "p_value": np.nan}  # its normal test has no spread to use
        differences.append({
            "group": g, "reference": reference,
            "difference": _num(d["difference"]), "lower": _num(d["lower"]), "upper": _num(d["upper"]),
            "p_value": None if not np.isfinite(d["p_value"]) else float(d["p_value"]),
        })

    # The fraction failed by the end of the window, each group minus the reference,
    # with a 90% two-sided interval from the Greenwood variances (the groups are
    # independent): F_g − F_ref ± z · √(Var_g + Var_ref); from the exact binomial
    # bounds for a group where none, or all, failed.
    f_ref, v_ref = _failed_by(kms[reference], tau)
    failed_differences = []
    for g in order:
        if g == reference:
            continue
        f_g, v_g = _failed_by(kms[g], tau)
        low, high = difference_ends(f_g, share_ends(f_g, v_g, exact[g]), f_ref, share_ends(f_ref, v_ref, exact[reference]))
        failed_differences.append({"group": g, "reference": reference, "difference": f_g - f_ref,
                                   "lower": max(low, -1.0), "upper": min(high, 1.0)})

    pairwise = _pairwise(x, c, n, lab, order, tl)
    trend = _trend(x, c, n, lab, order, tl)
    out = {
        "unit": (unit or "").strip(),
        "group_column": group_column,
        # Each pair's log-rank with Holm's adjustment, and the trend test over number groups (ANA-NRP-31).
        "pairwise": pairwise,
        "trend": trend,
        # The pairs whose failure rates swap with age: what each pair's log-rank p-value can hide.
        "swaps": _swaps(x, c, n, lab, order, tl),
        # The differences from the reference are each pair on its own: not adjusted for multiple comparisons.
        "differences_adjusted": False,
        "groups": summaries,
        "reference": reference,
        "tau": float(tau),
        # How the window was set: "auto" (none given), "given", or "capped" (a longer one cut to the
        # data), and the group whose data ends first (it sets the longest window there is data for).
        "tau_source": tau_source,
        "tau_group": ends_first,
        "alpha": ALPHA,
        "ci_level": round(1.0 - CI_ALPHA, 6),
        "logrank": primary,
        "tests": tests,
        "rmst_differences": differences,
        "failed_by_tau_differences": failed_differences,
        "rows_used": int(len(x)),
        "rows_dropped": int(data.get("dropped") or 0),
    }
    out["read_as"] = data.get("read_as")
    if data.get("status_hint"):
        notes.insert(0, data["status_hint"])
    if data.get("dropped"):
        notes.append(f"{data['dropped']} row{'s' if data['dropped'] != 1 else ''} with no time or no group "
                     "left out.")
    if "cause" in data:
        out["competing_risks"] = _gray(x, c, n, lab, data["cause"][sel], order) if tl is None else {
            "available": False,
            "reason": "Gray's test takes units watched from new only, and some of these entered late. The log-rank "
                      "test above counts each from the age it was first watched."}
    # No failure while two groups are both still observed (all of one group
    # censored before the other's first failure, or no failures at all):
    # the log-rank test has no degrees of freedom and nothing to compare.
    out["comparable"] = primary["dof"] > 0
    if not out["comparable"]:
        notes.append("No failure happens while the groups are all still under observation, so the log-rank "
                     "test has nothing to compare (0 degrees of freedom; its p = 1 means nothing).")
    out["verdict"] = _verdict(out, us)
    out["notes"] = notes
    return out


def _gray(x, c, n, lab, cause, order) -> dict:
    """Gray's test per failure mode: does each group's chance of failing BY
    THAT MODE differ, with the other modes competing?"""
    failed = c == 0
    # prepare() gave every failure a mode and every unit still running none.
    e = np.array([cause[i] if failed[i] else None for i in range(len(x))], dtype=object)
    modes = pd.Series(n[failed], index=e[failed]).groupby(level=0).sum().sort_values(ascending=False)
    if len(modes) < 2:
        return {"available": False,
                "reason": "Every failure has the same mode, so there are no competing risks: "
                          "the log-rank test above already answers the question."}
    results = []
    for mode in list(modes.index)[:MAX_CAUSES]:
        try:
            r = gray_test(x, e, lab, event=mode, c=c, n=n)
        except Exception as exc:  # noqa: BLE001 - one mode failing shouldn't sink the rest
            left_out("compare_groups._gray")
            results.append({"mode": mode, "failures": int(modes[mode]), "error": client_message(exc)})
            continue
        p = float(r.p_value)
        results.append({"mode": mode, "failures": int(modes[mode]), "statistic": float(r.statistic),
                        "dof": int(r.df), "p_value": p, "significant": p < ALPHA})
    out = {"available": True, "results": results}
    if len(modes) > MAX_CAUSES:
        out["note"] = f"The {MAX_CAUSES} most common of {len(modes)} failure modes are tested."
    return out


def _named(column: Optional[str]):
    """How a group reads in a sentence: a number or a code of a letter or two
    takes the column's name ('kV 30', 'supplier B'); a word reads alone
    ('Maintained', not 'arm Maintained')."""
    def name(label: str) -> str:
        if not column or label.lower().startswith(str(column).lower()):
            return label
        try:
            float(label)
        except ValueError:
            if len(label) > 2:
                return label
        return f"{column} {label}"
    return name


def _verdict(out: dict, us: str) -> dict:
    """The log-rank p-value and the restricted mean lives as labelled numbers,
    no verdict. ``better`` / ``worse`` are the groups with the highest and
    lowest restricted mean life, set only when the log-rank test rejects."""
    name = _named(out.get("group_column"))
    p = out["logrank"]["p_value"]
    significant = p < ALPHA
    tau_s = f"{fmt_num(out['tau'])}{us}"
    groups = out["groups"]
    if not out.get("comparable", True):
        who = (f"{name(groups[0]['group'])} and {name(groups[1]['group'])}" if len(groups) == 2
               else f"The {len(groups)} groups")
        return {"significant": False, "better": None, "worse": None,
                "text": (f"{who}: no common window (no failure while "
                         f"{'both' if len(groups) == 2 else 'they all'} still have units under observation).")}
    if len(groups) == 2:
        d = out["rmst_differences"][0]
        ref, other = d["reference"], d["group"]
        diff, lo, hi = d["difference"], d["lower"], d["upper"]
        if diff is None or lo is None or hi is None:
            return {"significant": significant, "better": None, "worse": None,
                    "text": f"Log-rank {_p_text(p)}."}
        if diff >= 0:
            best, worst, lo_b, hi_b = other, ref, lo, hi
        else:
            best, worst, lo_b, hi_b = ref, other, -hi, -lo
        text = (f"Log-rank {_p_text(p)}. Restricted mean life over the first {tau_s}, {name(best)} minus "
                f"{name(worst)}: {fmt_num(abs(diff))}{us} (90% CI {fmt_num(lo_b)} to {fmt_num(hi_b)}{us}).")
        return {"significant": significant, "better": best if significant else None,
                "worse": worst if significant else None, "text": text}

    ranked = sorted((g for g in groups if g["rmst"] is not None), key=lambda g: g["rmst"], reverse=True)
    if not ranked:
        return {"significant": significant, "better": None, "worse": None, "text": f"Log-rank {_p_text(p)}."}
    best, worst = ranked[0], ranked[-1]
    text = (f"Log-rank {_p_text(p)}. Restricted mean life over the first {tau_s}: highest {name(best['group'])} "
            f"{fmt_num(best['rmst'])}{us}, lowest {name(worst['group'])} {fmt_num(worst['rmst'])}{us}.")
    return {"significant": significant, "better": best["group"] if significant else None,
            "worse": worst["group"] if significant else None, "text": text}


def lean(result: dict, include_curves: bool = False) -> dict:
    """The comparison without its plotting curves (for an agent)."""
    if include_curves:
        return result
    out = {**result, "groups": [{k: v for k, v in g.items() if k != "curve"} for g in result["groups"]]}
    out["curves_omitted"] = "Pass include_curves=true for each group's Kaplan–Meier curve."
    return out
