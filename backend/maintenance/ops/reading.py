"""Maintenance: reading the tree and what is on it."""

from __future__ import annotations

from collections import Counter

from backend.maintenance import close_preset, plan_dates
from backend.maintenance.core.dates_costs import warranty_view
from backend.maintenance.core.errors import Invalid, NotFound, work_management_on
from backend.maintenance.core.helpers import _PRODUCT_MARKS, _add_status, _blank_status, _product_marks, _walk_down
from backend.maintenance.core.measurements import _is_calendar, _manual_readings, _on_event_only
from backend.maintenance.core.terms import DONE_STATUSES, OPEN_REPORT_STATUSES, OPEN_STATUSES
from backend.maintenance.projectors.tasks import _first_due, _rule_due
from backend.maintenance.who_did import note_lines


class ReadingOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: reading the tree and what is on it."""

    # ---- reading -------------------------------------------------------------------

    def _item_brief(self, item: dict | None) -> dict | None:
        if not item:
            return None
        return {k: item.get(k) for k in ("id", "name", "serial", "part_number", "manufacturer", "model")}

    def _fitment_view(self, f: dict) -> dict:
        item = self.s.inn(self.org, f["id"], "IN")
        position = self.s.out(self.org, f["id"], "AT")
        fm = f.get("failure_mode_id") and self.s.node(self.org, f["failure_mode_id"])
        return {
            "id": f["id"], "from": f["from"], "to": f.get("to"), "end_reason": f.get("end_reason"),
            "from_precision": f.get("from_precision") or "exact",
            "to_precision": (f.get("to_precision") or "exact") if f.get("to") else None,
            "failure_mode": fm and {"id": fm["id"], "text": fm["text"]},
            "item": self._item_brief(item[0] if item else None),
            "position": position and {"id": position[0]["id"], "name": position[0]["name"]},
        }

    def _tree_read(self, within: str | None = None, shape_only: bool = False) -> dict:
        """The whole register read in bulk for the asset trees: a fixed number of
        store reads (nodes by label, edges by type), whatever its size, plus one
        per task by use and one per condition point with alarm limits.

        ``within`` (one asset: a position or a place): the read cut down to it, as
        _tree_within gives it, with what's on each thing (the per-task and per-point
        work) worked out only for that asset's own positions, the items fitted there,
        its places and the spares at them, so a small asset costs little in a big
        register. ``shape_only``: the tree's shape alone (each row's id, name, tag,
        position_class, parent_id, carried_by, item, location_id and location; no
        status), for reads that only need what's where (positions_inside, subtree_ids).

        positions: {id: row} for every live position. A row's parent is the
        position it sits in. A position carried by an item (an engine's turbo)
        sits in the position its item is fitted to, with carried_by naming the
        item; with the item fitted nowhere, its parent is None. status is what's
        on the position and on the item fitted there now: overdue tasks, open
        work orders, condition points past an alarm limit, and the next due date.
        location: where it is (set on it, or inherited, then inherited is True).
        Also: the locations, the items placed at one now (spares), the items
        neither fitted nor placed (unhomed), and the status of what's on each
        location and on each item that isn't fitted."""
        s, org, today = self.s, self.org, self.today()
        every = {p["id"]: p for p in s.nodes(org, "Position")}
        live = {pid: p for pid, p in every.items() if not p.get("retired")}
        items = {i["id"]: i for i in s.nodes(org, "Item") if not i.get("retired")}
        locations = {loc["id"]: loc for loc in s.nodes(org, "Location") if not loc.get("retired")}
        fitments = {f["id"]: f for f in s.nodes(org, "Fitment") if not f.get("voided")}
        placements = {p["id"]: p for p in s.nodes(org, "Placement")}
        part_of: dict[str, str] = {}
        for src, dst in s.pairs(org, "PART_OF"):
            part_of.setdefault(src, dst)
        located_at: dict[str, str] = {}
        for src, dst in s.pairs(org, "LOCATED_AT"):
            located_at.setdefault(src, dst)
        at = dict(s.pairs(org, "AT"))  # fitment -> position, placement -> location
        holder = {dst: src for src, dst in s.pairs(org, "IN")}  # fitment or placement -> its item
        on: dict[str, str] = {}
        for src, dst in s.pairs(org, "ON"):
            on.setdefault(src, dst)

        # What's fitted where now, and where each item that isn't fitted is placed.
        fitted_item: dict[str, str] = {}  # position -> item
        fitted_at: dict[str, str] = {}  # item -> position
        last_out: dict[str, str] = {}  # item -> the day it last came out of a position
        fit_from: dict[str, str] = {}  # position -> the day what's fitted there now went in
        fit_days: dict[str, set] = {}  # position -> every day something was fitted there
        for fid, f in fitments.items():
            item_id, pos_id = holder.get(fid), at.get(fid)
            if not item_id or not pos_id:
                continue
            if f.get("from"):
                fit_days.setdefault(pos_id, set()).add(str(f["from"])[:10])
            if f.get("to") is None:
                fitted_item[pos_id], fitted_at[item_id] = item_id, pos_id
                fit_from[pos_id] = str(f.get("from") or "")[:10]
            elif f["to"] > last_out.get(item_id, ""):
                last_out[item_id] = f["to"]
        open_placement: dict[str, dict] = {}
        for pid, pl in placements.items():
            item_id = holder.get(pid)
            if item_id and pl.get("to") is None:
                here = open_placement.get(item_id)
                if here is None or pl["from"] > here["from"]:
                    open_placement[item_id] = pl
        placed_at: dict[str, str] = {}  # item -> location (as _placement_now)
        for item_id, pl in open_placement.items():
            if item_id in fitted_at or (item_id in last_out and pl["from"] < last_out[item_id]):
                continue
            if at.get(pl["id"]) in locations:
                placed_at[item_id] = at[pl["id"]]

        # Where each position sits in the tree.
        parent: dict[str, str | None] = {}
        carried: dict[str, str] = {}
        for pid in live:
            up = part_of.get(pid)
            if up in items:
                carried[pid] = up
                up = fitted_at.get(up)
            parent[pid] = up if up in live else None

        # Where each position is: as _located (set on it, else up the tree, through a
        # fitted item to its position, or an unfitted item's placement).
        located: dict[str, tuple[str | None, str | None]] = {}

        def locate(pid: str) -> tuple[str | None, str | None]:
            chain, node, found, seen = [], pid, (None, None), set()
            while node and node not in seen:
                if node in located:
                    found = located[node]
                    break
                seen.add(node)
                if node in every:
                    chain.append(node)
                    if located_at.get(node) in locations:
                        found = (located_at[node], node)
                        break
                    node = part_of.get(node)
                elif node in items:
                    if node in fitted_at:
                        node = fitted_at[node]
                        continue
                    if node in placed_at:
                        found = (placed_at[node], node)
                    break
                else:
                    break
            for c in chain:
                located[c] = found
            return found

        # The shape: what's where, before anything on it is worked out.
        shape = {}
        for pid, p in live.items():
            loc_id, source = locate(pid)
            up = carried.get(pid)
            shape[pid] = {
                "id": pid, "name": p["name"], "tag": p.get("tag", ""),
                "position_class": p.get("position_class", ""), "parent_id": parent[pid],
                **({"never_fails": True} if p.get("never_fails") else {}),
                "carried_by": {"id": up, "name": items[up].get("name", "")} if up else None,
                "item": self._item_brief(items.get(fitted_item.get(pid, ""))),
                "location_id": located_at.get(pid) if located_at.get(pid) in locations else None,
                "location": {"id": loc_id, "name": locations[loc_id]["name"], "inherited": source != pid}
                if loc_id else None,
            }
        location_rows = [{"id": lid, "name": loc["name"],
                          "parent_id": part_of.get(lid) if part_of.get(lid) in locations else None,
                          # A product's design location, or one a built unit carries (a tree's own).
                          "design_of": loc.get("design_of"), "carried_by": loc.get("carried_by")}
                         for lid, loc in locations.items()]
        if shape_only:
            return {
                "positions": shape, "locations": location_rows,
                "spares": [{"id": iid, "name": items[iid].get("name", ""), "serial": items[iid].get("serial", ""),
                            "location_id": lid} for iid, lid in placed_at.items()],
                "unhomed": [{"id": iid, "name": i.get("name", ""), "serial": i.get("serial", "")}
                            for iid, i in items.items() if iid not in fitted_at and iid not in placed_at],
            }

        # One asset: what's on each thing is needed only for the things it shows (its
        # positions, the items fitted there, its places and the spares at them).
        keep: set[str] | None = None
        wanted: set[str] | None = None
        if within is not None:
            keep = self.positions_inside(within, {"positions": shape, "locations": location_rows})
            places = self._tree_places(within, location_rows)
            wanted = keep | places | {fitted_item[pid] for pid in keep if pid in fitted_item} \
                | {iid for iid, lid in placed_at.items() if lid in places}

        # What's on each thing (a position, an item, a location): overdue tasks and
        # the next due date, open work orders, points past an alarm limit.
        status: dict[str, dict] = {}
        tasks: dict[str, int] = {}

        def on_node(node_id: str) -> dict:
            return status.setdefault(node_id, _blank_status())

        def out_of_service(node_id) -> bool:
            """Whether a position or item, or one it's inside, is out of service today (from
            the nodes read in bulk above)."""
            seen: set = set()
            while node_id and node_id not in seen:
                seen.add(node_id)
                node = every.get(node_id) or items.get(node_id)
                if node is None:
                    return False
                entry = node.get("out_of_service")
                if entry and entry["from"] <= today and not (entry.get("until") and today >= entry["until"]):
                    return True
                node_id = part_of.get(node_id)
            return False

        designs = self._design_ids()
        work_orders = s.nodes(org, "WorkOrder")
        # Work orders off: those left open from before are hidden (no open work on the tree).
        open_wos = {w["id"]: w for w in work_orders if w["status"] in OPEN_STATUSES} if work_management_on(self) else {}
        raised_for: dict[str, list] = {}  # task -> its open work orders
        for src, dst in s.pairs(org, "FOR"):
            if src in open_wos:
                raised_for.setdefault(dst, []).append(open_wos[src])
        def may_restart(t: dict) -> bool:
            """Whether a fitting can move this task's schedule (restart.py's ``restarted``, from the
            bulk read): an item fitted above it since it was made (restart), or its last done a
            fitting at its own position (keep counts from its last real doing)."""
            if t.get("restart") or t.get("visit_changes") or t.get("counts_from") == "plan":
                return True  # restarted by a job or by hand (restart_links.py), a visit skipped or put off
                # (visit_moves.py), or on the plan's dates (plan_dates.py)
            subject = on.get(t["id"])
            done = t.get("last_done")
            if done and ((t.get("done_before_fit") or {}).get("fit_on") == done or done in fit_days.get(subject, ())):
                return True
            node, seen = part_of.get(subject), set()
            while node and node not in seen:
                seen.add(node)
                if fit_from.get(node) and fit_from[node] >= (t.get("start") or ""):
                    return True
                node = part_of.get(node)
            return False

        for t in s.nodes(org, "Task"):
            subject = on.get(t["id"])
            if t.get("retired") or not subject or (wanted is not None and subject not in wanted):
                continue
            tasks[subject] = tasks.get(subject, 0) + 1
            packaged = self._package_index().get(t["id"])
            open_wo = self._open_wo_for(raised_for.get(t["id"], ()))
            if out_of_service(subject) or subject in designs:
                # Not due while what it's on is out of service, nor on a product's design
                # (its programme: the items built from it carry the copies that fall due).
                due, overdue = None, False
            elif open_wo and open_wo.get("due"):
                # Owed on an open work order: due, and overdue, when the work order is.
                due, overdue = open_wo["due"], self._wo_overdue(open_wo)
            elif packaged and (packaged["active"] or packaged["held"]):
                # Due on its work package's visits, overdue once the visit is late.
                by_package = self._package_due(t, packaged)
                due, overdue = by_package["next_due"], by_package["overdue"]
            else:
                due = self._tree_task_due(t, "Item" if subject in items else "", may_restart)
                overdue = bool(due) and due < today
                if not due and not _on_event_only(t):
                    # Can't be put on a date yet: by use with no counter (or no readings) to count from.
                    on_node(subject)["unscheduled"] += 1
            if packaged and not (out_of_service(subject) or subject in designs):
                due, overdue, _ = self._with_left_off(t, packaged, due, overdue)
            if due:
                st = on_node(subject)
                st["next_due"] = min(st["next_due"] or due, due)
                # Work management off: a plan has no to-do, so nothing on the tree is overdue.
                st["overdue"] += overdue and work_management_on(self)
        for w in open_wos.values():
            if on.get(w["id"]) and (wanted is None or on[w["id"]] in wanted):
                on_node(on[w["id"]])["open_work"] += 1
        for r in s.nodes(org, "FailureReport"):
            if r["status"] in OPEN_REPORT_STATUSES and r.get("position_id") in live \
                    and (wanted is None or r["position_id"] in wanted):
                on_node(r["position_id"])["open_reports"] += 1
        for mp in s.nodes(org, "MeasurementPoint"):
            above, below = mp.get("alarm_above"), mp.get("alarm_below")
            if not on.get(mp["id"]) or (above is None and below is None) \
                    or (wanted is not None and on[mp["id"]] not in wanted):
                continue
            value = self._latest_value(mp)
            if value is not None and ((above is not None and value >= above) or (below is not None and value <= below)):
                on_node(on[mp["id"]])["alarms"] += 1

        rows = {}
        for pid, p in live.items():
            row = shape[pid]
            if keep is not None and pid not in keep:
                rows[pid] = row  # another asset's: its shape only, for _tree_within's way up
                continue
            item = row["item"]
            own = status.get(pid) or _blank_status()
            rows[pid] = {
                **{k: row[k] for k in ("id", "name", "tag", "position_class", "parent_id")},
                "class_key": self._class_key(p),
                **{k: row[k] for k in ("carried_by", "item", "location_id", "location")},
                **({"never_fails": True} if row.get("never_fails") else {}),
                # On it and on the item fitted there now (whose tasks show on its page).
                "status": _add_status(_blank_status(), own, status.get(item["id"]) if item else None),
                # The position's own, as the tree always gave them.
                "tasks": tasks.get(pid, 0), "own_next_due": own["next_due"], "own_open": own["open_work"],
                # The fitted item's own (its tasks, work orders and points), for its row by item.
                "item_status": status.get(item["id"]) if item else None,
                **_product_marks(p, part_of.get(pid) is None, every),
            }
        read = {
            "positions": rows,
            "locations": [{**{k: loc[k] for k in ("id", "name", "parent_id")}, "status": status.get(loc["id"]),
                           "design_of": loc["design_of"], "carried_by": loc["carried_by"]} for loc in location_rows],
            "spares": [{"id": iid, "name": items[iid].get("name", ""), "serial": items[iid].get("serial", ""),
                        "location_id": lid, "status": status.get(iid)} for iid, lid in placed_at.items()],
            "unhomed": [{"id": iid, "name": i.get("name", ""), "serial": i.get("serial", ""), "status": status.get(iid)}
                        for iid, i in items.items() if iid not in fitted_at and iid not in placed_at],
        }
        return read if within is None else self._tree_within(read, within)

    @staticmethod
    def _tree_places(within: str, locations: list[dict]) -> set[str]:
        """The places one asset shows (_tree_within's): for a place, it and the places
        inside it; for a position, its tree's own (a product's layout, or the ones a
        built item carries)."""
        if any(loc["id"] == within for loc in locations):
            kids: dict[str | None, list[str]] = {}
            for loc in locations:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            return _walk_down(within, kids)
        return {loc["id"] for loc in locations if within in (loc.get("design_of"), loc.get("carried_by"))}

    def positions_inside(self, root_id: str, read: dict | None = None) -> set[str]:
        """One asset's positions, as the Explorer opened on it shows them (its ?root=):
        for a position, it and every position the tree nests inside it (one an item
        carries sits in the position that item is fitted to); for a place (a location),
        every position there or at a place inside it, set or inherited. From the tree
        read itself, so "inside" means the same here as in the tree pane."""
        node = self.s.node(self.org, root_id)
        if node is None or node.get("retired") or node["label"] not in ("Position", "Location"):
            raise NotFound(root_id)
        read = read or self._tree_read(shape_only=True)
        rows = read["positions"]
        if node["label"] == "Location":
            kids: dict[str | None, list[str]] = {}
            for loc in read["locations"]:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            places = _walk_down(root_id, kids)
            return {pid for pid, r in rows.items() if r["location"] and r["location"]["id"] in places}
        kids = {}
        for pid, r in rows.items():
            kids.setdefault(r["parent_id"], []).append(pid)
        return _walk_down(root_id, kids)

    def subtree_ids(self, node_id: str, within: str | None = None, to: str = "see") -> set[str]:
        """The Explorer's roll-up: a tree node and everything the tree shows below it, at any
        depth, as ids. For a position, it and every position nested inside it (one an item
        carries included); for a place (a location), it, the places inside it and every position
        there, set or inherited. ``within``: the asset opened (?root=): the node must be inside
        it, and nothing outside it is given, so another asset's positions never show. One tree
        read (its shape only), for any tab that rolls a node's records up (the Maintenance tab's
        tasks first)."""
        return self._subtree(node_id, within, to)[0]

    def _subtree(self, node_id: str, within: str | None = None, to: str = "see") -> tuple[set[str], dict]:
        """subtree_ids, and the tree's shape it was worked out from (_tree_read(shape_only=True)),
        so a caller that needs what's fitted where (rollup) doesn't read the register again."""
        node = self.s.node(self.org, str(node_id or ""))
        if node is None or node.get("retired") or node["label"] not in ("Position", "Location"):
            raise NotFound(node_id)
        read = self._tree_read(shape_only=True)
        ids = set(self.positions_inside(node["id"], read))
        if node["label"] == "Location":
            ids.update(self._location_ids_in(node["id"]))
        ids.add(node["id"])
        if within not in (None, ""):
            asset = self.s.node(self.org, str(within))
            if asset is None or asset.get("retired") or asset["label"] not in ("Position", "Location"):
                raise NotFound(within)
            allowed = set(self.positions_inside(asset["id"], read)) | {asset["id"]}
            if asset["label"] == "Location":
                allowed.update(self._location_ids_in(asset["id"]))
            # A place picked while one asset is open: only that asset's positions there. A position
            # outside it is refused, unless the tree shows it as a row above the asset's own (a place
            # opened by Positions shows the positions its positions sit in): then what's inside the
            # asset below it.
            if node["label"] == "Position" and node["id"] not in allowed and not ids & allowed:
                raise Invalid(f"{node.get('name') or node_id} isn't inside the asset opened. "
                              f"Open the Explorer on the whole register to {to} it.")
            ids &= allowed
        return ids, read

    def forecast_within(self, position_id: str, root: str | None) -> set[str] | None:
        """The one isolation check for a position's forecast with an asset opened (?root=): the
        ids it may count, as the Explorer shows that asset (positions nested through a fitted
        item's position, a place's positions set or inherited, and the rows above a place's own
        with only what's inside it below them). None with no asset opened (everything below
        the position counts). A position outside the asset is refused, saying what to do."""
        if root in (None, ""):
            return None
        return self.subtree_ids(position_id, within=root, to="forecast")

    def _tree_task_due(self, task: dict, subject_label: str, may_restart=None) -> str | None:
        """A task's next due date, as _task_view gives it, without its store reads
        for a plain calendar limit."""
        if _on_event_only(task):
            return None
        # Restart or keep on a replacement (restart.py), as _task_view's due counts it: the tree's
        # overdue counts and next due agree with the task's own Next due. `may_restart` (from the tree's
        # bulk read) says which tasks a fitting can move, so the others cost no store reads.
        if may_restart is None or may_restart(task):
            task = self.restarted(task)
        limits = [(task["interval"], task["unit"])]
        if task.get("also_interval") and task.get("also_unit"):
            limits.append((task["also_interval"], task["also_unit"]))
        dues = []
        for k, (interval, unit) in enumerate(limits):
            if k == 0 and task.get("rule") and _is_calendar(unit):
                due = _rule_due(task, self)
            elif k == 0 and _is_calendar(unit) and (task.get("season") or task.get("excluding")) \
                    and not (subject_label == "Item" and task.get("while_stored") == "pause"):
                due = self.seasonal_due(task, interval, unit)
            elif _is_calendar(unit) and not (subject_label == "Item" and task.get("while_stored") == "pause"):
                due = _first_due(task) or plan_dates.interval_due(task, interval, unit)
            else:
                due = self._due_by(task, interval, unit)["next_due"]
            if due:
                dues.append((due, unit))
        return self.tree_due(task, dues)

    def _latest_value(self, mp: dict) -> float | None:
        """A measurement point's latest reading (None: no readings yet)."""
        if mp.get("source") == "automated":
            latest = self.s.series.latest(self.org, mp["id"])
            return latest and self._fed_life(mp, latest)
        readings = _manual_readings(self.s, self.org, mp["id"])
        return readings[-1]["value"] if readings else None

    def _tree_within(self, read: dict, within: str) -> dict:
        """The tree read cut down to one asset (tree_rows' ``within``)."""
        keep = self.positions_inside(within, read)
        node = self.s.node(self.org, within)
        every = read["positions"]
        rows = {}
        for pid, r in every.items():
            if pid not in keep:
                continue
            # Its parent in another asset: a top of this one. A place's (below) says
            # which (via), so the Positions arrangement can show it under its parents.
            if r["parent_id"] is None or r["parent_id"] in keep:
                rows[pid] = r
            else:
                rows[pid] = {**r, "parent_id": None}
                if node["label"] == "Location":
                    rows[pid]["via"] = r["parent_id"]
        ancestors = []
        if node["label"] == "Location":
            # A place lists the positions there, but its positions tree usually starts
            # above it (House > Climate control, at no place, over the air conditioner in
            # a bedroom). Without those parents the tree would read flat, as if its
            # hierarchy had gone. So the way up from each top here is sent too, names
            # only: the positions on the path to one inside, never their other branches.
            # The way up stops at a position at another asset's place (a farm's pump over
            # a gauge set at the house): only parents at no place, or at a place this one
            # is inside (a site over the address), are this asset's to show.
            parent_place = {loc["id"]: loc["parent_id"] for loc in read["locations"]}
            above, at = set(), parent_place.get(within)
            while at and at not in above:
                above.add(at)
                at = parent_place.get(at)

            def ours(r: dict) -> bool:
                return not r["location"] or r["location"]["id"] in above

            seen: set[str] = set()
            for r in rows.values():
                up = r.get("via")
                while up and up not in keep and up not in seen and up in every and ours(every[up]):
                    seen.add(up)
                    a = every[up]
                    ancestors.append({"id": up, "name": a["name"], "parent_id": a["parent_id"]})
                    up = a["parent_id"]
            # Each link points only at a row that's sent: a cut way up ends in a top.
            sent = keep | seen
            ancestors = sorted(({**a, "parent_id": a["parent_id"] if a["parent_id"] in sent else None} for a in ancestors),
                               key=lambda a: a["name"].lower())
            rows = {pid: r if "via" not in r or r["via"] in seen else {k: v for k, v in r.items() if k != "via"}
                    for pid, r in rows.items()}
        if node["label"] == "Location":
            kids: dict[str | None, list[str]] = {}
            for loc in read["locations"]:
                kids.setdefault(loc["parent_id"], []).append(loc["id"])
            places = _walk_down(within, kids)
            locations = [{**loc, "parent_id": None} if loc["id"] == within else loc
                         for loc in read["locations"] if loc["id"] in places]
        else:
            locations = [loc for loc in read["locations"] if within in (loc.get("design_of"), loc.get("carried_by"))]
            places = {loc["id"] for loc in locations}
        return {**read, "positions": rows, "locations": locations, "ancestors": ancestors,
                "spares": [x for x in read["spares"] if x["location_id"] in places], "unhomed": []}

    @staticmethod
    def _tree_rollup(rows: dict) -> tuple[dict, dict]:
        """Children by parent id, sorted by name (None: the tops, leaving out the
        positions carried by an item fitted nowhere), and for every row what's
        inside it, everything below counted: positions, empty slots (a class and
        nothing fitted), overdue, open work, alarms and the next due date."""
        kids: dict[str | None, list] = {}
        for r in rows.values():
            kids.setdefault(r["parent_id"], []).append(r["id"])
        for ids in kids.values():
            ids.sort(key=lambda i: rows[i]["name"].lower())
        inside: dict[str, dict] = {}
        order, stack = [], [r for r in kids.get(None, [])]
        while stack:  # depth first, then back up: no recursion limit on deep trees
            node = stack.pop()
            order.append(node)
            stack.extend(kids.get(node, []))
        for node in reversed(order):
            acc = {"positions": 0, "empty": 0, **_blank_status()}
            for c in kids.get(node, []):
                row, below = rows[c], inside[c]
                acc["positions"] += 1 + below["positions"]
                acc["empty"] += below["empty"] + (1 if row["position_class"] and not row["item"] else 0)
                _add_status(acc, row["status"], below)
            inside[node] = acc
        kids[None] = [r for r in kids.get(None, []) if not rows[r]["carried_by"]]
        return kids, inside

    def tree(self) -> list[dict]:
        """The positions as a tree, tops first, siblings by name. Each node: what's
        fitted, its task count, next due date and open work orders (its own), and:
        fitted; status (on it and on the item fitted there: overdue, open_work,
        alarms, next_due); inside (the same for everything below it, with positions
        and empty slots); location (where it is; inherited when set above it); and
        carried_by, for a position an item carries (it sits in the position its item
        is fitted to; with the item fitted nowhere it isn't in the tree)."""
        rows = self._tree_read()["positions"]
        kids, inside = self._tree_rollup(rows)

        out, stack = [], []
        # Built without recursion too: a node's children are filled after it.
        for top in kids[None]:
            out.append(None)
            stack.append((top, out, len(out) - 1))
        while stack:
            pid, into, at_ = stack.pop()
            r = rows[pid]
            node = {
                "id": pid, "name": r["name"], "tag": r["tag"], "position_class": r["position_class"],
                **self._design_class_marks(r),
                "item": r["item"], "tasks": r["tasks"], "next_due": r["own_next_due"],
                "open_work_orders": r["own_open"],
                "fitted": r["item"] is not None, "status": r["status"], "inside": inside[pid],
                "location": r["location"], "carried_by": r["carried_by"],
                "children": [None] * len(kids.get(pid, [])),
                **{k: r[k] for k in _PRODUCT_MARKS if r.get(k)},
            }
            into[at_] = node
            stack.extend((c, node["children"], i) for i, c in enumerate(kids.get(pid, [])))
        return out

    def _design_class_marks(self, r: dict) -> dict:
        """A tree row's design class, when it has one: class_key (pass it to the class
        reads) and class_label (product › … › position, to show in place of the
        free-text position_class). Left out otherwise: the free text is the class."""
        key = r.get("class_key") or ""
        if not key.startswith("design:"):
            return {}
        return {"class_key": key, "class_label": self._class_label(key)}

    def tree_rows(self, within: str | None = None) -> dict:
        """The asset trees for the app's tree pane, flat: every live position once
        (id, name, parent_id, and when set: tag, position_class, item (with the
        item's own status, when it has any), item_class_id (the fitted item's
        item class: its own, else its part's), location_id (set on it), location
        (where it is), carried_by, status, inside, context: it has an operating
        context), with the
        locations, the items placed at one now (spares) and the items neither fitted
        nor placed (unhomed). Empty fields are left out: a big register stays small.

        With ``within`` (one asset: a position, or a place): that asset alone, as
        positions_inside reads it, so nothing of another asset is sent (an asset is
        self-contained). A position whose parent is outside it is a top here, and the
        rollups count only what's inside the asset. A place keeps itself, the places
        inside it and the spares there; a position keeps its tree's own locations (a
        product's layout, or the ones a built item carries). No unhomed items: they
        are in no asset.

        A place also sends ``ancestors`` ({id, name, parent_id}): the positions above its
        tops, on the way up to them only and at no place of another asset, so its
        Positions arrangement keeps its shape (House > Climate control > the bedroom's air
        conditioner); a top under one says which (``via``). They are context, not part of
        the asset: not in ``positions``, nor in any count."""
        # One asset: only its own part of the register is worked out (_tree_read's within).
        read = self._tree_read(within)
        rows = read["positions"]
        _, inside = self._tree_rollup(rows)
        # A position with no function isn't analysed (_analysed), so an asset with none skips
        # reading the whole RCM spine.
        has_functions = {src for src, _ in self.s.pairs(self.org, "PERFORMS")}
        rcm = self._rcm_index() if within is None or has_functions & rows.keys() else None
        context = {p["id"] for p in self.s.nodes(self.org, "Position") if p.get("operating_context")}
        from backend.maintenance import class_fleet

        item_classes = class_fleet.item_class_ids(self)  # item -> its effective item class

        def lean(d: dict | None) -> dict | None:
            return {k: v for k, v in d.items() if v} or None if d else None

        sets = self._redundancy_marks()
        part_of = dict(self.s.pairs(self.org, "OF_PART"))  # item -> its catalogue part (a look-alike sign)
        if within is not None:  # a set's count is of its members inside this asset
            counts = Counter(mark["id"] for pid, mark in sets.items() if pid in rows)
            sets = {pid: {**mark, "n": counts[mark["id"]]} for pid, mark in sets.items() if pid in rows}
        positions = []
        for pid, r in rows.items():
            row = {"id": pid, "name": r["name"], "parent_id": r["parent_id"]}
            if pid in sets:  # in a redundancy set: the tree's badge
                row["redundancy"] = sets[pid]
            for key in ("tag", "position_class", "location_id", "location", "carried_by", "never_fails"):
                if r.get(key):
                    row[key] = r[key]
            row.update(self._design_class_marks(r))
            if r.get("via"):  # its parent, outside this place (one of `ancestors`)
                row["via"] = r["via"]
            if r["item"]:
                row["item"] = {k: r["item"][k] for k in ("id", "name", "serial") if r["item"].get(k)}
                if part_of.get(r["item"]["id"]):
                    row["item"]["part_id"] = part_of[r["item"]["id"]]
                item_status = lean(r["item_status"])
                if item_status:
                    row["item"]["status"] = item_status
                if r["item"]["id"] in item_classes:  # the Classes arrangement groups by it
                    row["item_class_id"] = item_classes[r["item"]["id"]]
            for key, value in (("status", lean(r["status"])), ("inside", lean(inside.get(pid)))):
                if value:
                    row[key] = value
            # RCM not done here yet (see _analysed).
            if rcm is None or not self._analysed(rcm, pid):
                row["not_analysed"] = True
            if pid in context:  # it has an operating context (a working can point at it)
                row["context"] = True
            row.update({k: r[k] for k in _PRODUCT_MARKS if r.get(k)})
            positions.append(row)

        def thing(d: dict) -> dict:
            return {k: v for k, v in {**d, "status": lean(d["status"])}.items() if v or k == "parent_id"}

        out = {"today": self.today(), "positions": positions, "locations": [thing(x) for x in read["locations"]],
               "spares": [thing(x) for x in read["spares"]], "unhomed": [thing(x) for x in read["unhomed"]]}
        if read.get("ancestors"):
            out["ancestors"] = read["ancestors"]
        return out

    def _redundancy_marks(self) -> dict:
        """{position id: {id, name, k, n, mode, standby}} for every member of a live redundancy group."""
        out = {}
        for g in self.s.nodes(self.org, "RedundancyGroup"):
            if g.get("retired"):
                continue
            members = [m for m in self.s.inn(self.org, g["id"], "IN_GROUP") if m["label"] == "Position"]
            mark = {"id": g["id"], "name": g.get("name") or "", "k": g.get("k") or 1, "n": len(members),
                    "mode": g.get("mode") or "active", "standby": g.get("standby") or "cold"}
            for m in members:
                out.setdefault(m["id"], mark)
        return out

    def position(self, id: str) -> dict:
        p = self._get(id, "Position")
        path = self._position_path(id)
        fitments = self._fitments_at(id)
        fitments.sort(key=lambda f: (f["from"], f.get("to") or "9999"), reverse=True)
        current = next((f for f in fitments if f.get("to") is None), None)
        fitted = current and self._fitment_view(current)
        modes = self._modes_on(id)
        tasks = [self._task_view(t) for t in self._tasks_on(id)]
        wos = [w for w in self.s.inn(self.org, id, "ON") if w["label"] == "WorkOrder"
               and (work_management_on(self) or w["status"] == "closed")]  # off: the record of work done only
        wos.sort(key=lambda w: w["number"], reverse=True)
        kids = sorted(self.s.inn(self.org, id, "PART_OF"), key=lambda c: c["name"].lower())
        return {
            "id": p["id"], "name": p["name"], "tag": p.get("tag", ""), "external_id": p.get("external_id", ""),
            "position_class": p.get("position_class", ""), "description": p.get("description", ""),
            # The class it groups under (position_class above is the free text as written):
            # the design position it implements when built from a product, else that text.
            "class": self._class_view(self._class_key(p)) if self._class_key(p) else None,
            "operating_context": p.get("operating_context", ""),
            # Marked as never failing (always works): no life model is wanted, and its RBD block is Working.
            "never_fails": bool(p.get("never_fails")),
            "path": path, "retired": bool(p.get("retired")),
            # The asset it's in (the Explorer's ?root=), so a link to the Explorer opens that asset
            # alone at once instead of reading the whole register to find it.
            "asset": self._asset_of_position(id, path),
            # Out of service until a date, if marked (its tasks aren't due meanwhile).
            "out_of_service": self._service_view(id),
            # Where it is: set on it, or inherited (inherited_from says from what); None if unset.
            "location": self._location_view(id),
            "children": [{"id": c["id"], "name": c["name"]} for c in kids if not c.get("retired")],
            "fitted": fitted,
            "fitments": [self._fitment_view(f) for f in fitments],
            "failure_modes": [self._mode_view(m) for m in sorted(modes, key=lambda m: m["text"].lower())],
            "class_failure_modes": self.class_failure_modes(id),
            # The modes analysed above it (a failure report here can name them).
            "failure_modes_above": self.failure_modes_above(id),
            "tasks": sorted(tasks, key=lambda t: t["next_due"] or "9999"),
            # The fitted item's own tasks: they fall due on their own (and leave with it).
            "item_tasks": self._task_views_on(fitted["item"]["id"]) if fitted and fitted["item"] else [],
            "work_orders": [self._wo_brief(w) for w in wos],
            # The failure reports raised here (not inside): open, total, latest_on.
            "failure_reports": self._position_reports(id),
            "open_failure_reports": self._open_reports_here(id),
            "life_data": self.life_data(id),
            # The life models attached to it (the Explorer's Modelling tab, position_models.py).
            "models": [self._model_link_view(x) for x in self._model_links(id)],
            "coordinates": p.get("coordinates"),
            "measurements": self._points_on(id),
            "connections": self.connections(id),
            "groups": self.groups_of(id),
            "rbd_id": p.get("rbd_id"),
            # A product's design (on its top position), or what a built position implements.
            "design": self._design_view(p), "implements": self._provenance(p),
            # A design's position: the positions built from it (its class's members).
            "built_as": self.built_as(id) if id in self._design_classes() else None,
            # The product whose design this position is in (none for a plain or built tree).
            "in_design": (lambda root: root and {"id": root["id"], "name": root["name"]})(self._design_root_of(id)),
            # Whose locations it can be placed at besides the places you look after: its product's
            # design locations (kind design: only those), or its built unit's (kind unit).
            "layout": (lambda r: r and {"kind": r[0], "of": r[1]})(self._position_realm(id)),
            "photos": self.photos_of(id),
            "documents": self.documents_of(id),
            "parts_list": self._parts_list(id),
            "item_photos": self.photos_of(fitted["item"]["id"]) if fitted and fitted["item"] else [],
            # What it's exposed to: its own conditions and those from above and where it is.
            **self._conditions_view(p),
        }

    def _asset_of_position(self, id: str, path: list[dict] | None = None) -> str:
        """The asset a position is in, as the Explorer opens it (assetTree.js assetOf): the top
        place above where it is, when it's somewhere; else the top position of its tree."""
        loc, _ = self._located(id)
        if loc is not None:
            ups = self._ancestor_ids(loc["id"])
            return ups[-1] if ups else loc["id"]
        tops = [a for a in (path if path is not None else self._position_path(id)) if a["kind"] == "Position"]
        return tops[0]["id"] if tops else id

    def _position_path(self, id: str) -> list[dict]:
        """The way down to a position, top first. An item position's path runs
        through its item and on up from wherever the item is fitted (Truck 14 >
        Engine E123 > Turbo 1)."""
        out, seen, node = [], {id}, self._parent(id)
        while node and node["id"] not in seen:
            seen.add(node["id"])
            out.append({"id": node["id"], "name": node["name"], "kind": node["label"]})
            if node["label"] == "Item":
                fitment = self._current_fitment_of_item(node["id"])
                node = fitment and self.s.out(self.org, fitment["id"], "AT")[0]
                if node and node["id"] not in seen:
                    seen.add(node["id"])
                    out.append({"id": node["id"], "name": node["name"], "kind": node["label"]})
                    node = self._parent(node["id"])
                continue
            node = self._parent(node["id"])
        return list(reversed(out))

    def _warranty_for(self, position_id: str, on: str) -> dict | None:
        """The warranty of the item fitted to a position on ``on``, if it was in
        warranty then: the item, and the warranty as it stood that day."""
        fitments = sorted(self._fitments_at(position_id), key=lambda f: f["from"])
        for f in fitments:
            if f["from"] <= on and (f.get("to") is None or f["to"] >= on):
                item = self.s.inn(self.org, f["id"], "IN")
                w = item and item[0].get("warranty")
                if w and w["ends_on"] >= on:
                    return {"item": self._item_brief(item[0]), **warranty_view(w, on)}
                return None
        return None

    def _item_warranty(self, item: dict, on: str) -> dict | None:
        """An item's warranty as it stood on ``on``, if it was in warranty then."""
        w = item.get("warranty")
        if w and w["ends_on"] >= on:
            return {"item": self._item_brief(item), **warranty_view(w, on)}
        return None

    def _wo_area(self, subject: dict) -> dict | None:
        """Where a work order's work is: its position's location (set or inherited), where
        its item is now (fitted or placed, else where it was last), or its location."""
        if subject["label"] == "Position":
            return self._location_brief(self._located(subject["id"])[0])
        if subject["label"] == "Item":
            where = self.whereabouts(subject["id"])
            loc = where["location"] or (where["last_at"] or {}).get("location")
            return loc and {k: loc[k] for k in ("id", "name", "path", "display")}
        return self._location_brief(subject)

    def _wo_brief(self, w: dict) -> dict:
        """A work order in a list. subject: what it's on (a position, an item or a
        location). position: the position the work is at (an item's: the one it's
        fitted to now, if any; none for a location's). location: where the work is."""
        found = self.s.out(self.org, w["id"], "ON")
        subject = found[0] if found else None
        kind = subject and subject["label"]
        position_id = subject and self._work_position(subject)
        position = position_id and (subject if kind == "Position" else self.s.node(self.org, position_id))
        if kind == "Position":
            warranty = self._warranty_for(subject["id"], w["opened"])
        else:
            warranty = kind == "Item" and self._item_warranty(subject, w["opened"])
        out = {k: w.get(k) for k in ("id", "number", "title", "type", "status", "opened", "due", "closed",
                                     "assignee", "planned_for")} | {
            "trade": w.get("trade", ""), "external_id": w.get("external_id", ""),
            "subject": self._subject_brief(subject),
            "under_warranty": bool(warranty),
            "position": position and {"id": position["id"], "name": position["name"]} or None,
            # Where the work is: its position's location (set or inherited), where its item is, or its location.
            "location": subject and self._wo_area(subject),
        }
        if kind == "Item":
            out["item_at"] = self._item_at(subject["id"])
        raised = self.s.out(self.org, w["id"], "RAISED_FROM")
        if raised:
            # A work package's: its visit, and how late it is while open.
            out["package"] = {"id": raised[0]["id"], "name": raised[0]["name"]}
            out["visit_on"] = w.get("visit_on")
            # How far through its lines it is ("13 of 29"): each task line answered, done or not.
            task_lines = [c for c in w.get("checklist") or [] if c.get("task_id") and not c.get("step")]
            out["lines_answered"] = sum(1 for c in task_lines if self._line_state(c) != "todo")
            out["lines_total"] = len(w.get("lines") or [])
            if w["status"] in OPEN_STATUSES:
                out |= self.visit_lateness(raised[0], w, self._tolerance_days(raised[0]), self.today())
        if w.get("visit"):
            out["visit"] = self.wo_visit(w)  # put off, skipped or moved, with its original date
        out["is_visit"] = self.is_visit(w)  # its due date goes later by Defer: visit_moves.py
        # Open with its due date passed (the same rule as its task's row, and every count).
        out["overdue"] = self._wo_overdue(w)
        out["by_law"] = self.by_law(w)  # it does a task a law, regulation or standard requires
        out |= self._who_and_priority(w)
        return out | self.waits_on(w)  # the open jobs it waits for (job_links.py)

    _MAX_INSIDE = 60

    def _inside_positions(self, position_id: str) -> list[dict]:
        """The live positions inside a position (itself aside), for a close form: each
        with its path below the position, what's fitted, its failure modes, its class's
        and its parts list."""
        out = []
        for pid in self._report_scope(position_id)[1:self._MAX_INSIDE + 1]:
            p = self.s.node(self.org, pid)
            path = self._position_path(pid)
            ids = [a["id"] for a in path]
            below = path[ids.index(position_id) + 1:] if position_id in ids else []
            names = [a["name"] for a in below if a["kind"] == "Position"] + [p["name"]]
            current = self.current_fitment(pid)
            out.append({"id": pid, "name": p["name"], "label": " › ".join(names),
                        "fitted": current and self._fitment_view(current),
                        "failure_modes": [self._mode_view(m) for m in
                                          sorted(self._modes_on(pid), key=lambda m: m["text"].lower())],
                        "class_failure_modes": self.class_failure_modes(pid) if self._class_key(p) else [],
                        "parts_list": self._parts_list(pid)})
        return out

    def _reports_linking(self, work_order_id: str) -> list[dict]:
        """The failure reports with a corrective action linked to this work order."""
        linking = self._until_written("reports_linking", ("FailureReport",), self._actions_by_job)
        out = [{"id": r["id"], "label": self._report_label(r), "title": r.get("title"),
                "status": r.get("status"), "action": {"id": a["id"], "what": a.get("what")},
                "position_id": r.get("position_id")} for r, a in linking.get(work_order_id, ())]
        return sorted(out, key=lambda x: x["label"])

    def _actions_by_job(self) -> dict[str, list[tuple[dict, dict]]]:
        """Each work order that is a failure report's corrective action: [(the report, its action)]."""
        out: dict[str, list[tuple[dict, dict]]] = {}
        for r in self.s.nodes(self.org, "FailureReport"):
            for a in r.get("actions") or []:
                if a.get("work_order_id"):
                    out.setdefault(a["work_order_id"], []).append((r, a))
        return out

    @staticmethod
    def _line_by(entry: dict) -> dict:
        """Who answered a line, and the day: from its mark, else its tick."""
        mark = entry.get("mark") or {"by_name": entry.get("done_by_name"), "on": entry.get("done_on")}
        return {"by_name": mark.get("by_name") or "", "on": mark.get("on")}

    def _package_wo_view(self, w: dict) -> dict:
        """A work package's work order's lines, as the page groups them: each task's line
        (its checklist index and whether it's ticked), its steps' indices, where it is,
        the package or layer it came from, its instructions, counter and trade, and (while it's
        open) the failure modes at its position, for a problem found there to name; ``failure_mode_id``
        of them, the one the task is for, when it's for exactly one."""
        checklist = w.get("checklist") or []
        lines = []
        modes: dict[str, list] = {}

        def modes_at(pid: str) -> list[dict]:
            if pid not in modes:
                modes[pid] = [{"id": m["id"], "text": m["text"]}
                              for m in sorted(self._modes_on(pid), key=lambda m: m["text"].lower())]
            return modes[pid]

        def to_name(record: dict) -> dict:
            here = modes_at(record["position_id"])
            own = [m["id"] for m in self._task_modes(record["task_id"])]
            return {"failure_modes": here, **({"failure_mode_id": own[0]} if len(own) == 1 and own[0] in {m["id"] for m in here} else {})}
        for record in w.get("lines") or []:
            tid = record["task_id"]
            index = next((i for i, c in enumerate(checklist) if c.get("task_id") == tid and not c.get("step")), None)
            where = self.s.node(self.org, record.get("position_id") or record.get("location_id") or "")
            pkg = self.s.node(self.org, record.get("package_id") or "")
            entry = checklist[index] if index is not None else {}
            mark = entry.get("mark") or {}
            state = self._line_state(entry) if index is not None else "todo"
            lines.append({**record, "index": index, "done": bool(entry.get("done")), "state": state,
                          **({"reason": mark.get("reason")} if state == "not_done" else {}),
                          **({"finding": mark.get("finding")} if state == "problem" else {}),
                          **self._line_by(entry),
                          **(to_name(record)
                             if record.get("position_id") and w["status"] in OPEN_STATUSES else {}),
                          "steps": [i for i, c in enumerate(checklist) if c.get("task_id") == tid and c.get("step")],
                          "subject": self._subject_brief(where),
                          "package": pkg and {"id": pkg["id"], "name": pkg["name"]}})
        positions = []
        for line in lines:
            subject = line["subject"]
            if subject and subject["kind"] == "position" and subject not in positions:
                positions.append(subject)
        released = [{**r, "name": (self.s.node(self.org, r["task_id"]) or {}).get("name")} for r in w.get("released") or []]
        return {"lines": lines, "line_positions": positions, "released": released, "taken_off": w.get("taken_off") or [],
                "visit_number": w.get("visit_number"), "covers_to": w.get("covers_to")}

    def work_orders(self, status: str | None = None, location_id: str | None = None,
                    q: str | None = None, person: str | None = None, priority: str | None = None) -> list[dict]:
        """Work orders, newest first. status 'open' means every not-yet-done status, and
        lists them by due date instead, the most overdue first (those with no due date
        last; the lower number first on a tie): each carries overdue. status 'done':
        closed and cancelled together (the history), each with what was done (done:
        its actions' kind and finding).
        location_id: only the work in that area (at that location or a location inside
        it): on positions there, on items there now (fitted or placed), and on the
        location itself or one inside it.
        q: only those whose number, title, notes or what they're on contain it (any case).
        person, priority: one person's (a member's id, "me", "nobody" or "name:<as typed>"), of one
        priority ("none": those with none)."""
        def keep(w):
            if not status:
                return True
            if status == "open":
                return w["status"] in OPEN_STATUSES
            if status == "done":
                return w["status"] in DONE_STATUSES
            return w["status"] == status
        wos = self._narrowed([w for w in self.s.nodes(self.org, "WorkOrder") if keep(w)], person, priority)
        needle = (q or "").strip().lower()
        if needle:
            def found(w):
                subject = self.s.out(self.org, w["id"], "ON")
                text = " ".join(str(x) for x in (
                    w["number"], w.get("title"), w.get("notes"), w.get("close_notes"), w.get("cancel_reason"),
                    w.get("external_id"),
                    subject and subject[0].get("name"), subject and subject[0].get("tag")) if x)
                return needle in text.lower() or needle.lstrip("#") == str(w["number"])
            wos = [w for w in wos if found(w)]
        if location_id:
            self._get(location_id, "Location")
            inside = set(self._location_ids_in(location_id))

            def there(w):
                subject = self.s.out(self.org, w["id"], "ON")
                where = subject and self._wo_area(subject[0])
                return bool(where) and where["id"] in inside
            wos = [w for w in wos if there(w)]
        if status == "open":
            wos = sorted(wos, key=lambda w: (w.get("due") or "9999-12-31", w["number"]))
        else:
            # Those brought in from another system (imports/orders.py) after the app's own, by when they closed.
            wos = sorted(wos, key=lambda w: (not w.get("imported"), w["closed"] if w.get("imported") else "", w["number"]),
                         reverse=True)
        out = [self._wo_brief(w) for w in wos]
        if status == "done":
            for row in out:
                row["done"] = self._wo_done(row["id"])
        return out

    def _wo_done(self, work_order_id: str) -> list[dict]:
        """What a finished work order's actions did, in order (kind and finding), for a
        history's list ("Checked, nothing done", "Replaced")."""
        return [{"kind": a["kind"], "finding": a.get("finding")}
                for a in sorted(self.s.out(self.org, work_order_id, "INCLUDES"), key=lambda a: a["on"])]

    def work_order(self, id: str) -> dict:
        """A work order in full. On a position: the item fitted there and its failure
        modes, parts list and measurements. On an item: the same at the position it's
        fitted to now (none when it isn't fitted), its own measurements too, and where
        it is (whereabouts). On a location (a round): its checklist, with a line per
        position there when it lists them (each line's position_id)."""
        w = self.signed_job(self._get(id, "WorkOrder"))  # with who did each thing on it (who_did.py)
        subject = self.s.out(self.org, id, "ON")[0]
        position_id = self._work_position(subject)
        actions = []
        for a in sorted(self.s.out(self.org, id, "INCLUDES"), key=lambda a: a["on"]):
            fm = self.s.out(self.org, a["id"], "FOUND")
            ended = self.s.out(self.org, a["id"], "ENDS")
            started = self.s.out(self.org, a["id"], "STARTS")
            touched = ended or started or [f for f in self.s.out(self.org, a["id"], "ON") if f["label"] == "Fitment"]
            at = touched and self.s.out(self.org, touched[0]["id"], "AT")
            actions.append({
                "id": a["id"], "kind": a["kind"], "finding": a.get("finding"), "notes": a.get("notes", ""),
                "cause": a.get("cause"),
                # Where it was recorded, when that's not the work order's own position (the seal in the pump).
                "position": {"id": at[0]["id"], "name": at[0]["name"]} if at and at[0]["id"] != position_id else None,
                "failure_mode": {"id": fm[0]["id"], "text": fm[0]["text"]} if fm else None,
                "removed": self._fitment_view(ended[0])["item"] if ended else None,
                "fitted": self._fitment_view(started[0])["item"] if started else None,
            })
        task = self.s.out(self.org, id, "FOR")
        position = self.position(position_id) if position_id else None
        points = (self._points_on(subject["id"]) if subject["label"] == "Item" else []) + \
            (position["measurements"] if position else [])
        if subject["label"] == "Position":
            warranty = self._warranty_for(position_id, w["opened"])
        else:
            warranty = self._item_warranty(subject, w["opened"]) if subject["label"] == "Item" else None
        out = {
            **self._wo_brief(w), "notes": w.get("notes", ""), "note_history": w.get("note_history") or [],
            "note_lines": note_lines(w),
            "close_notes": w.get("close_notes", ""), "cancel_reason": w.get("cancel_reason", ""),
            # Who closed it (or cancelled it), and each time that was put right since (close_corrections.py).
            "closed_by_name": w.get("closed_by_name", ""), "corrections": self.corrections_of(w),
            "actions": actions,
            # Its kind (on_condition, fixed_interval, failure_finding...).
            "task": {"id": task[0]["id"], "name": task[0]["name"], "outcome": task[0].get("outcome")} if task else None,
            "fitted": position["fitted"] if position else None,
            "failure_modes": position["failure_modes"] if position else [],
            "class_failure_modes": position["class_failure_modes"] if position else [],
            "measurements": [{k: mp[k] for k in ("id", "name", "kind", "unit", "reading")}
                             for mp in points if mp["source"] == "manual"],
            "photos": self.photos_of(id), "documents": (files := self.documents_of(id)),
            # Work required by law: what closing it asks, and what was said (legal_results.py).
            **self._legal_view(w, files),
            "assignee": w.get("assignee", ""), "planned_for": w.get("planned_for"),
            "instructions": w.get("instructions", ""), "checklist": w.get("checklist") or [],
            "status_history": w.get("status_history") or [],
            "plan_changes": w.get("plan_changes") or [],  # what changes to the plan did to it (plan_jobs.py)
            # The item fitted when it was raised (an item's: the item), if under warranty
            # then: a claim may cover it.
            "warranty": warranty,
            # The position's parts list, replacement first: what a replacement or a part used
            # is picked from.
            "suggested_parts": position["parts_list"] if position else [],
            # Whether a replacement can be recorded: only at a position.
            "can_replace": bool(position_id),
            # Readings and settings (Nov 2026): the points it asks for (its tasks' tools,
            # triggers and counters, the settings where it is) and what was taken at it.
            "reading_points": (points_asked := self._wo_reading_points(w)),
            "readings_taken": self._wo_readings_taken(id),
            "readings_by_task": self._readings_by_task(points_asked),
            **self._wo_costs(id),
            # Permits, isolation, tools, parts, people and why, as copied when it was raised (job_needs.py).
            "needs": self._job_needs(w, task),
        }
        if w["status"] in OPEN_STATUSES:
            # Done today, its tasks required by law whose next date is more than an interval on (plan_dates.py).
            out["next_by_plan"] = self.after_closing(id)["later"]
        if subject["label"] == "Item":
            out["item"] = {**self._item_brief(subject), **self.whereabouts(subject["id"])}
        # The positions inside its own (the seal inside the pump): an action may record a
        # finding or a replacement there (close_work_order's position_id), each with what's
        # fitted, its failure modes and parts list, as the close form needs them.
        # suggested_position_id: where the work's task says its failure mode is, if inside.
        out["inside_positions"] = self._inside_positions(position_id) if position_id and not out.get("package") else []
        out["suggested_position_id"] = next(
            (fm_pos["id"] for t in task for fm in self.s.out(self.org, t["id"], "MITIGATES")
             for fm_pos in self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
             if fm_pos["id"] in {x["id"] for x in out["inside_positions"]}), None)
        # Failure reports whose corrective action this work order is (linked both ways).
        out["failure_reports"] = self._reports_linking(id)
        if out.get("package"):
            # One work order for many tasks: tasks (every one it's for), not task.
            out |= self._package_wo_view(w)
            out["task"] = None
            out["tasks"] = [{"id": t["id"], "name": t["name"], "outcome": t.get("outcome")} for t in task]
            out["can_replace"] = bool(position_id or out["line_positions"])
        # What it restarted and did as well (restart_links.py); findings that still need a repair job, with
        # the one raised, and what this one was raised from (follow_ups.py).
        # What closing it most likely records (close_preset.py), and when its asset was stopped (stops.py).
        out |= self._work_order_stops(out, position_id)
        out["related"] = self.related_jobs(w)  # the jobs linked with it, and the one it's a copy of (job_links.py)
        out["covered_visits"] = self.same_stop(w)[0]  # other packages' visits this one covers (visits_meet.py)
        # The requests it answers (work_requests.py), where there are any.
        out |= self._requests_view(id)
        # Once it's closed: what may be said of what failed, and what has been since (failure_said.py).
        out |= self.what_failed(w)
        return out | self._wo_restarts(w) | self._follow_up_view(out) | close_preset.with_preset(self, out, task)
