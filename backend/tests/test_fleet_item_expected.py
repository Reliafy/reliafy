"""Each item's expected failures in a renewals forecast: exact where
it can be (run to failure from today), never below the item's own chance of
failing, and labelled simulated with its run count otherwise."""

import numpy as np
import pytest
import surpyval as surv

from backend.services import fleet as fs
from backend.services.decisions.fleet import life

# 12 monthly batches of drives, 1 to 12 months old, a month of use a month,
# over the next 12 months; Weibull η 60 months, β 1.4.
RESULTS = {"params": [{"name": "alpha", "value": 60.0}, {"name": "beta", "value": 1.4}],
           "distribution_id": "weibull", "extras": None, "unit": "months"}
ITEMS = [{"id": f"b{a}", "name": f"Batch {a}", "current_use": float(a), "rate": None} for a in range(1, 13)]
SETTINGS = {"periods": 12, "period_label": "months", "default_rate": 1.0, "method": "renewals"}


def _run(settings=SETTINGS, items=ITEMS):
    fs._LIFE_MEMO.clear()
    return fs._compute_life(fs._LifeInputs("m", "Drives", RESULTS, settings, items, False, None))


def _cond(a, u=12.0):
    d = surv.Weibull.from_params([60.0, 1.4])
    return float((d.ff(a + u) - d.ff(a)) / d.sf(a))


def test_run_to_failure_items_are_exact_and_never_below_their_chance():
    out = _run()
    assert out["per_item_method"] == "exact"
    rows = {r["id"]: r for r in out["per_item"]}
    # The reported item: a drive a month old read 0.095 (simulated) under its
    # own chance of failing, 0.108. The exact renewal expectation is 0.112.
    one = rows["b1"]
    assert one["prob_any"] == pytest.approx(_cond(1.0), abs=1e-9)
    assert one["prob_any"] == pytest.approx(0.1080, abs=5e-4)
    assert one["expected"] == pytest.approx(0.1120, abs=5e-4)
    for r in out["per_item"]:
        assert r["expected"] >= r["prob_any"]
    # The total, its months and its year are the items' sum, not a simulation's within noise of it.
    total = sum(r["expected"] for r in out["per_item"])
    assert out["expected"] == pytest.approx(total, rel=1e-12)
    assert sum(out["per_period"]) == pytest.approx(total, rel=1e-9)
    st = out["strategy"]
    assert st["total"]["failures"]["expected"] == pytest.approx(total, rel=1e-9)
    assert sum(p["failures"]["expected"] for p in st["per_period"]) == pytest.approx(total, rel=1e-9)
    assert sum(y["failures"]["expected"] for y in st["yearly"]) == pytest.approx(total, rel=1e-9)


def test_a_month_is_the_same_however_far_ahead_is_asked():
    # Twelve months ahead the first month read 78.4 and twenty-four ahead 78.9, for an exact 78.3 (8,000
    # drives): each month was the simulation's, scaled to the total.
    year, two = _run({**SETTINGS, "warranty_periods": 24.0}), _run({**SETTINGS, "warranty_periods": 24.0, "periods": 24})
    assert year["per_period_method"] == two["per_period_method"] == "exact"
    assert year["per_period"] == pytest.approx(two["per_period"][:12], rel=1e-5)
    # The first month, batch by batch: too short for a replacement to fail much too.
    assert year["per_period"][0] == pytest.approx(sum(_cond(float(a), 1.0) for a in range(1, 13)), rel=2e-3)
    assert year["per_period"][0] > sum(_cond(float(a), 1.0) for a in range(1, 13))
    # The last batch's warranty ends eleven months in the second year: nothing is left to count after it.
    assert two["per_period"][23] == 0
    assert sum(two["per_period"]) == pytest.approx(two["expected"], rel=1e-9)
    st = two["strategy"]
    assert [p["failures"]["expected"] for p in st["per_period"]] == pytest.approx(two["per_period"], rel=1e-9)
    assert [y["failures"]["expected"] for y in st["yearly"]] == pytest.approx(
        [sum(two["per_period"][:12]), sum(two["per_period"][12:])], rel=1e-9)


def test_months_too_many_to_count_stay_simulated_and_say_so(monkeypatch):
    monkeypatch.setattr(life, "_EXACT_PERIOD_CELLS", 10.0)
    out = _run()
    assert "per_period_method" not in out
    assert sum(out["per_period"]) == pytest.approx(out["expected"], rel=1e-9)


def test_the_cost_of_the_failures_adds_up_with_them():
    out = _run({**SETTINGS, "failure_cost": 250.0})
    st = out["strategy"]
    assert st["total"]["cost"]["expected"] == pytest.approx(250.0 * out["expected"], rel=1e-9)
    assert sum(p["cost"]["expected"] for p in st["per_period"]) == pytest.approx(250.0 * out["expected"], rel=1e-9)


def test_what_the_warranty_limit_leaves_out_is_counted():
    # Drives 1 to 12 months old, 12 months ahead: a 24-month limit takes nothing off; an 18-month one ends for the
    # batches 7 to 12 months old, whose term runs out before the year does.
    out = _run({**SETTINGS, "warranty_periods": 24.0})
    assert (out["out_of_warranty"], out["warranty_ends"]) == (0, 0)
    out = _run({**SETTINGS, "warranty_periods": 18.0})
    assert (out["out_of_warranty"], out["warranty_ends"]) == (0, 6)
    single = _run({**SETTINGS, "warranty_periods": 6.0, "method": "single"})
    assert (single["out_of_warranty"], single["warranty_ends"]) == (7, 5)


def test_exact_matches_a_long_simulation():
    out = _run()
    d = surv.Weibull.from_params([60.0, 1.4])
    rng = np.random.default_rng(7)
    a, u, n = 6.0, 12.0, 200_000
    first = d.qf(d.ff(a) + rng.uniform(size=n) * d.sf(a)) - a
    count = (first < u).astype(float)
    t = np.where(first < u, first, np.inf)
    while np.isfinite(t).any():
        t = t + d.qf(rng.uniform(size=n))
        hit = t < u
        count += hit
        t = np.where(hit, t, np.inf)
    exact = next(r["expected"] for r in out["per_item"] if r["id"] == "b6")
    assert exact == pytest.approx(count.mean(), abs=4 * count.std() / np.sqrt(n))


def test_age_replacement_stays_simulated_labelled_and_floored():
    out = _run({**SETTINGS, "strategy": "age", "replace_at": 30.0})
    assert out["per_item_method"] == "simulated"
    for r in out["per_item"]:
        assert r["expected"] >= r["prob_any"]


def test_simulated_items_floor_at_their_chance(monkeypatch):
    monkeypatch.setattr(life, "_EXACT_ITEM_GROUPS", 0)  # force the simulated path
    out = _run()
    assert out["per_item_method"] == "simulated"
    assert out["per_item_sims"] == out["sims"] > 0
    for r in out["per_item"]:
        assert r["expected"] >= r["prob_any"]


def test_warranty_limit_with_replacements_counts_up_to_each_items_end():
    # A 24-month warranty: a batch 18 months old is covered for 6 more months,
    # replacements included; one 30 months old is out of warranty.
    items = [{"id": "a", "name": "A", "current_use": 18.0, "rate": None},
             {"id": "b", "name": "B", "current_use": 30.0, "rate": None},
             {"id": "c", "name": "C", "current_use": 2.0, "rate": None}]
    out = _run({**SETTINGS, "warranty_periods": 24.0}, items)
    rows = {r["id"]: r for r in out["per_item"]}
    assert out["out_of_warranty"] == 1
    assert rows["b"]["expected"] == 0.0 and rows["b"]["prob_any"] == 0.0
    assert rows["a"]["prob_any"] == pytest.approx(_cond(18.0, 6.0), abs=1e-9)
    assert rows["c"]["prob_any"] == pytest.approx(_cond(2.0, 12.0), abs=1e-9)
    d = surv.Weibull.from_params([60.0, 1.4])
    from repyability import NonRepairable
    part = NonRepairable(d, unplanned_cost=1.0, planned_cost=0.0)
    assert rows["a"]["expected"] == pytest.approx(part.cost_distribution(6.0, age=18.0).expected_failures, rel=1e-6)
    # The months after an item's warranty ends count nothing for it.
    unlimited = _run(SETTINGS, items)
    assert out["expected"] < unlimited["expected"]


def test_warranty_with_planned_replacement_is_not_applied_and_says_so():
    out = _run({**SETTINGS, "warranty_periods": 24.0, "strategy": "age", "replace_at": 30.0})
    assert any("warranty limit isn't applied" in w for w in out.get("warnings") or [])


@pytest.mark.parametrize("label", ["6 Dec 2026", "2026-12-06", "12", "months!"])
def test_a_period_label_is_a_word_never_a_date(label):
    with pytest.raises(fs.FleetValidationError, match="isn't a period"):
        fs._clean_settings({**SETTINGS, "period_label": label})


@pytest.mark.parametrize("label", ["months", "quarters", "shifts", "operating hours"])
def test_period_words_are_kept(label):
    assert fs._clean_settings({**SETTINGS, "period_label": label})["period_label"] == label


def test_a_part_period_horizon_says_whole_periods_only():
    # SPC-J01: a 2.3-month horizon read "Horizon and usage rate must be numbers".
    with pytest.raises(fs.FleetValidationError, match="whole number of periods.*weeks or days"):
        fs._clean_settings({**SETTINGS, "periods": "2.3"})
    assert fs._clean_settings({**SETTINGS, "periods": "10"})["periods"] == 10
    assert fs._clean_settings({**SETTINGS, "periods": 10.0})["periods"] == 10
    with pytest.raises(fs.FleetValidationError, match="usage rate must be a number"):
        fs._clean_settings({**SETTINGS, "default_rate": "fast"})
