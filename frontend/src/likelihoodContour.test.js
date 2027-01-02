import { test } from "node:test";
import assert from "node:assert/strict";
import { contourFigure, levelText } from "./likelihoodContour.js";

const C = {
  available: true, params: ["alpha", "beta"], estimate: [79.8, 4.42], level: 0.9, cut: -2.3026,
  bounds: [[68.536, 100.69], [2.4295, 7.87]],
  region: { x: [70, 90, 100, 70], y: [3, 2.5, 6, 3] },
  lines: [{ level: -1, x: [75, null, 80], y: [4, null, 5] }, { level: -4, x: [60, 110], y: [2, 8] }],
};

test("no figure for a model without a contour", () => {
  assert.equal(contourFigure(null, "weibull"), null);
  assert.equal(contourFigure({ available: false, reason: "one parameter" }, "exponential"), null);
});

test("the region, the reference levels and the estimate, with plain axis names", () => {
  const f = contourFigure(C, "weibull", "Hours");
  assert.equal(f.xTitle, "Scale η (hours)");
  assert.equal(f.yTitle, "Shape β");
  assert.equal(f.traces.length, 4);
  assert.equal(f.traces.filter((t) => t.showlegend).length, 1); // one legend entry for the levels
  const region = f.traces[2];
  assert.deepEqual(region.x, C.region.x);
  assert.match(region.name, /^90% joint region/);
  assert.deepEqual(f.traces[3].x, [79.8]);
});

test("the finding is the region's labelled extremes, no reading", () => {
  const f = contourFigure(C, "weibull", "Hours");
  assert.equal(f.finding, "Over the 90% joint region: Scale η (hours) 68.54 to 100.7; Shape β 2.43 to 7.87");
  assert.equal(levelText(-2.3026), "-2.303 from the maximum");
});
