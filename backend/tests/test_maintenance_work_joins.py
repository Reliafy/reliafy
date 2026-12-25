"""Closing a job, who does the work, the stores, approvals and the calendar, met together: a close somebody has
to agree to with everything the job found and used, a visit put off whose job is a group's, and the lists that
have to know every kind of record and event. Made-up plant."""

import io
import json
import zipfile
from datetime import date, datetime

import mongomock
import pytest

from backend.maintenance import export_all, kept_year, plan_year, service, webhook_events, write_classes
from backend.maintenance.approvals.gate import Held
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.approvals_support import ORG, Crew, on_the_app, sent
from backend.tests.maintenance_people import seed

M, API = "/api/maintenance", "/api/v1/maintenance"
SENT, HALF, SAID_YES = "2027-01-04", "2027-01-05", "2027-01-07"


def _days(monkeypatch, day) -> None:
    monkeypatch.setattr(service.time_zones, "today", lambda name=None: date.fromisoformat(day()))
    monkeypatch.setattr(service.time_zones, "now", lambda: datetime.fromisoformat(f"{day()}T09:00+00:00"))


def _same_after_rebuild(store) -> None:
    before = store.snapshot()
    store.rebuild()
    assert store.snapshot() == before


def _all(m, start, end, **narrow) -> dict:
    """{(name, kind): the day it's on} of everything on the calendar."""
    read = m.calendar(start, end, **narrow)
    return {(e["name"], e["kind"]): e["on"] for d in [*read["days"], read["late"], read["no_date"]] for e in d["entries"]}


# ---- a close that waits, with everything in it ----------------------------------------------------


@pytest.fixture()
def web(monkeypatch):
    yield from on_the_app(monkeypatch)


def test_a_close_with_answers_a_stop_a_cause_and_parts_is_made_once_on_the_last_yes(web, monkeypatch):
    day = {"today": SENT}
    _days(monkeypatch, lambda: day["today"])
    m = web.m()
    site = m.create_location("North site")["id"]
    store = m.create_location("Main store")["id"]
    pump = m.create_position("Feed pump", location_id=site)["id"]
    felt = m.add_point(pump, "Vibration", "condition", "mm/s")["id"]
    seal = m.create_part("S-100", "Mechanical seal", unit_cost=120)["id"]
    m.adjust_stock(seal, store, 3, "bought")
    group = web.call("POST", f"{M}/approvals/groups", "dana", {"name": "Fitters", "people": ["alex", "eli"]}).json()["id"]
    task = m.create_task(pump, "Overhaul the seal", 1, "months", last_done="2026-12-10", trade="Fitter", checklist=[
        {"text": "Seal dry", "kind": "pass_fail"},
        {"text": "Vibration", "kind": "number", "unit": "mm/s", "highest": 4.5, "point_id": felt}])["id"]
    m.set_task_resources(task, {"labour": [{"trade": "Fitter", "people": 1, "hours": 2}], "spares": [{"part_id": seal, "qty": 2}]})
    web.call("PUT", f"{M}/usual/{task}", "alex", {"people": [{"group_id": group}], "priority": "high"})
    [job] = [w["id"] for w in m.generate_work_orders(horizon_days=30)]
    m.set_job_store(job, store)
    rule = {"what": ["close_job"], "steps": [{"people": ["eli", "fay"]}, {"people": ["dana", "fay"]}]}
    assert web.call("POST", f"{M}/approvals/rules", "dana", {"rule": rule}).status_code == 200
    web.tools_in_the_team()

    changes = [
        {"do": "work_orders.check", "args": {"work_order_id": job, "index": 0, "value": "fail", "note": "Weeping"}},
        {"do": "work_orders.check", "args": {"work_order_id": job, "index": 1, "value": 7.2}},
        {"do": "stops.add", "args": {"work_order_id": job, "hours": 3}},
        {"do": "work_orders.labour", "args": {"work_order_id": job, "hours": 2, "who": "Eli"}},
        {"do": "work_orders.part_used", "args": {"work_order_id": job, "part_id": seal, "quantity": 2, "from_location_id": store}},
        {"do": "work_orders.close", "args": {"work_order_id": job, "notes": "Dry now", "actions": [
            {"kind": "repair", "failure_mode": "Seal leaking", "cause": "wear", "notes": "Repacked"}]}}]
    before = web.events()
    r = web.call("POST", f"{API}/approvals.send", "alex", {"changes": changes, "reason": "Back in use tonight"}, bearer=web.token("alex"))
    assert r.status_code == 202, r.text
    asked = r.json()["sent_for_approval"]["id"]

    def as_it_was():
        """The job is open and its group's, on the calendar and in their work; its parts are still wanted."""
        now = web.m()
        wo = now.work_order(job)
        assert (wo["status"], wo["stops"], wo["parts"], [c.get("answer") for c in wo["checklist"]]) == ("open", [], [], [None] * 2)
        assert (wo["people"][0]["group_id"], wo["priority"]) == (group, "high")
        assert ("Overhaul the seal", "job") in _all(now, SENT, "2027-01-31", person=f"group:{group}")
        [row] = now.stores(part_id=seal)["rows"]
        assert (row["on_hand"], row["needed"]) == (3, 2)
        assert {t.split(".")[0] for t, _ in web.events()[len(before):]} == {"plan_draft", "approval"}

    as_it_was()
    day["today"] = HALF
    r = web.call("POST", f"{M}/approvals/{asked}/answer", "eli", {"answer": "approve"})
    assert r.status_code == 200 and not r.json().get("done"), r.text
    as_it_was()  # one yes of two makes nothing
    day["today"] = SAID_YES
    r = web.call("POST", f"{M}/approvals/{asked}/answer", "dana", {"answer": "approve"})
    assert r.status_code == 200 and r.json()["done"] is True, r.text

    now = web.m()
    wo = now.work_order(job)
    assert (wo["status"], wo["closed"]) == ("closed", SENT)
    assert [(c["answer"]["value"], c["answer"]["on"]) for c in wo["checklist"]] == [("fail", SENT), (7.2, SENT)]
    assert [(s["day"], s["hours"]) for s in wo["stops"]] == [(SENT, 3)]
    assert [(a["kind"], a["cause"]) for a in wo["actions"]] == [("repair", "wear")]
    assert [x["quantity"] for x in wo["parts"]] == [2] and [(x["who"], x["on"]) for x in wo["labour"]] == [("Eli", SENT)]
    assert now.cost_for_everyone(job) == 240
    [row] = now.stores(part_id=seal)["rows"]
    assert row["on_hand"] == 1  # issued once; what's wanted now is the next visit's
    [stock] = now.s.nodes(now.org, "Stock")
    assert [(mv["on"], mv["delta"]) for mv in stock["moves"]] == [(SENT, 3), (SENT, -2)]
    assert wo["parts"][0]["issued_on"] == SENT
    # The next visit counts from the day the work was done, and is the group's again, with no job yet.
    coming = now.calendar(SAID_YES, "2027-02-28", person=f"group:{group}")
    visits = [(e["on"], e["kind"], e["priority"]) for d in coming["days"] for e in d["entries"]]
    assert visits[0] == ("2027-02-04", "visit", "high") and all(kind == "visit" for _, kind, _ in visits)
    # Once each, however many say yes and however often.
    assert web.call("POST", f"{M}/approvals/{asked}/answer", "dana", {"answer": "approve"}).status_code != 200
    flat = [t for t, p in web.events() for t in ([e["type"] for e in p["events"]] if t == "plan_draft.issued" else [t])]
    assert {t: flat.count(t) for t in ("work_order.line_answered", "stop.added", "work_order.part_used", "stock.adjusted",
                                       "work_order.labour", "action.recorded", "action.cause_set", "work_order.closed")} == {
        "work_order.line_answered": 2, "stop.added": 1, "work_order.part_used": 1, "stock.adjusted": 2,
        "work_order.labour": 1, "action.recorded": 1, "action.cause_set": 1, "work_order.closed": 1}
    _same_after_rebuild(web.store)


# ---- a visit put off, whose job is a group's --------------------------------------------------------


@pytest.fixture()
def crew(monkeypatch):
    """Alex plans, Ben and Cat are the Fitters, Eli agrees to visits put off. crew.on(uid): as that one sees it."""
    c = Crew(monkeypatch, ("Alex", "Ben", "Cat", "Dana", "Eli"), today=SENT)
    _days(monkeypatch, lambda: c.day)
    db = mongomock.MongoClient()["joins"]
    db.teams.insert_one({"_id": "plant", "name": "Plant team", "owner_uid": "dana", "members": list(c.people.values())})
    signed_in = c.on

    def on(uid):
        m = signed_in(uid)
        m.people = People(db, ORG, c.people[uid])
        return m
    c.on, c.fitters = on, c.group("Fitters", "ben", "cat")
    c.rule("defer_visit", [(["eli", "dana"], "any")])
    return c


@pytest.mark.parametrize("raised", [False, True], ids=["no job yet", "its job raised"])
def test_a_deferred_visits_job_is_the_groups_on_its_new_day(crew, raised):
    m = crew.on("alex")
    pump = m.create_position("Feed pump")["id"]
    tasks = [m.create_task(pump, name, 3, "months", trade="Fitter")["id"] for name in ("Grease it", "Check the belts")]
    visit = m.create_package("Quarterly visit", position_id=pump, every=3, unit="months", anchor="2027-01-18",
                             tasks=[{"task_id": t} for t in tasks])["id"]
    m.set_usual(visit, [{"group_id": crew.fitters}], "high")
    if raised:
        m.generate_work_orders(horizon_days=30)
    kind = "job" if raised else "visit"
    entry = ("Quarterly visit", kind)

    def on(uid="alex", **narrow):
        return _all(crew.on(uid), SENT, "2027-02-28", **narrow).get(entry)

    assert on() == on(person=f"group:{crew.fitters}") == on("ben", person="me") == "2027-01-18" and on(person="nobody") is None
    with pytest.raises(Held):
        m.defer_visit(visit, "2027-02-10", "The line runs that week")
    assert on() == "2027-01-18"
    r = sent(lambda: crew.on("alex").defer_visit(visit, "2027-02-10", "The line runs that week"))
    assert on() == "2027-01-18"
    crew.day = HALF
    assert crew.on("eli").answer_approval(r["id"], "approve")["done"] is True
    assert on() == on(person=f"group:{crew.fitters}") == on("cat", person="me") == "2027-02-10"

    # The job is theirs whichever came first, and one of them taking it leaves it off the other's list.
    if not raised:
        crew.day = "2027-01-25"
        [job] = crew.on("alex").generate_work_orders(horizon_days=30)
        kind = "job"
        entry = ("Quarterly visit", kind)
    [job] = crew.on("alex").work_orders(status="open")
    assert (job["due"], job["people"][0]["group_id"], job["priority"]) == ("2027-02-10", crew.fitters, "high")
    for uid in ("ben", "cat"):
        work = crew.on(uid).my_work()
        assert [w["id"] for k in ("late", "this_week", "later") for w in work[k]] == [job["id"]]
    crew.on("ben").take_work_order(job["id"])
    assert (on("ben", person="me"), on("cat", person="me"), on(person=f"group:{crew.fitters}")) == ("2027-02-10", None, None)
    # Putting it off moved nothing but itself, and nobody taking it did either.
    read = crew.on("alex").calendar("2027-04-01", "2027-05-31")
    assert [(e["on"], e["people"][0]["name"]) for d in read["days"] for e in d["entries"]] == [("2027-04-18", "Fitters")]
    crew.same_after_rebuild()


@pytest.mark.parametrize("held", ["put off", "a day off"])
def test_a_package_visit_held_on_another_day_loses_none_after_it(monkeypatch, held):
    """Every page that counts a year of visits: the plan's cost, the calendar, the hours ahead, the parts to buy."""
    day = {"today": SENT}
    _days(monkeypatch, lambda: day["today"])
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "u", "alex")
    pump = m.create_position("Feed pump")["id"]
    task = m.create_task(pump, "Grease it", 3, "months")["id"]
    visit = m.create_package("Quarterly visit", position_id=pump, every=3, unit="months", anchor="2027-01-18",
                             tasks=[{"task_id": task}])["id"]

    def coming():
        return plan_year.year_of(m, [pump])["tasks"][task]["days"]

    assert coming() == ["2027-01-18", "2027-04-18", "2027-07-18", "2027-10-18"]
    if held == "put off":
        m.defer_visit(visit, "2027-02-10", "The line runs that week")
        first, rest = "2027-02-10", ["2027-04-18", "2027-07-18", "2027-10-18"]
    else:
        m.set_working_days(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
                           [{"from": "2027-01-18", "to": "2027-01-18", "name": "Site shut"}], "after")
        first, rest = "2027-01-19", ["2027-04-19", "2027-07-19", "2027-10-18"]  # 18 April and 18 July are Sundays
    assert coming() == [first, *rest]
    # And so it goes: once this one's done, the next is where the year said.
    [job] = m.generate_work_orders(horizon_days=45)
    assert (job["due"], coming()) == (first, [first, *rest])
    day["today"] = first
    m.check_item(job["id"], 0)
    m.close_work_order(job["id"])
    assert coming()[:3] == rest
    _same_after_rebuild(m.s)


# ---- the lists that have to know every kind -----------------------------------------------------------

#: Kinds of record the full export has no row for, and where they are instead.
NOT_ROWS = {
    "Condition": "words on the assets it's applied to", "ImportProfile": "how to read a sheet, not a record",
    "Interface": "drawn between two assets", "ItemClass": "a column of the items", "Manufacturer": "a column of the parts and items",
    "Plan": "a view of the tasks, which are all there", "PlanDraft": "changes not made yet", "PlanVersion": "the tasks as they were",
    "RedundancyGroup": "drawn between assets", "SignalChannel": "a feed's settings", "Standard": "on its function's row",
    "TradeHours": "a column of the trades",
}


def test_every_kind_of_record_is_in_the_full_export():
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "u", "alex")
    seed(m)
    out = io.BytesIO()
    export_all.write_zip(m, out, "Demo")
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as z:
        text = "\n".join(z.read(n).decode() for n in z.namelist() if n.startswith("json/"))
        assert json.loads(z.read("json/trades.json"))
    nodes, *_ = m.s.snapshot()
    left_out = {label for id, _, label, _ in nodes if id not in text}
    assert left_out == set(NOT_ROWS), "a new kind of record is a table in export_all.py, or said here with why not"


def test_every_event_type_is_in_the_class_and_kept_year_tables():
    """What a rule reads and what the calendar does, for each: a new one is decided on, not found out."""
    assert set(write_classes.EVENTS) == set(PROJECTORS)
    lists = (kept_year.NEAR, kept_year.NO_DATE, kept_year.AFRESH, kept_year.HOLDS)
    assert set().union(*lists) == set(PROJECTORS) and sum(map(len, lists)) == len(PROJECTORS)


def test_a_webhooks_events_all_come_from_the_log():
    """Each can be sent by something a workspace does, and has a body to send."""
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "u", "alex")
    ids = seed(m)
    m.update_part_order(ids["order_id"], reference="PO-9")
    m.cancel_part_order(ids["order_id"])
    m.cancel_work_order(ids["work_order_id"])
    m.add_corrective_action(ids["report_id"], "Raise it")
    repair = m.open_work_order(ids["position_id"], "Leaking")["id"]
    m.close_work_order(repair, [{"kind": "repair"}])
    m.say_what_failed(repair, failure_mode_text="Seal worn")
    m.reopen_work_order(repair, "The wrong job")
    logged = {w["type"]: w for e in m.s.log.since(0) for w in webhook_events.of_logged({"id": str(e["seq"]), "at": SENT, **e})}
    # An alarm, what a feed proposes and a request have tests of their own (test_webhooks.py).
    assert set(webhook_events.EVENT_TYPES) - set(logged) == {"alarm.raised", "proposal.made", "proposal.decided",
                                                             "request.made", "request.answered"}
    for type, event in logged.items():
        assert webhook_events.body(m, {"id": "u", "name": "Demo"}, event)["type"] == type
