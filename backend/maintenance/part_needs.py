"""What's needed from the stores: worked out from the jobs and the plan, never kept (Dec 2026).

Nothing is ever reserved, so nothing is left reserved by a job that was cancelled. Each answer reads the open
jobs, and the visits the plan's year puts in the time asked about, as they are now:

* An open job **needs** the parts its tasks say (as copied when it was raised, job_needs.py) or its own list
  says, less those already recorded on it. A line answered "not done" needs nothing.
* A visit still to come needs what its tasks say. Its dates are the plan's year's, as kept for the calendar
  (plan_year.py, kept_year.py), so they're the dates every other screen shows. A visit that has its job already
  is counted by the job.

**Who gets them.** The earliest date first, then jobs before visits. A part is **short** for a job when what's
on hand there, and the orders due in by its date, don't go round that far. An order with no date, or a late
one, is on its way but isn't counted on for a date. A part that has been superseded is used up first; after
that the need falls on the part that took its place (``instead_of``). An interchangeable part, or the same
part in another store, is told, never counted.

These are other questions than the spares forecast's (spares_year.py: failures as well as jobs, every store
taken as one) and a critical spare's minimum, and change neither.
"""

from __future__ import annotations

import io
import math
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from backend.maintenance import kept_year
from backend.maintenance.core.errors import Invalid, NotFound, work_management_on
from backend.maintenance.core.measurements import _subject
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.part_orders import to_come
from backend.maintenance.read_cache import cached
from backend.maintenance.stock_places import StoreFinder
from backend.services.table_files import write_csv

MAX_DAYS = 365
DAYS = 30  # how far ahead the stores look unless asked, and the calendar says what's short
YEAR_CHUNK = 500  # assets and places whose year is worked out at a time, in a workspace too big to keep one of
SMALL = 1e-9
# What the jobs' side of an answer reads, in one go where every query is a round trip (Neo4j).
JOB_LABELS = ("Position", "Item", "Location", "Fitment", "Placement", "Task", "WorkOrder", "WorkPackage", "Part",
              "PartUse", "Labour", "Cost", "Stock", "PartOrder")
JOB_TYPES = ("PART_OF", "LOCATED_AT", "AT", "IN", "ON", "FOR", "OF", "RAISED_FROM", "ORDER_OF", "COMES_TO")
EACH = ("", "each", "ea", "pcs", "pc", "off")


@dataclass
class Need:
    """So many of a part, for a job or a visit, by a date."""

    part_id: str
    quantity: float
    on: str  # the day it's wanted: today when that has passed
    due: str | None
    store_id: str | None
    how: str | None  # how the store was found (StoreFinder)
    work: dict  # {kind: job | visit, id, …}
    order: tuple  # who gets them first
    instead_of: str | None = None
    short: float = 0.0
    lands: str | None = None  # when an order covers it, if one does

    def view(self) -> dict:
        return {**self.work, "on": self.on, "due": self.due, "quantity": _tidy(self.quantity),
                # With no store to look in, whether it's short isn't known.
                "short": _tidy(self.short) if self.store_id else None, "lands": self.lands}


@dataclass
class Pool:
    """A part at a store: what's there, what's coming, and who wants it."""

    on_hand: float = 0.0
    arrivals: list = field(default_factory=list)  # [(day, quantity)], by day
    undated: float = 0.0  # on order with no date, or late
    late: float = 0.0
    needs: list[Need] = field(default_factory=list)

    @property
    def on_order(self) -> float:
        return self.undated + sum(q for _, q in self.arrivals)

    @property
    def needed(self) -> float:
        return sum(n.quantity for n in self.needs)

    def share_out(self) -> None:
        """How short each need is on its day, and when an order makes it up."""
        # One visit can want a part both by its number and in place of one it superseded: by its number first.
        self.needs.sort(key=lambda n: (n.order, n.instead_of or ""))
        wanted = 0.0
        for n in self.needs:
            wanted += n.quantity
            there = self.on_hand + sum(q for day, q in self.arrivals if day <= n.on)
            n.short = min(n.quantity, max(0.0, wanted - there))
            if n.short > SMALL:
                have = self.on_hand
                for day, q in self.arrivals:
                    have += q
                    if have + SMALL >= wanted:
                        n.lands = day
                        break
            else:
                n.short = 0.0

    @property
    def peak(self) -> float:
        """The most it's ever short by."""
        wanted, most = 0.0, 0.0
        for n in self.needs:
            wanted += n.quantity
            most = max(most, wanted - self.on_hand - sum(q for day, q in self.arrivals if day <= n.on))
        return most


def _tidy(value: float) -> float:
    return round(value, 6) + 0.0


def parts_of(record: dict) -> dict[str, float]:
    """{part id: quantity} for the catalogue parts a task's needs name, or a job's copy of them."""
    from backend.maintenance.spares_year import _task_parts

    return _task_parts({"resources": record})


def named_only(record: dict) -> list[dict]:
    """The parts a task's needs name in words alone: nothing in the catalogue to look for in stock."""
    return [{"name": x.get("name") or "", "quantity": x.get("qty")} for x in record.get("spares") or []
            if not x.get("part_id")]


class _Stores:
    """The parts, stores, stock and orders of a workspace, and what's wanted of them. One answer's reading."""

    def __init__(self, m, days: int, visits: bool = True, only: set | None = None):
        self.m, self.days = m, days
        self.today = m.today()
        self.only = only
        self.plan = visit_parts(m) if visits and days > 0 else {"tasks": [], "not_on_dates": [], "unnamed": 0}
        with m._read_in_bulk(JOB_LABELS, JOB_TYPES):
            self._read()

    def _read(self) -> None:
        m = self.m
        self.find = StoreFinder(m)
        self.parts = {p["id"]: p for p in m.s.nodes(m.org, "Part")}
        self.alikes: dict[str, set[str]] = defaultdict(set)
        for a, b in m.s.pairs(m.org, "INTERCHANGEABLE"):
            self.alikes[a].add(b)
            self.alikes[b].add(a)
        self.pools: dict[tuple[str | None, str], Pool] = defaultdict(Pool)
        self.stock: dict[tuple[str, str], dict] = {}
        self._stock_and_orders()
        for n in self._superseded(self._jobs() + self._visits()):
            self.pools[(n.store_id, n.part_id)].needs.append(n)
        self.at_store: dict[str, list[tuple[str, Pool]]] = defaultdict(list)
        for (loc, pid), pool in self.pools.items():
            pool.share_out()
            if loc is not None:
                self.at_store[pid].append((loc, pool))

    # ---- what there is -------------------------------------------------------------------

    def _wanted(self, part_id: str) -> bool:
        return part_id in self.parts and (self.only is None or part_id in self.only)

    def _stock_and_orders(self) -> None:
        s, org = self.m.s, self.m.org
        held = {st["id"]: st for st in s.nodes(org, "Stock")}
        at = {sid: loc for sid, loc in s.pairs(org, "AT") if sid in held}
        for sid, pid in s.pairs(org, "OF"):
            loc = at.get(sid)
            if sid not in held or not self._wanted(pid) or loc not in self.find.places:
                continue
            self.stock[(loc, pid)] = held[sid]
            self.pools[(loc, pid)].on_hand = float(held[sid].get("quantity") or 0)
        orders = s.nodes(org, "PartOrder")
        if not orders:
            return
        part_of, store_of = dict(s.pairs(org, "ORDER_OF")), dict(s.pairs(org, "COMES_TO"))
        for o in orders:
            left, pid, loc = to_come(o), part_of.get(o["id"]), store_of.get(o["id"])
            if not left or pid is None or not self._wanted(pid) or loc not in self.find.places:
                continue
            pool, when = self.pools[(loc, pid)], o.get("expected")
            if when and when >= self.today:
                pool.arrivals.append((when, left))
            else:
                pool.undated += left
                pool.late += left if when else 0.0
        for pool in self.pools.values():
            pool.arrivals.sort()

    # ---- what's wanted -------------------------------------------------------------------

    def _last(self) -> str:
        return (date.fromisoformat(self.today) + timedelta(days=self.days)).isoformat()

    def _need(self, pid: str, qty: float, due: str | None, store, work: dict, rank: tuple) -> Need:
        on = max(due or self.today, self.today)
        return Need(pid, qty, on, due, store[0], store[1], work, (on, *rank))

    def _jobs(self) -> list[Need]:
        m, out = self.m, []
        self.on_jobs: set[str] = set()  # tasks with an open job: their next visit is the job
        if not work_management_on(m):
            return out
        for wo in m.s.nodes(m.org, "WorkOrder"):
            if wo["status"] not in OPEN_STATUSES:
                continue
            tasks = m.s.out(m.org, wo["id"], "FOR")
            self.on_jobs |= {t["id"] for t in tasks}
            left = {pid: r["left"] for pid, r in job_parts(m, wo, tasks).items() if r["left"] > SMALL}
            if not any(self._wanted(pid) for pid in left):
                continue
            on = m.s.out(m.org, wo["id"], "ON")
            subject = on[0] if on else None
            package = m.s.out(m.org, wo["id"], "RAISED_FROM")
            work = {"kind": "job", "id": wo["id"], "number": wo["number"], "title": wo["title"],
                    "subject": m._subject_brief(subject),
                    "for": {"kind": "package", "id": package[0]["id"]} if package else
                    {"kind": "task", "id": tasks[0]["id"]} if tasks else None}
            store = self.find.of_job(wo, subject)
            due = wo.get("planned_for") or wo.get("due")
            out += [self._need(pid, qty, due, store, work, (0, wo["number"])) for pid, qty in left.items()
                    if self._wanted(pid)]
        return out

    def _visits(self) -> list[Need]:
        out, last = [], self._last()
        for t in self.plan["tasks"]:
            if self.only is not None and not self.only & t["parts"].keys():
                continue
            dates = t["dates"][1:] if t["id"] in self.on_jobs else t["dates"]
            dates = [d for d in dates if d <= last]
            if not dates:
                continue
            subject = self.m.s.node(self.m.org, t["at"])
            store = self.find.at(subject)
            for d in dates:
                work = {"kind": "visit", "id": t["package"]["id"] if t["package"] else t["id"], "number": None,
                        "title": t["package"]["name"] if t["package"] else t["name"],
                        "subject": self.m._subject_brief(subject), "visit_on": d,
                        "for": {"kind": "package" if t["package"] else "task",
                                "id": t["package"]["id"] if t["package"] else t["id"]}}
                out += [self._need(pid, qty, d, store, work, (1, work["title"].lower(), work["id"]))
                        for pid, qty in t["parts"].items() if self._wanted(pid)]
        return _together(out)

    def successor(self, part_id: str) -> str | None:
        """The part that has taken this one's place, when that one is still in the catalogue."""
        last, seen, at = None, {part_id}, (self.parts.get(part_id) or {}).get("superseded_by")
        while at and at not in seen and at in self.parts:
            seen.add(at)
            last = last if self.parts[at].get("retired") else at
            at = self.parts[at].get("superseded_by")
        return last

    def _superseded(self, needs: list[Need]) -> list[Need]:
        """The needs, those for a superseded part falling on its successor once it's used up."""
        out, left = [], {}
        for n in sorted(needs, key=lambda n: n.order):
            to = self.successor(n.part_id)
            if to is None or n.store_id is None:
                out.append(n)
                continue
            key = (n.store_id, n.part_id)
            if key not in left:
                left[key] = self.pools[key].on_hand + self.pools[key].on_order
            own = min(n.quantity, left[key])
            left[key] -= own
            if own > SMALL:
                out.append(replace(n, quantity=own))
            if n.quantity - own > SMALL:
                out.append(replace(n, part_id=to, quantity=n.quantity - own, instead_of=n.part_id))
        return out

    # ---- telling it ----------------------------------------------------------------------

    def part(self, part_id: str) -> dict:
        pt = self.parts[part_id]
        return {k: pt.get(k) for k in ("id", "part_number", "name", "unit", "unit_cost")} | {
            "retired": bool(pt.get("retired"))}

    def elsewhere(self, store_id: str | None, part_id: str) -> list[dict]:
        """The other stores with some of this part free."""
        rows = [{"location": self.find.brief(loc), "free": _tidy(pool.on_hand - pool.needed)}
                for loc, pool in self.at_store[part_id] if loc != store_id and pool.on_hand - pool.needed > SMALL]
        return sorted(rows, key=lambda r: (-r["free"], r["location"]["name"].lower()))

    def spare(self, part_id: str) -> list[dict]:
        """How many of a part each store could do without: over its reorder point, with what's on order, once its
        own needs are met. As ``elsewhere`` says it."""
        rows = [{"location": self.find.brief(loc), "free": _tidy(
                    pool.on_hand + pool.on_order - pool.needed
                    - ((self.stock.get((loc, part_id)) or {}).get("reorder_point") or 0))}
                for loc, pool in self.at_store[part_id]]
        return sorted((r for r in rows if r["free"] > SMALL), key=lambda r: (-r["free"], r["location"]["name"].lower()))

    def alike(self, store_id: str | None, part_id: str) -> list[dict]:
        """The interchangeable parts this store has some of, free."""
        out = []
        for other in (self.parts[i] for i in self.alikes[part_id] if i in self.parts):
            pool = self.pools.get((store_id, other["id"]))
            if pool is not None and not other.get("retired") and pool.on_hand - pool.needed > SMALL:
                out.append({"id": other["id"], "part_number": other["part_number"], "name": other["name"],
                            "free": _tidy(pool.on_hand - pool.needed)})
        return sorted(out, key=lambda r: r["part_number"].lower())


def _short_of(st: _Stores, whose) -> dict:
    """What will be short, for the work asked about: {``whose(need)``: [{part, short, lands}]} by part number, leaving out
    where that's None. Work with no store to look in isn't known to be short."""
    out: dict = defaultdict(list)
    for (loc, pid), pool in st.pools.items():
        for n in pool.needs:
            if loc and n.short and (work := whose(n)) is not None:
                out[work].append({"part": st.part(pid), "short": _tidy(n.short), "lands": n.lands})
    return {work: sorted(rows, key=lambda r: (r["part"]["part_number"] or "").lower()) for work, rows in out.items()}


def _together(needs: list[Need]) -> list[Need]:
    """One need for each part at each visit, however many of its tasks use it."""
    seen: dict[tuple, Need] = {}
    for n in needs:
        key = (n.work["id"], n.on, n.due, n.part_id, n.store_id)
        if key in seen:
            seen[key].quantity += n.quantity
        else:
            seen[key] = n
    return list(seen.values())


def job_parts(m, wo: dict, tasks: list[dict] | None = None) -> dict[str, dict]:
    """The catalogue parts a job is planned to use: {part id: {planned, used, left, own, tasks}}. ``planned``
    is what its tasks say, or its own list where that says something else (``own``); ``used``, what's been
    recorded on it, the part itself or one that stands in for it; ``left``, what it still needs."""
    tasks = m.s.out(m.org, wo["id"], "FOR") if tasks is None else tasks
    held = {entry["task_id"]: entry for entry in wo.get("needs") or []}
    nodes = {t["id"]: t for t in tasks}
    skipped = {c["task_id"] for c in wo.get("checklist") or []
               if c.get("task_id") and not c.get("step") and m._line_state(c) == "not_done"}
    out: dict[str, dict] = {}

    def row(pid: str) -> dict:
        return out.setdefault(pid, {"planned": 0.0, "used": 0.0, "left": 0.0, "own": False, "tasks": []})

    for tid in dict.fromkeys([line["task_id"] for line in wo.get("lines") or []] or [*nodes]):
        if tid in skipped:
            continue
        record = held.get(tid) or (nodes.get(tid) or m.s.node(m.org, tid, "Task") or {}).get("resources") or {}
        for pid, qty in parts_of(record).items():
            r = row(pid)
            r["planned"] += qty
            r["tasks"].append((held.get(tid) or nodes.get(tid) or {}).get("name") or "")
    for pid, qty in (wo.get("planned_parts") or {}).items():
        row(pid).update(planned=qty, own=True)
    if not out:
        return out
    used = dict(_consumed(m).get(wo["id"]) or {})
    for e in m.s.inn(m.org, wo["id"], "OF"):
        if e["label"] == "PartUse" and not e.get("removed") and e.get("part_id"):
            used[e["part_id"]] = used.get(e["part_id"], 0.0) + float(e["quantity"])
    for pid, r in out.items():
        r["used"] = used.pop(pid, 0.0)
    for pid, r in out.items():  # what was used in its place
        if used and r["used"] < r["planned"]:
            for other in stand_ins(m, pid):
                take = min(used.get(other, 0.0), r["planned"] - r["used"])
                if take > SMALL:
                    r["used"] += take
                    used[other] -= take
    for r in out.values():
        r["left"] = _tidy(max(0.0, r["planned"] - r["used"]))
    return out


def _consumed(m) -> dict[str, dict[str, float]]:
    """{job id: {part id: how much}} for the consumables recorded on jobs (at a position, not on the job's own
    list of parts)."""
    memo = m._memo.get("consumed_on_jobs")
    if memo is None:
        memo = m._memo["consumed_on_jobs"] = {}
        for u in m.s.nodes(m.org, "ConsumableUse"):
            if u.get("work_order_id") and u.get("part_id") and not u.get("removed"):
                on = memo.setdefault(u["work_order_id"], {})
                on[u["part_id"]] = on.get(u["part_id"], 0.0) + float(u["qty"])
    return memo


def stand_ins(m, part_id: str) -> list[str]:
    """What can be used in a part's place: what supersedes it, then what's interchangeable with any of them."""
    pt = m.s.node(m.org, part_id, "Part")
    if pt is None:
        return []
    chain = [pt, *m._successors(pt)]
    out = [x["id"] for x in chain[1:]]
    for x in chain:
        out += [a["id"] for a in m.s.out(m.org, x["id"], "INTERCHANGEABLE") if a["id"] not in out and a["id"] != part_id]
    return out


def visit_parts(m) -> dict:
    """The next 12 months of every task that uses a catalogue part: {tasks: [{id, name, at, package, dates,
    parts}], not_on_dates: [{task, position, reason}], unnamed}. The dates are the plan's year's, as it's kept
    (kept_year.py). Kept too, until the graph changes (read_cache.py): read it, don't change it."""
    key = ("visit_parts", m.org, m.today(), str(m.time_zone), work_management_on(m))
    return cached(m.s, key, lambda: _visit_parts(m), frozen=True, series=True)


def _years(m) -> list[kept_year.Kept]:
    """The plan's year for everything here: the kept one, or, with too many tasks to keep one, those of the assets
    with a task that uses a part, some at a time."""
    if not kept_year.too_many(m):
        return [kept_year.year(m)]
    designs, on = m._design_ids(), set()
    with m._read_in_bulk():
        for task in m.s.nodes(m.org, "Task"):
            record = task.get("resources") or {}
            if not task.get("retired") and (parts_of(record) or named_only(record)):
                subject = _subject(m.s, m.org, task)
                if subject is not None and not subject.get("retired") and subject["id"] not in designs:
                    on.add(subject["id"])
    ids = sorted(on)
    return [kept_year.year_on(m, set(ids[at:at + YEAR_CHUNK])) for at in range(0, len(ids), YEAR_CHUNK)]


def _visit_parts(m) -> dict:
    rows, undated, unnamed = [], [], 0
    years = _years(m)  # before the rest is read at once, so it's never kept from a graph read earlier
    home: dict[str, str] = {}  # where each package is
    with m._read_in_bulk():
        for year in years:
            for t in year.tasks.values():
                unnamed += t["uses"]["in_words"]
                if not t["uses"]["parts"]:
                    continue
                if t["why"]:
                    undated.append({"task": {"id": t["id"], "name": t["name"]}, "position": t["position"],
                                    "reason": t["why"]})
                if not t["days"]:  # one that's on no date may still be owed once
                    continue
                package = year.packages[t["package_id"]] if t["package_id"] else None
                if package and package["id"] not in home:
                    home[package["id"]] = m._package_subject(m.s.node(m.org, package["id"], "WorkPackage"))["id"]
                rows.append({"id": t["id"], "name": t["name"], "parts": t["uses"]["parts"], "dates": t["days"],
                             "at": home[package["id"]] if package else t["position"]["id"],
                             "package": package and {"id": package["id"], "name": package["name"]}})
    rows.sort(key=lambda r: (r["at"], r["name"], r["id"]))
    undated.sort(key=lambda r: (r["position"]["name"], r["task"]["name"], r["task"]["id"]))
    return {"tasks": rows, "not_on_dates": undated, "unnamed": unnamed}


def _days(days) -> int:
    try:
        n = int(DAYS if days in (None, "") else days)
    except (TypeError, ValueError):
        raise Invalid("days is a whole number, such as 30, 90 or 365.") from None
    if not 1 <= n <= MAX_DAYS:
        raise Invalid(f"Look 1 to {MAX_DAYS} days ahead: the plan's dates go a year on.")
    return n


class PartNeedOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: what's needed from the stores."""

    def stores(self, part_id: str | None = None, location_id: str | None = None) -> dict:
        """Every part in every store, or one part's or one store's: ``rows`` [{part, location (null: in no store, or
        needed by a job with no store chosen), shelf, on_hand, needed (by open jobs), free (null where there's no
        store), short (the most those jobs are ever short by, counting what's on order from the day it's expected;
        null with no store), on_order, late, expected, reorder_point, keep_up_to, low, counted_on, value}], ``stores`` (every
        one) and what each one's stock is worth, and ``value`` {total, no_cost} of the rows. The value is what's on
        hand at each part's own cost; ``no_cost``: the parts on hand that have none."""
        for ref, label in ((part_id, "Part"), (location_id, "Location")):
            if ref:
                self._get(ref, label)
        st = _Stores(self, 0, visits=False)
        rows, seen = [], set()
        for (loc, pid), pool in st.pools.items():
            node = st.stock.get((loc or "", pid)) or {}
            if not (pool.needs or pool.on_order or node):
                continue
            seen.add(pid)
            cost = st.parts[pid].get("unit_cost")
            reorder = node.get("reorder_point")
            free = _tidy(pool.on_hand - pool.needed) if loc else None
            rows.append({
                "part": st.part(pid), "location": st.find.brief(loc), "shelf": node.get("shelf") or "",
                "on_hand": _tidy(pool.on_hand), "needed": _tidy(pool.needed), "free": free,
                "short": _tidy(max(0.0, pool.peak)) if loc else None,
                "on_order": _tidy(pool.on_order), "late": _tidy(pool.late),
                "expected": pool.arrivals[0][0] if pool.arrivals else None,
                "reorder_point": reorder, "keep_up_to": node.get("keep_up_to"),
                "low": reorder is not None and pool.on_hand <= reorder,
                "counted_on": (node.get("counted") or {}).get("on"),
                "value": None if cost is None else round(pool.on_hand * cost, 2)})
        rows += [{"part": st.part(pid), "location": None, "shelf": "", "on_hand": 0.0, "needed": 0.0, "free": None, "short": None,
                  "on_order": 0.0, "late": 0.0, "expected": None, "reorder_point": None, "keep_up_to": None,
                  "low": False, "counted_on": None, "value": None}
                 for pid, pt in st.parts.items() if pid not in seen and not pt.get("retired")]
        rows.sort(key=lambda r: ((r["part"]["part_number"] or "").lower(), r["location"] is None,
                                 (r["location"] or {}).get("name", "").lower()))
        stores = sorted(({**st.find.brief(i), "parts": sum(1 for r in rows if (r["location"] or {}).get("id") == i),
                          "value": round(sum(r["value"] or 0 for r in rows if (r["location"] or {}).get("id") == i), 2)}
                         for i in st.find.stores), key=lambda x: x["name"].lower())
        rows = [r for r in rows if (not part_id or r["part"]["id"] == part_id)
                and (not location_id or (r["location"] or {}).get("id") == location_id)]
        return {"today": st.today, "rows": rows, "stores": stores, "value": {
            "total": round(sum(r["value"] or 0 for r in rows), 2),
            "no_cost": len({r["part"]["id"] for r in rows if r["on_hand"] and r["value"] is None})}}

    def run_out(self, days=30) -> dict:
        """Will the stores run out? For the open jobs and the visits due in the next ``days`` (at most a year):
        ``short`` [{part, location, on_hand, on_order, late, needed, short (the most it's ever short by), first
        (the first day), works [{kind: job | visit, id, number, title, subject, on, due, quantity, short, lands
        (the day an order makes it up; null: none does)}], elsewhere, alike}], soonest first; ``no_store``, the
        parts of work with no store chosen (whether they're short isn't known); ``covered``, how many parts are needed
        and there in time."""
        days = _days(days)
        st = _Stores(self, days)
        last, short, none, covered = st._last(), [], [], 0
        for (loc, pid), pool in st.pools.items():
            pool.needs = [n for n in pool.needs if n.on <= last]
            if not pool.needs:
                continue
            row = {"part": st.part(pid), "location": st.find.brief(loc), "on_hand": _tidy(pool.on_hand),
                   "on_order": _tidy(pool.on_order), "late": _tidy(pool.late), "needed": _tidy(pool.needed),
                   "works": [n.view() | ({"instead_of": st.part(n.instead_of)} if n.instead_of else {})
                             for n in pool.needs]}
            if loc is None:
                none.append({**row, "first": pool.needs[0].on, "elsewhere": st.elsewhere(None, pid)})
            elif pool.peak > SMALL:
                first = next(n for n in pool.needs if n.short)
                short.append({**row, "short": _tidy(pool.peak), "first": first.on,
                              "elsewhere": st.elsewhere(loc, pid), "alike": st.alike(loc, pid)})
            else:
                covered += 1

        def soonest(r):
            return r["first"], (r["part"]["part_number"] or "").lower(), (r["location"] or {}).get("name", "").lower()

        return {"today": st.today, "days": days, "to": last, "short": sorted(short, key=soonest),
                "no_store": sorted(none, key=soonest), "covered": covered,
                "not_on_dates": st.plan["not_on_dates"], "unnamed": st.plan["unnamed"]}

    def to_buy(self, days=30) -> dict:
        """What to buy: for each part at each store, what's on hand and on order, less what the open jobs and the
        visits in the next ``days`` need, is what's left. Below the reorder point (or below nothing, without one)
        it's bought: up to ``keep_up_to`` when that's set, else back to the reorder point. ``rows`` [{part,
        location, buy, on_hand, on_order, needed, left, reorder_point, keep_up_to, first (the first day it's
        short), cost, supplier (its last), lead_time_days, elsewhere (what other stores have free; for work with no store
        chosen, what they have over their own reorder points, which it counts)}], and ``cost`` {total, no_cost}."""
        days = _days(days)
        st = _Stores(self, days)
        last, rows = st._last(), []
        suppliers = self._last_suppliers()
        for (loc, pid), pool in st.pools.items():
            pool.needs = [n for n in pool.needs if n.on <= last]
            node = st.stock.get((loc or "", pid)) or {}
            reorder, up_to = node.get("reorder_point"), node.get("keep_up_to")
            pt = st.parts[pid]
            if pt.get("retired") or st.successor(pid):
                continue  # it isn't bought any more: what's needed falls on what took its place
            left = pool.on_hand + pool.on_order - pool.needed
            others = st.spare(pid) if loc is None else st.elsewhere(loc, pid)
            if loc is None:  # no store to look in, so any store's spare ones will do
                left += sum(x["free"] for x in others)
            floor = reorder if reorder is not None else up_to if up_to is not None else 0.0
            # At the reorder point is time to buy when there's a level to buy up to; without one there's nothing to add.
            due = left <= floor + SMALL if up_to is not None and reorder is not None else left < floor - SMALL
            buy = (up_to if up_to is not None else floor) - left
            if not due or buy <= SMALL:
                continue
            if (pt.get("unit") or "").strip().lower() in EACH:
                buy = float(math.ceil(buy - SMALL))
            cost = pt.get("unit_cost")
            first = next((n for n in pool.needs if n.short or loc is None), None)
            rows.append({
                "part": st.part(pid), "location": st.find.brief(loc), "buy": _tidy(buy),
                "on_hand": _tidy(pool.on_hand), "on_order": _tidy(pool.on_order), "late": _tidy(pool.late),
                "needed": _tidy(pool.needed), "left": _tidy(left), "reorder_point": reorder, "keep_up_to": up_to,
                "first": first and first.on, "cost": None if cost is None else round(buy * cost, 2),
                "supplier": suppliers.get(pid, ""), "lead_time_days": pt.get("lead_time_days"),
                "elsewhere": others})
        rows.sort(key=lambda r: (r["first"] or "9999", (r["part"]["part_number"] or "").lower(),
                                 (r["location"] or {}).get("name", "").lower()))
        return {"today": st.today, "days": days, "to": last, "rows": rows,
                "cost": {"total": round(sum(r["cost"] or 0 for r in rows), 2),
                         "no_cost": sum(1 for r in rows if r["cost"] is None)}}

    def _last_suppliers(self) -> dict[str, str]:
        """Who each part was last ordered from."""
        part_of = dict(self.s.pairs(self.org, "ORDER_OF"))
        return {part_of[o["id"]]: o["supplier"] for o in sorted(
            self.s.nodes(self.org, "PartOrder"), key=lambda o: (o["placed"], o["id"])) if o.get("supplier")}

    def _family(self, part_ids) -> set[str]:
        """These parts, what they supersede and what supersedes them: everything a need can fall on."""
        parts = self.s.nodes(self.org, "Part")
        out, grew = set(part_ids), True
        links = [(p["id"], p["superseded_by"]) for p in parts if p.get("superseded_by")]
        while grew:
            more = {x for a, b in links if a in out or b in out for x in (a, b)} - out
            out |= more
            grew = bool(more)
        for pid in list(out):
            out |= {a["id"] for a in self.s.out(self.org, pid, "INTERCHANGEABLE")}
        return out

    def job_parts(self, work_order_id: str) -> dict:
        """A job's planned parts and whether they're there: ``store`` it draws on ({id, name, how: chosen | only |
        place}, or null), ``parts`` [{part, planned, own (its own list says so), used, left, on_hand, before (what
        earlier work takes first), short, lands, elsewhere, alike}] and ``unnamed``, parts its tasks name in words
        only. The part is what will be used: ``instead_of`` names one it has superseded."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        subject = next(iter(self.s.out(self.org, work_order_id, "ON")), None)
        planned = job_parts(self, wo)
        record = [n for entry in wo.get("needs") or [] for n in named_only(entry)]
        live = wo["status"] in OPEN_STATUSES
        find = StoreFinder(self)
        store_id, how = find.of_job(wo, subject)
        out = {"id": wo["id"], "number": wo["number"], "status": wo["status"], "unnamed": record,
               "store": store_id and {**find.brief(store_id), "how": how}, "parts": [],
               "stores": sorted((find.brief(i) for i in find.stores), key=lambda x: x["name"].lower())}
        if not planned:
            return out
        on = max(wo.get("planned_for") or wo.get("due") or self.today(), self.today())
        ahead = (date.fromisoformat(on) - date.fromisoformat(self.today())).days
        # Only what comes before it can take its parts, and only work that uses the same ones.
        st = _Stores(self, min(ahead, MAX_DAYS), visits=live, only=self._family(planned)) if live else None
        for pid, r in planned.items():
            pt = self.s.node(self.org, pid, "Part")
            if pt is None:
                continue
            row = {"part": {k: pt.get(k) for k in ("id", "part_number", "name", "unit", "unit_cost")},
                   "planned": _tidy(r["planned"]), "own": r["own"], "tasks": [t for t in r["tasks"] if t],
                   "used": _tidy(r["used"]), "left": r["left"] if live else 0.0}
            pieces = [] if st is None else [
                (loc, p, pool, n) for (loc, p), pool in st.pools.items() for n in pool.needs
                if n.work["kind"] == "job" and n.work["id"] == wo["id"] and (n.instead_of or p) == pid]
            row["from"] = [{
                "part": st.part(p), "quantity": _tidy(n.quantity), "on_hand": _tidy(pool.on_hand),
                "shelf": (st.stock.get((loc or "", p)) or {}).get("shelf") or "",
                "before": _tidy(sum(x.quantity for x in pool.needs if x.order < n.order)),
                "on_order": _tidy(pool.on_order), "late": _tidy(pool.late), "short": _tidy(n.short) if loc else None,
                "lands": n.lands, "elsewhere": st.elsewhere(loc, p) if n.short or loc is None else [],
                "alike": st.alike(loc, p) if n.short else []} for loc, p, pool, n in pieces]
            row["short"] = _tidy(sum(x["short"] or 0 for x in row["from"]))
            out["parts"].append(row)
        out["parts"].sort(key=lambda r: (r["part"]["part_number"] or "").lower())
        out["short"] = sum(1 for r in out["parts"] if r["short"])
        return out

    def jobs_short(self, work_orders: list[dict]) -> dict[str, list[dict]]:
        """Which of these open jobs will find a part short, as each one's own page says it (:meth:`job_parts`), read
        once for them all: {job id: [{part, short, lands}]}, with only those that will. Nothing is worked out where
        there's no store, or none of them plans a part."""
        if not work_orders or not StoreFinder(self).stores:
            return {}
        with self._read_in_bulk(JOB_LABELS, JOB_TYPES):
            planned = {pid for wo in work_orders for pid, r in job_parts(self, wo).items() if r["left"] > SMALL}
        if not planned:
            return {}
        today, wanted = self.today(), {wo["id"] for wo in work_orders}
        last = max(max(wo.get("planned_for") or wo.get("due") or today, today) for wo in work_orders)
        ahead = (date.fromisoformat(last) - date.fromisoformat(today)).days
        st = _Stores(self, min(ahead, MAX_DAYS), only=self._family(planned))
        return _short_of(st, lambda n: n.work["id"] if n.work["kind"] == "job" and n.work["id"] in wanted else None)

    def work_short(self) -> dict[tuple[str, str | None], list[dict]]:
        """The open jobs and the visits to come that will find a part short in the next :data:`DAYS` days, as "Will I run
        out" says: {(the job, None) or (the visit's package or task, its day): [{part, short, lands}]}. Kept until the
        graph changes: read it, don't change it. Nothing is worked out where there's no store."""

        def found() -> dict:
            if not StoreFinder(self).stores:
                return {}
            st = _Stores(self, DAYS)
            last = st._last()
            return _short_of(st, lambda n: (n.work["id"], n.work.get("visit_on")) if n.on <= last else None)

        key = ("work_short", self.org, self.today(), str(self.time_zone), work_management_on(self))
        return cached(self.s, key, found, frozen=True, series=True)

    def visits_short(self, subject_id: str | None = None, package_id: str | None = None) -> dict:
        """The visits (and jobs raised for them) of a plan, or of one package, that will find a part short in the
        next year: ``visits`` [{for: {kind: package | task, id}, on, job, parts [{part, quantity, short, lands,
        location}]}]. ``no_store``: how many have parts and no store to look in. ``stores``: how many stores there
        are; with none there's nothing to look in, and nothing is worked out."""
        inside = self._short_scope(subject_id, package_id)
        stores = len(StoreFinder(self).stores)
        if not stores:
            return {"visits": [], "no_store": 0, "stores": 0}
        st = _Stores(self, MAX_DAYS)
        found: dict[tuple, dict] = {}
        for (loc, pid), pool in st.pools.items():
            for n in pool.needs:
                ref = n.work["for"]
                if ref is None or (ref["kind"], ref["id"]) not in inside or not (n.short or loc is None):
                    continue
                key = (ref["kind"], ref["id"], n.due, n.work["id"])
                v = found.setdefault(key, {"for": ref, "on": n.due, "title": n.work["title"],
                                           "job": {"id": n.work["id"], "number": n.work["number"]}
                                           if n.work["kind"] == "job" else None, "parts": [], "no_store": 0})
                if loc is None:
                    v["no_store"] += 1
                else:
                    v["parts"].append({"part": st.part(pid), "quantity": _tidy(n.quantity), "short": _tidy(n.short),
                                       "lands": n.lands, "location": st.find.brief(loc)})
        rows = sorted(found.values(), key=lambda v: (v["on"] or "", v["title"].lower()))
        for v in rows:
            v["parts"].sort(key=lambda r: (r["part"]["part_number"] or "").lower())
        return {"visits": [v for v in rows if v["parts"]], "no_store": sum(1 for v in rows if v["no_store"]),
                "stores": stores}

    def _short_scope(self, subject_id, package_id) -> set[tuple[str, str]]:
        """The packages and lone tasks asked about, as a need's ``for`` names them."""
        if package_id:
            return {("package", self._package_chain(self._get(package_id, "WorkPackage"))[-1]["id"])}
        node = self.s.node(self.org, str(subject_id or ""))
        if node is not None and node["label"] == "Plan":
            node = self._plan_subject(node["id"])
        if node is None or node["label"] not in ("Position", "Location"):
            raise NotFound(subject_id)
        ids, _ = self._plan_scope(node)
        index = self._package_index()
        out = set()
        for nid in ids:
            for t in self._tasks_on(nid):
                entry = index.get(t["id"])
                out.add(("package", entry["root"]["id"]) if entry and entry["active"] else ("task", t["id"]))
        return out


BUY_COLUMNS = ("Part number", "Part", "Unit", "Store", "Buy", "Last supplier", "Cost each", "Cost", "On hand",
               "On order", "Needed", "Reorder point", "Keep up to", "First short", "Lead time (days)", "Part id")


def buy_csv(out: dict) -> bytes:
    """What to buy as a CSV file, a row for each part at each store: plain numbers, no units in the cells."""

    def num(v):
        return None if v is None else int(v) if float(v).is_integer() else round(v, 6)

    buf = io.BytesIO()
    write_csv(buf, BUY_COLUMNS, ([
        r["part"]["part_number"], r["part"]["name"], r["part"]["unit"], (r["location"] or {}).get("name"),
        num(r["buy"]), r["supplier"], num(r["part"]["unit_cost"]), num(r["cost"]), num(r["on_hand"]), num(r["on_order"]),
        num(r["needed"]), num(r["reorder_point"]), num(r["keep_up_to"]), r["first"], num(r["lead_time_days"]),
        r["part"]["id"]] for r in out["rows"]))
    return buf.getvalue()
