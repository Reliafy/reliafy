"""A file in a change that waits for approval: kept with it, packed, as the upload itself doesn't last.

A sheet of a few thousand rows packs to a fraction of its size, so it fits in the draft that holds the
change, which is one record of the log.
"""

from __future__ import annotations

import base64
import zlib

from backend.maintenance.core.errors import Invalid

#: The most a kept file comes to, in the record that holds it.
MAX_KEPT = 900_000


def packed(filename: str, data: bytes) -> dict:
    """A file as a kept change holds it: {file (its name), zlib or base64}."""
    small = zlib.compress(data, 9)
    how, kept = ("zlib", small) if len(small) < len(data) else ("base64", data)
    if len(kept) * 4 // 3 > MAX_KEPT:
        raise Invalid(f"This file is too big to wait for approval: packed, it's {len(kept) / 1e6:.1f} MB, and at most "
                      f"{MAX_KEPT * 3 // 4 / 1e6:.1f} MB can wait. Split it into smaller files and send each.")
    return {"file": filename, how: base64.b64encode(kept).decode()}


def is_packed(value) -> bool:
    return isinstance(value, dict) and set(value) in ({"file", "base64"}, {"file", "zlib"})


def unpacked(value: dict) -> tuple[str, bytes]:
    """(name, bytes) of a file as :func:`packed` kept it."""
    if "zlib" in value:
        return value["file"], zlib.decompress(base64.b64decode(value["zlib"]))
    return value["file"], base64.b64decode(value["base64"])
