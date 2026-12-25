"""The repair job a closed work order's finding still needs (Dec 2026, follow_ups.py): raised once and
linked both ways, by however many people and servers at once; one that was cancelled can be raised again."""

import re
from datetime import date

import pytest

from backend import config
from backend.maintenance import follow_ups
from backend.maintenance.core.errors import Changed
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore, SqliteEventLog, open_sqlite
from backend.services import time_zones
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_work_order_numbers import _server, _together
from backend.tests.test_maintenance_write_access import api  # noqa: F401

ORG = "user-fu"
M = "/api/maintenance"
RAISED = "work_order.follow_up_raised"


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(time_zones, "today", lambda zone=None: date(2026, 11, 21))


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _logged(m, kind):
    return [e["payload"] for e in m.s.log.since(0) if e["type"] == kind]


def _jobs(m):
    m.s.sync()
    return sorted(w["number"] for w in m.s.nodes(m.org, "WorkOrder"))


def _inspected(m, **finding):
    """A closed inspection of a pump that found its seal failed: the work order's id, and the seal's."""
    pump = m.create_position("Pump 3")["id"]
    seal = m.create_position("Seal", parent_id=pump)["id"]
    m.fit(seal, new_item={"name": "Seal A"}, on="2026-01-10")
    leaks = m.add_failure_mode(seal, "Seal leaks")["id"]
    wo = m.open_work_order(pump, "Look it over", "inspection")["id"]
    m.close_work_order(wo, [{"kind": "inspect", "finding": "found_failed", "position_id": seal,
                             "failure_mode_id": leaks, "notes": "Dripping", **finding}, {"kind": "inspect", "finding": "ok"}])
    return wo, seal


def _visited(m, fitted=True):
    """A package visit with problems marked on its lines, ready to close: the work order's id, and its tasks by name."""
    yard = m.create_location("Yard")["id"]
    plant = m.create_position("Station", location_id=yard)["id"]
    pump = m.create_position("Pump", parent_id=plant)["id"]
    valve = m.create_position("Valve", parent_id=plant)["id"]
    for position in (pump, valve) if fitted else ():
        m.fit(position, new_item={"name": "Unit"}, on="2026-01-10")
    leaks = m.add_failure_mode(pump, "Seal leaks")["id"]
    at = {"Check the seal": pump, "Check the gauge": pump, "Work the valve": valve, "Grease it": pump, "Patch it": valve}
    tasks = {name: m.create_task(p, name, 1, "weeks")["id"] for name, p in at.items()}
    tasks["Walk the yard"] = m.create_task(None, "Walk the yard", 1, "weeks", location_id=yard)["id"]
    pkg = m.create_package("Weekly", location_id=yard, every=1, unit="weeks", weekday="Saturday", anchor="2026-11-02",
                           tasks=list(tasks.values()))
    wo = m.raise_package_visit(pkg["id"])["work_order"]["id"]
    for name, finding in {
            "Check the seal": {"kind": "inspect", "finding": "found_failed", "failure_mode_id": leaks, "notes": "Dripping"},
            "Check the gauge": {"kind": "other", "notes": "Cracked glass"},
            "Work the valve": {"kind": "inspect", "finding": "degraded"},
            "Walk the yard": {"kind": "other", "notes": "Gate off its hinge"},
            "Patch it": {"kind": "repair", "notes": "Patched"}}.items():
        m.mark_line(wo, tasks[name], "problem", finding=finding)
    m.mark_line(wo, tasks["Grease it"], "done")
    return wo, {**tasks, "pump": pump, "valve": valve, "yard": yard}


# ---- which findings still need work ------------------------------------------------------------------

def test_an_inspection_that_found_a_failure_needs_a_repair_job_there(m):
    wo, seal = _inspected(m)
    [f] = m.work_order(wo)["follow_ups"]
    assert f == {"key": seal, "finding": "found_failed", "subject": {"kind": "position", "id": seal, "name": "Seal"},
                 "line": None, "notes": "Dripping", "work_order": None,
                 "job": {"title": "Fix Seal: Seal leaks",
                         "notes": "Raised from work order #1, closed 21 Nov 2026: found failed. Dripping"}}


def test_nothing_to_raise_when_it_was_fixed_was_fine_or_is_still_open(m):
    pump = m.create_position("Pump")["id"]

    def closed(*actions):
        wo = m.open_work_order(pump, "Look it over", "inspection")["id"]
        assert m.work_order(wo)["follow_ups"] == []  # still open
        return m.close_work_order(wo, list(actions))["follow_ups"]

    bad = {"kind": "inspect", "finding": "degraded"}
    assert closed({"kind": "inspect", "finding": "ok"}) == []
    assert closed(bad, {"kind": "repair"}) == []
    assert [f["key"] for f in closed(bad, bad)] == [pump]  # once a position
    cancelled = m.open_work_order(pump, "Look it over")["id"]
    assert m.cancel_work_order(cancelled)["follow_ups"] == []


@pytest.mark.parametrize("fitted", [True, False])
def test_each_problem_on_a_visits_lines_needs_a_repair_job_of_its_own(m, fitted):
    wo, ids = _visited(m, fitted)
    got = {f["line"]: f for f in m.close_work_order(wo)["follow_ups"]}
    assert set(got) == {"Check the seal", "Check the gauge", "Work the valve", "Walk the yard"}  # not the one patched
    assert {f["key"] for f in got.values()} == {f"line:{ids[name]}" for name in got}
    assert {name: (f["finding"], f["subject"]["id"], f["job"]["title"]) for name, f in got.items()} == {
        "Check the seal": ("found_failed", ids["pump"], "Fix Pump: Seal leaks"),
        "Check the gauge": ("problem", ids["pump"], "Fix Pump: Cracked glass"),
        "Work the valve": ("degraded", ids["valve"], "Fix Valve: Work the valve"),
        "Walk the yard": ("problem", ids["yard"], "Fix Yard: Gate off its hinge")}
    assert got["Check the seal"]["job"]["notes"] == (
        "Raised from work order #1, closed 21 Nov 2026: found failed on “Check the seal”. Dripping")
    assert got["Work the valve"]["job"]["notes"] == (
        "Raised from work order #1, closed 21 Nov 2026: found degraded on “Work the valve”.")


def test_a_line_where_nothing_is_fitted_is_offered_once(m):
    """The visit is at the station itself: the finding is the pump's, not the station's too."""
    plant = m.create_position("Station")["id"]
    pump = m.create_position("Pump", parent_id=plant)["id"]
    task = m.create_task(pump, "Check the seal", 1, "weeks")["id"]
    pkg = m.create_package("Weekly", position_id=plant, every=1, unit="weeks", weekday="Saturday", anchor="2026-11-02",
                           tasks=[task])
    wo = m.raise_package_visit(pkg["id"])["work_order"]["id"]
    m.mark_line(wo, task, "problem", finding={"kind": "inspect", "finding": "found_failed", "notes": "Leaking"})
    assert [f["key"] for f in m.close_work_order(wo)["follow_ups"]] == [f"line:{task}"]


def test_a_repair_at_the_close_settles_that_positions_lines(m):
    wo, ids = _visited(m)
    done = m.close_work_order(wo, [{"kind": "repair", "position_id": ids["pump"]}])
    assert {f["line"] for f in done["follow_ups"]} == {"Work the valve", "Walk the yard"}


# ---- raised, and linked both ways ----------------------------------------------------------------------

def test_an_inspections_repair_job_is_linked_both_ways(m):
    wo, seal = _inspected(m)
    job = m.raise_follow_up(wo, seal)
    assert (job["number"], job["title"], job["type"], job["status"]) == (2, "Fix Seal: Seal leaks", "corrective", "open")
    assert job["position"]["id"] == seal and job["notes"].startswith("Raised from work order #1, closed 21 Nov 2026")
    assert job["already_raised"] is False and job["message"] == ""
    assert job["raised_from"] == {"id": wo, "number": 1, "title": "Look it over"}
    [f] = m.work_order(wo)["follow_ups"]
    assert f["work_order"] == {"id": job["id"], "number": 2, "title": job["title"], "status": "open"}
    assert m.work_order(wo)["raised_from"] is None
    # Its own event; the job's own opens as any other's does.
    assert _logged(m, RAISED) == [{"id": wo, "key": seal, "work_order_id": job["id"], "replaces": None,
                                   "on": "2026-11-21"}]
    assert "key" not in _logged(m, "work_order.opened")[1] and "raised_from" not in _logged(m, "work_order.opened")[1]
    _same_after_rebuild(m)
    # Still the one raised once it's done.
    m.close_work_order(job["id"], [{"kind": "repair"}])
    assert m.work_order(wo)["follow_ups"][0]["work_order"]["status"] == "closed"
    assert m.raise_follow_up(wo, seal)["already_raised"] is True


def test_each_line_of_a_visit_gets_its_own(m):
    wo, ids = _visited(m)
    m.close_work_order(wo)
    raised = {f["line"]: m.raise_follow_up(wo, f["key"]) for f in m.work_order(wo)["follow_ups"]}
    assert _jobs(m) == [1, 2, 3, 4, 5]
    assert raised["Walk the yard"]["subject"] == {"kind": "location", "id": ids["yard"], "name": "Yard"}
    assert raised["Check the seal"]["position"]["id"] == raised["Check the gauge"]["position"]["id"] == ids["pump"]
    assert {f["line"]: f["work_order"]["number"] for f in m.work_order(wo)["follow_ups"]} == {
        line: job["number"] for line, job in raised.items()}
    assert {job["raised_from"]["id"] for job in raised.values()} == {wo}
    # The visit is still its package's, and the repair jobs aren't.
    assert m.work_order(wo)["package"]["name"] == "Weekly" and "package" not in raised["Check the seal"]
    _same_after_rebuild(m)


def test_raising_it_twice_gives_the_first_job_back(m):
    wo, seal = _inspected(m)
    first = m.raise_follow_up(wo, seal)
    events = len(m.s.log.since(0))
    again = m.raise_follow_up(wo, seal)
    assert again["id"] == first["id"] and again["already_raised"] is True
    assert again["message"] == "#2 was already raised for this, so no second job was made."
    assert _jobs(m) == [1, 2] and len(m.s.log.since(0)) == events


def test_a_cancelled_repair_job_can_be_raised_again(m):
    wo, seal = _inspected(m)
    first = m.raise_follow_up(wo, seal)
    m.cancel_work_order(first["id"], "Raised by mistake")
    assert m.work_order(wo)["follow_ups"][0]["work_order"] is None
    second = m.raise_follow_up(wo, seal)
    assert second["number"] == 3 and second["already_raised"] is False
    assert m.work_order(wo)["follow_ups"][0]["work_order"]["id"] == second["id"]
    assert m.work_order(first["id"])["raised_from"]["id"] == wo  # it still says where it came from
    assert [p["replaces"] for p in _logged(m, RAISED)] == [None, first["id"]]
    _same_after_rebuild(m)


def test_a_repair_job_from_before_the_link_is_still_offered(m):
    """Raised with work_orders.open, as the page did before: nothing says which finding it was for."""
    wo, seal = _inspected(m)
    [f] = m.work_order(wo)["follow_ups"]
    old = m.open_work_order(seal, f["job"]["title"], notes=f["job"]["notes"])
    assert m.work_order(wo)["follow_ups"][0]["work_order"] is None and old["raised_from"] is None
    assert m.raise_follow_up(wo, seal)["already_raised"] is False


# ---- two at once -----------------------------------------------------------------------------------------

def _one_job(servers, wo, key, got):
    """However many asked, one job: one person raised it, the others were given it back."""
    assert not [x for x in got if isinstance(x, Exception)], got
    assert len({job["id"] for job in got}) == 1
    assert sorted(job["already_raised"] for job in got) == [False] + [True] * (len(got) - 1)
    assert all(job["message"] for job in got if job["already_raised"])
    for m in servers:
        assert _jobs(m) == [1, 2]
        assert m.work_order(wo)["follow_ups"][0]["work_order"]["id"] == got[0]["id"]
        assert m.s.snapshot() == servers[0].s.snapshot()
        _same_after_rebuild(m)


def test_two_people_on_one_server(m):
    wo, seal = _inspected(m)
    others = [Maintenance(m.s, ORG, who) for who in ("a", "b", "c", "d")]
    _one_job([m], wo, seal, _together(*[lambda p=p: p.raise_follow_up(wo, seal) for p in others]))


def test_two_people_on_two_servers(shared_mongo):
    a, b = _server(shared_mongo), _server(shared_mongo)
    wo, seal = _inspected(a)
    b.s.sync()
    _one_job([a, b], wo, seal, _together(lambda: a.raise_follow_up(wo, seal), lambda: b.raise_follow_up(wo, seal)))


def test_two_processes_on_one_sqlite_log(tmp_path):
    def server():
        return Maintenance(GraphStore(":memory:", PROJECTORS, SqliteEventLog(open_sqlite(str(tmp_path / "log.db")))),
                           ORG, "tester")

    a, b = server(), server()
    wo, seal = _inspected(a)
    b.s.sync()
    _one_job([a, b], wo, seal, _together(lambda: a.raise_follow_up(wo, seal), lambda: b.raise_follow_up(wo, seal)))


def test_the_later_claim_loses_and_opens_nothing(shared_mongo, monkeypatch):
    """The exact race: the other server's claim lands between this one's check and its own claim."""
    a, b = _server(shared_mongo), _server(shared_mongo)
    wo, seal = _inspected(a)
    b.s.sync()
    emit, theirs = a._emit, []

    def beaten(kind, payload):
        if kind == RAISED and not theirs:
            theirs.append(b.raise_follow_up(wo, seal))
        return emit(kind, payload)

    monkeypatch.setattr(a, "_emit", beaten)
    mine = a.raise_follow_up(wo, seal)
    assert mine["id"] == theirs[0]["id"] and mine["already_raised"] is True
    assert len(_logged(a, RAISED)) == 2 and _jobs(a) == _jobs(b) == [1, 2]  # no number used up
    assert a.open_work_order(seal, "Another")["number"] == 3
    b.s.sync()
    assert a.s.snapshot() == b.s.snapshot()
    _same_after_rebuild(a)


def test_a_claim_whose_job_never_opened_doesnt_block_the_finding(m, monkeypatch):
    """The server stopped between the claim and the job: after a short wait, the next person's stands."""
    monkeypatch.setattr(follow_ups, "OPENING_WAIT", 0.1)
    wo, seal = _inspected(m)
    m._emit(RAISED, {"id": wo, "key": seal, "work_order_id": "never-opened", "replaces": None, "on": "2026-11-21"})
    assert m.work_order(wo)["follow_ups"][0]["work_order"] is None
    _same_after_rebuild(m)
    job = m.raise_follow_up(wo, seal)
    assert job["number"] == 2 and job["already_raised"] is False
    assert _logged(m, RAISED)[-1]["replaces"] == "never-opened"
    _same_after_rebuild(m)


def test_it_gives_up_after_losing_again_and_again(m, monkeypatch):
    def beaten(*_):
        raise follow_ups._Taken

    monkeypatch.setattr(m, "_open_repair_job", beaten)
    wo, seal = _inspected(m)
    with pytest.raises(Changed, match="Other people are raising this repair job too"):
        m.raise_follow_up(wo, seal)


# ---- refused ----------------------------------------------------------------------------------------------

def test_what_cant_be_raised_says_why_and_leaves_no_trace(m):
    wo, seal = _inspected(m)
    still_open = m.open_work_order(seal, "Look again")["id"]
    called_off = m.open_work_order(seal, "Duplicate")["id"]
    m.cancel_work_order(called_off)
    events = len(m.s.log.since(0))
    for target, key, said in ((wo, "nope", "isn't one of this work order's findings"), (wo, None, "isn't one of"),
                              (still_open, seal, "Close this one first"), (called_off, seal, "was cancelled")):
        with pytest.raises(Invalid, match=said):
            m.raise_follow_up(target, key)
    assert len(m.s.log.since(0)) == events and _logged(m, RAISED) == []


def test_a_finding_at_a_retired_place_is_refused_before_the_claim(m):
    wo, ids = _visited(m)
    m.close_work_order(wo)
    gate = next(f for f in m.work_order(wo)["follow_ups"] if f["line"] == "Walk the yard")
    m.s.apply(ORG, "location.retired", {"id": ids["yard"], "on": "2026-11-21"}, "tester")
    with pytest.raises(Invalid):
        m.raise_follow_up(wo, gate["key"])
    assert _logged(m, RAISED) == []


def test_work_management_turned_off(m, monkeypatch):
    wo, seal = _inspected(m)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    with pytest.raises(Invalid):
        m.raise_follow_up(wo, seal)
    assert _logged(m, RAISED) == []


# ---- over the API and MCP -----------------------------------------------------------------------------------

def _inspected_over(post):
    pump = post("/positions", {"name": "Pump"})["id"]
    wo = post("/work-orders", {"position_id": pump, "title": "Look it over"})["id"]
    done = post(f"/work-orders/{wo}/close", {"actions": [{"kind": "inspect", "finding": "found_failed"}]})
    return wo, done["follow_ups"][0]["key"]


def test_over_the_api(api):  # noqa: F811
    client = api["client"]

    def post(path, data):
        r = client.post(f"{M}{path}", json=data)
        assert r.status_code == 200, r.text
        return r.json()

    wo, key = _inspected_over(post)
    first = post(f"/work-orders/{wo}/follow-ups", {"key": key})
    again = post(f"/work-orders/{wo}/follow-ups", {"key": key})
    assert first["raised_from"]["id"] == wo and again["id"] == first["id"] and again["already_raised"] is True
    assert re.match(r"#2 was already raised", again["message"])
    assert client.get(f"{M}/work-orders/{wo}").json()["follow_ups"][0]["work_order"]["number"] == 2
    assert client.post(f"{M}/work-orders/{wo}/follow-ups", json={}).status_code == 422
    assert client.post(f"{M}/work-orders/nope/follow-ups", json={"key": key}).status_code == 404


def test_a_view_only_member_cant_raise_one(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    client, app = api["client"], api["app"]
    wo, key = _inspected_over(lambda path, data: client.post(f"{M}{path}", json=data).json())
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=api["user"]["uid"], workspace="personal", write_owner=api["user"]["uid"],
        read_owners=[api["user"]["uid"]], list_owners=[api["user"]["uid"]], frozen=False, member_view_only=True)
    assert client.post(f"{M}/work-orders/{wo}/follow-ups", json={"key": key}).status_code == 402
    app.dependency_overrides.pop(get_access)
    assert client.get(f"{M}/work-orders/{wo}").json()["follow_ups"][0]["work_order"] is None


def test_an_agent_raises_one(env):  # noqa: F811
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))["id"]
        wo = _ok(await _do(client, "maintenance", "work_orders.open", title="Look it over", position_id=pump))["id"]
        _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=wo,
                      actions=[{"kind": "inspect", "finding": "degraded"}]))
        [f] = _ok(await _get(client, "work_order", wo))["follow_ups"]
        jobs = [_ok(await _do(client, "maintenance", "work_orders.raise_follow_up", work_order_id=wo, key=f["key"]))
                for _ in range(2)]
        return wo, jobs, _ok(await client.call_tool("maintenance", {"action": "guide", "args": {"topic": "run"}}))

    wo, (first, again), guide = _session(env["token"], flow)
    assert first["raised_from"]["id"] == wo and again["id"] == first["id"] and again["already_raised"] is True
    assert "work_orders.raise_follow_up" in str(guide)
