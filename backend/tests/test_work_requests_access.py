"""Who may report a problem, and that somebody who may only view a workspace can write that and nothing else
(maintenance/work_requests.reporter_may, access.Access.report)."""

from __future__ import annotations

import io
import uuid

import mongomock
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.maintenance import captures, photos, runtime
from backend.maintenance.access import ENDED_MSG, PRO_MSG, access_of
from backend.maintenance.core.errors import ReadOnly
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.maintenance.work_requests import MAX_PHOTOS, MAX_WAITING, reporter_may
from backend.services.access import FROZEN_MSG, MEMBER_PRO_MSG
from backend.tests.maintenance_people import (
    ENDED, FREE, LAPSED, LISTED, M, MEMBER_FREE, MEMBER_PRO, OPERATOR, OWNER, PRO, deployment, seed, user_of,
)

TEAM, ORG = "t-live", "team:t-live"


def key() -> str:
    return uuid.uuid4().hex


def jpeg(colour=(200, 60, 40)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (640, 480), colour).save(out, "JPEG")
    return out.getvalue()


def _deployed(monkeypatch, tmp_path, **how):
    d = deployment(monkeypatch, **how)
    monkeypatch.setattr(runtime, "_capture_store", captures.FileCaptureStore(str(tmp_path / "captures")))
    monkeypatch.setattr(runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path / "photos")))
    return d | {"client": TestClient(d["app"], raise_server_exceptions=False)}


@pytest.fixture
def on(monkeypatch, tmp_path):
    d = _deployed(monkeypatch, tmp_path, for_pro=True)
    yield d
    d["app"].dependency_overrides.clear()


def _pump(d, org=ORG, uid=OWNER) -> str:
    return Maintenance(d["store"], org, uid).create_position("Feed pump")["id"]


def _make(d, uid, team, **body):
    return d["client"].post(f"{M}/requests", json={"key": key(), "words": "Seal weeping", **body},
                            headers=d["as_"](uid, team))


def _logged(d, org=ORG) -> list[dict]:
    return [e for e in d["store"].log.since(0) if e["org"] == org]


# ---- who may -------------------------------------------------------------------------------------

@pytest.mark.parametrize("uid,team,for_pro,may,code,why", [
    (PRO, None, True, True, None, None), (OPERATOR, None, True, True, None, None),
    (LISTED, None, True, True, None, None), (OWNER, TEAM, True, True, None, None),
    (MEMBER_PRO, TEAM, True, True, None, None), (MEMBER_FREE, TEAM, True, True, None, None),
    (FREE, None, True, False, "pro_required", PRO_MSG),
    (OWNER, "t-frozen", True, None, None, None),  # not a member of that team
    (MEMBER_PRO, "t-frozen", True, False, "team_frozen", FROZEN_MSG),
    (MEMBER_FREE, "t-frozen", True, False, "team_frozen", FROZEN_MSG),
    (LAPSED, "t-frozen", True, False, "team_frozen", FROZEN_MSG),
    (ENDED, None, True, False, "maintenance_ended", ENDED_MSG),
    (LISTED, None, False, True, None, None), (MEMBER_PRO, TEAM, False, False, None, None),
    (FREE, None, False, False, None, None)])
def test_who_may_report_a_problem(monkeypatch, tmp_path, uid, team, for_pro, may, code, why):
    d = _deployed(monkeypatch, tmp_path, for_pro=for_pro)
    try:
        org = f"team:{team}" if team else uid
        if uid != FREE:
            seed(Maintenance(d["store"], org, uid))  # one whose plan ended reads it all
        before = len(_logged(d, org))
        got = _make(d, uid, team)
        if may:
            assert got.status_code == 200 and got.json()["state"] == "new", got.text
            assert [e["type"] for e in _logged(d, org)[before:]] == ["capture.created", "request.made"]
            assert access_of(user_of(uid), org).report is True
        else:
            assert got.status_code == (403 if may is None else 402 if for_pro else 404), got.text
            assert len(_logged(d, org)) == before and not list((tmp_path / "captures").iterdir())
            if code:
                assert (got.json()["code"], got.json()["detail"]) == (code, why)
            assert may is None or access_of(user_of(uid), org).report is False
    finally:
        d["app"].dependency_overrides.clear()


def test_nobody_signed_in_makes_nothing(on):
    on["as_"](None)
    for path in ("requests", f"requests/{key()}/photos/{key()}"):
        assert on["client"].post(f"{M}/{path}", json={"key": key(), "words": "x"}).status_code == 401
    assert not _logged(on)


def test_the_app_is_told_who_may(on):
    there = on["as_"](MEMBER_FREE, TEAM)
    got = on["client"].get(f"{M}/access", headers=there).json()
    assert (got["report"], got["edit"], got["edit_tree"], got["keep_reports"]) == (True, False, False, False)


# ---- what a member who may only view writes ----------------------------------------------------------

def test_a_viewers_request_changes_nothing_else(on):
    """The graph before and after differ by the request, its photo, and what ties them to the asset."""
    ids = seed(Maintenance(on["store"], ORG, OWNER))
    nodes, edges = on["store"].snapshot(ORG)
    before = len(_logged(on))
    got = _make(on, MEMBER_FREE, TEAM, on_id=ids["position_id"], priority="high").json()
    sent = on["client"].post(f"{M}/requests/{got['id']}/photos/{key()}", content=jpeg(), headers={"X-Workspace-Id": TEAM})
    assert sent.status_code == 200, sent.text
    photo = sent.json()["id"]
    written = _logged(on)[before:]
    assert [e["type"] for e in written] == ["capture.created", "request.made", "photo.added"]
    assert {e["actor"] for e in on["store"].events(ORG, len(written))} == {MEMBER_FREE}
    now_nodes, now_edges = on["store"].snapshot(ORG)
    assert {n[0] for n in now_nodes} - {n[0] for n in nodes} == {got["id"], photo}
    assert [n for n in now_nodes if n[0] not in (got["id"], photo)] == nodes
    added = [e for e in now_edges if e not in edges]
    assert all(e in now_edges for e in edges) and len(added) == 2
    assert all(got["id"] in e for e in added)  # what it's about, and its photo
    assert (got["priority"], got["by"], got["by_name"], got["on"]["id"]) == ("high", MEMBER_FREE, MEMBER_FREE, ids["position_id"])


def test_every_other_event_is_refused_to_a_viewer(on):
    """The right is held under every way in: whatever they get to call, only their own request is written."""
    ids = seed(Maintenance(on["store"], ORG, OWNER))
    mine = _make(on, MEMBER_FREE, TEAM, on_id=ids["position_id"]).json()["id"]
    theirs = _make(on, MEMBER_PRO, TEAM, on_id=ids["position_id"]).json()["id"]
    m = Maintenance(on["store"], ORG, MEMBER_FREE)
    m.read_only, m.may_still = (MEMBER_PRO_MSG, "member_pro_required"), reporter_may
    before = on["store"].event_count(ORG)
    said = {"by": MEMBER_FREE, "by_name": "x", "after": 0, "on": "2026-12-01", "priority": "low", "reason": "x",
            "work_order_id": ids["work_order_id"], "status": "done", "keep": True}
    for type in PROJECTORS:
        # On their own request, on somebody else's, on the asset, and on a job.
        for about in (mine, theirs, ids["position_id"], ids["work_order_id"]):
            payload = {**said, "id": about, "target_id": about, "capture_id": about}
            if type == "photo.added" and about == mine:
                assert reporter_may(m, type, payload)
                continue
            assert not reporter_may(m, type, payload), (type, about)
            with pytest.raises(ReadOnly):
                m._emit(type, payload)
    # A report of a problem, put down to somebody else.
    for by in (OWNER, None, ""):
        with pytest.raises(ReadOnly):
            m._emit("capture.created", {**said, "id": key(), "by": by})
    assert on["store"].event_count(ORG) == before


def test_a_viewer_answers_nothing(on):
    """Not their own request, nor anybody's; and the page's other changes stay shut to them."""
    pump = _pump(on)
    job = Maintenance(on["store"], ORG, OWNER).open_work_order(pump, "Fix it")["id"]
    mine = _make(on, MEMBER_FREE, TEAM, on_id=pump).json()["id"]
    before = _logged(on)
    there, client = on["as_"](MEMBER_FREE, TEAM), on["client"]
    for path, body in ((f"requests/{mine}/job", {}), (f"requests/{mine}/link", {"work_order_id": job}),
                       (f"requests/{mine}/decline", {"reason": "No"}), (f"requests/{mine}/reopen", {}),
                       (f"captures/{mine}/status", {"status": "done"}), (f"captures/{mine}/keep", {"keep": True}),
                       (f"photos?target_id={pump}", {}), ("work-orders", {"position_id": pump, "title": "x"})):
        for approval in ({}, {"X-Approval": "now"}, {"X-Approval": "send"}, {"X-Approval": "gather"}):
            got = client.post(f"{M}/{path}", json=body, headers=there | approval)
            assert (got.status_code, got.json()["code"]) == (402, "member_pro_required"), (path, approval, got.text)
    assert client.delete(f"{M}/captures/{mine}", headers=there).status_code == 402
    assert _logged(on) == before
    # Reading is as it was: the list, one, and what became of theirs.
    assert client.get(f"{M}/requests", headers=there).json()["total"] == 1
    assert client.get(f"{M}/requests/mine", headers=there).json()["requests"][0]["id"] == mine


def test_a_viewers_photo_goes_on_their_own_request_only(on, tmp_path):
    pump = _pump(on)
    mine = _make(on, MEMBER_FREE, TEAM, on_id=pump).json()["id"]
    theirs = _make(on, MEMBER_PRO, TEAM, on_id=pump).json()["id"]
    there, client = on["as_"](MEMBER_FREE, TEAM), on["client"]
    before = _logged(on)
    for id, status in ((theirs, 402), (pump, 404), ("nope", 404)):
        got = client.post(f"{M}/requests/{id}/photos/{key()}", content=jpeg(), headers=there)
        assert got.status_code == status, got.text
    assert client.post(f"{M}/requests/{mine}/photos/{key()}", content=b"not a photo", headers=there).status_code == 422
    assert client.post(f"{M}/requests/{mine}/photos/short", content=jpeg(), headers=there).status_code == 422
    assert _logged(on) == before and not list((tmp_path / "photos").glob("**/*.jpg"))
    # Sent twice, it's one photo; and there's a most.
    same = key()
    assert client.post(f"{M}/requests/{mine}/photos/{same}", content=jpeg(), headers=there).json() == \
        client.post(f"{M}/requests/{mine}/photos/{same}", content=jpeg(), headers=there).json()
    for n in range(MAX_PHOTOS - 1):
        assert client.post(f"{M}/requests/{mine}/photos/{key()}", content=jpeg((n, 9, 9)), headers=there).status_code == 200
    full = client.post(f"{M}/requests/{mine}/photos/{key()}", content=jpeg(), headers=there)
    assert full.status_code == 422 and "at most 10 photos" in full.json()["detail"]
    assert len(client.get(f"{M}/requests/{mine}", headers=there).json()["photos"]) == MAX_PHOTOS


def test_what_they_send_can_name_nobody_elses_workspace(on):
    """An asset of another workspace isn't there, and the same key is another request for each person and place."""
    elsewhere = _pump(on, PRO, PRO)
    got = _make(on, MEMBER_FREE, TEAM, on_id=elsewhere)
    assert got.status_code == 422 and "isn't there any more" in got.json()["detail"] and "Feed pump" not in got.text
    same = key()
    ids = {(_make(on, uid, team, key=same).json()["id"]) for uid, team in ((MEMBER_FREE, TEAM), (MEMBER_PRO, TEAM), (PRO, None))}
    assert len(ids) == 3 and same not in ids
    again = _make(on, MEMBER_FREE, TEAM, key=same, words="Something else").json()
    assert again["id"] in ids and again["words"] == "Seal weeping" and again["created"] is False
    # Neither the words nor the photos of one can be read from the other.
    there = on["as_"](PRO)
    assert on["client"].get(f"{M}/requests/{again['id']}", headers=there).status_code == 404


def test_a_viewer_can_only_have_so_many_waiting(on, monkeypatch):
    monkeypatch.setattr("backend.maintenance.work_requests.MAX_WAITING", 3)
    assert MAX_WAITING == 50
    made = [_make(on, MEMBER_FREE, TEAM).json()["id"] for _ in range(3)]
    full = _make(on, MEMBER_FREE, TEAM)
    assert full.status_code == 422 and "3 requests waiting" in full.json()["detail"]
    assert _make(on, MEMBER_PRO, TEAM).status_code == 200  # nobody else is held up
    on["as_"](OWNER, TEAM)
    assert on["client"].post(f"{M}/requests/{made[0]}/decline", json={"reason": "Fixed"},
                             headers={"X-Workspace-Id": TEAM}).status_code == 200
    assert _make(on, MEMBER_FREE, TEAM).status_code == 200


def test_an_api_token_reports_in_its_own_workspace_only_where_it_may_change_it(on, monkeypatch):
    """The API and the tool act in a person's own workspace, where the narrow right is never needed."""
    from backend.maintenance.runtime import own_maintenance

    for uid in (PRO, ENDED):
        seed(Maintenance(on["store"], uid, uid))
        assert own_maintenance(user_of(uid)).may_still is None
    assert own_maintenance(user_of(ENDED)).read_only


# ---- a read-only account on a self-hosted install -----------------------------------------------------

def _local_accounts(monkeypatch, tmp_path) -> tuple:
    """An install with its own accounts: Ada runs it, Cy may only read, Bea may change things. (each signed in, the
    team's id, {name: account id})"""
    from backend import config, db, local_accounts
    from backend.main import app

    for name, value in (("AUTH_DISABLED", False), ("LOCAL_AUTH", True), ("AUTH_PROVIDER", "local"),
                        ("SESSION_COOKIE_SECURE", False), ("BILLING_ENABLED", False), ("MAINTENANCE_ENABLED", True),
                        ("MAINTENANCE_EMAILS", {"ada@example.org", "cy@example.org", "bea@example.org"})):
        monkeypatch.setattr(config, name, value)
    test_db = mongomock.MongoClient()["reliafy_local_requests"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(runtime, "_store", GraphStore(":memory:", PROJECTORS))
    monkeypatch.setattr(runtime, "_capture_store", captures.FileCaptureStore(str(tmp_path / "captures")))
    monkeypatch.setattr(runtime, "_photo_store", photos.FilePhotoStore(str(tmp_path / "photos")))
    local_accounts.init(test_db)
    ada = TestClient(app)
    ada.post("/api/auth/local/setup", json={"email": "ada@example.org", "password": "correct horse battery", "name": "Ada"})
    team = local_accounts.org_team(test_db)["_id"]
    people = {"ada": ada}
    for name, role in (("cy", "read_only"), ("bea", "member")):
        ada.headers.update({"X-CSRF-Token": ada.cookies.get("reliafy_csrf"), "X-Workspace-Id": team})
        made = ada.post("/api/org/users", json={"email": f"{name}@example.org", "name": name.title(), "role": role}).json()
        people[name] = TestClient(app)
        people[name].post("/api/auth/local/password-link", json={"token": made["link"].split("token=")[1],
                                                                 "password": f"{name}'s own password"})
        people[name].headers.update({"X-CSRF-Token": people[name].cookies.get("reliafy_csrf"), "X-Workspace-Id": team})
    return people, team, {a["email"].split("@")[0]: a["_id"] for a in test_db.local_accounts.find({})}


def test_a_read_only_account_reports_a_problem_and_changes_nothing_else(monkeypatch, tmp_path):
    people, team, uid = _local_accounts(monkeypatch, tmp_path)
    org, (cy, bea) = f"team:{team}", (people["cy"], people["bea"])
    pump = Maintenance(runtime._store, org, uid["bea"]).create_position("Feed pump")["id"]
    got = cy.post(f"{M}/requests", json={"key": key(), "words": "Seal weeping", "on_id": pump})
    assert got.status_code == 200 and got.json()["by_name"] == "Cy", got.text
    mine = got.json()["id"]
    assert cy.post(f"{M}/requests/{mine}/photos/{key()}", content=jpeg()).status_code == 200
    theirs = bea.post(f"{M}/requests", json={"key": key(), "words": "Loose guard"}).json()["id"]
    before = runtime._store.event_count(org)
    for path, body in ((f"requests/{mine}/decline", {"reason": "x"}), (f"requests/{mine}/job", {}),
                       (f"requests/{mine}/reopen", {}), ("work-orders", {"position_id": pump, "title": "x"}),
                       (f"captures/{mine}/status", {"status": "done"}), ("positions", {"name": "x"})):
        assert cy.post(f"{M}/{path}", json=body).status_code == 403, path
    # The account layer lets a photo through; what it goes on is still theirs alone.
    assert cy.post(f"{M}/requests/{theirs}/photos/{key()}", content=jpeg()).status_code == 402
    assert cy.post(f"{M}/requests", json={"key": key(), "words": "x"}, headers={"X-CSRF-Token": ""}).status_code == 403
    assert runtime._store.event_count(org) == before
    assert bea.post(f"{M}/requests/{mine}/decline", json={"reason": "Not ours"}).status_code == 200


@pytest.mark.parametrize("path,may", [
    ("requests", True), ("requests/abc/photos/def", True), ("requests/abc", False), ("requests/abc/job", False),
    ("requests/abc/decline", False), ("requests/abc/photos/def/more", False), ("requests/", False),
    ("work-orders", False), ("photos", False)])
def test_what_a_read_only_account_may_send(path, may):
    from backend import read_only

    assert read_only.account_may(f"{M}/{path}") is may
