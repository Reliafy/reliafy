"""The normal quantiles of the 90% rule have one home, backend/levels.py, and
every module's own name for one is that same number, bit for bit."""
from __future__ import annotations

import importlib

import pytest
from scipy import stats

from backend import levels

#: The values as they were typed in each module before they were shared.
TWO_SIDED = 1.6448536269514722
ONE_SIDED = 1.2815515655446004


def test_the_two_sided_quantile_is_exactly_the_typed_value():
    assert levels.Z == TWO_SIDED
    assert levels.Z.hex() == "0x1.a515209676abbp+0"
    assert levels.Z == pytest.approx(stats.norm.ppf(0.95), rel=1e-15)


def test_the_one_sided_quantile_is_exactly_the_typed_value():
    assert levels.Z_ONE == ONE_SIDED
    assert levels.Z_ONE.hex() == "0x1.4813c36e26d32p+0"
    assert levels.Z_ONE == pytest.approx(stats.norm.ppf(0.90), rel=1e-15)


ALIASES = [
    ("backend.services.compare_groups", "_Z_TWO_SIDED", TWO_SIDED),
    ("backend.services.strategy_uncertainty", "_Z", TWO_SIDED),
    ("backend.services.rbd_downtime_risk", "_Z_TWO", TWO_SIDED),
    ("backend.services.rbd_downtime_risk", "_Z_ONE", ONE_SIDED),
    ("backend.services.rbd_next_failure", "NEXT_FAILURE_Z", TWO_SIDED),
    ("backend.services.strategy", "_Z_ONE_SIDED", ONE_SIDED),
]


@pytest.mark.parametrize("module, name, value", ALIASES, ids=[f"{m.rsplit('.', 1)[1]}.{n}" for m, n, _ in ALIASES])
def test_each_modules_name_is_the_shared_number(module, name, value):
    got = getattr(importlib.import_module(module), name)
    assert type(got) is float
    assert got.hex() == value.hex()


def test_the_exported_script_still_carries_the_number_written_out():
    """Download as Python copies NEXT_FAILURE_Z into its script by value."""
    from backend.services import rbd_next_failure

    assert "NEXT_FAILURE_Z = 1.6448536269514722\n" in rbd_next_failure.export_source()
