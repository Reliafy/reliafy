"""Drafts of changes to the maintenance plan (plan_drafts.py): a stored list of write actions, tried on a
copy, written in one go or not at all, and refused when somebody has changed the same thing since. A
rebuilt graph matches the live one at every step."""

import pytest

from backend.maintenance.core.errors import Changed
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore

ORG = "user-plan-drafts"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "alex")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _pump(m):
    pump = m.create_position("Feed pump A")["id"]
    seal = m.create_position("Mechanical seal", parent_id=pump)["id"]
    grease = m.create_task(pump, "Grease bearings", 3, unit="months", source="oem")["id"]
    check = m.create_task(seal, "Check for leaks", 1, unit="months")["id"]
    return {"pump": pump, "seal": seal, "grease": grease, "check": check}


def _without_drafts(m):
    """The graph less the drafts themselves: what a draft must not touch until it's issued."""
    nodes, edges = m.s.snapshot()
    return [n for n in nodes if n[2] != "PlanDraft"], edges


def _task(m, task_id):
    return m._task_view(m.s.node(ORG, task_id))


def _longer(p, months=6):
    return {"do": "tasks.update", "args": {"task_id": p["grease"], "interval": months}}


def test_a_draft_is_a_list_of_changes_and_the_plan_stays_as_it_was(m):
    p = _pump(m)
    before = _without_drafts(m)
    d = m.open_draft("Longer grease interval", [_longer(p)], reason="Oil samples are clean")
    assert {k: d[k] for k in ("number", "title", "reason", "plan_id", "status", "by", "issued_on", "count")} == {
        "number": 1, "title": "Longer grease interval", "reason": "Oil samples are clean", "plan_id": None,
        "status": "open", "by": "alex", "issued_on": None, "count": 1}
    assert d["changes"] == [_longer(p)] and d["conflicts"] == [] and d["on"] == m.today()
    assert d["names"] == {p["grease"]: "Grease bearings"}  # what its changes name, for people
    assert _without_drafts(m) == before and _task(m, p["grease"])["interval"] == 3
    assert [x["id"] for x in m.drafts()] == [d["id"]] == [x["id"] for x in m.drafts("open")]
    assert m.drafts("issued") == []
    with pytest.raises(Invalid, match="status is one of"):
        m.drafts("done")
    with pytest.raises(NotFound):
        m.draft("nope")
    _same_after_rebuild(m)


def test_issuing_writes_every_change_as_one_event_tagged_with_the_draft(m):
    p = _pump(m)
    d = m.open_draft("Seal checks", [
        _longer(p),
        {"ref": "t", "do": "tasks.create", "args": {"position_id": p["seal"], "name": "Replace seal", "interval": 2,
                                                    "unit": "years"}},
        {"do": "tasks.update", "args": {"task_id": "@t", "trade": "Fitter"}},
        {"do": "tasks.retire", "args": {"task_id": p["check"]}}])
    logged = m.s.event_count(ORG)
    out = m.issue_draft(d["id"], note="Agreed with operations")
    assert out["status"] == "issued" and out["issued_on"] == m.today() and out["issued_by"] == "alex"
    assert out["note"] == "Agreed with operations" and out["result"]["counts"] == {"change": 2, "create": 1, "retire": 1}
    assert m.s.event_count(ORG) == logged + 1  # one event: all of it is in the log, or none
    event = m.s.events(ORG, 1)[0]
    assert event["type"] == "plan_draft.issued" and event["actor"] == "alex"
    assert len(event["payload"]["events"]) >= 4
    assert all(e["payload"]["draft_id"] == d["id"] for e in event["payload"]["events"])
    assert _task(m, p["grease"])["interval"] == 6 and _task(m, p["check"])["retired"]
    made = next(t for t in m.position(p["seal"])["tasks"] if t["name"] == "Replace seal")
    assert made["trade"] == "Fitter" and made["interval"] == 2
    for again in (lambda: m.issue_draft(d["id"]), lambda: m.withdraw_draft(d["id"]),
                  lambda: m.edit_draft(d["id"], title="x"), lambda: m.preview_draft(d["id"])):
        with pytest.raises(Invalid, match="issued"):
            again()
    _same_after_rebuild(m)


def test_a_change_that_cant_be_made_is_refused_and_nothing_is_kept(m):
    p = _pump(m)
    logged = m.s.event_count(ORG)
    for changes, said in [
        ([_longer(p), {"do": "tasks.update", "args": {"task_id": "nope", "interval": 6}}], r"Change 2 \(tasks.update\)"),
        ([{"do": "tasks.update", "args": {"task_id": p["grease"], "name": "x" * 300}}], "at most 200 characters"),
        ([{"do": "tasks.update", "args": {"task_id": p["grease"], "colour": "red"}}], "doesn't take colour"),
        ([{"do": "tasks.update", "args": {"task_id": p["grease"], "interval": "often"}}], "interval"),
        ([{"do": "tasks.paint", "args": {}}], "Change 1: no write action 'tasks.paint'"),
        ([{"do": "rcm.optimise", "args": {}}], "no write action"),  # a read, and a calculation: not a change
        ([{"do": "workspace.time_zone", "args": {"time_zone": "UTC"}}], "isn't allowed in a batch"),
        ([{"do": "tasks.retire", "args": {"task_id": p["grease"]}, "confirm": "Something else"}], "confirm"),
        ("tasks.update", "changes is a list"),
    ]:
        with pytest.raises(Invalid, match=said):
            m.open_draft("Bad", changes)
    with pytest.raises(Invalid, match="title is required"):
        m.open_draft(" ", [_longer(p)])
    assert m.s.event_count(ORG) == logged and m.drafts() == []


def test_a_refusal_is_said_for_people_not_for_an_agent(m):
    with pytest.raises(Invalid) as said:
        m.open_draft("Bad", [{"do": "positions.create", "args": {"name": ""}}])
    assert "maintenance " not in str(said.value) and "Error executing" not in str(said.value)


def test_an_empty_draft_can_be_started_and_filled_later(m):
    p = _pump(m)
    d = m.open_draft("Next year")
    assert d["changes"] == [] and m.preview_draft(d["id"])["changes"] == []
    with pytest.raises(Invalid, match="nothing in this draft"):
        m.issue_draft(d["id"])
    d = m.edit_draft(d["id"], changes=[_longer(p)], title="Next year's plan", reason="Budget")
    assert (d["title"], d["reason"], d["count"]) == ("Next year's plan", "Budget", 1) and d["edited_by"] == "alex"
    logged = m.s.event_count(ORG)
    m.edit_draft(d["id"], changes=[_longer(p)], title="Next year's plan")  # nothing new: nothing written
    assert m.s.event_count(ORG) == logged
    with pytest.raises(Invalid, match="at most 200"):
        m.edit_draft(d["id"], changes=[{"do": "tasks.update", "args": {"task_id": p["grease"], "name": "x" * 300}}])
    assert m.draft(d["id"])["changes"] == [_longer(p)]
    assert [h["what"] for h in m.draft(d["id"])["history"]] == ["opened", "edited"]
    _same_after_rebuild(m)


def test_somebody_changed_the_same_thing_so_it_must_be_previewed_again(m):
    p = _pump(m)
    d = m.open_draft("Longer", [_longer(p)])
    m.update_task(p["grease"], interval=4)
    conflicts = m.draft(d["id"])["conflicts"]
    assert [(c["name"], c["fields"]) for c in conflicts] == [
        ("Grease bearings", [{"field": "interval", "then": 3, "now": 4}])]
    with pytest.raises(Changed, match="Somebody has changed “Grease bearings” since"):
        m.issue_draft(d["id"])
    assert _task(m, p["grease"])["interval"] == 4
    # Someone who may only look sees both, and changes nothing.
    logged = m.s.event_count(ORG)
    seen = m.preview_draft(d["id"], record=False)
    assert seen["conflicts"][0]["fields"] == [{"field": "interval", "then": 3, "now": 4, "draft": 6}]
    # With how often in words, as a number alone doesn't say of what.
    assert seen["conflicts"][0]["often"] == {"fields": ["interval"], "then": "every 3 months", "now": "every 4 months",
                                             "draft": "every 6 months"}
    assert m.s.event_count(ORG) == logged and m.draft(d["id"])["conflicts"]
    # Previewed again: that is the new starting point.
    seen = m.preview_draft(d["id"])
    assert seen["ok"] and seen["conflicts"] and m.draft(d["id"])["conflicts"] == []
    m.issue_draft(d["id"])
    assert _task(m, p["grease"])["interval"] == 6
    _same_after_rebuild(m)


def test_a_package_changed_by_somebody_else_says_how_often_in_words(m):
    p = _pump(m)
    visit = m.create_package("Monthly visit", position_id=p["pump"], every=1, unit="months", anchor="2027-02-01",
                             tasks=[{"task_id": p["check"]}])["id"]
    d = m.open_draft("Every other month", [{"do": "packages.update", "args": {"package_id": visit, "every": 2}}])
    m.update_package(visit, every=3, trade="Fitter")
    found = m.preview_draft(d["id"], record=False)["conflicts"][0]
    assert {f["field"] for f in found["fields"]} == {"every", "trade"}
    assert found["often"] == {"fields": ["every"], "then": "every month", "now": "every 3 months", "draft": "every 2 months"}


def test_work_done_meanwhile_is_not_a_change_to_the_plan(m):
    p = _pump(m)
    d = m.open_draft("Longer", [_longer(p)])
    m.set_last_done(p["grease"], m.today())
    wo = m.open_work_order(p["pump"], "Grease bearings", task_id=p["grease"])
    m.update_task(p["check"], interval=2)  # another task: nothing to do with this draft
    assert m.draft(d["id"])["conflicts"] == []
    m.issue_draft(d["id"])
    assert _task(m, p["grease"])["interval"] == 6 and _task(m, p["grease"])["last_done"] == m.today()
    assert m.work_order(wo["id"])["status"] == "open"
    _same_after_rebuild(m)


def test_editing_a_draft_keeps_somebody_elses_change_in_sight(m):
    p = _pump(m)
    d = m.open_draft("Longer", [_longer(p)])
    m.update_task(p["grease"], interval=4)
    d = m.edit_draft(d["id"], changes=[_longer(p, 9)])
    assert [c["name"] for c in d["conflicts"]] == ["Grease bearings"]
    with pytest.raises(Changed):
        m.issue_draft(d["id"])


def test_a_link_changed_meanwhile_is_a_conflict_too(m):
    p = _pump(m)
    mode = m.add_failure_mode(p["pump"], "Bearing seizes")["id"]
    d = m.open_draft("Link it", [{"do": "tasks.link", "args": {"task_id": p["grease"], "failure_mode_id": mode}}])
    m.link_task(p["grease"], mode)
    assert m.draft(d["id"])["conflicts"][0]["fields"][0]["field"] == "links"
    with pytest.raises(Changed):
        m.issue_draft(d["id"])
    m.preview_draft(d["id"])
    assert m.draft(d["id"])["conflicts"] == []


def test_a_change_that_no_longer_works_shows_in_the_preview_and_stops_the_issue(m):
    p = _pump(m)
    d = m.open_draft("Longer", [_longer(p)])
    m.retire_task(p["grease"], "Sealed bearings now")
    seen = m.preview_draft(d["id"])
    assert seen["ok"] is False and seen["failed"]["index"] == 0 and seen["failed"]["error"].startswith("Change 1 (tasks.update)")
    with pytest.raises(Invalid):
        m.issue_draft(d["id"])
    assert m.draft(d["id"])["status"] == "open"
    m.withdraw_draft(d["id"], "No longer needed")
    d = m.draft(d["id"])
    assert d["status"] == "withdrawn" and d["history"][-1]["note"] == "No longer needed"
    with pytest.raises(Invalid, match="withdrawn"):
        m.issue_draft(d["id"])
    _same_after_rebuild(m)


def test_sent_for_approval_it_waits_and_is_issued_only_with_an_approval(m):
    p = _pump(m)
    d = m.open_draft("Longer", [_longer(p)])
    d = m.mark_draft_sent(d["id"], "req-1")
    assert d["status"] == "sent" and d["approval_id"] == "req-1" and d["sent_on"] == m.today()
    for wrong in (None, "req-2"):
        with pytest.raises(Invalid, match="waiting for approval"):
            m.issue_draft(d["id"], approval_id=wrong)
    with pytest.raises(Invalid, match="waiting for approval"):
        m.edit_draft(d["id"], title="x")
    assert m.return_draft(d["id"], "Why six months?")["status"] == "open"
    with pytest.raises(Invalid, match="Only a draft waiting"):
        m.return_draft(d["id"])
    m.mark_draft_sent(d["id"], "req-3")
    with pytest.raises(Invalid, match="waiting for approval"):  # nobody has said yes to a request of that id
        m.issue_draft(d["id"], approval_id="req-3")
    assert [h["what"] for h in m.draft(d["id"])["history"]] == ["opened", "sent", "returned", "sent"]
    _same_after_rebuild(m)


def test_issued_twice_at_once_only_the_first_counts(m):
    p = _pump(m)
    d = m.open_draft("Another check", [{"do": "tasks.create", "args": {
        "position_id": p["seal"], "name": "Replace seal", "interval": 2, "unit": "years"}}])
    m.issue_draft(d["id"])
    first = m.s.events(ORG, 1)[0]["payload"]
    before = m.s.snapshot()
    # A second process's event for the same draft, already on its way to the log.
    m.s.apply(ORG, "plan_draft.issued", {**first, "issue_id": "other"}, "sam")
    assert m.s.snapshot() == before
    _same_after_rebuild(m)


def test_a_draft_raising_work_takes_the_real_numbers_only_when_issued(m):
    p = _pump(m)
    change = {"do": "work_orders.open", "args": {"position_id": p["pump"], "title": "Fit a drain"}}
    d = m.open_draft("Drain", [change])
    m.preview_draft(d["id"])
    first = m.open_work_order(p["pump"], "Noise")
    m.issue_draft(d["id"])
    numbers = sorted(w["number"] for w in m.work_orders())
    assert numbers == [first["number"], first["number"] + 1]
    assert m.open_work_order(p["pump"], "Again")["number"] == first["number"] + 2


def test_what_a_list_of_changes_touches(m):
    p = _pump(m)
    site = m.create_location("North Plant")["id"]
    vent = m.create_position("Relief valve", location_id=site)["id"]
    test = m.create_task(vent, "Lift test", 12, unit="months", source="statutory")["id"]
    mode = m.add_failure_mode(vent, "Fails to lift", consequence="safety")["id"]
    m.link_task(test, mode)
    m.set_task_cost(test, 400)
    out = m.draft_context([{"do": "tasks.update", "args": {"task_id": test, "interval": 18}},
                           {"do": "tasks.retire", "args": {"task_id": p["check"]}},
                           {"do": "tasks.create", "args": {"position_id": p["pump"], "name": "Paint", "interval": 5,
                                                           "unit": "years", "source": "other"}}])
    assert out["task_ids"] == sorted([test, p["check"]]) and out["package_ids"] == []
    assert out["position_ids"] == sorted([vent, p["seal"], p["pump"]])
    assert out["kinds"] == ["change", "create", "retire"] and out["sources"] == ["manual", "other", "statutory"]
    assert out["consequences"] == ["safety"]
    assert out["costs"] == [{"id": test, "kind": "task", "name": "Lift test", "was": 400.0, "now": 400.0}]
    assert _task(m, test)["interval"] == 12
    # Moving a task: where it was and where it goes.
    moved = m.draft_context([{"do": "tasks.move", "args": {"task_id": p["grease"], "position_id": p["seal"]}}])
    assert moved["position_ids"] == sorted([p["pump"], p["seal"]])
    assert m.draft_context([]) == {"position_ids": [], "location_ids": [], "task_ids": [], "package_ids": [],
                                   "kinds": [], "sources": [], "consequences": [], "costs": []}


def test_packages_change_in_a_draft_too(m):
    p = _pump(m)
    d = m.open_draft("One visit", [
        {"ref": "k", "do": "packages.create", "args": {"position_id": p["pump"], "name": "Quarterly visit", "every": 3,
                                                       "unit": "months", "tasks": [{"task_id": p["grease"]}]}},
        {"do": "packages.add_task", "args": {"package_id": "@k", "task_id": p["check"]}}])
    assert m.packages()["packages"] == []
    m.issue_draft(d["id"])
    [pkg] = m.packages()["packages"]
    assert pkg["name"] == "Quarterly visit"
    assert {t["task_id"] for t in m.s.node(ORG, pkg["id"])["members"]} == {p["grease"], p["check"]}
    # What somebody changed on a package is seen on the package.
    d = m.open_draft("Every four", [{"do": "packages.update", "args": {"package_id": pkg["id"], "every": 4}}])
    m.update_package(pkg["id"], name="Quarterly round")
    assert m.draft(d["id"])["conflicts"][0]["fields"] == [
        {"field": "name", "then": "Quarterly visit", "now": "Quarterly round"}]
    _same_after_rebuild(m)


def test_an_edit_without_a_draft_is_as_before(m):
    p = _pump(m)
    m.update_task(p["grease"], interval=5)
    assert m.s.events(ORG, 1)[0]["type"] == "task.updated" and "draft_id" not in m.s.events(ORG, 1)[0]["payload"]
    assert m.drafts() == []


def test_things_changed_by_a_draft_show_in_recent_work(m):
    from backend.maintenance.recent_work import recent_work

    p = _pump(m)
    m.issue_draft(m.open_draft("Longer", [_longer(p)])["id"])
    assert recent_work(m, "alex")[0]["name"] == "Grease bearings"
