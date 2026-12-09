"""A mission built from its positions before the tree said which are redundant follows the tree once it does.

The PS-2 duplex skid: Pump A and Pump B (exponential, MTBF 4,000 h, either will do) and a controller
(exponential, MTBF 20,000 h). A mission "Built from its positions" added before any redundancy set
existed put its blocks in series (both pumps needed) and said so. Then the tree was told "1 of 2"
(as Make an RBD from this structure does), but the mission kept showing its series figure, 30.5%
over 2,160 h, as its headline. "Built from its positions" promises the tree's wiring, so the
mission now takes it.

By hand, a pump survives 2,160 h with e^-0.54 = 0.58275 and the controller with e^-0.108 = 0.89763:
* in series (the old figure): 0.58275^2 x 0.89763 = 0.30483;
* either pump will do: (1 - (1 - 0.58275)^2) x 0.89763 = 0.74136;
* Summer peak, both pumps for the 336 h peak fortnight, then either for 1,824 h: 0.65706.
"""

import math

import mongomock
import pytest

from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service
from backend.services import rbd_missions as rm

ORG = "org-mission-follows-tree"
OWNERS = [ORG]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod

    d = mongomock.MongoClient()["mission_follows_tree"]
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _exp_model(db, name, mtbf):
    return models_service.import_model(db, ORG, name, "exponential", unit="Hours",
                                       params=[{"name": "failure_rate", "value": 1 / mtbf}]).id


def _skid(m, db):
    top = m.create_position("PS-2 duplex skid")["id"]
    pump = _exp_model(db, "Pump", 4000)
    ids = {n: m.create_position(n, parent_id=top)["id"] for n in ("Pump A", "Pump B", "Controller")}
    pm.link_saved(m, db, OWNERS, set(), ids["Pump A"], "model", pump)
    pm.link_saved(m, db, OWNERS, set(), ids["Pump B"], "model", pump)
    pm.link_saved(m, db, OWNERS, set(), ids["Controller"], "model", _exp_model(db, "Controller", 20000))
    return top, ids


def _summer(m, db, top):
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Summer", tree=True,
                                setup={"from": "new", "clock": "operating"}, length={"value": 2160, "unit": "hours"})
    return made, db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]


def _chance(db, graph, phases=None):
    return rm.analyze(db, OWNERS, graph, phases if phases is not None else graph["phases"])["reliability"]


def _hand(t_both=0.0, t_either=2160.0):
    p = lambda t: math.exp(-t / 4000)  # noqa: E731
    ctl = math.exp(-(t_both + t_either) / 20000)
    # Both needed for t_both, then either for t_either: both survive the peak, then 1 of 2 for the rest.
    return ctl * p(t_both) ** 2 * (1 - (1 - p(t_either)) ** 2)


def test_built_before_the_tree_says_it_is_in_series_and_says_so(m, db):
    top, _ = _skid(m, db)
    made, graph = _summer(m, db, top)
    assert "placed in series" in made["series_warning"]
    assert _chance(db, graph) == pytest.approx(0.30483, abs=5e-5)
    # The tree still says nothing: nothing to follow.
    assert pm.follow_tree_redundancy(m, db, OWNERS, set(), graph) is None


def test_once_the_tree_says_1_of_2_the_mission_follows_it(m, db):
    top, ids = _skid(m, db)
    _, graph = _summer(m, db, top)
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    wired, sets = pm.follow_tree_redundancy(m, db, OWNERS, set(), graph)
    assert sets == ["Pumps, either will do, 1 of 2 needed"]
    assert "built_in_series" not in wired["mission_of"] and rm.series_warning(wired) is None
    assert wired["mission_name"] == "Summer" and wired["phases"] == graph["phases"]
    assert _chance(db, wired) == pytest.approx(0.74136, abs=5e-5) == pytest.approx(_hand(), abs=5e-5)
    got = rm.analyze(db, OWNERS, wired, wired["phases"])
    assert "series_warning" not in got and got["notes"][0].startswith("Wired as the tree says: Pumps, either will do")
    # Followed once: nothing more to follow.
    assert pm.follow_tree_redundancy(m, db, OWNERS, set(), wired) is None


def test_summer_peak_on_the_followed_wiring_is_0_65706(m, db):
    top, ids = _skid(m, db)
    _, graph = _summer(m, db, top)
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    wired, _ = pm.follow_tree_redundancy(m, db, OWNERS, set(), graph)
    vote = next(n["id"] for n in wired["nodes"] if n["type"] == "knode")
    phases = [{"name": "Peak fortnight", "duration": 336, "votes": {vote: 2}},
              {"name": "Shoulder", "duration": 1824}]
    assert _chance(db, wired, phases) == pytest.approx(0.65706, abs=5e-5)
    assert _hand(336, 1824) == pytest.approx(0.65706, abs=5e-5)


def test_a_mission_rewired_by_hand_is_left_as_it_is(m, db):
    top, ids = _skid(m, db)
    _, graph = _summer(m, db, top)
    blocks = [n["id"] for n in graph["nodes"] if n["type"] == "component"]
    ins = next(n["id"] for n in graph["nodes"] if n["type"] == "input")
    outs = next(n["id"] for n in graph["nodes"] if n["type"] == "output")
    by_hand = {**graph, "edges": [{"source": s, "target": t} for b in blocks for s, t in ((ins, b), (b, outs))]}
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    assert pm.follow_tree_redundancy(m, db, OWNERS, set(), by_hand) is None


def test_the_mission_routes_save_the_followed_wiring(m, db, monkeypatch):
    """The answers (REST and MCP) and the mission's page read it wired as the tree says, saved."""
    from backend.services import mission_requests as router
    from backend.schema import Rbd
    from backend.services import rbds as rbds_service
    from backend.services.access import AccessCtx

    top, ids = _skid(m, db)
    made, _ = _summer(m, db, top)
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    monkeypatch.setattr(router, "maintenance_for", lambda *a, **k: m)
    ctx = AccessCtx(user={"uid": ORG}, uid=ORG, workspace="personal", write_owner=ORG, read_owners=OWNERS,
                    list_owners=ORG, share_fallback=False)
    rbd = rbds_service.from_doc(Rbd, db.rbds.find_one({"_id": made["rbd"]["id"]}))
    status, out = router.mission_answers_for(db, ctx, rbd, rm.LEGACY_ID)
    assert status == 200
    assert out["chance"]["value"] == pytest.approx(0.74136, abs=5e-5)
    assert not out.get("series_warning")
    assert any(a.startswith("Wired as the tree says") for a in out["assumed"])
    saved = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert saved["mission_of"]["wired_from_tree"] == ["Pumps, either will do, 1 of 2 needed"]
    assert any(n["type"] == "knode" for n in saved["nodes"])


def test_a_frame_marked_never_failing_after_the_mission_is_working_in_its_answers(m, db, monkeypatch):
    """The skid's base frame marked Doesn't fail (always works) after the summer mission was added:
    the answers come out (the frame is Working, saved on the mission), not "Base frame needs a life
    model", the skid's 0.74136 over 2,160 h with either pump, as without a frame."""
    from backend.services import mission_requests as router
    from backend.schema import Rbd
    from backend.services import rbds as rbds_service
    from backend.services.access import AccessCtx

    top, ids = _skid(m, db)
    frame = m.create_position("Base frame", parent_id=top)["id"]
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    made, _ = _summer(m, db, top)
    monkeypatch.setattr(router, "maintenance_for", lambda *a, **k: m)
    ctx = AccessCtx(user={"uid": ORG}, uid=ORG, workspace="personal", write_owner=ORG, read_owners=OWNERS,
                    list_owners=ORG, share_fallback=False)
    rbd = rbds_service.from_doc(Rbd, db.rbds.find_one({"_id": made["rbd"]["id"]}))
    status, out = router.mission_answers_for(db, ctx, rbd, rm.LEGACY_ID)
    assert status == 200 and (out.get("chance") or {}).get("value") is None, out
    assert "Base frame" in str(out)
    pm.set_never_fails(m, db, frame, True)
    rbd = rbds_service.from_doc(Rbd, db.rbds.find_one({"_id": made["rbd"]["id"]}))
    status, out = router.mission_answers_for(db, ctx, rbd, rm.LEGACY_ID)
    assert status == 200
    assert out["chance"]["value"] == pytest.approx(0.74136, abs=5e-5)
    saved = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    fb = next(n for n in saved["nodes"] if (n.get("data") or {}).get("label") == "Base frame")
    assert fb["data"]["state"] == "working"


def test_a_saved_model_edited_after_the_mission_was_worked_out_is_said_not_hidden(m, db):
    """The pump's supplier figure edited (a new version) after the summer mission was worked out: the
    mission keeps its figure, marked as from the earlier version, until it's worked out again. Any
    other change (a phase's length) drops it, as before."""
    from backend.services import rbds as rbds_service

    top, ids = _skid(m, db)
    m.create_group("Pumps, either will do", [ids["Pump A"], ids["Pump B"]], k=1)
    made, graph = _summer(m, db, top)
    rid = made["rbd"]["id"]
    graph = rbds_service.get_rbd(db, rid, OWNERS).graph
    mission = rm.find(graph, rm.LEGACY_ID)
    result = rm.analyze(db, OWNERS, graph, mission["phases"])
    results = {rm.LEGACY_ID: rm.result_record(graph, mission["phases"], result)}
    assert rm.summary(graph, mission, results)["result"].get("models_changed") is None

    pump = next(n for n in graph["nodes"] if (n.get("data") or {}).get("label") == "Pump A")["data"]["model"]["modelId"]
    models_service.update_params(db, pump, ORG, "exponential", [{"name": "failure_rate", "value": 1 / 5000}], "hours")
    graph = rbds_service.get_rbd(db, rid, OWNERS).graph
    got = rm.summary(graph, rm.find(graph, rm.LEGACY_ID), results)["result"]
    assert got["models_changed"] == ["Pump"] and got["reliability"] == pytest.approx(result["reliability"])
    # A phase changed as well: the old figure no longer stands for this mission at all.
    longer = [{**p, "duration": p["duration"] * 2} for p in mission["phases"]]
    assert "result" not in rm.summary(graph, {**mission, "phases": longer}, results)


def _truck(m, db):
    """FLT-J01's TR-90 truck: engine, transmission, hydraulic pump and two wheel motors marked on the tree
    "No, both needed" (an all-needed set, k = n, as #1416 stores it)."""
    top = m.create_position("HT-02 haul truck")["id"]
    ids = {n: m.create_position(n, parent_id=top)["id"]
           for n in ("Engine", "Transmission", "Hydraulic pump", "Wheel motor 1", "Wheel motor 2")}
    for n, mtbf in (("Engine", 14000), ("Transmission", 12000), ("Hydraulic pump", 9000),
                    ("Wheel motor 1", 20000), ("Wheel motor 2", 20000)):
        pm.link_saved(m, db, OWNERS, set(), ids[n], "model", _exp_model(db, n, mtbf))
    return top, ids


def test_an_all_needed_set_on_the_tree_is_a_redundancy_answer(m, db):
    """FLT-J01: the mission warned "the tree doesn't say which positions are redundant" though the
    tree marked the wheel motors All needed. That set is the answer: no warning, and the figure is
    every block needed (the series figure is right here)."""
    top, ids = _truck(m, db)
    m.create_group("Wheel motors", [ids["Wheel motor 1"], ids["Wheel motor 2"]], k=2)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Week", tree=True,
                                setup={"from": "new", "clock": "operating"}, length={"value": 140, "unit": "hours"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    assert made["series_warning"] is None
    assert rm.series_warning(graph) is None
    rate = 1 / 14000 + 1 / 12000 + 1 / 9000 + 2 / 20000
    assert _chance(db, graph) == pytest.approx(math.exp(-140 * rate), rel=1e-9)


def test_a_mission_saved_before_with_the_flag_stops_warning_once_the_set_is_on_its_blocks(m, db):
    """One already saved with the old flag (tst's FLT-J01 truck): its blocks carry the all-needed mark,
    so the warning reads that and stays quiet."""
    top, ids = _truck(m, db)
    m.create_group("Wheel motors", [ids["Wheel motor 1"], ids["Wheel motor 2"]], k=2)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Week", tree=True,
                                setup={"from": "new", "clock": "operating"}, length={"value": 140, "unit": "hours"})
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    old = {**graph, "mission_of": {**graph["mission_of"], "built_in_series": True}}
    assert rm.series_warning(old) is None


def test_with_no_set_at_all_it_still_warns(m, db):
    top, ids = _truck(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Week", tree=True,
                                setup={"from": "new", "clock": "operating"}, length={"value": 140, "unit": "hours"})
    assert "placed in series" in made["series_warning"]
