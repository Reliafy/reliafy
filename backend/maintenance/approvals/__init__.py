"""Approvals: a team's own say on which maintenance changes wait for a yes, and whose.

A team sets up **groups** of its people and **rules**: what a rule covers (:mod:`kinds`), when it
applies and who is asked, step by step (:mod:`rules`). With no rules nothing waits. A change a
rule covers becomes a **request** (:mod:`requests`), which keeps the steps it was sent with. The
people asked approve it, reject it or send it back; on the last yes the change is made.

For the rest of Maintenance:

* ``m.approval_needed(kind, context)``: the steps a change would go through, or None;
* ``m.request_approval(kind, context, subject, draft_id=None, reason="")``: ask;
* ``approvals.on_approved(kind, handler)``: what to run on the last yes;
* ``m.approval_allows(approval_id, kind, ...)``: whether an approval covers what's about to be done.

Three rules hold everywhere: silence is never a yes; only a person signed in to the app answers
(an API token, a script or an assistant can ask); and whoever answers is who is signed in, never a
name in the request. What isn't here: it records who approved what and when, and isn't a certified
electronic signature.
"""

from backend.maintenance.approvals.kinds import KINDS, Kind, add_kind, on_approved
from backend.maintenance.approvals.projectors import PROJECTORS

__all__ = ["KINDS", "Kind", "PROJECTORS", "add_kind", "on_approved"]
