"""New model's "With a prior" (POST /api/models/fit-with-prior): a saved dataset or a pasted /
uploaded table, fitted with any prior the Explorer's "Fit a life model…" takes but the class's
history, through the same prior path (fit_life.prior_base / prior_priors, bayes_life.update), and
saved as a Bayesian model that keeps its prior."""

from __future__ import annotations

import pytest

from backend.tests.test_library_user import CSV, PRO, _fitted_model, _params_model, web  # noqa: F401
from backend.tests.test_mcp_plans import env  # noqa: F401

pytestmark = pytest.mark.usefixtures("mcp_on")

WEIBULL_PRIOR = {"kind": "params", "distribution": "weibull", "unit": "hours",
                 "params": [{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.0}]}


def _body(**over):
    return {"time_column": "time", "censor_column": "c", "unit": "hours", "distribution": "weibull",
            "prior": WEIBULL_PRIOR, "trust": "guide", **over}


def test_each_prior_kind_fits_a_saved_dataset(web):
    _, dsid = _fitted_model(web)
    baseline = _params_model(web, "Baseline pump")
    priors = {
        "params": WEIBULL_PRIOR,
        "model": {"kind": "model", "model_id": baseline["id"]},
        "around": {"kind": "around", "distribution": "weibull", "unit": "hours",
                   "params": {"alpha": {"about": 1000, "between": [500, 2000]}}},
        "b10": {"kind": "b10", "b10": {"value": 300, "low": 100, "high": 800}, "shape": {"low": 1.2, "high": 4}, "unit": "hours"},
    }
    for kind, prior in priors.items():
        out = web.post("/api/models/fit-with-prior", json=_body(dataset_id=dsid, prior=prior)).json()
        assert out.get("refused") is None, (kind, out)
        assert out["method"] == "bayes" and out["can_save"] and out["prior_kind"] == kind
        assert out["counts"] == {"failures": 8, "suspensions": 2}
        assert out["curves"]["sf_lower"] and out["curves"]["sf_upper"], kind
        # The prior's own curve, dashed beside the fit, wherever the prior names every parameter.
        if kind != "around":
            assert out["curves"]["baseline_sf"], kind
        # A dataset's fit isn't a position's: the words say so.
        assert "position" not in out["words"] and "Posterior B10: " in out["words"]
        assert out["dataset"]["id"] == dsid


def test_pasted_values_fit_with_a_prior_and_save_with_its_provenance(web):
    # Pasted or uploaded data arrives as the table's CSV, nothing saved until Save.
    before = web.db.datasets.count_documents({})
    out = web.post("/api/models/fit-with-prior", json=_body(content=CSV, age=500)).json()
    assert out.get("refused") is None and out["dataset"] is None
    assert 0 < out["at_age"]["lower"] < out["at_age"]["reliability"] < 1 and out["at_age"]["upper"] is None
    assert web.db.datasets.count_documents({}) == before
    r = web.post("/api/models/fit-with-prior", json=_body(content=CSV, save=True, name="Pump with a prior"))
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["name"] == "Pump with a prior"
    doc = web.db.models.find_one({"_id": saved["id"]})
    assert doc["spec"]["method"] == "bayesian_update"
    bayes = doc["results"]["bayes"]
    assert bayes["baseline"]["source"] == "params" and "Weibull" in bayes["baseline"]["name"]
    assert doc["results"]["credible_level"] == pytest.approx(0.9)


def test_status_words_flipped_flags_and_unit_conversion(web):
    words = "time,state\n120,failed\n340,failed\n510,running\n700,failed\n980,failed\n1200,running\n"
    out = web.post("/api/models/fit-with-prior", json=_body(content=words, censor_column="state",
                                                            c_map={"failed": 0, "running": 1})).json()
    assert out.get("refused") is None and out["counts"] == {"failures": 4, "suspensions": 2}
    # 1 = failed in the sheet: c_invert flips it.
    flipped = "time,c\n120,1\n340,1\n510,0\n700,1\n"
    out = web.post("/api/models/fit-with-prior", json=_body(content=flipped, c_invert=True)).json()
    assert out["counts"] == {"failures": 3, "suspensions": 1}
    # Data in days, the prior typed in hours: the prior moves to days, and so does the result.
    days = web.post("/api/models/fit-with-prior", json=_body(content=flipped, c_invert=True, unit="days")).json()
    assert days.get("refused") is None and days["unit"] == "days"


CHECKS = [(6000, 1)] * 44 + [(6010, 1), (6000, -1)]
MAKER = {"kind": "around", "distribution": "weibull", "unit": "hours",
         "params": {"alpha": {"about": 45000, "between": [27474, 73707]}, "beta": {"about": 2.2, "between": [1.583, 3.057]}}}


def test_a_failure_found_at_a_check_is_read_as_failed_some_time_before(web):
    """46 checks at 6,000 h, one finding a crack, with a maker's prior. The crack began before the check, so the
    chance of one by 7,500 h is a little more than if it had begun at the check (2.95% against 2.75%, worked out
    apart from the app on a grid). The three ways a sheet says it give one answer: a status of -1, a word mapped
    to -1, and a found-failed column with last seen working blank."""
    codes = "h,c\n" + "\n".join(f"{t},{c}" for t, c in CHECKS)
    words = "h,c\n" + "\n".join(f"{t},{'crack' if c == -1 else 'clear'}" for t, c in CHECKS)
    pair = "seen,found\n" + "\n".join(f",{t}" if c == -1 else f"{t}," for t, c in CHECKS)
    ask = {"time_column": "h", "prior": MAKER, "age": 7500}
    got = [web.post("/api/models/fit-with-prior", json=_body(**{**ask, **extra})).json() for extra in (
        {"content": codes}, {"content": words, "c_map": {"clear": 1, "crack": -1}},
        {"content": pair, "time_column": "", "censor_column": None, "xl_column": "seen", "xr_column": "found"},
        {"content": words, "c_map": {"clear": 1, "crack": 0}})]
    for out in got[:3]:
        assert out.get("refused") is None, out
        assert 1 - out["at_age"]["reliability"] == pytest.approx(0.0295, abs=2e-4)
        assert 1 - out["at_age"]["lower"] == pytest.approx(0.0558, abs=3e-4)
        assert out["counts"] == {"failures": 1, "suspensions": 45, "found": 1}
        assert out["data_words"] == "1 found failed at 6,000 hours (failed some time before), 45 units still running"
        assert out["data_range"] == {"first_failure": 6000.0, "last_seen": 6010.0}
    assert 1 - got[3]["at_age"]["reliability"] == pytest.approx(0.0275, abs=2e-4)
    # The prior's own answer at that age, averaged over it: what the data moved it from.
    assert {round(1 - out["at_age"]["prior"], 4) for out in got} == {0.0277}


def test_windows_with_a_prior_save_with_their_columns(web):
    csv = "seen,found,c\n100,300,failed\n,150,failed\n500,500,failed\n800,,running\n"
    body = _body(content=csv, time_column="", xl_column="seen", xr_column="found", c_map={"failed": 0, "running": 1})
    out = web.post("/api/models/fit-with-prior", json=body).json()
    assert out["counts"] == {"failures": 3, "suspensions": 1, "found": 1, "between": 1}
    assert out["data_words"] == ("1 failure at 500 hours; 1 found failed at 150 hours (failed some time before); "
                                 "1 failure between two ages, 100 to 300 hours, 1 unit still running")
    saved = web.post("/api/models/fit-with-prior", json={**body, "save": True, "name": "Windows"}).json()
    doc = web.db.models.find_one({"_id": saved["id"]})
    assert doc["spec"]["mapping"] == {"c": "c", "xl": "seen", "xr": "found"}
    assert doc["results"]["data_range"]["last_seen"] == 800
    # The page's counts say which failures were found rather than seen.
    assert doc["results"]["split"] == {"failed": 1, "running": 1, "other": 2}
    # A window given back to front, or a column that isn't there, is refused in words.
    assert "is after the latest" in web.post("/api/models/fit-with-prior", json={**body, "content": "seen,found,c\n300,100,failed\n"}).json()["refused"]
    assert "no column 'nope'" in web.post("/api/models/fit-with-prior", json={**body, "xl_column": "nope"}).json()["refused"]


def test_refusals_come_back_in_words(web):
    _, dsid = _fitted_model(web)
    # The class's history is a prior only on a position.
    out = web.post("/api/models/fit-with-prior", json=_body(dataset_id=dsid, prior={"kind": "class"})).json()
    assert "only on a position" in out["refused"]
    out = web.post("/api/models/fit-with-prior", json=_body(dataset_id=dsid, prior={"kind": "params"})).json()
    assert out["refused"]
    out = web.post("/api/models/fit-with-prior", json=_body(content="time,c\n100,0\nabc,1\n")).json()
    assert "must hold a number" in out["refused"]
    out = web.post("/api/models/fit-with-prior", json=_body(content="time,c\n100,0\n200,maybe\n")).json()
    assert "maybe" in out["refused"]
    assert web.post("/api/models/fit-with-prior", json=_body(dataset_id="nope")).status_code == 404


def test_the_explorer_path_reads_priors_through_the_same_functions():
    """fit_life.fit and library_models.fit_dataset share prior_base / prior_priors (one prior path)."""
    import inspect

    from backend.maintenance import fit_life, library_models

    assert "prior_base(" in inspect.getsource(fit_life.fit)
    assert "prior_priors(" in inspect.getsource(fit_life._fit_on)
    src = inspect.getsource(library_models.fit_dataset)
    assert "fit_life.prior_base(" in src and "fit_life.prior_priors(" in src


def test_a_prior_in_another_unit_gives_the_result_in_the_datas_unit(web):
    """Data in days, the prior in hours: the prior is moved to days (alpha / 24, a rate x 24, mu - log 24), so
    the fit, its numbers, the curves and the saved model are all in days, and the result says so."""
    hours_rows = "time,c\n" + "\n".join(f"{t},{k}" for t, k in [(240, 0), (480, 0), (720, 1), (960, 0), (1200, 0)])
    days_rows = "time,c\n" + "\n".join(f"{t // 24},{k}" for t, k in [(240, 0), (480, 0), (720, 1), (960, 0), (1200, 0)])
    baseline = _params_model(web, "Hours baseline", params=[{"name": "alpha", "value": 1000.0}, {"name": "beta", "value": 2.0}])
    prior = {"kind": "model", "model_id": baseline["id"]}
    in_hours = web.post("/api/models/fit-with-prior", json=_body(content=hours_rows, prior=prior)).json()
    in_days = web.post("/api/models/fit-with-prior", json=_body(content=days_rows, prior=prior, unit="days")).json()
    assert in_hours["unit"].lower() == "hours" and in_days["unit"] == "days"
    assert "moved from hours to days" in in_days["prior_note"]
    a_h = next(p["median"] for p in in_hours["posterior"] if p["name"] == "alpha")
    a_d = next(p["median"] for p in in_days["posterior"] if p["name"] == "alpha")
    assert a_d == pytest.approx(a_h / 24, rel=0.03)
    assert in_days["b10"]["point"] == pytest.approx(in_hours["b10"]["point"] / 24, rel=0.03)
    # The prior's own numbers are shown in days too.
    prior_alpha = next(p for p in in_days["prior"] if p["name"] == "alpha")
    assert prior_alpha["median"] == pytest.approx(1000 / 24, rel=0.05)
    saved = web.post("/api/models/fit-with-prior", json=_body(content=days_rows, prior=prior, unit="days", save=True,
                                                              name="Days with an hours prior")).json()
    doc = web.db.models.find_one({"_id": saved["id"]})
    assert doc["results"]["unit"].lower().startswith("day")
    assert doc["results"]["params"][0]["value"] == pytest.approx(a_d, rel=0.03)


def test_a_constant_rate_comes_beside_the_datas_own(web):
    """5 failures in 1,000 unit-hours, and a prior rate of 0.002: the data alone gives 0.005 with its exact
    chi-square interval, the two together land between, and the prior is named in words."""
    rows = "time,c\n" + "\n".join(f"100,{0 if i < 5 else 1}" for i in range(10))
    prior = {"kind": "params", "distribution": "exponential", "unit": "hours",
             "params": [{"name": "failure_rate", "value": 0.002}]}
    out = web.post("/api/models/fit-with-prior", json=_body(content=rows, prior=prior, distribution="exponential")).json()
    alone = out["data_rate"]
    assert (alone["value"], alone["failures"], alone["total_time"]) == (0.005, 5, 1000)
    # chi2(0.05; 10) / 2000 and chi2(0.95; 12) / 2000
    assert alone["lower"] == pytest.approx(0.0019702, rel=1e-3) and alone["upper"] == pytest.approx(0.010513, rel=1e-3)
    both = out["posterior"][0]["median"]
    assert 0.002 < both < 0.005
    assert "Exponential (failure rate 0.002)" in out["words"] and "failure_rate" not in out["words"]
    # Only a constant rate has one, and only with a failure to go on.
    assert web.post("/api/models/fit-with-prior", json=_body(content=rows)).json()["data_rate"] is None
    from backend.services.bayes_life import data_rate

    assert data_rate("exponential", [10.0, 20.0], [1, 1]) is None
    complete = data_rate("exponential", [10.0, 20.0], [0, 0])  # every unit failed: the record stops at a failure
    assert complete["upper"] == pytest.approx(9.4877 / 60, rel=1e-3)


def test_scale_param_moves_lives_rates_and_mu():
    import math

    from backend.maintenance.library_models import scale_param

    assert scale_param("alpha", 2400, 24) == pytest.approx(100)
    assert scale_param("failure_rate", 0.001, 24) == pytest.approx(0.024)
    assert scale_param("mu", 7.0, 24) == pytest.approx(7.0 - math.log(24))
    assert scale_param("beta", 2.0, 24) == 2.0 and scale_param("sigma", 0.5, 24) == 0.5


def test_a_library_record_in_hours_fits_data_in_days_in_days(web):
    lid = web.post("/api/library/mine", json={"name": "Priors"}).json()["id"]
    model, _ = _fitted_model(web)
    rec = web.post(f"/api/library/mine/{lid}/records", json={"model_id": model["id"]}).json()["record"]
    days = "time,c\n5,0\n14,0\n21,1\n29,0\n41,0\n50,1\n"
    out = web.post("/api/models/fit-with-prior", json=_body(content=days, unit="days",
                                                            prior={"kind": "library", "record_id": rec["id"]})).json()
    assert out.get("refused") is None and out["unit"] == "days", out
    alpha_prior = next(p for p in out["prior"] if p["name"] == "alpha")
    record_alpha = next(p["value"] for p in rec["distribution"]["params"] if p["name"] == "alpha")
    assert alpha_prior["median"] == pytest.approx(record_alpha / 24, rel=0.1)
    # A rate record (a published gamma on the rate per hour) moves too: the rate per day is 24 times it.
    from backend.maintenance import library_models

    rid = "nrc-inl-2020:aov-fc"
    hours = library_models.prior_base({"kind": "library", "record_id": rid}, "exponential", web.db, [PRO])
    in_days = library_models.prior_base({"kind": "library", "record_id": rid}, "exponential", web.db, [PRO], to_unit="days")
    assert hours["unit"] == "hours" and in_days["unit"] == "days"
    assert in_days["params"]["failure_rate"] == pytest.approx(hours["params"]["failure_rate"] * 24)
    assert in_days["priors"]["failure_rate"].mean() == pytest.approx(hours["priors"]["failure_rate"].mean() * 24, rel=1e-6)


def test_lives_carry_one_sided_bounds_and_parameters_two_sided(web):
    """The 90% rule (backend/levels.py) on both columns: the prior's and the posterior's B10 and mean
    life are lives, so each has a 90% one-sided lower bound and no upper end; the parameters keep
    90% two-sided intervals. Before Dec 2026 the prior column's B10 and mean life showed the prior's
    5-95% range (for a Weibull(1,000, 2) guide prior, B10 212 to 470 h; now at least 234 h)."""
    out = web.post("/api/models/fit-with-prior", json=_body(content=CSV)).json()
    assert out.get("refused") is None, out
    prior = {p["name"]: p for p in out["prior"]}
    for life in ("B10", "mean"):
        p = prior[life]
        assert p["bound"] == "lower" and p["level"] == 0.9 and p["upper"] is None, life
        assert 0 < p["lower"] < p["median"], life
    for name in ("alpha", "beta"):
        p = prior[name]
        assert p.get("bound") is None and p["lower"] < p["median"] < p["upper"], name
        post = next(x for x in out["posterior"] if x["name"] == name)
        assert post["lower"] < post["median"] < post["upper"], name
    for key in ("b10", "mean"):
        assert out[key]["bound"] == "lower" and out[key]["level"] == 0.9 and out[key]["upper"] is None, key
        assert 0 < out[key]["lower"] < out[key]["point"], key


def test_the_prior_b10_lower_bound_is_its_10th_percentile():
    """The sample case for What's new: a Weibull(α 1,000 h, β 2) prior, guide trust. Its B10 (322 h)
    was shown with the 5-95% range 212 to 470 h; it is now at least 234 h (the prior's 10th
    percentile), the mean life (889 h) at least 725 h where it was 684 to 1,156 h."""
    from backend.services import bayes_life as bl

    base = {"source": "params", "distribution": "weibull", "params": {"alpha": 1000.0, "beta": 2.0},
            "name": "Pump baseline", "unit": "hours"}
    table = {p["name"]: p for p in bl.prior_table("weibull", bl.priors_for(base, "guide"))}
    assert table["B10"]["median"] == pytest.approx(322.5, rel=0.01)
    assert table["B10"]["lower"] == pytest.approx(233.5, rel=0.01) and table["B10"]["upper"] is None
    assert table["mean"]["median"] == pytest.approx(889.1, rel=0.01)
    assert table["mean"]["lower"] == pytest.approx(724.7, rel=0.01) and table["mean"]["upper"] is None
    # Parameters stay two-sided: the characteristic life 769 to 1,300 h.
    assert table["alpha"]["lower"] == pytest.approx(769.2, rel=0.01) and table["alpha"]["upper"] == pytest.approx(1300, rel=0.01)


def test_the_answer_and_the_saved_model_say_how_an_around_prior_was_spread(web):
    _, dsid = _fitted_model(web)
    prior = {"kind": "around", "distribution": "weibull", "unit": "hours",
             "params": {"alpha": {"about": 1000, "between": [500, 2000]}, "beta": {"about": 2, "between": [1.5, 2.7]}}}
    out = web.post("/api/models/fit-with-prior", json=_body(dataset_id=dsid, prior=prior, save=True, name="Spread")).json()
    words = out["results"]["bayes"]["words"]
    # 1.645 standard deviations either side of ln 1000 reach 500 and 2000. 1.5 to 2.7 isn't even about 2, so the
    # prior takes the wider side: ln(2.7 / 2) / 1.645.
    assert "As given: alpha log-normal, spread 0.421 on the log scale; beta log-normal, spread 0.182 on the log scale" in words


def test_a_fit_keeps_whether_its_rows_are_one_periods(web):
    """The fit page's question, unanswered or answered yes, goes with the saved model; no figure moves."""
    _, dsid = _fitted_model(web)
    kept = {}
    for said in (None, "unanswered", "yes", "something else"):
        got = web.post("/api/models/fit-with-prior", json=_body(dataset_id=dsid, save=True, name="P", one_period=said)).json()
        plain = web.post("/api/models", data={"name": "Q", "dataset_id": dsid, "x": "time", "c": "c", "distribution": "weibull",
                                              **({"one_period": said} if said else {})}).json()
        kept[said] = (got["results"].get("one_period"), plain["results"].get("one_period"))
        assert plain["results"]["params"] == web.post("/api/models", data={
            "name": "R", "dataset_id": dsid, "x": "time", "c": "c", "distribution": "weibull"}).json()["results"]["params"]
    assert kept == {None: (None, None), "unanswered": ("unanswered",) * 2, "yes": ("yes",) * 2, "something else": (None, None)}
