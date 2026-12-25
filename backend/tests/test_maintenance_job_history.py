"""A job's history (Dec 2026, job_history.py): what happened, when and who, in plain words, newest first."""

import pytest

from backend.maintenance import who_did
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_maintenance_assigned import (  # noqa: F401 - fixtures
    ANA, BEN, CAM, ORG, _same_after_rebuild, as_, db, m, today,
)

DAY = "2026-11-11"


def _told(m, job) -> list[tuple]:
    """(who, what, the lines under it), the first thing first."""
    rows = m.job_history(job)["rows"]
    assert [r["at"] for r in rows] == sorted((r["at"] for r in rows), reverse=True)
    return [(r["by_name"], r["text"], r["more"]) for r in reversed(rows)]


@pytest.mark.parametrize("era", ["signed", "from before"])
def test_a_job_from_start_to_finish(as_, monkeypatch, era):  # noqa: F811 - the fixture
    """The words, once each. A close is one row, with what was done, its readings and its parts under it. A job from
    before the events said who reads the same: the log always had it."""
    if era == "from before":
        monkeypatch.setattr(who_did, "SIGNED", frozenset())
    ana, ben, cam = as_(ANA), as_(BEN), as_(CAM)
    pump = ana.create_position("Feed pump")["id"]
    ana.fit(pump, new_item={"name": "Pump A"}, on="2025-01-10")
    hours = ana.add_point(pump, "Run hours", kind="counter", unit="hours")["id"]
    store = ana.create_location("Store")["id"]
    seal = ana.create_part("S-1", "Seal")["id"]
    ana.adjust_stock(seal, store, 5, "bought")
    task = ana.create_task(pump, "Reseal it", 1, "years", checklist=["Isolate it"])["id"]
    job = ana.open_work_order(None, None, task_id=task, due="2026-11-20", notes="Drip")["id"]
    ana.update_work_order(job, due="2026-11-15")
    ben.set_work_status(job, "in_progress", note="On my way")
    ben.check_item(job, 0)
    cam.update_work_order(job, append_note="Seal looks worn")
    ben.log_labour(job, 2, "Ben")
    ben.close_work_order(job, [{"kind": "repair", "failure_mode_text": "Seal worn", "part_id": seal, "quantity": 1,
                                "from_location_id": store}], notes="Dry now", readings=[{"point_id": hours, "value": 900}])
    assert _told(ana, job) == [
        ("Ana Ruiz", "Raised, due 20 Nov 2026", ["Drip"]),
        ("Ana Ruiz", "Due date set to 15 Nov 2026", []),
        ("Ben Okafor", "Started", ["On my way"]),
        ("Ben Okafor", "Ticked: Isolate it", []),
        ("Cam Doyle", "Note added", ["Seal looks worn"]),
        ("Ben Okafor", "Recorded: 2 hours by Ben", []),
        ("Ben Okafor", "Closed, done 11 Nov 2026", [
            "Repaired Pump A: Seal worn", "Run hours: 900 hours", "Recorded: 1 × Seal", "Dry now"])]
    _same_after_rebuild(ana)


def test_a_close_put_right_is_one_row_and_the_first_stays(as_, today):  # noqa: F811 - the fixtures
    ana, ben = as_(ANA), as_(BEN)
    pump = ana.create_position("Feed pump")["id"]
    ana.fit(pump, new_item={"name": "Pump A"}, on="2025-01-10")
    job = ana.open_work_order(pump, "Leaking")["id"]
    ben.close_work_order(job, [{"kind": "replace", "reason": "failure", "new_item": {"name": "Pump B"}}], on="2026-11-10")
    today.set("2026-11-13")
    ana.correct_close(job, "Ben only cleaned it", actions=[{"kind": "repair"}], on="2026-11-09")
    ana.correct_close(job, "Said how", notes="Cleaned and refitted")
    ana.reopen_work_order(job, "It was the other pump")
    assert _told(ana, job)[1:] == [
        ("Ben Okafor", "Closed, done 10 Nov 2026", ["Replaced Pump A with Pump B"]),
        ("Ana Ruiz", "Close corrected: it was repaired, not replaced; it was done on 9 Nov 2026, not 10 Nov 2026",
         ["Why: Ben only cleaned it", "Repaired Pump A"]),
        ("Ana Ruiz", "Close corrected: the closing notes were put right", ["Why: Said how", "Cleaned and refitted"]),
        ("Ana Ruiz", "Opened again", ["Why: It was the other pump"])]


def test_what_is_put_in_for_another_day_says_which(as_):  # noqa: F811 - the fixture
    ana = as_(ANA)
    job = ana.open_work_order(ana.create_position("Pump")["id"], "Leaking")["id"]
    ana.log_labour(job, 1, "Ana", on="2026-11-09")
    [row] = [r for r in ana.job_history(job)["rows"] if r["text"].startswith("Recorded")]
    assert (row["on"], row["text"]) == ("2026-11-09", "Recorded: 1 hour by Ana")


def test_a_packages_lines_and_links_between_jobs(as_):  # noqa: F811 - the fixture
    ana, ben = as_(ANA), as_(BEN)
    pump = ana.create_position("Pump")["id"]
    a, b = (ana.create_task(pump, n, 1, "months", start=DAY)["id"] for n in ("Grease", "Clean"))
    ana.create_package("Monthly", position_id=pump, every=1, unit="months", anchor=DAY, tasks=[a, b])
    [visit] = ana.generate_work_orders(horizon_days=5)
    other = ana.open_work_order(pump, "Leaking")
    ben.mark_line(visit["id"], a, "done")
    ben.mark_line(visit["id"], b, "not_done", reason="No light")
    ana.link_jobs(visit["id"], other["id"], "waits_for")
    told = _told(ana, visit["id"])
    assert told[0][1] == "Raised for the visit on 11 Nov 2026"
    assert ("Ben Okafor", "Done: Grease", []) in told and ("Ben Okafor", "Not done: Clean", ["No light"]) in told
    assert told[-1] == ("Ana Ruiz", f"Linked: waits for #{other['number']}", [])
    assert _told(ana, other["id"])[-1] == ("Ana Ruiz", f"Linked: is waited for by #{visit['number']}", [])


def test_an_imported_or_cancelled_job_has_one_too(as_):  # noqa: F811 - the fixture
    ana = as_(ANA)
    job = ana.open_work_order(ana.create_position("Pump")["id"], "Leaking")["id"]
    ana.cancel_work_order(job, "Raised twice")
    assert _told(ana, job) == [("Ana Ruiz", "Raised", []), ("Ana Ruiz", "Cancelled", ["Raised twice"])]


def test_every_event_of_a_job_is_told_or_left_out_on_purpose():
    """A new event on a job is either told, or in this list of what nobody would call something that happened."""
    from backend.maintenance.job_history import _Telling

    left_out = {"work_order.moved", "work_order.needs_copied", "work_order.part_issued", "work_order.part_planned",
                "work_order.store_set", "work_order.visit_set"}
    told = {t for t in PROJECTORS if hasattr(_Telling, "_" + t.replace(".", "_"))}
    assert {t for t in PROJECTORS if t.startswith("work_order.")} - told == left_out


def test_a_job_that_isnt_there():
    from backend.maintenance.core.errors import NotFound

    with pytest.raises(NotFound):
        Maintenance(GraphStore(":memory:", PROJECTORS), "u", "t").job_history("nope")


def test_what_another_jobs_close_did_to_it_is_a_row(m, today):  # noqa: F811 - the fixtures
    """Closing one job can cancel another, take a line off it, or raise the next. None of it is part of the other
    job's own close, so it's told on that job as what happened to it."""
    pump = m.create_position("Feed pump")["id"]
    m.fit(pump, new_item={"name": "Pump A"}, on="2026-01-01")
    greasing = m.create_task(pump, "Grease", 6, "months", last_done="2026-05-11")["id"]
    m.set_task_on_replace(greasing, "restart")
    planned = m.open_work_order(None, None, task_id=greasing, due=DAY)
    broken = m.open_work_order(pump, "Seized")
    m.close_work_order(broken["id"], [{"kind": "replace", "reason": "failure", "new_item": {"name": "Pump B"}}],
                       restarts={"cancel": [{"work_order_id": planned["id"]}]})
    assert m.work_order(planned["id"])["status"] == "cancelled"
    assert [text for _, text, _ in _told(m, planned["id"])] == ["Raised, due 11 Nov 2026", "Cancelled"]
    assert [text for _, text, _ in _told(m, broken["id"])] == ["Raised", "Closed, done 11 Nov 2026"]
