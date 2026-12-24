"""The plan's dates beside the other things that move a schedule: another task's job that restarts it, a job
that did it as well, a skipped or deferred visit before a restart, and an item's history brought in after
the plan. All synthetic data."""

import uuid

import pytest

from backend.maintenance import importer, sync
from backend.maintenance.mcp_tools import write_actions
from backend.maintenance.core.errors import Invalid
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_visit_moves import _same_after_rebuild, clock  # noqa: F401

CLOSE = [{"kind": "repair"}]


@pytest.fixture()
def m(clock):  # noqa: F811
    clock("2026-12-23")
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-joins", "sam@example.org")


def _due(m, tid):
    m._memo.clear()
    return m._task_view(m._get(tid, "Task"))["next_due"]


def _next(m, pkg, n=2):
    m._memo.clear()
    return [v["on"] for v in m._package_next_visits(m._get(pkg, "WorkPackage"), n)]


@pytest.fixture()
def x(m):
    """An engine whose overhaul restarts an inspection and a service, both on the plan's dates."""
    engine = m.create_position("Engine")["id"]
    m.fit(engine, new_item={"name": "Engine E1"}, on="2026-12-23")
    overhaul = m.create_task(engine, "Overhaul engine", 5, "years", last_done="2022-04-01")["id"]
    inspect = m.create_task(engine, "Inspect engine", 6, "months", last_done="2026-12-23", counts_from="plan")["id"]
    oil = m.create_task(engine, "Change oil", 3, "months")["id"]
    service = m.create_package("Service", position_id=engine, timing="fixed", every=3, unit="months",
                               anchor="2027-01-10", tasks=[oil])["id"]
    m.set_restart_links(overhaul, [{"kind": "task", "id": inspect}, {"kind": "package", "id": service}])
    return {"engine": engine, "overhaul": overhaul, "inspect": inspect, "oil": oil, "service": service}


# ---- an overhaul moves the plan's dates, whatever recorded it -----------------------------------

def _on_the_screen(m, x):
    m.close_work_order(m.open_work_order(None, None, "preventive", x["overhaul"])["id"], CLOSE)


def _from_a_phone(m, x):
    wo = m.open_work_order(None, None, "preventive", x["overhaul"])["id"]
    out = sync.push(m, {"ops": [{"op_id": str(uuid.uuid4()), "device_seq": 1, "command": "work_orders.close",
                                 "args": {"work_order_id": wo, "actions": CLOSE}, "device_time": "2027-04-01T09:00:00Z"}]})
    assert out["ops"][0]["status"] == "applied", out


def _by_an_agent(m, x):
    out = write_actions.run(m, write_actions.parse([
        {"do": "work_orders.open", "args": {"title": "Overhaul engine", "task_id": x["overhaul"], "type": "preventive"}, "ref": "job"},
        {"do": "work_orders.close", "args": {"work_order_id": "@job", "actions": CLOSE}}]))
    assert not out["failed"], out["failed"]["error"]


def _by_hand(m, x):
    m.restart_schedule("task", x["inspect"], "Overhauled by its maker")
    m.restart_schedule("package", x["service"], "Overhauled by its maker")


def _with_another_job(m, x):
    wo = m.open_work_order(x["engine"], "Oil leak")
    m.close_work_order(wo["id"], CLOSE, restarts={"also_did": [x["overhaul"]]})


@pytest.mark.parametrize("record", [_on_the_screen, _from_a_phone, _by_an_agent, _by_hand, _with_another_job])
def test_an_overhaul_moves_the_plans_dates_whatever_recorded_it(m, x, clock, record):  # noqa: F811
    assert _due(m, x["inspect"]) == "2027-06-23" and _next(m, x["service"]) == ["2027-01-10", "2027-04-10"]
    clock("2027-04-01")
    record(m, x)
    assert _due(m, x["inspect"]) == "2027-10-01"
    assert _next(m, x["service"]) == ["2027-07-01", "2027-10-01"]
    # Still the plan's dates, from the overhaul on: done late, the next one is on its date.
    clock("2027-10-20")
    m.close_work_order(m.open_work_order(None, None, "preventive", x["inspect"])["id"], CLOSE)
    assert _due(m, x["inspect"]) == "2028-04-01"
    _same_after_rebuild(m)


def test_a_new_item_from_a_sheet_moves_the_plans_dates_of_a_task_set_to_restart(m, x, clock):  # noqa: F811
    m.set_task_on_replace(x["inspect"], "restart")
    m.set_task_on_replace(x["oil"], "restart")
    clock("2027-04-10")
    importer.run(m, [{"position": "Engine", "item": "Engine E1", "fitted": "2026-12-23", "removed": "2027-04-01"},
                     {"position": "Engine", "item": "Engine E2", "fitted": "2027-04-01"}])
    assert _due(m, x["inspect"]) == "2027-10-01" and _due(m, x["oil"]) == "2027-07-01"
    _same_after_rebuild(m)


# ---- a job that did it as well ------------------------------------------------------------------

@pytest.mark.parametrize("day, after", [
    ("2027-06-01", "2027-12-23"),   # three weeks before its date: that visit's work
    ("2027-02-01", "2027-06-23"),   # nearly five months before: something else, and the date stands
    ("2027-07-20", "2027-12-23")])  # after it
def test_done_with_another_job_counts_as_on_its_own(m, x, clock, day, after):  # noqa: F811
    clock(day)
    wo = m.open_work_order(x["engine"], "Oil leak")
    [row] = m.close_preview(wo["id"], CLOSE, restarts={"also_did": [x["inspect"]]})["restarted"]
    done = m.close_work_order(wo["id"], CLOSE, restarts={"also_did": [x["inspect"]]})
    assert row["after"]["on"] == done["restarts"]["restarted"][0]["next"]["on"] == _due(m, x["inspect"]) == after
    _same_after_rebuild(m)


def test_a_task_required_by_law_that_a_job_did_as_well_says_its_next_is_late(m, x, clock):  # noqa: F811
    """As its own job does when it's closed: the date, and the choice to count from the day it was done."""
    m.update_task(x["inspect"], source="statutory", reference="AS 3788")
    clock("2027-06-01")
    wo = m.open_work_order(x["engine"], "Oil leak")["id"]
    did = {"also_did": [x["inspect"]]}
    assert m.close_preview(wo, CLOSE)["later"] == []  # not ticked: nothing to say
    shown = m.close_preview(wo, CLOSE, restarts=did)
    [later] = shown["later"]
    assert later == {"task_id": x["inspect"], "name": "Inspect engine", "package": None, "next_due": "2027-12-23",
                     "if_done": "2027-12-01", "text": "Next due 23 Dec 2027: 6 months and 22 days after it was done."}
    assert shown["restarted"][0]["after"]["on"] == "2027-12-23"
    own = m.open_work_order(None, None, "preventive", x["inspect"])["id"]
    assert m.after_closing(own)["later"] == [later]
    m.cancel_work_order(own, "Not needed")
    # Chosen: the preview and the close count from that day.
    instead = m.close_preview(wo, CLOSE, restarts=did, count_from_done=[x["inspect"]])
    assert (instead["restarted"][0]["after"]["on"], instead["later"]) == ("2027-12-01", [later])
    with pytest.raises(Invalid, match="or ones it also did"):
        m.close_work_order(wo, CLOSE, count_from_done=[x["inspect"]])
    m.close_work_order(wo, CLOSE, restarts=did, count_from_done=[x["inspect"]])
    assert _due(m, x["inspect"]) == "2027-12-01" and m.counts_from(m._get(x["inspect"], "Task"))["value"] == "done"
    _same_after_rebuild(m)


# ---- a skipped or deferred visit before a restart -------------------------------------------------

@pytest.mark.parametrize("counts", ["plan", "done"])
@pytest.mark.parametrize("move", ["skip", "defer"])
def test_a_visit_moved_before_a_restart_isnt_owed_after_it(m, x, clock, counts, move):  # noqa: F811
    m.set_task_counts_from(x["inspect"], counts)
    for target in (x["inspect"], x["service"]):
        if move == "skip":
            m.skip_visit(target, reason="Shut for the holidays")
        else:
            m.defer_visit(target, to="2027-07-20" if target == x["inspect"] else "2027-02-20", reason="Shut for the holidays")
    clock("2027-04-01")
    _on_the_screen(m, x)
    assert _due(m, x["inspect"]) == "2027-10-01"
    assert _next(m, x["service"]) == ["2027-07-01", "2027-10-01"]
    task, package = m.visit(x["inspect"]), m.visit(x["service"])
    for at in (task, package):
        assert not at.get("deferral") and not at.get("skipped"), at
    pkg = m.package(x["service"])
    assert not pkg.get("owed") and pkg["next_visit"] == "2027-07-01"
    _same_after_rebuild(m)


# ---- an item's history brought in after the plan ----------------------------------------------------

def test_old_history_leaves_the_plan_as_it_is(m, clock):  # noqa: F811
    """The plan is set up first, then years of what was fitted and done come in: no visit moves or is owed."""
    pump = m.create_position("Pump")["id"]
    tasks = {}
    for name, counts in (("Keeps", "plan"), ("Restarts", "plan")):
        tasks[name] = m.create_task(pump, name, 12, "months", last_done="2026-02-01", counts_from=counts)["id"]
    m.set_task_on_replace(tasks["Restarts"], "restart")
    packages = {}
    for timing in ("fixed", "from_last_visit"):
        ids = [m.create_task(pump, f"{timing} {x}", 12, "months")["id"] for x in ("alone", "beside")]
        m.set_task_on_replace(ids[0], "restart")
        packages[timing] = m.create_package(f"Yearly {timing}", position_id=pump, timing=timing, every=12, unit="months",
                                            anchor="2027-02-01", tasks=ids)["id"]
    whole = [m.create_task(pump, f"whole {x}", 12, "months")["id"] for x in "ab"]
    for tid in whole:
        m.set_task_on_replace(tid, "restart")
    packages["whole"] = m.create_package("Whole", position_id=pump, every=12, unit="months", anchor="2027-02-01",
                                         tasks=whole)["id"]

    def dates():
        return {t["name"]: _due(m, t["id"]) for t in m.s.nodes(m.org, "Task")}, \
            {k: (_next(m, p), bool(m.package(p).get("owed"))) for k, p in packages.items()}

    before = dates()
    assert set(before[0].values()) == {"2027-02-01"}
    importer.run(m, [{"position": "Pump", "item": "A", "serial": "1", "fitted": "2015-01-01", "removed": "2018-03-01",
                      "failed": "yes"},
                     {"position": "Pump", "item": "B", "serial": "2", "fitted": "2018-03-04"}])
    assert dates() == before
    importer.run(m, [{"position": "Pump", "title": "Yearly service", "closed": "2025-02-01"},
                     {"position": "Pump", "title": "Replace pump", "closed": "2026-06-05", "replaced": "yes",
                      "new serial": "3"}], kind="work_orders")
    assert dates() == before
    _same_after_rebuild(m)


# ---- out of a package ------------------------------------------------------------------------------

def _visit_done(m, clock, x, day):  # noqa: F811
    clock(day)
    wo = m.raise_package_visit(x["service"])["work_order"]["id"]
    m.mark_line(wo, x["oil"], "done")
    m.close_work_order(wo, CLOSE)


@pytest.mark.parametrize("leave", ["taken out", "retired"])
@pytest.mark.parametrize("timing, value, due", [("fixed", "plan", "2027-04-10"), ("from_last_visit", "done", "2027-04-14")])
def test_a_task_out_of_its_package_goes_on_counting_as_it_did(m, x, clock, timing, value, due, leave):  # noqa: F811
    m.update_package(x["service"], timing=timing)
    _visit_done(m, clock, x, "2027-01-14")
    if leave == "taken out":
        m.remove_package_task(x["service"], x["oil"])
    else:
        m.retire_package(x["service"])
    now = m.counts_from(m._get(x["oil"], "Task"))
    assert (now["value"], now["choice"], now["package"]) == (value, True, None)
    assert _due(m, x["oil"]) == due
    _same_after_rebuild(m)


def test_a_paused_package_still_says_what_its_tasks_count_from(m, x):
    m.pause_package(x["service"], "Shut", "2027-03-01")
    now = m.counts_from(m._get(x["oil"], "Task"))
    assert (now["value"], now["choice"], now["package"]["id"]) == ("plan", False, x["service"])


@pytest.mark.parametrize("timing", ["fixed", "from_last_visit"])
def test_a_task_out_of_a_restarted_package_keeps_the_restart(m, x, clock, timing):  # noqa: F811
    m.update_package(x["service"], timing=timing)
    _visit_done(m, clock, x, "2027-01-14")
    clock("2027-04-01")
    wo = m.open_work_order(None, None, "preventive", x["overhaul"])["id"]
    m.close_work_order(wo, CLOSE)
    restarted = m._get(wo, "WorkOrder")["restarted"]
    clock("2027-05-03")
    visit = _next(m, x["service"], 1)
    m.remove_package_task(x["service"], x["oil"])
    assert [_due(m, x["oil"])] == visit == ["2027-07-01"]
    assert "Overhaul engine" in m._task_view(m._get(x["oil"], "Task"))["restart"]["words"]
    assert m._get(wo, "WorkOrder")["restarted"] == restarted == [{"kind": "task", "id": x["inspect"]},
                                                                 {"kind": "package", "id": x["service"]}]
    _same_after_rebuild(m)


@pytest.mark.parametrize("done", [True, False])
@pytest.mark.parametrize("timing, due", [("fixed", "2027-07-10"), ("from_last_visit", "2027-07-14")])
def test_a_visit_skipped_on_its_package_isnt_owed_by_a_task_taken_out(m, x, clock, timing, due, done):  # noqa: F811
    m.update_package(x["service"], timing=timing)
    if done:
        _visit_done(m, clock, x, "2027-01-14")
    else:  # never done: its first visit is the one that's skipped
        clock("2027-01-05")
        due = "2027-04-10"
    m.skip_visit(x["service"], "Engine away")
    assert _next(m, x["service"], 1) == [due]
    was = "2027-01-10" if not done else "2027-04-10" if timing == "fixed" else "2027-04-14"
    m.remove_package_task(x["service"], x["oil"])
    task = m.visit(x["oil"])
    assert (_due(m, x["oil"]), task["last_skipped"]["reason"], task["last_skipped"]["original_due"]) == (due, "Engine away", was)
    # Its own visit now: taken back, it's due when it was (never done and counted from when it's done, an
    # interval from when it was made).
    m.put_visit_back(x["oil"])
    assert _due(m, x["oil"]) == (was if done or timing == "fixed" else "2027-03-23")
    _same_after_rebuild(m)


@pytest.mark.parametrize("leave", ["taken out", "retired"])
@pytest.mark.parametrize("timing, own", [("fixed", "2027-04-10"), ("from_last_visit", "2027-04-14")])
def test_a_visit_put_off_stays_put_off_for_a_task_taken_out(m, x, clock, timing, own, leave):  # noqa: F811
    """The date agreed for the visit is the one the task was next due on: leaving the package doesn't make it
    late. The first date, both reasons and who gave them stay on the record."""
    m.update_package(x["service"], timing=timing)
    _visit_done(m, clock, x, "2027-01-14")
    clock("2027-04-05")
    m.defer_visit(x["service"], to="2027-04-28", reason="Engine needed")
    clock("2027-04-16")
    m.defer_visit(x["service"], to="2027-05-04", reason="No fitter")
    assert _due(m, x["oil"]) == "2027-05-04"
    if leave == "taken out":
        m.remove_package_task(x["service"], x["oil"])
        assert _next(m, x["service"], 1) == ["2027-05-04"]  # the package's own is as it was
    else:
        m.retire_package(x["service"])
    visit = m.visit(x["oil"])
    assert (_due(m, x["oil"]), visit["original_due"]) == ("2027-05-04", own)
    assert [(e["from"], e["to"], e["reason"], e["on"]) for e in visit["deferrals"]] == [
        (own, "2027-04-28", "Engine needed", "2027-04-05"), ("2027-04-28", "2027-05-04", "No fitter", "2027-04-16")]
    assert not m._task_view(m._get(x["oil"], "Task"))["overdue"]
    # Done, the next one is where it always was.
    clock("2027-05-04")
    m.close_work_order(m.open_work_order(None, None, "preventive", x["oil"])["id"], CLOSE)
    assert _due(m, x["oil"]) == ("2027-07-10" if timing == "fixed" else "2027-08-04")
    _same_after_rebuild(m)


def test_only_a_task_on_the_visit_put_off_takes_its_date(m, x, clock):  # noqa: F811
    """A task on every 2nd visit isn't on it. With the job raised, the task stays on that job."""
    filters = m.create_task(x["engine"], "Change filters", 6, "months")["id"]
    m.add_package_task(x["service"], filters, visit_rule="nth", every_nth=2)
    clock("2027-01-05")
    m.defer_visit(x["service"], to="2027-01-20", reason="Engine needed")
    own = m._package_next_visits(m._get(x["service"], "WorkPackage"), 2)[1]["on"]
    m.remove_package_task(x["service"], filters)
    assert _due(m, filters) != "2027-01-20" and not m.visit(filters)["deferrals"] and own == "2027-04-10"
    clock("2027-01-18")
    job = m.raise_package_visit(x["service"])["work_order"]["id"]
    m.remove_package_task(x["service"], x["oil"])
    assert not m._get(x["oil"], "Task").get("visit_changes")
    assert m._get(job, "WorkOrder")["due"] == "2027-01-20"
    _same_after_rebuild(m)


def test_only_a_task_on_the_skipped_visit_carries_it(m, x, clock):  # noqa: F811
    """A task on every 2nd visit, and one done since on a job of its own, keep their own dates."""
    filters = m.create_task(x["engine"], "Change filters", 6, "months")["id"]
    wash = m.create_task(x["engine"], "Wash engine", 3, "months")["id"]
    m.add_package_task(x["service"], filters, visit_rule="nth", every_nth=2)
    m.add_package_task(x["service"], wash)
    clock("2027-01-10")
    wo = m.raise_package_visit(x["service"])["work_order"]
    for i in range(len(wo["checklist"])):
        m.check_item(wo["id"], i, True)
    m.close_work_order(wo["id"], CLOSE)
    clock("2027-04-01")
    m.skip_visit(x["service"], "Engine away")
    clock("2027-04-20")
    m.close_work_order(m.open_work_order(None, None, "preventive", wash)["id"], CLOSE)
    m.retire_package(x["service"])
    assert [bool(m.visit(t).get("last_skipped")) for t in (filters, wash, x["oil"])] == [False, False, True]
    assert [_due(m, t) for t in (filters, wash, x["oil"])] == ["2027-07-10", "2027-07-20", "2027-07-10"]
    _same_after_rebuild(m)


# ---- in a draft of changes -----------------------------------------------------------------------------

def _counted_from_done(x):
    return [{"do": "tasks.update", "args": {"task_id": x["inspect"], "counts_from": "done"}},
            {"do": "packages.update", "args": {"package_id": x["service"], "timing": "from_last_visit"}}]


def test_a_draft_changes_what_the_next_one_counts_from(m, x, clock):  # noqa: F811
    plan = m.create_plan(x["engine"])["id"]
    clock("2027-07-20")
    m.close_work_order(m.open_work_order(None, None, "preventive", x["inspect"])["id"], CLOSE)
    visit = m.raise_package_visit(x["service"])["work_order"]["id"]
    m.mark_line(visit, x["oil"], "done")
    m.close_work_order(visit, CLOSE)
    m.mark_plan_version(plan)
    assert _due(m, x["inspect"]) == "2027-12-23" and _next(m, x["service"], 1) == ["2027-10-10"]
    draft = m.open_draft("Count from when they're done", _counted_from_done(x), plan)
    seen = m.preview_draft(draft["id"])
    rows = {r["name"]: (r["before"]["next"], r["after"]["next"]) for r in [*seen["year"]["tasks"], *seen["year"]["packages"]]}
    assert rows == {"Inspect engine": ("2027-12-23", "2028-01-20"), "Service": ("2027-10-10", "2027-10-20"),
                    "Change oil": ("2027-10-10", "2027-10-20")}
    assert _due(m, x["inspect"]) == "2027-12-23" and _next(m, x["service"], 1) == ["2027-10-10"]
    m.issue_draft(draft["id"])
    assert _due(m, x["inspect"]) == "2028-01-20" and _next(m, x["service"], 1) == ["2027-10-20"]
    found = m.compare_plan_versions(plan, 1, 2)
    said = {(r["name"], f["field"]): (f["was"], f["now"]) for r in [*found["tasks"]["changed"], *found["packages"]["changed"]]
            for f in r["fields"]}
    both = ("The plan's dates", "The day it was done")
    assert said == {("Inspect engine", "counts_from"): both, ("Change oil", "counts_from"): both,
                    ("Service", "every"): ("every 3 months", "every 3 months, counted from the day it was done")}
    # And back again: the plan's dates go on from the ones it has.
    m.issue_draft(m.open_draft("On the plan's dates", [
        {"do": "tasks.update", "args": {"task_id": x["inspect"], "counts_from": "plan"}},
        {"do": "tasks.create", "args": {"position_id": x["engine"], "name": "Check mounts", "interval": 12, "unit": "months",
                                        "start": "2027-09-01", "counts_from": "plan"}}])["id"])
    [mounts] = [t for t in m.s.nodes(m.org, "Task") if t["name"] == "Check mounts"]
    clock("2027-08-25")
    m.close_work_order(m.open_work_order(None, None, "preventive", mounts["id"])["id"], CLOSE)
    assert _due(m, x["inspect"]) == "2028-01-20" and _due(m, mounts["id"]) == "2028-09-01"
    _same_after_rebuild(m)


def test_work_done_restarts_and_moved_visits_leave_a_draft_as_it_was(m, x, clock):  # noqa: F811
    m.update_task(x["inspect"], start="2027-06-25")
    draft = m.open_draft("Count from when they're done", _counted_from_done(x))["id"]
    clock("2027-01-05")
    m.skip_visit(x["service"], reason="Shut for the holidays")
    m.defer_visit(x["inspect"], to="2027-07-01", reason="Shut for the holidays")
    clock("2027-04-01")
    _on_the_screen(m, x)
    clock("2027-09-25")
    m.close_work_order(m.open_work_order(None, None, "preventive", x["inspect"])["id"], CLOSE)  # six days early
    assert m._get(x["inspect"], "Task")["done_for"] and m.draft(draft)["conflicts"] == []
    m.issue_draft(draft)
    assert _due(m, x["inspect"]) == "2028-03-25"
    _same_after_rebuild(m)


def test_somebody_else_changing_what_it_counts_from_is_said_in_words(m, x):
    draft = m.open_draft("Longer", [{"do": "tasks.update", "args": {"task_id": x["inspect"], "interval": 12}},
                                    {"do": "packages.update", "args": {"package_id": x["service"], "every": 6}}])["id"]
    m.set_task_counts_from(x["inspect"], "done")
    m.update_package(x["service"], timing="from_last_visit")
    task, package = sorted(m.preview_draft(draft, record=False)["conflicts"], key=lambda c: c["kind"])
    assert task["fields"] == [{"field": "counts_from", "then": "The plan's dates", "now": "The day it was done",
                               "draft": "The day it was done"}]
    assert package["often"] == {"fields": ["timing"], "then": "every 3 months", "draft": "every 6 months, counted from the day it was done",
                                "now": "every 3 months, counted from the day it was done"}
