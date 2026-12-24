"""What the approval tests share: a team of made-up people, a Maintenance acting as one of them, and
drafts of plan changes to send."""

from __future__ import annotations

import contextlib
from datetime import date

import mongomock
import pytest
from fastapi.testclient import TestClient

from backend.maintenance import service
from backend.maintenance.approvals import gate, people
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


@contextlib.contextmanager
def asking(reason="", now=False):
    """The same change made again by someone told it needs approval, saying to send it, or do it now."""
    token = gate.ASKING.set(gate.Asking(reason=reason, now=now))
    try:
        yield gate.ASKING.get()
    finally:
        gate.ASKING.reset(token)


def sent(do, reason="No crew that week") -> dict:
    """The request a change made this way becomes."""
    with asking(reason), pytest.raises(gate.Sent) as going:
        do()
    return going.value.request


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


# ---- the same on the real app ----------------------------------------------------------------------

PEOPLE = ("dana", "alex", "eli", "fay")  # dana owns the team


def on_the_app(monkeypatch):
    """A team on the real app (a fixture's body): each person signs in with their own ID token (the check
    of it is stood in for), and has an API token. Fay has a Free account, so she can only view."""
    from backend import auth, config, db
    from backend.main import app
    from backend.maintenance import mcp_tools, runtime
    from backend.services import email_trust, tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {f"{p}@example.org" for p in PEOPLE})
    test_db = mongomock.MongoClient()["reliafy_approvals"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(runtime, "_store", GraphStore(":memory:", PROJECTORS))
    email_trust.clear_cache()
    for p in (*PEOPLE, "gus"):
        test_db.users.insert_one({"_id": p, "email": f"{p}@example.org", "name": p.title(), "email_verified": True,
                                  "plan": "free" if p == "fay" else "pro"})
    test_db.teams.insert_one({"_id": "t1", "name": "Plant team", "owner_uid": "dana", "members": [
        {"uid": p, "email": f"{p}@example.org", "name": p.title(), "role": "owner" if p == "dana" else "member"}
        for p in (*PEOPLE, "gus")]})
    monkeypatch.setattr(auth, "_verified_claims", lambda token: {
        "uid": token[3:], "email": f"{token[3:]}@example.org", "name": token[3:].title(), "email_verified": True})
    mcp_tools.register()

    class Web:
        client, db, store = TestClient(app, raise_server_exceptions=False), test_db, runtime._store
        org = "team:t1"

        @staticmethod
        def token(uid):
            return tokens.create_token(test_db, uid, "script")["token"]

        def call(self, method, path, uid, body=None, bearer=None, workspace="t1", **more):
            headers = {"Authorization": f"Bearer {bearer or f'id-{uid}'}", **more.pop("headers", {})}
            if workspace:
                headers["X-Workspace-Id"] = workspace
            return self.client.request(method, path, headers=headers, **({"json": body} | more))

        def m(self, uid="alex"):
            return Maintenance(self.store, self.org, uid, limited=False)

        def system(self):
            m = self.m("scheduler")
            m.system = True
            return m

        def rule(self, what, people=("eli", "fay"), **options):
            """The owner's rule, with one step asking any of these people."""
            rule = {"what": [what] if isinstance(what, str) else what, "steps": [{"people": list(people)}], **options}
            r = self.call("POST", "/api/maintenance/approvals/rules", "dana", {"rule": rule})
            assert r.status_code == 200, r.text
            return r.json()["rules"][-1]["id"]

        def tools_in_the_team(self):
            """The maintenance tool acts on the caller's own workspace, which has no rules: have it act on
            the team's, so what it does with them is tried through the calls people make."""
            from backend.maintenance.apply import ACTIVE_M
            from backend.maintenance.mcp_tools import shared

            mine = shared.m_for
            monkeypatch.setattr(shared, "m_for", lambda ctx: ACTIVE_M.get() or self.m(mine(ctx).actor))

        def events(self):
            self.store.sync()
            return [(e["type"], e["payload"]) for e in self.store.log.since(0) if e["org"] == self.org]

    yield Web()
    mcp_tools.unregister()
