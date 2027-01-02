"""A condition and life model's prediction is worked out a few ages at a time.

An as-of-now repairable diagram asks for about 47,000 ages at once; laid out together that took some 10 GB."""

import tracemalloc

import numpy as np

from backend import joint
from backend.joint_pieces import PIECE
from backend.tests.test_joint_models import fitted  # noqa: F401


def _unit(fitted):  # noqa: F811
    """A unit's prediction as the app makes it, and SurPyval's own."""
    inp = fitted["out"]["units"][list(fitted["out"]["units"])[0]]
    pred = joint.predict(fitted["model"], inp["covariates"], inp["markers"], inp["age"])
    return pred, type(pred)(pred.model, *pred._args)


def test_the_same_figures_as_every_age_at_once(fitted):  # noqa: F811
    pred, plain = _unit(fitted)
    ages = np.append(pred.age + np.linspace(-5.0, 90.0, 2 * PIECE + 37), [np.inf, np.nan])
    for name in ("sf", "ff", "Hf", "hf", "df"):
        np.testing.assert_allclose(getattr(pred, name)(ages), getattr(plain, name)(ages), rtol=1e-11, atol=1e-14)
    table = ages[:6].reshape(2, 3)
    assert pred.sf(table).shape == (2, 3) and np.shape(pred.sf(pred.age + 5.0)) == ()
    assert pred.sf(np.array([])).size == 0
    assert pred.remaining_life(0.5) == plain.remaining_life(0.5)


def test_many_ages_take_the_memory_of_one_piece(fitted):  # noqa: F811
    pred, _ = _unit(fitted)
    ages = pred.age + np.linspace(0.01, 60.0, 10_000)
    tracemalloc.start()
    try:
        pred.sf(ages)
        assert tracemalloc.get_traced_memory()[1] < 200e6  # all at once: over 2 GB
    finally:
        tracemalloc.stop()


def test_a_prediction_at_other_parameters_works_in_pieces_too(fitted):  # noqa: F811
    pred, plain = _unit(fitted)
    params = pred.params * 1.01
    ages = pred.age + np.linspace(0.01, 60.0, PIECE + 5)
    drawn = pred.with_params(params)
    assert drawn._log_sf_hf.__module__ == "backend.joint_pieces"
    np.testing.assert_allclose(drawn.sf(ages), plain.with_params(params).sf(ages), rtol=1e-11)
    assert not np.allclose(drawn.sf(ages), pred.sf(ages), rtol=1e-6)
