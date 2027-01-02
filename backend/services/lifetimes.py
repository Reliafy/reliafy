"""A dataset's lifetimes: one line per unit (or per system), read the way a
fit reads it, for the dataset page's Lifetimes view.

The rows are read with the dataset's reading (or a draft of one, while the
user changes it): the status column with its meanings (``c_map`` /
``c_invert``), ranges, truncation, counts and the item column, as a fit
from the dataset does. They become SurPyval's own ``SurpyvalData``, and the
lines are read off that object the way ``SurpyvalData.plot_lifetimes``
draws them, so the view shows exactly what a fit will see:

- a line from where the unit came under observation (its left truncation,
  "entered late", or 0) to its last time;
- ``failed`` at an exact failure time, ``running`` where it was last seen
  working (right censored), ``before`` where it was found already failed
  (left censored: the failure lies before), ``window`` the inspection
  interval a failure lies in, and ``bound`` a finite right truncation (for
  repairable data, where the record ends);
- a row standing for ``n`` units is one line with its count;
- where the data has item ids, the rows of one item share a line, each
  event marked (a repairable system's failures, an item's periods).

The view only displays the one dataset: datasets are atomic.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from backend.optional import noted
from backend.codes import typed_two_ways, unit_key
from backend.fitting import FitError

#: The most lines sent to the browser; past it an even sample of the lines
#: (in time order) is sent and the payload says so. The counts are always of
#: every unit.
MAX_LINES = 5000
#: A covariate with at most this many values can sort and colour the lines.
MAX_GROUP_LEVELS = 12
ROW_COLUMN = "__lifetimes_row__"
STATUS_COLUMN = "__lifetimes_status__"
# Pairs typed two ways named one by one, and rows named in each.
_LISTED = 5

_KIND = {0: "failed", 1: "running", -1: "before", 2: "window"}


class LifetimesError(ValueError):
    """Why the rows can't be drawn, in words for the user (what a fit would say).
    ``fit``: whether a fit would refuse the rows too (False where only the
    drawing, an item's rows joined into one line, can't take them)."""

    def __init__(self, message: str = "", *, fit: bool = True):
        super().__init__(message)
        self.fit = fit


def repeated_rows(df: pd.DataFrame) -> list[int]:
    """The rows (data rows from 1) that repeat an earlier row exactly, every
    column the same (NEW-J14: two seals entered twice were counted, 6% off
    the mean, with nothing said)."""
    if df.empty:
        return []
    keyed = df.astype(str).apply(lambda col: col.str.strip())
    return [int(k) + 1 for k in np.flatnonzero(keyed.duplicated(keep="first").to_numpy())]


def typed_two_ways_rows(df: pd.DataFrame, i: str | None = None, *, lives: bool = True) -> list[str]:
    """Rows that look like one unit typed two ways, said and left alone: rows the same as another but for how
    something is typed ("MS-109" and "ms-109": both counted, with nothing said, where an exact repeat is
    named), and ids in the unit column ``i`` that differ that way alone. ``lives``: each row is one life."""
    raw = df.astype(str).apply(lambda col: col.str.strip())
    text = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    if df.empty or not text:
        return []
    keyed = raw.assign(**{c: raw[c].map({v: " ".join(unit_key(v)) or v for v in raw[c].unique()}) for c in text})
    said, seen = [], set()
    alike = keyed[keyed.duplicated(keep=False).to_numpy()]
    if lives and not alike.empty:
        for _, at in alike.groupby(list(alike.columns), sort=False, dropna=False).indices.items():
            rows = alike.index[at]
            group = raw.loc[rows]
            typed = next((list(dict.fromkeys(group[c])) for c in text if group[c].nunique() > 1
                          and (c == i or any(ch.isdigit() for v in group[c] for ch in v))), None)
            if typed:  # an id: "North" and "north" in a site column are two units, as two alike rows are
                seen.add(frozenset(typed))
                numbers = [int(r) + 1 for r in rows]
                said.append(f"Counted as {len(numbers)} lives: {_rows_words(numbers)}, the same but for "
                            f"{' and '.join(f'“{v}”' for v in typed)}. If they are one unit typed two ways, take "
                            f"{'one' if len(numbers) == 2 else 'all but one'} out of the data.")
    for ids in typed_two_ways(raw[i][df[i].notna()]) if i in raw.columns else []:
        if frozenset(ids) not in seen:
            numbers = [int(k) + 1 for k in np.flatnonzero(raw[i].isin(ids).to_numpy())]
            said.append(f"Counted as different units: {' and '.join(f'“{v}”' for v in ids)} ({_rows_words(numbers[:_LISTED])}"
                        f"{'…' if len(numbers) > _LISTED else ''}). If they are one unit typed two ways, make them the same in the data.")
    more = len(said) - _LISTED
    return said[:_LISTED] + ([f"And {more} more like {'that' if more == 1 else 'those'}."] if more > 0 else [])


def _rows_words(rows: list[int]) -> str:
    rows = [str(r) for r in rows]
    return f"row {rows[0]}" if len(rows) == 1 else f"rows {', '.join(rows[:-1])} and {rows[-1]}"


def _finite(v) -> float | None:
    v = float(v)
    return v if np.isfinite(v) else None


def lines_of(data, rows: list | None = None) -> dict:
    """The lines of a ``SurpyvalData``, as ``SurpyvalData.plot_lifetimes``
    draws them: ``{"lines": [...], "floor", "ceiling"}``. Each line is
    ``{"id", "start", "end", "entered", "n", "marks", "rows"}``: ``entered``
    the late entry (left truncation) where there is one; ``marks`` one per
    row, ``{"kind", "at"}`` (``"from"`` too for a window) plus a ``bound``
    mark for a finite right truncation; ``rows`` the data rows (1-based)
    where they are known (``rows``: the row of each of the data's rows)."""
    x = np.asarray(data.x, dtype=float)
    c = np.asarray(data.c).astype(int)
    n = np.asarray(data.n).astype(int)
    t = np.asarray(data.t, dtype=float)
    k = len(c)
    lo, hi = (x[:, 0], x[:, 1]) if x.ndim == 2 else (x, x)
    finite = np.concatenate([lo[np.isfinite(lo)], hi[np.isfinite(hi)]])
    floor = min(0.0, float(finite.min())) if len(finite) else 0.0
    ceiling = float(finite.max()) if len(finite) else 1.0
    hi = np.where(np.isfinite(hi), hi, ceiling)
    lo = np.where(np.isfinite(lo), lo, floor)
    start = np.where(np.isfinite(t[:, 0]), t[:, 0], floor)
    tr = t[:, 1]
    ids = data.ids
    if ids is None:
        groups = [[r] for r in range(k)]
    else:
        order: dict = {}
        for r, key in enumerate(ids):
            order.setdefault(key, []).append(r)
        groups = list(order.values())
    out = []
    for rows_of in groups:
        first = rows_of[0]
        s = float(start[rows_of].min())
        marks = []
        for r in rows_of:
            kind = _KIND[int(c[r])]
            mark: dict[str, Any] = {"kind": kind, "at": float(hi[r])}
            if kind == "window":
                mark["from"] = float(lo[r])
            if n[r] > 1:
                mark["n"] = int(n[r])
            marks.append(mark)
            if np.isfinite(tr[r]) and not any(m["kind"] == "bound" and m["at"] == float(tr[r]) for m in marks):
                marks.append({"kind": "bound", "at": float(tr[r])})
        line = {
            "id": str(ids[first]) if ids is not None else None,
            "start": s,
            "end": float(max(hi[rows_of].max(), s)),
            # Late entry: the first row came under observation after the window opened.
            "entered": _finite(t[first, 0]) if np.isfinite(t[first, 0]) and t[first, 0] > floor else None,
            "n": int(n[rows_of].max()) if ids is None else 1,
            "marks": marks,
        }
        if rows is not None:
            line["rows"] = [int(rows[r]) for r in rows_of]
        out.append(line)
    return {"lines": out, "floor": floor, "ceiling": ceiling}


def _status(df: pd.DataFrame, reading: dict) -> pd.DataFrame:
    from backend import fitting

    c = reading.get("c")
    if not c:
        return df
    if reading.get("c_map"):
        return fitting.map_censor_column(df, c, reading["c_map"])
    if reading.get("c_invert"):
        return fitting.invert_censor_column(df, c)
    if c in df.columns and not pd.api.types.is_numeric_dtype(df[c]):
        # Words with no meanings saved ("Failed", "Running"): what each says, as the dataset's count reads them.
        from backend.services.datasets import status_code

        codes = df[c].map(lambda v: None if pd.isna(v) else status_code(str(v).strip(), c))
        return df.assign(**{c: pd.to_numeric(codes, errors="coerce")})
    return df


def _units(df: pd.DataFrame, reading: dict) -> tuple[pd.DataFrame, str | None]:
    """Every time in the reading's unit, where a column gives each row's unit."""
    from backend import unit_column

    col = reading.get("u")
    if not col:
        return df, None
    mapping = {k: reading[k] for k in ("x", "xl", "xr", "tl", "tr") if reading.get(k)}
    try:
        df, done = unit_column.convert(df, mapping, col, reading.get("unit"))
    except ValueError as exc:
        raise LifetimesError(str(exc)) from exc
    return df, done.get("note")


def _numbers(df: pd.DataFrame, col: str | None) -> np.ndarray | None:
    if not col:
        return None
    return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)


def _surpyval(**kwargs):
    from surpyval import SurpyvalData

    try:
        return SurpyvalData(**{k: v for k, v in kwargs.items() if v is not None})
    except (ValueError, TypeError) as exc:
        raise LifetimesError(str(exc)) from exc


def life_data(df: pd.DataFrame, reading: dict):
    """``(SurpyvalData, rows, left_out)`` for life data with no item
    column: each row as a fit reads it (``fitting.build_fit_inputs``), in
    the data's order (no grouping). ``rows``: each kept row's number, from 1;
    ``left_out``: rows with no time, which a fit refuses."""
    from backend import fitting

    mapping = {k: reading.get(k) for k in ("x", "xl", "xr", "c", "n", "tl", "tr") if reading.get(k)}
    df = df.assign(**{ROW_COLUMN: np.arange(1, len(df) + 1)})
    try:
        kw = fitting.build_fit_inputs(df, mapping)
    except FitError as exc:
        raise LifetimesError(str(exc)) from exc
    # combine_exact_and_ranges may drop rows (x and a range both filled): its frame keeps the row numbers.
    kept_df, _ = fitting.combine_exact_and_ranges(df, mapping)
    rows = kept_df[ROW_COLUMN].to_numpy()
    first = kw.get("x") if kw.get("x") is not None else kw.get("xl")
    size = len(first)
    keep = np.isfinite(first)
    if kw.get("xr") is not None:
        keep &= np.isfinite(kw["xr"]) | np.isfinite(first)
    for key in ("c", "n"):
        if kw.get(key) is not None:
            keep &= np.isfinite(kw[key])
    left_out = int(size - keep.sum())
    if not keep.any():
        raise LifetimesError("No row has a number in the time column, so there is nothing to draw.")
    kw = {k: (v[keep] if isinstance(v, np.ndarray) and len(v) == size else v) for k, v in kw.items()}
    if kw.get("c") is not None:
        kw["c"] = kw["c"].astype(int)
    if kw.get("n") is not None:
        kw["n"] = kw["n"].astype(int)
    data = _surpyval(x=kw.get("x"), xl=kw.get("xl"), xr=kw.get("xr"), c=kw.get("c"), n=kw.get("n"),
                     tl=kw.get("tl"), tr=kw.get("tr"), group_and_sort=False)
    return data, rows[keep], left_out


def _stretches(df: pd.DataFrame, reading: dict) -> bool:
    """Whether an item's rows are stretches of its one life (start and stop
    rows: a tl and tr pair, or each row starting where the item's previous
    row stopped), the only non-repairable layout whose rows share a line. Any
    other item column names the unit of each row, one life per row, as the
    fit reads it."""
    i = reading.get("i")
    if reading.get("tl") and reading.get("tr"):
        return True
    tl, x, xl, xr = (reading.get(k) or "" for k in ("tl", "x", "xl", "xr"))
    start, stop = (tl, x) if tl and x else ((xl, xr) if xl and xr and not x else ("", ""))
    if not (i and start) or not {i, start, stop} <= set(df.columns):
        return False
    rows = df[[i, start, stop]].dropna(subset=[i])
    lo = pd.to_numeric(rows[start], errors="coerce")
    previous = pd.to_numeric(rows[stop], errors="coerce").groupby(rows[i]).shift(1)
    follows = previous.notna() & lo.notna()
    return bool(follows.any()) and float((lo[follows] == previous[follows]).mean()) >= 0.8


def item_data(df: pd.DataFrame, reading: dict):
    """``(SurpyvalData, None, left_out)`` for rows that follow an item over
    time (an item column, not repairable): start and stop rows each a stretch
    of the item's line (from xl, or the item's previous row, to xr or x),
    ending in its status on that row (blank: carries on)."""
    i, c = reading["i"], reading.get("c")
    end_col = reading.get("xr") or reading.get("x")
    start_col = reading.get("xl") or reading.get("tl")
    if not end_col:
        raise LifetimesError("Say which column holds each row's time (x), or the end of its stretch (xr).")
    frame = pd.DataFrame({"i": df[i], "end": _numbers(df, end_col)})
    frame["start"] = _numbers(df, start_col) if start_col else np.nan
    # No status column: every row is a failure, as the fits read such a table (a blank in a status column
    # carries on to the next row instead). It was read as still running, so the dataset page said
    # "150 units: 150 still running" for data the fit took as 150 failures.
    frame["c"] = _numbers(df, c) if c else 0.0
    frame["n"] = _numbers(df, reading.get("n")) if reading.get("n") else 1.0
    keep = frame["i"].notna() & np.isfinite(frame["end"])
    left_out = int((~keep).sum())
    frame = frame[keep].sort_values(["i", "end"], kind="mergesort")
    if frame.empty:
        raise LifetimesError(f"No row has both an item in “{i}” and a time in “{end_col}”.")
    prev = frame.groupby("i", sort=False)["end"].shift(1)
    frame["start"] = frame["start"].where(frame["start"].notna(), prev)
    # Two rows of one item at the same time leave a stretch of no length between them, which a line
    # can't draw. Said in plain words, naming them (a fit reads each row on its own, so it doesn't
    # refuse them).
    flat = frame["start"].notna() & (frame["start"] >= frame["end"])
    if flat.any():
        first = frame.index[flat][0]
        item, at = frame.at[first, "i"], frame.at[first, "end"]
        same = frame.index[(frame["i"] == item) & (frame["end"] == at)]
        raise LifetimesError(
            f"“{item}” has {len(same)} rows at {at:g} ({_rows_words([int(k) + 1 for k in same])}), so its "
            f"lifetimes can't be drawn one after another: each of an item's rows has to be at a later time "
            f"than its last. If a row was entered twice, leave one out.", fit=False)
    # A blank status carries on to the next row (on an item's last row: still running).
    frame["c"] = frame["c"].fillna(1).astype(int)
    tl = frame["start"].to_numpy(dtype=float)
    data = _surpyval(x=frame["end"].to_numpy(dtype=float), c=frame["c"].to_numpy(),
                     n=np.nan_to_num(frame["n"].to_numpy(dtype=float), nan=1.0).astype(int),
                     tl=np.where(np.isfinite(tl), tl, 0.0) if np.isfinite(tl).any() else None,
                     i=frame["i"].astype(str).to_numpy())
    return data, None, left_out


def repairable_data(df: pd.DataFrame, reading: dict):
    """``(SurpyvalData, None, left_out)`` for repairable data: each system's
    events on its line, as the repairable fit reads them
    (``recurrent.build_inputs``, after one stream and the end of record),
    with where its record ends as a right bound."""
    from backend import recurrent

    mapping = {k: reading.get(k) for k in ("x", "c", "n", "tl", "tr", "i") if reading.get(k)}
    mapping.update({k: reading[k] for k in ("c_map", "c_invert") if reading.get(k) and mapping.get("c")})
    mapping["one_stream"] = bool(reading.get("one_stream"))
    df, mapping = recurrent.one_stream(df, mapping)
    try:
        df, mapping = recurrent.with_record_end(df, mapping, reading.get("record_end"))
        inputs = recurrent.build_inputs(df, {k: v for k, v in mapping.items() if k != "one_stream"})
    except FitError as exc:
        raise LifetimesError(str(exc)) from exc
    left_out = int(len(df) - len(inputs["x"]))
    order = np.lexsort((inputs["x"], inputs["i"]))
    pick = {k: (np.asarray(v)[order] if np.size(v) == len(order) else v) for k, v in inputs.items()}
    return _surpyval(x=pick["x"], c=pick.get("c"), n=pick.get("n"), tl=pick.get("tl"), tr=pick.get("tr"),
                     i=pick["i"]), None, left_out


def _summary(lines: list, mode: str) -> dict:
    """Counts of what the lines say: units (a row's count included), and how
    each one ended."""
    out = {"units": 0, "failed": 0, "running": 0, "before": 0, "window": 0, "late": 0, "events": 0}
    for line in lines:
        marks = [m for m in line["marks"] if m["kind"] != "bound"]
        if mode == "repairable":
            out["units"] += 1
            out["events"] += sum(m.get("n", 1) for m in marks if m["kind"] == "failed")
            continue
        if mode == "items":
            weight, ends = 1, [m for m in marks if m["kind"] != "step"][-1:]
        else:
            weight, ends = line["n"], marks
        out["units"] += weight
        for m in ends:
            out[m["kind"]] += weight
        if line["entered"] is not None:
            out["late"] += weight
    return out


def _groups(df: pd.DataFrame, reading: dict, lines: list, mode: str) -> dict:
    """``{column: [value per line]}`` for the covariates with few values, to
    sort or colour the lines by."""
    cols = [c for c in reading.get("z") or [] if c in df.columns
            and 1 < df[c].nunique(dropna=True) <= MAX_GROUP_LEVELS]
    if not cols:
        return {}
    if mode == "rows":
        index = [line["rows"][0] - 1 for line in lines]
        return {c: [None if pd.isna(v) else str(v) for v in df[c].to_numpy()[index]] for c in cols}
    item = reading.get("i")
    if not item:
        return {}
    first = df.drop_duplicates(item).set_index(df.drop_duplicates(item)[item].astype(str))
    return {c: [None if line["id"] not in first.index or pd.isna(first.at[line["id"], c])
                else str(first.at[line["id"], c]) for line in lines] for c in cols}


def _thin(lines: list, groups: dict, limit: int) -> tuple[list, dict]:
    """An even sample of ``limit`` lines across their time order."""
    order = sorted(range(len(lines)), key=lambda j: (lines[j]["end"], j))
    pick = sorted(order[int(round(s))] for s in np.linspace(0, len(order) - 1, limit))
    return [lines[j] for j in pick], {c: [v[j] for j in pick] for c, v in groups.items()}


def for_frame(df: pd.DataFrame, reading: dict, *, repairable: bool = False, limit: int = MAX_LINES) -> dict:
    """The Lifetimes payload for a table read with ``reading``:
    ``{mode, lines, summary, floor, ceiling, unit, total, sampled, groups,
    left_out, notes, repeated_rows, typed_two_ways}``. ``mode``: "rows" (one line per row, a row with a
    count for several units), "items" (an item's rows on its line) or
    "repairable" (a system's events on its line). Raises LifetimesError."""
    reading = dict(reading or {})
    if not (reading.get("x") or reading.get("xl")):
        raise LifetimesError("Say which column holds x (the time each unit failed or was last seen), then the "
                             "lifetimes show here.")
    df = df.dropna(how="all").reset_index(drop=True)
    typed = df  # as it was typed, before a status or a time is worked out from it
    notes = []
    df, note = _units(df, reading)
    if note:
        notes.append(note)
    try:
        df = _status(df, reading)
    except FitError as exc:
        raise LifetimesError(str(exc)) from exc
    e = reading.get("e")
    if e and e in df.columns and not reading.get("c") and not reading.get("xl") and not reading.get("m"):
        # A failure-mode column with no status column: a blank mode is a unit
        # still running (as the reading's summary says, and the fits read it).
        from backend.services.compare_groups import _label

        df = df.assign(**{STATUS_COLUMN: [1 if _label(v) is None else 0 for v in df[e].tolist()]})
        reading = {**reading, "c": STATUS_COLUMN, "c_map": None, "c_invert": False, "all_failed": False}
    stream = bool(reading.get("one_stream")) and not reading.get("i")
    # Exact repeats, flagged where rows carry an item's id (without one, two units failing at the same
    # time are two identical rows, and nothing's wrong).
    repeats = repeated_rows(df) if reading.get("i") else []
    if repairable or stream:
        mode = "repairable"
        data, rows, left_out = repairable_data(df, reading)
    elif reading.get("i") and _stretches(df, reading):
        mode = "items"
        # Each drawn once (a repeat would be a stretch of no length); every row still counts in a fit.
        data, rows, left_out = item_data(df.drop(index=[r - 1 for r in repeats]), reading)
    else:
        # An item column on non-repairable data names the units; each row is
        # still one life, as the fit reads it. Read as one item followed over
        # time, 14 lives on 2 pumps showed as "2 units: 2 failed" (SYS-HND-01).
        mode = "rows"
        data, rows, left_out = life_data(df, reading)
    drawn = lines_of(data, rows)
    lines = drawn["lines"]
    if mode == "rows" and reading.get("i") in df.columns:
        names = df[reading["i"]].to_numpy()
        for line in lines:
            first = (line.get("rows") or [None])[0]
            if first is not None and not pd.isna(names[first - 1]):
                line["id"] = str(names[first - 1])
    for line in lines:
        bounds = [m["at"] for m in line["marks"] if m["kind"] == "bound"]
        if mode == "repairable" and bounds:
            # A system is watched up to where its record ends, past its last event.
            line["end"] = max(line["end"], max(bounds))
        if mode == "items":
            # An item's earlier stretches end where the next begins (its values change), not "still running".
            ends = [m for m in line["marks"] if m["kind"] != "bound"]
            for m in ends[:-1]:
                if m["kind"] == "running":
                    m["kind"] = "step"
    summary = _summary(lines, mode)
    groups = _groups(df, reading, lines, mode)
    total = len(lines)
    sampled = total > limit
    if sampled:
        lines, groups = _thin(lines, groups, limit)
    return {
        "mode": mode, "lines": lines, "summary": summary, "floor": drawn["floor"], "ceiling": drawn["ceiling"],
        "unit": reading.get("unit") or "", "total": total, "sampled": sampled, "groups": groups,
        "left_out": left_out, "notes": notes, "repeated_rows": repeats, 
        "typed_two_ways": typed_two_ways_rows(typed, reading.get("i"), lives=mode == "rows"),
    }


def for_dataset(dataset, reading: dict) -> dict:
    """``for_frame`` for a saved dataset's life table, repairable when the
    reading tags it Repairable (as the dataset's page and the fits do)."""
    from backend.services import datasets as datasets_service

    df = datasets_service.load_dataframe(dataset)
    try:
        tags = datasets_service.detect_tags(df, reading).get("tags") or []
    except Exception:  # noqa: BLE001 - tags only choose the layout
        noted("services.lifetimes.for_dataset")
        tags = []
    return for_frame(df, reading, repairable="Repairable" in tags)
