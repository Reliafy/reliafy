"""``topology.<action>``: connections, redundancy groups and the generated RBD.
"""
from typing import Any, Literal

from mcp.server.mcpserver import Context

from backend.maintenance import rbd_derive
from backend.maintenance.mcp_helpers import _d
from backend.maintenance.mcp_tables import TOPOLOGY
from backend.maintenance.mcp_tools.shared import m_for, run
from backend.mcp.context import _db
from backend.mcp_actions import choice as _choice


def maintenance_topology(action: _choice(TOPOLOGY), ctx: Context, from_id: str | None = None,
                         to_id: str | None = None,
                         kind: Literal["flow", "electrical", "mechanical", "signal", "data", "other"] | None = None,
                         medium: str | None = None, name: str | None = None, rating: str | None = None,
                         realised_by: str | None = None, interface_id: str | None = None,
                         member_ids: list[str] | None = None, k: int | None = None,
                         mode: Literal["active", "standby"] | None = None,
                         standby: Literal["cold", "warm", "hot"] | None = None,
                         group_id: str | None = None, add: list[str] | None = None,
                         remove: list[str] | None = None, position_id: str | None = None,
                         clear_realised_by: bool | None = None, reason: str | None = None,
                         start_probability: float | None = None,
                         dormancy: float | None = None,
                         existing: Literal["open", "copy", "rebuild"] | None = None) -> dict[str, Any]:
    """How positions depend on each other: connections (what passes from one to another) and
    redundancy groups (k of n will do). They drive impact (maintenance get.impact) and the RBD
    generate_rbd makes from a system."""
    m = m_for(ctx)
    if action == "connect":
        return run(m.connect, from_id, to_id, _d(kind, "flow"), medium or "", name or "", rating or "",
                   realised_by)
    if action == "update":
        via = None if clear_realised_by else realised_by if realised_by is not None else ...
        return run(m.update_interface, interface_id, kind, medium, name, rating, via)
    if action == "disconnect":
        return run(lambda: (m.disconnect(interface_id), {"removed": interface_id})[1])
    if action == "reconnect":
        return run(m.reconnect, interface_id)
    if action == "retire_group":
        return run(lambda: (m.retire_group(group_id, reason or ""), {"retired": group_id})[1])
    if action == "restore_group":
        return run(m.restore_group, group_id)
    clear = lambda v: "" if v is not None and v < 0 else v  # noqa: E731 - -1 clears a setting
    if action == "create_group":
        return run(m.create_group, name or "", member_ids, _d(k, 1), _d(mode, "active"), _d(standby, "cold"),
                   start_probability, dormancy)
    if action == "update_group":
        return run(m.update_group, group_id, name, k, mode, standby, add or [], remove or [],
                   clear(start_probability), clear(dormancy))
    if action == "set_duty":
        return run(m.set_duty, group_id, position_id)
    return run(rbd_derive.save, m, _db(), position_id, existing=existing)
