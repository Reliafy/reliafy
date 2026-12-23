"""Maintenance: a failure mode's tasks, and moving RCM to another position."""

from __future__ import annotations

from backend.maintenance import decision_timing, plan_dates, rcm_decisions, restoration as _restoration
from backend.maintenance.rcm_decisions import norm_unit as _norm_unit
from backend.maintenance.store import new_id
from backend.maintenance.core.dates_costs import _norm_text, _same_text, _unit
from backend.maintenance.core.errors import Invalid
from backend.maintenance.core.helpers import _interval, _notes_text, _text, merged_notes, mode_notes, shortened
from backend.maintenance.core.limits import LONG_TEXT, MAX_TASKS
from backend.maintenance.core.measurements import _subject
from backend.maintenance.core.terms import OPEN_STATUSES, SCHEDULED_OUTCOMES


class RcmTaskOps:
    """Mixed into :class:`~backend.maintenance.service.Maintenance`:
    a failure mode's tasks, and moving RCM to another position."""

    # ---- a failure mode's tasks ------------------------------------------------------
    # A failure mode may have several live tasks (a combination: an inspection that
    # catches the slow failures and a replacement at a hard life), and one task may
    # serve several failure modes (one shop water test for five chemistry modes).
    # The first of a mode's tasks is the decision's own: the one its decision made or
    # adopted (task_id on the mode), else the oldest-looking one. The task owns its
    # interval: a decision changes a task's interval only while that task serves this
    # mode alone.

    def _mode_tasks(self, mode_id: str, fm: dict | None = None) -> list[dict]:
        """A failure mode's live tasks, the decision's own first."""
        tasks = [t for t in self.s.inn(self.org, mode_id, "MITIGATES") if t["label"] == "Task" and not t.get("retired")]
        return self._order_tasks(fm or self.s.node(self.org, mode_id) or {}, tasks)

    @staticmethod
    def _order_tasks(fm: dict, tasks: list[dict]) -> list[dict]:
        own = fm.get("task_id")
        return sorted(tasks, key=lambda t: (t["id"] != own, t.get("outcome") != fm.get("outcome"),
                                            str(t.get("start") or ""), str(t.get("name") or "").lower(), t["id"]))

    def _mode_task(self, mode_id: str) -> dict | None:
        """The decision's own task (the first of the mode's), or None."""
        tasks = self._mode_tasks(mode_id)
        return tasks[0] if tasks else None

    def _task_modes(self, task_id: str) -> list[dict]:
        """The live failure modes a task prevents."""
        return [m for m in self.s.out(self.org, task_id, "MITIGATES")
                if m["label"] == "FailureMode" and not m.get("retired") and not m.get("merged_into")]

    def _shared_with(self, task_id: str, mode_id: str) -> int:
        """How many other live failure modes a task serves."""
        return sum(1 for m in self._task_modes(task_id) if m["id"] != mode_id)

    def _task_can_serve(self, task: dict, position: dict) -> dict:
        """The position a task is on, when that task may serve a failure mode on
        ``position``: a position's task serves modes on its own position and on
        the positions inside it (a round at the pool covers the chlorinator's
        modes), never the other way. Raises otherwise."""
        subject = _subject(self.s, self.org, task)
        if subject is None or subject["label"] != "Position":
            raise Invalid("Failure modes are on positions: only a position's task can prevent one.")
        if subject["id"] != position["id"] and subject["id"] not in self._ancestor_ids(position["id"]):
            raise Invalid(f"{task['name']} is on {subject['name']}: it can prevent a failure mode on "
                          f"{subject['name']} or on a position inside it, not on {position['name']}.")
        return subject

    def _linkable_task(self, task_id, position: dict) -> dict:
        """A live task that may serve a failure mode on ``position``."""
        if not task_id:
            raise Invalid("Say which task (task_id).")
        task = self._get(str(task_id), "Task")
        if task.get("retired"):
            raise Invalid(f"{task['name']} has been retired: restore it first, or pick another task.")
        self._task_can_serve(task, position)
        return task

    def link_task(self, task_id: str, failure_mode_id) -> dict:
        """Say that a position's task also prevents a failure mode on its position
        or on a position inside it. Linking what's linked changes nothing."""
        if not failure_mode_id:
            raise Invalid("Say which failure mode (failure_mode_id).")
        fm, position = self._live_mode(str(failure_mode_id))
        task = self._linkable_task(task_id, position)
        if self.s.edge(self.org, "MITIGATES", task["id"], fm["id"]) is None:
            self._emit("task.linked", {"id": task["id"], "failure_mode_id": fm["id"], "on": self.today()})
        return self._task_view(self._get(task["id"], "Task"))

    def unlink_task(self, task_id: str, failure_mode_id) -> dict:
        """Take one failure mode off a task (the task stays, with its other links).
        A mode left with no task keeps its decision; the worksheet says it has no
        task. Unlinking what isn't linked changes nothing."""
        if not failure_mode_id:
            raise Invalid("Say which failure mode (failure_mode_id).")
        task = self._get(task_id, "Task")
        fm = self._get(str(failure_mode_id), "FailureMode")
        if self.s.edge(self.org, "MITIGATES", task["id"], fm["id"]) is not None:
            self._emit("task.unlinked", {"id": task["id"], "failure_mode_id": fm["id"], "on": self.today()})
        return self._task_view(self._get(task["id"], "Task"))

    def add_mode_task(self, mode_id: str, name, interval=None, unit="months", outcome=None, instructions="",
                      strict=True, start=None, counts_from=None, **timing) -> dict:
        """Another task for a failure mode (its decision's task stays the first):
        on the mode's position, part of its RCM (no source of its own). outcome:
        what kind of task it is (left out: the decision's, when that schedules
        work). start: the date it first falls due (left out: one interval from
        today). timing: the rest of what a task can hold (decision_timing.FIELDS): rule,
        also_interval and also_unit, season, excluding, point_id, trigger; the interval may be left
        out with a rule. counts_from: what its next one counts from (done or plan; plan_dates.py).
        On a decided mode the task joins the decision (a combination of
        tasks, or a redesign beside its task), checked by the same rules as
        decide_failure_mode, with the same words when they refuse: run to failure
        and accept stand alone, failure finding is for hidden failures only, and
        so on. A mode not decided yet gets the task linked to it, as before a
        decision. strict=False (an import): a task the rules refuse is linked
        anyway, and the mode's read says it needs review."""
        fm, position = self._live_mode(mode_id)
        name = _text(name, "task's name", required=True)
        interval, unit, timed = self._new_task_timing(timing, position, interval, _unit(unit, "months"), name)
        if outcome in ("", None):
            outcome = fm.get("outcome") if fm.get("outcome") in SCHEDULED_OUTCOMES else None
        elif outcome not in SCHEDULED_OUTCOMES:
            raise Invalid(f"The outcome is one of {', '.join(SCHEDULED_OUTCOMES)}, or none.")
        text = _text(instructions, "instructions", max_len=LONG_TEXT)
        first = self._first_due_of(start, unit, timed.get("also_unit"))
        counted = plan_dates.choice(counts_from, blank="")
        hidden, category = rcm_decisions.mode_consequence(fm)
        if fm.get("outcome") and outcome is None:
            raise Invalid("Say what kind of task it is (outcome: on_condition, fixed_interval or failure_finding): "
                          "the decision schedules no task to take it from.")
        if strict and outcome:
            why = rcm_decisions.refusal(hidden, category, [outcome])
            if why:
                raise Invalid(why)
        if fm.get("outcome") and outcome:
            joined = self._join_decision(fm, mode_id, name, interval, unit, outcome, strict)
            if joined is not None:
                if text:
                    self._emit("task.updated", {"id": joined, "changes": {"instructions": text}})
                if first:
                    # The start given: the date the new member first falls due.
                    self._emit("task.rescheduled", {"id": joined, "first_due": first["first_due"], "on": self.today()})
                self._set_decision_timing(joined, timed)
                return self._counting_from(joined, counted)
        self._quota("Task", MAX_TASKS)
        tid = new_id()
        self._emit("task.added", {
            "id": tid, "position_id": position["id"], "failure_mode_id": mode_id, "name": name,
            "outcome": outcome, "interval": interval, "unit": unit, "start": self.today(),
        } | ({"instructions": text} if text else {}) | first)
        self._set_decision_timing(tid, timed)
        return self._counting_from(tid, counted)

    def _counting_from(self, task_id: str, counted: str) -> dict:
        """A new task's view, counting from what was asked ('' when nothing was: one on a pattern has no choice)."""
        return self.set_task_counts_from(task_id, counted) if counted else self._task_view(self._get(task_id, "Task"))

    def _join_decision(self, fm: dict, mode_id: str, name, interval, unit, outcome, strict) -> str | None:
        """A new task made a member of the mode's decision (decide_failure_mode with
        every member sent back by its task_id, plus the new one): its id. Refused
        with decide's words; strict=False: None when the rules refuse (the caller
        links it as a loose task)."""
        tasks = self._mode_tasks(mode_id, fm)
        live = {t["id"] for t in tasks}
        if fm.get("outcomes"):
            members = []
            for o in fm["outcomes"]:
                if o["outcome"] in SCHEDULED_OUTCOMES and o.get("task_id") not in live:
                    continue  # its task has gone: the member goes with it
                members.append({"outcome": o["outcome"]} | ({"task_id": o["task_id"]} if o.get("task_id") else {})
                               | ({"evidence": o["evidence"]} if o.get("evidence") else {}))
        elif fm["outcome"] in SCHEDULED_OUTCOMES:
            own = fm.get("task_id") if fm.get("task_id") in live else (tasks[0]["id"] if tasks else None)
            # With no task of its own yet, a task of its kind is the decision's; another kind can't join a
            # member with no task (decide says so).
            members = ([{"outcome": fm["outcome"], "task_id": own}] if own
                       else [] if outcome == fm["outcome"] else [{"outcome": fm["outcome"]}])
        else:
            members = [{"outcome": fm["outcome"]}]
        shared = fm.get("evidence") or None
        if shared and members and members[0].get("task_id") and not fm.get("outcomes"):
            # A plain decision's evidence is its task's working: it stays that task's, never the new one's.
            members[0]["evidence"], shared = shared, None
        members.append({"outcome": outcome, "task": name, "interval": interval, "interval_unit": unit})
        decision = {"outcome": members[0]["outcome"], "evidence": shared,
                    "outcomes": members} | ({"rtf_basis": fm["rtf_basis"]} if fm.get("rtf_basis") else {})
        before = live
        try:
            self.decide_failure_mode(mode_id, decision=decision, strict=strict)
        except Invalid:
            if strict:
                raise
            return None
        made = [t for t in self._mode_tasks(mode_id) if t["id"] not in before and t.get("name") == name]
        return made[0]["id"] if made else None

    def mode_tasks(self, mode_id: str) -> dict:
        """A failure mode's tasks (the decision's own first), and the live tasks on
        its position and the positions above it that could serve it too
        (available), each with how many failure modes it serves."""
        fm, position = self._live_mode(mode_id)
        above = {position["id"], *self._ancestor_ids(position["id"])}
        linked = {t["id"] for t in self.s.inn(self.org, mode_id, "MITIGATES")}
        names = {p["id"]: p["name"] for p in self.s.nodes(self.org, "Position") if p["id"] in above}

        def brief(t: dict) -> dict:
            on = self.s.out(self.org, t["id"], "ON")
            pid = on[0]["id"] if on else None
            return {"id": t["id"], "name": t["name"], "interval": t["interval"], "unit": t["unit"],
                    "outcome": t.get("outcome"), "instructions": t.get("instructions") or "",
                    **decision_timing.of_task(t), "position": {"id": pid, "name": names.get(pid, "")},
                    "serves": len(self._task_modes(t["id"]))}
        available = []
        for t in self.s.nodes(self.org, "Task"):
            if t.get("retired") or t["id"] in linked:
                continue
            on = self.s.out(self.org, t["id"], "ON")
            if on and on[0]["id"] in above:
                available.append(brief(t))
        available.sort(key=lambda t: (t["position"]["id"] != position["id"], t["name"].lower()))
        return {"failure_mode": {"id": fm["id"], "text": fm["text"]}, "position": {"id": position["id"],
                "name": position["name"]}, "tasks": [brief(t) for t in self._mode_tasks(mode_id, fm)],
                "available": available}

    def decide_failure_mode(self, mode_id: str, consequence=..., decision=..., task_id=None, hidden=...,
                            strict=True) -> dict:
        """A failure mode's RCM decision (:meth:`_decide_failure_mode`), with what its fixed-interval
        task leaves the item as: decision.restoration, or a combination member's restoration
        (restoration.py), checked before anything is written and set on the decision's task for
        this mode (task.restoration_set with failure_mode_id); and what its tasks' next ones count
        from: decision.counts_from, or a member's (plan_dates.py)."""
        wanted = self._decision_restorations(decision)
        counted = self.decision_counts_from(mode_id, decision, task_id)
        out = self._decide_failure_mode(mode_id, consequence, decision, task_id, hidden, strict)
        if counted:
            fm = self._get(mode_id, "FailureMode")
            made = [o.get("task_id") for o in fm.get("outcomes") or [] if o.get("outcome") in SCHEDULED_OUTCOMES]
            for tid, value in zip(made or [fm.get("task_id")], counted):
                if tid and value:
                    self.set_task_counts_from(tid, value)
            out = self.rcm_mode(mode_id)
        if wanted:
            fm = self._get(mode_id, "FailureMode")
            fixed = ([o["task_id"] for o in fm.get("outcomes") or [] if o.get("outcome") == "fixed_interval"
                      and o.get("task_id")]
                     or ([fm["task_id"]] if fm.get("outcome") == "fixed_interval" and fm.get("task_id") else []))
            for tid, value in zip(fixed, wanted):
                if value is not ...:
                    self.set_task_restoration(tid, value, failure_mode_id=mode_id)
            out = self.rcm_mode(mode_id)
        return out

    def _decision_restorations(self, decision) -> list:
        """What each fixed-interval task of a decision leaves the item as, in order (... where a
        member says nothing), checked; [] when none is given."""
        if not isinstance(decision, dict):
            return []
        members = decision.get("outcomes") if isinstance(decision.get("outcomes"), list) else None
        given = ([m.get("restoration", ...) for m in members if isinstance(m, dict)
                  and m.get("outcome") == "fixed_interval"] if members
                 else [decision.get("restoration", ...)] if decision.get("outcome") == "fixed_interval" else [])
        if members and "restoration" in decision and given and given[0] is ...:
            given[0] = decision["restoration"]
        if all(v is ... for v in given):
            if "restoration" in decision or any(isinstance(m, dict) and "restoration" in m for m in members or []):
                raise Invalid("restoration goes with a fixed-interval task (replace or restore at the interval).")
            return []
        for v in given:
            if v is not ...:
                try:
                    _restoration.clean(v)
                except _restoration.RestorationError as err:
                    raise Invalid(str(err)) from None
        return given

    def _decide_failure_mode(self, mode_id: str, consequence=..., decision=..., task_id=None, hidden=...,
                             strict=True) -> dict:
        """A failure mode's RCM decision: its two answers (hidden: is the failure
        hidden from the crew in normal operation; consequence: safety,
        environmental, operational or non_operational, for a hidden one what the
        multiple failure would do; the old value "hidden" is an alias that sets
        hidden) and the decision (outcome,
        rtf_basis, task, interval and interval_unit, notes, evidence: the saved model
        or analysis behind it, or a report or a function's notes and rationale (type working), {type, id}),
        checked by the RCM decision rules (rcm_decisions).
        A decision that schedules a task (fixed interval, failure finding, on condition, with an
        interval) gets one on the position, or changes the one it has (task_id: an
        existing task on the position, or one above, is the decision's task instead);
        a decision that doesn't retires the mode's tasks, or unlinks the ones that
        serve other modes too. decision None clears the decision. A task that serves
        other modes keeps its own interval and name: change those on the task.
        decision.outcomes [{outcome, task, interval, interval_unit, task_id}, ...]:
        a combination of tasks (a regular inspection plus a fixed-time replacement),
        each scheduled member with a task of its own (_decide_combination).
        The decision must follow the RCM decision diagram for the mode's answers
        (rcm_decisions.refusal: no run to failure on a safety or environmental
        consequence, failure finding only on a hidden failure; a combination is
        allowed on any consequence, its advice asks each task to pay on a cost
        one); strict=False (an import, a sample)
        keeps one that doesn't, and its read carries advice saying so.
        hidden is stored through failure_mode.analysed's open changes dict."""
        fm, position = self._live_mode(mode_id)
        changes: dict = {}
        now_hidden, now_category = rcm_decisions.mode_consequence(fm)
        if consequence is not ... or hidden is not ...:
            try:
                given_hidden, given_category = rcm_decisions.clean_consequence(
                    consequence if consequence is not ... else None, hidden if hidden not in (..., None) else None)
            except rcm_decisions.RcmValidationError as err:
                raise Invalid(str(err)) from None
            if consequence is not ... and consequence != rcm_decisions.HIDDEN_ALIAS:
                now_category = given_category
            if hidden is not ...:
                now_hidden = hidden
            elif given_hidden:  # the alias
                now_hidden = True
            changes["consequence"] = now_category
            read_hidden, _ = rcm_decisions.mode_consequence(fm)
            if now_hidden != read_hidden or (now_hidden is not None and now_category != fm.get("consequence")):
                # Stored only when it says something the mode doesn't already read as.
                changes["hidden"] = now_hidden
        tasks = self._mode_tasks(mode_id, fm)
        task = tasks[0] if tasks else None
        adopt = None
        if decision is not ...:
            try:
                cleaned = rcm_decisions.clean_decision(decision, timing=True) if decision else None
            except rcm_decisions.RcmValidationError as err:
                raise Invalid(str(err)) from None
            cleaned = cleaned or {}
            task_id = task_id or cleaned.pop("task_id", None)
            members = cleaned.pop("outcomes", None)
            # decision.notes: a deprecated alias (Nov 2026), added to the mode's notes and rationale.
            notes_now = self._notes_alias(fm, cleaned.pop("notes", None))
            if strict and cleaned:
                why = rcm_decisions.refusal(now_hidden, now_category,
                                            [mm["outcome"] for mm in members or []] or [cleaned.get("outcome")])
                if why:
                    raise Invalid(why)
            # The decision's evidence and each member's own (a combination's).
            had = [fm.get("evidence")] + [o.get("evidence") for o in fm.get("outcomes") or []]
            for linked in [cleaned.get("evidence")] + [mm.get("evidence") for mm in members or []]:
                if linked and linked["type"] in rcm_decisions.GRAPH_TYPES and linked not in had:
                    # A failure history, a measuring point or a failure report: one on this tree.
                    from backend.maintenance import rcm_evidence

                    if rcm_evidence.graph_ref(self, linked) is None:
                        raise Invalid(rcm_evidence.missing_words(linked["type"]))
                    continue
                if not linked or linked["type"] != "working" or linked in had:
                    continue
                # A newly linked working is a function on this tree with notes and rationale written.
                fn = self.s.node(self.org, linked["id"], "Function")
                if fn is None or fn.get("removed"):
                    raise Invalid("Evidence of type working names a function on this tree (its id), whose notes and "
                                  "rationale hold the working; there's no such function here.")
                if not merged_notes(fn.get("notes"), fn.get("standard_basis")):
                    raise Invalid(f"The function '{fn.get('text') or fn['id']}' has no notes and rationale yet: write "
                                  "them first (the working behind its performance standard goes there), then link it.")
            if members or fm.get("outcomes"):
                # A combination of tasks, or a decision replacing one. A plain decision on a
                # mode that never had one goes on below, emitting what it always has.
                self._decide_combination(fm, position, tasks, changes, cleaned, members, task_id)
                self._write_mode_notes(fm, notes_now)
                return self.rcm_mode(mode_id)
            said = str(cleaned.get("task") or "").strip()
            outcome = cleaned.get("outcome")
            if not task_id and task is None and outcome in SCHEDULED_OUTCOMES and said:
                # A task of that name added on the position (on its Maintenance tab, serving no failure
                # mode yet) is the decision's, its cost, LSA and package with it: never a second copy
                # with no cost. One another mode's decision made stays that mode's own.
                key = " ".join(said.split()).casefold()
                same = [t for t in self._tasks_on(position["id"])
                        if " ".join(str(t.get("name") or "").split()).casefold() == key
                        and not self.s.out(self.org, t["id"], "MITIGATES")]
                if len(same) == 1:
                    task_id = same[0]["id"]
            if task_id:
                # An existing task is the decision's: its name and interval stand in
                # for any the decision doesn't give.
                if outcome not in SCHEDULED_OUTCOMES:
                    raise Invalid("A task goes with a decision that schedules one (fixed_interval, failure_finding "
                                  "or on_condition).")
                adopt = task = self._linkable_task(task_id, position)
                said = said or task["name"]
                if not cleaned.get("interval"):
                    cleaned["interval"], cleaned["interval_unit"] = task["interval"], task["unit"]
            scheduled = outcome in SCHEDULED_OUTCOMES and cleaned.get("interval")
            if scheduled:
                # The rest of its timing (decision_timing.py), checked against its task before anything is written.
                interval, unit, timing = self._decision_timing(
                    cleaned.get("timing"), task, position, cleaned["interval"],
                    _norm_unit(cleaned.get("interval_unit")) or "days", said, mode_id)
                interval = _interval(interval, unit, f"interval for {(said or fm['text'])[:80]}")
            changes |= {
                "outcome": outcome, "rtf_basis": cleaned.get("rtf_basis"), "evidence": cleaned.get("evidence"),
                # What's done when no task is scheduled for it (run-to-failure's action on failure).
                "task_note": "" if scheduled else shortened(said, LONG_TEXT)[0],
                "on_found": self._on_found(fm, outcome, cleaned),
            }
        changes = {k: v for k, v in changes.items() if fm.get(k) != v and not (fm.get(k) is None and v == "")}
        if changes:
            self._emit("failure_mode.analysed", {"id": mode_id, "changes": changes})
        if decision is not ...:
            if scheduled:
                name, full = shortened(said or f"{SCHEDULED_OUTCOMES[outcome]}: {fm['text']}")
                full = shortened(said, LONG_TEXT)[0] if full else ""
                if task is None:
                    tid = new_id()
                    self._emit("task.added", {
                        "id": tid, "position_id": position["id"], "failure_mode_id": mode_id,
                        "name": name, "outcome": outcome, "interval": interval, "unit": unit, "start": self.today(),
                    } | ({"instructions": full} if full else {}))
                    self._emit("failure_mode.analysed", {"id": mode_id, "changes": {"task_id": tid}})
                else:
                    tid = task["id"]
                    shared = self._shared_with(task["id"], mode_id)
                    wanted = {"name": name, "interval": interval, "unit": unit, "outcome": outcome}
                    if full:
                        wanted["instructions"] = full
                    task_changes = {k: v for k, v in wanted.items() if task.get(k) != v}
                    if shared:
                        # The same act for every mode it serves: its outcome is its own,
                        # and its name and interval change on the task, for all of them.
                        task_changes.pop("outcome", None)
                        if task_changes:
                            raise Invalid(f"{task['name']} also serves {shared} other failure "
                                          f"mode{'s' if shared != 1 else ''}, so its name and interval are "
                                          "changed on the task itself (maintenance tasks.update), for all of "
                                          "them. Or give this failure mode a task of its own.")
                    elif task_changes:
                        self._emit("task.updated", {"id": task["id"], "changes": task_changes})
                    if adopt is not None and self.s.edge(self.org, "MITIGATES", task["id"], mode_id) is None:
                        self._emit("task.linked", {"id": task["id"], "failure_mode_id": mode_id, "on": self.today()})
                    if fm.get("task_id") != task["id"]:
                        self._emit("failure_mode.analysed", {"id": mode_id, "changes": {"task_id": task["id"]}})
                self._set_decision_timing(tid, timing)
            else:
                self._drop_mode_tasks(mode_id, tasks, "The failure mode's decision schedules no task now.")
            self._write_mode_notes(fm, notes_now)
        return self.rcm_mode(mode_id)

    def relink_evidence(self, mode_id: str, evidence: dict) -> bool:
        """Point a failure mode's decision at another saved record as its evidence
        ({type, id}); the decision, its task and its notes stay. False when it links
        that record already."""
        fm, _ = self._live_mode(mode_id)
        try:
            cleaned = rcm_decisions._clean_evidence(evidence)
        except rcm_decisions.RcmValidationError as err:
            raise Invalid(str(err)) from None
        if not fm.get("outcome") or fm.get("evidence") == cleaned:
            return False
        self._emit("failure_mode.analysed", {"id": mode_id, "changes": {"evidence": cleaned}})
        return True

    @staticmethod
    def _on_found(fm: dict, outcome, given: dict, prev: dict | None = None) -> str:
        """What's done when the check finds it, for a decision (or a combination's
        member) of ``outcome``: the one given ("" clears it); left out, the one it
        had: a member's, the member with the same task before (``prev``, when it
        was of this kind); a decision's, the mode's for that kind of task; "" for a
        task that checks nothing."""
        if outcome not in rcm_decisions.FINDS:
            return ""
        if "on_found" in given:
            return given["on_found"]
        if prev is not None:
            return (prev.get("on_found") or "") if prev.get("outcome") == outcome else ""
        if fm.get("outcomes"):
            return next((o.get("on_found") or "" for o in fm["outcomes"] if o["outcome"] == outcome), "")
        return (fm.get("on_found") or "") if fm.get("outcome") == outcome else ""

    def _notes_alias(self, fm: dict, said) -> str | None:
        """The mode's notes and rationale with a decision's notes added (decision.notes,
        the deprecated alias), checked; None when they add nothing: none, or text the
        notes hold already (a reader sending back the decision it read)."""
        said = str(said or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        now = mode_notes(fm.get("notes"), fm.get("decision_notes"))
        if not said or said in now:
            return None
        return _notes_text(said if said.startswith(now) else f"{now}\n\n{said}" if now else said)

    def _write_mode_notes(self, fm: dict, value: str | None) -> None:
        """Set a mode's notes and rationale whole (None: leave them); decision notes
        still apart are absorbed (failure_mode.decision_notes_merged)."""
        if value is None:
            return
        if str(fm.get("decision_notes") or "").strip():
            self._emit("failure_mode.decision_notes_merged", {"id": fm["id"], "notes": value})
        elif value != (fm.get("notes") or ""):
            self._emit("failure_mode.analysed", {"id": fm["id"], "changes": {"notes": value}})

    def _decide_combination(self, fm: dict, position: dict, tasks: list[dict], changes: dict, cleaned: dict,
                            members: list[dict] | None, task_id) -> dict:
        """A decision that combines tasks (``members``: two or more, checked by
        rcm_decisions), or any decision on a mode that had a combination.
        Members are told apart by their task, never by their outcome (one kind
        may come several times: a weekly top-up and an annual deep clean). Each
        scheduled member adopts the task its task_id names (a reader sends its
        members back with their task_id); one without keeps a task of the mode
        whose name it gives, else the task the n-th member of its kind had
        before, else a live task of the mode of that kind, else the decision's
        own task, else it gets a new one on the position. Tasks of the old
        decision no member keeps are retired (or unlinked, when they serve other
        modes too). The members are on the mode as ``outcomes`` [{outcome,
        task_id, ...}] (failure_mode.outcomes_set, its payload the same list as
        ever); the first is the decision's own (outcome, task_id), so every
        reader of one outcome reads the combination's first."""
        mode_id = fm["id"]
        outcome = cleaned.get("outcome")
        if members is None:
            # One outcome (or none): a member when it schedules a task, as a plain decision does.
            if task_id and outcome not in SCHEDULED_OUTCOMES:
                raise Invalid("A task goes with a decision that schedules one (fixed_interval, failure_finding "
                              "or on_condition).")
            one = {k: cleaned[k] for k in ("outcome", "task", "interval", "interval_unit", "timing") if cleaned.get(k)}
            members = [one] if outcome in SCHEDULED_OUTCOMES and (cleaned.get("interval") or task_id) else []
            combined = False
        else:
            combined = True
        members = [dict(mm) for mm in members]
        if task_id and members and not members[0].get("task_id"):
            members[0]["task_id"] = task_id
        sched = [mm for mm in members if mm["outcome"] in SCHEDULED_OUTCOMES]
        live = {t["id"]: t for t in tasks}
        claimed: set = set()
        found: dict[int, dict] = {}
        for i, mm in enumerate(sched):
            if mm.get("task_id"):
                t = self._linkable_task(mm["task_id"], position)
                if t["id"] in claimed:
                    raise Invalid(f"Each task of a combination is its own: {t['name']} is named twice.")
                claimed.add(t["id"])
                found[i] = t
        previous = fm.get("outcomes") or []
        # A member without a task_id: the mode's task it names, else the one the n-th member
        # of its kind had before, else any live task of the mode of that kind.
        for i, mm in enumerate(sched):
            said = _norm_text(mm.get("task"))
            if i in found or not said:
                continue
            t = next((x for x in tasks if x["id"] not in claimed and _norm_text(x["name"]) == said
                      and x.get("outcome") in (mm["outcome"], None)), None)
            if t is not None:
                claimed.add(t["id"])
                found[i] = t
        for i, mm in enumerate(sched):
            if i in found:
                continue
            nth = sum(1 for m2 in sched[:i] if m2["outcome"] == mm["outcome"])
            kind = [o for o in previous if o["outcome"] == mm["outcome"]]
            had = live.get(kind[nth].get("task_id")) if nth < len(kind) else None
            t = had if had and had["id"] not in claimed else next(
                (x for x in tasks if x["id"] not in claimed and x.get("outcome") == mm["outcome"]), None)
            if t is not None:
                claimed.add(t["id"])
                found[i] = t
        own = live.get(fm.get("task_id"))
        if own and own["id"] not in claimed:
            spare = next((i for i in range(len(sched)) if i not in found), None)
            if spare is not None:
                claimed.add(own["id"])
                found[spare] = own
        # Every member's task as wanted, checked before anything is written.
        plans = []
        for i, mm in enumerate(sched):
            t = found.get(i)
            said = str(mm.get("task") or "").strip() or (t["name"] if t else "")
            interval, unit = mm.get("interval"), _norm_unit(mm.get("interval_unit"))
            if not interval and t is not None:
                interval, unit = t["interval"], t["unit"]
            name, full = shortened(said or f"{SCHEDULED_OUTCOMES[mm['outcome']]}: {fm['text']}")
            full = shortened(said, LONG_TEXT)[0] if full else ""
            interval, unit, timing = self._decision_timing(mm.get("timing"), t, position, interval, unit or "days",
                                                           str(name)[:80], mode_id)
            wanted = {"name": name, "interval": _interval(interval, unit, f"interval for {str(name)[:80]}"),
                      "unit": unit, "outcome": mm["outcome"]} | ({"instructions": full} if full else {})
            task_changes = {}
            if t is not None:
                task_changes = {k: v for k, v in wanted.items() if t.get(k) != v}
                shared = self._shared_with(t["id"], mode_id)
                if shared:
                    task_changes.pop("outcome", None)
                    if task_changes:
                        raise Invalid(f"{t['name']} also serves {shared} other failure mode{'s' if shared != 1 else ''}, "
                                      "so its name and interval are changed on the task itself (maintenance "
                                      "tasks.update), for all of them. Or give this failure mode a task of its own.")
            plans.append((mm, t, wanted, task_changes, timing))
        self._quota("Task", MAX_TASKS, adding=sum(1 for p in plans if p[1] is None))
        said = str(cleaned.get("task") or "").strip()
        changes |= {
            "outcome": outcome, "rtf_basis": cleaned.get("rtf_basis"), "evidence": cleaned.get("evidence"),
            "task_note": "" if sched else shortened(said, LONG_TEXT)[0],
            # A combination's on_found is each member's (outcomes); a single task's is the mode's.
            "on_found": "" if combined else self._on_found(fm, outcome, cleaned),
        }
        changes = {k: v for k, v in changes.items() if fm.get(k) != v and not (fm.get(k) is None and v == "")}
        if changes:
            self._emit("failure_mode.analysed", {"id": mode_id, "changes": changes})
        task_of: dict[int, str] = {}  # each member (by its place in members) -> its task
        for mm, t, wanted, task_changes, timing in plans:
            if t is None:
                tid = new_id()
                self._emit("task.added", {"id": tid, "position_id": position["id"], "failure_mode_id": mode_id,
                                          "start": self.today(), **wanted})
            else:
                tid = t["id"]
                if task_changes:
                    self._emit("task.updated", {"id": tid, "changes": task_changes})
                if self.s.edge(self.org, "MITIGATES", tid, mode_id) is None:
                    self._emit("task.linked", {"id": tid, "failure_mode_id": mode_id, "on": self.today()})
            self._set_decision_timing(tid, timing)
            task_of[id(mm)] = tid
        if sched and fm.get("task_id") != task_of[id(sched[0])]:
            self._emit("failure_mode.analysed", {"id": mode_id, "changes": {"task_id": task_of[id(sched[0])]}})
        # Each member with its task, and its own evidence where it has some (checked for it alone);
        # what's done when its check finds it, left out, is what the member with its task said before.
        by_task = {o.get("task_id"): o for o in previous if o.get("task_id")}

        def member_now(mm: dict) -> dict:
            tid = task_of.get(id(mm))
            prev = by_task.get(tid) if tid else next((o for o in previous if o["outcome"] == mm["outcome"]), None)
            said = self._on_found(fm, mm["outcome"], mm, prev)
            return ({"outcome": mm["outcome"], "task_id": tid}
                    | ({"evidence": mm["evidence"]} if mm.get("evidence") else {})
                    | ({"on_found": said} if said else {}))

        now = [member_now(mm) for mm in members] if combined else []
        if now != (fm.get("outcomes") or []):
            self._emit("failure_mode.outcomes_set", {"id": mode_id, "outcomes": now})
        # The old decision's tasks no member kept; every task, when the decision schedules none.
        former = {fm.get("task_id"), *(o.get("task_id") for o in previous)}
        drop = [t for t in tasks if t["id"] not in claimed and (not sched or t["id"] in former)]
        if drop:
            self._drop_mode_tasks(mode_id, drop, "The failure mode's decision schedules no task now." if not sched
                                  else "The failure mode's decision no longer has this task.")
        return self.rcm_mode(mode_id)

    def _drop_mode_tasks(self, mode_id: str, tasks: list[dict], reason: str) -> tuple[list[str], list[str]]:
        """A mode's tasks when it no longer wants any: one serving it alone is
        retired (with ``reason``); one serving other modes too is unlinked and
        stays. Returns (retired ids, unlinked ids)."""
        retired, unlinked = [], []
        for t in tasks:
            if self._shared_with(t["id"], mode_id):
                self._emit("task.unlinked", {"id": t["id"], "failure_mode_id": mode_id, "on": self.today()})
                unlinked.append(t["id"])
            else:
                self._emit("task.retired", {"id": t["id"], "on": self.today(), "reason": reason})
                retired.append(t["id"])
        return retired, unlinked

    def retire_failure_mode(self, mode_id: str, cascade: bool = False, dry_run: bool = False) -> dict:
        """Delete a failure mode from the position's RCM, with the tasks that serve
        it alone (a task serving other modes too stays, unlinked from this one).
        Failures already recorded against it keep it in their history.
        ``cascade``: the same, recorded so restore_rcm brings it back with its
        tasks and their links (rcm_delete.py); ``dry_run`` only counts."""
        if dry_run or cascade:
            return self.rcm_delete_preview("failure_mode", mode_id) if dry_run else self.rcm_delete(
                "failure_mode", mode_id)
        fm, position = self._live_mode(mode_id)
        retired, unlinked = self._drop_mode_tasks(mode_id, self._mode_tasks(mode_id, fm), "Its failure mode was deleted.")
        self._emit("failure_mode.retired", {"id": mode_id, "on": self.today()})
        return {"removed": mode_id, "position_id": position["id"], "task_retired": retired[0] if retired else None,
                "tasks_retired": retired, "tasks_unlinked": unlinked}

    def restore_failure_mode(self, mode_id: str) -> dict:
        """Put a deleted failure mode back on its position's RCM, with its decision,
        and the task retired with it. Its position must be in use, and no live mode
        there may have its text now. It comes back unassigned if its functional
        failure was deleted since."""
        fm = self._get(mode_id, "FailureMode")
        if fm.get("merged_into"):
            raise Invalid("That failure mode was merged into another: it can't come back on its own.")
        self._not_retired(fm)
        position = self.s.inn(self.org, mode_id, "CAN_FAIL_AS")[0]
        if position.get("retired"):
            raise Invalid(f"{position['name']} is retired: restore the position first.")
        same = next((m for m in self._modes_on(position["id"]) if _same_text(m["text"], fm["text"])), None)
        if same:
            raise Invalid(f"{same['text']} is a failure mode on {position['name']} now (id {same['id']}): rename "
                          "or merge that one first.")
        self._emit("failure_mode.restored", {"id": mode_id, "on": self.today()})
        if any(ff.get("removed") for ff in self.s.inn(self.org, mode_id, "CAUSED_BY")):
            self._emit("failure_mode.assigned", {"id": mode_id, "functional_failure_id": None})
        if any(fn.get("removed") for fn in self.s.inn(self.org, mode_id, "FAILS_DIRECTLY_AS")):
            self._emit("failure_mode.placed", {"id": mode_id, "function_id": None})
        restored = []
        for t in self.s.inn(self.org, mode_id, "MITIGATES"):
            if t["label"] == "Task" and t.get("retired") and t.get("retired_reason") == "Its failure mode was deleted.":
                self._emit("task.restored", {"id": t["id"], "on": self.today()})
                restored.append(t["id"])
        return {**self.rcm_mode(mode_id), "tasks_restored": restored}

    # ---- moving RCM to another position ---------------------------------------------
    # A function (with its functional failures, their failure modes and those modes'
    # tasks), one failure mode (with its decision and tasks) or one task moves to
    # another live position. Nothing with history moves: failures, findings and work
    # done belong to the position where they happened, so a move that would split
    # them is refused, saying what to do instead. Retired tasks stay where they were.

    def _move_target(self, position_id, from_id: str) -> dict:
        """The live position something moves to (in this workspace, not where it is)."""
        if not position_id:
            raise Invalid("Say which position to move it to (position_id).")
        target = self.s.node(self.org, position_id, "Position")
        if target is None:
            raise Invalid("There's no position with that id in this workspace: pick one from the asset tree.")
        if target.get("retired"):
            raise Invalid(f"{target['name']} has been retired: pick a position that's still in use.")
        if target["id"] == from_id:
            raise Invalid(f"It's already on {target['name']}: pick another position.")
        return target

    def _live_tasks_of(self, mode_id: str) -> list[dict]:
        return [t for t in self.s.inn(self.org, mode_id, "MITIGATES") if t["label"] == "Task" and not t.get("retired")]

    def _check_task_move(self, task: dict, source: dict, target: dict, modes_moving: set) -> None:
        """Refuse moving a position's task when that would split its history or leave
        it pointing back at the old position. Open work orders don't stop it: they
        move with it (see _move_open_work_orders)."""
        name, here, there = task["name"], source["name"], target["name"]
        for wo in self.s.inn(self.org, task["id"], "FOR"):
            if wo["label"] != "WorkOrder" or wo.get("status") == "cancelled" or wo.get("status") in OPEN_STATUSES:
                continue
            raise Invalid(f"Work has been done on {name} at {here} (work order #{wo.get('number')}): moving it "
                          f"would split its history. Retire it and add a new task on {there} instead.")
        for fm in self.s.out(self.org, task["id"], "MITIGATES"):
            if fm["id"] in modes_moving or fm.get("retired") or fm.get("merged_into"):
                continue
            on = self.s.inn(self.org, fm["id"], "CAN_FAIL_AS")
            # A task serves modes on its own position and the positions inside it.
            if not on or (on[0]["id"] != target["id"] and target["id"] not in self._ancestor_ids(on[0]["id"])):
                raise Invalid(f"{name} prevents the failure mode {fm['text']}, which stays on {here}: move the "
                              "failure mode instead (its tasks go with it), or unlink the task from it first.")
        # What a task by use counts is settled by _measurement_moves, not refused here.

    def _move_open_work_orders(self, tasks: list[dict], target: dict) -> list[dict]:
        """Move the open work orders of tasks moving to ``target`` with them: each
        one raised for the task alone on the task's old position (a work package's
        visit stays where it is: its line still names the task). One
        work_order.moved event each, so the work order's own record says it moved.
        Emit before the task's move event (each task's old position is read here)."""
        moved = []
        for task in tasks:
            source = _subject(self.s, self.org, task)
            if source is None:
                continue
            for wo in self.s.inn(self.org, task["id"], "FOR"):
                if wo["label"] != "WorkOrder" or wo.get("status") not in OPEN_STATUSES:
                    continue
                if self.s.out(self.org, wo["id"], "RAISED_FROM") or \
                        (_subject(self.s, self.org, wo) or {}).get("id") != source["id"]:
                    continue
                self._emit("work_order.moved", {"id": wo["id"], "position_id": target["id"],
                                                "from_position_id": source["id"], "task_id": task["id"],
                                                "on": self.today()})
                moved.append({"id": wo["id"], "number": wo.get("number"), "title": wo.get("title", "")})
        return moved

    @staticmethod
    def _with_work_orders(out: dict, moved: list[dict], target: dict) -> dict:
        """A move's answer with the open work orders that went with it (named in the note)."""
        if not moved:
            return out
        nums = ", ".join(f"#{w['number']}" for w in moved[:5]) + (" …" if len(moved) > 5 else "")
        note = (f"{'Open work orders' if len(moved) != 1 else 'Open work order'} {nums} moved with "
                f"{'them' if out.get('tasks_moved', 1) != 1 else 'it'} to {target['name']}.")
        return {**out, "work_orders_moved": moved, "note": f"{out['note']} {note}" if out.get("note") else note}
