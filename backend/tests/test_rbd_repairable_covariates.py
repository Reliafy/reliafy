"""A repairable diagram's covariate block is worked out at the covariate values set for it.

Before, the Calculator's constant values (``covariates``) never reached a repairable diagram: the
block fell back to the fit's default (the data mean), while the result was labelled with the value
set. One unit, exponential PH life and exponential repair, has the long-run availability
``mu / (lambda(z) + mu)`` (a two-state Markov chain), with ``lambda(z) = -log S(t | z) / t`` read
from the fitted model itself.
"""

import math

import numpy as np
import pandas as pd
import pytest
import surpyval as sp

from backend.services import rbd_analysis as ra

FIELDS = [{"name": "load", "type": "number", "min": 1, "max": 2, "default": 1.5}]
MU = 0.05  # repair rate per hour: a 20-hour mean repair


@pytest.fixture(scope="module")
def entry():
    rng = np.random.default_rng(11)
    load = np.repeat([1.0, 2.0], 60)
    x = 100.0 * rng.exponential(1.0, load.size) / load**2
    model = sp.ExponentialPH.fit_from_df(pd.DataFrame({"x": x, "load": load}), x_col="x", Z_cols=["load"])
    return {"model": model, "fields": FIELDS, "grid": np.linspace(0, 400, 50)}


def _graph(ntype="component", own=None):
    data = {"label": "Pump", "model": {"kind": "regression", "modelId": "M", "covariates": FIELDS},
            "repair": {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": MU}]}}
    if own:
        data["covariate_values"] = own
    return {"unit": "Hours", "repairable": True, "nodes": [
        {"id": "input", "type": "input", "data": {}},
        {"id": "c1", "type": ntype, "data": data},
        {"id": "output", "type": "output", "data": {}}],
        "edges": [{"source": "input", "target": "c1"}, {"source": "c1", "target": "output"}]}


def _rate(entry, load):
    # Exponential PH: S(t | z) = exp(-lambda(z) t), so lambda(z) = -log S(1 | z).
    return -math.log(float(np.ravel(entry["model"].sf(1.0, Z=np.array([[load]])))[0]))


def _steady(graph, entry):
    out = ra.analyze_availability(graph, resolve_model=lambda _: entry, simulate=False)
    return out["steady_state_availability"]


def test_calculator_values_set_the_long_run_availability(entry):
    lam2 = _rate(entry, 2.0)
    want = MU / (lam2 + MU)  # two-state chain at load 2
    got = _steady(ra.with_covariate_values(_graph(), {"c1": {"load": 2.0}}), entry)
    assert got == pytest.approx(want, rel=1e-9)
    # Before: worked out at the field's default (1.5), whatever was set.
    lam_default = _rate(entry, 1.5)
    assert _steady(_graph(), entry) == pytest.approx(MU / (lam_default + MU), rel=1e-9)
    assert abs(got - MU / (lam_default + MU)) > 1e-3


def test_block_values_used_and_calculator_values_win(entry):
    lam1 = _rate(entry, 1.0)
    assert _steady(_graph(own={"load": 1.0}), entry) == pytest.approx(MU / (lam1 + MU), rel=1e-9)
    folded = ra.with_covariate_values(_graph(own={"load": 1.0}), {"c1": {"load": 2.0}})
    assert _steady(folded, entry) == pytest.approx(MU / (_rate(entry, 2.0) + MU), rel=1e-9)


def test_no_values_leaves_the_graph_alone():
    g = _graph()
    assert ra.with_covariate_values(g, None) is g
    assert ra.with_covariate_values(g, {"c1": {}}) is g
    assert ra.with_covariate_values(g, {"other": {"load": 2}}) == g


def test_route_passes_the_calculator_values(monkeypatch, entry):
    """POST /api/rbds/analyze with a repairable graph hands the availability the values set."""
    from fastapi.testclient import TestClient

    from backend.auth import get_current_user
    from backend.main import app
    from backend.routers import rbds as rbds_router

    seen = {}

    def fake(session, ctx, graph, *a, **k):
        seen["graph"] = graph
        from fastapi.responses import JSONResponse
        return JSONResponse(content={"ok": True})

    monkeypatch.setattr(rbds_router, "_availability", fake)
    monkeypatch.setitem(app.dependency_overrides, get_current_user,
                        lambda: {"uid": "u1", "email": "u1@example.org", "name": "U"})
    res = TestClient(app).post("/api/rbds/analyze", json={"graph": _graph(), "covariates": {"c1": {"load": 2}}})
    assert res.status_code == 200
    node = next(n for n in seen["graph"]["nodes"] if n["id"] == "c1")
    assert node["data"]["covariate_values"] == {"load": 2}
