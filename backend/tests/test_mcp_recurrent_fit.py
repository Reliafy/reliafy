"""Recurrent models over MCP (#65, #137): change model_fit_recurrent, and what
get kind model / next_failure / analyse optimal_overhaul say about the new families. The
fits are the app's (backend.recurrent, checked against SurPyval in
test_recurrent_models). The helpers and ``env`` fixture come from test_mcp.
"""

import io

import pandas as pd
import pytest

from backend import recurrent as rec
from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture


# MCP switched on (on the cloud it is off by default): backend/services/mcp_switch.py.
pytestmark = pytest.mark.usefixtures("mcp_on")


def _compressors() -> pd.DataFrame:
    from backend.services.samples import _COMPRESSOR_EVENTS_CSV

    return pd.read_csv(io.BytesIO(_COMPRESSOR_EVENTS_CSV))


def _pumps() -> pd.DataFrame:
    from backend.services.samples import _PUMP_REPAIRS_CSV

    return pd.read_csv(io.BytesIO(_PUMP_REPAIRS_CSV))


def test_fit_recurrent_model_inline_crow_amsaa_matches_the_app_and_saves(env):
    df = _compressors()
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent",
        "name": "Compressors", "model": "crow_amsaa", "times": df.hours.tolist(), "systems": df.compressor.tolist(),
        "observed_to": 5000, "causes": df.failure_mode.tolist(), "unit": "hours"}))
    ref, _ = rec.fit(df, {"i": "compressor", "x": "hours", "t": "test_end", "mode": "failure_mode"}, "crow_amsaa",
                     "hours", gof_test=False)
    assert out["saved"] and out["url"].endswith(f"/models/recurrent/{out['model_id']}")
    assert [p["value"] for p in out["params"]] == pytest.approx([p["value"] for p in ref["params"]])
    assert out["family"] == "nhpp" and "growth" not in out
    assert "failures come faster as time goes on" in out["growth_basis"] and "analyst" in out["growth_basis"]
    assert all("trend" not in t and "significant" not in t for t in out["trend_tests"])
    assert [c["cause"] for c in out["by_cause"]] == ["valve", "bearing", "seal", "electrical"]
    doc = env.db.recurrent_models.find_one({"_id": out["model_id"]})
    assert doc["spec"]["mapping"] == {"i": "system", "x": "time", "tr": "observed_to", "mode": "cause"}

    # The saved model works with the minimal-repair tools.
    ov = _ok(_call(env.token[A], "analyse", {"action": "optimal_overhaul", "model_id": out["model_id"],
                                              "cost_repair": 100,
                                                      "cost_overhaul": 2000}))
    assert ov["optimal"]["interval"] > 0


def test_fit_recurrent_model_imperfect_repair_from_a_dataset(env):
    a = env.token[A]
    df = _compressors()
    ds = _ok(_call(a, "change", {"action": "dataset_upload", "name": "Compressors", "csv": df.to_csv(index=False)}))
    out = _ok(_call(a, "change", {"action": "model_fit_recurrent",
        "name": "Compressors GRP", "model": "grp_ii", "dataset_id": ds["id"], "system_column": "compressor",
        "time_column": "hours", "observed_to_column": "test_end", "unit": "hours"}))
    rest = out["repair_effectiveness"]
    assert 0.2 < rest["effectiveness"] < 0.5 and "of the system's age" in rest["reading"]
    assert "verdict" not in out["repair_test"] and out["repair_test"]["perfect"]["rejected"] is not None
    assert len(out["next_failure_by_system"]) == 4 and out["family"] == "renewal"

    got = _ok(_call(a, "get", {"kind": "model", "id": out["model_id"]}))
    assert "verdict" not in got["repair_test"] and got["next_failure_by_system"]
    nf = _ok(_call(a, "analyse", {"action": "next_failure", "model_id": out["model_id"], "age": 0,
                                              "within": [500]}))
    assert 0 < nf["within"][0]["prob_failure"] < 1 and "Imperfect repair" in nf["assumption"]
    msg = _err(_call(a, "analyse", {"action": "optimal_overhaul", "model_id": out["model_id"], "cost_repair": 100,
                                             "cost_overhaul": 2000}))
    assert "minimal-repair model" in msg


def test_fit_recurrent_model_covariates_without_saving(env):
    df = _pumps()
    out = _ok(_call(env.token[A], "change", {"action": "model_fit_recurrent",
        "model": "pi_nhpp", "save": False, "times": df.hours.tolist(), "systems": df.pump.tolist(),
        "observed_to": df.observed_to.tolist(),
        "covariates": {"site": df.site.tolist(), "duty_pct": df.duty_pct.tolist()}, "unit": "hours"}))
    assert out["saved"] is False and env.db.recurrent_models.count_documents({"owner_id": A}) == 0
    effects = {e["covariate"]: e for e in out["covariate_effects"]}
    assert effects["site: Inland"]["effect"] == "higher" and "Coastal" in effects["site: Inland"]["reading"]
    ref, _ = rec.fit(df, {"i": "pump", "x": "hours", "tr": "observed_to", "z": ["site", "duty_pct"]}, "pi_nhpp",
                     gof_test=False)
    ratio = next(c["ratio"] for c in ref["coefficients"] if c["name"] == "site: Inland")
    assert effects["site: Inland"]["rate_ratio"] == pytest.approx(ratio, rel=1e-3)


def test_fit_recurrent_model_windows_and_plain_errors(env):
    a = env.token[A]
    df = _compressors()
    gapped = df[~((df.compressor == "CMP-1") & (df.hours > 2100) & (df.hours <= 2700))]
    out = _ok(_call(a, "change", {"action": "model_fit_recurrent",
        "model": "crow_amsaa", "save": False, "times": gapped.hours.tolist(), "systems": gapped.compressor.tolist(),
        "observed_to": 5000, "windows": {"CMP-1": [[0, 2100], [2700, 5000]]}}))
    assert out["observation_gaps"]["systems_with_gaps"] == 1
    assert "name" in _err(_call(a, "change", {"action": "model_fit_recurrent", "times": [1, 2], "systems": ["a", "a"]}))
    assert "exactly one" in _err(_call(a, "change", {"action": "model_fit_recurrent", "name": "X"}))
    assert "covariate" in _err(_call(a, "change", {"action": "model_fit_recurrent",
        "name": "X", "model": "pi_nhpp", "times": df.hours.tolist(), "systems": df.compressor.tolist()}))


def test_fit_recurrent_model_is_pro_only():
    from backend.mcp_server import PRO_ONLY_TOOLS

    assert "change.model_fit_recurrent" in PRO_ONLY_TOOLS


def test_fit_recurrent_model_from_a_dataset_with_one_end_of_test(env):
    """With a dataset, observed_to as one number is the end of test for every
    system: the time-terminated Crow-AMSAA answer."""
    import math

    a = env.token[A]
    times = [5, 18, 37, 70, 112, 160, 240, 330, 450, 590, 760, 940]
    csv = "unit,hours\n" + "".join(f"P1,{t}\n" for t in times)
    ds = _ok(_call(a, "change", {"action": "dataset_upload", "name": "Prototype", "csv": csv}))
    out = _ok(_call(a, "change", {"action": "model_fit_recurrent", "save": False, "model": "crow_amsaa",
        "dataset_id": ds["id"], "system_column": "unit", "time_column": "hours", "observed_to": 1000,
        "unit": "hours"}))
    beta = len(times) / sum(math.log(1000 / t) for t in times)
    assert out["mtbf"] == pytest.approx(1000 / (len(times) * beta), rel=1e-3)
    assert out["record_ends"].startswith("time-terminated")
    _err(_call(a, "change", {"action": "model_fit_recurrent", "save": False, "dataset_id": ds["id"],
        "system_column": "unit", "time_column": "hours", "observed_to": [1000, 1000]}))


def test_a_datasets_end_of_record_is_the_default_end_of_test(env):
    a = env.token[A]
    df = _compressors()
    csv = df[["compressor", "hours"]].to_csv(index=False)
    kept = _ok(_call(a, "change", {"action": "dataset_upload", "name": "Compressors with an end", "csv": csv,
                                   "x_col": "hours", "i_col": "compressor", "all_failed": True, "record_end": 9000}))
    assert kept["reading"]["record_end"] == 9000
    plain = _ok(_call(a, "change", {"action": "dataset_upload", "name": "Compressors without one", "csv": csv,
                                    "x_col": "hours", "i_col": "compressor", "all_failed": True}))
    fit = {"action": "model_fit_recurrent", "save": False, "model": "crow_amsaa", "system_column": "compressor",
           "time_column": "hours", "unit": "hours"}
    with_end = _ok(_call(a, "change", {**fit, "dataset_id": kept["id"]}))
    typed = _ok(_call(a, "change", {**fit, "dataset_id": plain["id"], "observed_to": 9000}))
    last = _ok(_call(a, "change", {**fit, "dataset_id": plain["id"]}))
    assert with_end["params"] == typed["params"] and with_end["params"] != last["params"]
    changed = _ok(_call(a, "change", {"action": "dataset_update", "dataset_id": plain["id"], "record_end": 9000}))
    assert changed["reading"]["record_end"] == 9000
