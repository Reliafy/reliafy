"""Deleting a branch of the tree, and undoing it.

"Delete" in the Explorer takes a position or a location out of use with
everything below it, and never refuses: the positions inside go, open work
orders on them are cancelled, their tasks and work packages are retired; a
location takes the locations inside it and the positions located there (with
everything inside those). Items fitted to a deleted position are taken out
(``item.removed``) and then retired (``item.retired``, Derryn, 7 Dec 2026): the
item goes with its position, keeping its fitments and age in the history. One
that can't be retired on its own (positions on it still in use, or an open work
order on the item) is kept unfitted instead. An item kept at a deleted location
that carries positions (a truck at the depot, its engine fitted) goes the same way:
its positions go, the items fitted to them retire, then it retires (unless it has an
open work order: then it's kept, with its positions, and loses its place). Other
items stored at a deleted location lose their place and are kept (they're spares,
managed on the Items page). Nothing is
erased: the log keeps every event, so the history stays and the whole branch
can be brought back as a unit.

It's built from the events each step already has (``position.retired``,
``item.removed``, ``work_order.cancelled``, ``task.retired``, ...), so every view
treats a deleted branch the way it treats one retired by hand. Three new events
make the delete and its undo possible (older logs replay unchanged):

* ``tree.deleted {id, n, root_id, kind, name, on, reason, positions, locations,
  tasks, packages, fitments, placements, work_orders, links}``: the record of one
  delete (a ``Deletion`` node; ``n`` numbers them, so the latest of a root is
  the one restored);
* ``items_retired`` (on ``tree.deleted``, from 7 Dec 2026): the items that delete
  retired (fitted there, or kept at a deleted location carrying positions); an undo
  restores them before refitting them;
* ``tree.restored {id, on}``: that delete was undone;
* ``fitment.reinstated {id, on}``: a fitment ended by a delete is open again
  (the item back where it was, as if never taken out);
* ``work_order.uncancelled {id, status, on}``: a work order cancelled by a delete
  is back at the status it had;
* ``placement.ended {id, on}``: an item stored at a deleted location no longer is
  (it has no place); ``placement.reinstated {id}`` puts it back there.

A product's design locations and the locations a built unit carries
(products.py) are its physical layout, not where its positions live: deleting
one takes the locations inside it, and the positions placed there lose their
place but stay (``position.updated`` clearing ``location_id``; the record's
``unplaced`` lists [position, location] pairs, and an undo puts them back).
Deleting a product's design, or a built unit's tree, takes its locations too.
"""

from __future__ import annotations

from backend.maintenance.store import GraphStore, new_id
from backend.maintenance.core import errors as _errors
from backend.maintenance.core import terms as _terms
from backend.maintenance.core import helpers as _helpers

MAX_DELETE_POSITIONS = 5000  # positions one delete takes (a guard against a runaway tree)
KINDS = ("position", "location")  # an item is deleted on its own page


# ---- projectors ---------------------------------------------------------------------------

_RECORD = ("root_id", "kind", "name", "on", "reason", "positions", "locations", "tasks", "packages",
           "fitments", "placements", "work_orders", "links")


def _tree_deleted(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Deletion", {k: p.get(k) for k in _RECORD} | {"n": p["n"], "restored": False}
               | ({"unplaced": p["unplaced"]} if p.get("unplaced") else {})
               | ({"items_retired": p["items_retired"]} if p.get("items_retired") else {}))


def _tree_restored(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"restored": True, "restored_on": p.get("on")})


def _fitment_reinstated(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"to": None, "end_reason": None, "failure_mode_id": None, "to_precision": None})


def _work_order_uncancelled(s: GraphStore, org: str, p: dict) -> None:
    wo = s.node(org, p["id"])
    history = list(wo.get("status_history") or []) + [{"status": p["status"], "on": p["on"],
                                                       "note": "Cancel undone."}]
    s.patch_node(org, p["id"], {"status": p["status"], "closed": None, "cancel_reason": "",
                                "status_history": history})


def _placement_ended(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"to": p["on"], "ended_by_delete": True})


def _placement_reinstated(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"to": None, "ended_by_delete": None})


PROJECTORS = {
    "tree.deleted": _tree_deleted,
    "placement.ended": _placement_ended,
    "placement.reinstated": _placement_reinstated,
    "tree.restored": _tree_restored,
    "fitment.reinstated": _fitment_reinstated,
    "work_order.uncancelled": _work_order_uncancelled,
}


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ---- the operations (a mixin of Maintenance) ----------------------------------------------

class TreeDeleteOps:
    """Methods added to ``Maintenance``."""

    def _delete_plan(self, kind: str, root_id: str) -> dict:
        """Everything one delete would take, worked out before anything is written."""
        if kind not in KINDS:
            raise _errors.Invalid("Delete a position or a location (an item is retired on its own page).")
        root = self._get(str(root_id or ""), kind.capitalize())
        if root.get("retired"):
            raise _errors.Invalid(f"{root.get('name') or 'That'} was already deleted (retired).")
        live_kids = self._live_children

        def subtree(top: str, label: str) -> list[str]:
            out, stack, seen = [], [top], set()
            while stack:
                nid = stack.pop()
                if nid in seen:
                    continue
                seen.add(nid)
                out.append(nid)
                stack.extend(c["id"] for c in live_kids(nid, label))
            return out

        locations: list[str] = subtree(root["id"], "Location") if kind == "location" else []
        unplaced: list[list[str]] = []
        if kind == "position":
            tops = [root["id"]]
            # A product's design or a built unit's tree: its own locations go with it.
            realm = self._position_realm(root["id"])
            if realm and realm[1] == root["id"]:
                locations = [loc["id"] for loc in self._realm_locations(realm)]
        elif self._location_realm(root):
            # A product's or built unit's layout: what's placed there stays, with no place.
            tops = []
            unplaced = [[n["id"], lid] for lid in locations for n in self.s.inn(self.org, lid, "LOCATED_AT")
                        if n["label"] == "Position" and not n.get("retired")]
        else:
            tops = [n["id"] for lid in locations for n in self.s.inn(self.org, lid, "LOCATED_AT")
                    if n["label"] == "Position" and not n.get("retired")]
        # An item kept at a deleted location that carries positions (a truck at the depot, its engine
        # fitted): the Explorer shows it under the location, so it goes the way a position does. Its
        # positions go and the items fitted to them retire, then it retires too, unless it has an open
        # work order (then it's kept, with its positions, and only loses its place, as a spare does).
        assemblies: list[dict] = []
        placed = self._loose_items(locations) if locations else []
        for it, _, pl in placed:
            kids = live_kids(it["id"], "Position")
            if kids and not any(w["label"] == "WorkOrder" and w["status"] in _terms.OPEN_STATUSES
                                for w in self.s.inn(self.org, it["id"], "ON")):
                assemblies.append({"id": it["id"], "name": it.get("name") or "", "placement_id": pl["id"]})
                tops += [c["id"] for c in kids]
        positions: list[str] = []
        seen: set[str] = set()
        for top in tops:
            for pid in subtree(top, "Position"):
                if pid not in seen:
                    seen.add(pid)
                    positions.append(pid)
                    if len(positions) > MAX_DELETE_POSITIONS:
                        raise _errors.Invalid(f"More than {MAX_DELETE_POSITIONS:,} positions would go at once: delete "
                                         "the systems inside it one at a time.")
        # Deepest first: what's inside goes before what holds it (and comes back after).
        depth = {pid: len(self._ancestor_ids(pid)) for pid in positions}
        positions.sort(key=lambda pid: -depth[pid])
        ldepth = {lid: len(self._ancestor_ids(lid)) for lid in locations}
        locations.sort(key=lambda lid: -ldepth[lid])
        nodes = positions + locations

        fitments = []
        for pid in positions:
            f = self.current_fitment(pid)
            if f:
                item = self.s.inn(self.org, f["id"], "IN")[0]
                # Retired with its position, unless it can't be retired on its own (positions on it in
                # use, an open work order on the item): then it's kept, unfitted.
                keep = bool(live_kids(item["id"], "Position")) or any(
                    w["label"] == "WorkOrder" and w["status"] in _terms.OPEN_STATUSES
                    for w in self.s.inn(self.org, item["id"], "ON"))
                fitments.append({"id": f["id"], "position_id": pid, "item_id": item["id"], "from": f["from"],
                                 "name": item.get("name") or "", "retire": not keep})
        work_orders, tasks, packages, seen_wo = [], [], [], set()
        for nid in nodes:
            for w in self.s.inn(self.org, nid, "ON"):
                if w["label"] == "WorkOrder" and w["status"] in _terms.OPEN_STATUSES and w["id"] not in seen_wo:
                    seen_wo.add(w["id"])
                    work_orders.append({"id": w["id"], "status": w["status"]})
            tasks += [t["id"] for t in self._tasks_on(nid)]
            for edge in ("PLANNED_FOR", "PLANNED_AT"):
                for pkg in self.s.inn(self.org, nid, edge):
                    if pkg["label"] == "WorkPackage" and not pkg.get("retired"):
                        packages += [x["id"] for x in reversed(self._package_tree(pkg)) if x["id"] not in packages]
        gone = set(positions)
        links, functions, modes = [], 0, 0
        for pid in positions:
            fns = self._functions_of(pid)
            functions += len(fns)
            modes += sum(1 for fm in self.s.out(self.org, pid, "CAN_FAIL_AS")
                         if not fm.get("retired") and not fm.get("merged_into"))
            for fn in fns:
                for ff in self._failures_of(fn["id"]):
                    # Its functional failures stop explaining failures above it (outside what goes).
                    for e in self.s.inn(self.org, ff["id"], "RESULTS_FROM"):
                        if self._ff_position_id(e["id"]) not in gone:
                            links.append([e["id"], ff["id"]])
        housed = {a["id"] for a in assemblies}
        placements = [{"id": pl["id"], "item_id": it["id"]} for it, _, pl in placed if it["id"] not in housed]
        stock = sum(1 for lid in locations for st in self.s.inn(self.org, lid, "AT")
                    if st["label"] == "Stock" and (st.get("quantity") or 0) > 0)
        carried = sum(len(live_kids(f["item_id"], "Position")) for f in fitments if not f["retire"])
        retired = [f for f in fitments if f["retire"]]
        return {
            "root": root, "kind": kind, "positions": positions, "locations": locations, "fitments": fitments,
            "placements": placements, "unplaced": unplaced, "assemblies": assemblies,
            "work_orders": work_orders, "tasks": tasks, "packages": packages, "links": links,
            "counts": {
                "positions": len(positions),
                "positions_inside": len(positions) - (1 if kind == "position" else 0),
                "locations": len(locations),
                "locations_inside": max(len(locations) - 1, 0),
                "items_retired": len(retired) + len(assemblies), "assemblies_retired": len(assemblies),
                "items_unfitted": len(fitments) - len(retired),
                "positions_on_unfitted_items": carried,
                "items_placed": len(placements), "stock_lines": stock, "positions_unplaced": len(unplaced),
                "tasks": len(tasks), "work_packages": len(packages), "open_work_orders": len(work_orders),
                "functions": functions, "failure_modes": modes, "links": len(links),
            },
        }

    @staticmethod
    def _delete_summary(plan: dict) -> str:
        """What goes, in a sentence: "Delete Propulsion and everything inside it? ..."."""
        c, root, kind = plan["counts"], plan["root"], plan["kind"]
        parts = []
        n = c["positions_inside"] if kind == "position" else c["positions"]
        if n:
            parts.append(_plural(n, "position"))
        if c["locations_inside"]:
            parts.append(_plural(c["locations_inside"], "location"))
        if c["items_unfitted"]:
            parts.append(f"{_plural(c['items_unfitted'], 'fitted item')} kept, unfitted")
        if c.get("positions_unplaced"):
            parts.append(f"{_plural(c['positions_unplaced'], 'position')} placed there kept, with no place")
        if c["tasks"]:
            parts.append(_plural(c["tasks"], "task"))
        if c["open_work_orders"]:
            parts.append(f"{_plural(c['open_work_orders'], 'open work order')} (cancelled)")
        what = f"Delete {root.get('name') or 'it'}" + (" and everything inside it" if parts else "") + "?"
        retires = ""
        if c.get("items_placed"):
            parts.append(f"{_plural(c['items_placed'], 'stored item')} kept, with no place")
        if c["items_retired"]:
            names = [x["name"] for x in TreeDeleteOps._retired_items(plan)]
            word = "item" if c.get("assemblies_retired") else "fitted item"
            retires = (f" Also retires {_plural(c['items_retired'], word)}: {', '.join(names[:5])}"
                       + (f" and {len(names) - 5} more" if len(names) > 5 else "") + ".")
        return what + (" " + ", ".join(parts) + "." if parts else "") + retires + " Its history stays in the log."

    def delete_preview(self, kind: str, root_id: str) -> dict:
        """What deleting a position or location would take (nothing written)."""
        plan = self._delete_plan(kind, root_id)
        return {"dry_run": True, "kind": kind, "id": plan["root"]["id"], "name": plan["root"].get("name"),
                **plan["counts"], "retired_items": self._retired_items(plan), "summary": self._delete_summary(plan)}

    @staticmethod
    def _retired_items(plan: dict) -> list[dict]:
        """The items a delete retires (fitted there, or kept there carrying positions), named for its
        confirm step."""
        return [{"id": f["item_id"], "name": f["name"]} for f in plan["fitments"] if f["retire"]] + [
            {"id": a["id"], "name": a["name"]} for a in plan.get("assemblies") or []]

    def delete_tree(self, kind: str, root_id: str, reason="") -> dict:
        """Delete a position or location and everything below it (see the module
        docstring). Never refuses for what's inside; items fitted to the positions
        that go are taken out and retired. Undo with :meth:`restore_deletion`."""
        plan = self._delete_plan(kind, root_id)
        root = plan["root"]
        reason = _helpers._text(reason, "reason")
        why = reason or f"Deleted with {root.get('name') or 'its parent'}."
        today = self.today()
        for w in plan["work_orders"]:
            self._emit("work_order.cancelled", {"id": w["id"], "on": today, "reason": why})
        for pkg in plan["packages"]:
            self._emit("package.retired", {"id": pkg, "on": today, "reason": why})
        for f in plan["fitments"]:
            self._emit("item.removed", {"fitment_id": f["id"], "on": max(today, f["from"] or today),
                                        "reason": "other", "failure_mode_id": None})
        for f in plan["fitments"]:
            if f["retire"]:
                self.retire_item(f["item_id"], why)
        for pl in plan["placements"]:
            self._emit("placement.ended", {"id": pl["id"], "on": today})
        for t in plan["tasks"]:
            self._emit("task.retired", {"id": t, "on": today, "reason": why})
        for effect_id, cause_id in plan["links"]:
            self._link_event("functional_failure.unlinked", effect_id, cause_id)
        for pid, _ in plan["unplaced"]:
            self._emit("position.updated", {"id": pid, "changes": {"location_id": None}})
        for pid in plan["positions"]:
            self._emit("position.retired", {"id": pid, "on": today, "reason": reason})
        for a in plan["assemblies"]:
            # Its positions are gone now, so it retires on its own (it keeps its place in the history).
            self.retire_item(a["id"], why)
        for lid in plan["locations"]:
            self._emit("location.retired", {"id": lid, "on": today, "reason": reason})
        retired_ids = [x["id"] for x in self._retired_items(plan)]
        did = new_id()
        self._emit("tree.deleted", {
            "id": did, "n": self.s.count(self.org, "Deletion") + 1, "root_id": root["id"], "kind": kind,
            "name": root.get("name") or "", "on": today, "reason": reason,
            "positions": plan["positions"], "locations": plan["locations"],
            "tasks": plan["tasks"], "packages": plan["packages"],
            "fitments": [{k: f[k] for k in ("id", "position_id", "item_id")} for f in plan["fitments"]],
            "placements": plan["placements"],
            "work_orders": plan["work_orders"], "links": plan["links"],
        } | ({"unplaced": plan["unplaced"]} if plan["unplaced"] else {})
          | ({"items_retired": retired_ids} if retired_ids else {}))
        return {"deleted": root["id"], "deletion_id": did, "kind": kind, "name": root.get("name"),
                **plan["counts"], "summary": self._delete_summary(plan).replace("?", ".", 1).replace(
                    "Delete ", "Deleted ", 1).replace(" Also retires ", " Also retired ", 1),
                "positions_retired": plan["positions"], "locations_retired": plan["locations"],
                "tasks_retired": plan["tasks"],
                "items_retired": retired_ids,
                "retired_items": self._retired_items(plan),
                "items_unfitted": [f["item_id"] for f in plan["fitments"] if not f["retire"]],
                "items_unplaced": [pl["item_id"] for pl in plan["placements"]],
                "positions_unplaced": [pid for pid, _ in plan["unplaced"]],
                "work_orders_cancelled": [w["id"] for w in plan["work_orders"]]}

    def _latest_deletion(self, root_id: str) -> dict | None:
        found = [d for d in self.s.nodes(self.org, "Deletion") if d.get("root_id") == root_id and not d.get("restored")]
        return max(found, key=lambda d: d.get("n") or 0) if found else None

    def restore_deletion(self, root_id: str) -> dict:
        """Undo the latest delete of a position or location: everything it took
        comes back as it was (what has changed since, such as an item fitted
        elsewhere, is left and listed in ``skipped``)."""
        d = self._latest_deletion(str(root_id or ""))
        if d is None:
            raise _errors.Invalid("Nothing deleted there to bring back.")
        root = self.s.node(self.org, d["root_id"])
        parent = self._parent(root["id"])
        if parent and parent.get("retired"):
            raise _errors.Invalid(f"{parent['name']} (what it sits inside) is deleted: restore that first.")
        today = self.today()
        skipped: list[str] = []

        def back(ids, event):
            done = []
            for nid in ids:
                node = self.s.node(self.org, nid)
                if node and node.get("retired"):
                    self._emit(event, {"id": nid, "on": today})
                    done.append(nid)
            return done

        locations = back(list(reversed(d.get("locations") or [])), "location.restored")
        positions = back(list(reversed(d.get("positions") or [])), "position.restored")
        # The items the delete retired come back first (with the tasks retired with them), then refit.
        items = []
        for iid in d.get("items_retired") or []:
            item = self.s.node(self.org, iid) or {}
            if item.get("retired"):
                self.restore_item(iid)
                items.append(iid)
        fitments = []
        for f in d.get("fitments") or []:
            fit = self.s.node(self.org, f["id"])
            if not fit or fit.get("to") is None or fit.get("voided"):
                continue
            item = self.s.node(self.org, f["item_id"]) or {}
            pos = self.s.node(self.org, f["position_id"]) or {}
            if self._current_fitment_of_item(f["item_id"]) or self.current_fitment(f["position_id"]) \
                    or item.get("retired") or pos.get("retired"):
                skipped.append(f"{item.get('name') or 'An item'} wasn't refitted to {pos.get('name') or 'its position'}: "
                               "it (or the position) has changed since.")
                continue
            self._emit("fitment.reinstated", {"id": f["id"], "on": today})
            fitments.append(f["id"])
        placements = []
        for pl in d.get("placements") or []:
            node = self.s.node(self.org, pl["id"])
            item = self.s.node(self.org, pl["item_id"]) or {}
            if not node or node.get("to") is None:
                continue
            now = self._placement_now(pl["item_id"])
            if now or self._current_fitment_of_item(pl["item_id"]) or item.get("retired"):
                skipped.append(f"{item.get('name') or 'An item'} wasn't put back where it was stored: it has moved "
                               "since.")
                continue
            self._emit("placement.reinstated", {"id": pl["id"]})
            placements.append(pl["id"])
        replaced = 0
        for pid, lid in d.get("unplaced") or []:
            pos, loc = self.s.node(self.org, pid), self.s.node(self.org, lid)
            if not pos or pos.get("retired") or not loc or loc.get("retired") or self._own_location(pid):
                skipped.append(f"{(pos or {}).get('name') or 'A position'} wasn't placed back at "
                               f"{(loc or {}).get('name') or 'its location'}: it has changed since.")
                continue
            self._emit("position.updated", {"id": pid, "changes": {"location_id": lid}})
            replaced += 1
        tasks = back(d.get("tasks") or [], "task.restored")
        packages = back(list(reversed(d.get("packages") or [])), "package.restored")
        work_orders = []
        for w in d.get("work_orders") or []:
            wo = self.s.node(self.org, w["id"])
            if wo and wo.get("status") == "cancelled":
                self._emit("work_order.uncancelled", {"id": w["id"], "status": w["status"], "on": today})
                work_orders.append(w["id"])
        links = 0
        for effect_id, cause_id in d.get("links") or []:
            ends = [self._ff_position_id(effect_id), self._ff_position_id(cause_id)]
            nodes = [self.s.node(self.org, x) for x in ends if x]
            if len(nodes) == 2 and not any(n.get("retired") for n in nodes) and not any(
                    c["id"] == cause_id for c in self.s.out(self.org, effect_id, "RESULTS_FROM")):
                self._link_event("functional_failure.linked", effect_id, cause_id)
                links += 1
        self._emit("tree.restored", {"id": d["id"], "on": today})
        return {"restored": d["root_id"], "deletion_id": d["id"], "kind": d["kind"], "name": d.get("name"),
                "positions_restored": len(positions), "locations_restored": len(locations),
                "items_refitted": len(fitments), "items_restored": len(items), "items_replaced": len(placements), "tasks_restored": len(tasks),
                "positions_placed_back": replaced,
                "work_packages_restored": len(packages), "work_orders_reopened": len(work_orders),
                "links_restored": links, "skipped": skipped}
