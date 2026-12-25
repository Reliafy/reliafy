"""Real changes, made through the app, the API and MCP, in a team four ways: with the approvals gate taken
out, with no rules, with a rule on something else, and with a rule that covers them (sent, and approved).
Every way writes the same events; with the rule, not before the yes. Invented plant."""

import contextlib
import csv
import io
import json
import re

import pytest

from backend.maintenance import store
from backend.maintenance.approvals import gate, gate_ops
from backend.tests.approvals_support import on_the_app

M, API = "/api/maintenance", "/api/v1/maintenance"
SHEET = [["Function", "Functional failure", "Failure mode", "Consequence", "Task type", "Proposed task", "Interval", "Unit"],
         ["Move grain to the silo", "Moves no grain", "Belt torn", "Operational", "On-condition", "Walk the belt", 1, "weeks"]]


@pytest.fixture()
def team(monkeypatch):
    """``team()``: a team of its own on the real app, for as long as the test runs."""
    with contextlib.ExitStack() as stack:
        yield lambda: stack.enter_context(contextlib.contextmanager(on_the_app)(monkeypatch))


def _plant(web) -> dict:
    m = web.m()
    pump = m.create_position("Feed pump")["id"]
    grease = m.create_task(pump, "Grease the bearings", 1, "months", last_done=m.today())["id"]
    walk = m.create_task(pump, "Walk round", 1, "weeks", last_done=m.today())["id"]
    fn = m.add_function(pump, "Feed the boiler")["id"]
    first = m.add_functional_failure(fn, "No flow")["id"]
    second = m.add_functional_failure(fn, "Low flow")["id"]
    worn = m.add_failure_mode(pump, "Bearing worn", functional_failure_id=first)["id"]
    product = m.create_product("UAV Mk2", part_number="UAV-2", rev="A")["id"]
    motor = m.create_position("Motor", parent_id=product)["id"]
    look = m.create_task(motor, "Inspect the motor", 3, "months")["id"]
    built = m.build_item(product, "0007", dry_run=False, on=m.today())["top_position_id"]
    m.update_task(look, interval=4)
    belt = m.create_position("Belt")["id"]
    frayed = m.add_failure_mode(belt, "Belt frayed")["id"]
    m.decide_failure_mode(frayed, "operational", {"outcome": "on_condition", "task": "Inspect the belt", "interval": 25,
                                                  "interval_unit": "hours"})
    check = m.s.nodes(m.org, "Task")[-1]["id"]
    job = m.open_work_order(title="Fix the seal", position_id=pump, type="corrective")["id"]
    return {"pump": pump, "grease": grease, "walk": walk, "fn": fn, "first": first, "second": second, "worn": worn,
            "product": product, "built": built, "belt": belt, "frayed": frayed, "check": check, "job": job}


def _sheet() -> dict:
    out = io.StringIO()
    csv.writer(out).writerows(SHEET)
    return {"file": ("belt.csv", out.getvalue().encode(), "text/csv")}


#: What's asked for: (what the rule covers, the call, what the answer or the approvers read).
APP = {
    "a task's interval": ("plan_change", lambda p: ("PATCH", f"{M}/tasks/{p['grease']}", {"json": {"interval": 2}}),
                          "“Grease the bearings”: every 2 months, was every month"),
    "a task retired": ("plan_change", lambda p: ("POST", f"{M}/tasks/{p['walk']}/retire", {"json": {"reason": "Not worth it"}}),
                       "“Walk round” taken off the plan"),
    "a new task": ("plan_change", lambda p: ("POST", f"{M}/positions/{p['pump']}/tasks", {
        "json": {"name": "Check the seal", "interval": 6, "unit": "months"}}), "New task “Check the seal”: every 6 months"),
    "an RCM decision": ("plan_change", lambda p: ("PUT", f"{M}/failure-modes/{p['worn']}/decision", {"json": {
        "consequence": "operational", "decision": {"outcome": "on_condition", "task": "Listen to the bearing", "interval": 1,
                                                   "interval_unit": "months"}}}), "New task “Listen to the bearing”: every month"),
    "a drag on the RCM tab": ("plan_change", lambda p: ("POST", f"{M}/rcm/apply", {"json": {"operations": [
        {"do": "failure_modes.assign", "args": {"failure_mode_id": p["worn"], "functional_failure_id": p["second"]}},
        {"do": "tasks.link", "args": {"task_id": p["grease"], "failure_mode_id": p["worn"]}}]}}), "“Grease the bearings”"),
    "an interval worked out": ("plan_change", lambda p: ("POST", f"{M}/tasks/{p['check']}/optimise/use", {
        "json": {"pf_interval": 120, "pf_unit": "hours"}}), "“Inspect the belt”: every 60 hours, was every 25 hours"),
    "a design's changes to built items": ("plan_change", lambda p: ("POST", f"{M}/products/{p['product']}/apply", {
        "json": {"dry_run": False}}), "“Inspect the motor”: every 4 months, was every 3 months"),
    "an RCM worksheet": ("plan_change", lambda p: ("POST", f"{M}/positions/{p['belt']}/rcm/import", {
        "json": None, "files": _sheet()}), "New task “Walk the belt”: every week"),
    "a position retired": ("plan_change", lambda p: ("POST", f"{M}/positions/{p['belt']}/retire", {"json": {}}),
                           "“Belt” taken out of use"),
    "a work package": ("plan_change", lambda p: ("POST", f"{M}/packages", {"json": {
        "name": "Monthly round", "position_id": p["pump"], "every": 1, "unit": "months", "tasks": [p["grease"], p["walk"]]}}),
        "New package “Monthly round”: every month"),
    "a visit put off": ("defer_visit", lambda p: ("POST", f"{M}/visits/{p['walk']}/defer", {"json": {
        "to": "2199-01-01", "reason": "No crew"}}), "“Walk round”: due 1 Jan 2199"),
    "a visit skipped": ("skip_visit", lambda p: ("POST", f"{M}/visits/{p['walk']}/skip", {"json": {"reason": "Shut"}}),
                        "“Walk round”: the visit due"),
    "a job closed": ("close_job", lambda p: ("POST", f"{M}/work-orders/{p['job']}/close", {"json": {
        "actions": [{"kind": "repair", "notes": "Repacked"}], "notes": "Done"}}), "Close job #1 “Fix the seal”, done"),
}


def _tool(do, args):
    return lambda p: ("POST", f"{API}/{do}", {"json": args(p)})


TOOL = {
    "a task's interval": ("plan_change", _tool("tasks.update", lambda p: {"task_id": p["grease"], "interval": 2}),
                          APP["a task's interval"][2]),
    "an interval worked out": ("plan_change", _tool("rcm.optimise", lambda p: {
        "task_id": p["check"], "pf_interval": 120, "pf_unit": "hours", "use": True}), APP["an interval worked out"][2]),
    "how a position runs": ("plan_change", _tool("positions.update", lambda p: {"position_id": p["pump"], "operating_plan": {
        "plan": {"background": {"kind": "rate", "amount": 20, "per": "week"}}}}), ""),
    "a visit put off": ("defer_visit", _tool("visits.defer", lambda p: {
        "target_id": p["walk"], "to": "2199-01-01", "reason": "No crew"}), APP["a visit put off"][2]),
    "a job closed": ("close_job", _tool("work_orders.close", lambda p: {
        "work_order_id": p["job"], "actions": [{"kind": "repair", "notes": "Repacked"}]}), APP["a job closed"][2]),
}
CALLS = [("app", name) for name in APP] + [("api", name) for name in TOOL]


def _same_words(events) -> list:
    """Events as they're compared: ids by the order they're first met, without when and under which approval, nor the
    name of who made them (a request names its author; the tool's own calls here have only the account)."""
    text = json.dumps([[t, {k: v for k, v in p.items() if k not in ("draft_id", "approval", "at", "by_name")}] for t, p in events],
                      sort_keys=True, default=str)
    text = re.sub(r'"\d{4}-\d\d-\d\dT[^"]+"', '"then"', text)
    seen: dict = {}
    return json.loads(re.sub(r"[0-9a-f]{32}", lambda x: seen.setdefault(x[0], f"id{len(seen)}"), text))


def _by_type(events) -> list:
    return sorted(json.dumps(e, sort_keys=True) for e in events)


@pytest.mark.parametrize("way, name", CALLS, ids=[f"{w}: {n}" for w, n in CALLS])
def test_a_change_writes_the_same_whether_or_not_somebody_had_to_agree(team, monkeypatch, way, name):
    kind, call, says = (APP if way == "app" else TOOL)[name]

    def start():
        web = team()
        if way == "api":
            web.tools_in_the_team()
        plant = _plant(web)
        method, path, more = call(plant)
        bearer = web.token("alex") if way == "api" else None
        return web, lambda **headers: web.call(method, path, "alex", bearer=bearer, headers=headers, **more)

    def analyses(web):
        return web.db.strategy_analyses.count_documents({})

    # As it is with no gate at all, then in a team with no rules, and with one on something else.
    with monkeypatch.context() as gone:
        gone.setattr(gate, "through", lambda m, change: change.run(m))
        gone.setattr(gate, "decide", lambda m, trial, changes, write, **more: lambda: write(None))
        gone.setattr(gate, "check", lambda m, type, payload: None)
        gone.setattr(gate_ops.GateOps, "decide_one", lambda self, kind, context, change, subject, write, past=None: write(None))
        web, make = start()
        before = len(web.events())
        r = make()
        assert r.status_code == 200, r.text
        today, saved = _same_words(web.events()[before:]), analyses(web)
        assert today
    for other in (None, "close_job" if kind != "close_job" else "plan_change"):
        web, make = start()
        if other:
            web.rule(other)
        before = len(web.events())
        assert make().status_code == 200
        assert _same_words(web.events()[before:]) == today, other

    # With a rule that covers it: refused, nothing written, and the answer says who would be asked.
    web, make = start()
    web.rule(kind)
    before, was = web.events(), web.store.snapshot()
    r = make()
    assert r.status_code == 409, r.text
    held = r.json()["needs_approval"]
    assert (held["kind"], held["who"], held["now"]) == (kind, "Eli or Fay", False) and len(held["rules"]) == 1
    assert says in " ".join(held["says"]), held["says"]
    assert web.events() == before and web.store.snapshot() == was and analyses(web) == 0

    # Sent: what's asked is written down, and nothing else.
    if way == "app":
        r = make(**{"X-Approval": "send", "X-Approval-Reason": "Five%20clean%20checks"})
    else:
        method, path, more = call({k: v for k, v in _last_plant(web).items()})
        r = web.call("POST", f"{API}/approvals.send", "alex", bearer=web.token("alex"), json={
            "changes": [{"do": path.removeprefix(f"{API}/"), "args": more["json"]}], "reason": "Five clean checks"})
    assert r.status_code == 202, r.text
    request = r.json()["sent_for_approval"]
    assert request["reason"] == "Five clean checks" and request["waiting_for"] == "Eli or Fay"
    asked = [t for t, _ in web.events()[len(before):]]
    assert asked == (["plan_draft.opened", "plan_draft.sent", "approval.requested"] if kind == "plan_change" else
                     ["approval.requested"])
    assert analyses(web) == 0

    if name == "a task's interval" and way == "app":
        # The draft says what it changes, not every field the form sent.
        seen = web.call("GET", f"{M}/plan-drafts/{request['draft_id']}/preview", "eli")
        assert seen.status_code == 200, seen.text
        assert [c["says"] for c in seen.json()["changes"]] == ["every 2 months, was every month"]

    # Approved: it's made once, as whoever asked, and it's the same change.
    before = len(web.events())
    r = web.call("POST", f"{M}/approvals/{request['id']}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text
    made = web.events()[before:]
    assert [t for t, _ in made if t.startswith("approval.")] == ["approval.answered", "approval.finished"]
    made = [e for e in made if not e[0].startswith("approval.")]
    if kind == "plan_change":
        [(_, issued)] = made
        assert (issued["by"], issued["approval_id"]) == ("alex", request["id"])
        made = [(e["type"], e["payload"]) for e in issued["events"]]
    assert _by_type(_same_words(made)) == _by_type(today)
    assert analyses(web) == saved
    was = web.store.snapshot()
    web.store.rebuild()
    assert web.store.snapshot() == was


def _last_plant(web) -> dict:
    m, by = web.m(), {}
    for label in ("Position", "Task", "WorkOrder"):
        for n in m.s.nodes(m.org, label):
            by[n.get("name") or n.get("title")] = n["id"]
    return {"grease": by["Grease the bearings"], "walk": by["Walk round"], "pump": by["Feed pump"],
            "check": by["Inspect the belt"], "job": by["Fix the seal"]}


def test_with_no_rule_on_plans_nothing_is_copied_or_looked_up(team, monkeypatch):
    """What a change costs in a team that has no rule on it, and in a personal workspace: nothing more."""
    copies, copy = [], store.scratch_copy
    monkeypatch.setattr(store, "scratch_copy", lambda *a: copies.append(1) or copy(*a))
    web = team()
    plant = _plant(web)
    web.rule("close_job")
    copies.clear()
    path = f"{M}/tasks/{plant['grease']}"
    assert web.call("PATCH", path, "alex", {"interval": 2}).status_code == 200 and not copies
    web.rule("plan_change", when={"safety": True})
    assert web.call("PATCH", path, "alex", {"interval": 3}).status_code == 200 and copies  # looked at, and made
    assert web.m().explain_task(plant["grease"])["task"]["interval"] == 3
