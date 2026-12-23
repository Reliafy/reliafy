import assert from "node:assert/strict";
import { test } from "node:test";
import { ageCsvRows, ageCurve, ageGrid } from "./calcAgeCurve.js";

test("the ages run from new to about three times the one typed, in round steps, few enough to ask at once", () => {
  assert.deepEqual(ageGrid(1), [0, 0.00625, 0.0125, 0.025, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 2, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 3]);
  for (const age of [0.03, 7, 48, 180, 1234.5, 26280]) {
    const g = ageGrid(age);
    assert.ok(g.length > 15 && g.length <= 50, `${age}: ${g.length}`);
    assert.ok(g[0] === 0 && g.at(-1) >= 3 * age && g[1] < age, String(age));
  }
  assert.deepEqual(ageGrid(180).slice(0, 7), [0, 1.25, 2.5, 5, 10, 20, 40]); // finer where early failures fall fastest
  assert.deepEqual(ageGrid(0), []);
});

test("the chance over a further time from each age, as the answer beside it works it out", () => {
  // 3% of units weak, Weibull 150 h and 0.7: the share that fails in the next 4,000 h, from new and after 180 h.
  const R = (t) => 1 - 0.03 * (1 - Math.exp(-((t / 150) ** 0.7)));
  const [a, b] = ageCurve("ff", [R(0), R(180)], [R(4000), R(4180)]);
  assert.ok(Math.abs(a - 0.03) < 2e-5);
  assert.ok(Math.abs(b - 0.00983) < 5e-5);
  assert.ok(Math.abs(ageCurve("sf", [R(180)], [R(4180)])[0] - (1 - b)) < 1e-12);
  assert.deepEqual(ageCurve("ff", [0, null, 0.5], [0, 0.4, null]), [null, null, null]);
});

test("the drawing's CSV has a row for each age and a column for each series", () => {
  const one = { ages: [0, 10], title: "Reliability over a further 5 hours", unit: "hours", series: [{ name: "Fit", y: [0.9, null] }] };
  assert.deepEqual(ageCsvRows(one), [["Age now (hours)", "Reliability over a further 5 hours"], [0, 0.9], [10, ""]]);
  assert.equal(ageCsvRows({ ...one, series: [{ name: "Hot", y: [] }, { name: "Cold", y: [] }] })[0][2], "Reliability over a further 5 hours: Cold");
});
