"""File uploads: making a slot, sending parts and inspecting what arrived.

Part of the core MCP tools: each action is one line in ``_A`` (backend/mcp/tools.py), and
backend/mcp_server.py re-exports every name here.
"""
import logging
import shlex
from contextlib import contextmanager
from typing import Annotated, Any, Literal, Optional
from urllib.parse import urlsplit

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend import config
from backend.services import import_guard
from backend.services import uploads as uploads_service
from backend.services import usage as usage_service

from backend.mcp.context import _db, _url
from backend.mcp.plans import _usage_plan

from backend.mcp.actions.rbd_build import _rbd_outline
from backend.mcp import auth as _auth

#: The MCP layer's one logger, under the name it has always had, so its log lines read as before.
logger = logging.getLogger("backend.mcp_server")


# ---------------------------------------------------------------------------
# Files: upload links, inspection and imports (#141)
# ---------------------------------------------------------------------------
# A file never passes through the agent's context: change upload_create gives a
# single-use URL the agent PUTs the bytes to (curl), and the import tools take
# the upload_id. backend/services/uploads.py has the design, the storage and
# the security review. Small text formats can still be pasted inline
# (change import_rbd's content). Every tool here counts like any other; an upload
# counts towards no storage cap and is deleted once its import is saved.

_UPLOAD_NOTE = (
    "Send the file with an HTTP PUT to this URL (it's single-use and expires in 15 minutes). Then call "
    "change import_rbd / change import_excel / change dataset_upload / change rbd_upload_outage_log with upload_id. Don't "
    "paste the file's contents into a tool call.")
# #191: sandboxed agents often can't reach the upload host (an egress proxy's
# 403, no network). The fallback is a path that already exists: paste a small
# text file into the tool that takes it, or have the user upload in the app.
_UPLOAD_FALLBACK = (
    "If the PUT can't reach this URL from your environment (a proxy 403, CONNECT refused, no network), don't "
    "retry it: a small text file (at most 200 KB) can be passed as text instead — change dataset_upload csv, "
    "change rbd_upload_outage_log csv, change import_rbd content (Open-PSA XML or Galileo .dft). Any other file of up "
    "to a few hundred KB (an .xlsx workbook, a BlockSim project): send it through this connection with change "
    "upload_send_part (base64 parts, this upload_id), then import as usual (an FMEA / RCM worksheet goes onto a "
    "position with change import_rcm position_id). A larger file: ask the user to upload it in "
    "the Reliafy app ({app}).")
# #212: url is the app's direct service address (fast, but sandboxes and
# corporate egress proxies often refuse its host); the same path on the public
# site reaches the same handler, slower for large files. One retry there first.
_UPLOAD_FALLBACK_URL = (
    "If the PUT to url can't connect, or a proxy refuses its host (e.g. CONNECT tunnel failed, 403), send the "
    "same PUT once to url_fallback (curl_fallback) instead: the same single-use link on {site}, slower for large "
    "files. The link is only used up when a PUT reaches Reliafy, so a refused first attempt doesn't spend it. ")
_UPLOAD_APP_PAGES = {"rbd_import": ("/systems/rbds", "Modelling › System models › RBDs › Import"),
                     "dataset": ("/data", "Data"),
                     "excel": ("/data", "Data, the Explorer's RCM tab or Modelling › System models › RBDs › Import"),
                     "outage_log": ("/systems/rbds", "the diagram's Outage history tab"),
                     "document": ("/asset-register/explorer", "the record's Documents card")}
# Inline content (change import_rbd): small text formats only — anything larger goes
# through change upload_create rather than the agent's context.
INLINE_MAX_BYTES = 200 * 1024
_OUTLINE_NODES = 100    # node list per imported diagram
_IMPORT_NOTES = 30      # import notes per diagram
_RCM_VALUES = 20        # unmapped consequence / decision values listed

_Purpose = Literal["rbd_import", "excel", "dataset", "outage_log", "document"]
_RbdFormat = Literal["blocksim", "openpsa", "galileo", "excel", "repyability"]
_UPLOAD_ID = Annotated[str, Field(min_length=1, max_length=64, description="An upload_id from change upload_create.")]


def _import_budget() -> float:
    """Reading a file over MCP stops in time to answer within the request
    cap (the app's own imports keep :data:`import_guard.BUDGET_SECONDS`)."""
    return float(max(5.0, min(import_guard.BUDGET_SECONDS, config.MCP_REQUEST_TIMEOUT_S - 10)))


@contextmanager
def _untrusted_file(uid: str):
    """Parsing an uploaded file: one at a time per user, within the import
    budget (:mod:`backend.services.import_guard`). The importers' own errors
    reach the agent as they are; anything else (a malformed file tripping a
    parser) is a plain "couldn't read" — never a traceback, never "Error
    executing tool"."""
    try:
        with import_guard.guard(_db(), uid, budget=_import_budget()):
            yield
    except (import_guard.ImportBusy, import_guard.ImportBudgetExceeded) as exc:
        raise ToolError(str(exc)) from None
    except (ToolError, ValueError, TypeError):
        raise
    except Exception:  # noqa: BLE001 - untrusted input
        logger.warning("MCP import: couldn't read an uploaded file", exc_info=True)
        raise ToolError("Couldn't read this file — it may be damaged or from an unsupported version.") from None


def _sheet_list(data: bytes, filename: str, limit: int = 10) -> str:
    """'Sheets: “Data” (120 rows: Time, Status); …' for an error message."""
    from backend.services import excel

    sheets = excel.inspect(data, filename)["sheets"]
    parts = []
    for s in sheets[:limit]:
        if not s["rows"]:
            continue
        try:
            cols = excel.read_table(data, s["name"], None, filename, max_rows=1).header
        except ValueError:
            cols = []
        shown = ", ".join(cols[:15]) + (", …" if len(cols) > 15 else "")
        parts.append(f"“{s['name']}” ({s['rows']} rows: {shown})")
    more = f"; and {len(sheets) - limit} more" if len(sheets) > limit else ""
    return "Sheets: " + "; ".join(parts) + more + "."


def _workbook_table(data: bytes, filename: str, sheet: Optional[str], header_row: Optional[int] = None):
    """One sheet as a table. ``sheet`` may be omitted when only one sheet
    holds data; otherwise the error lists the sheets and their columns."""
    from backend.services import excel

    if not sheet:
        filled = [s for s in excel.inspect(data, filename)["sheets"] if s["rows"]]
        if len(filled) > 1:
            raise ToolError("This workbook has several sheets — say which one with sheet. "
                            + _sheet_list(data, filename))
        sheet = filled[0]["name"] if filled else None
    return excel.read_table(data, sheet, header_row, filename)


def _upload_table_text(db, uid: str, upload_id: str, sheet: Optional[str]) -> tuple[dict, str]:
    """An upload for change dataset_upload / change rbd_upload_outage_log as CSV text: a CSV /
    TSV file as it is, a workbook's sheet converted (as the app's Excel
    import does)."""
    doc, text, _ = _upload_table(db, uid, upload_id, sheet)
    return doc, text


def _upload_table(db, uid: str, upload_id: str, sheet: Optional[str],
                  header_row: Optional[int] = None) -> tuple[dict, str, Optional[int]]:
    """``_upload_table_text`` with the sheet's header row (None for a CSV):
    ``header_row`` as for :func:`excel.read_table`, None = guessed."""
    from backend.services import excel

    doc, data = uploads_service.read(db, upload_id, uid)
    with _untrusted_file(uid):
        if uploads_service.is_excel(doc):
            table = _workbook_table(data, doc["filename"], sheet, header_row)
            return doc, excel.to_csv(table).decode("utf-8"), table.header_row
    if doc.get("detected_format") not in ("csv", "text"):
        raise ToolError(f"This upload is a {doc.get('detected_format')} file, not a table: upload CSV / TSV text "
                        "or an .xlsx workbook. (Diagram files go to change import_rbd.)")
    return doc, uploads_service.as_text(data), None


def _upload_fallback(purpose: str, site: Optional[str] = None) -> str:
    """What to do when the PUT can't get through: with ``site`` (the public
    origin, when it differs from the upload URL's), retry there first."""
    path, where = _UPLOAD_APP_PAGES[purpose]
    text = _UPLOAD_FALLBACK.format(app=f"{where}: {_url(path)}")
    if site:
        text = _UPLOAD_FALLBACK_URL.format(site=urlsplit(site).netloc or site) + text.replace(
            "If the PUT can't reach this URL from your environment",
            "If that can't get through either", 1)
    return text


def upload_urls(path: str) -> tuple[str, Optional[str]]:
    """An upload link's URL — on ``UPLOAD_BASE_URL`` (the direct service
    address, for speed) when set — and the same path on the public site as a
    fallback (#212), or None when the two are the same."""
    public = _url(path)
    if not config.UPLOAD_BASE_URL:
        return public, None
    direct = f"{config.UPLOAD_BASE_URL}{path}"
    return direct, (public if public != direct else None)


def create_upload(
    ctx: Context,
    purpose: Annotated[_Purpose, Field(description=(
        "What the file is for: rbd_import (a BlockSim .rsgz / .rsr, Open-PSA XML, Galileo .dft or RePyability "
        ".json diagram file, "
        "then change import_rbd); excel (an .xlsx workbook — a data sheet, an RCM/FMEA worksheet or Reliafy's RBD "
        "template — then change import_excel); dataset (CSV or .xlsx life data, then change dataset_upload); outage_log "
        "(CSV or .xlsx, then change rbd_upload_outage_log); document (a PDF to keep in the workspace, where your account "
        "can, at most 20 MB)."))],
    filename: Annotated[str, Field(min_length=1, max_length=255, description=(
        "The file's name with its extension, e.g. packing-line.rsgz or fmea.xlsx."))],
    size_bytes: Annotated[Optional[int], Field(ge=1, description=(
        "The file's size if known — refused here at once if it's over the limit."))] = None,
) -> dict[str, Any]:
    """A single-use link (15 minutes) to send a file without pasting it: run the returned curl
    PUT from a shell that can read the file, then import with upload_id. If the PUT can't connect, retry once on
    url_fallback; if that fails too, follow the response's fallback (guide topic uploads)."""
    user, db = _auth._caller(ctx), _db()
    if purpose == "document":
        from backend.maintenance.access import access_of

        may = access_of(user)
        if not may.edit:  # kept in the workspace, so only where it can be changed
            raise ToolError((may.all and may.why) or "Keeping documents isn't available on your account.")
    doc, token = uploads_service.create(
        db, user["uid"], purpose, filename, size_bytes,
        plan=_usage_plan(user), client=usage_service.client_of(user))
    path = f"/api/uploads/{doc['_id']}?t={token}"
    url, alt = upload_urls(path)

    def curl(target: str) -> str:
        return (f"curl -sS -X PUT --data-binary @{shlex.quote(doc['filename'])} "
                f"-H \"Content-Type: application/octet-stream\" \"{target}\"")

    out = {
        "upload_id": doc["_id"],
        "url": url,
        "method": "PUT",
        "headers": {"Content-Type": "application/octet-stream"},
        "max_bytes": doc["max_bytes"],
        "expires_at": doc["expires_at"].isoformat(),
        "curl": curl(url),
        "note": _UPLOAD_NOTE + " Replace the @file in curl with the file's path.",
        "fallback": _upload_fallback(purpose, _url("") if alt else None),
    }
    if alt:
        # #212: the same link on the public site, for when url's host is refused.
        out["url_fallback"] = alt
        out["curl_fallback"] = curl(alt)
    return out


def inspect_upload(ctx: Context, upload_id: _UPLOAD_ID) -> dict[str, Any]:
    """An uploaded file before importing it: a workbook's sheets with header rows, columns,
    row counts, sample rows and a guessed mapping (looks_like); a diagram file's diagrams and block counts; a
    CSV's columns. Only the user's own uploads."""
    user, db = _auth._caller(ctx), _db()
    doc, data = uploads_service.read(db, upload_id, user["uid"])
    with _untrusted_file(user["uid"]):
        details = uploads_service.inspect(doc, data)
    return {**uploads_service.brief(doc), **details}


# Base64 of a full part, with room for line breaks every 76 characters.
_PART_B64_MAX = -(-uploads_service.PART_MAX_BYTES // 3) * 4 * 77 // 76 + 1024


def upload_file_part(
    ctx: Context,
    upload_id: _UPLOAD_ID,
    part_index: Annotated[int, Field(ge=0, lt=uploads_service.MAX_PARTS, description=(
        "This part's position in the file: 0 for the first, then 1, 2, … in order."))],
    data_base64: Annotated[str, Field(min_length=1, max_length=_PART_B64_MAX, description=(
        "This part's raw bytes, base64-encoded: at most 1 MB of the file per part, but keep parts to about "
        "48 KB of the file (64 KB of base64) so each call is quick to write and check."))],
    last: Annotated[bool, Field(description=(
        "True on the final part: the parts are checked, put together and the upload is ready to import."))],
    sha256: Annotated[Optional[str], Field(pattern=r"^[0-9a-fA-F]{64}$", description=(
        "With last=true: the whole file's SHA-256 (hex). Recommended: a part copied wrongly is caught here "
        "rather than imported."))] = None,
) -> dict[str, Any]:
    """Send a file into an upload through this connection, in base64 parts, when the PUT (and
    url_fallback) can't get through. Parts 0, 1, 2… one call at a time (about 48 KB of the file each), last=true
    with sha256 on the final one; then import as usual. For files up to a few hundred KB; not counted against
    the Free allowance."""
    user, db = _auth._caller(ctx), _db()
    data = uploads_service.decode_part(data_base64)
    return uploads_service.write_part(db, upload_id, user["uid"], part_index, data, last, sha256)


def _lean_outline(graph: dict, check: dict) -> dict:
    """change rbd_create's lean outline, with the node list capped for big imports."""
    out = _rbd_outline(graph, check, False)
    if len(out["nodes"]) > _OUTLINE_NODES:
        out["n_nodes"] = len(out["nodes"])
        out["nodes"] = out["nodes"][:_OUTLINE_NODES]
        out["nodes_truncated"] = True
    return out
