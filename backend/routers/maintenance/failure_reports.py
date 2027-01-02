"""Failure reports: what failed, and what was done about it."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.ops.failure_reports import report_by
from backend.maintenance.report_requests import named
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance_write, tree_maintenance, tree_maintenance_write, router, _run, WORK_ORDERS


# ---- failure reports: what failed, and what was done about it ---------------------------

def _who(ctx: AccessCtx, body: dict | None = None) -> str:
    """Who makes a change on a failure report: the signed-in user's name or email; a
    name in the body is kept with who entered it (see ``report_by``)."""
    return report_by((body or {}).get("by"), ctx.user)


@router.get("/failure-reports")
def list_failure_reports(position_id: str | None = None, below: str = "1", location_id: str | None = None,
                         item_id: str | None = None, status: str | None = None, consequence: str | None = None,
                         failure_mode_id: str | None = None, part_id: str | None = None, since: str | None = None,
                         until: str | None = None, q: str | None = None, sort: str = "newest", limit: int = 100,
                         offset: int = 0, m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The failure reports in a scope: a position (below=1: every position inside it too), a
    location, an item, or the whole workspace; filtered, sorted and paged, with counts by status."""
    return _run(m.failure_reports, position_id=position_id or None, below=below not in ("0", "false", "no", ""),
                location_id=location_id or None, item_id=item_id or None, status=status or None,
                consequence=consequence or None, failure_mode_id=failure_mode_id or None, part_id=part_id or None,
                since=since or None, until=until or None, q=q or None, sort=sort or "newest", limit=limit,
                offset=offset)


@router.get("/failure-reports/unreported")
def unreported_failures(position_id: str, since: str | None = None, until: str | None = None, limit: int = 20,
                        session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The failures recorded at a position and inside it that no report was filed for, newest first, each with
    the name of who recorded it."""
    from backend.maintenance import failure_ranking as fr

    def read() -> dict:
        found = fr.unreported_failures(m, position_id, since or None, until or None, limit)
        names = {uid: named(session, ctx, uid) for uid in {x["by"] for x in found["failures"]} if uid}
        return {**found, "failures": [{**x, "by": names.get(x["by"])} for x in found["failures"]]}

    return _run(read)


@router.get("/failure-ranking")
def failure_ranking(position_id: str, group_by: str = "position", rank_by: str = "failures",
                    window: str | None = None, since: str | None = None, until: str | None = None,
                    m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """The failures below a position ranked (FRACAS): by position, part or failure mode; by
    failures, rate, downtime or cost; over the last 12 months, all, or since / until."""
    from backend.maintenance import failure_ranking as fr

    return _run(fr.failure_ranking, m, position_id, group_by or "position", rank_by or "failures",
                window or None, since or None, until or None)


@router.post("/failure-reports")
def file_failure_report(body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                        m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A failure report at a position: title (what happened), description, occurred_on (default today),
    found_by, consequence, failure_mode_id or failure_mode_text, item_id (default: the item fitted there that day);
    to_look_at true: something noticed that may not be a failure, counted as none until it's confirmed."""
    return _run(m.file_failure_report, body.get("position_id"), body.get("title"), body.get("description", ""),
                body.get("occurred_on"), body.get("found_by", ""), body.get("consequence"),
                body.get("failure_mode_id"), body.get("failure_mode_text"), body.get("item_id"), by=_who(ctx, body),
                to_look_at=body.get("to_look_at") is True)


@router.get("/failure-reports/{report_id}")
def get_failure_report(report_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                       m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """One report in full: facts, item snapshot, investigation, corrective actions, verification,
    repeat_check, history, photos and can.close. you: the name what you do on it is recorded under;
    fitted_since.recorded_by: the name of who recorded the replacement."""
    from backend.maintenance import failure_ranking as fr

    def read() -> dict:
        out = {**m.failure_report(report_id), "you": _who(ctx, {})}
        since = out["fitted_since"]
        if since:
            who = fr.put_in(m, {since["fitment_id"]}).get(since["fitment_id"])
            out["fitted_since"] = {**since, "recorded_by": named(session, ctx, who) if who else None}
        return out

    return _run(read)


@router.patch("/failure-reports/{report_id}")
def update_failure_report(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                          m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Change a report's own fields (title, description, occurred_on, found_by, consequence,
    failure_mode_id / failure_mode_text, item_id) while it's open."""
    changes = {k: v for k, v in body.items() if k != "by"}
    return _run(lambda: m.update_failure_report(report_id, by=_who(ctx, body), **changes))


@router.post("/failure-reports/{report_id}/status")
def set_failure_report_status(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                              m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Move it along: {status, note?, duplicate_of?, tested_with?, without_check?}. closed needs a verification that
    worked, or without_check (why it's closed without one);
    rejected and no_fault_found need a note (the reason; the finding)."""
    return _run(m.set_failure_report_status, report_id, body.get("status"), body.get("note", ""),
                body.get("duplicate_of"), body.get("tested_with", ""), by=_who(ctx, body),
                without_check=body.get("without_check") or "")


@router.put("/failure-reports/{report_id}/investigation")
def investigate_failure_report(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                               m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """The investigation: {notes?, root_cause_category?, root_cause?, whys?} (a field left out keeps its value).
    base: those fields as the caller read them; 409 when someone else has changed one of them since."""
    return _run(m.investigate_failure_report, report_id, body.get("notes"), body.get("root_cause_category"),
                body.get("root_cause"), body.get("whys"), by=_who(ctx, body), base=body.get("base"))


@router.post("/failure-reports/{report_id}/actions")
def add_corrective_action(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                          m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A corrective action: {what, owner?, due?, work_order_id?, work_order_ref?}."""
    return _run(m.add_corrective_action, report_id, body.get("what"), body.get("owner", ""), body.get("due"),
                body.get("work_order_id"), body.get("work_order_ref", ""), by=_who(ctx, body))


@router.patch("/failure-reports/{report_id}/actions/{action_id}")
def update_corrective_action(report_id: str, action_id: str, body: dict = Body(...),
                             ctx: AccessCtx = Depends(get_access),
                             m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Change one corrective action: what, owner, due, status (open / done / dropped), done_on,
    work_order_id, work_order_ref."""
    changes = {k: v for k, v in body.items() if k != "by"}
    return _run(lambda: m.update_corrective_action(report_id, action_id, by=_who(ctx, body), **changes))


@router.post("/failure-reports/{report_id}/actions/{action_id}/work-order", dependencies=WORK_ORDERS)
def raise_action_work_order(report_id: str, action_id: str, body: dict | None = Body(None),
                            ctx: AccessCtx = Depends(get_access),
                            m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """Raise a corrective work order for one corrective action, linked to it; returns the report."""
    return _run(m.raise_action_work_order, report_id, action_id, by=_who(ctx, body or {}))


@router.put("/failure-reports/{report_id}/verification")
def verify_failure_report(report_id: str, body: dict = Body(...), ctx: AccessCtx = Depends(get_access),
                          m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Did it work? {result: worked | not_worked | unclear, notes?, verified_on?}."""
    return _run(m.verify_failure_report, report_id, body.get("result"), body.get("notes", ""),
                body.get("verified_on"), by=_who(ctx, body))
