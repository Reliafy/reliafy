"""Finding the position, item or location a row is about, among those already here and those the
sheet has made so far: by the id another system knows it by, by its path, or by its tag.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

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


class Locations:
    """The workspace's locations (sites, buildings, stores), by path and by name."""

    def __init__(self, m):
        self.kids: dict[tuple[str | None, str], str] = {}
        self.named: dict[str, list[str]] = {}
        above = dict(m.s.pairs(m.org, "PART_OF"))
        for loc in m.s.nodes(m.org, "Location"):
            if not loc.get("retired") and not m._location_realm(loc):
                self.add(loc["id"], loc["name"], above.get(loc["id"]))

    def add(self, location_id: str, name: str, parent_id: str | None) -> None:
        self.kids.setdefault((parent_id, fold(name)), location_id)
        self.named.setdefault(fold(name), []).append(location_id)

    def find(self, text: str) -> str:
        """The location a cell names. ValueError when there's none, or two."""
        levels, shown = split_path(text), squash(text)[:120]
        if len(levels) == 1:
            alike = self.named.get(fold(levels[0])) or []
            if len(alike) > 1:
                raise ValueError(f"There are {len(alike)} locations called {shown} here: give its path (Site > Building).")
            if alike:
                return alike[0]
        at: str | None = None
        for name in levels:
            at = self.kids.get((at, fold(name)))
            if at is None:
                break
        if at is None:
            raise ValueError(f"There's no location '{shown}' here. Add it first, or correct the sheet.")
        return at


@dataclass(frozen=True)
class On:
    """What a row's work is on: a position, else an item that isn't fitted, else a location. ``item_id``: the item
    it names, if it does."""
    kind: str
    id: str
    item_id: str | None = None

    @property
    def position_id(self) -> str | None:
        return self.id if self.kind == "position" else None

    @property
    def ref(self) -> dict:
        """As an event names it."""
        return {"position_id": self.id} if self.kind == "position" else {"subject": {"kind": self.kind, "id": self.id}}


class Where:
    """What each row of a work order sheet is on. Each cell is looked for once: thousands of rows may be on one pump."""

    def __init__(self, r, heading: Callable[[str], str], said):
        self.r, self.heading, self.said = r, heading, said
        self.places, self.items = Places(r), Items(r)
        self._found: dict[tuple[str, str], tuple[str, str]] = {}

    @cached_property
    def locations(self) -> Locations:
        return Locations(self.r)

    def find(self, row, there: Callable[[dict], bool]) -> On | None:
        """What ``row`` (its position, item and place) is on; None when that isn't here (said). ``there``: whether a
        fitment is the one that counts for it, to find where a row's item was."""
        item_id = self.items.find(row.item) if row.item else None
        if row.position:
            pid = self._named(row, "position", self.places.find)
            return On("position", pid, item_id) if pid else None
        if row.item:
            if item_id is None:
                self.said.add(row.n, self.heading("item"),
                              f"There's no item '{row.item[:120]}' here (looked for as an ID and a serial number). Bring the "
                              "items in first, or give the position.")
                return None
            fitted = next((f for f in self.r._fitments_of(item_id) if there(f)), None)
            return On("position", self.r.s.out(self.r.org, fitted["id"], "AT")[0]["id"], item_id) if fitted else \
                On("item", item_id, item_id)
        lid = self._named(row, "place", lambda text: self.locations.find(text))
        return On("location", lid) if lid else None

    def _named(self, row, field: str, find: Callable[[str], str]) -> str:
        text = getattr(row, field)
        if (field, text) not in self._found:
            try:
                self._found[field, text] = find(text), ""
            except ValueError as err:
                self._found[field, text] = "", str(err)
        found, why = self._found[field, text]
        if why:
            self.said.add(row.n, self.heading(field), why)
        return found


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
