"""Numbers as results carry them — the single definition.

A result is JSON, and JSON has no NaN or infinity. :func:`finite_or_none` is
the one way a value becomes a number a result can hold: a float, or ``None``
when there is no finite number to show. Import it (under the module's own
short name where one is in use) rather than writing it out again.
"""

from __future__ import annotations

import math
from typing import Optional


def finite_or_none(v) -> Optional[float]:
    """``v`` as a float, or None when it isn't a finite number.

    None for anything ``float()`` refuses with a TypeError or ValueError (None,
    "", "abc", a list, an array with more than one value, a Python complex
    number) and for NaN and both infinities. Anything ``float()`` takes is
    taken: a bool, a numeric string, a Decimal, a NumPy scalar. An integer too
    large for a float raises OverflowError, as ``float()`` does."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None
