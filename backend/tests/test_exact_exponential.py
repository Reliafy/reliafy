"""Exact chi-square bounds for a constant failure rate (Exponential and HPP), checked against values
worked by hand from chi-square tables. With few failures the Wald bounds the app used before were
optimistic: one failure in 10,000 hours gave an MTTF of at least 2,776 hours, against an exact 2,571.

Chi-square quantiles used (tables; the df = 2 ones are -2 ln(1 - q) exactly):
  chi2(0.05; 2) = 0.1025866   chi2(0.90; 4) = 7.779440    chi2(0.95; 4) = 9.487729
  chi2(0.05; 4) = 0.7107230   chi2(0.90; 6) = 10.64464    chi2(0.95; 6) = 12.59159
  chi2(0.05; 8) = 2.732637    chi2(0.90; 8) = 13.36157    chi2(0.95; 8) = 15.50731
"""

import matplotlib

matplotlib.use("Agg")

import math

import pandas as pd
import pytest
from scipy.stats import chi2

from backend import fitting, life_bounds
from backend import recurrent as rec

ONE_IN_10K = pd.DataFrame({"t": [1000.0, 3000.0, 3000.0, 3000.0], "c": [0, 1, 1, 1]})  # r = 1, T = 10,000
COMPLETE = pd.DataFrame({"t": [500.0, 1500.0, 2000.0, 6000.0]})  # r = 4, T = 10,000, ends at a failure


def _live(result):
    return fitting._entry_for(result["functions"]["model_id"], None)["model"]


def test_one_failure_time_terminated_matches_the_hand_values():
    r = fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"})
    lam = r["params"][0]  # the failure rate λ
    assert lam["value"] == pytest.approx(1e-4)
    # 90% two-sided on the rate: chi2(0.05; 2r) / 2T and chi2(0.95; 2r + 2) / 2T.
    assert lam["ci"][0] == pytest.approx(0.1025866 / 20000, rel=1e-5)
    assert lam["ci"][1] == pytest.approx(9.487729 / 20000, rel=1e-5)
    # MTTF one-sided 90% lower bound: 2T / chi2(0.90; 2r + 2) = 2,571, not Wald's 2,776.
    assert r["life"]["mttf"]["lower"] == pytest.approx(20000 / 7.779440, rel=1e-5)
    assert round(r["life"]["mttf"]["lower"]) == 2571
    # B10's lower bound: -ln(0.9) times the MTTF bound.
    b10 = next(b for b in r["life"]["b_lives"] if b["label"] == "B10")
    assert b10["lower"] == pytest.approx(-math.log(0.9) * 20000 / 7.779440, rel=1e-5)
    # The method is stated on the result.
    assert "time-terminated" in r["ci_note"] and "2r + 2" in r["life"]["bounds_note"]
    assert r["bounds_method"]["id"] == "chi_square" and r["bounds_method"]["failures"] == 1
    assert r["life"]["confidence"] == 0.9 and r["life"]["bound"] == "lower"


def test_complete_data_is_failure_terminated_with_2r_degrees_of_freedom():
    r = fitting.fit("exponential", COMPLETE, {"x": "t"})
    lam = r["params"][0]  # the failure rate λ
    assert lam["ci"][0] == pytest.approx(2.732637 / 20000, rel=1e-5)
    assert lam["ci"][1] == pytest.approx(15.50731 / 20000, rel=1e-5)
    assert r["life"]["mttf"]["lower"] == pytest.approx(20000 / 13.36157, rel=1e-5)
    assert "failure-terminated" in r["life"]["bounds_note"]


def test_the_calculator_band_and_time_at_reliability_are_exact_too():
    r = fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"})
    model = _live(r)
    # R(1000) one-sided lower at 90%: exp(-1000 * chi2(0.90; 4) / 20000).
    band = fitting.confidence_bounds(r["functions"]["model_id"], on="sf", alpha_ci=0.10, bound="lower",
                                     at=[1000.0])
    assert band["lower"][0] == pytest.approx(math.exp(-1000 * 7.779440 / 20000), rel=1e-5)
    # Two-sided: R between exp(-t * 9.487729 / 2T) and exp(-t * 0.1025866 / 2T).
    two = fitting.confidence_bounds(r["functions"]["model_id"], on="sf", alpha_ci=0.10, at=[1000.0])
    assert two["lower"][0] == pytest.approx(math.exp(-1000 * 9.487729 / 20000), rel=1e-5)
    assert two["upper"][0] == pytest.approx(math.exp(-1000 * 0.1025866 / 20000), rel=1e-5)
    at = life_bounds.time_at_reliability(model, [0.9], 0.9, "lower")
    assert at["points"][0]["lower"] == pytest.approx(-math.log(0.9) * 20000 / 7.779440, rel=1e-5)


def test_other_fits_keep_their_wald_bounds():
    # An offset, MPP fit or another distribution isn't a plain constant rate: no exact bounds.
    r = fitting.fit("weibull", COMPLETE, {"x": "t"})
    assert "bounds_method" not in r and "chi-square" not in (r.get("ci_note") or "")
    trunc = pd.DataFrame({"t": [1000.0, 3000.0, 3000.0], "c": [0, 1, 1], "tl": [0.0, 500.0, 0.0]})
    rt = fitting.fit("exponential", trunc, {"x": "t", "c": "c", "tl": "tl"})
    assert "bounds_method" not in rt


def test_hpp_rate_and_demonstrated_mtbf_are_exact():
    # One system, failures at 2,000 and 5,000 h, observed to 10,000 h: r = 2, T = 10,000, time-terminated.
    df = pd.DataFrame({"unit": ["A", "A"], "t": [2000.0, 5000.0], "end": [10000.0, 10000.0]})
    payload, _ = rec.fit(df, {"i": "unit", "x": "t", "tr": "end"}, model_id="hpp", unit="hours", gof_test=False)
    assert payload["params"][0]["value"] == pytest.approx(2e-4, rel=1e-4)
    assert payload["rocof_ci"][0] == pytest.approx(0.7107230 / 20000, rel=1e-4)
    assert payload["rocof_ci"][1] == pytest.approx(12.59159 / 20000, rel=1e-4)
    assert payload["params"][0]["ci"] == payload["rocof_ci"]
    assert payload["mtbf_ci"][0] == pytest.approx(20000 / 12.59159, rel=1e-4)
    assert payload["demonstrated_mtbf"]["lower"] == pytest.approx(20000 / 10.64464, rel=1e-4)
    assert payload["bounds_method"] == "chi_square" and "time-terminated" in payload["bounds_text"]


def test_hpp_ending_at_its_last_failure_is_failure_terminated():
    # One system, failures at 1,000, 4,000, 6,000 and 10,000 h, the record ending at the last: r = 4, T = 10,000.
    df = pd.DataFrame({"unit": ["A"] * 4, "t": [1000.0, 4000.0, 6000.0, 10000.0]})
    payload, _ = rec.fit(df, {"i": "unit", "x": "t"}, model_id="hpp", unit="hours", gof_test=False)
    assert payload["demonstrated_mtbf"]["lower"] == pytest.approx(20000 / 13.36157, rel=1e-4)
    assert "failure-terminated" in payload["bounds_text"]


from backend.tests.test_model_export import client as export_client  # noqa: E402,F401 - a fixture


def test_download_as_python_prints_the_exact_bounds(export_client, tmp_path):  # noqa: F811
    from backend.tests.python_scripts import close, run
    from backend.tests.test_model_export import _save, _script

    csv = "hours,censored\n1000,0\n3000,1\n3000,1\n3000,1\n"
    model = _save(export_client, csv, distribution="exponential", x="hours", c="censored", unit="hours")
    res = model["results"]
    assert res["bounds_method"]["id"] == "chi_square"
    script = _script(export_client, model["id"])
    printed = run(script, tmp_path)
    assert "exact (chi-square), time-terminated" in printed["_stdout"]
    close(printed["Mean life"]["bound"], 20000 / 7.779440)
    close(printed["Mean life"]["bound"], res["life"]["mttf"]["lower"])
    b10 = next(b for b in res["life"]["b_lives"] if b["label"] == "B10")
    close(printed["B10"]["bound"], b10["lower"])
    # Given a survived age: the same exact bounds (a constant rate forgets the age).
    remaining = [v for k, v in printed.items() if k.startswith("Mean remaining life at age ")]
    assert len(remaining) == 1
    close(remaining[0]["bound"], 20000 / 7.779440)


def test_field_data_with_short_suspensions_is_time_terminated():
    # PLN-J16's shape: units watched to a set date, every suspension shorter than the one failure
    # (1 failure at 31 h, 24 runs of 4 h each still going): r = 1, T = 31 + 96 = 127 h.
    # The record ended at a date, not at the failure: time-terminated, 2r + 2 = 4 df on the upper rate.
    # Upper rate one-sided 90%: chi2(0.90; 4) / 2T = 7.779440 / 254 = 0.03063 (2r gave
    # chi2(0.90; 2) / 254 = 4.605170 / 254 = 0.01813, optimistic).
    df = pd.DataFrame({"t": [31.0] + [4.0] * 24, "c": [0] + [1] * 24})
    r = fitting.fit("exponential", df, {"x": "t", "c": "c"})
    assert "time-terminated" in r["life"]["bounds_note"]
    assert r["life"]["mttf"]["lower"] == pytest.approx(254 / 7.779440, rel=1e-5)
    b10 = next(b for b in r["life"]["b_lives"] if b["label"] == "B10")
    assert b10["lower"] == pytest.approx(-math.log(0.9) * 254 / 7.779440, rel=1e-5)


def test_remaining_life_given_an_age_takes_the_exact_bounds():
    # ANL-J15: an exponential's mean remaining life is its mean life 1/λ at any age, so its bound is
    # the mean life's exact one, 2T / chi2(0.90; 2r + 2) = 20,000 / 7.779440 = 2,571 (the delta
    # method's mrl_cb gave a different, optimistic figure). R(1,000 | 5,000) = R(1,000), with the
    # exact lower bound exp(-1,000 · 7.779440 / 20,000).
    from backend import conditional_life

    model = _live(fitting.fit("exponential", ONE_IN_10K, {"x": "t", "c": "c"}))
    for age in (0.0, 5000.0):
        mrl = conditional_life.mean_remaining_life(model, age, 0.9, "lower")
        assert mrl["value"] == pytest.approx(10000.0)
        assert mrl["lower"] == pytest.approx(20000 / 7.779440, rel=1e-6)
        assert "time-terminated" in mrl["bounds_note"]
    two = conditional_life.mean_remaining_life(model, 5000.0, 0.9, "two-sided")
    assert two["lower"] == pytest.approx(20000 / 9.487729, rel=1e-6)
    assert two["upper"] == pytest.approx(20000 / 0.1025866, rel=1e-6)
    cr = conditional_life.conditional_reliability(model, 1000.0, 5000.0, 0.9, "lower")
    assert cr["points"][0]["lower"] == pytest.approx(math.exp(-1000 * 7.779440 / 20000), rel=1e-6)
    assert cr["method"] == "exact (chi-square)"


# ---- a rate entered as failures in a total time ---------------------------------------------

def _entered(client, failures=11, total=9.1e6, **more):
    r = client.post("/api/models/from-params", json={
        "name": "PSU field rate", "distribution": "exponential", "unit": "hours",
        "evidence": {"failures": failures, "total_time": total, **more}})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def params_client(monkeypatch):
    import mongomock
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.main import app
    from backend.services import models as models_service

    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_rate_evidence"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    models_service._LIVE.clear()
    tc = TestClient(app)
    tc.db = test_db
    return tc


def test_failures_in_a_total_time_make_a_rate_with_its_exact_bounds(params_client):
    # 11 failures in 9.1 million unit-hours: 1,209 FIT, 90% 678 to 2,001 (time-terminated), MTBF 827,273 h.
    m = _entered(params_client)
    (rate,) = m["results"]["params"]
    assert rate["value"] * 1e9 == pytest.approx(1208.79, abs=0.01)
    assert [v * 1e9 for v in rate["ci"]] == pytest.approx([677.9, 2000.8], abs=0.6)
    assert rate["ci"] == pytest.approx([chi2.ppf(0.05, 22) / 18.2e6, chi2.ppf(0.95, 24) / 18.2e6])
    assert m["results"]["rate_evidence"] == {"r": 11.0, "T": 9.1e6, "terminated": "time"}
    # The B-lives and the mean, on the page, from the calculator after a restart, and at an age.
    up = chi2.ppf(0.9, 24) / 18.2e6
    life = m["results"]["life"]
    b10 = next(b for b in life["b_lives"] if b["label"] == "B10")
    assert b10["lower"] == pytest.approx(-math.log(0.9) / up) and life["mttf"]["lower"] == pytest.approx(1 / up)
    from backend.services import models as models_service

    models_service._LIVE.clear()
    path = f"/api/models/{m['id']}"
    asked = params_client.post(f"{path}/life", json={"reliability": [0.9], "bound": "lower"}).json()
    assert asked["points"][0]["lower"] == pytest.approx(b10["lower"]) and "Exact" in asked["bounds_note"]
    band = params_client.post(f"{path}/confidence?at=1000", json={"on": "sf", "bound": "two-sided"}).json()
    assert band["lower"][0] == pytest.approx(math.exp(-1000 * rate["ci"][1]))
    shown = params_client.get(path).json()["results"]["functions"]
    assert shown["confidence_path"].endswith("/confidence") and "bands_note" not in shown


def test_a_test_stopped_at_its_last_failure_has_the_narrower_bound_and_none_failed_is_refused(params_client):
    m = _entered(params_client, 5, 1000.0, terminated="failure")
    assert m["results"]["params"][0]["ci"][1] == pytest.approx(chi2.ppf(0.95, 10) / 2000)
    for failures, total, words in ((0, 1000, "no failures"), (2.5, 1000, "whole number"), (3, 0, "above 0"), ("x", 5, "numbers")):
        r = params_client.post("/api/models/from-params", json={"name": "n", "distribution": "exponential",
                                                                "evidence": {"failures": failures, "total_time": total}})
        assert r.status_code == 422 and words in r.json()["detail"]
    r = params_client.post("/api/models/from-params", json={"name": "n", "distribution": "weibull",
                                                            "evidence": {"failures": 3, "total_time": 100}})
    assert r.status_code == 422 and "exponential" in r.json()["detail"]


def test_an_edited_figure_loses_its_failures_and_a_unit_put_right_keeps_them(params_client):
    from backend.services import models as models_service

    m = _entered(params_client)
    owner = params_client.db.models.find_one({"_id": m["id"]})["owner_id"]
    same = [{"name": "failure_rate", "value": m["results"]["params"][0]["value"]}]
    kept = models_service.update_params(params_client.db, m["id"], owner, "exponential", same, "flight hours")
    assert kept.results["rate_evidence"]["r"] == 11 and kept.results["params"][0]["ci"]
    typed = models_service.update_params(params_client.db, m["id"], owner, "exponential", [{"name": "failure_rate", "value": 1e-6}], "hours")
    assert "rate_evidence" not in typed.results and typed.results["params"][0]["ci"] is None


def test_adjusted_to_last_longer_its_bounds_scale_with_it(params_client):
    m = _entered(params_client)
    r = params_client.post(f"/api/models/{m['id']}/adjust", json={"life_scale": 4, "save": True})
    assert r.status_code == 200, r.text
    child = r.json()["results"]
    assert child["params"][0]["ci"] == pytest.approx([v / 4 for v in m["results"]["params"][0]["ci"]])
    assert child["rate_evidence"]["T"] == pytest.approx(4 * 9.1e6)


def test_a_block_on_it_carries_its_range_into_a_diagram(params_client):
    m = _entered(params_client)
    from backend.services import models as models_service
    from backend.services import rbd_measures

    owner = params_client.db.models.find_one({"_id": m["id"]})["owner_id"]
    got = rbd_measures._fit_of(m["id"], lambda mid: models_service.get_live_model(params_client.db, mid, owner))
    assert got["fit"]["exact"]["r"] == 11 and got["fit"]["covariance"][0][0] == pytest.approx((11 / 9.1e6) ** 2 / 11)


def test_its_python_download_prints_the_same_figures(params_client, tmp_path):
    import subprocess
    import sys

    m = _entered(params_client)
    r = params_client.get(f"/api/models/{m['id']}/export.py")
    assert r.status_code == 200, r.text
    f = tmp_path / "m.py"
    f.write_text(r.text)
    said = subprocess.run([sys.executable, str(f)], capture_output=True, text=True, timeout=120)
    assert said.returncode == 0, said.stderr
    assert "1.20879e-06 (6.77" in said.stdout.replace("6.78", "6.77") and "Mean life: 827273 hours" in said.stdout
    lower = m["results"]["life"]["mttf"]["lower"]
    assert f"lower bound {lower:.6g}" in said.stdout
