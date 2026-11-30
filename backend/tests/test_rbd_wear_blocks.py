"""Wear blocks (a gamma or Wiener wear process to a limit), started from today's measured wear, and
what a condition-based block says it was judged on. Check values by hand (the gamma process's first
passage, as SurPyval and RePyability give it) and against an age-only reading."""

import math

import pytest
from scipy import stats

from backend.services import rbd_analysis as ra
from backend.services import rbd_export, rbd_graph
from backend.services import rbd_phases as rp


def node(i, model):
    return {"id": i, "type": "component", "data": {"label": i, "model": model}}


def series(models, unit="Hours", phases=None):
    ids = list(models)
    chain = ["input", *ids, "output"]
    g = {"nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                   *[node(i, m) for i, m in models.items()]],
         "edges": [{"source": a, "target": b} for a, b in zip(chain, chain[1:])], "unit": unit}
    if phases:
        g["phases"] = phases
    return g


def gamma(alpha, beta=4.0, limit=12.0, unit="Hours"):
    return {"kind": "wear", "process": "gamma", "alpha": alpha, "beta": beta, "threshold": limit, "unit": unit,
            "level_unit": "mm"}


MOTOR = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 20000}], "unit": "Hours"}


def first_passage_sf(alpha, beta, room, t):
    """P(the wear added over t stays below room) for increments Gamma(alpha t, rate beta)."""
    return stats.gamma.cdf(room, a=alpha * t, scale=1 / beta)


def test_liner_from_its_measured_wear():
    """Gamma wear, shape 0.004 an hour and rate 4 per mm (1 mm per 1,000 h), limit 12 mm, read 9.6 mm:
    the next 1,000 hours with the motor (mean 20,000 h) 0.93808; by its 9,000 hours alone 0.87630."""
    g = series({"liner": gamma(0.004), "motor": MOTOR})
    by_level = ra.analyze(g, at_times=[1000], current_state={"liner": {"level": 9.6}})
    assert by_level["at"]["sf"][0] == pytest.approx(0.93807785, abs=1e-8)
    assert by_level["at"]["sf"][0] == pytest.approx(first_passage_sf(0.004, 4, 2.4, 1000) * math.exp(-0.05), rel=1e-9)
    assert by_level["current_state"] == {"liner": {"level": 9.6}}
    assert "liner: from its measured wear of 9.6 mm (limit 12 mm), not its age." in by_level["warnings"]
    by_age = ra.analyze(g, at_times=[1000], current_state={"liner": {"age": 9000}})
    assert by_age["at"]["sf"][0] == pytest.approx(0.87629652, abs=1e-8)


def test_a_model_in_months_on_a_diagram_in_hours_is_converted():
    g = series({"liner": gamma(1.2, unit="Months")})
    out = ra.analyze(g, at_times=[3 * 730.5], current_state={"liner": {"level": 9.6}})
    assert out["at"]["sf"][0] == pytest.approx(0.99139748, abs=1e-8)


def test_wear_by_throughput_counted_by_the_phases():
    """Shape 1.2 per normal month; the campaign's months are normal, double, normal: 0.96852 (a steady
    rate would say 0.99140). Month ends 0.99988, 0.99140, 0.96852."""
    unit = "Throughput months"
    phases = [{"name": f"Month {i}", "duration": 1, "usage": {unit: k}} for i, k in ((1, 1), (2, 2), (3, 1))]
    out = rp.analyze_phases(series({"liner": gamma(1.2, unit=unit)}, "Months", phases),
                            current_state={"liner": {"level": 9.6}})
    assert out["reliability"] == pytest.approx(0.96851636, abs=1e-8)
    assert [round(p["reliability_at_end"], 5) for p in out["phases"]] == [0.99988, 0.9914, 0.96852]


def test_a_wear_unit_of_another_kind_needs_a_counting_mission():
    with pytest.raises(ra.AnalysisError, match="phased mission whose phases count"):
        ra.analyze(series({"liner": gamma(1.2, unit="Tonnes")}))


@pytest.mark.parametrize("state, words", [
    ({"liner": {"level": 12.5}}, "mark it failed"),
    ({"liner": {"level": -1}}, "only grows"),
    ({"motor": {"level": 3}}, "only a wear-process block"),
])
def test_levels_are_checked(state, words):
    with pytest.raises(ra.AnalysisError, match=words):
        ra.analyze(series({"liner": gamma(0.004), "motor": MOTOR}), current_state=state)


def test_wiener_wear_and_graph_shape():
    model = rbd_graph.normalize_model({"kind": "wear", "process": "wiener", "mu": 0.001, "sigma": 0.05,
                                       "threshold": 12, "unit": "Hours"}, "Seal")
    assert model == {"kind": "wear", "source": "params", "process": "wiener", "mu": 0.001, "sigma": 0.05,
                     "threshold": 12.0, "unit": "Hours"}
    out = ra.analyze(series({"seal": model}), at_times=[1000])
    assert 0.0 < out["at"]["sf"][0] <= 1.0
    with pytest.raises(rbd_graph.GraphError, match="above 0"):
        rbd_graph.normalize_model({"kind": "wear", "process": "gamma", "alpha": 0, "beta": 4, "threshold": 1}, "x")


def test_download_as_python_builds_the_process(tmp_path):
    import subprocess
    import sys

    code = rbd_export.to_python(series({"liner": gamma(0.004), "motor": MOTOR}), name="Wear")
    assert "surv.degradation.GammaProcessModel(alpha=0.004" in code
    path = tmp_path / "wear.py"
    path.write_text(code)
    run = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stderr[-800:]


def test_a_condition_blocks_note_says_what_it_was_judged_on():
    fresh = ra.joint_reading_note("G20", {"age": 28, "markers": [[26, 72.1], [28, 76.6]]}, "Months")
    assert fresh == "G20: from its readings up to its age now (28 months; latest 76.6)."
    stale = ra.joint_reading_note("G20", {"age": 28, "markers": [[18, 58.0], [20, 61.7]]}, "Months")
    assert "is 8 months old, taken at 20 months, and it is 28 months now" in stale
    assert "projected from its readings' trend" in stale
    none = ra.joint_reading_note("G20", {"age": 28, "markers": []}, "Months")
    assert "no readings" in none
