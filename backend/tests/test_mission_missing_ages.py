"""A mission flown as today with ages missing says so where its figures are.

Four TR-90 haul trucks built from one design (test_item_meter_ages_its_parts): HT-03 has one 2,000 h meter
on the truck; HT-02 a meter on each part (11,800, 8,900, 12,000, 12,000 and 6,500 h); HT-04 only its
engine's; HT-01 none. Every truck without its hours showed 99.80%, the from-new figure, beside HT-02's
91.17%, and all four together counted them without a word."""

import pytest

from backend.maintenance import built_missions
from backend.services import mission_requests as missions
from backend.services import rbd_missions as rm
from backend.services.access import AccessCtx
from backend.tests.test_item_meter_ages_its_parts import (  # noqa: F401 - fixtures
    ORG, OWNERS, PARTS, TODAY, _answer, _item_at, _meter, _through, _truck, db, m)

HT02 = {"Engine": 11800, "Transmission": 8900, "Left wheel motor": 12000, "Right wheel motor": 12000,
        "Hydraulic pump": 6500}


def _ctx():
    return AccessCtx(user={"uid": ORG, "email": "a@x.com", "name": "A"}, uid=ORG, workspace="personal",
                     write_owner=ORG, read_owners=OWNERS, list_owners=ORG, share_fallback=False)


@pytest.fixture()
def fleet(m, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(missions, "maintenance_for", lambda *a, **k: m)
    out, _ = _truck(m, db)
    design = m.s.node(ORG, out["top_position_id"], "Position")["design_position_id"]
    trucks = {"HT-03": out["top_position_id"]}
    parts = {}
    for serial in ("HT-01", "HT-02", "HT-04"):
        made = built_missions.build_item(m, db, OWNERS, set(), design, serial, dry_run=False, date_unknown=True)
        trucks[serial] = made["top_position_id"]
        parts[serial] = {r["path"].split(" › ")[-1]: r["id"] for r in made["positions"]}
    _meter(m, _item_at(m, trucks["HT-03"])["id"], 2000)

    def hours(serial, part, value):
        point = m.add_point(parts[serial][part], "Hour meter", kind="counter", unit="hours")
        m.record_reading(point["id"], value, on=TODAY)

    for part, value in HT02.items():
        hours("HT-02", part, value)
    hours("HT-04", "Engine", 9500)
    rbd = missions.readable_rbd(db, db.rbds.find_one({"graph.mission_of.position_id": design})["_id"], _ctx())
    status, rolled = missions.built_rollup(db, _ctx(), rbd, rm.LEGACY_ID)
    assert status == 200
    return trucks, parts, rolled


def test_the_table_says_which_items_count_parts_as_new(fleet):
    _, _, rolled = fleet
    rows = {r["serial"]: r for r in rolled["items"]}
    assert rows["HT-03"]["chance"] == pytest.approx(_through(2000), rel=1e-9)
    assert round(rows["HT-02"]["chance"], 5) == 0.91167
    assert "taken_as_new" not in rows["HT-02"] and "taken_as_new" not in rows["HT-03"]
    assert rows["HT-01"]["no_ages"] is True and set(rows["HT-01"]["taken_as_new"]) == set(PARTS)
    # Some ages read and some not: still as today, with the ones that weren't.
    assert not rows["HT-04"].get("no_ages") and rows["HT-04"]["parts"] == 5
    assert set(rows["HT-04"]["taken_as_new"]) == set(PARTS) - {"Engine"}
    assert set(rolled["all_together"]["taken_as_new"]) == {"HT-01", "HT-04"}


def test_each_items_weakest_part_is_its_mission_pages(fleet, m, db):  # noqa: F811
    trucks, _, rolled = fleet
    rows = {r["serial"]: r for r in rolled["items"]}
    # By hand, each part's fall in the failure probability if it never failed: the transmission (0.97156
    # through the week) and the pump (0.97167) are HT-02's two weakest.
    assert rows["HT-02"]["weakest"]["label"] == "Transmission"
    assert 0.3 < rows["HT-02"]["weakest"]["share"] < 0.35
    # The pump is level with it: the top few come beside it, so both can be named (30.2% and 30.1%).
    assert rows["HT-02"]["drivers"][0] == rows["HT-02"]["weakest"]
    assert [d["label"] for d in rows["HT-02"]["drivers"]][:2] == ["Transmission", "Hydraulic pump"]
    assert rows["HT-02"]["drivers"][0]["share"] - rows["HT-02"]["drivers"][1]["share"] < 0.01
    assert rows["HT-03"]["weakest"]["label"] == "Hydraulic pump"


def test_starting_ages_say_where_a_reading_goes(fleet, m, db):  # noqa: F811
    trucks, parts, _ = fleet
    rows = {r["label"]: r for r in _answer(m, db, trucks["HT-04"])["start_ages"]}
    assert rows["Engine"]["position"] == {"id": parts["HT-04"]["Engine"], "name": "Engine"}
    assert rows["Engine"]["counter"]["reading"] == 9500 and rows["Engine"]["counter"]["read_on"] == TODAY
    assert rows["Hydraulic pump"]["position"]["id"] == parts["HT-04"]["Hydraulic pump"]
    assert "counter" not in rows["Hydraulic pump"]
    # A counter there with no reading yet is named, so its first reading goes on it.
    point = m.add_point(parts["HT-04"]["Hydraulic pump"], "Pump hours", kind="counter", unit="hours")
    row = {r["label"]: r for r in _answer(m, db, trucks["HT-04"])["start_ages"]}["Hydraulic pump"]
    assert row["age"] is None and row["counter"]["id"] == point["id"] and row["counter"]["reading"] is None


def test_an_hour_meter_at_zero_has_been_read(fleet, m, db):  # noqa: F811
    trucks, _, _ = fleet
    _meter(m, _item_at(m, trucks["HT-01"])["id"], 0)
    got = _answer(m, db, trucks["HT-01"])
    assert got["chance"]["value"] == pytest.approx(_through(0), rel=1e-9)
    assert not got["setup"].get("no_ages")
