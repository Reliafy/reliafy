"""Compare groups of life data (#175): log-rank, RMST difference, Gray's test.

The service against SurPyval directly, the dataset endpoint (and who may call
it), and the ``analyse compare_groups`` MCP tool.
"""

import matplotlib

matplotlib.use("Agg")

import io

import mongomock
import numpy as np
import pandas as pd
import pytest
import surpyval as sp

from backend.services import compare_groups as cg
from backend.services.compare_groups import CompareGroupsError

# The AML maintenance data (R's survival::aml): survdiff gives chi2 = 3.4 on 1 dof.
AML_X = [9, 13, 13, 18, 23, 28, 31, 34, 45, 48, 161, 5, 5, 8, 8, 12, 16, 23, 27, 30, 33, 43, 45]
AML_C = [0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0]
AML_G = ["Maintained"] * 11 + ["Nonmaintained"] * 12


def _aml(**extra) -> pd.DataFrame:
    return pd.DataFrame({"weeks": AML_X, "censored": AML_C, "arm": AML_G, **extra})


def _run(df, **kw):
    prep_keys = ("time_column", "group_column", "censor_column", "count_column", "cause_column", "c_invert")
    prep = {k: kw.pop(k) for k in list(kw) if k in prep_keys}
    data = cg.prepare(df, **prep)
    return cg.compare_groups(data, group_column=prep.get("group_column"), **kw)


# ---- the statistics match SurPyval --------------------------------------------------------

def test_two_groups_match_surpyval_logrank_and_rmst():
    res = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", unit="weeks")
    ref = sp.logrank(AML_X, AML_G, c=AML_C)
    assert res["logrank"]["statistic"] == pytest.approx(ref.statistic) == pytest.approx(3.396, abs=1e-3)
    assert res["logrank"]["dof"] == 1 and res["logrank"]["p_value"] == pytest.approx(ref.p_value)
    assert [t["id"] for t in res["tests"]] == ["log-rank", "gehan", "tarone-ware"]
    assert res["tests"][1]["statistic"] == pytest.approx(2.723, abs=1e-3)

    x, c, g = np.array(AML_X), np.array(AML_C), np.array(AML_G)
    km = {k: sp.KaplanMeier.fit(x[g == k], c=c[g == k]) for k in ("Maintained", "Nonmaintained")}
    # Default horizon: the shorter group's longest time, said as such.
    assert res["tau"] == 45.0
    assert res["tau_source"] == "auto" and res["tau_group"] == "Nonmaintained"
    d = sp.rmst_diff(km["Nonmaintained"], km["Maintained"], tau=45.0, alpha_ci=0.10)  # 90%
    (diff,) = res["rmst_differences"]
    assert diff["reference"] == "Maintained" and diff["group"] == "Nonmaintained"
    for key in ("difference", "lower", "upper", "p_value"):
        assert diff[key] == pytest.approx(d[key])
    groups = {s["group"]: s for s in res["groups"]}
    assert groups["Maintained"]["rmst"] == pytest.approx(km["Maintained"].rmst(tau=45.0)["rmst"])
    assert groups["Maintained"]["units"] == 11 and groups["Maintained"]["failures"] == 7
    assert groups["Nonmaintained"]["censored"] == 1
    # Each curve is the KM step function from (0, 1).
    curve = groups["Maintained"]["curve"]
    assert curve["x"][0] == 0 and curve["R"][0] == 1
    assert curve["R"][1:] == pytest.approx(list(km["Maintained"].R))
    # ...with SurPyval's 90% two-sided ends at each point, for the band.
    ends = km["Maintained"].cb(np.array(curve["x"][1:]), on="sf", alpha_ci=0.10, bound="two-sided")
    known = np.isfinite(ends).all(axis=1)
    assert np.array(curve["lower"][1:], dtype=float)[known] == pytest.approx(ends[known, 0])
    assert np.array(curve["upper"][1:], dtype=float)[known] == pytest.approx(ends[known, 1])
    assert (curve["lower"][0], curve["upper"][0]) == (1.0, 1.0)


def test_summary_is_labelled_numbers():
    res = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", unit="weeks")
    v = res["verdict"]
    assert v["significant"] is False and v["better"] is None  # p = 0.065
    assert v["text"].startswith("Log-rank p = 0.07. Restricted mean life over the first ")
    assert "Maintained minus Nonmaintained: " in v["text"] and "weeks (90% CI" in v["text"]

    # A clear difference: the same labelled line; better/worse name the higher and lower RMST.
    rng = np.random.default_rng(3)
    df = pd.DataFrame({"hours": np.r_[rng.weibull(2, 40) * 1000, rng.weibull(2, 40) * 2000],
                       "supplier": ["A"] * 40 + ["B"] * 40})
    res = _run(df, time_column="hours", group_column="supplier", unit="h")
    v = res["verdict"]
    assert v["significant"] and v["better"] == "B" and v["worse"] == "A"
    assert v["text"].startswith("Log-rank p < 0.001. Restricted mean life over the first ")
    assert "supplier B minus supplier A: " in v["text"]


def test_more_than_two_groups_and_numeric_labels():
    from backend.services import samples

    df = pd.read_csv(io.BytesIO(samples._INSULATING_FLUID_CSV))
    res = _run(df, time_column="minutes", group_column="kV", unit="minutes")
    assert [g["group"] for g in res["groups"]] == ["30", "32", "34", "36"]  # 30.0 reads "30"
    assert res["logrank"]["dof"] == 3 and res["logrank"]["p_value"] < 0.001
    assert [d["group"] for d in res["rmst_differences"]] == ["32", "34", "36"]
    assert res["verdict"]["better"] == "30" and res["verdict"]["worse"] == "36"
    assert "highest kV 30" in res["verdict"]["text"] and "lasts" not in res["verdict"]["text"]

    # Pick, order and reference.
    res = _run(df, time_column="minutes", group_column="kV", groups=[36, 30], reference="30", tau=20)
    assert [g["group"] for g in res["groups"]] == ["36", "30"] and res["reference"] == "30"
    assert res["tau"] == 20 and res["rmst_differences"][0]["group"] == "36"


def test_counts_and_inverted_flags():
    base = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored")
    flipped = _aml(failed=[1 - c for c in AML_C])
    inv = _run(flipped, time_column="weeks", group_column="arm", censor_column="failed", c_invert=True)
    assert inv["logrank"]["statistic"] == pytest.approx(base["logrank"]["statistic"])

    df = pd.DataFrame({"t": [10, 20, 30, 15, 25], "n": [2, 1, 1, 3, 1], "g": ["a", "a", "a", "b", "b"]})
    res = _run(df, time_column="t", group_column="g", count_column="n")
    ref = sp.logrank([10, 20, 30, 15, 25], ["a", "a", "a", "b", "b"], n=[2, 1, 1, 3, 1])
    assert res["logrank"]["statistic"] == pytest.approx(ref.statistic)
    assert {g["group"]: g["units"] for g in res["groups"]} == {"a": 4, "b": 4}


def test_gray_test_per_failure_mode():
    rng = np.random.default_rng(0)
    group = rng.binomial(1, 0.5, 200)
    t_a = rng.exponential(1 / (0.1 * np.exp(0.7 * group)))
    t_b = rng.exponential(1 / 0.05, 200)
    t_c = rng.uniform(0, 20, 200)
    x = np.minimum(np.minimum(t_a, t_b), t_c).round(3)
    censored = (t_c < np.minimum(t_a, t_b)).astype(int)
    mode = np.where(t_a < t_b, "seal", "bearing")
    # A running unit's mode cell is ignored (often blank, sometimes filled in).
    df = pd.DataFrame({"t": x, "c": censored, "site": np.where(group == 1, "North", "South"), "mode": mode})
    res = _run(df, time_column="t", group_column="site", censor_column="c", cause_column="mode")
    cr = res["competing_risks"]
    assert cr["available"]
    by_mode = {r["mode"]: r for r in cr["results"]}
    e = np.where(censored == 1, None, mode)
    ref = sp.gray_test(x, e, np.where(group == 1, "North", "South"), event="seal")
    assert by_mode["seal"]["statistic"] == pytest.approx(ref.statistic)
    assert by_mode["seal"]["significant"] and by_mode["seal"]["dof"] == 1

    one_mode = _run(df.assign(mode="seal"), time_column="t", group_column="site", censor_column="c",
                    cause_column="mode")
    assert one_mode["competing_risks"]["available"] is False
    assert "competing" in one_mode["competing_risks"]["reason"]


def _pump_modes() -> pd.DataFrame:
    from backend.services import samples
    return pd.read_csv(io.BytesIO(samples._PUMP_MODES_CSV))


def test_a_blank_mode_is_a_unit_still_running_as_in_the_fit():
    """The pump-modes sample has no status column: 22 pumps with a blank mode
    are still running. They were once counted as failures (a "(no mode
    given)" mode), so every pump read as failed."""
    from backend import competing_risks as cr

    df = _pump_modes()
    assert df["failure_mode"].isna().sum() == 22
    res = _run(df, time_column="hours", group_column="site", cause_column="failure_mode", unit="hours")
    g = {s["group"]: s for s in res["groups"]}
    assert (g["A"]["units"], g["A"]["failures"], g["A"]["censored"]) == (36, 20, 16)
    assert (g["B"]["units"], g["B"]["failures"], g["B"]["censored"]) == (36, 30, 6)
    assert g["A"]["median"] == pytest.approx(4850.0)
    assert g["A"]["rmst"] == pytest.approx(4953.9, abs=0.1)
    assert g["B"]["rmst"] == pytest.approx(2991.9, abs=0.1)
    assert res["logrank"]["statistic"] == pytest.approx(15.521, abs=1e-3)
    assert res["rmst_differences"][0]["difference"] == pytest.approx(-1962.0, abs=0.1)
    modes = [r["mode"] for r in res["competing_risks"]["results"]]
    assert modes == ["bearing wear", "seal leak", "impeller damage"]

    # The same numbers as the competing-risks fit's own statuses and Gray's test.
    prep = cr.prepare(df, {"x": "hours", "e": "failure_mode", "g": "site"})
    fit_gray = {r["cause"]: r for r in cr._gray(prep, res["tau"], "site", " hours")["results"]}
    for r in res["competing_risks"]["results"]:
        assert r["statistic"] == pytest.approx(fit_gray[r["mode"]]["statistic"])
    km_b = sp.KaplanMeier.fit(prep["x"][prep["group"] == "B"], c=prep["c"][prep["group"] == "B"])
    assert g["B"]["rmst"] == pytest.approx(float(km_b.rmst(tau=res["tau"])["rmst"]))


def test_explicit_blank_modes_with_and_without_a_status_column():
    # Blank, empty and whitespace-only cells are all "no mode".
    df = pd.DataFrame({"t": [5, 7, 9, 11, 4, 6, 8, 12, 13, 14],
                       "site": ["A"] * 5 + ["B"] * 5,
                       "mode": ["seal", None, "bearing", "", "seal", "bearing", "  ", "seal", None, "bearing"]})
    res = _run(df, time_column="t", group_column="site", cause_column="mode")
    g = {s["group"]: s for s in res["groups"]}
    assert (g["A"]["failures"], g["A"]["censored"]) == (3, 2)
    assert (g["B"]["failures"], g["B"]["censored"]) == (3, 2)
    ref = sp.logrank(df["t"].to_numpy(float), df["site"].to_numpy(),
                     c=np.array([0, 1, 0, 1, 0, 0, 1, 0, 1, 0]))
    assert res["logrank"]["statistic"] == pytest.approx(ref.statistic)
    assert {r["mode"] for r in res["competing_risks"]["results"]} == {"seal", "bearing"}

    # With a status column: a running unit's mode is ignored, and a failure
    # with no mode is refused, as the fit refuses it.
    ok = df.assign(mode=["seal", "seal", "bearing", "", "seal", "bearing", "", "seal", "", "bearing"],
                   c=[0, 1, 0, 1, 0, 0, 1, 0, 1, 0])
    res = _run(ok, time_column="t", group_column="site", censor_column="c", cause_column="mode")
    assert {s["group"]: s["failures"] for s in res["groups"]} == {"A": 3, "B": 3}
    with pytest.raises(CompareGroupsError, match="1 row failed with no failure mode in “mode”"):
        _run(ok.assign(c=0 * ok["c"]).iloc[:4], time_column="t", group_column="site", censor_column="c",
             cause_column="mode")


def test_mcp_inline_blank_causes_are_still_running(mcp_env):
    from backend.tests.test_mcp import _call, _err, _ok

    tok = mcp_env.token["user-a"]
    data = [5, 7, 9, 11, 4, 6, 8, 12]
    group = ["A"] * 4 + ["B"] * 4
    cause = ["seal", None, "bearing", None, "seal", "bearing", None, "seal"]
    out = _ok(_call(tok, "analyse", {"action": "compare_groups", "data": data, "group": group,
                                                "cause": cause}))
    assert {g["group"]: g["censored"] for g in out["groups"]} == {"A": 2, "B": 1}
    msg = _err(_call(tok, "analyse", {"action": "compare_groups", "data": data, "group": group,
                                                 "cause": cause, "censored": [0] * 8}))
    assert "no failure mode in `cause`" in msg


# ---- refusals, in words ---------------------------------------------------------------------

@pytest.mark.parametrize("df, kw, expect", [
    (_aml(), {"group_column": "nope"}, "Column 'nope'"),
    (_aml(), {"group_column": "weeks"}, "other than the time column"),
    (_aml(arm="X"), {}, "only one group"),
    (pd.DataFrame({"weeks": range(1, 31), "arm": range(30)}), {}, "at most 12"),
    (_aml(censored=[-1] + AML_C[1:]), {"censor_column": "censored"}, "right-censored data only"),
])
def test_bad_inputs_are_refused_in_words(df, kw, expect):
    with pytest.raises(CompareGroupsError, match=expect):
        _run(df, **{"time_column": "weeks", "group_column": "arm", **kw})


def test_unknown_group_tau_past_the_data_and_dropped_rows():
    with pytest.raises(CompareGroupsError, match="No rows in group"):
        _run(_aml(), time_column="weeks", group_column="arm", groups=["Maintained", "Other"])
    res = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", tau=100)
    assert res["tau"] == 45.0  # capped at the shorter group's last time (#211)
    assert res["tau_source"] == "capped" and res["tau_group"] == "Nonmaintained"
    assert any("capped" in n and "extrapolated" in n for n in res["notes"])
    df = _aml()
    df.loc[0, "arm"] = None
    df.loc[1, "weeks"] = None
    res = _run(df, time_column="weeks", group_column="arm", censor_column="censored")
    assert res["rows_dropped"] == 2 and res["rows_used"] == 21
    assert any("2 rows" in n for n in res["notes"])


# ---- #211: edge cases ------------------------------------------------------------------

def _inline(x, c, g):
    return pd.DataFrame({"x": x, "c": c, "g": g})


def test_tau_past_the_data_is_capped_and_bounds_stay_in_range():
    """Two groups of 8, A's last time 1,300 (censored): τ = 100,000 used to
    give an extrapolated verdict and a negative RMST bound."""
    x = [200, 450, 600, 800, 950, 1100, 1250, 1300, 150, 300, 500, 700, 900, 1500, 1800, 2400]
    c = [0, 0, 0, 0, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 1, 0]
    g = ["A"] * 8 + ["B"] * 8
    default = _run(_inline(x, c, g), time_column="x", group_column="g", censor_column="c", unit="hours")
    far = _run(_inline(x, c, g), time_column="x", group_column="g", censor_column="c", unit="hours", tau=100_000)
    assert far["tau"] == default["tau"] == 1300.0
    assert far["verdict"]["text"] == default["verdict"]["text"]
    for s in far["groups"]:
        assert 0.0 <= s["rmst_lower"] <= s["rmst"] <= s["rmst_upper"] <= far["tau"]


def test_rmst_bounds_are_clipped_to_the_window():
    # Few units, wide intervals: the normal bounds would leave [0, tau].
    res = _run(_inline([5, 900, 1000, 10, 20, 1000], [0, 0, 0, 0, 0, 1], ["A"] * 3 + ["B"] * 3),
               time_column="x", group_column="g", censor_column="c")
    for s in res["groups"]:
        assert 0.0 <= s["rmst_lower"] and s["rmst_upper"] <= res["tau"]


def test_summary_gives_the_rmst_difference_and_logrank_p_without_a_verdict():
    """Log-rank not significant, but the RMST CI excludes 0: the line gives
    both numbers and judges neither."""
    res = _run(_inline([303, 363, 374, 57, 137, 573], [0] * 6, ["A"] * 3 + ["B"] * 3),
               time_column="x", group_column="g", censor_column="c", unit="hours")
    d = res["rmst_differences"][0]
    assert res["logrank"]["p_value"] > 0.05 and (d["lower"] > 0 or d["upper"] < 0)
    text = res["verdict"]["text"]
    assert "could be chance" not in text and "Restricted mean life over the first" in text and "90% CI" in text
    assert res["verdict"]["significant"] is False and res["verdict"]["better"] is None
    res = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", unit="weeks")
    d = res["rmst_differences"][0]
    assert d["lower"] < 0 < d["upper"] and "could be chance" not in res["verdict"]["text"]


def test_groups_with_no_common_window_cant_be_compared():
    res = _run(_inline([100, 200, 300, 400], [1, 1, 0, 0], ["A", "A", "B", "B"]),
               time_column="x", group_column="g", censor_column="c")
    assert res["logrank"]["dof"] == 0 and res["comparable"] is False
    assert "no common window" in res["verdict"]["text"]
    assert "No clear difference" not in res["verdict"]["text"]
    assert res["verdict"]["significant"] is False and res["verdict"]["better"] is None
    assert any("0 degrees of freedom" in n for n in res["notes"])
    assert _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored")["comparable"] is True


def test_no_unit_reads_time_units():
    res = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored")
    assert "time units" in res["verdict"]["text"]


def test_inline_censor_errors_name_the_argument(mcp_env):
    from backend.tests.test_mcp import _call, _err

    msg = _err(_call(mcp_env.token["user-a"], "analyse", {"action": "compare_groups",
        "data": [1, 2, 3, 4], "group": ["A", "A", "B", "B"], "censored": [0, -1, 0, 1]}))
    assert "`censored` must hold 0 (failed) or 1" in msg and "'c'" not in msg
    msg = _err(_call(mcp_env.token["user-a"], "analyse", {"action": "compare_groups",
        "data": [1, 2, 3, 4], "group": ["A", "A", "B", "B"], "counts": [1, 0, 1, 1]}))
    assert "`counts` must hold a positive number" in msg


def test_lean_drops_curves():
    res = _run(_aml(), time_column="weeks", group_column="arm")
    assert "curve" not in cg.lean(res)["groups"][0] and "curve" in cg.lean(res, True)["groups"][0]


# ---- the dataset endpoint -------------------------------------------------------------------

USERS = {
    "user-a": {"uid": "user-a", "email": "a@x.com", "name": "A", "email_verified": True},
    "user-b": {"uid": "user-b", "email": "b@x.com", "name": "B", "email_verified": True},
}


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import config, db
    from backend.auth import get_current_user
    from backend.main import app

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", True)  # free to every plan
    test_db = mongomock.MongoClient()["reliafy_compare_groups_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    tc = TestClient(app)
    tc.act_as = lambda uid: app.dependency_overrides.__setitem__(get_current_user, lambda: USERS[uid])
    try:
        yield tc
    finally:
        app.dependency_overrides.clear()


def test_endpoint_compares_a_saved_dataset_for_its_readers_only(client):
    client.act_as("user-a")
    csv = _aml().to_csv(index=False)
    ds = client.post("/api/datasets/paste", json={"name": "AML", "content": csv}).json()
    url = f"/api/datasets/{ds['id']}/compare-groups"
    body = {"time_column": "weeks", "group_column": "arm", "censor_column": "censored", "unit": "weeks"}
    r = client.post(url, json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["logrank"]["statistic"] == pytest.approx(3.396, abs=1e-3)
    assert out["verdict"]["text"].startswith("Log-rank p = ")

    bad = client.post(url, json={**body, "group_column": "nope"})
    assert bad.status_code == 422 and "Column 'nope'" in bad.json()["detail"]

    client.act_as("user-b")
    assert client.post(url, json=body).status_code == 404


# ---- the MCP tool ---------------------------------------------------------------------------

@pytest.fixture()
def mcp_env(monkeypatch):
    from backend import config, db
    from backend.services import tokens

    monkeypatch.setattr(config, "AUTH_DISABLED", False)
    monkeypatch.setattr(config, "BILLING_ENABLED", False)
    monkeypatch.setattr(config, "ADMIN_EMAILS", set())
    test_db = mongomock.MongoClient()["reliafy_mcp_compare_test"]
    monkeypatch.setattr(db, "_db", test_db)
    monkeypatch.setattr(db, "_simulated", True)
    for uid in ("user-a", "user-b"):
        test_db.users.insert_one({"_id": uid, "email": f"{uid}@example.org", "name": uid})

    class Env:
        db = test_db
        token = {uid: tokens.create_token(test_db, uid, "mcp")["token"] for uid in ("user-a", "user-b")}

    return Env


def test_mcp_compare_groups_inline_and_from_a_dataset(mcp_env):
    from backend.tests.test_mcp import _call, _err, _ok

    tok = mcp_env.token["user-a"]
    out = _ok(_call(tok, "analyse", {"action": "compare_groups", "data": AML_X, "group": AML_G,
                                                "censored": AML_C, "unit": "weeks"}))
    assert out["verdict"].startswith("Log-rank p = ") and out["significant"] is False
    assert out["logrank"]["statistic"] == pytest.approx(3.396, abs=1e-3)
    assert "curve" not in out["groups"][0] and "curves_omitted" in out and "url" not in out

    flipped = [1 - c for c in AML_C]
    inv = _ok(_call(tok, "analyse", {"action": "compare_groups", "data": AML_X, "group": AML_G,
                                                "censored": flipped, "c_invert": True}))
    assert inv["logrank"]["statistic"] == pytest.approx(out["logrank"]["statistic"])

    ds = _ok(_call(tok, "change", {"action": "dataset_upload", "name": "AML", "csv": _aml().to_csv(index=False)}))
    msg = _err(_call(tok, "analyse", {"action": "compare_groups", "dataset_id": ds["id"],
                                                 "time_column": "weeks"}))
    assert "group_column" in msg and "arm" in msg
    out = _ok(_call(tok, "analyse", {"action": "compare_groups", "dataset_id": ds["id"],
                                                "time_column": "weeks", "group_column": "arm",
                                            "censor_column": "censored", "include_curves": True}))
    assert out["url"].endswith(f"/data/{ds['id']}?compare=arm")
    assert out["groups"][0]["curve"]["x"][0] == 0

    assert "with dataset_id" in _err(_call(tok, "analyse", {"action": "compare_groups", "data": AML_X,
                                                                       "group": AML_G,
                                                                   "time_column": "weeks"}))
    assert "Give `group`" in _err(_call(tok, "analyse", {"action": "compare_groups", "data": AML_X}))
    assert "one group" in _err(_call(tok, "analyse", {"action": "compare_groups", "data": AML_X,
                                                                 "group": ["A"] * len(AML_X)}))
    # Another user's dataset isn't there.
    assert "Dataset not found" in _err(_call(mcp_env.token["user-b"], "analyse", {"action": "compare_groups",
        "dataset_id": ds["id"], "time_column": "weeks", "group_column": "arm"}))


def test_compare_groups_is_not_pro_only():
    from backend import mcp_server

    assert "compare_groups" not in mcp_server.PRO_ONLY_TOOLS


def test_fraction_failed_by_the_window_and_its_difference():
    """The fraction failed by the end of the window per group (Kaplan–Meier)
    and the difference from the reference with a 90% two-sided Greenwood interval.
    By hand on AML at 20 weeks: Maintained S = 10/11 · 9/10 · 7/8, Nonmaintained
    S = 10/12 · 8/10 · 7/8."""
    out = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", tau=20.0)
    by = {g["group"]: g for g in out["groups"]}
    s_m, s_n = 10 / 11 * 9 / 10 * 7 / 8, 10 / 12 * 8 / 10 * 7 / 8
    assert by["Maintained"]["failed_by_tau"] == pytest.approx(1 - s_m, abs=1e-12)
    assert by["Nonmaintained"]["failed_by_tau"] == pytest.approx(1 - s_n, abs=1e-12)
    for g in by.values():
        assert g["failed_by_tau"] < g["failed_by_tau_upper"] <= 1.0
    var_m = s_m ** 2 * (1 / (11 * 10) + 1 / (10 * 9) + 1 / (8 * 7))
    var_n = s_n ** 2 * (2 / (12 * 10) + 2 / (10 * 8) + 1 / (8 * 7))
    (d,) = out["failed_by_tau_differences"]
    assert (d["group"], d["reference"]) == ("Nonmaintained", "Maintained")
    diff, half = s_m - s_n, 1.6448536269514722 * np.sqrt(var_m + var_n)
    assert d["difference"] == pytest.approx(diff, abs=1e-12)
    assert d["lower"] == pytest.approx(diff - half, abs=1e-12)
    assert d["upper"] == pytest.approx(diff + half, abs=1e-12)


def test_none_or_all_failed_by_the_window_has_exact_bounds_not_a_point():
    """Three of three failed against none of 16: Greenwood's variance is 0 for both, but neither is certain. By hand
    (Clopper-Pearson): none of 16 is up to 1 - 0.1^(1/16) = 13.4% (90% one-sided); three of three is at least
    0.05^(1/3) = 36.8% and none of 16 at most 1 - 0.05^(1/16) = 17.1% (90% two-sided)."""
    rows = [{"hours": h, "off": 0, "clean": "new"} for h in (1940.0, 2180.0, 2610.0)]
    rows += [{"hours": 4000.0 + 100 * k, "off": 0, "clean": "old"} for k in range(12)]
    rows += [{"hours": 5000.0, "off": 1, "clean": "old"}] * 4 + [{"hours": 900.0, "off": 1, "clean": "old"}] * 2
    out = _run(pd.DataFrame(rows), time_column="hours", group_column="clean", censor_column="off", reference="old", tau=2610.0)
    by = {g["group"]: g for g in out["groups"]}
    assert (by["old"]["failed_by_tau"], by["new"]["failed_by_tau"]) == (0.0, pytest.approx(1.0))
    assert by["old"]["failed_by_tau_exact"] and by["new"]["failed_by_tau_exact"]
    # The two stopped at 900 h say nothing about 2,610 h: 16 units, not 18.
    assert by["old"]["failed_by_tau_upper"] == pytest.approx(1 - 0.1 ** (1 / 16)) == pytest.approx(0.134, abs=5e-4)
    assert by["new"]["failed_by_tau_upper"] == 1.0
    (d,) = out["failed_by_tau_differences"]
    low = 1 - np.hypot(1 - 0.05 ** (1 / 3), 1 - 0.05 ** (1 / 16))
    assert (d["difference"], d["upper"]) == (pytest.approx(1.0), 1.0)
    assert d["lower"] == pytest.approx(low) == pytest.approx(0.345, abs=1e-3)
    # The average life within the window: every one lasted it, but fewer than all might have.
    old = by["old"]
    assert (old["rmst"], old["rmst_upper"]) == (pytest.approx(2610.0), pytest.approx(2610.0))
    assert old["rmst_lower"] == pytest.approx(2610 * 0.05 ** (1 / 16))
    (life,) = out["rmst_differences"]
    assert life["lower"] < life["difference"] < life["upper"] and life["p_value"] is None
    assert life["upper"] > by["new"]["rmst_upper"] - old["rmst"]


def test_some_failed_keeps_greenwoods_bounds():
    out = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored", tau=20.0)
    assert not any(g["failed_by_tau_exact"] for g in out["groups"])


# ---- ANA-NRP-31: order, pairwise tests with Holm's adjustment, trend ----------------------------

def _seals():
    """Three duties in the data's own order Low, Medium, High (text): failures come sooner at higher duty."""
    rng = np.random.default_rng(31)
    rows = []
    for duty, scale in (("Low duty", 9000.0), ("Medium duty", 6500.0), ("High duty", 3500.0)):
        t = scale * rng.weibull(1.8, 40)
        cens = (t > 8500).astype(int)
        rows += [{"hours": min(v, 8500.0), "still_running": k, "duty": duty} for v, k in zip(t, cens)]
    return pd.DataFrame(rows)


def test_text_groups_keep_the_data_s_order_and_numbers_sort_numerically():
    res = _run(_seals(), time_column="hours", group_column="duty", censor_column="still_running")
    assert [g["group"] for g in res["groups"]] == ["Low duty", "Medium duty", "High duty"]
    assert cg._natural_order(["10", "2", "33", "2"]) == ["2", "10", "33"]
    assert cg._natural_order(["b", "10", "a"]) == ["b", "10", "a"]


def test_each_pair_s_log_rank_with_holm_s_adjustment():
    df = _seals()
    res = _run(df, time_column="hours", group_column="duty", censor_column="still_running")
    assert res["differences_adjusted"] is False
    pw = res["pairwise"]
    assert pw["method"] == "Holm" and pw["count"] == 3
    raw = []
    for pair in pw["pairs"]:
        m = df["duty"].isin([pair["a"], pair["b"]]).to_numpy()
        r = sp.logrank(df["hours"].to_numpy()[m], df["duty"].to_numpy()[m], c=df["still_running"].to_numpy()[m])
        assert pair["statistic"] == pytest.approx(r.statistic, rel=1e-12)
        raw.append(pair["p_value"])
    # Holm by hand: sorted p's times 3, 2, 1, kept non-decreasing, capped at 1.
    p = sorted(raw)
    holm = [min(1, 3 * p[0])]
    holm.append(max(holm[0], min(1, 2 * p[1])))
    holm.append(max(holm[1], min(1, p[2])))
    assert sorted(x["p_adjusted"] for x in pw["pairs"]) == pytest.approx(holm, rel=1e-12)
    # Two groups: no pairwise table (the k-sample test is the pair's own), and no trend for text groups.
    two = _run(_aml(), time_column="weeks", group_column="arm", censor_column="censored")
    assert two["pairwise"] is None and two["trend"] is None and res["trend"] is None


def test_a_pair_whose_failure_rates_swap_says_at_what_age():
    # A fails early (falling rate), B wears out: near the same count of failures overall, so the log-rank test
    # sees little; the Weibulls' failure rates are equal at the age worked out by hand.
    rng = np.random.default_rng(3)
    early, wear = 1000 * rng.weibull(0.8, 3000), 1000 * rng.weibull(2.0, 3000)
    x = np.concatenate([early, wear])
    df = pd.DataFrame({"t": np.minimum(x, 1000), "s": (x > 1000).astype(int), "g": ["A"] * 3000 + ["B"] * 3000})
    out = cg.compare_groups(cg.prepare(df, time_column="t", group_column="g", censor_column="s"), unit="hours")
    [swap] = out["swaps"]
    assert (swap["a"], swap["b"], swap["faster_before"], swap["faster_after"]) == ("A", "B", "A", "B")
    same_rate = 1000 * (0.8 / 2.0) ** (1 / 1.2)  # 0.8 (t/1000)^-0.2 = 2 (t/1000)
    assert swap["at"] == pytest.approx(same_rate, rel=0.12)
    # One group simply worse, and two groups alike: nothing swaps.
    worse = np.concatenate([600 * rng.weibull(2.0, 500), 1000 * rng.weibull(2.0, 500)])
    alike = 1000 * rng.weibull(2.0, 1000)
    for lives in (worse, alike):
        d = pd.DataFrame({"t": lives, "g": ["A"] * 500 + ["B"] * 500})
        assert cg.compare_groups(cg.prepare(d, time_column="t", group_column="g"), unit="hours")["swaps"] == []


def test_the_swap_is_the_log_ranks_own_sum_with_late_entry():
    # U(t) worked out unit by unit against _swaps' quick count, on units first watched part-way.
    rng = np.random.default_rng(8)
    life = np.concatenate([100 * rng.weibull(0.7, 400), 100 * rng.weibull(2.5, 400)])
    tl = np.where(np.arange(800) % 2 == 0, 0.0, 20.0)
    keep = life > tl
    x, tl, lab, n = life[keep], tl[keep], np.repeat(["A", "B"], 400)[keep], np.ones(int(keep.sum()))
    c = np.zeros(x.size, dtype=int)
    [swap] = cg._swaps(x, c, n, lab, ["A", "B"], tl)
    u, best, at = 0.0, 0.0, None  # A fails faster first, so it turns back at its highest
    for t in np.unique(x):
        risk = (x >= t) & (tl < t)
        if not ((lab == "A") & risk).any() or not ((lab == "B") & risk).any():
            continue
        died = x == t
        u += (died & (lab == "A")).sum() - died.sum() * (risk & (lab == "A")).sum() / risk.sum()
        if u > best + 1e-9:
            best, at = u, t
    assert swap["at"] == pytest.approx(at)


def test_the_trend_test_over_number_groups():
    from backend.services import samples

    # With two groups the trend test is the log-rank test itself (AML: chi2 3.4 on 1 dof, as survdiff).
    x, c = np.array(AML_X, float), np.array(AML_C)
    lab = np.array(AML_G, dtype=object)
    two = cg._trend_test(x, c, np.ones_like(x), lab, {"Maintained": 0.0, "Nonmaintained": 1.0})
    assert two["statistic"] == pytest.approx(sp.logrank(x, lab, c=c).statistic, rel=1e-10)
    # Any scores a + b·s give the same test.
    same = cg._trend_test(x, c, np.ones_like(x), lab, {"Maintained": 5.0, "Nonmaintained": 25.0})
    assert same["statistic"] == pytest.approx(two["statistic"], rel=1e-10)
    df = pd.read_csv(io.BytesIO(samples._INSULATING_FLUID_CSV))
    res = _run(df, time_column="minutes", group_column="kV", unit="minutes")
    t = res["trend"]
    assert t["dof"] == 1 and t["scores"] == "the group values" and t["p_value"] < 0.001


def test_each_group_carries_the_weibull_the_fit_page_gives_its_own_rows():
    from backend import fitting

    rng = np.random.default_rng(3)
    x = rng.weibull(1.5, 200) * 60
    df = pd.DataFrame({"months": np.minimum(x, 24), "still_in_service": (x > 24).astype(int),
                       "supplier": ["A"] * 100 + ["B"] * 98 + ["C"] * 2})
    df.loc[df.supplier == "C", "still_in_service"] = 1
    out = cg.compare_groups(cg.prepare(df, time_column="months", group_column="supplier", censor_column="still_in_service"),
                            unit="months")
    own = df[df.supplier == "B"]
    fit = fitting.fit("weibull", own, {"x": "months", "c": "still_in_service"}, unit="months")
    params = {p["name"]: p for p in fit["params"]}
    got = {g["group"]: g["weibull"] for g in out["groups"]}
    assert got["B"]["beta"] == pytest.approx(params["beta"]["value"], rel=1e-6)
    assert got["B"]["alpha_ci"] == pytest.approx(params["alpha"]["ci"], rel=1e-6)
    b10 = next(b for b in fit["life"]["b_lives"] if b["label"] == "B10")
    assert (got["B"]["b10"], got["B"]["b10_lower"]) == pytest.approx((b10["value"], b10["lower"]), rel=1e-6)
    assert got["C"] == {"reason": "needs at least 2 failures"}
    # The fraction failed by the end of the window, as that model's Calculator gives it, beside the curve's own.
    tau = out["tau"]
    at = fitting.confidence_bounds(fit["functions"]["model_id"], "ff", 0.1, "upper", at=[tau])["upper"][0]
    assert got["B"]["failed_by_tau"] == pytest.approx(
        1 - np.exp(-((tau / params["alpha"]["value"]) ** params["beta"]["value"])), rel=1e-6)
    assert got["B"]["failed_by_tau_upper"] == pytest.approx(at, rel=1e-6) and at > got["B"]["failed_by_tau"]


def test_still_in_service_is_read_as_running_not_as_every_row_failed():
    df = pd.DataFrame({"months_in_service": [3.0, 9.0, 24.0, 24.0, 5.0, 24.0], "still_in_service": [0, 0, 1, 1, 0, 1],
                       "supplier": list("AAABBB")})
    col, note, invert = cg.auto_status(df, time_column="months_in_service", group_column="supplier", censor_column=None,
                                       cause_column=None)
    assert (col, invert) == ("still_in_service", False) and "still running" in note
    back = df.rename(columns={"still_in_service": "Returned"})
    assert cg.auto_status(back, time_column="months_in_service", group_column="supplier", censor_column=None,
                          cause_column=None)[::2] == ("Returned", True)
    # Whole years, all 1 or 2, are a time.
    years = pd.DataFrame({"hours": [1.5, 2.5, 3.5, 4.5], "years_in_service": [1, 2, 1, 2], "site": list("AABB")})
    assert cg.auto_status(years, time_column="hours", group_column="site", censor_column=None, cause_column=None)[0] is None


def test_a_dataset_for_each_group_keeps_the_reading_and_is_made_once(client):
    client.act_as("user-a")
    csv = "supplier,months,still_in_service\n" + "".join(f"{'AB'[i % 2]},{i + 1},{i % 3 // 2}\n" for i in range(12))
    ds = client.post("/api/datasets/paste", json={
        "name": "Controllers", "content": csv, "reading": {"x": "months", "c": "still_in_service", "unit": "Months", "z": ["supplier"]}}).json()
    url = f"/api/datasets/{ds['id']}/by-group"
    out = client.post(url, json={"column": "supplier"}).json()
    assert [(d["name"], d["n_rows"]) for d in out["datasets"]] == [("Controllers – A", 6), ("Controllers – B", 6)]
    part = client.get(f"/api/datasets/{out['datasets'][0]['id']}").json()
    assert (part["reading"]["x"], part["reading"]["c"], part["reading"].get("z") or []) == ("months", "still_in_service", [])
    again = client.post(url, json={"column": "supplier"}).json()
    assert [d.get("reused") for d in again["datasets"]] == [True, True]
    assert client.post(url, json={"column": "nope"}).status_code == 422
    client.act_as("user-b")
    assert client.post(url, json={"column": "supplier"}).status_code == 404


# ---- units that entered late, and rows that stand for several units ------------------------

def _late(seed=7, size=240) -> pd.DataFrame:
    """Two makes whose units were already in service when the records began: true lives, an entry age
    each had survived to, and a last look."""
    rng = np.random.default_rng(seed)
    make = np.repeat(["A", "B"], size)
    life = np.where(make == "A", 100, 130) * rng.weibull(2.0, 2 * size)
    entry = rng.uniform(0, 80, 2 * size) * (rng.random(2 * size) < 0.8)
    seen = life > entry
    end = entry + rng.uniform(20, 80, 2 * size)
    x, failed = np.minimum(life, end), (life <= end).astype(int)
    df = pd.DataFrame({"make": make, "entry_age": entry.round(3), "exit_age": x.round(3), "failed": failed})[seen]
    return df.reset_index(drop=True)


def _by_hand(x, c, tl, lab, a, b):
    """The two-sample log-rank with late-entry risk sets, summed over the failure times."""
    o_e = v = 0.0
    for t in np.unique(x[c == 0]):
        risk, died = (x >= t) & (tl < t), (x == t) & (c == 0)
        r, d, ra = risk.sum(), died.sum(), (risk & (lab == a)).sum()
        if r > 1:
            o_e += (died & (lab == a)).sum() - d * ra / r
            v += d * (r - d) / (r - 1) * (ra / r) * (1 - ra / r)
    return o_e**2 / v


def test_units_that_entered_late_are_at_risk_only_from_then_on():
    df = _late()
    kw = dict(time_column="exit_age", group_column="make", censor_column="failed", c_invert=True)
    res = cg.compare_groups(cg.prepare(df, entry_column="entry_age", **kw), unit="days")
    x, c, tl = df["exit_age"].to_numpy(), 1 - df["failed"].to_numpy(), df["entry_age"].to_numpy()
    assert res["logrank"]["statistic"] == pytest.approx(_by_hand(x, c, tl, df["make"].to_numpy(), "A", "B"), rel=1e-9)
    # Each group's Weibull is the fit page's, late entry and all, near the lives drawn (shape 2, 100 and 130).
    a, b = res["groups"]
    fit = sp.Weibull.fit(x[df["make"] == "A"], c=c[df["make"] == "A"], tl=tl[df["make"] == "A"])
    assert a["weibull"]["beta"] == pytest.approx(fit.params[1], rel=1e-4)
    assert a["weibull"]["alpha"] == pytest.approx(100, rel=0.1) and b["weibull"]["alpha"] == pytest.approx(130, rel=0.12)
    # Read as new units, the ages nobody saw count as survived: the lives come out longer.
    new = cg.compare_groups(cg.prepare(df, **kw), unit="days")
    assert new["groups"][0]["weibull"]["beta"] > a["weibull"]["beta"] * 1.1
    assert res["read_as"]["entry_column"] == "entry_age" and res["read_as"]["entered_late"] == int((tl > 0).sum())
    # Failures over the time watched, with exact bounds.
    rows = df["make"] == "A"
    watched, r = float((x - tl)[rows].sum()), int(df["failed"][rows].sum())
    from scipy.stats import chi2
    assert a["rate"]["watched"] == pytest.approx(watched) and a["rate"]["value"] == pytest.approx(r / watched)
    assert a["rate"]["ci"] == pytest.approx([chi2.ppf(0.05, 2 * r) / 2 / watched, chi2.ppf(0.95, 2 * r + 2) / 2 / watched])


def test_late_entry_in_pairs_the_trend_and_the_notes():
    df = _late()
    df["level"] = np.where(df["make"] == "A", 2, 1)
    df.loc[df.index[::3], "level"] = 3
    df.loc[df["level"] == 3, "entry_age"] = np.minimum(df["entry_age"], df["exit_age"] - 1).clip(lower=2.0)
    df = df[df["exit_age"] > df["entry_age"]]
    res = cg.compare_groups(cg.prepare(df, time_column="exit_age", group_column="level", censor_column="failed",
                                       c_invert=True, entry_column="entry_age"), unit="days")
    x, c, tl, lab = df["exit_age"].to_numpy(), 1 - df["failed"].to_numpy(), df["entry_age"].to_numpy(), df["level"].to_numpy()
    pair = next(p for p in res["pairwise"]["pairs"] if (p["a"], p["b"]) == ("1", "2"))
    two = lab != 3
    assert pair["statistic"] == pytest.approx(_by_hand(x[two], c[two], tl[two], lab[two], 1, 2), rel=1e-9)
    # With two groups the trend test is the log-rank test, late entry included.
    trend = cg._trend_test(x[two], c[two], np.ones(two.sum()), lab[two].astype(str), {"1": 1.0, "2": 2.0}, tl[two])
    assert trend["statistic"] == pytest.approx(pair["statistic"], rel=1e-9)
    assert any("Nobody in group '3' was watched before 2 days" in n for n in res["notes"])


def test_an_entry_age_that_cant_be_is_named_by_its_row():
    kw = dict(time_column="t", group_column="g", entry_column="from")
    df = pd.DataFrame({"t": [5, 6, 7, 8], "g": ["a", "a", "b", "b"], "from": [0, 6, None, 9]})
    with pytest.raises(CompareGroupsError, match=r"2 rows have an age first watched \(Entry age column 'from'\) .* rows 2, 4"):
        cg.prepare(df, **kw)
    with pytest.raises(CompareGroupsError, match="found: soon"):
        cg.prepare(df.assign(**{"from": [0, "soon", None, 1]}), **kw)
    # Blank is watched from new; a mode column's Gray's test says why it isn't given.
    df = pd.DataFrame({"t": [5, 6, 7, 8], "g": ["a", "a", "b", "b"], "from": [0, 1, None, 2], "mode": ["w", "s", "w", None]})
    gray = cg.compare_groups(cg.prepare(df, cause_column="mode", **kw))["competing_risks"]
    assert gray["available"] is False and "watched from new" in gray["reason"]


def test_the_dataset_s_own_entry_and_count_columns_are_used_unless_turned_off(client):
    df = _late()
    client.act_as("user-a")
    did = client.post("/api/datasets/paste", json={"name": "Drives", "content": df.assign(count=2).to_csv(index=False)}).json()["id"]
    body = {"time_column": "exit_age", "group_column": "make", "censor_column": "failed", "c_invert": True, "unit": "days"}
    res = client.post(f"/api/datasets/{did}/compare-groups", json=body).json()
    assert res["read_as"]["entry_column"] == "entry_age" and res["read_as"]["count_column"] == "count"
    assert res["groups"][0]["units"] == 2 * int((df["make"] == "A").sum())
    off = client.post(f"/api/datasets/{did}/compare-groups", json={**body, "entry_column": "", "count_column": ""}).json()
    assert off["read_as"]["entry_column"] is None and off["read_as"]["count_column"] is None
    assert off["groups"][0]["units"] == int((df["make"] == "A").sum())
    # Counting every unit from new halves a rate, so the answer says how many units entered late; nothing is said
    # when the entry ages are used, or for data with none.
    assert res["read_as"].get("entry_set_aside") is None
    assert off["read_as"]["entry_set_aside"] == {"column": "entry_age", "entered_late": 2 * int((df["entry_age"] > 0).sum())}
    plain = client.post("/api/datasets/paste", json={"name": "New", "content": df.drop(columns="entry_age").to_csv(index=False)}).json()["id"]
    assert client.post(f"/api/datasets/{plain}/compare-groups", json={**body, "entry_column": ""}).json()["read_as"].get("entry_set_aside") is None


def test_the_profile_gives_a_status_s_units_by_the_count_column(client):
    """The settings' "Read as" counts units, as the answer does, not the file's rows."""
    client.act_as("user-a")
    did = client.post("/api/datasets/paste", json={"name": "Grouped", "content":
                      "age,failed,units,make\n100,1,3,A\n200,0,40,A\n150,1,2,B\n220,0,55,B\n"}).json()["id"]
    profile = client.get(f"/api/datasets/{did}").json()["profile"]
    assert profile["values"]["failed"] == {"0": 2, "1": 2}
    assert profile["value_totals"]["failed"]["units"] == {"0": 95, "1": 5}


def test_a_reading_s_columns_are_used_only_with_its_own_time():
    r = {"x": "exit", "tl": "entry", "n": "qty"}
    ask = lambda reading, **k: cg.read_as_the_data_is(reading, **{"time_column": "exit", "group_column": "make",  # noqa: E731
                                                                  "count_column": None, "entry_column": None, **k})
    assert ask(r) == ("qty", "entry")
    assert ask(r, time_column="cycles") == (None, None)  # another clock: its entry age isn't known
    assert ask(r, group_column="entry") == ("qty", None)
    assert ask(r, entry_column="", count_column="") == (None, None)
    assert ask(r, entry_column="other") == ("qty", "other")
    # Start and stop rows: each stretch counts from its start.
    assert ask({"i": "pump", "xl": "start", "xr": "stop"}, time_column="stop") == (None, "start")
    assert ask(None) == (None, None)


def test_mcp_compare_groups_takes_entry_ages(mcp_env):
    from backend.tests.test_mcp import _call, _ok

    tok, df = mcp_env.token["user-a"], _late()
    want = cg.compare_groups(cg.prepare(df, time_column="exit_age", group_column="make", censor_column="failed", c_invert=True,
                                        entry_column="entry_age"))["logrank"]["statistic"]
    out = _ok(_call(tok, "analyse", {"action": "compare_groups", "data": df["exit_age"].tolist(), "group": df["make"].tolist(),
                                     "censored": (1 - df["failed"]).tolist(), "trunc_left": df["entry_age"].tolist()}))
    assert out["logrank"]["statistic"] == pytest.approx(want, rel=1e-6)


def test_a_status_word_s_meaning_comes_from_the_dataset_s_own_reading():
    """“changed at shutdown” was said to mean still running as the data came in: a comparison doesn't ask again."""
    df = pd.DataFrame({"hours": [100.0, 200.0, 300.0, 400.0, 150.0, 250.0], "clean": ["old", "old", "old", "new", "new", "new"],
                       "ended": ["failed", "changed at shutdown", "failed", "failed", "still running", "failed"]})
    ask = dict(time_column="hours", group_column="clean")
    with pytest.raises(cg.CompareGroupsError, match="changed at shutdown"):
        cg.from_dataset(df, None, **ask, censor_column="ended")
    said = {"x": "hours", "c": "ended", "c_map": {"failed": 0, "still running": 1, "changed at shutdown": 1}}
    for more in ({}, {"censor_column": "ended"}):
        assert cg.from_dataset(df, said, **ask, **more)["c"].tolist() == [0, 1, 0, 0, 1, 0]
    # A 0/1 column the reading says is 1 = failed, not named by the caller either.
    flags = df.assign(ended=[1, 0, 1, 1, 0, 1])
    assert cg.from_dataset(flags, {"x": "hours", "c": "ended", "c_invert": True}, **ask)["c"].tolist() == [0, 1, 0, 0, 1, 0]
    # What the caller says still wins.
    mine = {"failed": 0, "still running": 1, "changed at shutdown": 0}
    assert cg.from_dataset(df, said, **ask, censor_column="ended", c_map=mine)["c"].tolist() == [0, 0, 0, 0, 1, 0]
