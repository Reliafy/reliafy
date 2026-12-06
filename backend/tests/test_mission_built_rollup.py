"""A product design's mission across its built items, and "renew this part" (#909).

The AG-3 drone of test_built_item_inherits_design: 0044 has nothing fitted (its figure is the design's
from-new one); 0007's spray pump (Weibull 400 h, 1.6) has 520 h on it. The roll-up flies the design's
mission on each item's copy from its own ages, with all of them together as the product (independent).
Renewing 0007's pump before the mission (a what-if on its Starting state) gives the from-new figure back,
and doesn't make the copy stop following the design."""

import pytest

from backend.maintenance import built_missions
from backend.routers import rbd_missions as router
from backend.services import rbd_missions as rm
from backend.services.access import AccessCtx
from backend.tests.test_built_item_inherits_design import (  # noqa: F401 - fixtures
    ORG, OWNERS, _answer, _build, _copy, _design, _set_phases, db, m)


def _ctx():
    return AccessCtx(user={"uid": ORG, "email": "a@x.com", "name": "A"}, uid=ORG, workspace="personal",
                     write_owner=ORG, read_owners=OWNERS, list_owners=ORG, share_fallback=False)


def _fleet(m, db, monkeypatch):
    monkeypatch.setattr(router, "maintenance_for", lambda *a, **k: m)
    top, ids, group, rid = _design(m, db)
    o44, _ = _build(m, db, top, "0044")
    o07, by = _build(m, db, top, "0007")
    hrs = m.add_point(o07["top_position_id"], "0007 flight hours", kind="counter", unit="hours")["id"]
    m.fit(by["Spray pump"], new_item={"name": "0007-SP"}, on="2025-06-02")
    m.record_reading(hrs, 0, at="2025-06-02T00:00")
    m.record_reading(hrs, 520, at=f"{m.today()}T00:00")
    return top, ids, group, rid, o44, o07, by


def _rollup(db, rid):
    rbd = router._rbd_or_404(db, rid, _ctx())[0]
    return router.built_rollup(db, _ctx(), rbd, rm.LEGACY_ID)


def test_each_built_items_figure_in_one_table(m, db, monkeypatch):
    top, ids, group, rid, o44, o07, by = _fleet(m, db, monkeypatch)
    design = _answer(m, db, db.rbds.find_one({"_id": rid}))["chance"]["value"]
    status, out = _rollup(db, rid)
    assert status == 200
    rows = {r["serial"]: r for r in out["items"]}
    assert set(rows) == {"0007", "0044"}
    a07 = _answer(m, db, _copy(db, o07["top_position_id"]))["chance"]["value"]
    a44 = _answer(m, db, _copy(db, o44["top_position_id"]))["chance"]["value"]
    assert out["design"]["chance"] == pytest.approx(design, rel=1e-12)
    assert rows["0044"]["chance"] == pytest.approx(a44, rel=1e-12) == pytest.approx(design, rel=1e-9)
    assert rows["0007"]["chance"] == pytest.approx(a07, rel=1e-12)
    assert rows["0007"]["chance"] < design - 1e-4
    assert rows["0007"]["start"] == "today" and rows["0007"]["renewed"] == []
    assert out["all_together"]["chance"] == pytest.approx(a07 * a44, rel=1e-12)
    assert out["all_together"]["note"] == router.ALL_TOGETHER_NOTE


def test_renew_this_part_is_a_what_if_on_the_starting_state(m, db, monkeypatch):
    top, ids, group, rid, o44, o07, by = _fleet(m, db, monkeypatch)
    design = _answer(m, db, db.rbds.find_one({"_id": rid}))["chance"]["value"]
    doc = _copy(db, o07["top_position_id"])
    pump = "p" + by["Spray pump"][:10]
    g, _ = rm.save(doc["graph"], rm.LEGACY_ID, setup={**doc["graph"][rm.SETUP_KEY], "renew": [pump]})
    db.rbds.update_one({"_id": doc["_id"]}, {"$set": {"graph": g}})
    doc = _copy(db, o07["top_position_id"])
    assert doc["graph"][rm.SETUP_KEY]["renew"] == [pump]
    assert not built_missions.edited(doc["graph"])  # still follows the design

    ans = _answer(m, db, doc)
    assert ans["chance"]["value"] == pytest.approx(design, rel=1e-9)
    assert any(a.startswith("Renewed before the mission (a what-if, nothing recorded): Spray pump") for a in ans["assumed"])
    assert next(r for r in ans["start_ages"] if r["block"] == pump)["renewed"] is True
    rows = {r["serial"]: r for r in _rollup(db, rid)[1]["items"]}
    assert rows["0007"]["chance"] == pytest.approx(design, rel=1e-9)
    assert rows["0007"]["renewed"] == ["Spray pump"]
    # Calculate from today takes it too (its phases and curve agree with the headline).
    state, notes, ages = router.as_today_state(_ctx().user, ORG, ORG, None, doc["graph"], rm.find(doc["graph"], rm.LEGACY_ID)["phases"])
    assert pump not in (state or {})

    # A change to the design's mission reaches the copy, and the item's renewal stays on it.
    _set_phases(db, rid, ids, group, landing=2)
    rm.position_missions(m, db, OWNERS, set(), [o07["top_position_id"]])
    doc = _copy(db, o07["top_position_id"])
    assert rm.find(doc["graph"], rm.LEGACY_ID)["phases"][1]["duration"] == 2
    assert doc["graph"][rm.SETUP_KEY]["renew"] == [pump]


def test_the_setup_takes_renew_and_stress_so_far():
    got = rm.parse_setup({"from": "today", "renew": ["b", "a", "a"], "stress_so_far": {"a": {"temp_C": 75}, "b": {}}})
    assert got["renew"] == ["a", "b"] and got["stress_so_far"] == {"a": {"temp_C": 75}}
    with pytest.raises(rm.MissionError):
        rm.parse_setup({"renew": "a"})
    with pytest.raises(rm.MissionError):
        rm.parse_setup({"stress_so_far": {"a": {"temp_C": [1]}}})
    state, notes = rm.starting_state({"a": {"age": 5}, "b": {"age": 7}}, {"renew": ["b"], "stress_so_far": {"a": {"t": 1}}},
                                     {"nodes": [{"id": "a", "data": {"label": "A"}}, {"id": "b", "data": {"label": "B"}}]})
    assert state == {"a": {"age": 5, "stress_so_far": {"t": 1}}}
    assert notes == ["Renewed before the mission (a what-if, nothing recorded): B start new."]


def test_the_roll_up_is_for_a_design_mission_only(m, db, monkeypatch):
    top, ids, group, rid, o44, o07, by = _fleet(m, db, monkeypatch)
    rbd = router._rbd_or_404(db, _copy(db, o07["top_position_id"])["_id"], _ctx())[0]
    assert router.built_rollup(db, _ctx(), rbd, rm.LEGACY_ID)[0] == 404
    monkeypatch.setattr(router, "maintenance_for", lambda *a, **k: None)
    assert _rollup(db, rid)[0] == 404
