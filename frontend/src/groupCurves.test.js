import { test } from "node:test";
import assert from "node:assert/strict";
import { groupTraces, largestGap, oneCategory } from "./groupCurves.js";

test("drawn for one category of two to six groups", () => {
  const with_ = (...covariates) => ({ functions: { covariates } });
  const route = { name: "route", type: "category", options: ["coastal", "inland"] };
  assert.equal(oneCategory(with_(route)), true);
  assert.equal(oneCategory(with_(route, { name: "load", type: "number" })), false);
  assert.equal(oneCategory(with_({ name: "load", type: "number" })), false);
  assert.equal(oneCategory(with_({ ...route, options: ["a", "b", "c", "d", "e", "f", "g"] })), false);
  assert.equal(oneCategory({ ...with_(route), tvc: {} }), false);
  assert.equal(oneCategory(null), false);
});

const groups = [
  { group: "A", data: { x: [0, 100, 200], R: [1, 0.8, 0.5] }, model: { x: [0, 100, 200], R: [1, 0.85, 0.45] } },
  { group: "B", data: { x: [0, 100], R: [1, 0.9] }, model: { x: [0, 100, 200], R: [1, 0.7, 0.4] } },
];

test("a group's curve and its data share a colour, and only the curve is in the legend", () => {
  const t = groupTraces(groups, ["red", "blue"], "km");
  assert.equal(t.length, 4);
  assert.deepEqual(t.map((x) => [x.line.color, x.showlegend !== false, x.line.shape || "line"]),
    [["red", false, "hv"], ["red", true, "line"], ["blue", false, "hv"], ["blue", true, "line"]]);
  assert.match(t[1].hovertemplate, /km: R=/);
});

test("the largest gap is outside a step, never the height of the step itself", () => {
  // A at 100: the curve (0.85) passes between the step's ends (1 and 0.8), so no gap; at 200 it's 0.05 under 0.5.
  const w = largestGap(groups);
  assert.equal(w.group, "B");
  assert.equal(w.at, 100);
  assert.ok(Math.abs(w.gap - 0.2) < 1e-9);
  assert.ok(Math.abs(largestGap([groups[0]]).gap - 0.05) < 1e-9);
  assert.equal(largestGap([]), null);
});
