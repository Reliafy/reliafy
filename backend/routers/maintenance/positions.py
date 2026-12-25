"""Positions: creating and fitting them, their tasks and failure modes."""

from __future__ import annotations

from fastapi import Body, Depends
from fastapi.responses import JSONResponse

from backend.db import get_session
from backend.maintenance.service import Maintenance
from backend.services.access import AccessCtx, get_access
from backend.routers.maintenance._base import maintenance_write, tree_maintenance, tree_maintenance_write, router, _run


# ---- positions -----------------------------------------------------------------------

@router.post("/positions")
def create_position(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A position; location_id (optional) says where it physically is, operating_context
    (optional) how it's used."""
    return _run(m.create_position, body.get("name"), body.get("tag", ""), body.get("parent_id"),
                body.get("position_class", ""), body.get("description", ""), body.get("location_id"),
                body.get("operating_context", ""))


@router.get("/positions/{position_id}")
def get_position(position_id: str, session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                 m: Maintenance = Depends(tree_maintenance)) -> JSONResponse:
    """A position, with ``ages``: each attached life's fitted item's age now in its own unit (from the
    nearest counter in that unit, the asset's included; position_models.ages_now), and ``recorded_by`` on
    ``fitted``: the name of who recorded that item going in (None when the log doesn't say)."""
    from backend.maintenance import failure_ranking as fr, position_models as pm
    from backend.maintenance.report_requests import named

    def go():
        out = m.position(position_id)
        out["ages"] = pm.ages_now(m, pm.fetcher(session, ctx.read_owners, ctx.hidden), position_id)
        if out["fitted"]:
            who = fr.put_in(m, {out["fitted"]["id"]}).get(out["fitted"]["id"])
            out["fitted"] = {**out["fitted"], "recorded_by": named(session, ctx, who) if who else None}
        return out
    return _run(go)


@router.patch("/positions/{position_id}")
def update_position(position_id: str, body: dict = Body(...),
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Change a position; location_id sets where it is (null: it inherits its parent's)."""
    def go():
        m.update_position(position_id, **{k: body[k] for k in
                                          ("name", "tag", "position_class", "description", "operating_context",
                                           "parent_id", "location_id") if k in body})
        return m.position(position_id)
    return _run(go)


@router.post("/positions/{position_id}/never-fails")
def set_never_fails(position_id: str, body: dict = Body(...), session=Depends(get_session),
                    m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """{never_fails: true}: the position never fails (a frame: it always works), so it wants no life
    model and its RBD block is Working (in the RBD made from its parent's structure and its missions
    too, where the block has no model); false: it can fail again."""
    from backend.maintenance import position_models as pm

    return _run(pm.set_never_fails, m, session, position_id, body.get("never_fails", True))


@router.post("/positions/{position_id}/fit")
def fit(position_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    return _run(m.fit, position_id, body.get("item_id"), body.get("new_item"), body.get("on"),
                body.get("from_precision"), bool(body.get("date_unknown")), True)


@router.post("/setup/add-several")
def add_several(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Add several (#1007): positions inside parent_id named from pattern ("Motor {n}") x count, from
    start; or from names, a list ("Engine", "Pump"). position_class, tag_pattern optional. dry_run (default
    true) only lists the names."""
    return _run(m.add_several_positions, body.get("parent_id"), body.get("pattern"), body.get("count"),
                body.get("start", 1), body.get("position_class") or "", body.get("tag_pattern") or "",
                body.get("dry_run", True) is not False, body.get("names"))


@router.post("/setup/add-several/undo")
def undo_add_several(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Take back an Add several: position_ids, as its answer gave them."""
    return _run(m.undo_add_several, body.get("position_ids"))


@router.post("/positions/{position_id}/backup")
def add_backup(position_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Add a backup…: copies of the position beside it, total in all (the original included), and the
    redundancy set they make with it (mode active: any 1 running; standby: duty and cold standby), or
    one more member of the set it's in. dry_run (default true) only lists the names."""
    return _run(m.add_backup, position_id, body.get("total", 2), body.get("mode") or "active",
                body.get("dry_run", True) is not False)


@router.post("/setup/backup/undo")
def undo_add_backup(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Take back an Add a backup: position_ids, group_id and created, as its answer's undo gave them."""
    return _run(m.undo_add_backup, body.get("position_ids"), body.get("group_id"), bool(body.get("created")))


@router.post("/setup/fit-every-empty")
def fit_every_empty(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Fit every empty position new (#1007): a new item fitted on `on` to every empty position inside
    root_id (a built item's top, a position or a place). leaves_only, name_from (position | class),
    from_precision optional. dry_run (default true) only lists them."""
    return _run(m.fit_every_empty, body.get("root_id"), body.get("on"), body.get("from_precision"),
                bool(body.get("leaves_only")), body.get("name_from") or "position",
                body.get("dry_run", True) is not False)


@router.post("/setup/fit-every-empty/undo")
def undo_fit_every_empty(body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Take back a Fit every empty position: fitments [{fitment_id, item_id}], as its answer gave them."""
    return _run(m.undo_fit_every_empty, body.get("fitments"))


@router.post("/positions/{position_id}/remove")
def remove(position_id: str, body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A failure names its mode by failure_mode_id, or in words (failure_mode_text)."""
    return _run(m.remove, position_id, body.get("on"), body.get("reason"), body.get("failure_mode_id"),
                body.get("failure_mode_text"), body.get("to_precision"))


@router.post("/positions/{position_id}/replace")
def replace(position_id: str, body: dict = Body(default={}), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """Replace the fitted item, a renewal (the Explorer's Replace…): on, reason (failure with
    failure_mode_id or failure_mode_text, planned or other), item_id or new_item {name, serial, ...}
    (neither: named after what it replaces), notes. With work management on, recorded as a work
    order closed at once with a replace action. Agents do the same with work_orders open and close (a replace action), or fitments remove then fit."""
    new_item = body.get("new_item") if isinstance(body.get("new_item"), dict) else None
    return _run(m.replace, position_id, body.get("on"), body.get("reason"), body.get("failure_mode_id"),
                body.get("failure_mode_text"), body.get("item_id"), new_item, body.get("notes") or "")


@router.post("/positions/{position_id}/past-fitments")
def add_past_fitment(position_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A past fitment into the position's history: start, end, reason, an item (item_id or new_item)."""
    return _run(m.add_past_fitment, position_id, body.get("start"), body.get("end"), body.get("reason"),
                body.get("item_id"), body.get("new_item"), body.get("failure_mode_id"), body.get("failure_mode_text"),
                body.get("from_precision"), body.get("to_precision"), body.get("note", ""))


def _create_task(m: Maintenance, body: dict, **subject) -> JSONResponse:
    return _run(m.create_task, subject.pop("position_id", None), body.get("name"), body.get("interval"),
                body.get("unit") or "months", body.get("outcome"), body.get("also_interval"), body.get("also_unit"),
                body.get("point_id"), body.get("instructions", ""), body.get("checklist"),
                body.get("source") or "manual", body.get("reference", ""), body.get("failure_mode_id"),
                body.get("last_done"), body.get("trade", ""), while_stored=body.get("while_stored"),
                include_positions=body.get("include_positions"), failure_mode_ids=body.get("failure_mode_ids"),
                trigger=body.get("trigger"), start=body.get("start"), rule=body.get("rule"),
                counts_from=body.get("counts_from"), **subject)


@router.post("/positions/{position_id}/tasks")
def create_task(position_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A scheduled task added by hand (not from an RCM decision), on the position: it stays with the job."""
    return _create_task(m, body, position_id=position_id)


@router.post("/items/{item_id}/tasks")
def create_item_task(item_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A task on an item: it follows the serial number wherever it goes (while_stored: run or pause)."""
    return _create_task(m, body, item_id=item_id)


@router.post("/locations/{location_id}/tasks")
def create_location_task(location_id: str, body: dict = Body(...),
                         m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A task on a location (a round, an area inspection), by the calendar; include_positions lists
    the positions there on its work orders."""
    return _create_task(m, body, location_id=location_id)


@router.post("/positions/{position_id}/failure-modes")
def add_failure_mode(position_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """A failure mode; functional_failure_id puts it under one of the position's functional failures,
    function_id (and no functional failure) directly under one of its functions."""
    return _run(m.add_failure_mode, position_id, body.get("text"), body.get("function", ""), body.get("failure", ""),
                body.get("consequence", ""), body.get("functional_failure_id"), body.get("function_id"))


@router.patch("/failure-modes/{mode_id}")
def update_failure_mode(mode_id: str, body: dict = Body(...), m: Maintenance = Depends(tree_maintenance_write)) -> JSONResponse:
    """The mode's words and RCM analysis (text, function, failure, consequence, effects, notes), its
    FME(C)A fields (fmea.FIELDS: severity, occurrence, detection, cause, the effects, the recommended
    action, the criticality figures; null clears one) and what a failure costs (failure_cost,
    downtime_hours, downtime_rate; null clears one: failure_costs.py). With any FME(C)A field the answer
    carries rpn, ap and cm; with a cost, costs."""
    from backend.maintenance import fmea, fmea_read

    def go():
        from backend.maintenance import failure_costs

        words = {k: body[k] for k in ("text", "function", "failure", "consequence", "effects", "notes") if k in body}
        scores = {k: body[k] for k in fmea.FIELDS if k in body}
        costs = {k: body[k] for k in failure_costs.FIELDS if k in body}
        out = m.update_failure_mode(mode_id, **words) if words or not (scores or costs) else None
        if scores:
            out = {**(out or m._mode_view(m._get(mode_id, "FailureMode"))),
                   **fmea_read.answer(m, m.score_failure_mode(mode_id, scores))}
        if costs:
            out = {**(out or m._mode_view(m._get(mode_id, "FailureMode"))), "costs": m.set_mode_costs(mode_id, **costs)}
        return out
    return _run(go)
