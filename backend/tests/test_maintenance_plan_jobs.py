"""What a change to the plan does to jobs already raised (plan_jobs.py): one not started takes it, one
started is left as it is with a note, and the author may choose the other for any of them."""

from datetime import date

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "user-plan-jobs"


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2027, 1, 4))
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "alex")
    m.signed_in_as = "Alex Moss"
    return m


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _visit(m):
    """A pump's monthly visit with three tasks, its job raised for 11 January; a fourth task on its own."""
    pump = m.create_position("Feed pump A")["id"]
    t = {name: m.create_task(pump, text, 1, unit="months")["id"] for name, text in (
        ("grease", "Grease bearings"), ("leaks", "Check for leaks"), ("guards", "Check the guards"))}
    alone = m.create_task(pump, "Vibration check", 2, unit="weeks", instructions="Drive end")["id"]
    visit = m.create_package("Monthly visit", position_id=pump, every=1, unit="months", anchor="2027-01-11",
                             tasks=[{"task_id": x} for x in t.values()])["id"]
    jobs = {w["title"]: w["id"] for w in m.generate(30)["work_orders"]}
    return {"pump": pump, "visit": visit, "alone": alone, "job": jobs["Monthly visit"],
            "own": jobs["Vibration check"], **t}


def _wo(m, wid):
    return m.s.node(ORG, wid)


def _lines(m, wid):
    return [x["name"] for x in _wo(m, wid)["lines"]]


def _changes(p):
    return [{"do": "tasks.retire", "args": {"task_id": p["guards"], "reason": "Guards replaced"}},
            {"do": "tasks.update", "args": {"task_id": p["grease"], "checklist": ["Wipe the nipple", "Two strokes"]}},
            {"ref": "n", "do": "tasks.create", "args": {"position_id": p["pump"], "name": "Clean the strainer",
                                                        "interval": 1, "unit": "months"}},
            {"do": "packages.add_task", "args": {"package_id": p["visit"], "task_id": "@n"}}]


def test_a_job_not_started_takes_the_change(m):
    p = _visit(m)
    d = m.open_draft("Second issue", _changes(p), reason="After the audit")
    [job] = m.preview_draft(d["id"])["jobs"]
    assert {k: job[k] for k in ("id", "started", "default", "choice", "cancel")} == {
        "id": p["job"], "started": None, "default": "update", "choice": "update", "cancel": False}
    assert [x["name"] for x in job["added"]] == ["Clean the strainer"]
    assert [(x["name"], x["reason"]) for x in job["removed"]] == [("Check the guards", "No longer in the plan: Guards replaced")]
    assert [(x["name"], x["what"]) for x in job["changed"]] == [("Grease bearings", ["steps"])]
    assert _lines(m, p["job"]) == ["Grease bearings", "Check for leaks", "Check the guards"]  # a preview writes nothing
    out = m.issue_draft(d["id"])
    assert out["result"]["jobs"] == [{"id": p["job"], "number": job["number"], "title": "Monthly visit", "did": "updated"}]
    wo = _wo(m, p["job"])
    assert _lines(m, p["job"]) == ["Grease bearings", "Check for leaks", "Clean the strainer"]
    texts = [c["text"] for c in wo["checklist"]]
    assert texts == ["Grease bearings", "Wipe the nipple", "Two strokes", "Check for leaks", "Clean the strainer"]
    [note] = wo["plan_changes"]
    assert note["by_name"] == "Alex Moss" and note["on"] == "2027-01-04" and not note["left"]
    assert note["draft"] == {"id": d["id"], "number": 1, "title": "Second issue"} and note["reason"] == "After the audit"
    assert note["added"] == ["Clean the strainer"] and note["removed"][0]["name"] == "Check the guards"
    assert wo["due"] == "2027-01-11"  # its date is the visit's: a change to the plan doesn't move it
    # The job can still be done, and doing it counts for the tasks on it, the new one too.
    for i in range(len(wo["checklist"])):
        m.check_item(p["job"], i, True)
    m.close_work_order(p["job"])
    done = {t["name"]: m.s.node(ORG, t["id"]).get("last_done") for t in m.s.nodes(ORG, "Task")}
    assert done["Clean the strainer"] == done["Grease bearings"] == "2027-01-04" and not done["Check the guards"]
    _same_after_rebuild(m)


def test_a_started_job_is_left_as_it_is_and_says_so(m):
    p = _visit(m)
    m.set_work_status(p["job"], "in_progress")
    before = _wo(m, p["job"])
    d = m.open_draft("Second issue", _changes(p))
    [job] = m.preview_draft(d["id"])["jobs"]
    assert (job["started"], job["default"], job["choice"]) == ("it's in progress", "leave", "leave")
    assert m.issue_draft(d["id"])["result"]["jobs"][0]["did"] == "left"
    after = _wo(m, p["job"])
    [note] = after.pop("plan_changes")
    assert note["left"] and note["added"] == ["Clean the strainer"]
    assert after == before  # nothing on it moved: it only carries the note
    _same_after_rebuild(m)


def test_a_ticked_line_or_booked_time_means_started(m):
    p = _visit(m)
    m.check_item(p["job"], 0, True)
    d = m.open_draft("Second issue", _changes(p))
    assert m.preview_draft(d["id"])["jobs"][0]["started"] == "1 line is ticked"
    m.log_labour(p["own"], 1, "Sam")
    d2 = m.open_draft("Words", [{"do": "tasks.update", "args": {"task_id": p["alone"], "instructions": "Both ends"}}])
    assert m.preview_draft(d2["id"])["jobs"][0]["started"] == "labour is recorded on it"


def test_the_author_may_choose_the_other_for_a_job(m):
    p = _visit(m)
    m.set_work_status(p["job"], "in_progress")
    d = m.open_draft("Second issue", _changes(p))
    m.check_item(p["job"], 0, True)  # Grease bearings is done
    m.edit_draft(d["id"], jobs={p["job"]: "update"})
    [job] = m.preview_draft(d["id"])["jobs"]
    assert job["choice"] == "update" and job["changed"] == []  # a line already answered stays as it was
    m.issue_draft(d["id"])
    assert _lines(m, p["job"]) == ["Grease bearings", "Check for leaks", "Clean the strainer"]
    assert _wo(m, p["job"])["checklist"][0]["done"]
    _same_after_rebuild(m)


def test_leaving_a_job_that_was_not_started(m):
    p = _visit(m)
    d = m.open_draft("Second issue", _changes(p))
    m.edit_draft(d["id"], jobs={p["job"]: "leave"})
    assert m.issue_draft(d["id"])["result"]["jobs"][0]["did"] == "left"
    assert _lines(m, p["job"]) == ["Grease bearings", "Check for leaks", "Check the guards"]


def test_a_choice_made_before_the_job_was_started_no_longer_counts(m):
    p = _visit(m)
    d = m.open_draft("Second issue", _changes(p))
    m.edit_draft(d["id"], jobs={p["job"]: "update"})
    m.set_work_status(p["job"], "in_progress")
    assert m.preview_draft(d["id"])["jobs"][0]["choice"] == "leave"
    m.edit_draft(d["id"], jobs={p["job"]: "update"})  # said again, knowing it's started
    assert m.preview_draft(d["id"])["jobs"][0]["choice"] == "update"
    m.edit_draft(d["id"], jobs={p["job"]: None})
    assert m.preview_draft(d["id"])["jobs"][0]["choice"] == "leave" and m.draft(d["id"])["jobs"] == {}
    for bad in ({p["job"]: "skip"}, ["x"]):
        with pytest.raises(Invalid):
            m.edit_draft(d["id"], jobs=bad)


def test_a_job_with_nothing_left_is_cancelled_with_the_reason(m):
    p = _visit(m)
    d = m.open_draft("No more vibration checks", [{"do": "tasks.retire", "args": {"task_id": p["alone"]}}])
    [job] = m.preview_draft(d["id"])["jobs"]
    assert job["id"] == p["own"] and job["cancel"] and job["removed"][0]["name"] == "Vibration check"
    assert m.issue_draft(d["id"])["result"]["jobs"][0]["did"] == "cancelled"
    wo = _wo(m, p["own"])
    assert wo["status"] == "cancelled" and wo["cancel_reason"] == "Plan changed: No more vibration checks"
    _same_after_rebuild(m)


def test_a_job_for_one_task_takes_its_new_words_unless_the_job_has_its_own(m):
    p = _visit(m)
    said = [{"do": "tasks.update", "args": {"task_id": p["alone"], "instructions": "Both ends", "trade": "Technician"}}]
    m.update_work_order(p["own"], trade="Fitter")  # changed on the job itself
    m.issue_draft(m.open_draft("Words", said)["id"])
    wo = _wo(m, p["own"])
    assert wo["trade"] == "Fitter" and wo["plan_changes"][0]["changed"] == [{"name": "Vibration check", "what": ["instructions"]}]
    assert wo["instructions"] == "Both ends"
    _same_after_rebuild(m)


def test_a_change_to_something_else_leaves_every_job_alone(m):
    p = _visit(m)
    other = m.create_position("Feed pump B")["id"]
    task = m.create_task(other, "Look over", 1, unit="months")["id"]
    d = m.open_draft("Other pump", [{"do": "tasks.update", "args": {"task_id": task, "interval": 2}}])
    assert m.preview_draft(d["id"])["jobs"] == []
    # And so does a new interval on a task whose job is already out: the job is for this time.
    d = m.open_draft("Longer", [{"do": "tasks.update", "args": {"task_id": p["alone"], "interval": 4}}])
    assert m.preview_draft(d["id"])["jobs"] == []


def test_taking_a_line_off_this_way_owes_nothing(m):
    p = _visit(m)
    d = m.open_draft("On its own", [{"do": "packages.remove_task", "args": {"package_id": p["visit"], "task_id": p["leaks"]}}])
    [job] = m.preview_draft(d["id"])["jobs"]
    assert job["removed"] == [{"task_id": p["leaks"], "name": "Check for leaks", "reason": "Taken out of Monthly visit"}]
    m.issue_draft(d["id"])
    task = m.s.node(ORG, p["leaks"])
    assert not task.get("owed_from") and not task.get("carried_overdue") and m._task_view(task)["next_due"] == "2027-02-04"
    _same_after_rebuild(m)
