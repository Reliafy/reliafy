"""An RCM decision holds any timing its task can: a calendar pattern, a second limit, a season,
a start date, a counter, an event that raises it. Nothing it doesn't take is dropped without a
word, and saving a decision again never loses or changes what its task has."""

import pytest

from backend.maintenance import decision_timing
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "user-a"
TODAY = "2026-12-23"
SEPTEMBER = {"kind": "yearly", "every": 1, "month": 9, "weekday": "Monday", "nth": 1}


@pytest.fixture()
def m():
    # as_of: every date below is worked out from 23 December 2026.
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester", as_of=TODAY)


def _mode(m, text="Strainer blocked", position="Pump"):
    pump = m.create_position(position)
    return pump, m.add_failure_mode(pump["id"], text)["id"]


def _rebuilds_the_same(m):
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def _count(m):
    return len(m.s.events(ORG, 5000))


def _view(m, task_id):
    return m._task_view(m._get(task_id, "Task"))


def _task(m, mode_id, n=0):
    return _view(m, m._mode_tasks(mode_id)[n]["id"])


def _clean(**timing):
    return {"outcome": "fixed_interval", "task": "Clean the strainer", **timing}


def test_the_first_monday_of_september_set_in_the_decision_is_the_task_s(m):
    _pump, fm = _mode(m)
    out = m.decide_failure_mode(fm, "operational", _clean(interval=12, interval_unit="months", rule=SEPTEMBER))
    task = _task(m, fm)
    # 6 September 2027, not 12 months on (23 December 2027).
    assert task["next_due"] == "2027-09-06"
    assert (task["interval"], task["unit"]) == (1, "years")
    assert task["rule_text"] == "the first Monday of September, every year"
    d = out["decision"]
    assert d["rule_text"] == task["rule_text"] and d["rule"] == task["rule"]
    assert d["tasks"][0]["next_due"] == "2027-09-06" and d["tasks"][0]["rule_text"] == task["rule_text"]
    assert decision_timing.words(d) == "the first Monday of September, every year"
    _rebuilds_the_same(m)


def test_a_pattern_alone_gives_the_interval(m):
    _pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))
    assert (_task(m, fm)["interval"], _task(m, fm)["unit"]) == (1, "years")
    _pump, two = _mode(m, "Seal leaks", "Pump 2")
    with pytest.raises(Invalid, match="every 6 months.*first Monday of September.*Send one"):
        m.decide_failure_mode(two, "operational", _clean(interval=6, interval_unit="months", rule=SEPTEMBER))
    assert m._mode_tasks(two) == []


@pytest.mark.parametrize("again", ["read", "same body", "without the pattern"])
def test_saving_a_decision_again_writes_nothing(m, again):
    _pump, fm = _mode(m)
    body = _clean(interval=12, interval_unit="months", rule=SEPTEMBER, also_interval=500, also_unit="hours",
                  season={"months": [9, 10]}, excluding=["2027-09-13"], start="2027-09-06",
                  trigger={"kind": "event", "event_type": "Storm", "with_interval": True})
    out = m.decide_failure_mode(fm, "operational", body)
    had, before = m._mode_tasks(fm)[0], _count(m)
    send = {"read": out["decision"], "same body": body,
            "without the pattern": _clean(interval=12, interval_unit="months")}[again]
    m.decide_failure_mode(fm, "operational", send)
    assert _count(m) == before
    assert m._mode_tasks(fm)[0] == had
    _rebuilds_the_same(m)


def test_a_read_with_a_new_interval_sent_back_makes_that_the_schedule(m):
    _pump, fm = _mode(m)
    read = m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))["decision"]
    out = m.decide_failure_mode(fm, "operational", {**read, "interval": 6, "interval_unit": "months"})
    task = _task(m, fm)
    assert (task["interval"], task["unit"], task["rule"]) == (6, "months", None)
    assert "rule" not in out["decision"]
    # And the other way: the read with a new pattern, its interval still the old one's.
    m.decide_failure_mode(fm, "operational", {**out["decision"], "rule": {"kind": "monthly", "every": 3, "day": 1}})
    assert _task(m, fm)["unit"] == "months" and _task(m, fm)["interval"] == 3
    assert _task(m, fm)["rule"]["day"] == 1
    _rebuilds_the_same(m)


def test_a_new_interval_without_the_pattern_clears_it_as_on_the_task(m):
    _pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))
    m.decide_failure_mode(fm, "operational", _clean(interval=2, interval_unit="years"))
    task = _task(m, fm)
    assert (task["interval"], task["rule"], task["next_due"]) == (2, None, "2028-12-23")
    m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))
    m.decide_failure_mode(fm, "operational", _clean(interval=1, interval_unit="years", rule=None))
    assert _task(m, fm)["rule"] is None


def test_a_second_limit_a_counter_a_season_and_a_start(m):
    pump, fm = _mode(m)
    line = m.create_position("Line 1")
    hours = m.add_point(pump["id"], "Pump hours", "counter", "hours")
    other = m.add_point(line["id"], "Line hours", "counter", "hours")
    m.decide_failure_mode(fm, "operational", _clean(interval=500, interval_unit="hours", also_interval=6,
                                                    also_unit="months", point_id=hours["id"]))
    task = _task(m, fm)
    assert (task["also_interval"], task["also_unit"], task["point_id"]) == (6, "months", hours["id"])
    assert task["next_due"] == "2027-06-23"
    assert m.rcm_mode(fm)["decision"]["point_id"] == hours["id"]
    assert decision_timing.words(m.rcm_mode(fm)["decision"]) == "every 500 hours or 6 months, whichever comes first"
    before = _count(m)
    with pytest.raises(Invalid, match="isn't on Pump"):
        m.decide_failure_mode(fm, "operational", _clean(interval=500, interval_unit="hours", point_id=other["id"]))
    with pytest.raises(Invalid, match="goes by use"):
        m.decide_failure_mode(fm, "operational", _clean(interval=500, interval_unit="hours",
                                                        season={"months": [10, 11]}))
    assert _count(m) == before
    # Left out, the second limit stays; 0 or null takes it off.
    m.decide_failure_mode(fm, "operational", _clean(interval=250, interval_unit="hours"))
    assert (_task(m, fm)["interval"], _task(m, fm)["also_interval"]) == (250, 6)
    m.decide_failure_mode(fm, "operational", _clean(interval=250, interval_unit="hours", also_interval=None))
    assert _task(m, fm)["also_interval"] is None
    _pump2, two = _mode(m, "Blades foul", "Fan")
    m.decide_failure_mode(two, "operational", _clean(interval=1, interval_unit="months", start="2027-10-01",
                                                     season={"months": [10, 11, 12]}))
    task = _task(m, two)
    assert task["first_due"] == task["next_due"] == "2027-10-01" and task["season"] == {"months": [10, 11, 12]}
    _rebuilds_the_same(m)


def test_a_start_met_since_isnt_set_again(m):
    _pump, fm = _mode(m)
    body = _clean(interval=1, interval_unit="weeks", start="2026-12-23")
    m.decide_failure_mode(fm, "operational", body)
    tid = m._mode_tasks(fm)[0]["id"]
    m.set_last_done(tid, "2026-12-23")
    before = _count(m)
    m.decide_failure_mode(fm, "operational", body)
    assert _count(m) == before and _view(m, tid)["next_due"] == "2026-12-30"


def test_an_event_alone_needs_no_interval(m):
    _pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", _clean(trigger={"kind": "event", "event_type": "Lightning strike"}))
    task = _task(m, fm)
    assert task["on_event"] and task["trigger"]["text"] == "Lightning strike"
    with pytest.raises(Invalid, match="waits for its trigger"):
        m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))


@pytest.mark.parametrize("extra, says", [
    ({"frequency": "yearly"}, "frequency"), ({"first": "2027-01-01", "every": 3}, "every, first")])
def test_a_field_a_decision_doesnt_take_is_refused_by_name(m, extra, says):
    _pump, fm = _mode(m)
    before = _count(m)
    with pytest.raises(Invalid, match=f"doesn't take {says}, so nothing was saved"):
        m.decide_failure_mode(fm, "operational", _clean(interval=1, interval_unit="months", **extra))
    with pytest.raises(Invalid, match=f"A member of a combination doesn't take {says}"):
        m.decide_failure_mode(fm, "operational", {"outcomes": [_clean(interval=1, interval_unit="months", **extra)]})
    assert _count(m) == before


def test_a_decision_that_schedules_nothing_takes_no_timing(m):
    _pump, fm = _mode(m)
    with pytest.raises(Invalid, match="Only a task that schedules work takes rule: rtf"):
        m.decide_failure_mode(fm, "operational", {"outcome": "rtf", "rtf_basis": "random", "rule": SEPTEMBER})


def test_each_member_of_a_combination_has_its_own_timing(m):
    _pump, fm = _mode(m)
    out = m.decide_failure_mode(fm, "safety", {"outcomes": [
        {"outcome": "on_condition", "task": "Look at the strainer", "rule": {"kind": "weekly", "weekdays": ["Friday"]}},
        _clean(rule=SEPTEMBER, interval=1, interval_unit="years")]})
    first, second = (_view(m, o["task_id"]) for o in out["decision"]["outcomes"])
    assert first["next_due"] == "2026-12-25" and second["next_due"] == "2027-09-06"
    assert [o["rule_text"] for o in out["decision"]["outcomes"]] == ["every Friday", second["rule_text"]]
    before = _count(m)
    m.decide_failure_mode(fm, "safety", out["decision"])
    assert _count(m) == before
    # Said on the combination, it's the first member's; two answers for one task are refused.
    with pytest.raises(Invalid, match="rule: the decision says one thing"):
        m.decide_failure_mode(fm, "safety", {**out["decision"], "rule": SEPTEMBER})
    _rebuilds_the_same(m)


def test_a_task_shared_with_another_mode_keeps_its_timing(m):
    pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", _clean(rule=SEPTEMBER))
    tid = m._mode_tasks(fm)[0]["id"]
    two = m.add_failure_mode(pump["id"], "Strainer torn")["id"]
    m.decide_failure_mode(two, "operational", _clean(rule=SEPTEMBER), task_id=tid)
    before = _count(m)
    with pytest.raises(Invalid, match="also serves 1 other failure mode"):
        m.decide_failure_mode(two, "operational", _clean(rule={"kind": "weekly", "weekdays": ["Friday"]},
                                                         interval=1, interval_unit="weeks"))
    assert _count(m) == before and _view(m, tid)["next_due"] == "2027-09-06"


def test_a_further_task_takes_a_pattern_too(m):
    _pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", {"outcome": "on_condition", "task": "Look", "interval": 1,
                                              "interval_unit": "weeks"})
    task = m.add_mode_task(fm, "Clean the strainer", outcome="fixed_interval", rule=SEPTEMBER)
    assert task["next_due"] == "2027-09-06" and task["rule_text"].startswith("the first Monday of September")
    assert len(m.rcm_mode(fm)["decision"]["outcomes"]) == 2
    with pytest.raises(Invalid, match="doesn't take cadence"):
        m.add_mode_task(fm, "Other", 1, "months", outcome="fixed_interval", cadence="x")
    _rebuilds_the_same(m)


def test_a_plain_decision_reads_and_records_as_it_always_has(m):
    _pump, fm = _mode(m)
    out = m.decide_failure_mode(fm, "operational", _clean(interval=12, interval_unit="months"))
    assert set(out["decision"]) == {"outcome", "task", "interval", "interval_unit", "task_id", "tasks", "evidence"}
    types = [e["type"] for e in reversed(m.s.events(ORG, 50))]
    assert types[-3:] == ["failure_mode.analysed", "task.added", "failure_mode.analysed"]
    assert out["decision"]["tasks"][0]["next_due"] == "2027-12-23"


def test_a_study_s_decision_says_where_a_pattern_goes():
    from backend.services import rcm

    with pytest.raises(rcm.RcmValidationError, match="can't take rule.*asset tree"):
        rcm._study_decision(_clean(interval=1, interval_unit="years", rule=SEPTEMBER))
    assert rcm._study_decision(_clean(interval=1, interval_unit="years"))["interval"] == 1


def test_the_workbook_says_the_timing_in_words(m):
    from backend.maintenance import fmea_sheet

    pump, fm = _mode(m)
    m.decide_failure_mode(fm, "operational", {"outcomes": [
        _clean(rule=SEPTEMBER), {"outcome": "on_condition", "task": "Check the pressure drop", "interval": 500,
                                 "interval_unit": "hours", "also_interval": 6, "also_unit": "months"}]})
    m.add_mode_task(fm, "Look at the gauge", 1, "weeks", "on_condition")
    m.add_function(pump["id"], "Pump 40 L/min")
    header, *rows = fmea_sheet.rows(m.rcm_worksheet(pump["id"]))
    at = [header.index(h) for h in ("Task", "How often", "Interval", "Interval unit")]
    assert at == list(range(at[0], at[0] + 4)) and {len(r) for r in rows} == {len(header)}
    assert [[r[i] for i in at] for r in rows if r[at[0]]] == [
        ["Clean the strainer", "the first Monday of September, every year", 1, "years"],
        ["Check the pressure drop", "every 500 hours or 6 months, whichever comes first", 500, "hours"],
        ["Look at the gauge", "every week", 1, "weeks"]]
