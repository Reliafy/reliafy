"""Optimise… on a maintenance task (backend/maintenance/task_optimise.py): how often to do it from
the life model of the failure mode it prevents, the answer used (the task's interval, the saved
analysis as the mode's evidence, supported), both places (the model's row says which task it sets,
the task says which model it rests on), a refit flagged without changing the interval, and the
MCP action."""

import math

import pytest

from backend.tests.test_maintenance_rcm_api import api  # noqa: F401 - fixture
from backend.tests.test_rcm_intervals import _decision_in, _mode

M = "/api/maintenance"
# The TR-48 mower's spark plug: 24 plug lives, Weibull, $49 a planned change, $900 a failure.
PLUG = [{"name": "alpha", "value": 345.8092446733276}, {"name": "beta", "value": 2.5808620343628226}]


def _rate_at(alpha, beta, cp, cu, age):
    """The long-run cost rate at a replacement age, by its definition."""
    from scipy.integrate import quad

    def rel(t):
        return math.exp(-((t / alpha) ** beta))

    return (cp * rel(age) + cu * (1 - rel(age))) / quad(rel, 0, age)[0]


def _plug(api, outcome="fixed_interval", task="Replace spark plugs", interval=100, unit="hours"):
    mode_id, decision = _mode(api, outcome=outcome, task=task, interval=interval, unit=unit)
    pos = api.get(f"{M}/failure-modes/{mode_id}/tasks").json()
    position_id = (pos.get("position") or {}).get("id") or api.get(f"{M}/positions").json()["positions"][-1]["id"]
    model = api.post("/api/models/from-params", json={"name": "Spark plug life", "distribution": "weibull",
                                                       "params": PLUG, "unit": "hours"}).json()
    r = api.post(f"{M}/positions/{position_id}/models", json={"model_id": model["id"], "failure_mode_ids": [mode_id]})
    assert r.status_code == 200, r.text
    api.patch(f"{M}/tasks/{decision['task_id']}", json={"cost": 49})
    return mode_id, decision["task_id"], position_id, model["id"]


def test_the_plug_is_optimised_at_96_hours_and_used_as_supported_evidence(api):
    mode_id, task_id, position_id, model_id = _plug(api)
    r = api.post(f"{M}/tasks/{task_id}/optimise", json={})
    assert r.status_code == 200, r.text
    row = r.json()["modes"][0]
    assert row["calculator"] == "replacement" and row["model"]["id"] == model_id and row["model"]["source"] == "position"
    assert row["inputs"]["planned_cost"] == {"value": 49.0, "source": "task", "text": row["inputs"]["planned_cost"]["text"]}
    assert row["inputs"]["unplanned_cost"]["value"] is None  # nothing saved before: the user types it
    assert "what a failure costs" in row["problem"]
    r = api.post(f"{M}/tasks/{task_id}/optimise", json={"unplanned_cost": 900})
    row = r.json()["modes"][0]
    assert row["use"] == {"value": 96, "unit": "hours"}
    assert row["words"].startswith("Replace every 96 hours")
    # Use every 96 h: the task's interval, the analysis saved and linked, the check reads supported.
    used = api.post(f"{M}/tasks/{task_id}/optimise/use", json={"unplanned_cost": 900})
    assert used.status_code == 200, used.text
    u = used.json()
    assert (u["interval"], u["unit"], u["evidence_linked"], u["evidence_status"]) == (96, "hours", True, "supported")
    sheet = api.get(f"{M}/positions/{position_id}/rcm?scope=this").json()
    d = _decision_in(sheet, mode_id)
    assert d["interval"] == 96 and d["status"] == "supported"
    assert d["evidence"] == {"type": "strategy_analysis", "id": u["analysis"]["id"]}
    # Saved analyses appear in Strategy's list too.
    names = [a["name"] for a in api.get("/api/strategy/analyses").json()["analyses"]]
    assert "Seal leaks: replacement interval" in names
    # Both places: the model's row says which task it sets; the task says which model it rests on.
    links = api.get(f"{M}/position-models?position_ids={position_id}").json()["links"]
    sets = next(x for x in links if x["model_id"] == model_id)["used_by"]["tasks"]
    assert [(t["task_id"], t["interval"], t["moved"]) for t in sets] == [(task_id, 96, False)]
    assert api.get(f"{M}/model-tasks?model_ids={model_id}").json()["tasks"][model_id][0]["task_id"] == task_id
    basis = api.get(f"{M}/tasks/{task_id}/interval-basis").json()["rests_on"]
    assert basis[0]["model"]["id"] == model_id and basis[0]["moved"] is False
    # Optimise again starts from what it used: the same model and the failure cost saved.
    again = api.post(f"{M}/tasks/{task_id}/optimise", json={}).json()["modes"][0]
    assert again["model"]["source"] == "optimised" and again["inputs"]["unplanned_cost"]["source"] == "analysis"
    assert again["use"] == {"value": 96, "unit": "hours"}

    # The model refitted: flagged as moved everywhere, the interval left as it was.
    refit = api.put(f"/api/models/{model_id}/params", json={
        "distribution": "weibull", "unit": "hours",
        "params": [{"name": "alpha", "value": 420.0}, {"name": "beta", "value": 2.58}]})
    assert refit.status_code == 200, refit.text
    d = _decision_in(api.get(f"{M}/positions/{position_id}/rcm?scope=this").json(), mode_id)
    assert d["interval"] == 96 and "optimum may have moved" in d["summary"] and d["refitted"]
    assert api.get(f"{M}/tasks/{task_id}/interval-basis").json()["rests_on"][0]["moved"] is True
    assert api.post(f"{M}/tasks/{task_id}/optimise", json={}).json()["modes"][0]["moved"] is True


def test_a_replacement_shows_the_cost_rate_at_the_tasks_own_interval(api):
    """The task's interval now, in the model's unit, priced beside the optimum: the figure P-F and failure
    finding already give."""
    mode_id, task_id, position_id, _model = _plug(api, interval=200)
    row = api.post(f"{M}/tasks/{task_id}/optimise", json={"unplanned_cost": 900}).json()["modes"][0]
    now = row["result"]["current"]
    assert (now["interval"], now["task_interval"], now["task_unit"]) == (200, 200, "hours")
    assert now["cost_rate"] == pytest.approx(_rate_at(345.8092446733276, 2.5808620343628226, 49, 900, 200), rel=1e-6)
    assert now["above_minimum"] == pytest.approx(now["cost_rate"] / row["result"]["optimal_cost_rate"] - 1)
    # Used: the analysis saved as the evidence keeps the interval it was compared with.
    used = api.post(f"{M}/tasks/{task_id}/optimise/use", json={"unplanned_cost": 900}).json()
    saved = api.get(f"/api/strategy/analyses/{used['analysis']['id']}").json()
    assert saved["inputs"]["current_interval"] == 200 and saved["results"]["current"]["interval"] == 200
    # The task now runs at the optimum, rounded down: next to nothing above it.
    row = api.post(f"{M}/tasks/{task_id}/optimise", json={}).json()["modes"][0]
    assert row["result"]["current"]["interval"] == 96
    assert 0 <= row["result"]["current"]["above_minimum"] < 0.001


@pytest.mark.parametrize("unit, interval, hours", [("days", 10, 240), ("weeks", 1, 168)])
def test_the_interval_now_is_read_in_the_models_unit(api, unit, interval, hours):
    _mode_id, task_id, _position, _model = _plug(api, interval=interval, unit=unit)
    now = api.post(f"{M}/tasks/{task_id}/optimise", json={"unplanned_cost": 900}).json()["modes"][0]["result"]["current"]
    assert now["interval"] == pytest.approx(hours) and (now["task_interval"], now["task_unit"]) == (interval, unit)


def test_a_check_takes_half_the_pf_interval(api):
    mode_id, decision = _mode(api, outcome="on_condition", task="Check the belt", interval=50, unit="hours")
    r = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={})
    row = r.json()["modes"][0]
    assert row["calculator"] == "pf" and "P-F interval" in row["problem"]
    row = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={"pf_interval": 127, "pf_unit": "hours"}).json()["modes"][0]
    assert row["use"] == {"value": 63, "unit": "hours"} and row["range"] is None
    u = api.post(f"{M}/tasks/{decision['task_id']}/optimise/use", json={"pf_interval": 127, "pf_unit": "hours"}).json()
    assert u["interval"] == 63 and u["evidence_status"] == "supported"
    # Optimise again starts from the P-F interval saved.
    again = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={}).json()["modes"][0]
    assert again["inputs"]["pf_interval"]["value"] == 127 and again["use"]["value"] == 63


def test_no_model_says_so_and_routine_work_has_nothing_to_optimise(api):
    mode_id, decision = _mode(api, outcome="fixed_interval", task="Replace the seal", interval=6, unit="months")
    row = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={}).json()["modes"][0]
    assert row["model"] is None and "No life model is linked" in row["no_model"]
    assert row["choices"] == []
    # A model chosen from the user's models: a calendar task takes it through the duty (here none: all the time).
    model = api.post("/api/models/from-params", json={"name": "Seal life", "distribution": "weibull",
                                                       "params": [{"name": "alpha", "value": 8760}, {"name": "beta", "value": 3}],
                                                       "unit": "hours"}).json()
    row = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={
        "model_type": "model", "model_id": model["id"], "planned_cost": 100, "unplanned_cost": 2000}).json()["modes"][0]
    assert row["model"]["source"] == "chosen" and row["use"]["unit"] == "months" and row["converted"]
    assert 0 < row["use"]["value"] < 12
    bad = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={"nope": 1})
    assert bad.status_code == 422 and "Unknown input: nope" in bad.json()["detail"]
    routine = api.post(f"{M}/positions", json={"name": "Hut"}).json()
    task = api.post(f"{M}/tasks", json={"subject": {"kind": "position", "id": routine["id"]}, "name": "Sweep",
                                        "interval": 1, "unit": "weeks"})
    if task.status_code == 200:
        body = api.post(f"{M}/tasks/{task.json()['id']}/optimise", json={}).json()
        assert body["modes"] == []


def test_round_down_matches_the_apps_use():
    from backend.maintenance.task_optimise import round_down

    assert [round_down(v) for v in (96.00008, 101.02, 63.5, 14885, 4.27, 0)] == [96, 101, 63, 14800, 4.2, None]


def test_mcp_optimise_task_action(api):
    from backend.maintenance import mcp_tools

    mcp_tools.register()
    try:
        assert "rcm.optimise" in mcp_tools.TOOL_TABLES["maintenance"][1]
    finally:
        mcp_tools.unregister()


def test_an_lsa_with_an_unpriced_trade_is_never_the_whole_planned_cost(api):
    mode_id, task_id, position_id, model_id = _plug(api)
    api.patch(f"{M}/tasks/{task_id}", json={"cost": None, "resources": {
        "labour": [{"trade": "Unpriced fitter", "people": 1, "hours": 0.3}],
        "consumables": [{"name": "Spark plug", "qty": 2, "unit": "each", "cost": 11}]}})
    row = api.post(f"{M}/tasks/{task_id}/optimise", json={"unplanned_cost": 900}).json()["modes"][0]
    planned = row["inputs"]["planned_cost"]
    assert planned["source"] == "task_partial" and "Unpriced fitter" in planned["text"]


def test_the_failure_modes_own_failure_cost_is_what_optimise_reads(api):
    """The failure cost entered on the mode (failure_costs.py), with its downtime at the cost of an hour
    down, is the unplanned cost Optimise starts from: the same figure the forecast charges."""
    mode_id, task_id, _position_id, _model_id = _plug(api)
    api.patch(f"{M}/failure-modes/{mode_id}", json={"failure_cost": 800, "downtime_hours": 4, "downtime_rate": 25})
    row = api.post(f"{M}/tasks/{task_id}/optimise", json={}).json()["modes"][0]
    assert row["inputs"]["unplanned_cost"]["value"] == 900 and row["inputs"]["unplanned_cost"]["source"] == "mode"
    assert row["use"] == {"value": 96, "unit": "hours"}


def test_a_task_on_a_calendar_rule_can_keep_it_at_the_nearest_step(api):
    mode_id, decision = _mode(api, outcome="on_condition", task="Check the belt", interval=1, unit="months")
    task_id = decision["task_id"]
    r = api.patch(f"{M}/tasks/{task_id}", json={"rule": {"kind": "weekly", "weekdays": ["Monday"]}})
    assert r.status_code == 200, r.text
    body = {"pf_interval": 120, "pf_unit": "days"}
    out = api.post(f"{M}/tasks/{task_id}/optimise", json=body).json()
    row = out["modes"][0]
    assert out["task"]["rule_text"] == "every Monday"
    # Half of 120 days, in the task's own unit, rounded down: 8 weeks; as a rule, every 8 weeks on Monday.
    assert row["use"] == {"value": 8, "unit": "weeks"}
    assert row["use_rule"]["words"] == "every 8 weeks on Monday"
    u = api.post(f"{M}/tasks/{task_id}/optimise/use", json={**body, "as_rule": True}).json()
    assert u["rule_text"] == "every 8 weeks on Monday"
    task = api.get(f"{M}/tasks/{task_id}/lsa").json()["task"]
    assert task["rule"]["every"] == 8 and (task["interval"], task["unit"]) == (8, "weeks")


def _optimal_age(alpha, beta, cp, cf):
    """The cost-optimal replacement age by direct minimisation of (cp R(T) + cf F(T)) / ∫0^T R(t) dt."""
    import numpy as np
    from scipy import integrate, optimize

    R = lambda t: np.exp(-(t / alpha) ** beta)  # noqa: E731
    rate = lambda T: (cp * R(T) + cf * (1 - R(T))) / integrate.quad(R, 0, T)[0]  # noqa: E731
    return optimize.minimize_scalar(rate, bounds=(1, 5 * alpha), method="bounded").x


def test_a_labour_only_lsa_gives_way_to_the_class_s_planned_replacement_cost(api):
    """A scheduled replacement whose LSA prices only its labour (6 h of a
    fitter at $95 = $570) costs what a planned replacement costs in its class ($1,900), in Optimise and
    in the forecasts; a typed cost still wins. On the plug's life (Weibull 345.8 h, 2.58) with $900 a
    failure, a $190 class figure against $57 of labour moves the optimum by more than 20 h."""
    mode_id, task_id, position_id, model_id = _plug(api)
    assert api.patch(f"{M}/positions/{position_id}", json={"position_class": "Spark plug"}).status_code == 200
    r = api.put(f"{M}/classes/costs", json={"position_class": "Spark plug", "planned_cost": 190, "failure_cost": 900})
    assert r.status_code == 200, r.text
    api.put(f"{M}/trade-rates", json={"trade": "fitter", "rate": 95})
    task = api.patch(f"{M}/tasks/{task_id}", json={"cost": None, "resources": {
        "labour": [{"trade": "fitter", "people": 1, "hours": 0.6}]}}).json()  # $57 of labour, no parts
    assert task["cost"]["amount"] == 190 and task["cost"]["source"] == "class"
    row = api.post(f"{M}/tasks/{task_id}/optimise", json={"unplanned_cost": 900}).json()["modes"][0]
    planned = row["inputs"]["planned_cost"]
    assert planned["value"] == 190 and planned["source"] == "class" and "only labour" in planned["text"]
    # By hand: the optimum at $190 / $900 (was worked out at $57 / $900).
    best = _optimal_age(345.8092446733276, 2.5808620343628226, 190, 900)
    assert abs(row["use"]["value"] - best) <= 1
    assert abs(row["use"]["value"] - _optimal_age(345.8092446733276, 2.5808620343628226, 57, 900)) > 20
    # With parts in its LSA, the LSA is the whole cost again; a typed cost always wins.
    task = api.patch(f"{M}/tasks/{task_id}", json={"resources": {
        "labour": [{"trade": "fitter", "people": 1, "hours": 0.6}],
        "consumables": [{"name": "Spark plug", "qty": 2, "unit": "each", "cost": 22}]}}).json()
    assert (task["cost"]["amount"], task["cost"]["source"]) == (79, "lsa")
    assert api.patch(f"{M}/tasks/{task_id}", json={"cost": 49}).json()["cost"]["source"] == "typed"


def test_failure_finding_says_the_chance_failed_today_from_the_last_test(monkeypatch):
    """A relief valve tested last on 28 Aug 2025, read on 7 Dec 2026: 466 days, at 24 h a day (no
    duty) 11,184 h. Exponential at 2.5e-6 /h: F = 1 − e^(−0.02796) = 2.757%. That is today's
    chance, apart from ``current`` (the average over the task's whole interval)."""
    import math

    import pytest

    from backend.maintenance import task_optimise
    from backend.maintenance.service import PROJECTORS, Maintenance
    from backend.maintenance.store import GraphStore

    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-ff-today", "tester")
    pid = m.create_position("Relief valve")["id"]
    task = m.create_task(pid, "Proof test", 12, unit="months", last_done="2025-08-28")
    monkeypatch.setattr(m, "today", lambda: "2026-12-07")
    life = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 2.5e-6}], "unit": "hours"}
    info = task_optimise._task_info(m, task["id"])
    assert info["last_done"] == "2025-08-28"
    got = task_optimise._failed_today(m, {"id": pid}, info, life)
    assert got["days"] == 466 and got["age"] == pytest.approx(11184)
    assert got["chance_failed"] == pytest.approx(1 - math.exp(-2.5e-6 * 11184), rel=1e-9)
    assert got["chance_failed"] == pytest.approx(0.02757, abs=1e-5)
    # In days: the same age in the model's own unit.
    days = {**life, "params": [{"name": "failure_rate", "value": 2.5e-6 * 24}], "unit": "days"}
    assert task_optimise._failed_today(m, {"id": pid}, info, days)["chance_failed"] == pytest.approx(got["chance_failed"])
    # Never tested: no figure.
    fresh = task_optimise._task_info(m, m.create_task(pid, "Other test", 12, unit="months")["id"])
    assert task_optimise._failed_today(m, {"id": pid}, fresh, life) is None


@pytest.mark.parametrize("unit, rate", [("hours", 3e-6), ("days", 3e-6 * 24), ("years", 3e-6 * 24 * 365.25)])
def test_a_saved_calculations_rate_is_read_in_the_rates_own_unit(api, unit, rate):
    """A trip valve that fails 3 times in a million hours, 1% of the time failed unseen: tested about every 2 x 1% / rate
    = 6,667 h, 9 months. The calculation saved as its evidence gives its answer in months and its rate in ``unit``."""
    mode_id, decision = _mode(api, outcome="failure_finding", task="Test the trip", interval=6, unit="months", hidden=True,
                              consequence="safety")
    saved = api.post("/api/strategy/analyses", json={"name": "Trip test", "kind": "failure_finding_interval", "inputs": {
        "distribution_id": "exponential", "params": [{"name": "failure_rate", "value": rate}], "model_unit": unit,
        "target_unavailability": 0.01, "unit": "months"}}).json()
    assert saved["results"]["recommended"] == {"value": 9, "unit": "months"}
    r = api.put(f"{M}/failure-modes/{mode_id}/decision", json={"decision": {
        "outcome": "failure_finding", "task": "Test the trip", "interval": 6, "interval_unit": "months",
        "evidence": {"type": "strategy_analysis", "id": saved["id"]}}})
    assert r.status_code == 200, r.text
    row = api.post(f"{M}/tasks/{decision['task_id']}/optimise", json={}).json()["modes"][0]
    assert row["model"]["source"] == "analysis" and row["model"]["unit"] == unit
    assert row["use"] == {"value": 9, "unit": "months"}
    # At the six months it's done at now: about rate x interval / 2.
    assert row["result"]["current"]["mean_unavailability"] == pytest.approx(3e-6 * 6 * 730.5 / 2, rel=0.01)
    used = api.post(f"{M}/tasks/{decision['task_id']}/optimise/use", json={}).json()
    assert (used["interval"], used["unit"], used["evidence_status"]) == (9, "months", "supported")
