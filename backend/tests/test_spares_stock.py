"""Spares stock levels (#31): hold N for a service level over the lead time (plus
the review period), the reorder point, the risk at a given stock and a repairable
part's pool, read off a forecast's own demand distribution, for a position
class's spares (Maintenance) and a fleet's replacement part."""

from backend.maintenance import runtime as maintenance_runtime
import math

import mongomock
import numpy as np
import pytest
import surpyval
from scipy.stats import poisson

from backend.maintenance import forecast
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import fleet as fleet_service
from backend.services import spares
from backend.tests.test_maintenance_forecast import RATE, _model, _pumps
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

ORG = "user-s"


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


def _class_with_part(m, n=3, stock=1, lead=None, per_job=1, **part):
    """n pumps on exponential lives (a constant hazard: each position's failures,
    replacements included, are a Poisson process at RATE a day), one replacement
    part with ``stock`` in the store."""
    pids = _pumps(m, n)
    pid = m.create_part("P-1", "Pump", unit_cost=900)["id"]
    if stock:
        m.adjust_stock(pid, m.create_location("Store")["id"], stock)
    for p in pids:
        m.add_position_part(p, pid, "replacement", quantity=per_job)
    if lead is not None or part:
        m.update_part(pid, lead_time_days=lead, **part)
    _model(m, "Pump")
    return pid


def _stocking(m, **kwargs):
    return forecast.class_forecast(m, "Pump", **kwargs)["spares"][0]["stocking"]


# ---- the distribution --------------------------------------------------------------------

def test_quantiles_are_values_the_demand_takes():
    d = spares.Demand.from_samples([0, 0, 1, 1, 1, 2, 2, 3, 5, 9])
    assert d.quantile(0.5) == 1 and d.quantile(0.7) == 2 and d.quantile(0.9) == 5 and d.quantile(0.95) == 9
    assert d.quantile(0.5) == np.quantile([0, 0, 1, 1, 1, 2, 2, 3, 5, 9], 0.5, method="inverted_cdf")
    assert d.prob_short(2) == pytest.approx(0.3) and d.prob_short(1.5) == pytest.approx(0.5)
    assert d.expected_short(3) == pytest.approx((2 + 6) / 10) and d.mean == pytest.approx(2.4)
    exact = spares.Demand.from_pmf(spares.poisson_pmf(1.8))
    for level in (0.5, 0.9, 0.95, 0.99, 0.999):
        assert exact.quantile(level) == poisson.ppf(level, 1.8)
    assert exact.prob_short(2) == pytest.approx(poisson.sf(2, 1.8))
    assert spares.Demand.from_pmf(spares.poisson_pmf(1.8), per=2).quantile(0.95) == 2 * poisson.ppf(0.95, 1.8)
    curve = exact.curve()
    assert curve[0] == [0.0, pytest.approx(1 - math.exp(-1.8), abs=1e-6)] and curve[-1][1] < 0.001


def _read(curve, stock):
    """A stock's chance as the pages read it: the last level at or below it (``riskAt`` in sparesPlan.js)."""
    return [risk for level, risk in curve if level <= stock + 1e-9][-1]


def test_a_large_stocks_curve_gives_every_stock_its_own_chance():
    # It had every second level past 60, and read 60's chance at 61.
    demand = spares.Demand.from_pmf(spares.poisson_pmf(49.8))
    out = spares.answer(demand, demand, None, 0.95)
    assert out["hold"] == poisson.ppf(0.95, 49.8) == 62
    assert _read(out["risk_curve"], 62) == pytest.approx(poisson.sf(62, 49.8), abs=1e-6) and _read(out["risk_curve"], 62) < 0.05
    for stock in (0, 20, 45, 60, 61, 61.5, 63, 70):
        assert _read(out["risk_curve"], stock) == pytest.approx(poisson.sf(math.floor(stock), 49.8), abs=0.0011), stock
    # Parts that go two and a half at a time, and a simulated demand with gaps in it.
    kits = spares.Demand.from_pmf(spares.poisson_pmf(10.0), per=2.5)
    assert all(_read(kits.curve(), 2.5 * k) == pytest.approx(poisson.sf(k, 10.0), abs=1e-6) for k in range(20))
    runs = spares.Demand.from_samples(np.random.default_rng(3).poisson(80.0, 2000))
    assert all(_read(runs.curve(), k) == pytest.approx(runs.prob_short(k), abs=0.0011) for k in range(140))


def test_a_very_large_stocks_curve_is_thinned_but_not_at_the_stocks_the_page_names():
    demand = spares.Demand.from_pmf(spares.poisson_pmf(40_000.0))
    out = spares.answer(demand, demand, 39_800.0, 0.95)
    curve = out["risk_curve"]
    assert len(curve) < 500 and curve[0] == [0.0, 1.0] and curve[-1][1] < 0.0011
    for stock in (out["hold"] - 1, out["hold"], out["hold"] + 1, 39_801):
        assert _read(curve, stock) == pytest.approx(demand.prob_short(stock), abs=1e-6)
    assert _read(curve, 39_800) == pytest.approx(out["risk_at_stock"], abs=1e-6)


def test_a_poisson_binomial_count_is_exact():
    p = [0.1, 0.5, 0.9]
    pmf = spares.bernoulli_sum_pmfs([p])[0]
    want = [0.9 * 0.5 * 0.1, 0.1 * 0.5 * 0.1 + 0.9 * 0.5 * 0.1 + 0.9 * 0.5 * 0.9,
            0.1 * 0.5 * 0.1 + 0.1 * 0.5 * 0.9 + 0.9 * 0.5 * 0.9, 0.1 * 0.5 * 0.9]
    assert pmf[:4] == pytest.approx(want) and pmf.sum() == pytest.approx(1)


def test_nothing_to_hold_says_so_plainly():
    none = spares.answer(spares.Demand.from_samples([0] * 50), spares.Demand.from_samples([0] * 50), 2, 0.95)
    words = spares.sentence(none, 0.95, "the lead time (60 days)")
    assert none["hold"] == 0 and not none["below_reorder"]
    assert words == ("Hold 0: a 95% chance of no stock-out over the lead time (60 days). With 2 usable now, the "
                     "chance of running out is under 0.1%.")
    assert [spares.pct(p) for p in (0.31, 0.0125, 0.00147, 0.0004, 0)] == ["31%", "1.2%", "0.15%", "under 0.1%", "under 0.1%"]


def test_service_levels_and_durations_are_checked():
    assert spares.service_level(95) == 0.95 and spares.service_level("0.99") == 0.99
    assert spares.service_level(None) is None
    for bad in (0.2, 1, 101, "x"):
        with pytest.raises(spares.SparesError):
            spares.service_level(bad)
    with pytest.raises(spares.SparesError):
        spares.duration(-1, "lead time", 10)


# ---- a position class's spares ---------------------------------------------------------

def test_hold_matches_a_hand_computed_poisson_case(m):
    # Three positions at RATE a day: demand over a 60-day lead time is Poisson(1.8).
    _class_with_part(m, lead=60)
    st = _stocking(m)
    mu = 3 * RATE * 60
    assert st["lead_time_days"] == 60 and st["lead_time_basis"] == "part" and st["service_level"] == 0.95
    # P(D <= 3) = 0.891, P(D <= 4) = 0.964: hold 4 for 95%.
    assert st["hold"] == poisson.ppf(0.95, mu) == 4 and st["reorder_at"] == 4  # no review: one for one
    assert st["expected_demand"] == pytest.approx(mu, rel=0.05)
    assert st["risk_at_stock"] == pytest.approx(poisson.sf(1, mu), abs=0.03)
    # Short, a unit waiting for a spare failing no more: 0.778 by the closed form (it was 0.965, the
    # demand going on as if every waiting pump had been fixed), counted run by run in the simulation.
    assert st["expected_short"] == pytest.approx(spares.poisson_short(mu, 3, 1), abs=0.04)
    assert st["expected_short"] < sum((k - 1) * poisson.pmf(k, mu) for k in range(2, 40)) - 0.1
    assert st["waiting"]["units"] == 3 and st["waiting"]["exact"]
    assert st["to_order"] == 3 and st["below_reorder"]
    assert st["hold_cost"] == 3600 and st["to_order_cost"] == 2700
    assert st["summary"].startswith("Hold 4: a 95% chance of no stock-out over the lead time (60 days).")
    # P(D > 1) = 0.537; each position draws its own seeded stream (by its id), so the simulated chance moves
    # a little from one workspace to another.
    assert "one for one" in st["summary"] and f"is {st['risk_at_stock']:.0%}." in st["summary"]
    # The risk curve reads any stock: the same chance at 1 as risk_at_stock.
    assert dict((s, p) for s, p in st["risk_curve"])[1.0] == pytest.approx(st["risk_at_stock"])
    # Constant hazard: every period's window needs the same.
    assert {row["hold"] for row in st["per_period"]} <= {3.0, 4.0, 5.0} and len(st["per_period"]) == 12
    assert st["per_period"][0]["start"] == m.today()


def test_more_service_needs_more_stock(m):
    _class_with_part(m, lead=60)
    holds = [_stocking(m, service_level=sl)["hold"] for sl in (0.5, 0.8, 0.9, 0.95, 0.99, 0.999)]
    assert holds == sorted(holds) and holds[0] < holds[-1]
    risks = [r for _s, r in _stocking(m)["risk_curve"]]
    assert risks == sorted(risks, reverse=True)
    st = _stocking(m, service_level=98)  # a percentage
    assert st["service_level"] == 0.98 and st["service_level_basis"] == "request"
    assert st["hold"] == poisson.ppf(0.98, 1.8) == 5  # P(D <= 4) = 0.964, P(D <= 5) = 0.990


def test_a_longer_lead_time_or_review_needs_more(m):
    _class_with_part(m, lead=60)
    by_lead = [_stocking(m, lead_time_days=d) for d in (10, 30, 60, 120, 240)]
    assert [s["hold"] for s in by_lead] == sorted(s["hold"] for s in by_lead)
    for d, s in zip((10, 30, 60, 120, 240), by_lead):
        assert s["expected_demand"] == pytest.approx(3 * RATE * d, rel=0.08)
        assert s["lead_time_basis"] == "request"
    # The review period adds to the window hold covers; reorder at covers the lead time alone.
    both = _stocking(m, lead_time_days=30, review_days=30)
    assert both["window_days"] == 60 and both["hold"] == by_lead[2]["hold"]
    assert both["reorder_at"] == by_lead[1]["hold"] < both["hold"]
    assert f"At each review, order back up to {both['hold']:g}; between reviews, reorder if" in both["summary"]
    assert "lead time and review period (60 days)" in both["summary"]


def test_parts_per_job_scale_the_stock(m):
    _class_with_part(m, lead=60, per_job=2)
    st = _stocking(m)
    assert st["hold"] == 2 * poisson.ppf(0.95, 1.8) and st["hold"] % 2 == 0


def test_a_lead_time_left_unset_is_assumed_and_said(m):
    _class_with_part(m)
    st = _stocking(m)
    assert st["lead_time_days"] == forecast.DEFAULT_LEAD_DAYS and st["lead_time_basis"] == "assumed"
    assert "No lead time is set for this part: 30 days assumed." in st["summary"]


def test_one_parts_lead_time_leaves_the_others_as_they_were(m):
    # The simulation keeps each failure's time and draws each position's lives from
    # its own stream: a longer horizon adds failures after, never moves them.
    pid = _class_with_part(m, lead=60)
    seal = m.create_part("S-1", "Seal")["id"]
    for pos in m.s.nodes(m.org, "Position"):
        m.add_position_part(pos["id"], seal, "component", critical=True)
    m.update_part(seal, lead_time_days=30)
    before = forecast.class_forecast(m, "Pump")
    m.update_part(seal, lead_time_days=400)
    after = forecast.class_forecast(m, "Pump")
    pick = lambda fc: next(s["stocking"] for s in fc["spares"] if s["part"]["id"] == pid)  # noqa: E731
    assert pick(before) == pick(after)
    assert before["expected"] == after["expected"]  # the failure forecast itself doesn't move


def test_a_repairable_pool_covers_the_turnaround(m):
    _class_with_part(m, lead=60, repairable=True, turnaround_days=20)
    st = _stocking(m)
    mu = 3 * RATE * 20
    assert st["repairable"] and st["turnaround_days"] == 20 and st["window_days"] == 20
    assert st["hold"] == poisson.ppf(0.95, mu) and st["reorder_at"] is None
    assert st["summary"].startswith("Keep a pool of 2: a 95% chance of no shortage over the repair turnaround "
                                    "(20 days)") and "one site, counting every unit sent as coming back" in st["summary"]
    # Repairable without a turnaround: bought like any other part.
    m.update_part(m.s.nodes(m.org, "Part")[0]["id"], turnaround_days=None)
    assert not _stocking(m)["repairable"] and _stocking(m)["window_days"] == 60


def test_part_settings_are_checked_and_shown(m):
    pid = _class_with_part(m, lead=45, service_level=99)
    part = m.part(pid)
    assert part["lead_time_days"] == 45 and part["service_level"] == 0.99 and part["repairable"] is None
    assert _stocking(m)["service_level_basis"] == "part"
    with pytest.raises(Invalid, match="service level"):
        m.update_part(pid, service_level=0.3)
    with pytest.raises(Invalid, match="lead time"):
        m.update_part(pid, lead_time_days=-2)
    m.update_part(pid, lead_time_days=None)  # cleared
    assert m.part(pid)["lead_time_days"] is None


def test_bad_stocking_requests_are_refused(m):
    _class_with_part(m)
    with pytest.raises(Invalid):
        forecast.class_forecast(m, "Pump", service_level=0.1)
    with pytest.raises(Invalid):
        forecast.class_forecast(m, "Pump", lead_time_days=5000)


def test_the_plan_and_the_brief_forms(m):
    _class_with_part(m, lead=60)
    fc = forecast.class_forecast(m, "Pump", "quarter", 4)
    plan = forecast.spares_plan(fc)
    part = plan["parts"][0]
    assert plan["position_class"] == "Pump" and plan["period"] == "quarter"
    assert part["hold"] == 4 and len(part["per_period"]) == 4 and part["risk_curve"]
    assert part["stock_by_location"][0]["quantity"] == 1 and part["stock"] == 1
    assert len(part["demand_per_period"]) == 4
    assert "single site" in plan["stocking"]["note"] and plan["stocking"]["sims"] >= 500
    brief = forecast.without_plans(fc)["spares"][0]["stocking"]
    assert "per_period" not in brief and "risk_curve" not in brief and brief["hold"] == 4


def test_the_digest_flags_stock_below_the_reorder_point(monkeypatch):
    from backend import config
    from backend.maintenance import daily
    from backend.services import email as email_service

    sent = []
    monkeypatch.setattr(email_service, "send", lambda to, subject, body, **k: sent.append(body))
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"me@example.org"})
    db = mongomock.MongoClient()["daily_spares"]
    db.users.insert_one({"_id": ORG, "email": "me@example.org", "email_verified": True})
    store = GraphStore(":memory:", PROJECTORS)
    m = Maintenance(store, ORG)
    pid = _class_with_part(m)  # no lead time of its own: assumed, so not flagged
    assert forecast.digest_spares(m)[1] == []
    m.update_part(pid, lead_time_days=60)
    below = forecast.digest_spares(m)[1]
    assert [b["part"]["part_number"] for b in below] == ["P-1"] and below[0]["reorder_at"] == 4
    m.create_task(m.s.nodes(m.org, "Position")[0]["id"], "Grease", 1, "weeks")
    assert daily.run(db, store)["emails"] == 1
    assert "Spares below the reorder point their lead time needs:" in sent[0]
    assert "P-1 Pump for Pump: 1 usable, reorder at 4, hold 4 (95% service level)" in sent[0]


def test_the_rest_routes(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_spares"])
    monkeypatch.setattr(db, "_simulated", True)
    store = GraphStore(":memory:", PROJECTORS)
    monkeypatch.setattr(maintenance_runtime, "_store", store)
    monkeypatch.setattr(config, "MAINTENANCE_ENABLED", True)
    monkeypatch.setattr(config, "MAINTENANCE_EMAILS", {"a@x.com"})
    app.dependency_overrides[get_current_user] = lambda: {
        "uid": ORG, "email": "a@x.com", "name": "A", "email_verified": True}
    try:
        client = TestClient(app)
        pid = _class_with_part(Maintenance(store, ORG, ORG))
        res = client.patch(f"/api/maintenance/parts/{pid}", json={"lead_time_days": 60, "repairable": False})
        assert res.status_code == 200 and res.json()["lead_time_days"] == 60
        assert client.patch(f"/api/maintenance/parts/{pid}", json={"service_level": 2}).status_code == 422
        url = "/api/maintenance/classes/forecast"
        res = client.get(url, params={"position_class": "Pump", "service_level": 0.99, "review_days": 30})
        assert res.status_code == 200, res.text
        st = res.json()["spares"][0]["stocking"]
        assert st["service_level"] == 0.99 and st["window_days"] == 90 and st["per_period"]
        assert client.get(url, params={"position_class": "Pump", "service_level": 0.2}).status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_user, None)


# ---- a fleet's replacement part --------------------------------------------------------

def _exponential(rate=RATE):
    return surpyval.Exponential.from_params([rate])


def test_a_renewals_fleet_matches_poisson():
    # Exponential lives with renewals: 4 items using 30 a month at RATE per unit of
    # use: demand over a 2-month lead time is Poisson(4 × 30 × 2 × RATE) = 2.4.
    ages, rates = np.array([10.0, 50, 80, 200]), np.full(4, 30.0)
    out = fleet_service.spares_answer({"lead_time": 2, "stock": 2, "unit_cost": 100}, "renewals", _exponential(),
                                      ages, rates, 12, "months")
    mu = 2.4
    assert out["status"] == "ok" and out["hold"] == poisson.ppf(0.95, mu) and out["reorder_at"] == out["hold"]
    # Exact now (SPC-J02): a constant rate's count is Poisson, not read off simulated runs.
    assert out["risk_at_stock"] == pytest.approx(poisson.sf(2, mu), rel=1e-9)
    assert out["expected_demand"] == pytest.approx(mu, rel=1e-9)
    assert out["hold_cost"] == 100 * out["hold"] and len(out["per_period"]) == 12
    assert "lead time (2 months)" in out["summary"] and out["basis"].startswith("Exact")
    one = fleet_service.spares_answer({"lead_time": 1, "per_failure": 2}, "renewals", _exponential(), ages, rates,
                                      3, "months")
    assert one["hold"] == 2 * poisson.ppf(0.95, 1.2) and "lead time (1 month)" in one["summary"]


def test_a_first_failures_fleet_is_exact():
    # Each item fails at most once: the count over the lead time is Poisson-binomial.
    dist = surpyval.Weibull.from_params([100.0, 2.0])
    ages, rates = np.array([20.0, 60, 90]), np.array([10.0, 10, 10])
    out = fleet_service.spares_answer({"lead_time": 3, "service_level": 0.9}, "single", dist, ages, rates, 6,
                                      "weeks")
    p = [(dist.ff(a + 30) - dist.ff(a)) / dist.sf(a) for a in ages]
    pmf = spares.bernoulli_sum_pmfs([p])[0]
    want = int(np.searchsorted(np.cumsum(pmf), 0.9 - 1e-9))
    assert out["hold"] == want and "Exact" in out["basis"]
    assert out["expected_demand"] == pytest.approx(sum(p))
    # A later window: the items still running then, from now.
    later = out["per_period"][3]
    s = lambda a, x: dist.sf(a + x) / dist.sf(a)  # noqa: E731
    assert later["expected_demand"] == pytest.approx(sum(s(a, 30) - s(a, 60) for a in ages))


def test_a_repairable_fleet_is_poisson():
    class Hpp:
        def cif(self, x):
            return 0.02 * np.asarray(x, dtype=float)

    ages, rates = np.array([100.0, 300]), np.array([50.0, 50])
    out = fleet_service.spares_answer({"lead_time": 2, "review": 1}, "repairable", Hpp(), ages, rates, 4, "months")
    assert out["hold"] == poisson.ppf(0.95, 0.02 * 50 * 3 * 2) and out["reorder_at"] == poisson.ppf(0.95, 4)
    assert "lead time and review period (3 months)" in out["summary"]
    pool = fleet_service.spares_answer({"repairable": True, "turnaround": 1}, "repairable", Hpp(), ages, rates, 4,
                                       "months")
    # Two units waiting for a pool unit can't fail again: a pool of 4 now covers 95% (it was 5, Poisson(2)'s
    # quantile, the demand going on while units waited; test_spares_waiting checks the chain).
    assert pool["hold"] == 4 < poisson.ppf(0.95, 2) and pool["reorder_at"] is None and "pool" in pool["summary"]
    assert pool["waiting"] == {"units": 2, "exact": True, "note": spares.WAITING_EXACT}
    assert fleet_service.spares_answer({}, "repairable", Hpp(), ages, rates, 4, "months")["status"] == \
        "needs_lead_time"


def test_fleet_spares_settings_are_kept_and_answered(env):
    from backend.tests.test_fleet_alerts import _mcp_fleet

    fid = _mcp_fleet(env)
    with pytest.raises(fleet_service.FleetValidationError):
        fleet_service.replace_items(env.db, fid, {"periods": 6, "spares": {"lead_time": 2, "service_level": 3}},
                                    [{"name": "P1", "current_use": 40}], A)
    fleet = fleet_service.replace_items(
        env.db, fid, {"periods": 6, "default_rate": 5, "method": "renewals",
                      "spares": {"lead_time": "2", "service_level": 0.9, "stock": 1, "per_failure": None}},
        [{"name": f"P{i}", "current_use": 40 + i} for i in range(5)], A)
    assert fleet.settings["spares"] == {"lead_time": 2.0, "service_level": 0.9, "stock": 1.0}
    out = fleet_service.compute(env.db, fleet, A, spares_opts=fleet.settings["spares"])
    assert out["spares"]["status"] == "ok" and out["spares"]["service_level"] == 0.9
    assert "spares" not in fleet_service.compute(env.db, fleet, A)


@pytest.mark.usefixtures("mcp_on")
def test_fleet_spares_over_mcp(env):
    from backend.tests.test_fleet_alerts import _mcp_fleet

    fid = _mcp_fleet(env)
    out = _ok(_call(env.token[A], "analyse", {"action": "fleet_forecast", "fleet_id": fid,
                                               "spares": {"lead_time": 3, "stock": 0}}))
    sp = out["forecast"]["spares"]
    assert sp["status"] == "ok" and sp["lead_time"] == 3 and sp["risk_at_stock"] >= 0 and sp["summary"]
    plain = _ok(_call(env.token[A], "analyse", {"action": "fleet_forecast", "fleet_id": fid}))
    assert "spares" not in plain["forecast"]
    bad = _call(env.token[A], "analyse", {"action": "fleet_forecast", "fleet_id": fid,
                                           "spares": {"lead_time": -1}})
    assert "lead time" in _err(bad)


def _belts():
    # 12 Nov review: 8 drive belts (Weibull β 3, η 17,520 h) at ages 0 to 14,000 h,
    # 2,190 h of use a quarter, a 1-quarter lead time, 95%.
    return surpyval.Weibull.from_params([17520.0, 3.0]), np.arange(0, 16000, 2000.0), np.full(8, 2190.0)


def test_the_headline_says_when_later_periods_need_more_stock():
    """The headline answered only for a window starting now ("Hold 2") while the
    table by quarter said 3 for quarters 2-4. Both were right for their windows
    (by hand, Poisson-binomial of first failures: P(N <= 2) is 0.972 now but
    0.949 from quarter 2, under 95%), so the headline now says the rise."""
    dist, ages, rates = _belts()
    out = fleet_service.spares_answer({"lead_time": 1}, "single", dist, ages, rates, 4, "quarters")
    assert [p["hold"] for p in out["per_period"]] == [2, 3, 3, 3]
    assert out["hold"] == 2 and out["hold_rising"] == {"hold": 3, "from_period": 2, "peak_period": 2}
    assert out["summary"].startswith(
        "Hold 2 now, rising to 3 from quarter 2: a 95% chance of no stock-out over the lead time (1 quarter).")
    # The simulated (renewals) forecast the review used says the same.
    sim = fleet_service.spares_answer({"lead_time": 1}, "renewals", dist, ages, rates, 4, "quarters")
    assert sim["hold"] == 2 and max(p["hold"] for p in sim["per_period"]) == 3
    assert "Hold 2 now, rising to 3 from quarter " in sim["summary"]


def test_a_flat_need_keeps_the_plain_headline_and_steps_say_by():
    dist, ages, rates = _belts()
    # Only the first quarter: nothing later to rise to.
    one = fleet_service.spares_answer({"lead_time": 1}, "single", dist, ages, rates, 1, "quarters")
    assert one["summary"].startswith("Hold 2: a 95%") and "hold_rising" not in one
    # Eight belts all at 2,000 h: the need climbs in steps (1, 2, then 3 from quarter 5)
    # then falls as they fail; the headline gives the peak "by" the quarter it starts.
    many = fleet_service.spares_answer({"lead_time": 1}, "single", dist, np.full(8, 2000.0), rates, 12, "quarters")
    holds = [p["hold"] for p in many["per_period"]]
    assert holds[:5] == [1, 1, 2, 2, 3] and many["hold"] == 1
    assert many["summary"].startswith("Hold 1 now, rising to 3 by quarter 5: a 95% chance")


def test_the_years_buy_counts_planned_replacements_once():
    # 120 rollers replaced at 14 months (Weibull 60 months, shape 2), 70 already past it: those 70
    # are changed now, so the 1-month hold (71) is nearly all planned changes, and the year's demand
    # (about 116: 110 planned + 5 failures) holds them too. Buy = the demand + the hold's buffer over
    # the planned ones - 4 in stock: 113, not ceil(116) + 71 - 4 = 183 (each catch-up bought twice).
    dist = surpyval.Weibull.from_params([60.0, 2.0])
    ages = np.array([36.0] * 70 + list(np.linspace(0, 13, 50)))
    out = fleet_service.spares_answer({"lead_time": 1, "stock": 4, "_replace_at": 14}, "renewals", dist,
                                      ages, np.ones(120), 12, "months")
    year = out["year"]
    assert out["hold"] == 71 and year["order_now"] == 67
    assert year["planned"] == pytest.approx(110.5, abs=1) and year["mean"] == pytest.approx(115.6, abs=1)
    assert year["buy"] == 113 and year["buy_high_case"] == 116  # the 95th percentile (was the 90th: 115)
    assert year["buy"] < year["mean"]  # well short of mean + hold - stock


def test_a_fleet_answer_for_the_year():
    # Four drive-end bearings 844 days old (Weibull 1,173 days, shape 1.955), 30.4375 days of use a
    # month, 12 months; a 5-day lead time and 2 in stock. Hand check: about 1.72 failures in the year
    # (90% two-sided 0-3); over 5 days each bearing's chance of failing is 0.006, so hold 0; buy
    # ceil(1.72) + 0 - 2 = 0.
    dist = surpyval.Weibull.from_params([1172.9, 1.955])
    ages, rates = np.full(4, 844.0), np.full(4, 30.4375)
    lead = 5 / 30.4375
    out = fleet_service.spares_answer({"lead_time": lead, "stock": 2}, "renewals", dist, ages, rates, 12, "months")
    year = out["year"]
    assert year["mean"] == pytest.approx(1.72, abs=0.15) and (year["low"], year["high"], year["level"]) == (0, 3, 0.9)
    assert out["hold"] == 0 and (year["order_now"], year["buy"]) == (0, 0) and year["buy_high_case"] == 1
    assert year["rule"].startswith("Demand = planned replacements") and year["periods"] == 12
    # A constant hazard: the year's demand is Poisson with the fleet's whole use.
    flat = fleet_service.spares_answer({"lead_time": 2, "stock": 2}, "renewals", _exponential(),
                                       np.array([10.0, 50, 80, 200]), np.full(4, 30.0), 12, "months")
    mu = 4 * 30 * 12 * RATE
    assert flat["year"]["mean"] == pytest.approx(mu, rel=0.05)
    assert flat["year"]["buy"] == math.ceil(flat["year"]["mean"]) + flat["hold"] - 2
    # First failures: exact; a repairable pool isn't bought by the year.
    single = fleet_service.spares_answer({"lead_time": 1, "stock": 0}, "single", dist, ages, rates, 12, "months")
    p = (dist.ff(844 + 365.25) - dist.ff(844)) / dist.sf(844)
    assert single["year"]["mean"] == pytest.approx(4 * p, rel=1e-6)
    pool = fleet_service.spares_answer({"repairable": True, "turnaround": 1, "stock": 1}, "renewals", dist, ages,
                                       rates, 12, "months")
    assert "buy" not in pool["year"]


def test_the_years_range_is_90_percent_and_the_high_case_never_below_the_base():
    # SPC-J02: three gearboxes, constant rate, MTBF 15 years, 5 years old, 6 months ahead, 6-month
    # lead time, none in stock. Expected use 3 x 0.5 / 15 = 0.1 (Poisson); the hold at 95% is 1.
    # The range was the 10th-90th percentile (0-0, labelled 80%) and the high case bought on the
    # 90th percentile (0): "buy 2 (high case 1)". Now the range is the 5th-95th (0-1, 90% two-sided)
    # and the high case is 2, never below the base case.
    dist = surpyval.Exponential.from_params([1 / 15])
    out = fleet_service.spares_answer({"lead_time": 6, "stock": 0}, "renewals", dist, np.full(3, 5.0),
                                      np.full(3, 1 / 12), 6, "months")
    year = out["year"]
    assert out["hold"] == 1 and year["mean"] == pytest.approx(0.1, rel=1e-9)
    # The run-out chance with none in stock is exact: 1 - e^-0.1 = 9.52% (it was simulated: 9.2%).
    assert out["risk_at_stock"] == pytest.approx(1 - math.exp(-0.1), rel=1e-9)
    assert (year["low"], year["high"], year["level"]) == (0, 1, 0.9)
    assert (year["buy"], year["buy_high_case"]) == (2, 2)
    # A rarer part: the 95th percentile is 0, under the mean, so the high case takes the base case.
    rare = fleet_service.spares_answer({"lead_time": 6, "stock": 0}, "renewals",
                                       surpyval.Exponential.from_params([1 / 500]), np.full(3, 5.0),
                                       np.full(3, 1 / 12), 6, "months")["year"]
    assert rare["high"] == 0 < rare["mean"]
    assert rare["buy_high_case"] == rare["buy"] >= 1


def test_a_repairable_part_is_asked_for_its_turnaround_not_a_lead_time():
    from backend.services.decisions.fleet.stock import spares_answer

    said = [spares_answer(o, "renewals", None, [0], [1], 12, "months")["summary"] for o in ({"repairable": True}, {})]
    assert said == ["Set how long a repair takes (the turnaround) to see how many to hold.",
                    "Set the replacement part's lead time to see how many to hold."]
