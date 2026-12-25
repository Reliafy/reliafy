"""Every block shape the app's block dialog saves goes through change rbd_edit over MCP and reads back
unchanged with get kind rbd: a life, a one-shot (per-demand), a wear block, a degrading block's stages
and a repairable model with its replacement rule. Fields MCP's BlockModel doesn't know are refused,
never dropped.
"""

import pytest

from backend.tests.test_mcp import A, _call, _err, _ok, env  # noqa: F401 - env is a fixture

pytestmark = pytest.mark.usefixtures("mcp_on")


def _w(alpha, beta):
    return {"distribution_id": "weibull", "params": [{"name": "alpha", "value": alpha},
                                                     {"name": "beta", "value": beta}]}


def _diagram(env, repairable=False):
    block = {"id": "b", "type": "component", "label": "Block", "model": _w(1000, 2)}
    if repairable:
        block["repair"] = {"distribution_id": "exponential", "params": [{"name": "failure_rate", "value": 0.2}]}
    graph = {"nodes": [{"id": "input", "type": "input"}, block, {"id": "output", "type": "output"}],
             "edges": [{"source": "input", "target": "b"}, {"source": "b", "target": "output"}]}
    return _ok(_call(env.token[A], "change", {"action": "rbd_create", "name": "Kinds", "unit": "Hours",
                                             "repairable": repairable, **graph}))["id"]


def _edit(env, rid, **fields):
    return _call(env.token[A], "change", {"action": "rbd_edit", "rbd_id": rid,
                                          "ops": [{"op": "update_node", "id": "b", **fields}]})


def _read(env, rid):
    got = _ok(_call(env.token[A], "get", {"kind": "rbd", "id": rid}))
    return next(n for n in got["graph"]["nodes"] if n["id"] == "b")


def _given(model):
    """A compact model without the keys it leaves empty."""
    if isinstance(model, dict):
        return {k: _given(v) for k, v in model.items() if v is not None}
    if isinstance(model, list):
        return [_given(v) for v in model]
    return model


ONE_SHOT = {"kind": "per_demand", "reliability": 0.9995, "demands": 3}
WEAR = {"kind": "wear", "process": "gamma", "alpha": 0.02, "beta": 0.5, "threshold": 12.0, "y0": 1.5,
        "unit": "Hours", "level_unit": "mm"}
DEGRADING = {"kind": "degrading", "stages": [{"capacity": 100.0, "model": _w(800, 1.5)},
                                             {"capacity": 50.0, "model": _w(300, 1.2)}]}
CROW = {"repairable_form": "crow_amsaa", "params": [{"name": "alpha", "value": 100}, {"name": "beta", "value": 1.8}]}


@pytest.mark.parametrize("model", [_w(1200, 1.7), ONE_SHOT, WEAR, DEGRADING], ids=[
    "life", "per_demand", "wear", "degrading"])
def test_each_block_kind_round_trips_through_rbd_edit(env, model):
    rid = _diagram(env)
    _ok(_edit(env, rid, model=model))
    back = _read(env, rid)["model"]
    assert _given(back) == model
    # What get kind rbd reads back is itself a block rbd_edit takes, to the same stored block.
    before = env.db.rbds.find_one({"_id": rid})["graph"]["nodes"]
    _ok(_edit(env, rid, model=back))
    assert env.db.rbds.find_one({"_id": rid})["graph"]["nodes"] == before


def test_repairable_model_with_replacement_round_trips(env):
    rid = _diagram(env, repairable=True)
    rule = {"rule": "repairs", "repairs": 2}
    _ok(_edit(env, rid, model=CROW, replacement=rule))
    node = _read(env, rid)
    assert _given(node["model"]) == CROW and node["replacement"] == rule
    before = env.db.rbds.find_one({"_id": rid})["graph"]["nodes"]
    _ok(_edit(env, rid, model={**node["model"], "kind": "repairable"}, replacement=node["replacement"]))
    assert env.db.rbds.find_one({"_id": rid})["graph"]["nodes"] == before


def test_one_shot_kind_reaches_the_analysis(env):
    # Before, kind was dropped and the block was refused (or stored as some other life).
    rid = _diagram(env)
    _ok(_edit(env, rid, model={"kind": "per_demand", "reliability": 0.99, "demands": 2}))
    out = _ok(_call(env.token[A], "analyse", {"action": "rbd", "rbd_id": rid, "times": [100],
                                              "summary_only": True}))
    assert out["reliability_at"][0]["reliability"] == pytest.approx(0.99 ** 2, abs=1e-4)


@pytest.mark.parametrize("model, words", [
    ({**ONE_SHOT, "colour": "red"}, "colour"),  # unknown: refused, never dropped
    ({"kind": "per_demand", "demands": 2}, "needs reliability"),
    ({"kind": "wear", "process": "gamma", "alpha": 0.02, "threshold": 12}, "needs beta"),
    ({"reliability": 0.99}, "add kind: per_demand"),
    ({"process": "gamma", "alpha": 0.02, "beta": 0.5, "threshold": 12}, "add kind: wear"),
    ({**ONE_SHOT, "distribution_id": "weibull"}, "doesn't take distribution_id"),
    ({"kind": "degrading"}, "needs stages"),
    ({"stages": DEGRADING["stages"], "distribution_id": "weibull"}, "doesn't take distribution_id"),
    ({"kind": "repairable", "repairable_form": "crow_amsaa"}, "needs repairable_form + params"),
])
def test_wrong_shapes_are_refused_in_words(env, model, words):
    rid = _diagram(env)
    before = env.db.rbds.find_one({"_id": rid})["graph"]
    msg = _err(_edit(env, rid, model=model))
    assert words in msg and "guide(" in msg
    assert env.db.rbds.find_one({"_id": rid})["graph"] == before


def test_rbd_create_takes_the_kinds_too(env):
    graph = {"nodes": [{"id": "input", "type": "input"},
                       {"id": "s", "type": "component", "label": "Squib", "model": ONE_SHOT},
                       {"id": "w", "type": "component", "label": "Liner", "model": WEAR},
                       {"id": "output", "type": "output"}],
             "edges": [{"source": "input", "target": "s"}, {"source": "s", "target": "w"},
                       {"source": "w", "target": "output"}]}
    rid = _ok(_call(env.token[A], "change", {"action": "rbd_create", "name": "Kinds", "unit": "Hours", **graph}))["id"]
    got = _ok(_call(env.token[A], "get", {"kind": "rbd", "id": rid}))
    models = {n["id"]: _given(n.get("model")) for n in got["graph"]["nodes"]}
    assert models["s"] == ONE_SHOT and models["w"] == WEAR
