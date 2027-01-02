"""Compare with…: a rare-event difference (#1142, ANA-SYS-03). A second repair
crew matters only when two blocks are down together, so nearly every paired
simulation gives the two designs the same availability. The run used to stop
after its first batch of 500 on a handful (or none) of differing simulations,
reporting "0 (0 to 0)" or an interval far too narrow."""

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_compare  # noqa: E402
from backend.tests.test_rbd_costs import _exp, _node, _series  # noqa: E402


def _three_pumps(crews):
    """Three pumps in series, each failing at 3e-5 /h (MTTF 33,333 h) and
    repaired in 72 h on average (both exponential), sharing ``crews`` crews."""
    nodes = [_node(n, model=_exp(3e-5), repair=_exp(1 / 72)) for n in ("p", "q", "s")]
    return _series(*nodes, repair_crews={"crews": crews})


def test_a_second_crew_is_not_called_zero_after_one_batch():
    one, two = _three_pumps(1), _three_pumps(2)
    # The exact answer, independent of the simulation: RePyability's Markov
    # chain over the first year (exponential lives and repairs). A pump is
    # down 72/33,405 ≈ 0.22% of the time, so a second pump fails while one is
    # in repair in roughly 1 year in 70; then the second crew saves its wait
    # (≈ 36 h on average). The exact year-one gain is 1.35e-5 (0.00135 points).
    exact = (ra._build_repairable_rbd(two)[0].mission_availability(8760)
             - ra._build_repairable_rbd(one)[0].mission_availability(8760))
    assert exact == pytest.approx(1.346e-5, rel=0.01)

    out = rbd_compare.compare_availability(one, two, t_simulation=8760, exact=False)
    d = out["differences"]["availability"]
    # Old: 500 simulations, none differing: "0 (0 to 0)", reached.
    # New: it runs on until 30 simulations differ: 1.06e-5 (6.3e-6 to 1.49e-5).
    assert out["n_simulations"] > 500
    assert d["differing"] >= rbd_compare._MIN_DIFFERING or not d["reached"]
    assert d["lower"] <= exact <= d["upper"]
    assert d["lower"] > 0


def test_a_run_that_never_sees_enough_differing_simulations_says_so(monkeypatch):
    """Capped before 30 simulations differ, the precision isn't reached."""
    one, two = _three_pumps(1), _three_pumps(2)
    monkeypatch.setattr(rbd_compare, "_MIN_DIFFERING", 10**6)
    out = rbd_compare.compare_availability(one, two, t_simulation=8760, exact=False)
    assert out["differences"]["availability"]["reached"] is False
