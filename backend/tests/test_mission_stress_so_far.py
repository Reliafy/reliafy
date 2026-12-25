"""An aged block's stress so far in a mission (#906).

By default an aged block's past is taken at the first phase's values. A block's state can give the
values it really ran at before the mission ({"age": 300, "stress_so_far": {"temp_C": 95}}): its model
runs at them from 0 to its age, then at the phases' values, and its age conditions it as before. For an
accelerated life model (cumulative exposure) two blocks of the same age with different pasts get
different answers; for a proportional-hazards one the past cancels in R(age + t) / R(age).

Hand checks from the model's own constant-stress curves, as test_mission_aged_phase_values does."""

import math

import mongomock
import numpy as np
import pytest

from backend.services import rbd_missions as rm
from backend.services import rbd_phases
from backend.services.rbd_analysis import AnalysisError

OWNERS = ["org-stress-so-far", "__samples__"]
S60, S75, S95 = (333.15, 0.6), (348.15, 0.6), (368.15, 0.6)  # the seal model is fitted in kelvin


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["stress_so_far"]
    samples.seed_samples(d)
    return d


def _alt(stress):
    return {"kind": "alt_stress", "model_id": "sample-alt-seal", "stress": list(stress), "diagram_unit": "hours"}


def _one(model):
    return {"unit": "hours",
            "nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                      {"id": "a", "type": "component", "data": {"label": "A", "model": model}}],
            "edges": [{"source": "input", "target": "a"}, {"source": "a", "target": "output"}]}


def _weibull_at(resolve_model, stress):
    from backend.services.rbd_analysis import _build_distribution

    node = _build_distribution(_alt(stress), "seal", resolve_model)
    t = np.array([100.0, 1000.0])
    y = np.log(-np.log(np.ravel(node.sf(t))))
    b = (y[1] - y[0]) / (math.log(1000.0) - math.log(100.0))
    return b, math.exp(math.log(100.0) - y[0] / b)


def _hand(resolve_model, past, age, phases):
    """Cumulative exposure: equivalent wear (in units of life) after the past, then through the phases."""
    b, eta_p = _weibull_at(resolve_model, past)
    x0 = age / eta_p
    x = x0 + sum(d / _weibull_at(resolve_model, s)[1] for d, s in phases)
    return math.exp(-(x ** b - x0 ** b))


def _fly(merged, covs, varying, state, bound, phases, resolve_model):
    labels = {"a": "A"}
    state, _ = rm.split_past(state)
    merged, covs, applied, left = rm.with_past(merged, covs, state, bound or {}, labels)
    merged, _ = rm.from_ages(merged, varying, state, skip=frozenset(x["block"] for x in applied))
    out = rbd_phases.analyze_phases(merged, None, resolve_model, covs or None, phases=phases,
                                    varying=varying, current_state=state)
    return out["reliability"], applied, left


def test_two_seals_of_the_same_age_with_different_pasts(db):
    """One phase, 300 h at 60 °C; both seals 600 h old, one run at 60 °C, one at 75 °C (the seal's life
    is about 1,870 h at 60 °C and 1,260 h at 75 °C, shape 5.5)."""
    from backend.services import rbds as rbds_service

    resolve_model = rbds_service.resolvers(db, OWNERS)[1]
    merged, covs, varying = rm.combine([_one(_alt(S60))], [None], [0.0])
    phases = [{"name": "Season", "duration": 300.0}]
    state = {"a": {"age": 600.0}}
    cool, _, _ = _fly(merged, covs, varying, state, None, phases, resolve_model)
    hot, applied, _ = _fly(merged, covs, varying, state,
                           {"a": {"data": {"model": _alt(S75)}, "given": {"temp_C": 75}, "covs": {}}},
                           phases, resolve_model)
    assert cool == pytest.approx(_hand(resolve_model, S60, 600.0, [(300.0, S60)]), rel=1e-6)
    assert hot == pytest.approx(_hand(resolve_model, S75, 600.0, [(300.0, S60)]), rel=1e-6)
    assert hot < cool - 1e-3  # more worn by the hotter past: a different answer
    assert applied == [{"block": "a", "label": "A", "age": 600.0, "values": {"temp_C": 75}}]
    # The same past as the first phase gives today's answer.
    same, _, _ = _fly(merged, covs, varying, state,
                      {"a": {"data": {"model": _alt(S60)}, "given": {"temp_C": 60}, "covs": {}}},
                      phases, resolve_model)
    assert same == pytest.approx(cool, rel=1e-9)


def test_a_past_before_phases_that_change(db):
    """ANA-CVR-13's shape on the seal: 200 h at 60 °C, 200 h at 95 °C, 200 h at 60 °C, from 600 h run at
    75 °C (not the first phase's 60 °C)."""
    from backend.services import rbds as rbds_service

    resolve_model = rbds_service.resolvers(db, OWNERS)[1]
    season = [(200.0, S60), (200.0, S95), (200.0, S60)]
    merged, covs, varying = rm.combine([_one(_alt(s)) for _, s in season], [None] * 3, [0.0, 200.0, 400.0])
    phases = [{"name": n, "duration": d} for n, (d, _) in zip(("Spring", "Summer", "Autumn"), season)]
    state = {"a": {"age": 600.0}}
    default, _, _ = _fly(merged, covs, varying, state, None, phases, resolve_model)
    hot, _, _ = _fly(merged, covs, varying, state,
                     {"a": {"data": {"model": _alt(S75)}, "given": {"temp_C": 75}, "covs": {}}}, phases, resolve_model)
    assert default == pytest.approx(_hand(resolve_model, S60, 600.0, season), rel=1e-6)
    assert hot == pytest.approx(_hand(resolve_model, S75, 600.0, season), rel=1e-6)
    assert hot != pytest.approx(default, rel=1e-3)


def test_a_block_with_no_age_starts_new_and_says_so(db):
    from backend.services import rbds as rbds_service

    resolve_model = rbds_service.resolvers(db, OWNERS)[1]
    merged, covs, varying = rm.combine([_one(_alt(S60))], [None], [0.0])
    bound = {"a": {"data": {"model": _alt(S75)}, "given": {"temp_C": 75}, "covs": {}}}
    r, applied, left = _fly(merged, covs, varying, None, bound, [{"name": "S", "duration": 300.0}], resolve_model)
    assert applied == [] and left == ["A"]
    assert rm.past_note(applied, left, "hours") == ["Stress so far left out for A: no age, so it starts new."]


def test_stress_so_far_is_checked():
    assert rm.split_past({"a": {"age": 5, "stress_so_far": {"temp_C": 75, "load": ""}}}) == (
        {"a": {"age": 5}}, {"a": {"temp_C": 75}})
    assert rm.split_past({"a": {"age": 5}}) == ({"a": {"age": 5}}, {})
    with pytest.raises(AnalysisError, match="one value"):
        rm.split_past({"a": {"age": 5, "stress_so_far": {"temp_C": {"table": []}}}})
    with pytest.raises(AnalysisError, match="maps each covariate"):
        rm.split_past({"a": {"age": 5, "stress_so_far": 75}})


# ---- through the app's own route: a mission RBD on a position, the phases' values bound ----------------

def _position_mission(db, monkeypatch, model_type, model_id, phases):
    from backend import db as db_mod
    from backend.maintenance import position_models as pm
    from backend.maintenance.service import PROJECTORS, Maintenance
    from backend.maintenance.store import GraphStore

    monkeypatch.setattr(db_mod, "_db", db)
    monkeypatch.setattr(db_mod, "_simulated", True)
    m = Maintenance(GraphStore(":memory:", PROJECTORS), OWNERS[0], "tester")
    seal = m.create_position("Seal")["id"]
    link = pm.link_saved(m, db, OWNERS, set(), seal, model_type, model_id)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), seal, OWNERS[0], "Season", link_id=link["id"])
    g = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, _ = rm.save(g, rm.LEGACY_ID, phases=phases)
    block = next(n["id"] for n in g["nodes"] if n.get("type") not in ("input", "output"))
    return g, block


def test_an_accelerated_life_seal_through_the_mission(db, monkeypatch):
    from backend.services import rbds as rbds_service

    # The phases set the rows (Temperature in kelvin, Load); a block's stress so far is keyed as its own
    # block values are (temp_C, load), and a temperature may be typed with its unit.
    phases = [{"name": "Spring", "duration": 200, "values": {"Temperature": 333.15, "Load": 0.6}},
              {"name": "Summer", "duration": 200, "values": {"Temperature": 368.15, "Load": 0.6}}]
    g, block = _position_mission(db, monkeypatch, "alt_model", "sample-alt-seal", phases)
    resolve_model = rbds_service.resolvers(db, OWNERS)[1]
    season = [(200.0, S60), (200.0, S95)]
    default = rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 600}})
    hot = rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 600, "stress_so_far": {"temp_C": "75 °C"}}})
    assert default["reliability"] == pytest.approx(_hand(resolve_model, S60, 600.0, season), rel=1e-5)
    assert hot["reliability"] == pytest.approx(_hand(resolve_model, S75, 600.0, season), rel=1e-5)
    assert hot["reliability"] < default["reliability"] - 1e-3
    assert rm.AGED_VARYING_NOTE in default["notes"]
    assert rm.AGED_VARYING_NOTE not in hot["notes"]
    assert any(n.startswith("Stress so far, before the mission: ") and "temp_C 75 °C" in n for n in hot["notes"])
    assert hot["stress_so_far"][0]["values"] == {"temp_C": "75 °C"}
    kelvin = rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 600, "stress_so_far": {"temp_C": 348.15}}})
    assert kelvin["reliability"] == pytest.approx(hot["reliability"], rel=1e-9)
    with pytest.raises(AnalysisError, match="which its phases don't set"):
        rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 600, "stress_so_far": {"rpm": 3}}})


def test_a_proportional_hazards_seals_past_cancels(db, monkeypatch):
    """R(age + t) / R(age) under PH doesn't depend on the hazard before the age: the same answer."""
    phases = [{"name": "Hot", "duration": 300, "values": {"temp_C": 95, "load": 0.85}},
              {"name": "Cool", "duration": 400, "values": {"temp_C": 65, "load": 0.6}}]
    g, block = _position_mission(db, monkeypatch, "model", "sample-model-seal-weibull-ph", phases)
    default = rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 250}})
    cool = rm.analyze(db, OWNERS, g, g["phases"], current_state={
        block: {"age": 250, "stress_so_far": {"temp_C": 40, "load": 0.3}}})
    assert cool["reliability"] == pytest.approx(default["reliability"], rel=1e-6)
    assert cool["stress_so_far"][0]["values"] == {"temp_C": 40, "load": 0.3}


def test_over_time_the_calculator_refuses_a_stress_so_far():
    from backend.services.rbd_analysis import parse_nonrepairable_state

    with pytest.raises(AnalysisError, match="read in a phased mission only"):
        parse_nonrepairable_state(_one(_alt(S60)), {"a": {"age": 600, "stress_so_far": {"temp_C": 75}}})
