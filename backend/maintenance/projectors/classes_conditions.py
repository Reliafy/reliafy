"""Projectors: item classes, manufacturers and conditions."""

from __future__ import annotations

from backend.maintenance.store import GraphStore


# ---- item classes and manufacturers -------------------------------------------------

def _item_class_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "ItemClass", {
        "name": p["name"], "code": p.get("code", ""), "level": p.get("level", ""),
        "description": p.get("description", ""), "attributes": p.get("attributes") or [],
        "source": p.get("source", ""), "created": p["on"]})
    if p.get("parent_id"):
        s.put_edge(org, "PART_OF", p["id"], p["parent_id"])


def _link(edge: str, key: str):
    """An item or part linked to one node by ``edge`` (its item class, its part, its
    manufacturer), replacing any link before; None unlinks it."""
    def project(s: GraphStore, org: str, p: dict) -> None:
        for old in s.out(org, p["target_id"], edge):
            s.delete_edge(org, edge, p["target_id"], old["id"])
        if p.get(key):
            s.put_edge(org, edge, p["target_id"], p[key])
    return project


def _manufacturer_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Manufacturer", {"name": p["name"], "aliases": p.get("aliases") or [],
                                              "created": p["on"]})


def _manufacturer_merged(s: GraphStore, org: str, p: dict) -> None:
    """One manufacturer folded into another: its links move across, and its name and
    aliases become the other's aliases (the payload carries the list)."""
    old, into = p["id"], p["into_id"]
    for src in s.inn(org, old, "MADE_BY"):
        s.delete_edge(org, "MADE_BY", src["id"], old)
        s.put_edge(org, "MADE_BY", src["id"], into)
    s.patch_node(org, into, {"aliases": p["aliases"]})
    s.patch_node(org, old, {"merged_into": into, "merged_on": p["on"]})


# ---- conditions: what positions, locations and items are exposed to ------------------

def _condition_created(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Condition", {
        "name": p["name"], "code": p.get("code", ""), "description": p.get("description", ""),
        "kind": p.get("kind") or "presence", "unit": p.get("unit", ""), "source": p.get("source", ""),
        "created": p["on"]})
    if p.get("parent_id"):
        s.put_edge(org, "PART_OF", p["id"], p["parent_id"])


def _condition_applied(s: GraphStore, org: str, p: dict) -> None:
    """A condition applied to a location, position, item or connection (EXPOSED_TO, with
    its value and note), or excluded there (NOT_EXPOSED_TO: an inherited one stops);
    either replaces the other."""
    for edge in ("EXPOSED_TO", "NOT_EXPOSED_TO"):
        s.delete_edge(org, edge, p["target_id"], p["condition_id"])
    if p.get("excluded"):
        s.put_edge(org, "NOT_EXPOSED_TO", p["target_id"], p["condition_id"], {"note": p.get("note", ""), "on": p["on"]})
    else:
        s.put_edge(org, "EXPOSED_TO", p["target_id"], p["condition_id"],
                   {"value": p.get("value"), "note": p.get("note", ""), "on": p["on"]})


def _condition_removed(s: GraphStore, org: str, p: dict) -> None:
    for edge in ("EXPOSED_TO", "NOT_EXPOSED_TO"):
        s.delete_edge(org, edge, p["target_id"], p["condition_id"])
