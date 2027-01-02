"""A dataset's tags and summary (Non-repairable, Repairable, Covariates,
Time-varying covariates, Measurements): the guess from the columns
(``columns.py``) or the reading from the mapping the user chose, the cache of
them, and the dataset's profile."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from backend.optional import noted
from backend.fitting import FitError, _few_values, _value_totals, _whole_column
from backend.fitting import read_dataframe
from backend.schema import Dataset, DatasetPart
from backend.services.data import tables as _tables
from backend.services.data.columns import (
    TAGS,
    _detect_guessed,
    _failed_parts,
    _first_look,
    _id_column,
    _noun,
    _plural,
    _time_unit,
    repeated_units,
    split_plan,
    status_code,
    status_column,
)


def _reading_roles(df: pd.DataFrame, reading: dict | None) -> dict | None:
    """The columns a saved reading names, when it names its life columns (x or
    the xl/xr range) and every one is in the table; else None (the columns
    are guessed instead)."""
    if not isinstance(reading, dict) or not (reading.get("x") or reading.get("xl")):
        return None
    roles = {r: str(reading.get(r) or "") for r in ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e")}
    named = [c for c in roles.values() if c] + [str(c) for c in reading.get("z") or []]
    if any(c not in df.columns for c in named):
        return None
    return roles


def detect_tags(df: pd.DataFrame, reading: dict | None = None, count_reading: dict | None = None) -> dict:
    """``{"tags": [...], "use_for": [...]}`` for a dataset's columns.

    ``reading``: the dataset's saved reading (which column is which, and what
    the status values mean). When it names the life columns, the tags and the
    summary read the table the way a fit from it does: its item, time and
    status columns, its c_invert / c_map and its count column, rather than a
    guess from the column names. Only its columns are looked at.

    ``count_reading``: with no saved reading, how the newest model fitted
    from the dataset read its columns (``count_reading_of``). The tags are
    still guessed, but the count ("900 units · 900 failed") is read its way,
    so the list, the dataset's page and the fit wizard count the failures
    once, by the same rule."""
    df = df.dropna(how="all")  # a blank row in a sheet is no unit (the fit skips it too)
    roles = _reading_roles(df, reading)
    if roles is not None:
        out = _detect_with_reading(df, reading, roles)
        level = _one_level_columns(df, reading, roles)
        return {**out, "one_level": level} if level else out
    out = _detect_guessed(df)
    count_roles = _reading_roles(df, count_reading)
    if count_roles is not None:
        out["summary"] = _reading_summary(df, count_reading, count_roles, out["tags"])
    return out


def _one_level_columns(df: pd.DataFrame, reading: dict, roles: dict) -> list[dict]:
    """Numeric columns the reading leaves out that hold one value in every row (``[{"name", "value"}]``):
    a stress column at a single level (every unit at 85 °C) is set aside on upload, as a covariate that
    can't vary can't be fitted, and an accelerated-life fit is refused for that reason, not for having
    no stress column."""
    if len(df) < 2:
        return []
    named = {c for c in roles.values() if c} | {str(c) for c in reading.get("z") or []}
    out = []
    for col in df.columns:
        if str(col) in named:
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        if values.isna().any():
            continue
        distinct = values.unique()
        if len(distinct) == 1:
            v = float(distinct[0])
            out.append({"name": str(col), "value": int(v) if v.is_integer() else v})
    return out[:5]


def count_reading_of(last_mapping: dict | None) -> dict | None:
    """A reading for the count from the newest model's mapping
    (``dataset_reading.last_model_mapping``): its columns and how it read the
    status column (c_invert / c_map). None without one."""
    if not last_mapping:
        return None
    mapping = last_mapping.get("mapping") or {}
    if not (mapping.get("x") or mapping.get("xl")):
        return None
    opts = last_mapping.get("options") or {}
    return {**{r: mapping.get(r) or "" for r in ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e")},
            "c_invert": bool(opts.get("c_invert")), "c_map": opts.get("c_map") or None,
            # Fits read a mapping with no status column as every row failed.
            "all_failed": not (mapping.get("c") or mapping.get("xl"))}


def _detect_with_reading(df: pd.DataFrame, reading: dict, roles: dict) -> dict:
    """``detect_tags`` for a table with a saved reading (see there)."""
    stream = bool(reading.get("one_stream")) and not roles["i"] and not roles["m"]
    if stream:
        # Every row is an event of one stream (one fleet, one system): the
        # fit's own copy gets a one-value item column; the data is unchanged.
        from backend.recurrent import ONE_STREAM_COLUMN, ONE_STREAM_NAME

        df = df.assign(**{ONE_STREAM_COLUMN: ONE_STREAM_NAME})
        roles = {**roles, "i": ONE_STREAM_COLUMN}
    unit = roles["i"] or None
    times = [roles["x"]] if roles["x"] else [roles["xl"], roles["xr"]]
    interval = bool(roles["xl"])
    tags: set[str] = set()
    if roles["m"]:
        tags.add("Measurements")
    if reading.get("z"):
        tags.add("Covariates")
    # Events of a repairable unit: the reading's time rises along each item's
    # rows. Ages since each part was fitted (one life per row) don't, nor does
    # inspection data (a range per row is one life found failed or passed).
    repeat = False
    start_stop = bool(roles["tl"] and roles["tr"]) or _periods(df, unit, roles)
    if unit and not interval and not roles["m"] and not start_stop:
        rows = df[[unit, roles["x"]]].dropna()
        steps = rows.groupby(unit)[roles["x"]].diff().dropna()
        # Two failures logged at the same value (a tie, or one entered twice)
        # are still repeat failures of that unit: the time never goes back.
        repeat = bool(len(steps)) and bool((steps >= 0).all()) and float((steps > 0).mean()) >= 0.8
    repeat = repeat or stream  # said on purpose, in whatever order the rows are
    same = None if repeat or not unit or interval or roles["m"] or start_stop else _same_items(df[unit])
    if repeat:
        tags.add("Repairable")
    elif roles["c"] or reading.get("all_failed") or not roles["m"]:
        tags.add("Non-repairable")
    if start_stop and unit and reading.get("z"):
        # Start and stop rows whose covariates change along a unit's rows
        # ("Covariates" stays only for those that don't).
        z = [c for c in reading.get("z") or [] if c in df.columns]
        varies = [bool((df.groupby(unit)[c].nunique(dropna=True) > 1).any()) for c in z]
        if any(varies):
            tags.add("Time-varying covariates")
            if all(varies):
                tags.discard("Covariates")
    covs = "Covariates" in tags
    use_for: list[str] = []
    if roles["m"]:
        if roles["c"]:
            use_for += ["Condition and life model", "Degradation model", "Non-repairable model"]
        else:
            use_for += ["Degradation model", "Condition and life model (once life data is added)"]
    elif roles["c"] and unit and start_stop:
        use_for.append("Non-repairable model with time-varying covariates")
    elif repeat:
        use_for.append("Repairable model" + (" with covariates" if covs else ""))
    else:
        use_for.append("Non-repairable model" + (" with covariates" if covs else ""))
        use_for.append("Condition and life model (once measurements are added)")
    out_tags = [t for t in TAGS if t in tags]
    summary = _periods_summary(df, reading, roles) if start_stop and unit and not repeat else None
    return {"tags": out_tags, "use_for": use_for,
            "summary": summary or _reading_summary(df, reading, roles, out_tags),
            "time_unit": _time_unit(times),
            **({"same_items": same} if same else {})}


def _same_items(items: pd.Series) -> dict | None:
    """Several rows about each item, whose times don't run on along its rows (time since the failure
    before, a compressor's 23 gaps): ``{"column", "items", "rows", "item"}`` (``item`` the only one's
    name). Read as lives they're one unit each; the page says so, and a repairable fit can add them up."""
    named = items.dropna().astype(str).str.strip()
    named = named[named != ""]
    n = int(named.nunique())
    if not n or len(named) < 2 * n:
        return None
    return {"column": str(items.name), "items": n, "rows": int(len(named)), "item": named.iloc[0] if n == 1 else None}


def _periods_summary(df: pd.DataFrame, reading: dict, roles: dict) -> str | None:
    """The count for start and stop rows: each unit is one life, split into
    stretches, so "80 motors · 55 failed" (its status column read with its
    meanings), not one life per row. None when the status can't be read."""
    unit = roles["i"]
    noun = _noun(_id_column(df, unit))
    n_units = int(df[unit].nunique(dropna=True))
    units = f"{n_units:,} {_plural(noun, n_units)}"
    c = roles["c"]
    if not c:
        return units
    plain = {**reading, "xl": "", "xr": "", "tl": "", "tr": "", "x": roles["x"] or roles["xr"]}
    codes = reading_codes(df, plain, {**roles, "xl": "", "xr": "", "tl": "", "tr": "", "x": plain["x"]})
    if codes is None:
        return None
    failed = int((codes == 0).sum())
    return f"{units} · {failed:,} failed"


def _periods(df: pd.DataFrame, unit: str | None, roles: dict) -> bool:
    """Whether a reading's rows are stretches of each unit's one life (start
    and stop rows), not repeat failures: each row starts (tl, or xl of a
    range) where the unit's previous row stopped (x, or xr), on most rows."""
    if not unit or roles["m"]:
        return False
    start, stop = (roles["tl"], roles["x"]) if roles["tl"] and roles["x"] else (
        (roles["xl"], roles["xr"]) if roles["xl"] and roles["xr"] and not roles["x"] else ("", ""))
    if not start:
        return False
    try:
        rows = df[[unit, start, stop]].dropna(subset=[unit])
        lo = pd.to_numeric(rows[start], errors="coerce")
        hi = pd.to_numeric(rows[stop], errors="coerce")
    except (KeyError, TypeError):
        return False
    previous = hi.groupby(rows[unit]).shift(1)
    follows = previous.notna() & lo.notna()
    return int(follows.sum()) >= 2 and float((lo[follows] == previous[follows]).mean()) >= 0.8


def reading_codes(df: pd.DataFrame, reading: dict, roles: dict | None = None) -> pd.Series | None:
    """Each row's censor code (0 failed, 1 still running, -1, 2) as a fit from
    the dataset's reading reads it: its status column with c_map or c_invert,
    a failure-mode column's blanks as still running when there is no status
    column, "every row failed", and an xl/xr range read as inspection data. None when
    the reading doesn't say which rows failed, or a row can't be read."""
    from backend import fitting  # local: only the summary needs it

    roles = roles or _reading_roles(df, reading)
    if roles is None:
        return None
    c = roles["c"]
    codes = None
    try:
        if c:
            if reading.get("c_map"):
                codes = pd.to_numeric(fitting.map_censor_column(df, c, reading["c_map"])[c], errors="coerce")
            elif reading.get("c_invert"):
                codes = fitting.invert_censor_column(df, c)[c]
            elif not pd.api.types.is_numeric_dtype(df[c]):
                # Words with no map saved: what each says ("Failed", "Running").
                codes = df[c].map(lambda v: None if pd.isna(v) else status_code(str(v).strip(), c))
                codes = pd.to_numeric(codes, errors="coerce")
            else:
                codes = pd.to_numeric(df[c], errors="coerce")
            if codes.isna().any():
                return None
        elif roles["e"] and not roles["xl"]:
            # No status column beside a failure-mode one: a blank mode is a
            # unit still running, as the fit by failure mode and the fit
            # step's count read it (compare_groups.statuses_from_modes).
            from backend.services.compare_groups import _label

            codes = pd.Series([1 if _label(v) is None else 0 for v in df[roles["e"]].tolist()], index=df.index)
        elif reading.get("all_failed"):
            codes = pd.Series(0, index=df.index)
        if roles["xl"]:
            frame, mapping = df, {k: v for k, v in roles.items() if v and k in ("x", "xl", "xr")}
            if roles["x"]:
                # An exact value on some rows, a range on others: one range each.
                frame = df.assign(_codes=codes) if codes is not None else df
                frame, mapping = fitting.combine_exact_and_ranges(frame, mapping)
                codes = frame["_codes"] if codes is not None else None
            read = fitting.read_interval_rows(
                frame[mapping["xl"]].to_numpy(dtype=float), frame[mapping["xr"]].to_numpy(dtype=float),
                None if codes is None else codes.to_numpy(dtype=float))
            lo, hi = read["xl"], read["xr"]
            got = read.get("c")
            codes = pd.Series(list(got) if got is not None else [0 if a == b else 2 for a, b in zip(lo, hi)],
                              index=frame.index)
            codes = _first_look(codes, lo)
    except FitError:
        return None
    return codes


def _reading_summary(df: pd.DataFrame, reading: dict, roles: dict, tags: list[str]) -> str:
    """The list's count for a table read by its saved reading: "10 avs · 0
    failed", "10 avs · 19 lives · 9 failed between inspections",
    "10 trucks · 71 failures", "30 bearings · 193 readings"."""
    unit = roles["i"] or None
    from backend.recurrent import ONE_STREAM_COLUMN

    noun = "stream" if unit == ONE_STREAM_COLUMN else _noun(_id_column(df, unit))
    n_units = int(df[unit].nunique(dropna=True)) if unit else len(df)
    units = f"{n_units:,} {_plural(noun, n_units)}"
    if "Measurements" in tags:
        return f"{units} · {len(df):,} readings"
    codes = reading_codes(df, reading, roles)
    weights = pd.Series(1.0, index=df.index)
    if roles["n"]:
        values = pd.to_numeric(df[roles["n"]], errors="coerce")
        if values.notna().all() and (values >= 0).all():
            weights = values.astype(float)
    if codes is not None and len(codes) != len(df):
        codes = None
    if codes is not None:
        codes = pd.Series(codes.to_numpy(), index=df.index)

    def count(mask) -> int:
        return int(round(float(weights[mask].sum())))

    if "Repairable" in tags:
        if codes is None:
            return units
        n = count(codes == 0)
        return f"{units} · {n:,} {_plural('failure', n)}"
    lives = count(pd.Series(True, index=df.index))
    parts = [units]
    if unit and lives != n_units:
        parts.append(f"{lives:,} {'life' if lives == 1 else 'lives'}")
    elif not unit:
        parts = [f"{lives:,} {_plural(noun, lives)}"]
    if codes is None:
        return " · ".join(parts)
    failed, interval, left = count(codes == 0), count(codes == 2), count(codes == -1)
    parts += _failed_parts(failed, interval, left)
    return " · ".join(parts)


def with_measurements(primary: dict, part: DatasetPart, readings: dict | None = None) -> dict:
    """The tags of a dataset with both parts: its table's, plus Measurements
    for the part; "use for" leads with condition and life; the summary adds
    the readings. ``readings`` is ``detect_tags`` of the part (for its time
    unit) when the table names none."""
    tags = [t for t in TAGS if t in set(primary.get("tags") or []) | {"Measurements"}]
    use_for = ["Condition and life model"]
    use_for += [u for u in primary.get("use_for") or [] if not u.startswith("Condition and life")]
    if "Degradation model" not in use_for:
        use_for.append("Degradation model")
    summary = primary.get("summary") or ""
    readings_text = f"{part.n_rows:,} readings"
    summary = f"{summary} · {readings_text}" if summary else readings_text
    return {"tags": tags, "use_for": use_for, "summary": summary,
            "time_unit": primary.get("time_unit") or (readings or {}).get("time_unit")}


_TAG_CACHE: dict[str, dict] = {}
_READING_KEYS = ("x", "xl", "xr", "c", "n", "tl", "tr", "i", "m", "e", "c_invert", "c_map", "all_failed", "one_stream",
                 "record_end", "unit")


def with_reading_covariates(detected: dict, z: list[str]) -> dict:
    """The tags with "Covariates" (and "Time-varying covariates") as the
    dataset's reading says: only when the reading includes covariates (its
    ``z``). The columns alone can't tell an id marked not used, or a failure
    mode read as ``e``, from a covariate."""
    tags = set(detected.get("tags") or [])
    has = bool(z)
    if has and "Time-varying covariates" not in tags:
        tags.add("Covariates")
    elif not has:
        # No covariates in the reading: nothing changes over time either.
        tags.discard("Covariates")
        tags.discard("Time-varying covariates")
    suffix = " with covariates"
    use_for = []
    for u in detected.get("use_for") or []:
        if u == "Non-repairable model with time-varying covariates" and not has:
            u = "Non-repairable model"
        if u in ("Non-repairable model", "Repairable model", "Non-repairable model" + suffix,
                 "Repairable model" + suffix):
            u = u.removesuffix(suffix) + (suffix if "Covariates" in tags else "")
        use_for.append(u)
    return {**detected, "tags": [t for t in TAGS if t in tags], "use_for": use_for}


def _tag_key(dataset: Dataset, last_mapping: dict | None = None) -> str:
    """The tag cache's key for a dataset: its tables' checksums (datasets are
    content-addressed) and how its rows are read."""
    part = dataset.measurements
    reading = dataset.reading if isinstance(dataset.reading, dict) else None
    count_reading = None if reading else count_reading_of(last_mapping)
    z = None if reading is None else sorted(str(c) for c in reading.get("z") or [])
    # The reading decides how the rows are counted (which column says failed,
    # and which way round), so a changed reading is a new entry.
    read_key = "" if reading is None else json.dumps(
        {k: reading.get(k) for k in (*_READING_KEYS, "z")}, sort_keys=True, default=str)
    if count_reading is not None:
        read_key = "count:" + json.dumps(count_reading, sort_keys=True, default=str)
    return ((dataset.checksum or dataset.id) + (f"|{part.checksum}" if part is not None else "")
            + ("" if z is None else "|z:" + "\x1f".join(z)) + ("" if not read_key else "|r:" + read_key))


def dataset_tags(dataset: Dataset, last_mapping: dict | None = None) -> dict:
    """``detect_tags`` for a saved dataset (with its measurements part folded
    in), cached by its content (datasets are content-addressed, so the
    checksums name the tables). ``last_mapping``: how the newest model fitted
    from it read its columns (``dataset_reading.last_model_mapping``); with no
    saved reading, the count is read that way, as the dataset's page and the
    fit wizard read it."""
    part = dataset.measurements
    reading = dataset.reading if isinstance(dataset.reading, dict) else None
    count_reading = None if reading else count_reading_of(last_mapping)
    z = None if reading is None else sorted(str(c) for c in reading.get("z") or [])
    key = _tag_key(dataset, last_mapping)
    if key not in _TAG_CACHE:
        try:
            out = detect_tags(_tables.load_dataframe(dataset), reading, count_reading)
            if z is not None:
                out = with_reading_covariates(out, z)
            if part is not None:
                readings = None
                if not out.get("time_unit"):
                    try:
                        readings = detect_tags(read_dataframe(bytes(part.data)))
                    except Exception:  # noqa: BLE001 - its time unit is only a suggestion
                        noted("services.data.tags.dataset_tags")
                        readings = None
                out = with_measurements(out, part, readings)
            _TAG_CACHE[key] = out
        except Exception:  # noqa: BLE001 - an unreadable file just has no tags
            noted("services.data.tags.dataset_tags")
            _TAG_CACHE[key] = {"tags": [], "use_for": [], "summary": "", "time_unit": None}
        if len(_TAG_CACHE) > 5000:
            _TAG_CACHE.pop(next(iter(_TAG_CACHE)))
    out = _TAG_CACHE[key]
    if not out.get("time_unit"):
        # The columns don't name a unit ("time"), but the unit typed for the data
        # (its saved reading) or for the newest fit of it does: show that one.
        typed = typed_time_unit((reading or {}).get("unit") or (last_mapping or {}).get("unit"))
        if typed:
            out = {**out, "time_unit": typed}
    return out


def typed_time_unit(unit) -> str | None:
    """A unit someone typed ("Hours", "operating hours", "cycles"), in the
    singular form the dataset's ``time_unit`` uses ("hour", "cycle"), or None
    for none or "No unit". A unit of time is named the way the column guess
    names it; anything else keeps its own word, lower case."""
    text = str(unit or "").strip()
    if not text or text.lower() in ("units", "unitless", "no unit"):
        return None
    known = _time_unit([text])
    if known:
        return known
    word = text.lower()
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def profile(dataset: Dataset) -> dict:
    """What the dataset page needs beyond the preview: each column's count of
    distinct values (to pick a sensible "split by"), whether the rows are
    unit histories (``repeated_units``), and — for a dataset whose one table
    holds life data and readings together — how it would ``split``."""
    df = _tables.load_dataframe(dataset)
    distinct = {str(c): int(df[c].nunique(dropna=True)) for c in df.columns}
    totals = _value_totals(df, [_few_values(df[c]) for c in df.columns], [_whole_column(df[c]) for c in df.columns])
    return {
        "distinct": distinct,
        # A few-valued column's values and their rows ({"Failed": 35, ...}), so
        # Compare groups can say what each status value means, as the fit does.
        "values": {str(c): {_value_label(v): int(k) for v, k in df[c].value_counts(dropna=True).items()}
                   for c in df.columns if 0 < distinct[str(c)] <= 12},
        # A status's units by each count column, as the upload preview gives them ({"units": {"Failed": 3396}}).
        "value_totals": {str(c): t for c, t in zip(df.columns, totals) if t},
        "status_column": status_column(df),
        "repeated_units": repeated_units(df),
        "split": None if dataset.measurements is not None else split_plan(df),
    }


def _value_label(v) -> str:
    """A cell as the status maps match it: 1.0 reads "1"."""
    if isinstance(v, (float, np.floating)) and float(v).is_integer():
        return str(int(v))
    return str(v)
