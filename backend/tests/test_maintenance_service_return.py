"""Back in service: each task's date is kept, carries on, or starts again. All synthetic data."""

import pytest

from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_visit_moves import _events, _same_after_rebuild, clock  # noqa: F401


@pytest.fixture()
def m(clock):  # noqa: F811
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-sr", "sam@example.org")


def _view(m, tid):
    return m._task_view(m._get(tid, "Task"))


def _out(m, clock, **more):  # noqa: F811
    """A monthly check done 23 Dec, due 23 Jan 2027; its pump out of service from 5 Jan, back 1 Jun."""
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "Check the coupling", 1, "months", last_done="2026-12-23", **more)["id"]
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-06-01")
    return pump, tid


def test_the_three_choices(m, clock):  # noqa: F811
    pump, tid = _out(m, clock)
    seen = m.service_return(pump)
    assert (seen["from"], seen["back"], seen["days"], seen["due_now"]) == ("2027-01-05", "2027-06-01", 147, 1)
    row = seen["tasks"][0]
    assert row["choices"] == {"keep": "2027-01-23", "carry_on": "2027-06-19", "restart": "2027-06-01"}
    assert row["only_keep"] is None and row["due_now"] is True
    assert not _events(m, "service.dates_set")  # a read


@pytest.mark.parametrize("choice, due, late", [(None, "2027-01-23", True), ("keep", "2027-01-23", True),
                                               ("carry_on", "2027-06-19", False), ("restart", "2027-06-01", False)])
def test_each_choice(m, clock, choice, due, late):  # noqa: F811
    pump, tid = _out(m, clock)
    out = m.return_to_service(pump, choice)
    assert _view(m, tid)["next_due"] == due and _view(m, tid)["overdue"] is late
    assert len(_events(m, "service.dates_set")) == (0 if due == "2027-01-23" else 1) == len(out["dates"])
    # Then it counts from when it's done, as always.
    m.set_last_done(tid, "2027-06-01")
    assert _view(m, tid)["next_due"] == "2027-07-01"
    _same_after_rebuild(m)


def test_law_and_use_keep_and_a_single_task_has_its_own_choice(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    motor = m.create_position("Motor", parent_id=pump)["id"]
    meter = m.add_point(pump, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-09-26")
    m.record_reading(meter, 1000, on="2027-01-04")
    law = m.create_task(pump, "Relief valve", 1, "months", last_done="2026-12-23", source="statutory",
                        reference="AS 1851")["id"]
    oil = m.create_task(pump, "Oil", 1200, "hours")["id"]
    m.set_last_done(oil, "2026-09-26", reading=0)
    a = m.create_task(motor, "Grease", 1, "months", last_done="2026-12-23")["id"]
    b = m.create_task(motor, "Rewind check", 1, "years", last_done="2026-12-23")["id"]
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-06-01")
    rows = {r["task_id"]: r for r in m.service_return(pump)["tasks"]}
    assert "law" in rows[law]["only_keep"] and rows[law]["law"] and "meter wasn't running" in rows[oil]["only_keep"]
    assert rows[b]["due_now"] is False and rows[b]["choices"]["carry_on"] == "2028-05-18"
    for tid in (law, oil):
        with pytest.raises(Invalid, match="keeps its date"):
            m.return_to_service(pump, tasks={tid: "carry_on"})
    with pytest.raises(Invalid, match="isn't on Pump 1"):
        m.return_to_service(pump, tasks={"nope": "keep"})
    with pytest.raises(Invalid, match="starts again"):
        m.return_to_service(pump, "whatever")
    assert m._get(pump, "Position")["out_of_service"]  # nothing written by a refusal
    m.return_to_service(pump, "carry_on", {a: "restart"})
    assert _view(m, law)["next_due"] == "2027-01-23" and _view(m, law)["overdue"]
    assert _view(m, a)["next_due"] == "2027-06-01" and _view(m, b)["next_due"] == "2028-05-18"
    assert {t["task_id"] for t in _events(m, "service.dates_set")[0]["payload"]["tasks"]} == {a, b}
    _same_after_rebuild(m)


def test_start_again_for_all_leaves_what_wasnt_due(m, clock):  # noqa: F811
    pump, tid = _out(m, clock)
    yearly = m.create_task(pump, "Yearly", 1, "years", last_done="2026-12-23")["id"]
    m.return_to_service(pump, "restart")
    assert _view(m, tid)["next_due"] == "2027-06-01" and _view(m, yearly)["next_due"] == "2027-12-23"


def test_an_open_job_moves_with_its_task(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "Check", 1, "months", last_done="2026-12-23")["id"]
    wo = m.generate(20)["work_orders"][0]
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-06-01")
    m.return_to_service(pump, "carry_on")
    now = m.work_order(wo["id"])
    assert now["due"] == "2027-06-19" and now["overdue"] is False and now["visit"]["original_due"] == "2027-01-23"
    assert _view(m, tid)["next_due"] == "2027-06-19"
    _same_after_rebuild(m)


def test_a_return_date_that_has_passed_is_the_day_it_came_back(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "Check", 1, "months", last_done="2026-12-23")["id"]
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild", until="2027-06-01")
    clock("2027-06-05")
    assert m.service_return(pump)["back"] == "2027-06-01"
    m.return_to_service(pump, "carry_on")
    assert _view(m, tid)["next_due"] == "2027-06-19"


def test_a_planned_outage_called_off_has_no_choices(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "Check", 1, "months", last_done="2026-12-23")["id"]
    m.take_out_of_service(pump, "Rebuild", start="2027-03-01")
    seen = m.service_return(pump)
    assert seen["back"] is None and seen["tasks"] == []
    m.return_to_service(pump)
    assert _view(m, tid)["next_due"] == "2027-01-23"


def test_pattern_tasks_carry_on_to_their_next_date(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "First Monday", 1, "months", rule={"kind": "monthly", "weekday": "Monday", "nth": 1})["id"]
    m.set_last_done(tid, "2027-01-04")
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-06-01")
    row = m.service_return(pump)["tasks"][0]
    assert row["choices"]["keep"] == "2027-02-01" and row["choices"]["carry_on"] == "2027-07-05"  # 28 Jun: next is 5 Jul


def test_packaged_tasks_go_on_the_next_visit_with_a_missed_turn(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    look = m.create_task(pump, "Look", 1, "months")["id"]
    third = m.create_task(pump, "Third", 3, "months")["id"]
    pid = m.create_package("Monthly", position_id=pump, every=1, unit="months", day=10, anchor="2026-11-10",
                           tasks=[look, {"task_id": third, "visit_rule": "nth", "every_nth": 3}])["id"]
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-03-01")
    rows = {r["task_id"]: r for r in m.service_return(pump)["tasks"]}
    assert rows[look]["package"]["id"] == pid and rows[look]["due"] == "2027-03-10"
    assert rows[third]["due"] == "2027-03-10" and "missed its turn on 10 Feb 2027" in rows[third]["only_keep"]
    m.return_to_service(pump)
    clock("2027-03-05")
    wo = m.generate(14)["work_orders"][0]
    assert {x["task_id"] for x in wo["lines"]} == {look, third}
    _same_after_rebuild(m)


def test_an_items_paused_days_arent_taken_off_twice(m, clock):  # noqa: F811
    """The item was in a store for part of the outage: its paused days are off its date already, so only
    the days it was fitted and out of service are added."""
    store = m.create_location("Store")["id"]
    pump = m.create_position("Pump 1")["id"]
    motor = m.create_item("Motor M1")["id"]
    m.fit(pump, item_id=motor, on="2026-12-23")
    stored = m.create_task(None, "Grease", 1, "months", item_id=motor, last_done="2026-12-23", while_stored="pause")["id"]
    running = m.create_task(None, "Turn", 1, "months", item_id=motor, last_done="2026-12-23")["id"]
    clock("2027-01-05")
    m.take_out_of_service(motor, "Rewind")
    clock("2027-01-15")
    m.remove(pump, on="2027-01-15")
    m.place_item(motor, store, on="2027-01-15")
    clock("2027-05-22")
    m.fit(pump, item_id=motor, on="2027-05-22")
    clock("2027-06-01")
    rows = {r["task_id"]: r for r in m.service_return(motor)["tasks"]}
    assert rows[running]["choices"] == {"keep": "2027-01-23", "carry_on": "2027-06-19", "restart": "2027-06-01"}
    assert rows[stored]["choices"] == {"keep": "2027-05-30", "carry_on": "2027-06-19", "restart": "2027-06-01"}
    m.return_to_service(motor, "carry_on")
    assert _view(m, stored)["next_due"] == _view(m, running)["next_due"] == "2027-06-19"
    _same_after_rebuild(m)


def test_a_deferred_visit_carries_on_from_its_new_date(m, clock):  # noqa: F811
    pump = m.create_position("Pump 1")["id"]
    tid = m.create_task(pump, "Check", 1, "months", last_done="2026-12-23")["id"]
    m.defer_visit(tid, "2027-01-30", "Parts")
    clock("2027-01-05")
    m.take_out_of_service(pump, "Rebuild")
    clock("2027-06-01")
    assert m.service_return(pump)["tasks"][0]["choices"]["carry_on"] == "2027-06-26"
    m.return_to_service(pump, "carry_on")
    assert _view(m, tid)["next_due"] == "2027-06-26"
    _same_after_rebuild(m)
