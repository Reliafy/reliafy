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


def test_a_year_of_an_asset_is_its_forecast_without_failures_and_the_day_a_year_on(m):
    p = _plant(m)
    m.set_package_visit_cost(p["visit"], 200)
    year = plan_year.year_of(m, m.subtree_ids(p["pump"]))
    # The two begun today fall due again a year on: once more than in the forecast, which ends the day before.
    assert year["tasks"][p["leaks"]]["count"] == 12 and year["tasks"][p["vibration"]]["count"] == 2
    forecast = position_forecast(m, p["pump"], periods=12)
    assert forecast["totals"]["tasks"] == 4 + 11 + 1 and year["totals"]["tasks"] == 4 + 12 + 2
    assert year["totals"]["labour_hours"] == forecast["totals"]["labour_hours"] + 0.5 + 2
    assert forecast["totals"]["planned_cost"] == year["totals"]["cost"]
    assert forecast["totals"]["visits_cost"] == year["totals"]["visit_cost"] == 800
    # Four visits, and a job each time a task in no package falls due.
    assert year["totals"]["visits"] == 4 and year["packages"][p["visit"]]["dates"] == [
        "2027-02-01", "2027-05-01", "2027-08-01", "2027-11-01"]
    assert year["totals"]["jobs"] == 4 + year["tasks"][p["leaks"]]["count"] + year["tasks"][p["vibration"]]["count"]
    # What nobody has entered isn't made up: it's counted.
    assert year["no_cost"] == 2 and year["no_hours"] == 1


def test_work_done_as_often_as_it_says_counts_that_often_a_year_whichever_day_you_look(m, clock, monkeypatch):
    """Today's date comes round once in a year: at its start for what's due today, at its end for what isn't."""
    clock["on"] = date(2026, 12, 11)
    pump = m.create_position("Cooling water pump 1")["id"]
    t = {"done today": m.create_task(pump, "Clean the strainer", 12, "months", last_done="2026-12-11")["id"],
         "due today": m.create_task(pump, "Test the trip", 12, "months", last_done="2025-12-11")["id"],
         "late": m.create_task(pump, "Check the guards", 12, "months", last_done="2025-11-20")["id"],
         "in between": m.create_task(pump, "Paint the frame", 1, "years", last_done="2026-06-01")["id"],
         "monthly, today": m.create_task(pump, "Grease", 1, "months", last_done="2026-12-11")["id"],
         "monthly, due today": m.create_task(pump, "Look over", 1, "months", last_done="2026-11-11")["id"],
         "every other year": m.create_task(pump, "Open it up", 2, "years", last_done="2026-12-11")["id"]}
    yearly = m.create_package("Yearly service", position_id=pump, every=12, unit="months", anchor="2027-12-11",
                              tasks=[m.create_task(pump, "Change the oil", 12, "months", last_done="2026-12-11")["id"]])["id"]
    m.set_task_cost(t["done today"], 90)
    page = m.plan_page(pump)
    counts = {x["name"]: x["year"]["count"] for x in page["tasks"]}
    assert counts == {"Clean the strainer": 1, "Test the trip": 1, "Check the guards": 1, "Paint the frame": 1, "Grease": 12,
                      "Look over": 12, "Open it up": 0, "Change the oil": 1}
    [pkg] = page["packages"]
    assert (pkg["id"], pkg["visits"], page["year"]["visits"], page["year"]["cost"]) == (yearly, 1, 1, 90)
    monkeypatch.setattr(plans, "NEXT_VISITS", 60)
    assert [v["on"] for v in plans._next_visits(plan_year.year_of(m, {pump})) if v["id"] == yearly] == ["2027-12-11"]
    # A month on, and a month before the visit, it's still once a year.
    for on in (date(2027, 1, 11), date(2027, 11, 10)):
        clock["on"] = on
        assert m.plan_page(pump)["packages"][0]["visits"] == 1
    _same_after_rebuild(m)


def test_a_year_says_the_days_each_task_is_held_and_who_does_it(m):
    p = _plant(m)
    m.set_working_days(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], [], "after")
    m.update_task(p["leaks"], trade="Operator")
    year = plan_year.year_of(m, m.subtree_ids(p["pump"]), months=4)
    leaks, grease = year["tasks"][p["leaks"]], year["tasks"][p["grease"]]
    # Saturday 3 April's is held on the Monday; the forecast's own dates, and its totals, are as they were.
    assert leaks["days"] == ["2027-02-04", "2027-03-04", "2027-04-05", "2027-05-04"]
    assert leaks["dates"] == ["2027-02-04", "2027-03-04", "2027-04-04", "2027-05-04"] and leaks["count"] == 4
    assert leaks["trade"] == "Operator" and leaks["labour"] == [("Fitter", 0.5)] and grease["labour"] == []
    assert leaks["job"] is None and grease["days"] == ["2027-02-01", "2027-05-03"]  # its package's: the 1st is a Saturday
    job = m.open_work_order(p["seal"], "Leaks", task_id=p["leaks"], due="2027-02-04")
    assert plan_year.year_of(m, {p["seal"]}, months=4)["tasks"][p["leaks"]]["job"] == job["id"]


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
                                      "tasks": 1, "overdue": False}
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


def _reworded(m, clock, plan, p):
    """Two versions of a plan with different words, and different ones again since."""
    m.update_task(p["grease"], checklist=["Wipe the nipple", "Two strokes"])
    m.mark_plan_version(plan["id"])
    clock["on"] = date(2027, 2, 10)
    m.issue_draft(m.open_draft("Second issue", _changes(p), plan["id"])["id"])
    clock["on"] = date(2027, 3, 1)
    m.update_task(p["vibration"], instructions="Take readings at all four bearings")


def _words(diff, name="Vibration check"):
    [row] = [t for t in diff["tasks"]["changed"] if t["name"] == name]
    return row["fields"]


def test_a_version_keeps_its_words_so_comparing_never_reads_the_log(m, clock, monkeypatch):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    _reworded(m, clock, plan, p)
    monkeypatch.setattr(type(m), "_as_at_versions", lambda *a: pytest.fail("read the log"))
    diff = m.compare_plan_versions(plan["id"], 1, 2, wording=True)
    assert _words(diff) == [{"field": "instructions", "wording": True, "was": "", "now": "Take readings at both bearings"}]
    assert (diff["rebuilt"], diff["no_words"]) == (False, [])
    now = m.compare_plan_versions(plan["id"], 2, wording=True)
    assert _words(now)[0] == {"field": "instructions", "wording": True, "was": "Take readings at both bearings",
                              "now": "Take readings at all four bearings"}
    assert _words(m.compare_plan_versions(plan["id"], 1, 2)) == [{"field": "instructions", "wording": True}]
    assert "texts" not in str(now) and "prints" not in str(now)
    # Each version adds only the words no earlier one had.
    added = [e["payload"].get("words") for e in reversed(m.s.events(ORG, 10_000)) if e["type"] == "plan.issued"]
    assert sorted(map(str, added[0].values())) == sorted(map(str, [
        ["Wipe the nipple", "Two strokes"], m.s.node(ORG, p["leaks"])["resources"], m.s.node(ORG, p["vibration"])["resources"]]))
    assert [w["said"] for w in m.s.nodes(ORG, "PlanWords") if isinstance(w["said"], str)] == ["Take readings at both bearings"]
    _same_after_rebuild(m)


def test_a_version_without_its_words_is_read_from_the_log_while_that_is_quick(m, clock, monkeypatch):
    p = _plant(m)
    plan = m.create_plan(p["pump"])
    monkeypatch.setattr(plans, "MAX_WORDS_BYTES", 5)  # neither version's words are kept
    _reworded(m, clock, plan, p)
    assert m.s.nodes(ORG, "PlanWords") == []
    diff = m.compare_plan_versions(plan["id"], 1, 2, wording=True)
    assert _words(diff)[0]["now"] == "Take readings at both bearings" and (diff["rebuilt"], diff["no_words"]) == (True, [])
    # A long history isn't replayed while somebody waits: it says which version's words it hasn't got.
    monkeypatch.setattr(plans, "MAX_REPLAY", 5)
    diff = m.compare_plan_versions(plan["id"], 1, 2, wording=True)
    assert _words(diff) == [{"field": "instructions", "wording": True}] and diff["rebuilt"] is False
    assert diff["no_words"] == [1, 2] and m.compare_plan_versions(plan["id"], 2, wording=True)["no_words"] == [2]
    assert m.compare_plan_versions(plan["id"], 1, 2)["no_words"] == []  # nobody asked for them
    monkeypatch.setattr(plans, "SUMMARY", 99)  # and a version of which nothing was kept can't be compared
    with pytest.raises(Invalid, match="Version 1 can't be compared"):
        m.compare_plan_versions(plan["id"], 1, 2)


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
    assert rows["Paint the frame"] == (None, {"next": "2029-01-04", "count": 0, "hours": None, "cost": None})
    assert rows["Check for leaks"][1] is None and rows["Grease bearings"][0]["count"] == 4
    assert year["before"]["labour_hours"] - year["after"]["labour_hours"] == rows["Check for leaks"][0]["hours"]


def test_what_a_change_costs_isnt_said_when_a_task_it_moves_has_no_figure(m):
    p = _plant(m)
    m.set_task_cost(p["leaks"], 30)
    plan = m.create_plan(p["pump"])
    less = {"do": "tasks.update", "args": {"task_id": p["leaks"], "interval": 2}}
    new = {"do": "tasks.create", "args": {"position_id": p["seal"], "name": "Change the seal", "interval": 6, "unit": "months"}}
    # Fewer checks on their own are a saving, though the grease's hours were never entered.
    alone = m.preview_draft(m.open_draft("Fewer checks", [less], plan["id"])["id"])["year"]
    assert alone["change"] == {"no_cost": 0, "no_hours": 0} and alone["after"]["cost"] < alone["before"]["cost"]
    assert alone["after"]["no_hours"] == 1
    # With a new task nobody has costed, the totals fall and the plan doesn't cost less.
    both = m.preview_draft(m.open_draft("Change it sooner", [less, new], plan["id"])["id"])["year"]
    assert both["change"] == {"no_cost": 1, "no_hours": 1} and both["after"]["cost"] == alone["after"]["cost"]
    # The vibration check has hours and no cost: taking it out leaves only the cost unknown.
    gone = m.preview_draft(m.open_draft("Stop it", [{"do": "tasks.retire", "args": {"task_id": p["vibration"]},
                                                     "confirm": "Vibration check"}], plan["id"])["id"])["year"]
    assert gone["change"] == {"no_cost": 1, "no_hours": 0}


def test_a_plan_is_read_in_a_fixed_number_of_store_queries(m, monkeypatch):
    """Where each query is a round trip, a place's plan is read in bulk: the same answer, and no more queries
    with more assets."""
    p = _plant(m)
    row_by_row = m.plan_page(p["site"])
    monkeypatch.setattr(m.s, "bulk_reads", True, raising=False)
    asked = []
    for name in ("node", "nodes", "out", "inn", "pairs", "edge", "edges_written"):
        def counted(*a, _real=getattr(m.s, name), **k):
            asked.append(1)
            return _real(*a, **k)

        monkeypatch.setattr(m.s, name, counted)
    assert m.plan_page(p["site"]) == row_by_row
    counts = []
    for more in (2, 12):
        for i in range(more):
            pump = m.create_position(f"Pump {more} {i}", location_id=p["site"])["id"]
            m.create_task(pump, "Grease bearings", 3, unit="months")
        asked.clear()
        counts.append((len(m.plan_page(p["site"])["tasks"]) - len(row_by_row["tasks"]), len(asked)))
    assert [c for c, _ in counts] == [2, 14] and counts[0][1] == counts[1][1] < 100


def _every_kind_of_task(m):
    """A pump whose tasks are due in every way there is."""
    site = m.create_location("North Plant")["id"]
    pump = m.create_position("Feed pump A", location_id=site)["id"]
    spare = m.create_position("Standby motor", parent_id=pump)["id"]
    leaks = m.add_failure_mode(pump, "Seal leaks")["id"]
    hours = m.add_point(pump, "Running hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 1000, on="2026-10-01")
    m.record_reading(hours, 1300, on="2026-12-01")

    def task(name, every, unit, on=pump, **more):
        return m.create_task(on, name, every, unit=unit, **more)["id"]

    t = {"alone": task("Vibration check", 6, "months"), "job": task("Check coupling alignment", 6, "months"),
         "late job": task("Clean the strainer", 1, "months"), "moved job": task("Paint the frame", 3, "months"),
         "late": task("Check the guards", 1, "months", start="2026-11-20"),
         "years off": task("Overhaul", 5, "years"), "hours": task("Change the oil", 1000, "hours"),
         "no readings": task("Count the starts", 500, "cycles"),
         "grease": task("Grease bearings", 1, "months"), "third": task("Sample the oil", 1, "months"),
         "waits": task("Inspect after a trip", 1, "months", trigger={"kind": "event", "event_type": "Trip"}),
         "response": task("Replace the seal", 1, "months", trigger={"kind": "failure", "failure_mode_id": leaks}),
         "back in March": task("Turn the shaft", 1, "months", on=spare)}
    m.create_package("Monthly visit", position_id=pump, every=1, unit="months", anchor="2027-01-08", tasks=[
        {"task_id": t["grease"]}, {"task_id": t["third"], "visit_rule": "nth", "every_nth": 3}])
    m.create_package("Quarterly visit", position_id=pump, every=3, unit="months", anchor="2027-02-01",
                     tasks=[{"task_id": t["late"]}])
    for kind, due in (("job", "2027-01-07"), ("late job", "2026-12-20"), ("moved job", "2027-01-30")):
        m.open_work_order(pump, "Work", task_id=t[kind], type="preventive", due=due)
    m.take_out_of_service(spare, "At the workshop", until="2027-03-01")
    m.generate(10)  # the monthly visit's job
    return {"pump": pump, **t}


def test_a_task_has_one_next_due_wherever_a_plan_is_shown(m, clock):
    """The plan's Tasks, its next visits, a draft's before and after, and the plan once the draft is
    issued: one date for each task."""
    p = _every_kind_of_task(m)
    plan = m.create_plan(p["pump"])

    def shown():
        page = m.plan_page(p["pump"])
        return page, {t["id"]: t["next_due"] for t in page["tasks"]}

    page, due = shown()
    assert due[p["job"]] == "2027-01-07" and due[p["late job"]] == "2026-12-20" and due[p["moved job"]] == "2027-01-30"
    assert due[p["alone"]] == "2027-07-04" and due[p["years off"]] == "2032-01-04" and due[p["waits"]] is None
    assert due[p["back in March"]] == "2027-03-01" and due[p["late"]] and due[p["late"]] < "2027-01-04"
    # Every task that comes round this year is in the next visits on its Next due, late ones marked so. One
    # that was late before it went into its package is on the package's next visit, which isn't late.
    year = plan_year.year_of(m, m.subtree_ids(p["pump"]))
    listed = {(v["id"], v["on"]): v["overdue"] for v in plans._next_visits(year)}
    package = {t["id"]: (t["package"] or {}).get("id") for t in page["tasks"]}
    last = max(on for _, on in listed)
    for tid, on in due.items():
        if on and package[tid]:
            on = max(on, year["packages"][package[tid]]["next"])
        assert on is None or on > last or (package[tid] or tid, on) in listed, page["tasks"]
    assert {pid: min(on for key, on in listed if key == pid) for pid in year["packages"]} == \
        {pid: entry["next"] for pid, entry in year["packages"].items()}
    assert not listed[(package[p["late"]], "2027-02-01")]
    assert listed[(p["late job"], "2026-12-20")] and not listed[(p["job"], "2027-01-07")]
    # A draft that touches them all, and changes how often some are done.
    changes = [{"do": "tasks.update", "args": {"task_id": tid, "name": f"{t['name']}, revised"}}
               for tid, t in ((t["id"], t) for t in page["tasks"])]
    changes += [{"do": "tasks.update", "args": {"task_id": p[k], "interval": 2}} for k in ("job", "alone", "back in March")]
    changes += [{"ref": "new", "do": "tasks.create", "args": {"position_id": p["pump"], "name": "Flush the seal line",
                                                              "interval": 1, "unit": "months"}},
                {"do": "packages.add_task", "args": {"package_id": package[p["grease"]], "task_id": "@new"}}]
    d = m.open_draft("Second issue", changes, plan["id"])
    rows = m.preview_draft(d["id"])["year"]["tasks"]
    assert {r["id"]: r["before"]["next"] for r in rows if r["before"]} == due
    # The next visit's job is raised, so its date stays; the row still says that dates move. A new name moves none.
    of = {r["id"]: r for r in rows}
    assert of[p["job"]]["before"]["next"] == of[p["job"]]["after"]["next"] and of[p["job"]]["dates_move"]
    assert {r["id"] for r in rows if r["dates_move"]} == {p[k] for k in ("job", "alone", "back in March")}
    m.issue_draft(d["id"])
    _, after = shown()
    assert {r["name"]: r["after"]["next"] for r in rows} == {m.s.node(ORG, tid)["name"]: on for tid, on in after.items()}
    assert len(rows) == len(after) == len(due) + 1
    _same_after_rebuild(m)
