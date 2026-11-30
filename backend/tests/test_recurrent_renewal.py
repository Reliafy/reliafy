"""The renewal model (every repair as good as new): the times between
failures from one distribution, the time since each system's last failure
censored. Checked against the distribution fitted to gaps worked out here,
a censored log-likelihood written out here, and the renewal function of an
exponential (λt) for the simulated expected failures."""

import math
from pathlib import Path

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval
from scipy import stats

from backend import recurrent as rec
from backend.fitting import FitError
from backend.tests import python_scripts
from backend.tests.test_mcp import _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent import A, _client

CSV = Path(__file__).parent / "fixtures" / "compressor_repairs.csv"
MAPPING = {"i": "compressor", "x": "hours_at_failure", "tr": "observed_to_h"}


def _hand_gaps():
    """Each compressor's gaps from new, and its last gap to the end of its record (censored)."""
    df = pd.read_csv(CSV)
    gaps, cens = [], []
    for _, g in df.groupby("compressor"):
        t = sorted(g["hours_at_failure"].astype(float))
        prev = 0.0
        for v in t:
            gaps.append(v - prev)
            cens.append(0)
            prev = v
        end = float(g["observed_to_h"].iloc[0])
        if end > prev:
            gaps.append(end - prev)
            cens.append(1)
    return np.array(gaps), np.array(cens)


@pytest.mark.parametrize("dist,cls", [("weibull", surpyval.Weibull), ("lognormal", surpyval.LogNormal),
                                      ("gamma", surpyval.Gamma), ("exponential", surpyval.Exponential)])
def test_the_parameters_are_the_gap_distributions_fit(dist, cls):
    payload, _ = rec.fit(pd.read_csv(CSV), MAPPING, "renewal", "hours", options={"dist": dist})
    gaps, cens = _hand_gaps()
    ref = cls.fit(gaps, cens)
    assert [p["value"] for p in payload["params"]] == pytest.approx(list(ref.params), rel=1e-6)
    assert payload["family"] == "renewal" and payload["model"]["id"] == "renewal"
    assert payload["renewal"]["dist"] == dist
    nll = next(g["value"] for g in payload["gof"] if g["id"] == "neg_ll")
    assert nll == pytest.approx(ref.neg_ll(), rel=1e-9)
    aic = next(g["value"] for g in payload["gof"] if g["id"] == "aic")
    assert aic == pytest.approx(2 * len(ref.params) + 2 * ref.neg_ll(), rel=1e-9)


def test_the_weibull_likelihood_is_the_censored_one_written_out():
    payload, _ = rec.fit(pd.read_csv(CSV), MAPPING, "renewal", "hours")
    alpha, beta = (p["value"] for p in payload["params"])
    gaps, cens = _hand_gaps()
    w = stats.weibull_min(beta, scale=alpha)
    ll = w.logpdf(gaps[cens == 0]).sum() + w.logsf(gaps[cens == 1]).sum()
    nll = next(g["value"] for g in payload["gof"] if g["id"] == "neg_ll")
    assert nll == pytest.approx(-ll, rel=1e-9)
    # Its mean time between failures, α Γ(1 + 1/β), with a 90% one-sided lower bound below it.
    ren = payload["renewal"]
    assert ren["mean_gap"] == pytest.approx(alpha * math.gamma(1 + 1 / beta), rel=1e-9)
    assert 0 < ren["mean_gap_lower"] < ren["mean_gap"]
    assert "90% one-sided" in ren["sentence"] and "as good as new" in ren["sentence"]


def test_an_exponential_renewal_expects_lambda_t_failures():
    payload, cid = rec.fit(pd.read_csv(CSV), MAPPING, "renewal", "hours", options={"dist": "exponential"})
    lam = payload["params"][0]["value"]
    fit = payload["mcf"]["fitted"]
    assert fit["simulated"]
    x, m = np.array(fit["x"]), np.array(fit["mcf"])
    k = len(x) - 1
    assert m[k] == pytest.approx(lam * x[k], rel=0.05)
    # An exponential renewal's next failure doesn't depend on the time since the last repair.
    live = rec.get_live(cid)
    out = rec.next_failure(live, 500, within=[1000])
    assert out["within"][0]["prob_failure"] == pytest.approx(1 - math.exp(-lam * 1000), rel=1e-3)
    assert out["assumption"].startswith("As good as new")


def test_refusals_say_why():
    df = pd.read_csv(CSV)
    dup = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    with pytest.raises(FitError, match="two failures at"):
        rec.fit(dup, MAPPING, "renewal", "hours")
    with pytest.raises(FitError, match="watched from new"):
        rec.fit(df.assign(entry=100.0), {**MAPPING, "tl": "entry"}, "renewal", "hours")
    with pytest.raises(FitError, match="Unknown distribution"):
        rec.fit(df, MAPPING, "renewal", "hours", options={"dist": "normal"})


def test_saved_renewal_model_and_its_script(monkeypatch, tmp_path):
    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    from backend.auth import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        opts = client.get("/api/recurrent/options").json()
        assert any(m["id"] == "renewal" and m["family"] == "renewal" for m in opts["models"])
        assert [d["id"] for d in opts["renewal_dists"]] == ["weibull", "lognormal", "gamma", "exponential"]
        form = {**MAPPING, "unit": "hours", "model": "renewal", "dist": "gamma", "name": "Compressors renewal"}
        r = client.post("/api/recurrent/models", data=form, files={"file": ("c.csv", CSV.read_bytes(), "text/csv")})
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        res = client.get(f"/api/recurrent/models/{mid}").json()["results"]
        assert res["model"]["name"] == "Renewal (as good as new), gamma gaps"
        calc = client.post(f"/api/recurrent/models/{mid}/calculate", json={"t": 4000, "start": 3000}).json()
        assert calc["expected"]["value"] > 0 and calc["expected"]["ci"]
        src = client.get(f"/api/recurrent/models/{mid}/export.py").text
        out = python_scripts.run(src, tmp_path)
        for p in res["params"]:
            python_scripts.close(out[f"Parameter {p['name']}"]["value"], p["value"])
            python_scripts.close(out[f"Parameter {p['name']}"]["low"], p["ci"][0])
        python_scripts.close(out["Mean time between failures"]["value"], res["renewal"]["mean_gap"])
        python_scripts.close(out["Mean time between failures"]["bound"], res["renewal"]["mean_gap_lower"])
    finally:
        app.dependency_overrides.clear()


@pytest.mark.usefixtures("mcp_on")
def test_the_mcp_tool_fits_the_same_renewal(env):  # noqa: F811
    df = pd.read_csv(CSV)
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False, "model": "renewal",
                                             "dist": "lognormal", "times": df.hours_at_failure.tolist(),
                                             "systems": df.compressor.tolist(),
                                             "observed_to": df.observed_to_h.tolist(), "unit": "hours"}))
    ref, _ = rec.fit(df, MAPPING, "renewal", "hours", options={"dist": "lognormal"})
    assert [p["value"] for p in out["params"]] == pytest.approx([p["value"] for p in ref["params"]], rel=1e-9)


def test_a_saved_renewal_result_is_current_and_not_refitted_on_read():
    from backend.schema import RecurrentModelDoc
    from backend.services import recurrent as recurrent_service

    payload, _ = rec.fit(pd.read_csv(CSV), MAPPING, "renewal", "hours", gof_test=False)
    doc = RecurrentModelDoc(id="m", name="R", owner_id=A, dataset_id="d", spec={"model_id": "renewal"},
                            results=payload)
    assert not recurrent_service._stale_results(doc)
