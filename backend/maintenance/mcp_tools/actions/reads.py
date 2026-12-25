"""The maintenance tool's reads: ``overview``, ``guide``, ``get.<kind>``, ``list.<kind>`` and
``view_photo``.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context, Image
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance import forecast, loop, mcp_guide, taxonomy
from backend.maintenance import conditions as register_io
from backend.maintenance.access import graph_query_allowed
from backend.maintenance.mcp_helpers import _d, _lean_rcm
from backend.maintenance.mcp_tables import GET_KINDS, LIST_KINDS
from backend.maintenance.mcp_tools.shared import base_url, m_for, run, work_orders_gate
from backend.maintenance.runtime import document_link, photo_links, served_photo
from backend.maintenance.service import summary, work_management_on
from backend.mcp.auth import _caller
from backend.mcp.context import _db, _reader
from backend.mcp_actions import choice as _choice


def maintenance_overview(ctx: Context) -> dict[str, Any]:
    """The maintenance workspace at a glance: counts, the tree of positions (the functional
    hierarchy, each with what's fitted, its task count, next due date and open work orders, and
    status and inside: overdue, open work and alarms on it and everything below it),
    tasks due in the next 30 days, open work orders, critical_spares (critical spares below the
    minimum their position keeps on hand), package_limits (tasks a package visits later than their own
    limits allow, not accepted yet), time_zone (IANA name; null = UTC, unset) and today (the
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
        on = work_management_on(m)
        due, wos = (m.due_tasks(30), m.work_orders("open")) if on else ([], [])
        return {"summary": summary(m), "time_zone": m.time_zone, "today": m.today(), "tree": m.tree(),
                "due": due, "open_work_orders": wos, "late": m.late_counts(wos, due),
                "critical_spares": m.critical_spares_short(), "package_limits": m.package_limit_alerts()}
    return run(read)

# "graph" is a topic only for the people who may run graph queries: listed
# tools hide it from everyone else's schema (list_tools below), and the call
# refuses it.
Topic = Literal[(*mcp_guide.TOPICS, "graph")]  # type: ignore[valid-type]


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
    them), approvals (a team's own rules on which changes wait, and for whom), apply (many changes in one call: build a branch, bulk
    edit, delete with confirm, undo). Read the one you need before a task you haven't done here yet."""
    m = m_for(ctx)  # Maintenance is on for this account
    pages = dict(mcp_guide.TOPICS)
    if not work_management_on(m):
        pages.pop("run", None)
        pages["plan"] = (pages["plan"][0], pages["plan"][1] + mcp_guide.PLAN_WITHOUT_WORK_MANAGEMENT)
    if graph_query_allowed(_caller(ctx)):
        pages["graph"] = mcp_guide.GRAPH_TOPIC
    topics = {name: summary_ for name, (summary_, _) in pages.items()}
    if topic is None:
        return {"topics": topics}
    if topic == "run":
        work_orders_gate(ctx)
    if topic not in pages:
        raise ToolError(f"Unknown topic {topic!r}: the topics are {', '.join(pages)}.")
    return {"topic": topic, "guide": pages[topic][1], "topics": topics}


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
                    start: Annotated[str | None, Field(description="forecast: the window's first day. downtime: the first day.")] = None,
                    end: Annotated[str | None, Field(description="downtime: the last day.")] = None,
                    working_at_start: Annotated[bool | None, Field(description=(
                        "forecast, with start: true takes every item in place today as working then."))] = None,
                    plan_whatif: Annotated[dict[str, Any] | None, Field(description=(
                        "forecast: {plan, from?, position_id?}, unsaved."))] = None,
                    hours_per_day: float | None = None,
                    leave_out: Annotated[list[str] | None, Field(description=(
                        "spares_year, package_parts: task ids taken off their next visit."))] = None,
                    layers: Annotated[bool | None, Field(description=(
                        "package: true for its layered visits in place of the package record."))] = None,
                    light_task_id: str | None = None, deep_task_id: str | None = None,
                    change: Annotated[dict[str, Any] | None, Field(description=(
                        "task_impact: what changes on the task, as tasks.update takes it, or {retire: true}; "
                        "package and take_off as tasks.settle takes them, to see it with the follow-up."))] = None,
                    changes: Annotated[list[dict[str, Any]] | None, Field(description=(
                        "task_impact: several changes, made in order."))] = None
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
    if kind == "task_impact":
        return run(m.task_impact, rid, change, changes, _d(months, 12))
    if kind == "downtime":
        return run(m.downtime, rid, start, end)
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
                       start, plan_whatif, bool(working_at_start))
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
            "design_rollup": m.design_rollup, "support_fit": m.fit_support,
            "package_strategy": m.package_strategy, "approval": m.approval_request,
            "visit": m.visit, "visit_history": m.visit_history,
            "service_return": m.service_return, "working_days": m.working_days}[kind]
    return run(read, rid)


def maintenance_list(kind: _choice(LIST_KINDS), ctx: Context,
                     status: Annotated[Literal["open", "planned", "in_progress", "waiting", "closed", "cancelled",
                                               "pending", "accepted", "rejected", "superseded", "all", "active",
                                               "paused", "retired", "reported", "investigating",
                                               "corrective_action", "verifying", "approved", "sent_back",
                                               "withdrawn"] | None,
                                       Field(description=(
                                           "work_orders: open (every one not done), planned, in_progress, "
                                           "waiting, closed or cancelled. proposals: pending (default), "
                                           "accepted, rejected, superseded or all. packages: active, paused, "
                                           "retired or all. failure_reports: open, one status, or all "
                                           "(default). approvals: waiting, approved, rejected, sent_back or "
                                           "withdrawn."))] = None,
                     location_id: str | None = None,
                     item_class_id: Annotated[str | None, Field(description=(
                         "Only this item class or one inside it; 'none' for those with no class."))] = None,
                     manufacturer_id: Annotated[str | None, Field(description=(
                         "Only this manufacturer's; 'none' for those with no manufacturer linked."))] = None,
                     target_id: str | None = None, include_unlisted: bool | None = None,
                     format: Annotated[Literal["tree", "json", "csv", "sheet"] | None, Field(description=(
                         "failure_reports: sheet, the rows of import_history's failure_reports sheet."))] = None,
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
                         "product."))] = None,
                     figure: Literal["visits", "overdue", "work", "repair", "downtime", "cost", "put_off", "parts"] | None = None,
                     part: Annotated[str | None, Field(description="performance: one part of the figure (on_time, late...).")] = None,
                     month: str | None = None, asset_id: str | None = None, key: str | None = None,
                     person: str | None = None) -> dict[str, Any]:
    """Lists and reports across the maintenance workspace, by kind."""
    m = m_for(ctx)
    statuses = {"work_orders": ("open", "planned", "in_progress", "waiting", "closed", "cancelled"),
                "proposals": ("pending", "accepted", "rejected", "superseded", "all"),
                "packages": ("active", "paused", "retired", "all"),
                "approvals": ("waiting", "approved", "rejected", "sent_back", "withdrawn"),
                "failure_reports": ("open", "reported", "investigating", "corrective_action", "verifying",
                                    "closed", "rejected", "no_fault_found", "all")}
    if status is not None and status not in statuses[kind]:
        raise ToolError(f"kind '{kind}' takes status {', '.join(statuses[kind])}.")
    if kind == "events":
        try:
            seq = None if since is None else int(since)
        except ValueError:
            raise ToolError("events: since is a seq (a whole number).") from None
        from backend.maintenance.imports.events import brief

        return {"events": brief(run(m.s.events, m.org, _d(limit, 100), seq, type or None))}
    if kind == "failure_reports" and format == "sheet":
        from backend.maintenance import report_import
        from backend.mcp_server import DATA_NOTICE

        found = run(m.failure_reports, position_id, _d(below, True), location_id, item_id, status, consequence,
                    failure_mode_id, part_id, since, until, q, _d(sort, "oldest"), _d(limit, 500), _d(offset, 0))
        rows = run(report_import.export_rows, m, [r["id"] for r in found["reports"]])
        return {"data_notice": DATA_NOTICE, "sheet": report_import.SHEET, "columns": list(report_import.COLUMNS),
                "rows": rows, "total": found["total"]}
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
    if kind == "approvals":
        return run(m.approvals, status, _d(limit, 100))
    if kind == "performance":
        work_orders_gate(ctx)
        if figure is None:
            if part or month or asset_id or key or person:
                raise ToolError("part, month, asset_id, key and person narrow a figure's rows: say which figure.")
            read = run(m.performance, since, until, position_id, location_id)
            return {**read, "assets": read["assets"][:_d(limit, 50)]}
        return run(m.performance_rows, figure, since, until, position_id, location_id, part=part, month=month,
                   asset_id=asset_id, key=key, person=person, limit=_d(limit, 100), offset=_d(offset, 0))
    if kind == "products":
        return run(m.products)
    if kind == "import_profiles":
        from backend.maintenance.imports import kinds as import_kinds

        return {"profiles": run(m.import_profiles), "kinds": [k.view() for k in import_kinds.KINDS.values()]}
    if kind == "product_items":
        return run(m.product_items, product_id)
    if kind == "items_overview":
        return run(m.items_overview, product_id, item_class_id, q, _d(limit, 100), _d(offset, 0))
    if kind == "rcm_gaps":
        from backend.maintenance import rcm_graph

        sheet = run(m.rcm_worksheet, target_id, "below") if target_id else run(m.rcm_all)
        return rcm_graph.gaps(rcm_graph.resolve(_db(), sheet, _reader(_caller(ctx)).read_owners))
    if kind == "work_orders":
        work_orders_gate(ctx)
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
    if kind == "webhooks":
        from backend.services import webhooks

        return {"webhooks": [webhooks.public(d, manager=False) for d in webhooks.endpoints(_db(), m.org)]}
    return run(m.spares_cover, bool(include_unlisted))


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
