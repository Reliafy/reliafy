"""Phases measured in their own usage unit (landings, starts): a block whose life is in that unit
wears by what each phase counts, the others by the phase's time. Check values worked out by hand and
by exact enumeration of each block's life over the phases (RePyability agrees to 1e-9)."""

import math

import pytest

from backend.services import rbd_analysis as ra
from backend.services import rbd_phases as rp


def node(i, model, ntype="component", **data):
    return {"id": i, "type": ntype, "data": {"label": i, "model": model, **data}}


def expo(mean, unit="Hours"):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / mean}], "unit": unit}


def weib(a, b, unit="Hours"):
    return {"distribution_id": "weibull", "params": [{"name": "alpha", "value": a}, {"name": "beta", "value": b}],
            "unit": unit}


def graph(nodes, edges, phases, unit="Hours"):
    return {"nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                      *nodes], "edges": [{"source": a, "target": b} for a, b in edges], "unit": unit,
            "phases": phases}


def spray_drone(hours, landings, leg_rate=None):
    """Eight motors (7 of 8, mean 2,000 h), a pump (Weibull 400 h, 1.6) and a flight controller (mean
    5,000 h) on hours; four legs (Weibull 3,000 landings, 2.5) and a latch (2,500 landings, 1.8)."""
    leg = weib(3000, 2.5, "Landings")
    if leg_rate:
        leg = {**leg, "usage_rate": leg_rate}
    nodes = [node(f"M{i}", expo(2000)) for i in range(1, 9)]
    nodes += [{"id": "v", "type": "knode", "data": {"label": "7 of 8", "n": 7}}, node("pump", weib(400, 1.6)),
              node("fc", expo(5000))]
    nodes += [node(f"L{i}", leg) for i in range(1, 5)] + [node("latch", weib(2500, 1.8, "Landings"))]
    edges = [("input", f"M{i}") for i in range(1, 9)] + [(f"M{i}", "v") for i in range(1, 9)]
    chain = ["v", "pump", "fc", "L1", "L2", "L3", "L4", "latch", "output"]
    edges += list(zip(chain, chain[1:]))
    phases = [{"name": "Spraying", "duration": hours, "not_needed": [f"L{i}" for i in range(1, 5)]},
              {"name": "Landings", "duration": 0, "usage": {"Landings": landings},
               "not_needed": [f"M{i}" for i in range(1, 9)] + ["pump", "fc"]}]
    return graph(nodes, edges, phases)


DRONE_TODAY = {"pump": {"age": 310}, "L1": {"age": 2100}, "L2": {"age": 2100}, "L3": {"age": 2100},
               "L4": {"age": 450}, "latch": {"age": 1800}}


@pytest.mark.parametrize("hours, landings, state, expected", [
    (10, 50, None, 0.99358614),           # a day from new
    (50, 250, None, 0.91819605),          # a week from new
    (10, 50, DRONE_TODAY, 0.86720963),    # the next day from each part's age (legs in landings)
    (50, 250, DRONE_TODAY, 0.46379212),   # the next week from today
])
def test_spray_drone_hours_then_landings(hours, landings, state, expected):
    out = rp.analyze_phases(spray_drone(hours, landings), current_state=state)
    assert out["reliability"] == pytest.approx(expected, abs=1e-8)
    assert out["method"] == "exact"


def test_landings_are_never_read_as_hours():
    out = rp.analyze_phases(spray_drone(10, 50))
    assert out["reliability"] != pytest.approx(0.91993066, abs=1e-3)  # every block aged 60 "hours"
    assert any("landings" in n for n in out["notes"])
    landing_row = out["phases"][1]
    assert landing_row["usage"] == {"Landings": 50.0}
    assert (landing_row["start"], landing_row["end"]) == (10.0, 10.0)


def test_a_counted_block_ignores_its_usage_rate_in_the_mission():
    assert rp.analyze_phases(spray_drone(10, 50, leg_rate=5))["reliability"] == pytest.approx(0.99358614, abs=1e-8)


def test_two_ways_to_wear_out_as_two_blocks():
    """Gear actuator: fatigue by landings (Weibull 800, 2) and seal leaks by hours (mean 2,000 h):
    e^-((l/800)^2 + h/2000)."""
    nodes = [node("fatigue", weib(800, 2, "Landings")), node("seal", expo(2000))]
    edges = [("input", "fatigue"), ("fatigue", "seal"), ("seal", "output")]
    for h, l, expected in [(45, 60, 0.97226683), (300, 400, 0.67032005)]:
        phases = [{"name": "Flying", "duration": h}, {"name": "Landings", "duration": 0, "usage": {"Landings": l}}]
        out = rp.analyze_phases(graph(nodes, edges, phases))
        assert out["reliability"] == pytest.approx(expected, abs=1e-8)
        assert out["reliability"] == pytest.approx(math.exp(-(l / 800) ** 2 - h / 2000), rel=1e-12)


AIR = [("Take-off", 0.2, 0, 2, True, False), ("Ferry out", 6.0, 0, 1, True, False),
       ("Arrival landing", 0.0, 1, 0, False, True), ("Survey flying", 120.0, 0, 2, True, False),
       ("Survey landings", 0.0, 40, 0, False, True), ("Ferry back", 6.0, 0, 1, True, False),
       ("Home landing", 0.0, 1, 0, False, True)]


def survey_aircraft(gear_demand=None):
    nodes = [node("E1", weib(3000, 1.4)), node("E2", weib(3000, 1.4)),
             {"id": "ve", "type": "knode", "data": {"label": "Engines", "n": 2}}, node("AV", expo(2500))]
    nodes += [node(g, weib(4000, 2.5, "Landings")) for g in ("G1", "G2", "G3")]
    nodes += [node(b, weib(300, 3.0, "Landings")) for b in ("B1", "B2")]
    chain = ["ve", "AV", "G1", "G2", "G3", "B1", "B2"]
    if gear_demand:
        nodes.append(node("ext", {"kind": "per_demand", "reliability": gear_demand}))
        chain.append("ext")
    chain.append("output")
    edges = [("input", "E1"), ("input", "E2"), ("E1", "ve"), ("E2", "ve")] + list(zip(chain, chain[1:]))
    phases = []
    for name, h, l, eng, av, gear in AIR:
        nn = ([] if eng else ["E1", "E2"]) + ([] if av else ["AV"])
        if not gear:
            nn += ["G1", "G2", "G3", "B1", "B2"] + (["ext"] if gear_demand else [])
        p = {"name": name, "duration": h, "not_needed": nn, "votes": {"ve": eng} if eng else {}}
        if l:
            p["usage"] = {"Landings": l}
            if gear_demand:
                p["demands"] = {"ext": l}  # the gear lowered at each landing
        phases.append(p)
    return graph(nodes, edges, phases)


AIR_TODAY = {"E1": {"age": 1850}, "E2": {"age": 400}, "G1": {"age": 3100}, "G2": {"age": 3100},
             "G3": {"age": 3100}, "B1": {"age": 220}, "B2": {"age": 60}}


def test_survey_aircraft_seven_phases_alternating_hours_and_landings():
    assert rp.analyze_phases(survey_aircraft())["reliability"] == pytest.approx(0.92118781, abs=1e-8)


def test_survey_aircraft_with_gear_demands_from_new_and_from_today():
    assert rp.analyze_phases(survey_aircraft(0.9998))["reliability"] == pytest.approx(0.91348148, abs=1e-8)
    today = rp.analyze_phases(survey_aircraft(0.9998), current_state=AIR_TODAY)
    assert today["reliability"] == pytest.approx(0.60916998, abs=1e-8)


def test_check_lets_a_counting_mission_through_and_the_calculator_says_what_it_needs():
    g = spray_drone(10, 50)
    out = ra.validate_graph(g)
    assert out["can_calculate"] and not out["errors"]
    assert any("count landings by phase" in w for w in out["warnings"])
    g.pop("phases")
    assert not ra.validate_graph(g)["can_calculate"]
    with pytest.raises(ra.AnalysisError, match="usage rate"):
        ra.analyze(spray_drone(10, 50))


@pytest.mark.parametrize("usage, words", [
    ({"Hours": 3}, "is a time"),
    ({"Landings": -1}, "at least 0"),
    ({"": 2}, "give each usage amount a unit"),
])
def test_phase_usage_is_checked(usage, words):
    with pytest.raises(rp.PhaseError, match=words):
        rp.parse_phases([{"name": "x", "duration": 0, "usage": usage}])


def generator_set(starts, hours, start_how=None):
    """Generator set G-3 (planning SYS-MIS-12): engine Weibull 6,000 h, 1.6; alternator Weibull
    20,000 h, 1.2; fuel pump mean 8,000 h; starter Weibull 1,500 starts, 2.5; and the start itself,
    98% a start, called on once per start the phase counts (planning #1000)."""
    start = {"kind": "per_demand", "reliability": 0.98, **(start_how or {"demands_per": "Starts"})}
    nodes = [node("engine", weib(6000, 1.6)), node("alt", weib(20000, 1.2)), node("pump", expo(8000)),
             node("starter", weib(1500, 2.5, "Starts")), node("start", start)]
    chain = ["input", "start", "starter", "engine", "alt", "pump", "output"]
    return graph(nodes, list(zip(chain, chain[1:])), [{"name": "Run", "duration": hours, "usage": {"Starts": starts}}])


G3_TODAY = {"engine": {"age": 4200}, "alt": {"age": 4200}, "pump": {"age": 1300}, "starter": {"age": 900}}


@pytest.mark.parametrize("starts, hours, state, expected", [
    (1, 24, G3_TODAY, 0.97024),   # the next run from each part's age (SYS-MIS-12)
    (1, 24, None, 0.97662),       # all new
    (7, 168, G3_TODAY, 0.80906),  # a week from today
])
def test_one_shot_once_per_start_takes_the_phase_count(starts, hours, state, expected):
    out = rp.analyze_phases(generator_set(starts, hours), current_state=state)
    assert out["reliability"] == pytest.approx(expected, abs=5e-5)
    assert any("once per start" in n for n in out["notes"])


def test_hand_check_of_the_generator_run():
    def cond(a, b, age, use):
        return math.exp((age / a) ** b - ((age + use) / a) ** b)
    hand = 0.98 * cond(6000, 1.6, 4200, 24) * cond(20000, 1.2, 4200, 24) * math.exp(-24 / 8000) \
        * cond(1500, 2.5, 900, 1)
    out = rp.analyze_phases(generator_set(1, 24), current_state=G3_TODAY)
    assert out["reliability"] == pytest.approx(hand, abs=1e-9)


def test_a_phase_s_own_demands_come_before_its_count():
    g = generator_set(7, 168)
    g["phases"][0]["demands"] = {"start": 1}
    week_one_start = rp.analyze_phases(g, current_state=G3_TODAY)["reliability"]
    assert week_one_start == pytest.approx(0.80906 / 0.98 ** 6, abs=5e-5)


def test_once_per_start_is_once_where_nothing_counts_starts():
    g = generator_set(1, 24)
    g["phases"][0].pop("usage")
    g["nodes"] = [n for n in g["nodes"] if n["id"] != "starter"]
    g["edges"] = [e for e in g["edges"] if "starter" not in (e["source"], e["target"])] + [
        {"source": "start", "target": "engine"}]
    out = rp.analyze_phases(g)
    assert out["reliability"] == pytest.approx(0.98 * math.exp(-(24 / 6000) ** 1.6 - (24 / 20000) ** 1.2 - 24 / 8000),
                                               abs=1e-9)


def test_once_per_measure_is_kept_and_checked():
    from backend.services import rbd_one_shot as os_

    kept = os_.normalise({"kind": "per_demand", "reliability": 0.98, "demands_per": "landings"}, "Start")
    assert kept["demands_per"] == "landings" and "once per landing" in os_.words(kept)
    with pytest.raises(os_.OneShotError, match="rate through time"):
        os_.normalise({"kind": "per_demand", "reliability": 0.98, "demands_per": "Hours"}, "Start")
    with pytest.raises(os_.OneShotError, match="not both"):
        os_.normalise({"kind": "per_demand", "reliability": 0.98, "demands_per": "Starts", "demand_rate": 2}, "Start")


def test_a_one_shot_called_once_per_landing_gives_each_phase_a_landings_box():
    from backend.services import rbd_missions

    g = graph([node("brake", {"kind": "per_demand", "reliability": 0.999, "demands_per": "Landings"}),
               node("eng", expo(3000))], [("input", "brake"), ("brake", "eng"), ("eng", "output")], [])
    assert rbd_missions.counted_measures(g) == ["Landings"]
