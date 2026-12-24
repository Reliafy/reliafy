"""Which requests change something, for a read-only account or install.

A read-only account (local accounts' ``read_only`` role), or an install an
extension has put in read-only mode, may sign in, look at everything and
export, but nothing that saves or runs an analysis. The app's reads are GETs;
almost every POST, PUT, PATCH and DELETE saves or computes. The few that do
neither (signing in and out, unlocking a share link, an export, the app's own
telemetry) are listed here so they keep working.
"""

from __future__ import annotations

import re

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

# Requests that change nothing a read-only person shouldn't: sign-in, sign-out,
# their own password; the organisation page (so an administrator can still
# manage people); unlocking a share link; downloads; first-party telemetry.
ALLOWED_PREFIXES = (
    "/api/auth/local/",
    "/api/org/",
    "/api/metrics/event",
    "/api/csp-report",
    "/api/client-error",
)
_ALLOWED_PATTERNS = (
    re.compile(r"^/api/public/[^/]+/unlock$"),
    re.compile(r"/export(\.py|\.csv|\.xlsx|/[a-z0-9_-]+)?$"),
)

# What a read-only account may still send though it changes something: its answer to a request for
# approval it was named in, and who answers for it while it's away. Who may answer is decided there
# (maintenance/approvals/people.py), not here. And a problem it reports, with its photos: the route
# holds it to that (routers/maintenance/work_requests.py).
_ACCOUNT_MAY = re.compile(r"^/api/maintenance/(approvals/([^/]+/answer|stand-ins(/[^/]+)?)"
                          r"|requests|requests/[^/]+/photos/[^/]+)$")

READ_ONLY_MESSAGE = (
    "Your account is read-only: you can view and export, but not save or run analyses. "
    "Ask your administrator if you need more."
)


def changes_something(method: str, path: str) -> bool:
    """True for a request a read-only account may not make."""
    if (method or "").upper() in SAFE_METHODS:
        return False
    path = path or ""
    if path.startswith(ALLOWED_PREFIXES):
        return False
    return not any(p.search(path) for p in _ALLOWED_PATTERNS)


def account_may(path: str) -> bool:
    """Whether a read-only account may make this request all the same. An install in read-only mode may not."""
    return bool(_ACCOUNT_MAY.match(path or ""))
