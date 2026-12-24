"""A sheet brought in from another system, in a team whose rules cover plan changes. One that holds a plan says
so in its dry run, waits with its file and its mapping, and goes in once, on the last yes. A sheet of what's
there or what happened isn't held. Invented plant."""

import base64
import json
import random

import pytest

from backend.maintenance.approvals import files
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _flat_events
from backend.tests.approvals_support import on_the_app

M, API = "/api/maintenance", "/api/v1/maintenance"
PLAN = ("Place;Job;Cycle;Last completion\n"
        "Mill > Pump;Grease bearings;1 months;02/12/2026\n"
        "Mill > Pump;Check alignment;3 months;05/10/2026\n"
        "Mill > Fan;Inspect guards;2 weeks;20/12/2026\n")
MAPPING = {"columns": {"position": "Place", "name": "Job", "interval": "Cycle", "last_done": "Last completion"},
           "values": {}, "date_format": "day_first"}
NEW = {"Grease bearings", "Check alignment", "Inspect guards"}


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def mill(web):
    m = web.m()
    mill = m.create_position("Mill")["id"]
    pump = m.create_position("Pump", parent_id=mill)["id"]
    m.create_position("Fan", parent_id=mill)
    m.save_import_profile("Old system", "plan", **MAPPING)
    return {"mill": mill, "pump": pump}


def _bring(web, dry=False, kind="plan", profile="Old system", text=PLAN, uid="alex", **headers):
    return web.call("POST", f"{M}/import", uid, files={"file": ("plan.csv", text.encode(), "text/csv")}, json=None,
                    data={"kind": kind, "profile": profile, "dry_run": str(dry).lower()}, headers=headers)


def _tasks(web) -> dict:
    return {t["name"]: t["interval"] for t in web.m().s.nodes(web.org, "Task")}


def _yes(web, request) -> dict:
    r = web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200, r.text
    return r.json()


def _rebuilt(web) -> None:
    before = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == before


def _imports(web) -> list[dict]:
    """Every import, wherever it is in the log."""
    return [e for t, p in web.events() for e in ([{"type": t, "payload": p}] + (p.get("events") or []))
            if e["type"] == "import.applied"]


def test_a_sheet_that_holds_a_plan_says_its_held_waits_with_its_file_and_goes_in_once(web, mill):
    web.rule("plan_change")
    before = web.events()
    seen = _bring(web, dry=True).json()
    assert (seen["dry_run"], seen["new"], seen["tasks_created"]) == (True, 3, 3)
    held = seen["needs_approval"]
    assert (held["who"], held["kind"]) == ("Eli or Fay", "plan_change")
    assert "New task “Grease bearings”: every month" in held["says"]
    r = _bring(web)
    assert r.status_code == 409 and r.json()["needs_approval"]["says"] == held["says"]
    assert web.events() == before
    r = _bring(web, **{"X-Approval": "send", "X-Approval-Reason": "From%20the%20old%20system"})
    assert r.status_code == 202, r.text
    request = r.json()["sent_for_approval"]
    assert request["reason"] == "From the old system" and _tasks(web) == {}
    # The file is with the request, small, and is read as it was when it was sent: its mapping has changed since.
    [kept] = web.m().s.node(web.org, request["draft_id"])["changes"]
    assert (kept["do"], kept["args"]["kind"], kept["args"]["dry_run"]) == ("app.import_sheet", "plan", False)
    assert files.unpacked(kept["args"]["file"]) == ("plan.csv", PLAN.encode())
    web.m().save_import_profile("Old system", "plan", {**MAPPING["columns"], "interval": "", "position": "Job"}, {}, "auto")
    said = _yes(web, request)
    assert said["done"] is True, said
    assert _tasks(web) == {"Grease bearings": 1, "Check alignment": 3, "Inspect guards": 2}
    [came_in] = _imports(web)
    assert (came_in["payload"]["profile"], came_in["payload"]["rows"]) == ("Old system", 3)
    # A second yes, or the same sheet again, brings in nothing.
    assert web.call("POST", f"{M}/approvals/{request['id']}/answer", "fay", {"answer": "approve"}).status_code >= 400
    again = _bring(web, dry=True, profile=json.dumps(MAPPING)).json()
    assert (again["new"], again["already_there"]) == (0, 3) and "needs_approval" not in again
    assert _bring(web, profile=json.dumps(MAPPING)).status_code == 200 and len(_imports(web)) == 1
    # What it did is read as if each had been done on its own.
    made = [e for e in _flat_events(web.m().s.events(web.org, 100)) if e["type"] == "task.added"]
    assert {e["payload"]["name"] for e in made} == NEW and {e["actor"] for e in made} == {"alex"}
    _rebuilt(web)


def test_a_sheet_of_what_is_there_or_what_happened_isnt_held(web, mill):
    web.rule("plan_change")
    history = "position,item,serial,fitted,removed,failed,failure mode\nMill > Pump,KSB,E-1,2018-03-04,2026-01-05,yes,Bearing\n"
    seen = _bring(web, dry=True, kind="history", profile="", text=history).json()
    assert seen["fitments"] == 1 and "needs_approval" not in seen
    assert _bring(web, kind="history", profile="", text=history).status_code == 200
    parts = "part number,name\nB-1,Bearing\n"
    assert _bring(web, kind="parts", profile="", text=parts).status_code == 200
    _rebuilt(web)


def test_with_no_rule_on_plans_a_plan_goes_straight_in_and_nobody_else_can_send_one(web, mill):
    assert "needs_approval" not in _bring(web, dry=True).json()
    web.rule("close_job")
    before = web.events()
    # Fay can only view, whatever she says of approvals.
    for headers in ({}, {"X-Approval": "send"}, {"X-Approval": "gather"}):
        assert _bring(web, uid="fay", **headers).status_code in (402, 403)
        assert _bring(web, uid="stranger", **headers).status_code in (402, 403, 404)
    assert web.events() == before
    assert _bring(web).status_code == 200 and set(_tasks(web)) == NEW
    assert [t for t, _ in web.events()[len(before):]] == ["import.applied"]


def test_a_sheet_with_a_mistake_says_so_and_nobody_is_asked(web, mill):
    web.rule("plan_change")
    before = web.events()
    for dry in (True, False):
        r = _bring(web, dry=dry, text=PLAN.replace("3 months", "now and then"))
        assert r.status_code == 422 and "needs_approval" not in r.json(), r.text
    assert web.events() == before


def test_a_file_too_big_to_wait_is_refused_when_its_looked_at(web, mill, monkeypatch):
    monkeypatch.setattr(files, "MAX_KEPT", 100)
    web.rule("plan_change")
    before = web.events()
    for dry in (True, False):
        r = _bring(web, dry=dry)
        assert r.status_code == 422 and "too big to wait for approval" in r.json()["detail"], r.text
    assert web.events() == before


def test_a_file_is_kept_as_small_as_it_packs():
    text = PLAN.encode() * 500
    kept = files.packed("plan.csv", text)
    assert set(kept) == {"file", "zlib"} and len(kept["zlib"]) < len(text) / 20
    assert files.is_packed(kept) and files.unpacked(kept) == ("plan.csv", text)
    assert files.packed("x.bin", b"\x00") == {"file": "x.bin", "base64": base64.b64encode(b"\x00").decode()}
    assert not files.is_packed({"file": "x"}) and not files.is_packed("x")
    with pytest.raises(Invalid, match="Split it into smaller files"):
        files.packed("noise.xlsx", random.Random(1).randbytes(900_000))


# ---- the tool, the API and the CLI ------------------------------------------------------------------------

ROWS = [{"Place": "Mill > Pump", "Job": "Grease bearings", "Cycle": "1 months", "Last completion": "02/12/2026"}]


@pytest.fixture()
def tool(web, mill):
    web.tools_in_the_team()
    web.rule("plan_change")
    token = web.token("alex")

    def call(action, **args):
        return web.call("POST", f"{API}/{action}", "alex", args, bearer=token)
    return call


def test_over_the_api_a_dry_run_says_its_held_and_the_rows_wait(web, tool):
    seen = tool("workspace.import_history", rows=ROWS, sheet="plan", profile="Old system").json()  # it's a dry run
    assert seen["dry_run"] is True and seen["needs_approval"]["says"] == ["New task “Grease bearings”: every month"]
    given = {"rows": ROWS, "sheet": "plan", "profile": "Old system", "dry_run": False}
    assert tool("workspace.import_history", **given).status_code == 409 and _tasks(web) == {}
    del given["dry_run"]  # what's sent is the import, not its dry run
    r = tool("approvals.send", changes=[{"do": "workspace.import_history", "args": given}])
    assert r.status_code == 202, r.text
    web.m().remove_import_profile("Old system")  # what it was read with goes with it
    assert _yes(web, r.json()["sent_for_approval"])["done"] is True
    assert _tasks(web) == {"Grease bearings": 1}
    _rebuilt(web)


def test_an_upload_waits_as_its_file_because_the_upload_goes(web, tool):
    from backend.services import uploads

    upload = uploads.create(web.db, "alex", "dataset", "plan.csv", len(PLAN.encode()))[0]["_id"]
    uploads.write_part(web.db, upload, "alex", 0, PLAN.encode(), True)
    given = {"upload_id": upload, "sheet": "plan", "profile": "Old system"}
    assert tool("workspace.import_history", **given).json()["needs_approval"]["who"] == "Eli or Fay"
    r = tool("approvals.send", changes=[{"do": "workspace.import_history", "args": {**given, "dry_run": False}}])
    assert r.status_code == 202, r.text
    uploads.delete(web.db, upload)
    assert _yes(web, r.json()["sent_for_approval"])["done"] is True and set(_tasks(web)) == NEW
    _rebuilt(web)
