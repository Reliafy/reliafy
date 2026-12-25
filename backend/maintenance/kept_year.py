"""The plan's year for a whole workspace, kept between reads.

The calendar asks for every task's days at once (plan_year.py). In a workspace of 2,000 assets that takes
seconds to work out, and a planner moving work about would ask for it again after every move. So each process
keeps the last answer, and works out again only what could have changed.

**What brings it up to date.** The graph changes only by events, so the events written to this workspace since
the answer was worked out say what's different. One that can't move a date (a photo, a note, a cost) changes
nothing. One about an asset, a job, a package or a task (:data:`NEAR`) touches the asset it's on, everything
in the same asset, and the tasks that share a package or a restart with any of those: just those are worked
out again, by the same function. Any other event (:data:`AFRESH`: the working days, a place, an import), or too
many at once, and the whole year is worked out afresh. When in doubt a type goes there, which costs time and
never a wrong date. Every event type is in one of the lists (``test_every_event_type_is_placed``): a new one is
decided on when it's made.

What the time series said (readings sent by a device, which aren't events) is noted while it's worked out, and
checked on every use as read_cache.py does; when it has moved, the tasks that go by use are worked out again.

Nothing here holds the graph's lock. Whatever is written while the year is being worked out is after the place
in the log it's noted at, so the next read brings it in.
"""

from __future__ import annotations

import threading
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field

from backend.maintenance import plan_year, read_cache
from backend.maintenance.core.errors import Invalid, work_management_on
from backend.maintenance.core.measurements import _is_calendar, _subject

#: The most tasks a year is worked out for at once: some ten seconds' work.
MAX_TASKS = 10_000
#: Past this many events since, or this many assets touched, it's worked out afresh.
MAX_EVENTS = 300
MAX_TOUCHED = 1_000
#: How many workspaces' years a process keeps.
KEPT = 8

#: What a change to one record can move: the dates of the asset it's on, and of what's tied to that.
NEAR = frozenset(f"{area}.{name}" for area, names in {
    "visit": "covered deferred joined put_back skipped",
    "work_order": "cancelled check closed line_marked line_taken_off opened package_lines_added package_opened "
                  "plan_changed status task_released uncancelled updated visit_set follow_up_raised",
    "action": "recorded", "reading": "added corrected voided", "meter": "read",
    "schedule": "restarted", "restart": "links_set", "service": "dates_set resumed stopped",
    "fitment": "added corrected reinstated voided found_failed", "item": "created fitted removed",
    "position": "created", "failure_report": "filed", "failure_mode": "added analysed",
    "task": "added updated retired restored credited done_for done_before_fit overdue_carried rescheduled "
            "resources_set counts_from_set rule_set season_set notice_set non_working_set usual_set",
    "package": "created updated paused resumed retired restored task_added task_removed overlap_set usual_set",
}.items() for name in names.split())
#: Of those, what can change how much something was used in the past, which reaches every item that was ever there.
USE = frozenset(t for t in NEAR if t.split(".")[0] in ("reading", "meter", "fitment", "item", "action")) - {"item.created"}
#: Those that hold others: a change made on a phone, and an issued draft of a plan.
HOLDS = frozenset(("op.applied", "plan_draft.issued"))
#: What moves no date and is on no task's row here.
NO_DATE = frozenset(f"{area}.{name}" for area, names in {
    "approval": "answered finished moved_on overtaken reminded requested withdrawn", "approval_group": "removed saved",
    "approval_rule": "removed saved", "approval_stand_in": "removed set",
    "capture": "created expired kept media_added status", "note": "appended",
    "request": "declined linked made raised reopened",
    "document": "added removed restored updated uploaded", "photo": "added linked removed unlinked updated",
    "plan": "created issued retired updated", "plan_draft": "edited opened previewed returned sent withdrawn",
    # A copy is for no task (job_copy.py); a link says what jobs have to do with each other.
    "work_order": "close_reworded copied cost entry_removed labour labour_by legal_answered line_answered linked needs_copied "
                  "part_issued part_planned part_returned part_used store_set unlinked", "order_view": "removed saved",
    "stock": "adjusted counted kept moved reorder_set used_before_count", "location": "store_set",
    "part_order": "cancelled changed placed receipt_undone received", "part_levels": "set", "consumable": "used",
    "manufacturer": "created linked merged restored retired updated", "trade": "rate_set hours_set",
    "task": "checklist_answers_set cost_set visit_cost_set", "package": "visit_cost_set", "import_profile": "removed saved",
    # What was found and why: a reading an answer gives is an event of its own.
    "action": "cause_set failure_said", "stop": "added changed removed",
    "failure_report": "action_added action_updated check_planned checked_again closed_without_check confirmed given imported "
                      "investigated linked moved no_fault_found noted noticed plan_made plan_proposed plan_withdrawn status "
                      "to_look_at unlinked updated verified",
    # The reasons behind a plan. A task they lead to is an event of its own.
    "function": "added notes_set removed restored updated working_merged",
    "functional_failure": "added linked notes_set removed restored unlinked updated",
    "standard": "added notes_set removed restored updated", "proposal": "decided made",
    "class": "costs_set downtime_set", "coordinates": "cleared set", "external_id": "set",
    "position_part": "listed removed updated", "parts": "interchangeable not_interchangeable",
}.items() for name in names.split()) | {"work_order.assigned", "work_order.priority_set"}  # read from the job itself
#: What the year is worked out afresh for: it can reach any asset, or happens too seldom to be worth telling what it
#: reaches. A type goes in NEAR or NO_DATE only once a test shows the kept year still equals a fresh one.
AFRESH = frozenset(f"{area}.{name}" for area, names in {
    # Everything at once: the days a workspace works, an import, a branch deleted.
    "workspace": "working_days_cleared working_days_set", "workspace_settings": "set", "import": "applied",
    "tree": "deleted restored", "event": "purged",
    # Where things are, and what they're built from.
    "location": "carried created design_declared restored retired updated",
    "position": "event_logged implements model_in_use_set model_linked model_rate_set model_relinked model_unlinked "
                "never_fails_set rbd_linked restored retired sample_cleared updated",
    "item": "part_set placed restored retired updated", "item_class": "assigned created restored retired updated",
    "part": "component_added component_removed component_updated created restored retired superseded supersession_cleared "
            "updated",
    "design": "applied apply_undone cleared declared meter_added meter_removed revised template_marked",
    "copy": "follow_reset", "placement": "ended reinstated", "class": "model_fitted updated",
    "interface": "added removed restored updated",
    "group": "created member_added member_removed restored retired standby_set updated",
    # How much something is used.
    "point": "added meter_replaced meter_replacement_corrected meter_replacement_undone moved restored retired updated",
    "meter": "added", "derived_point": "added", "duty": "changed", "operating_plan": "ended set",
    "condition": "applied created read removed restored retired updated", "condition_point": "added updated",
    "signal_band": "limits", "signal_channel": "added restored retired updated", "signal_settings": "set",
    # What a plan is made of.
    "failure_mode": "assigned costs_set decision_notes_merged merged moved outcomes_set placed restored retired scored updated",
    # Moved to another asset, any of these takes its tasks with it.
    "function": "moved", "functional_failure": "moved", "standard": "moved", "rcm": "deleted restored",
    "package": "non_working_set notice_set shutdown_set task_limit_accepted task_limit_reopened",
    "task": "basis_set linked moved on_replace_set restoration_set shutdown_age_set support_set trigger_set unlinked",
    # A job opened again takes back what its close fitted, read and restarted.
    "work_order": "imported moved reopened",
}.items() for name in names.split())


@dataclass
class Kept:
    """A workspace's year: ``tasks`` {id: row} and ``packages`` {id: {id, name, next, job}} as plan_year.py's (a task
    that's on no date with ``why``),
    ``at`` the place in the log it's good to, ``reads`` what it read of the time series."""

    at: int
    generation: int
    to: str
    tasks: dict[str, dict] = field(default_factory=dict)
    packages: dict[str, dict] = field(default_factory=dict)
    reads: dict = field(default_factory=dict)


_KEEPERS: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_KEEPERS_LOCK = threading.Lock()


class _Keeper:
    """One store's kept years, each worked out by one request at a time (the others wait for its answer)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.years: OrderedDict = OrderedDict()
        self.busy: dict = {}

    def one_at_a_time(self, key) -> threading.Lock:
        with self.lock:
            return self.busy.setdefault(key, threading.Lock())

    def get(self, key) -> Kept | None:
        with self.lock:
            if key in self.years:
                self.years.move_to_end(key)
            return self.years.get(key)

    def put(self, key, kept: Kept) -> None:
        with self.lock:
            self.years[key] = kept
            self.years.move_to_end(key)
            while len(self.years) > KEPT:
                gone, _ = self.years.popitem(last=False)
                self.busy.pop(gone, None)


def _keeper(store) -> _Keeper:
    with _KEEPERS_LOCK:
        return _KEEPERS.setdefault(store, _Keeper())


def year(m) -> Kept:
    """Every live task here with its days over the next twelve months, from what was kept where that still
    stands. Read it, don't change it: others read the same one."""
    key = (m.org, m.today(), m.time_zone, work_management_on(m))
    keeper = _keeper(m.s)
    with keeper.one_at_a_time(key):
        generation, at = _place(m.s)
        kept = keeper.get(key)
        if kept is not None and kept.generation == generation and kept.at <= at:
            kept = _brought_up_to_date(m, kept, at)
        else:
            kept = None
        if kept is None:
            kept = _worked_out(m, every_subject(m), at, generation)
        keeper.put(key, kept)
    read_cache.note_series_reads(kept.reads.items())
    return kept


def year_on(m, ids: set[str]) -> Kept:
    """The same for the tasks on these assets, places and items alone, worked out for them and not kept: for a
    workspace with too many tasks (:func:`too_many`)."""
    found = _worked_out(m, ids, 0, 0)
    read_cache.note_series_reads(found.reads.items())
    return found


def _place(store) -> tuple[int, int]:
    """Where the graph is: (a count that moves when it's made again from a log that isn't the same, how far it
    is in the log). On Neo4j that's the log's count of erasures (purge.py): made again from the same log, it's the
    same graph. Both are read under the lock a rebuild holds, so never one from before it and one from after."""
    token = getattr(store, "read_token", None)
    if token is not None:
        return token()
    with store._lock:
        return store._log_epoch(), store.applied()


def too_many(m) -> int:
    """How many live tasks there are, when it's more than can be added up at once; else 0."""
    if m.s.count(m.org, "Task") <= MAX_TASKS:
        return 0
    live = sum(1 for t in m.s.nodes(m.org, "Task") if not t.get("retired"))
    return live if live > MAX_TASKS else 0


def every_subject(m) -> set[str]:
    """What a task can be on: every live position, place and item, designs aside (what's built from one has
    the tasks). Refused for a workspace with too many tasks to add up at once."""
    if live := too_many(m):
        raise Invalid(f"There are {live:,} tasks here, more than the {MAX_TASKS:,} the calendar adds up: "
                      "open Orders, or the plan of one asset or place.")
    return {n["id"] for label in ("Position", "Location", "Item") for n in m.s.nodes(m.org, label)
            if not n.get("retired")} - m._design_ids()


def _worked_out(m, ids: set[str], at: int, generation: int) -> Kept:
    reads: list = []
    recorder = read_cache._SERIES_READS.set(reads)
    try:
        with m._read_in_bulk():
            found = plan_year.year_of(m, ids, most=MAX_TASKS)
    finally:
        read_cache._SERIES_READS.reset(recorder)
    why = {x["task"]["id"]: x["reason"] for x in found["not_on_dates"]}
    return Kept(at=at, generation=generation, to=found["to"], reads=dict(reads),
                tasks={tid: _row(t) | {"why": why.get(tid)} for tid, t in {**found["tasks"], **found["undated"]}.items()},
                packages={pid: {k: p[k] for k in ("id", "name", "next", "job", "people", "priority")} for pid, p in found["packages"].items()})


def _row(t: dict) -> dict:
    return {k: t.get(k) for k in ("id", "name", "position", "package_id", "next", "overdue", "trade", "job", "labour",
                                  "people", "priority", "uses", "days")}


def _brought_up_to_date(m, kept: Kept, at: int) -> Kept | None:
    """``kept`` with what has changed since worked out again; None: too much has, or it can't be told what."""
    events = m.s.events(m.org, MAX_EVENTS + 1, since=kept.at) if at > kept.at else []
    if len(events) > MAX_EVENTS:
        return None
    each = [x for e in events for x in (e["payload"].get("events") or [] if e["type"] in HOLDS else [e])]
    near = [e for e in each if e["type"] not in NO_DATE]
    if any(e["type"] not in NEAR for e in near):
        return None
    ids: set[str] | None = set()
    if near:
        ids = touched(m, near, kept)
    reads = kept.reads
    if ids is not None and reads and not read_cache._series_still(m.s, reads.items()):
        ids |= _by_use(m, kept)
        reads = {read: found for read, found in reads.items() if read_cache._series_still(m.s, [(read, found)])}
    if ids is None or len(ids) > MAX_TOUCHED:
        return None
    if not ids:
        return Kept(at=at, generation=kept.generation, to=kept.to, tasks=kept.tasks, packages=kept.packages, reads=reads)
    fresh = _worked_out(m, ids - m._design_ids(), at, kept.generation)
    return Kept(at=at, generation=kept.generation, to=kept.to, reads=reads | fresh.reads,
                tasks={tid: t for tid, t in kept.tasks.items() if t["position"]["id"] not in ids} | fresh.tasks,
                packages=kept.packages | fresh.packages)


def _ids_in(value, found: set[str]) -> set[str]:
    if isinstance(value, str):
        found.add(value)
    elif isinstance(value, dict):
        for v in value.values():
            _ids_in(v, found)
    elif isinstance(value, list):
        for v in value:
            _ids_in(v, found)
    return found


def _on(m, node: dict) -> tuple[set[str], set[str]]:
    """What a record a change named is about: (the assets and places, the packages)."""
    label = node["label"]
    if label in ("Position", "Item", "Location"):
        return {node["id"]}, set()
    if label == "WorkPackage":
        return set(), {node["id"]}
    if label == "WorkOrder":
        on = {s["id"] for s in m.s.out(m.org, node["id"], "ON")}
        for t in m.s.out(m.org, node["id"], "FOR"):
            on |= _on(m, t)[0]
        return on, {p["id"] for p in m.s.out(m.org, node["id"], "RAISED_FROM")}
    if label == "Fitment":
        return {n["id"] for n in [*m.s.out(m.org, node["id"], "AT"), *m.s.inn(m.org, node["id"], "IN")]}, set()
    if label == "Reading":
        node = m.s.out(m.org, node["id"], "OF")[0]
    subject = _subject(m.s, m.org, node)
    return ({subject["id"]} if subject else set()), set()


def touched(m, events: list[dict], kept: Kept) -> set[str] | None:
    """The assets, items and places whose tasks these events could have moved; None: too many, or a meter on a
    place, which counts for everything there."""
    named: set[str] = set()
    for e in events:
        _ids_in(e["payload"], named)
    left: set[str] = set()
    packages: set[str] = set()
    for i in named:
        node = m.s.node(m.org, i)
        if node is not None:
            on, its = _on(m, node)
            left |= on
            packages |= {_root_of(m, p) for p in its}
    past = any(e["type"] in USE for e in events)
    if past and any((m.s.node(m.org, i) or {}).get("label") == "Location" for i in left):
        return None
    members: dict[str, set[str]] = {}
    for t in kept.tasks.values():
        if t["package_id"]:
            members.setdefault(t["package_id"], set()).add(t["position"]["id"])
    index = m._package_index()
    done: set[str] = set()
    read: set[str] = set()
    while left or packages - read:
        for pid in packages - read:  # everything that shares a package, before and now
            read.add(pid)
            left |= members.get(pid, set()) | _in_package(m, pid)
        found = _whole_asset(m, left - done, MAX_TOUCHED - len(done), past)
        if found is None:
            return None
        done |= found
        left = set()
        for nid in found:
            for task in m.s.inn(m.org, nid, "ON", "Task"):
                if task["id"] in index:
                    packages.add(index[task["id"]]["root"]["id"])
    return done


def _root_of(m, package_id: str) -> str:
    node = m.s.node(m.org, package_id, "WorkPackage")
    return m._package_chain(node)[-1]["id"] if node else package_id


def _in_package(m, root_id: str) -> set[str]:
    """What a package was made on, and what its tasks are on."""
    root = m.s.node(m.org, root_id, "WorkPackage")
    out = set()
    for pkg in m._package_tree(root) if root else ():
        tasks = (m.s.node(m.org, member["task_id"], "Task") for member in pkg.get("members") or [])
        out |= {s["id"] for s in [m._package_made_on(pkg), *(t and _subject(m.s, m.org, t) for t in tasks)] if s}
    return out


def _whole_asset(m, ids: set[str], most: int, past: bool) -> set[str] | None:
    """These and everything in the same asset, the items fitted there too (with ``past``, those that ever were):
    a counter, a shutdown or an item fitted anywhere in it can move the dates of anything else in it. None: more
    than ``most``."""
    out: set[str] = set()
    queue = list(ids)
    while queue:
        node = m.s.node(m.org, queue.pop())
        if node is None or node["id"] in out:
            continue
        out.add(node["id"])
        if len(out) > most:
            return None
        if node["label"] == "Location":
            continue
        near = [n for n in [*m.s.out(m.org, node["id"], "PART_OF"), *m.s.inn(m.org, node["id"], "PART_OF")]
                if n["label"] in ("Position", "Item")]
        if node["label"] == "Item":
            queue.append(m._work_position(node) or "")
        else:
            now = m.current_fitment(node["id"])
            for fitment in m.s.inn(m.org, node["id"], "AT", "Fitment") if past else [now] if now else []:
                near += m.s.inn(m.org, fitment["id"], "IN")
        queue += [n["id"] for n in near if n["id"] not in out]
    return out


def _by_use(m, kept: Kept) -> set[str]:
    """What has a task that goes by use, or is in a package by operating hours: a reading can move its dates."""
    out = set()
    for tid, t in kept.tasks.items():
        task = m.s.node(m.org, tid, "Task") or {}
        package = t["package_id"] and m.s.node(m.org, t["package_id"], "WorkPackage")
        if any(u and not _is_calendar(u) for u in (task.get("unit"), task.get("also_unit"), (package or {}).get("unit"))):
            out.add(t["position"]["id"])
    return out
