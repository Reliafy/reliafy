"""The failures of a part in a window from now, worked out rather than simulated: the stock to hold is a
step, so a simulated 5.1% where the chance is 4.5% held one too many. Checked against the Poisson count,
a count of first failures by hand, and long runs of the renewal process."""

import math

import numpy as np
import pytest
from scipy.stats import poisson

from backend.maintenance import spares_year as sy
from backend.maintenance.service import PROJECTORS, Maintenance
from backend.maintenance.store import GraphStore
from backend.services import renewal_counts, spares
from backend.services import spares_year as engine
from backend.services.strategy import _model_from_params


def _weibull(alpha, beta):
    return _model_from_params("weibull", [{"name": "alpha", "value": alpha}, {"name": "beta", "value": beta}], None)[0]


def _exponential(mtbf):
    return _model_from_params("exponential", [{"name": "failure_rate", "value": 1 / mtbf}], None)[0]


def test_a_constant_rate_is_a_poisson_count_whatever_the_age():
    for age in (0.0, 5_000.0):
        pmf = renewal_counts.count_pmf(_exponential(1000.0), age, 2_500.0)
        assert pmf[:6] == pytest.approx(poisson.pmf(np.arange(6), 2.5), abs=1e-9)


def test_twelve_bearings_over_a_ten_week_lead_time():
    # Weibull 26,000 h, shape 2, 7,000 h a year. By hand: each one's chance of failing in the next 1,342 h
    # given its hours, multiplied out for the twelve (a second failure of one within it adds 0.0007).
    hours = [3000, 5500, 8000, 9500, 12000, 14500, 16000, 18500, 21000, 23500, 26000, 30000]
    use = 7000 * 70 / 365.25
    each = [1 - math.exp(-(((h + use) / 26000) ** 2 - (h / 26000) ** 2)) for h in hours]
    by_hand = np.array([1.0])
    for p in each:
        by_hand = np.convolve(by_hand, [1 - p, p])
    pmf = renewal_counts.together([renewal_counts.count_pmf(_weibull(26000, 2.0), h, use) for h in hours])
    assert float((pmf * np.arange(pmf.size)).sum()) == pytest.approx(sum(each), abs=0.001)
    assert np.cumsum(pmf)[:4] == pytest.approx(np.cumsum(by_hand)[:4], abs=5e-4)
    assert spares.Demand.from_pmf(pmf).quantile(0.95) == 2


@pytest.mark.parametrize("alpha, beta, age, use", [(100, 3.0, 50, 350), (100, 0.7, 10, 300), (100, 4.0, 0, 800)])
def test_a_long_window_counts_every_replacement(alpha, beta, age, use):
    pmf = renewal_counts.count_pmf(_weibull(alpha, beta), age, use)
    rng = np.random.default_rng(7)
    runs = 200_000
    alive = math.exp(-(age / alpha) ** beta)
    t = alpha * (-np.log(alive * (1 - rng.uniform(size=runs)))) ** (1 / beta) - age
    n = np.zeros(runs, int)
    while (going := t < use).any():
        n[going] += 1
        t = np.where(going, t + alpha * (-np.log(1 - rng.uniform(size=runs))) ** (1 / beta), t)
    seen = np.cumsum(np.bincount(n, minlength=pmf.size) / runs)[:pmf.size]
    assert np.abs(np.cumsum(pmf) - seen).max() < 0.004
    assert pmf.sum() == pytest.approx(1.0, abs=1e-9)


def test_too_old_for_its_life_or_too_many_failures_is_left_to_the_runs():
    assert renewal_counts.count_pmf(_weibull(100, 4.0), 900, 10) is None
    assert renewal_counts.count_pmf(_weibull(100, 2.0), 0, 20_000) is None
    assert list(renewal_counts.count_pmf(_weibull(100, 2.0), 0, 0)) == [1.0]


def test_two_quantities_per_job_add_up():
    units = [{"seed": 1, "dist": _exponential(1000), "age": 0.0, "per_day": 24.0, "fail_parts": {"p": 1.0}, "planned": []},
             {"seed": 2, "dist": _exponential(1000), "age": 0.0, "per_day": 24.0, "fail_parts": {"p": 2.0}, "planned": []}]
    events = engine.simulate(units, 60.0)
    got = engine.count(events, engine.part_weights(events, units, "p"), units, "p", 30.0)
    assert got.mean == pytest.approx(0.72 * 3, abs=1e-6)
    p0, p1 = poisson.pmf([0, 1], 0.72)
    assert got.prob_short(0) == pytest.approx(1 - p0 * p0, abs=1e-6)
    assert got.prob_short(1) == pytest.approx(1 - p0 * p0 - p1 * p0, abs=1e-6)


# ---- on the register -----------------------------------------------------------------------

CRITICAL = [("GX-90", 6, 60_000, 20, 1), ("PB-220", 24, 30_000, 8, 2), ("RD-3", 6, 45_000, 6, 0),
            ("DC-14", 12, 25_000, 4, 3), ("M-315", 6, 90_000, 26, 0)]


@pytest.fixture(scope="module")
def conveyors():
    from types import SimpleNamespace

    m = Maintenance(GraphStore(":memory:", PROJECTORS), "user-counts", "tester")
    m.as_of = "2026-12-21"
    line, store = m.create_position("Conveyors")["id"], m.create_location("Store")["id"]
    models = {}
    for number, n, mtbf, weeks, stock in CRITICAL:
        models[number] = SimpleNamespace(kind="distribution", distribution_id="exponential", dataset_id="", spec={},
                                         results={"distribution_id": "exponential", "unit": "hours",
                                                  "params": [{"name": "failure_rate", "value": 1 / mtbf}]})
        part = m.create_part(number, number)["id"]
        m.update_part(part, lead_time_days=weeks * 7, service_level=0.95)
        if stock:
            m.adjust_stock(part, store, stock, reason="opening stock")
        for i in range(n):
            pos = m.create_position(f"{number} {i + 1}", parent_id=line)["id"]
            m.fit(pos, new_item={"name": f"{number} {i + 1}"}, on="2026-12-21")
            m.link_position_model(pos, "model", number, name=number)
            m.add_position_part(pos, part, quantity=1, critical=True)
    return m, line, lambda kind, model_id: models.get(model_id)


@pytest.mark.parametrize("months", [12, 1])
def test_each_critical_spare_holds_its_poisson_stock(conveyors, months):
    # GX-90: 0.336 expected over 20 weeks, so 1 on the shelf covers 95.5%; the runs said 94.9%, and so 2.
    # With a one-month horizon the 26-week lead time still counts in full (it was cut at the month).
    m, line, fetch = conveyors
    rows = {r["part"]["part_number"]: r for r in sy.spares_year(m, {"position_id": line}, months=months, fetch=fetch)["parts"]}
    for number, n, mtbf, weeks, stock in CRITICAL:
        r, lead, year = rows[number], n * weeks * 168 / mtbf, n * months * 30.4375 * 24 / mtbf
        assert r["hold"] == poisson.ppf(0.95, lead), number
        assert r["lead_window"]["mean"] == pytest.approx(lead, abs=1e-6)
        assert r["risk_at_stock"] == pytest.approx(poisson.sf(stock, lead), abs=1e-6)
        assert r["demand"]["mean"] == pytest.approx(year, abs=1e-6)
        assert (r["demand"]["low"], r["demand"]["high"]) == tuple(poisson.ppf([0.05, 0.95], year))
        assert r["order_now"] == max(0, poisson.ppf(0.95, lead) - stock)
    assert sorted(k for k, r in rows.items() if r["order_now"] > 0) == ["M-315", "PB-220", "RD-3"]


def test_the_fleet_tool_holds_the_same_stock_now():
    from backend.services import fleet as fleet_service

    ages = np.array([3000, 5500, 8000, 9500, 12000, 14500, 16000, 18500, 21000, 23500, 26000, 30000], dtype=float)
    rates = np.full(12, 7000 * 7 / 365.25)  # hours a week
    out = fleet_service.spares_answer({"lead_time": 10, "stock": 1}, "renewals", _weibull(26000, 2.0), ages, rates,
                                      12, "weeks")
    pmf = renewal_counts.together([renewal_counts.count_pmf(_weibull(26000, 2.0), a, r * 10)
                                   for a, r in zip(ages, rates)])
    assert out["hold"] == 2 and out["risk_at_stock"] == pytest.approx(1 - pmf[0] - pmf[1], abs=1e-9)
    assert out["expected_demand"] == pytest.approx(0.7465, abs=0.0005)
    assert out["basis"].startswith("The stock to hold now is exact")
