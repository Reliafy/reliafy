"""Reliafy Maintenance: the performance figures over the API, as a workbook and in the maintenance tool. All synthetic
data."""

import io

from openpyxl import load_workbook

from backend.maintenance import runtime
from backend.maintenance.performance import sheets
from backend.maintenance.service import Maintenance
from backend.tests.test_maintenance_mcp import _do, _list, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_performance_visits import _do as _close
from backend.tests.test_maintenance_performance_visits import _pump, _raise, m, today  # noqa: F401
from backend.tests.test_maintenance_write_access import UID, api  # noqa: F401

P = "/api/maintenance/performance"


def _work(m):
    """A pump with a job closed that cost 300 and stopped it for 2 hours, and one still open."""
    p = m.create_position("Feed pump")["id"]
    done = m.open_work_order(p, "Seal leaking")["id"]
    m.log_labour(done, 3, who="Sam", rate=80)
    m.add_part_used(done, "Seal", 2, unit_cost=30, part_number="S-20")
    m.add_stop(None, done, hours=2)
    m.close_work_order(done)
    m.open_work_order(p, "Bearing noisy")
    return p, done


def test_over_http(api):
    client = api["client"]
    p, done = _work(Maintenance(runtime.get_store(), UID))
    read = client.get(P)
    assert read.status_code == 200
    read = read.json()
    assert read["figures"]["cost"]["total"] == 300 and read["assets"][0]["name"] == "Feed pump"
    rows = client.get(f"{P}/rows", params={"figure": "cost", "part": "labour"}).json()
    assert rows["adds"] == {"labour": 240} and rows["rows"][0]["work_order"]["id"] == done
    assert client.get(P, params={"position_id": p}).json()["scope"]["name"] == "Feed pump"
    for params, status, said in (({"position_id": "nope"}, 404, ""), ({"start": "soon"}, 422, "date"),
                                 ({"start": "2026-02-01", "end": "2026-01-01"}, 422, "after the last")):
        for path in (P, f"{P}/export", f"{P}/rows"):
            got = client.get(path, params={**params, **({"figure": "work"} if path.endswith("rows") else {})})
            assert got.status_code == status and said in got.json()["detail"], path
    assert client.get(f"{P}/rows").status_code == 422  # which figure?
    assert client.get(f"{P}/rows", params={"figure": "cost", "part": "late"}).status_code == 422


def test_a_member_who_may_only_view_reads_them(api):
    from backend.services.access import AccessCtx, get_access

    _work(Maintenance(runtime.get_store(), "team:t1"))
    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
        list_owners=["team:t1"], frozen=False, member_view_only=True)
    assert api["client"].get(P).json()["figures"]["work"]["count"] == 1
    assert api["client"].get(f"{P}/export").status_code == 200


def test_with_work_orders_off_it_says_so(api):
    m = Maintenance(runtime.get_store(), UID)
    m.set_work_orders(False)
    for path in (P, f"{P}/rows?figure=work", f"{P}/export"):
        got = api["client"].get(path)
        assert got.status_code == 409 and "turned off" in got.json()["detail"]


def test_the_workbook_adds_up(m, today):
    x = _pump(m)
    _close(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-10")
    today.set("2026-10-12")
    p, done = _work(m)
    file, name = sheets.write(m)
    assert name == "Performance 2025-11-01 to 2026-10-12.xlsx"
    book = load_workbook(io.BytesIO(file.read()))
    assert book.sheetnames == ["Summary", "By month", "By asset", "Availability by asset", "By person", "Done on time", "Overdue now", "Planned work",
                               "Repair time", "Downtime", "Availability and failures", "Cost", "Deferred and skipped", "Parts used", "Who did the work"]

    def rows(sheet):
        head, *found = book[sheet].iter_rows(values_only=True)
        return [dict(zip(head, r)) for r in found]

    read = m.performance()
    for x in read["figures"].values():
        parts = {r["Part"]: r["Amount"] for r in rows("Summary") if r["Figure"] == x["title"]}
        listed = rows(x["title"])
        for part in x["parts"]:
            assert parts[part["label"]] == part["value"]
            assert sum(r[part["label"]] or 0 for r in listed) == part["value"], (x["title"], part["label"])
    months = [r for r in rows("By month") if r["Figure"] == "Done on time" and r["Part"] == "On time"]
    assert months[0]["Sep 2026"] == 1 and months[0]["Oct 2026"] == 0
    [pump] = [r for r in rows("By asset") if r["Asset or place"] == "Feed pump"]
    assert (pump["Downtime not planned, h"], pump["Total cost"], pump["Not planned work"]) == (2, 300, 1)
    [cost] = rows("Cost")
    assert cost["Work order"] == m.work_order(done)["number"] and cost["Labour"] == 240
    said = [r["In words"] for r in rows("Summary") if r["Part"] == "How it's counted"]
    assert len(said) == 10 and all(said)


def test_the_tool_reads_the_same_and_says_how(env):
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Feed pump"))["id"]
        job = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pump, title="Seal leaking"))["id"]
        _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=job))
        read = _ok(await _list(client, "performance"))
        rows = _ok(await _list(client, "performance", figure="work", part="unplanned"))
        refused = await _list(client, "performance", part="late")
        guide = await _do(client, "maintenance", "guide", topic="run")
        return read, rows, refused, _ok(guide), job
    read, rows, refused, guide, job = _session(env["token"], flow)
    assert read["figures"]["work"]["answer"].startswith("Not enough yet: 0 planned and 1 not planned.")
    assert read["figures"]["work"]["how"] and read["assets"][0]["name"] == "Feed pump"
    assert rows["adds"] == {"unplanned": 1} and rows["rows"][0]["work_order"]["id"] == job
    assert refused.is_error and "say which figure" in refused.content[0].text
    assert "list.performance" in str(guide)
    # It answers, but isn't in what every agent loads; it's a read; and it goes with work orders off.
    from backend.maintenance import mcp_tools

    assert "list.performance" in mcp_tools.GUIDE_ONLY and "list.performance" in mcp_tools.WORK_MANAGEMENT_ACTIONS
    assert mcp_tools.scope_of("maintenance_list.performance") == "read"
