"""Reading what was uploaded or pasted: the header guess, pasted text to CSV,
the size limits, and one stored part (a table and its header) from CSV bytes."""

from __future__ import annotations

import io
import re

from backend import storage
from backend.fitting import FitError
from backend.fitting import csv_error_message, header_guess, read_csv_capped, read_dataframe, with_generic_header
from backend.schema import DatasetPart
from backend.services.text_tables import delimiter_of


def pasted_header_guess(content: str) -> int:
    """:func:`backend.fitting.header_guess` for pasted text, split on the
    delimiter :func:`normalize_pasted` would choose."""
    from backend.fitting import first_row_is_data

    text = (content or "").strip()
    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = delimiter_of(header)
    return 0 if first_row_is_data(header, delim) else 1


def normalize_pasted(content: str, no_header: bool = False) -> bytes:
    """Parse pasted tabular text (CSV or TSV) into canonical CSV bytes.

    The delimiter is chosen from a fixed set (tab / comma / semicolon / pipe)
    by counting occurrences in the header row — so spreadsheet paste (tabs)
    and CSV both work — rather than letting pandas sniff any character (which
    can wrongly split on letters in single-column data). Everything downstream
    then sees a plain CSV. ``no_header``: the first row is data, and the
    columns are named ``col 1``, ``col 2``, ….
    """
    import io

    from backend import config

    text = (content or "").strip()
    if len(text) > config.MAX_UPLOAD_BYTES:
        raise FitError(
            f"That's too much data to paste ({len(text) / (1024 * 1024):.1f} MB). "
            f"The limit is {config.MAX_UPLOAD_BYTES / (1024 * 1024):.0f} MB — upload it as a file instead."
        )
    if not text:
        raise FitError("Nothing to import — paste some data first (with a header row).")

    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    delim = delimiter_of(header)
    if header.count(delim) == 0:
        raise FitError(
            "Only one column was detected. Separate columns with commas or tabs "
            "and include a header row."
        )
    try:
        # Every cell kept as typed: "n/a" or "NA" in a time column stays in the file, so a fit's
        # refusal can name what the cell holds (DSC-J06), not a blank.
        df = read_csv_capped(io.StringIO(text), sep=delim, width_text=header,
                             engine="python", skipinitialspace=True, dtype=str, keep_default_na=False,
                             **({"header": None} if no_header else {}))
    except FitError:
        raise
    except Exception as exc:
        raise FitError(csv_error_message(exc, text, what="the pasted data")) from exc
    if df.empty or df.shape[1] == 0:
        raise FitError("Couldn't find any rows — data needs a header row and at least one data row.")
    if df.shape[1] == 1:
        raise FitError(
            "Only one column was detected. Separate columns with commas or tabs "
            "and include a header row."
        )
    if no_header:
        df.columns = [f"col {i + 1}" for i in range(df.shape[1])]
    return df.to_csv(index=False).encode()


def check_size(data: bytes) -> None:
    """Refuse a file over ``MAX_UPLOAD_BYTES`` in words."""
    from backend import config

    if len(data) > config.MAX_UPLOAD_BYTES:
        mb = config.MAX_UPLOAD_BYTES / (1024 * 1024)
        raise FitError(
            f"That file is too large ({len(data) / (1024 * 1024):.1f} MB). "
            f"The limit is {mb:.0f} MB — try trimming unused columns or rows."
        )


def apply_generic_header(file_bytes: bytes) -> bytes:
    """No-header upload: the first row is kept as data, the columns named
    ``col 1``, ``col 2``, … (see :func:`backend.fitting.with_generic_header`).
    The size is checked before parsing, and again after the rewrite (which
    lengthens the file)."""
    check_size(file_bytes)
    out = with_generic_header(file_bytes)
    check_size(out)
    return out


def resolve_no_header(file_bytes: bytes, no_header: bool | None) -> tuple[bool, int]:
    """Whether to read a CSV as having no header row, and the guess: the
    header row's number, 1 (the first row) or 0 (none). ``no_header`` None
    takes the guess, so a first row of only numbers is kept as data (#434)."""
    guess = header_guess(file_bytes)
    return (guess == 0 if no_header is None else bool(no_header)), guess


def default_name(filename: str | None) -> str:
    """A dataset's name from its file when none is given: "pump_test.csv" →
    "pump_test" (the extension adds nothing once it's a dataset)."""
    base = (filename or "").strip()
    stem = re.sub(r"\.(csv|tsv|txt|xlsx|xlsm|xls)$", "", base, flags=re.IGNORECASE).strip()
    return stem or base or "dataset"


# ---- The measurements part ---------------------------------------------------------

def check_dataset_size(primary: bytes, measurements: bytes | None) -> None:
    """Refuse two tables that together don't fit one dataset document
    (``MAX_DATASET_BYTES``, well under Mongo's 16 MB), in words."""
    from backend import config

    n_life = len(primary)
    n_meas = len(measurements or b"")
    if n_life + n_meas > config.MAX_DATASET_BYTES:
        mb = 1024 * 1024
        raise FitError(
            f"Together, the life data ({n_life / mb:.1f} MB) and the measurements ({n_meas / mb:.1f} MB) are "
            f"too large for one dataset. The limit is {config.MAX_DATASET_BYTES / mb:.0f} MB: trim unused "
            "columns, or thin the readings (every other one, say)."
        )


def build_part(csv_bytes: bytes, no_header: bool = False) -> DatasetPart:
    """A dataset part (a table stored as the dataset's own is) from CSV
    bytes: size-checked, parsed once for its columns and row count."""
    check_size(csv_bytes)
    if no_header:
        csv_bytes = apply_generic_header(csv_bytes)
    df = read_dataframe(csv_bytes)
    return DatasetPart(
        checksum=storage.checksum(csv_bytes),
        n_rows=int(df.shape[0]),
        columns=[{"name": str(c), "dtype": str(df[c].dtype)} for c in df.columns],
        data=csv_bytes,
    )
