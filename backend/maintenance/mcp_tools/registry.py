"""Registering the maintenance tool: what registration fills (the names other modules read
through backend.maintenance.mcp_tools), and register / unregister.

register reads the table of area functions (tools.py), holds each call to its action's
arguments, builds the one maintenance tool from every area's actions, and wraps the server's
tools/list and instructions so only the people who may use Maintenance see it. The server,
the action modules and the service are imported when it runs, not when this module is: the MCP
server imports this package while it is still being imported itself.
"""
import dataclasses
import functools
import inspect
from typing import Any, Callable

import anyio

from backend.maintenance import calendar_tables, job_tables, mcp_guide, people_tables, plan_tables, request_tables, store_tables
from backend.maintenance.mcp_tables import HEAVY_CALLS, PRO_FIT_CALLS, WORK_MANAGEMENT_ACTIONS
from backend.mcp_actions import Table, check

TOOL_NAMES: list[str] = []
# The graph query actions: a narrower audience than the rest (graph_query_allowed).
GRAPH_TOOL_NAMES: list[str] = []
#: Actions that answer but aren't in the maintenance tool's listing (its action enum is at its cap, Dec 2026):
#: guide topic products names them, with their arguments (packages.set_overlap and accept_limit, get.package_strategy,
#: get.task_impact and tasks.*: topic plan; workspace.work_orders: topic data; the failure reports' ones: topic failures;
#: work_orders.* and measurements.meter_replaced: topic run; visits.… and what they read: topics run and plan;
#: approvals.* and the approval reads: topic approvals).
GUIDE_ONLY = frozenset({"products.changes", "products.apply", "products.undo", "products.revise",
                        "products.follow_design", "packages.set_overlap", "packages.accept_limit",
                        "get.package_strategy", "get.task_impact", "tasks.settle", "tasks.set_restarts", "tasks.restart",
                        "work_orders.close_preview", "measurements.meter_replaced", "workspace.work_orders",
                        "list.webhooks",
                        # Mappings for sheets from other systems (Dec 2026): guide topic import names them.
                        "list.import_profiles", "workspace.save_import_profile", "workspace.remove_import_profile",
                        "visits.defer", "visits.skip", "visits.put_back", "visits.set_notice", "visits.set_non_working",
                        "visits.set_working_days", "visits.spread", "get.visit", "get.visit_history",
                        "get.service_return", "get.working_days",
                        "approvals.send", "approvals.answer", "approvals.withdraw", "get.approval", "list.approvals",
                        # topic failures
                        "failure_reports.give", "failure_reports.add_note", "failure_reports.attach", "failure_reports.detach",
                        "failure_reports.plan_check", "failure_reports.propose_change", "failure_reports.make_change",
                        "failure_reports.withdraw_change",
                        # topic run
                        "work_orders.raise_follow_up", "stops.add", "stops.update", "stops.remove", "get.downtime",
                        "list.performance", *plan_tables.GUIDE_ONLY, *people_tables.GUIDE_ONLY, *store_tables.GUIDE_ONLY,
                        *calendar_tables.GUIDE_ONLY, *job_tables.GUIDE_ONLY, *request_tables.GUIDE_ONLY})
# The one tool's table, as the REST layer and guide(action=...) read it: {"maintenance": (selector, table)}.
TOOL_TABLES: dict = {}
# Each area function (maintenance positions.…, ...): (function, selector or None, table or None, read?).
AREAS: dict = {}
# Each area function's argument model (the SDK's, from its signature): what a call is validated against.
MODELS: dict = {}
# The call keys (maintenance_<area>.<action>, as before the one tool) that only read: an API token's read scope.
READ_KEYS: set = set()
# Each action tool's body (the argument check and the work, without the MCP
# server's gating, slots and usage log): what maintenance apply runs per operation.
BODIES: dict = {}
# {"action": run(ctx, action, args)}: one action as a call to the tool runs it, for approvals.send.
RUN: dict = {}
# The server's own tools/list handler and our instructions middleware, to put back in unregister.
_ORIGINAL: dict = {}


def scope_of(key: str) -> str:
    """The API-token scope a maintenance call needs."""
    return "read" if key in READ_KEYS else "write"


@dataclasses.dataclass(frozen=True)
class _Area:
    """One line of the table in tools.py."""
    name: str            # "maintenance_positions": the call key before the action
    annotations: Any     # the server's _READ or _WRITE (an API token's scope follows it)
    title: str
    fn: Callable         # the area function: its signature and docstring are its schema and text
    table: Table | None  # its actions, or None when the function is one action
    selector: str        # the argument choosing the action ("action"; "kind" for get and list)
    graph: bool          # a graph query: answered and listed only for graph_query_allowed


def _area(name: str, annotations, title: str, fn: Callable, table: Table | None = None, selector: str = "action",
          *, graph: bool = False) -> _Area:
    return _Area(name, annotations, title, fn, table, selector, graph)


def _record(area: _Area, read: bool) -> None:
    """Record one area of the maintenance tool: with a table, its actions
    (each call checked against its action's arguments) are maintenance
    actions '<area>.<action>'; without, the function is one action."""
    from mcp.server.mcpserver import Context

    name, fn, table, selector = area.name, area.fn, area.table, area.selector
    if area.graph:
        GRAPH_TOOL_NAMES.append(name[len("maintenance_"):])
    if table is None:
        AREAS[name] = (fn, None, None, read)
        return

    @functools.wraps(fn)
    def checked(*args, **kwargs):
        check(selector, kwargs[selector], table,
              {k: v for k, v in kwargs.items() if k != selector and not isinstance(v, Context)})
        return fn(*args, **kwargs)
    BODIES[name] = checked
    AREAS[name] = (checked, selector, table, read)


def register() -> None:
    """Add the maintenance tools to the MCP server (idempotent)."""
    # Importing the server registers these tools itself when Maintenance is on,
    # so import it first: a nested register fills TOOL_NAMES and this one returns.
    from backend import mcp_server  # noqa: F401

    if TOOL_NAMES:
        return
    from mcp.server.mcpserver import Context, Image
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.server.mcpserver.utilities.func_metadata import func_metadata
    from mcp.types import CallToolResult
    from pydantic import ValidationError

    from backend.maintenance.access import access_payload
    from backend.maintenance.mcp_tools import gate as _gate, shared
    from backend.maintenance.mcp_tools.shared import access_gate, work_orders_gate
    from backend.maintenance.mcp_tools.tools import AREA_FUNCTIONS
    from backend.mcp_server import (ACTION_SCHEMAS, LISTED_SCHEMAS, UNLISTED, _READ, _WRITE, _listed_description,
                                    _listed_schema, _pointer, _takes, _validation_message, args_tool, mcp)

    # Each area function, in the table's order.
    for area in AREA_FUNCTIONS:
        _record(area, read=area.annotations is _READ)

    # ---- the one tool: every area's actions ------------------------------------------

    table: Table = {}
    entries: dict[str, tuple] = {}
    keys: dict[str, str] = {}
    reads: set = set()
    metas: dict = {}
    for name, (fn, selector, tbl, read) in AREAS.items():
        short = name[len("maintenance_"):]
        skip = [p.name for p in inspect.signature(fn).parameters.values() if p.annotation is Context]
        meta = func_metadata(fn, skip_names=skip)
        metas[name], MODELS[name] = meta, meta.arg_model
        schema = meta.arg_model.model_json_schema(by_alias=True)
        props = {k: {kk: vv for kk, vv in v.items() if kk != "title"} for k, v in (schema.get("properties") or {}).items()}
        defs = schema.get("$defs") or {}
        if tbl is None:
            params = [p for p in inspect.signature(fn).parameters.values() if p.annotation is not Context]
            req = " ".join(p.name for p in params if p.default is inspect.Parameter.empty)
            opt = " ".join(p.name for p in params if p.default is not inspect.Parameter.empty)
            rows = {short: (req, opt, fn.__doc__ or "", None)}
        else:
            rows = {f"{short}.{verb}": (r, o, d, verb) for verb, (r, o, d) in tbl.items()}
        for action, (req, opt, doc, verb) in rows.items():
            table[action] = (req, opt, doc)
            entries[action] = (name, selector, verb)
            keys[action] = f"{name}.{verb}" if verb else name
            if read:
                reads.add(keys[action])
            names = [*req.split(), *opt.split()]
            ACTION_SCHEMAS[("maintenance", action)] = {
                "properties": {k: props[k] for k in names if k in props}, "required": req.split(), "$defs": defs,
                "takes": _takes(req, opt, {}), "does": " ".join(doc.split())}

    def run_action(ctx, action, args):
        name, selector, verb = entries[action]
        access_gate(ctx, write=keys[action] not in READ_KEYS)
        if action in WORK_MANAGEMENT_ACTIONS or action.startswith("work_orders."):
            work_orders_gate(ctx)
        try:
            check("action", action, {action: table[action]}, args)
        except ValueError as exc:
            raise ToolError(str(exc) + _pointer("maintenance", action)) from None
        try:
            kwargs = metas[name].validate_arguments({**args, selector: verb} if selector else args)
        except ValidationError as exc:
            raise ToolError(_validation_message("action", action, exc, {}) + _pointer("maintenance", action)) from None
        result = _gate.call(shared.m_for, ctx, action, args, lambda **more: AREAS[name][0](ctx=ctx, **{**kwargs, **more}))
        if isinstance(result, Image):  # a photo: the image itself, with a line saying what it is
            return CallToolResult(content=[result.to_image_content()], structured_content={
                "photo_id": kwargs.get("photo_id"), "size": kwargs.get("size"),
                "note": "The photo is this result's image."})
        return result

    RUN["action"] = run_action
    READ_KEYS.update(reads)
    graph_actions = frozenset(GRAPH_TOOL_NAMES)
    # Answered but not listed (the action enum is at its cap): guide topic products names them.
    intro = ("Reliafy Maintenance (the CMMS): positions, locations, classes, items, RCM, tasks, work orders, failure "
             "reports, parts. Start with overview; guide (args {topic}) has the how-tos; apply runs many changes in "
             "one checked call. Arguments go in args: guide(action='maintenance.<action>') lists them.")
    TOOL_NAMES.append("maintenance")
    args_tool("maintenance", _WRITE, "Reliafy Maintenance", "action", intro, table, run_action,
              call_key=lambda kwargs: keys.get(_gate.acted(kwargs.get("action"), kwargs.get("args")), "maintenance"),
              scope_of=scope_of, tables=TOOL_TABLES, hide=GUIDE_ONLY)
    # With work management turned off, its actions aren't listed either (they'd only refuse).
    wo_actions = frozenset(a for a in table if a in WORK_MANAGEMENT_ACTIONS or a.startswith("work_orders."))
    intro_no_wo = intro.replace(" work orders,", "")

    def listing(graph: bool, work_orders: bool) -> tuple[dict, str]:
        hide = (frozenset() if graph else graph_actions) | (frozenset() if work_orders else wo_actions) | GUIDE_ONLY
        # No args description here: the intro says where they are (the action list is near its cap).
        return (_listed_schema("action", [a for a in table if a not in hide], args_help=None),
                _listed_description("maintenance", "action", intro if work_orders else intro_no_wo, table, hide=hide))

    listings = {(g, w): listing(g, w) for g in (True, False) for w in (True, False)}
    LISTED_SCHEMAS["maintenance"] = listings[(True, True)][0]
    UNLISTED["maintenance"] = GUIDE_ONLY  # REST and the CLI route them all the same

    # The tool is listed only to people who may use it, and its graph actions
    # only to those who may run graph queries: wrap the server's tools/list.
    lowlevel = mcp._lowlevel_server
    handlers = lowlevel._request_handlers
    entry = handlers["tools/list"]
    _ORIGINAL["tools/list"] = entry

    def user_of(ctx):
        return getattr(getattr(getattr(ctx, "request", None), "state", None), "reliafy_user", None)

    async def list_tools(ctx, params):
        result = await entry.handler(ctx, params)
        may = await anyio.to_thread.run_sync(access_payload, user_of(ctx))
        if not may["allowed"]:
            return result.model_copy(update={"tools": [t for t in result.tools if t.name not in TOOL_NAMES]})
        schema, text = listings[(may["graph"], may["work_orders"])]
        tools = [t.model_copy(update={"input_schema": schema, "description": text}) if t.name == "maintenance" else t
                 for t in result.tools]
        return result.model_copy(update={"tools": tools})

    handlers["tools/list"] = dataclasses.replace(entry, handler=list_tools)

    # ... and the server's instructions gain one line about it, only for them.
    # initialize is built by the SDK's runner (it can't be replaced), so a
    # server middleware adds it to its result (and server/discover's, the newer
    # protocol's equivalent).
    async def instructions(ctx, call_next):
        result = await call_next(ctx)
        if ctx.method in ("initialize", "server/discover") and isinstance(result, dict):
            may = await anyio.to_thread.run_sync(access_payload, user_of(ctx))
            if not may["allowed"]:
                return result
            section = mcp_guide.INSTRUCTIONS
            if not may["work_orders"]:
                section = f"{section}{mcp_guide.WORK_MANAGEMENT_OFF_INSTRUCTIONS}"
            if may["graph"]:
                section = f"{section}{mcp_guide.GRAPH_INSTRUCTIONS}"
            base = result.get("instructions") or ""
            result = {**result, "instructions": f"{base}\n{section}" if base else section}
        return result

    _ORIGINAL["middleware"] = instructions
    lowlevel.middleware.append(instructions)

    mcp_server._FIT_TOOLS.update(PRO_FIT_CALLS)
    mcp_server.PRO_ONLY_TOOLS.update(PRO_FIT_CALLS)
    mcp_server.HEAVY_TOOLS.update(HEAVY_CALLS)


def unregister() -> None:
    """Remove the maintenance tool again (for tests)."""
    from backend import mcp_server
    from backend.mcp_server import mcp

    mcp_server._FIT_TOOLS.difference_update(PRO_FIT_CALLS)
    mcp_server.PRO_ONLY_TOOLS.difference_update(PRO_FIT_CALLS)
    mcp_server.HEAVY_TOOLS.difference_update(HEAVY_CALLS)
    for name in TOOL_NAMES:
        mcp.remove_tool(name)
        mcp_server.LISTED_SCHEMAS.pop(name, None)
        mcp_server.UNLISTED.pop(name, None)
    for key in [k for k in mcp_server.ACTION_SCHEMAS if k[0] == "maintenance"]:
        del mcp_server.ACTION_SCHEMAS[key]
    TOOL_NAMES.clear()
    GRAPH_TOOL_NAMES.clear()
    TOOL_TABLES.clear()
    READ_KEYS.clear()
    AREAS.clear()
    MODELS.clear()
    BODIES.clear()
    RUN.clear()
    lowlevel = mcp._lowlevel_server
    if "tools/list" in _ORIGINAL:
        lowlevel._request_handlers["tools/list"] = _ORIGINAL.pop("tools/list")
    if "middleware" in _ORIGINAL:
        middleware = _ORIGINAL.pop("middleware")
        if middleware in lowlevel.middleware:
            lowlevel.middleware.remove(middleware)
