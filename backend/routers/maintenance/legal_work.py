"""Everything required by law in one list (backend/maintenance/legal_work.py)."""

from __future__ import annotations

from fastapi import Depends
from fastapi.responses import JSONResponse, Response, StreamingResponse

from backend.errors import client_message
from backend.maintenance.service import Invalid, Maintenance, NotFound
from backend.routers.maintenance._base import WORK_ORDERS, _run, maintenance, router


@router.get("/legal-work", dependencies=WORK_ORDERS)
def get_legal_work(location_id: str | None = None, show: str | None = None, q: str | None = None, limit: int = 100,
                   offset: int = 0, m: Maintenance = Depends(maintenance)) -> JSONResponse:
    """Every task a law, a regulation or a standard requires, overdue first: which one, what it's on, how often, when it
    was last done, by whom, the result, the proof, and when it's next due. show: overdue, failed, missing (who, the
    result or proof) or run_out (the certificate); location_id: only what's there."""
    return _run(m.legal_work, location_id or None, show or None, q, limit, offset)


@router.get("/legal-work/export", dependencies=WORK_ORDERS)
def export_legal_work(location_id: str | None = None, show: str | None = None, q: str | None = None,
                      format: str = "xlsx", m: Maintenance = Depends(maintenance)) -> Response:
    """The same list, all of it, as an Excel workbook or a CSV."""
    from backend.maintenance.order_list import FORMATS

    try:
        file, name = m.legal_work_file(format, location_id or None, show or None, q)
    except NotFound:
        return JSONResponse(status_code=404, content={"detail": "Not found."})
    except Invalid as err:
        return JSONResponse(status_code=422, content={"detail": client_message(err)})
    return StreamingResponse(iter(lambda: file.read(1024 * 1024), b""), media_type=FORMATS[format],
                             headers={"Content-Disposition": f'attachment; filename="{name}"',
                                      "Cache-Control": "no-store"})
