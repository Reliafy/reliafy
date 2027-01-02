"""Repairable Fit best: every repairable model fitted to the same events and
ranked by AIC. One conveyor drive's stoppages to a 9,000 h record end:
Crow-AMSAA 770.017, Cox-Lewis 772.178, HPP 802.424 (worked out
independently for the scenario); the HPP's AIC by hand; the renewal's from
the distribution fitted to the gaps."""

import json
import math
from pathlib import Path

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval

from backend import recurrent as rec
from backend.tests import python_scripts
from backend.tests.test_mcp import _call, _ok, env  # noqa: F401 - env is a fixture
from backend.tests.test_recurrent import A, _client

CSV = Path(__file__).parent / "fixtures" / "conveyor_drive_stoppages.csv"
MAPPING = {"i": "drive", "x": "hours_at_stoppage", "tr": "record_ends_h"}


@pytest.fixture(scope="module")
def best():
    payload, _ = rec.fit(pd.read_csv(CSV), MAPPING, "best", "hours", gof_test=False)
    return payload


def _row(best, cid):
    return next(c for c in best["selection"]["candidates"] if c["id"] == cid)


def test_the_ranking_matches_the_independent_aics(best):
    sel = best["selection"]
    assert sel["criterion"] == "aic"
    assert best["model"]["id"] == "crow_amsaa" and sel["winner"]["id"] == "crow_amsaa"
    assert _row(best, "crow_amsaa")["aic"] == pytest.approx(770.017, abs=0.05)
    assert _row(best, "cox_lewis")["aic"] == pytest.approx(772.178, abs=0.05)
    assert _row(best, "hpp")["aic"] == pytest.approx(802.424, abs=0.05)
    aics = [c["aic"] for c in sel["candidates"]]
    assert aics == sorted(aics) and sel["candidates"][0]["delta"] == 0
    assert {c["id"]: c["k"] for c in sel["candidates"]} == {
        "crow_amsaa": 2, "hpp": 1, "cox_lewis": 2, "grp_i": 3, "grp_ii": 3, "ara": 3, "ari": 3, "g1": 3,
        "renewal:weibull": 2, "renewal:lognormal": 2, "renewal:gamma": 2, "inflection_s": 3}
    assert {f["id"] for f in sel["left_out"]} == {"duane", "renewal:exponential", "pi_nhpp", "jelinski_moranda",
                                                 "littlewood_verrall"}
    # Failures coming faster: the software growth models that only fit a
    # falling rate can't be fitted, each saying why in plain words.
    failed = {f["id"]: f["reason"] for f in sel["failed"]}
    assert set(failed) == {"goel_okumoto", "yamada_delayed_s", "musa_okumoto"}
    assert all("no reliability growth" in why and "aic()" not in why for why in failed.values())
    assert "AIC" in sel["note"] and "parameters" in sel["note"]


def test_the_hpp_aic_by_hand(best):
    df = pd.read_csv(CSV)
    n, T = len(df), 9000.0
    lam = n / T
    ll = n * math.log(lam) - lam * T
    assert _row(best, "hpp")["aic"] == pytest.approx(2 * 1 - 2 * ll, rel=1e-9)


def test_the_renewal_aic_is_the_gap_distributions(best):
    t = np.sort(pd.read_csv(CSV)["hours_at_stoppage"].to_numpy(dtype=float))
    gaps = np.r_[np.diff(np.r_[0.0, t]), 9000.0 - t[-1]]
    cens = np.r_[np.zeros(t.size, dtype=int), 1]
    ref = surpyval.Weibull.fit(gaps, cens)
    assert _row(best, "renewal:weibull")["aic"] == pytest.approx(ref.aic(), rel=1e-9)


def test_models_that_cant_fit_are_listed_with_why():
    df = pd.read_csv(CSV)
    windows = {"CV-7": [[0, 4000], [5000, 9000]]}
    payload, _ = rec.fit(df[(df.hours_at_stoppage < 4000) | (df.hours_at_stoppage > 5000)], MAPPING, "best",
                         "hours", gof_test=False, windows=windows)
    failed = {f["id"]: f["reason"] for f in payload["selection"]["failed"]}
    assert set(failed) >= {"grp_i", "renewal:weibull"}
    assert "without a break" in failed["grp_i"]
    ranked = {c["id"] for c in payload["selection"]["candidates"]}
    assert ranked == {"crow_amsaa", "hpp", "cox_lewis", "inflection_s"}


def test_saved_fit_best_is_the_winner_with_its_ranking_and_script(monkeypatch, tmp_path):
    client, app = _client(monkeypatch, mongomock.MongoClient()["reliafy_test"])
    from backend import db
    from backend.auth import get_current_user

    app.dependency_overrides[get_current_user] = lambda: {"uid": A, "email": "x@x.com", "name": "X"}
    try:
        form = {**MAPPING, "unit": "hours", "model": "best", "name": "Conveyor"}
        r = client.post("/api/recurrent/models", data=form, files={"file": ("c.csv", CSV.read_bytes(), "text/csv")})
        assert r.status_code == 200, r.text
        mid = r.json()["id"]
        doc = db.get_db().recurrent_models.find_one({"_id": mid})
        assert doc["spec"]["model_id"] == "crow_amsaa" and doc["spec"]["fit_best"] == {"criterion": "aic"}
        res = client.get(f"/api/recurrent/models/{mid}").json()["results"]
        assert res["selection"]["winner"]["id"] == "crow_amsaa"
        src = client.get(f"/api/recurrent/models/{mid}/export.py").text
        out = python_scripts.run(src, tmp_path)
        for c in res["selection"]["candidates"]:
            python_scripts.close(out[f"AIC {c['name']}"]["value"], c["aic"], rel=1e-4)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.usefixtures("mcp_on")
def test_the_mcp_tool_ranks_the_same(env, best):  # noqa: F811
    df = pd.read_csv(CSV)
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent", "save": False, "model": "best",
                                             "times": df.hours_at_stoppage.tolist(), "systems": df.drive.tolist(),
                                             "observed_to": 9000, "unit": "hours"}))
    fb = out["fit_best"]
    assert fb["criterion"] == "aic" and fb["ranking"][0]["model"] == "Crow-AMSAA (NHPP)"
    assert [r["k"] for r in fb["ranking"]] == [c["k"] for c in best["selection"]["candidates"]]
    assert json.dumps(fb["left_out"])


def test_fit_best_says_why_in_plain_words_with_ties():
    """SWR-J01: tied defect times made the imperfect-repair and renewal candidates fail with library
    wording ("fit with `zi=True`", "GeneralizedOneRenewal has tied event times"); each now names the tie."""
    import re as _re

    df = pd.DataFrame({"t": [1.0, 5, 5, 10, 22, 40, 41, 60, 85, 120, 160, 210, 300, 420, 560]})
    payload, _ = rec.fit(df, {"x": "t", "one_stream": True}, "best", "hours", gof_test=False, record_end=800)
    failed = {f["id"]: f["reason"] for f in payload["selection"]["failed"]}
    assert {"g1", "grp_i", "renewal:weibull"} <= set(failed)
    for why in failed.values():
        assert "`" not in why and "zi=True" not in why and not why.endswith(".")
        assert not _re.search(r"[A-Z][a-z]+[A-Z][a-z]+[A-Z][a-z]+", why)
    assert failed["g1"] == "two failures at the same time (at 5 hours): this model needs a time above 0 between failures"


def test_plain_fit_reason_keeps_plain_text_and_hides_library_words():
    df = pd.DataFrame({"t": [1.0, 2.0]})
    m = {"x": "t", "one_stream": True}
    assert rec.plain_fit_reason("needs covariates.", df, m) == "needs covariates"
    assert rec.plain_fit_reason("Optimiser in SomeClassName failed", df, m) == \
        "the fit's search found no best fit on this data"
