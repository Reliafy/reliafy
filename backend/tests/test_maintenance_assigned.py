"""Who does the work and how urgent it is (Dec 2026, assigned.py): the people on a job, who usually does a
task's or a package's, priorities, several jobs changed at once, My work, a leaver's jobs handed over, and
hours by a member with a usual rate."""

from datetime import date

import mongomock
import pytest

from backend.maintenance.core.errors import Invalid, LimitReached, NotFound
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import time_zones

ORG = "team:t-as"
ANA, BEN, CAM = ({"uid": f"u-{n}", "name": name, "email": f"{n}@example.org", "role": role}
                 for n, name, role in (("ana", "Ana Ruiz", "owner"), ("ben", "Ben Okafor", "member"),
                                       ("cam", "Cam Doyle", "member")))


@pytest.fixture()
def today(monkeypatch):
    class Clock:
        day = date(2026, 11, 11)  # a Wednesday

        def set(self, text):
            self.day = date.fromisoformat(text)

    clock = Clock()
    monkeypatch.setattr(time_zones, "today", lambda zone=None: clock.day)
    return clock


@pytest.fixture()
def db():
    db = mongomock.MongoClient()["assigned"]
    db.teams.insert_one({"_id": "t-as", "name": "Northside", "owner_uid": ANA["uid"], "members": [ANA, BEN, CAM]})
    return db


@pytest.fixture()
def as_(today, db):
    """The workspace as one of the team sees it: as_(BEN)."""
    store = GraphStore(":memory:", PROJECTORS)

    def one(user):
        m = Maintenance(store, ORG, user["uid"])
        m.people = People(db, ORG, user)
        return m
    return one


@pytest.fixture()
def m(as_):
    return as_(ANA)


def _leaves(db, user):
    db.teams.update_one({"_id": "t-as"}, {"$pull": {"members": {"uid": user["uid"]}}})


def _same_after_rebuild(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _types(m):
    return [e["type"] for e in m.s.log.since(0)]


def _uids(wo):
    return [x["uid"] or x["name"] for x in wo["people"]]


def _pump(m):
    return m.create_position("Feed pump")["id"]


# ---- the people on a job -------------------------------------------------------------------

def test_a_job_has_a_lead_and_others(m):
    pump = _pump(m)
    wo = m.open_work_order(pump, "Replace the seal")
    assert (wo["people"], wo["priority"]) == ([], None)

    done = m.assign_work_orders([wo["id"]], [{"uid": BEN["uid"]}, {"name": "Acme  Pumps"}, {"uid": CAM["uid"]}])
    assert done["changed"] == 1
    now = m.work_order(wo["id"])
    assert now["people"] == [{"uid": BEN["uid"], "name": "Ben Okafor", "lead": True},
                             {"uid": None, "name": "Acme Pumps", "lead": False},
                             {"uid": CAM["uid"], "name": "Cam Doyle", "lead": False}]
    assert now["assignee"] == "Ben Okafor"  # what reads the one name goes on reading the lead's
    assert m.assign_work_orders([wo["id"]], [{"uid": BEN["uid"]}, {"name": "acme pumps"}, {"uid": CAM["uid"]}])["changed"] \
        == 1  # a name typed differently is a change to it
    assert m.assign_work_orders([wo["id"]], m.s.node(ORG, wo["id"])["people"])["changed"] == 0
    assert m.assign_work_orders([wo["id"]], [])["changed"] == 1
    assert (m.work_order(wo["id"])["people"], m.work_order(wo["id"])["assignee"]) == ([], "")
    _same_after_rebuild(m)


def test_a_typed_name_is_never_taken_for_a_member(m, as_):
    pump = _pump(m)
    wo = m.open_work_order(pump, "Replace the seal")["id"]
    m.assign_work_orders([wo], [{"name": "Ben Okafor"}])
    assert m.work_order(wo)["people"] == [{"uid": None, "name": "Ben Okafor", "lead": True}]
    assert as_(BEN).my_work()["later"] == []
    # Nor is one typed on a job before there were people to pick.
    old = m.open_work_order(pump, "Grease it")["id"]
    m.update_work_order(old, assignee="Ben Okafor")
    assert m.work_order(old)["people"] == [{"uid": None, "name": "Ben Okafor", "lead": True}]
    assert as_(BEN).my_work()["later"] == []
    m.assign_work_orders([old], [{"uid": BEN["uid"]}])  # picking the member replaces it
    assert _uids(m.work_order(old)) == [BEN["uid"]]
    assert [w["id"] for w in as_(BEN).my_work()["later"]] == [old]


def test_typing_over_the_lead_keeps_the_others(m):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.assign_work_orders([wo], [{"uid": BEN["uid"]}, {"uid": CAM["uid"]}])
    before = len(_types(m))
    m.update_work_order(wo, assignee="Ben Okafor", trade="Fitter")  # a form that sends every field back
    assert _types(m)[before:] == ["work_order.updated"]
    assert _uids(m.work_order(wo)) == [BEN["uid"], CAM["uid"]]
    m.update_work_order(wo, assignee="Acme Pumps")
    assert _uids(m.work_order(wo)) == ["Acme Pumps", CAM["uid"]]
    m.update_work_order(wo, assignee="")
    assert _uids(m.work_order(wo)) == []
    _same_after_rebuild(m)


def test_who_can_be_put_on_a_job(m):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    for people, words in (([{"uid": "u-nobody"}], "isn't in this team"), ([{"uid": 7}], "text"), ([{"name": " "}], "Say who"),
                          ([3], "Each person"), ({"uid": ["x"]}, "text"), (5, "must be a list")):
        with pytest.raises(Invalid, match=words):
            m.assign_work_orders([wo], people)
    with pytest.raises(LimitReached, match="At most 10 people"):
        m.assign_work_orders([wo], [{"name": f"Hand {n}"} for n in range(11)])
    assert len(m.assign_work_orders([wo], [{"name": f"Hand {n}"} for n in range(10)])["work_orders"][0]["people"]) == 10
    with pytest.raises(Invalid, match="Say which"):
        m.assign_work_orders([], [])
    with pytest.raises(NotFound):
        m.assign_work_orders(["nope"], [])
    m.cancel_work_order(wo)
    with pytest.raises(Invalid, match="only open ones"):
        m.assign_work_orders([wo], [])


# ---- several at once -----------------------------------------------------------------------

def test_several_jobs_are_changed_together_an_event_each(m):
    pump = _pump(m)
    jobs = [m.open_work_order(pump, f"Job {n}", due="2026-11-20")["id"] for n in range(4)]
    m.prioritise_work_orders(jobs[:1], "High")
    before = len(_types(m))
    assert m.assign_work_orders(jobs, [{"uid": CAM["uid"]}])["changed"] == 4
    assert m.prioritise_work_orders(jobs, "high")["changed"] == 3  # one was high already
    assert m.plan_work_orders(jobs, "2026-11-18")["changed"] == 4
    assert _types(m)[before:] == ["work_order.assigned"] * 4 + ["work_order.priority_set"] * 3 + ["work_order.updated"] * 4
    for wid in jobs:
        wo = m.work_order(wid)
        assert (_uids(wo), wo["priority"], wo["planned_for"], wo["due"]) == ([CAM["uid"]], "high", "2026-11-18", "2026-11-20")
    m.plan_work_orders(jobs[:1], "")
    m.prioritise_work_orders(jobs[:1], "")
    assert (m.work_order(jobs[0])["planned_for"], m.work_order(jobs[0])["priority"]) == (None, None)
    with pytest.raises(Invalid, match="urgent, high, normal, low"):
        m.prioritise_work_orders(jobs, "asap")
    _same_after_rebuild(m)


def test_raising_a_job_for_somebody_checks_them_first(m):
    pump = _pump(m)
    with pytest.raises(Invalid):
        m.with_who(lambda: m.raise_by_hand(pump, "Replace the seal"), [{"uid": "u-nobody"}])
    assert m.work_orders() == []
    wo = m.with_who(lambda: m.raise_by_hand(pump, "Replace the seal"), [{"uid": BEN["uid"]}], "urgent")
    assert (_uids(wo), wo["priority"]) == ([BEN["uid"]], "urgent")
    wo = m.with_who(lambda: m.update_work_order(wo["id"], due="2026-11-20"), [], "", wo["id"])
    assert (wo["people"], wo["priority"], wo["due"]) == ([], None, "2026-11-20")


# ---- who usually does it --------------------------------------------------------------------

def test_a_tasks_jobs_go_to_who_usually_does_it(m):
    pump = _pump(m)
    task = m.create_task(pump, "Check the seal", 1, "months", last_done="2026-10-20")["id"]
    had = m.set_usual(task, [{"uid": BEN["uid"]}, {"name": "Acme Pumps"}], "high")
    assert (had["changed"], had["open_jobs"], had["raised_by"], had["kind"]) == (0, [], None, "task")
    m.generate(30)
    [wo] = m.work_orders("open")
    assert (_uids(wo), wo["priority"], wo["assignee"]) == ([BEN["uid"], "Acme Pumps"], "high", "Ben Okafor")

    # A change stays with the task unless the open jobs are ticked, and then a started one is left.
    m.set_usual(task, [{"uid": CAM["uid"]}])
    assert _uids(m.work_order(wo["id"])) == [BEN["uid"], "Acme Pumps"]
    m.set_usual(task, None, "low", open_jobs=True)
    now = m.work_order(wo["id"])
    assert (_uids(now), now["priority"]) == ([BEN["uid"], "Acme Pumps"], "low")  # only what was given goes on
    assert m.set_usual(task, [{"uid": CAM["uid"]}], open_jobs=True)["changed"] == 1
    assert _uids(m.work_order(wo["id"])) == [CAM["uid"]]
    m.set_work_status(wo["id"], "in_progress")
    started = m.set_usual(task, [], "", open_jobs=True)
    assert (started["changed"], started["people"], started["priority"]) == (0, [], None)
    assert started["open_jobs"][0]["started"]
    assert _uids(m.work_order(wo["id"])) == [CAM["uid"]]
    _same_after_rebuild(m)


def test_a_packages_jobs_go_to_who_usually_does_the_package(m):
    pump = _pump(m)
    tasks = [m.create_task(pump, name, 1, "months", last_done="2026-10-20")["id"] for name in ("Check the seal", "Grease")]
    m.set_usual(tasks[0], [{"uid": BEN["uid"]}], "urgent")
    package = m.create_package("Monthly service", position_id=pump, every=1, unit="months", anchor="2026-11-20",
                               tasks=[{"task_id": t} for t in tasks])["id"]
    m.set_usual(package, [{"uid": CAM["uid"]}], "low")
    assert m.usual(tasks[0])["raised_by"] == {"id": package, "name": "Monthly service"}
    m.generate(30)
    [wo] = m.work_orders("open")
    assert (_uids(wo), wo["priority"]) == ([CAM["uid"]], "low")
    assert [j["id"] for j in m.usual(package)["open_jobs"]] == [wo["id"]]
    assert m.usual(tasks[0])["open_jobs"] == []  # the package's job, not the task's own
    layer = m.create_package("Yearly", parent_id=package, every=12, unit="months", anchor="2026-11-20")["id"]
    with pytest.raises(Invalid, match="done on the visits of Monthly service"):
        m.set_usual(layer, [{"uid": CAM["uid"]}])
    assert m.usual(layer)["raised_by"]["id"] == package
    _same_after_rebuild(m)


def test_a_copied_assets_tasks_keep_who_usually_does_them(m):
    pump = _pump(m)
    task = m.create_task(pump, "Check the seal", 1, "months")["id"]
    m.create_task(pump, "Grease", 1, "months")
    m.set_usual(task, [{"uid": BEN["uid"]}], "high")
    copy = m.copy_position(pump, "Feed pump B")["id"]
    found = {t["name"]: m.usual(t["id"]) for t in m.position(copy)["tasks"]}
    assert (_uids(found["Check the seal"]), found["Check the seal"]["priority"]) == ([BEN["uid"]], "high")
    assert (found["Grease"]["people"], found["Grease"]["priority"]) == ([], None)
    _same_after_rebuild(m)


def test_what_usual_refuses(m):
    task = m.create_task(_pump(m), "Check the seal", 1, "months")["id"]
    with pytest.raises(Invalid, match="or both"):
        m.set_usual(task)
    with pytest.raises(NotFound):
        m.set_usual(_pump(m), [])
    m.retire_task(task)
    with pytest.raises(Invalid, match="retired"):
        m.set_usual(task, [])


# ---- lists and My work -----------------------------------------------------------------------

def test_orders_are_narrowed_by_person_and_priority(m, as_):
    pump = _pump(m)
    a, b, c, d = (m.open_work_order(pump, f"Job {x}")["id"] for x in "abcd")
    m.assign_work_orders([a, b], [{"uid": BEN["uid"]}])
    m.assign_work_orders([b], [{"uid": CAM["uid"]}, {"uid": BEN["uid"]}])
    m.update_work_order(c, assignee="Acme Pumps")
    m.prioritise_work_orders([a, d], "urgent")

    def found(who=m, **kw):
        return {w["id"] for w in who.work_orders("open", **kw)}
    assert found(person=BEN["uid"]) == {a, b}  # the lead or not
    assert found(as_(CAM), person="me") == {b}
    assert found(person="nobody") == {d}
    assert found(person="name:acme pumps") == {c}
    assert found(person=BEN["uid"], priority="urgent") == {a}
    assert found(priority="none") == {b, c}
    assert found(person="u-nobody") == set()
    with pytest.raises(Invalid):
        found(priority="asap")

    from backend.maintenance import order_list
    numbers = [row[1] for row in order_list.rows(m, "open", person=BEN["uid"])]
    assert sorted(numbers) == sorted(m.work_order(x)["number"] for x in (a, b))
    [row] = order_list.rows(m, "open", person=CAM["uid"])
    cells = dict(zip([h for h, _ in order_list.COLUMNS], row))
    assert (cells["Assignee"], cells["Also assigned"]) == ("Cam Doyle", "Ben Okafor")


def test_my_work_is_late_this_week_and_later(m, as_):
    pump = _pump(m)

    def job(title, due=None, planned=None, priority=None, people=(BEN,)):
        wo = m.open_work_order(pump, title, due=due)["id"]
        m.assign_work_orders([wo], [{"uid": x["uid"]} for x in people])
        if planned:
            m.plan_work_orders([wo], planned)
        if priority:
            m.prioritise_work_orders([wo], priority)
        return wo
    job("Late, plain", "2026-11-09")
    job("Late, urgent", "2026-11-10", priority="urgent")
    job("Due today", "2026-11-11", priority="low")
    job("Due Sunday", "2026-11-15")
    job("Next week, planned for Friday", "2026-11-18", "2026-11-13", "high")
    job("Next Monday", "2026-11-16", priority="low")
    job("No date")
    job("No date, high", priority="high")
    job("Helping Cam", "2026-11-12", people=(CAM, BEN))
    job("Cam's", "2026-11-12", people=(CAM,))
    m.cancel_work_order(job("Not needed", "2026-11-12"))

    mine = as_(BEN).my_work()
    assert (mine["today"], mine["week_ends"]) == ("2026-11-11", "2026-11-15")
    assert {k: [w["title"] for w in mine[k]] for k in ("late", "this_week", "later")} == {
        "late": ["Late, urgent", "Late, plain"],
        "this_week": ["Next week, planned for Friday", "Helping Cam", "Due Sunday", "Due today"],
        "later": ["No date, high", "No date", "Next Monday"]}
    assert all(as_(ANA).my_work()[k] == [] for k in ("late", "this_week", "later"))


def test_the_week_ends_on_its_own_sunday(m, today):
    today.set("2026-11-15")
    assert m.my_work()["week_ends"] == "2026-11-15"
    today.set("2026-11-16")
    assert m.my_work()["week_ends"] == "2026-11-22"


# ---- somebody leaves --------------------------------------------------------------------------

def test_a_leavers_jobs_say_so_and_go_to_someone_else_in_one_go(m, as_, db):
    pump = _pump(m)
    jobs = [m.open_work_order(pump, f"Job {n}")["id"] for n in range(3)]
    task = m.create_task(pump, "Check the seal", 1, "months")["id"]
    package = m.create_package("Monthly service", position_id=pump, every=1, unit="months")["id"]
    m.assign_work_orders(jobs[:1], [{"uid": BEN["uid"]}])
    m.assign_work_orders(jobs[1:2], [{"uid": CAM["uid"]}, {"uid": BEN["uid"]}])
    m.set_usual(task, [{"uid": BEN["uid"]}])
    m.set_usual(package, [{"uid": BEN["uid"]}, {"name": "Acme Pumps"}])
    old = m.open_work_order(pump, "Done before")["id"]
    m.assign_work_orders([old], [{"uid": BEN["uid"]}])
    m.cancel_work_order(old)
    assert m.people_who_left() == []

    _leaves(db, BEN)
    m = as_(ANA)
    assert m.work_order(jobs[0])["people"] == [{"uid": BEN["uid"], "name": "Ben Okafor", "lead": True, "left": True}]
    assert m.people_who_left() == [{"uid": BEN["uid"], "name": "Ben Okafor", "group": False, "work_orders": 2,
                                    "tasks": 1, "packages": 1}]
    assert [x["uid"] for x in m.team()["members"]] == [ANA["uid"], CAM["uid"]]
    with pytest.raises(Invalid, match="isn't in this team"):
        m.assign_work_orders([jobs[2]], [{"uid": BEN["uid"]}])
    m.assign_work_orders([jobs[0]], [{"uid": BEN["uid"]}, {"uid": ANA["uid"]}])  # already on it: may stay

    before = len(_types(m))
    assert m.hand_over(BEN["uid"], {"uid": CAM["uid"]}) == {"work_orders": 2, "tasks": 1, "packages": 1}
    assert sorted(_types(m)[before:]) == ["package.usual_set", "task.usual_set", "work_order.assigned", "work_order.assigned"]
    assert _uids(m.work_order(jobs[0])) == [CAM["uid"], ANA["uid"]]
    assert _uids(m.work_order(jobs[1])) == [CAM["uid"]]  # he was on it too: once
    assert _uids(m.usual(task)) == [CAM["uid"]]
    assert _uids(m.usual(package)) == [CAM["uid"], "Acme Pumps"]
    assert _uids(m.work_order(old)) == [BEN["uid"]]  # what's finished keeps who did it
    assert m.people_who_left() == []
    with pytest.raises(Invalid, match="no open jobs"):
        m.hand_over(BEN["uid"], {"uid": CAM["uid"]})
    m.hand_over(CAM["uid"])  # to nobody
    assert (m.work_order(jobs[1])["people"], m.work_order(jobs[1])["assignee"]) == ([], "")
    assert _uids(m.usual(package)) == ["Acme Pumps"]
    _same_after_rebuild(m)


def test_a_name_that_changed_is_shown_as_it_is_now(m, as_, db):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.assign_work_orders([wo], [{"uid": BEN["uid"]}])
    db.teams.update_one({"_id": "t-as", "members.uid": BEN["uid"]}, {"$set": {"members.$.name": "Ben Ade"}})
    m = as_(ANA)
    assert m.work_order(wo)["people"][0]["name"] == "Ben Ade"


# ---- hours and rates ---------------------------------------------------------------------------

def test_a_usual_rate_prices_the_hours_and_only_the_owner_sees_it(m, as_, today):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.set_usual_rate(BEN["uid"], 82.5)
    ben = as_(BEN)
    assert [(x["uid"], x["has_rate"], "rate" in x) for x in ben.team()["members"]] == [
        (ANA["uid"], False, False), (BEN["uid"], True, False), (CAM["uid"], False, False)]
    assert {x["uid"]: x["rate"] for x in m.team()["members"]} == {ANA["uid"]: None, BEN["uid"]: 82.5, CAM["uid"]: None}

    seen = ben.log_labour(wo, 2, uid="me")
    [line] = seen["labour"]
    assert (line["who"], line["uid"], line["rate"], line["rate_private"]) == ("Ben Okafor", BEN["uid"], None, True)
    assert seen["totals"] == {"hours": 2, "labour": 0, "parts": 0, "other": 0, "total": 0, "private_rates": 1}
    owner = m.work_order(wo)
    assert (owner["labour"][0]["rate"], owner["totals"]["labour"], owner["totals"].get("private_rates")) == (82.5, 165, None)

    # The rate changes: hours logged before keep theirs, and hours for an earlier day take that day's.
    today.set("2026-11-20")
    m.set_usual_rate(BEN["uid"], 90)
    m.log_labour(wo, 1, uid=BEN["uid"])
    m.log_labour(wo, 1, uid=BEN["uid"], on="2026-11-12")
    m.log_labour(wo, 1, uid=BEN["uid"], rate=120)  # and whoever runs the workspace may say otherwise
    assert sorted((x["on"], x["rate"]) for x in m.work_order(wo)["labour"]) == [
        ("2026-11-11", 82.5), ("2026-11-12", 82.5), ("2026-11-20", 90), ("2026-11-20", 120)]
    with pytest.raises(Invalid, match="leave the rate out"):
        ben.log_labour(wo, 1, uid=BEN["uid"], rate=500)
    with pytest.raises(Invalid, match="owner or an administrator"):
        ben.set_usual_rate(BEN["uid"], 500)

    # Nothing in the log or the graph says what it is.
    assert "82.5" not in str(list(m.s.log.since(0))) and "82.5" not in str(m.s.snapshot())
    m.set_usual_rate(BEN["uid"], None)
    assert m.team()["members"][1]["rate"] is None
    m.log_labour(wo, 1, uid=BEN["uid"], rate=40)  # no usual rate now: as anybody's
    assert [x["rate"] for x in as_(CAM).work_order(wo)["labour"] if not x.get("rate_private")] == [40]
    _same_after_rebuild(m)


def test_removing_the_hours_removes_what_they_cost(m, db):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.set_usual_rate(BEN["uid"], 80)
    line = m.log_labour(wo, 2, uid=BEN["uid"])["labour"][0]["id"]
    assert db.maintenance_line_rates.count_documents({}) == 1
    assert m.remove_entry(line)["totals"]["total"] == 0
    assert db.maintenance_line_rates.count_documents({}) == 0


def test_a_line_whose_own_rate_was_never_written_down_takes_the_usual_one(m, db):
    wo = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.set_usual_rate(BEN["uid"], 80)
    m.log_labour(wo, 2, uid=BEN["uid"])
    db.maintenance_line_rates.delete_many({})
    assert m.work_order(wo)["totals"]["labour"] == 160


# ---- told to other systems ---------------------------------------------------------------------

def test_each_job_given_to_somebody_is_a_webhook_event_of_its_own(m):
    from backend.maintenance import webhook_events

    pump = _pump(m)
    jobs = [m.open_work_order(pump, f"Job {n}")["id"] for n in range(2)]
    m.set_usual_rate(BEN["uid"], 82.5)
    start = len(_types(m))
    m.assign_work_orders(jobs, [{"uid": BEN["uid"]}, {"name": "Acme Pumps"}])
    m.prioritise_work_orders(jobs[:1], "urgent")
    m.log_labour(jobs[0], 2, uid=BEN["uid"])
    m.hand_over(BEN["uid"], {"uid": CAM["uid"]})
    plain = m.open_work_order(pump, "Typed")["id"]
    m.update_work_order(plain, assignee="Priya")

    quiet = Maintenance(m.s, ORG, "")  # as the sender reads the workspace: nobody is asking
    sent = [webhook_events.body(quiet, {"id": ORG, "name": "Northside"}, e)
            for logged in list(m.s.log.since(0))[start:]
            for e in webhook_events.of_logged({"id": f"e{logged['seq']}", "at": "2026-11-11T00:00:00Z", **logged})]
    told = [(b["type"], b["data"]["work_order"]["id"]) for b in sent]
    assert told[:3] == [("work_order.assigned", jobs[0]), ("work_order.assigned", jobs[1]), ("work_order.priority_set", jobs[0])]
    assert sorted(told[3:5]) == sorted(("work_order.assigned", x) for x in jobs)
    assert told[5:] == [("work_order.opened", plain), ("work_order.assigned", plain)]
    assert len({b["id"] for b in sent}) == len(sent)
    assert sent[0]["data"]["work_order"]["assigned_to"] == [
        {"id": BEN["uid"], "name": "Ben Okafor", "lead": True}, {"id": None, "name": "Acme Pumps", "lead": False}]
    assert sent[2]["data"]["work_order"]["priority"] == "urgent"
    assert sent[3]["data"]["work_order"]["assigned_to"][0]["name"] == "Cam Doyle"
    assert sent[6]["data"]["work_order"]["assigned_to"] == [{"id": None, "name": "Priya", "lead": True}]
    assert "82.5" not in str(sent)


# ---- a group as the lead ----------------------------------------------------------------------------

def _group(m, id, name, *people):
    """One of the team's groups, as approvals' settings save it."""
    m._emit("approval_group.saved", {"id": id, "name": name, "people": [{"uid": p["uid"], "name": p["name"]} for p in people],
                                     "before": None, "by": {"uid": ANA["uid"], "name": ANA["name"]}, "on": m.today(),
                                     "at": "2026-11-11T00:00:00+00:00"})
    return {"group_id": id}


def _mine(m):
    work = m.my_work()
    return [w["title"] for key in ("late", "this_week", "later") for w in work[key]]


def test_a_groups_job_is_in_each_ones_work_until_one_takes_it(m, as_):
    pump, fitters = _pump(m), _group(m, "g-fit", "Fitters", BEN, CAM)
    job = m.open_work_order(pump, "Replace the seal")["id"]
    assert m.team()["groups"] == [{"id": "g-fit", "name": "Fitters", "people": ["Ben Okafor", "Cam Doyle"]}]

    m.assign_work_orders([job], [fitters, {"uid": ANA["uid"]}])
    seen = as_(BEN).work_order(job)
    assert seen["assignee"] == "Fitters"
    assert seen["people"] == [{"uid": None, "group_id": "g-fit", "name": "Fitters", "lead": True, "mine": True},
                              {"uid": ANA["uid"], "name": "Ana Ruiz", "lead": False}]
    assert m.work_order(job)["people"][0]["mine"] is False
    assert _mine(as_(BEN)) == _mine(as_(CAM)) == _mine(as_(ANA)) == ["Replace the seal"]
    assert [len(m.work_orders("open", person=p)) for p in ("group:g-fit", "nobody", BEN["uid"], "group:other")] == [1, 0, 0, 0]

    with pytest.raises(Invalid, match="for anyone in Fitters, and you aren't one of them"):
        m.take_work_order(job)
    taken = as_(CAM).take_work_order(job)
    assert _uids(taken) == [CAM["uid"], ANA["uid"]] and taken["assignee"] == "Cam Doyle"
    assert _mine(as_(BEN)) == [] and _mine(as_(CAM)) == ["Replace the seal"]
    with pytest.raises(Invalid, match="Cam Doyle has #1 now"):
        as_(BEN).take_work_order(job)
    before = len(_types(m))
    as_(CAM).take_work_order(job)  # pressed twice
    assert len(_types(m)) == before
    free = m.open_work_order(pump, "Grease it")["id"]
    assert _uids(as_(BEN).take_work_order(free)) == [BEN["uid"]]  # nobody had it
    _same_after_rebuild(m)


def test_a_webhook_names_the_group(m):
    from backend.maintenance import webhook_events

    job = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.assign_work_orders([job], [_group(m, "g-fit", "Fitters", BEN)])
    [told] = webhook_events.of_logged({"id": "e1", "at": "2026-11-11T00:00:00Z", **m.s.log.since(0)[-1]})
    body = webhook_events.body(Maintenance(m.s, ORG, ""), {"id": ORG, "name": "Northside"}, told)
    assert body["data"]["work_order"]["assigned_to"] == [{"id": None, "group_id": "g-fit", "name": "Fitters", "lead": True}]


def test_starting_a_groups_job_takes_it(m, as_):
    pump, fitters = _pump(m), _group(m, "g-fit", "Fitters", BEN, CAM)
    jobs = [m.open_work_order(pump, f"Job {n}")["id"] for n in range(3)]
    m.assign_work_orders(jobs, [fitters, {"uid": BEN["uid"]}])
    assert _uids(as_(BEN).set_work_status(jobs[0], "in_progress")) == [BEN["uid"]]  # helping, and now the lead: once
    assert _uids(as_(CAM).set_work_status(jobs[1], "waiting")) == ["Fitters", BEN["uid"]]
    assert _uids(m.set_work_status(jobs[2], "in_progress")) == ["Fitters", BEN["uid"]]  # she isn't in it
    _same_after_rebuild(m)


def test_a_phone_with_no_signal_that_started_it_takes_it(m, as_):
    from backend.tests.test_maintenance_sync import Device

    job = m.open_work_order(_pump(m), "Replace the seal")["id"]
    m.assign_work_orders([job], [_group(m, "g-fit", "Fitters", BEN, CAM)])
    phone, ben = Device(), as_(BEN)
    [answer] = phone.push(ben, phone.op("work_orders.status", {"work_order_id": job, "status": "in_progress"}))["ops"]
    assert answer["status"] == "applied"
    assert (_uids(m.work_order(job)), m.work_order(job)["status"]) == ([BEN["uid"]], "in_progress")
    _same_after_rebuild(m)


def test_a_tasks_jobs_can_go_to_a_group(m, as_, today):
    pump, fitters = _pump(m), _group(m, "g-fit", "Fitters", BEN)
    task = m.create_task(pump, "Check the seal", 1, "months", last_done="2026-10-20")["id"]
    assert m.set_usual(task, [fitters])["people"][0]["name"] == "Fitters"
    m.generate(30)
    assert _mine(as_(BEN)) == ["Check the seal"] and _mine(m) == []
    [job] = m.work_orders("open")
    m.update_work_order(job["id"], assignee="Fitters", title="Check it")  # a form that sends the name back
    assert m.work_order(job["id"])["people"][0]["group_id"] == "g-fit"
    m.update_work_order(job["id"], assignee="Priya")
    assert _uids(m.work_order(job["id"])) == ["Priya"]


def test_what_a_group_refuses(m, db):
    pump, fitters = _pump(m), _group(m, "g-fit", "Fitters", BEN)
    job = m.open_work_order(pump, "Job")["id"]
    for given, why in (([{"uid": ANA["uid"]}, fitters], "only be the lead"), ([{"group_id": "g-none"}], "no group like that"),
                       ([{"group_id": 7}], "no group like that")):
        with pytest.raises(Invalid, match=why):
            m.assign_work_orders([job], given)
    assert m.work_order(job)["people"] == []


def test_a_group_thats_gone_says_so_and_its_jobs_go_to_somebody_else(m, as_, db):
    pump, fitters, riggers = _pump(m), _group(m, "g-fit", "Fitters", BEN), _group(m, "g-rig", "Riggers", CAM)
    jobs = [m.open_work_order(pump, f"Job {n}")["id"] for n in range(2)]
    m.assign_work_orders(jobs[:1], [fitters])
    m.assign_work_orders(jobs[1:], [riggers, {"uid": BEN["uid"]}])
    m._emit("approval_group.removed", {"id": "g-rig", "before": None, "by": {"uid": ANA["uid"], "name": "Ana Ruiz"},
                                       "on": m.today(), "at": "2026-11-11T00:00:00+00:00"})
    _leaves(db, BEN)  # so nobody is in Fitters
    m = as_(ANA)
    assert m.team()["groups"] == []
    assert m.work_order(jobs[0])["people"] == [{"uid": None, "group_id": "g-fit", "name": "Fitters", "lead": True,
                                                "mine": False, "left": True}]
    assert [(x["uid"], x["group"], x["work_orders"]) for x in m.people_who_left()] == [
        (BEN["uid"], False, 1), ("group:g-fit", True, 1), ("group:g-rig", True, 1)]
    assert m.hand_over("group:g-fit", {"uid": CAM["uid"]})["work_orders"] == 1
    assert _uids(m.work_order(jobs[0])) == [CAM["uid"]]
    # A group only leads: where the leaver was helping, they're taken off.
    crew = _group(m, "g-crew", "Crew", ANA)
    assert m.hand_over(BEN["uid"], crew)["work_orders"] == 1
    assert m.hand_over("group:g-rig", crew)["work_orders"] == 1
    assert _uids(m.work_order(jobs[1])) == ["Crew"] and m.people_who_left() == []
    _same_after_rebuild(m)


def test_a_group_doesnt_tie_its_jobs_together_when_ones_history_is_erased(m):
    from backend.maintenance import purge

    fitters = _group(m, "g-fit", "Fitters", BEN)
    pumps = [m.create_position(f"Pump {n}")["id"] for n in range(2)]
    jobs = [m.open_work_order(p, "Replace the seal")["id"] for p in pumps]
    m.assign_work_orders(jobs, [fitters])
    m.set_usual(m.create_task(pumps[0], "Check it", 1, "months")["id"], [fitters])
    gone = purge.closure(m.s, ORG, [pumps[0]])
    assert jobs[0] in gone and not {pumps[1], jobs[1], "g-fit"} & gone
    assert purge.plan(m.s, ORG, gone)["mixed"] == []


# ---- nothing changes where none of it is used ------------------------------------------------------

def test_a_workspace_that_uses_none_of_it_is_as_it_was(m):
    pump = _pump(m)
    task = m.create_task(pump, "Check the seal", 1, "months", last_done="2026-10-20")["id"]
    m.create_package("Monthly service", position_id=pump, every=1, unit="months", anchor="2026-11-20",
                     tasks=[{"task_id": task}])
    m.generate(30)
    [wo] = m.work_orders("open")
    m.update_work_order(wo["id"], assignee="Priya", planned_for="2026-11-19")
    m.log_labour(wo["id"], 2, "Priya", 60)
    seen = m.work_order(wo["id"])
    new = {"work_order.assigned", "work_order.priority_set", "work_order.labour_by", "task.usual_set", "package.usual_set"}
    assert not new & set(_types(m))
    assert seen["assignee"] == "Priya"
    assert set(seen["labour"][0]) == {"id", "hours", "who", "rate", "on", "note"}
    assert seen["totals"] == {"hours": 2, "labour": 120, "parts": 0, "other": 0, "total": 120}
    node = m.s.node(ORG, wo["id"])
    assert not {"people", "priority"} & set(node)
    assert not {"usual_people", "priority"} & set(m.s.node(ORG, task))
