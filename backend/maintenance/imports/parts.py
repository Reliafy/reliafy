"""The parts sheet: the catalogue, and what's on the shelf.

One row is a part, or a part in one store: a part kept in three stores is on three rows, the same
but for the store, its quantity and its reorder point. A row can also say which position the part
is a spare for, and whether it's a critical one: it goes on that position's parts list.

A part is found again by its ID in the other system, else by its part number and maker. What's here
already is left as it is: a part's details, and the stock of a part in a store that has a record of
it (a stock count is how a quantity is put right). A shelf, or a number to keep up to, that nobody has
given here is taken from the sheet.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import partial

from backend.maintenance.core.dates_costs import _currency
from backend.maintenance.core.errors import Invalid, LimitReached
from backend.maintenance.imports.cells import fold, split_path, squash
from backend.maintenance.imports.places import Places, adopt
from backend.maintenance.imports.problems import Said, refuse
from backend.maintenance.imports.rehearsal import Rehearsal
from backend.maintenance.imports.rows import Row as Cells
from backend.maintenance.imports.rows import Sheet
from backend.maintenance.projectors.records import stock_id
from backend.maintenance.stock_places import MAX_SHELF

_SAME = ("name", "manufacturer", "unit", "cost")  # what the rows of one part agree on


@dataclass
class Part:
    n: int
    external_id: str
    part_number: str
    name: str
    manufacturer: str
    unit: str
    cost: float | None
    currency: str
    store: str
    on_hand: float | None
    reorder_point: float | None
    shelf: str
    keep_up_to: float | None
    critical: bool
    position: str

    def key(self) -> str:
        return f"id {fold(self.external_id)}" if self.external_id else \
            f"number {fold(self.part_number)} {fold(self.manufacturer)}"


def read(sheet: Sheet, ids_needed: bool = False) -> list[Part]:
    """Every row checked and read; what's wrong is in ``sheet.said``."""
    out: list[Part] = []
    for row in sheet:
        found = _part(row)
        if ids_needed and not found.external_id:
            row.bad("external_id", "There's no part ID.")
        if row.ok:
            out.append(found)
    _check_together(out, sheet)
    return out


def _part(row: Cells) -> Part:
    ext = row.text("external_id", "part's ID")
    # An ID alone is its part number too: many systems have one number for both.
    number = row.text("part_number", "part number", 120) or ext[:120]
    if not number:
        row.bad("part_number" if row.sheet.has("part_number") else "external_id", "There's no part number.")
    currency = ""
    if row.raw("currency"):
        try:
            currency = _currency(row.raw("currency"))
        except Invalid as err:
            row.bad("currency", str(err))
    store, on_hand, reorder = squash(row.raw("store")), row.number("on_hand", "quantity"), row.number(
        "reorder_point", "reorder point")
    for name in split_path(store):
        if len(name) > 200:
            row.bad("store", "A store's name is at most 200 characters.")
    if not store and (on_hand or reorder):
        row.bad("store" if row.sheet.has("store") else "on_hand",
                "There's a quantity but no store: say where it's kept, or don't read the quantity.")
    return Part(row.n, ext, number, row.text("name", "description") or number,
                row.text("manufacturer", "manufacturer", 120), row.text("unit", "unit", 20), row.number("cost", "unit cost"),
                currency, store, on_hand, reorder, row.text("shelf", "shelf", MAX_SHELF),
                row.number("keep_up_to", "number to keep up to") or None, row.choice("critical") == "yes", row.raw("position"))


def _check_together(rows: list[Part], sheet: Sheet) -> None:
    """The rows of one part agree about it, name each store once, and costs are in one currency."""
    first: dict[str, Part] = {}
    stores: dict[tuple[str, str], Part] = {}
    for p in rows:
        one = first.setdefault(p.key(), p)
        for what in _SAME:
            a, b = getattr(one, what), getattr(p, what)
            if a != b and fold(a) != fold(b):
                sheet.said.add(None, sheet.mapping.heading(what),
                               f"Rows {one.n} and {p.n} are both part {p.part_number}, and they differ ({_said(a)} and "
                               f"{_said(b)}). Make them the same.")
        if p.store and (p.on_hand is not None or p.reorder_point is not None):
            held = stores.setdefault((p.key(), fold(p.store)), p)
            if held is not p and (held.on_hand, held.reorder_point) != (p.on_hand, p.reorder_point):
                sheet.said.add(None, sheet.mapping.heading("store"),
                               f"Rows {held.n} and {p.n} are both part {p.part_number} in {p.store}, with different "
                               "quantities. Put them on one row.")
    used = Counter(p.currency for p in rows if p.currency and p.cost is not None)
    if len(used) > 1:
        sheet.said.add(None, sheet.mapping.heading("currency"),
                       f"The costs are in {', '.join(f'{c} ({n:,} rows)' for c, n in used.most_common())}. The app adds "
                       "costs up in one currency: bring the sheet to one first, or don't read the cost.")


def _said(value) -> str:
    return f"'{value}'" if value not in (None, "") else "nothing"


# ---- onto the workspace ----------------------------------------------------------------------

def rehearse(r: Rehearsal, rows: list[Part], sheet: Sheet, notes: Said) -> dict:
    """Put the rows through the app's own methods on the copy; the report."""
    return _Run(r, sheet, notes).go(rows)


class _Run:
    def __init__(self, r: Rehearsal, sheet: Sheet, notes: Said):
        self.r, self.sheet, self.notes = r, sheet, notes
        self.said = Said()
        self.places: Places | None = None  # read only when a row names a position
        here = r.s.nodes(r.org, "Part")
        self.nodes = {p["id"]: p for p in here}
        self.by_external = {fold(p["external_id"]): p["id"] for p in here if p.get("external_id")}
        self.by_number: dict[str, str] = {}
        for p in here:
            self.by_number.setdefault(fold(p["part_number"]), p["id"])
        self.currencies = {p["currency"] for p in here if p.get("currency")}
        self.stores = _Stores(r)
        self.report = {"rows": 0, "new": 0, "already_there": 0, "parts_created": 0, "stores_created": 0, "stocked": 0,
                       "reorder_points": 0, "levels": 0, "listed": 0, "ids_added": 0}

    def go(self, rows: list[Part]) -> dict:
        self.report["rows"] = len(rows)
        foreign = {p.currency for p in rows if p.currency and p.cost is not None} - self.currencies
        if self.currencies and foreign:
            self.said.add(None, self.sheet.mapping.heading("currency"),
                          f"The costs are in {foreign.pop()}, and those of the parts here in "
                          f"{', '.join(sorted(self.currencies))}. The app adds costs up in one currency: change the "
                          "sheet's first, or don't read the cost.")
        for p in rows:
            before = dict(self.report)
            try:
                self.r.attempt(partial(self._row, p))
            except LimitReached:
                raise
            except Invalid as err:
                self.said.add(p.n, "", str(err))
                self._forget(p)
                continue
            did = any(self.report[k] != before[k] for k in ("parts_created", "stores_created", "stocked", "reorder_points",
                                                            "levels", "listed"))
            self.report["new" if did else "already_there"] += 1
        refuse(self.said)
        return self.report

    def _forget(self, p: Part) -> None:
        """A row that failed was undone: the part it made isn't there for the next one."""
        for index, key in ((self.by_external, fold(p.external_id)), (self.by_number, fold(p.part_number))):
            if key in index and self.r.s.node(self.r.org, index[key]) is None:
                del index[key]

    def _row(self, p: Part) -> None:
        pid = self._part(p)
        if p.store:
            self._stock(p, pid)
        if p.position:
            self._list(p, pid)

    def _part(self, p: Part) -> str:
        pid = self.by_external.get(fold(p.external_id)) if p.external_id else None
        if pid is None:
            pid = self.by_number.get(fold(p.part_number))
            if pid is not None:
                self._check_same(p, self.nodes[pid])
        if pid is not None:
            node = self.nodes[pid]
            if adopt(self.r, node, p.external_id, self.by_external, "part"):
                self.nodes[pid] = {**node, "external_id": p.external_id}
                self.by_external[fold(p.external_id)] = pid
                self.report["ids_added"] += 1
            self._differs(p, node)
            return pid
        also = {"external_id": p.external_id, "currency": p.currency if p.cost is not None else "",
                "critical": p.critical and not p.position}
        self.r.also("part.created", **also)
        pid = self.r.create_part(p.part_number, p.name, manufacturer=p.manufacturer, unit=p.unit or "each",
                                 unit_cost=p.cost)["id"]
        self.nodes[pid] = self.r._get(pid, "Part")
        self.by_number[fold(p.part_number)] = pid
        if p.external_id:
            self.by_external[fold(p.external_id)] = pid
        self.report["parts_created"] += 1
        if p.critical and not p.position:
            self.notes.add(p.n, "", "Marked critical, with no position it's for: kept on the part. It counts among the "
                                    "critical spares once it's on a position's parts list.")
        return pid

    def _check_same(self, p: Part, node: dict) -> None:
        """A part number found again is the same part when the maker is, or one of them doesn't say."""
        if p.manufacturer and node.get("manufacturer") and fold(p.manufacturer) != fold(node["manufacturer"]):
            raise Invalid(f"Part number {p.part_number} is already in the catalogue, made by {node['manufacturer']}; this "
                          f"row's is made by {p.manufacturer}. A part number is one part here: give one of them another "
                          "(the maker's name in front of it, say).")

    def _differs(self, p: Part, node: dict) -> None:
        """What the sheet says differently of a part that's here (which stays as it is)."""
        if p.cost is not None and node.get("unit_cost") is not None and p.cost != node["unit_cost"]:
            self.notes.add(p.n, "", "The part is here with another unit cost, left as it is: change it on the part's page.")

    def _stock(self, p: Part, pid: str) -> None:
        if p.on_hand is None and p.reorder_point is None and not p.shelf and p.keep_up_to is None:
            return
        lid, made = self.stores.find(p.store)
        self.report["stores_created"] += made
        held = self.r.s.node(self.r.org, stock_id(pid, lid))
        if held is not None:
            if p.on_hand is not None and p.on_hand != held["quantity"]:
                self.notes.add(p.n, "", "That store's stock of the part is here already with another quantity, left as it "
                                        "is: record a stock count to correct it.")
            self._levels(p, pid, lid, held)
            return
        if p.on_hand:
            self.r.adjust_stock(pid, lid, p.on_hand, reason="On hand when brought in from another system")
            self.report["stocked"] += 1
        if p.reorder_point is not None:
            self.r.set_reorder_point(pid, lid, p.reorder_point)
            self.report["reorder_points"] += 1
        self._levels(p, pid, lid, {"reorder_point": p.reorder_point})

    def _levels(self, p: Part, pid: str, lid: str, held: dict) -> None:
        """The shelf and the number to keep up to, where nobody has said here."""
        given: dict = {"shelf": p.shelf} if p.shelf and not held.get("shelf") else {}
        if p.keep_up_to is not None and held.get("keep_up_to") is None:
            if p.keep_up_to < (held.get("reorder_point") or 0):
                self.notes.add(p.n, "", "The number to keep up to is less than the reorder point, so it's left out.")
            else:
                given["keep_up_to"] = p.keep_up_to
        if given:
            self.r.set_stock_levels(pid, lid, **given)
            self.report["levels"] += 1

    def _list(self, p: Part, pid: str) -> None:
        self.places = self.places or Places(self.r)
        try:
            at = self.places.find(p.position)
        except ValueError as err:
            self.said.add(p.n, self.sheet.mapping.heading("position"), str(err))
            return
        if any(self.r.s.out(self.r.org, x["id"], "LISTS")[0]["id"] == pid for x in self.r._listings_at(at)):
            return
        self.r.add_position_part(at, pid, critical=p.critical)
        self.report["listed"] += 1


class _Stores:
    """The workspace's locations by path and by name; one a sheet names that isn't here is made."""

    def __init__(self, r: Rehearsal):
        self.r = r
        self.kids: dict[tuple[str | None, str], str] = {}
        self.named: dict[str, list[str]] = {}
        above = dict(r.s.pairs(r.org, "PART_OF"))
        for loc in r.s.nodes(r.org, "Location"):
            if not loc.get("retired") and not r._location_realm(loc):
                self._add(loc["id"], loc["name"], above.get(loc["id"]))

    def _add(self, lid: str, name: str, parent_id: str | None) -> None:
        self.kids.setdefault((parent_id, fold(name)), lid)
        self.named.setdefault(fold(name), []).append(lid)

    def find(self, text: str) -> tuple[str, int]:
        """(the location, how many were made for it)."""
        levels = split_path(text)
        if len(levels) == 1:
            alike = self.named.get(fold(levels[0])) or []
            if len(alike) == 1:
                return alike[0], 0
            if alike:
                raise Invalid(f"There are {len(alike)} locations called {levels[0]} here: give the store's path "
                              "(Site > Store).")
        at, made = "", 0
        for name in levels:
            found = self.kids.get((at or None, fold(name)))
            if found is None:
                found = self.r.create_location(name, parent_id=at or None)["id"]
                self._add(found, name, at or None)
                made += 1
            at = found
        return at, made
