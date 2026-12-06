import { test } from "node:test";
import assert from "node:assert/strict";
import { boundaryCells } from "./comparisonBoundaries.js";
import { formatFixed } from "./format.js";

test("a true minus and set decimals, never a hyphen or '−0.00'", () => {
  assert.equal(formatFixed(-1.16), "−1.16");
  assert.equal(formatFixed(2.06), "2.06");
  assert.equal(formatFixed(-0.001), "0.00");
  assert.equal(formatFixed(0.5, { signed: true }), "+0.50");
  assert.equal(formatFixed(null), "—");
});

test("the boundaries table lines each column up to one set of decimals (DES-J11)", () => {
  const rows = [
    { look: 1, events: 21, efficacy_hazard_ratio: 0.26, efficacy_z: 2.06, efficacy_p: 0.001,
      futility_hazard_ratio: 1.6634, futility_z: -1.1612, efficacy_with_change: 0.0532, efficacy_no_change: 0.00004,
      stop_with_change: 0.0611, stop_no_change: 0.4 },
    { look: 2, events: 42, efficacy_hazard_ratio: 0.6634, efficacy_z: 1.63, efficacy_p: 0.0197,
      futility_hazard_ratio: 0.737, futility_z: 0.135, efficacy_with_change: 0.57, efficacy_no_change: 0.012,
      stop_with_change: 0.6, stop_no_change: 0.3 },
  ];
  const [a, b] = rows.map(boundaryCells);
  assert.deepEqual([a.efficacyZ, b.efficacyZ, a.futilityZ, b.futilityZ], ["2.06", "1.63", "−1.16", "0.14"]);
  assert.deepEqual([a.efficacyHr, b.efficacyHr, a.futilityHr, b.futilityHr], ["0.260", "0.663", "1.663", "0.737"]);
  assert.deepEqual([a.p, b.p], ["0.0010", "0.0197"]);
  assert.deepEqual([a.crossWith, b.crossWith, a.crossWithout], ["5.3%", "57.0%", "0.004%"]);
  assert.ok(Object.values(a).every((v) => !/(^|\s)-\d/.test(v)));
});
