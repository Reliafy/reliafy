import { test } from "node:test";
import assert from "node:assert/strict";
import {
  STEP_LABELS, STEP_WHAT, analysisName, graphWithModel, modelFromSearch, nextStepLink, nextStepsFor, plainName,
  degradationLifeRef, latestOnly, savedModelRef, stepsFor,
} from "./modelNext.js";

test("a life goes on positions only where the account has the asset register's models", () => {
  const weibull = { kind: "distribution", distribution_id: "weibull", params: [{ name: "alpha", value: 1 }] };
  assert.ok(!stepsFor(weibull).includes("positions"));
  assert.ok(stepsFor(weibull, [], { register: true }).includes("positions"));
  assert.ok(!stepsFor({ kind: "nonparametric" }, [], { register: true }).includes("positions"));
});

test("nextStepsFor: which tools take which kind of model", () => {
  const weibull = { kind: "distribution", distribution_id: "weibull", params: [{ name: "alpha", value: 1 }] };
  assert.deepEqual(nextStepsFor(weibull),
                   { replacement: true, failureFinding: true, fleet: true, test: true, rbd: true, positions: true, adjust: true });
  // What can't have a factor put on it (modelAdjust.js adjustableWhy) isn't offered one.
  assert.equal(nextStepsFor({ ...weibull, method: "bayesian_update" }).adjust, false);
  assert.equal(nextStepsFor({ ...weibull, no_finite_maximum: { note: "x" } }).adjust, false);
  // A mixture has no single distribution for the replacement tool.
  assert.equal(nextStepsFor({ kind: "distribution", distribution_id: "mixture" }).replacement, false);
  assert.deepEqual(nextStepsFor({ kind: "regression", distribution_id: "weibull_ph" }),
                   { replacement: false, failureFinding: false, fleet: true, test: false, rbd: true, positions: true, adjust: false });
  assert.deepEqual(nextStepsFor({ kind: "nonparametric" }),
                   { replacement: false, failureFinding: false, fleet: false, test: true, rbd: false, positions: false, adjust: false });
  // Covariates over time: no fleet or block takes the item paths.
  assert.equal(nextStepsFor({ kind: "regression", tvc: {} }).fleet, false);
});

test("stepsFor: the Use this model dialog's steps, in order, each named and described", () => {
  assert.deepEqual(stepsFor({ kind: "distribution", distribution_id: "weibull" }),
                   ["replacement", "failureFinding", "fleet", "test", "rbd"]);
  assert.deepEqual(stepsFor({ kind: "distribution", distribution_id: "exponential" }, ["replacement"]),
                   ["failureFinding", "fleet", "test", "rbd"]);
  assert.deepEqual(stepsFor({ kind: "nonparametric" }), ["test"]);
  assert.deepEqual(stepsFor({ kind: "regression", distribution_id: "weibull_ph" }), ["fleet", "rbd"]);
  assert.deepEqual(stepsFor({ kind: "regression", tvc: {} }), []);
  for (const step of Object.keys(STEP_LABELS)) {
    assert.ok(STEP_WHAT[step], `${step} has a one-line description`);
    assert.ok(STEP_WHAT[step].length <= 100, `${step}'s description fits on two lines`);
  }
});

test("nextStepLink opens each tool with the model chosen", () => {
  assert.equal(nextStepLink("replacement", "m1"), "/strategy/replacement?model=m1");
  assert.equal(nextStepLink("failureFinding", "m1"), "/strategy/failure-finding?model=m1");
  assert.equal(nextStepLink("adjust", "m1"), "/models/m/m1?adjust=1");
  assert.equal(nextStepLink("fleet", "m1"), "/forecasts?new=1&model=m1");
  assert.equal(nextStepLink("test", "m1", { unit: "Hours" }), "/strategy/test-planning?unit=Hours&model=m1");
  assert.equal(modelFromSearch("?model=m1&new=1"), "m1");
  assert.equal(modelFromSearch("?model=<x>"), null);
  assert.equal(modelFromSearch(""), null);
});

test("analysisName uses the saved model's name, without the sample suffix", () => {
  assert.equal(analysisName("Replacement", { source: "saved", name: "Pump bearings" }, "Weibull"),
               "Replacement: Pump bearings");
  assert.equal(analysisName("Replacement", { source: "saved", name: "Bearing life — Weibull (sample)" }, "Weibull"),
               "Replacement: Bearing life — Weibull");
  assert.equal(analysisName("Failure finding", { source: "params" }, "Exponential"), "Failure finding: Exponential");
  assert.equal(plainName(" Seals (Sample) "), "Seals");
});

test("savedModelRef carries the id, parameters and unit", () => {
  const ref = savedModelRef({
    id: "m1", name: "Seals", kind: "distribution",
    results: { distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: 9 }], unit: "Hours" },
  });
  assert.equal(ref.source, "saved");
  assert.equal(ref.modelId, "m1");
  assert.equal(ref.unit, "Hours");
  assert.deepEqual(ref.covariates, []);
  assert.equal(ref.base_distribution_id, undefined);
});

const MODEL = { source: "saved", modelId: "m1", name: "Pump bearings (sample)", unit: "Hours" };

test("graphWithModel: a new diagram gets the block wired in, in the model's unit", () => {
  const { graph, id, wired } = graphWithModel(null, MODEL);
  assert.equal(id, "c1");
  assert.equal(wired, true);
  assert.equal(graph.unit, "Hours");
  assert.deepEqual(graph.nodes.map((n) => n.id), ["input", "output", "c1"]);
  assert.equal(graph.nodes[2].data.label, "Pump bearings");
  assert.equal(graph.nodes[2].data.model, MODEL);
  assert.deepEqual(graph.edges.map((e) => [e.source, e.target]), [["input", "c1"], ["c1", "output"]]);
});

test("graphWithModel: an existing diagram keeps its wiring and unit; the block waits to be wired", () => {
  const saved = {
    unit: "Years",
    nodes: [
      { id: "input", type: "input", position: { x: 0, y: 100 } },
      { id: "c4", type: "component", position: { x: 200, y: 60 }, data: {} },
      { id: "k7", type: "knode", position: { x: 300, y: 200 }, data: {} },
      { id: "output", type: "output", position: { x: 500, y: 100 } },
    ],
    edges: [{ id: "e1", source: "input", target: "c4" }],
  };
  const { graph, id, wired } = graphWithModel(saved, MODEL);
  assert.equal(id, "c8");
  assert.equal(wired, false);
  assert.equal(graph.unit, "Years");
  assert.equal(graph.edges.length, 1);
  assert.deepEqual(graph.nodes.at(-1).position, { x: 250, y: 310 });
  // The saved graph itself is untouched.
  assert.equal(saved.nodes.length, 4);
});

test("latestOnly: a pick made while the first choice loads isn't overwritten by it", async () => {
  const start = latestOnly();
  const chosen = [];
  const pick = async (id, delay) => {
    const current = start();
    await new Promise((r) => setTimeout(r, delay));
    if (current()) chosen.push(id);
  };
  // The page's own first choice (slow), then the user's pick (fast).
  await Promise.all([pick("newest", 30), pick("sample", 5)]);
  assert.deepEqual(chosen, ["sample"]);
  // Each start makes the earlier checks false; the latest stays true.
  const a = start();
  const b = start();
  assert.equal(a(), false);
  assert.equal(b(), true);
});

test("a degradation model is used as its life to the limit", () => {
  const ref = degradationLifeRef({
    id: "d1", name: "Liners", unit: "hours",
    results: { unit: "hours", threshold: 10, measurement_unit: "mm",
      life_model: { distribution: "Weibull", distribution_id: "weibull", params: [{ name: "alpha", value: 2790 }, { name: "beta", value: 4.8 }] } },
  });
  assert.equal(ref.modelId, "deg:d1");
  assert.equal(ref.distribution_id, "weibull");
  assert.equal(ref.distribution, "Weibull life to 10 mm");
  assert.equal(ref.unit, "hours");
  assert.equal(degradationLifeRef({ id: "d2", results: {} }), null);
});
