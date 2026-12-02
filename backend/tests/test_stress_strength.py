"""Stress-strength interference on a non-repairable model's Calculator
(backend/services/stress_strength.py): RePyability's answer for two saved
models, its 90% one-sided bound, the unit check, the MCP action and Download
as Python."""

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402
import repyability  # noqa: E402
import surpyval as sp  # noqa: E402

from backend.services import stress_strength as ss  # noqa: E402
from backend.tests.test_model_export import client  # noqa: E402,F401 - a fixture

# Twenty brackets pulled to failure and sixty peak service loads, both in kN.
STRENGTH = [49.39, 45.84, 49.6, 51.13, 49.05, 47.91, 49.04, 52.78, 42.89, 53.78, 46.24, 47.06, 46.25, 45.48,
            47.17, 49.57, 49.34, 49.3, 47.41, 50.9]
LOADS = [23.87, 29.85, 29.11, 31.37, 33.24, 20.09, 27.43, 27.01, 24.54, 20.91, 32.08, 32.79, 30.61, 28.65, 26.32,
         28.43, 28.12, 17.56, 31.42, 33.1, 26.93, 27.84, 40.37, 23.96, 24.87, 27.73, 28.01, 29.67, 28.9, 33.16,
         27.45, 25.48, 34.16, 29.97, 24.95, 31.82, 30.34, 29.72, 24.62, 25.59, 26.83, 34.27, 20.23, 31.36, 31.27,
         36.33, 26.86, 24.92, 23.51, 26.61, 31.96, 23.16, 31.15, 28.63, 33.35, 29.29, 29.16, 25.89, 25.74, 27.9]


def _csv(column: str, values) -> str:
    return f"{column}\n" + "".join(f"{v}\n" for v in values)


def _save(client, name, column, values, distribution, unit="kN"):  # noqa: F811
    res = client.post("/api/models", data={"name": name, "x": column, "distribution": distribution, "unit": unit},
                      files={"file": ("data.csv", _csv(column, values).encode(), "text/csv")})
    assert res.status_code == 200, res.text
    return res.json()["id"]


@pytest.fixture
def pair(client):  # noqa: F811
    strength = _save(client, "Bracket strength", "failure_load", STRENGTH, "normal")
    stress = _save(client, "Peak loads", "peak_load", LOADS, "lognormal")
    return client, strength, stress


def _package(n_loads):
    return repyability.stress_strength(sp.Normal.fit(STRENGTH), sp.LogNormal.fit(LOADS), n_loads=n_loads)


def test_one_load_and_a_thousand_match_the_package_and_the_scenario(pair):
    client, strength, stress = pair
    one = client.post(f"/api/models/{strength}/stress-strength", json={"other_model_id": stress}).json()
    many = client.post(f"/api/models/{strength}/stress-strength",
                       json={"other_model_id": stress, "n_loads": 1000}).json()
    assert one["failure_probability"] == pytest.approx(_package(1).failure_probability, rel=1e-6)
    assert many["reliability"] == pytest.approx(_package(1000).reliability, rel=1e-6)
    # The scenario's hand checks (quadrature of the interference integral).
    assert one["failure_probability"] == pytest.approx(0.00027509, rel=2e-3)
    assert many["reliability"] == pytest.approx(0.81446, abs=0.002)
    assert one["unit"] == "kN" and one["strength"]["name"] == "Bracket strength"
    assert one["summary"].startswith("A part survives one load with a chance of 99.9725% (at least ")
    assert "90% one-sided" in one["summary"] and "1 in 3,640 loads" in one["summary"]


def test_the_bound_is_the_90_percent_one_sided_lower_bound_on_reliability(pair):
    client, strength, stress = pair
    out = client.post(f"/api/models/{strength}/stress-strength",
                      json={"other_model_id": stress, "n_loads": 1000}).json()
    b = out["bound"]
    want = repyability.stress_strength(sp.Normal.fit(STRENGTH), sp.LogNormal.fit(LOADS), n_loads=1000,
                                       uncertainty="fit", n_draws=b["n_draws"], confidence=0.8, seed=ss.SEED)
    assert b["level"] == 0.9 and b["side"] == "one-sided"
    assert b["reliability_lower"] == pytest.approx(want.lower, rel=1e-9)
    assert b["failure_upper"] == pytest.approx(1 - want.lower, rel=1e-9)
    assert b["reliability_lower"] < out["reliability"]


def test_the_open_model_can_be_the_stress(pair):
    client, strength, stress = pair
    swapped = client.post(f"/api/models/{stress}/stress-strength",
                          json={"other_model_id": strength, "role": "stress"}).json()
    assert swapped["strength"]["name"] == "Bracket strength"
    assert swapped["failure_probability"] == pytest.approx(_package(1).failure_probability, rel=1e-6)


def test_a_typed_stress_has_no_bound_and_says_why(pair):
    client, strength, _ = pair
    out = client.post(f"/api/models/{strength}/stress-strength", json={"other": {
        "distribution_id": "lognormal", "params": [{"name": "mu", "value": 3.33352}, {"name": "sigma", "value": 0.14888}],
    }}).json()
    assert out["bound"] is None and "the stress has no fitted parameter uncertainty" in out["bound_note"]
    assert out["stress"]["unit"] == "kN"
    assert out["failure_probability"] == pytest.approx(0.00027509, rel=2e-3)


def test_different_units_are_refused_with_what_to_do(pair):
    client, strength, _ = pair
    hours = _save(client, "Loads in hours", "peak_load", LOADS, "lognormal", unit="hours")
    res = client.post(f"/api/models/{strength}/stress-strength", json={"other_model_id": hours})
    assert res.status_code == 422
    assert res.json()["detail"].startswith("The strength is in kN and the stress in hours: they must be in the "
                                           "same unit. Pick a stress model fitted in kN")


def test_missing_inputs_and_other_peoples_models_are_refused(pair):
    client, strength, stress = pair
    assert client.post(f"/api/models/{strength}/stress-strength", json={}).status_code == 422
    bad = client.post(f"/api/models/{strength}/stress-strength", json={"other_model_id": stress, "n_loads": 0})
    assert bad.status_code == 422 and "whole number of loads" in bad.json()["detail"]
    client.act_as("user-b")
    assert client.post(f"/api/models/{strength}/stress-strength",
                       json={"other_model_id": stress}).status_code == 404


def test_download_as_python_prints_the_same_numbers(pair, tmp_path):
    from backend.tests.python_scripts import assert_checks_versions_first, close, run

    client, strength, stress = pair
    body = {"other_model_id": stress, "n_loads": 1000}
    shown = client.post(f"/api/models/{strength}/stress-strength", json=body).json()
    res = client.post(f"/api/models/{strength}/stress-strength/export.py", json=body)
    assert res.status_code == 200 and res.headers["content-type"].startswith("text/x-python")
    assert_checks_versions_first(res.text)
    printed = run(res.text, tmp_path)
    got = printed["Reliability, 1000 loads"]
    close(got["value"], shown["reliability"])
    close(got["bound"], shown["bound"]["reliability_lower"])
    close(printed["Chance of failing, 1000 loads"]["value"], shown["failure_probability"])


def test_chances_keep_three_figures_of_the_smaller_side():
    assert ss._chance(0.9997249) == "99.9725%"
    assert ss._chance(0.81446) == "81.4%"
    assert ss._chance(0.00027509) == "0.0275%"
    assert ss._chance(1.0) == "100%"


@pytest.mark.usefixtures("mcp_on")
def test_the_mcp_action_gives_the_same_answer(env):  # noqa: F811
    from backend.tests.test_mcp import A, _call, _ok

    def fit(name, data, dist):
        return _ok(_call(env.token[A], "change", {"action": "model_fit", "name": name, "distribution": dist,
                                                  "data": data, "unit": "kN"}))["model_id"]

    strength, stress = fit("Strength", STRENGTH, "normal"), fit("Loads", LOADS, "lognormal")
    out = _ok(_call(env.token[A], "analyse", {"action": "stress_strength", "model_id": strength,
                                              "other_model_id": stress, "n_loads": 1000, "python": True}))
    assert out["reliability"] == pytest.approx(0.81446, abs=0.002)
    assert out["bound"]["side"] == "one-sided" and "repyability.stress_strength" in out["script"]["script"]
    missing = _call(env.token[A], "analyse", {"action": "stress_strength", "model_id": strength})
    assert missing.is_error


from backend.tests.test_mcp import env  # noqa: E402,F401 - a fixture
