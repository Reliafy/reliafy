"""Reliafy Maintenance over MCP: the tools are only there when it's switched
on, and they drive the same workspace as the app.

A few tools, each with actions (maintenance_<area>(action, ...)) or kinds
(maintenance get.… / maintenance list.…): every call is held to its action's
arguments, and plan gating, the heavy slots and the usage log go by
tool.action."""

from backend.maintenance import runtime as maintenance_runtime
from datetime import datetime, timezone

import json
import re

import anyio
import httpx2
import mongomock
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

UID = "user-m"
EXPECTED_TOOLS = {"maintenance"}


@pytest.fixture()
def env(monkeypatch):
    from backend import config, db
    from backend.maintenance import mcp_tools
    from backend.maintenance.service import PROJECTORS
    from backend.maintenance.store import GraphStore
    from backend.routers import ingest as ingest_router
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"m@example.org"})
    test_db = mongomock.MongoClient()["reliafy_maint_mcp"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    ingest_router._hits.clear()
    test_db.users.insert_one({"_id": UID, "email": "m@example.org", "name": "M", "email_verified": True})
    mcp_tools.register()
    yield {"db": test_db, "token": tokens.create_token(test_db, UID, "mcp")["token"]}
    mcp_tools.unregister()


def _session(token, fn, mode="legacy"):
    from backend.main import app
    from backend.mcp_server import mcp_http_app

    out = {}

    async def main():
        async with mcp_http_app.lifespan():
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url="http://testserver",
                headers={"Authorization": f"Bearer {token}"} if token else {},
            ) as hc:
                async with Client(streamable_http_client("http://testserver/mcp", http_client=hc),
                                  mode=mode) as client:
                    out["value"] = await fn(client)

    anyio.run(main)
    return out["value"]


def _ok(result) -> dict:
    assert not result.is_error, result.content[0].text
    return result.structured_content


async def _do(client, tool, action, **args):
    """A write: maintenance_<area>(action, ...)."""
    return await client.call_tool(tool, {"action": action, **args})


async def _get(client, kind, id=None, **args):
    return await client.call_tool("maintenance", {"action": f"get.{kind}", **({"id": id} if id else {}), **args})


async def _list(client, kind, **args):
    return await client.call_tool("maintenance", {"action": f"list.{kind}", **args})


def test_tools_absent_unless_enabled():
    from backend.maintenance import mcp_tools
    from backend.mcp_server import mcp

    names = {t.name for t in anyio.run(mcp.list_tools)}
    assert "maintenance" not in names
    assert mcp_tools.TOOL_NAMES == []


def test_one_tool_with_every_areas_actions(env):
    """One tool in place of 22 (and 105 before those): its actions are every
    area's ('<area>.<action>') plus overview, guide, view_photo, apply; reads
    keep the read scope and keys of the earlier tools (gating, usage log)."""
    from backend.maintenance import mcp_tools
    from backend import mcp_server

    async def listed(client):
        return {t.name: t for t in (await client.list_tools()).tools if t.name.startswith("maintenance")}

    tools = _session(env["token"], listed)
    assert set(tools) == EXPECTED_TOOLS == set(mcp_tools.TOOL_NAMES)
    t = tools["maintenance"]
    _, table = mcp_tools.TOOL_TABLES["maintenance"]
    assert t.input_schema["properties"]["action"]["enum"] == [a for a in table if not a.startswith("graph_")
                                                               and a not in mcp_tools.GUIDE_ONLY]
    assert set(t.input_schema["properties"]) == {"action", "args"}
    assert t.input_schema["properties"]["args"] == {"type": "object"}
    assert "Arguments go in args: guide(action='maintenance.<action>') lists them." in t.description
    # Actions needing the same arguments share one entry, "a/b(need)": close is listed with its id.
    close = re.search(r"(?:^|[ /])work_orders\.close(?:/[\w.]+)*\(([^)]*)\)", t.description)
    assert close and close.group(1) == "work_order_id"
    # What every agent loads on connecting: the one-line intro plus each action's required
    # arguments, and the action enum. Each action adds about 40 characters to both; the
    # failure_reports area (Nov 2026) took them to about 7,000 and 5,200; with signals too, 7,400 and 5,500;
    # get.forecast (Nov 2026) took the enum to 5,812 (the maintenance tool is operators' only; the core
    # tools' 8,000 stays as it is); get.spares_year, get.package_parts and parts.count to 6,480 and 5,867.
    # rcm.optimise (Nov 2026) took the enum to 5,909: trimmed (the args help, the action's name), never raised.
    # get.operations (Nov 2026) took it to 5,916: the args object's description left out of this one
    # tool's schema (its intro says where arguments are), 5,861.
    # products.changes / apply / undo / revise / follow_design (Dec 2026) would take it to 5,989: they answer
    # but aren't listed (GUIDE_ONLY; guide topic products names them).
    assert len(t.description) < 7_800 and len(json.dumps(t.input_schema)) < 5_900
    for action, (required, optional, _) in table.items():
        own = mcp_server.ACTION_SCHEMAS[("maintenance", action)]
        assert set((required + " " + optional).split()) == set(own["properties"]), action
    assert mcp_tools.scope_of("maintenance_get.position") == "read" == mcp_tools.scope_of("maintenance_overview")
    assert mcp_tools.scope_of("maintenance_positions.create") == "write" == mcp_tools.scope_of("maintenance_apply")


def test_the_action_validator():
    from backend.maintenance.mcp_tools import WORK_ORDERS, check

    with pytest.raises(ValueError, match=r"action 'close' needs work_order_id \(it takes work_order_id, "):
        check("action", "close", WORK_ORDERS, {"work_order_id": None, "notes": "done"})
    with pytest.raises(ValueError, match="action 'close' doesn't take hours, who"):
        check("action", "close", WORK_ORDERS, {"work_order_id": "w", "hours": 2, "who": "Sam"})
    assert check("action", "close", WORK_ORDERS, {"work_order_id": "w", "notes": "", "hours": None}) == {
        "work_order_id": "w", "notes": ""}
    assert check("action", "generate", WORK_ORDERS, {}) == {}


def test_the_validator_answers_over_mcp(env):
    async def flow(client):
        missing = await _do(client, "maintenance", "work_orders.close", notes="done")
        extra = await _do(client, "maintenance", "positions.create", name="Pump", reason="x")
        no_id = await _get(client, "position")
        bad_kind = await client.call_tool("maintenance", {"action": "get.nope", "id": "x"})
        bad_status = await _list(client, "proposals", status="open")
        return missing, extra, no_id, bad_kind, bad_status

    missing, extra, no_id, bad_kind, bad_status = _session(env["token"], flow)
    assert missing.is_error and "action 'work_orders.close' needs work_order_id" in missing.content[0].text
    assert "guide(action='maintenance.work_orders.close')" in missing.content[0].text
    assert extra.is_error and "action 'positions.create' doesn't take reason" in extra.content[0].text
    assert no_id.is_error and "action 'get.position' needs id" in no_id.content[0].text
    assert bad_kind.is_error
    assert bad_status.is_error and "kind 'proposals' takes status pending" in bad_status.content[0].text


def test_a_house_through_mcp(env):
    async def flow(client):
        names = {t.name for t in (await client.list_tools()).tools}
        assert EXPECTED_TOOLS <= names

        house = _ok(await _do(client, "maintenance", "positions.create", name="House"))
        pool = _ok(await _do(client, "maintenance", "positions.create", name="Pool pump", parent_id=house["id"]))
        pid = pool["id"]
        fn = _ok(await _do(client, "maintenance", "failure_modes.add_function", position_id=pid,
                           text="Circulate water"))
        ff = _ok(await _do(client, "maintenance", "failure_modes.add_functional_failure", function_id=fn["id"],
                           text="No flow"))
        basket = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pid, text="Basket blocked",
                               functional_failure_id=ff["id"]))
        worn = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pid, text="Bearing worn",
                             functional_failure_id=ff["id"]))
        _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=basket["id"],
                      consequence="operational",
                      decision={"outcome": "on_condition", "interval": 1, "interval_unit": "weeks",
                                "task": "Empty the pump basket"}))
        _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=worn["id"],
                      consequence="operational", decision={"outcome": "rtf", "rtf_basis": "random"}))
        assert [t["name"] for t in _ok(await _get(client, "position", pid))["tasks"]] == ["Empty the pump basket"]
        _ok(await _do(client, "maintenance", "fitments.fit", position_id=pid, item_name="Astral CTX 280",
                      on="2024-11-01"))
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pid, title="Pump screaming"))
        detail = _ok(await _get(client, "work_order", wo["id"]))
        bearing = next(f for f in detail["failure_modes"] if f["text"] == "Bearing worn")
        bad = await _do(client, "maintenance", "work_orders.close", work_order_id=wo["id"], actions=[{"kind": "nope"}])
        assert bad.is_error
        closed = _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=wo["id"], on="2026-10-01",
                               actions=[{"kind": "replace", "failure_mode_id": bearing["id"],
                                         "new_item": {"name": "Astral CTX 280", "serial": "N2"}}]))
        assert closed["actions"][0]["fitted"]["serial"] == "N2"

        copy = _ok(await _do(client, "maintenance", "positions.copy", position_id=pid, name="Spa pump",
                             parent_id=house["id"]))
        assert copy["fitted"] is None and [t["name"] for t in copy["tasks"]] == ["Empty the pump basket"]

        position = _ok(await _get(client, "position", pid))
        overview = _ok(await client.call_tool("maintenance", {"action": "overview"}))
        missing = await _get(client, "position", "nope")
        return position, overview, missing

    position, overview, missing = _session(env["token"], flow)
    assert [(r["c"], r["status"]) for r in position["life_data"]] == [(0, "failed"), (1, "still fitted")]
    assert overview["summary"]["positions"] == 3
    assert missing.is_error and "Not found" in missing.content[0].text


def test_a_changed_decision_reaches_the_task_over_mcp(env):
    decision = {"outcome": "on_condition", "interval": 1, "interval_unit": "weeks", "task": "Empty the pump basket"}

    async def flow(client):
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Pool pump"))["id"]
        mode = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pid, text="Basket blocked"))
        first = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=mode["id"],
                              consequence="operational", decision=decision))
        again = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=mode["id"],
                              decision={**decision, "interval": 2}))
        return first, again, _ok(await _get(client, "position", pid))

    first, again, position = _session(env["token"], flow)
    assert first["decision"]["interval"] == 1 and again["decision"]["interval"] == 2
    assert [(t["name"], t["interval"], t["source"]) for t in position["tasks"]] == [("Empty the pump basket", 2, "rcm")]


def test_no_token_needed_when_sign_in_is_off(env, monkeypatch):
    from backend import config

    async def overview(client):
        return await client.call_tool("maintenance", {"action": "overview"})

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    with pytest.raises(Exception):
        _session("", overview)  # 401: a token (or OAuth) is needed
    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    result = _session("", overview)
    assert not result.is_error and result.structured_content["summary"]["positions"] == 0


def test_tools_hidden_from_people_without_access(env, monkeypatch):
    from backend import config

    async def names(client):
        return ({t.name for t in (await client.list_tools()).tools},
                await client.call_tool("maintenance", {"action": "overview"}),
                await _do(client, "maintenance", "positions.create", name="Pump"),
                await client.call_tool("maintenance", {"action": "guide", "topic": "model"}))

    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    listed, result, write, guide = _session(env["token"], names)
    assert not EXPECTED_TOOLS & listed and {"list", "get"} <= listed
    for r in (result, write, guide):
        assert r.is_error and "isn't available" in r.content[0].text


def test_instructions_gain_the_maintenance_section_only_for_people_with_access(env, monkeypatch):
    """The server's instructions go to everyone; the maintenance section (the four structures,
    where to start, the guide, the data rules) only to people who see the maintenance tools,
    at initialize and at the newer protocol's server/discover alike."""
    from backend import config
    from backend.maintenance import mcp_guide
    from backend.mcp_server import INSTRUCTIONS

    async def instructions(client):
        return client.instructions

    section = mcp_guide.INSTRUCTIONS
    assert len(section) < 200 and "maintenance overview" in section and "topic start" in section
    start = mcp_guide.TOPICS["start"][1]
    for words in ("maintenance overview", "maintenance guide", "Positions", "Locations", "Classes", "Connections",
                  "never an invented day", "never place a fitted item"):
        assert words in start
    with_access = _session(env["token"], instructions)
    assert with_access.startswith(INSTRUCTIONS.strip()[:200]) and section.strip() in with_access
    modern = _session(env["token"], instructions, mode="auto")
    assert section.strip() in modern

    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", set())
    without = _session(env["token"], instructions)
    assert without.strip() == INSTRUCTIONS.strip() and "maintenance overview" not in without
    assert "maintenance overview" not in _session(env["token"], instructions, mode="auto")


def test_the_guide_by_topic(env):
    from backend.maintenance import mcp_guide

    async def flow(client):
        index = _ok(await client.call_tool("maintenance", {"action": "guide"}))
        pages = {t: _ok(await client.call_tool("maintenance", {"action": "guide", "topic": t})) for t in index["topics"]}
        bad = await client.call_tool("maintenance", {"action": "guide", "topic": "nope"})
        return index, pages, bad

    index, pages, bad = _session(env["token"], flow)
    assert set(index["topics"]) == {"start", "model", "register", "plan", "run", "learn", "modelling", "decide", "data",
                                    "classes", "conditions", "structure", "signals", "failures", "products", "apply",
                                    "operating_plan", "forecast", "import", "approvals", "stores"}
    apply = pages["apply"]["guide"]
    assert "maintenance apply" in apply and "@p" in apply and "confirm" in apply and "dry_run" in apply
    structure = pages["structure"]["guide"]
    assert "add_component" in structure and "build_positions" in structure and "loop" in structure
    conditions = pages["conditions"]["guide"]
    assert "exclude_condition" in conditions and "connection holds only its own conditions" in conditions
    assert "guide" not in index and bad.is_error
    model = pages["model"]["guide"]
    assert "FLOC" in model and "needs no placement" in model and "build each once" in model
    assert "meronomy" in model and "mereotopology" in model and "taxonomy" in model and "topology" in model
    assert "Never record a failure as planned" in pages["run"]["guide"]
    assert "accept" in pages["learn"]["guide"] and "user" in pages["learn"]["guide"]
    # Every action the guide names exists, and no earlier tool name is left.
    import re

    from backend.maintenance import mcp_tools

    _, table = mcp_tools.TOOL_TABLES["maintenance"]
    for name, (_, text) in mcp_guide.TOPICS.items():
        assert not re.search(r"maintenance_(get|list|positions|tasks|items|apply|overview|guide)\b", text), name
        for action in re.findall(r"maintenance ([a-z_]+\.[a-z_]+)", text):
            assert action in table, (name, action)


def test_read_only_token_reads_but_cant_write(env):
    from backend.services import tokens

    read = tokens.create_token(env["db"], UID, "r", ["read"])["token"]

    async def flow(client):
        return (await client.call_tool("maintenance", {"action": "overview"}),
                await _list(client, "locations"),
                await client.call_tool("maintenance", {"action": "guide", "topic": "data"}),
                await _get(client, "position", "nope"),
                await _do(client, "maintenance", "positions.create", name="Pump"),
                await _do(client, "maintenance", "workspace.time_zone", time_zone="Australia/Brisbane"))

    overview, locations, guide, missing, create, tz = _session(read, flow)
    assert not overview.is_error and not locations.is_error and not guide.is_error
    assert missing.is_error and "Not found" in missing.content[0].text  # reached the tool
    for r in (create, tz):
        assert r.is_error and "write" in r.content[0].text


def test_calls_are_keyed_by_action_for_gating_heavy_slots_and_usage(env, monkeypatch):
    from backend import config, mcp_server
    from backend.maintenance import mcp_tools

    assert "maintenance_reliability.fit_class_model" in mcp_server.PRO_ONLY_TOOLS
    assert "maintenance_reliability" not in mcp_server.PRO_ONLY_TOOLS
    assert {"maintenance_reliability.fit_class_model", "maintenance_workspace.import_history",
            "maintenance_get.plan_economics", "maintenance_topology.generate_rbd"} <= mcp_server.HEAVY_TOOLS
    assert set(mcp_tools.HEAVY_CALLS) <= mcp_server.HEAVY_TOOLS

    monkeypatch.setattr(config, "USAGE_LOGGING", True)
    heavy_calls = []
    real = mcp_server._run_in_slot

    async def spy(uid, body, heavy=False):
        heavy_calls.append(heavy)
        return await real(uid, body, heavy=heavy)

    monkeypatch.setattr(mcp_server, "_run_in_slot", spy)

    async def flow(client):
        pos = _ok(await _do(client, "maintenance", "positions.create", name="Pump", position_class="Pool pump"))
        _ok(await _do(client, "maintenance", "workspace.import_history",
                      rows=[{"position": "House > Pool > Pump", "item": "Astral", "fitted": "2024-01-01"}]))
        await _do(client, "maintenance", "work_orders.close", notes="no id")
        _ok(await _get(client, "position", pos["id"]))
        return pos

    _session(env["token"], flow)
    assert heavy_calls == [False, True, False, False]
    events = list(env["db"].usage_events.find({"channel": "mcp", "uid": UID}))
    features = [(e["feature"], e["outcome"]) for e in events if e["feature"] not in ("initialize", "tools/list")]
    assert ("maintenance_positions.create", "ok") in features
    assert ("maintenance_workspace.import_history", "ok") in features
    assert ("maintenance_work_orders.close", "error") in features
    assert ("maintenance_get.position", "ok") in features


def test_the_asset_tree_sheet_over_mcp(env):
    """list.tree reads the tree as the Explorer's export; import_history with sheet 'tree'
    previews, writes, and a second run changes nothing."""
    rows = [{"Path": "Plant"}, {"Path": "Plant > Pump A", "Tag": "P-1", "Fitted item": "Pump", "Installed on": "2024"}]

    async def flow(client):
        dry = _ok(await _do(client, "maintenance", "workspace.import_history", rows=rows, sheet="tree"))
        done = _ok(await _do(client, "maintenance", "workspace.import_history", rows=rows, sheet="tree",
                             dry_run=False))
        sheet = _ok(await _list(client, "tree"))
        flat = _ok(await _list(client, "tree", format="csv"))
        again = _ok(await _do(client, "maintenance", "workspace.import_history", rows=sheet["hierarchy"],
                              sheet="tree", dry_run=False))
        bad = await _do(client, "maintenance", "workspace.import_history", rows=[{"Path": "Nowhere > X"}],
                        sheet="tree", dry_run=False)
        return dry, done, sheet, flat, again, bad

    dry, done, sheet, flat, again, bad = _session(env["token"], flow)
    assert dry["dry_run"] and dry["positions_created"] == 2 and dry["items_created"] == 1
    assert done["positions_created"] == 2
    assert [r["path"] for r in sheet["hierarchy"]] == ["Plant", "Plant > Pump A"] and "data_notice" in sheet
    assert "Plant > Pump A" in flat["csv"]
    assert again["positions_unchanged"] == 2 and again["positions_created"] == 0
    assert bad.is_error and "Nothing imported" in bad.content[0].text


@pytest.fixture()
def free_env(env, monkeypatch, mcp_on):
    """The maintenance user on the Free plan, signed in through OAuth as Claude's connector."""
    from backend import config
    from backend.services import oauth as oauth_service

    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    token = oauth_service._issue(
        env["db"], family_id="fam-m", uid=UID, client_id="https://claude.ai/test", client_name="Claude",
        scopes=["mcp"], res=oauth_service.resource(), grant_created_at=datetime.now(timezone.utc))["access_token"]
    return {**env, "oauth": token}


def test_fitting_a_class_model_is_pro_only_but_the_tools_other_actions_are_not(free_env):
    from backend.services import billing

    async def flow(client):
        names = {t.name for t in (await client.list_tools()).tools}
        assert "maintenance" in names
        _ok(await _do(client, "maintenance", "positions.create", name="Pump", position_class="Pool pump"))
        costs = await _do(client, "maintenance", "reliability.class_costs", position_class="Pool pump",
                          planned_cost=100, failure_cost=1000)
        fit = await _do(client, "maintenance", "reliability.fit_class_model", position_class="Pool pump")
        return costs, fit

    costs, fit = _session(free_env["oauth"], flow)
    assert not costs.is_error and costs.structured_content["costs"]["planned_cost"] == 100
    assert fit.is_error and "part of Reliafy Pro" in fit.content[0].text
    assert billing.mcp_calls_used(free_env["db"], UID, "free") == 2  # the refused fit isn't counted


def test_class_model_fitting_is_pro_only_over_mcp():
    from backend import mcp_server
    from backend.maintenance import mcp_tools

    mcp_tools.register()
    try:
        assert "maintenance_reliability.fit_class_model" in mcp_server.PRO_ONLY_TOOLS
        assert "Pro" in mcp_server._pro_only_message("maintenance_reliability.fit_class_model")
    finally:
        mcp_tools.unregister()
    assert "maintenance_reliability.fit_class_model" not in mcp_server.PRO_ONLY_TOOLS
    assert "maintenance_get.plan_economics" not in mcp_server.HEAVY_TOOLS


def _fitted_class(name="Pool pump"):
    """Two pumps of a class with items in and the class's model, as fit_class_model
    records it (straight into the store the MCP tools read)."""
    from backend.maintenance.service import Maintenance, class_id

    m = Maintenance(maintenance_runtime._store, UID, UID)
    for i in (1, 2):
        pid = m.create_position(f"Pump {i}", position_class=name)["id"]
        m.fit(pid, new_item={"name": f"Pump {i}"}, on="2025-01-01")
    m._emit("class.model_fitted", {
        "id": class_id(UID, name), "name": name, "model_id": "m1", "distribution": "weibull",
        "params": [{"name": "alpha", "value": 600.0}, {"name": "beta", "value": 2.5}], "extras": None,
        "unit": "days", "fitted_on": m.today(), "failures": 6, "suspensions": 2})


def test_a_class_forecast_over_mcp(env):
    from backend import mcp_server

    assert "maintenance_get.class_forecast" in mcp_server.HEAVY_TOOLS
    _fitted_class()

    async def flow(client):
        out = _ok(await _get(client, "class_forecast", "Pool pump", period="quarter", periods=4))
        wrong = await _get(client, "class_forecast", "Pool pump", interval=3)
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "decide"}))
        return out, wrong, guide

    out, wrong, guide = _session(env["token"], flow)
    assert out["position_class"] == "Pool pump" and out["period"] == "quarter" and len(out["per_period"]) == 4
    assert out["n_forecast"] == 2 and out["headline"].startswith("≈ ")
    assert wrong.is_error and "doesn't take interval" in wrong.content[0].text
    assert "class_forecast" in guide["guide"]


def test_a_class_with_no_model_says_so_in_words_and_names_the_tool_over_mcp(env):
    from backend.maintenance.service import Maintenance

    m = Maintenance(maintenance_runtime._store, UID, UID)
    m.create_position("Feed pump", position_class="Feed pump")

    async def flow(client):
        return await _get(client, "class_forecast", "Feed pump")

    refused = _session(env["token"], flow)
    # The people's words (what the app shows), then the tool call for an agent.
    assert refused.is_error
    text = refused.content[0].text
    assert "has no fitted life model yet" in text and text.endswith("Fit it with maintenance reliability.fit_class_model.")


def test_spares_stock_levels_over_mcp(env):
    # #31: set a part's lead time with maintenance parts.update, read hold N and the
    # plan with maintenance get.class_forecast / spares_plan.
    from backend import mcp_server
    from backend.maintenance.service import Maintenance

    assert "maintenance_get.spares_plan" in mcp_server.HEAVY_TOOLS
    _fitted_class()
    m = Maintenance(maintenance_runtime._store, UID, UID)
    positions = [p["id"] for p in m.s.nodes(UID, "Position")]

    async def flow(client):
        part = _ok(await _do(client, "maintenance", "parts.create", part_number="PP-1", name="Pool pump",
                             unit_cost=500))
        for pid in positions:
            _ok(await _do(client, "maintenance", "parts.add_to_position", position_id=pid, part_id=part["id"],
                          role="replacement"))
        updated = _ok(await _do(client, "maintenance", "parts.update", part_id=part["id"], lead_time_days=90,
                                service_level=0.9))
        brief = _ok(await _get(client, "class_forecast", "Pool pump"))
        plan = _ok(await _get(client, "spares_plan", "Pool pump", period="quarter", periods=4, service_level=0.99,
                              review_days=30))
        bad = await _get(client, "spares_plan", "Pool pump", service_level=5)
        wrong = await _do(client, "maintenance", "parts.update", part_id=part["id"], position_id=positions[0])
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "decide"}))
        return updated, brief, plan, bad, wrong, guide

    updated, brief, plan, bad, wrong, guide = _session(env["token"], flow)
    assert updated["lead_time_days"] == 90 and updated["service_level"] == 0.9
    st = brief["spares"][0]["stocking"]
    assert st["lead_time_basis"] == "part" and st["service_level"] == 0.9 and st["hold"] >= 0
    assert "per_period" not in st and "risk_curve" not in st and st["summary"].startswith("Hold ")
    part = plan["parts"][0]
    assert plan["period"] == "quarter" and part["service_level"] == 0.99 and part["window_days"] == 120
    assert len(part["per_period"]) == 4 and part["risk_curve"] and part["hold_cost"] == 500 * part["hold"]
    assert bad.is_error and "service level" in bad.content[0].text
    assert wrong.is_error and "doesn't take position_id" in wrong.content[0].text
    assert "spares_plan" in guide["guide"] and "lead_time_days" in guide["guide"]


def test_reading_a_class_forecast_isnt_pro_only(free_env):
    # Like plan_economics: only fitting the class's model is Pro.
    _fitted_class()

    async def flow(client):
        return await _get(client, "class_forecast", "Pool pump")

    assert not _session(free_env["oauth"], flow).is_error


def test_nameplate_and_moves_over_mcp(env):
    async def flow(client):
        a = _ok(await _do(client, "maintenance", "positions.create", name="Pump A", position_class="Pool pump"))
        b = _ok(await _do(client, "maintenance", "positions.create", name="Pump B", position_class="Pool pump"))
        fitted = _ok(await _do(client, "maintenance", "fitments.fit", position_id=a["id"], item_name="Pump",
                               on="2025-01-01"))
        item_id = fitted["fitted"]["item"]["id"]
        item = _ok(await _do(client, "maintenance", "items.update", item_id=item_id, manufacturer="Astral",
                             model="CTX 280", serial="AX-1", nameplate={"Power": "1.1 kW", "Voltage": "240 V"}))
        assert item["nameplate"] == {"Power": "1.1 kW", "Voltage": "240 V"}
        moved = _ok(await _do(client, "maintenance", "fitments.move", item_id=item_id, position_id=b["id"],
                              on="2026-01-01"))
        classes = _ok(await _list(client, "position_classes"))
        pooled = _ok(await _get(client, "class_life_data", "Pool pump"))
        return moved, classes, pooled

    moved, classes, pooled = _session(env["token"], flow)
    assert moved["fitted_to"]["name"] == "Pump B" and len(moved["history"]) == 2
    assert classes["classes"][0]["fitments"] == 2 and len(pooled["rows"]) == 2


def test_notes_and_reading_corrections_over_mcp(env):
    from datetime import date, timedelta

    today = date.today().isoformat()
    ago = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731

    async def flow(client):
        _, table = __import__("backend.maintenance.mcp_tools", fromlist=["x"]).TOOL_TABLES["maintenance"]
        assert {"measurements.void", "measurements.correct"} <= set(table)
        pos = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))
        point = _ok(await _do(client, "maintenance", "measurements.add_point", position_id=pos["id"], name="Hours",
                              kind="counter", unit="hours"))
        _ok(await _do(client, "maintenance", "measurements.record", point_id=point["id"], value=3000, on=ago(400)))
        stale = _ok(await _do(client, "maintenance", "measurements.record", point_id=point["id"], value=3774))
        moved = _ok(await _do(client, "maintenance", "measurements.correct", reading_id=stale["readings"][0]["id"],
                              on=ago(200), reason="old reading entered as today"))
        correction = next(r for r in moved["readings"] if r["status"] == "correction")
        no_reason = await _do(client, "maintenance", "measurements.void", reading_id=correction["id"], reason="")
        voided = _ok(await _do(client, "maintenance", "measurements.void", reading_id=correction["id"],
                               reason="duplicate"))
        read = _ok(await _get(client, "measurement_point", point["id"]))

        fitted = _ok(await _do(client, "maintenance", "fitments.fit", position_id=pos["id"], item_name="Pump", date_unknown=True))
        item_id = fitted["fitted"]["item"]["id"]
        _ok(await _do(client, "maintenance", "items.update", item_id=item_id, notes="Diagnosis: worn bearing"))
        item = _ok(await _do(client, "maintenance", "items.update", item_id=item_id, append_note="Bearing ordered"))
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pos["id"], title="Noisy",
                           notes="Grinding at start"))
        cancelled = _ok(await _do(client, "maintenance", "work_orders.cancel", work_order_id=wo["id"],
                                  reason="duplicate"))
        noted = _ok(await _do(client, "maintenance", "work_orders.update", work_order_id=wo["id"],
                              append_note="see #1"))
        return moved, no_reason, voided, read, item, cancelled, noted

    moved, no_reason, voided, read, item, cancelled, noted = _session(env["token"], flow)
    assert moved["read_at"] == ago(200)
    assert no_reason.is_error and "reason" in no_reason.content[0].text
    assert voided["reading"] == 3000
    assert [r["status"] for r in read["readings"]] == ["replaced", "voided", "ok"]
    assert item["notes"] == f"Diagnosis: worn bearing\n{today}: Bearing ordered"
    assert len(item["note_history"]) == 2
    assert cancelled["notes"] == "Grinding at start" and cancelled["cancel_reason"] == "duplicate"
    assert noted["notes"] == f"Grinding at start\n{today}: see #1"


def test_tasks_failure_modes_and_past_fitments_through_mcp(env):
    async def flow(client):
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Pump", position_class="Pool pump"))["id"]
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pid, name="Clean basket", interval=1,
                             unit="weeks", source="oem", reference="Manual p. 12",
                             checklist=["Isolate", "Empty basket"]))
        assert (task["source"], task["unit"], task["outcome"]) == ("oem", "weeks", None)
        bad = await _do(client, "maintenance", "tasks.create", position_id=pid, name="X", interval=1, outcome="rtf")
        assert bad.is_error
        mode = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pid, text="Basket blocked"))
        linked = _ok(await _do(client, "maintenance", "tasks.update", task_id=task["id"], failure_mode_id=mode["id"]))
        assert linked["failure_mode"]["text"] == "Basket blocked"
        unlinked = _ok(await _do(client, "maintenance", "tasks.update", task_id=task["id"], unlink_failure_mode=True))
        assert unlinked["failure_mode"] is None

        _ok(await _do(client, "maintenance", "fitments.fit", position_id=pid, item_name="Astral", on="2024-01-01"))
        removed = _ok(await _do(client, "maintenance", "fitments.remove", position_id=pid, on="2025-01-01",
                                failure_mode_text="Seal leaking"))
        assert removed["life_data"][0]["c"] == 0
        ad_hoc = next(f for f in removed["failure_modes"] if f["ad_hoc"])
        merged = _ok(await _do(client, "maintenance", "failure_modes.merge", failure_mode_id=ad_hoc["id"],
                               into_failure_mode_id=mode["id"]))
        assert [f["text"] for f in merged["failure_modes"]] == ["Basket blocked"]
        edited = _ok(await _do(client, "maintenance", "failure_modes.update", failure_mode_id=mode["id"],
                               failure="No flow"))
        assert edited["failure"] == "No flow"

        past = _ok(await _do(client, "maintenance", "fitments.add_past", position_id=pid, start="2020-01-01",
                             end="2023-12-31", item_name="Old pump", failure_mode_text="Motor burnt out",
                             from_precision="year"))
        assert [r["c"] for r in past["life_data"]] == [2, 0]  # its start is known only to the year
        clash = await _do(client, "maintenance", "fitments.add_past", position_id=pid, start="2021-01-01",
                          end="2021-06-01", item_name="Ghost")
        assert clash.is_error and "Old pump" in clash.content[0].text
        no_end = await _do(client, "maintenance", "fitments.add_past", position_id=pid, start="2021-01-01")
        assert no_end.is_error and "action 'fitments.add_past' needs end" in no_end.content[0].text

        retired = _ok(await _do(client, "maintenance", "tasks.retire", task_id=task["id"], reason="not needed"))
        assert retired == {"retired": task["id"]}
        return True

    assert _session(env["token"], flow)


def test_structured_fields_through_mcp(env):
    """Dates with precision, warranty, replacement cost, documents and trade (batch 1, 3.1-3.5)."""

    async def flow(client):
        _, table = __import__("backend.maintenance.mcp_tools", fromlist=["x"]).TOOL_TABLES["maintenance"]
        assert {"attachments.add_document", "attachments.remove_document"} <= set(table)
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Pump", position_class="Pool pump"))["id"]
        pos = _ok(await _do(client, "maintenance", "fitments.fit", position_id=pid, item_name="Astral", on="2022"))
        iid = pos["fitted"]["item"]["id"]
        item = _ok(await _do(client, "maintenance", "items.update", item_id=iid,
                             purchase_date={"date": "2021", "source": "owner's estimate"},
                             in_service_date={"date": "2022-03-10", "precision": "estimated"},
                             warranty={"ends_on": "2030-01-01", "coverage": "motor", "registration_required": True},
                             replacement_cost={"amount": 950, "currency": "AUD", "source": "quote"}))
        assert item["purchase_date"]["display"] == "2021" and item["in_service_date"]["display"] == "~Mar 2022"
        assert item["warranty"]["summary"].endswith("registration still to do.")
        cleared = _ok(await _do(client, "maintenance", "items.update", item_id=iid, clear=["purchase_date"]))
        assert cleared["purchase_date"] is None and cleared["warranty"]
        doc = _ok(await _do(client, "maintenance", "attachments.add_document", url="https://example.com/m.pdf",
                            target_id=iid, kind="manual", title="Manual"))
        bad = await _do(client, "maintenance", "attachments.add_document", url="data:text/html,x", target_id=iid)
        assert bad.is_error and "http" in bad.content[0].text
        _ok(await _do(client, "maintenance", "attachments.add_document", url="https://example.com/ds",
                      position_class="Pool pump", kind="datasheet"))
        cls = _ok(await _do(client, "maintenance", "reliability.class_costs", position_class="Pool pump",
                            replacement_cost={"amount": 800}))
        assert cls["replacement_cost"]["amount"] == 800 and cls["documents"][0]["kind"] == "datasheet"
        assert cls["costs"]["planned_cost"] is None
        _ok(await _do(client, "maintenance", "attachments.remove_document", document_id=doc["id"]))
        fixed = _ok(await _do(client, "maintenance", "fitments.correct", fitment_id=pos["fitted"]["id"],
                              from_precision="month", start="2022-04"))
        assert fixed["from_precision"] == "month"
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pid, title="Hum",
                           trade="Electrician"))
        assert wo["trade"] == "Electrician" and wo["warranty"]["coverage"] == "motor"
        wo = _ok(await _do(client, "maintenance", "work_orders.update", work_order_id=wo["id"], trade="Pool tech"))
        return wo, _ok(await _get(client, "item", iid))

    wo, item = _session(env["token"], flow)
    assert wo["trade"] == "Pool tech"
    assert item["documents"] == []


def test_a_parts_list_through_mcp(env):
    """A position's parts list: added, read back on the position, the part and the
    work order, flagged when a critical spare runs short, and drawn on at closing."""

    async def flow(client):
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Pump A"))["id"]
        store = _ok(await _do(client, "maintenance", "locations.create", name="Store"))["id"]
        part = _ok(await _do(client, "maintenance", "parts.create", part_number="B1", name="Pump v2"))["id"]
        listed = _ok(await _do(client, "maintenance", "parts.add_to_position", position_id=pid, part_id=part,
                               role="replacement", critical=True, min_on_hand=1, notes="needs matching button kit"))
        lid = listed["parts_list"][0]["id"]
        overview = _ok(await client.call_tool("maintenance", {"action": "overview"}))
        cover = _ok(await _list(client, "spares_cover", include_unlisted=True))
        _ok(await _do(client, "maintenance", "parts.stock", part_id=part, location_id=store, quantity=2))
        changed = _ok(await _do(client, "maintenance", "parts.update_on_position", listing_id=lid, quantity=1,
                                notes="fits from serial 4000"))
        got = _ok(await _get(client, "part", part))
        position = _ok(await _get(client, "position", pid))
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=pid, title="Seized"))
        detail = _ok(await _get(client, "work_order", wo["id"]))
        closed = _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=wo["id"],
                               actions=[{"kind": "replace", "part_id": part, "from_location_id": store}]))
        removed = _ok(await _do(client, "maintenance", "parts.remove_listing", listing_id=lid))
        return overview, cover, changed, got, position, detail, closed, removed

    overview, cover, changed, got, position, detail, closed, removed = _session(env["token"], flow)
    assert overview["summary"]["critical_short"] == 1 and overview["critical_spares"][0]["notes"].startswith("needs")
    assert cover["no_spare"][0]["position"]["name"] == "Pump A" and cover["without_parts_list"] == []
    assert changed["parts_list"][0]["notes"] == "fits from serial 4000"
    assert got["used_at"][0]["position"]["name"] == "Pump A" and not got["critical_short"]
    assert position["parts_list"][0]["usable_on_hand"] == 2
    assert detail["suggested_parts"][0]["part"]["part_number"] == "B1"
    assert closed["actions"][0]["fitted"]["part_number"] == "B1" and closed["parts"][0]["quantity"] == 1
    assert removed["parts_list"] == []


def test_work_order_entries_and_checklists_through_mcp(env):
    """Labour, parts, other costs and their removal, status moves and checklist ticks."""

    async def flow(client):
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))["id"]
        task = _ok(await _do(client, "maintenance", "tasks.create", position_id=pid, name="Service", interval=1,
                             checklist=["Isolate", "Grease"], last_done="2020-01-01"))
        made = _ok(await _do(client, "maintenance", "work_orders.generate"))["work_orders"]
        wid = made[0]["id"]
        assert made[0]["task"]["id"] == task["id"]
        _ok(await _do(client, "maintenance", "work_orders.status", work_order_id=wid, status="in_progress"))
        _ok(await _do(client, "maintenance", "work_orders.labour", work_order_id=wid, hours=2, who="Sam", rate=90))
        _ok(await _do(client, "maintenance", "work_orders.part_used", work_order_id=wid, part="Grease", unit_cost=5))
        costed = _ok(await _do(client, "maintenance", "work_orders.cost", work_order_id=wid, description="Hire",
                               amount=50))
        ticked = _ok(await _do(client, "maintenance", "work_orders.check", work_order_id=wid, index=0))
        detail = _ok(await _get(client, "work_order", wid))
        return costed, ticked, detail

    costed, ticked, detail = _session(env["token"], flow)
    assert ticked["checklist"][0]["done"] and not ticked["checklist"][1]["done"]
    assert detail["status"] == "in_progress"
    assert costed


def test_positions_and_locations_through_mcp(env):
    """Positions are functional locations, locations the physical tree; a fitted item is where its
    position is; work orders by area."""

    async def flow(client):
        from backend.mcp_server import action_schema

        guide = action_schema("maintenance.overview")["does"]
        assert "FLOC" in guide and "needs no placement" in guide and "build each once" in guide
        assert "maintenance guide" in guide
        assert "ISN'T fitted" in action_schema("maintenance.items.place")["does"]
        assert "location_id" in action_schema("maintenance.list.work_orders")["arguments"]["properties"]
        site = _ok(await _do(client, "maintenance", "locations.create", name="Site"))["id"]
        sub = _ok(await _do(client, "maintenance", "locations.create", name="Substation 2", parent_id=site))["id"]
        mcc = _ok(await _do(client, "maintenance", "positions.create", name="MCC-3", location_id=sub))
        assert mcc["location"]["display"] == "Site › Substation 2"
        feeder = _ok(await _do(client, "maintenance", "positions.create", name="Feeder 13", parent_id=mcc["id"]))
        assert feeder["location"]["inherited_from"]["name"] == "MCC-3"
        pos = _ok(await _do(client, "maintenance", "fitments.fit", position_id=feeder["id"], item_name="Breaker", date_unknown=True))
        iid = pos["fitted"]["item"]["id"]
        refused = await _do(client, "maintenance", "items.place", item_id=iid, location_id=site)
        assert refused.is_error and "position's location instead (its location_id)" in refused.content[0].text
        item = _ok(await _get(client, "item", iid))
        assert item["location"]["how"] == "fitted" and item["location"]["name"] == "Substation 2"
        wo = _ok(await _do(client, "maintenance", "work_orders.open", position_id=feeder["id"], title="Trip test"))
        there = _ok(await _list(client, "work_orders", status="open", location_id=site))
        assert [w["id"] for w in there["work_orders"]] == [wo["id"]]
        assert there["work_orders"][0]["location"]["name"] == "Substation 2"
        loc = _ok(await _get(client, "location", site))
        assert loc["systems"][0]["system"]["name"] == "MCC-3" and loc["counts"]["fitted_items"] == 1
        tree = _ok(await _list(client, "locations"))["tree"]
        assert tree[0]["all_positions"] == 2
        places = _ok(await _list(client, "places"))
        assert [(p["name"], p["positions"], p["items"], p["open_work_orders"]) for p in places["places"]] == [
            ("Site", 2, 1, 1)]
        assert places["not_placed"]["positions"] == 0 and "position_ids" not in places["not_placed"]
        moved = _ok(await _do(client, "maintenance", "positions.update", position_id=feeder["id"], location_id=site))
        assert moved["location"]["name"] == "Site" and not moved["location"]["inherited"]
        cleared = _ok(await _do(client, "maintenance", "positions.update", position_id=feeder["id"],
                                clear_location=True))
        assert cleared["location"]["inherited"]
        plan = _ok(await _do(client, "maintenance", "positions.adopt_placements"))
        assert plan == {"dry_run": True, "changes": [], "skipped": []}
        renamed = _ok(await _do(client, "maintenance", "locations.update", location_id=sub, name="Sub 2"))
        assert renamed["name"] == "Sub 2"
        return True

    assert _session(env["token"], flow)


def test_a_positions_operating_context_through_mcp(env):
    async def flow(client):
        made = _ok(await _do(client, "maintenance", "positions.create", name="Pump 4", description="Borehole pump",
                             operating_context="Runs 18 hours a day in sandy water."))
        assert made["operating_context"] == "Runs 18 hours a day in sandy water."
        assert made["description"] == "Borehole pump"
        kept = _ok(await _do(client, "maintenance", "positions.update", position_id=made["id"], name="Pump 4A"))
        assert kept["operating_context"] == "Runs 18 hours a day in sandy water."
        changed = _ok(await _do(client, "maintenance", "positions.update", position_id=made["id"],
                                operating_context="Standby; run weekly."))
        assert changed["operating_context"] == "Standby; run weekly."
        cleared = _ok(await _do(client, "maintenance", "positions.update", position_id=made["id"],
                                operating_context=""))
        assert cleared["operating_context"] == ""
        assert (_ok(await _get(client, "position", made["id"])))["operating_context"] == ""
        too_long = await _do(client, "maintenance", "positions.create", name="Pump 5", operating_context="x" * 4001)
        assert too_long.is_error and "operating context is at most 4000" in too_long.content[0].text
        return True

    assert _session(env["token"], flow)


def test_the_workspaces_time_zone_over_mcp(env):
    async def flow(client):
        before = _ok(await client.call_tool("maintenance", {"action": "overview"}))
        assert before["time_zone"] is None and before["today"]
        bad = await _do(client, "maintenance", "workspace.time_zone", time_zone="Mars/Olympus_Mons")
        assert bad.is_error and "isn't a time zone" in bad.content[0].text
        assert _ok(await _do(client, "maintenance", "workspace.time_zone", time_zone="Australia/Brisbane")) == {
            "time_zone": "Australia/Brisbane"}
        after = _ok(await client.call_tool("maintenance", {"action": "overview"}))
        assert after["time_zone"] == "Australia/Brisbane"
        return after

    from backend.services import time_zones

    after = _session(env["token"], flow)
    assert after["today"] == time_zones.today("Australia/Brisbane").isoformat()
    assert env["db"].users.find_one({"_id": UID})["time_zone"] == "Australia/Brisbane"


def test_a_time_zone_set_before_the_app_was_ever_opened_is_kept(env, monkeypatch):
    """A self-hosted app set up by an agent first has no profile yet: the zone was answered as set and lost."""
    from backend import config

    monkeypatch.setattr(config, "AUTH_DISABLED", True)

    async def flow(client):
        assert _ok(await _do(client, "maintenance", "workspace.time_zone", time_zone="Australia/Brisbane")) == {
            "time_zone": "Australia/Brisbane"}
        return _ok(await client.call_tool("maintenance", {"action": "overview"}))

    env["db"].users.delete_one({"_id": config.DEV_USER_ID})
    assert _session("", flow)["time_zone"] == "Australia/Brisbane"


def test_tasks_on_items_and_locations_through_mcp(env):
    """A task takes exactly one subject; the item's and the location's tasks show on
    the item and the location, and their work orders on the item (where it is) and the
    location (a round listing the positions there)."""

    async def flow(client):
        area = _ok(await _do(client, "maintenance", "locations.create", name="Area 1"))
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump", location_id=area["id"]))
        fitted = _ok(await _do(client, "maintenance", "fitments.fit", position_id=pump["id"], item_name="Gauge G1",
                               on="2026-01-01"))
        gauge = fitted["fitted"]["item"]["id"]
        both = await _do(client, "maintenance", "tasks.create", name="Calibrate", interval=1, unit="years",
                         position_id=pump["id"], item_id=gauge)
        assert both.is_error and "exactly one" in both.content[0].text
        cal = _ok(await _do(client, "maintenance", "tasks.create", name="Calibrate", interval=1, unit="years",
                            item_id=gauge, source="statutory", last_done="2025-01-01", while_stored="run"))
        assert cal["subject"]["kind"] == "item" and cal["while_stored"] == "run"
        by_use = await _do(client, "maintenance", "tasks.create", name="Walk", interval=10, unit="hours",
                           location_id=area["id"])
        assert by_use.is_error and "calendar" in by_use.content[0].text
        walk = _ok(await _do(client, "maintenance", "tasks.create", name="Walk the area", interval=1, unit="weeks",
                             location_id=area["id"], include_positions=True, last_done="2026-01-01"))
        meter = _ok(await _do(client, "maintenance", "measurements.add_point", item_id=gauge, kind="counter",
                              unit="hours", name="Own hours"))
        item = _ok(await _get(client, "item", gauge))
        location = _ok(await _get(client, "location", area["id"]))
        position = _ok(await _get(client, "position", pump["id"]))
        overview = _ok(await client.call_tool("maintenance", {"action": "overview"}))
        made = _ok(await _do(client, "maintenance", "work_orders.generate", horizon_days=0))["work_orders"]
        rounds = next(w for w in made if w["subject"]["kind"] == "location")
        replace = await _do(client, "maintenance", "work_orders.close", work_order_id=rounds["id"],
                            actions=[{"kind": "replace"}])
        closed = _ok(await _do(client, "maintenance", "work_orders.close", work_order_id=rounds["id"],
                               actions=[{"kind": "inspect", "finding": "ok"}]))
        return cal, walk, meter, item, location, position, overview, made, rounds, replace, closed

    cal, walk, meter, item, location, position, overview, made, rounds, replace, closed = _session(env["token"], flow)
    assert meter["item"]["name"] == "Gauge G1" and item["measurements"][0]["id"] == meter["id"]
    assert [t["id"] for t in item["tasks"]] == [cal["id"]]
    assert [t["id"] for t in location["tasks"]] == [walk["id"]]
    assert [t["id"] for t in position["item_tasks"]] == [cal["id"]] and position["tasks"] == []
    assert {t["subject"]["kind"] for t in overview["due"]} == {"item", "location"}
    assert sorted(w["subject"]["kind"] for w in made) == ["item", "location"]
    item_wo = next(w for w in made if w["subject"]["kind"] == "item")
    assert item_wo["position"]["name"] == "Pump" and item_wo["location"]["name"] == "Area 1"
    assert [c["text"] for c in rounds["checklist"]] == ["Pump"]
    assert replace.is_error and "is a location" in replace.content[0].text
    assert closed["status"] == "closed"


def test_item_classes_and_the_nameplate_flow_over_mcp(env):
    """Load the starter taxonomy, then the nameplate flow: match the maker, find or make the
    part (the model) with its class, link the item and fill in its attributes."""

    async def flow(client):
        actions = (await client.list_tools()).tools
        enum = next(t for t in actions if t.name == "maintenance").input_schema["properties"]["action"]["enum"]
        item_class_actions = [a.split(".", 1)[1] for a in enum if a.startswith("item_classes.")]
        assert item_class_actions == ["create", "update", "set_attributes", "retire", "restore", "assign", "import",
                                      "load_starter", "create_condition", "update_condition", "retire_condition",
                                      "restore_condition", "apply_condition", "exclude_condition",
                                      "remove_condition", "import_conditions"]
        assert [a.split(".", 1)[1] for a in enum if a.startswith("manufacturers.")] == [
            "create", "update", "merge", "retire", "restore", "link", "link_names"]
        assert _ok(await _list(client, "item_classes"))["tree"] == []
        dry = _ok(await _do(client, "maintenance", "item_classes.load_starter"))
        assert dry["dry_run"] and dry["source"] == "Reliafy starter taxonomy"
        _ok(await _do(client, "maintenance", "item_classes.load_starter", dry_run=False))
        tree = _ok(await _list(client, "item_classes"))
        rot = next(c for c in tree["tree"] if c["name"] == "Rotating equipment")
        pump = next(c for c in rot["children"] if c["name"] == "Pump")
        cent = next(c for c in pump["children"] if c["name"] == "Centrifugal")
        mine = _ok(await _do(client, "maintenance", "item_classes.create", name="Fire pump", parent_id=cent["id"],
                             code="FP", level="type", attributes=[{"name": "Rated pressure", "unit": "kPa"}]))
        assert mine["display"] == "Rotating equipment › Pump › Centrifugal › Fire pump"
        bad = await _do(client, "maintenance", "item_classes.update", item_class_id=pump["id"], parent_id=mine["id"])
        assert bad.is_error and "inside itself" in bad.content[0].text
        got = _ok(await _get(client, "item_class", mine["id"]))
        assert got["display"] == mine["display"]

        pos = _ok(await _do(client, "maintenance", "positions.create", name="Fire pump 1"))
        fitted = _ok(await _do(client, "maintenance", "fitments.fit", position_id=pos["id"], item_name="Fire pump",
                               manufacturer="K.S.B.", date_unknown=True))
        item_id = fitted["fitted"]["item"]["id"]
        assert _ok(await _get(client, "manufacturer_match", text="K.S.B."))["match"] is None
        ksb = _ok(await _do(client, "maintenance", "manufacturers.create", name="KSB", aliases=["KSB SE & Co. KGaA"]))
        assert _ok(await _get(client, "manufacturer_match", text="K.S.B."))["match"]["id"] == ksb["id"]
        part = _ok(await _do(client, "maintenance", "parts.create", part_number="Etanorm 050-032-200",
                             name="Etanorm fire pump", item_class_id=mine["id"], manufacturer_id=ksb["id"]))
        item = _ok(await _do(client, "maintenance", "items.set_part", item_id=item_id, part_id=part["id"]))
        assert item["item_class"]["via"] == "part" and item["manufacturer_entry"]["name"] == "KSB"
        item = _ok(await _do(client, "maintenance", "items.set_attributes", item_id=item_id, values={
            "Flow": "45 m3/h", "Head": 32, "Rated pressure": 700, "Shaft seal": "packing"}))
        wrong = await _do(client, "maintenance", "items.set_attributes", item_id=item_id, values={"Flow": "12 L/s"})
        assert wrong.is_error and "m3/h" in wrong.content[0].text
        listed = _ok(await _list(client, "items", item_class_id=pump["id"]))
        by_maker = _ok(await _list(client, "parts", manufacturer_id=ksb["id"]))
        linked = _ok(await _do(client, "maintenance", "manufacturers.link_names", dry_run=False))
        exported = _ok(await _list(client, "item_classes", format="csv"))
        imported = _ok(await _do(client, "maintenance", "item_classes.import", csv="path,code\nSkids > Pump skid,SK\n"))
        both = await _do(client, "maintenance", "item_classes.import")
        unlinked = _ok(await _do(client, "maintenance", "items.set_part", item_id=item_id, part_id="none"))
        maker = _ok(await _get(client, "manufacturer", ksb["id"]))
        return item, listed, by_maker, linked, exported, imported, both, unlinked, maker

    item, listed, by_maker, linked, exported, imported, both, unlinked, maker = _session(env["token"], flow)
    values = {a["name"]: a["value"] for a in item["attributes"]}
    assert values["Flow"] == 45.0 and values["Rated pressure"] == 700.0 and values["Shaft seal"] == "packing"
    assert [i["name"] for i in listed["items"]] == ["Fire pump"]
    assert [p["part_number"] for p in by_maker["parts"]] == ["Etanorm 050-032-200"]
    assert [x["text"] for x in linked["links"]] == ["K.S.B."]
    assert "Rotating equipment > Pump > Centrifugal > Fire pump,FP,type" in exported["csv"]
    assert imported["dry_run"] and imported["counts"]["create"] == 2
    assert both.is_error
    assert unlinked["part"] is None
    assert maker["name"] == "KSB"


def test_conditions_over_mcp(env):
    """The register by path, applied to a site, excluded on a room, a value overridden lower
    down, read back with where each comes from; a connection's own; retired, it's gone."""

    async def flow(client):
        imported = _ok(await _do(client, "maintenance", "item_classes.import_conditions",
                                 csv="path,kind,unit\nOutdoor,,\nAmbient temperature,value,°C\nHazardous area > Zone 1,,\n"))
        assert imported["dry_run"] and imported["counts"]["create"] == 4
        _ok(await _do(client, "maintenance", "item_classes.import_conditions", dry_run=False, conditions=[
            {"path": "Outdoor"}, {"path": "Ambient temperature", "kind": "value", "unit": "°C"}]))
        made = _ok(await _do(client, "maintenance", "item_classes.create_condition", name="Seawater"))
        tree = _ok(await _list(client, "conditions"))
        ids = {c["name"]: c["id"] for c in tree["tree"]}
        assert set(ids) == {"Ambient temperature", "Outdoor", "Seawater"} and ids["Seawater"] == made["id"]
        site = _ok(await _do(client, "maintenance", "locations.create", name="Site"))
        area = _ok(await _do(client, "maintenance", "locations.create", name="Area 2", parent_id=site["id"]))
        room = _ok(await _do(client, "maintenance", "locations.create", name="Control room", parent_id=site["id"]))
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump", location_id=area["id"]))
        plc = _ok(await _do(client, "maintenance", "positions.create", name="PLC", location_id=room["id"]))
        for target, cond, extra in ((site, "Outdoor", {}), (site, "Ambient temperature", {"value": 40}),
                                    (area, "Ambient temperature", {"value": "55 °C", "note": "sun all day"})):
            _ok(await _do(client, "maintenance", "item_classes.apply_condition", target_id=target["id"],
                          condition_id=ids[cond], **extra))
        _ok(await _do(client, "maintenance", "item_classes.exclude_condition", target_id=room["id"],
                      condition_id=ids["Outdoor"]))
        at_pump = _ok(await _get(client, "conditions", pump["id"]))
        at_plc = _ok(await _get(client, "conditions", plc["id"]))
        line = _ok(await _do(client, "maintenance", "topology.connect", from_id=pump["id"], to_id=plc["id"]))
        _ok(await _do(client, "maintenance", "item_classes.apply_condition", target_id=line["id"],
                      condition_id=ids["Seawater"]))
        at_line = _ok(await _get(client, "conditions", line["id"]))
        wrong = await _do(client, "maintenance", "item_classes.apply_condition", target_id=pump["id"],
                          condition_id=ids["Outdoor"], value=3)
        missing = await _do(client, "maintenance", "item_classes.apply_condition", condition_id=ids["Outdoor"])
        _ok(await _do(client, "maintenance", "item_classes.update_condition", condition_id=ids["Seawater"],
                      description="Raw seawater"))
        _ok(await _do(client, "maintenance", "item_classes.remove_condition", target_id=room["id"],
                      condition_id=ids["Outdoor"]))
        back = _ok(await _get(client, "conditions", plc["id"]))
        _ok(await _do(client, "maintenance", "item_classes.retire_condition", condition_id=ids["Outdoor"]))
        retired = _ok(await _get(client, "position", pump["id"]))
        exported = _ok(await _list(client, "conditions", format="csv"))
        return at_pump, at_plc, at_line, wrong, missing, back, retired, exported

    at_pump, at_plc, at_line, wrong, missing, back, retired, exported = _session(env["token"], flow)
    pump = {e["condition"]["name"]: (e["value"], e["source"]["name"]) for e in at_pump["conditions"]}
    assert pump == {"Outdoor": (None, "Site"), "Ambient temperature": (55.0, "Area 2")}
    assert [e["condition"]["name"] for e in at_plc["conditions"]] == ["Ambient temperature"]
    assert at_plc["excluded"][0]["source"]["name"] == "Control room"
    assert at_line["target"]["kind"] == "Interface" and at_line["conditions"][0]["own"]
    assert wrong.is_error and "has no value" in wrong.content[0].text
    assert missing.is_error and "target_id" in missing.content[0].text
    assert {e["condition"]["name"] for e in back["conditions"]} == {"Outdoor", "Ambient temperature"}
    assert [e["condition"]["name"] for e in retired["conditions"]] == ["Ambient temperature"]
    assert "Seawater,presence,,,Raw seawater" in exported["csv"] and "Outdoor" not in exported["csv"]


def test_product_structure_over_mcp(env):
    """A BOM imported as rows (dry run, then for real, then again with no change), a loop
    refused with its path, a line added and changed by hand, the structure and where used
    read back, a level set and the list renamed, and positions made from the structure."""
    rows = [{"NHA": "", "PN": "SYS-1", "Nomenclature": "Cooling system", "Indenture level": "System"},
            {"NHA": "SYS-1", "PN": "PU-1", "Qty": "2", "Nomenclature": "Pump unit", "Indenture level": "Subsystem"},
            {"NHA": "PU-1", "PN": "MTR-1", "Qty": "1", "Nomenclature": "Motor", "Indenture level": "LRU"},
            {"NHA": "MTR-1", "PN": "BRG-1", "Qty": "2", "Nomenclature": "Bearing", "Indenture level": "Component"},
            {"NHA": "PU-1", "PN": "BRG-1", "Qty": "2"}]

    async def flow(client):
        dry = _ok(await _do(client, "maintenance", "parts.import_bom", rows=rows))
        done = _ok(await _do(client, "maintenance", "parts.import_bom", rows=rows, dry_run=False))
        again = _ok(await _do(client, "maintenance", "parts.import_bom", rows=rows, dry_run=False))
        parts = {p["part_number"]: p["id"] for p in _ok(await _list(client, "parts"))["parts"]}
        loop = await _do(client, "maintenance", "parts.add_component", part_id=parts["BRG-1"],
                         component_id=parts["SYS-1"])
        seal = _ok(await _do(client, "maintenance", "parts.create", part_number="S-1", name="Seal"))
        _ok(await _do(client, "maintenance", "parts.add_component", part_id=parts["PU-1"], component_id=seal["id"],
                      ref="S1"))
        changed = _ok(await _do(client, "maintenance", "parts.update_component", part_id=parts["PU-1"],
                                component_id=seal["id"], quantity=3))
        _ok(await _do(client, "maintenance", "parts.remove_component", part_id=parts["PU-1"], component_id=seal["id"]))
        structure = _ok(await _get(client, "part_structure", parts["SYS-1"]))
        used = _ok(await _get(client, "where_used", parts["BRG-1"]))
        level = _ok(await _do(client, "maintenance", "parts.set_level", part_id=seal["id"], level="sru"))
        levels = _ok(await _do(client, "maintenance", "parts.set_levels",
                               levels=["System", "Subsystem", "LRU", "Shop unit", "Component"],
                               renamed={"SRU": "Shop unit"}))
        top = _ok(await _do(client, "maintenance", "positions.create", name="Cooling"))
        positions = _ok(await _do(client, "maintenance", "parts.build_positions", part_id=parts["SYS-1"],
                                  position_id=top["id"], levels=["System", "Subsystem"]))
        made = _ok(await _do(client, "maintenance", "parts.build_positions", part_id=parts["SYS-1"],
                             position_id=top["id"], levels=["System", "Subsystem"], dry_run=False))
        stray = await _do(client, "maintenance", "parts.set_level", part_id=seal["id"], level="LRU", ref="x")
        return dry, done, again, loop, changed, structure, used, level, levels, positions, made, stray

    dry, done, again, loop, changed, structure, used, level, levels, positions, made, stray = _session(
        env["token"], flow)
    assert dry["dry_run"] and dry["counts"]["parts_created"] == 4 and dry["counts"]["lines_added"] == 4
    assert not done["dry_run"] and again["counts"]["unchanged"] == 4 and again["counts"]["lines_added"] == 0
    assert loop.is_error and "BRG-1 › SYS-1 › PU-1" in loop.content[0].text
    assert {c["part_number"]: c["qty"] for c in changed["tree"]["children"]}["S-1"] == 3
    assert {r["part_number"]: r["total"] for r in structure["rollup"]} == {"PU-1": 2, "MTR-1": 2, "BRG-1": 8}
    assert [a["part_number"] for a in used["assemblies"]] == ["SYS-1", "PU-1", "MTR-1"]
    assert level["level"] == "SRU"
    assert [x["name"] for x in levels["levels"]][3] == "Shop unit"
    assert positions["dry_run"] and positions["counts"]["create"] == 3
    assert not made["dry_run"] and made["counts"]["create"] == 3
    assert stray.is_error and "ref" in stray.content[0].text


def test_an_over_long_name_is_refused_with_what_to_do_and_generate_lists_skipped(env):
    """The same limit and message as the app; generate's result has a skipped list."""

    async def flow(client):
        pid = _ok(await _do(client, "maintenance", "positions.create", name="Filter"))["id"]
        refused = await _do(client, "maintenance", "tasks.create", position_id=pid, name="x" * 397, interval=1)
        titled = await _do(client, "maintenance", "work_orders.open", position_id=pid, title="y" * 250)
        _ok(await _do(client, "maintenance", "tasks.create", position_id=pid, name="Check", interval=1,
                      last_done="2020-01-01"))
        made = _ok(await _do(client, "maintenance", "work_orders.generate"))
        return refused, titled, made

    refused, titled, made = _session(env["token"], flow)
    assert refused.is_error and (
        "The task's name is at most 200 characters; this one is 397. Shorten it and put the detail in the "
        "task's instructions.") in refused.content[0].text
    assert titled.is_error and "at most 200 characters; this one is 250" in titled.content[0].text
    assert made["skipped"] == [] and len(made["work_orders"]) == 1


def test_a_delete_and_its_undo_through_mcp(env):
    """positions.retire with cascade (dry_run counts first) deletes a branch with what's fitted
    in it; positions.restore with cascade brings it back as a unit."""
    async def flow(client):
        top = _ok(await _do(client, "maintenance", "positions.create", name="Propulsion"))
        motor = _ok(await _do(client, "maintenance", "positions.create", name="Motor", parent_id=top["id"]))
        _ok(await _do(client, "maintenance", "fitments.fit", position_id=motor["id"], item_name="M1", date_unknown=True))
        preview = _ok(await _do(client, "maintenance", "positions.retire", position_id=top["id"], cascade=True,
                                dry_run=True))
        done = _ok(await _do(client, "maintenance", "positions.retire", position_id=top["id"], cascade=True))
        back = _ok(await _do(client, "maintenance", "positions.restore", position_id=top["id"], cascade=True))
        return preview, done, back

    preview, done, back = _session(env["token"], flow)
    assert preview["dry_run"] and preview["positions_inside"] == 1 and preview["items_retired"] == 1
    assert [i["name"] for i in preview["retired_items"]] == ["M1"]
    assert done["positions"] == 2 and len(done["items_retired"]) == 1
    assert back["positions_restored"] == 2 and back["items_restored"] == 1 and back["items_refitted"] == 1


def test_a_consumable_used_through_the_record_action(env):
    """measurements.record with position_id (no point_id): salt added to the pool."""
    async def flow(client):
        pool = _ok(await _do(client, "maintenance", "positions.create", name="Pool"))
        salt = _ok(await _do(client, "maintenance", "measurements.record", position_id=pool["id"], name="Pool salt",
                             unit="kg", value=20, note="after rain"))
        neither = await _do(client, "maintenance", "measurements.record", value=20)
        return salt, neither

    salt, neither = _session(env["token"], flow)
    assert salt["consumable"]["name"] == "Pool salt" and salt["consumable"]["uses"][0]["qty"] == 20
    assert neither.is_error and "position_id" in neither.content[0].text


def test_an_item_class_fleet_over_mcp_and_rest(env):
    """get.item_class with fleet: the class's positions with risk now, each from its own
    position's condition and life model (class_fleet.py); the same read over REST."""
    from datetime import date, timedelta

    from fastapi.testclient import TestClient

    from backend.main import app
    from backend.maintenance import position_models as pm
    from backend.maintenance.service import Maintenance
    from backend.services import samples

    samples.seed_samples(env["db"])
    m = Maintenance(maintenance_runtime._store, UID, UID)
    day = lambda ago: (date.fromisoformat(m.today()) - timedelta(days=ago)).isoformat()  # noqa: E731
    pump = m.create_item_class("Pump")["id"]
    load = m.create_condition("Load", kind="value")["id"]
    ids = []
    for i, heavy in ((1, 1), (2, 0)):
        pid = m.create_position(f"Pump {i}", position_class="Feed pump")["id"]
        item = m.fit(pid, new_item={"name": f"Unit {i}", "in_service_date": day(100)}, on=day(100))["fitted"]["item"]["id"]
        m.assign_item_class(item, pump)
        ids.append(pid)
        if i == 2:
            continue  # no model on the second: listed with a dash
        point = m.add_point(pid, "Vibration", kind="condition", unit="mm/s")["id"]
        for d in (0, 50, 100):
            m.record_reading(point, 2 + 0.02 * d, on=day(100 - d))
        m.apply_condition(pid, load, value=heavy)
        pm.link_saved(m, env["db"], [UID, "__samples__"], set(), pid, "model", "sample-joint-feed-pumps", None)

    async def flow(client):
        plain = _ok(await _get(client, "item_class", pump))
        fleet = _ok(await _get(client, "item_class", pump, fleet=True))
        one = _ok(await _get(client, "item_class", pump, fleet=True, position_id=ids[0]))
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "modelling"}))
        return plain, fleet, one, guide

    plain, fleet, one, guide = _session(env["token"], flow)
    assert plain["name"] == "Pump" and "members" not in plain  # the class record, as before
    assert (fleet["positions"], fleet["scored"], fleet["no_model"]) == (2, 1, 1)
    first, second = fleet["members"]
    assert first["position"]["id"] == ids[0] and first["scored"] and len(first["risk"]) == 3
    assert second["model"] is None and "risk" not in second and "Models tab" in fleet["note"]
    assert one["member"]["unit"]["prediction"] and one["member"]["risk"] == pytest.approx(first["risk"])
    assert "get.item_class with fleet" in guide["guide"]

    rest = TestClient(app).post("/api/v1/maintenance/get.item_class", json={"id": pump, "fleet": True},
                                headers={"Authorization": f"Bearer {env['token']}"})
    assert rest.status_code == 200, rest.text
    assert rest.json()["members"][0]["risk"] == pytest.approx(first["risk"])


def test_generate_with_a_package_raises_only_that_packages_visit(env):
    """work_orders.generate with package_id raises that package's next visit and nothing
    else that's due (Nov 2026)."""

    async def flow(client):
        site = _ok(await _do(client, "maintenance", "positions.create", name="Station"))
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump", parent_id=site["id"]))
        other = _ok(await _do(client, "maintenance", "positions.create", name="Other team's pump"))
        mine = _ok(await _do(client, "maintenance", "tasks.create", name="Check seal", interval=1, unit="months",
                             position_id=pump["id"], last_done="2026-01-01"))
        _ok(await _do(client, "maintenance", "tasks.create", name="Their check", interval=1, unit="weeks",
                      position_id=other["id"], last_done="2026-01-01"))
        pkg = _ok(await _do(client, "maintenance", "packages.create", name="Round", position_id=site["id"],
                            every=1, unit="months", tasks=[mine["id"]]))
        out = _ok(await _do(client, "maintenance", "work_orders.generate", package_id=pkg["id"]))
        listed = _ok(await client.call_tool("maintenance", {"action": "list.work_orders", "status": "open"}))
        return out, listed

    out, listed = _session(env["token"], flow)
    assert out["raised"] is True and [t["name"] for t in out["work_order"]["tasks"]] == ["Check seal"]
    rows = listed.get("work_orders", listed) if isinstance(listed, dict) else listed
    assert len(rows) == 1


def test_a_class_model_by_use_over_mcp(env):
    """unit on class_life_data, fit_class_model and plan_economics: the belts' lives in
    flight hours from their air vehicles' counters (test_maintenance_class_life_by_use)."""
    from backend.maintenance.service import Maintenance
    from backend.tests.test_maintenance_class_life_by_use import FLEET, _fleet

    m = Maintenance(maintenance_runtime._store, UID, UID)
    _fleet(m)
    m.set_class_costs("Generator belt", planned_cost=200, failure_cost=3000)

    async def flow(client):
        pooled = _ok(await _get(client, "class_life_data", "Generator belt", unit="FH"))
        fit = _ok(await _do(client, "maintenance", "reliability.fit_class_model", position_class="Generator belt",
                            unit="hours"))
        econ = _ok(await _get(client, "plan_economics", "Generator belt"))
        bad = await _get(client, "class_life_data", "Generator belt", unit="months")
        return pooled, fit, econ, bad

    pooled, fit, econ, bad = _session(env["token"], flow)
    assert pooled["unit"] == "hours" and pooled["excluded"] == [] and len(pooled["counters"]) == len(FLEET)
    assert fit["model"]["unit"] == "hours" and fit["proposals"]
    assert econ["unit"] == "hours" and econ["positions"] == len(FLEET)
    assert bad.is_error and "counted in days" in bad.content[0].text


def test_spares_for_the_year_and_a_stock_count_over_mcp_and_rest(env):
    """get.spares_year: one row per part a failure or task uses; parts.count: a dated stock count
    (and a sheet of them); get.package_parts: a package's next visit against stock. The same over REST."""
    from fastapi.testclient import TestClient

    from backend import mcp_server
    from backend.main import app
    from backend.maintenance.service import Maintenance

    assert {"maintenance_get.spares_year", "maintenance_get.package_parts"} <= set(mcp_server.HEAVY_TOOLS)
    _fitted_class()
    m = Maintenance(maintenance_runtime._store, UID, UID)
    positions = [p["id"] for p in m.s.nodes(UID, "Position") if p.get("position_class")]
    store = m.create_location("Plant room")["id"]

    async def flow(client):
        part = _ok(await _do(client, "maintenance", "parts.create", part_number="PP-1", name="Pool pump"))
        for pid in positions:
            _ok(await _do(client, "maintenance", "parts.add_to_position", position_id=pid, part_id=part["id"],
                          role="replacement"))
        counted = _ok(await _do(client, "maintenance", "parts.count", part_id=part["id"], location_id=store,
                                counted=2, on=m.today(), by="Stores"))
        sheet = _ok(await _do(client, "maintenance", "parts.count",
                              counts=[{"part_number": "PP-1", "location": "Plant room", "counted": 3}]))
        bare = await _do(client, "maintenance", "parts.count", part_id=part["id"])
        year = _ok(await _get(client, "spares_year", "Pool pump", months=6, lead_time_days=20))
        whole = _ok(await _get(client, "spares_year"))
        nothing = await _get(client, "spares_year", "No such thing")
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "decide"}))
        return part, counted, sheet, bare, year, whole, nothing, guide

    part, counted, sheet, bare, year, whole, nothing, guide = _session(env["token"], flow)
    assert counted["on_hand"] == 2 and counted["counted_on"] == m.today()
    assert sheet["dry_run"] and sheet["rows"][0]["change"] == 1 and m.part(part["id"])["on_hand"] == 2
    assert bare.is_error and "counted" in bare.content[0].text
    row = year["parts"][0]
    assert year["scope"] == "class" and year["months"] == 6 and row["lead_time_days"] == 20
    assert row["usable_now"] == 2 and row["counted_on"] == m.today() and "risk_curve" not in row
    assert row["demand"]["mean"] > 0 and year["rule"].startswith("Demand = planned replacements")
    assert whole["scope"] == "workspace" and whole["parts"][0]["part"]["part_number"] == "PP-1"
    assert nothing.is_error
    assert "get.spares_year" in guide["guide"] and "parts.count" in guide["guide"]

    auth = {"Authorization": f"Bearer {env['token']}"}
    client = TestClient(app)
    rest = client.post("/api/v1/maintenance/get.spares_year", json={"id": "Pool pump", "months": 6,
                                                                    "lead_time_days": 20}, headers=auth)
    assert rest.status_code == 200, rest.text
    assert rest.json()["parts"][0]["hold"] == row["hold"]
    done = client.post("/api/v1/maintenance/parts.count", json={"part_id": part["id"], "location_id": store,
                                                               "counted": 1}, headers=auth)
    assert done.status_code == 200 and done.json()["on_hand"] == 1
