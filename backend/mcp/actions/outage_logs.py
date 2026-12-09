"""Outage logs: uploading one for a diagram and reading the system's history.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
from typing import Annotated, Any, Literal, Optional

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, ConfigDict, Field

from backend.services import outage_logs as outage_logs_service
from backend.services import samples as samples_service
from backend.services import uploads as uploads_service

from backend.mcp.context import _db, _url
from backend.mcp.plans import _cap

from backend.mcp.actions.rbd_shapes import _get_rbd
from backend.mcp.actions.uploads import _upload_table_text
from backend.mcp import auth as _auth


# ---------------------------------------------------------------------------
# Outage history (an RBD's observed up/down record; issue #159)
# ---------------------------------------------------------------------------

class OutageColumns(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset: str = Field(description="Column naming the asset/block of each outage (a block's label or node id).")
    start: str = Field(description="Column with when the outage started.")
    end: Optional[str] = Field(default=None, description="Column with when it ended (blank cell = still down).")
    duration: Optional[str] = Field(default=None, description="Instead of end: a column with how long it lasted "
                                                              "(in `unit`).")
    reason: Optional[str] = Field(default=None, description="Optional column with the reason or failure mode.")
    planned: Optional[str] = Field(default=None, description="Optional column: yes/no (planned/unplanned, 1/0) "
                                                             "for planned maintenance outages.")


def _own_rbd(db, uid: str, rbd_id: str):
    rbd = _get_rbd(db, uid, rbd_id)
    if samples_service.is_sample(rbd.owner_id):
        raise ToolError(f"“{rbd.name}” is a shared sample diagram: outage logs go on the user's own diagrams. "
                        "Copy it with change rbd_clone first, then upload the log to the copy.")
    return rbd


def _outages_url(rbd_id: str) -> str:
    return _url(f"/systems/b/{rbd_id}?tab=outages")


def upload_outage_log(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's own RBD ids (list kind rbds) the log belongs to.")],
    csv: Annotated[Optional[str], Field(min_length=1, description=(
        "The outage log as CSV text, header row first (tab- or semicolon-separated also accepted): one row per "
        "outage with the asset, its start and its end (blank = still down). For a file, use upload_id."))] = None,
    columns: Annotated[Optional[OutageColumns], Field(description=(
        "Which column holds what. Omit to detect from the headers (asset/equipment, start/down, end/restored, "
        "duration, reason, planned)."))] = None,
    unit: Annotated[Optional[str], Field(description=(
        "The unit numeric times and durations are in (hours, days, …). Default: the diagram's unit. Dates and "
        "times (ISO or day/month/year) are converted to the diagram's unit."))] = None,
    window_start: Annotated[Optional[str], Field(description=(
        "When observation began (a date-time for a dated log, else a number). Default: the first outage start."
    ))] = None,
    window_end: Annotated[Optional[str], Field(description=(
        "When observation ended (e.g. now). Default: the last record. Open outages run to it."))] = None,
    date_order: Annotated[Literal["auto", "dmy", "mdy"], Field(description=(
        "How to read numeric dates like 03/04/2024: dmy (day first), mdy, or auto (detected; ambiguous -> dmy)."
    ))] = "auto",
    asset_map: Annotated[Optional[dict[str, str]], Field(description=(
        "Map asset names in the log to node ids where they don't match a block's label or id exactly "
        "(get kind rbd lists the nodes). Several assets may map to one standby, parallel/series count or "
        "load-sharing block: each is one of its units, and the block is down only while too few units are up. "
        "Pick a unit with 'node#2' (an asset that replaced another shares its unit), or 'node#all' for an "
        "asset that stands for the whole block."))] = None,
    name: Annotated[Optional[str], Field(description="A name for the log.")] = None,
    upload_id: Annotated[Optional[str], Field(description=(
        "Instead of csv: a file sent through change upload_create (CSV/TSV, or an .xlsx workbook with sheet)."))] = None,
    sheet: Annotated[Optional[str], Field(description=(
        "With an .xlsx upload_id: the sheet holding the log (needed when the workbook has several)."))] = None,
) -> dict[str, Any]:
    """Save a real outage log (asset, start, end; blank end = still down) against one of
    the user's diagrams, as CSV text or an uploaded file, and return the system's observed history from it (as
    analyse rbd_system_history). Assets that match no block are listed and left out (asset_map maps them)."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    if (csv is None) == (upload_id is None):
        raise ToolError("Give either csv (text) or upload_id (a file sent through change upload_create) — exactly one.")
    rbd = _own_rbd(db, uid, rbd_id)
    _cap(db, user, "outage_logs", "outage logs")
    upload = None
    if upload_id is not None:
        upload, csv = _upload_table_text(db, uid, upload_id, sheet)
    mapping = columns.model_dump(exclude_none=True) if columns else None
    try:
        parsed = outage_logs_service.parse_log(
            csv, rbd.graph or {}, mapping, unit=unit, window_start=window_start, window_end=window_end,
            date_order=date_order, asset_map=asset_map)
    except outage_logs_service.OutageLogError as exc:
        raise ToolError(str(exc)) from exc
    log = outage_logs_service.create_log(db, rbd, parsed, uid, name or "")
    if upload is not None:
        uploads_service.delete(db, upload["_id"])
    out = {
        "log_id": log["_id"], "name": log["name"], "rbd_id": rbd.id, "n_outages": len(parsed["rows"]),
        "columns": parsed["columns"], "unit": parsed["unit"],
        "asset_map": parsed["asset_map"], "unmapped": parsed["unmapped"],
        "url": _outages_url(rbd.id),
    }
    try:
        out["history"] = outage_logs_service.lean_history(
            outage_logs_service.system_history(rbd.graph or {}, log))
    except outage_logs_service.OutageLogError as exc:
        out["history_error"] = str(exc)
    return out


def system_history(
    ctx: Context,
    rbd_id: Annotated[str, Field(description="One of the user's own RBD ids (list kind rbds).")],
    log_id: Annotated[Optional[str], Field(description=(
        "An outage log id (from change rbd_upload_outage_log). Default: the diagram's latest log."))] = None,
) -> dict[str, Any]:
    """A diagram's observed history from its outage log (the latest unless log_id): the
    availability, outages, failures vs planned, downtime and observed MTBF over the window, the longest system
    outages with the block that caused each, and the blocks ranked by share of downtime."""
    user, db = _auth._caller(ctx), _db()
    uid = user["uid"]
    rbd = _own_rbd(db, uid, rbd_id)
    if log_id:
        log = outage_logs_service.get_log(db, log_id, [uid], rbd_id=rbd.id)
        if log is None:
            raise ToolError("Outage log not found for this diagram.")
    else:
        log = outage_logs_service.latest_log(db, rbd.id, [uid])
        if log is None:
            raise ToolError(f"“{rbd.name}” has no outage log yet — upload one with change rbd_upload_outage_log.")
    try:
        result = outage_logs_service.system_history(rbd.graph or {}, log)
    except outage_logs_service.OutageLogError as exc:
        raise ToolError(str(exc)) from exc
    return {"rbd_id": rbd.id, "name": rbd.name, "log_id": log["_id"], "log_name": log.get("name"),
            **outage_logs_service.lean_history(result), "url": _outages_url(rbd.id)}
