"""What a user changed in Maintenance lately, for Home's Recent, and what waits for them.

Read from the event log (the source of truth): the newest events this user
wrote on a thing, each thing once at its latest change, still there and not
retired. Home lists them beside the user's models, data and diagrams:

- ``recent_work``: maintenance packages and tasks (a viewer with all of Maintenance).
- ``recent_assets``: the assets and failure reports (an account with the asset tree
  alone, access.py). Without it such an account's Home said "Nothing saved yet".

``open_reports``: that account's open failure reports, for Home's Needs attention.
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

from backend.maintenance.core.terms import OPEN_REPORT_STATUSES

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
    for e in m.s.events(m.org, scan):  # newest first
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


_ASSET_KINDS = ("position.", "location.", "item.", "fitment.", "failure_mode.", "failure_report.")
_ASSET_ID_KEYS = ("position_id", "location_id", "item_id", "report_id", "id")
#: How many changed things are traced to their asset: an import can change thousands of the same few assets.
TRACED = 400


def recent_assets(m, actor: str, limit: int = LIMIT, scan: int = SCAN) -> list[dict]:
    """As :func:`recent_work`: each asset (kind "asset") ``actor`` changed anything in, and each
    failure report (kind "failure_report") they changed, newest change first."""
    out: dict[str, dict] = {}
    traced: set[str] = set()
    for e in m.s.events(m.org, scan):  # newest first
        if e.get("actor") != actor or not str(e.get("type") or "").startswith(_ASSET_KINDS):
            continue
        payload = e.get("payload") or {}
        for ref in dict.fromkeys(payload.get(k) for k in _ASSET_ID_KEYS):
            if not isinstance(ref, str) or not ref or ref in traced or len(traced) >= TRACED:
                continue
            traced.add(ref)
            row = _asset_row(m, ref)
            if row is not None and row["id"] not in out:
                out[row["id"]] = {**row, "at": e.get("at") or ""}
        if len(out) >= limit or len(traced) >= TRACED:
            break
    return list(out.values())[:limit]


def _explorer(**query) -> str:
    return "/asset-register/explorer?" + urlencode({k: v for k, v in query.items() if v})


def _asset_row(m, ref: str) -> dict | None:
    node = m.s.node(m.org, ref)
    if node is None or node.get("retired"):
        return None
    if node["label"] == "FailureReport":
        return _report_row(m, node)
    if node["label"] == "Position":
        site = m._site_of_position(ref)
        top = m.s.node(m.org, site["id"]) if site.get("id") else node
    elif node["label"] == "Location":
        path = m._location_path(ref)
        top = m.s.node(m.org, path[0]["id"]) if path else node
    else:
        return None
    if top is None or top.get("retired"):
        return None
    place = top["label"] == "Location"
    return {"kind": "asset", "id": top["id"], "name": top.get("name") or "Asset", "detail": None,
            "path": _explorer(arrange="locations" if place else "positions", root=top["id"], sel=top["id"])}


def _report_row(m, r: dict) -> dict | None:
    where = m.s.node(m.org, r["position_id"], "Position")
    if where is None or where.get("retired"):
        return None
    return {"kind": "failure_report", "id": r["id"],
            "name": f"{m._report_label(r)} · {r.get('title') or 'Failure report'}",
            "path": _explorer(arrange="positions", root=m._asset_top(where["id"]), sel=where["id"], tab="reports",
                              report=r["id"]),
            "detail": where.get("name")}


def open_reports(m, limit: int = 20) -> list[dict]:
    """The open failure reports, newest first: ``{id, name, path, position, status, actions (open),
    overdue (open actions past their date), next_due (the earliest open action's date)}``."""
    today = m.today()
    rows = []
    reports = [r for r in m.s.nodes(m.org, "FailureReport") if r.get("status") in OPEN_REPORT_STATUSES]
    reports.sort(key=lambda r: (r["occurred_on"], r["number"]), reverse=True)
    for r in reports:
        row = _report_row(m, r)
        if row is None:
            continue
        waiting = [a for a in r.get("actions") or [] if a.get("status") == "open"]
        dues = sorted(a["due"] for a in waiting if a.get("due"))
        rows.append({"id": row["id"], "name": row["name"], "path": row["path"], "position": row["detail"],
                     "status": r["status"], "actions": len(waiting),
                     "overdue": sum(1 for d in dues if d < today), "next_due": dues[0] if dues else None})
        if len(rows) >= limit:
            break
    return rows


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
