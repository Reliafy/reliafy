"""Reliafy Maintenance: each asset's availability, its failures and the time between them over a period
(backend/maintenance/performance/availability.py), worked by hand. All synthetic data."""

import io

import pytest
from openpyxl import load_workbook

from backend.maintenance.failure_ranking import failure_ranking
from backend.maintenance.performance import sheets
from backend.maintenance.performance.availability import mean_words, up_words
from backend.tests.test_failure_ranking import _fleet, _seed
from backend.tests.test_maintenance_performance import _figure, _stop
from backend.tests.test_maintenance_performance_visits import _same_after_rebuild, m, today  # noqa: F401

SEPTEMBER = {"start": "2026-09-01", "end": "2026-09-30"}  # 30 days: 720 h


def _assets(m, **asked):
    """{name: its row}, each checked against its own list: what an asset's list adds up to is what its row says."""
    figure = _figure(m, "availability", **asked)
    for x in figure["listed"]:
        got = m.performance_rows("availability", key=x["id"], limit=500, **asked)
        assert got["adds"].get("failures", 0) == x["failures"]
        assert (got["adds"].get("unplanned", 0), got["adds"].get("planned", 0)) == (x["stopped"]["unplanned"], x["stopped"]["planned"])
        for part in ("failures", "unplanned", "planned"):
            one = m.performance_rows("availability", key=x["id"], part=part, limit=500, **asked)
            assert one["adds"] == {k: v for k, v in got["adds"].items() if k == part}
    return {x["name"]: x for x in figure["listed"]}, figure


def _failed(m, p, *days, **kw):
    return [m.file_failure_report(p, "Seal leaking", occurred_on=d, **kw)["id"] for d in days]


def test_a_months_stops_and_failures_by_hand(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10", "2026-09-15", "2026-09-20")
    _failed(m, p, "2026-10-05")                                             # after the period
    _stop(m, p, "2026-09-10T08:00", "2026-09-10T14:00")                     # 6 h
    _stop(m, p, "2026-09-15T08:00", "2026-09-15T18:00")                     # 10 h
    m.add_stop(p, hours=2, on="2026-09-20", planned=False)                  # 2 h
    _stop(m, p, "2026-09-25T06:00", "2026-09-25T18:00", planned=True)       # 12 h
    assets, figure = _assets(m, position_id=p, **SEPTEMBER)
    x = assets["Pump"]
    assert (x["in_service_hours"], x["stopped"], x["stops"], x["unplanned_stops"]) == (720, {"unplanned": 18, "planned": 12}, 4, 3)
    assert x["availability"] == pytest.approx(690 / 720) and x["availability_unplanned"] == pytest.approx(702 / 720)
    assert (x["failures"], x["running_hours"], x["running_from"]) == (3, 690, "continuous")  # 720 less the 30 stopped
    assert (x["mean_between"], x["mean_stopped"]) == (230, 6)
    assert figure["answer"] == ("Pump was available 95.83% of the time, or 97.50% leaving out planned stops. "
                                "3 failures: 230 h of running between them, on average.")
    assert figure["how"].endswith("a count of what happened, not a forecast.")
    assert _figure(m, "availability", **SEPTEMBER)["answer"] == "3 failures and 4 stops recorded, on 1 asset."
    rows = m.performance_rows("availability", key=p, **SEPTEMBER)["rows"]
    assert [r["date"] for r in rows] == ["2026-09-25", "2026-09-20", "2026-09-20", "2026-09-15", "2026-09-15", "2026-09-10", "2026-09-10"]
    assert [r["report"]["label"] for r in rows if r.get("report")] == ["FR-3", "FR-2", "FR-1"]
    _same_after_rebuild(m, **SEPTEMBER)


def test_a_mean_of_one_or_two_is_never_given(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10")
    _stop(m, p, "2026-09-10T08:00", "2026-09-10T14:00")
    x, figure = _assets(m, position_id=p, **SEPTEMBER)
    assert (x["Pump"]["failures"], x["Pump"]["mean_between"], x["Pump"]["mean_stopped"]) == (1, None, None)
    assert figure["answer"] == ("Pump was available 99.17% of the time: none of its stops were planned. "
                                "1 failure: too few to say how long between them.")
    _failed(m, p, "2026-09-12")
    _stop(m, p, "2026-09-12T08:00", "2026-09-12T14:00")
    x, _ = _assets(m, position_id=p, **SEPTEMBER)
    assert (x["Pump"]["failures"], x["Pump"]["mean_between"], x["Pump"]["mean_stopped"]) == (2, None, None)
    assert x["Pump"]["availability"] == pytest.approx(708 / 720)  # a share of the time is one, whatever the number of stops


def test_failures_are_the_failure_rankings_at_every_level(m, today):
    ids = _fleet(m)
    _seed(m, ids)  # reports, one rejected, one with no fault found, a removal nobody reported and one somebody did
    period = {"start": "2025-01-01", "end": "2025-04-10"}  # 2,400 h
    for at in ids.values():
        ranked = failure_ranking(m, at, window="range", since=period["start"], until=period["end"])
        _, figure = _assets(m, position_id=at, **period)
        [mine] = [x for x in figure["listed"] if x["id"] == at]
        assert mine["failures"] == ranked["totals"]["failures"] == figure["failures"]
    by, _ = _assets(m, position_id=ids["fleet"], **period)
    ranked = {r["name"]: r for r in failure_ranking(m, ids["fleet"], window="range", since=period["start"], until=period["end"])["rows"]}
    assert by["Unit A"]["failures"] == 6 and by["Unit A"]["mean_between"] == 400  # 2,400 h for 6
    assert by["Unit A"]["mean_between"] == pytest.approx(1000 / ranked["Unit A"]["rate_per_1000h"]["value"])
    [taken] = [r for r in m.performance_rows("availability", key=ids["pa"], **period)["rows"] if not r["report"]]
    assert taken["text"] == "Taken off because it failed: Bearing seized" and taken["date"] == "2025-04-03"


def test_with_no_stop_recorded_there_is_no_availability_to_give(m, today):
    line = m.create_position("Line")["id"]
    p = m.create_position("Pump", parent_id=line)["id"]
    fan = m.create_position("Fan", parent_id=line)["id"]
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10")
    _stop(m, fan, "2026-09-10T08:00", "2026-09-10T14:00", planned=True)
    by, figure = _assets(m, position_id=line, **SEPTEMBER)
    assert list(by) == ["Line", "Pump", "Fan"]  # the one asked about, then by hours stopped, failures and name
    assert by["Pump"]["availability"] is None and by["Pump"]["availability_unplanned"] is None
    assert by["Fan"]["availability"] == pytest.approx(714 / 720) and by["Fan"]["availability_unplanned"] == 1
    # The line itself: the pump's failure is its own too, but a pump or a fan that stops doesn't say the line did.
    assert by["Line"]["failures"] == 1 and by["Line"]["availability"] is None and by["Line"]["stops"] == 0
    assert figure["answer"] == "No stops were recorded on Line. 1 failure: too few to say how long between them."
    assert figure["notes"] == ["2 assets have failures and no stop recorded, so no availability: it isn't known how long they were stopped."]
    # Each asset's hours are the ones on its own page.
    for x in by.values():
        down = m.downtime(x["id"], **SEPTEMBER)
        assert (down["unplanned_hours"], down["planned_hours"]) == (x["stopped"]["unplanned"], x["stopped"]["planned"])


def test_a_sentence_about_one_asset_names_it(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10")
    figure = _figure(m, "availability", **SEPTEMBER)
    assert figure["notes"] == ["Pump has failures and no stop recorded, so no availability: it isn't known how long it was stopped."]
    assert figure["more"].endswith("Either average is given from 3.") and figure["fewest"] == 3


def _repaired(m, p, on, mode=None):
    """A job closed with a repair on it, by its number."""
    wo = m.open_work_order(p, f"Repair of {on}", type="corrective")
    m.close_work_order(wo["id"], on=on, actions=[{"kind": "repair", "failure_mode_text": mode}])
    return wo["number"]


def test_a_repair_that_named_no_failure_mode_is_said_and_listed_and_counts_for_nothing(m, today):
    line = m.create_position("Line")["id"]
    p, fan, other = (m.create_position(n, parent_id=line)["id"] for n in ("Pump", "Fan", "Other"))
    for at in (p, fan, other):
        m.fit(at, new_item={"name": f"Item at {at}"}, on="2026-01-01")
    today.set("2026-10-10")
    _repaired(m, p, "2026-09-05", "Seal leaking")
    assert _figure(m, "availability", **SEPTEMBER)["unnamed"] == 0 and len(_figure(m, "availability", **SEPTEMBER)["notes"]) == 1
    first = _repaired(m, p, "2026-09-20")
    _repaired(m, p, "2026-08-31")  # before the period
    figure = _figure(m, "availability", **SEPTEMBER)
    assert (figure["failures"], figure["unnamed"]) == (1, 1)
    assert figure["notes"][-1] == "1 repair named no failure mode, so it isn't counted as a failure here."
    second = _repaired(m, fan, "2026-09-25")
    figure = _figure(m, "availability", position_id=line, **SEPTEMBER)
    assert (figure["failures"], figure["unnamed"], figure["count"]) == (1, 2, 1)
    assert figure["notes"][-1] == "2 repairs named no failure mode, so they aren't counted as failures here."
    # Its list is those two, each with its job; they're in no other list.
    found = m.performance_rows("availability", part="unnamed", position_id=line, **SEPTEMBER)
    assert [(r["work_order"]["number"], r["at"]["name"], r["date"]) for r in found["rows"]] == [
        (second, "Fan", "2026-09-25"), (first, "Pump", "2026-09-20")]
    assert found["adds"] == {"unnamed": 2} and {r["text"] for r in found["rows"]} == {"Repaired, with no failure mode named"}
    assert m.performance_rows("availability", **SEPTEMBER)["adds"] == {"failures": 1}
    for asked, jobs in (({"key": fan}, [second]), ({"key": line}, [second, first]), ({"key": other}, []), ({"asset_id": line}, [second, first])):
        rows = m.performance_rows("availability", part="unnamed", **asked, **SEPTEMBER)["rows"]
        assert [r["work_order"]["number"] for r in rows] == jobs
    # Only what's in the part asked about.
    assert _figure(m, "availability", position_id=fan, **SEPTEMBER)["unnamed"] == 1
    quiet = _figure(m, "availability", position_id=other, **SEPTEMBER)
    assert (quiet["unnamed"], quiet["notes"]) == (0, [])
    with pytest.raises(Exception, match="part of downtime"):
        m.performance_rows("downtime", part="unnamed", **SEPTEMBER)
    _same_after_rebuild(m, **SEPTEMBER)


def test_a_repair_on_an_asset_with_nothing_fitted_is_said_too(m, today):
    p, place = m.create_position("Pump")["id"], m.create_location("Yard")["id"]
    today.set("2026-10-10")
    job = _repaired(m, p, "2026-09-20")
    m.close_work_order(m.open_work_order(None, "Fence", location_id=place)["id"], on="2026-09-20", actions=[{"kind": "repair"}])  # no asset
    assert _figure(m, "availability", **SEPTEMBER)["unnamed"] == 1
    [row] = m.performance_rows("availability", part="unnamed", **SEPTEMBER)["rows"]
    assert (row["work_order"]["number"], row["at"]["name"]) == (job, "Pump")


def test_a_repair_whose_failure_was_reported_is_not_said_to_be_left_out(m, today):
    p = m.create_position("Pump")["id"]
    m.fit(p, new_item={"name": "Pump 1", "serial": "P1"}, on="2026-01-01")
    today.set("2026-10-10")
    for on in ("2026-09-05", "2026-09-28"):
        _repaired(m, p, on)
    assert _figure(m, "availability", **SEPTEMBER)["unnamed"] == 2
    # Reported afterwards, dated the day it failed: that's how a closed job's failure is put right.
    [report] = _failed(m, p, "2026-09-04")
    figure = _figure(m, "availability", **SEPTEMBER)
    assert (figure["failures"], figure["unnamed"]) == (1, 1)
    m.set_failure_report_status(report, "rejected", note="It wasn't a failure.")
    assert _figure(m, "availability", **SEPTEMBER)["unnamed"] == 2
    # Found failed at an inspection, then repaired: one failure, counted from the finding.
    m.close_work_order(m.open_work_order(p, "Look at it", type="inspection")["id"], on="2026-09-27",
                       actions=[{"kind": "inspect", "finding": "found_failed"}])
    figure = _figure(m, "availability", **SEPTEMBER)
    assert (figure["failures"], figure["unnamed"]) == (1, 1)


def test_everything_lists_the_assets_with_a_record_and_those_at_the_top_with_a_failure_inside(m, today):
    line = m.create_position("Line")["id"]
    skid = m.create_position("Skid", parent_id=line)["id"]
    p = m.create_position("Pump", parent_id=skid)["id"]
    quiet = m.create_position("Quiet")["id"]
    m.create_position("Quiet pump", parent_id=quiet)
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10")
    assert set(_assets(m, **SEPTEMBER)[0]) == {"Line", "Pump"}
    assert set(_assets(m, position_id=line, **SEPTEMBER)[0]) == {"Line", "Skid", "Pump"}
    assert m.performance_rows("availability", key=line, position_id=quiet, **SEPTEMBER)["rows"] == []  # not in that part
    place = m.create_location("North")["id"]
    m.update_position(skid, location_id=place)
    assert set(_assets(m, location_id=place, **SEPTEMBER)[0]) == {"Skid", "Pump"}


def test_overlaps_count_once_and_a_repeat_of_a_stop_is_not_another(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-10")
    for day in ("10", "12", "14"):
        _stop(m, p, f"2026-09-{day}T08:00", f"2026-09-{day}T16:00")
    _stop(m, p, "2026-09-10T10:00", "2026-09-10T12:00")  # all of it inside the first
    x = _assets(m, position_id=p, **SEPTEMBER)[0]["Pump"]
    assert (x["stops"], x["unplanned_stops"], x["stopped"]["unplanned"], x["mean_stopped"]) == (4, 3, 24, 8)


def test_time_in_service_starts_when_it_was_fitted_and_leaves_out_when_it_was_out(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-09-11")
    m.fit(p, new_item={"name": "Pump 1", "serial": "P1"}, on="2026-09-11")          # 20 days of September: 480 h
    m.take_out_of_service(p, "Laid up", start="2026-09-11", until="2026-09-16")   # 5 of them: 120 h
    today.set("2026-10-10")
    _stop(m, p, "2026-09-20T00:00", "2026-09-21T12:00")                           # 36 h
    _failed(m, p, "2026-09-20", "2026-09-22", "2026-09-24")
    x = _assets(m, position_id=p, **SEPTEMBER)[0]["Pump"]
    assert (x["since"], x["in_service_hours"], x["running_hours"], x["mean_between"]) == ("2026-09-11", 360, 324, 108)
    assert x["availability"] == pytest.approx(0.9)
    # Something recorded on it before the day it says it was fitted: counted from then.
    _failed(m, p, "2026-09-06")
    assert _assets(m, position_id=p, **SEPTEMBER)[0]["Pump"]["since"] == "2026-09-06"


def test_one_still_stopped_counts_to_now_and_the_time_to_come_is_not_time_in_service(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-09-02")
    m.add_stop(p, started="2026-09-02T00:00")  # it's noon: 12 h so far, of 36
    x = _assets(m, position_id=p, **SEPTEMBER)[0]["Pump"]
    assert (x["in_service_hours"], x["stopped"]["unplanned"]) == (36, 12) and x["availability"] == pytest.approx(2 / 3)


def test_a_retired_asset_is_counted_to_the_day_its_item_came_off(m, today):
    p = m.create_position("Pump")["id"]
    m.fit(p, new_item={"name": "Pump 1", "serial": "P1"}, on="2026-08-01")
    today.set("2026-09-10")
    _stop(m, p, "2026-09-05T00:00", "2026-09-06T00:00")
    m.remove(p, on="2026-09-10", reason="other")
    m.retire_position(p)
    today.set("2026-10-10")
    x = _assets(m, **SEPTEMBER)[0]["Pump"]
    assert x["retired"] and x["in_service_hours"] == 240 and x["availability"] == pytest.approx(0.9)


def test_the_running_time_goes_by_the_operating_plan_or_the_hours_counter(m, today):
    plan, meter = (m.create_position(n)["id"] for n in ("By plan", "By meter"))
    m.set_operating_plan(plan, {"background": {"kind": "rate", "amount": 6, "per": "day"}}, from_="2026-01-01")
    today.set("2026-10-10")
    point = m.add_point(meter, "Hours", kind="counter", unit="h")["id"]
    for day, value in (("2026-08-01", 0), ("2026-10-10", 700)):  # 10 h a day
        m.record_reading(point, value, on=day)
    for p in (plan, meter):
        _failed(m, p, "2026-09-10", "2026-09-15", "2026-09-20")
        _stop(m, p, "2026-09-10T00:00", "2026-09-13T00:00")  # 72 h of 720: a tenth
    by = _assets(m, **SEPTEMBER)[0]
    assert (by["By plan"]["running_from"], by["By plan"]["running_hours"]) == ("duty", 162)          # 180 h, less a tenth
    assert (by["By meter"]["running_from"], by["By meter"]["running_hours"]) == ("readings", 300)     # the counter stopped with it
    assert (by["By plan"]["mean_between"], by["By meter"]["mean_between"]) == (54, 100)
    # A plan that only runs it later: no time to divide.
    m.set_operating_plan(plan, {"background": {"kind": "runs", "runs": [["2027-01-01T00:00", "2027-02-01T00:00"]]}}, from_="2026-01-01")
    x, figure = _assets(m, position_id=plan, **SEPTEMBER)
    assert x["By plan"]["mean_between"] is None and figure["answer"].endswith(
        "3 failures. By plan's operating plan has no running time in the period, so there's no time between them.")


def test_with_nothing_recorded_it_says_only_that(m, today):
    p = m.create_position("Pump")["id"]
    m.close_work_order(m.open_work_order(p, "Look at it", type="inspection")["id"])
    figure = _figure(m, "availability")
    assert (figure["count"], figure["listed"], figure["notes"]) == (0, [], [])
    assert figure["answer"] == "No stops or failures were recorded in this period."


def test_the_workbook_has_a_row_for_each_asset(m, today):
    p = m.create_position("Pump")["id"]
    today.set("2026-10-10")
    _failed(m, p, "2026-09-10", "2026-09-15", "2026-09-20")
    _stop(m, p, "2026-09-10T08:00", "2026-09-10T14:00")
    file, _ = sheets.write(m, **SEPTEMBER)
    book = load_workbook(io.BytesIO(file.read()))
    head, row = book["Availability by asset"].iter_rows(values_only=True)
    pump = dict(zip(head, row))
    assert (pump["Asset"], pump["Failures"], pump["Mean time between failures, h"], pump["Mean time stopped, h"]) == ("Pump", 3, 238, None)
    assert pump["Availability"] == pytest.approx(714 / 720, abs=1e-6)
    listed = [dict(zip([c.value for c in next(book["Availability and failures"].iter_rows())], r))
              for r in book["Availability and failures"].iter_rows(min_row=2, values_only=True)]
    assert sorted(r["Title"] for r in listed if r["Failures"]) == [f"FR-{n} Seal leaking" for n in (1, 2, 3)]


def test_a_share_is_never_called_all_of_it_unless_it_is():
    assert [up_words(x) for x in (1, 0.99996, 0.9921, 0.5)] == ["100%", "over 99.99%", "99.21%", "50.00%"]
    assert [mean_words(x) for x in (2190.4, 99.96, 54, 6.25)] == ["2,190", "100", "54", "6.2"]
