"""Which distribution parameter an accelerated life model's stress sets, and
how it maps to the characteristic life the page shows. SurPyval sets the
Weibull's alpha and the normal's mu to phi(stress), the lognormal's mu to
log(phi), and the exponential's rate and the gamma's rate beta to 1/phi.
Before, the app took parameter 0 as the life everywhere: a gamma model showed
its placeholder beta = 1 as its shape (alpha left out), and the lognormal,
exponential and gamma probability-plot lines and each level's own life were
on the wrong scale."""

import numpy as np
import pandas as pd
import pytest
from surpyval import AcceleratedLife

from backend import alt

STRESS = np.array([[398.15]])


def _data(seed=3):
    rng = np.random.default_rng(seed)
    rows = []
    for c in (85.0, 105.0, 125.0):
        life = 0.05 * np.exp(4500.0 / (c + 273.15))
        for t in life * rng.weibull(2.2, 20):
            rows.append({"hours": float(t), "temp_C": c})
    return pd.DataFrame(rows)


def _model(df, distribution_id):
    inputs = alt.build_inputs(df, {"x": "hours"}, ["temp_C"], ["°C"])
    return AcceleratedLife(alt.DISTRIBUTIONS[distribution_id]["dist"],
                           alt.LIFE_MODELS["arrhenius"]["model"]).fit(**inputs)


@pytest.mark.parametrize("distribution_id", alt.ALT_DISTRIBUTIONS)
def test_the_plain_distribution_at_a_stress_is_surpyvals_model_there(distribution_id):
    m = _model(_data(), distribution_id)
    names = list(alt.DISTRIBUTIONS[distribution_id]["dist"].parameter_names)
    assert names[alt.life_index(distribution_id)] == m.life_parameter
    life = float(alt._characteristic_life(m, STRESS)[0])
    plain = alt.DISTRIBUTIONS[distribution_id]["dist"].from_params(alt.dist_params_at(distribution_id, m, life))
    t = np.array([300.0, 1000.0, 3000.0])
    assert np.ravel(plain.ff(t)) == pytest.approx(np.ravel(m.ff(t, STRESS)), rel=1e-9)
    assert float(alt.param_to_life(distribution_id, alt.life_to_param(distribution_id, life))) == pytest.approx(life)


def test_a_gamma_model_shows_its_shape_alpha():
    df = _data()
    m = _model(df, "gamma")
    payload, _ = alt.fit(df, {"x": "hours"}, ["temp_C"], "gamma", "arrhenius", "hours", None, ["°C"], ["°C"])
    assert [p["name"] for p in payload["params"]] == ["alpha"]
    assert payload["params"][0]["value"] == pytest.approx(float(m.params[0]))
    assert payload["params"][0]["value"] != pytest.approx(1.0)


@pytest.mark.parametrize("distribution_id", alt.ALT_DISTRIBUTIONS)
def test_each_levels_own_life_is_on_the_models_scale(distribution_id):
    df = _data()
    payload, _ = alt.fit(df, {"x": "hours"}, ["temp_C"], distribution_id, "arrhenius", "hours", None,
                         ["°C"], ["°C"])
    for level in payload["levels"]:
        own = level.get("own")
        assert own is not None
        # A level's own fit and the model agree on its life to well within a factor of 2.
        assert 0.5 < own["life"] / level["characteristic_life"] < 2.0
        lo, hi = own["life_ci"]
        assert lo < own["life"] < hi
        assert [s["name"] for s in own["shape"]] == [p["name"] for p in payload["params"]]
