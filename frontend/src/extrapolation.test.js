import { test } from "node:test";
import assert from "node:assert/strict";
import { stressExtrapolation, timeExtrapolation } from "./extrapolation.js";

const RANGE = { first_failure: 1500, last_seen: 6 * 1000 };

test("timeExtrapolation: before the first failure, past the oldest age, or nothing inside", () => {
  // A B2 life of 1,050 hours (833 at its bound) under a first failure found at 1,500 hours.
  assert.match(timeExtrapolation(RANGE, 833, 1050, "hours"),
    /^833 hours is before the first failure in the data \(1,500 hours\)\. The answer comes from the fitted curve's shape alone/);
  assert.match(timeExtrapolation({ first_failure: 1, last_seen: 6 }, 12, 12, "months"),
    /^12 months is past the oldest age in the data \(6 months\)/);
  assert.equal(timeExtrapolation(RANGE, 2000, 5000, "hours"), null);
  // With a prior the answer there is the prior's too.
  assert.match(timeExtrapolation(RANGE, 7500, 7500, "hours", { prior: true }), /comes from the prior and the fitted curve's shape, not from failures/);
  assert.equal(timeExtrapolation(null, 1, 1), null);
  assert.equal(timeExtrapolation(RANGE, null, null), null);
});

test("stressExtrapolation: the phrases, the factor, and nothing without a phrase", () => {
  assert.match(stressExtrapolation(["20 kV is well below the tested 30–36 kV"], 612.3),
    /^20 kV is well below the tested 30–36 kV \(an acceleration factor of 612\.3×\)\. The life here rests on/);
  assert.equal(stressExtrapolation([]), null);
});

test("a covariate past the data's range is said, with the range named (ANA-DEG-04)", async () => {
  const { covariateExtrapolation, covariateInputsText } = await import("./extrapolation.js");
  const cov = [{ name: "hours_aged", type: "number", min: 0, max: 1000 }, { name: "site", type: "category", options: ["E", "W"] }];
  assert.match(covariateExtrapolation(cov, [{ hours_aged: 1635, site: "E" }]),
    /^hours_aged 1,635 is past the data's range \(0 to 1,000\)\. /);
  assert.equal(covariateExtrapolation(cov, [{ hours_aged: 500 }]), null);
  assert.match(covariateExtrapolation([{ name: "T", type: "number", min: 40, max: 80, unit: "°C" }], [{ T: 25 }]),
    /^T 25 °C is below the data's range \(40 to 80 °C\)/);
  // ANA-CVR-14: the inputs an answer used, labelled beside it.
  assert.equal(covariateInputsText(cov, { hours_aged: 1635, site: "E" }), "hours_aged 1,635 · site E");
  assert.equal(covariateInputsText([], {}), "");
});

test("a repairable model's time past the end of its record is said, and nothing inside it", async () => {
  const { recordExtrapolation } = await import("./extrapolation.js");
  assert.match(recordExtrapolation(24000, 30000, "hours"),
    /^30,000 hours is past the end of the record \(24,000 hours\)\. The answer carries the fitted trend on/);
  for (const [end, at] of [[24000, 24000], [24000, 5000], [null, 30000], [undefined, 1], [0, 1], [24000, NaN]]) assert.equal(recordExtrapolation(end, at, "hours"), null);
});
