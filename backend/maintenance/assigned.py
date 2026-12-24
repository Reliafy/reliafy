"""Who does the work and how urgent it is: the people on a job, who usually does a task's or a package's,
priorities, My work, and somebody's jobs given to someone else when they leave the team (Dec 2026).

A job has up to ten people, the first of them the lead. Each is a member of the team, by their account's
id, or a typed name (a contractor); a typed name is never taken for a member's. A job's ``assignee``, which
was one typed name before this, goes on saying the lead's name, so what reads it reads the same; one typed
the old way still counts as who has the job.

The lead can be one of the team's groups instead (approvals/setup_ops.py keeps those): anyone in it may do the
job, and it's in the My work of each until one of them takes it, or starts it. Whoever does becomes the lead.

A task and a top package may say who usually does them and how urgent they are. Each job raised takes both
as they are then. A change to them reaches jobs already raised only when asked, and only those not started
(job_lines.py ``_job_started``).

New events (older logs replay unchanged). Each names one record, also when several are changed at once: an
operator erasing one asset's history (purge.py) couldn't take an event that names another asset's job too.

- ``work_order.assigned {id, people: [{uid, name, group?}], on}``: who has it now, the lead first; [] nobody.
  ``group``: the lead is one of the team's groups (:data:`GROUP` and its id), and ``uid`` is None.
- ``work_order.priority_set {id, priority, on}``: urgent, high, normal, low, or None.
- ``task.usual_set`` / ``package.usual_set {id, people, priority, on}``: both, as they are now.
- ``work_order.labour_by {id, work_order_id, hours, who, uid, rate, rate_private, on, note}``: hours worked by
  a member. ``rate_private``: they have a usual rate, so ``rate`` is None and what the hours cost is kept
  apart from the log (people.py).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable, Iterable, Iterator

from backend.maintenance.core import limits as _limits
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound, work_management_on
from backend.maintenance.core.helpers import _day, _list, _text
from backend.maintenance.core.terms import OPEN_STATUSES
from backend.maintenance.people import People, nobodys
from backend.maintenance.store import new_id

#: The most urgent first. A job with none comes among the normal ones and shows nothing.
PRIORITIES = ("urgent", "high", "normal", "low")
_RANK = {p: n for n, p in enumerate(PRIORITIES)}
#: What a list of jobs may be narrowed to besides a member's id: the reader's own, those nobody has, and
#: "name:Acme Pumps", those of a typed name, or "group:<its id>", those of a group.
ME, NOBODY, TYPED, IN_GROUP = "me", "nobody", "name:", "group:"
#: A group on a job is written "group_<its id>". The id alone would tie together every job the group has: an
#: operator erasing one asset's history (purge.py) takes whatever holds the id of something that goes.
GROUP = "group_"
USUAL = {"Task": "task", "WorkPackage": "package"}


# ---- projectors -----------------------------------------------------------------------

def _people_in(p: dict) -> list[dict]:
    return [{"uid": x.get("uid"), "name": x["name"], **({"group": x["group"]} if x.get("group") else {})}
            for x in p.get("people") or []]


def _assigned(s, org: str, p: dict) -> None:
    people = _people_in(p)
    s.patch_node(org, p["id"], {"people": people, "assignee": people[0]["name"] if people else ""})


def _priority_set(s, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"priority": p.get("priority")})


def _usual_set(s, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"usual_people": _people_in(p), "priority": p.get("priority")})


def _labour_by(s, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "Labour", {
        "hours": p["hours"], "who": p["who"], "uid": p["uid"], "rate": p.get("rate"),
        "rate_private": bool(p.get("rate_private")), "on": p["on"], "note": p.get("note", ""), "removed": False})
    s.put_edge(org, "OF", p["id"], p["work_order_id"])


PROJECTORS = {
    "work_order.assigned": _assigned, "work_order.priority_set": _priority_set,
    "task.usual_set": _usual_set, "package.usual_set": _usual_set, "work_order.labour_by": _labour_by,
}


# ---- people and priorities as given -----------------------------------------------------

def _same(a: dict, b: dict) -> bool:
    """Whether two entries are one person: the same member, the same group, or the same typed name."""
    for key in ("uid", "group"):
        if a.get(key) or b.get(key):
            return a.get(key) == b.get(key)
    return a["name"].casefold() == b["name"].casefold()


def group_id_of(x: dict) -> str | None:
    """The id of the group an entry is; None for a person."""
    return str(x["group"])[len(GROUP):] if x.get("group") else None


def _entry(person: str, me: str | None) -> dict:
    """Whoever a list is narrowed to, as an entry to compare: "me", "name:…", "group:…" or a member's id."""
    if person.startswith(TYPED):
        return {"uid": None, "name": person[len(TYPED):]}
    if person.startswith(IN_GROUP):
        return {"uid": None, "name": "", "group": GROUP + person[len(IN_GROUP):]}
    return {"uid": me if person == ME else person, "name": ""}


def people_on(w: dict) -> list[dict]:
    """Who has a job: the people picked for it, or the one name typed the way it was before there were any."""
    return w.get("people") or ([{"uid": None, "name": w["assignee"]}] if w.get("assignee") else [])


def _instead(people: list[dict], one: dict, to: dict | None) -> list[dict]:
    """The same people with ``to`` where ``one`` was, once each. A group only ever leads, so where they were
    helping somebody who still has it, a group doesn't take their place."""
    out: list[dict] = []
    for n, x in enumerate(people):
        now = x if not _same(x, one) else None if to and to.get("group") and n else to
        if now and not any(_same(now, y) for y in out):
            out.append(now)
    return out


def priority_of(value) -> str | None:
    said = str(value or "").strip().lower()
    if said in ("", "none"):
        return None
    if said not in PRIORITIES:
        raise Invalid(f"The priority is one of {', '.join(PRIORITIES)}, or left empty for none.")
    return said


class AssignedOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: who does the work, and how urgent it is."""

    #: The workspace's people and their rates, for whoever is asking (people.py; runtime.py gives a request's).
    #: None where nobody is: the daily run, a webhook, an export's job. Names are then as they were written.
    people: People | None = None

    def _people_given(self, given, already: Iterable[dict] = ()) -> list[dict]:
        """People as asked for, the lead first: [{uid} for a member, {name} (or the name itself) for somebody
        outside the team, or {group_id} for one of the team's groups, as the lead]. ``already``: those on the
        record now, who may stay on it after leaving the team."""
        if isinstance(given, (str, dict)):
            given = [given]
        out: list[dict] = []
        for x in _list(given, "people"):
            x = {"name": x} if isinstance(x, str) else x
            if not isinstance(x, dict):
                raise Invalid("Each person is {uid} (a member of the team) or {name} (somebody outside it); the lead can "
                              "be {group_id}, a group.")
            uid, group_id = x.get("uid"), x.get("group_id") or group_id_of(x)
            if group_id:
                person = self._group_given(group_id, already)
            elif uid not in (None, ""):
                if not isinstance(uid, str):
                    raise Invalid("A person's uid is text: a member's id.")
                uid = self.actor if uid == ME else uid
                name = self._member_name(uid) or next((y["name"] for y in already if y.get("uid") == uid), None)
                if name is None:
                    raise Invalid("That person isn't in this team. Pick somebody who is, or type their name.")
                person = {"uid": uid, "name": name}
            else:
                name = " ".join(_text(x.get("name"), "name").split())
                if not name:
                    raise Invalid("Say who: pick somebody in the team, or type their name.")
                person = {"uid": None, "name": name}
            if not any(_same(person, y) for y in out):
                out.append(person)
        if any(x.get("group") for x in out[1:]):
            raise Invalid("A group can only be the lead. Put it first, or name the people who help.")
        if len(out) > _limits.MAX_PEOPLE_PER_JOB:
            raise LimitReached(f"At most {_limits.MAX_PEOPLE_PER_JOB} people on one job, the lead included.")
        return out

    def _member_name(self, uid: str) -> str | None:
        """A member's name now; None for somebody who isn't in the team. Where nobody is asking (an approved
        change the daily run puts in place), the team itself is read."""
        if self.people:
            return self.people.named(uid)
        team = self._approval_team()
        return ((team.person(uid) if team else None) or {}).get("name")

    # ---- groups of the team's people ------------------------------------------------------

    def _groups(self) -> dict[str, dict]:
        """The team's groups with somebody in them now, by how a job names one: {ref: {id, name, people: [uid]}}."""
        if "work_groups" not in self._memo:  # forgotten at the next event, which may change one
            here = self.people.member if self.people else (lambda uid: True)
            found = {GROUP + g["id"]: {"id": g["id"], "name": g["name"], "people": [u for u in g["people"] if here(u)]}
                     for g in self._approval_groups().values() if not g["removed"]}
            self._memo["work_groups"] = {ref: g for ref, g in found.items() if g["people"]}
        return self._memo["work_groups"]

    def _group_given(self, group_id, already: Iterable[dict]) -> dict:
        ref = f"{GROUP}{group_id}"
        name = (self._groups().get(ref) or {}).get("name") or next(
            (y["name"] for y in already if y.get("group") == ref), None)
        if name is None:
            raise Invalid("The team has no group like that with anybody in it. Pick another, or somebody by name.")
        return {"uid": None, "name": name, "group": ref}

    def _group_leads(self, people: list[dict]) -> dict | None:
        """The group a job is given to, while nobody in it has taken it."""
        return self._groups().get(people[0]["group"]) if people and people[0].get("group") else None

    def take_work_order(self, work_order_id) -> dict:
        """Take an open work order that's given to a group you're in, or to nobody: you lead it from now on, and
        anyone helping stays. Refused once somebody else has it."""
        self._need_work_management()
        with self.s.exclusive():  # two people may press it at the same moment: the first has it
            self._memo.clear()
            w = self._open_jobs_named(work_order_id)[0]
            had = people_on(w)
            if had and had[0].get("uid") != self.actor:
                group = self._group_leads(had)
                if group is None or self.actor not in group["people"]:
                    raise Invalid(f"#{w['number']} is for anyone in {had[0]['name']}, and you aren't one of them. "
                                  "Assign it to yourself instead." if had[0].get("group") else
                                  f"{self._people_view(had)[0]['name']} has #{w['number']} now. Assign it to yourself instead.")
            self._take(w)
        return self.work_order(w["id"])

    def _take(self, w: dict) -> None:
        me = self._people_given([{"uid": ME}])[0]
        self._assign(w, [me, *(x for x in people_on(w)[1:] if not _same(x, me))])

    def _started_by(self, w: dict) -> None:
        """Somebody in the group a job is given to who starts it has taken it."""
        group = self._group_leads(people_on(w))
        if group and self.actor in group["people"]:
            self._take(w)

    # ---- how they're shown, and which jobs are meant ---------------------------------------

    def _people_view(self, people: list[dict]) -> list[dict]:
        """People as a page shows them: the name each has now, who leads, and who isn't in the team any more. A
        group has its group_id, and ``mine`` where the reader is in it; ``left``: it's gone, or nobody's in it."""
        out = []
        for n, x in enumerate(people):
            if x.get("group"):
                group = self._groups().get(x["group"])
                out.append({"uid": None, "group_id": group_id_of(x), "name": group["name"] if group else x["name"],
                            "lead": n == 0, "mine": bool(group and self.actor in group["people"]),
                            **({} if group else {"left": True})})
                continue
            now = self.people.named(x["uid"]) if self.people and x.get("uid") else None
            row = {"uid": x.get("uid"), "name": now or x["name"], "lead": n == 0}
            if x.get("uid") and self.people and now is None:
                row["left"] = True
            out.append(row)
        return out

    def _who_and_priority(self, w: dict) -> dict:
        """The people on a job and its priority, for its row in a list and its page."""
        return {"people": self._people_view(people_on(w)), "priority": w.get("priority")}

    def _open_jobs_named(self, ids) -> list[dict]:
        given = _list([ids] if isinstance(ids, str) else ids, "work orders", _limits.MAX_JOBS_AT_ONCE)
        jobs = [self._get(x, "WorkOrder") for x in dict.fromkeys(str(x) for x in given)]
        if not jobs:
            raise Invalid("Say which work orders.")
        ended = [w for w in jobs if w["status"] not in OPEN_STATUSES]
        if ended:
            raise Invalid(f"Work order #{ended[0]['number']} is {ended[0]['status']}: only open ones can be changed.")
        return jobs

    # ---- changing several at once ---------------------------------------------------------

    def _change_jobs(self, jobs: list[dict], change: Callable[[dict], bool]) -> dict:
        """``change`` made to each job, saying whether it was one: {changed, work_orders}."""
        changed = sum([change(w) for w in jobs])
        return {"changed": changed, "work_orders": [self._wo_brief(self.s.node(self.org, w["id"])) for w in jobs]}

    def _assign(self, w: dict, people: list[dict]) -> bool:
        if people_on(w) == people:
            return False
        self._emit("work_order.assigned", {"id": w["id"], "people": people, "on": self.today()})
        return True

    def _prioritise(self, w: dict, priority: str | None) -> bool:
        if w.get("priority") == priority:
            return False
        self._emit("work_order.priority_set", {"id": w["id"], "priority": priority, "on": self.today()})
        return True

    def assign_work_orders(self, work_order_ids, people) -> dict:
        """Give open work orders to people, in place of whoever has them: the lead first, up to nine others;
        [] leaves them with nobody. Returns {changed, work_orders}."""
        self._need_work_management()
        jobs = self._open_jobs_named(work_order_ids)
        chosen = self._people_given(people or [], [x for w in jobs for x in people_on(w)])
        return self._change_jobs(jobs, lambda w: self._assign(w, chosen))

    def prioritise_work_orders(self, work_order_ids, priority) -> dict:
        """Open work orders' priority (none: '')."""
        self._need_work_management()
        jobs, chosen = self._open_jobs_named(work_order_ids), priority_of(priority)
        return self._change_jobs(jobs, lambda w: self._prioritise(w, chosen))

    def plan_work_orders(self, work_order_ids, planned_for) -> dict:
        """The day open work orders are planned for (none: ''). Their due dates stay."""
        self._need_work_management()
        jobs, day = self._open_jobs_named(work_order_ids), _day(planned_for, "planned date") if planned_for else None

        def plan(w: dict) -> bool:
            if w.get("planned_for") == day:
                return False
            self.update_work_order(w["id"], planned_for=day or "")
            return True
        return self._change_jobs(jobs, plan)

    def _typed_lead(self, wo: dict, assignee) -> list[dict] | None:
        """What typing over the assignee of a job with people picked for it comes to: the whole of who has it.
        None where nobody was picked, so the name goes on the job as it always did."""
        had = wo.get("people")
        if assignee is None or not had:
            return None
        name = _text(assignee, "assignee")[:120]
        if name == had[0]["name"]:
            return had
        return [{"name": name}, *had[1:]] if name else []

    def with_who(self, change, people=None, priority=None, work_order_id=None) -> dict:
        """Raise or change a work order (``change``), and give it these people and this priority in the same step:
        both are checked first. Either left out is left alone, so a job raised keeps what its task says ('' : no
        priority)."""
        had = people_on(self._get(work_order_id, "WorkOrder")) if work_order_id else ()
        chosen = None if people is None else self._people_given(people, had)
        urgency = priority_of(priority)
        wo = change()
        if chosen is not None:
            self.assign_work_orders([wo["id"]], chosen)
        if priority is not None:
            self.prioritise_work_orders([wo["id"]], urgency)
        return wo if chosen is None and priority is None else {**wo, **self.work_order(wo["id"])}

    # ---- who usually does it --------------------------------------------------------------

    def _give_usual(self, work_order_id: str, source: dict | None) -> None:
        """A job just raised from a task or a package takes who usually does it, and its priority."""
        if source and (source.get("usual_people") or source.get("priority")):
            wo = self._get(work_order_id, "WorkOrder")
            self._assign(wo, source.get("usual_people") or [])
            self._prioritise(wo, source.get("priority"))

    def _set_usual(self, node: dict, people: list[dict], priority: str | None) -> bool:
        if (node.get("usual_people") or [], node.get("priority")) == (people, priority):
            return False
        self._emit(f"{USUAL[node['label']]}.usual_set", {"id": node["id"], "people": people, "priority": priority,
                                                         "on": self.today()})
        return True

    def _copy_usual(self, copies: dict[str, str]) -> None:
        """Tasks copied with their asset ({a task: its copy}) are done by the same people."""
        for old, new in copies.items():
            task = self.s.node(self.org, old, "Task") or {}
            self._set_usual(self._get(new, "Task"), task.get("usual_people") or [], task.get("priority"))

    def _usual_target(self, target_id) -> dict:
        node = self.s.node(self.org, str(target_id or ""))
        if node is None or node["label"] not in USUAL:
            raise NotFound(target_id)
        return node

    def _jobs_of(self, node: dict) -> list[dict]:
        """The open jobs raised from a task on its own, or from a package, the lowest number first."""
        if not work_management_on(self):
            return []
        packaged = node["label"] == "WorkPackage"
        found = [w for w in self.s.inn(self.org, node["id"], "RAISED_FROM" if packaged else "FOR")
                 if w["label"] == "WorkOrder" and w.get("status") in OPEN_STATUSES
                 and (packaged or not self.s.out(self.org, w["id"], "RAISED_FROM"))]
        return sorted(found, key=lambda w: w["number"])

    def usual(self, target_id) -> dict:
        """Who usually does a task or a package, how urgent it is, and the open jobs a change could reach:
        {id, kind, name, people, priority, raised_by (the package whose jobs do it, when that's not itself),
        open_jobs: [{id, number, title, started (why, or None)}]}."""
        node = self._usual_target(target_id)
        above = None
        if node["label"] == "WorkPackage":
            top = self._package_chain(node)[-1]
            above = top if top["id"] != node["id"] else None
        else:
            entry = self._package_index().get(node["id"])
            above = entry["root"] if entry and entry["active"] else None
        return {"id": node["id"], "kind": USUAL[node["label"]], "name": node.get("name") or "",
                "people": self._people_view(node.get("usual_people") or []), "priority": node.get("priority"),
                "raised_by": above and {"id": above["id"], "name": above["name"]},
                "open_jobs": [{"id": w["id"], "number": w["number"], "title": w["title"], "started": self._job_started(w)}
                              for w in self._jobs_of(node)]}

    def set_usual(self, target_id, people=None, priority=None, open_jobs=False) -> dict:
        """Who usually does a task or a top package ([] nobody) and how urgent it is ('' none); one left out
        stays. The jobs raised from now on take both. ``open_jobs``: so do the open ones that haven't started,
        for what's given here. Returns :meth:`usual` with ``changed``, how many jobs that was."""
        self._need_work_management()
        node = self._usual_target(target_id)
        if node.get("retired"):
            raise Invalid(f"{node.get('name') or 'That'} has been retired: restore it first.")
        if people is None and priority is None:
            raise Invalid("Say who usually does it, its priority, or both.")
        if node["label"] == "WorkPackage":
            top = self._package_chain(node)[-1]
            if top["id"] != node["id"]:
                raise Invalid(f"{node['name']} is done on the visits of {top['name']}: set it there.")
        had = node.get("usual_people") or []
        chosen = had if people is None else self._people_given(people, had)
        urgency = node.get("priority") if priority is None else priority_of(priority)
        self._set_usual(node, chosen, urgency)
        changed = 0
        for w in self._jobs_of(node) if open_jobs else []:
            if not self._job_started(w):
                changed += any([people is not None and self._assign(w, chosen),
                                priority is not None and self._prioritise(w, urgency)])
        return self.usual(node["id"]) | {"changed": changed}

    # ---- lists ----------------------------------------------------------------------------

    def _narrowed(self, jobs: list[dict], person=None, priority=None) -> list[dict]:
        """The jobs of one person (a member's id, "nobody", "name:<as typed>", "group:<its id>", or "me": the
        reader's own, with those of the groups they're in) and of one priority ("none": those with none set)."""
        if person:
            person = str(person)
            if person == NOBODY:
                jobs = [w for w in jobs if not people_on(w)]
            else:
                wanted = [_entry(person, self.actor)]
                if person == ME:
                    wanted += [{"uid": None, "name": "", "group": ref} for ref, g in self._groups().items()
                               if self.actor in g["people"]]
                jobs = [w for w in jobs if any(_same(x, one) for x in people_on(w) for one in wanted)]
        if priority:
            urgency = priority_of(priority)
            jobs = [w for w in jobs if w.get("priority") == urgency]
        return jobs

    def my_work(self) -> dict:
        """The open jobs the reader is on, and those for a group they're in, as {today, week_ends, late, this_week, later}: late, its due date has
        passed; this week, due or planned for a day up to Sunday; later, the rest. In each the most urgent come
        first, then by due date. One the stores won't have the parts for by its day has ``short_parts``
        (:meth:`jobs_short`)."""
        today = self.today()
        sunday = date.fromisoformat(today) + timedelta(days=6 - date.fromisoformat(today).weekday())
        out: dict[str, Any] = {"today": today, "week_ends": sunday.isoformat(), "late": [], "this_week": [], "later": []}
        if not self.actor or not work_management_on(self):
            return out
        mine = [w for w in self._narrowed(self.s.nodes(self.org, "WorkOrder"), ME) if w["status"] in OPEN_STATUSES]
        mine.sort(key=lambda w: (_RANK[w.get("priority") or "normal"], w.get("due") or "9999-12-31", w["number"]))
        short = self.jobs_short(mine)
        for w in mine:
            row = self._wo_brief(w) | ({"short_parts": short[w["id"]]} if w["id"] in short else {})
            days = [d for d in (w.get("due"), w.get("planned_for")) if d]
            out["late" if row["overdue"] else "this_week" if days and min(days) <= out["week_ends"] else "later"].append(row)
        return out

    # ---- the team, and somebody who has left it ---------------------------------------------

    def _held(self) -> Iterator[tuple[str, dict, list[dict]]]:
        """Every open job, task and package with people named on it, as (what a count of them is called, it, the
        people)."""
        for label, key, count in (("WorkOrder", "people", "work_orders"), ("Task", "usual_people", "tasks"),
                                  ("WorkPackage", "usual_people", "packages")):
            for n in self.s.nodes(self.org, label):
                if n.get(key) and not n.get("retired") and (label != "WorkOrder" or n["status"] in OPEN_STATUSES):
                    yield count, n, n[key]

    def people_who_left(self) -> list[dict]:
        """Everyone still on an open job, or down as who usually does a task or a package, who isn't in the team
        any more: [{uid, name, work_orders, tasks, packages}], the last three how many of each. A group that's
        gone, or that nobody is in now, is one too: its uid here is "group:<its id>", and ``group`` is true."""
        found: dict[str, dict] = {}
        for count, _, people in self._held() if self.people else ():
            for x in people:
                if self.people.member(x["uid"]) is None if x.get("uid") else x.get("group") and x["group"] not in self._groups():
                    who = x["uid"] or IN_GROUP + str(group_id_of(x))
                    row = found.setdefault(who, {"uid": who, "name": x["name"], "group": bool(x.get("group")),
                                                 "work_orders": 0, "tasks": 0, "packages": 0})
                    row[count] += 1
        return sorted(found.values(), key=lambda r: (r["name"].casefold(), r["uid"]))

    def hand_over(self, uid, to=None) -> dict:
        """Give everything one member (or "group:<its id>") has to somebody else in one go: their open jobs, and
        the tasks and packages they usually do. ``to``: {uid}, {name} or {group_id}; None takes them off, so a job
        they alone had is nobody's. Returns {work_orders, tasks, packages}: how many of each."""
        self._need_work_management()
        theirs = _entry(str(uid or ""), self.actor)
        held = [x for x in self._held() if any(_same(y, theirs) for y in x[2])] if uid else []
        if not held:
            raise Invalid("They have no open jobs here, and nothing they usually do.")
        person = self._people_given([to])[0] if to else None
        if person and _same(person, theirs):
            raise Invalid("Those are theirs already: pick somebody else.")
        counts = {"work_orders": 0, "tasks": 0, "packages": 0}
        for count, node, people in held:
            now = _instead(people, theirs, person)
            counts[count] += self._assign(node, now) if count == "work_orders" else \
                self._set_usual(node, now, node.get("priority"))
        return counts

    def team(self) -> dict:
        """The people to pick from: {team (whether this is a team's workspace; else it's one person's), members:
        [{uid, name, me, has_rate, rate?}], groups: [{id, name, people: [their names]}], left
        (:meth:`people_who_left`), can_set_rates}. ``rate`` is there only for whoever runs the workspace."""
        people, today = self.people, self.today()
        if people is None:
            return {"team": False, "members": [], "groups": [], "left": [], "can_set_rates": False}
        priced, rates = people.with_a_rate(today), people.rates(today)
        members = [{"uid": x["uid"], "name": people.named(x["uid"]) or "", "me": x["uid"] == self.actor,
                    "has_rate": x["uid"] in priced, **({"rate": rates.get(x["uid"])} if people.runs else {})}
                   for x in people.members()]
        groups = [{"id": g["id"], "name": g["name"], "people": [people.named(u) for u in g["people"]]}
                  for g in self._groups().values()]
        return {"team": people.is_team, "members": sorted(members, key=lambda x: x["name"].casefold()),
                "groups": sorted(groups, key=lambda g: g["name"].casefold()),
                "left": self.people_who_left() if work_management_on(self) else [], "can_set_rates": people.runs}

    # ---- hours, and what they cost ----------------------------------------------------------

    def set_usual_rate(self, uid, rate) -> dict:
        """A member's usual hourly rate from today (None or '' clears it). Hours already logged stay as they are."""
        people = self.people
        self._may_write()
        uid = self.actor if uid == ME else uid
        if people is None or people.member(uid) is None:
            raise NotFound(uid)
        if not people.runs:
            raise Invalid("Only the team's owner or an administrator sets somebody's usual rate.")
        people.set_rate(uid, self._amount(rate, "hourly rate"), self.today())
        return self.team()

    def _labour_by(self, work_order_id: str, uid, hours: float, rate: float | None, on: str, note: str) -> dict:
        """Hours worked by a member. With a usual rate they're priced at it, and what they cost is shown only to
        whoever runs the workspace, who may give another rate for these hours."""
        who = self._people_given([{"uid": uid}])[0]
        # Nobody is asking where an approved change is made for whoever sent it: its hours have a price all the same.
        people = self.people or nobodys(self.org, keeps=not getattr(self.s, "scratch", False))
        private = people.has_rate(who["uid"], on)
        line = new_id()
        self._may_write()
        if private:
            if rate is not None and not people.runs:
                raise Invalid(f"{who['name']}'s hourly rate is filled in for you: leave the rate out.")
            if rate is not None and not people.keeps:  # a draft's changes, and a batch's, are kept as they're sent
                raise Invalid(f"Log these hours on the work order itself: a draft or a batch would show everyone the "
                              f"rate. Without a rate, they're at {who['name']}'s usual one.")
            people.keep_line_rate(line, who["uid"], on, rate)
        self._emit("work_order.labour_by", {
            "id": line, "work_order_id": work_order_id, "hours": hours, "who": who["name"], "uid": who["uid"],
            "rate": None if private else rate, "rate_private": private, "on": on, "note": note})
        return self.work_order(work_order_id)

    def cost_for_everyone(self, work_order_id: str) -> float:
        """What a job has cost as anyone in the workspace may be told it, without its hours at private rates,
        whoever is asking: for what's written in the log, such as a request for approval."""
        return self._wo_costs(work_order_id, for_everyone=True)["totals"]["total"]

    def private_labour(self, work_order_id: str) -> list[dict]:
        """A job's hours at private rates, as everyone may see them: whose, when and how many, and no rate."""
        return [{k: e.get(k) for k in ("id", "uid", "on", "hours")}
                for e in self.s.inn(self.org, work_order_id, "OF", label="Labour")
                if e.get("rate_private") and not e.get("removed")]

    def with_rates(self, lines: Iterable[dict]) -> list[dict]:
        """Labour lines with their private rates filled in for whoever runs the workspace. For anyone else, and
        wherever nobody is asking (an export's job), such a line has no rate and ``rate_private`` true."""
        lines = list(lines)
        private = [x for x in lines if x.get("rate_private")]
        rates = self.people.line_rates(private) if private and self.people else {}
        return [{**x, "rate": rates.get(x["id"])} if x.get("rate_private") else x for x in lines]
