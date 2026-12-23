"""When a diagram's planned work falls, so the availability curve is read there too.

A replacement or a test that takes time is a short, deep dip in A(t): two pumps replaced at the
same age are out together for a few hours in a window of years. Evenly spaced times step over
nearly all of them (one of twenty showed, and looked like a fault), and the lowest availability
read off the curve missed them as well. A proof test is the same the other way up: the chance of
being down falls to nothing at each one, and evenly spaced times caught it at a different height
each time, as if the tests did less and less. :func:`planned_work` lists the diagram's tasks and
:func:`with_planned_times` adds each stop's edges to the curve's times. The Python download does
the same (``grid_times`` in its script, from the same constants).
"""

from __future__ import annotations

from typing import Optional

import numpy as np

from backend.services import rbd_maintenance as rm
from backend.services.rbd_analysis.common import AnalysisError

#: The stops read, earliest first. Past these, replacements by age have drifted apart anyway: each
#: failure restarts its unit's clock.
MAX_STOPS = 100
#: Where a stop is read, in its own length, from its start.
READ_AT = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0)
#: A test that takes no time is no dip, but the chance of a hidden failure falls at it and climbs
#: again after: it's read over this share of its interval, in the same steps as a stop's length.
TEST_READ = 0.02
#: Just before a stop, so its edge is upright.
JUST_BEFORE = 1.0 - 1e-9


def _takes(spec: dict) -> float:
    """How long a task takes on average: 0 for one that takes no time."""
    duration = spec.get("duration")
    if duration is None or isinstance(duration, str):
        return 0.0
    try:
        mean = float(duration if isinstance(duration, (int, float)) else duration.mean())
    except (TypeError, ValueError, NotImplementedError, AttributeError):
        return 0.0
    return mean if np.isfinite(mean) and mean > 0 else 0.0


def planned_work(graph: dict, node_states: Optional[dict] = None, resolve_model=None, instant: bool = True) -> list[tuple]:
    """``(first, every, takes)`` of each replacement that takes time and each test, on the diagram's
    clock (units with the same plan once). A replacement by age is next due one interval after the
    last one finished, and the first one sooner for a unit that has an age already. ``instant``: tests
    that take no time too, with the time after them to read (``TEST_READ``)."""
    out = set()
    for node in graph.get("nodes") or []:
        data = node.get("data") or {}
        if node.get("type") != "component" or not (data.get("preventive") or data.get("inspection")):
            continue
        try:
            for key, read in (("preventive", rm.preventive_spec), ("inspection", rm.inspection_spec)):
                spec = read(data, str(node.get("id")), resolve_model)
                if spec is None or spec.get("policy") == "condition":
                    continue  # an inspection on condition takes no time; its replacements fall any time
                takes = _takes(spec)
                every = rm.calendar_time(spec["interval"], rm.with_task_basis(data), key)
                if instant and not takes and every and key == "inspection":
                    takes = TEST_READ * every
                if not takes or not every:
                    continue
                first = every
                if spec.get("policy") == "age":
                    age = getattr((node_states or {}).get(node.get("id")), "age", None) or 0.0
                    first, every = max(0.0, every - float(age)), every + takes
                elif spec.get("offset"):
                    first = rm.calendar_time(spec["offset"], rm.with_task_basis(data), key) or every
                out.add((float(first), float(every), float(takes)))
        except (AnalysisError, TypeError, ValueError):
            continue  # an unset or bad task: the build reports it
    return sorted(out)


def with_planned_times(grid: np.ndarray, work: list[tuple], window: float) -> np.ndarray:
    """``grid`` with the times around each planned stop within the window."""
    stops = sorted({(first + k * every, takes) for first, every, takes in work
                    for k in range(MAX_STOPS) if first + k * every <= window})[:MAX_STOPS]
    if not stops:
        return grid
    near = [t for at, takes in stops for t in (at * JUST_BEFORE, *(at + f * takes for f in READ_AT))]
    return np.unique(np.concatenate([grid, [t for t in near if t <= window]]))
