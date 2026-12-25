"""Failures all at one time: a shape can't be read from them, a constant rate can (yearly proof tests)."""

import numpy as np
import pytest

from backend import fitting

DATA = {"x": np.full(120, 365.0), "c": np.array([0] * 4 + [1] * 116)}


def test_a_rate_from_yearly_tests_isnt_called_meaningless():
    note, = fitting.data_warnings(DATA, "exponential")
    assert "meaningless" not in note and "the rate is the failures over the running time" in note.lower()
    # Every other family still says so, and what to fit instead.
    for dist in ("weibull", None):
        note, = fitting.data_warnings(DATA, dist)
        assert "Treat the fitted parameters and metrics as meaningless" in note and "an Exponential fit gives the rate" in note
    model = fitting.DISTRIBUTIONS["exponential"]["dist"].fit(DATA["x"], DATA["c"])
    assert model.params[0] == pytest.approx(4 / (120 * 365), rel=1e-4)
    assert fitting.data_warnings({"x": np.array([1.0, 2.0])}, "exponential") == []
