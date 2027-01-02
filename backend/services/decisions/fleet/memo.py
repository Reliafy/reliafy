"""A small, thread-safe memo of forecasts keyed by their inputs.
"""

from __future__ import annotations

import copy
import threading
from collections import OrderedDict


class _Memo:
    """A small, thread-safe, least-recently-used memo of worked-out forecasts. Each caller
    gets its own copy, so changing a result never changes the memo."""

    def __init__(self, size: int):
        self._size = size
        self._rows: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get_or_compute(self, key: str, work, same=None):
        """``same``: an object the answer was worked out from (a live fit), held with the
        entry; a hit counts only for that very object."""
        with self._lock:
            hit = self._rows.get(key)
            if hit is not None and hit[0] is same:
                self._rows.move_to_end(key)
                return copy.deepcopy(hit[1])
        out = work()
        with self._lock:
            self._rows[key] = (same, copy.deepcopy(out))
            self._rows.move_to_end(key)
            while len(self._rows) > self._size:
                self._rows.popitem(last=False)
        return out

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()
