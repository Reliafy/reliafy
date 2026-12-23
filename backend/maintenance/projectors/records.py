"""Projectors: photos, position classes, documents, interfaces, groups, parts and stock."""

from __future__ import annotations

from backend.maintenance.store import GraphStore
from backend.maintenance.core.errors import Invalid


def _photo_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Photo", {
        "caption": p.get("caption", ""), "taken_on": p.get("taken_on"), "uploaded_on": p["on"],
        "width": p.get("width"), "height": p.get("height"), "via": p.get("via", "app"), "removed": False,
    })
    s.put_edge(org, "OF", p["id"], p["target_id"])


def _photo_removed(s: GraphStore, org: str, p: dict) -> None:
    # The photo node is marked, not its links: every place it shows filters it out.
    s.patch_node(org, p["id"], {"removed": True})


def _photo_linked(s: GraphStore, org: str, p: dict) -> None:
    """A photo shown on one more position, location, item or work order (a
    nameplate taken on a work order, on its position too): one OF edge each."""
    s.put_edge(org, "OF", p["id"], p["target_id"])


def _photo_unlinked(s: GraphStore, org: str, p: dict) -> None:
    s.delete_edge(org, "OF", p["id"], p["target_id"])


def _coordinates_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["node_id"], {"coordinates": {"lat": p["lat"], "lon": p["lon"],
                                                     "source": p.get("source", "manual"), "on": p["on"]}})


def class_id(org: str, name: str) -> str:
    """A position class's node id: one per organisation and class name (case
    and spacing aside)."""
    import hashlib

    key = org + "\n" + " ".join(name.lower().split())
    # A short name for a node, not a secret. Never change it: the log's events replay to these ids.
    return "class-" + hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:16]


def _class_upsert(s: GraphStore, org: str, p: dict, changes: dict) -> None:
    # The id comes from the organisation and the name, not the payload: events
    # logged before the id took in the organisation carry the older form.
    cid = class_id(org, p["name"])
    if s.node(org, cid) is None:
        s.put_node(org, cid, "PositionClass", {"name": p["name"]})
    s.patch_node(org, cid, changes)


def _class_costs_set(s: GraphStore, org: str, p: dict) -> None:
    _class_upsert(s, org, p, {k: p.get(k) for k in ("planned_cost", "failure_cost", "availability_target")})


def _class_updated(s: GraphStore, org: str, p: dict) -> None:
    """class.updated: plain field changes on a class (its default replacement cost)."""
    _class_upsert(s, org, p, p["changes"])


def _document_added(s: GraphStore, org: str, p: dict) -> None:
    """A link to a document (a manual, a datasheet, an invoice) on an item, a
    position, or a position class (named, like the class's other events)."""
    target = p.get("target_id")
    if p.get("class_name"):
        _class_upsert(s, org, {"name": p["class_name"]}, {})
        target = class_id(org, p["class_name"])
    s.put_node(org, p["id"], "Document", {"title": p["title"], "url": p["url"], "kind": p["kind"],
                                          "added_on": p["on"], "removed": False})
    s.put_edge(org, "OF", p["id"], target)


def _document_uploaded(s: GraphStore, org: str, p: dict) -> None:
    """A PDF kept in the workspace (its bytes are outside the graph, see
    documents.py), on an item, a position or a position class, like a link."""
    target = p.get("target_id")
    if p.get("class_name"):
        _class_upsert(s, org, {"name": p["class_name"]}, {})
        target = class_id(org, p["class_name"])
    s.put_node(org, p["id"], "Document", {"title": p["title"], "url": None, "kind": p["kind"],
                                          "added_on": p["on"], "removed": False, "stored": True,
                                          "file_name": p["file_name"], "size": p["size"], "sha256": p["sha256"]})
    s.put_edge(org, "OF", p["id"], target)


def _class_model_fitted(s: GraphStore, org: str, p: dict) -> None:
    _class_upsert(s, org, p, {"model": {k: p.get(k) for k in (
        "model_id", "distribution", "params", "extras", "unit", "fitted_on", "failures", "suspensions")}
        # A model by use: the class's failures on record when it was fitted (some may not be countable yet).
        | ({"failures_seen": p["failures_seen"]} if "failures_seen" in p else {})
        # The records' fingerprint (Dec 2026, model_basis.py): older fits compare by their counts.
        | ({"records": p["records"]} if "records" in p else {})})


def _proposal_made(s: GraphStore, org: str, p: dict) -> None:
    for old in s.inn(org, p["task_id"], "ABOUT"):
        if old["label"] == "Proposal" and old.get("status") == "pending":
            s.patch_node(org, old["id"], {"status": "superseded"})
    s.put_node(org, p["id"], "Proposal", {k: p.get(k) for k in (
        "kind", "current", "proposed", "reason", "made_on", "class_name")} | {"status": "pending"})
    s.put_edge(org, "ABOUT", p["id"], p["task_id"])


def _proposal_decided(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"status": p["decision"], "decided_on": p["on"], "note": p.get("note", "")})


def _interface_added(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Interface", {k: p.get(k, "") for k in ("name", "kind", "medium", "rating")}
               | {"created": p["on"]})
    s.put_edge(org, "FROM", p["id"], p["from_id"])
    s.put_edge(org, "TO", p["id"], p["to_id"])
    if p.get("realised_by"):
        s.put_edge(org, "REALISED_BY", p["id"], p["realised_by"])


def _group_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "RedundancyGroup", {k: p.get(k) for k in ("name", "k", "mode", "standby")}
               | {"duty": None, "created": p["on"]}
               # A built item's copy of its design's set: it follows the
               # design's until it's edited on the item (``overridden``, set by group.updated).
               | ({"design_group_id": p["design_group_id"]} if p.get("design_group_id") else {}))


def _group_member(add: bool):
    def project(s: GraphStore, org: str, p: dict) -> None:
        if add:
            s.put_edge(org, "IN_GROUP", p["position_id"], p["group_id"])
        else:
            s.delete_edge(org, "IN_GROUP", p["position_id"], p["group_id"])
    return project


def _duty_changed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["group_id"], {"duty": p["position_id"], "duty_since": p["on"]})


def _group_standby_set(s: GraphStore, org: str, p: dict) -> None:
    """group.standby_set (Nov 2026): how a standby set's spare takes over: the chance it starts
    when switched in (start_probability) and, warm, how fast it ages while waiting (dormancy, a
    share of the running rate). None clears one."""
    s.patch_node(org, p["group_id"], {"start_probability": p.get("start_probability"),
                                      "dormancy": p.get("dormancy")})


def stock_id(part_id: str, location_id: str) -> str:
    return f"stock-{part_id[:12]}-{location_id[:12]}"


PART_STOCKING = ("lead_time_days", "service_level", "repairable", "turnaround_days")


def _stocking_fields(changes: dict) -> dict:
    """A part's stock-level settings (#31) from an update, each only when given (null
    clears it): its replenishment lead time and target service level, and whether
    it's repaired and sent back (repairable, with the repair turnaround)."""
    from backend.services import spares

    out = {}
    try:
        for key, what in (("lead_time_days", "lead time (days)"), ("turnaround_days", "repair turnaround (days)")):
            if key in changes:
                out[key] = spares.duration(changes[key], what, spares.MAX_LEAD_DAYS)
        if "service_level" in changes:
            out["service_level"] = spares.service_level(changes["service_level"])
    except spares.SparesError as exc:
        raise Invalid(str(exc)) from None
    if "repairable" in changes and changes["repairable"] is not None:
        out["repairable"] = bool(changes["repairable"])
    return out


def _part_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Part", {k: p.get(k, "") for k in ("part_number", "name", "manufacturer", "unit", "notes")}
               | {"unit_cost": p.get("unit_cost"), "created": p["on"], "superseded_by": None}
               # What an import also knows of it (imports/parts.py).
               | {k: p[k] for k in ("external_id", "currency", "critical") if p.get(k)})


def _part_superseded(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"superseded_by": p["by_id"]})
    s.put_edge(org, "SUPERSEDED_BY", p["id"], p["by_id"])


def _parts_interchangeable(s: GraphStore, org: str, p: dict) -> None:
    s.put_edge(org, "INTERCHANGEABLE", p["a"], p["b"])
    s.put_edge(org, "INTERCHANGEABLE", p["b"], p["a"])


def _stock_adjusted(s: GraphStore, org: str, p: dict) -> None:
    sid = stock_id(p["part_id"], p["location_id"])
    node = s.node(org, sid)
    if node is None:
        s.put_node(org, sid, "Stock", {"quantity": 0.0, "reorder_point": None, "moves": []})
        s.put_edge(org, "OF", sid, p["part_id"])
        s.put_edge(org, "AT", sid, p["location_id"])
        node = s.node(org, sid)
    moves = (list(node.get("moves") or []) + [{"on": p["on"], "delta": p["delta"], "reason": p.get("reason", ""),
                                                "work_order_id": p.get("work_order_id")}])[-200:]
    s.patch_node(org, sid, {"quantity": round(node["quantity"] + p["delta"], 6), "moves": moves})


def _consumable_used(s: GraphStore, org: str, p: dict) -> None:
    """A consumable added at a position outside a work order's parts (salt into the
    pool, acid, a bag of stabiliser): what, how much, when, at what cost, and the
    store it came out of (whose stock.adjusted precedes this event). A use on a work
    order points at it (work_order_id)."""
    s.put_node(org, p["id"], "ConsumableUse", {
        "name": p["name"], "part_id": p.get("part_id"), "qty": p["qty"], "unit": p.get("unit", ""),
        "cost": p.get("cost"), "on": p["on"], "at": p.get("at"), "note": p.get("note", ""),
        "work_order_id": p.get("work_order_id"), "from_location_id": p.get("from_location_id"), "removed": False})
    s.put_edge(org, "USED_AT", p["id"], p["position_id"])
    if p.get("part_id"):
        s.put_edge(org, "OF", p["id"], p["part_id"])


def _stock_counted(s: GraphStore, org: str, p: dict) -> None:
    """A stock count (Nov 2026): what was on the shelf on the day it was counted. The service works
    out the difference from what the system held that day (``delta``: anything booked after the
    count still stands), so replay needs nothing but the payload. The latest count is kept."""
    _stock_adjusted(s, org, {**p, "delta": p["delta"], "reason": p.get("reason") or "Stock count"})
    sid = stock_id(p["part_id"], p["location_id"])
    node = s.node(org, sid)
    moves = list(node.get("moves") or [])
    if moves:
        moves[-1] = {**moves[-1], "count": p["counted"]}
    patch = {"moves": moves}
    if not (node.get("counted") or {}).get("on") or node["counted"]["on"] <= p["on"]:
        patch["counted"] = {"on": p["on"], "quantity": p["counted"], "by": p.get("by", "")}
    s.patch_node(org, sid, patch)


def _stock_reorder_set(s: GraphStore, org: str, p: dict) -> None:
    sid = stock_id(p["part_id"], p["location_id"])
    if s.node(org, sid) is None:
        _stock_adjusted(s, org, {**p, "delta": 0, "reason": "reorder point set"})
    s.patch_node(org, sid, {"reorder_point": p["reorder_point"]})


def _position_part_listed(s: GraphStore, org: str, p: dict) -> None:
    """A catalogue part on a position's parts list: the part that replaces what's
    fitted, or a component or consumable its maintenance uses."""
    s.put_node(org, p["id"], "PartListing", {
        "role": p["role"], "quantity": p["quantity"], "critical": p.get("critical", False),
        "min_on_hand": p.get("min_on_hand"), "notes": p.get("notes", ""), "listed": p["on"], "removed": False})
    s.put_edge(org, "LISTED_AT", p["id"], p["position_id"])
    s.put_edge(org, "LISTS", p["id"], p["part_id"])
