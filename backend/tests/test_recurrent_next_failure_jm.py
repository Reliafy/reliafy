"""The next failure under Jelinski-Moranda: closed form from the faults left
(k = N − n): exponential at phi·k, so a finite mean before the last fault and,
after it, no further failure (mean not finite, no quantile reached). Before,
the model crashed next_failure (it has no inverse cumulative intensity)."""

import json
import math

import pytest
from surpyval.recurrent import JelinskiMoranda

from backend import recurrent as rec
from backend.fitting import FitError
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent_software_growth import T_END, _defects
from backend.tests.test_recurrent_software_leftovers import _save, api  # noqa: F401 - api is a fixture

X = [3, 8, 12, 20, 25, 33, 41, 47, 58, 70, 81, 99]


def test_before_the_last_fault_is_exponential_at_the_rate_now():
    model = JelinskiMoranda.fit(X)
    assert (model.N, model.n) == (15, 12)
    rate = model.phi * 3
    out = rec.next_failure(model, 99.0, within=[10], quantiles=[0.5])
    json.dumps(out, allow_nan=False)
    assert out["mean_finite"] is True and out["prob_no_further_failure"] == 0.0
    assert out["mean_time_to_next_failure"] == pytest.approx(1 / rate, rel=1e-12)
    assert out["mean_time_to_next_failure"] == pytest.approx(model.mtbf(), rel=1e-12)
    w = out["within"][0]
    assert w["prob_failure"] == pytest.approx(1 - math.exp(-rate * 10), rel=1e-12)
    assert w["expected_failures"] == pytest.approx(3 * (1 - math.exp(-model.phi * 10)), rel=1e-12)
    med = out["quantiles"][0]
    assert med["reached"] and med["time_ahead"] == pytest.approx(math.log(2) / rate, rel=1e-12)
    # 90% one-sided from SurPyval's likelihood-ratio bound on the rate now.
    up = model.current_rate_cb(alpha_ci=0.1, bound="upper")
    assert w["prob_failure_upper"] == pytest.approx(1 - math.exp(-up * 10), rel=1e-12)
    assert med["time_ahead_lower"] == pytest.approx(math.log(2) / up, rel=1e-12)
    assert 0 < med["time_ahead_lower"] < med["time_ahead"]


def test_after_the_last_fault_no_further_failure():
    model = JelinskiMoranda.fit(X + [200], c=[0] * 12 + [1])
    assert model.N == model.n == 12
    out = rec.next_failure(model, 200.0, within=[10])
    json.dumps(out, allow_nan=False)
    assert out["mean_time_to_next_failure"] is None and out["mean_finite"] is False
    assert out["prob_no_further_failure"] == 1.0 and out["rocof"] == 0.0
    assert out["within"][0]["prob_failure"] == 0.0 and out["within"][0]["expected_failures"] == 0.0
    assert all(q["reached"] is False and q["time_ahead"] is None for q in out["quantiles"])


def test_built_from_parameters_has_no_bounds():
    out = rec.next_failure(JelinskiMoranda.from_params([20, 0.01], n=15), 0.0, within=[10])
    assert out["mean_time_to_next_failure"] == pytest.approx(20.0) and "No bounds" in out["bounds_note"]
    assert "prob_failure_upper" not in out["within"][0]


def test_an_age_before_the_last_failure_is_refused():
    with pytest.raises(FitError, match="at least 99"):
        rec.next_failure(JelinskiMoranda.fit(X), 50.0)


def test_rest_next_failure_on_a_saved_jelinski_moranda(api):
    mid = _save(api, "jelinski_moranda")
    res = api.post(f"/api/recurrent/models/{mid}/next-failure", json={"age": 400, "within": [20]})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mean_finite"] is True and body["mean_time_to_next_failure"] > 0 and body["unit"].lower() == "hours"


@pytest.mark.usefixtures("mcp_on")
def test_mcp_next_failure_on_a_saved_jelinski_moranda(env):  # noqa: F811
    df = _defects()
    fit = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": True, "name": "PLC firmware",
                                             "model": "jelinski_moranda", "times": df.test_hours.tolist(),
                                             "observed_to": T_END, "unit": "hours"}))
    nf = _ok(_call(env.token[A], "analyse", {"action": "next_failure", "model_id": fit["model_id"], "age": T_END,
                                             "within": [20]}))
    assert nf["mean_finite"] is True and nf["prob_no_further_failure"] == 0.0
    assert 0 < nf["within"][0]["prob_failure"] < nf["within"][0]["prob_failure_upper"] < 1
