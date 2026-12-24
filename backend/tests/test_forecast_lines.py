"""A forecast as lines by owner (forecast plan step 2, Nov 2026): the plan's worked examples 3.1,
3.2 and 3.4 from records, through Open in › (forecast_lines.node_forecast). Every figure here is the
plan's (forecast-rules-2026-11, section 3), computed with SurPyval 0.29 and RePyability 0.20.

* 3.1: test the fire pump on the first Tuesday of every month, 1.5 h and $120: 12 times from 24 Nov
  2026 to 23 Nov 2027, 18 h, $1,440, certain; no failures line.
* 3.2: a haul truck at 20 h a day, its engine 9,000 h old (Weibull 14,000 h, 2.2); oil every 250 h
  at $562.50 and 1.5 h: 29 changes, $16,313; the engine 0.688 failures expected, 64% chance of one or
  more, 0 to 1, $123,840 at $180,000; in all $140,150 ($16,313 to $196,313).
* 3.4: three spindle bearings 900 h old (Weibull 1,537 h, 3.04), 12 h a week: greasing 12 times
  ($216, 2.4 h), inspecting 6 times ($135, 1.8 h), 1.65 bearing failures if nothing found them
  (0 to 3), 91.8% found in time: 1.52 finds (0 to 3) and 0.14 failures (0 to 1) at $900, $122. The
  follow-on's $160 isn't a record yet (plan step 4): its cost is listed as not counted, and the sum
  with it is checked on its own ($715, $351 to $1,411).
"""

from datetime import datetime, timezone

import mongomock
import pytest

from backend.maintenance import forecast_lines as fl
from backend.maintenance import position_models as pm
from backend.tests.test_maintenance_forecast_engine import _m, _rebuilds_the_same

TODAY = "2026-11-24"
ORG = "org-forecast-lines"


@pytest.fixture
def setting(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime.fromisoformat(TODAY).replace(hour=8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: TODAY
    db = mongomock.MongoClient()["forecast_lines"]
    return m, db, pm.fetcher(db, [ORG])


def _life(db, mid, name, alpha, beta):
    db.models.insert_one({"_id": mid, "id": mid, "name": name, "kind": "distribution", "distribution_id": "weibull",
                          "dataset_id": "ds-" + mid, "spec": {"unit": "hours"}, "status": "ready", "owner_id": ORG,
                          "created_at": datetime(2026, 1, 1), "updated_at": datetime(2026, 1, 1),
                          "results": {"distribution_id": "weibull", "unit": "hours",
                                      "params": [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}]}})


def _by(out, kind, owner=None):
    return next(x for x in out["lines"]["lines"] if x["kind"] == kind and (owner is None or x["owner"] == owner))


def test_3_1_a_calendar_task_with_no_model(setting):
    m, _db, fetch = setting
    pump = m.create_position("Fire pump")["id"]
    task = m.create_task(pump, "Test the fire pump", 1, "months",
                         rule={"kind": "monthly", "every": 1, "weekday": "Tuesday", "nth": 1})["id"]
    m.set_task_resources(task, {"labour": [{"trade": "Fitter", "people": 1, "hours": 1.5}]})
    m.set_task_cost(task, 120)
    out = fl.node_forecast(m, fetch, "position", pump, pump, 12)
    assert (out["start"], out["end"]) == ("2026-11-24", "2027-11-23")
    line = _by(out, "planned")
    assert line["number"] == "certain" and line["times"] == {"expected": 12, "interval": None}
    assert line["how_often"] == "the first Tuesday of every month"
    assert line["hours"]["expected"] == pytest.approx(18) and line["cost"]["expected"] == pytest.approx(1440)
    dates = next(t for t in out["tasks"] if t["id"] == task)["dates"]
    assert (dates[0], dates[-1]) == ("2026-12-01", "2027-11-02")
    assert not [x for x in out["lines"]["lines"] if x["owner_kind"] == "failure_mode"]
    cost = out["lines"]["totals"]["cost"]
    assert cost["expected"] == pytest.approx(1440) and cost["interval"] == [1440, 1440] and cost["known"]
    # The same from the task itself.
    one = fl.node_forecast(m, fetch, "task", task, pump, 12)
    assert _by(one, "planned")["times"]["expected"] == 12 and one["of"]["name"] == "Test the fire pump"


def test_3_2_the_oil_change_and_the_engine(setting):
    m, db, fetch = setting
    _life(db, "engine", "Engine life", 14000, 2.2)
    truck = m.create_position("Haul truck 7")["id"]
    m.fit(truck, new_item={"name": "Engine SN 1"}, on="2025-06-01")
    m.set_operating_plan(truck, {"background": {"kind": "rate", "amount": 20, "per": "day"}}, from_="2025-06-01")
    meter = m.add_point(truck, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-06-01")
    m.record_reading(meter, 9000, on=TODAY)
    worn = m.add_failure_mode(truck, "Engine worn out")["id"]
    m.set_mode_costs(worn, failure_cost=180000)
    pm.link_saved(m, db, [ORG], set(), truck, "model", "engine", [worn])
    oil = m.create_task(truck, "Change engine oil", 250, "hours")["id"]
    m.set_task_resources(oil, {"labour": [{"trade": "Mechanic", "people": 1, "hours": 1.5}]})
    m.set_task_cost(oil, 562.5)
    out = fl.node_forecast(m, fetch, "position", truck, truck, 12)
    lines = out["lines"]
    change = _by(out, "planned", "Change engine oil")
    assert change["times"]["expected"] == 29 and change["number"] == "certain"
    assert change["how_often"] == "every 250 hours"
    assert change["cost"]["expected"] == pytest.approx(16312.5) and change["hours"]["expected"] == pytest.approx(43.5)
    engine = _by(out, "corrective", "Engine worn out")
    assert engine["number"] == "worked out"
    assert engine["times"]["expected"] == pytest.approx(0.688, abs=0.002)
    assert engine["times"]["probability"] == pytest.approx(0.64, abs=0.005)
    assert engine["times"]["interval"] == [0, 1]
    assert engine["cost"]["expected"] == pytest.approx(123840, rel=0.003)
    # With no response if it fails, the hours to put a failure right are said unknown, never guessed.
    assert any("no response if it fails" in g["text"] for g in engine["gaps"])
    assert any(x["kind"] == "no_response" and "respond=failure" in x["link"] for x in lines["not_counted"])
    cost = lines["totals"]["cost"]
    assert cost["expected"] == pytest.approx(140150, rel=0.003)
    assert cost["interval"] == [pytest.approx(16312.5), pytest.approx(196312.5)] and cost["known"]
    assert cost["by_kind"]["planned"] == pytest.approx(16312.5)
    assert not lines["totals"]["hours"]["known"]

    # If it fails anyway: replace the engine, 60 h and $180,000 (plan step 3). The failure cost now comes
    # from it (the typed figure cleared), and the hours are counted: 41 h expected (0 to 60).
    m.set_mode_costs(worn, failure_cost=None)
    m.set_mode_response(worn, "failure", name="Replace the engine",
                        labour=[{"trade": "Mechanic", "people": 1, "hours": 60}], cost=180000,
                        spares=[{"name": "Engine", "qty": 1}])
    out = fl.node_forecast(m, fetch, "position", truck, truck, 12)
    engine = _by(out, "corrective", "Engine worn out")
    assert engine["response"]["name"] == "Replace the engine" and not engine["gaps"]
    assert engine["cost"]["expected"] == pytest.approx(123840, rel=0.003)
    assert engine["hours"]["expected"] == pytest.approx(41.3, abs=0.2)
    assert engine["spares"][0]["name"] == "Engine"
    hours = out["lines"]["totals"]["hours"]
    assert hours["known"] and hours["expected"] == pytest.approx(85, abs=0.5)
    assert hours["interval"] == [pytest.approx(43.5), pytest.approx(103.5)]
    assert "its corrective response's (Replace the engine)" in engine["cost"]["basis"]
    # A typed cost of a failure overrides the response's.
    m.set_mode_costs(worn, failure_cost=200000)
    typed = _by(fl.node_forecast(m, fetch, "position", truck, truck, 12), "corrective", "Engine worn out")
    assert typed["cost"]["expected"] == pytest.approx(0.688 * 200000, rel=0.003)
    assert "typed over its corrective response" in typed["cost"]["basis"]
    # The response is a task raised by the failure: never put on dates, never in the scheduled lines.
    assert [x["owner"] for x in out["lines"]["lines"] if x["kind"] == "planned"] == ["Change engine oil"]
    _rebuilds_the_same(m)


def _deck(m, db):
    _life(db, "spindle", "Spindle bearing life", 1537, 3.04)
    # Play shows 120 h before failure; one inspection spots it 90% of the time (assumed in the plan).
    db.strategy_analyses.insert_one({"_id": "pf", "id": "pf", "name": "Bearing play P-F", "owner_id": ORG,
                                     "kind": "on_condition_interval", "results": {},
                                     "inputs": {"pf_interval": 120, "pf_unit": "hours", "detection_probability": 0.9}})
    deck = m.create_position("Cutting deck")["id"]
    m.set_operating_plan(deck, {"background": {"kind": "rate", "amount": 12, "per": "week"}}, from_="2025-01-01")
    meter = m.add_point(deck, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-06-02")
    m.record_reading(meter, 900, on=TODAY)
    modes = []
    for k in (1, 2, 3):
        p = m.create_position(f"Spindle {k}", parent_id=deck)["id"]
        m.fit(p, new_item={"name": f"Bearing {k}"}, on="2025-06-02")
        fm = m.add_failure_mode(p, "Spindle bearing worn out")["id"]
        m.set_mode_costs(fm, failure_cost=900)
        pm.link_saved(m, db, [ORG], set(), p, "model", "spindle", [fm])
        modes.append(fm)
    m.set_trade_rate("Fitter", 75)
    grease = m.create_task(deck, "Grease deck spindles", 50, "hours")["id"]
    m.set_task_resources(grease, {"labour": [{"trade": "Fitter", "people": 1, "hours": 0.2}]})
    m.set_task_cost(grease, 18)
    insp = m.create_task(deck, "Inspect bearings for play", 100, "hours", outcome="on_condition",
                         failure_mode_ids=modes)["id"]
    m.set_task_resources(insp, {"labour": [{"trade": "Fitter", "people": 1, "hours": 0.3}]})
    m.set_task_cost(insp, 22.5)
    for fm in modes:
        m.decide_failure_mode(fm, "operational", {"outcome": "on_condition",
                                                  "evidence": {"type": "strategy_analysis", "id": "pf"}}, task_id=insp)
    # Greasing keeps the bearings on their life (assumed impact × 3 if not done; plan 4.6).
    m.set_task_support(grease, {"failure_mode_ids": [], "impact": {"form": "hazard_ratio", "k": 3},
                                "source": "assumed"})
    return deck, grease, insp, modes


def test_3_4_the_mower_deck_by_owner(setting):
    m, db, fetch = setting
    deck, grease, insp, modes = _deck(m, db)
    out = fl.node_forecast(m, fetch, "position", deck, deck, 12)
    lines = out["lines"]
    g, i = _by(out, "planned", "Grease deck spindles"), _by(out, "planned", "Inspect bearings for play")
    assert (g["times"]["expected"], g["hours"]["expected"], g["cost"]["expected"]) == (12, pytest.approx(2.4), 216)
    assert (i["times"]["expected"], i["hours"]["expected"], i["cost"]["expected"]) == (6, pytest.approx(1.8), 135)
    # A supporting task reads "keeps it on its life", never "restores 0%"; its count is unchanged.
    assert g["does"]["kind"] == "supports" and g["does"]["text"].startswith("Keeps it on its life")
    assert "92%" in i["does"]["text"]
    mode = _by(out, "failures", "Spindle bearing worn out")
    assert mode["times"]["expected"] == pytest.approx(1.65, abs=0.005) and mode["times"]["interval"] == [0, 3]
    assert mode["found_share"] == pytest.approx(0.918, abs=0.001) and len(mode["positions"]) == 3
    found = _by(out, "follow_on", "Spindle bearing worn out")
    missed = _by(out, "corrective", "Spindle bearing worn out")
    assert found["times"]["expected"] == pytest.approx(1.52, abs=0.01) and found["times"]["interval"] == [0, 3]
    assert missed["times"]["expected"] == pytest.approx(0.14, abs=0.01) and missed["times"]["interval"] == [0, 1]
    assert missed["cost"]["expected"] == pytest.approx(122, abs=1)
    assert found["cost"] is None
    assert any(x["kind"] == "no_follow_on" and "respond=found" in x["link"] for x in lines["not_counted"])
    cost = lines["totals"]["cost"]
    assert cost["by_kind"]["planned"] == pytest.approx(351) and cost["by_kind"]["corrective"] == pytest.approx(122, abs=1)
    assert not cost["known"] and cost["interval"][0] == pytest.approx(351)
    assert lines["totals"]["hours"]["expected"] == pytest.approx(4.2)
    # Spares: the like bearings, 1.65 (0 to 3), whoever's line they're on.
    assert lines["totals"]["spares"]["like_items"]["expected"] == pytest.approx(1.65, abs=0.005)
    assert lines["totals"]["spares"]["like_items"]["interval"] == [0, 3]


def test_3_4_with_its_follow_on_and_corrective_response(setting):
    """The plan's 3.4 in full, from records: found at an inspection, replace the bearing (1 h and an $85
    bearing, $160); missed, replace the spindle after it fails (4 h, $900 all in). Follow-on 1.52 finds,
    $242, 1.5 h; corrective 0.14 failures, $122, 0.5 h; the deck $715 ($351 to $1,411), 6.3 h (4.2 to 9.2)."""
    m, db, fetch = setting
    deck, _grease, _insp, modes = _deck(m, db)
    for fm in modes:
        m.set_mode_costs(fm, failure_cost=None)
        m.set_mode_response(fm, "found", name="Replace the bearing",
                            labour=[{"trade": "Fitter", "people": 1, "hours": 1}], cost=160,
                            spares=[{"name": "Spindle bearing", "qty": 1}])
        m.set_mode_response(fm, "failure", name="Replace the spindle",
                            labour=[{"trade": "Fitter", "people": 1, "hours": 4}], cost=900)
    assert m.mode_costs(modes[0])["has_check"]
    out = fl.node_forecast(m, fetch, "position", deck, deck, 12)
    lines = out["lines"]
    found = _by(out, "follow_on", "Spindle bearing worn out")
    missed = _by(out, "corrective", "Spindle bearing worn out")
    assert found["response"]["name"] == "Replace the bearing" and not found["gaps"]
    assert found["cost"]["expected"] == pytest.approx(242, abs=1) and found["hours"]["expected"] == pytest.approx(1.5, abs=0.02)
    assert found["spares"][0] == {"name": "Spindle bearing", "part_id": None, "expected": pytest.approx(1.514, abs=0.002)}
    assert missed["cost"]["expected"] == pytest.approx(122, abs=1) and missed["hours"]["expected"] == pytest.approx(0.54, abs=0.01)
    cost, hours = lines["totals"]["cost"], lines["totals"]["hours"]
    assert cost["known"] and cost["expected"] == pytest.approx(715, abs=2)
    assert cost["interval"] == [pytest.approx(351), pytest.approx(1411)]
    assert cost["by_kind"]["follow_on"] == pytest.approx(242, abs=1)
    assert hours["known"] and hours["expected"] == pytest.approx(6.3, abs=0.05)
    assert hours["interval"] == [pytest.approx(4.2), pytest.approx(9.2)]
    assert not [x for x in lines["not_counted"] if x["kind"] in ("no_follow_on", "no_response")]


def test_3_4_the_sum_with_a_follow_on():
    """With the follow-on at $160 (plan step 4), the deck's total: $715 expected, $351 to $1,411 (90%
    two-sided), from the three bearings' count (10%, 34%, 40%, 16% for 0 to 3) and 91.8% found."""
    pmf = [0.10, 0.34, 0.40, 0.16]
    got = fl._chance_sum([(pmf, 0.918, 900.0, 160.0)])
    assert 351 + got["expected"] == pytest.approx(715, abs=8)
    assert [351 + x for x in got["interval"]] == [351, 1411]
    # And the hours: 4.2 planned, 1 h a find and 4 h a failure: 4.2 to 9.2.
    hours = fl._chance_sum([(pmf, 0.918, 4.0, 1.0)])
    assert [4.2 + x for x in hours["interval"]] == [pytest.approx(4.2), pytest.approx(9.2)]


def test_gaps_are_listed_with_their_fix(setting):
    """No cost of a failure: the failures are counted, their cost is unknown and the total is the known
    total; a fitted position with no life model says its failures aren't forecast."""
    m, db, fetch = setting
    deck, _g, _i, modes = _deck(m, db)
    m.set_mode_costs(modes[0], failure_cost=None)
    belt = m.create_position("Deck belt", parent_id=deck)["id"]
    m.fit(belt, new_item={"name": "Belt 1"}, on="2025-06-02")
    out = fl.node_forecast(m, fetch, "position", deck, deck, 12)
    texts = [x["text"] for x in out["lines"]["not_counted"]]
    assert "Deck belt: no life model, so its failures are not forecast" in texts
    assert any("no response if it fails, so the hours and cost to put a failure right are unknown; its "
               "spares count a like item for each failure" in t
               for t in texts)
    no_cost = [x for x in out["lines"]["lines"] if x["kind"] == "corrective" and x["cost"] is None]
    assert no_cost and no_cost[0]["times"]["expected"] > 0
    assert any("no cost of a failure" in t for t in out["lines"]["totals"]["cost"]["leaves_out"])


def test_a_package_and_a_bad_horizon(setting):
    m, db, fetch = setting
    deck, grease, insp, _modes = _deck(m, db)
    pkg = m.create_package("Deck service", position_id=deck, every=50, unit="hours", tasks=[grease])["id"]
    out = fl.node_forecast(m, fetch, "package", pkg, deck, 12)
    assert [x["owner"] for x in out["lines"]["lines"] if x["kind"] == "planned"] == ["Grease deck spindles"]
    assert out["of"] == {"kind": "package", "id": pkg, "name": "Deck service", "months": 12, "window": None,
                         "period": "month", "start": "2026-11-24", "end": "2027-11-23", "starts_later": False,
                         "span_text": None}
    with pytest.raises(Exception, match="12, 24, 36 or 60"):
        fl.node_forecast(m, fetch, "position", deck, deck, 7)


def test_the_route_and_the_mcp_twin(api):  # noqa: F811
    M = "/api/maintenance"
    pump = api.post(f"{M}/positions", json={"name": "Fire pump"}).json()
    task = api.post(f"{M}/positions/{pump['id']}/tasks", json={"name": "Test the fire pump", "interval": 1,
                                        "unit": "months"}).json()
    r = api.get(f"{M}/positions/{pump['id']}/forecast-lines?months=12")
    assert r.status_code == 200, r.text
    assert [x["owner"] for x in r.json()["lines"]["lines"]] == ["Test the fire pump"]
    t = api.get(f"{M}/tasks/{task['id']}/forecast-lines")
    assert t.status_code == 200 and t.json()["of"]["kind"] == "task"
    assert api.get(f"{M}/things/{pump['id']}/forecast-lines").status_code == 404
    assert api.get(f"{M}/positions/{pump['id']}/forecast-lines?months=7").status_code >= 400
    # A window of 60 days, or operating hours (refused here: no duty or hours readings).
    w = api.get(f"{M}/positions/{pump['id']}/forecast-lines?window=60&window_unit=days")
    assert w.status_code == 200 and w.json()["of"]["window"]["days"] == 60
    assert api.get(f"{M}/positions/{pump['id']}/forecast-lines?window=500&window_unit=hours").status_code >= 400
    # The MCP twin (maintenance get.forecast with months): the same lines.
    from backend.maintenance import mcp_tools

    assert {"months", "window", "start"} <= set(mcp_tools.GET_KINDS["forecast"][1].split())
    # A window that starts later; one in the past is refused.
    later = api.get(f"{M}/positions/{pump['id']}/forecast-lines?window=14&window_unit=days&start=2030-01-07")
    assert later.status_code == 200, later.text
    assert (later.json()["start"], later.json()["end"]) == ("2030-01-07", "2030-01-20")
    assert later.json()["of"]["starts_later"] and later.json()["of"]["working_at_start"] is False
    then = api.get(f"{M}/positions/{pump['id']}/forecast-lines?window=14&window_unit=days&start=2030-01-07"
                   "&working_at_start=true")
    assert then.status_code == 200 and then.json()["of"]["working_at_start"] is True
    assert api.get(f"{M}/positions/{pump['id']}/forecast-lines?start=2000-01-01").status_code >= 400
    # An unsaved what-if operating plan beside it; nothing is saved.
    import json

    plan = json.dumps({"plan": {"background": {"kind": "continuous"}}})
    alt = api.get(f"{M}/positions/{pump['id']}/forecast-lines", params={"plan_whatif": plan})
    assert alt.status_code == 200, alt.text
    assert alt.json()["plan_whatif"]["text"] and "nothing is written" in alt.json()["plan_whatif"]["note"]
    assert not api.get(f"{M}/positions/{pump['id']}/operating-plan").json()["own"]
    assert api.get(f"{M}/positions/{pump['id']}/forecast-lines?plan_whatif=nope").status_code == 422
    assert "plan_whatif" in mcp_tools.GET_KINDS["forecast"][1].split()


def _truck(m, db):
    """The haul truck of 3.2: 20 h a day, its engine 9,000 h old (Weibull 14,000 h, 2.2)."""
    _life(db, "engine", "Engine life", 14000, 2.2)
    truck = m.create_position("Haul truck 7")["id"]
    m.fit(truck, new_item={"name": "Engine SN 1"}, on="2025-06-01")
    m.set_operating_plan(truck, {"background": {"kind": "rate", "amount": 20, "per": "day"}}, from_="2025-06-01")
    meter = m.add_point(truck, "Hour meter", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-06-01")
    m.record_reading(meter, 9000, on=TODAY)
    worn = m.add_failure_mode(truck, "Engine worn out")["id"]
    pm.link_saved(m, db, [ORG], set(), truck, "model", "engine", [worn])
    return truck


def test_a_window_in_operating_hours_goes_on_dates_by_the_duty(setting):
    """500 operating hours at the truck's 20 h a day is 25 days: the window ends on 18 Dec 2026, said, and
    the engine's failures are its chance of failing in the next 500 h from 9,000 h,
    1 - R(9,500) / R(9,000) = 0.0569 (a second failure inside 500 h is negligible)."""
    import math

    m, db, fetch = setting
    truck = _truck(m, db)
    out = fl.node_forecast(m, fetch, "position", truck, truck, window={"value": 500, "unit": "hours"})
    w = out["of"]["window"]
    assert w["unit"] == "operating hours" and w["days"] == 25 and out["end"] == "2026-12-18"
    assert w["conversion"] == ("500 h ≈ 25 days at 20 h a day, so the window runs to the end of Fri 18 Dec 2026: Haul "
                               "truck 7's next 500 operating hours. Hours from the operating plan (About 20 hours a "
                               "day), anchored on the reading of 9,000 h on 24 Nov 2026.")
    assert w["text"] == "the next 500 operating hours (25 days)"
    assert out["of"]["months"] is None and out["of"]["period"] == "week"
    once = 1 - math.exp(-((9500 / 14000) ** 2.2 - (9000 / 14000) ** 2.2))
    assert _by(out, "corrective", "Engine worn out")["times"]["expected"] == pytest.approx(once, rel=0.01)
    # A window in days needs no rate.
    days = fl.node_forecast(m, fetch, "position", truck, truck, window={"value": 60, "unit": "days"})
    assert days["end"] == "2027-01-22" and days["of"]["window"]["conversion"] is None


@pytest.fixture
def first_of_december(monkeypatch):
    from backend.services import time_zones

    monkeypatch.setattr(time_zones, "_now", lambda: datetime(2026, 12, 1, 8, tzinfo=timezone.utc))
    m = _m(ORG)
    m.today = lambda: "2026-12-01"
    db = mongomock.MongoClient()["forecast_lines_dec"]
    return m, db, pm.fetcher(db, [ORG])


def _booster(m, db):
    """ANA-OPS-02's station: BP-1 runs about 4,000 h a year (a plan on the pump, its meter on the seal);
    BP-2 has no plan, its meter on the pump read 0 h on 2 Jun 2025 and 2,000 h today (3.66 h a day)."""
    _life(db, "seal", "Seal life", 8000, 1.4)
    ids = {}
    for k in ("1", "2"):
        pump = m.create_position(f"Booster pump BP-{k}")["id"]
        seal = m.create_position("Mechanical seal", parent_id=pump)["id"]
        m.fit(seal, new_item={"name": f"Seal BP-{k}"}, on="2025-06-02")
        meter = m.add_point(seal if k == "1" else pump, f"BP-{k} hours", kind="counter", unit="hours")["id"]
        m.record_reading(meter, 0, on="2025-06-02")
        m.record_reading(meter, 2000, on="2026-12-01")
        worn = m.add_failure_mode(seal, "Seal leaks")["id"]
        pm.link_saved(m, db, [ORG], set(), seal, "model", "seal", [worn])
        ids[f"bp{k}"], ids[f"s{k}"] = pump, seal
    m.set_operating_plan(ids["bp1"], {"background": {"kind": "rate", "amount": 4000, "per": "year"}}, from_="2026-12-01")
    return ids


def test_ana_ops_02_a_window_of_2000_operating_hours_on_the_readings_rate(first_of_december):
    """2,000 h at BP-2's readings' rate (2,000 h in the 547 days since 2 Jun 2025) is 547 days: the 2,000th
    hour comes at the end of 30 May 2028 (00:00 on 31 May), so the window's last day is 30 May, as 12 months
    from 1 Dec ends on 30 Nov. Said as the sum; never assumed at 24 h a day (83 days). Opened from the seal,
    the pump's meter gives the same. BP-1 at 4,000 h a year (10.96 h a day in 2027) ends on 1 Jun 2027."""
    m, db, fetch = first_of_december
    ids = _booster(m, db)
    for where in ("bp2", "s2"):
        out = fl.node_forecast(m, fetch, "position", ids[where], ids["bp2"], window={"value": 2000, "unit": "hours"})
        w = out["of"]["window"]
        assert (out["of"]["start"], out["of"]["end"], w["days"]) == ("2026-12-01", "2028-05-30", 547), where
        assert w["conversion"].startswith("2,000 h ≈ 547 days at 3.66 h a day, so the window runs to the end of "
                                          "Tue 30 May 2028")
        assert w["rate_per_day"] == pytest.approx(2000 / 547)
        assert "readings" in w["conversion"]
    one = fl.node_forecast(m, fetch, "position", ids["bp1"], ids["bp1"], window={"value": 2000, "unit": "hours"})
    assert one["of"]["end"] == "2027-06-01" and one["of"]["window"]["days"] == 183
    assert one["of"]["window"]["conversion"].startswith("2,000 h ≈ 183 days at 10.9 h a day")


def test_a_window_in_hours_with_no_duty_or_readings_is_refused(setting):
    m, _db, fetch = setting
    pump = m.create_position("Fire pump")["id"]
    m.create_task(pump, "Test the fire pump", 1, "months")
    with pytest.raises(Exception, match="no duty and no hours readings.*It isn't assumed"):
        fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 500, "unit": "hours"})
    with pytest.raises(Exception, match="days, weeks, months or operating hours"):
        fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 5, "unit": "landings"})
    with pytest.raises(Exception, match="whole number of months"):
        fl.node_forecast(m, fetch, "position", pump, pump, window={"value": 1.5, "unit": "months"})


from backend.tests.test_maintenance_rcm_api import api  # noqa: E402,F401,F811


def test_count_words_never_a_long_float():
    """The forecast's sentences say a count as its table does: "≈ 0" under 0.0005, one figure
    under 0.01, three figures above (never 6.79e-12 or 0.00000000000679)."""
    assert fl.count_words(6.79e-12) == "≈ 0"
    assert fl.count_words(0.0004) == "≈ 0"
    assert fl.count_words(0.00198) == "≈ 0.002"
    assert fl.count_words(0.271) == "0.271"
    assert fl.count_words(1234.5) == "1,230"
    assert fl.count_words(0) == "0"
    assert fl.count_words(None) == "—"


def test_a_failure_line_costs_the_same_dollar_as_the_forecast(setting):
    """#993: the corrective line's cost is the library's failures × the cost each, not the 4-figure
    rounded count × it (0.195 × $22,000 = $4,290 beside the forecast's $4,290.31)."""
    m, db, fetch = setting
    _life(db, "gear", "Gear life", 9000, 2.0)
    gb = m.create_position("Drive gearbox")["id"]
    m.fit(gb, new_item={"name": "GB 1"}, on="2025-02-03")
    m.set_operating_plan(gb, {"background": {"kind": "rate", "amount": 2088, "per": "year"}}, from_="2025-02-03")
    meter = m.add_point(gb, "Hours", kind="counter", unit="hours")["id"]
    m.record_reading(meter, 0, on="2025-02-03")
    m.record_reading(meter, 3088, on=TODAY)
    worn = m.add_failure_mode(gb, "Gears worn")["id"]
    m.set_mode_costs(worn, failure_cost=22000)
    pm.link_saved(m, db, [ORG], set(), gb, "model", "gear", [worn])
    out = fl.node_forecast(m, fetch, "position", gb, gb, 12)
    line = _by(out, "corrective")["cost"]["expected"]
    assert round(line) == round(out["totals"]["failure_cost"]) == round(out["lines"]["totals"]["cost"]["expected"])
    assert line == pytest.approx(out["totals"]["failure_cost"], abs=0.01)


def test_a_position_with_no_model_of_its_own_is_forecast_from_its_class_model(setting):
    """The model the Models tab shows for a position with none of its own is its class's: its spares
    forecast counts its failures from it (never "no life model"), says so, and says the class model is
    out of date when the class's records differ from those it was fitted on."""
    m, db, fetch = setting
    _life(db, "bearing-class", "Bearing (from maintenance records)", 800, 3.5)
    db.models.update_one({"_id": "bearing-class"}, {"$set": {"spec": {"unit": "days"}, "results.unit": "days"}})
    bearing = m.create_position("Head pulley bearing", position_class="Pulley bearing")["id"]
    m.fit(bearing, new_item={"name": "Bearing SN 1"}, on="2025-06-01")
    m._emit("class.model_fitted", {
        "id": __import__("backend.maintenance.service", fromlist=["class_id"]).class_id(ORG, "Pulley bearing"),
        "name": "Pulley bearing", "model_id": "bearing-class", "distribution": "weibull",
        "params": [{"name": "alpha", "value": 800}, {"name": "beta", "value": 3.5}], "unit": "days",
        "fitted_on": TODAY, "failures": 8, "suspensions": 5})
    out = fl.node_forecast(m, fetch, "position", bearing, bearing, 12)
    row = next(r for r in out["models"] if r["position"]["id"] == bearing)
    assert row["class_model"]["position_class"] == "Pulley bearing" and row["link_id"] is None
    assert "the class model of Pulley bearing" in row["rests_on"]
    # 541 days old today, a year ahead: 1 − R(906) / R(541) for Weibull 800, 3.5 is 0.725.
    assert row["probability"] == pytest.approx(0.725, abs=0.002)
    likes = out["lines"]["totals"]["spares"]["like_items"]
    assert likes is not None and likes["expected"] == pytest.approx(row["expected_failures"], rel=1e-3)
    assert not [x for x in out["lines"]["not_counted"] if x["kind"] == "no_life_model"]
    # Fitted on 8 failures and 5 suspensions; the records now hold none: out of date, said beside it.
    assert "Out of date" in (row.get("out_of_date") or "")
    assert any(s["kind"] == "model_out_of_date" for s in out["states"])
    # Its own model wins over the class's.
    _life(db, "own", "Own life", 900, 2.0)
    db.models.update_one({"_id": "own"}, {"$set": {"spec": {"unit": "days"}, "results.unit": "days"}})
    pm.link_saved(m, db, [ORG], set(), bearing, "model", "own", [])
    out = fl.node_forecast(m, fetch, "position", bearing, bearing, 12)
    row = next(r for r in out["models"] if r["position"]["id"] == bearing)
    assert row["link_id"] and not row.get("class_model")


def test_the_hold_names_its_positions_and_says_what_rests_on_24_h_a_day(setting):
    """Many positions on one saved life are one line under the life's name: it says which positions, by name or
    by the class they share. With no duty and no hours counter they're counted at 24 h a day: how many, and
    where to set a duty; one set on the asset covers everything inside it."""
    m, db, fetch = setting
    _life(db, "pulley", "PB-220 life", 30000, 1.0)
    _life(db, "gear", "GX-90 life", 60000, 1.0)
    line = m.create_position("Conveyor")["id"]
    pulleys = [m.create_position(f"Pulley bearing {i}", parent_id=line, position_class="Pulley bearing")["id"] for i in range(1, 5)]
    gears = [m.create_position("Gearbox", parent_id=line)["id"] for _ in range(2)]
    for pid, life in [*((p, "pulley") for p in pulleys), *((g, "gear") for g in gears)]:
        m.fit(pid, new_item={"name": f"Item {pid[:4]}", "part_number": "GX-90" if life == "gear" else pid[:4]}, on=TODAY)
        pm.link_saved(m, db, [ORG], set(), pid, "model", life, [])
    out = fl.node_forecast(m, fetch, "position", line, line, 12)
    hold = {x["name"]: x for x in out["lines"]["totals"]["spares"]["parts"]}
    assert hold["PB-220 life"]["where"] == "4 positions: Pulley bearing"
    # The part as the storeroom names it, and its number where every item fitted has the same.
    assert (hold["PB-220 life"]["part"], hold["PB-220 life"]["part_number"]) == ("Pulley bearing", None)
    assert (hold["GX-90 life"]["part"], hold["GX-90 life"]["part_number"]) == ("Gearbox", "GX-90")
    assert hold["GX-90 life"]["where"] == "2 positions: Gearbox"
    assert hold["PB-220 life"]["expected"] == pytest.approx(4 * 365 * 24 / 30000, rel=2e-3)
    assert (out["assumes_24h"]["lives"], out["assumes_24h"]["of"]) == (6, 6) and f"plan={line}" in out["assumes_24h"]["link"]
    # How they run is said as a fact beside the answer, with where to change it.
    assert [(w["text"], w["lives"]) for w in out["running"]["ways"]] == [("All the time, 24 h a day (no duty set)", 6)]
    assert out["running"]["of"] == 6 and out["running"]["link"] == out["assumes_24h"]["link"]
    m.set_operating_plan(line, {"background": {"kind": "rate", "amount": 8, "per": "day"}})
    out = fl.node_forecast(m, fetch, "position", line, line, 12)
    assert out["assumes_24h"] is None
    assert [(w["kind"], w["text"], w["lives"]) for w in out["running"]["ways"]] == [("plan", "About 8 hours a day", 6)]
    hold = {x["name"]: x for x in out["lines"]["totals"]["spares"]["parts"]}
    assert hold["PB-220 life"]["expected"] == pytest.approx(4 * 365 * 8 / 30000, rel=2e-3)
    # Three names or fewer are said; more with no class in common, the first three.
    three = [{"id": p, "name": f"Pulley bearing {i}"} for i, p in enumerate(pulleys[:3], 1)]
    assert fl.positions_words(m, three[:1]) == "Pulley bearing 1"
    assert fl.positions_words(m, three) == "3 positions: Pulley bearing 1, Pulley bearing 2, Pulley bearing 3"
    assert fl.positions_words(m, [*three, {"id": gears[0], "name": "Gearbox"}]) \
        == "4 positions: Pulley bearing 1, Pulley bearing 2, Pulley bearing 3 and 1 more"


def test_how_the_lives_run_is_said_each_way_it_differs(setting):
    """The hours an answer rests on: a duty as it was typed, an hours counter's own rate, all the time where nothing
    says; the most common first. A life on the calendar has none."""
    m, db, fetch = setting
    _life(db, "belt", "Belt life", 20000, 1.0)
    _life(db, "cal", "Hose life", 900, 2.0)
    db.models.update_one({"_id": "cal"}, {"$set": {"spec": {"unit": "days"}, "results.unit": "days"}})
    hall = m.create_position("Bottling hall")["id"]
    fans = [m.create_position(f"Fan {i}", parent_id=hall)["id"] for i in range(1, 5)]
    for pid in fans:
        m.fit(pid, new_item={"name": f"Belt {pid[:4]}"}, on=TODAY)
        pm.link_saved(m, db, [ORG], set(), pid, "model", "belt", [])
    m.set_operating_plan(fans[0], {"background": {"kind": "rate", "amount": 5200, "per": "year"}})
    out = fl.node_forecast(m, fetch, "position", hall, hall, 12)
    assert [(w["text"], w["lives"]) for w in out["running"]["ways"]] == [
        ("All the time, 24 h a day (no duty set)", 3), ("About 5,200 hours a year", 1)]
    assert out["assumes_24h"]["lives"] == 3
    # The answer is worked out on what it says: 5,200 hours against 8,760.
    by = {r["position"]["id"]: r["expected_failures"] for r in out["models"]}
    assert by[fans[0]] == pytest.approx(5200 / 20000, rel=0.01) and by[fans[1]] == pytest.approx(8760 / 20000, rel=0.01)
    hose = m.create_position("Hose", parent_id=hall)["id"]
    m.fit(hose, new_item={"name": "Hose 1"}, on=TODAY)
    pm.link_saved(m, db, [ORG], set(), hose, "model", "cal", [])
    alone = fl.node_forecast(m, fetch, "position", hose, hose, 12)
    assert alone["running"] is None and len(alone["models"]) == 1
