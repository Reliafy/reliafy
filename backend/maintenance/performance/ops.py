"""The two reads, as methods of ``Maintenance``. What they need is loaded when they're asked for: it reads through
modules that import the service."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any


class PerformanceOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: how maintenance went over a period."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def performance(self, start=None, end=None, position_id=None, location_id=None) -> dict:
        """The figures for a period (days, the last 12 months when not given) and an asset or a place: done on time,
        overdue, planned and unplanned work, repair time, downtime, availability and failures, cost, deferred and skipped, parts used, who did it; by month
        and by asset, each with how it's counted."""
        from backend.maintenance.performance import report

        return report.summary(self, start, end, position_id, location_id)

    def performance_rows(self, figure, start=None, end=None, position_id=None, location_id=None, **which) -> dict:
        """The jobs, visits, stops or parts behind a figure: all of it, one part (``part``), one month (``month``), one
        row of the table by asset (``asset_id``), one reason, part used or asset's failures and stops (``key``), or one person's (``person``); ``limit`` and ``offset`` page
        it. ``adds`` is what the whole list comes to: the figure."""
        from backend.maintenance.performance import report

        return report.listed(self, figure, start, end, position_id, location_id, **which)
