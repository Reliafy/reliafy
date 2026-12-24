import assert from "node:assert/strict";
import { test } from "node:test";
import { groupMeasures, groupsAcross, noWeibull, weibullMeasures } from "./compareMeasures.js";

const result = {
  group_column: "supplier", unit: "months", tau: 24, ci_level: 0.9, reference: "A",
  groups: [
    { group: "A", units: 1400, failures: 40, median: null, rmst: 22.1, rmst_lower: 21.63, rmst_upper: 22.57, failed_by_tau: 0.184, failed_by_tau_upper: 0.226,
      rate: { value: 0.00728, ci: [0.0055, 0.0095] },
      weibull: { beta: 1.57, beta_ci: [1.26, 1.96], alpha: 64.4, alpha_ci: [46.3, 89.5], b10: 15.3, b10_lower: 13.4, failed_by_tau: 0.192, failed_by_tau_upper: 0.233 } },
    { group: "B", units: 400, failures: 1, rmst: 21.2, rmst_lower: 20.7, rmst_upper: 21.8, failed_by_tau: 0.274, failed_by_tau_upper: 0.321, weibull: { reason: "needs at least 2 failures" } },
  ],
  rmst_differences: [{ group: "B", difference: -0.885, lower: -1.6, upper: -0.164 }],
  failed_by_tau_differences: [{ group: "B", difference: 0.0907, lower: 0.0159, upper: 0.165 }],
};
const [a, b] = result.groups;
const read = (measures, g) => Object.fromEntries(measures.map((m) => [m.key, m.cell(g)]));

test("each figure of a comparison has its value and its range, and the reference group says it is one", () => {
  const measures = groupMeasures(result, "24 months");
  const [A, B] = [read(measures, a), read(measures, b)];
  assert.equal(A.units.value, "1,400");
  assert.deepEqual(A.share, { value: "18.4%", range: "≤ 22.6%" });
  assert.deepEqual([A["share-vs"].value, A["life-vs"].value], ["reference", "reference"]);
  assert.equal(B["share-vs"].value, "+9.07 points");
  assert.deepEqual(B["life-vs"], { value: "−0.885", range: "−1.6 to −0.164" });
  assert.equal(measures.find((m) => m.against).key, "life-vs");
});

test("failures found at inspections have no average life", () => {
  const keys = groupMeasures({ ...result, windows: true }, "24 months").map((m) => m.key);
  assert.deepEqual(keys, ["units", "failed", "share", "share-vs", "median"]);
});

test("the Weibull's own fraction failed is named as the Weibull's, and a group without a fit has a dash", () => {
  const measures = weibullMeasures(result, "24 months");
  assert.equal(measures[0].head, "Failed by 24 months, Weibull");
  assert.deepEqual(read(measures, a).share, { value: "19.2%", range: "≤ 23.3%" });
  assert.equal(read(measures, b).beta.value, "—");
  assert.deepEqual(noWeibull(result), ["B: needs at least 2 failures"]);
  assert.deepEqual(weibullMeasures({ groups: [{ group: "A" }] }, "24"), []);
});

test("two or three groups stand side by side; more take a row each", () => {
  assert.equal(groupsAcross(result), true);
  assert.equal(groupsAcross({ groups: [1, 2, 3, 4] }), false);
});
