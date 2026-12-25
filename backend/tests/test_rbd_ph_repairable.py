"""A proportional-hazards block in a repairable (availability) diagram: its life is the fitted
regression at the block's covariates, the same curve the non-repairable analysis reads, so the
exact figures come out; a PH model read in another time unit is refused, saying what to do."""

import math

import numpy as np
import pandas as pd
import pytest
import surpyval as surv

from backend.services import rbd_analysis as ra
from backend.services.rbd_analysis import AnalysisError
from backend.tests.test_rbd_analysis import _edge, _io_nodes

MU, SIGMA = 2.0, 0.4  # the repair: lognormal, mean exp(mu + sigma^2 / 2) hours


@pytest.fixture(scope="module")
def entry():
    rng = np.random.default_rng(1)
    z = rng.uniform(0, 1, 80)
    x = 1000 * rng.weibull(1.5, 80) * np.exp(-0.7 * z)
    fitted = surv.WeibullPH.fit_from_df(pd.DataFrame({"x": x, "z": z}), x_col="x", Z_cols=["z"])
    return {"model": fitted, "fields": [{"name": "z", "type": "number", "default": 0.5}]}


def _graph(**model_extra):
    seal = {"id": "ph", "type": "component", "data": {
        "label": "Seal",
        "model": {"source": "saved", "modelId": "m-ph", "kind": "regression", "distribution": "Weibull PH",
                  **model_extra},
        "repair": {"source": "params", "distribution_id": "lognormal",
                   "params": [{"name": "mu", "value": MU}, {"name": "sigma", "value": SIGMA}]}}}
    return {"unit": "hours", "repairable": True, "nodes": _io_nodes() + [seal],
            "edges": [_edge("input", "ph"), _edge("ph", "output")]}


def test_a_ph_block_gets_its_exact_availability(entry):
    graph = _graph()
    resolve = lambda _id: entry  # noqa: E731
    base = ra.analyze_availability(graph, resolve_model=resolve, simulate=False)
    exact = ra.exact_availability(graph, resolve_model=resolve)
    assert exact["status"] == "ok"
    assert exact["routes"]["mean_availability"]["route"] == "exact"
    # Long-run availability = mean life / (mean life + mean repair), the life at the
    # model's default covariates (z = 0.5), as a non-repairable diagram reads it with none given.
    life = entry["model"].at(pd.DataFrame({"z": [0.5]}))
    mttr = math.exp(MU + SIGMA ** 2 / 2)
    expected = float(life.mean()) / (float(life.mean()) + mttr)
    assert base["steady_state_availability"] == pytest.approx(expected, rel=1e-6)
    # The same curve the non-repairable analysis reads from the block.
    built = ra._build_distribution(graph["nodes"][-1]["data"]["model"], "Seal", resolve, None)
    t = np.array([100.0, 500.0, 2000.0])
    assert np.allclose(life.sf(t), built.sf(t), rtol=1e-12)


def test_a_ph_block_read_in_another_unit_is_refused_with_what_to_do(entry):
    graph = _graph(converted={"factor": 24.0})
    with pytest.raises(AnalysisError, match="another time unit.*Set the diagram's unit"):
        ra.exact_availability(graph, resolve_model=lambda _id: entry)
