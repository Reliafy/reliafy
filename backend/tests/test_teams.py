"""Teams: shared workspaces — membership, scoping, caps, freezing, cascade."""

import matplotlib

matplotlib.use("Agg")

import io
from datetime import datetime, timedelta, timezone

import mongomock
import numpy as np
import pandas as pd
import pytest

A = "user-a"
B = "user-b"
C = "user-c"

USERS = {
    A: {"uid": A, "email": "a@x.com", "name": "A", "email_verified": True},
    B: {"uid": B, "email": "b@x.com", "name": "B", "email_verified": True},
    C: {"uid": C, "email": "c@x.com", "name": "C", "email_verified": True},
}


def _csv() -> bytes:
    rng = np.random.default_rng(7)
    x = np.round(rng.weibull(3.0, 60) * 100, 2)
    buf = io.StringIO()
    pd.DataFrame({"t": x}).to_csv(buf, index=False)
    return buf.getvalue().encode()


@pytest.fixture()
def client(monkeypatch):
    """TestClient against mongomock with billing ON and switchable users."""
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    test_db = mongomock.MongoClient()["reliafy_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)

    tc = TestClient(app)

    def act_as(uid):
        app.dependency_overrides[get_current_user] = lambda: USERS[uid]

    tc.act_as = act_as
    tc.db = test_db
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def _make_pro(db, uid):
    db.users.update_one({"_id": uid}, {"$set": {"plan": "pro", "email": USERS[uid]["email"], "email_lc": USERS[uid]["email"], "email_verified": True}}, upsert=True)


def _register(db, uid):
    """Simulate a prior login so email lookups can find the user."""
    email = USERS[uid]["email"]
    db.users.update_one(
        {"_id": uid},
        {"$set": {"email": email, "email_lc": email, "email_verified": True, "name": USERS[uid]["name"]}},
        upsert=True,
    )


def _create_team(client, name="Crew"):
    r = client.post("/api/teams", json={"name": name})
    assert r.status_code == 200, r.json()
    return r.json()["id"]


def _join(client, tid, uid, owner=A):
    """Invite ``uid`` (as the team owner) and accept as ``uid``; acts as the
    owner again after."""
    client.act_as(owner)
    r = client.post(f"/api/teams/{tid}/members", json={"email": USERS[uid]["email"]})
    assert r.status_code == 200, r.json()
    client.act_as(uid)
    r = client.post(f"/api/teams/invites/{tid}/accept")
    assert r.status_code == 200, r.json()
    client.act_as(owner)


def _save_model(client, tid=None, name="M"):
    headers = {"X-Workspace-Id": tid} if tid else {}
    return client.post(
        "/api/models",
        data={"name": name, "distribution": "weibull", "x": "t"},
        files={"file": ("d.csv", _csv(), "text/csv")},
        headers=headers,
    )


# ---- Creation gate ---------------------------------------------------------------

def test_create_requires_pro(client, monkeypatch):
    from backend import config

    client.act_as(A)
    r = client.post("/api/teams", json={"name": "Crew"})
    assert r.status_code == 402 and r.json()["code"] == "pro_required"

    _make_pro(client.db, A)
    tid = _create_team(client)
    me = client.get("/api/me").json()
    assert [t["id"] for t in me["teams"]] == [tid]
    assert me["teams"][0]["role"] == "owner"

    # Admins bypass the Pro gate.
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"b@x.com"})
    client.act_as(B)
    assert client.post("/api/teams", json={"name": "Ops"}).status_code == 200


# ---- Membership ------------------------------------------------------------------

def test_membership_and_invites(client):
    _make_pro(client.db, A)
    _register(client.db, B)
    client.act_as(A)
    tid = _create_team(client)

    # A registered email is invited, not added: the same answer as for an
    # address with no account, and no member details for the owner.
    r = client.post(f"/api/teams/{tid}/members", json={"email": "B@X.com"})
    assert r.status_code == 200 and r.json() == {"status": "invited", "email": "b@x.com"}
    r_unknown = client.post(f"/api/teams/{tid}/members", json={"email": "c@x.com"})
    assert r_unknown.status_code == 200 and r_unknown.json() == {"status": "invited", "email": "c@x.com"}
    # Duplicate -> 409; self -> 400.
    assert client.post(f"/api/teams/{tid}/members", json={"email": "b@x.com"}).status_code == 409
    assert client.post(f"/api/teams/{tid}/members", json={"email": "c@x.com"}).status_code == 409
    assert client.post(f"/api/teams/{tid}/members", json={"email": "a@x.com"}).status_code == 400
    detail = client.get(f"/api/teams/{tid}").json()
    assert [m["uid"] for m in detail["members"]] == [A]
    assert [(i["email"], i["status"]) for i in detail["invites"]] == [("b@x.com", "pending"), ("c@x.com", "pending")]
    assert all(set(i) == {"email", "status", "invited_at"} for i in detail["invites"])

    # Signing in doesn't join: the invitation waits for an answer.
    client.act_as(B)
    me = client.get("/api/me").json()
    assert me["teams"] == []
    assert [i["team_id"] for i in me["team_invites"]] == [tid]
    assert client.get(f"/api/teams/{tid}").status_code == 404
    assert client.get("/api/models", headers={"X-Workspace-Id": tid}).status_code == 403
    r = client.post(f"/api/teams/invites/{tid}/accept")
    assert r.status_code == 200 and r.json()["role"] == "member"
    assert [t["id"] for t in client.get("/api/me").json()["teams"]] == [tid]
    assert client.get("/api/teams/invites").json()["invites"] == []

    # C has no account yet; once signed in (verified) they can decline.
    client.act_as(C)
    _register(client.db, C)
    assert [i["team_name"] for i in client.get("/api/teams/invites").json()["invites"]] == ["Crew"]
    assert client.post(f"/api/teams/invites/{tid}/decline").status_code == 200
    assert client.post(f"/api/teams/invites/{tid}/accept").status_code == 404
    assert client.get("/api/me").json()["teams"] == []
    client.act_as(A)
    detail = client.get(f"/api/teams/{tid}").json()
    assert detail["invites"] == [] and [m["uid"] for m in detail["members"]] == [A, B]

    # Member can't manage; owner can remove; owner can't leave or be removed.
    client.act_as(B)
    assert client.post(f"/api/teams/{tid}/members", json={"email": "d@x.com"}).status_code == 403
    client.act_as(A)
    assert client.delete(f"/api/teams/{tid}/members/{B}").status_code == 200
    assert client.delete(f"/api/teams/{tid}/members/{A}").status_code == 400
    assert client.post(f"/api/teams/{tid}/leave").status_code == 400
    _join(client, tid, B)
    client.act_as(B)
    assert client.post(f"/api/teams/{tid}/leave").status_code == 200


def test_invite_needs_the_invitees_answer_and_hides_their_details(client):
    _make_pro(client.db, A)
    _make_pro(client.db, B)
    client.act_as(A)
    tid = _create_team(client)
    r = client.post(f"/api/teams/{tid}/members", json={"email": "b@x.com"})
    body = r.json()
    assert "member" not in body and "note" not in body and B not in str(body)
    detail = client.get(f"/api/teams/{tid}").json()
    assert B not in str(detail) and "can_edit" not in str(detail["invites"])

    # Someone else can't answer B's invitation.
    _register(client.db, C)
    client.act_as(C)
    assert client.post(f"/api/teams/invites/{tid}/accept").status_code == 404
    assert client.post(f"/api/teams/invites/{tid}/decline").status_code == 404
    assert client.db.teams.find_one({"_id": tid})["invites"][0]["email"] == "b@x.com"

    # Only the owner and the member themself see a member's plan status.
    client.act_as(B)
    assert client.post(f"/api/teams/invites/{tid}/accept").status_code == 200
    _join(client, tid, C)
    client.act_as(C)
    members = {m["uid"]: m for m in client.get(f"/api/teams/{tid}").json()["members"]}
    assert "can_edit" not in members[B] and "can_edit" not in members[A] and "can_edit" in members[C]
    client.act_as(A)
    members = {m["uid"]: m for m in client.get(f"/api/teams/{tid}").json()["members"]}
    assert members[B]["can_edit"] is True and members[C]["can_edit"] is False


def test_unverified_account_cant_accept(client):
    _make_pro(client.db, A)
    client.act_as(A)
    tid = _create_team(client)
    client.post(f"/api/teams/{tid}/members", json={"email": "b@x.com"})
    USERS[B]["email_verified"] = False
    try:
        client.act_as(B)
        assert client.get("/api/teams/invites").json()["invites"] == []
        assert client.post(f"/api/teams/invites/{tid}/accept").status_code == 403
    finally:
        USERS[B]["email_verified"] = True
    assert [m["uid"] for m in client.db.teams.find_one({"_id": tid})["members"]] == [A]


# ---- Workspace scoping + isolation ------------------------------------------------

def test_team_workspace_scoping(client):
    _make_pro(client.db, A)
    _make_pro(client.db, B)
    client.act_as(A)
    tid = _create_team(client)
    _join(client, tid, B)

    r = _save_model(client, tid)
    assert r.status_code == 200
    mid = r.json()["id"]
    doc = client.db.models.find_one({"_id": mid})
    assert doc["owner_id"] == f"team:{tid}"

    # Both members list it in the team workspace; it's writable there.
    for uid in (A, B):
        client.act_as(uid)
        listed = client.get("/api/models", headers={"X-Workspace-Id": tid}).json()["models"]
        assert [m["id"] for m in listed] == [mid]
        assert listed[0]["read_only"] is False

    # Member (not just owner) can rename team artifacts.
    client.act_as(B)
    assert client.patch(f"/api/models/{mid}", json={"name": "renamed"},
                        headers={"X-Workspace-Id": tid}).status_code == 200

    # Absent from personal lists; samples absent from team lists.
    personal = client.get("/api/models").json()["models"]
    assert mid not in [m["id"] for m in personal]
    team_list = client.get("/api/models", headers={"X-Workspace-Id": tid}).json()["models"]
    assert all(not m["is_sample"] for m in team_list)

    # Deep link from the personal workspace: readable but read-only.
    detail = client.get(f"/api/models/{mid}").json()
    assert detail["read_only"] is True
    assert client.patch(f"/api/models/{mid}", json={"name": "x"}).status_code == 403

    # Non-members: 403 on the header, 404 by id, 404 on the team.
    client.act_as(C)
    assert client.get("/api/models", headers={"X-Workspace-Id": tid}).status_code == 403
    assert client.get(f"/api/models/{mid}").status_code == 404
    assert client.get(f"/api/teams/{tid}").status_code == 404


# ---- Caps -------------------------------------------------------------------------

def test_team_workspace_is_uncapped(client, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "FREE_MAX_MODELS", 1)
    monkeypatch.setattr(config, "FREE_MAX_DATASETS", 10)
    _make_pro(client.db, A)
    _make_pro(client.db, B)
    client.act_as(A)
    tid = _create_team(client)
    _join(client, tid, B)

    # A member saves without limits in the team workspace...
    client.act_as(B)
    assert _save_model(client, tid, name="t1").status_code == 200
    assert _save_model(client, tid, name="t2").status_code == 200
    # ...and team artifacts don't count against their personal caps (Pro
    # accounts are uncapped anyway; the owner_id scoping is what matters).
    assert client.db.models.count_documents({"owner_id": B}) == 0


# ---- Frozen team ------------------------------------------------------------------

def test_frozen_team_is_read_only(client):
    _make_pro(client.db, A)
    _register(client.db, B)
    client.act_as(A)
    tid = _create_team(client)
    _join(client, tid, B)
    assert _save_model(client, tid).status_code == 200
    mid = client.get("/api/models", headers={"X-Workspace-Id": tid}).json()["models"][0]["id"]

    # Owner's Pro lapses.
    client.db.users.update_one(
        {"_id": A},
        {"$set": {"plan_until": datetime.now(timezone.utc) - timedelta(days=1)}},
    )

    client.act_as(B)
    # Reads still work, flagged frozen + read-only.
    assert client.get("/api/teams").json()["teams"][0]["frozen"] is True
    listed = client.get("/api/models", headers={"X-Workspace-Id": tid}).json()["models"]
    assert listed[0]["read_only"] is True
    # Writes are blocked with the dedicated code.
    r = _save_model(client, tid, name="nope")
    assert r.status_code == 402 and r.json()["code"] == "team_frozen"
    r = client.patch(f"/api/models/{mid}", json={"name": "x"}, headers={"X-Workspace-Id": tid})
    assert r.status_code == 402 and r.json()["code"] == "team_frozen"


# ---- Team artifacts compose -------------------------------------------------------

def test_team_rcm_study_reads_team_evidence(client):
    _make_pro(client.db, A)
    client.act_as(A)
    tid = _create_team(client)
    h = {"X-Workspace-Id": tid}

    # Team model -> team RCM study citing it as evidence resolves live.
    mid = _save_model(client, tid).json()["id"]
    sid = client.post("/api/rcm/studies", json={"name": "S"}, headers=h).json()["id"]
    r = client.put(f"/api/rcm/studies/{sid}/tree", headers=h, json={"functions": [
        {"text": "Fn", "failures": [{"text": "FF", "modes": [
            {"text": "M", "consequence": "operational",
             "decision": {"outcome": "rtf", "rtf_basis": "random",
                          "evidence": {"type": "model", "id": mid}}}]}]},
    ]})
    assert r.status_code == 200
    decision = r.json()["functions"][0]["failures"][0]["modes"][0]["decision"]
    assert decision["status"] in ("supported", "contradicted", "inconclusive")
    assert decision.get("artifact_name")  # the team model resolved


def test_team_tracked_items(client):
    _make_pro(client.db, A)
    client.act_as(A)
    tid = _create_team(client)
    h = {"X-Workspace-Id": tid}

    # Tracked items created in the team workspace are team-owned and cascade.
    dm = client.post("/api/degradation/models", headers=h, data={
        "name": "D", "i": "i", "x": "x", "y": "y", "threshold": "8",
    }, files={"file": ("d.csv", _deg_csv(), "text/csv")})
    assert dm.status_code == 200, dm.json()
    dmid = dm.json()["id"]
    item = client.post(f"/api/degradation/models/{dmid}/items", headers=h,
                       json={"name": "unit-1", "measurements": [{"t": 100, "y": 1.0}, {"t": 500, "y": 2.5}]})
    assert item.status_code == 200, item.json()
    assert client.db.tracked_items.find_one({"_id": item.json()["id"]})["owner_id"] == f"team:{tid}"
    assert client.delete(f"/api/degradation/models/{dmid}", headers=h).status_code == 200
    assert client.db.tracked_items.count_documents({"model_id": dmid}) == 0


def _deg_csv() -> bytes:
    rows = []
    rng = np.random.default_rng(3)
    for i in range(6):
        slope = 0.004 + rng.normal(0, 0.0005)
        for t in (200, 800, 1400, 2000):
            rows.append({"i": f"u{i}", "x": t, "y": round(slope * t + rng.normal(0, 0.05), 3)})
    buf = io.StringIO()
    pd.DataFrame(rows).to_csv(buf, index=False)
    return buf.getvalue().encode()


# ---- Delete cascade ---------------------------------------------------------------

def test_team_delete_cascades(client):
    _make_pro(client.db, A)
    client.act_as(A)
    tid = _create_team(client)
    h = {"X-Workspace-Id": tid}
    _save_model(client, tid)
    principal = f"team:{tid}"
    # A team's recurrent-event models go with it too (#89).
    client.db.recurrent_models.insert_one({"_id": "rm-team", "owner_id": principal, "name": "R"})
    assert client.db.models.count_documents({"owner_id": principal}) == 1
    assert client.db.datasets.count_documents({"owner_id": principal}) == 1

    # And its RCM studies.
    assert client.post("/api/rcm/studies", json={"name": "S"}, headers=h).status_code == 200
    assert client.db.rcm_studies.count_documents({"owner_id": principal}) == 1

    assert client.delete(f"/api/teams/{tid}").status_code == 200
    for coll in ("models", "datasets", "rcm_studies", "recurrent_models"):
        assert client.db[coll].count_documents({"owner_id": principal}) == 0
    assert client.get("/api/teams").json()["teams"] == []
    # The workspace header is now invalid.
    assert client.get("/api/models", headers=h).status_code == 403


# ---- Pro-only editing --------------------------------------------------------------

def test_free_members_are_view_only(client):
    _make_pro(client.db, A)
    _register(client.db, B)  # B stays free
    client.act_as(A)
    tid = _create_team(client)
    _join(client, tid, B)
    mid = _save_model(client, tid).json()["id"]

    client.act_as(B)
    h = {"X-Workspace-Id": tid}
    # Reads work, flagged view-only.
    listed = client.get("/api/models", headers=h).json()["models"]
    assert listed[0]["read_only"] is True
    assert client.get("/api/teams").json()["teams"][0]["can_edit"] is False
    # Writes are blocked with the upgrade nudge.
    r = _save_model(client, tid, name="nope")
    assert r.status_code == 402 and r.json()["code"] == "member_pro_required"
    r = client.patch(f"/api/models/{mid}", json={"name": "x"}, headers=h)
    assert r.status_code == 402 and r.json()["code"] == "member_pro_required"
    # Personal workspace is unaffected.
    assert _save_model(client, name="own").status_code == 200

    # Upgrading unlocks editing.
    _make_pro(client.db, B)
    assert client.patch(f"/api/models/{mid}", json={"name": "renamed"}, headers=h).status_code == 200


def test_free_members_edit_when_billing_disabled(client, monkeypatch):
    from backend import config

    _make_pro(client.db, A)
    _register(client.db, B)
    client.act_as(A)
    tid = _create_team(client)
    _join(client, tid, B)

    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    client.act_as(B)
    assert _save_model(client, tid).status_code == 200


# ---- Handing the team to another member --------------------------------------------

@pytest.fixture()
def sent(monkeypatch):
    """The emails that would go out."""
    from backend.services import email

    out = []
    monkeypatch.setattr(email, "send", lambda to, subject, body, **kw: out.append({"to": to, "subject": subject, "body": body}))
    return out


def _team_of(client, *members, pro=(A,), name="Crew"):
    """A's team with ``members`` in it; those in ``pro`` have Pro."""
    for uid in (A, *members):
        (_make_pro if uid in pro else _register)(client.db, uid)
    client.act_as(A)
    tid = _create_team(client, name)
    for uid in members:
        _join(client, tid, uid)
    return tid


def _offer(client, tid, to):
    return client.post(f"/api/teams/{tid}/offer", json={"member_uid": to})


def _owners(client, tid):
    """The team's owner, and every member whose role is owner."""
    team = client.db.teams.find_one({"_id": tid})
    return team["owner_uid"], [m["uid"] for m in team["members"] if m["role"] == "owner"]


def test_owner_hands_the_team_over_and_leaves(client, sent):
    tid = _team_of(client, B, C, pro=(A, B))
    mid = _save_model(client, tid).json()["id"]
    before = client.db.models.find_one({"_id": mid})
    sent.clear()

    # The offer: the owner sees it waiting, and is still the owner.
    r = _offer(client, tid, B)
    assert r.status_code == 200, r.json()
    assert r.json()["offer"] == {"to": B, "to_name": "B", "offered_by": "A", "read_only": False,
                                 "offered_at": r.json()["offer"]["offered_at"]}
    assert r.json()["role"] == "owner" and _owners(client, tid) == (A, [A])
    assert [m["to"] for m in sent] == ["b@x.com"] and "A asks you to be the owner of Crew" in sent[0]["subject"]
    assert "read-only" not in sent[0]["body"]

    # The member sees it where invitations are, and on the team; the third member doesn't.
    client.act_as(B)
    waiting = client.get("/api/teams/invites").json()
    assert waiting["invites"] == []
    assert [(o["team_id"], o["team_name"], o["offered_by"], o["read_only"]) for o in waiting["offers"]] == [
        (tid, "Crew", "A", False)]
    me = client.get("/api/me").json()
    assert me["team_offers"] == waiting["offers"] and me["teams"][0]["role"] == "member"
    assert client.get(f"/api/teams/{tid}").json()["offer"]["to"] == B
    client.act_as(C)
    assert client.get("/api/teams/invites").json()["offers"] == []
    assert client.get(f"/api/teams/{tid}").json()["offer"] is None

    # Accepted: one owner, everyone still in, nothing moved.
    client.act_as(B)
    r = client.post(f"/api/teams/{tid}/offer/accept")
    assert r.status_code == 200 and r.json()["role"] == "owner"
    assert _owners(client, tid) == (B, [B])
    team = client.get(f"/api/teams/{tid}").json()
    assert [(m["uid"], m["role"]) for m in team["members"]] == [(A, "member"), (B, "owner"), (C, "member")]
    assert team["offer"] is None and client.get("/api/teams/invites").json()["offers"] == []
    assert client.db.models.find_one({"_id": mid}) == before
    assert sent[-1]["to"] == "a@x.com" and "B is now the owner of Crew" in sent[-1]["subject"]

    # The new owner runs the team; the old one doesn't, and can leave.
    assert client.patch(f"/api/teams/{tid}", json={"name": "Crew 2"}).status_code == 200
    assert client.post(f"/api/teams/{tid}/leave").status_code == 400
    client.act_as(A)
    assert client.get("/api/teams").json()["teams"][0]["role"] == "member"
    assert client.patch(f"/api/teams/{tid}", json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/teams/{tid}").status_code == 403
    assert _offer(client, tid, C).status_code == 403
    assert client.post(f"/api/teams/{tid}/leave").status_code == 200
    assert client.get(f"/api/models/{mid}").status_code == 404
    client.act_as(B)
    assert [m["uid"] for m in client.get(f"/api/teams/{tid}").json()["members"]] == [B, C]
    assert client.get(f"/api/models/{mid}", headers={"X-Workspace-Id": tid}).json()["read_only"] is False
    assert client.patch(f"/api/models/{mid}", json={"name": "Mine now"}, headers={"X-Workspace-Id": tid}).status_code == 200


def test_only_the_member_asked_can_answer_an_offer(client, sent):
    tid = _team_of(client, B)
    _register(client.db, C)
    assert _offer(client, tid, B).status_code == 200
    _join(client, tid, C)
    sent.clear()
    # The owner themself, and another member; then someone outside the team.
    for uid in (A, C):
        client.act_as(uid)
        for answer in ("accept", "decline"):
            assert client.post(f"/api/teams/{tid}/offer/{answer}").status_code == 404
    client.act_as(C)
    assert client.delete(f"/api/teams/{tid}/offer").status_code == 403
    assert client.post(f"/api/teams/{tid}/leave").status_code == 200
    assert client.post(f"/api/teams/{tid}/offer/accept").status_code == 404
    assert client.delete(f"/api/teams/{tid}/offer").status_code == 404
    # The member asked, but with an address that isn't verified: not shown or answered.
    USERS[B]["email_verified"] = False
    try:
        client.act_as(B)
        assert client.get("/api/teams/invites").json()["offers"] == []
        for answer in ("accept", "decline"):
            assert client.post(f"/api/teams/{tid}/offer/{answer}").status_code == 403
    finally:
        USERS[B]["email_verified"] = True
    assert _owners(client, tid) == (A, [A]) and sent == []
    assert client.post(f"/api/teams/{tid}/offer/accept").status_code == 200


def test_an_offer_declined_or_taken_back_changes_nothing(client, sent):
    tid = _team_of(client, B, C)
    assert _offer(client, tid, B).status_code == 200
    # One at a time, and never to yourself or somebody who isn't in the team.
    r = _offer(client, tid, C)
    assert r.status_code == 409 and "already offered this team to B" in r.json()["detail"]
    assert _offer(client, tid, B).status_code == 409
    assert _offer(client, tid, A).status_code == 409
    assert _offer(client, tid, "user-z").status_code == 404

    client.act_as(B)
    assert client.post(f"/api/teams/{tid}/offer/decline").status_code == 200
    assert sent[-1]["to"] == "a@x.com" and "B declined" in sent[-1]["subject"]
    assert client.post(f"/api/teams/{tid}/offer/accept").status_code == 404
    client.act_as(A)
    assert client.get(f"/api/teams/{tid}").json()["offer"] is None and _owners(client, tid) == (A, [A])

    # Taken back: the member can't accept it any more, and another can be asked.
    assert _offer(client, tid, B).status_code == 200
    assert client.delete(f"/api/teams/{tid}/offer").status_code == 200
    assert client.delete(f"/api/teams/{tid}/offer").status_code == 409
    client.act_as(B)
    assert client.get("/api/teams/invites").json()["offers"] == []
    r = client.post(f"/api/teams/{tid}/offer/accept")
    assert r.status_code == 404 and "taken back" in r.json()["detail"]
    client.act_as(A)
    assert _offer(client, tid, C).status_code == 200
    assert _owners(client, tid) == (A, [A])


def test_an_offer_ends_when_the_member_goes(client, sent):
    tid = _team_of(client, B, C)
    # Removed by the owner.
    _offer(client, tid, B)
    assert client.delete(f"/api/teams/{tid}/members/{B}").status_code == 200
    assert client.get(f"/api/teams/{tid}").json()["offer"] is None
    client.act_as(B)
    assert client.get("/api/teams/invites").json()["offers"] == []
    assert client.post(f"/api/teams/{tid}/offer/accept").status_code == 404
    # Back in the team, it isn't waiting for them again.
    _join(client, tid, B)
    client.act_as(B)
    assert client.get("/api/teams/invites").json()["offers"] == []
    # Leaving ends it too; somebody else leaving doesn't.
    client.act_as(A)
    assert _offer(client, tid, B).status_code == 200
    client.act_as(C)
    client.post(f"/api/teams/{tid}/leave")
    client.act_as(B)
    assert len(client.get("/api/teams/invites").json()["offers"]) == 1
    assert client.post(f"/api/teams/{tid}/leave").status_code == 200
    assert "offer" not in client.db.teams.find_one({"_id": tid})
    assert _owners(client, tid) == (A, [A])


def _meanwhile(monkeypatch, db, change):
    """Make ``change()`` happen between the next read of a team and the write
    that follows it, once."""
    from backend.services import teams

    real, waiting = teams.get_team, [change]

    def get_team(*args):
        team = real(*args)
        if waiting:
            waiting.pop()()
        return team

    monkeypatch.setattr(teams, "get_team", get_team)


def test_answers_that_cross_leave_one_owner(client, monkeypatch, sent):
    from backend.services import billing, teams

    db = client.db

    def handed(change):
        """A fresh team offered to B, who accepts as ``change`` happens."""
        tid = _team_of(client, B, C)
        assert _offer(client, tid, B).status_code == 200
        with monkeypatch.context() as m:
            _meanwhile(m, db, lambda: change(tid))
            client.act_as(B)
            r = client.post(f"/api/teams/{tid}/offer/accept")
        client.act_as(A)
        return tid, r

    # Taken back, or offered to somebody else instead, while it's being accepted.
    tid, r = handed(lambda t: teams.take_back_offer(db, db.teams.find_one({"_id": t})))
    assert r.status_code == 404 and _owners(client, tid) == (A, [A])

    def offered_elsewhere(t):
        teams.take_back_offer(db, db.teams.find_one({"_id": t}))
        teams.offer_team(db, db.teams.find_one({"_id": t}), C, USERS[A], billing)

    tid, r = handed(offered_elsewhere)
    assert r.status_code == 404 and _owners(client, tid) == (A, [A])
    assert db.teams.find_one({"_id": tid})["offer"]["to"] == C

    # The member removed.
    tid, r = handed(lambda t: teams.remove_member(db, db.teams.find_one({"_id": t}), B))
    assert r.status_code == 404 and _owners(client, tid) == (A, [A])

    # Accepted twice at once (two tabs): the second finds it answered.
    tid, r = handed(lambda t: teams.accept_team(db, t, USERS[B], billing))
    assert r.status_code == 404 and _owners(client, tid) == (B, [B])

    # Somebody else leaves at that moment: it's read again, and they stay out.
    tid, r = handed(lambda t: teams.leave_team(db, db.teams.find_one({"_id": t}), C))
    assert r.status_code == 200 and _owners(client, tid) == (B, [B])
    assert [m["uid"] for m in db.teams.find_one({"_id": tid})["members"]] == [A, B]


def test_what_the_old_owner_does_as_its_accepted(client, monkeypatch, sent):
    """The owner's own request, read just before the member accepts."""
    from backend.services import billing, teams

    db = client.db

    def crossed(request):
        tid = _team_of(client, B, C)
        _save_model(client, tid)
        assert _offer(client, tid, B).status_code == 200
        with monkeypatch.context() as m:
            _meanwhile(m, db, lambda: teams.accept_team(db, tid, USERS[B], billing))
            r = request(f"/api/teams/{tid}")
        assert r.status_code == 409, r.json()
        assert _owners(client, tid) == (B, [B])
        assert db.models.count_documents({"owner_id": f"team:{tid}"}) == 1

    crossed(lambda team: client.delete(f"{team}/members/{B}"))
    crossed(lambda team: client.delete(f"{team}/offer"))
    crossed(lambda team: client.delete(team))


def test_read_only_line_follows_the_new_owners_pro(client, sent, monkeypatch):
    from backend import config

    def said(read_only):
        """What the offer says to both, and what the emails say."""
        client.act_as(A)
        assert client.get(f"/api/teams/{tid}").json()["offer"]["read_only"] is read_only
        client.act_as(B)
        assert client.get("/api/teams/invites").json()["offers"][0]["read_only"] is read_only
        assert client.get(f"/api/teams/{tid}").json()["offer"]["read_only"] is read_only

    # Without Pro: said to both first, and allowed.
    tid = _team_of(client, B)
    assert _offer(client, tid, B).json()["offer"]["read_only"] is True
    assert "This team will be read-only until you have Pro." in sent[-1]["body"]
    said(True)
    # The answer is worked out when it's asked, not when it was offered.
    _make_pro(client.db, B)
    said(False)
    client.db.users.update_one({"_id": B}, {"$set": {"plan": "free"}})
    said(True)
    # An operator, or billing off (a self-hosted install): never read-only.
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"b@x.com"})
    said(False)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    said(False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)

    assert client.post(f"/api/teams/{tid}/offer/accept").json()["frozen"] is True
    assert "read-only until B has Pro" in sent[-1]["body"]
    # Read-only for everyone, the old owner on Pro too, until the new owner has Pro.
    client.act_as(A)
    r = _save_model(client, tid)
    assert r.status_code == 402 and r.json()["code"] == "team_frozen" and "until its owner has Pro" in r.json()["detail"]
    _make_pro(client.db, B)
    assert _save_model(client, tid).status_code == 200


def test_a_new_owner_sees_the_invitations_already_sent(client, sent):
    tid = _team_of(client, B)
    client.post(f"/api/teams/{tid}/members", json={"email": "c@x.com"})
    _offer(client, tid, B)
    client.act_as(B)
    assert client.post(f"/api/teams/{tid}/offer/accept").status_code == 200
    assert [i["email"] for i in client.get(f"/api/teams/{tid}").json()["invites"]] == ["c@x.com"]
    # It says who sent it while they're in the team, then who owns the team; it still works.
    client.act_as(C)
    assert client.get("/api/teams/invites").json()["invites"][0]["invited_by"] == "A"
    client.act_as(A)
    client.post(f"/api/teams/{tid}/leave")
    client.act_as(C)
    assert client.get("/api/teams/invites").json()["invites"][0]["invited_by"] == "B"
    assert client.post(f"/api/teams/invites/{tid}/accept").status_code == 200


def test_offers_count_with_the_invitations_sent(client, sent, monkeypatch):
    from backend.services import teams

    tid = _team_of(client, B)
    monkeypatch.setattr(teams, "INVITES_PER_TEAM", 3)  # one invitation so far
    for _ in range(2):
        assert _offer(client, tid, B).status_code == 200
        assert client.delete(f"/api/teams/{tid}/offer").status_code == 200
    sent.clear()
    r = _offer(client, tid, B)
    assert r.status_code == 429 and "offers" in r.json()["detail"]
    assert sent == [] and client.get(f"/api/teams/{tid}").json()["offer"] is None


def test_an_offer_is_only_emailed_to_a_verified_address(client, sent):
    tid = _team_of(client, B)
    sent.clear()
    client.db.users.update_one({"_id": B}, {"$set": {"email_verified": False}})
    assert _offer(client, tid, B).status_code == 200
    assert [m["to"] for m in sent] == [""]
    client.db.users.update_one({"_id": A}, {"$set": {"email_verified": False}})
    client.act_as(B)
    assert client.post(f"/api/teams/{tid}/offer/decline").status_code == 200
    assert [m["to"] for m in sent] == ["", ""]


def test_the_organisations_team_isnt_handed_over_here(client):
    tid = _team_of(client, B)
    client.db.teams.update_one({"_id": tid}, {"$set": {"organisation": True}})
    r = _offer(client, tid, B)
    assert r.status_code == 409 and "administrators" in r.json()["detail"]
