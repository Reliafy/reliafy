"""The closed work orders sheet: past work, in as it was done.

A row becomes a work order that's closed already, on its real dates, with one of the app's own
numbers (its number in the other system is kept as its ``external_id``). It goes in through its own
event (its projector is in events.py), not through the ones opening and closing a work order in the app write, because those move
the plan: closing renews tasks, and a new item renews every task where it goes. Past work brought in
changes no task and no due date, raises nothing and tells nobody.

What it does change is the history, as the same work closed in the app would:

- **It failed and the item was replaced**: what was fitted came out that day, as a failure (a
  failure in the life data), and another went in.
- **It was replaced, and hadn't failed**: the same, as a planned removal.
- **It failed and nothing was replaced**: a repair, with its failure mode, on what was fitted.
- **The item history is here already** (a history sheet first, then the work orders): the removal
  that falls while the work order was open is the one it's about. Nothing is made twice; if the
  history only knows that it came out, and the work order that it had failed, it's marked so.

    work_order.imported {id, number, external_id?, title, type, position_id | subject, opened, closed, notes,
                         action: {id, kind, failure_mode_id?, ends?, starts?, on_fitment?} | null,
                         fitted?: {fitment_id, item_id}, failed?: {fitment_id, failure_mode_id},
                         labour?: {id, hours}, cost?: {id, amount}}
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

from backend.maintenance.core.dates_costs import date_range
from backend.maintenance.core.errors import Invalid, LimitReached
from backend.maintenance.core.helpers import _with_first, derived_title
from backend.maintenance.imports.cells import fold, squash
from backend.maintenance.imports.history import mode_of
from backend.maintenance.imports.places import Items, Places
from backend.maintenance.imports.problems import Said, refuse
from backend.maintenance.imports.rehearsal import Rehearsal
from backend.maintenance.imports.rows import Row as Cells
from backend.maintenance.imports.rows import Sheet
from backend.maintenance.store import new_id


# ---- the rows --------------------------------------------------------------------------------

@dataclass
class Order:
    n: int
    external_id: str
    position: str
    item: str
    type: str
    title: str
    done: str
    opened: str
    closed: str
    failed: bool
    failure_mode: str
    replaced: bool | None  # None: the sheet doesn't say
    new_serial: str
    hours: float | None
    cost: float | None

    def same_work(self) -> tuple:
        return tuple(v for k, v in vars(self).items() if k != "n")


@dataclass
class Orders:
    rows: list[Order]
    total: int
    open: int


def read(sheet: Sheet, ids_needed: bool = False) -> Orders:
    """Every row checked and read; what's wrong is in ``sheet.said``."""
    out: list[Order] = []
    still_open = total = 0
    for row in sheet:
        total += 1
        closed = row.day("closed")
        if not closed and row.ok:
            still_open += 1
            continue
        found = _order(row, closed)
        if ids_needed and not found.external_id:
            row.bad("external_id", "There's no work order number.")
        if row.ok:
            out.append(found)
    return Orders(_once(out, sheet), total, still_open)


def _order(row: Cells, closed: str) -> Order:
    position, item = row.raw("position"), row.raw("item")
    if not position and not item:
        row.bad("position" if row.sheet.has("position") else "item", "There's no position, and no item.")
    opened = row.day("opened") or closed
    if closed and opened > closed:
        row.bad("closed", f"It can't be closed ({closed}) before it was opened ({opened}).")
    kind, failed, mode = row.choice("type"), row.choice("failed"), row.text("failure_mode", "failure mode")
    replaced, serial = row.choice("replaced"), row.text("new_serial", "new serial number")
    has_failed = failed == "yes" or (failed is None and bool(mode) and kind in (None, "corrective"))
    if mode and not has_failed and row.ok:
        row.sheet.notes.add(row.n, "", "It names a failure mode, but it isn't corrective work and doesn't say it "
                                       "failed: not counted as a failure.")
    done = row.long("done", "notes")
    number = row.text("external_id", "work order number")
    # A long one is shortened, the whole of it kept at the top of what was done.
    given = squash(row.long("title", "title"))
    title, whole = derived_title(given or squash(done) or (f"Work order {number}" if number else "Work order"))
    return Order(row.n, number, position, item, kind or ("corrective" if has_failed else "other"), title,
                 _with_first(whole if given else "", done), opened, closed, has_failed, mode,
                 True if serial else None if replaced is None else replaced == "yes", serial,
                 row.number("hours", "labour hours"), row.number("cost", "cost"))


def _once(rows: list[Order], sheet: Sheet) -> list[Order]:
    """Each work order once: the same row again is dropped, and one spread over rows that differ
    is refused (which of them is it?)."""
    seen: dict[str, Order] = {}
    out = []
    for r in rows:
        first = seen.setdefault(fold(r.external_id), r) if r.external_id else r
        if first is r:
            out.append(r)
        elif first.same_work() == r.same_work():
            sheet.notes.add(r.n, "", "The same row again: read once.")
        else:
            sheet.said.add(None, sheet.mapping.heading("external_id"),
                           f"Rows {first.n} and {r.n} are both work order {r.external_id}, and they differ. A work order "
                           "goes on one row: put its lines together first.")
    return out


# ---- onto the workspace ----------------------------------------------------------------------

def rehearse(r: Rehearsal, orders: Orders, sheet: Sheet, notes: Said) -> dict:
    """Put the rows through on the copy; the report."""
    r._need_work_management()
    return _Run(r, sheet, notes).go(orders)


def number(m, events: list[dict]) -> None:
    """The app's own numbers for the work orders about to go in, in a row, in the order they closed."""
    coming = [e["payload"] for e in events if e["type"] == "work_order.imported"]
    highest = max((w.get("number") or 0 for w in m.s.nodes(m.org, "WorkOrder")), default=0)
    first = m.s.next_number(m.org, "WorkOrder", highest, len(coming)) if coming else 0
    for i, p in enumerate(coming):
        p["number"] = first + i


class _Run:
    def __init__(self, r: Rehearsal, sheet: Sheet, notes: Said):
        self.r, self.sheet, self.notes = r, sheet, notes
        self.said = Said()
        self.places, self.items = Places(r), Items(r)
        # What each cell names, or why it names nothing: thousands of rows on one pump look once.
        self.found: dict[str, tuple[str, str]] = {}
        here = r.s.nodes(r.org, "WorkOrder")
        self.by_external = {fold(w["external_id"]) for w in here if w.get("external_id")}
        self.by_what = {(on[0]["id"], w.get("closed"), fold(w["title"])) for w in here
                        if w["status"] == "closed" and (on := r.s.out(r.org, w["id"], "ON"))}
        self.ended = {b for _, b in r.s.pairs(r.org, "ENDS")}  # removals a work order is already about
        self.started = {b for _, b in r.s.pairs(r.org, "STARTS")}
        self.report = {"rows": 0, "new": 0, "already_there": 0, "left_out": 0, "work_orders": 0, "failures": 0,
                       "replacements": 0, "items_created": 0, "marked_failed": 0}

    def go(self, orders: Orders) -> dict:
        self.report |= {"rows": orders.total, "left_out": orders.open}
        self.report["already_there"] = orders.total - orders.open - len(orders.rows)  # the same row again
        # In the order they closed: each finds the history as the one before left it.
        for o in sorted(orders.rows, key=lambda o: (o.closed, o.opened, o.n)):
            try:
                self.r.attempt(partial(self._row, o))
            except LimitReached:
                raise
            except Invalid as err:
                self.said.add(o.n, "", str(err))
        refuse(self.said)
        return self.report

    def _row(self, o: Order) -> None:
        if o.external_id and fold(o.external_id) in self.by_external:
            self.report["already_there"] += 1
            return
        where = self._where(o)
        if where is None:
            return
        pid, item_id = where
        key = (pid or item_id, o.closed, fold(o.title))
        if not o.external_id and key in self.by_what:
            self.report["already_there"] += 1
            return
        self._make(o, pid, item_id)
        self.by_what.add(key)
        if o.external_id:
            self.by_external.add(fold(o.external_id))
        self.report["new"] += 1
        self.report["work_orders"] += 1
        self.report["failures"] += o.failed

    # ---- where the work was done ------------------------------------------------------------

    def _where(self, o: Order) -> tuple[str | None, str | None] | None:
        """(the position, the item) the work was on; None when the row names neither (said)."""
        item_id = self.items.find(o.item) if o.item else None
        if o.position:
            if o.position not in self.found:
                try:
                    self.found[o.position] = self.places.find(o.position), ""
                except ValueError as err:
                    self.found[o.position] = "", str(err)
            pid, why = self.found[o.position]
            if why:
                self.said.add(o.n, self.sheet.mapping.heading("position"), why)
                return None
            return pid, item_id
        if item_id is None:
            self.said.add(o.n, self.sheet.mapping.heading("item"),
                          f"There's no item '{o.item[:120]}' here (looked for as an ID and a serial number). Bring the "
                          "items in first, or give the position.")
            return None
        fitted = next((f for f in self.r._fitments_of(item_id) if _was_in(f, o)), None)
        return (self.r.s.out(self.r.org, fitted["id"], "AT")[0]["id"] if fitted else None), item_id

    # ---- what it did -------------------------------------------------------------------------

    def _make(self, o: Order, pid: str | None, item_id: str | None) -> None:
        r = self.r
        if pid is None and (o.replaced or o.failure_mode and o.failed):
            raise Invalid(f"The item {o.item} wasn't fitted anywhere on {o.closed} as far as the history here goes, so "
                          "its failure or its replacement has no position. Give the position.")
        payload = {"id": new_id(), "number": 0, "title": o.title, "type": o.type,
                   **({"position_id": pid} if pid else {"subject": {"kind": "item", "id": item_id}}),
                   "opened": o.opened, "closed": o.closed, "notes": o.done}
        if o.external_id:
            payload["external_id"] = o.external_id
        mode_id = mode_of(r, pid, o.failure_mode) if pid and o.failed and o.failure_mode else None
        payload["action"] = self._action(o, pid, item_id, mode_id, payload)
        if o.hours:
            payload["labour"] = {"id": new_id(), "hours": o.hours}
        if o.cost:
            payload["cost"] = {"id": new_id(), "amount": o.cost}
        r._emit("work_order.imported", payload)

    def _action(self, o: Order, pid: str | None, item_id: str | None, mode_id: str | None, payload: dict) -> dict | None:
        """What was done, and what it did to what was fitted (into ``payload``)."""
        there = self.r._fitments_at(pid) if pid else []
        came_out = self._removal(o, there, item_id)
        replaced = o.replaced
        if replaced is None and o.failed and came_out and came_out.get("end_reason") == "failure":
            replaced = True  # the history says so: it failed and came out while this was open
        links: dict = {}
        if replaced and pid:
            links = self._replace(o, pid, there, came_out, mode_id, payload)
            self.report["replacements"] += 1
        else:
            on = max((f for f in there if _was_in(f, o)), key=lambda f: f["from"], default=None)
            links = {"on_fitment": on["id"]} if on else {}
            if o.failed and pid and not on:
                self.notes.add(o.n, "", "It failed, but nothing is recorded as fitted there then: the work order keeps the "
                                        "failure, and no item's history does. Bring the item history in first to have both.")
            elif o.failed and pid and replaced is None:
                self.notes.add(o.n, "", "It failed, and the sheet doesn't say whether the item was replaced: read as "
                                        "repaired where it was, so no item's life ends there. If a column says, map it to "
                                        "Replaced.")
        kind = "replace" if replaced else "repair" if o.failed or o.type == "corrective" else "other"
        if kind == "other" and not links:
            return None
        return {"id": new_id(), "kind": kind, **({"failure_mode_id": mode_id} if mode_id else {}), **links}

    def _removal(self, o: Order, there: list[dict], item_id: str | None) -> dict | None:
        """What came out while the work order was open, that no other work order is about: the
        item it names, else the last."""
        out = [f for f in there if f.get("to") and f["id"] not in self.ended and _during(f["to"], f.get("to_precision"), o)]
        named = [f for f in out if item_id and self.r.s.inn(self.r.org, f["id"], "IN")[0]["id"] == item_id]
        return max(named or out, key=lambda f: f["to"], default=None)

    def _replace(self, o: Order, pid: str, there: list[dict], came_out: dict | None, mode_id: str | None,
                 payload: dict) -> dict:
        went_in = next((f for f in sorted(there, key=lambda f: f["from"])
                        if f["id"] not in self.started and f is not came_out
                        and _during(f["from"], f.get("from_precision"), o)
                        and (not came_out or f["from"] >= came_out["from"])), None)
        links = {}
        if came_out:
            links["ends"] = came_out["id"]
            known = came_out.get("end_reason") == "failure"
            if o.failed and (not known or mode_id and not came_out.get("failure_mode_id")):
                payload["failed"] = {"fitment_id": came_out["id"], "failure_mode_id": mode_id}
                self.report["marked_failed"] += not known
                if not known:
                    self.notes.add(o.n, "", "The history here has the item coming out then, but not that it had failed: its "
                                            "life now ends as a failure.")
        elif went_in is None:
            now = next((f for f in there if f.get("to") is None), None)
            later = [f for f in there if (f.get("to") or "9999") > o.closed and f is not now or f["from"] > o.closed]
            if later:
                self.notes.add(o.n, "", "The item history here has nothing coming out then, so the work order is kept and "
                                        "the history left as it is: check the dates on the position's page.")
                return {}
            name = self.r._replacement_name(pid)  # as closing one in the app names it
            if now:
                self.r._emit("item.removed", {"fitment_id": now["id"], "on": o.closed, "failure_mode_id": mode_id,
                                              "reason": "failure" if o.failed else "planned"})
                links["ends"] = now["id"]
            else:
                self._keep_dates(o, pid)
            fitment_id = new_id()
            payload["fitted"] = {"fitment_id": fitment_id, "item_id": self._new_item(o, name)}
            links["starts"] = fitment_id
        if went_in:
            links["starts"] = went_in["id"]
        self.ended.add(links.get("ends"))
        self.started.add(links.get("starts"))
        return links

    def _keep_dates(self, o: Order, pid: str) -> None:
        """A replacement never done counts from when what's fitted went in, however long ago (restart.py).
        Nothing was fitted here as far as the app knew, so past work that says something was would make
        it due, or late, all at once: it keeps the date it had."""
        for task in self.r._tasks_on(pid):
            if o.closed < task["start"] and self.r._replaces_by_age(task) and (due := self.r.scheduled_due(task["id"])):
                self.r._emit("task.rescheduled", {"id": task["id"], "first_due": due, "on": self.r.today()})
                self.notes.add(o.n, "", f"The task {task['name']} has never been done here, and the item it replaces went in on "
                                        f"{o.closed}. It keeps its next due date, {due}: change it on the task's page if it "
                                        "should count from then.")

    def _new_item(self, o: Order, name: str) -> str:
        """The item that went in: the one with that serial number if it's here and free, else a new
        one named after what it replaced."""
        r = self.r
        known = self.items.find(o.new_serial) if o.new_serial else None
        if known:
            elsewhere = next((f for f in r._fitments_of(known) if (f.get("to") or "9999") > o.closed), None)
            if elsewhere:
                at = r.s.out(r.org, elsewhere["id"], "AT")[0]
                raise Invalid(f"The item with serial number {o.new_serial} was at {at['name']} from {elsewhere['from']}, "
                              f"so it can't have gone in here on {o.closed}. Correct the serial number or the dates.")
            return known
        made = r.create_item(name, serial=o.new_serial)["id"]
        self.items.add(made, o.new_serial)
        self.report["items_created"] += 1
        return made


def _during(day: str, precision: str | None, o: Order) -> bool:
    """Whether a day (as well as it's known) falls while the work order was open."""
    lo, hi = date_range(day, precision)
    return lo.isoformat() <= o.closed and hi.isoformat() >= o.opened


def _was_in(f: dict, o: Order) -> bool:
    """Whether what a fitment is of was fitted when the work was done (or came out in it)."""
    return f["from"] <= o.closed and (f.get("to") is None or f["to"] >= o.opened)
