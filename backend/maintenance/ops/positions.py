"""Maintenance: positions and locations, and where things are."""

from __future__ import annotations

from backend.maintenance import fmea
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _flag_value
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _text, _with_first, derived_title, merged_notes, shortened
from backend.maintenance.core.limits import MAX_PART_LISTINGS
from backend.maintenance.projectors.rcm import _STANDARD_FIELDS, _links_note
from backend.maintenance.projectors.tasks import _ANALYSIS, _TASK_EXTRAS
from backend.maintenance.task_copy import copy_settings
from backend.maintenance.core import limits as _limits


class PositionOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: positions and locations, and where things are."""

    # ---- positions and locations -------------------------------------------------

    def create_position(self, name, tag="", parent_id=None, position_class="", description="",
                        location_id=None, operating_context="") -> dict:
        """A position. location_id: where it physically is (otherwise it's where its
        parent is). description: a short line on what it is; operating_context: how
        it's used (the load, the environment, the hours it runs)."""
        name = _text(name, "position's name", required=True)
        if parent_id:
            self._parent_node(parent_id)
        location_id = self._location_ref(location_id, realm=self._position_realm(parent_id))
        context = _text(operating_context, "operating context")
        self._quota("Position", _limits.MAX_POSITIONS)
        pid = new_id()
        self._emit("position.created", {
            "id": pid, "name": name, "tag": _text(tag, "tag"), "parent_id": parent_id or None,
            "position_class": _text(position_class, "class"), "description": _text(description, "description"),
            "on": self.today(),
        } | ({"location_id": location_id} if location_id else {})
          | ({"operating_context": context} if context else {}))
        return self._get(pid, "Position")

    def set_never_fails(self, position_id: str, never_fails=True) -> dict:
        """Mark a position as never failing (a frame, a bracket: it always works), or as one that
        can fail again. Marked, it wants no life model: the Models tab says so instead of "No model
        yet", and an RBD built from what's inside its parent draws its block as Working."""
        p = self._get(position_id, "Position")
        on = _flag_value(never_fails, "never_fails")
        if bool(p.get("never_fails")) != on:
            self._emit("position.never_fails_set", {"id": position_id, "never_fails": on})
        return self.position(position_id)

    def update_position(self, id: str, **changes) -> dict:
        """Change a position's name, tag, class, description or operating context ("" clears
        it), move it (parent_id), or set where it is (location_id; None or "" clears it:
        it's where its parent is)."""
        self._get(id, "Position")
        what = {"name": "position's name", "tag": "tag", "position_class": "class", "description": "description",
                "operating_context": "operating context"}
        allowed = {k: _text(v, what[k]) for k, v in changes.items() if k in what and v is not None}
        leaving: list[tuple[str, str]] = []
        if "name" in allowed and not allowed["name"]:
            raise Invalid("The position's name is required.")
        if "parent_id" in changes:
            parent = changes["parent_id"] or None
            if parent:
                node = self._parent_node(parent)
                if parent == id or id in self._ancestor_ids(parent):
                    raise Invalid("A position can't sit inside itself.")
                if self.s.node(self.org, id, "Position").get("design"):
                    raise Invalid("This is a product's design: it stays a whole tree at the top level. Clear its "
                                  "design first to move it.")
                if node["label"] == "Position" and bool(self._design_root_of(parent)) != bool(self._design_root_of(id)):
                    raise Invalid("A position can't move between a product's design and another tree: copy it "
                                  "instead.")
            allowed["parent_id"] = parent
            now = self._parent(id)
            leaving = self._links_leaving(id, parent) if (now and now["id"]) != parent else []
        if "location_id" in changes:
            location_id = self._location_ref(changes["location_id"], realm=self._position_realm(id))
            if location_id != ((self._own_location(id) or {}).get("id")):
                allowed["location_id"] = location_id
        for effect_id, cause_id in leaving:
            self._link_event("functional_failure.unlinked", effect_id, cause_id)
        if allowed:
            self._emit("position.updated", {"id": id, "changes": allowed})
        out = self._get(id, "Position")
        return out | ({"links_removed": len(leaving), "note": _links_note(len(leaving))} if leaving else {})

    def _location_ref(self, location_id, realm=None) -> str | None:
        """A location id from a request for a position (in realm: see _position_realm),
        checked (None when not given)."""
        if location_id in (None, ""):
            return None
        loc = self._live_location(str(location_id))
        self._check_place(realm, loc)
        return loc["id"]

    def _live_location(self, location_id) -> dict:
        node = self._get(str(location_id or ""), "Location")
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired: restore it first, or pick another location.")
        return node

    def _live_item(self, item_id) -> dict:
        node = self._get(str(item_id or ""), "Item")
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired (disposed of): restore it first.")
        return node

    def _live_part(self, part_id) -> dict:
        node = self._get(str(part_id or ""), "Part")
        if node.get("retired"):
            raise Invalid(f"Part {node['part_number']} has been retired from the catalogue: restore it first, "
                          "or pick another part.")
        return node

    def _not_retired(self, node: dict, flag: str = "retired") -> None:
        """For a restore: the node must be retired (or removed)."""
        if not node.get(flag):
            what = node.get("name") or node.get("text") or node.get("title") or node.get("part_number") or "It"
            raise Invalid(f"{what} isn't {flag}: nothing to restore.")

    def _parent_node(self, id: str) -> dict:
        """What a position can sit inside: another position, or an item (an item
        position: it moves with the item, like an engine's turbo positions)."""
        node = self.s.node(self.org, id)
        if node is None or node["label"] not in ("Position", "Item"):
            raise NotFound(id)
        if node.get("retired"):
            raise Invalid("That position has been retired." if node["label"] == "Position" else
                          f"{node['name']} has been retired (disposed of): restore it first.")
        return node

    def _parent(self, id: str) -> dict | None:
        parents = self.s.out(self.org, id, "PART_OF")
        return parents[0] if parents else None

    def _ancestor_ids(self, id: str) -> list[str]:
        out, seen = [], set()
        parent = self._parent(id)
        while parent and parent["id"] not in seen:
            seen.add(parent["id"])
            out.append(parent["id"])
            parent = self._parent(parent["id"])
        return out

    def copy_position(self, position_id: str, name, parent_id=None, mapping: dict | None = None,
                      top_level: bool = False) -> dict:
        """Copy a position and everything inside it: the positions, their
        failure modes (with their RCM: functions, functional failures, decisions), their
        tasks and their parts lists, and the locations set on them (not items, stock or
        work orders). For a second pump station like the first, or a template.
        The copy goes inside ``parent_id``; with none, beside the original (inside
        the same parent position), or at the top level when ``top_level`` (or when
        the original is at the top, or inside an item).
        mapping: when given, filled with each copied position's id -> its copy's."""
        source = self._get(position_id, "Position")
        new_name = _text(name, "copy's name", required=True)
        if parent_id and top_level:
            raise Invalid("Give the position to copy it into, or ask for the top level, not both.")
        if not parent_id and not top_level:
            parent = self._parent(position_id)
            parent_id = parent["id"] if parent and parent.get("label") == "Position" else None
        if parent_id:
            self._get(parent_id, "Position")
            if parent_id == position_id or position_id in self._ancestor_ids(parent_id):
                raise Invalid("A position can't be copied into itself.")
        today = self.today()
        new = new_id()
        plan = self._copy_read(source, new, new_name, parent_id or None)
        if mapping is not None:
            mapping.update({src["id"]: pid for src, pid, *_ in plan})
        return self._copy_write(plan, new, parent_id or None, today)

    def _copy_read(self, source: dict, new: str, new_name: str, parent_id: str | None) -> list[tuple]:
        """What copy_position would make, read before anything is written (so what's
        copied is the tree as it was, never the copy being made): one entry per
        position, (source, the copy's id, its name, its parent's id, failure modes,
        tasks, parts-list entries, the location set on it), parents first. Refused over
        MAX_COPY_NODES."""
        plan: list[tuple] = []
        seen: set = set()
        size = 0

        def read(src: dict, new_pid: str, label: str, parent: str | None) -> None:
            nonlocal size
            if src["id"] in seen:
                return
            seen.add(src["id"])
            modes = self._modes_on(src["id"])
            # Live tasks only: a retired one (a decision dropped it) is history, not part of the copy.
            tasks = [t for t in self.s.inn(self.org, src["id"], "ON") if t["label"] == "Task" and not t.get("retired")]
            listings = self._listings_at(src["id"])
            size += 1 + len(modes) + len(tasks) + len(listings)
            if size > _limits.MAX_COPY_NODES:
                raise Invalid(f"That's more than {_limits.MAX_COPY_NODES} positions, failure modes, tasks and parts-list "
                              "entries to copy at once. Copy a smaller part of it.")
            plan.append((src, new_pid, label, parent, modes, tasks, listings, self._own_location(src["id"])))
            for child in sorted(self.s.inn(self.org, src["id"], "PART_OF"), key=lambda c: c["name"].lower()):
                if child["label"] == "Position":
                    read(child, new_id(), shortened(child["name"])[0], new_pid)

        read(source, new, new_name, parent_id)
        return plan

    def _copy_write(self, plan: list[tuple], new: str, parent_id: str | None, today: str,
                    place_map: dict | None = None, task_map: dict | None = None) -> dict:
        """Write a copy read by _copy_read; returns the copy's top position. A location
        set on an original comes with the copy where the copy may be placed there (a
        design's own locations stay with the design); place_map: a location's id ->
        the one to place the copy at instead (a built unit's copy of its design's).
        task_map: when given, filled with each copied task's id -> its copy's."""
        realm = self._position_realm(parent_id)

        def where(place: dict | None) -> str | None:
            if not place:
                return None
            if place_map and place["id"] in place_map:
                return place_map[place["id"]]
            return place["id"] if self._place_ok(realm, place) else None
        ff_ids: dict[str, str] = {}  # each copied functional failure -> its copy
        copied_modes: dict[str, str] = {}  # every copied failure mode -> its copy (across the branch)
        copied_tasks: list[tuple[list, str]] = []  # (the modes a task prevented, its copy's id)
        task_copies: dict[str, str] = {}  # every copied task -> its copy
        settings_of: list[tuple[dict, str]] = []  # (a copied task, its copy): its settings, once every mode is there
        self._quota("Position", _limits.MAX_POSITIONS, adding=len(plan))
        self._quota("PartListing", MAX_PART_LISTINGS, adding=sum(len(x[6]) for x in plan), what="parts-list entries")
        for src, pid, label, parent, modes, tasks, listings, place in plan:
            # A location set on the original comes with the copy (one inherited stays inherited).
            at = where(place)
            self._emit("position.created", {
                "id": pid, "name": label, "tag": "", "parent_id": parent,
                "position_class": src.get("position_class", ""), "description": src.get("description", ""),
                "on": today,
            } | ({"location_id": at} if at else {})
              | ({"operating_context": src["operating_context"]} if src.get("operating_context") else {}))
            if src.get("never_fails"):
                self._emit("position.never_fails_set", {"id": pid, "never_fails": True})
            mode_ids = {}
            for fm in modes:
                mode_ids[fm["id"]] = copied_modes[fm["id"]] = new_id()
                self._emit("failure_mode.added", {
                    "id": mode_ids[fm["id"]], "position_id": pid,
                    **{k: fm.get(k) for k in ("text", "function", "failure", "consequence", "outcome")},
                    **({"ad_hoc": True} if fm.get("ad_hoc") else {}),
                })
                analysis = {k: fm[k] for k in _ANALYSIS if fm.get(k) or (k == "hidden" and fm.get(k) is False)}
                if analysis:
                    self._emit("failure_mode.analysed", {"id": mode_ids[fm["id"]], "changes": analysis})
                scores = {k: fm[k] for k in fmea.FIELDS if fm.get(k) is not None}
                if scores:
                    self._emit("failure_mode.scored", {"id": mode_ids[fm["id"]], "changes": scores})
            # Its RCM: the functions, how each fails, and the modes under each.
            for fn in self._functions_of(src["id"]):
                fn_id = new_id()
                self._emit("function.added", {
                    "id": fn_id, "position_id": pid, "text": fn["text"], "standard": fn.get("standard", ""),
                    "order": fn.get("order") or 0,
                })
                # Its notes and rationale, with any working not yet merged into them.
                noted = merged_notes(fn.get("notes"), fn.get("standard_basis"))
                if noted:
                    self._emit("function.notes_set", {"id": fn_id, "notes": noted})
                standard_ids: dict[str, str] = {}
                for st in self._standards_of(fn["id"]):
                    standard_ids[st["id"]] = new_id()
                    self._emit("standard.added", {
                        "id": standard_ids[st["id"]], "function_id": fn_id, "text": st.get("text") or "",
                        "order": st.get("order") or 0, "on": today,
                    } | {k: st[k] for k in _STANDARD_FIELDS if st.get(k) not in (None, "")})
                    if st.get("notes"):
                        self._emit("standard.notes_set", {"id": standard_ids[st["id"]], "notes": st["notes"]})
                for ff in self._failures_of(fn["id"]):
                    ff_id = ff_ids[ff["id"]] = new_id()
                    breach = [x["id"] for x in self.s.out(self.org, ff["id"], "BREACHES") if x["id"] in standard_ids]
                    self._emit("functional_failure.added", {
                        "id": ff_id, "function_id": fn_id, "text": ff["text"], "order": ff.get("order") or 0,
                    } | ({"standard_id": standard_ids[breach[0]]} if breach else {}))
                    if ff.get("notes"):
                        self._emit("functional_failure.notes_set", {"id": ff_id, "notes": ff["notes"]})
                    for fm in self._ff_modes(ff["id"]):
                        if fm["id"] in mode_ids:
                            self._emit("failure_mode.assigned", {"id": mode_ids[fm["id"]], "functional_failure_id": ff_id,
                                                                 "order": fm.get("order") or 0})
                # The modes directly under the function (no functional failure yet) go the same way.
                for fm in self._fn_direct_modes(fn["id"]):
                    if fm["id"] in mode_ids:
                        self._emit("failure_mode.placed", {"id": mode_ids[fm["id"]], "function_id": fn_id,
                                                           "order": fm.get("order") or 0})
            for task in tasks:
                # Every failure mode it prevents that was copied (a mode on another
                # position inside the branch is copied with that position, so its
                # link is made when that position's tasks are: see below).
                mitigates = [m["id"] for m in self.s.out(self.org, task["id"], "MITIGATES")]
                linked = [mode_ids[x] for x in mitigates if x in mode_ids]
                # A name longer than names may be now (from before the limit) is
                # shortened on the copy, the whole of it kept in the instructions.
                name, full = derived_title(task.get("name"))
                tid = new_id()
                self._emit("task.added", {
                    "id": tid, "position_id": pid,
                    "failure_mode_id": linked[0] if linked else None,
                    "start": today,
                    **{k: task.get(k) for k in ("outcome", "interval", "unit")},
                    # Not point_id: the copy has no measurement points yet.
                    **{k: task[k] for k in _TASK_EXTRAS if k in task and k != "point_id"},
                    "name": name,
                } | ({"instructions": _with_first(full, task.get("instructions"))} if full else {})
                  | ({"failure_mode_ids": linked} if len(linked) > 1 else {}))
                copied_tasks.append((mitigates, tid))
                task_copies[task["id"]] = tid
                settings_of.append((task, tid))
                # The decision's own task, where this task was one: the copy's.
                for fm in modes:
                    if fm.get("task_id") == task["id"] and fm["id"] in mode_ids:
                        self._emit("failure_mode.analysed", {"id": mode_ids[fm["id"]], "changes": {"task_id": tid}})
            for listing in listings:
                self._emit("position_part.listed", {
                    "id": new_id(), "position_id": pid, "part_id": self.s.out(self.org, listing["id"], "LISTS")[0]["id"],
                    **{k: listing.get(k) for k in ("role", "quantity", "critical", "min_on_hand", "notes")},
                    "on": today})
        # A task serving a mode on a position inside its own: that mode's copy was
        # made after the task's, so the link is made now the whole branch is there.
        for mitigates, tid in copied_tasks:
            for old_mode in mitigates:
                if old_mode in copied_modes and self.s.edge(self.org, "MITIGATES", tid, copied_modes[old_mode]) is None:
                    self._emit("task.linked", {"id": tid, "failure_mode_id": copied_modes[old_mode], "on": today})
        # Each task's settings (supporting, its trigger, its LSA record less the measuring points a
        # tool reads, what it restores, its rule, season and costs: task_copy.py), its failure modes
        # the copies'. A mode outside the branch isn't copied: left out.
        for task, tid in settings_of:
            self.give_settings(tid, copy_settings(task, copied_modes.get))
        self._copy_usual(task_copies)  # who usually does each, and its priority (assigned.py)
        self._copy_restart_links(task_copies)  # what finishing each restarts, within the copy (restart_links.py)
        # A combination of tasks comes with its copies (a task above the branch isn't copied: none).
        for plan_row in plan:
            for fm in plan_row[4]:
                if fm.get("outcomes"):
                    self._emit("failure_mode.outcomes_set", {"id": copied_modes[fm["id"]], "outcomes": [
                        {"outcome": o["outcome"], "task_id": task_copies.get(o.get("task_id"))}
                        | ({"evidence": o["evidence"]} if o.get("evidence") else {})
                        | ({"on_found": o["on_found"]} if o.get("on_found") else {}) for o in fm["outcomes"]]})
        if task_map is not None:
            task_map.update(task_copies)
        skipped = self._copy_links(ff_ids, parent_id or None)
        return self.position(new) | ({"links_skipped": skipped} if skipped else {})

    def _copy_links(self, ff_ids: dict[str, str], parent_id: str | None) -> int:
        """Links of a copied branch: between two copied failures, between their
        copies; to a failure above the branch, to the copy too when that failure
        is still above it where it was copied to. Returns the links not copied."""
        above = {parent_id, *self._ancestor_ids(parent_id)} if parent_id else set()
        skipped = 0
        for old, copy in ff_ids.items():
            for c in self.s.out(self.org, old, "RESULTS_FROM"):
                if c["id"] in ff_ids:
                    self._link_event("functional_failure.linked", copy, ff_ids[c["id"]])
            for e in self.s.inn(self.org, old, "RESULTS_FROM"):
                if e["id"] in ff_ids or e.get("removed"):
                    continue
                if self._ff_position_id(e["id"]) in above and \
                        len(self.s.out(self.org, e["id"], "RESULTS_FROM")) < _limits.MAX_CAUSES:
                    self._link_event("functional_failure.linked", e["id"], copy)
                else:
                    skipped += 1
        return skipped

    def create_location(self, name, parent_id=None, description="", design_of=None) -> dict:
        """A location, inside parent_id or at the top. design_of: a product's id (its
        design's top position): one of the product's design locations (its physical
        layout), at the top of its layout or inside another of its locations. One made
        inside a product's or a built unit's location is theirs too."""
        name = _text(name, "location's name", required=True)
        description = _text(description, "description")
        parent = self._live_location(parent_id) if parent_id else None
        realm = self._location_realm(parent)
        if design_of not in (None, ""):
            product = self._live_design(design_of)
            if parent is not None and realm != ("design", product["id"]):
                raise Invalid(f"{parent['name']} isn't one of {product['name']}'s locations: make it at the top of "
                              "the product's layout (no parent_id), or inside one of its locations.")
            realm = ("design", product["id"])
        self._quota("Location", _limits.MAX_LOCATIONS)
        lid = new_id()
        self._emit("location.created", {"id": lid, "name": name, "parent_id": parent_id or None,
                                        "description": description})
        if realm and realm[0] == "design":
            self._emit("location.design_declared", {"id": lid, "product_id": realm[1]})
        elif realm:
            self._emit("location.carried", {"id": lid, "position_id": realm[1]})
        return self._get(lid, "Location")

    # ---- where things are: positions located, items fitted or placed ------------------

    def _own_location(self, position_id: str) -> dict | None:
        """The location set on the position itself, if any."""
        found = self.s.out(self.org, position_id, "LOCATED_AT")
        return found[0] if found else None

    def _located(self, position_id: str) -> tuple[dict | None, dict | None]:
        """Where a position is: (location, source). The source is the node the
        location was set on: the position itself, the nearest ancestor with one, or
        (inside an item that isn't fitted) the item, placed somewhere. (None, None)
        when nothing on the way up has a location."""
        memo = self._memo.setdefault("located", {})
        chain, node_id, seen = [], position_id, set()
        found: tuple[dict | None, dict | None] = (None, None)
        while node_id and node_id not in seen:
            if node_id in memo:
                found = memo[node_id]
                break
            seen.add(node_id)
            node = self.s.node(self.org, node_id)
            if node is None:
                break
            if node["label"] == "Position":
                chain.append(node_id)
                own = self._own_location(node_id)
                if own:
                    found = (own, node)
                    break
                parent = self._parent(node_id)
                node_id = parent and parent["id"]
            elif node["label"] == "Item":
                # A position inside an item is where the item is: its position's
                # location while fitted, or where it's placed.
                fitment = self._current_fitment_of_item(node_id)
                if fitment:
                    node_id = self.s.out(self.org, fitment["id"], "AT")[0]["id"]
                    continue
                placement = self._placement_now(node_id)
                if placement:
                    found = (placement[1], node)
                break
            else:
                break
        for pid in chain:
            memo[pid] = found
        return found

    def _location_path(self, location_id: str) -> list[dict]:
        """The locations above one, top first. A location a built unit carries is
        wherever the unit is: its path starts with where the unit's top position is."""
        memo = self._memo.setdefault("paths", {})
        if location_id not in memo:
            memo[location_id] = []  # a guard while it's worked out
            ups = [a for a in (self.s.node(self.org, a) for a in reversed(self._ancestor_ids(location_id))) if a]
            top = ups[0] if ups else self.s.node(self.org, location_id)
            lead: list[dict] = []
            if top and top.get("carried_by") and self.s.node(self.org, top["carried_by"]):
                unit_at = self._located(top["carried_by"])[0]
                if unit_at and not unit_at.get("carried_by"):
                    lead = self._location_path(unit_at["id"]) + [{"id": unit_at["id"], "name": unit_at["name"]}]
            memo[location_id] = lead + [{"id": a["id"], "name": a["name"]} for a in ups]
        return memo[location_id]

    def _location_brief(self, loc: dict | None) -> dict | None:
        """A location with the path down to it ("Site › Area X › Substation 2")."""
        if not loc:
            return None
        path = self._location_path(loc["id"])
        return {"id": loc["id"], "name": loc["name"], "path": path,
                "display": " › ".join([a["name"] for a in path] + [loc["name"]])}

    def _location_view(self, position_id: str) -> dict | None:
        """A position's location as read back: where, and whether it's set on the
        position or inherited (and from what)."""
        loc, source = self._located(position_id)
        if loc is None:
            return None
        inherited = source is not None and source["id"] != position_id
        return {**self._location_brief(loc), "inherited": inherited,
                "inherited_from": {"id": source["id"], "name": source["name"], "kind": source["label"]}
                if inherited else None}

    def _placement_now(self, item_id: str) -> tuple[dict, dict] | None:
        """The placement that says where an item is now, with its location: its open
        placement, if it isn't fitted and was placed no earlier than it last came out
        of a position. (A placement made while it was fitted, or before it went in,
        no longer says where it is.)"""
        if self._current_fitment_of_item(item_id):
            return None
        here = max((p for p in self.s.out(self.org, item_id, "IN") if p["label"] == "Placement" and p.get("to") is None),
                   key=lambda p: p["from"], default=None)
        if here is None:
            return None
        last = self._last_removal(item_id)
        if last and here["from"] < last["to"]:
            return None
        loc = self.s.out(self.org, here["id"], "AT")
        return (here, loc[0]) if loc else None

    def _last_removal(self, item_id: str) -> dict | None:
        """The fitment the item last came out of (None if it never has)."""
        return max((f for f in self._fitments_of(item_id) if f.get("to")), key=lambda f: f["to"], default=None)

    def whereabouts(self, item_id: str) -> dict:
        """Where an item is: fitted (where its position is), placed (a spare in a
        store, one away for repair), or neither: then where it was last, at the
        position it came out of, until it's placed somewhere.

        {"location": the location now (with how: fitted or placed, and since) or None,
         "last_at": {location, position, since} when it's neither fitted nor placed}."""
        fitment = self._current_fitment_of_item(item_id)
        if fitment:
            position = self.s.out(self.org, fitment["id"], "AT")[0]
            view = self._location_view(position["id"])
            return {"location": view and {**view, "how": "fitted", "since": fitment["from"],
                                          "position": {"id": position["id"], "name": position["name"]}},
                    "last_at": None}
        placed = self._placement_now(item_id)
        if placed:
            return {"location": {**self._location_brief(placed[1]), "how": "placed", "since": placed[0]["from"]},
                    "last_at": None}
        last = self._last_removal(item_id)
        if last is None:
            return {"location": None, "last_at": None}
        position = self.s.out(self.org, last["id"], "AT")[0]
        return {"location": None, "last_at": {
            "location": self._location_brief(self._located(position["id"])[0]),
            "position": {"id": position["id"], "name": position["name"]}, "since": last["to"]}}

    def _location_ids_in(self, location_id: str) -> list[str]:
        """A location and every location inside it."""
        out, queue, seen = [], [location_id], set()
        while queue:
            lid = queue.pop()
            if lid in seen:
                continue
            seen.add(lid)
            out.append(lid)
            queue += [c["id"] for c in self.s.inn(self.org, lid, "PART_OF") if c["label"] == "Location"]
        return out

    def _positions_at(self, location_ids) -> list[tuple[dict, dict, dict]]:
        """Every position in use at any of these locations, set on it or inherited:
        (position, its location, the node the location was set on). Walks down from
        the positions located there and the items placed there."""
        wanted = set(location_ids)
        stack: list[tuple[dict, dict, dict]] = []
        for lid in wanted:
            loc = self.s.node(self.org, lid)
            for node in self.s.inn(self.org, lid, "LOCATED_AT"):
                if node["label"] == "Position":
                    stack.append((node, loc, node))
            for placement in self.s.inn(self.org, lid, "AT"):
                if placement["label"] != "Placement" or placement.get("to") is not None:
                    continue
                item = self.s.inn(self.org, placement["id"], "IN")
                now = item and self._placement_now(item[0]["id"])
                if now and now[0]["id"] == placement["id"]:
                    stack += [(c, loc, item[0]) for c in self._inheriting_children(item[0]["id"])]
        out, seen = [], set()
        while stack:
            position, loc, source = stack.pop()
            if position["id"] in seen or position.get("retired"):
                continue
            seen.add(position["id"])
            out.append((position, loc, source))
            stack += [(c, loc, source) for c in self._inheriting_children(position["id"])]
            fitted = self.current_fitment(position["id"])
            item = fitted and self.s.inn(self.org, fitted["id"], "IN")
            if item:
                stack += [(c, loc, source) for c in self._inheriting_children(item[0]["id"])]
        return out

    def _inheriting_children(self, parent_id: str) -> list[dict]:
        """The positions directly inside a position or item that take its location."""
        return [c for c in self.s.inn(self.org, parent_id, "PART_OF")
                if c["label"] == "Position" and not c.get("retired") and not self._own_location(c["id"])]
