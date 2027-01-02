"""A table and a column mapping turned into SurPyval's fit inputs: exact times and ranges,
truncation, interval rows, and what was read.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from backend.fitting.common import FitError
from backend.fitting.files import bad_number_message, read_dataframe


def _check_counts(name: str, col: np.ndarray) -> None:
    """A count column says how many units share each row, so it holds whole
    numbers: refuse one with decimals (a usage figure or a cost mapped as
    counts, #434) in words, before SurPyval does in its own."""
    finite = col[np.isfinite(col)]
    bad = finite[finite != np.round(finite)]
    if bad.size:
        raise FitError(
            f"“{name}” holds decimals (e.g. {bad[0]:.10g}), so it can't be a count: a count column says how "
            "many units share each row, in whole numbers. Leave Count empty, or pick another column."
        )


#: ``df.attrs`` key: rows left out because ``x`` and its range were both filled.
BOTH_FILLED_KEY = "x_and_range_rows"


def x_and_range_warning(rows: list[int], names: tuple[str, str, str]) -> str:
    """The warning for rows with ``x`` and a range both filled (0-based ``rows``)."""
    mask = np.zeros(max(rows) + 1, dtype=bool)
    mask[rows] = True
    k = len(rows)
    x, xl, xr = names
    return (f"{k} row{'s have' if k != 1 else ' has'} x ('{x}') and a range ('{xl}' to '{xr}') both filled, "
            f"so {'they are' if k != 1 else 'it is'} left out of the fit: {_row_list(mask, 8)}.")


def combine_exact_and_ranges(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """Read ``x`` and an ``xl``/``xr`` range mapped together, row by row.

    A sheet can hold an exact value on some rows and only a range on others:
    a row with ``x`` filled (and its range blank) is that exact value; a row
    with ``x`` blank is read from its range, as inspection data is (see
    :func:`read_interval_rows`). Both become one ``xl``/``xr`` pair, the exact
    rows with the same value twice, so every fit reads them as SurPyval's
    ``xl``/``xr`` with ``c``. A row with ``x`` and both range cells filled
    says two things at once: it is left out, never reconciled, and its row
    numbers (0-based, in the sheet's order) go in ``df.attrs[BOTH_FILLED_KEY]``
    for the warning (:func:`x_and_range_warning`). Returns ``df`` and
    ``mapping`` unchanged unless ``x``, ``xl`` and ``xr`` are all mapped (and
    no item column, whose rows are start and stop times). A row with no value
    in any of the three is refused in plain words."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not (m.get("x") and m.get("xl") and m.get("xr")) or m.get("i"):
        return df, mapping
    for name in (m["x"], m["xl"], m["xr"]):
        if name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    x, xl, xr = numbers(m["x"]), numbers(m["xl"]), numbers(m["xr"])
    exact = ~np.isnan(x)
    empty = ~exact & np.isnan(xl) & np.isnan(xr)
    if np.any(empty):
        k = int(empty.sum())
        raise FitError(f"{_row_list(empty).capitalize()} {'has' if k == 1 else 'have'} no value in "
                       f"'{m['x']}', '{m['xl']}' or '{m['xr']}'. Fill one in, or delete "
                       f"{'that row' if k == 1 else 'those rows'}.")
    both = exact & ~np.isnan(xl) & ~np.isnan(xr)
    out = df.copy()
    out[m["xl"]] = np.where(exact, x, xl)
    out[m["xr"]] = np.where(exact, x, xr)
    if both.any():
        if both.all():
            raise FitError(f"Every row has x ('{m['x']}') and a range ('{m['xl']}' to '{m['xr']}') both "
                           "filled, so none can be fitted. Clear x or the range on each row, or map only one.")
        out = out.loc[~both].reset_index(drop=True)
    out.attrs = {**df.attrs, BOTH_FILLED_KEY: [int(r) for r in np.flatnonzero(both)]}
    return out, {k: v for k, v in mapping.items() if k != "x"}


def x_and_range_rows(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Rows with ``x`` and its range both filled, for the Data step:
    ``{"count", "rows" (1-based, first few), "warning"}``, or None."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not (m.get("x") and m.get("xl") and m.get("xr")) or m.get("i"):
        return None
    if any(m[k] not in df.columns for k in ("x", "xl", "xr")):
        return None
    filled = [pd.to_numeric(df[m[k]], errors="coerce").notna().to_numpy() for k in ("x", "xl", "xr")]
    rows = [int(r) for r in np.flatnonzero(filled[0] & filled[1] & filled[2])]
    if not rows:
        return None
    return {"count": len(rows), "rows": [r + 1 for r in rows[:8]],
            "warning": x_and_range_warning(rows, (m["x"], m["xl"], m["xr"]))}


def truncation_problem(df: pd.DataFrame, mapping: dict) -> Optional[dict]:
    """Rows that can't be read with their observation window, per row: a value
    (``x``, or ``xr`` / ``xl`` for a range) above the row's ``tr`` (observed
    only up to it), a unit still running at its ``tr`` or beyond (it would
    have to fail after tr), or a ``tr`` below the row's ``tl``. A blank ``tr``
    is no limit. The censor column is read as 0 = failed, 1 = running, already
    the right way round. ``{"count", "rows" (1-based, first few), "text"}`` or None. Read
    after :func:`combine_exact_and_ranges`."""
    m = {k: v for k, v in (mapping or {}).items() if v}
    if not m.get("tr") or any(m[k] not in df.columns for k in ("x", "xl", "xr", "tl", "tr") if m.get(k)):
        return None

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    tr = numbers(m["tr"])
    if m.get("x"):
        value = numbers(m["x"])
    elif m.get("xr") or m.get("xl"):
        hi = numbers(m["xr"]) if m.get("xr") else np.full(len(df), np.nan)
        lo = numbers(m["xl"]) if m.get("xl") else np.full(len(df), np.nan)
        value = np.where(np.isnan(hi), lo, hi)
    else:
        value = np.full(len(df), np.nan)
    tl = numbers(m["tl"]) if m.get("tl") else np.full(len(df), np.nan)
    c = pd.to_numeric(df[m["c"]], errors="coerce").to_numpy(dtype=float) if m.get("c") else np.zeros(len(df))
    above = ~np.isnan(tr) & ~np.isnan(value) & ((value > tr) | ((c == 1) & (value >= tr)))
    below = ~np.isnan(tr) & ~np.isnan(tl) & (tr < tl)
    bad = above | below
    if not bad.any():
        return None
    parts = []
    if above.any():
        k = int(above.sum())
        parts.append(f"{k} row{'s have a value' if k != 1 else ' has a value'} above tr ('{m['tr']}'), "
                     f"or still running at it, {_row_list(above)}")
    if below.any():
        k = int(below.sum())
        parts.append(f"{k} row{'s have' if k != 1 else ' has'} tr below tl ('{m.get('tl')}'), {_row_list(below)}")
    text = ("; ".join(parts) + ". tr is the value a unit was observed up to: its value can't be above it, a "
            "unit still running must be below it, and tr can't be below tl. Correct those rows, or leave tr "
            "blank on them.")
    rows = [int(r) + 1 for r in np.flatnonzero(bad)]
    return {"count": len(rows), "rows": rows[:8], "text": text}


def build_fit_inputs(df: pd.DataFrame, mapping: dict, check_truncation: bool = True) -> dict:
    """Turn a column mapping into keyword arguments for ``<dist>.fit``.

    ``mapping`` maps any of ``x/c/n/xl/xr/tl/tr`` to a CSV column name. No
    validation is done here — SurPyval validates the combination of inputs and
    raises with a helpful message, which we surface. Columns are coerced to
    numbers (non-numeric cells become NaN, which SurPyval rejects), and blank
    truncation cells become the "untruncated" infinities. ``x`` mapped with
    an ``xl``/``xr`` range is read row by row (:func:`combine_exact_and_ranges`).
    """
    mapping = {k: v for k, v in mapping.items() if v}  # drop unset fields
    bad_numbers = df.attrs.get("bad_numbers") or {}
    for field in ("x", "xl", "xr", "n", "tl", "tr"):
        if mapping.get(field) in bad_numbers:
            raise FitError(bad_number_message(mapping[field], bad_numbers[mapping[field]]))
    df, mapping = combine_exact_and_ranges(df, mapping)
    if check_truncation:
        problem = truncation_problem(df, mapping)
        if problem:
            raise FitError(problem["text"])

    kwargs: dict = {}
    for field, name in mapping.items():
        if name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")
        col = pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)
        if field == "tl":
            col = np.where(np.isnan(col), -np.inf, col)
        elif field == "tr":
            col = np.where(np.isnan(col), np.inf, col)
        elif field == "n":
            _check_counts(name, col)
        kwargs[field] = col

    if ("xl" in kwargs or "xr" in kwargs) and "x" not in kwargs and "i" not in kwargs:
        if "xl" in kwargs and "xr" in kwargs:
            kwargs.update(read_interval_rows(kwargs["xl"], kwargs["xr"], kwargs.get("c"),
                                             mapping["xl"], mapping["xr"], mapping.get("c")))
    return kwargs


def _row_list(mask: np.ndarray, limit: int = 5) -> str:
    """'row 3' / 'rows 3, 7 and 9 and 4 more': data rows counted from 1 under the header."""
    rows = [str(int(r) + 1) for r in np.flatnonzero(mask)]
    shown, more = rows[:limit], len(rows) - limit
    text = shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]
    return f"row{'s' if len(rows) != 1 else ''} {text}" + (f" and {more} more" if more > 0 else "")


def read_interval_rows(xl, xr, c=None, xl_name: str = "xl", xr_name: str = "xr",
                       c_name: Optional[str] = None) -> dict:
    """Inspection data as SurPyval takes it: ``{"xl", "xr", "c"}``.

    Each row is a unit seen working at the earliest time (``xl``) and found
    failed by the latest (``xr``). Field data also holds the units that never
    failed, written the way a spreadsheet writes them:

    - a blank latest time: the unit passed its last inspection, so it is
      still running at the earliest time (right-censored);
    - a blank earliest time: found failed at its first look (left-censored
      at the latest time);
    - a status column that says "failed" beside two different times: the
      failure lies between them (interval-censored), and "still running"
      beside one time, or the same time twice, is right-censored there.

    Rows already coded the SurPyval way (2 with two times, 1 or 0 or -1 with
    the same time twice) pass through as they are, and with no blank cell and
    no status column ``c`` stays ``None`` (SurPyval reads equal times as an
    exact failure). A row that can't be read is refused in plain words.
    """
    xl = np.array(xl, dtype=float)
    xr = np.array(xr, dtype=float)
    no_l, no_r = np.isnan(xl), np.isnan(xr)
    if np.any(no_l & no_r):
        raise FitError(f"{_row_list(no_l & no_r).capitalize()} {'has' if (no_l & no_r).sum() == 1 else 'have'} "
                       f"no value in '{xl_name}' or '{xr_name}'. Fill one in, or delete "
                       f"{'that row' if (no_l & no_r).sum() == 1 else 'those rows'}.")
    backwards = ~no_l & ~no_r & (xl > xr)
    if np.any(backwards):
        raise FitError(f"In {_row_list(backwards)} the earliest value ('{xl_name}') is after the latest "
                       f"('{xr_name}'). Check the two columns are the right way round.")
    if c is None:
        if not (no_l.any() or no_r.any()):
            return {"xl": xl, "xr": xr}
        out = np.where(no_r, 1, np.where(no_l, -1, np.where(xl == xr, 0, 2)))
    else:
        out = np.array(c, dtype=float)
        label = f"'{c_name}'" if c_name else "the status column"
        if np.any(np.isnan(out)):
            bad = np.isnan(out)
            raise FitError(f"{_row_list(bad).capitalize()} {'has' if bad.sum() == 1 else 'have'} no value in "
                           f"{label}. Fill in whether each unit failed or was still running.")
        two = ~no_l & ~no_r & (xl < xr)
        running_window = two & (out == 1)
        if np.any(running_window):
            raise FitError(f"{_row_list(running_window).capitalize()} "
                           f"{'is' if running_window.sum() == 1 else 'are'} marked still running but "
                           f"{'has' if running_window.sum() == 1 else 'have'} two different values. A unit still "
                           f"running has one value (when it was last seen working): leave '{xr_name}' blank, "
                           "or repeat the same value.")
        one_time_interval = (no_l | no_r) & (out == 2)
        if np.any(one_time_interval):
            raise FitError(f"{_row_list(one_time_interval).capitalize()} "
                           f"{'is' if one_time_interval.sum() == 1 else 'are'} marked as an interval but "
                           f"{'has' if one_time_interval.sum() == 1 else 'have'} only one value. Fill in both "
                           f"'{xl_name}' and '{xr_name}'.")
        # Failed between two different times: the failure lies in the interval.
        out = np.where(two & (out == 0), 2, out)
        # Failed with only a latest time: found failed at the first look.
        out = np.where(no_l & (out == 0), -1, out)
    xl, xr = np.where(no_l, xr, xl), np.where(no_r, xl, xr)
    return {"xl": xl, "xr": xr, "c": out.astype(int)}


#: Fit option: refuse a row whose two times differ but whose flag is 0 (see :func:`fit`).
STRICT_INTERVALS_KEY = "strict_intervals"

# Fit option: rows that follow an item over time (an item column, start and
# stop or timeline rows) read as one life per item for a model without
# covariates — its last time, and its status on that last row.
ITEM_LIVES_KEY = "item_lives"


def item_lives(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """One row per item (``mapping["i"]``): x = the item's last time (the end
    of its last row, xr, or its last x), c = the status on that row. The rows
    and status must be read already (c as codes). Raises FitError without an
    item column or a time."""
    item = mapping.get("i")
    time = mapping.get("xr") or mapping.get("x")
    if not item or not time:
        raise FitError("A life per item needs the item column (i) and each row's time (x, or the end of its "
                       "row, xr).")
    status = mapping.get("c")
    keep = [item, time] + ([status] if status else [])
    rows = df[keep].copy()
    rows["__t"] = pd.to_numeric(rows[time], errors="coerce")
    rows = rows[rows[item].notna() & rows["__t"].notna()]
    if rows.empty:
        raise FitError(f"No row has both an item in “{item}” and a time in “{time}”.")
    last = rows.sort_values([item, "__t"], kind="mergesort").groupby(item, sort=False).tail(1)
    out = pd.DataFrame({time: last["__t"].to_numpy(dtype=float)})
    if status:
        out[status] = last[status].to_numpy()
    return out.reset_index(drop=True), {"x": time, **({"c": status} if status else {})}


def _check_interval_flags(df: pd.DataFrame, mapping: dict) -> None:
    names = [mapping.get(k) for k in ("xl", "xr", "c")]
    if mapping.get("i"):  # start and stop rows of an item, not an inspection window
        return
    if not all(names) or any(n not in df.columns for n in names):
        return
    xl, xr, c = (pd.to_numeric(df[n], errors="coerce").to_numpy(dtype=float) for n in names)
    if np.any((c == 0) & (xl < xr)):
        raise FitError("Censor flag indicates not interval censored but has interval window.")


def interval_frame(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """``df`` and ``mapping`` with inspection rows read by
    :func:`read_interval_rows`, for the fitters that take columns
    (``fit_from_df``). Unchanged when the mapping holds no interval pair."""
    df, mapping = combine_exact_and_ranges(df, mapping)
    if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("x") or mapping.get("i"):
        return df, mapping
    for name in (mapping["xl"], mapping["xr"], mapping.get("c")):
        if name and name not in df.columns:
            raise FitError(f"The data has no column named '{name}'.")

    def numbers(name):
        return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)

    read = read_interval_rows(numbers(mapping["xl"]), numbers(mapping["xr"]),
                              numbers(mapping["c"]) if mapping.get("c") else None,
                              mapping["xl"], mapping["xr"], mapping.get("c"))
    out = df.copy()
    out[mapping["xl"]], out[mapping["xr"]] = read["xl"], read["xr"]
    if "c" in read:
        c_col = mapping.get("c") or next(n for n in ("status", "_status", "__status__") if n not in df.columns)
        out[c_col] = read["c"]
        mapping = {**mapping, "c": c_col}
    return out, mapping


def data_reading(df: pd.DataFrame, mapping: dict) -> dict:
    """How a mapping reads the rows, weighted by the count column:
    ``{failed, running, left, interval, total}``. ``failed`` are exact failure
    times, ``interval`` failures between two times, ``left`` failures found
    at the first look (before the latest time, with no earlier time the unit
    was seen working), ``running`` units that hadn't failed. The censor
    column is already the right way round (``map_censor_column`` /
    ``invert_censor_column``). Raises :class:`FitError` as a fit would."""
    kwargs = build_fit_inputs(df, {k: v for k, v in (mapping or {}).items()
                                   if k in ("x", "c", "n", "xl", "xr") and v})
    combined, plain = combine_exact_and_ranges(df, mapping or {})
    window = truncation_problem(combined, plain)
    first = kwargs.get("x") if kwargs.get("x") is not None else kwargs.get("xl")
    if first is None:
        raise FitError("Pick the column that holds the time to failure or removal.")
    size = np.size(first)
    n = np.asarray(kwargs["n"], dtype=float) if kwargs.get("n") is not None else np.ones(size)
    xl, xr = kwargs.get("xl"), kwargs.get("xr")
    if kwargs.get("c") is not None:
        c = np.asarray(kwargs["c"], dtype=float)
    elif xl is not None and xr is not None:
        c = np.where(xl == xr, 0, 2).astype(float)
    else:
        c = np.zeros(size)
    keep = np.isfinite(first) & np.isfinite(c) & np.isfinite(n)
    # A window that opens at zero is a failure found at the first look.
    from_zero = (c == 2) & (np.asarray(xl) <= 0) if xl is not None else np.zeros(size, dtype=bool)

    def count(mask):
        return int(round(float(n[keep & mask].sum())))

    out = {"failed": count(c == 0), "running": count(c == 1), "left": count((c == -1) | from_zero),
           "interval": count((c == 2) & ~from_zero), "total": count(np.ones(size, dtype=bool))}
    both = x_and_range_rows(df, mapping)
    if both:
        out["x_and_range_rows"] = both
    if window:
        out["tr_problem"] = window
    return out


def reading_notes(df: pd.DataFrame, mapping: dict) -> list[str]:
    """Where a reading of the rows rests on a guess, in plain words, so the
    Data step can say so before the fit: today, inspection data with no status
    column whose two times are the same on some rows (an exact failure time,
    or a unit that was still running?)."""
    mapping = {k: v for k, v in (mapping or {}).items() if v}
    if not (mapping.get("xl") and mapping.get("xr")) or mapping.get("c"):
        return []
    if mapping.get("x"):
        # Exact values beside ranges: a range row with the same time twice
        # is the guess; the exact rows are exact anyway.
        x = pd.to_numeric(df[mapping["x"]], errors="coerce").to_numpy(dtype=float)
        df = df.loc[np.isnan(x)]
    xl = pd.to_numeric(df[mapping["xl"]], errors="coerce").to_numpy(dtype=float)
    xr = pd.to_numeric(df[mapping["xr"]], errors="coerce").to_numpy(dtype=float)
    same = int(np.sum(xl == xr))
    if not same or same == len(xl):
        return []
    return [
        f"{same} row{'s have' if same != 1 else ' has'} the same earliest and latest value, so "
        f"{'they are' if same != 1 else 'it is'} read as a failure at exactly that value. If "
        f"{'those units were' if same != 1 else 'that unit was'} still running, pick the status column that "
        f"says so, or leave '{mapping['xr']}' blank on {'those rows' if same != 1 else 'that row'}."
    ]


# Backwards-compatible helper used in tests / simple callers.
def extract_times(file_bytes: bytes, column: Optional[str] = None) -> np.ndarray:
    """Read a CSV and pull out a single column of failure times as ``x``."""
    df = read_dataframe(file_bytes)
    if column is None:
        for name in df.columns:
            coerced = pd.to_numeric(df[name], errors="coerce")
            if coerced.notna().any():
                column = name
                break
        if column is None:
            raise FitError("No numeric column found in the CSV.")
    kwargs = build_fit_inputs(df, {"x": column})
    return kwargs["x"]
