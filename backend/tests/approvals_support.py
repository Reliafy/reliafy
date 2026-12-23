"""What the approval tests share: a team of made-up people, a Maintenance acting as one of them, and a
small stand-in for drafts of plan changes."""

from __future__ import annotations

from datetime import date

from backend.maintenance import service
from backend.maintenance.approvals import people
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "team:plant"


class Crew:
    """A team whose people can be added, dropped or switched off, and a clock the test sets."""

    def __init__(self, monkeypatch, names, admins=("Dana",), today="2027-01-03"):
        self.store, self.day, self.mp = GraphStore(":memory:", PROJECTORS), today, monkeypatch
        self.people = {n.lower(): {"uid": n.lower(), "name": n, "email": f"{n.lower()}@example.org",
                                   "role": "owner" if n in admins else "member", "can_change": True,
                                   "can_answer": True, "why_not": None} for n in names}
        monkeypatch.setattr(service.time_zones, "today", lambda name=None: date.fromisoformat(self.day))
        monkeypatch.setattr(people, "team_of", lambda org: people.Team("plant", "Plant team", dict(self.people))
                            if org == ORG else None)

    def acting(self, uid: str, org: str = ORG) -> Maintenance:
        """Someone acting with nobody signed in on screen: a script, an agent, the daily run."""
        return Maintenance(self.store, org, uid, limited=False)

    def on(self, uid: str) -> Maintenance:
        """Someone signed in to the app."""
        m = self.acting(uid)
        m.signed_in = {"uid": uid, "name": uid.title()}
        return m

    def task(self, task_id: str) -> dict:
        return self.acting("alex").explain_task(task_id)["task"]

    def leaves(self, uid: str) -> None:
        self.people.pop(uid)

    def switch_off(self, uid: str) -> None:
        self.people[uid] = {**self.people[uid], "can_answer": False, "why_not": "Their account is disabled."}

    def same_after_rebuild(self) -> None:
        before = self.store.snapshot()
        self.store.rebuild()
        assert self.store.snapshot() == before

    def group(self, name: str, *uids: str) -> str:
        return self.on("dana").save_approval_group(name, list(uids))["id"]

    def rule(self, what, steps, when=None, **options) -> str:
        """A rule from the owner. ``steps``: [(group id or [uids], need)]."""
        rows = [{**({"group_id": who} if isinstance(who, str) else {"people": who}), "need": need}
                for who, need in steps]
        rule = {"what": [what] if isinstance(what, str) else what, "when": when or {}, "steps": rows, **options}
        return self.on("dana").save_approval_rule(rule)["id"]


class Drafts:
    """Drafts of plan changes, as approvals use them: a list of changes issued whole, or not at all."""

    def __init__(self, monkeypatch):
        self.changes, self.touches, self.state, self.issued, drafts = {}, {}, {}, [], self

        def issue_draft(m, draft_id, approval_id=None):
            if draft_id not in drafts.changes:
                raise Invalid("That draft isn't there any more.")
            if not m.approval_allows(approval_id, "plan_change", draft_id=draft_id):
                raise Invalid("That approval isn't for this draft.")
            for change in drafts.changes[draft_id]:
                change(m._rehearsal())  # all of it is tried before any of it is written
            for change in drafts.changes[draft_id]:
                change(m)
            drafts.issued.append((draft_id, approval_id, m.actor))
            return {"id": draft_id}

        def mark_draft_sent(m, draft_id, approval_id=None, note=""):
            if drafts.state.get(draft_id) != "open":
                raise Invalid("There's no open draft to send.")
            drafts.state[draft_id] = ("sent", approval_id)

        def return_draft(m, draft_id, note=""):
            if drafts.state[draft_id] == "open":
                raise Invalid("Only a draft waiting for approval can be sent back.")
            drafts.state[draft_id] = "open"

        for name, method in {"issue_draft": issue_draft, "mark_draft_sent": mark_draft_sent, "return_draft": return_draft,
                             "draft": lambda m, draft_id: {"id": draft_id, "changes": [draft_id]},
                             "draft_context": lambda m, changes: drafts.touches[changes[0]]}.items():
            monkeypatch.setattr(Maintenance, name, method, raising=False)

    def open(self, draft_id: str, *changes, touches=None) -> str:
        """A draft of these changes, each ``f(m)``; ``touches``: its context (nothing in particular)."""
        self.changes[draft_id], self.touches[draft_id], self.state[draft_id] = list(changes), touches or {}, "open"
        return draft_id
