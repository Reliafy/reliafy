"""One job from the plan to the figures, over the app's own API, by the people of a team: its package's visit goes to
a group, is short of a part, waits for the order, is planned on the calendar for another day and taken; what its
checklist found raises a repair, with the asset's stops and the cause; and the Performance page says exactly that.
Each step reads what the step before wrote. All synthetic data, with the figures worked by hand."""

from datetime import date, datetime, timezone

import pytest

from backend.maintenance import daily, runtime
from backend.services import time_zones
from backend.tests.approvals_support import on_the_app

M = "/api/maintenance"


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


class Plant:
    """The team's workspace on a day that moves on: ``plant("eli", "POST", "/stops", {...})``."""

    def __init__(self, web, monkeypatch):
        self.web, self.day = web, "2026-10-01"
        monkeypatch.setattr(time_zones, "today", lambda zone=None: date.fromisoformat(self.day))
        monkeypatch.setattr(time_zones, "now", lambda: datetime.fromisoformat(f"{self.day}T20:00:00").replace(tzinfo=timezone.utc))

    def __call__(self, who, method, path, body=None):
        got = self.web.call(method, M + path, who, body)
        assert got.status_code == 200, (who, method, path, got.status_code, got.text)
        return got.json()

    def on(self, day):
        self.day = day
        return daily.run(self.web.db, runtime.get_store(), today=date.fromisoformat(day))


def _set_up(s):
    """Dana's plan: a pump serviced on the 12th of each month, done by the 14th, for the Fitters, with two seals."""
    site = s("dana", "POST", "/locations", {"name": "Works"})["id"]
    s.store = s("dana", "POST", "/locations", {"name": "Main store"})["id"]
    s.pump = s("dana", "POST", "/positions", {"name": "Feed pump", "location_id": site})["id"]
    s.seal = s("dana", "POST", "/parts", {"part_number": "S-100", "name": "Oil seal", "unit_cost": 40})["id"]
    s("dana", "POST", f"/parts/{s.seal}/stock", {"location_id": s.store, "delta": 1, "reason": "counted"})
    s("dana", "PUT", f"/locations/{site}/store", {"store_id": s.store})
    s("dana", "PUT", "/people/eli/rate", {"rate": 60})
    s.fitters = s("dana", "POST", "/approvals/groups", {"name": "Fitters", "people": ["alex", "eli"]})["groups"][0]["id"]
    task = s("dana", "POST", f"/positions/{s.pump}/tasks", {
        "name": "Service the pump", "interval": 1, "unit": "months", "checklist": [
            {"text": "Vibration, drive end", "kind": "number", "unit": "mm/s", "highest": 4.5}, "Guard in place"]})["id"]
    s("dana", "PATCH", f"/tasks/{task}", {"resources": {"spares": [{"part_id": s.seal, "qty": 2}]}})
    s.service = s("dana", "POST", "/packages", {"name": "Monthly service", "position_id": s.pump, "every": 1, "unit": "months",
                                                "day": 12, "tolerance": 2, "tasks": [task]})["id"]
    s("dana", "PUT", f"/usual/{s.service}", {"people": [{"group_id": s.fitters}], "priority": "high"})


def _day_of(s, job, **asked):
    """The day the calendar has a job on."""
    query = "&".join(f"{k}={v}" for k, v in {"start": "2026-10-01", "end": "2026-10-31", **asked}.items())
    return [d["on"] for d in s("alex", "GET", f"/calendar?{query}")["days"]
            for e in d["entries"] if (e["kind"], e["id"]) == ("job", job)]


def _mine(s, who, job):
    work = s(who, "GET", "/my-work")
    return next((w for key in ("late", "this_week", "later") for w in work[key] if w["id"] == job), None)


def _raised_for_the_group(s):
    assert s.on("2026-10-01")["work_orders"] == 1
    [job] = s("alex", "GET", "/work-orders")["work_orders"]
    assert (job["title"], job["due"], job["assignee"], job["priority"]) == ("Monthly service", "2026-10-12", "Fitters", "high")
    # In both fitters' work, and on its day on the calendar, narrowed to the group.
    assert _mine(s, "eli", job["id"]) and _mine(s, "alex", job["id"]) and not _mine(s, "dana", job["id"])
    assert _day_of(s, job["id"], person=f"group:{s.fitters}") == ["2026-10-12"]
    return job["id"]


def _short_ordered_and_received(s, job):
    [short] = _mine(s, "eli", job)["short_parts"]
    assert (short["part"]["part_number"], short["short"]) == ("S-100", 1)  # two wanted, one there
    order = s("dana", "POST", "/part-orders", {"part_id": s.seal, "location_id": s.store, "quantity": 3, "supplier": "Acme Seals",
                                               "expected": "2026-10-08"})["id"]
    assert "short_parts" not in _mine(s, "eli", job)  # it lands in time
    s.on("2026-10-08")
    assert s("alex", "POST", f"/part-orders/{order}/receive", {})["received"] == 3
    [row] = s("alex", "GET", f"/stores?part_id={s.seal}")["rows"]
    assert (row["on_hand"], row["needed"]) == (4, 2)


def _planned_and_taken(s, job):
    """Moved on the calendar to the day after it's due, inside its two days; then Eli takes it."""
    s("alex", "POST", "/work-orders/planned", {"work_order_ids": [job], "planned_for": "2026-10-13"})
    assert _day_of(s, job) == ["2026-10-13"]
    s.on("2026-10-13")
    s("eli", "POST", f"/work-orders/{job}/take")
    assert _mine(s, "eli", job) and not _mine(s, "alex", job)
    assert _day_of(s, job, person="eli") == ["2026-10-13"] and _day_of(s, job, person=f"group:{s.fitters}") == []


def _done_with_a_line_that_failed(s, job):
    """Two hours, two seals, a planned stop of two and a half hours, and more vibration than there should be."""
    [line] = s("eli", "GET", f"/work-orders/{job}")["lines"]
    vibration, guard = line["steps"]
    s("eli", "POST", f"/work-orders/{job}/checklist/{vibration}", {"value": 7.1, "note": "Rough at the drive end"})
    s("eli", "POST", f"/work-orders/{job}/checklist/{guard}", {"done": True})
    s("eli", "PUT", f"/work-orders/{job}/lines/{line['task_id']}", {"state": "done"})
    s("eli", "POST", f"/work-orders/{job}/labour", {"hours": 2, "uid": "eli"})
    s("eli", "POST", f"/work-orders/{job}/parts", {"part_id": s.seal, "quantity": 2, "from_location_id": s.store})
    s("eli", "POST", "/stops", {"work_order_id": job, "started": "2026-10-13T08:00:00Z", "ended": "2026-10-13T10:30:00Z", "planned": True})
    [found] = s("eli", "POST", f"/work-orders/{job}/close", {"notes": "Serviced"})["follow_ups"]
    repair = s("eli", "POST", f"/work-orders/{job}/follow-ups", {"key": found["key"]})
    assert (repair["type"], repair["raised_from"]["id"], repair["opened"]) == ("corrective", job, "2026-10-13")
    assert "7.1" in repair["notes"]  # says what was found
    return repair["id"]


def _repaired_with_its_cause(s, repair):
    """The day after: stopped for nine hours, Eli four of them and Acme two, one more seal, and why it failed."""
    s.on("2026-10-14")
    s("alex", "POST", "/work-orders/assign", {"work_order_ids": [repair], "people": [{"uid": "eli"}, {"name": "Acme Pumps"}]})
    s("eli", "POST", f"/work-orders/{repair}/labour", {"hours": 4, "uid": "eli"})
    s("eli", "POST", f"/work-orders/{repair}/labour", {"hours": 2, "who": "Acme Pumps", "rate": 95})
    s("eli", "POST", f"/work-orders/{repair}/parts", {"part_id": s.seal, "quantity": 1, "from_location_id": s.store})
    s("eli", "POST", "/stops", {"work_order_id": repair, "started": "2026-10-14T06:00:00Z", "ended": "2026-10-14T15:00:00Z"})
    closed = s("eli", "POST", f"/work-orders/{repair}/close", {"actions": [
        {"kind": "repair", "notes": "Bearing cap shimmed", "failure_mode_text": "Drive end loose", "cause": "installation"}]})
    assert [(a["kind"], a["cause"]) for a in closed["actions"]] == [("repair", "installation")]
    assert [x["hours"] for x in closed["stops"]] == [9]
    [row] = s("alex", "GET", f"/stores?part_id={s.seal}")["rows"]
    assert row["on_hand"] == 1  # 1, and 3 received, less the 3 used


def _figures(s, who):
    s.on("2026-10-15")
    asked = "start=2026-10-01&end=2026-10-15"
    read = s(who, "GET", f"/performance?{asked}")

    def behind(figure, **which):
        more = "".join(f"&{k}={v}" for k, v in which.items())
        return s(who, "GET", f"/performance/rows?{asked}&figure={figure}{more}")
    return read, {k: {p["key"]: p["value"] for p in x["parts"] if p["value"]} for k, x in read["figures"].items()}, behind


def _performance_says_the_same(s, job, repair):
    read, said, behind = _figures(s, "dana")
    assert said == {
        "visits": {"on_time": 1},  # due the 12th, on time to the 14th, done the 13th: its planned day decides nothing
        "overdue": {}, "deferred": {},
        "work": {"planned": 1, "unplanned": 1},
        "repair": {"hours": 6, "days": 1},  # Eli's 4 and Acme's 2; raised the 13th and closed the 14th
        "downtime": {"planned": 2.5, "unplanned": 9},
        "availability": {"failures": 1, "planned": 2.5, "unplanned": 9},  # the failure the repair named, with nothing fitted there
        "cost": {"labour": 550, "parts": 120},  # 2 h and 4 h at Eli's 60, 2 h at Acme's 95; 3 seals at 40
        "parts": {"quantity": 3, "cost": 120},
        "people": {"hours": 8}}
    # What each opens is the jobs above and nothing else, and comes to the same.
    for figure, jobs in {"visits": [job], "work": [job, repair], "repair": [repair], "downtime": [job, repair], "availability": [job, repair],
                         "cost": [job, repair], "parts": [job, repair], "people": [job, repair]}.items():
        rows = behind(figure)
        assert {r["work_order"]["id"] for r in rows["rows"]} == set(jobs) and rows["adds"] == said[figure], figure
    assert [(x["name"], x["hours"], x["visits"], x["closed"]) for x in read["figures"]["people"]["listed"]] == [
        ("Eli", 6, {"on_time": 1, "of": 1}, 2), ("Acme Pumps", 2, {"on_time": 0, "of": 0}, 0)]
    [asset] = read["assets"]
    assert (asset["name"], asset["downtime"], asset["cost"]["total"]) == ("Feed pump", {"unplanned": 9, "planned": 2.5}, 670)
    # Each job's own page has the same totals.
    assert sum(s("dana", "GET", f"/work-orders/{w}")["totals"]["total"] for w in (job, repair)) == 670


def _a_member_isnt_told_the_rate(s):
    read, said, _ = _figures(s, "alex")
    assert said["cost"] == {"labour": 190, "parts": 120}
    assert "Leaves out 6 h at private rates, which only whoever runs the workspace is told." in read["figures"]["cost"]["notes"]


def test_a_job_from_the_plan_to_the_figures(web, monkeypatch):
    s = Plant(web, monkeypatch)
    _set_up(s)
    job = _raised_for_the_group(s)
    _short_ordered_and_received(s, job)
    _planned_and_taken(s, job)
    repair = _done_with_a_line_that_failed(s, job)
    _repaired_with_its_cause(s, repair)
    _performance_says_the_same(s, job, repair)
    _a_member_isnt_told_the_rate(s)
    store = runtime.get_store()
    before = store.snapshot()
    store.rebuild()
    assert store.snapshot() == before
    _performance_says_the_same(s, job, repair)
