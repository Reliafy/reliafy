"""Compare with… on blocks with capacities: what each design delivers, beside its availability."""

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_capacity, rbd_compare, rbd_downtime_risk  # noqa: E402
from backend.tests.test_rbd_contract_output import YEAR, _by_hand, _plant  # noqa: E402


@pytest.fixture(autouse=True, scope="module")
def _time_for_every_period():
    """A busy machine plays fewer periods in the output's time budget: here every one asked for is played."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rbd_downtime_risk, "OUTPUT_TIME_BUDGET", 3600.0)
        yield


@pytest.fixture(scope="module")
def spare():
    """The plant repaired in 66.7 h against the same with a spare on site: 24 h."""
    return rbd_compare.compare_availability(_plant(66.7), _plant(24.0), t_simulation=YEAR)


def test_a_spare_that_saves_output_but_no_stoppage_shows_what_it_saves(spare):
    """Availability with any output barely moves (one inverter in four keeps it up); the output does."""
    assert spare["method"] == "exact"
    assert abs(spare["differences"]["availability"]["exact"]) < 1e-5
    out = spare["output"]
    # By hand: each inverter up 4380 / (4380 + r) of the time, the transformer 43800 / 43887.8.
    tx = 43800 / 43887.8
    assert out["a"]["long_run"] == pytest.approx(4380 / 4446.7 * tx, rel=1e-9)
    assert out["b"]["long_run"] == pytest.approx(4380 / 4404 * tx, rel=1e-9)
    assert out["difference"]["long_run"] == pytest.approx(out["b"]["long_run"] - out["a"]["long_run"], rel=1e-12)
    assert out["difference"]["average_output"] == pytest.approx(100 * out["difference"]["long_run"], rel=1e-12)
    # The Calculator's own figures, long run and over the first year.
    for key, graph in (("a", _plant(66.7)), ("b", _plant(24.0))):
        made = rbd_capacity.production(graph, t=YEAR)
        assert out[key]["long_run"] == pytest.approx(made["share_of_full"], rel=1e-12)
        assert out[key]["window"] == pytest.approx(made["period"]["share_of_full"], rel=1e-12)


def test_the_chance_of_falling_short_is_compared_over_the_same_years(spare):
    chance = spare["output"]["chance"]
    assert (chance["target"], chance["period"], chance["target_from"]) == (97.0, YEAR, "a")
    by_hand = {k: _by_hand(r)[0] for k, r in (("a", 66.7), ("b", 24.0))}
    for key in ("a", "b"):
        assert chance[key]["probability"] == pytest.approx(by_hand[key], abs=0.01)
        assert chance[key]["probability"] < chance[key]["upper"] < chance[key]["probability"] + 0.01
    gap = chance["difference"]
    assert gap["estimate"] == pytest.approx(chance["b"]["probability"] - chance["a"]["probability"], abs=1e-12)
    assert gap["lower"] < gap["estimate"] < gap["upper"] < 0  # B falls short less often, beyond the simulation's noise
    # Design A's years are the first of the Calculator's own, so the two pages agree.
    n = chance["n_simulations"]
    calc = ra.analyze_availability(_plant(66.7), t_simulation=YEAR, n_simulations=n)["contract"]["output"]
    assert 1 - calc["met"]["probability"] == pytest.approx(chance["a"]["probability"], abs=1e-12)


def test_the_chance_is_counted_on_as_many_years_as_the_diagrams_own_answer():
    """Told how many years the answer beside it counted, the comparison plays those same years."""
    calc = ra.analyze_availability(_plant(66.7), t_simulation=YEAR, n_simulations=300)["contract"]["output"]
    chance = rbd_compare.compare_availability(_plant(66.7), _plant(24.0), t_simulation=YEAR,
                                              periods=calc["n_simulations"])["output"]["chance"]
    assert chance["n_simulations"] == calc["n_simulations"] == 300
    assert chance["a"]["probability"] == pytest.approx(1 - calc["met"]["probability"], abs=1e-12)
    assert chance["a"]["upper"] == pytest.approx(1 - calc["met"]["lower"], abs=1e-12)


def test_shares_of_different_amounts_are_not_subtracted():
    """A fifth inverter raises the full output to 125: each share is of its own, so only the outputs are compared."""
    a, b = _plant(), _plant(units=5)
    for g in (a, b):
        del g["costs"]
    out = rbd_compare.compare_availability(a, b, t_simulation=YEAR)["output"]
    assert (out["a"]["against"], out["b"]["against"], out["same_basis"]) == (100.0, 125.0, False)
    assert out["difference"]["long_run"] is None
    assert out["difference"]["average_output"] == pytest.approx(25 * 4380 / 4446.7 * 43800 / 43887.8, rel=1e-9)
    assert out["chance"] is None  # no target set
    # The same demand on both makes them comparable.
    for g in (a, b):
        g["production"] = {"demand": 90, "unit": "MW"}
    out = rbd_compare.compare_availability(a, b, t_simulation=YEAR)["output"]
    assert out["same_basis"] and out["difference"]["long_run"] > 0 and out["a"]["unit"] == "MW"


def test_only_diagrams_with_capacities_get_it():
    plain, capped = _plant(capacity=None), _plant()
    assert "output" not in rbd_compare.compare_availability(plain, plain, t_simulation=YEAR)
    out = rbd_compare.compare_availability(plain, capped, t_simulation=YEAR)["output"]
    assert out["a"] is None and out["b"]["long_run"] == pytest.approx(0.983, abs=0.001)
    assert out["chance"]["a"] is None and "difference" not in out["chance"]
