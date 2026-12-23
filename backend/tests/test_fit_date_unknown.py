"""Fitting an item needs the date it went in, or an explicit "date unknown" (Dec 2026). Before, the
API, the tree import and the Fit form recorded today as an exact fitted date when none was given,
so every age-based result treated an old part as new.

An unknown date is stored as the day it was recorded with from_precision "unknown" ("fitted on or
before this day"): its age is at least the days since, life data counts it as lasting at least that
long (right-censored, even when it failed), and the age-based results say the date is unknown."""

from datetime import datetime, timezone

import pytest

from backend.maintenance import forecast, hierarchy
from backend.maintenance.service import FIT_DATE_NEEDED, PROJECTORS, Invalid, Maintenance, date_text
from backend.maintenance.store import GraphStore

TODAY = "2026-12-01"


@pytest.fixture
def m(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))
    out = Maintenance(GraphStore(":memory:", PROJECTORS), "org-fit-date", "tester")
    out.today = lambda: TODAY
    return out


def test_the_api_path_refuses_a_fit_with_no_date(m):
    pid = m.create_position("Pump P-1")["id"]
    with pytest.raises(Invalid) as err:
        m.fit(pid, new_item={"name": "Seal"}, require_date=True)
    assert str(err.value) == FIT_DATE_NEEDED
    assert m.current_fitment(pid) is None


def test_date_unknown_is_recorded_as_on_or_before_today(m):
    pid = m.create_position("Pump P-1")["id"]
    m.fit(pid, new_item={"name": "Seal"}, date_unknown=True, require_date=True)
    f = m.current_fitment(pid)
    assert f["from"] == TODAY and f["from_precision"] == "unknown"
    assert date_text(f["from"], f["from_precision"]) == "Unknown (by 1 Dec 2026)"
    # from_precision "unknown" says the same.
    other = m.create_position("Pump P-2")["id"]
    m.fit(other, new_item={"name": "Seal 2"}, from_precision="unknown")
    assert m.current_fitment(other)["from_precision"] == "unknown"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_life_data_counts_an_unknown_start_as_a_lower_bound(m, monkeypatch):
    """Recorded on 1 Jun 2026 with the date unknown, failed on 1 Dec 2026: it lasted at least 183
    days, so a right-censored row at 183 (c = 1), never an exact failure at 183."""
    pid = m.create_position("Pump P-1")["id"]
    m.today = lambda: "2026-06-01"
    m.fit(pid, new_item={"name": "Seal"}, date_unknown=True)
    m.today = lambda: TODAY
    m.remove(pid, on=TODAY, reason="failure", failure_mode_text="Leak")
    rows = m.life_data(pid)
    assert len(rows) == 1
    row = rows[0]
    assert (row["x"], row["c"], row["from_precision"]) == (183, 1, "unknown")
    assert "xl" not in row and "unknown" in row["note"]


def test_an_age_based_result_says_the_date_is_unknown(m):
    from backend.maintenance import rbd_tree_plan

    pid = m.create_position("Pump P-1")["id"]
    m.fit(pid, new_item={"name": "Seal"}, date_unknown=True)
    age = rbd_tree_plan.block_age(m, m.s.node(m.org, pid), "days")
    assert age["age"] == 0 and age["fitted_date_unknown"] is True
    assert "fitted date unknown" in age["note"]


def test_correcting_the_date_makes_it_exact(m):
    pid = m.create_position("Pump P-1")["id"]
    m.fit(pid, new_item={"name": "Seal"}, date_unknown=True)
    f = m.current_fitment(pid)
    m.correct_fitment(f["id"], start="2025-06-02")
    f = m.current_fitment(pid)
    assert f["from"] == "2025-06-02" and f.get("from_precision") in (None, "exact")


def _rows(recs):
    return {"hierarchy": [(i, {h: r.get(h, "") for _, h, _ in hierarchy.COLUMNS}) for i, r in enumerate(recs, start=2)]}


def test_the_import_says_a_reading_gives_the_age(m):
    """Fitted on an unknown date with a counter reading beside it: the reading is the age, and the
    preview says so instead of "from today, the least it can be"."""
    row = {"Path": "Site > Pump", "Name": "Pump", "Fitted item": "Seal A", "Installed on": "unknown",
           "Counter": "hours", "Reading": "30000"}
    site = {"Path": "Site", "Name": "Site"}
    said = hierarchy.run(m, _rows([site, row]), dry_run=True)["notes"][0]["text"]
    assert said == (f"1 item with Installed on unknown goes in as fitted on or before today ({TODAY}). In the counter's "
                    "unit the reading is the age, counted from the counter's 0. In days, its age counts from today, "
                    "the least it can be, and results say the date is unknown.")
    other = {"Path": "Site > Fan", "Name": "Fan", "Fitted item": "Belt", "Installed on": "unknown"}
    said = hierarchy.run(m, _rows([site, row, other]), dry_run=True)["notes"][0]["text"]
    assert "1 of them has a Reading." in said and "In days, and without a reading, their ages count from today" in said
    hierarchy.run(m, _rows([site, row]), dry_run=False)
    pump = next(p for p in m.s.nodes(m.org, "Position") if p["name"] == "Pump")
    age = forecast._use_age(m, pump["id"], m.current_fitment(pump["id"]), "hours", age_only=True)
    assert age["age"] == 30000


def test_no_date_but_what_it_has_run_since_fitting_is_its_age(m):
    """A depot's list of door engines has the km since each was fitted and no date: the km is the age."""
    rows = [{"Path": "Unit 1", "Name": "Unit 1"}, {"Path": "Unit 1 > Door engine", "Name": "Door engine", "Fitted item":
            "Engine 12", "Counter": "km", "Reading": "357940"}]
    out = hierarchy.run(m, _rows(rows), dry_run=True)
    assert out["ok"], out["problems"]
    assert "In the counter's unit the reading is the age, counted from the counter's 0" in out["notes"][0]["text"]
    hierarchy.run(m, _rows(rows), dry_run=False)
    pos = next(p for p in m.s.nodes(m.org, "Position") if p["name"] == "Door engine")
    fitted = m.current_fitment(pos["id"])
    assert fitted["from_precision"] == "unknown"  # never a date worked back from the km
    assert forecast._use_age(m, pos["id"], fitted, "km", age_only=True)["age"] == 357_940
    # A unit beside no figure says nothing of its age: still refused.
    rows[1]["Reading"] = ""
    assert not hierarchy.run(m, _rows([rows[0], {**rows[1], "Path": "Unit 1 > Door 2", "Name": "Door 2"}]), dry_run=True)["ok"]


def test_the_tree_import_needs_installed_on_or_unknown(m):
    site = {"Path": "Site", "Name": "Site"}
    blank = [site, {"Path": "Site > Pump", "Name": "Pump", "Fitted item": "Seal A"}]
    out = hierarchy.run(m, _rows(blank), dry_run=True)
    assert not out["ok"]
    assert any("Installed on is blank" in p["text"] for p in out["problems"])
    assert "what it has run since then (its unit in Counter, the figure in Reading)" in out["problems"][0]["text"]
    unknown = [site, {"Path": "Site > Pump", "Name": "Pump", "Fitted item": "Seal A", "Installed on": "Unknown"}]
    dry = hierarchy.run(m, _rows(unknown), dry_run=True)
    assert dry["ok"], dry["problems"]
    hierarchy.run(m, _rows(unknown), dry_run=False)
    pump = next(p for p in m.s.nodes(m.org, "Position") if p["name"] == "Pump")
    assert m.current_fitment(pump["id"])["from_precision"] == "unknown"
    # It exports as unknown, so it imports back the same.
    assert any(r.get("installed_on") == "unknown" for r in hierarchy.export(m)["hierarchy"])
