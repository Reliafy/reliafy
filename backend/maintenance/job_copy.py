"""A job copied, to be done again (Dec 2026).

The copy is on the same asset and says the same: its words, steps, permits and tools, priority, parts and
people, with a new date. It isn't its original's tasks' work: it's **for** none of them, so closing it renews no
task and it never counts as a plan's visit, and what those tasks say later doesn't reach it. A package's job is
copied as one list of steps.

New event (older logs replay unchanged), right after the copy's own ``work_order.opened``: ``work_order.copied
{id, from, instructions, checklist, needs, planned_parts, parts_store, on}``. ``checklist``: its lines, none of
them answered, each with what it asks. ``needs``: what the work needs, as entries that name no task (job_needs.py);
``planned_parts`` {part id: how many}, the job's own list (part_needs.py).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _text
from backend.maintenance.assigned import people_on
from backend.maintenance.part_needs import job_parts
from backend.maintenance.store import GraphStore

#: What an entry of a job's needs keeps on a copy: not the task, nor why it's in the plan.
_NEEDS = ("permits", "isolation", "access_equipment", "downtime_hours", "labour", "tools", "spares", "consumables",
          "trade", "method", "duration_hours")


def _copied(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {
        "copied_from": p["from"], "instructions": p.get("instructions") or "",
        "checklist": [{**c, "done": False} for c in p.get("checklist") or []],
        "needs": [{**x, "copied_on": p["on"]} for x in p.get("needs") or []],
        "planned_parts": dict(p.get("planned_parts") or {}), "parts_store": p.get("parts_store")})


PROJECTORS = {"work_order.copied": _copied}


class JobCopyOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: a job copied."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def copy_work_order(self, work_order_id: str, title=None, due=None, planned_for=None, notes=None) -> dict:
        """Open a new job like this one, whatever has become of it: on the same asset, with its words, steps, permits
        and tools, parts, priority and people, and none of its tasks. ``title`` and ``notes`` left out: as they are
        there; ``due`` and ``planned_for`` left out: none. People who have left the team, and steps at a position
        that's gone, are left off. Returns the new job."""
        self._need_work_management()
        wo = self._get(work_order_id, "WorkOrder")
        title = wo["title"] if title is None else _text(title, "title", required=True)
        due, planned = (_day(d, what) if d else None for d, what in ((due, "due date"), (planned_for, "planned date")))
        subject = self.s.out(self.org, wo["id"], "ON")[0]
        if subject.get("retired"):
            raise Invalid(f"{subject.get('name') or 'What it was on'} has been retired, so there's nothing to do this job on. "
                          "Open a new work order on what's there now.")
        words = {"from": wo["id"], "instructions": self._words_to_copy(wo, subject),
                 "checklist": self._steps_to_copy(wo, subject), "needs": self._needs_to_copy(wo, subject),
                 "planned_parts": self._parts_to_copy(wo), "parts_store": wo.get("parts_store")}
        on = {f"{subject['label'].lower()}_id": subject["id"]}
        made = self.open_work_order(on.pop("position_id", None), title, type=wo["type"], due=due,
                                    notes=wo.get("notes", "") if notes is None else notes, trade=wo.get("trade"),
                                    include_positions=False, **on)
        self._emit("work_order.copied", {"id": made["id"], **words, "on": self.today()})
        copy = self._get(made["id"], "WorkOrder")
        self._assign(copy, self._still_here(people_on(wo)))
        self._prioritise(copy, wo.get("priority"))
        if planned:
            self.update_work_order(made["id"], planned_for=planned)
        return self.work_order(made["id"])

    def _still_here(self, people: list[dict]) -> list[dict]:
        """A job's people less those who have left the team, and a group that's gone."""
        shown = self._people_view(people)
        return [x for x, now in zip(people, shown) if not now.get("left")]

    def _line_on(self, line: dict, subject: dict) -> str:
        """The name of the position a line is at, where that isn't what the job is on ("" where it is)."""
        pid = line.get("position_id")
        at = self.s.node(self.org, pid, "Position") if pid and pid != subject["id"] else None
        return at["name"] if at else ""

    def _words_to_copy(self, wo: dict, subject: dict) -> str:
        """The job's instructions; a package's: each line's, under its name."""
        lines = [(": ".join(filter(None, (self._line_on(x, subject), x["name"]))), x["instructions"])
                 for x in wo.get("lines") or [] if x.get("instructions")]
        return "\n\n".join([*filter(None, [wo.get("instructions")]), *(f"{name}\n{text}" for name, text in lines)])

    def _steps_to_copy(self, wo: dict, subject: dict) -> list[dict]:
        out = []
        for c in wo.get("checklist") or []:
            pid = c.get("position_id")
            if pid and (self.s.node(self.org, pid) or {"retired": True}).get("retired"):
                continue
            where = self._line_on(c, subject) if c.get("task_id") else ""  # a round's line is the position's name
            out.append({"text": f"{where}: {c['text']}" if where else c["text"], **({"ask": c["ask"]} if c.get("ask") else {}),
                        **({"position_id": pid} if where or (pid and not c.get("task_id")) else {})})
        return out

    def _needs_to_copy(self, wo: dict, subject: dict) -> list[dict]:
        """What the work needs, an entry for each task that said so, now for none of them."""
        held = self._job_needs(wo, self.s.out(self.org, wo["id"], "FOR"))
        lines = {x["task_id"]: self._line_on(x, subject) for x in wo.get("lines") or []}
        rows = []
        for row in held["tasks"] if held else []:
            entry = {k: row[k] for k in _NEEDS if row.get(k)}
            if entry:
                name = ": ".join(filter(None, (lines.get(row["task_id"]), row["name"])))
                rows.append({"task_id": None, "name": name, **entry})
        return rows

    def _parts_to_copy(self, wo: dict) -> dict[str, float]:
        """{part id: how many} the job was planned to use; where it planned none, what it used."""
        planned = {pid: r["planned"] for pid, r in job_parts(self, wo).items() if r["planned"]}
        if planned:
            return planned
        used: dict[str, float] = {}
        for e in self.s.inn(self.org, wo["id"], "OF"):
            if e["label"] == "PartUse" and not e.get("removed") and e.get("part_id"):
                used[e["part_id"]] = used.get(e["part_id"], 0.0) + float(e["quantity"])
        return used
