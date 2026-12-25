"""Gap 3.4: Download as Python for Strategy's optimal replacement and failure-finding results. The script works the
answer out with SurPyval and RePyability from the calculator's inputs, and every number it prints is the page's,
the 90% interval on the answer included (the same draws, the same seed)."""

import numpy as np
import pytest
import surpyval

from backend.tests.python_scripts import close, run
from backend.tests.test_test_plan_export import client  # noqa: F401 - a fixture


def _fit():
    rng = np.random.default_rng(1)
    m = surpyval.Weibull.fit(1000 * rng.weibull(2.5, 30))
    params = [{"name": "alpha", "value": float(m.params[0])}, {"name": "beta", "value": float(m.params[1])}]
    return params, np.asarray(m.covariance()).tolist()


def _both(client, tmp_path, kind, body):
    url = {"optimal-replacement": "/api/strategy/optimal-replacement", "failure-finding": "/api/strategy/failure-finding"}
    answer = client.post(url[kind], json=body)
    assert answer.status_code == 200, answer.text
    script = client.post(f"/api/strategy/{kind}/export.py", json=body)
    assert script.status_code == 200, script.text
    assert script.headers["content-type"].startswith("text/x-python")
    assert "requirements: surpyval==" in script.text and "repyability==" in script.text
    return answer.json(), run(script.text, tmp_path)


@pytest.fixture()
def saved_fit(monkeypatch):
    """A saved model "m1" whose fit has these parameters and covariance (the lookup itself is tested in
    test_strategy_interval.py)."""
    from backend.services import strategy_uncertainty

    params, cov = _fit()
    monkeypatch.setattr(strategy_uncertainty, "saved_covariance",
                        lambda db, model_id, owners, dist, sent: cov if model_id == "m1" else None)
    return params


def test_optimal_replacement_script_prints_the_page_numbers(client, tmp_path, saved_fit):  # noqa: F811
    body = {"distribution_id": "weibull", "params": saved_fit, "planned_cost": 100, "unplanned_cost": 1000,
            "unit": "hours", "model_id": "m1", "model_name": "Bearings"}
    page, out = _both(client, tmp_path, "optimal-replacement", body)
    close(out["Optimal replacement age"]["value"], page["optimal_time"])
    close(out["Cost rate at the optimum"]["value"], page["optimal_cost_rate"])
    close(out["Run-to-failure cost rate"]["value"], page["run_to_failure_cost_rate"])
    ci = page["optimal_time_interval"]
    assert ci["method"] == "parameter draws from the fit's covariance"
    got = out["Best age, 90% two-sided"]
    close(got["low"], ci["lower"])
    close(got["high"], ci["upper"])


def test_the_script_prices_the_interval_in_use_now(client, tmp_path, saved_fit):  # noqa: F811
    body = {"distribution_id": "weibull", "params": saved_fit, "planned_cost": 100, "unplanned_cost": 1000,
            "unit": "hours", "current_interval": 700}
    page, out = _both(client, tmp_path, "optimal-replacement", body)
    assert page["current"]["above_minimum"] > 0
    close(out["Interval now"]["value"], 700)
    close(out["Cost rate now"]["value"], page["current"]["cost_rate"])
    close(out["Cost rate now, share above the lowest"]["value"], page["current"]["above_minimum"])


def test_typed_parameters_give_no_interval_in_the_script(client, tmp_path):  # noqa: F811
    body = {"distribution_id": "weibull", "params": [{"name": "alpha", "value": 4146.7}, {"name": "beta", "value": 3.073}],
            "planned_cost": 2500, "unplanned_cost": 14000, "unit": "hours"}
    page, out = _both(client, tmp_path, "optimal-replacement", body)
    close(out["Optimal replacement age"]["value"], page["optimal_time"])
    assert "Best age, 90% two-sided" not in out and page["optimal_time_interval"] is None


def test_failure_finding_script_with_the_delta_interval(client, tmp_path, saved_fit):  # noqa: F811
    body = {"distribution_id": "weibull", "params": saved_fit, "target_availability": 0.99, "unit": "hours",
            "model_id": "m1"}
    page, out = _both(client, tmp_path, "failure-finding", body)
    close(out["Test interval"]["value"], page["interval"])
    got = out["Test interval, 90% two-sided"]
    close(got["low"], page["interval_ci"]["lower"])
    close(got["high"], page["interval_ci"]["upper"])


def test_failure_finding_script_one_parameter_and_not_renewed(client, tmp_path):  # noqa: F811
    body = {"distribution_id": "exponential", "unit": "Months", "target_availability": 0.99, "renewed_at_test": False,
            "params": [{"name": "failure_rate", "value": 0.002491, "ci": [0.001739, 0.00357]}], "test_duration": 0.01}
    page, out = _both(client, tmp_path, "failure-finding", body)
    close(out["Test interval"]["value"], page["interval"])
    got = out["Test interval, 90% two-sided"]
    close(got["low"], page["interval_ci"]["lower"])
    close(got["high"], page["interval_ci"]["upper"])


def test_bad_inputs_are_refused(client):  # noqa: F811
    r = client.post("/api/strategy/optimal-replacement/export.py", json={"distribution_id": "weibull", "nope": 1})
    assert r.status_code == 422 and "Unknown field: nope" in r.json()["detail"]
    r = client.post("/api/strategy/compare/export.py", json={})
    assert r.status_code == 404
    r = client.post("/api/strategy/optimal-replacement/export.py", json={
        "distribution_id": "weibull", "params": [{"name": "alpha", "value": 10}, {"name": "beta", "value": 2}],
        "planned_cost": 5, "unplanned_cost": 1})
    assert r.status_code == 422 and "must be higher" in r.json()["detail"]
