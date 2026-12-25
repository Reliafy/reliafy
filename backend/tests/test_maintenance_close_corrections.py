"""Putting a wrong close right (Dec 2026, close_corrections.py): the day, what was done, the closing notes, or a job
closed by mistake opened again. Whatever hung on the close follows, or it's refused with what stands in the way.

The worked example: Pump A went in on 10 Jan 2025. Job #1 was closed on 20 Dec 2026 as replaced, failed, with a new
Pump B. It had been repaired on 18 Dec.
"""

import threading

import pytest

from backend.maintenance import close_events
from backend.maintenance.core.errors import Invalid
from backend.maintenance.long_work import TRIES
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.test_restart_links import (  # noqa: F401 - fixtures
    _due, _engine, _events, _same_after_rebuild, _view, m, today,
)


@pytest.fixture(params=["as they are now", "from before"])
def era(request, monkeypatch):
    """Closes that say which events are their own, and closes from before they did."""
    if request.param == "from before":
        import contextlib

        monkeypatch.setattr(close_events.CloseEventOps, "_as_one_close", lambda self: contextlib.nullcontext())
    return request.param


def _pump(m, cls="Pump"):
    pump = m.create_position("Feed pump", position_class=cls)["id"]
    m.fit(pump, new_item={"name": "Pump A"}, on="2025-01-10")
    return pump


def _job(m, pump, title="Leaking", **kw):
    return m.open_work_order(pump, title, type="corrective", **kw)["id"]


NEW = {"kind": "replace", "reason": "failure", "failure_mode_text": "Seal worn", "new_item": {"name": "Pump B"}}


def _fitted(m, pump):
    m._memo.clear()
    f = m.position(pump)["fitted"]
    return f and (f["item"]["name"], f["from"])


def _lives(m, pump):
    return [(r["item"]["name"] if isinstance(r.get("item"), dict) else r.get("item"), r["from"], r.get("to"), r["c"])
            for r in m.life_data(pump)]


def _taken(m, point):
    """A counter's readings that count."""
    m._memo.clear()
    return sorted((r["on"], r["value"]) for r in m.s.inn(m.org, point, "OF") if not r.get("voided"))


def _pause(m):
    """An hour goes by: a close from before ``close_id`` is told apart by when it was written."""
    m.s.log._conn.execute("UPDATE events SET at = strftime('%Y-%m-%dT%H:%M:%S+00:00', at, '-1 hour')")


# ---- what was done ---------------------------------------------------------------------------

def test_repaired_not_replaced(m, today, era):  # noqa: F811 - the fixtures
    """The new pump never went in: the old one's life goes on, and the failure that ended it is no longer counted."""
    pump = _pump(m)
    job = _job(m, pump, notes="Drip")
    _pause(m)
    m.close_work_order(job, [NEW], on="2026-12-20", notes="All done")
    assert _fitted(m, pump) == ("Pump B", "2026-12-20")
    assert [r["c"] for r in m.life_data(pump)] == [0, 1]
    out = m.correct_close(job, "The wrong box was ticked", on="2026-12-18",
                          actions=[{"kind": "repair", "failure_mode_text": "Seal worn"}])
    assert (out["status"], out["closed"], out["close_notes"]) == ("closed", "2026-12-18", "All done")
    assert [(a["kind"], a["failure_mode"]["text"]) for a in out["actions"]] == [("repair", "Seal worn")]
    assert out["corrected"]["words"] == ["it was repaired, not replaced", "it was done on 18 Dec 2026, not 20 Dec 2026"]
    assert _fitted(m, pump) == ("Pump A", "2025-01-10")
    assert [(r["from"], r["c"]) for r in m.life_data(pump)] == [("2025-01-10", 1)]  # still running
    # Pump B was only ever a slip of the form: it's retired, and says why.
    [b] = [i for i in m.s.nodes(m.org, "Item") if i["name"] == "Pump B"]
    assert b["retired"] and b["retired_reason"] == "Recorded by mistake: The wrong box was ticked"
    assert [x["name"] for x in out["corrected"]["items_retired"]] == ["Pump B"]
    # One thing done counts, and the failure mode named in words is the same one.
    assert len(m.s.nodes(m.org, "Action")) == 1 and len(m.s.nodes(m.org, "FailureMode")) == 1
    [was] = out["corrections"]
    assert (was["how"], was["reason"], was["on"]) == ("corrected", "The wrong box was ticked", "2026-12-23")
    assert was["was"]["did"] == ["Replaced Pump A with Pump B: Seal worn"] and was["was"]["on"] == "2026-12-20"
    _same_after_rebuild(m)


def test_replaced_not_repaired(m, era):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    _pause(m)
    m.close_work_order(job, [{"kind": "repair", "failure_mode_text": "Seal worn", "notes": "Repacked"}], on="2026-12-20")
    out = m.correct_close(job, "It was a new pump", actions=[NEW])
    assert out["corrected"]["words"] == ["it was replaced, not repaired"]
    assert _fitted(m, pump) == ("Pump B", "2026-12-20")
    assert [(r["from"], r.get("to"), r["c"]) for r in m.life_data(pump)] == [
        ("2025-01-10", "2026-12-20", 0), ("2026-12-20", None, 1)]
    _same_after_rebuild(m)


def test_only_what_was_wrong_is_given_and_the_rest_stays(m, era):  # noqa: F811 - the fixtures
    """The day alone: the pump that went in is the same one, and its life starts on the right day."""
    pump = _pump(m)
    job = _job(m, pump)
    _pause(m)
    m.close_work_order(job, [NEW], on="2026-12-20", notes="Done")
    [b] = [i["id"] for i in m.s.nodes(m.org, "Item") if i["name"] == "Pump B"]
    out = m.correct_close(job, "Wrong day", on="2026-12-11")
    assert (out["closed"], out["fitted"]["item"]["id"], out["close_notes"]) == ("2026-12-11", b, "Done")
    assert _fitted(m, pump) == ("Pump B", "2026-12-11")
    assert [(r["from"], r.get("to"), r["c"]) for r in m.life_data(pump)] == [
        ("2025-01-10", "2026-12-11", 0), ("2026-12-11", None, 1)]
    assert out["corrected"]["items_retired"] == [] and not m.s.node(m.org, b).get("retired")
    _same_after_rebuild(m)


def test_what_failed_said_since_goes_with_it(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [{"kind": "repair"}], on="2026-12-20")
    m.say_what_failed(job, failure_mode_text="Bearing worn")
    out = m.correct_close(job, "Wrong day", on="2026-12-19")
    assert [a["failure_mode"]["text"] for a in out["actions"]] == ["Bearing worn"]
    _same_after_rebuild(m)


def test_put_right_twice_keeps_every_version_and_who_closed_it_first(m):  # noqa: F811 - the fixture
    pump = _pump(m)
    job = _job(m, pump)
    m.signed_in_as = "Sam Lee"
    m.close_work_order(job, [NEW], on="2026-12-20")
    alex = Maintenance(m.s, m.org, "alex")
    alex.signed_in_as = "Alex Reed"
    alex.correct_close(job, "It was only repaired", actions=[{"kind": "repair"}])
    out = alex.correct_close(job, "And the day before", on="2026-12-19")
    assert out["closed_by_name"] == "Sam Lee"
    assert [(c["by_name"], c["words"], c["was"]["by_name"]) for c in out["corrections"]] == [
        ("Alex Reed", ["it was repaired, not replaced"], "Sam Lee"),
        ("Alex Reed", ["it was done on 19 Dec 2026, not 20 Dec 2026"], "Sam Lee")]
    assert out["corrections"][1]["was"]["did"] == ["Repaired Pump A"]
    _same_after_rebuild(m)


# ---- what follows ----------------------------------------------------------------------------

def test_due_dates_follow_the_day_and_a_job_raised_from_the_wrong_one_is_raised_again(m, today, era):  # noqa: F811
    """Every month, done 20 Dec: next due 20 Jan. It was done on the 1st: next due 1 Jan."""
    pump = _pump(m)
    task = m.create_task(pump, "Grease it", 1, "months", last_done="2026-11-15")["id"]
    job = m.open_work_order(None, None, task_id=task)["id"]
    _pause(m)
    m.close_work_order(job, [{"kind": "other"}], on="2026-12-20")
    [raised] = m.generate_work_orders(horizon_days=40)
    assert (_due(m, task), raised["due"]) == ("2027-01-20", "2027-01-20")
    out = m.correct_close(job, "Wrong day", on="2026-12-01")
    assert _due(m, task) == "2027-01-01"
    assert [x["id"] for x in out["corrected"]["cancelled"]] == [raised["id"]] and out["corrected"]["left"] == []
    assert m.work_order(raised["id"])["cancel_reason"] == "Raised from a date that was put right on job #1"
    [again] = m.generate_work_orders(horizon_days=40)
    assert again["due"] == "2027-01-01"
    _same_after_rebuild(m)


def test_a_job_raised_since_that_is_still_right_or_begun_is_left(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    task = m.create_task(pump, "Grease it", 1, "months", last_done="2026-11-15")["id"]
    job = m.open_work_order(None, None, task_id=task)["id"]
    m.close_work_order(job, [{"kind": "other"}], on="2026-12-20")
    [raised] = m.generate_work_orders(horizon_days=40)
    # What was done changes no date, so the next job stays.
    out = m.correct_close(job, "It was inspected", actions=[{"kind": "inspect", "finding": "ok"}])
    assert (out["corrected"]["cancelled"], out["corrected"]["left"]) == ([], [])
    m.set_work_status(raised["id"], "in_progress")
    out = m.correct_close(job, "Wrong day", on="2026-12-01")
    assert [x["number"] for x in out["corrected"]["left"]] == [2] and out["corrected"]["cancelled"] == []
    assert m.work_order(raised["id"])["status"] == "in_progress"
    _same_after_rebuild(m)


def test_readings_taken_at_the_close_and_tasks_by_use_follow(m, today, era):  # noqa: F811 - the fixtures
    """Every 500 h, done at 1,000 h: next at 1,500 h. The reading was mistyped: it was 900 h, so next at 1,400 h."""
    pump = _pump(m)
    hours = m.add_point(pump, "Run hours", kind="counter", unit="hours")["id"]
    m.record_reading(hours, 400, on="2026-10-01")
    service = m.create_task(pump, "Service", 500, "hours")["id"]
    job = m.open_work_order(None, None, task_id=service)["id"]
    _pause(m)
    m.close_work_order(job, [{"kind": "other"}], on="2026-12-20", readings=[{"point_id": hours, "value": 1000}])
    assert _view(m, service)["last_done_reading"] == 1000
    out = m.correct_close(job, "Misread the meter", readings=[{"point_id": hours, "value": 900}])
    assert out["corrected"]["words"] == ["details of what was done were put right"]
    assert _view(m, service)["last_done_reading"] == 900
    assert _taken(m, hours) == [("2026-10-01", 400), ("2026-12-20", 900)]
    # A reading that came later rests on nothing here: it stays, and doesn't stand in the way.
    _pause(m)
    m.record_reading(hours, 950, on="2026-12-22")
    m.correct_close(job, "Wrong day", on="2026-12-19")
    assert _taken(m, hours) == [("2026-10-01", 400), ("2026-12-19", 900), ("2026-12-22", 950)]
    _same_after_rebuild(m)


def test_parts_go_back_to_the_store_they_came_from(m, today, era):  # noqa: F811 - the fixtures
    """Five seals, one used: four. It wasn't used after all: five. Counted since: what was counted stands."""
    pump = _pump(m)
    store = m.create_location("Store")["id"]
    seal = m.create_part("S-1", "Seal", unit_cost=10)["id"]
    m.adjust_stock(seal, store, 5, "bought")

    def left():
        m._memo.clear()
        return m.part(seal)["on_hand"]

    used = {"kind": "repair", "part_id": seal, "quantity": 1, "from_location_id": store}
    job = _job(m, pump)
    _pause(m)
    m.close_work_order(job, [used], on="2026-12-20")
    assert (left(), m.work_order(job)["totals"]["parts"]) == (4, 10)
    out = m.correct_close(job, "No seal was used", actions=[{"kind": "repair"}])
    assert (left(), out["totals"]["parts"], out["parts"]) == (5, 0, [])
    _same_after_rebuild(m)

    second = _job(m, pump)
    _pause(m)
    m.close_work_order(second, [used], on="2026-12-20")
    today.set("2026-12-24")
    m.count_stock(seal, store, 4)
    m.correct_close(second, "No seal was used", actions=[{"kind": "repair"}])
    assert left() == 4  # somebody counted four, whatever this job said
    _same_after_rebuild(m)


def test_what_it_restarted_follows(m, today, era):  # noqa: F811 - the fixtures
    """An overhaul restarts an inspection every 6 months: done 1 Apr, due 1 Oct. It was done on 15 Mar: due 15 Sep."""
    x = _engine(m)
    m.set_restart_links(x["overhaul"], [{"kind": "task", "id": x["inspect"]}])
    today.set("2027-04-01")
    job = m.open_work_order(None, None, task_id=x["overhaul"], type="preventive")["id"]
    _pause(m)
    m.close_work_order(job, [{"kind": "repair"}])
    assert _due(m, x["inspect"]) == "2027-10-01"
    m.correct_close(job, "It was two weeks before", on="2027-03-15")
    assert _due(m, x["inspect"]) == "2027-09-15" and _view(m, x["overhaul"])["last_done"] == "2027-03-15"
    m.reopen_work_order(job, "It was another engine")
    assert _due(m, x["inspect"]) == "2027-06-23" and _view(m, x["overhaul"])["last_done"] == "2022-04-01"
    _same_after_rebuild(m)


def test_a_packages_visit_follows(m, today, era):  # noqa: F811 - the fixtures
    """Every month from the last visit, held 23 Dec: next 23 Jan. It was held on the 10th: next 10 Jan. Its line not
    done stays not done."""
    pump = _pump(m)
    a, b = (m.create_task(pump, n, 1, "months", last_done="2026-11-23")["id"] for n in ("Grease", "Clean"))
    package = m.create_package("Monthly", position_id=pump, every=1, unit="months", timing="from_last_visit",
                               anchor="2026-12-23", tasks=[a, b])["id"]
    [visit] = m.generate_work_orders(horizon_days=5)
    m.mark_line(visit["id"], a, "done")
    m.mark_line(visit["id"], b, "not_done", reason="No access")
    before = m.s.node(m.org, package)
    _pause(m)
    m.close_work_order(visit["id"], [], on="2026-12-23")
    assert m.package(package)["next_visit"] == "2027-01-23"
    out = m.correct_close(visit["id"], "Held earlier", on="2026-12-10")
    m._memo.clear()
    assert m.package(package)["next_visit"] == "2027-01-10"
    assert (_view(m, a)["last_done"], _view(m, b)["last_done"]) == ("2026-12-10", "2026-11-23")
    assert [(x["name"], x["state"]) for x in out["lines"]] == [("Grease", "done"), ("Clean", "not_done")]
    m.reopen_work_order(visit["id"], "Not held yet")
    after = m.s.node(m.org, package)
    assert {k: v for k, v in after.items() if v} == {k: v for k, v in before.items() if v}
    _same_after_rebuild(m)


# ---- opened again ----------------------------------------------------------------------------

def test_a_job_closed_by_mistake_is_open_as_it_was(m, today, era):  # noqa: F811 - the fixtures
    pump = _pump(m)
    task = m.create_task(pump, "Service it", 6, "months", start="2026-12-20", checklist=["Isolate it", "Grease it"])["id"]
    job = m.open_work_order(None, None, task_id=task)["id"]
    m.set_work_status(job, "in_progress")
    m.check_item(job, 0)
    m.add_stop(work_order_id=job, started="2026-12-20T08:00", ended="2026-12-20T10:00")
    _pause(m)
    m.close_work_order(job, [NEW], on="2026-12-22", notes="Done")
    out = m.reopen_work_order(job, "That was the other pump")
    assert (out["status"], out["closed"], out["actions"], out["close_notes"], out["closed_by_name"]) == (
        "in_progress", None, [], None, "")
    assert [bool(c.get("done")) for c in out["checklist"]] == [True, False]
    assert (_fitted(m, pump), _view(m, task).get("last_done")) == (("Pump A", "2025-01-10"), None)
    assert len(out["stops"]) == 1  # when it stood still was said on its own, not by the close
    [was] = out["corrections"]
    assert (was["how"], was["words"], was["was"]["did"]) == ("reopened", [], ["Replaced Pump A with Pump B: Seal worn"])
    assert out["status_history"][-1]["note"] == "That was the other pump"
    # Closed again as any other, it can be put right again.
    m.close_work_order(job, [{"kind": "repair"}], on="2026-12-23")
    assert m.correct_close(job, "Inspected", actions=[{"kind": "inspect", "finding": "ok"}])["corrected"]["words"] == [
        "it was inspected, not repaired"]
    _same_after_rebuild(m)


def test_the_next_job_goes_when_the_last_one_is_open_again(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    task = m.create_task(pump, "Grease it", 1, "months", last_done="2026-11-15")["id"]
    job = m.open_work_order(None, None, task_id=task)["id"]
    m.close_work_order(job, [{"kind": "other"}], on="2026-12-20")
    [raised] = m.generate_work_orders(horizon_days=40)
    out = m.reopen_work_order(job, "Not done")
    assert [x["id"] for x in out["reopened"]["cancelled"]] == [raised["id"]]
    assert m.generate_work_orders(horizon_days=40) == []  # the one that's open again is for it
    _same_after_rebuild(m)


# ---- what stands in the way ------------------------------------------------------------------

def _refused(m, call, *words):
    """Refused saying these, and nothing written."""
    before = m.s.event_count(m.org)
    with pytest.raises(Invalid) as err:
        call()
    assert m.s.event_count(m.org) == before
    for w in words:
        assert w in str(err.value), str(err.value)


def test_refused_when_the_item_it_fitted_has_come_out_again(m, today, era):  # noqa: F811 - the fixtures
    pump = _pump(m)
    first, second = _job(m, pump), _job(m, pump, "Leaking again")
    _pause(m)
    m.close_work_order(first, [NEW], on="2026-12-20")
    _pause(m)
    m.close_work_order(second, [NEW | {"new_item": {"name": "Pump C"}}], on="2026-12-22")
    for call in (lambda: m.reopen_work_order(first, "Wrong"), lambda: m.correct_close(first, "Wrong", on="2026-12-19")):
        _refused(m, call, "#1's close can't be undone: Pump B, which it fitted, came out again on 22 Dec 2026 (job #2)",
                 "Open #2 again first", "The closing notes, and what failed, can still be put right.")
    read = m.close_answers(first)
    assert read["can"] is False and read["in_the_way"][0]["work_order"] == {"id": second, "number": 2}
    # The notes can be: nothing rests on them. And once the later one is open again, so can the rest.
    assert m.correct_close(first, "Typo", notes="Fitted a new one")["close_notes"] == "Fitted a new one"
    m.reopen_work_order(second, "Taking them in order")
    assert m.correct_close(first, "Wrong day", on="2026-12-19")["closed"] == "2026-12-19"
    _same_after_rebuild(m)


def test_refused_when_the_work_was_done_again(m, today, era):  # noqa: F811 - the fixtures
    pump = _pump(m)
    task = m.create_task(pump, "Grease it", 1, "months", start="2026-12-15")["id"]
    first = m.open_work_order(None, None, task_id=task)["id"]
    _pause(m)
    m.close_work_order(first, [{"kind": "other"}], on="2026-12-20")
    second = m.open_work_order(None, None, task_id=task)["id"]
    _pause(m)
    m.close_work_order(second, [{"kind": "other"}], on="2026-12-22")
    _refused(m, lambda: m.correct_close(first, "Wrong day", on="2026-12-18"), "Grease it was done again on 22 Dec 2026 (job #2)")


def test_refused_when_what_came_out_is_somewhere_else_by_now(m, today):  # noqa: F811 - the fixtures
    pump, other = _pump(m), m.create_position("Spare bay")["id"]
    job = _job(m, pump)
    m.close_work_order(job, [NEW], on="2026-12-20")
    [a] = [i["id"] for i in m.s.nodes(m.org, "Item") if i["name"] == "Pump A"]
    m.fit(other, item_id=a, on="2026-12-21")
    _refused(m, lambda: m.reopen_work_order(job, "Wrong"), "Pump A would be back in Feed pump, but it has been in Spare bay since 21 Dec 2026")
    assert m.close_answers(job)["can"] is True  # said once it's tried: a correction may leave Pump A out
    assert m.correct_close(job, "Wrong name", actions=[NEW | {"new_item": {"name": "Pump D"}}])["fitted"]["item"]["name"] == "Pump D"


def test_refused_in_words_when_there_is_nothing_to_put_right(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job, dropped = _job(m, pump), _job(m, pump)
    _refused(m, lambda: m.correct_close(job, "Wrong", on="2026-12-20"), "#1 is open, so there's no close to put right.")
    m.cancel_work_order(dropped, "Twice")
    _refused(m, lambda: m.reopen_work_order(dropped, "Wrong"), "#2 was cancelled, not closed.")
    m.close_work_order(job, [{"kind": "repair"}], on="2026-12-20", notes="Done")
    _refused(m, lambda: m.correct_close(job, "", on="2026-12-19"), "reason")
    _refused(m, lambda: m.reopen_work_order(job, "  "), "reason")
    _refused(m, lambda: m.correct_close(job, "Hm", on="2026-12-20", notes="Done", actions=[{"kind": "repair"}]), "#1 says that already")
    _refused(m, lambda: m.correct_close(job, "Hm", on="2026-12-30"), "")  # a day that hasn't come
    _refused(m, lambda: m.correct_close(job, "Hm", on="2024-01-01", actions=[NEW]), "before the fitted item went in")


def test_an_old_close_with_something_beside_it_is_not_guessed_at(m, today, monkeypatch):  # noqa: F811 - the fixtures
    """Before a close said what was its own, another record by the same person in the same moment could be anybody's."""
    import contextlib

    monkeypatch.setattr(close_events.CloseEventOps, "_as_one_close", lambda self: contextlib.nullcontext())
    pump, other = _pump(m), m.create_position("Other pump")["id"]
    job = _job(m, pump)
    _pause(m)
    m.close_work_order(job, [NEW], on="2026-12-20")
    m.fit(other, new_item={"name": "Pump X"}, on="2026-12-20")
    _refused(m, lambda: m.reopen_work_order(job, "Wrong"), "something else was recorded at the same moment")
    assert m.correct_close(job, "Typo", notes="Done")["close_notes"] == "Done"


@pytest.mark.parametrize("times", [1, 99])
def test_what_somebody_records_meanwhile_is_looked_at_too(m, today, monkeypatch, times):  # noqa: F811 - the fixtures
    """It's worked out with nothing locked, and again from how things are by then. Where somebody never stops, the last
    try keeps them waiting for the moment it takes, so a busy team can put a close right too."""
    pump = _pump(m)
    job, other = _job(m, pump), _job(m, pump, "Another")
    m.close_work_order(job, [NEW], on="2026-12-20")
    real, notes, writing, read_from = Maintenance._undone, iter(range(times)), [], []

    def slow(self, *a):
        if next(notes, None) is not None:
            somebody = Maintenance(m.s, m.org, "someone", limited=False)
            writing.append(threading.Thread(target=somebody.update_work_order, args=(other,), kwargs={"append_note": "Just now"}))
            writing[-1].start()
            writing[-1].join(0.5)  # it's written by then, unless it's kept waiting
        return real(self, *a)

    log_on = Maintenance._log_on
    monkeypatch.setattr(Maintenance, "_undone", slow)
    monkeypatch.setattr(Maintenance, "_log_on", lambda self, out, sent, since: read_from.append(since) or log_on(self, out, sent, since))
    done = m.correct_close(job, "Wrong day", on="2026-12-18")
    for x in writing:
        x.join(10)
    assert done["closed"] == "2026-12-18" and _fitted(m, pump) == ("Pump B", "2026-12-18")
    assert len(writing) == (1 if times == 1 else TRIES) and len(m.work_order(other)["note_history"]) == len(writing)
    # The history is read from the start once: after that, only what's new.
    assert read_from[0] == 0 and all(read_from[1:]) and len(read_from) == min(times + 1, TRIES)
    assert m._reading is None
    _same_after_rebuild(m)


def test_read_on_from_where_it_had_got_to_is_as_read_from_the_start(m, today, era):  # noqa: F811 - the fixtures
    """Whatever is written meanwhile, a close read on says the same as one read afresh."""
    pump = _pump(m)
    hours = m.add_point(pump, "Run hours", kind="counter", unit="hours")["id"]
    grease = m.create_task(pump, "Grease", 1, "months", last_done="2026-11-20")["id"]
    job = m.open_work_order(None, None, task_id=grease)["id"]
    _pause(m)
    m.close_work_order(job, [NEW], on="2026-12-20", readings=[{"point_id": hours, "value": 1000}])
    _pause(m)
    today.set("2026-12-28")
    raised = m.open_work_order(None, None, task_id=grease)["id"]
    meanwhile = [
        lambda: m.record_reading(hours, 1100, on="2026-12-22"),
        lambda: m.update_work_order(raised, append_note="Ring first"),
        lambda: m.say_what_failed(job, failure_mode_text="Shaft bent"),
        lambda: m.close_work_order(raised, [{"kind": "other"}], on="2026-12-21"),
        lambda: m.reopen_work_order(raised, "Not that one"),
        lambda: m.update_task(grease, interval=2),
        lambda: m.reopen_work_order(job, "Wrong"),
        lambda: m.close_work_order(job, [NEW], on="2026-12-19"),
        lambda: m.replace(pump, new_item={"name": "Pump C"}, on="2026-12-23", reason="planned"),
    ]

    def said(read):
        return {**vars(read), "since": [(x.event["seq"], x.id, x.label, x.fields, x.link, x.again) for x in read.since],
                "events": [e["seq"] for e in read.events], "closed": read.closed["seq"]}

    with m._reading_kept():
        kept = m.close_read(m._get(job, "WorkOrder"))
        for write in meanwhile:
            reading = m._reading
            write()
            m._reading, m._keep_reading = reading, True
            m._memo.clear()
            kept = m.close_read(m._get(job, "WorkOrder"))
            fresh = Maintenance(m.s, m.org, "sam", limited=False).close_read(m._get(job, "WorkOrder"))
            assert said(kept) == said(fresh)
    assert m._reading is None


@pytest.mark.parametrize("day, said", [("2026-12-20", "20 Dec 2026"), ("2026-12-01", "1 Dec 2026")])
def test_the_work_done_on_another_job_the_same_day_or_before_counts_too(m, today, day, said):  # noqa: F811
    """Done on 20 Dec on job #1, and put in since: on ``day`` on job #2. Without #1 it was last done then."""
    pump = _pump(m)
    task = m.create_task(pump, "Grease it", 1, "months", last_done="2026-11-15")["id"]
    first = m.open_work_order(None, None, task_id=task)["id"]
    second = m.open_work_order(None, None, task_id=task)["id"]
    m.close_work_order(first, [], on="2026-12-20")
    m.close_work_order(second, [], on=day)
    _refused(m, lambda: m.reopen_work_order(first, "Twice"), f"Grease it was done on {said} (job #2) too")
    m.reopen_work_order(second, "Twice")
    m.reopen_work_order(first, "Twice")
    assert _view(m, task)["last_done"] == "2026-11-15"
    _same_after_rebuild(m)


# ---- on its own, and what it's made of -------------------------------------------------------

def test_the_notes_alone_change_nothing_else(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [NEW], on="2026-12-20", notes="Dun")
    out = m.correct_close(job, "Typo", notes="Done")
    assert (out["close_notes"], out["corrected"]["words"]) == ("Done", ["the closing notes were put right"])
    assert out["corrections"][0]["was"]["notes"] == "Dun"
    assert _events(m, "work_order.reopened") == [] and len(_events(m, "work_order.closed")) == 1
    _same_after_rebuild(m)


def test_it_is_two_new_events_and_the_first_close_stays_in_the_log(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [NEW], on="2026-12-20")
    log = m.s.log.since(0, 10_000)
    m.correct_close(job, "Wrong day", on="2026-12-19")
    now = m.s.log.since(0, 10_000)
    assert now[:len(log)] == log
    assert [e["type"] for e in now[len(log):]].count("work_order.reopened") == 1
    first, second = _events(m, "work_order.closed")
    assert "corrects" not in first and second["corrects"] is True


def test_the_correction_is_checked_whole_before_anything_is_written(m, today):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [NEW], on="2026-12-20")
    _refused(m, lambda: m.correct_close(job, "Wrong", actions=[{"kind": "repair", "failure_mode_id": "nope"}]), "")
    assert m.work_order(job)["status"] == "closed" and _fitted(m, pump) == ("Pump B", "2026-12-20")


def test_a_big_history_is_left_alone(m, today, monkeypatch):  # noqa: F811 - the fixtures
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [{"kind": "repair"}], on="2026-12-20")
    monkeypatch.setattr("backend.maintenance.close_events.MAX_REPLAY", 3)
    _refused(m, lambda: m.reopen_work_order(job, "Wrong"), "There's too much history here", "Add a note to the job")


def test_a_job_on_an_item_and_a_round(m, today, era):  # noqa: F811 - the fixtures
    pump = _pump(m)
    [a] = [i["id"] for i in m.s.nodes(m.org, "Item")]
    on_item = m.open_work_order(None, "Rewind it", item_id=a)["id"]
    site = m.create_location("Yard")["id"]
    around = m.open_work_order(None, "Walk round", location_id=site)["id"]
    for job in (on_item, around):
        _pause(m)
        m.close_work_order(job, [{"kind": "repair"}], on="2026-12-20")
        out = m.correct_close(job, "Only looked", actions=[{"kind": "inspect", "finding": "ok"}])
        assert [x["finding"] for x in out["actions"]] == ["ok"]
        assert m.reopen_work_order(job, "Not done")["status"] == "open"
    assert _fitted(m, pump) == ("Pump A", "2025-01-10")
    _same_after_rebuild(m)


def test_the_store_and_the_model_of_the_life_that_changed(m, today):  # noqa: F811 - the fixtures
    """The class's lives are what was really done, for whoever fits a model to them."""
    pump = _pump(m)
    job = _job(m, pump)
    m.close_work_order(job, [NEW], on="2026-12-20")
    assert (m.class_life_data("Pump")["failures"], m.class_life_data("Pump")["suspensions"]) == (1, 1)
    m.correct_close(job, "Repaired", actions=[{"kind": "repair", "failure_mode_text": "Seal worn"}])
    m._memo.clear()
    assert (m.class_life_data("Pump")["failures"], m.class_life_data("Pump")["suspensions"]) == (0, 1)
    fresh = Maintenance(GraphStore(":memory:", PROJECTORS, log=m.s.log), m.org, "tester")
    fresh.s.sync()
    assert fresh.class_life_data("Pump")["rows"] == m.class_life_data("Pump")["rows"]
