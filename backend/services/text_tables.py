"""Reading a table that arrives as text (CSV, TSV, a paste) — the shared first steps.

* :func:`as_text` — an uploaded file's bytes as text.
* :func:`delimiter_of` — which character separates the columns of its header row.

What comes after (which row is the header, what the columns mean) belongs to
each importer.
"""

from __future__ import annotations

#: The separators a table may use, in the order a tie is settled: tab first.
DELIMITERS = "\t,;|"


def as_text(data: bytes) -> str:
    """CSV / TSV bytes as text (UTF-8, falling back to Latin-1 — Excel's
    "CSV" on Windows)."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def delimiter_of(header: str) -> str:
    """Tab, comma, semicolon or pipe: whichever the header row has most of
    (a tab when it has none of them, so check the count before trusting it)."""
    return max(DELIMITERS, key=lambda d: header.count(d))
