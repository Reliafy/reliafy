"""backend/numbers.py: a float, or None when there is no finite number."""
from __future__ import annotations

import decimal
import fractions
import importlib
import math

import numpy as np
import pytest

from backend.numbers import exp_interval, finite_or_none

FLOATS = [
    (True, 1.0), (False, 0.0), (0, 0.0), (-1, -1.0), (2**53 + 1, 9007199254740992.0), (10**308, 1e308),
    (1.5, 1.5), (5e-324, 5e-324), (1.7976931348623157e308, 1.7976931348623157e308),
    ("1", 1.0), (" 2.5 ", 2.5), ("1e5", 100000.0), ("1_000", 1000.0), (b"3", 3.0),
    (decimal.Decimal("1.1"), 1.1), (fractions.Fraction(1, 4), 0.25),
    (np.float64(1.25), 1.25), (np.float32(1.5), 1.5), (np.int64(3), 3.0), (np.bool_(True), 1.0),
    (np.array(1.5), 1.5), (np.array(3), 3.0), (np.array("7"), 7.0),
]

NONE = [
    None, "", " ", "abc", "1,5", "0x10", "nan", "inf", "-inf", "Infinity", "1e999",
    float("nan"), float("inf"), float("-inf"),
    1j, complex(1, 0),
    decimal.Decimal("NaN"), decimal.Decimal("sNaN"), decimal.Decimal("Infinity"), decimal.Decimal("1e400"),
    np.float64("nan"), np.float64("inf"), np.float64("-inf"), np.float32("inf"), np.array(1 + 2j),
    np.array(float("nan")), np.array(float("inf")), np.array("x"), np.array([]), np.array([1.0, 2.0]),
    [], [1.0], (), {}, object(),
]


@pytest.mark.parametrize("value, expected", FLOATS, ids=[f"{i}-{type(v).__name__}" for i, (v, _) in enumerate(FLOATS)])
def test_a_finite_number_comes_back_as_a_float(value, expected):
    got = finite_or_none(value)
    assert type(got) is float
    assert got == expected


def test_negative_zero_keeps_its_sign():
    assert math.copysign(1.0, finite_or_none(-0.0)) == -1.0


@pytest.mark.parametrize("value", NONE, ids=[f"{i}-{type(v).__name__}" for i, v in enumerate(NONE)])
def test_anything_else_is_none(value):
    assert finite_or_none(value) is None


@pytest.mark.parametrize("value", [10**309, -(10**400), fractions.Fraction(10**400, 1)], ids=["big", "-big", "fraction"])
def test_an_integer_too_large_for_a_float_raises_as_float_does(value):
    with pytest.raises(OverflowError):
        finite_or_none(value)


def test_a_numpy_complex_scalar_gives_its_real_part_with_numpys_warning():
    """``float()`` takes a NumPy complex scalar (and warns); a Python complex it refuses."""
    with pytest.warns(Warning, match="discards the imaginary part"):
        assert finite_or_none(np.complex128(1 + 2j)) == 1.0


def test_other_errors_from_float_pass_through():
    class Boom:
        def __float__(self):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        finite_or_none(Boom())


#: Every module's own name for the helper is the shared function itself.
ALIASES = [
    ("backend.alt", "_finite_or_none"), ("backend.competing_risks", "_num"), ("backend.correlated_lives", "_f"),
    ("backend.degradation_induced", "_f"), ("backend.joint", "_f"), ("backend.life_bounds", "_num"),
    ("backend.more_models", "_f"), ("backend.np_life", "_num"), ("backend.regression_diagnostics", "_num"),
    ("backend.two_clocks", "_f"), ("backend.wear_process", "_num"),
    ("backend.maintenance.position_model_store", "_num"), ("backend.mcp.context", "_finite"),
    ("backend.mcp_server", "_finite"), ("backend.scripts.export_reference", "_num"),
    ("backend.services.bayes_life", "_f"), ("backend.services.compare_groups", "_number"),
    ("backend.services.outage_logs", "_f"), ("backend.services.rbd_measures", "_num"),
    ("backend.services.rbd_sensitivity", "_fin"), ("backend.services.repair_or_replace", "_finite"),
    ("backend.services.strategy_calendar", "_finite"),
]


@pytest.mark.parametrize("module, name", ALIASES, ids=lambda v: v)
def test_each_modules_name_is_the_shared_helper(module, name):
    assert getattr(importlib.import_module(module), name) is finite_or_none


def test_an_interval_as_its_ratio():
    assert exp_interval([-1.0, 2.0]) == pytest.approx([math.exp(-1), math.exp(2)])
    # A sign turns it round, and the lower end still comes first.
    assert exp_interval([-1.0, 2.0], -1.0) == pytest.approx([math.exp(-2), math.exp(1)])


@pytest.mark.parametrize("ci", [
    None, [], [None, 1.0], [1.0, None], [-9e7, 9e7], [700.0, 710.0], [float("-inf"), 1.0 + 1e3],
    [0.0, float("inf")], [float("nan"), 1.0], (np.float64(-1e5), np.float64(1e5)),
])
def test_an_interval_with_no_finite_ratio_is_none(ci):
    """Data that can't pin a coefficient down gives an interval millions wide: no range, not an error."""
    assert exp_interval(ci) is None
    assert not ci or None in ci or exp_interval([-ci[0], -ci[1]], -1.0) is None
