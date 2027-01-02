"""A decision's timing over HTTP and MCP: a calendar pattern in the decision itself, every read
sent back as it came, and a field it doesn't take refused rather than dropped."""

import pytest

from backend.tests.test_maintenance_mcp import _do, _get, _ok, _session, env  # noqa: F401
from backend.tests.test_maintenance_rcm_api import api  # noqa: F401

pytestmark = pytest.mark.usefixtures("mcp_on")

M = "/api/maintenance"
SEPTEMBER = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}


def _mode(api, text="Strainer blocked"):
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    return pump, api.post(f"{M}/positions/{pump['id']}/failure-modes", json={"text": text}).json()["id"]


def test_the_route_takes_a_pattern_and_reads_it_back(api):
    pump, fm = _mode(api)
    r = api.put(f"{M}/failure-modes/{fm}/decision", json={"consequence": "operational", "decision": {
        "outcome": "fixed_interval", "task": "Clean the strainer", "interval": 12, "interval_unit": "months",
        "rule": SEPTEMBER}})
    assert r.status_code == 200, r.text
    d = r.json()["decision"]
    assert d["rule_text"] == "the first Monday of September, every year" and d["tasks"][0]["next_due"][5:7] == "09"
    def tasks():
        return api.get(f"{M}/positions/{pump['id']}").json()["tasks"]

    task = tasks()[0]
    assert task["rule"]["month"] == 9 and task["next_due"] == d["tasks"][0]["next_due"]
    # Everything a read adds may come back with it, and changes nothing.
    again = api.put(f"{M}/failure-modes/{fm}/decision", json={"decision": d})
    assert again.status_code == 200, again.text
    assert tasks() == [task]
    combo = api.post(f"{M}/failure-modes/{fm}/tasks", json={
        "name": "Look at the strainer", "outcome": "on_condition", "rule": {"kind": "weekly", "weekdays": ["Friday"]}})
    assert combo.status_code == 200 and combo.json()["rule_text"] == "every Friday"
    whole = next(x for p in api.get(f"{M}/positions/{pump['id']}/rcm").json()["positions"] for x in p["unassigned"])
    assert api.put(f"{M}/failure-modes/{fm}/decision", json={"decision": whole["decision"]}).status_code == 200


@pytest.mark.parametrize("body, says", [
    ({"decision": {"outcome": "fixed_interval", "task": "Clean", "interval": 1, "unit": "months"}}, "doesn't take unit"),
    ({"decision": {"outcome": "fixed_interval", "task": "Clean", "interval": 1}, "rule": SEPTEMBER},
     "timing goes inside decision"),
    ({"decision": {"outcome": "fixed_interval", "task": "Clean", "rule": {"kind": "yearly", "weekday": "Monday"}}},
     "month")])
def test_the_route_refuses_what_it_doesnt_take(api, body, says):
    _pump, fm = _mode(api)
    r = api.put(f"{M}/failure-modes/{fm}/decision", json=body)
    assert r.status_code == 422 and says in r.json()["detail"], r.text
    r = api.post(f"{M}/failure-modes/{fm}/tasks", json={"name": "Clean", "interval": 1, "strict": False})
    assert r.status_code == 422 and "doesn't take strict" in r.json()["detail"]


def test_over_mcp_a_decision_and_a_further_task_take_a_pattern(env):
    async def flow(client):
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))
        fm = _ok(await _do(client, "maintenance", "failure_modes.add", position_id=pump["id"], text="Strainer blocked"))
        made = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=fm["id"],
                             consequence="operational", decision={"outcome": "fixed_interval",
                                                                  "task": "Clean the strainer", "rule": SEPTEMBER}))
        more = _ok(await _do(client, "maintenance", "failure_modes.add_task", failure_mode_id=fm["id"],
                             name="Look at it", outcome="on_condition", rule={"kind": "weekly", "weekdays": ["Friday"]}))
        read = _ok(await _get(client, "failure_mode", fm["id"]))
        again = _ok(await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=fm["id"],
                              decision=read["decision"]))
        wrong = await _do(client, "maintenance", "failure_modes.decide", failure_mode_id=fm["id"],
                          decision={"outcome": "fixed_interval", "task": "Clean the strainer", "cadence": "yearly"})
        return made, more, read, again, wrong

    made, more, read, again, wrong = _session(env["token"], flow)
    assert made["decision"]["rule_text"] == "the first Monday of September, every year"
    assert more["rule_text"] == "every Friday"
    assert [o.get("rule_text") for o in again["decision"]["outcomes"]] == [
        "the first Monday of September, every year", "every Friday"] == [
        o.get("rule_text") for o in read["decision"]["outcomes"]]
    assert wrong.is_error and "doesn't take cadence" in wrong.content[0].text
