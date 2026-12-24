"""The ways into Maintenance that aren't the app's own routes ask the same question
(backend/maintenance/access.py): every action of the maintenance tool (over MCP, the API and the
command line, which share one table), the core tools that read it, offline sync, field reports,
photos, ingest, upload links, Home, search and the change log.

These act on the caller's own workspace, so a team's member meets what their own plan gives them,
and never anything of the team's."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import ANY

import pytest
from fastapi.testclient import TestClient

from backend.maintenance.access import ENDED_MSG, PRO_MSG
from backend.maintenance.service import Maintenance
from backend.tests.maintenance_people import (
    ENDED, FREE, M, MARK, MEMBER_FREE, MEMBER_PRO, OPERATOR, PRO, deployment, seed, user_of,
)
from backend.tests.test_maintenance_mcp import _session

BACKEND = Path(__file__).resolve().parents[1]


def _deployed(monkeypatch, for_pro):
    from backend import auth
    from backend import config
    from backend.maintenance import mcp_tools
    from backend.services import api_rate, billing

    d = deployment(monkeypatch, for_pro)
    monkeypatch.setattr(config, "MCP_ENABLED", True)
    monkeypatch.setattr(auth, "_verified_claims", lambda token: user_of(token))  # a signed-in session: its uid
    monkeypatch.setattr(api_rate, "_RATE_LIMIT", 10_000)
    monkeypatch.setattr(billing, "mcp_quota", lambda plan: (None, None))
    api_rate._hits.clear()
    mcp_tools.register()
    return d | {"client": TestClient(d["app"], raise_server_exceptions=False)}


@pytest.fixture
def on(monkeypatch):
    from backend.maintenance import mcp_tools

    yield _deployed(monkeypatch, True)
    mcp_tools.unregister()


@pytest.fixture
def off(monkeypatch):
    from backend.maintenance import mcp_tools

    yield _deployed(monkeypatch, False)
    mcp_tools.unregister()


def _as(uid, team=None):
    return {"Authorization": f"Bearer {uid}", **({"X-Workspace-Id": team} if team else {})}


def _seeded(d, org, uid):
    return seed(Maintenance(d["store"], org, uid))


# ---- every action of the maintenance tool ----------------------------------------------------

#: Arguments the table names that the seeded records don't cover, with something each takes.
MORE = {"topic": "plan", "name": "New one", "title": "New one", "text": "Bearing worn", "label": "New one",
        "value": 4, "on": "2026-02-03", "status": "open", "time_zone": "UTC", "url": "https://example.org/a.pdf",
        "what": "New seal", "k": 1, "interval": 6, "every": 6, "unit": "months"}
REFUSED = (ENDED_MSG, PRO_MSG)
#: The two that fit a model.
FITS = {"get.support_fit", "reliability.fit_class_model"}


def _actions():
    from backend.maintenance.mcp_tools import registry

    [(_, table)] = [registry.TOOL_TABLES["maintenance"]]
    for action, (required, _, _) in table.items():
        area = "maintenance_" + action.split(".")[0]
        yield action, required.split(), registry.scope_of(f"maintenance_{action}" if "." in action else area)


def _walk_tool(d, uid, want):
    """Each action once, with its required arguments: ``want(action, scope)`` is the (status, detail)
    it must be refused with, or None where it must not be refused for the plan."""
    ids = {**MORE, **(_seeded(d, uid, uid) if uid in (PRO, ENDED, OPERATOR) else {})}
    wrong = []
    for action, required, scope in _actions():
        if action.split(".")[0] in ("graph_query", "graph_schema", "graph"):
            continue  # a narrower audience still (test_graph_query.py)
        before = d["store"].event_count(uid)
        got = d["client"].post(f"/api/v1/maintenance/{action}", headers=_as(uid),
                               json={name: ids.get(name, "nope") for name in required})
        detail = str(got.json().get("detail", "")) if got.headers["content-type"].startswith("application/json") else ""
        expected = want(action, scope)
        if expected is None:
            ok = got.status_code not in (401, 402, 403, 500) and not any(r in detail for r in REFUSED)
        else:
            ok = (got.status_code, detail) == expected
        if not ok:
            wrong.append((action, scope, got.status_code, detail[:200]))
        if (expected is not None or scope == "read") and d["store"].event_count(uid) != before:
            wrong.append((action, scope, "wrote"))
    assert not wrong, "\n".join(map(str, wrong))


def test_every_action_with_maintenance_in_pro(on):
    team = _seeded(on, "team:t-live", MEMBER_PRO)
    assert team
    _walk_tool(on, PRO, lambda action, scope: None)
    _walk_tool(on, OPERATOR, lambda action, scope: None)
    _walk_tool(on, FREE, lambda action, scope: (402, PRO_MSG))
    # A team's member without Pro has no more here than any Free account: these act on their own workspace.
    _walk_tool(on, MEMBER_FREE, lambda action, scope: (402, PRO_MSG))
    # Reading is all an ended plan does, except a fit: that's Pro's own, as every other fit, and says so.
    _walk_tool(on, ENDED, lambda action, scope: (402, ANY) if action in FITS
               else (402, ENDED_MSG) if scope == "write" else None)


def test_every_action_with_the_setting_off(off):
    _seeded(off, "team:t-live", MEMBER_PRO)
    missing = (404, "No tool 'maintenance'. GET /api/v1/tools lists them.")
    _walk_tool(off, OPERATOR, lambda action, scope: None)
    for uid in (FREE, PRO, MEMBER_PRO):
        _walk_tool(off, uid, lambda action, scope: missing)


def test_signed_out_no_action_answers(on):
    for action, _, _ in _actions():
        assert on["client"].post(f"/api/v1/maintenance/{action}", json={}).status_code == 401, action


def test_nothing_of_a_team_is_read_through_a_members_own_tools(on):
    ids = {**MORE, **_seeded(on, "team:t-live", MEMBER_PRO)}
    for action, required, scope in _actions():
        got = on["client"].post(f"/api/v1/maintenance/{action}", headers=_as(MEMBER_PRO),
                                json={name: ids.get(name, "nope") for name in required})
        assert MARK not in got.text, action
    assert on["store"].event_count(MEMBER_PRO) < 60  # what the writes above made is the member's own


def test_over_mcp_the_tool_is_listed_to_those_who_may_use_it(on):
    from backend.services import tokens

    _seeded(on, ENDED, ENDED)

    async def asked(client):
        listed = {t.name for t in (await client.list_tools()).tools}
        read = await client.call_tool("maintenance", {"action": "overview", "args": {}})
        write = await client.call_tool("maintenance", {"action": "positions.create", "args": {"name": "New"}})
        return "maintenance" in listed, read, write

    def said(result):
        return result.content[0].text if result.is_error else None

    def ask(uid):
        token = tokens.create_token(on["db"], uid, "mcp")["token"]
        return _session(token, asked)

    listed, read, write = ask(PRO)
    assert listed and said(read) is None and said(write) is None
    # An API token is Pro's own, so these sign in from their client instead.
    from backend import mcp_server

    mcp_server_resolvers = mcp_server.BEARER_RESOLVERS
    try:
        mcp_server.BEARER_RESOLVERS = [lambda db, raw: {**user_of(raw), "via_oauth": True, "token_scopes": ["read", "write"]}]
        listed, read, write = _session(FREE, asked)
        assert not listed and PRO_MSG in said(read) and PRO_MSG in said(write)
        listed, read, write = _session(ENDED, asked)
        assert listed and said(read) is None and ENDED_MSG in said(write)
    finally:
        mcp_server.BEARER_RESOLVERS = mcp_server_resolvers


# ---- the API's routes that aren't tools, and ingest -------------------------------------------

REPORT = "4f1c2b8e-2a34-4a57-9d3e-8b1b2c3d4e5f"
OP_ = {"op_id": "7a1c2b8e-2a34-4a57-9d3e-8b1b2c3d4e5f", "device_seq": 1, "command": "points.read",
       "args": {}, "device_time": "2026-02-03T08:00:00Z"}
API = [
    ("read", "post", "/api/v1/maintenance/sync/pack", {}),
    ("write", "post", "/api/v1/maintenance/sync/push", {"device_id": "d1", "ops": [OP_]}),
    ("write", "post", f"/api/v1/maintenance/sync/photo?op={json.dumps(OP_)}", {}),
    ("read", "get", "/api/v1/maintenance/captures", None),
    ("write", "post", f"/api/v1/maintenance/captures/{REPORT}", {"kind": "note", "text": "Pump leaks"}),
    ("read", "get", f"/api/v1/maintenance/captures/{REPORT}", None),
    ("write", "post", f"/api/v1/maintenance/captures/{REPORT}/status", {"status": "done"}),
    ("keep_reports", "post", f"/api/v1/maintenance/captures/{REPORT}/keep", {"keep": True}),
    ("keep_reports", "delete", f"/api/v1/maintenance/captures/{REPORT}", None),
    ("write", "post", "/api/v1/maintenance/photos?target_id=nope", {}),
]


def _api(d, uid):
    out = []
    for scope, method, path, body in API:
        got = d["client"].request(method, path, headers=_as(uid) if uid else {}, json=body)
        out.append((scope, got.status_code, got.json().get("detail")))
    return out


def _is(answers, read, write, keep_reports=...):
    """``keep_reports``: for keeping or deleting a field report, where it isn't as any other change."""
    wants = {"read": read, "write": write, "keep_reports": write if keep_reports is ... else keep_reports}
    for scope, status, detail in answers:
        want = wants[scope]
        if want is None:
            assert status not in (401, 402, 403, 500) and detail not in REFUSED
        else:
            assert (status, detail) == want


def test_the_api_routes_ask_the_same(on):
    _seeded(on, ENDED, ENDED)
    _is(_api(on, PRO), None, None)
    _is(_api(on, FREE), (402, PRO_MSG), (402, PRO_MSG))
    _is(_api(on, MEMBER_FREE), (402, PRO_MSG), (402, PRO_MSG))
    before = on["store"].event_count(ENDED)
    _is(_api(on, ENDED), None, (402, ENDED_MSG), keep_reports=None)
    assert on["store"].event_count(ENDED) == before
    assert {status for _, status, _ in _api(on, None)} == {401}


def test_the_api_routes_with_the_setting_off(off):
    _is(_api(off, OPERATOR), None, None)
    for uid in (PRO, FREE):
        _is(_api(off, uid), (404, "Not found."), (404, "Not found."))


def test_ingest_asks_the_same(on):
    from backend.services import tokens

    _seeded(on, ENDED, ENDED)
    _seeded(on, PRO, PRO)
    for path, body in (("readings", {"readings": [{"tag": "x", "value": 1}]}),
                       ("history", {"rows": [{"position": "Plant > Pump", "external_id": "E-1", "item": "Pump"}]}),
                       ("snapshots", {"tag": "x", "time": "2026-02-03T00:00:00Z", "values": {"rms": 1}})):
        for uid, refused in ((PRO, False), (FREE, True), (ENDED, True)):
            token = tokens.create_token(on["db"], uid, "ingest", ["ingest"])["token"]
            got = on["client"].post(f"/api/ingest/maintenance/{path}", json=body,
                                    headers={"Authorization": f"Bearer {token}"})
            detail = got.json().get("detail")
            if not refused:
                assert got.status_code not in (401, 402, 403, 404, 500) and detail not in REFUSED, (path, uid)
            else:
                assert got.status_code == 402 and "Pro" in str(detail), (path, uid, detail)


# ---- links made earlier, Home, search, the change log ---------------------------------------------

def test_an_upload_link_stops_when_its_makers_plan_does(on):
    ids = _seeded(on, ENDED, ENDED)
    on["db"].users.update_one({"_id": ENDED}, {"$set": {"plan": "pro"}})
    client = on["client"]
    made = client.post(f"{M}/photo-links", json={"target_id": ids["position_id"]}, headers=_as(ENDED))
    assert made.status_code == 200
    path = made.json()["url"].split("//", 1)[1].split("/", 1)[1]
    post = f"/{path}"
    refused = "This link can no longer add photos. Ask for a new one."
    assert client.post(post, content=b"nothing").json()["detail"] != refused
    on["db"].users.update_one({"_id": ENDED}, {"$set": {"plan": "free"}})
    got = client.post(post, content=b"nothing")
    assert (got.status_code, got.json()["detail"]) == (410, refused)


def test_home_search_and_the_change_log_show_it_to_those_who_may_read_it(on):
    client = on["client"]
    _seeded(on, "team:t-live", MEMBER_PRO)
    _seeded(on, "team:t-frozen", MEMBER_PRO)
    _seeded(on, ENDED, ENDED)

    def found(uid, team=None):
        got = client.get(f"/api/search?q={MARK}", headers=_as(uid, team))
        assert got.status_code == 200, got.text
        return {g["kind"] for g in got.json()["groups"]}

    for uid, team in ((MEMBER_PRO, "t-live"), (MEMBER_FREE, "t-live"), (MEMBER_FREE, "t-frozen"), (ENDED, None)):
        assert {"position", "work_order", "part"} <= found(uid, team), (uid, team)
        home = client.get("/api/home/summary", headers=_as(uid, team))
        assert home.status_code == 200
    # Their own workspaces hold nothing of the team's.
    for uid in (MEMBER_PRO, MEMBER_FREE, FREE, PRO):
        assert not found(uid)
        for path in ("/api/home/summary", "/api/changes", f"{M}/tree"):
            assert MARK not in client.get(path, headers=_as(uid)).text, (uid, path)
    # Nor may anyone outside a team ask about it.
    assert client.get(f"/api/search?q={MARK}", headers=_as(PRO, "t-live")).status_code in (403, 404)


# ---- the code asks about the workspace, not the person ----------------------------------------------

def test_a_request_is_asked_about_with_its_workspace():
    """``allowed(ctx.user)`` is about that person's own workspace: in a team's, it lets the wrong
    people in and keeps the right ones out."""
    wrong = []
    for path in BACKEND.rglob("*.py"):
        if "tests" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, (ast.Name, ast.Attribute))
                    and getattr(node.func, "id", getattr(node.func, "attr", "")) in (
                        "allowed", "access_of", "access_payload", "graph_query_allowed")
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Attribute)
                    and node.args[0].attr == "user"):
                wrong.append(f"{path.relative_to(BACKEND)}:{node.lineno}")
    assert not wrong, wrong
