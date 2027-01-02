"""Work orders turned off by a workspace for itself (backend/maintenance/workspace_settings.py),
under the deployment's WORK_MANAGEMENT: off hides them and raises none, and keeps plans, schedules
and forecasts; on again, everything is as it was left. Each workspace has its own choice, with
nothing shared between two requests or two workspaces of the daily run."""

from __future__ import annotations

import ast
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.maintenance import daily, importer
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, WorkManagementOff, work_management_on
from backend.maintenance.store import GraphStore
from backend.tests.maintenance_people import (
    ENDED, LAPSED, M, MARK, MEMBER_FREE, MEMBER_PRO, OWNER, PRO, WORK, ask, deployment, routes, seed,
)

BACKEND = Path(__file__).resolve().parents[1]
TODAY = "2026-11-20"


@pytest.fixture
def store():
    return GraphStore(":memory:", PROJECTORS)


def _m(store, org="w-one", on=TODAY) -> Maintenance:
    m = Maintenance(store, org, "tester")
    m.today = lambda: on
    return m


def _plant(m) -> dict:
    """A pump with a task due soon, one in a package, and an open work order."""
    pump = m.create_position("Pump")["id"]
    m.fit(pump, None, {"name": "Pump set", "serial": "A1"}, "2024-01-01")
    seal = m.create_task(pump, "Check the seal", 3, "months", last_done="2026-08-25")["id"]
    oil = m.create_task(pump, "Change the oil", 6, "months", last_done="2026-06-01")["id"]
    package = m.create_package("Pump service", position_id=pump, every=6, unit="months", tasks=[oil])["id"]
    order = m.open_work_order(pump, "Noisy bearing")["id"]
    return {"pump": pump, "seal": seal, "oil": oil, "package": package, "order": order}


def _task(m, task_id) -> dict:
    return m._task_view(m.s.node(m.org, task_id, "Task"))


def _dates(m) -> dict:
    return {t["id"]: _task(m, t["id"])["next_due"] for t in m.s.nodes(m.org, "Task")}


# ---- off, and on again -------------------------------------------------------------------------

def test_off_hides_work_orders_and_keeps_the_plan(store):
    m = _m(store)
    ids = _plant(m)
    dates = _dates(m)
    assert m.workspace_settings() == {"work_orders": True, "available": True, "open_work_orders": 1}
    assert m.set_work_orders(False) == {"work_orders": False, "available": True, "open_work_orders": 1}
    assert not work_management_on(m) and work_management_on()
    for call in (lambda: m.open_work_order(ids["pump"], "Leak"), lambda: m.raise_package_visit(ids["package"]),
                 lambda: m.close_work_order(ids["order"])):
        with pytest.raises(WorkManagementOff, match="turned off in this workspace.*back on in Settings"):
            call()
    assert m.generate(400)["work_orders"] == []
    # The plan is as it was: every date, and the packages.
    assert _dates(m) == dates and all(dates.values())
    assert [p["name"] for p in m.packages()["packages"]] == ["Pump service"]
    # A reading past its alarm raises nothing.
    point = m.add_point(ids["pump"], "Vibration", "condition", "mm/s", alarm_above=7.0)["id"]
    m.record_reading(point, 9.0, TODAY)
    assert len(m.s.nodes(m.org, "WorkOrder")) == 1


def test_off_reaches_the_repair_jobs_lines_restarts_owed_visits_and_old_work(store):
    """Each of the other ways a work order is raised, changed or shown: refused, or with nothing to show."""
    m = _m(store)
    ids = _plant(m)
    job = m.open_work_order(ids["pump"], "Look at the seal", task_id=ids["seal"])["id"]
    m.close_work_order(ids["order"], [{"kind": "inspect", "finding": "degraded", "notes": "Weeping"}])
    [found] = m.work_order(ids["order"])["follow_ups"]
    monthly = m.create_package("Monthly", position_id=ids["pump"], every=1, unit="months", anchor="2026-12-01",
                               tasks=[m.create_task(ids["pump"], "Grease", 1, "months")["id"]])["id"]
    m.today = lambda: "2026-12-15"
    change = {"interval": 1, "unit": "months"}

    def shown():
        m._memo.clear()
        restart = m.restart_schedule("task", ids["seal"], "New seal", dry_run=True)
        return (len(restart["open_jobs"]), bool(m.package(monthly)["owed_visit"]),
                len(m.task_impact(ids["seal"], change)["tasks"][0]["jobs"]))

    assert shown() == (1, True, 1)
    m.set_work_orders(False)
    assert shown() == (0, False, 0)
    for refused in (lambda: m.raise_follow_up(ids["order"], found["key"]),
                    lambda: m.take_line_off(job, ids["seal"], "Not wanted"),
                    lambda: m.close_preview(job, []),
                    lambda: importer.run(m, [{"title": "Old work", "closed": "2020-11-09", "position": "Pump"}],
                                         kind="work_orders")):
        with pytest.raises(WorkManagementOff, match="turned off in this workspace.*back on in Settings"):
            refused()
    m.set_work_orders(True)
    assert shown() == (1, True, 1)


def test_off_refuses_a_moved_visit_and_keeps_the_setting_the_plan_and_its_drafts(store):
    """Defer and Skip are the visits': refused, in a draft too. What the next one counts from, a plan and a
    draft of changes are the plan's: they work, and leave the hidden work orders alone."""
    m = _m(store)
    ids = _plant(m)
    job = m.open_work_order(None, None, "preventive", ids["seal"])["id"]
    draft = m.open_draft("Seal less often", [
        {"do": "tasks.retire", "args": {"task_id": ids["seal"], "reason": "Monitored"}},
        {"do": "tasks.update", "args": {"task_id": ids["oil"], "instructions": "Use grade 46"}}])["id"]
    assert [j["id"] for j in m.preview_draft(draft)["jobs"]] == [job]
    m.set_work_orders(False)
    off = "turned off in this workspace.*back on in Settings"
    for target in (ids["seal"], ids["package"], job):
        assert m.visit(target)["can"] is False
        for move in (lambda t: m.defer_visit(t, "2027-01-15", "Shut"), lambda t: m.skip_visit(t, "Shut"), m.put_visit_back):
            with pytest.raises(WorkManagementOff, match=off):
                move(target)
    for do, args in (("visits.defer", {"target_id": ids["seal"], "to": "2027-01-15", "reason": "Shut"}),
                     ("visits.skip", {"target_id": ids["package"], "reason": "Shut"}),
                     ("work_orders.open", {"position_id": ids["pump"], "title": "Leak"})):
        with pytest.raises(Invalid, match=off):
            m.open_draft("Moves a visit", [{"do": do, "args": args}])
    assert m.set_task_counts_from(ids["seal"], "plan")["counts_from"]["value"] == "plan"
    page = m.plan_page(ids["pump"])
    assert page["year"]["jobs"] and all(p["open_work_order"] is None for p in page["packages"])
    seen = m.preview_draft(draft)
    assert seen["jobs"] == [] and m.issue_draft(draft)["status"] == "issued"
    assert store.node(m.org, ids["seal"]).get("retired")
    assert [store.node(m.org, x)["status"] for x in (job, ids["order"])] == ["open", "open"]


def test_on_again_loses_nothing(store):
    m = _m(store)
    ids = _plant(m)
    order, dates = m.work_order(ids["order"]), _dates(m)
    m.set_work_orders(False)
    m.set_work_orders(True)
    assert m.work_order(ids["order"]) == order and _dates(m) == dates
    assert [w["id"] for w in m.work_orders("open")] == [ids["order"]]
    # What came due while it was off is raised once, on the next run.
    raised = m.generate(400)["work_orders"]
    assert raised and not m.generate(400)["work_orders"]


def test_the_choice_is_in_the_log(store):
    m = _m(store)
    _plant(m)
    before = store.event_count(m.org)
    m.set_work_orders(True)  # as it is: nothing to record
    assert store.event_count(m.org) == before
    m.set_work_orders(False)
    m.set_work_orders(False)
    assert store.event_count(m.org) == before + 1
    kept = store.snapshot()
    store.rebuild()
    assert store.snapshot() == kept
    assert not work_management_on(_m(store))  # read afresh, as the next request does


def test_the_deployments_setting_is_the_ceiling(store, monkeypatch):
    m = _m(store)
    ids = _plant(m)
    monkeypatch.setattr(config, "WORK_MANAGEMENT", False)
    assert m.workspace_settings() == {"work_orders": False, "available": False, "open_work_orders": 1}
    with pytest.raises(Invalid, match="Work management is turned off: Reliafy is set up"):
        m.set_work_orders(True)
    with pytest.raises(WorkManagementOff, match="Work management is turned off: Reliafy is set up"):
        m.open_work_order(ids["pump"], "Leak")
    monkeypatch.setattr(config, "WORK_MANAGEMENT", True)
    assert work_management_on(m)


def test_it_takes_true_or_false(store):
    for value in (None, "off", 0, 1):
        with pytest.raises(Invalid, match="true or false"):
            _m(store).set_work_orders(value)


# ---- each workspace its own -----------------------------------------------------------------------

def test_one_workspaces_choice_is_not_anothers(store):
    one, two = _m(store, "w-one"), _m(store, "w-two")
    _plant(one), _plant(two)
    one.set_work_orders(False)
    assert not work_management_on(one) and work_management_on(two)
    assert two.open_work_order(two.s.nodes(two.org, "Position")[0]["id"], "Leak")
    with pytest.raises(WorkManagementOff):
        one.open_work_order(one.s.nodes(one.org, "Position")[0]["id"], "Leak")


def test_requests_at_the_same_time_each_have_their_own(store):
    """Many threads, two workspaces, one with work orders off: no answer ever crosses."""
    for org, on in (("w-on", True), ("w-off", False)):
        m = _m(store, org)
        m.create_position("Pump")
        m.set_work_orders(on)
    wrong, start = [], threading.Barrier(8)

    def ask(org, expected):
        start.wait()
        for _ in range(50):
            if work_management_on(_m(store, org)) is not expected:
                wrong.append(org)

    threads = [threading.Thread(target=ask, args=(("w-on", True) if i % 2 else ("w-off", False),)[0])
               for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not wrong


#: Where the deployment's own setting is what's asked, with no workspace to ask about.
DEPLOYMENT_WIDE = {
    "config.py", "main.py", "maintenance/core/errors.py", "maintenance/access.py", "maintenance/workspace_settings.py",
    "maintenance/mcp_tools/shared.py", "mcp/actions/library.py", "routers/maintenance/_base.py", "routers/search.py",
}


def test_every_other_call_names_its_workspace():
    """``work_management_on()`` with nothing in it is the deployment's answer alone: anything that has
    a workspace passes it, or that workspace's choice would be missed there."""
    bare = set()
    for path in BACKEND.rglob("*.py"):
        name = path.relative_to(BACKEND).as_posix()
        if name.startswith("tests/"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and not node.args and not node.keywords
                    and getattr(node.func, "id", getattr(node.func, "attr", "")) == "work_management_on"):
                bare.add(name)
    assert bare <= DEPLOYMENT_WIDE, f"pass the Maintenance: work_management_on(m) ({sorted(bare - DEPLOYMENT_WIDE)})"


# ---- in the app: who may choose, and what the others see ---------------------------------------------

@pytest.fixture
def on(monkeypatch):
    d = deployment(monkeypatch, True)
    try:
        yield d | {"client": TestClient(d["app"], raise_server_exceptions=False)}
    finally:
        d["app"].dependency_overrides.clear()


def _set(d, uid, team, value):
    return d["client"].patch(f"{M}/settings", json={"work_orders": value}, headers=d["as_"](uid, team))


def test_who_may_turn_work_orders_off(on):
    seed(Maintenance(on["store"], "team:t-live", OWNER))
    seed(Maintenance(on["store"], "team:t-frozen", LAPSED))
    seed(Maintenance(on["store"], ENDED, ENDED))
    assert _set(on, PRO, None, False).json()["work_orders"] is False
    refused = _set(on, MEMBER_PRO, "t-live", False)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Only the team's owner can turn work orders on or off."
    for uid, team, code in ((MEMBER_FREE, "t-live", "member_pro_required"), (LAPSED, "t-frozen", "team_frozen"),
                            (ENDED, None, "maintenance_ended")):
        got = _set(on, uid, team, False)
        assert (got.status_code, got.json()["code"]) == (402, code)
        assert not on["client"].get(f"{M}/settings", headers=on["as_"](uid, team)).json()["can_set_work_orders"]
    done = _set(on, OWNER, "t-live", False).json()
    assert done["work_orders"] is False and done["can_set_work_orders"] and done["open_work_orders"] == 1
    # The team's choice is the team's: every member sees it, nobody's own workspace changes.
    for uid in (MEMBER_PRO, MEMBER_FREE):
        there = on["as_"](uid, "t-live")
        assert on["client"].get(f"{M}/access", headers=there).json()["work_orders"] is False
        assert on["client"].get(f"{M}/work-orders", headers=there).status_code == 409
    mine = on["client"].get(f"{M}/access", headers=on["as_"](MEMBER_PRO)).json()
    assert mine["work_orders"] is True
    assert _set(on, OWNER, "t-live", True).json()["work_orders"] is True
    assert on["client"].get(f"{M}/work-orders", headers=on["as_"](MEMBER_FREE, "t-live")).status_code == 200


def test_search_and_home_leave_them_out(on):
    seed(Maintenance(on["store"], PRO, PRO))

    def kinds():
        got = on["client"].get("/api/search?q=Zanzibar", headers=on["as_"](PRO)).json()
        return {g["kind"] for g in got["groups"]}

    assert "work_order" in kinds()
    _set(on, PRO, None, False)
    assert "work_order" not in kinds() and "position" in kinds()
    assert on["client"].get(f"{M}/overview", headers=on["as_"](PRO)).json()["open_work_orders"] == []
    assert on["client"].get("/api/home/summary", headers=on["as_"](PRO)).status_code == 200


#: What a route's address does that isn't the work orders' but would change the walk under it.
SWITCHES = {f"{M}/settings"}
#: Where work already done stays in the record (closed work orders; the pages hide their panels), and the log.
RECORD = (f"{M}/positions/{{position_id}}", f"{M}/tasks/{{task_id}}/explain", f"{M}/events")


def test_every_route_with_work_orders_off(on):
    """No page shows one, nothing raises or changes one, and a route that is theirs says why."""
    from backend.routers.maintenance import _base

    ids = seed(Maintenance(on["store"], PRO, PRO))
    _set(on, PRO, None, False)
    headers, c, store = on["as_"](PRO), on["client"], on["store"]
    is_open, done = f"{MARK} fix the seal".encode(), WORK.encode()

    def orders():
        return store.nodes(PRO, "WorkOrder"), sum(
            e["type"].startswith("work_order.") for e in store.events(PRO, 10_000))

    before, theirs, wrong = orders(), 0, []
    # The reads first: a change under the walk may take away what they'd show.
    found = sorted(((r, method) for r in routes(on["app"]) for method in r.methods - {"HEAD"}
                    if r.path not in SWITCHES), key=lambda x: x[1] != "GET")
    for r, method in found:
        got = ask(c, method, r.path, ids, headers)
        gated = _base._work_management_on in {d.call for d in r.dependant.dependencies}
        theirs += gated
        if got.status_code >= 500 or (gated and (got.status_code != 409 or "turned off" not in got.json()["detail"])):
            wrong.append((method, r.path, got.status_code, got.text[:120]))
        elif (is_open in got.content and r.path != f"{M}/events") or (
                done in got.content and not r.path.startswith(RECORD)):
            wrong.append((method, r.path, "shows one"))
        if method != "GET" and orders() != before:
            wrong.append((method, r.path, "changed one"))
            before = orders()
    assert not wrong, "\n".join(map(str, wrong))
    assert theirs > 15


# ---- the daily run ----------------------------------------------------------------------------------

@pytest.fixture
def sent(monkeypatch):
    from backend.services import email as email_service

    out = []
    monkeypatch.setattr(email_service, "send", lambda to, subject, body, **k: out.append((to, subject, body)))
    monkeypatch.setattr(email_service, "enabled", lambda: True)
    return out


def _due(d, org, uid):
    """A task due now, so the run has something to raise."""
    m = Maintenance(d["store"], org, uid)
    pump = m.create_position("Pump")["id"]
    return m.create_task(pump, "Check the seal", 3, "months", last_done="2026-01-05")["id"]


def _orders(d, org) -> int:
    return d["store"].count(org, "WorkOrder")


def _run(d, day):
    from datetime import date

    return daily.run(d["db"], d["store"], today=date.fromisoformat(day))


def test_the_run_over_many_workspaces(on, sent):
    """One with Pro, one with work orders off, one whose plan ended, a team's, a team whose owner's Pro
    ended: each has its own answer, whatever came before it."""
    other = "u-other"
    on["db"].users.insert_one({"_id": other, "email": "other@example.org", "email_verified": True, "plan": "pro"})
    for org, uid in ((PRO, PRO), (other, other), (ENDED, ENDED), ("team:t-live", OWNER), ("team:t-frozen", LAPSED)):
        _due(on, org, uid)
    Maintenance(on["store"], PRO, PRO).set_work_orders(False)
    result = _run(on, "2026-12-01")
    assert result["orgs"] == 3 and result["paused"] == 2 and "failed" not in result
    assert {org: _orders(on, org) for org in (PRO, other, ENDED, "team:t-live", "team:t-frozen")} == {
        PRO: 0, other: 1, ENDED: 0, "team:t-live": 1, "team:t-frozen": 0}
    # A team's work is raised; nobody in it is emailed. The other person is, about their own.
    assert [to for to, _, _ in sent] == ["other@example.org"]


def test_a_plan_back_raises_what_is_due_once(on, sent):
    task = _due(on, ENDED, ENDED)
    due = _task(Maintenance(on["store"], ENDED, ENDED), task)["next_due"]
    for day in ("2026-12-01", "2026-12-02", "2027-06-01"):
        assert _run(on, day)["paused"] == 1
    assert _orders(on, ENDED) == 0 and _task(Maintenance(on["store"], ENDED, ENDED), task)["next_due"] == due
    on["db"].users.update_one({"_id": ENDED}, {"$set": {"plan": "pro"}})
    for day in ("2027-06-02", "2027-06-03"):
        _run(on, day)
    assert _orders(on, ENDED) == 1  # one for the task, not one for every date that went by


def test_with_the_setting_off_the_run_is_as_before(monkeypatch, sent):
    d = deployment(monkeypatch, False)
    try:
        for org, uid in ((PRO, PRO), (ENDED, ENDED), ("team:t-frozen", LAPSED)):
            _due(d, org, uid)
        result = _run(d, "2026-12-01")
        assert result["orgs"] == 3 and "paused" not in result and result["work_orders"] == 3
        assert not sent  # none of them is someone Maintenance is open to
    finally:
        d["app"].dependency_overrides.clear()


def test_field_reports_are_looked_at_in_every_workspace_on_its_own_day(on):
    from backend.maintenance import captures

    asked = []
    for org in (PRO, ENDED, "team:t-live", "team:t-frozen"):
        Maintenance(on["store"], org, "x").create_location("Site")
    store = on["store"]
    store.orgs_with = lambda label: [PRO, ENDED, "team:t-live", "team:t-frozen"] if label == "Capture" else []
    on["db"].teams.update_one({"_id": "t-live"}, {"$set": {"time_zone": "Australia/Brisbane"}})

    class Noted(captures.Captures):
        def expire_due(self):
            asked.append((self.m.org, self.m.time_zone))
            return 0

    original, captures.Captures = captures.Captures, Noted
    try:
        assert captures.retention_run(store, None, None, on["db"])["orgs"] == 4
    finally:
        captures.Captures = original
    assert asked == [(PRO, None), (ENDED, None), ("team:t-live", "Australia/Brisbane"), ("team:t-frozen", None)]


def test_who_the_digest_could_reach(on, monkeypatch, sent):
    from backend.services import email as email_service

    pro = {**on["db"].users.find_one({"_id": PRO}), "uid": PRO}
    assert [p["uid"] for p in daily.people_to_email(on["db"], PRO)] == [PRO]
    assert daily.people_to_email(on["db"], "team:t-live") == []
    assert daily.people_to_email(on["db"], ENDED) == []
    assert daily.digest_for(PRO, pro) and not daily.digest_for("team:t-live", pro)
    assert not daily.digest_for(PRO, {"uid": PRO})  # no address
    settings = on["client"].get(f"{M}/settings", headers=on["as_"](PRO)).json()
    assert settings["digest"] and settings["digest_available"]
    monkeypatch.setattr(email_service, "enabled", lambda: False)
    assert not daily.digest_for(PRO, pro)
