"""Where every store query is a round trip, the Explorer's task table and its list of packages are read in
bulk: the same answers as asking row by row, in the same number of queries however many tasks there are."""

import pytest

from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), "org-table-reads", "planner")


def _line(m, site: str, name: str) -> str:
    """A line with a pump: tasks by date, by use and on an item, a failure mode, and a package with a layer."""
    line = m.create_position(name, location_id=site)["id"]
    pump = m.create_position(f"{name} pump", parent_id=line)["id"]
    leaks = m.add_failure_mode(pump, "Seal leaks")["id"]
    hours = m.add_point(pump, "Running hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 1000, on="2026-10-01")
    m.record_reading(hours, 1300, on="2026-12-01")
    grease = m.create_task(pump, "Grease bearings", 1, "months", trade="Fitter", failure_mode_ids=[leaks])["id"]
    align = m.create_task(pump, "Check alignment", 12, "months")["id"]
    m.create_task(pump, "Change the oil", 2000, "hours", last_done="2026-10-01")
    m.create_task(line, "Walk the line", 1, "weeks", source="statutory")
    top = m.create_package(f"{name} service", position_id=line, every=1, unit="months", tasks=[grease])["id"]
    m.create_package(f"{name} yearly", parent_id=top, every=12, unit="months", tasks=[align])
    return line


def test_the_task_table_takes_the_same_number_of_queries_whatever_its_size(m, monkeypatch):
    site = m.create_location("North Plant")["id"]
    first = _line(m, site, "Line A")
    reads = {"tasks": lambda: m.task_table(location_id=site), "one line": lambda: m.task_table(position_id=first, within=first),
             "packages": lambda: m.packages(location_id=site)}
    row_by_row = {k: read() for k, read in reads.items()}
    assert len(row_by_row["tasks"]["tasks"]) == 4 and len(row_by_row["packages"]["packages"]) == 2
    monkeypatch.setattr(m.s, "bulk_reads", True, raising=False)
    asked = []
    for name in ("node", "nodes", "out", "inn", "pairs", "edge", "edges_written"):
        def counted(*a, _real=getattr(m.s, name), **k):
            asked.append(1)
            return _real(*a, **k)

        monkeypatch.setattr(m.s, name, counted)
    assert {k: read() for k, read in reads.items()} == row_by_row
    counts = []
    for more in ("B", "CDEFGH"):
        for k in more:
            _line(m, site, f"Line {k}")
        for what in ("tasks", "packages"):
            reads[what]()  # what's kept until the graph changes (the RCM's index)
            asked.clear()
            counts.append((len(reads[what]()[what]), len(asked)))
    (few, a), (some, b), (many, c), (lots, d) = counts
    assert (few, some, many, lots) == (8, 4, 32, 16)
    assert (a, b) == (c, d) and max(a, b) < 60
