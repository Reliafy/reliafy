"""Each item's expected failures in a renewals forecast: exact where
it can be (run to failure or replacement at an age, from today or a later
start), never below the item's own chance of failing, and labelled simulated
with its run count otherwise."""

import numpy as np
import pytest
import surpyval as surv

from backend.services import fleet as fs
from backend.services.decisions.fleet import counts, life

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
    monkeypatch.setattr(counts, "_EXACT_PERIOD_CELLS", 10.0)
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


def test_too_many_items_for_age_replacement_stay_simulated_labelled_and_floored(monkeypatch):
    monkeypatch.setattr(counts, "_EXACT_ITEM_GROUPS", 5)
    out = _run({**SETTINGS, "strategy": "age", "replace_at": 30.0})
    assert out["per_item_method"] == out["prob_any_method"] == "simulated"
    for r in out["per_item"]:
        assert r["expected"] >= r["prob_any"]


def test_simulated_items_floor_at_their_chance(monkeypatch):
    monkeypatch.setattr(counts, "_EXACT_ITEM_GROUPS", 0)  # force the simulated path
    out = _run()
    assert out["per_item_method"] == "simulated"
    assert "prob_any_method" not in out  # run to failure from today, the chance itself is the model's own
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


# ---- From a later start, and with planned replacement ---------------------------------

LATER = {**SETTINGS, "_lead": 6.5}


def _window_by_hand(age, lead, use, replace_at=None, n=400_000, seed=3):
    """A long simulation of one item: (chance of failing, failures, planned replacements) between ``lead``
    and ``lead + use`` from now, each with its standard error. Planned replacement begins at ``lead``."""
    d = surv.Weibull.from_params([60.0, 1.4])
    rng = np.random.default_rng(seed)
    end = lead + use
    put_in, life = np.full(n, -age), d.qf(d.ff(age) + rng.uniform(size=n) * d.sf(age))
    fails, plans = np.zeros(n), np.zeros(n)
    live = np.ones(n, dtype=bool)
    while live.any():
        failed = put_in + life
        due = np.full(n, np.inf) if replace_at is None else np.maximum(put_in + replace_at, lead)
        planned, t = failed >= due, np.minimum(failed, due)
        live &= t < end
        hit = live & (t >= lead)
        fails += hit & ~planned
        plans += hit & planned
        put_in, life = np.where(live, t, put_in), d.qf(rng.uniform(size=n))
    return [(v.mean(), v.std() / np.sqrt(n)) for v in ((fails > 0).astype(float), fails, plans)]


@pytest.mark.parametrize("replace_at, lead", [(None, 6.5), (30.0, 6.5), (30.0, 0.0), (14.0, 0.0), (14.0, 6.5),
                                              (9.0, 40.0)])
def test_a_later_start_and_planned_replacement_are_counted_exactly(replace_at, lead):
    strategy = {} if replace_at is None else {"strategy": "age", "replace_at": replace_at}
    out = _run({**SETTINGS, **strategy, "_lead": lead})
    assert out["per_item_method"] == out["expected_method"] == out["interval_method"] == "exact"
    assert "prob_any_method" not in out
    for name in ("b2", "b12"):
        row = next(r for r in out["per_item"] if r["id"] == name)
        chance, fails, plans = _window_by_hand(float(name[1:]), lead, 12.0, replace_at)
        assert row["prob_any"] == pytest.approx(chance[0], abs=4 * chance[1])
        assert row["expected"] == pytest.approx(fails[0], abs=4 * fails[1])
        if replace_at is not None:
            assert row["planned"] == pytest.approx(plans[0], abs=4 * plans[1] + 1e-9)


def test_the_chance_from_a_later_start_is_the_models_own():
    # Too soon for a second failure to matter: an item 1 month old, over the 12 months from 6.5 months ahead,
    # fails first in the window with the model's own conditional chance (R(7.5) - R(19.5)) / R(1), and the
    # little more is a replacement's own failure.
    d = surv.Weibull.from_params([60.0, 1.4])
    row = next(r for r in _run(LATER)["per_item"] if r["id"] == "b1")
    first = float((d.sf(7.5) - d.sf(19.5)) / d.sf(1.0))
    assert first < row["prob_any"] < first * 1.05
    assert row["expected"] >= row["prob_any"]


def test_the_totals_periods_and_cost_add_up_with_planned_replacement():
    out = _run({**LATER, "strategy": "age", "replace_at": 14.0, "failure_cost": 100.0, "planned_cost": 40.0})
    st, rows = out["strategy"], out["per_item"]
    fails, plans = sum(r["expected"] for r in rows), sum(r["planned"] for r in rows)
    assert out["expected"] == pytest.approx(fails, rel=1e-12) and out["planned"]["expected"] == pytest.approx(plans, rel=1e-12)
    for blocks in ([st["total"]], st["per_period"], st["yearly"]):
        assert sum(b["failures"]["expected"] for b in blocks) == pytest.approx(fails, rel=1e-5)
        assert sum(b["planned"]["expected"] for b in blocks) == pytest.approx(plans, rel=1e-5)
        assert sum(b["parts"]["expected"] for b in blocks) == pytest.approx(fails + plans, rel=1e-5)
        assert sum(b["cost"]["expected"] for b in blocks) == pytest.approx(100 * fails + 40 * plans, rel=1e-5)


def test_periods_too_many_to_count_keep_their_shares_of_the_exact_total(monkeypatch):
    monkeypatch.setattr(counts, "_EXACT_WINDOW_CELLS", 1.0)
    out = _run({**LATER, "periods": 24, "strategy": "age", "replace_at": 14.0, "planned_cost": 40.0})
    # The years are still counted, and their months add up to them.
    assert out["yearly_method"] == "exact"
    for year in out["strategy"]["yearly"]:
        months = out["strategy"]["per_period"][year["from_period"] - 1:year["to_period"]]
        for key in ("failures", "planned", "cost"):
            assert sum(m[key]["expected"] for m in months) == pytest.approx(year[key]["expected"], rel=1e-9)
    assert out["expected_method"] == "exact" and "per_period_method" not in out
    assert sum(out["per_period"]) == pytest.approx(out["expected"], rel=1e-9)
    assert sum(out["planned"]["per_period"]) == pytest.approx(out["planned"]["expected"], rel=1e-9)


def test_a_constant_rates_chance_is_exact_from_a_later_start():
    results = {"params": [{"name": "failure_rate", "value": 0.02}], "distribution_id": "exponential",
               "extras": None, "unit": "months"}
    out = life._compute_life(fs._LifeInputs("m", "Lamps", results, LATER, ITEMS[:2], False, None))
    for row in out["per_item"]:
        assert row["prob_any"] == pytest.approx(1 - np.exp(-0.24), abs=1e-12)


# ---- Planned replacement starts with the forecast ----------------------------------------

OLD = [{"id": f"o{a}", "name": f"Old {a}", "current_use": float(a), "rate": None} for a in (28, 33, 40)] * 5
PLAN = {**LATER, "strategy": "age", "replace_at": 30.0, "failure_cost": 102.0, "planned_cost": 42.0}


@pytest.mark.parametrize("simulated", [False, True])
def test_items_past_the_age_when_the_forecast_starts_are_replaced_in_its_first_period(monkeypatch, simulated):
    """Fifteen past the age and a start six and a half months ahead: the forecast said none were replaced and
    left their cost out. By hand: each lasts from its age a to the start with R(a + 6.5) / R(a), and is then
    replaced; one that fails first is replaced before the forecast, and its replacement is months old."""
    if simulated:
        monkeypatch.setattr(counts, "_EXACT_ITEM_GROUPS", 0)
    out = _run(PLAN, OLD)
    d = surv.Weibull.from_params([60.0, 1.4])
    last = 5 * sum(float(d.sf(a + 6.5) / d.sf(a)) for a in (28.0, 33.0, 40.0))
    assert 12 < last < 14
    near = {"abs": 0.12} if simulated else {"rel": 1e-6}
    st = out["strategy"]
    assert st["catch_up"] == 15  # 28 months old now is past 30 at the start
    assert all(row["overdue"] for row in out["per_item"])
    assert out["planned"]["per_period"][0] == pytest.approx(last, **near)
    assert out["planned"]["expected"] == pytest.approx(last, **near)  # a replacement isn't 30 months old by the end
    assert st["total"]["cost"]["expected"] == pytest.approx(42 * last + 102 * out["expected"], rel=2e-2)
    lo, hi = st["total"]["planned"]["interval"]
    assert 9 <= lo <= last <= hi <= 15


def test_until_a_later_start_the_items_run_to_failure():
    # The same items and start, no failures before it to speak of: what differs from today's forecast is only
    # the age they've reached. A plan at 30 months on items 28 months old begins with all of them.
    now, later = _run({**PLAN, "_lead": 0.0}, OLD[:1]), _run(PLAN, OLD[:1])
    assert now["strategy"]["catch_up"] == 0 and later["strategy"]["catch_up"] == 1
    assert now["planned"]["per_period"][2] > 0.9 and now["planned"]["per_period"][0] == 0
    d = surv.Weibull.from_params([60.0, 1.4])
    assert later["planned"]["per_period"][0] == pytest.approx(float(d.sf(34.5) / d.sf(28.0)), rel=1e-6)


def test_the_stock_covers_failures_only_until_the_plan_starts():
    ask = {"lead_time": 3.0, "service_level": 0.95}

    def hold(settings):
        fs._LIFE_MEMO.clear()
        return fs._compute_life(fs._LifeInputs("m", "Drives", RESULTS, settings, OLD, False, ask))["spares"]

    assert hold({**PLAN, "_lead": 0.0})["hold"] >= 10  # the ten past the age today are replaced today
    assert hold(PLAN)["hold"] <= 4  # none before the start: a few failures
    assert hold({**PLAN, "_lead": 2.0})["hold"] >= 13


# ---- One year, one range ------------------------------------------------------------------

COVARIANCE = [[60.0, 0.3], [0.3, 0.04]]


@pytest.mark.parametrize("extra", [{}, {"_lead": 6.5}, {"_lead": 6.5, "strategy": "age", "replace_at": 14.0,
                                                       "planned_cost": 40.0}, {"method": "single"}])
@pytest.mark.parametrize("fitted", [False, True])
@pytest.mark.parametrize("simulated", [False, True])
def test_a_year_reads_the_same_alone_and_inside_a_longer_forecast(monkeypatch, extra, fitted, simulated):
    """The first of ten years read 1 to 6 failures, and the same year on its own 1 to 7."""
    if simulated:
        monkeypatch.setattr(counts, "_EXACT_ITEM_GROUPS", 0)
    if fitted:
        monkeypatch.setitem(RESULTS, "covariance", COVARIANCE)
    settings = {**SETTINGS, "failure_cost": 102.0, **extra}
    alone = _run(settings)["strategy"]["total"]
    first = _run({**settings, "periods": 60})["strategy"]["yearly"][0]
    for key in ("failures", "planned", "parts", "cost"):
        assert first[key]["expected"] == pytest.approx(alone[key]["expected"], rel=1e-4, abs=1e-6)
        assert first[key]["interval"] == pytest.approx(alone[key]["interval"], rel=1e-4, abs=1e-6)


def test_the_ranges_are_the_counts_own():
    """Every number of failures and planned replacements, each drive from its own long simulation."""
    settings = {**SETTINGS, "_lead": 6.5, "strategy": "age", "replace_at": 14.0, "failure_cost": 100.0,
                "planned_cost": 40.0}
    out = _run(settings)["strategy"]["total"]
    rng = np.random.default_rng(11)
    d, n = surv.Weibull.from_params([60.0, 1.4]), 200_000
    fails, plans = np.zeros(n), np.zeros(n)
    for a in range(1, 13):
        put_in, life = np.full(n, -float(a)), d.qf(d.ff(float(a)) + rng.uniform(size=n) * d.sf(float(a)))
        for _ in range(8):
            failed, due = put_in + life, np.maximum(put_in + 14.0, 6.5)
            put_in = np.minimum(failed, due)
            inside = (put_in >= 6.5) & (put_in < 18.5)
            fails += inside & (failed < due)
            plans += inside & (failed >= due)
            life = d.qf(rng.uniform(size=n))
    for key, count in (("failures", fails), ("planned", plans), ("parts", fails + plans),
                       ("cost", 100 * fails + 40 * plans)):
        assert out[key]["expected"] == pytest.approx(count.mean(), abs=5 * count.std() / np.sqrt(n))
        assert out[key]["interval"] == [np.quantile(count, q, method="inverted_cdf") for q in (0.05, 0.95)]


def test_the_failures_past_the_data_are_part_of_the_forecasts_own():
    """A note said 3.13 first failures beside a total of 3.03, repeats included: it had counted from today,
    not from the start, and for items replaced at the start too."""
    results = {**RESULTS, "data_range": {"last_seen": 20.0}}

    def note(settings, items=ITEMS):
        fs._LIFE_MEMO.clear()
        out = fs._compute_life(fs._LifeInputs("m", "Drives", results, settings, items, False, None))
        return out, next((w for w in out.get("warnings") or [] if "expected first failures" in w), None)

    d = surv.Weibull.from_params([60.0, 1.4])
    out, text = note(LATER)
    first = sum(float((d.sf(a + 6.5) - d.sf(a + 18.5)) / d.sf(a)) for a in range(1, 13))
    past = sum(float((d.sf(max(a + 6.5, 20.0)) - d.sf(a + 18.5)) / d.sf(a)) for a in range(2, 13))
    assert first < out["expected"]
    assert text.startswith(f"{past:.3g} of the {first:.3g} expected first failures")
    assert note(PLAN, OLD)[1] is None  # replaced at the start: none of their own failures are left to count
