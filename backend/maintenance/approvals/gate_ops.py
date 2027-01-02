"""Where one change stands with a team's approval rules, on the Maintenance making it: whether it has been
looked at (gate.py says when it must be), and putting a visit off, skipping one or closing a job, which ask
for themselves."""

from __future__ import annotations

import dataclasses
from typing import Any, Callable

from backend.maintenance.approvals import gate as _gate
from backend.maintenance.core.errors import Invalid


class GateOps:
    """Mixed into Maintenance (through ApprovalOps): where one change stands with the rules."""

    #: Reliafy's own work (the daily run raising jobs, a script an operator runs), not somebody's change:
    #: no rule holds it.
    system = False
    #: On a copy whose events go into the log as they are (sync.py), so what happens there is for real.
    for_real = False
    #: The rules have been looked at for the plan changes this Maintenance is about to make.
    let_through = False
    #: What it's making isn't a plan change, by its class: only gate.FOUND goes with it.
    recording = False
    #: The same, for a whole batch or draft: each of gate.ALONE in it too (with the request it was made under).
    all_settled = False
    batch_approval: str | None = None
    #: The request whose approval a change is being made with.
    approval_in_hand: str | None = None
    #: On a copy: the request for approval whose change is being tried there (looked at, to be sent again in its place,
    #: or to be made), so it doesn't stand in its own way.
    trying_for: str | None = None

    def _gate_state(self) -> None:
        self.settled: set = set()  # the kinds of gate.ALONE looked at
        self.replacing: set = set()  # jobs a replacement opened, to be closed with it at once
        self.asks: list[dict] = []  # on a copy: what each of gate.ALONE done there was, for whoever tried it
        self.later: list = []  # on a copy: what to do outside the log once it's written for real

    def afterwards(self, do: Callable[[Any], Any]) -> None:
        """Something a change does outside the log (a saved analysis, a mission's diagram): ``do(m)`` now, or,
        on a copy, once whoever tried it writes it for real."""
        if _gate.rehearsing(self):
            self.later.append(do)
        else:
            do(self)

    def decide_one(self, kind: str, context: dict, change: dict, subject, write: Callable[[str | None], Any],
                   past: str | None = None):
        """One of gate.ALONE, just before its first event: ``write(approval id or None)`` it, or hold it.

        ``change``: it as ``{do, args}``, kept on the request and made on the last yes. ``context`` as
        facts.py takes it, with ``still``: what has to be the same then as it is now, by name. ``past``: why
        it goes past a limit, when it does: refused unless a rule allows that."""
        if past:
            context = {**context, "past_limit": True, "past_why": past, "says": [*(context.get("says") or []), past]}

        def go(approval):
            self.settled |= {kind, "past_limit"}
            return write(approval)

        if self.approval_in_hand:
            self._still_so(context)
            return go(self.approval_in_hand)
        if _gate.rehearsing(self):
            self.asks.append({"kind": kind, **context, "change": change})
            return go(None)
        if self.all_settled:
            return go(self.batch_approval)
        if past and "past_limit" not in _gate.kinds(self):
            raise Invalid(past)
        if self.system or not _gate.kinds(self) & {kind, *(("past_limit",) if past else ())}:
            return go(None)

        context, subject = {**context, "change": change}, self._about(subject)
        return _gate.settle(self, kind, context, subject, go, lambda reason: self._ask(
            kind, context, subject, None, reason, self._person(self.actor)), given=change["args"].get("reason") or "")()

    def _still_so(self, context: dict) -> None:
        """An approved deferral is of the visit it was asked for: refused when that has been done or moved."""
        request = self.s.node(self.org, self.approval_in_hand, "ApprovalRequest") or {}
        asked = (request.get("context") or {}).get("still")
        if asked is not None and asked != context.get("still"):
            self.not_asked_for()

    def not_asked_for(self) -> None:
        """Refused, on the last yes to a change: what it would do now isn't what was asked for."""
        if self.approval_in_hand:
            raise Invalid(f"{_gate.MOVED}, so it wasn't done. Look at where it is now, and ask again if it's still wanted.")

    def try_before_asking(self, kind: str, run: Callable[[Any], Any]) -> None:
        """Where a rule may hold a change, make the part of it the rule isn't about on a copy: what's wrong
        with that is said when it's asked for, not once it's approved."""
        if _gate.kinds(self) & {kind, "past_limit"} and not (_gate.rehearsing(self) or self.approval_in_hand):
            run(self._copies()[1])

    def _as_author(self, request: dict):
        """A Maintenance acting as whoever asked for a change, with its approval in hand: what the last yes
        makes is theirs. Nobody is signed in on it, so it can answer nothing."""
        who = request["asked_by"]
        m = type(self)(self.s, self.org, who["uid"], limited=self.limited, time_zone=self.time_zone, as_of=self.as_of)
        m.cmms, m.free_caps, m.signed_in_as = self.cmms, self.free_caps, who["name"]
        m.approval_in_hand = request["id"]
        return m

    def _make_kept(self, change: dict):
        """Make the one change a request kept, on this Maintenance."""
        from backend.maintenance.mcp_tools import write_actions

        passed = write_actions.run(self, write_actions.parse([change], kept=[change]), dry=_gate.rehearsing(self))
        self._made_alone(passed["failed"])
        return passed["results"][0]["result"]

    @staticmethod
    def _made_alone(failed: dict | None) -> None:
        """Refused with what stopped a change on its own, without its place in a list of one."""
        if failed:
            raise Invalid(failed["error"].split("): ", 1)[-1])

    def _asked_again(self, request: dict) -> _gate.Asked | None:
        """What a request sent again asks for: everything its draft holds now, whoever changed it since, or all that
        the one change it kept does now. None: nothing a rule can cover any more."""
        context = request["context"]
        if request.get("draft_id"):
            draft = self._get(request["draft_id"], "PlanDraft")
            trial = self._draft_now(draft)
            trial.need_room()
            # Edited since, one opened to hold a single change is a draft somebody keeps.
            alone = bool(context.get("one_change")) and not any(e["what"] == "edited" for e in draft.get("history") or [])
            asked = _gate.asked_for(self, trial, draft["changes"], draft, one_change=alone)
            return asked and dataclasses.replace(asked, basis=trial.basis())
        change = context.get("change")
        if not change:
            return _gate.Asked(request["kind"], context, request["subject"])
        trial = self._try_changes([change], kept=[change], approval=request["id"])
        self._made_alone(trial.failed)
        parts = trial.copy.asks
        if not parts:
            raise Invalid("There's nothing to send again: make the change afresh.")
        plan = _gate.plan_part(trial) if _gate.is_plan_change(change) else None
        if plan and _gate.kinds(self) & _gate.PLAN_KINDS:
            parts = [*parts, plan]
        elif plan:  # no rule is on that, but whoever is asked reads it
            parts = [{**parts[0], "says": [*parts[0]["says"], *plan["says"]]}, *parts[1:]]
        return _gate.Asked(*_gate.together(parts), request["subject"])
