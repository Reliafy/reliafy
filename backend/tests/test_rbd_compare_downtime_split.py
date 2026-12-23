"""Compare with… shows each design's long-run planned/unplanned downtime split (MNE-AVL-01):
the slurry pump's 60 h change against a 12 h pre-kitted one, hours a year beside each share."""

import math
import copy

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_compare  # noqa: E402
from backend.tests.test_rbd_costs import _exp, _node, _series, _w  # noqa: E402


def _slurry(duration):
    p = _node("p", model=_w(2000, 2.2), repair=_exp(1 / 30),
              preventive={"policy": "age", "interval": 900, "duration": duration})
    return _series(p)


def test_compare_carries_each_designs_planned_and_unplanned_hours():
    out = rbd_compare.compare_availability(_slurry(12), _slurry(60), t_simulation=5000, n_simulations=200)
    a, b = out["designs"]["a"]["downtime"], out["designs"]["b"]["downtime"]
    year = 8766
    assert a["units_per_year"] == pytest.approx(year, rel=1e-3)
    # Hand check (persona record): 60 h change: planned 487 h, unplanned 45.8 h a year.
    assert b["planned"] * year == pytest.approx(487, rel=0.01)
    assert b["unplanned"] * year == pytest.approx(45.8, rel=0.02)
    # 12 h pre-kitted: planned 102 h, unplanned 48 h a year.
    assert a["planned"] * year == pytest.approx(102, rel=0.02)
    assert a["unplanned"] * year == pytest.approx(48, rel=0.02)
    assert a["planned"] + a["unplanned"] == pytest.approx(a["total"], rel=1e-9)
    assert a["total"] == pytest.approx(out["designs"]["a"]["unavailability"], rel=1e-6)


def test_a_design_with_no_planned_work_is_all_unplanned():
    plain = _series(_node("p", model=_exp(1 / 1000), repair=_exp(1 / 10)))
    out = rbd_compare.compare_availability(plain, copy.deepcopy(plain), t_simulation=2000, n_simulations=100)
    d = out["designs"]["a"]["downtime"]
    assert d["planned"] == 0.0 and d["unplanned"] == pytest.approx(10 / 1010, rel=1e-9)


def test_the_rbd_list_counts_blocks_not_input_and_output():
    """DES-J10: a diagram with one component read "3 blocks" (Input and Output counted)."""
    from backend.routers.rbds import block_count

    one = _series(_node("p", model=_exp(0.001)))
    assert len(one["nodes"]) == 3 and block_count(one) == 1
    voted = _series(_node("a"), _node("b"))
    voted["nodes"].append({"id": "k", "type": "knode", "data": {"k": 1}})
    assert block_count(voted) == 2


def test_a_series_of_n_takes_its_plan_row_as_each_units_task():
    """DES-J11: a Series ×n block's plan row (its data.preventive) is every unit's task: the
    diagram is the same as n components each with that task."""
    from backend.services import rbd_analysis as ra
    from backend.tests.test_rbd_costs import N

    pm = {"policy": "age", "interval": 900, "duration": 12}
    life = {"model": _w(2000, 2.2), "repair": _exp(1 / 30)}
    n_block = _series({"id": "s", "type": "series", "position": {"x": 0, "y": 0},
                       "data": {"label": "Pumps", "n": 3, **life, "preventive": pm}})
    drawn = _series(*(_node(f"p{i}", **life, preventive=pm) for i in range(1, 4)))
    bare = _series({"id": "s", "type": "series", "position": {"x": 0, "y": 0},
                    "data": {"label": "Pumps", "n": 3, **life}})
    a = ra.analyze_availability(n_block, n_simulations=N)["steady_state_availability"]
    b = ra.analyze_availability(drawn, n_simulations=N)["steady_state_availability"]
    c = ra.analyze_availability(bare, n_simulations=N)["steady_state_availability"]
    assert a == pytest.approx(b, rel=1e-9) and abs(a - c) > 1e-3


def test_two_safety_functions_compare_by_pfdavg_and_sil():
    """Each design's PFDavg and SIL are its own page's; a diagram that isn't one carries none."""
    from backend.services import rbd_analysis as ra

    def sif(months):
        g = _series(_node("v", model=_exp(4e-6), repair=_exp(1 / 8), inspection={"interval": 730 * months, "duration": 0}))
        return {**g, "safety_function": True, "target_sil": 2}

    out = rbd_compare.compare_availability(sif(12), sif(3), t_simulation=8760, n_simulations=100)
    for key, months, sil in (("a", 12, 1), ("b", 3, 2)):
        said = out["designs"][key]["safety"]
        own = ra.analyze_availability(sif(months), t_simulation=8760, n_simulations=100)["safety"]
        assert said["pfd_avg"] == pytest.approx(own["pfd_avg"], rel=1e-9) and said["sil"] == own["sil"] == sil
        assert said["pfd_avg"] == pytest.approx(4e-6 * 730 * months / 2, rel=0.05)
        # The highest it gets, just before a test: about twice the average.
        assert said["peak_pfd"]["t"] == 730 * months
        assert said["peak_pfd"]["value"] == pytest.approx(1 - math.exp(-4e-6 * 730 * months), rel=1e-3)
    plain = _series(_node("p", model=_exp(1 / 1000), repair=_exp(1 / 10)))
    assert "safety" not in rbd_compare.compare_availability(
        plain, copy.deepcopy(plain), t_simulation=2000, n_simulations=100)["designs"]["a"]
