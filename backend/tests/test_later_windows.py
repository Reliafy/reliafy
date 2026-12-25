"""A forecast whose window starts later is the part of the forecast from today that falls inside it.

It used to take every item fitted today as working when the window started, however many would have failed and
been replaced by then, so a fleet's order for a window nine months out read a fifth too high. Now the window's
figure is the sum of its months in the forecast from today, and the number to hold comes from it. What it was is
still there to ask for (``working_at_start``).

The fleet by hand: engines wearing by the kilometre (Weibull 900,000 km, shape 2.2) at 460 km a day, the renewals
in a window from each engine's km today, by the renewal equation on a grid."""

import mongomock
import numpy as np
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_forecast as pf
from backend.maintenance import position_models as pm
from backend.maintenance.forecasting.counts import AtAges, by_windows
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import models as models_service
from backend.tests.test_forecast_by_km import A, B, OWNERS, ORG, TODAY, _fleet
from backend.tests.test_maintenance_forecast_engine import _clock

KMS = [357_940, 189_270, 760_210, 966_250, 512_000, 1_045_000, 640_000, 871_300]


@pytest.fixture()
def m(monkeypatch):
    _clock(monkeypatch, TODAY)
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db():
    return mongomock.MongoClient()["later"]


def _renewals(ages, km, steps=1500):
    """The expected changes in the next ``km``, from each engine's km today: F(x) from new and the renewal equation."""
    x = np.linspace(0.0, km, steps + 1)
    cdf = 1.0 - np.exp(-((x / A) ** B))
    step = np.diff(cdf)
    new = np.zeros(steps + 1)
    for i in range(1, steps + 1):
        new[i] = cdf[i] + np.sum(step[:i] * (new[i - 1::-1][:i] + new[i:0:-1]) / 2.0)
    total = 0.0
    for age in ages:
        first = 1.0 - np.exp((age / A) ** B - ((age + x) / A) ** B)
        total += first[-1] + np.sum(np.diff(first) * (new[steps - 1::-1] + new[steps:0:-1]) / 2.0)
    return float(total)


def _node(m, db, pid, **kw):
    return fl.node_forecast(m, pm.fetcher(db, OWNERS), "position", pid, pid, **kw)


def test_a_later_window_is_its_months_of_the_forecast_from_today(m, db):
    fleet, engines = _fleet(m, db, KMS)
    year = _node(m, db, fleet, months=12)
    autumn = _node(m, db, fleet, window={"value": 3, "unit": "months"}, start="2027-10-01")
    assert (autumn["start"], autumn["end"]) == ("2027-10-01", "2027-12-31")
    months = sum(r["failures"] for r in year["rows"][9:])
    assert autumn["totals"]["failures"] == pytest.approx(months, rel=2e-3)
    # By hand: the renewals to the end of December less those to the end of September.
    hand = _renewals(KMS, 460 * 365) - _renewals(KMS, 460 * 273)
    assert autumn["totals"]["failures"] == pytest.approx(hand, rel=2e-3)
    assert autumn["totals"]["probability"] == pytest.approx(
        1 - np.prod([1 - r["probability"] for r in autumn["models"]]), abs=5e-3)
    # One engine alone (each month with its own range) says the same.
    one = _node(m, db, engines[5], window={"value": 3, "unit": "months"}, start="2027-10-01")
    alone = _node(m, db, engines[5], months=12)
    assert one["totals"]["failures"] == pytest.approx(sum(r["failures"] for r in alone["rows"][9:]), rel=2e-3)
    assert sum(r["failures"] for r in one["rows"]) == pytest.approx(one["totals"]["failures"], rel=2e-3)


def test_what_to_hold_for_a_later_window_comes_from_its_own_count(m, db):
    fleet, _ = _fleet(m, db, KMS)
    ask = {"window": {"value": 14, "unit": "weeks"}, "start": "2027-09-25"}
    likes = _node(m, db, fleet, **ask)["lines"]["totals"]["spares"]["like_items"]
    hand = _renewals(KMS, 460 * (267 + 98)) - _renewals(KMS, 460 * 267)  # 1 January to 25 September: 267 days
    assert likes["expected"] == pytest.approx(hand, rel=3e-3)
    # The fewest that is enough 95 times in 100, off the window's own chances of each count.
    cdf = likes["cdf"]
    assert likes["hold"]["hold"] == next(n for n, p in enumerate(cdf) if p >= 0.95)
    # Every engine fitted today taken as working in September reads higher: said, and only when asked for.
    then = _node(m, db, fleet, working_at_start=True, **ask)
    high = then["lines"]["totals"]["spares"]["like_items"]
    assert high["expected"] == pytest.approx(sum(_renewals([k + 460 * 267], 460 * 98) for k in KMS), rel=3e-3)
    assert high["expected"] > 1.25 * likes["expected"]
    assert "taken to be working then" in then["of"]["starts_text"]
    assert "one that fails before it starts" not in then["of"]["starts_text"]


def test_a_later_windows_work_is_what_falls_due_in_it(m, db):
    p = m.create_position("Pump")["id"]
    m.create_task(p, "Monthly check", interval=30, unit="days", start="2026-12-20")
    quarter = m.create_task(p, "Quarterly clean", interval=90, unit="days", start="2027-02-10")["id"]
    m.set_task_resources(quarter, {"labour": [{"trade": "Fitter", "people": 1, "hours": 2}]})
    year = _node(m, db, p, months=12)
    later = _node(m, db, p, window={"value": 6, "unit": "months"}, start="2027-07-01")
    dates = {t["name"]: t["dates"] for t in year["tasks"]}
    for t in later["tasks"]:
        assert t["dates"] == [d for d in dates[t["name"]] if d >= "2027-07-01"], t["name"]
        assert t["dates"][0] > "2027-07-01" and not t["overdue"]  # nothing piles up on its first day
    assert [r["tasks"] for r in later["rows"]] == [r["tasks"] for r in year["rows"][6:]]
    assert [r["labour_hours"] for r in later["rows"]] == [r["labour_hours"] for r in year["rows"][6:]]


@pytest.mark.parametrize("restart", [True, False])
def test_with_a_planned_replacement_too(m, db, restart):
    model = models_service.import_model(db, ORG, "Belt life", "weibull", unit="hours", params=[
        {"name": "alpha", "value": 6000.0}, {"name": "beta", "value": 2.5}])
    line = m.create_position("Line")["id"]
    m.set_operating_plan(line, {"background": {"kind": "continuous"}}, from_="2026-10-01")
    meter = m.add_point(line, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2026-10-01")
    m.record_reading(meter, 2208, on=TODAY)
    belt = m.create_position("Belt", parent_id=line)["id"]
    m.fit(belt, new_item={"name": "Belt 1"}, on="2026-10-01")
    mode = m.add_failure_mode(belt, "Belt breaks")["id"]
    pm.link_saved(m, db, OWNERS, set(), belt, "model", model.id, [mode])
    m.decide_failure_mode(mode, "operational", {"outcome": "fixed_interval", "task": "Replace the belt",
                                                "interval": 4000, "interval_unit": "hours"})
    if not restart:
        m.set_task_on_replace(m._tasks_on(belt)[0]["id"], "keep")
    year = _node(m, db, line, months=12)
    later = _node(m, db, line, window={"value": 6, "unit": "months"}, start="2027-07-01")
    assert later["models"][0]["replacing_task"]["resets"] is restart
    assert later["totals"]["failures"] == pytest.approx(sum(r["failures"] for r in year["rows"][6:]), rel=5e-3)
    lines = [[x["times"]["expected"] for x in f["lines"]["lines"] if x.get("task_id")][0] for f in (year, later)]
    assert 0 < lines[1] < lines[0]


def test_by_windows_from_later_on_drops_what_is_before(m):
    from repyability import NonRepairable
    from surpyval import Weibull

    dist = Weibull.from_params([1000.0, 1.8])
    part = NonRepairable(dist, unplanned_cost=50.0)
    whole = by_windows(part, [300, 600, 900, 1200], 400.0, {})
    late = by_windows(part, [900, 1200], 400.0, {}, before=600.0)
    assert list(late.expected_failures) == pytest.approx(list(whole.expected_failures[2:]), abs=1e-9)
    assert late.total["expected_failures"] == pytest.approx(sum(whole.expected_failures[2:]), abs=1e-7)
    assert late.total["probability"] == pytest.approx(1 - late.total["failure_probabilities"][0])
    # A window in which nothing runs has nothing in it, and one after which nothing runs at all.
    still = by_windows(part, [600, 900], 400.0, {}, before=600.0)
    assert still.expected_failures[0] == 0 and still.expected_failures[1] == pytest.approx(late.expected_failures[0])
    none = by_windows(part, [600.0], 400.0, {}, before=600.0)
    assert none.total["failure_probabilities"] == [1.0] and none.total["probability"] == 0.0


@pytest.mark.parametrize("before", [0.0, 460.0 * 267])
def test_many_ages_of_one_life_are_the_same_figures_as_each_worked_out(before):
    from repyability import NonRepairable
    from surpyval import Weibull

    dist = Weibull.from_params([A, B])
    ends = before + 460.0 * np.cumsum([31, 28, 31])
    fleet = AtAges(dist, ends, before)
    part = NonRepairable(dist, unplanned_cost=450.0)
    ages = list(np.linspace(1_000, 260_000, 60))
    got = [fleet.at(a, 450.0) for a in ages]
    assert any(curve is not None for curve in fleet._curve.values())  # read off a curve by now
    for a, g in list(zip(ages, got))[::7] + [(ages[-1], got[-1])]:
        full = by_windows(part, ends, a, {}, before)
        assert list(g.expected_failures) == pytest.approx(list(full.expected_failures), abs=2e-6)
        assert g.total["probability"] == pytest.approx(full.total["probability"], abs=2e-6)
        assert (g.total["failures_low"], g.total["failures_high"]) == (full.total["failures_low"], full.total["failures_high"])


def test_the_window_as_it_is_worked_out_is_said(m, db):
    fleet, _ = _fleet(m, db, KMS[:2])
    out = pf.position_forecast(m, fleet, fetch=pm.fetcher(db, OWNERS), start="2027-04-01", end="2027-06-30")
    assert out["starts_later"] and out["working_at_start"] is False
    assert any("An item that fails before it starts is replaced then" in n for n in out["notes"])
    today = pf.position_forecast(m, fleet, fetch=pm.fetcher(db, OWNERS), period="month", periods=3)
    assert not today["starts_later"] and "working_at_start" not in today
