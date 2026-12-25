"""Open work orders from another system: the backlog somebody brings with them on the day they switch. They come in
as open work orders like any others, the same sheet again changes nothing, and none gets round a rule."""

from __future__ import annotations

from datetime import date, datetime

import mongomock
import pytest

from backend.maintenance import importer, order_list
from backend.maintenance.core.errors import Invalid
from backend.maintenance.imports.kinds import WORK_ORDERS
from backend.maintenance.imports.fields import suggest_columns
from backend.maintenance.imports.problems import ImportProblems
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Maintenance, WorkManagementOff
from backend.maintenance.store import GraphStore
from backend.services import time_zones
from backend.tests.approvals_support import on_the_app
from backend.tests.test_maintenance_import_profiles import rebuilt

ORG, TODAY = "team:t-mill", "2027-01-04"  # a Monday
ANA, BEN = ({"uid": f"u-{n}", "name": name, "email": f"{n}@example.org", "role": role}
            for n, name, role in (("ana", "Ana Ruiz", "owner"), ("ben", "Ben Okafor", "member")))
SHEET = [
    {"Work order": "7001", "Position": "Mill > Feed pump", "Description": "Seal weeping", "Status": "INPRG", "Priority": "2 - High",
     "Work type": "Corrective", "Due date": "2027-01-20", "Planned for": "2027-01-15", "Assigned to": "Ben Okafor", "Trade": "Fitter",
     "Job notes": "Drips when it stops.", "Date raised": "2026-12-20", "Date closed": ""},
    {"Work order": "7002", "Position": "Mill > Fan", "Description": "Belt squeals", "Status": "WAPPR", "Priority": "", "Work type": "",
     "Due date": "", "Planned for": "", "Assigned to": "Acme Belts", "Trade": "", "Job notes": "", "Date raised": "2027-01-02",
     "Date closed": ""},
    {"Work order": "7003", "Position": "Mill > Fan", "Description": "Guard loose", "Status": "COMP", "Priority": "Low", "Work type": "",
     "Due date": "2026-12-30", "Planned for": "", "Assigned to": "Ben Okafor", "Trade": "", "Job notes": "", "Date raised": "2026-12-01",
     "Date closed": "2026-12-03"},
    {"Work order": "7004", "Position": "Mill > Fan", "Description": "Paint it", "Status": "CAN", "Priority": "", "Work type": "",
     "Due date": "", "Planned for": "", "Assigned to": "", "Trade": "", "Job notes": "", "Date raised": "2026-12-01", "Date closed": ""},
]


@pytest.fixture()
def m(monkeypatch):
    monkeypatch.setattr(time_zones, "now", lambda zone=None: datetime.fromisoformat(f"{TODAY}T09:00:00+00:00"))
    db = mongomock.MongoClient()["import_open"]
    db.teams.insert_one({"_id": "t-mill", "name": "Mill", "owner_uid": ANA["uid"], "members": [ANA, BEN]})
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, ANA["uid"])
    m.people = People(db, ORG, ANA)
    importer.run(m, [{"position": "Mill > Feed pump", "item": "KSB", "serial": "E-1", "fitted": "2018-03-04"},
                     {"position": "Mill > Fan"}])
    return m


def bring(m, rows=SHEET, dry=False, profile=None) -> dict:
    return importer.run(m, rows, dry, profile, "work_orders")


def at(m, name: str) -> str:
    return next(p["id"] for p in m.s.nodes(m.org, "Position") if p["name"] == name)


def job(m, number: str) -> dict:
    """The work order known by a number in the other system, as its page has it."""
    (found,) = [w for w in m.s.nodes(m.org, "WorkOrder") if w.get("external_id") == number]
    return m.work_order(found["id"])


def planned_from(m, number: str) -> list[str]:
    """The tasks a work order is for."""
    return [t["id"] for t in m.s.out(m.org, job(m, number)["id"], "FOR")]


def one(number="8001", **row) -> dict:
    return {"work order": number, "position": "Mill > Feed pump", "title": "Work", "status": "open", "opened": "2027-01-02", **row}


def grease(m, **more) -> str:
    """Every month on the pump, last done on 10 December: due on 10 January."""
    return m.create_task(at(m, "Feed pump"), "Grease the bearings", 1, "months", last_done="2026-12-10", **more)["id"]


def notes(said: dict) -> str:
    return "\n".join(said["notes"])


def problems(m, rows, profile=None) -> dict:
    before = m.s.snapshot()
    with pytest.raises(ImportProblems) as err:
        bring(m, rows, profile=profile)
    assert m.s.snapshot() == before
    return {(tuple(p["rows"]), p["column"]): p["text"] for p in err.value.problems}


# ---- what comes in ---------------------------------------------------------------------------------

def test_the_backlog_comes_in_open_with_what_the_sheet_says_of_it(m):
    tried = bring(m, dry=True)
    assert not m.s.nodes(m.org, "WorkOrder")
    assert tried["summary"] == "Brings in 1 closed work order and 2 open ones. 1 cancelled one is left out."
    said = bring(m)
    assert said["summary"] == "Brought in 1 closed work order and 2 open ones. 1 cancelled one is left out."
    assert {k: said[k] for k in ("rows", "new", "closed_orders", "open_orders", "already_there", "left_out")} == {
        "rows": 4, "new": 3, "closed_orders": 1, "open_orders": 2, "already_there": 0, "left_out": 1}
    seal = job(m, "7001")
    assert (seal["title"], seal["status"], seal["type"], seal["opened"], seal["due"], seal["planned_for"], seal["priority"]) == (
        "Seal weeping", "in_progress", "corrective", "2026-12-20", "2027-01-20", "2027-01-15", "high")
    assert (seal["trade"], seal["notes"], seal["position"]["name"]) == ("Fitter", "Drips when it stops.", "Feed pump")
    assert [(x["uid"], x["name"]) for x in seal["people"]] == [("u-ben", "Ben Okafor")]
    # What the other system called it is kept beside the status.
    assert [(x["status"], x["on"], x.get("note") or "") for x in seal["status_history"]] == [
        ("open", "2026-12-20", ""), ("in_progress", TODAY, "INPRG in the other system")]
    belt = job(m, "7002")
    assert (belt["status"], belt["type"], belt["due"], belt["assignee"]) == ("open", "other", None, "Acme Belts")
    assert belt["status_history"][-1]["note"] == "WAPPR in the other system"
    # The closed one is history, and first in the numbers: they were closed before the open ones were raised here.
    assert job(m, "7003")["status"] == "closed" and [job(m, f"700{n}")["number"] for n in (3, 1, 2)] == [1, 2, 3]
    assert m.open_work_order(at(m, "Fan"), "Next")["number"] == 4
    # Found by the number people know it by.
    assert [w["title"] for w in m.work_orders("open", q="7001")] == ["Seal weeping"]
    for tab, number, title in (("open", "7001", "Seal weeping"), ("done", "7003", "Guard loose")):  # and in the list's export
        assert [r[2] for r in order_list.rows(m, tab, q=number)] == [title]
    rebuilt(m)


def test_the_statuses_other_systems_use_are_known(m):
    words = {"open": ("Open", "WAPPR", "New", "CRTD", "Waiting for approval"), "planned": ("APPR", "Released", "Scheduled", "WSCH"),
             "in_progress": ("INPRG", "In progress", "Started"), "waiting": ("WMATL", "On hold", "WPCOND", "Awaiting parts")}
    rows = [one(f"{i}-{said}", title=said, status=said) for i, (_, many) in enumerate(words.items()) for said in many]
    assert bring(m, rows)["open_orders"] == 16
    assert {w["title"]: w["status"] for w in m.s.nodes(m.org, "WorkOrder")} == {
        said: status for status, many in words.items() for said in many}
    # One nobody has explained is asked about, and is then what the mapping says.
    odd = [one(status="Z7")]
    assert "'Z7' isn't open, planned, in_progress, waiting, closed or cancelled" in problems(m, odd)[(2,), "status"]
    bring(m, odd, profile={"values": {"status": {"Z7": "waiting"}}})
    assert job(m, "8001")["status"] == "waiting"


def test_a_long_title_is_shortened_and_nothing_the_row_says_is_lost(m):
    title = "Replace the seal " + "and check the shaft " * 14
    said = bring(m, [one(title=title, details="Bring the spare.", **{"what was done": "Isolated it.", "failure mode": "Seal worn",
                                                                       "hours": "3"})])
    w = job(m, "8001")
    assert len(w["title"]) <= 200 and w["type"] == "corrective"
    assert w["notes"].split("\n\n") == [title.strip(), "Bring the spare.", "Isolated it.", "Failure mode in the other system: Seal worn"]
    assert "Row 2: It has hours or a cost already. They aren't brought in on an open one" in notes(said)


def test_work_on_an_item_or_a_place(m):
    house = m.create_location("Pump house", parent_id=m.create_location("North site")["id"])["id"]
    loose = m.create_item("Spare motor", serial="M-9")["id"]
    bring(m, [one("1", position="", item="E-1", place=""), one("2", position="", item="M-9", place=""),
              one("3", position="", item="", place="North site > Pump house"), one("4", position="", item="", place="pump house"),
              one("5", position="", item="", place="Pump house", status="", closed="2027-01-03")])
    on = {n: m.s.out(m.org, job(m, n)["id"], "ON")[0]["id"] for n in "12345"}
    assert on == {"1": at(m, "Feed pump"), "2": loose, "3": house, "4": house, "5": house}  # E-1 is fitted there
    m.create_location("Pump house", parent_id=m.create_location("South site")["id"])
    said = problems(m, [one("6", position="", item="", place="Pump house"), one("7", position="", item="", place="Shed"),
                        one("8", position="", item="", place="Shed", status="", closed="2027-01-03", failed="yes"),
                        one("9", position="", item="", place="North site", status="", closed="2027-01-03", failed="yes")])
    assert "There are 2 locations called Pump house here: give its path" in said[(2,), "place"]
    assert "There's no location 'Shed' here" in said[(3, 4), "place"]
    assert "only something at a position can fail" in said[(5,), ""]
    rebuilt(m)


def test_a_row_with_no_closing_date_and_no_status_is_open_and_says_so(m):
    said = bring(m, [one("1", status="", opened=""), one("2", status="", closed="2027-01-03")])
    assert job(m, "1")["status"] == "open" and job(m, "1")["opened"] == TODAY and job(m, "2")["status"] == "closed"
    assert "Row 2: There's no closing date and no status: it comes in as open." in said["notes"]
    assert "Row 2: There's no day it was raised: it counts as raised today." in said["notes"]


# ---- who has it ------------------------------------------------------------------------------------

def test_people_are_matched_by_name_or_email_and_the_preview_names_who_isnt_here(m):
    m._emit("approval_group.saved", {"id": "crew", "name": "Day crew", "before": None, "on": TODAY,
                                     "by": {"uid": ANA["uid"], "name": ANA["name"]}, "at": f"{TODAY}T00:00:00+00:00",
                                     "people": [{"uid": p["uid"], "name": p["name"]} for p in (ANA, BEN)]})
    names = ("ben okafor", "Okafor, Ben", "BEN@example.org", "Day crew", "Sam Hill", "Sam Hill", "J. Roe")
    said = bring(m, [one(str(i), **{"assigned to": name}) for i, name in enumerate(names)], dry=True)
    assert notes(said).splitlines()[-1] == (
        "Nobody here goes by these names, so they're kept as typed and the work isn't in anybody's My work: "
        "Sam Hill (2 work orders) and J. Roe (1 work order).")
    bring(m, [one(str(i), **{"assigned to": name}) for i, name in enumerate(names)])
    has = [m._get(job(m, str(i))["id"], "WorkOrder")["people"][0] for i in range(7)]
    assert [x["uid"] for x in has] == ["u-ben"] * 3 + [None] * 4
    assert has[3]["group"] == "group_crew" and has[4]["name"] == "Sam Hill" and not has[4].get("group")
    rebuilt(m)


def test_a_name_two_people_have_isnt_guessed_at(m):
    m.people.db.teams.update_one({"_id": "t-mill"}, {"$push": {"members": {"uid": "u-two", "name": "Ben Okafor", "email": "b2@example.org"}}})
    m.people = People(m.people.db, ORG, ANA)
    said = bring(m, [one("1", **{"assigned to": "Ben Okafor"}), one("2", **{"assigned to": "b2@example.org"})])
    assert job(m, "1")["people"][0]["uid"] is None and job(m, "2")["people"][0]["uid"] == "u-two"
    assert "More than one person here goes by this name, so it's kept as typed. Use the email instead: Ben Okafor (1 work order)." in said["notes"]


# ---- the same sheet again -----------------------------------------------------------------------------

def test_the_same_sheet_again_changes_nothing_and_keeps_work_done_here_since(m):
    bring(m)
    seal = job(m, "7001")["id"]
    before, seen = m.s.snapshot(), m.s.event_count(m.org)
    again = bring(m)
    assert again["summary"] == "No new work orders. 3 are here already. 1 cancelled one is left out." and again["new"] == 0
    assert not [n for n in again["notes"] if n.startswith("Row")]  # nothing about it differs
    assert m.s.snapshot() == before and m.s.event_count(m.org) == seen
    # It's got on with here: waiting for a part, on another day. The old sheet doesn't take that back.
    m.set_work_status(seal, "waiting", "Seal on order")
    m.update_work_order(seal, due="2027-02-01")
    m.close_work_order(job(m, "7002")["id"], on=TODAY)
    before = m.s.snapshot()
    again = bring(m)
    assert m.s.snapshot() == before
    assert "Row 2: It has a different status and due date in the sheet: left as it is here." in again["notes"]
    assert "Row 3: It's closed here and still open in the sheet: left as it is here." in again["notes"]


def test_without_a_number_a_job_is_known_by_its_place_title_and_the_day_it_was_raised(m):
    rows = [{k: v for k, v in one(title=t, opened=d).items() if k != "work order"}
            for t, d in (("Service", "2027-01-02"), ("Service", "2027-01-03"), ("Check", ""))]
    assert bring(m, rows)["new"] == 3
    again = bring(m, rows)
    assert again["new"] == 0 and again["already_there"] == 3
    # Closed in a later sheet: with no number it can't be told to be the same one, and the preview says so.
    said = bring(m, [{"position": "Mill > Feed pump", "title": "Check", "closed": TODAY}])
    assert said["new"] == 1 and "is open here with the same title, on the same thing" in notes(said)


# ---- closed in the sheet since ----------------------------------------------------------------------

def closed(number="8001", **row) -> dict:
    return one(number, status="COMP", closed="2027-01-03", **row)


def test_one_that_was_open_and_is_closed_in_the_new_sheet_is_closed_here(m):
    bring(m, [one("1", title="Pump seized", type="corrective"), one("2", title="Look at the fan", position="Mill > Fan")])
    said = bring(m, [closed("1", title="Pump seized", type="corrective", failed="yes", replaced="yes",
                            **{"failure mode": "Bearing worn", "new serial": "E-2", "hours": "4", "cost": "250", "what was done": "Changed it"}),
                     closed("2", position="Mill > Fan")], dry=True)
    assert said["summary"] == "No new work orders. Closes 2 that are open here. Adds 1 failure, 1 replacement and 1 item."
    assert job(m, "1")["status"] == "open"
    bring(m, [closed("1", title="Pump seized", type="corrective", failed="yes", replaced="yes",
                     **{"failure mode": "Bearing worn", "new serial": "E-2", "hours": "4", "cost": "250", "what was done": "Changed it"}),
              closed("2", position="Mill > Fan")])
    w = job(m, "1")
    assert (w["status"], w["closed"], w["close_notes"], w["totals"]["hours"], w["totals"]["total"]) == (
        "closed", "2027-01-03", "Changed it", 4, 250)
    (did,) = w["actions"]
    assert (did["kind"], did["failure_mode"]["text"], did["removed"]["serial"], did["fitted"]["serial"]) == (
        "replace", "Bearing worn", "E-1", "E-2")
    # In from 4 March 2018 to 3 January 2027, a failure; the new one is still running.
    lives = sorted((r["c"], r["x"]) for r in m.life_data(at(m, "Feed pump")))
    assert [c for c, _ in lives] == [0, 1] and lives[0][1] == (date(2027, 1, 3) - date(2018, 3, 4)).days
    assert job(m, "2")["status"] == "closed" and job(m, "2")["actions"] == []
    seen = m.s.event_count(m.org)
    assert bring(m, [closed("1", title="Pump seized"), closed("2")])["summary"] == "No new work orders. 2 are here already."
    assert m.s.event_count(m.org) == seen
    rebuilt(m)


def test_one_worked_on_here_since_is_left_open_and_said(m):
    bring(m, [one("1"), one("2"), one("3", position="Mill > Fan")])
    m.log_labour(job(m, "1")["id"], 2, who="Ben")
    said = bring(m, [closed("1"), closed("2"), closed("3", position="Mill > Fan")])
    assert said["closed_here"] == 2 and said["already_there"] == 1 and job(m, "1")["status"] == "open"
    assert ("Row 2: It's closed in the sheet and open here. Work has been recorded on it here. It's left open: close it on its "
            "page.") in said["notes"]


def test_a_failure_the_item_history_may_have_already_isnt_counted_twice(m):
    bring(m, [one("1", type="corrective")])
    importer.run(m, [{"position": "Mill > Feed pump", "item": "KSB", "serial": "E-1", "fitted": "2018-03-04", "removed": "2027-01-03",
                      "failed": "yes"},
                     {"position": "Mill > Feed pump", "item": "KSB", "serial": "E-2", "fitted": "2027-01-03"}])
    before = m.life_data(at(m, "Feed pump"))
    said = bring(m, [closed("1", type="corrective", failed="yes", replaced="yes")])
    assert job(m, "1")["status"] == "open" and "could be counted twice" in notes(said)
    assert m.life_data(at(m, "Feed pump")) == before


def test_closing_needs_approval_so_a_sheet_doesnt_close_one(monkeypatch):
    for web in on_the_app(monkeypatch):
        m = web.m()
        pump = m.create_position("Pump", parent_id=m.create_position("Mill")["id"])["id"]
        web.rule("close_job")

        def send(status, closed, title="Seal"):
            text = f"Work order;Position;Title;Status;Closed\n9;Mill > Pump;{title};{status};{closed}\n".encode()
            r = web.call("POST", "/api/maintenance/import", "alex", files={"file": ("w.csv", text, "text/csv")}, json=None,
                         data={"kind": "work_orders"})
            assert r.status_code == 200, r.text
            return r.json()
        assert send("INPRG", "")["open_orders"] == 1  # raising a work order is never held, so bringing one in isn't
        said = send("COMP", m.today())
        assert said["closed_here"] == 0 and "Closing a work order needs approval in this team." in notes(said)
        (w,) = web.m().s.inn(web.org, pump, "ON", "WorkOrder")
        assert w["status"] == "in_progress"


def test_a_past_replacement_comes_in_beside_a_task_with_a_rule_on_plan_changes(monkeypatch):
    """The replacement task keeps the date it had, so the plan is the same and there's nothing to approve."""
    for web in on_the_app(monkeypatch):
        m = web.m()
        pump = m.create_position("Pump")["id"]
        swap = m.create_task(pump, "Replace the seal", 12, "months", outcome="fixed_interval")["id"]
        due = m.explain_task(swap)["task"]["next_due"]
        web.rule("plan_change")
        text = b"Work order;Position;Title;Replaced;Closed\n9;Pump;New seal;yes;2024-05-02\n"
        for dry in ("true", "false"):
            r = web.call("POST", "/api/maintenance/import", "alex", files={"file": ("w.csv", text, "text/csv")}, json=None,
                         data={"kind": "work_orders", "dry_run": dry})
            assert r.status_code == 200, r.text
            assert "It keeps its next due date" in notes(r.json())
        assert web.m().explain_task(swap)["task"]["next_due"] == due
        # A new date for it is a plan change, and still held.
        r = web.call("PATCH", f"/api/maintenance/tasks/{swap}", "alex", {"start": "2030-01-01"})
        assert r.status_code == 409, r.text


def test_no_rule_holds_open_ones_as_none_holds_raising_one_by_hand(monkeypatch):
    head = b"Work order;Position;Title;Status;Planned task;Closed\n"
    for web in on_the_app(monkeypatch):
        m = web.m()
        pump = m.create_position("Pump")["id"]
        m.create_task(pump, "Grease", 1, "months", last_done=m.today())
        lube = m.create_task(pump, "Check the oil", 1, "months", last_done=m.today())["id"]
        m.create_package("Round", position_id=pump, every=1, unit="months", tasks=[lube])
        for kind in ("plan_change", "raise_job", "defer_visit", "skip_visit", "past_limit"):
            web.rule(kind)

        def send(rows):
            r = web.call("POST", "/api/maintenance/import", "alex", files={"file": ("w.csv", head + rows, "text/csv")}, json=None,
                         data={"kind": "work_orders"})
            assert r.status_code == 200, r.text
            return r.json()
        assert send(b"1;Pump;Grease it;INPRG;Grease;\n2;Pump;Seal;WMATL;;\n3;Pump;Round;APPR;Round;\n")["open_orders"] == 3
        # Closing isn't covered by any of these, so the next sheet may.
        assert send(f"1;Pump;Grease it;COMP;Grease;{m.today()}\n".encode())["closed_here"] == 1
        before = web.store.snapshot()
        web.store.rebuild()
        assert web.store.snapshot() == before


# ---- planned here already ---------------------------------------------------------------------------

def test_a_job_for_a_planned_task_is_linked_so_the_app_raises_no_second_one(m):
    task = grease(m)
    said = bring(m, [one(title="Monthly grease", due="2027-01-08", **{"planned task": "grease the bearings"})])
    w = job(m, "8001")
    assert planned_from(m, "8001") == [task] and w["due"] == "2027-01-08" and w["type"] == "preventive"
    assert said["notes"] == ["Row 2: Linked to the planned task it names, so the app doesn't raise a second work order for the same visit."]
    assert m.generate(30)["work_orders"] == []
    # Closed in the next sheet: the task was done that day, and is next due a month on.
    assert bring(m, [closed(title="Monthly grease", **{"planned task": "Grease the bearings"})])["closed_here"] == 1
    assert m.explain_task(task)["task"]["next_due"] == "2027-02-03"
    rebuilt(m)


def test_a_task_is_known_by_its_id_and_gives_the_row_its_place_and_date(m):
    importer.run(m, [{"position": "Mill > Fan", "task": "Check the belt", "interval": "1 month", "last done": "2026-12-20",
                      "external id": "PM-7"}], kind="plan")
    said = bring(m, [one(position="", title="Belt", **{"planned task": "pm-7"})])
    assert "Row 2: There's no due date in the sheet, so it has its planned task's." in said["notes"]
    w = job(m, "8001")
    assert w["position"]["name"] == "Fan" and w["due"] == "2027-01-20"
    said = bring(m, [one("8002", position="Mill > Feed pump", title="Belt", **{"planned task": "PM-7"})])
    assert planned_from(m, "8002") == [] and "The planned task named is on something else here" in notes(said)


def test_a_date_after_the_tasks_own_isnt_a_way_round_deferring_it(m):
    task = grease(m)
    said = bring(m, [one(due="2027-03-01", **{"planned task": "Grease the bearings"})])
    w = job(m, "8001")
    assert w["due"] == "2027-01-10" and planned_from(m, "8001") == [task]
    assert "Row 2, due: The due date in the sheet is after the day the planned task is due here." in notes(said)
    with pytest.raises(Invalid, match="use Defer to move it later"):  # as it is by hand
        m.update_work_order(w["id"], due="2027-03-01")


def test_a_later_visit_than_the_next_one_comes_in_on_its_own(m):
    # Counted from the plan's dates: 10 January, then 10 February.
    task = m.create_task(
        at(m, "Feed pump"), "Lubricate", 1, "months", last_done="2026-12-10", rule={"kind": "monthly", "day": 10})["id"]
    said = bring(m, [one("1", due="2027-02-10", **{"planned task": "Lubricate"})])
    assert "Row 2: Its due date belongs to a later visit than the next one planned here" in notes(said)
    # Both on one sheet: the one due first is the next visit.
    said = bring(m, [one("3", due="2027-02-10", **{"planned task": "Lubricate"}), one("2", due="2027-01-20", **{"planned task": "Lubricate"})])
    assert planned_from(m, "1") == [] and job(m, "1")["due"] == "2027-02-10"
    assert planned_from(m, "2") == [task] and job(m, "2")["due"] == "2027-01-10"
    assert planned_from(m, "3") == [] and "Row 2: What it's planned from has another work order open here" in notes(said)


def test_a_job_the_app_has_raised_already_takes_the_old_number(m):
    task = grease(m)
    (raised,) = m.generate(30)["work_orders"]
    m.assign_work_orders([raised["id"]], [{"name": "Kit"}])
    row = one(title="Monthly grease", status="WMATL", due="2027-01-20", priority="High", details="Use the red gun.",
              **{"planned task": "Grease the bearings", "assigned to": "Ben Okafor"})
    said = bring(m, [row])
    assert said["summary"] == "No new work orders. 1 is open here already, raised from the plan: it took the old number."
    w = job(m, "8001")
    # What was blank is filled in; who has it and when it's due stay as they were here.
    assert (w["id"], w["number"], w["status"], w["priority"], w["due"], w["assignee"]) == (
        raised["id"], raised["number"], "waiting", "high", "2027-01-10", "Kit")
    assert w["notes"] == "Monthly grease\n\nUse the red gun." and planned_from(m, "8001") == [task]
    # Another row for the same task: one of the two is the visit's, and which isn't for the app to say.
    said = bring(m, [row, {**row, "work order": "8002"}])
    assert said["already_there"] == 1 and said["new"] == 1 and planned_from(m, "8002") == []
    assert "Row 3: What it's planned from has another work order open here" in notes(said)
    rebuilt(m)


def test_a_task_that_isnt_here_is_said_and_the_job_comes_in_on_its_own(m):
    said = bring(m, [one(**{"planned task": "Overhaul"})])
    assert planned_from(m, "8001") == []
    assert "Row 2, planned task: There's no planned task or package like the one named here" in notes(said)
    # One that only has a planned task's name for a title isn't taken to be for it. The preview says so.
    grease(m)
    said = bring(m, [one("3", title="Grease the bearings")])
    assert planned_from(m, "3") == [] and "Row 2, title: A planned task at the same place has this title" in notes(said)
    said = problems(m, [one("2", position="", **{"planned task": "Overhaul"})])
    assert "The row doesn't say where the work is either: give the position." in said[(2,), "planned task"]


@pytest.fixture()
def rounds(m):
    """A weekly round of the mill on Mondays, next on 11 January, of two tasks; a job for it is raised for each visit."""
    pump, fan = at(m, "Feed pump"), at(m, "Fan")
    tasks = [m.create_task(p, name, 1, "weeks", last_done="2027-01-04")["id"] for p, name in ((pump, "Check the oil"), (fan, "Check the belt"))]
    return m.create_package("Monday round", position_id=at(m, "Mill"), every=1, unit="weeks", weekday="monday", anchor="2027-01-11",
                            tasks=tasks)["id"]


def test_a_job_for_a_package_is_its_next_visit_with_a_line_for_each_task(m, rounds):
    row = one(position="Mill", title="Weekly walk-round", due="2027-01-12", priority="Low", **{"planned task": "Monday round"})
    said = bring(m, [row])
    assert said["open_orders"] == 1 and "Row 2: Brought in as the package's next visit" in notes(said)
    w = job(m, "8001")
    assert w["package"]["id"] == rounds and len(planned_from(m, "8001")) == 2 and (w["due"], w["priority"]) == ("2027-01-11", "low")
    assert w["title"] == "Monday round" and w["notes"] == "Weekly walk-round"
    assert m.generate(7)["work_orders"] == []
    assert bring(m, [row])["already_there"] == 1
    # It has a line for each task: which were done is for its page.
    said = bring(m, [closed(position="Mill", **{"planned task": "Monday round"})])
    assert said["closed_here"] == 0 and "It's a package's visit, with a line for each task." in notes(said)
    rebuilt(m)


def test_a_packages_job_raised_already_and_a_visit_further_on(m, rounds):
    m.raise_package_visit(rounds)
    said = bring(m, [one("1", position="Mill", **{"planned task": "Monday round"})])
    assert said["matched"] == 1 and job(m, "1")["package"]["id"] == rounds
    # One task of the round, with a number of its own: the visit's work order isn't that task's alone.
    said = bring(m, [one("2", **{"planned task": "Check the oil"})])
    assert planned_from(m, "2") == [] and "another work order open here" in notes(said)


def test_a_visit_after_the_next_isnt_raised_early(m, rounds):
    said = bring(m, [one("1", position="Mill", due="2027-01-18", **{"planned task": "Monday round"})])
    assert planned_from(m, "1") == [] and "belongs to a later visit" in notes(said)
    m.pause_package(rounds, "Shutdown")
    said = bring(m, [one("2", position="Mill", **{"planned task": "Monday round"})])
    assert planned_from(m, "2") == [] and "can't be raised now, so it comes in on its own, not linked. Monday round is paused" in notes(said)


# ---- what's refused ----------------------------------------------------------------------------------

def test_mistakes_are_said_by_row_and_column_and_nothing_goes_in(m):
    said = problems(m, [
        one("1", status="INPRG", closed="2027-01-03"),
        one("2", status="COMP"),
        one("3", due="soon"),
        one("4", priority="7"),
        one("5", position=""),
        one("6", position="Mill > Pimp"),
        one("7", opened="2027-02-01"),
        one("8", **{"planned date": "2027-02"}),
        one("9", title="One"), one("9", title="Another"),
    ])
    assert "It has a closing date (2027-01-03), and its status (INPRG) says it's still open." in said[(2,), "closed"]
    assert "Its status (COMP) says it's closed, and there's no closing date. Give the day" in said[(3,), "closed"]
    assert "'soon' isn't a date" in said[(4,), "due"]
    assert "'7' isn't urgent, high, normal or low. Say what it means in the mapping." in said[(5,), "priority"]
    assert "There's no position, and no item." in said[(6,), "position"]
    assert "There's no position 'Mill > Pimp' here" in said[(7,), "position"]
    assert "2027-02-01 is in the future" in said[(8,), "opened"]
    assert "is only a month: give the day" in said[(9,), "planned date"]
    assert "Rows 10 and 11 are both work order 9, and they differ" in said[(), "work order"]


def test_a_code_nobody_explained_on_a_closed_row_isnt_needed(m):
    assert bring(m, [one(status="ZZ9", closed="2027-01-03", priority="7")])["closed_orders"] == 1


def test_not_with_work_management_off(m, monkeypatch):
    m.set_work_orders(False)
    with pytest.raises(WorkManagementOff):
        bring(m)
    assert not m.s.nodes(m.org, "WorkOrder")


def test_the_headings_plant_systems_use_are_suggested():
    def of(*header):
        return {v: k for k, v in suggest_columns(WORK_ORDERS, list(header)).items()}
    # A planned finish isn't a finish: read as the closing date, a whole backlog would come in closed.
    assert of("Order", "Functional Loc.", "System status", "Basic fin. date", "Bas. start date", "Created on", "Main WorkCtr", "Priority") == {
        "Order": "external_id", "Functional Loc.": "position", "System status": "status", "Basic fin. date": "due",
        "Bas. start date": "planned", "Created on": "opened", "Main WorkCtr": "trade", "Priority": "priority"}
    assert of("WONUM", "LOCATION", "STATUS", "REPORTDATE", "TARGCOMPDATE", "SCHEDSTART", "ACTFINISH", "WOPRIORITY", "LEAD", "PMNUM") == {
        "WONUM": "external_id", "LOCATION": "position", "STATUS": "status", "REPORTDATE": "opened", "TARGCOMPDATE": "due",
        "SCHEDSTART": "planned", "ACTFINISH": "closed", "WOPRIORITY": "priority", "LEAD": "assignee", "PMNUM": "task"}


def test_nobody_is_told_of_what_a_sheet_brings_in(m):
    """One event for the whole sheet, as with every other: it's what a webhook goes by."""
    seen = m.s.event_count(m.org)
    bring(m)
    (e,) = m.s.log.since(0)[seen:]
    assert e["type"] == "import.applied" and e["payload"]["counts"]["open_orders"] == 2
