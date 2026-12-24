"""Nair's equal-precision band, drawn without the seconds SurPyval 0.34's own grid takes."""

import time

import numpy as np
import pytest
import surpyval as sp

from backend import band_speed, np_life

# The critical values SurPyval 0.34's own grid gives: (first and last a), the band's level, the value.
# Its error is largest over the shortest range, the last here: 1.1e-7.
SURPYVAL_034 = [
    ((0.1, 0.9), 0.90, 2.782198334),
    ((0.05, 0.6), 0.90, 2.689498523),
    ((0.03125, 0.96875), 0.90, 2.936730560),
    ((0.2, 0.25), 0.95, 2.346976778),
]


def test_still_needed():
    assert band_speed.needed(), (
        "SurPyval finds the equal-precision band quickly by itself now: remove backend/band_speed.py, "
        "this file and its line in backend/np_life.py.")


@pytest.mark.parametrize("a, confidence, value", SURPYVAL_034)
def test_the_critical_value_is_surpyvals(a, confidence, value):
    from surpyval.univariate.nonparametric import _bands

    _bands._critical_value.cache_clear()
    assert _bands._critical_value(*a, 1.0 - confidence, True) == pytest.approx(value, abs=2e-7)


def test_enough_basis_functions(monkeypatch):
    cases = [(c, 1.0, ratio, both) for c in (0.5, 2.5, 4.5) for ratio in (1.01, 30.0, 1e6) for both in (True, False)]
    here = [band_speed.stays_below(*case) for case in cases]
    monkeypatch.setattr(band_speed, "_EP_BASIS", 128)
    assert here == pytest.approx([band_speed.stays_below(*case) for case in cases], abs=1e-12)


def test_a_path_from_a_known_formula():
    # Slepian (1962): never above 0 over [t_l, t_u] has the chance arcsin(sqrt(t_l / t_u)) / pi.
    for ratio in (1.5, 10.0, 1000.0):
        assert band_speed.stays_below(0.0, 1.0, ratio) == pytest.approx(np.arcsin(ratio ** -0.5) / np.pi, abs=1e-12)


def test_both_bands_of_a_new_estimate_are_quick():
    from surpyval.univariate.nonparametric import _bands

    rng = np.random.default_rng(7)
    x = np.round(100 * rng.weibull(1.8, 40), 1) + 0.1
    model = sp.KaplanMeier.fit(x, c=(rng.uniform(size=40) < 0.2).astype(int))
    _bands._critical_value.cache_clear()
    started = time.process_time()
    out = np_life.bands(model)
    assert set(out) == {"hall-wellner", "nair"}
    assert time.process_time() - started < 3.0  # over 6 s of processor time on the grid, under 0.5 s here
