"""Work packages: how a top package's visits relate to others on the same asset (covers, joins,
needs, the early side of the window, the clock after a covered visit), as set and read back. What
they come to is in test_maintenance_visits_meet.py. All synthetic data."""

from datetime import date

import pytest

from backend.maintenance import service
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import api  # noqa: F401


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2027, 1, 4))
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-ov", "tester")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _events(m, type_):
    return [e for e in m.s.events(m.org, 500) if e["type"] == type_]


def _drive(m):
    """A conveyor drive: a monthly inspection, a quarterly service, an annual overhaul, a shutdown
    and a layer on the monthly; a second asset with its own package; a package on a location."""
    drive = m.create_position("Conveyor drive")["id"]
    gearbox = m.create_position("Gearbox", parent_id=drive)["id"]
    motor = m.create_position("Motor", parent_id=drive)["id"]
    t = {name: m.create_task(pos, name, every, unit)["id"] for name, pos, every, unit in (
        ("Look over the drive", gearbox, 1, "months"), ("Grease the motor", motor, 1, "months"),
        ("Change the oil filter", gearbox, 3, "months"), ("Rebuild the gearbox", gearbox, 1, "years"),
        ("Change the gearbox oil", gearbox, 6, "months"), ("Isolate and lock out", drive, 3, "months"),
        ("Check the guards", motor, 3, "months"))}
    monthly = m.create_package("Monthly inspection", position_id=drive, every=1, unit="months", weekday="monday",
                               nth=1, anchor="2027-01-01", tolerance=3,
                               tasks=[t["Look over the drive"], t["Grease the motor"]])
    layer = m.create_package("Quarterly guards", parent_id=monthly["id"], every=3, unit="months",
                             weekday="monday", nth=1, anchor="2027-01-01", tasks=[t["Check the guards"]])
    quarterly = m.create_package("Quarterly service", position_id=drive, timing="from_last_visit", every=3,
                                 unit="months", anchor="2027-02-15", tolerance=14, tasks=[t["Change the oil filter"]])
    annual = m.create_package("Annual overhaul", position_id=drive, every=1, unit="years", weekday="tuesday", nth=1,
                              month=11, anchor="2027-01-01", tasks=[t["Rebuild the gearbox"]])
    oil = m.create_package("Gearbox oil change", position_id=drive, timing="from_last_visit", every=6,
                           unit="months", anchor="2027-03-10", tasks=[t["Change the gearbox oil"]])
    shut = m.create_package("Quarterly shutdown", position_id=drive, every=3, unit="months", weekday="tuesday",
                            nth=1, anchor="2027-02-01", tasks=[t["Isolate and lock out"]])
    m.set_package_shutdown(shut["id"], {"duration_hours": 72})
    other = m.create_position("Other conveyor")["id"]
    elsewhere = m.create_package("Other weekly", position_id=other, every=1, unit="weeks",
                                 tasks=[m.create_task(other, "Walk the belt", 1, "weeks")["id"]])
    yard = m.create_location("Yard")["id"]
    on_location = m.create_package("Yard sweep", location_id=yard, every=1, unit="weeks",
                                   tasks=[m.create_task(None, "Sweep", 1, "weeks", location_id=yard)["id"]])
    return {"drive": drive, "gearbox": gearbox, "monthly": monthly["id"], "layer": layer["id"],
            "quarterly": quarterly["id"], "annual": annual["id"], "oil": oil["id"], "shut": shut["id"],
            "elsewhere": elsewhere["id"], "location": on_location["id"], "tasks": t}


def test_set_and_read_back_both_directions(m):
    d = _drive(m)
    out = m.set_package_overlap(d["annual"], covers=[d["quarterly"], d["monthly"]], early_days=0)
    ov = out["overlap"]
    assert [x["name"] for x in ov["covers"]] == ["Quarterly service", "Monthly inspection"]
    assert ov["covers"][0] == {"id": d["quarterly"], "name": "Quarterly service", "status": "active"}
    assert ov["joins"] == [] and ov["needs"] == [] and ov["early_days"] == 0 and ov["late_days"] == 0
    assert ov["when_covered"] is None and ov["clock"] == "keep"  # fixed dates keep, by its timing
    assert ov["covered_by"] == [] and "by its timing" in ov["text"]
    m.set_package_overlap(d["oil"], needs=[d["shut"]], when_covered="restart")
    m.set_package_overlap(d["quarterly"], early_days=30)
    q = m.package(d["quarterly"])["overlap"]
    assert [x["id"] for x in q["covered_by"]] == [d["annual"]]
    assert q["early_days"] == 30 and q["late_days"] == 14 and q["clock"] == "restart"  # counted from the last visit
    assert [x["id"] for x in m.package(d["shut"])["overlap"]["needed_by"]] == [d["oil"]]
    assert m.package(d["layer"])["overlap"] is None  # a layer visits with its top package
    # The list read carries it too.
    rows = {r["id"]: r for r in m.packages()["packages"]}
    assert [x["id"] for x in rows[d["monthly"]]["overlap"]["covered_by"]] == [d["annual"]]
    _same_after_rebuild(m)


def test_replace_semantics_and_only_changes_are_written(m):
    d = _drive(m)
    m.set_package_overlap(d["monthly"], joins=[d["quarterly"]], early_days=5, when_covered="keep")
    assert len(_events(m, "package.overlap_set")) == 1
    m.set_package_overlap(d["monthly"], joins=[d["quarterly"]], early_days=5)  # nothing new
    assert len(_events(m, "package.overlap_set")) == 1
    out = m.set_package_overlap(d["monthly"], early_days=7)  # a list left out is kept
    assert [x["id"] for x in out["overlap"]["joins"]] == [d["quarterly"]] and out["overlap"]["early_days"] == 7
    event = _events(m, "package.overlap_set")[0]
    assert set(event["payload"]) == {"id", "covers", "joins", "needs", "early_days", "when_covered", "on"}
    assert event["payload"]["joins"] == [d["quarterly"]] and event["payload"]["covers"] == []
    out = m.set_package_overlap(d["monthly"], joins=[], when_covered="by_timing")
    assert out["overlap"]["joins"] == [] and out["overlap"]["when_covered"] is None
    out = m.set_package_overlap(d["monthly"], early_days=0)
    assert m.s.node(m.org, d["monthly"])["overlap"] is None  # an empty setting stores nothing
    assert out["overlap"]["early_days"] == 0
    _same_after_rebuild(m)


def test_refusals(m):
    d = _drive(m)
    cases = [
        (dict(package_id=d["layer"], early_days=3), "set how visits meet on the top package, Monthly inspection"),
        (dict(package_id=d["annual"], covers=[d["annual"]]), "can't name itself"),
        (dict(package_id=d["annual"], covers=["nope"]), "there's no work package nope"),
        (dict(package_id=d["annual"], covers=[d["layer"]]), "Name the top package, Monthly inspection"),
        (dict(package_id=d["annual"], covers=[d["elsewhere"]]), "isn't on the same asset"),
        (dict(package_id=d["annual"], covers=[d["location"]]), "isn't on the same asset"),
        (dict(package_id=d["location"], covers=[d["annual"]]), "is on a location"),
        (dict(package_id=d["annual"], covers=[d["monthly"]], joins=[d["monthly"]]), "in both covers and joins"),
        (dict(package_id=d["annual"], early_days=367), "early_days is a whole number"),
        (dict(package_id=d["annual"], early_days=2.5), "early_days is a whole number"),
        (dict(package_id=d["annual"], early_days=True), "early_days is a whole number"),
        (dict(package_id=d["annual"], when_covered="later"), "when_covered is restart"),
        (dict(package_id=d["annual"], covers="x"), "must be a list"),
    ]
    for kwargs, words in cases:
        with pytest.raises(Invalid) as err:
            m.set_package_overlap(**kwargs)
        assert words in str(err.value), (kwargs, str(err.value))
    # A location package takes its window and clock, with no links.
    assert m.set_package_overlap(d["location"], early_days=2)["overlap"]["early_days"] == 2
    # A retired package can't be named, nor set.
    m.retire_package(d["elsewhere"])
    m.retire_package(d["oil"])
    with pytest.raises(Invalid, match="retired"):
        m.set_package_overlap(d["annual"], covers=[d["oil"]])
    with pytest.raises(Invalid, match="restore it first"):
        m.set_package_overlap(d["oil"], early_days=1)
    assert _events(m, "package.overlap_set") == [_events(m, "package.overlap_set")[0]]  # only the location's


def test_links_may_not_loop(m):
    d = _drive(m)
    m.set_package_overlap(d["annual"], covers=[d["quarterly"]])
    m.set_package_overlap(d["quarterly"], covers=[d["monthly"]])
    with pytest.raises(Invalid) as err:
        m.set_package_overlap(d["monthly"], covers=[d["annual"]])
    text = str(err.value)
    assert "go round in a loop" in text and "Annual overhaul covers Quarterly service" in text
    # Joining reads the other way: the joined one outranks; a monthly joining the annual is fine,
    # the annual joining the monthly (which the annual outranks through covers) is a loop.
    m.set_package_overlap(d["monthly"], joins=[d["annual"]])
    with pytest.raises(Invalid, match="is joined by"):
        m.set_package_overlap(d["annual"], joins=[d["monthly"]])
    with pytest.raises(Invalid, match="is needed by"):
        m.set_package_overlap(d["annual"], needs=[d["monthly"]])
    _same_after_rebuild(m)


def test_one_with_layers_keeps_its_dates(m):
    d = _drive(m)
    with pytest.raises(Invalid, match="has layers with dates of their own"):
        m.set_package_overlap(d["monthly"], early_days=3, when_covered="restart")
    assert not _events(m, "package.overlap_set")
    assert m.set_package_overlap(d["monthly"], early_days=3)["overlap"]["clock"] == "keep"


def test_a_package_nothing_links_to_is_as_it_was(m):
    """Its page, its tasks and its forecast are the same before and after links between others."""
    from backend.maintenance import forecast_details as fd

    d = _drive(m)

    def picture():
        fc = fd.forecast_details(m, d["drive"], basis="calendar", period="month", end="2028-12-31")
        return ([{**m.package(pid), "overlap": None} for pid in (d["annual"], d["shut"], d["oil"], d["elsewhere"])],
                [t for t in m.task_table(d["drive"])["tasks"] if t["name"] in ("Rebuild the gearbox", "Isolate and lock out")],
                [t["dates"] for t in fc["tasks"] if t["name"] in ("Rebuild the gearbox", "Isolate and lock out")])

    before = picture()
    m.set_package_overlap(d["annual"], covers=[d["quarterly"], d["monthly"]], when_covered="keep")
    m.set_package_overlap(d["oil"], early_days=60)
    assert picture() == before
    _same_after_rebuild(m)


def test_package_strategy(m):
    d = _drive(m)
    m.update_package(d["monthly"], tolerance=0)
    m.set_package_overlap(d["annual"], covers=[d["quarterly"], d["monthly"]])
    m.set_package_overlap(d["oil"], needs=[d["shut"]])
    m.set_package_overlap(d["monthly"], needs=[d["quarterly"]])
    out = m.package_strategy(d["gearbox"])
    assert out["asset"]["id"] == d["drive"]
    assert [p["name"] for p in out["packages"]] == [
        "Annual overhaul", "Gearbox oil change", "Quarterly service", "Quarterly shutdown", "Monthly inspection"]
    first = out["packages"][0]
    assert first["cadence"]["text"] and first["overlap"]["covers"][0]["id"] == d["quarterly"]
    assert [(v["due"], v["how"]) for v in first["visits"][:2]] == [("2027-11-02", "held"), ("2028-11-07", "held")]
    kinds = {(f["kind"], f["package"]) for f in out["flags"]}
    # The monthly has no window either side: the annual covers it only on the same day.
    assert ("same_day_only", d["annual"]) in kinds
    assert {"kind": "same_day_only", "package": d["annual"], "covers": d["monthly"]} in out["flags"]
    assert {"kind": "same_day_only", "package": d["annual"], "covers": d["quarterly"]} not in out["flags"]
    assert {"kind": "needs_not_a_shutdown", "package": d["monthly"], "needs": d["quarterly"]} in out["flags"]
    assert not any(f["kind"] == "needs_not_a_shutdown" and f["package"] == d["oil"] for f in out["flags"])
    m.pause_package(d["shut"], reason="plant idle")
    m.retire_package(d["quarterly"])
    out = m.package_strategy(d["drive"])
    assert {"kind": "linked_package_paused", "package": d["oil"], "needs": d["shut"]} in out["flags"]
    assert {"kind": "linked_package_retired", "package": d["annual"], "covers": d["quarterly"]} in out["flags"]
    assert d["quarterly"] not in [p["id"] for p in out["packages"]]
    # A retired link stays stored and is read back with its status.
    covers = m.package(d["annual"])["overlap"]["covers"]
    assert {"id": d["quarterly"], "name": "Quarterly service", "status": "retired"} in covers
    with pytest.raises(Exception):
        m.package_strategy("no-such-position")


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
        tried = _ok(await _do(client, "maintenance", "packages.set_overlap", package_id=big["id"],
                              covers=[small["id"]], dry_run=True))
        assert [v["how"] for v in tried["others"][0]["visits"][:3]] == ["covered", "held", "covered"] and tried["warnings"] == []
        assert _ok(await _get(client, "package", small["id"]))["overlap"]["covered_by"] == []  # nothing saved
        set_ = _ok(await _do(client, "maintenance", "packages.set_overlap", package_id=big["id"],
                             covers=[small["id"]], early_days=4, when_covered="restart"))
        got = _ok(await _get(client, "package", small["id"]))
        strat = _ok(await _get(client, "package_strategy", site["id"]))
        batch = _ok(await client.call_tool("maintenance", {"action": "apply", "operations": [
            {"do": "packages.set_overlap", "args": {"package_id": big["id"], "covers": []}}]}))
        listed = await client.list_tools()
        return set_, got, strat, batch, listed

    set_, got, strat, batch, listed = _session(env["token"], flow)
    assert set_["overlap"]["covers"][0]["name"] == "Small" and set_["overlap"]["clock"] == "restart"
    assert got["overlap"]["covered_by"][0]["name"] == "Big"
    assert [p["name"] for p in strat["packages"]] == ["Big", "Small"]
    assert batch["results"][0]["result"]["overlap"]["covers"] == []
    enum = next(t for t in listed.tools if t.name == "maintenance").input_schema["properties"]["action"]["enum"]
    assert "packages.set_overlap" not in enum and "get.package_strategy" not in enum  # guide-only


def test_app_routes(api):  # noqa: F811
    M = "/api/maintenance"
    site = api.post(f"{M}/positions", json={"name": "Drive"}).json()
    a = api.post(f"{M}/positions/{site['id']}/tasks", json={"name": "Look", "interval": 1, "unit": "months"}).json()
    b = api.post(f"{M}/positions/{site['id']}/tasks", json={"name": "Rebuild", "interval": 1, "unit": "years"}).json()
    small = api.post(f"{M}/packages", json={"name": "Monthly", "position_id": site["id"], "unit": "months",
                                            "tasks": [a["id"]]}).json()
    big = api.post(f"{M}/packages", json={"name": "Annual", "position_id": site["id"], "unit": "years",
                                          "tasks": [b["id"]]}).json()
    r = api.put(f"{M}/packages/{big['id']}/overlap", json={"covers": [small["id"]], "dry_run": True})
    assert r.status_code == 200 and [v["how"] for v in r.json()["visits"]][:1] == ["held"], r.text
    assert api.get(f"{M}/packages/{big['id']}").json()["overlap"]["covers"] == []  # tried, not saved
    r = api.put(f"{M}/packages/{big['id']}/overlap", json={"covers": [small["id"]], "when_covered": "keep"})
    assert r.status_code == 200 and r.json()["warnings"] == [], r.text
    assert r.json()["overlap"]["when_covered"] == "keep"
    r = api.put(f"{M}/packages/{big['id']}/overlap", json={"when_covered": None})  # null: by its timing
    assert r.json()["overlap"]["when_covered"] is None and r.json()["overlap"]["covers"][0]["id"] == small["id"]
    bad = api.put(f"{M}/packages/{big['id']}/overlap", json={"covers": [big["id"]]})
    assert bad.status_code == 422 and "itself" in bad.json()["detail"]
    strat = api.get(f"{M}/packages/strategy", params={"position_id": site["id"]})
    assert strat.status_code == 200 and [p["name"] for p in strat.json()["packages"]] == ["Annual", "Monthly"]
    assert api.get(f"{M}/packages/{small['id']}").json()["overlap"]["covered_by"][0]["id"] == big["id"]
