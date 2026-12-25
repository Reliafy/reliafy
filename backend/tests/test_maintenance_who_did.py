"""Who did what on a job (Dec 2026, who_did.py): who closed it, ticked each line, wrote each note and moved it along,
on its page, its printed sheet and in the full export, for a job from before the events said so too."""

import uuid

import pytest

from backend.maintenance import export_all, sync, who_did
from backend.maintenance.people import People
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore, MongoEventLog
from backend.services import time_zones
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _leaves, _same_after_rebuild, as_, db, m, today,
)

DAY = "2026-11-11"


@pytest.fixture(params=["signed", "from before"])
def era(request, monkeypatch):
    """The same work with who did it in the events, and as the log had it before: the account beside each, and no
    more."""
    if request.param == "from before":
        monkeypatch.setattr(who_did, "SIGNED", frozenset())
    return request.param


def _worked(as_) -> str:
    """A job Ana raised, Ben started, ticked and closed, and Cam wrote a note on."""
    ana, ben, cam = as_(ANA), as_(BEN), as_(CAM)
    pump = ana.create_position("Feed pump")["id"]
    task = ana.create_task(pump, "Service it", 6, "months", start=DAY, checklist=[
        "Isolate it", {"text": "Vibration", "kind": "number", "unit": "mm/s"}, "Grease it"])["id"]
    job = ana.open_work_order(None, None, task_id=task, notes="Drip under the pump.")["id"]
    ben.set_work_status(job, "in_progress", note="On my way")
    ben.check_item(job, 0)
    cam.check_item(job, 1, value=3.1)
    cam.update_work_order(job, append_note="Seal looks worn.")
    ben.close_work_order(job, [{"kind": "repair"}], notes="Done.")
    return job


def _names(wo: dict) -> dict:
    return {"closed": wo["closed_by_name"], "ticks": [c.get("done_by_name") for c in wo["checklist"]],
            "answer": wo["checklist"][1]["answer"].get("by_name"), "notes": [n["by_name"] for n in wo["note_lines"]],
            "moved": [x.get("by_name") for x in wo["status_history"]][-1]}


SAID = {"closed": "Ben Okafor", "ticks": ["Ben Okafor", None, None], "answer": "Cam Doyle",
        "notes": ["Ana Ruiz", "Cam Doyle"], "moved": "Ben Okafor"}


def test_a_jobs_page_says_who_did_each_thing(as_, era):  # noqa: F811 - the fixture
    job = _worked(as_)
    wo = as_(ANA).work_order(job)
    assert _names(wo) == SAID
    assert wo["checklist"][0]["done_on"] == DAY and wo["note_lines"][1] == {
        "text": "Seal looks worn.", "on": DAY, "by_name": "Cam Doyle"}
    # An account's id never leaves with them, and the graph is only what the events say.
    assert "u-ben" not in str({k: wo[k] for k in ("checklist", "note_history", "status_history", "corrections")})
    node = as_(ANA).s.node(ORG, job)
    assert node.get("closed_by") == ("u-ben" if era == "signed" else None)
    _same_after_rebuild(as_(ANA))


def test_somebody_who_has_left_still_has_a_name(as_, db, era):  # noqa: F811 - the fixtures
    job = _worked(as_)
    db.teams.update_one({"_id": "t-as", "members.uid": "u-cam"}, {"$set": {"members.$.name": "Cam Doyle-Fox"}})
    assert as_(ANA).work_order(job)["note_lines"][1]["by_name"] == "Cam Doyle-Fox"  # by the name she has now
    _leaves(db, BEN)
    if era == "signed":  # the name he had is in the log
        assert as_(ANA).work_order(job)["closed_by_name"] == "Ben Okafor"
        return
    assert as_(ANA).work_order(job)["closed_by_name"] == "Someone who has left"
    db.users.insert_one({"_id": "u-ben", "name": "Ben Okafor", "email": "ben@example.org"})
    assert as_(ANA).work_order(job)["closed_by_name"] == "Ben Okafor"


def test_on_your_own_it_is_you(today, db):  # noqa: F811 - the fixtures
    me = {"uid": "me", "name": "Robin Vale", "email": "r@example.org"}
    m = Maintenance(GraphStore(":memory:", PROJECTORS), "me", "me")
    m.people = People(db, "me", me)
    job = m.open_work_order(m.create_position("Pump")["id"], "Leaking")["id"]
    assert m.close_work_order(job, [])["closed_by_name"] == "Robin Vale"
    m.people = People(db, "me", {"uid": "me"})  # an account with no name says nothing, not that it has left
    m._memo.clear()
    assert m.work_order(job)["closed_by_name"] == "Robin Vale"
    # Nobody to ask (a script): nothing is made up.
    bare = Maintenance(GraphStore(":memory:", PROJECTORS), "u", "tester")
    job = bare.open_work_order(bare.create_position("Pump")["id"], "Leaking")["id"]
    assert bare.close_work_order(job, [])["closed_by_name"] == ""


def test_the_daily_runs_own_changes_are_reliafys(m, db):  # noqa: F811 - the fixtures
    run = Maintenance(m.s, ORG, "scheduler", limited=False)
    job = m.open_work_order(m.create_position("Pump")["id"], "Leaking")["id"]
    run.cancel_work_order(job, "Its day went")
    assert m.work_order(job)["closed_by_name"] == "Reliafy"


def test_an_old_tick_that_may_have_moved_names_nobody(as_, monkeypatch):  # noqa: F811 - the fixture
    """Before the events said who, a tick was a place in the list. Once a line has come off, the place may be another's."""
    monkeypatch.setattr(who_did, "SIGNED", frozenset())
    ana, ben = as_(ANA), as_(BEN)
    pump = ana.create_position("Pump")["id"]
    a, b = (ana.create_task(pump, n, 1, "months", start=DAY, checklist=steps)["id"]
            for n, steps in (("Clean", []), ("Grease", ["Wipe the nipple"])))
    ana.create_package("Monthly", position_id=pump, every=1, unit="months", anchor=DAY, tasks=[a, b])
    [made] = ana.generate_work_orders(horizon_days=5)
    step = next(i for i, c in enumerate(ana.work_order(made["id"])["checklist"]) if c.get("step"))
    ben.check_item(made["id"], step)
    assert ana.work_order(made["id"])["checklist"][step]["done_by_name"] == "Ben Okafor"
    ben.mark_line(made["id"], b, "done")
    ben.close_work_order(made["id"], [], not_done=[{"task_id": a, "reason": "No time"}])
    lines = {c["text"]: (c.get("mark") or c).get("by_name", c.get("done_by_name"))
             for c in as_(ANA).work_order(made["id"])["checklist"] if c.get("done")}
    assert lines == {"Grease": "Ben Okafor", "Wipe the nipple": None}  # a task's line is known by its task


def test_a_packages_lines_say_who_answered_them(as_, era):  # noqa: F811 - the fixture
    ana, ben, cam = as_(ANA), as_(BEN), as_(CAM)
    pump = ana.create_position("Pump")["id"]
    tasks = [ana.create_task(pump, n, 1, "months", start=DAY)["id"] for n in ("Grease", "Clean", "Look")]
    ana.create_package("Monthly", position_id=pump, every=1, unit="months", anchor=DAY, tasks=tasks)
    [made] = ana.generate_work_orders(horizon_days=5)
    ben.mark_line(made["id"], tasks[0], "done")
    cam.mark_line(made["id"], tasks[1], "problem", finding={"kind": "other", "notes": "Cracked"})
    cam.mark_line(made["id"], tasks[2], "not_done", reason="No light")
    said = {x["name"]: (x["by_name"], x["on"]) for x in ana.work_order(made["id"])["lines"]}
    assert said == {"Grease": ("Ben Okafor", DAY), "Clean": ("Cam Doyle", DAY), "Look": ("Cam Doyle", DAY)}


def test_a_change_from_a_phone_keeps_who_made_it(as_, era):  # noqa: F811 - the fixture
    ana, ben = as_(ANA), as_(BEN)
    job = ana.open_work_order(ana.create_position("Pump")["id"], "Leaking")["id"]
    now = time_zones.now().isoformat()
    [out] = sync.push(ben, {"device_id": "phone-1", "device_tz": "UTC", "ops": [{
        "op_id": str(uuid.uuid4()), "device_seq": 1, "command": "work_orders.update", "expects": {}, "depends_on": [],
        "args": {"work_order_id": job, "append_note": "From site"}, "device_time": now, "clock_offset_ms": 0}]})["ops"]
    assert out["status"] == "applied", out
    assert ana.work_order(job)["note_lines"][-1]["by_name"] == "Ben Okafor"


def test_the_sheet_and_the_export_say_the_same(as_, era, db):  # noqa: F811 - the fixtures
    job = _worked(as_)
    ana = as_(ANA)
    [sheet] = ana.job_sheets([job])["sheets"]
    assert (sheet["closed_by_name"], sheet["checklist"][0]["done_by_name"]) == ("Ben Okafor", "Ben Okafor")
    assert [n["by_name"] for n in sheet["note_lines"]] == ["Ana Ruiz", "Cam Doyle"]
    tables = {t.name: list(t.rows(export_all.Reader(ana))) for t in export_all.TABLES if t.name.startswith("Work order")}
    assert tables["Work orders"][0]["closed_by_name"] == "Ben Okafor"
    assert [(r["text"], r["by_name"]) for r in tables["Work order notes"]] == [
        ("Drip under the pump.", "Ana Ruiz"), ("Seal looks worn.", "Cam Doyle")]
    assert [(r["status"], r["by_name"]) for r in tables["Work order statuses"]] == [
        ("open", "Ana Ruiz"), ("in_progress", "Ben Okafor")]


def test_the_log_is_asked_for_an_older_job_wherever_it_is_kept(today, db):  # noqa: F811 - the fixtures
    """The events about a job, from the log in MongoDB as from the one in SQLite: its own, and those inside a phone's
    change or a draft that was issued; never another's."""
    for log in (GraphStore(":memory:", PROJECTORS).log, MongoEventLog(db)):
        def add(n, type, payload):
            log.append({"id": f"e{n}", "org": ORG, "type": type, "at": "2026-11-11T09:00:00+00:00", "actor": "u-ben",
                        "payload": payload})
        add(1, "work_order.opened", {"id": "j1"})
        add(2, "work_order.opened", {"id": "j2"})
        add(3, "reading.added", {"id": "r", "work_order_id": "j1"})
        add(4, "op.applied", {"op_id": "o", "events": [{"type": "work_order.check",
                                                        "payload": {"id": "j1", "index": 0, "done": True}}]})
        assert [e["seq"] for e in log.about(ORG, ["j1"])] == [4, 3, 1]
        assert log.about(ORG, []) == [] and log.about("team:other", ["j1"]) == []
