"""Who does the work and how urgent it is (maintenance/assigned.py): the people to pick from, My work,
several work orders changed at once, who usually does a task or a package, and usual hourly rates."""

from __future__ import annotations

from fastapi import Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from backend.maintenance.service import Maintenance
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run, WORK_ORDERS


def rates_write(m: Maintenance = Depends(maintenance_write)) -> Maintenance:
    """For somebody's hourly rate: as maintenance_write, and refused to a team's member who doesn't run it."""
    if m.people is None or not m.people.runs:
        raise HTTPException(status_code=403, detail="Only the team's owner or an administrator sets hourly rates.")
    return m


@router.get("/people", dependencies=WORK_ORDERS)
def list_people(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The people to pick from, and those who have left the team with work still in their name. Usual hourly
    rates are in it only for whoever runs the workspace. MCP and CLI: maintenance people_data.team."""
    return _run(m.team)


@router.post("/people/hand-over", dependencies=WORK_ORDERS)
def hand_over(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{uid, to: {uid} | {name} | {group_id} | null}: everything one person has goes to another, or to nobody.
    MCP and CLI: maintenance people.hand_over."""
    return _run(m.hand_over, body.get("uid"), body.get("to"))


@router.put("/people/{uid}/rate", dependencies=WORK_ORDERS)
def set_usual_rate(uid: str, body: dict = Body(...), m: Maintenance = Depends(rates_write)) -> JSONResponse:
    """{rate}: a member's usual hourly rate from today (null: none). MCP and CLI: maintenance people.set_rate."""
    return _run(m.set_usual_rate, uid, body.get("rate"))


@router.get("/my-work", dependencies=WORK_ORDERS)
def my_work(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The open work orders the caller is on, or that are for a group they're in: late, this week and later. MCP and CLI: maintenance
    people_data.my_work."""
    return _run(m.my_work)


@router.get("/usual/{target_id}", dependencies=WORK_ORDERS)
def get_usual(target_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Who usually does a task or a package, its priority, and the open jobs raised from it. MCP and CLI:
    maintenance people_data.usual."""
    return _run(m.usual, target_id)


@router.put("/usual/{target_id}", dependencies=WORK_ORDERS)
def set_usual(target_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{people?: [{uid} | {name} | {group_id}], priority?, open_jobs?}: open_jobs true changes the open jobs that haven't
    started too. MCP and CLI: maintenance people.set_usual."""
    return _run(m.set_usual, target_id, body.get("people"), body.get("priority"), body.get("open_jobs") is True)


@router.post("/work-orders/assign", dependencies=WORK_ORDERS)
def assign_work_orders(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{work_order_ids, people: [{uid} | {name}]}: the lead first, up to nine others; [] nobody. The lead can be
    {group_id}, one of the team's groups. MCP and CLI: maintenance people.assign."""
    return _run(m.assign_work_orders, body.get("work_order_ids"), body.get("people"))


@router.post("/work-orders/{work_order_id}/take", dependencies=WORK_ORDERS)
def take_work_order(work_order_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """The caller takes a work order that's for a group they're in, or that nobody has. MCP and CLI: maintenance
    people.take."""
    return _run(m.take_work_order, work_order_id)


@router.post("/work-orders/priority", dependencies=WORK_ORDERS)
def prioritise_work_orders(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{work_order_ids, priority: urgent | high | normal | low | null}. MCP and CLI: maintenance
    people.set_priority."""
    return _run(m.prioritise_work_orders, body.get("work_order_ids"), body.get("priority"))


@router.post("/work-orders/planned", dependencies=WORK_ORDERS)
def plan_work_orders(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{work_order_ids, planned_for: a date | null}: the day they're planned for. MCP and CLI: maintenance
    people.plan."""
    return _run(m.plan_work_orders, body.get("work_order_ids"), body.get("planned_for"))
