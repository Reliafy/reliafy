"""Value of a scheduled task and layered visits (backend/maintenance/task_value.py, gap 2.7): the
numbers RePyability gives, through the app's records, and the MCP twin."""

import pytest

from backend.tests.test_maintenance_rcm_api import api  # noqa: F401 - fixture
from backend.tests.test_task_optimise import PLUG, _plug

M = "/api/maintenance"


def test_the_plug_change_is_worth_what_repyability_says(api):
    """A plug changed every 100 operating hours against running to failure, over 12 months on a
    position with no duty (24 h a day): the app's figure is task_value's, worked out by hand here."""
    import surpyval as surv
    from repyability import NonRepairable
    from repyability.schedule import Continuous, DutyPlan, Replaces, Task, Usage, task_value

    mode_id, task_id, position_id, _ = _plug(api)
    r = api.post(f"{M}/tasks/{task_id}/value", json={"unplanned_cost": 900})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["window"]["months"] == 12 and "not discounted" in out["money"]
    row = out["modes"][0]
    assert row["costs"] == {"planned": 49.0, "unplanned": 900.0, "planned_source": "task", "unplanned_source": "typed"}
    assert row["method"] == "exact" and row["value"] == pytest.approx(row["cost_without"] - row["cost_with"], rel=1e-5)
    assert row["failures_avoided"] > 0 and row["value"] > 0
    assert row["task_cost"] == pytest.approx(49.0 * row["count"])
    # PLUG carries no bounds: no range, never made up.
    assert row["range"] is None
    # Nothing fitted: from new, 24 h a day; every 100 h is 87 changes in the year.
    assert row["age"] == 0 and row["count"] == 87
    assert row["value"] == pytest.approx(900 * (row["failures_without"] - row["failures_with"]) - 49 * 87, rel=1e-5)
    # The same call straight to RePyability.
    from datetime import date, timedelta

    start = date.fromisoformat(out["window"]["start"])
    end_excl = date.fromisoformat(out["window"]["end"]) + timedelta(days=1)
    usage = DutyPlan(Continuous()).forecast(start, end_excl)
    part = NonRepairable(surv.Weibull.from_params([p["value"] for p in PLUG]), unplanned_cost=900.0)
    lib = task_value(Task("plug", every=Usage(100, "hours"), last_done_reading=0.0, cost=49.0), Replaces(part),
                     usage, age=0.0, unit="hours")
    assert row["value"] == pytest.approx(float(lib.total["value"]), rel=1e-5)
    assert row["failures_avoided"] == pytest.approx(float(lib.total["failures_avoided"]), rel=1e-5)


def test_a_range_comes_from_the_parameters_bounds(api, monkeypatch):
    """A fitted model's 90% bounds: the value with each parameter at each end, one at a time."""
    from backend.maintenance import task_value as tv

    mode_id, task_id, position_id, model_id = _plug(api)
    real = tv._replacement_rows

    def bounded(*a, **k):
        rows = real(*a, **k)
        rows[0]["model"]["params"] = [{**PLUG[0], "ci": [300.0, 400.0]}, {**PLUG[1], "ci": [2.0, 3.2]}]
        return rows

    monkeypatch.setattr(tv, "_replacement_rows", bounded)
    row = api.post(f"{M}/tasks/{task_id}/value", json={"unplanned_cost": 900, "months": 6}).json()["modes"][0]
    rng = row["range"]
    assert rng["level"] == 0.9 and rng["sided"] == "two" and rng["lower"] <= row["value"] <= rng["upper"]
    assert len(rng["cases"]) == 4


def test_a_condition_check_says_why_it_has_no_value(api):
    from backend.tests.test_rcm_intervals import _mode

    _, decision = _mode(api, outcome="on_condition", task="Check the belt", interval=50, unit="hours")
    row = api.post(f"{M}/tasks/{decision['task_id']}/value", json={}).json()["modes"][0]
    assert "condition check" in row["none"]
    bad = api.post(f"{M}/tasks/{decision['task_id']}/value", json={"months": 500})
    assert bad.status_code == 422


def test_the_mcp_action_takes_value_and_months():
    """maintenance rcm.optimise with value true (its REST and CLI twins come from the same table)."""
    from backend.maintenance import mcp_tools

    assert {"value", "months"} <= set(mcp_tools.RCM["optimise"][1].split())


def _layered_package(api):
    """A filter changed at every visit and a pump at every 4th, visits every 60 days at $50 each:
    RePyability's own worked example (optimal_layered_visits' docstring)."""
    pos = api.post(f"{M}/positions", json={"name": "Skid"}).json()
    fn = api.post(f"{M}/positions/{pos['id']}/functions", json={"text": "Pump water"}).json()
    ff = api.post(f"{M}/functions/{fn['id']}/failures", json={"text": "No flow"}).json()
    tasks = {}
    for text, task, (scale, shape), cp, cu in (("Filter blocks", "Change the filter", (90.0, 3.0), 20, 1000),
                                               ("Pump wears", "Replace the pump", (700.0, 2.5), 400, 2500)):
        mode = api.post(f"{M}/positions/{pos['id']}/failure-modes",
                        json={"text": text, "functional_failure_id": ff["id"]}).json()
        d = api.put(f"{M}/failure-modes/{mode['id']}/decision", json={
            "consequence": "operational", "decision": {"outcome": "fixed_interval", "task": task, "interval": 60,
                                                       "interval_unit": "days"}}).json()["decision"]
        model = api.post("/api/models/from-params", json={
            "name": f"{task} life", "distribution": "weibull", "unit": "days",
            "params": [{"name": "alpha", "value": scale}, {"name": "beta", "value": shape}]}).json()
        assert api.post(f"{M}/positions/{pos['id']}/models",
                        json={"model_id": model["id"], "failure_mode_ids": [mode["id"]]}).status_code == 200
        api.patch(f"{M}/tasks/{d['task_id']}", json={"cost": cp})
        # The failure's cost, as Optimise reads it (saved with a replacement analysis).
        api.post(f"{M}/tasks/{d['task_id']}/optimise/use", json={"unplanned_cost": cu})
        tasks[task] = d["task_id"]
    pkg = api.post(f"{M}/packages", json={
        "name": "Skid visit", "position_id": pos["id"], "every": 60, "unit": "days",
        "tasks": [tasks["Change the filter"], {"task_id": tasks["Replace the pump"], "visit_rule": "nth",
                                                "every_nth": 4}]})
    assert pkg.status_code == 200, pkg.text
    api.patch(f"{M}/packages/{pkg.json()['id']}", json={"visit_cost": 50})
    return pkg.json()["id"], tasks


def test_layered_visits_are_repyabilitys_worked_example(api):
    from repyability import layered_cost_rate

    pkg_id, tasks = _layered_package(api)
    r = api.get(f"{M}/packages/{pkg_id}/layered")
    assert r.status_code == 200, r.text
    d = r.json()
    assert "none" not in d, d.get("none")
    assert d["light"]["task_id"] == tasks["Change the filter"] and d["deep"]["task_id"] == tasks["Replace the pump"]
    assert d["deep"]["ratio"] == 4 and d["visit_cost"] == 50
    # Now: every 60 days, the pump every 4th: 7.873 a day (the library's doctest), a year of 365.25 days.
    assert d["now"]["cost_a_year"] == pytest.approx(7.873 * 365.25, rel=1e-3)
    # The best: every 29.9 days, the pump every 10th, 5.836 a day.
    assert (d["best"]["ratio"], round(d["best"]["interval"], 1)) == (10, 29.9)
    assert d["best"]["cost_a_year"] == pytest.approx(5.836 * 365.25, rel=1e-3)
    assert d["best"]["cost_a_year"] < d["now"]["cost_a_year"] < d["run_to_failure_a_year"]
    assert [x["ratio"] for x in d["by_ratio"]] == list(range(1, 13))
    assert layered_cost_rate  # the same library call
    # Picking a task that isn't one done every visit is refused.
    bad = api.get(f"{M}/packages/{pkg_id}/layered", params={"light_task_id": tasks["Replace the pump"]})
    assert bad.status_code == 422


def test_a_package_with_one_layer_says_what_it_needs(api):
    pkg_id, tasks = _layered_package(api)
    api.patch(f"{M}/packages/{pkg_id}", json={"tasks": [{"task_id": tasks["Replace the pump"], "visit_rule": "every"}]})
    d = api.get(f"{M}/packages/{pkg_id}/layered").json()
    assert "every few visits" in d["none"]


def test_an_input_the_value_doesnt_take_is_named(api):
    mode_id, task_id, _, _ = _plug(api)
    for name in ("task_id", "report_id", "model", "as_rule", "self", "nope"):
        r = api.post(f"{M}/tasks/{task_id}/value", json={"unplanned_cost": 900, name: "x"})
        assert r.status_code == 422 and name in r.json()["detail"], (name, r.text)
    for name in ("months", "failure_mode_id", "model_type", "model_id", "planned_cost", "unplanned_cost"):
        for value in (True, [], ["x"], {}, {"a": 1}, "nope", None):
            r = api.post(f"{M}/tasks/{task_id}/value", json={"failure_mode_id": mode_id, name: value})
            assert r.status_code in (200, 404, 422), (name, value, r.text)
