"""The Maintenance plan's backend: a block's duty (the share of the time it
runs), replacements given in operating time, the planned/unplanned split and
what the scheduled replacements buy against running to failure."""

import math

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

from backend.services import rbd_analysis as ra  # noqa: E402
from backend.services import rbd_edit, rbd_export, rbd_graph, rbd_intervals, rbd_maintenance  # noqa: E402
from backend.services.rbd_analysis import AnalysisError  # noqa: E402
from backend.tests.test_rbd_costs import N, _exp, _ln, _node, _series, _w  # noqa: E402


def _pump(**extra):
    """A wear-out pump (life in operating hours), replaced on failure for
    5000, down ~23 h, with lost production at 500/h."""
    p = _node("p", model=_w(1000, 2.5), repair=_ln(3.0, 0.5), costs={"replace": 5000}, **extra)
    return _series(p, costs={"downtime_rate": 500})


def test_a_duty_stretches_the_life_onto_the_calendar():
    """Running a quarter of the time, a 1000 h (operating) life is a 4000 h
    life on the calendar: the same as the calendar model, exactly."""
    duty = ra.analyze_availability(_pump(duty=0.25), n_simulations=N)
    calendar = ra.analyze_availability(
        _series(_node("p", model=_w(4000, 2.5), repair=_ln(3.0, 0.5), costs={"replace": 5000}),
                costs={"downtime_rate": 500}), n_simulations=N)
    assert duty["availability_basis"] == "exact"
    assert duty["steady_state_availability"] == pytest.approx(calendar["steady_state_availability"], rel=1e-9)
    # A duty of 1 (all the time) changes nothing.
    full = ra.analyze_availability(_pump(duty=1), n_simulations=N)
    plain = ra.analyze_availability(_pump(), n_simulations=N)
    assert full["steady_state_availability"] == pytest.approx(plain["steady_state_availability"], rel=1e-12)


def test_an_operating_time_interval_goes_through_the_duty():
    pm = {"policy": "age", "operating_interval": 580, "interval": 1, "duration": 7, "cost": 1000}
    by_duty = ra.analyze_availability(_pump(duty=0.5, preventive=pm), n_simulations=N)
    on_clock = ra.analyze_availability(
        _pump(duty=0.5, preventive={**pm, "interval": 1160, "operating_interval": None}), n_simulations=N)
    assert by_duty["steady_state_availability"] == pytest.approx(on_clock["steady_state_availability"], rel=1e-12)
    spec = rbd_maintenance.preventive_spec({"duty": 0.5, "preventive": pm}, "P")
    # Saved before the basis: read as 580 running hours, which RePyability puts on the clock (1160).
    assert spec["interval"] == pytest.approx(580) and spec["basis"] == "operating"


def test_an_operating_time_interval_with_a_blank_duty_runs_all_the_time():
    # Runs blank reads "all the time" in the plan (and 100% is stored as blank), so running
    # hours are calendar hours: the block is calculated, not refused.
    data = {"preventive": {"policy": "age", "operating_interval": 500}}
    spec = rbd_maintenance.preventive_spec(data, "Pump")
    assert spec["interval"] == pytest.approx(500)
    assert not any("Runs" in e for e in rbd_maintenance.validation_errors(_pump(**data)))


@pytest.mark.parametrize("duty", [0, -0.2, 1.5, "lots"])
def test_a_bad_duty_is_a_clear_error(duty):
    errors = rbd_maintenance.validation_errors(_pump(duty=duty))
    assert errors and "duty" in errors[0]


def test_duty_travels_through_the_graph_format_edits_and_export():
    compact = {"repairable": True, "unit": "hours",
               "nodes": [{"id": "input", "type": "input"}, {"id": "output", "type": "output"},
                         {"id": "p", "type": "component", "label": "Pump", "duty": 0.25,
                          "model": {"distribution_id": "weibull",
                                    "params": [{"name": "alpha", "value": 1000}, {"name": "beta", "value": 2.5}]},
                          "repair": {"distribution_id": "exponential",
                                     "params": [{"name": "failure_rate", "value": 0.1}]}}],
               "edges": [{"source": "input", "target": "p"}, {"source": "p", "target": "output"}]}
    graph = rbd_graph.normalize_graph(compact)
    node = next(n for n in graph["nodes"] if n["id"] == "p")
    assert node["data"]["duty"] == 0.25
    edited = rbd_edit.apply_ops(graph, [{"op": "update_node", "id": "p", "duty": 0.5}], "Duty").graph
    assert next(n for n in edited["nodes"] if n["id"] == "p")["data"]["duty"] == 0.5
    cleared = rbd_edit.apply_ops(edited, [{"op": "update_node", "id": "p", "clear": ["duty"]}], "Duty").graph
    assert "duty" not in next(n for n in cleared["nodes"] if n["id"] == "p")["data"]
    code = rbd_export.to_python(edited, "Duty")
    assert '"duty": 0.5' in code


def test_applying_an_interval_keeps_an_operating_time_basis():
    g = _pump(duty=0.5, preventive={"policy": "age", "interval": 1000, "operating_interval": 500})
    # The plan answers in the task's own unit (running hours), so the interval is written as is.
    out = rbd_intervals.apply_plan(g, [{"id": "p", "interval": 400}])
    pm = next(n for n in out["nodes"] if n["id"] == "p")["data"]["preventive"]
    assert pm["interval"] == 400 and pm["basis"] == "operating" and "operating_interval" not in pm


def test_planned_and_unplanned_split_downtime_and_cost():
    r = ra.analyze_availability(
        _pump(preventive={"policy": "age", "interval": 580, "duration": 7, "cost": 1000}), n_simulations=N)
    pu = r["planned_unplanned"]
    d = r["downtime"]
    assert pu["downtime"]["planned"] == pytest.approx(d["maintenance"])
    assert pu["downtime"]["unplanned"] == pytest.approx(d["failures"])
    cats = r["costs"]["by_category"]
    lost = cats["system_downtime"]
    c = pu["cost"]
    # Lost production is shared out as the downtime is.
    assert c["lost_production"]["planned"] == pytest.approx(lost * d["maintenance"] / d["total"])
    assert c["planned"] == pytest.approx(cats["preventive"] + c["lost_production"]["planned"])
    assert c["unplanned"] == pytest.approx(cats["replace"] + c["lost_production"]["unplanned"])
    assert c["planned"] + c["unplanned"] + c["not_split"] == pytest.approx(r["costs"]["cost_rate"], rel=1e-9)


def test_what_the_plan_buys_against_running_to_failure():
    pm = {"policy": "age", "interval": 580, "duration": 7, "cost": 1000}
    r = ra.analyze_availability(_pump(preventive=pm), n_simulations=N)
    rtf = ra.analyze_availability(_pump(), n_simulations=N)
    e = r["plan_effect"]
    assert e["available"] and e["basis"] == "exact"
    assert e["units_per_year"] == 8760
    (row,) = e["blocks"]
    assert row["id"] == "p" and row["failures_avoided"] > 0
    mttf, mttr = 1000 * math.gamma(1 + 1 / 2.5), math.exp(3.0 + 0.5**2 / 2)
    assert row["failures_run_to_failure"] == pytest.approx(1 / (mttf + mttr), rel=1e-6)
    assert e["unavailability"]["run_to_failure"] == pytest.approx(1 - rtf["steady_state_availability"], rel=1e-9)
    assert e["cost_rate"]["run_to_failure"] == pytest.approx(rtf["costs"]["cost_rate"], rel=1e-9)
    assert e["cost_rate"]["with_plan"] < e["cost_rate"]["run_to_failure"]
    # Nothing scheduled: nothing to compare.
    assert "plan_effect" not in rtf


def test_what_the_plan_buys_says_why_when_it_isnt_exact():
    g = _pump(preventive={"policy": "age", "interval": 580, "duration": 7}, repair_quality={"model": "kijima1", "q": 0.5})
    r = ra.analyze_availability(g, n_simulations=60)
    e = r.get("plan_effect")
    assert e is not None and e["available"] is False and e["reason"]


def _age_replacement_shares(alpha, beta, tau, duration, mttr):
    """By hand (a renewal-reward cycle): a block replaced at age ``tau``
    (taking ``duration``) or on failure (taking ``mttr``). Returns the long-run
    shares of the time it is failed and in planned work."""
    from scipy.integrate import quad

    def sf(t):
        return math.exp(-((t / alpha) ** beta))

    up = quad(sf, 0.0, tau)[0]
    failed = (1.0 - sf(tau)) * mttr
    planned = sf(tau) * duration
    cycle = up + failed + planned
    return failed / cycle, planned / cycle


def test_the_planned_unplanned_split_is_repyabilitys_and_matches_a_hand_calculation():
    """Since December 2026 the split is RePyability's (``maintenance_effect``),
    not the unavailability of a copy of the diagram whose planned work takes no
    time. The copy's cycles leave out the planned time, so it put too much on
    failures: here (60 h replacements) 0.943% unplanned against the true
    0.869%, 8.5% too high."""
    pm = {"policy": "age", "interval": 580, "duration": 60, "cost": 1000}
    r = ra.analyze_availability(_pump(preventive=pm), simulate=False)
    d = r["downtime"]
    mttr = math.exp(3.0 + 0.5**2 / 2)
    unplanned, planned = _age_replacement_shares(1000, 2.5, 580, 60, mttr)
    assert d["basis"] == "exact" and d["method"] == "repyability_maintenance_effect"
    assert d["failures"] == pytest.approx(unplanned, rel=1e-6)
    assert d["maintenance"] == pytest.approx(planned, rel=1e-6)
    assert d["failures"] + d["maintenance"] == pytest.approx(d["total"], rel=1e-9)
    assert d["total"] == pytest.approx(r["unavailability"], rel=1e-9)
    # The pinned figures: 0.8687% unplanned, 7.843% planned (the twin gave 0.9427% and 7.769%).
    assert d["failures"] == pytest.approx(0.0086873, rel=1e-4)
    assert d["maintenance"] == pytest.approx(0.0784294, rel=1e-4)
    pu = r["planned_unplanned"]
    assert pu["method"] == "repyability_maintenance_effect"
    assert pu["downtime"]["unplanned"] == pytest.approx(unplanned, rel=1e-6)


def test_a_simulated_split_takes_repyabilitys_shares_of_the_runs_unavailability():
    """One crew for two maintained pumps has no exact long-run answer, so the
    split is simulated: RePyability's shares over the window, applied to the
    run's own unavailability so the two parts add up to it."""
    from backend.tests.test_rbd_costs import _io

    pm = {"policy": "age", "interval": 580, "duration": 7}
    nodes = [_node(n, model=_w(1000, 2.5), repair=_ln(3.0, 0.5), preventive=pm) for n in ("p", "q")]
    edges = ([{"id": f"a{n}", "source": "input", "target": n} for n in ("p", "q")]
             + [{"id": f"b{n}", "source": n, "target": "output"} for n in ("p", "q")])
    g = {"repairable": True, "unit": "hours", "nodes": [*_io(), *nodes], "edges": edges, "repair_crews": 1}
    r = ra.analyze_availability(g, n_simulations=200)
    d = r["downtime"]
    assert r["availability_basis"] == "simulation"
    assert d["basis"] == "simulation" and d["split_simulations"] == rbd_maintenance.SPLIT_SIMS
    assert d["failures"] + d["maintenance"] == pytest.approx(d["total"], rel=1e-9)
    assert 0 < d["failures"] < d["maintenance"]


def test_analyse_rbd_returns_the_downtime_split_the_page_shows():
    """DSC-J10: analyse rbd (and /api/v1/analyse/rbd) gives the planned vs unplanned split the
    page's Details show, with hours a year: a compressor (Weibull 4,000 h, β 3; replaced at
    2,000 h, taking 4 h; repair 16 h) in series with a cooler (Weibull 2,500 h, β 1.5; repair
    10 h). The page and a hand calculation: unplanned 47.1 h a year (0.537%), planned 15.8 h
    (0.181%), 75% / 25%."""
    from backend.mcp_server import _availability_summary, _summary_only

    comp = _node("comp", model=_w(4000, 3.0), repair=_exp(1 / 16),
                 preventive={"policy": "age", "interval": 2000, "duration": 4})
    cool = _node("cool", model=_w(2500, 1.5), repair=_exp(1 / 10))
    r = ra.analyze_availability(_series(comp, cool), simulate=False)
    out = _availability_summary(r)
    d = out["downtime_split"]
    assert d["basis"] == "exact"
    assert d["unplanned"]["hours_a_year"] == pytest.approx(47.1, abs=0.05)
    assert d["planned"]["hours_a_year"] == pytest.approx(15.85, abs=0.06)
    assert d["unplanned"]["unavailability"] == pytest.approx(0.00537, abs=5e-6)
    assert d["planned"]["unavailability"] == pytest.approx(0.00181, abs=5e-6)
    assert d["unplanned"]["share"] + d["planned"]["share"] == pytest.approx(1.0, rel=1e-9)
    assert d["total_unavailability"] == pytest.approx(r["unavailability"], rel=1e-9)
    assert "method" in d
    # summary_only keeps it: it's a headline figure for a maintained diagram.
    assert _summary_only({"kind": "repairable", **out})["downtime_split"] == d
    # No scheduled work: no split.
    plain = ra.analyze_availability(_series(_node("cool", model=_w(2500, 1.5), repair=_exp(1 / 10))), simulate=False)
    assert "downtime_split" not in _availability_summary(plain)
