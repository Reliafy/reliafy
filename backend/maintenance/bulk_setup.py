"""Setting an asset up many parts at once (planning #1007).

Two shortcuts for the first build of a tree, each only the existing actions run
many times, so the event log reads exactly as if each had been done by hand:

- ``add_several_positions``: positions from a name pattern and a count ("Motor
  {n}" × 8) inside a position, an item or a product's design.
- ``fit_every_empty``: a new item fitted to every empty position inside a built
  item or an asset (a position or a place), all on one date: ``fit`` for each,
  a first install, never an edit of a fitment.

Each says what it would do first (``dry_run``, the default) and answers with
``undo``: what takes it back while nothing else has changed (the positions
retired; the fitments struck out and their new items retired), as maintenance
apply operations so an agent can send them back as one batch, plus the ids the
app's Undo sends to ``undo_add_several`` / ``undo_fit_every_empty``.
"""

from __future__ import annotations

import re

MAX_SEVERAL = 100  # positions one "Add several" makes
MAX_FIT_ALL = 500  # positions one "Fit every empty position" fits
SHOWN = 200  # rows listed in an answer
_N = re.compile(r"\{n\}")


def _sv():
    from backend.maintenance import service

    return service


def several_names(pattern, count, start=1) -> list[str]:
    """The names a pattern makes: "{n}" is the number ("Motor {n}" → Motor 1, Motor 2, …);
    a pattern without it gets the number at the end ("Leg" → Leg 1, Leg 2, …)."""
    sv = _sv()
    pattern = sv._text(pattern, "name pattern", required=True)
    try:
        count, start = int(count), int(1 if start in (None, "") else start)
    except (TypeError, ValueError):
        raise sv.Invalid("Give how many as a whole number, and the first number as one too.") from None
    if not 1 <= count <= MAX_SEVERAL:
        raise sv.Invalid(f"Add between 1 and {MAX_SEVERAL} positions at a time.")
    if not 0 <= start <= 1_000_000:
        raise sv.Invalid("Start numbering at 0 or more.")
    if not _N.search(pattern):
        pattern = f"{pattern} {{n}}"
    return [_N.sub(str(start + i), pattern) for i in range(count)]


class BulkSetupOps:
    """Methods added to ``Maintenance``."""

    # -- Add several: positions from a pattern

    def add_several_positions(self, parent_id, pattern, count, start=1, position_class="", tag_pattern="",
                              dry_run: bool = True) -> dict:
        """Positions inside ``parent_id`` (a position, an item, or a product's design) named from
        ``pattern`` ("{n}" the number, from ``start``) × ``count``. tag_pattern: their tags the same way
        (optional). A name already used directly inside is skipped, so running it twice adds nothing
        twice. dry_run (the default) only says what it would make."""
        sv = _sv()
        parent = self._parent_node(str(parent_id or ""))
        names = several_names(pattern, count, start)
        tags = several_names(tag_pattern, count, start) if str(tag_pattern or "").strip() else [""] * len(names)
        position_class = sv._text(position_class, "class")
        there = {(c.get("name") or "").strip().lower() for c in self._live_children(parent["id"], "Position")}
        plan = [(n, t) for n, t in zip(names, tags) if n.strip().lower() not in there]
        skipped = [n for n in names if n.strip().lower() in there]
        out = {"dry_run": dry_run, "parent": {"id": parent["id"], "name": parent["name"], "kind": parent["label"]},
               "names": [n for n, _ in plan], "skipped": skipped, "count": len(plan), "position_class": position_class}
        if dry_run or not plan:
            return out | {"positions": [], "undo": [], "position_ids": []}
        self._quota("Position", sv.MAX_POSITIONS, adding=len(plan))
        made = []
        for name, tag in plan:
            p = self.create_position(name, tag, parent["id"], position_class)
            made.append({"id": p["id"], "name": p["name"]})
        ids = [p["id"] for p in made]
        return out | {"positions": made[:SHOWN], "position_ids": ids,
                      "undo": [{"do": "positions.retire", "args": {"position_id": p["id"]}, "confirm": p["name"]}
                               for p in reversed(made)]}

    def undo_add_several(self, position_ids) -> dict:
        """Take back an Add several: each position retired, checked first (all or none). Refused
        once anything has been fitted to, or added inside, one of them."""
        sv = _sv()
        ids = [str(i) for i in (position_ids or []) if i]
        if not ids or len(ids) > MAX_SEVERAL:
            raise sv.Invalid(f"Name the positions to take back (1 to {MAX_SEVERAL}).")
        nodes = [self._get(i, "Position") for i in ids]
        for p in nodes:
            if p.get("retired"):
                raise sv.Invalid(f"{p['name']} has been deleted already: nothing was undone.")
            why = self._position_retire_blockers(p["id"], named=True)
            if why or self._live_children(p["id"], "Position"):
                raise sv.Invalid(f"{p['name']} has changed since (something is fitted or inside it): nothing was "
                                 "undone. Delete the positions you don't want one by one.")
        for p in nodes:
            self.retire_position(p["id"], "Undone: added several")
        return {"undone": len(nodes), "names": [p["name"] for p in nodes][:SHOWN]}

    # -- Fit every empty position new on a date

    def _empty_positions(self, root_id: str, leaves_only: bool) -> tuple[dict, list[dict], list[dict]]:
        """The root, the empty positions inside it (tree order: top first, then by name) and those
        left out (with why)."""
        sv = _sv()
        root = self.s.node(self.org, str(root_id or ""))
        if root is None or root.get("retired") or root["label"] not in ("Position", "Location"):
            raise sv.NotFound(root_id)
        if root["label"] == "Position":
            self._not_a_design(root["id"])
        elif (self._location_realm(root) or ("",))[0] == "design":
            raise sv.Invalid("This is a product's layout: fit items into an item built from the product.")
        read = self._tree_read(shape_only=True)
        rows = read["positions"]
        inside = self.positions_inside(root["id"], read)
        kids: dict[str | None, list[str]] = {}
        for pid in inside:
            kids.setdefault(rows[pid]["parent_id"], []).append(pid)
        ordered, seen = [], set()

        def name_of(pid):
            return (rows[pid].get("name") or "").lower()

        tops = sorted((pid for pid in inside if rows[pid]["parent_id"] not in inside), key=name_of)
        stack = list(reversed(tops))
        while stack:
            pid = stack.pop()
            if pid in seen:
                continue
            seen.add(pid)
            ordered.append(pid)
            stack.extend(sorted(kids.get(pid, []), key=name_of, reverse=True))
        fit, left = [], []
        for pid in ordered:
            node = self.s.node(self.org, pid)
            if node is None or node.get("retired"):
                continue
            if self.current_fitment(pid):
                continue
            row = {"id": pid, "name": node["name"]}
            if leaves_only and self._live_children(pid, "Position"):
                left.append(row | {"why": "positions inside it"})
                continue
            fit.append(row)
        return root, fit, left

    def fit_every_empty(self, root_id, on=None, from_precision=None, leaves_only: bool = False,
                        name_from: str = "position", dry_run: bool = True) -> dict:
        """Fit a new item to every empty position inside ``root_id`` (a built item's top position, a
        position or a place), each gone in on ``on`` (required; rough if need be, with from_precision):
        the fit action once per position, a first install, so each position's tasks count from then.
        Each new item is named after its position (name_from "position") or the position's class when
        it has one (name_from "class"). leaves_only: leave positions that have positions inside them
        empty (an assembly whose parts are fitted one by one). dry_run (the default) only lists them."""
        sv = _sv()
        if not str(on or "").strip():
            raise sv.Invalid(sv.FIT_DATE_NEEDED)
        day, precision = sv.dated(on, from_precision, "fitted date", today=self.today())
        if name_from not in ("position", "class"):
            raise sv.Invalid("Name the new items after the position or its class.")
        root, todo, left = self._empty_positions(root_id, bool(leaves_only))
        if len(todo) > MAX_FIT_ALL:
            raise sv.Invalid(f"{len(todo):,} empty positions is more than {MAX_FIT_ALL} at once: pick a branch "
                             "lower down.")

        def item_name(row):
            node = self.s.node(self.org, row["id"]) or {}
            cls = (node.get("position_class") or "").strip()
            return (cls if name_from == "class" and cls else "") or node.get("name") or "Item"

        rows = [{"position_id": r["id"], "position": r["name"], "path": self._path_text(r["id"], root["id"]),
                 "item_name": item_name(r)} for r in todo]
        out = {"dry_run": dry_run, "root": {"id": root["id"], "name": root["name"], "kind": root["label"]},
               "on": day, "count": len(rows), "positions": rows[:SHOWN], "left_empty": left[:SHOWN]}
        if precision != "exact":
            out["from_precision"] = precision
        if dry_run or not rows:
            return out | {"fitments": [], "undo": []}
        self._quota("Item", sv.MAX_ITEMS, adding=len(rows))
        done = []
        for row in rows:
            item = self.create_item(row["item_name"])
            self.fit(row["position_id"], item_id=item["id"], on=day,
                     from_precision=precision if precision != "exact" else None)
            fitment = self.current_fitment(row["position_id"])
            done.append({"fitment_id": fitment["id"], "item_id": item["id"], "position_id": row["position_id"],
                         "item_name": item["name"]})
        undo = []
        for f in reversed(done):
            why = "Undone: fit every empty position"
            undo += [{"do": "fitments.void", "args": {"fitment_id": f["fitment_id"], "reason": why},
                      "confirm": f["item_name"]},
                     {"do": "items.retire", "args": {"item_id": f["item_id"], "reason": why}, "confirm": f["item_name"]}]
        return out | {"fitments": done, "undo": undo}

    def _path_text(self, position_id: str, root_id: str) -> str:
        """The way from just below the root down to a position: "Motor bay › Motor 3"."""
        names, seen = [], False
        for step in self._position_path(position_id):
            if seen:
                names.append(step["name"])
            elif step["id"] == root_id:
                seen = True
        names.append((self.s.node(self.org, position_id) or {}).get("name") or "")
        return " › ".join(names)

    def undo_fit_every_empty(self, fitments) -> dict:
        """Take back a Fit every empty position: each fitment struck out and its new item retired,
        checked first (all or none). Refused once one has been removed, replaced or moved, or the
        item has a position of its own in use."""
        sv = _sv()
        rows = [f for f in (fitments or []) if isinstance(f, dict) and f.get("fitment_id") and f.get("item_id")]
        if not rows or len(rows) > MAX_FIT_ALL:
            raise sv.Invalid(f"Name the fitments to take back (1 to {MAX_FIT_ALL}).")
        checked = []
        for f in rows:
            fitment = self._get(str(f["fitment_id"]), "Fitment")
            item = self._get(str(f["item_id"]), "Item")
            held = self.s.inn(self.org, fitment["id"], "IN")
            if fitment.get("voided") or fitment.get("to") is not None or not held or held[0]["id"] != item["id"]:
                raise sv.Invalid(f"{item['name']} has been removed, replaced or moved since: nothing was undone.")
            if item.get("retired") or self._live_children(item["id"], "Position"):
                raise sv.Invalid(f"{item['name']} has changed since: nothing was undone.")
            checked.append((fitment, item))
        for fitment, item in checked:
            self.void_fitment(fitment["id"], "Undone: fit every empty position")
            self.retire_item(item["id"], "Undone: fit every empty position")
        return {"undone": len(checked), "names": [i["name"] for _, i in checked][:SHOWN]}
