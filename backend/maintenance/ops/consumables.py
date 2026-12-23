"""Maintenance: consumables used at a position."""

from __future__ import annotations

from datetime import date, timedelta

from backend.maintenance.store import new_id
from backend.services import time_zones
from backend.maintenance.core.dates_costs import _dated_view, warranty_view
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.helpers import _day, _number, _text
from backend.maintenance.core.limits import MAX_AMOUNT
from backend.maintenance.core.measurements import _future_reading, _reading_time, _subject
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.projectors.records import class_id
from backend.maintenance.core import limits as _limits


class ConsumableOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: consumables used at a position."""

    # ---- consumables used at a position (Nov 2026) ---------------------------------------
    # Salt added to the pool is neither a reading nor a setting: it's a consumption. A
    # consumable is a catalogue part (or, with none, a name) used at a position: each
    # addition is a consumable.used event, taken out of stock at a store when the part has
    # enough there (the existing stock.adjusted). A part used on a work order at the
    # position (work_order.part_used) counts too. The Measurements tab lists one row per
    # consumable listed on a position's parts list (role consumable) or used there.

    MAX_CONSUMABLE_USES = 200

    def _places_up(self, position_id: str) -> list[str]:
        """The locations a position is at, nearest first: its own (or the nearest
        parent's) and the places that contain it."""
        node, seen = self.s.node(self.org, position_id), set()
        loc = None
        while node and node["id"] not in seen:
            seen.add(node["id"])
            at = self.s.out(self.org, node["id"], "LOCATED_AT")
            if at:
                loc = at[0]
                break
            up = [x for x in self.s.out(self.org, node["id"], "PART_OF") if x["label"] == "Position"]
            node = up[0] if up else None
        out = []
        while loc and loc["id"] not in out:
            out.append(loc["id"])
            up = [x for x in self.s.out(self.org, loc["id"], "PART_OF") if x["label"] == "Location"]
            loc = up[0] if up else None
        return out

    def _consumable_store(self, part_id: str, position_id: str, qty: float, location_id=None) -> str | None:
        """Where a use comes out of stock: the store given, else one holding enough,
        nearest the position first (its place, then the places containing it), then the
        fullest. None when no store holds enough (the use is recorded without a stock
        movement)."""
        if location_id:
            return location_id
        held = {}
        for st in self._stocks(part_id):
            at = self.s.out(self.org, st["id"], "AT")
            if at and not at[0].get("retired") and st.get("quantity", 0) >= qty:
                held[at[0]["id"]] = st["quantity"]
        if not held:
            return None
        for loc in self._places_up(position_id):
            if loc in held:
                return loc
        return max(held, key=lambda k: held[k])

    def record_consumable_use(self, position_id: str, qty, part_id=None, name="", unit=None, cost=None, on=None,
                              note="", work_order_id=None, at=None, from_location_id=None) -> dict:
        """A consumable added at a position: qty of a catalogue part (part_id) or of a
        named one (name, with its unit), on a day (default today; at: a time of day),
        with its cost (default qty × the part's unit cost) and a note. A catalogue part
        comes out of stock at a store holding enough (nearest the position first); the
        answer says which. work_order_id: the work order it was added on. Returns the
        position's consumable row for it."""
        position = self._get(position_id, "Position")
        if position.get("retired"):
            raise Invalid("That position has been retired.")
        amount = _number(qty, "quantity", 0, MAX_AMOUNT)
        if amount <= 0:
            raise Invalid("The quantity must be more than 0.")
        part = self._live_part(part_id) if part_id else None
        label = part["name"] if part else _text(name, "consumable's name", required=True)[:200]
        unit = (part.get("unit") if part and not unit else _text(unit, "unit")[:20]) or ""
        if part and part.get("unit") and unit and unit.lower() != str(part["unit"]).lower():
            raise Invalid(f"{part['name']} is counted in {part['unit']}: give the quantity in {part['unit']}.")
        if cost in (None, "") and part and part.get("unit_cost") is not None:
            cost = round(amount * part["unit_cost"], 2)
        timed = {}
        if at not in (None, ""):
            day, stamp, _prec = _reading_time(at, None, self.tz, time_zones.now(), "use")
            timed = {"at": stamp} if stamp else {}
        else:
            day = _day(on, today=self.today())
        if day > self.today():
            raise _future_reading(time_zones.now(), self.tz, what="use")
        if work_order_id:
            self._need_work_management()
            self._open_or_closed(work_order_id)
        store = self._consumable_store(part["id"], position_id, amount, from_location_id) if part else None
        if store:
            self.adjust_stock(part["id"], store, -amount, f"used at {position['name']}"[:200], on=day,
                              work_order_id=work_order_id)
        use_id = new_id()
        self._emit("consumable.used", {
            "id": use_id, "position_id": position_id, "part_id": part["id"] if part else None, "name": label,
            "qty": amount, "unit": unit, "cost": self._amount(cost, "cost"), "on": day, **timed,
            "note": _text(note, "note"), "work_order_id": work_order_id or None, "from_location_id": store})
        row = next((r for r in self._consumable_rows(position_id)
                    if (r["part"] and part and r["part"]["id"] == part["id"]) or (not part and not r["part"]
                                                                                  and r["name"].lower() == label.lower())),
                   None)
        return {"use_id": use_id, "from_location": store and self.s.node(self.org, store)["name"], "consumable": row}

    def _consumable_rows(self, position_id: str) -> list[dict]:
        """A position's consumables: each part listed as a consumable on its parts list,
        and each part or name used there (consumable.used, or a work order's part used),
        with its uses newest first, stock by store, and what the LSA of the position's
        tasks says a dose is (lsa: [{task, qty, unit, interval, interval_unit}])."""
        position = self.s.node(self.org, position_id)
        rows: dict[str, dict] = {}

        def row_for(part, name, unit=""):
            key = f"part:{part['id']}" if part else f"name:{name.strip().lower()}"
            if key not in rows:
                rows[key] = {"key": f"{position_id}:{key}", "position": {"id": position_id, "name": position["name"]},
                             "name": part["name"] if part else name.strip(),
                             "unit": (part.get("unit") if part else unit) or unit or "",
                             "part": part and {"id": part["id"], "part_number": part["part_number"], "name": part["name"],
                                               "unit": part.get("unit") or "", "unit_cost": part.get("unit_cost")},
                             "listing_id": None, "uses": []}
            return rows[key]

        for x in self._listings_at(position_id):
            if x.get("role") == "consumable":
                pt = self.s.out(self.org, x["id"], "LISTS")[0]
                row_for(pt, pt["name"])["listing_id"] = x["id"]
        for u in self.s.inn(self.org, position_id, "USED_AT"):
            if u["label"] != "ConsumableUse" or u.get("removed"):
                continue
            pt = self.s.node(self.org, u["part_id"]) if u.get("part_id") else None
            wo = self.s.node(self.org, u["work_order_id"]) if u.get("work_order_id") else None
            store = self.s.node(self.org, u["from_location_id"]) if u.get("from_location_id") else None
            row_for(pt, u["name"], u.get("unit", ""))["uses"].append({
                "id": u["id"], "on": u["on"], "at": u.get("at"), "qty": u["qty"], "cost": u.get("cost"),
                "note": u.get("note", ""), "work_order": wo and {"id": wo["id"], "number": wo["number"]},
                "from_location": store and {"id": store["id"], "name": store["name"]}})
        # A consumable part used on a work order at the position (its parts used).
        for wo in self.s.inn(self.org, position_id, "ON"):
            if wo["label"] != "WorkOrder" or wo.get("status") == "cancelled":
                continue
            for e in self.s.inn(self.org, wo["id"], "OF"):
                if e["label"] != "PartUse" or e.get("removed") or not e.get("part_id"):
                    continue
                key = f"part:{e['part_id']}"
                if key not in rows:
                    continue
                rows[key]["uses"].append({
                    "id": e["id"], "on": wo.get("closed") or wo.get("opened") or "", "at": None, "qty": e["quantity"],
                    "cost": None if e.get("unit_cost") is None else round(e["quantity"] * e["unit_cost"], 2),
                    "note": e.get("note", ""), "work_order": {"id": wo["id"], "number": wo["number"]},
                    "from_location": None})
        tasks = self._tasks_on(position_id)
        for r in rows.values():
            r["uses"].sort(key=lambda u: (u["on"] or "", u["at"] or ""), reverse=True)
            r["uses"] = r["uses"][:self.MAX_CONSUMABLE_USES]
            if r["part"]:
                r["part"]["stock"] = [{"location": s_["location"], "on_hand": s_["on_hand"]}
                                      for s_ in self._stock_brief(r["part"]["id"])]
            names = {r["name"].lower()} | ({r["part"]["name"].lower()} if r["part"] else set())
            r["lsa"] = [{"task": {"id": t["id"], "name": t["name"]}, "qty": c.get("qty"), "unit": c.get("unit", ""),
                         "interval": t.get("interval"), "interval_unit": t.get("unit")}
                        for t in tasks for c in ((t.get("resources") or {}).get("consumables") or [])
                        if str(c.get("name", "")).strip().lower() in names]
        return sorted(rows.values(), key=lambda r: r["name"].lower())

    def _stock_brief(self, part_id: str) -> list[dict]:
        out = []
        for st in self._stocks(part_id):
            at = self.s.out(self.org, st["id"], "AT")
            if at and not at[0].get("retired"):
                out.append({"location": {"id": at[0]["id"], "name": at[0]["name"]}, "on_hand": st.get("quantity", 0)})
        return sorted(out, key=lambda x: x["location"]["name"].lower())

    def points_at(self, position_ids=(), item_ids=(), location_ids=()) -> dict:
        """The live measurement points on several positions and items at once (the
        Explorer's Measurements tab: a branch of the tree), each as ``point`` gives it
        (its position or item, latest reading, limits, status and recent readings).
        Ids that aren't a position or an item here are skipped. At most
        MAX_POINTS_AT points; ``more`` says some were left out. ``channels``: the live
        signal channels (sensors that send snapshots) on the same positions and items,
        each as ``channel_row`` gives it (the tab lists them beside the points).
        ``consumables``: what's added at the positions (salt, acid), as _consumable_rows."""
        out, channels, seen = [], [], set()
        more = False
        for label, ids in (("Position", position_ids), ("Item", item_ids), ("Location", location_ids)):
            for nid in ids:
                if nid in seen or not self.s.node(self.org, nid, label):
                    continue
                seen.add(nid)
                for x in self.s.inn(self.org, nid, "ON"):
                    if x.get("retired"):
                        continue
                    if x["label"] == "SignalChannel":
                        channels.append(self.channel_row(x))
                    elif x["label"] == "MeasurementPoint" and not more:
                        if len(out) >= self.MAX_POINTS_AT:
                            more = True
                            continue
                        out.append(self.point(x["id"]))
        channels.sort(key=lambda c: c["name"].lower())
        # The consumables used (or listed) at the positions: the tab's consumable rows.
        consumables = [r for pid in position_ids if self.s.node(self.org, pid, "Position")
                       for r in self._consumable_rows(pid)]
        return {"points": out, "more": more, "channels": channels, "consumables": consumables}

    def item(self, id: str) -> dict:
        """An item: its details and nameplate, where it's fitted and where it is now
        (fitted: its position's location; otherwise where it's placed, or last_at:
        where it came out), every position it has been fitted to, its placements, its
        own positions (an engine's turbos) and photos; its own tasks (they follow it),
        work orders and measurement points (an hour meter of its own)."""
        item = self._get(id, "Item")
        fitments = sorted(self._fitments_of(id), key=lambda f: f["from"], reverse=True)
        current = next((f for f in fitments if f.get("to") is None), None)
        placements = sorted([p for p in self.s.out(self.org, id, "IN") if p["label"] == "Placement"],
                            key=lambda p: p["from"], reverse=True)
        where = self.whereabouts(id)
        placed_now = (self._placement_now(id) or ({},))[0].get("id")
        own = [c for c in self.s.inn(self.org, id, "PART_OF") if c["label"] == "Position" and not c.get("retired")]
        failed = self._reported_failures(fitments)
        fitted_to = current and self._fitment_view(current)["position"]
        position = fitted_to and self.s.node(self.org, fitted_to["id"])
        cls = self._class_key(position) if position else ""
        class_cost = cls and (self.s.node(self.org, class_id(self.org, cls)) or {}).get("replacement_cost")
        return {
            **{k: item.get(k, "") for k in self.ITEM_FIELDS}, "id": id, "external_id": item.get("external_id", ""),
            "nameplate": item.get("nameplate") or {},
            "note_history": item.get("note_history") or [], "retired": bool(item.get("retired")),
            "retired_on": item.get("retired_on") if item.get("retired") else None,
            "out_of_service": self._service_view(id),
            "created": item.get("created"), "coordinates": item.get("coordinates"),
            **{k: _dated_view(item.get(k)) for k in ("purchase_date", "in_service_date", "manufacture_date")},
            "replacement_cost": item.get("replacement_cost"),
            "class_replacement_cost": class_cost and {**class_cost, "position_class": self._class_label(cls),
                                                      "class_key": cls},
            "warranty": warranty_view(item.get("warranty"), self.today()),
            "documents": self.documents_of(id),
            "fitted_to": fitted_to,
            **where,
            # Each fitment, and the failure a report gives it (it can still be fitted).
            "history": [{**self._fitment_view(f), **({"failed": failed[f["id"]]} if f["id"] in failed else {})}
                        for f in fitments],
            # Every placement; current marks the one that says where it is now (none while
            # it's fitted: older placements of a fitted item stay here as history).
            "placements": [{"from": p["from"], "to": p.get("to"), "current": p["id"] == placed_now,
                            "location": (lambda l: l and {"id": l[0]["id"], "name": l[0]["name"]})(
                                self.s.out(self.org, p["id"], "AT"))} for p in placements],
            "positions": [{"id": c["id"], "name": c["name"],
                           "item": (lambda f: f and self._fitment_view(f)["item"])(self.current_fitment(c["id"]))}
                          for c in sorted(own, key=lambda c: c["name"].lower())],
            "photos": self.photos_of(id),
            "tasks": self._task_views_on(id),
            "work_orders": self._work_orders_on(id),
            "measurements": self._points_on(id),
            # What kind of thing it is (its own class, else its part's) and its attributes;
            # the catalogue part (make and model) it is, and its maker in the register.
            **self._item_class_view(item),
            "part": (lambda pt: pt and {k: pt.get(k) for k in ("id", "part_number", "name", "manufacturer")})(
                self._item_part(id)),
            "manufacturer_entry": (lambda found: found[0] and {**self._maker_brief(found[0]), "via": found[1]})(
                self._made_by(item)),
            # The product it is: built from one (top_position_id: its tree), or of a product's part.
            "product": self._item_product(id),
            # What it's exposed to: its own conditions, then its position's or where it's placed.
            **self._conditions_view(item),
        }

    def location(self, id: str) -> dict:
        """A location: its path and the locations inside it; the positions there (set on
        them or inherited, here or in a location inside it), grouped by the system each
        belongs to (its top position), with what's fitted to each; the items placed there
        (not fitted: spares, ones away for repair); counts; and the location's own tasks
        and work orders (rounds and area inspections: the positions' are on them)."""
        loc = self._get(id, "Location")
        inside = self._location_ids_in(id)
        kids = sorted((c for c in self.s.inn(self.org, id, "PART_OF") if c["label"] == "Location"),
                      key=lambda c: c["name"].lower())
        under = {lid: c["id"] for c in kids for lid in self._location_ids_in(c["id"])}
        # The locations the built units kept here carry (a quadcopter's arms) are here too.
        for unit_at, carried in self._carried_into(inside):
            inside += carried
            if unit_at in under:
                under.update({lid: under[unit_at] for lid in carried})
        found = self._positions_at(inside)
        loose = self._loose_items(inside)
        open_wos = {p["id"]: sum(1 for w in self.s.inn(self.org, p["id"], "ON")
                                 if w["label"] == "WorkOrder" and w["status"] in OPEN_STATUSES)
                    if work_management_on(self) else 0 for p, _, _ in found}
        systems: dict[str, dict] = {}
        for position, at, source in found:
            top = self._system_of(position["id"])
            group = systems.setdefault(top["id"], {"system": {"id": top["id"], "name": top["name"], "kind": top["label"]},
                                                   "count": 0, "positions": []})
            group["count"] += 1
            group["positions"].append((position, at, source))
        listed = 0
        for group in systems.values():
            rows = []
            for position, at, source in group["positions"]:
                if listed >= _limits.MAX_LOCATION_POSITIONS:
                    break
                listed += 1
                fitted = self.current_fitment(position["id"])
                item = fitted and self.s.inn(self.org, fitted["id"], "IN")
                path = [a["name"] for a in self._position_path(position["id"])] + [position["name"]]
                rows.append({
                    "id": position["id"], "name": position["name"], "tag": position.get("tag", ""),
                    "position_class": position.get("position_class", ""), "path": " › ".join(path),
                    "location": {"id": at["id"], "name": at["name"]}, "direct": source["id"] == position["id"],
                    "inherited_from": None if source["id"] == position["id"] else
                    {"id": source["id"], "name": source["name"], "kind": source["label"]},
                    "item": self._item_brief(item[0] if item else None),
                    "open_work_orders": open_wos[position["id"]],
                })
            group["positions"] = sorted(rows, key=lambda r: r["path"].lower())
        count = lambda rows, lid: sum(1 for r in rows if under.get(r[1]["id"]) == lid)  # noqa: E731
        owner = self._location_realm(loc)
        owner_node = owner and self.s.node(self.org, owner[1])
        return {
            "id": id, "name": loc["name"], "description": loc.get("description", ""),
            "coordinates": loc.get("coordinates"), "retired": bool(loc.get("retired")),
            "path": self._location_path(id),
            # A product's design location (its physical layout), or one a built unit carries.
            "design_of": {"id": owner[1], "name": (owner_node or {}).get("name", "")}
            if owner and owner[0] == "design" else None,
            "carried_by": {"id": owner[1], "name": (owner_node or {}).get("name", ""),
                           "design_location_id": loc.get("design_location_id")}
            if owner and owner[0] == "unit" else None,
            # Its location class: the design location a built unit's copy came from.
            "location_class": self._location_class(loc) if owner and owner[0] == "unit" else None,
            # A design location across every built unit: the copies they carry.
            "carried_as": self.carried_as(id) if owner and owner[0] == "design" else None,
            "children": [{"id": c["id"], "name": c["name"], "positions": count(found, c["id"]),
                          "items": count(loose, c["id"])} for c in kids],
            "counts": {
                "positions_here": sum(1 for _, at, _ in found if at["id"] == id), "positions": len(found),
                "fitted_items": sum(1 for p, _, _ in found if self.current_fitment(p["id"])),
                "items_here": sum(1 for _, at, _ in loose if at["id"] == id), "items": len(loose),
                "open_work_orders": sum(open_wos.values()),
            },
            "systems": sorted((g for g in systems.values() if g["positions"]), key=lambda g: g["system"]["name"].lower()),
            "positions_truncated": listed < len(found),
            "items": sorted(({**self._item_brief(item), "since": placement["from"],
                              "location": {"id": at["id"], "name": at["name"]}} for item, at, placement in loose),
                            key=lambda i: i["name"].lower()),
            "photos": self.photos_of(id),
            # The location's own tasks (rounds, area inspections) and their work orders.
            "tasks": self._task_views_on(id),
            "work_orders": self._work_orders_on(id),
            # What it's exposed to: its own conditions and the locations' around it.
            **self._conditions_view(loc),
        }

    def _carried_into(self, location_ids) -> list[tuple[str, list[str]]]:
        """The locations built units carry, for the units whose top position is at any
        of these locations: (where the unit is, the ids of the locations it carries)."""
        wanted = set(location_ids)
        out = []
        for loc in self.s.nodes(self.org, "Location"):
            if loc.get("carried_by") and not loc.get("retired") and self._parent(loc["id"]) is None:
                unit_at = self.s.node(self.org, loc["carried_by"]) and self._located(loc["carried_by"])[0]
                if unit_at and unit_at["id"] in wanted:
                    out.append((unit_at["id"], self._location_ids_in(loc["id"])))
        return out

    def _loose_items(self, location_ids) -> list[tuple[dict, dict, dict]]:
        """Items placed at any of these locations and still there (not fitted since):
        (item, location, placement)."""
        out = []
        for lid in location_ids:
            loc = self.s.node(self.org, lid)
            for placement in self.s.inn(self.org, lid, "AT"):
                if placement["label"] != "Placement" or placement.get("to") is not None:
                    continue
                item = self.s.inn(self.org, placement["id"], "IN")
                now = item and self._placement_now(item[0]["id"])
                if now and now[0]["id"] == placement["id"]:
                    out.append((item[0], loc, placement))
        return out

    def _system_of(self, position_id: str) -> dict:
        """The top of a position's functional tree: the system it belongs to. An item
        position belongs to its item's position's system (the item, if it isn't fitted)."""
        memo = self._memo.setdefault("systems", {})
        chain, node, seen = [], self.s.node(self.org, position_id), set()
        top = node
        while node and node["id"] not in seen:
            if node["id"] in memo:
                top = memo[node["id"]]
                break
            seen.add(node["id"])
            chain.append(node["id"])
            top = node
            if node["label"] == "Item":
                fitment = self._current_fitment_of_item(node["id"])
                node = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
            else:
                node = self._parent(node["id"])
        for nid in chain:
            memo[nid] = top
        return top

    def location_tree(self, of=None) -> list[dict]:
        """Every location as a tree, with the positions there (set or inherited) and the
        items placed there (not fitted): here, and with the locations inside it (all_).
        The places you look after; of: a product's id (its design locations) or a built
        unit's top position (the locations it carries) instead."""
        realm = self._realm_of(of) if of not in (None, "") else None
        locs = [loc for loc in self.s.nodes(self.org, "Location")
                if not loc.get("retired") and self._location_realm(loc) == realm]
        children: dict[str | None, list] = {}
        for loc in locs:
            parent = self._parent(loc["id"])
            children.setdefault(parent["id"] if parent else None, []).append(loc)
        ids = [loc["id"] for loc in locs]
        positions: dict[str, int] = {}
        for _, at, _ in self._positions_at(ids):
            positions[at["id"]] = positions.get(at["id"], 0) + 1
        items: dict[str, int] = {}
        for _, at, _ in self._loose_items(ids):
            items[at["id"]] = items.get(at["id"], 0) + 1

        def build(loc):
            kids = [build(c) for c in sorted(children.get(loc["id"], []), key=lambda c: c["name"].lower())]
            here_p, here_i = positions.get(loc["id"], 0), items.get(loc["id"], 0)
            return {"id": loc["id"], "name": loc["name"], "positions": here_p, "items": here_i,
                    "all_positions": here_p + sum(k["all_positions"] for k in kids),
                    "all_items": here_i + sum(k["all_items"] for k in kids), "children": kids}

        return [build(loc) for loc in sorted(children.get(None, []), key=lambda c: c["name"].lower())]

    def places(self, horizon_days: int = 30) -> dict:
        """The Assets list (_places), read in bulk: a fixed number of store queries, and
        kept until the graph changes (read_cache.py; the day, the time zone and work
        management are in the key; automated readings are checked on each use)."""
        from backend.maintenance.read_cache import cached

        def compute() -> dict:
            with self._read_in_bulk():
                return self._places(horizon_days)

        key = ("places", self.org, horizon_days, self.today(), str(self.tz), work_management_on(self))
        return cached(self.s, key, compute, series=True)

    def _places(self, horizon_days: int = 30) -> dict:
        """The assets: each top-level location (a place with nothing above it: a house,
        a site, a plant), with what it holds anywhere inside it: locations, positions
        (set or inherited), items (fitted to those positions, or placed there), open
        work orders (in its area, as work_orders' location_id) and tasks due within the
        horizon (due, overdue, next_due). not_placed: the same for the positions with
        no location, set or inherited, and the work on them; position_ids lists them.
        not_placed.roots: the top position of each of their trees (a pumping station
        with no location set yet), by name, with the same counts for it and what's
        inside it: an asset too, so a list of assets can show and find it."""
        until = (date.fromisoformat(self.today()) + timedelta(days=horizon_days)).isoformat()

        def blank() -> dict:
            return {"positions": 0, "items": 0, "open_work_orders": 0, "due": 0, "overdue": 0, "next_due": None}

        # Each bucket's open work orders and due tasks, for its late counts (late_counts).
        work: dict[int, tuple[dict, list, list]] = {}

        def note(b: dict, wo: dict | None = None, task: dict | None = None) -> None:
            entry = work.setdefault(id(b), (b, [], []))
            if wo is not None:
                entry[1].append(wo)
            if task is not None:
                entry[2].append(task)

        # A product's design locations and the ones a built unit carries aren't assets.
        roots = sorted((loc for loc in self.s.nodes(self.org, "Location")
                        if self._parent(loc["id"]) is None and not loc.get("retired")
                        and not self._location_realm(loc)),
                       key=lambda loc: loc["name"].lower())
        out = {r["id"]: {"id": r["id"], "name": r["name"], "description": r.get("description", ""),
                         "locations": len(self._location_ids_in(r["id"])) - 1, **blank()} for r in roots}
        not_placed = {**blank(), "position_ids": []}
        # Products' designs and the items built from them are listed under Products and
        # Items, not as assets: their positions, and the work and tasks on them, are left out.
        products = self._product_position_ids()

        def bucket(loc: dict | None) -> dict:
            if not loc:
                return not_placed
            path = self._location_path(loc["id"])
            return out.get(path[0]["id"] if path else loc["id"], not_placed)

        loose: dict[str, dict] = {}  # the positions with no location
        fitted: set = set()
        for p in self.s.nodes(self.org, "Position"):
            if p.get("retired") or p["id"] in products:
                continue
            loc = self._located(p["id"])[0]
            b = bucket(loc)
            b["positions"] += 1
            if loc is None:
                not_placed["position_ids"].append(p["id"])
                loose[p["id"]] = p
            if self.current_fitment(p["id"]):
                b["items"] += 1
                fitted.add(p["id"])

        # The top of each tree of positions with no location: an asset with no location yet.
        roots = {pid: {"id": pid, "name": p["name"], "tag": p.get("tag", ""),
                       "description": p.get("description", ""), **blank()}
                 for pid, p in loose.items() if self._parent(pid) is None}
        top_of: dict[str, str | None] = {}

        def root_of(position_id: str | None) -> dict | None:
            """The root a position with no location is under (None: it has a location, or
            it's inside an item that isn't fitted anywhere)."""
            chain, node, found = [], position_id, None
            while node and node not in chain:
                if node in top_of:
                    found = top_of[node]
                    break
                chain.append(node)
                up = self._parent(node)
                if up is None:
                    found = node
                    break
                # Inside an item: where the item is fitted, if it is.
                node = self._work_position(up) if up["label"] == "Item" else up["id"]
            for c in chain:
                top_of[c] = found
            return roots.get(found) if found else None

        def buckets(subject: dict) -> list[dict]:
            """The asset a subject's work counts toward; with no location, the positions
            with none and (when it's under one) their root."""
            b = bucket(self._wo_area(subject))
            root = root_of(self._work_position(subject)) if b is not_placed else None
            return [b, root] if root else [b]

        for pid in loose:
            root = root_of(pid)
            if root:
                root["positions"] += 1
                root["items"] += pid in fitted
        for item in self.s.nodes(self.org, "Item"):
            placed = self._placement_now(item["id"])
            if placed:
                bucket(placed[1])["items"] += 1
        for w in self.s.nodes(self.org, "WorkOrder"):
            subject = w["status"] in OPEN_STATUSES and self.s.out(self.org, w["id"], "ON")
            if subject and subject[0]["id"] not in products:
                late = {"overdue": self._wo_overdue(w)}
                for b in buckets(subject[0]):
                    b["open_work_orders"] += 1
                    note(b, wo=late)
        for task in self.s.nodes(self.org, "Task"):
            subject = not task.get("retired") and _subject(self.s, self.org, task)
            if not subject or subject.get("retired") or subject["id"] in products:
                continue
            view = self._task_view(task)
            if view["next_due"] and view["next_due"] <= until:
                for b in buckets(subject):
                    b["due"] += 1
                    b["overdue"] += 1 if view["overdue"] else 0
                    b["next_due"] = min(filter(None, (b["next_due"], view["next_due"])))
                    note(b, task=view)
        # late: the same count of late work as Home and Orders (late_counts); overdue, kept
        # for older readers, counts every overdue task, with a work order open or not.
        for b in [*out.values(), not_placed, *roots.values()]:
            _, wos, tasks = work.get(id(b), (b, [], []))
            b["late"] = self.late_counts(wos, tasks)
        not_placed["roots"] = sorted(roots.values(), key=lambda r: (r["name"].lower(), r["id"]))
        return {"places": list(out.values()), "not_placed": not_placed, "horizon_days": horizon_days}

    def position_classes(self) -> list[dict]:
        """Each class of position ('Centrifugal pump'), with how many positions and
        how much life data it pools."""
        classes: dict[str, dict] = {}
        designs = self._design_classes()
        for p in self.s.nodes(self.org, "Position"):
            # A design's own positions are classes, not members: positions built from them are.
            name = "" if p["id"] in designs else self._class_key(p)
            if not name or p.get("retired"):
                continue
            if name not in classes:
                classes[name] = self._class_entry(name)
            entry = classes[name]
            entry["positions"] += 1
            for f in self._fitments_at(p["id"]):
                entry["fitments"] += 1
                entry["failures"] += f.get("end_reason") == "failure"
        return sorted(classes.values(), key=lambda c: c["position_class"].lower())
