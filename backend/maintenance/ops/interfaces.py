"""Maintenance: interfaces and redundancy."""

from __future__ import annotations

from backend.maintenance.store import new_id
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _check_k, _list, _text


class InterfaceOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: interfaces and redundancy."""

    # ---- interfaces and redundancy ----------------------------------------------------

    INTERFACE_KINDS = ("flow", "electrical", "mechanical", "signal", "data", "other")

    def connect(self, from_id: str, to_id: str, kind="flow", medium="", name="", rating="",
                realised_by=None) -> dict:
        """A connection from one position to another: what flows or passes from A to B
        (water, 240 V, a 4-20 mA signal, torque through a coupling)."""
        a, b = self._get(from_id, "Position"), self._get(to_id, "Position")
        if from_id == to_id:
            raise Invalid("A position can't connect to itself.")
        if kind not in self.INTERFACE_KINDS:
            raise Invalid(f"The kind is one of {', '.join(self.INTERFACE_KINDS)}.")
        if realised_by:
            self._get(realised_by, "Position")
        for existing in self._interfaces(from_id, "FROM"):
            if existing["to"]["id"] == to_id and existing["kind"] == kind:
                raise Invalid(f"{a['name']} already connects to {b['name']} ({kind}).")
        iid = new_id()
        self._emit("interface.added", {"id": iid, "from_id": from_id, "to_id": to_id, "kind": kind,
                                       "medium": _text(medium, "medium"), "name": _text(name, "name"),
                                       "rating": _text(rating, "rating"), "realised_by": realised_by or None,
                                       "on": self.today()})
        return self._interface_view(self._get(iid, "Interface"))

    def disconnect(self, interface_id: str) -> None:
        if self._get(interface_id, "Interface").get("retired"):
            raise Invalid("That connection was already removed.")
        self._emit("interface.removed", {"id": interface_id, "on": self.today()})

    def update_interface(self, interface_id: str, kind=None, medium=None, name=None, rating=None,
                         realised_by=...) -> dict:
        """Change a connection's kind, medium, name or rating ('' clears text), or the
        position that realises it (realised_by; None takes it off). Its ends don't
        change: disconnect and connect again for that."""
        i = self._get(interface_id, "Interface")
        if i.get("retired"):
            raise Invalid("That connection was removed: reconnect it first.")
        changes = {}
        if kind is not None:
            if kind not in self.INTERFACE_KINDS:
                raise Invalid(f"The kind is one of {', '.join(self.INTERFACE_KINDS)}.")
            if kind != i.get("kind"):
                view = self._interface_view(i)
                if any(x["to"]["id"] == view["to"]["id"] and x["kind"] == kind and x["id"] != interface_id
                       for x in self._interfaces(view["from"]["id"], "FROM")):
                    raise Invalid(f"{view['from']['name']} already connects to {view['to']['name']} ({kind}).")
                changes["kind"] = kind
        for key, value in (("medium", medium), ("name", name), ("rating", rating)):
            if value is not None:
                changes[key] = _text(value, key)
        if realised_by is not ...:
            via = self.s.out(self.org, interface_id, "REALISED_BY")
            target = self._get(str(realised_by), "Position")["id"] if realised_by else None
            if target and self.s.node(self.org, target).get("retired"):
                raise Invalid("That position has been retired.")
            if target != (via[0]["id"] if via else None):
                changes["realised_by"] = target
        changes = {k: v for k, v in changes.items() if k == "realised_by" or v != i.get(k, "")}
        if changes:
            self._emit("interface.updated", {"id": interface_id, "changes": changes, "on": self.today()})
        return self._interface_view(self._get(interface_id, "Interface"))

    def reconnect(self, interface_id: str) -> dict:
        """Put a removed connection back, as it was. Both positions must be in use,
        with no live connection of that kind between them now."""
        i = self._get(interface_id, "Interface")
        self._not_retired(i)
        src = self.s.out(self.org, interface_id, "FROM")[0]
        dst = self.s.out(self.org, interface_id, "TO")[0]
        for end in (src, dst):
            if end.get("retired"):
                raise Invalid(f"{end['name']} has been retired: restore the position first.")
        if any(x["to"]["id"] == dst["id"] and x["kind"] == i.get("kind") for x in self._interfaces(src["id"], "FROM")):
            raise Invalid(f"{src['name']} already connects to {dst['name']} ({i.get('kind')}): nothing to restore.")
        self._emit("interface.restored", {"id": interface_id, "on": self.today()})
        return self._interface_view(self._get(interface_id, "Interface"))

    def _interface_view(self, i: dict) -> dict:
        src = self.s.out(self.org, i["id"], "FROM")[0]
        dst = self.s.out(self.org, i["id"], "TO")[0]
        via = self.s.out(self.org, i["id"], "REALISED_BY")
        return {"id": i["id"], "kind": i.get("kind"), "medium": i.get("medium", ""), "name": i.get("name", ""),
                "rating": i.get("rating", ""), "from": {"id": src["id"], "name": src["name"]},
                "to": {"id": dst["id"], "name": dst["name"]},
                "realised_by": via and {"id": via[0]["id"], "name": via[0]["name"]},
                # A connection's own conditions (it inherits none).
                "conditions": self._conditions_view(i)["conditions"]}

    def _interfaces(self, position_id: str, end: str) -> list[dict]:
        """Live interfaces with ``position_id`` at their FROM end (outgoing) or TO end (incoming)."""
        return [self._interface_view(i) for i in self.s.inn(self.org, position_id, end)
                if i["label"] == "Interface" and not i.get("retired")]

    def connections(self, position_id: str) -> dict:
        self._get(position_id, "Position")
        return {"downstream": self._interfaces(position_id, "FROM"), "upstream": self._interfaces(position_id, "TO")}

    def create_group(self, name, member_ids, k=1, mode="active", standby="cold", start_probability=None,
                     dormancy=None) -> dict:
        """A redundancy group: positions doing the same job where k of them are enough
        (two pumps, either will do: k = 1). An active group with k = n says they look alike but
        every one is needed (the answer "No, both needed", kept so nobody is asked again): an RBD
        built from the tree wires those members as it would with no set (rbd_derive). mode 'standby': the others wait to take over
        (standby cold, warm or hot); start_probability: the chance a waiting one starts when
        switched in; dormancy: how fast a warm one ages while it waits (a share of the running
        rate, 0 to 1). A position is in one group at most."""
        members = [self._get(pid, "Position") for pid in dict.fromkeys(_list(member_ids, "positions"))]
        if len(members) < 2:
            raise Invalid("A redundancy group needs at least two positions.")
        try:
            k = int(k)
        except (TypeError, ValueError):
            raise Invalid("k (how many are needed) is a whole number.")
        if mode not in ("active", "standby") or standby not in ("cold", "warm", "hot"):
            raise Invalid("mode is active or standby; standby is cold, warm or hot.")
        _check_k(k, len(members), mode)
        for m in members:
            self._not_in_another_group(m)
        switching = self._standby_settings(start_probability, dormancy)
        gid = new_id()
        self._emit("group.created", {"id": gid, "name": _text(name, "group's name") or
                                     " / ".join(m["name"] for m in members), "k": k, "mode": mode,
                                     "standby": standby, "on": self.today()})
        for m in members:
            self._emit("group.member_added", {"group_id": gid, "position_id": m["id"]})
        if switching:
            self._emit("group.standby_set", {"group_id": gid, **switching})
        self._flow_group_created(gid)  # a design's set: each item built from it gets its copy
        return self.group(gid)

    def _not_in_another_group(self, position: dict, group_id: str | None = None) -> None:
        """A position stands in one redundancy group at most: two would wire it twice."""
        for g in self.s.out(self.org, position["id"], "IN_GROUP"):
            if g["label"] == "RedundancyGroup" and not g.get("retired") and g["id"] != group_id:
                raise Invalid(f"{position['name']} is already in the redundancy set {g['name']}: take it out of "
                              "that one first.")

    @staticmethod
    def _standby_settings(start_probability=None, dormancy=None, current: dict | None = None) -> dict:
        """The group.standby_set payload for the values given ('' clears one; None leaves it as it
        is), or {} when nothing changes."""
        current = current or {}
        out = {"start_probability": current.get("start_probability"), "dormancy": current.get("dormancy")}
        for key, value, what in (("start_probability", start_probability,
                                  "The chance a standby one starts when switched in"),
                                 ("dormancy", dormancy, "How fast a warm standby one ages while it waits")):
            if value is None:
                continue
            if value == "":
                out[key] = None
                continue
            try:
                x = float(value)
            except (TypeError, ValueError):
                raise Invalid(f"{what} is a number from 0 to 1 (0.98 for 98%).") from None
            low_ok = x > 0 if key == "start_probability" else x >= 0
            if not (low_ok and x <= 1) or x != x:
                span = "above 0 and at most" if key == "start_probability" else "from 0 to"
                raise Invalid(f"{what} is a number {span} 1 (0.98 for 98%).")
            out[key] = x
        changed = {k: v for k, v in out.items() if v != current.get(k)}
        return out if changed else {}

    def update_group(self, group_id: str, name=None, k=None, mode=None, standby=None, add=(), remove=(),
                     start_probability=None, dormancy=None) -> dict:
        g = self._get(group_id, "RedundancyGroup")
        if g.get("retired"):
            raise Invalid("That group was retired: restore it first.")
        add, remove = _list(add, "positions to add"), _list(remove, "positions to remove")
        try:
            new_k = int(k) if k is not None else g["k"]
        except (TypeError, ValueError):
            raise Invalid("k (how many are needed) is a whole number.")
        members = {m["id"] for m in self._members(group_id)}
        before = set(members)
        after = (members | set(add or [])) - set(remove or [])
        if len(after) < 2:
            raise Invalid("A redundancy group needs at least two positions: retire it instead.")
        _check_k(new_k, len(after), mode or g.get("mode") or "active")
        for pid in add or []:
            if pid not in members:
                self._not_in_another_group(self._get(pid, "Position"), group_id)
        switching = self._standby_settings(start_probability, dormancy, g)
        for pid in add or []:
            if pid not in members:
                self._emit("group.member_added", {"group_id": group_id, "position_id": pid})
                members.add(pid)
        for pid in remove or []:
            if pid in members:
                self._emit("group.member_removed", {"group_id": group_id, "position_id": pid})
                members.discard(pid)
        changes = {}
        if name is not None:
            changes["name"] = _text(name, "group's name", required=True)
        if mode is not None:
            if mode not in ("active", "standby"):
                raise Invalid("mode is active or standby.")
            changes["mode"] = mode
        if standby is not None:
            if standby not in ("cold", "warm", "hot"):
                raise Invalid("standby is cold, warm or hot.")
            changes["standby"] = standby
        if k is not None:
            changes["k"] = new_k
        added = [pid for pid in add or [] if pid not in before]
        removed = [pid for pid in remove or [] if pid in before]
        if changes or switching or added or removed:
            self._own_group_edit(g)  # an item's copy edited on the item stops following its design
        if changes:
            self._emit("group.updated", {"id": group_id, "changes": changes})
        if switching:
            self._emit("group.standby_set", {"group_id": group_id, **switching})
        self._flow_group_updated(group_id, changes, added, removed, switching)
        return self.group(group_id)

    def set_duty(self, group_id: str, position_id: str) -> dict:
        """Which member of a standby group is running now (the others wait)."""
        self._get(group_id, "RedundancyGroup")
        if position_id not in {m["id"] for m in self._members(group_id)}:
            raise Invalid("That position isn't in the group.")
        self._emit("duty.changed", {"group_id": group_id, "position_id": position_id,
                                    "on": self.today()})
        return self.group(group_id)

    def retire_group(self, group_id: str, reason="") -> None:
        g = self._get(group_id, "RedundancyGroup")
        if g.get("retired"):
            raise Invalid("That group was already retired.")
        self._own_group_edit(g)
        self._emit("group.retired", {"id": group_id, "on": self.today(), "reason": _text(reason, "reason")})
        self._flow_group_retired(group_id, True, _text(reason, "reason"))

    def restore_group(self, group_id: str) -> dict:
        """Bring a retired redundancy group back, with the members it had."""
        g = self._get(group_id, "RedundancyGroup")
        self._not_retired(g)
        gone = [m["name"] for m in self._members(group_id) if m.get("retired")]
        if gone:
            raise Invalid(f"{', '.join(gone[:3])} (in the group) {'is' if len(gone) == 1 else 'are'} retired: "
                          "restore them first, or take them out of the group after restoring it.")
        self._own_group_edit(g)
        self._emit("group.restored", {"id": group_id, "on": self.today()})
        self._flow_group_retired(group_id, False)
        return self.group(group_id)

    def _members(self, group_id: str) -> list[dict]:
        return [m for m in self.s.inn(self.org, group_id, "IN_GROUP") if m["label"] == "Position"]

    def group(self, group_id: str) -> dict:
        g = self._get(group_id, "RedundancyGroup")
        members = sorted(self._members(group_id), key=lambda m: m["name"].lower())
        return {"id": group_id, "name": g["name"], "k": g["k"], "n": len(members), "mode": g["mode"],
                "standby": g["standby"], "duty": g.get("duty"), "retired": bool(g.get("retired")),
                "start_probability": g.get("start_probability"), "dormancy": g.get("dormancy"),
                "members": [{"id": m["id"], "name": m["name"]} for m in members],
                **self._group_design_view(g)}

    def redundancy_inside(self, position_id: str) -> dict:
        """The Explorer's redundancy sets on a position (Nov 2026): the positions one level inside
        it, and the live redundancy groups among them (each with its members inside; a member
        elsewhere is listed under ``outside``). Building an RBD from the position wires each set
        as k of n, or as a standby block (rbd_derive)."""
        p = self._get(position_id, "Position")
        kids = sorted([c for c in self.s.inn(self.org, position_id, "PART_OF")
                       if c["label"] == "Position" and not c.get("retired")], key=lambda c: c["name"].lower())
        ids = {c["id"] for c in kids}
        sets, seen = [], set()
        for c in kids:
            for g in self.groups_of(c["id"]):
                if g["id"] in seen:
                    continue
                seen.add(g["id"])
                inside = [m for m in g["members"] if m["id"] in ids]
                sets.append({**g, "members": inside, "outside": [m for m in g["members"] if m["id"] not in ids]})
        in_set = {m["id"]: s_["id"] for s_ in sets for m in s_["members"]}
        return {"position": {"id": p["id"], "name": p["name"]},
                "children": [{"id": c["id"], "name": c["name"], "set_id": in_set.get(c["id"])} for c in kids],
                "sets": sets}

    def groups_of(self, position_id: str) -> list[dict]:
        return [self.group(g["id"]) for g in self.s.out(self.org, position_id, "IN_GROUP")
                if g["label"] == "RedundancyGroup" and not g.get("retired")]

    def impact(self, position_id: str) -> dict:
        """What depends on a position: everything downstream of it through its
        connections (nearest first: graph_query.downstream), and whether redundancy
        covers it (k of n still available)."""
        from backend.maintenance import graph_query

        start = self._get(position_id, "Position")
        downstream = graph_query.downstream(self, position_id)
        covered = []
        for g in self.groups_of(position_id):
            others = [m["name"] for m in g["members"] if m["id"] != position_id]
            if g["n"] - 1 >= g["k"]:
                covered.append(f"{g['name']}: {g['k']} of {g['n']} needed, so {', '.join(others)} can carry it")
        path = self._position_path(position_id)
        return {"position": {"id": position_id, "name": start["name"]}, "part_of": path,
                "downstream": downstream, "redundancy": covered,
                "summary": (f"If {start['name']} fails, " + (
                    "redundancy covers it: " + "; ".join(covered) if covered else
                    f"{len(downstream)} position{'s' if len(downstream) != 1 else ''} downstream lose their supply"
                    if downstream else "nothing downstream is connected to it") + ".")}
