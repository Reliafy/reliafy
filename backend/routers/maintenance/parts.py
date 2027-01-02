"""Parts and stock, and product structure (parts made of parts)."""

from __future__ import annotations

from fastapi import Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.optional import noted
from backend.db import get_session
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.services.access import AccessCtx, get_access
from backend.errors import client_message
from backend.routers.maintenance._base import maintenance, maintenance_write, router, _run


@router.get("/parts")
def list_parts(item_class_id: str | None = None, manufacturer_id: str | None = None,
               m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(lambda: {"parts": m.parts(item_class_id, manufacturer_id)})


@router.post("/parts")
def create_part(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.create_part, body.get("part_number"), body.get("name"), body.get("manufacturer", ""),
                body.get("unit", "each"), body.get("unit_cost"), body.get("notes", ""), body.get("item_class_id"),
                body.get("manufacturer_id"))


# ---- product structure: parts made of parts (#435) ---------------------------------------
# (Before /parts/{part_id}, so /parts/levels isn't read as a part id.)

@router.get("/parts/levels")
def part_levels(m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The indenture levels, top first, with how many parts are at each."""
    return _run(m.part_level_list)


@router.put("/parts/levels")
def set_part_levels(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{levels: [names, top first], renamed: {old: new}}."""
    return _run(m.set_part_levels, body.get("levels"), body.get("renamed"))


@router.post("/parts/import-bom")
async def import_bom(file: UploadFile = File(...), dry_run: bool = Form(True), sheet: str | None = Form(None),
                     header_row: str | None = Form(None), mapping: str | None = Form(None),
                     levels_by_depth: bool = Form(False),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A BOM from CSV or Excel: one row per parent -> child line, or an indented BOM with
    a level on each row (see bom.py). sheet and header_row pick an Excel sheet's table
    (blank: the first sheet, its header guessed); mapping ({field: column}, JSON) overrides
    the guessed columns; levels_by_depth names an indented BOM's parts' indenture levels
    from the workspace's list, top first. A dry run (the default) only reports."""
    import json

    from backend.maintenance import bom
    from backend.routers.excel import header_row_param
    from backend.services import excel

    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        return JSONResponse(status_code=413, content={"detail": "The file is over 10 MB."})
    try:
        cols = json.loads(mapping) if mapping else None
        if cols is not None and not isinstance(cols, dict):
            raise ValueError
    except ValueError:
        return JSONResponse(status_code=422, content={"detail": "mapping is {field: column} as JSON."})
    try:
        header, rows = await run_in_threadpool(bom.table_from_file, data, file.filename or "", sheet or None,
                                               header_row_param(header_row))
    except (Invalid, excel.ExcelError) as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    except Exception:  # noqa: BLE001 - an unreadable file
        noted("routers.maintenance.parts.import_bom")
        return JSONResponse(status_code=422, content={"detail": "That file couldn't be read as CSV or Excel."})
    def go() -> JSONResponse:
        return _run(bom.run, m, header, rows, dry_run, cols, m.part_levels() if levels_by_depth else None)

    return await run_in_threadpool(go)


@router.get("/parts/{part_id}/structure")
def part_structure(part_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The part's structure as a tree, and the quantities rolled up."""
    return _run(m.part_structure, part_id)


@router.post("/parts/{part_id}/structure")
def add_component(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{child_id, quantity, ref}: returns the structure."""
    return _run(m.add_component, part_id, body.get("child_id"), body.get("quantity", 1), body.get("ref", ""))


@router.patch("/parts/{part_id}/structure/{child_id}")
def update_component(part_id: str, child_id: str, body: dict = Body(...),
                     m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_component, part_id, child_id, body.get("quantity"), body.get("ref"))


@router.delete("/parts/{part_id}/structure/{child_id}")
def remove_component(part_id: str, child_id: str, m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.remove_component, part_id, child_id)


@router.post("/parts/{part_id}/structure/positions")
def positions_from_structure(part_id: str, body: dict = Body(default={}),
                             m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{parent_id, levels (null: every part), dry_run (default true)}: positions made from the structure."""
    return _run(m.positions_from_structure, part_id, body.get("parent_id"), body.get("levels"),
                body.get("dry_run", True) is not False)


@router.get("/parts/{part_id}/where-used")
def where_used(part_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """The parts it's in, the positions listing it or fitted with one, and the items of it."""
    return _run(m.where_used, part_id)


@router.put("/parts/{part_id}/level")
def set_part_level(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """{level}: one of the indenture levels ('' clears it)."""
    return _run(m.set_part_level, part_id, body.get("level"))


@router.get("/parts/{part_id}")
def get_part(part_id: str, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    return _run(m.part, part_id)


@router.patch("/parts/{part_id}")
def update_part(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.update_part, part_id, **{k: body[k] for k in ("name", "manufacturer", "unit", "notes", "unit_cost",
                                                                "lead_time_days", "service_level", "repairable",
                                                                "turnaround_days")
                                           if k in body})


@router.post("/parts/{part_id}/stock")
def adjust_stock(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.adjust_stock, part_id, body.get("location_id"), body.get("delta"), body.get("reason", ""),
                body.get("on"))


@router.post("/parts/{part_id}/count")
def count_stock(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A stock count: what's on the shelf at a location on the day it was counted (later moves stand).
    Also over MCP and the CLI: maintenance parts.count."""
    return _run(m.count_stock, part_id, body.get("location_id"), body.get("counted"), body.get("on"),
                body.get("by", ""), body.get("reason", ""))


@router.post("/stock-counts")
def count_stock_sheet(body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    """A count sheet (rows {part_number, location, counted, on, by}): every row checked first; dry_run
    (the default) previews. Also over MCP and the CLI: maintenance parts.count with counts."""
    return _run(m.count_stock_sheet, body.get("counts"), body.get("dry_run", True) is not False)


@router.get("/spares-year")
def spares_year(id: str | None = None, root: str | None = None, months: int = 12,
                service_level: float | None = None, lead_time_days: float | None = None,
                review_days: float | None = None, fleet_size: int | None = None,
                hours_per_day: float | None = None, leave_out: str | None = None, format: str = "json",
                session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                m: Maintenance = Depends(maintenance)):
    """Spares for the year: every part a failure or a task uses in a scope (id: a position and what's
    inside it, within root; a location; a position class; a product; none: the workspace), one row each.
    format csv: the table as CSV. leave_out: comma-separated task ids taken off their next visit. Also
    over MCP and the CLI: maintenance get.spares_year."""
    from backend.maintenance import position_models as pm
    from backend.maintenance import spares_year as sy

    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    skip = [x for x in (leave_out or "").split(",") if x.strip()]

    def read():
        scope = sy.scope_of(m, id, root, fleet_size, hours_per_day)
        return sy.spares_year(m, scope, months=months, service_level=service_level, lead_time_days=lead_time_days,
                              review_days=review_days, fetch=fetch, leave_out=skip, curves=True)
    if format == "csv":
        try:
            out = read()
        except NotFound:
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        except Invalid as err:
            return JSONResponse(status_code=422, content={"detail": client_message(err)})
        return Response(content=sy.csv_text(out), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="spares-for-the-year.csv"'})
    return _run(read)


@router.get("/packages/{package_id}/parts")
def package_parts(package_id: str, leave_out: str | None = None, service_level: float | None = None,
                  session=Depends(get_session), ctx: AccessCtx = Depends(get_access),
                  m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """A package's next visit: its parts against usable stock and lead time (leave_out: comma-separated
    task ids taken off the visit, a what-if). Also over MCP and the CLI: maintenance get.package_parts."""
    from backend.maintenance import position_models as pm
    from backend.maintenance import spares_year as sy

    fetch = pm.fetcher(session, ctx.read_owners, ctx.hidden)
    skip = [x for x in (leave_out or "").split(",") if x.strip()]
    return _run(sy.package_parts, m, package_id, fetch=fetch, leave_out=skip, service_level=service_level)


@router.post("/parts/{part_id}/reorder-point")
def set_reorder_point(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.set_reorder_point, part_id, body.get("location_id"), body.get("reorder_point"))


@router.post("/parts/{part_id}/supersede")
def supersede_part(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.supersede_part, part_id, body.get("by_part_id"))


@router.post("/parts/{part_id}/interchangeable")
def mark_interchangeable(part_id: str, body: dict = Body(...), m: Maintenance = Depends(maintenance_write)) -> JSONResponse:
    return _run(m.mark_interchangeable, part_id, body.get("other_part_id"))
