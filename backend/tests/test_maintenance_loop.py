"""Reliafy Maintenance: the records refit a class's non-repairable model, and the model
proposes task intervals that someone accepts or rejects."""

from datetime import date, timedelta

import mongomock
import pytest

from backend.maintenance import loop
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.tests.rcm_tree import position_with_rcm

ORG = "user-l"


def _ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


class _Rcm:
    name = "Pump"
    functions = [{"id": "f", "text": "Pump water", "failures": [{"id": "ff", "text": "No flow", "modes": [
        {"id": "m1", "text": "Bearing worn", "consequence": "operational",
         "decision": {"outcome": "fixed_interval", "interval": 24, "interval_unit": "months",
                      "task": "Replace bearings"}}]}]}]


@pytest.fixture()
def setup():
    db = mongomock.MongoClient()["loop"]
    m = Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")
    # Three pumps of one class, each with a history of wear-out failures.
    lives = [[700, 760, 820], [690, 840, 780], [730, 800]]
    for i, history in enumerate(lives):
        pos = position_with_rcm(m, _Rcm.functions, _Rcm.name)["position"]
        m.update_position(pos["id"], name=f"Pump {i + 1}", position_class="Centrifugal pump")
        day = 3000
        fm = pos["failure_modes"][0]["id"]
        m.fit(pos["id"], new_item={"name": f"Pump {i + 1}.0"}, on=_ago(day))
        for n, life in enumerate(history):
            day -= life
            wo = m.open_work_order(pos["id"], "Seized")
            m.close_work_order(wo["id"], [{"kind": "replace", "failure_mode_id": fm,
                                           "new_item": {"name": f"Pump {i + 1}.{n + 1}"}}], on=_ago(day))
    return m, db


def test_fit_proposes_an_interval_and_accepting_applies_it(setup):
    m, db = setup
    with pytest.raises(Invalid):
        loop.propose(m, "Centrifugal pump")  # no model yet
    m.set_class_costs("Centrifugal pump", planned_cost=400, failure_cost=4000)
    out = loop.fit_class_model(m, db, "Centrifugal pump")
    assert out["model"]["failures"] == 8 and out["model"]["distribution"] == "weibull"
    assert db.models.find_one({"_id": out["model"]["model_id"]})  # a normal saved model
    assert len(out["proposals"]) == 3
    pr = out["proposals"][0]
    assert pr["kind"] == "interval" and pr["proposed"]["unit"] == "months"
    assert pr["proposed"]["interval"] < 24
    # Labelled values only (no "wear-out", no "% below running to failure" sentence).
    assert "shape β" in pr["reason"] and "wear-out" not in pr["reason"]
    assert "Cost rate at that age:" in pr["reason"] and "run to failure:" in pr["reason"]
    assert "per day" in pr["reason"] and "difference: −" in pr["reason"]
    assert "below running to failure" not in pr["reason"]
    # Each names the position it's on, with the way down to it.
    listed = m.proposals("pending")
    assert all(p["position"]["path"].endswith(p["position"]["name"]) for p in listed)
    assert len({p["position"]["path"] for p in listed}) == 3
    assert loop.propose(m, "Centrifugal pump") == []  # nothing new to propose
    accepted = m.decide_proposal(pr["id"], accept=True)
    assert accepted["status"] == "accepted"
    task = m.explain_task(pr["task"]["id"])
    assert task["task"]["interval"] == pr["proposed"]["interval"]
    assert any(h["type"] == "task.updated" for h in task["history"])
    with pytest.raises(Invalid):
        m.decide_proposal(pr["id"], accept=False)


def test_too_few_failures_and_bad_costs_are_refused(setup):
    m, db = setup
    with pytest.raises(Invalid):
        m.set_class_costs("Centrifugal pump", planned_cost=500, failure_cost=100)
    lone = m.create_position("Lonely pump", position_class="Spare pump")
    m.fit(lone["id"], new_item={"name": "P"}, on=_ago(100))
    with pytest.raises(Invalid):
        loop.fit_class_model(m, db, "Spare pump")


def test_refit_stale_runs_only_when_there_are_new_failures(setup):
    m, db = setup
    m.set_class_costs("Centrifugal pump", planned_cost=400, failure_cost=4000)
    loop.fit_class_model(m, db, "Centrifugal pump")
    assert loop.refit_stale(m, db) == []
    pos = next(p for p in m.tree() if p["name"] == "Pump 3")
    full = m.position(pos["id"])
    wo = m.open_work_order(pos["id"], "Seized again")
    m.close_work_order(wo["id"], [{"kind": "replace", "failure_mode_id": full["failure_modes"][0]["id"],
                                   "new_item": {"name": "Pump 3.9"}}])
    assert loop.refit_stale(m, db) == ["Centrifugal pump"]


def test_economics_compare_the_plan_best_and_run_to_failure(setup):
    m, db = setup
    with pytest.raises(Invalid):
        loop.economics(m, "Centrifugal pump")  # no model yet
    m.set_class_costs("Centrifugal pump", planned_cost=400, failure_cost=4000)
    loop.fit_class_model(m, db, "Centrifugal pump")
    out = loop.economics(m, "Centrifugal pump", interval=6, unit="months")
    plans = {o["plan"]: o for o in out["options"]}
    assert set(plans) == {"current plan", "best interval", "run to failure", "what if"}
    assert plans["best interval"]["per_year"] <= plans["current plan"]["per_year"] <= plans["run to failure"]["per_year"]
    assert out["cheapest"] == "best interval"
    assert plans["current plan"]["net_present_cost"] == pytest.approx(plans["current plan"]["per_year"] * 7.0236, rel=1e-3)


def test_one_failure_fits_an_exponential_but_nothing_with_two_parameters(setup):
    m, db = setup
    pos = m.create_position("Cooling pump", position_class="Single-failure pump")
    m.fit(pos["id"], new_item={"name": "P1"}, on=_ago(900))
    m.remove(pos["id"], on=_ago(300), failure_mode_text="Seal leaking")
    m.fit(pos["id"], new_item={"name": "P2"}, on=_ago(300))
    with pytest.raises(Invalid, match="fit distribution 'exponential'"):
        loop.fit_class_model(m, db, "Single-failure pump")  # weibull needs two
    out = loop.fit_class_model(m, db, "Single-failure pump", distribution="exponential")
    assert out["model"]["distribution"] == "exponential" and out["model"]["failures"] == 1


def test_a_class_model_is_a_saved_model_in_days_for_the_strategy_tools(setup):
    """The class's fitted model is offered in the Strategy tools' "Saved model"
    list (the owner's models), and carries its unit, days, so the replacement
    answer is in days (12 Nov review: it was retyped and read as hours)."""
    from backend.services import models as models_service
    from backend.services import strategy as strategy_service

    m, db = setup
    out = loop.fit_class_model(m, db, "Centrifugal pump")
    listed = {x.id: x for x in models_service.list_models(db, ORG)}
    model = listed[out["model"]["model_id"]]
    assert model.kind == "distribution"
    unit = model.results.get("unit") or (model.spec or {}).get("unit")
    assert str(unit).lower() == "days"
    params = [{"name": p["name"], "value": p["value"]} for p in model.results["params"]]
    res = strategy_service.optimal_replacement(model.distribution_id, params, 400, 4000, unit=unit)
    assert res["beneficial"] and " days" in res["recommendation"] and "hours" not in res["recommendation"]


def test_an_older_proposals_interpretation_sentences_are_read_without_them():
    """Proposals made before Dec 2026 carried verdicts; they're shown as labelled values only."""
    old = ("Weibull fit to 13 fitments (8 failures, 5 removed or still in service): shape β 2.76 (wear-out), "
           "characteristic life 581 days. With a planned replacement at 400 and a failure at 4,000, replacing "
           "every 228 days has the lowest long-run cost, 62% below running to failure.")
    got = loop.plain_reason(old)
    assert "(wear-out)" not in got and "below running to failure" not in got
    assert got.endswith("replacing every 228 days has the lowest long-run cost.")
    retire = ("Weibull fit to 4 fitments: shape β 0.90 (random failures), characteristic life 100 days. With these "
              "costs no replacement age beats replacing on failure: there's no wear-out to get ahead of. "
              "Consider running to failure.")
    got = loop.plain_reason(retire)
    assert "Consider" not in got and "wear-out" not in got and got.endswith("replacing on failure.")
