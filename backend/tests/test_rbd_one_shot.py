"""One-shot (per-demand) blocks: a chance per demand, in the Calculator, phased missions, the fault
tree and Download as Python, with a per-demand fit's one-sided bound carried into the system.

Check values are worked out by hand (closed forms in the comments) and agree with RePyability's
own fixed-probability blocks."""

import math
import subprocess
import sys
from types import SimpleNamespace

import pytest

from backend import fitting
from backend.services import rbd_analysis as ra
from backend.services import rbd_export, rbd_fault_tree, rbd_graph, rbd_one_shot
from backend.services import rbd_phases as rp


def shot(r, **kw):
    return {"kind": "per_demand", "reliability": r, **kw}


def expo(mean):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / mean}]}


def weib(alpha, beta):
    return {"distribution_id": "weibull", "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]}


def node(nid, model, ntype="component"):
    return {"id": nid, "type": ntype, "data": {"label": nid, "model": model}}


def graph(nodes, edges, unit="Hours", phases=None):
    g = {"nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                   *nodes],
         "edges": [{"source": a, "target": b} for a, b in edges], "unit": unit}
    if phases:
        g["phases"] = phases
    return g


def series(models, unit="Hours"):
    ids = [f"c{i}" for i in range(len(models))]
    chain = ["input", *ids, "output"]
    return graph([node(i, m) for i, m in zip(ids, models)], list(zip(chain, chain[1:])), unit)


# -- the Calculator ------------------------------------------------------------------------------

def test_relay_demanded_through_the_day_with_a_pump():
    """A relay at 99.95% per operation, 40 a day, with a Weibull pump: 0.9995^(40 t/24) e^-(t/8000)^1.5."""
    g = series([shot(0.9995, demand_rate=40, demand_rate_unit="Days"), weib(8000, 1.5)])
    out = ra.analyze(g, at_times=[24, 168])
    day, week = out["at"]["sf"]
    assert day == pytest.approx(0.98003272, abs=1e-8)
    assert week == pytest.approx(0.86668629, abs=1e-8)
    assert week == pytest.approx(0.9995 ** 280 * math.exp(-(168 / 8000) ** 1.5), rel=1e-12)


def test_relay_alone_is_r_to_the_n_not_a_rate():
    out = ra.analyze(series([shot(0.9995, demands=280)]), at_times=[168])
    assert out["at"]["sf"][0] == pytest.approx(0.8693278, abs=1e-7)
    assert 1 - out["at"]["sf"][0] == pytest.approx(0.1306722, abs=1e-7)  # at least one miss in a week


def test_squib_ageing_in_store():
    """Fixed 99.8% in series with a Weibull on storage years (scale 30, shape 2.5)."""
    out = ra.analyze(series([shot(0.998), weib(30, 2.5)], "Years"), at_times=[6, 12, 20], target_reliability=0.99)
    assert out["at"]["sf"] == pytest.approx([0.98030597, 0.90195118, 0.69427345], abs=1e-8)
    assert out["design_life"]["time"] == pytest.approx(4.35916827, abs=1e-6)


def test_a_target_above_the_one_shot_chance_is_said_not_solved():
    out = ra.analyze(series([shot(0.98), weib(30, 2.5)], "Years"), target_reliability=0.99)
    assert out["design_life"]["time"] is None
    assert "already below 99%" in out["design_life"]["message"]


def test_no_mean_life_when_the_system_can_work_for_ever():
    out = ra.analyze(series([shot(0.98)], "Years"))
    assert out["mttf"] is None
    assert ra.ONE_SHOT_MTTF_NOTE in out["warnings"]
    assert out["any_time"] is True  # one chance, whatever the running time
    # In series with a life it is the life's mean times the chance.
    out = ra.analyze(series([shot(0.98), weib(30, 2.5)], "Years"))
    assert out["mttf"] == pytest.approx(0.98 * 30 * math.gamma(1 + 1 / 2.5), rel=1e-3)
    assert "any_time" not in out


def test_per_demand_fit_bound_carried_into_the_system():
    """400 firings, 2 failures: point 99.5%, 90% one-sided lower 98.675%; a pair (either) with 0.5 h of
    electronics (MTBF 2,000 h): point 0.999725, lower 0.999574."""
    res = fitting.result_per_demand(400, 2)
    saved = SimpleNamespace(id="m1", name="Squib lot", kind="per_demand", results=res)
    model = rbd_graph.normalize_model({"saved_model_id": "m1"}, "Squib", lambda _id: saved)
    assert model["reliability"] == pytest.approx(0.995)
    assert model["bound"]["reliability_lower"] == pytest.approx(0.98674936, abs=1e-8)
    g = graph([node("sq1", model), node("sq2", model), node("el", expo(2000))],
              [("input", "sq1"), ("input", "sq2"), ("sq1", "el"), ("sq2", "el"), ("el", "output")])
    out = ra.analyze(g, at_times=[0.5])
    assert out["at"]["sf"][0] == pytest.approx(0.99972504, abs=1e-8)
    bound = out["one_shot_bound"]
    assert bound["at"]["sf_lower"][0] == pytest.approx(0.9995745, abs=1e-7)
    assert bound["level"] == 0.9 and bound["sided"] == "lower"
    assert "one-sided" in bound["note"]
    one = ra.analyze(series([model, expo(2000)]), at_times=[0.5])
    assert one["at"]["sf"][0] == pytest.approx(0.995 * math.exp(-0.5 / 2000), abs=1e-9)
    assert one["one_shot_bound"]["at"]["sf_lower"][0] == pytest.approx(0.98674936 * math.exp(-0.5 / 2000), abs=1e-7)


def test_typed_one_shot_has_no_bound():
    assert "one_shot_bound" not in ra.analyze(series([shot(0.99), expo(100)]))


def test_library_per_demand_record_is_a_chance_not_a_rate():
    model = rbd_graph.normalize_model({"distribution_id": "binomial", "params": [{"name": "p", "value": 0.002}]}, "b")
    assert model == {"kind": "per_demand", "source": "params", "reliability": pytest.approx(0.998)}


@pytest.mark.parametrize("bad, words", [
    (shot(1.5), "at most 1"),
    (shot(0.9, demands=2.5), "whole number"),
    (shot(0.9, demand_rate=4, demand_rate_unit="Cycles"), "doesn't convert"),
])
def test_bad_settings_are_refused_in_plain_words(bad, words):
    with pytest.raises((rbd_graph.GraphError, ra.AnalysisError)) as exc:
        if bad.get("demand_rate"):
            ra.analyze(series([bad]))
        else:
            rbd_graph.normalize_model(bad, "Relay")
    assert words in str(exc.value)


def test_refused_in_an_availability_diagram():
    g = series([shot(0.99), expo(100)])
    with pytest.raises(ra.AnalysisError, match="one-shot"):
        ra._build_repairable_rbd({**g, "repairable": True})


def test_switch_drawn_in_series_with_a_standby_group_is_warned():
    standby = {"id": "sb", "type": "standby",
               "data": {"label": "Pumps", "model": expo(3000), "n": 2, "k": 1, "startProb": 0.97, "cold": True}}
    g = graph([node("sw", shot(0.99)), standby], [("input", "sw"), ("sw", "sb"), ("sb", "output")])
    warnings = ra.validate_graph(g)["warnings"]
    assert any("Chance a spare starts" in w and "sw" in w for w in warnings)


# -- phased missions ---------------------------------------------------------------------------

def _target_drone(flight=0.75, demands=False):
    nodes = [node("ign", shot(0.999)), node("eng", expo(50)), node("avi", expo(400)), node("sq1", shot(0.995)),
             node("sq2", shot(0.995)), node("chute", shot(0.99)), node("bag", shot(0.98))]
    edges = [("input", "ign"), ("ign", "eng"), ("eng", "avi"), ("avi", "sq1"), ("avi", "sq2"), ("sq1", "chute"),
             ("sq2", "chute"), ("chute", "bag"), ("bag", "output")]
    rec = ["sq1", "sq2", "chute", "bag"]
    phases = [{"name": "Launch", "duration": 0, "not_needed": ["eng", "avi", *rec]},
              {"name": "Flight", "duration": flight, "not_needed": rec},
              {"name": "Recovery", "duration": 0, "not_needed": ["eng", "ign"]}]
    if demands:
        phases[0]["demands"] = {"ign": 1}
        phases[2]["demands"] = {b: 1 for b in rec}
    return graph(nodes, edges, phases=phases)


@pytest.mark.parametrize("demands", [False, True])
def test_target_drone_one_shots_in_their_phases(demands):
    """0.999 e^-(0.75/50 + 0.75/400) (1 - 0.005^2) 0.99 0.98 = 0.95299 (RePyability agrees to 1e-9)."""
    out = rp.analyze_phases(_target_drone(demands=demands))
    assert out["reliability"] == pytest.approx(0.95298745, abs=1e-8)
    assert out["method"] == "exact"
    longer = rp.analyze_phases(_target_drone(flight=1.5, demands=demands))
    assert longer["reliability"] == pytest.approx(0.93704072, abs=1e-8)


def test_counted_by_phase_each_phase_carries_its_own_demands():
    out = rp.analyze_phases(_target_drone(demands=True))
    by = {p["name"]: p for p in out["phases"]}
    assert by["Launch"]["failure_probability"] == pytest.approx(0.001, abs=1e-12)  # the igniter, at launch
    recovery = 1 - (1 - 0.005 ** 2) * 0.99 * 0.98
    assert by["Recovery"]["failure_probability"] == pytest.approx(0.95298745 / (1 - recovery) * recovery, abs=1e-8)
    assert (by["Recovery"]["start"], by["Recovery"]["end"]) == (0.75, 0.75)
    assert out["curve"]["t"][0] == 0.0 and out["curve"]["t"][-1] == pytest.approx(0.75)
    assert out["duration"] == pytest.approx(0.75)


def test_standby_genset_one_starter_called_twice():
    """Transfer 99.8%, a starter 98% called at the start and after refuelling, engine Weibull(1500, 1.3) on
    18 + 30 h: 0.998 x 0.98^2 x e^-(48/1500)^1.3 = 0.94762."""
    nodes = [node("ats", shot(0.998)), node("st", shot(0.98)), node("eng", weib(1500, 1.3))]
    edges = [("input", "ats"), ("ats", "st"), ("st", "eng"), ("eng", "output")]
    phases = [{"name": "Transfer and start", "duration": 0, "not_needed": ["eng"], "demands": {"ats": 1, "st": 1}},
              {"name": "Run to refuel", "duration": 18, "not_needed": ["st"]},
              {"name": "Restart after refuel", "duration": 0, "demands": {"st": 1}},
              {"name": "Run to mains back", "duration": 30, "not_needed": ["st"]}]
    out = rp.analyze_phases(graph(nodes, edges, phases=phases))
    assert out["reliability"] == pytest.approx(0.9476198, abs=1e-7)


def test_demand_timing_matters_with_redundancy_before_it():
    """Paths A and C -> B. Phase 1 (10 h, B not needed) needs A or C; phase 2 (C not needed) needs A
    or B, and A and B are called on only then. Counted by phase, A can't fail in phase 1, so
    R = 1 - qA qB = 0.98. Called on at the start instead, a failed A would leave phase 1 to C:
    0.9 + 0.1 e^-0.5 0.8 = 0.9485 (a wrong number for this mission)."""
    nodes = [node("A", shot(0.9)), node("B", shot(0.8)), node("C", expo(20))]
    edges = [("input", "A"), ("A", "output"), ("input", "C"), ("C", "B"), ("B", "output")]
    phases = [{"name": "One", "duration": 10, "not_needed": ["B"]},
              {"name": "Two", "duration": 0, "not_needed": ["C"], "demands": {"A": 1, "B": 1}}]
    out = rp.analyze_phases(graph(nodes, edges, phases=phases))
    assert out["reliability"] == pytest.approx(1 - 0.1 * 0.2, abs=1e-10)
    for p in phases:
        p.pop("demands", None)
    at_start = rp.analyze_phases(graph(nodes, edges, phases=phases))
    assert at_start["reliability"] == pytest.approx(0.9 + 0.1 * math.exp(-0.5) * 0.8, abs=1e-10)


def test_demands_only_on_one_shot_blocks():
    g = graph([node("a", expo(100))], [("input", "a"), ("a", "output")],
              phases=[{"name": "x", "duration": 1, "demands": {"a": 2}}])
    with pytest.raises(ra.AnalysisError, match="one-shot blocks only"):
        rp.analyze_phases(g)


def test_phase_demands_are_parsed_and_checked():
    assert rp.parse_phases([{"name": "x", "duration": 0, "demands": {"a": 3}}])[0]["demands"] == {"a": 3}
    with pytest.raises(rp.PhaseError, match="whole number"):
        rp.parse_phases([{"name": "x", "duration": 0, "demands": {"a": 1.5}}])


# -- fault tree and Download as Python ----------------------------------------------------------

def test_fault_tree_shows_a_fixed_probability_event():
    g = series([shot(0.999), expo(50)])
    out = rbd_fault_tree.fault_tree(g, t=1.0)
    ev = {e["label"]: e for e in out["events"]}
    assert ev["c0"]["fixed_probability"] is True
    assert ev["c0"]["probability"] == pytest.approx(0.001)
    assert ev["c0"]["one_shot"] == "works 99.9% of demands"


def test_download_as_python_runs_and_matches(tmp_path):
    g = series([shot(0.9995, demand_rate=40, demand_rate_unit="Days"), shot(0.998, demands=2), weib(8000, 1.5)])
    code = rbd_export.to_python(g, name="One shot")
    assert "FixedEventProbability.from_params([1 - 0.998 ** 2])" in code
    path = tmp_path / "one_shot.py"
    path.write_text(code)
    run = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-800:]


def test_words():
    assert rbd_one_shot.words(shot(0.9995, demand_rate=40, demand_rate_unit="Days")) == \
        "works 99.95% of demands, 40 per day"
    assert rbd_one_shot.words(shot(0.99, demands=42)) == "works 99% of demands, 42 demands"


def test_check_reads_a_rate_on_the_diagrams_clock():
    """The builder's check (validation) builds blocks outside the analysis: a relay demanded per day on a
    diagram in hours must be read on the diagram's clock there too."""
    out = ra.validate_graph(series([shot(0.9995, demand_rate=40, demand_rate_unit="Days"), expo(100)]))
    assert out["can_calculate"] and not out["errors"]
