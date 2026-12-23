"""Overhaul every X, replace after N overhauls (RePyability 0.20's overhaul-and-replace policy)."""

import math

import mongomock
import numpy as np
import pytest

from backend.fitting import FitError
from backend.services.overhaul_replace import headline, optimal_overhaul_replace
from backend.tests.test_mcp import _ok
from backend.tests.test_mcp_plans import FREE, PRO, _call, env  # noqa: F401

CROW = {"model_id": "crow_amsaa", "params": [100.0, 2.5]}
COSTS = {"cost_repair": 1, "cost_overhaul": 5, "cost_replace": 20, "overhaul_restores": 40}


def _cif(t, alpha, beta):
    return (np.asarray(t, dtype=float) / alpha) ** beta


def _brute(alpha, beta, cr, co, cp, f, kmax):
    """The cost rate g(X, K) written out from scratch (not RePyability's code) and minimised on a
    fine grid: periods of X, an overhaul keeps a share f of the age, a replacement after K periods."""
    best = (math.inf, None, None)
    for k in range(1, kmax + 1):
        x = np.linspace(5.0, 1500.0, 300_000)
        v = np.zeros_like(x)
        repairs = np.zeros_like(x)
        for _ in range(k):
            repairs += _cif(v + x, alpha, beta) - _cif(v, alpha, beta)
            v = f * (v + x)
        g = (cr * repairs + (k - 1) * co + cp) / (k * x)
        i = int(np.argmin(g))
        if g[i] < best[0]:
            best = (float(g[i]), float(x[i]), k)
    return best


def test_the_library_example_and_a_brute_force_grid_agree():
    out = optimal_overhaul_replace(CROW, **COSTS, unit="hours", max_overhauls=4)
    b = out["best"]
    # RePyability's own docstring example: K = 2 periods (one overhaul), X = 177.7, g = 0.1172.
    assert (b["overhauls"], b["cycles"]) == (1, 2)
    assert b["interval"] == pytest.approx(177.7, abs=0.05) and b["cost_rate"] == pytest.approx(0.1172, abs=5e-5)
    g, x, k = _brute(100.0, 2.5, 1.0, 5.0, 20.0, 0.6, 5)
    assert k == b["cycles"] and x == pytest.approx(b["interval"], rel=2e-3) and g == pytest.approx(b["cost_rate"], rel=1e-6)
    # The table's best X for each N is the minimum of its own row, and the best row is the best plan.
    rows = out["by_overhauls"]
    assert [r["overhauls"] for r in rows] == [0, 1, 2, 3, 4]
    assert min(rows, key=lambda r: r["cost_rate"])["best"] and rows[1]["best"]
    for r in rows:
        gk, xk, _ = _brute(100.0, 2.5, 1.0, 5.0, 20.0, 0.6, 1) if r["overhauls"] == 0 else (None, None, None)
        if gk is not None:
            assert r["interval"] == pytest.approx(xk, rel=2e-3)
    # Repairs per cycle come back from the cost rate.
    assert b["repairs_per_cycle"] == pytest.approx((b["cost_rate"] * 2 * b["interval"] - 5 - 20) / 1.0, rel=1e-9)


def test_replace_only_matches_the_closed_form():
    # N = 0: g(T) = (cr (T/a)^b + cp) / T, lowest at T* = a (cp / (cr (b - 1)))^(1/b).
    out = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [1000.0, 2.0]}, cost_repair=100,
                                   cost_overhaul=500, cost_replace=1000, overhaul_restores=50, unit="hours")
    ro = next(c for c in out["comparisons"] if c["id"] == "replace_only")
    assert ro["interval"] == pytest.approx(1000.0 * (1000 / 100) ** 0.5, rel=1e-6)
    assert out["by_overhauls"][0]["interval"] == pytest.approx(ro["interval"], rel=1e-12)
    ids = {c["id"] for c in out["comparisons"]}
    assert ids == {"run_to_failure", "overhaul_only", "replace_only"}
    assert all(c["saving_pct"] is None or c["saving_pct"] > -100 for c in out["comparisons"])


def test_a_cheaper_plan_of_another_kind_is_said():
    # In the library example, overhauling forever (no replacement) is cheaper than any plan up to 4 overhauls.
    out = optimal_overhaul_replace(CROW, **COSTS, max_overhauls=4)
    assert out["cheaper"] in ("overhaul_only", "run_to_failure")
    assert any("cost rate" in w and "lower" in w for w in out["warnings"])
    assert "less than it" in out["sentence"]


def _never_replaced(alpha, beta, cr, co, f, x, periods=4000):
    """Overhaul every x and never replace, from scratch: the age just after an overhaul settles at
    f x / (1 - f), so the long-run rate is one settled period's repairs and overhaul over x."""
    v = f * x / (1 - f)
    return (cr * (_cif(v + x, alpha, beta) - _cif(v, alpha, beta)) + co) / x


def test_overhaul_only_is_exact_never_replacing():
    """RePyability 0.20 prices "overhaul only" itself (never replace). The app used a stand-in, a
    replacement after 400 periods at the overhaul's price, which came out a little cheap: in the
    library example 0.11266 a unit of time at 74.0, where never replacing costs 0.11293 at 73.8
    (an intentional change, for What's new)."""
    out = optimal_overhaul_replace(CROW, **COSTS, max_overhauls=4)
    only = next(c for c in out["comparisons"] if c["id"] == "overhaul_only")
    assert only["interval"] == pytest.approx(73.7908, abs=1e-3)
    assert only["cost_rate"] == pytest.approx(0.112932, abs=1e-6)
    x = np.linspace(60.0, 90.0, 300_001)
    g = _never_replaced(100.0, 2.5, 1.0, 5.0, 0.6, x)
    i = int(np.argmin(g))
    assert only["cost_rate"] == pytest.approx(float(g[i]), rel=1e-7)
    assert only["interval"] == pytest.approx(float(x[i]), abs=1e-2)
    # The best overhaul-and-replace rule is unchanged: overhaul every 177.7, replace after 1 overhaul.
    assert out["best"]["overhauls"] == 1 and out["best"]["interval"] == pytest.approx(177.70, abs=0.01)
    assert out["best"]["cost_rate"] == pytest.approx(0.117238, abs=1e-6)
    assert out["cheaper"] == "overhaul_only"


def test_no_wear_out_means_repair_on_failure():
    out = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [100.0, 1.0]}, **COSTS)
    assert out["pays"] is False and out["best"] is None and "Repair it when it fails" in out["sentence"]


def test_units_follow_the_model_and_scale():
    a = optimal_overhaul_replace(CROW, **COSTS, unit="Flight hours", max_overhauls=4)
    b = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [200.0, 2.5]}, **COSTS, unit="Flight hours",
                                 max_overhauls=4)
    assert a["unit"] == "Flight hours" and "Flight hours" in a["sentence"]
    # Twice the time scale: twice the interval, half the cost rate.
    assert b["best"]["interval"] == pytest.approx(2 * a["best"]["interval"], rel=1e-6)
    assert b["best"]["cost_rate"] == pytest.approx(a["best"]["cost_rate"] / 2, rel=1e-6)


def test_downtime_is_costed():
    plain = optimal_overhaul_replace(CROW, **COSTS, max_overhauls=4)
    down = optimal_overhaul_replace(CROW, **{**COSTS, "cost_overhaul": 3, "cost_replace": 10}, max_overhauls=4,
                                    downtime_overhaul=2, downtime_replace=5, downtime_cost=2)
    assert down["costs"]["overhaul"] == 7 and down["costs"]["replace"] == 20
    with pytest.raises(FitError, match="cost of an hour down"):
        optimal_overhaul_replace(CROW, **COSTS, downtime_repair=1)
    assert plain["best"]["interval"] != down["best"]["interval"]


def test_a_unit_thats_never_overhauled_is_replaced_at_the_two_cost_optimum():
    """Repairs and a replacement only. Power law alpha 1000, beta 2: g(T) = (100 (T/1000)^2 + 1000) / T is
    lowest at T = 1000 sqrt(10) = 3162.3, where it's 0.63246; at 5,000 it's (2500 + 1000) / 5000 = 0.7."""
    m = {"model_id": "crow_amsaa", "params": [1000.0, 2.0]}
    out = optimal_overhaul_replace(m, cost_repair=100, cost_replace=1000, unit="hours", current_interval=5000)
    assert out["replace_only"] is True and out["best"]["overhauls"] == 0
    assert out["best"]["interval"] == pytest.approx(3162.28, abs=0.01)
    assert out["best"]["cost_rate"] == pytest.approx(0.632456, abs=1e-6)
    assert out["best"]["repairs_per_cycle"] == pytest.approx(10.0, rel=1e-6)
    by = {c["id"]: c for c in out["comparisons"]}
    assert set(by) == {"run_to_failure", "now"}
    assert by["now"]["cost_rate"] == pytest.approx(0.7) and by["now"]["vs_best_pct"] == pytest.approx(10.68, abs=0.01)
    # Replacing at the n-th failure is a little cheaper here: said, with nothing about overhauls. For a power
    # law the n-th comes, on average, at alpha Gamma(n + 1/beta) / Gamma(n).
    assert out["cheaper"] == "run_to_failure"
    rtf = by["run_to_failure"]
    n = rtf["failure_count"]
    assert rtf["expected_time"] == pytest.approx(1000 * math.exp(math.lgamma(n + 0.5) - math.lgamma(n)), rel=1e-6)
    assert rtf["cost_rate"] == pytest.approx((100 * (n - 1) + 1000) / rtf["expected_time"], rel=1e-6)
    said = " ".join([out["sentence"], *out["warnings"], *out["assumptions"]])
    assert "overhaul-and-replace" not in said and "not discounted" in said
    assert out["costs"]["overhaul"] is None and len(out["by_overhauls"]) == 1
    from backend.recurrent import optimal_overhaul
    two = optimal_overhaul(m, 100, 1000, data_end=2000)
    assert two["optimal"]["interval"] == pytest.approx(out["best"]["interval"], rel=1e-6)
    # Renewed at 2,000, where the record ends: (400 + 1000) / 2000 = 0.7.
    assert two["at_end"] == {"t": 2000.0, "cost_rate": pytest.approx(0.7), "above_pct": pytest.approx(10.68, abs=0.01)}


def test_how_far_the_interval_can_move_and_what_sooner_or_later_costs():
    """Alpha 1000, beta 2, a repair 100 and a replacement 1,000: g(T) = T / 10,000 + 1,000 / T, 0.63246 at
    3,162.3. Half or twice that interval costs 1.25 times as much; within 1% is where g(T) = 1.01 g*."""
    m = {"model_id": "crow_amsaa", "params": [1000.0, 2.0]}
    out = optimal_overhaul_replace(m, cost_repair=100, cost_replace=1000, unit="hours", use_per_year=8000)
    half, twice = out["either_side"]
    best = out["best"]
    assert (half["id"], twice["id"]) == ("half", "twice")
    assert half["interval"] == pytest.approx(best["interval"] / 2) and twice["interval"] == pytest.approx(best["interval"] * 2)
    assert half["vs_best_pct"] == pytest.approx(25.0, abs=1e-6) and twice["vs_best_pct"] == pytest.approx(25.0, abs=1e-6)
    near, g = out["near_best"], 1.01 * best["cost_rate"]
    # T^2 / 10,000 - g T + 1,000 = 0
    ends = sorted(np.roots([1e-4, -g, 1000.0]).real)
    assert near["pct"] == 1.0 and [near["from"], near["to"]] == pytest.approx(ends, rel=1e-6)
    assert out["use_per_year"] == 8000
    # An overhaul-and-replace plan has the range at its own number of overhauls, and no half or twice.
    out = optimal_overhaul_replace(CROW, **COSTS, unit="hours", max_overhauls=4)
    assert out["either_side"] == [] and out["use_per_year"] is None
    assert out["near_best"]["from"] < out["best"]["interval"] < out["near_best"]["to"]
    with pytest.raises(FitError, match="use a year"):
        optimal_overhaul_replace(m, cost_repair=100, cost_replace=1000, use_per_year=0)


def test_a_replacement_cheaper_than_a_repair_is_refused():
    with pytest.raises(FitError, match="more than a repair"):
        optimal_overhaul_replace(CROW, cost_repair=100, cost_replace=50)
    # Half the overhaul's figures isn't a unit without overhauls.
    with pytest.raises(FitError, match="takes off"):
        optimal_overhaul_replace(CROW, cost_repair=1, cost_overhaul=5, cost_replace=20)


@pytest.mark.parametrize("bad,match", [
    ({"cost_overhaul": 0.5}, "more than a repair"),
    ({"overhaul_restores": 0}, "takes off none"),
    ({"overhaul_restores": 120}, "percentage"),
    ({"cost_replace": None}, "replacement cost"),
])
def test_inputs_it_cant_use_say_what_to_do(bad, match):
    with pytest.raises(FitError, match=match):
        optimal_overhaul_replace(CROW, **{**COSTS, **bad})


def test_rest_route_free_saved_model_and_saved_analysis(monkeypatch):
    from backend.auth import get_current_user
    from backend.services import recurrent as recurrent_service
    from backend.tests.test_recurrent import _client

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    # A Free account (no plan): exact maths is free.
    app.dependency_overrides[get_current_user] = lambda: {"uid": "free-a", "email": "a@x.com", "name": "A"}
    try:
        doc = recurrent_service.save_from_params(test_db, "Gearbox", "crow_amsaa",
                                                 [{"name": "alpha", "value": 100.0}, {"name": "beta", "value": 2.5}],
                                                 1000, "Flight hours", "free-a")
        body = {**COSTS, "max_overhauls": 4}
        r = client.post("/api/strategy/overhaul-replace", json={**body, "recurrent_model_id": doc.id})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["unit"] == "Flight hours" and out["best"]["cycles"] == 2
        inline = client.post("/api/strategy/overhaul-replace", json={**body, "form": "crow_amsaa",
                                                                      "params": [100.0, 2.5]}).json()
        assert inline["best"]["cost_rate"] == pytest.approx(out["best"]["cost_rate"], rel=1e-9)
        assert client.post("/api/strategy/overhaul-replace", json={**body, "recurrent_model_id": "nope"}).status_code == 404
        bad = client.post("/api/strategy/overhaul-replace", json={**body, "form": "crow_amsaa", "params": [100.0, 2.5],
                                                                   "cost_overhaul": 0.5})
        assert bad.status_code == 422 and "more than a repair" in bad.json()["detail"]
        # Saved as a strategy analysis: recomputed on the server from the inputs.
        saved = client.post("/api/strategy/analyses", json={"name": "Gearbox plan", "kind": "overhaul_replace",
                                                            "inputs": {**body, "form": "crow_amsaa",
                                                                       "params": [{"name": "alpha", "value": 100.0},
                                                                                  {"name": "beta", "value": 2.5}],
                                                                       "unit": "Flight hours"}})
        assert saved.status_code == 200, saved.text
        assert saved.json()["results"]["best"]["cycles"] == 2
        listed = client.get("/api/strategy/analyses").json()["analyses"]
        assert any(a["kind"] == "overhaul_replace" and "Overhauls before replacement: 1" in a["headline"] for a in listed)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.usefixtures("mcp_on")
def test_mcp_action_free_and_pro_and_saved_model(env):  # noqa: F811
    from backend.services import recurrent as recurrent_service

    args = {"action": "optimal_overhaul_replace", **COSTS, "form": "crow_amsaa", "params": [100.0, 2.5],
            "unit": "hours", "max_overhauls": 4}
    pro = _ok(_call(env.oauth[PRO], "analyse", args))
    assert pro["best"]["cycles"] == 2 and "curve" not in pro and "curve_omitted" in pro
    # Exact, so a Free account gets it within its allowance.
    free = _ok(_call(env.oauth[FREE], "analyse", args))
    assert free["best"] == pro["best"]
    doc = recurrent_service.save_from_params(env.db, "Gearbox", "crow_amsaa",
                                             [{"name": "alpha", "value": 100.0}, {"name": "beta", "value": 2.5}],
                                             1000, "Flight hours", PRO)
    by_id = _ok(_call(env.oauth[PRO], "analyse", {"action": "optimal_overhaul_replace", **COSTS,
                                                   "model_id": doc.id, "max_overhauls": 4, "include_curve": True}))
    assert by_id["unit"] == "Flight hours" and by_id["curve"]["series"]
    assert by_id["best"]["cost_rate"] == pytest.approx(pro["best"]["cost_rate"], rel=1e-9)


def test_a_strategy_saved_for_a_model_on_a_position_names_its_row(monkeypatch):
    """The Explorer shows a Strategy item under a model's row only once a strategy is saved for it:
    the list says which row (the link id it was saved with)."""
    from backend.auth import get_current_user
    from backend.tests.test_recurrent import _client

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "u1", "email": "a@x.com", "name": "A"}
    try:
        inputs = {**COSTS, "form": "crow_amsaa", "params": [100.0, 2.5], "max_overhauls": 4}
        client.post("/api/strategy/analyses", json={"name": "Plain", "kind": "overhaul_replace", "inputs": inputs})
        client.post("/api/strategy/analyses", json={"name": "On a row", "kind": "overhaul_replace",
                                                    "inputs": {**inputs, "position_link_id": "L-1",
                                                               "position_id": "P-1"}})
        rows = {a["name"]: a for a in client.get("/api/strategy/analyses").json()["analyses"]}
        assert "position_link_id" not in rows["Plain"] and rows["On a row"]["position_link_id"] == "L-1"
    finally:
        app.dependency_overrides.clear()


def test_a_cheaper_plan_is_said_as_a_share_of_the_best_plan():
    """Overhaul only at about 37.34/h against the best overhaul-and-replace plan at about 39.31/h
    costs 5.0% less (37.34 / 39.31 - 1), not 5.3% (the best plan's excess over overhaul only)."""
    out = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [500.0, 2.2]}, cost_repair=2000,
                                   cost_overhaul=15000, cost_replace=60000, overhaul_restores=60, unit="hours")
    only = next(c for c in out["comparisons"] if c["id"] == "overhaul_only")
    assert out["cheaper"] == "overhaul_only"
    assert only["vs_best_pct"] == pytest.approx((only["cost_rate"] / out["best"]["cost_rate"] - 1) * 100)
    assert only["vs_best_pct"] == pytest.approx(-5.0, abs=0.05)
    assert "costs 5.0% less than it" in out["sentence"]
    assert any("cost rate 5.0% lower than the best" in w for w in out["warnings"])
    assert not any("5.3%" in w for w in out["warnings"]) and "5.3%" not in out["sentence"]


def test_a_constant_rate_unit_runs_to_failure_at_the_repair_rate():
    """#1177 (SUP-J05): failures at a constant rate (Crow-AMSAA beta 1, one per 25,000 h). Running to
    failure means repairing every failure for ever: 1,200 / 25,000 = 0.048 an hour. It showed 0.05565,
    replacing at the 30th failure: 0.048 + 5,740 / (30 x 25,000)."""
    out = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [25000.0, 1.0]}, cost_repair=1200,
                                   cost_overhaul=3000, cost_replace=6940, overhaul_restores=60)
    assert out["pays"] is False
    [rtf] = out["comparisons"]
    assert rtf["id"] == "run_to_failure" and "never replace" in rtf["label"]
    assert rtf["cost_rate"] == pytest.approx(1200 / 25000, rel=1e-9)
    assert "failure_count" not in rtf


def test_the_saved_list_gives_the_interval_as_the_page_rounds_it():
    # Crow-AMSAA 4,000 / 1.9, a repair at 5,000 and a replacement at 60,000: X* = 4,000 (12 / 0.9)^(1 / 1.9).
    r = optimal_overhaul_replace({"model_id": "crow_amsaa", "params": [4000.0, 1.9]}, cost_repair=5000,
                                 cost_replace=60000, unit="Hours")
    assert r["best"]["interval"] == pytest.approx(4000 * (12 / 0.9) ** (1 / 1.9), rel=1e-4)
    assert headline(r) == "Optimal replacement interval: 15,600 hours"


def test_a_saved_replacement_keeps_the_fits_range_and_how_far_past_the_record_it_is(monkeypatch):
    """One unit, five failures, its record ending at 24,000 h: the saved answer has the range and the
    distance past the record that Plan ahead › Overhaul interval gives, and typed parameters have neither."""
    from backend.auth import get_current_user
    from backend.tests.test_recurrent import _client

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    app.dependency_overrides[get_current_user] = lambda: {"uid": "u1", "email": "a@x.com", "name": "A"}
    try:
        csv = "unit,hours\n" + "\n".join(f"T-4,{t}" for t in (6100, 11800, 16200, 19900, 22300))
        fit = client.post("/api/recurrent/models", files={"file": ("t4.csv", csv.encode(), "text/csv")},
                          data={"name": "Final drive", "i": "unit", "x": "hours", "record_end": "24000", "unit": "hours"})
        assert fit.status_code == 200, fit.text
        doc = fit.json()
        params = [{"name": p["name"], "value": p["value"]} for p in doc["results"]["params"]]
        costs = {"cost_repair": 25000, "cost_replace": 180000}
        plan = client.post(f"/api/recurrent/models/{doc['id']}/overhaul",
                           json={"cost_repair": 25000, "cost_overhaul": 180000}).json()
        assert plan["interval_range"]["ci"][1] is None and plan["beyond_data"]["data_end"] == 24000
        inputs = {**costs, "form": "crow_amsaa", "params": params, "unit": "hours", "model_id": doc["id"]}

        def save(extra):
            r = client.post("/api/strategy/analyses", json={"name": "Drive", "kind": "overhaul_replace",
                                                            "inputs": {**inputs, **extra}})
            assert r.status_code == 200, r.text
            return r.json()["results"]

        live = client.post("/api/strategy/overhaul-replace", json={**costs, "recurrent_model_id": doc["id"]}).json()
        for out in (save({}), live):
            assert out["best"]["interval"] == pytest.approx(plan["optimal"]["interval"], rel=1e-3)
            assert out["interval_range"]["ci"][0] == pytest.approx(plan["interval_range"]["ci"][0], rel=1e-6)
            assert out["interval_range"]["ci"][1] is None and "no upper end" in out["interval_range"]["reason"]
            assert out["beyond_data"]["times"] == pytest.approx(plan["beyond_data"]["times"], rel=1e-3)
            # One system, so where its record ends against the interval is said too, and the plan that counts
            # failures is the same one on both.
            assert out["at_end"]["t"] == 24000
            assert out["at_end"]["above_pct"] == pytest.approx(plan["at_end"]["above_pct"], rel=1e-3)
            assert out["at_end"]["failures"] == 5  # so "at the 9th failure" can be read against the ones it has had
            counted = next(c for c in out["comparisons"] if c["id"] == "run_to_failure")
            assert counted["failure_count"] == plan["failure_limit"]["failure_count"]
            assert counted["cost_rate"] == pytest.approx(plan["failure_limit"]["cost_rate"], rel=1e-3)
            assert "either" not in out and "repairs_only" not in out
        # Saved from Plan ahead › Overhaul interval, where the renewal may be either: kept, so it's worded the same.
        # What repairs alone cost is kept too: the page it's saved from compares the interval with that.
        either = save({"either": True})
        assert either["either"] is True
        assert "An overhaul or a replacement makes it as good as new." in either["assumptions"]
        assert either["repairs_only"]["horizon"] == pytest.approx(plan["never_overhaul"]["horizon"], rel=1e-3)
        assert either["repairs_only"]["cost_rate"] == pytest.approx(plan["never_overhaul"]["cost_rate"], rel=1e-3)
        assert either["repairs_only"]["saving_pct"] == pytest.approx(plan["saving_pct"], rel=1e-3)
        # Downtime is part of each cost, so of the range too: it follows the interval.
        down = save({"downtime_replace": 100, "downtime_cost": 900})
        assert down["interval_range"]["ci"][0] > plan["interval_range"]["ci"][0]
        # Other parameters than the model's (it has been fitted again since): no range that isn't theirs.
        assert "interval_range" not in save({"params": [params[0], {"name": "beta", "value": 2.5}]})
        assert "interval_range" not in save({"model_id": None})
        # Overhauled on the way: how far past the record its replacement is, no range for the plan's X.
        both = save({"cost_overhaul": 60000, "overhaul_restores": 50})
        assert "interval_range" not in both and both["beyond_data"]["times"] > 1
    finally:
        app.dependency_overrides.clear()
