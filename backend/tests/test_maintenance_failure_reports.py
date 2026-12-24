"""Reliafy Maintenance: failure reports (the loop from a failure to its closure).
Filing at a position with the fitted item kept as a snapshot, the list by a
position and everything inside it (or a location, an item, a part), the status
rules, corrective actions, the verification and the repeat check, the tree
roll-up, photos, the routes and the MCP area."""

from backend.maintenance import runtime as maintenance_runtime
import mongomock
import pytest

from backend.maintenance import service as service_mod
from backend.maintenance.projectors.failure_reports import _ACTION_FIELDS
from backend.maintenance.service import PROJECTORS, Invalid, LimitReached, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_mcp import _do, _get, _list, _ok, _session
from backend.tests.test_maintenance_mcp import env  # noqa: F401

ORG = "user-fr"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _plant(m):
    """Plant › Area › Pump (with an item fitted) and Plant › Other area › Fan; the
    Area is at Building (inside Site), so the Pump is there by inheritance."""
    site = m.create_location("Site")["id"]
    building = m.create_location("Building", parent_id=site)["id"]
    plant = m.create_position("Plant")["id"]
    area = m.create_position("Area", parent_id=plant, location_id=building)["id"]
    pump = m.create_position("Pump", parent_id=area)["id"]
    other = m.create_position("Other area", parent_id=plant)["id"]
    fan = m.create_position("Fan", parent_id=other)["id"]
    m.fit(pump, new_item={"name": "Pump unit 7", "serial": "MU-7"}, on="2025-01-01")
    item = m.position(pump)["fitted"]["item"]["id"]
    return {"site": site, "building": building, "plant": plant, "area": area, "pump": pump, "other": other,
            "fan": fan, "item": item}


def _file(m, pid, title="Seal leaking", **more):
    return m.file_failure_report(pid, title, **more)


# ---- filing ------------------------------------------------------------------------------

def test_filing_defaults_today_the_fitted_item_and_a_mode_in_words(m):
    ids = _plant(m)
    r = _file(m, ids["pump"], failure_mode_text="Seal worn", consequence="operational", found_by="Sam", by="Sam")
    assert r["label"] == "FR-1" and r["number"] == 1 and r["status"] == "reported"
    assert r["occurred_on"] == m.today() == r["filed_on"]
    assert r["item"] == {"id": ids["item"], "name": "Pump unit 7", "serial": "MU-7", "part": None,
                         "item_class": None, "exists": True}
    assert r["failure_mode"]["text"] == "Seal worn" and r["failure_mode"]["ad_hoc"] is True
    assert [fm["text"] for fm in m.position(ids["pump"])["failure_modes"]] == ["Seal worn"]
    assert r["position"] == {"id": ids["pump"], "name": "Pump",
                             "path": [{"id": ids["plant"], "name": "Plant"}, {"id": ids["area"], "name": "Area"}]}
    assert r["history"] == [{"at": r["history"][0]["at"], "by": "Sam", "change": "Reported"}]
    assert r["history"][0]["at"].endswith("+00:00")
    assert r["can"] == {"close": False, "without_check": True,
                        "reasons": ["Record a verification first: did the corrective action work?"]}
    assert r["open_actions"] == 0 and r["actions"] == [] and r["investigation"] is None
    # The same words name the same mode; the next report is FR-2, by the acting uid when nobody is named.
    again = _file(m, ids["pump"], "Leaking again", failure_mode_text="seal  worn")
    assert again["label"] == "FR-2" and again["failure_mode"]["id"] == r["failure_mode"]["id"]
    assert again["history"][0]["by"] == "tester"
    # By id too; a mode on another position is refused.
    by_id = _file(m, ids["pump"], "Third", failure_mode_id=r["failure_mode"]["id"])
    assert by_id["failure_mode"]["id"] == r["failure_mode"]["id"]
    with pytest.raises(Invalid, match="not this position"):
        _file(m, ids["fan"], "Wrong", failure_mode_id=r["failure_mode"]["id"])


def test_the_item_is_given_or_the_one_fitted_that_day_or_none(m):
    ids = _plant(m)
    # Nothing fitted at the fan: no item.
    assert _file(m, ids["fan"], "Belt snapped")["item"] is None
    # The pump's item went in on 2025-01-01: a failure before that has no item.
    assert _file(m, ids["pump"], "Old failure", occurred_on="2024-06-01")["item"] is None
    assert _file(m, ids["pump"], "Recent", occurred_on="2025-06-01")["item"]["id"] == ids["item"]
    # An item named explicitly, even one not fitted here.
    spare = m.create_item("Spare pump", serial="SP-1")["id"]
    assert _file(m, ids["fan"], "Spare failed on test", item_id=spare)["item"]["serial"] == "SP-1"
    with pytest.raises(NotFound):
        _file(m, ids["fan"], "Ghost", item_id="nope")
    with pytest.raises(Invalid, match="future"):
        _file(m, ids["fan"], "Tomorrow", occurred_on="2199-01-01")
    with pytest.raises(Invalid, match="required"):
        _file(m, ids["fan"], "")
    with pytest.raises(Invalid, match="consequence"):
        _file(m, ids["fan"], "Bad", consequence="severe")
    m.retire_position(ids["fan"])
    with pytest.raises(Invalid, match="retired"):
        _file(m, ids["fan"], "Gone")


def test_the_age_at_failure_is_on_the_report_the_item_and_the_position(m):
    """The item stays fitted after its failure is reported: its page said "still fitted" and no
    page said how long it had lasted."""
    pump = m.create_position("Dosing pump A", tag="DP-1A")["id"]
    m.fit(pump, new_item={"name": "Diaphragm pump", "serial": "GD41505"}, on="2024-08-19")
    item = m.position(pump)["fitted"]["item"]["id"]
    assert all("failed" not in h for h in m.item(item)["history"])
    r = m.file_failure_report(pump, "Diaphragm split", occurred_on="2025-12-13")
    assert r["life_data"]["life"] == {"x": 481, "from": "2024-08-19"}
    (h,) = m.item(item)["history"]
    assert h["to"] is None  # still fitted, and failed
    assert h["failed"] == {"on": "2025-12-13", "x": 481, "from": "2024-08-19", "report": {"id": r["id"], "label": r["label"]}}
    assert m.position(pump)["open_failure_reports"] == [
        {"id": r["id"], "label": r["label"], "title": "Diaphragm split", "status": "reported", "occurred_on": "2025-12-13"}]
    # How it failed, once the report says: what a replacement's form starts from.
    m.update_failure_report(r["id"], failure_mode_text="Diaphragm split")
    mode = m.position(pump)["open_failure_reports"][0]["failure_mode"]
    assert mode["text"] == "Diaphragm split" and mode["id"] in [x["id"] for x in m.position(pump)["failure_modes"]]
    # Not a failure after all: the item's page and the position say so.
    m.set_failure_report_status(r["id"], "rejected", note="A blocked strainer")
    assert "failed" not in m.item(item)["history"][0]
    assert m.position(pump)["open_failure_reports"] == []


def test_the_item_snapshot_survives_a_later_fitment_change(m):
    ids = _plant(m)
    part = m.create_part("P-1234", "Etanorm 50-200", manufacturer="KSB")["id"]
    cls = m.create_item_class("Centrifugal pump")["id"]
    m.assign_item_class(part, cls)  # the item's class comes through its part
    m.set_item_part(ids["item"], part)
    r = _file(m, ids["pump"], "Seal leaking")
    assert r["item"]["part"] == {"id": part, "part_number": "P-1234", "name": "Etanorm 50-200"}
    assert r["item"]["item_class"] == {"id": cls, "name": "Centrifugal pump"}
    # Replace the item: the report still says what was there.
    m.remove(ids["pump"], on=m.today(), reason="planned")
    m.fit(ids["pump"], new_item={"name": "Pump unit 8", "serial": "MU-8"})
    again = m.failure_report(r["id"])
    assert again["item"]["id"] == ids["item"] and again["item"]["serial"] == "MU-7"
    assert again["item"]["part"]["part_number"] == "P-1234" and again["item"]["exists"] is True
    node = m.s.node(ORG, r["id"])
    assert node["item_serial"] == "MU-7" and node["part_id"] == part and node["item_class_id"] == cls
    assert [i["id"] for i in m.s.out(ORG, r["id"], "INVOLVES")] == [ids["item"]]
    # The list's rows carry the part, and part_id filters on the snapshot.
    rows = m.failure_reports(part_id=part)
    assert [x["id"] for x in rows["reports"]] == [r["id"]]
    assert rows["reports"][0]["part"] == {"id": part, "part_number": "P-1234"}
    assert rows["reports"][0]["item"] == {"id": ids["item"], "name": "Pump unit 7", "serial": "MU-7"}
    assert m.failure_reports(part_id="nope")["total"] == 0
    # Changing the item through update takes the snapshot again (and moves the edge).
    new_item = m.position(ids["pump"])["fitted"]["item"]["id"]
    changed = m.update_failure_report(r["id"], item_id=new_item)
    assert changed["item"]["serial"] == "MU-8" and changed["item"]["part"] is None
    assert changed["history"][-1]["change"] == "Changed the item: Pump unit 7 → Pump unit 8"
    assert [i["id"] for i in m.s.out(ORG, r["id"], "INVOLVES")] == [new_item]
    cleared = m.update_failure_report(r["id"], item_id=None)
    assert cleared["item"] is None and m.s.out(ORG, r["id"], "INVOLVES") == []


def test_updating_a_reports_own_fields(m):
    ids = _plant(m)
    r = _file(m, ids["pump"], "Seal leaking", failure_mode_text="Seal worn")
    out = m.update_failure_report(r["id"], title="Seal leaking badly", consequence="safety", occurred_on="2026-10-01",
                                  found_by="Ana", description="Oil on the floor", by="Ana")
    assert (out["title"], out["consequence"], out["occurred_on"], out["found_by"]) == (
        "Seal leaking badly", "safety", "2026-10-01", "Ana")
    assert out["history"][-1] == {"at": out["history"][-1]["at"], "by": "Ana",
                                  "change": f"Changed what happened: Seal leaking → Seal leaking badly; when: {m.today()} → 2026-10-01; "
                                            "who found it: not said → Ana; the consequence: not said → safety; the details"}
    # Written over: the words it had stay in the history. Added to: only what's new is.
    out = m.update_failure_report(r["id"], description="Oil and water on the floor")
    assert out["history"][-1]["change"] == "Changed the details, which were: Oil on the floor"
    out = m.update_failure_report(r["id"], description="Oil and water on the floor. Stopped at 06:40")
    assert out["history"][-1]["change"] == "Changed the details, adding: Stopped at 06:40"
    # The mode in other words: a new ad-hoc mode; '' clears it; the same value again changes nothing.
    other = m.update_failure_report(r["id"], failure_mode_text="Impeller cracked")
    assert other["failure_mode"]["text"] == "Impeller cracked" and len(other["history"]) == 5
    assert [x["id"] for x in m.s.out(ORG, r["id"], "FOUND")] == [other["failure_mode"]["id"]]
    none = m.update_failure_report(r["id"], failure_mode_id=None)
    assert none["failure_mode"] is None and m.s.out(ORG, r["id"], "FOUND") == []
    same = m.update_failure_report(r["id"], title="Seal leaking badly")
    assert len(same["history"]) == len(none["history"])
    with pytest.raises(Invalid, match="own fields"):
        m.update_failure_report(r["id"], notes="nope")
    with pytest.raises(Invalid, match="not both"):
        m.update_failure_report(r["id"], failure_mode_id="x", failure_mode_text="y")


# ---- listing -----------------------------------------------------------------------------

def test_a_list_shows_reports_below_with_their_level(m):
    ids = _plant(m)
    at_pump = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-10-01")
    at_area = _file(m, ids["area"], "Area flooded", occurred_on="2026-10-02")
    at_fan = _file(m, ids["fan"], "Belt snapped", occurred_on="2026-10-03")
    from_root = m.failure_reports(position_id=ids["plant"])
    assert from_root["total"] == 3 and from_root["scope"] == {"kind": "position", "id": ids["plant"], "name": "Plant",
                                                              "positions": 5}
    assert {r["id"]: r["level"] for r in from_root["reports"]} == {
        at_pump["id"]: ["Area", "Pump"], at_area["id"]: ["Area"], at_fan["id"]: ["Other area", "Fan"]}
    from_area = m.failure_reports(position_id=ids["area"])
    assert [r["id"] for r in from_area["reports"]] == [at_area["id"], at_pump["id"]]  # newest first
    assert {r["id"]: r["level"] for r in from_area["reports"]} == {at_pump["id"]: ["Pump"], at_area["id"]: []}
    # A sibling sees nothing of the pump's; the position alone with below false.
    assert m.failure_reports(position_id=ids["other"])["total"] == 1
    alone = m.failure_reports(position_id=ids["area"], below=False)
    assert [r["id"] for r in alone["reports"]] == [at_area["id"]] and alone["scope"]["positions"] == 1
    assert m.failure_reports(position_id=ids["pump"], below="0")["total"] == 1
    # A position carried by the item fitted there counts as inside, as the tree nests it.
    turbo = m.create_position("Turbo", parent_id=ids["item"])["id"]
    at_turbo = _file(m, turbo, "Turbo seized", occurred_on="2026-10-04")
    rows = m.failure_reports(position_id=ids["pump"])
    assert {r["id"]: r["level"] for r in rows["reports"]} == {at_pump["id"]: [], at_turbo["id"]: ["Pump unit 7", "Turbo"]}
    assert m._report_scope(ids["pump"]) == [ids["pump"], turbo]
    with pytest.raises(Invalid, match="One scope"):
        m.failure_reports(position_id=ids["pump"], location_id=ids["site"])
    with pytest.raises(NotFound):
        m.failure_reports(position_id="nope")


def test_a_list_by_location_item_and_the_whole_workspace(m):
    ids = _plant(m)
    at_pump = _file(m, ids["pump"], "Seal leaking")
    at_fan = _file(m, ids["fan"], "Belt snapped")
    # The pump is at the building by inheritance (its area is); the fan is nowhere.
    by_site = m.failure_reports(location_id=ids["site"])
    assert [r["id"] for r in by_site["reports"]] == [at_pump["id"]]
    assert by_site["scope"] == {"kind": "location", "id": ids["site"], "name": "Site", "positions": 2}
    assert by_site["reports"][0]["level"] == ["Plant", "Area", "Pump"]  # no root: the whole path
    assert m.failure_reports(location_id=ids["building"])["total"] == 1
    by_item = m.failure_reports(item_id=ids["item"])
    assert [r["id"] for r in by_item["reports"]] == [at_pump["id"]] and by_item["scope"]["kind"] == "item"
    whole = m.failure_reports()
    assert {r["id"] for r in whole["reports"]} == {at_pump["id"], at_fan["id"]}
    assert whole["scope"] == {"kind": "workspace", "id": None, "name": None, "positions": 5}


def test_filters_sort_pagination_and_counts(m):
    ids = _plant(m)
    a = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-10-01", consequence="operational",
              failure_mode_text="Seal worn", found_by="Sam")
    b = _file(m, ids["pump"], "Bearing noisy", occurred_on="2026-10-05", consequence="safety",
              failure_mode_text="Bearing worn")
    c = _file(m, ids["fan"], "Belt snapped", occurred_on="2026-10-03", description="The drive belt went")
    d = _file(m, ids["fan"], "Not a failure", occurred_on="2026-10-04")
    m.set_failure_report_status(b["id"], "investigating")
    m.set_failure_report_status(d["id"], "rejected", note="A planned stop")
    root = ids["plant"]
    every = m.failure_reports(position_id=root)
    assert every["counts"] == {"reported": 2, "investigating": 1, "corrective_action": 0, "verifying": 0,
                               "closed": 0, "rejected": 1, "no_fault_found": 0, "open": 3}
    assert [r["label"] for r in every["reports"]] == ["FR-2", "FR-4", "FR-3", "FR-1"]
    assert [r["label"] for r in m.failure_reports(position_id=root, status="open")["reports"]] == [
        "FR-2", "FR-3", "FR-1"]
    assert [r["label"] for r in m.failure_reports(position_id=root, status="rejected")["reports"]] == ["FR-4"]
    assert [r["label"] for r in m.failure_reports(position_id=root, status="all")["reports"]] == every and True or \
        len(m.failure_reports(position_id=root, status="all")["reports"]) == 4
    # Counts are over the other filters, not the status.
    by_mode = m.failure_reports(position_id=root, failure_mode_id=a["failure_mode"]["id"], status="open")
    assert by_mode["counts"]["open"] == 1 and [r["id"] for r in by_mode["reports"]] == [a["id"]]
    assert [r["id"] for r in m.failure_reports(position_id=root, consequence="safety")["reports"]] == [b["id"]]
    assert [r["label"] for r in m.failure_reports(position_id=root, since="2026-10-03", until="2026-10-04")["reports"]
            ] == ["FR-4", "FR-3"]
    assert [r["id"] for r in m.failure_reports(q="drive belt")["reports"]] == [c["id"]]  # the description
    assert [r["id"] for r in m.failure_reports(q="sam")["reports"]] == [a["id"]]  # who found it
    assert [r["id"] for r in m.failure_reports(q="bearing worn")["reports"]] == [b["id"]]  # the mode
    assert {r["id"] for r in m.failure_reports(q="FAN")["reports"]} == {c["id"], d["id"]}  # the position
    assert [r["label"] for r in m.failure_reports(position_id=root, sort="oldest")["reports"]] == [
        "FR-1", "FR-3", "FR-4", "FR-2"]
    assert [r["label"] for r in m.failure_reports(position_id=root, sort="status")["reports"]] == [
        "FR-3", "FR-1", "FR-2", "FR-4"]  # reported (newest first), investigating, rejected
    assert [r["label"] for r in m.failure_reports(position_id=root, sort="consequence")["reports"]] == [
        "FR-2", "FR-1", "FR-4", "FR-3"]  # safety, operational, then not said
    assert [r["label"] for r in m.failure_reports(position_id=root, sort="position")["reports"]] == [
        "FR-2", "FR-1", "FR-4", "FR-3"]  # Area › Pump before Other area › Fan
    page = m.failure_reports(position_id=root, limit=2, offset=1)
    assert [r["label"] for r in page["reports"]] == ["FR-4", "FR-3"] and page["total"] == 4
    assert m.failure_reports(position_id=root, limit=2, offset=10)["reports"] == []
    for bad in ({"status": "nope"}, {"consequence": "nope"}, {"sort": "nope"}, {"limit": 0}, {"limit": 501},
                {"offset": -1}, {"since": "2026-10-05", "until": "2026-10-01"}, {"since": "yesterday"}):
        with pytest.raises(Invalid):
            m.failure_reports(position_id=root, **bad)
    brief = every["reports"][0]
    assert set(brief) == {"id", "number", "label", "title", "status", "consequence", "occurred_on", "found_by",
                          "position", "level", "failure_mode", "item", "part", "open_actions", "last_change",
                          "to_look_at", "filed_on", "failure", "closed_on", "with", "duplicate_of"}
    assert brief["last_change"]["change"] == "Investigating" and brief["failure_mode"] == {
        "id": b["failure_mode"]["id"], "text": "Bearing worn"}


# ---- the loop: statuses, investigation, actions, verification -----------------------------

def test_every_status_rule(m):
    ids = _plant(m)
    r = _file(m, ids["pump"], "Seal leaking")
    rid = r["id"]
    other = _file(m, ids["fan"], "Belt snapped")["id"]
    with pytest.raises(Invalid, match="status is one of"):
        m.set_failure_report_status(rid, "done")
    # Among the open four, any direction; the same status again changes nothing.
    assert m.set_failure_report_status(rid, "verifying")["status"] == "verifying"
    assert m.set_failure_report_status(rid, "reported", by="Ana")["history"][-1]["change"] == "Reported"
    assert len(m.set_failure_report_status(rid, "reported")["history"]) == 3
    # Close only on a verification that says it worked, or with why there isn't one.
    with pytest.raises(Invalid, match="Record a verification first"):
        m.set_failure_report_status(rid, "closed")
    m.verify_failure_report(rid, "not_worked", notes="Still leaking")
    with pytest.raises(Invalid, match="didn't work"):
        m.set_failure_report_status(rid, "closed")
    assert m.failure_report(rid)["can"]["close"] is False
    m.verify_failure_report(rid, "worked")
    assert m.failure_report(rid)["can"] == {"close": True}
    closed = m.set_failure_report_status(rid, "closed", note="Signed off", by="Ana")
    assert closed["status"] == "closed" and closed["closed"] == {"on": m.today(), "by": "Ana", "note": "Signed off"}
    assert closed["history"][-1]["change"] == "Closed: Signed off" and closed["can"]["close"] is False
    # Once closed: no edits, no reject; the only move is a reopen, which clears the closure.
    for call in (lambda: m.update_failure_report(rid, title="x"),
                 lambda: m.investigate_failure_report(rid, notes="x"),
                 lambda: m.add_corrective_action(rid, "x"),
                 lambda: m.verify_failure_report(rid, "worked")):
        with pytest.raises(Invalid, match="Reopen it first"):
            call()
    with pytest.raises(Invalid, match="only move"):
        m.set_failure_report_status(rid, "rejected", note="dup")
    reopened = m.set_failure_report_status(rid, "corrective_action", note="Leaked again")
    assert reopened["closed"] is None and reopened["status"] == "corrective_action"
    assert reopened["history"][-1]["change"] == "Reopened as corrective action: Leaked again"
    # Rejecting needs a reason; a duplicate names another report, never itself.
    with pytest.raises(Invalid, match="Say why"):
        m.set_failure_report_status(rid, "rejected")
    with pytest.raises(Invalid, match="itself"):
        m.set_failure_report_status(rid, "rejected", note="dup", duplicate_of=rid)
    with pytest.raises(Invalid, match="another failure report"):
        m.set_failure_report_status(rid, "rejected", note="dup", duplicate_of="nope")
    with pytest.raises(Invalid, match="goes with status rejected"):
        m.set_failure_report_status(rid, "investigating", duplicate_of=other)
    rejected = m.set_failure_report_status(rid, "rejected", note="Same as FR-2", duplicate_of=other)
    assert rejected["rejected"] == {"on": m.today(), "by": "tester", "note": "Same as FR-2", "duplicate_of": other,
                                    "duplicate_report": m._report_ref(other)}
    with pytest.raises(Invalid, match="only move"):
        m.set_failure_report_status(rid, "closed")
    back = m.set_failure_report_status(rid, "reported")
    assert back["rejected"] is None and back["history"][-1]["change"] == "Reopened as reported"
    with pytest.raises(NotFound):
        m.set_failure_report_status("nope", "closed")


def test_investigation_and_corrective_actions(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"], "Seal leaking")["id"]
    out = m.investigate_failure_report(rid, notes="Ran dry overnight", root_cause_category="operation",
                                       root_cause="Suction valve left shut", whys=["Why? valve shut", "Why? no tag"],
                                       by="Ana")
    assert out["investigation"] == {"notes": "Ran dry overnight", "root_cause_category": "operation",
                                    "root_cause": "Suction valve left shut", "whys": ["Why? valve shut", "Why? no tag"],
                                    "on": m.today(), "by": "Ana"}
    assert out["history"][-1]["change"] == "Investigated: Suction valve left shut"
    # A field left out keeps its value; '' clears the category; the vocabulary is checked.
    again = m.investigate_failure_report(rid, whys=["Why? valve shut", "", "Why? no tag", "Why? no procedure"])
    assert again["investigation"]["notes"] == "Ran dry overnight" and len(again["investigation"]["whys"]) == 3
    assert m.investigate_failure_report(rid, root_cause_category="")["investigation"]["root_cause_category"] is None
    with pytest.raises(Invalid, match="root cause category"):
        m.investigate_failure_report(rid, root_cause_category="gremlins")
    with pytest.raises(Invalid, match="At most 7"):
        m.investigate_failure_report(rid, whys=["w"] * 8)

    wo = m.open_work_order(ids["pump"], "Fit new seal")
    with pytest.raises(Invalid, match="required"):
        m.add_corrective_action(rid, "")
    with pytest.raises(Invalid, match="work_order_id must be"):
        m.add_corrective_action(rid, "Fit seal", work_order_id="nope")
    r = m.add_corrective_action(rid, "Fit a new seal", owner="Sam", due="2026-11-20", work_order_id=wo["id"],
                                work_order_ref="WO-77", by="Ana")
    [action] = r["actions"]
    assert action == {"id": action["id"], "what": "Fit a new seal", "owner": "Sam", "due": "2026-11-20",
                      "status": "open", "done_on": None, "work_order_id": wo["id"], "work_order_ref": "WO-77",
                      "added": {"on": m.today(), "by": "Ana"}, "ended": None,
                      # The linked work order, read for the page (Nov 2026).
                      "work_order": {"id": wo["id"], "number": wo["number"], "title": wo["title"], "status": "open"}}
    assert r["open_actions"] == 1 and r["history"][-1]["change"] == "Action added: Fit a new seal"
    done = m.update_corrective_action(rid, action["id"], status="done", by="Sam")
    assert done["actions"][0]["status"] == "done" and done["actions"][0]["done_on"] == m.today()
    assert done["open_actions"] == 0 and done["history"][-1]["change"] == "Action done: Fit a new seal"
    back = m.update_corrective_action(rid, action["id"], status="open", what="Fit a new seal and bearing",
                                      work_order_id="none", work_order_ref="")
    assert back["actions"][0]["done_on"] is None and back["actions"][0]["work_order_id"] is None
    assert back["history"][-1]["change"] == "Action reopened: Fit a new seal and bearing"
    dated = m.update_corrective_action(rid, action["id"], status="done", done_on="2026-11-01")
    assert dated["actions"][0]["done_on"] == "2026-11-01"
    assert len(m.update_corrective_action(rid, action["id"], owner="Sam")["history"]) == len(dated["history"])
    with pytest.raises(Invalid, match="status is one of"):
        m.update_corrective_action(rid, action["id"], status="finished")
    with pytest.raises(Invalid, match="fields are"):
        m.update_corrective_action(rid, action["id"], notes="x")
    with pytest.raises(NotFound):
        m.update_corrective_action(rid, "nope", status="done")
    for i in range(service_mod.MAX_ACTIONS_PER_REPORT - 1):
        m.add_corrective_action(rid, f"Step {i}")
    with pytest.raises(LimitReached, match="at most 50"):
        m.add_corrective_action(rid, "One too many")


def test_verification_and_the_repeat_check(m):
    ids = _plant(m)
    r = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-10-01", failure_mode_text="Seal worn")
    rid, mode = r["id"], r["failure_mode"]["id"]
    assert r["repeat_check"] == {"since": "2026-10-01", "repeats": 0, "waiting": 0, "same_mode_repeats": 0, "latest": None}
    with pytest.raises(Invalid, match="result is one of"):
        m.verify_failure_report(rid, "yes")
    with pytest.raises(Invalid, match="future"):
        m.verify_failure_report(rid, "worked", verified_on="2199-01-01")
    v = m.verify_failure_report(rid, "worked", notes="Dry for a month", verified_on="2026-10-06", by="Ana")
    assert v["verification"] == {"result": "worked", "notes": "Dry for a month", "verified_on": "2026-10-06",
                                 "on": m.today(), "by": "Ana"}
    assert v["history"][-1]["change"] == "Verified: it worked" and v["repeat_check"]["since"] == "2026-10-06"
    # The latest action done comes first.
    aid = m.add_corrective_action(rid, "Fit seal")["actions"][0]["id"]
    m.update_corrective_action(rid, aid, status="done", done_on="2026-10-04")
    assert m.failure_report(rid)["repeat_check"]["since"] == "2026-10-04"
    # Later reports at the same position count (the same mode counted too); rejected ones
    # and other positions' don't; one on the day of the fix isn't after it.
    _file(m, ids["pump"], "Leaking again", occurred_on="2026-10-10", failure_mode_id=mode)
    _file(m, ids["pump"], "Bearing noisy", occurred_on="2026-10-12", failure_mode_text="Bearing worn")
    _file(m, ids["pump"], "Same day", occurred_on="2026-10-04")
    rejected = _file(m, ids["pump"], "Not a failure", occurred_on="2026-10-15", failure_mode_id=mode)["id"]
    m.set_failure_report_status(rejected, "rejected", note="Planned stop")
    _file(m, ids["fan"], "Belt snapped", occurred_on="2026-10-20")
    assert m.failure_report(rid)["repeat_check"] == {"since": "2026-10-04", "repeats": 2, "waiting": 0, "same_mode_repeats": 1,
                                                     "latest": "2026-10-12"}


def test_a_report_names_the_failures_reported_before_it_at_the_same_position(m):
    ids = _plant(m)
    first = _file(m, ids["pump"], "Seal leaking", occurred_on="2026-05-24")
    assert first["earlier_here"] == {"count": 0, "latest": []}
    for title, day in (("Leaking again", "2026-07-01"), ("Third leak", "2026-08-01"), ("Fourth leak", "2026-09-01")):
        _file(m, ids["pump"], title, occurred_on=day)
    # Not a failure, another position, and one after it: none of them came before it here.
    rejected = _file(m, ids["pump"], "Not a failure", occurred_on="2026-09-02")["id"]
    m.set_failure_report_status(rejected, "rejected", note="Planned stop")
    _file(m, ids["fan"], "Belt snapped", occurred_on="2026-06-01")
    last = _file(m, ids["pump"], "Fifth leak", occurred_on="2026-09-10")
    _file(m, ids["pump"], "After it", occurred_on="2026-10-01")
    earlier = m.failure_report(last["id"])["earlier_here"]
    assert earlier["count"] == 4
    assert [(x["title"], x["occurred_on"]) for x in earlier["latest"]] == [
        ("Fourth leak", "2026-09-01"), ("Third leak", "2026-08-01"), ("Leaking again", "2026-07-01")]
    assert earlier["latest"][0]["position_id"] == ids["pump"]
    assert m.failure_report(first["id"])["earlier_here"]["count"] == 0


def test_history_names_who_and_when_for_every_change(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"], "Seal leaking", by="Sam")["id"]
    m.update_failure_report(rid, consequence="safety", by="Ana")
    m.set_failure_report_status(rid, "investigating", note="Looking", by="Ana")
    m.investigate_failure_report(rid, root_cause_category="wear", by="Ana")
    aid = m.add_corrective_action(rid, "Fit seal", by="Ana")["actions"][0]["id"]
    m.update_corrective_action(rid, aid, status="done", by="Sam")
    m.verify_failure_report(rid, "worked", by="Sam")
    r = m.set_failure_report_status(rid, "closed", by="Ana")
    assert [(h["by"], h["change"]) for h in r["history"]] == [
        ("Sam", "Reported"), ("Ana", "Changed the consequence: not said → safety"), ("Ana", "Investigating: Looking"),
        ("Ana", "Investigated: wear"), ("Ana", "Action added: Fit seal"), ("Sam", "Action done: Fit seal"),
        ("Sam", "Verified: it worked"), ("Ana", "Closed")]
    assert all(h["at"] for h in r["history"])
    # The event log carries the same who and when (the projection reads only the payload).
    filed = [e for e in m.s.events(ORG, type="failure_report.filed")]
    assert filed and filed[0]["payload"]["by"] == "Sam" and filed[0]["payload"]["on"] == m.today()


# ---- the tree, the position view, photos, rebuilds, limits -------------------------------

def test_the_tree_rolls_open_reports_up_and_drops_them_when_closed(m):
    ids = _plant(m)
    a = _file(m, ids["pump"], "Seal leaking")["id"]
    b = _file(m, ids["area"], "Area flooded")["id"]
    _file(m, ids["fan"], "Belt snapped")

    def rows():
        return {r["name"]: r for r in m.tree_rows()["positions"]}

    before = rows()
    assert before["Pump"]["status"] == {"open_reports": 1} and "inside" not in before["Pump"]
    assert before["Area"]["status"] == {"open_reports": 1} and before["Area"]["inside"]["open_reports"] == 1
    assert before["Plant"]["inside"]["open_reports"] == 3 and "status" not in before["Plant"]
    assert before["Other area"]["inside"]["open_reports"] == 1
    assert m.position(ids["area"])["failure_reports"] == {"open": 1, "total": 1, "latest_on": m.today()}
    assert m.position(ids["plant"])["failure_reports"] == {"open": 0, "total": 0, "latest_on": None}
    m.verify_failure_report(a, "worked")
    m.set_failure_report_status(a, "closed")
    m.set_failure_report_status(b, "rejected", note="Not a failure")
    after = rows()
    assert "status" not in after["Pump"] and "status" not in after["Area"]
    assert after["Area"]["inside"] == {"positions": 1} and after["Plant"]["inside"]["open_reports"] == 1
    assert m.position(ids["pump"])["failure_reports"] == {"open": 0, "total": 1, "latest_on": m.today()}
    # The nested tree carries the same counts.
    plant = next(t for t in m.tree() if t["name"] == "Plant")
    assert plant["inside"]["open_reports"] == 1 and plant["status"]["open_reports"] == 0


def test_photos_go_on_a_report(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"], "Seal leaking")["id"]
    m.add_photo("ph1", rid, {"width": 10, "height": 10, "taken_on": "2026-10-01"}, "The leak")
    r = m.failure_report(rid)
    assert [p["caption"] for p in r["photos"]] == ["The leak"]
    assert m.photo("ph1")["on"] == [{"id": rid, "kind": "FailureReport", "name": "Seal leaking"}]
    assert m.photo_target(rid)["label"] == "FailureReport"
    task = m.create_task(ids["pump"], "Check", 1, "months")["id"]
    with pytest.raises(NotFound):
        m.photo_target(task)


def test_a_rebuilt_graph_matches(m):
    ids = _plant(m)
    part = m.create_part("P-1", "Seal kit")["id"]
    m.set_item_part(ids["item"], part)
    r = _file(m, ids["pump"], "Seal leaking", failure_mode_text="Seal worn", by="Sam")
    rid = r["id"]
    m.update_failure_report(rid, failure_mode_text="Impeller cracked", found_by="Ana")
    m.set_failure_report_status(rid, "investigating")
    m.investigate_failure_report(rid, root_cause="Cavitation", whys=["Why? low suction"])
    aid = m.add_corrective_action(rid, "Fit seal", work_order_id=m.open_work_order(ids["pump"], "Seal")["id"])
    aid = aid["actions"][0]["id"]
    m.update_corrective_action(rid, aid, status="done")
    m.verify_failure_report(rid, "worked")
    m.set_failure_report_status(rid, "closed", note="Done")
    m.set_failure_report_status(rid, "reported")
    other = _file(m, ids["fan"], "Dup")["id"]
    m.set_failure_report_status(other, "rejected", note="Dup", duplicate_of=rid)
    m.update_failure_report(rid, item_id=None)
    m.add_photo("ph1", rid, {"width": 10, "height": 10}, "Leak")
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_the_limits(m, monkeypatch):
    ids = _plant(m)
    with pytest.raises(Invalid, match="report's title is at most 200"):
        _file(m, ids["pump"], "x" * 201)
    with pytest.raises(Invalid, match="name of who found it"):
        _file(m, ids["pump"], "Leak", found_by="x" * 201)
    monkeypatch.setattr("backend.maintenance.core.limits.MAX_REPORTS", 2)
    _file(m, ids["pump"], "One")
    _file(m, ids["pump"], "Two")
    with pytest.raises(LimitReached, match="at most 2 failure reports"):
        _file(m, ids["pump"], "Three")
    # The daily run isn't limited.
    free = Maintenance(m.s, ORG, "tester", limited=False)
    assert free.file_failure_report(ids["pump"], "Three")["label"] == "FR-3"


# ---- what's already known: modes analysed above, a position with nothing fitted ---------

def _skid(m):
    """Skid › Pump set 1 › Flexible coupling, the FME(C)A on the pump set (a level up), an
    item fitted on the pump set but nothing at the coupling; and a Fan elsewhere."""
    skid = m.create_position("Skid")["id"]
    pump_set = m.create_position("Pump set 1", parent_id=skid)["id"]
    coupling = m.create_position("Flexible coupling", parent_id=pump_set)["id"]
    fan = m.create_position("Fan")["id"]
    m.fit(pump_set, new_item={"name": "Pump set unit", "serial": "PS-1"}, on="2025-01-01")
    modes = {t: m.add_failure_mode(pump_set, t)["id"] for t in ("Coupling element fails", "Bearing seizes")}
    return {"skid": skid, "pump_set": pump_set, "coupling": coupling, "fan": fan, **modes}


def test_a_report_names_a_mode_analysed_above_it(m):
    ids = _skid(m)
    above = m.position(ids["coupling"])["failure_modes_above"]
    assert above == [{"position": {"id": ids["pump_set"], "name": "Pump set 1"},
                      "modes": [{"id": ids["Bearing seizes"], "text": "Bearing seizes"},
                                {"id": ids["Coupling element fails"], "text": "Coupling element fails"}]}]
    assert m.position(ids["coupling"])["failure_modes"] == []
    r = _file(m, ids["coupling"], "Coupling element failed", failure_mode_id=ids["Coupling element fails"])
    assert r["position"]["id"] == ids["coupling"]
    assert r["failure_mode"] == {"id": ids["Coupling element fails"], "text": "Coupling element fails",
                                 "ad_hoc": False, "on": {"id": ids["pump_set"], "name": "Pump set 1"}}
    # Nothing new is added at the coupling; the same mode filters the list.
    assert m.position(ids["coupling"])["failure_modes"] == []
    assert m.failure_reports(failure_mode_id=ids["Coupling element fails"])["total"] == 1
    # Changing to the other mode above works; a mode that isn't above it is refused.
    r = m.update_failure_report(r["id"], failure_mode_id=ids["Bearing seizes"])
    assert r["failure_mode"]["id"] == ids["Bearing seizes"]
    with pytest.raises(Invalid, match="not this position"):
        _file(m, ids["fan"], "Wrong", failure_mode_id=ids["Bearing seizes"])
    # Other failures (a fitment's) still take only the position's own modes.
    with pytest.raises(Invalid):
        m._mode_ref(ids["coupling"], ids["Bearing seizes"])
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_report_at_a_position_with_nothing_fitted_is_kept_there(m):
    ids = _skid(m)
    r = _file(m, ids["coupling"], "Coupling element failed", occurred_on="2026-03-01")
    assert r["item"] is None
    life = r["life_data"]
    assert life["counts"] is False and life["no_item"] is True
    assert life["why"].startswith("nothing was fitted at this position that day")
    # It isn't counted against the pump set's item (a report counts only where it's filed).
    assert [row["c"] for row in m.life_data(ids["pump_set"])] == [1]
    assert m.life_data(ids["coupling"]) == []
    # Named the item, it counts: the pump set's item isn't fitted at the coupling, so it still says why.
    item = m.position(ids["pump_set"])["fitted"]["item"]["id"]
    named = m.update_failure_report(r["id"], item_id=item)["life_data"]
    assert named["counts"] is False and "no_item" not in named


# ---- no fault found ----------------------------------------------------------------------

def test_no_fault_found_is_a_removal_never_a_failure(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"], "Pump tripped, removed", occurred_on="2025-06-01")["id"]
    # Open, the report counts the fitted item as failed on the day.
    assert [row["c"] for row in m.life_data(ids["pump"])] == [0]
    with pytest.raises(Invalid, match="what the test found"):
        m.set_failure_report_status(rid, "no_fault_found")
    with pytest.raises(Invalid, match="tested_with goes with status no_fault_found"):
        m.set_failure_report_status(rid, "rejected", note="Dup", tested_with="TS-2")
    r = m.set_failure_report_status(rid, "no_fault_found", note="Passed every test", tested_with="Test set TS-2",
                                    by="Depot")
    assert r["status"] == "no_fault_found" and r["rejected"] is None and r["closed"] is None
    assert r["no_fault_found"] == {"on": m.today(), "by": "Depot", "note": "Passed every test",
                                   "tested_with": "Test set TS-2"}
    assert r["history"][-1]["change"] == "No fault found: Passed every test"
    assert r["life_data"]["counts"] is False and r["life_data"]["removal"] is True
    # Its life isn't ended by a failure: censored (still working) instead.
    [row] = m.life_data(ids["pump"])
    assert row["c"] == 1
    # It's counted as its own status, not as open, closed or rejected.
    counts = m.failure_reports(position_id=ids["plant"])["counts"]
    assert counts["no_fault_found"] == 1 and counts["open"] == 0 and counts["rejected"] == 0
    assert m.failure_reports(status="no_fault_found")["total"] == 1
    # A later failure at the position isn't a repeat of it; the only move is a reopen.
    with pytest.raises(Invalid, match="reopen"):
        m.set_failure_report_status(rid, "closed")
    r = m.set_failure_report_status(rid, "investigating")
    assert r["status"] == "investigating" and r["no_fault_found"] is None
    assert r["history"][-1]["change"] == "Reopened as investigating"
    assert [row["c"] for row in m.life_data(ids["pump"])] == [0]
    m.set_failure_report_status(rid, "no_fault_found", note="Retested: still nothing")
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before
    assert [e["type"] for e in m.s.events(ORG, type="failure_report.no_fault_found")] == [
        "failure_report.no_fault_found"] * 2


def test_no_fault_found_over_the_route(api):
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Removed"}).json()["id"]
    r = api.post(f"{M}/failure-reports/{rid}/status", json={"status": "no_fault_found", "note": "Nothing wrong",
                                                             "tested_with": "Bench"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "no_fault_found" and r.json()["no_fault_found"]["tested_with"] == "Bench"
    assert api.get(f"{M}/failure-reports", params={"status": "no_fault_found"}).json()["total"] == 1


# ---- the routes --------------------------------------------------------------------------

UID = "user-fr-api"


@pytest.fixture()
def api(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"fr@example.org"})
    test_db = mongomock.MongoClient()["maint_failure_reports_api"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    monkeypatch.setattr(maintenance_runtime, "_store", GraphStore(":memory:", PROJECTORS))
    user = {"uid": UID, "email": "fr@example.org", "name": "Frances", "email_verified": True}
    test_db.users.insert_one({"_id": UID, "email": "fr@example.org", "name": "Frances", "email_verified": True})
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_the_nine_routes(api):
    from backend.auth import get_current_user
    from backend.main import app

    M = "/api/maintenance"
    plant = api.post(f"{M}/positions", json={"name": "Plant"}).json()
    pump = api.post(f"{M}/positions", json={"name": "Pump", "parent_id": plant["id"]}).json()
    api.post(f"{M}/positions/{pump['id']}/fit", json={"new_item": {"name": "Pump unit 7", "serial": "MU-7"}, "date_unknown": True})
    r = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Seal leaking",
                                               "failure_mode_text": "Seal worn", "consequence": "operational"})
    assert r.status_code == 200, r.text
    report = r.json()
    rid = report["id"]
    assert report["label"] == "FR-1" and report["item"]["serial"] == "MU-7"
    assert report["history"][0]["by"] == "Frances"  # the signed-in user's name by default
    named = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Second", "by": "Sam"}).json()
    assert named["history"][0]["by"] == "Sam (recorded by Frances)"  # a name given is kept with who entered it
    assert api.post(f"{M}/failure-reports", json={"position_id": pump["id"]}).status_code == 422
    assert api.post(f"{M}/failure-reports", json={"position_id": "nope", "title": "x"}).status_code == 404

    listed = api.get(f"{M}/failure-reports", params={"position_id": plant["id"]}).json()
    assert listed["total"] == 2 and listed["counts"]["open"] == 2 and listed["reports"][0]["level"] == ["Pump"]
    assert api.get(f"{M}/failure-reports", params={"position_id": plant["id"], "below": "0"}).json()["total"] == 0
    assert api.get(f"{M}/failure-reports", params={"status": "open", "q": "seal", "sort": "oldest", "limit": 1,
                                                   "offset": 0}).json()["reports"][0]["id"] == rid
    bad = api.get(f"{M}/failure-reports", params={"status": "nope"})
    assert bad.status_code == 422 and "status is open, all" in bad.json()["detail"]
    assert api.get(f"{M}/failure-reports", params={"position_id": "nope"}).status_code == 404

    got = api.get(f"{M}/failure-reports/{rid}")
    assert got.status_code == 200 and got.json()["title"] == "Seal leaking"
    assert api.get(f"{M}/failure-reports/nope").status_code == 404
    assert api.get(f"{M}/failure-reports/nope").json() == {"detail": "Not found."}

    patched = api.patch(f"{M}/failure-reports/{rid}", json={"title": "Seal leaking badly", "by": "Ana"})
    assert patched.status_code == 200 and patched.json()["history"][-1] == {
        "at": patched.json()["history"][-1]["at"], "by": "Ana (recorded by Frances)",
        "change": "Changed what happened: Seal leaking → Seal leaking badly"}
    assert api.patch(f"{M}/failure-reports/{rid}", json={"nope": 1}).status_code == 422

    inv = api.put(f"{M}/failure-reports/{rid}/investigation", json={"root_cause_category": "wear",
                                                                     "root_cause": "Seal face scored"})
    assert inv.status_code == 200 and inv.json()["investigation"]["root_cause"] == "Seal face scored"
    assert api.put(f"{M}/failure-reports/{rid}/investigation", json={"root_cause_category": "x"}).status_code == 422

    act = api.post(f"{M}/failure-reports/{rid}/actions", json={"what": "Fit a new seal", "owner": "Sam",
                                                               "work_order_ref": "WO-12"})
    assert act.status_code == 200
    [action] = act.json()["actions"]
    assert action["work_order_ref"] == "WO-12" and action["status"] == "open"
    assert api.post(f"{M}/failure-reports/{rid}/actions", json={}).status_code == 422
    upd = api.patch(f"{M}/failure-reports/{rid}/actions/{action['id']}", json={"status": "done"})
    assert upd.status_code == 200 and upd.json()["actions"][0]["done_on"]
    assert api.patch(f"{M}/failure-reports/{rid}/actions/nope", json={"status": "done"}).status_code == 404

    refused = api.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed"})
    assert refused.status_code == 422 and "verification" in refused.json()["detail"]
    ver = api.put(f"{M}/failure-reports/{rid}/verification", json={"result": "worked", "notes": "Dry"})
    assert ver.status_code == 200 and ver.json()["verification"]["result"] == "worked"
    assert ver.json()["repeat_check"] == {"since": ver.json()["actions"][0]["done_on"], "repeats": 0, "waiting": 0,
                                          "same_mode_repeats": 0, "latest": None}  # FR-2 is from the fix's day
    assert api.put(f"{M}/failure-reports/{rid}/verification", json={"result": "maybe"}).status_code == 422
    closed = api.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed", "note": "Done"})
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert closed.json()["closed"]["by"] == "Frances"
    assert api.post(f"{M}/failure-reports/{rid}/status", json={"status": "nope"}).status_code == 422
    assert api.post(f"{M}/failure-reports/nope/status", json={"status": "closed"}).status_code == 404

    tree = api.get(f"{M}/tree").json()
    assert next(p for p in tree["positions"] if p["name"] == "Plant")["inside"]["open_reports"] == 1
    assert api.get(f"{M}/positions/{pump['id']}").json()["failure_reports"] == {"open": 1, "total": 2,
                                                                                "latest_on": closed.json()["occurred_on"]}
    # Signed out, the routes answer 401 (they're on the maintenance router with its deps).
    app.dependency_overrides.pop(get_current_user)
    assert api.get(f"{M}/failure-reports").status_code == 401
    assert api.post(f"{M}/failure-reports", json={}).status_code == 401
    assert api.get(f"{M}/failure-reports/{rid}").status_code == 401


def test_view_only_members_cant_file(api):
    from backend.main import app
    from backend.services.access import AccessCtx, get_access

    user = {"uid": UID, "email": "fr@example.org", "name": "Frances", "email_verified": True}
    app.dependency_overrides[get_access] = lambda: AccessCtx(
        user=user, uid=UID, workspace="t1", write_owner="team:t1", read_owners=[UID, "team:t1"],
        list_owners=["team:t1"], member_view_only=True)
    assert api.get("/api/maintenance/failure-reports").status_code == 200
    r = api.post("/api/maintenance/failure-reports", json={"position_id": "x", "title": "x"})
    assert r.status_code == 402 and r.json()["code"] == "member_pro_required"
    assert api.post("/api/maintenance/failure-reports/x/status", json={"status": "closed"}).status_code == 402


# ---- over MCP ----------------------------------------------------------------------------

def test_failure_reports_over_mcp(env):  # noqa: F811
    async def flow(client):
        plant = _ok(await _do(client, "maintenance", "positions.create", name="Plant"))
        pump = _ok(await _do(client, "maintenance", "positions.create", name="Pump", parent_id=plant["id"]))
        _ok(await _do(client, "maintenance", "fitments.fit", position_id=pump["id"], item_name="Pump unit 7",
                      serial="MU-7", date_unknown=True))
        filed = _ok(await _do(client, "maintenance", "failure_reports.file", position_id=pump["id"],
                              title="Seal leaking", failure_mode_text="Seal worn", consequence="operational"))
        missing = await _do(client, "maintenance", "failure_reports.file", position_id=pump["id"])
        rid = filed["id"]
        _ok(await _do(client, "maintenance", "failure_reports.set_status", report_id=rid, status="investigating"))
        _ok(await _do(client, "maintenance", "failure_reports.investigate", report_id=rid,
                      root_cause_category="wear", whys=["Why? old seal"]))
        with_action = _ok(await _do(client, "maintenance", "failure_reports.add_action", report_id=rid,
                                    what="Fit a new seal", owner="Sam"))
        aid = with_action["actions"][0]["id"]
        _ok(await _do(client, "maintenance", "failure_reports.update_action", report_id=rid, action_id=aid,
                      status="done"))
        _ok(await _do(client, "maintenance", "failure_reports.update", report_id=rid, found_by="Ana"))
        _ok(await _do(client, "maintenance", "failure_reports.verify", report_id=rid, result="worked"))
        closed = _ok(await _do(client, "maintenance", "failure_reports.set_status", report_id=rid, status="closed",
                               note="Done"))
        refused = await _do(client, "maintenance", "failure_reports.add_action", report_id=rid, what="Late")
        got = _ok(await _get(client, "failure_report", rid))
        listed = _ok(await _list(client, "failure_reports", position_id=plant["id"], status="all", sort="newest"))
        alone = _ok(await _list(client, "failure_reports", position_id=plant["id"], below=False))
        by_item = _ok(await _list(client, "failure_reports", item_id=got["item"]["id"], since="2000-01-01"))
        bad_status = await _list(client, "failure_reports", status="planned")
        events = _ok(await _list(client, "events", limit=3, since=0, type="failure_report.filed"))
        batch = _ok(await client.call_tool("maintenance", {"action": "apply", "dry_run": False, "operations": [
            {"ref": "r", "do": "failure_reports.file", "args": {"position_id": pump["id"], "title": "Bearing noisy"}},
            {"do": "failure_reports.investigate", "args": {"report_id": "@r", "root_cause_category": "wear",
                                                           "root_cause": "Ran dry"}},
        ]}))
        after = _ok(await _get(client, "failure_report", batch["results"][0]["result"]["id"]))
        nff = _ok(await _do(client, "maintenance", "failure_reports.set_status", report_id=after["id"],
                            status="no_fault_found", note="Bench test passed", tested_with="Test set TS-2"))
        assert nff["status"] == "no_fault_found" and nff["no_fault_found"]["tested_with"] == "Test set TS-2"
        assert nff["life_data"]["counts"] is False
        guide = _ok(await client.call_tool("maintenance", {"action": "guide", "topic": "failures"}))
        return filed, missing, closed, refused, got, listed, alone, by_item, bad_status, events, batch, after, guide

    (filed, missing, closed, refused, got, listed, alone, by_item, bad_status, events, batch, after,
     guide) = _session(env["token"], flow)
    assert filed["label"] == "FR-1" and filed["history"][0]["by"] == "M"  # the caller's name
    assert missing.is_error and "needs title" in missing.content[0].text
    assert closed["status"] == "closed" and closed["closed"]["by"] == "M"
    assert refused.is_error and "Reopen it first" in refused.content[0].text
    assert got["investigation"]["root_cause_category"] == "wear" and got["found_by"] == "Ana"
    assert [h["change"] for h in got["history"]][:3] == ["Reported", "Investigating", "Investigated: wear"]
    assert listed["total"] == 1 and listed["reports"][0]["level"] == ["Pump"] and listed["counts"]["closed"] == 1
    assert alone["total"] == 0 and by_item["total"] == 1
    assert bad_status.is_error and "kind 'failure_reports' takes status open" in bad_status.content[0].text
    assert [e["type"] for e in events["events"]] == ["failure_report.filed"]
    assert batch["applied"] == 2 and after["label"] == "FR-2"
    assert after["investigation"]["root_cause"] == "Ran dry" and after["status"] == "reported"
    assert "repeat_check" in guide["guide"] and "failure_reports.file" in guide["guide"]


# ---- several people at once --------------------------------------------------------------

def _together(*jobs):
    """Run the jobs at the same moment, each on its own thread; their results in order."""
    import threading

    gate, out = threading.Barrier(len(jobs)), [None] * len(jobs)

    def go(i, job):
        gate.wait()
        try:
            out[i] = job()
        except Exception as err:  # noqa: BLE001 - handed back to the test
            out[i] = err

    threads = [threading.Thread(target=go, args=(i, job)) for i, job in enumerate(jobs)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out


def test_reports_filed_at_the_same_moment_get_different_numbers(m):
    ids = _plant(m)
    people = [Maintenance(m.s, ORG, f"user-{i}") for i in range(6)]

    def burst(who):
        return [who.file_failure_report(ids["pump"], "Seal leaking", by=who.actor)["number"] for _ in range(5)]

    numbers = sorted(n for got in _together(*[lambda who=who: burst(who) for who in people]) for n in got)
    assert numbers == list(range(1, 31))
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_two_people_closing_at_once_sign_off_once(m):
    ids = _plant(m)
    for _ in range(5):
        rid = _file(m, ids["pump"])["id"]
        m.verify_failure_report(rid, "worked")
        a, b = Maintenance(m.s, ORG, "ana"), Maintenance(m.s, ORG, "ben")
        _together(lambda: a.set_failure_report_status(rid, "closed", "a", by="Ana"),
                  lambda: b.set_failure_report_status(rid, "closed", "b", by="Ben"))
        report = m.failure_report(rid)
        closes = [h for h in report["history"] if h["change"].startswith("Closed")]
        assert len(closes) == 1 and report["closed"]["by"] == closes[0]["by"]


def test_a_name_given_is_kept_with_who_entered_it(api, monkeypatch):
    from backend import config
    from backend.maintenance.ops.failure_reports import report_by

    frances = {"name": "Frances", "email": "fr@example.org"}
    assert report_by(None, frances) == "Frances" and report_by(" Frances ", frances) == "Frances"
    assert report_by("Sam", frances) == "Sam (recorded by Frances)"
    assert report_by("Sam", {"email": "fr@example.org"}) == "Sam (recorded by fr@example.org)"
    assert len(report_by("S" * 400, frances)) <= 200 and report_by("S" * 400, frances).endswith("(recorded by Frances)")
    assert report_by("Sam", {}) == "Sam"
    # A sign-off can't carry a name nobody signed in as.
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Leak"}).json()["id"]
    api.put(f"{M}/failure-reports/{rid}/verification", json={"result": "worked"})
    closed = api.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed", "by": "The chief engineer"}).json()
    assert closed["closed"]["by"] == "The chief engineer (recorded by Frances)"
    # Sign-in off (one person): the name is taken as given.
    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    assert report_by("Sam", frances) == "Sam"


def test_two_people_investigating_dont_lose_each_others_words(api):
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Leak"}).json()["id"]
    put = lambda body: api.put(f"{M}/failure-reports/{rid}/investigation", json=body)  # noqa: E731
    # Both open the report with nothing investigated. Ana saves what she found...
    assert put({"notes": "Winding burnt", "base": {"notes": ""}, "by": "Ana"}).status_code == 200
    # ...then Ben, from his older copy, saves a root cause: both are kept.
    merged = put({"root_cause_category": "design", "root_cause": "Undersized",
                  "base": {"root_cause_category": "", "root_cause": ""}, "by": "Ben"})
    assert merged.status_code == 200
    inv = merged.json()["investigation"]
    assert (inv["notes"], inv["root_cause_category"], inv["root_cause"]) == ("Winding burnt", "design", "Undersized")
    # Cy, also from the first copy, writes other notes: refused, nothing saved, and it says whose are there.
    clash = put({"notes": "Bearing seized", "base": {"notes": ""}, "by": "Cy"})
    assert clash.status_code == 409 and clash.json()["detail"].startswith(
        "What was found changed while you had this report open (the investigation was last saved by Ben (recorded")
    after = api.get(f"{M}/failure-reports/{rid}").json()
    assert after["investigation"]["notes"] == "Winding burnt" and len(after["history"]) == 3
    # Sending the same words as are there, or from an up-to-date copy, is fine; so is no base at all.
    assert put({"notes": "Winding burnt", "base": {"notes": ""}}).status_code == 200
    assert put({"notes": "Winding burnt, bearing seized", "base": {"notes": "Winding burnt"}}).status_code == 200
    assert put({"whys": ["No grease"], "base": {"whys": []}}).status_code == 200
    assert put({"whys": ["Wrong part"], "base": {"whys": []}}).status_code == 409
    assert put({"root_cause_category": "", "base": {"root_cause_category": "design"}}).json()["investigation"][
        "root_cause_category"] is None
    assert put({"notes": "Replaced"}).status_code == 200
    assert put({"notes": "x", "base": "nope"}).status_code == 422


# ---- closing needs every corrective action done or dropped (Dec 2026) --------------------

def test_closing_needs_every_action_done_or_dropped(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    seal = m.add_corrective_action(rid, "Fit a new seal")["actions"][0]["id"]
    m.add_corrective_action(rid, "Train the operators")
    m.verify_failure_report(rid, "worked")
    words = ("2 corrective actions are still open (Fit a new seal and 1 more). Mark each done or dropped, "
             "then close.")
    assert m.failure_report(rid)["can"] == {"close": False, "reasons": [words]}
    with pytest.raises(Invalid) as refused:
        m.set_failure_report_status(rid, "closed", note="Signed off")
    assert str(refused.value) == words
    m.update_corrective_action(rid, seal, status="done")
    one = m.failure_report(rid)["can"]["reasons"]
    assert one == ["1 corrective action is still open (Train the operators). Mark each done or dropped, then close."]
    trained = next(a["id"] for a in m.failure_report(rid)["actions"] if a["status"] == "open")
    m.update_corrective_action(rid, trained, status="dropped")
    assert m.failure_report(rid)["can"] == {"close": True}
    assert m.set_failure_report_status(rid, "closed")["status"] == "closed"
    # Rejecting and no fault found stay allowed with actions open.
    other = _file(m, ids["pump"], "Noisy")["id"]
    m.add_corrective_action(other, "Check the bearing")
    assert m.set_failure_report_status(other, "rejected", note="Not a failure")["status"] == "rejected"
    m.set_failure_report_status(other, "reported")
    assert m.set_failure_report_status(other, "no_fault_found", note="Bench test passed")["status"] == "no_fault_found"


def test_a_report_closed_before_the_rule_stays_closed(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    m.add_corrective_action(rid, "Fit a new seal")
    m.verify_failure_report(rid, "worked")
    # As the log has it from before the rule: closed with an action still open. Nothing rewrites it.
    m._emit("failure_report.status", {"id": rid, "status": "closed", "note": "Old sign-off", **m._report_stamp("Ana")})
    old = m.failure_report(rid)
    assert old["status"] == "closed" and old["open_actions"] == 1 and old["closed"]["by"] == "Ana"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before and m.failure_report(rid)["status"] == "closed"
    # Reopened, the rule applies to closing again.
    m.set_failure_report_status(rid, "verifying")
    with pytest.raises(Invalid, match="1 corrective action is still open"):
        m.set_failure_report_status(rid, "closed")


def test_the_close_rule_over_the_route(api):
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Leak"}).json()["id"]
    api.post(f"{M}/failure-reports/{rid}/actions", json={"what": "Fit a new seal"})
    api.put(f"{M}/failure-reports/{rid}/verification", json={"result": "worked"})
    refused = api.post(f"{M}/failure-reports/{rid}/status", json={"status": "closed"})
    assert refused.status_code == 422 and "1 corrective action is still open (Fit a new seal)" in refused.text
    assert api.get(f"{M}/failure-reports/{rid}").json()["status"] == "reported"


def test_the_close_rule_over_mcp(env):  # noqa: F811
    async def flow(client):
        pos = _ok(await _do(client, "maintenance", "positions.create", name="Pump"))
        r = _ok(await _do(client, "maintenance", "failure_reports.file", position_id=pos["id"], title="Leak"))
        _ok(await _do(client, "maintenance", "failure_reports.add_action", report_id=r["id"], what="Fit seal"))
        _ok(await _do(client, "maintenance", "failure_reports.verify", report_id=r["id"], result="worked"))
        return await _do(client, "maintenance", "failure_reports.set_status", report_id=r["id"], status="closed")

    out = _session(env["token"], flow)
    assert out.is_error and "1 corrective action is still open (Fit seal)" in out.content[0].text


# ---- numbers from the log's counter (Dec 2026) -------------------------------------------

def test_two_processes_sharing_a_log_never_share_a_number(shared_mongo):
    from backend.maintenance.store import MongoEventLog

    a = Maintenance(GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo())), ORG, "ana")
    b = Maintenance(GraphStore(":memory:", PROJECTORS, MongoEventLog(shared_mongo())), ORG, "ben")
    pump = a.create_position("Pump")["id"]
    b.s.sync()

    def burst(who):
        return [who.file_failure_report(pump, "Seal leaking")["number"] for _ in range(50)]

    numbers = [n for got in _together(lambda: burst(a), lambda: burst(b)) for n in got]
    assert len(numbers) == 100 and len(set(numbers)) == 100
    a.s.sync()
    b.s.sync()
    assert a.s.snapshot() == b.s.snapshot()
    before = a.s.snapshot()
    a.s.rebuild()
    assert a.s.snapshot() == before


def test_the_shared_logs_counter_gives_each_number_once(shared_mongo, monkeypatch):
    """The stand-in for MongoDB as well: each look at the counter waits a moment first, so another's
    count between adding one and reading it back would give both the same number."""
    import time

    import mongomock

    from backend.maintenance.store import MongoEventLog

    look = mongomock.collection.Collection.find_one

    def slowly(self, *args, **kwargs):
        time.sleep(0.002)
        return look(self, *args, **kwargs)

    monkeypatch.setattr(mongomock.collection.Collection, "find_one", slowly)
    logs = [MongoEventLog(shared_mongo()) for _ in range(3)]
    taken = [n for got in _together(*[lambda log=log: [log.next_number(ORG, "failure_report", floor=0) for _ in range(10)]
                                      for log in logs]) for n in got]
    assert sorted(taken) == list(range(1, 31))


def test_the_counter_starts_from_the_numbers_already_there_and_never_goes_back(m):
    from backend.maintenance import purge

    ids = _plant(m)
    # Reports numbered before the counter existed (as the log has them): the counter carries on after them.
    for n in (1, 2, 7):
        m._emit("failure_report.filed", {"id": f"old-{n}", "number": n, "position_id": ids["fan"],
                                         "title": f"Old {n}", "occurred_on": "2026-01-01", **m._report_stamp("Ana")})
    assert _file(m, ids["pump"])["number"] == 8
    events = len(m.s.events(ORG, limit=10_000))
    # A branch erased with its history (purge.py) takes FR-9 with it; the next is still FR-10.
    drone = m.create_position("Drone")["id"]
    assert _file(m, drone, "Prop cracked")["number"] == 9
    gone = purge.closure(m.s, ORG, [drone])
    m.s.log.purge(ORG, purge.plan(m.s, ORG, gone)["seqs"], "2026-12-12")
    m.s.sync()
    assert max(r["number"] for r in m.s.nodes(ORG, "FailureReport")) == 8
    assert _file(m, ids["pump"])["number"] == 10
    assert len(m.s.events(ORG, limit=10_000)) == events + 3
    # Numbers are per workspace.
    other = Maintenance(m.s, "user-fr-other", "x")
    assert _file(other, other.create_position("Pump")["id"])["number"] == 1
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_both_logs_count_from_the_floor_and_never_lower(shared_mongo):
    from backend.maintenance.store import MongoEventLog

    for log in (GraphStore(":memory:", PROJECTORS).log, MongoEventLog(shared_mongo())):
        assert log.next_number(ORG, "FailureReport", 0) == 1
        assert log.next_number(ORG, "FailureReport", 0) == 2
        assert log.next_number(ORG, "FailureReport", 5) == 6  # raised to what's in use
        assert log.next_number(ORG, "FailureReport", 3) == 7  # never lowered
        assert log.next_number("another-org", "FailureReport", 0) == 1
        assert log.next_number(ORG, "WorkOrder", 0) == 1


# ---- who added each action, and who finished it (Dec 2026) -------------------------------

def test_each_action_says_who_added_it_and_who_finished_it(m):
    ids = _plant(m)
    rid = _file(m, ids["pump"])["id"]
    seal = m.add_corrective_action(rid, "Fit a new seal", by="Ana")["actions"][0]["id"]
    train = m.add_corrective_action(rid, "Train the operators", by="Ana")["actions"][1]["id"]
    m.update_corrective_action(rid, seal, owner="Sam", by="Cy")  # not a status change: nothing ended
    assert m.failure_report(rid)["actions"][0]["ended"] is None
    done = m.update_corrective_action(rid, seal, status="done", done_on="2026-11-01", by="Ben")["actions"][0]
    assert done["added"] == {"on": m.today(), "by": "Ana"}
    assert done["ended"] == {"on": m.today(), "by": "Ben", "status": "done"} and done["done_on"] == "2026-11-01"
    dropped = m.update_corrective_action(rid, train, status="dropped", by="Cy")["actions"][1]
    assert dropped["ended"] == {"on": m.today(), "by": "Cy", "status": "dropped"}
    # Reopened: cleared; done again by someone else: theirs.
    assert m.update_corrective_action(rid, seal, status="open", by="Ana")["actions"][0]["ended"] is None
    again = m.update_corrective_action(rid, seal, status="done", by="Dee")["actions"][0]
    assert again["ended"]["by"] == "Dee"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_the_read_carries_who_finished_an_action(api):
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Leak"}).json()["id"]
    aid = api.post(f"{M}/failure-reports/{rid}/actions", json={"what": "Fit seal"}).json()["actions"][0]["id"]
    api.patch(f"{M}/failure-reports/{rid}/actions/{aid}", json={"status": "done"})
    [action] = api.get(f"{M}/failure-reports/{rid}").json()["actions"]
    assert action["added"]["by"] == "Frances" and action["ended"]["by"] == "Frances"
    assert action["ended"]["status"] == "done"


# ---- past reports from a sheet (Dec 2026) ------------------------------------------------

def _sheet(ids):
    return [
        {"Position": "Plant > Area > Pump", "Title": "Seal leaking", "Occurred on": "2025-03-18",
         "Reported on": "2025-03-19", "Found by": "Sam", "Consequence": "Operational", "Failure mode": "Seal worn",
         "Reference": "OLD-7", "Status": "Closed", "Root cause category": "Wear", "Root cause": "Old seal",
         "Investigation notes": "Faces scored", "Action 1 what": "Fit a new seal", "Action 1 owner": "Ben",
         "Action 1 done on": "2025-03-20", "Action 2 what": "Add a flush check", "Action 2 status": "dropped",
         "Closed on": "2025-04-01", "Closed by": "Ana", "Note": "Signed off at the review"},
        {"position": ids["fan"], "title": "Belt snapped", "occurred_on": "2023-01-02", "reference": "OLD-3",
         "status": "investigating", "action_1_what": "Order belts", "verification_result": "unclear",
         "verified_on": "2023-02-01"},
        {"position": "Plant > Area > Pump", "title": "Removed for test", "occurred_on": "2025-05-05",
         "status": "No fault found", "closed_on": "2025-05-10", "note": "Bench test passed", "item_serial": "mu-7",
         "reference": "OLD-9"},
    ]


def test_past_reports_come_in_with_their_history(m):
    from backend.maintenance import report_import

    ids = _plant(m)
    _file(m, ids["fan"], "Filed here first")  # FR-1
    rows = _sheet(ids)
    dry = report_import.run(m, rows, dry_run=True)
    assert dry == {"sheet": "failure_reports", "dry_run": True, "rows": 3, "reports": 3,
                   "by_status": {"investigating": 1, "closed": 1, "no_fault_found": 1}, "skipped": []}
    assert len(m.s.nodes(ORG, "FailureReport")) == 1  # a dry run writes nothing
    done = report_import.run(m, rows, dry_run=False, by="Frances")
    # The next numbers, in the order they occurred.
    assert [(x["row"], x["label"]) for x in done["imported"]] == [(2, "FR-3"), (3, "FR-2"), (4, "FR-4")]
    seal = m.failure_report(done["imported"][0]["id"])
    assert seal["status"] == "closed" and seal["reference"] == "OLD-7" and seal["verification"] is None
    assert seal["closed"] == {"on": "2025-04-01", "by": "Ana", "note": "Signed off at the review"}
    assert (seal["occurred_on"], seal["filed_on"], seal["found_by"], seal["consequence"]) == (
        "2025-03-18", "2025-03-19", "Sam", "operational")
    assert seal["failure_mode"]["text"] == "Seal worn" and seal["item"]["serial"] == "MU-7"
    assert seal["investigation"]["root_cause_category"] == "wear" and seal["investigation"]["notes"] == "Faces scored"
    assert [(a["what"], a["status"], a["done_on"], a["owner"]) for a in seal["actions"]] == [
        ("Fit a new seal", "done", "2025-03-20", "Ben"), ("Add a flush check", "dropped", None, "")]
    assert seal["actions"][0]["ended"] == {"on": "2025-03-20", "by": "", "status": "done"}
    assert [(h["at"][:10], h["by"], h["change"]) for h in seal["history"]] == [
        ("2025-03-19", "", "Reported"), ("2025-04-01", "Ana", "Closed: Signed off at the review"),
        (seal["history"][-1]["at"][:10], "Frances", "Imported: OLD-7")]
    # It counts in the life data like any other report: the fitted item failed that day.
    assert seal["life_data"]["counts"] is True and seal["life_data"]["on"] == "2025-03-18"
    belt = m.failure_report(done["imported"][1]["id"])
    assert belt["status"] == "investigating" and belt["verification"]["result"] == "unclear"
    assert belt["item"] is None and belt["open_actions"] == 1
    nff = m.failure_report(done["imported"][2]["id"])
    assert nff["no_fault_found"]["note"] == "Bench test passed" and nff["life_data"]["counts"] is False
    # Searchable by its old number.
    assert [r["label"] for r in m.failure_reports(q="old-7")["reports"]] == ["FR-3"]
    # Running the same file again skips every row, and says why.
    again = report_import.run(m, rows, dry_run=False, by="Frances")
    assert again["reports"] == 0 and [s["row"] for s in again["skipped"]] == [2, 3, 4]
    assert again["skipped"][0]["why"] == "a report with this reference is already here (FR-3)"
    assert len(m.s.nodes(ORG, "FailureReport")) == 4
    # An imported report carries on as any other: reopened, closing needs a verification.
    m.set_failure_report_status(seal["id"], "verifying")
    with pytest.raises(Invalid, match="Record a verification first"):
        m.set_failure_report_status(seal["id"], "closed")
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_every_row_is_checked_first_and_each_error_names_its_row_and_column(m):
    from backend.maintenance import report_import

    ids = _plant(m)
    bad = [
        {"position": "Plant > Nowhere", "title": "", "occurred_on": "someday"},
        {"position": ids["pump"], "title": "Fine", "occurred_on": "2024-01-01", "status": "closed"},
        {"position": ids["pump"], "title": "Odd", "occurred_on": "2024-01-01", "consequence": "terrible",
         "action_1_owner": "Ben", "item_serial": "nope", "note": "x", "verified_on": "2024-02-01",
         "reference": "R1"},
        {"position": ids["pump"], "title": "Twin", "occurred_on": "2199-01-01", "reference": "r1"},
    ]
    with pytest.raises(Invalid) as err:
        report_import.run(m, bad, dry_run=False)
    text = str(err.value)
    for part in ("Row 2, position: no position 'Plant > Nowhere'", "Row 2, title:", "Row 2, occurred_on:",
                 "Row 3, closed_on: a closed report needs the date it ended", "Row 4, consequence:",
                 "Row 4, action_1_what:", "Row 4, item_serial: no item", "Row 4, note: goes with status closed",
                 "Row 4, verification_result:", "Row 5, reference: the same reference as row 4",
                 "Row 5, occurred_on: 2199-01-01 is in the future"):
        assert part in text, part
    assert m.s.nodes(ORG, "FailureReport") == []  # nothing written
    with pytest.raises(Invalid, match="Columns not in the failure_reports sheet: colour"):
        report_import.run(m, [{"position": ids["pump"], "title": "x", "occurred_on": "2024-01-01", "colour": "red"}])


def test_the_sheet_round_trips(m):
    from backend.maintenance import report_import

    ids = _plant(m)
    done = report_import.run(m, _sheet(ids), dry_run=False, by="Frances")
    rid = _file(m, ids["pump"], "Filed by hand", failure_mode_text="Bearing worn")["id"]
    rows = report_import.export_rows(m, [x["id"] for x in done["imported"]] + [rid])
    assert rows[0]["position"] == "Plant > Area > Pump" and rows[0]["reference"] == "OLD-7"
    assert rows[0]["action_2_status"] == "dropped" and rows[0]["closed_by"] == "Ana"
    assert rows[3]["id"] == rid and rows[3]["failure_mode"] == "Bearing worn"
    # Back into the same workspace: every row is already here.
    assert report_import.run(m, rows)["reports"] == 0
    # Into another workspace with the same tree: the same reports, numbered there.
    other = Maintenance(m.s, "user-fr-copy", "x")
    _plant(other)
    copied = report_import.run(other, rows, dry_run=False, by="Frances")
    assert copied["reports"] == 4
    back = report_import.export_rows(other, [x["id"] for x in copied["imported"]])
    keep = [c for c in report_import.COLUMNS if c not in ("id", "item_serial", "reference")]
    assert [{c: r[c] for c in keep} for r in back] == [{c: r[c] for c in keep} for r in rows]


def test_import_and_export_over_mcp(env):  # noqa: F811
    async def flow(client):
        plant = _ok(await _do(client, "maintenance", "positions.create", name="Plant"))
        _ok(await _do(client, "maintenance", "positions.create", name="Pump", parent_id=plant["id"]))
        rows = [{"position": "Plant > Pump", "title": "Seal leaking", "occurred_on": "2024-03-18",
                 "reference": "OLD-1", "closed_on": "2024-04-01", "note": "Done"}]
        dry = _ok(await _do(client, "maintenance", "workspace.import_history", sheet="failure_reports", rows=rows))
        done = _ok(await _do(client, "maintenance", "workspace.import_history", sheet="failure_reports", rows=rows,
                             dry_run=False))
        bad = await _do(client, "maintenance", "workspace.import_history", sheet="failure_reports",
                        rows=[{"position": "Nowhere", "title": "x", "occurred_on": "2024-01-01"}])
        sheet = _ok(await _list(client, "failure_reports", format="sheet"))
        return dry, done, bad, sheet

    dry, done, bad, sheet = _session(env["token"], flow)
    assert dry["dry_run"] is True and dry["reports"] == 1
    assert done["imported"][0]["label"] == "FR-1"
    assert bad.is_error and "Row 2, position: no position 'Nowhere'" in bad.content[0].text
    assert sheet["sheet"] == "failure_reports" and sheet["rows"][0]["reference"] == "OLD-1"
    assert sheet["rows"][0]["status"] == "closed" and "data_notice" in sheet


#: What a request may put in any field: each is taken, or refused with a reason.
ODD_VALUES = (5, True, [], ["x"], {}, {"a": 1}, "nope", None)


def test_a_field_a_change_doesnt_take_is_named(api):
    """Whatever a request calls a field, the names the route itself uses included, the answer says
    which one is wrong and nothing changes."""
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Seal leaking"}).json()["id"]
    report = api.post(f"{M}/failure-reports/{rid}/actions", json={"what": "New seal"}).json()
    paths = {f"{M}/failure-reports/{rid}": "title", f"{M}/failure-reports/{rid}/actions/{report['actions'][0]['id']}": "what"}
    for path, known in paths.items():
        for name in ("report_id", "action_id", "self", "fn", "args", "position_id", "nope"):
            r = api.patch(path, json={known: "Changed", name: "x"})
            assert r.status_code == 422 and name in r.json()["detail"], (path, name, r.text)
    assert api.get(f"{M}/failure-reports/{rid}").json()["history"] == report["history"]


def test_a_value_a_change_cant_use_is_refused(api):
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Pump"}).json()
    rid = api.post(f"{M}/failure-reports", json={"position_id": pump["id"], "title": "Seal leaking"}).json()["id"]
    action = api.post(f"{M}/failure-reports/{rid}/actions", json={"what": "New seal"}).json()["actions"][0]["id"]
    fields = {f"{M}/failure-reports/{rid}": Maintenance._REPORT_EDITS,
              f"{M}/failure-reports/{rid}/actions/{action}": _ACTION_FIELDS}
    for path, names in fields.items():
        for name in (*names, "by"):
            for value in ODD_VALUES:
                r = api.patch(path, json={name: value})
                assert r.status_code in (200, 404, 422), (path, name, value, r.text)
