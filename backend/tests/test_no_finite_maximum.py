"""Say plainly when a fit has no finite maximum (#230).

Some data leave the likelihood rising as a parameter runs off to infinity;
the estimates then mean nothing. SurPyval 0.23 recognises it for accelerated
life and regression fits (#628), offset fits (#616, #622, #599) and
univariate runaways (#584), setting ``model.maximum``. Reliafy names the
parameter, passes on the way out, keeps such a fit out of Best fit's ranking,
and tells MCP callers not to quote the numbers.
"""

import matplotlib

matplotlib.use("Agg")

import mongomock  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402
import surpyval as sp  # noqa: E402

from backend import alt, fitting  # noqa: E402
from backend.mcp_server import _fit_summary  # noqa: E402


def _alt_test(draw):
    """SurPyval #583's two-stress test (Arrhenius in temperature, power in
    voltage, 12 units a cell, ended at 3000 h); draw 54 puts all six failures
    in the 125 C / 500 V cell (SurPyval's #628 test)."""
    T, V = np.meshgrid(np.array([85.0, 105.0, 125.0]) + 273.15, [450.0, 500.0], indexing="ij")
    Z = np.repeat(np.column_stack([T.ravel(), V.ravel()]), 12, axis=0)
    rng = np.random.default_rng([617, 600, draw])
    life = 600.0 * np.exp(0.7 / 8.617e-5 / Z[:, 0]) * Z[:, 1] ** -3.0
    t = life * rng.weibull(2.2, len(Z))
    return pd.DataFrame({"t": np.minimum(t, 3000.0), "c": (t > 3000.0).astype(int),
                         "T": Z[:, 0], "V": Z[:, 1]})


def test_an_alt_fit_with_every_failure_in_one_cell_says_so():
    """SurPyval 0.36 refuses it (it used to return the numbers with a warning): why, then what to do."""
    with pytest.raises(fitting.FitError) as err:
        alt.fit(_alt_test(54), {"x": "t", "c": "c"}, ["T", "V"], "weibull", "dual_power")
    text = str(err.value)
    assert text.startswith("No finite maximum: the likelihood keeps increasing as the life-model parameters")
    assert text.endswith("Test until units fail at another stress, or choose a life model with fewer stress parameters.")
    assert "fixed=" not in text


def test_an_alt_fit_with_a_maximum_carries_no_notice():
    payload, _ = alt.fit(_alt_test(4), {"x": "t", "c": "c"}, ["T", "V"], "weibull", "power_exponential")
    assert payload["maximum"] == "verified"
    assert "no_finite_maximum" not in payload


def test_a_model_saved_before_the_refusal_says_why_it_cant_be_used(monkeypatch):
    """A model saved with an older SurPyval, whose data it now refuses: the reason, never an error page."""
    from backend.services import alt as alt_service
    from backend.services import datasets as datasets_service

    db = mongomock.MongoClient()["nomax"]
    ds = datasets_service.create_dataset(db, "alt", _alt_test(54).to_csv(index=False).encode(), "u1")
    good = alt.fit(_alt_test(4), {"x": "t", "c": "c"}, ["T", "V"], "weibull", "dual_power")
    spec = {"mapping": {"x": "t", "c": "c"}, "stress_cols": ["T", "V"],
            "distribution_id": "weibull", "life_model_id": "dual_power"}
    with monkeypatch.context() as m:
        m.setattr(alt_service.alt_fit, "fit", lambda *a, **k: good)
        m.setattr(alt_service.alt_fit, "serialize_live", lambda cache_id: None)  # saved before models were kept whole
        doc = alt_service.save_model(db, "One cell", ds, spec, "u1")
    alt_service._LIVE.pop(doc.id)
    with pytest.raises(fitting.FitError, match="Test until units fail at another stress"):
        alt_service.evaluate(db, doc.id, [330.0, 300.0], "u1")


def _separated(seed=3, n=60):
    rng = np.random.default_rng(seed)
    t = sp.Weibull.random(n, 100, 2, random_state=rng)
    c = (rng.uniform(size=n) < 0.3).astype(int)
    # grp is 1 on exactly the censored rows: a level with no failures.
    return pd.DataFrame({"t": t, "c": c, "grp": c, "age": rng.normal(size=n)})


@pytest.mark.parametrize("model", ["weibull_ph", "cox_ph", "lognormal_aft"])
def test_a_regression_fit_names_the_covariate_that_runs_off(model):
    with pytest.raises(fitting.FitError) as err:
        fitting.fit(model, _separated(), {"x": "t", "c": "c"}, ["grp", "age"])
    text = str(err.value)
    assert "the coefficient of 'grp'" in text
    assert text.endswith("Merge the group with no failures into another, or leave that covariate out.")
    assert "penalizer" not in text and "CoxPH" not in text
    # An ordinary regression fit reports its maximum, and no notice.
    ok = fitting.fit(model, _separated().assign(grp=np.arange(60) % 2), {"x": "t", "c": "c"}, ["grp", "age"])
    assert ok["maximum"] in ("verified", "not proven") and "no_finite_maximum" not in ok


@pytest.mark.parametrize("text, words", [
    ("The Weibull likelihood has no maximum on this data: a single failure time (10) is consistent with every "
     "observation. Provide observations that disagree about when the failures happened, or fix beta with "
     "`fixed={'beta': ...}`.",
     "The Weibull likelihood has no maximum on this data: a single failure time (10) is consistent with every "
     "observation. Provide observations that disagree about when the failures happened."),
    ("No finite maximum: no unit failed, so every life grows. A fit needs a failure. Use surpyval.weibayes(x).",
     "No finite maximum: no unit failed, so every life grows. A fit needs at least one failure."),
])
def test_a_refusals_advice_has_no_python_in_it(text, words):
    from surpyval.utils.no_maximum import NoFiniteMaximumError

    from backend import errors, fit_state

    assert fit_state.refusal(NoFiniteMaximumError(text)) == errors.client_message(NoFiniteMaximumError(text)) == words
    assert fit_state.refusal(ValueError(text)) is None and fit_state.reason(ValueError("as is")) == "as is"


# SurPyval's #487 sample: the offset Weibull's likelihood rises all the way to
# gamma = 55, the first failure.
RUN_ONTO_FIRST = [55, 60, 70, 80, 95, 120, 140]


def test_an_offset_fit_onto_the_first_failure_points_at_mps():
    r = fitting.fit("weibull", pd.DataFrame({"t": RUN_ONTO_FIRST}), {"x": "t"}, options={"offset": True})
    assert r["maximum"] == "no finite maximum" and r["fit_ok"] is False
    notice = r["no_finite_maximum"]
    assert notice["parameters"] == ["gamma"]
    # ANA-DAT-01: gamma runs onto the first failure (the edge of its range), not "off to infinity".
    assert notice["message"].startswith(
        "These data don't pin down the model: the offset gamma runs to the edge of its allowed range "
        "(the first failure, 55), so there is no finite estimate.")
    assert "infinity" not in notice["message"]
    assert "maximum product of spacings (MPS)" in notice["suggestion"]
    # The fit warning is the plain one (shown once, not "the optimiser failed").
    assert r["fit_warning"] == f"{notice['message']} {notice['suggestion']}"
    assert all(p["ci"] is None and p["se"] is None for p in r["params"])
    # MPS, the way out, has an interior offset.
    mps = fitting.fit("weibull", pd.DataFrame({"t": RUN_ONTO_FIRST}), {"x": "t"},
                      options={"offset": True, "how": "MPS"})
    assert "no_finite_maximum" not in mps


def _left_skewed():
    """SurPyval #622's seed 14: an offset Weibull on it runs to its limit,
    the Gumbel."""
    rng = np.random.default_rng(14)
    n = int(rng.choice([15, 30, 100]))
    gamma = float(rng.uniform(0, 50))
    beta = float(rng.uniform(0.8, 4))
    return pd.DataFrame({"t": gamma + sp.Weibull.random(n, 10, beta, random_state=rng)})


def test_an_offset_fit_running_to_its_limit_names_the_limit():
    r = fitting.fit("weibull", _left_skewed(), {"x": "t"}, options={"offset": True})
    notice = r["no_finite_maximum"]
    assert "gamma" in notice["parameters"]
    assert notice["suggestion"].startswith("Fit a Gumbel distribution instead")


def test_best_fit_names_the_reason_in_its_failed_list():
    r = fitting.fit("best", pd.DataFrame({"t": RUN_ONTO_FIRST}), {"x": "t"}, options={"offset": True})
    failed = {f["id"]: f["reason"] for f in r["selection"]["failed"]}
    assert failed["weibull"] == "no finite maximum: the offset gamma runs to the edge of its allowed range"
    assert r["distribution_id"] not in failed
    assert "no_finite_maximum" not in r


def test_mcp_leads_with_it_and_drops_the_metrics():
    r = fitting.fit("weibull", pd.DataFrame({"t": RUN_ONTO_FIRST}), {"x": "t"}, options={"offset": True})
    out = _fit_summary(r)
    assert list(out)[:3] == ["fit_ok", "maximum", "warning"]
    assert out["fit_ok"] is False and out["maximum"] == "no finite maximum"
    assert "gamma runs to the edge of its allowed range" in out["warning"] and "Don't quote" in out["warning"]
    assert out["metrics"] is None and "no finite maximum" in out["metrics_omitted"]
    ok = _fit_summary(fitting.fit("weibull", pd.DataFrame({"t": [120, 340, 510, 700, 980]}), {"x": "t"}))
    assert ok["maximum"] == "verified" and "fit_ok" not in ok


@pytest.mark.parametrize("how", ["MPS", "MPP"])
def test_a_fit_without_a_likelihood_maximum_is_not_flagged_as_failed(how):
    """MPS / MPP fits report ``maximum = "not applicable"``; they used to be
    flagged "did not reach a verified maximum" and fit_ok false."""
    r = fitting.fit("weibull", pd.DataFrame({"t": [120, 340, 510, 700, 980, 1200]}), {"x": "t"},
                    options={"how": how})
    assert r["maximum"] == "not applicable"
    assert r["fit_ok"] is True and "fit_warning" not in r


# ---- A local maximum (SurPyval 0.35): the best fit nearby, with a better one that the model only approaches

LOCAL = [90.6, 101.6, 33.6, 18.6, 85.3, 116.0, 90.3, 93.3, 135.4, 168.3, 141.5, 15.9]


def test_an_exponentiated_weibull_below_its_limit_says_so_and_keeps_its_numbers():
    r = fitting.fit("expo_weibull", pd.DataFrame({"x": LOCAL}), {"x": "x"}, unit="hours")
    assert r["maximum"] == fitting.LOCAL_MAXIMUM == "local maximum"
    (note,) = r["warnings"]
    assert note == (
        "This is a good fit but not the best one: the closer the Exponentiated Weibull gets to a curve on which every "
        "unit has failed by 168.3 hours, the better it fits these data, and it never reaches it. The intervals "
        "describe this fit only. Compare it with a model with fewer parameters.")
    # The estimates and their intervals stand (SurPyval says so), so it isn't a failed fit.
    assert r["fit_ok"] and "fit_warning" not in r and "no_finite_maximum" not in r
    assert all(p["ci"] for p in r["params"])
    summary = _fit_summary(r)
    assert summary["maximum"] == "local maximum" and summary["warnings"] == [note] and summary["metrics"]


def test_best_fit_does_not_rank_a_local_maximum():
    selection = fitting.fit("best", pd.DataFrame({"x": LOCAL}), {"x": "x"})["selection"]
    assert "expo_weibull" not in [c["id"] for c in selection["candidates"]] and "failed" not in selection
    (row,) = [r for r in selection["left_out"] if r["id"] == "expo_weibull"]
    assert row["reason"] == "a curve that it only approaches fits these data better"


def test_best_fit_takes_a_local_maximum_where_nothing_else_fits(monkeypatch):
    from backend.fitting import dispatch

    monkeypatch.setattr(dispatch, "best_candidates", lambda: {"expo_weibull": fitting.DISTRIBUTIONS["expo_weibull"]})
    r = fitting.fit("best", pd.DataFrame({"x": LOCAL}), {"x": "x"})
    assert r["distribution_id"] == "expo_weibull" and "not the best one" in r["warnings"][0]
    assert "expo_weibull" not in [row["id"] for row in r["selection"]["left_out"]]


@pytest.mark.parametrize("text, words", [
    ("A local maximum: the likelihood of these truncated data rises to more than one place, and from another start "
     "it is higher. The rest; more.", "from other starting values, these data can be fitted better"),
    ("A local maximum: something else. The rest; more.", "a curve that the Lognormal AFT only approaches fits these "
     "data better"),
])
def test_other_local_maxima_are_said_in_plain_words(text, words):
    import types

    model = types.SimpleNamespace(maximum="local maximum")
    caught = [types.SimpleNamespace(message=UserWarning(text))]
    assert words in fitting.local_maximum_note(model, caught, "Lognormal AFT", "hours")


def test_an_additive_hazards_fit_is_not_called_into_doubt():
    """Its likelihood often has no highest point; SurPyval says nothing is wrong with it, and warns of nothing."""
    rng = np.random.default_rng(0)
    load = np.round(rng.uniform(1, 3, 40), 2)  # adds 0.004 failures an hour for each unit of it
    t = np.minimum(100 * rng.weibull(3, 40), rng.exponential(1, 40) / (0.004 * load))
    r = fitting.fit("weibull_ah", pd.DataFrame({"t": np.round(t, 1) + 0.1, "load": load}), {"x": "t"}, ["load"])
    assert r["maximum"] == "local maximum"
    assert "warnings" not in r and "no_finite_maximum" not in r


# ---- Rows only seen if they ended by a time (right truncation)

def _cut_off():
    return pd.DataFrame({"x": [1.2, 2.5, 7.9, 7.5, 6.1, 7.7, 7.2, 6.9], "until": 8.0})


def test_a_parameter_that_falls_to_0_is_named():
    r = fitting.fit("exponential", _cut_off(), {"x": "x", "tr": "until"})
    assert r["no_finite_maximum"]["parameters"] == ["failure_rate"] and r["fit_ok"] is False


def test_best_fit_says_why_when_no_distribution_has_an_answer():
    with pytest.raises(fitting.FitError, match="can't say how long the lives are.*Observed until.*still running"):
        fitting.fit("best", _cut_off(), {"x": "x", "tr": "until"})
