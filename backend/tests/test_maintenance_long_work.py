"""Working out a draft or a version of a large plan holds nobody up, and nothing written meanwhile is lost
(long_work.py): it's worked out with nothing locked, and again when something else was written first."""

import threading

import pytest

from backend.maintenance import plan_drafts, plan_jobs, plans
from backend.maintenance.core.errors import Changed
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.long_work import TRIES, when_settled
from backend.maintenance.store import GraphStore

ORG = "user-long-work"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "alex")


def _somebody_else(m, org=ORG):
    return Maintenance(m.s, org, "sam")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _pump(m):
    pump = m.create_position("Feed pump A")["id"]
    return {"pump": pump, "grease": m.create_task(pump, "Grease bearings", 3, unit="months")["id"],
            "check": m.create_task(pump, "Check for leaks", 1, unit="months")["id"]}


def _longer(p):
    return [{"do": "tasks.update", "args": {"task_id": p["grease"], "interval": 6}}]


def _meanwhile(monkeypatch, *does):
    """Each time a draft's effect on open jobs is worked out (after its conflicts were looked for, and before it's
    written) the next of these happens. Gives how many times it was worked out."""
    left, times, real = list(does), [], plan_jobs.jobs_touched

    def touched(*args, **kwargs):
        times.append(1)
        out = real(*args, **kwargs)
        if left:
            left.pop(0)()
        return out

    monkeypatch.setattr(plan_jobs, "jobs_touched", touched)
    return times


def _interval(m, task_id):
    return m.s.node(ORG, task_id)["interval"]


def test_other_people_can_write_while_a_draft_is_worked_out(m, monkeypatch):
    p = _pump(m)
    d = m.open_draft("Longer", _longer(p))
    working, go_on, out = threading.Event(), threading.Event(), {}

    def wait():
        working.set()
        assert go_on.wait(60)

    times = _meanwhile(monkeypatch, wait)
    issuing = threading.Thread(target=lambda: out.update(_somebody_else(m).issue_draft(d["id"])), daemon=True)
    issuing.start()
    assert working.wait(60)
    done = threading.Event()

    def others():
        _somebody_else(m, "user-next-door").create_position("Crusher")
        m.open_work_order(p["pump"], "Noise")
        assert m.task_table(position_id=p["pump"])["total"] == 2
        done.set()

    writing = threading.Thread(target=others, daemon=True)
    writing.start()
    got_through = done.wait(60)  # the draft is still being worked out
    waiting = issuing.is_alive() and not out
    go_on.set()
    issuing.join(60)
    writing.join(60)
    assert got_through and waiting and out["status"] == "issued"
    # Worked out again, on what was written here meanwhile (next door's change alone wouldn't have mattered).
    assert len(times) == 2 and _interval(m, p["grease"]) == 6 and [w["title"] for w in m.work_orders()] == ["Noise"]
    _same_after_rebuild(m)


def test_a_write_next_door_changes_nothing_here(m, monkeypatch):
    p = _pump(m)
    d = m.open_draft("Longer", _longer(p))
    times = _meanwhile(monkeypatch, lambda: _somebody_else(m, "user-next-door").create_position("Crusher"))
    assert m.issue_draft(d["id"])["status"] == "issued" and len(times) == 1


def test_a_write_that_lands_in_between_is_kept(m, monkeypatch):
    """Somebody raises a job for a task the draft takes out, just after it looked at the open jobs."""
    p = _pump(m)
    d = m.open_draft("Longer, and no more leak checks", [
        *_longer(p), {"do": "tasks.retire", "args": {"task_id": p["check"], "reason": "A sensor does it"}}])
    sam = _somebody_else(m)
    times = _meanwhile(monkeypatch, lambda: sam.open_work_order(p["pump"], "Leaks", task_id=p["check"], type="preventive"))
    out = m.issue_draft(d["id"])
    assert len(times) == 2 and _interval(m, p["grease"]) == 6
    # The job raised in between is one of those the change reached, not one left behind.
    [job] = out["result"]["jobs"]
    assert job["did"] == "cancelled" and m.s.node(ORG, job["id"])["status"] == "cancelled"
    _same_after_rebuild(m)


def test_the_same_thing_changed_in_between_is_never_written_over(m, monkeypatch):
    p = _pump(m)
    d = m.open_draft("Longer", _longer(p))
    sam = _somebody_else(m)
    _meanwhile(monkeypatch, lambda: sam.update_task(p["grease"], interval=4))
    count = m.s.event_count(ORG)
    with pytest.raises(Changed, match="Somebody has changed “Grease bearings”"):
        m.issue_draft(d["id"])
    assert _interval(m, p["grease"]) == 4 and m.s.event_count(ORG) == count + 1
    assert m.draft(d["id"])["status"] == "open"
    _same_after_rebuild(m)


def test_a_workspace_that_never_holds_still_is_said_so_and_nothing_is_written(m, monkeypatch):
    p = _pump(m)
    d = m.open_draft("Longer", _longer(p))
    sam = _somebody_else(m)
    note = [lambda i=i: sam.create_position(f"Part {i}") for i in range(TRIES)]
    times = _meanwhile(monkeypatch, *note)
    with pytest.raises(Changed, match="nothing was written"):
        m.issue_draft(d["id"])
    assert len(times) == TRIES and _interval(m, p["grease"]) == 3 and m.draft(d["id"])["status"] == "open"
    assert m.issue_draft(d["id"])["status"] == "issued"  # quiet again


def test_a_preview_never_takes_a_change_nobody_saw_as_its_starting_point(m, monkeypatch):
    p = _pump(m)
    d = m.open_draft("Longer", _longer(p))
    sam = _somebody_else(m)
    # Changed under each try: what's shown is of the last, and the draft still starts from what its author saw.
    times = _meanwhile(monkeypatch, *[lambda n=n: sam.update_task(p["grease"], interval=n) for n in (4, 5, 7)])
    m.preview_draft(d["id"])
    assert len(times) == TRIES
    with pytest.raises(Changed, match="Grease bearings"):
        m.issue_draft(d["id"])
    # Changed once: worked out again, and shown with the change in.
    _meanwhile(monkeypatch, lambda: sam.update_task(p["grease"], interval=8))
    [conflict] = m.preview_draft(d["id"])["conflicts"]
    assert conflict["fields"][0] == {"field": "interval", "then": 3, "now": 8, "draft": 6}
    assert m.issue_draft(d["id"])["status"] == "issued" and _interval(m, p["grease"]) == 6


def test_a_version_is_of_the_plan_at_one_moment(m, monkeypatch):
    p = _pump(m)
    plan = m.create_plan(p["pump"])
    sam, real, times = _somebody_else(m), plans.PlanOps._plan_summary, []

    def summary(self, node):
        out = real(self, node)
        times.append(1)
        if len(times) == 1:
            sam.update_task(p["grease"], interval=9)
        return out

    monkeypatch.setattr(plans.PlanOps, "_plan_summary", summary)
    assert m.mark_plan_version(plan["id"])["version"] == 1 and len(times) == 2
    assert m.compare_plan_versions(plan["id"], 1)["tasks"] == {"added": [], "removed": [], "changed": []}
    _same_after_rebuild(m)


def test_working_it_out_again_uses_the_same_numbers(m):
    numbers = plan_drafts._Numbers(m.s)
    first = [numbers.from_the_start()(ORG, "FailureReport"), numbers(ORG, "FailureReport"), numbers(ORG, "Other")]
    assert first == [1, 2, 1]
    assert [numbers.from_the_start()(ORG, "FailureReport"), numbers(ORG, "FailureReport"),
            numbers(ORG, "FailureReport")] == [1, 2, 3]
    assert m.s.next_number(ORG, "FailureReport") == 4


def test_an_error_met_half_way_through_somebody_elses_change_is_tried_again(m):
    tries = []

    def work_out():
        tries.append(1)
        if len(tries) == 1:
            _somebody_else(m).create_position("Part")
            raise KeyError("gone")
        return "worked"

    assert when_settled(m, work_out, str.upper) == "WORKED" and len(tries) == 2
    for err in (KeyError("a real one"), Invalid("no")):  # nothing written meanwhile: it's what it says
        tries.clear()

        def fails(err=err):
            tries.append(1)
            raise err

        with pytest.raises(type(err)):
            when_settled(m, fails, str.upper)
        assert len(tries) == 1
