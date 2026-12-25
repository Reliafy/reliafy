"""The work orders of packages whose visits meet, and what's put on record of it (Dec 2026).

``visits_meet.py`` works out what becomes of each visit. This acts on it:

* **Covered**: no work order is raised, and the answer says so. The cover goes on record when the bigger
  package's job is **finished** (or, for one finished already, when work is next raised): until then nothing is
  written, so when that job is skipped, cancelled or put off too far the smaller visit is simply due again.
  While a cover is waiting, that package's later visits aren't raised past it.
* **Joined, and needs**: a job of its own, due on the bigger visit's day and raised with its job. It isn't lines
  on the bigger job: which package a job is raised from, its number, what it covers to, how late it is, what
  restarts at close-out and who agrees to it are each kept per job, for one package.
* **Both jobs open**: the smaller one is cancelled as covered when nobody has started it, put it off or planned
  it for a day; else it's left alone. A joined job nobody has touched follows the bigger visit when that moves.

New events (older logs replay unchanged; no projection changes shape):

* ``visit.covered {package_id, basis, original_due, original_reading, number, day, clock, covered_by:
  {package_id, work_order_id, visit_on}, on, by}``: a visit due then wasn't held, as another package's was. By
  its ``clock``, ``keep`` deals with that date alone; ``restart`` comes with a ``schedule.restarted`` from
  ``day`` (cause ``covered``);
* ``visit.joined {id, package_id, due, visit, on}``: the day a joined job is due, and the visit it's done with
  (``visit``: as work_order.visit_set's, with ``with`` and ``clock``); ``visit`` null puts it back on its own
  date.
"""

from __future__ import annotations

import copy
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from backend.maintenance.core.dates_costs import date_text
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.package_overlap import KEEP, RESTART
from backend.maintenance.restart_links import mark_key
from backend.maintenance.restart_visits import in_force
from backend.maintenance.store import GraphStore
from backend.maintenance.visit_moves import _package_basis
from backend.maintenance.visits_meet import COVERED, HELD, JOINED, NEEDS, Met, _Turn

#: The visits a preview lists for each package.
PREVIEW_VISITS = 6
#: The most covers put on record in one go for a package.
MOST_COVERS = 100


def _visit_covered(s: GraphStore, org: str, p: dict) -> None:
    node = s.node(org, p["package_id"])
    if node is None:
        return
    entry = {k: v for k, v in p.items() if k not in ("package_id", "close_id")}
    s.patch_node(org, p["package_id"], {"visits_covered": [*(node.get("visits_covered") or []), entry]})
    job = s.node(org, p["covered_by"].get("work_order_id") or "")
    if job is not None:
        s.patch_node(org, job["id"], {"covered_visits": [*(job.get("covered_visits") or []), {
            "package_id": p["package_id"], "original_due": p["original_due"], "day": p["day"]}]})


def _visit_joined(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"due": p["due"], "visit": p["visit"]})


PROJECTORS = {"visit.covered": _visit_covered, "visit.joined": _visit_joined}


def _long(day: str | None) -> str:
    return date_text(day, "exact") or ""


def _same_but(a: dict, b: dict, *keys: str) -> bool:
    return {k: v for k, v in a.items() if k not in keys} == {k: v for k, v in b.items() if k not in keys}


class VisitsMeetWorkOps:
    """Raising, keeping in step and recording visits that meet (methods added to ``Maintenance``)."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    # -- what's on record

    def covers_on_record(self, root: dict) -> list[dict]:
        """A package's visits recorded as covered, oldest first. One whose covering job was cancelled after all
        isn't covered any more."""
        return [e for e in root.get("visits_covered") or []
                if (self.s.node(self.org, e["covered_by"].get("work_order_id") or "") or {}).get("status") != "cancelled"]

    def last_cover(self, root: dict) -> dict | None:
        return next(reversed(self.covers_on_record(root)), None) if root.get("visits_covered") else None

    def _covers_kept(self, root: dict) -> list[dict]:
        """The covers after which a package kept its dates, since the restart its visits are numbered from."""
        again = mark_key(root) if in_force(root) else None
        return [e for e in self.covers_on_record(root)
                if e["clock"] == KEEP and (again is None or e["basis"].get("restart") == again)] \
            if root.get("visits_covered") else []

    def covered_marks(self, root: dict) -> set:
        """The covered visits of a package on fixed dates that its dates now still hold, as the rule for what's
        owed knows them (visits_owed.py: DealtWith.visits): their days, or their readings by operating hours."""
        if root["timing"] != "fixed" or not root.get("visits_covered"):
            return set()
        now = _package_basis(root, None)
        found = [e for e in self._covers_kept(root) if _same_but(e["basis"], now, "after", "covered")]
        if root["unit"] == "hours":
            return {float(e["original_reading"]) for e in found if e.get("original_reading") is not None}
        return {e["original_due"] for e in found}

    def cover_counted_from(self, root: dict, last: dict | None) -> dict | None:
        """The cover a package counted from its last visit counts from, keeping its dates: the last one since a
        job of it was finished."""
        found = self._covers_kept(root)
        return found[-1] if found and _same_but(found[-1]["basis"], _package_basis(root, last), "covered") else None

    def restarted_copy(self, pkg: dict, day: str, number: int, due: str) -> dict:
        """A package as a restart on ``day`` would leave it, its visit ``number`` (due on ``due``) being the last
        one counted."""
        reading = None
        if pkg["unit"] == "hours":
            reading = self._cadence(pkg).reading_at(day)
            anchor, first = day, None
            pkg = {**pkg, "hours": {**(pkg.get("hours") or {}), "anchor_reading": float(reading or 0.0), "first_mark": 1}}
        else:
            anchor, first = self._restart_anchor(pkg, day, due)
        return {**pkg, "anchor": anchor, "restart": {"from": day, "reading": reading, "step": number, "anchor": anchor,
                                                     "first_visit": first, "after_number": None}}

    # -- putting a cover on record

    def settle_covers(self, root: dict) -> int:
        """Record a package's visits that a finished visit of a bigger one covered; how many."""
        if not work_management_on(self) or self._pause_now(root) or not self._moved_by_others(root):
            return 0
        for n in range(MOST_COVERS):
            row = self._cover_to_record(root)
            if row is None:
                return n
            self._record_cover(root, row)
            root = self._get(root["id"], "WorkPackage")
        return MOST_COVERS

    def _cover_to_record(self, root: dict) -> Met | None:
        found = None
        for row in self._meets(root) or ():
            if row.job is not None:
                continue
            if found is not None:  # its job has started, and the visit after it can't wait for the end of it
                return found if row.held and row.day <= self.today() else None
            if row.how != COVERED or row.stop is None:
                return None
            if row.stop.on is None:
                return row
            if not row.stop.started:
                return None
            found = row
        return None

    def _record_cover(self, root: dict, row: Met) -> None:
        assert row.stop is not None
        state, job = self._package_state(root), row.stop.job or {}
        # With a job of its own open, its clock goes by that job.
        clock = RESTART if self._meets_clock(root) == RESTART and not state["open"] else KEEP
        payload = {"package_id": root["id"], "basis": _package_basis(root, state["last"]), "original_due": row.due,
                   "original_reading": row.hours, "number": row.number, "day": row.day, "clock": clock,
                   "covered_by": {"package_id": row.stop.package["id"], "work_order_id": job.get("id"),
                                  "visit_on": row.stop.due}, "on": self.today(), "by": self.actor}
        if clock == RESTART:  # first: with only this written, its next visit is still right
            self._restart_met(root, row.day, row.number, row.due, {
                "kind": "covered", "work_order_id": job.get("id"), "number": job.get("number"), "title": job.get("title"),
                "original_due": row.due})
        self._emit("visit.covered", payload)

    def _restart_met(self, root: dict, day: str, number: int, due: str, cause: dict) -> None:
        reading = self._cadence(root).reading_at(day) if root["unit"] == "hours" else None
        self._emit_restart({"kind": "package", "id": root["id"], "cause": cause, "past": due}, day, "", reading, number)

    def met_at_close(self, work_order_id: str) -> None:
        """After a package's visit is finished: a joined one counts from the day it was done, and what it
        covered goes on record."""
        w = self._get(work_order_id, "WorkOrder")
        root = next(iter(self.s.out(self.org, work_order_id, "RAISED_FROM")), None)
        if root is None or root["label"] != "WorkPackage" or root.get("retired"):
            return
        visit = w.get("visit") or {}
        if visit.get("moved") == "joined" and visit.get("clock") == RESTART and root["timing"] == "fixed":
            self._restart_met(root, w["closed"], int(w.get("visit_number") or 1), w["visit_on"], {
                "kind": "joined", "title": (self.s.node(self.org, visit["with"]["id"]) or {}).get("name", "")})
        for smaller in self._smaller(self._get(root["id"], "WorkPackage")):
            self.settle_covers(self._get(smaller["id"], "WorkPackage"))

    # -- raising

    def _done_with(self, root: dict, due: str) -> Met | None:
        """The visit due on ``due`` when it's done at a bigger package's, else None."""
        row = self._met(root, due)
        return row if row and row.how in (JOINED, NEEDS) else None

    def _to_raise(self, root: dict, due: str, until: str) -> bool:
        """Whether a package's next visit is raised now: inside its notice or, done with a bigger one, when that
        one's job is. One that needs another waits for that job; one behind a visit that's waiting to be covered
        waits for that to be settled."""
        state = self._package_state(root)
        if any(not (r.stop and r.stop.on is None) for r in state.get("covered") or []):
            return False
        row = self._done_with(root, due)
        if row and row.stop and row.stop.job:
            return True
        return not (row and row.how == NEEDS) and (self.package_day(root, due) or "9999") <= until

    def _note_met(self, work_order_id: str, root: dict, row: Met) -> None:
        """Put a job on the day of the visit it's done with."""
        assert row.stop is not None
        own_until = (date.fromisoformat(row.due) + timedelta(days=self._tolerance_days(root))).isoformat()
        self._emit("visit.joined", {"id": work_order_id, "package_id": root["id"], "due": row.day, "visit": {
            "original_due": row.due, "due": row.day, "on_time_until": max(row.day, own_until), "moved": "joined",
            "deferrals": [], "clock": self._meets_clock(root), "with": {
                "id": row.stop.package["id"], "how": row.how, "visit_on": row.stop.due,
                "work_order_id": row.stop.job and row.stop.job["id"]}}, "on": self.today()})

    def keep_in_step(self, root: dict, out: dict | None = None) -> bool:
        """A linked package's open job that nobody has touched goes where the bigger visits put it: cancelled
        when one with its job open covers it (True), or due on the day of the one it's done with."""
        state = self._package_state(root)
        wo = state["open"]
        if wo is None or self._pause_now(root) or not self._moved_by_others(root):
            return False
        visit = wo.get("visit") or {}
        own_day = self._package_working_day(root, wo["visit_on"])
        touched = self._job_started(wo) or wo.get("planned_for") or visit.get("moved") == "deferred" or \
            wo.get("due") not in (visit.get("due"), own_day, wo["visit_on"]) or (wo.get("covers_to") or "") > wo["visit_on"]
        if touched:
            return False
        turn = _Turn(self, root, {**state, "open": None})
        row = turn.decide(Met(wo["visit_on"], own_day, int(wo.get("visit_number") or 1), HELD, wo.get("visit_hours")), None)
        if row.how == COVERED:
            job = row.stop.job if row.stop and row.stop.on else None
            if job is None or row.stop is None:
                return False
            self._emit("work_order.cancelled", {"id": wo["id"], "on": self.today(), "reason": (
                f"Covered by job #{job['number']}, {row.stop.package['name']}, on {_long(row.day)}")})
            if out is not None:
                out["covered"].append(self._covered_brief(root, row) | {
                    "cancelled": {"id": wo["id"], "number": wo["number"]}})
            return True
        if row.how in (JOINED, NEEDS) and row.stop is not None:
            now = visit.get("with") or {}
            job_id = row.stop.job and row.stop.job["id"]
            if visit.get("due") != row.day or (now.get("id"), now.get("work_order_id")) != (row.stop.package["id"], job_id):
                self._note_met(wo["id"], root, row)
        elif visit.get("moved") == "joined":
            self._emit("visit.joined", {"id": wo["id"], "package_id": root["id"], "due": own_day, "visit": None if (
                own_day == wo["visit_on"]) else {
                    "original_due": wo["visit_on"], "due": own_day, "moved": "non_working", "deferrals": [],
                    "on_time_until": self._package_window(root, wo["visit_on"], state["tolerance_days"])},
                "on": self.today()})
        return False

    def _covered_brief(self, root: dict, row: Met) -> dict:
        assert row.stop is not None
        by = self.stop_view(row.stop, COVERED)
        return {"package": {"id": root["id"], "name": root["name"]}, "visit_on": row.due, "covered_on": row.day,
                "by": {"id": by["id"], "name": by["name"]}, "work_order": by["work_order"]}

    def visits_follow(self, root: dict, out: dict | None = None) -> None:
        """After a bigger package's visit is raised, put off, skipped or cancelled: the open jobs that go with
        it follow, and those done with it are raised with its job (``out``: _generate_packages' answer)."""
        for smaller in self._smaller(root):
            pkg = self._get(smaller["id"], "WorkPackage")
            self.keep_in_step(pkg, out)
            if out is None or self._pause_now(pkg):
                continue
            pkg = self._get(smaller["id"], "WorkPackage")
            day = self._package_state(pkg)["next_visit"]
            row = self._done_with(pkg, day) if day and not self._package_state(pkg)["open"] else None
            if row and row.stop and row.stop.job and row.stop.package["id"] == root["id"]:
                self._generate_package(pkg, "", self.today(), out)

    def check_not_covered(self, root: dict, doing: str) -> None:
        """Before a package's next visit is raised or moved by hand: refused, saying what to do, while another
        package's visit is to cover it (or, for one that needs another, to raise it with)."""
        state = self._package_state(root)
        if state["open"]:
            return
        for row in state.get("covered") or []:
            if row.stop is None or row.stop.on is None:
                continue
            by = row.stop.package["name"]
            raise Invalid(f"{root['name']}'s visit due {_long(row.due)} is covered by {by} on {_long(row.day)}, so it can't "
                          f"be {doing}. To hold it, take {root['name']} off what {by} covers.",
                          agent=f"packages.set_overlap {{package_id: '{row.stop.package['id']}', covers}}")

    def check_can_be_raised(self, root: dict) -> None:
        self.settle_covers(root)
        root = self._get(root["id"], "WorkPackage")
        self.check_not_covered(root, "raised")
        state = self._package_state(root)
        row = self._done_with(root, state["next_visit"]) if state["next_visit"] and not state["open"] else None
        if row and row.how == NEEDS and row.stop and not row.stop.job:
            by = row.stop.package["name"]
            raise Invalid(f"{root['name']} needs {by}: its next visit is done with {by}'s on {_long(row.day)}, and its job is "
                          f"raised with that one. Raise {by}'s visit, or take {by} off what {root['name']} needs.")

    # -- trying links before they're set

    def preview_package_overlap(self, package_id, covers=None, joins=None, needs=None, early_days=None,
                                when_covered=None) -> dict:
        """The next visits as they would be with these links (set_package_overlap's arguments, checked the same
        way); nothing is saved. {package, visits (visits_ahead's), others: [{package, visits}] (the packages it
        links to), warnings}."""
        pkg, setting = self._overlap_setting(package_id, covers, joins, needs, early_days, when_covered)
        trial: Any = copy.copy(self)
        trial._memo, trial._tried_links = {}, {pkg["id"]: setting}
        linked = [ref for name in ("covers", "joins", "needs") for ref in setting[name]]
        return {**trial.visits_ahead(pkg["id"], count=PREVIEW_VISITS),
                "others": [trial.visits_ahead(ref, count=PREVIEW_VISITS) for ref in linked],
                "warnings": trial.overlap_warnings(trial._get(pkg["id"], "WorkPackage"))}

    def overlap_warnings(self, pkg: dict) -> list[dict]:
        """What to know of a package's links before they bite: a visit they'd have covered is held, as a task on
        it has a limit with no room to spare. [{kind, package, by, task, due, text}], each task once."""
        out, seen = [], set()
        for x in [pkg, *self._smaller(pkg)]:
            if self._pause_now(x) or not self._bigger(x)["covers"]:
                continue
            for row in self.visits_ahead(x["id"], count=2 * PREVIEW_VISITS)["visits"]:
                kept = row["kept_for"]
                if kept and (x["id"], kept["task"]["id"], kept["by"]["id"]) not in seen:
                    seen.add((x["id"], kept["task"]["id"], kept["by"]["id"]))
                    out.append({"kind": "limit_no_room", "package": {"id": x["id"], "name": x["name"]}, "due": row["due"],
                                "by": kept["by"], "task": kept["task"],
                                "text": f"{x['name']}, due {_long(row['due'])}: {kept['text'][:1].lower()}{kept['text'][1:]}"})
        return out

    # -- a job's page

    def same_stop(self, w: dict) -> tuple[list[dict], list[dict]]:
        """What a package's job has to do with other packages' visits: the ones it covers, on record or to be
        ([{package, visit_on, covered_on}]), and the jobs of the packages done with it or that it's done with."""
        root = next(iter(self.s.out(self.org, w["id"], "RAISED_FROM")), None)
        if root is None or w.get("status") == "cancelled":
            return [], []

        def brief(ref: str) -> dict:
            return {"id": ref, "name": (self.s.node(self.org, ref) or {}).get("name") or ref}
        covers = [{"package": brief(e["package_id"]), "visit_on": e["original_due"], "covered_on": e["day"]}
                  for e in w.get("covered_visits") or []]
        have = {(c["package"]["id"], c["visit_on"]) for c in covers}
        beside = []
        for smaller in self._smaller(root):
            state = self._package_state(smaller)
            for row in state.get("covered") or []:
                if row.stop and row.stop.job and row.stop.job["id"] == w["id"] and (smaller["id"], row.due) not in have:
                    covers.append({"package": brief(smaller["id"]), "visit_on": row.due, "covered_on": row.day})
            job = state["open"] or state["last"]
            if job and ((job.get("visit") or {}).get("with") or {}).get("work_order_id") == w["id"]:
                beside.append(job)
        host = self.s.node(self.org, ((w.get("visit") or {}).get("with") or {}).get("work_order_id") or "")
        return covers, [x for x in ([host] if host else []) + beside if x.get("status") in (*OPEN_STATUSES, "closed")]
