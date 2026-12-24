"""How maintenance is going, over a period, for everything or one asset or place (Dec 2026).

* ``facts.py``: the workspace's jobs, costs and stops, read in bulk, and what's in the part of it
  asked about;
* ``visits.py``: each planned visit against its own window, as the window was then;
* ``overdue.py``: what's late today, in the count Home, Orders and Assets show;
* ``rows.py``: the rows behind each figure (visits, jobs, stops, costs, parts);
* ``figures.py``: the figures, each a sum over its rows, and how each is counted in words;
* ``report.py``: the period and the place, the summary, and a figure's list (``ops.py``: both as methods);
* ``sheets.py``: the same as an Excel workbook.

Read-only: worked out from the graph, with no event of its own. A figure is never worked out apart
from its list, so the list always adds up to it.
"""



from backend.maintenance.performance.ops import PerformanceOps

__all__ = ["PerformanceOps"]
