"""Spreading first dates: the same work on several assets, begun evenly across its interval. All
synthetic data."""

import pytest

from backend.maintenance.first_dates import spread_dates
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_visit_moves import _events, _same_after_rebuild, clock  # noqa: F401

FOUR = ["2027-02-01", "2027-02-24", "2027-03-19", "2027-04-10"]


@pytest.fixture()
def m(clock):  # noqa: F811
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-fd", "sam@example.org")


def test_four_pumps_three_monthly():
    assert spread_dates("2027-02-01", 3, "months", 4) == FOUR
    assert spread_dates("2027-02-01", 1, "weeks", 7)[-1] == "2027-02-07"


def test_tasks_on_several_pumps(m, clock):  # noqa: F811
    ids = []
    for k in range(4):
        pump = m.create_position(f"Pump {k + 1}")["id"]
        ids += [m.create_task(pump, "Service", 3, "months")["id"], m.create_task(pump, "Look", 1, "months")["id"]]
    dry = m.spread_first_dates(ids, "2027-02-01")
    assert dry["dry_run"] and not _events(m, "task.rescheduled")
    out = m.spread_first_dates(ids, "2027-02-01", dry_run=False)
    assert out["dates"] == dry["dates"]
    assert [r["first"] for r in out["dates"][::2]] == FOUR and out["dates"][2]["on"]["name"] == "Pump 2"
    assert [r["first"] for r in out["dates"][1::2]] == ["2027-02-01", "2027-02-09", "2027-02-16", "2027-02-24"]
    assert [m._task_view(m._get(i, "Task"))["next_due"] for i in ids[::2]] == FOUR
    # Each then goes every 3 months from its own date.
    clock("2027-02-24")
    m.set_last_done(ids[2], "2027-02-24")
    assert m._task_view(m._get(ids[2], "Task"))["next_due"] == "2027-05-24"
    _same_after_rebuild(m)


def test_packages_on_several_pumps(m):
    ids = []
    for k in range(4):
        pump = m.create_position(f"Pump {k + 1}")["id"]
        task = m.create_task(pump, "Service", 3, "months")["id"]
        ids.append(m.create_package(f"Service {k + 1}", position_id=pump, timing="from_last_visit", every=3,
                                    unit="months", tasks=[task])["id"])
    out = m.spread_first_dates(ids, "2027-02-01", dry_run=False)
    assert [r["first"] for r in out["dates"]] == FOUR and out["dates"][0]["kind"] == "package"
    assert [m.package(i)["next_visit"] for i in ids] == FOUR
    _same_after_rebuild(m)


def test_refusals(m):
    pump = m.create_position("Pump 1")["id"]
    other = m.create_position("Pump 2")["id"]
    a = m.create_task(pump, "A", 3, "months")["id"]
    b = m.create_task(other, "A", 3, "months")["id"]
    oil = m.create_task(pump, "Oil", 100, "hours")["id"]
    first = m.create_task(pump, "First Monday", 1, "months", rule={"kind": "monthly", "weekday": "Monday", "nth": 1})["id"]
    inside = m.create_task(pump, "In a round", 1, "months")["id"]
    pkg = m.create_package("Round", position_id=pump, every=1, unit="months", tasks=[inside])["id"]
    for ids, words in (([a], "two or more"), ([a, a], "two or more different"), ([a, oil], "by use"),
                       ([a, first], "by a pattern"), ([a, inside], "spread the packages"), ([a, pkg], "not both"),
                       ([a, "nope"], "no task or package")):
        with pytest.raises(Invalid, match=words):
            m.spread_first_dates(ids, "2027-02-01", dry_run=False)
    m.open_work_order(None, None, type="preventive", task_id=b, due="2027-02-01")
    with pytest.raises(Invalid, match="has a job open"):
        m.spread_first_dates([a, b], "2027-02-01", dry_run=False)
    assert not _events(m, "task.rescheduled")
