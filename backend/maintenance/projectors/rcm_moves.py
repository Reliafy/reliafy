"""Projectors: moving RCM between positions."""

from __future__ import annotations

from backend.maintenance.store import GraphStore


# ---- moving RCM between positions ----------------------------------------------
# A function, a failure mode or a task moved to another position: the edges that
# tie it to a position are re-pointed (PERFORMS, CAN_FAIL_AS, ON); ids, decisions,
# effects, notes, evidence and task dates stay on the nodes. Each event names
# everything that moved with it, so replaying it never depends on a rule worked
# out again; re-pointing is idempotent (every other edge of that kind is dropped).

def _on_position(s: GraphStore, org: str, edge: str, node_id: str, position_id: str) -> None:
    """(:Position)-[edge]->(node) from ``position_id`` alone."""
    for src in s.inn(org, node_id, edge):
        if src["id"] != position_id:
            s.delete_edge(org, edge, src["id"], node_id)
    s.put_edge(org, edge, position_id, node_id)


def _task_on(s: GraphStore, org: str, task_id: str, position_id: str) -> None:
    for dst in s.out(org, task_id, "ON"):
        if dst["id"] != position_id:
            s.delete_edge(org, "ON", task_id, dst["id"])
    s.put_edge(org, "ON", task_id, position_id)


def _task_changes(s: GraphStore, org: str, p: dict) -> None:
    """What a move changed on its tasks by use (since 31 Oct 2026; older events
    have none): task_changes {task_id: fields}, fields among point_id (the
    measurement it counts, pinned so it counts the same one as before the move,
    or the one chosen), last_done_reading (on that measurement, and
    last_done_reading_estimated when worked out from the date), and unit /
    interval / also_unit / also_interval (switched to the calendar)."""
    for task_id, changes in sorted((p.get("task_changes") or {}).items()):
        if s.node(org, task_id) is not None:
            s.patch_node(org, task_id, dict(changes))


def _function_moved(s: GraphStore, org: str, p: dict) -> None:
    """A function moved with its functional failures, the failure modes under
    them and those modes' tasks. A deleted or merged mode still under one of its
    functional failures stays on the old position (it's history there) and is
    taken from under the functional failure, so no edge crosses positions."""
    _on_position(s, org, "PERFORMS", p["id"], p["position_id"])
    s.patch_node(org, p["id"], {"order": p.get("order", 0)})
    moved = set(p.get("failure_mode_ids") or [])
    for mode_id in moved:
        _on_position(s, org, "CAN_FAIL_AS", mode_id, p["position_id"])
    for ff in s.out(org, p["id"], "FAILS_AS"):
        for mode in s.out(org, ff["id"], "CAUSED_BY"):
            if mode["id"] not in moved:
                s.delete_edge(org, "CAUSED_BY", ff["id"], mode["id"])
    for task_id in p.get("task_ids") or []:
        _task_on(s, org, task_id, p["position_id"])
    _task_changes(s, org, p)


def _failure_mode_moved(s: GraphStore, org: str, p: dict) -> None:
    """A failure mode moved with its decision and tasks, under one of the new
    position's functional failures (or none)."""
    _on_position(s, org, "CAN_FAIL_AS", p["id"], p["position_id"])
    for ff in s.inn(org, p["id"], "CAUSED_BY"):
        s.delete_edge(org, "CAUSED_BY", ff["id"], p["id"])
    if p.get("functional_failure_id"):
        s.put_edge(org, "CAUSED_BY", p["functional_failure_id"], p["id"])
        s.patch_node(org, p["id"], {"order": p.get("order", 0)})
    for task_id in p.get("task_ids") or []:
        _task_on(s, org, task_id, p["position_id"])
    _task_changes(s, org, p)


def _task_moved(s: GraphStore, org: str, p: dict) -> None:
    _task_on(s, org, p["id"], p["position_id"])
    _task_changes(s, org, p)


def _work_order_moved(s: GraphStore, org: str, p: dict) -> None:
    """An open work order moved to another position with its task (since Nov 2026):
    it's on the new position from now, and its own record keeps where it was."""
    for dst in s.out(org, p["id"], "ON"):
        if dst["id"] != p["position_id"]:
            s.delete_edge(org, "ON", p["id"], dst["id"])
    s.put_edge(org, "ON", p["id"], p["position_id"])
    wo = s.node(org, p["id"]) or {}
    s.patch_node(org, p["id"], {"moves": list(wo.get("moves") or []) + [
        {"from_position_id": p.get("from_position_id"), "position_id": p["position_id"],
         "task_id": p.get("task_id"), "on": p["on"]}]})


def _point_moved(s: GraphStore, org: str, p: dict) -> None:
    """A measurement point moved to another position (since Nov 2026), its readings
    with it (they hang off the point). task_changes: tasks by use that counted it
    without naming it (their position's counter), pinned to it so they count the
    same readings as before."""
    for dst in s.out(org, p["id"], "ON"):
        if dst["id"] != p["position_id"]:
            s.delete_edge(org, "ON", p["id"], dst["id"])
    s.put_edge(org, "ON", p["id"], p["position_id"])
    _task_changes(s, org, p)


def _functional_failure_moved(s: GraphStore, org: str, p: dict) -> None:
    """A functional failure moved under another function, on the same position
    or another, with the failure modes named in the event and their tasks. The
    standard it breached stays with its old function; standard_id names one of
    the new function's it breaches instead (none: the whole function). Every
    named mode is put on the new position (nothing changes when it's the same
    one); a mode under it that isn't named (a deleted or merged one, when the
    position changes) stays where it was and is taken from under it, so no
    edge crosses positions."""
    for fn in s.inn(org, p["id"], "FAILS_AS"):
        if fn["id"] != p["function_id"]:
            s.delete_edge(org, "FAILS_AS", fn["id"], p["id"])
    s.put_edge(org, "FAILS_AS", p["function_id"], p["id"])
    s.patch_node(org, p["id"], {"order": p.get("order", 0)})
    for st in s.out(org, p["id"], "BREACHES"):
        s.delete_edge(org, "BREACHES", p["id"], st["id"])
    if p.get("standard_id"):
        s.put_edge(org, "BREACHES", p["id"], p["standard_id"])
    moved = set(p.get("failure_mode_ids") or [])
    for mode_id in moved:
        _on_position(s, org, "CAN_FAIL_AS", mode_id, p["position_id"])
    for mode in s.out(org, p["id"], "CAUSED_BY"):
        if mode["id"] not in moved:
            s.delete_edge(org, "CAUSED_BY", p["id"], mode["id"])
    for task_id in p.get("task_ids") or []:
        _task_on(s, org, task_id, p["position_id"])
    _task_changes(s, org, p)
