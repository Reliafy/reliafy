"""A block's chance of starting on demand in a repairable diagram, outside a standby group.

The chance counts once, at the start of the window: every window figure is the weighted sum of the
figure from each start state (a block that failed to start is down from 0, in repair). Each number
is checked against one worked out here independently: our own Markov chain of two generator sets
(scipy ``expm``), or the product of conditional Weibull survivals. The case is two sets, either
enough, each MTBF 1,000 h and repairs mean 12 h; the mains fail now, set B is 6 h into a repair and
set A must start (98%): over 72 h, power throughout 0.98 x 0.98705 = 0.96731, power 99.726% of the
time.
"""

import math

import numpy as np
import pytest
from scipy.linalg import expm

from backend.mcp_server import _exact_summary
from backend.services import rbd_analysis as ra
from backend.services import rbd_edit, rbd_export, rbd_start_chance
from backend.tests.test_rbd_costs import _node, _series, _w
from backend.tests.test_rbd_export import WHEN, _run
from backend.tests.test_rbd_no_stoppage import _mean, _own_chain, _pair, _weibull_sf

LAM, MU, T = 1e-3, 1 / 12, 72.0
B_IN_REPAIR = {"b": {"down": True, "since": 6}}


def _gens(chance=0.98):
    graph = _pair()
    graph["nodes"][2]["data"]["start_chance"] = chance  # set A
    assert graph["nodes"][2]["id"] == "a"
    return graph


def _chain_q():
    """Both sets' states (A up/down x B up/down), each failing and repaired on its own."""
    states = [(1, 1), (1, 0), (0, 1), (0, 0)]
    q = np.zeros((4, 4))
    for i, (a, b) in enumerate(states):
        for j, (a2, b2) in enumerate(states):
            if (a, b) == (a2, b2) or (a != a2 and b != b2):
                continue
            changed_up = a if a != a2 else b
            q[i, j] = LAM if changed_up else MU
        q[i, i] = -q[i].sum()
    return q


def _own_mission_availability(start):
    """The mean of P(either set up) over 0..T from ``start`` (a distribution over the four states):
    the integral of start·expm(Qs)·up, from the augmented matrix's exponential."""
    q = _chain_q()
    up = np.array([1.0, 1.0, 1.0, 0.0])
    big = np.zeros((5, 5))
    big[:4, :4] = q
    big[:4, 4] = up
    return float(start @ expm(big * T)[:4, 4] / T)


A_STARTS = np.array([0.0, 1.0, 0.0, 0.0])  # A up, B down
A_FAILS = np.array([0.0, 0.0, 0.0, 1.0])  # both down


def test_power_throughout_is_the_start_chance_times_the_chain():
    out = ra.exact_availability(_gens(), horizon=T, state=B_IN_REPAIR)
    ns = out["no_stoppage"]
    mine = 0.98 * _own_chain(LAM, MU, T, np.array([0.0, 1.0, 0.0])) + 0.02 * 0.0
    assert ns["status"] == "ok" and ns["value"] == pytest.approx(mine, rel=1e-9)
    assert ns["value"] == pytest.approx(0.96731, abs=5e-6)
    assert ns["value"] == pytest.approx(0.98705 * 0.98, abs=1e-5)


def test_share_with_power_mixes_the_two_starts():
    out = ra.exact_availability(_gens(), horizon=T, state=B_IN_REPAIR)
    mine = 0.98 * _own_mission_availability(A_STARTS) + 0.02 * _own_mission_availability(A_FAILS)
    assert out["mission_availability"] == pytest.approx(mine, rel=1e-7)
    assert out["mission_availability"] == pytest.approx(0.99726, abs=5e-6)
    # A(0) is the chance A started: B is down.
    assert out["availability_start"] == pytest.approx(0.98, abs=1e-9)


def test_the_result_says_when_the_chance_counts():
    out = ra.exact_availability(_gens(), horizon=T, state=B_IN_REPAIR)
    sc = out["start_chance"]
    assert sc["when"] == "once_at_window_start" and sc["states"] == 2
    assert sc["blocks"] == [{"id": "a", "label": "A", "chance": 0.98, "applies": True, "note": None}]
    assert "once, at the start of the window" in sc["rule"] and "taken to start" in sc["rule"]
    assert _exact_summary(out)["start_chance"] == sc


def test_at_times_rows_carry_the_start():
    at = ra.availability_at_times(_gens(), [0, T], state=B_IN_REPAIR)
    assert at["status"] == "ok" and at["start_chance"]["blocks"][0]["chance"] == 0.98
    assert at["rows"][0]["no_stoppage"] == pytest.approx(0.98)
    assert at["rows"][1]["no_stoppage"] == pytest.approx(0.96731, abs=5e-6)
    assert at["rows"][1]["mission_availability"] == pytest.approx(0.99726, abs=5e-6)


def test_a_block_down_now_is_in_repair_so_its_chance_does_not_apply():
    graph = _gens()
    graph["nodes"][3]["data"]["start_chance"] = 0.5  # B, down at the start
    with_b = ra.exact_availability(graph, horizon=T, state=B_IN_REPAIR)
    assert with_b["no_stoppage"]["value"] == pytest.approx(0.96731, abs=5e-6)
    b = next(r for r in with_b["start_chance"]["blocks"] if r["id"] == "b")
    assert not b["applies"] and "in repair" in b["note"]


def test_long_run_figures_do_not_change():
    plain = ra.analyze_availability(_pair(), simulate=False)
    started = ra.analyze_availability(_gens(), simulate=False)
    assert started["steady_state_availability"] == pytest.approx(plain["steady_state_availability"], rel=1e-12)
    assert started["start_chance"]["blocks"][0]["id"] == "a"


def test_from_new_both_sets_called_on():
    """From new, both sets have a start chance: four start states."""
    graph = _gens(0.9)
    graph["nodes"][3]["data"]["start_chance"] = 0.8
    out = ra.exact_availability(graph, horizon=T)
    p = {(1, 1): 0.72, (1, 0): 0.18, (0, 1): 0.08, (0, 0): 0.02}
    states3 = {(1, 1): [1, 0, 0], (1, 0): [0, 1, 0], (0, 1): [0, 0, 1]}
    mine = sum(w * _own_chain(LAM, MU, T, np.array(states3[s], dtype=float)) for s, w in p.items() if s in states3)
    assert out["start_chance"]["states"] == 4
    assert out["no_stoppage"]["value"] == pytest.approx(mine, rel=1e-9)


def test_a_series_block_multiplies_the_survival():
    graph = _series(_node("gear", model=_w(20000, 2.5), repair=_mean(48)),
                    _node("belt", model=_w(8000, 1.8), repair=_mean(12)))
    graph["nodes"][2]["data"]["start_chance"] = 0.95
    out = ra.exact_availability(graph, horizon=2000)
    hand = 0.95 * _weibull_sf(2000, 20000, 2.5) * _weibull_sf(2000, 8000, 1.8)
    assert out["no_stoppage"]["value"] == pytest.approx(hand, rel=1e-9)


def test_the_simulation_draws_the_start():
    res = ra.analyze_availability(_gens(), t_simulation=T, state=B_IN_REPAIR, n_simulations=4000)
    prec = res["precision"]
    # The exact window mean is mixed; the simulation's own estimate agrees within its interval.
    assert prec["window_availability"] == pytest.approx(0.99726, abs=5e-6)
    assert abs(prec["simulated_window_availability"] - 0.99726) < 4 * prec["standard_error"] + 1e-4
    # From now, about 2% of the histories start with the system down (A failed to start).
    down = res["next_failure"]["down_now"]
    n = res["next_failure"]["n_simulations"]
    assert abs(down - 0.02) < 4 * math.sqrt(0.02 * 0.98 / n)
    assert res["start_chance"]["blocks"][0]["applies"]


def test_simulated_no_outage_matches_the_exact_chance():
    graph = _gens()
    rbd, labels, *_ = ra._build_repairable_rbd(graph, state=B_IN_REPAIR)
    mixed = ra._start_mixed(rbd, graph, B_IN_REPAIR, labels)
    res = mixed.availability(T, mc_samples=6000, method="c", seed=3, state=ra._node_states(B_IN_REPAIR),
                             antithetic=True, control_variate=False, conditional=False)
    assert res.n_simulations == 6000
    no_outage = float(np.mean(np.asarray(res.uptimes) >= T - 1e-9))
    assert abs(no_outage - 0.96731) < 4 * math.sqrt(0.96731 * 0.03269 / 6000)


def test_window_methods_it_does_not_mix_are_refused_with_a_state():
    graph = _gens()
    rbd, labels, *_ = ra._build_repairable_rbd(graph)
    mixed = ra._start_mixed(rbd, graph, None, labels)
    with pytest.raises(NotImplementedError):
        mixed.cost(T, state=ra._node_states(B_IN_REPAIR))
    assert mixed.mean_availability() == pytest.approx(rbd.mean_availability())


def test_bad_values_and_too_many_blocks_are_refused():
    graph = _gens(1.5)
    with pytest.raises(ra.AnalysisError, match="from 0 to 1"):
        ra.exact_availability(graph, horizon=T)
    nodes = [_node(f"p{i}", model=_w(1000, 1.0), repair=_mean(5)) for i in range(rbd_start_chance.MAX_BLOCKS + 1)]
    for n in nodes:
        n["data"]["start_chance"] = 0.99
    with pytest.raises(ra.AnalysisError, match="up to 6"):
        ra.exact_availability(_series(*nodes), horizon=100)


def test_one_hundred_percent_is_no_start_chance():
    assert rbd_start_chance.summary(_gens(1.0)) is None
    plain = ra.exact_availability(_pair(), horizon=T, state=B_IN_REPAIR)
    same = ra.exact_availability(_gens(1.0), horizon=T, state=B_IN_REPAIR)
    assert same["no_stoppage"]["value"] == plain["no_stoppage"]["value"]


def test_rbd_edit_sets_and_clears_it():
    graph = _pair()
    out = rbd_edit.apply_ops(graph, [{"op": "update_node", "id": "a", "start_chance": 0.98}], "Gens")
    assert next(n for n in out.graph["nodes"] if n["id"] == "a")["data"]["start_chance"] == 0.98
    out = rbd_edit.apply_ops(out.graph, [{"op": "update_node", "id": "a", "clear": ["start_chance"]}], "Gens")
    assert "start_chance" not in next(n for n in out.graph["nodes"] if n["id"] == "a")["data"]


def test_download_as_python_reproduces_it(tmp_path):
    graph = _gens()
    graph["t_max"] = T
    code = rbd_export.to_python(graph, "Generators", exported_at=WHEN)
    assert 'START_CHANCE = {"a": 0.98}' in code and "class StartChanceMix" in code
    code = code.replace("STATE = {}", f"STATE = {B_IN_REPAIR!r}").replace("WINDOW = T_SIMULATION", f"WINDOW = {T}")
    results, proc = _run(code, tmp_path, n_sims="40")
    app = ra.exact_availability(graph, horizon=T, state=B_IN_REPAIR)
    assert results["no_stoppage"]["value"] == pytest.approx(app["no_stoppage"]["value"], rel=1e-9)
    assert results["no_stoppage"]["value"] == pytest.approx(0.96731, abs=5e-6)
    # The mean time to the first stoppage mixes the same way (the mean of the mixed survival curve):
    # 98% from our own chain's mean absorption time with B in repair, 2% stopped at once.
    lam, mu = LAM, MU
    q = np.array([[-2 * lam, lam, lam], [mu, -(lam + mu), 0.0], [mu, 0.0, -(lam + mu)]])
    own_mean = float(np.array([0.0, 1.0, 0.0]) @ np.linalg.solve(-q, np.ones(3)))
    assert results["no_stoppage"]["mean_time_to_first_failure"] == pytest.approx(0.98 * own_mean, rel=1e-6)
    assert results["exact"]["mission_availability"] == pytest.approx(app["mission_availability"], rel=1e-7)
    assert "counted once at the start of the window" in proc.stdout


def test_scripts_without_a_start_chance_are_unchanged():
    code = rbd_export.to_python({**_pair(), "t_max": T}, "Generators", exported_at=WHEN)
    assert "START_CHANCE" not in code and "StartChanceMix" not in code


# -- Reliability mode (time to the first system failure) and the failure to start as a failure (#1138) --------

def _own_integral(start, weights):
    """start·∫₀ᵀ expm(Qs) ds·weights, from the augmented matrix's exponential."""
    big = np.zeros((5, 5))
    big[:4, :4] = _chain_q()
    big[:4, 4] = weights
    return float(start @ expm(big * T)[:4, 4])


def _own_mttf_from(start3):
    """The mean time to "both down" from a start over (up, up), (A up, B down), (A down, B up): the
    transient part of the chain, -start·Q_TT⁻¹·1."""
    q = _chain_q()[:3, :3]
    return float(start3 @ np.linalg.solve(-q, np.ones(3)))


def test_reliability_mode_mixes_the_start():
    """Reliability mode, same diagram and window as the availability: 0.98 x 0.98705 = 0.96731 (it
    showed 0.98705, the start chance dropped), and the mean time to the first failure 0.98 x that from
    (A up, B down), a failed start being a failure at 0."""
    from backend.services.rbd_first_failure import first_failure

    out = first_failure(_gens(), current_state=B_IN_REPAIR, at_times=[T])
    assert out["first_failure"]["method"] == "markov"
    mine = 0.98 * _own_chain(LAM, MU, T, np.array([0.0, 1.0, 0.0]))
    assert out["at"]["sf"][0] == pytest.approx(mine, rel=1e-9)
    assert out["at"]["sf"][0] == pytest.approx(0.96731, abs=5e-6)
    assert out["reliability_now"] == pytest.approx(0.98)
    # From (A up, B down), from the chain itself: 42,666.7 h; mixed 41,813.3 h.
    mttf = 0.98 * _own_mttf_from(np.array([0.0, 1.0, 0.0]))
    assert out["mttf"] == pytest.approx(mttf, rel=1e-9)
    assert out["mttf"] == pytest.approx(41813.33, abs=0.01)
    # B10: the mixed curve at 0.9, i.e. the plain curve at 0.9 / 0.98.
    b10 = out["blife"]["b10"]
    assert 0.98 * _own_chain(LAM, MU, b10, np.array([0.0, 1.0, 0.0])) == pytest.approx(0.9, abs=1e-7)
    assert out["start_chance"]["blocks"][0]["applies"]


def test_reliability_mode_in_series_takes_the_start_as_a_one_shot():
    """One Weibull pump (α 1,000 h, β 2) that starts 90% of the time: R(t) = 0.9·exp(-(t/1000)²);
    MTTF 0.9 x 1000·Γ(1.5) = 797.60 h; B10 = 0 (10% already fail at the start); B50 where
    exp(-(t/1000)²) = 0.5/0.9: 1000·√ln 1.8 = 766.67 h; R ≥ 85% until 1000·√ln(0.9/0.85) = 239.08 h."""
    from backend.services.rbd_first_failure import first_failure

    graph = _series(_node("p", model=_w(1000, 2), repair=_mean(10), start_chance=0.9))
    out = first_failure(graph, at_times=[0.0, 500.0], target_reliability=0.85)
    assert out["first_failure"]["method"] == "series"
    assert out["at"]["sf"] == pytest.approx([0.9, 0.9 * math.exp(-0.25)], rel=1e-9)
    assert out["mttf"] == pytest.approx(0.9 * 1000 * math.gamma(1.5), rel=1e-6)
    assert out["blife"]["b10"] == 0.0
    assert out["blife"]["b50"] == pytest.approx(1000 * math.sqrt(math.log(1.8)), rel=1e-6)
    assert out["design_life"]["time"] == pytest.approx(1000 * math.sqrt(math.log(0.9 / 0.85)), rel=1e-6)
    assert out["start_chance"]["blocks"][0]["chance"] == 0.9
    # Without the chance, the plain non-repairable answer.
    del graph["nodes"][2]["data"]["start_chance"]
    plain = first_failure(graph, at_times=[500.0])
    assert plain["at"]["sf"] == pytest.approx([math.exp(-0.25)], rel=1e-9)
    assert "start_chance" not in plain


def test_a_failed_start_that_stops_the_system_is_a_system_failure():
    """Expected failures over 72 h: 0.98 x E[entries into both down | A up, B down] + 0.02 x (1 + E[…|
    both down]) = 0.03310 (it showed 0.01310, below the 3.27% chance of a stoppage). A's own failures
    gain its 2% chance of failing to start."""
    into_both_down = np.array([0.0, LAM, LAM, 0.0])  # (A up, B down) and (A down, B up) each fail at λ
    mine = (0.98 * _own_integral(A_STARTS, into_both_down)
            + 0.02 * (1.0 + _own_integral(A_FAILS, into_both_down)))
    out = ra.exact_availability(_gens(), horizon=T, state=B_IN_REPAIR)
    assert out["expected_failures"] == pytest.approx(mine, rel=1e-6)
    assert out["expected_failures"] == pytest.approx(0.03310, abs=5e-5)
    assert out["expected_failures"] >= 1.0 - out["no_stoppage"]["value"]
    plain = ra.exact_availability(_pair(), horizon=T, state=B_IN_REPAIR)
    a = {r["id"]: r for r in out["per_node"]}["a"]
    a_plain = {r["id"]: r for r in plain["per_node"]}["a"]
    assert a["failures"] > a_plain["failures"]
    at = ra.availability_at_times(_gens(), [0, T], state=B_IN_REPAIR)
    assert at["rows"][0]["expected_failures"] == pytest.approx(0.02)
    assert at["rows"][1]["expected_failures"] == pytest.approx(mine, rel=1e-6)


def test_a_failed_start_when_the_system_stays_up_is_no_system_failure():
    """From new, A may not start but B runs: no stoppage at the start, so only A's own count rises."""
    with_chance = ra.exact_availability(_gens(), horizon=T)
    plain = ra.exact_availability(_pair(), horizon=T)
    # Both start states keep the system up at 0; the failed one runs on B alone (A in repair).
    into_both_down = np.array([0.0, LAM, LAM, 0.0])
    mine = (0.98 * _own_integral(np.array([1.0, 0.0, 0.0, 0.0]), into_both_down)
            + 0.02 * _own_integral(np.array([0.0, 0.0, 1.0, 0.0]), into_both_down))
    assert with_chance["expected_failures"] == pytest.approx(mine, rel=1e-6)
    assert with_chance["expected_failures"] > plain["expected_failures"]  # B alone for a while
