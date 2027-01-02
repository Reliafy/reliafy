"""What goes on paper for a job: everything its sheet shows, for one job or several at once (Dec 2026).

A sheet is the job as its page reads it (``work_order``), less what isn't about doing the work (its costs, who may
see what) and its photos, which it only counts, with the way down to what it's on, what's fitted there, and the parts
to fetch with the store and shelf each is on. Nothing is worked out here and nothing is written: printing a job
changes nothing.

Several come in the order they'd be done: work whose day has gone first, then by day, the most urgent first in
each. They're named, or they're the open jobs on some days of the calendar (work_calendar.py), narrowed as it is.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import TYPE_CHECKING, Any

from backend.maintenance import kept_year
from backend.maintenance.assigned import PRIORITIES
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _day, _list
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.part_needs import MAX_DAYS, SMALL, _Stores, _tidy, job_parts, named_only
from backend.maintenance.work_calendar import MAX_DAYS as MAX_CALENDAR_DAYS

#: The most jobs one answer has: a pile of paper somebody still leafs through.
MAX_SHEETS = 50
#: What a sheet has of the job's own read.
_KEEP = ("id", "number", "title", "type", "status", "opened", "due", "closed", "planned_for", "trade", "external_id",
         "subject", "position", "location", "item_at", "package", "visit_on", "visit", "is_visit", "overdue", "days_late", "by_meter",
         "people", "priority", "notes", "instructions", "checklist", "lines", "taken_off", "task", "needs", "warranty",
         "reading_points", "readings_by_task", "measurements", "related", "covered_visits", "waits_for", "cancel_reason",
         "actions", "close_notes", "closed_by_name", "corrections", "note_lines")


class JobSheetOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: the read a printed job is made from."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    def job_sheets(self, work_order_ids=None, start=None, end=None, on=None, trade=None, person=None, priority=None,
                   late=None) -> dict:
        """What to print for some jobs, in the order they'd be done: {today, sheets, more, visits}, with ``from`` and
        ``to`` for days. ``work_order_ids``: these ones, open or not; or ``start`` to ``end``, the open jobs planned
        (else due) on those days, narrowed by ``on``, ``trade``, ``person`` and ``priority`` as the calendar takes
        them, with those whose day has gone when ``late`` (left out: when today is one of the days). At most 50:
        ``more``, how many it left out; ``visits``, how many visits on those days have no job yet, so no sheet."""
        self._need_work_management()
        today = self.today()
        if work_order_ids not in (None, "", []):
            given = _list([work_order_ids] if isinstance(work_order_ids, str) else work_order_ids, "work orders", MAX_SHEETS)
            jobs = [self._get(x, "WorkOrder") for x in dict.fromkeys(str(x) for x in given)]
            out: dict = {"visits": 0}
        elif start:
            first = _day(start, "start")
            last = _day(end, "end") if end else first
            if not 1 <= (length := (date.fromisoformat(last) - date.fromisoformat(first)).days + 1) <= MAX_CALENDAR_DAYS:
                raise Invalid(f"Ask for 1 to {MAX_CALENDAR_DAYS} days: from {first} to {last} is {length:,}.")
            wanted, _ = self._calendar_wanted(on, trade, person, priority)
            late = first <= today <= last if late is None else bool(late)
            jobs = [w for w, day, _ in self._calendar_jobs(wanted)
                    if day and (first <= day <= last or (late and day < today))]
            year = kept_year.year(self)
            visits = self._calendar_visits(year, wanted, max(first, today), last) if last >= today else []
            out = {"from": first, "to": last, "late": late, "visits": len(visits)}
        else:
            raise Invalid("Say which jobs to print, or the days they're on.",
                          agent="Give work_order_ids, or start and end.")
        jobs.sort(key=lambda w: self._sheet_order(w, today))
        shown = jobs[:MAX_SHEETS]
        parts = self._sheet_parts(shown, today)
        self.look_up_who(shown)  # the log is asked once for them all
        return {"today": today, **out, "more": len(jobs) - len(shown),
                "sheets": [self._sheet(w, today) | {"parts": parts[w["id"]]} for w in shown]}

    @staticmethod
    def _sheet_order(w: dict, today: str) -> tuple:
        day = w.get("planned_for") or w.get("due") or "9999-12-31"
        gone = day < today and w["status"] in OPEN_STATUSES
        return (not gone, day, PRIORITIES.index(w.get("priority") or "normal"), w["number"])

    def _sheet(self, w: dict, today: str) -> dict:
        """A job as its sheet has it, less its parts. ``day``: the one it's planned for, else due; ``passed``: it has
        gone, and the job is still open. ``within``: what the position it's on is inside, from the top. ``photos``: how
        many the job has, for the paper to say they're on its page."""
        wo = self.work_order(w["id"])
        subject, day = wo["subject"], w.get("planned_for") or w.get("due")
        node = self.s.node(self.org, subject["id"]) or {}
        path = self._position_path(subject["id"]) if subject["kind"] == "position" else []
        fitted = wo.get("fitted") or {}
        return {k: wo[k] for k in _KEEP if k in wo} | {
            "day": day, "passed": bool(day and day < today and w["status"] in OPEN_STATUSES),
            "within": [a["name"] for a in path], "tag": node.get("tag") or "", "photos": len(wo.get("photos") or []),
            "item": fitted.get("item") if subject["kind"] == "position" else
            {k: node.get(k) for k in ("id", "name", "serial", "part_number")} if subject["kind"] == "item" else None}

    def _sheet_parts(self, jobs: list[dict], today: str) -> dict[str, list[dict]]:
        """The parts each job is planned to use and hasn't used yet: [{part_number, name, quantity, unit, store,
        shelf, used}], those its tasks name only in words last. Read once for them all. A part that has been
        superseded is the one that will be used, as the job's page says it."""
        out: dict[str, list[dict]] = {w["id"]: [] for w in jobs}
        planned = {w["id"]: job_parts(self, w) for w in jobs}
        wanted = {pid for w in jobs if w["status"] in OPEN_STATUSES
                  for pid, r in planned[w["id"]].items() if r["left"] > SMALL}
        if wanted:
            last = max(max(w.get("planned_for") or w.get("due") or today, today) for w in jobs)
            ahead = (date.fromisoformat(last) - date.fromisoformat(today)).days
            st = _Stores(self, min(ahead, MAX_DAYS), only=self._family(wanted))
            pieces: dict[str, dict] = defaultdict(dict)
            for (loc, pid), pool in st.pools.items():
                for n in pool.needs:
                    if n.work["kind"] == "job" and n.work["id"] in out:
                        had = pieces[n.work["id"]].setdefault((loc, pid), 0.0)
                        pieces[n.work["id"]][(loc, pid)] = had + n.quantity
            for id, rows in pieces.items():
                for (loc, pid), quantity in rows.items():
                    held = st.stock.get((loc or "", pid)) or {}
                    out[id].append(self._part_row(st.parts[pid], quantity) | {
                        "store": st.find.brief(loc)["name"] if loc else "", "shelf": held.get("shelf") or ""})
        for w in jobs:
            for pid, r in planned[w["id"]].items():
                node = self.s.node(self.org, pid, "Part")
                if node is not None and r["planned"] and (r["left"] <= SMALL or w["status"] not in OPEN_STATUSES):
                    out[w["id"]].append(self._part_row(node, r["planned"]) | {"store": "", "shelf": "", "used": True})
            out[w["id"]].sort(key=lambda r: (r["part_number"].lower(), r["store"].lower()))
            out[w["id"]] += [{"part_number": "", "name": x["name"], "quantity": x["quantity"], "unit": "", "store": "",
                              "shelf": ""} for entry in w.get("needs") or [] for x in named_only(entry)]
        return out

    @staticmethod
    def _part_row(part: dict, quantity: float) -> dict:
        return {"part_number": part.get("part_number") or "", "name": part.get("name") or "",
                "quantity": _tidy(quantity), "unit": part.get("unit") or ""}
