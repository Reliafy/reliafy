"""The app's own wording in a message, and nothing anyone else put there.

A refusal ("Provide a CSV file or a dataset_id.") is the most useful thing a log
can say, but many quote data ("Column 'Pump 7' has no number in row 12"), so a
message can't be logged as it is. :func:`of` keeps the start of it for as long
as it's word for word a text written in the app's code, and stops where
anything was put in:

    "This model can't be tested: it needs its data, and a 3-parameter..."
    -> "This model can't be tested: it needs its data, and a ..."

Nothing typed or uploaded can get through: what's returned was in the code
before the person arrived.
"""

from __future__ import annotations

import sys
import threading
from types import CodeType
from typing import Any

_MIN, _MAX = 12, 400
_lock = threading.Lock()
_texts: frozenset[str] = frozenset()
_read: set[str] = set()


def _walk(code: CodeType, out: set[str]) -> None:
    for const in code.co_consts:
        if isinstance(const, CodeType):
            _walk(const, out)
        else:
            out.update(c for c in (const if isinstance(const, tuple) else (const,))
                       if isinstance(c, str) and _MIN <= len(c) <= _MAX and " " in c)


def _vocabulary() -> frozenset[str]:
    """Every text in the app's loaded modules (about 0.1 s, once; again only
    when more have been imported). Not the samples' made-up data, nor tests."""
    global _texts
    names = {n for n in list(sys.modules) if n.startswith(("backend.", "reliafy_"))
             and not n.startswith(("backend.tests", "backend.services.data.samples"))}
    with _lock:
        new = names - _read
        if new:
            found: set[str] = set()
            for name in new:
                loader: Any = getattr(sys.modules.get(name), "__loader__", None)
                try:
                    code = loader.get_code(name) if hasattr(loader, "get_code") else None
                except Exception:  # noqa: BLE001 - quiet: a module without readable code has no texts to give
                    code = None
                if code is not None:
                    _walk(code, found)
            _read.update(new)
            _texts = _texts | found
        return _texts


def of(message: object) -> str | None:
    """The start of ``message`` that is the app's own text, or None."""
    if not isinstance(message, str) or len(message) < _MIN:
        return None
    texts = _vocabulary()
    for end in range(min(len(message), _MAX), _MIN - 1, -1):
        if message[:end] in texts:
            return message if end == len(message) else f"{message[:end].rstrip()} ..."
    return None
