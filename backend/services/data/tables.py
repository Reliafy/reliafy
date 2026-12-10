"""A stored dataset's tables as DataFrames, and the rows the pages show: the
life data, the measurements, previews, a window of rows and the CSV file name."""

from __future__ import annotations

import re

import pandas as pd

from backend.fitting import preview as _preview
from backend.fitting import read_dataframe
from backend.schema import Dataset


def load_dataframe(dataset: Dataset) -> pd.DataFrame:
    """The dataset's table: its life data (or, for a dataset of readings
    alone, those readings). Every life-data fit reads this."""
    return read_dataframe(bytes(dataset.data))


def load_measurements(dataset: Dataset) -> pd.DataFrame:
    """The dataset's readings: its measurements part, or its one table when
    that is all it holds (a dataset of readings alone, as saved before
    measurements had a part of their own). Degradation and condition and
    life fits read this."""
    if dataset.measurements is not None:
        return read_dataframe(bytes(dataset.measurements.data))
    return load_dataframe(dataset)


def preview_rows(dataset: Dataset, rows: int = 8, distinct: bool = False) -> dict:
    """Column names + a small sample of rows for the dataset detail view
    (``distinct``: with each column's distinct-value count, see preview)."""
    return _preview(bytes(dataset.data), rows, distinct=distinct)


def rows_window(dataset: Dataset, part: str = "life", offset: int = 0, limit: int = 200) -> dict:
    """A window of the dataset's rows, for the dataset page's "Show all rows":
    the columns, ``limit`` rows from ``offset`` (0-based) and the table's
    ``n_rows``, cells as the preview gives them (blank as None). ``part``
    "measurements" reads the readings part when the dataset has one, else the
    one table it holds."""
    measured = part == "measurements" and dataset.measurements is not None
    df = read_dataframe(bytes(dataset.measurements.data if measured else dataset.data))
    offset = max(0, int(offset))
    chunk = df.iloc[offset:offset + max(1, int(limit))]
    rows = chunk.astype(object).where(pd.notna(chunk), None).values.tolist()
    return {"columns": [str(c) for c in df.columns], "rows": rows, "n_rows": int(df.shape[0]),
            "offset": offset, "limit": int(limit), "part": "measurements" if measured else "life"}


def csv_filename(name: str | None, part: str | None = None) -> str:
    """A download name for a dataset's table: its name with characters a file
    name can't hold removed, plus the part ("measurements") when there is one."""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", name or "").strip().rstrip(".") or "dataset"
    return f"{stem} {part}.csv" if part else f"{stem}.csv"


def preview_measurements(dataset: Dataset, rows: int = 8, distinct: bool = False) -> dict | None:
    """``preview_rows`` of the measurements part, or None without one."""
    if dataset.measurements is None:
        return None
    return _preview(bytes(dataset.measurements.data), rows, distinct=distinct)
