"""Projectors: a team's approval groups, rules and stand-ins, and its requests.

Events (all new in Dec 2026; older logs replay unchanged). Each carries ``by`` ({uid, name}, who
was signed in), ``on`` (the workspace's day) and ``at`` (the moment):

* ``approval_group.saved {id, name, people: [{uid, name}], before}``, ``approval_group.removed``
* ``approval_rule.saved {id, rule, before}``, ``approval_rule.removed {id, before}``
* ``approval_stand_in.set {id, person, stand_in, from, to}``, ``approval_stand_in.removed {id}``
* ``approval.requested {id, kind, kinds, facts, context, subject, draft_id, reason, rules, steps,
  authors, after, replaces, about: [id]}``: ``steps`` as rules.together makes them, kept as sent
* ``approval.answered {id, answer_id, answer, step, asks, second, for, text, everyone}``:
  ``everyone`` is, for each ask that needs all its people, who that was at the time
* ``approval.moved_on {id, move_id, everyone}``: a step had all it needed once someone had left
* ``approval.reminded {id, step, asked: [{key, kind, people}]}``
* ``approval.withdrawn {id, reason}``: somebody took it back
* ``approval.overtaken {id, reason}``: it closed by itself, as what it would do was settled another way. ``by``
  settled it, who needn't be somebody who could take it back
* ``approval.finished {id, ok, why}``: what was approved was done, or couldn't be

Nodes: ApprovalGroup, ApprovalRule, ApprovalStandIn, ApprovalRequest, and one ApprovalInbox with a
WAITING_APPROVAL edge to each request still waiting, so counting them reads nothing else. A request
has an APPROVAL_FOR edge to each thing it's about that was in the workspace when it was sent.
"""

from __future__ import annotations

from backend.maintenance.approvals.requests import (
    APPROVE, APPROVED, REJECT, REJECTED, SENT_BACK, WAITING, WITHDRAWN,
)
from backend.maintenance.approvals.rules import met
from backend.maintenance.store import GraphStore

INBOX = "approval-inbox"
INBOX_LABEL, WAITS, ABOUT = "ApprovalInbox", "WAITING_APPROVAL", "APPROVAL_FOR"


def _saved(s: GraphStore, org: str, id: str, label: str, props: dict, p: dict) -> None:
    """A group or rule as saved. ``rev`` counts its saves, so two people editing it can't undo each
    other; ``number`` is its place in the order they were made."""
    had = s.node(org, id) or {}
    s.put_node(org, id, label, {**props, "removed": False, "rev": int(had.get("rev") or 0) + 1,
                                "number": had.get("number") or s.count(org, label) + 1, "saved": p["at"],
                                "saved_by": p["by"]})


def _group_saved(s: GraphStore, org: str, p: dict) -> None:
    _saved(s, org, p["id"], "ApprovalGroup", {
        "name": p["name"], "people": [x["uid"] for x in p["people"]],
        "names": {x["uid"]: x["name"] for x in p["people"]}}, p)


def _rule_saved(s: GraphStore, org: str, p: dict) -> None:
    _saved(s, org, p["id"], "ApprovalRule", dict(p["rule"]), p)


def _removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": True, "saved": p["at"], "saved_by": p["by"]})


def _stand_in_set(s: GraphStore, org: str, p: dict) -> None:
    s.put_node(org, p["id"], "ApprovalStandIn", {"person": p["person"], "stand_in": p["stand_in"], "from": p["from"],
                                                 "to": p["to"], "removed": False, "set_by": p["by"], "set": p["at"]})


def _stand_in_removed(s: GraphStore, org: str, p: dict) -> None:
    s.patch_node(org, p["id"], {"removed": True, "removed_by": p["by"], "removed_on": p["on"]})


def _requested(s: GraphStore, org: str, p: dict) -> None:
    steps = [{"asks": x["asks"], "since": p["on"] if i == 0 else None, "done": None}
             for i, x in enumerate(p["steps"])]
    keep = ("kind", "kinds", "facts", "context", "subject", "draft_id", "reason", "rules", "authors", "after",
            "replaces", "through", "sent_by")
    s.put_node(org, p["id"], "ApprovalRequest", {
        **{k: p.get(k) for k in keep}, "number": s.count(org, "ApprovalRequest") + 1,
        "asked_by": p["asked_by"], "on": p["on"], "at": p["at"], "steps": steps, "step": 0,
        "status": WAITING, "answers": [], "reminders": [], "decided": None, "carried": None, "withdrawn": None})
    if s.node(org, INBOX) is None:
        s.put_node(org, INBOX, INBOX_LABEL, {})
    s.put_edge(org, WAITS, INBOX, p["id"])
    for about in p.get("about") or []:
        if s.node(org, about) is not None:
            s.put_edge(org, ABOUT, p["id"], about)


def _ended(s: GraphStore, org: str, id: str, status: str, decided: dict | None, **more) -> None:
    s.patch_node(org, id, {"status": status, "decided": decided, **more})
    s.delete_edge(org, WAITS, INBOX, id)


def _on_to_next(s: GraphStore, org: str, r: dict, everyone: dict, by_id: str, p: dict) -> None:
    """The next step, when every ask of this one has the yeses it needs; after the last, approved."""
    steps, step = [dict(x) for x in r["steps"]], r["step"]
    given = [a for a in r["answers"] if a["answer"] == APPROVE and a["step"] == step and not a.get("late")]
    if not all(met(a, given, everyone.get(a["key"])) for a in steps[step]["asks"]):
        return
    steps[step]["done"] = p["on"]
    if step + 1 < len(steps):
        steps[step + 1]["since"] = p["on"]
        s.patch_node(org, r["id"], {"steps": steps, "step": step + 1})
    else:
        _ended(s, org, r["id"], APPROVED, {"id": by_id, "by": p["by"], "on": p["on"], "at": p["at"]}, steps=steps)


def _answered(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    entry = {"id": p["answer_id"], "answer": p["answer"], "step": p["step"], "asks": p["asks"], "second": p["second"],
             "by": p["by"], "for": p.get("for"), "text": p.get("text") or "", "on": p["on"], "at": p["at"]}
    # Two answers at the same moment: the second finds it decided, or a step further on. It's kept, and changes nothing.
    if r["status"] != WAITING or r["step"] != p["step"]:
        entry["late"] = True
    r["answers"] = [*r["answers"], entry]
    s.patch_node(org, p["id"], {"answers": r["answers"]})
    if entry.get("late"):
        return
    if p["answer"] == APPROVE:
        _on_to_next(s, org, r, p.get("everyone") or {}, p["answer_id"], p)
    else:
        _ended(s, org, p["id"], REJECTED if p["answer"] == REJECT else SENT_BACK,
               {"id": p["answer_id"], "by": p["by"], "on": p["on"], "at": p["at"]})


def _moved_on(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    if r["status"] == WAITING:
        _on_to_next(s, org, r, p.get("everyone") or {}, p["move_id"], p)


def _reminded(s: GraphStore, org: str, p: dict) -> None:
    r = s.node(org, p["id"])
    s.patch_node(org, p["id"], {"reminders": [*r["reminders"], {"step": p["step"], "asked": p["asked"], "on": p["on"]}]})


def _withdrawn(s: GraphStore, org: str, p: dict) -> None:
    if s.node(org, p["id"])["status"] == WAITING:
        _ended(s, org, p["id"], WITHDRAWN, None, withdrawn={"by": p["by"], "on": p["on"], "at": p["at"],
                                                            "reason": p.get("reason") or ""})


def _overtaken(s: GraphStore, org: str, p: dict) -> None:
    if s.node(org, p["id"])["status"] == WAITING:
        _ended(s, org, p["id"], WITHDRAWN, None, withdrawn={"by": p["by"], "on": p["on"], "at": p["at"],
                                                            "reason": p["reason"], "itself": True})


def _finished(s: GraphStore, org: str, p: dict) -> None:
    done = (s.node(org, p["id"]) or {}).get("carried") or {}
    if not done.get("ok"):  # done once is done: a second try that failed doesn't undo it
        s.patch_node(org, p["id"], {"carried": {"ok": p["ok"], "why": p.get("why") or "", "by": p["by"],
                                                "on": p["on"], "at": p["at"]}})


PROJECTORS = {
    "approval_group.saved": _group_saved,
    "approval_group.removed": _removed,
    "approval_rule.saved": _rule_saved,
    "approval_rule.removed": _removed,
    "approval_stand_in.set": _stand_in_set,
    "approval_stand_in.removed": _stand_in_removed,
    "approval.requested": _requested,
    "approval.answered": _answered,
    "approval.moved_on": _moved_on,
    "approval.reminded": _reminded,
    "approval.withdrawn": _withdrawn,
    "approval.overtaken": _overtaken,
    "approval.finished": _finished,
}
