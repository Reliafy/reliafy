"""The next mission of a repairable asset, from its parts as they are: phases on repairable diagrams
(no repairs during the mission), two-clock blocks whose starts per hour change by phase, ages in each
part's own measure, and which single renewal helps most. Check values by hand and exact enumeration;
RePyability agrees where it computes them."""

import math

import pytest
import surpyval as surv

from backend.services import rbd_phases as rp
from backend.tests.test_rbd_usage_phases import expo, graph, node, survey_aircraft, weib

AIR_TODAY = {"E1": {"age": 1850}, "E2": {"age": 400}, "G1": {"age": 3100}, "G2": {"age": 3100},
             "G3": {"age": 3100}, "B1": {"age": 220}, "B2": {"age": 60}}

EQ = surv.WeibullEquivalence.from_params([9000, 1.5, 20], clocks=("hours", "starts"))


def resolve(model_id):
    return {"model": EQ} if model_id == "tc" else None


def two_clock(rate):
    return {"kind": "two_clock", "source": "saved", "modelId": "tc", "usage_rate": rate}


def ps2(peak_rate, shoulder_rate, repairable=False, phase_rates=True):
    """Duplex pumps on hours + 20 x starts (Weibull 9,000, 1.5) behind a controller (mean 20,000 h):
    Peak 336 h needs both, Shoulder 1,824 h either."""
    nodes = [node("C", expo(20000)), node("A", two_clock(0.1)), node("B", two_clock(0.1)),
             {"id": "v", "type": "knode", "data": {"label": "Pumps", "n": 1}}]
    if repairable:
        for n in nodes:
            if n["type"] == "component":
                n["data"]["repair"] = expo(10)
    peak = {"name": "Peak", "duration": 336, "votes": {"v": 2}}
    shoulder = {"name": "Shoulder", "duration": 1824}
    if phase_rates:
        peak["usage_rates"] = {"A": peak_rate, "B": peak_rate}
        shoulder["usage_rates"] = {"A": shoulder_rate, "B": shoulder_rate}
    g = graph(nodes, [("input", "C"), ("C", "A"), ("C", "B"), ("A", "v"), ("B", "v"), ("v", "output")],
              [peak, shoulder])
    g["repairable"] = repairable
    return g


def hand_ps2(r1, r2):
    u1, u2 = 336 * (1 + 20 * r1), 1824 * (1 + 20 * r2)
    s1, s2 = math.exp(-(u1 / 9000) ** 1.5), math.exp(-((u1 + u2) / 9000) ** 1.5)
    return (s1 * s1 - (s1 - s2) ** 2) * math.exp(-2160 / 20000)


@pytest.mark.parametrize("peak, shoulder, expected", [
    (6 / 24, 2 / 24, 0.59178),   # 6 starts a day in the peak, 2 after
    (8 / 24, 2 / 24, 0.52680),   # a busier peak
    (0, 0, 0.87511),             # hours only
])
def test_starts_per_hour_by_phase_on_the_combined_clock(peak, shoulder, expected):
    out = rp.analyze_phases(ps2(peak, shoulder), resolve_model=resolve)
    assert out["reliability"] == pytest.approx(expected, abs=5e-6)
    assert out["reliability"] == pytest.approx(hand_ps2(peak, shoulder), rel=1e-10)


def test_one_average_rate_is_a_different_answer():
    avg = (6 / 24 * 336 + 2 / 24 * 1824) / 2160
    out = rp.analyze_phases(ps2(avg, avg), resolve_model=resolve)
    assert out["reliability"] == pytest.approx(0.64737, abs=5e-6)


def test_a_repairable_diagrams_next_mission_has_no_repairs():
    out = rp.analyze_phases(ps2(6 / 24, 2 / 24, repairable=True), resolve_model=resolve)
    assert out["reliability"] == pytest.approx(hand_ps2(6 / 24, 2 / 24), rel=1e-10)
    assert out["notes"][0] == rp.REPAIRABLE_NOTE


def test_a_repairable_process_block_is_refused_in_a_mission():
    g = ps2(0, 0, repairable=True, phase_rates=False)
    g["nodes"].append(node("X", {"kind": "repairable", "form": "crow_amsaa", "params": []}))
    with pytest.raises(rp.AnalysisError, match="no single life to its next failure"):
        rp.analyze_phases(g, resolve_model=resolve)


def test_phases_can_be_set_on_a_repairable_diagram():
    g = {"repairable": True, "nodes": [], "edges": []}
    assert rp.apply_set(g, {"phases": [{"name": "Run", "duration": 24}]})
    assert g["phases"][0]["name"] == "Run"


def test_usage_rate_by_phase_only_for_two_clock_blocks():
    g = ps2(0.25, 0.1)
    g["phases"][0]["usage_rates"]["C"] = 1
    with pytest.raises(rp.AnalysisError, match="two clocks"):
        rp.analyze_phases(g, resolve_model=resolve)


def genset(run, starts):
    """A start (98%, one-shot) and a starter (Weibull 1,500 starts, 2.5) in a Start phase; engine
    (Weibull 6,000 h, 1.6), alternator (20,000 h, 1.2) and fuel pump (mean 8,000 h) through the run."""
    nodes = [node("start", {"kind": "per_demand", "reliability": 0.98}), node("starter", weib(1500, 2.5, "Starts")),
             node("engine", weib(6000, 1.6)), node("alt", weib(20000, 1.2)), node("fuel", expo(8000))]
    chain = ["input", "start", "starter", "engine", "alt", "fuel", "output"]
    phases = [{"name": "Start", "duration": 0, "usage": {"Starts": starts}, "demands": {"start": starts},
               "not_needed": ["engine", "alt", "fuel"]}, {"name": "Run", "duration": run}]
    return graph(nodes, list(zip(chain, chain[1:])), phases)


GENSET_TODAY = {"engine": {"age": 4200}, "alt": {"age": 4200}, "starter": {"age": 900}, "fuel": {"age": 1300}}


def test_generator_set_next_run_from_each_parts_own_age():
    assert rp.analyze_phases(genset(24, 1), current_state=GENSET_TODAY)["reliability"] == \
        pytest.approx(0.97024339, abs=1e-8)
    assert rp.analyze_phases(genset(24, 1))["reliability"] == pytest.approx(0.97661674, abs=1e-8)
    assert rp.analyze_phases(genset(168, 7), current_state=GENSET_TODAY)["reliability"] == \
        pytest.approx(0.80906163, abs=1e-8)


def test_after_a_part_swap_and_which_single_renewal_helps_most():
    today = rp.analyze_phases(survey_aircraft(), current_state=AIR_TODAY)
    assert today["reliability"] == pytest.approx(0.61430908, abs=1e-8)
    got = {r["id"]: r["reliability"] for r in today["renewals"]}
    assert today["renewals"][0]["id"] == "B1"
    assert got["B1"] == pytest.approx(0.80390801, abs=1e-8)
    assert got["E1"] == pytest.approx(0.63768721, abs=1e-8)
    assert got["E2"] == pytest.approx(0.62423501, abs=1e-8)
    assert got["G1"] == pytest.approx(0.62551713, abs=1e-8)
    assert got["B2"] == pytest.approx(0.63210668, abs=1e-8)
    swapped = {k: v for k, v in AIR_TODAY.items() if k not in ("E1", "B1")}
    assert rp.analyze_phases(survey_aircraft(), current_state=swapped)["reliability"] == \
        pytest.approx(0.83450152, abs=1e-8)


def test_a_repairable_diagrams_down_block_is_failed_for_the_mission():
    g = ps2(0, 0, repairable=True, phase_rates=False)
    out = rp.analyze_phases(g, resolve_model=resolve, current_state={"A": {"down": True, "since": 2}})
    assert out["reliability"] == pytest.approx(0.0, abs=1e-12)  # the peak needs both pumps
    assert out["renewals"][0]["reliability"] == pytest.approx(hand_ps2(0.1, 0.1), rel=1e-9)


def test_the_check_has_no_warning_for_a_repairable_diagrams_phases():
    g = ps2(0, 0, repairable=True, phase_rates=False)
    assert rp.validation_warnings(g) == []
