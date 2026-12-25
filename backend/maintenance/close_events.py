"""What closing a job wrote, read back from the log: what a close can be put right from (close_corrections.py).

A close is many events: items taken off and fitted, actions, readings, parts, the job itself, and whatever it
restarts. None of them says what was there before. The log does: the workspace is replayed on a throwaway graph up
to the close, then on to today: each record and link the close's own events write is noted as it was and as it became,
and so is every later event that wrote over one of them. Those whose mark is still there are what stands in the way:
a later close that has been undone since left none.

A close says which events are its own (``close_id``, from Dec 2026). In one from before that they're the events of a
close around the job's own ``work_order.closed``, by the same account and each within two seconds of the next, that
name the job or what it recorded. When one of them could be anybody's, nothing is guessed: :attr:`CloseRead.unsure`. Either way, what
was said later of the close itself is part of it: what failed, a reading taken at it put right, a visit it covered,
who inspected it and with what result.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Iterator

from backend.maintenance.core.errors import Invalid
from backend.maintenance.plans import _LogUpTo
from backend.maintenance.store import GraphStore, new_id

#: Events replayed at most: about ten seconds' work.
MAX_REPLAY = 100_000
#: Events read from the log at a time.
BATCH = 5_000
#: The longest wait between two events of a close from before ``close_id``: less than anybody takes to do two things.
SECONDS = 2
#: What a close writes that names the job, or something it recorded on it.
OWN = frozenset({
    "item.created", "item.removed", "item.fitted", "action.recorded", "action.cause_set", "fitment.found_failed",
    "failure_mode.added", "stock.adjusted", "stock.used_before_count", "work_order.part_used", "work_order.part_issued",
    "work_order.task_released", "reading.added", "task.credited", "schedule.restarted", "visit.covered",
    "work_order.opened", "work_order.visit_set", "visit.joined", "work_order.legal_answered"})
#: What it writes that names only a task, a position or another job.
BESIDE = frozenset({"task.counts_from_set", "task.done_for", "task.done_before_fit", "work_order.cancelled",
                    "work_order.line_taken_off", "note.appended"})
#: What raises a job.
RAISED = frozenset({"work_order.opened", "work_order.package_opened"})

Link = tuple[str, str, str]


@dataclass
class Since:
    """A later event that wrote over something the close did."""
    event: dict
    id: str
    label: str
    fields: tuple[str, ...]  # of the record; for a link, its type
    link: Link | None = None
    again: bool = False  # it says a task was done, on a day that left what the close wrote as it was


@dataclass
class CloseRead:
    """One close, as the log has it."""
    closed: dict  # the job's work_order.closed event
    events: list[dict]  # all of the close's, oldest first
    unsure: bool = False  # something else was recorded beside it, and it can't say what was part of it
    made: dict[str, str] = field(default_factory=dict)  # id -> label, of each record the close made
    was: dict[str, dict] = field(default_factory=dict)  # id -> each record it changed, as it was
    changed: dict[str, set[str]] = field(default_factory=dict)  # id -> the fields of it the close changed
    linked: set[Link] = field(default_factory=set)  # links it made
    unlinked: dict[Link, dict] = field(default_factory=dict)  # links it took away
    since: list[Since] = field(default_factory=list)
    later: dict[str, set[str]] = field(default_factory=dict)  # jobs raised since its first close -> the kinds of event on each
    closers: dict[str, str] = field(default_factory=dict)  # close_id -> its job, of the closes since
    reread: dict[str, str] = field(default_factory=dict)  # point -> the first day its readings changed since

    def of(self, type: str) -> list[dict]:
        """The payloads of the close's events of one type."""
        return [e["payload"] for e in self.events if e["type"] == type]

    def made_as(self, label: str) -> list[str]:
        return [id for id, kind in self.made.items() if kind == label]


class _Watched(GraphStore):
    """A throwaway graph that notes what the events of a close write, and what's written over it."""

    def watch(self, read: CloseRead) -> None:
        self.read = read
        self.at: dict | None = None  # the event being projected, once the close has begun
        self.own = False
        self._were: dict[str, dict | None] = {}
        self._linked: dict[Link, dict | None] = {}
        self._left: dict[str, dict] = {}  # each record the close wrote, as it left it
        self._left_links: dict[Link, dict | None] = {}

    def put_node(self, org: str, id: str, label: str, props: dict) -> None:
        read = self.read
        if self.at is not None and self.own:
            before = self.node(org, id)
            was = self._were.setdefault(id, before)
            left = self._left.setdefault(id, dict(props))
            left.update({k: props.get(k) for k in {*props, *(before or {})} if props.get(k) != (before or {}).get(k)})
            if was is None:
                read.made[id] = label
            else:
                fields = {k for k in {*props, *was} - {"id", "label"} if props.get(k) != was.get(k)}
                if fields or id in read.changed:
                    read.was[id] = was
                    read.changed[id] = read.changed.get(id, set()) | fields
        elif self.at is not None and (id in read.made or id in read.changed):
            before = self.node(org, id) or {}
            wrote = {k for k in {*props, *before} - {"id", "label"} if props.get(k) != before.get(k)}
            wrote &= read.changed.get(id, wrote)
            if wrote:
                read.since.append(Since(self.at, id, label, tuple(sorted(wrote))))
        super().put_node(org, id, label, props)

    def put_edge(self, org: str, type: str, src: str, dst: str, props: dict | None = None, id: str | None = None) -> None:
        self._link(org, (type, src, dst), props or {})
        super().put_edge(org, type, src, dst, props, id)

    def delete_edge(self, org: str, type: str, src: str, dst: str) -> None:
        self._link(org, (type, src, dst), None)
        super().delete_edge(org, type, src, dst)

    def _link(self, org: str, link: Link, now: dict | None) -> None:
        read = self.read
        if self.at is None:
            return
        if self.own:
            was = self._linked.setdefault(link, self.edge(org, *link))
            self._left_links[link] = now
            read.linked.discard(link)
            read.unlinked.pop(link, None)
            if was is None and now is not None:
                read.linked.add(link)
            elif was is not None and now is None:
                read.unlinked[link] = was
        elif (link in read.linked or link in read.unlinked or link[1] in read.made or link[2] in read.made) \
                and self.edge(org, *link) != now:
            at = link[1] if link[1] in read.made else link[2]
            read.since.append(Since(self.at, at, read.made.get(at, ""), (link[0],), link))

    def done_too(self, org: str, e: dict) -> None:
        """A later event that says a task was done on that day or before it writes nothing on it, and counts as much:
        without this close, the task was last done then."""
        p, type = e["payload"], e["type"]
        tasks = self.out(org, p["id"], "FOR") if type == "work_order.closed" else self.inn(org, p["position_id"], "ON") \
            if type == "item.fitted" else [self.node(org, p["id"])] if type == "task.credited" else []
        said = {x.id for x in self.read.since if x.event is e}
        self.read.since += [Since(e, t["id"], "Task", (), again=True) for t in tasks
                            if t and "last_done" in self.read.changed.get(t["id"], ()) and t["id"] not in said]

    def still_there(self, org: str, x: Since) -> bool:
        """Whether what a later event wrote is still there, now that every event has been projected."""
        if x.link:
            return self.edge(org, *x.link) != self._left_links.get(x.link)
        if x.again:
            return True
        now, left = self.node(org, x.id) or {}, self._left[x.id]
        return any(now.get(k) != left.get(k) for k in x.fields)


class CloseEventOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`: the events of one close."""

    if TYPE_CHECKING:
        def __getattr__(self, name: str) -> Any: ...  # the rest of Maintenance

    #: Said on every event written while it's set.
    _event_tag: dict | None = None

    @contextmanager
    def _as_one_close(self) -> Iterator[None]:
        """Every event written in here is part of one close, and says so."""
        held = self._event_tag
        self._event_tag = {**(held or {}), "close_id": new_id()}
        try:
            yield
        finally:
            self._event_tag = held

    def _whole_log(self) -> list[dict]:
        """The workspace's events, oldest first: a phone's change as the events inside it, then itself, empty."""
        store = self.s
        if getattr(store, "scratch", False):  # a copy has only what was written on it, and nothing may have been
            store = getattr(store, "past", store)
            if self.s.event_count(self.org) or store is self.s:
                raise Invalid("Put a close right on its own, not with other changes.")
        if store.event_count(self.org) > MAX_REPLAY:
            raise Invalid("There's too much history here to work out what this close changed. Add a note to the job "
                          "saying what was wrong with it.")
        out, sent, since = [], set(), 0
        while batch := store.events(self.org, BATCH, since=since):
            since = batch[-1]["seq"]
            for e in batch:
                p = e["payload"]
                if e["type"] == "op.applied":
                    if p["op_id"] in sent:
                        continue  # the same change sent twice: the first counts
                    sent.add(p["op_id"])
                    out += [{**e, "type": i["type"], "payload": i["payload"]} for i in p["events"]]
                    e = {**e, "payload": {**p, "events": []}}
                out.append(e)
        return out

    def close_read(self, job: dict) -> CloseRead:
        """What a closed job's last close wrote, and what has written over it since."""
        log = self._whole_log()
        at = max((i for i, e in enumerate(log) if e["type"] == "work_order.closed" and e["payload"]["id"] == job["id"]),
                 default=None)
        if at is None:
            raise Invalid("This job was closed as part of a bigger change, so its close can't be put right on its own. "
                          "Add a note to the job saying what was wrong with it.")
        written, unsure = _written(log, at, job, {t["id"] for t in self.s.out(self.org, job["id"], "FOR")})
        own = _with_what_was_said(log, at, job["id"], written)
        read = CloseRead(closed=log[at], events=[log[i] for i in sorted(own)], unsure=unsure)
        first, last = min(written), max(written)
        for e in log[min(i for i, x in enumerate(log) if x["type"] == "work_order.closed" and x["payload"]["id"] == job["id"]):first]:
            _note_raised(read, e)  # a close that was put right before may have left some
        replayed = log[:first]
        s = _Watched(":memory:", self.s._projectors, log=_LogUpTo(self.org, replayed), series=self.s.series,
                     snapshots=self.s.snapshots, version=getattr(self.s, "version", 1))
        s.watch(read)
        s.sync()
        for i in range(first, len(log)):
            replayed.append(log[i])
            s.at, s.own = log[i], i in own
            s.sync()
            if i > last:
                s.done_too(self.org, log[i])
                _note_later(read, log[i])
        read.since = [x for x in read.since if s.still_there(self.org, x)]
        return read


def _note_raised(read: CloseRead, e: dict) -> None:
    """A job raised since the job was first closed, and what has happened to it."""
    p = e["payload"]
    if e["type"] in RAISED:
        read.later[p["id"]] = set()
    elif p.get("id") in read.later or p.get("work_order_id") in read.later:
        read.later[p["id"] if p.get("id") in read.later else p["work_order_id"]].add(e["type"])


def _note_later(read: CloseRead, e: dict) -> None:
    """What has come since the close: jobs raised, the closes of others, readings changed."""
    p, type = e["payload"], e["type"]
    _note_raised(read, e)
    if type == "work_order.closed" and p.get("close_id"):
        read.closers[p["close_id"]] = p["id"]
    if type == "work_order.reopened":  # what its close said was done again wasn't
        read.since = [x for x in read.since if not (x.again and p["id"] in (
            x.event["payload"].get("id"), read.closers.get(x.event["payload"].get("close_id") or ""),
            job_that_caused(x.event)))]
    if type == "reading.added":
        point = p.get("point_id") or p.get("meter_id")
        read.reread[point] = min(p["on"], read.reread.get(point) or p["on"])


def _written(log: list[dict], at: int, job: dict, tasks: set[str]) -> tuple[set[int], bool]:
    """The places in the log of what was written as the job was closed (its ``work_order.closed`` is at ``at``),
    and whether there's an event beside them that may be part of it or may not."""
    tag = log[at]["payload"].get("close_id")
    if tag:
        return {i for i, e in enumerate(log) if e["payload"].get("close_id") == tag}, False
    return _untagged(log, at, job, tasks)


def job_that_caused(e: dict) -> str | None:
    """The job a restart, or a task counted as done, says it came from."""
    cause = e["payload"].get("cause")  # on an action, why the thing failed, in a word
    return cause.get("work_order_id") if isinstance(cause, dict) else None


def _with_what_was_said(log: list[dict], at: int, job: str, written: set[int]) -> set[int]:
    """Those, and the later events about the close itself."""
    own = set(written)
    ids = {log[i]["payload"].get("id") for i in own if log[i]["type"] in ("action.recorded", "reading.added")}
    for i in range(at + 1, len(log)):
        if i not in own and _said_of_it(log[i], job, ids):
            own.add(i)
            ids.add(log[i]["payload"].get("new_id"))
    return own


def _said_of_it(e: dict, job: str, ids: set) -> bool:
    """Whether a later event is about the close itself, not something that came after it."""
    p = e["payload"]
    if e["type"] == "action.failure_said":
        return p["work_order_id"] == job
    if e["type"] == "work_order.legal_answered":
        return p["id"] == job
    if e["type"] in ("reading.corrected", "reading.voided", "action.cause_set"):
        return p["id"] in ids
    if e["type"] == "visit.covered":
        return p["covered_by"].get("work_order_id") == job
    return e["type"] == "schedule.restarted" and job_that_caused(e) == job


def _untagged(log: list[dict], at: int, job: dict, tasks: set[str]) -> tuple[set[int], bool]:
    """A close from before ``close_id``: what was written with it, by the same account, that's to do with the job."""
    closed, near = log[at], []
    for step in (-1, 1):
        i, last = at + step, closed
        while 0 <= i < len(log) and abs(_seconds(log[i], last)) <= SECONDS:
            if log[i].get("actor") == closed.get("actor"):
                if log[i]["type"] == "work_order.closed" or log[i]["type"] not in OWN | BESIDE:
                    break
                near.append(i)
                last = log[i]
            i += step
    near.sort()
    written = {i: log[i]["payload"] for i in near}
    actions = {i: p for i, p in written.items() if log[i]["type"] == "action.recorded" and p["work_order_id"] == job["id"]}
    ends, starts = ({a[k] for a in actions.values() if a.get(k)} for k in ("ends", "starts"))
    fitted = {i: p for i, p in written.items() if log[i]["type"] == "item.fitted" and p["fitment_id"] in starts}
    removed = {i for i, p in written.items() if log[i]["type"] == "item.removed" and p["fitment_id"] in ends}
    made = {j for i, p in fitted.items() if (j := _made_for(log, i, p)) is not None}
    ids = {job["id"], *ends, *starts, *(a["id"] for a in actions.values())}
    tasks = tasks | {p["id"] for i, p in written.items() if log[i]["type"] == "task.credited"} \
        | {p["task_id"] for i, p in written.items() if log[i]["type"] == "work_order.task_released"}
    own = {at, *actions, *fitted, *removed, *made}
    # Something it did was written too far from it to be told apart: an action, or what one took off or fitted.
    unsure = len(removed) < len(ends) or len(fitted) < len(starts) or _acted_before(log, at, job["id"]) != set(actions)
    for i, p in written.items():
        type = log[i]["type"]
        if i in own or type in RAISED | {"failure_mode.added", "item.created", "item.fitted", "item.removed"}:
            unsure |= i not in own and type in ("item.fitted", "item.removed")
            continue  # raised or named beside it: it stays
        if type in ("work_order.part_used", "work_order.part_issued") and i < min(actions, default=at):
            continue  # put on the job by hand before it was closed: a close uses parts only in an action
        if type == "task.counts_from_set" and p.get("counts_from"):
            continue  # to the plan's dates: a close only ever changes it the other way
        about = {p.get("id"), p.get("work_order_id"), p.get("fitment_id"), p.get("action_id"),
                 job_that_caused(log[i]), (p.get("covered_by") or {}).get("work_order_id")}
        if about & (ids | (tasks if type.startswith("task.") else set())) or (
                type == "task.done_before_fit" and fitted) or (
                type in BESIDE and f"job {job['number']}, " in (p.get("reason") or p.get("text") or "")):
            own.add(i)
        else:
            unsure = True
    return own, unsure


def _made_for(log: list[dict], at: int, fitted: dict) -> int | None:
    """Where the item a close fitted was made, when that's just before: a new one. None: it was there already."""
    i = at - 1
    while i >= 0 and log[i]["type"] == "task.done_before_fit":
        i -= 1
    return i if i >= 0 and log[i]["type"] == "item.created" and log[i]["payload"]["id"] == fitted["item_id"] else None


def _acted_before(log: list[dict], at: int, job: str) -> set[int]:
    """The job's actions written up to its close, since it was last open again."""
    found: set[int] = set()
    for i, e in enumerate(log[:at]):
        if e["type"] == "action.recorded" and e["payload"]["work_order_id"] == job:
            found.add(i)
        elif e["type"] == "work_order.reopened" and e["payload"]["id"] == job:
            found.clear()
    return found


def _seconds(e: dict, other: dict) -> float:
    return (datetime.fromisoformat(e["at"]) - datetime.fromisoformat(other["at"])).total_seconds()
