"""A mission flown from a block's age when that block's covariates change by phase.

The block's model is conditioned on its age, R(age + t) / R(age), so the phases' schedule has to
change at age + the phase's start on the block's own clock, with its past at the first phase's
values. Read at the phase's start instead, an aged block would take the schedule at age + t: past
the last change, the last phase's values throughout. Hand-worked checks for a phase-rates
(exponential) block, a proportional-hazards block and an accelerated life block (cumulative
exposure)."""

import copy
import math

import mongomock
import numpy as np
import pytest

from backend.services import rbd_missions as rm
from backend.services import rbd_phases

OWNERS = ["org-aged-phase-values", "__samples__"]


def _one(model):
    return {"unit": "hours",
            "nodes": [{"id": "input", "type": "input", "data": {}}, {"id": "output", "type": "output", "data": {}},
                      {"id": "a", "type": "component", "data": {"label": "A", "model": model}}],
            "edges": [{"source": "input", "target": "a"}, {"source": "a", "target": "output"}]}


def _two_phases(first, second, covs=None, d1=100.0, d2=100.0, resolve_model=None, age=0.0):
    """A one-block mission of two phases, the block's model ``first`` then ``second``, flown as the
    app flies it (combine, the ages, then the phased mission)."""
    g1, g2 = _one(first), _one(second)
    merged, merged_covs, varying = rm.combine([g1, g2], covs or [None, None], [0.0, d1])
    assert varying == {"a"}
    state = {"a": {"age": age}} if age else None
    merged, moved = rm.from_ages(merged, varying, state)
    assert moved == bool(age)
    phases = [{"name": "One", "duration": d1}, {"name": "Two", "duration": d2}]
    return rbd_phases.analyze_phases(merged, None, resolve_model, merged_covs or None, phases=phases,
                                     varying=varying, current_state=state)


def _exp(rate):
    return {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": rate}]}


def test_an_aged_block_on_phase_rates_reads_each_phase_from_the_mission_start():
    """Rates 0.001 / h for 100 h then 0.01 / h for 100 h: R = exp(-(0.1 + 1.0)) = 0.33287, from any
    age (a constant rate has no memory). Read at age + t, a 500 h block took 0.01 / h throughout:
    exp(-2) = 0.13534."""
    hand = math.exp(-(0.001 * 100 + 0.01 * 100))
    new = _two_phases(_exp(0.001), _exp(0.01))
    aged = _two_phases(_exp(0.001), _exp(0.01), age=500.0)
    assert new["reliability"] == pytest.approx(hand, rel=1e-12)
    assert aged["reliability"] == pytest.approx(hand, rel=1e-12)
    assert aged["reliability"] != pytest.approx(math.exp(-2.0), rel=1e-3)


def test_failed_or_unaged_blocks_are_left_as_they_are():
    g = rm.combine([_one(_exp(0.001)), _one(_exp(0.01))], [None, None], [0.0, 100.0])[0]
    assert rm.from_ages(g, frozenset({"a"}), {"a": {"failed": True, "age": 50}}) == (g, False)
    assert rm.from_ages(g, frozenset({"a"}), {"a": {"age": 0}}) == (g, False)
    assert rm.from_ages(g, frozenset(), {"a": {"age": 50}}) == (g, False)
    moved, _ = rm.from_ages(g, frozenset({"a"}), {"a": {"age": 50}})
    assert moved["nodes"][2]["data"]["model"]["steps"] == [{"t": 0.0, "rate": 0.001}, {"t": 150.0, "rate": 0.01}]
    assert g["nodes"][2]["data"]["model"]["steps"][1]["t"] == 100.0  # the original is untouched


@pytest.fixture()
def db():
    from backend.services import samples

    d = mongomock.MongoClient()["aged_phase_values"]
    samples.seed_samples(d)
    return d


def _alt(stress):
    return {"kind": "alt_stress", "model_id": "sample-alt-seal", "stress": list(stress), "diagram_unit": "hours"}


def test_an_aged_accelerated_life_block_carries_its_wear_into_the_phases(db):
    """Cumulative exposure, by hand from the model's own constant-stress curves. The seal (Weibull
    life, shape b, life eta(s) at stress s) has run 300 h at the first phase's stress s1; the
    mission is 200 h at s1 then 300 h at s2 (hotter). Equivalent time at s2 at the end of phase 1:
    tau = (300 + 200) eta2 / eta1; R = exp(-((tau + 300) / eta2)^b) / exp(-(300 / eta1)^b)."""
    from backend.services import rbds as rbds_service
    from backend.services.rbd_analysis import _build_distribution

    resolve_model = rbds_service.resolvers(db, OWNERS)[1]
    s1, s2 = (343.15, 0.6), (368.15, 0.8)  # 70 and 95 °C: the seal model is fitted in kelvin

    def weibull_at(stress):
        node = _build_distribution(_alt(stress), "seal", resolve_model)
        t = np.array([100.0, 1000.0])
        y = np.log(-np.log(np.ravel(node.sf(t))))
        b = (y[1] - y[0]) / (math.log(1000.0) - math.log(100.0))
        return b, math.exp(math.log(100.0) - y[0] / b)

    b1, eta1 = weibull_at(s1)
    b2, eta2 = weibull_at(s2)
    assert b1 == pytest.approx(b2, rel=1e-9)  # one shape: an accelerated life model
    age, t1, t2 = 300.0, 200.0, 300.0
    tau = (age + t1) * eta2 / eta1
    hand = math.exp(-((tau + t2) / eta2) ** b1) / math.exp(-(age / eta1) ** b1)
    got = _two_phases(_alt(s1), _alt(s2), d1=t1, d2=t2, resolve_model=resolve_model, age=age)
    assert got["reliability"] == pytest.approx(hand, rel=1e-6)
    # From new it is the same exposure without the past.
    new = _two_phases(_alt(s1), _alt(s2), d1=t1, d2=t2, resolve_model=resolve_model)
    assert new["reliability"] == pytest.approx(math.exp(-((t1 * eta2 / eta1 + t2) / eta2) ** b1), rel=1e-6)
    # The answer says the changing stress is applied as cumulative wear (the RBD Calculator's words, #939).
    [info] = new["covariate_schedules"]
    assert info["label"] == "A" and info["held"] == []
    assert info["method"].startswith("The changing stress is applied as cumulative wear (accelerated failure time)")


def test_an_aged_proportional_hazards_block_through_the_whole_mission(db, monkeypatch):
    """The app's own route (a mission RBD on a position, phases' values bound to the block): a PH
    seal 250 h old, hot for 300 h then cool for 400 h. Hand, from the fitted model itself:
    H = [H(550 | z1) - H(250 | z1)] + [H(950 | z2) - H(550 | z2)]."""
    import pandas as pd

    from backend import db as db_mod
    from backend.maintenance import position_models as pm
    from backend.maintenance.service import PROJECTORS, Maintenance
    from backend.maintenance.store import GraphStore
    from backend.services import models as models_service

    monkeypatch.setattr(db_mod, "_db", db)
    monkeypatch.setattr(db_mod, "_simulated", True)
    m = Maintenance(GraphStore(":memory:", PROJECTORS), OWNERS[0], "tester")
    seal = m.create_position("Seal")["id"]
    ph = pm.link_saved(m, db, OWNERS, set(), seal, "model", "sample-model-seal-weibull-ph")
    made = pm.build_mission_rbd(m, db, OWNERS, set(), seal, OWNERS[0], "Hot then cool", link_id=ph["id"])
    g = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    z1, z2 = {"temp_C": 95, "load": 0.85}, {"temp_C": 65, "load": 0.6}
    g, _ = rm.save(g, rm.LEGACY_ID, phases=[{"name": "Hot", "duration": 300, "values": z1},
                                            {"name": "Cool", "duration": 400, "values": z2}])
    block = next(n["id"] for n in g["nodes"] if n.get("type") not in ("input", "output"))
    got = rm.analyze(db, OWNERS, g, g["phases"], current_state={block: {"age": 250}})
    live = models_service.get_live_model(db, "sample-model-seal-weibull-ph", OWNERS)["model"]

    def hf(t, z):
        return float(np.ravel(live.Hf(np.array([float(t)]), pd.DataFrame([z])))[0])

    want = math.exp(-((hf(550, z1) - hf(250, z1)) + (hf(950, z2) - hf(550, z2))))
    assert got["reliability"] == pytest.approx(want, rel=1e-6)
    assert rm.AGED_VARYING_NOTE in got["notes"]
