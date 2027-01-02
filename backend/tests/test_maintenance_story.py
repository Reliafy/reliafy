"""One pump's year over the app's own API, end to end: a failure mode decided with an interval by hours and a
calendar limit, its task in a 500 h service, the work order the daily run raises, a problem found on one line,
the repair job raised from it, the next visit, the failure in the life data and the ranking, what the task
came to, and an overhaul that starts the service again. Each step reads what the step before wrote. Told twice:
by somebody on their own, and in a team where every change to the plan waits for a yes, which changes nothing in
it. All synthetic data."""

from datetime import date

import pytest

from backend.maintenance import daily, runtime
from backend.services import time_zones
from backend.tests.approvals_support import on_the_app
from backend.tests.test_maintenance_write_access import UID, api  # noqa: F401

M = "/api/maintenance"


class Site:
    """The app as one person uses it, on a day that moves on."""

    org = UID

    def __init__(self, client, db, monkeypatch):
        self.client, self.db = client, db
        self.day = "2026-01-05"
        monkeypatch.setattr(time_zones, "today", lambda zone=None: date.fromisoformat(self.day))

    def __call__(self, method, path, body=None):
        got = self.client.request(method, M + path, **({} if body is None else {"json": body}))
        assert got.status_code == 200, (method, path, got.status_code, got.text)
        return got.json()

    def on(self, day, hours=None):
        """The day it is now, with the hours counter read; then the day's own run."""
        self.day = day
        if hours is not None:
            self("POST", f"/points/{self.meter}/readings", {"value": hours, "on": day})
        return daily.run(self.db, runtime.get_store(), today=date.fromisoformat(day))

    def row(self, name):
        return next(t for t in self("GET", f"/packages/{self.service}")["tasks"] if t["name"] == name)

    def visits(self):
        return [(v["on"], v.get("hours")) for v in self("GET", f"/packages/{self.service}")["next_visits"][:3]]


class HeldSite(Site):
    """The same as Alex in a team whose rule covers every change to the plan: each is held, sent, and made when Eli
    says yes; nothing else is. ``asked``: what was sent, by its path."""

    def __init__(self, web, monkeypatch):
        super().__init__(web.client, web.db, monkeypatch)
        self.web, self.org, self.asked = web, web.org, []
        web.rule("plan_change")

    def __call__(self, method, path, body=None):
        if method == "GET":
            got = self.web.call(method, M + path, "alex")
            assert got.status_code == 200, (path, got.status_code, got.text)
            return got.json()
        got = self.web.call(method, M + path, "alex", body)
        if got.status_code != 409:
            assert got.status_code == 200, (method, path, got.status_code, got.text)
            return got.json()
        got = self.web.call(method, M + path, "alex", body, headers={"X-Approval": "send"})
        assert got.status_code == 202, (method, path, got.text)
        request = got.json()["sent_for_approval"]
        self.asked.append(path.split("/")[-1])
        got = self.web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
        assert got.status_code == 200 and got.json()["done"] is True, (method, path, got.text)
        return self.made(path)

    def made(self, path):
        """What the screen reads once it's made: the page it was on, or the record it made."""
        if path.endswith("/restarts"):
            return self("GET", path)
        if path.endswith("/decision"):
            return self.web.m().rcm_mode(path.split("/")[2])
        issued = [p for t, p in self.web.events() if t == "plan_draft.issued"][-1]
        return {"id": issued["events"][0]["payload"]["id"]}


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture(params=["on your own", "with a rule on the plan"])
def site(request, monkeypatch):
    if request.param == "on your own":
        api = request.getfixturevalue("api")  # noqa: F811
        s = Site(api["client"], api["db"], monkeypatch)
    else:
        s = HeldSite(request.getfixturevalue("web"), monkeypatch)
    s.pump = s("POST", "/positions", {"name": "Feed pump"})["id"]
    s("POST", f"/positions/{s.pump}/fit", {"new_item": {"name": "Pump set", "serial": "FP-1"}, "on": s.day})
    s.meter = s("POST", f"/positions/{s.pump}/points", {"name": "Hours run", "kind": "counter", "unit": "hours"})["id"]
    s("POST", f"/points/{s.meter}/readings", {"value": 0, "on": s.day})
    s("PUT", "/trade-rates", {"trade": "Fitter", "rate": 100})
    return s


def _decide(s):
    function = s("POST", f"/positions/{s.pump}/functions", {"text": "Pump water at 10 L/s"})["id"]
    failure = s("POST", f"/functions/{function}/failures", {"text": "Pumps no water"})["id"]
    s.mode = s("POST", f"/positions/{s.pump}/failure-modes", {"text": "Seal worn", "functional_failure_id": failure})["id"]
    decided = s("PUT", f"/failure-modes/{s.mode}/decision", {"consequence": "operational", "decision": {
        "outcome": "on_condition", "task": "Check the seal", "interval": 500, "interval_unit": "hours",
        "also_interval": 6, "also_unit": "months"}})
    s.seal = decided["decision"]["task_id"]
    return decided["decision"]


def _service(s):
    s.oil = s("POST", f"/positions/{s.pump}/tasks", {"name": "Change the oil", "interval": 500, "unit": "hours"})["id"]
    s.service = s("POST", "/packages", {"name": "500 h service", "position_id": s.pump, "every": 500, "unit": "hours",
                                        "tasks": [s.seal, s.oil]})["id"]


def _raised(s):
    """The daily run's work order for the first service, 500 h."""
    assert s.on("2026-01-12", 110)["work_orders"] == 0  # 500 h is more than two weeks off
    assert s.on("2026-01-26", 330)["work_orders"] == 1
    [wo] = s("GET", "/work-orders")["work_orders"]
    return wo["id"]


def _visit(s, wo):
    """The visit: the oil done, the seal check done with a problem."""
    s.on("2026-02-06", 505)
    s("PUT", f"/work-orders/{wo}/lines/{s.oil}", {"state": "done"})
    s("PUT", f"/work-orders/{wo}/lines/{s.seal}", {"state": "problem", "finding": {
        "kind": "inspect", "finding": "degraded", "failure_mode_id": s.mode, "notes": "Weeping at the gland"}})
    s("POST", f"/work-orders/{wo}/labour", {"hours": 2, "who": "Ana", "rate": 100})
    return s("POST", f"/work-orders/{wo}/close", {"notes": "Serviced"})


def _repair(s, closed):
    """The repair job for what the visit found: the pump is changed for a spare."""
    [found] = closed["follow_ups"]
    job = s("POST", f"/work-orders/{closed['id']}/follow-ups", {"key": found["key"]})["id"]
    s.on("2026-02-09", 550)
    s("POST", f"/work-orders/{job}/labour", {"hours": 5, "who": "Ana", "rate": 100})
    return s("POST", f"/work-orders/{job}/close", {"actions": [{
        "kind": "replace", "failure_mode_id": s.mode, "finding": "found_failed", "notes": "Seal gone",
        "new_item": {"name": "Pump set", "serial": "FP-2"}}]})


def test_from_the_decision_to_the_overhaul(site):
    s = site
    decision = _decide(s)
    assert (decision["interval"], decision["interval_unit"], decision["also_interval"], decision["also_unit"]) == (
        500, "hours", 6, "months")

    # Its task, with both limits; in the service, which visits it every 500 h.
    [task] = s("GET", f"/failure-modes/{s.mode}/tasks")["tasks"]
    assert (task["id"], task["interval"], task["also_interval"], task["also_unit"]) == (s.seal, 500, 6, "months")
    _service(s)
    s.on("2026-01-06", 16)
    assert s.row("Check the seal")["own_limit"] is None  # 500 h comes well inside its 6 months

    # The daily run raises the 500 h service, both tasks on it, once.
    wo = _raised(s)
    job = s("GET", f"/work-orders/{wo}")
    assert (job["title"], job["type"], job["due"]) == ("500 h service", "preventive", "2026-02-05")
    assert {x["name"] for x in job["lines"]} == {"Check the seal", "Change the oil"}
    assert s.on("2026-01-27")["work_orders"] == 0
    assert s.visits()[1][1] == 1000

    # Done with a problem, and closed: the repair it needs is offered, and the next visit is 1,000 h.
    closed = _visit(s, wo)
    assert {x["name"]: x["state"] for x in closed["lines"]} == {"Check the seal": "problem", "Change the oil": "done"}
    assert [(x["finding"], x["line"], x["work_order"]) for x in closed["follow_ups"]] == [("degraded", "Check the seal", None)]
    assert s.visits()[0] == ("2026-03-09", 1000)
    for name in ("Check the seal", "Change the oil"):
        row = s.row(name)
        assert (row["last_done"], row["next_due"], row["owed"]) == ("2026-02-06", "2026-03-09", False)
    before, _ = _dialog(s)
    assert (before["next_due"], before["next_at_reading"]) == ("2026-03-09", 1000)

    # The repair job, linked both ways; it changes the pump.
    done = _repair(s, closed)
    assert done["raised_from"]["id"] == wo and done["totals"]["total"] == 500
    [follow_up] = s("GET", f"/work-orders/{wo}")["follow_ups"]
    assert (follow_up["work_order"]["id"], follow_up["work_order"]["status"]) == (done["id"], "closed")

    # The service goes on as it was: the visit is still at 1,000 h, and nobody did its tasks that day.
    assert s.visits()[0] == ("2026-03-09", 1000)
    assert {s.row(name)["last_done"] for name in ("Check the seal", "Change the oil")} == {"2026-02-06"}

    _the_failure_is_on_record(s)
    _the_task_says_what_it_came_to(s, wo)
    _the_overhaul_restarts_the_service(s)
    if isinstance(s, HeldSite):  # the plan was asked about, and none of the work
        assert s.asked == ["failures", "failure-modes", "decision", "tasks", "packages", "tasks", "restarts"]


def _dialog(s):
    """The change dialog's two sides for the seal check, at half as often."""
    [row] = s("POST", f"/tasks/{s.seal}/impact", {"interval": 1000, "unit": "hours"})["tasks"]
    return row["before"], row["after"]


def _the_failure_is_on_record(s):
    """In the life data of what was fitted, by the calendar and by hours run, and under its failure mode."""
    lives = s("GET", f"/positions/{s.pump}")["life_data"]
    assert [(x["x"], x["c"], x["failure_mode"]) for x in lives] == [(35, 0, "Seal worn"), (0, 1, None)]
    ranked = s("GET", f"/failure-ranking?position_id={s.pump}&group_by=failure_mode&window=all")["rows"]
    assert [(x["name"], x["link"]["id"], x["failures"]) for x in ranked] == [("Seal worn", s.mode, 1)]


def _the_task_says_what_it_came_to(s, wo):
    work = s("GET", f"/tasks/{s.seal}/lsa")["last_work"]
    assert work == {"work_order": {"id": wo, "number": 1}, "on": "2026-02-06", "problem": True, "tasks": 2, "hours": 2,
                    "cost": 200}


def _the_overhaul_restarts_the_service(s):
    overhaul = s("POST", f"/positions/{s.pump}/tasks", {"name": "Overhaul the pump", "interval": 4, "unit": "years"})["id"]
    linked = s("PUT", f"/tasks/{overhaul}/restarts", {"links": [{"kind": "package", "id": s.service}]})
    assert linked["words"] == "Finishing it restarts 500 h service"
    job = s("POST", "/work-orders", {"position_id": s.pump, "title": "Overhaul", "type": "preventive", "task_id": overhaul})["id"]
    assert s.on("2026-03-02", 860)["work_orders"] == 1  # the 1,000 h service, raised before anyone knew
    raised = s("GET", f"/packages/{s.service}")["open_work_order"]
    assert (raised["number"], raised["visit_on"]) == (4, "2026-03-11")

    # Closing it says what will move, and offers to cancel the service it makes unneeded.
    preview = s("POST", f"/work-orders/{job}/close/preview", {})
    [move] = preview["restarted"]
    assert (move["name"], [x["number"] for x in preview["open_jobs"]]) == ("500 h service", [4])
    s("POST", f"/work-orders/{job}/close", {"restarts": {"cancel": preview["open_jobs"]}})
    assert s("GET", f"/work-orders/{raised['id']}")["status"] == "cancelled"

    # 500 h on from the overhaul's 860 h, for both tasks, the task's own page, the dialog and the daily run.
    assert s.visits() == [("2026-04-03", 1360), ("2026-05-06", 1860), ("2026-06-07", 2360)]
    assert {s.row(name)["next_due"] for name in ("Check the seal", "Change the oil")} == {"2026-04-03"}
    assert s("GET", f"/tasks/{s.seal}/lsa")["task"]["next"]["on"] == "2026-04-03"
    before, after = _dialog(s)
    assert (before["next_due"], after["next_due"]) == ("2026-04-03", "2026-04-03") and "late" not in before
    assert s.on("2026-03-03")["work_orders"] == 0
    assert s.on("2026-03-23", 1190)["work_orders"] == 1
    [service] = [w for w in s("GET", "/work-orders")["work_orders"] if w["status"] == "open"]
    assert service["title"] == "500 h service" and s("GET", f"/work-orders/{service['id']}")["due"] == s.visits()[0][0]


def test_the_log_replays_to_the_same_story(site):
    s = site
    _decide(s)
    _service(s)
    _repair(s, _visit(s, _raised(s)))
    _the_overhaul_restarts_the_service(s)
    store = runtime.get_store()
    before = store.snapshot()
    store.rebuild()
    assert store.snapshot() == before and store.events(s.org, 1)
