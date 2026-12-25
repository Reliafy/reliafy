"""The work orders of a sheet that are still open: the backlog somebody brings with them on the day they
switch. orders.py reads the closed ones, and closes those a later sheet says are done.

Each becomes an ordinary open work order, by the app's own method (``open_work_order``) and the events that
raising, assigning and moving one along write: ``work_order.opened``, ``.status``, ``.assigned``,
``.priority_set`` and ``.updated``, with ``external_id.set`` for its number in the other system. So the plan
goes by it as by any other from then on. As with the whole sheet, nobody is told.

- **It's here already** (its number is): left as it is, whatever has been done with it since. What the sheet
  has differently is said.
- **It names a planned task**: it's linked to it, so the app doesn't raise a second one for the same visit.
  If the app has raised that one already, the row is that work order: it takes the old number, and what's
  blank on it is filled in. A due date after the visit's isn't taken: moving a visit later is a deferral,
  which needs a reason and may need approval, and an import isn't a way round that.
- **It names a package**: it's the package's next visit, raised as the app raises it, with its lines.
- **It names somebody**: a member of the team by name or email, a group by name, else the name as typed.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Callable

from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _with_first
from backend.maintenance.core.measurements import _subject
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.assigned import people_on
from backend.maintenance.imports.cells import fold, squash
from backend.maintenance.imports.fields import norm
from backend.maintenance.imports.places import On, Where
from backend.maintenance.imports.problems import Said
from backend.maintenance.imports.rehearsal import Rehearsal

#: What a status is called when it's written out: a sheet's own word for it is kept when it says something else.
PLAIN = {"open": ("open", "new"), "planned": ("planned",), "in_progress": ("in progress",), "waiting": ("waiting",)}
NAMED = 6  # people named in a note before "and 4 more"

LINKED = "Linked to the planned task it names, so the app doesn't raise a second work order for the same visit."
TASKS_DATE = "There's no due date in the sheet, so it has its planned task's."
KEPT_DATE = ("The due date in the sheet is after the day the planned task is due here. Moving a visit later needs a reason, "
             "so it keeps the task's date: use Defer on the work order if it should be later.")
OTHER_VISIT = ("Its due date belongs to a later visit than the next one planned here, so it comes in on its own, not linked. "
               "Cancel it here if the app should raise that visit itself.")
SECOND = ("What it's planned from has another work order open here, so this one comes in on its own, not linked. Cancel it if "
          "it's the same work, or a later visit that the app should raise itself.")
TAKEN = ("The app has raised this work order already. It takes the old number, and only what was blank on it is filled in "
         "from the sheet.")
SAME_NO_NUMBER = ("There's no work order number, and what it's planned from has a work order open here: taken as the same one, "
                  "and left as it is.")
VISIT = "Brought in as the package's next visit, on that visit's date, with a line for each task due on it."
ELSEWHERE = "The planned task named is on something else here, so it isn't linked. Check the position, or the task."
NAMESAKE = ("A planned task at the same place has this title, and nothing in the sheet says the work order is for it, so it isn't "
            "linked: the app raises that task's own. To link them, map a column with the task's name or ID to Planned task.")
NO_TASK = ("There's no planned task or package like the one named here (looked for as an ID, and by name at that place), so it "
           "comes in on its own. Bring the maintenance plan in first to have them linked.")


@dataclass
class OpenOrder:
    n: int
    external_id: str
    position: str
    item: str
    place: str
    type: str | None  # None: the sheet doesn't say
    title: str
    notes: str
    opened: str  # "": today
    status: str
    status_said: str
    priority: str | None
    due: str
    planned: str
    assignee: str
    trade: str
    task: str
    asides: tuple[str, ...] = ()  # what to say of it if it comes in

    def same_work(self) -> tuple:
        return tuple(v for k, v in vars(self).items() if k != "n")


class OpenJobs:
    """The open rows of a sheet, put through on the copy. ``numbered``: the work orders here by their number in the
    other system; the ones it makes are added."""

    def __init__(self, r: Rehearsal, where: Where, heading: Callable[[str], str], said: Said, notes: Said, report: dict,
                 numbered: dict[str, str]):
        self.r, self.where, self.heading, self.said, self.notes = r, where, heading, said, notes
        self.report, self.numbered = report, numbered
        self.plan = _Plan(r, where)
        self.team = _Team(r)
        on = dict(r.s.pairs(r.org, "ON"))
        self.titled: dict[tuple[str | None, str], list[dict]] = {}
        for w in r.s.nodes(r.org, "WorkOrder"):
            self.titled.setdefault((on.get(w["id"]), fold(w["title"])), []).append(w)

    def row(self, o: OpenOrder) -> None:
        known = self.numbered.get(fold(o.external_id)) if o.external_id else None
        if known:
            self._here(o, self.r._get(known, "WorkOrder"))
            return
        source, why = self.plan.find(o) if o.task else (None, "")
        if o.position or o.item or o.place:
            on = self.where.find(o, lambda f: f.get("to") is None)
            if on is None:
                return
            if o.task:
                source, why = self.plan.at(o, on)
        elif source is None:
            self.said.add(o.n, self.heading("task"), f"{why} The row doesn't say where the work is either: give the position.")
            return
        else:
            on = self.plan.on(source)
        if not o.external_id and self._same_title(o, on):
            self.report["already_there"] += 1
            return
        if why:
            self.notes.add(o.n, self.heading("task"), why)
        elif not o.task and self.plan.there(o.title, on):
            self.notes.add(o.n, self.heading("title"), NAMESAKE)
        job = self._planned(o, on, source) if source else self._raise(o, on)
        if job is None:
            return
        self.titled.setdefault((on.id, fold(o.title)), []).append(self.r._get(job, "WorkOrder"))
        if o.external_id:
            self.numbered[fold(o.external_id)] = job

    # ---- one that's here -----------------------------------------------------------------------

    def _here(self, o: OpenOrder, w: dict) -> None:
        """Its number is on a work order here: left as it is, and what the sheet has differently said."""
        self.report["already_there"] += 1
        if w["status"] not in OPEN_STATUSES:
            self.notes.add(o.n, "", f"It's {w['status']} here and still open in the sheet: left as it is here.")
            return
        lead = (people_on(w) or [{}])[0].get("name") or ""
        other = [what for what, differs in (
            ("status", o.status != w["status"]), ("due date", o.due and o.due != w.get("due")),
            ("planned date", o.planned and o.planned != w.get("planned_for")),
            ("priority", o.priority and o.priority != w.get("priority")),
            ("person", o.assignee and fold(self.team.who(o.assignee)["name"]) != fold(lead))) if differs]
        if other:
            said = other[0] if len(other) == 1 else f"{', '.join(other[:-1])} and {other[-1]}"
            self.notes.add(o.n, "", f"It has a different {said} in the sheet: left as it is here.")

    def _same_title(self, o: OpenOrder, on: On) -> bool:
        """Without a number, work is known by what it's on, its title and the day it was raised."""
        return any(w["opened"] == o.opened if o.opened else w["status"] in OPEN_STATUSES
                   for w in self.titled.get((on.id, fold(o.title))) or [])

    # ---- one that's planned here -----------------------------------------------------------------

    def _planned(self, o: OpenOrder, on: On, source: dict) -> str | None:
        """The row's work order, when it names a planned task or a package: the one here for it, or one raised for
        it. None: it's here, and there's nothing to do."""
        r, package = self.r, source["label"] == "WorkPackage"
        job = r._package_state(r._package_chain(source)[-1])["open"] if package else \
            r._open_wo_for(r.s.inn(r.org, source["id"], "FOR"))
        if job and not o.external_id:
            self.notes.add(o.n, "", SAME_NO_NUMBER)
            self.report["already_there"] += 1
            return None
        # A visit's work order is for all its tasks: it isn't one task's.
        if job and (job.get("external_id") or not package and r.s.out(r.org, job["id"], "RAISED_FROM")):
            self.notes.add(o.n, "", SECOND)
            return self._raise(o, on)
        if job:
            self.notes.add(o.n, "", TAKEN)
            self._fill(o, job["id"])
            self.report["matched"] += 1
            return job["id"]
        due, latest, following = self._visit(source)
        if o.due and following and o.due >= following:
            self.notes.add(o.n, "", OTHER_VISIT)
            return self._raise(o, on)
        if package:
            return self._visit_of(o, on, source)
        self.notes.add(o.n, "", LINKED)
        if o.due and latest and o.due > latest:
            self.notes.add(o.n, self.heading("due"), KEPT_DATE)
        elif o.due:
            due = o.due
        elif due:
            self.notes.add(o.n, "", TASKS_DATE)
        return self._raise(o, on, source, due)

    def _visit(self, source: dict) -> tuple[str | None, str | None, str | None]:
        """The next visit of a task or a package: the day it's due, the latest a work order for it may be due without
        being a deferral, and the day of the one after it (None: not known)."""
        try:
            v = self.r._visit_at(source["id"])
        except Invalid:  # it goes by its package's visits, has no date yet, or is held
            due = self.r.next_due(source["id"]) if source["label"] == "Task" else None
            return due, due, None
        return v["due"], max(v["due"], v["original_due"]), v["following"]

    def _visit_of(self, o: OpenOrder, on: On, package: dict) -> str:
        """The package's next visit, raised as the app raises it, is the row's work order."""
        raised: list[dict] = []
        try:
            self.r.attempt(lambda: raised.append(self.r.raise_package_visit(package["id"])))
        except Invalid as err:
            self.notes.add(o.n, "", f"The package's next visit can't be raised now, so it comes in on its own, not linked. {err}")
            return self._raise(o, on)
        self.notes.add(o.n, "", VISIT)
        if with_it := raised[0].get("with_it"):
            self.notes.add(o.n, "", f"{len(with_it)} more {'is' if len(with_it) == 1 else 'are'} raised with it, for the "
                                    "packages done on the same visit.")
        job = raised[0]["work_order"]["id"]
        self._fill(o, job)
        self._count()
        return job

    # ---- making it, and what it says -------------------------------------------------------------

    def _raise(self, o: OpenOrder, on: On, task: dict | None = None, due: str | None = None) -> str:
        ids = {f"{kind}_id": on.id if on.kind == kind else None for kind in ("position", "item", "location")}
        job = self.r.open_work_order(
            title=o.title, type=o.type or ("preventive" if task else "other"), task_id=task and task["id"],
            due=due if task else o.due, notes=o.notes, trade=o.trade, opened=o.opened or None, **ids)
        self._fill(o, job["id"], fresh=True)
        self._count()
        return job["id"]

    def _count(self) -> None:
        for key in ("new", "work_orders", "open_orders"):
            self.report[key] += 1

    def _fill(self, o: OpenOrder, job_id: str, fresh: bool = False) -> None:
        """Its old number, and what the sheet says of it. ``fresh``: it was made from the row; one the app raised
        keeps what's on it."""
        for text in o.asides:
            self.notes.add(o.n, "", text)
        r, w = self.r, self.r._get(job_id, "WorkOrder")
        if o.external_id:
            r._emit("external_id.set", {"id": job_id, "external_id": o.external_id, "on": r.today()})
        if w["status"] == "open" and (o.status != "open" or o.status_said and norm(o.status_said) not in PLAIN["open"]):
            said = "" if norm(o.status_said) in PLAIN[o.status] else f"{o.status_said} in the other system"
            r._emit("work_order.status", {"id": job_id, "status": o.status, "on": r.today(), "note": said})
        if o.assignee and (fresh or not people_on(w)):
            r._assign(w, [self.team.who(o.assignee, counts=True)])
        if o.priority and (fresh or not w.get("priority")):
            r._prioritise(w, o.priority)
        if o.planned and not w.get("planned_for"):
            r.update_work_order(job_id, planned_for=o.planned)
        if fresh:
            return
        notes = o.notes if fold(o.title) == fold(w["title"]) else _with_first(o.title, o.notes)
        if notes and w.get("notes"):
            r.update_work_order(job_id, append_note=notes)
        elif notes:
            r.update_work_order(job_id, notes=notes)

    def finish(self) -> None:
        """What's said once of the whole sheet."""
        for text in self.team.notes():
            self.notes.add(None, "", text)


class _Plan:
    """The planned tasks and packages a row may name: a task by its ID in the other system, else either by name."""

    def __init__(self, r: Rehearsal, where: Where):
        self.r, self.where = r, where
        self.by_id: dict[str, dict] = {}
        self.by_name: dict[str, list[dict]] = {}
        for node in [*r.s.nodes(r.org, "Task"), *r.s.nodes(r.org, "WorkPackage")]:
            if node.get("retired"):
                continue
            if node["label"] == "Task" and node.get("external_id"):
                self.by_id.setdefault(fold(node["external_id"]), node)
            self.by_name.setdefault(fold(node["name"]), []).append(node)
        self._at: dict[str, dict | None] = {}

    def find(self, o: OpenOrder) -> tuple[dict | None, str]:
        """What a row names, wherever it is: (the task or package, "") or (None, why not)."""
        found = self.by_id.get(fold(o.task))
        alike = [found] if found else [x for x in self.by_name.get(fold(o.task)) or [] if self._subject(x)]
        if len(alike) == 1:
            return alike[0], ""
        if alike:
            return None, f"There are {len(alike)} planned tasks and packages called '{squash(o.task)[:120]}' here."
        return None, f"There's no planned task or package '{squash(o.task)[:120]}' here."

    def at(self, o: OpenOrder, on: On) -> tuple[dict | None, str]:
        """What a row names, for work on ``on``: the task there, or a package there, above it or inside it."""
        found = self.by_id.get(fold(o.task))
        if found:
            return (found, "") if self._near(found, on) else (None, ELSEWHERE)
        there = self.there(o.task, on) or [x for x in self.by_name.get(fold(o.task)) or []
                                           if x["label"] == "WorkPackage" and self._near(x, on)]
        if len(there) == 1:
            return there[0], ""
        return None, f"There are {len(there)} planned tasks or packages of that name there, so it isn't linked to one." \
            if there else NO_TASK

    def there(self, name: str, on: On) -> list[dict]:
        """The tasks of a name on what ``on`` is."""
        return [x for x in self.by_name.get(fold(name)) or []
                if x["label"] == "Task" and (self._subject(x) or {}).get("id") in (on.id, on.item_id)]

    def on(self, source: dict) -> On:
        """What a task or package is on, for a row that only names it."""
        subject = self._subject(source)
        assert subject is not None
        return On(subject["label"].lower(), subject["id"])

    def _subject(self, x: dict) -> dict | None:
        if x["id"] not in self._at:
            self._at[x["id"]] = _subject(self.r.s, self.r.org, x) if x["label"] == "Task" else self.r._package_subject(x)
        return self._at[x["id"]]

    def _near(self, x: dict, on: On) -> bool:
        subject = self._subject(x)
        if subject is None:
            return False
        return subject["id"] in (on.id, on.item_id) or on.id in self._above(subject["id"]) or \
            subject["id"] in self._above(on.id)

    def _above(self, position_id: str) -> set[str]:
        out: set[str] = set()
        above = self.where.places.above
        at = above.get(position_id)
        while at and at not in out:
            out.add(at)
            at = above.get(at)
        return out


class _Team:
    """Who a sheet's names are: members of the team by name or email, its groups by name."""

    def __init__(self, r: Rehearsal):
        self.r = r
        self._found: dict[str, dict] = {}
        self._why: dict[str, str] = {}  # for a name kept as typed: nobody, or several
        self._jobs: Counter = Counter()

    def who(self, text: str, counts: bool = False) -> dict:
        """The person (or group) a cell names, as a work order holds one. ``counts``: it's given a work order."""
        if text not in self._found:
            self._found[text] = self._look(text)
        if counts:
            self._jobs[text] += 1
        return self._found[text]

    def _look(self, text: str) -> dict:
        given = squash(text)[:120]
        last, comma, first = given.partition(",")  # "Okafor, Sam"
        names = {given.casefold(), *([f"{first.strip()} {last.strip()}".casefold()] if comma else [])}
        members = self.r.people.members() if self.r.people else []
        found = [x for x in members if names & {squash(x.get(k)).casefold() for k in ("name", "email")} - {""}]
        if len(found) == 1:
            return {"uid": found[0].get("uid"), "name": found[0].get("name") or found[0].get("email") or given}
        if not found:
            group = next(((ref, g) for ref, g in self.r._groups().items() if g["name"].casefold() in names), None)
            if group:
                return {"uid": None, "name": group[1]["name"], "group": group[0]}
        self._why[text] = "several" if found else "nobody"
        return {"uid": None, "name": given}

    def notes(self) -> list[str]:
        out = []
        for why, said in (
                ("nobody", "Nobody here goes by {}, so {} kept as typed and the work isn't in anybody's My work: {}."),
                ("several", "More than one person here goes by {}, so {} kept as typed. Use the email instead: {}.")):
            names = [(text, n) for text, n in self._jobs.most_common() if self._why.get(text) == why]
            if names:
                shown = [f"{squash(text)[:120]} ({n:,} work order{'' if n == 1 else 's'})" for text, n in names[:NAMED]]
                rest = [f"{len(names) - NAMED:,} more names"] if len(names) > NAMED else []
                every = [*shown, *rest]
                listed = every[0] if len(every) == 1 else f"{', '.join(every[:-1])} and {every[-1]}"
                one = len(names) == 1
                out.append(said.format("this name" if one else "these names", "it's" if one else "they're", listed))
        return out
