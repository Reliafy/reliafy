"""The Calculator's "Next failure" card (minimal repair): one compressor of
six at 8,000 h, the next 1,000 h. The point figures are the closed form the
analyse next_failure tool gives; the bounds are 90% one-sided on the safe
side, checked against a delta-method bound worked out here."""

import math
from pathlib import Path

import mongomock
import numpy as np
import pandas as pd
import pytest

from backend import recurrent as rec
from backend.tests.test_recurrent import A, _client

CSV = Path(__file__).parent / "fixtures" / "compressor_repairs.csv"
MAPPING = {"i": "compressor", "x": "hours_at_failure", "tr": "observed_to_h"}


def _fit():
    payload, cid = rec.fit(pd.read_csv(CSV), MAPPING, "crow_amsaa", "hours", gof_test=False)
    return payload, rec.get_live(cid)


def test_the_chance_of_a_failure_is_the_closed_form():
    payload, live = _fit()
    alpha, beta = (p["value"] for p in sorted(payload["params"], key=lambda p: p["name"]))
    assert beta == pytest.approx(1.546, abs=5e-4)

    def lam(t):
        return (t / alpha) ** beta

    mu = lam(9000) - lam(8000)
    assert mu == pytest.approx(4.4568, abs=0.01)  # the scenario's hand value
    out = rec.next_failure(live, 8000, within=[1000], quantiles=[0.5])
    w = out["within"][0]
    assert w["expected_failures"] == pytest.approx(mu, rel=1e-9)
    assert 1 - w["prob_failure"] == pytest.approx(math.exp(-mu), rel=1e-9)
    assert 1 - w["prob_failure"] == pytest.approx(0.0116, abs=2e-4)
    # The median: L(8000 + t) - L(8000) = ln 2.
    med = (lam(8000) + math.log(2)) ** (1 / beta) * alpha - 8000
    assert out["quantiles"][0]["time_ahead"] == pytest.approx(med, rel=1e-9)


def test_the_bounds_are_on_the_safe_side_and_agree_with_the_delta_method():
    _, live = _fit()
    out = rec.next_failure(live, 8000, within=[1000], quantiles=[0.5])
    w, q = out["within"][0], out["quantiles"][0]
    assert out["level"] == 0.9 and "one-sided" in out["bounds_note"]
    assert w["prob_failure"] < w["prob_failure_upper"] < 1
    assert 0 < q["time_ahead_lower"] < q["time_ahead"]

    # Delta method on log(mu), mu = L(9000) - L(8000), from SurPyval's own
    # covariance of (alpha, beta), one-sided 90% (z = 1.2816).
    p = np.asarray(live.params, dtype=float)
    cov = np.asarray(live.covariance(), dtype=float)

    def log_mu(v):
        a, b = v
        return math.log((9000 / a) ** b - (8000 / a) ** b)

    g = np.zeros(2)
    for k in range(2):
        h = np.zeros(2)
        h[k] = p[k] * 1e-6
        g[k] = (log_mu(p + h) - log_mu(p - h)) / (2 * h[k])
    se = math.sqrt(g @ cov @ g)
    mu_up = math.exp(log_mu(p) + 1.2815515655446004 * se)
    expected_up = -math.expm1(-mu_up)
    # The draws and the delta method agree on the chance of none to within
    # a fifth (it's 0.4% against 1.2%: a small number, so relative).
    assert 1 - w["prob_failure_upper"] == pytest.approx(1 - expected_up, rel=0.2)


def test_a_model_from_parameters_has_no_bounds_and_says_why():
    from surpyval.recurrent import CrowAMSAA

    out = rec.next_failure(CrowAMSAA.from_params([500.0, 1.4]), 1000, within=[100])
    assert "prob_failure_upper" not in out["within"][0]
    assert out["bounds_note"].startswith("No bounds")


def test_the_page_route_gives_the_tools_numbers(monkeypatch):
    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    from backend.auth import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        form = {"i": "compressor", "x": "hours_at_failure", "tr": "observed_to_h", "unit": "hours",
                "model": "crow_amsaa", "name": "Compressors"}
        r = client.post("/api/recurrent/models", data=form, files={"file": ("c.csv", CSV.read_bytes(), "text/csv")})
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        got = client.post(f"/api/recurrent/models/{mid}/next-failure", json={"age": 8000, "within": [1000]})
        assert got.status_code == 200, got.text
        body = got.json()
        _, live = _fit()
        want = rec.next_failure(live, 8000, within=[1000])
        assert body["within"][0]["prob_failure"] == pytest.approx(want["within"][0]["prob_failure"], rel=1e-9)
        assert body["within"][0]["prob_failure_upper"] == pytest.approx(want["within"][0]["prob_failure_upper"],
                                                                       rel=1e-9)
        assert body["unit"].lower() == "hours"
        assert client.post(f"/api/recurrent/models/{mid}/next-failure", json={}).status_code == 422
        assert client.post(f"/api/recurrent/models/{mid}/next-failure", json={"age": -1}).status_code == 422
    finally:
        app.dependency_overrides.clear()
