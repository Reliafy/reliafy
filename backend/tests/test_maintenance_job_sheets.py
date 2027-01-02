"""What goes on paper for a job (Dec 2026, job_sheets.py): one job or several, in the order they'd be done, each
with its place, its parts by store and shelf, and what its page says."""

import pytest

from backend.maintenance import job_sheets
from backend.maintenance.core.errors import Invalid, LimitReached, NotFound
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _pump, _same_after_rebuild, _types, as_, db, m, today,
)


def _world(m):
    site = m.create_location("North site")["id"]
    store = m.create_location("Main store")["id"]
    plant = m.create_position("Plant", location_id=site)["id"]
    pump = m.create_position("Feed pump", tag="P-101", parent_id=plant)["id"]
    seal = m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]
    m.adjust_stock(seal, store, 3, "bought")
    m.set_stock_levels(seal, store, shelf="Rack 4")
    return pump, store, seal


def _job(m, on, title, **kw):
    return m.open_work_order(on, title, **kw)["id"]


def _titles(out):
    return [s["title"] for s in out["sheets"]]


def test_a_sheet_has_the_place_the_parts_and_what_the_page_says(m):
    pump, store, seal = _world(m)
    m.fit(pump, None, {"name": "Pump set", "serial": "SN-9"}, "2026-01-10")
    task = m.create_task(pump, "Replace the seal", interval=6, unit="months", start="2026-11-12", instructions="Drain it first.",
                         source="statutory", reference="AS 1234", checklist=[{"text": "Gland square"}])["id"]
    m.set_task_resources(task, {"spares": [{"name": "O-ring 40 mm", "qty": 2}], "access": {"permits": ["Isolation"]}})
    job = _job(m, pump, "Replace the seal", task_id=task, due="2026-11-12", notes="Ask for the crane.")
    m.plan_job_part(job, seal, 2)
    m.set_job_store(job, store)
    before = len(_types(m))
    out = m.job_sheets([job])
    [sheet] = out["sheets"]
    page = m.work_order(job)
    assert (out["today"], out["more"], out["visits"]) == ("2026-11-11", 0, 0)
    assert (sheet["within"], sheet["tag"], sheet["location"]["name"]) == (["Plant"], "P-101", "North site")
    assert sheet["item"]["serial"] == "SN-9"
    assert (sheet["day"], sheet["passed"]) == ("2026-11-12", False)
    assert sheet["parts"] == [
        {"part_number": "S-100", "name": "Mechanical seal", "quantity": 2, "unit": "each", "store": "Main store", "shelf": "Rack 4"},
        {"part_number": "", "name": "O-ring 40 mm", "quantity": 2, "unit": "", "store": "", "shelf": ""}]
    for key in ("number", "title", "notes", "instructions", "checklist", "needs", "people", "due"):
        assert sheet[key] == page[key], key
    assert sheet["needs"]["tasks"][0]["why"]["reference"] == "AS 1234"
    assert sheet["photos"] == 0 and not {"costs", "note_history"} & set(sheet)
    assert len(_types(m)) == before  # printing writes nothing


def test_parts_already_used_are_said_so(m):
    pump, store, seal = _world(m)
    job = _job(m, pump, "Replace the seal")
    m.plan_job_part(job, seal, 1)
    m.set_job_store(job, store)
    m.add_part_used(job, None, 1, part_id=seal, from_location_id=store)
    [row] = m.job_sheets(job)["sheets"][0]["parts"]
    assert (row["quantity"], row["used"], row["store"]) == (1, True, "")
    m.close_work_order(job, [{"kind": "other"}])
    [row] = m.job_sheets([job])["sheets"][0]["parts"]
    assert row["used"] is True


def test_a_finished_jobs_sheet_says_what_was_done(m):
    pump, _, _ = _world(m)
    job = _job(m, pump, "Look at the seal", due="2026-11-12")
    m.close_work_order(job, [{"kind": "inspect", "finding": "ok"}], notes="Dry as a bone.")
    [sheet] = m.job_sheets([job])["sheets"]
    assert sheet["status"] == "closed" and not sheet["passed"]
    assert [(a["kind"], a["finding"]) for a in sheet["actions"]] == [("inspect", "ok")]
    assert sheet["close_notes"] == "Dry as a bone."


def test_several_come_in_the_order_theyd_be_done(m):
    pump = _pump(m)
    later = _job(m, pump, "Later", due="2026-11-20")
    soon = _job(m, pump, "Soon", due="2026-11-12")
    urgent = _job(m, pump, "Urgent, the same day", due="2026-11-12")
    m.prioritise_work_orders([urgent], "urgent")
    late = _job(m, pump, "Late", due="2026-11-02")
    none = _job(m, pump, "No date")
    out = m.job_sheets([none, later, soon, urgent, late, soon])
    assert _titles(out) == ["Late", "Urgent, the same day", "Soon", "Later", "No date"]
    assert [s["passed"] for s in out["sheets"]] == [True, False, False, False, False]
    m.close_work_order(late, [{"kind": "other"}])
    assert m.job_sheets([late])["sheets"][0]["passed"] is False


def test_the_jobs_on_some_days(m):
    pump, store, seal = _world(m)
    fan = m.create_position("Fan")["id"]
    _job(m, pump, "Late", due="2026-11-02")
    _job(m, pump, "This week", due="2026-11-13")
    moved = _job(m, fan, "Planned for this week", due="2026-11-30")
    m.update_work_order(moved, planned_for="2026-11-12")
    m.assign_work_orders([moved], [{"uid": BEN["uid"]}])
    _job(m, pump, "Next week", due="2026-11-18")
    done = _job(m, pump, "Done", due="2026-11-12")
    m.close_work_order(done, [{"kind": "other"}])
    m.create_task(pump, "Grease it", interval=1, unit="months", start="2026-11-13")
    week = m.job_sheets(start="2026-11-09", end="2026-11-15")
    assert _titles(week) == ["Late", "Planned for this week", "This week"]  # today is one of the days, so late work too
    assert (week["from"], week["to"], week["late"], week["visits"]) == ("2026-11-09", "2026-11-15", True, 1)
    assert _titles(m.job_sheets(start="2026-11-09", end="2026-11-15", late=False)) == ["Planned for this week", "This week"]
    assert _titles(m.job_sheets(start="2026-11-16", end="2026-11-22")) == ["Next week"]
    assert _titles(m.job_sheets(start="2026-11-16", end="2026-11-22", late=True)) == ["Late", "Next week"]
    assert _titles(m.job_sheets(start="2026-11-12")) == ["Planned for this week"]
    assert _titles(m.job_sheets(start="2026-11-09", end="2026-11-15", person=BEN["uid"])) == ["Planned for this week"]
    assert _titles(m.job_sheets(start="2026-11-09", end="2026-11-15", on=fan)) == ["Planned for this week"]
    assert m.job_sheets(start="2027-06-07", end="2027-06-13", on=fan) == {
        "today": "2026-11-11", "from": "2027-06-07", "to": "2027-06-13", "late": False, "visits": 0, "more": 0, "sheets": []}


def test_what_can_be_asked_for(m, monkeypatch):
    pump = _pump(m)
    job = _job(m, pump, "One", due="2026-11-12")
    for given, error, words in (({}, Invalid, "which jobs"), ({"work_order_ids": []}, Invalid, "which jobs"),
                                ({"start": "2026-11-12", "end": "2026-11-01"}, Invalid, "1 to 62 days"),
                                ({"start": "2026-11-01", "end": "2027-02-01"}, Invalid, "1 to 62 days"),
                                ({"start": "2026-11-12", "priority": "soon"}, Invalid, "priority"),
                                ({"work_order_ids": [job, "nope"]}, NotFound, None), ({"start": "2026-11-12", "on": "nope"}, NotFound, None)):
        with pytest.raises(error, match=words):
            m.job_sheets(**given)
    monkeypatch.setattr(job_sheets, "MAX_SHEETS", 2)
    others = [_job(m, pump, f"Job {n}", due="2026-11-13") for n in range(3)]
    with pytest.raises((Invalid, LimitReached)):
        m.job_sheets([job, *others])
    out = m.job_sheets(start="2026-11-09", end="2026-11-15")
    assert (_titles(out), out["more"]) == (["One", "Job 0"], 2)


def test_a_packages_sheet_and_a_places(m, today):
    pump, _, _ = _world(m)
    oil = m.create_task(pump, "Change the oil", interval=1, unit="months", start="2026-11-16", checklist=[{"text": "Magnet clean"}])["id"]
    package = m.create_package("Monthly", position_id=pump, anchor="2026-11-16", every=1, unit="months", tasks=[oil])["id"]
    m.raise_package_visit(package)
    [sheet] = m.job_sheets(start="2026-11-16", end="2026-11-16")["sheets"]
    assert sheet["package"]["name"] == "Monthly" and [x["name"] for x in sheet["lines"]] == ["Change the oil"]
    assert [c["text"] for c in sheet["checklist"]] == ["Change the oil", "Magnet clean"]
    # Late, by its page's own count: the paper says the same.
    today.set("2026-12-01")
    [sheet] = m.job_sheets([sheet["id"]])["sheets"]
    page = m.work_order(sheet["id"])
    assert (sheet["overdue"], sheet["days_late"]) == (page["overdue"], page["days_late"]) == (True, 15)
    place = m.create_location("Workshop")["id"]
    item = m.create_item("Spare motor", serial="SM-1")["id"]
    for kw, subject in (({"location_id": place}, "location"), ({"item_id": item}, "item")):
        [sheet] = m.job_sheets([m.open_work_order(None, "Look at it", **kw)["id"]])["sheets"]
        assert sheet["subject"]["kind"] == subject and sheet["within"] == [] and sheet["parts"] == []
    assert sheet["item"]["serial"] == "SM-1"
