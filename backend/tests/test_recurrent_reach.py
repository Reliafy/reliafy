"""When a repairable model's MTBF gets to a target: the inverse of the MTBF at a time, checked against each
model's own failure rate, and its range against the draws it comes from."""

import numpy as np
import pandas as pd
import pytest

from backend import recurrent as rec
from backend import recurrent_forecast as rf
from backend import recurrent_reach
from backend.fitting import FitError
from backend.tests.test_recurrent_panel_counts import api  # noqa: F401 - api is a fixture

#: A growth test's failures, one system, 1,500 hours.
TIMES = [22, 60, 105, 171, 260, 338, 451, 590, 743, 921, 1130, 1398]


def _fit(model_id="crow_amsaa", times=TIMES):
    df = pd.DataFrame({"unit": "rig", "hours": times})
    payload, live = rec.fit(df, {"i": "unit", "x": "hours"}, model_id, "hours", gof_test=False, record_end=1500)
    return payload, rec.get_live(live)


@pytest.mark.parametrize("model_id", ["crow_amsaa", "duane", "cox_lewis", "goel_okumoto", "musa_okumoto",
                                      "yamada_delayed_s", "inflection_s"])
def test_the_mtbf_at_the_time_is_the_target(model_id):
    payload, model = _fit(model_id)
    target = 1.5 * payload["mtbf"]
    out = recurrent_reach.mtbf_target(model, payload, target)["reach"]
    assert out["rising"] is True and out["at"] > 1500
    assert 1 / float(np.ravel(model.iif(np.array([out["at"]])))[0]) == pytest.approx(target, rel=1e-6)
    assert out["more"] == pytest.approx(out["at"] - 1500)
    assert out["ci"][0] < out["at"] and (out["ci"][1] is None or out["ci"][1] > out["at"])


def test_the_range_is_the_draws_own():
    payload, model = _fit()
    out = recurrent_reach.mtbf_target(model, payload, 300)["reach"]
    P = rf.param_draws(model)
    alpha, beta = P[:, 0], P[:, 1]
    with np.errstate(over="ignore"):
        t = np.where(beta < 1, alpha * (alpha / (beta * 300)) ** (1 / (beta - 1)), np.inf)
    assert out["ci"][0] == pytest.approx(np.quantile(t, 0.05), rel=0.02)
    # More than one draw in twenty shows no growth at all, so no time can be put on the slow end.
    assert (np.mean(~np.isfinite(t)) > 0.05) == (out["ci"][1] is None)


def test_the_curves_range_meets_the_target_where_the_times_range_ends():
    payload, model = _fit(times=[1, 3, 6, 10, 18, 29, 45, 70, 105, 160, 240, 350, 520, 780, 1150])  # clear growth
    first = recurrent_reach.mtbf_target(model, payload, 200)
    lo = first["reach"]["ci"][0]
    curve = recurrent_reach.mtbf_target(model, payload, 200, until=lo)["curve"]
    assert curve["t"][-1] == pytest.approx(lo)
    assert curve["upper"][-1] == pytest.approx(200, rel=0.01)
    assert first["mtbf_at_end"] == pytest.approx(payload["mtbf"]) and first["end"] == 1500
    # Without a target: the curve alone, past the end of the record.
    alone = recurrent_reach.mtbf_target(model, payload)
    assert "reach" not in alone and alone["curve"]["t"][-1] == pytest.approx(1725)


def test_a_plan_has_no_range_and_inverts_its_own_curve():
    # 200 hours at an average MTBF of 120, growth 0.35: MTBF 570 needs the time the curve itself gives.
    beta = 0.65
    alpha = 200 / (200 / 120) ** (1 / beta)
    payload, live = rec.fit_from_params("crow_amsaa", [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}],
                                        5000, "hours")
    out = recurrent_reach.mtbf_target(rec.get_live(live), payload, 570)["reach"]
    assert out["at"] == pytest.approx(200 * (570 * 0.65 / 120) ** (1 / 0.35), rel=1e-9)
    assert out["ci"] is None and "more" not in out


def test_a_constant_rate_never_gets_there_and_a_rising_one_falls_to_it():
    payload, model = _fit("hpp")
    out = recurrent_reach.mtbf_target(model, payload, 500)["reach"]
    assert out["at"] is None and "125 at every time" in out["reason"]
    worse, live = rec.fit_from_params("crow_amsaa", [{"name": "alpha", "value": 100}, {"name": "beta", "value": 1.8}],
                                      1000, "hours")
    out = recurrent_reach.mtbf_target(rec.get_live(live), worse, 10)["reach"]
    assert out["rising"] is False and out["at"] > 0


def test_a_target_that_is_no_target_is_refused():
    payload, model = _fit()
    for bad in (0, -1, "soon"):
        with pytest.raises(FitError):
            recurrent_reach.mtbf_target(model, payload, bad)


def test_the_route_gives_the_curve_and_the_target(api):
    made = api.post("/api/recurrent/from-params", data={"name": "Plan", "alpha": 91.143, "beta": 0.65, "horizon": 5000,
                                                        "unit": "Hours"}).json()
    url = f"/api/recurrent/models/{made['id']}/mtbf-target"
    out = api.post(url, json={"target": 570}).json()
    assert out["reach"]["at"] == pytest.approx(200 * (570 * 0.65 / 120) ** (1 / 0.35), rel=1e-3)
    assert out["fitted"] is False and out["end"] == 5000 and "lower" not in out["curve"]
    drawn = api.post(url, json={"until": 400, "at": 200}).json()
    assert drawn["curve"]["t"][-1] == 400 and drawn["mtbf_at"] == pytest.approx(120 / 0.65, rel=1e-3)
    assert api.post(url, json={"target": -3}).status_code == 422
    assert api.post("/api/recurrent/models/nope/mtbf-target", json={}).status_code == 404
