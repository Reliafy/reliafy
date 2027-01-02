"""When the item is replaced: restart the task's schedule, or keep it (forecast plan step 5, Nov 2026;
forecast-rules 1.8).

Each task has one setting, ``on_replace``:

* **restart**: a new item fitted at the task's position, or at a position above it, restarts the
  schedule from the day it was fitted. The default for a task on its own (by the item's hours or age).
* **keep**: the schedule runs on regardless. The default for a calendar-rule task (the first
  Tuesday), for one that counts from the plan's dates (plan_dates.py) and for a task done in a package
  (the package's visits set its dates).

Where it matters:

* **Next due** (exact, no statistics): a restart task counts its interval from the later of when it
  was last done and when the item there was fitted; a scheduled replacement never done counts from
  when the item there now was fitted, even before the task was made.
* **A task that replaces the part**: restart is age replacement (a failure restarts the clock, so
  the planned replacements are a chance); keep is block replacement (planned on fixed dates). Both
  worked out by RePyability (``NonRepairable.cost_by_window(resets=...)``).
* **A task that doesn't replace the part** (servicing): each replacement drops the part-used
  interval, about half a task. The forecast shows the scheduled count with a note on how much
  smaller it may be: about interval ÷ (2 × the mean life).

New events (older logs replay unchanged; no projection changes shape):

* ``task.on_replace_set {id, on_replace}``: restart, keep, or None (back to the default);
* ``task.done_before_fit {id, fit_on, last_done, last_done_reading}``: emitted just before an item is
  fitted, for each task there it renews (item.fitted counts them from the fitting, as it always has),
  so a keep task can count from its last real doing. A fitting logged before this event existed falls
  back to the task's latest closed work order.

A last done somebody gave (``task.updated``) is a doing, on the day an item was fitted too: a part last
changed on 8 April went in that day (``last_done_given``). In a package, a scheduled replacement's own
limit counts from the item there now, as it does on its own.

A task in a work package set to restart is restarted by its own event as the item is fitted, and
its package then leaves it off the visits that come too soon (restart_links.py, restart_visits.py,
Dec 2026).

The projectors read only the payload and write through the store.
"""

from __future__ import annotations

from backend.maintenance.core.measurements import _subject
from backend.maintenance.store import GraphStore

VALUES = ("restart", "keep")
WORDS = {"restart": "Restart the schedule", "keep": "Keep the schedule"}
#: Below this share of tasks lost to restarts, the scheduled count is shown with a note (forecast-rules 1.8).
NOTE_BELOW = 0.05


def _task_on_replace_set(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"on_replace": p.get("on_replace")})


def _task_done_before_fit(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"done_before_fit": {"fit_on": p["fit_on"], "last_done": p.get("last_done"),
                                                    "last_done_reading": p.get("last_done_reading")}})


PROJECTORS = {"task.on_replace_set": _task_on_replace_set, "task.done_before_fit": _task_done_before_fit}


def shortfall(interval_in_life_unit: float, mean_life: float | None) -> float | None:
    """The share of a servicing task's doings lost to the part's replacements (each drops half an
    interval on average): interval ÷ (2 × the mean life), or None."""
    if not mean_life or mean_life <= 0 or interval_in_life_unit is None:
        return None
    return float(interval_in_life_unit) / (2.0 * float(mean_life))


class RestartOps:
    """The setting and what it does to Next due (methods added to ``Maintenance``)."""

    def task_on_replace(self, task: dict) -> dict:
        """{value (in force), set (as typed, or None), default, words, why}."""
        packaged = task["id"] in self._package_index()
        planned = task.get("counts_from") == "plan"
        default = "keep" if task.get("rule") or packaged or planned else "restart"
        why = ("in a package: its visits set the dates" if packaged else
               "a calendar pattern: it keeps its dates" if task.get("rule") else
               "it counts from the plan's dates, and keeps them" if planned else
               "a task on its own: it counts from the item fitted")
        value = task.get("on_replace") or default
        return {"value": value, "set": task.get("on_replace"), "default": default, "words": WORDS[value],
                "why": why}

    def set_task_on_replace(self, task_id: str, on_replace) -> dict:
        """When the item is replaced: restart the schedule, keep it, or None (the default)."""
        from backend.maintenance import service as sv

        task = self._get(task_id, "Task")
        if task.get("retired"):
            raise sv.Invalid("That task has been retired.")
        value = on_replace or None
        if value is not None and value not in VALUES:
            raise sv.Invalid("When the item is replaced, the task's schedule restarts (restart) or keeps going "
                             "(keep); null: the default.")
        if value != task.get("on_replace"):
            self._emit("task.on_replace_set", {"id": task["id"], "on_replace": value})
        return self._task_view(self._get(task["id"], "Task"))

    def restart_from(self, task: dict) -> str | None:
        """The day the item at the task's position (or a position above it) was fitted, when the task
        restarts on a replacement; None otherwise."""
        from backend.maintenance import service as sv

        if self.task_on_replace(task)["value"] != "restart":
            return None
        subject = sv._subject(self.s, self.org, task)
        if subject is None or subject.get("label") != "Position":
            return None
        # A fitting at the task's own position renews it as it happens (the projection, item.fitted);
        # one at a position above it, after the task was made, restarts it here.
        days = []
        for pid in self._ancestor_ids(subject["id"]):
            fit = self.current_fitment(pid)
            if fit and fit.get("from") and not fit.get("past_work") and str(fit["from"])[:10] >= (task.get("start") or ""):
                days.append(str(fit["from"])[:10])
        if self._replaces_by_age(task):
            # Never done: a scheduled replacement counts from when the item here now was fitted, even
            # before the task was made, as its age is what the interval is about (MGR-J03: a seal
            # fitted 8 Sep with a 228-day task added 12 Dec counted from 12 Dec, 28 Jul 2027 for
            # 24 Apr 2027).
            fit = self.current_fitment(subject["id"])
            if fit and fit.get("from"):
                days.append(str(fit["from"])[:10])
        return max(days) if days else None

    def _replaces_by_age(self, task: dict) -> bool:
        """A scheduled replacement (outcome fixed_interval, not servicing work by its name) with no
        record of being done and no date set for it to fall due."""
        return (self._replaces_the_part(task) and not task.get("last_done")
                and task.get("last_done_reading") is None and not task.get("first_due"))

    @staticmethod
    def _replaces_the_part(task: dict) -> bool:
        """A scheduled replacement: outcome fixed_interval, and not servicing work by its name."""
        from backend.maintenance import restoration

        return (task.get("outcome") == "fixed_interval"
                and (task.get("restoration") or {}).get("kind", "as_new") == "as_new"
                and restoration.default_for(task) is None)

    def _fitting_does_it(self, task: dict) -> bool:
        """A scheduled replacement in a package: the visits set its dates, and its own limit is the age of the part
        there now, so fitting one is a doing of it, whoever fitted it. Set to keep its schedule, it isn't."""
        return not task.get("on_replace") and task["id"] in self._package_index() and self._replaces_the_part(task)

    def note_done_before_fit(self, position_id: str, day: str) -> None:
        """Before an item is fitted at ``position_id`` on ``day``: each task there it will renew keeps
        its last real doing (task.done_before_fit)."""
        for task in self._tasks_on(position_id):
            if task.get("last_done") and task["last_done"] >= day:
                continue
            self._emit("task.done_before_fit", {"id": task["id"], "fit_on": day, "last_done": task.get("last_done"),
                                                "last_done_reading": task.get("last_done_reading")})

    def _renewed_by_fit(self, task: dict) -> bool:
        """Its last done is a fitting at its own position (item.fitted renews them), not a real doing: no work
        order did it that day (one that fits the new item and does its tasks does both), and nobody gave that
        day as when it was last done (a part changed that day was fitted that day)."""
        from backend.maintenance import service as sv

        done = task.get("last_done")
        if not done or done == task.get("last_done_given") or self._done_on_a_job(task, done):
            return False
        if (task.get("done_before_fit") or {}).get("fit_on") == done:
            return True
        subject = sv._subject(self.s, self.org, task)
        if subject is None or subject.get("label") != "Position":
            return False
        return any(str(f.get("from"))[:10] == done for f in self._fitments_at(subject["id"]) if not f.get("voided"))

    def _done_on_a_job(self, task: dict, day: str) -> bool:
        """Whether a work order that did it was closed on ``day``, one raised for it or for other work."""
        return any(x.get("on") == day for x in task.get("credits") or []) or any(
            w.get("label") == "WorkOrder" and w.get("status") == "closed" and w.get("closed") == day
            for w in self.s.inn(self.org, task["id"], "FOR"))

    def _last_real_doing(self, task: dict) -> tuple[str | None, float | None]:
        """When it was last really done, before the fitting that renewed it: from task.done_before_fit,
        else (a fitting logged before that event) its latest closed work order on or before then."""
        before = task.get("done_before_fit") or {}
        if before.get("fit_on") == task.get("last_done"):
            return before.get("last_done"), before.get("last_done_reading")
        closed = [w.get("closed") for w in self.s.inn(self.org, task["id"], "FOR")
                  if w.get("label") == "WorkOrder" and w.get("status") == "closed" and w.get("closed")
                  and w["closed"] <= task["last_done"]]
        return (max(closed) if closed else None), None

    def last_doing(self, task: dict) -> dict:
        """``{last_done, last_done_reading}`` as shown: the day and the reading it was last done at. A new item
        fitted isn't a doing of a task that keeps its schedule, so there it's the doing before the fitting (one
        that restarts counts from the fitting, and says so)."""
        if task.get("last_done") and self.task_on_replace(task)["value"] == "keep" and self._renewed_by_fit(task) \
                and not self._fitting_does_it(task):
            done, reading = self._last_real_doing(task)
            return {"last_done": done, "last_done_reading": reading}
        return {k: task.get(k) for k in ("last_done", "last_done_reading")}

    def restarted(self, task: dict) -> dict:
        """The task as its schedule counts it: as its doings and fittings have it (``_counted``), or from a
        later restart by a job or by hand (restart_links.py), with the visits skipped or put off since
        (visit_moves.py), and on the plan's dates when it counts from those (plan_dates.py)."""
        if "plan_from" in task:
            return task  # counted already
        return self.on_plan(task, self.with_visits(task, self._from_restart(task, self._counted(task))))

    def _counted(self, task: dict) -> dict:
        """The task as its doings and fittings count it: a restart task with an item fitted since it was last done
        (here or above) counts from the fitting (its last done reading then read from the counter at that
        day); a keep task renewed by a fitting counts from its last real doing, unless the fitting is one
        (_fitting_does_it): then from the fitting, a part there before the task was made too."""
        if self.task_on_replace(task)["value"] == "keep":
            if self._fitting_does_it(task):
                fit = self._replaces_by_age(task) and self.current_fitment(_subject(self.s, self.org, task)["id"])
                if fit and fit.get("from"):
                    return {**task, "last_done": str(fit["from"])[:10], "last_done_reading": None}
                return task
            if self._renewed_by_fit(task):
                done, reading = self._last_real_doing(task)
                return {**task, "last_done": done, "last_done_reading": reading, "kept_from": done}
            return task
        day = self.restart_from(task)
        if day and self._replaces_by_age(task):
            return {**task, "last_done": day, "last_done_reading": None, "restarted_on": day}
        if not day or day <= (task.get("last_done") or task.get("start") or ""):
            # Renewed by a fitting at its own position already (item.fitted does that): say so.
            return {**task, "restarted_on": task["last_done"]} if self._renewed_by_fit(task) else task
        return {**task, "last_done": day, "last_done_reading": None, "restarted_on": day}
