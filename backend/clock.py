"""The server's "now" — the single definition.

:func:`utc_now` is the moment as an aware UTC datetime: what a saved thing's
``created_at`` and ``updated_at`` hold, and what expiry times are compared
with. Modules import it under their own short name (``_now``), so a test can
still replace one module's clock without moving anyone else's.

It is the server's clock, not a workspace's day: "today" for a maintenance
workspace is ``Maintenance.today()`` (its time zone, ``services/time_zones``).
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    """The current moment, timezone-aware, in UTC."""
    return datetime.now(timezone.utc)
