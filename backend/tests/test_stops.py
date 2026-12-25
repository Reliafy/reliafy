"""When an asset was stopped (stops.py): on a job, on a failure report, or on the asset; one record each, and the
downtime they come to."""

from datetime import date, datetime, timezone

import pytest

from backend.maintenance import service, stops, sync, webhook_events
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_export_all import as_json
from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_sync import Device, _statuses
from backend.tests.test_maintenance_write_access import api  # noqa: F401

M = "/api/maintenance"


@pytest.fixture()
def m(monkeypatch):
    """A workspace in Brisbane (UTC+10), where it's 15:00 on 21 Nov 2026."""
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date(2026, 11, 21))
    monkeypatch.setattr(stops.time_zones, "now", lambda name=None: datetime(2026, 11, 21, 5, 0, tzinfo=timezone.utc))
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-stops", "alex", time_zone="Australia/Brisbane")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _line(m):
    """A line with a pump on it, and a seal in the pump."""
    line = m.create_position("Line 1")["id"]
    pump = m.create_position("Feed pump A", parent_id=line)["id"]
    return line, pump, m.create_position("Seal", parent_id=pump)["id"]


def test_a_job_records_stops_by_the_clock_or_by_the_hour(m):
    line, pump, seal = _line(m)
    job = m.open_work_order(seal, "Seal leaking", type="corrective")["id"]
    wo = m.work_order(job)
    assert wo["stops"] == [] and wo["stop_starts"]["planned"] is False
    assert [x["name"] for x in wo["stop_starts"]["above"]] == ["Seal", "Feed pump A", "Line 1"]
    # What stopped is the job's own position, or one above it: the pump.
    a = m.add_stop(pump, job, started="2026-11-20T08:00", ended="2026-11-20T13:30", note="Tripped")
    assert (a["started"], a["ended"], a["started_local"], a["hours"], a["planned"]) == (
        "2026-11-19T22:00:00Z", "2026-11-20T03:30:00Z", "2026-11-20T08:00", 5.5, False)
    b = m.add_stop(None, job, hours=2, on="2026-11-19")
    assert (b["position"]["name"], b["day"], b["hours"], b["started"]) == ("Seal", "2026-11-19", 2, None)
    assert [x["id"] for x in m.work_order(job)["stops"]] == [a["id"], b["id"]]
    # Planned work's are planned unless said.
    service_job = m.open_work_order(pump, "Service", type="preventive")["id"]
    assert m.add_stop(None, service_job, hours=1)["planned"] is True
    assert m.add_stop(None, service_job, hours=1, planned=False)["planned"] is False
    _same_after_rebuild(m)


def test_one_still_going_ends_later_and_there_is_one_at_a_time(m):
    _, pump, _ = _line(m)
    a = m.add_stop(pump, started="2026-11-21T09:00")
    assert a["going"] is True and a["hours"] == 6  # so far
    with pytest.raises(Invalid, match="already down as stopped, since 21 Nov 2026 09:00"):
        m.add_stop(pump, started="2026-11-21T11:00")
    a = m.update_stop(a["id"], ended="2026-11-21T12:00")
    assert a["going"] is False and a["hours"] == 3
    m.add_stop(pump, started="2026-11-21T13:00")
    with pytest.raises(Invalid, match="already down as stopped"):
        m.update_stop(a["id"], ended=None)
    a = m.update_stop(a["id"], hours=2.5)  # the times weren't known after all
    assert (a["hours"], a["day"], a["started"]) == (2.5, "2026-11-21", None)
    a = m.update_stop(a["id"], started="2026-11-21T08:00", ended="2026-11-21T08:30", planned=True, note="Trial")
    assert (a["hours"], a["day"], a["planned"], a["note"]) == (0.5, None, True, "Trial")
    changes = [e for e in m.s.log.since(0) if e["type"] == "stop.changed"]
    m.update_stop(a["id"], planned=True)  # nothing changed, nothing written
    assert len([e for e in m.s.log.since(0) if e["type"] == "stop.changed"]) == len(changes)
    m.remove_stop(a["id"])
    with pytest.raises(NotFound):
        m.update_stop(a["id"], hours=1)
    _same_after_rebuild(m)


@pytest.mark.parametrize(("given", "why"), [
    ({}, "Say when it stopped"), ({"started": "2026-11-20"}, "Give the time it stopped"),
    ({"started": "2026-11-20T10:00", "ended": "2026-11-20T09:00"}, "after it stopped"),
    ({"started": "2026-11-20T10:00", "hours": 2}, "not both"), ({"hours": 0}, "more than 0"), ({"hours": "lots"}, "number"),
    ({"hours": 9000}, "between"), ({"started": "2026-11-22T10:00"}, "can't be in the future"),
    ({"hours": 1, "on": "2026-12-25"}, "can't be in the future")])
def test_what_is_refused(m, monkeypatch, given, why):
    monkeypatch.setattr(Maintenance, "latest_day", lambda self: "2026-11-21")
    _, pump, _ = _line(m)
    with pytest.raises(Invalid, match=why):
        m.add_stop(pump, **given)
    assert not m.s.nodes(m.org, "Stop")


def test_a_stop_needs_an_asset_and_one_owner(m):
    _, pump, _ = _line(m)
    place = m.create_location("Plant")["id"]
    round_ = m.open_work_order(None, "Round", type="inspection", location_id=place)
    with pytest.raises(Invalid, match="Say which asset stopped"):
        m.add_stop(None, round_["id"], hours=1)
    assert m.add_stop(pump, round_["id"], hours=1)["position"]["id"] == pump
    report = m.file_failure_report(pump, "Tripped", occurred_on="2026-11-20")["id"]
    with pytest.raises(Invalid, match="not both"):
        m.add_stop(pump, round_["id"], report, hours=1)
    m.retire_position(pump, cascade=True)
    with pytest.raises(Invalid, match="Say which asset stopped"):
        m.add_stop(pump, hours=1)


def test_a_failure_report_and_its_jobs_share_one_figure(m):
    _, pump, _ = _line(m)
    report = m.file_failure_report(pump, "Tripped", occurred_on="2026-11-20")["id"]
    a = m.add_stop(None, None, report, started="2026-11-20T08:00", ended="2026-11-20T12:00")
    assert a["planned"] is False and a["report"]["label"] == "FR-1"
    action = m.add_corrective_action(report, "Fit a new seal")["actions"][0]["id"]
    job = m.raise_action_work_order(report, action)["actions"][0]["work_order_id"]
    assert [x["id"] for x in m.work_order(job)["stops"]] == [a["id"]]  # asked once
    m.update_stop(a["id"], ended="2026-11-20T13:00")                   # changed in one place
    assert m.failure_report(report)["stops"][0]["hours"] == m.work_order(job)["stops"][0]["hours"] == 5
    b = m.add_stop(None, job, hours=1, on="2026-11-21")
    assert {x["id"] for x in m.failure_report(report)["stops"]} == {a["id"], b["id"]}
    # A job of its own on the same pump shows neither.
    other = m.open_work_order(pump, "Grease it", type="preventive")["id"]
    assert m.work_order(other)["stops"] == []
    down = m.downtime(pump)
    assert (down["unplanned_hours"], down["stops_total"]) == (6, 2)
    # An account without work orders sees the stop, and no link to a job it couldn't open.
    m.cmms = False
    assert [x["work_order"] for x in m.failure_report(report)["stops"]] == [None, None]
    with pytest.raises(Invalid, match="Work orders aren't available"):
        m.add_stop(None, job, hours=1)


def test_downtime_over_a_period_counts_no_hour_twice(m):
    line, pump, seal = _line(m)
    m.add_stop(pump, started="2026-11-10T08:00", ended="2026-11-10T12:00")                 # unplanned, 4 h
    m.add_stop(pump, started="2026-11-10T10:00", ended="2026-11-10T16:00", planned=True)   # 2 h of it over the first
    m.add_stop(pump, started="2026-11-10T11:00", ended="2026-11-10T13:00")                 # 1 h more unplanned
    m.add_stop(pump, hours=3, on="2026-11-12", planned=True)
    m.add_stop(pump, started="2026-10-31T20:00", ended="2026-11-01T02:00")                 # over the start of November
    m.add_stop(seal, hours=8, on="2026-11-12")
    out = m.downtime(pump, "2026-11-01", "2026-11-30")
    assert (out["unplanned_hours"], out["planned_hours"], out["total_hours"]) == (5 + 2, 3 + 3, 13)
    assert out["stops_total"] == 5 and out["time_zone"] == "Australia/Brisbane"
    # What's inside is listed with its own, not added in; and a stopped pump doesn't say the line stopped.
    assert out["inside"] == [{"id": seal, "name": "Seal", "stops": 1, "unplanned_hours": 8, "planned_hours": 0, "total_hours": 8}]
    top = m.downtime(line, "2026-11-01", "2026-11-30")
    assert top["total_hours"] == 0 and [x["name"] for x in top["inside"]] == ["Feed pump A", "Seal"]
    assert m.downtime(pump, "2026-11-13", "2026-11-30")["total_hours"] == 0
    assert m.downtime(pump)["from"] == "2025-11-22"  # a year
    with pytest.raises(Invalid, match="first day is after the last"):
        m.downtime(pump, "2026-11-30", "2026-11-01")


def test_a_stop_while_out_of_service_is_not_downtime(m):
    line, pump, _ = _line(m)
    m.take_out_of_service(line, "Rebuild", start="2026-11-12", until="2026-11-15")
    m.add_stop(pump, started="2026-11-11T20:00", ended="2026-11-12T06:00")  # 4 h before it, 6 h in it
    laid = m.add_stop(pump, hours=5, on="2026-11-13")
    assert (laid["hours"], laid["counted_hours"]) == (5, 0)
    out = m.downtime(pump, "2026-11-01", "2026-11-20")
    assert out["total_hours"] == 4 and out["out_of_service_hours"] == 72
    assert out["stops_total"] == 2
    m.return_to_service(line)  # ended before its date passed or not, the days it was out stay out
    assert m.downtime(pump, "2026-11-01", "2026-11-20")["total_hours"] == 4
    _same_after_rebuild(m)


def test_a_workspace_with_none_is_as_it_was(m):
    line, pump, seal = _line(m)
    task = m.create_task(pump, "Grease it", 1)
    job = m.open_work_order(pump, None, type="preventive", task_id=task["id"])["id"]
    before, due = m.s.snapshot(), m._task_view(m._get(task["id"], "Task"))["next_due"]
    m.downtime(line)
    assert m.s.snapshot() == before and m.work_order(job)["stops"] == [] and as_json(m).get("stops", []) == []
    # A stop moves no date and touches no life.
    life = m.life_data(pump)
    m.add_stop(pump, hours=4)
    assert m._task_view(m._get(task["id"], "Task"))["next_due"] == due and m.life_data(pump) == life


def test_the_export_and_the_webhooks(m):
    _, pump, _ = _line(m)
    job = m.open_work_order(pump, "Seal leaking", type="corrective")["id"]
    a = m.add_stop(None, job, started="2026-11-21T09:00")
    m.update_stop(a["id"], note="Tripped")
    m.update_stop(a["id"], ended="2026-11-21T12:00")
    m.update_stop(a["id"], ended="2026-11-21T12:30")  # a corrected time: nothing has just happened
    m.add_stop(pump, hours=2)
    sent = [x for e in m.s.log.since(0) if e["type"].startswith("stop.")
            for x in webhook_events.of_logged({**e, "id": f"e{e['seq'] if 'seq' in e else a['id']}", "at": "t"})]
    assert [x["type"] for x in sent] == ["asset.stopped", "asset.running", "asset.stopped", "asset.running"]
    said = webhook_events.body(m, {"id": "w", "name": "W"}, sent[1])["data"]["stop"]
    assert (said["hours"], said["planned"], said["subject"]["name"], said["work_order"]["number"]) == (3.5, False, "Feed pump A", 1)
    assert webhook_events.body(m, {"id": "w", "name": "W"}, sent[2])["data"]["stop"]["work_order"] is None
    rows = as_json(m)["stops"]
    assert sorted((x["hours"], x["number"], x["position"]) for x in rows if x["number"]) == [(3.5, 1, "Line 1 > Feed pump A")]
    assert len(rows) == 2


def test_a_device_records_one_later(m, monkeypatch):
    monkeypatch.undo()  # a device's clock is checked against the real one
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-u", "tester")
    pump = m.create_position("Feed pump A")["id"]
    job = m.open_work_order(pump, "Seal leaking", type="corrective")["id"]
    d = Device()
    op = d.op("stops.add", {"work_order_id": job, "hours": 1.5, "note": "Tripped"})
    out = d.push(m, op, op)
    assert _statuses(out)[0] == "applied" and len(out["work_orders"][job]["stops"]) == 1
    assert _statuses(sync.push(m, {"device_id": d.name, "device_tz": None, "ops": [op]})) == ["duplicate"]


def test_by_the_api_with_a_view_only_member_and_work_orders_off(api):  # noqa: F811
    from backend.services.access import AccessCtx, get_access

    c, uid = api["client"], api["user"]["uid"]
    pump = c.post(f"{M}/positions", json={"name": "Feed pump A"}).json()["id"]
    made = c.post(f"{M}/stops", json={"position_id": pump, "hours": 3})
    assert made.status_code == 200 and made.json()["planned"] is False
    stop = f"{M}/stops/{made.json()['id']}"
    assert c.patch(stop, json={"hours": 4, "planned": True}).json()["hours"] == 4
    assert c.get(f"{M}/positions/{pump}/downtime").json()["planned_hours"] == 4
    assert c.post(f"{M}/stops", json={"position_id": pump}).status_code == 422
    assert c.patch(f"{M}/stops/nope", json={"hours": 4}).status_code == 404
    job = c.post(f"{M}/work-orders", json={"position_id": pump, "title": "Fix"}).json()["id"]
    c.post(f"{M}/stops", json={"work_order_id": job, "hours": 1})
    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=uid, workspace="personal", write_owner=uid, read_owners=[uid], list_owners=[uid],
        frozen=False, member_view_only=True)
    assert c.post(f"{M}/stops", json={"position_id": pump, "hours": 3}).status_code == 402
    assert c.patch(stop, json={"hours": 5}).status_code == 402 and c.delete(stop).status_code == 402
    assert c.get(f"{M}/positions/{pump}/downtime").json()["total_hours"] == 5
    api["app"].dependency_overrides.pop(get_access)
    # Work orders off: an asset's and a report's stops still work; a job's are refused with the job.
    from backend.maintenance.runtime import get_store
    Maintenance(get_store(), uid, uid).set_work_orders(False)
    assert c.post(f"{M}/stops", json={"position_id": pump, "hours": 1}).status_code == 200
    assert c.post(f"{M}/stops", json={"work_order_id": job, "hours": 1}).status_code == 409
    assert [x["work_order"] for x in c.get(f"{M}/positions/{pump}/downtime").json()["stops"]] == [None] * 3
    assert c.delete(stop).json() == {"removed": made.json()["id"]}


def test_by_the_tool_and_in_a_batch(env):  # noqa: F811
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Feed pump A"))["id"]
        job = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pump, title="Seal leaking"))["id"]
        made = _ok(await _do(client, "maintenance", "stops.add", work_order_id=job, hours=2))
        _ok(await _do(client, "maintenance", "stops.update", stop_id=made["id"], hours=3, planned=True))
        down = _ok(await _get(client, "downtime", pump))
        undo = _ok(await _do(client, "maintenance", "apply", operations=[
            {"do": "stops.add", "args": {"position_id": pump, "hours": 1}}], dry_run=False))["undo"]
        _ok(await _do(client, "maintenance", "stops.remove", stop_id=made["id"]))
        return down, undo, _ok(await _get(client, "work_order", job))["stops"]
    down, undo, left = _session(env["token"], flow)
    assert (down["planned_hours"], down["unplanned_hours"]) == (3, 0) and left == []
    assert undo[0]["do"] == "stops.remove"
