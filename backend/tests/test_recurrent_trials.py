"""Success or failure trials, a block a row: the reliability of each block seen and fitted, the next blocks, and
the same blocks under the other growth models. Checked against the fitted curve and the Calculator's own window."""

import numpy as np
import pandas as pd
import pytest

from backend import recurrent as rec
from backend import recurrent_forecast as rf
from backend.tests.test_recurrent_panel_counts import api  # noqa: F401 - api is a fixture

MAPPING = {"x": "Cumulative trials", "n": "Failures", "one_stream": True, "panel": True, "block": "Block"}
BLOCKS = pd.DataFrame({"Block": ["Mk 1", "Mk 2", "Mk 3", "Mk 4", "Mk 5"],
                       "Cumulative trials": [20, 40, 60, 80, 100], "Failures": [8, 5, 4, 2, 2]})


@pytest.fixture(scope="module")
def fitted():
    payload, live = rec.fit(BLOCKS, MAPPING, "crow_amsaa", "Trials", gof_test=False)
    return payload, rec.get_live(live)


def test_each_block_seen_and_fitted(fitted):
    payload, model = fitted
    blocks = payload["trials"]["blocks"]
    assert [b["name"] for b in blocks] == ["Mk 1", "Mk 2", "Mk 3", "Mk 4", "Mk 5"]
    assert [b["observed"] for b in blocks] == pytest.approx([0.6, 0.75, 0.8, 0.9, 0.9])
    a, b = blocks[2]["from"], blocks[2]["to"]
    expected = float(model.cif(np.array([b]))[0] - model.cif(np.array([a]))[0])
    assert blocks[2]["fitted"] == pytest.approx(1 - expected / 20)
    assert all(b["ci"][0] < b["fitted"] < b["ci"][1] for b in blocks)


def test_a_block_ahead_is_the_calculators_window(fitted):
    payload, model = fitted
    ahead = payload["trials"]["ahead"]
    assert [(b["from"], b["to"]) for b in ahead] == [(100, 120), (120, 140), (140, 160), (160, 180), (180, 200)]
    win = rf.calculate(model, payload, 160, start=140)["window"]
    eighth = ahead[2]
    assert eighth["block"] == 8 and eighth["failures"] is None and eighth["observed"] is None
    assert eighth["fitted"] == pytest.approx(1 - win["expected"] / 20)
    assert eighth["ci"] == pytest.approx([1 - win["mean_ci"][1] / 20, 1 - win["mean_ci"][0] / 20])
    assert eighth["fitted"] == pytest.approx(0.900, abs=5e-4)


def test_the_other_models_on_the_same_blocks(fitted):
    payload, _ = fitted
    others = {o["id"]: o for o in payload["trials"]["others"]}
    assert "crow_amsaa" not in others and "duane" not in others
    goel, _ = rec.fit(BLOCKS, MAPPING, "goel_okumoto", "Trials", gof_test=False)
    own = [b["fitted"] for b in goel["trials"]["blocks"] + goel["trials"]["ahead"]]
    assert others["goel_okumoto"]["fitted"] == pytest.approx(own, rel=1e-6)
    assert others["goel_okumoto"]["aic"] == pytest.approx(next(g["value"] for g in goel["gof"] if g["id"] == "aic"))
    aics = [o["aic"] for o in payload["trials"]["others"]]
    assert aics == sorted(aics)


def test_only_one_designs_trials_have_them():
    # Hours, not trials; several systems; more failures than trials in a block.
    hours, _ = rec.fit(BLOCKS, MAPPING, "crow_amsaa", "Hours", gof_test=False)
    assert "trials" not in hours
    two = pd.concat([BLOCKS.assign(item="A"), BLOCKS.assign(item="B")])
    both, _ = rec.fit(two, {**{k: v for k, v in MAPPING.items() if k != "one_stream"}, "i": "item"}, "crow_amsaa",
                      "Trials", gof_test=False)
    assert "trials" not in both
    many, _ = rec.fit(BLOCKS.assign(Failures=[40, 5, 4, 2, 2]), MAPPING, "crow_amsaa", "Trials", gof_test=False)
    assert "trials" not in many


def test_a_typed_table_is_fitted_then_saved_with_its_blocks(api):
    form = {"x": "Cumulative trials", "n": "Failures", "one_stream": "true", "panel": "true", "block": "Block", "unit": "Trials"}
    file = {"file": ("Igniter.csv", BLOCKS.to_csv(index=False).encode(), "text/csv")}
    fit = api.post("/api/recurrent/fit", data=form, files=file)
    assert fit.status_code == 200 and fit.json()["results"]["trials"]["blocks"][4]["name"] == "Mk 5"
    saved = api.post("/api/recurrent/models", data={**form, "name": "Igniter growth"}, files=file)
    assert saved.status_code == 200
    read = api.get(f"/api/recurrent/models/{saved.json()['id']}").json()
    assert read["spec"]["mapping"]["block"] == "Block"
    assert len(read["results"]["trials"]["ahead"]) == 5
