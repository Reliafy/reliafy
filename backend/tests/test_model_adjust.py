"""Adjust for conditions: a life model with a known hazard ratio (SurPyval's ``hr``), or a known
factor on its life (``rescale_time``).

The adjusted model is a new saved model that records its original and the ratio; the
original is unchanged. Its numbers are SurPyval's: B-life bounds hold the ratio fixed,
and the mean life's bound, which SurPyval refuses with a ratio, is said to be missing.
"""
import math

import mongomock
import numpy as np
import pytest

pytestmark = pytest.mark.usefixtures("mcp_on")

WEIBULL = [{"name": "alpha", "value": 1000}, {"name": "beta", "value": 2}]
# Times from a Weibull(1000, 2), with a few still running.
TIMES = [212, 340, 410, 488, 530, 611, 702, 760, 845, 910, 1010, 1140, 1290, 1500]
CSV = "time,c\n" + "\n".join(f"{t},{1 if i % 5 == 4 else 0}" for i, t in enumerate(TIMES)) + "\n"


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.main import app
    from backend.services import models as models_service

    monkeypatch.setattr(config, "AUTH_DISABLED", True)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    test_db = mongomock.MongoClient()["reliafy_adjust"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    models_service._LIVE.clear()
    tc = TestClient(app)
    tc.db = test_db
    return tc


def _params_model(client, distribution="weibull", params=WEIBULL, name="Pump"):
    r = client.post("/api/models/from-params",
                    json={"name": name, "distribution": distribution, "unit": "hours", "params": params})
    assert r.status_code == 200, r.text
    return r.json()


def _fitted_model(client, name="Bearings"):
    r = client.post("/api/models", data={"name": name, "distribution": "weibull", "x": "time", "c": "c",
                                         "unit": "hours"},
                    files={"file": ("bearings.csv", CSV.encode(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def _b10(life):
    return next(b for b in life["b_lives"] if b["label"] == "B10")


def test_the_hand_check_b10_at_a_hazard_ratio_of_1_5(client):
    # B10 = alpha * (-ln 0.9 / hr) ** (1 / beta): 265.0 h at hr 1.5, against 324.6 h unadjusted.
    m = _params_model(client)
    r = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": 1.5})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["before"]["b10"] == pytest.approx(1000 * (-math.log(0.9)) ** 0.5, rel=1e-9)
    assert got["before"]["b10"] == pytest.approx(324.59, abs=0.01)
    assert got["after"]["b10"] == pytest.approx(1000 * (-math.log(0.9) / 1.5) ** 0.5, rel=1e-9)
    assert got["after"]["b10"] == pytest.approx(265.03, abs=0.01)
    # A Weibull with hr is the Weibull at scale alpha * hr ** (-1 / beta): its mean in closed form.
    assert got["after"]["mean"] == pytest.approx(1000 * 1.5 ** -0.5 * math.gamma(1.5), rel=1e-9)
    assert got["default_name"] == "Pump (×1.5 hazard)"
    assert "same" in got["assumes"] and got["life_scale_note"] is None
    assert client.db.models.count_documents({}) == 1  # a preview saves nothing


def test_saved_it_is_a_new_model_recording_its_original_and_the_original_is_unchanged(client):
    m = _params_model(client)
    r = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": 1.5, "save": True})
    assert r.status_code == 200, r.text
    child = r.json()
    assert child["id"] != m["id"] and child["name"] == "Pump (×1.5 hazard)"
    res = child["results"]
    assert res["extras"]["hr"] == 1.5
    assert res["adjusted"]["from_model_id"] == m["id"] and res["adjusted"]["hazard_ratio"] == 1.5
    assert child["spec"]["adjusted"]["from_name"] == "Pump"
    assert _b10(res["life"])["value"] == pytest.approx(265.03, abs=0.01)
    # Its calculator answers with the ratio too.
    ev = client.post(f"/api/models/{child['id']}/evaluate", json={"values": [500]})
    assert ev.status_code == 200, ev.text
    parent = client.get(f"/api/models/{m['id']}").json()
    assert "hr" not in (parent["results"].get("extras") or {})
    assert _b10(parent["results"]["life"])["value"] == pytest.approx(324.59, abs=0.01)


def test_a_fitted_model_keeps_its_fit_and_the_b_life_bounds_hold_the_ratio_fixed(client):
    import surpyval as sp

    m = _fitted_model(client)
    r = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": 1.5, "save": True})
    assert r.status_code == 200, r.text
    child = r.json()
    res = child["results"]
    assert res["plot"] is None and res["gof"] == []  # the original's fit to its data, not this curve's
    b10 = _b10(res["life"])
    # The same fit with hr set: SurPyval's own Wald bound on the quantile, hr held fixed.
    x = np.array(TIMES, dtype=float)
    c = np.array([1 if i % 5 == 4 else 0 for i in range(len(TIMES))])
    fit = sp.Weibull.fit(x, c=c)
    d = fit.to_dict()
    d["hr"] = 1.5
    hot = sp.from_dict(d)
    assert b10["value"] == pytest.approx(float(hot.qf(0.1)), rel=1e-6)
    assert b10["lower"] == pytest.approx(float(np.ravel(hot.quantile_cb(np.array([0.1]), alpha_ci=0.1,
                                                                       bound="lower"))[0]), rel=1e-4)
    assert b10["lower"] < b10["value"]
    # SurPyval 0.30 on bounds the mean life with a hazard ratio, hr held fixed (0.29 refused it, and the
    # page said so in words): the app shows SurPyval's own bound.
    mean_lower = float(np.ravel(hot.mean_cb(alpha_ci=0.1, bound="lower"))[0])
    assert res["life"]["mttf"]["lower"] == pytest.approx(mean_lower, rel=1e-6)
    assert res["life"]["mttf"]["lower"] < res["life"]["mttf"]["value"]
    assert not res["life"]["mttf"].get("note")
    # The calculator's band, from the restored fit.
    cb = client.post(f"/api/models/{child['id']}/confidence", json={"on": "sf", "values": [500]})
    assert cb.status_code == 200, cb.text
    # Brought back from its saved fit, or (with none saved) refitted from the data with the ratio set again.
    from backend.services import models as models_service

    for drop_saved in (False, True):
        models_service._LIVE.clear()
        if drop_saved:
            client.db.models.update_one({"_id": child["id"]}, {"$set": {"serialized": None}})
        life = client.post(f"/api/models/{child['id']}/life", json={}).json()
        assert _b10(life)["value"] == pytest.approx(b10["value"], rel=1e-9)
        assert _b10(life)["lower"] == pytest.approx(b10["lower"], rel=1e-6)
    # Refitting it in place would drop the ratio: refused, saying what to do.
    with pytest.raises(Exception, match="refit the original"):
        models_service.update_fit(client.db, child["id"], child_owner(client, child), "weibull", {"x": "time", "c": "c"}, [], None,
                                  "hours", None)


def _saved(client, model, **body):
    r = client.post(f"/api/models/{model['id']}/adjust", json={**body, "save": True})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_life_scale_stretches_every_life_and_its_bounds_by_the_factor(client):
    m = _fitted_model(client)
    got = client.post(f"/api/models/{m['id']}/adjust", json={"life_scale": 8}).json()
    for figure in ("b10", "b10_lower", "mean", "mean_lower"):
        assert got["after"][figure] == pytest.approx(got["before"][figure] * 8, rel=1e-6), figure
    # The ratio that gives a Weibull the same lives is said, but not what the model is made of: worked
    # out from the fitted beta and then held fixed, its bounds aren't 8 times the original's (here they
    # come out too high; for the cassettes in the module's docstring, too low).
    beta = next(p["value"] for p in m["results"]["params"] if p["name"] == "beta")
    assert got["hazard_ratio"] == pytest.approx(8 ** -beta)
    by_ratio = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": got["hazard_ratio"]}).json()
    assert by_ratio["after"]["b10"] == pytest.approx(got["after"]["b10"], rel=1e-9)
    assert by_ratio["after"]["b10_lower"] > 1.02 * got["after"]["b10_lower"]
    assert got["default_name"] == "Bearings (life ×8)" and got["words"] == "lasts 8 times as long (milder conditions)"
    assert "taken as known" in got["assumes"] and got["life_scale_note"] is None


def test_a_scaled_model_has_its_own_parameters_and_keeps_the_factor_and_where_it_came_from(client):
    from backend.services import models as models_service

    m = _fitted_model(client)
    child = _saved(client, m, life_scale=8, reason="  Rate doubles every 10 °C,\n55 to 25 °C ")
    before = {p["name"]: p for p in m["results"]["params"]}
    now = {p["name"]: p for p in child["results"]["params"]}
    assert now["alpha"]["value"] == pytest.approx(before["alpha"]["value"] * 8, rel=1e-9)
    assert now["alpha"]["se"] == pytest.approx(before["alpha"]["se"] * 8, rel=1e-6)
    assert now["alpha"]["ci"] == pytest.approx([v * 8 for v in before["alpha"]["ci"]], rel=1e-6)
    assert now["beta"]["value"] == pytest.approx(before["beta"]["value"], rel=1e-9)
    assert now["beta"]["ci"] == pytest.approx(before["beta"]["ci"], rel=1e-6)
    res = child["results"]
    assert "hr" not in (res.get("extras") or {}) and res["plot"] is None and res["gof"] == []
    assert res["data_range"]["last_seen"] == pytest.approx(m["results"]["data_range"]["last_seen"] * 8)
    record = res["adjusted"]
    assert record["life_scale"] == 8 and record["from_model_id"] == m["id"]
    assert record["reason"] == "Rate doubles every 10 °C, 55 to 25 °C"
    assert "lasts 8 times as long" in child["spec"]["notes"] and "55 to 25 °C" in child["spec"]["notes"]
    # Brought back from its saved fit, or refitted from the data with the factor set again.
    b10 = _b10(res["life"])
    for drop_saved in (False, True):
        models_service._LIVE.clear()
        if drop_saved:
            client.db.models.update_one({"_id": child["id"]}, {"$set": {"serialized": None}})
        life = client.post(f"/api/models/{child['id']}/life", json={}).json()
        assert _b10(life)["value"] == pytest.approx(b10["value"], rel=1e-9)
        assert _b10(life)["lower"] == pytest.approx(b10["lower"], rel=1e-6)
    # Adjusted again, the factors multiply, however the model comes back; a ratio on top is kept beside them.
    models_service._LIVE.clear()
    twice = _saved(client, child, life_scale=0.5)
    assert twice["results"]["adjusted"]["total_life_scale"] == 4
    assert _b10(twice["results"]["life"])["value"] == pytest.approx(b10["value"] / 2, rel=1e-9)
    hot = _saved(client, twice, hazard_ratio=1.5)
    assert hot["results"]["extras"]["hr"] == 1.5 and hot["results"]["adjusted"]["total_life_scale"] == 4
    client.db.models.update_one({"_id": hot["id"]}, {"$set": {"serialized": None}})
    models_service._LIVE.clear()
    life = client.post(f"/api/models/{hot['id']}/life", json={}).json()
    assert _b10(life)["value"] == pytest.approx(_b10(hot["results"]["life"])["value"], rel=1e-9)


@pytest.mark.parametrize("distribution, params, extras", [
    ("lognormal", [{"name": "mu", "value": 7}, {"name": "sigma", "value": 0.5}], None),
    ("exponential", [{"name": "failure_rate", "value": 0.001}], None),
    ("gamma", [{"name": "alpha", "value": 3}, {"name": "beta", "value": 0.01}], None),
    ("weibull", WEIBULL, {"gamma": 200}),
])
def test_any_distribution_can_last_longer_offset_included(client, distribution, params, extras):
    r = client.post("/api/models/from-params", json={"name": "Seal", "distribution": distribution, "unit": "hours",
                                                     "params": params, **({"extras": extras} if extras else {})})
    assert r.status_code == 200, r.text
    m = r.json()
    child = _saved(client, m, life_scale=2)
    for t in (300, 900):
        was = client.post(f"/api/models/{m['id']}/evaluate", json={"values": [t]}).json()
        now = client.post(f"/api/models/{child['id']}/evaluate", json={"values": [2 * t]}).json()
        assert now["curves"]["sf"] == pytest.approx(was["curves"]["sf"], rel=1e-9)
    assert _b10(child["results"]["life"])["value"] == pytest.approx(2 * _b10(m["results"]["life"])["value"], rel=1e-9)
    if extras:
        assert child["results"]["extras"]["gamma"] == 400


def test_a_saved_life_scale_from_before_keeps_the_ratio_it_was_saved_with(client):
    from backend.services import models as models_service

    m = _fitted_model(client)
    old = _saved(client, m, hazard_ratio=2.5)
    # As one was recorded then: the ratio in the extras, and the scale it was asked for as.
    client.db.models.update_one({"_id": old["id"]}, {"$set": {"results.adjusted.life_scale": 0.667, "serialized": None}})
    models_service._LIVE.clear()
    life = client.post(f"/api/models/{old['id']}/life", json={}).json()
    assert _b10(life)["value"] == pytest.approx(_b10(old["results"]["life"])["value"], rel=1e-9)


def test_download_as_python_scales_the_life_and_gives_the_same_b10(client, tmp_path):
    import re
    import subprocess
    import sys

    child = _saved(client, _fitted_model(client), life_scale=8, reason="Rate doubles every 10 °C")
    script = client.get(f"/api/models/{child['id']}/export.py").text
    assert "LIFE_FACTOR = 8" in script and "bootstrap(model" not in script
    # Said at the top too, so the lives it prints aren't taken for the test's own.
    top = " ".join(script.split('"""')[1].split())
    assert "every life 8 times as long. Assumed, not fitted. Where the factor comes from: Rate doubles every 10 °C." in top
    path = tmp_path / "model.py"
    path.write_text(script)
    out = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "Life factor, assumed: 8" in out.stdout
    line = next(x for x in out.stdout.splitlines() if x.strip().startswith("B10"))
    b10 = _b10(child["results"]["life"])
    figures = [float(v.replace(",", "")) for v in re.findall(r"\d[\d,]*\.?\d*", line.split("B10", 1)[1])]
    assert figures[0] == pytest.approx(b10["value"], rel=1e-3)
    assert any(v == pytest.approx(b10["lower"], rel=1e-3) for v in figures)


def test_any_words_for_where_the_factor_comes_from_leave_a_script_that_runs(client):
    m = _params_model(client)
    child = _saved(client, m, life_scale=2, reason='Report """R-1""" on N:\\new\\users, "final"')
    script = client.get(f"/api/models/{child['id']}/export.py").text
    compile(script, "model.py", "exec")
    assert "N:\\\\new\\\\users" in script


@pytest.mark.parametrize("body", [{"life_scale": 0}, {"life_scale": 2000}, {"life_scale": -3}])
def test_a_bad_life_scale_is_refused_in_words(client, body):
    r = client.post(f"/api/models/{_params_model(client)['id']}/adjust", json=body)
    assert r.status_code == 422 and "life scale" in r.json()["detail"]


@pytest.mark.parametrize("body", [{"hazard_ratio": 0}, {"hazard_ratio": -1}, {}, {"hazard_ratio": 1.5, "life_scale": 0.5}])
def test_bad_ratios_are_refused_in_words(client, body):
    m = _params_model(client)
    r = client.post(f"/api/models/{m['id']}/adjust", json=body)
    assert r.status_code == 422
    assert "hazard ratio" in r.json()["detail"]


def test_an_adjusted_model_goes_into_an_rbd_with_its_ratio(client):
    from backend.services import rbd_analysis, rbd_graph

    m = _params_model(client)
    child = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": 1.5, "save": True}).json()
    extras = child["results"]["extras"]
    assert rbd_graph._extras(extras, "the block") == {"hr": 1.5}
    built = rbd_analysis._build_distribution({"distribution_id": "weibull", "params": WEIBULL, "extras": extras},
                                             "the block")
    assert float(built.sf(500)) == pytest.approx(math.exp(-1.5 * 0.25), rel=1e-12)
    with pytest.raises(rbd_graph.GraphError):
        rbd_graph._extras({"hr": 0}, "the block")


def test_download_as_python_carries_the_ratio(client, tmp_path):
    import subprocess
    import sys

    m = _fitted_model(client)
    child = client.post(f"/api/models/{m['id']}/adjust", json={"hazard_ratio": 1.5, "save": True}).json()
    r = client.get(f"/api/models/{child['id']}/export.py")
    assert r.status_code == 200, r.text
    script = r.text
    assert 'fitted["hr"] = 1.5' in script
    # Not fitted to the data, so no goodness-of-fit test: neither on the page nor in the script.
    assert "gof_test" not in child["results"] and "bootstrap(model" not in script
    path = tmp_path / "model.py"
    path.write_text(script)
    out = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert "Hazard ratio (hr)   : 1.5" in out.stdout


def child_owner(client, child):
    return client.db.models.find_one({"_id": child["id"]})["owner_id"]
