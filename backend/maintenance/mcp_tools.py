"""MCP tools for Reliafy Maintenance.

Registered on the MCP server only when ``MAINTENANCE_ENABLED``, and listed only
to people who may use Maintenance. They act on the caller's personal workspace,
like the other MCP tools.

A few tools, each doing one area's work (Anthropic's guidance for tools agents
use: fewer, namespaced, well described):

* reads: ``maintenance overview`` (start here), ``maintenance guide`` (how-tos
  by topic), ``maintenance get.…`` / ``maintenance list.…`` (any kind of record, by
  ``kind``) and ``maintenance view_photo`` (an image, which can't share the
  others' structured output);
* writes: ``maintenance_<area>(action, ...)``, one per area;
* graph queries in Cypher (#423): ``maintenance graph_schema`` and
  ``maintenance graph_query``, listed and answered only for the people
  ``access.graph_query_allowed`` lets run them (everyone else is told there's no
  such tool), as is the guide's ``graph`` topic.

Reads and writes are separate tools: Claude approves a tool, not an action, and
an API token's scope follows the tool's read / write annotation. Each tool's
arguments are the union of its actions'; :func:`check` holds every call to its
action's own (the tables in mcp_tables.py, which also write the tool's description).
Gating, the heavy slots and the usage log go by ``tool.action`` (see
``mcp_server._tool``'s ``call_key``).
"""


import dataclasses
import functools
import inspect
from typing import Annotated, Any, Literal

from pydantic import Field

from backend.maintenance import apply as apply_mod
from backend.maintenance import mcp_guide
from backend.maintenance.progression import PROGRESSION
from backend.mcp_actions import Table, check
from backend.mcp_actions import choice as _choice

# The tables (what each action takes) and the helpers that need nothing from register() live
# in mcp_tables.py and mcp_helpers.py; they are imported back, the same objects under the same names.
from backend.maintenance.mcp_tables import (
    PRO_FIT_CALLS, HEAVY_CALLS, Measurement, Trigger, Rule, Restoration, Support, OlderThan, Shutdown,
    Resources, GET_KINDS, LIST_KINDS, POSITIONS, FITMENTS, ITEMS, FAILURE_MODES, FAILURE_REPORTS, PRODUCTS,
    TASKS, PROPOSALS, WORK_ORDERS, PACKAGES, MEASUREMENTS, SIGNALS, SIGNAL_DATA, LOCATIONS, PARTS,
    STRUCTURE_ACTIONS, RELIABILITY, POSITION_MODELS, TOPOLOGY, ITEM_CLASSES, MANUFACTURERS, ATTACHMENTS,
    RCM, WORKSPACE, WORK_MANAGEMENT_ACTIONS, TABLES,
)
from backend.maintenance.mcp_helpers import (
    _d, _tree_row, _not_found, _lean_rcm, _choice_words, _mode_clock, rcm_apply_interval,
)
from backend.maintenance.mcp_helpers import _LABELS, _CALCULATOR, _db_handle  # noqa: F401

TOOL_NAMES: list[str] = []
# The graph query actions: a narrower audience than the rest (graph_query_allowed).
GRAPH_TOOL_NAMES: list[str] = []
#: Actions that answer but aren't in the maintenance tool's listing (its action enum is at its cap, Dec 2026):
#: guide topic products names them, with their arguments.
GUIDE_ONLY = frozenset({"products.changes", "products.apply", "products.undo", "products.revise",
                        "products.follow_design"})
# The one tool's table, as the REST layer and guide(action=...) read it: {"maintenance": (selector, table)}.
TOOL_TABLES: dict = {}
# Each area function (maintenance positions.…, ...): (function, selector or None, table or None, read?).
AREAS: dict = {}
# Each area function's argument model (the SDK's, from its signature): what a call is validated against.
MODELS: dict = {}
# The call keys (maintenance_<area>.<action>, as before the one tool) that only read: an API token's read scope.
READ_KEYS: set = set()


def scope_of(key: str) -> str:
    """The API-token scope a maintenance call needs."""
    return "read" if key in READ_KEYS else "write"
# Each action tool's body (the argument check and the work, without the MCP
# server's gating, slots and usage log): what maintenance apply runs per operation.
BODIES: dict = {}
_ORIGINAL: dict = {}


def register() -> None:
    """Add the maintenance tools to the MCP server (idempotent)."""
    # Importing the server registers these tools itself when Maintenance is on,
    # so import it first: a nested register fills TOOL_NAMES and this one returns.
    from backend import mcp_server  # noqa: F401

    if TOOL_NAMES:
        return
    from mcp.server.mcpserver import Context, Image
    from mcp.server.mcpserver.exceptions import ToolError

    from backend import config
    from backend.maintenance import bom, forecast, importer, loop, rbd_derive, taxonomy
    from backend.maintenance import conditions as register_io
    from backend.maintenance import graph_cypher
    from backend.maintenance.access import allowed, graph_query_allowed
    from backend.maintenance.service import Invalid, Maintenance, NeedsChoice, NotFound, WorkManagementOff, summary
    from backend.maintenance.service import work_management_on
    from backend.mcp_server import _READ, _WRITE, _caller, _db, _reader, mcp
    from backend.maintenance.runtime import (document_link, get_store, ingest_document, link_payload, photo_links,
                                             remove_document, remove_photo, served_photo)
    from backend.maintenance.runtime import remove_function as remove_function_and_documents
    from backend.services import access as access_service
    from backend.services import time_zones

    def m_for(ctx: Context) -> Maintenance:
        user = _caller(ctx)
        if not allowed(user):
            raise ToolError("Reliafy Maintenance isn't available on your account yet.")
        # Inside a batch, every operation acts on the batch's Maintenance (the dry
        # pass's throwaway copy, then the live one).
        active = apply_mod.ACTIVE_M.get()
        if active is not None:
            return active
        return Maintenance(get_store(), user["uid"], user["uid"], time_zone=time_zones.of_owner(_db(), user["uid"]))

    def run(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except NotFound as err:
            raise ToolError(_not_found(err, getattr(fn, "__self__", None))) from None
        except NeedsChoice as err:
            # The choices in words, so an agent can ask the user and send the move again.
            failed = ToolError(f"{err} {_choice_words(err.choice)}")
            failed.choice = err.choice
            raise failed from None
        except Invalid as err:
            # The people's message, then the tool call that does it, when there is one.
            raise ToolError(" ".join(filter(None, [str(err), getattr(err, "agent", "")]))) from None

    def work_orders_gate() -> None:
        """Work management turned off (WORK_MANAGEMENT): its actions and reads refuse,
        saying so."""
        if not work_management_on():
            err = WorkManagementOff()
            raise ToolError(f"{err} {err.agent}")

    def tool(name, annotations, title, table: Table | None = None, selector: str = "action"):
        """Record one area of the maintenance tool: with a table, its actions
        (each call checked against its action's arguments) are maintenance
        actions '<area>.<action>'; without, the function is one action."""
        def decorator(fn):
            read = annotations is _READ
            if table is None:
                AREAS[name] = (fn, None, None, read)
                return fn

            @functools.wraps(fn)
            def checked(*args, **kwargs):
                check(selector, kwargs[selector], table,
                      {k: v for k, v in kwargs.items() if k != selector and not isinstance(v, Context)})
                return fn(*args, **kwargs)
            BODIES[name] = checked
            AREAS[name] = (checked, selector, table, read)
            return checked
        return decorator

    # Bytes kept outside the event log (a PDF's, a photo's) are deleted only on a
    # real run: a batch's dry pass changes the throwaway copy alone.
    def remove_photo_bytes(m, photo_id):
        if apply_mod.DRY.get():
            return (m.remove_photo(photo_id), {"removed": photo_id})[1]
        return remove_photo(m, photo_id)

    def remove_document_bytes(m, document_id):
        return m.remove_document(document_id) if apply_mod.DRY.get() else remove_document(m, document_id)

    def remove_function_bytes(m, function_id):
        return m.remove_function(function_id) if apply_mod.DRY.get() else remove_function_and_documents(m, function_id)

    def base_url(ctx: Context) -> str:
        return config.PUBLIC_BASE_URL or str(ctx.request_context.request.base_url).rstrip("/")

    def none_is_null(value):
        """'none' (or '') for an id that can be taken away: null."""
        return None if value in ("none", "") else value

    DateText = Annotated[str | None, Field(description=(
        "A date like 2026-10-13. Default: today (the workspace's, in its time zone)."))]
    Precision = Literal["exact", "month", "year", "estimated"]
    RoughDate = Annotated[str | None, Field(description=(
        "A date like 2026-10-13, or 2022-03 / 2022 when only the month or year is known "
        "(the precision follows). Default: today (the workspace's)."))]
    ItemDate = Annotated[dict[str, str] | None, Field(description=(
        "{date: '2022' | '2022-03' | '2022-03-15', precision?: exact|month|year|estimated (from the "
        "date's form if left out; estimated = a guess, e.g. 'about 6 months ago'), source?: where it "
        "came from, e.g. 'receipt', 'serial date code', \"owner's estimate\"}. Never invent a day: give "
        "'2022' with precision year rather than 2022-07-01."))]
    ReplacementCost = Annotated[dict[str, Any] | None, Field(description=(
        "{amount, currency?: 3-letter code (AUD), source?: e.g. 'supplier quote', as_of?: date of the "
        "price (default today)}."))]
    WholeNote = Annotated[str | None, Field(description="Replaces the WHOLE note. To add to it, use append_note.")]
    AppendNote = Annotated[str | None, Field(description=(
        "A line to add to the end of the notes, dated today; the rest is kept."))]

    # ---- reading ---------------------------------------------------------------------

    @tool("maintenance_overview", _READ, "Maintenance overview")
    def maintenance_overview(ctx: Context) -> dict[str, Any]:
        """The maintenance workspace at a glance: counts, the tree of positions (the functional
        hierarchy, each with what's fitted, its task count, next due date and open work orders, and
        status and inside: overdue, open work and alarms on it and everything below it),
        tasks due in the next 30 days, open work orders, critical_spares (critical spares below the
        minimum their position keeps on hand), time_zone (IANA name; null = UTC, unset) and today (the
        workspace's: a date left out anywhere defaults to it). Start here; use the ids with
        maintenance get.… and the other maintenance tools.

        The model in brief: a position is a functional location (SAP's FLOC): the slot, by what it
        does (Electrical > MCC-3 > Feeder 12). A location is a physical place (Site > Substation 2;
        Store A). The two are separate trees, so build each once: never copy one into the other; link
        them with a position's location_id. An item fitted to a position is where its position is and
        needs no placement. Tasks and work orders are on a position, an item or a location (subject).
        For how-tos (building the register, planning, running work, learning from failures, the data
        rules) read maintenance guide."""
        m = m_for(ctx)
        def read():
            # Work management off: no to-do list (what's due, late, open work orders).
            on = work_management_on()
            due, wos = (m.due_tasks(30), m.work_orders("open")) if on else ([], [])
            return {"summary": summary(m), "time_zone": m.time_zone, "today": m.today(), "tree": m.tree(),
                    "due": due, "open_work_orders": wos, "late": m.late_counts(wos, due),
                    "critical_spares": m.critical_spares_short()}
        return run(read)

    # "graph" is a topic only for the people who may run graph queries: listed
    # tools hide it from everyone else's schema (list_tools below), and the call
    # refuses it.
    Topic = Literal[(*mcp_guide.TOPICS, "graph")]  # type: ignore[valid-type]

    @tool("maintenance_guide", _READ, "How to use Reliafy Maintenance")
    def maintenance_guide(ctx: Context, topic: Annotated[Topic | None, Field(description=(
            "The how-to to read; leave it out for the list of topics."))] = None) -> dict[str, Any]:
        """Short how-tos for Reliafy Maintenance, one topic at a time, naming the tools and actions
        to use. Topics: model (the four structures: positions, locations, classes, connections, and the
        items moving through them), register (locations, positions, fitting items, the nameplate flow),
        plan (RCM or tasks directly; tasks on a position, an item or a location), run (generate and
        close work orders: failure modes, parts, labour, corrections), learn (class life data, fitting a
        class model, proposals the user accepts), decide (plan economics, generated RBDs, impact, spares
        cover), data (rough dates, placement, time zone, notes, dry runs, retire and restore, clearing),
        classes (position classes vs item classes, taxonomies, manufacturers), conditions (what things are
        exposed to, inherited), structure (parts made of parts: BOMs, indenture levels, where used), failures
        (failure reports: from a report to its closure), products (design trees and the items built from
        them), apply (many changes in one call: build a branch, bulk
        edit, delete with confirm, undo). Read the one you need before a task you haven't done here yet."""
        m_for(ctx)  # Maintenance is on for this account
        pages = dict(mcp_guide.TOPICS)
        if not work_management_on():
            pages.pop("run", None)
            pages["plan"] = (pages["plan"][0], pages["plan"][1] + mcp_guide.PLAN_WITHOUT_WORK_MANAGEMENT)
        if graph_query_allowed(_caller(ctx)):
            pages["graph"] = mcp_guide.GRAPH_TOPIC
        topics = {name: summary_ for name, (summary_, _) in pages.items()}
        if topic is None:
            return {"topics": topics}
        if topic == "run" and not work_management_on():
            work_orders_gate()
        if topic not in pages:
            raise ToolError(f"Unknown topic {topic!r}: the topics are {', '.join(pages)}.")
        return {"topic": topic, "guide": pages[topic][1], "topics": topics}

    @tool("maintenance_get", _READ, "Read one maintenance record", GET_KINDS, "kind")
    def maintenance_get(kind: _choice(GET_KINDS), ctx: Context,
                        id: Annotated[str | None, Field(description=(
                            "The record's id (for class_life_data and plan_economics: the position class's "
                            "name)."))] = None,
                        text: Annotated[str | None, Field(description=(
                            "manufacturer_match: the maker as written."))] = None,
                        interval: Annotated[float | None, Field(
                            description="plan_economics: a what-if interval.")] = None,
                        unit: Annotated[str | None, Field(description=(
                            "plan_economics: days, weeks, months or years, or the model's unit of use. "
                            "class_life_data: a counter's unit (hours, km) for lives by use."), max_length=40)]
                        = None,
                        horizon_years: float | None = None, discount_rate: float | None = None,
                        period: Literal["month", "quarter", "year"] | None = None,
                        periods: int | None = None,
                        service_level: Annotated[float | None, Field(description=(
                            "Chance of no stock-out for every spare (default: each part's own, else 0.95)."))]
                        = None,
                        lead_time_days: Annotated[float | None, Field(description=(
                            "A lead time for every spare (default: each part's own, else 30)."))] = None,
                        review_days: Annotated[float | None, Field(description=(
                            "How often stock is checked (default 0)."))] = None,
                        scope: Literal["below", "this"] | None = None,
                        position_id: Annotated[str | None, Field(description=(
                            "task_measurement: a position the task would move to. item_class with fleet: "
                            "one member, for its curves."))] = None,
                        fleet: Annotated[bool | None, Field(description=(
                            "item_class: true for the class's fleet (its positions, with risk now) in place of "
                            "the class record."))] = None,
                        missions: Annotated[bool | None, Field(description=(
                            "position: true for its missions (each RBD on it with its missions, and each "
                            "mission's own RBD, rbd.mission_rbd) in place of the position record."))] = None,
                        root: Annotated[str | None, Field(description=(
                            "operating_plan, operations, forecast, spares_year: the asset opened; nothing above it is used."))]
                        = None,
                        months: int | None = None, fleet_size: int | None = None,
                        whatif: Annotated[dict[str, Any] | None, Field(description=(
                            "forecast: supporting tasks changed for a what-if, {task_id: {drop: true} | "
                            "{interval: N}}; nothing is written."))] = None,
                        window: Annotated[dict[str, Any] | None, Field(description=(
                            "forecast: {value, unit: days|weeks|months|hours} in place of months; hours go on "
                            "dates by the position's duty or hours rate, else refused."))] = None,
                        start: Annotated[str | None, Field(description="forecast: the window's first day.")] = None,
                        plan_whatif: Annotated[dict[str, Any] | None, Field(description=(
                            "forecast: {plan, from?, position_id?}, unsaved."))] = None,
                        hours_per_day: float | None = None,
                        leave_out: Annotated[list[str] | None, Field(description=(
                            "spares_year, package_parts: task ids taken off their next visit."))] = None,
                        layers: Annotated[bool | None, Field(description=(
                            "package: true for its layered visits in place of the package record."))] = None,
                        light_task_id: str | None = None, deep_task_id: str | None = None
                        ) -> dict[str, Any]:
        """One maintenance record, or one answer about a record, by kind and id. Ids come from
        maintenance overview, maintenance list.… and the records themselves."""
        m = m_for(ctx)
        rid = id
        if kind == "rcm":
            from backend.maintenance import rcm_graph

            sheet = run(m.rcm_worksheet, rid, _d(scope, "below"))
            return _lean_rcm(rcm_graph.resolve(_db(), sheet, _reader(_caller(ctx)).read_owners, m=m))
        if kind == "failure_mode":
            from backend.maintenance import rcm_graph

            mode = run(m.failure_mode_rcm, rid)
            return _lean_rcm(rcm_graph.mode_status(_db(), mode, _reader(_caller(ctx)).read_owners, m=m))
        if kind == "photo_link":
            doc = photo_links().get(rid, org=m.org)
            if doc is None:
                raise ToolError("Photo link not found.")
            return photo_links().public(doc)
        if kind == "plan_economics":
            return run(loop.economics, m, rid, interval, unit or None, _d(horizon_years, 10),
                       _d(discount_rate, 0.07))
        if kind == "class_life_data":
            return run(m.class_life_data, rid, unit or None)
        if kind in ("class_forecast", "spares_plan"):
            def go():
                fc = forecast.class_forecast(m, rid, _d(period, "month"), _d(periods, 12), service_level,
                                             lead_time_days, review_days)
                return forecast.spares_plan(fc) if kind == "spares_plan" else forecast.without_plans(fc)
            return run(go)
        if kind == "manufacturer_match":
            return run(m.match_manufacturer, text)
        if kind == "document":
            return run(document_link, base_url(ctx), m, rid)
        if kind == "task_measurement":
            return run(m.task_measurement, rid, position_id)
        if kind == "position" and missions:
            from backend.services import rbd_missions

            reader = _reader(_caller(ctx))
            run(m._get, rid, "Position")
            return {"position_id": rid, "links": run(rbd_missions.position_missions, m, _db(), reader.read_owners,
                                                      reader.hidden, [rid])}
        if kind == "position":
            from backend.maintenance import position_models as pm

            reader = _reader(_caller(ctx))
            out = run(m.position, rid)
            out["ages"] = run(pm.ages_now, m, pm.fetcher(_db(), reader.read_owners, reader.hidden), rid)
            return out
        if kind == "package" and layers:
            from backend.maintenance import task_value as tv

            reader = _reader(_caller(ctx))
            return run(tv.layered, m, _db(), reader.read_owners, reader.hidden, rid, light_task_id, deep_task_id)
        if kind == "operating_plan":
            return run(m.operating_plan, rid, root)
        if kind == "operations":
            return run(m.operations, root, rid)
        if kind in ("spares_year", "package_parts"):
            from backend.maintenance import position_models as pm
            from backend.maintenance import spares_year

            reader = _reader(_caller(ctx))
            fetch = pm.fetcher(_db(), reader.read_owners, reader.hidden)
            if kind == "package_parts":
                return run(spares_year.package_parts, m, rid, fetch=fetch, leave_out=leave_out or (),
                           service_level=service_level)
            return run(spares_year.spares_year, m, run(spares_year.scope_of, m, rid, root, fleet_size,
                                                       hours_per_day), months=_d(months, 12),
                       service_level=service_level, lead_time_days=lead_time_days, review_days=review_days,
                       fetch=fetch, leave_out=leave_out or ())
        if kind == "forecast":
            from backend.maintenance import position_forecast
            from backend.maintenance import position_models as pm

            reader = _reader(_caller(ctx))
            fetch = pm.fetcher(_db(), reader.read_owners, reader.hidden)
            label = (m.s.node(m.org, str(rid)) or {}).get("label")
            if months is not None or whatif or window or start or plan_whatif or label in ("Task", "WorkPackage"):
                from backend.maintenance import forecast_lines

                of = {"Task": "task", "WorkPackage": "package"}.get(label, "position")
                return run(forecast_lines.node_forecast, m, fetch, of, rid, root, _d(months, 12), whatif, window,
                           start, plan_whatif)
            return run(position_forecast.position_forecast, m, rid, root, _d(period, "month"), _d(periods, 12),
                       fetch)
        if kind == "item_class" and fleet:
            from backend.maintenance import class_fleet

            reader = _reader(_caller(ctx))
            return run(class_fleet.fleet, m, _db(), reader.read_owners, reader.hidden, rid, position_id)
        read = {"position": m.position, "item": m.item, "work_order": m.work_order, "location": m.location,
                "part": m.part, "measurement_point": m.point, "item_class": m.item_class,
                "manufacturer": m.manufacturer, "task": m.explain_task, "class_life_data": m.class_life_data,
                "impact": m.impact, "conditions": m.conditions_of, "part_structure": m.part_structure,
                "where_used": m.where_used, "function": m.function, "package": m.package,
                "failure_report": m.failure_report, "product": m.product,
                "design_rollup": m.design_rollup, "support_fit": m.fit_support}[kind]
        return run(read, rid)

    @tool("maintenance_list", _READ, "List maintenance records", LIST_KINDS, "kind")
    def maintenance_list(kind: _choice(LIST_KINDS), ctx: Context,
                         status: Annotated[Literal["open", "planned", "in_progress", "waiting", "closed", "cancelled",
                                                   "pending", "accepted", "rejected", "superseded", "all", "active",
                                                   "paused", "retired", "reported", "investigating",
                                                   "corrective_action", "verifying"] | None,
                                           Field(description=(
                                               "work_orders: open (every one not done), planned, in_progress, "
                                               "waiting, closed or cancelled. proposals: pending (default), "
                                               "accepted, rejected, superseded or all. packages: active, paused, "
                                               "retired or all. failure_reports: open, one status, or all "
                                               "(default)."))] = None,
                         location_id: str | None = None,
                         item_class_id: Annotated[str | None, Field(description=(
                             "Only this item class or one inside it; 'none' for those with no class."))] = None,
                         manufacturer_id: Annotated[str | None, Field(description=(
                             "Only this manufacturer's; 'none' for those with no manufacturer linked."))] = None,
                         target_id: str | None = None, include_unlisted: bool | None = None,
                         format: Literal["tree", "json", "csv"] | None = None,
                         limit: Annotated[int | None, Field(ge=1, le=500)] = None,
                         since: Annotated[int | str | None, Field(description=(
                             "events: a seq to read on from. failure_reports: a date, reports that occurred on or "
                             "after it."))] = None,
                         type: Annotated[str | None, Field(description=(
                             "events: one event type. rcm_evidence: model, analysis, history, readings, "
                             "failure_report or degradation_model."))] = None,
                         position_id: Annotated[str | None, Field(description=(
                             "failure_reports: the position (with below, everything inside it). tree: a branch."))] = None,
                         below: Annotated[bool | None, Field(description=(
                             "failure_reports: include the positions inside position_id (default true)."))] = None,
                         item_id: str | None = None, consequence: str | None = None, failure_mode_id: str | None = None,
                         part_id: str | None = None,
                         until: Annotated[str | None, Field(description=(
                             "failure_reports: a date, reports that occurred on or before it."))] = None,
                         q: Annotated[str | None, Field(description="failure_reports: words to search for.")] = None,
                         sort: Literal["newest", "oldest", "status", "consequence", "position"] | None = None,
                         group_by: Literal["position", "part", "failure_mode"] | None = None,
                         rank_by: Literal["failures", "rate", "downtime", "cost"] | None = None,
                         window: Literal["12m", "all", "range"] | None = None,
                         offset: Annotated[int | None, Field(ge=0)] = None,
                         product_id: Annotated[str | None, Field(description=(
                             "A product's id (its design's top position); items_overview: 'none' for items of no "
                             "product."))] = None) -> dict[str, Any]:
        """Lists and reports across the maintenance workspace, by kind."""
        m = m_for(ctx)
        statuses = {"work_orders": ("open", "planned", "in_progress", "waiting", "closed", "cancelled"),
                    "proposals": ("pending", "accepted", "rejected", "superseded", "all"),
                    "packages": ("active", "paused", "retired", "all"),
                    "failure_reports": ("open", "reported", "investigating", "corrective_action", "verifying",
                                        "closed", "rejected", "no_fault_found", "all")}
        if status is not None and status not in statuses[kind]:
            raise ToolError(f"kind '{kind}' takes status {', '.join(statuses[kind])}.")
        if kind == "events":
            try:
                seq = None if since is None else int(since)
            except ValueError:
                raise ToolError("events: since is a seq (a whole number).") from None
            return {"events": run(m.s.events, m.org, _d(limit, 100), seq, type or None)}
        if kind == "failure_reports":
            return run(m.failure_reports, position_id, _d(below, True), location_id, item_id, status, consequence,
                       failure_mode_id, part_id, since, until, q, _d(sort, "newest"), _d(limit, 100), _d(offset, 0))
        if kind == "fracas":
            from backend.maintenance import failure_ranking

            return run(failure_ranking.failure_ranking, m, position_id, _d(group_by, "position"),
                       _d(rank_by, "failures"), window, since, until)
        if kind == "rcm_evidence":
            from backend.maintenance import rcm_evidence

            reader = _reader(_caller(ctx))
            return run(rcm_evidence.candidates, m, _db(), reader.read_owners, reader.hidden, position_id,
                       failure_mode_id, q or "", type or None, _d(limit, 100))
        if kind == "products":
            return run(m.products)
        if kind == "product_items":
            return run(m.product_items, product_id)
        if kind == "items_overview":
            return run(m.items_overview, product_id, item_class_id, q, _d(limit, 100), _d(offset, 0))
        if kind == "rcm_gaps":
            from backend.maintenance import rcm_graph

            sheet = run(m.rcm_worksheet, target_id, "below") if target_id else run(m.rcm_all)
            return rcm_graph.gaps(rcm_graph.resolve(_db(), sheet, _reader(_caller(ctx)).read_owners))
        if kind == "work_orders":
            work_orders_gate()
            return {"work_orders": run(m.work_orders, status, location_id)}
        if kind == "packages":
            return run(m.packages, status)
        if kind == "items":
            return {"items": run(m.items, item_class_id, manufacturer_id)}
        if kind == "parts":
            return {"parts": run(m.parts, item_class_id, manufacturer_id)}
        if kind == "locations":
            return {"tree": run(m.location_tree, product_id)}
        if kind == "places":
            found = run(m.places)
            # Counts only: the app's filter needs the ids, an agent can find them by name.
            found["not_placed"].pop("position_ids", None)
            return found
        if kind == "position_classes":
            return {"classes": run(m.position_classes)}
        if kind == "tree":
            from backend.maintenance import hierarchy
            from backend.mcp_server import DATA_NOTICE

            data = run(hierarchy.export, m, position_id or None)
            if format == "csv":
                return {"data_notice": DATA_NOTICE, "csv": hierarchy.to_csv(data).decode("utf-8-sig"),
                        "counts": data["counts"]}
            return {"data_notice": DATA_NOTICE, **data}
        if kind == "item_classes":
            if format in (None, "tree"):
                return run(m.item_class_tree)
            return run(lambda: taxonomy.export_json(m) if format == "json" else {"csv": taxonomy.export_csv(m)})
        if kind == "manufacturers":
            return {"manufacturers": run(m.manufacturers)}
        if kind == "conditions":
            if format in (None, "tree"):
                return run(m.condition_tree)
            return run(lambda: register_io.export_json(m) if format == "json" else {"csv": register_io.export_csv(m)})
        if kind == "photos":
            return run(lambda: {"target": target_id, "photos": (m.photo_target(target_id), m.photos_of(target_id))[1]})
        if kind == "proposals":
            status_ = _d(status, "pending")
            return {"proposals": run(m.proposals, None if status_ == "all" else status_)}
        return run(m.spares_cover, bool(include_unlisted))

    @tool("maintenance_view_photo", _READ, "Look at a maintenance photo")
    def maintenance_view_photo(photo_id: str, ctx: Context, size: Literal["full", "thumb"] = "full") -> Image:
        """The photo itself, to look at: read a nameplate (make, model, serial, ratings; then
        maintenance items.update / set_attributes) or check a condition. 'full' is up to 1600 px;
        'thumb' 400 px. Photo ids: maintenance list.photos, or maintenance get.photo_link."""
        m = m_for(ctx)
        run(m.photo, photo_id)
        data = served_photo(m, photo_id, size)
        if data is None:
            raise ToolError("That photo was removed, or its file is missing.")
        return Image(data=data, format="jpeg")

    # ---- graph queries in Cypher (#423): only for graph_query_allowed -------------------

    def graph_tool(name: str, title: str):
        GRAPH_TOOL_NAMES.append(name[len("maintenance_"):])
        return tool(name, _READ, title)

    def graph_caller(ctx: Context, name: str) -> tuple[dict, list[str]]:
        """The caller, and the workspaces they may read (their own, their teams'),
        or the same refusal as a tool that isn't there."""
        user = _caller(ctx)
        if not graph_query_allowed(user):
            raise ToolError(f"Unknown action: {name[len('maintenance_'):]}")
        teams = access_service.user_teams(_db(), user["uid"])
        return user, [user["uid"], *(access_service.team_principal(t["_id"]) for t in teams)]

    def graph_run(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except graph_cypher.GraphQueryError as err:
            raise ToolError(str(err)) from None

    @graph_tool("maintenance_graph_schema", "The maintenance graph's schema, for Cypher")
    def maintenance_graph_schema(ctx: Context) -> dict[str, Any]:
        """The maintenance graph as maintenance graph_query sees it, for this workspace: each node label
        with its count and property keys (type, how many have it), each relationship type with its
        count and the labels it connects, the conventions (dates are ISO text, open statuses, retired
        flags, how the structures link), worked example queries that run as they are, the limits, and
        how current the copy is. Read it before writing a query."""
        user, readable = graph_caller(ctx, "maintenance_graph_schema")
        return graph_run(graph_cypher.graph_schema, get_store(), user["uid"], readable)

    @graph_tool("maintenance_graph_query", "Query the maintenance graph in Cypher")
    def maintenance_graph_query(
            cypher: Annotated[str, Field(description=(
                "One read-only Cypher statement. Match on {ns: $ns, org: $org} (passed for you). No CREATE, "
                "MERGE, SET, DELETE, REMOVE, CALL, procedures or plugin functions."))],
            ctx: Context,
            params: Annotated[dict[str, Any] | None, Field(description=(
                "Values for the query's other $parameters, e.g. {\"id\": \"...\"}. Not org or ns."))] = None,
            limit: Annotated[int | None, Field(ge=1, le=graph_cypher.HARD_MAX_ROWS, description=(
                "Most rows to return (default 1000, at most 5000)."))] = None,
            include_props: Annotated[bool | None, Field(description=(
                "Also give each node's whole stored record (nested values: checklists, stock moves, "
                "nameplates) as props."))] = None) -> dict[str, Any]:
        """Your own read-only Cypher on this workspace's maintenance graph (a copy in Neo4j kept up
        to date in the background), for questions the other tools don't answer in one call: what's
        downstream of a position, items of a class fitted in an area, open work with no redundancy,
        failures by class, spares short. Read maintenance graph_schema first (labels, relationships,
        worked examples) and maintenance guide topic graph. Returns columns and rows (nodes as label,
        id and plain properties; dates as ISO text), truncated with a note past the limits, and
        freshness: how current the copy is."""
        user, readable = graph_caller(ctx, "maintenance_graph_query")
        return graph_run(graph_cypher.run_query, get_store(), user["uid"], cypher, params, limit,
                         bool(include_props), readable)

    # ---- building the plant --------------------------------------------------------------

    @tool("maintenance_positions", _WRITE, "Create and change positions", POSITIONS)
    def maintenance_positions(action: _choice(POSITIONS), ctx: Context, position_id: str | None = None,
                              name: str | None = None,
                              parent_id: Annotated[str | None, Field(description=(
                                  "create / update / copy: the position (or, for create, the item) it goes "
                                  "inside. copy: default beside the original."))] = None,
                              tag: str | None = None, position_class: str | None = None,
                              description: str | None = None, operating_context: str | None = None,
                              pattern: Annotated[str | None, Field(description=(
                                  "add_many: the names, {n} the number ('Motor {n}')."))] = None,
                              count: Annotated[int | None, Field(ge=1, le=100, description=(
                                  "add_many: how many."))] = None,
                              tag_pattern: Annotated[str | None, Field(description=(
                                  "add_many: their tags, {n} the number ('M{n}')."))] = None,
                              location_id: str | None = None, move_to_top_level: bool | None = None,
                              clear_location: bool | None = None,
                              reason: str | None = None, cascade: bool | None = None,
                              dry_run: bool | None = None,
                              until: Annotated[str | None, Field(description=(
                                  "out_of_service: the return date (none: open-ended). update with "
                                  "end_operating_plan: the day it stops."))] = None,
                              start: Annotated[str | None, Field(description=(
                                  "out_of_service: the first day out (default today). add_many: the first "
                                  "number (default 1)."))] = None,
                              event_type: str | None = None, note: str | None = None,
                              on: Annotated[str | None, Field(description=(
                                  "log_event: the day it happened (default today)."))] = None,
                              operating_plan: Annotated[dict[str, Any] | None, Field(description=(
                                  "update: how it runs from a date: {plan: {background: {kind: continuous | "
                                  "shifts | roster | rate | runs, ...}, specific?: [{runs: [[on, off], ...]}]}, "
                                  "name?, time_zone?, from?, notes?}; guide topic operating_plan."))] = None,
                              never_fails: bool | None = None,
                              end_operating_plan: Annotated[bool | None, Field(description=(
                                  "update: stop its own operating plan from until (default today)."))] = None
                              ) -> dict[str, Any]:
        """Positions: the functional tree (functional locations, SAP's FLOC): the slot, by what it does.
        Items are fitted to them; tasks, failure modes, parts lists and life data belong to them."""
        m = m_for(ctx)
        if action == "create":
            return run(lambda: m.position(m.create_position(name, tag or "", parent_id, position_class or "",
                                                            description or "", location_id,
                                                            operating_context or "")["id"]))
        if action == "update":
            changes = {k: v for k, v in (("name", name), ("tag", tag), ("position_class", position_class),
                                         ("description", description), ("operating_context", operating_context))
                       if v is not None}
            if parent_id or move_to_top_level:
                changes["parent_id"] = None if move_to_top_level else parent_id
            if location_id or clear_location:
                changes["location_id"] = None if clear_location else location_id

            def update():
                if never_fails is not None:
                    if changes:
                        m.update_position(position_id, **changes)
                    from backend.maintenance import position_models as pm

                    return pm.set_never_fails(m, _db(), position_id, never_fails)
                if operating_plan is not None or end_operating_plan:
                    if changes:
                        m.update_position(position_id, **changes)
                    if end_operating_plan:
                        return m.end_operating_plan(position_id, until)
                    given = dict(operating_plan)
                    return m.set_operating_plan(position_id, given.get("plan"), given.get("name") or "",
                                                given.get("time_zone"), given.get("from"), given.get("notes") or "")
                m.update_position(position_id, **changes)
                return m.position(position_id)
            return run(update)
        if action == "copy":
            return run(m.copy_position, position_id, name, parent_id, None, bool(move_to_top_level))
        if action == "add_many":
            return run(m.add_several_positions, parent_id, pattern, count, start or 1, position_class or "",
                       tag_pattern or "", _d(dry_run, True))
        if action == "retire":
            return run(m.retire_position, position_id, reason or "", bool(cascade), bool(dry_run))
        if action == "restore":
            return run(m.restore_position, position_id, bool(cascade))
        if action == "out_of_service":
            return run(m.take_out_of_service, position_id, reason, until, start)
        if action == "in_service":
            return run(m.return_to_service, position_id)
        if action == "log_event":
            return run(m.log_position_event, position_id, event_type, note or "", on)
        return run(m.adopt_placements, _d(dry_run, True))

    @tool("maintenance_fitments", _WRITE, "Fit, remove and correct items in positions", FITMENTS)
    def maintenance_fitments(action: _choice(FITMENTS), ctx: Context, position_id: str | None = None,
                             item_id: str | None = None, item_name: str | None = None, serial: str | None = None,
                             part_number: str | None = None, manufacturer: str | None = None,
                             model: str | None = None, part_id: str | None = None, on: RoughDate = None,
                             start: RoughDate = None, end: RoughDate = None,
                             from_precision: Precision | None = None, to_precision: Precision | None = None,
                             reason: Annotated[str | None, Field(description=(
                                 "remove / add_past: planned, failure or other. void: why it was a "
                                 "mistake."))] = None,
                             failure_mode_id: str | None = None,
                             failure_mode_text: Annotated[str | None, Field(description=(
                                 "How it failed, in words: the position's mode of that name, else a new "
                                 "ad-hoc one."))] = None,
                             fitment_id: str | None = None, note: str | None = None,
                             root_id: Annotated[str | None, Field(description=(
                                 "fit_empty: the built item's top position, a position or a place."))] = None,
                             leaves_only: bool | None = None,
                             name_from: Literal["position", "class"] | None = None,
                             dry_run: bool | None = None,
                             date_unknown: Annotated[bool | None, Field(description=(
                                 "fit: true when when it went in isn't known (instead of on): its age "
                                 "counts from today as the least it can be, and results say so."))] = None,
                             ) -> dict[str, Any]:
        """Fitments: an item in a position from one date to another, and how it ended. They are the
        history every non-repairable model is fitted to, so name a failure mode whenever an item failed:
        recording a failure as planned corrupts the life data. Replacing an item as part of work goes
        through maintenance work_orders.close (a replace action), not here. Example, a pump fitted
        sometime in 2022: {action: 'fit', position_id: '<id>', item_name: 'Pool pump', manufacturer:
        'Astral', serial: 'AX-1', on: '2022'}."""
        m = m_for(ctx)
        if action == "fit":
            new_item = {"name": item_name, "serial": serial or "", "part_number": part_number or "",
                        "manufacturer": manufacturer or "", "model": model or "",
                        "part_id": part_id} if item_name or part_id else None
            return run(m.fit, position_id, item_id, new_item, on, from_precision, bool(date_unknown), True)
        if action == "fit_empty":
            return run(m.fit_every_empty, root_id, on, from_precision, bool(leaves_only), name_from or "position",
                       _d(dry_run, True))
        if action == "remove":
            return run(m.remove, position_id, on, reason, failure_mode_id, failure_mode_text, to_precision)
        if action == "move":
            return run(m.move_item, item_id, position_id, on)
        if action == "add_past":
            new_item = {"name": item_name, "serial": serial or "", "part_number": part_number or "",
                        "manufacturer": manufacturer or "", "model": model or ""} if item_name else None
            return run(m.add_past_fitment, position_id, start, end, reason, item_id, new_item,
                       failure_mode_id, failure_mode_text, from_precision, to_precision, note or "")
        if action == "void":
            return run(lambda: (m.void_fitment(fitment_id, reason or ""), {"voided": fitment_id})[1])
        return run(m.correct_fitment, fitment_id, start, end, from_precision, to_precision)

    @tool("maintenance_items", _WRITE, "Change items' details", ITEMS)
    def maintenance_items(action: _choice(ITEMS), ctx: Context, item_id: str | None = None,
                          name: str | None = None, serial: str | None = None, part_number: str | None = None,
                          manufacturer: str | None = None, model: str | None = None,
                          notes: WholeNote = None, append_note: AppendNote = None,
                          nameplate: Annotated[dict[str, str] | None, Field(description=(
                              "Other fields from the nameplate, as label: value (e.g. {'Capacity': '315 L', "
                              "'Element': '3.6 kW', 'Year': '2019'}). Merged into what's there; a value of '' "
                              "removes that field."))] = None,
                          purchase_date: ItemDate = None, in_service_date: ItemDate = None,
                          manufacture_date: ItemDate = None, replacement_cost: ReplacementCost = None,
                          warranty: Annotated[dict[str, Any] | None, Field(description=(
                              "{ends_on: date, terms?: text, coverage?: what it covers, registration_required?: "
                              "bool, registered?: bool, register_by?: date}. Replaces the whole warranty."))] = None,
                          clear: Annotated[list[Literal["purchase_date", "in_service_date", "manufacture_date",
                                                        "replacement_cost", "warranty"]] | None,
                                           Field(description="Details to remove.")] = None,
                          location_id: str | None = None, on: DateText = None,
                          part_id: Annotated[str | None, Field(description=(
                              "The catalogue part (make and model); 'none' unlinks it."))] = None,
                          values: Annotated[dict[str, Any] | None, Field(description=(
                              "{attribute name: value}, e.g. {'Flow': 45, 'Head': '32 m', 'Shaft seal': "
                              "'mechanical seal'}. Numbers in the attribute's unit (convert first); '' or "
                              "null clears one."))] = None,
                          reason: str | None = None,
                          until: Annotated[str | None, Field(description=(
                              "out_of_service: the return date (none: open-ended)."))] = None,
                          start: Annotated[str | None, Field(description=(
                              "out_of_service: the first day out (default today)."))] = None) -> dict[str, Any]:
        """Items: the physical, serial-numbered things. Their details, nameplate, dates, warranty and
        attributes, which catalogue part (make and model) they are, and where an unfitted one is. To
        fit, remove or move one: maintenance fitments.… The nameplate flow is in maintenance guide topic
        register. Say what you read from a plate and what you couldn't."""
        m = m_for(ctx)
        if action == "create":
            def go():
                details = {k: v for k, v in (("purchase_date", purchase_date), ("in_service_date", in_service_date),
                                             ("manufacture_date", manufacture_date),
                                             ("replacement_cost", replacement_cost), ("warranty", warranty))
                           if v is not None}
                made = m.create_item(name, serial or "", part_number or "", manufacturer or "", notes or "",
                                     model or "", nameplate, none_is_null(part_id), **details)
                if location_id:
                    m.place_item(made["id"], location_id, on)
                return m.item(made["id"])
            return run(go)
        if action == "retire":
            return run(m.retire_item, item_id, reason or "")
        if action == "restore":
            return run(m.restore_item, item_id)
        if action == "out_of_service":
            return run(m.take_out_of_service, item_id, reason, until, start)
        if action == "in_service":
            return run(m.return_to_service, item_id)
        if action == "update":
            details = {k: v for k, v in (("purchase_date", purchase_date), ("in_service_date", in_service_date),
                                         ("manufacture_date", manufacture_date),
                                         ("replacement_cost", replacement_cost), ("warranty", warranty))
                       if v is not None}
            details |= {k: None for k in clear or []}
            return run(m.update_item, item_id, nameplate, append_note,
                       **{k: v for k, v in (("name", name), ("serial", serial), ("part_number", part_number),
                                            ("manufacturer", manufacturer), ("model", model), ("notes", notes))
                          if v is not None}, **details)
        if action == "place":
            return run(m.place_item, item_id, location_id, on)
        if action == "set_part":
            return run(m.set_item_part, item_id, none_is_null(part_id))
        return run(m.set_item_attributes, item_id, values)

    @tool("maintenance_failure_modes", _WRITE, "Add and edit failure modes and a position's RCM", FAILURE_MODES)
    def maintenance_failure_modes(action: _choice(FAILURE_MODES), ctx: Context, position_id: str | None = None,
                                  failure_mode_id: str | None = None, into_failure_mode_id: str | None = None,
                                  text: str | None = None, function: str | None = None, failure: str | None = None,
                                  consequence: Annotated[str | None, Field(description=(
                                      "decide: safety, environmental, operational or non_operational (for a "
                                      "hidden failure, what the multiple failure would do). 'hidden' is a "
                                      "deprecated alias for hidden: true."))] = None,
                                  hidden: Annotated[bool | None, Field(description=(
                                      "decide: true when the loss of function wouldn't be evident to the crew "
                                      "in normal operation, false when it would."))] = None,
                                  effects: str | None = None,
                                  notes: str | None = None, function_id: str | None = None,
                                  functional_failure_id: str | None = None, standard: str | None = None,
                                  standard_basis: Annotated[str | None, Field(description=(
                                      "Deprecated: write the working in notes; this is added to them."))] = None,
                                  decision: Annotated[dict[str, Any] | None, Field(description=(
                                      "decide: {outcome, rtf_basis, task, interval, interval_unit, on_found, "
                                      "evidence}; a combination of tasks: outcomes [{outcome, task, interval, "
                                      "interval_unit, task_id?, evidence?, on_found?}, ...] instead of outcome, "
                                      "task and interval (a member's evidence, else the decision's, is checked "
                                      "for it). on_found: what's done when an on_condition or failure_finding "
                                      "check finds it ('Replace the bearing'; left out: kept). restoration (a "
                                      "fixed_interval decision or member): what its task leaves the item as, "
                                      "as tasks.update's. notes: deprecated, "
                                      "added to the mode's notes and rationale (one place: update notes)."))] = None,
                                  cause_id: str | None = None, task_id: str | None = None,
                                  name: str | None = None, interval: float | None = None,
                                  unit: str | None = None, outcome: str | None = None,
                                  instructions: str | None = None, standard_id: str | None = None,
                                  standard_ids: list[str] | None = None, parameter: str | None = None,
                                  comparator: str | None = None, value: float | str | None = None,
                                  when: str | None = None, source: str | None = None,
                                  standards: list[dict[str, Any]] | None = None,
                                  dry_run: bool | None = None, parent_id: str | None = None,
                                  ids: list[str] | None = None,
                                  measurement: Measurement = None,
                                  cascade: Annotated[bool | None, Field(description=(
                                      "remove_* and retire: everything under it goes too (undo_delete brings "
                                      "it back); dry_run then only counts."))] = None,
                                  deleted_id: str | None = None,
                                  severity: int | None = None, occurrence: int | None = None,
                                  detection: int | None = None, cause: str | None = None,
                                  effect_local: str | None = None, effect_next: str | None = None,
                                  detection_method: str | None = None,
                                  recommended_action: Annotated[str | None, Field(description=(
                                      "score: the recommended action (the record's 'action' field)."))] = None,
                                  action_owner: str | None = None,
                                  action_due: Annotated[str | None, Field(description="score: a date, YYYY-MM-DD.")] = None,
                                  start: Annotated[str | None, Field(
                                      description="add_task: the date it first falls due, YYYY-MM-DD.")] = None,
                                  action_status: Literal["open", "in_progress", "done"] | None = None,
                                  failure_rate: float | None = None, time_unit: str | None = None,
                                  rate_source: Literal["entered", "model", "data"] | None = None,
                                  mode_ratio: float | None = None, loss_probability: float | None = None,
                                  operating_time: float | None = None,
                                  severity_class: Literal["I", "II", "III", "IV"] | None = None,
                                  failure_cost: Annotated[float | None, Field(ge=0, description=(
                                      "update: what one failure costs to put right."))] = None,
                                  downtime_hours: Annotated[float | None, Field(ge=0, description=(
                                      "update: hours out of use per failure."))] = None,
                                  downtime_rate: Annotated[float | None, Field(ge=0, description=(
                                      "update: what an hour out of use costs."))] = None,
                                  clear: Annotated[list[str] | None, Field(description=(
                                      "score: FME(C)A fields to unset (severity, cause, action...); update: "
                                      "failure_cost, downtime_hours, downtime_rate."))] = None
                                  ) -> dict[str, Any]:
        """Failure modes and a position's RCM: functions › performance standards › functional failures (each
        breaching one standard, or the whole function) › failure modes, each with its decision. Read it with
        maintenance get.rcm (one mode: kind failure_mode; what's missing: maintenance list.rcm_gaps);
        the workflow: maintenance guide topic plan. Failures and tasks name modes by id."""
        m = m_for(ctx)
        if action == "add":
            return run(m.add_failure_mode, position_id, text, function or "", failure or "", consequence or "",
                       functional_failure_id, function_id)
        if action == "update":
            from backend.maintenance import failure_costs

            costs = {k: v for k, v in (("failure_cost", failure_cost), ("downtime_hours", downtime_hours),
                                       ("downtime_rate", downtime_rate)) if v is not None}
            costs.update({k: None for k in clear or [] if k in failure_costs.FIELDS})

            def go():
                words = (text, function, failure, consequence, effects, notes)
                out = m.update_failure_mode(failure_mode_id, *words) if any(w is not None for w in words) or not costs \
                    else m._mode_view(m._get(failure_mode_id, "FailureMode"))
                if costs:
                    out = {**out, "costs": m.set_mode_costs(failure_mode_id, **costs)}
                return out
            return run(go)
        if action == "score":
            from backend.maintenance import fmea

            given = {"severity": severity, "occurrence": occurrence, "detection": detection, "cause": cause,
                     "effect_local": effect_local, "effect_next": effect_next, "detection_method": detection_method,
                     "action": recommended_action, "action_owner": action_owner, "action_due": action_due,
                     "action_status": action_status, "failure_rate": failure_rate, "time_unit": time_unit,
                     "rate_source": rate_source, "mode_ratio": mode_ratio, "loss_probability": loss_probability,
                     "operating_time": operating_time, "severity_class": severity_class}
            changes = {k: v for k, v in given.items() if v is not None}
            # The end effect is the RCM's effects: the same field, so one edit shows on both tabs.
            if effects is not None:
                changes["effects"] = effects
            for name in clear or []:
                key = {"recommended_action": "action"}.get(name, name)
                if key == "effects":
                    changes["effects"] = ""
                elif key not in fmea.FIELDS:
                    raise ToolError(f"clear names FME(C)A fields to unset; '{name}' isn't one "
                                    f"({', '.join(fmea.FIELDS)}).")
                else:
                    changes[key] = None

            def go():
                if "effects" in changes:
                    m.update_failure_mode(failure_mode_id, effects=changes.pop("effects"))
                return m.score_failure_mode(failure_mode_id, changes)
            return run(go)
        if action == "decide":
            user = _caller(ctx)
            reader = _reader(user)

            def go():
                if decision:
                    from backend.maintenance import rcm_graph

                    old = m.rcm_mode(failure_mode_id).get("decision")
                    access_service.check_references(_db(), reader, rcm_graph.evidence_refs(decision),
                                                    keep=rcm_graph.evidence_refs(old))
                return m.decide_failure_mode(failure_mode_id, consequence if consequence is not None else ...,
                                             decision if decision is not None else ..., task_id=task_id,
                                             hidden=hidden if hidden is not None else ...)
            try:
                mode = run(go)
            except access_service.UnreadableReference as err:
                raise ToolError(str(err)) from None
            from backend.maintenance import rcm_graph

            # The mode's read carries any advice to relay (rcm_decisions.advice).
            return rcm_graph.mode_status(_db(), mode, reader.read_owners, m=m)
        if action == "add_task":
            return run(m.add_mode_task, failure_mode_id, name, interval, _d(unit, "months"), outcome,
                       instructions or "", start=start)
        if action == "assign":
            return run(m.assign_failure_mode, failure_mode_id, functional_failure_id, function_id)
        if action == "retire":
            return run(m.retire_failure_mode, failure_mode_id, bool(cascade), bool(dry_run))
        if action == "restore":
            return run(m.restore_failure_mode, failure_mode_id)
        if action == "undo_delete":
            return run(m.restore_rcm, deleted_id)
        if action == "add_function":
            return run(m.add_function, position_id, text, standard or "", standard_basis=standard_basis or "",
                       notes=notes)
        if action == "update_function":
            return run(m.update_function, function_id, text, standard, standard_basis, notes=notes)
        if action == "remove_function":
            if cascade or dry_run:
                return run(m.remove_function, function_id, bool(cascade), bool(dry_run))
            return run(remove_function_bytes, m, function_id)
        if action == "add_functional_failure":
            return run(m.add_functional_failure, function_id, text, standard_id, notes=notes)
        if action == "update_functional_failure":
            return run(m.update_functional_failure, functional_failure_id, text,
                       none_is_null(standard_id) if standard_id is not None else ..., notes=notes)
        if action == "add_standard":
            return run(m.add_standard, function_id, text, parameter, comparator, value, unit, when, source,
                       notes=notes)
        if action == "update_standard":
            return run(m.update_standard, standard_id, text, parameter, comparator, value, unit, when, source,
                       notes=notes)
        if action == "remove_standard":
            return run(m.remove_standard, standard_id, bool(cascade), bool(dry_run))
        if action == "reorder_standards":
            return run(m.reorder_standards, function_id, standard_ids)
        if action == "move_standard":
            return run(m.move_standard, standard_id, function_id, ids)
        if action == "split_standard":
            return run(m.split_standard, function_id, standards, _d(dry_run, True))
        if action == "remove_functional_failure":
            return run(m.remove_functional_failure, functional_failure_id, bool(cascade), bool(dry_run))
        if action == "link_cause":
            return run(m.link_cause, functional_failure_id, cause_id)
        if action == "unlink_cause":
            return run(m.unlink_cause, functional_failure_id, cause_id)
        if action == "move":
            return run(m.move_failure_mode, failure_mode_id, position_id, functional_failure_id, function_id,
                       measurement)
        if action == "move_function":
            return run(m.move_function, function_id, position_id, measurement)
        if action == "move_functional_failure":
            return run(m.move_functional_failure, functional_failure_id, function_id, none_is_null(standard_id),
                       measurement)
        if action == "reorder":
            return run(m.reorder_rcm, parent_id, ids)
        return run(m.merge_failure_mode, failure_mode_id, into_failure_mode_id)

    Outcome = Literal["fixed_interval", "failure_finding", "on_condition"]

    @tool("maintenance_tasks", _WRITE, "Create and change scheduled tasks", TASKS)
    def maintenance_tasks(action: _choice(TASKS), ctx: Context, task_id: str | None = None,
                          name: str | None = None, interval: float | None = None, unit: str | None = None,
                          position_id: str | None = None, item_id: str | None = None,
                          location_id: str | None = None, outcome: Outcome | None = None,
                          clear_outcome: bool | None = None, also_interval: float | None = None,
                          also_unit: str | None = None, point_id: str | None = None,
                          instructions: str | None = None, checklist: list[str] | None = None,
                          source: Literal["manual", "oem", "statutory", "other"] | None = None,
                          reference: str | None = None, failure_mode_id: str | None = None,
                          failure_mode_ids: list[str] | None = None,
                          unlink_failure_mode: bool | None = None, last_done: DateText = None,
                          trade: str | None = None, while_stored: Literal["run", "pause"] | None = None,
                          include_positions: bool | None = None,
                          on: Annotated[str | None, Field(description=(
                              "set_last_done: a date like 2026-10-13, or 'none' to clear it."))] = None,
                          reason: str | None = None, measurement: Measurement = None,
                          last_done_reading: float | None = None, trigger: Trigger = None,
                          clear_trigger: bool | None = None, resources: Resources = None,
                          cost: Annotated[float | None, Field(description=(
                              "update: what the task costs each time it's done (typed), e.g. 180."))] = None,
                          clear_cost: bool | None = None, restoration: Restoration = None,
                          visit_cost: Annotated[float | None, Field(ge=-1, description=(
                              "update: a task in no package, its call-out and setup each time; -1 clears it."))] = None,
                          basis: Annotated[Literal["calendar", "operating"] | None, Field(description=(
                              "update: operating counts its interval in running hours (an RBD puts it on "
                              "the calendar through the block's duty); calendar (default)."))] = None,
                          older_than: OlderThan = None, support: Support = None,
                          on_replace: Annotated[Literal["restart", "keep", ""] | None, Field(description=(
                              "update: when the item is replaced, restart the schedule (from the fitting) or "
                              "keep it; '' goes back to the default."))] = None,
                          trade_rates: Annotated[dict[str, float | None] | None, Field(description=(
                              "set_resources: hourly rates by trade, e.g. {'Fitter': 95}; null clears "
                              "one."))] = None,
                          start: Annotated[str | None, Field(description=(
                              "create/update: the date it (next) falls due, e.g. 2027-10-01; then every "
                              "interval. Default one interval from today; '' clears."))] = None,
                          rule: Rule = None,
                          season: Annotated[dict[str, Any] | None, Field(description=(
                              "update: the months a calendar task is done in, {months: [10, 11, 12, 1, 2, 3]} or "
                              "{start: 'MM-DD', end: 'MM-DD'}; {} clears."))] = None,
                          excluding: Annotated[list[Any] | None, Field(description=(
                              "update: dates it isn't done on, '2026-12-25' or ['2026-12-24', '2027-01-02'] "
                              "ranges; [] clears."))] = None) -> dict[str, Any]:
        """Scheduled tasks: they fall due and raise work orders (maintenance work_orders.generate). A task
        is on a position (the job; it counts again from each new item fitted), an item (follows the serial
        number, into a store too) or a location (a round). A task from an RCM decision comes with
        maintenance failure_modes.decide. Example: {action: 'create', position_id: '<id>', name: 'Grease bearings',
        interval: 500, unit: 'hours', also_interval: 6, also_unit: 'months', source: 'oem', reference:
        'Manual 7.2'}."""
        m = m_for(ctx)
        if action == "create":
            return run(m.create_task, position_id, name, interval, _d(unit, "months"), outcome, also_interval,
                       also_unit, point_id, instructions or "", checklist, _d(source, "manual"), reference or "",
                       failure_mode_id, last_done, trade or "", item_id=item_id, location_id=location_id,
                       while_stored=while_stored, include_positions=include_positions,
                       failure_mode_ids=failure_mode_ids, trigger=trigger, start=start, rule=rule)
        if action == "update":
            mode = "" if unlink_failure_mode else failure_mode_id

            def update():
                view = m.update_task(task_id, name, interval, unit, also_interval, also_unit, point_id,
                                     instructions, checklist, mode, source, reference,
                                     None if clear_outcome else outcome if outcome is not None else ..., trade,
                                     while_stored, include_positions, last_done_reading,
                                     None if clear_trigger else trigger if trigger is not None else ..., start=start,
                                     rule=... if rule is None else rule)
                if season is not None or excluding is not None:
                    view = m.set_task_season(task_id, ... if season is None else season,
                                             ... if excluding is None else excluding)
                if clear_cost or cost is not None:
                    view = m.set_task_cost(task_id, None if clear_cost else cost)
                if visit_cost is not None:
                    view = m.set_task_visit_cost(task_id, None if visit_cost < 0 else visit_cost)
                if restoration is not None:
                    given = dict(restoration)
                    view = m.set_task_restoration(task_id, given, failure_mode_id=given.pop("failure_mode_id", None))
                if basis is not None:
                    view = m.set_task_basis(task_id, basis)
                if older_than is not None:
                    view = m.set_task_older_than(task_id, older_than)
                if support is not None:
                    view = m.set_task_support(task_id, support or None)
                if on_replace is not None:
                    view = m.set_task_on_replace(task_id, on_replace or None)
                return view
            return run(update)
        if action == "link":
            return run(m.link_task, task_id, failure_mode_id)
        if action == "unlink":
            return run(m.unlink_task, task_id, failure_mode_id)
        if action == "move":
            return run(m.move_task, task_id, position_id, measurement)
        if action == "retire":
            return run(lambda: (m.retire_task(task_id, reason or ""), {"retired": task_id})[1])
        if action == "restore":
            return run(m.restore_task, task_id)
        if action == "set_resources":
            def set_resources():
                for trade_name, rate in (trade_rates or {}).items():
                    m.set_trade_rate(trade_name, rate)
                return m.set_task_resources(task_id, resources)
            return run(set_resources)
        return run(m.set_last_done, task_id, on, last_done_reading)

    @tool("maintenance_proposals", _WRITE, "Accept or reject a proposed plan change", PROPOSALS)
    def maintenance_proposals(action: _choice(PROPOSALS), proposal_id: str, ctx: Context,
                              note: str | None = None) -> dict[str, Any]:
        """Decide a change the non-repairable models proposed to the maintenance plan (a task's interval, or
        retiring a task): maintenance list.proposals shows them with their reasons. The user
        decides: accept only when they have said so."""
        return run(m_for(ctx).decide_proposal, proposal_id, action == "accept", note or "")

    # ---- work ---------------------------------------------------------------------------

    @tool("maintenance_work_orders", _WRITE, "Open, progress and close work orders", WORK_ORDERS)
    def maintenance_work_orders(
            action: _choice(WORK_ORDERS), ctx: Context, work_order_id: str | None = None, title: str | None = None,
            position_id: str | None = None, item_id: str | None = None, location_id: str | None = None,
            type: Literal["corrective", "preventive", "inspection", "other"] | None = None,
            task_id: str | None = None, due: Annotated[str | None, Field(description=(
                "open: a date (default: none). update: a date, or '' to clear it."))] = None,
            notes: Annotated[str | None, Field(description=(
                "open / close: notes. update: replaces the WHOLE note (to add, use append_note)."))] = None,
            append_note: AppendNote = None, trade: str | None = None, include_positions: bool | None = None,
            assignee: str | None = None, planned_for: str | None = None,
            package_id: Annotated[str | None, Field(description=(
                "generate: only this work package's next visit, raised now on its own."))] = None,
            status: Literal["open", "planned", "in_progress", "waiting"] | None = None,
            note: str | None = None,
            actions: Annotated[list[dict] | None, Field(description=(
                "close: what was done, in order. Each: {kind: 'replace'|'repair'|'inspect'|'other', "
                "failure_mode_id?: a failure mode on the position, or failure_mode_text?: one in "
                "words (the position's mode of that name, else a new ad-hoc one) (for a replace, "
                "naming one means it failed that way; none means a planned replacement), "
                "finding?: 'ok'|'degraded'|'found_failed' (inspect only), "
                "new_item?: {name, serial?, part_number?, manufacturer?} or item_id? "
                "(replace: what went in), part_id?: a catalogue part used doing it (from "
                "the work order's suggested_parts; for a replace with no new_item / item_id, the new "
                "item is made from it), quantity? (default: the parts list's quantity per job, "
                "else 1), from_location_id? (issue it from stock there), position_id? (a work package's work "
                "order: one of its line_positions, where the action is), notes?}"))] = None,
            on: DateText = None,
            readings: Annotated[list[dict] | None, Field(description=(
                "close / update: readings and settings taken during the work: [{point_id, value, unit?, on?, "
                "task_id?, note?}] (an empty value records nothing)."))] = None,
            not_done: Annotated[list[dict] | None, Field(description=(
                "close, a work package's work order: each line not ticked that wasn't done, [{task_id, reason}]: "
                "it stays due and goes on the next work order. A line not ticked must be ticked or listed."))]
            = None,
            reason: str | None = None, horizon_days: int | None = None, hours: float | None = None,
            who: str | None = None, rate: float | None = None, part: str | None = None,
            quantity: float | None = None, unit_cost: float | None = None, part_number: str | None = None,
            part_id: str | None = None, from_location_id: str | None = None, description: str | None = None,
            amount: float | None = None, entry_id: str | None = None,
            index: int | None = None, done: bool | None = None,
            state: Annotated[Literal["todo", "done", "not_done", "problem"] | None, Field(description=(
                "mark: the line's state."))] = None,
            finding: Annotated[dict[str, Any] | None, Field(description=(
                "mark, state problem: what was found, as a close action at the line's position: {kind: "
                "replace|repair|inspect|other, failure_mode_id? or failure_mode_text?, finding?: ok|degraded|"
                "found_failed, new_item? or item_id?, part_id?, notes?}."))] = None) -> dict[str, Any]:
        """Work orders: the work itself, on a position, an item or a location, from open to closed with
        its labour, parts and costs. Closing one with a replace is what builds the life data. The whole
        flow is in maintenance guide topic run. Example, a pump that failed and was replaced:
        {action: 'close', work_order_id: '<id>', actions: [{kind: 'replace', failure_mode_id: '<the
        position's 'Bearing worn' mode>', new_item: {name: 'Pump', serial: 'N2'}}]}."""
        m = m_for(ctx)
        work_orders_gate()
        if action == "open":
            return run(m.open_work_order, position_id, title, _d(type, "corrective"), task_id, due, notes or "",
                       trade, item_id, location_id, include_positions)
        if action == "update":
            return run(m.update_work_order, work_order_id, title, due, notes, type, assignee, planned_for,
                       append_note, trade, readings or None)
        if action == "status":
            return run(m.set_work_status, work_order_id, status, note or "")
        if action == "close":
            return run(m.close_work_order, work_order_id, actions or [], on, notes or "", readings or [],
                       not_done or [])
        if action == "cancel":
            return run(m.cancel_work_order, work_order_id, reason or "")
        if action == "generate":
            if package_id:
                return run(m.raise_package_visit, package_id)
            return run(m.generate, max(0, min(_d(horizon_days, 30), 366)), location_id)
        if action == "labour":
            return run(m.log_labour, work_order_id, hours, who or "", rate, on, note or "")
        if action == "part_used":
            return run(m.add_part_used, work_order_id, part, _d(quantity, 1), unit_cost, part_number or "",
                       note or "", part_id, from_location_id)
        if action == "cost":
            return run(m.add_cost, work_order_id, description, amount)
        if action == "remove_entry":
            return run(m.remove_entry, entry_id)
        if action == "mark":
            return run(m.mark_line, work_order_id, task_id, state, reason, finding)
        return run(m.check_item, work_order_id, index, _d(done, True))

    @tool("maintenance_failure_reports", _WRITE, "Failure reports: from a failure to its closure", FAILURE_REPORTS)
    def maintenance_failure_reports(
            action: _choice(FAILURE_REPORTS), ctx: Context, report_id: str | None = None,
            position_id: str | None = None, title: str | None = None, description: str | None = None,
            occurred_on: DateText = None, found_by: str | None = None,
            consequence: Annotated[Literal["safety", "environmental", "operational", "non_operational", "hidden"]
                                   | str | None, Field(description="The RCM vocabulary; '' = not sure.")] = None,
            failure_mode_id: str | None = None, failure_mode_text: str | None = None, item_id: str | None = None,
            by: Annotated[str | None, Field(description="Who did it (default: the signed-in user).")] = None,
            status: Annotated[Literal["reported", "investigating", "corrective_action", "verifying", "closed",
                                      "rejected", "no_fault_found", "open", "done", "dropped"] | None,
                              Field(description=(
                "set_status: the report's (reported, investigating, corrective_action, verifying, closed, "
                "rejected, no_fault_found). update_action: the action's (open, done, dropped)."))] = None,
            note: str | None = None, duplicate_of: str | None = None, tested_with: str | None = None,
            notes: str | None = None,
            root_cause_category: Literal["design", "material", "installation", "operation", "maintenance", "wear",
                                         "environment", "unknown", "other"] | str | None = None,
            root_cause: str | None = None, whys: list[str] | None = None, what: str | None = None,
            owner: str | None = None, due: DateText = None, work_order_id: str | None = None,
            work_order_ref: str | None = None, action_id: str | None = None, done_on: DateText = None,
            result: Literal["worked", "not_worked", "unclear"] | None = None,
            verified_on: DateText = None) -> dict[str, Any]:
        """Failure reports (the FRACAS loop): file one at a position, investigate it with a root cause,
        add corrective actions, verify (did it work?) and close; or reject it with a reason. Read one
        with maintenance get.failure_report; list them with list.failure_reports (a position and
        everything inside it, a location, an item or a part). How-to: maintenance guide topic failures."""
        m = m_for(ctx)
        user = _caller(ctx)
        who = by or user.get("name") or user.get("email") or ""
        # The edits an update carries: only the fields given (null = leave it as it is).
        edits = {k: v for k, v in {
            "title": title, "description": description, "occurred_on": occurred_on, "found_by": found_by,
            "consequence": consequence, "failure_mode_id": failure_mode_id, "failure_mode_text": failure_mode_text,
            "item_id": item_id, "what": what, "owner": owner, "due": due, "status": status, "done_on": done_on,
            "work_order_id": work_order_id, "work_order_ref": work_order_ref}.items() if v is not None}
        if action == "file":
            return run(m.file_failure_report, position_id, title, description or "", occurred_on, found_by or "",
                       consequence, failure_mode_id, failure_mode_text, item_id, by=who)
        if action == "update":
            keep = ("title", "description", "occurred_on", "found_by", "consequence", "failure_mode_id",
                    "failure_mode_text", "item_id")
            return run(m.update_failure_report, report_id, by=who, **{k: v for k, v in edits.items() if k in keep})
        if action == "set_status":
            return run(m.set_failure_report_status, report_id, status, note or "", duplicate_of, tested_with or "",
                       by=who)
        if action == "investigate":
            return run(m.investigate_failure_report, report_id, notes, root_cause_category, root_cause, whys, by=who)
        if action == "add_action":
            return run(m.add_corrective_action, report_id, what, owner or "", due, work_order_id, work_order_ref or "",
                       by=who)
        if action == "update_action":
            keep = ("what", "owner", "due", "status", "done_on", "work_order_id", "work_order_ref")
            return run(m.update_corrective_action, report_id, action_id, by=who,
                       **{k: v for k, v in edits.items() if k in keep})
        return run(m.verify_failure_report, report_id, result, notes or "", verified_on, by=who)

    @tool("maintenance_products", _WRITE, "Products: design trees, and items built from them", PRODUCTS)
    def maintenance_products(
            action: _choice(PRODUCTS), ctx: Context, name: str | None = None, part_number: str | None = None,
            part_id: Annotated[str | None, Field(description=(
                "A catalogue part's id. declare: 'none' takes the product's part off."))] = None,
            rev: Annotated[str | None, Field(description="A revision label (text, e.g. 'C').")] = None,
            description: str | None = None, position_id: str | None = None,
            product_id: Annotated[str | None, Field(description=(
                "A product's id: its design's top position (maintenance list.products)."))] = None,
            serial: str | None = None,
            on: Annotated[str | None, Field(description=(
                "build: the day it was built ('2025-06-02', '2025-06' or '2025'); ages count from it."))] = None,
            date_unknown: Annotated[bool | None, Field(description=(
                "build: true when nobody knows when it was built (instead of on)."))] = None,
            dry_run: Annotated[bool | None, Field(description="build: only list what it would make (default true).")]
            = None, items: list[str] | None = None, changes: list[str] | None = None, apply_id: str | None = None,
            note: str | None = None,
            kind: Annotated[Literal["group", "model", "task", "mission"] | None, Field(description=(
                "follow_design: what the copy is."))] = None, copy_id: str | None = None) -> dict[str, Any]:
        """Products (what the user designs and builds): a product is a design tree (its functional
        hierarchy) with its part (the bill of materials); items are built from it by serial. Read with
        maintenance get.product / get.design_rollup and list.products / product_items / items_overview.
        How-to: maintenance guide topic products."""
        m = m_for(ctx)
        if action == "create":
            return run(m.create_product, name, part_number or "", rev or "", description or "", part_id)
        if action == "declare":
            return run(m.declare_design, position_id, part_id, rev)
        if action == "clear":
            return run(m.clear_design, product_id)
        if action == "changes":
            return run(m.design_changes, product_id)
        if action == "apply":
            return run(m.apply_design, product_id, items, changes, rev, _d(dry_run, True))
        if action == "undo":
            return run(m.undo_apply, apply_id)
        if action == "revise":
            return run(m.new_revision, product_id, rev, note or "")
        if action == "follow_design" and kind != "mission":
            return run(m.follow_design, kind or "", copy_id, _d(dry_run, True))
        from backend.maintenance import built_missions

        reader = _reader(_caller(ctx))
        if action == "follow_design":
            return run(built_missions.follow_mission, m, _db(), reader.read_owners, reader.hidden, copy_id,
                       _d(dry_run, True))
        return run(built_missions.build_item, m, _db(), reader.read_owners, reader.hidden, product_id, serial, rev,
                   name, _d(dry_run, True), on, bool(date_unknown), True)

    PackageTasks = Annotated[list[dict[str, Any] | str] | None, Field(description=(
        "Task ids, or [{task_id, visit_rule?: every|nth, every_nth?: N (nth: the first visit and every Nth after), "
        "suppresses?: [task ids it covers on a visit]}]. update: visit rules of tasks in it already."))]

    @tool("maintenance_packages", _WRITE, "Work packages: tasks done on one visit", PACKAGES)
    def maintenance_packages(
            action: _choice(PACKAGES), ctx: Context, package_id: str | None = None, name: str | None = None,
            position_id: str | None = None, location_id: str | None = None,
            parent_id: Annotated[str | None, Field(description=(
                "A layer: the package it sits on (its visits fall on the parent's)."))] = None,
            timing: Annotated[Literal["fixed", "from_last_visit"] | None, Field(description=(
                "fixed (default): set dates from anchor; from_last_visit: the close date plus the interval."))] = None,
            every: Annotated[int | None, Field(ge=1, description="Every how many units (default 1).")] = None,
            unit: Annotated[Literal["days", "weeks", "months", "years", "hours"] | None, Field(description=(
                "hours: by operating hours on the position's hours counter (a 50 h service), holding tasks by "
                "hours; its visits are dated through the operating plan, else the counter's rate."))] = None,
            visit_cost: Annotated[float | None, Field(ge=-1, description=(
                "update: each visit's cost besides its tasks (call-out, setup); -1 clears it."))] = None,
            anchor_reading: Annotated[float | None, Field(ge=0, description=(
                "unit hours: the counter reading its visits count from (default the reading on the anchor date)."))]
            = None,
            weekday: Annotated[Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
                                       "sunday"] | None, Field(description=(
                "With weeks: on that day; with months and nth: that day of the month (the first Saturday)."))]
            = None,
            nth: Annotated[Literal[1, 2, 3, 4, 5, -1, -2, -3, -4, -5] | None, Field(description=(
                "With weekday and months (or years and month): which one (1 first, -1 last; a 5th skips months "
                "with none)."))] = None,
            day: Annotated[int | None, Field(ge=1, le=31, description=(
                "With months (or years and month): the day of the month."))] = None,
            month: Annotated[int | None, Field(ge=1, le=12, description=(
                "With years: the month, with weekday and nth (the first Tuesday of November) or day."))] = None,
            clear_pattern: bool | None = None,
            anchor: Annotated[str | None, Field(description=(
                "The date the cadence counts from (default today)."))] = None,
            tolerance: Annotated[float | None, Field(ge=0, description=(
                "How long after a visit's date it's still on time (Saturday, Sunday still fine: 1 day)."))] = None,
            tolerance_unit: Annotated[Literal["days", "hours"] | None, Field(description=(
                "days (default; enforced) or hours (kept, not yet enforced)."))] = None,
            trade: str | None = None, notes: str | None = None, tasks: PackageTasks = None,
            task_id: str | None = None, visit_rule: Literal["every", "nth"] | None = None,
            every_nth: Annotated[int | None, Field(ge=2, le=100)] = None,
            suppresses: Annotated[list[str] | None, Field(description=(
                "Tasks this one covers: left off a visit it's on (not done, not overdue for it)."))] = None,
            reason: str | None = None,
            until: Annotated[str | None, Field(description=(
                "pause: the return date; it's back by itself then (none: open-ended, flagged)."))] = None,
            full_visit: Annotated[bool | None, Field(description=(
                "pause / resume: the first visit back carries every task due while paused (default true)."))]
            = None,
            season: Annotated[dict[str, Any] | None, Field(description=(
                "Active only part of the year: {months: [10, 11, 12, 1, 2, 3]} or {start: 'MM-DD', end: 'MM-DD'}; "
                "update: {} for all year."))] = None, shutdown: Shutdown = None) -> dict[str, Any]:
        """Work packages: tasks done together on one visit (the weekly check), raising one work order per
        visit, with layers adding lines on some visits (the first Saturday of the month). How-to: maintenance
        guide topic plan (making them) and run (their work orders)."""
        m = m_for(ctx)
        if action == "propose":
            return run(m.propose_packages, position_id, location_id, weekday)
        if action == "create":
            def create():
                m.check_shutdown(shutdown)  # refused before the package is made
                made = m.create_package(name, position_id, location_id, parent_id, _d(timing, "fixed"),
                                        _d(every, 1), _d(unit, "weeks"), weekday, nth, day, anchor, tolerance,
                                        tolerance_unit, trade or "", notes or "", tasks, season, month,
                                        anchor_reading)
                return m.set_package_shutdown(made["id"], shutdown) if shutdown else made
            return run(create)
        if action == "update":
            def update():
                m.check_shutdown(shutdown)
                out = m.update_package(package_id, name, timing, every, unit, weekday, nth, day,
                                       bool(clear_pattern), anchor, tolerance, tolerance_unit, trade, notes, tasks,
                                       ... if season is None else season, month, anchor_reading)
                if visit_cost is not None:
                    out = m.set_package_visit_cost(package_id, None if visit_cost < 0 else visit_cost)
                return m.set_package_shutdown(package_id, shutdown) if shutdown is not None else out
            return run(update)
        if action == "add_task":
            return run(m.add_package_task, package_id, task_id, visit_rule, every_nth, suppresses)
        if action == "remove_task":
            return run(m.remove_package_task, package_id, task_id)
        if action == "pause":
            return run(m.pause_package, package_id, reason or "", until, full_visit)
        if action == "resume":
            return run(m.resume_package, package_id, full_visit)
        if action == "retire":
            return run(m.retire_package, package_id, reason or "")
        return run(m.restore_package, package_id)

    @tool("maintenance_measurements", _WRITE, "Measurement points and readings", MEASUREMENTS)
    def maintenance_measurements(action: _choice(MEASUREMENTS), ctx: Context, point_id: str | None = None,
                                 position_id: str | None = None, item_id: str | None = None,
                                 location_id: str | None = None, name: str | None = None,
                                 kind: Literal["counter", "condition", "setting"] | None = None,
                                 range_min: Annotated[float | None, Field(description=(
                                     "The lowest value allowed (a setting's sanity check, not an alarm)."))] = None,
                                 range_max: Annotated[float | None, Field(description=(
                                     "The highest value allowed."))] = None,
                                 clear_range: bool | None = None,
                                 work_order_id: str | None = None, task_id: str | None = None,
                                 unit: str | None = None, source: Literal["manual", "automated"] | None = None,
                                 tag: str | None = None, alarm_above: float | None = None,
                                 alarm_below: float | None = None, clear_alarm_above: bool | None = None,
                                 clear_alarm_below: bool | None = None, value: float | None = None,
                                 on: Annotated[str | None, Field(description=(
                                     "record: the day it was read (default today; a past date backdates it). "
                                     "correct: the date it was really read (default unchanged)."))] = None,
                                 note: str | None = None, reading_id: str | None = None,
                                 reason: str | None = None, part_id: str | None = None,
                                 cost: Annotated[float | None, Field(description=(
                                     "record, a consumable: what it cost (default the quantity × the part's unit "
                                     "cost)."))] = None,
                                 at: Annotated[str | None, Field(description=(
                                     "When it was read: 2026-10-19T10:14 (seconds and up to nine decimals "
                                     "allowed; Z or an offset, else the workspace's time zone), or a coarser "
                                     "2026-10-19, 2026-10 or 2026."))] = None,
                                 precision: Annotated[
                                     Literal["year", "month", "day", "hour", "minute", "second", "us", "ns"] | None,
                                     Field(description="How precisely the time is known (default: as given)."),
                                 ] = None) -> dict[str, Any]:
        """Measurement points (counters such as run hours, and condition measures with alarm limits) on a
        position or an item, and their manual readings. Counters drive tasks by use; condition alarms
        open inspections. Reading ids are in maintenance get.measurement_point."""
        m = m_for(ctx)
        if action == "add_point":
            return run(m.add_point, position_id, name or "", _d(kind, "counter" if location_id else "condition"), unit or "",
                       _d(source, "manual"), tag or "", alarm_above, alarm_below, item_id=item_id,
                       range_min=range_min, range_max=range_max, location_id=location_id)
        if action == "update_point":
            kwargs = {}
            if name is not None:
                kwargs["name"] = name
            if alarm_above is not None or clear_alarm_above:
                kwargs["alarm_above"] = None if clear_alarm_above else alarm_above
            if alarm_below is not None or clear_alarm_below:
                kwargs["alarm_below"] = None if clear_alarm_below else alarm_below
            if tag is not None:
                kwargs["tag"] = tag
            if kind is not None:
                kwargs["kind"] = kind
            if clear_range:
                kwargs |= {"range_min": None, "range_max": None}
            if range_min is not None:
                kwargs["range_min"] = range_min
            if range_max is not None:
                kwargs["range_max"] = range_max
            return run(m.update_point, point_id, **kwargs)
        if action == "move_point":
            return run(m.move_point, point_id, position_id)
        if action == "retire_point":
            return run(m.retire_point, point_id, reason or "")
        if action == "restore_point":
            return run(m.restore_point, point_id)
        if action == "record":
            if not point_id and position_id:
                # A consumable used at a position (no reading: salt added to the pool).
                return run(m.record_consumable_use, position_id, value, part_id, name or "", unit, cost, on,
                           note or "", work_order_id, at)
            if not point_id:
                raise ToolError("record takes point_id (a reading or a setting) or position_id with part_id or "
                                "name (a consumable used). See guide(action='maintenance_measurements.record').")
            return run(m.record_reading, point_id, value, on, note or "", at, precision, work_order_id, task_id)
        if action == "void":
            return run(m.void_reading, reading_id, reason)
        return run(m.correct_reading, reading_id, value, on, reason, at, precision, note)

    @tool("maintenance_signals", _WRITE, "Signal channels: snapshots, bands and levels", SIGNALS)
    def maintenance_signals(action: _choice(SIGNALS), ctx: Context, channel_id: str | None = None,
                            position_id: str | None = None, item_id: str | None = None, name: str | None = None,
                            unit: str | None = None, quantity: str | None = None,
                            sample_rate: Annotated[float | None, Field(description="Hz.")] = None,
                            axes: Annotated[dict[str, list[float]] | list[str] | None, Field(description=(
                                "add_channel: axis names [X, Y, Z]. add_snapshot: {axis name: [samples]}."))] = None,
                            rpm: float | None = None, clear_rpm: bool | None = None, tag: str | None = None,
                            mount: str | None = None, reason: str | None = None,
                            time: Annotated[str | None, Field(description=(
                                "ISO 8601 with a time zone: 2026-11-03T10:00:00+10:00 or ...Z. No default."))] = None,
                            samples: list[float] | None = None,
                            spectrum: Annotated[dict[str, Any] | None, Field(description=(
                                "A device's spectrum: {df (Hz per line) or freqs: [...], amplitudes: {axis: [...]} "
                                "(or one list), window?: hann, amplitude?: peak|rms}."))] = None,
                            value: float | None = None,
                            values: Annotated[dict[str, float] | None, Field(description="{axis: number}.")] = None,
                            running: bool | None = None, note: str | None = None, low: float | None = None,
                            high: float | None = None, axis: str | None = None,
                            alarm_above: float | None = None, alarm_below: float | None = None,
                            warn_above: float | None = None, warn_below: float | None = None,
                            stat: Literal["rms", "peak", "crest", "kurtosis", "mean", "value"] | None = None,
                            point_id: str | None = None, speed_channel_id: str | None = None,
                            cap_mb: float | None = None,
                            clear_limits: list[Literal["alarm_above", "alarm_below", "warn_above", "warn_below"]]
                            | None = None) -> dict[str, Any]:
        """Signal channels: sensors that send snapshots (vibration bursts, spectra, pressures). A watch band
        or level makes an ordinary measurement point, so alarms and trends work on it. Read with
        maintenance signal_data.…; the data format is in the guide (topic signals)."""
        m = m_for(ctx)
        if action == "add_channel":
            names = axes if isinstance(axes, list) else None
            if axes is not None and names is None:
                raise ToolError("axes is a list of axis names, like [X, Y, Z].")
            return run(m.add_signal_channel, position_id, item_id, name or "", unit or "", quantity or "",
                       sample_rate, names, rpm, tag or "", mount or "")
        if action == "update_channel":
            return run(m.update_signal_channel, channel_id, name, None if clear_rpm else (... if rpm is None else rpm),
                       tag, mount, ... if sample_rate is None else sample_rate,
                       ... if speed_channel_id is None else speed_channel_id)
        if action == "retire_channel":
            return run(m.retire_signal_channel, channel_id, reason or "")
        if action == "add_snapshot":
            wave = axes if isinstance(axes, dict) else None
            if axes is not None and wave is None:
                raise ToolError("axes is {axis name: [samples]}.")
            return run(m.add_signal_snapshot, time, channel_id, tag, wave, samples, sample_rate, unit, spectrum,
                       value, values, running, rpm, note or "")
        if action == "add_band":
            return run(m.add_signal_band, channel_id, name or "", low, high, axis, unit or "Hz", alarm_above,
                       alarm_below, warn_above, warn_below)
        if action == "add_level":
            return run(m.add_signal_level, channel_id, name or "", stat, axis, alarm_above, alarm_below, warn_above,
                       warn_below)
        if action == "update_band":
            cleared = set(clear_limits or [])
            given = {"alarm_above": alarm_above, "alarm_below": alarm_below, "warn_above": warn_above,
                     "warn_below": warn_below}
            limits = {k: None if k in cleared else v for k, v in given.items() if k in cleared or v is not None}
            return run(m.update_signal_band, point_id, name, low, high, axis, unit, **limits)
        if action == "storage_cap":
            return run(m.set_signal_storage_cap, cap_mb)
        return run(m.remove_signal_band, point_id, reason or "")

    @tool("maintenance_signal_data", _READ, "Read signal channels, snapshots and spectra", SIGNAL_DATA)
    def maintenance_signal_data(action: _choice(SIGNAL_DATA), ctx: Context, channel_id: str | None = None,
                                snapshot_id: str | None = None, position_id: str | None = None,
                                item_id: str | None = None, snapshots: int | None = None, axis: str | None = None,
                                f_min: float | None = None, f_max: float | None = None,
                                max_points: Annotated[int | None, Field(ge=10, le=20000)] = None,
                                raw: bool | None = None) -> dict[str, Any]:
        """Signal channels and what they hold (see maintenance signals.…): channels, one channel with its
        bands and recent snapshot headings, and one snapshot's spectrum."""
        m = m_for(ctx)
        if action == "channels":
            return run(m.signal_channels, position_id, item_id)
        if action == "channel":
            return run(m.signal_channel, channel_id, _d(snapshots, 100))
        if action == "storage":
            return run(m.signal_storage)
        return run(m.signal_snapshot, snapshot_id, axis, f_min, f_max, _d(max_points, 1500), bool(raw))

    @tool("maintenance_locations", _WRITE, "Create and change locations", LOCATIONS)
    def maintenance_locations(action: _choice(LOCATIONS), ctx: Context, location_id: str | None = None,
                              name: str | None = None, parent_id: str | None = None,
                              description: str | None = None, move_to_top_level: bool | None = None,
                              reason: str | None = None, cascade: bool | None = None,
                              dry_run: bool | None = None,
                              design_of: Annotated[str | None, Field(description=(
                                  "create: a product's id (its design's top position)."))] = None) -> dict[str, Any]:
        """Locations: the physical tree (sites, areas, buildings, rooms, substations, stores), separate
        from the positions (the functional tree). Positions get a location_id; unfitted items are placed
        at one (maintenance items.place)."""
        m = m_for(ctx)
        if action == "create":
            return run(m.create_location, name, parent_id, description or "", design_of)
        if action == "retire":
            return run(m.retire_location, location_id, reason or "", bool(cascade), bool(dry_run))
        if action == "restore":
            return run(m.restore_location, location_id, bool(cascade))
        kwargs = {k: v for k, v in (("name", name), ("description", description)) if v is not None}
        if parent_id or move_to_top_level:
            kwargs["parent_id"] = None if move_to_top_level else parent_id
        return run(m.update_location, location_id, **kwargs)

    PartRole = Literal["replacement", "component", "consumable"]

    def parts_structure(m, action, part_id, component_id, quantity, ref, level, levels, renamed, rows, dry_run,
                        position_id):
        """maintenance_parts' product structure actions (#435)."""
        if action == "add_component":
            return run(m.add_component, part_id, component_id, _d(quantity, 1), ref or "")
        if action == "update_component":
            return run(m.update_component, part_id, component_id, quantity, ref)
        if action == "remove_component":
            return run(m.remove_component, part_id, component_id)
        if action == "set_level":
            return run(m.set_part_level, part_id, level or "")
        if action == "set_levels":
            return run(m.set_part_levels, levels, renamed)
        if action == "import_bom":
            def go():
                header, table = bom.table_from_rows(rows)
                return bom.run(m, header, table, _d(dry_run, True))
            return run(go)
        return run(m.positions_from_structure, part_id, position_id, levels, _d(dry_run, True))

    @tool("maintenance_parts", _WRITE, "Parts catalogue, stock and parts lists", PARTS)
    def maintenance_parts(action: _choice(PARTS), ctx: Context, part_id: str | None = None,
                          part_number: str | None = None, name: str | None = None,
                          manufacturer: str | None = None, unit: str | None = None,
                          unit_cost: float | None = None, notes: str | None = None,
                          item_class_id: str | None = None, manufacturer_id: str | None = None,
                          location_id: str | None = None, quantity: float | None = None,
                          reason: str | None = None, on: DateText = None, reorder_point: float | None = None,
                          other_part_id: str | None = None,
                          relation: Literal["superseded_by", "interchangeable"] | None = None,
                          position_id: str | None = None, role: PartRole | None = None,
                          critical: bool | None = None, min_on_hand: float | None = None,
                          listing_id: str | None = None, component_id: str | None = None,
                          ref: Annotated[str | None, Field(description=(
                              "A reference designator or position-in-assembly label: 'B1' ('B1, B2' for 2)."))] = None,
                          level: str | None = None, levels: list[str] | None = None,
                          renamed: Annotated[dict[str, str] | None, Field(description=(
                              "set_levels: {old name: new name}; parts at a renamed level follow."))] = None,
                          rows: Annotated[list[dict[str, str]] | None, Field(description=(
                              "import_bom: [{'parent part number', 'part number', quantity?, nomenclature?, "
                              "'indenture level'?, manufacturer?, reference?}]; names matched loosely."))] = None,
                          dry_run: bool | None = None, lead_time_days: float | None = None,
                          service_level: float | None = None, repairable: bool | None = None,
                          turnaround_days: float | None = None,
                          clear: Annotated[list[Literal["unit_cost", "lead_time_days", "service_level",
                                                        "turnaround_days"]] | None,
                                           Field(description="update: numbers to take off the part.")] = None,
                          clear_reorder_point: bool | None = None,
                          counted: float | None = None, by: str | None = None,
                          counts: Annotated[list[dict[str, Any]] | None, Field(description=(
                              "count: a count sheet, rows {part_number or part_id, location or location_id, "
                              "counted, on, by}."))] = None) -> dict[str, Any]:
        """The parts catalogue (spares, and makes and models of equipment), stock at locations, and each
        position's parts list (its bill of materials, with critical spares). Supersession and
        interchangeable parts belong to the catalogue (link), not the parts list. Parts made of parts
        (product structure): guide topic structure."""
        m = m_for(ctx)
        if action in STRUCTURE_ACTIONS:
            return parts_structure(m, action, part_id, component_id, quantity, ref, level, levels, renamed, rows,
                                   dry_run, position_id)
        if action == "create":
            return run(m.create_part, part_number, name, manufacturer or "", _d(unit, "each"), unit_cost,
                       notes or "", item_class_id, manufacturer_id)
        if action == "update":
            changes = {"name": name, "manufacturer": manufacturer, "unit": unit, "unit_cost": unit_cost,
                       "notes": notes, "lead_time_days": lead_time_days, "service_level": service_level,
                       "repairable": repairable, "turnaround_days": turnaround_days}
            changes = {k: v for k, v in changes.items() if v is not None} | {k: None for k in clear or []}
            return run(m.update_part, part_id, **changes)
        if action == "stock":
            return run(m.adjust_stock, part_id, location_id, quantity, reason or "", on)
        if action == "count":
            if counts:
                return run(m.count_stock_sheet, counts, dry_run is not False)
            if not (part_id and location_id) or counted is None:
                raise ToolError("action 'count' needs part_id, location_id and counted (or counts: a sheet).")
            return run(m.count_stock, part_id, location_id, counted, on, by or "", reason or "")
        if action == "reorder":
            if reorder_point is None and not clear_reorder_point:
                raise ToolError("action 'reorder' needs reorder_point (or clear_reorder_point true).")
            return run(m.set_reorder_point, part_id, location_id, None if clear_reorder_point else reorder_point)
        if action == "link":
            if relation == "superseded_by":
                return run(m.supersede_part, part_id, other_part_id)
            return run(m.mark_interchangeable, part_id, other_part_id)
        if action == "unlink":
            return run(m.unlink_parts, part_id, other_part_id, _d(relation, "interchangeable"))
        if action == "retire":
            return run(m.retire_part, part_id, reason or "")
        if action == "restore":
            return run(m.restore_part, part_id)
        if action == "add_to_position":
            return run(m.add_position_part, position_id, part_id, _d(role, "component"), _d(quantity, 1),
                       bool(critical), min_on_hand, notes or "")
        if action == "update_on_position":
            return run(m.update_position_part, listing_id, role, quantity, critical,
                       ... if min_on_hand is None else min_on_hand, notes)
        return run(m.remove_position_part, listing_id)

    # ---- closing the loop -------------------------------------------------------------

    @tool("maintenance_reliability", _WRITE, "Position class costs and non-repairable models", RELIABILITY)
    def maintenance_reliability(action: _choice(RELIABILITY), position_class: str, ctx: Context,
                                planned_cost: float | None = None, failure_cost: float | None = None,
                                availability_target: float | None = None, replacement_cost: ReplacementCost = None,
                                clear_replacement_cost: bool | None = None,
                                downtime_hours: Annotated[float | None, Field(ge=0, description=(
                                    "class_costs: hours out of use per failure."))] = None,
                                downtime_rate: Annotated[float | None, Field(ge=0, description=(
                                    "class_costs: what an hour out of use costs."))] = None,
                                distribution: Literal["weibull", "best", "lognormal", "exponential", "gamma"] | None
                                = None,
                                unit: Annotated[str | None, Field(description=(
                                    "fit_class_model: days, or a counter's unit (hours, km) for lives by use."),
                                    max_length=40)] = None) -> dict[str, Any]:
        """A position class's costs and its fitted non-repairable model: what turns the history into proposed task
        intervals (maintenance guide topic learn). Read the pooled data first with maintenance get.class_life_data
        ; plan_economics there costs the plan."""
        m = m_for(ctx)
        if action == "class_costs":
            def go():
                if (planned_cost, failure_cost, availability_target) != (None, None, None):
                    m.set_class_costs(position_class, planned_cost, failure_cost, availability_target)
                if (downtime_hours, downtime_rate) != (None, None):
                    m.set_class_downtime(position_class, ... if downtime_hours is None else downtime_hours,
                                         ... if downtime_rate is None else downtime_rate)
                if replacement_cost is not None or clear_replacement_cost:
                    m.set_class_replacement_cost(position_class, None if clear_replacement_cost else replacement_cost)
                return m.position_class(position_class)
            return run(go)
        from backend import fitting

        try:
            return run(loop.fit_class_model, m, _db(), position_class, _d(distribution, "weibull"), unit or None)
        except fitting.FitError as err:
            raise ToolError(f"The fit didn't work: {err}") from None

    MISSION_KEYS = ("name", "ref", "rbd_id", "link_id", "tree", "clock", "label", "length", "length_unit", "start",
                    "calendar", "starting_state", "phases", "refresh")

    def position_mission(ctx, m, reader, position_id, spec):
        """models.link with mission: the Missions tab's New mission… and phase table in one call."""
        from backend.maintenance import position_models as pm

        if not isinstance(spec, dict) or not position_id:
            raise ToolError("A mission needs position_id and mission {name, phases, length, ...}: guide topic modelling.")
        extra = sorted(set(spec) - set(MISSION_KEYS))
        if extra:
            raise ToolError(f"mission doesn't take {', '.join(extra)}: it takes {', '.join(MISSION_KEYS)}.")
        name, ref, rbd_id, link_id = (spec.get(k) for k in ("name", "ref", "rbd_id", "link_id"))
        if spec.get("refresh") is True:
            # A mission built from the tree or a model, after a position's model in use changed.
            if not rbd_id or set(spec) - {"rbd_id", "refresh"}:
                raise ToolError("refresh takes the mission's rbd_id only: mission {rbd_id, refresh: true}.")
            return run(pm.refresh_mission_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, rbd_id, m.org)
        clock, label, start, calendar = (spec.get(k) for k in ("clock", "label", "start", "calendar"))
        length, length_unit, phases = spec.get("length"), spec.get("length_unit"), spec.get("phases")
        starting_state, tree = spec.get("starting_state"), spec.get("tree") is True
        for key, value in (("name", name), ("ref", ref), ("rbd_id", rbd_id), ("link_id", link_id), ("label", label),
                           ("start", start)):
            if value is not None and not isinstance(value, str):
                raise ToolError(f"mission.{key} is text.")
        if length is not None and (isinstance(length, bool) or not isinstance(length, (int, float))):
            raise ToolError("mission.length is a number more than 0.")
        user = _caller(ctx)
        setup = {k: v for k, v in (("clock", clock), ("label", label), ("start", start), ("calendar", calendar),
                                   ("from", starting_state)) if v is not None}
        if length is None and length_unit is not None:
            raise ToolError("length_unit goes with a length: give both, e.g. length 10, length_unit hours.")
        size = ({"value": length, "unit": length_unit or ("months" if clock == "calendar" else "hours")}
                if length is not None else None)
        if setup or size:
            setup.setdefault("clock", "calendar" if size and size["unit"] in ("days", "weeks", "months", "years")
                             else "operating")

        def cap_check():
            # A new RBD counts toward the Free plan's cap, as one made in the app does.
            mcp_server._cap(_db(), user, "rbds", "RBD")

        out = run(pm.save_position_mission, m, _db(), reader.read_owners, reader.hidden, position_id, m.org,
                  name=name, ref=ref, rbd_id=rbd_id, link_id=link_id, tree=tree, setup=setup or None, length=size,
                  phases=phases, cap_check=cap_check)
        rid = out["rbd"]["id"]
        try:
            root = base_url(ctx)
        except Exception:  # noqa: BLE001 - no request (a batch, a test): the public address
            root = mcp_server._url("")
        out["url"] = (f"{root}/asset-register/explorer?root={position_id}&sel={position_id}&arrange=positions"
                      f"&tab=missions&mission={rid}%3Amission&on={position_id}")
        return out

    @tool("maintenance_models", _WRITE, "Life models on positions", POSITION_MODELS)
    def maintenance_models(action: _choice(POSITION_MODELS), ctx: Context, position_id: str | None = None,
                           model_id: str | None = None,
                           model_type: Literal["model", "recurrent_model", "degradation_model", "alt_model"] | None
                           = None, from_class: bool | None = None, fit: bool | None = None,
                           distribution: Literal["weibull", "best", "lognormal", "exponential", "gamma"] | None = None,
                           scope: Literal["auto", "position", "class"] | None = None,
                           failure_mode_ids: list[str] | None = None, note: str | None = None,
                           replace_link_id: str | None = None, link_id: str | None = None,
                           baseline: Annotated[dict[str, Any] | None, Field(description=(
                               "With fit: the Bayesian update's baseline: {model_id}, {distribution, params, unit} or "
                               "{b10: {value, low, high}, shape: {low, high}, unit}; left out, the class's model."))] = None,
                           trust: Literal["close", "guide", "start"] | None = None,
                           exclude: list[str] | None = None,
                           prediction: Annotated[dict[str, Any] | None, Field(description=(
                               "A parts-count prediction: {environment? (handbook symbol, e.g. GF; default the "
                               "position's last, else the nearest above), mission_time? (hours), assign? {part number "
                               "or part id: {record_id (a handbook record: list kind library), quality_factor? (MIL-HDBK-217F), "
                               "conditions? and cycles_per_hour? (NSWC-11: the record's covariate inputs)}, {rate_per_million_hours} (the "
                               "user's own rate, e.g. a battery) or {excluded: true} (not electronic: left out)}, left_out? "
                               "[parts-list entry id] (kept on the list, left out of this prediction)}."))]
                           = None, rbd_id: str | None = None, build_rbd: bool | None = None,
                           use_link_id: str | None = None,
                           data: Literal["position", "class", "both"] | None = None,
                           method: Literal["mle", "bayes"] | None = None,
                           prior: Annotated[dict[str, Any] | None, Field(description=(
                               "With fit and method bayes: {kind: class} (the class's pooled history as a power prior, "
                               "weighed by trust), {kind: model, model_id}, {kind: params, distribution, params, unit} "
                               "or {kind: b10, b10: {value, low, high}, shape: {low, high}, unit}, or {kind: library, "
                               "record_id, covariates?, shape?: [low, high]} (a data library record and its covariates)."))] = None,
                           library_record_id: str | None = None,
                           hazard_ratio: Annotated[float | None, Field(gt=0, description=(
                               "With library_record_id, or bind with every covariate fixed: a known hazard ratio for the conditions here (1.5: 1.5 "
                               "times the hazard at every age); saved as a new model with it."))] = None,
                           window: Annotated[dict[str, Any] | None, Field(description=(
                               "With fit (no data/method): {since?, until?} ISO dates, the fitment starts kept."))] = None,
                           covariates: Annotated[dict[str, Any] | None, Field(description=(
                               "With library_record_id: its covariates by key (get kind library_record lists them), "
                               "every one it needs; to fix some and set the rest in an RBD, use bind."))] = None,
                           bind: Annotated[dict[str, Any] | None, Field(description=(
                               "{source: nswc (an NSWC-11 record), library (any other library record), component "
                               "(an NRC/INL component), alt or ph (a saved model), ref, fixed: {input: value} "
                               "(some, all or none), roles?: {input: design|use|environment}}. What isn't fixed is set "
                               "on an RBD block or the diagram's Use and Environment values."))] = None,
                           mission: Annotated[dict[str, Any] | None, Field(description=(
                               "A mission on the position: {name, ref? (your key; the same ref again changes it), "
                               "rbd_id? (a mission's own RBD, to change it), link_id? (a model row of the position or "
                               "an RBD at or below it to fly it on), tree?, clock? operating|calendar, label? ('flight "
                               "hours'), length?, length_unit? (hours, cycles, km, days, weeks, months, years), start? "
                               "('now' | date), calendar? ({linked: true} | {hours_per_day, days_per_week}), "
                               "starting_state? new|today, phases? [{name, duration (length_unit), not_needed?, "
                               "values?, ...}] as change rbd_mission's, adding up to the length}; {rbd_id, refresh: true} gives an "
                               "out-of-date mission's blocks the models in use now."))] = None,
                           ) -> dict[str, Any]:
        """The life models on a position (a functional location, or a position of a product's design): attach a
        saved model, the class's model or a new fit from its history; take one off. The guide's modelling topic
        says how they feed the RCM."""
        from backend.maintenance import position_models as pm
        from backend import fitting

        m = m_for(ctx)
        if action == "unlink":
            return run(m.unlink_position_model, link_id)
        reader = _reader(_caller(ctx))
        if mission is not None:
            return position_mission(ctx, m, reader, position_id, mission)
        chosen = sum(bool(x) for x in (model_id, from_class, fit, prediction is not None, rbd_id, build_rbd, use_link_id,
                                       library_record_id, bind))
        if chosen != 1:
            raise ToolError("Give one of model_id (a saved model), from_class true, fit true, prediction, rbd_id, "
                            "build_rbd true, use_link_id or bind.")
        if bind:
            from backend.maintenance import covariate_positions

            return run(covariate_positions.bind, m, _db(), m.org, reader.read_owners, position_id, bind,
                       failure_mode_ids, note or "", replace_link_id, hazard_ratio)
        if use_link_id:
            return run(m.use_position_model, position_id, use_link_id)
        if library_record_id:
            from backend.maintenance import library_models

            return run(library_models.attach, m, _db(), m.org, position_id, library_record_id, failure_mode_ids,
                       note or "", replace_link_id, owners=reader.read_owners, covariates=covariates,
                       hazard_ratio=hazard_ratio)
        if build_rbd:
            return run(pm.build_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, None, replace_link_id,
                       note or "")
        if rbd_id:
            return run(pm.link_rbd, m, _db(), reader.read_owners, reader.hidden, position_id, rbd_id, note or "",
                       replace_link_id)
        if prediction is not None:
            pr = prediction or {}
            return run(pm.predict_position, m, _db(), reader.read_owners, reader.hidden, position_id,
                       pr.get("environment"), pr.get("mission_time"), pr.get("assign"), True, note or "",
                       replace_link_id, None, pr.get("left_out"))
        if fit:
            if _caller(ctx).get("mcp_plan", "pro") != "pro":
                raise mcp_server.Refusal(mcp_server._pro_only_message("analyse.fit"), "pro_only")
            if data or method or prior:
                from backend.maintenance import fit_life

                try:
                    return run(fit_life.fit, m, _db(), reader.read_owners, reader.hidden, position_id, data or "position",
                               method or "mle", prior, _d(distribution, "weibull"), failure_mode_ids, exclude or [],
                               _d(trust, "guide"), None, True, None, note or "", replace_link_id)
                except fitting.FitError as err:
                    raise ToolError(f"The fit didn't work: {err}") from None
            if baseline or trust:
                return run(pm.bayes_position, m, _db(), reader.read_owners, reader.hidden, position_id, baseline,
                           _d(trust, "guide"), exclude or [], None, True, None, note or "", replace_link_id)
            try:
                return run(pm.fit_position_model, m, _db(), position_id, _d(distribution, "weibull"),
                           failure_mode_ids, _d(scope, "auto"), note or "", replace_link_id, window)
            except fitting.FitError as err:
                raise ToolError(f"The fit didn't work: {err}") from None
        if from_class:
            return run(pm.link_from_class, m, _db(), reader.read_owners, reader.hidden, position_id,
                       failure_mode_ids, note or "", replace_link_id)
        return run(pm.link_saved, m, _db(), reader.read_owners, reader.hidden, position_id,
                   _d(model_type, "model"), model_id, failure_mode_ids, note or "", replace_link_id)

    @tool("maintenance_topology", _WRITE, "Connections, redundancy and the generated RBD", TOPOLOGY)
    def maintenance_topology(action: _choice(TOPOLOGY), ctx: Context, from_id: str | None = None,
                             to_id: str | None = None,
                             kind: Literal["flow", "electrical", "mechanical", "signal", "data", "other"] | None = None,
                             medium: str | None = None, name: str | None = None, rating: str | None = None,
                             realised_by: str | None = None, interface_id: str | None = None,
                             member_ids: list[str] | None = None, k: int | None = None,
                             mode: Literal["active", "standby"] | None = None,
                             standby: Literal["cold", "warm", "hot"] | None = None,
                             group_id: str | None = None, add: list[str] | None = None,
                             remove: list[str] | None = None, position_id: str | None = None,
                             clear_realised_by: bool | None = None, reason: str | None = None,
                             start_probability: float | None = None,
                             dormancy: float | None = None,
                             existing: Literal["open", "copy", "rebuild"] | None = None) -> dict[str, Any]:
        """How positions depend on each other: connections (what passes from one to another) and
        redundancy groups (k of n will do). They drive impact (maintenance get.impact) and the RBD
        generate_rbd makes from a system."""
        m = m_for(ctx)
        if action == "connect":
            return run(m.connect, from_id, to_id, _d(kind, "flow"), medium or "", name or "", rating or "",
                       realised_by)
        if action == "update":
            via = None if clear_realised_by else realised_by if realised_by is not None else ...
            return run(m.update_interface, interface_id, kind, medium, name, rating, via)
        if action == "disconnect":
            return run(lambda: (m.disconnect(interface_id), {"removed": interface_id})[1])
        if action == "reconnect":
            return run(m.reconnect, interface_id)
        if action == "retire_group":
            return run(lambda: (m.retire_group(group_id, reason or ""), {"retired": group_id})[1])
        if action == "restore_group":
            return run(m.restore_group, group_id)
        clear = lambda v: "" if v is not None and v < 0 else v  # noqa: E731 - -1 clears a setting
        if action == "create_group":
            return run(m.create_group, name or "", member_ids, _d(k, 1), _d(mode, "active"), _d(standby, "cold"),
                       start_probability, dormancy)
        if action == "update_group":
            return run(m.update_group, group_id, name, k, mode, standby, add or [], remove or [],
                       clear(start_probability), clear(dormancy))
        if action == "set_duty":
            return run(m.set_duty, group_id, position_id)
        return run(rbd_derive.save, m, _db(), position_id, existing=existing)

    # ---- item classes and the manufacturer register (optional) --------------------------

    Attributes = Annotated[list[dict[str, Any]] | None, Field(description=(
        "The class's own attributes: [{name, unit?, kind?: number | text | choice, options?: [..] for a "
        "choice}], e.g. [{name: 'Flow', unit: 'm3/h'}, {name: 'Shaft seal', kind: 'choice', options: "
        "['mechanical seal', 'packing']}]. kind defaults to number when there's a unit, else text. Classes "
        "inside it inherit them; never repeat an inherited one."))]

    def item_condition(m, action, condition_id, name, parent_id, kind, unit, code, description, move_to_top_level,
                       reason, target_id, value, note, conditions, csv, dry_run, source):
        """maintenance_item_classes' condition actions."""
        if action == "create_condition":
            return run(m.create_condition, name, parent_id, kind, unit or "", code or "", description or "")
        if action == "update_condition":
            kwargs = {k: v for k, v in (("name", name), ("kind", kind), ("unit", unit), ("code", code),
                                        ("description", description)) if v is not None}
            if parent_id or move_to_top_level:
                kwargs["parent_id"] = None if move_to_top_level else parent_id
            return run(m.update_condition, condition_id, **kwargs)
        if action == "retire_condition":
            return run(lambda: (m.retire_condition(condition_id, reason or ""), {"retired": condition_id})[1])
        if action == "restore_condition":
            return run(m.restore_condition, condition_id)
        if action == "apply_condition":
            return run(m.apply_condition, target_id, condition_id, value, note or "")
        if action == "exclude_condition":
            return run(m.exclude_condition, target_id, condition_id, note or "")
        if action == "remove_condition":
            return run(m.remove_condition, target_id, condition_id)
        if (conditions is None) == (csv is None):
            raise ToolError("Give the conditions as JSON (conditions) or CSV text (csv), one of them.")

        def go():
            rows = register_io.rows_from_json(conditions) if conditions is not None else register_io.rows_from_csv(csv)
            return register_io.run(m, rows, _d(dry_run, True), _d(source, "imported"))
        return run(go)

    @tool("maintenance_item_classes", _WRITE, "Item classes and conditions", ITEM_CLASSES)
    def maintenance_item_classes(action: _choice(ITEM_CLASSES), ctx: Context, item_class_id: Annotated[
                                     str | None, Field(description=(
                                         "The class; for assign, 'none' takes the target's class away."))] = None,
                                 name: str | None = None, parent_id: str | None = None, code: str | None = None,
                                 level: Annotated[str | None, Field(description=(
                                     "The user's name for its level, e.g. class, type, subunit, maintainable "
                                     "item."))] = None,
                                 description: str | None = None, attributes: Attributes = None,
                                 move_to_top_level: bool | None = None, reason: str | None = None,
                                 target_id: Annotated[str | None, Field(description=(
                                     "assign: an item or a catalogue part. *_condition: a location, position, "
                                     "item or connection."))] = None,
                                 condition_id: str | None = None,
                                 kind: Annotated[Literal["presence", "value"] | None, Field(description=(
                                     "A condition: presence (default) or value (a number in unit)."))] = None,
                                 unit: str | None = None, value: float | str | None = None,
                                 note: str | None = None,
                                 conditions: Annotated[list[dict[str, Any]] | None, Field(description=(
                                     "import_conditions: [{path: 'Hazardous area > Zone 1', kind?, unit?, code?, "
                                     "description?}]."))] = None,
                                 classes: Annotated[list[dict[str, Any]] | None, Field(description=(
                                     "import, as JSON: [{path: 'Rotating equipment > Pump > Centrifugal', code?, "
                                     "level?, description?, attributes?: [{name, unit?, kind?, options?}]}], or "
                                     "{name, parent?: path} for path, or nested with children: [...]."))] = None,
                                 csv: Annotated[str | None, Field(description=(
                                     "import, as CSV text with a header: path (or name, parent), code, level, "
                                     "description, attributes ('Flow (m3/h); Stages [number]; Seal [choice: "
                                     "mechanical | packing]')."))] = None,
                                 dry_run: bool | None = None, source: str | None = None) -> dict[str, Any]:
        """Item classes (optional): what KIND OF THING items and parts are, as a tree with attributes
        inherited down it (Rotating equipment > Pump > Centrifugal). Not a position's position_class,
        which is the duty and pools life data. Read it with maintenance list.item_classes. Also the
        condition register (Outdoor, Seawater, Zone 1) and what things are exposed to."""
        m = m_for(ctx)
        if action.endswith("_condition") or action == "import_conditions":
            return item_condition(m, action, condition_id, name, parent_id, kind, unit, code, description,
                                  move_to_top_level, reason, target_id, value, note, conditions, csv, dry_run, source)
        if action == "create":
            return run(m.create_item_class, name, parent_id, code or "", level or "", description or "", attributes)
        if action == "update":
            kwargs = {k: v for k, v in (("name", name), ("code", code), ("level", level),
                                        ("description", description)) if v is not None}
            if parent_id or move_to_top_level:
                kwargs["parent_id"] = None if move_to_top_level else parent_id
            return run(m.update_item_class, item_class_id, **kwargs)
        if action == "set_attributes":
            return run(m.set_item_class_attributes, item_class_id, attributes or [])
        if action == "retire":
            return run(lambda: (m.retire_item_class(item_class_id, reason or ""), {"retired": item_class_id})[1])
        if action == "restore":
            return run(m.restore_item_class, item_class_id)
        if action == "assign":
            return run(m.assign_item_class, target_id, none_is_null(item_class_id))
        if action == "import":
            if (classes is None) == (csv is None):
                raise ToolError("Give the classes as JSON (classes) or CSV text (csv), one of them.")

            def go():
                rows = taxonomy.rows_from_json(classes) if classes is not None else taxonomy.rows_from_csv(csv)
                return taxonomy.run(m, rows, _d(dry_run, True), _d(source, "imported"))
            return run(go)
        return run(taxonomy.load_starter, m, _d(dry_run, True))

    @tool("maintenance_manufacturers", _WRITE, "The manufacturer register", MANUFACTURERS)
    def maintenance_manufacturers(action: _choice(MANUFACTURERS), ctx: Context,
                                  manufacturer_id: Annotated[str | None, Field(description=(
                                      "The register entry; for link, 'none' unlinks the target."))] = None,
                                  name: str | None = None, aliases: list[str] | None = None,
                                  add_aliases: list[str] | None = None, remove_aliases: list[str] | None = None,
                                  into_manufacturer_id: str | None = None,
                                  target_id: Annotated[str | None, Field(description=(
                                      "link: an item or a catalogue part."))] = None,
                                  dry_run: bool | None = None, reason: str | None = None) -> dict[str, Any]:
        """The manufacturer register: one entry per maker, tying its spellings together ('KSB',
        'K.S.B.', 'KSB SE & Co. KGaA'). Items and parts keep their typed manufacturer text and link to an
        entry. Find one first with maintenance get.manufacturer_match."""
        m = m_for(ctx)
        if action == "create":
            return run(m.create_manufacturer, name, aliases or [])
        if action == "update":
            return run(m.update_manufacturer, manufacturer_id, name, add_aliases or [], remove_aliases or [])
        if action == "merge":
            return run(m.merge_manufacturers, manufacturer_id, into_manufacturer_id)
        if action == "retire":
            return run(m.retire_manufacturer, manufacturer_id, reason or "")
        if action == "restore":
            return run(m.restore_manufacturer, manufacturer_id)
        if action == "link":
            return run(m.link_manufacturer, target_id, none_is_null(manufacturer_id))
        return run(m.link_manufacturers_by_name, _d(dry_run, True))

    # ---- photos, documents and the workspace -------------------------------------------

    @tool("maintenance_attachments", _WRITE, "Photos, coordinates and documents", ATTACHMENTS)
    def maintenance_attachments(action: _choice(ATTACHMENTS), ctx: Context,
                                target_id: Annotated[str | None, Field(description=(
                                    "photo_link, link_photo, unlink_photo, move_photo: a position, location, "
                                    "item or work order. set_coords: a "
                                    "position, item, location or work order. add_document: an item, "
                                    "position or function."))] = None,
                                upload_id: Annotated[str | None, Field(max_length=64, description=(
                                    "add_document: a PDF sent with change upload_create (purpose document)."))] = None,
                                caption: str | None = None, lat: float | None = None, lon: float | None = None,
                                source: Literal["photo", "manual"] | None = None, photo_id: str | None = None,
                                url: str | None = None, title: str | None = None,
                                kind: Literal["manual", "datasheet", "invoice", "drawing", "certificate",
                                              "other"] | None = None,
                                position_class: str | None = None, document_id: str | None = None,
                                from_id: str | None = None) -> dict[str, Any]:
        """What's attached to the register: photos (added by the user from a phone through a link;
        stored without location or camera details), coordinates, and documents (links or PDFs). To look at a
        photo: maintenance view_photo."""
        m = m_for(ctx)
        if action == "photo_link":
            return run(lambda: link_payload(base_url(ctx), m, m.photo_target(target_id), (caption or "")[:200]))
        if action == "set_coords":
            return run(m.set_coordinates, target_id, lat, lon, _d(source, "manual"))
        if action == "clear_coords":
            return run(m.clear_coordinates, target_id)
        if action == "remove_photo":
            return run(remove_photo_bytes, m, photo_id)
        if action == "update_photo":
            return run(m.update_photo, photo_id, caption)
        if action == "update_doc":
            return run(m.update_document, document_id, title, kind)
        if action == "restore_doc":
            return run(m.restore_document, document_id)
        if action == "link_photo":
            return run(m.link_photo, photo_id, target_id)
        if action == "unlink_photo":
            return run(m.unlink_photo, photo_id, target_id)
        if action == "move_photo":
            return run(m.move_photo, photo_id, target_id, from_id)
        if action == "add_document":
            if bool(url) == bool(upload_id):
                raise ToolError("Give either url (a web address to link) or upload_id (a PDF sent with uploads "
                                "create, purpose document): exactly one.")
            if url:
                return run(m.add_document, url, title or "", _d(kind, "other"), target_id, position_class)
            from backend.services import uploads as uploads_service

            db, uid = _db(), _caller(ctx)["uid"]
            try:
                upload, data = uploads_service.read(db, upload_id, uid)
            except uploads_service.UploadError as err:
                raise ToolError(str(err)) from None
            saved = run(ingest_document, m, data, upload.get("filename") or "", title or "", _d(kind, "other"),
                        target_id, position_class)
            uploads_service.delete(db, upload["_id"])
            return saved
        return run(remove_document_bytes, m, document_id)

    @tool("maintenance_progression", _READ, "Time to the limit for a watched level", PROGRESSION)
    def maintenance_progression(action: _choice(PROGRESSION), ctx: Context, point_id: str | None = None,
                                process: Literal["wiener", "gamma"] | None = None, limit: float | None = None,
                                since: Annotated[str | None, Field(description=(
                                    "ISO 8601 date or time: use only readings from then (e.g. after a renewal)."))] = None,
                                confidence: Annotated[float | None, Field(ge=0.5, le=0.99)] = None,
                                unit_name: str | None = None) -> dict[str, Any]:
        """When a watched band (or any automated condition point) is expected to reach its alarm limit, with the
        uncertainty, and the same readings as a degradation series (see maintenance signals.…)."""
        m = m_for(ctx)
        if action == "time_to_limit":
            return run(m.time_to_limit, point_id, process or "wiener", limit, since, 0.8 if confidence is None else confidence)
        return run(m.progression_series, point_id, since, unit_name)

    @tool("maintenance_rcm", _READ, "How often to do an RCM task", RCM)
    def maintenance_rcm(action: _choice(RCM), ctx: Context, pf_interval: float | None = None,
                        act_time: float | None = None,
                        pf_unit: str | None = None, onset_rate: float | None = None,
                        inspection_cost: float | None = None, found_cost: float | None = None,
                        failure_cost: float | None = None, detection_probability: float | None = None,
                        failure_rate: float | None = None, model_id: str | None = None,
                        distribution_id: str | None = None,
                        params: Annotated[list[dict[str, Any]] | None, Field(description=(
                            "SurPyval names, e.g. [{name: alpha, value: 20}, {name: beta, value: 1.5}]."))] = None,
                        model_unit: str | None = None, target_unavailability: float | None = None,
                        test_cost: float | None = None, repair_cost: float | None = None,
                        demand_rate: float | None = None, consequence_cost: float | None = None,
                        unit: str | None = None, current_interval: float | None = None,
                        current_unit: str | None = None, failure_mode_id: str | None = None,
                        task_id: str | None = None, save_evidence: bool | None = None,
                        model_type: Literal["model", "degradation_model"] | None = None,
                        planned_cost: float | None = None, unplanned_cost: float | None = None,
                        use: bool | None = None,
                        value: Annotated[bool | None, Field(description=(
                            "optimise: true for the task's value against not doing it (read only)."))] = None,
                        months: Annotated[int | None, Field(ge=1, le=120, description=(
                            "optimise with value: the window from today, in months (default 12)."))] = None,
                        as_rule: Annotated[bool | None, Field(description=(
                            "optimise with use: a task on a calendar rule keeps it, at the step nearest the "
                            "answer (its use_rule)."))] = None) -> dict[str, Any]:
        """The interval calculators on an RCM task card: on condition (the P-F calculator) and failure finding.
        save_evidence (with failure_mode_id; task_id: which of its tasks, else its first of the kind): use the
        answer as the app's "Use" does (rcm_apply_interval). optimise: the app's Optimise… on a task
        (task_optimise.py)."""
        from backend.mcp_server import _owners
        from backend.services import models as models_service
        from backend.services import rcm_intervals
        from backend.services.strategy import StrategyError

        m = m_for(ctx)  # Maintenance users only, like the rest of the tool
        if action == "optimise" and value:
            from backend.maintenance import task_value as tv
            from backend.mcp_server import _owners

            return run(tv.value, m, _db(), _owners(_caller(ctx)["uid"]), frozenset(), task_id, months=months,
                       failure_mode_id=failure_mode_id, planned_cost=planned_cost, unplanned_cost=unplanned_cost,
                       model={"type": model_type or "model", "id": model_id} if model_id else None)
        if action == "optimise":
            from backend.maintenance import task_optimise
            from backend.mcp_server import _require_scope

            owners = _owners(_caller(ctx)["uid"])
            args = {"failure_mode_id": failure_mode_id, "planned_cost": planned_cost, "unplanned_cost": unplanned_cost,
                    "pf_interval": pf_interval, "pf_unit": pf_unit, "act_time": act_time,
                    "target_unavailability": target_unavailability,
                    "model": {"type": model_type or "model", "id": model_id} if model_id else None}
            if not use:
                return run(task_optimise.optimise, m, _db(), owners, frozenset(), task_id, **args)
            _require_scope(ctx, "write")  # the call writes: a read-only token can't
            return run(task_optimise.use, m, _db(), owners, frozenset(), _caller(ctx)["uid"], task_id,
                       as_rule=bool(as_rule), **args)
        if save_evidence and not failure_mode_id:
            raise ToolError("save_evidence needs failure_mode_id: the failure mode whose task takes the interval.")
        # The task's own cost (its position's figure, task_costs.py) where a priced call leaves it out:
        # what a check costs (P-F) or a test (failure finding). Said in the answer (task_cost_used).
        task_cost = None
        if task_id and (inspection_cost if action == "pf_interval" else test_cost) is None and (
                (found_cost is not None and failure_cost is not None) if action == "pf_interval"
                else demand_rate is not None):
            try:
                task_cost = m.task_cost(task_id)
            except Exception:  # noqa: BLE001 - an unknown task is refused where it's used, as before
                task_cost = None
            if task_cost and task_cost["amount"] is not None:
                if action == "pf_interval":
                    inspection_cost = task_cost["amount"]
                else:
                    test_cost = task_cost["amount"]
            else:
                task_cost = None
        try:
            if action == "pf_interval":
                inputs = {k: v for k, v in {
                    "pf_interval": pf_interval, "pf_unit": pf_unit, "onset_rate": onset_rate,
                    "inspection_cost": inspection_cost, "found_cost": found_cost, "failure_cost": failure_cost,
                    "detection_probability": detection_probability, "unit": unit,
                    "current_interval": current_interval, "current_unit": current_unit, "act_time": act_time,
                }.items() if v is not None}
                inputs.update(_mode_clock(m, failure_mode_id, pf_unit))
                out = rcm_intervals.on_condition_interval(**inputs)
            else:
                extras = None
                if model_id:
                    if distribution_id or params:
                        raise ToolError("Give model_id or distribution_id + params, not both.")
                    model = models_service.get_model(_db(), model_id, _owners(_caller(ctx)["uid"]))
                    if model is None:
                        raise ToolError("Model not found.")
                    given = rcm_intervals.model_inputs(model)
                    distribution_id, params, extras = given["distribution_id"], given["params"], given["extras"]
                    model_unit = model_unit or given["unit"]
                inputs = {k: v for k, v in {
                    "failure_rate": failure_rate, "distribution_id": distribution_id, "params": params,
                    "model_unit": model_unit, "extras": extras, "target_unavailability": target_unavailability,
                    "test_cost": test_cost, "repair_cost": repair_cost, "demand_rate": demand_rate,
                    "consequence_cost": consequence_cost, "unit": unit, "current_interval": current_interval,
                    "current_unit": current_unit,
                }.items() if v is not None}
                inputs.update(_mode_clock(m, failure_mode_id, model_unit))
                out = rcm_intervals.failure_finding_interval(**inputs)
        except StrategyError as exc:
            raise ToolError(str(exc)) from None
        if task_cost:
            out = {**out, "task_cost_used": {"amount": task_cost["amount"], "source": task_cost["source"]}}
        if not save_evidence:
            return out
        from backend.mcp_server import _require_scope

        _require_scope(ctx, "write")  # the call writes: a read-only token can't
        return {**out, "saved": run(rcm_apply_interval, m, failure_mode_id, task_id, action, inputs, out,
                                    _caller(ctx)["uid"])}

    @tool("maintenance_workspace", _WRITE, "Workspace settings and history import", WORKSPACE)
    def maintenance_workspace(action: _choice(WORKSPACE), ctx: Context,
                              time_zone: Annotated[str | None, Field(description=(
                                  "An IANA name such as 'Australia/Brisbane'; '' clears it (UTC)."))] = None,
                              rows: Annotated[list[dict[str, str]] | None, Field(description=(
                                  "import_history: one row per item per position: {position: 'House > Pool > "
                                  "Pump', class?, item?, serial?, manufacturer?, model?, part number?, fitted?: "
                                  "date, removed?: date, failed?: yes/no, failure mode?}. Column names are "
                                  "matched loosely. With sheet 'tree': list.tree's hierarchy rows, keyed by its "
                                  "field names or the sheet's headings (Path, Name, Tag, Fitted item...)."))] = None,
                              dry_run: bool | None = None,
                              sheet: Annotated[Literal["history", "tree"] | None, Field(description=(
                                  "import_history: history (default) or tree (the asset tree)."))] = None,
                              ) -> dict[str, Any]:
        """The maintenance workspace as a whole: its time zone, and bringing an existing history or tree in."""
        if action == "time_zone":
            user = _caller(ctx)
            m_for(ctx)  # Maintenance is on for this account
            try:
                return {"time_zone": time_zones.set_personal(_db(), user["uid"], time_zone)}
            except time_zones.BadTimeZone as err:
                raise ToolError(str(err)) from None
        if sheet == "tree":
            from backend.maintenance import hierarchy

            def go():
                table = hierarchy.rows_from_records([_tree_row(r) for r in rows or []])
                return hierarchy.run(m_for(ctx), {"hierarchy": table}, _d(dry_run, True))
            return run(go)
        if len(rows) > importer.MAX_ROWS:
            raise ToolError(f"At most {importer.MAX_ROWS} rows at a time.")
        return run(importer.run, m_for(ctx), [{str(k): str(v) for k, v in r.items()} for r in rows],
                   _d(dry_run, True))

    # ---- many changes in one call --------------------------------------------------------

    @tool("maintenance_apply", _WRITE, "Many maintenance changes in one call")
    def maintenance_apply(
            operations: Annotated[list[dict[str, Any]], Field(description=(
                "[{do: '<area>.<action>', args: {the action's arguments}, ref?: 'p1', confirm?: 'its name'}], "
                "in order, at most 200. @ref in any argument is an earlier operation's id (@p1.fitted.item.id: "
                "a field)."))],
            ctx: Context,
            dry_run: Annotated[bool | None, Field(description=(
                "true: check every operation and report what would happen, writing nothing. Default: true "
                "when any operation deletes or there are more than 25, else false."))] = None,
            on_error: Annotated[Literal["stop", "continue"] | None, Field(description=(
                "On a failure during the real run (rare: a change made meanwhile): stop (default) or "
                "continue with the rest."))] = None,
            idempotency_key: Annotated[str | None, Field(description=(
                "A key of your own (up to 64 characters): the same key and operations within 24 hours answer "
                "with the first run's result instead of running again."))] = None) -> dict[str, Any]:
        """Run a list of maintenance write actions as one batch: build a whole branch (a position, its
        functions, functional failures, failure modes, decisions, tasks, parts list, connections), or
        edit and delete many things at once. Each operation is one of the maintenance_<area> tools'
        actions (area = the tool name without maintenance_: positions, fitments, items, failure_modes,
        tasks, proposals, work_orders, packages, failure_reports, products, measurements, locations, parts,
        topology, item_classes, manufacturers, attachments) with its own arguments and error
        texts. Every operation is first checked on a throwaway copy of the workspace: with any failure
        nothing is written. A delete-type
        operation (retire, remove, void, cancel, merge, disconnect, unlink, clear) needs confirm: the
        thing's name as it is now. Answers with each operation's result, counts, the events written and
        undo (the reverse operations). At most 200 operations (50 deletes). How-to and worked examples:
        maintenance guide topic apply."""
        from pydantic import ValidationError

        from backend.maintenance.store import scratch_copy
        from backend.mcp_server import _validation_message

        m = m_for(ctx)
        tables = {name: TABLES[name] for name in TABLES if TABLES[name][0] == "action"}
        try:
            ops = apply_mod.parse(operations, tables)
            if idempotency_key:
                stored = apply_mod.replay(_db(), m.org, idempotency_key, operations)
                if stored is not None:
                    return stored
            for op in ops:
                apply_mod.check_confirm(m, op)
        except apply_mod.BatchRefused as err:
            raise ToolError(str(err)) from None
        dry = _d(dry_run, any(op["do"] in apply_mod.DELETES for op in ops) or len(ops) > apply_mod.AUTO_DRY_RUN_OVER)
        stop = _d(on_error, "stop") == "stop"

        def call(area, action, args):
            name = f"maintenance_{area}"
            try:  # the action's argument types, as the tool's schema has them
                MODELS[name].model_validate({**args, "action": action})
            except ValidationError as exc:
                raise apply_mod.BatchRefused(_validation_message("action", action, exc, {})) from None
            return BODIES[name](action=action, ctx=ctx, **args)

        # The dry pass, on a copy: a failure anywhere refuses the whole batch.
        copy = Maintenance(scratch_copy(m.s, m.org), m.org, m.actor, time_zone=m.time_zone)
        rehearsal = apply_mod.run_pass(ops, call, copy, "stop", dry=True)
        if dry or rehearsal["failed"]:
            out = apply_mod.summarise(ops, rehearsal, True, copy.s.event_count(m.org))
            if rehearsal["failed"]:
                out["detail"] = (f"Nothing was written: {rehearsal['failed']['error']} Fix that operation and "
                                 "send the batch again.")
            elif dry_run is None:
                out["detail"] = ("A dry run (the batch deletes, or has over 25 operations): show the user what "
                                 "would change, then run it again with dry_run false.")
            return out
        before = m.s.event_count(m.org)
        real = apply_mod.run_pass(ops, call, m, "stop" if stop else "continue", dry=False)
        out = apply_mod.summarise(ops, real, False, m.s.event_count(m.org) - before)
        if real["failed"] and stop:
            out["detail"] = (f"Stopped at {real['failed']['error']} The operations before it were applied (undo "
                             "lists their reverse); the rest were skipped.")
        elif real["failed"]:
            out["detail"] = f"{real['failed']['error']} The other operations ran (see results)."
        if idempotency_key:
            apply_mod.remember(_db(), m.org, idempotency_key, operations, out)
        return out

    # ---- the one tool: every area's actions ------------------------------------------

    from mcp.server.mcpserver.utilities.func_metadata import func_metadata
    from mcp.types import CallToolResult
    from pydantic import ValidationError

    from backend.mcp_server import (ACTION_SCHEMAS, LISTED_SCHEMAS, UNLISTED, _listed_description, _listed_schema,
                                    _pointer, _takes, _validation_message, args_tool)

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
        if action in WORK_MANAGEMENT_ACTIONS or action.startswith("work_orders."):
            work_orders_gate()
        try:
            check("action", action, {action: table[action]}, args)
        except ValueError as exc:
            raise ToolError(str(exc) + _pointer("maintenance", action)) from None
        try:
            kwargs = metas[name].validate_arguments({**args, selector: verb} if selector else args)
        except ValidationError as exc:
            raise ToolError(_validation_message("action", action, exc, {}) + _pointer("maintenance", action)) from None
        result = AREAS[name][0](ctx=ctx, **kwargs)
        if isinstance(result, Image):  # a photo: the image itself, with a line saying what it is
            return CallToolResult(content=[result.to_image_content()], structured_content={
                "photo_id": kwargs.get("photo_id"), "size": kwargs.get("size"),
                "note": "The photo is this result's image."})
        return result

    READ_KEYS.update(reads)
    graph_actions = frozenset(GRAPH_TOOL_NAMES)
    # Answered but not listed (the action enum is at its cap): guide topic products names them.
    intro = ("Reliafy Maintenance (the CMMS): positions, locations, classes, items, RCM, tasks, work orders, failure "
             "reports, parts. Start with overview; guide (args {topic}) has the how-tos; apply runs many changes in "
             "one checked call. Arguments go in args: guide(action='maintenance.<action>') lists them.")
    TOOL_NAMES.append("maintenance")
    args_tool("maintenance", _WRITE, "Reliafy Maintenance", "action", intro, table, run_action,
              call_key=lambda kwargs: keys.get(kwargs.get("action"), "maintenance"),
              scope_of=scope_of, tables=TOOL_TABLES)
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
        user = user_of(ctx)
        if not allowed(user):
            return result.model_copy(update={"tools": [t for t in result.tools if t.name not in TOOL_NAMES]})
        schema, text = listings[(graph_query_allowed(user), work_management_on())]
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
        if ctx.method in ("initialize", "server/discover") and isinstance(result, dict) \
                and allowed(user_of(ctx)):
            section = mcp_guide.INSTRUCTIONS
            if not work_management_on():
                section = f"{section}{mcp_guide.WORK_MANAGEMENT_OFF_INSTRUCTIONS}"
            if graph_query_allowed(user_of(ctx)):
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
    lowlevel = mcp._lowlevel_server
    if "tools/list" in _ORIGINAL:
        lowlevel._request_handlers["tools/list"] = _ORIGINAL.pop("tools/list")
    if "middleware" in _ORIGINAL:
        middleware = _ORIGINAL.pop("middleware")
        if middleware in lowlevel.middleware:
            lowlevel.middleware.remove(middleware)
