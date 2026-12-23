"""Plan records (plans.py): what each covers, its reviews, its versions and what changed between two, and
the year a plan comes to (plan_year.py), which is the forecast's. A rebuilt graph matches the live one."""

from datetime import date

import pytest

from backend.maintenance import plan_year, plans, service
from backend.maintenance.position_forecast import position_forecast
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore

ORG = "user-plans"


@pytest.fixture()
def clock(monkeypatch):
    now = {"on": date(2027, 1, 4)}
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: now["on"])
    return now


@pytest.fixture()
def m(clock):
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "alex")
    m.signed_in_as = "Alex Moss"
    return m


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _plant(m):
    """A place with two pumps; pump A has a seal and a motor, and a quarterly visit."""
    site = m.create_location("North Plant")["id"]
    pump = m.create_position("Feed pump A", location_id=site)["id"]
    seal = m.create_position("Mechanical seal", parent_id=pump)["id"]
    motor = m.create_position("Motor", parent_id=pump)["id"]
    other = m.create_position("Feed pump B", location_id=site)["id"]
    t = {
        "grease": m.create_task(pump, "Grease bearings", 3, unit="months", source="oem")["id"],
        "leaks": m.create_task(seal, "Check for leaks", 1, unit="months")["id"],
        "vibration": m.create_task(motor, "Vibration check", 6, unit="months")["id"],
        "look": m.create_task(other, "Look over", 1, unit="months")["id"],
        "fence": m.create_task(None, "Walk the fence", 6, unit="months", location_id=site)["id"]}
    m.set_task_cost(t["grease"], 120)
    m.set_task_resources(t["leaks"], {"labour": [{"trade": "Fitter", "people": 1, "hours": 0.5}]})
    m.set_task_resources(t["vibration"], {"labour": [{"trade": "Technician", "people": 2, "hours": 1}]})
    visit = m.create_package("Quarterly visit", position_id=pump, every=3, unit="months", anchor="2027-02-01",
                             tasks=[{"task_id": t["grease"]}])["id"]
    return {"site": site, "pump": pump, "seal": seal, "motor": motor, "other": other, "visit": visit, **t}


def test_a_plan_record_changes_nothing_but_itself(m):
    p = _plant(m)
    table, page = m.task_table(position_id=p["pump"]), m.plan_page(p["pump"])
    plan = m.create_plan(p["pump"], owner="Priya Nair", reason="Critical to the plant", review_every=1,
                         review_unit="years")
    assert plan["name"] == "Feed pump A" and plan["subject"] == {"kind": "position", "id": p["pump"], "name": "Feed pump A"}
    assert plan["version"] == 0 and plan["versions"] == [] and plan["next_review"] == "2028-01-04"
    assert plan["by"] == "alex" and plan["by_name"] == "Alex Moss" and plan["review_due"] is False
    assert m.task_table(position_id=p["pump"]) == table
    after = m.plan_page(p["pump"])
    assert {k: v for k, v in after.items() if k != "plan"} == {k: v for k, v in page.items() if k != "plan"}
    assert page["plan"] is None and after["plan"]["id"] == plan["id"]
    assert [x["id"] for x in m.plans()] == [plan["id"]]
    _same_after_rebuild(m)


def test_reviews_run_from_the_day_it_was_reviewed(m, clock):
    p = _plant(m)
    plan = m.create_plan(p["pump"], review_every=6)
    assert plan["next_review"] == "2027-07-04"
    clock["on"] = date(2027, 7, 10)
    assert m.plan(plan["id"])["review_due"] is True
    done = m.update_plan(plan["id"], reviewed=True)
    assert done["last_review"] == "2027-07-10" and done["next_review"] == "2028-01-10" and not done["review_due"]
    assert m.update_plan(plan["id"], next_review="2027-12-01")["next_review"] == "2027-12-01"
    none = m.update_plan(plan["id"], review_every=0, next_review=None)
    assert none["review_every"] is None and none["next_review"] is None
    for bad in (1.5, -1, 121, "often", True):
        with pytest.raises(Invalid, match="whole number from 1 to 120"):
            m.update_plan(plan["id"], review_every=bad)
    logged = m.s.event_count(ORG)
    m.update_plan(plan["id"], owner="")  # nothing different: nothing written
    assert m.s.event_count(ORG) == logged
    _same_after_rebuild(m)


def test_a_part_with_its_own_plan_is_left_out_of_the_one_above(m):
    p = _plant(m)
    whole = m.create_plan(p["pump"])
    assert {t["name"] for t in m.plan_page(p["pump"])["tasks"]} == {"Grease bearings", "Check for leaks", "Vibration check"}
    motor = m.create_plan(p["motor"], name="Motor plan")
    page = m.plan_page(p["pump"])
    assert {t["name"] for t in page["tasks"]} == {"Grease bearings", "Check for leaks"}
    assert page["covers"].pop("left_out") == [
        {"plan": {"id": motor["id"], "name": "Motor plan"},
         "subject": {"kind": "position", "id": p["motor"], "name": "Motor"}}]
    # What a new task here can go on: the asset first, then what's inside it.
    assert [x["id"] for x in page["covers"].pop("on")] == [p["pump"], p["seal"]]
    assert page["covers"] == {"positions": 2, "places": 0}
    # A place's plan leaves out an asset with its own, and covers the rest there.
    m.create_plan(p["site"])
    site = m.plan_page(p["site"])
    assert {t["name"] for t in site["tasks"]} == {"Look over", "Walk the fence"}
    assert [x["subject"]["name"] for x in site["covers"]["left_out"]] == ["Feed pump A"]  # the motor's with it
    # Something with no plan of its own says whose covers it.
    assert m.plan_page(p["seal"])["covered_by"]["id"] == whole["id"]
    assert m.plan_page(p["other"])["covered_by"]["name"] == "North Plant"
    assert m.plan_page(p["pump"])["covered_by"] is None
    # What it's inside: the place first, then the assets above it.
    assert [(x["name"], x["kind"]) for x in m.plan_page(p["seal"])["path"]] == [("North Plant", "Location"), ("Feed pump A", "Position")]
    assert m.plan_page(p["site"])["path"] == []
    # Without the motor's plan, the pump's covers it again.
    m.retire_plan(motor["id"])
    assert "Vibration check" in {t["name"] for t in m.plan_page(p["pump"])["tasks"]}
    _same_after_rebuild(m)


def test_what_a_plan_record_refuses(m):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    with pytest.raises(Invalid, match="has a plan already"):
        m.create_plan(p["pump"])
    with pytest.raises(NotFound):
        m.create_plan("nope")
    with pytest.raises(NotFound):
        m.create_plan(p["grease"])  # a task isn't something a plan is for
    with pytest.raises(Invalid, match="no version 3"):
        m.compare_plan_versions(plan["id"], 3)
    d = m.open_draft("Longer", [{"do": "tasks.update", "args": {"task_id": p["grease"], "interval": 6}}], plan["id"])
    with pytest.raises(Invalid, match="Draft 1 .*is still to be issued"):
        m.retire_plan(plan["id"])
    m.withdraw_draft(d["id"])
    assert m.retire_plan(plan["id"], "Merged into the site's")["retired"] == plan["id"]
    with pytest.raises(Invalid, match="has been retired"):
        m.update_plan(plan["id"], name="x")
    with pytest.raises(Invalid, match="has been retired"):
        m.open_draft("Longer", [], plan["id"])
    assert m.plans() == []
    _same_after_rebuild(m)


def test_a_year_of_an_asset_is_its_forecast_without_failures(m):
    p = _plant(m)
    m.set_package_visit_cost(p["visit"], 200)
    year = plan_year.year_of(m, m.subtree_ids(p["pump"]))
    forecast = position_forecast(m, p["pump"], periods=12)
    assert forecast["totals"]["tasks"] == year["totals"]["tasks"] == 4 + 11 + 2 - 1
    assert forecast["totals"]["labour_hours"] == year["totals"]["labour_hours"]
    assert forecast["totals"]["planned_cost"] == year["totals"]["cost"]
    assert forecast["totals"]["visits_cost"] == year["totals"]["visit_cost"] == 800
    # Four visits, and a job each time a task in no package falls due.
    assert year["totals"]["visits"] == 4 and year["packages"][p["visit"]]["dates"] == [
        "2027-02-01", "2027-05-01", "2027-08-01", "2027-11-01"]
    assert year["totals"]["jobs"] == 4 + year["tasks"][p["leaks"]]["count"] + year["tasks"][p["vibration"]]["count"]
    # What nobody has entered isn't made up: it's counted.
    assert year["no_cost"] == 2 and year["no_hours"] == 1


def test_the_plan_page_says_why_each_task_exists_and_what_is_missing(m):
    p = _plant(m)
    leaks = m.add_failure_mode(p["seal"], "Seal leaks", consequence="environmental")["id"]
    m.link_task(p["leaks"], leaks)
    m.add_failure_mode(p["motor"], "Winding fails", consequence="operational")
    page = m.plan_page(p["pump"])
    rows = {t["name"]: t for t in page["tasks"]}
    assert [x["text"] for x in rows["Check for leaks"]["modes"]] == ["Seal leaks"]
    assert rows["Grease bearings"]["modes"] == [] and rows["Grease bearings"]["source"] == "oem"
    assert rows["Grease bearings"]["package"]["name"] == "Quarterly visit" and rows["Check for leaks"]["package"] is None
    assert rows["Grease bearings"]["every"] == "every 3 months" and rows["Check for leaks"]["every"] == "every month"
    assert rows["Grease bearings"]["year"] == {"next": "2027-02-01", "count": 4, "hours": None, "cost": 480.0, "parts": None}
    assert rows["Vibration check"]["hours_each"] == 2 and rows["Vibration check"]["cost_each"] is None
    assert [(x["text"], x["position"]["within"], x["position"]["name"]) for x in page["modes_without_task"]] == [
        ("Winding fails", "Feed pump A", "Motor")]
    assert page["modes"] == 2 and page["year"]["no_cost"] == 2 and page["year_note"] is None
    [pkg] = page["packages"]
    assert (pkg["name"], pkg["every"], pkg["tasks"], pkg["visits"], pkg["cost"], pkg["hours"]) == (
        "Quarterly visit", "every 3 months", 1, 4, 480.0, None)
    assert page["next_visits"][0] == {"on": "2027-02-01", "kind": "package", "id": p["visit"], "name": "Quarterly visit",
                                      "tasks": 1}
    with pytest.raises(NotFound):
        m.plan_page(p["grease"])


def test_too_many_tasks_to_add_up_leaves_the_year_out(m, monkeypatch):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    monkeypatch.setattr("backend.maintenance.forecasting.windows.MAX_TASKS", 2)
    page = m.plan_page(p["pump"])
    assert page["year"] is None and page["year_note"].startswith("More than 2 tasks here")
    assert len(page["tasks"]) == 3 and page["next_visits"] == []
    assert m.mark_plan_version(plan["id"])["versions"][0]["year"] is None  # and a version can still be marked


def _changes(p):
    return [{"do": "tasks.update", "args": {"task_id": p["grease"], "interval": 6}},
            {"ref": "n", "do": "tasks.create", "args": {"position_id": p["pump"], "name": "Paint the frame",
                                                        "interval": 2, "unit": "years"}},
            {"do": "tasks.retire", "args": {"task_id": p["leaks"]}},
            {"do": "tasks.update", "args": {"task_id": p["vibration"], "instructions": "Take readings at both bearings"}}]


def test_issuing_a_draft_gives_the_plan_its_next_version(m, clock):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    first = m.mark_plan_version(plan["id"], "As the maker says")
    assert first["version"] == 1 and first["issued_on"] == "2027-01-04"
    clock["on"] = date(2027, 2, 10)
    d = m.open_draft("Second issue", _changes(p), plan["id"])
    out = m.issue_draft(d["id"], note="After the first month")
    assert out["result"]["version"] == 2
    versions = m.plan(plan["id"])["versions"]
    assert [(v["version"], v["on"], v["note"], v["by_name"], (v["draft"] or {}).get("number")) for v in versions] == [
        (2, "2027-02-10", "After the first month", "Alex Moss", 1), (1, "2027-01-04", "As the maker says", "Alex Moss", None)]
    diff = m.compare_plan_versions(plan["id"], 1, 2)
    assert [t["name"] for t in diff["tasks"]["added"]] == ["Paint the frame"]
    assert [t["name"] for t in diff["tasks"]["removed"]] == ["Check for leaks"]
    assert {t["name"]: t["fields"] for t in diff["tasks"]["changed"]} == {
        "Grease bearings": [{"field": "every", "was": "every 3 months", "now": "every 6 months"}],
        "Vibration check": [{"field": "instructions", "wording": True}]}
    assert not diff["rebuilt"] and diff["a"]["year"]["from"] == "2027-01-04" and diff["b"]["year"]["from"] == "2027-02-10"
    _same_after_rebuild(m)


def test_the_words_come_from_rebuilding_each_version(m, clock):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    m.mark_plan_version(plan["id"])
    kept = m.compare_plan_versions(plan["id"], 1)
    clock["on"] = date(2027, 2, 10)
    m.issue_draft(m.open_draft("Second issue", _changes(p), plan["id"])["id"])
    clock["on"] = date(2027, 3, 1)
    m.update_task(p["vibration"], instructions="Take readings at all four bearings")  # after the version
    diff = m.compare_plan_versions(plan["id"], 1, 2, wording=True)
    [row] = [t for t in diff["tasks"]["changed"] if t["name"] == "Vibration check"]
    assert diff["rebuilt"] and row["fields"] == [
        {"field": "instructions", "wording": True, "was": "", "now": "Take readings at both bearings"}]
    [row] = m.compare_plan_versions(plan["id"], 2, wording=True)["tasks"]["changed"]
    assert row["fields"][0]["now"] == "Take readings at all four bearings"
    assert kept["tasks"] == {"added": [], "removed": [], "changed": []} and kept["b"]["version"] is None


def test_a_rebuilt_version_is_the_summary_kept_with_it(m, clock, monkeypatch):
    """The rebuild is the same reads on the same events, so it says what was kept, whatever came after."""
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    m.mark_plan_version(plan["id"])
    clock["on"] = date(2027, 2, 10)
    m.issue_draft(m.open_draft("Second issue", _changes(p), plan["id"])["id"])
    m.close_work_order(m.open_work_order(p["pump"], "Grease", task_id=p["grease"], type="preventive")["id"])
    kept = m.compare_plan_versions(plan["id"], 1, 2)
    monkeypatch.setattr(plans, "SUMMARY", 99)  # as if they had been kept in an earlier shape
    again = m.compare_plan_versions(plan["id"], 1, 2)
    assert again.pop("rebuilt") is True and kept.pop("rebuilt") is False and again == kept


def test_a_draft_for_no_plan_shows_on_the_plan_it_touches(m):
    p = _plant(m)
    m.open_draft("Longer", [{"do": "tasks.update", "args": {"task_id": p["leaks"], "interval": 2}}])
    m.open_draft("Another", [{"do": "tasks.create", "args": {"position_id": p["other"], "name": "Oil", "interval": 1,
                                                             "unit": "years"}}])
    assert [d["title"] for d in m.plan_page(p["pump"])["drafts"]] == ["Longer"]
    assert [d["title"] for d in m.plan_page(p["other"])["drafts"]] == ["Another"]
    assert [d["title"] for d in m.plan_page(p["site"])["drafts"]] == ["Another", "Longer"]


def test_a_preview_shows_the_next_year_before_and_after(m):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    d = m.open_draft("Second issue", _changes(p), plan["id"])
    before = plan_year.year_of(m, m.subtree_ids(p["pump"]))["totals"]
    year = m.preview_draft(d["id"])["year"]
    assert {k: year["before"][k] for k in before} == before
    m.issue_draft(d["id"])
    after = plan_year.year_of(m, m.subtree_ids(p["pump"]))["totals"]
    assert {k: year["after"][k] for k in after} == after  # what it said is what it came to
    rows = {t["name"]: (t["before"], t["after"]) for t in year["tasks"]}
    assert set(rows) == {"Check for leaks", "Grease bearings", "Paint the frame"}  # new wording moves no date
    assert rows["Paint the frame"] == (None, {"next": None, "count": 0, "hours": None, "cost": None})  # due in 2029
    assert rows["Check for leaks"][1] is None and rows["Grease bearings"][0]["count"] == 4
    assert year["before"]["labour_hours"] - year["after"]["labour_hours"] == rows["Check for leaks"][0]["hours"]
