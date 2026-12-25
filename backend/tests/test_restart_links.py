"""Restarts (Dec 2026): one job makes other tasks and packages count again from its day.

The worked examples:

* an inspection every 6 months, due 23 Jun 2027, is due 1 Oct after an overhaul done on 1 Apr;
* a seal every 12 months on a yearly visit (23 Dec), replaced on a breakdown on 23 Nov 2027, is left
  off the 23 Dec 2027 visit. Its 12 months run out on 23 Nov 2028 and the next visit is 30 days later:
  it waits when the package's window allows it, else someone chooses, else it gets its own job;
* a compressor swapped at 10,400 h on a 500 h service that runs A, B, A, C: A at 10,900 h, B at
  11,400 h, A at 11,900 h, C at 12,400 h.
"""

from datetime import date, datetime, time, timezone

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 12, 23)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(clock.day, time(12), tzinfo=timezone.utc))
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-restarts", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m, type_):
    return [e["payload"] for e in m.s.log.since(0, 100_000) if e["type"] == type_]


def _view(m, tid):
    m._memo.clear()
    return m._task_view(m._get(tid, "Task"))


def _due(m, tid):
    return _view(m, tid)["next_due"]


# ---- a task is done ---------------------------------------------------------------------------

def _engine(m):
    top = m.create_position("Generator")["id"]
    engine = m.create_position("Engine", parent_id=top)["id"]
    m.fit(engine, new_item={"name": "Engine E1"}, on="2025-01-10")
    overhaul = m.create_task(engine, "Overhaul engine", 5, "years", last_done="2022-04-01")["id"]
    inspect = m.create_task(engine, "Inspect engine", 6, "months", last_done="2026-12-23")["id"]
    return {"top": top, "engine": engine, "overhaul": overhaul, "inspect": inspect}


def test_finishing_a_task_restarts_the_tasks_it_lists(m, today):
    x = _engine(m)
    out = m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    assert [(k["kind"], k["name"]) for k in out["links"]] == [("task", "Inspect engine")]
    assert out["words"] == "Finishing it restarts Inspect engine"
    assert _due(m, x["inspect"]) == "2027-06-23"
    today.set("2027-04-01")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    shown = m.close_preview(wo["id"], [{"kind": "repair"}])
    [row] = shown["restarted"]
    assert (row["name"], row["before"]["on"], row["after"]["on"]) == ("Inspect engine", "2027-06-23", "2027-10-01")
    assert m.s.node(m.org, wo["id"])["status"] == "open" and not _events(m, "schedule.restarted")  # only a preview
    done = m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert [r["name"] for r in done["restarts"]["restarted"]] == ["Inspect engine"]
    assert done["restarted"] == [{"kind": "task", "id": x["inspect"], "name": "Inspect engine"}]
    view = _view(m, x["inspect"])
    assert view["next_due"] == "2027-10-01"
    # Not recorded as done: its history says what restarted it.
    assert view["last_done"] == "2026-12-23"
    assert view["next"]["basis"] == "6 months after it was restarted"
    assert view["restart"]["words"] == f"Counted from 1 Apr 2027, restarted by job {wo['number']}, Overhaul engine"
    assert [h["words"] for h in m.task_restarts(x["inspect"])["history"]] == [
        f"Restarted 1 Apr 2027 by job {wo['number']}, Overhaul engine"]
    # Done since: it counts from that again.
    today.set("2027-09-20")
    own = m.open_work_order(None, None, task_id=x["inspect"], type="preventive")
    m.close_work_order(own["id"], [{"kind": "inspect", "finding": "ok"}])
    view = _view(m, x["inspect"])
    assert view["next_due"] == "2028-03-20" and view["restart"] is None
    _same_after_rebuild(m)


def test_one_step_only(m, today):
    """The overhaul restarts the inspection; the inspection's own links stay quiet."""
    x = _engine(m)
    oil = m.create_task(x["engine"], "Change oil", 3, "months", last_done="2026-12-23")["id"]
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    m.set_restart_links(x["inspect"], [{"kind": "task", "id": oil}])
    today.set("2027-02-01")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert _due(m, x["inspect"]) == "2027-08-01" and _due(m, oil) == "2027-03-23"
    assert len(_events(m, "schedule.restarted")) == 1


def test_only_a_task_really_done_restarts_anything(m, today):
    """A line not done, or done and found a problem, restarts nothing unless its links say so."""
    x = _engine(m)
    a, b, c = (m.create_task(x["engine"], n, 6, "months", last_done="2026-12-23")["id"] for n in ("A", "B", "C"))
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": a}])
    m.set_restart_links(x["inspect"], [{"kind": "task", "id": b}], on_problem=True)
    pkg = m.create_package("Yearly", position_id=x["engine"], every=1, unit="years", anchor="2027-04-01",
                           tasks=[x["overhaul"], x["inspect"]])
    today.set("2027-04-01")
    wo = m.raise_package_visit(pkg["id"])["work_order"]
    m.mark_line(wo["id"], x["overhaul"], "not_done", reason="No crane")
    m.mark_line(wo["id"], x["inspect"], "problem", finding={"kind": "inspect", "finding": "degraded"})
    shown = m.close_preview(wo["id"])
    assert [r["name"] for r in shown["restarted"]] == ["B"]
    assert shown["quiet"] == [{"task": {"id": x["overhaul"], "name": "Overhaul engine"}, "why": "not_done"}]
    m.close_work_order(wo["id"])
    assert (_due(m, a), _due(m, b), _due(m, c)) == ("2027-06-23", "2027-10-01", "2027-06-23")
    # A task's own job that found a problem doesn't either; on_not_done says a line not done does.
    m.set_restart_links(x["overhaul"], on_not_done=True)
    own = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    assert m.close_preview(own["id"], [{"kind": "inspect", "finding": "degraded"}])["restarted"] == []
    wo2 = m.raise_package_visit(pkg["id"])["work_order"]
    lines = [line["task_id"] for line in wo2["lines"]]
    if x["overhaul"] in lines:
        shown = m.close_preview(wo2["id"], (), None, [{"task_id": x["overhaul"], "reason": "Later"}])
        assert [r["name"] for r in shown["restarted"]] == ["A"]
    _same_after_rebuild(m)


def test_everything_on_the_asset(m, today):
    x = _engine(m)
    kept = m.create_task(x["engine"], "Statutory test", 1, "years", last_done="2026-12-23")["id"]
    m.set_task_on_replace(kept, "keep")
    belt = m.create_task(x["top"], "Check the belt", 1, "months")["id"]
    pkg = m.create_package("Belt round", position_id=x["top"], every=1, unit="months", tasks=[belt])
    out = m.set_restart_links(x["overhaul"], [], everything=True)
    assert out["words"] == "Finishing it restarts everything on Generator"
    today.set("2027-04-01")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    done = m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert sorted((r["kind"], r["name"]) for r in done["restarts"]["restarted"]) == [
        ("package", "Belt round"), ("task", "Inspect engine")]
    assert [k["name"] for k in done["restarts"]["kept"]] == ["Statutory test"]
    assert _due(m, x["inspect"]) == "2027-10-01" and _due(m, kept) == "2027-12-23"
    assert m.package(pkg["id"])["next_visit"] == "2027-05-01" and _due(m, belt) == "2027-05-01"
    assert _view(m, x["overhaul"])["last_done"] == "2027-04-01"  # the task done counts from its own doing
    _same_after_rebuild(m)


def test_a_task_restarts_a_package(m, today):
    x = _engine(m)
    a = m.create_task(x["top"], "Service", 3, "months")["id"]
    pkg = m.create_package("Quarterly service", position_id=x["top"], every=3, unit="months", tasks=[a])
    m.set_restart_links(x["overhaul"], [{"kind": "package", "id": pkg["id"]}])
    assert m.package(pkg["id"])["next_visit"] == "2026-12-23"
    today.set("2027-01-10")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    [row] = m.close_preview(wo["id"], [{"kind": "repair"}])["restarted"]
    assert row["after"]["on"] == "2027-04-10" and [v["on"] for v in row["coming"]][:3] == [
        "2027-04-10", "2027-07-10", "2027-10-10"]
    m.close_work_order(wo["id"], [{"kind": "repair"}])
    out = m.package(pkg["id"])
    assert out["next_visit"] == "2027-04-10" and out["restart"]["from"] == "2027-01-10"
    assert out["restarts"][0]["words"] == f"Restarted 10 Jan 2027 by job {wo['number']}, Overhaul engine"
    # Its start date set by hand later takes over.
    m.update_package(pkg["id"], anchor="2027-06-01")
    assert m.package(pkg["id"])["next_visit"] == "2027-06-01" and m.package(pkg["id"])["restart"] is None
    _same_after_rebuild(m)


def test_links_that_cant_be_set(m):
    x = _engine(m)
    a = m.create_task(x["engine"], "Service", 3, "months")["id"]
    pkg = m.create_package("Quarterly", position_id=x["engine"], every=3, unit="months", tasks=[x["overhaul"], a])
    with pytest.raises(Invalid, match="counts from when it's done already"):
        m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["overhaul"]}])
    with pytest.raises(Invalid, match="own visits"):
        m.set_restart_links(x["overhaul"], [{"kind": "package", "id": pkg["id"]}])
    with pytest.raises(Invalid, match="no task with id"):
        m.set_restart_links(x["overhaul"], [{"kind": "task", "id": "nope"}])
    with pytest.raises(Invalid, match="kind: task or package"):
        m.set_restart_links(x["overhaul"], [{"id": a}])
    yard = m.create_location("Yard")["id"]
    walk = m.create_task(None, "Walk the yard", 1, "weeks", location_id=yard)["id"]
    with pytest.raises(Invalid, match="no asset to restart"):
        m.set_restart_links(walk, everything=True)
    # Cleared: nothing listed again.
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": a}])
    assert m.set_restart_links(x["overhaul"], [])["links"] == []
    assert _view(m, x["overhaul"])["restarts_on_done"] is None
    _same_after_rebuild(m)


# ---- a component is replaced ------------------------------------------------------------------

def _seal(m, tolerance=None, on_replace="restart"):
    """A pump with a seal, its yearly change on a yearly visit every 23 Dec."""
    pump = m.create_position("Pump")["id"]
    seal = m.create_position("Seal", parent_id=pump)["id"]
    m.fit(pump, new_item={"name": "Pump P1"}, on="2025-12-23")
    m.fit(seal, new_item={"name": "Seal S1"}, on="2025-12-23")
    change = m.create_task(seal, "Replace seal", 12, "months", outcome="fixed_interval")["id"]
    check = m.create_task(pump, "Check pump", 12, "months")["id"]
    if on_replace:
        m.set_task_on_replace(change, on_replace)
    pkg = m.create_package("Yearly visit", position_id=pump, every=1, unit="years", anchor="2025-12-23",
                           tasks=[change, check], tolerance=tolerance)
    return {"pump": pump, "seal": seal, "change": change, "check": check, "pkg": pkg["id"]}


def _visit_done(m, today, x, day):
    today.set(day)
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    for i, line in enumerate(wo["checklist"]):
        m.check_item(wo["id"], i, True)
    return m.close_work_order(wo["id"])


def _breakdown(m, today, x, day="2027-11-23", **kw):
    today.set(day)
    wo = m.open_work_order(x["seal"], "Seal leaking", type="corrective")
    action = {"kind": "replace", "reason": "failure", "new_item": {"name": "Seal S2"}}
    return wo, action, m.close_preview(wo["id"], [action], **kw)


def _visits(m, x, n=2):
    m._memo.clear()
    return [(v["on"], x["change"] in v["task_ids"]) for v in m._package_next_visits(m._get(x["pkg"], "WorkPackage"), n)]


def test_a_replaced_seal_is_left_off_the_visit_a_month_later(m, today):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    assert _due(m, x["change"]) == "2027-12-23"
    wo, action, shown = _breakdown(m, today, x)
    [row] = [r for r in shown["restarted"] if r["id"] == x["change"]]
    assert row["before"]["on"] == "2027-12-23"
    visits = row["visits"]
    assert visits["limit"] == "2028-11-23" and visits["left_off"] == ["2027-12-23"]
    assert visits["before"]["on"] == "2027-12-23" and visits["after"]["on"] == "2028-12-23"
    assert visits["days_late"] == 30 and visits["window"] == 0 and visits["needs_choice"]
    # Nobody chose: a job of its own, so it never passes its limit.
    assert row["after"]["on"] == visits["own_job"] == "2028-11-23"
    done = m.close_work_order(wo["id"], [action])
    assert done["restarts"]["restarted"][0]["next"]["on"] == "2028-11-23"
    assert _visits(m, x) == [("2027-12-23", False), ("2028-12-23", False)]
    visit = _visit_done(m, today, x, "2027-12-23")
    assert [line["name"] for line in visit["lines"]] == ["Check pump"]
    # Its own job is raised when its limit comes.
    today.set("2028-11-01")
    raised = m.generate(30)["work_orders"]
    assert [(w["task"]["name"], w["due"]) for w in raised] == [("Replace seal", "2028-11-23")]
    today.set("2028-11-20")
    m.close_work_order(raised[0]["id"], [{"kind": "replace", "new_item": {"name": "Seal S3"}}])
    # Done on its own job, it counts from then: not on the December visit a month later either.
    assert _visits(m, x, 1) == [("2028-12-23", False)] and _due(m, x["change"]) == "2029-11-20"
    _same_after_rebuild(m)


def test_its_own_job_is_put_off_or_skipped_and_the_law_is_asked_about(m, today):
    x = _seal(m)
    m.update_task(x["change"], source="statutory", reference="AS 1851")
    _visit_done(m, today, x, "2026-12-23")
    wo, action, _ = _breakdown(m, today, x)
    m.close_work_order(wo["id"], [action])
    _visit_done(m, today, x, "2027-12-23")
    today.set("2028-11-10")
    seen = m.visit(x["change"])
    assert (seen["due"], [t["name"] for t in seen["law"]]) == ("2028-11-23", ["Replace seal"])
    for move in (lambda **k: m.defer_visit(x["change"], "2028-12-01", "No crane", **k),
                 lambda **k: m.skip_visit(x["change"], "Seal looks good", **k)):
        with pytest.raises(Invalid, match=r"law, regulation or standard requires this: Replace seal \(AS 1851\)"):
            move()
    m.defer_visit(x["change"], "2028-12-01", "No crane", legal_ok=True)
    assert _due(m, x["change"]) == "2028-12-01"
    assert _visits(m, x, 1) == [("2028-12-23", False)]
    m.put_visit_back(x["change"])
    m.skip_visit(x["change"], "Seal looks good", legal_ok=True)
    # Not on a job of its own any more: the visits have it again, from the next one.
    assert _due(m, x["change"]) == "2028-12-23" and _visits(m, x, 1) == [("2028-12-23", True)]
    _same_after_rebuild(m)


def test_a_window_of_30_days_lets_the_seal_wait(m, today):
    x = _seal(m, tolerance=30)
    _visit_done(m, today, x, "2026-12-23")
    wo, action, shown = _breakdown(m, today, x)
    [row] = [r for r in shown["restarted"] if r["id"] == x["change"]]
    assert not row["visits"]["needs_choice"] and row["after"]["on"] == "2028-12-23"
    m.close_work_order(wo["id"], [action])
    assert _due(m, x["change"]) == "2028-12-23"
    assert _visits(m, x) == [("2027-12-23", False), ("2028-12-23", True)]
    _visit_done(m, today, x, "2027-12-23")
    today.set("2028-11-24")
    assert not _view(m, x["change"])["overdue"] and m.generate(10)["work_orders"] == []
    # Done on that visit, it's back on every visit.
    visit = _visit_done(m, today, x, "2028-12-23")
    assert {line["name"] for line in visit["lines"]} == {"Check pump", "Replace seal"}
    assert _due(m, x["change"]) == "2029-12-23" and _view(m, x["change"])["restart"] is None
    _same_after_rebuild(m)


@pytest.mark.parametrize("choice, due, visits", [
    ("wait", "2028-12-23", [("2027-12-23", False), ("2028-12-23", True)]),
    ("visit", "2027-12-23", [("2027-12-23", True), ("2028-12-23", True)]),
    ("own_job", "2028-11-23", [("2027-12-23", False), ("2028-12-23", False)])])
def test_whoever_closes_the_job_chooses(m, today, choice, due, visits):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    pick = {"choices": {x["change"]: choice}}
    wo, action, shown = _breakdown(m, today, x, restarts=pick)
    [row] = [r for r in shown["restarted"] if r["id"] == x["change"]]
    assert row["after"]["on"] == due and row["visits"]["choice"] == choice
    m.close_work_order(wo["id"], [action], restarts=pick)
    assert _due(m, x["change"]) == due and _visits(m, x) == visits
    _same_after_rebuild(m)


def test_a_packaged_task_not_set_to_restart_keeps_its_visits(m, today):
    """No setting (or keep): the visit a month after the breakdown still does it, as it always has, and
    a replacement writes no new event."""
    for keep in (None, "keep"):
        x = _seal(m, on_replace=keep)
        _visit_done(m, today, x, "2026-12-23")
        wo, action, shown = _breakdown(m, today, x)
        assert shown["restarted"] == []
        out = m.close_work_order(wo["id"], [action])
        assert "restarts" not in out and "restarted" not in out
        assert _due(m, x["change"]) == "2027-12-23" and _visits(m, x) == [("2027-12-23", True), ("2028-12-23", True)]
        today.set("2026-12-23")
    assert not _events(m, "schedule.restarted")
    _same_after_rebuild(m)


def test_a_new_item_above_restarts_the_tasks_inside_it(m, today):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    bearing = m.create_task(x["seal"], "Look at the gland", 30, "days", last_done="2027-11-10")["id"]
    wo = m.open_work_order(x["pump"], "Pump replaced")
    shown = m.close_preview(wo["id"], [{"kind": "replace", "new_item": {"name": "Pump P2"}}])
    # The packaged seal change, and the task on its own that does it by itself.
    assert {(r["name"], r["after"]["on"]) for r in shown["restarted"]} == {
        ("Replace seal", "2028-11-23"), ("Look at the gland", "2027-12-23")}
    m.close_work_order(wo["id"], [{"kind": "replace", "new_item": {"name": "Pump P2"}}])
    assert _due(m, x["change"]) == "2028-11-23" and _due(m, bearing) == "2027-12-23"
    assert [e["id"] for e in _events(m, "schedule.restarted")] == [x["change"]]


def test_an_item_fitted_or_moved_without_a_job_restarts_them_too(m, today):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    m.remove(x["seal"], on="2027-11-23", reason="planned")
    m.fit(x["seal"], new_item={"name": "Seal S2"}, on="2027-11-23")
    assert _due(m, x["change"]) == "2028-11-23"
    assert m.task_restarts(x["change"])["history"][0]["words"] == "Restarted 23 Nov 2027 when Seal was replaced"
    spare = m.create_item("Seal S3")["id"]
    today.set("2027-12-01")
    m.remove(x["seal"], on="2027-12-01", reason="planned")
    m.move_item(spare, x["seal"], on="2027-12-01")
    assert _due(m, x["change"]) == "2028-12-01"
    _same_after_rebuild(m)


def test_a_package_whose_every_task_restarts_restarts_whole(m, today):
    x = _seal(m)
    m.set_task_on_replace(x["check"], "restart")
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    wo = m.open_work_order(x["pump"], "Pump replaced")
    done = m.close_work_order(wo["id"], [{"kind": "replace", "new_item": {"name": "Pump P2"}}])
    assert [(r["kind"], r["name"]) for r in done["restarts"]["restarted"]] == [("package", "Yearly visit")]
    assert _visits(m, x) == [("2028-11-23", True)]  # the one within its look-ahead
    _same_after_rebuild(m)


def test_every_second_visit_counts_on_from_the_visit_it_was_done_on(m, today):
    """A task on every 2nd monthly visit, restarted: done on the visit nearest its two months, then
    every 2nd visit after that one."""
    pump = m.create_position("Pump")["id"]
    a = m.create_task(pump, "Grease", 2, "months")["id"]
    b = m.create_task(pump, "Look", 1, "months")["id"]
    pkg = m.create_package("Monthly", position_id=pump, every=1, unit="months", anchor="2027-01-05", tolerance=7,
                           tasks=[{"task_id": a, "visit_rule": "nth", "every_nth": 2}, b])["id"]

    def on(n=5):
        m._memo.clear()
        return [v["on"][5:] for v in m._package_next_visits(m._get(pkg, "WorkPackage"), n) if a in v["task_ids"]]
    today.set("2027-01-02")
    assert on() == ["01-05", "03-05", "05-05"]
    m.restart_schedule("task", a, "Greased by the contractor", on="2027-01-02")
    assert on() == ["03-05", "05-05"]
    today.set("2027-02-06")
    m.restart_schedule("task", a, "Greased again", on="2027-02-06")
    assert on() == ["04-05", "06-05"]  # its two months are up on 6 Apr
    today.set("2027-04-05")
    wo = m.raise_package_visit(pkg)["work_order"]
    today.set("2027-04-06")
    m.cancel_work_order(wo["id"], "test")
    _same_after_rebuild(m)


# ---- "This also did" ----------------------------------------------------------------------------

def test_a_job_is_credited_with_the_planned_tasks_it_did(m, today):
    x = _engine(m)
    filt = m.create_position("Oil filter", parent_id=x["engine"])["id"]
    change = m.create_task(filt, "Change filter", 6, "months", last_done="2026-12-23")["id"]
    elsewhere = m.create_task(m.create_position("Other")["id"], "Not here", 6, "months")["id"]
    today.set("2027-03-01")
    wo = m.open_work_order(x["engine"], "Oil leak")
    shown = m.close_preview(wo["id"], [{"kind": "repair"}])
    # Its own position's tasks first, then what's inside, by date; never another asset's.
    assert [r["name"] for r in shown["also_did"]] == ["Overhaul engine", "Inspect engine", "Change filter"]
    assert shown["restarted"] == []
    pick = {"also_did": [change]}
    [row] = m.close_preview(wo["id"], [{"kind": "repair"}], restarts=pick)["restarted"]
    assert (row["how"], row["before"]["on"], row["after"]["on"]) == ("done", "2027-06-23", "2027-09-01")
    with pytest.raises(Invalid, match="isn't on Engine"):
        m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"also_did": [elsewhere]})
    done = m.close_work_order(wo["id"], [{"kind": "repair"}], restarts=pick)
    assert done["also_did"] == [{"kind": "task", "id": change, "name": "Change filter"}]
    view = _view(m, change)
    assert view["last_done"] == "2027-03-01" and view["next_due"] == "2027-09-01"  # recorded as done
    assert m.task_restarts(change)["history"][0]["words"] == f"Done 1 Mar 2027 with job {wo['number']}, Oil leak"
    [event] = _events(m, "task.credited")
    assert event["by"] == "tester" and event["work_order_id"] == wo["id"]
    _same_after_rebuild(m)


def test_a_packaged_task_credited_is_left_off_the_next_visit(m, today):
    x = _seal(m, on_replace=None)  # credited whatever its replacement setting is
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    wo = m.open_work_order(x["pump"], "Pump noisy")
    m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"also_did": [x["check"]],
                                                                 "choices": {x["check"]: "wait"}})
    view = _view(m, x["check"])
    assert view["last_done"] == "2027-11-23" and view["next_due"] == "2028-12-23"
    assert view["restart"]["visits"]["left_off"] == ["2027-12-23"]
    visit = _visit_done(m, today, x, "2027-12-23")
    assert [line["name"] for line in visit["lines"]] == ["Replace seal"]
    _same_after_rebuild(m)


def test_a_credited_task_that_restarts_others_does(m, today):
    """It was really done, so what it lists restarts: still one step."""
    x = _engine(m)
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    today.set("2027-02-01")
    wo = m.open_work_order(x["engine"], "Breakdown")
    m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"also_did": [x["overhaul"]]})
    assert _due(m, x["inspect"]) == "2027-08-01"


def test_credits_that_cant_be_given(m, today):
    x = _engine(m)
    wo = m.open_work_order(None, None, task_id=x["inspect"], type="inspection")
    for ids, why in (([x["inspect"]], "on this job already"), (["nope"], "no live task")):
        with pytest.raises(Invalid, match=why):
            m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"also_did": ids})
    with pytest.raises(Invalid, match="wait, visit or own_job"):
        m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"choices": {x["overhaul"]: "later"}})
    today.set("2027-01-10")
    other = m.open_work_order(x["engine"], "Look")
    m.close_work_order(other["id"], [{"kind": "repair"}], restarts={"also_did": [x["inspect"]]})
    third = m.open_work_order(x["engine"], "Look again")
    with pytest.raises(Invalid, match="recorded as done on 10 Jan 2027 already"):
        m.close_work_order(third["id"], [{"kind": "repair"}], on="2027-01-10", restarts={"also_did": [x["inspect"]]})


# ---- tasks required by law -------------------------------------------------------------------------

KEPT = "Required by law: it keeps its dates until it's done."
NAMED = "Required by law. A restart doesn't record it as done."
PACKAGE_KEPT = "It has a task required by law, Pressure test: it keeps its dates until that is done."
PACKAGE_NAMED = "It has a task required by law, Pressure test. A restart doesn't record it as done."


def _vessel(m):
    """An engine with an air receiver's yearly certificate on its own, and a yearly package with a
    pressure test required by law in it, beside plain work."""
    x = _engine(m)
    cert = m.create_task(x["engine"], "Receiver certificate", 1, "years", source="statutory", reference="AS/NZS 3788",
                         last_done="2026-12-23")["id"]
    test = m.create_task(x["engine"], "Pressure test", 1, "years", source="statutory")["id"]
    clean = m.create_task(x["engine"], "Clean the receiver", 1, "years")["id"]
    pkg = m.create_package("Receiver visit", position_id=x["engine"], every=1, unit="years", anchor="2027-06-30",
                           tasks=[test, clean])["id"]
    belt = m.create_task(x["top"], "Check the belt", 1, "months")["id"]
    plain = m.create_package("Belt round", position_id=x["top"], every=1, unit="months", tasks=[belt])["id"]
    return x | {"cert": cert, "test": test, "clean": clean, "pkg": pkg, "belt": belt, "plain": plain}


def _overhaul_done(m, today, x, day="2027-04-01", **kw):
    """The overhaul's job, previewed and closed: (its preview, what it restarted)."""
    today.set(day)
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    shown = m.close_preview(wo["id"], [{"kind": "repair"}], restarts=kw.get("restarts"))
    return shown, m.close_work_order(wo["id"], [{"kind": "repair"}], **kw)["restarts"]


def _laws(out):
    return {k["name"]: k["why"] for k in out["kept"] if k.get("by_law")}


def _notes(out):
    return {r["name"]: r["note"] for r in out["restarted"] if r.get("note")}


def test_everything_leaves_out_what_the_law_requires(m, today):
    x = _vessel(m)
    m.set_restart_links(x["overhaul"], everything=True)
    shown, out = _overhaul_done(m, today, x)
    for got in (shown, out):
        assert _laws(got) == {"Receiver certificate": KEPT, "Receiver visit": PACKAGE_KEPT}
        assert sorted(r["name"] for r in got["restarted"]) == ["Belt round", "Inspect engine"] and not _notes(got)
    assert _due(m, x["cert"]) == "2027-12-23" and m.package(x["pkg"])["next_visit"] == "2027-06-30"
    assert _due(m, x["test"]) == _due(m, x["clean"]) == "2027-06-30"  # the package's plain task stays with it
    assert _due(m, x["inspect"]) == "2027-10-01"
    _same_after_rebuild(m)


def test_a_package_with_a_layer_required_by_law_stays_whole(m, today):
    x = _engine(m)
    oil = m.create_task(x["engine"], "Change oil", 1, "months")["id"]
    guard = m.create_task(x["engine"], "Guard inspection", 1, "years", source="statutory")["id"]
    top = m.create_package("Monthly", position_id=x["engine"], every=1, unit="months", tasks=[oil])["id"]
    m.create_package("Yearly", parent_id=top, every=12, unit="months", tasks=[guard])
    m.set_restart_links(x["overhaul"], everything=True)
    _, out = _overhaul_done(m, today, x)
    assert _laws(out) == {"Monthly": PACKAGE_KEPT.replace("Pressure test", "Guard inspection")}
    # Each one is named, up to three.
    for name in ("Alarm test", "Brake test"):
        m.add_package_task(top, m.create_task(x["engine"], name, 1, "months", source="statutory")["id"])
    [row] = m.restart_schedule("package", top, None, dry_run=True)["restarted"]
    assert row["note"] == ("It has tasks required by law, Alarm test, Brake test and Guard inspection. A restart "
                           "doesn't record them as done.")
    assert [r["name"] for r in out["restarted"]] == ["Inspect engine"]


def test_everything_on_a_position_by_hand_leaves_them_out_too(m, today):
    x = _vessel(m)
    shown = m.restart_schedule("position", x["top"], None, dry_run=True)
    assert _laws(shown) == {"Receiver certificate": KEPT, "Receiver visit": PACKAGE_KEPT}
    out = m.restart_schedule("position", x["top"], "New set")
    assert _laws(out) == _laws(shown) and not _notes(out)
    assert _due(m, x["cert"]) == "2027-12-23" and m.package(x["pkg"])["next_visit"] == "2027-06-30"
    # An open job of one that's left out isn't offered, so it can't be cancelled on the way.
    job = m.open_work_order(None, None, task_id=x["cert"], type="inspection")
    assert m.restart_schedule("position", x["top"], None, dry_run=True)["open_jobs"] == []
    with pytest.raises(Invalid, match="Only an open job of something this restarts"):
        m.restart_schedule("position", x["top"], "New set", cancel=[{"work_order_id": job["id"]}])
    # Nothing else there: refused, saying why.
    shed = m.create_position("Shed")["id"]
    m.create_task(shed, "Fire check", 1, "years", source="statutory")
    with pytest.raises(Invalid, match="Fire check isn't restarted. Required by law: it keeps its dates"):
        m.restart_schedule("position", shed, "x")
    _same_after_rebuild(m)


def test_a_link_that_names_one_required_by_law_restarts_it_and_says_so(m, today):
    x = _vessel(m)
    got = m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["cert"]}, {"kind": "package", "id": x["pkg"]},
                                              {"kind": "task", "id": x["inspect"]}])
    # The same words where it's set: on the link, and beside each one that could be picked.
    assert {k["name"]: k.get("note") for k in got["links"]} == {
        "Receiver certificate": NAMED, "Receiver visit": PACKAGE_NAMED, "Inspect engine": None}
    assert {t["name"]: t["note"] for t in got["candidates"]["tasks"] if "note" in t} == {
        "Receiver certificate": NAMED, "Pressure test": NAMED}
    assert {p["name"]: p.get("note") for p in got["candidates"]["packages"]} == {
        "Receiver visit": PACKAGE_NAMED, "Belt round": None}
    shown, out = _overhaul_done(m, today, x)
    assert _notes(shown) == _notes(out) == {"Receiver certificate": NAMED, "Receiver visit": PACKAGE_NAMED}
    assert not _laws(out) and _due(m, x["cert"]) == "2028-04-01" and m.package(x["pkg"])["next_visit"] == "2028-04-01"
    assert _view(m, x["cert"])["last_done"] == "2026-12-23"  # restarted, not done
    _same_after_rebuild(m)


def test_one_required_by_law_restarted_by_hand_says_so(m, today):
    x = _vessel(m)
    today.set("2027-02-01")
    assert _notes(m.restart_schedule("task", x["cert"], None, dry_run=True)) == {"Receiver certificate": NAMED}
    assert _notes(m.restart_schedule("task", x["cert"], "New certificate date")) == {"Receiver certificate": NAMED}
    assert _notes(m.restart_schedule("package", x["pkg"], "Moved with the shutdown")) == {"Receiver visit": PACKAGE_NAMED}
    assert not _notes(m.restart_schedule("package", x["plain"], "Moved with the shutdown"))
    assert _due(m, x["cert"]) == "2028-02-01" and _view(m, x["cert"])["last_done"] == "2026-12-23"
    _same_after_rebuild(m)


def test_its_open_job_is_cancelled_only_when_ticked(m, today):
    x = _vessel(m)
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["cert"]}])
    today.set("2027-03-01")
    job = m.open_work_order(None, None, task_id=x["cert"], type="inspection", due="2027-12-23")
    shown, out = _overhaul_done(m, today, x)
    assert [j["number"] for j in shown["open_jobs"]] == [j["number"] for j in out["open_jobs"]] == [job["number"]]
    assert out["cancelled"] == [] and m.work_order(job["id"])["status"] == "open"
    out = m.restart_schedule("task", x["cert"], "New certificate date", on="2027-04-01")
    assert out["cancelled"] == [] and m.work_order(job["id"])["status"] == "open"
    out = m.restart_schedule("task", x["cert"], "New certificate date", on="2027-04-01",
                             cancel=[{"work_order_id": job["id"]}])
    assert [j["number"] for j in out["cancelled"]] == [job["number"]] and m.work_order(job["id"])["status"] == "cancelled"
    _same_after_rebuild(m)


def test_a_new_item_restarts_a_task_required_by_law_as_any_other(m, today):
    """A new vessel comes with its own certificate."""
    x = _seal(m)
    m.update_task(x["change"], source="statutory")
    m.update_task(x["check"], source="statutory")
    m.set_task_on_replace(x["check"], "restart")
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    wo = m.open_work_order(x["pump"], "Pump replaced")
    out = m.close_work_order(wo["id"], [{"kind": "replace", "new_item": {"name": "Pump P2"}}])["restarts"]
    assert [(r["kind"], r["name"]) for r in out["restarted"]] == [("package", "Yearly visit")]
    assert not _notes(out) and not _laws(out) and _visits(m, x) == [("2028-11-23", True)]
    _same_after_rebuild(m)


def test_one_required_by_law_that_the_job_did_counts_from_it(m, today):
    """"This also did" records it as done, and then nothing holds its package back."""
    x = _vessel(m)
    m.set_restart_links(x["overhaul"], everything=True)
    shown, out = _overhaul_done(m, today, x, restarts={"also_did": [x["cert"], x["test"]]})
    assert not _laws(shown) and not _laws(out) and not _notes(out)
    assert {r["name"]: r["how"] for r in out["restarted"]} == {
        "Receiver certificate": "done", "Pressure test": "done", "Inspect engine": "restarted",
        "Belt round": "restarted", "Receiver visit": "restarted"}
    assert _view(m, x["cert"])["last_done"] == _view(m, x["test"])["last_done"] == "2027-04-01"
    assert _due(m, x["cert"]) == "2028-04-01" and m.package(x["pkg"])["next_visit"] == "2028-04-01"
    _same_after_rebuild(m)


# ---- open jobs -------------------------------------------------------------------------------------

def test_an_open_job_of_a_restarted_task_is_offered_for_cancelling(m, today):
    x = _engine(m)
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    today.set("2027-06-01")
    open_job = m.open_work_order(None, None, task_id=x["inspect"], type="inspection", due="2027-06-23")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    shown = m.close_preview(wo["id"], [{"kind": "repair"}])
    assert [(j["number"], j["task_id"], j["started"]) for j in shown["open_jobs"]] == [(open_job["number"], None, False)]
    done = m.close_work_order(wo["id"], [{"kind": "repair"}],
                              restarts={"cancel": [{"work_order_id": open_job["id"]}]})
    assert done["restarts"]["open_jobs"] == [] and done["restarts"]["cancelled"][0]["number"] == open_job["number"]
    gone = m.work_order(open_job["id"])
    assert gone["status"] == "cancelled" and gone["cancel_reason"] == f"Restarted by job {wo['number']}, Overhaul engine"
    assert _due(m, x["inspect"]) == "2027-12-01"


def test_an_open_job_not_cancelled_stays_open(m, today):
    x = _engine(m)
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    today.set("2027-06-01")
    open_job = m.open_work_order(None, None, task_id=x["inspect"], type="inspection", due="2027-06-23")
    wo = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")
    unrelated = m.open_work_order(x["top"], "Paint it")
    with pytest.raises(Invalid, match="Only an open job of something this restarts"):
        m.close_work_order(wo["id"], [{"kind": "repair"}], restarts={"cancel": [{"work_order_id": unrelated["id"]}]})
    # The preview says where the inspection goes: it stays with its open job, and moves with that cancelled. One it
    # doesn't offer is passed over.
    def after(*cancel):
        shown = m.close_preview(wo["id"], [{"kind": "repair"}], restarts={"cancel": [{"work_order_id": j["id"]} for j in cancel]})
        assert shown["error"] is None and [j["number"] for j in shown["open_jobs"]] == [open_job["number"]]
        return [r["after"]["on"] for r in shown["restarted"]]
    assert after() == after(unrelated) == ["2027-06-23"] and after(open_job) == ["2027-12-01"]
    by_hand = [m.restart_schedule("task", x["inspect"], None, dry_run=True, cancel=[{"work_order_id": j["id"]}])
               for j in (unrelated, open_job)]
    assert [s["restarted"][0]["after"]["on"] for s in by_hand] == ["2027-06-23", "2027-12-01"]
    assert m.work_order(unrelated["id"])["status"] == m.work_order(open_job["id"])["status"] == "open"
    done = m.close_work_order(wo["id"], [{"kind": "repair"}])
    assert [j["number"] for j in done["restarts"]["open_jobs"]] == [open_job["number"]]
    assert m.work_order(open_job["id"])["status"] == "open" and _due(m, x["inspect"]) == "2027-06-23"


def test_its_line_is_taken_off_a_visit_with_other_work(m, today):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    today.set("2027-11-23")
    visit = m.raise_package_visit(x["pkg"])["work_order"]
    assert len(visit["lines"]) == 2
    wo, action, shown = _breakdown(m, today, x)
    [offer] = shown["open_jobs"]
    assert (offer["work_order_id"], offer["task_id"], offer["tasks"]) == (visit["id"], x["change"], ["Replace seal"])
    m.close_work_order(wo["id"], [action], restarts={"cancel": [{"work_order_id": visit["id"], "task_id": x["change"]}]})
    left = m.work_order(visit["id"])
    assert [line["name"] for line in left["lines"]] == ["Check pump"] and len(left["checklist"]) == 1
    why = f"Restarted by job {wo['number']}, Seal leaking"
    assert left["taken_off"] == [{"task_id": x["change"], "name": "Replace seal", "reason": why, "on": "2027-11-23",
                                  "by": "tester"}]
    assert "Seal leaking" in left["notes"]
    [said] = _events(m, "work_order.line_taken_off")
    assert said.pop("close_id")  # part of the job's close (close_events.py)
    assert said == {"id": visit["id"], **left["taken_off"][0]}
    view = _view(m, x["change"])
    assert view["next_due"] == "2028-11-23" and not m._owed(m._get(x["change"], "Task"))  # not owed: it was replaced
    m.check_item(visit["id"], 0, True)
    m.close_work_order(visit["id"], on="2027-11-23")
    _same_after_rebuild(m)


# ---- by hand -----------------------------------------------------------------------------------------

def _compressor(m, readings=((0, "2026-01-01"), (10_400, "2026-12-23"))):
    comp = m.create_position("Compressor")["id"]
    meter = m.add_point(comp, "Hours", kind="counter", unit="hours")["id"]
    for value, on in readings:
        m.record_reading(meter, value, on=on)
    a, b, c = (m.create_task(comp, n, hours, "hours")["id"] for n, hours in (("A", 500), ("B", 1000), ("C", 2000)))
    pkg = m.create_package("500 h service", position_id=comp, every=500, unit="hours", anchor_reading=0, tasks=[
        a, {"task_id": b, "visit_rule": "nth", "every_nth": 2}, {"task_id": c, "visit_rule": "nth", "every_nth": 4}])
    return {"pos": comp, "meter": meter, "A": a, "B": b, "C": c, "pkg": pkg["id"]}


def _hours(m, x, n=4):
    """[(hours, the longest task on that visit)]"""
    m._memo.clear()
    out = []
    for v in m._package_next_visits(m._get(x["pkg"], "WorkPackage"), n):
        out.append((v["hours"], next(k for k in "CBA" if x[k] in v["task_ids"])))
    return out


def test_a_package_by_hours_restarted_at_step_1(m):
    x = _compressor(m)
    steps = m.package_steps(x["pkg"])
    assert steps["length"] == 4 and [[t["name"] for t in s["tasks"]] for s in steps["steps"]] == [
        ["A"], ["A", "B"], ["A"], ["A", "B", "C"]]
    before = _hours(m, x)
    shown = m.restart_schedule("package", x["pkg"], "Compressor swapped", reading=10_400, dry_run=True)
    [row] = shown["restarted"]
    assert [v["hours"] for v in row["coming"]] == [10_900, 11_400, 11_900, 12_400]
    assert _hours(m, x) == before  # only a preview
    m.restart_schedule("package", x["pkg"], "Compressor swapped", reading=10_400)
    assert _hours(m, x) == [(10_900, "A"), (11_400, "B"), (11_900, "A"), (12_400, "C")]
    assert m.package(x["pkg"])["restarts"][0]["words"] == (
        "Restarted 23 Dec 2026 from 10,400 h by hand: Compressor swapped")
    assert _due(m, x["C"]) == m.package(x["pkg"])["next_visits"][3]["on"]
    _same_after_rebuild(m)


def test_a_package_by_hours_restarted_at_a_later_step(m, today):
    x = _compressor(m)
    m.restart_schedule("package", x["pkg"], "Last big service at 8,400 h", reading=10_400, step=4)
    assert _hours(m, x, 5) == [(10_900, "C"), (11_400, "A"), (11_900, "B"), (12_400, "A"), (12_900, "C")]
    today.set("2027-01-20")
    m.record_reading(x["meter"], 10_905, on="2027-01-20")
    wo = m.raise_package_visit(x["pkg"])["work_order"]
    assert {line["name"] for line in wo["lines"]} == {"A", "B", "C"}
    for i in range(len(wo["checklist"])):
        m.check_item(wo["id"], i, True)
    m.close_work_order(wo["id"])
    assert _hours(m, x, 2) == [(11_400, "A"), (11_900, "B")]
    with pytest.raises(Invalid, match="4 steps before its visits repeat"):
        m.restart_schedule("package", x["pkg"], "x", step=5)
    _same_after_rebuild(m)


def test_a_service_with_no_rate_restarts_in_hours(m):
    """No duty and one reading: its visits are known by their reading only, and so is a restart."""
    x = _compressor(m, readings=((10_400, "2026-12-23"),))
    m.set_task_on_replace(x["A"], "restart")
    m.restart_schedule("package", x["pkg"], "Swapped")
    assert [h for h, _ in _hours(m, x)] == [10_900, 11_400, 11_900, 12_400]
    _same_after_rebuild(m)


def test_a_calendar_package_restarted_at_a_step(m, today):
    pump = m.create_position("Pump")["id"]
    ids = {n: m.create_task(pump, n, k, "months")["id"] for n, k in (("A", 1), ("B", 2), ("C", 4))}
    pkg = m.create_package("Monthly", position_id=pump, every=1, unit="months", anchor="2026-12-01", tasks=[
        ids["A"], {"task_id": ids["B"], "visit_rule": "nth", "every_nth": 2},
        {"task_id": ids["C"], "visit_rule": "nth", "every_nth": 4}])["id"]

    def coming(n=4):
        m._memo.clear()
        return [(v["on"], next(k for k in "CBA" if ids[k] in v["task_ids"]))
                for v in m._package_next_visits(m._get(pkg, "WorkPackage"), n)]
    m.restart_schedule("package", pkg, "New pump", on="2026-12-20", step=3)
    assert coming() == [("2027-01-20", "A"), ("2027-02-20", "C"), ("2027-03-20", "A"), ("2027-04-20", "B")]
    # Counted from its last visit, the same steps.
    late = m.create_package("After each visit", position_id=pump, every=1, unit="months", timing="from_last_visit",
                            tasks=[(t := m.create_task(pump, "D", 1, "months")["id"]),
                                   {"task_id": (u := m.create_task(pump, "E", 2, "months")["id"]),
                                    "visit_rule": "nth", "every_nth": 2}])["id"]
    m.restart_schedule("package", late, "New pump", on="2026-12-10", step=2)
    out = [(v["on"], sorted(v["task_ids"]) == sorted([t, u])) for v in m.package(late)["next_visits"][:3]]
    assert out == [("2027-01-10", True), ("2027-02-10", False), ("2027-03-10", True)]
    today.set("2027-01-12")
    wo = m.raise_package_visit(late)["work_order"]
    assert wo["visit_number"] == 3 and len(wo["lines"]) == 2
    for i in range(2):
        m.check_item(wo["id"], i, True)
    m.close_work_order(wo["id"])
    assert [(v["on"], v["tasks"]) for v in m.package(late)["next_visits"][:2]] == [("2027-02-12", 1), ("2027-03-12", 2)]
    _same_after_rebuild(m)


def test_a_pattern_never_waits_longer_than_its_interval(m):
    """Every 3 months on the first Tuesday, restarted on 23 Dec 2026: the last first Tuesday within
    three months, 2 Mar 2027, then every three months."""
    pump = m.create_position("Pump")["id"]
    t = m.create_task(pump, "Test", 3, "months")["id"]
    pkg = m.create_package("Quarterly", position_id=pump, every=3, unit="months", weekday="Tuesday", nth=1,
                           anchor="2026-10-01", tasks=[t])["id"]
    m.restart_schedule("package", pkg, "New pump")
    assert [v["on"] for v in m.package(pkg)["next_visits"][:2]] == ["2027-03-02", "2027-06-01"]
    _same_after_rebuild(m)


def test_a_layered_package_restarts_at_step_1_with_its_layers(m):
    pump = m.create_position("Pump")["id"]
    a, b = (m.create_task(pump, n, k, "months")["id"] for n, k in (("A", 1), ("B", 3)))
    top = m.create_package("Monthly", position_id=pump, every=1, unit="months", anchor="2026-12-01", tasks=[a])["id"]
    layer = m.create_package("Quarterly", parent_id=top, every=3, unit="months", anchor="2026-12-01", tasks=[b])["id"]
    with pytest.raises(Invalid, match="step 1"):
        m.restart_schedule("package", top, "x", step=2)
    with pytest.raises(Invalid, match="restart Monthly instead"):
        m.restart_schedule("package", layer, "x")
    m.restart_schedule("package", top, "New pump", on="2026-12-20")
    assert [(v["on"], b in v["task_ids"]) for v in m.package(top)["next_visits"][:4]] == [
        ("2027-01-20", False), ("2027-02-20", False), ("2027-03-20", True), ("2027-04-20", False)]
    _same_after_rebuild(m)


def test_a_task_by_hand_from_a_date_or_a_reading(m, today):
    x = _engine(m)
    m.restart_schedule("task", x["inspect"], "Rebuilt off site", on="2026-12-23", dry_run=False)
    m.restart_schedule("task", x["overhaul"], "Rebuilt off site", on="2026-12-01")
    assert _due(m, x["overhaul"]) == "2031-12-01"
    meter = m.add_point(x["engine"], "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 100, on="2026-12-01")
    m.record_reading(meter, 200, on="2026-12-21")
    oil = m.create_task(x["engine"], "Oil", 250, "hours")["id"]
    out = m.restart_schedule("task", oil, "Changed by the supplier", reading=150)
    assert out["from"] == "2026-12-11" and _view(m, oil)["limits"][0]["due_at_reading"] == 400
    with pytest.raises(Invalid, match="read 200 on 21 Dec 2026"):
        m.restart_schedule("task", oil, "x", on="2026-12-22", reading=150)
    with pytest.raises(Invalid, match="doesn't go by a counter"):
        m.restart_schedule("task", x["overhaul"], "x", reading=150)
    # A date set by hand after it stands, as ever.
    m.update_task(x["inspect"], start="2027-03-15")
    assert _due(m, x["inspect"]) == "2027-03-15"
    _same_after_rebuild(m)


def test_everything_on_a_position_by_hand(m, today):
    x = _compressor(m)
    motor = m.create_position("Motor", parent_id=x["pos"])["id"]
    grease = m.create_task(motor, "Grease", 3, "months", last_done="2026-10-01")["id"]
    late = m.create_task(motor, "Megger", 6, "months", last_done="2026-12-22")["id"]
    out = m.restart_schedule("position", x["pos"], "New compressor set", on="2026-12-20")
    assert sorted((r["kind"], r["name"]) for r in out["restarted"]) == [("package", "500 h service"), ("task", "Grease")]
    assert [(s["name"], "was done on 22 Dec 2026" in s["why"]) for s in out["skipped"]] == [("Megger", True)]
    assert _due(m, grease) == "2027-03-20" and _due(m, late) == "2027-06-22"
    with pytest.raises(Invalid, match="no planned tasks"):
        m.restart_schedule("position", m.create_position("Shed")["id"], "x")
    _same_after_rebuild(m)


def test_restarts_that_are_refused(m, today):
    x = _engine(m)
    with pytest.raises(Invalid, match="reason"):
        m.restart_schedule("task", x["inspect"], "")
    with pytest.raises(Invalid, match="today or an earlier day"):
        m.restart_schedule("task", x["inspect"], "x", on="2027-02-01")
    with pytest.raises(Invalid, match="was done on 23 Dec 2026"):
        m.restart_schedule("task", x["inspect"], "x", on="2026-11-01")
    with pytest.raises(Invalid, match="Only a package restarts at a step"):
        m.restart_schedule("task", x["inspect"], "x", step=2)
    with pytest.raises(Invalid, match="kind task, package or position"):
        m.restart_schedule("item", x["inspect"], "x")
    storm = m.create_task(x["engine"], "After a storm", None, None,
                          trigger={"kind": "event", "event_type": "storm"})["id"]
    with pytest.raises(Invalid, match="raised by an event"):
        m.restart_schedule("task", storm, "x")
    m.retire_task(x["inspect"], "x")
    with pytest.raises(Invalid, match="retired"):
        m.restart_schedule("task", x["inspect"], "x")
    x2 = _seal(m)
    _visit_done(m, today, x2, "2026-12-23")
    with pytest.raises(Invalid, match="last visit was finished on 23 Dec 2026"):
        m.restart_schedule("package", x2["pkg"], "x", on="2026-12-01")


def test_old_graphs_carry_nothing_new(m, today):
    x = _seal(m)
    _visit_done(m, today, x, "2026-12-23")
    for nid in (x["change"], x["pkg"]):
        assert not {"restart", "restarts", "credits", "restarts_on_done"} & set(m.s.node(m.org, nid))


# ---- copies --------------------------------------------------------------------------------------

def test_a_copy_takes_its_links_to_its_own_tasks(m):
    """A copied branch, and an item built from its design: each copy's links go to the copies."""
    x = _engine(m)
    outside = m.create_task(x["top"], "Check the belt", 1, "months")["id"]
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}, {"kind": "task", "id": outside}], on_problem=True)
    copy = m.copy_position(x["engine"], "Engine 2", x["top"])["id"]
    made = {t["name"]: t["id"] for t in m._tasks_on(copy)}
    links = m.task_restarts(made["Overhaul engine"])
    assert [k["id"] for k in links["links"]] == [made["Inspect engine"]] and links["on_problem"]
    assert m.task_restarts(made["Inspect engine"])["links"] == []
    product = m.create_product("Pump set", part_number="PS-1")
    big = m.create_task(product["id"], "Overhaul", 5, "years")["id"]
    small = m.create_task(product["id"], "Inspect", 6, "months")["id"]
    out = m.set_restart_links(big, [{"kind": "task", "id": small}])
    assert out["task"]["in_design"]
    with pytest.raises(Invalid, match="in a product's design"):
        m.restart_schedule("task", small, "Swapped")
    built = m.build_item(product["id"], "S1", dry_run=False)
    made = {t["name"]: t["id"] for t in m._tasks_on(built["top_position_id"])}
    assert [k["id"] for k in m.task_restarts(made["Overhaul"])["links"]] == [made["Inspect"]]
    _same_after_rebuild(m)
