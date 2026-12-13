"""The RBD confidence band draws one-shot (per-demand) blocks from their test counts, so the
system's one-sided bound carries every block's evidence (MED-J03, ANA-OSD-02).

A block on a saved per-demand fit with n demands and f failures is drawn from Beta(n - f, f + 1):
its lower (1 - C) quantile is exactly the Clopper-Pearson one-sided lower bound at confidence C, so a
block alone gets its fit's own bound, and blocks together get the joint bound of their draws."""

from types import SimpleNamespace

import numpy as np
import pytest
from scipy import stats

from backend import fitting
from backend.services import rbd_analysis as ra
from backend.services import rbd_graph


def saved(model_id, demands, failures):
    res = fitting.result_per_demand(demands, failures)
    fit = SimpleNamespace(id=model_id, name=f"Lot {model_id}", kind="per_demand", results=res)
    return rbd_graph.normalize_model({"saved_model_id": model_id}, model_id, lambda _id: fit)


def series(models):
    ids = [f"c{i}" for i in range(len(models))]
    chain = ["input", *ids, "output"]
    nodes = [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
             *({"id": i, "type": "component", "data": {"label": i, "model": m}} for i, m in zip(ids, models))]
    return {"nodes": nodes, "edges": [{"source": a, "target": b} for a, b in zip(chain, chain[1:])], "unit": "Hours"}


def bound_at(res, t=0.5):
    row = res["band"]["targets"]["reliability"][0]
    assert row["t"] == t
    return row["bound"]


def test_one_block_alone_gets_its_fits_own_bound():
    # 400 firings, 2 failures: 90% one-sided Clopper-Pearson lower bound 0.98675 (the fit's own,
    # = Beta(398, 3).ppf(0.10)). Before, the band called the block "couldn't be loaded" and had none.
    model = saved("sq", 400, 2)
    assert model["bound"]["reliability_lower"] == pytest.approx(stats.beta.ppf(0.10, 398, 3), abs=1e-9)
    res = ra.analyze(series([model]), band={"level": 0.9, "times": [0.5]})
    assert [u["label"] for u in res["band"]["uncertain"]] == ["c0"] and not res["band"]["fixed"]
    assert "test counts" in res["band"]["uncertain"][0]["from_counts"]
    # 1,000 draws: the 10% quantile within 0.003 of the exact 0.98675.
    assert bound_at(res) == pytest.approx(0.98675, abs=0.003)


def test_system_bound_carries_every_one_shot_blocks_evidence():
    # MED-J03's evidence: a bench lot (177 demands, 1 failure; point 0.99435) in series with
    # electronics that never failed in 230 demands (point 100%, its own bound 0.1^(1/230) = 0.99004).
    # Before: the band held both at their point values (one unnamed), so it gave no bound from them.
    # Now the bound is the 10% quantile of Beta(176, 2) x Beta(230, 1), worked out here independently
    # with 400,000 draws (0.97252; the band gives 0.97178).
    bench, elec = saved("bench", 177, 1), saved("elec", 230, 0)
    assert elec["reliability"] == 1.0
    rng = np.random.default_rng(1)
    hand = float(np.quantile(rng.beta(176, 2, 400_000) * rng.beta(230, 1, 400_000), 0.10))
    res = ra.analyze(series([bench, elec]), band={"level": 0.9, "times": [0.5]})
    assert sorted(u["label"] for u in res["band"]["uncertain"]) == ["c0", "c1"]
    assert bound_at(res) == pytest.approx(hand, abs=0.003)
    # Higher than each block at its own bound at once (0.97820 x 0.99004 = 0.96846), as a joint bound is.
    assert bound_at(res) > 0.97 > stats.beta.ppf(0.10, 176, 2) * 0.1 ** (1 / 230)


def test_two_blocks_on_one_fit_share_each_draw():
    # Two squibs from one lot, either is enough: R = 1 - (1 - r)^2 with r drawn once per draw.
    model = saved("lot", 400, 2)
    g = series([model])
    g["nodes"].append({"id": "c1", "type": "component", "data": {"label": "c1", "model": model}})
    g["edges"] = [{"source": "input", "target": "c0"}, {"source": "input", "target": "c1"},
                  {"source": "c0", "target": "output"}, {"source": "c1", "target": "output"}]
    res = ra.analyze(g, band={"level": 0.9, "times": [0.5]})
    low = stats.beta.ppf(0.10, 398, 3)
    assert bound_at(res) == pytest.approx(1 - (1 - low) ** 2, abs=2e-4)


def test_a_typed_chance_stays_fixed_and_says_so():
    res = ra.analyze(series([{"kind": "per_demand", "reliability": 0.99}, saved("sq", 400, 2)]),
                     band={"level": 0.9, "times": [0.5]})
    assert [f["reason"] for f in res["band"]["fixed"]] == ["hand-entered chance per demand"]
