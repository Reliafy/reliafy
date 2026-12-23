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


def test_applying_a_design_spreads_the_tasks_it_adds(m):
    root = m.create_product("P-200 pump", part_number="P-200", rev="B")["id"]
    seal = m.create_position("Seal", parent_id=root)["id"]
    for k in range(4):
        m.build_item(root, f"SN-{k}", dry_run=False, on="2026-01-05")
    service = m.create_task(seal, "Service", 3, "months")["id"]
    m.create_task(seal, "Oil", 500, "hours")
    new = m.create_position("Cooling jacket", parent_id=root)["id"]
    flush = m.create_task(new, "Flush", 1, "months")["id"]
    with pytest.raises(Invalid, match="date to spread from"):
        m.apply_design(root, dry_run=False, spread_from="soon")
    dry = m.apply_design(root, spread_from="2027-02-01")
    assert dry["dry_run"] and not _events(m, "task.rescheduled")
    out = m.apply_design(root, dry_run=False, spread_from="2027-02-01")

    def rows(view):  # what the dry run said is what was done
        return sorted((r["name"], r["serial"], r["first"]) for r in view["spread"])

    assert rows(dry) == rows(out) and [r[2] for r in rows(out) if r[0] == "Service"] == FOUR

    def firsts(design_task):
        found = [t for t in m.s.nodes(m.org, "Task") if (t.get("from_design") or {}).get("task_id") == design_task]
        return sorted(m._task_view(t)["next_due"] for t in found)

    assert firsts(service) == FOUR and firsts(flush)[:2] == ["2027-02-01", "2027-02-09"]
    assert len(out["spread"]) == 8
    _same_after_rebuild(m)
    m.undo_apply(out["apply_id"])


def test_applying_a_design_as_before_starts_every_task_today(m):
    root = m.create_product("P-200 pump", part_number="P-200", rev="B")["id"]
    seal = m.create_position("Seal", parent_id=root)["id"]
    for k in range(2):
        m.build_item(root, f"SN-{k}", dry_run=False, on="2026-01-05")
    m.create_task(seal, "Service", 3, "months")
    out = m.apply_design(root, dry_run=False)
    assert "spread" not in out and not _events(m, "task.rescheduled")
