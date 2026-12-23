"""The history sheet: one row per item per position, and the positions, items, fitments and
failures follow (importer.py says what the columns are).

What a row that comes in again does: nothing. A row is the same record when the item at that
position from that day is the same one: by its item ID when both have one, else by its serial
number, else by its name. The sheet may say more than is here (a removal since): that's left
alone and said, never written over.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.maintenance.core.dates_costs import date_range
from backend.maintenance.core.errors import Invalid, LimitReached
from backend.maintenance.core.helpers import _text
from backend.maintenance.imports.cells import Dates, fold, split_path
from backend.maintenance.imports.places import Items, Places, adopt
from backend.maintenance.imports.problems import Said, refuse
from backend.maintenance.imports.profiles import Mapping
from backend.maintenance.imports.rehearsal import Rehearsal
from backend.maintenance.store import new_id

SEP = " > "


@dataclass
class Row:
    n: int
    path: list[str]
    position_id: str
    position_class: str
    item: str
    external_id: str
    details: dict
    fitted: tuple[str, str] | None
    removed: tuple[str, str] | None
    failed: bool
    failure_mode: str
    at: str = field(default="")  # the position, once found or made

    def where(self) -> str:
        return SEP.join(self.path) or self.position_id

    @property
    def day(self) -> str:
        """The day it went in ('' for a position with nothing fitted)."""
        return self.fitted[0] if self.fitted else ""

    @property
    def out(self) -> str:
        """The day it came out ('' still fitted)."""
        return self.removed[0] if self.removed else ""


_LIMITS = (("position_id", "position's ID"), ("class", "class"), ("item", "item's name"),
           ("external_id", "item's ID"), ("serial", "serial"), ("manufacturer", "manufacturer"), ("model", "model"),
           ("part_number", "part number"), ("failure_mode", "failure mode"))


def read(rows: list[dict], numbers: list[int], mapping: Mapping, dates: Dates, notes: Said, latest: str,
         ids_needed: bool = False) -> list[Row]:
    """Every row checked and read, or ImportProblems with all that's wrong. ``latest``: the
    latest day something can have happened."""
    dates.settle(row.get(h) or "" for h in mapping.dates() for row in rows)
    said, out = Said(), []
    unsaid = "failed" not in mapping.columns
    for n, raw in zip(numbers, rows):
        before = said.count
        got = {f.name: mapping.raw(raw, f.name) for f in mapping.kind.fields}
        path = split_path(got["position"])
        if not path and not got["position_id"]:
            said.add(n, mapping.heading("position"), "The position is blank.")
        for name in path:
            _check(said, n, mapping.heading("position"), name, "position's name")
        for name, what in _LIMITS:
            _check(said, n, mapping.heading(name), got[name], what)
        when: dict = {}
        for name in ("fitted", "removed"):
            try:
                when[name] = dates.read(got[name])
                if when[name] and when[name][0] > latest:
                    raise ValueError(f"{when[name][0]} is in the future.")
            except ValueError as err:
                said.add(n, mapping.heading(name), str(err))
        try:
            failed = mapping.choice("failed", got["failed"]) == "yes"
        except ValueError as err:
            said.add(n, mapping.heading("failed"), str(err))
            failed = False
        fitted, removed = when.get("fitted"), when.get("removed")
        dated = fitted or removed
        item = got["item"] or got["external_id"] or (f"Serial {got['serial']}" if got["serial"] and dated else "")
        if said.count == before:
            if dated and not item:
                said.add(n, mapping.heading("item"), "There are dates but no item: say what was fitted.")
            elif item and not fitted:
                said.add(n, mapping.heading("fitted"), f"{item} needs the date it was fitted.")
            elif removed and fitted and date_range(*removed)[1] < date_range(*fitted)[0]:
                said.add(n, mapping.heading("removed"),
                         f"It can't come out ({removed[0]}) before it went in ({fitted[0]}).")
            if ids_needed and not got["external_id"] and (item or not got["position_id"]):
                said.add(n, "external_id", "There's no ID. Each row sent here needs one (the item's external_id, or "
                                           "position_id for a position with nothing fitted), so sending it twice "
                                           "adds it once.")
        if said.count > before:
            continue
        if failed and not removed and item:
            notes.add(n, "", "It says it failed, but not when it came out: read as still fitted, so not counted as a "
                             "failure.")
        if unsaid and got["failure_mode"] and removed:
            notes.add(n, "", "It names a failure mode, but no column says it failed: read as a planned removal.")
        out.append(Row(n, path, got["position_id"], got["class"], item, got["external_id"],
                       {k: got[k] for k in ("serial", "manufacturer", "model", "part_number")},
                       fitted, removed, failed and bool(removed), got["failure_mode"]))
    refuse(said)
    _check_overlaps(out)
    return out


def _check(said: Said, n: int, heading: str, value: str, what: str) -> None:
    try:
        _text(value, what)
    except Invalid as err:
        said.add(n, heading, str(err))


def _same_item(a: Row, b: Row) -> bool:
    if a.external_id and b.external_id:
        return fold(a.external_id) == fold(b.external_id)
    if a.details["serial"] and b.details["serial"]:
        return fold(a.details["serial"]) == fold(b.details["serial"])
    return fold(a.item) == fold(b.item)


def _check_overlaps(rows: list[Row]) -> None:
    """Within one position, an item can't go in before the previous one came out."""
    said = Said()
    by_place: dict[str, list[Row]] = {}
    for r in rows:
        if r.item:
            by_place.setdefault(fold(r.position_id) or SEP.join(r.path).casefold(), []).append(r)
    for kin in by_place.values():
        kin.sort(key=lambda r: (r.day, r.out or "9999"))
        for prev, nxt in zip(kin, kin[1:]):
            if prev.fitted == nxt.fitted and _same_item(prev, nxt):
                if prev.removed != nxt.removed:
                    said.add(None, "", f"Rows {prev.n} and {nxt.n}: {nxt.item} at {nxt.where()} from "
                                       f"{nxt.day} is there twice, with different removal dates. Keep the "
                                       "right one.")
            elif prev.removed and nxt.fitted and date_range(*prev.removed)[0] > date_range(*nxt.fitted)[1]:
                said.add(None, "", f"Rows {prev.n} and {nxt.n}: {nxt.where()} has two items fitted at once "
                                   f"({nxt.day} is before {prev.out}).")
    refuse(said)


def rehearse(r: Rehearsal, rows: list[Row], mapping: Mapping, notes: Said) -> dict:
    """Put the rows through the app's own methods on the copy; the report."""
    return _Run(r, mapping, notes).go(rows)


class _Run:
    def __init__(self, r: Rehearsal, mapping: Mapping, notes: Said):
        self.r, self.mapping, self.notes = r, mapping, notes
        self.said = Said()
        self.places, self.items = Places(r), Items(r)
        self.made: set[str] = set()
        self.before = {f["id"] for f in r.s.nodes(r.org, "Fitment")}  # what was here before the sheet
        self.report = {"rows": 0, "new": 0, "already_there": 0, "positions_created": 0, "items_created": 0,
                       "fitments": 0, "failures": 0, "ids_added": 0}

    def go(self, rows: list[Row]) -> dict:
        self.report["rows"] = len(rows)
        # The positions first, in path order; then the items in the order they went in, so
        # each fit finds the slot as history left it, and an item that moved is free to go.
        fresh = {}
        for row in sorted(rows, key=lambda x: (SEP.join(x.path).casefold(), x.fitted or ("", ""))):
            fresh[row.n] = self._try(row, self._place)
        for row in sorted((x for x in rows if x.at), key=lambda x: (x.fitted or ("", ""), x.n)):
            new = self._try(row, self._fit) if row.item else fresh[row.n]
            self.report["new" if new else "already_there"] += 1
        refuse(self.said)
        return self.report

    def _try(self, row: Row, step) -> bool:
        """One step of a row; what it can't do is a problem with the row, and leaves nothing."""
        done = []
        counts, made = dict(self.report), set(self.made)
        try:
            self.r.attempt(lambda: done.append(step(row)))
        except LimitReached:
            raise
        except Invalid as err:
            self.said.add(row.n, "", str(err))
            self.report.update(counts)
            for pid in self.made - made:
                self.places.drop(pid)
            self.made = made
            row.at = ""
        return bool(done and done[0])

    # ---- where ------------------------------------------------------------------------

    def _place(self, row: Row) -> bool:
        """Find the row's position, or make it and the levels above it. True: it was made."""
        r, places = self.r, self.places
        known: str | None = places.by_external.get(fold(row.position_id)) if row.position_id else None
        at, depth = places.walk(row.path, row.position_id) if known is None else (known, 0)
        if known is None and row.path and depth < len(row.path):
            # A code on its own may be the tag of a position already here.
            tagged = places.tagged(row.position_id or row.path[0]) if row.position_id or len(row.path) == 1 else None
            if tagged:
                known = at = tagged
        if known is None and not row.path:
            tagged = places.tagged(row.position_id)
            if tagged is None:
                raise Invalid(f"There's no position with the ID {row.position_id} here, and the row has no path to "
                              "make it from. Give its path.")
            at = tagged
        new = False
        if known is None:
            for name in row.path[depth:]:
                last = depth == len(row.path) - 1
                if last:
                    r.also("position.created", external_id=row.position_id)
                node = r.create_position(name, parent_id=at, position_class=row.position_class if last else "")
                places.add(node, at)
                at, new, depth = node["id"], True, depth + 1
                self.made.add(at)
                self.report["positions_created"] += 1
        if at is None:
            raise Invalid("The row names no position.")  # not reached: read() asks for a path or an ID
        node = places.nodes[at]
        if row.position_id and adopt(r, node, row.position_id, places.by_external, "position"):
            places.called(at, row.position_id)
            self.report["ids_added"] += 1
        row.at = at
        return new

    # ---- what was fitted --------------------------------------------------------------

    def _fit(self, row: Row) -> bool:
        r, pid = self.r, row.at
        day, precision = row.fitted or ("", "exact")
        there = r._fitments_at(pid)
        for f in there:
            if f["from"] == day and self._is_it(row, f):
                self._already(row, f)
                return False
        if row.position_class and not places_class(r, pid):
            r.update_position(pid, position_class=row.position_class)
        item_id = self.items.by_external.get(fold(row.external_id)) if row.external_id else None
        later = [f for f in there if f["from"] > day]
        mode_id = self._mode(row) if row.failed and row.failure_mode else None
        reason = "failure" if row.failed else "planned"
        if later:
            self._fit_before(row, there, later, item_id, reason, mode_id)
        else:
            current = next((f for f in there if f.get("to") is None), None)
            if current:
                if current["id"] in self.before and self._is_it(row, current, sure=True):
                    raise Invalid(f"{row.item} is already here, fitted at {row.where()} since {current['from']}; the "
                                  f"sheet has it going in on {day}. Correct the date here or in the sheet.")
                r.remove(pid, on=day, reason="planned")
            else:
                self._clear_of(there, row)
            elsewhere = r._current_fitment_of_item(item_id) if item_id else None
            if elsewhere:
                self._move_from(row, elsewhere)
            if not item_id:
                item_id = self._make(row)
            r.fit(pid, item_id=item_id, on=day, from_precision=None if precision == "exact" else precision)
            if row.removed:
                r.remove(pid, on=row.out, reason=reason, failure_mode_id=mode_id,
                         to_precision=None if row.removed[1] == "exact" else row.removed[1])
        self.report["fitments"] += 1
        self.report["failures"] += row.failed
        return True

    def _is_it(self, row: Row, f: dict, sure: bool = False) -> bool:
        """Whether what's fitted is this row's item. ``sure``: by its ID or serial number only,
        since a replacement often has the name of what it replaced."""
        item = next(iter(self.r.s.inn(self.r.org, f["id"], "IN")), None)
        if item is None:
            return False
        if row.external_id and item.get("external_id"):
            return fold(item["external_id"]) == fold(row.external_id)
        if row.details["serial"] and item.get("serial"):
            return fold(item["serial"]) == fold(row.details["serial"])
        return not sure and fold(item["name"]) == fold(row.item)

    def _already(self, row: Row, f: dict) -> None:
        item = self.r.s.inn(self.r.org, f["id"], "IN")[0]
        if row.external_id and adopt(self.r, item, row.external_id, self.items.by_external, "item"):
            self.items.by_external[fold(row.external_id)] = item["id"]
            self.report["ids_added"] += 1
        said = row.out or None
        if said != f.get("to") and said:
            here = f"out on {f['to']}" if f.get("to") else "still fitted"
            self.notes.add(row.n, "", f"{row.item} at {row.where()} is already here, {here}; the sheet has it out on "
                                      f"{said}. Left as it is: correct it on the position's page.")

    def _fit_before(self, row: Row, there: list[dict], later: list[dict], item_id, reason: str, mode_id) -> None:
        """An item that was there before one already recorded: a past fitment."""
        next_in = min(later, key=lambda f: f["from"])
        if not row.removed:
            raise Invalid(f"{row.where()} already has an item fitted since {next_in['from']}, after this row's "
                          f"{row.day}. Give the day this one came out.")
        self._clear_of(there, row)
        self.r.add_past_fitment(row.at, row.day, row.out, reason=reason,
                                item_id=item_id or self._make(row), failure_mode_id=mode_id,
                                from_precision=(row.fitted or ("", None))[1], to_precision=row.removed[1])

    def _clear_of(self, there: list[dict], row: Row) -> None:
        end = row.out or "9999-12-31"
        clash = self.r._overlapping(there, row.day, end)
        if clash:
            raise Invalid(f"{row.where()} can't have had {row.item} from {row.day}"
                          f"{' to ' + end if row.removed else ''}: it overlaps "
                          f"{self.r._fitment_text(clash, 'there')}. Correct the dates here or in the sheet.")

    def _move_from(self, row: Row, elsewhere: dict) -> None:
        """An item with its own ID, still fitted somewhere else: it came out of there the day it
        went in here, as moving it does."""
        if elsewhere["from"] > row.day:
            at = self.r.s.out(self.r.org, elsewhere["id"], "AT")[0]
            raise Invalid(f"The item {row.external_id} has been at {at['name']} since {elsewhere['from']}, after this "
                          f"row's {row.day}. Give the day it came out of here.")
        at = self.r.s.out(self.r.org, elsewhere["id"], "AT")[0]
        self.r.remove(at["id"], on=row.day, reason="planned")

    def _make(self, row: Row) -> str:
        self.r.also("item.created", external_id=row.external_id)
        iid = self.r.create_item(row.item, **row.details)["id"]
        if row.external_id:
            self.items.by_external[fold(row.external_id)] = iid
        self.report["items_created"] += 1
        return iid

    def _mode(self, row: Row) -> str:
        """The position's failure mode of that name, added if it has none."""
        found = next((fm["id"] for fm in self.r._modes_on(row.at) if fold(fm["text"]) == fold(row.failure_mode)), None)
        if found is None:
            found = new_id()
            self.r._emit("failure_mode.added", {"id": found, "position_id": row.at, "text": row.failure_mode,
                                                "function": "", "failure": "", "consequence": None, "outcome": None})
        return found


def places_class(r: Rehearsal, pid: str) -> str:
    return r._get(pid, "Position").get("position_class") or ""
