"""The change dialog's "Next due" (task_impact.py) beside the package page's, when the package has a visit that
passed with no work order for it, one that's late, or a task left off one (visits_owed.py, visit_lateness.py).
All synthetic data."""

from backend.tests.test_maintenance_restart_owed import _close, _package, _pump, _row, _service, m, today  # noqa: F401


def _sides(m, task_id, **change):
    m._memo.clear()
    row = next(x for x in m.task_impact(task_id, change)["tasks"] if x["task"]["id"] == task_id)
    return row["before"], row["after"]


def _agree(m, x, name, before):
    """The dialog's day, the package page's row and the task's own page say the same; as does how many times
    it's to be done, by the visits the package page lists."""
    row, own = _row(m, x["pkg"], name), m._task_view(m.s.node(m.org, x[name], "Task"))["next"]
    assert before["next_due"] == own["on"]
    assert before.get("late", False) == own["overdue"] == row["overdue"]
    visits = [v for v in m._package_next_visits(m.s.node(m.org, x["pkg"], "WorkPackage"), 400)
              if x[name] in v["task_ids"] and v["on"] <= m.task_impact(x[name], {"interval": 3, "unit": "months"})["until"]]
    assert before["times"] == len(visits)
    return row


def test_a_visit_nobody_raised(m, today):
    x = _pump(m)
    today.set("2026-12-15")
    pkg = _package(m, x["pkg"])
    assert pkg["owed_visit"]["visit_on"] == "2026-09-01" and pkg["owed_visit"]["late"]
    before, after = _sides(m, x["Grease"], interval=3, unit="months")
    row = _agree(m, x, "Grease", before)
    assert before["next_due"] == row["next_due"] == "2026-09-01" and before["times"] == 13  # one job for the four
    # Still in the package after the change: that visit is still to do.
    assert (after["next_due"], after["late"]) == ("2026-09-01", True)


def test_a_visit_with_its_work_order_open_and_late(m, today):
    x = _pump(m)
    m.raise_package_visit(x["pkg"])
    today.set("2026-12-15")
    pkg = _package(m, x["pkg"])
    assert pkg["open_work_order"]["late"] and pkg["open_work_order"]["visits_missed"] == 4
    # The visits passed since are on that job, once: the next to come is January's.
    assert [v["on"] for v in pkg["next_visits"]][:3] == ["2026-09-01", "2027-01-01", "2027-02-01"]
    before, after = _sides(m, x["Grease"], interval=3, unit="months")
    row = _agree(m, x, "Grease", before)
    assert before["next_due"] == row["next_due"] == "2026-09-01" and before["times"] == 13 and after["late"]


def test_a_task_left_off_its_visit(m, today):
    x = _pump(m)
    _close(m, m.raise_package_visit(x["pkg"])["work_order"]["id"], not_done=[x["Grease"]])
    today.set("2026-09-15")
    before, _ = _sides(m, x["Grease"], interval=3, unit="months")
    row = _agree(m, x, "Grease", before)
    assert before["next_due"] == row["next_due"] == row["left_off"]["visit_on"] == "2026-09-01"
    # The other was done: its next is the next visit, and it isn't late.
    other, _ = _sides(m, x["Check guard"], interval=3, unit="months")
    _agree(m, x, "Check guard", other)
    assert other["next_due"] == "2026-10-01" and "late" not in other


def test_a_visit_from_before_a_restart(m, today):
    x = _pump(m)
    today.set("2026-12-15")
    m.restart_schedule("package", x["pkg"], "New pump", on="2026-12-10")
    before, after = _sides(m, x["Grease"], interval=3, unit="months")
    row = _agree(m, x, "Grease", before)
    assert before["next_due"] == row["next_due"] == after["next_due"] == _package(m, x["pkg"])["next_visit"]
    assert "late" not in before and before["next_due"] == "2027-01-10"


def test_a_service_by_hours(m, today):
    x = _service(m, today)
    for name in "ABC":
        before, _ = _sides(m, x[name], interval=4000, unit="hours")
        row, own = _row(m, x["pkg"], name), m._task_view(m.s.node(m.org, x[name], "Task"))["next"]
        assert (before["next_due"], before["next_at_reading"]) == (own["on"], own["at_reading"])
        assert before["next_due"] == row["next_due"]
