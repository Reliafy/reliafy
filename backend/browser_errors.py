"""A crash in someone's browser, as the logs may hold it.

The browser sends the error's message, its stack and the page's address. Any of
them can quote what was on the page, so :func:`describe` keeps only what is
code: the error's type (JavaScript's own names), each frame's script, line,
column and function, and the first part of the address (``/models/...``, and
only when it's one of the app's own).
"""

from __future__ import annotations

import re
from typing import Any

_TYPES = ("TypeError", "ReferenceError", "RangeError", "SyntaxError", "EvalError", "URIError", "AggregateError",
          "InternalError", "AbortError", "NotAllowedError", "NotFoundError", "QuotaExceededError", "SecurityError",
          "NetworkError", "ChunkLoadError")
_TYPE = re.compile(r"^(?:Uncaught )?(" + "|".join(_TYPES) + r")\b")
# "at name (https://host/assets/File-hash.js:1:234)", "at https://…:1:234", "name@https://…:1:234"
_FRAME = re.compile(
    r"^\s*(?:at\s+)?(?:(?:async |new )?(?P<fn>[A-Za-z_$][\w$.]{0,60})\s*(?:\(|@))?"
    r"[^\s()]*/(?P<file>[A-Za-z0-9_.-]{1,80}\.(?:js|mjs|jsx))(?:\?[^\s:)]*)?:(?P<line>\d{1,7}):(?P<column>\d{1,8})\)?\s*$")
_MAX_FRAMES = 20
REF = re.compile(r"^E-[0-9A-HJKMNP-TV-Z]{5}$")
REQUEST_ID = re.compile(r"^[0-9a-f]{12}$")


def frames(stack: str) -> list[dict[str, Any]]:
    """The stack's frames, innermost last (as a Python traceback has them)."""
    out = []
    for text in str(stack or "").splitlines()[:200]:
        m = _FRAME.match(text[:500])
        if m:
            out.append({"file": m["file"], "line": int(m["line"]), "function": m["fn"] or "",
                        "column": int(m["column"])})
        if len(out) == _MAX_FRAMES:
            break
    return out[::-1]


def describe(message: str, stack: str, path: str, ref: str, request_id: str, roots: frozenset[str]) -> dict[str, Any]:
    """The log line's fields for one browser crash. ``roots``: the first parts
    of the app's own addresses."""
    kind = _TYPE.match(str(stack or "").strip()) or _TYPE.match(str(message or "").strip())
    first, _, rest = str(path or "").strip("/").partition("/")
    out: dict[str, Any] = {"error_type": kind.group(1) if kind else "Error", "traceback": frames(stack),
                           "where": "browser"}
    out["route"] = (f"/{first}" + ("/..." if rest else "")) if first in roots else "unmatched"
    if REF.match(str(ref or "")):
        out["error_id"] = ref
    if REQUEST_ID.match(str(request_id or "")):
        out["failed_request"] = request_id
    return out
