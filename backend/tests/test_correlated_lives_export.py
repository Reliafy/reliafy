"""Download as Python for a correlated-lives (copula) model (DSC-J04): the script fits each life and
the copula with SurPyval and prints the page's figures."""

import io
import json

import mongomock
import pytest

from backend.tests.python_scripts import close, run
from backend.tests.test_cure_and_correlated_lives import OTHER, brakes

OWNER = "owner-export"


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(db, "_db", mongomock.MongoClient()["reliafy_correlated_export"])
    monkeypatch.setattr(db, "_simulated", True)
    app.dependency_overrides[get_current_user] = lambda: {"uid": OWNER, "email": "t@example.org", "name": "T"}
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("copula", ["frank", "best"])
def test_the_script_prints_the_pages_figures(client, tmp_path, copula):
    df = brakes()
    form = {"name": "Brakes", "distribution": "correlated_lives", "x": "left", "c": "left_status",
            "unit": "hours", "correlated": json.dumps({**OTHER, "copula": copula})}
    res = client.post("/api/models", data=form,
                      files={"file": ("brakes.csv", io.BytesIO(df.to_csv(index=False).encode()), "text/csv")})
    assert res.status_code == 200, res.text
    saved = res.json()
    results = saved["results"]
    script = client.get(f"/api/models/{saved['id']}/export.py")
    assert script.status_code == 200, script.text
    assert "fit_from_df" in script.text and "requirements: surpyval==" in script.text
    printed = run(script.text, tmp_path)
    for life in results["lives"]:
        for p in life["params"]:
            got = printed[f"{life['column']} {p['name']}"]
            close(got["value"], p["value"])
            if p.get("ci"):
                close(got["low"], p["ci"][0], rel=1e-4)
                close(got["high"], p["ci"][1], rel=1e-4)
    for p in results["copula"]["params"]:
        close(printed[p["name"]]["value"], p["value"])
        close(printed[p["name"]]["low"], p["ci"][0], rel=1e-4)
    close(printed["Kendall's tau"]["value"], results["copula"]["kendall_tau"])
    aic = next(g for g in results["gof"] if g["id"] == "aic")["value"]
    close(printed["AIC"]["value"], aic)
    b10 = results["joint"][0]
    close(printed["Joint reliability at the B10s"]["value"], b10["reliability"])
    close(printed["Joint reliability at the B10s"]["bound"], b10["lower"], rel=1e-4)
    close(printed["Every life failed at the B10s"]["value"], b10["all_fail"])
    close(printed["Every life failed at the B10s"]["bound"], b10["all_fail_upper"], rel=1e-4)
    close(printed["Product of each life's failure probability at the B10s"]["value"], b10["all_fail_independent"])
    # Times of one's own, one per life, by changing one line.
    assert script.text.count("ASKED = []") == 1
    asked = run(script.text.replace("ASKED = []", "ASKED = [[60, 150]]"), tmp_path, "asked.py")
    at = client.post(f"/api/models/{saved['id']}/joint-reliability", json={"at": [60, 150]}).json()
    close(asked["Joint reliability at your times 1"]["value"], at["reliability"])
    close(asked["Every life failed at your times 1"]["value"], at["all_fail"])
    close(asked["Every life failed at your times 1"]["bound"], at["all_fail_upper"], rel=1e-4)


def test_the_script_answers_the_times_asked_on_the_page(client, tmp_path):
    form = {"name": "Brakes", "distribution": "correlated_lives", "x": "left", "c": "left_status",
            "unit": "hours", "correlated": json.dumps({**OTHER, "copula": "frank"})}
    res = client.post("/api/models", data=form,
                      files={"file": ("brakes.csv", io.BytesIO(brakes().to_csv(index=False).encode()), "text/csv")})
    path = f"/api/models/{res.json()['id']}"
    page = client.post(f"{path}/joint-reliability", json={"at": [50, 150]}).json()
    script = client.get(f"{path}/export.py?times=50,150")
    assert script.status_code == 200 and "ASKED = [[50, 150]]" in script.text
    printed = run(script.text, tmp_path)
    close(printed["Joint reliability at your times 1"]["value"], page["reliability"])
    close(printed["Every life failed at your times 1"]["value"], page["all_fail"])
    # One number stands for every life; anything else is refused in words.
    assert "ASKED = [[60, 60]]" in client.get(f"{path}/export.py?times=60").text
    assert "ASKED = []" in client.get(f"{path}/export.py").text
    for bad, says in (("50,x", "separated by commas"), ("-5", "separated by commas"), ("1,2,3", "one time per life: 2")):
        got = client.get(f"{path}/export.py", params={"times": bad})
        assert got.status_code == 422 and says in got.json()["detail"], bad
