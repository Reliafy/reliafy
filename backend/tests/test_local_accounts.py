"""Local accounts (AUTH_PROVIDER=local): sign-in, sessions, CSRF, roles, the
first administrator and the organisation page's API."""

import mongomock
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def local(monkeypatch):
    from backend import config, db, local_accounts
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "LOCAL_AUTH", True)
    monkeypatch.setattr(config, "AUTH_PROVIDER", "local")
    monkeypatch.setattr(config, "SESSION_COOKIE_SECURE", False)
    test_db = mongomock.MongoClient()["reliafy_local"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    local_accounts.init(test_db)
    client = TestClient(app)
    client.db = test_db
    return client


def _setup(client, email="admin@example.org", password="correct horse battery"):
    r = client.post("/api/auth/local/setup", json={"email": email, "password": password, "name": "Ada"})
    assert r.status_code == 200, r.text
    return r


def _csrf(client):
    return {"X-CSRF-Token": client.cookies.get("reliafy_csrf")}


def test_routes_are_absent_without_local_accounts(monkeypatch):
    from backend import config
    from backend.main import app

    monkeypatch.setattr(config, "LOCAL_AUTH", False)
    c = TestClient(app)
    assert c.get("/api/auth/local/status").status_code == 404
    assert c.get("/api/org/users").status_code == 404


def test_first_admin_setup_then_setup_closes(local):
    assert local.get("/api/auth/local/status").json()["setup_needed"] is True
    r = _setup(local)
    assert r.json()["user"]["role"] == "admin"
    assert local.cookies.get("reliafy_session")
    assert local.get("/api/auth/local/status").json()["setup_needed"] is False
    again = local.post("/api/auth/local/setup", json={"email": "x@example.org", "password": "another password 1"})
    assert again.status_code == 409


def test_first_admin_from_env(monkeypatch):
    from backend import config, local_accounts

    db = mongomock.MongoClient()["envadmin"]
    monkeypatch.setattr(config, "LOCAL_ADMIN_EMAIL", "Boss@Example.org")
    monkeypatch.setattr(config, "LOCAL_ADMIN_PASSWORD", "a long enough password")
    local_accounts.init(db)
    acct = db.local_accounts.find_one({"email_lc": "boss@example.org"})
    assert acct["role"] == "admin" and acct["password_hash"].startswith("$argon2id$")
    assert "a long enough password" not in str(acct)
    # The organisation team exists with them in it.
    team = local_accounts.org_team(db)
    assert team and team["members"][0]["uid"] == acct["_id"]
    # Running again doesn't make a second one.
    local_accounts.init(db)
    assert db.local_accounts.count_documents({}) == 1


def test_sign_in_out_and_wrong_password(local):
    _setup(local)
    local.post("/api/auth/local/logout")
    assert local.get("/api/auth/local/session").status_code == 401
    bad = local.post("/api/auth/local/login", json={"email": "admin@example.org", "password": "nope nope nope"})
    assert bad.status_code == 401
    ok = local.post("/api/auth/local/login", json={"email": "ADMIN@example.org", "password": "correct horse battery"})
    assert ok.status_code == 200
    me = local.get("/api/me").json()
    assert me["email"] == "admin@example.org" and me["org_role"] == "admin"


def test_login_needs_json(local):
    _setup(local)
    r = local.post("/api/auth/local/login", data={"email": "admin@example.org", "password": "correct horse battery"})
    assert r.status_code == 415


def test_changes_need_the_csrf_token(local):
    _setup(local)
    # No header: refused.
    r = local.post("/api/teams", json={"name": "T"})
    assert r.status_code == 403 and "reload" in r.json()["detail"]
    # With it: allowed.
    r = local.post("/api/teams", json={"name": "T"}, headers=_csrf(local))
    assert r.status_code == 200


def test_admin_adds_people_with_a_link_or_a_temporary_password(local):
    _setup(local)
    r = local.post("/api/org/users", json={"email": "bea@example.org", "name": "Bea", "role": "member"},
                   headers=_csrf(local))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["link"].startswith("http") and "/set-password?token=" in body["link"]
    assert body["emailed"] is False  # no SMTP
    token = body["link"].split("token=")[1]

    r2 = local.post("/api/org/users", json={"email": "cy@example.org", "role": "read_only", "method": "password"},
                    headers=_csrf(local))
    temp = r2.json()["temporary_password"]
    assert len(temp) == 19

    users = local.get("/api/org/users").json()["users"]
    assert {u["email"] for u in users} == {"admin@example.org", "bea@example.org", "cy@example.org"}
    assert all("password_hash" not in u for u in users)

    # Bea follows her link in another browser and is signed in.
    bea = TestClient(local.app)
    assert bea.get(f"/api/auth/local/password-link?token={token}").json()["email"] == "bea@example.org"
    r = bea.post("/api/auth/local/password-link", json={"token": token, "password": "bea's own password"})
    assert r.status_code == 200
    assert bea.get("/api/me").json()["email"] == "bea@example.org"
    # The link works once.
    assert bea.post("/api/auth/local/password-link", json={"token": token, "password": "another one 123"}).status_code == 410

    # Everyone shares the organisation's workspace.
    teams = bea.get("/api/me").json()["teams"]
    assert len(teams) == 1 and teams[0]["organisation"] is True

    # Cy signs in with the temporary password and must choose a new one first.
    cy = TestClient(local.app)
    assert cy.post("/api/auth/local/login", json={"email": "cy@example.org", "password": temp}).status_code == 200
    assert cy.get("/api/auth/local/session").json()["user"]["must_change_password"] is True
    blocked = cy.post("/api/teams", json={"name": "X"}, headers=_csrf(cy))
    assert blocked.status_code == 403
    r = cy.post("/api/auth/local/password", json={"current": temp, "new": "cy's chosen password"}, headers=_csrf(cy))
    assert r.status_code == 200
    assert cy.get("/api/auth/local/session").json()["user"]["must_change_password"] is False


def test_read_only_people_can_view_but_not_save(local):
    _setup(local)
    temp = local.post("/api/org/users", json={"email": "ro@example.org", "role": "read_only", "method": "password"},
                      headers=_csrf(local)).json()["temporary_password"]
    ro = TestClient(local.app)
    ro.post("/api/auth/local/login", json={"email": "ro@example.org", "password": temp})
    ro.post("/api/auth/local/password", json={"current": temp, "new": "read only person 1"}, headers=_csrf(ro))
    assert ro.get("/api/datasets").status_code == 200
    r = ro.post("/api/teams", json={"name": "X"}, headers=_csrf(ro))
    assert r.status_code == 403 and "read-only" in r.json()["detail"]
    # Signing out still works.
    assert ro.post("/api/auth/local/logout").status_code == 200


def test_disable_ends_sessions_and_tokens(local):
    from backend import mcp_server
    from backend.services import tokens as tokens_service

    _setup(local)
    temp = local.post("/api/org/users", json={"email": "d@example.org", "method": "password"},
                      headers=_csrf(local)).json()["temporary_password"]
    uid = next(u["uid"] for u in local.get("/api/org/users").json()["users"] if u["email"] == "d@example.org")
    d = TestClient(local.app)
    d.post("/api/auth/local/login", json={"email": "d@example.org", "password": temp})
    assert d.get("/api/auth/local/session").status_code == 200
    raw = tokens_service.create_token(local.db, uid, "t", ["read"])["token"]
    assert mcp_server.resolve_bearer(local.db, raw) is not None

    r = local.patch(f"/api/org/users/{uid}", json={"disabled": True}, headers=_csrf(local))
    assert r.status_code == 200 and r.json()["user"]["disabled"] is True
    assert d.get("/api/auth/local/session").status_code == 401
    assert mcp_server.resolve_bearer(local.db, raw) is None
    assert d.post("/api/auth/local/login", json={"email": "d@example.org", "password": temp}).status_code == 403

    # Re-enabled: they can sign in again.
    local.patch(f"/api/org/users/{uid}", json={"disabled": False}, headers=_csrf(local))
    assert d.post("/api/auth/local/login", json={"email": "d@example.org", "password": temp}).status_code == 200


def test_there_is_always_an_administrator(local):
    _setup(local)
    me = local.get("/api/me").json()["uid"]
    r = local.patch(f"/api/org/users/{me}", json={"role": "member"}, headers=_csrf(local))
    assert r.status_code == 409
    r = local.patch(f"/api/org/users/{me}", json={"disabled": True}, headers=_csrf(local))
    assert r.status_code == 409


def test_members_cant_manage_people(local):
    _setup(local)
    temp = local.post("/api/org/users", json={"email": "m@example.org", "method": "password"},
                      headers=_csrf(local)).json()["temporary_password"]
    m = TestClient(local.app)
    m.post("/api/auth/local/login", json={"email": "m@example.org", "password": temp})
    assert m.get("/api/org/users").status_code == 403


def test_the_organisation_team_cant_be_left_or_deleted(local):
    _setup(local)
    team = local.get("/api/me").json()["teams"][0]
    assert local.delete(f"/api/teams/{team['id']}", headers=_csrf(local)).status_code == 409


def test_an_extension_can_cap_active_accounts(local, monkeypatch):
    from backend import extensions

    _setup(local)
    monkeypatch.setattr(extensions, "account_checks", lambda: [lambda db: "This install allows 1 active person."])
    r = local.post("/api/org/users", json={"email": "z@example.org"}, headers=_csrf(local))
    assert r.status_code == 409 and "allows 1" in r.json()["detail"]


def test_password_rules(local):
    r = local.post("/api/auth/local/setup", json={"email": "a@example.org", "password": "short"})
    assert r.status_code == 422


def test_too_many_wrong_passwords_are_slowed(local):
    _setup(local)
    codes = [local.post("/api/auth/local/login", json={"email": "admin@example.org", "password": "wrong password!"}).status_code
             for _ in range(12)]
    assert codes[0] == 401 and codes[-1] == 429


def test_config_says_which_sign_in(local):
    cfg = local.get("/api/config").json()
    assert cfg["auth_provider"] == "local" and cfg["auth"] is True and cfg["notices"] == []
