"""The quick forecast tool as a sentence (Decisions › Forecasts; forecast plan step 1, Nov 2026):
work on a schedule (a certain count, no model), a part that fails (the saved-fleet engine, unchanged)
or both, as lines with one owner each. The figures are the plan's worked examples 3.1 to 3.4: the
schedule counts exactly, and the part's failures are worked out (RePyability, not simulated), so they
agree with the lines by owner from the Explorer."""

import math

import pytest

from backend.services.fleet import FleetValidationError
from backend.services.quick_forecast import quick_forecast
from backend.tests.test_api_tools import env  # noqa: F401 - fixtures
from backend.tests.test_maintenance_rcm_api import api  # noqa: F401 - fixtures

START = "2026-11-24"
ENGINE = {"distribution_id": "weibull", "params": [{"name": "alpha", "value": 14000}, {"name": "beta", "value": 2.2}],
          "unit": "hours", "name": "Engine worn out"}
PLUG = {"distribution_id": "weibull", "params": [{"name": "alpha", "value": 345.8}, {"name": "beta", "value": 2.58}],
        "unit": "hours", "name": "Spark plug"}


def _line(out, owner_kind):
    return next(x for x in out["lines"] if x["owner_kind"] == owner_kind)


def test_schedule_only_is_certain_with_no_model():
    """5.2: greasing every 50 h at 12 h a week for 12 months: 626 h, so 12 times, 2.4 h and $216."""
    out = quick_forecast({"start": START, "running": {"hours": 12, "per": "week"},
                          "work": {"name": "Grease deck spindles", "every": 50, "unit": "hours", "hours_each": 0.2,
                                   "cost_each": 18}})
    work = _line(out, "task")
    assert work["number"] == "certain" and work["times"] == {"expected": 12, "interval": None, "each_unit": 12}
    assert work["hours"]["expected"] == pytest.approx(2.4) and work["cost"]["expected"] == pytest.approx(216)
    assert out["totals"]["cost"]["interval"] == [216, 216] and out["totals"]["cost"]["known"]
    assert out["part"] is None and len(out["lines"]) == 1
    assert "assumed just done at the start" in out["notes"][0]
    assert sum(r["work"] for r in out["rows"]) == 12


def test_a_calendar_task_counts_on_dates_whatever_the_running():
    """From 24 Nov 2026 to 23 Nov 2027, assumed just done at the start (the quick tool's rule): every 4 weeks,
    13 more; every month, 11 more (24 Dec to 24 Oct). Plan 3.1's 12 is a first-Tuesday rule from the
    records, counted from the plan's records (test_forecast_lines)."""
    four = quick_forecast({"start": START, "work": {"name": "Lube round", "every": 4, "unit": "weeks"}})
    assert four["end"] == "2027-11-23" and _line(four, "task")["times"]["expected"] == 13
    monthly = quick_forecast({"start": START, "running": {"hours": 2, "per": "day"},
                              "work": {"name": "Test the fire pump", "every": 1, "unit": "months", "hours_each": 1.5,
                                       "cost_each": 120}})
    line = _line(monthly, "task")
    assert line["times"]["expected"] == 11 and line["hours"]["expected"] == pytest.approx(16.5)
    assert line["cost"]["expected"] == pytest.approx(1320) and line["first"] == "2026-12-24"
    # Not running all day doesn't change a calendar task; with no running given, the answer says so.
    assert four["running"]["assumed"] and "all the time" in four["running"]["text"]


def test_a_job_due_the_day_after_the_window_is_said_not_counted():
    """Every quarter of an 8,760 h year from 24 Nov 2026: the fourth falls on 24 Nov 2027, the day after the
    window's last one, so it's the next window's first. Two windows back to back count each job once."""
    quarter = {"name": "Change the filter", "every": 2190, "unit": "hours", "hours_each": 2}
    out = quick_forecast({"start": START, "running": {"all_the_time": True}, "work": quarter})
    line = _line(out, "task")
    assert (line["times"]["expected"], line["last"], out["end"]) == (3, "2027-08-24", "2027-11-23")
    assert line["next_due"] == "2027-11-24" and sum(r["work"] for r in out["rows"]) == 3
    assert any("2027-11-24, the day after this forecast ends (2027-11-23)" in n for n in out["notes"])
    # Due well inside or well past the end: nothing to say.
    other = quick_forecast({"start": START, "running": {"all_the_time": True}, "work": {**quarter, "every": 2000}})
    assert "next_due" not in _line(other, "task") and not any("the day after" in n for n in other["notes"])


def test_the_oil_change_and_the_engine():
    """3.2: one truck at 20 h a day, engine 9,000 h old. 29 oil changes (certain, $16,312.50, 43.5 h); the
    engine's failures 0.688 expected, 64% chance of one or more, range 0 to 1, worked out."""
    out = quick_forecast({"start": START, "running": {"hours": 20, "per": "day"},
                          "work": {"name": "Change engine oil", "every": 250, "hours_each": 1.5, "cost_each": 562.5},
                          "part": {**ENGINE, "age": 9000, "cost_if_fails": 180000, "hours_if_fails": 60}})
    oil, engine = _line(out, "task"), _line(out, "failure")
    assert oil["number"] == "certain" and oil["times"]["expected"] == 29
    assert oil["cost"]["expected"] == pytest.approx(16312.5) and oil["hours"]["expected"] == pytest.approx(43.5)
    # It restarts when the engine is replaced: 250 ÷ (2 × 12,399 h mean life) ≈ 1%, so the count stands with a note.
    assert oil["restart_share"] == pytest.approx(0.0101, abs=0.0005) and "half the time" in oil["note"]
    assert engine["number"] == "worked out" and engine["kind"] == "corrective"
    assert engine["times"]["expected"] == pytest.approx(0.688, abs=0.001)
    assert engine["cost"]["expected"] == pytest.approx(123840, rel=0.001)
    assert engine["times"]["probability"] == pytest.approx(0.64, abs=0.01)  # exact, per unit
    assert engine["times"]["interval"] == [0, 1]
    cost = out["totals"]["cost"]
    # The certain oil changes are added to both ends of the engine's range ($16,313 to $196,313).
    assert cost["interval"] == [pytest.approx(16312.5), pytest.approx(196312.5)] and cost["known"]
    # 90% one-sided: 90% chance of no failure in the first 1,060 h (about 1.7 months at 20 h a day).
    assert out["no_failure_before"]["in_life_unit"] == pytest.approx(1060, rel=0.01)
    assert out["no_failure_before"]["days"] / 30.4375 == pytest.approx(1.75, abs=0.05)


def test_a_gap_is_flagged_never_filled():
    """1.6: no cost if it fails: the failures are counted, their cost is unknown, and the total is the known
    cost with what it leaves out."""
    out = quick_forecast({"start": START, "running": {"hours": 20, "per": "day"},
                          "work": {"name": "Change engine oil", "every": 250, "cost_each": 562.5},
                          "part": {**ENGINE, "age": 9000}})
    engine = _line(out, "failure")
    assert engine["times"]["expected"] > 0 and engine["cost"] is None and engine["hours"] is None
    assert {g["view"] for g in engine["gaps"]} == {"hours", "cost"}
    cost = out["totals"]["cost"]
    assert not cost["known"] and cost["expected"] == pytest.approx(16312.5)
    assert cost["leaves_out"] == ["Engine worn out failures (no cost if it fails)"]
    assert "Change engine oil (no hours each time)" in out["totals"]["hours"]["leaves_out"]


def test_work_that_replaces_the_part_is_a_planned_replacement():
    """3.3, restart (age replacement): plugs every 100 h at 12 h a week, 626 h: 5.77 planned changes and
    0.243 failures, $501 at $49 and $900, worked out."""
    out = quick_forecast({"start": START, "running": {"hours": 12, "per": "week"},
                          "work": {"name": "Replace spark plug", "every": 100, "effect": "replaces", "cost_each": 49},
                          "part": {**PLUG, "age": 0, "cost_if_fails": 900}})
    plan, fail = _line(out, "task"), _line(out, "failure")
    assert plan["replaces"] and plan["number"] == "worked out"
    assert plan["times"]["expected"] == pytest.approx(5.77, abs=0.005)
    assert fail["times"]["expected"] == pytest.approx(0.243, abs=0.001)
    assert out["totals"]["cost"]["expected"] == pytest.approx(501, abs=1)
    # #1178 (RLS-J03): By period, Times done is the planned replacements, not 0 every period:
    # the periods add up to the line's 5.77.
    assert sum(r["work"] for r in out["rows"]) == pytest.approx(5.77, abs=0.005)
    assert all(r["work"] == r["planned"] for r in out["rows"])


def test_three_bearings_agree_with_the_lines():
    """3.4 without the inspection: three bearings 900 h old, 626 h: 1.65 failures (0 to 3), a 90% chance of
    at least one (10% of none), $1,486 at $900: the same as the lines by owner give."""
    bearing = {"distribution_id": "weibull", "unit": "hours", "name": "Spindle bearing",
               "params": [{"name": "alpha", "value": 1537}, {"name": "beta", "value": 3.04}]}
    out = quick_forecast({"start": START, "units": 3, "running": {"hours": 12, "per": "week"},
                          "part": {**bearing, "age": 900, "cost_if_fails": 900}})
    fail = _line(out, "failure")
    assert fail["times"]["expected"] == pytest.approx(1.65, abs=0.005) and fail["times"]["interval"] == [0, 3]
    assert out["probability_any"] == pytest.approx(0.90, abs=0.005)
    assert sum(r["failures"] for r in out["rows"]) == pytest.approx(fail["times"]["expected"], rel=1e-6)


@pytest.mark.parametrize("body, words", [
    ({}, "at least one"),
    ({"work": {"name": "x"}}, "how often"),
    ({"work": {"every": 5, "unit": "fortnights"}}, "hours, days"),
    ({"work": {"every": 100, "effect": "replaces"}}, "needs a part"),
    ({"part": {**ENGINE}}, "how old"),
    ({"running": {"hours": 30, "per": "day"}, "work": {"every": 5}}, "more than 24"),
    ({"months": 7, "work": {"every": 5}}, "12, 24, 36 or 60"),
])
def test_what_it_refuses_says_what_to_do(body, words):
    with pytest.raises(FleetValidationError, match=words):
        quick_forecast(body)


def test_rest_and_mcp_twins(env):  # noqa: F811
    body = {"start": START, "running": {"hours": 20, "per": "day"}, "work": {"name": "Change engine oil", "every": 250}}
    v1 = env.post("/api/v1/analyse/forecast", body)
    assert v1.status_code == 200, v1.text
    assert _line(v1.json(), "task")["times"]["expected"] == 29
    # A saved model by id, as the other calculators take it.
    bad = env.post("/api/v1/analyse/forecast", {**body, "model_id": "nope", "part": {"age": 10}})
    assert bad.status_code >= 400 and "Model not found" in bad.text
    # Pro over MCP and REST, like analyse fleet_forecast (the app's tool keeps today's rule).
    from backend import mcp_server

    assert "analyse.forecast" in mcp_server.PRO_ONLY_TOOLS


def test_the_app_route(api):  # noqa: F811
    body = {"start": START, "running": {"hours": 20, "per": "day"}, "work": {"name": "Change engine oil", "every": 250}}
    r = api.post("/api/fleet/quick-forecast", json=body)
    assert r.status_code == 200, r.text
    assert _line(r.json(), "task")["times"]["expected"] == 29 and r.json()["saved"] is False
    assert api.post("/api/fleet/quick-forecast", json={}).status_code == 422


def test_work_that_keeps_its_schedule_is_block_replacement():
    """3.3, keep: plugs every 100 h on the schedule, failures or not: 6 planned changes, 0.241 failures, $511."""
    out = quick_forecast({"start": START, "running": {"hours": 12, "per": "week"},
                          "work": {"name": "Replace spark plug", "every": 100, "effect": "replaces", "cost_each": 49,
                                   "on_replace": "keep"},
                          "part": {**PLUG, "age": 0, "cost_if_fails": 900}})
    plan, fail = _line(out, "task"), _line(out, "failure")
    assert plan["times"]["expected"] == pytest.approx(6.0, abs=0.001) and plan["times"]["interval"] == [6, 6]
    assert fail["times"]["expected"] == pytest.approx(0.241, abs=0.001)
    assert out["totals"]["cost"]["expected"] == pytest.approx(511, abs=1)
    assert any("block replacement" in n for n in out["notes"])


def test_supporting_work_stretched_and_its_worth():
    """4.5 in the quick tool: the oil change keeps the engine on its life (× 2.5 if not changed). Stretched to
    500 h: 0.957 failures (× 1.75 on average), 14 changes; its worth: avoids about 0.45 failures, $81,000 a
    year, for $16,313. Nothing is saved."""
    out = quick_forecast({"start": START, "running": {"hours": 20, "per": "day"},
                          "work": {"name": "Change engine oil", "every": 250, "effect": "supports", "impact_k": 2.5,
                                   "cost_each": 562.5, "whatif": {"interval": 500}},
                          "part": {**ENGINE, "age": 9000, "cost_if_fails": 180000}})
    assert _line(out, "failure")["times"]["expected"] == pytest.approx(0.688, abs=0.002)
    alt = out["whatif"]
    assert alt["ratio"]["mult"] == pytest.approx(1.75) and not alt["approximate"]
    assert next(x for x in alt["lines"] if x["owner_kind"] == "failure")["times"]["expected"] == pytest.approx(0.957, abs=0.003)
    assert next(x for x in alt["lines"] if x["owner_kind"] == "task")["times"]["expected"] == 14
    w = out["worth"]
    assert w["avoids_failures"] == pytest.approx(0.451, abs=0.005) and w["costs"] == pytest.approx(16312.5)
    assert w["words"].startswith("Worth: avoids about $81")
    # Dropped: the work's line goes, the engine at × 2.5.
    dropped = quick_forecast({"start": START, "running": {"hours": 20, "per": "day"},
                              "work": {"name": "Change engine oil", "every": 250, "effect": "supports", "impact_k": 2.5,
                                       "whatif": {"drop": True}},
                              "part": {**ENGINE, "age": 9000, "cost_if_fails": 180000}})
    assert [x["owner_kind"] for x in dropped["whatif"]["lines"]] == ["failure"]
    assert dropped["whatif"]["lines"][0]["times"]["expected"] == pytest.approx(1.139, abs=0.003)


# ---- a window in days, operating hours or the part's own unit (spares by landings) -------------------

BRAKE = {"distribution_id": "weibull", "params": [{"name": "alpha", "value": 300}, {"name": "beta", "value": 3}],
         "unit": "landings", "name": "Brake"}
BRAKE_AGES = [220, 40, 180, 260, 90, 150, 10, 200]


def _renewals_from_age(age: float, window: float, h: float = 0.25) -> float:
    """Expected renewals in ``window`` for a Weibull(300, 3) part now ``age`` old, replaced as new at each
    failure: M_a(w) = F_a(w) + ∫ m(w - s) dF_a(s), with m the renewal function from new (m = F + m * dF),
    on a grid of step h. Worked here independently of the app's engine."""
    import numpy as np

    t = np.arange(0.0, window + h / 2, h)
    F = 1.0 - np.exp(-(t / 300.0) ** 3)
    dF = np.diff(F)
    m = np.zeros_like(t)
    for k in range(1, len(t)):
        m[k] = F[k] + float(np.dot(m[k - 1::-1][:k], dF[:k]))
    s0 = math.exp(-(age / 300.0) ** 3)
    Fa = 1.0 - np.exp(-((age + t) / 300.0) ** 3) / s0
    dFa = np.diff(Fa)
    return float(Fa[-1] + np.dot(m[-2::-1], dFa))


def test_brake_spares_for_a_window_counted_in_landings():
    """Eight brakes (Weibull 300 landings, shape 3) at their wear today, a deployment of 300 landings each at
    5 landings a day: 300 landings is 60 days, said; 8.92 brake changes expected (the renewal equation from
    each age, worked here: 8.920); 11 to hold for a 95% chance of not running out over the 60 days."""

    part = {**BRAKE, "ages": BRAKE_AGES, "use_per_day": 5}
    out = quick_forecast({"start": "2026-12-01", "window": {"value": 300, "unit": "landings"}, "part": part,
                          "spares": {"service_level": 0.95, "lead_time": 60}})
    w = out["window"]
    assert w["unit"] == "landings" and w["days"] == 60 and w["text"] == "the next 300 landings (60 days)"
    assert w["conversion"] == "300 landings at 5 landings a day (each unit) is 60 days on the calendar."
    assert out["notes"][0] == f"The window: {w['conversion']}"
    assert out["period_label"] == "days" and out["periods"] == 60 and out["end"] == "2027-01-29"
    hand = sum(_renewals_from_age(a, 300.0) for a in BRAKE_AGES)
    assert hand == pytest.approx(8.920, abs=0.005)
    fail = _line(out, "failure")
    assert fail["times"]["expected"] == pytest.approx(hand, abs=0.01)
    assert out["part"]["spares"]["hold"] == 11
    # The same window in days gives the same answer; from new it would be far fewer (5.38).
    days = quick_forecast({"start": "2026-12-01", "window": {"value": 60, "unit": "days"}, "part": part})
    assert _line(days, "failure")["times"]["expected"] == pytest.approx(fail["times"]["expected"], rel=1e-9)
    assert days["window"]["conversion"] is None and days["window"]["text"] == "the next 60 days"
    new = quick_forecast({"start": "2026-12-01", "window": {"value": 300, "unit": "landings"},
                          "part": {**part, "ages": [0] * 8}})
    assert _line(new, "failure")["times"]["expected"] == pytest.approx(8 * _renewals_from_age(0.0, 300.0), abs=0.01)
    assert _line(new, "failure")["times"]["expected"] == pytest.approx(5.38, abs=0.01)


def test_a_window_in_use_with_no_rate_is_refused_never_assumed():
    part = {**BRAKE, "ages": BRAKE_AGES}
    with pytest.raises(FleetValidationError, match="landings a unit adds a day.*isn't assumed"):
        quick_forecast({"window": {"value": 300, "unit": "landings"}, "part": part})
    # Operating hours with no running hours given: refused (the default "all the time" isn't used for it).
    with pytest.raises(FleetValidationError, match="operating hours needs how many hours a unit runs"):
        quick_forecast({"window": {"value": 500, "unit": "hours"}, "part": {**ENGINE, "age": 0}})
    with pytest.raises(FleetValidationError, match="days, weeks, months, years or operating hours, or the part's own"):
        quick_forecast({"window": {"value": 300, "unit": "cycles"}, "part": {**part, "use_per_day": 5}})
    with pytest.raises(FleetValidationError, match="from 1 day to 10 years"):
        quick_forecast({"window": {"value": 20, "unit": "years"}, "part": {**ENGINE, "age": 0}})


def test_a_window_in_operating_hours_goes_on_the_calendar_at_the_running_hours():
    """500 operating hours at 10 h a day is 50 days: the engine's failures over 500 h of running from 9,000 h,
    exactly F(9,500 | 9,000) plus the (negligible) chance of a second, and the same as a 50-day window."""
    out = quick_forecast({"start": START, "running": {"hours": 10, "per": "day"},
                          "window": {"value": 500, "unit": "hours"}, "part": {**ENGINE, "age": 9000}})
    assert out["window"]["days"] == 50 and out["window"]["unit"] == "operating hours"
    assert out["window"]["conversion"] == "500 operating hours at 10 h a day is 50 days on the calendar."
    days = quick_forecast({"start": START, "running": {"hours": 10, "per": "day"},
                           "window": {"value": 50, "unit": "days"}, "part": {**ENGINE, "age": 9000}})
    assert _line(out, "failure")["times"]["expected"] == pytest.approx(_line(days, "failure")["times"]["expected"],
                                                                      rel=1e-9)
    once = 1 - math.exp(-((9500 / 14000) ** 2.2 - (9000 / 14000) ** 2.2))
    assert _line(out, "failure")["times"]["expected"] == pytest.approx(once, rel=2e-3)


def test_how_a_window_is_split():
    """Up to 92 whole days by day; whole weeks by week; whole months as before; anything else in equal
    periods of about a week, said."""
    part = {**ENGINE, "age": 0}
    six = quick_forecast({"start": START, "window": {"value": 6, "unit": "weeks"}, "part": part})
    assert (six["period_label"], six["periods"], six["end"]) == ("days", 42, "2027-01-04")
    year = quick_forecast({"start": START, "window": {"value": 52, "unit": "weeks"}, "part": part})
    assert (year["period_label"], year["periods"]) == ("weeks", 52)
    months = quick_forecast({"start": START, "window": {"value": 18, "unit": "months"}, "part": part})
    assert (months["period_label"], months["periods"], months["months"]) == ("months", 18, 18)
    odd = quick_forecast({"start": START, "running": {"hours": 8, "per": "day"},
                          "window": {"value": 500, "unit": "hours"}, "part": part})
    assert odd["window"]["days"] == 62.5 and odd["period_label"] == "periods" and odd["periods"] == 9
    assert odd["period_days"] == pytest.approx(62.5 / 9) and odd["end"] == "2027-01-25"
    assert any(n.startswith("Split into 9 equal periods of 6.94444 days") for n in odd["notes"])
    # The four month presets are unchanged.
    assert quick_forecast({"start": START, "months": 12, "part": part})["window"] is None


def test_the_chance_of_passing_a_budget_is_worked_out():
    """Gap 2.6 (decision 005 Q6): the oil changes and the engine against a budget. The oil is certain ($16,312.50),
    so a budget of $100,000 is passed only with an engine failure: its chance is the chance of one or more."""
    body = {"start": START, "running": {"hours": 20, "per": "day"},
            "work": {"name": "Change engine oil", "every": 250, "hours_each": 1.5, "cost_each": 562.5},
            "part": {**ENGINE, "age": 9000, "cost_if_fails": 180000, "hours_if_fails": 60}}
    out = quick_forecast({**body, "budget": 100000})
    b = out["totals"]["cost"]["budget"]
    assert b["amount"] == 100000 and b["method"] == "worked out"
    assert b["chance_above"] == pytest.approx(_line(out, "failure")["times"]["probability"], abs=1e-3)
    # Two failures ($376,312.50) pass $300,000; a budget under the oil alone is always passed.
    two = quick_forecast({**body, "budget": 300000})["totals"]["cost"]["budget"]["chance_above"]
    assert 0 < two < b["chance_above"]
    assert quick_forecast({**body, "budget": 10000})["totals"]["cost"]["budget"]["chance_above"] == 1.0
    # No budget, nothing said; a total with a gap gives no chance.
    assert "budget" not in quick_forecast(body)["totals"]["cost"]
    gap = quick_forecast({**body, "part": {**ENGINE, "age": 9000}, "budget": 100000})["totals"]["cost"]["budget"]
    assert gap["chance_above"] is None and "leaves costs out" in gap["note"]
    with pytest.raises(FleetValidationError, match="budget"):
        quick_forecast({**body, "budget": -5})


def test_a_lead_time_keeps_its_period_when_the_window_changes():
    """SPC-J02: three gearboxes (MTBF 15 years), a 26-week lead time. With a 26-week window it's hold 1
    and a 9.5% chance of running out with none (1 − e^(−3 × 0.5 / 15)). A 10-year window is counted in
    quarters: the 26 weeks typed are converted (1.993 quarters), not read as 26 quarters, which gave
    hold 3 and 73%."""
    gearbox = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 15}],
               "unit": "years", "name": "Gearbox", "ages": [0, 0, 0]}
    hand = 1 - math.exp(-3 * 0.5 / 15)
    weeks = quick_forecast({"start": "2026-12-06", "window": {"value": 26, "unit": "weeks"}, "part": gearbox,
                            "spares": {"service_level": 0.95, "lead_time": 26, "time_unit": "weeks"}})
    years = quick_forecast({"start": "2026-12-06", "window": {"value": 10, "unit": "years"}, "part": gearbox,
                            "spares": {"service_level": 0.95, "lead_time": 26, "time_unit": "weeks"}})
    assert weeks["period_label"] == "weeks" and years["period_label"] == "quarters"
    for out in (weeks, years):
        sp = out["part"]["spares"]
        assert sp["hold"] == 1
        assert sp["risk_curve"][0][1] == pytest.approx(hand, abs=0.01)
    assert years["part"]["spares"]["lead_time"] == pytest.approx(26 * 7 / 91.3125)


@pytest.mark.parametrize("window", [(26, "weeks"), (12, "months"), (60, "days"), (5000, "operating hours"), (10, "years")])
def test_each_length_of_time_keeps_its_own_unit_whatever_the_window(window):
    """Four pumps running all the time, MTBF 6,000 h: 20 weeks to arrive and stock reviewed every 7 days is
    147 days, so Poisson with mean 4 x 147 x 24 / 6000 in every window. In days it was refused before
    ("must be from 0 to 120")."""
    pump = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 1 / 6000}],
            "unit": "hours", "name": "Pump", "ages": [0, 0, 0, 0]}
    mean = 4 * 147 * 24 / 6000
    more_than = lambda n: 1 - math.exp(-mean) * sum(mean**k / math.factorial(k) for k in range(n + 1))  # noqa: E731
    ask = {"start": "2026-12-06", "running": {"all_the_time": True}, "part": pump,
           "window": {"value": window[0], "unit": window[1]}}
    sp = quick_forecast({**ask, "spares": {"service_level": 0.95, "lead_time": 20, "lead_time_unit": "weeks",
                                           "review": 7, "review_unit": "days"}})["part"]["spares"]
    assert more_than(5) < 0.05 < more_than(4) and sp["hold"] == 5
    assert sp["risk_curve"][3][1] == pytest.approx(more_than(3), abs=1e-6)
    with pytest.raises(FleetValidationError, match="The repair turnaround can be up to 3 years"):
        quick_forecast({**ask, "spares": {"repairable": True, "turnaround": 1200, "turnaround_unit": "days"}})
