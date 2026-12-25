"""Reliafy Maintenance: how maintenance went over a period (backend/maintenance/performance/): each figure worked by
hand, and its list adding up to it. All synthetic data."""


import pytest

from backend.maintenance.service import Invalid, NotFound
from backend.tests.test_maintenance_performance_visits import _do, _pump, _raise, m, today  # noqa: F401


def _figure(m, name, **asked):
    """A figure, checked against its list: whole, a part at a time, a month at a time and an asset at a time, the list
    adds up to what the figure says."""
    read = m.performance(**asked)
    figure = read["figures"][name]
    whole = m.performance_rows(name, limit=500, **asked)
    parts = {p["key"]: p["value"] for p in figure["parts"]}

    def total(rows, key):
        return round(sum(r["adds"].get(key, 0) for r in rows), 2)

    for key, value in parts.items():
        assert total(whole["rows"], key) == value == whole["adds"].get(key, 0), key
        got = m.performance_rows(name, part=key, limit=500, **asked)
        assert total(got["rows"], key) == value and all(key in r["adds"] for r in got["rows"])
        if name != "overdue":
            by_month = [m.performance_rows(name, part=key, month=x["key"], **asked)["adds"].get(key, 0) for x in read["months"]]
            assert round(sum(by_month), 2) == value == round(sum(x.get(key, 0) for x in figure["months"].values()), 2)
        by_asset = [m.performance_rows(name, part=key, asset_id=a["id"], **asked)["adds"].get(key, 0) for a in read["assets"]]
        if name not in ("deferred", "parts", "people", "availability"):
            assert round(sum(by_asset), 2) == value
    if name in ("visits", "work"):  # "3 of 6" opens those six
        share = {"visits": "due", "work": "either"}[name]
        assert m.performance_rows(name, part=share, **asked)["total"] == figure["of"]
        for a in read["assets"]:
            of = a["visits"]["of"] if name == "visits" else a["work"]["planned"] + a["work"]["unplanned"]
            assert m.performance_rows(name, part=share, asset_id=a["id"], **asked)["total"] == of
    return figure | {"is": {k: v for k, v in parts.items() if v}}


def _job(m, today, p, opened, closed, title="Fix seal", type="corrective", **kw):
    today.set(opened)
    wo = m.open_work_order(p, title, type=type, **kw)["id"]
    if closed:
        today.set(closed)
        m.close_work_order(wo)
    return wo


def test_a_store_in_another_process_is_asked_the_same_number_of_times_whatever_the_size(m, today):
    """In a workspace of 20,000 jobs, a question for each would take minutes (bulk_view.py)."""
    def some(n):
        today.set("2026-09-01")
        for _ in range(n):
            p = m.create_position("Pump")["id"]
            task = m.create_task(p, "Grease", 1, "months")["id"]
            m.create_package("Monthly", position_id=p, every=1, unit="months", day=10, tasks=[task], tolerance=2)
            _job(m, today, p, "2026-09-02", "2026-09-04")
            job = _job(m, today, p, "2026-09-02", None)
            m.add_stop(None, job, on="2026-09-02", hours=2)
            m.log_labour(job, 2, who="Sam", rate=50)
            m.close_work_order(job)
            today.set("2026-09-10")
            m.fit(p, new_item={"name": "Unit"}, on="2026-09-01")
            for day in ("2026-09-02", "2026-09-05"):
                m.file_failure_report(p, "Leak", occurred_on=day)
            m.remove(p, on="2026-09-10", reason="failure", failure_mode_text="Bearing seized")  # a third nobody reported
        today.set("2026-11-15")

    def asked():
        m._memo.clear()
        n = [0]
        kept = {k: getattr(m.s, k) for k in ("node", "nodes", "out", "inn", "each", "pairs")}
        for k, f in kept.items():
            def counted(*a, _f=f, **kw):
                n[0] += 1
                return _f(*a, **kw)
            setattr(m.s, k, counted)
        try:
            m.s.bulk_reads = True
            m.performance()
            for figure in ("visits", "cost", "people", "availability"):
                m.performance_rows(figure, limit=1)
        finally:
            for k in (*kept, "bulk_reads"):
                vars(m.s).pop(k, None)
        return n[0]
    some(2)
    few = asked()
    some(6)
    assert asked() == few


# ---- planned and unplanned ----------------------------------------------------------------------

def test_planned_is_the_plan_and_preventive_work_unplanned_is_corrective_and_what_an_event_raised(m, today):
    p = m.create_position("Pump")["id"]
    x = _pump(m, name="Fan")
    _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-10")           # planned: its package
    _job(m, today, p, "2026-09-11", "2026-09-12", type="inspection")         # planned: typed so
    _job(m, today, p, "2026-09-11", "2026-09-12")                            # unplanned: corrective
    m.create_task(p, "Check after a storm", 1, "years", trigger={"kind": "event", "event_type": "storm"})
    [raised] = m.log_position_event(p, "storm")["work_orders_raised"]
    m.close_work_order(raised["id"])                                          # unplanned: the storm
    _job(m, today, p, "2026-09-12", "2026-09-12", type="other")              # neither
    _job(m, today, p, "2026-09-12", None)                                     # still open: not in it
    figure = _figure(m, "work")
    assert figure["is"] == {"planned": 2, "unplanned": 2, "other": 1}
    assert figure["share"] is None and figure["answer"] == (
        "Not enough yet: 2 planned and 2 not planned. A percentage is given from 5.")
    assert figure["notes"] == ["1 work order is of the type Other, so neither: not in the percentage."]
    _job(m, today, p, "2026-09-13", "2026-09-13", type="preventive")
    figure = _figure(m, "work")
    assert figure["answer"] == "3 of 5 work orders planned: 60%." and figure["share"] == 0.6
    assert [r["text"] for r in m.performance_rows("work", part="unplanned")["rows"]].count("Raised by an event or a reading") == 1


# ---- repair time ------------------------------------------------------------------------------------

def test_repair_time_is_the_hours_logged_and_says_which_have_none(m, today):
    p = m.create_position("Pump")["id"]
    for i, hours in enumerate((1, 2, 3, 4, 5)):  # 15 h over 5 repairs
        today.set("2026-09-05")
        wo = m.open_work_order(p, "Fix seal")["id"]
        m.log_labour(wo, hours, who="Sam")
        m.log_labour(wo, 1, who="Kim") if i == 0 else None  # two people: their hours add up, 16 in all
        today.set("2026-09-08")
        m.close_work_order(wo)
        if i == 0:
            first = _figure(m, "repair")
            assert first["answer"] == "Not enough yet: 1 repair, 2 h in all. An average is given from 5."
            assert first["value"] is None and first["average_days"] is None
    _job(m, today, p, "2026-09-09", "2026-09-15")  # nothing logged; 6 days
    _job(m, today, p, "2026-09-09", "2026-09-15", type="inspection")  # not a repair
    figure = _figure(m, "repair")
    assert figure["is"] == {"hours": 16, "days": 21}  # 5 x 3 days, and 6
    assert figure["basis"] == "hours" and figure["average_hours"] == 3.2 and figure["average_days"] == 3.5
    assert figure["answer"] == "3.2 h a repair, over 5 of 6 repairs with hours logged."
    assert figure["notes"][:2] == ["1 repair has no hours logged: not in the average of hours.",
                                   "From raised to finished: 3.5 days a repair, over 6 repairs."]


def test_with_no_hours_logged_at_all_it_is_the_days_and_says_so(m, today):
    p = m.create_position("Pump")["id"]
    for days in (0, 1, 2, 3, 4):
        _job(m, today, p, "2026-09-05", f"2026-09-0{5 + days}")
    figure = _figure(m, "repair")
    assert figure["basis"] == "days" and figure["value"] == 2
    assert figure["answer"] == "2 days a repair from raised to finished, over 5 repairs: none have hours logged."


# ---- downtime ---------------------------------------------------------------------------------------

def _stop(m, p, started, ended, planned=False, **kw):
    return m.add_stop(p, started=started, ended=ended, planned=planned, **kw)["id"]


def test_stops_that_overlap_count_once_and_as_unplanned(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-09-20")
    a = _stop(m, p, "2026-09-10T08:00", "2026-09-10T14:00")               # 6 h
    b = _stop(m, p, "2026-09-10T12:00", "2026-09-10T16:00")               # 2 h more: 14:00 to 16:00
    c = _stop(m, p, "2026-09-10T06:00", "2026-09-10T18:00", planned=True)  # 4 h more: 6:00 to 8:00, 16:00 to 18:00
    figure = _figure(m, "downtime")
    assert figure["is"] == {"unplanned": 8, "planned": 4} and figure["stops"] == 3
    assert figure["answer"] == "8 h not planned and 4 h planned, from 3 stops."
    rows = {r["id"]: r for r in m.performance_rows("downtime")["rows"]}
    assert [rows[x]["adds"] for x in (a, b, c)] == [{"unplanned": 6}, {"unplanned": 2}, {"planned": 4}]
    assert rows[b]["text"] == "10 Sep 2026 12:00 to 16:00; 2 h counted on another stop at the same time"
    # The asset's own downtime is the same.
    down = m.downtime(p, start="2026-01-01")
    assert (down["unplanned_hours"], down["planned_hours"]) == (8, 4)


def test_time_the_asset_above_was_stopped_too_counts_there_once_and_two_assets_each(m, today):
    line = m.create_position("Line")["id"]
    a, b = (m.create_position(n, parent_id=line)["id"] for n in ("Pump A", "Pump B"))
    today.set("2026-09-20")
    _stop(m, line, "2026-09-10T08:00", "2026-09-10T12:00", planned=True)  # 4 h
    _stop(m, a, "2026-09-10T10:00", "2026-09-10T15:00")                   # 3 h more once the line ran
    _stop(m, b, "2026-09-10T13:00", "2026-09-10T15:00")                   # 2 h: another machine
    figure = _figure(m, "downtime", position_id=line)
    assert figure["is"] == {"unplanned": 5, "planned": 4}
    assets = {x["name"]: x["downtime"] for x in m.performance(position_id=line)["assets"]}
    assert assets == {"Line": {"unplanned": 0, "planned": 4}, "Pump A": {"unplanned": 3, "planned": 0},
                      "Pump B": {"unplanned": 2, "planned": 0}}
    assert _figure(m, "downtime")["is"] == figure["is"]  # however it's asked, the total is one
    assert _figure(m, "downtime", position_id=a)["is"] == {"unplanned": 5}  # Pump A alone: all it was stopped


def test_a_stop_while_out_of_service_is_not_downtime(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-09-11")
    m.take_out_of_service(p, "Laid up", start="2026-09-11", until="2026-09-14")
    today.set("2026-09-20")
    s = _stop(m, p, "2026-09-10T12:00", "2026-09-12T12:00")  # 48 h, the last 36 of them laid up
    assert _figure(m, "downtime")["is"] == {"unplanned": 12}
    [row] = m.performance_rows("downtime")["rows"]
    assert row["id"] == s and row["text"].endswith("36 h while out of service, not counted")


def test_a_stop_over_two_months_is_split_and_one_still_going_counts_to_now(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-02")
    s = _stop(m, p, "2026-09-30T12:00", "2026-10-01T06:00")  # 12 h in September, 6 in October
    m.add_stop(p, started="2026-10-02T09:00")               # it's noon: 3 h so far
    m.add_stop(p, hours=2, on="2026-09-20", planned=True)
    figure = _figure(m, "downtime")
    assert figure["months"] == {"2026-09": {"unplanned": 12, "planned": 2}, "2026-10": {"unplanned": 9}}
    assert figure["stops"] == 3 and m.performance_rows("downtime")["total"] == 3
    assert m.performance_rows("downtime", month="2026-10")["adds"] == {"unplanned": 9}
    assert {r["id"]: r["adds"] for r in m.performance_rows("downtime")["rows"]}[s] == {"unplanned": 18}
    assert figure["notes"] == ["1 is still going, counted to now.",
                               "1 stop gives hours but no times, so an overlap with another can't be seen."]
    assert _figure(m, "downtime", start="2026-10-01")["is"] == {"unplanned": 9}


def test_hours_are_said_to_the_minute_as_the_rows_give_them(m, today):
    """A stop of 4 h 15 min was "4.3 h" in the tile, "4.2 h" in the sentence and "4.25 h" in the list."""
    p = m.create_position("Pump")["id"]
    today.set("2026-09-20")
    _stop(m, p, "2026-09-10T08:00", "2026-09-10T12:15")
    figure = _figure(m, "downtime")
    assert figure["is"]["unplanned"] == 4.25
    assert figure["answer"] == "4.25 h not planned and 0 h planned, from 1 stop."
    wo = m.open_work_order(p, "Fix seal")["id"]
    m.log_labour(wo, 11.25, who="Sam")
    m.close_work_order(wo)
    assert _figure(m, "people")["answer"] == "11.25 h logged on 1 work order by 1 person."
    assert _figure(m, "repair")["answer"] == "Not enough yet: 1 repair, 11.25 h in all. An average is given from 5."


def test_the_failure_rankings_downtime_is_left_alone_and_shown_beside(m, today):
    line = m.create_position("Line")["id"]
    p = m.create_position("Pump", parent_id=line)["id"]
    mode = m.add_failure_mode(p, "Seal worn")["id"]
    m.set_mode_costs(mode, downtime_hours=10)
    today.set("2026-09-10")
    m.file_failure_report(p, "Leak", failure_mode_id=mode, occurred_on="2026-09-10")
    _stop(m, p, "2026-09-10T08:00", "2026-09-10T12:00")
    ranking = m.performance(position_id=line)["figures"]["downtime"]["ranking"]
    assert (ranking["hours"], ranking["failures"]) == (10, 1)
    assert ranking["text"].endswith("For this period it has 10 h from 1 failure.")
    assert _figure(m, "downtime", position_id=line)["is"] == {"unplanned": 4}
    assert m.performance()["figures"]["downtime"]["ranking"]["hours"] is None  # the ranking is an asset's


# ---- cost and parts ------------------------------------------------------------------------------------

def test_cost_is_each_finished_jobs_own_total_and_says_what_has_no_price(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-09-10")
    a, b, c = (m.open_work_order(p, f"Job {n}")["id"] for n in "abc")
    m.log_labour(a, 3, who="Sam", rate=80)          # 240
    m.log_labour(a, 2, who="Kim")                   # no rate
    m.add_part_used(a, "Seal", 2, unit_cost=35)     # 70
    m.add_part_used(a, "Grease", 1)                 # no price
    m.add_cost(a, "Crane", 200)
    m.log_labour(b, 1, who="Sam", rate=80)          # 80, on a job cancelled after
    m.add_cost(c, "Scaffold", 500)                  # still open
    today.set("2026-10-05")
    m.close_work_order(a)
    m.cancel_work_order(b)
    m.record_consumable_use(p, 5, name="Salt", unit="kg", cost=12, on="2026-10-04")
    figure = _figure(m, "cost")
    assert figure["is"] == {"labour": 320, "parts": 70, "other": 212} and figure["total"] == 602
    assert figure["months"] == {"2026-10": {"labour": 320, "parts": 70, "other": 212}}
    assert figure["answer"] == "602 on 2 work orders: 320 labour, 70 parts, 212 other."
    assert figure["notes"] == ["12 of it is consumables, which aren't in a work order's own total.",
                               "2 h have no rate, so they add nothing.", "1 line of parts has no price, so it adds nothing.",
                               "500 so far on 1 work order still open isn't in here."]
    totals = {w: m.work_order(w)["totals"]["total"] for w in (a, b)}
    rows = {r["work_order"]["id"]: sum(r["adds"].values()) for r in m.performance_rows("cost")["rows"] if r["work_order"]}
    assert rows == totals
    parts = _figure(m, "parts")
    assert parts["total"] == 70 and [(x["name"], x["quantity"], x["cost"], x["jobs"], x["no_price"]) for x in parts["listed"]] == [
        ("Seal", 2, 70, 1, 0), ("Grease", 1, 0, 1, 1)]
    assert m.performance_rows("parts", key=parts["listed"][0]["key"])["adds"] == {"quantity": 2, "cost": 70}


# ---- overdue ---------------------------------------------------------------------------------------------

def _home(m):
    """Home's own count of late work."""
    late = m.late_counts(m.work_orders("open"), m.due_tasks(30))
    return late["work_orders_late"], late["tasks_overdue_without_work_order"]


def test_overdue_is_homes_count_with_how_long_each_has_been_late(m, today):
    a, b = _pump(m, name="Fan A", tolerance=2), _pump(m, name="Fan B", tolerance=2)
    p = m.create_position("Pump")["id"]
    m.create_task(p, "Grease", 1, "months")  # due 1 October, no job
    left_off = _pump(m, name="Fan C")
    wo = _raise(m, today, left_off, "2026-09-10")
    m.mark_line(wo, left_off["task"], "not_done", reason="No access")
    m.close_work_order(wo)
    wo = _raise(m, today, a, "2026-09-10")       # on time until the 12th
    hand = m.open_work_order(p, "Fix seal", due="2026-09-05")["id"]
    out = _pump(m, name="Fan D")
    m.take_out_of_service(out["p"], "Laid up")
    for day in ("2026-09-12", "2026-09-13", "2026-10-02", "2026-12-20"):
        today.set(day)
        figure = _figure(m, "overdue")
        assert (figure["work_orders"], figure["tasks"]) == _home(m), day
    today.set("2026-10-02")
    figure = _figure(m, "overdue")
    rows = {(r["work_order"] or r["plan"])["id"]: r["days_late"] for r in m.performance_rows("overdue")["rows"]}
    assert rows[wo] == 20 and rows[hand] == 27 and rows[b["task"]] == 20
    assert figure["oldest"]["days"] == 27
    assert figure["answer"].endswith("overdue. The oldest has been late for 27 days.")
    # As it stands today, whatever period is asked about.
    assert m.performance(start="2026-01-01", end="2026-03-31")["figures"]["overdue"]["count"] == figure["count"]


# ---- the period, the place, and what's in it ----------------------------------------------------------------

def test_the_usual_period_is_twelve_months_from_the_first_and_never_past_today(m, today):
    today.set("2026-12-24")
    read = m.performance()
    assert (read["start"], read["end"]) == ("2026-01-01", "2026-12-24")
    assert [x["label"] for x in read["months"]][::11] == ["Jan 2026", "Dec 2026"]
    assert [x["whole"] for x in read["months"]] == [True] * 11 + [False]
    assert m.performance(end="2027-03-01")["end"] == "2026-12-24"
    assert m.performance(start="2026-03-10", end="2026-04-20")["months"] == [
        {"key": "2026-03", "label": "Mar 2026", "whole": False}, {"key": "2026-04", "label": "Apr 2026", "whole": False}]
    for bad, said in (({"start": "2027-01-01"}, "in the future"), ({"start": "2026-05-01", "end": "2026-04-01"}, "after the last"),
                      ({"start": "2020-01-01"}, "5 years at most"), ({"start": "soon"}, "must be a date")):
        with pytest.raises(Invalid, match=said):
            m.performance(**bad)


def test_an_asset_is_it_and_everything_inside_and_a_place_everything_there(m, today):
    north, south = m.create_location("North")["id"], m.create_location("South")["id"]
    line = m.create_position("Line", location_id=north)["id"]
    a = m.create_position("Pump A", parent_id=line)["id"]
    seal = m.create_position("Seal", parent_id=a)["id"]
    b = m.create_position("Pump B", location_id=south)["id"]
    for p, n in ((line, 1), (a, 2), (seal, 3), (b, 4)):
        for _ in range(n):
            _job(m, today, p, "2026-09-05", "2026-09-06")
    today.set("2026-09-07")
    m.close_work_order(m.open_work_order(None, "Walk round", type="inspection", location_id=north)["id"])

    def split(**asked):
        return {x["name"]: x["work"]["planned"] + x["work"]["unplanned"] for x in m.performance(**asked)["assets"]}

    assert split() == {"Line": 6, "Pump B": 4, "North": 1}
    assert split(location_id=north) == {"Line": 6, "North": 1}
    assert split(position_id=line) == {"Line": 1, "Pump A": 5}
    assert split(position_id=a) == {"Pump A": 2, "Seal": 3}
    assert m.performance(position_id=a)["scope"] == {"kind": "position", "id": a, "name": "Pump A", "path": "Line › Pump A",
                                                       "above": [{"kind": "position", "id": line, "name": "Line"}]}
    # Retired since: what was done on it still counts.
    m.retire_position(b)
    assert split() == {"Line": 6, "Pump B": 4, "North": 1}
    with pytest.raises(Invalid, match="not both"):
        m.performance(position_id=a, location_id=north)
    with pytest.raises(NotFound):
        m.performance(position_id="nothing")


def test_work_on_an_item_counts_where_it_was_fitted_that_day(m, today):
    a, b = (m.create_position(n)["id"] for n in ("Slot A", "Slot B"))
    today.set("2026-09-02")
    m.fit(a, new_item={"name": "Motor", "serial": "M-1"}, on="2026-09-02")
    item = next(i["id"] for i in m.s.nodes(m.org, "Item"))
    today.set("2026-09-05")
    m.close_work_order(m.open_work_order(None, "Rewind", item_id=item)["id"])
    today.set("2026-10-01")
    m.remove(a, on="2026-10-01", reason="planned")
    m.fit(b, item_id=item, on="2026-10-01")
    today.set("2026-10-05")
    m.close_work_order(m.open_work_order(None, "Balance", item_id=item)["id"])
    assert {x["name"]: x["work"]["unplanned"] for x in m.performance()["assets"]} == {"Slot A": 1, "Slot B": 1}


def test_a_round_that_did_something_on_an_asset_is_said_not_counted(m, today):
    line = m.create_position("Line")["id"]
    a, b = (m.create_position(n, parent_id=line)["id"] for n in ("Pump A", "Pump B"))
    tasks = [m.create_task(p, "Look", 1, "months")["id"] for p in (a, b)]
    pkg = m.create_package("Round", position_id=line, every=1, unit="months", day=10, tasks=tasks)["id"]
    _do(m, today, _raise(m, today, {"pkg": pkg}, "2026-09-10"), "2026-09-10")
    read = m.performance(position_id=a)
    assert read["figures"]["work"]["count"] == 0
    assert read["notes"] == ["1 work order closed in the period on something outside Pump A had lines for it too (a round, or a "
                             "package on what it's inside): counted there, not here."]
    assert m.performance()["notes"] == [] and m.performance()["figures"]["work"]["count"] == 1


def test_nothing_recorded_says_so_and_never_nought_or_a_hundred_per_cent(m, today):
    read = m.performance()
    assert read["empty"] is True and read["assets"] == [] and read["notes"] == []
    assert {k: v["answer"] for k, v in read["figures"].items()} == {
        "visits": "No visits were due in this period.", "overdue": "Nothing is overdue.",
        "work": "No work orders were closed in this period.",
        "repair": "No corrective work orders were closed in this period.", "downtime": "No stops were recorded in this period.",
        "availability": "No stops or failures were recorded in this period.",
        "cost": "No costs were recorded on work finished in this period.",
        "deferred": "Nothing due in this period was deferred, skipped or left off.",
        "parts": "No parts were used on work finished in this period.",
        "people": "No hours were logged on work finished in this period."}
    assert all(v.get("share") is None and v["how"] for v in read["figures"].values())
    for k in read["figures"]:
        assert m.performance_rows(k)["rows"] == []


def test_it_reads_and_changes_nothing(m, today):
    x = _pump(m)
    _do(m, today, _raise(m, today, x, "2026-09-10"), "2026-09-12")
    before, events = m.s.snapshot(), m.s.event_count(m.org)
    package = m.package(x["pkg"])
    m.performance()
    m.performance_rows("visits")
    assert m.s.snapshot() == before and m.s.event_count(m.org) == events
    assert m.package(x["pkg"]) == package and "windows" not in m.s.node(m.org, x["pkg"])


def test_what_a_list_can_be_asked(m, today):
    for asked, said in (({"figure": "speed"}, "figure is one of"), ({"figure": "cost", "part": "late"}, "part of cost is one of"),
                        ({"figure": "cost", "month": "2020-01"}, "a month in the period")):
        with pytest.raises(Invalid, match=said):
            m.performance_rows(**asked)
    p = m.create_position("Pump")["id"]
    for _ in range(3):
        _job(m, today, p, "2026-09-05", "2026-09-06")
    page = m.performance_rows("work", limit=2, offset=2)
    assert (page["total"], len(page["rows"]), page["adds"]) == (3, 1, {"unplanned": 3})
