"""#987: a mission built from a position's tree is a copy, made once. After a position's model in use
changes, the mission says it's out of date (its figure is never called exact) until it's refreshed,
and a refresh gives each such block the model in use now, keeping the phases.

PS-2 (as test_mission_subassembly_kept): Pump A and Pump B, one of two will do, exponential MTBF
4,000 h; the Controller MTBF 20,000 h. Summer peak: 336 h needing both pumps, then 1,824 h needing
one. Pump A then gets a Weibull (alpha 9,000 h, beta 1.5) and it's put in use.
"""

import math

import pytest

from backend.maintenance import position_models as pm
from backend.services import mission_answers as ma
from backend.services import models as models_service
from backend.services import rbd_missions as rm
from backend.tests.test_mission_subassembly_kept import ORG, OWNERS, _ps2, db, m  # noqa: F401 - fixtures


def _weibull(db, name, alpha, beta):
    return models_service.import_model(db, ORG, name, "weibull", unit="Hours",
                                       params=[{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]).id


def _by_hand(ra, rb):
    """Both pumps for 336 h, then one of two to 2,160 h (each ages through both), times the controller."""
    both = ra(336) * rb(336)
    either = 1 - (1 - ra(2160) / ra(336)) * (1 - rb(2160) / rb(336))
    return both * either * math.exp(-2160 / 20000)


def _mission(m, db):
    top, _, a, _ = _ps2(m, db)
    made = pm.build_mission_rbd(m, db, OWNERS, set(), top, ORG, "Summer peak", tree=True)
    graph = db.rbds.find_one({"_id": made["rbd"]["id"]})["graph"]
    vote = next(n["id"] for n in graph["nodes"] if n["type"] == "knode")
    g, _ = rm.save(graph, rm.LEGACY_ID, phases=[
        {"name": "Peak fortnight", "duration": 336, "votes": {vote: 2}},
        {"name": "Shoulder", "duration": 1824, "votes": {vote: 1}}])
    db.rbds.update_one({"_id": made["rbd"]["id"]}, {"$set": {"graph": g}})
    return top, a, made["rbd"]["id"]


def _answers(m, db, top, rid):
    g = db.rbds.find_one({"_id": rid})["graph"]
    return g, ma.answers(db, OWNERS, g, rm.find(g, rm.LEGACY_ID), m=m, position_id=top, today=m.today())


def test_a_tree_mission_says_out_of_date_after_a_model_change_and_refresh_brings_it_up_to_date(m, db):  # noqa: F811
    exp = lambda t: math.exp(-t / 4000)  # noqa: E731
    wei = lambda t: math.exp(-((t / 9000) ** 1.5))  # noqa: E731
    top, a, rid = _mission(m, db)
    g, got = _answers(m, db, top, rid)
    assert pm.mission_out_of_date(m, db, OWNERS, set(), g) is None  # just built: up to date
    assert got["chance"]["value"] == pytest.approx(_by_hand(exp, exp), rel=1e-6)

    # Pump A's model in use is now a Weibull: the mission still flies the exponential, and says so.
    link = pm.link_saved(m, db, OWNERS, set(), a, "model", _weibull(db, "Pump A seal", 9000, 1.5))
    m.use_position_model(a, link["id"])
    stale = pm.mission_out_of_date(m, db, OWNERS, set(), g)
    assert stale is not None and [b["label"] for b in stale["blocks"]] == ["Pumping › Pump A"]
    assert stale["blocks"][0]["was"] == "Pump" and stale["blocks"][0]["now"] == "Pump A seal"
    assert "Refresh" in stale["text"]
    # The list marks it, and no figure is called exact.
    listed = [x for row in rm.position_missions(m, db, OWNERS, set(), [top]) for x in row["missions"]
              if row["rbd"] and row["rbd"]["id"] == rid]
    assert listed and listed[0]["out_of_date"]["blocks"][0]["label"] == "Pumping › Pump A"
    marked = rm.mark_out_of_date(dict(got, chance=dict(got["chance"])), stale, "chance")
    assert marked["chance"]["method"] == "out_of_date"

    # Refresh: Pump A's block takes the Weibull; the phases and the vote stay; the answer is exact again.
    out = pm.refresh_mission_rbd(m, db, OWNERS, set(), top, rid, ORG)
    assert out["refreshed"] == [{"label": "Pumping › Pump A", "was": "Pump", "now": "Pump A seal"}]
    g, got = _answers(m, db, top, rid)
    assert pm.mission_out_of_date(m, db, OWNERS, set(), g) is None
    assert [p["name"] for p in rm.find(g, rm.LEGACY_ID)["phases"]] == ["Peak fortnight", "Shoulder"]
    assert got["chance"]["method"] == "exact"
    assert got["chance"]["value"] == pytest.approx(_by_hand(wei, exp), rel=1e-6)
    assert got["chance"]["value"] == pytest.approx(0.78802, abs=1e-5)  # was 0.65706 on the old exponential


def test_refresh_refuses_a_mission_copied_from_an_rbd(m, db):  # noqa: F811
    from backend.maintenance.service import Invalid

    top, _, rid = _mission(m, db)
    db.rbds.update_one({"_id": rid}, {"$set": {"graph.mission_of.built_from": "copy"}})
    with pytest.raises(Invalid, match="nothing to refresh"):
        pm.refresh_mission_rbd(m, db, OWNERS, set(), top, rid, ORG)
