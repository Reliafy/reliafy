"""The API's per-user request limit: a sliding window of 120 requests a
minute, shared by the ingest, public API, API tools and MCP endpoints.

In-memory (per instance) — a genuine abuse ceiling, not billing-grade
accounting. (Limits that must hold across instances are in
:mod:`backend.services.rate_limit`.)"""

from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import HTTPException

_RATE_LIMIT = 120  # requests / minute
_hits: dict[str, deque] = defaultdict(deque)


def _rate_check(uid: str) -> None:
    now = time.monotonic()
    window = _hits[uid]
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= _RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Rate limit exceeded — max 120 requests/minute.")
    window.append(now)
