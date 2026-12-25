"""Every change a workspace can be asked to make, through every way in, in a team whose rule covers it:
nothing is written, and the answer is the same everywhere. The list is the app's own, the route table and
the maintenance tool's action table, so a route or an action added later is tried here with no line to add,
and fails until it's classed (backend/maintenance/write_classes.py).

What a route or an action does is stood in for by one thing, a change to a task's interval, so all of them
can be called: what's tried is the way in, not the change. test_maintenance_gate.py makes the real ones.
"""

import inspect
import json

import pytest
from fastapi.routing import APIRoute
from starlette.datastructures import UploadFile

from backend.maintenance import write_classes as wc
from backend.maintenance.service import Maintenance
from backend.tests.approvals_support import on_the_app

RULED = ["plan_change", "change_legal_or_safety_task", "close_job", "defer_visit", "skip_visit", "past_limit",
         "raise_job"]


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


@pytest.fixture()
def grease(web):
    """The task every stand-in changes, in a team whose rules cover everything a rule can."""
    pump = web.m().create_position("Feed pump")["id"]
    task = web.m().create_task(pump, "Grease the bearings", 1, "months")["id"]
    web.rule(RULED)
    web.tools_in_the_team()
    return task


# ---- the lists -------------------------------------------------------------------------------------

def _routes(routes):
    for r in routes:
        if isinstance(r, APIRoute):
            yield r
        elif hasattr(r, "original_router"):
            yield from _routes(r.original_router.routes)
        elif hasattr(r, "routes"):
            yield from _routes(r.routes)


def _writing_routes() -> dict:
    """{function name: route}: each route of the app that isn't only a read and is given a Maintenance."""
    from backend.main import app

    out = {}
    for r in _routes(app.routes):
        given = inspect.signature(r.endpoint, eval_str=True).parameters.values()
        if r.methods - {"GET", "HEAD"} and any(p.annotation is Maintenance for p in given):
            assert r.endpoint.__name__ not in out, f"two routes are called {r.endpoint.__name__}"
            out[r.endpoint.__name__] = r
    return out


def _writing_actions() -> list[tuple[str, dict]]:
    """(action, the least it can be called with), from the tool's own schemas; and again with each argument
    that makes a plan change of it."""
    from backend.maintenance.mcp_tools import registry
    from backend.maintenance.mcp_tools.gate import DRY_RUNS
    from backend.mcp_server import ACTION_SCHEMAS

    reads = {k[len("maintenance_"):] for k in registry.READ_KEYS} - set(wc.WRITES_WHEN)
    out = []
    for action in registry.TOOL_TABLES["maintenance"][1]:
        if action in reads:
            continue
        schema = ACTION_SCHEMAS[("maintenance", action)]

        def sample(names):
            return {k: _sample(schema["properties"][k], schema["$defs"]) for k in names}
        flags = wc.PLAN_WHEN.get(action, ()) or ((wc.WRITES_WHEN[action],) if action in wc.WRITES_WHEN else ())
        if action not in wc.WRITES_WHEN:
            out.append((action, sample(schema["required"])))
        out += [(action, sample([*schema["required"], flag]) | ({flag: PLANS_BY[flag]} if flag in PLANS_BY else {})
                 | ({"dry_run": False} if action in DRY_RUNS else {}))
                for flag in flags]
    return out


#: What makes a plan change of an argument that isn't one whatever it says (write_classes.PLAN_WHEN).
PLANS_BY = {"restarts": {"choices": {"x": "wait"}}, "sheet": "plan"}


def _sample(schema: dict, defs: dict):
    if "$ref" in schema:
        return _sample(defs[schema["$ref"].split("/")[-1]], defs)
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    for some in ("anyOf", "oneOf"):
        if some in schema:
            return _sample(next(x for x in schema[some] if x.get("type") != "null"), defs)
    kind = schema.get("type")
    if kind == "array":
        return [_sample(schema.get("items") or {}, defs)]
    if kind == "object":
        return {k: _sample((schema.get("properties") or {})[k], defs) for k in schema.get("required") or []}
    return {"integer": 1, "number": 1, "boolean": True}.get(kind, "x")


def test_every_route_that_is_given_a_workspace_to_change_goes_through_the_gate():
    routes = _writing_routes()
    assert len(routes) > 200  # the table is really read
    missing = sorted(set(routes) - set(wc.ROUTES))
    assert not missing, f"Say what each is in write_classes.ROUTES: {missing}"
    outside = [n for n, r in routes.items() if not getattr(r.endpoint, "is_gated", False)]
    assert not outside, f"Declare these on a router with route_class=WriteRoute (routers/maintenance/_gate.py): {outside}"
    slow = [n for n, r in routes.items() if wc.ROUTES[n] in (wc.PLAN, wc.EACH) and inspect.iscoroutinefunction(r.endpoint)]
    assert not slow, f"A route that changes a plan is a plain def, so it can be tried on a copy: {slow}"


def test_no_route_is_classed_that_isnt_there():
    from backend.main import app

    names = {r.endpoint.__name__ for r in _routes(app.routes)}
    assert not sorted(set(wc.ROUTES) - names), "take these out of write_classes.ROUTES"


# ---- standing in for what they do ---------------------------------------------------------------------

@pytest.fixture()
def stands_in(web, grease, monkeypatch):
    """Every route and every action now does one thing: a month more on the task. Its list: what each was
    called with. ``keep_real(route, …)``: these do what they do. An action that carries others does too."""
    from fastapi.responses import JSONResponse

    from backend.maintenance.mcp_tools import registry
    from backend.maintenance.mcp_tools.shared import m_for, run
    from backend.routers.maintenance import _gate

    monkeypatch.setattr("backend.services.api_rate._rate_check", lambda uid: None)  # hundreds of calls at once
    class Calls(list):
        real = dict(_gate.ENDPOINTS)

        def keep_real(self, *names):
            for name in names:
                monkeypatch.setitem(_gate.ENDPOINTS, name, self.real[name])

    calls = Calls()

    def longer(m):
        return m.update_task(grease, interval=m.explain_task(grease)["task"]["interval"] + 1)

    def route(name):
        def stand_in(**given):
            calls.append((name, given))
            m = next(v for v in given.values() if isinstance(v, Maintenance))
            return JSONResponse(content={"id": longer(m)["id"]})
        stand_in.__name__, stand_in.__signature__ = name, inspect.signature(_gate.ENDPOINTS[name])
        return stand_in

    def area(name, selector, real):
        def stand_in(ctx, **given):
            if wc.ACTIONS.get(f"{name[len('maintenance_'):]}.{given[selector]}") == wc.EACH:
                return real(ctx=ctx, **given)
            calls.append((f"{name[len('maintenance_'):]}.{given[selector]}", {
                k: v for k, v in given.items() if v is not None and k != selector}))
            return {"id": run(longer, m_for(ctx))["id"]}
        return stand_in

    for name in _writing_routes():
        monkeypatch.setitem(_gate.ENDPOINTS, name, route(name))
    from backend.maintenance.mcp_tools import write_actions

    areas = write_actions._areas()
    for name, (fn, selector, table, read) in list(registry.AREAS.items()):
        if selector == "action" and name != "maintenance_approvals":
            stub = area(name, selector, fn)
            monkeypatch.setitem(registry.AREAS, name, (stub, selector, table, read))
            monkeypatch.setitem(registry.BODIES, name, stub)
            short = name[len("maintenance_"):]
            if short in areas:
                monkeypatch.setitem(areas, short, (stub, *areas[short][1:]))
    return calls


def _call(web, route: APIRoute, uid: str, bearer=None, workspace="t1", **headers):
    """Call a route with something in every place it needs something."""
    path, more = route.path, {}
    params = inspect.signature(route.endpoint, eval_str=True).parameters.values()
    for p in params:
        path = path.replace(f"{{{p.name}}}", "1" if p.annotation is int else "x")
    if any("File" in type(p.default).__name__ for p in params):
        more["files"] = {p.name: ("rows.csv", b"a,b\n1,2\n", "text/csv") for p in params if "File" in type(p.default).__name__}
        more["json"] = None
    needed = {p.name: "x" for p in params if type(p.default).__name__ == "Query" and p.default.is_required()}
    return web.call(sorted(route.methods)[0], path, uid, more.pop("json", {}), bearer=bearer, workspace=workspace,
                    headers=headers, params=needed, **more)


def _send(web, route: APIRoute, uid: str, **headers):
    r = _call(web, route, uid, **headers)
    assert r.status_code not in (401, 402, 403, 404, 422), f"{route.endpoint.__name__} wasn't reached: {r.status_code} {r.text}"
    return r


#: Open to somebody who can only view: answering, naming who answers for them, their own digest emails, and a photo
#: with a request of their own (test_work_requests_access.py). make_request stays: it lets them in too, and what it's
#: stood in for, a change to a task, is still refused.
OPEN_TO_VIEWERS = {"answer_approval", "set_stand_in", "remove_stand_in", "set_settings", "send_request_photo"}


def test_saying_its_for_approval_lets_nobody_in_who_may_not_change_it(web, grease, stands_in):
    """Whoever can only view, whoever is outside the team, and a plan that has ended: refused at every route and
    action, as with no rules, and nothing goes for approval."""
    routes = {n: r for n, r in _writing_routes().items() if n not in OPEN_TO_VIEWERS}
    said = ({}, {"X-Approval": "send"}, {"X-Approval": "now"}, {"X-Approval": "gather"})
    before = web.events()
    for name, route in routes.items():
        for headers in said if wc.ROUTES[name] in (wc.PLAN, wc.EACH) else said[:2]:
            assert _call(web, route, "fay", **headers).status_code in (402, 403), (name, headers)
            assert _call(web, route, "stranger", **headers).status_code in (402, 403, 404), (name, headers)
    web.db.users.update_many({}, {"$set": {"plan": "free"}})  # the owner's plan has ended, and everybody's
    for name, route in routes.items():
        assert _call(web, route, "alex", **{"X-Approval": "send"}).status_code in (402, 403), name
    token = web.token("fay")
    for action, args in _writing_actions():
        r = web.call("POST", "/api/v1/maintenance/approvals.send", "fay", {"changes": [{"do": action, "args": args}]},
                     bearer=token)
        assert r.status_code in (402, 403, 422), (action, r.text)
    # Some POSTs only read (a preview): somebody who can view may. Nothing else got as far as being made.
    assert web.events() == before and not {name for name, _ in stands_in if wc.ROUTES.get(name) != wc.FREE}


def _is_held(said: dict, what: str) -> None:
    """The one answer, whichever way it's asked."""
    held = said["needs_approval"]
    assert held["who"] == "Eli or Fay" and held["steps"] == [["Eli and Fay (any one)"]] and held["kind"] == "plan_change", what
    assert held["says"] == ["“Grease the bearings”: every 2 months, was every month"], what
    assert [r["title"] for r in held["rules"]] and held["now"] is False and held["send"] == "approvals.send", what
    assert said["detail"].startswith("This needs approval: Eli or Fay. Nothing has been changed."), what


# ---- the ways in --------------------------------------------------------------------------------------

def test_every_route_that_changes_a_plan_is_held_and_every_other_is_kept_from_it(web, grease, stands_in, caplog):
    before = web.events()
    for name, route in _writing_routes().items():
        if inspect.iscoroutinefunction(route.endpoint):
            continue
        caplog.clear()
        r = _send(web, route, "dana")
        if wc.ROUTES[name] == wc.PLAN:
            assert r.status_code == 409, (name, r.text)
            _is_held(r.json(), name)
        else:  # not a plan change by its class, so one is refused underneath, and said in the log
            assert r.status_code == 500 and "wasn't looked at first" in caplog.text, (name, r.text)
        assert web.events() == before, name
    assert len(stands_in) > 200


def test_every_change_from_a_route_can_wait_and_is_then_made_as_it_was_asked_for(web, grease, stands_in):
    """Sent, it waits as the route and what it was given; approved, the route's own function makes it, as
    whoever sent it, with what else it needs."""
    interval = 1
    stands_in.keep_real("answer_approval")
    for name, route in _writing_routes().items():
        if wc.ROUTES[name] != wc.PLAN:
            continue
        stands_in.clear()
        r = _send(web, route, "alex", **{"X-Approval": "send", "X-Approval-Reason": "Five%20clean%20checks"})
        assert r.status_code == 202, (name, r.text)
        request = r.json()["sent_for_approval"]
        assert request["reason"] == "Five clean checks" and request["asked_by"]["name"] == "Alex", name
        assert web.m().explain_task(grease)["task"]["interval"] == interval, name
        r = web.call("POST", f"/api/maintenance/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
        assert r.status_code == 200 and r.json()["done"] is True, (name, r.text)
        interval += 1
        assert web.m().explain_task(grease)["task"]["interval"] == interval, name
        asked, made = stands_in[0][1], stands_in[-1][1]
        # The same call, both times: what records something that happened says the day it was sent.
        kept = wc.as_said({"do": f"app.{name}", "args": _plain(asked)}, web.m().today())["args"]
        assert set(asked) == set(made) and kept == _plain(made), name
        assert {v.actor for v in made.values() if isinstance(v, Maintenance)} == {"alex"}, name


def test_every_change_from_a_route_can_be_gathered_with_others(web, grease, stands_in):
    """One save that's several requests: each answers as if it were made, and only a draft is written."""
    for name, route in _writing_routes().items():
        if wc.ROUTES[name] != wc.PLAN:
            continue
        before = len(web.events())
        r = _send(web, route, "alex", **{"X-Approval": "gather"})
        assert r.status_code == 200 and r.json() == {"id": grease}, (name, r.text)
        [(written, draft)] = web.events()[before:]
        assert written == "plan_draft.opened" and draft["id"] == r.headers["X-Approval-Draft"], name
        assert web.m().explain_task(grease)["task"]["interval"] == 1, name


def _plain(given: dict) -> dict:
    out = {}
    for k, v in given.items():
        if isinstance(v, UploadFile):
            v.file.seek(0)
            out[k] = (v.filename, v.file.read())
        elif v is None or isinstance(v, (str, int, float, bool, list, dict)):
            out[k] = v
    return out


def test_every_action_is_held_over_the_api(web, grease, stands_in, caplog):
    before, token, tried = web.events(), web.token("alex"), 0
    for action, args in _writing_actions():
        if wc.ACTIONS.get(action) == wc.EACH or action.startswith("approvals."):
            continue  # those that carry others are tried below
        caplog.clear()
        r = web.call("POST", f"/api/v1/maintenance/{action}", "alex", args, bearer=token)
        if wc.class_of_action(action, args) == wc.PLAN:
            assert r.status_code == 409, (action, r.text)
            _is_held(r.json(), action)
            assert "maintenance approvals.send" in r.json()["detail"], action
        else:
            assert r.status_code == 500 and "wasn't looked at first" in caplog.text, (action, r.text)
        assert web.events() == before, action
        tried += 1
    assert tried > 150


def test_every_action_is_held_over_mcp_and_sent_from_there(web, grease, stands_in, mcp_on):
    from backend.tests.test_maintenance_mcp import _session

    plan = [(a, args) for a, args in _writing_actions() if wc.class_of_action(a, args) == wc.PLAN]
    before = web.events()

    async def held(client):
        return [await client.call_tool("maintenance", {"action": a, "args": args}) for a, args in plan]

    for (action, _), said in zip(plan, _session(web.token("alex"), held)):
        text = said.content[0].text
        assert said.is_error and "This needs approval: Eli or Fay. Nothing has been changed." in text, (action, text)
        assert "“Grease the bearings”: every 2 months, was every month" in text and "approvals.send" in text, action
    assert web.events() == before and len(plan) > 40


def test_every_action_can_be_sent_and_is_then_made_as_it_was_asked_for(web, grease, stands_in):
    token, interval = web.token("alex"), 1
    stands_in.keep_real("answer_approval")
    for action, args in _writing_actions():
        if wc.class_of_action(action, args) != wc.PLAN:
            continue
        stands_in.clear()
        r = web.call("POST", "/api/v1/maintenance/approvals.send", "alex", {
            "changes": [{"do": action, "args": args}], "reason": "Five clean checks"}, bearer=token)
        assert r.status_code == 202, (action, r.text)
        assert web.m().explain_task(grease)["task"]["interval"] == interval, action
        r = web.call("POST", f"/api/maintenance/approvals/{r.json()['sent_for_approval']['id']}/answer", "eli",
                     {"answer": "approve"})
        assert r.json()["done"] is True, (action, r.text)
        interval += 1
        assert web.m().explain_task(grease)["task"]["interval"] == interval, action
        # The same call, both times: what records something that happened says the day it was sent.
        asked, made = stands_in[0], stands_in[-1]
        assert made == (action, wc.as_said({"do": action, "args": asked[1]}, web.m().today())["args"])


def test_every_action_a_batch_or_a_draft_carries_is_held(web, grease, stands_in):
    from backend.maintenance import apply

    token, before = web.token("alex"), web.events()
    stands_in.keep_real("issue_plan_draft")
    for action, args in _writing_actions():
        if wc.class_of_action(action, args) != wc.PLAN or action in apply.EXCLUDED or action in wc.WRITES_WHEN:
            continue
        op = {"do": action, "args": args}
        r = web.call("POST", "/api/v1/maintenance/apply", "alex", {"operations": [op], "dry_run": False}, bearer=token)
        assert r.status_code == 409, (action, r.text)
        _is_held(r.json(), action)
        r = web.call("POST", "/api/v1/maintenance/apply", "alex", {"operations": [op], "dry_run": True}, bearer=token)
        assert r.status_code == 200 and r.json()["needs_approval"]["who"] == "Eli or Fay", (action, r.text)
        assert web.events() == before, action
        draft = web.m().open_draft(f"With {action}", [op])["id"]
        for path, body, bearer in ((f"/api/maintenance/plan-drafts/{draft}/issue", {}, None),
                                   ("/api/v1/maintenance/plans.issue_draft", {"draft_id": draft}, token)):
            r = web.call("POST", path, "alex", body, bearer=bearer)
            assert r.status_code == 409, (action, r.text)
            _is_held(r.json(), action)
        assert [t for t, _ in web.events()[len(before):]] == ["plan_draft.opened"], action
        before = web.events()
    assert json.dumps(before)  # what was kept is plain JSON


def test_with_no_rule_on_plans_every_change_is_just_made(web, grease, stands_in, monkeypatch):
    """No copy to try it on, and one event: what it writes itself."""
    from backend.maintenance import store

    stands_in.keep_real("save_approval_rule")
    [rule] = web.m().approval_settings()["rules"]
    r = web.call("PUT", f"/api/maintenance/approvals/rules/{rule['id']}", "dana", {
        "rev": rule["rev"], "rule": {"what": ["close_job"], "steps": [{"people": ["eli", "fay"]}]}})
    assert r.status_code == 200, r.text
    monkeypatch.setattr(store, "scratch_copy", lambda *a: pytest.fail("a copy was made"))
    token, at = web.token("alex"), len(web.events())
    calls = [(name, lambda route=route: _send(web, route, "alex")) for name, route in _writing_routes().items()
             if wc.ROUTES[name] == wc.PLAN]
    calls += [(action, lambda action=action, args=args: web.call("POST", f"/api/v1/maintenance/{action}", "alex", args,
                                                                  bearer=token))
              for action, args in _writing_actions() if wc.class_of_action(action, args) == wc.PLAN]
    for name, make in calls:
        r = make()
        assert r.status_code == 200, (name, r.text)
        assert [t for t, _ in web.events()[at:]] == ["task.updated"], name
        at += 1
