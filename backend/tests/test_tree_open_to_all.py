"""The asset tree and failure reports, open to every signed-in account (12 Dec 2026).

An account that isn't allowed the rest of Maintenance (not an operator, not in
MAINTENANCE_EMAILS) can build a tree and file, investigate and close a failure
report, in its own workspace and in a team's, but is still refused work orders,
packages, tasks and the rest. On Free, its own tree holds 5 lines and 5 reports.
"""

import mongomock
import pytest

from backend.maintenance import runtime as maintenance_runtime
from backend.maintenance.service import PROJECTORS
from backend.maintenance.store import GraphStore

UID = "user-plain"
M = "/api/maintenance"


@pytest.fixture()
def api(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    test_db = mongomock.MongoClient()["tree_open_api"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    user = {"uid": UID, "email": "plain@example.org", "name": "Pat", "email_verified": True}
    test_db.users.insert_one({"_id": UID, "email": "plain@example.org", "name": "Pat", "email_verified": True})
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield {"client": TestClient(app), "db": test_db, "user": user, "app": app, "store": store}
    finally:
        app.dependency_overrides.clear()


def _in_team(api):
    from backend.services.access import AccessCtx, get_access

    api["app"].dependency_overrides[get_access] = lambda: AccessCtx(
        user=api["user"], uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
        list_owners=["team:t1"])


def _report_loop(client):
    """Build a position, file a report on it, investigate, act, verify and close."""
    pump = client.post(f"{M}/positions", json={"name": "Pump"})
    assert pump.status_code == 200, pump.text
    pid = pump.json()["id"]
    assert client.get(f"{M}/tree").status_code == 200
    filed = client.post(f"{M}/failure-reports", json={"position_id": pid, "title": "Seal leaking",
                                                     "failure_mode": "Seal wear"})
    assert filed.status_code == 200, filed.text
    rid = filed.json()["id"]
    assert client.get(f"{M}/failure-reports", params={"position_id": pid}).json()["total"] == 1
    inv = client.put(f"{M}/failure-reports/{rid}/investigation", json={"root_cause_category": "wear",
                                                                       "root_cause": "Seal face scored"})
    assert inv.status_code == 200, inv.text
    act = client.post(f"{M}/failure-reports/{rid}/actions", json={"what": "Fit a new seal", "work_order_ref": "WO-12"})
    assert act.status_code == 200, act.text
    [action] = act.json()["actions"]
    assert action["work_order"] is None and action["work_order_ref"] == "WO-12"
    # A work order can't be linked or raised: those are the rest of Maintenance's.
    linked = client.patch(f"{M}/failure-reports/{rid}/actions/{action['id']}", json={"work_order_id": "wo-x"})
    assert linked.status_code == 422 and "work_order_ref" in linked.json()["detail"]
    assert client.post(f"{M}/failure-reports/{rid}/actions/{action['id']}/work-order").status_code == 404
    assert client.patch(f"{M}/failure-reports/{rid}/actions/{action['id']}", json={"status": "done"}).status_code == 200
    assert client.put(f"{M}/failure-reports/{rid}/verification", json={"result": "worked"}).status_code == 200
    closed = client.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed", "note": "Done"})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    return pid


def _the_rest(pid):
    return (
        ("get", f"{M}/work-orders", None),
        ("post", f"{M}/work-orders", {"position_id": pid, "title": "Fix it"}),
        ("get", f"{M}/packages", None),
        ("post", f"{M}/packages", {"name": "Weekly", "position_id": pid, "every": 1, "unit": "weeks"}),
        ("post", f"{M}/positions/{pid}/tasks", {"name": "Inspect", "every": 1, "unit": "weeks"}),
        ("get", f"{M}/overview", None),
        ("get", f"{M}/rcm?rollup_only=true", None),
        ("post", f"{M}/rcm/apply", {"operations": []}),
        ("get", f"{M}/parts", None),
        ("post", f"{M}/positions/{pid}/events", {"name": "Storm"}),
        ("post", f"{M}/requests", {"key": "seal-weeping", "words": "Seal weeping", "on_id": pid}),
    )


def _refused_the_rest(client, pid):
    """Work orders, packages, tasks, strategy and the rest answer 404, as if not there."""
    for method, path, body in _the_rest(pid):
        r = getattr(client, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, path, r.status_code)


def test_the_refused_routes_exist_for_maintenance_users(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    pid = api["client"].post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    for method, path, body in _the_rest(pid):
        r = getattr(api["client"], method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code != 404, (method, path, r.status_code)


def test_access_says_tree_but_not_the_rest(api):
    assert api["client"].get(f"{M}/access").json() == {
        "allowed": False, "tree": True, "graph": False, "edit": False, "edit_tree": True, "keep_reports": False,
        "report": False, "code": None, "why": None, "pro": False, "work_orders": True}


def test_personal_workspace_loop_and_refusals(api):
    pid = _report_loop(api["client"])
    _refused_the_rest(api["client"], pid)


def test_team_workspace_loop_and_refusals(api):
    _in_team(api)
    pid = _report_loop(api["client"])
    _refused_the_rest(api["client"], pid)
    # Written in the team's workspace, not the member's own.
    assert api["store"].nodes("team:t1", "FailureReport") and not api["store"].nodes(UID, "FailureReport")


def test_maintenance_off_hides_the_tree_too(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    assert api["client"].get(f"{M}/tree").status_code == 404
    assert api["client"].get(f"{M}/failure-reports").status_code == 404


def test_free_caps_on_own_tree_and_reports(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    client = api["client"]
    top = client.post(f"{M}/positions", json={"name": "Plant"}).json()["id"]
    for name in ("Pump", "Motor", "Valve"):
        assert client.post(f"{M}/positions", json={"name": name, "parent_id": top}).status_code == 200
    assert client.post(f"{M}/locations", json={"name": "Site"}).status_code == 200  # the 5th line
    refused = client.post(f"{M}/positions", json={"name": "Sixth", "parent_id": top})
    assert refused.status_code == 402
    assert refused.json()["code"] == "cap" and refused.json()["upgrade"] and "5 lines" in refused.json()["detail"]
    assert client.post(f"{M}/items", json={"name": "Spare"}).status_code == 402
    # Five reports, then the sixth is refused.
    for k in range(5):
        r = client.post(f"{M}/failure-reports", json={"position_id": top, "title": f"Trip {k}"})
        assert r.status_code == 200, r.text
    sixth = client.post(f"{M}/failure-reports", json={"position_id": top, "title": "Trip 5"})
    assert sixth.status_code == 402 and sixth.json()["code"] == "cap"
    # The Billing page counts them.
    usage = client.get("/api/billing").json()
    assert usage["usage"]["tree_lines"] == 5 and usage["usage"]["failure_reports"] == 5
    assert usage["caps"]["tree_lines"] == 5 and usage["caps"]["failure_reports"] == 5


def test_a_tree_kept_from_pro_says_how_many_to_delete(api, monkeypatch):
    """Eight lines kept when Pro ended: deleting one still leaves no room, so the refusal counts them."""
    from backend import config

    client = api["client"]
    for k in range(8):
        assert client.post(f"{M}/positions", json={"name": f"P{k}"}).status_code == 200
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    refused = client.post(f"{M}/positions", json={"name": "Ninth"})
    assert refused.status_code == 402
    assert "delete 4 you no longer need to save another. You have 8, and they all stay" in refused.json()["detail"]


def test_no_caps_in_a_team_or_for_maintenance_users(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    _in_team(api)
    for k in range(7):
        assert api["client"].post(f"{M}/positions", json={"name": f"P{k}"}).status_code == 200
    api["app"].dependency_overrides.pop(__import__("backend.services.access", fromlist=["get_access"]).get_access)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    for k in range(7):
        assert api["client"].post(f"{M}/positions", json={"name": f"Q{k}"}).status_code == 200


# -- the tree in Excel, both ways (22 Dec 2026)

def _import(client, rows, dry_run=False, header=("Path",)):
    """The tree sheet as a CSV of ``rows`` (a path alone, or one cell per ``header``)."""
    import csv
    import io

    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for row in rows:
        w.writerow([row] if isinstance(row, str) else row)
    return client.post(f"{M}/hierarchy/import", files={"file": ("tree.csv", out.getvalue().encode(), "text/csv")},
                       data={"dry_run": str(dry_run).lower()})


def test_the_tree_exports_and_imports_again(api):
    client = api["client"]
    header = ("Path", "Location", "Item", "Installed on")
    done = _import(client, [("Plant", "Site", "", ""), ("Plant > Pump", "Site", "Pump set", "2025-03-15")], header=header)
    assert done.status_code == 200, done.text
    assert done.json()["positions_created"] == 2 and done.json()["items_created"] == 1
    assert "tree_lines" not in done.json()["limits"]  # no Free limit with billing off
    book = client.get(f"{M}/hierarchy/export")
    assert book.status_code == 200 and "spreadsheetml" in book.headers["content-type"]
    again = client.post(f"{M}/hierarchy/import", files={"file": ("tree.xlsx", book.content)}, data={"dry_run": "true"})
    assert again.status_code == 200, again.text
    assert again.json()["ok"] and again.json()["positions_unchanged"] == 2 and not again.json()["positions_created"]


def test_an_import_past_the_free_limit_writes_nothing(api, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    client, store = api["client"], api["store"]
    assert client.post(f"{M}/positions", json={"name": "Plant"}).status_code == 200
    before, events = store.snapshot(), store.event_count(UID)
    # Three positions, an item and a location: 5 more lines beside the one there.
    header = ("Path", "Location", "Item", "Installed on")
    rows = [("Pump", "Site", "Pump set", "2025-03"), ("Motor", "", "", ""), ("Valve", "", "", "")]
    preview = _import(client, rows, dry_run=True, header=header).json()
    assert preview["limits"]["tree_lines"] == {"now": 1, "adding": 5, "max": 5, "room": 4, "fits": False}
    assert not preview["ok"] and "5 lines" in preview["cap"] and "nothing is imported" in preview["summary"]
    refused = _import(client, rows, header=header)
    assert refused.status_code == 402
    assert refused.json()["code"] == "cap" and refused.json()["upgrade"] and refused.json()["detail"] == preview["cap"]
    assert store.snapshot() == before and store.event_count(UID) == events
    # One line fewer fits, exactly to the limit; the same file again adds nothing, so it's never over.
    done = _import(client, rows[:2], header=header)
    assert done.status_code == 200, done.text
    assert client.get("/api/billing").json()["usage"]["tree_lines"] == 5
    assert _import(client, rows[:2], dry_run=True, header=header).json()["ok"]


def test_no_import_limit_on_pro_or_in_a_team(api, monkeypatch):
    from backend import config
    from backend.services import billing as billing_service

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    rows = [f"P{k}" for k in range(9)]
    real = billing_service.account
    monkeypatch.setattr(billing_service, "account", lambda db, uid: {**real(db, uid), "active_plan": "pro"})
    assert _import(api["client"], rows).status_code == 200
    monkeypatch.setattr(billing_service, "account", real)
    _in_team(api)
    assert _import(api["client"], rows).status_code == 200


def test_an_import_leaves_out_what_the_account_cant_set_by_hand(api):
    header = ("Path", "Item", "Installed on", "Item class", "Counter", "Reading")
    out = _import(api["client"], [("Pump", "Pump set", "2025-03", "Rotating > Pumps", "hours", "1200")],
                  header=header).json()
    assert out["positions_created"] == 1 and not out["classes_created"] and not out["counters_created"]
    assert {n["text"].split(" is left out")[0] for n in out["notes"]} == {"Item class", "Counter"}
    store = api["store"]
    assert not store.nodes(UID, "ItemClass") and not store.nodes(UID, "MeasurementPoint")


def test_an_export_leaves_out_what_the_account_cant_read(api, monkeypatch):
    from backend import config

    header = ("Path", "Item", "Installed on", "Item class", "Counter", "Reading")
    row = [("Pump", "Pump set", "2025-03", "Rotating", "hours", "1200")]
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    assert _import(api["client"], row, header=header).json()["counters_created"] == 1
    full = api["client"].get(f"{M}/hierarchy/export", params={"format": "csv"}).text
    assert "1200" in full and "Rotating" in full
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    plain = api["client"].get(f"{M}/hierarchy/export", params={"format": "csv"}).text
    assert "Pump set" in plain and "1200" not in plain and "Rotating" not in plain


def test_a_view_only_member_can_export_and_not_import(api, monkeypatch):
    from backend.services import access as access_service

    assert _import(api["client"], ["Pump"]).status_code == 200
    monkeypatch.setattr(access_service, "workspace_write_denial", lambda ctx: (403, {"detail": "View only."}))
    assert api["client"].get(f"{M}/hierarchy/export").status_code == 200
    assert _import(api["client"], ["Motor"]).status_code == 403


# -- FME(C)A scoring (22 Dec 2026)

SCORES = {"severity": 7, "occurrence": 4, "detection": 5}
CRIT = {"failure_rate": 1e-4, "mode_ratio": 0.4, "loss_probability": 0.5, "operating_time": 1000}


def _scored(client):
    """A position with a function, one failure mode under it scored, one under none: the ids."""
    pid = client.post(f"{M}/positions", json={"name": "Pump"}).json()["id"]
    fn = client.post(f"{M}/positions/{pid}/functions", json={"text": "Pump 500 L/min"})
    assert fn.status_code == 200, fn.text
    fid = fn.json()["id"]
    mid = client.post(f"{M}/positions/{pid}/failure-modes", json={"text": "Seal leaks", "function_id": fid}).json()["id"]
    loose = client.post(f"{M}/positions/{pid}/failure-modes", json={"text": "Bearing seizes"}).json()["id"]
    assert client.patch(f"{M}/failure-modes/{mid}", json={**SCORES, **CRIT, "effects": "Leaks"}).status_code == 200
    return pid, fid, mid, loose


def test_an_fmea_is_built_scored_read_and_downloaded(api):
    import io

    from openpyxl import load_workbook

    client = api["client"]
    pid, fid, mid, loose = _scored(client)
    for path in (f"{M}/rcm", f"{M}/rcm?within={pid}", f"{M}/positions/{pid}/rcm"):
        [p] = client.get(path).json()["positions"]
        [mode] = p["functions"][0]["modes"]
        assert (mode["rpn"], mode["ap"], mode["effects"]) == (140, "M", "Leaks")
        assert mode["cm"] == pytest.approx(0.5 * 0.4 * 1e-4 * 1000)  # 0.02 by hand
        assert p["fmea"]["scored"] == 1 and p["fmea"]["modes"] == 2 and p["fmea"]["cr"] == pytest.approx(0.02)
        assert [m["id"] for m in p["unassigned"]] == [loose]
    # Moved under the function, then deleted and brought back.
    assert client.post(f"{M}/failure-modes/{loose}/assign", json={"function_id": fid}).status_code == 200
    assert client.delete(f"{M}/failure-modes/{loose}?cascade=true&dry_run=true").status_code == 200
    assert client.delete(f"{M}/failure-modes/{loose}?cascade=true").status_code == 200
    assert len(client.get(f"{M}/rcm").json()["positions"][0]["functions"][0]["modes"]) == 1
    assert client.post(f"{M}/rcm/{loose}/restore").status_code == 200
    assert len(client.get(f"{M}/rcm").json()["positions"][0]["functions"][0]["modes"]) == 2
    book = client.get(f"{M}/positions/{pid}/fmea.xlsx")
    rows = list(load_workbook(io.BytesIO(book.content)).active.values)
    assert any("Seal leaks" in r and 140 in r for r in rows)
    assert not {"Decision", "Task", "Performance standard", "Evidence check", "Failure mode notes"} & set(rows[0])
    assert {"Function", "Failure mode", "RPN", "Action priority", "Mode criticality"} <= set(rows[0])


def _names_and_words(value):
    """Every key and every text in an answer."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _names_and_words(v)
    elif isinstance(value, list):
        for v in value:
            yield from _names_and_words(v)
    elif isinstance(value, str):
        yield value


def test_an_fmea_read_has_nothing_of_the_rcm_in_it(api, monkeypatch):
    """What someone with all of Maintenance adds in the same workspace doesn't show in this account's
    reads, its Excel sheet or its writes' answers, and it can't be deleted from here."""
    import io

    from openpyxl import load_workbook

    from backend import config

    client = api["client"]
    pid, fid, mid, _ = _scored(client)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"plain@example.org"})
    secret = "SECRET"
    ok = [
        client.patch(f"{M}/functions/{fid}", json={"notes": f"{secret} working"}),
        client.post(f"{M}/functions/{fid}/standards", json={"text": f"{secret} at least 500 L/min"}),
        client.post(f"{M}/functions/{fid}/failures", json={"text": "No flow", "notes": f"{secret} why"}),
        client.patch(f"{M}/failure-modes/{mid}", json={"notes": f"{secret} rationale"}),
        client.put(f"{M}/failure-modes/{mid}/decision", json={"consequence": "safety", "decision": {
            "outcome": "fixed_interval", "task": f"{secret} replace the seal", "interval": 6, "interval_unit": "months"}}),
    ]
    assert [r.status_code for r in ok] == [200] * 5, [r.text for r in ok]
    full = client.get(f"{M}/positions/{pid}/rcm").text
    assert full.count(secret) >= 4  # there for those allowed it
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    reads = [client.get(f"{M}/rcm"), client.get(f"{M}/positions/{pid}/rcm"),
             client.patch(f"{M}/failure-modes/{mid}", json={"severity": 8}),
             client.patch(f"{M}/functions/{fid}", json={"text": "Pump 600 L/min"})]
    for r in reads:
        assert r.status_code == 200, r.text
        assert secret not in r.text and "fixed_interval" not in r.text
        assert not {"evidence", "needs_review", "advice", "costs", "rate_from", "consequence_words"} & set(_names_and_words(r.json()))
    [seal] = [x for x in client.get(f"{M}/positions/{pid}").json()["failure_modes"] if x["id"] == mid]
    assert seal["outcome"] is None and "outcomes" not in seal
    book = client.get(f"{M}/positions/{pid}/fmea.xlsx")
    cells = [c for row in load_workbook(io.BytesIO(book.content)).active.values for c in row if isinstance(c, str)]
    assert "Seal leaks" in cells and not any(secret in c for c in cells)
    for path in (f"failure-modes/{mid}", f"functions/{fid}"):
        for query in ("", "?cascade=true", "?cascade=true&dry_run=true"):
            r = client.delete(f"{M}/{path}{query}")
            assert r.status_code == 422 and "can't be deleted from this account" in r.json()["detail"], (path, query)


def test_a_functions_standard_and_notes_are_refused_not_dropped(api):
    client = api["client"]
    pid, fid, _, _ = _scored(client)
    for body in ({"text": "Hold", "standard": "10 bar"}, {"text": "Hold", "notes": "Why"}):
        assert client.post(f"{M}/positions/{pid}/functions", json=body).status_code == 422
        assert client.patch(f"{M}/functions/{fid}", json=body).status_code == 422


def test_a_view_only_member_reads_the_fmea_and_cant_change_it(api, monkeypatch):
    from backend.services import access as access_service

    client = api["client"]
    pid, fid, mid, loose = _scored(client)
    monkeypatch.setattr(access_service, "workspace_write_denial", lambda ctx: (403, {"detail": "View only."}))
    assert client.get(f"{M}/rcm").status_code == 200
    for r in (client.post(f"{M}/positions/{pid}/functions", json={"text": "Hold"}),
              client.patch(f"{M}/failure-modes/{mid}", json=SCORES), client.delete(f"{M}/failure-modes/{loose}"),
              client.delete(f"{M}/functions/{fid}"), client.post(f"{M}/failure-modes/{loose}/assign", json={"function_id": fid}),
              client.post(f"{M}/rcm/{mid}/restore")):
        assert r.status_code == 403
