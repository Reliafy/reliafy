"""The maintenance packages and tasks a user changed lately, for Home's Recent.

Read from the event log (the source of truth): the newest events this user
wrote on a package or a task, each thing once at its latest change, still
there and not retired. Home lists them beside the user's models, data and
diagrams (operators only: Home reads this only for a viewer with Maintenance).
"""

from __future__ import annotations

from urllib.parse import quote

from backend.maintenance.core.helpers import _flat_events

#: How many of the workspace's newest events are read, and how many things come back.
SCAN = 3000
LIMIT = 8

_KINDS = ("package.", "task.")
_ID_KEYS = ("id", "package_id", "task_id")


def recent_work(m, actor: str, limit: int = LIMIT, scan: int = SCAN) -> list[dict]:
    """``[{kind, id, name, path, detail, at}]``, newest change first: each package
    (kind "package") and task (kind "task") ``actor`` changed among the newest
    ``scan`` events."""
    latest: dict[str, str] = {}
    for e in _flat_events(m.s.events(m.org, scan)):  # newest first
        if e.get("actor") != actor or not str(e.get("type") or "").startswith(_KINDS):
            continue
        payload = e.get("payload") or {}
        for key in _ID_KEYS:
            ref = payload.get(key)
            if isinstance(ref, str) and ref and ref not in latest:
                latest[ref] = e.get("at") or ""
    out: list[dict] = []
    for ref, at in latest.items():
        node = m.s.node(m.org, ref)
        if node is None or node.get("retired"):
            continue
        row = _row(m, node)
        if row is not None:
            out.append({**row, "at": at})
        if len(out) >= limit:
            break
    return out


def _row(m, node: dict) -> dict | None:
    if node["label"] == "WorkPackage":
        n = len(node.get("members") or [])
        return {"kind": "package", "id": node["id"], "name": node.get("name") or "Package",
                "path": f"/maintenance/packages/{quote(node['id'], safe='')}",
                "detail": f"{n} task{'s' if n != 1 else ''}"}
    if node["label"] == "Task":
        on = next(iter(m.s.out(m.org, node["id"], "ON")), None)
        if on is None:
            return None
        top = m._asset_top(on["id"])
        q = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in (
            ("arrange", "positions"), ("root", top), ("sel", on["id"]), ("tab", "maintenance"),
            ("mtask", node["id"])) if v)
        return {"kind": "task", "id": node["id"], "name": node.get("name") or "Task",
                "path": f"/asset-register/explorer?{q}", "detail": on.get("name") or None}
    return None
