"""The calendar and the hours ahead (work_calendar.py): what's on each day and why, that its dates are the plan's
own, what moving something changes, and a trade's hours. A rebuilt graph matches the live one."""

from datetime import date, datetime, time, timedelta, timezone

import mongomock
import pytest

from backend.maintenance import plan_year, service
from backend.maintenance.approvals.gate import Held
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance, NotFound
from backend.maintenance.store import GraphStore
from backend.tests.approvals_support import ORG, Crew

TODAY = "2027-01-04"  # a Monday


@pytest.fixture()
def clock(monkeypatch):
    now = {"on": date.fromisoformat(TODAY)}
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: now["on"])
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.combine(now["on"], time(12), tzinfo=timezone.utc))
    return now


@pytest.fixture()
def m(clock):
    return Maintenance(GraphStore(":memory:", PROJECTORS), "user-calendar", "alex")


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _plant(m):
    """Two pumps at a place, one with a motor inside; a quarterly visit, tasks on their own, one on an item, one on
    the place, and labour on some of them."""
    site = m.create_location("North Plant")["id"]
    pump = m.create_position("Feed pump A", location_id=site)["id"]
    motor = m.create_position("Motor", parent_id=pump)["id"]
    other = m.create_position("Feed pump B")["id"]
    vessel = m.create_item("Air receiver", serial="AR-1")["id"]
    m.fit(other, item_id=vessel, on="2026-01-01")
    t = {"grease": m.create_task(pump, "Grease bearings", 3, unit="months", trade="Fitter")["id"],
         "vibration": m.create_task(motor, "Vibration check", 3, unit="months", trade="Technician")["id"],
         "look": m.create_task(other, "Look over", 2, unit="weeks", trade="Operator", last_done="2026-12-30")["id"],
         "fence": m.create_task(None, "Walk the fence", 6, unit="months", location_id=site, last_done="2026-08-20")["id"],
         "vessel": m.create_task(None, "Pressure test", 1, unit="years", item_id=vessel, last_done="2026-02-10",
                                 source="statutory")["id"]}
    m.set_task_resources(t["grease"], {"labour": [{"trade": "Fitter", "people": 2, "hours": 1.5}]})
    m.set_task_resources(t["vibration"], {"labour": [{"people": 1, "hours": 1}, {"trade": "fitter", "people": 1, "hours": 0.5}]})
    m.set_task_resources(t["look"], {"labour": [{"people": 1, "hours": 0.25}]})
    visit = m.create_package("Quarterly visit", position_id=pump, every=3, unit="months", anchor="2027-02-01",
                             tasks=[{"task_id": t["grease"]}, {"task_id": t["vibration"]}])["id"]
    return {"site": site, "pump": pump, "motor": motor, "other": other, "vessel_item": vessel, "visit": visit, **t}


def _entries(read) -> dict[str, list[str]]:
    """{day: what's on it}, the days with anything."""
    return {d["on"]: [e["name"] for e in d["entries"]] for d in read["days"] if d["count"]}


def _find(read, name) -> dict:
    return next(e for d in [*read["days"], read["late"], read["no_date"]] for e in d["entries"] if e["name"] == name)


# ---- what's on each day ----------------------------------------------------------------


def test_each_day_has_its_visits_and_its_jobs(m):
    p = _plant(m)
    read = m.calendar("2027-01-01", "2027-02-28")
    assert read["today"] == TODAY and read["until"] == "2028-01-03" and len(read["days"]) == 59
    assert _entries(read) == {"2027-01-13": ["Look over"], "2027-01-27": ["Look over"], "2027-02-01": ["Quarterly visit"],
                              "2027-02-10": ["Look over", "Pressure test"], "2027-02-20": ["Walk the fence"],
                              "2027-02-24": ["Look over"]}
    visit = _find(read, "Quarterly visit")
    assert visit == {"kind": "visit", "id": p["visit"], "name": "Quarterly visit", "on": "2027-02-01", "due": "2027-02-01", "package": True,
                     "tasks": 2, "late": False, "trade": "", "hours": 4.5, "movable": True,
                     "people": [], "priority": None, "subject": {"kind": "position", "id": p["pump"], "name": "Feed pump A", "within": ""}}
    looks = [e for d in read["days"] for e in d["entries"] if e["name"] == "Look over"]
    assert [e["movable"] for e in looks] == [True, False, False, False]  # only its next can be put off

    job = m.open_work_order(p["pump"], "Fix the coupling guard", due="2027-01-20")
    waiting = m.open_work_order(p["other"], "Repaint")
    read = m.calendar("2027-01-01", "2027-02-28")
    assert _entries(read)["2027-01-20"] == ["Fix the coupling guard"]
    card = _find(read, "Fix the coupling guard")
    assert (card["kind"], card["id"], card["number"], card["due"], card["planned_for"]) == ("job", job["id"], job["number"], "2027-01-20", None)
    assert card["hours"] is None and card["movable"]
    assert [e["id"] for e in read["no_date"]["entries"]] == [waiting["id"]]


def test_a_visits_job_stands_for_it(m):
    p = _plant(m)
    assert m.generate_work_orders(horizon_days=40)
    read = m.calendar("2027-01-01", "2027-02-28")
    on = [(d["on"], e["kind"]) for d in read["days"] for e in d["entries"] if e["name"] == "Look over" or e.get("number")]
    look = next(w for w in m.work_orders(status="open") if w["subject"]["id"] == p["other"])
    assert ("2027-01-13", "job") in on and ("2027-01-13", "visit") not in on and ("2027-01-27", "visit") in on
    # Planned for another day, it's there; its due date and the next visit are where they were.
    due = m.explain_task(p["look"])["task"]["next_due"]
    m.update_work_order(look["id"], planned_for="2027-01-15")
    read = m.calendar("2027-01-01", "2027-02-28")
    card = next(e for d in read["days"] for e in d["entries"] if e["id"] == look["id"])
    assert card["on"] == card["planned_for"] == "2027-01-15" and card["due"] == "2027-01-13"
    assert m.explain_task(p["look"])["task"]["next_due"] == due == "2027-01-13"
    visits = [e for d in read["days"] for e in d["entries"] if e["name"] == "Look over" and e["kind"] == "visit"]
    assert [e["on"] for e in visits] == ["2027-01-27", "2027-02-10", "2027-02-24"] and not any(e["movable"] for e in visits)
    _same_after_rebuild(m)


def test_work_whose_day_has_gone_is_listed_on_its_own(m, clock):
    p = _plant(m)
    clock["on"] = date(2027, 1, 18)  # Look over was due on the 13th
    late = m.open_work_order(p["pump"], "Fix the coupling guard", due="2027-01-18")
    clock["on"] = date(2027, 1, 20)
    m.update_package(p["visit"], tolerance=10, tolerance_unit="days")
    read = m.calendar("2027-01-18", "2027-01-31")
    assert [(e["name"], e["late"]) for e in read["late"]["entries"]] == [("Look over", True), ("Fix the coupling guard", True)]
    assert all(not d["count"] for d in read["days"] if d["on"] < "2027-01-20")
    # Planned for a day to come, it's on that day, still late.
    m.update_work_order(late["id"], planned_for="2027-01-22")
    read = m.calendar("2027-01-18", "2027-01-31")
    assert _entries(read)["2027-01-22"] == ["Fix the coupling guard"] and _find(read, "Fix the coupling guard")["late"]
    # Past its day but inside its on-time days: listed, and not late.
    clock["on"] = date(2027, 2, 3)
    read = m.calendar()
    quarterly = _find(read, "Quarterly visit")
    assert quarterly["on"] == "2027-02-01" and quarterly["late"] is False and quarterly["movable"]


def test_a_visit_to_come_with_a_late_task_in_it_says_when_that_was_due(m):
    p = _plant(m)
    m.add_package_task(p["visit"], m.create_task(p["pump"], "Sample the oil", 3, unit="months", last_done="2026-09-01")["id"])
    quarterly = _find(m.calendar("2027-01-01", "2027-02-28"), "Quarterly visit")
    assert (quarterly["on"], quarterly["due"], quarterly["late"]) == ("2027-02-01", "2026-12-01", True)
    look = _find(m.calendar("2027-01-01", "2027-02-28"), "Look over")
    assert (look["on"], look["due"], look["late"]) == ("2027-01-13", "2027-01-13", False)


def test_it_can_be_narrowed_to_an_asset_a_place_or_a_trade(m):
    p = _plant(m)
    m.open_work_order(p["motor"], "Noisy fan", due="2027-01-20", trade="Technician")
    whole = m.calendar("2027-01-01", "2027-02-28")

    def names(**kw):
        return sorted({e["name"] for d in m.calendar("2027-01-01", "2027-02-28", **kw)["days"] for e in d["entries"]})

    assert names(on=p["pump"]) == ["Noisy fan", "Quarterly visit"]
    assert names(on=p["motor"]) == ["Noisy fan", "Quarterly visit"]
    assert names(on=p["site"]) == ["Noisy fan", "Quarterly visit", "Walk the fence"]
    assert names(on=p["other"]) == ["Look over", "Pressure test"]  # the item fitted there too
    assert names(trade="fitter") == ["Quarterly visit"] and names(trade="Technician") == ["Noisy fan", "Quarterly visit"]
    assert names(trade="Rigger") == []
    # What it can be narrowed to is the same whichever is picked.
    assert m.calendar(trade="fitter")["trades"] == whole["trades"] == ["Fitter", "Operator", "Technician"]
    assert m.calendar(on=p["other"])["trades"] == ["Operator"]
    assert m.calendar("2027-01-01", "2027-02-28") == whole
    with pytest.raises(NotFound):
        m.calendar(on=p["grease"])


def test_a_day_says_how_many_it_has_and_lists_the_first(m):
    pump = m.create_position("Feed pump A")["id"]
    for i in range(5):
        m.open_work_order(pump, f"Job {i}", due="2027-01-06")
    read = m.calendar("2027-01-06", "2027-01-06", per_day=2)
    assert read["days"][0]["count"] == 5 and [e["name"] for e in read["days"][0]["entries"]] == ["Job 0", "Job 1"]
    for bad in (("2027-01-06", "2027-01-05"), ("2027-01-01", "2027-03-31")):
        with pytest.raises(Invalid, match="Ask for 1 to 62 days"):
            m.calendar(*bad)
    assert m.calendar(visits=False)["visits"] is False


# ---- the dates are the plan's ----------------------------------------------------------


def _calendar_days(m) -> dict[str, list[str]]:
    """{task or package id: the days its visits are on}, over the year ahead."""
    out: dict[str, list[str]] = {}
    day = date.fromisoformat(m.today())
    late = m.calendar(per_day=5000)["late"]
    for e in late["entries"]:
        if e["kind"] == "visit":
            out.setdefault(e["id"], []).append(e["on"])
    for _ in range(6):
        read = m.calendar(day.isoformat(), (day + timedelta(days=61)).isoformat(), per_day=5000)
        for d in read["days"]:
            for e in d["entries"]:
                if e["kind"] == "visit":
                    out.setdefault(e["id"], []).append(d["on"])
        day += timedelta(days=62)
    return out


def _busy(m, clock):
    """A year of everything that decides a date: fixed and floating visits, layers, a pause, a season, a pattern,
    use, a shutdown, a deferral, a skip, holidays, a job open."""
    p = _plant(m)
    counter = m.add_point(p["pump"], "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(counter, 1000, on="2026-11-01")
    m.record_reading(counter, 1900, on="2027-01-01")
    m.create_task(p["pump"], "Change the oil", 500, unit="hours", last_done="2026-12-01")
    bund = m.create_task(p["pump"], "Mow the bund", 1, unit="months")["id"]
    m.set_task_season(bund, {"months": [1, 2, 3, 10, 11, 12]})
    m.create_task(p["other"], "Daily round", 1, unit="days", last_done="2027-01-03")
    first = m.create_task(p["other"], "Alarm test", 1, unit="months", source="statutory", last_done="2026-12-16")["id"]
    m.create_task(p["other"], "Deep clean", None, rule={"kind": "shutdowns", "every": 1, "unit": "years"})
    outage = m.create_package("Outage", position_id=p["other"], every=6, unit="months", anchor="2027-03-06")["id"]
    m.set_package_shutdown(outage, {"duration_hours": 30})
    weekly = [m.create_task(p["motor"], n, 1, unit="weeks")["id"] for n in ("Wipe down", "Listen")]
    m.create_package("Weekly look", position_id=p["pump"], every=1, unit="weeks", anchor="2027-01-09",
                     tasks=[{"task_id": x} for x in weekly])
    m.set_working_days(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                       [{"from": "2027-02-01", "to": "2027-02-02", "name": "Site shut"}], "after")
    m.defer_visit(p["look"], "2027-01-20", "Waiting for the operator")
    m.skip_visit(p["vessel"], "Out for overhaul", True)
    m.generate_work_orders(horizon_days=3)
    clock["on"] = date(2027, 1, 12)
    return p | {"alarm": first}


def test_the_dates_are_the_plans_own(m, clock):
    p = _busy(m, clock)
    days = _calendar_days(m)
    ids = {n["id"] for label in ("Position", "Location", "Item") for n in m.s.nodes(m.org, label)}
    year = plan_year.year_of(m, ids)
    expected: dict[str, set] = {}
    for t in [*year["tasks"].values(), *year["undated"].values()]:
        mine = t["days"][1:] if t["job"] else t["days"]
        expected.setdefault(t.get("package_id") or t["id"], set()).update(d for d in mine if d <= "2028-01-11")
    assert days == {k: sorted(v) for k, v in expected.items() if v}
    # And they're what the plan's page of the pump and of the place says comes next.
    for at in (p["pump"], p["site"], p["other"]):
        for row in m.plan_page(at)["next_visits"]:
            if row["on"] not in days.get(row["id"], []):  # its job stands for it
                assert any(e["on"] == row["on"] or e["due"] == row["on"] for d in [
                    *m.calendar("2027-01-12", "2027-02-28")["days"], m.calendar()["late"]] for e in d["entries"]
                    if e["kind"] == "job"), row
    # Its own page's next due, for a visit with no job.
    alarm = m.explain_task(p["alarm"])["task"]
    assert days[p["alarm"]][0] == alarm["next_due"] == "2027-01-15"  # the 16th is a Saturday; the law: never later
    _same_after_rebuild(m)


def test_visits_are_shown_on_the_day_theyre_held(m, clock):
    p = _busy(m, clock)
    days = _calendar_days(m)
    oil = next(t["id"] for t in m.s.nodes(m.org, "Task") if t["name"] == "Change the oil")
    # The day a meter is expected to reach a reading is an estimate, which working days don't move.
    assert any(date.fromisoformat(d).weekday() > 4 for d in days[oil])
    worked = {d for i, v in days.items() if i != oil for d in v}
    assert worked and not any(date.fromisoformat(d).weekday() > 4 for d in worked)
    assert not worked & {"2027-02-01", "2027-02-02"}
    daily = next(t["id"] for t in m.s.nodes(m.org, "Task") if t["name"] == "Daily round")
    assert len(days[daily]) == len(set(days[daily]))  # Saturday's and Sunday's are Monday's
    read = m.calendar("2027-01-30", "2027-02-03")
    assert [(d["on"], d["off"]) for d in read["days"]] == [
        ("2027-01-30", {"name": ""}), ("2027-01-31", {"name": ""}), ("2027-02-01", {"name": "Site shut"}),
        ("2027-02-02", {"name": "Site shut"}), ("2027-02-03", None)]
    assert "Quarterly visit" in [e["name"] for e in read["days"][4]["entries"]]
    # A shutdown is on each of its days: 30 hours from the 6th.
    outage = {d["on"]: [s["name"] for s in d["shutdowns"]] for d in m.calendar("2027-03-05", "2027-03-08")["days"]}
    assert outage == {"2027-03-05": [], "2027-03-06": ["Outage"], "2027-03-07": ["Outage"], "2027-03-08": []}
    assert not any(d["shutdowns"] for d in m.calendar("2027-03-05", "2027-03-08", on=p["pump"])["days"])


# ---- moving things ---------------------------------------------------------------------


def test_a_visit_put_off_is_on_its_new_day_and_a_refusal_leaves_it(m):
    p = _plant(m)
    m.defer_visit(p["visit"], "2027-02-08", "Waiting for the seal kit")
    read = m.calendar("2027-01-25", "2027-02-28")
    assert _find(read, "Quarterly visit")["on"] == "2027-02-08" and "2027-02-01" not in _entries(read)
    for to, words in (("2027-02-03", "pick a later date"), ("2027-05-01", "The next one is due on 1 May 2027")):  # its next is 1 May
        with pytest.raises(Invalid, match=words):
            m.defer_visit(p["visit"], to, "No")
    with pytest.raises(Invalid, match="law"):
        m.defer_visit(p["vessel"], "2027-02-20", "No")
    assert m.calendar("2027-01-25", "2027-02-28") == read


def test_a_visit_a_rule_holds_stays_where_it_is(monkeypatch):
    crew = Crew(monkeypatch, ("Alex", "Dana", "Eli", "Fay"))
    m = crew.on("alex")
    pump = m.create_position("Feed pump A")["id"]
    task = m.create_task(pump, "Grease bearings", 1, unit="months")["id"]
    crew.rule("defer_visit", [(["eli", "fay"], "any")])
    m = crew.on("alex")
    was = m.calendar("2027-02-01", "2027-02-28")
    assert _entries(was) == {"2027-02-03": ["Grease bearings"]}
    with pytest.raises(Held):
        m.defer_visit(task, "2027-02-10", "Waiting for grease")
    assert crew.on("alex").calendar("2027-02-01", "2027-02-28") == was


# ---- the hours ahead -------------------------------------------------------------------


def test_a_weeks_hours_are_its_tasks_by_trade(m):
    p = _plant(m)
    read = m.work_ahead(weeks=6)
    assert [(w["from"], w["to"]) for w in read["weeks"]][:2] == [("2027-01-04", "2027-01-10"), ("2027-01-11", "2027-01-17")]
    by = {w["from"]: w for w in read["weeks"]}
    assert by["2027-01-11"]["hours"] == {"Operator": 0.25} and by["2027-01-11"]["visits"] == 1
    assert by["2027-02-01"]["hours"] == {"Fitter": 3.5, "Technician": 1.0}  # "fitter" is the same trade
    assert by["2027-02-08"]["visits"] == 2 and by["2027-02-08"]["no_hours"] == 1  # the pressure test has none entered
    assert all(w["has"] == {} and w["over"] == [] for w in read["weeks"])
    assert read["trades"] == [{"trade": t, "hours": None} for t in ("Fitter", "Operator", "Technician")]
    # A job on the week it's planned for; one with nothing said about its hours is counted, not guessed.
    job = m.open_work_order(p["pump"], "Fix the coupling guard", due="2027-01-20")
    m.update_work_order(job["id"], planned_for="2027-01-06")
    week = m.work_ahead(weeks=1)["weeks"][0]
    assert (week["jobs"], week["visits"], week["no_hours"], week["hours"]) == (1, 0, 1, {})
    only = m.work_ahead(weeks=6, trade="technician")
    assert {w["from"]: w["hours"] for w in only["weeks"] if w["hours"]} == {"2027-02-01": {"Technician": 1.0}}


def test_hours_a_trade_has_show_an_overloaded_week(m, clock):
    p = _plant(m)
    assert m.set_trade_hours({"fitter ": 3, "Technician": 40}) == {"trades": [
        {"trade": "fitter", "hours": 3.0}, {"trade": "Technician", "hours": 40.0}]}
    m.set_working_days(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                       [{"from": "2027-02-02", "to": "2027-02-02", "name": "Site shut"}], "stay")
    read = m.work_ahead(weeks=6)
    week = next(w for w in read["weeks"] if w["from"] == "2027-02-01")
    assert week["days_off"] == 1 and week["has"] == {"fitter": 2.4, "Technician": 32.0} and week["over"] == ["fitter"]
    assert [w["over"] for w in read["weeks"] if w["from"] != "2027-02-01"] == [[]] * 5
    # A trade's hours are for all the work, so one asset's part of it isn't compared with them.
    one = m.work_ahead(weeks=6, on=p["pump"])
    assert all(w["has"] == {} and w["over"] == [] for w in one["weeks"]) and one["trades"][0] == {"trade": "fitter", "hours": 3.0}
    clock["on"] = date(2027, 1, 6)  # Wednesday: this week has three days left
    now = m.work_ahead(weeks=1)["weeks"][0]
    assert (now["from"], now["to"], now["has"]["Technician"]) == ("2027-01-06", "2027-01-10", 24.0)
    assert m.set_trade_hours({"Fitter": None})["trades"] == [{"trade": "Technician", "hours": 40.0}]
    logged = m.s.event_count(m.org)
    assert m.set_trade_hours({"Technician": 40, "Fitter": ""})["trades"] and m.s.event_count(m.org) == logged
    for bad in ({}, None, {"": 4}, {"Fitter": -1}, {"Fitter": "lots"}):
        with pytest.raises(Invalid):
            m.set_trade_hours(bad)
    _same_after_rebuild(m)


def test_late_work_and_work_with_no_date_are_in_no_week(m, clock):
    p = _plant(m)
    clock["on"] = date(2027, 1, 18)
    m.open_work_order(p["other"], "Repaint")
    read = m.work_ahead(weeks=4)
    assert (read["late"]["visits"], read["late"]["hours"]) == (1, {"Operator": 0.25}) and read["no_date"]["jobs"] == 1
    # Look over was due on the 13th: the forecast does it today, then every two weeks.
    assert sum(w["visits"] for w in read["weeks"]) == sum(1 for d in m.calendar("2027-01-18", "2027-02-14")["days"] for _ in d["entries"])


# ---- a workspace that uses none of it ---------------------------------------------------


def test_what_the_stores_wont_have_in_time_is_on_it_for_the_month_ahead(m, clock):
    p = _plant(m)
    seal, oil = (m.create_part(number, name, unit_cost=9)["id"] for number, name in (("S-100", "Seal"), ("O-1", "Oil")))
    labour = {"labour": [{"people": 1, "hours": 0.25}]}
    m.set_task_resources(p["look"], labour | {"spares": [{"part_id": seal, "qty": 1}]})
    m.set_task_resources(p["vibration"], labour | {"spares": [{"part_id": oil, "qty": 2}]})

    def short(**asked):
        read = m.calendar("2027-01-04", "2027-02-28", **asked)
        return {(e["name"], e["on"]): [(x["part"]["part_number"], x["short"], x["lands"]) for x in e["short_parts"]]
                for d in [*read["days"], read["late"], read["no_date"]] for e in d["entries"] if "short_parts" in e}

    assert short() == {}  # no store: nobody knows
    store = m.create_location("Main store")["id"]
    m.adjust_stock(seal, store, 1, "bought")
    # Every two weeks from 13 Jan: one in stock covers the first. The month ahead ends on 3 Feb.
    assert short() == {("Look over", "2027-01-27"): [("S-100", 1, None)], ("Quarterly visit", "2027-02-01"): [("O-1", 2, None)]}
    m.place_part_order(seal, store, 2, expected="2027-02-02")
    assert short()[("Look over", "2027-01-27")] == [("S-100", 1, "2027-02-02")]
    # What the stores' own list says of the same days, and what the job says of itself.
    said = {(w["title"], w["on"]) for r in m.run_out()["short"] for w in r["works"] if w["short"]}
    assert said == set(short())
    job = m.open_work_order(None, "Look over", task_id=p["look"], due="2027-01-13")["id"]
    m.plan_job_part(job, seal, 2)
    assert short()[("Look over", "2027-01-13")] == [("S-100", 1, "2027-02-02")]
    assert m.job_parts(job)["parts"][0]["short"] == 1
    assert short(visits=False) == {}  # the quick read, which knows nothing of the plan
    m.adjust_stock(seal, store, 9, "bought")
    assert set(short()) == {("Quarterly visit", "2027-02-01")}


def test_looking_at_it_changes_nothing(m, clock):
    p = _busy(m, clock)

    def everything():
        return (m.task_table(position_id=p["pump"]), m.work_orders(), m.plan_page(p["site"]), m.packages(), m.due_tasks(60),
                service.summary(m), m.position(p["pump"]))

    before, logged, graph = everything(), m.s.event_count(m.org), m.s.snapshot()
    m.calendar()
    m.work_ahead()
    assert m.s.event_count(m.org) == logged and m.s.snapshot() == graph and everything() == before
    m.set_trade_hours({"Fitter": 76})
    assert everything() == before


# ---- who has it, and how urgent it is ---------------------------------------------------------


@pytest.fixture()
def crew(clock, monkeypatch):
    """Three of a team, two of them the Fitters, sharing one workspace: crew.on(uid) is it as that one sees it."""
    c = Crew(monkeypatch, ("Dana", "Ben", "Cat"), today=TODAY)
    db = mongomock.MongoClient()["calendar"]
    db.teams.insert_one({"_id": "plant", "name": "Plant team", "owner_uid": "dana", "members": list(c.people.values())})
    signed_in = c.on

    def on(uid):
        m = signed_in(uid)
        m.people = People(db, ORG, c.people[uid])
        return m
    c.on, c.fitters = on, c.group("Fitters", "ben", "cat")
    return c


def test_who_has_it_and_its_priority_are_on_it_and_narrow_it(crew):
    m, ben = crew.on("dana"), crew.on("ben")
    p = _plant(m)
    m.set_usual(p["visit"], [{"group_id": crew.fitters}], "high")
    m.set_usual(p["look"], [{"uid": "ben"}, {"name": "Acme Pumps"}])
    m.set_usual(p["grease"], [{"uid": "cat"}], "low")  # in the package: whoever has the package has its visit
    seal = m.open_work_order(p["pump"], "Fix the seal", due="2027-01-20")["id"]
    m.assign_work_orders([seal], [{"uid": "cat"}])
    m.prioritise_work_orders([seal], "urgent")
    m.open_work_order(p["other"], "Paint the guard", due="2027-01-20")

    read = m.calendar("2027-01-04", "2027-02-28")
    visit, look, job = (_find(read, n) for n in ("Quarterly visit", "Look over", "Fix the seal"))
    assert ([x["name"] for x in visit["people"]], visit["priority"]) == (["Fitters"], "high")
    assert ([x["name"] for x in look["people"]], look["priority"]) == (["Ben", "Acme Pumps"], None)
    assert ([x["uid"] for x in job["people"]], job["priority"]) == (["cat"], "urgent")
    # What it can be narrowed to is what the work there has, whatever it's narrowed to.
    here = m.calendar("2027-01-04", "2027-02-28", person="nobody")
    for one in (read, here):
        assert [x["name"] for x in one["people"]] == ["Acme Pumps", "Ben", "Cat", "Fitters"]
        assert one["priorities"] == ["urgent", "high"] and all("lead" not in x for x in one["people"])
    assert m.calendar("2027-01-04", "2027-02-28", on=p["other"])["priorities"] == []

    def names(who, **narrow):
        got = who.calendar("2027-01-04", "2027-02-28", **narrow)
        return {e["name"] for d in [*got["days"], got["late"], got["no_date"]] for e in d["entries"]}

    everything = names(m)
    assert names(m, person="nobody") == everything - {"Quarterly visit", "Look over", "Fix the seal"}
    assert names(m, person="ben") == {"Look over"} == names(m, person="name:acme pumps")
    assert names(m, person=f"group:{crew.fitters}") == {"Quarterly visit"} == names(m, priority="high")
    # Mine are also those for a group I'm in.
    assert names(ben, person="me") == {"Quarterly visit", "Look over"} and names(m, person="me") == set()
    assert names(m, priority="urgent") == {"Fix the seal"} and "Fix the seal" not in names(m, priority="none")
    assert names(m, person="cat", trade="Fitter") == set()
    with pytest.raises(Invalid, match="[Pp]riority"):
        m.calendar(priority="soon")
    _same_after_rebuild(m)


def test_a_visit_says_who_its_job_will_be_given_to(crew):
    m = crew.on("dana")
    p = _plant(m)
    m.set_usual(p["visit"], [{"group_id": crew.fitters}], "high")
    m.set_usual(p["look"], [{"uid": "ben"}], "urgent")
    said = {e["id"]: (e["people"], e["priority"]) for d in m.calendar("2027-01-04", "2027-02-28")["days"]
            for e in reversed(d["entries"]) if e["kind"] == "visit"}
    assert m.generate_work_orders(horizon_days=40)
    jobs = {e["name"]: (e["people"], e["priority"]) for d in m.calendar("2027-01-04", "2027-02-28")["days"]
            for e in d["entries"] if e["kind"] == "job"}
    assert jobs["Look over"] == said[p["look"]] and jobs["Quarterly visit"] == said[p["visit"]]


def test_the_urgent_ones_come_first_and_nothing_moves_where_none_is_set(m):
    p = _plant(m)
    for title in ("Oil leak", "Loose guard", "Noisy fan"):
        m.open_work_order(p["pump"], title, due="2027-01-20")
    on = lambda: next(d for d in m.calendar("2027-01-18", "2027-01-24")["days"] if d["on"] == "2027-01-20")["entries"]  # noqa: E731
    assert [e["name"] for e in on()] == ["Oil leak", "Loose guard", "Noisy fan"]
    first, last = on()[0]["id"], on()[2]["id"]
    m.prioritise_work_orders([last], "urgent")
    m.prioritise_work_orders([first], "low")
    assert [e["name"] for e in on()] == ["Noisy fan", "Loose guard", "Oil leak"]


def test_one_persons_hours_ahead_arent_held_against_the_trades(crew):
    m = crew.on("dana")
    p = _plant(m)
    m.set_trade_hours({"Operator": 1})
    m.set_usual(p["look"], [{"uid": "ben"}, {"uid": "cat"}], "high")
    whole = m.work_ahead(4)
    assert whole["weeks"][1]["has"] == {"Operator": 1} and [x["uid"] for x in whole["people"]] == ["ben", "cat"]
    assert whole["priorities"] == ["high"]
    # A visit two people do counts whole for each.
    for narrow in ({"person": "ben"}, {"person": "cat"}, {"priority": "high"}):
        got = m.work_ahead(4, **narrow)
        assert [w["hours"].get("Operator", 0) for w in got["weeks"]] == [w["hours"].get("Operator", 0) for w in whole["weeks"]]
        assert all(w["has"] == {} and w["over"] == [] for w in got["weeks"])
    assert sum(w["jobs"] + w["visits"] for w in m.work_ahead(4, person="dana")["weeks"]) == 0
