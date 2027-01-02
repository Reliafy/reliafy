"""Maintenance: item classes, their tree, and manufacturers."""

from __future__ import annotations

from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _key, maker_keys
from backend.maintenance.core.errors import Invalid, NotFound
from backend.maintenance.core.helpers import _dicts, _list, _number, _text
from backend.maintenance.core.limits import (
    MAX_ALIASES, MAX_AMOUNT, MAX_CHOICE_OPTIONS, MAX_CLASS_ATTRIBUTES, MAX_CLASS_DEPTH, MAX_LIST,
    MAX_MANUFACTURERS, SHORT_TEXT,
)
from backend.maintenance.core import limits as _limits


class ItemClassOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: item classes, their tree, and manufacturers."""

    # ---- item classes: what kind of thing an item is (optional) ------------------------
    # A tree the workspace builds, imports (taxonomy.py) or starts from the starter
    # taxonomy: Rotating equipment › Pump › Centrifugal › End-suction. Each class may
    # have a code (for mapping to a standard the company holds), a level label of the
    # user's choosing and attributes ({name, unit, kind: number | text | choice}), which
    # its subclasses inherit and add to. A catalogue part (a make and model) or an item
    # is CLASSED_AS one; an item's effective class is its own, else its part's. Not a
    # position's class, which is the duty and pools life data.

    ATTRIBUTE_KINDS = ("number", "text", "choice")

    def _live_class(self, class_id) -> dict:
        node = self._get(str(class_id or ""), "ItemClass")
        if node.get("retired"):
            raise Invalid(f"The item class {node['name']} has been retired.")
        return node

    def _class_children(self, class_id: str | None) -> list[dict]:
        """The live classes directly inside one (None: the top level)."""
        if class_id is None:
            return [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired") and not self._parent(c["id"])]
        return [c for c in self.s.inn(self.org, class_id, "PART_OF") if c["label"] == "ItemClass" and not c.get("retired")]

    def _class_subtree(self, class_id: str) -> list[dict]:
        """A class and every live class inside it."""
        out, queue, seen = [], [self.s.node(self.org, class_id)], set()
        while queue:
            node = queue.pop()
            if node["id"] in seen:
                continue
            seen.add(node["id"])
            out.append(node)
            queue += self._class_children(node["id"])
        return out

    def _class_chain(self, class_id: str) -> list[dict]:
        """A class and the classes above it, top first."""
        return [self.s.node(self.org, a) for a in reversed(self._ancestor_ids(class_id))] + [
            self.s.node(self.org, class_id)]

    def _class_brief(self, node: dict | None) -> dict | None:
        if not node:
            return None
        path = [c["name"] for c in self._class_chain(node["id"])]
        return {"id": node["id"], "name": node["name"], "code": node.get("code", ""), "level": node.get("level", ""),
                "path": path, "display": " › ".join(path), "retired": bool(node.get("retired"))}

    def _attributes(self, value, what: str = "attributes") -> list[dict]:
        """A class's own attributes from a request: [{name, unit, kind, options}]. kind
        defaults to number with a unit, else text; a choice lists its options."""
        out, seen = [], set()
        for a in _dicts(value, what, MAX_CLASS_ATTRIBUTES):
            name = _text(a.get("name"), "attribute's name", required=True, max_len=60)
            if any(ch in name for ch in ";|[]()"):
                raise Invalid(f"An attribute's name can't contain ; | [ ] ( or ): {name!r}. Put the unit in unit.")
            if _key(name) in seen:
                raise Invalid(f"The attribute {name} is listed twice.")
            seen.add(_key(name))
            unit = _text(a.get("unit"), f"{name}'s unit", max_len=20)
            kind = a.get("kind") or ("number" if unit else "text")
            if kind not in self.ATTRIBUTE_KINDS:
                raise Invalid(f"An attribute's kind is one of {', '.join(self.ATTRIBUTE_KINDS)}.")
            options = []
            for o in _list(a.get("options"), f"{name}'s options", MAX_CHOICE_OPTIONS):
                text = _text(o, f"{name}'s option", max_len=100)
                if "|" in text or ";" in text:
                    raise Invalid(f"An option can't contain | or ;: {text!r}.")
                if text and _key(text) not in {_key(x) for x in options}:
                    options.append(text)
            if kind == "choice" and not options:
                raise Invalid(f"{name} is a choice: give its options.")
            if kind != "choice" and options:
                raise Invalid(f"Only a choice has options ({name} is {kind}).")
            out.append({"name": name, "unit": unit, "kind": kind, "options": options})
        return out

    def _effective_attributes(self, class_id: str) -> list[dict]:
        """A class's attributes with those it inherits, the top class's first; each
        says which class it comes from."""
        out = []
        for c in self._class_chain(class_id):
            out += [{**a, "from": {"id": c["id"], "name": c["name"]}} for a in c.get("attributes") or []]
        return out

    def _attribute_clash(self, names: set[str], parent_id: str | None, subtree: list[dict]) -> str | None:
        """The first attribute name (by key) a class would share with a class above it
        (from ``parent_id`` up) or inside it (``subtree``), or None."""
        above = self._effective_attributes(parent_id) if parent_id else []
        for a in above + [a for c in subtree for a in c.get("attributes") or []]:
            if _key(a["name"]) in names:
                return a["name"]
        return None

    def _sibling_named(self, parent_id: str | None, name: str, but: str | None = None) -> dict | None:
        return next((c for c in self._class_children(parent_id) if _key(c["name"]) == _key(name) and c["id"] != but),
                    None)

    @staticmethod
    def _class_name_text(name) -> str:
        name = _text(name, "item class's name", required=True)
        if ">" in name or "›" in name:
            raise Invalid("An item class's name can't contain > or › (they separate the levels of a path).")
        return name

    def _height(self, class_id: str) -> int:
        """How many levels a class's subtree has (1: no classes inside it)."""
        kids = self._class_children(class_id)
        return 1 + max((self._height(k["id"]) for k in kids), default=0)

    def create_item_class(self, name, parent_id=None, code="", level="", description="", attributes=None,
                          source="") -> dict:
        """An item class: a kind of thing (Pump), inside another (parent_id: Rotating
        equipment) or at the top. code: the user's own code for it (to map to a
        standard they hold); level: their name for its level (class, type, subunit).
        attributes: its own, added to those it inherits."""
        name = self._class_name_text(name)
        parent = self._live_class(parent_id) if parent_id else None
        if parent and len(self._ancestor_ids(parent["id"])) + 2 > MAX_CLASS_DEPTH:
            raise Invalid(f"Item classes go at most {MAX_CLASS_DEPTH} levels deep.")
        if self._sibling_named(parent and parent["id"], name):
            raise Invalid(f"There's already an item class called {name} there.")
        attrs = self._attributes(attributes)
        clash = self._attribute_clash({_key(a["name"]) for a in attrs}, parent and parent["id"], [])
        if clash:
            raise Invalid(f"{clash} is already an attribute of a class above it: it's inherited.")
        self._quota("ItemClass", _limits.MAX_ITEM_CLASSES, what="item classes")
        cid = new_id()
        self._emit("item_class.created", {
            "id": cid, "name": name, "parent_id": parent and parent["id"], "code": _text(code, "code"),
            "level": _text(level, "level", max_len=60), "description": _text(description, "description"),
            "attributes": attrs, "on": self.today()} | ({"source": _text(source, "source")} if source else {}))
        return self.item_class(cid)

    def update_item_class(self, class_id: str, name=None, code=None, level=None, description=None,
                          parent_id=..., attributes=None) -> dict:
        """Rename an item class, change its code, level or description, replace its own
        attributes, or move it (parent_id; None: to the top level), never inside itself."""
        node = self._live_class(class_id)
        changes = {}
        if name is not None:
            changes["name"] = self._class_name_text(name)
        for key, value, limit in (("code", code, SHORT_TEXT), ("level", level, 60), ("description", description, None)):
            if value is not None:
                changes[key] = _text(value, key, max_len=limit)
        parent = self._parent(class_id)
        parent_now = parent and parent["id"]
        if parent_id is not ...:
            target = self._live_class(parent_id)["id"] if parent_id else None
            if target and (target == class_id or class_id in self._ancestor_ids(target)):
                raise Invalid("An item class can't sit inside itself.")
            if target != parent_now:
                depth = (len(self._ancestor_ids(target)) + 1 if target else 0) + self._height(class_id)
                if depth > MAX_CLASS_DEPTH:
                    raise Invalid(f"Item classes go at most {MAX_CLASS_DEPTH} levels deep.")
                changes["parent_id"] = target
                parent_now = target
        if self._sibling_named(parent_now, changes.get("name", node["name"]), but=class_id):
            raise Invalid(f"There's already an item class called {changes.get('name', node['name'])} there.")
        attrs = self._attributes(attributes) if attributes is not None else node.get("attributes") or []
        if attributes is not None or "parent_id" in changes:
            subtree = [c for c in self._class_subtree(class_id) if c["id"] != class_id]
            names = {_key(a["name"]) for c in ([{"attributes": attrs}] + subtree) for a in c["attributes"] or []}
            clash = self._attribute_clash(names, parent_now, [])
            clash = clash or self._attribute_clash({_key(a["name"]) for a in attrs}, None, subtree)
            if clash:
                raise Invalid(f"{clash} would be an attribute twice on the way down: once on a class above or "
                              "inside this one. Keep it on one of them.")
            if attributes is not None:
                changes["attributes"] = attrs
        changes = {k: v for k, v in changes.items() if k == "parent_id" or v != node.get(k, "")}
        if changes:
            self._emit("item_class.updated", {"id": class_id, "changes": changes, "on": self.today()})
        return self.item_class(class_id)

    def set_item_class_attributes(self, class_id: str, attributes) -> dict:
        """Replace an item class's own attributes (the inherited ones stay its parents').
        Values items already have for an attribute taken off stay on them, shown apart."""
        return self.update_item_class(class_id, attributes=attributes if attributes is not None else [])

    def _classed(self, class_id: str) -> list[dict]:
        """The items and parts given this class directly."""
        return [x for x in self.s.inn(self.org, class_id, "CLASSED_AS") if x["label"] in ("Item", "Part")]

    def retire_item_class(self, class_id: str, reason="") -> None:
        """Take an item class out of use (it stays in the history). Nothing may be in
        it: move or retire the classes inside it, and reassign its items and parts."""
        node = self._live_class(class_id)
        if self._class_children(class_id):
            raise Invalid("Item classes inside it are still in use. Retire or move them first.")
        used = self._classed(class_id)
        if used:
            items = sum(1 for x in used if x["label"] == "Item")
            raise Invalid(f"{node['name']} is still the class of {items} item(s) and {len(used) - items} part(s). "
                          "Give them another class (or none) first.")
        self._emit("item_class.retired", {"id": class_id, "on": self.today(), "reason": _text(reason, "reason")})

    def restore_item_class(self, class_id: str) -> dict:
        """Bring a retired item class back into the tree (its parent must be in use, and
        no class of its name may be there now)."""
        node = self._get(class_id, "ItemClass")
        self._not_retired(node)
        parent = self._parent(class_id)
        if parent and parent.get("retired"):
            raise Invalid(f"{parent['name']} (the class it sits inside) is retired: restore that first.")
        if self._sibling_named(parent and parent["id"], node["name"], but=class_id):
            raise Invalid(f"There's already an item class called {node['name']} there: rename that one first.")
        self._emit("item_class.restored", {"id": class_id, "on": self.today()})
        return self.item_class(class_id)

    def _classable(self, target_id) -> dict:
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in ("Item", "Part"):
            raise NotFound(target_id)
        return node

    def _view(self, node: dict) -> dict:
        return self.item(node["id"]) if node["label"] == "Item" else self.part(node["id"])

    def assign_item_class(self, target_id: str, item_class_id=None) -> dict:
        """Give an item, or a catalogue part (and so the items made from it), an item
        class; None takes it away (an item then takes its part's)."""
        node = self._classable(target_id)
        cid = self._live_class(item_class_id)["id"] if item_class_id else None
        now = self.s.out(self.org, node["id"], "CLASSED_AS")
        if (now[0]["id"] if now else None) != cid:
            self._emit("item_class.assigned", {"target_id": node["id"], "item_class_id": cid})
        return self._view(node)

    def _item_part(self, item_id: str) -> dict | None:
        found = self.s.out(self.org, item_id, "OF_PART")
        return found[0] if found else None

    def set_item_part(self, item_id: str, part_id=None) -> dict:
        """Say which catalogue part (make and model) an item is; None unlinks it."""
        self._get(item_id, "Item")
        pid = self._live_part(part_id)["id"] if part_id else None
        if ((self._item_part(item_id) or {}).get("id")) != pid:
            self._emit("item.part_set", {"target_id": item_id, "part_id": pid})
        return self.item(item_id)

    def _effective_class(self, node: dict) -> tuple[dict | None, str | None]:
        """An item's (or part's) item class and where it comes from: "item" (its own),
        "part" (its part's), or (None, None)."""
        own = self.s.out(self.org, node["id"], "CLASSED_AS")
        if own:
            return own[0], "item" if node["label"] == "Item" else "part"
        if node["label"] == "Item":
            part = self._item_part(node["id"])
            got = part and self.s.out(self.org, part["id"], "CLASSED_AS")
            if got:
                return got[0], "part"
        return None, None

    def _attribute_value(self, attr: dict, value):
        """An attribute's value from a request: a number (in the attribute's unit:
        15, "15" or "15 kW" for kW), text, or one of a choice's options."""
        name = attr["name"]
        if attr["kind"] == "text":
            return _text(value, name, max_len=200)
        if attr["kind"] == "choice":
            found = next((o for o in attr["options"] if _key(o) == _key(value)), None)
            if found is None:
                raise Invalid(f"{name} is one of: {', '.join(attr['options'])}.")
            return found
        if isinstance(value, bool):
            raise Invalid(f"{name} is a number.")
        if isinstance(value, str):
            import re

            got = re.fullmatch(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(.*?)\s*", value)
            if not got:
                raise Invalid(f"{name} is a number{' in ' + attr['unit'] if attr['unit'] else ''}; got {value[:40]!r}.")
            value, unit = got.group(1), got.group(2)
            if unit and unit.replace(" ", "").lower() != attr["unit"].replace(" ", "").lower():
                raise Invalid(f"{name} is in {attr['unit']}: convert {unit!r} to {attr['unit']} first."
                              if attr["unit"] else f"{name} has no unit: give just the number.")
        return _number(value, name, -MAX_AMOUNT, MAX_AMOUNT)

    def set_item_attributes(self, item_id: str, values) -> dict:
        """Fill in an item's attributes ({name: value}), checked against its effective
        class's (its own class, else its part's): numbers in the attribute's unit, a
        choice one of its options. "" or None clears one; the others are kept."""
        item = self._get(item_id, "Item")
        if not isinstance(values, dict):
            raise Invalid("The attribute values are name: value pairs.")
        if len(values) > MAX_LIST:
            raise Invalid(f"At most {MAX_LIST} attribute values at a time.")
        cls, _ = self._effective_class(item)
        if cls is None:
            raise Invalid(f"{item['name']} has no item class, so no attributes to fill in. Give it a class (or "
                          "its part one) first.")
        attrs = {_key(a["name"]): a for a in self._effective_attributes(cls["id"])}
        now = dict(item.get("attributes") or {})
        for key, value in values.items():
            attr = attrs.get(_key(key))
            if attr is None:
                raise Invalid(f"{cls['name']} has no attribute {str(key)[:60]!r}. Its attributes: "
                              f"{', '.join(a['name'] for a in attrs.values()) or 'none yet'}.")
            if value is None or (isinstance(value, str) and not value.strip()):
                now.pop(attr["name"], None)
            else:
                now[attr["name"]] = self._attribute_value(attr, value)
        if now != (item.get("attributes") or {}):
            self._emit("item.updated", {"id": item_id, "changes": {"attributes": now}, "on": self.today()})
        return self.item(item_id)

    def _item_class_view(self, node: dict) -> dict:
        """An item's class (with via: its own or its part's) and its attribute values:
        one row per attribute of the class, and other_attributes for values kept from
        before (an attribute since taken off, or another class's)."""
        cls, via = self._effective_class(node)
        values = dict(node.get("attributes") or {})
        rows = []
        if cls:
            for a in self._effective_attributes(cls["id"]):
                rows.append({**a, "value": values.pop(a["name"], None)})
        return {"item_class": cls and {**self._class_brief(cls), "via": via}, "attributes": rows,
                "other_attributes": values}

    # ---- the item class tree: reading --------------------------------------------------

    def _class_counts(self) -> tuple[dict, dict]:
        """How many items (by their effective class) and parts each class has directly."""
        items: dict[str, int] = {}
        parts: dict[str, int] = {}
        for item in self.s.nodes(self.org, "Item"):
            cls, _ = self._effective_class(item)
            if cls:
                items[cls["id"]] = items.get(cls["id"], 0) + 1
        for pt in self.s.nodes(self.org, "Part"):
            cls, _ = self._effective_class(pt)
            if cls:
                parts[cls["id"]] = parts.get(cls["id"], 0) + 1
        return items, parts

    def item_class_tree(self) -> dict:
        """Every live item class as a tree, each with its own attributes and how many
        items and parts are in it (items, parts) and in it or a class inside it (all_)."""
        items, parts = self._class_counts()
        live = [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired")]
        children: dict[str | None, list] = {}
        for c in live:
            parent = self._parent(c["id"])
            children.setdefault(parent["id"] if parent else None, []).append(c)

        def build(c):
            kids = [build(k) for k in sorted(children.get(c["id"], []), key=lambda k: k["name"].lower())]
            here_i, here_p = items.get(c["id"], 0), parts.get(c["id"], 0)
            return {"id": c["id"], "name": c["name"], "code": c.get("code", ""), "level": c.get("level", ""),
                    "description": c.get("description", ""), "source": c.get("source", ""),
                    "attributes": c.get("attributes") or [], "items": here_i, "parts": here_p,
                    "all_items": here_i + sum(k["all_items"] for k in kids),
                    "all_parts": here_p + sum(k["all_parts"] for k in kids), "children": kids}

        tree = [build(c) for c in sorted(children.get(None, []), key=lambda c: c["name"].lower())]
        n_items = len(self.s.nodes(self.org, "Item"))
        return {"tree": tree, "counts": {"classes": len(live), "items": n_items,
                                         "items_classified": sum(items.values()),
                                         "parts": self.s.count(self.org, "Part"),
                                         "parts_classified": sum(parts.values())}}

    def item_classes(self) -> list[dict]:
        """Every live item class, flat, by its path (for pickers)."""
        live = [c for c in self.s.nodes(self.org, "ItemClass") if not c.get("retired")]
        return sorted((self._class_brief(c) for c in live), key=lambda b: [x.lower() for x in b["path"]])

    def item_class(self, class_id: str) -> dict:
        """One item class: its path, code, level, description, the classes inside it,
        its attributes (inherited first, each with the class it's from; own_attributes:
        just its own), and the items and parts in it or a class inside it."""
        node = self._get(class_id, "ItemClass")
        ids = {c["id"] for c in self._class_subtree(class_id)}
        found = self.items(item_class_id=class_id) if not node.get("retired") else []
        parts = [pt for pt in self.s.nodes(self.org, "Part") if (self._effective_class(pt)[0] or {}).get("id") in ids]
        return {
            **self._class_brief(node), "description": node.get("description", ""), "source": node.get("source", ""),
            "created": node.get("created"),
            "parent": self._class_brief(self._parent(class_id)),
            "children": [self._class_brief(c) for c in sorted(self._class_children(class_id),
                                                              key=lambda c: c["name"].lower())],
            "attributes": self._effective_attributes(class_id), "own_attributes": node.get("attributes") or [],
            "counts": {"items": len(found), "parts": len(parts)},
            "items": found[:_limits.MAX_LOCATION_POSITIONS],
            "parts": [self._part_brief(pt) for pt in sorted(parts, key=lambda pt: pt["part_number"].lower())
                      ][:_limits.MAX_LOCATION_POSITIONS],
        }

    # ---- manufacturers: a register of makers and the names they go by ------------------

    def _maker(self, manufacturer_id) -> dict:
        node = self._get(str(manufacturer_id or ""), "Manufacturer")
        if node.get("merged_into"):
            raise Invalid(f"{node['name']} was merged into another manufacturer; use that one.")
        if node.get("retired"):
            raise Invalid(f"{node['name']} has been retired from the register: restore it first.")
        return node

    def _makers(self) -> list[dict]:
        return [mk for mk in self.s.nodes(self.org, "Manufacturer")
                if not mk.get("merged_into") and not mk.get("retired")]

    def retire_manufacturer(self, manufacturer_id: str, reason="") -> dict:
        """Take a manufacturer out of the register (kept in the history). Nothing may be
        linked to it: items and parts link to another maker (or 'none') first, or the
        entry is merged into another."""
        node = self._maker(manufacturer_id)
        linked = [x for x in self.s.inn(self.org, node["id"], "MADE_BY") if x["label"] in ("Item", "Part")]
        if linked:
            items = sum(1 for x in linked if x["label"] == "Item")
            raise Invalid(f"{items} item(s) and {len(linked) - items} part(s) are linked to {node['name']}: link them "
                          "to another maker first (maintenance manufacturers.link; 'none' unlinks), or merge "
                          "this entry into another.")
        self._emit("manufacturer.retired", {"id": node["id"], "on": self.today(), "reason": _text(reason, "reason")})
        return {"retired": node["id"]}

    def restore_manufacturer(self, manufacturer_id: str) -> dict:
        node = self._get(str(manufacturer_id or ""), "Manufacturer")
        if node.get("merged_into"):
            raise Invalid(f"{node['name']} was merged into another manufacturer: it can't come back on its own.")
        self._not_retired(node)
        self._maker_names(node["name"], node.get("aliases") or [], but=node["id"])  # no clash since
        self._emit("manufacturer.restored", {"id": node["id"], "on": self.today()})
        return self.manufacturer(node["id"])

    def _maker_names(self, name, aliases, but: str | None = None) -> tuple[str, list[str]]:
        """A manufacturer's name and aliases from a request, checked: each names no
        other manufacturer (case, accents and punctuation aside)."""
        name = _text(name, "manufacturer's name", required=True)
        own, out = {maker_keys(name)[0]}, []
        for alias in _list(aliases, "aliases", MAX_ALIASES):
            alias = _text(alias, "alias")
            key = maker_keys(alias)[0]
            if alias and key and key not in own:
                own.add(key)
                out.append(alias)
        if len(out) > MAX_ALIASES:
            raise Invalid(f"At most {MAX_ALIASES} aliases on one manufacturer.")
        for mk in self._makers():
            if mk["id"] == but:
                continue
            for text in [mk["name"], *mk.get("aliases", [])]:
                if maker_keys(text)[0] in own:
                    raise Invalid(f"{text} is already in the register" + (
                        "." if _key(text) == _key(mk["name"]) else f", as a name for {mk['name']}.")
                        + " Add the alias there, or merge the two.")
        return name, out

    def create_manufacturer(self, name, aliases=()) -> dict:
        """A manufacturer in the register, with the other names it goes by ("K.S.B.",
        "KSB SE & Co. KGaA"): free text on items and parts is matched against them."""
        name, aliases = self._maker_names(name, aliases)
        self._quota("Manufacturer", MAX_MANUFACTURERS)
        mid = new_id()
        self._emit("manufacturer.created", {"id": mid, "name": name, "aliases": aliases, "on": self.today()})
        return self.manufacturer(mid)

    def update_manufacturer(self, manufacturer_id: str, name=None, add_aliases=(), remove_aliases=()) -> dict:
        """Rename a manufacturer, or add or take off aliases."""
        node = self._maker(manufacturer_id)
        drop = {maker_keys(a)[0] for a in _list(remove_aliases, "aliases to remove")}
        kept = [a for a in node.get("aliases") or [] if maker_keys(a)[0] not in drop]
        new_name, aliases = self._maker_names(node["name"] if name is None else name,
                                              kept + _list(add_aliases, "aliases to add"), but=node["id"])
        changes = {k: v for k, v in (("name", new_name), ("aliases", aliases)) if v != node.get(k)}
        if changes:
            self._emit("manufacturer.updated", {"id": node["id"], "changes": changes, "on": self.today()})
        return self.manufacturer(node["id"])

    def merge_manufacturers(self, manufacturer_id: str, into_id: str) -> dict:
        """Fold one manufacturer into another (two entries for the same maker): its links
        move across, and its name and aliases become the other's aliases."""
        old, into = self._maker(manufacturer_id), self._maker(into_id)
        if old["id"] == into["id"]:
            raise Invalid("Pick two different manufacturers.")
        keys, aliases = {maker_keys(into["name"])[0]}, []
        for alias in [*(into.get("aliases") or []), old["name"], *(old.get("aliases") or [])]:
            if maker_keys(alias)[0] not in keys:
                keys.add(maker_keys(alias)[0])
                aliases.append(alias)
        if len(aliases) > MAX_ALIASES:
            raise Invalid(f"Together they'd have more than {MAX_ALIASES} aliases. Take some off first.")
        self._emit("manufacturer.merged", {"id": old["id"], "into_id": into["id"], "aliases": aliases,
                                           "on": self.today()})
        return self.manufacturer(into["id"])

    def _maker_brief(self, node: dict | None) -> dict | None:
        return node and {"id": node["id"], "name": node["name"], "aliases": node.get("aliases") or []}

    def match_manufacturer(self, text) -> dict:
        """The register entry a manufacturer named in free text is, if any: by its name
        or an alias, case, accents, punctuation and spacing aside ("K.S.B." is KSB), or
        else without a trailing company form ("KSB AG"). how: name, alias or
        company_form. candidates: near misses (or several equally good) to choose from."""
        text = _text(text, "manufacturer", required=True)
        full, short = maker_keys(text)
        exact, loose, near = None, [], []
        for mk in self._makers():
            names = [mk["name"], *(mk.get("aliases") or [])]
            keys = [maker_keys(n) for n in names]
            hit = next((i for i, k in enumerate(keys) if k[0] == full), None)
            if hit is not None:
                exact = (mk, "name" if hit == 0 else "alias")
                break
            if short and any(k[1] == short for k in keys):
                loose.append(mk)
            elif len(short) >= 3 and any(k[1] and (k[1].startswith(short) or short.startswith(k[1]))
                                         for k in keys if len(k[1]) >= 3):
                near.append(mk)
        if exact:
            return {"text": text, "match": self._maker_brief(exact[0]), "how": exact[1], "candidates": []}
        if len(loose) == 1:
            return {"text": text, "match": self._maker_brief(loose[0]), "how": "company_form", "candidates": []}
        candidates = sorted(loose + near, key=lambda mk: mk["name"].lower())[:10]
        return {"text": text, "match": None, "how": None, "candidates": [self._maker_brief(mk) for mk in candidates]}

    def _made_by(self, node: dict) -> tuple[dict | None, str | None]:
        """An item's (or part's) register entry and where it comes from: "item" (its
        own link), "part" (its part's), or (None, None)."""
        own = self.s.out(self.org, node["id"], "MADE_BY")
        if own:
            return own[0], "item" if node["label"] == "Item" else "part"
        if node["label"] == "Item":
            part = self._item_part(node["id"])
            got = part and self.s.out(self.org, part["id"], "MADE_BY")
            if got:
                return got[0], "part"
        return None, None

    def link_manufacturer(self, target_id: str, manufacturer_id=None) -> dict:
        """Link an item or a part to its manufacturer in the register (None unlinks it).
        Its free-text manufacturer stays; if it had none, it takes the register's name."""
        node = self._classable(target_id)
        mid = self._maker(manufacturer_id)["id"] if manufacturer_id else None
        now = self.s.out(self.org, node["id"], "MADE_BY")
        if (now[0]["id"] if now else None) != mid:
            self._emit("manufacturer.linked", {"target_id": node["id"], "manufacturer_id": mid})
        if mid and not (node.get("manufacturer") or "").strip():
            name = self.s.node(self.org, mid)["name"]
            self._emit(f"{node['label'].lower()}.updated", {"id": node["id"], "changes": {"manufacturer": name}}
                       | ({"on": self.today()} if node["label"] == "Item" else {}))
        return self._view(node)

    def link_manufacturers_by_name(self, dry_run: bool = True) -> dict:
        """Link every item and part with a manufacturer typed in and no link of its own
        to the register entry that text matches (match_manufacturer: by name or alias,
        or one entry without a company form). dry_run: only say what would be linked.
        unmatched: the texts no entry matches, most used first (to add, or to alias)."""
        links, unmatched, cache = [], {}, {}
        for node in sorted(self.s.nodes(self.org, "Item") + self.s.nodes(self.org, "Part"),
                           key=lambda n: (n["label"], n["name"].lower())):
            text = (node.get("manufacturer") or "").strip()
            if not text or self.s.out(self.org, node["id"], "MADE_BY"):
                continue
            if text not in cache:
                cache[text] = self.match_manufacturer(text)
            found = cache[text]
            if found["match"]:
                links.append({"target": {"id": node["id"], "kind": node["label"].lower(), "name": node["name"]},
                              "text": text, "manufacturer": {"id": found["match"]["id"],
                                                             "name": found["match"]["name"]}, "how": found["how"]})
            else:
                unmatched[text] = unmatched.get(text, 0) + 1
        if not dry_run:
            for link in links:
                self._emit("manufacturer.linked", {"target_id": link["target"]["id"],
                                                   "manufacturer_id": link["manufacturer"]["id"]})
        return {"dry_run": dry_run, "links": links,
                "unmatched": [{"text": t, "count": n} for t, n in sorted(unmatched.items(), key=lambda x: (-x[1], x[0]))]}

    def manufacturers(self) -> list[dict]:
        """The register: each manufacturer with its aliases and how many items and parts
        are linked to it (items: their own link or their part's)."""
        items: dict[str, int] = {}
        for item in self.s.nodes(self.org, "Item"):
            mk, _ = self._made_by(item)
            if mk:
                items[mk["id"]] = items.get(mk["id"], 0) + 1
        out = []
        for mk in sorted(self._makers(), key=lambda mk: mk["name"].lower()):
            parts = sum(1 for x in self.s.inn(self.org, mk["id"], "MADE_BY") if x["label"] == "Part")
            out.append({**self._maker_brief(mk), "items": items.get(mk["id"], 0), "parts": parts})
        return out

    def manufacturer(self, manufacturer_id: str) -> dict:
        """A manufacturer: its aliases, and the items and parts linked to it (items: their
        own link or their part's). A merged one says what it was merged into."""
        node = self._get(manufacturer_id, "Manufacturer")
        into = node.get("merged_into") and self.s.node(self.org, node["merged_into"])
        parts = [x for x in self.s.inn(self.org, manufacturer_id, "MADE_BY") if x["label"] == "Part"]
        found = self.items(manufacturer_id=manufacturer_id) if not into else []
        return {**self._maker_brief(node), "created": node.get("created"), "retired": bool(node.get("retired")),
                "merged_into": into and {"id": into["id"], "name": into["name"]},
                "counts": {"items": len(found), "parts": len(parts)},
                "items": found[:_limits.MAX_LOCATION_POSITIONS],
                "parts": [self._part_brief(pt) for pt in sorted(parts, key=lambda pt: pt["part_number"].lower())
                          ][:_limits.MAX_LOCATION_POSITIONS]}
