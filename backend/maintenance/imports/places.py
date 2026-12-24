"""Finding the position (or item) a row is about, among those already here and those the
sheet has made so far: by the id another system knows it by, by its path, or by its tag.
"""

from __future__ import annotations

from backend.maintenance.core.errors import Invalid
from backend.maintenance.imports.cells import fold, split_path, squash


class Places:
    """The workspace's positions, read once. Those retired, and a product's design, aren't
    places anything happened at."""

    def __init__(self, m):
        self.m = m
        designs = m._design_ids()
        self.nodes = {p["id"]: p for p in m.s.nodes(m.org, "Position")
                      if not p.get("retired") and p["id"] not in designs}
        parents = dict(m.s.pairs(m.org, "PART_OF"))
        self.above = {pid: parents.get(pid) for pid in self.nodes}
        self.kids: dict[tuple[str | None, str], list[str]] = {}
        self.by_external: dict[str, str] = {}
        self.by_tag: dict[str, list[str]] = {}
        for pid, p in self.nodes.items():
            self.kids.setdefault((self.above[pid], fold(p["name"])), []).append(pid)
            if p.get("external_id"):
                self.by_external.setdefault(fold(p["external_id"]), pid)
            if p.get("tag"):
                self.by_tag.setdefault(fold(p["tag"]), []).append(pid)

    def add(self, node: dict, parent_id: str | None) -> None:
        pid = node["id"]
        self.nodes[pid], self.above[pid] = node, parent_id
        self.kids.setdefault((parent_id, fold(node["name"])), []).append(pid)
        if node.get("external_id"):
            self.by_external[fold(node["external_id"])] = pid

    def drop(self, pid: str) -> None:
        """Take back one made in a row that didn't go through."""
        node = self.nodes.pop(pid)
        kin = self.kids[(self.above.pop(pid), fold(node["name"]))]
        kin.remove(pid)
        if self.by_external.get(fold(node.get("external_id"))) == pid:
            del self.by_external[fold(node["external_id"])]

    def called(self, pid: str, external_id: str) -> None:
        self.nodes[pid] = {**self.nodes[pid], "external_id": external_id}
        self.by_external[fold(external_id)] = pid

    def inside(self, parent_id: str | None, name: str) -> list[str]:
        """The positions of that name inside a position, or inside the item fitted there (an
        engine's own positions): None is the top level."""
        found = self.kids.get((parent_id, fold(name))) or []
        if found or parent_id is None:
            return found
        fitted = self.m.current_fitment(parent_id)
        for item in self.m.s.inn(self.m.org, fitted["id"], "IN") if fitted else []:
            found = found + (self.kids.get((item["id"], fold(name))) or [])
        return found

    def walk(self, levels: list[str], external_id: str = "") -> tuple[str | None, int]:
        """The deepest position on a path that exists, and how many of its levels do.
        ``external_id``: the last level's: one of that name with another ID isn't it (thirty
        positions may all be called Centrifugal pump)."""
        at = None
        for depth, name in enumerate(levels):
            found = self.inside(at, name)
            if external_id and depth == len(levels) - 1:
                found = [pid for pid in found if fold(self.nodes[pid].get("external_id")) in ("", fold(external_id))]
            if not found:
                return at, depth
            at = found[0]
        return at, len(levels)

    def tagged(self, text: str) -> str | None:
        """The one position with that tag (None: none, or several)."""
        found = self.by_tag.get(fold(text)) or []
        return found[0] if len(found) == 1 else None

    def find(self, text: str) -> str:
        """The position a cell names, by its external id, its path or its tag. ValueError
        when there's none, or two."""
        shown = squash(text)
        if fold(text) in self.by_external:
            return self.by_external[fold(text)]
        levels = split_path(text)
        at: list[str | None] = [None]
        for name in levels:
            at = [pid for parent in at for pid in self.inside(parent, name)]
        found = [pid for pid in at if pid] if levels else []
        if not found:
            found = self.by_tag.get(fold(text)) or []
        if len(found) == 1:
            return found[0]
        if found:
            raise ValueError(f"'{shown[:120]}' is {len(found)} positions here. Give one of them its own ID or tag, "
                             "and use that.")
        raise ValueError(f"There's no position '{shown[:120]}' here (looked for as an ID, a path and a tag). Bring "
                         "the asset tree in first, or correct the sheet.")


class Items:
    """The workspace's items by the id another system knows them by, and by serial number."""

    def __init__(self, m):
        self.by_external: dict[str, str] = {}
        self.by_serial: dict[str, list[str]] = {}
        for i in m.s.nodes(m.org, "Item"):
            if i.get("retired"):
                continue
            if i.get("external_id"):
                self.by_external[fold(i["external_id"])] = i["id"]
            if i.get("serial"):
                self.by_serial.setdefault(fold(i["serial"]), []).append(i["id"])

    def find(self, text: str) -> str | None:
        """The item with that ID, or the one with that serial number (None: none, or several)."""
        found = self.by_external.get(fold(text))
        alike = self.by_serial.get(fold(text)) or []
        return found or (alike[0] if len(alike) == 1 else None)

    def add(self, item_id: str, serial: str = "") -> None:
        if serial:
            self.by_serial.setdefault(fold(serial), []).append(item_id)


def adopt(r, node: dict, external_id: str, known: dict[str, str], what: str) -> bool:
    """Put an id on something already here, found another way. True when it did; Invalid when
    that thing, or that id, is someone else's."""
    if not external_id or fold(node.get("external_id")) == fold(external_id):
        return False
    if node.get("external_id"):
        raise Invalid(f"{node['name']} is already here with the {what} ID {node['external_id']}, not {external_id}.")
    if known.get(fold(external_id), node["id"]) != node["id"]:
        raise Invalid(f"The {what} ID {external_id} already belongs to another {what}.")
    r._emit("external_id.set", {"id": node["id"], "external_id": external_id, "on": r.today()})
    return True
