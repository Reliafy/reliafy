"""``attachments.<action>``: photos, coordinates and documents.
"""
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import ATTACHMENTS
from backend.maintenance.mcp_tools.shared import (
    base_url, m_for, remove_document_bytes, remove_photo_bytes, run,
)
from backend.maintenance.runtime import ingest_document, link_payload
from backend.mcp.auth import _caller
from backend.mcp.context import _db
from backend.mcp_actions import choice as _choice


def maintenance_attachments(action: _choice(ATTACHMENTS), ctx: Context,
                            target_id: Annotated[str | None, Field(description=(
                                "photo_link, link_photo, unlink_photo, move_photo: a position, location, "
                                "item or work order. set_coords: a "
                                "position, item, location or work order. add_document: an item, "
                                "position, work order or function."))] = None,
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
