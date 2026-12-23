"""Data preparation: an event table plus a column mapping becomes SurPyval's inputs.

Holds the long-format inputs (system, time, observation window), how a status column's values
are read as failures or ends of record, the notes on rows left out, the one-stream form for a
table with no system column, and the end of record a user types.
"""

from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd

from backend.codes import typed_two_ways, unit_key
from backend.fitting import CENSOR_INVERT_KEY, CENSOR_MAP_KEY, FitError
from backend.fitting.files import _status_key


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
        c = censor_flags(df, mapping["c"], mapping)[keep].to_numpy(dtype=float)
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


def censor_flags(df: pd.DataFrame, col: str, mapping: dict | None = None) -> pd.Series:
    """The status column ``col`` as recurrent censor flags: 0 a failure, 1
    the system's end of record, NaN where blank. Numbers are used as they
    are, or the other way round where ``mapping`` says 1 is a failure
    (``c_invert``). A word the mapping gives a meaning (``c_map``: the
    dataset's reading) keeps it. Other words are read explicitly: failure words ("failed", "failure", "F")
    are 0; end-of-record words ("now", "end of record") and the still-running
    words a life-data status column takes ("censored", "running",
    "suspended", "S") are 1. Any other word is refused, named, rather than
    guessed (a word read as a number is NaN, which would count as a failure)."""
    from backend.services.datasets import status_code

    raw, meant = df[col], mapping or {}
    given = {_status_key(k): v for k, v in (meant.get(CENSOR_MAP_KEY) or {}).items()}
    if given:
        flags = raw.map(lambda v: given.get(_status_key(v), np.nan) if pd.notna(v) else np.nan).astype(float)
        flags = flags.fillna(pd.to_numeric(raw, errors="coerce"))
    else:
        flags = pd.to_numeric(raw, errors="coerce")
        if meant.get(CENSOR_INVERT_KEY):
            flags = flags.where(~flags.isin([0, 1]), 1 - flags)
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


#: The status column :func:`blank_modes_not_failures` adds (0 a failure, 1 the end of the record).
BLANK_MODE_STATUS = "status (from the failure mode)"


def _blank_cells(col: pd.Series) -> pd.Series:
    return col.isna() | col.astype(str).str.strip().isin(["", "nan", "None"])


def blank_modes_not_failures(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict, int]:
    """With a failure-mode column and no status column, a row with a blank mode isn't a failure:
    the dataset's reading says so ("a blank failure mode is still running"), and its Data card
    counts the failures that way (SUP-J15: 27 failures of 43 rows, where the fit counted all 43).
    ``(df, mapping, n)``: the failures, plus one end-of-record row (c = 1) for each system whose
    blank rows run past its last failure (or that has no failure), at its latest row or end of
    record; ``n`` the blank-mode rows not counted as failures. Unchanged with a status column,
    with no blank mode, or when every mode is blank (no mode was recorded at all)."""
    mode, xcol, icol = mapping.get("mode"), mapping.get("x"), mapping.get("i")
    if (not mode or mapping.get("c") or mapping.get("panel") or not xcol or not icol
            or any(col not in df.columns for col in (mode, xcol, icol))):
        return df, mapping, 0
    blank = _blank_cells(df[mode])
    if not blank.any() or blank.all():
        return df, mapping, 0
    x = pd.to_numeric(df[xcol], errors="coerce")
    tr_col = mapping.get("tr") or mapping.get("t")
    tr = pd.to_numeric(df[tr_col], errors="coerce") if tr_col and tr_col in df.columns else None
    fails = df[~blank].copy()
    fails[BLANK_MODE_STATUS] = 0
    ends = []
    ids = df[icol].astype(str)
    for system in ids[blank].unique():
        rows = ids == system
        end = x[rows].max()
        if tr is not None and tr[rows].notna().any():
            end = max(end, tr[rows].max()) if pd.notna(end) else tr[rows].max()
        last = x[rows & ~blank].max()
        if pd.isna(end) or (pd.notna(last) and end <= last):
            continue  # the record ends at a failure: no end row
        row = df[rows].iloc[[-1]].copy()
        row[xcol] = end
        row[BLANK_MODE_STATUS] = 1
        ends.append(row)
    out = pd.concat([fails, *ends]) if ends else fails
    return out, {**mapping, "c": BLANK_MODE_STATUS}, int(blank.sum())


def blank_modes_note(n: int, mode: str) -> dict:
    """What the fit says when it reads blank failure modes as rows that aren't failures."""
    many = n != 1
    return {"id": "blank_modes",
            "text": (f"{n} row{'s' if many else ''} with no {mode} {'aren' if many else 'isn'}'t counted as "
                     f"{'failures' if many else 'a failure'}: a blank failure mode is a system still running, as "
                     "the dataset reads it. Map a status column to say otherwise.")}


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
    twice = typed_two_ways(ids[good])
    if twice:
        named = "; ".join(" and ".join(f"“{i}”" for i in g) for g in twice[:_LISTED_ROWS])
        if len(twice) > _LISTED_ROWS:
            named += f" and {len(twice) - _LISTED_ROWS} more"
        out.append({"id": "systems_typed_two_ways", "systems": twice,
                    "text": (f"Counted as different systems: {named}. If they are one unit typed two ways, "
                             "read them as one: the number of systems sets the rate.")})
    one = mapping.get("same_ids")
    if isinstance(one, list) and one:  # what same_ids read as one
        named = "; ".join(" and ".join(f"“{i}”" for i in g) for g in one[:_LISTED_ROWS])
        if len(one) > _LISTED_ROWS:
            named += f" and {len(one) - _LISTED_ROWS} more"
        out.append({"id": "systems_read_as_one", "systems": one,
                    "text": f"Read as one system: {named}. The data keeps both spellings."})
    c = None
    if mapping.get("c") and mapping["c"] in df.columns:
        c = censor_flags(df, mapping["c"], mapping).fillna(0)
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
        ties = pd.DataFrame({"i": ids[dup], "x": x[dup]}).drop_duplicates()
        one = ties["i"].nunique() == 1 and ids[fails].nunique() == 1  # one system: its times, without its name each
        named = ("at " if one else "") + "; ".join(
            f"{r.x:,.6g}" if one else f"{r.i} at {r.x:,.6g}" for r in ties.head(_LISTED_ROWS).itertuples())
        if len(ties) > _LISTED_ROWS:
            named += f" and {len(ties) - _LISTED_ROWS} more"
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


RECORD_END_COLUMN = "__record_end__"  # the column a typed end of test becomes
#: The item column "every row is one stream" becomes, and the stream's name.
ONE_STREAM_COLUMN = "__one_stream__"
ONE_STREAM_NAME = "All rows"


def same_ids(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """Where the fit was told to (``same_ids``), the ids that are one system typed more than one way
    (:func:`backend.codes.typed_two_ways`: "412" and "SN 00412") read as the first of them met, and the mapping's
    ``same_ids`` as the groups read so. The dataset itself is never changed; this frame is the fit's own copy."""
    col = mapping.get("i")
    if not mapping.get("same_ids") or isinstance(mapping["same_ids"], list) or not col or col not in df.columns:
        return df, mapping
    ids = df[col].astype(str).str.strip()
    groups = typed_two_ways(ids[~_blank_ids(df[col])])
    if groups:
        names = {one: g[0] for g in groups for one in g}
        df = df.assign(**{col: df[col].where(~ids.isin(names), ids.map(names))})
    return df, {**mapping, "same_ids": groups}


def one_stream(df: pd.DataFrame, mapping: dict) -> tuple[pd.DataFrame, dict]:
    """The rows and mapping with the systems the fit was told to read: ids typed two ways as one
    (:func:`same_ids`), and a mapping with no item column that says every row is one stream of
    events (``one_stream``: one fleet's replacements against fleet hours, one
    system's failures) as a fit takes it: one system, named "All rows". The
    dataset itself is never changed; this frame is the fit's own copy."""
    if not mapping.get("one_stream") or mapping.get("i"):
        return same_ids(df, mapping)
    return df.assign(**{ONE_STREAM_COLUMN: ONE_STREAM_NAME}), {**mapping, "i": ONE_STREAM_COLUMN}


def parse_record_end(value) -> float | dict | None:
    """A typed end of test as a number (``None`` when blank), or each system's own (``{system: end}``, or that
    as JSON), or a :class:`FitError` saying what to enter."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, str) and value.strip().startswith("{"):
        try:
            value = json.loads(value)
        except ValueError:
            raise FitError("Each system's end of record must be JSON: {\"P-01\": 1200, \"P-02\": 950}.") from None
    if isinstance(value, dict):
        ends = {str(k).strip(): parse_record_end(v) for k, v in value.items()}
        return {k: v for k, v in ends.items() if k and v is not None} or None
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
    last failure is refused. ``record_end`` may instead be each system's own
    (``{system: end}``): one left out of it is refused, by name."""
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
        flags = censor_flags(df, mapping["c"], mapping)
        closed = i.isin(set(i[flags == 1]))
    open_rows = closed.eq(False) & own.isna() & x.notna()
    if isinstance(end, dict):
        return _with_own_ends(df, mapping, end, x, i, own, open_rows)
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


def _with_own_ends(df, mapping: dict, ends: dict, x, i, own, open_rows) -> tuple[pd.DataFrame, dict]:
    """:func:`with_record_end` with each system's own end typed in."""
    by_key = {unit_key(k): v for k, v in ends.items()} if mapping.get("same_ids") else {}
    typed = i.str.strip().map(lambda s: ends.get(s, by_key.get(unit_key(s)) if by_key else None)).astype(float)
    for sid in i[open_rows].unique():
        mine = open_rows & (i == sid)
        end, last = typed[mine].iloc[0], float(x[mine].max())
        if not np.isfinite(end):
            raise FitError(f"{sid} has no end of record: give every system the time its record ran to, or one end "
                           "for them all.")
        if last > end:
            raise FitError(f"{sid}'s record is said to end at {end:g}, but it has a failure later, at {last:g}. "
                           "Enter the time its record ran to, at or after its last failure.")
    out = df.assign(**{RECORD_END_COLUMN: own.where(own.notna(), typed)})
    return out, {**{k: v for k, v in mapping.items() if k != "t"}, "tr": RECORD_END_COLUMN}


#: Systems with no failures, added by number (:func:`with_event_free`): their ids, and the status column for them.
EVENT_FREE_PREFIX = "(no failures) "
EVENT_FREE_STATUS = "status (with the systems that had no failures)"
MAX_EVENT_FREE = 2_000


def event_free_count(value) -> int:
    """How many systems had no failures and so aren't in the data (0 when blank), or a :class:`FitError`."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return 0
    try:
        n = float(value)
    except (TypeError, ValueError):
        n = -1.0
    if n != int(n) or not 0 <= n <= MAX_EVENT_FREE:
        raise FitError("The number of systems with no failures must be a whole number from 0 to "
                       f"{MAX_EVENT_FREE:,}.")
    return int(n)


def with_event_free(df: pd.DataFrame, mapping: dict, windows=None) -> tuple[pd.DataFrame, dict, int]:
    """``(df, mapping, n)`` with the ``event_free`` systems the mapping says were watched and never failed, so
    have no row in the data: each an end-of-record row (c = 1) where the record ended. A failure log lists only
    the systems that failed; without the rest, each one's expected failures and the rate a system come out too high.
    They need one end of record for every system, as they have no time of their own."""
    n = event_free_count(mapping.get("event_free"))
    xcol, icol = mapping.get("x"), mapping.get("i")
    if not n or not xcol or not icol or xcol not in df.columns or icol not in df.columns:
        return df, mapping, 0
    if windows or mapping.get("ws") or mapping.get("we") or mapping.get("tl"):
        raise FitError("Systems with no failures can only be added by number where every system was watched from the "
                       "start with no gaps: give each its own end-of-record row in the data instead.")
    if mapping.get("z"):
        raise FitError("A covariate model needs each system's own covariates: give the systems with no failures "
                       "their own end-of-record rows in the data instead of a number of them.")
    ends = {round(float(v), 9) for v in _own_ends(df, mapping).values()}
    if len(ends) != 1:
        raise FitError("Say when the record ended to add systems with no failures: they ran to it. The systems in "
                       "the data end at different times." if ends else "Say when the record ended to add systems "
                       "with no failures: they ran to it.")
    end = ends.pop()
    flags = censor_flags(df, mapping["c"], mapping).fillna(0) if mapping.get("c") in df.columns else 0
    out = df.assign(**{EVENT_FREE_STATUS: flags})
    rows = {icol: [f"{EVENT_FREE_PREFIX}{k + 1}" for k in range(n)], xcol: end, EVENT_FREE_STATUS: 1}
    tr = mapping.get("tr") or mapping.get("t")
    if tr:
        rows[tr] = end
    out = pd.concat([out.astype({icol: object}), pd.DataFrame(rows)], ignore_index=True)
    m = {k: v for k, v in mapping.items() if k not in (CENSOR_MAP_KEY, CENSOR_INVERT_KEY)}
    return out, {**m, "c": EVENT_FREE_STATUS}, n


def _own_ends(df: pd.DataFrame, mapping: dict) -> dict:
    """Where each system's record ends, where the data or a typed end says: ``{system: end}``, empty when any
    system's doesn't."""
    ins = build_inputs(df, mapping)
    x, i = ins["x"], ins["i"]
    end = ins.get("tr") if ins.get("tr") is not None else np.where(ins.get("c", np.zeros(x.size)) == 1, x, np.nan)
    per = pd.Series(end).groupby(pd.Series(i).to_numpy()).max()
    return {} if per.isna().any() else per.to_dict()
