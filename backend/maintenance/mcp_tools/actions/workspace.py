"""``workspace.<action>`` (settings and the history import) and ``apply`` (many changes in one
checked call).
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.auth import upsert_user
from backend.maintenance import apply as apply_mod
from backend.maintenance import importer
from backend.maintenance.approvals import gate
from backend.maintenance.mcp_helpers import _d, _tree_row
from backend.maintenance.mcp_tables import TABLES, WORKSPACE
from backend.maintenance.mcp_tools.registry import BODIES, MODELS
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.maintenance.service import Maintenance
from backend.mcp.auth import _caller
from backend.mcp.context import _db
from backend.mcp_actions import choice as _choice
from backend.services import time_zones


def maintenance_workspace(action: _choice(WORKSPACE), ctx: Context,
                          time_zone: Annotated[str | None, Field(description=(
                              "An IANA name such as 'Australia/Brisbane'; '' clears it (UTC)."))] = None,
                          work_orders: Annotated[bool | None, Field(description=(
                              "Whether the workspace uses work orders."))] = None,
                          rows: Annotated[list[dict[str, str]] | None, Field(description=(
                              "import_history: one row per item per position: {position: 'House > Pool > "
                              "Pump', class?, item?, serial?, manufacturer?, model?, part number?, fitted?: "
                              "date, removed?: date, failed?: yes/no, failure mode?}. Column names are "
                              "matched loosely. With sheet 'tree': list.tree's hierarchy rows, keyed by its "
                              "field names or the sheet's headings (Path, Name, Tag, Fitted item...)."))] = None,
                          dry_run: bool | None = None,
                          sheet: Annotated[Literal["history", "tree", "failure_reports"] | None, Field(description=(
                              "import_history: history (default), tree (the asset tree) or failure_reports (past "
                              "reports, one a row; columns: maintenance guide topic failures)."))] = None,
                          ) -> dict[str, Any]:
    """The maintenance workspace as a whole: its time zone, whether it uses work orders, and bringing an
    existing history or tree in."""
    if action == "work_orders":
        return run(m_for(ctx).set_work_orders, work_orders)
    if action == "time_zone":
        user = _caller(ctx)
        m_for(ctx)  # Maintenance is on for this account
        db = _db()
        if db.users.find_one({"_id": user["uid"]}, {"_id": 1}) is None:
            # The app never opened yet (a self-hosted one set up by an agent first): without the
            # profile to keep it on, the zone would be answered as set and lost.
            upsert_user(db, user)
        try:
            return {"time_zone": time_zones.set_personal(db, user["uid"], time_zone)}
        except time_zones.BadTimeZone as err:
            raise ToolError(str(err)) from None
    if sheet == "tree":
        from backend.maintenance import hierarchy

        def go():
            table = hierarchy.rows_from_records([_tree_row(r) for r in rows or []])
            return hierarchy.run(m_for(ctx), {"hierarchy": table}, _d(dry_run, True))
        return run(go)
    if sheet == "failure_reports":
        from backend.maintenance import report_import
        from backend.maintenance.ops.failure_reports import report_by

        return run(report_import.run, m_for(ctx), [{str(k): str(v) for k, v in r.items()} for r in rows or []],
                   _d(dry_run, True), report_by(None, _caller(ctx)))
    if len(rows) > importer.MAX_ROWS:
        raise ToolError(f"At most {importer.MAX_ROWS} rows at a time.")
    return run(importer.run, m_for(ctx), [{str(k): str(v) for k, v in r.items()} for r in rows],
               _d(dry_run, True))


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

    from backend.maintenance.plan_drafts import Trial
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
        held = None if rehearsal["failed"] else gate.foresee(m, Trial(m, copy, ops, rehearsal), operations)
        if held:
            out["needs_approval"] = held
        return out

    def write(approval):
        before = m.s.event_count(m.org)
        real = apply_mod.run_pass(ops, call, m, "stop" if stop else "continue", dry=gate.rehearsing(m))
        return real, m.s.event_count(m.org) - before

    # Written, unless a rule holds what the dry pass did (approvals/gate.py).
    real, events = gate.decide(m, Trial(m, copy, ops, rehearsal), operations, write)()
    out = apply_mod.summarise(ops, real, False, events)
    if real["failed"] and stop:
        out["detail"] = (f"Stopped at {real['failed']['error']} The operations before it were applied (undo "
                         "lists their reverse); the rest were skipped.")
    elif real["failed"]:
        out["detail"] = f"{real['failed']['error']} The other operations ran (see results)."
    if idempotency_key:
        apply_mod.remember(_db(), m.org, idempotency_key, operations, out)
    return out
