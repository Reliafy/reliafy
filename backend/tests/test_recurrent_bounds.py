"""#81: repairable systems — β's confidence interval decides the growth
verdict; ROCOF / MTBF bounds and the demonstrated MTBF (Crow's exact bounds
where the test design allows); the Laplace and MIL-HDBK-189C trend tests; AIC,
BIC and the Cramér-von Mises goodness-of-fit test; per-system residuals; and
Cox-Lewis as an alternative model. Every number is checked against SurPyval
called directly on the same data."""

import json

import mongomock
import numpy as np
import pandas as pd
import pytest
from surpyval.recurrent import CoxLewis, CrowAMSAA, Duane, HPP, laplace, mil_hdbk_189c

from backend.tests.test_mcp import A, _call, _ok, env  # noqa: F401 - env is a fixture

# Three systems, each observed from 0 to 300 hours: a time-terminated test.
TIMES = {"A": [100, 180, 240, 280], "B": [120, 210, 270], "C": [90, 160, 220, 260, 290]}
END = 300.0


def _frame(times=TIMES, end=END) -> pd.DataFrame:
    return pd.DataFrame([{"system": s, "time": t, "obs_end": end} for s, ts in times.items() for t in ts])


def _arrays(times=TIMES):
    x = np.array([t for ts in times.values() for t in ts], dtype=float)
    i = np.array([s for s, ts in times.items() for _ in ts])
    return x, i


MAPPING = {"i": "system", "x": "time", "tr": "obs_end"}


def _ended(x, i, ends, tl=None):
    """``x``, ``i``, ``c`` (and ``tl``) with each system's end of observation
    as a ``c = 1`` row: how Reliafy gives SurPyval its windows (``tr`` is right
    truncation since SurPyval 0.25)."""
    ends = np.broadcast_to(np.asarray(ends, dtype=float), np.shape(x))
    first = {s: k for k, s in reversed(list(enumerate(i)))}
    systems = list(dict.fromkeys(i.tolist()))
    end_of = {s: float(ends[i == s].max()) for s in systems}
    out = {"x": np.r_[x, [end_of[s] for s in systems]], "i": np.r_[i, systems],
           "c": np.r_[np.zeros(x.size, dtype=int), np.ones(len(systems), dtype=int)]}
    if tl is not None:
        out["tl"] = np.r_[tl, [tl[first[s]] for s in systems]]
    return out


def _ref(fitter=CrowAMSAA, times=TIMES, end=END):
    x, i = _arrays(times)
    return fitter.fit(**_ended(x, i, end))


def _fit(model_id="crow_amsaa", df=None, mapping=MAPPING):
    from backend import recurrent as rec

    payload, cache_id = rec.fit(_frame() if df is None else df, mapping, model_id, "hours")
    json.dumps(payload, allow_nan=False)
    return payload, cache_id


# ---- β's interval and the growth verdict ----------------------------------------


def test_beta_interval_matches_surpyval_and_decides_the_verdict():
    r, _ = _fit()
    ref = _ref()
    lo, hi = ref.param_cb("beta", alpha_ci=0.10)
    assert r["beta"] == pytest.approx(ref.params[1], rel=1e-9)
    assert r["beta_ci"] == pytest.approx([lo, hi], rel=1e-9)
    assert {p["name"]: p["ci"] for p in r["params"]}["beta"] == pytest.approx([lo, hi], rel=1e-9)
    assert lo > 1 and r["growth"] == "deteriorating"
    b = r["growth_basis"]
    assert b["rule"] == "interval" and b["no_trend"] == 1.0 and b["level"] == 0.90
    assert b["ci"] == pytest.approx([lo, hi], rel=1e-9)


def test_interval_that_includes_one_is_stable_even_outside_the_old_band():
    """β = 1.3 would have been 'deteriorating' under the fixed 0.95–1.05 band;
    with only a handful of events its interval includes 1, so the data don't
    show a trend."""
    times = {"S1": [300, 700, 1000, 1250, 1450, 1600]}
    df = pd.DataFrame({"system": "S1", "time": times["S1"]})
    r, _ = _fit(df=df, mapping={"i": "system", "x": "time"})
    x = np.array(times["S1"], dtype=float)
    ref = CrowAMSAA.fit(x=x, i=np.array(["S1"] * x.size))
    lo, hi = ref.param_cb("beta", alpha_ci=0.10)
    assert not 0.95 <= r["beta"] <= 1.05
    assert lo < 1 < hi
    assert r["growth"] == "stable" and r["growth_basis"]["ci"] == pytest.approx([lo, hi], rel=1e-9)


def test_duane_shape_interval_is_its_alpha():
    """Duane's shape interval is Crow-AMSAA's β interval: the same process and
    likelihood. SurPyval 0.26's own Duane interval is too narrow (its Hessian
    step), so the app takes it from the Crow-AMSAA fit there; from 0.27 it is
    SurPyval's own, a numerical Hessian that agrees with Crow-AMSAA's to about
    2e-5 relative."""
    from backend import recurrent as rec

    r, _ = _fit("duane")
    crow, _ = _fit("crow_amsaa")
    assert r["beta_ci"] == pytest.approx(crow["beta_ci"], rel=1e-4)
    assert r["growth_basis"]["parameter"] == "alpha"
    if not rec.duane_needs_twin():
        ref = _ref(Duane)
        assert r["beta_ci"] == pytest.approx(ref.param_cb("alpha", alpha_ci=0.10), rel=1e-6)


def test_from_params_has_no_interval_so_the_value_decides():
    from backend import recurrent as rec

    for beta, want in ((1.02, "deteriorating"), (1.0, "stable"), (0.98, "improving")):
        r, _ = rec.fit_from_params("crow_amsaa", [{"name": "alpha", "value": 100}, {"name": "beta", "value": beta}],
                                   1000, "hours")
        assert r["growth"] == want and r["growth_basis"]["rule"] == "value" and r["beta_ci"] is None
        assert r["trend_tests"] == [] and r["rocof"] == pytest.approx(
            float(CrowAMSAA.from_params([100, beta]).iif(1000.0)), rel=1e-12)


# ---- ROCOF / MTBF bounds and the demonstrated MTBF ---------------------------------


def test_time_terminated_crow_amsaa_gets_crow_exact_bounds():
    r, _ = _fit()
    ref = _ref()
    assert r["end_of_observation"] == END
    assert r["bounds_method"] == "crow"
    assert r["rocof"] == pytest.approx(float(ref.iif(END)), rel=1e-12)
    assert r["mtbf"] == pytest.approx(float(ref.mtbf(END)), rel=1e-12)
    assert r["mtbf_ci"] == pytest.approx(ref.mtbf_cb(END, alpha_ci=0.10, method="exact"), rel=1e-9)
    assert r["rocof_ci"] == pytest.approx(ref.iif_cb(END, alpha_ci=0.10, method="exact"), rel=1e-9)
    dm = r["demonstrated_mtbf"]
    assert dm["method"] == "crow" and dm["confidence"] == 0.9 and dm["at"] == END
    assert dm["lower"] == pytest.approx(float(ref.mtbf_cb(END, alpha_ci=0.10, bound="lower", method="exact")),
                                        rel=1e-9)
    assert dm["lower"] < r["mtbf"]


def test_duane_gets_crow_amsaa_exact_bounds():
    """ANA-RCE-04: Duane is the same power law and likelihood as Crow-AMSAA (its α is Crow's β), and
    the page says its bounds match Crow-AMSAA's. On a time-terminated test it got Wald bounds instead:
    demonstrated MTBF >= 123 h against Crow's exact >= 121 h on the reviewed growth test, optimistic.
    It now takes Crow's exact bounds, the same numbers as the Crow-AMSAA fit, in both test designs."""
    duane, _ = _fit("duane")
    crow, _ = _fit("crow_amsaa")
    assert duane["bounds_method"] == "crow" and duane["demonstrated_mtbf"]["method"] == "crow"
    for key in ("mtbf", "rocof"):
        assert duane[key] == pytest.approx(crow[key], rel=1e-5)
    for key in ("mtbf_ci", "rocof_ci"):
        assert duane[key] == pytest.approx(crow[key], rel=1e-5)
    assert duane["demonstrated_mtbf"]["lower"] == pytest.approx(crow["demonstrated_mtbf"]["lower"], rel=1e-5)
    # Unequal windows: no exact bounds for either; both Wald, and the same.
    df = _frame()
    df.loc[df.system == "B", "obs_end"] = 280.0
    duane, _ = _fit("duane", df=df)
    crow, _ = _fit("crow_amsaa", df=df)
    assert duane["bounds_method"] == crow["bounds_method"] == "wald"
    assert duane["demonstrated_mtbf"]["lower"] == pytest.approx(crow["demonstrated_mtbf"]["lower"], rel=1e-5)


def test_duane_single_system_failure_terminated_matches_crow():
    """The MIL-HDBK-189C single-system test (stopped at the 10th failure, 2000 h) fitted as Duane:
    Crow's exact demonstrated MTBF, as for Crow-AMSAA."""
    x = [40, 110, 210, 340, 500, 690, 920, 1180, 1480, 1800, 2000]
    c = [0] * 10 + [1]
    df = pd.DataFrame({"system": "P1", "time": x, "c": c})
    r, _ = _fit("duane", df=df, mapping={"i": "system", "x": "time", "c": "c"})
    ref = CrowAMSAA.fit(x, c=c)
    assert r["bounds_method"] == "crow"
    assert r["demonstrated_mtbf"]["lower"] == pytest.approx(
        float(ref.mtbf_cb(2000.0, alpha_ci=0.10, bound="lower", method="exact")), rel=1e-6)


def test_mil_hdbk_189c_single_system_example():
    """SurPyval's documented growth test: one prototype stopped at 2000 h
    (a c = 1 end-of-test row), demonstrated MTBF 300 h."""
    x = [40, 110, 210, 340, 500, 690, 920, 1180, 1480, 1800, 2000]
    c = [0] * 10 + [1]
    df = pd.DataFrame({"system": "P1", "time": x, "c": c})
    r, _ = _fit(df=df, mapping={"i": "system", "x": "time", "c": "c"})
    ref = CrowAMSAA.fit(x, c=c)
    assert r["mtbf"] == pytest.approx(300.0, abs=0.1)
    assert r["bounds_method"] == "crow"
    assert r["demonstrated_mtbf"]["lower"] == pytest.approx(
        float(ref.mtbf_cb(2000.0, alpha_ci=0.10, bound="lower", method="exact")), rel=1e-9)
    # The end-of-test row isn't an event: both trend tests see 10 failures.
    assert r["trend_tests"][0]["p_value"] == pytest.approx(laplace(x, c=c).p_value, rel=1e-12)
    assert r["trend_tests"][1]["p_value"] == pytest.approx(mil_hdbk_189c(x, c=c).p_value, rel=1e-12)


def test_unequal_windows_fall_back_to_wald_bounds():
    df = _frame()
    df.loc[df.system == "B", "obs_end"] = 280.0
    r, _ = _fit(df=df)
    x, i = _arrays()
    ref = CrowAMSAA.fit(**_ended(x, i, df["obs_end"].to_numpy(dtype=float)))
    assert r["bounds_method"] == "wald" and r["demonstrated_mtbf"]["method"] == "wald"
    assert r["mtbf_ci"] == pytest.approx(ref.mtbf_cb(END, alpha_ci=0.10), rel=1e-9)
    assert r["rocof_ci"] == pytest.approx(ref.iif_cb(END, alpha_ci=0.10), rel=1e-9)
    assert r["demonstrated_mtbf"]["lower"] == pytest.approx(
        float(ref.mtbf_cb(END, alpha_ci=0.10, bound="lower")), rel=1e-9)


def test_hpp_gets_exact_chi_square_bounds_and_no_growth_verdict():
    # A constant rate's bounds are exact (backend.exact_exponential; hand values in test_exact_exponential.py).
    from scipy.stats import chi2

    r, _ = _fit("hpp")
    ref = _ref(HPP)
    assert r["growth"] is None and r["beta"] is None
    assert r["mtbf"] == pytest.approx(float(ref.mtbf(END)), rel=1e-12)
    n, T = r["n_events"], r["n_events"] * r["mtbf"]  # every system watched to END: time-terminated
    assert r["mtbf_ci"] == pytest.approx([2 * T / chi2.ppf(0.95, 2 * n + 2), 2 * T / chi2.ppf(0.05, 2 * n)],
                                         rel=1e-9)
    assert r["bounds_method"] == "chi_square"


# ---- Trend tests ------------------------------------------------------------------


def test_trend_tests_match_surpyval_with_delayed_entry():
    """Each system tested on its own window, entry (tl) to close (tr)."""
    df = _frame()
    df["start"] = df.system.map({"A": 50.0, "B": 0.0, "C": 80.0})
    r, _ = _fit(df=df, mapping={**MAPPING, "tl": "start"})
    x, i = _arrays()
    tl, tr = df["start"].to_numpy(dtype=float), np.full(x.size, END)
    model = CrowAMSAA.fit(**_ended(x, i, tr, tl=tl))
    by_id = {t["id"]: t for t in r["trend_tests"]}
    assert set(by_id) == {"laplace", "mil_hdbk_189c"}
    for test_id in by_id:
        want = model.trend_test(test_id)
        assert by_id[test_id]["statistic"] == pytest.approx(want.statistic, rel=1e-12)
        assert by_id[test_id]["p_value"] == pytest.approx(want.p_value, rel=1e-12)
        assert by_id[test_id]["significant"] == (want.p_value < 0.05)
    assert by_id["mil_hdbk_189c"]["dof"] == model.trend_test("mil_hdbk_189c").dof
    # The model's tests are SurPyval's standalone ones on the same windows.
    windows = {s: (float(df[df.system == s]["start"].iloc[0]), END) for s in TIMES}
    T = {s: w[1] for s, w in windows.items()}
    TL = {s: w[0] for s, w in windows.items()}
    assert by_id["mil_hdbk_189c"]["p_value"] == pytest.approx(mil_hdbk_189c(x, i, T=T, tl=TL).p_value, rel=1e-12)
    assert by_id["laplace"]["p_value"] == pytest.approx(laplace(x, i, T=T, tl=TL).p_value, rel=1e-12)
    # ``trend`` (Laplace) is kept for older readers.
    assert r["trend"] == by_id["laplace"]


def test_trend_labels():
    r, _ = _fit()
    for t in r["trend_tests"]:
        assert t["trend"] in ("increasing", "decreasing", "no trend")
        if not t["significant"]:
            assert t["trend"] == "no trend"
    assert [t["test"] for t in r["trend_tests"]] == ["Laplace", "MIL-HDBK-189C"]


# ---- Goodness of fit --------------------------------------------------------------


def test_aic_bic_and_cramer_von_mises_match_surpyval():
    r, _ = _fit()
    ref = _ref()
    gof = {g["id"]: g["value"] for g in r["gof"]}
    assert gof["aic"] == pytest.approx(ref.aic(), rel=1e-9)
    assert gof["bic"] == pytest.approx(ref.bic(), rel=1e-9)
    assert gof["neg_ll"] == pytest.approx(ref.neg_ll(), rel=1e-9)
    cvm = ref.cramer_von_mises(n_boot=200, random_state=0)
    assert r["gof_test"]["statistic"] == pytest.approx(cvm.statistic, rel=1e-9)
    assert r["gof_test"]["p_value"] == pytest.approx(cvm.p_value, rel=1e-12)
    assert r["gof_test"]["n_boot"] == 200 and r["gof_test"]["adequate"] == (cvm.p_value >= 0.05)


def test_cramer_von_mises_replicates_shrink_and_stop_with_size():
    from backend import recurrent as rec

    model = _ref()
    assert rec.cramer_von_mises(model, 12)["n_boot"] == 200
    assert rec.cramer_von_mises(model, 4000)["n_boot"] == 100
    skipped = rec.cramer_von_mises(model, 20_000)
    assert skipped["p_value"] is None and "Skipped" in skipped["reason"]


def test_refit_for_the_live_model_skips_the_bootstrap():
    r, _ = _fit()
    from backend import recurrent as rec

    payload, _ = rec.fit(_frame(), MAPPING, "crow_amsaa", "hours", gof_test=False)
    assert payload["gof_test"] is None and payload["trend_tests"] == r["trend_tests"]


def test_system_residuals_are_surpyvals_martingale_residuals():
    r, _ = _fit()
    ref = _ref()
    res = dict(zip(ref.data.item_ids, ref.residuals("martingale")))  # the units once each (0.31: ids is per row)
    rows = r["system_residuals"]
    assert [row["system"] for row in rows] == sorted(res, key=lambda s: -res[s])
    for row in rows:
        assert row["excess"] == pytest.approx(res[row["system"]], abs=1e-9)
        assert row["failures"] == len(TIMES[row["system"]])
        assert row["expected"] == pytest.approx(float(ref.cif(END)), rel=1e-9)


# ---- Cox-Lewis --------------------------------------------------------------------


def test_cox_lewis_fit_matches_surpyval_and_its_slope_decides():
    from backend import recurrent as rec

    r, cache_id = _fit("cox_lewis")
    ref = _ref(CoxLewis)
    assert [p["name"] for p in r["params"]] == ["alpha", "beta"]
    assert [p["value"] for p in r["params"]] == pytest.approx(ref.params, rel=1e-6)
    lo, hi = ref.param_cb("beta", alpha_ci=0.10)
    assert r["growth_basis"]["no_trend"] == 0.0 and r["growth_basis"]["ci"] == pytest.approx([lo, hi], rel=1e-6)
    assert r["growth"] == ("deteriorating" if lo > 0 else "improving" if hi < 0 else "stable")
    assert r["beta"] is None and r["beta_ci"] is None  # not a power-law shape
    assert r["rocof"] == pytest.approx(float(ref.iif(END)), rel=1e-6)
    assert r["bounds_method"] == "wald"
    # A rising log-linear intensity has a finite overhaul optimum.
    out = rec.optimal_overhaul(rec.get_live(cache_id), 1, 10)
    assert out["shape"] is None and out["log_linear_slope"] > 0 and out["optimal"]["interval"] > 0


def test_cox_lewis_falling_intensity_never_pays_to_overhaul():
    from backend import recurrent as rec

    out = rec.optimal_overhaul({"model_id": "cox_lewis", "params": [-2.0, -0.001]}, 1, 10)
    assert out["optimal"] is None and "decreasing" in out["reason"]


def test_cox_lewis_cannot_be_built_from_the_power_law_form():
    from backend import recurrent as rec
    from backend.fitting import FitError

    with pytest.raises(FitError, match="fit it to event data"):
        rec.fit_from_params("cox_lewis", [{"name": "alpha", "value": 1}, {"name": "beta", "value": 0.1}], 10)


# ---- Saved before #81: filled in on read --------------------------------------------


def _client(monkeypatch, test_db):
    from backend.tests.test_recurrent import _client as client

    return client(monkeypatch, test_db)


def test_older_saved_model_is_backfilled_on_read(monkeypatch):
    from backend.auth import get_current_user

    test_db = mongomock.MongoClient()["reliafy_test"]
    client, app = _client(monkeypatch, test_db)
    csv = _frame().to_csv(index=False).encode()
    form = {"i": "system", "x": "time", "tr": "obs_end", "model": "crow_amsaa", "unit": "hours", "name": "Fleet"}
    try:
        app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "a@x.com", "name": "A"}
        r = client.post("/api/recurrent/models", data=form, files={"file": ("e.csv", csv, "text/csv")})
        assert r.status_code == 200, r.text
        model_id = r.json()["id"]
        assert r.json()["results"]["bounds_method"] == "crow"

        # Strip it back to a pre-#81 save (band verdict, Laplace only) with a projection.
        old = {k: v for k, v in r.json()["results"].items()
               if k not in ("trend_tests", "gof_test", "beta_ci", "growth_basis", "rocof_ci", "mtbf_ci",
                            "demonstrated_mtbf", "bounds_method", "system_residuals", "end_of_observation")}
        test_db.recurrent_models.update_one({"_id": model_id},
                                            {"$set": {"results": {**old, "projection": {"T": 300}}}})

        got = client.get(f"/api/recurrent/models/{model_id}").json()["results"]
        assert [t["id"] for t in got["trend_tests"]] == ["laplace", "mil_hdbk_189c"]
        assert got["demonstrated_mtbf"]["method"] == "crow" and got["projection"] == {"T": 300}
        stored = test_db.recurrent_models.find_one({"_id": model_id})["results"]
        assert "trend_tests" in stored and stored["gof_test"]["n_boot"] == 200
    finally:
        app.dependency_overrides.clear()


# ---- MCP get kind model ----------------------------------------------------------------


def test_mcp_get_model_reports_the_evidence(env):
    from backend.services import datasets as datasets_service
    from backend.services import recurrent as recurrent_service

    ds = datasets_service.create_dataset(env.db, "events.csv", _frame().to_csv(index=False).encode(), A)
    doc = recurrent_service.save_model(
        env.db, "Fleet", ds, {"mapping": MAPPING, "model_id": "crow_amsaa", "unit": "hours"}, A)
    out = _ok(_call(env.token[A], "get", {"kind": "model", "id": doc.id}))
    ref = _ref()
    lo, hi = ref.param_cb("beta", alpha_ci=0.10)
    assert "growth" not in out  # no verdict: the evidence and what it means
    assert out["beta_ci"] == [float(f"{lo:.4g}"), float(f"{hi:.4g}")] and out["ci_level"] == 0.90
    assert f"[{lo:.4g}, {hi:.4g}]" in out["growth_basis"]
    assert "Above 1 failures come faster as time goes on; below 1, slower" in out["growth_basis"]
    assert not any(w in out["growth_basis"] for w in ("excludes", "deteriorat", "improving"))
    dm = out["demonstrated_mtbf"]
    assert dm["lower_bound"] == float(f"{float(ref.mtbf_cb(END, alpha_ci=0.1, bound='lower', method='exact')):.4g}")
    assert dm["confidence"] == 0.9 and "Crow" in dm["method"]
    assert out["mtbf_ci"] == [float(f"{v:.4g}") for v in ref.mtbf_cb(END, alpha_ci=0.10, method="exact")]
    assert [t["test"] for t in out["trend_tests"]] == ["Laplace", "MIL-HDBK-189C"]
    assert all(set(t) <= {"test", "statistic", "p_value", "dof"} for t in out["trend_tests"])
    assert out["gof"]["bic"] == float(f"{ref.bic():.4g}")
    assert out["gof_test"]["test"] == "Cramér-von Mises" and out["gof_test"]["n_boot"] == 200
    assert out["systems_vs_model"][0]["system"] == "C"


def test_system_residuals_with_observation_windows_are_per_system():
    """ANA-RCE-12: with observation windows SurPyval's martingale residuals are one per window, and
    zipping them with the system ids shifted every system after one with a gap. Each system's
    expected count is now N(end) - N(start) summed over its own windows: by hand from the fitted
    Crow-AMSAA N(t) = (t / alpha) ** beta. For a Crow-AMSAA fit the expected counts add up to the
    failures (the score equation for alpha)."""
    from backend import recurrent as rec

    df = pd.DataFrame({"system": ["C", "C", "C", "B", "B", "A", "A", "A"],
                       "time": [10, 50, 90, 20, 80, 30, 60, 95]})
    windows = {"C": [[0, 100]], "B": [[0, 40], [60, 100]], "A": [[5, 100]]}
    r, _ = rec.fit(df, {"i": "system", "x": "time"}, "crow_amsaa", "hours", windows=windows)
    alpha, beta = (p["value"] for p in r["params"])
    N = lambda t: (t / alpha) ** beta  # noqa: E731
    want = {"A": N(100) - N(5), "B": (N(40) - N(0)) + (N(100) - N(60)), "C": N(100) - N(0)}
    got = {row["system"]: row for row in r["system_residuals"]}
    assert set(got) == {"A", "B", "C"}
    for s, expected in want.items():
        assert got[s]["expected"] == pytest.approx(expected, rel=1e-9)
        assert got[s]["failures"] == {"A": 3, "B": 2, "C": 3}[s]
        assert got[s]["excess"] == pytest.approx(got[s]["failures"] - expected, rel=1e-9)
    assert sum(row["expected"] for row in got.values()) == pytest.approx(8, rel=1e-4)


def test_blank_failure_mode_rows_are_not_failures():
    """SUP-J15: with a failure-mode column and no status column, the dataset reads a blank mode as a
    system still running (its Data card: 27 failures of 43 rows), but the repairable fit counted every
    row as a failure (43; MTBF 1,050 h for a true 1,778 h). Now it reads them the same way and says so.
    By hand (constant rate, HPP): A, B, C each watched to 1,000 h; failures A 100, 500 and B 800
    (A 300, B 200 and 950, C 400 have no mode): 3 failures in 3,000 h, MTBF 1,000 h (every row
    counted as a failure, 7 in 3,000 h, read 428.6 h before)."""
    from backend import recurrent as rec

    df = pd.DataFrame({"sys": ["A", "A", "A", "B", "B", "B", "C"],
                       "t": [100, 300, 500, 200, 800, 950, 400],
                       "mode": ["seal", None, "pump", "", "seal", None, None],
                       "end": [1000] * 7})
    r, _ = rec.fit(df, {"i": "sys", "x": "t", "tr": "end", "mode": "mode"}, "hpp", "hours")
    assert r["n_events"] == 3 and r["n_systems"] == 3
    assert r["mtbf"] == pytest.approx(1000.0, rel=1e-9)
    note = next(w for w in r["warnings"] if w["id"] == "blank_modes")
    assert note["text"].startswith("4 rows with no mode aren't counted as failures")
    # No end of record mapped: a system's latest row ends its record (A to 900 h, past its last failure).
    df2 = pd.DataFrame({"sys": ["A", "A", "A", "B", "B"], "t": [100, 500, 900, 300, 700],
                        "mode": ["seal", "pump", None, "seal", "seal"]})
    r2, _ = rec.fit(df2, {"i": "sys", "x": "t", "mode": "mode"}, "hpp", "hours")
    assert r2["n_events"] == 4 and r2["mtbf"] == pytest.approx((900 + 700) / 4, rel=1e-9)
    # A status column decides instead: every row it calls a failure is one.
    df3 = df.assign(status=0)
    r3, _ = rec.fit(df3, {"i": "sys", "x": "t", "tr": "end", "mode": "mode", "c": "status"}, "hpp", "hours")
    assert r3["n_events"] == 7


def _radar():
    """One system, six failures by 13,900 h of a 30,650 h record."""
    times = [1100.0, 3100.0, 3200.0, 4700.0, 12200.0, 13900.0]
    return pd.DataFrame({"sys": "radar", "t": times, "end": 30650.0}), {"i": "sys", "x": "t", "tr": "end"}


def test_a_constant_rate_has_one_range_wherever_it_is_read():
    """The Calculator at any time, and over a window from now: the headline's exact rate, times the time."""
    from scipy.stats import chi2

    from backend import recurrent as rec
    from backend import recurrent_forecast as rf

    df, mapping = _radar()
    r, key = rec.fit(df, mapping, "hpp", "hours")
    model = rec.get_live(key)
    lo, hi = chi2.ppf(0.05, 12) / 2 / 30650, chi2.ppf(0.95, 14) / 2 / 30650
    for t in (2500.0, 30650.0, 60000.0):
        out = rf.calculate(model, r, t)
        assert out["rocof"]["ci"] == pytest.approx([lo, hi], rel=1e-9)
        assert out["expected"]["ci"] == pytest.approx([lo * t, hi * t], rel=1e-9)
        assert out["mtbf"]["lower"] == pytest.approx(2 * 30650 / chi2.ppf(0.9, 14), rel=1e-9)
        assert out["bounds_method"] == "chi_square" and "Wald" not in out["bounds_note"]
    window = rf.calculate(model, r, 33150.0, start=30650.0)["window"]
    assert window["expected"] == pytest.approx(6 * 2500 / 30650)
    assert window["mean_ci"] == pytest.approx([lo * 2500, hi * 2500], rel=1e-9)


def test_from_now_on_gives_the_same_range_as_a_window():
    """One expected number over one span: from now on read 0.753 to 1.79 beside the window's exact 0.705 to 1.82."""
    from scipy.stats import chi2

    from backend import recurrent as rec
    from backend import recurrent_forecast as rf

    # 14 removals in 61,299.9 h over two units, evenly spread, so the units' rates are one.
    ends = {"a": 30649.95, "b": 30649.95}
    df = pd.DataFrame([{"sys": s, "t": end * (k + 0.5) / 7, "end": end} for s, end in ends.items() for k in range(7)])
    r, key = rec.fit(df, {"i": "sys", "x": "t", "tr": "end"}, "hpp", "hours")
    model = rec.get_live(key)
    span = 5108.0
    exact = [chi2.ppf(0.05, 28) / 2 / 61299.9 * span, chi2.ppf(0.95, 30) / 2 / 61299.9 * span]
    assert exact == pytest.approx([0.705, 1.824], abs=5e-4)
    window = rf.calculate(model, r, 20000 + span, start=20000)["window"]
    now = rf.from_now(model, span / 2, results=r)  # both units, so the same hours in all
    assert now["expected"] == pytest.approx(window["expected"], rel=1e-9)
    assert window["mean_ci"] == pytest.approx(exact, rel=1e-6)
    assert now["mean_interval"] == pytest.approx(exact, rel=1e-6)
    # Units at rates of their own have no one exact range: theirs stays the simulated one.
    apart = pd.DataFrame([{"sys": s, "t": 30000 * (k + 0.5) / n, "end": 30000.0} for s, n in (("a", 1), ("b", 40)) for k in range(n)])
    r2, key2 = rec.fit(apart, {"i": "sys", "x": "t", "tr": "end"}, "hpp", "hours")
    own = rf.from_now(rec.get_live(key2), span, results=r2)
    assert own["mean_interval"] == rf.from_now(rec.get_live(key2), span)["mean_interval"]


def test_the_failures_in_each_half_of_the_record():
    from backend import recurrent as rec

    df, mapping = _radar()
    r, _ = rec.fit(df, mapping, "hpp", "hours")
    by_id = {t["id"]: t for t in r["trend_tests"]}
    assert by_id["laplace"]["halves"] == [6, 0]
    assert "halves" not in by_id["mil_hdbk_189c"]
    # Each system by its own record: 100 h of a 150 h record is its second half, of a 1,000 h one its first.
    two = pd.DataFrame({"sys": ["a", "a", "b", "b"], "t": [20.0, 100.0, 100.0, 900.0], "end": [150.0, 150.0, 1000.0, 1000.0]})
    r2, _ = rec.fit(two, mapping, "hpp", "hours")
    assert next(t for t in r2["trend_tests"] if t["id"] == "laplace")["halves"] == [2, 2]
