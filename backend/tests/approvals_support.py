"""What the approval tests share: a team of made-up people, a Maintenance acting as one of them, and
drafts of plan changes to send."""

from __future__ import annotations

from datetime import date

from backend.maintenance import service
from backend.maintenance.approvals import people
from backend.maintenance.service import PROJECTORS, Maintenance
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

    def system(self) -> Maintenance:
        """Reliafy's own work, which no rule holds: for what changes meanwhile."""
        m = self.acting("scheduler")
        m.system = True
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


def change(task_id: str, **fields) -> dict:
    """One change to a task, as a draft or a call to the tool holds it."""
    return {"do": "tasks.update", "args": {"task_id": task_id, **fields}}


class Drafts:
    """Drafts of plan changes, to be sent for approval."""

    def __init__(self, crew: Crew):
        self.crew = crew

    def open(self, *changes, by: str = "alex", title: str = "A draft") -> str:
        """A draft of these changes; its id."""
        return self.crew.on(by).open_draft(title, list(changes))["id"]

    def state(self, draft_id: str) -> tuple:
        node = self.crew.store.node(ORG, draft_id)
        return node["status"], node.get("approval_id")

    @property
    def issued(self) -> list[tuple]:
        """What was issued: (the draft, the request it was approved on, who asked for it)."""
        return [(e["payload"]["id"], e["payload"]["approval_id"], e["payload"]["by"])
                for e in self.crew.store.log.since(0) if e["type"] == "plan_draft.issued"]
