"""units.HOURS_PER and units.DAYS_PER: one table each, and every module's own
name for one is that table. The literals below are the tables as each module
had them written out before they were shared."""
from __future__ import annotations

import importlib

import pytest

from backend import units

HOURS_AS_WRITTEN = {"hour": 1.0, "day": 24.0, "week": 168.0, "month": 730.5, "year": 8766.0, "minute": 1 / 60}
DAYS_AS_WRITTEN = {"second": 1 / 86400, "minute": 1 / 1440, "hour": 1 / 24, "day": 1.0, "week": 7.0,
                   "month": 365.25 / 12, "year": 365.25}


def _exactly(table: dict) -> list:
    """Keys in order, each value's type and its bits."""
    return [(k, type(v).__name__, v.hex()) for k, v in table.items()]


def test_the_hours_table_is_exactly_the_one_written_out():
    assert _exactly(units.HOURS_PER) == _exactly(HOURS_AS_WRITTEN)


def test_the_days_table_is_exactly_the_one_written_out():
    assert _exactly(units.DAYS_PER) == _exactly(DAYS_AS_WRITTEN)


def test_the_two_tables_are_one_convention():
    """24 hours a day; a month is a twelfth of 365.25 days."""
    for unit, hours in units.HOURS_PER.items():
        assert hours == pytest.approx(units.DAYS_PER[unit] * 24, rel=1e-15)
    assert units.HOURS_PER["year"] == 365.25 * 24
    assert units.HOURS_PER["month"] == 365.25 * 24 / 12
    assert "second" not in units.HOURS_PER


HOURS_NAMES = [("backend.maintenance.position_rbd_rows", "_HOURS_IN"), ("backend.maintenance.position_models", "_HOURS_IN"),
               ("backend.maintenance.rbd_tree_plan", "_HOURS_IN"), ("backend.maintenance.rcm_graph", "_PER_HOUR"),
               ("backend.services.covariate_binding", "HOURS")]


@pytest.mark.parametrize("module, name", HOURS_NAMES, ids=[f"{m.rsplit('.', 1)[1]}.{n}" for m, n in HOURS_NAMES])
def test_each_modules_hours_table_is_the_shared_one(module, name):
    table = getattr(importlib.import_module(module), name)
    assert table is units.HOURS_PER
    assert _exactly(table) == _exactly(HOURS_AS_WRITTEN)


def test_the_joint_models_days_table_is_the_shared_one():
    from backend import joint

    assert joint._DAYS_PER is units.DAYS_PER
    assert _exactly(joint._DAYS_PER) == _exactly(DAYS_AS_WRITTEN)
