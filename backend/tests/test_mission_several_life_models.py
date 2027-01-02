"""A position with more than one life model: every way of failing counts in a mission.

The main-gear actuator wears out two ways: fatigue by landings (Weibull, scale 800 landings,
shape 2) and seal leaks by flight hours (exponential, MTBF 2,000 h). A mission used to take only
the row marked in use (the seal) and drop fatigue without a word. Now each life model is its own
block in series, each on its own measure. By hand, for a week of 45 h and 60 landings:
R = exp(-((60/800)^2 + 45/2000)) = 0.97227; a season of 300 h and 400 landings: 0.67032.
"""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-several-models"
OWNERS = [ORG, "__samples__"]
WEEK = math.exp(-((60 / 800) ** 2 + 45 / 2000))
SEASON = math.exp(-((400 / 800) ** 2 + 300 / 2000))


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["several_models"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _typed(db, name, dist, params, unit):
    model = models_service.import_model(db, ORG, name, dist, unit=unit, params=params)
    return model.id


def _actuator(m, db, rate=None, parent=None):
    pos = m.create_position("Main-gear actuator", parent_id=parent)["id"]
    fatigue = _typed(db, "Fatigue", "weibull", [{"name": "alpha", "value": 800}, {"name": "beta", "value": 2}],
                     "Landings")
    seal = _typed(db, "Seal", "exponential", [{"name": "failure_rate", "value": 1 / 2000}], "Hours")
    f = m.link_position_model(pos, "model", fatigue, "assigned", None, "Fatigue")
    s = m.link_position_model(pos, "model", seal, "assigned", None, "Seal")
    m.use_position_model(pos, s["id"])
    if rate is not None:
        m.set_link_usage_rate(f["id"], rate)
    return pos


def _answer(m, db, pos, phases, name=None):
    made = pm.build_mission_rbd(m, db, OWNERS, set(), pos, ORG, name or phases[0]["name"])
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    g, mission = rm.save(graph, rm.LEGACY_ID, phases=phases)
    return made, g, ma.answers(db, OWNERS, g, mission, m=m, position_id=pos, today=m.today())


def test_both_models_count_in_series_through_the_rows_usage_rate(m, db):
    pos = _actuator(m, db, rate=60 / 45)  # landings per flight hour
    made, g, got = _answer(m, db, pos, [{"name": "Week", "duration": 45}])
    blocks = [n for n in g["nodes"] if n["type"] == "component"]
    assert len(blocks) == 2
    assert got["chance"]["value"] == pytest.approx(WEEK, abs=1e-6)  # 0.97227, was 0.97775 (seal alone)
    assert round(got["chance"]["value"], 5) == 0.97227
    said = " ".join(got["assumed"])
    assert "2 life models, combined in series" in said and "Fatigue (landings)" in said and "Seal (hours)" in said
    assert any("combined in series" in n for n in made["notes"])


def test_phases_counting_landings_need_no_rate(m, db):
    pos = _actuator(m, db)
    _, _, week = _answer(m, db, pos, [{"name": "Week", "duration": 45, "usage": {"Landings": 60}}])
    assert week["chance"]["value"] == pytest.approx(WEEK, abs=1e-6)
    _, _, season = _answer(m, db, pos, [{"name": "Season", "duration": 300, "usage": {"Landings": 400}}])
    assert season["chance"]["value"] == pytest.approx(SEASON, abs=1e-6)  # 0.67032
    assert round(season["chance"]["value"], 5) == 0.67032


def test_no_rate_and_no_counts_is_refused_in_words(m, db):
    from backend.services.rbd_analysis import AnalysisError

    pos = _actuator(m, db)
    with pytest.raises(AnalysisError, match="has a model in Landings"):
        _answer(m, db, pos, [{"name": "Week", "duration": 45}])


def test_two_models_for_every_failure_on_one_measure_are_alternatives_and_said(m, db):
    pos = m.create_position("Pump")["id"]
    a = _typed(db, "Design", "exponential", [{"name": "failure_rate", "value": 1 / 2000}], "Hours")
    b = _typed(db, "Field fit", "exponential", [{"name": "failure_rate", "value": 1 / 1000}], "Hours")
    m.link_position_model(pos, "model", a, "design", None, "Design")
    used = m.link_position_model(pos, "model", b, "fitted", None, "Field fit")
    m.use_position_model(pos, used["id"])
    _, g, got = _answer(m, db, pos, [{"name": "Run", "duration": 100}])
    assert len([n for n in g["nodes"] if n["type"] == "component"]) == 1
    assert got["chance"]["value"] == pytest.approx(math.exp(-100 / 1000), abs=1e-9)
    said = " ".join(got["assumed"])
    assert "Not counted: Design" in said and "alternative to Field fit" in said


def test_different_failure_modes_on_one_measure_compete(m, db):
    pos = m.create_position("Pump")["id"]
    seal = m.add_failure_mode(pos, "Seal leaks")["id"]
    bearing = m.add_failure_mode(pos, "Bearing wears")["id"]
    a = _typed(db, "Seal", "exponential", [{"name": "failure_rate", "value": 1 / 2000}], "Hours")
    b = _typed(db, "Bearing", "exponential", [{"name": "failure_rate", "value": 1 / 1000}], "Hours")
    m.link_position_model(pos, "model", a, "assigned", [seal], "Seal")
    m.link_position_model(pos, "model", b, "assigned", [bearing], "Bearing")
    _, _, got = _answer(m, db, pos, [{"name": "Run", "duration": 100}])
    assert got["chance"]["value"] == pytest.approx(math.exp(-100 / 2000 - 100 / 1000), abs=1e-9)


def test_a_mission_on_one_row_stays_on_that_row(m, db):
    pos = _actuator(m, db, rate=60 / 45)
    seal = next(x for x in m.position_models(pos) if x["name"] == "Seal")
    made = pm.build_mission_rbd(m, db, OWNERS, set(), pos, ORG, "Seal only", link_id=seal["id"])
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert len([n for n in graph["nodes"] if n["type"] == "component"]) == 1


def test_a_tree_block_with_two_models_is_two_blocks_in_series(m, db):
    gear = m.create_position("Main landing gear")["id"]
    _actuator(m, db, rate=60 / 45, parent=gear)
    other = m.create_position("Door", parent_id=gear)["id"]
    door = _typed(db, "Door", "exponential", [{"name": "failure_rate", "value": 1 / 5000}], "Hours")
    m.link_position_model(other, "model", door, "assigned", None, "Door")
    made, _, got = _answer(m, db, gear, [{"name": "Week", "duration": 45}])
    assert got["chance"]["value"] == pytest.approx(WEEK * math.exp(-45 / 5000), abs=1e-6)


def test_download_as_python_reproduces_the_week(m, db, tmp_path):
    from backend.services import rbds as rbds_service
    from backend.tests.test_rbd_export import _run

    pos = _actuator(m, db, rate=60 / 45)
    _, g, got = _answer(m, db, pos, [{"name": "Week", "duration": 45}])
    _, code = rbds_service.export_python(db, "Week", g, OWNERS)
    results, _ = _run(code, tmp_path)
    assert results["phased_mission"]["reliability"] == pytest.approx(WEEK, abs=1e-6)
