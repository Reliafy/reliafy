"""Jobs that have to do with each other (Dec 2026).

A person can link two jobs three ways, and each shows the other:

* **waits for**: this one is best started once the other is done. Starting it sooner is warned about, never
  stopped: whoever is at the job knows best.
* **same cause**: both came of one thing.
* **repair from**: this one repairs what the other found. That's the link a repair job raised from a finding
  has already (follow_ups.py), so one made by hand is the same link, ``FOLLOWS_UP``, and a job has one at most.

New events (older logs replay unchanged): ``work_order.linked {id, how, other, on}`` and
``work_order.unlinked {id, how, other, on}``. Each names one job, and the other as ``job_<its id>`` (:data:`REF`):
an operator erasing one asset's history (purge.py) takes whatever holds the id of something that goes, and two
linked jobs can be on different assets. So a waits-for or a same-cause link is two events, one for each job, and
is kept on both (``links``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterator

from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.store import GraphStore

WAITS_FOR, SAME_CAUSE, REPAIR_FROM = "waits_for", "same_cause", "repair_from"
#: How one job can be linked to another, in the order a page asks.
HOW = (WAITS_FOR, SAME_CAUSE, REPAIR_FROM)
#: The same link said from the other job.
WAITED_FOR_BY, REPAIR = "waited_for_by", "repair"
_TURNED = {WAITS_FOR: WAITED_FOR_BY, SAME_CAUSE: SAME_CAUSE, REPAIR_FROM: REPAIR}
_STRAIGHT = {WAITED_FOR_BY: WAITS_FOR, REPAIR: REPAIR_FROM}
#: In the order a job's page lists them: what holds it up first.
_ORDER = (WAITS_FOR, WAITED_FOR_BY, REPAIR_FROM, REPAIR, SAME_CAUSE)
REF = "job_"
MAX_LINKS = 20


# ---- projectors -----------------------------------------------------------------------

def _without(wo: dict, p: dict) -> list[dict]:
    return [x for x in wo.get("links") or [] if (x["how"], x["other"]) != (p["how"], p["other"])]


def _linked(s: GraphStore, org: str, p: dict) -> None:
    if p["how"] == REPAIR_FROM:
        s.put_edge(org, "FOLLOWS_UP", p["id"], p["other"][len(REF):])
        return
    links = _without(s.node(org, p["id"]), p) + [{"how": p["how"], "other": p["other"], "on": p["on"]}]
    s.patch_node(org, p["id"], {"links": links})


def _unlinked(s: GraphStore, org: str, p: dict) -> None:
    if p["how"] == REPAIR_FROM:
        s.delete_edge(org, "FOLLOWS_UP", p["id"], p["other"][len(REF):])
        return
    s.patch_node(org, p["id"], {"links": _without(s.node(org, p["id"]), p) or None})


def export_rows(r) -> Iterator[dict]:
    """Each link once, for the full export (export_all.py): from the job that waits, or that repairs."""
    for w in r.nodes("WorkOrder"):
        links = [(x["how"], x["other"][len(REF):], x["on"]) for x in w.get("links") or []
                 if x["how"] == WAITS_FOR or (x["how"] == SAME_CAUSE and w["id"] < x["other"][len(REF):])]
        for how, other, on in links + [(REPAIR_FROM, x, None) for x in r.out(w["id"], "FOLLOWS_UP")]:
            if r.number(other) is not None:
                yield {"work_order_id": w["id"], "number": w["number"], "how": how.replace("_", " "), "other_id": other,
                       "other_number": r.number(other), "on": on}


PROJECTORS = {"work_order.linked": _linked, "work_order.unlinked": _unlinked}


class JobLinkOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: jobs that have to do with each other."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # ---- reading ---------------------------------------------------------------------------

    def _linked_jobs(self, wo: dict, *how: str) -> list[tuple[dict, dict]]:
        """(the link, the other job) for each link of these kinds kept on a job."""
        out = []
        for link in wo.get("links") or []:
            other = self.s.node(self.org, link["other"][len(REF):], "WorkOrder") if link["how"] in how else None
            if other is not None:
                out.append((link, other))
        return out

    def waits_on(self, wo: dict) -> dict:
        """For a job's row and page: ``waits_for``, the jobs it waits for that aren't done yet, the first planned
        first. {} when it waits for none, and once it's done itself."""
        if not wo.get("links") or wo.get("status") not in OPEN_STATUSES:
            return {}
        rows = [other for _, other in self._linked_jobs(wo, WAITS_FOR) if other["status"] in OPEN_STATUSES]
        rows.sort(key=lambda w: (w.get("planned_for") or w.get("due") or "9999-12-31", w["number"]))
        return {"waits_for": [{k: w.get(k) for k in ("id", "number", "title", "status", "planned_for", "due")}
                              for w in rows]} if rows else {}

    def related_jobs(self, wo: dict) -> list[dict]:
        """The jobs linked with one, for its page: [{how, id, number, title, status, closed, due, planned_for,
        subject, by_hand}]. ``how``: waits_for, waited_for_by, repair_from, repair (it repairs what this one
        found), same_cause, copy_of, done_with (another package's visit at the same stop: visits_meet.py).
        ``by_hand``: somebody linked them, and may take the link off."""
        found = [(link["how"], other, True) for link, other in self._linked_jobs(wo, *_ORDER)]
        for source in self.s.out(self.org, wo["id"], "FOLLOWS_UP"):
            found.append((REPAIR_FROM, source, not self._raised_from_finding(source, wo["id"])))
        for repair in self.s.inn(self.org, wo["id"], "FOLLOWS_UP"):
            if repair["label"] == "WorkOrder":
                found.append((REPAIR, repair, not self._raised_from_finding(wo, repair["id"])))
        found.sort(key=lambda x: (_ORDER.index(x[0]), x[1]["status"] not in OPEN_STATUSES, x[1]["number"]))
        original = self.s.node(self.org, wo.get("copied_from") or "", "WorkOrder")
        if original is not None:
            found.append(("copy_of", original, False))
        found += [("done_with", other, False) for other in self.same_stop(wo)[1]]
        rows = []
        for how, other, by_hand in found:
            on = self.s.out(self.org, other["id"], "ON")
            rows.append({"how": how, **{k: other.get(k) for k in ("id", "number", "title", "status", "closed", "due",
                                                                  "planned_for")},
                         "subject": self._subject_brief(on[0] if on else None), "by_hand": by_hand})
        return rows

    @staticmethod
    def _raised_from_finding(source: dict, job_id: str) -> bool:
        """Whether a repair job was raised from one of its source's findings, which keeps them linked."""
        return any(x.get("work_order_id") == job_id for x in (source.get("follow_ups") or {}).values())

    # ---- linking ---------------------------------------------------------------------------

    def _two_jobs(self, work_order_id: str, other_id: str, how: str, kinds) -> tuple[dict, dict, str]:
        self._need_work_management()
        if how not in kinds:
            raise Invalid("Say how the two jobs are linked: one waits for the other, both have the same cause, or one is "
                          "the repair from the other.", agent=f"how is one of {', '.join(kinds)}.")
        job, other = self._get(work_order_id, "WorkOrder"), self._get(other_id, "WorkOrder")
        if job["id"] == other["id"]:
            raise Invalid("A job can't be linked to itself.")
        return (other, job, _STRAIGHT[how]) if how in _STRAIGHT else (job, other, how)

    def link_jobs(self, work_order_id: str, other_id: str, how: str) -> dict:
        """Link a job to another: ``how`` waits_for, same_cause or repair_from. Each shows the other. Returns the
        job. Refused when they're linked that way already, when two jobs would wait for each other, and when
        there's nothing left to wait for."""
        job, other, how = self._two_jobs(work_order_id, other_id, how, HOW)
        with self.s.exclusive():
            self._memo.clear()
            job, other = self._get(job["id"], "WorkOrder"), self._get(other["id"], "WorkOrder")
            if any(r["how"] == how and r["id"] == other["id"] for r in self.related_jobs(job)):
                raise Invalid(f"#{job['number']} and #{other['number']} are linked that way already.")
            if how == REPAIR_FROM:
                self._may_repair(job, other)
                self._emit("work_order.linked", {"id": job["id"], "how": how, "other": REF + other["id"],
                                                 "on": self.today()})
                return self.work_order(job["id"])
            if how == WAITS_FOR:
                self._may_wait(job, other)
            for w in (job, other):
                if len(w.get("links") or []) >= MAX_LINKS:
                    raise Invalid(f"#{w['number']} is linked to {MAX_LINKS} jobs, the most there can be. Take one off "
                                  "first.")
            for w, to, said in ((job, other, how), (other, job, _TURNED[how])):
                self._emit("work_order.linked", {"id": w["id"], "how": said, "other": REF + to["id"], "on": self.today()})
        return self.work_order(job["id"])

    def _may_repair(self, job: dict, other: dict) -> None:
        source = next(iter(self.s.out(self.org, job["id"], "FOLLOWS_UP")), None)
        if source is not None:
            raise Invalid(f"#{job['number']} is the repair from #{source['number']} already, and a job has one of those.")
        if any(x["id"] == job["id"] for x in self.s.out(self.org, other["id"], "FOLLOWS_UP")):
            raise Invalid(f"#{other['number']} is the repair from #{job['number']}: it can't be both ways.")

    def _may_wait(self, job: dict, other: dict) -> None:
        for w, why in ((job, "it doesn't wait for anything"), (other, "there's nothing to wait for")):
            if w["status"] not in OPEN_STATUSES:
                raise Invalid(f"#{w['number']} is {w['status']}, so {why}.")
        seen, ahead = {other["id"]}, [other]
        while ahead:  # what the other one waits for, and what those do
            for _, w in self._linked_jobs(ahead.pop(), WAITS_FOR):
                if w["id"] == job["id"]:
                    raise Invalid(f"#{other['number']} waits for #{job['number']} already, itself or through another job. "
                                  "They'd each wait for the other.")
                if w["id"] not in seen:
                    seen.add(w["id"])
                    ahead.append(w)

    def unlink_jobs(self, work_order_id: str, other_id: str, how: str) -> dict:
        """Take a link between two jobs off, from either of them (``how`` as its row says it). Refused for a
        repair job raised from the other's finding. Returns the job it was taken off from."""
        job, other, how = self._two_jobs(work_order_id, other_id, how, _ORDER)
        found = next((r for r in self.related_jobs(job) if r["how"] == how and r["id"] == other["id"]), None)
        if found is None:
            raise Invalid(f"#{job['number']} and #{other['number']} aren't linked that way.")
        if not found["by_hand"]:
            raise Invalid(f"#{job['number']} was raised from what #{other['number']} found, so they stay linked.")
        pairs = ((job, other, how),) if how == REPAIR_FROM else ((job, other, how), (other, job, _TURNED[how]))
        for w, to, said in pairs:
            self._emit("work_order.unlinked", {"id": w["id"], "how": said, "other": REF + to["id"], "on": self.today()})
        return self.work_order(work_order_id)
