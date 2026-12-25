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


def utc_iso(value):
    """A stored moment as ISO text with its zone ("…+00:00").

    Mongo hands datetimes back naive, holding UTC. Sent as they are, with no
    zone, the app reads them as a wall-clock time already on the workspace's
    clock (``frontend/src/dates.js``), so a save before 10:00 in Brisbane
    shows the previous day. Naive values get UTC attached; aware ones are
    sent in UTC. Anything that isn't a datetime is passed through."""
    if not isinstance(value, datetime):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
