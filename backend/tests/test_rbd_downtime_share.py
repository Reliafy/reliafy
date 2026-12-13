"""Shares of system downtime on a repairable RBD (#1137).

The simulated "share of downtime" was each block's share of the blocks' own downtime, so a
series controller showed about 1% while it causes about a fifth of the system's downtime. And a
block of n identical units repeated one unit's exact share per unit (8.25% for each of three
pumps, adding to more than 100%). Exponential lives and repairs, so every figure is by hand.
"""

import pytest

from backend.services import rbd_analysis as ra


def _block(node_id, label, mtbf, mttr, ntype="component", n=None):
    data = {
        "label": label,
        "model": {"source": "params", "distribution_id": "exponential", "distribution": "Exponential",
                  "params": [{"name": "failure_rate", "value": 1.0 / mtbf}]},
        "repair": {"source": "params", "distribution_id": "exponential",
                   "params": [{"name": "failure_rate", "value": 1.0 / mttr}]},
    }
    if n is not None:
        data["n"] = n
    return {"id": node_id, "type": ntype, "data": data}


def _io():
    return [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}}]


def _edge(a, b):
    return {"id": f"{a}-{b}", "source": a, "target": b}


def test_simulated_share_is_of_the_system_downtime():
    # Controller (MTBF 20,000 h, MTTR 12 h) in series with two pumps in parallel (800 h, 40 h).
    # By hand: qc = 12/20012 = 5.9964e-4, qp = 40/840 = 0.047619, qp² = 2.26757e-3.
    # System unavailability Q = 1 − (1 − qc)(1 − qp²) = 2.86585e-3.
    # Controller's share of the system's downtime (Fussell–Vesely) = qc(1 − qp²)/Q ... exactly
    # (A(ctrl working) − A)/Q = (1 − qp²)·qc/Q = 0.20876; each pump's = qp²(1 − qc)/Q = 0.79076.
    # The blocks' own downtime puts the controller at qc/(qc + 2qp) = 0.0063 instead.
    graph = {
        "unit": "hours", "repairable": True,
        "nodes": _io() + [_block("ctrl", "Controller", 20000, 12),
                          _block("pa", "Pump A", 800, 40), _block("pb", "Pump B", 800, 40)],
        "edges": [_edge("input", "ctrl"), _edge("ctrl", "pa"), _edge("ctrl", "pb"),
                  _edge("pa", "output"), _edge("pb", "output")],
    }
    qc, qp = 12 / 20012, 40 / 840
    q_sys = 1 - (1 - qc) * (1 - qp ** 2)
    ctrl_fv = (1 - qp ** 2) * qc / q_sys
    pump_fv = qp ** 2 * (1 - qc) / q_sys
    res = ra.analyze_availability(graph, t_simulation=20000)
    assert res["steady_state_availability"] == pytest.approx(1 - q_sys, rel=1e-9)
    assert res["importance"]["ctrl"]["unavailability_criticality"] == pytest.approx(ctrl_fv, rel=1e-6)
    rows = {r["id"]: r for r in res["per_node"]}
    # The simulation agrees with the hand figure to its noise (about 0.21 and 0.79, not 0.006).
    assert rows["ctrl"]["share"] == pytest.approx(ctrl_fv, abs=0.05)
    assert rows["pa"]["share"] == pytest.approx(pump_fv, abs=0.05)
    assert rows["pb"]["share"] == pytest.approx(pump_fv, abs=0.05)
    # The blocks' own downtime is kept, under its own name.
    assert rows["ctrl"]["own_share"] == pytest.approx(qc / (qc + 2 * qp), abs=0.003)
    assert sum(r["own_share"] for r in rows.values()) == pytest.approx(1.0, abs=1e-9)
    assert res["per_node"][0]["id"] in ("pa", "pb")


def test_count_block_share_is_given_once_for_the_block():
    # Three pumps (1 of 3, MTBF 800 h, MTTR 40 h) then two controllers in series (20,000 h, 12 h),
    # each as a count block. By hand: q = 40/840 = 0.0476190, Ac = 20000/20012 = 0.99940036,
    # A = (1 − q³)·Ac² = 0.9986932, Q = 1 − A = 1.30677e-3.
    # Pumps' share = (A(pumps working) − A)/Q = q³·Ac²/Q = 0.082532 (8.25%), once, not per pump.
    # Controllers' share = (1 − q³)(1 − Ac²)/Q = 0.917369 (one unit's alone is 0.4585).
    graph = {
        "unit": "hours", "repairable": True,
        "nodes": _io() + [_block("pumps", "Pump", 800, 40, "parallel", 3),
                          _block("ctrl", "Controller", 20000, 12, "series", 2)],
        "edges": [_edge("input", "pumps"), _edge("pumps", "ctrl"), _edge("ctrl", "output")],
    }
    q, ac = 40 / 840, 20000 / 20012
    a = (1 - q ** 3) * ac ** 2
    big_q = 1 - a
    res = ra.analyze_availability(graph, simulate=False)
    assert res["steady_state_availability"] == pytest.approx(a, rel=1e-9)
    imp = res["importance"]
    pumps = imp["pumps/1"]["block"]
    assert pumps == {"id": "pumps", "label": "Pump", "units": 3,
                     "unavailability_criticality": pytest.approx(q ** 3 * ac ** 2 / big_q, rel=1e-6)}
    assert pumps["unavailability_criticality"] == pytest.approx(0.082532, abs=1e-6)
    ctrl = imp["ctrl/2"]["block"]
    assert ctrl["unavailability_criticality"] == pytest.approx((1 - q ** 3) * (1 - ac ** 2) / big_q, rel=1e-6)
    assert ctrl["unavailability_criticality"] == pytest.approx(0.917369, abs=1e-6)
    # The two blocks' shares add to about 100% (the overlap is both down at once).
    assert pumps["unavailability_criticality"] + ctrl["unavailability_criticality"] == pytest.approx(1.0, abs=1e-3)
