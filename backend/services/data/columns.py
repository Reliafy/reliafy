"""What the columns of a table are, worked out from their names and values: the
unit, time, status and count columns, what a status value means, repeated
units, interval pairs, the failed and running counts, which columns of one
table are life data and which are readings, and the tags and summary guessed
from the columns alone (``_detect_guessed``)."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

from backend.optional import noted
from backend.fitting import FitError


# ---- One table of life data and readings, split into the two parts ------------------

def split_plan(df: pd.DataFrame) -> dict | None:
    """How one long table of life data and readings would split into the
    two parts, or None when the table isn't one.

    Such a table has one row per reading, with each unit's outcome (its
    censoring flag) written once, on one of its rows (its last, usually).
    The plan: ``unit`` and ``age`` (both tables), ``censor`` (the life data),
    ``life_columns`` (constant within a unit: covariates) and
    ``measurement_columns`` (varying within a unit: the readings), plus the
    counts the notice shows."""
    unit = _unit_column(df)
    censor = _censor_column(df)
    if not unit or not censor:
        return None
    flagged = df[censor].notna()
    if flagged.sum() >= len(df) or flagged.groupby(df[unit]).sum().max() > 1:
        return None  # one flag per unit on some rows, readings on the rest
    numeric = [str(c) for c in df.columns if str(c) not in (unit, censor) and pd.api.types.is_numeric_dtype(df[c])]
    ages = [c for c in numeric if _TIME_NAME_RE.search(c)] or numeric[:1]
    if not ages:
        return None
    age = ages[0]
    life_columns, measurement_columns = [], []
    for c in map(str, df.columns):
        if c in (unit, censor, age):
            continue
        varies = bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any())
        (measurement_columns if varies else life_columns).append(c)
    if not measurement_columns:
        return None
    n_units = int(df[unit].nunique(dropna=True))
    return {
        "unit": unit, "age": age, "censor": censor,
        "life_columns": life_columns, "measurement_columns": measurement_columns,
        "n_units": n_units, "n_readings": int(len(df)),
        # Units with no flagged row have no outcome: they'd be left out of the life data.
        "n_without_outcome": n_units - int(df.loc[flagged, unit].nunique(dropna=True)),
    }


def split_frames(df: pd.DataFrame, plan: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """``(life, readings)`` as the plan says: the life data is each unit's
    flagged row (its age there is its age at failure or now), the readings
    are every row. The column names are kept, so a model fitted to the one
    table (its columns mapped) refits the same from the two."""
    for key in ("unit", "age", "censor"):
        if plan.get(key) not in df.columns:
            raise FitError(f"The {key} column {plan.get(key)!r} isn't in the table.")
    for c in [*(plan.get("life_columns") or []), *(plan.get("measurement_columns") or [])]:
        if c not in df.columns:
            raise FitError(f"Column {c!r} isn't in the table.")
    unit, age, censor = plan["unit"], plan["age"], plan["censor"]
    life = df.loc[df[censor].notna(), [unit, age, censor, *(plan.get("life_columns") or [])]]
    readings = df[[unit, age, *(plan.get("measurement_columns") or [])]]
    if life.empty:
        raise FitError("No row has the censoring flag filled in, so there is no life data to split off.")
    return life.reset_index(drop=True), readings.reset_index(drop=True)


# Column names that identify a unit (a system, an item, a serial number).
_UNIT_NAME_RE = re.compile(
    r"(^|[_\s])(id|unit|item|serial|sn|asset|system|equipment|machine|compressor|pump|"
    r"vehicle|truck|engine|component|tag|pad|part)s?($|[_\s\d])",
    re.IGNORECASE,
)


def repeated_units(df: pd.DataFrame) -> dict | None:
    """Rows that are histories of units rather than one row per unit, or None.

    ``{"column": <unit column>, "kind": "recurrent" | "degradation" |
    "time_varying"}`` when a unit-like text column (an id-ish name, or values
    that carry digits, e.g. "CMP-1") repeats, and some numeric column rises
    within every unit in file order — the events of a repairable system
    ("recurrent"), or measurements on a shared time grid ("degradation").
    Start and stop rows (each a stretch of a unit's life at one set of
    covariate values, the next starting where the last stopped) are
    "time_varying", with ``start`` and ``stop`` naming the columns: a
    non-repairable fit with covariates that change over time reads them, not
    a degradation fit, though their start times rise like readings do.
    Comparing groups or fitting a life distribution to such rows would treat
    each event as a separate unit.
    """
    n = len(df)
    if n < 4 or life_table(df):
        return None
    numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    for g in df.columns:
        if g in numeric:
            continue
        col = df[g].dropna().astype(str)
        if col.empty:
            continue
        sizes = col.groupby(col).size()
        if len(sizes) == len(col) or (sizes >= 2).mean() < 0.5:
            continue
        digits = sizes.index.to_series().str.contains(r"\d").mean()
        if not (_UNIT_NAME_RE.search(str(g)) or digits >= 0.8):
            continue
        periods = _start_stop_columns(df.loc[col.index], col, numeric)
        if periods and _overlapping(df.loc[col.index], col, *periods):
            continue  # units watched at the same time: the column is their group (a make, a site), not one unit's id
        if periods:
            return {"column": str(g), "kind": "time_varying", "start": periods[0], "stop": periods[1]}
        for t in numeric:
            sub = df.loc[col.index, [t]].assign(_g=col)
            steps = sub.groupby("_g")[t].diff().dropna()
            # Ties (two events at one value) don't break a rising history.
            if steps.empty or not (steps >= 0).all() or float((steps > 0).mean()) < 0.8:
                continue
            # A time grid shared by the units reads as measurements over time.
            seen_in = sub.groupby(t)["_g"].nunique()
            shared = sub[t].map(seen_in).gt(1).mean()
            return {"column": str(g), "kind": "degradation" if shared >= 0.5 else "recurrent"}
    return None


# The two ends of an interval-censored time ("age_from"/"age_to", "left"/
# "right", "xl"/"xr", "lower"/"upper", "shortest"/"longest").
_LOW_END_RE = re.compile(r"(^xl$|from|^left$|lower|shortest|^min)", re.IGNORECASE)
_HIGH_END_RE = re.compile(r"(^xr$|(^|[_\s])to$|^right$|upper|longest|^max)", re.IGNORECASE)


def life_table(df: pd.DataFrame) -> bool:
    """True when the rows are life records of groups of units, not unit
    histories: a status column together with a count of units per row, or
    with an interval (a low and a high end). A warranty table reshaped to
    one row per ship month and return month has a repeating month column
    and a rising "from" column on a grid every month shares, which looks
    like readings over time, but each row is a number of units that failed
    in (or survived to) an interval: life data, grouped by the month."""
    if _censor_column(df) is None:
        return False
    if any(_is_count_column(df, c) for c in df.columns):
        return True
    numeric = [str(c) for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    return any(_LOW_END_RE.search(a) for a in numeric) and any(_HIGH_END_RE.search(b) for b in numeric)


def _is_count_column(df: pd.DataFrame, c) -> bool:
    """A column of units per row ("n", "count", "qty"): named so, whole and
    never negative. It weights the rows; it isn't a covariate."""
    if not pd.api.types.is_numeric_dtype(df[c]) or not _COUNT_NAME_RE.fullmatch(str(c).strip()):
        return False
    values = df[c].dropna()
    return not values.empty and bool((values >= 0).all() and (values == values.round()).all())


def _start_stop_columns(df: pd.DataFrame, unit: pd.Series, numeric: list) -> tuple[str, str] | None:
    """The (start, stop) columns of start-and-stop rows, or None.

    Two numeric columns where every row's start is at or before its stop, and
    either they're named like a start and a stop ("start_h", "stop_h";
    "entry", "exit") or, within each unit, most rows start where the unit's
    previous row stopped (the periods follow on from each other)."""
    for a in numeric:
        for b in numeric:
            if a == b:
                continue
            lo, hi = df[a], df[b]
            if lo.isna().any() or hi.isna().any() or not (lo <= hi).all() or not (lo < hi).any():
                continue
            if _START_RE.search(str(a)) and _STOP_RE.search(str(b)):
                return str(a), str(b)
            previous_stop = hi.groupby(unit).shift(1)
            follows = previous_stop.notna()
            if follows.sum() >= 2 and (lo[follows] == previous_stop[follows]).mean() >= 0.8:
                return str(a), str(b)
    return None


def _overlapping(df: pd.DataFrame, unit: pd.Series, start: str, stop: str) -> bool:
    """Whether the stretches under one value of ``unit`` run at the same time, as many units' do. One unit's own
    stretches follow each other, so few start before the last has ended (allowing for a slip in the data)."""
    rows = df[[start, stop]].assign(_g=unit).sort_values(["_g", start], kind="stable")
    ended = rows.groupby("_g")[stop].cummax().groupby(rows["_g"]).shift(1)
    follows = ended.notna()
    return bool(follows.any()) and float((rows[start][follows] < ended[follows]).mean()) > 0.2


# What a dataset holds, as tags on the Data list. Detected
# from the columns; the "use for" line says which analyses take it.
TAGS = ("Non-repairable", "Repairable", "Covariates", "Time-varying covariates", "Measurements")
_CENSOR_NAME_RE = re.compile(r"(^c$|censor|status|failed|event|^c_)", re.IGNORECASE)
# Flags that are 1 when the unit FAILED ("failed", "event", "status"), the
# other way round from Reliafy's 0 = failed. The same rule as the fit
# wizard's ``censorInverted`` (frontend/src/datasetGuess.js), so the Data
# list counts failures the way a fit from the dataset reads them.
# A bare "status" isn't here: it doesn't say which way round it is, so it is read Reliafy's way (0 = failed),
# as the frontend's FAILED_RE reads it (datasetGuess.js).
_FAILED_NAME_RE = re.compile(
    r"(is_?)?(fail|failed|failure|failures|event|dead|death|broken)(_?flag)?",
    re.IGNORECASE,
)
# A header that says what 1 means ("Failed (1=yes)", "status (1 = failed)",
# "Running (1=yes)", "yes=1"): the same reading as the fit's Data step
# (``flagHeaderMeaning`` in frontend/src/datasetGuess.js), so the Data list
# counts failures the way the fit reads them.
_SUBJECT_FAILED = re.compile(r"\b(fail|failed|fails|failure|failures|event|events|dead|death|died|broken|broke|tripped"
                             r"|returned|claim|claimed)\b")
_SUBJECT_RUNNING = re.compile(r"\b(c|cens|censor|censored|censoring|suspend|suspended|suspension|running|survived"
                              r"|survives|alive|working|ok|in service|in use|still)\b")
_WORD_FAILED = re.compile(r"^(failed|fail|failure|f|broken|dead|event|down)$")
_WORD_RUNNING = re.compile(r"^(running|run|r|censored|cens|suspended|s|survived|alive|ok|working|in service"
                           r"|still running)$")


# A flag asked as a question of the unit now, or of a warranty record: "still_in_service", "In use?", "returned".
# "Months in service" and "In service (days)" are times, so those words don't count beside a time's.
_NOW_STATUS = (r"\bstill\b|^(?:is )?in (?:service|use)\b(?!.*\b(?:hours?|days?|weeks?|months?|years?|cycles?|km|miles?"
               r"|since|from)\b)|\breturned\b(?! to\b)|\bclaim(?:ed)?\b")
NOW_STATUS_RE = re.compile(_NOW_STATUS, re.IGNORECASE)  # the frontend's NOW_FLAG (datasetGuess.js)


def flag_header_meaning(name) -> str | None:
    """What a 0/1 column's 1 means by its header: ``"failed"``,
    ``"running"`` or None when the header doesn't say."""
    raw = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or "")).lower()
    core = re.sub(r"-?\d+\s*=\s*[a-z ]+?(?=[),;/]|$)|[a-z]+\s*=\s*-?\d+", " ", raw)
    core = re.sub(r"\s+", " ", re.sub(r"[_\-.()\[\]#:?/,;]+", " ", core)).strip()
    failed, running = bool(_SUBJECT_FAILED.search(core)), bool(_SUBJECT_RUNNING.search(core))
    subject = "failed" if failed and not running else "running" if running and not failed else None

    def flip(m):
        return {"failed": "running", "running": "failed"}.get(m)

    def meaning(word):
        v = re.sub(r"\s+", " ", word.strip())
        if _WORD_FAILED.match(v):
            return "failed"
        if _WORD_RUNNING.match(v):
            return "running"
        if re.match(r"^(yes|y|true|t)$", v):
            return subject
        if re.match(r"^(no|n|false)$", v):
            return flip(subject)
        return None

    for m in re.finditer(r"(?:^|[^\d-])([01])\s*=\s*([a-z][a-z ]*?)(?=\s*(?:[),;/]|$|\d))", raw):
        w = meaning(m.group(2))
        if w:
            return w if m.group(1) == "1" else flip(w)
    for m in re.finditer(r"([a-z][a-z ]*?)\s*=\s*([01])\b", raw):
        w = meaning(re.split(r"[(,;/]", m.group(1))[-1])
        if w:
            return w if m.group(2) == "1" else flip(w)
    return subject


def one_means_failed(column) -> bool:
    """Whether a 0/1 flag column reads 1 as failed: its header says so, or
    (saying nothing) it is named like "failed" / "event" (a bare "status" doesn't say)."""
    said = flag_header_meaning(column)
    if said is not None:
        return said == "failed"
    return bool(_FAILED_NAME_RE.fullmatch(str(column).strip()))


# Interval-censored data has two time columns (the failure lies between them): SurPyval's xl / xr,
# the shortest / longest a saved Bayesian update writes, or a plain left / right, lower / upper.
_TIME_NAME_RE = re.compile(
    r"(^x$|^t$|^xl$|^xr$|^tl$|^tr$|hour|time|age|day|week|month|year|cycle|km|mile|start|stop|end|date|observ"
    r"|shortest|longest|^left$|^right$|^lower$|^upper$)",
    re.IGNORECASE)
_START_RE = re.compile(r"(start|entry|^tl$|from)", re.IGNORECASE)
_STOP_RE = re.compile(r"(stop|end|exit|^tr$|until)", re.IGNORECASE)


def _unit_column(df: pd.DataFrame) -> str | None:
    """A unit-like text column whose values repeat (several rows per unit).
    A column of time units ("hrs", "days") is never one; nor is a coded
    group ("CV-07") when another column already names every row (an idler
    number, a serial): then each row is a unit and the group is a covariate."""
    from backend.unit_column import _unit_counts  # local: unit_column reads services

    numeric = {c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    rows = df.dropna(how="all")
    row_ids = len(rows) > 1 and any(
        g not in numeric and rows[g].notna().all() and rows[g].nunique() == len(rows)
        and rows[g].astype(str).str.contains(r"\d").mean() >= 0.8
        for g in df.columns)
    for g in df.columns:
        if g in numeric:
            continue
        col = df[g].dropna().astype(str)
        if col.empty:
            continue
        sizes = col.groupby(col).size()
        if len(sizes) == len(col) or (sizes >= 2).mean() < 0.5:
            continue
        if _unit_counts(df[g]) is not None:
            continue
        digits = sizes.index.to_series().str.contains(r"\d").mean()
        if _UNIT_NAME_RE.search(str(g)) or (digits >= 0.8 and not row_ids):
            return str(g)
    return None


def _censor_column(df: pd.DataFrame) -> str | None:
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]):
            continue
        vals = set(df[c].dropna().unique().tolist())
        if vals and vals <= {0, 1, -1, 2} and (_CENSOR_NAME_RE.search(str(c)) or vals <= {0, 1}):
            return str(c)
    return None


def _detect_guessed(df: pd.DataFrame) -> dict:
    """``detect_tags`` from the columns alone (no saved reading)."""
    tags: set[str] = set()
    # Grouped life records (a count or an interval per row, with a status):
    # a repeating column is the group, a covariate, not a unit's id.
    unit = None if life_table(df) else _unit_column(df)
    censor = _censor_column(df)
    times = [str(c) for c in df.columns
             if str(c) not in (unit, censor) and pd.api.types.is_numeric_dtype(df[c]) and _TIME_NAME_RE.search(str(c))]
    if not times:  # the first numeric column is the time
        times = [str(c) for c in df.columns if str(c) not in (unit, censor)
                 and pd.api.types.is_numeric_dtype(df[c])][:1]
    # Events of a repairable unit: its time rises row by row and the rows are
    # events, not start/stop periods (repeated_units tells them from readings,
    # and finds start and stop rows whatever their columns are called).
    ru = repeated_units(df) if unit else None
    start_stop = (any(_START_RE.search(t) for t in times) and any(_STOP_RE.search(t) for t in times)) or bool(
        ru and ru["kind"] == "time_varying")
    # A text column unique on every row names the rows (a serial, a tag): not a covariate.
    # A column of words that says failed or still running is the status, not a covariate.
    said = None if censor else _word_status(df, {unit} if unit else set())
    counts = {str(c) for c in df.columns if _is_count_column(df, c)}
    extra = [str(c) for c in df.columns if str(c) not in (unit, censor, *times, *counts)
             and not (said and str(c) == said[0])
             and not (not pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique(dropna=True) == len(df))]
    repeat = bool(ru and ru["kind"] == "recurrent" and not start_stop
                  and (censor or not any(pd.api.types.is_numeric_dtype(df[c]) for c in extra
                                         if (df.groupby(unit)[c].nunique(dropna=True) > 1).any())))
    # The outcome written once per unit (on its last row) with readings on the
    # other rows is life data plus measurements, not changing covariates.
    outcome_once = bool(unit and censor) and bool(
        df[censor].notna().sum() < len(df) and df[censor].notna().groupby(df[unit]).sum().max() <= 1)
    for c in extra:
        varies = bool(unit) and bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any())
        if varies and not start_stop and not pd.api.types.is_numeric_dtype(df[c]):
            # Text that changes along a unit's rows outside start/stop periods
            # is an event's or a life's own detail (its cause or failure mode),
            # not a covariate: several lives per item aren't changing covariates.
            continue
        if not varies:
            tags.add("Covariates")
        elif censor and not (outcome_once and pd.api.types.is_numeric_dtype(df[c])):
            tags.add("Time-varying covariates")
        elif pd.api.types.is_numeric_dtype(df[c]):
            tags.add("Measurements")
        else:
            tags.add("Time-varying covariates")
    # Several rows per unit with a status column are recurrent events, unless
    # the rows are periods of changing covariates (start/stop).
    if repeat:
        tags.add("Repairable")
    elif censor or (times and "Measurements" not in tags):
        # One life per unit (or per start/stop period). Readings alone have no
        # failure times, so they're only non-repairable life data when the file
        # also says which units failed (a status column).
        tags.add("Non-repairable")
    use_for: list[str] = []
    covs = "Covariates" in tags
    if "Measurements" in tags:
        if censor:
            # Life data and readings in one long table: the outcome once per
            # unit, a reading on every row (the split offered on its page).
            use_for += ["Condition and life model", "Degradation model", "Non-repairable model"]
        else:
            use_for += ["Degradation model", "Condition and life model (once life data is added)"]
    elif censor and unit and ("Time-varying covariates" in tags or start_stop):
        use_for.append("Non-repairable model with time-varying covariates")
    elif repeat:
        use_for.append("Repairable model" + (" with covariates" if covs else ""))
    elif censor or times:
        use_for.append("Non-repairable model" + (" with covariates" if covs else ""))
        use_for.append("Condition and life model (once measurements are added)")
    out_tags = [t for t in TAGS if t in tags]
    return {"tags": out_tags, "use_for": use_for, "summary": _summary(df, unit, censor, out_tags, times),
            "time_unit": _time_unit(times)}


# Units a life or usage axis is measured in, as SurPyval names them.
_TIME_UNITS = frozenset({"second", "minute", "hour", "day", "week", "month", "year",
                         "cycle", "kilometer", "mile", "meter"})


def _time_unit(times: list[str]) -> str | None:
    """The unit the time column names ("engine_hours" → "hour"), or None. A
    suggestion for fitting; the model stores the unit.

    SurPyval reads the words with pint: ``same_unit`` says whether a word
    names one of the units here. (Up to 0.26 ``normalise_unit`` gave pint's
    name for a word; from 0.27 it keeps the label as typed, #1218 there.)"""
    try:
        from surpyval.utils.units import same_unit
    except ImportError:  # an older SurPyval: no units
        return None
    for col in times:
        for word in re.split(r"[_\s\-()/]+", col):
            if not word:
                continue
            for unit in _TIME_UNIT_ORDER:
                try:
                    if same_unit(word, unit):
                        return unit
                except Exception:  # noqa: BLE001 - not a unit
                    noted("services.data.columns._time_unit")
                    break
    return None


#: The units in a fixed order, so the answer never depends on set order.
_TIME_UNIT_ORDER = tuple(sorted(_TIME_UNITS))


_GENERIC_ID_RE = re.compile(r"^(id|ids|unit|units|item|items|serial|sn|tag|no|number|name|asset_id|unit_id|item_id)$", re.IGNORECASE)


def _plural(word: str, n: int) -> str:
    if n == 1:
        return word
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


def _noun(col: str | None) -> str:
    """What a row's unit is called, from its ID column ("pump" → pumps)."""
    if not col:
        return "unit"
    word = re.sub(r"[_\s-]*(id|no|number|serial|sn|tag)\.?$", "", str(col).strip(), flags=re.IGNORECASE)
    word = re.sub(r"[_-]+", " ", word).strip().lower()
    if not word or _GENERIC_ID_RE.match(word) or len(word) > 20:
        return "unit"
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _id_column(df: pd.DataFrame, unit: str | None) -> str | None:
    if unit:
        return unit
    for c in df.columns:
        if not pd.api.types.is_numeric_dtype(df[c]) and df[c].nunique(dropna=True) == len(df):
            return str(c)
    return None


# A status column of words, read as the fit wizard reads it
# (frontend/src/datasetGuess.js): what each value means, by the value and,
# for yes / no, by the column's name.
_STATUS_NAME_RE = re.compile(
    r"\b(status|state|fail|failed|failure|failures|censor|censored|censoring|cens|event|events|suspend|suspended"
    r"|suspension|suspensions|running|outcome|results?|survived|alive|dead)\b|" + _NOW_STATUS, re.IGNORECASE)
_NOT_STATUS_RE = re.compile(
    r"\b(mode|modes|cause|causes|type|code|description|desc|reason|date|time|hours?|comment|comments|notes?)\b",
    re.IGNORECASE)
_FAILED_VALUE_RE = re.compile(
    r"(f|fail|failed|failure|failures|fault|faulty|broken|broke|dead|died|event|down|u ?/ ?s|unserviceable|defect"
    r"|defective|tripped|failed in service)", re.IGNORECASE)
_RUNNING_VALUE_RE = re.compile(
    r"(s|r|run|running|still running|suspended|suspension|susp|censored|survived|survivor|alive|ok|okay|working"
    r"|operating|operational|in service|in-service|active|serviceable|good|healthy|removed|retired|planned"
    r"|preventive|pass|passed)", re.IGNORECASE)
_YES_RE = re.compile(r"(y|yes|true|t)", re.IGNORECASE)
_NO_RE = re.compile(r"(n|no|false)", re.IGNORECASE)
_RUNNING_NAME_RE = re.compile(r"\b(censor|censored|censoring|cens|suspend|suspended|suspension|running|survived|alive"
                              r"|still|in service|in use)\b", re.IGNORECASE)
# A failure-mode column: a blank mode is a unit that hasn't failed.
_MODE_NAME_RE = re.compile(r"\b(mode|modes|cause|causes)\b", re.IGNORECASE)
_COUNT_NAME_RE = re.compile(r"(n|count|counts|qty|quantity|units|number of units)", re.IGNORECASE)
# The two times of inspection data: when the unit last worked and when it was found failed.
_EARLIEST_RE = re.compile(r"(^xl$|last[_ ]?ok|passed|earliest|shortest|lower|^left$|from)", re.IGNORECASE)
_LATEST_RE = re.compile(r"(^xr$|found|failed|latest|longest|upper|^right$|until)", re.IGNORECASE)


def _name_words(name) -> str:
    return re.sub(r"[_\-./()\[\]#:]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name or ""))).strip()


# A phrase of status words ("Removed, OK", "Found failed", "OK at last
# check"): read by its words when they all point one way and nothing negates
# them ("not failed" is left for the person to say). The same rule as the fit
# wizard's ``guessStatusMeaning`` (frontend/src/datasetGuess.js).
_PHRASE_FAILED = frozenset({"fail", "failed", "failure", "fault", "faulty", "broken", "broke", "dead", "died",
                            "unserviceable", "defect", "defective", "tripped", "seized", "burst", "leaking",
                            "leaked", "cracked", "worn"})
_PHRASE_RUNNING = frozenset({"ok", "okay", "running", "suspended", "suspension", "censored", "survived", "alive",
                             "working", "operating", "operational", "serviceable", "good", "healthy", "removed",
                             "retired", "planned", "preventive", "still", "active", "unfailed", "pass", "passed"})
_PHRASE_NEGATION = frozenset({"not", "no", "non", "never", "without", "un", "nil"})


def says_outcome(values) -> bool:
    """Do a text column's values say what happened to each unit ("failed", "not failed at end of test")?
    Every one is about failing or not, and some say failed. Frontend datasetGuess.js ``saysOutcome``."""
    tokens = [set(re.findall(r"[a-z]+", str(v).lower())) for v in values]
    return bool(tokens) and all(t & (_PHRASE_FAILED | _PHRASE_RUNNING) for t in tokens) and any(
        t & _PHRASE_FAILED for t in tokens)


def status_code(value, column: str = "") -> int | None:
    """What one status value means: 0 failed, 1 still running, None when it
    can't be told. Words by their meaning ("Failed", "Running", "F" / "S"),
    yes / no by the column's name (a "running" column's yes is still
    running), and phrases of status words ("Removed, OK", "Found failed")."""
    v = str(value).strip() if value is not None else ""
    if not v:
        return None
    if _FAILED_VALUE_RE.fullmatch(v):
        return 0
    if _RUNNING_VALUE_RE.fullmatch(v):
        return 1
    words = _name_words(column)
    running_name = bool(_RUNNING_NAME_RE.search(words)) and not _FAILED_NAME_RE.fullmatch(str(column).strip())
    if _YES_RE.fullmatch(v):
        return 1 if running_name else 0
    if _NO_RE.fullmatch(v):
        return 0 if running_name else 1
    tokens = set(re.findall(r"[a-z]+", v.lower()))
    if not tokens or tokens & _PHRASE_NEGATION:
        return None
    failed, running = bool(tokens & _PHRASE_FAILED), bool(tokens & _PHRASE_RUNNING)
    if failed != running:
        return 0 if failed else 1
    return None


def status_column(df: pd.DataFrame, skip: set | None = None) -> str | None:
    """The column that most likely says which units failed: a 0/1 flag named
    like a status (``_censor_column``), else a column of a few words named like
    one ("Status": Failed / Removed, OK). None when nothing looks like it.
    Compare groups preselects it, so still-running units are never counted as
    failures by default."""
    skip = skip or set()
    flag = _censor_column(df)
    if flag and flag not in skip and (_CENSOR_NAME_RE.search(flag) or NOW_STATUS_RE.search(_name_words(flag))):
        return flag
    for col in df.columns:
        if str(col) in skip or pd.api.types.is_numeric_dtype(df[col]):
            continue
        words = _name_words(col)
        if not _STATUS_NAME_RE.search(words) or _NOT_STATUS_RE.search(words):
            continue
        values = df[col].dropna().astype(str).str.strip()
        if values.empty or values.nunique() > 12:
            continue
        known = sum(1 for v in values.unique() if status_code(v, str(col)) is not None)
        if known * 2 >= values.nunique():
            return str(col)
    return None


def _word_status(df: pd.DataFrame, skip: set) -> tuple[str, pd.Series] | None:
    """A text column that says failed or still running on every row, and its
    values as censor codes (0 failed, 1 running); None when no column does."""
    for col in df.columns:
        if str(col) in skip or pd.api.types.is_numeric_dtype(df[col]):
            continue
        words = _name_words(col)
        if not _STATUS_NAME_RE.search(words) or _NOT_STATUS_RE.search(words):
            continue
        values = df[col].dropna().astype(str).str.strip()
        if values.empty or len(values) != len(df) or values.nunique() > 12:
            continue

        def code(v, col=str(col)):
            return status_code(v, col)

        codes = values.map(code)
        if codes.notna().all():
            return str(col), codes.astype(int)
    return None


def _interval_pair(df: pd.DataFrame, times: list[str]) -> tuple[str, str] | None:
    """The earliest and latest possible failure time of inspection data: two
    time columns named like "last ok" and "found failed" (or xl / xr, lower /
    upper), the first never after the second."""
    for a in times:
        for b in times:
            if a == b or not (_EARLIEST_RE.search(a) and _LATEST_RE.search(b)):
                continue
            both = df[a].notna() & df[b].notna()
            if both.any() and bool((df[a][both] <= df[b][both]).all()) and not (df[a].isna() & df[b].isna()).any():
                return a, b
    return None


def life_counts(df: pd.DataFrame, censor: str | None = None, times: list[str] | None = None) -> dict | None:
    """How many units a table of life data holds and what happened to them:
    ``{units, failed, ranged, running}``. ``failed`` failed at a known time,
    ``ranged`` were found failed (between two inspections, or at the first
    one), ``running`` hadn't failed. Read from the status column (0 / 1 codes
    by the column's name, words by their meaning), the two times of
    inspection data, a failure-mode column whose blanks are units still
    running, and a count column. None when the table doesn't say which units
    failed: better no count than a guess."""
    from backend import fitting  # local: only the summary needs it

    n_rows = len(df)
    codes = None
    skip = {censor} if censor else set()
    if censor:
        raw = pd.to_numeric(df[censor], errors="coerce")
        if raw.isna().any():
            return None
        # A flag named "failed" / "event" is 1 = failed; left (-1) and interval (2) stay.
        flip = one_means_failed(censor)
        codes = raw.where(~raw.isin((0, 1)), 1 - raw) if flip else raw
    else:
        words = _word_status(df, skip)
        if words:
            skip.add(words[0])
            codes = words[1]
    pair = _interval_pair(df, [t for t in (times or []) if t not in skip])
    if pair:
        try:
            read = fitting.read_interval_rows(
                df[pair[0]].to_numpy(dtype=float), df[pair[1]].to_numpy(dtype=float),
                None if codes is None else codes.to_numpy(dtype=float))
        except FitError:
            return None
        lo, hi = read["xl"], read["xr"]
        codes = pd.Series(read["c"] if "c" in read else [0 if a == b else 2 for a, b in zip(lo, hi)], index=df.index)
        codes = _first_look(codes, lo)
    if codes is None:
        modes = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])
                 and _MODE_NAME_RE.search(_name_words(c)) and 0 < df[c].isna().sum() < n_rows]
        if not modes:
            return None
        codes = df[modes[0]].isna().astype(int)
    weights = pd.Series(1.0, index=df.index)
    for col in df.columns:
        if str(col) in skip or not _COUNT_NAME_RE.fullmatch(str(col).strip()):
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if pd.api.types.is_numeric_dtype(df[col]) and values.notna().all() and (values == values.round()).all() \
                and (values >= 0).all():
            weights = values.astype(float)
            break

    def count(mask) -> int:
        return int(round(float(weights[mask].sum())))

    return {"units": count(codes.notna()), "failed": count(codes == 0), "ranged": count(codes.isin((-1, 2))),
            "interval": count(codes == 2), "left": count(codes == -1), "running": count(codes == 1)}


def _first_look(codes: pd.Series, lo) -> pd.Series:
    """A window that opens at zero is a failure found at the first look (left
    censored), as the fit step counts it (``fitting``'s summary): so the
    dataset's count and the fit's agree."""
    lo = np.asarray(lo, dtype=float)
    if len(lo) != len(codes):
        return codes
    return codes.where(~((codes == 2) & (lo <= 0)), -1)


def _failed_parts(failed: int, interval: int, left: int) -> list[str]:
    """The failure counts of a summary, worded as the fit step words them: a
    unit found failed at its first inspection didn't fail *between* two
    inspections, so it is counted on its own."""
    parts = []
    if failed or not (interval or left):
        parts.append(f"{failed:,} failed")
    if interval:
        parts.append(f"{interval:,} failed between inspections")
    if left:
        parts.append(f"{left:,} found failed at the first inspection")
    return parts


def _summary(df: pd.DataFrame, unit: str | None, censor: str | None, tags: list[str],
             times: list[str] | None = None) -> str:
    """The list's count: units of the dataset's own noun, and what happened to them,
    e.g. "40 pumps · 19 failed", "10 trucks · 71 failures", "30 bearings · 193 readings".
    Life data that doesn't say which units failed gets the units alone, unless
    it is plain times with nothing else that could say ("all failed")."""
    idc = _id_column(df, unit)
    noun = _noun(idc)
    n_units = int(df[unit].nunique(dropna=True)) if unit else len(df)
    units = f"{n_units:,} {_plural(noun, n_units)}"
    if "Measurements" in tags:
        return f"{units} · {len(df):,} readings"
    if "Repairable" in tags:
        failed_flag = 1 if censor and one_means_failed(censor) else 0
        n = int((df[censor] == failed_flag).sum()) if censor else len(df)
        return f"{units} · {n:,} {_plural('failure', n)}"
    counts = None if unit else life_counts(df, censor, times)
    if counts is None:
        if censor:  # several rows per unit with a flag (start and stop rows)
            failed_flag = 1 if one_means_failed(censor) else 0
            return f"{units} · {int((df[censor] == failed_flag).sum()):,} failed"
        # No status, and nothing that looks like one left unread (a column
        # named like a status, a second time): every row is a failure.
        unsure = len(times or []) > 1 or any(
            _STATUS_NAME_RE.search(_name_words(c)) and not _NOT_STATUS_RE.search(_name_words(c))
            for c in df.columns if str(c) not in (times or []))
        return f"{units} · all failed" if "Non-repairable" in tags and not unsure else units
    units = f"{counts['units']:,} {_plural(noun, counts['units'])}"
    parts = [units]
    parts += _failed_parts(counts["failed"], counts["interval"], counts["left"])
    return " · ".join(parts)
