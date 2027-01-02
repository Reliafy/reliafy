"""The zero-failure bound: n units ran their times with no failure. Each
number checked against the formula worked by hand (the chi-square bound with
no failures, the Weibull form with an assumed shape, the success run)."""

import io
import math

import pandas as pd
import pytest

from backend import zero_failure
from backend.tests.test_life_bounds import client  # noqa: F401 - a fixture
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture


def test_exponential_mean_life_is_total_time_over_minus_log_alpha():
    # Five units ran 1,000 h each, no failure, 60% confidence: 5,000 / -ln(0.4) = 5,457 h.
    out = zero_failure.bound([1000] * 5, confidence=0.6, unit="hours")
    assert out["mean_life_lower"] == pytest.approx(5000 / -math.log(0.4), rel=1e-9)
    assert round(out["mean_life_lower"]) == 5457
    assert out["failure_rate_upper"] == pytest.approx(-math.log(0.4) / 5000, rel=1e-9)
    assert out["shape"] == 1.0 and "constant failure rate" in out["assumption"]
    assert out["bound"] == "lower" and "60% sure" in out["answer"]


def test_weibull_with_an_assumed_shape_by_hand():
    # Ten units, 500 h each, shape 2, 95%: scale ≥ (10 · 500² / ln 20)^(1/2) = 913.5 h.
    out = zero_failure.bound([500] * 10, shape=2, confidence=0.95, unit="hours")
    scale = (10 * 500 ** 2 / math.log(20)) ** 0.5
    assert out["scale_lower"] == pytest.approx(scale, rel=1e-9)
    assert out["b10_lower"] == pytest.approx(scale * (-math.log(0.9)) ** 0.5, rel=1e-9)
    # Equal times: the reliability over that time is the success run, whatever the shape.
    assert out["reliability_lower"] == pytest.approx(0.05 ** (1 / 10), rel=1e-9)
    assert "β = 2" in out["assumption"] and "β = 2" in out["answer"] and out["success_run"]


def test_unequal_times_and_counts_and_a_mission():
    out = zero_failure.bound([200, 800], counts=[3, 2], shape=1.5, confidence=0.9, mission=300)
    t_sum = 3 * 200 ** 1.5 + 2 * 800 ** 1.5
    scale = (t_sum / -math.log(0.1)) ** (1 / 1.5)
    assert out["units"] == 5 and out["mission"] == 300
    assert out["reliability_lower"] == pytest.approx(math.exp(-(300 / scale) ** 1.5), rel=1e-9)
    assert "success_run" not in out


def test_refusals_say_why():
    with pytest.raises(ValueError, match="above 0"):
        zero_failure.bound([0, 10])
    with pytest.raises(ValueError, match="shape"):
        zero_failure.bound([10], shape=0)
    with pytest.raises(ValueError, match="Some units failed"):
        zero_failure.from_fit_inputs({"x": [1.0, 2.0], "c": [0, 1]})
    with pytest.raises(ValueError, match="status column"):
        zero_failure.from_fit_inputs({"x": [1.0, 2.0]})


def test_the_endpoint_reads_the_data_as_the_fit_does(client):  # noqa: F811 - the fixture
    csv = io.BytesIO(pd.DataFrame({"hours": [500] * 10, "status": [1] * 10}).to_csv(index=False).encode())
    r = client.post("/api/zero-failure", data={"x": "hours", "c": "status", "shape": "2", "confidence": "0.95",
                                               "unit": "hours"},
                    files={"file": ("d.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["scale_lower"] == pytest.approx((10 * 500 ** 2 / math.log(20)) ** 0.5, rel=1e-9)
    # A 1 = failed column, flipped as the fit flips it, is all failures here: refused.
    csv = io.BytesIO(pd.DataFrame({"hours": [500] * 3, "status": [1] * 3}).to_csv(index=False).encode())
    bad = client.post("/api/zero-failure", data={"x": "hours", "c": "status", "c_invert": "1"},
                      files={"file": ("d.csv", csv, "text/csv")})
    assert bad.status_code == 422 and "failed" in bad.json()["detail"]


def test_download_as_python_prints_the_same_bound(tmp_path):
    from backend.tests.python_scripts import close, run

    out = zero_failure.bound([500] * 10, shape=2, confidence=0.95, unit="hours")
    printed = run(out["python"], tmp_path)
    close(printed["Scale lower bound"]["value"], out["scale_lower"])
    close(printed["Reliability lower bound"]["value"], out["reliability_lower"])
    close(printed["B10 lower bound"]["value"], out["b10_lower"])


@pytest.mark.usefixtures("mcp_on")
def test_mcp_action(env):  # noqa: F811
    out = _ok(_call(env.token[A], "analyse", {"action": "zero_failure", "times": [1000] * 5, "confidence": 0.6}))
    assert round(out["mean_life_lower"]) == 5457 and "python" not in out
    assert "needs times" in _err(_call(env.token[A], "analyse", {"action": "zero_failure"}))
