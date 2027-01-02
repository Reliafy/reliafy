"""Compare groups when failures are found at inspections (backend/services/compare_windows.py)."""
import numpy as np
import pandas as pd
import pytest

from backend.services import compare_groups as cg
from backend.tests.test_compare_groups import client, mcp_env  # noqa: F401 - fixtures

INF = None  # a blank: never found failed


def _run(df, reading=None, **k):
    unit, tau = k.pop("unit", None), k.pop("tau", None)
    data = cg.from_dataset(df, reading, **k)
    return cg.compare_groups(data, unit=unit, tau=tau, group_column=k["group_column"])


def _boxes(n=60, seed=5):
    """Axle boxes looked at every 100 km up to 1,000: the inland ones last longer, so more of them never crack."""
    rng = np.random.default_rng(seed)
    rows = []
    for route, scale in (("coastal", 500.0), ("inland", 900.0)):
        for t in scale * rng.weibull(2.5, n):
            lo = min(np.floor(t / 100) * 100, 1000.0)
            rows.append({"last_clear": lo, "found": lo + 100 if t < 1000 else INF, "route": route})
    return pd.DataFrame(rows)


READ = {"xl": "last_clear", "xr": "found"}
ASK = dict(time_column="last_clear", group_column="route")


def test_the_published_example_gives_its_statistic():
    """The first ten of each group of Finkelstein and Wolfe's (1985) breast cosmesis data: chi-squared 0.675 and
    p 0.4115 with Sun's log-rank scores, 0.002 and 0.968 with the Wilcoxon's."""
    xl = [45, 6, 0, 46, 46, 7, 17, 7, 37, 0, 8, 0, 24, 17, 17, 24, 16, 13, 11, 16]
    xr = [INF, 10, 7, INF, INF, 16, INF, 14, 44, 8, 12, 22, 31, 27, 23, 30, 24, INF, 13, 20]
    df = pd.DataFrame({"from": xl, "to": xr, "arm": ["radiotherapy"] * 10 + ["with chemotherapy"] * 10})
    out = _run(df, time_column="from", time_right_column="to", group_column="arm", unit="months")
    by = {t["id"]: t for t in out["tests"]}
    assert (by["log-rank"]["statistic"], by["log-rank"]["p_value"]) == (pytest.approx(0.675, abs=5e-4), pytest.approx(0.4115, abs=5e-5))
    assert (by["wilcoxon"]["statistic"], by["wilcoxon"]["p_value"]) == (pytest.approx(0.002, abs=5e-4), pytest.approx(0.968, abs=5e-4))
    assert out["read_as"]["running"] == 5 and out["read_as"]["failed"] == 15


def test_units_never_found_failed_count_as_running_and_none_is_dropped():
    df = _boxes()
    running = int(df["found"].isna().sum())
    assert running > 5
    out = _run(df, READ, **ASK, unit="km")
    assert out["windows"] == READ and out["rows_dropped"] == 0
    assert (out["read_as"]["failed"], out["read_as"]["running"]) == (120 - running, running)
    assert out["read_as"]["found_failed_column"] == "found"
    # Picking the found-failed column alone asks for the same thing.
    assert _run(df, READ, **{**ASK, "time_column": "found"}, unit="km")["logrank"] == out["logrank"]
    # Said to have no windows, a row with no age has nothing to compare: the answer counts what it left out.
    bare = _run(df, READ, **{**ASK, "time_column": "found"}, time_right_column="", all_failed=True)
    assert "windows" not in bare and bare["rows_dropped"] == running


def test_on_shared_inspections_the_curve_is_the_life_table():
    """Every unit looked at at the same ages and none lost between them: the share found failed by an inspection is
    the count over the units, and its variance the binomial's."""
    df = _boxes()
    out = _run(df, READ, **ASK, tau=600, unit="km")
    shares = {}
    for g in out["groups"]:
        part = df[df["route"] == g["group"]]
        shares[g["group"]] = f = float((part["found"] <= 600).mean())
        assert g["failed_by_tau"] == pytest.approx(f, abs=1e-6)
        assert f < g["failed_by_tau_upper"] < 1
        assert g["rmst"] is None and g["rate"]["value"] is None
        early, late = g["median_from"], g["median"]
        assert late == early + 100 and float((part["found"] <= late).mean()) >= 0.5 > float((part["found"] <= early).mean())
    (d,) = out["failed_by_tau_differences"]
    a, b = shares["inland"], shares["coastal"]
    half = 1.6448536269514722 * np.sqrt(a * (1 - a) / 60 + b * (1 - b) / 60)
    assert (d["difference"], d["upper"] - d["lower"]) == (pytest.approx(a - b, abs=1e-6), pytest.approx(2 * half, rel=1e-4))
    assert out["verdict"]["better"] == "inland" and out["logrank"]["p_value"] < 0.01


def test_no_range_where_a_window_runs_past_the_end():
    out = _run(_boxes(), READ, **ASK, tau=650)
    assert all(g["failed_by_tau_upper"] is None for g in out["groups"])
    assert out["failed_by_tau_differences"][0]["lower"] is None
    assert any("runs past the end" in n for n in out["notes"])


def test_none_or_all_found_failed_by_the_end_has_exact_bounds():
    """Nine all clear at 300 km against four all found cracked by then: neither share is a certainty."""
    rows = [{"last_clear": 300.0, "found": 400.0, "route": "inland"}] * 5 + [{"last_clear": 300.0, "found": INF, "route": "inland"}] * 4
    rows += [{"last_clear": lo, "found": lo + 100, "route": "coastal"} for lo in (0.0, 100.0, 100.0, 200.0)]
    out = _run(pd.DataFrame(rows), READ, **ASK, unit="km", tau=300.0)
    by = {g["group"]: g for g in out["groups"]}
    assert by["inland"]["failed_by_tau"] == 0 and by["coastal"]["failed_by_tau"] == pytest.approx(1.0)
    assert by["inland"]["failed_by_tau_upper"] == pytest.approx(1 - 0.1 ** (1 / 9))
    (d,) = out["failed_by_tau_differences"]
    coastal, inland = 0.05 ** (1 / 4), 1 - 0.05 ** (1 / 9)
    ends = sorted([abs(d["lower"]), abs(d["upper"])])
    assert ends == [pytest.approx(1 - np.hypot(1 - coastal, inland)), 1.0]


def test_each_group_s_weibull_is_the_fit_page_s():
    from backend import fitting

    df = _boxes()
    out = _run(df, READ, **ASK, unit="km")
    for g in out["groups"]:
        fit = fitting.fit("weibull", df[df["route"] == g["group"]].reset_index(drop=True), READ, unit="km")
        params = {p["name"]: p["value"] for p in fit["params"]}
        assert (g["weibull"]["beta"], g["weibull"]["alpha"]) == (pytest.approx(params["beta"], rel=1e-3), pytest.approx(params["alpha"], rel=1e-3))


def test_three_groups_are_tested_in_pairs_with_holm_s_adjustment():
    df = pd.concat([_boxes(), _boxes(seed=9).assign(route=lambda d: d["route"].map({"coastal": "mixed", "inland": None}))])
    out = _run(df.reset_index(drop=True), READ, **ASK)
    assert out["pairwise"]["count"] == 3 and out["swaps"] == [] and out["trend"] is None
    assert out["rows_dropped"] == 60  # no route
    assert all(p["p_adjusted"] >= p["p_value"] for p in out["pairwise"]["pairs"])


def test_an_exact_age_on_some_rows_is_kept_beside_the_windows():
    df = _boxes()
    df["age"] = np.nan
    df.loc[:4, ["last_clear", "found"]] = np.nan
    df.loc[:4, "age"] = [310.0, 420.0, 455.0, 520.0, 610.0]
    out = _run(df, {**READ, "x": "age"}, **{**ASK, "time_column": "age"})
    assert out["read_as"]["exact_column"] == "age" and out["rows_dropped"] == 0 and out["rows_used"] == 120


@pytest.mark.parametrize("change, ask, expect", [
    (lambda d: d.assign(found=d["last_clear"] - 50), {}, "right way round"),
    (lambda d: d.assign(since=10), {"entry_column": "since"}, "watched from new"),
    (lambda d: d, {"group_column": "found", "time_right_column": "found"}, "other than the ones"),
    (lambda d: d, {"time_right_column": "gone"}, "isn't in the data"),
])
def test_what_cant_be_compared_is_refused_in_words(change, ask, expect):
    with pytest.raises(cg.CompareGroupsError, match=expect):
        _run(change(_boxes()), READ, **{**ASK, **ask})


def test_no_failure_found_and_failure_modes_say_so():
    df = _boxes().assign(found=np.nan, mode="crack")
    out = _run(df, READ, **ASK, cause_column="mode")
    assert out["comparable"] is False and out["verdict"]["text"] == "No failure was found in any group."
    assert out["competing_risks"]["available"] is False


def test_the_page_gets_the_dataset_s_own_windows(client):  # noqa: F811
    client.act_as("user-a")
    did = client.post("/api/datasets/paste", json={"name": "Boxes", "content": _boxes().to_csv(index=False)}).json()["id"]
    client.put(f"/api/datasets/{did}/reading", json={"reading": {**READ, "unit": "km"}})
    res = client.post(f"/api/datasets/{did}/compare-groups", json={**ASK, "unit": "km"})
    assert res.status_code == 200, res.text
    named = client.post(f"/api/datasets/{did}/compare-groups", json={**ASK, "time_right_column": "found", "unit": "km"}).json()
    assert named["windows"] == READ and named["read_as"]["running"] > 0


def test_mcp_compare_groups_reads_windows(mcp_env):  # noqa: F811
    from backend.tests.test_mcp import _call, _ok

    tok = mcp_env.token["user-a"]
    did = _ok(_call(tok, "change", {"action": "dataset_upload", "name": "Boxes", "csv": _boxes().to_csv(index=False)}))["id"]
    out = _ok(_call(tok, "analyse", {"action": "compare_groups", "dataset_id": did, **ASK, "time_right_column": "found", "unit": "km"}))
    assert out["windows"] == READ and out["longest_lasting"] == "inland" and "Found failed by" in out["verdict"]
