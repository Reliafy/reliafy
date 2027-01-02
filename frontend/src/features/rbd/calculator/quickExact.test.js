import test from "node:test";
import assert from "node:assert/strict";
import { quickExact } from "./quickExact.js";

const exp = (rate) => ({ source: "params", distribution_id: "exponential", params: [{ name: "failure_rate", value: rate }] });
const weibull = (alpha) => ({ source: "params", distribution_id: "weibull", params: [{ name: "alpha", value: alpha }, { name: "beta", value: 2 }] });
const graph = (n, block = () => ({}), extra = {}) => ({
  repairable: true, unit: "Days",
  nodes: [{ id: "input", type: "input" }, { id: "vote", type: "knode", data: { n: 1, k: n } },
    ...Array.from({ length: n }, (_, i) => ({ id: `u${i}`, type: "component", data: { label: `U${i}`, model: exp(0.1), repair: exp(0.5), ...block(i) } }))],
  edges: [], ...extra,
});

test("exponential lives and repairs are asked for straight away, up to what the server works out", () => {
  assert.equal(quickExact(graph(32)), true);
  assert.equal(quickExact(graph(120, (i) => ({ model: exp(1 / (i + 1)) }))), true);
  assert.equal(quickExact(graph(121)), false);
  assert.equal(quickExact(graph(32, () => ({ repair: null, instant_repair: true }))), true);
});

test("other lives count by the different ones there are", () => {
  assert.equal(quickExact(graph(60, () => ({ model: weibull(10) }))), true);
  assert.equal(quickExact(graph(61, () => ({ model: weibull(10) }))), false);
  assert.equal(quickExact(graph(40, (i) => ({ model: weibull(10 + (i % 30)) }))), true);
  assert.equal(quickExact(graph(40, (i) => ({ model: weibull(10 + i) }))), false);
});

test("anything the time can't be told from waits to be asked, as before", () => {
  for (const block of [{ preventive: { interval: 10 } }, { inspection: { interval: 10 } }, { start_chance: 0.9 }, { model: { modelId: "m1" } },
    { model: { ...weibull(10), kind: "regression" } }, { repair: null }]) {
    assert.equal(quickExact(graph(32, () => block)), false, JSON.stringify(block));
  }
  assert.equal(quickExact(graph(32, undefined, { repair_crews: { crews: 1 } })), false);
  assert.equal(quickExact(graph(32, undefined, { ccf_groups: [{ members: ["u1", "u2"], beta: 0.1 }] })), false);
  assert.equal(quickExact(graph(32, undefined, { ccf_groups: [] })), true);
  assert.equal(quickExact({ ...graph(32), repairable: false }), false);
  assert.equal(quickExact({ repairable: true, nodes: [{ id: "input", type: "input" }] }), false);
  assert.equal(quickExact({ repairable: true, nodes: [{ id: "s", type: "standby", data: { model: exp(1), repair: exp(1) } }] }), false);
});
