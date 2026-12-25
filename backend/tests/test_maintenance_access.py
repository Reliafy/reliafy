"""Who may open Maintenance, asked the same way by every way in (backend/maintenance/access.py):
MAINTENANCE_FOR_PRO off, the people let in one by one; on, every workspace whose Pro covers it.

The walk goes over every maintenance route the app serves, as one person of each kind, so a new
route is covered the day it's added: one without a known gate fails here until it has one."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.maintenance.access import (
    ENDED_MSG, PRO_MSG, access_of, allowed, holds_records,
)
from backend.maintenance.service import Maintenance
from backend.services.access import FROZEN_MSG, MEMBER_PRO_MSG, get_access
from backend.tests.maintenance_people import (
    ENDED, FREE, LAPSED, LISTED, M, MARK, MEMBER_FREE, MEMBER_PRO, OPERATOR, OWNER, PRO, ask, deployment, filled, routes,
    seed, user_of,
)

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def on(monkeypatch):
    yield from _deployed(monkeypatch, True)


@pytest.fixture
def off(monkeypatch):
    yield from _deployed(monkeypatch, False)


def _deployed(monkeypatch, for_pro):
    d = deployment(monkeypatch, for_pro)
    try:
        yield d | {"client": TestClient(d["app"], raise_server_exceptions=False)}
    finally:
        d["app"].dependency_overrides.clear()


def _ctx(d, uid, team=None):
    return get_access(user=user_of(uid), session=d["db"], x_workspace_id=team)


def _had_pro(d, org, uid):
    """The workspace holds work from when it had Pro."""
    return seed(Maintenance(d["store"], org, uid))


# ---- the one question --------------------------------------------------------------------------

# (who, team) -> all, edit, edit_tree, code. A team "t-frozen" is one whose owner's Pro ended.
ON = [
    (FREE, None, False, False, True, "pro_required"),
    (PRO, None, True, True, True, None),
    (OPERATOR, None, True, True, True, None),
    (LISTED, None, True, True, True, None),
    (OWNER, "t-live", True, True, True, None),
    (MEMBER_PRO, "t-live", True, True, True, None),
    (MEMBER_FREE, "t-live", True, False, False, "member_pro_required"),
    (MEMBER_PRO, "t-frozen", False, False, False, "team_frozen"),
    (MEMBER_FREE, "t-frozen", False, False, False, "team_frozen"),
    (LAPSED, "t-frozen", False, False, False, "team_frozen"),
]
OFF = [
    (FREE, None, False, False, True, None),
    (PRO, None, False, False, True, None),
    (OPERATOR, None, True, True, True, None),
    (LISTED, None, True, True, True, None),
    (OWNER, "t-live", False, False, True, None),
    (MEMBER_PRO, "t-live", False, False, True, None),
    (MEMBER_FREE, "t-live", False, False, False, "member_pro_required"),
    (MEMBER_PRO, "t-frozen", False, False, False, "team_frozen"),
]


def _answers(d, rows):
    for uid, team, all_, edit, edit_tree, code in rows:
        a = access_of(_ctx(d, uid, team))
        assert (a.tree, a.all, a.edit, a.edit_tree, a.code) == (True, all_, edit, edit_tree, code), (uid, team)
        # The same answer for the person and the workspace's owner id, as an upload link or a job asks it.
        assert access_of(user_of(uid), f"team:{team}" if team else None) == a, (uid, team)


def test_with_pro_every_workspace_its_plan_covers(on):
    _answers(on, ON)


def test_off_only_the_people_let_in_one_by_one(off):
    _answers(off, OFF)


def test_someone_outside_a_team_has_nothing_in_it(on):
    assert not access_of(user_of(FREE), "team:t-live").all and not access_of(user_of(PRO), "team:t-live").tree
    assert not allowed(user_of(PRO), FREE)
    assert not allowed(None) and not allowed({})


def test_with_no_plans_at_all_everyone_has_it(monkeypatch):
    """A self-hosted install (billing off) that turns the setting on."""
    d = deployment(monkeypatch, for_pro=True, billing=False)
    try:
        for uid, team in ((FREE, None), (MEMBER_FREE, "t-live"), (MEMBER_FREE, "t-frozen")):
            assert access_of(_ctx(d, uid, team)).edit
    finally:
        d["app"].dependency_overrides.clear()


def test_sign_in_off_has_everything_either_way(monkeypatch):
    from backend import config

    for for_pro in (False, True):
        d = deployment(monkeypatch, for_pro, billing=False)
        monkeypatch.setattr(config, "AUTH_DISABLED", True)
        d["app"].dependency_overrides.clear()
        assert access_of(user_of(FREE)).edit
        got = TestClient(d["app"]).get(f"{M}/access").json()
        assert got["allowed"] and got["edit"] and got["why"] is None


def test_maintenance_off_is_off_for_everyone(on, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", False)
    for uid in (PRO, OPERATOR, LISTED):
        a = access_of(user_of(uid))
        assert not (a.tree or a.all or a.edit)


def test_a_plan_that_ended_leaves_everything_to_read(on):
    client = on["client"]
    ids = _had_pro(on, ENDED, ENDED)
    on["as_"](ENDED)
    a = access_of(user_of(ENDED))
    assert (a.all, a.edit, a.edit_tree, a.code) == (True, False, True, "maintenance_ended")
    # All of it opens.
    for path in ("overview", "work-orders", "packages", "parts", f"work-orders/{ids['work_order_id']}",
                 "due", f"packages/{ids['package_id']}"):
        assert client.get(f"{M}/{path}").status_code == 200, path
    # A change to the rest is refused, saying why; nothing is written.
    before = on["store"].event_count(ENDED)
    for method, path, body in (("post", "work-orders", {"position_id": ids["position_id"], "title": "Fix"}),
                               ("post", f"points/{ids['point_id']}/readings", {"value": 4}),
                               ("post", "packages", {"name": "Weekly", "position_id": ids["position_id"]})):
        got = getattr(client, method)(f"{M}/{path}", json=body)
        assert got.status_code == 402, path
        assert got.json() == {"detail": ENDED_MSG, "code": "maintenance_ended", "upgrade": True}
    assert on["store"].event_count(ENDED) == before
    # The tree and its failure reports change as a Free account's do, within its limits.
    assert client.patch(f"{M}/positions/{ids['position_id']}", json={"description": "Renamed"}).status_code == 200
    capped = client.post(f"{M}/positions", json={"name": "One more"})
    assert capped.status_code == 402 and capped.json()["code"] == "cap"


def test_pro_again_carries_on_where_it_was(on):
    ids = _had_pro(on, ENDED, ENDED)
    kept = on["store"].snapshot()
    on["db"].users.update_one({"_id": ENDED}, {"$set": {"plan": "pro"}})
    on["as_"](ENDED)
    a = access_of(user_of(ENDED))
    assert a.edit and a.why is None and on["store"].snapshot() == kept
    order = on["client"].get(f"{M}/work-orders/{ids['work_order_id']}").json()
    assert order["status"] == "open"
    assert on["client"].post(f"{M}/points/{ids['point_id']}/readings", json={"value": 4}).status_code == 200


def test_what_a_free_account_makes_never_reads_as_a_plan_that_ended(on):
    """Everything the tree and failure reports can make, by every route open to a Free account."""
    client = on["client"]
    on["as_"](FREE)
    plant = client.post(f"{M}/positions", json={"name": "Plant"}).json()["id"]
    pump = client.post(f"{M}/positions", json={"name": "Pump", "parent_id": plant,
                                               "new_item": {"name": "Pump set"}}).json()["id"]
    assert client.post(f"{M}/positions/{pump}/failure-modes", json={"text": "Seal worn"}).status_code == 200
    assert client.post(f"{M}/positions/{pump}/backup", json={}).status_code == 200
    report = client.post(f"{M}/failure-reports", json={"position_id": pump, "title": "Leak"}).json()["id"]
    assert client.post(f"{M}/failure-reports/{report}/actions", json={"what": "New seal"}).status_code == 200
    stop = client.post(f"{M}/stops", json={"report_id": report, "hours": 3, "on": "2026-02-01"}).json()["id"]
    assert client.patch(f"{M}/stops/{stop}", json={"hours": 4}).json()["hours"] == 4
    assert client.get(f"{M}/positions/{pump}/downtime?start=2026-01-01&end=2026-03-01").json()["unplanned_hours"] == 4
    refused = client.post(f"{M}/stops", json={"work_order_id": "w1", "hours": 3, "on": "2026-02-01"})
    assert refused.status_code == 422 and "aren't available on your account" in refused.json()["detail"]
    assert not holds_records(FREE)
    assert access_of(user_of(FREE)).code == "pro_required"


def test_a_frozen_team_with_work_in_it_opens_to_read(on):
    client = on["client"]
    ids = _had_pro(on, "team:t-frozen", LAPSED)
    for uid in (LAPSED, MEMBER_PRO, MEMBER_FREE):
        there = on["as_"](uid, "t-frozen")
        assert client.get(f"{M}/work-orders/{ids['work_order_id']}", headers=there).status_code == 200
        for path, body in (("work-orders", {"position_id": ids["position_id"], "title": "Fix"}),
                           ("positions", {"name": "New"})):
            got = client.post(f"{M}/{path}", json=body, headers=there)
            assert (got.status_code, got.json()["code"], got.json()["detail"]) == (402, "team_frozen", FROZEN_MSG)


# ---- a field report's last day --------------------------------------------------------------------

@pytest.fixture
def report_files(on, tmp_path, monkeypatch):
    """Where field reports' content goes in this test."""
    from backend.maintenance import captures, photos, runtime

    files = captures.FileCaptureStore(str(tmp_path / "captures"))
    monkeypatch.setattr(runtime, "_capture_store", files)
    monkeypatch.setattr(runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path / "photos")))
    return files


def _report(d, org, uid, notes="Seal weeping", on_day=None) -> str:
    """A field report made in a workspace while it could be."""
    from uuid import uuid4

    from backend.maintenance.runtime import captures_for

    m = Maintenance(d["store"], org, uid)
    if on_day:
        m.today = lambda: on_day
    return captures_for(m).create(uuid4().hex, notes=notes)["id"]


def test_after_a_plan_ends_a_field_report_can_still_be_kept_or_deleted(on, report_files):
    client = on["client"]
    kept, gone = _report(on, ENDED, ENDED), _report(on, ENDED, ENDED)
    on["as_"](ENDED)
    assert client.get(f"{M}/access").json()["keep_reports"] is True
    got = client.post(f"{M}/captures/{kept}/keep", json={"keep": True})
    assert (got.status_code, got.json()["keep"], got.json()["expires_on"]) == (200, True, None)
    assert client.post(f"{M}/captures/{kept}/keep", json={"keep": False}).json()["expires_on"]
    assert client.delete(f"{M}/captures/{gone}").status_code == 200
    assert client.get(f"{M}/captures/{gone}").json()["expired"] and report_files.content(gone, ENDED) is None
    assert report_files.content(kept, ENDED)["notes"] == "Seal weeping"
    # Everything else about a report stays as it is.
    before = on["store"].event_count(ENDED)
    got = client.post(f"{M}/captures/{kept}/status", json={"status": "done"})
    assert (got.status_code, got.json()["code"], got.json()["detail"]) == (402, "maintenance_ended", ENDED_MSG)
    assert on["store"].event_count(ENDED) == before


@pytest.mark.parametrize("uid,team,code,why", [
    (LAPSED, "t-frozen", "team_frozen", FROZEN_MSG), (MEMBER_PRO, "t-frozen", "team_frozen", FROZEN_MSG),
    (MEMBER_FREE, "t-live", "member_pro_required", MEMBER_PRO_MSG)])
def test_in_a_team_that_can_only_be_read_a_field_report_is_only_read(on, report_files, uid, team, code, why):
    org = f"team:{team}"
    cid = _report(on, org, LAPSED)
    there = on["as_"](uid, team)
    client, before = on["client"], on["store"].event_count(org)
    assert client.get(f"{M}/access", headers=there).json()["keep_reports"] is False
    assert client.get(f"{M}/captures/{cid}", headers=there).json()["notes"] == "Seal weeping"
    for got in (client.post(f"{M}/captures/{cid}/keep", json={"keep": True}, headers=there),
                client.delete(f"{M}/captures/{cid}", headers=there)):
        assert (got.status_code, got.json()["code"], got.json()["detail"]) == (402, code, why)
    assert on["store"].event_count(org) == before and report_files.content(cid, org)


def test_a_field_report_goes_on_its_day_plan_or_no_plan(on, report_files, monkeypatch):
    """In a workspace with Pro, one whose plan ended, a team's and a frozen team's: deleted on the day
    each report shows, not before, and a kept one stays."""
    from datetime import date

    from backend.maintenance import daily

    places = {PRO: PRO, ENDED: ENDED, "team:t-live": OWNER, "team:t-frozen": LAPSED}
    due = {org: _report(on, org, uid, on_day="2026-08-01") for org, uid in places.items()}
    later = {org: _report(on, org, uid, on_day="2026-08-02") for org, uid in places.items()}
    kept = _report(on, ENDED, ENDED, on_day="2026-08-01")
    on["as_"](ENDED)
    assert on["client"].post(f"{M}/captures/{kept}/keep", json={"keep": True}).status_code == 200
    assert on["client"].get(f"{M}/captures/{due[ENDED]}").json()["expires_on"] == "2026-10-30"
    for day, expired in (("2026-10-29", 0), ("2026-10-30", 4)):
        monkeypatch.setattr(Maintenance, "today", lambda self, day=day: day)
        result = daily.run(on["db"], on["store"], today=date.fromisoformat(day))
        assert result["field_reports"] == {"orgs": 4, "expired": expired}
    assert all(report_files.content(cid, org) is None for org, cid in due.items())
    assert all(report_files.content(cid, org) for org, cid in [*later.items(), (ENDED, kept)])


def test_the_answer_the_app_loads_with(on):
    client = on["client"]
    on["as_"](FREE)
    assert client.get(f"{M}/access").json() == {
        "allowed": False, "tree": True, "graph": False, "edit": False, "edit_tree": True, "keep_reports": False,
        "report": False, "code": "pro_required", "why": PRO_MSG, "pro": True, "work_orders": True}
    there = on["as_"](MEMBER_FREE, "t-live")
    got = client.get(f"{M}/access", headers=there).json()
    assert got == {"allowed": True, "tree": True, "graph": False, "edit": False, "edit_tree": False,
                   "keep_reports": False, "report": True, "code": "member_pro_required", "why": MEMBER_PRO_MSG, "pro": False,
                   "work_orders": True}
    # The app's first load carries the same answer, for the workspace it asks about.
    boot = client.get("/api/me/bootstrap", headers=there).json()
    assert boot["parts"]["maintenance_access"] == got


# ---- the walk: every route, every kind of person -------------------------------------------------

#: Routes with no gate of the six below, and why.
OTHER_GATES = {
    f"{M}/access": "says what the caller may do",
    f"{M}/skipped": "operators only (test_maintenance_skip_log.py)",
    f"{M}/rcm/options": "the words the RCM forms offer: nobody's data",
    f"{M}/rcm/interval/on-condition": "a calculation from the numbers sent; the position's duty only where allowed",
    f"{M}/rcm/interval/failure-finding": "as above",
    f"{M}/graph/query": "graph_query_allowed, 404 for everyone else (test_graph_query.py)",
    f"{M}/graph/schema": "as above",
    f"{M}/graph/design": "as above",
    f"{M}/scan/{{id}}": "whoever is signed in, in the workspaces they are in (test_labels.py)",
    "/internal/maintenance/export/run": "the job queue's own signed call (test_maintenance_export_all.py)",
}
PUBLIC = ("/photos/up/", f"{M}/document-links/")  # the link's token is the credential
API = ("/api/v1/maintenance/", "/api/ingest/maintenance/")  # a token or a signed-in phone: see below

#: POSTs and PATCHes that change nothing in the workspace, so whoever may read may make them.
READS = {
    f"{M}/positions/{{position_id}}/rcm/import/preview", f"{M}/tasks/{{task_id}}/optimise",
    f"{M}/tasks/{{task_id}}/value", f"{M}/schedule/dates", f"{M}/rbd-tree-plan", f"{M}/rbd-ages-now",
    f"{M}/positions/{{position_id}}/bayes", f"{M}/positions/{{position_id}}/prediction",
    f"{M}/positions/{{position_id}}/fit-preview",
    f"{M}/tasks/{{task_id}}/impact", f"{M}/plan/impact",  # what a change would touch, worked out on a copy
    f"{M}/export",  # has a file made of what they can read
    f"{M}/approvals/try",  # who a made-up change would ask
    f"{M}/settings",  # the reader's own daily email; the workspace's own choices are checked inside
}


def _routes_by_gate(app):
    from backend.routers import maintenance_exports, webhooks
    from backend.routers.maintenance import _base, approvals, people

    def gates_of(dependant):  # approvals ask theirs through a dependency of their own
        for d in dependant.dependencies:
            if d.call in gates:
                yield gates[d.call]
            else:
                yield from gates_of(d)

    # Webhooks: whoever runs the workspace changes them, on Pro, and may always delete one.
    gates = {webhooks.reader: "read", webhooks.owner: "webhook_delete", webhooks.manager: "webhooks",
             maintenance_exports.exporter: "tree", approvals.answering: "answer",
             people.rates_write: "rates",  # an hourly rate: as a change, by whoever runs the workspace
             _base.maintenance: "read", _base.maintenance_write: "write", _base.tree_maintenance: "tree",
             _base.tree_maintenance_write: "tree_write", _base.maintenance_keep_reports: "keep_reports",
             _base.maintenance_report: "report"}
    out = []
    for r in routes(app):
        if r.path in OTHER_GATES or r.path.startswith(PUBLIC + API):
            continue
        found = set(gates_of(r.dependant))
        assert len(found) == 1, f"{r.path}: one of maintenance, maintenance_write, maintenance_keep_reports, " \
                                f"tree_maintenance and tree_maintenance_write says who may use it " \
                                f"(found {found or 'none'})"
        [gate] = found
        out.extend((method, r.path, gate) for method in sorted(r.methods))
    return out


def test_every_route_that_changes_something_asks_who_may_change_it(on):
    for method, path, gate in _routes_by_gate(on["app"]):
        if method in ("GET", "HEAD"):
            assert gate in ("read", "tree") or path.endswith("/deliveries"), f"{path} reads"
        elif path not in READS:
            assert gate in ("write", "tree_write", "keep_reports", "webhooks", "webhook_delete", "rates", "answer",
                            "report"), \
                f"{method} {path} changes the workspace"


def test_only_keeping_and_deleting_a_field_report_ask_about_that(on):
    """The gate an ended plan passes lets through nothing else."""
    assert {(method, path) for method, path, gate in _routes_by_gate(on["app"]) if gate == "keep_reports"} == {
        ("POST", f"{M}/captures/{{capture_id}}/keep"), ("DELETE", f"{M}/captures/{{capture_id}}")}


def test_only_answering_a_request_and_a_stand_in_are_open_to_someone_who_may_only_view(on):
    """A rule may name anyone in the team (approvals/people.py): what they answer is theirs to write."""
    assert {(method, path) for method, path, gate in _routes_by_gate(on["app"]) if gate == "answer"} == {
        ("POST", f"{M}/approvals/{{request_id}}/answer"), ("POST", f"{M}/approvals/stand-ins"),
        ("DELETE", f"{M}/approvals/stand-ins/{{stand_in_id}}")}


def test_only_reporting_a_problem_is_open_to_a_view_only_member_besides(on):
    """Their own request and its photos (test_work_requests_access.py holds them to that)."""
    assert {(method, path) for method, path, gate in _routes_by_gate(on["app"]) if gate == "report"} == {
        ("POST", f"{M}/requests"), ("POST", f"{M}/requests/{{request_id}}/photos/{{key}}")}


# Who, where, and what each gate answers them: None (let in), or (status, code).
CLOSED = (402, "pro_required")
VIEW = (402, "member_pro_required")
FROZEN = (402, "team_frozen")
ENDS = (402, "maintenance_ended")
GATES = ("read", "write", "rates", "keep_reports", "tree", "tree_write", "webhooks", "webhook_delete", "answer", "report")
OWNERS = dict.fromkeys(("webhooks", "webhook_delete"), (403, None))  # a member can't change a team's webhooks
WALK_ON = [
    (None, None, dict.fromkeys(GATES, (401, None))),
    (FREE, None, dict.fromkeys(("read", "write", "rates", "keep_reports", "webhooks", "webhook_delete", "answer", "report"), CLOSED)),
    (ENDED, None, {"write": ENDS, "rates": ENDS, "report": ENDS, "webhooks": CLOSED}),
    (PRO, None, {}),
    (OPERATOR, None, {}),
    (OWNER, "t-live", {}),
    (MEMBER_PRO, "t-live", {"rates": (403, None), **OWNERS}),
    (MEMBER_FREE, "t-live", {"write": VIEW, "rates": VIEW, "keep_reports": VIEW, "tree_write": VIEW, **OWNERS}),
    (MEMBER_PRO, "t-frozen", {"write": FROZEN, "rates": FROZEN, "keep_reports": FROZEN, "tree_write": FROZEN,
                              "answer": FROZEN, "report": FROZEN, **OWNERS}),
    (LAPSED, "t-frozen", {"write": FROZEN, "rates": FROZEN, "keep_reports": FROZEN, "tree_write": FROZEN,
                          "answer": FROZEN, "report": FROZEN, "webhooks": FROZEN}),
]
NOT_THERE = (404, None)
SHUT = dict.fromkeys(("read", "write", "rates", "keep_reports", "webhooks", "webhook_delete", "answer", "report"), NOT_THERE)
WALK_OFF = [
    (None, None, WALK_ON[0][2]),
    (FREE, None, SHUT),
    (PRO, None, SHUT),
    (MEMBER_PRO, "t-live", SHUT),
    (MEMBER_FREE, "t-live", SHUT | {"tree_write": VIEW}),
    (OPERATOR, None, {}),
    (LISTED, None, {"webhooks": CLOSED}),
]


#: Changes that are the team's owner's, besides the gate: 403 for its other members.
THE_OWNERS = (f"{M}/approvals/groups", f"{M}/approvals/rules")


def _walk(d, uid, team, expected):
    org = f"team:{team}" if team else uid
    ids = _had_pro(d, org, uid) if uid and "read" not in expected else {}
    headers = d["as_"](uid, team)
    count = d["store"].event_count(org) if uid else 0
    wrong = []
    for method, path, gate in _routes_by_gate(d["app"]):
        got = ask(d["client"], method, path, ids, headers)
        want = expected.get(gate)
        body = got.json() if got.headers.get("content-type", "").startswith("application/json") else {}
        code = body.get("code") if isinstance(body, dict) else None
        if want is None:
            theirs = got.status_code == 403 and team and path.startswith(THE_OWNERS)
            ok = got.status_code < 500 and (theirs or got.status_code not in (401, 403)) and code not in (
                "pro_required", "maintenance_ended", "member_pro_required", "team_frozen")
        else:
            ok = (got.status_code, code) == want
        if not ok:
            wrong.append((method, path, gate, got.status_code, body if isinstance(body, dict) else ""))
        elif want is not None or method == "GET":  # refused, or a read: nothing was written
            now = d["store"].event_count(org) if uid else 0
            if now != count:
                wrong.append((method, path, gate, "wrote", now - count))
        count = d["store"].event_count(org) if uid else 0
    assert not wrong, "\n".join(map(str, wrong))


@pytest.mark.parametrize("uid,team,expected", WALK_ON, ids=lambda v: v if isinstance(v, str) else None)
def test_every_route_with_maintenance_in_pro(on, uid, team, expected):
    _walk(on, uid, team, expected)


@pytest.mark.parametrize("uid,team,expected", WALK_OFF, ids=lambda v: v if isinstance(v, str) else None)
def test_every_route_with_the_setting_off(off, uid, team, expected):
    _walk(off, uid, team, expected)


@pytest.mark.parametrize("uid,team,may", [(PRO, None, True), (ENDED, None, False), (OWNER, "t-live", True),
                                          (MEMBER_FREE, "t-live", False), (LAPSED, "t-frozen", False)])
def test_the_plan_pages_offer_changes_to_those_who_may_make_them(on, uid, team, may):
    """The plan's pages, its drafts and what a task counts from: read by whoever may read, changed by whoever may."""
    ids = _had_pro(on, f"team:{team}" if team else uid, uid)
    headers, c = on["as_"](uid, team), on["client"]
    for path in ("plans", f"plans/on/{ids['position_id']}", f"plan-drafts/{ids['draft_id']}"):
        assert c.get(f"{M}/{path}", headers=headers).json()["can_edit"] is may, path
    changes = [("PATCH", f"tasks/{ids['task_id']}", {"counts_from": "plan"}),
               ("POST", f"visits/{ids['package_id']}/defer", {"to": "2099-01-01", "reason": "Shut"}),
               ("POST", f"plan-drafts/{ids['draft_id']}/issue", {})]
    got = [c.request(method, f"{M}/{path}", json=body, headers=headers) for method, path, body in changes]
    assert all((r.status_code == 402) is not may for r in got), [r.text for r in got]


# ---- another workspace's records -------------------------------------------------------------------

@pytest.mark.parametrize("uid,team", [(PRO, None), (MEMBER_PRO, None), (OPERATOR, None), (PRO, "t-live"),
                                      (FREE, None)])
def test_no_route_answers_with_another_workspaces_records(on, uid, team, monkeypatch):
    """Every route, asked with the ids of a team's records in its path and its query, by someone outside
    the team, by a member in their own workspace, and by someone naming the team in the header."""
    from backend.maintenance import webhook_events
    from backend.services import webhooks

    ids = _had_pro(on, "team:t-live", OWNER)
    monkeypatch.setattr(webhooks, "_address", str)  # no name to look up
    ids["webhook_id"] = webhooks.create(on["db"], "team:t-live", OWNER, f"https://tool.example/{MARK}", ["work_order.opened"],
                                        webhook_events.EVENT_TYPES, 0)[0]["_id"]
    hook = on["db"].webhook_endpoints.find_one({})
    before = on["store"].event_count("team:t-live")
    headers = on["as_"](uid, team)
    wrong = []
    for route in routes(on["app"]):
        path = filled(route.path, ids)
        query = {q.alias: str(ids[q.alias]) for q in route.dependant.query_params if q.alias in ids}
        for method in sorted(route.methods - {"HEAD"}):
            body = {} if method == "GET" else {"json": {k: v for k, v in ids.items() if k.endswith("_id")}}
            got = on["client"].request(method, path, params=query, headers=headers, **body)
            if MARK.encode() in got.content or got.status_code >= 500:
                wrong.append((method, route.path, got.status_code, got.text[:200]))
    assert not wrong, "\n".join(map(str, wrong))
    assert on["store"].event_count("team:t-live") == before
    assert on["db"].webhook_endpoints.find_one({"_id": hook["_id"]}) == hook
