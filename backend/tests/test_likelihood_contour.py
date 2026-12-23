"""The likelihood contour on a Non-repairable model's Diagnostics tab (backend/likelihood_contour.py): the
90% joint region checked against the likelihood-ratio threshold (every boundary point's log-likelihood
is the maximum less chi2(2, 0.90) / 2, and the grid's cells inside it are exactly those above that), the
saved and unsaved routes, and get model's contour."""

import math

import matplotlib

matplotlib.use("Agg")

import numpy as np
import pytest
from scipy import stats
from surpyval import Exponential, LogNormal, Weibull

from backend import likelihood_contour as lc
from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_model_export import client as export_client  # noqa: F401 - a fixture

X = [61.9, 74.2, 82.2, 106.3, 76.2, 40.7, 83.2, 42.3, 50.4, 82.4]
C = [1, 0, 0, 0, 0, 0, 0, 1, 0, 0]


def _ll(model, a, b):
    return -float(model.dist._neg_ll_func(model.surv_data, a, b, 0.0, 0.0, 1.0))


def test_the_threshold_is_chi_squared_with_two_degrees_of_freedom():
    assert lc.CRITICAL == pytest.approx(stats.chi2.ppf(0.90, 2))
    assert lc.CUT == pytest.approx(stats.chi2.ppf(0.90, 2) / 2) == pytest.approx(2.302585, abs=1e-6)


@pytest.mark.parametrize("dist", [Weibull, LogNormal])
def test_the_region_is_where_the_likelihood_ratio_test_does_not_reject(dist):
    model = dist.fit(X, c=C)
    out = lc.contour(model)
    assert out["available"] is True and out["level"] == 0.9
    ll_max = -model.neg_ll()
    assert out["log_likelihood"] == pytest.approx(ll_max, rel=1e-7)
    assert out["cut"] == pytest.approx(-lc.CUT, abs=1e-4)
    # Every point on the boundary is at the threshold.
    for a, b in zip(out["region"]["x"], out["region"]["y"]):
        assert _ll(model, a, b) - ll_max == pytest.approx(-lc.CUT, abs=2e-3)
    # The grid is the same log-likelihood, relative to its maximum: no cell above 0, and a cell is in the
    # region (at or above the threshold) exactly when the test doesn't reject its pair.
    z = np.array(out["z"], dtype=float)
    assert np.nanmax(z) <= 1e-6
    for j, yv in enumerate(out["y"]):
        for i, xv in enumerate(out["x"]):
            deviance = 2 * (ll_max - _ll(model, xv, yv))
            assert (z[j, i] >= -lc.CUT) == (deviance <= stats.chi2.ppf(0.90, 2)) or abs(z[j, i] + lc.CUT) < 1e-3
    # The region sits inside the grid, the estimate inside the region's bounds.
    (x0, x1), (y0, y1) = out["bounds"]
    assert out["x"][0] < x0 < out["estimate"][0] < x1 < out["x"][-1]
    assert out["y"][0] < y0 < out["estimate"][1] < y1 < out["y"][-1]
    assert out["lines"] and {line["level"] for line in out["lines"]} <= set(lc.LINES)


def test_a_one_parameter_model_has_none_and_says_why():
    out = lc.contour(Exponential.fit(X, c=C))
    assert out["available"] is False and "two fitted parameters" in out["reason"]
    assert lc.contour(None)["available"] is False


def test_get_models_brief_is_the_boundary_without_the_grid():
    out = lc.contour(Weibull.fit(X, c=C))
    b = lc.brief(out)
    assert "z" not in b and "x" not in b and len(b["region"]["x"]) == math.ceil(len(out["region"]["x"]) / 2)
    assert b["bounds"] == out["bounds"] and b["method"] == lc.METHOD


def test_saved_and_unsaved_models_answer_on_asking(export_client):  # noqa: F811
    from backend.tests.test_model_export import PUMPS, _save

    res = export_client.post("/api/fit/weibull", data={"x": "months", "c": "censored"},
                             files={"file": ("data.csv", PUMPS.encode(), "text/csv")})
    path = res.json()["functions"]["contour_path"]
    live = export_client.post(path)
    assert live.status_code == 200 and live.json()["available"] is True
    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    got = export_client.post(f"/api/models/{model['id']}/likelihood-contour")
    assert got.status_code == 200, got.text
    assert got.json()["bounds"] == live.json()["bounds"]
    expo = _save(export_client, PUMPS, distribution="exponential", x="months", c="censored", unit="months")
    assert export_client.post(f"/api/models/{expo['id']}/likelihood-contour").json()["available"] is False
    export_client.act_as("user-b")
    assert export_client.post(f"/api/models/{model['id']}/likelihood-contour").status_code == 404
    assert export_client.post(path).status_code == 404


@pytest.mark.usefixtures("mcp_on")
def test_get_model_returns_the_contour_on_asking(env):  # noqa: F811
    saved = _ok(_call(env.token[A], "change", {"action": "model_fit", "name": "Seals", "distribution": "weibull",
                                               "data": X, "censored": C}))
    plain = _ok(_call(env.token[A], "get", {"kind": "model", "id": saved["model_id"]}))
    assert "contour" not in plain
    got = _ok(_call(env.token[A], "get", {"kind": "model", "id": saved["model_id"], "contour": True}))
    c = got["contour"]
    assert c["available"] is True and c["params"] == ["alpha", "beta"] and "z" not in c
    want = Weibull.fit(X, c=C).likelihood_contour(alpha_ci=0.1, n_points=lc.RAYS).bounds
    assert np.allclose(np.array(c["bounds"], dtype=float), want, rtol=1e-4)


def test_a_saved_fit_rehydrated_without_its_data_is_refitted_for_the_contour(export_client):  # noqa: F811
    """DSC-J05: a model fitted (through the API, say) and then opened on another worker comes back from its
    saved ``to_dict``, which has no data; the contour and the goodness-of-fit test refit it from its dataset
    rather than saying "refit it"."""
    from backend.services import models as models_service
    from backend.tests.test_model_export import PUMPS, _save

    model = _save(export_client, PUMPS, distribution="weibull", x="months", c="censored", unit="months")
    first = export_client.post(f"/api/models/{model['id']}/likelihood-contour").json()
    assert first["available"] is True
    # Another worker: nothing live, so the model is rehydrated from its saved fit (no data).
    models_service._forget_live(model["id"])
    got = export_client.post(f"/api/models/{model['id']}/likelihood-contour")
    assert got.status_code == 200 and got.json()["available"] is True, got.text
    assert got.json()["bounds"] == first["bounds"]
    models_service._forget_live(model["id"])
    gof = export_client.post(f"/api/models/{model['id']}/gof-test")
    assert gof.status_code == 200, gof.text


def test_a_refusal_is_quoted_and_a_fault_is_only_logged(caplog):
    class Odd:
        data = object()

        class dist:
            parameter_names = ["a", "b"]

        def __init__(self, exc):
            self.exc = exc

        def likelihood_contour(self, **_):
            raise self.exc

    said = lc.contour(Odd(ValueError("The region is open.")))
    assert said["available"] is False and said["reason"].endswith("The region is open.")
    fault = lc.contour(Odd(AttributeError("'Odd' object has no attribute 'surv_data'")))
    assert fault["available"] is False and fault["reason"] == lc.NOT_TWO
    assert "Unexpected error in likelihood contour" in caplog.text
