"""The database and the caller's reach, for the MCP tools: what a signed-in user may read
(their own items and the shared samples) and the small helpers every action uses.

Part of the core MCP tools (see backend/mcp_server.py, which re-exports every name here).
"""
import numpy as np

from backend import config
from backend.services import access as access_service

from backend.mcp.hooks import _owners


def _db():
    from backend.db import get_db

    return get_db()


def _reader(user: dict) -> "access_service.AccessCtx":
    """The caller's access context for MCP: personal workspace, reads scoped to
    :func:`_owners` (no team or shared-to-me fallback)."""
    uid = user["uid"]
    return access_service.AccessCtx(
        user=user, uid=uid, workspace=access_service.PERSONAL, write_owner=uid,
        read_owners=_owners(uid), list_owners=uid, share_fallback=False,
    )


def _check_graph_refs(db, user: dict, graph: dict, keep_graph: dict | None = None) -> None:
    """Saved models and sub-system diagrams on a graph's blocks must be the
    caller's own or samples (links an existing diagram already had are kept)."""
    access_service.check_references(
        db, _reader(user), access_service.graph_refs(graph),
        keep=access_service.graph_refs(keep_graph) if keep_graph else ())


def _url(path: str) -> str:
    return f"{config.PUBLIC_BASE_URL or 'https://reliafy.com'}{path}"


def _finite(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) else None
