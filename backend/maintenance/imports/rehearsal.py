"""A whole sheet, tried first and then recorded as one event.

Thousands of rows are put through the app's own methods, with all their rules, on a throwaway
in-memory copy of the workspace. A dry run stops there. For real, the events the rows came
to are appended to the log as ONE event, ``import.applied``, holding them in order: so a sheet
goes in whole or not at all, whatever happens on the way, and takes one write instead of
twenty thousand. (``op.applied`` does the same for one change sent by a device: sync.py.)

    import.applied {id, kind, profile, rows, on, counts, events: [{type, payload}, ...]}

Its projector projects the events inside it, each by its own projector, and keeps an Import
node saying what came in. ``external_id.set {id, external_id, on}`` puts another system's id
on something already here, found by its path or its serial number.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from backend.maintenance.core.errors import Invalid
from backend.maintenance.service import Maintenance
from backend.maintenance.store import RehearsalStore, new_id, scratch_copy

#: The most one import may come to (a document in the shared log holds 16 MB).
MAX_BYTES = 13_000_000


class Rehearsal(Maintenance):
    """The workspace on a throwaway copy: a change is checked by the same methods and
    projected, and its events kept (``events``) rather than logged. What a method answers
    with after a change (a page's worth of reading) isn't worked out: nobody reads it."""

    def __init__(self, m: Maintenance):
        super().__init__(scratch_copy(m.s, m.org, RehearsalStore), m.org, m.actor, limited=m.limited,
                         time_zone=m.time_zone, as_of=m.as_of)
        self.free_caps, self.cmms = m.free_caps, m.cmms
        self.people = m.people.for_a_copy() if m.people else None
        self._checked = True  # counted once, on the workspace itself
        self.events: list[dict] = []
        # What the next event of a type also carries ({type: {field: value}}): an external id.
        self._also: dict[str, dict] = {}
        self._reading_tasks = False

    def _emit(self, type: str, payload: dict) -> None:
        also = self._also.pop(type, None)
        payload = {**payload, **also} if also else payload
        self._memo = {k: v for k, v in self._memo.items() if k == "design_ids"}  # an import makes no designs
        self.s.project(self.org, type, payload)
        self.events.append({"type": type, "payload": payload})

    def also(self, type: str, **fields) -> None:
        fields = {k: v for k, v in fields.items() if v}
        if fields:
            self._also[type] = fields

    def attempt(self, fn: Callable[[], None]) -> None:
        """Run ``fn``: with anything raised, what it wrote is undone."""
        kept = len(self.events)
        try:
            with self.s.step():
                fn()
        except BaseException:
            del self.events[kept:]
            self._also.clear()
            raise

    # What the methods answer with, left at the node itself.
    def position(self, id: str) -> dict:
        return self._get(id, "Position")

    def item(self, id: str) -> dict:
        return self._get(id, "Item")

    def part(self, part_id: str) -> dict:
        return self._get(part_id, "Part")

    def _check_part_number(self, number: str) -> None:
        """A parts sheet has looked for it already (parts.py), without reading every part for each."""

    def _task_view(self, task: dict) -> dict:
        return super()._task_view(task) if self._reading_tasks else task

    def _overdue_before_packaging(self, task_ids) -> dict[str, dict]:
        self._reading_tasks = True
        try:
            return super()._overdue_before_packaging(task_ids)
        finally:
            self._reading_tasks = False

    def scheduled_due(self, task_id: str) -> str | None:
        """When a task falls due on its own schedule."""
        return super()._task_view(self._get(task_id, "Task"))["scheduled_due"]

    def next_due(self, task_id: str) -> str | None:
        """When a task is due, on its own schedule or its package's visits."""
        return super()._task_view(self._get(task_id, "Task"))["next_due"]

    def package(self, package_id: str) -> dict:
        return self._get(package_id, "WorkPackage")

    def work_order(self, id: str) -> dict:
        return self._get(id, "WorkOrder")

    def position_parts(self, position_id: str) -> dict:
        return {}


def record(m: Maintenance, kind: str, rows: int, rehearse: Callable[[Rehearsal], dict], dry_run: bool,
           profile: str | None = None, number: Callable[[Maintenance, list[dict]], None] | None = None) -> dict:
    """Rehearse a sheet and, unless it's a dry run, record it. ``rehearse`` puts the rows on
    the copy and answers with the report; ``number`` fills in what only the workspace can
    give (numbers from its counters) just before the event is written.

    The rehearsal runs without holding the workspace. If something else changed it meanwhile,
    the sheet is rehearsed again, the last time with the workspace held still."""
    def go() -> tuple[Rehearsal, dict]:
        copy = Rehearsal(m)
        return copy, rehearse(copy)

    if dry_run:
        return {**go()[1], "dry_run": True}
    seen = m.s.event_count(m.org)
    copy, report = go()
    with m.s.exclusive():
        if m.s.event_count(m.org) != seen:
            copy, report = go()
        report = {**report, "dry_run": False}
        if not copy.events:
            return report
        events = copy.events
        if number is not None:
            number(m, events)
        import_id = new_id()
        payload = {"id": import_id, "kind": kind, "profile": profile, "rows": rows, "on": m.today(),
                   "counts": {k: v for k, v in report.items() if isinstance(v, int) and not isinstance(v, bool)},
                   "events": events}
        size = len(json.dumps(payload))
        if size > MAX_BYTES:
            raise Invalid(f"This sheet comes to {size / 1e6:.0f} MB of records, and one import can hold "
                          f"{MAX_BYTES / 1e6:.0f} MB. Nothing was written: split it into {size // MAX_BYTES + 1} "
                          "files and import them one after the other.")
        m._emit("import.applied", payload)
    return {**report, "import_id": import_id}
