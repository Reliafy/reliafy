"""Projectors: positions, locations and items."""

from __future__ import annotations

from backend.maintenance.imports.events import external_of
from backend.maintenance.store import GraphStore
from backend.maintenance.projectors.notes import _note_entry


# ---- projectors: event payload -> graph ------------------------------------------
# Projectors read only the payload (never the clock), so replaying the log
# gives the same graph.

def _position_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Position", {
        "name": p["name"], "tag": p.get("tag", ""), "position_class": p.get("position_class", ""),
        "description": p.get("description", ""), "created": p["on"],
        # How it's used (load, environment, hours): only on events that carry it,
        # so replaying older events gives the same node as before.
        **({"operating_context": p["operating_context"]} if p.get("operating_context") else {}),
        **external_of(p),
    })
    if p.get("parent_id"):
        s.put_edge(org, "PART_OF", p["id"], p["parent_id"])
    if p.get("location_id"):
        s.put_edge(org, "LOCATED_AT", p["id"], p["location_id"])


def _position_never_fails_set(s: GraphStore, org: str, p: dict) -> None:
    """A position marked as never failing (a frame, a bracket: it always works) or back to one
    that can fail."""
    s.patch_node(org, p["id"], {"never_fails": bool(p.get("never_fails"))})


def _position_updated(s: GraphStore, org: str, p: dict) -> None:
    changes = {k: v for k, v in p["changes"].items() if k not in ("parent_id", "location_id")}
    if changes:
        s.patch_node(org, p["id"], changes)
    if "parent_id" in p["changes"]:
        for parent in s.out(org, p["id"], "PART_OF"):
            s.delete_edge(org, "PART_OF", p["id"], parent["id"])
        if p["changes"]["parent_id"]:
            s.put_edge(org, "PART_OF", p["id"], p["changes"]["parent_id"])
    # Where the position is (None: it inherits its parent's again).
    if "location_id" in p["changes"]:
        for place in s.out(org, p["id"], "LOCATED_AT"):
            s.delete_edge(org, "LOCATED_AT", p["id"], place["id"])
        if p["changes"]["location_id"]:
            s.put_edge(org, "LOCATED_AT", p["id"], p["changes"]["location_id"])


def _location_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Location", {"name": p["name"], "description": p.get("description", "")})
    if p.get("parent_id"):
        s.put_edge(org, "PART_OF", p["id"], p["parent_id"])


def _item_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Item", {
        "name": p["name"], "serial": p.get("serial", ""), "part_number": p.get("part_number", ""),
        "manufacturer": p.get("manufacturer", ""), "model": p.get("model", ""),
        "nameplate": p.get("nameplate") or {}, "notes": p.get("notes", ""), "created": p["on"],
        "note_history": _note_entry([], p["on"], "set", p.get("notes", "")), **external_of(p),
    })
    # The catalogue part (make and model) it is, when it was made from one.
    if p.get("part_id"):
        s.put_edge(org, "OF_PART", p["id"], p["part_id"])
