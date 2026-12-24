"""What a performance read goes by: the workspace's records in bulk, and which are in the part asked about.

Everything is read once, a kind at a time, whatever the size (``export_all.Reader``), never holding the
store between reads. Where a job belongs is what it's on: a position; for an item, the position it was
fitted at that day (else where it is now); or a place, for a round. Places and the asset tree are as they
are now: a pump moved to another site takes its history there.
"""

from __future__ import annotations

from typing import Any

from backend.maintenance.core.measurements import _on_event_only
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.export_all import SEP, Reader

#: Where the rows are gathered for the table by asset: a position, a place, or an item that isn't fitted.
Group = tuple[str, str]


def in_bulk(m):
    """A performance read's own bulk read (``Maintenance._read_in_bulk``): with where each package was made and what each repair found, so a
    store in another process is asked the same number of times however many jobs there are."""
    return m._read_in_bulk(types=(*m.BULK_TYPES, "PLANNED_FOR", "PLANNED_AT", "FOUND"))


class Facts:
    """The records behind the figures, for a period (``start`` to ``end``, days) and a scope: a position (it and
    everything inside it), a location (every position there, and work on the place itself), or None for all."""

    def __init__(self, m, start: str, end: str, scope: dict | None = None):
        self.m, self.start, self.end, self.scope = m, start, end, scope
        self.today: str = m.today()
        self.r = Reader(m)
        self.designs: set[str] = set(m._design_ids())
        self._fitments: dict[str, list[tuple[str, str | None, str]]] | None = None
        self._fitted_on: dict[str, list[str]] | None = None
        self._out: dict[str, bool] = {}
        self._chains: dict[str, tuple[str, ...]] = {}
        self._groups: dict[tuple[str, str], Group | None] = {}
        self._places: set[str] = set(m._location_ids_in(scope["id"])) if scope and scope["label"] == "Location" else set()
        self.tasks: dict[str, dict] = {t["id"]: t for t in self.r.nodes("Task")}
        self.packages: dict[str, dict] = {p["id"]: p for p in self.r.nodes("WorkPackage")}
        #: The jobs in scope, each with ``at`` (what it belongs to), ``group``, ``task_ids`` and ``package_id``.
        self.jobs: list[dict[str, Any]] = []
        #: Jobs outside it with a line for something inside it.
        self.jobs_elsewhere = 0
        self._counted: dict[str, dict] = {}
        self._dues: dict[str, str | None] = {}
        #: The tasks with a job open for them, wherever it is.
        self.open_for: dict[str, list[dict]] = {}
        for w in self.r.nodes("WorkOrder"):
            self._job(w)

    def _job(self, w: dict) -> None:
        if w["status"] in OPEN_STATUSES:
            for task_id in self.r.out(w["id"], "FOR"):
                self.open_for.setdefault(task_id, []).append(w)
        on = self.r.one(w["id"], "ON")
        at = self.belongs(on, w.get("closed") or w.get("due") or w.get("opened"))
        group = self.group(at)
        if group is None:
            if self.scope and self.scope["label"] == "Position" and self._touches(w):
                self.jobs_elsewhere += 1
            return
        self.jobs.append({**w, "at": at, "group": group, "task_ids": self.r.out(w["id"], "FOR"),
                          "package_id": self.r.one(w["id"], "RAISED_FROM")})

    def _touches(self, w: dict) -> bool:
        """Whether a job outside the scope was done in the period and has a line for something in it."""
        if w["status"] != "closed" or not self.within(w.get("closed")):
            return False
        return any(x.get("position_id") and self.group(x["position_id"]) for x in w.get("lines") or [])

    def within(self, day: str | None) -> bool:
        return bool(day) and self.start <= str(day)[:10] <= self.end

    # -- where things belong --

    def belongs(self, on: str | None, day: str | None = None) -> str | None:
        """The position or place something on ``on`` belongs to; an item that has never been fitted stays itself."""
        if self.r.kind(on) != "item":
            return on
        spans = self._fitted(str(on))
        if not spans:
            return on
        held = next((at for a, b, at in spans if day and a <= day and (b is None or day <= b)), None)
        return held or max(spans, key=lambda x: (x[1] is None, x[0]))[2]

    def _fitted(self, item_id: str) -> list[tuple[str, str | None, str]]:
        """Where an item has been fitted: (from, to, position)."""
        if self._fitments is None:
            self._fitments = {}
            for f in self.r.nodes("Fitment"):
                at, item = self.r.one(f["id"], "AT"), self.r.one_in(f["id"], "IN")
                if at and item and not f.get("voided"):
                    self._fitments.setdefault(item, []).append((str(f.get("from") or "")[:10], f.get("to"), at))
        return self._fitments.get(item_id) or []

    def chain(self, position_id: str) -> tuple[str, ...]:
        """A position and those it's inside, nearest first (through the item that carries it to where that's fitted)."""
        if position_id not in self._chains:
            out, at = [], position_id
            while at and at not in out:
                out.append(at)
                up = self.r.one(at, "PART_OF")
                at = (self.belongs(up) if self.r.kind(up) == "item" else up) or ""
                if self.r.kind(at) != "position":
                    break
            self._chains[position_id] = tuple(out)
        return self._chains[position_id]

    def group(self, at: str | None) -> Group | None:
        """The row of the table by asset that work at ``at`` goes on, or None outside the scope: the level just
        below a position asked about, else the top asset (of those at a place, the topmost one there)."""
        if at is None:
            return None
        key = (at, "")
        if key not in self._groups:
            self._groups[key] = self._find_group(at)
        return self._groups[key]

    def _find_group(self, at: str) -> Group | None:
        kind, scope = self.r.kind(at), self.scope
        if kind == "position":
            chain = self.chain(at)
            if at in self.designs or chain[-1] in self.designs:
                return None
            if scope is None:
                return "position", chain[-1]
            if scope["label"] == "Position":
                if scope["id"] not in chain:
                    return None
                i = chain.index(scope["id"])
                return "position", chain[i - 1] if i else at
            there = [p for p in chain if self.r.location_of(p) in self._places]
            return ("position", there[-1]) if there else None
        if kind == "location":
            return ("location", at) if scope is None or at in self._places else None
        # An item that has never been fitted: in a store, or away.
        if kind != "item":
            return None
        if scope is None:
            return "item", at
        if scope["label"] == "Location":
            return ("item", at) if self._stored(at) in self._places else None
        return None

    def _stored(self, item_id: str) -> str | None:
        """The place an item that isn't fitted was last put."""
        found = [(p.get("from") or "", self.r.one(p["id"], "AT")) for p in
                 (self.m.s.node(self.m.org, x) or {} for x in self.r.out(item_id, "IN")) if p.get("label") == "Placement"]
        return max(found, key=lambda x: x[0])[1] if found else None

    def retired(self, on: str) -> bool:
        node = self.r.positions.get(on) or self.r.locations.get(on) or (
            self.m.s.node(self.m.org, on) if self.r.kind(on) == "item" else None) or {}
        return bool(node.get("retired"))

    def name(self, id: str | None) -> str:
        return self.r.name(id)

    def path(self, at: str | None) -> str:
        """What a row is at, in words: its name with what it's inside, as the asset tree has it."""
        if at is None:
            return ""
        if self.r.kind(at) == "position":
            return SEP.join(self.name(p) for p in reversed(self.chain(at)))
        return self.r.path(at) or self.name(at)

    def words(self, at: str | None) -> str:
        """The same as the app's pages write it."""
        return self.path(at).replace(SEP, " › ")

    def above(self, at: str) -> list[dict]:
        """What something is inside, the outermost first: [{kind, id, name}]."""
        up = list(self.chain(at)[1:]) if self.r.kind(at) == "position" else []
        if self.r.kind(at) == "location":
            on = self.r.one(at, "PART_OF")
            while on and on not in up:
                up.append(on)
                on = self.r.one(on, "PART_OF")
        return [{"kind": self.r.kind(x), "id": x, "name": self.name(x)} for x in reversed(up)]

    def place(self, group: Group) -> dict:
        kind, id = group
        return {"kind": kind, "id": id, "name": self.name(id), "path": self.words(id), "retired": self.retired(id)}

    # -- when tasks are due --

    def counted(self, task: dict) -> dict:
        """A task as its schedule counts it now (``restarted``), worked out once."""
        if task["id"] not in self._counted:
            self._counted[task["id"]] = self.m.restarted(task) if self._may_restart(task) else task
        return self._counted[task["id"]]

    def _may_restart(self, task: dict) -> bool:
        """Whether anything but its own record can move a task's schedule (as the asset tree's read asks): most have
        never been restarted, deferred or had an item fitted under them, and cost no reading of their own."""
        if task.get("restart") or task.get("visit_changes") or task.get("counts_from") == "plan" \
                or task.get("done_before_fit"):
            return True
        on = self.r.one(task["id"], "ON")
        if self.r.kind(on) != "position":
            return self.r.kind(on) == "item"
        if not task.get("last_done") and self._fit_days(str(on)):
            return True  # never done: a scheduled replacement counts from the fitting, whenever that was
        since = min(task.get("start") or "", task.get("last_done") or "9999")
        return any(day >= since for p in self.chain(str(on)) for day in self._fit_days(p))

    def _fit_days(self, position_id: str) -> list[str]:
        """The days something was fitted at a position."""
        if self._fitted_on is None:
            self._fitted("")  # reads the fitments
            self._fitted_on = {}
            for spans in (self._fitments or {}).values():
                for day, _, at in spans:
                    self._fitted_on.setdefault(at, []).append(day)
        return self._fitted_on.get(position_id) or []

    def out_today(self, on: str) -> bool:
        """Whether something, or what it's inside, is out of service today: nothing on it is due then."""
        if on not in self._out:
            self._out[on] = bool(self.m._out_of_service_on(on, self.today))
        return self._out[on]

    def task_due(self, task: dict) -> str | None:
        """When a task is next due on its own limits, on the day it's held."""
        if task["id"] not in self._dues:
            on_item = self.r.kind(self.r.one(task["id"], "ON")) == "item"
            self._dues[task["id"]] = self.m._tree_task_due(self.counted(task), "Item" if on_item else "",
                                                           lambda t: False)
        return self._dues[task["id"]]

    # -- what a job is --

    def by_event(self, w: dict) -> bool:
        """Whether a job was raised by something that happened (its task's trigger, or an alarm), not a date."""
        if self.r.one(w["id"], "ALARM_FOR"):
            return True
        if w["package_id"] or not w["task_ids"]:
            return False
        task = self.tasks.get(w["task_ids"][0]) or {}
        return bool(task.get("trigger")) and (
            _on_event_only(task) or str(w.get("notes") or "").startswith("Raised by: "))
