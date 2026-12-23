"""An availability target counted on output (``contract.output``): the chance a period delivers at
least that share of the demand, beside the chance it has any output in that share of its hours."""

import copy
import random

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_capacity, rbd_downtime_risk  # noqa: E402
from backend.tests.test_rbd_costs import _exp  # noqa: E402

YEAR = 8760.0


@pytest.fixture(autouse=True, scope="module")
def _time_for_every_period():
    """A busy machine plays fewer periods in the output's time budget: here every one asked for is played."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rbd_downtime_risk, "OUTPUT_TIME_BUDGET", 3600.0)
        yield


def _plant(repair_h=66.7, *, target=97.0, demand=None, capacity=25, units=4, pump_only=False, period=None):
    """Four inverters side by side (25 each, MTBF 4,380 h), one enough to have some output, then a
    transformer (MTBF 43,800 h, repair 87.8 h)."""
    inverters = {"id": "inv", "type": "parallel", "position": {"x": 0, "y": 0}, "data": {
        "label": "Inverter", "n": units, "k": 1, "model": _exp(1 / 4380), "repair": _exp(1 / repair_h),
        **({"capacity": capacity} if capacity else {})}}
    tx = {"id": "tx", "type": "component", "position": {"x": 1, "y": 0}, "data": {
        "label": "Transformer", "model": _exp(1 / 43800), "repair": _exp(1 / 87.8)}}
    if pump_only:
        tx["data"]["capacity"] = 100
    middle = [tx] if pump_only else [inverters, tx]
    ids = ["in", *(n["id"] for n in middle), "out"]
    return {"repairable": True, "unit": "Hours", "edges": [
        {"id": f"e{i}", "source": a, "target": b} for i, (a, b) in enumerate(zip(ids, ids[1:]))],
        "nodes": [{"id": "in", "type": "input", "data": {}}, *middle, {"id": "out", "type": "output", "data": {}}],
        "costs": {"contract": {"target": target, **({"period": period} if period else {})}},
        **({"production": {"demand": demand, "unit": "MW"}} if demand else {})}


def _by_hand(repair_h, target=0.97, years=30_000, seed=11):
    """The plant played out on its own, with none of the app's code: each unit's up and down times
    drawn one by one, the output between changes added up. ``(chance by output, by hours)``."""
    rng = random.Random(seed)
    low_output = low_hours = 0
    for _ in range(years):
        changes = []
        for unit, mean in [(0, 4380.0)] * 4 + [(1, 43800.0)]:
            t = rng.expovariate(1 / mean)
            while t < YEAR:
                back = t + rng.expovariate(1 / (repair_h if unit == 0 else 87.8))
                changes += [(t, unit, 1), (min(back, YEAR), unit, -1)]
                t = back + rng.expovariate(1 / mean)
        changes.sort()
        down, t, output, hours = [0, 0], 0.0, 0.0, 0.0
        for when, unit, step in [*changes, (YEAR, 0, 0)]:
            share = 0.0 if down[1] else (4 - down[0]) / 4
            output += share * (when - t)
            hours += (share > 0) * (when - t)
            down[unit] += step
            t = when
        low_output += output / YEAR < target
        low_hours += hours / YEAR < target
    return low_output / years, low_hours / years


@pytest.mark.parametrize("repair_h, about", [(66.7, 0.084), (24.0, 0.019)])
def test_the_chance_a_years_output_falls_short_matches_an_independent_simulation(repair_h, about):
    c = ra.analyze_availability(_plant(repair_h), t_simulation=YEAR, n_simulations=10_000)["contract"]
    out = c["output"]
    by_output, by_hours = _by_hand(repair_h)
    assert by_output == pytest.approx(about, abs=0.006)
    assert 1 - out["met"]["probability"] == pytest.approx(by_output, abs=0.01)
    assert 1 - c["met"]["probability"] == pytest.approx(by_hours, abs=0.004)
    # The range is one-sided at 90%, on the unfavourable side, as the hours' is.
    assert out["met"]["side"] == "lower" and out["met"]["level"] == 0.9
    assert out["met"]["probability"] - 0.01 < out["met"]["lower"] < out["met"]["probability"]
    # The mean of the years is the exact production availability of a year from new.
    exact = rbd_capacity.production({**_plant(repair_h), "production": {"period": YEAR}})["period"]["share_of_full"]
    assert out["share"]["mean"] == pytest.approx(exact, abs=0.001)
    assert (out["against"], out["of"], out["counts"], c["counts"]) == (100.0, "full_output", "output", "hours")
    missed = sum(s for s, hi in zip(out["periods"]["shares"], out["periods"]["edges"][1:]) if hi <= 0.97 + 1e-12)
    assert missed == pytest.approx(1 - out["met"]["probability"], abs=1e-9)


@pytest.mark.parametrize("period", [None, 720.0])
def test_the_hours_figures_do_not_move_and_both_count_the_same_periods(period):
    """With the capacities taken off, every figure of the result is what it was: only ``output`` is new."""
    kw = {"t_simulation": YEAR, "n_simulations": 1000}
    with_caps = ra.analyze_availability(_plant(period=period), **kw)
    without = ra.analyze_availability(_plant(period=period, capacity=None), **kw)
    out = with_caps["contract"].pop("output")
    assert "output" not in without["contract"]
    for key in ("contract", "downtime_risk", "precision", "per_node", "steady_state_availability"):
        assert with_caps[key] == without[key], key
    assert out["n_simulations"] == with_caps["contract"]["n_simulations"] == 1000
    # A period with 97% of the output has output in at least 97% of its hours.
    assert out["met"]["probability"] <= with_caps["contract"]["met"]["probability"]


def test_one_unit_that_carries_everything_misses_on_output_when_it_misses_on_hours():
    c = ra.analyze_availability(_plant(pump_only=True, target=99), t_simulation=YEAR, n_simulations=1000)["contract"]
    assert c["output"]["met"] == c["met"]
    assert c["output"]["share"]["mean"] == pytest.approx(c["availability"]["mean"], abs=1e-9)


def test_the_output_is_a_share_of_the_demand_once_one_is_set():
    """A demand of 75 is met with an inverter down, so fewer years fall short of it."""
    kw = {"t_simulation": YEAR, "n_simulations": 2000}
    full = ra.analyze_availability(_plant(), **kw)["contract"]["output"]
    asked = ra.analyze_availability(_plant(demand=75), **kw)["contract"]["output"]
    assert (asked["against"], asked["of"], asked["unit"]) == (75.0, "demand", "MW")
    assert asked["met"]["probability"] > full["met"]["probability"]


def test_it_starts_from_the_blocks_states_now():
    """A transformer down now takes 87.8 h more on average: more years fall short than from new."""
    kw = {"t_simulation": YEAR, "n_simulations": 2000}
    now = ra.analyze_availability(_plant(), state={"tx": {"down": True, "since": 0.0}}, **kw)["contract"]["output"]
    new = ra.analyze_availability(_plant(), **kw)["contract"]["output"]
    assert now["met"]["probability"] < new["met"]["probability"] - 0.1


def test_a_diagram_with_no_limit_says_to_set_a_demand():
    """A second path with no capacity can carry anything: there's no full output to take a share of."""
    g = _plant(pump_only=True)
    other = copy.deepcopy(next(n for n in g["nodes"] if n["id"] == "tx"))
    other["id"], other["data"]["label"] = "tx2", "Spare"
    del other["data"]["capacity"]
    g["nodes"].append(other)
    g["edges"] += [{"id": "x", "source": "in", "target": "tx2"}, {"id": "y", "source": "tx2", "target": "out"}]
    kw = {"t_simulation": YEAR, "n_simulations": 200}
    out = ra.analyze_availability(g, **kw)["contract"]["output"]
    assert set(out) == {"note"} and "set a demand" in out["note"]
    g["production"] = {"demand": 100}
    assert "met" in ra.analyze_availability(g, **kw)["contract"]["output"]


def test_a_slow_diagram_counts_its_output_on_fewer_periods(monkeypatch):
    """Playing the periods again stops at its time: the hours keep all of theirs."""
    monkeypatch.setattr(rbd_downtime_risk, "OUTPUT_TIME_BUDGET", 1e-6)
    c = ra.analyze_availability(_plant(), t_simulation=YEAR, n_simulations=1000)["contract"]
    assert c["n_simulations"] == 1000 and c["output"]["n_simulations"] == 50
