"""Work packages read together: an asset's packages as RePyability's Strategy, and the visits and
totals when their visits meet (strategy_visits.py). Read only: nothing stored. All synthetic data.

The hand-worked case is a conveyor drive in 2027: a monthly inspection on the first Monday (3 days
either side, call-out 150, one task 80 and 1 h), a quarterly service every 3 months from 15 Feb
counted from the last visit (30 days early, 14 late, call-out 400, one task 900 and 6 h, 4 h out of
use) and an annual overhaul on the first Tuesday of November (call-out 2,500, one task 12,000 and
60 h, a 48 h shutdown) that covers both. By hand: the overhaul on Tue 2 Nov; the quarterly held 15
Feb, 15 May and 15 Aug and covered on 2 Nov (due 15 Nov, 13 days early); the monthly's 1 Nov visit
covered on 2 Nov (1 day late); 15 stops against 17 on their own, cost 20,930 against 22,460, labour
89 h against 96 h, out of use 60 h against 64 h.
"""

from datetime import date

import pytest

from backend.maintenance import schedule, service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import api  # noqa: F401

needs_library = pytest.mark.skipif(
    schedule.Strategy is None,
    reason="The installed RePyability has no repyability.schedule.Strategy (Package, PackageTask): it comes with "
           "the release after 0.21.")


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2027, 1, 1)

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: clock.day)
    return clock


@pytest.fixture()
def m(today):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-sv", "tester")


def _task(m, pos, name, every, unit, cost=None, hours=None, downtime=None):
    t = m.create_task(pos, name, every, unit)["id"]
    if cost is not None:
        m.set_task_cost(t, cost)
    resources = {}
    if hours is not None:
        resources["labour"] = [{"trade": "Fitter", "people": 1, "hours": hours}]
    if downtime is not None:
        resources["access"] = {"downtime_hours": downtime, "permits": []}
    if resources:
        m.set_task_resources(t, resources)
    return t


def _drive(m):
    drive = m.create_position("Conveyor drive")["id"]
    gearbox = m.create_position("Gearbox", parent_id=drive)["id"]
    look = _task(m, gearbox, "Inspect", 1, "months", cost=80, hours=1)
    service_ = _task(m, gearbox, "Service", 3, "months", cost=900, hours=6, downtime=4)
    rebuild = _task(m, gearbox, "Overhaul", 1, "years", cost=12_000, hours=60)
    monthly = m.create_package("Monthly inspection", position_id=drive, every=1, unit="months", weekday="monday",
                               nth=1, anchor="2027-01-01", tolerance=3, tasks=[look])["id"]
    quarterly = m.create_package("Quarterly service", position_id=drive, timing="from_last_visit", every=3,
                                 unit="months", anchor="2027-02-15", tolerance=14, tasks=[service_])["id"]
    overhaul = m.create_package("Annual overhaul", position_id=drive, every=1, unit="years", weekday="tuesday",
                                nth=1, month=11, anchor="2027-01-01", tasks=[rebuild])["id"]
    for pid, cost in ((monthly, 150), (quarterly, 400), (overhaul, 2_500)):
        m.set_package_visit_cost(pid, cost)
    m.set_package_shutdown(overhaul, {"duration_hours": 48})
    return {"drive": drive, "gearbox": gearbox, "monthly": monthly, "quarterly": quarterly, "overhaul": overhaul,
            "tasks": {"look": look, "service": service_, "rebuild": rebuild}}


def _linked(m, d):
    m.set_package_overlap(d["monthly"], early_days=3)
    m.set_package_overlap(d["quarterly"], early_days=30)
    m.set_package_overlap(d["overhaul"], covers=[d["quarterly"], d["monthly"]])


@needs_library
def test_the_hand_worked_year(m):
    d = _drive(m)
    _linked(m, d)
    out = m.package_strategy_visits(d["gearbox"], months=12)
    assert out["start"] == "2027-01-01" and out["end"] == "2027-12-31" and out["asset"]["id"] == d["drive"]
    stops = {s["date"]: s for s in out["stops"]}
    nov = stops["2027-11-02"]
    assert [v["package"]["name"] for v in nov["held"]] == ["Annual overhaul"]
    covered = {c["package"]["name"]: c for c in nov["covered"]}
    assert covered["Quarterly service"]["due"] == "2027-11-15" and covered["Quarterly service"]["days"] == -13
    assert covered["Monthly inspection"]["due"] == "2027-11-01" and covered["Monthly inspection"]["days"] == 1
    assert covered["Quarterly service"]["by"]["id"] == d["overhaul"]
    assert nov["cost"] == 14_500 and nov["hours"] == 60 and nov["downtime"] == 48
    quarterly = [s["date"] for s in out["stops"] if any(v["package"]["id"] == d["quarterly"] for v in s["held"])]
    assert quarterly == ["2027-02-15", "2027-05-15", "2027-08-15"]
    assert "2027-11-01" not in stops and "2027-11-15" not in stops
    t = out["totals"]
    assert (t["strategy"]["stops"], t["each_on_its_own"]["stops"]) == (15, 17)
    assert (t["strategy"]["cost"], t["each_on_its_own"]["cost"]) == (20_930, 22_460)
    assert (t["strategy"]["hours"], t["each_on_its_own"]["hours"]) == (89, 96)
    assert (t["strategy"]["downtime"], t["each_on_its_own"]["downtime"]) == (60, 64)
    assert t["difference"] == {"stops": -2, "visit_cost": -550, "task_cost": -980, "cost": -1_530, "hours": -7,
                               "downtime": -4}
    # The monthly inspection gives no hours out of use: named, not counted as 0.
    assert out["not_counted"]["no_downtime"] == [{"id": d["monthly"], "name": "Monthly inspection"}]
    assert out["not_counted"]["no_cost"] == [] and out["not_counted"]["no_hours"] == []
    each = {p["package"]["name"]: p for p in out["by_package"]}
    assert each["Quarterly service"] | {} == {**each["Quarterly service"], "due": 4, "held": 3, "covered": 1,
                                              "most_early_days": 13, "most_late_days": 0, "longest_gap_days": 92}
    assert each["Quarterly service"]["next_due"] == "2028-02-02"  # counted again from the visit that covered it
    assert each["Monthly inspection"]["held"] == 11 and each["Monthly inspection"]["most_late_days"] == 1
    assert each["Monthly inspection"]["longest_gap_days"] == 35
    months = {x["month"]: x for x in out["by_month"]}
    assert len(months) == 12
    assert months["2027-11"]["strategy"] == {"stops": 1, "visit_cost": 2_500, "task_cost": 12_000, "cost": 14_500,
                                             "hours": 60, "downtime": 48}
    assert months["2027-11"]["each_on_its_own"]["stops"] == 3 and months["2027-11"]["each_on_its_own"]["cost"] == 16_030
    assert months["2027-02"]["strategy"]["cost"] == 1_530
    assert sum(x["strategy"]["cost"] for x in out["by_month"]) == 20_930
    # The overhaul (fixed dates) keeps; the quarterly (from the last visit) restarts: by its timing.
    clocks = {p["name"]: p["clock"] for p in out["packages"]}
    assert clocks == {"Annual overhaul": "keep", "Quarterly service": "restart", "Monthly inspection": "keep"}
    assert any("4 h a visit" in n for n in out["notes"])  # out of use from the task's downtime, said


@needs_library
def test_with_no_links_the_totals_are_each_on_its_own(m):
    d = _drive(m)
    out = m.package_strategy_visits(d["drive"])
    t = out["totals"]
    assert t["strategy"] == t["each_on_its_own"]
    assert t["strategy"]["stops"] == 17 and t["strategy"]["cost"] == 22_460
    assert all(v == 0 for v in t["difference"].values())


def _app_dates(m, pid, end):
    root = m.s.node(m.org, pid)
    return [(v["on"], set(v["task_ids"])) for v in m._package_next_visits(root, 60) if v["on"] and v["on"] <= end]


def _adapter_dates(out, pid):
    dates = []
    for s in out["stops"]:
        for v in s["held"]:
            if v["package"]["id"] == pid:
                dates.append((v["on"], {t["id"] for t in v["tasks"]}))
    return dates


@needs_library
def test_with_no_links_each_package_keeps_todays_dates(m, today):
    """Every package's visits (and the tasks on each) from the adapter are today's _package_next_visits:
    fixed dates, counted from the last visit (after a closed visit), a layer, every-Nth, a season."""
    plant = m.create_position("Plant")["id"]
    pump = m.create_position("Pump", parent_id=plant)["id"]
    t = {k: _task(m, pump, k, 1, "weeks", cost=10, hours=0.5) for k in (
        "Walk round", "Grease", "Sample oil", "Change filter", "Clean screens", "Check guards", "Hose down")}
    weekly = m.create_package("Weekly round", position_id=plant, every=1, unit="weeks", weekday="saturday",
                              anchor="2027-01-01", tasks=[t["Walk round"], {"task_id": t["Sample oil"],
                                                                           "visit_rule": "nth", "every_nth": 3}])["id"]
    # A layer: the first Saturday of the month, on the weekly's Saturdays (not every Nth of them).
    m.create_package("Monthly extras", parent_id=weekly, every=1, unit="months", weekday="saturday", nth=1,
                     anchor="2027-01-01", tasks=[t["Check guards"]])
    by_last = m.create_package("Filter change", position_id=plant, timing="from_last_visit", every=6, unit="weeks",
                               anchor="2027-01-06", tasks=[t["Change filter"], {"task_id": t["Grease"],
                                                                                "visit_rule": "nth",
                                                                                "every_nth": 2}])["id"]
    seasonal = m.create_package("Summer screens", position_id=plant, every=2, unit="weeks", weekday="monday",
                                anchor="2027-01-01", season={"months": [11, 12, 1, 2, 3]},
                                tasks=[t["Clean screens"]])["id"]
    daily = m.create_package("Hose down", position_id=plant, every=10, unit="days", anchor="2027-01-03",
                             tasks=[t["Hose down"]])["id"]
    # A closed visit of the package counted from the last visit, so its clock runs from the close date.
    today.set("2027-01-06")
    wo = m.raise_package_visit(by_last)["work_order"]
    for line in m.work_order(wo["id"])["lines"]:
        m.check_item(wo["id"], line["index"])
    today.set("2027-01-08")
    m.close_work_order(wo["id"])
    out = m.package_strategy_visits(plant, months=6)
    end = out["end"]
    # Fixed dates on a plain interval keep their dates (the library's own default for an interval
    # restarts: the adapter says which, from the app's timing).
    assert {p["name"]: p["clock"] for p in out["packages"]}["Hose down"] == "keep"
    for pid in (weekly, by_last, seasonal, daily):
        mine, theirs = _adapter_dates(out, pid), _app_dates(m, pid, end)
        assert theirs and mine == theirs, (m.s.node(m.org, pid)["name"], mine[:6], theirs[:6])
    # Unlinked, nothing moves: the same work, but visits of two packages on one date are one stop.
    t = out["totals"]
    assert {k: t["strategy"][k] for k in ("task_cost", "hours")} == {k: t["each_on_its_own"][k]
                                                                       for k in ("task_cost", "hours")}
    held = [v["on"] for s in out["stops"] for v in s["held"]]
    assert t["each_on_its_own"]["stops"] == len(held) and t["strategy"]["stops"] == len(set(held)) < len(held)


@needs_library
def test_a_later_start_and_the_refusals(m, today):
    d = _drive(m)
    _linked(m, d)
    whole = m.package_strategy_visits(d["drive"], months=12)
    part = m.package_strategy_visits(d["drive"], start="2027-07-01", months=6)
    assert part["stops"] == [s for s in whole["stops"] if s["date"] >= "2027-07-01"]
    t = part["totals"]["strategy"]
    assert t["stops"] == len(part["stops"]) and t["cost"] == sum(s["cost"] for s in part["stops"])
    assert t["cost"] == sum(x["strategy"]["cost"] for x in whole["by_month"][6:])
    q = next(p for p in part["by_package"] if p["package"]["id"] == d["quarterly"])
    assert (q["held"], q["covered"], q["longest_gap_days"]) == (1, 1, 92)
    with pytest.raises(Invalid, match="today or later"):
        m.package_strategy_visits(d["drive"], start="2026-12-01")
    with pytest.raises(Invalid):
        m.package_strategy_visits(d["drive"], months=40)
    with pytest.raises(Exception):
        m.package_strategy_visits("no-such-position")


@needs_library
def test_paused_packages_and_duplicate_names(m):
    d = _drive(m)
    _linked(m, d)
    m.pause_package(d["monthly"], reason="plant idle")
    spare = m.create_position("Spare", parent_id=d["drive"])["id"]
    twin = m.create_package("Quarterly service", position_id=spare, every=3, unit="months", anchor="2027-01-10",
                            tasks=[_task(m, spare, "Look", 3, "months")])["id"]
    out = m.package_strategy_visits(d["drive"])
    assert {"package": {"id": d["monthly"], "name": "Monthly inspection"}, "why": "paused"} in out["left_out"]
    names = sorted(p["name"] for p in out["packages"])
    assert names == ["Annual overhaul", "Quarterly service", "Quarterly service"]  # named back as they are
    assert any("Monthly inspection, which isn't read here" in n for n in out["notes"])
    twin_stops = [s for s in out["stops"] if any(v["package"]["id"] == twin for v in s["held"])]
    assert twin_stops and all(s["cost"] is None for s in twin_stops)  # no costs given: none counted
    assert {x["name"] for x in out["not_counted"]["no_cost"]} == {"Look"}


@needs_library
@pytest.mark.usefixtures("mcp_on")
def test_over_mcp(env):  # noqa: F811
    async def flow(client):
        site = _ok(await _do(client, "maintenance", "positions.create", name="Drive"))
        task = [_ok(await _do(client, "maintenance", "tasks.create", position_id=site["id"], name=f"Job {k}",
                              interval=k + 1, unit="months")) for k in range(2)]
        small = _ok(await _do(client, "maintenance", "packages.create", name="Small", position_id=site["id"],
                              unit="months", tasks=[task[0]["id"]]))
        big = _ok(await _do(client, "maintenance", "packages.create", name="Big", position_id=site["id"],
                            unit="months", every=2, tasks=[task[1]["id"]]))
        _ok(await _do(client, "maintenance", "packages.set_overlap", package_id=big["id"], covers=[small["id"]]))
        got = _ok(await client.call_tool("maintenance", {"action": "get.package_strategy_visits",
                                                         "args": {"id": site["id"], "months": 6}}))
        listed = await client.list_tools()
        return small, big, got, listed

    small, big, got, listed = _session(env["token"], flow)
    assert got["months"] == 6 and {p["name"] for p in got["packages"]} == {"Big", "Small"}
    # Every second month the big one is held and the small one covered on the same day.
    covered = [c for s in got["stops"] for c in s["covered"]]
    assert covered and all(c["package"]["id"] == small["id"] and c["by"]["id"] == big["id"] for c in covered)
    assert got["totals"]["strategy"]["stops"] < got["totals"]["each_on_its_own"]["stops"]
    enum = next(t for t in listed.tools if t.name == "maintenance").input_schema["properties"]["action"]["enum"]
    assert "get.package_strategy_visits" not in enum  # guide-only (the action list is at its size cap)


@needs_library
def test_app_route(api):  # noqa: F811
    M = "/api/maintenance"
    site = api.post(f"{M}/positions", json={"name": "Drive"}).json()
    a = api.post(f"{M}/positions/{site['id']}/tasks", json={"name": "Look", "interval": 1, "unit": "months"}).json()
    api.post(f"{M}/packages", json={"name": "Monthly", "position_id": site["id"], "unit": "months", "tasks": [a["id"]]})
    r = api.get(f"{M}/packages/strategy/visits", params={"position_id": site["id"], "months": 3})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["months"] == 3 and len(body["stops"]) == 3 and body["totals"]["difference"]["stops"] == 0
    assert body["not_counted"]["no_cost"] == [{"id": a["id"], "name": "Look", "package": body["stops"][0]["tasks"][0]
                                               ["package"]}]
    bad = api.get(f"{M}/packages/strategy/visits", params={"position_id": site["id"], "start": "2000-01-01"})
    assert bad.status_code == 422 and "today or later" in bad.json()["detail"]


def test_refuses_cleanly_without_the_library(m, monkeypatch):
    """Runs on any release: with none of the packages (the pinned one), the read says so."""
    pos = m.create_position("Drive")["id"]
    monkeypatch.setattr(schedule, "Strategy", None)
    with pytest.raises(Invalid, match="newer RePyability"):
        m.package_strategy_visits(pos)


@needs_library
def test_a_package_by_operating_hours_keeps_todays_dates(m, today):
    """A 50 h service on a mower running 12 h a week (an operating plan), its 100 h tasks on every
    second visit: the library's limit by use on the forecast's hours map gives today's visits."""
    today.set("2026-11-22")
    top = m.create_position("Mower")["id"]
    meter = m.add_point(top, "Hour meter", kind="counter", unit="hours")
    m.record_reading(meter["id"], 0, on="2026-11-22")
    m.set_operating_plan(top, {"background": {"kind": "rate", "amount": 12, "per": "week"}},
                         name="Contract mowing", from_="2026-11-22")
    air = m.create_task(top, "Service the air cleaner", 50, "hours")["id"]
    oil = m.create_task(top, "Change engine oil", 100, "hours")["id"]
    pid = m.create_package("50 h service", position_id=top, every=50, unit="hours",
                           tasks=[air, {"task_id": oil, "visit_rule": "nth", "every_nth": 2}])["id"]
    out = m.package_strategy_visits(top, months=6)
    mine, theirs = _adapter_dates(out, pid), _app_dates(m, pid, out["end"])
    assert theirs and mine == theirs
    assert [len(ids) for _d, ids in mine[:4]] == [1, 2, 1, 2]
    assert any(n.startswith("Operating hours: ") for n in out["notes"])
