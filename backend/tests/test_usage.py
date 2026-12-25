"""Product-usage logging: MCP tool calls and app requests become usage
events (90-day TTL), rolled up into identifier-free daily totals.

MCP calls go through the real ``/mcp`` mount with the fixtures of
test_mcp_plans.py (Free, Agent and Pro users; OAuth tokens from a client
registered as "Claude").
"""

import matplotlib

matplotlib.use("Agg")

from datetime import datetime, timedelta, timezone

import mongomock
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from backend.tests.test_mcp import _err, _ok, _run
from backend.tests.test_mcp_plans import AGENT, FREE, PRO, WEIBULL, _call, _post_mcp, env  # noqa: F401

FIT = {"data": [120, 340, 510, 700, 980]}


# MCP switched on (on the cloud it is off by default): backend/services/mcp_switch.py.
pytestmark = pytest.mark.usefixtures("mcp_on")


def _events(db, **query):
    return list(db.usage_events.find({"channel": "mcp", **query}, {"_id": 0}))


# ---- MCP: every tool call, every outcome ---------------------------------------------------

def test_mcp_logs_each_outcome_with_plan_client_and_duration(env, monkeypatch):
    from backend import config

    monkeypatch.setattr(config, "MCP_FREE_MONTHLY_CALLS", 1)
    _ok(_call(env.oauth[PRO], "list", {"kind": "models"}))  # ok
    _err(_call(env.oauth[PRO], "get", {"kind": "model", "id": "nope"}))  # error
    _ok(_call(env.oauth[FREE], "list", {"kind": "rbds"}))  # ok (the allowance)
    _err(_call(env.oauth[FREE], "list", {"kind": "rbds"}))  # limit
    _err(_call(env.oauth[FREE], "analyse", {"action": "fit", **FIT}))  # pro_only (Free)
    _err(_call(env.oauth[AGENT], "analyse", {"action": "fit", **FIT}))  # pro_only (grandfathered Agent)
    assert _post_mcp(env.api[FREE]).status_code == 403  # locked: a non-Pro API token

    got = {(e["uid"], e["feature"], e["outcome"], e["plan"]) for e in _events(env.db)
           if e["feature"] not in ("initialize", "tools/list")}
    assert got == {
        (PRO, "list.models", "ok", "pro"),
        (PRO, "get.model", "error", "pro"),
        (FREE, "list.rbds", "ok", "free"),
        (FREE, "list.rbds", "limit", "free"),
        (FREE, "analyse.fit", "pro_only", "free"),
        (AGENT, "analyse.fit", "pro_only", "agent"),
        (FREE, "connect", "locked", "free"),
    }
    calls = _events(env.db, feature="list.models")
    assert calls[0]["client"] == "Claude" and calls[0]["ms"] >= 0 and calls[0]["day"]
    assert _events(env.db, feature="connect")[0]["client"] == "API token"
    # Nothing about what was analysed, and no network identifiers.
    for e in env.db.usage_events.find({}, {"_id": 0}):
        assert set(e) == {"ts", "day", "uid", "channel", "feature", "outcome", "plan", "client", "ms"}


def test_mcp_logs_connections_and_upgrade_link(env, monkeypatch):
    from backend.services import subscriptions

    _run(env.oauth[FREE], lambda c: c.list_tools())
    features = [e["feature"] for e in _events(env.db, uid=FREE)]
    assert "initialize" in features and "tools/list" in features

    # upgrade_link is logged like any tool (here Stripe isn't configured: an error).
    monkeypatch.setattr(subscriptions, "_stripe", lambda: None)
    _call(env.oauth[FREE], "get", {"kind": "upgrade_link"})
    assert _events(env.db, uid=FREE, feature="get.upgrade_link")


def test_simulation_refusal_is_logged_pro_only(env):
    from backend.tests.test_mcp import REPAIRABLE_STAGES

    rid = _ok(_call(env.oauth[FREE], "change", {"action": "rbd_create",
        "name": "Pumps", "repairable": True, "stages": REPAIRABLE_STAGES}))["id"]
    # The exact figures are an answer (#154)...
    assert _ok(_call(env.oauth[FREE], "analyse", {"action": "rbd", "rbd_id": rid}))["available"] is True
    assert _events(env.db, feature="analyse.rbd")[0]["outcome"] == "ok"
    # ...a simulation-only diagram (one repair crew for wear-out lives) is the refusal.
    graph = env.db.rbds.find_one({"_id": rid})["graph"]
    graph["repair_crews"] = {"crews": 1}
    env.db.rbds.update_one({"_id": rid}, {"$set": {"graph": graph}})
    assert _ok(_call(env.oauth[FREE], "analyse", {"action": "rbd", "rbd_id": rid}))["available"] is False
    assert {e["outcome"] for e in _events(env.db, feature="analyse.rbd")} == {"ok", "pro_only"}


def test_daily_totals_carry_no_account_ids(env):
    from backend.services import usage

    _ok(_call(env.oauth[PRO], "list", {"kind": "models"}))
    _err(_call(env.oauth[FREE], "analyse", {"action": "fit", **FIT}))
    tomorrow = datetime.now(timezone.utc) + timedelta(days=1, hours=1)
    assert usage.rollup(env.db, now=tomorrow)["days"]
    docs = list(env.db.usage_daily.find({}))
    assert docs
    blob = repr(docs)
    for uid in (FREE, AGENT, PRO):
        assert uid not in blob
    for doc in docs:
        assert "uid" not in doc
    tool = next(d for d in docs if d.get("feature") == "list.models")
    assert tool["client"] == "Claude" and tool["plan"] == "pro" and tool["count"] == 1
    walls = [d for d in docs if d.get("segment") == "wall_pro_only"]
    assert walls and walls[0]["accounts"] == 1 and walls[0]["plan"] == "free"


def test_usage_events_expire_after_90_days():
    from backend.services import usage

    db = mongomock.MongoClient()["usage_ttl"]
    usage.ensure_indexes(db)
    ttl = [i for i in db.usage_events.index_information().values() if "expireAfterSeconds" in i]
    assert len(ttl) == 1
    assert ttl[0]["key"] == [("ts", 1)] and ttl[0]["expireAfterSeconds"] == 90 * 24 * 3600
    # Nothing else carries account ids or expires.
    assert not any("expireAfterSeconds" in i for i in db.usage_daily.index_information().values())


def test_init_db_creates_the_usage_indexes(monkeypatch):
    from backend import db as db_module

    test_db = mongomock.MongoClient()["usage_init"]
    monkeypatch.setattr(db_module, "_db", test_db)
    db_module.init_db()
    assert any(i.get("expireAfterSeconds") == 90 * 24 * 3600
               for i in test_db.usage_events.index_information().values())


# ---- the app (REST) channel -----------------------------------------------------------------

@pytest.mark.parametrize("method,path,feature", [
    ("POST", "/api/fit/weibull", "fit"),
    ("POST", "/api/rbds/analyze", "rbd_analyze"),
    ("GET", "/api/rbds/abc/analyze", "rbd_analyze"),
    ("POST", "/api/rbds", "rbd_save"),
    ("GET", "/api/rbds/abc/export.py", "export_python"),
    ("GET", "/api/rbds/abc/export.json", "export_json"),
    ("POST", "/api/strategy/optimal-replacement", "strategy_replacement"),
    ("POST", "/api/strategy/failure-finding", "strategy_failure_finding"),
    ("POST", "/api/recurrent/models/m1/overhaul", "strategy_overhaul"),
    ("POST", "/api/rcm/studies", "rcm_create"),
    ("PUT", "/api/rcm/studies/s1/tree", "rcm_edit"),
    ("PATCH", "/api/rcm/studies/s1", "rcm_update"),
    ("POST", "/api/fleet/fleets", "fleet_create"),
    ("PUT", "/api/fleet/fleets/f1/items", "fleet_items"),
    ("DELETE", "/api/fleet/tracked/t1", "fleet_delete"),
    ("POST", "/api/datasets", "dataset_upload"),
    ("POST", "/api/datasets/paste", "dataset_upload"),
    ("POST", "/api/assistant/stream", "assistant"),
    ("POST", "/api/public-links", "share_link"),
    ("PATCH", "/api/public-links/tok1", "share_link_edit"),
    ("DELETE", "/api/public-links/tok1", "share_link_revoke"),
    ("POST", "/api/billing/subscribe", "billing_subscribe"),
    ("DELETE", "/api/me/oauth-grants/g1", "mcp_disconnect"),
    ("POST", "/api/v1/fit", "fit"),
    ("GET", "/api/v1/models", "model_list"),
    ("POST", "/api/ingest/fleets/f1/usage", "fleet_ingest"),
    ("PATCH", "/api/models/m1", "model_update"),
    ("DELETE", "/api/rbds/r1", "rbd_delete"),
    ("POST", "/api/fault-trees/analyse", "fault_tree_analyse"),
    ("PATCH", "/api/fault-trees/t1", "fault_tree_update"),
    ("POST", "/api/joint/check", "joint_check"),
    ("POST", "/api/maintainability/analyse", "maintainability_analyse"),
    ("POST", "/api/library/records/r1/evaluate", "library_evaluate"),
    ("POST", "/api/libraries", "library_create"),
    ("POST", "/api/zero-failure", "zero_failure"),
    ("GET", "/api/models/m1/export.py", "export_python"),
    ("POST", "/api/maintenance/positions", "maintenance_positions_create"),
    ("PATCH", "/api/maintenance/tasks/t1", "maintenance_tasks_update"),
    ("POST", "/api/maintenance/positions/p1/retire", "maintenance_positions_retire"),
    ("POST", "/api/maintenance/positions/p1/fit", "maintenance_position_fit"),
    ("POST", "/api/maintenance/work-orders/w1/close", "maintenance_work_orders_close"),
    ("POST", "/api/maintenance/items/i1/out-of-service", "maintenance_out_of_service"),
    ("POST", "/api/maintenance/positions/p1/rcm/import", "rcm_import"),
    # An unknown sub-area never names itself (no path value in a feature name).
    ("POST", "/api/maintenance/someone@example.org/x", "maintenance_create"),
    # Not logged: sign-in, password and email-preference routes.
    ("POST", "/api/auth/local/login", None),
    ("POST", "/api/auth/local/password", None),
    ("POST", "/api/org/users/u1/reset", None),
    ("POST", "/api/public/tok1/unlock", None),
    ("PUT", "/api/me/email-preferences", None),
    ("GET", "/api/maintenance/positions/p1", None),
    # Not logged: list/item reads, operator, telemetry, previews, webhooks.
    ("GET", "/api/models", None),
    ("GET", "/api/rbds/r1", None),
    ("GET", "/api/me", None),
    ("GET", "/api/billing", None),
    ("GET", "/api/extensions", None),
    ("POST", "/api/metrics/event", None),
    ("POST", "/api/client-error", None),
    ("POST", "/api/columns", None),
    ("POST", "/api/rbds/validate", None),
    ("POST", "/api/stripe/webhook", None),
    ("GET", "/assets/index.js", None),
    ("POST", "/mcp", None),
])
def test_app_feature_mapping(method, path, feature):
    from backend.services.usage import app_feature

    assert app_feature(method, path) == feature


def _api_write_routes():
    """(method, path template) of every /api write route in the real app,
    through included routers however FastAPI nests them."""
    from backend.main import app

    def walk(routes):
        for r in routes:
            if hasattr(r, "effective_route_contexts"):  # FastAPI's lazily included routers
                yield from r.effective_route_contexts()
            elif hasattr(r, "routes") and not hasattr(r, "methods"):
                yield from walk(r.routes)
            else:
                yield r

    out = set()
    for r in walk(app.routes):
        path = getattr(r, "path", None) or ""
        for m in getattr(r, "methods", None) or ():
            if m in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api/"):
                out.add((m, path))
    return sorted(out)


def test_every_api_write_route_has_a_feature_name():
    """A new /api write route can't go unlogged: it gets a name in APP_ROUTES
    or by its area (_AREAS, _MAINTENANCE_AREAS), or is skipped on purpose
    (_SKIP_PREFIXES, _SKIP_ROUTES). /api/v1 and /api/ingest are the api
    channel (their names are checked with the API's own routes)."""
    from backend.services.usage import app_feature, is_skipped

    routes = _api_write_routes()
    assert len(routes) > 300  # the walk really saw the included routers
    missing = [
        f"{m} {p}" for m, p in routes
        if not p.startswith(("/api/v1/", "/api/ingest/"))
        and not is_skipped(m, p) and not app_feature(m, p)
    ]
    assert not missing, "No usage feature name for:\n" + "\n".join(missing)


def test_every_maintenance_sub_area_names_itself():
    """Each literal /api/maintenance/<sub> of a write route is in
    _MAINTENANCE_AREAS, so it's logged as maintenance_<sub>_…, not the bare
    maintenance_<verb> fallback."""
    from backend.services.usage import _MAINTENANCE_AREAS

    subs = {p.split("/")[3] for _, p in _api_write_routes()
            if p.startswith("/api/maintenance/") and not p.split("/")[3].startswith("{")}
    assert subs and not (subs - _MAINTENANCE_AREAS), sorted(subs - _MAINTENANCE_AREAS)


@pytest.mark.parametrize("status,outcome", [
    (200, "ok"), (201, "ok"), (304, "ok"), (402, "limit"), (429, "limit"), (403, "locked"),
    (400, "error"), (404, "error"), (422, "error"), (500, "error"), (503, "error"),
])
def test_app_outcome_from_status(status, outcome):
    from backend.services.usage import outcome_for_status

    assert outcome_for_status(status) == outcome


@pytest.fixture()
def app_env(monkeypatch):
    from backend import config, db

    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    test_db = mongomock.MongoClient()["usage_app"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    from backend.main import app

    return TestClient(app), test_db


def test_app_requests_become_feature_events(app_env):
    from backend import config

    client, test_db = app_env
    assert client.post("/api/tokens", json={"name": "x"}).status_code == 402  # Pro-only
    assert client.post("/api/fit/weibull", data={}).status_code == 422
    assert client.get("/api/models").status_code == 200  # a list: not logged
    events = list(test_db.usage_events.find({}, {"_id": 0}))
    got = {(e["channel"], e["feature"], e["outcome"], e["plan"]) for e in events}
    assert got == {("app", "api_token_create", "limit", "free"), ("app", "fit", "error", "free")}
    assert all(e["uid"] == config.DEV_USER_ID and e["ms"] >= 0 for e in events)


def test_api_token_requests_are_the_api_channel(app_env):
    from backend.services import tokens

    client, test_db = app_env
    test_db.users.insert_one({"_id": "pro-1", "email": "p@example.org", "plan": "pro", "email_verified": True})
    token = tokens.create_token(test_db, "pro-1", "script")["token"]
    r = client.get("/api/v1/models", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    e = test_db.usage_events.find_one({"uid": "pro-1"})
    assert (e["channel"], e["feature"], e["outcome"], e["plan"]) == ("api", "model_list", "ok", "pro")


def test_a_failing_insert_never_breaks_the_request(app_env, monkeypatch):
    from backend.services import usage

    client, test_db = app_env

    def boom(*a, **k):
        raise RuntimeError("database down")

    monkeypatch.setattr(test_db.usage_events, "insert_one", boom)
    assert client.post("/api/tokens", json={"name": "x"}).status_code == 402
    monkeypatch.setattr(usage, "record_for", boom)  # even past record()'s own guard
    assert client.post("/api/tokens", json={"name": "x"}).status_code == 402
    assert client.get("/api/models").status_code == 200


def test_middleware_sees_the_user_and_feature_from_worker_threads(monkeypatch):
    """Sync dependencies and endpoints run in a threadpool on a copy of the
    request context; the user and a re-labelled feature still reach the
    middleware. An exception escaping the app is logged as an error."""
    from backend import db as db_module
    from backend.services import usage

    test_db = mongomock.MongoClient()["usage_mw"]
    monkeypatch.setattr(db_module, "_db", test_db)
    monkeypatch.setattr(usage, "plan_of", lambda db, user: "pro")

    def who():
        usage.note_user({"uid": "u1"})
        return "u1"

    mini = FastAPI()
    mini.add_middleware(usage.UsageMiddleware)

    @mini.post("/api/rbds/analyze")
    def analyze(uid: str = Depends(who)):
        usage.set_feature("availability_sim")
        return {"ok": True}

    @mini.post("/api/strategy/optimal-replacement")
    def crash(uid: str = Depends(who)):
        raise RuntimeError("bug")

    @mini.post("/api/strategy/compare-two")
    def anonymous():
        return {}

    tc = TestClient(mini, raise_server_exceptions=False)
    assert tc.post("/api/rbds/analyze").status_code == 200
    assert tc.post("/api/strategy/optimal-replacement").status_code == 500
    assert tc.post("/api/strategy/compare-two").status_code == 200  # no user: not logged
    got = {(e["feature"], e["outcome"]) for e in test_db.usage_events.find({})}
    assert got == {("availability_sim", "ok"), ("strategy_replacement", "error")}


# ---- roll-up --------------------------------------------------------------------------------

DAY = datetime(2026, 10, 5, 9, 0, tzinfo=timezone.utc)


def _seed(db, monkeypatch, at=DAY):
    """Events on one day: two app accounts (one also on MCP), an operator."""
    from backend.services import usage

    monkeypatch.setattr(usage, "_now", lambda: at)
    for _ in range(3):
        usage.record(db, uid="a", channel="app", feature="fit", plan="free", ms=10)
    usage.record(db, uid="b", channel="app", feature="fit", plan="pro", ms=30)
    usage.record(db, uid="b", channel="mcp", feature="list_models", plan="pro", client="Claude", ms=5)
    usage.record(db, uid="b", channel="mcp", feature="initialize", plan="pro", client="Claude")
    usage.record(db, uid="c", channel="mcp", feature="fit_distribution", outcome="pro_only", plan="free",
                 client="Cursor")
    usage.record(db, uid="ops", channel="app", feature="fit", plan="admin")


def _daily(db):
    return sorted((d for d in db.usage_daily.find({}, {"_id": 0})), key=lambda d: repr(sorted(d.items())))


def test_rollup_is_idempotent_with_distinct_counts(monkeypatch):
    from backend.services import usage

    db = mongomock.MongoClient()["usage_rollup"]
    _seed(db, monkeypatch)
    # Not before the day (plus a short grace) is over.
    assert usage.rollup(db, now=DAY + timedelta(hours=14, minutes=58))["days"] == []
    later = DAY + timedelta(days=1)
    assert usage.rollup(db, now=later)["days"] == ["2026-10-05"]
    first = _daily(db)

    fit = [d for d in first if d.get("feature") == "fit" and d["plan"] == "free"]
    assert fit[0]["count"] == 3 and fit[0]["ms_sum"] == 30 and fit[0]["ms_n"] == 3
    acc = {(d["segment"], d["plan"]): d["accounts"] for d in first if d["kind"] == "accounts"}
    assert acc[("app", "free")] == 1 and acc[("app", "pro")] == 1 and acc[("app", "admin")] == 1
    assert acc[("mcp", "pro")] == 1 and acc[("mcp", "free")] == 1 and acc[("mcp_connect", "pro")] == 1
    assert acc[("wall_pro_only", "free")] == 1 and ("wall_pro_only", "pro") not in acc

    # Again (nothing to do), and forced (recomputed): the same documents.
    assert usage.rollup(db, now=later) == {"days": [], "weeks": []}
    assert _daily(db) == first
    usage.rollup(db, now=later, force=True)
    assert _daily(db) == first
    assert db.usage_rollups.count_documents({"kind": "day", "key": "2026-10-05"}) == 1


def test_weekly_rollup_counts_accounts_and_repeat_wall_hits(monkeypatch):
    from backend.services import usage

    db = mongomock.MongoClient()["usage_weekly"]
    monday = datetime(2026, 10, 5, 9, tzinfo=timezone.utc)  # a Monday
    for offset, uid in [(0, "w1"), (2, "w1"), (1, "w2")]:
        monkeypatch.setattr(usage, "_now", lambda o=offset: monday + timedelta(days=o))
        usage.record(db, uid=uid, channel="mcp", feature="list_rbds", outcome="limit", plan="free")
    out = usage.rollup(db, now=monday + timedelta(days=8))
    assert "2026-10-05" in out["weeks"]
    segs = db.usage_weekly.find_one({"week": "2026-10-05"})["segments"]
    assert segs["wall_limit"] == 2 and segs["wall_any"] == 2 and segs["wall_repeat"] == 1 and segs["mcp"] == 2


# ---- conversions ----------------------------------------------------------------------------

def test_upgrade_after_an_mcp_wall_is_recorded_once(monkeypatch):
    from backend.services import billing, usage

    db = mongomock.MongoClient()["usage_conv"]
    db.users.insert_many([{"_id": "walled"}, {"_id": "plain"}])
    usage.record(db, uid="walled", channel="mcp", feature="list_rbds", outcome="limit", plan="free")
    billing.set_plan(db, "walled", "pro")
    billing.set_plan(db, "plain", "pro")
    billing.set_plan(db, "walled", "pro")  # a renewal / repeat webhook: no new conversion
    conv = {(e["uid"], e["feature"]) for e in db.usage_events.find({"channel": "billing"})}
    assert conv == {("walled", "pro_upgrade"), ("walled", "upgrade_after_mcp_lock"), ("plain", "pro_upgrade")}
    assert db.usage_events.count_documents({"channel": "billing"}) == 3


# ---- off switch -----------------------------------------------------------------------------

def test_usage_logging_off_records_nothing(env, monkeypatch):
    from backend import config
    from backend.services import billing, usage

    monkeypatch.setattr(config, "USAGE_LOGGING", False)
    _ok(_call(env.oauth[PRO], "list", {"kind": "models"}))
    _run(env.oauth[FREE], lambda c: c.list_tools())
    assert _post_mcp(env.api[FREE]).status_code == 403
    billing.set_plan(env.db, FREE, "pro")
    assert usage.record(env.db, uid="x", channel="app", feature="fit") is False
    assert usage.rollup(env.db) == {"days": [], "weeks": []}
    assert env.db.usage_events.count_documents({}) == 0 and env.db.usage_daily.count_documents({}) == 0


def test_client_names_are_normalised():
    from backend.services.usage import normalise_client

    assert normalise_client("Claude") == "Claude"
    assert normalise_client("claude-code (reliafy)") == "Claude Code"
    assert normalise_client("Claude Code") == "Claude Code"
    assert normalise_client("Cursor") == "Cursor"
    assert normalise_client("Visual Studio Code") == "VS Code"
    assert normalise_client("") == "unknown"
    assert normalise_client("me@example.org's agent") == "other"
    assert normalise_client("My <b>Agent</b> " + "x" * 80) == "My b Agent b " + "x" * 19
