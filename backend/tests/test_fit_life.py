"""Fit a life model to a position (fit_life.py): which data (this position, the class, both) and
which method (a plain fit, or with a prior). The class's history as a power prior is SurPyval's
prior.from_data, the same as calling SurPyval directly; the class is never both data and prior;
a plain fit says confidence, a fit with a prior says credible."""

from datetime import date, timedelta

import mongomock
import numpy as np
import pytest
import surpyval as sp

from backend.maintenance import fit_life
from backend.maintenance import position_models as pm
from backend.maintenance.service import PROJECTORS, Invalid, Maintenance
from backend.maintenance.store import GraphStore

ORG = "org-fit"
OWNERS = [ORG, "__samples__"]


@pytest.fixture()
def m():
    return Maintenance(GraphStore(":memory:", PROJECTORS), ORG, "tester")


@pytest.fixture()
def db(monkeypatch):
    from backend import db as db_mod
    from backend.services import samples

    d = mongomock.MongoClient()["fit_life"]
    samples.seed_samples(d)
    monkeypatch.setattr(db_mod, "_db", d)
    return d


def _history(m, pid, lives, start=date(2018, 1, 1), running=True):
    on = start
    for i, life in enumerate(lives):
        m.fit(pid, new_item={"name": f"U{pid[-4:]}-{i}"}, on=on.isoformat())
        on = on + timedelta(days=life)
        m.remove(pid, on=on.isoformat(), reason="failure")
    if running:
        m.fit(pid, new_item={"name": f"U{pid[-4:]}-run"}, on=on.isoformat())


def _plant(m):
    """Three pumps of one class: two with history, one (the one fitted) with a single failure."""
    a = m.create_position("Pump A", position_class="Slurry pump")["id"]
    b = m.create_position("Pump B", position_class="Slurry pump")["id"]
    new = m.create_position("Pump C", position_class="Slurry pump")["id"]
    _history(m, a, [300, 420, 380, 510])
    _history(m, b, [350, 460, 330])
    _history(m, new, [200])
    return new


def test_the_class_history_as_a_power_prior_is_surpyvals(m, db):
    new = _plant(m)
    got = fit_life.fit(m, db, OWNERS, set(), new, data="both", trust="close")  # weight 1: no wide priors
    assert got["method"] == "bayes" and got["interval_label"] == "90% credible interval"
    # SurPyval directly: this pump's rows as the data, the other pumps' as the prior.
    own = [r for r in m.life_data(new)]
    others = [r for r in m.class_life_data("Slurry pump")["rows"] if r["position_id"] != new]
    xo, co = np.array([r["x"] for r in own], float), np.array([r["c"] for r in own])
    xc, cc = np.array([r["x"] for r in others], float), np.array([r["c"] for r in others])
    direct = sp.Weibull.fit_bayes(xo, c=co, priors=sp.prior.from_data(xc, c=cc, weight=1.0))
    post = {p["name"]: p["median"] for p in got["posterior"]}
    assert post["alpha"] == pytest.approx(direct.params[0], rel=0.01)
    assert post["beta"] == pytest.approx(direct.params[1], rel=0.02)
    assert "counted as all of its evidence" in got["label"] and "2 other positions" in got["label"]
    # As a guide (half the evidence): wider, and the wide priors it needed are said.
    half = fit_life.fit(m, db, OWNERS, set(), new, data="both", trust="guide")
    a1 = next(p for p in got["posterior"] if p["name"] == "alpha")
    a2 = next(p for p in half["posterior"] if p["name"] == "alpha")
    assert a2["upper"] - a2["lower"] > a1["upper"] - a1["lower"]
    assert "factor of 20" in half["words"]


def test_the_data_choices_and_the_labels(m, db):
    new = _plant(m)
    own = fit_life.fit(m, db, OWNERS, set(), new, data="position", method="mle", distribution="exponential")
    assert own["interval_label"] == "90% confidence bounds" and own["counts"]["failures"] == 1
    with pytest.raises(Invalid, match="a plain weibull fit needs at least 2"):
        fit_life.fit(m, db, OWNERS, set(), new, data="position", method="mle")
    pooled = fit_life.fit(m, db, OWNERS, set(), new, data="class", method="mle")
    assert pooled["counts"]["failures"] == 8 and "confidence" in pooled["words"]
    assert pooled["class_history"] == {"name": "Slurry pump", "class_key": "Slurry pump", "positions": 3, "failures": 8,
                                       "suspensions": 3}
    with pytest.raises(Invalid, match="count it twice"):
        fit_life.fit(m, db, OWNERS, set(), new, data="class", method="bayes", prior={"kind": "class"})
    with_model = fit_life.fit(m, db, OWNERS, set(), new, data="class", method="bayes",
                              prior={"kind": "params", "distribution": "weibull", "unit": "days",
                                     "params": [{"name": "alpha", "value": 400}, {"name": "beta", "value": 3}]})
    assert with_model["interval_label"] == "90% credible interval" and with_model["counts"]["failures"] == 8
    with pytest.raises(Invalid, match="Best of"):
        fit_life.fit(m, db, OWNERS, set(), new, method="bayes", distribution="best")


def test_an_item_fitted_today_isnt_counted_in_the_class_until_it_has_a_life(m, db):
    new = _plant(m)
    spare = m.create_position("Pump D", position_class="Slurry pump")["id"]
    m.fit(spare, new_item={"name": "Fitted just now"}, on=m.today())
    got = fit_life.fit(m, db, OWNERS, set(), new, data="class")
    assert (got["class_history"]["failures"], got["class_history"]["suspensions"]) == (8, 3)
    assert got["counts"] == {"failures": 8, "suspensions": 3}  # the fit's own
    assert [r["used"] for r in got["rows"] if r["position_id"] == spare] == [False]


def test_both_with_no_class_history_refuses_in_words(m, db):
    lone = m.create_position("Odd pump")["id"]
    _history(m, lone, [200])
    with pytest.raises(Invalid, match="no class history to use: it has no position class"):
        fit_life.fit(m, db, OWNERS, set(), lone, data="both")
    only = m.create_position("Only pump", position_class="Unique pump")["id"]
    _history(m, only, [200])
    with pytest.raises(Invalid, match="no history besides Only pump's own"):
        fit_life.fit(m, db, OWNERS, set(), only, data="both")


def test_saving_a_plain_fit_and_a_fit_with_a_prior(m, db):
    new = _plant(m)
    plain = fit_life.fit(m, db, OWNERS, set(), new, data="class", method="mle", save=True)
    assert plain["role"] == "fitted" and plain["source"]["scope"] == "class" and plain["fit"]["method"] == "mle"
    bayes = fit_life.fit(m, db, OWNERS, set(), new, data="both", trust="guide", save=True)
    assert bayes["role"] == "bayesian" and bayes["fit"]["interval_label"] == "90% credible interval"
    # Update with new failures… keeps working: the saved recipe (the power prior) is rebuilt.
    m.remove(new, on=(date(2018, 1, 1) + timedelta(days=350)).isoformat(), reason="failure")  # the running one fails
    again = pm.bayes_position(m, db, OWNERS, set(), new, {"model_id": bayes["model_id"]})
    assert again["counts"]["failures"] == 2 and again["trust"]["id"] == "kept"
    before = m.s.snapshot()
    m.s.rebuild()
    assert m.s.snapshot() == before


def test_a_refusal_still_carries_the_history(m, db):
    new = _plant(m)
    with pytest.raises(Invalid) as err:
        fit_life.fit(m, db, OWNERS, set(), new, data="position", method="mle")
    ctx = err.value.context
    assert ctx["counts"] == {"failures": 1, "suspensions": 1} and len(ctx["rows"]) == 2 and ctx["method"] == "mle"
    plain = fit_life.fit(m, db, OWNERS, set(), new, data="class", method="mle", age=300)
    assert plain["plot"]["scatter"]["x"] and 0 < plain["at_age"]["reliability"] < 1
    # A chance of surviving: its 90% one-sided lower bound (the app's rule), at or above the plotted
    # two-sided 90% band's lower end there, which is the 95% one-sided bound.
    at = plain["at_age"]
    assert at["bound"] == "lower" and at["upper"] is None and 0 < at["lower"] < at["reliability"]
    import numpy as np

    c = plain["curves"]
    assert at["lower"] >= float(np.interp(300.0, c["x"], c["sf_lower"])) - 1e-3


def test_a_prior_around_a_value_between_two_bounds(m, db):
    new = _plant(m)
    prior = {"kind": "around", "distribution": "weibull", "unit": "days",
             "params": {"alpha": {"about": 400, "between": [300, 600]}, "beta": {"between": [1.5, 4]}}}
    got = fit_life.fit(m, db, OWNERS, set(), new, data="position", method="bayes", prior=prior)
    # Centred on the 400 said (not the 424 between 300 and 600), the range widened on the short side to keep it so.
    assert got["baseline"]["name"] == ("alpha about 400, 90% between 267 and 600 (widened from 300–600 to keep 400 in the "
                                       "middle); beta 90% between 1.5 and 4")
    assert "(as stated)" in got["words"] and got["interval_label"] == "90% credible interval"
    # The same as SurPyval directly.
    own = m.life_data(new)
    direct = sp.Weibull.fit_bayes(np.array([r["x"] for r in own], float), c=np.array([r["c"] for r in own]),
                                  priors={"alpha": sp.prior.NormalOnScale(400 / 1.5, 600), "beta": sp.prior.between(1.5, 4)})
    assert next(p["median"] for p in got["posterior"] if p["name"] == "alpha") == pytest.approx(direct.params[0], rel=0.01)
    # An exponential by its mean life.
    exp = fit_life.fit(m, db, OWNERS, set(), new, method="bayes",
                       prior={"kind": "around", "distribution": "exponential", "unit": "days",
                              "params": {"mean": {"about": 400, "between": [200, 800]}}})
    assert "the mean life about 400" in exp["baseline"]["name"]
    for bad, words in (({"alpha": {"between": [600, 300]}}, "low bound must be below"),
                       ({"alpha": {"about": 900, "between": [300, 600]}}, "must lie between the bounds"),
                       ({}, "at least one parameter"), ({"gamma": {"between": [1, 2]}}, "takes alpha, beta")):
        with pytest.raises(Invalid, match=words):
            fit_life.fit(m, db, OWNERS, set(), new, method="bayes", prior={"kind": "around", "params": bad})
    saved = fit_life.fit(m, db, OWNERS, set(), new, method="bayes", prior=prior, save=True)
    assert saved["role"] == "bayesian"


# ---- The unit is the model's own (SurPyval's model.unit) -------------------------------


def test_a_position_fit_carries_its_unit_into_surpyval_plain_and_with_a_prior(m, db):
    from backend.services import bayes_life as bl
    from backend.services import models as models_service

    new = _plant(m)
    plain = fit_life.fit(m, db, OWNERS, set(), new, data="class", method="mle", save=True)
    saved = models_service.get_model(db, plain["model_id"], ORG)
    assert saved.serialized["model"]["unit"] == "Days" and saved.results["unit"] == "Days"
    bayes = fit_life.fit(m, db, OWNERS, set(), new, data="both", trust="guide", save=True)
    doc = models_service.get_model(db, bayes["model_id"], ORG)
    assert bl.rebuild(doc.spec).unit == "Days"  # the update's model, in the app's spelling


def test_the_class_prior_centre_is_fitted_in_the_fit_unit(m, db, monkeypatch):
    seen = []
    real = sp.Weibull.fit

    def spy(*args, **kwargs):
        model = real(*args, **kwargs)
        seen.append(model.unit)
        return model

    monkeypatch.setattr(sp.Weibull, "fit", spy)
    new = _plant(m)
    fit_life.fit(m, db, OWNERS, set(), new, data="both", trust="guide")
    assert seen and set(seen) == {"Days"}


def test_a_failure_counts_for_its_mode_wherever_the_mode_was_named(m, db):
    """Three seals failed by the same mode: one named on the replacement, one in a failure report, one at an inspection;
    and one by another mode. A fit for the mode takes the three as failures, and the fourth as still running then."""
    pump = m.create_position("Pump", position_class="Slurry pump")["id"]
    leaks = m.add_failure_mode(pump, "Seal leaks")["id"]
    day = lambda n: (date(2020, 1, 1) + timedelta(days=n)).isoformat()  # noqa: E731
    m.fit(pump, new_item={"name": "Seal 1"}, on=day(0))
    m.remove(pump, on=day(300), reason="failure", failure_mode_id=leaks)
    m.fit(pump, new_item={"name": "Seal 2"}, on=day(300))
    m.file_failure_report(pump, "Leaking", occurred_on=day(700), failure_mode_text="Seal leaks")
    m.remove(pump, on=day(710), reason="planned")
    m.fit(pump, new_item={"name": "Seal 3"}, on=day(710))
    wo = m.open_work_order(pump, "Look at the seal")["id"]
    m.close_work_order(wo, on=day(1200), actions=[{"kind": "inspect", "finding": "found_failed", "failure_mode_id": leaks}])
    m.remove(pump, on=day(1210), reason="planned")
    m.fit(pump, new_item={"name": "Seal 4"}, on=day(1210))
    m.remove(pump, on=day(1500), reason="failure", failure_mode_text="Shaft worn")

    every = m.life_data(pump)
    assert [(r["c"], r["failure_mode"]) for r in every] == [
        (0, "Seal leaks"), (0, "Seal leaks"), (2, "Seal leaks"), (0, "Shaft worn")]
    rows = pm._rows_for(m, every, {"seal leaks"})
    assert [(r["c"], r["x"]) for r in rows] == [(0, 300), (0, 400), (2, every[2]["x"]), (1, 290)]
    got = fit_life.fit(m, db, OWNERS, set(), pump, failure_mode_ids=[leaks], distribution="weibull")
    assert (got["counts"]["failures"], got["counts"]["suspensions"]) == (3, 1)
