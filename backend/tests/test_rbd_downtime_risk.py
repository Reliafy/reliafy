"""Downtime risk and availability contracts on a repairable RBD (gap 4.6): set under Costs…,
read off the Calculator's simulation, checked against hand calculations."""

import math

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_downtime_risk  # noqa: E402
from backend.services.rbd_analysis import AnalysisError  # noqa: E402
from backend.services.rbd_edit import EditError, apply_ops  # noqa: E402
from backend.tests.test_rbd_costs import _exp, _node, _series  # noqa: E402

LAM = 1e-3  # failures per hour
N = 8000


def _slow_pump():
    """MTTF 1000 h and a repair that takes for ever (MTTR 10^6 h): over a short window the pump
    is down from its first failure to the end."""
    return _node("pump", 200, 0, model=_exp(LAM), repair=_exp(1e-6))


def test_downtime_spread_and_the_chance_above_a_threshold_match_a_hand_calculation():
    """Window 100 h: the downtime is 100 - T when the pump fails at T < 100, else 0. So
    P(downtime > 10 h) = P(T < 90) = 1 - e^(-0.09) = 0.0861, and the 95th percentile d has
    P(T < 100 - d) = 0.05: d = 100 + ln(0.95) / 0.001 = 48.7 h. Lost production at 200/h."""
    g = _series(_slow_pump(), costs={"downtime_rate": 200, "downtime_threshold": 10})
    r = ra.analyze_availability(g, t_simulation=100, n_simulations=N)
    risk = r["downtime_risk"]
    assert risk["n_simulations"] == N and risk["window"] == 100 and risk["level"] == 0.9
    assert risk["above"]["probability"] == pytest.approx(1 - math.exp(-0.09), abs=0.01)
    # The chance of a bad window gets a 90% one-sided upper bound (the app's level rule).
    assert risk["above"]["side"] == "upper" and "lower" not in risk["above"]
    assert risk["above"]["probability"] < risk["above"]["upper"] < risk["above"]["probability"] + 0.02
    assert risk["downtime"]["upper"] == pytest.approx(100 + math.log(0.95) / LAM, abs=4)
    assert risk["downtime"]["median"] == 0 and risk["downtime"]["lower"] == 0
    # No downtime at all: the pump outlasts the window, e^(-0.1) = 0.9048, with a lower bound.
    assert risk["none"]["probability"] == pytest.approx(math.exp(-0.1), abs=0.01)
    assert risk["none"]["side"] == "lower" and risk["none"]["lower"] < risk["none"]["probability"]
    assert risk["none"]["count"] == round(risk["none"]["probability"] * N)
    # Mean downtime: E[(100 - T)+] = 100 - (1 - e^(-0.1)) / 0.001 = 4.837 h.
    assert risk["downtime"]["mean"] == pytest.approx(100 - (1 - math.exp(-0.1)) / LAM, rel=0.08)
    # Its cost is the downtime at 200 an hour, run by run.
    for k in ("mean", "median", "lower", "upper"):
        assert risk["cost"][k] == pytest.approx(200 * risk["downtime"][k], rel=1e-12)
    assert risk["threshold_cost"] == 2000


def test_a_contract_over_the_window_matches_a_hand_calculation():
    """95% over a 100 h period, 1,000 a point short: met when the pump fails after 95 h,
    P = e^(-0.095) = 0.9094; points short are (95 - T)+, E = 95 - (1 - e^(-0.095)) / 0.001 = 4.373,
    so the expected penalty is 4,373 a period."""
    contract = {"target": 95, "penalty_per_point": 1000}
    g = _series(_slow_pump(), costs={"contract": contract})
    r = ra.analyze_availability(g, t_simulation=100, n_simulations=N)
    c = r["contract"]
    assert c["period"] == 100 and c["period_basis"] == "window"
    assert c["met"]["probability"] == pytest.approx(math.exp(-0.095), abs=0.01)
    assert c["met"]["side"] == "lower" and c["met"]["lower"] < c["met"]["probability"]
    hand = (95 - (1 - math.exp(-0.095)) / LAM) * 1000
    assert c["expected_penalty"] == pytest.approx(hand, rel=0.08)
    assert c["expected_payment"] == pytest.approx(-c["expected_penalty"])
    assert "expected_bonus" not in c
    # No downtime cost or threshold: the downtime spread still comes with the simulation (MGR-J14),
    # without a cost or a chance above a threshold.
    assert "cost" not in r["downtime_risk"] and "above" not in r["downtime_risk"]


def test_the_worst_window_in_ten_comes_with_every_simulation():
    """MGR-J14: Run simulation promises percentiles, so a simulated run carries the spread of a
    window's downtime even with no costs set, with its 90th percentile (the worst 1 window in 10).
    Window 300 h: downtime is (300 - T)+, so P90 d has P(T < 300 - d) = 0.10:
    d = 300 + ln(0.9) / 0.001 = 194.6 h."""
    g = _series(_slow_pump())
    r = ra.analyze_availability(g, t_simulation=300, n_simulations=N)
    d = r["downtime_risk"]["downtime"]
    assert d["p90"] == pytest.approx(300 + math.log(0.9) / LAM, abs=6)
    assert d["median"] <= d["p90"] <= d["upper"]
    assert "cost" not in r["downtime_risk"] and "above" not in r["downtime_risk"]


def test_a_contract_period_shorter_than_the_window_is_its_own_run():
    """The same contract on a 1,000 h window: the period (100 h, from new) is simulated on its own,
    so the hand figures are the same."""
    g = _series(_slow_pump(), costs={"contract": {"target": 95, "penalty_per_point": 1000, "period": 100}})
    c = ra.analyze_availability(g, t_simulation=1000, n_simulations=2000)["contract"]
    assert c["period"] == 100 and c["period_basis"] == "set" and c["n_simulations"] == 2000
    assert c["met"]["probability"] == pytest.approx(math.exp(-0.095), abs=0.02)


def test_a_bonus_and_a_cap_follow_repyability_payoff():
    """A cap of 10,000 a period stops a long outage costing more; a bonus pays for points over."""
    g = _series(_slow_pump(), costs={"contract": {"target": 90, "penalty_per_point": 1000,
                                                  "bonus_per_point": 100, "cap": 10000}})
    c = ra.analyze_availability(g, t_simulation=100, n_simulations=2000)["contract"]
    assert c["penalty_upper"] <= 10000 + 1e-9
    # Most periods have no failure (100% up, 10 points over): about 100 * 10 * e^(-0.1).
    assert c["expected_bonus"] == pytest.approx(1000 * math.exp(-0.1), rel=0.06)
    assert c["expected_payment"] == pytest.approx(c["expected_bonus"] - c["expected_penalty"])


def test_no_simulation_no_risk_figures():
    """The free exact run has no simulated windows, so neither figure."""
    g = _series(_slow_pump(), costs={"downtime_rate": 200, "downtime_threshold": 10,
                                     "contract": {"target": 95, "penalty_per_point": 1000}})
    r = ra.analyze_availability(g, t_simulation=100, simulate=False)
    assert "downtime_risk" not in r and "contract" not in r


def test_the_wilson_interval():
    """Wilson score, 90% two-sided: 10 of 100 gives (0.0607, 0.1604):
    z = 1.6449, centre (0.1 + z²/200) / (1 + z²/100) = 0.1105, half 0.0498. One-sided, z = 1.2816:
    centre 0.1065, half 0.0387, so (0.0678, 0.1451)."""
    assert rbd_downtime_risk.wilson(10, 100) == pytest.approx((0.06072, 0.16036), abs=1e-4)
    assert rbd_downtime_risk.wilson(10, 100, one_sided=True) == pytest.approx((0.06778, 0.14514), abs=1e-4)


@pytest.mark.parametrize("costs, words", [
    ({"downtime_threshold": -1}, "downtime threshold"),
    ({"contract": {"target": 120, "penalty_per_point": 1}}, "contracted availability"),
])
def test_terms_it_cant_use(costs, words):
    with pytest.raises(AnalysisError, match=words):
        rbd_downtime_risk.parse({"costs": costs})


def test_set_costs_edits_the_threshold_and_the_contract():
    g = _series(_slow_pump())
    out = apply_ops(g, [{"op": "set", "costs": {"downtime_threshold": 24,
                                                "contract": {"target": 95, "penalty_per_point": 500}}}], "Pump").graph
    assert out["costs"] == {"downtime_threshold": 24.0, "contract": {"target": 95.0, "penalty_per_point": 500.0}}
    out = apply_ops(out, [{"op": "set", "costs": {"contract": {"cap": 9000}}}], "Pump").graph
    assert out["costs"]["contract"]["cap"] == 9000
    out = apply_ops(out, [{"op": "set", "costs": {"contract": {"target": 0}, "downtime_threshold": 0}}], "Pump").graph
    assert "costs" not in out
    with pytest.raises(EditError, match="contracted availability"):
        apply_ops(g, [{"op": "set", "costs": {"contract": {"target": 150, "penalty_per_point": 1}}}], "Pump")


def test_a_target_alone_gives_the_chance_a_month_falls_below_it():
    """FLT-J07: one truck (MTBF 120 h, repair 8 h, both exponential), a 92% guarantee each 720 h
    month, no penalty. Long run 93.75%, but about 27-30% of months fall below 92% (the persona's
    hand simulation, and the normal approximation). Blank penalty: no penalty."""
    from backend.tests.test_rbd_costs import _exp, _node

    truck = _series(_node("t", model=_exp(1 / 120), repair=_exp(1 / 8)),
                    costs={"contract": {"target": 92, "period": 720}})
    c = ra.analyze_availability(truck, t_simulation=720, n_simulations=4000)["contract"]
    assert c["penalty_per_point"] == 0.0 and c["expected_penalty"] == 0.0
    below = 1 - c["met"]["probability"]
    assert 0.2 < below < 0.36


def test_the_periods_are_split_at_the_target_and_add_up():
    """The bars behind the chart: an edge at the target, every period in one bar, and the bars below
    the target hold the share that misses it."""
    truck = _node("truck", 200, 0, model=_exp(1 / 120), repair=_exp(1 / 8))
    r = ra.analyze_availability(_series(truck, costs={"contract": {"target": 92, "period": 720}}), t_simulation=720, n_simulations=N)
    c = r["contract"]
    edges, shares = c["periods"]["edges"], c["periods"]["shares"]
    assert len(edges) == len(shares) + 1 and edges == sorted(edges) and edges[-1] == pytest.approx(1.0)
    assert 0.92 in edges and sum(shares) == pytest.approx(1.0)
    missed = sum(s for s, hi in zip(shares, edges[1:]) if hi <= 0.92 + 1e-12)
    assert missed == pytest.approx(1 - c["met"]["probability"], abs=1e-9)
    # Renewal argument, checked apart: about 27% of 720 h months from new fall below 92%.
    assert missed == pytest.approx(0.269, abs=0.02)


@pytest.mark.parametrize("target", [100.0, 50.0, 0.5])
def test_the_periods_hold_every_target(target):
    import numpy as np
    got = rbd_downtime_risk._periods(np.array([0.4, 0.9, 0.95, 1.0, 1.0]), target / 100)
    assert sum(got["shares"]) == pytest.approx(1.0) and target / 100 in got["edges"]
    below = sum(s for s, hi in zip(got["shares"], got["edges"][1:]) if hi <= target / 100 + 1e-12)
    assert below == pytest.approx({100.0: 0.6, 50.0: 0.2, 0.5: 0.0}[target])


def test_the_chance_a_month_falls_short_is_the_exact_one():
    """One truck failing every 120 h and repaired in 8 h, both at a constant rate, from working. It's down
    more than d = 8% of 720 h when, by 720 - d hours of running, its N repairs add up to more than d: N is
    Poisson(5.52) and N repairs Gamma(N, 8), so the chance is 26.94%. Each diagram draws its own months
    (its block's id seeds them), so several are pooled, and the 90% upper bound covers it in most."""
    from scipy.stats import gamma, poisson

    down, n = 0.08 * 720, range(1, 60)
    exact = sum(poisson.pmf(k, (720 - down) / 120) * gamma.sf(down, k, scale=8) for k in n)
    assert exact == pytest.approx(0.26935, abs=1e-5)
    met = []
    for k in range(12):
        g = _series(_node(f"truck{k}", 200, 0, model=_exp(1 / 120), repair=_exp(1 / 8)),
                    costs={"contract": {"target": 92, "period": 720}})
        met.append(ra.analyze_availability(g, t_simulation=80)["contract"]["met"])
    assert sum(1 - m["probability"] for m in met) / 12 == pytest.approx(exact, abs=0.007)
    assert sum(1 - m["lower"] >= exact for m in met) >= 9
